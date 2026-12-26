"""E3600018. Python harness glue for reproducible Wave 4b string replays and controls."""
from __future__ import annotations

from dataclasses import replace
from hashlib import sha256
import json

from tools.research import _vcdcodec_string_replay as probe
from tools.research import cxd_mips32_isa as cxd
from tools.research._vcdcodec_string_replay import Case, Reader, Writes, require, words_at

PART_SHA = "d9b18b0749f37398757e40c8e2512227967c255a2b6d26377bf25fd20d0f487b"
SPU = 0x80006CEC
SIGNAL_STRING = 0x80170144
PAIR_STRINGS = (0x80191B90, 0x80191BAC)
MAIL_RESULTS = {
    0x80028A40: (0x802EAC70, 0x80172624, 0x5DA),
    0x8003070C: (0x802EAD90, 0x80173700, 0x1FA),
    0x80043B28: (0x802EAF3C, 0x80174B1C, 0x1A2),
}
PARSE_MASKS = {0x80156DD8: 0xC00, 0x80158F00: 0x1800000}


def check_part(rows: list) -> None:
    data = "".join(json.dumps(row, separators=(",", ":")) + "\n" for row in rows).encode()
    require(len(rows) == 16 and len(data) == 1652 and sha256(data).hexdigest() == PART_SHA,
            "Expected the original sixteen Wave 4b string rows in ledger order")


def compare(reader: Reader, case: Case, endpoint: int, targets: tuple[int, ...] = ()):
    reference = reader.reference(case)
    require(reference["status"] == "STOP_BEFORE" and reference["pc"] == endpoint,
            f"Entry {case.entry:#x} args {case.args}: {reference['status']} at "
            f"{reference['pc']:#x}, wanted {endpoint:#x}")
    return reader.verify(case, reference, strings=targets)


def entry_case(reader: Reader, base: Writes, row: list) -> dict:
    target, _, entry, recipe = row
    va = int(entry, 16)
    fields = dict(kv.split("=", 1) for kv in recipe.split(";"))
    args = tuple(int(value, 16) for value in fields["args"].split(","))
    fill, hook = int(fields["fill"], 16), int(fields["hook"], 16)
    legacy = probe.frame(va, args, fill, base, complete=False)
    case = probe.frame(va, args, fill, base, complete=True)
    if va in probe.LEGACY_READS:
        # The old sparse object must still fail before the relevant assertion.
        failure = reader.reference(legacy)
        require(failure["status"] == "RD_FAIL", f"Expected an unresolved legacy load from {va:#x}")
        location = (failure["pc"], probe.fault_address(reader._words, failure))
        require(location == probe.LEGACY_READS[va], f"Legacy load changed at {va:#x}")
    else:
        require(case == legacy, f"Unexpected changes to the recorded inputs at {va:#x}")
    receipt = compare(reader, case, hook, (int(target, 16),))
    if va in probe.LEGACY_READS:
        receipt["legacy_read_failure"] = list(map(hex, location))
    return receipt


def read_word(reader: Reader, va: int) -> int:
    return int.from_bytes(reader.uc.mem_read(va & 0x1FFFFFFF, 4), "little")


def pair_controls(reader: Reader, base: Writes) -> list:
    case = probe.frame(probe.PAIR, probe.PAIR_ARGS, probe.SUB, base, complete=True)
    window = cxd.MipsWindow(probe.ASSERT | {probe.PAIR_READY}, probe.STACK)
    receipts = []
    for count in (0, 1, 2, 3):
        trial = replace(case, writes=case.writes + words_at({probe.COUNT2: count}), window=window)
        receipt = compare(reader, trial, SPU if count < 2 else probe.PAIR_READY,
                          PAIR_STRINGS if count < 2 else ())
        if count < 2:
            require(receipt["args"][:3] == list(map(hex, (*PAIR_STRINGS, 0x53 + count))),
                    "PairSeg expression, filename or line changed")
        left = read_word(reader, probe.COUNT2)
        require(read_word(reader, probe.COUNT1) == 0 and left == max(0, count - 2),
                "PairSeg primary or secondary count differs")
        receipts.append(dict(receipt, supplied=count, remaining=left))
    return receipts


def signal_controls(reader: Reader, base: Writes) -> list:
    receipts = []
    for count, remaining in ((0, 0), (0, 1), (1, 0), (1, 1)):
        case = probe.signal(base, count, remaining)
        endpoint = SPU if count or remaining else probe.SIGNAL_DONE
        receipt = compare(reader, case, endpoint, (SIGNAL_STRING,))
        if endpoint == SPU:
            require(receipt["args"][:3] == ["0x80170144", "0x80170094", "0x16d"],
                    "Expected the original semaphore assertion")
            require(reader.uc.reg_read(reader.mc.UC_MIPS_REG_V0) == 0xFFFFFFD5,
                    "Expected the native full-count error")
        require(read_word(reader, probe.COUNT1) == 1, "Unexpected post-signal count")
        receipts.append(dict(receipt, initial=count, extra=remaining))
    return receipts


def mail_controls(reader: Reader, base: Writes) -> dict:
    hits = {}
    for entry, valid in MAIL_RESULTS.items():
        case = probe.frame(entry, (probe.OBJECT, 0, 0, 0), 0, base, complete=True)
        for identifier in (*range(24), 0xFFFF):
            expected = valid if 1 <= identifier <= 22 else (0x801706B0, 0x80170610, 0x77)
            trial = replace(case, writes=case.writes + words_at({probe.SUB: identifier}))
            row = compare(reader, trial, SPU, expected[:2])
            require(row["args"][:3] == list(map(hex, expected)), f"Unexpected ID path {entry:#x}/{identifier}")
            key = row["args"][0]
            hits[key] = hits.get(key, 0) + 1
    return hits


def parse_controls(reader: Reader) -> dict:
    """Remove the diagnostic condition. Require complete, agreeing ABI returns without warmup."""
    counts = {}
    for entry, mask in PARSE_MASKS.items():
        parent, command, payload = probe.SUB, probe.SUB + 0x1000, probe.SUB + 0x2000
        args = (probe.OBJECT, 0, 0, 0)
        values = (0, *(1 << i for i in range(32)), cxd.MASK, mask, mask ^ cxd.MASK)
        for value in values:
            data = words_at({probe.OBJECT + probe.PARENTS[entry]: parent, parent + 0x3C: command,
                             command + 4: payload, payload + 8: value})
            expected = int(bool(value & mask))
            result = cxd.run_cxd_mips_py(reader._words, len(reader.raw), entry, *args, mem_writes=data, max_steps=64)
            ok, actual, _ = reader.run(entry, *args, mem_writes=data, max_steps=64)
            require(ok and result["status"] == "OK" and actual == result["v0"] == expected,
                    f"Parse flag disagreement for {entry:#x}/{value:#x}")
        counts[hex(entry)] = dict(mask=hex(mask), trials=len(values))
    return counts


def audit(reader: Reader, base: Writes, rows: list, *, reverse: bool = False) -> dict:
    check_part(rows)
    observed = {}
    for row in reversed(rows) if reverse else rows:
        if row[1] == "FN_ENTRY_ASSERT":
            observed[row[0]] = entry_case(reader, base, row)
        else:
            require(row == ["0x80170144", "LUI_ADDIU_W64", "0x8011b8a4", "0x8011b8bc"],
                    "Unexpected materialization window")
            case = probe.signal(base, 1, 0, materialize=True)
            data = compare(reader, case, probe.SIGNAL_END, (SIGNAL_STRING,))
            require(data["args"][0] == row[0], "Expected the generated address in a0")
            observed[row[0]] = data
    require(len(observed) == 16 and sum("legacy_read_failure" in x for x in observed.values()) == 7,
            "Incomplete diagnostic audit")
    return dict(vcd_sha256=cxd.VCD_SHA256, part_sha256=PART_SHA, observed=observed,
                pairs=pair_controls(reader, base), signal=signal_controls(reader, base),
                message_ids=mail_controls(reader, base), parse_flags=parse_controls(reader))
