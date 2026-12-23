#!/usr/bin/env python3
"""E9654: Mass firmware-reference + original dmm.ko Unicorn grant verification for D2B units."""
from __future__ import annotations

import hashlib
import json
import os
import re
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from tests import test_idtdmm_d2b_avcam_site_grants as site_grants

D2B_PATH = ROOT / "docs" / "idtdmm-map" / "shards" / "D2B_dmm_opengate_budgets.json"
RECEIPT_PATH = ROOT / "artifacts" / "tests" / "tier1-idtdmm-e9654" / "receipt.json"


def _fw_roots() -> list[Path]:
    base = ROOT / "firmware" / "extracted_Update_ILCE6400V200" / "firmware.tar_unpacked" / "0700_part_image" / "dev"
    return [
        base / "nflasha3_unpacked",
        base / "nflasha15_unpacked" / "lib",
        base / "nflasha15_unpacked" / "bin",
        base / "nflasha15_unpacked" / "codec",
    ]


def scan_firmware_unit_refs(unit_ids: set[int]) -> dict[int, dict]:
    refs: dict[int, dict] = {}
    for root_dir in _fw_roots():
        if not root_dir.exists():
            continue
        for dp, _, fns in os.walk(root_dir):
            for fn in sorted(fns):
                p = Path(dp) / fn
                try:
                    sz = p.stat().st_size
                    if sz < 1024 or sz > 30_000_000:
                        continue
                    data = p.read_bytes()
                except OSError:
                    continue
                n_words = len(data) // 4
                words = struct.unpack(f"<{n_words}I", data[: n_words * 4])
                hits = unit_ids & set(words)
                if not hits:
                    continue
                rel = str(p.relative_to(ROOT)).replace("\\", "/")
                for uid in hits:
                    if uid not in refs:
                        idx = words.index(uid)
                        refs[uid] = {"file": rel, "file_offset": hex(idx * 4)}
    return refs


def parse_mask_rules(note: str) -> list[int]:
    rules = [0, 5]
    m = re.search(r"mask=0x([0-9a-fA-F]+)", note or "")
    if m:
        mask = int(m.group(1), 16)
        for bit in range(64):
            if (mask >> bit) & 1 and bit not in rules:
                rules.append(bit)
                if len(rules) >= 6:
                    break
    return rules


def main() -> int:
    d2b = json.loads(D2B_PATH.read_text(encoding="utf-8"))
    items = d2b["items"]
    non_spec = [x for x in items if x["state"] != "SPEC_READY"]
    unit_ids = {int(x["unit"], 16) for x in non_spec}
    fw_refs = scan_firmware_unit_refs(unit_ids)

    promoted = 0
    kept_non_spec = 0
    records = []

    for x in non_spec:
        uid = int(x["unit"], 16)
        ref = fw_refs.get(uid)
        note = x.get("note") or ""
        rules = parse_mask_rules(note)
        grant_ok = None
        for r in rules:
            g = site_grants._grant(uid, 1, 0, r)
            if g["ret"] == 0 and g["extents"]:
                pa, sz = g["extents"][0]
                if pa > 0 and sz > 0:
                    grant_ok = {"rule": r, "handle": g["handle"], "pa": hex(pa), "size": sz}
                    break

        if ref is not None and grant_ok is not None:
            prev_state = x["state"]
            x["state"] = "SPEC_READY"
            ev = x.setdefault("evidence", [])
            if "E9654" not in ev:
                ev.append("E9654")
            x["note"] = (
                f"{note} E9654: literal ref in {ref['file']}@{ref['file_offset']}; "
                f"dmm.ko Alloc(rule={grant_ok['rule']}) -> PA {grant_ok['pa']}, "
                f"size={grant_ok['size']}B, handle=0x{grant_ok['handle']:x}."
            ).strip()
            promoted += 1
            records.append({
                "unit": x["unit"],
                "prev_state": prev_state,
                "new_state": "SPEC_READY",
                "fw_ref": ref,
                "grant": grant_ok,
            })
        else:
            kept_non_spec += 1
            records.append({
                "unit": x["unit"],
                "prev_state": x["state"],
                "new_state": x["state"],
                "fw_ref": ref,
                "grant": grant_ok,
            })

    # Recompute summary
    counts = {"UNMAPPED": 0, "LOCATED": 0, "DECOMPILED": 0, "SPEC_READY": 0}
    for x in items:
        counts[x["state"]] += 1
    d2b["summary"] = {
        "total": len(items),
        "unmapped": counts["UNMAPPED"],
        "located": counts["LOCATED"],
        "decompiled": counts["DECOMPILED"],
        "spec_ready": counts["SPEC_READY"],
    }
    D2B_PATH.write_text(json.dumps(d2b, indent=2) + "\n", encoding="utf-8")

    receipt = {
        "evidence": "E9654",
        "non_spec_checked": len(non_spec),
        "promoted_to_spec_ready": promoted,
        "kept_non_spec": kept_non_spec,
        "summary": d2b["summary"],
        "records": records,
    }
    receipt_bytes = (json.dumps(receipt, indent=2) + "\n").encode("utf-8")
    RECEIPT_PATH.parent.mkdir(parents=True, exist_ok=True)
    RECEIPT_PATH.write_bytes(receipt_bytes)
    print(f"E9654 D2B: promoted={promoted}, kept_non_spec={kept_non_spec}, summary={d2b['summary']}")
    print(f"Receipt sha256={hashlib.sha256(receipt_bytes).hexdigest()[:16]} -> {RECEIPT_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
