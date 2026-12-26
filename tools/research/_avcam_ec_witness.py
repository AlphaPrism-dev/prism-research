"""E1300016. Pair private QMP cuts with later observations for the Python Unicorn harness.

Only the data at the cut enters a guest. Read the expected results separately
from the bounded frame interval following the pause.
"""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
from struct import unpack_from

from tools.research._avcam_ec_kernel import (
    AUX, CODE_END, DATA, FRAME, GOT, ORIL_BASE, SOURCE, TIMING, check,
)
from tools.research._avcam_ec_selection import AUX_FIELDS, OUTPUTS, RECORDS

ROLES = ("booted", "preview", "previewB", "recA", "recB", "after", "settled")
PIN_SET = "8ca01dc27e0e9dcec1990ab0fc326e18c9e724f74f6aaeab748847c8cf0a3797"
REFERENCES = {
    "d201404b326eada0cfcfaa58a637602164b25cfa16b2248051c59b621c52047b": "R9",
    "cc3345b9bd2418d4f9b46dd8a44f8b1c9bf390cda3a24b630b14e7f768df99e2": "R11",
    "baea0522d73ac3bd988c34779931112dd7c08a6efc637df6324778a16471923f": "R12",
    "0b9322b7f349829e9ba1d191a5ffec22c41da7f4eb53f25d178a66bce98cb653": "R14",
    "97e067d021012b90c2402f2b40d0be0211cc8d149bd204b33beea5bd650d9d02": "R15",
    "51ad1ece3f27cd306e9b0a980ebaae45997e5e6a54ac468eab94e12bb8a821f7": "R16",
    "558c02a1e85bbdb5a8c1188b83f3433675c16cc02958869d3235007e1c28df1c": "R18",
    "7f8b9a8045b088dcbebcea6424855c1c5ed2b8fef75cf32cd27803a0fedcb0c1": "R19",
}
QUEUE_JOB = 0x643E89D8
COMPLETE = 0x643E72C0
HANDOFF = (0x63D26CB5, 0, 0x63D3CECD, 0, 0)
TASK = (0x63CD60BB, 0, 0x63B8C7E5, 0, 0)
METER, GRID, PLANE = 0x643E89F4, 0x643EA174, 0x7679A390

# These are the fixed v4 sites used by the comparison, not every probe in the log.
SITES = {
    "arm": 0x63924A38, "vdpre": 0x63927134, "shutter": 0x63928D5C, "issue": 0x63929600,
    "submit": 0x63B8C8B6, "submitted": 0x63B8C8BA, "job": 0x63B8C7E4,
    "wrapper": 0x63B8C694, "work": 0x63B8CE5C, "tag": 0x63B8BE42,
    "dispatch": 0x63B8CF78, "toggle": 0x63B8C814, "release": 0x63B8C81A,
    "callback": 0x63D3CECC, "post": 0x6392542C, "down": 0x63921AD4,
    "converted": 0x63B9F3DE, "lookup": 0x63DB5676, "countdown": 0x639289EE,
    "putA": 0x63928AE8, "putB": 0x63928B74, "putC": 0x63928C62,
    "hold": 0x63B8BE50, "query": 0x63DB8316, "plane": 0x63BABE00,
    "grid": 0x63BABE3C, "inputTag": 0x63B8BE2C,
    "first": 0x63B5B5CE, "doneA": 0x63B5B5DA, "second": 0x63B59220, "doneB": 0x63B5922A,
    "main": 0x6392527C, "ecvd": 0x639293A2,
}


@dataclass(frozen=True)
class Cut:
    role: str
    phase: str
    frame: int
    data: bytes
    shared: int
    grid: bytes
    sync: bytes = b""


@dataclass(frozen=True)
class Expected:
    counts: tuple[int, ...]
    gate: tuple[int, ...]
    inputs: tuple[int, ...]
    before: tuple[bytes, bytes]
    pair: tuple[int, int]
    slot: int
    query: bytes | None
    samples: tuple[bytes, ...]
    records: tuple[bytes, bytes]
    lookups: tuple[int, ...]
    outputs: tuple[int, ...]


def read(path: Path, size: int, pin: str) -> bytes:
    if path.is_symlink() or not path.is_file():
        raise FileNotFoundError(f"Missing regular file {path}. Supply the complete E6400002 QMP run "
                                "with capture.json, tcg.jsonl and the recorded RAM samples")
    check(path.stat().st_size, size, f"{path.name} size")
    data = path.read_bytes()
    check(sha256(data).hexdigest(), pin, f"{path.name} SHA-256")
    return data


def register(e: dict, i: int) -> int:
    return int(e["regs"][f"r{i}"], 16)


def data_at(e: dict, i: int, addr: int, size: int):
    item = e["deref"][i]
    data = bytes.fromhex(item["hex"])
    check((int(item["addr"], 16), len(data)), (addr, size), f"{e['id']} read")
    return data


def word(data: bytes, pos: int = 0) -> int:
    return unpack_from("<I", data, pos)[0]


def interval(log: bytes, end: int) -> tuple[str, list[dict]]:
    """Consume only complete lines. A cutoff in a job must stay visible."""
    if not 0 < end < len(log) or log[end - 1] != 10:
        raise ValueError("Invalid QMP trace cutoff")
    start = log.rfind(b"\n", 0, end - 1) + 1
    if end - start > 8192:
        raise ValueError("Oversized QMP cutoff record")
    item = json.loads(log[start:end])
    phase = item["id"]
    if phase not in ("work", "plane", "ecvd", "callback", "main", "converted"):
        raise ValueError(f"Unmeasured cut phase {phase}")
    check((item["type"], int(item["va"], 16)), ("probe_hit", SITES[phase]), "cut observation")
    rows = []
    for _ in range(256):
        begin = end
        end = log.find(b"\n", begin, begin + 8192) + 1
        if not end:
            break
        event = json.loads(log[begin:end])
        check(event["type"], "probe_hit", "v4 probe")
        name = event["id"]
        if name in SITES:
            check(int(event["va"], 16), SITES[name], name)
        if name == "arm" and rows:
            return phase, rows
        if rows or name == "arm":
            rows.append(event)
    raise ValueError("Missing complete interval after the cut")


def witness(rows: list[dict], frame: int, *, startup: bool = False) -> Expected:
    retained = startup and any(e["id"] == "skip" for e in rows)
    writers = ("first", "doneA", "second", "doneB")
    required = ("arm", "vdpre", "countdown", "putA", "putB", "putC", "shutter",
                "ecvd", "issue", "submit", "submitted", "job", "wrapper", "work",
                "inputTag", "tag", "dispatch", "first", "doneA", "second", "doneB",
                "toggle", "release", "callback",
                "post", "down", "lookup", "lookup", "lookup", "lookup", "converted")
    order = tuple(e["id"] for e in rows if e["id"] in required)
    check(order, tuple(k for k in required if not retained or k not in writers), "next interval")
    by_id = {e["id"]: e for e in rows}

    def reg(name, index):
        return register(by_id[name], index)

    def mem(name, addr, size, i=0):
        return data_at(by_id[name], i, addr, size)

    check((reg("vdpre", 0), reg("down", 0), reg("down", 1)), (frame,) * 3, "next frame consumers")
    check((reg("post", 0), reg("post", 3), reg("down", 3)),
          ((reg("arm", 0) + 12000) & 0xFFFFFFFF, 0x6392542D, 0x63921AD5), "slot zero and EC callback")
    check((reg("shutter", 3), reg("countdown", 6), reg("dispatch", 3), reg("converted", 5)),
          (FRAME, FRAME, SOURCE, AUX), "frame, record and output objects")
    timing = mem("shutter", TIMING, 16, 2)
    check((word(timing), word(timing, 8), word(timing, 12)), (frame, reg("arm", 0), frame & 1), "frame stamp")
    check((reg("putA", 6), reg("putB", 8), reg("putC", 3)), (FRAME,) * 3, "count bases")
    check(mem("putC", TIMING, 16) == timing, True, "stamp at the third store")
    out = tuple(reg(k, 0) for k in ("putA", "putB", "putC"))
    a = mem("shutter", FRAME + 0xA44, 16)
    check((word(a), word(a, 12), word(mem("shutter", FRAME + 0xED0, 4, 1))), out, "count readbacks")
    gate = (word(mem("countdown", FRAME + 0xEC0, 4)), mem("shutter", FRAME + 0xECD, 1, 5)[0],
            word(mem("shutter", FRAME + 0xED8, 4, 6)))
    check((reg("issue", 0), reg("issue", 2), reg("submit", 0), reg("submitted", 0)),
          (0x6434CC3C, 4, QUEUE_JOB, 1), "job request")
    check(unpack_from("<5I", mem("issue", reg("issue", 1), 20, 1)), HANDOFF, "release request")
    check(unpack_from("<5I", mem("submit", reg("submit", 1), 20)), TASK, "queue payload")
    check(unpack_from("<5I", mem("release", COMPLETE, 20)), HANDOFF, "release packet")
    slot = reg("toggle", 3)
    check((slot in (0, 1), reg("wrapper", 2), reg("release", 3), reg("job", 3)),
          (True, slot, slot, TASK[2]), "completed worker")
    check((reg("wrapper", 0), reg("wrapper", 1), reg("work", 0), reg("work", 1)),
          (0x643E7204, 0x643E72D8 + slot * 0xB80) * 2, "worker slot addressing")
    check((reg("release", 0), reg("release", 1), reg("tag", 7)), (COMPLETE, 4, 0x643F0F38),
          "completion inputs")
    check(tuple(reg("callback", i) for i in range(4)), (4, 4, 0, HANDOFF[2]), "completion callback")
    pair = reg("tag", 2), reg("tag", 3)
    check((mem("tag", 0x643F1730, 1, 1)[0], mem("inputTag", 0x6449DF12, 2)[0]), pair, "tag bytes")
    names = [e["id"] for e in rows if e["id"] in ("tag", "hold", "dispatch", "plane", "grid", "query", "first")]
    middle = (["hold"] if pair[0] == pair[1] else []) + ["dispatch"]
    if not retained and pair[0] != pair[1]:
        middle += (["plane", "grid"] if "plane" in names else []) + ["query"]
    check(names, ["tag", *middle, *([] if retained else ["first"])], "tag and meter path")
    if "plane" in names:
        check((reg("plane", 0), reg("grid", 7)), (PLANE, GRID), "plane addresses")
    if "query" in names:
        check(reg("query", 4), METER, "meter address")
    inputs = mem("shutter", AUX, 36, 3)
    check(mem("putC", AUX, 36, 1) == inputs, True, "auxiliary inputs at the third store")
    before = mem("dispatch", SOURCE + 0x200, 16), mem("dispatch", SOURCE + 0x280, 16, 1)
    query = mem("query", METER + 0x130, 40) if "query" in names else None
    samples = () if "plane" not in names else (mem("plane", PLANE, 16), mem("grid", GRID, 16),
                                               mem("grid", GRID + 0xB40, 16, 1))
    if retained:
        check((reg("skip", 3), reg("gateB", 3), reg("recordEnd", 7)), (1, 1, SOURCE),
              "suppression and retained object")
        records = mem("recordEnd", SOURCE + 0x200, 32), mem("recordEnd", SOURCE + 0x280, 32, 1)
        check(tuple(buf[:16] for buf in records) == before, True, "retained record prefixes")
    else:
        records = mem("doneA", SOURCE + 0x200, 32), mem("doneB", SOURCE + 0x280, 32)
        writer_readback(by_id, records)
    values = tuple(register(e, 0) for e in rows if e["id"] == "lookup")
    check([(register(e, 1), register(e, 2)) for e in rows if e["id"] == "lookup"],
          [(0, 0)] * 4, "ordinary exposure lookup")
    words = tuple(unpack_from("<H", buf, off)[0] for buf in records for off in (4, 12))
    check(values, tuple(words[i] for i in (0, 2, 3, 1)), "record to scalar call order")
    aux = mem("converted", AUX, 36)
    return Expected(out, gate, tuple(word(inputs, p) for p in AUX_FIELDS), before, pair, slot, query,
                    samples, records, values, tuple(word(aux, p) for p in AUX_FIELDS))


def writer_readback(by_id: dict, records: tuple[bytes, bytes]):
    def reg(name, index):
        return register(by_id[name], index)

    check((int(by_id["first"]["regs"]["lr"], 16), int(by_id["doneA"]["regs"]["lr"], 16),
           reg("second", 7), reg("doneB", 7)),
          (SOURCE + 0x200, SOURCE + 0x210, SOURCE + 0x280, SOURCE + 0x290), "record store destinations")
    for (writer, done), record in zip((("first", "doneA"), ("second", "doneB")), records, strict=True):
        check((reg(writer, 4), reg(done, 4)), (SOURCE, SOURCE), "record destination bases")
        # R0..R3 carry the first STM and then the second. Equal exposure
        # halfwords alone would not detect a change to the other bytes.
        check(tuple(reg(name, i) for name in (writer, done) for i in range(4)) == unpack_from("<8I", record),
              True, f"{writer} two store groups and readback")


def snapshot(root: Path, sample: dict, role: str, phase: str, image: bytes, *, startup=False):
    check(sample["role"], role, "sample role")
    pins = sample["sha256"]
    check(len(pins), 3, "RAM file pins")
    raw = read(root / f"{role}.bin", 24 << 20, pins[0])
    shared = read(root / f"{role}-ext.bin", 0x5000, pins[1])[0x610]
    page = read(root / f"{role}-stats.bin", 4096, pins[2])
    grid = page[0x390:0xDE0]
    end = CODE_END - ORIL_BASE
    check(raw[4096:end] == image[4096:end], True, "QEMU executable after vector page")
    check([word(raw, FRAME + i - ORIL_BASE) for i in OUTPUTS], sample["counts"], "captured counts")
    check([word(raw, AUX + i - ORIL_BASE) for i in AUX_FIELDS], sample["auxiliary"], "captured output")
    check([unpack_from("<H", raw, SOURCE + i - ORIL_BASE)[0] for i in RECORDS], sample["records"], "EC input")
    check((shared, sum(bool(x) for x in grid)), (sample["shared_byte"], sample["nonzero_grid_bytes"]),
          "external samples")
    plane = [word(raw, 0x643F5054 - ORIL_BASE), *unpack_from("<HH", raw, 0x643F505C - ORIL_BASE)]
    check(plane, sample["plane"], "plane metadata in guest memory")
    check(plane, [0x1679A390, 44, 30], "captured plane")
    frame = word(raw, TIMING - ORIL_BASE)
    check((frame, word(raw, TIMING + 12 - ORIL_BASE), sample["field"]),
          (sample["frame"], frame & 1, frame & 1), "prior frame")
    return Cut(role, phase, frame, raw[DATA - ORIL_BASE:GOT - ORIL_BASE], shared, grid,
               page[0xED8:0xFDC] if startup else b"")


def _load(root: Path, image: bytes, explicit_pin: str | None):
    manifest = root / "capture.json"
    if not manifest.is_file() or manifest.is_symlink() or manifest.stat().st_size > 32768:
        raise ValueError(f"Expected {manifest} from python -m tools.research.qemu_ec_capture "
                         "UPDATER NEW_DIRECTORY --trace (E6400002)")
    raw = manifest.read_bytes()
    pin = sha256(raw).hexdigest()
    if explicit_pin is not None:
        check(pin, explicit_pin, "user-supplied manifest SHA-256")
    if pin not in REFERENCES and explicit_pin is None:
        raise ValueError("Unknown capture. For an independently checked local v4 run, supply "
                         "--capture-sha256 with the SHA-256 of capture.json")
    data = json.loads(raw)
    check((data["schema"], data["pins"]), ("A6ECF004", PIN_SET), "capture profile")
    check([s["role"] for s in data["samples"]], list(ROLES), "complete roles")
    if not data["trace"] or not data["plugin"]:
        raise ValueError("The capture needs the EC trace. Use --trace at acquisition")
    trace = root / "tcg.jsonl"
    if not trace.is_file() or trace.is_symlink() or not 0 < trace.stat().st_size <= 128 << 20:
        raise ValueError(f"Missing or oversized {trace}. Supply the v4 trace from this QMP run")
    log = read(trace, trace.stat().st_size, data["trace"])
    cases = []
    last = 0
    for role, sample in zip(ROLES, data["samples"], strict=True):
        offset = sample["trace_bytes"]
        if type(offset) is not int or not last < offset <= len(log) or log[offset - 1] != 10:
            raise ValueError("Invalid sample order or offset")
        last = offset
        if role == "settled":
            snapshot(root, sample, role, "tail", image)
            continue
        phase, events = interval(log, offset)
        cut = snapshot(root, sample, role, phase, image)
        cases.append((cut, witness(events, cut.frame + 1)))
    return pin, data["trace"], cases


def load(root: Path, image: bytes, explicit_pin: str | None = None):
    try:
        return _load(root, image, explicit_pin)
    except (IndexError, KeyError, TypeError, AttributeError) as error:
        raise ValueError(f"Malformed v4 receipt at {root}") from error
