"""Reconstruct EC gamma from the three archived E8146 QEMU observations.

Python extends the existing Unicorn gamma harness with opt-in history windows.
Run as python -m tools.research.avcam_gamma_history IMAGE RUN60 [--transition [--tcg LOG]].
"""

from __future__ import annotations

import argparse
from bisect import bisect_right
from collections import defaultdict
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
import struct
import sys

import unicorn as uc

from tools.research import avcam_gamma_replay as ec
from tools.research._avcam_gamma_oracle import Case, Tables, Words
from tools.research._avcam_gamma_qemu import (
    ANCHORS, COPY_JOBS, DIAG, EC_FIELDS, ENABLE, FILTER_FIELDS, FILTER_OUTPUTS, GATE_FIELDS,
    JOBS, LAST, MIDDLE, PINS, PREVIEW_CONFIG, RETAINED, SETTINGS, SLOT, TAG,
    Capture, HistoryMachine, TransitionMachine, ensure_ready, observed_bytes, read_trace,
)
from tools.research._avcam_gamma_vm import CALLBACK, FRAME, REQUEST, RETURN, SP, check


TONE = ec.TONE
BANK = (ec.BANKS, ec.BANKS + 0xB80)
CURRENT = ec.CONTROL + 0xB9C
INTERIORS = tuple(i for i in range(20) if i % 10 not in (0, 9))
# EC report destinations, apart from the two accumulating clip counts.
REPORT_FIELDS = (
    (0x710, 2), (0x718, 2), (0x720, 4), (0x1BC6, 1), (0x1C4C, 4), (0x20A6, 1),
    (0x20B5, 7), (0x20C0, 4), (0x20C6, 17), (0x20D8, 16), (0x2170, 1), (0x2DBE, 12),
)
# Only the two observation inputs can initialize a machine. rec60b supplies
# two interval counters and the comparison data, never a guest seed.
SOURCES = ("preview60", "rec60a")


def load_inputs(vm: HistoryMachine, source: Capture, prior: Capture | None = None):
    prior = prior or source
    if source.name not in SOURCES or prior.name not in SOURCES:
        raise ValueError("The second REC observation is comparison-only")
    for address, size in EC_FIELDS + GATE_FIELDS + FILTER_FIELDS:
        record = prior if RETAINED <= address < RETAINED + 80 else source
        vm.seed(address, record.read(address, size))
    # Check only the two strided numeric inputs read by the tone child.
    for i in range(99):
        check("tone statistics", (source.get(0x6449D737 + 10 * i, 4), source.get(0x6449DC9F + 2 * i)), (0, 0))
    vm.put(TONE + 0xC, source.get(TONE + 0xC), 1)
    for off, size in SETTINGS:
        value = source.read(ec.SNAPSHOT + off, size)
        check("two settings snapshots", source.read(ec.SECOND + off, size), value)
        vm.seed(ec.SNAPSHOT + off, value)
    mode, marker = (0x302, 0) if source.name == "preview60" else (0x308, 1)
    check("context", source.get(ec.SECOND + 2, 2), mode)
    for base in (ec.SAVED, ec.SNAPSHOT, ec.SECOND):
        check("scene, stl_mov_select, profile and alternate",
              (source.get(base + 0x13C, 4), source.get(base + 0x140, 4), source.get(base + 0x1BD),
               source.get(base + 0x634, 4)), (0, marker, 0, 0))
    # Rebuild the descriptor with a private pointee for its one tone halfword.
    # Neither a saved pointer nor the CamCore base is installed in the VM.
    query = source.get(0x643AE684 + 0x1E4, 2)
    check("two tone inputs", (query, source.get(0x643AF874 + 0x1E4, 2)), (1024, 1024))
    vm.put(ec.SNAPSHOT + 0x3F00, REQUEST + 0x1000)
    vm.put(REQUEST + 0x11E4, query, 2)
    vm.put(ec.CONTROL, source.get(ec.SECOND + 2, 2), 2)
    vm.put(ec.INDEX, 1, 1)
    vm.put(LAST, prior.get(LAST), 1)
    vm.put(TAG, prior.get(TAG), 1)
    vm.seed(ANCHORS, prior.read(ANCHORS, 40))
    vm.run("expand starting anchors", 0x63DBF090, RETURN,
           {0: ANCHORS, 1: ANCHORS + 20, 2: MIDDLE, 3: MIDDLE + 56}, ((MIDDLE, MIDDLE + 112),))
    vm.run("initialize work flags", 0x63DBBA32, RETURN, {0: ec.WORK},
           ((ec.WORK, ec.WORK + ec.WORK_SIZE),))
    vm.run("construct descriptor", 0x63D3D11E, RETURN, {0: ec.SNAPSHOT, 1: ec.DESCRIPTOR},
           ((ec.DESCRIPTOR, ec.DESCRIPTOR + 0xBC),))


@dataclass(frozen=True)
class Job:
    tag_stack: dict[int, int]
    tone_regs: dict[int, int]
    tone_stack: dict[int, int]


def select_tone(vm: HistoryMachine, mode: int, slot: int, entry: int):
    vm.put(ec.CONTROL, mode, 2)
    vm.run("tone route", 0x63B8CF08, 0x63B8CF0E, {5: ec.CONTROL},
           ((ec.CONTROL + 8, ec.CONTROL + 10), (CALLBACK, CALLBACK + 4)))
    check("selected object", vm.get(CALLBACK), slot)
    check("original callback", vm.get(slot + 12), entry)
    check("selected number", vm.get(ec.CONTROL + 8, 1), vm.get(slot))


def dispatch(vm: HistoryMachine, *, warm: bool, preview: bool = False) -> Job | None:
    """Run the selector for preview, direct REC or REC following preview."""
    check("starting callback", vm.get(CALLBACK), 0x64565150)
    check("initial mode", vm.get(ec.CONTROL, 2), 0x302 if preview else 0x308)
    if preview and not warm:
        raise ValueError("Cold dispatch is a REC control")
    slot, entry = (0x64565138, 0x63BB3B81) if warm else (0x64565150, 0x63DBDCED)
    if warm:
        select_tone(vm, 0x302, slot, entry)
    if not preview:
        select_tone(vm, 0x308, slot, entry)
    # The job reload prologue moves SP by 0xd0. Stop before its history copy.
    regs = vm.run("job arguments", 0x63B8CE7A, 0x63B91502,
                  {4: ec.GOT}, stack={0x3C: ec.OBJECT, 0x5C: BANK[0]}, depth=0xD0)
    tag = {off: vm.get(SP - 0xD0 + off) for off in (0xD4, 0xE8)}
    check("tag bases", (regs[4], tag[0xD4], tag[0xE8]),
          (ec.CONTROL, 0x643ECA18, TAG - 0xA91))
    saved = {i: vm.get(SP - 36 + 4 * (i - 4)) for i in range(4, 12)}
    stack = {i: vm.get(SP + i) for i in range(0x38, 0x60, 4)}
    result = vm.run("tone dispatch", 0x63B8CF38, 0x63BB3BF8 if warm else 0x63B8CF7C,
                    saved, stack=stack, depth=0xB8 if warm else 0)
    if vm.observe:
        check("dispatch target", vm.blocks[entry - 1], 1)
    if not warm:
        return None
    child = {i: vm.get(SP - 0xB8 + i) for i in (0x28, 0x30, 0x34)}
    check("tone child inputs", (result[4], child[0x30], child[0x34]), (ec.CONTROL, TONE, 0x643F0C6C))
    return Job(tag, {i: result[i] for i in range(4, 12)}, child)


def compare_tag(vm: HistoryMachine, job: Job, tag: int):
    vm.put(TAG, tag, 1)
    vm.run("compare tag", 0x63B95ABA, 0x63B95AC4, {4: ec.CONTROL},
           ((LAST, LAST + 1), (ENABLE, ENABLE + 1), (ec.CONTROL + 0x239, ec.CONTROL + 0x23A)),
           stack=job.tag_stack)
    check("retained tag", vm.get(LAST, 1), tag)


def changed(vm: HistoryMachine, job: Job, tag: int) -> bool:
    """Check both the writer and the distinct branch before the tone jobs."""
    different = tag != vm.get(LAST, 1)
    compare_tag(vm, job, tag)
    enabled = vm.get(ENABLE, 1)
    check("tone gate", enabled, int(different))
    if vm.observe:
        expected = [(LAST, 1, tag)] if different else []
        check("gate writes", vm.writes, expected + [(ENABLE, 1, int(different)), (ec.CONTROL + 0x239, 1, 0)])
        check("sequence reads", [(a, n) for a, n in vm.reads if a in (TAG, TAG + 1, LAST)],
              [(TAG, 1), (TAG + 1, 1), (LAST, 1)])
    end = 0x63BB3E0E if different else 0x63BB3E7C
    vm.run("tone callback branch", 0x63BB3E08, end, {4: ec.CONTROL})
    if vm.observe:
        check("callback enable read", vm.reads, [(ENABLE, 1)])
    return bool(enabled)


def update_word(previous: int, target: int) -> int:
    """The two shifts are five in this recording. Keep the strict comparison."""
    if not 16 <= previous <= 13312 * 32 or not 0 <= target <= 13312:
        raise ValueError("Outside the measured five-bit filter domain")
    bias = 16 if previous > target * 32 + 16 else -16
    return previous + target - (previous + bias) // 32


def check_filter(vm: HistoryMachine, previous: Words) -> Words:
    """Recover the unsmoothed targets from original stores *before* retention."""
    check("filter and expansion calls", (vm.blocks[0x63DBEEAC], vm.blocks[0x63DBF090]), (16, 1))
    first = next((i for i, (a, _, _) in enumerate(vm.writes) if a == RETAINED), None)
    if first is None:
        raise ValueError("Missing filter state writes")
    targets = {a: v for a, n, v in vm.writes[:first] if n == 2 and ANCHORS <= a < ANCHORS + 40}
    expected = [(0, 4, 0), (40, 4, 0), (36, 4, 13312), (76, 4, 13312)]
    for i in range(1, 9):
        for j in (i, i + 10):
            address = ANCHORS + 2 * j
            if address not in targets:
                raise ValueError(f"No original target at anchor {j}")
            word = update_word(previous[j], targets[address])
            expected.append((4 * j, 4, word))
            check(f"projected anchor {j}", vm.get(address, 2), word >> 5)
    check("retained state stores", vm.stores(RETAINED, 80), expected)
    return tuple(targets[ANCHORS + 2 * j] for j in INTERIORS)


def update_filter(vm: HistoryMachine, job: Job) -> Words | None:
    """Carry the callback's registers across the boundary before the active path."""
    previous = vm.words(RETAINED, 20)
    vm.seed(ANCHORS, b"\xA5" * (MIDDLE + 112 - ANCHORS))
    regs = vm.run("tone child setup", 0x63BB3E48, 0x63BC3EAE, job.tone_regs,
                  FILTER_OUTPUTS, stack=job.tone_stack, depth=0xF0)
    check("retained selector pair", vm.read(TONE + 0x515, 2), vm.read(CURRENT, 2))
    check("ordinary active path", (regs[4], regs[5], regs[8], regs[9], regs[10]),
          (TONE, 1, ec.GOT, 0, TONE + 12))
    prefix = vm.writes.copy()
    # This portion consumes no caller stack slots. Use a fresh private stack
    # to keep the 0x800-byte downward bound for the nested statistic routine.
    vm.run("active tone filter", 0x63BC3EAE, 0x63BC4010,
           {i: regs[i] for i in range(4, 12)}, FILTER_OUTPUTS)
    check("anchor copies", vm.read(ANCHORS + 40, 40), vm.read(ANCHORS, 40))
    check("retained shift", vm.get(TONE + 0x4E7, 1), 5)
    if vm.observe:
        written = {a + i for a, n, _ in prefix + vm.writes for i in range(n)}
        check("tone bytes written", len(written), 1379)
        return check_filter(vm, previous)
    return None


def normalize(vm: HistoryMachine):
    vm.run("normalize selection", 0x63B92D88, 0x63B92DF2,
           {3: vm.get(ec.OBJECT), 4: ec.CONTROL, 5: ec.OBJECT, 6: ec.GOT},
           ((ec.CONTROL + 0x2D0, ec.CONTROL + 0x2DC), (ec.CONTROL + 0x380, ec.CONTROL + 0x388),
            (ec.CONTROL + 0xBBC, ec.CONTROL + 0xBC0)))
    check("normalized selection", vm.get(ec.CONTROL + 0x2D8), vm.get(ec.SECOND + 0x140))


def mark(vm: HistoryMachine, base: int):
    vm.run("write marker", 0x63BA1FE2, 0x63BA1FEA, {4: ec.CONTROL, 5: base},
           ((base + 0x726, base + 0x727),))
    check("marker", vm.get(base + 0x726, 1), vm.get(ec.CONTROL + 0x2D8))


def verify_tone(vm: HistoryMachine, tables: Tables, row: int, words: Words):
    """Reduce only the oracle query to the terminal knot after checking both source endpoints."""
    check("tone input", vm.get(ec.WORK + 0x6BE, 2), 1024)
    if words[95] >= 1024:
        raise ValueError("Expected the saved tone input to exceed the last code")
    check("terminal bracket", (vm.get(DIAG + 0x3A, 1), vm.get(DIAG + 0x3B, 1)), (96, 95))
    check("coincident endpoints", struct.unpack("<4H", vm.read(DIAG + 0x60, 8)),
          (8191, 8191, words[94], words[95]))
    x = struct.unpack("<28H", vm.read(MIDDLE, 56))
    y = struct.unpack("<28H", vm.read(MIDDLE + 56, 56))
    check("equal middle axes", x, y)
    # The upper position is capped at slot 95. Both position values are 8191,
    # so the first interpolation is constant here even for input 1024.
    expected = ec.tone_result(words[:96], tables.records[2 * row + 1].positions,
                              words[95], tables.log, tables.exp, (x, y))
    measured = tuple(vm.get(DIAG + i, 2) for i in (0x40, 0x42, 0x46, 0x50))
    check("clipped tone path", measured + (vm.get(ec.WORK + 0x6C0, 2),), expected)


def compute(vm: HistoryMachine, tables: Tables, bank: int) -> Words:
    """Choose and populate the opposite bank, leaving the descriptor alone."""
    target = BANK[bank ^ 1]
    packet = target + 0x9C0
    count = vm.get(JOBS, 2)
    regs = vm.run("choose opposite bank", 0x63B8C7E4, 0x63B8C6B4, {},
                  ((JOBS, JOBS + 2),), depth=32)
    check("EC job", vm.get(JOBS, 2), (count + 1) & 0xFFFF)
    check("producer arguments", regs[4:6], (target, ec.OBJECT))
    check("producer descriptor", vm.get(ec.OBJECT + 0x38), BANK[bank])
    mark(vm, target)
    vm.run("carrier", 0x63BA376C, 0x63BA37F2, {0: 0, 1: 0, 2: 0, 3: 0, 5: target},
           ((target + 0xF0, target + 0xF2), (target + 0x748, target + 0x93E),
            (target + 0xB72, target + 0xB80)), stack={0x3A0: TONE})
    check("carrier arrays", vm.read(target + 0x836, 112), vm.read(MIDDLE, 112))
    marker = BANK[bank] + 0x726
    case = Case(marker=vm.get(marker, 1))
    row, first = tables.pair(case)
    query = vm.get(ec.CONFIG + (0x3E6 if case.lane else 0x3F4), 2)
    # Poison every generated code, exponent and position, including on repeated jobs.
    vm.seed(ec.WORK, b"\xA5" * (ec.PACKET + 9))
    vm.seed(ec.WORK + 0x330, b"\xA5" * 384)
    vm.seed(packet, b"\x5A" * ec.PACKET)
    result = vm.run("EC producer", 0x63B8C6C8, 0x63DBBB3A, {4: regs[4], 5: regs[5]},
                    ((ec.WORK, ec.WORK + ec.WORK_SIZE), (packet, packet + 0x1AC),
                     ec.REPORTS, (CURRENT, CURRENT + 13)), depth=56)
    words, inv = ec.verify_result(vm, tables, case, ec.WORK, row, query)
    ec.verify_transfer(vm, packet, words, "bank packet")
    check("row pair", vm.read(ec.WORK + 0x637, 3), bytes((row, first, row)))
    check("row saved", (vm.get(CURRENT, 1), vm.get(CURRENT + 2, 2)), (row, inv))
    verify_tone(vm, tables, row, words)
    check("tone and row", (vm.get(packet + ec.PACKET, 2), vm.get(packet + ec.PACKET + 2, 1)),
          (vm.get(ec.WORK + 0x6C0, 2), row))
    if vm.observe:
        check("EC bytes written", len({a + i for a, n, _ in vm.writes for i in range(n)}), 1492)
        check("marker source", [(a, n) for a, n in vm.reads if a in (marker, target + 0x726)],
              [(marker, 1)])
    ec.capture_snapshot(vm, result)
    vm.run("toggle", 0x63B8C806, 0x63B8C816, {4: ec.OBJECT, 5: ec.INDEX},
           ((ec.INDEX, ec.INDEX + 1),))
    check("flipped index", vm.get(ec.INDEX, 1), bank ^ 1)
    return words


def publish(vm: HistoryMachine, bank: int) -> Words:
    """Read the actual descriptor. The index may already have changed."""
    address = BANK[bank] + 0x9C0
    check("publication bank", vm.get(ec.DESCRIPTOR + 0x80) + 0x278, address)
    words = vm.words(address, 105)
    vm.seed(ec.BUFFER, b"\xCC" * ec.PACKET)
    vm.run("publish", 0x63B9F80E, 0x63B9F864, {9: ec.DESCRIPTOR, 5: ec.SNAPSHOT + 0x266C},
           ((ec.SNAPSHOT + 0x2860, ec.SNAPSHOT + 0x286A), (ec.BUFFER, ec.BUFFER + ec.PACKET)))
    ec.verify_transfer(vm, ec.BUFFER, words, "published packet")
    if vm.observe:
        check("published source", vm.reads[-105:], [(address + 4 * i, 4) for i in range(105)])
    return words


def pqd_stores(words: Words) -> list[tuple[int, int, int]]:
    if len(words) != 105:
        raise ValueError("PQD expects 96 codes and nine exponent words")
    controls = [(FRAME + off, 4, value) for off, value in
                ((0x480, 0), (0x484, 0), (0x488, 0), (0x4B8, 1))]
    flag = (SLOT + 0x314, 1, 1)
    codes = [(FRAME + 0x300 + 4 * i, 4, value) for i, value in enumerate(words[:96])]
    meta = [(FRAME + 0x494 + 4 * i, 4, value) for i, value in enumerate(words[96:])]
    return controls + [flag] + codes + meta + [flag]


def handoff(vm: HistoryMachine, packet: Words):
    """Stop before the logger. Run the independent post-log window to both setter returns."""
    debug = vm.run("CamE logging branch", 0x639219B4, 0x639219D0, {0: REQUEST}, depth=24)
    check("CamE diagnostic", debug[0], 0x63F17706)
    vm.put(SLOT + 0x310, 0)
    vm.run("null CamE destination", 0x639219D4, 0x63921A12, {})
    if vm.observe:
        check("no PQD calls", vm.blocks[ec.PQD], 0)
    # The getter adds the original offsets to a synthetic base. Only private
    # RAM at FRAME+0x300..0x4bb can receive the stores. No MMIO is mapped.
    vm.put(SLOT + 0x310, FRAME - 0x15000)
    vm.put(SLOT + 0x314, 0, 1)
    vm.seed(FRAME + 0x2FC, b"\xAD" * 0x1C4)
    vm.run("CamE and PQD setters", 0x639219D4, 0x639219FA, {},
           ((FRAME + 0x300, FRAME + 0x48C), (FRAME + 0x494, FRAME + 0x4BC),
            (SLOT + 0x314, SLOT + 0x315)))
    expected = pqd_stores(packet)
    if vm.observe:
        check("PQD call counts", tuple(vm.blocks[p] for p in (ec.PQD, 0x63CC543A, 0x63CC5478)), (1, 1, 1))
        check("PQD packet reads", [(a, n) for a, n in vm.reads if ec.BUFFER <= a < ec.BUFFER + ec.PACKET],
              [(ec.BUFFER + 4 * i, 4) for i in range(105)])
        check("PQD ordered stores", vm.writes, expected)
    for address, width, value in expected:
        check("PQD RAM", vm.get(address, width), value)
    for offset, size in ((0x2FC, 4), (0x48C, 8), (0x4BC, 4)):
        check("PQD guard", vm.read(FRAME + offset, size), b"\xAD" * size)
    return ec.digest(expected)


def observe_sample(vm: HistoryMachine, sample: Capture) -> dict:
    """Compare only after both banks and the current work record have been generated."""
    for address, size in (
        (ec.WORK, ec.WORK_SIZE), (ec.SHADOW, ec.WORK_SIZE), (MIDDLE, 112),
        (CURRENT, 13), (ec.INDEX, 1), (ec.CONTROL, 2), (ec.CONTROL + 0x2D8, 4),
    ):
        sample.compare(vm, address, size)
    for off, size in REPORT_FIELDS:
        sample.compare(vm, ec.REPORT + off, size)
    for base in BANK:
        for off, size in ((0x726, 1), (0x836, 112), (0x9C0, 0x1AC)):
            sample.compare(vm, base + off, size)
    check("tone source pointee", sample.get(ec.OBJECT + 0x40, 4), 0x643AE684)
    for descriptor in (ec.SECOND_DESC, ec.OBJECT):
        for off in (0x38, 0x80):
            sample.compare(vm, descriptor + off, 4)
    # Compare both publication candidates. Only the pointer differentiates
    # them in the samples. A mixed-marker control below separates the payloads.
    before = publish(vm, 0)
    ec.refresh(vm, 1)
    after = publish(vm, 1)
    check("same packet across refresh", before, after)
    for address, size in ((ec.BUFFER, ec.PACKET), (ec.SNAPSHOT + 0x2860, 4),
                          (ec.SNAPSHOT + 0x2865, 1), (ec.SNAPSHOT + 0x2868, 2)):
        sample.compare(vm, address, size)
    pointer = sample.get(ec.DESCRIPTOR + 0x38, 4)
    if pointer not in BANK:
        raise ValueError("Unexpected CamE bank")
    check("CamE subrecord pointer", sample.get(ec.DESCRIPTOR + 0x80, 4), pointer + 0x748)
    check("CamE tone source", sample.get(ec.DESCRIPTOR + 0x40, 4),
          (0x643AE684, 0x643AF874)[BANK.index(pointer)])
    # Check the snapshot separately. The setter has a different base and a
    # different final flag in private RAM, and is not a QEMU execution trace.
    check("saved CamE slot and flag", (sample.get(SLOT + 0x310, 4), sample.get(SLOT + 0x314)),
          (0xF3000000, 0))
    check("zero alternate selector", sample.get(SLOT + 0x7C8), 0)
    for base in (ec.DEVELOP, ec.DUAL):
        check("empty capture work area", sample.read(base, ec.WORK_SIZE), bytes(ec.WORK_SIZE))
    return {
        "job_count": sample.get(JOBS, 2), "tag": sample.get(TAG),
        "index": vm.get(ec.INDEX, 1), "descriptor_bank": BANK.index(pointer),
        "marker": vm.get(BANK[0] + 0x726, 1),
        "context": hex(vm.get(ec.CONTROL, 2)), "saved_slot_flag": sample.get(SLOT + 0x314),
        "row": vm.get(CURRENT, 1), "column": vm.get(CURRENT + 1, 1),
        "query": vm.get(ec.WORK + 0x6C6, 2), "inverse": vm.get(CURRENT + 2, 2),
        "tone": vm.get(ec.WORK + 0x6C0, 2),
        "packet_sha256": ec.table_hash(after),
        "work_sha256": sha256(vm.read(ec.WORK, ec.WORK_SIZE)).hexdigest(),
        "middle_sha256": sha256(vm.read(MIDDLE, 112)).hexdigest(),
        "pqd_stores_sha256": handoff(vm, after),
    }


def start(vm: HistoryMachine, tables: Tables, source: Capture, prior: Capture | None = None):
    """Two controlled jobs under one set of inputs. Their order is an experiment."""
    load_inputs(vm, source, prior)
    for bank in (1, 0):
        ec.refresh(vm, bank)
        ec.copy_descriptor(vm)
        normalize(vm)
        if bank == 1:
            # Bootstrap the starting marker with the same original writer.
            mark(vm, BANK[1])
        compute(vm, tables, bank)


def marker_control(vm: HistoryMachine, tables: Tables, source: Capture) -> dict:
    """Change one old marker. Keep the new setting and both inverse inputs fixed."""
    load_inputs(vm, source)
    ec.refresh(vm, 1)
    ec.copy_descriptor(vm)
    normalize(vm)
    mark(vm, BANK[1])
    vm.put(BANK[1] + 0x726, vm.get(BANK[1] + 0x726, 1) ^ 1, 1)
    old = compute(vm, tables, 1)
    ec.refresh(vm, 0)
    ec.copy_descriptor(vm)
    new = compute(vm, tables, 0)
    check("old descriptor selects prior packet", publish(vm, 0), old)
    ec.refresh(vm, 1)
    check("refreshed descriptor selects new packet", publish(vm, 1), new)
    changes = [sum(a != b for a, b in zip(old[s], new[s])) for s in (slice(96), slice(96, 105))]
    check("mixed-bank control", changes, [86, 4])
    source.compare(vm, ec.BUFFER, ec.PACKET)
    return {"codes_changed": changes[0], "metadata_changed": changes[1],
            "before_refresh": ec.table_hash(old), "after_refresh": ec.table_hash(new)}


def capture_controls(vm: HistoryMachine, tables: Tables, source: Capture) -> dict:
    """Hypothetical capture frames consume a freshly computed shadow, never saved output."""
    # The private frame, side buffer and quiet reporter are E2000003 fixtures.
    vm.seed(FRAME, bytes(0x8000))
    vm.put(ec.CONTEXT + 0x6614, FRAME + 0x5000)
    vm.put(FRAME + 0x6678, ec.SIDE - 0x12FC)
    vm.put(0x6449ABF5, 1, 1)
    for address, size in ((0x643E0A00, 2), (0x643E4FF0, 4), (0x643E53CC, 4),
                          (0x643E4EC4, 4), (0x64334358, 2), (0x643E1666, 1)):
        vm.seed(address, source.read(address, size))
    case = Case(marker=vm.get(ec.CONTROL + 0x2D8))
    pair = ec.pack_capture(vm, tables, case)
    query = vm.get(ec.PARAMS + 0x106, 2)
    result = {}
    for mode, row in zip((0, 17), pair):
        vm.put(ec.CONTEXT + 0x1E0, mode)
        routes = []
        for review in (False, True):
            vm.seed(ec.SIDE, b"\xCD" * ec.PACKET)
            vm.seed(ec.OUTPUT, b"\xBE" * ec.PACKET)
            saved = ec.develop_args(vm, pre_review=review)
            work = REQUEST + 0x2000 if review else ec.DEVELOP
            vm.seed(work, b"\xA7" * ec.WORK_SIZE)
            regs = {i: saved[i] for i in (7, 9, 10)}
            outputs = ((work, work + ec.WORK_SIZE), ec.REPORTS, (ec.OUTPUT, ec.OUTPUT + ec.PACKET))
            if review:
                regs[4] = work
            else:
                outputs += ((ec.SIDE, ec.SIDE + ec.PACKET),)
            vm.run("pre-review" if review else "develop", 0x63B7CFD0 if review else 0x63B7CFCC,
                   0x63B7D030, regs, outputs)
            words, inverse = ec.verify_result(vm, tables, case, work, row, query)
            ec.verify_transfer(vm, ec.OUTPUT, words, "capture packet")
            if review:
                check("no side copy", vm.read(ec.SIDE, ec.PACKET), b"\xCD" * ec.PACKET)
            else:
                ec.verify_transfer(vm, ec.SIDE, words, "develop side copy")
            if vm.observe:
                check("selector read", [(a - ec.PARAMS, n) for a, n in vm.reads
                                        if ec.PARAMS + 0xFE <= a < ec.PARAMS + 0x100],
                      [(0xFF if mode == 17 else 0xFE, 1)])
            routes.append((row, query, inverse, ec.table_hash(words)))
        check("pre-review and develop", routes[0], routes[1])
        result[str(mode)] = dict(zip(("row", "query", "inverse", "packet_sha256"), routes[0]))
    source.compare(vm, ec.BUFFER, ec.PACKET)
    return result


@dataclass(frozen=True)
class FilterState:
    words: bytes
    anchors: bytes
    expanded: bytes

    @classmethod
    def read(cls, memory):
        return cls(memory.read(RETAINED, 80), memory.read(ANCHORS, 40), memory.read(MIDDLE, 112))

    def differences(self, other: FilterState) -> tuple[int, ...]:
        """Counts in elements, with the two repeated axes counted separately."""
        def count(fmt: str, a: bytes, b: bytes) -> int:
            return sum(x != y for x, y in zip(struct.unpack(fmt, a), struct.unpack(fmt, b)))
        return (count("<20I", self.words, other.words), count("<20H", self.anchors, other.anchors),
                count("<56H", self.expanded, other.expanded))

    def digest(self):
        return sha256(self.words + self.anchors + self.expanded).hexdigest()


def interval(first: Capture, last: Capture) -> tuple[int, int]:
    jobs = (last.get(JOBS, 2) - first.get(JOBS, 2)) & 0xFFFF
    updates = (last.get(TAG) - first.get(TAG)) & 255
    check("E8146 interval", (jobs, updates), (138, 69))
    return jobs, updates


def transition_control(vm: HistoryMachine, tables: Tables, preview: Capture, rec: Capture) -> dict:
    """Test the unsupported assumption that the first REC inputs applied throughout."""
    start(vm, tables, rec, prior=preview)
    job = dispatch(vm, warm=True)
    if job is None:
        raise ValueError("Missing tone job")
    tag = preview.get(TAG)
    limit = (rec.get(TAG) - tag) & 255
    check("preview to REC tag distance", limit, 134)
    generated = []
    for step in range(1, limit + 1):
        check("advancing tag", changed(vm, job, (tag + step) & 255), True)
        update_filter(vm, job)
        generated.append(FilterState.read(vm))
    target = FilterState.read(rec)
    errors = [(i, *state.differences(target)) for i, state in enumerate(generated, 1)]
    best = min(errors, key=lambda row: row[1:])
    check("nearest cross-mode state", best, (49, 2, 2, 10))
    check("full tag distance", errors[-1], (134, 14, 14, 46))
    return {"nearest": best, "at_tag_distance": errors[-1], "errors_sha256": ec.digest(errors)}


def tag_order(order: str, updates: int) -> tuple[int, ...]:
    """Offsets from the first REC tag. Only the endpoints were sampled."""
    changes = tuple(range(1, updates + 1))
    if order == "paired":
        return tuple(j for i in changes for j in (i, i))
    if order == "front":
        return changes + (updates,) * updates
    if order == "late":
        return changes[:-1] + (updates - 1,) * (updates - 1) + (updates, updates)
    raise ValueError(f"Unknown order {order}")


def matching_counts(initial: Words, final: Words, preview: Words, movie: Words,
                    jobs: int) -> list[tuple[int, int]]:
    """Search one switch and at most one filter update per job, including zero."""
    if not 0 <= jobs <= 434 or any(len(v) != 16 for v in (initial, final, preview, movie)):
        raise ValueError("Expected 16 interiors and at most 434 jobs")
    matches = []
    for p in range(jobs + 1):
        state = initial
        for r in range(jobs - p + 1):
            if state == final:
                matches.append((p, r))
            if p + r < jobs:
                state = tuple(map(update_word, state, movie))
        if p < jobs:
            initial = tuple(map(update_word, initial, preview))
    return matches


def suppressed_jump(vm: TransitionMachine, job: Job):
    """Reproduce the two high input bytes seen at the four-tag gap."""
    tag = (vm.get(LAST, 1) + 4) & 255
    inhibit = ec.CONTROL + 0x239
    flags = (TAG - 0x1F, TAG - 0xA)
    for address in flags:
        check("initial input flag", vm.get(address, 1), 0)
        vm.put(address, 1, 1)
    compare_tag(vm, job, tag)
    check("overridden gate", (vm.get(ENABLE, 1), vm.get(inhibit, 1)), (0, 1))
    if vm.observe:
        check("ordered override", vm.writes, [(LAST, 1, tag), (ENABLE, 1, 1), (inhibit, 1, 0),
                                              (ENABLE, 1, 0), (inhibit, 1, 1)])
    vm.run("early tone exit", 0x63BB3B80, 0x63BB3E7C, {1: ec.CONTROL}, depth=0x70)
    if vm.observe:
        check("early tests", vm.reads[-2:], [(inhibit - 1, 1), (inhibit, 1)])
    for address in flags:
        vm.put(address, 0, 1)


def from_preview(vm: TransitionMachine, tables: Tables, preview: Capture):
    """Run a fitted sequence from preview alone. Omit holds and unrelated jobs."""
    check("transition source", preview.name, "preview60")
    start(vm, tables, preview)
    for off, size in PREVIEW_CONFIG:
        vm.seed(ec.CONFIG + off, preview.read(ec.CONFIG + off, size))
    job = dispatch(vm, warm=True, preview=True)
    if job is None:
        raise ValueError("Missing preview callback")
    targets = {}
    trace = []

    def advance(mode: int, count: int) -> tuple[FilterState, int]:
        for _ in range(count):
            check("ordinary update", changed(vm, job, (vm.get(LAST, 1) + 1) & 255), True)
            values = update_filter(vm, job)
            if vm.observe:
                check("stationary targets", values, targets.setdefault(mode, values))
            trace.append(FilterState.read(vm).digest())
        return FilterState.read(vm), vm.get(LAST, 1)

    advance(0, 81)
    packets = []
    # The first new marker and the first new packet belong to successive jobs.
    # Keep the preview numeric fields and reuse the saved tone arguments.
    for bank, context, slot, entry in ((1, 0x324, 0x64565088, 0x63DBD9D9),
                                       (0, 0x307, 0x64565138, 0x63BB3B81)):
        ec.refresh(vm, bank)
        ec.copy_descriptor(vm)
        vm.put(ec.SECOND + 0x140, 1)
        select_tone(vm, context, slot, entry)
        normalize(vm)
        packet = compute(vm, tables, bank)
        ec.refresh(vm, bank ^ 1)
        check("refresh and publish", publish(vm, bank ^ 1), packet)
        packets.append(ec.table_hash(packet))
    select_tone(vm, 0x308, 0x64565138, 0x63BB3B81)
    suppressed_jump(vm, job)
    first = advance(1, 49)
    second = advance(1, 69)
    return (first, second, packets, ec.digest(trace)), targets


def check_cadence(tags: list[int], updates: list[int], start: int) -> dict:
    """Compare equal-phase windows, keeping the unaligned first job explicit."""
    if not 0 <= start < len(tags) - 138 or len(tags) != len(updates):
        raise ValueError("Incomplete REC interval")
    phase = int(tags[start + 1] == tags[start])
    if phase:
        check("leading hold", updates[start + 1], 0)
    first = start + 1 + phase
    labels = tuple((tag - tags[first - 1]) & 255 for tag in tags[first:first + 138])
    check("measured REC tags", labels, tag_order("paired", 69))
    flags = updates[first:first + 138]
    check("measured REC filters", flags, [1, 0] * 69)
    late = tag_order("late", 69)
    late_flags = [int(a != b) for a, b in zip((0,) + late, late)]
    return {"first_change": first, "leading_holds": phase, "updates": sum(flags),
            "late_tag_mismatches": sum(a != b for a, b in zip(labels, late)),
            "late_filter_mismatches": sum(a != b for a, b in zip(flags, late_flags))}


def trace_filters(probes, starts, markers, targets, first: int) -> list[int]:
    """Carry one measured initial state across all subsequent calls without reseeding."""
    updates = [0] * len(markers)
    state = None
    for call, done in zip(probes[0x63BC3FE0], probes[0x63BC3FE4], strict=True):
        j = bisect_right(starts, call["index"])
        if not j or done["index"] <= call["index"]:
            raise ValueError("Unpaired filter call")
        check("filter return job", bisect_right(starts, done["index"]), j)
        updates[j] += 1
        if j < first:
            continue
        before = struct.unpack("<20I", observed_bytes(call, RETAINED, 80))
        if state is None:
            state = list(before)
        check("prior filter words", tuple(state), before)
        values = struct.unpack("<20H", observed_bytes(call, ANCHORS, 40))
        check("measured targets", tuple(values[i] for i in INTERIORS), targets[markers[j]])
        for i in INTERIORS:
            state[i] = update_word(state[i], values[i])
        check("filtered words", observed_bytes(done, RETAINED, 80), ec.packed(tuple(state)))
    return updates


def trace_report(path: Path, tables: Tables, targets: dict[int, Words]) -> dict:
    """Cross-check gamma publications and setter writes in a pinned full-system trace."""
    run, probes, writes = read_trace(path)
    expected = defaultdict(list)
    packets = {row: tables.packet(row, Case()) for row in (0, 10)}

    def store_packet(address, words):
        for i, word in enumerate(words):
            expected[address + 4 * i].append((4, word))

    def reg(event, n):
        return int(event["regs"][f"r{n}"], 16)

    # One direct build initializes CamE before the first EC job.
    store_packet(ec.BUFFER, packets[0])
    check("initial and per-job builds", len(probes[ec.BUILDER]), run.jobs + 1)
    check("adjusted path", len(probes[ec.RESAMPLE]), 0)
    sites = (0x63929600, 0x63B8C6AA, 0x63B8BE42, 0x63B8CF78, 0x63BB2CF6, 0x63BA1FE6,
             0x63BA830A, 0x63BA830E, 0x63BA8EC2, 0x63BA921C, 0x63B8C814, 0x63921B94, 0x63B9F840, 0x63B9F844)
    groups = [probes[pc][1:] if pc in (0x63BA8EC2, 0x63BA921C) else probes[pc] for pc in sites]
    check("one hit per job", [len(g) for g in groups], [run.jobs] * len(sites))
    tags, settings, markers, rows, published = [0], [0], [0], [0], [-1]
    jumps = []
    for j, events in enumerate(zip(*groups), 1):
        issue, count, tag, dispatch_event, invoke, mark, read, old, slot, direct, toggle, refresh, copy, done = events
        order = [published[-1]] + [e["index"] for e in events]
        check("EC publication order", order, sorted(order))
        bank = j & 1
        dst = BANK[bank]
        check("job and prior tag", (reg(count, 2), reg(tag, 2)), (j, tags[-1]))
        tags.append(reg(tag, 3))
        check("read previous marker", (reg(read, 3), reg(old, 3)), (BANK[bank ^ 1], markers[-1]))
        marker = reg(mark, 3)
        markers.append(marker)
        check("mark and toggle", (reg(mark, 5), reg(toggle, 3)), (dst, bank))
        scene, setting = struct.unpack("<II", observed_bytes(issue, ec.SECOND + 0x13C, 8))
        settings.append(setting)
        if j > run.preview_end - 48:
            mode = int.from_bytes(observed_bytes(issue, ec.SECOND + 2, 2), "little")
            if mode not in (0x302, 0x324, 0x307, 0x308):
                raise ValueError(f"Unexpected EC context {mode:#x}")
            check("normalized marker", marker, int(mode != 0x302))
            entry = 0x63DBD9D9 if mode == 0x324 else 0x63BB3B81
            check("tone callback", reg(invoke, 4), entry)
            if ((tags[j] - tags[j - 1]) & 255) == 4:
                check("jump flags", [observed_bytes(tag, a, 1) for a in (TAG - 0x1F, TAG - 0xA)],
                      [b"\x01", b"\x01"])
                check("jump gate", observed_bytes(dispatch_event, ec.CONTROL, 12)[11], 0)
                check("early inhibit", observed_bytes(dispatch_event, ec.CONTROL + 0x238, 2), b"\0\1")
                jumps.append(j)
        row, _ = tables.pair(Case(primary=scene, marker=reg(old, 3)))
        rows.append(row)
        number = 2 * row + 1
        check("direct source", (reg(slot, 3), reg(direct, 6)), (number, tables.records[number].address))
        check("refresh and copy", (reg(refresh, 0), reg(copy, 0), reg(copy, 1), reg(copy, 2)),
              (dst, ec.BUFFER, dst + 0x9C0, ec.PACKET))
        check("CamE packet", observed_bytes(done, ec.BUFFER, ec.PACKET), ec.packed(packets[row]))
        published.append(done["index"])
        expected[dst + 0x726].append((1, marker))
        expected[ec.INDEX].append((1, bank))
        store_packet(dst + 0x9C0, packets[row])
        store_packet(ec.BUFFER, packets[row])

    starts = [e["index"] for e in probes[0x63B8C6AA]]
    updates = trace_filters(probes, starts, markers, targets, run.preview_end - 47)
    check("one suppressed jump", [updates[j] for j in jumps], [0])
    preview = updates[run.preview_end - 47:run.preview_end + 1]
    check("preview cadence", [sum(preview[i:i + 4]) for i in range(45)], [1] * 45)
    rec = check_cadence(tags, updates, run.rec_a)
    switch = markers.index(1)
    check("one-job lag", rows.index(10), switch + 1)

    callbacks = [probes[pc] for pc in (0x639219B4, ec.PQD, 0x63CC543A, 0x63CC5478, 0x639219FA)]
    served = []
    for events in zip(*callbacks, strict=True):
        order = [e["index"] for e in events]
        check("CamE and setter order", order, sorted(order))
        entry, call = events[:2]
        j = bisect_right(published, entry["index"]) - 1
        check("last publication at PQD", bisect_right(published, call["index"]) - 1, j)
        words = packets[rows[j]]
        check("PQD source", observed_bytes(call, ec.BUFFER, ec.PACKET), ec.packed(words))
        served.append(j)
        for address, size, value in pqd_stores(words):
            if address != SLOT + 0x314:
                address = 0xF3015000 + address - FRAME
            expected[address].append((size, value))
    # The slot flag also has an initializer and a separate clear per job.
    flag = SLOT + 0x314
    check("slot clears", writes[flag].count((1, 0)), run.jobs + 1)
    writes[flag] = [item for item in writes[flag] if item != (1, 0)]
    for address, sequence in expected.items():
        check(f"stores at {address:#x}", writes[address], sequence)
    first_movie_call = next((j for j in served if rows[j] == 10), None)
    if first_movie_call is None:
        raise ValueError("Missing movie PQD call")
    return {"sha256": run.sha256, "publications": run.jobs, "first_setting": settings.index(1),
            "first_marker": switch, "filters_checked": sum(updates[run.preview_end - 47:]),
            "first_movie_packet": rows.index(10), "preview_updates_in_48": sum(preview),
            "suppressed_jump_job": jumps[0], "recording": rec, "callbacks": len(served),
            "pqd_word_stores": 109 * len(served),
            "first_movie_callback_after_publication": first_movie_call}


def transition_replay(image_path: Path, directory: Path, tcg: Path | None = None) -> dict:
    image, captures = ensure_ready(image_path, directory, transition=True)
    preview, first, second = captures
    tables = Tables(image)
    observed, targets = from_preview(TransitionMachine(image, True), tables, preview)
    clean, _ = from_preview(TransitionMachine(image, False), tables, preview)
    check("transition without observation hooks", clean, observed)
    a, b, packets, trace = observed
    for sample, (state, tag) in zip((first, second), (a, b)):
        check(sample.name + " filter", state.differences(FilterState.read(sample)), (0, 0, 0))
        check(sample.name + " tag", tag, sample.get(TAG))
    check("two publications", packets, [sha256(c.read(ec.BUFFER, ec.PACKET)).hexdigest()
                                        for c in (preview, first)])

    def interiors(sample):
        return tuple(sample.get(RETAINED + 4 * j, 4) for j in INTERIORS)

    jobs = (first.get(JOBS, 2) - preview.get(JOBS, 2)) & 0xFFFF
    check("transition jobs", jobs, 434)
    matches = matching_counts(interiors(preview), interiors(first), targets[0], targets[1], jobs)
    check("single-switch fits", matches, [(81, 49)])
    report = {"image_sha256": sha256(image).hexdigest(), "qemu_sha256": PINS,
            "unicorn": uc.__version__, "no_observation_hooks_match": True,
            "jobs": jobs, "matching_preview_and_movie_updates": matches,
            "suppressed_tag_distance": 4, "subsequent_movie_updates": 69,
            "target_sha256": [ec.table_hash(targets[i]) for i in (0, 1)],
            "filter_sha256": [a[0].digest(), b[0].digest()], "filter_trace_sha256": trace,
            "publication_sha256": packets}
    if tcg is not None:
        report["tcg"] = trace_report(tcg, tables, targets)
    return report


def reload_control(vm: HistoryMachine, bank: int):
    vm.run("reload gamma history", 0x63B8CE7A, 0x63B91506, {4: ec.GOT},
           ((ec.CONTROL, ec.CONTROL + 0xFB8),), stack={0x3C: ec.OBJECT, 0x5C: BANK[bank ^ 1]},
           depth=0xD0)
    check("control reload", vm.read(ec.CONTROL, 0xFB8), vm.read(ec.HISTORY, 0xFB8))


def retain(vm: HistoryMachine):
    # The entry counter and the copy are separate windows. No return from
    # the intervening jobs is supplied to the guest.
    before = vm.get(COPY_JOBS, 2)
    vm.run("retention counter", 0x63B8C6E4, 0x63B8C6FA, {0: ec.DESCRIPTOR},
           ((COPY_JOBS, COPY_JOBS + 2),), depth=8)
    check("retention job", vm.get(COPY_JOBS, 2), (before + 1) & 0xFFFF)
    ec.retain_control(vm, False)


def predict(vm: HistoryMachine, tables: Tables, first: Capture, jobs: int, updates: int,
            order: str) -> tuple[dict[int, FilterState], str, Job]:
    """Generate an interval without access to the second REC dump."""
    start(vm, tables, first)
    job = dispatch(vm, warm=True)
    if job is None:
        raise ValueError("Missing tone job")
    for address, size in ((JOBS, 2), (COPY_JOBS, 2), (DIAG + 0x3E, 1), (DIAG + 0x44, 1)):
        vm.seed(address, first.read(address, size))
    tag = first.get(TAG)
    check("initial sequence", vm.get(LAST, 1), tag)
    check("initial tag hold", changed(vm, job, tag), False)
    check("copy gates", (first.get(ec.SNAPSHOT + 0x1014, 4), first.get(0x6449AA6E)), (0, 0))
    vm.put(ec.HISTORY + 0xFB4, first.get(ec.CONTROL + 0xFB4), 1)
    ec.retain_control(vm, False)
    first.compare(vm, ec.HISTORY + 0xFB4, 1)
    steps = {}
    trace = []
    count = 0
    schedule = tag_order(order, updates)
    check("job count", len(schedule), jobs)
    for i, step in enumerate(schedule):
        bank = 1 ^ (i & 1)
        ec.refresh(vm, bank)
        ec.copy_descriptor(vm)
        reload_control(vm, bank)
        normalize(vm)
        if changed(vm, job, (tag + step) & 255):
            update_filter(vm, job)
            count += 1
            steps[count] = FilterState.read(vm)
        packet = compute(vm, tables, bank)
        # Model a pending final retention. Test this choice against the
        # separate wrapper counter, both low bytes and the retained gate.
        if i + 1 < jobs:
            retain(vm)
        trace.append((vm.get(JOBS, 2), vm.get(LAST, 1), vm.get(ENABLE, 1), vm.get(ec.INDEX, 1),
                      vm.get(COPY_JOBS, 2), vm.get(ec.HISTORY + 11, 1),
                      FilterState.read(vm).digest(), ec.table_hash(packet)))
    check("changed tag count", count, updates)
    return steps, ec.digest(trace), job


def compare_prediction(vm: HistoryMachine, sample: Capture, *, held: int) -> dict:
    for start, end in FILTER_OUTPUTS:
        sample.compare(vm, start, end - start)
    for address, size in ((JOBS, 2), (TAG, 1), (LAST, 1), (ENABLE, 1), (CALLBACK, 4),
                          (ec.CONTROL + 8, 2), (DIAG + 0x3E, 1), (DIAG + 0x44, 1),
                          (COPY_JOBS, 2), (ec.CONTROL + 0xFB4, 1), (ec.HISTORY + 0xFB4, 1),
                          (ec.HISTORY + 0x7F8, 1), (ec.HISTORY + 0xB9C, 13)):
        sample.compare(vm, address, size)
    check("retained enable, simulated and saved", (vm.get(ec.HISTORY + 11, 1), sample.get(ec.HISTORY + 11)),
          (held, 1))
    return observe_sample(vm, sample)


def history(vm: HistoryMachine, tables: Tables, first: Capture, last: Capture) -> dict:
    jobs, updates = interval(first, last)
    load_inputs(vm, first)
    check("cold REC dispatch", dispatch(vm, warm=False), None)
    check("cold selector", vm.get(ec.CONTROL + 8, 1), 0)
    vm.reset()
    steps, paired, job = predict(vm, tables, first, jobs, updates, "paired")
    sample = compare_prediction(vm, last, held=1)
    # Check the stationary-input assumption at the two endpoints. This
    # cannot exclude intervening changes. No values are fed back to the VM.
    fields = EC_FIELDS + GATE_FIELDS + FILTER_FIELDS + tuple(
        (ec.SNAPSHOT + off, size) for off, size in SETTINGS)
    changed_inputs = [addr for addr, size in fields if first.read(addr, size) != last.read(addr, size)]
    check("changed input spans", changed_inputs, [RETAINED + 4, RETAINED + 44])
    traces = {"paired": paired}
    retained_flags = {"paired": vm.get(ec.HISTORY + 11, 1)}
    copies = vm.get(COPY_JOBS, 2) - first.get(COPY_JOBS, 2)
    check("separate retention count", copies, 137)
    # Negative controls for the same stationary filter, without running
    # unrelated EC jobs. The 138-step case tests updating on every job.
    for i in range(updates + 1, jobs + 1):
        update_filter(vm, job)
        steps[i] = FilterState.read(vm)
    target = FilterState.read(last)
    matching = [k for k, state in steps.items() if state == target]
    check("unique matching update in the tested interval", matching, [updates])
    errors = {k: steps[k].differences(target) for k in (1, updates - 1, updates, updates + 1, jobs)}
    check("history controls", errors, {1: (14, 14, 46), 68: (14, 8, 24), 69: (0, 0, 0),
                                       70: (14, 6, 20), 138: (14, 14, 46)})
    for order, held in (("late", 1), ("front", 0)):
        vm.reset()
        states, traces[order], _ = predict(vm, tables, first, jobs, updates, order)
        if any(steps[k] != state for k, state in states.items()):
            raise ValueError("Filter states diverged under the job orders")
        check("shared end observations", compare_prediction(vm, last, held=held), sample)
        retained_flags[order] = vm.get(ec.HISTORY + 11, 1)
    check("distinct job orders", len(set(traces.values())), 3)
    vm.reset()
    start(vm, tables, first)
    job = dispatch(vm, warm=True)
    if job is None:
        raise ValueError("Missing tone job")
    jump = (first.get(TAG) + updates) & 255
    check("single jump", changed(vm, job, jump), True)
    update_filter(vm, job)
    check("repeated jump", changed(vm, job, jump), False)
    check("one update for one jump", FilterState.read(vm).digest(), steps[1].digest())
    return {"rec60b": sample, "jobs": jobs, "tag_changes": updates,
            "matching_update_counts_1_to_138": matching, "tone_bytes_checked": 1379,
            "cold_rec_selector": 0, "preview_then_rec_selector": vm.get(ec.CONTROL + 8, 1),
            "single_jump_updates": 1, "mismatches_by_update": errors,
            "job_trace_sha256": traces, "retention_jobs": copies,
            "retained_enable_by_order": retained_flags, "saved_retained_enable": last.get(ec.HISTORY + 11),
            "retained_sha256": sha256(steps[updates].words).hexdigest(),
            "anchors_sha256": sha256(steps[updates].anchors).hexdigest()}


def lookup_routes(tables: Tables) -> dict:
    """Keep distinct table addresses even for equal data. None is the direct copy."""
    routes = {None: None}
    for key, (address, _) in tables.curves.items():
        routes.setdefault(address, key)
    return routes


def provenance(vm: HistoryMachine, tables: Tables, targets: dict[str, str]) -> dict:
    """Distinguish source records from numerically invisible lookup paths."""
    routes = lookup_routes(tables)
    check("plain plus distinct pointers", len(routes), 15)
    matches = {name: [] for name in targets}
    trials = []
    for slot, record in tables.records.items():
        for address, key in routes.items():
            vm.seed(ec.WORK, b"\xA5" * 0x630 + bytes(ec.WORK_SIZE - 0x630))
            vm.put(ec.WORK + 0x639, slot // 2, 1)
            vm.put(ec.WORK + 0x636, slot % 2, 1)
            if key:
                adjust = key[0] == ec.ADJUST
                vm.put(ec.WORK + (0x631 if adjust else 0x635), 1, 1)
                vm.put(ec.WORK + (0x63B if adjust else 0x641), key[1], 1)
            regs = vm.run("packet candidates", ec.BUILDER, RETURN, {0: ec.WORK, 1: ec.WORK, 2: 2, 3: 0},
                          ((ec.WORK, ec.WORK + 0x630),))
            check("candidate return", regs[0], 0)
            ec.verify_reads(vm, tables, slot, 0, key)
            values = record.corrected(tables.curves[key][1] if key else None)
            packet = vm.words(ec.WORK, 105)
            check("candidate packet", packet, tuple(map(ec.quantize, values)) + record.metadata)
            check("candidate positions", vm.words(ec.WORK + 0x330, 96), record.positions)
            digest = ec.table_hash(packet)
            trials.append((slot, address, digest))
            for name, target in targets.items():
                if digest == target:
                    check("numerically neutral lookup", values, record.values)
                    matches[name].append((slot, address))
    for name, slot in (("preview60", 1), ("rec60a", 21)):
        check("unique slot with two neutral lookups", matches[name],
              [(slot, None), (slot, 0x63E79DB8), (slot, 0x63E78DB4)])
    if any(ec.table_hash(words) in targets.values() for words in tables.replacements.values()):
        raise ValueError("A built-in replacement also matched a saved packet")
    return {"cases": len(trials), "cases_sha256": ec.digest(trials),
            "matching_slot_and_lut": {name: [(slot, hex(addr) if addr else None) for slot, addr in rows]
                                      for name, rows in matches.items()}}


def replay(image_path: Path, directory: Path) -> dict:
    image, captures = ensure_ready(image_path, directory)
    tables = Tables(image)
    observed = {}
    for observe in (True, False):
        vm = HistoryMachine(image, observe)
        result = {}
        for source in captures[:2]:
            vm.reset()
            start(vm, tables, source)
            result[source.name] = observe_sample(vm, source)
            result[source.name]["hypothetical_capture"] = capture_controls(vm, tables, source)
            vm.reset()
            result[source.name]["opposite_marker_control"] = marker_control(vm, tables, source)
        vm.reset()
        result["fixed_rec_transition_control"] = transition_control(vm, tables, captures[0], captures[1])
        vm.reset()
        result["history"] = history(vm, tables, captures[1], captures[2])
        vm.reset()
        result["provenance"] = provenance(vm, tables, {k: result[k]["packet_sha256"] for k in SOURCES})
        result["windows"] = dict(vm.windows)
        if observe:
            observed = result
        else:
            check("without block and memory observers", result, observed)
    return {"image_sha256": sha256(image).hexdigest(), "qemu_sha256": PINS,
            "unicorn": uc.__version__, "no_observation_hooks_match": True, "observed": observed}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("run60", type=Path)
    parser.add_argument("--transition", action="store_true",
                        help="Test the E2000007 preview-only fit instead of the E2000005 replay")
    parser.add_argument("--tcg", type=Path, help="Also verify a pinned E2000007 tcg.jsonl")
    args = parser.parse_args(argv)
    if args.tcg and not args.transition:
        parser.error("--tcg requires --transition")
    try:
        if args.transition:
            result = transition_replay(args.image, args.run60, args.tcg)
        else:
            result = replay(args.image, args.run60)
    except (OSError, ValueError, uc.UcError) as error:
        print(f"Gamma history replay failed: {error}", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
