#!/usr/bin/env python3
"""Declarative ``.uxc`` / ``.uxd`` binary patcher and live ``libObj.so`` Unicorn 2.1.4 verifier.

Supports declarative JSON patch specs over ``uxc_codec`` containers:
  - ``inject_widget``       : insert a new widget node into a ``0x7e`` scene slot (fail-closed duplicate ``instance_hash`` check)
  - ``update_widget``       : update class/style/sub_flags/properties on an existing widget node
  - ``remove_widget``       : remove a widget node by ``instance_hash``
  - ``inject_sec2_override``: add/update a Section-2 state-override target in a ``0x7e`` scene slot
  - ``patch_string``        : replace a ``0x1e`` UTF-8 string record (preserving slot ``res_id``)
  - ``patch_color``         : replace a ``0x3a`` RGBA8888 color record
  - ``patch_style``         : patch fields of a ``0x26`` ``alcor::FontAttribute`` style record

With ``--verify-unicorn``, loads unmodified canonical ILCE-6400 2.00 ``libObj.so``
(``60ffd2b0...``) in Unicorn 2.1.4 and executes ``0x0079dc40``/``0x0079dc9c``,
``0x0079d5a4``, ``0x005c31a8``, ``0x005c3300``, and ``0x005c21f0`` directly against
the patched container bytes, failing closed on any fault, mismatch, or unexpected import.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import struct
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.a6400 import uxc_codec as codec


class UxcPatchError(ValueError):
    """Fail-closed declarative patch validation or verification error."""


def _parse_u32(val: int | str) -> int:
    if isinstance(val, int):
        v = val
    elif isinstance(val, str):
        v = int(val, 0)
    else:
        raise UxcPatchError(f"expected int or hex string, got {val!r}")
    if not (0 <= v <= 0xFFFFFFFF):
        raise UxcPatchError(f"u32 out of range: {val!r}")
    return v


def _normalize_typed_arg(arg: dict[str, Any]) -> dict[str, Any]:
    kind = arg.get("kind")
    if kind in ("vec2", "vec3", "quad"):
        vals = [_normalize_typed_arg(v) for v in arg["val"]]
        out = dict(arg)
        out["val"] = vals
        out["raw"] = codec.encode_typed_value(out)
        out["has_ref"] = any(bool(v.get("has_ref")) for v in vals)
        return out
    out = dict(arg)
    if kind in ("u32", "u16", "u8", "i32", "i16", "i8", "ref") and isinstance(out.get("val"), str):
        out["val"] = int(out["val"], 0)
    if "tag" in out and isinstance(out["tag"], str):
        out["tag"] = int(out["tag"], 0)
    out["raw"] = codec.encode_typed_value(out)
    out["has_ref"] = (kind == "ref")
    return out


def _normalize_prop(prop: dict[str, Any]) -> dict[str, Any]:
    pid = _parse_u32(prop["prop_id"])
    args = [_normalize_typed_arg(a) for a in prop.get("args", [])]
    return {
        "prop_id": pid,
        "argc": len(args),
        "args": args,
        "has_ref": any(bool(a.get("has_ref")) for a in args),
    }


def _get_scene_record(container: codec.UxcContainer, slot: int) -> dict[str, Any]:
    if not (0 <= slot < len(container.records)):
        raise UxcPatchError(f"slot {slot} out of range (0..{len(container.records) - 1})")
    raw = container.records[slot]
    if raw is None:
        raise UxcPatchError(f"slot {slot} is sparse/empty")
    return codec.decode_scene_record(raw, expected_slot=slot)


def apply_operation(container: codec.UxcContainer, op_spec: dict[str, Any]) -> dict[str, Any]:
    """Apply one declarative patch operation in-place on ``container`` (fail-closed)."""
    op = op_spec.get("op")
    slot = int(op_spec["slot"])

    if op == "inject_widget":
        scene = _get_scene_record(container, slot)
        inst_h = _parse_u32(op_spec["instance_hash"])
        if any(n["instance_hash"] == inst_h for n in scene["nodes"]):
            raise UxcPatchError(f"duplicate instance_hash 0x{inst_h:08x} already exists in slot {slot}")
        if len(scene["nodes"]) >= 127:
            raise UxcPatchError(f"slot {slot} already at max 127 nodes")
        new_node = {
            "index": len(scene["nodes"]),
            "class_hash": _parse_u32(op_spec["class_hash"]),
            "instance_hash": inst_h,
            "style_hash": _parse_u32(op_spec.get("style_hash", 0)),
            "sub_flags": int(op_spec.get("sub_flags", 0)) & 0xFF,
            "props": [_normalize_prop(p) for p in op_spec.get("props", [])],
        }
        new_node["prop_count"] = len(new_node["props"])
        ins_idx = op_spec.get("insert_index")
        if ins_idx is None:
            scene["nodes"].append(new_node)
        else:
            idx = int(ins_idx)
            if not (0 <= idx <= len(scene["nodes"])):
                raise UxcPatchError(f"insert_index {idx} out of bounds for slot {slot}")
            scene["nodes"].insert(idx, new_node)
        scene["node_count"] = len(scene["nodes"])
        container.records[slot] = codec.encode_scene_record(scene)
        return {"op": op, "slot": slot, "instance_hash": f"0x{inst_h:08x}", "node_count": scene["node_count"]}

    if op == "update_widget":
        scene = _get_scene_record(container, slot)
        inst_h = _parse_u32(op_spec["instance_hash"])
        matches = [n for n in scene["nodes"] if n["instance_hash"] == inst_h]
        if not matches:
            raise UxcPatchError(f"instance_hash 0x{inst_h:08x} not found in slot {slot}")
        node = matches[0]
        if "class_hash" in op_spec:
            node["class_hash"] = _parse_u32(op_spec["class_hash"])
        if "style_hash" in op_spec:
            node["style_hash"] = _parse_u32(op_spec["style_hash"])
        if "sub_flags" in op_spec:
            node["sub_flags"] = int(op_spec["sub_flags"]) & 0xFF
        rm_ids = {_parse_u32(x) for x in op_spec.get("remove_prop_ids", [])}
        if rm_ids:
            node["props"] = [p for p in node["props"] if p["prop_id"] not in rm_ids]
        for p_spec in op_spec.get("set_props", []):
            np = _normalize_prop(p_spec)
            replaced = False
            for i, existing in enumerate(node["props"]):
                if existing["prop_id"] == np["prop_id"]:
                    node["props"][i] = np
                    replaced = True
                    break
            if not replaced:
                node["props"].append(np)
        node["prop_count"] = len(node["props"])
        container.records[slot] = codec.encode_scene_record(scene)
        return {"op": op, "slot": slot, "instance_hash": f"0x{inst_h:08x}", "prop_count": node["prop_count"]}

    if op == "remove_widget":
        scene = _get_scene_record(container, slot)
        inst_h = _parse_u32(op_spec["instance_hash"])
        before = len(scene["nodes"])
        scene["nodes"] = [n for n in scene["nodes"] if n["instance_hash"] != inst_h]
        if len(scene["nodes"]) == before:
            raise UxcPatchError(f"instance_hash 0x{inst_h:08x} not found in slot {slot}")
        scene["node_count"] = len(scene["nodes"])
        container.records[slot] = codec.encode_scene_record(scene)
        return {"op": op, "slot": slot, "instance_hash": f"0x{inst_h:08x}", "node_count": scene["node_count"]}

    if op == "inject_sec2_override":
        scene = _get_scene_record(container, slot)
        state_h = _parse_u32(op_spec["state_hash"])
        inst_h = _parse_u32(op_spec["instance_hash"])
        replace = bool(op_spec.get("replace", False))
        new_props = [_normalize_prop(p) for p in op_spec.get("props", [])]
        new_target = {
            "instance_hash": inst_h,
            "prop_count": len(new_props),
            "props": new_props,
        }
        groups = scene["sec2_groups"]
        grp = next((g for g in groups if g["state_hash"] == state_h), None)
        if grp is None:
            grp = {"state_hash": state_h, "target_count": 0, "targets": []}
            groups.append(grp)
        existing_idx = next((i for i, t in enumerate(grp["targets"]) if t["instance_hash"] == inst_h), None)
        if existing_idx is not None:
            if not replace:
                raise UxcPatchError(
                    f"duplicate sec2 target 0x{inst_h:08x} in state 0x{state_h:08x} slot {slot}"
                )
            grp["targets"][existing_idx] = new_target
        else:
            grp["targets"].append(new_target)
        grp["target_count"] = len(grp["targets"])
        scene["sec2_group_count"] = len(groups)
        container.records[slot] = codec.encode_scene_record(scene)
        return {
            "op": op,
            "slot": slot,
            "state_hash": f"0x{state_h:08x}",
            "instance_hash": f"0x{inst_h:08x}",
            "sec2_group_count": scene["sec2_group_count"],
        }

    if op == "patch_string":
        if not (0 <= slot < len(container.records)) or container.records[slot] is None:
            raise UxcPatchError(f"string slot {slot} missing/sparse")
        old = codec.decode_string_record(container.records[slot])
        container.records[slot] = codec.encode_string_record(old["res_id"], str(op_spec["text"]))
        return {"op": op, "slot": slot, "res_id": f"0x{old['res_id']:08x}"}

    if op == "patch_color":
        if not (0 <= slot < len(container.records)) or container.records[slot] is None:
            raise UxcPatchError(f"color slot {slot} missing/sparse")
        old = codec.decode_color_record(container.records[slot])
        container.records[slot] = codec.encode_color_record(old["res_id"], op_spec["rgba"])
        return {"op": op, "slot": slot, "res_id": f"0x{old['res_id']:08x}", "rgba": list(op_spec["rgba"])}

    if op == "patch_style":
        if not (0 <= slot < len(container.records)) or container.records[slot] is None:
            raise UxcPatchError(f"style slot {slot} missing/sparse")
        rec = codec.decode_style_record(container.records[slot])
        for key in ("font_id", "font_size", "font_width", "fore_color_rgba"):
            if key in op_spec:
                rec[key] = op_spec[key]
        container.records[slot] = codec.encode_style_record(rec)
        return {"op": op, "slot": slot, "res_id": f"0x{rec['res_id']:08x}"}

    raise UxcPatchError(f"unsupported patch operation: {op!r}")


def apply_patch_spec(
    raw_bytes: bytes,
    spec: dict[str, Any],
    *,
    target_name: str | None = None,
) -> tuple[bytes, list[dict[str, Any]]]:
    """Decode ``raw_bytes``, apply all matching operations from ``spec``, and re-encode."""
    container = codec.decode_container(raw_bytes)
    ops = spec.get("operations", [])
    if not isinstance(ops, list) or not ops:
        raise UxcPatchError("patch spec must contain a non-empty 'operations' list")

    applied: list[dict[str, Any]] = []
    for op_spec in ops:
        op_target = op_spec.get("target")
        if op_target is not None and target_name is not None and op_target != target_name:
            continue
        applied.append(apply_operation(container, op_spec))

    if not applied:
        raise UxcPatchError(f"no operations matched target={target_name!r}")

    patched = codec.encode_container(container)
    # Fail-closed self-check: decode every modified record back cleanly
    verify_c = codec.decode_container(patched)
    if len(verify_c.records) != len(container.records):
        raise UxcPatchError("post-patch entry_count mismatch")
    return patched, applied


def verify_patched_container_unicorn(
    patched_bytes: bytes,
    *,
    libobj_path: Path | None = None,
    runner: Any = None,
) -> dict[str, Any]:
    """Execute unmodified canonical ILCE-6400 2.00 ``libObj.so`` in Unicorn 2.1.4 against
    ``patched_bytes``, verifying container check, slot lookup, property parsing (0x005c31a8),
    Section-2 target parsing (0x005c3300), and Q16.16->f32 conversion (0x005c21f0)."""
    from tools.research import uxcscn_phase1_verify as p1
    from tools.research import uxcscn_phase2_verify as p2

    if runner is None:
        if libobj_path is None:
            libobj_path = p1.resolve_nflasha15_root(ROOT) / "lib" / "libObj.so"
        runner = p2.LibObjPhase2Runner(libobj_path)

    if len(patched_bytes) > p2.DATA_SIZE:
        raise UxcPatchError(f"patched container {len(patched_bytes)} B exceeds Unicorn DATA_SIZE {p2.DATA_SIZE}")

    hdr = codec.parse_container_header(patched_bytes)
    runner.uc.mem_write(p2.DATA_BASE, patched_bytes)

    # 1. Verify container magic/header via unmodified libObj.so 0x0079dc40 / 0x0079dc9c
    check_fn = p1.LIBOBJ_FN_CHECK_UXC if hdr.magic == codec.MAGIC_UXC else p1.LIBOBJ_FN_CHECK_UXD
    check_ret = runner.call_thumb(check_fn, p2.DATA_BASE, len(patched_bytes))
    if check_ret != 1:
        raise UxcPatchError(f"libObj.so container check 0x{check_fn:08x} returned {check_ret} != 1")

    # 2. Verify 100% of slot offsets via unmodified libObj.so 0x0079d5a4
    inner_ptr = p2.DATA_BASE + 8
    slots_checked = 0
    valid_slots = 0
    props_checked = 0
    sec2_targets_checked = 0
    q16_checked = 0

    out_len_ptr = p2.HEAP_BASE + 0x100
    q16_ptr = p2.HEAP_BASE + 0x110

    for idx in range(hdr.entry_count):
        expected_rel = codec.lookup_entry_offset(patched_bytes, hdr, idx)
        expected_ptr = 0 if expected_rel is None else (p2.DATA_BASE + hdr.data_base + expected_rel)
        live_ptr = runner.call_thumb(p1.LIBOBJ_FN_ENTRY_PTR, inner_ptr, idx)
        if live_ptr != expected_ptr:
            raise UxcPatchError(
                f"libObj.so 0x0079d5a4 slot {idx} mismatch: live=0x{live_ptr:08x} != expected=0x{expected_ptr:08x}"
            )
        slots_checked += 1
        if expected_rel is None:
            continue
        valid_slots += 1
        fpos = hdr.data_base + expected_rel
        # Determine record span
        next_rel = None
        for j in range(idx + 1, hdr.entry_count):
            r2 = codec.lookup_entry_offset(patched_bytes, hdr, j)
            if r2 is not None:
                next_rel = r2
                break
        fend = len(patched_bytes) if next_rel is None else (hdr.data_base + next_rel)
        rec = patched_bytes[fpos:fend]

        if len(rec) >= 4 and rec[3] == 0x7E:
            scene = codec.decode_scene_record(rec, expected_slot=idx)
            # 3. Verify EVERY non-ref Section-1 property via unmodified libObj.so 0x005c31a8 (skip_apply=1)
            for node in scene["nodes"]:
                for prop in node["props"]:
                    p_addr = p2.DATA_BASE + fpos + prop["rec_offset"]
                    if not prop["has_ref"]:
                        runner.uc.mem_write(out_len_ptr, struct.pack("<I", 0))
                        ret_p = runner.call_thumb(
                            p2.LIBOBJ_FN_PARSE_PROP,
                            0,
                            p_addr,
                            0,
                            0,
                            stack_args=(out_len_ptr, 0, 1),
                        )
                        if ret_p != 1:
                            raise UxcPatchError(
                                f"libObj.so 0x005c31a8 returned {ret_p} at slot {idx} prop 0x{prop['prop_id']:08x}"
                            )
                        got_len = struct.unpack("<I", runner.uc.mem_read(out_len_ptr, 4))[0]
                        if got_len != prop["byte_len"]:
                            raise UxcPatchError(
                                f"libObj.so 0x005c31a8 len mismatch at slot {idx} prop 0x{prop['prop_id']:08x}: "
                                f"{got_len} != {prop['byte_len']}"
                            )
                        props_checked += 1
                    # 5. Verify Q16.16 -> f32 via unmodified libObj.so 0x005c21f0
                    def _check_q16(arg: dict[str, Any]) -> None:
                        nonlocal q16_checked
                        if arg.get("kind") == "q16":
                            runner.uc.mem_write(q16_ptr, struct.pack("<i", int(arg["raw_i32"])))
                            live_f32_bits = runner.call_thumb(p2.LIBOBJ_FN_Q16_TO_F32, q16_ptr)
                            exp_f32_bits = struct.unpack("<I", struct.pack("<f", arg["raw_i32"] / 65536.0))[0]
                            if live_f32_bits != exp_f32_bits:
                                raise UxcPatchError(
                                    f"libObj.so 0x005c21f0 mismatch: 0x{live_f32_bits:08x} != 0x{exp_f32_bits:08x}"
                                )
                            q16_checked += 1
                        elif arg.get("kind") in ("vec2", "vec3", "quad"):
                            for sub in arg["val"]:
                                _check_q16(sub)

                    for a in prop["args"]:
                        _check_q16(a)

            # 4. Verify EVERY non-ref Section-2 target via unmodified libObj.so 0x005c3300
            for grp in scene["sec2_groups"]:
                for tgt in grp["targets"]:
                    if tgt["has_ref"]:
                        continue
                    t_addr = p2.DATA_BASE + fpos + tgt["rec_offset"]
                    mismatch_hash = (tgt["instance_hash"] ^ 1) & 0xFFFFFFFF
                    runner.uc.mem_write(out_len_ptr, struct.pack("<I", 0))
                    ret_s2 = runner.call_thumb(
                        p2.LIBOBJ_FN_PARSE_SEC2_TARGET,
                        0,
                        mismatch_hash,
                        0,
                        t_addr,
                        stack_args=(0, out_len_ptr),
                    )
                    if ret_s2 != 0:
                        raise UxcPatchError(
                            f"libObj.so 0x005c3300 returned {ret_s2} at slot {idx} target 0x{tgt['instance_hash']:08x}"
                        )
                    got_len2 = struct.unpack("<I", runner.uc.mem_read(out_len_ptr, 4))[0]
                    if got_len2 != tgt["byte_len"]:
                        raise UxcPatchError(
                            f"libObj.so 0x005c3300 len mismatch at slot {idx} target 0x{tgt['instance_hash']:08x}: "
                            f"{got_len2} != {tgt['byte_len']}"
                        )
                    sec2_targets_checked += 1

    if runner.unexpected_ext:
        raise UxcPatchError(f"unexpected external imports during live replay: {runner.unexpected_ext}")

    return {
        "libobj_sha256": runner.sha256,
        "container_check_ok": True,
        "slots_checked": slots_checked,
        "valid_slots": valid_slots,
        "props_checked_0x005c31a8": props_checked,
        "sec2_targets_checked_0x005c3300": sec2_targets_checked,
        "q16_checked_0x005c21f0": q16_checked,
        "unexpected_external_imports": 0,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Declarative .uxc/.uxd patcher with live libObj.so Unicorn verification")
    ap.add_argument("--input", type=Path, required=True, help="Input .uxc/.uxd file")
    ap.add_argument("--spec", type=Path, required=True, help="Declarative JSON patch spec")
    ap.add_argument("--output", type=Path, required=True, help="Output patched .uxc/.uxd file")
    ap.add_argument("--target", type=str, default=None, help="Optional target filename filter (defaults to input basename)")
    ap.add_argument("--verify-unicorn", action="store_true", help="Verify patched output with unmodified libObj.so in Unicorn 2.1.4")
    ap.add_argument("--libobj", type=Path, default=None, help="Optional explicit path to canonical libObj.so")
    ap.add_argument("--receipt", type=Path, default=None, help="Optional LF-only JSON receipt output path")
    args = ap.parse_args(argv)

    raw_in = args.input.read_bytes()
    spec = json.loads(args.spec.read_text(encoding="utf-8"))
    target_name = args.target if args.target is not None else args.input.name
    patched, applied = apply_patch_spec(raw_in, spec, target_name=target_name)

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes(patched)

    report: dict[str, Any] = {
        "input_file": args.input.name,
        "input_bytes": len(raw_in),
        "input_sha256": hashlib.sha256(raw_in).hexdigest(),
        "output_file": args.output.name,
        "output_bytes": len(patched),
        "output_sha256": hashlib.sha256(patched).hexdigest(),
        "applied_operations": applied,
    }

    if args.verify_unicorn:
        report["unicorn_verify"] = verify_patched_container_unicorn(patched, libobj_path=args.libobj)

    if args.receipt is not None:
        args.receipt.parent.mkdir(parents=True, exist_ok=True)
        args.receipt.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")

    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
