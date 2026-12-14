#!/usr/bin/env python3
"""Deterministic scene-payload scanner for #uxcscn ``.uxc`` containers.

The container header and offset table follow the rules verified in
``libObj.so`` (E0513, E0857).  Every valid entry whose first word is a ``0x7e``
scene resource is then measured, never guessed:

* the 56-byte scene header (``+0x00`` res_id, ``+0x1c`` body offset,
  ``+0x20..+0x28`` tail offsets);
* the body section word: ``[u32 0][u8 A][u8 B][u16 BE C]``.  This scanner
  records how many bodies satisfy ``B == 2*A + 1`` and ``C == 2*A + 0x2e`` and
  keeps the exceptions countable instead of assuming the formula;
* the node header at ``body + C``: ``[u32 word0][u32 word1][u32 word2]
  [u32 word3][u16 BE child_count]`` when it is in bounds. The ``type`` and
  ``instance`` names used in the JSON keys are provisional labels, not decoded
  meanings;
* embedded resource references: little-endian u32 values inside the body that
  equal the res_id of a record in the same corpus;
* candidate rectangles: four big-endian u16 values inside the panel bounds.
  These are explicitly a heuristic search space, not decoded layout records.

Output is deterministic JSON (sorted where order is not meaningful).

Usage::

    python -m tools.research.uxc_scene_scan \
        --app-dir firmware/.../nflasha15_unpacked/share/app \
        --out artifacts/analysis/uxcscn-scan/report.json [--detail]
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import struct
import sys

SCHEMA_VERSION = 1
RESOURCE_NAMESPACES = {
    0x7E: "scene",
    0x1E: "string",
    0x1A: "image",
    0x3A: "color",
    0x36: "lang",
    0x26: "style",
}
PANEL_WIDTH = 1024
PANEL_HEIGHT = 768


# --------------------------------------------------------------------------- #
# Container parsing (same rules as tools.research.uxcscn_indexer)
# --------------------------------------------------------------------------- #

def _record_offsets(data: bytes) -> list[int]:
    """Absolute file offsets of every valid entry in one .uxc/.uxd container."""
    if len(data) < 16 or data[:4] not in (b"uxc\x07", b"uxd\x07"):
        raise ValueError("not a uxc/uxd container")
    r0 = data[8:]
    header_size = r0[0] & 0x7C
    table_mode = r0[0] & 0x03
    w1 = struct.unpack_from("<I", r0, 4)[0]
    data_offset = (w1 >> 11) & 0x7FFC
    entry_count = w1 & 0x1FFF
    threshold = struct.unpack_from("<H", r0, 8)[0] if table_mode == 3 else None
    table_off = 8 + header_size
    data_base = table_off + data_offset
    offsets: list[int] = []
    for idx in range(entry_count):
        if table_mode == 0:
            value = struct.unpack_from("<H", data, table_off + idx * 2)[0]
            off = None if value == 0xFFFF else value << 2
        elif table_mode == 1:
            off = struct.unpack_from("<I", data, table_off + idx * 4)[0]
        elif table_mode == 3:
            pos = table_off + (
                idx * 2 if idx <= threshold else (threshold + 2 * (idx - threshold)) * 2
            )
            value = struct.unpack_from("<H", data, pos)[0]
            if value == 0xFFFF:
                off = None
            elif value & 0x8000:
                low = struct.unpack_from("<H", data, pos + 2)[0]
                off = (((value & 0x7FFF) << 16) | low) << 2
            else:
                off = value << 2
        else:
            raise ValueError(f"unsupported table_mode {table_mode}")
        if off is None:
            continue
        absolute = data_base + off
        if absolute + 4 > len(data):
            raise ValueError(f"entry {idx} out of bounds at 0x{absolute:x}")
        offsets.append(absolute)
    return offsets


def _records(path: Path) -> list[dict]:
    """Scene (0x7e) records of one container, with their bounded byte ranges."""
    data = path.read_bytes()
    offsets = sorted(set(_record_offsets(data)))
    records: list[dict] = []
    for index, start in enumerate(offsets):
        end = offsets[index + 1] if index + 1 < len(offsets) else len(data)
        res_id = struct.unpack_from("<I", data, start)[0]
        if res_id >> 24 != 0x7E:
            continue
        body_offset = struct.unpack_from("<I", data, start + 0x1C)[0]
        body_start = start + body_offset
        if body_start > end:
            raise ValueError(f"{path.name}: record 0x{res_id:08x} body past its range")
        records.append({
            "file": path.name,
            "res_id": res_id,
            "start": start,
            "end": end,
            "body_offset": body_offset,
            "header": data[start:start + body_offset],
            "body": data[body_start:end],
        })
    return records


# --------------------------------------------------------------------------- #
# Measurements
# --------------------------------------------------------------------------- #

def section_header(body: bytes) -> dict:
    """Decode ``[u32 0][u8 A][u8 B][u16 BE C]`` and check the observed formula."""
    if len(body) < 8:
        return {"present": False}
    leading = struct.unpack_from("<I", body, 0)[0]
    a, b = body[4], body[5]
    c = struct.unpack_from(">H", body, 6)[0]
    return {
        "present": True,
        "leading_zero": leading == 0,
        "a": a,
        "b": b,
        "c": c,
        "b_formula": b == 2 * a + 1,
        "c_formula": c == (2 * a + 0x2E),
    }


def node_header(body: bytes, c: int) -> dict | None:
    """The 20-byte node header at ``body + C``, when it fits."""
    if c + 20 > len(body):
        return None
    flags, type_id, instance_id, zero = struct.unpack_from("<IIII", body, c)
    count = struct.unpack_from(">H", body, c + 16)[0]
    return {
        "offset": c,
        "flags": flags,
        "type_id": type_id,
        "instance_id": instance_id,
        "zero_word": zero,
        "child_count": count,
    }


def embedded_resource_ids(body: bytes, known: frozenset[int]) -> list[dict]:
    """Aligned little-endian u32 words in ``body`` that name a record of this corpus.

    Only 4-byte-aligned offsets are read: the same byte sequence at an odd
    offset is not a word reference, and counting it would overstate the result.
    """
    refs: list[dict] = []
    for offset in range(0, len(body) - 3, 4):
        value = struct.unpack_from("<I", body, offset)[0]
        if value in known:
            refs.append({"offset": offset, "res_id": value})
    return refs


def rect_candidates(body: bytes, width: int = PANEL_WIDTH, height: int = PANEL_HEIGHT,
                    min_size: int = 8) -> list[dict]:
    """Four big-endian u16 values forming an in-bounds rectangle (heuristic)."""
    candidates: list[dict] = []
    for offset in range(0, len(body) - 7):
        x, y, w, h = struct.unpack_from(">HHHH", body, offset)
        if not (x + w <= width and y + h <= height):
            continue
        if w < min_size or h < min_size:
            continue
        candidates.append({"offset": offset, "x": x, "y": y, "w": w, "h": h})
    return candidates


# --------------------------------------------------------------------------- #
# Corpus scan
# --------------------------------------------------------------------------- #

def scan(app_dir: Path, *, detail: bool = False,
         panel: tuple[int, int] = (PANEL_WIDTH, PANEL_HEIGHT)) -> dict:
    app_dir = Path(app_dir)
    if not app_dir.is_dir():
        raise FileNotFoundError(f"app_dir not found: {app_dir}")
    containers = sorted({
        path for pattern in ("*.uxc", "*.uxd") for path in app_dir.glob(pattern)
    })
    if not containers:
        raise ValueError(f"no .uxc/.uxd files in {app_dir}")

    per_file: list[dict] = []
    all_records: list[dict] = []
    known_ids: set[int] = set()
    for path in containers:
        records = _records(path)
        per_file.append({
            "name": path.name,
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "scene_records": len(records),
        })
        all_records.extend(records)
        known_ids.update(record["res_id"] for record in records)
    known = frozenset(known_ids)

    section = {"present": 0, "leading_zero": 0, "b_formula": 0, "c_formula": 0,
               "a_zero": 0, "a_one": 0, "a_other": 0}
    node = {"present": 0, "zero_word": 0, "child_count_bounded": 0,
            "a1_c_in_bounds": 0}
    type_ids: dict[int, int] = {}
    instance_ids: dict[int, int] = {}
    resource = {"known_ids": len(known), "records_with_refs": 0, "total": 0,
                "by_namespace": {}, "targets": {}}
    rects = {"records_with_candidates": 0, "total": 0}
    body_offsets: dict[int, int] = {}
    details: list[dict] = []

    for record in all_records:
        body = record["body"]
        body_offsets[record["body_offset"]] = body_offsets.get(record["body_offset"], 0) + 1
        head = section_header(body)
        if head.get("present"):
            section["present"] += 1
            section["leading_zero"] += int(head["leading_zero"])
            section["b_formula"] += int(head["b_formula"])
            section["c_formula"] += int(head["c_formula"])
            if head["a"] == 0:
                section["a_zero"] += 1
            elif head["a"] == 1:
                section["a_one"] += 1
            else:
                section["a_other"] += 1
        node_info = None
        if head.get("present"):
            if head["a"] >= 2:
                node_info = node_header(body, head["c"])
            elif head["a"] == 1 and head["c"] + 20 <= len(body):
                node["a1_c_in_bounds"] += 1
        if node_info:
            node["present"] += 1
            node["zero_word"] += int(node_info["zero_word"] == 0)
            node["child_count_bounded"] += int(
                node_info["child_count"] <= len(body) - (node_info["offset"] + 20)
            )
            type_ids[node_info["type_id"]] = type_ids.get(node_info["type_id"], 0) + 1
            instance_ids[node_info["instance_id"]] = instance_ids.get(node_info["instance_id"], 0) + 1
        refs = embedded_resource_ids(body, known)
        if refs:
            resource["records_with_refs"] += 1
            resource["total"] += len(refs)
        for ref in refs:
            namespace = RESOURCE_NAMESPACES.get(ref["res_id"] >> 24)
            if namespace:
                resource["by_namespace"][namespace] = (
                    resource["by_namespace"].get(namespace, 0) + 1
                )
            key = f"0x{ref['res_id']:08x}"
            resource["targets"][key] = resource["targets"].get(key, 0) + 1
        candidates = rect_candidates(body, *panel)
        if candidates:
            rects["records_with_candidates"] += 1
            rects["total"] += len(candidates)
        if detail:
            details.append({
                "file": record["file"],
                "res_id": f"0x{record['res_id']:08x}",
                "body_size": len(body),
                "section": head,
                "node": node_info,
                "refs": refs,
                "rect_candidates": candidates[:16],
            })

    def _top(counter: dict[int, int], limit: int = 10) -> list[dict]:
        return [{"id": f"0x{key:08x}", "count": count}
                for key, count in sorted(counter.items(), key=lambda item: (-item[1], item[0]))[:limit]]

    report = {
        "schema_version": SCHEMA_VERSION,
        "corpus": {
            "app_dir": str(app_dir),
            "containers": len(containers),
            "scene_records": len(all_records),
        },
        "scene_header": {
            "records": len(all_records),
            "body_offsets": {
                f"0x{key:02x}": count for key, count in sorted(body_offsets.items())
            },
        },
        "section_header": section,
        "node": {
            **node,
            "distinct_type_ids": len(type_ids),
            "distinct_instance_ids": len(instance_ids),
            "top_type_ids": _top(type_ids),
            "top_instance_ids": _top(instance_ids),
        },
        "resource_refs": {
            **resource,
            "targets": dict(sorted(resource["targets"].items(), key=lambda item: (-item[1], item[0]))[:20]),
        },
        "rect_candidates": {"bounds": list(panel), **rects},
        "files": per_file,
    }
    if detail:
        report["records"] = details
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--app-dir", type=Path, required=True,
                        help="unpacked nflasha15 share/app directory")
    parser.add_argument("--out", type=Path,
                        help="write the JSON report here instead of stdout")
    parser.add_argument("--detail", action="store_true",
                        help="include one row per scene record")
    parser.add_argument("--panel", default=f"{PANEL_WIDTH}x{PANEL_HEIGHT}",
                        help="rectangle bounds for the heuristic candidate search")
    args = parser.parse_args(argv)
    try:
        width, height = (int(part) for part in args.panel.lower().split("x", 1))
        report = scan(args.app_dir, detail=args.detail, panel=(width, height))
    except (OSError, ValueError) as exc:
        print(f"uxc_scene_scan: {exc}", file=sys.stderr)
        return 1
    text = json.dumps(report, indent=2) + "\n"
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding="utf-8")
        corpus = report["corpus"]
        print(f"uxc_scene_scan: {corpus['containers']} containers, "
              f"{corpus['scene_records']} scene records -> {args.out}")
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
