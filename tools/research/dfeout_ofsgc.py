"""Verify ILCE-6400 v2.00 OfSgc/OutSgc diagnostics and their DFE callers (E1500001).

Python orchestrates the original ARM/Thumb Unicorn harness in dfeout_replay.
Inputs and setup: see docs/evidence/1500001-dfeout-ofsgc-diagnostics.md.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import re
import struct
from collections import Counter
from pathlib import Path

from unicorn import UC_MEM_READ as READ, UC_MEM_WRITE as WRITE

from project_paths import PROJECT_ROOT
from tools.research.avcam_image import ORIL_BASE
from tools.research.dfeout_replay import (
    DEFAULT_DEV, STACK, Access, Guest, Inputs, ReplayError, Trace, check, ensure_ready, pinned,
)

HS, GLOBAL, PACKET, FRAME = 0x6434C998, 0x6434CA54, 0x64351898, 0x64341090
MODE, REQUEST = 0x6431D5AC, 0x6431D5B4
ARMED, PENDING, CHANNEL = 0x6448F9AB, 0x6448F9AC, 0x6453D6B4
OPTIONS = 0x64040240
ZPD, OUTPUT = 0xFC099110, 0xFC0982A0
OF = (0xFC0AD600, 0xFC0AE600, 0xFC0AF600)
OUT = (0xFC0A7C00, 0xFC0A7D00)
BANKS = OF + OUT
COUNTERS, STATUS, START, MISFIRE = 0x63EF2573, 0x63EF25E4, 0x63EF2629, 0x63EF2876
MASKS = {0x36: 0x2101, 0x37: 0x102101, 0x38: 0x1802111, 0x39: 0x1902111, 0x48: 0x102103}
CLASSES = {
    0: (0x0A, 0x0F, 0x2F),
    1: (0x0B, 0x13, 0x1F, 0x37, 0x4E, 0x68, 0x89),
    4: (0x01, 0x03, 0x05, 0x07, 0x08, 0x12, 0x44, 0x46, 0x66),
}
MATRIX_SHA256 = "34e7b1e7777b1fc9e98aac926c46f964cb5569d13157ff542671fda317361d48"
# Function entries, return sites and a few instruction boundaries. No PC edits.
WATCH = (
    0x638FDA64, 0x638A612C, 0x6377F56C, 0x638A62F0, 0x63D1FFF2, 0x63D20042,
    0x6377D318, 0x6377EC4C, 0x63CD9B4C, 0x63CD79B6, 0x639240AC,
    0x63D4CE82, 0x63D4C3CA, 0x638A61D8, 0x638A6246, 0x638A624E, 0x638A61A0,
    0x63926796, 0x638A6168, 0x6391E744, 0x63D20090, 0x63D200A0, 0x6377EF40, 0x6377EF88, 0x6377F08E,
    0x6377EAD4, 0x6377DF9C, 0x6377E1A8, 0x6377E7B4, 0x63786294, 0x6377EB90,
    0x63CDD970, 0x6378B454, 0x6378B3DA, 0x638A7390,
    0x63D35CF2, 0x63D35CAA, 0x6380E7F0, 0x6380E81A, 0x638DE69A, 0x63D1FC4E,
)


def modes() -> dict[int, tuple[int, int]]:
    """Use only the 19 default rows of E8129 as independent drive/resource predictions."""
    path = PROJECT_ROOT / "docs/evidence/manifests/8129-dfeout-driver-sequences.csv"
    with path.open(encoding="ascii", newline="") as stream:
        rows = [(int(r["public"], 0), int(r["drive"], 0), int(r["resource"], 0))
                for r in csv.DictReader(stream) if int(r["resource"], 0) != 0x2F]
    check("default keys", sorted(k for k, _, _ in rows), sorted(k for keys in CLASSES.values() for k in keys))
    return {key: (drive, resource) for key, drive, resource in rows}


def _cold(inputs: Inputs, key: int) -> Guest:
    g = Guest(inputs, WATCH)
    # Subset of the original constructor vector, in image order. In particular
    # 429 builds *empty* phase lists. There are no scheduled worker callbacks.
    for index in (222, 223, 224, 240, 241, 244, 245, 400, 425, 429, 433, 450):
        fn = g.word(0x63DCA700 + 4 * index)
        check("Thumb initializer", fn & 1, 1)
        check(f"initializer {index} MMIO", g.run(fn - 1).io, [])
    check("phase-3 head", (g.word(0x6434B2D0), g.word(0x6434B2D4)), (0x6434B2D0,) * 2)
    check("HS source object", (g.word(0x64366E70), g.word(0x63E22064)), (0, 0x01F92780))
    check("OfSgc2 identity", (g.word(0x641E3CE8), g.word(0x641E3CEC), g.word(0x641E3CF0, 1)),
          (0x644FB008, 0xFC002000, 2))
    sensor = g.word(g.word(g.run(0x6378D4C4).result) + 0x280)
    check("sensor and row count", (sensor, g.word(sensor + 4)), (0x641E4664, 19))
    check("sensor init slot", g.word(g.word(sensor) + 8), 0x63CDE7AD)
    g.run(0x63CDE7AC, sensor, 0, 0x88F000)
    g.run(0x6375B6D8, 0x640BCAB8, 0x890000, 0x890300)
    check("IIF child", g.word(0x641D65CC), 0x640BDB78)
    # E8146 pointer layout. Phase, repeat, timing and request fields are fixtures.
    for ctx, phase in ((HS, 0x6435000C), (GLOBAL, 0x6435416C)):
        g.put(ctx, 0x64350F04, 0x6435184C, PACKET, 0x64353570)
        g.put(ctx + 0x24, phase, 0x64354470)
        g.put(ctx + 0xB8, 0x64354914)
        g.byte(phase + 8, 1)
    g.byte(0x6435000D, 3)
    g.put(0x64354918, key)
    g.put(0x64354490, 0x20001, 0, 0x10C04)
    g.put(PACKET + 0xD0, key)
    for off in (0xCE, 0x46E, 0x539, 0x548, 0x5D1):
        g.byte(PACKET + off, 1)
    for off in (0x90, 0xA8, 0xB0, 0x53C):
        g.put(PACKET + off, 2)
    g.put(PACKET + 0x5D4, 1)
    for addr in (0x642FEA40, 0x642FEA84):
        g.put(addr, 0x8257)
    g.put(0x641DCDA4, 72)
    g.put(0x641E3E94, 1)
    g.put(0x641E3E14, 72)
    # Build both descriptor outputs. Use the HS tail to publish the next packet.
    g.run(0x638A6954, key, 0, 0, PACKET + 0x15C, 0x884000, 0x884100, 0)
    g.run(0x639241CE, stop=0x639241FA)
    check("copied key", (g.word(PACKET + 0xD4), g.word(PACKET + 0x2D0)), (key, key))
    g.run(0x638A73BC, PACKET + 0x15C, 1)
    g.run(0x635DCB46, stop=0x635DCB5E)  # Original CRE_FLG loop
    g.run(0x6378B310, 0x641E42A4 + 0x288)
    check("P2S callback", g.word(0x641E3658), 0x6378B245)
    check("diagnostic settings", bytes(g.vm.mem_read(OPTIONS, 0x50)), bytes(0x50))
    return g


def _request(g: Guest, key: int, sequence: int) -> Trace:
    # Live-ins of the DFE request in the E8155 acquisition worker. The caller
    # supplies both the mode and sequence, and the callee produces the handle.
    g.put(FRAME + 0x1B0, key)
    g.put(FRAME + 0xD24, 1)
    g.put(0x6435184C, sequence)
    g.put(STACK + 0x28, 1)
    t = g.run(0x638FDA2C, stop=0x638FDAF0,
              registers={4: FRAME, 8: sequence, 9: 0, 11: FRAME + 0xE68})
    check("resource request return", [v.r0 for v in t.at(0x638FDA64)], [1])
    check("handle publication", [v.r0 for v in t.at(0x638A612C)], [1])
    check("group/handle", (g.word(FRAME + 0x5B0), g.word(FRAME + 0x5BC), g.word(CHANNEL)),
          (0x6433D980, 1, 1))
    return t


def _produce(g: Guest) -> Trace:
    # Explicit event source fixture. P2S events are delivered only on a real
    # kind-2 trigger, using the original interrupt handler and event services.
    g.run(0x638A7360, 0x01856306)
    t = g.run(0x63923C1C, HS, p2s=True)
    check("HS producer return", t.result, 0)
    check("IRQ posts", [(v.r0, v.r1) for v in t.at(0x63CDD970)], [(0x18, 0x10)] * t.irq_count)
    for pc in (0x6378B454, 0x6378B3DA, 0x638A7390):
        check(f"wait result {pc:#x}", [v.r0 for v in t.at(pc)], [0] * len(t.at(pc)))
    check("producer clear", (len(t.at(0x638A61A0)), g.word(ARMED, 1)), (1, 0))
    return t


def _consume(g: Guest, sequence: int) -> Trace:
    # Stop at the instruction following the BL in HS_Main. No credit for its suffix.
    t = g.run(0x63926104, sequence << 8, stop=0x6392679A)
    check("HS_Main predicate", [v.r0 for v in t.at(0x63926796)], [1])
    check("consumer link", [v.lr for v in t.at(0x638A6168)], [0x6392679B])
    check("pending clear", g.word(PENDING, 1), 0)
    return t


def _restricted(a: Access) -> bool:
    """All accesses overlapping the two non-default pages and both OutSgc units."""
    return any(a.address < hi and lo < a.address + a.width
               for lo, hi in ((0xFC0AE000, 0xFC0B0000), (0xFC0A7C00, 0xFC0A7E00)))


def _expected_diagnostic(counters: tuple[int, ...], statuses: tuple[int, ...]) -> list[Access]:
    out = []
    for base, value in zip(BANKS, counters, strict=True):
        write, read = (0x63786170, 0x63786206) if base in OF else (0x63CD79AA, 0x63CD79AE)
        out.extend((Access(write, WRITE, base + 0x14, 4, 1), Access(read, READ, base + 0x18, 4, value)))
    for ofpc, outpc in ((0x637861E6, 0x63CD798E), (0x6378619A, 0x63CD7968)):
        for base, value in zip(BANKS, statuses, strict=True):
            out.append(Access(ofpc if base in OF else outpc, READ, base + 0x10, 4, value))
    return out


def _diagnostic(t: Trace, counters: tuple[int, ...], statuses: tuple[int, ...]) -> None:
    expected = _expected_diagnostic(counters, statuses)
    check("OfSgc1/2 and OutSgc transaction", [a for a in t.io if _restricted(a)],
          [a for a in expected if _restricted(a)])
    # OfSgc0 may be armed separately. Restrict its comparison to the two
    # report functions, excluding any subsequent ordinary slot-2 start.
    start = t.io.index(expected[0]) if expected[0] in t.io else -1
    if start < 0:
        raise ReplayError("missing first OfSgc counter latch")
    actual = [a for a in t.io[start:] if any(b <= a.address < b + 0x20 for b in BANKS)]
    check("five-bank projection", actual[:len(expected)], expected)
    check("diagnostic formats", [fmt for fmt, _ in t.logs if fmt in (MISFIRE, COUNTERS, STATUS, START)],
          [MISFIRE, COUNTERS, STATUS, START])
    lines = dict(t.logs)
    f0, f1, f2, u0, u1 = counters
    prefix = f"IMG:F{f0:08x} {f1:08x} {f2:08x},U{u0:08x} {u1:08x},"
    check("original formatter counter operands", lines[COUNTERS][:len(prefix)], prefix.encode())
    for fmt, shift in ((STATUS, 16), (START, 0)):
        values = tuple((v >> shift) & 1 for v in statuses)
        segment = (",F%d %d %d,U%d %d," % values).encode()
        check("original status operands", segment in lines[fmt], True)


def _check_selector(t: Trace, source: int, selected: int) -> None:
    check("sync byte +6", [v.r3 for v in t.at(0x63D20042)], [source])
    check("builder r3", [v.r3 for v in t.at(0x6377D318)], [selected])
    check("OfSgc child", [v.r0 for v in t.at(0x63CD9B4C)], [0x641E3CA0])
    check("OfSgc0 +0x61c", [a for a in t.io if a.address == OF[0] + 0x1C and a.operation == WRITE],
          [Access(0x63786212, WRITE, 0xFC0AD61C, 4, selected)])
    check("OutSgc selector entries", t.at(0x63CD79B6), [])
    check("other banks during parameter setting", [a for a in t.io if _restricted(a)], [])


def _check_transfer(t: Trace, resource: int, handle: int, address: int, previous: int,
                    counters: tuple[int, ...], statuses: tuple[int, ...], *, source: int = 0xFFF92780) -> None:
    """Distinguish a control-register write from a counter sample or timing write."""
    check("SetZpdPreOutParams input", [(v.r0, v.r1, v.r2, v.r3) for v in t.at(0x6377EF40)],
          [(resource, handle, 0, source)])
    check("output diagnostic arguments", [(v.r1, v.r2, v.r3) for v in t.at(0x6377EAD4)],
          [(resource, 0, source)])
    stores = [a for a in t.io if a.operation == WRITE and a.address in (OUTPUT, 0xFC098280, ZPD)]
    check("ZpdPre stores", stores, [
        Access(0x63CD6D04, WRITE, OUTPUT, 4, address),
        Access(0x63CD6C20, WRITE, 0xFC098280, 4, 3),
        Access(0x63780C48, WRITE, ZPD, 4, previous | 1),
    ])
    i = t.io.index(stores[0])
    check("first ZpdPre predicate", t.io[i + 1], Access(0x63780C32, READ, ZPD, 4, previous))
    if previous & 1:
        check("counter caller", [v.lr for v in t.at(0x6377DF9C)], [0x6377EB41])
        check("status tail", [v.lr for v in t.at(0x6377E1A8)], [0x6377F093])
        _diagnostic(t, counters, statuses)
        last_report = Access(0x63CD7968, READ, OUT[1] + 16, 4, statuses[4])
        check("diagnosis precedes restart", t.io.index(last_report) < t.io.index(stores[1]), True)
    else:
        check("no counter/status report", t.at(0x6377DF9C) + t.at(0x6377E1A8), [])
        check("no bank 1/2 or OutSgc access", [a for a in t.io if _restricted(a)], [])


def _check_route(g: Guest, producer: Trace, consumer: Trace, state: int, resource: int,
                 previous: int, offset: int) -> None:
    direct, deferred = int(state == 1), int(state == 4)
    check("direct/deferred calls", (len(producer.at(0x63D20090)), len(consumer.at(0x63D20090))),
          (direct, deferred))
    check("descriptor producer", [v.r0 for v in producer.at(0x63D4C3CA)], [0x01F92780] if state else [])
    check("publish pair", [(v.r0, v.r1, v.r3) for v in producer.at(0x638A6246)],
          [(1, 0xFFF92780, REQUEST)] if deferred else [])
    check("publication flag", len(producer.at(0x638A624E)), deferred)
    check("HS_Main operand", [v.r2 for v in consumer.at(0x63D20090)], [REQUEST] if deferred else [])
    transfer, other = (consumer, producer) if deferred else (producer, consumer)
    check("non-transferring worker", [a for a in other.io if _restricted(a) or a.address in (ZPD, OUTPUT)], [])
    if not state:
        check("no ZpdPre transfer", [a for a in transfer.io if _restricted(a) or a.address in (ZPD, OUTPUT)], [])
        return
    check("stock pattern mask", [g.word(v.r3 + 0xB8, 2) for v in transfer.at(0x6377EF88)], [0xFFF])
    _check_transfer(transfer, resource, 1, 0xFFF92780 + offset, previous, (0,) * 5, (1, 0, 0, 0, 0))


def replay(inputs: Inputs, key: int, drive: int, resource_id: int) -> dict:
    g = _cold(inputs, key)
    state = next(state for state, keys in CLASSES.items() if key in keys)
    mode_type = 3 if state == 4 else int(state == 1 or key == 0x2F)
    check("mode inputs", (g.word(PACKET + 0x179, 1), g.word(PACKET + 0x17C),
                          g.word(0x88408A, 1), g.word(MODE)), (int(state == 4), mode_type, int(bool(state)), state))
    digest = hashlib.sha256()
    phases = []
    resource = 0
    mask = MASKS[resource_id]
    offset = 0x258 if key == 0x46 else 0
    for attempt, sequence in enumerate((0x42, 0x43)):
        a = _request(g, key, sequence)
        if not attempt:
            check("new channel", len(a.at(0x6377F56C)), 1)
            resource = a.at(0x6377F56C)[0].r0
        else:
            check("reused channel", (a.at(0x6377F56C), a.io), ([], []))
        check("acquisition reports", [fmt for fmt, _ in a.logs],
              [] if attempt else [0x63EF3CCE, 0x63EF3816])
        check("acquisition does not touch other banks", [event for event in a.io if _restricted(event)], [])
        c = g.run(0x63921294)
        _check_selector(c, 0, 0)
        check("parameter caller", [v.lr for v in c.at(0x638A62F0)], [0x639213E5])
        check("VD channel", [g.word(resource + d) for d in (0, 4, 8, 0x20, 0x28)],
              [1, resource_id, drive, mask, mask])
        check("request gate", g.word(ARMED, 1), int(bool(state)))
        header = g.word(resource + 0x14)
        check("bank-two script", g.word(header + 0x2C), 0)
        if state:
            geometry = g.word(header + 0x58)
            check("header to byte offset", (g.word(geometry + 4, 2) * 2, g.word(geometry + 6, 2),
                                            g.word(0x641E3E50)), (offset, 0, offset))
        previous = attempt if state else 0
        check("retained ZpdPre start", g.word(ZPD), previous)
        p = _produce(g)
        check("pending after HS", g.word(PENDING, 1), int(state == 4))
        expected_irqs = (2 if attempt == 0 or key == 0x66 else 4) if state == 4 else 0
        check("P2S interrupts", p.irq_count, expected_irqs)
        check("P2S wait sites", [len(p.at(pc)) for pc in (0x6378B454, 0x6378B3DA, 0x638A7390)],
              [expected_irqs + 1, 1, 1] if expected_irqs else [0, 0, 0])
        main = _consume(g, sequence)
        _check_route(g, p, main, state, resource, previous, offset)
        check("mask after start", g.word(resource + 0x28), mask)
        stages = (a, c, p, main)
        failures = sum((t.message_returns for t in stages), Counter())
        check("cold OSAL message allocation results", set(failures), {0xFFFFFC01})
        for t in stages:
            digest.update(struct.pack("<I", len(t.io)))
            for event in t.io:
                digest.update(struct.pack("<5I", *event))
        phases.append({"accesses": [len(t.io) for t in stages], "irq136": p.irq_count,
                       "osal_allocation_failures": failures.total(),
                       "logs": [hex(fmt) for t in stages for fmt, _ in t.logs]})
    return {"key": hex(key), "drive": hex(drive), "resource": hex(resource_id), "state": state,
            "mask": hex(mask), "header": hex(header), "zpd_offset": offset if state else None,
            "phases": phases, "io_sha256": digest.hexdigest()}


def matrix_digest(rows: list[dict]) -> str:
    digest = hashlib.sha256()
    for row in sorted(rows, key=lambda x: int(x["key"], 16)):
        digest.update(bytes([int(row["key"], 16)]))
        digest.update(bytes.fromhex(row["io_sha256"]))
    return digest.hexdigest()


def _configured(inputs: Inputs) -> tuple[Guest, int]:
    g = _cold(inputs, 5)
    request = _request(g, 5, 0x42)
    g.run(0x63921294)
    return g, request.at(0x6377F56C)[0].r0


def _handoff_controls(inputs: Inputs) -> None:
    g, _ = _configured(inputs)
    _produce(g)
    check("published before cancellation", g.word(PENDING, 1), 1)
    check("false predicate", g.run(0x638A6168, 0).io, [])
    check("cancellation consumed the request", (g.word(PENDING, 1), _consume(g, 0x42).io), (0, []))

    g, _ = _configured(inputs)
    _produce(g)
    _consume(g, 0x42)
    check("first start retained", g.word(ZPD), 1)
    again = _produce(g)
    check("no rebind", (again.at(0x638A6246), again.at(0x63D20090),
                        again.stores(OUTPUT), _consume(g, 0x42).io), ([], [], [], []))

    for prior in (0x10000, 0x10001, 1):
        g, resource = _configured(inputs)
        _produce(g)
        # Differentiate counter words and the bit-16 and bit-0 columns.
        counters = tuple((0xA4000040 ^ prior) + i for i in range(5))
        statuses = (0, 1, 0x10000, 0x10001, 0x80000001)
        for bank, counter, status in zip(BANKS, counters, statuses, strict=True):
            g.put(bank + 0x18, counter)
            g.put(bank + 0x10, status)
        g.put(ZPD, prior)
        _check_transfer(_consume(g, 0x42), resource, 1, 0xFFF92780, prior, counters, statuses)

    # A nonzero options+0x44 supplies its value minus one. +0x45 is
    # consumed only after validation. The diagnostic retains the raw byte.
    for pattern, early, late, accepted in (
        (11, 0, 0, True), (12, 0, 0, False),
        (12, 1, 0, True), (11, 13, 0, False),
        (12, 0, 1, False), (11, 0, 13, True),
    ):
        g, _ = _configured(inputs)
        _produce(g)
        g.put(ZPD, 1)
        g.byte(REQUEST + 1, pattern)
        g.byte(OPTIONS + 0x44, early)
        g.byte(OPTIONS + 0x45, late)
        t = _consume(g, 0x42)
        check("request pattern", [v.r2 for v in t.at(0x6377EF40)], [pattern])
        check("pattern check result", [v.r0 for v in t.at(0x63D200A0)], [int(not accepted)])
        check("reported pattern", [v.r2 for v in t.at(0x6377EAD4)], [pattern] if accepted else [])
        check("pattern admission", t.stores(OUTPUT), [0xFFF92780] if accepted else [])
        check("pattern-dependent report", t.stores(OF[2] + 0x14), [1] if accepted else [])
        check("separate ZpdPre start still runs", t.stores(ZPD), [1])


# Byte in 0x64040240, counter bit, BL sites for counter and status reports.
REPORT_SITES = (
    (3, 2, 0x6377EA40, 0x6377EA4E), (2, 2, 0x6377EA92, 0x6377EAA0),
    (5, 2, 0x6377E66A, 0x6377E678), (4, 2, 0x6377E6D4, 0x6377E6E2),
    (7, 2, 0x6377E89C, 0x6377E8AA), (6, 2, 0x6377E8F2, 0x6377E900),
    (7, 0x20, 0x6377E978, 0x6377E986), (6, 0x20, 0x6377E9CE, 0x6377E9DC),
    (11, 2, 0x6377EB0E, 0x6377EB1C),
)


def _report_controls(inputs: Inputs) -> None:
    # Single-bit controls distinguish the two reports, including the two
    # nibbles of the Start/StartZpdPre pair. No unit mask is changed here.
    for offset, bit, sample_pc, status_pc in REPORT_SITES:
        for index, site in enumerate((sample_pc, status_pc)):
            g = _cold(inputs, 5)
            _request(g, 5, 0x42)
            g.byte(OPTIONS + offset, bit << index)
            calls = (g.run(0x63921294), _produce(g), _consume(g, 0x42))
            links = [(v.pc, v.lr) for t in calls for v in t.calls if v.pc in (0x6377DF9C, 0x6377E1A8)]
            check(f"report at {site:#x}", links, [((0x6377DF9C, 0x6377E1A8)[index], site + 5)])
            accesses = [a for t in calls for a in t.io if _restricted(a)]
            expected = _expected_diagnostic((0,) * 5, (0,) * 5)
            check("single-bit report", accesses,
                  [a for a in expected if _restricted(a) and (a.address & 0xFF == 0x10) == bool(index)])


def _selection_controls(inputs: Inputs) -> None:
    for override, value in ((0, 0x97), (1, 0), (2, 1), (3, 0x97)):
        g, res = _configured(inputs)
        g.put(0x88A000, 5, 0x970101)
        g.byte(OPTIONS + 0x26, override << 4)
        t = g.run(0x638A62F0, PACKET + 0x2A0, 0x88A000, 1, 0)
        _check_selector(t, 0x97, value)
        # Counterfactual only. Repeat with the same constructed wrappers and
        # only bits 10, 11, 12 added to the live mask.
        g.put(res + 0x28, MASKS[0x39] | 0x1C00)
        t = g.run(0x638A62F0, PACKET + 0x2A0, 0x88A000, 1, 0)
        check("forced selector children", [v.r0 for v in t.at(0x63CD79B6)], [0x641E3FA4, 0x641E3CDC])
        check("forced selector stores", [(a.address, a.value) for a in t.io if _restricted(a)
                                         and a.operation == WRITE],
              [(bank + 0x1C, value) for bank in (OF[2], *OUT)])

    for force, flag, same in ((False, 2, False), (True, 0, False), (True, 2, True), (True, 2, False)):
        g, res = _configured(inputs)
        if same:
            g.run(0x63921294)
        check("drive comparison", g.word(res + 8) == g.word(res + 12), same)
        g.byte(OPTIONS + 12, flag)
        if force:
            g.put(res + 0x28, MASKS[0x39] | 0x400)
        g.put(0xFC0AF620, 0xEFBC1245)
        g.put(0xFC0AF618, 0xF392C418)
        t = g.run(0x63D20078, g.run(0x638A81D0).result, 1, 0)
        detail = bool(force and flag and not same)
        check("per-unit report gate", [v.r0 for v in t.at(0x63786294)],
              ([0x641E3CA0] if flag and not same else []) + ([0x641E3CE8] if detail else []))
        check("bank-two HV read only", [a for a in t.io if a.address == 0xFC0AF620],
              [Access(0x63CD9BAA, READ, 0xFC0AF620, 4, 0xEFBC1245)] if detail else [])
        check("detail latch count", t.stores(0xFC0AF614), [1, 1] if detail else [])
        if detail:
            check("detailed report", b"Of2 HVefbc1245 HVcntf392c418 f392c418" in dict(t.logs)[0x63EF4202], True)


STILL_DIGEST = "983dcee33f80eab686a40c0c51c057e5d27cea39d1d15305d0b7c7d69ae983df"
E8143_START = "ac5e6dc9fb210b88a8a8da8d60a6d790650e4cb711d88aa47499085ba1d60956"


def _store_digest(rows: list[tuple[int, int, int]]) -> str:
    data = struct.pack("<I", len(rows)) + b"".join(struct.pack("<III", *v) for v in rows)
    return hashlib.sha256(data).hexdigest()


def _pattern_controls(g: Guest) -> None:
    # The enable byte chooses which halfword supplies the least set bit.
    # A missing second input or an empty chosen mask yields pattern zero.
    source, dest = 0x88A000, 0x88B000
    for first, second, expected in (
        (0x10004, 0x10020, 2), (0x00004, 0x10020, 5), (0x00004, 0x00020, 0),
        (0x18020, 0x10020, 5), (0x10000, 0x10020, 0), (0x18000, 0x10020, 15),
    ):
        g.put(source + 0x90, first)
        g.put(source + 0x11C, second)
        g.put(dest, 0x97E5, 0xDEADBEEF)
        t = g.run(0x6380E7F0, 0x642A09F4, 0, source, dest)
        check("pattern, preserved gate and output", (g.word(dest), g.word(dest + 4), t.io),
              (expected << 8 | 0xE5, 0xFFF60000, []))


def _still(inputs: Inputs, *, clear_gate: bool) -> str:
    """Keep the original address, pattern and gate producers separate from scheduling."""
    g = _cold(inputs, 0x0B)
    g.run(0x6380EB20)
    ctx, flags = 0x880000, 0x886CBC
    g.put(ctx + 0x76C, 0x0B)
    g.put(ctx + 0x6BC4, 0xFFFFFF)
    g.put(flags, 0x9700, 0xDEADBEEF)
    g.put(0xFC098284, 0x40000000)  # E8143 preceding control word
    g.run(0x638A6954, 0x0B, 0, 0, ctx + 0x580, ctx + 0x3000, ctx + 0x3100, 0)
    g.run(0x63D37E9E, 0x88C000)
    t = g.run(0x638DAEA8, ctx)
    check("still callback and wait", [(v.pc, v.r0) for v in t.calls if v.pc in (0x63D35CF2, 0x63D35CAA)],
          [(0x63D35CF2, 0x642A09F4), (0x63D35CAA, 0)])
    check("still parameter dispatch", [(v.lr, v.r3) for v in t.at(0x6380E7F0)], [(0x63D007DD, flags)])
    check("literal to request", ([v.r3 for v in t.at(0x6380E81A)], g.word(flags), g.word(flags + 4)),
          ([0xFFF60000], 0, 0xFFF60000))
    t = g.run(0x638DED00, ctx, ctx + 0x5500, ctx + 0x5600, ctx + 0x5700, 0x88C000)
    check("still channel and gate", (t.result, g.word(ctx + 0x6BC4), g.word(flags), g.word(flags + 4)),
          (1, 1, 1, 0xFFF60000))
    check("gate source", [v.r3 for v in t.at(0x638DE69A)], [1])
    _check_selector(t, 0, 0)
    check("still resource", [g.word(0x641E3A7C + i) for i in (0, 4, 8, 0x14, 0x28)],
          [1, 0x39, 0x16, 0x6452D0D0, MASKS[0x39]])
    # The fullmodes watch supplies the callback operand. The intervening
    # scheduling and unrelated setup in the larger caller remain outside.
    g.put(STACK + 0x338, 0x63D353B3)
    pc, stop = (0x638CBB66, 0x638CBB80) if clear_gate else (0x638CB9EC, 0x638CBA82)
    t = g.run(pc, registers={4: ctx}, stop=stop)
    check("Start arguments", [(v.lr, v.r0, v.r1, v.r2) for v in t.at(0x63D1FC4E)],
          [(stop + 1, 1, flags, 0x63D353B3)])
    stores = [(a.pc, a.address, a.value) for a in t.io if a.operation == WRITE]
    check("E8143 eight stores", _store_digest(stores[-8:]), E8143_START)
    if clear_gate:
        check("cleared gate", (g.word(flags), len(stores), t.at(0x63D20090)), (0, 8, []))
        _pattern_controls(g)
    else:
        check("complete still start", _store_digest(stores), STILL_DIGEST)
        _check_transfer(t, 0x641E3A7C, 1, 0xFFF60000, 0, (0,) * 5, (0,) * 5, source=0xFFF60000)
        # Stop on return from the second ZpdPre branch, before re-registering the callback.
        repeat = g.run(pc, registers={4: ctx}, stop=0x63D1FC74)
        _check_transfer(repeat, 0x641E3A7C, 1, 0xFFF60000, 1, (0,) * 5, (1, 0, 0, 0, 0),
                        source=0xFFF60000)
    return _store_digest(stores)


# Optional E8146 confirmation. No snapshot or observer input is required for
# the cold matrix. Match the bytes before using any of the historical state.
SNAPSHOTS = {
    "preview60": "5b3c6a95a666b90777d38906b4fc075f76c168cc2be6ace9bf13474cfc948ae6",
    "rec60a": "98bf264b6a48e8031f6b972f5128dfe5c0592ab75acec42a149d664beeb4aad1",
    "rec60b": "ce177351b45b61325c622578900af45454139788ffa0aba36d85fb84cf079c3d",
}
TRACES = {
    "fullmodes": (8_492_167, "3c927062cc01df15b32aaba6fef5969c5eb42d42a9cd7f8b00d750ce9f98107d",
                  (69203, 89, 85, 316, 88, 1, 0, 1)),
    "full-idle": (64_078_168, "f20457134501ba28b86e590d832cc421cf37ad2197fc45de194c819ff63d06f4",
                  (743852, 762, 758, 1573, 43, 719, 0, 0)),
    "runHFR/idle": (18_167_150, "74dce69ee594b18dbe13123df2c290f86e16e98edcfcb251d5d114bd147194a0",
                    (93582, 404, 398, 1459, 0, 0, 1, 0)),
}
STORE = re.compile(rb" STORE pc=([a-f0-9]+) addr=([a-f0-9]+) val=([a-f0-9]+)\s*$")


def audit_trace(blob: bytes) -> dict[str, int]:
    """Compare consecutive *logged stores*. No inference of a bus read or CPU causality."""
    total = starts = repeated = selectors = hfr_offsets = 0
    previous = before = last = sample = None
    profiles = Counter()
    still = None
    for line in io.BytesIO(blob):
        if b" start " in line and b"lr=638cba83" in line:
            check("single still watch", still, None)
            for operand in (b"r0=00000003 ", b"r1=70b4323c ", b"r2=63d353b3 ",
                            b"r4=70b3c580 ", b"m[70b4323c]=00000001 fff60000"):
                check("still Start operand", operand in line, True)
            still = []
        if b" start_value " in line and b"lr=6377f085" in line:
            check("unpaired input", sample, None)
            regs = dict(re.findall(rb" (r\d+)=([a-f0-9]+)", line))
            if not all(f"r{i}".encode() in regs for i in range(9)):
                raise ReplayError("incomplete start_value watch")
            r = [int(regs[f"r{i}".encode()], 16) for i in range(9)]
            check("output address", (r[0], r[2], r[5], r[6]), (0xFC098280, r[8], 0x641E3E38, 0))
            check("watched resource", r[4] in (0x641E395C, 0x641E3A7C), True)
            profiles[r[4]] += 1
            sample = (0x63CD6D04, OUTPUT, r[2])
        if b" STORE " not in line:
            continue
        match = STORE.search(line)
        if not match:
            raise ReplayError("malformed store")
        pc, addr, value = event = tuple(int(v, 16) for v in match.groups())
        total += 1
        if still is not None and len(still) < 11:
            still.append(event)
        if sample is not None:
            check("watched input to store", event, sample)
            sample = None
        if 0xFC0AE000 <= addr < 0xFC0B0000 or 0xFC0A7C00 <= addr < 0xFC0A7E00:
            raise ReplayError(f"unexpected formatter store at {addr:#x} from {pc:#x}")
        if addr == OF[0] + 0x1C:
            check("stock OfSgc0 selector", (pc, value), (0x63786212, 0))
            selectors += 1
        if addr == OUTPUT:
            check("observed output writer", pc, 0x63CD6D04)
            check("observed address word", value in (0xFFFA0000, 0xFFFA0258, 0xFFF92780, 0xFFF60000), True)
            hfr_offsets += value == 0xFFFA0258
        if addr == ZPD:
            if value == 1:
                check("ZpdPre start PC", pc, 0x63780C48)
                check("address and channel before start", (before and before[:2], last),
                      ((0x63CD6D04, OUTPUT), (0x63CD6C20, 0xFC098280, 3)))
                starts += 1
                repeated += previous == 1
            else:
                check("ZpdPre script clear", (pc, value), (0x6378974E, 0))
            previous = value
        before, last = last, event
    check("dangling input", sample, None)
    if still is not None:
        check("eleven captured still stores", _store_digest(still), STILL_DIGEST)
    return dict(stores=total, starts=starts, previous_one=repeated, of0_selectors=selectors,
                resource37=profiles[0x641E395C], resource39=profiles[0x641E3A7C], hfr_offsets=hfr_offsets,
                still_start=int(still is not None))


def _snapshot(inputs: Inputs, name: str, data: bytes) -> dict:
    def restore() -> Guest:
        guest = Guest(inputs, WATCH)
        # Import only the captured data interval. Code and service links stay original.
        guest.vm.mem_write(0x64000000, data[0x64000000 - ORIL_BASE:0x645A21E4 - ORIL_BASE])
        return guest

    g = restore()
    check("captured options", bytes(g.vm.mem_read(OPTIONS, 0x50)), bytes(0x50))
    check("captured clocks", [g.word(a) for a in (0x641DCDA4, 0x641E3E14, 0x641E3E94,
                                                  0x642FEA40, 0x642FEA84)], [72, 72, 1, 0x8257, 0x8257])
    check("captured request", [g.word(a) for a in (MODE, REQUEST, REQUEST + 4)], [4, 1, 0xFFF92780])
    pending = int(name == "rec60a")
    check("captured pending", g.word(PENDING, 1), pending)
    for worker in (0x63921294, 0x63921474):
        _check_selector(restore().run(worker, HS), 0, 0)
    # An additional syntactic selector source in SuperSlowManagerMainLsi
    # requires DMM. Stop before the unbound BLX even in a captured context.
    prefix = restore().run(0x6391E718, 0x640D38C0, HS, stop=0x635DD780)
    check("DMM prefix", ([v.r1 for v in prefix.at(0x6391E744)], prefix.io), ([0x332], []))
    counts = []
    for value in (0, 1):
        g = restore()
        g.put(0xFC098280, 2)
        g.put(ZPD, value)
        t = g.run(0x6392678E, stop=0x6392679A)
        check("original HS_Main predicate", [v.r0 for v in t.at(0x63926796)], [1])
        check("request consumed", g.word(PENDING, 1), 0)
        if pending:
            _check_transfer(t, 0x641E3A7C, 3, 0xFFF92780, value, (0,) * 5, (0,) * 5)
        else:
            check("no pending request", t.io, [])
        counts.append(len(t.io))
    return {"pending": pending, "consumer_accesses": counts}


def verify_history(inputs: Inputs, root: Path) -> dict:
    reports = {}
    for name, (size, sha, expected) in TRACES.items():
        report = audit_trace(pinned(root / name / "trace.txt", size, sha))
        check(name, tuple(report.values()), expected)
        reports[name] = report
    for name, sha in SNAPSHOTS.items():
        data = pinned(root / "run60" / f"{name}.bin", 0x1800000, sha)
        reports[name] = _snapshot(inputs, name, data)
    return reports


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dev", type=Path, default=DEFAULT_DEV, help="unpacked v2.00 0700_part_image/dev")
    parser.add_argument("--history", type=Path, help="also check the six exact E8146 files in dfeout-qemu-8143")
    args = parser.parse_args()
    try:
        inputs = ensure_ready(args.dev)
        results = [replay(inputs, key, *row) for key, row in modes().items()]
        check("ordered MMIO matrix", matrix_digest(results), MATRIX_SHA256)
        _handoff_controls(inputs)
        _report_controls(inputs)
        _selection_controls(inputs)
        still = [_still(inputs, clear_gate=clear) for clear in (False, True)]
        history = verify_history(inputs, args.history) if args.history is not None else None
    except (OSError, ReplayError) as exc:
        parser.exit(1, f"DFE replay failed: {exc}\n")
    print(json.dumps({"modes": results, "matrix_sha256": matrix_digest(results), "still": still,
                      "controls": "passed", "history": history}, indent=2))


if __name__ == "__main__":
    main()
