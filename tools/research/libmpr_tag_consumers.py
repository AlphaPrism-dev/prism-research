#!/usr/bin/env python3
"""Verify tag-pointer handoffs to the ILCE-6400 diagnostic text consumers (E9650)."""
from __future__ import annotations

import argparse
import bisect
import hashlib
import json
from pathlib import Path

from project_paths import PROJECT_ROOT
from tools.research import elf_tag_xrefs as xref
from tools.research import libmpr_abi_replay as abi
from tools.research.libmpr_process_scope import DEV, FILES

MAP = PROJECT_ROOT / "docs/libmpr-map"
SHARD = "M9R_residue.json"
EVIDENCE = "E9650"
LEDGER = "diagnostic-tag-consumers.jsonl"
XREF_SHA256 = "edf7dbe837fecc68edee1f540a416093dd241831723c1f283721edc0c9b894d5"

# Entry VA -> AAPCS argument register. See E9650 for the consumers and gates.
CONSUMERS = {
    0x1938BA: 0,
    0x339C3C: 0,
    0x33FC0C: 0,
    0x34E80E: 0,
    0x4EAD1C: 0,
    0x638324: 0,
    0x6CDA8C: 0,
    0x7CB218: 1,
    0x7CCE48: 0,
}
MAX_SPAN = 48


def hexva(address: int) -> str:
    return f"0x{address:08x}"


def handoff(decoder: xref.FlowDecoder, flow: xref.Flow, load: xref.Insn) -> tuple | None:
    """Follow copies within one straight-line path to its first call."""
    arm = decoder.A
    unconditional = (arm.ARM_CC_AL, arm.ARM_CC_INVALID)
    if load.cc not in unconditional:
        return None
    carrying = {load.operands[0][1]}
    pc = load.addr + load.size
    while carrying:
        insn = flow.insns.get(pc)
        if (insn is None or insn.cc not in unconditional or insn.insn_id == arm.ARM_INS_IT
                or insn.mnemonic in ("svc", "bkpt", "udf", "hvc", "smc")):
            break
        ops = insn.operands
        if insn.insn_id in (arm.ARM_INS_BL, arm.ARM_INS_BLX):
            # These consumers have Thumb entries. Only BL can call them directly.
            if insn.insn_id == arm.ARM_INS_BL and ops[0][0] == "imm":
                consumer = ops[0][1]
                arg = CONSUMERS.get(consumer)
                if arg in carrying:
                    return pc, consumer, arg
            break
        next_pc = pc + insn.size
        if insn.succs != (next_pc,) or next_pc - load.addr > MAX_SPAN:
            break
        copied = (insn.insn_id == arm.ARM_INS_MOV and len(ops) == 2
                  and ops[0][0] == ops[1][0] == "reg" and ops[1][1] in carrying
                  and insn.op_str.count(",") == 1)
        carrying.difference_update(insn.writes)
        if copied:
            carrying.add(ops[0][1])
        pc = next_pc
    return None


def witness(decoder: xref.FlowDecoder, context: xref.Context, ref: list) -> dict | None:
    site, kind, load, movt, target, owner, *_ = ref
    if kind != "thumb_ldr_literal_reloc" or site != load or movt is not None:
        return None
    address, function, string = (int(value, 16) for value in (site, owner, target))
    boundary = bisect.bisect_right(context.boundaries, address)
    if boundary >= len(context.boundaries):
        return None
    flow = decoder.decode(function, context.boundaries[boundary], True)
    insn = flow.insns.get(address)
    if insn is None or insn.insn_id != decoder.A.ARM_INS_LDR or len(insn.operands) != 2:
        return None
    reg = insn.operands[0][1]
    checked = xref.verify(decoder, context, xref.Candidate(kind, address, address, reg, string))
    if not checked["verified"] or checked["function"] != owner:
        return None
    transfer = handoff(decoder, flow, insn)
    if transfer is None:
        return None
    call, consumer, arg = transfer
    literal = ((address + 4) & ~3) + insn.operands[1][3]
    return {"function": owner, "load": site, "literal": hexva(literal), "string": target,
            "call": hexva(call), "consumer": hexva(consumer), "argument": arg}


def build(tree: Path, map_dir: Path) -> list[dict]:
    rel_path, expected_sha = FILES["libmpr"]
    data = (tree / rel_path).read_bytes()
    ledger = (map_dir / "tag-xrefs.jsonl").read_bytes().replace(b"\r\n", b"\n")
    if hashlib.sha256(data).hexdigest() != expected_sha:
        raise SystemExit("The input is not the pinned ILCE-6400 updater libmpr.so")
    if hashlib.sha256(ledger).hexdigest() != XREF_SHA256:
        raise SystemExit("The input is not the pinned E2742 cross-reference ledger")
    entries = [json.loads(line) for line in ledger.splitlines()]
    if entries[0]["code_ref_columns"] != list(xref.CODE_REF_COLUMNS):
        raise SystemExit("Unexpected cross-reference columns")
    shard = json.loads((map_dir / "shards" / SHARD).read_bytes())
    tags = {entry["tag"] for entry in shard["tags"]}
    image = xref.Image(data)
    context = xref.build_context(image)
    decoder = xref.FlowDecoder(image)
    strings = xref.collect_tag_strings(data, image.sections)
    rows = []
    for entry in entries[1:]:
        tag = entry["tag"]
        if tag not in tags:
            continue
        for ref in entry.get("code_refs", []):
            if tag not in strings.suffix_tags(int(ref[4], 16)):
                raise SystemExit(f"Tag at {ref[4]} differs from the E2742 ledger")
            found = witness(decoder, context, ref)
            if found is not None:
                rows.append({"tag": tag, **found})
                break
    header = {"schema": "libmpr-diagnostic-tag-consumers-v1", "evidence": EVIDENCE,
              "image_sha256": expected_sha, "xref_sha256": XREF_SHA256, "rows": len(rows)}
    return [header, *rows]


def replay(tree: Path) -> int:
    """Reach the first input-byte read with no serviced imports or synthetic returns."""
    rel_path, expected_sha = FILES["libmpr"]
    lib = abi.load_lib(tree / rel_path)
    if hashlib.sha256(lib.data).hexdigest() != expected_sha:
        raise SystemExit("The input is not the pinned ILCE-6400 updater libmpr.so")
    for entry, arg in CONSUMERS.items():
        stop, byte_reg, pointer_reg, advance = {
            0x33FC0C: (0x33FBEA, 0, 5, 0),
            0x339C3C: (0x339A70, 0, 4, 0),
        }.get(entry, (0x7CBF52, 4, 5, 1))
        for value in (0x41, 0x7A):
            machine = abi.Machine(lib)
            string = machine.put(bytes((value, 0)))
            obj = machine.alloc(20)
            if entry == 0x638324:
                machine.w32(machine.r32(0x638338), obj)
            if entry == 0x6CDA8C:
                obj = machine.r32(0x6CDA9C)
            machine.uc.mem_write(obj + 8, b"\x01")
            if entry in (0x33FC0C, 0x339C3C):
                flag_literal = 0x33F5B8 if entry == 0x33FC0C else 0x33988C
                machine.uc.mem_write(machine.r32(flag_literal), b"\x01")
            machine.add_internal_stop(stop, "first-byte-read")
            args = [obj, string] if arg == 1 else [string, 1]
            result = machine.call(entry, args, limit=128)
            if (result["stop"] != "internal-stop-stop:first-byte-read" or result["fault"]
                    or result["constructed"] or len(result["events"]) != 1
                    or machine.reg(byte_reg) != value or machine.reg(pointer_reg) != string + advance):
                raise SystemExit(f"Consumer replay failed at {entry:#x}: {result}")
    return 2 * len(CONSUMERS)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("build", "verify", "replay"))
    parser.add_argument("--tree", type=Path, default=DEV)
    parser.add_argument("--out", type=Path, default=MAP / LEDGER)
    args = parser.parse_args(argv)
    if args.command == "replay":
        print(f"replay: {replay(args.tree)} original-code consumer boundary cases")
        return 0
    rows = build(args.tree, MAP)
    output = "".join(json.dumps(row, sort_keys=True) + "\n" for row in rows)
    if args.command == "build":
        args.out.write_text(output, encoding="utf-8")
    elif args.out.read_text(encoding="utf-8") != output:
        raise SystemExit(f"Reconstructed rows differ from {args.out}")
    print(f"{args.command}: {len(rows) - 1} diagnostic tag handoffs")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
