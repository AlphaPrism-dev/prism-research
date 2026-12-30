"""Pair original-code replays with the startup profile of the Python QMP harness."""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path

from tools.research import _avcam_ec_witness as w
from tools.research._avcam_ec_kernel import FRAME, GOT, SOURCE, VECTOR, check
from tools.research._avcam_ec_witness import data_at, register as reg

PROFILE = "357b84547fc620c59f1ecf14eefc71fc3d229896701268895d7b3048df7acbf8"
REFERENCES = {
    "45590bcdc16eb4ab5bb00a0704e0d3e068fa555dad4ed054b7a8f3ae0475363d": "B1",
    "a1b7745f831f6ff0b179e44dac42715e9e5675ec385a16606f952f6727a2b3b4": "B2",
    "911119ad5c0f9d23a6171961a0f4f65b9bc078246ab27616faf9d1105f76bd09": "B3",
}
ROLES = tuple(f"{name}{i:03}" for i in range(90, 116) for name in "bl")
SITES = w.SITES | {
    "hs": 0x63926104, "report": 0x63926ADA, "reply3": 0x63926B68,
    "poll": 0x638E8444, "match": 0x638E85A0, "assign": 0x63D38122, "reportDone": 0x63926C78,
    "modeIn": 0x63BE0CD4, "setAF": 0x63BDF9A4, "afResult": 0x63BDF9B0,
    "afWrite": 0x63BDF9E0, "afDone": 0x63BDFA08, "sync": 0x63B306FC, "portIn": 0x63B3071E,
    "enable": 0x63B30732, "source": 0x63B30B3C, "syncFlag": 0x63B30BD0, "firstResult": 0x63B30C12,
    "echoA": 0x63B30C74, "echoB": 0x63B30C98, "idt": 0x63B2EBA4, "secondFlag": 0x63B2ED60,
    "publish": 0x63B2EE16, "flags": 0x63B8BEDE, "skip": 0x63B8BF62, "before": 0x63BB3B80,
    "gateB": 0x63BB3BCE, "accepted": 0x63BB3BE0, "recordEnd": 0x63B8CF7C,
    "modeStatus": 0x63925B72, "reportReady": 0x63926AE2,
}
SEQ, JOB = 0x64330600, 0x643F0F38
REPLY_BANKS = (0x643AE684, 0x643AF874)
SYNC_BANKS = (0x643F519C, 0x643F5250)
IDT_BANKS = (0x643F5304, 0x643F5B68)


@dataclass(frozen=True)
class Delivery:
    address: int
    packet: bytes


@dataclass(frozen=True)
class Evidence:
    next_frame: w.Expected
    earlier: tuple
    later: tuple
    suppressed: bool


def event(line):
    if not line.endswith(b"\n") or len(line) > 8192:
        raise ValueError("Incomplete or oversized startup record")
    e = json.loads(line)
    if e["id"] not in SITES or e["type"] != "probe_hit" or int(e["va"], 16) != SITES[e["id"]]:
        raise ValueError("Unknown startup probe or address")
    return e


def extract(log: bytes, offset: int, role: str):
    """Keep the partial prior interval separate from the first whole successor."""
    if type(offset) is not int or not 0 < offset < len(log) or log[offset - 1] != 10:
        raise ValueError("Invalid startup cutoff")
    current = event(log[log.rfind(b"\n", 0, offset - 1) + 1:offset])
    frame = int(role[1:])
    if role[0] == "b":
        check(current["id"], "callback", "early release site")
        check((reg(current, 0), reg(current, 3)), (4, 0x63D3CECD), "early release cut")
    else:
        check((current["id"], reg(current, 0)) in (("hs", frame << 8 | 3), ("main", 3)),
              True, "late phase 3 cut")
    rest, successor = [], []
    for _ in range(256):
        begin = offset
        offset = log.find(b"\n", begin, begin + 8192) + 1
        if not offset:
            break
        row = event(log[begin:offset])
        if row["id"] == "arm" and successor:
            return current["id"], rest, successor
        (successor if successor or row["id"] == "arm" else rest).append(row)
    raise ValueError("Missing complete startup interval")


def delivery(rest: list[dict]) -> Delivery | None:
    """Only this external packet may enter the guest from the inter-frame log."""
    selected = []
    for e in rest:
        if e["id"] == "modeIn":
            address = reg(e, 0)
            raw = data_at(e, 0, address, 10)
            if raw[2:4] == b"\x2a\x40":
                selected.append(e)
        if e["id"] in ("setAF", "afResult", "afWrite", "afDone"):
            selected.append(e)
    if not selected:
        return None
    check([e["id"] for e in selected], ["modeIn", "setAF", "afResult", "afWrite", "afDone"],
          "AF command delivery")
    dispatch, handler, result, store, _ = selected
    base = reg(dispatch, 0)
    packet = data_at(dispatch, 0, base, 10)
    check(0x6888E000 <= base <= 0x6888EFF6 and base % 4 == 0, True, "AF message range")
    check((reg(dispatch, 1), packet[:4], packet[5:]), (0x20002, b"\x05\x00\x2a\x40", b"\x00\x00\x80\x00\x00"),
          "observed 0x402a input")
    check((reg(handler, 0), reg(handler, 1), reg(result, 0), reg(store, 5)), (base, 0, 0, base),
          "AF setter route")
    check(data_at(handler, 0, base, 10) == data_at(store, 0, base, 10) == packet, True, "AF packet continuity")
    return Delivery(base, packet)


def earlier(rest, frame, phase):
    """Return only the values independently observed at the earlier producer sites."""
    early = phase == "callback"
    names = [e["id"] for e in rest]
    stream = {e["id"]: e for e in rest}
    main = ["main", "hs", "report", "reportReady"]
    banks = ["modeStatus", "sync", "portIn", "enable", "source", "syncFlag", "firstResult",
             "echoA", "echoB", "idt", "secondFlag", "publish"]
    initial = main + ["post", "down"] + ["lookup"] * 4 + ["converted"] + main + banks if early else []
    phase3 = main if early else main[1:] if phase == "main" else main[2:]
    core = [k for k in names if k not in ("modeIn", "setAF", "afResult", "afWrite", "afDone")]
    finish = ["reply3", "poll"] + (["match"] if "match" in core else [])
    check("assign" not in core or "match" in core, True, "assignment without response check")
    check(core, initial + phase3 + finish + ["assign"] * core.count("assign") + ["reportDone"],
          "startup phase and response order")
    if "setAF" in names:
        check(early and names.index("afDone") < names.index("main"), True, "AF delivery before MAIN1")
    if early:
        check([reg(e, 0) for e in rest if e["id"] == "hs"],
              [frame << 8 | phase for phase in (1, 2, 3)], "earlier phase arguments")
        check(reg(stream["down"], 0), frame, "earlier EC frame")
    elif phase == "main":
        check(reg(stream["hs"], 0), frame << 8 | 3, "late HS3 callback")
    records = []
    if early:
        a = stream["syncFlag"]
        b = stream["secondFlag"]
        i, j = reg(stream["firstResult"], 2), reg(stream["publish"], 2)
        check((i, j) in ((0, 1), (1, 0)), True, "alternating bank pair")
        status = reg(a, 3)
        check(status in (0, 4), True, "synchronization status")
        check((reg(stream["portIn"], 6), reg(stream["portIn"], 3)), (0, 0), "IDT register inputs")
        check((reg(stream["enable"], 3), reg(stream["enable"], 2)), (0xF30317FC, 0x10001), "IDT enable")
        for key, address, target in (("echoA", 0x7679AED8, 0xF30317F8), ("echoB", 0x7679AF28, 0xF30317F4)):
            e = stream[key]
            check((reg(e, 0), reg(e, 2), reg(e, 3)), (address, status, target), key)
        check((reg(a, 6), reg(b, 3), reg(b, 5)), (SYNC_BANKS[i], IDT_BANKS[j], status), "status destinations")
        check((reg(stream["firstResult"], 3), reg(stream["publish"], 3)),
              (0x643D02F0, 0x643D0128), "publication addresses")
        src = stream["source"]
        base = reg(src, 3)
        check(base in (0x643D0890, 0x643D09FC), True, "source row")
        row = data_at(src, 0, base + 0x150, 28)
        check(w.word(row, 20), status, "first input row status")
        records.extend([("source", reg(src, 2), base, row),
                        ("syncFlag", status, reg(a, 6), data_at(a, 0, reg(a, 6), 16), data_at(a, 1, reg(a, 6) + 80, 4)),
                        ("firstResult", i), ("secondFlag", reg(b, 3), status, data_at(b, 0, reg(b, 3) + 0x84C, 24)),
                        ("publish", j)])
    reply = stream["reply3"]
    addr = reg(reply, 3)
    check(addr in REPLY_BANKS and reg(reply, 0) == 3, True, "slot 3 source")
    check(int.from_bytes(data_at(reply, 0, addr, 2), "little"), reg(reply, 1), "slot 3 reply")
    if early:
        src = stream["modeStatus"]
        check((reg(src, 0), data_at(src, 0, addr, 4)[:2]), (addr, data_at(reply, 0, addr, 2)), "VD_Post source")
        check([reg(e, 0) for e in rest if e["id"] == "main"], [1, 2, 3], "prior MAIN calls")
    reports = [e for e in rest if e["id"] == "reportReady"]
    check([(reg(e, 2), reg(e, 4), reg(e, 5)) for e in reports],
          [(int(p == 3), p, GOT) for p in ((1, 2, 3) if early else (3,))], "report phase")
    for e in reports:
        check(w.word(data_at(e, 0, VECTOR + 0x24, 4)), FRAME + 0x3268, "timing subobject")
    records.append(("reply3", reg(reply, 1), addr))
    for e in rest:
        if e["id"] == "match":
            check(reg(e, 0), SEQ, "mode sequence address")
            records.append(("match", b"".join(data_at(e, n, SEQ + off, size)
                                              for n, (off, size) in enumerate(((0, 24), (24, 26), (50, 26))))))
        if e["id"] == "assign":
            check(reg(e, 0), SEQ, "mode assignment base")
            records.append(("assign", *(reg(e, n) for n in (1, 2, 3, 4))))
    return tuple(records)


def later(rows, expected):
    by_id = {e["id"]: e for e in rows}
    skip = "skip" in by_id
    main = "before" in by_id
    projection = ["tag", "flags", "skip", "dispatch", "before", "gateB", "accepted", "first", "doneA",
                  "second", "doneB", "recordEnd", "toggle"]
    check([e["id"] for e in rows if e["id"] in projection],
          ["tag", "flags"] + (["skip"] if skip else []) + ["dispatch"]
          + (["before", "gateB"] if main else []) + (["accepted"] if main and not skip else [])
          + ([] if skip else ["first", "doneA", "second", "doneB"]) + ["recordEnd", "toggle"],
          "exposure writer branch")
    end = by_id["recordEnd"]
    check(reg(end, 7), SOURCE, "post-job source base")
    check(tuple(data_at(end, i, SOURCE + off, 32) for i, off in enumerate((0x200, 0x280)))
          == expected.records, True, "complete records before release")
    first = by_id["flags"]
    check(reg(first, 4), 0x6449D481, "IDT status object")
    flags = data_at(first, 0, 0x6449DEF3, 35)
    result = [("flags", flags)]
    if main:
        before = by_id["before"]
        check(reg(before, 1), JOB, "worker control state")
        control = data_at(before, 0, JOB + 0x200, 8)
        latch = data_at(before, 1, JOB + 0x238, 8)
        check((control[3], latch[0], latch[1], reg(by_id["gateB"], 3)), (0, 0, int(skip), int(skip)),
              "three exposure guard bytes")
        result.extend([("before", control, latch), ("gateB", int(skip))])
    return tuple(result)


def load(root: Path, explicit: str | None):
    manifest = root / "capture.json"
    if manifest.is_symlink() or not manifest.is_file() or manifest.stat().st_size > 128 << 10:
        raise ValueError(f"Missing regular startup manifest {manifest} of at most 128 KiB. "
                         "Run python -m tools.research.qemu_ec_capture UPDATER OUT --trace-startup")
    raw = manifest.read_bytes()
    pin = sha256(raw).hexdigest()
    if explicit is None:
        check(pin in REFERENCES, True, "unknown startup capture, supply --capture-sha256 after checking the run")
    else:
        check(pin, explicit, "independently reviewed startup digest")
    meta = json.loads(raw)
    check((meta["schema"], meta["boot_profile"], meta["pins"]), ("A6ECU001", PROFILE, w.PIN_SET),
          "startup probes and inputs")
    check(bool(meta["plugin"]), True, "missing startup plugin")
    path = root / "tcg.jsonl"
    if path.is_symlink() or not path.is_file() or not 0 < path.stat().st_size <= 64 << 20:
        raise ValueError(f"Expected a complete startup trace up to 64 MiB at {path}")
    raw = w.read(path, path.stat().st_size, meta["trace"])
    samples = meta["samples"]
    check(tuple(s["role"] for s in samples), ROLES, "paired startup roles")
    cuts = {}
    offset = 0
    for role, sample in zip(ROLES, samples, strict=True):
        frame = int(role[1:])
        check(sample["frame"], frame, "fixed startup phase")
        check(type(sample["trace_bytes"]) is int and sample["trace_bytes"] > offset, True, "startup cut order")
        offset = sample["trace_bytes"]
        phase, rest, target = extract(raw, offset, role)
        expected = w.witness(target, frame + 1, startup=True)
        command = delivery(rest)
        proof = Evidence(expected, earlier(rest, frame, phase), later(target, expected),
                         any(e["id"] == "skip" for e in target))
        if role[0] == "l":
            check(cuts[f"b{frame:03}"][-1].next_frame == expected, True, "paired target interval")
        cuts[role] = (sample, phase, command, proof)
    return pin, meta["trace"], cuts
