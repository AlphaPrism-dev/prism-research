#!/usr/bin/env python3
"""Exact 0x7e scene-node & UI rect/touch-target decoder for #uxcscn (.uxc/.uxd).

Implements the binary layout verified against ``libObj.so`` (``0x005c24cc``
recursive typed-value reader, ``0x005c21f0`` Q16.16->f32 converter, and
``0x005c7a80..0x005c7b88`` Position ``0x0422571b`` / Size ``0x5580021f``
extractors):

  Scene body (at scene_header + 0x1c == 0x38):
    +0x00: u32 zero
    +0x04: u8  node_count (A)
    +0x05: u8  table_bytes (B == 2*A + 1 for all A >= 1)
    +0x06: u8  zero
    +0x07: (A - 1) * u16 LE node offsets relative to body + 4
    +0x04+B: node[0] .. node[A-1]

  Each node:
    +0x00: u32 LE class_hash (widget type)
    +0x04: u32 LE instance_hash
    +0x08: u32 LE style_or_parent_hash
    +0x0c: u8     sub_flags
    +0x0d: u8     prop_count
    +0x0e: prop_count * ([u32 LE prop_id][u8 argc][typed_val * argc])

Usage::

    python -m tools.research.uxc_scene_decode \
        --app-dir firmware/extracted_Update_ILCE6400V200/firmware.tar_unpacked/0700_part_image/dev/nflasha15_unpacked/share/app \
        --compare-dir "\\\\wsl.localhost\\Ubuntu-24.04\\home\\taylptrsn\\a7m3-404-unpacked\\fw\\firmware.tar_unpacked\\0700_part_image\\dev\\nflasha15_unpacked\\share\\app" \
        --out artifacts/analysis/uxcscn-scan/decoded_scenes.json
"""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import struct
from typing import Any

from tools.research.uxc_scene_scan import _records

PROP_POSITION = 0x0422571B
PROP_SIZE = 0x5580021F
# E3500009: class and property IDs named from the converter registrations
# (Rust tool tools/native/uxc-class-names); the third node word is the parent instance.
CLASS_LAYOUT_MASTER = 0x169A28B3
PROP_LAYOUT_REF = 0x62B3C38A  # (layout-group ID, layout ID)
PROP_VISIBLE = 0xA7394CC3  # TSingleValue<bool>
PROP_DISP_LEVEL = 0x409B0B1F  # TSingleValue<WGT_DispLevel>
PROP_APPEARANCE = 0x7F8CB67F  # TSingleValue<WGT_AppearanceMode>
_SCALAR_PROPS = {PROP_VISIBLE: "visible", PROP_DISP_LEVEL: "disp_level", PROP_APPEARANCE: "appearance"}


def parse_typed_value(buf: bytes, pos: int) -> tuple[dict[str, Any], int]:
    """Decode one typed property argument matching libObj.so 0x005c24cc."""
    if pos >= len(buf):
        raise ValueError(f"EOF at {pos}/{len(buf)}")
    tag = buf[pos]
    if tag >= 0x80:
        if tag > 0x94:
            raise ValueError(f"Unknown ref tag 0x{tag:02x} at {pos}")
        idx = struct.unpack_from("<H", buf, pos + 1)[0]
        return {"kind": "ref", "tag": tag, "val": idx}, pos + 3
    if tag in (0x00, 0x04, 0x11):
        v = buf[pos + 1] if tag != 0x04 else struct.unpack_from("<b", buf, pos + 1)[0]
        return {"kind": "i8" if tag == 0x04 else "u8", "tag": tag, "val": int(v)}, pos + 2
    if tag in (0x01, 0x03, 0x05, 0x07):
        v = struct.unpack_from("<h" if tag == 0x05 else "<H", buf, pos + 1)[0]
        return {"kind": "i16" if tag == 0x05 else "u16", "tag": tag, "val": int(v)}, pos + 3
    if tag in (0x02, 0x06, 0x08, 0x0C, 0x0D, 0x10):
        if tag == 0x08:
            v: Any = round(struct.unpack_from("<i", buf, pos + 1)[0] / 65536.0, 4)
            kind = "q16"
        elif tag == 0x0C:
            v = round(float(struct.unpack_from("<f", buf, pos + 1)[0]), 6)
            kind = "f32"
        elif tag == 0x06:
            v = int(struct.unpack_from("<i", buf, pos + 1)[0])
            kind = "i32"
        else:
            v = int(struct.unpack_from("<I", buf, pos + 1)[0])
            kind = "u32"
        return {"kind": kind, "tag": tag, "val": v}, pos + 5
    if tag in (0x12, 0x13):
        v = int(struct.unpack_from("<Q", buf, pos + 1)[0])
        return {"kind": "u64", "tag": tag, "val": v}, pos + 9
    if tag in (0x0A, 0x0B):
        slen = struct.unpack_from("<H", buf, pos + 1)[0]
        raw = buf[pos + 3 : pos + 3 + slen]
        text = raw.rstrip(b"\x00").decode("utf-8", errors="replace")
        return {"kind": "str", "tag": tag, "val": text}, pos + 3 + slen
    if tag == 0x0E:
        v1, p1 = parse_typed_value(buf, pos + 1)
        v2, p2 = parse_typed_value(buf, p1)
        return {"kind": "vec2", "tag": tag, "val": [v1, v2]}, p2
    if tag == 0x0F:
        vals = []
        p = pos + 1
        for _ in range(4):
            v, p = parse_typed_value(buf, p)
            vals.append(v)
        return {"kind": "color4", "tag": tag, "val": vals}, p
    raise ValueError(f"Unknown value tag 0x{tag:02x} at {pos}")


def _num_val(item: dict[str, Any]) -> float | int | None:
    if item["kind"] in ("q16", "f32", "i32", "u32", "i16", "u16", "i8", "u8"):
        return item["val"]
    return None


def decode_scene_body(body: bytes) -> dict[str, Any]:
    """Decode one 0x7e scene body into its node list and extracted widget rects."""
    if len(body) < 8:
        return {"node_count": 0, "nodes": [], "rects": [], "ok": True}
    node_count = body[4]
    table_bytes = body[5]
    if node_count == 0:
        return {"node_count": 0, "nodes": [], "rects": [], "ok": True}
    if table_bytes != 2 * node_count + 1 or 4 + table_bytes > len(body):
        raise ValueError(f"Bad node table A={node_count} B={table_bytes}")
    offs = [4 + table_bytes] + [
        4 + struct.unpack_from("<H", body, 7 + 2 * i)[0] for i in range(node_count - 1)
    ]
    offs.append(len(body))
    nodes = []
    rects = []
    for idx in range(node_count):
        nb = body[offs[idx] : offs[idx + 1]]
        if len(nb) < 14:
            raise ValueError(f"Short node[{idx}] len={len(nb)}")
        cls_h, inst_h, style_h = struct.unpack_from("<III", nb, 0)
        sub_flags = nb[12]
        prop_cnt = nb[13]
        pos = 14
        x = y = w = h = None
        strings: list[str] = []
        prop_ids: list[str] = []
        extra: dict[str, Any] = {}
        for _ in range(prop_cnt):
            pid = struct.unpack_from("<I", nb, pos)[0]
            argc = nb[pos + 4]
            pos += 5
            prop_ids.append(f"0x{pid:08x}")
            args = []
            for _ in range(argc):
                val, pos = parse_typed_value(nb, pos)
                args.append(val)
                if val["kind"] == "str" and val["val"]:
                    strings.append(val["val"])
            if pid == PROP_POSITION and len(args) == 1 and args[0]["kind"] == "vec2":
                v1, v2 = args[0]["val"]
                x = _num_val(v1)
                y = _num_val(v2)
            elif pid == PROP_SIZE and len(args) >= 2:
                w = _num_val(args[0])
                h = _num_val(args[1])
            elif pid == PROP_LAYOUT_REF and len(args) == 2:
                extra["layout_ref"] = [f"0x{int(a['val']) & 0xFFFFFFFF:08x}" for a in args]
            elif pid in _SCALAR_PROPS and len(args) == 1:
                extra[_SCALAR_PROPS[pid]] = args[0]["val"]
        node_info: dict[str, Any] = {
            "index": idx,
            "class_hash": f"0x{cls_h:08x}",
            "instance_hash": f"0x{inst_h:08x}",
            "style_hash": f"0x{style_h:08x}",
            "sub_flags": sub_flags,
            "prop_count": prop_cnt,
            "x": x,
            "y": y,
            "w": w,
            "h": h,
        }
        node_info.update(extra)
        if strings:
            node_info["strings"] = strings
        nodes.append(node_info)
        if x is not None and y is not None and w is not None and h is not None:
            rects.append({
                "node": idx,
                "class_hash": node_info["class_hash"],
                "instance_hash": node_info["instance_hash"],
                "x": x,
                "y": y,
                "w": w,
                "h": h,
            })
    return {"node_count": node_count, "nodes": nodes, "rects": rects, "ok": True}


def decode_corpus(app_dir: Path, *, include_nodes: bool = False) -> dict[str, Any]:
    """Decode all .uxc/.uxd containers in ``app_dir``."""
    containers = sorted(app_dir.glob("*.uxc"))
    scene_files: dict[str, Any] = {}
    total_records = 0
    total_nodes = 0
    total_rects = 0
    decode_errors = 0
    class_counts: Counter[str] = Counter()

    for path in containers:
        recs = _records(path)
        if not recs:
            continue
        file_recs = []
        for r in recs:
            total_records += 1
            dec = decode_scene_body(r["body"])
            total_nodes += dec["node_count"]
            total_rects += len(dec["rects"])
            for n in dec["nodes"]:
                class_counts[n["class_hash"]] += 1
            entry = {
                "res_id": f"0x{r['res_id']:08x}",
                "node_count": dec["node_count"],
                "rect_count": len(dec["rects"]),
                "rects": dec["rects"],
            }
            if include_nodes:
                entry["nodes"] = dec["nodes"]
            file_recs.append(entry)
        scene_files[path.name] = {
            "record_count": len(file_recs),
            "node_count": sum(x["node_count"] for x in file_recs),
            "rect_count": sum(x["rect_count"] for x in file_recs),
            "records": file_recs,
        }

    return {
        "schema_version": 1,
        "app_dir": str(app_dir),
        "summary": {
            "total_uxc_files": len(containers),
            "scene_containers": len(scene_files),
            "scene_records": total_records,
            "total_nodes": total_nodes,
            "total_rects": total_rects,
            "decode_errors": decode_errors,
            "distinct_classes": len(class_counts),
            "top_classes": [{"class_hash": k, "count": v} for k, v in class_counts.most_common(15)],
        },
        "files": scene_files,
    }


def scene_index(app_dir: Path) -> dict[int, tuple[str, list[dict[str, Any]]]]:
    """``res_id -> (file, decoded nodes)`` for every scene record in ``app_dir``."""
    index: dict[int, tuple[str, list[dict[str, Any]]]] = {}
    for path in sorted(app_dir.glob("*.uxc")):
        for r in _records(path):
            index[r["res_id"]] = (path.name, decode_scene_body(r["body"])["nodes"])
    return index


def expand_scene(index: dict[int, tuple[str, list[dict[str, Any]]]], res_id: int,
                 layouts: dict[tuple[int, int], int], names: dict[int, str] | None = None,
                 origin: tuple[float, float] = (0.0, 0.0), depth: int = 0,
                 _stack: tuple[int, ...] = ()) -> list[dict[str, Any]]:
    """Absolute widget rects of one scene, following ``LayoutMaster`` references.

    A node whose third word matches an instance hash of the same scene is placed
    relative to that node; any other node is placed relative to ``origin``. A
    ``LayoutMaster`` node with a ``layout_ref`` opens the scene of that layout
    (``layouts[(group_id, layout_id)] -> res_id``) at its own absolute position.
    Positions are the stored defaults; widgets that place their children at run
    time (for example ``ACT_ManageShootingInfo``) are not modelled.
    """
    if res_id not in index or res_id in _stack:
        return []
    fname, nodes = index[res_id]
    absolute: dict[str, tuple[float, float]] = {}
    out: list[dict[str, Any]] = []
    for n in nodes:
        parent = n["style_hash"] if n["style_hash"] in absolute else None
        bx, by = absolute[parent] if parent else origin
        ax, ay = bx + (n["x"] or 0.0), by + (n["y"] or 0.0)
        absolute[n["instance_hash"]] = (ax, ay)
        cls = int(n["class_hash"], 16)
        row = {"scene": f"0x{res_id:08x}", "file": fname, "depth": depth,
               "class": (names or {}).get(cls, n["class_hash"]), "instance_hash": n["instance_hash"],
               "parent": parent, "x": ax, "y": ay, "w": n["w"], "h": n["h"]}
        for key in ("visible", "disp_level", "appearance", "layout_ref"):
            if key in n:
                row[key] = n[key]
        out.append(row)
        if cls == CLASS_LAYOUT_MASTER and "layout_ref" in n:
            group, layout = (int(v, 16) for v in n["layout_ref"])
            target = layouts.get((group, layout))
            row["opens"] = f"0x{target:08x}" if target else None
            if target:
                out += expand_scene(index, target, layouts, names, (ax, ay), depth + 1, _stack + (res_id,))
    return out


def load_names(path: Path) -> tuple[dict[int, str], dict[tuple[int, int], int]]:
    """Class names and the layout table from ``tools/native/uxc-class-names`` output."""
    table = json.loads(path.read_text(encoding="utf-8"))
    names = {int(k, 16): v for k, v in table["classes"].items()}
    layouts = {(int(x["group_id"], 16), int(x["layout_id"], 16)): int(x["scene"], 16)
               for x in table["layouts"] if x["group_id"] and x["layout_id"] and x["scene"]}
    return names, layouts


def compare_bodies(primary: dict[str, Any], secondary: dict[str, Any]) -> dict[str, Any]:
    """Compare decoded 0x7e scene containers and widget rects between two bodies."""
    f1 = set(primary["files"].keys())
    f2 = set(secondary["files"].keys())
    shared = sorted(f1 & f2)
    identical_files = 0
    rect_matched_files = 0
    delta_files = []
    for fn in shared:
        r1 = primary["files"][fn]["records"]
        r2 = secondary["files"][fn]["records"]
        if r1 == r2:
            identical_files += 1
            rect_matched_files += 1
        else:
            rects1 = [(rec["res_id"], len(rec["rects"])) for rec in r1]
            rects2 = [(rec["res_id"], len(rec["rects"])) for rec in r2]
            if rects1 == rects2:
                rect_matched_files += 1
            delta_files.append({
                "file": fn,
                "records_a": len(r1),
                "records_b": len(r2),
                "rects_a": primary["files"][fn]["rect_count"],
                "rects_b": secondary["files"][fn]["rect_count"],
            })
    return {
        "shared_scene_containers": len(shared),
        "only_in_primary": sorted(f1 - f2),
        "only_in_secondary": sorted(f2 - f1),
        "byte_for_byte_decoded_identical_containers": identical_files,
        "rect_structure_matched_containers": rect_matched_files,
        "differing_containers_count": len(delta_files),
        "differing_containers_sample": delta_files[:25],
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Decode all 0x7e scene payloads and extract UI rects.")
    ap.add_argument("--app-dir", type=Path, required=True)
    ap.add_argument("--compare-dir", type=Path, default=None)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--include-nodes", action="store_true")
    ap.add_argument("--expand", type=lambda v: int(v, 16), default=None, metavar="RES_ID",
                    help="write the absolute LayoutMaster-expanded tree of one scene (needs --names)")
    ap.add_argument("--names", type=Path, default=None,
                    help="name table from tools/native/uxc-class-names (cargo run --release --manifest-path tools/native/uxc-class-names/Cargo.toml -- --lib-dir ... --out ...)")
    args = ap.parse_args(argv)

    if args.expand is not None:
        if args.names is None:
            ap.error("--expand needs --names: build it with cargo run --release --manifest-path tools/native/uxc-class-names/Cargo.toml -- --lib-dir <nflasha15_unpacked/lib> --out <names.json>")
        names, layouts = load_names(args.names)
        rows = expand_scene(scene_index(args.app_dir), args.expand, layouts, names)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(rows, indent=1), encoding="utf-8")
        for r in rows:
            size = f"{r['w']:g}x{r['h']:g}" if r["w"] is not None and r["h"] is not None else "-"
            print(f"{'  ' * r['depth']}{r['class']} @{r['x']:g},{r['y']:g} {size}"
                  + (f" -> {r['opens']}" if "opens" in r else ""))
        return 0

    primary = decode_corpus(args.app_dir, include_nodes=args.include_nodes)
    output: dict[str, Any] = {"primary": primary}
    if args.compare_dir is not None:
        secondary = decode_corpus(args.compare_dir, include_nodes=args.include_nodes)
        output["secondary_summary"] = secondary["summary"]
        output["cross_body"] = compare_bodies(primary, secondary)

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(output, indent=2), encoding="utf-8")
    print("Primary:", json.dumps(primary["summary"]))
    if "cross_body" in output:
        print("Secondary:", json.dumps(output["secondary_summary"]))
        print("Cross-body:", json.dumps({k: v for k, v in output["cross_body"].items() if k != "differing_containers_sample"}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
