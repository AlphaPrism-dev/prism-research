"""Follow the ILCE-6400 2.00 updater's EC gamma records to the PQD argument boundary.

Python orchestrates the project's Unicorn ARM/Thumb harness and its observation hooks.
Run as python -m tools.research.avcam_gamma_replay [av-cam.bin] from the repository root.
"""

from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import astuple, replace
from hashlib import sha256
import json
from pathlib import Path
import struct
import sys

import unicorn as uc

from project_paths import PROJECT_ROOT
from tools.research._avcam_gamma_oracle import (
    ADJUST, ALTERNATE, DELTAS, DIRECTORY, EFFECT, LEVELS, PERMUTATION, PRIMARY, PROFILE,
    Case, Record, Tables, Words, endpoints, interpolate, inverse, quantize, tone_result,
)
from tools.research._avcam_gamma_vm import CALLBACK, FRAME, REQUEST, RETURN, SP, Machine, check
from tools.research.avcam_image import ORIL_BASE, parse_header


DEFAULT_IMAGE = (PROJECT_ROOT / "firmware/extracted_Update_ILCE6400V200/firmware.tar_unpacked"
                 / "0700_part_image/dev/nflasha3_unpacked/av-cam.bin")
MANIFEST = PROJECT_ROOT / "docs/avcam-map/denominators.json"
HISTORY, CONTROL, TONE = 0x643ED99C, 0x643F0F38, 0x643F1EF0
GOT, REPORT, CONFIG = 0x645A21E4, 0x6416E348, 0x64333EF8
SAVED, SNAPSHOT, DESCRIPTOR = 0x64407C40, 0x64350F04, 0x6434CA54
SECOND, SECOND_DESC = 0x64354FE4, 0x6434CC3C
OBJECT, BANKS, INDEX = 0x643E7204, 0x643E72D8, 0x6449D480
WORK, SHADOW, BUFFER = 0x643E910C, 0x643E5B34, 0x6440AF64
DEVELOP, DUAL = 0x643D7B0C, 0x643D7418
CONTEXT, CAPTURE = FRAME + 0x20, FRAME + 0x1BC0
PARAMS, OUTPUT, SIDE = CAPTURE + 4, CAPTURE + 0x20B4, REQUEST + 0x3000
BUILDER, RESAMPLE, PQD = 0x63BA8E88, 0x63DBBB88, 0x63BEA3F4
PACKET, WORK_SIZE = 0x1A4, 0x6F0
REPORTS = (REPORT, 0x64171112)


def ensure_ready(path: Path = DEFAULT_IMAGE) -> bytes:
    """Authenticate the one input against the tracked ILCE-6400 image manifest."""
    if not path.is_file():
        raise FileNotFoundError(
            f"Missing ILCE-6400 2.00 av-cam.bin at {path}. Run "
            "python -m tools.research.unpack_firmware firmware/Update_ILCE6400V200.exe "
            f"and use {DEFAULT_IMAGE.relative_to(PROJECT_ROOT)}")
    meta = json.loads(MANIFEST.read_text(encoding="utf-8"))["meta"]
    check("ILCE-6400 updater size", path.stat().st_size, int(meta["image_size"]))
    data = path.read_bytes()
    check("ILCE-6400 updater SHA-256", sha256(data).hexdigest(), meta["image_sha256"])
    header = parse_header(data)
    check("ORIL base", header.base, ORIL_BASE)
    check("manifest base", int(meta["oril_base"], 0), ORIL_BASE)
    check("ORIL version", header.version, int(meta["oril_version"]))
    for address, tag in ((0x63F7D917, b"[stl_mov_select]"), (0x63F7F3D7, b"[PP_GammaType]"),
                         (0x63F17706, b"EC::PQD_CamE"), (0x63F87BE2, b"PQD_Gamma.cpp"),
                         (0x63F79ADF, b"EC_CaptureDev.cpp"),
                         (0x63F6AE27, b"[CapMode:%d] [ExposureID:%d] [ContID:%d]")):
        offset = address - ORIL_BASE
        if tag not in data[offset:offset + 160].split(b"\0")[0]:
            raise ValueError(f"Expected diagnostic at {address:#x}")
    return data


def packed(words: Words) -> bytes:
    return struct.pack(f"<{len(words)}I", *words)


def table_hash(words: Words) -> str:
    return sha256(packed(words)).hexdigest()


def digest(rows: list) -> str:
    return sha256(json.dumps(rows, separators=(",", ":"), sort_keys=True).encode()).hexdigest()


def builder_writes(record: Record, values: Words, mode: int, raw: bool, repeat: bool):
    """Expand the oracle's output to the ordered stores expected in the work record."""
    stores = []
    offset = 0x4B0 if mode else 0x330
    pos = iter(record.positions)
    for i, exponent in enumerate(record.exponents):
        if not mode:
            stores.extend(((0x1A4 + i, 1, exponent), (0x180 + 4 * i, 4, record.metadata[i])))
        for _ in range(1 << exponent):
            stores.append((offset, 4, next(pos)))
            offset += 4
    for i, value in enumerate(values):
        dest = (0x1B0 if mode else 0) + 4 * i
        if mode or raw:
            stores.append((dest, 4, value))
        else:
            stores.append((dest, 4, value // 64))
            if quantize(value) != value // 64:
                stores.append((dest, 4, quantize(value)))
    if repeat and not mode:
        stores.extend((0x180 + i * 4, 4, v) for i, v in enumerate(record.metadata))
    return stores


def verify_reads(vm: Machine, tables: Tables, slot: int, mode: int, correction,
                 *, raw=False, owner=False):
    """Check all reads from both curve families, including both neighbors at exact knots."""
    if not vm.observe:
        return
    row = tables.records[slot]
    directory = [(a, n) for a, n in vm.reads if DIRECTORY <= a < DIRECTORY + 72 * 4]
    check("row pointer reads", directory, [(DIRECTORY + slot * 4, 4)] * (10 + owner + 96 * raw))
    reads = [(a - row.address, n) for a, n in vm.reads if 0x63E3C9D8 <= a < 0x63E40728]
    expected = [(PACKET, 2)] if owner else []
    tail = [(384 + 4 * i, 4) for i in PERMUTATION]
    for i in range(9):
        expected.append((384 + i * 4, 1))
        if not mode:
            expected.append(tail[i])
    expected.extend((4 * i, 2 if correction else 4) for i in range(96))
    if not mode and (correction or raw):
        expected.extend(tail)
    check("record reads", reads, expected)
    knots = [(a, n) for a, n in vm.reads if 0x63E75CE4 <= a < 0x63E7CDC4]
    expected = []
    if correction:
        addr, _ = tables.curves[correction]
        expected = [(addr + 2 * (value // 64 + j), 2) for value in row.values for j in (0, 1)]
    check("correction reads", knots, expected)
    check("resampler entries", vm.blocks[RESAMPLE], int(bool(correction)))


def trials():
    """Flag bits here correspond to the three separate bytes at +631, +633 and +635."""
    yield "plain", 0, 3, 0, 0, None
    for i in range(7):
        yield "adjust", 1, i, 0, 0, (ADJUST, i)
    for i in range(14):
        yield "effect", 4, 3, i, 0, (EFFECT, i)
    yield "both", 5, 2, 4, 0, (ADJUST, 2)
    yield "bypass", 5, 2, 4, 1, None
    yield "secondary-only", 2, 2, 0, 0, None
    yield "secondary-effect", 6, 2, 4, 0, (EFFECT, 4)


def sweep(vm: Machine, tables: Tables) -> dict:
    """Direct builder entries isolate the forward computation from caller policy."""
    totals, results = Counter(), []
    largest_pair = 0
    first_pair = {}
    for slot in range(72):
        record = tables.records.get(slot)
        for mode in (0, 1):
            for name, flags, adjust, effect, bypass, correction in trials():
                if not record and name != "plain":
                    continue
                initial = bytearray(b"\xA5" * WORK_SIZE)
                initial[0x631:0x636:2] = bytes((flags & 1, flags >> 1 & 1, flags >> 2 & 1))
                initial[0x639], initial[0x636] = divmod(slot, 2)
                initial[0x63B], initial[0x641] = adjust, effect
                struct.pack_into("<H", initial, 0x646, mode)
                vm.seed(WORK, bytes(initial))
                out = WORK + mode * 0x1B0
                args = {0: WORK, 1: out, 2: 2 + mode, 3: bypass}
                regs = vm.run("builder", BUILDER, RETURN, args, ((WORK, WORK + 0x630),))
                raw = name == "secondary-only"
                check("builder return", regs[0], int(raw or not record))
                totals["returns"] += 1
                if not record:
                    check("null slot work", vm.read(WORK, WORK_SIZE), bytes(initial))
                    if vm.observe:
                        check("null slot stores", vm.writes, [])
                        check("null slot lookup", [(a, n) for a, n in vm.reads
                                                   if DIRECTORY <= a < DIRECTORY + 288],
                              [(DIRECTORY + 4 * slot, 4)])
                    totals["null_slots"] += 1
                    continue
                curve = tables.curves[correction][1] if correction else None
                values = record.corrected(curve)
                codes = values if mode or raw else tuple(map(quantize, values))
                expected = initial.copy()
                expected[out - WORK:out - WORK + 384] = packed(codes)
                pos = 0x4B0 if mode else 0x330
                expected[pos:pos + 384] = packed(record.positions)
                if not mode:
                    expected[384:PACKET] = packed(record.metadata)
                    expected[PACKET:PACKET + 9] = bytes(record.exponents)
                check("complete builder work", vm.read(WORK, WORK_SIZE), bytes(expected))
                if not mode and name == "plain":
                    metadata = vm.words(WORK + 384, 9)
                    positions = vm.words(WORK + 0x330, 96)
                    natural = tuple(metadata[i] for i in PERMUTATION)
                    check("decoded packet spacing", endpoints(natural), positions)
                    # Competing order 0,1,3,2,5,4,7,6,8 leaves the first pair in place.
                    other = endpoints(metadata[:2] + natural[2:])
                    changes = sum(x != y for x, y in zip(other, positions))
                    if changes:
                        first_pair[str(slot)] = changes
                if vm.observe:
                    verify_reads(vm, tables, slot, mode, correction, raw=raw)
                    stores = builder_writes(record, values, mode, raw, bool(correction) or raw)
                    check("builder store sequence", vm.stores(WORK, 0x630), stores)
                    curve_ptrs = [(a, n) for a, n in vm.reads if EFFECT <= a < DIRECTORY]
                    expected_ptrs = []
                    if flags & 3:
                        expected_ptrs.append((ADJUST + 4 * adjust, 4))
                    if flags & 4:
                        expected_ptrs.append((EFFECT + 4 * effect, 4))
                    if correction:
                        expected_ptrs.append((correction[0] + 4 * correction[1], 4))
                    check("correction directory", curve_ptrs, expected_ptrs)
                totals["position_words"] += 96
                totals["value_words"] += 96
                if curve:
                    totals["correction_pairs"] += 96
                    largest_pair = max(largest_pair, record.values[-1] // 64 + 1)
                    alternate = tuple(interpolate(x, curve) for x in record.positions)
                    if not mode:
                        alternate = tuple(map(quantize, alternate))
                    totals["grid_as_input_mismatches"] += sum(a != b for a, b in zip(codes, alternate))
                    if not mode:
                        for x, code in zip(record.values, codes):
                            i, fraction = divmod(x, 64)
                            numerator = (64 - fraction) * curve[i] + fraction * curve[i + 1]
                            single = min(1023, (numerator + 2048) // 4096)
                            totals["single_round_mismatches"] += int(code != single)
                results.append((slot, mode, name, adjust, effect, table_hash(vm.words(out, 96))))
    if not totals["single_round_mismatches"] or not totals["grid_as_input_mismatches"]:
        raise ValueError("The negative arithmetic controls failed to discriminate")
    check("first pair discriminator", first_pair, {str(i): 23 for i in (65, 67, 69, 71)})
    return dict(totals, largest_neighbor=largest_pair, wrong_first_pair_by_slot=first_pair,
                cases_sha256=digest(results))


def verify_transfer(vm: Machine, address: int, expected: Words, label: str):
    check(label, vm.words(address, len(expected)), expected)
    if vm.observe:
        check(label + " ordered stores", vm.stores(address, len(expected) * 4),
              [(4 * i, 4, word) for i, word in enumerate(expected)])


def verify_result(vm: Machine, tables: Tables, case: Case, work: int, row: int, query: int,
                  *, replacement=0, column=1):
    """Distinguish the generated packet, inverse result and any later replacement."""
    slot = 2 * row + column
    record = tables.records[slot]
    initial = tables.packet(row, case, column)
    result = tables.replacements.get(replacement, initial)
    report = inverse(initial[:96], record.exponents, query)
    check("selected row", vm.get(work + 0x639, 1), row)
    check("record column", vm.get(work + 0x636, 1), column)
    check("natural exponents", vm.read(work + PACKET, 9), bytes(record.exponents))
    check("forward positions", vm.words(work + 0x330, 96), record.positions)
    check("inverse input", vm.get(work + 0x6C6, 2), query)
    check("inverse result", vm.get(work + 0x6C8, 2), report[-1])
    check("inverse report", vm.read(0x64171106, 12), struct.pack("<6H", *report))
    check("final work packet", vm.words(work, 105), result)
    if vm.observe:
        verify_reads(vm, tables, slot, 0, case.correction, owner=work == WORK)
        curve = tables.curves[case.correction][1] if case.correction else None
        values = record.corrected(curve)
        stores = builder_writes(record, values, 0, False, bool(curve))
        if replacement in tables.replacements:
            stores.extend((i * 4, 4, value) for i, value in enumerate(result))
        check("work stores including replacements", vm.stores(work, 0x630), stores)
        check("inverse stores", vm.stores(0x64171106, 12),
              [(2 * i, 2, val) for i, val in enumerate(report)])
        check("builder entries", vm.blocks[BUILDER], 1)
        check("inverse entries", vm.blocks[0x63BA8D24], 1)
    return vm.words(work, 105), vm.get(work + 0x6C8, 2)


def fixture(vm: Machine, case: Case, export: int, inhibit: int):
    """Only request, state, and neighboring records. No generated table is seeded."""
    vm.reset()
    vm.put(INDEX, case.bank, 1)
    vm.put(BANKS + 0xB80 * case.bank + 0x726, case.marker, 1)
    vm.put(SNAPSHOT + 0x3F00, REQUEST + 0x1000)
    vm.put(SNAPSHOT + 0x289C + 11, 1, 1)
    vm.put(REQUEST + 0x11E4, case.query, 2)
    vm.put(0x643E089C + 0x164, 6000, 2)
    vm.put(SAVED + 0x78, export)
    vm.put(CONTEXT + 0x1D8 + 0x5FF, inhibit, 1)
    vm.put(CONTEXT + 0x6614, FRAME + 0x5000)
    vm.put(SAVED + 0x634, case.alternate)
    vm.put(SAVED + 0x638, case.adjust & 255, 1)
    vm.put(SAVED + 0xF4, case.effect, 1)
    vm.put(0x643E4B7C + 0x850, case.override)
    vm.put(CONFIG + 0x3F4, 255, 2)
    vm.put(CONFIG + 0x3E6, 600, 2)
    vm.put(CONTROL, 0x302, 2)
    vm.put(HISTORY, 0x302, 2)
    vm.seed(REQUEST + 0x2000, b"\xD3" * WORK_SIZE)
    vm.put(CONTEXT + 0x1D8, 0x55)
    vm.put(CONTEXT + 0x1DC, 0x88)
    vm.put(CONTEXT + 0x1E0, case.cap_mode)
    vm.put(CONTEXT + 0x9A4, case.secondary)
    vm.put(CONTEXT + 0x6338 + 0x34, case.replacement, 1)
    vm.put(FRAME + 0x6678, SIDE - 0x12FC)
    vm.put(0x6449ABF5, 1, 1)  # quiet branch in the optional capture reporter
    vm.put(0x643B6360 + 0x79, 1, 1)  # expose the PreReview format arguments
    # The original getter only tests this opaque value for null.
    # It points outside mapped memory. No device or peripheral is modeled.
    vm.put(SNAPSHOT + 0x1070 + 0x310, 0x33333330)
    vm.seed(OUTPUT - 4, b"\xB7" * (PACKET + 8))
    vm.seed(SIDE - 4, b"\xC3" * (PACKET + 15))


def scene(vm: Machine, primary: int, selection: int):
    address = REQUEST + 0x100
    vm.put(address + 8, primary, 1)
    vm.put(address + 9, selection, 1)
    command, handler = vm.words(0x64577518, 2)
    check("scene command", (command, handler), (0x401D, 0x63BDEC25))
    regs = vm.run("scene setter", handler - 1, RETURN, {0: address},
                  ((SAVED + 0x13C, SAVED + 0x149),))
    check("scene return", regs[0], 1)
    check("saved scene pair", vm.words(SAVED + 0x13C, 2), (primary, selection))


def request(vm: Machine, profile: int):
    vm.put(REQUEST + 8, 10, 1)
    vm.put(REQUEST + 0x1A, profile, 1)
    vm.put(REQUEST + 0x35, int(profile != 0), 1)
    command, handler = vm.words(0x64577968, 2)
    check("profile command", (command, handler), (0x4066, 0x63BDD581))
    regs = vm.run("PP setter", handler - 1, RETURN, {0: REQUEST}, ((SAVED + 0x198, SAVED + 0x1E4),))
    check("setter return", regs[0], 1)
    check("saved gamma byte", vm.get(SAVED + 0x1BD, 1), profile)


def refresh(vm: Machine, bank: int):
    vm.run("select current bank", 0x63921B90, 0x63921BA4, {7: SNAPSHOT},
           ((SNAPSHOT + 0x3EF8, SNAPSHOT + 0x3EFC), (DESCRIPTOR, DESCRIPTOR + 0xBC)))
    base = BANKS + 0xB80 * bank
    check("current record", vm.get(DESCRIPTOR + 0x38), base)
    check("current EC subrecord", vm.get(DESCRIPTOR + 0x80), base + 0x748)


def start(vm: Machine, tables: Tables, case: Case, export=0, inhibit=0):
    fixture(vm, case, export, inhibit)
    check("initial tone callback", vm.get(CALLBACK), 0x64565150)
    vm.run("tone route", 0x63B8CF08, 0x63B8CF0E, {5: CONTROL},
           ((CONTROL + 8, CONTROL + 10), (CALLBACK, CALLBACK + 4)))
    check("selected tone callback", vm.get(CALLBACK), 0x64565138)
    check("selected tone handler", vm.get(vm.get(CALLBACK) + 12), 0x63BB3B81)
    vm.run("initialize", 0x63DBBBDE, RETURN, {0: WORK},
           ((WORK, WORK + WORK_SIZE), (BUFFER, BUFFER + PACKET), REPORTS))
    verify_transfer(vm, BUFFER, tables.packet(0, Case()), "initial table")
    scene(vm, case.primary, case.marker)
    request(vm, case.profile)
    snapshot(vm)
    vm.run("descriptor", 0x63D3D11E, RETURN, {0: SNAPSHOT, 1: DESCRIPTOR},
           ((DESCRIPTOR, DESCRIPTOR + 0xBC),))
    refresh(vm, case.bank)
    copy_descriptor(vm)


def snapshot(vm: Machine):
    vm.run("saved snapshot", 0x639220B4, 0x639220C8, {}, ((SNAPSHOT, SNAPSHOT + 0x948),))
    check("settings copy", vm.read(SNAPSHOT, 0x948), vm.read(SAVED, 0x948))


def copy_descriptor(vm: Machine):
    saved = vm.run("second snapshot", 0x639295B8, 0x639295E6, {},
                   ((SECOND, SECOND + 0x40D4), (SECOND_DESC, SECOND_DESC + 0xBC)))
    check("second settings", vm.read(SECOND, 0x948), vm.read(SNAPSHOT, 0x948))
    check("second descriptor", saved[7], SECOND_DESC)
    check("second settings pointer", vm.get(SECOND_DESC), SECOND)
    check("second bank pointer", vm.get(SECOND_DESC + 0x38), vm.get(DESCRIPTOR + 0x38))
    # The next window starts after an event call. Only r7 carries the descriptor.
    vm.run("descriptor copy", 0x639295EE, 0x63B8C8A2, {7: saved[7]},
           ((OBJECT, OBJECT + 0xD4),), depth=0x30)
    check("EC descriptor bytes", vm.read(OBJECT, 0xBC), vm.read(SECOND_DESC, 0xBC))


def middle_curve(vm: Machine, tables: Tables, args: dict[int, int], stack: dict[int, int]):
    """Recover the original callback inputs and execute its complete tone child."""
    regs = vm.run("tone dispatch", 0x63B8CF38, 0x63BB3BF8,
                  args, stack=stack, depth=0xB8)
    saved = {i: vm.get(SP - 0xB8 + i) for i in (0x28, 0x30, 0x34)}
    check("tone child bases", (regs[4], saved[0x30]), (CONTROL, TONE))
    prior = vm.get(CONTROL + 0xB9C, 1)
    gate = vm.get(CONTROL + 0xB8A, 1)
    # The preceding unrelated callback jobs are excluded. Retain the derived
    # callee-saved arguments and the three original stack slots for this call.
    vm.run("tone child", 0x63BB3E48, 0x63BB3E6E, {i: regs[i] for i in range(4, 12)},
           (REPORTS, (TONE, TONE + 0x5D4), (0x6449E7E8, 0x6449E85D)), stack=saved)
    middle = tables.middle(prior, gate)
    check("prior EC row transferred", vm.get(TONE + 0x515, 1), prior)
    check("tone arrays", vm.read(TONE + 0x40E, 112), struct.pack("<56H", *middle[0], *middle[1]))
    if vm.observe:
        special = bool(gate) and 32 <= prior <= 35
        check("tone source read", vm.reads.count((CONTROL + 0xB9C, 1)), 1)
        check("tone builder", (vm.blocks[0x63BC2758], vm.blocks[0x63DBF090]),
              (int(special), int(not special)))
        addresses = [(a, n) for a, n in vm.reads if DELTAS <= a < LEVELS + 56]
        expected = []
        if special:
            expected.extend((LEVELS + 2 * i, 2) for i in range(28))
            for i in range(28):
                if prior != 35:
                    expected.append((DELTAS + 56 * (prior - 32) + 2 * i, 2))
                expected.append((LEVELS + 2 * i, 2))
        check("tone data reads", addresses, expected)
    return middle


def prepare_bank(vm: Machine, tables: Tables, selected: Words, target: int, expected_marker):
    """Run the job's argument windows, middle-table copies and optional marker update."""
    vm.run("scene job inputs", 0x63B8C6B4, 0x63B8CE6C, {0: selected[0], 1: selected[1]}, depth=0x88)
    saved = {i: vm.get(SP - 0x88 + i) for i in (0x3C, 0x5C)}
    child = vm.run("reload control", 0x63B8CE7A, 0x63B91506, {4: GOT},
                   ((CONTROL, CONTROL + 0xFB8),), stack=saved, depth=0xD0)
    check("scene control and object", child[4:6], (CONTROL, OBJECT))
    check("reloaded control", vm.read(CONTROL, 0xFB8), vm.read(HISTORY, 0xFB8))
    # The child pushed r4-r11 and LR before reserving 0xac bytes of stack.
    # Recover its caller's live inputs without running the unrelated continuation.
    args = {i: vm.get(SP - 36 + 4 * (i - 4)) for i in range(4, 12)}
    check("control and tone inputs", (args[5], args[10]), (CONTROL, TONE))
    stack = {i: vm.get(SP + i) for i in range(0x38, 0x60, 4)}
    if expected_marker is not None:
        vm.run("scene normalization", 0x63B92D88, 0x63B92DF2,
               {3: vm.get(OBJECT), 4: child[4], 5: child[5], 6: GOT},
               ((CONTROL + 0x2D0, CONTROL + 0x2DC), (CONTROL + 0x380, CONTROL + 0x388),
                (CONTROL + 0xBBC, CONTROL + 0xBC0)))
        check("normalized scene selection", vm.get(CONTROL + 0x2D8), expected_marker)
    middle = middle_curve(vm, tables, args, stack)
    carrier = vm.run("bank field arguments", 0x63B8CF8C, 0x63BA1B20,
                     args, stack=stack, depth=0x398)
    source = vm.get(SP - 0x398 + 0x3A0)
    check("bank field pointers", (carrier[4], carrier[5], source), (CONTROL, target, TONE))
    if expected_marker is not None:
        vm.run("marker store", 0x63BA1FE2, 0x63BA1FEA, {4: carrier[4], 5: carrier[5]},
               ((target + 0x726, target + 0x727),))
        check("next marker", vm.get(target + 0x726, 1), expected_marker)
        if vm.observe:
            check("marker store width", vm.writes, [(target + 0x726, 1, expected_marker)])
    vm.run("tone bank copy", 0x63BA376C, 0x63BA37F2, {0: 0, 1: 0, 2: 0, 3: 0, 5: carrier[5]},
           ((target + 0xF0, target + 0xF2), (target + 0x748, target + 0x93E),
            (target + 0xB72, target + 0xB80)), stack={0x3A0: source})
    check("bank tone arrays", vm.read(target + 0x836, 112), vm.read(TONE + 0x40E, 112))
    return middle


def produce(vm: Machine, tables: Tables, case: Case, *, next_selection=None):
    """One uninterrupted EC window, ending before the first event service."""
    current, first = tables.pair(case)
    query = 600 if case.lane else 255
    opposite = BANKS + 0xB80 * (case.bank ^ 1)
    ext = opposite + 0x748
    selected = vm.run("choose opposite bank", 0x63B8C7E4, 0x63B8C6B4, {},
                      ((0x6443E48A, 0x6443E48C),), depth=32)
    check("bank arguments", selected[:2], (OBJECT, opposite))
    check("preserved bank inputs", selected[4:6], (opposite, OBJECT))
    middle = prepare_bank(vm, tables, selected, opposite, next_selection)
    # Enter the gamma call site separately with its two saved arguments.
    # No return from the preceding job is synthesized.
    regs = vm.run("EC producer", 0x63B8C6C8, 0x63DBBB3A, {4: selected[4], 5: selected[5]},
                  ((WORK, WORK + WORK_SIZE), (ext + 0x278, ext + 0x424), REPORTS,
                   (0x643F1AD4, 0x643F1AE1)), depth=56)
    check("EC row pair", vm.read(WORK + 0x637, 3), bytes((current, first, current)))
    check("marker lane", vm.get(WORK + 0x6C4, 1), case.lane)
    if vm.observe:
        check("old marker read", [(a, n) for a, n in vm.reads
                                  if a in (BANKS + 0x726, BANKS + 0xB80 + 0x726)],
              [(BANKS + case.bank * 0xB80 + 0x726, 1)])
        base = ALTERNATE if case.alternate else PRIMARY
        index = 2 * (case.alternate or case.primary)
        expected = [(base + index + j, 1) for j in (case.lane, case.lane, 0)]
        if case.profile:
            expected.extend((PROFILE + 2 * case.profile + j, 1) for j in (case.lane, case.lane, 0))
        check("selector table addresses",
              [(a, n) for a, n in vm.reads if PROFILE <= a < PRIMARY + 26], expected)
    packet, inverse_code = verify_result(vm, tables, case, WORK, current, query)
    verify_transfer(vm, ext + 0x278, packet, "inactive bank packet")
    record = tables.records[2 * current + 1]
    check("tone work arrays", vm.read(WORK + 0x64E, 112), vm.read(opposite + 0x836, 112))
    check("saved EC row", vm.get(CONTROL + 0xB9C, 1), current)
    expected = tone_result(packet[:96], record.positions, case.query, tables.log, tables.exp, middle)
    measured = tuple(vm.get(REPORT + 0x2080 + off, 2) for off in (0x40, 0x42, 0x46, 0x50))
    check("tone intermediates", measured, expected[:4])
    check("tone output", vm.get(WORK + 0x6C0, 2), expected[-1])
    check("EC metadata", (vm.get(ext + 0x41C, 2), vm.get(ext + 0x41E, 1)), (expected[-1], current))
    check("bank still pending", vm.get(INDEX, 1), case.bank)
    return regs, packet, inverse_code, expected[-1]


def capture_snapshot(vm: Machine, regs: Words, *, enabled=True):
    """A separate caller window starts after the event call, with the three live inputs."""
    prior = vm.read(SHADOW, WORK_SIZE)
    vm.run("capture snapshot gate", 0x63DBBB3E, 0x63DBBB52, {i: regs[i] for i in (4, 6, 8)},
           ((SHADOW, SHADOW + WORK_SIZE),) if enabled else ())
    check("capture snapshot bytes", vm.read(SHADOW, WORK_SIZE),
          vm.read(WORK, WORK_SIZE) if enabled else prior)
    if vm.observe:
        check("snapshot copy entries", vm.blocks[0x63B854B8], int(enabled))


def flip(vm: Machine, bank: int):
    # Exercise the original index writer separately. No RTOS completion is supplied.
    vm.run("index writer", 0x63B8C806, 0x63B8C816, {4: OBJECT, 5: INDEX}, ((INDEX, INDEX + 1),))
    check("flipped bank", vm.get(INDEX, 1), bank ^ 1)
    refresh(vm, bank ^ 1)


def publish(vm: Machine, packet: Words):
    vm.run("EC buffer copy", 0x63B9F80E, 0x63B9F864, {9: DESCRIPTOR, 5: SNAPSHOT + 0x266C},
           ((SNAPSHOT + 0x2860, SNAPSHOT + 0x286A), (BUFFER, BUFFER + PACKET)))
    verify_transfer(vm, BUFFER, packet, "EC static buffer")
    args = vm.run("CamE to PQD", 0x639219B4, PQD, {0: REQUEST}, depth=40)
    check("CamE PQD pointers", args[:3], (BUFFER, BUFFER + 384, SNAPSHOT + 0x1070))


def pack_capture(vm: Machine, tables: Tables, case: Case, column=1):
    """Run the actual capture call site and the parameter writer through its selectors."""
    args = vm.run("capture getters", 0x63B82FAC, 0x63B8301A,
                  {0: CAPTURE, 1: CONTEXT}, depth=0x138)
    check("selected capture records", (args[8], args[11]), (0x643E4B7C, 0x643E089C))
    context = REQUEST + 0x4000
    stack = {offset: context for offset in (0x60, 0x64, 0x70, 0x8C, 0x13C)}
    for offset in (0x54, 0x58, 0x78, 0x84):
        stack[offset] = vm.get(SP - 0x138 + offset)
    vm.run("capture parameters", 0x63B84152, 0x63B88320,
           {4: context, 6: args[6], 8: args[8], 11: args[11]},
           ((PARAMS, PARAMS + 0x284), (0x6443FBB4, 0x6443FBC4),
            (0x6416F68C, 0x6416F68D)), stack=stack, depth=0x108)
    current, first = tables.pair(case)
    if case.override:
        current = tables.primary[2 * (7 + case.override)]
    check("capture column, current and first", vm.read(PARAMS + 0xFD, 3), bytes((column, current, first)))
    check("snapshot inverse pair", vm.read(PARAMS + 0x106, 4), vm.read(SHADOW + 0x6C6, 4))
    return current, first


def develop_args(vm: Machine, *, pre_review: bool) -> Words:
    bases = vm.run("develop bases", 0x63D36EAC, 0x63D36EB8, {4: FRAME})
    check("parameter bases", bases[:2], (CAPTURE, CONTEXT))
    entry = 0x638E12C4 if pre_review else 0x63D36F3C
    frame = bases[0] if pre_review else FRAME
    outputs = (REPORTS, (CAPTURE + 0x20A0, CAPTURE + 0x20A8),
               (CAPTURE + 0x225A, CAPTURE + 0x226C))
    if not pre_review:
        outputs += ((SIDE + PACKET, SIDE + PACKET + 7),)
    saved = vm.run("pre-review capture call" if pre_review else "develop capture call",
                   entry, 0x63B7CF7A, {4: frame, 5: bases[5], 6: bases[6]}, outputs, depth=0x128)
    check("capture inputs", (saved[7], saved[9], saved[10]),
          (CAPTURE, CONTEXT, 0 if pre_review else SIDE))
    return saved


def develop(vm: Machine, tables: Tables, case: Case, pair: tuple[int, int], column=1) -> tuple:
    prior = vm.read(BUFFER, PACKET)
    query = 600 if case.lane else 255
    row = pair[case.capture_index]
    saved = develop_args(vm, pre_review=False)
    vm.run("develop packet", 0x63B7CFCC, 0x63B7D030, {i: saved[i] for i in (7, 9, 10)},
           ((DEVELOP, DEVELOP + WORK_SIZE), REPORTS, (OUTPUT, OUTPUT + PACKET), (SIDE, SIDE + PACKET)))
    final, code = verify_result(vm, tables, case, DEVELOP, row, query,
                                replacement=case.replacement, column=column)
    verify_transfer(vm, SIDE, tables.packet(row, case, column), "pre-replacement copy")
    verify_transfer(vm, OUTPUT, final, "develop packet")
    if vm.observe:
        check("develop selector read", [(a - PARAMS, n) for a, n in vm.reads
                                        if PARAMS + 0xFE <= a < PARAMS + 0x100],
              [(0xFE + case.capture_index, 1)])
    check("side guards", vm.read(SIDE - 4, 4) + vm.read(SIDE + PACKET + 7, 4), b"\xC3" * 8)
    side = vm.read(SIDE, PACKET)
    saved = develop_args(vm, pre_review=True)
    # Exercise the inner window with an independent, poisoned work allocation.
    scratch = REQUEST + 0x2000
    vm.run("pre-review packet", 0x63B7CFD0, 0x63B7D030,
           {4: scratch, 7: saved[7], 9: saved[9], 10: saved[10]},
           ((scratch, scratch + WORK_SIZE), REPORTS, (OUTPUT, OUTPUT + PACKET)))
    verify_result(vm, tables, case, scratch, row, query, replacement=case.replacement, column=column)
    verify_transfer(vm, OUTPUT, final, "pre-review packet")
    check("null side pointer", vm.read(SIDE, PACKET), side)
    for name, entry, frame in (("develop", 0x63D36FEA, FRAME), ("pre-review", 0x638E12D0, CAPTURE)):
        regs = vm.run(name + " PQD prefix", entry, 0x63DC6DA6, {4: frame, 5: CONTEXT},
                      ((CAPTURE + 0x2265, CAPTURE + 0x2268),), depth=24)
        check("PQD bases", regs[4:7], (CONTEXT, CONTEXT + 0x3D80, CONTEXT + 0x9B0))
        # The intervening BL configures a different stage. Assume only preservation
        # of r4-r6 and the stack. The tail overwrites all three argument registers.
        args = vm.run(name + " PQD tail", 0x63DC6DAA, PQD, {}, retain_frame=True)
        check("develop PQD pointers", args[:3], (OUTPUT, OUTPUT + 384, CONTEXT + 0x9B0))
        check("pointed-to packet", vm.words(args[0], 105), final)
    diag = vm.run("pre-review names", 0x638E12DE, 0x63ACDB52,
                  {5: CONTEXT, 6: REQUEST, 8: FRAME + 0x4030, 9: 1}, depth=0x478)
    check("CapMode, ExposureID, ContID", diag[:4], (0x63F6AE27, case.cap_mode, 0x55, 0x88))
    vm.run("DualRec packet", 0x638E14F4, 0x63B7AB64, {4: FRAME, 3: 0},
           ((DUAL, DUAL + WORK_SIZE), REPORTS, (OUTPUT, OUTPUT + PACKET),
            (CAPTURE + 0x2265, CAPTURE + 0x2266)), depth=40,
           stack={off: 0 for off in range(0x28, 0x3C, 4)})
    dual, dual_code = verify_result(vm, tables, case, DUAL, pair[1], 255,
                                    replacement=case.replacement, column=column)
    verify_transfer(vm, OUTPUT, dual, "DualRec packet")
    if vm.observe:
        check("DualRec selector read", [(a - PARAMS, n) for a, n in vm.reads
                                       if PARAMS + 0xFE <= a < PARAMS + 0x100], [(0xFF, 1)])
    check("capture guards", vm.read(OUTPUT - 4, 4) + vm.read(OUTPUT + PACKET, 2), b"\xB7" * 6)
    check("CamE packet across capture", vm.read(BUFFER, PACKET), prior)
    return final, code, dual, dual_code


def pipeline_cases() -> list[Case]:
    base = Case()
    cases = [Case(profile=pp, marker=marker, cap_mode=mode, bank=bank)
             for pp in range(17) for marker in (0, 1, 4, 255)
             for mode in (0, 17) for bank in (0, 1)]
    for i in range(13):
        for marker in (0, 1):
            for mode in (0, 17):
                cases.extend((Case(primary=i, marker=marker, cap_mode=mode),
                              Case(alternate=i, marker=marker, cap_mode=mode)))
    for mode in (0, 16, 17, 18, 0x111):
        cases.extend(Case(cap_mode=mode, secondary=s) for s in (0, 1, 2, 3, 0x102))
    for mode in (0, 17):
        for pp in (0, 12):
            case = replace(base, profile=pp, cap_mode=mode)
            cases.extend(replace(case, adjust=a) for a in range(-3, 4))
            cases.extend(replace(case, effect=e) for e in range(1, 14))
            cases.extend(replace(case, override=i) for i in (1, 2))
            cases.extend(replace(case, replacement=i) for i in (1, 2, 3))
    cases.extend(Case(profile=12, query=q) for q in (0, 1, 83, 84, 85, 799, 800, 802, 803))
    return list(dict.fromkeys(cases))


def paired_controls(results) -> dict:
    """Hold every other input fixed, including the bank and both auxiliary records."""
    changed = Counter()
    for case, values in results.items():
        ec, dev, dual, *_ = values
        other = replace(case, cap_mode=17)
        if case.cap_mode == 0 and other in results:
            other_ec, other_dev, other_dual, *_ = results[other]
            check("CapMode-invariant EC and DualRec", (ec, dual), (other_ec, other_dual))
            check("CapMode 17 reads the first lane", other_dev, dual)
            changed["pairs"] += 1
            changed["different_codes"] += int(dev[:96] != other_dev[:96])
            changed["different_metadata"] += int(dev[96:] != other_dev[96:])
        if case.marker in (4, 255):
            check("marker equivalence", values, results[replace(case, marker=case.lane)])
        if case.bank:
            check("bank equivalence", values, results[replace(case, bank=0)])
    base = results[Case()]
    switched = results[Case(cap_mode=17)]
    check("second selecting field", results[Case(secondary=2)], switched)
    for control in (Case(cap_mode=16), Case(cap_mode=18), Case(cap_mode=0x111),
                    Case(secondary=1), Case(secondary=3), Case(secondary=0x102)):
        check("full-word control", results[control], base)
    if base[1][:96] == switched[1][:96] or base[1][96:] == switched[1][96:]:
        raise ValueError("Missing simultaneous code and metadata change")
    a, b = results[Case(primary=8)][1], results[Case(primary=8, cap_mode=17)][1]
    check("equal-spacing control", a[96:], b[96:])
    if a[:96] == b[:96]:
        raise ValueError("Equal spacing should still distinguish these curves")
    for pp in (10, 12):
        check("equal PP lanes", results[Case(profile=pp)][1], results[Case(profile=pp, cap_mode=17)][1])
    check("identity correction", results[Case(effect=6)], base)
    for i in (1, 2):
        check("replacement leaves the first inverse unchanged", results[Case(replacement=i)][3:], base[3:])
        if results[Case(replacement=i)][1] == base[1]:
            raise ValueError("Expected the late replacement")
    check("pass-through replacement", results[Case(replacement=3)], base)
    return dict(changed)


def pipeline(vm: Machine, tables: Tables) -> dict:
    results, rows, witnesses = {}, [], {}
    examples = {Case(): "ordinary", Case(cap_mode=17): "cap_17", Case(primary=8, cap_mode=17): "same_spacing",
                Case(profile=10): "gamma_10", Case(profile=12): "gamma_12",
                Case(profile=12, replacement=1): "late_replacement"}
    for case in pipeline_cases():
        start(vm, tables, case)
        regs, packet, ec_code, tone = produce(vm, tables, case)
        capture_snapshot(vm, regs)
        flip(vm, case.bank)
        publish(vm, packet)
        pair = pack_capture(vm, tables, case)
        final, dev_code, dual, dual_code = develop(vm, tables, case, pair)
        results[case] = packet, final, dual, ec_code, dev_code, dual_code, tone
        hashes = tuple(map(table_hash, (packet, final, dual)))
        rows.append((astuple(case), hashes, ec_code, dev_code, dual_code, tone))
        if case in examples:
            ec_axis = vm.words(WORK + 0x330, 96)
            dev_axis = vm.words(DEVELOP + 0x330, 96)
            witnesses[examples[case]] = {
                "ec_row": vm.get(WORK + 0x639, 1),
                "develop_row_before_replacement": vm.get(DEVELOP + 0x639, 1),
                "ec_and_develop_position_32": [ec_axis[32], dev_axis[32]],
                "changed_positions_before_replacement": sum(x != y for x, y in zip(ec_axis, dev_axis)),
                "ec_packet": hashes[0], "develop_packet": hashes[1], "dual_packet": hashes[2],
                "changed_codes": sum(x != y for x, y in zip(packet[:96], final[:96])),
                "changed_metadata": sum(x != y for x, y in zip(packet[96:], final[96:])),
                "ec_inverse": ec_code, "develop_inverse": dev_code, "tone": tone,
            }
    return {"cases": len(rows), "cases_sha256": digest(rows), "cap_mode": paired_controls(results),
            "witnesses": witnesses}


def bank_controls(vm: Machine, tables: Tables) -> dict:
    """Two genuine producer results coexist. Vary descriptor refresh and the snapshot gate."""
    traces = []
    for bank in (0, 1):
        first = Case(profile=12, bank=bank)
        second = Case(profile=10, marker=0, bank=bank ^ 1)
        start(vm, tables, first)
        request(vm, second.profile)
        check("late setting", vm.get(SNAPSHOT + 0x1BD, 1), first.profile)
        regs, old, _, _ = produce(vm, tables, first)
        capture_snapshot(vm, regs)
        flip(vm, bank)
        publish(vm, old)
        snapshot(vm)
        copy_descriptor(vm)
        regs, new, _, _ = produce(vm, tables, second)
        if old[:96] == new[:96]:
            raise ValueError("Need distinct bank payloads")
        # A fresh lookup before the index writer must still select the previous packet.
        refresh(vm, second.bank)
        publish(vm, old)
        flip(vm, second.bank)
        publish(vm, new)
        vm.put(0x6448F9A8, 1, 1)
        capture_snapshot(vm, regs, enabled=False)
        old_pair = pack_capture(vm, tables, first)
        vm.put(0x6448F9A8, 0, 1)
        capture_snapshot(vm, regs)
        new_pair = pack_capture(vm, tables, second)
        check("snapshot gate selects old then new", (old_pair, new_pair), ((31, 31), (28, 28)))
        vm.put(SNAPSHOT + 0x1070 + 0x310, 0)
        vm.run("null CamE object", 0x639219B4, 0x63921A12, {0: REQUEST}, depth=24)
        if vm.observe:
            check("null CamE gate", vm.blocks[0x63BEAF30], 0)
        check("retained buffer", vm.read(BUFFER, PACKET), packed(new))
        traces.append((bank, table_hash(old), table_hash(new), old_pair, new_pair))
    return {"sequences": len(traces), "cases_sha256": digest(traces)}


def marker_controls(vm: Machine, tables: Tables) -> dict:
    """Hold the request fixed across the bank flip. The active marker is a prior input."""
    traces = []
    changed = 0
    for bank in (0, 1):
        for profile in (0, 12):
            for old, raw, context, normalized in (
                    (0, 1, 0, 1), (1, 0, 0, 0), (1, 4, 0, 4), (0, 255, 0, 255),
                    (0, 0, 0x307, 1), (0, 0, 0x308, 0), (1, 1, 0x302, 0), (1, 1, 0x301, 1)):
                prior = Case(profile=profile, bank=bank, marker=old)
                start(vm, tables, prior)
                scene(vm, prior.primary, raw)
                snapshot(vm)
                copy_descriptor(vm)
                vm.put(HISTORY, context, 2)
                _, first, *_ = produce(vm, tables, prior, next_selection=normalized)
                flip(vm, bank)
                publish(vm, first)
                copy_descriptor(vm)
                later = replace(prior, bank=bank ^ 1, marker=normalized)
                _, second, *_ = produce(vm, tables, later)
                check("active packet after next build", vm.read(BUFFER, PACKET), packed(first))
                check("marker discrimination", first != second,
                      profile == 0 and prior.lane != later.lane)
                changed += first != second
                traces.append((bank, profile, old, raw, context, normalized,
                               table_hash(first), table_hash(second)))
    return {"sequences": len(traces), "changed": changed, "cases_sha256": digest(traces)}


def retain_control(vm: Machine, masked: bool):
    """The ordinary copy preserves history byte +0x8df and touches only a prefix."""
    old = vm.read(HISTORY, 0xC16)
    expected = bytearray(old if masked else vm.read(CONTROL, 0xC16))
    expected[0x8DF] = old[0x8DF]
    vm.put(SNAPSHOT + 0x1014, 4 if masked else 0)
    vm.run("control history", 0x63B8D106, 0x63B9725A if masked else 0x63B96EF8,
           {7: DESCRIPTOR}, ((HISTORY, HISTORY + 0xC16), (HISTORY + 0xFA7, HISTORY + 0xFA8),
                             (HISTORY + 0xFB4, HISTORY + 0xFB5)), depth=0x118)
    check("history prefix", vm.read(HISTORY, 0xC16), bytes(expected))
    if vm.observe:
        check("history copy entries", vm.blocks[0x63AB8098], 0 if masked else 1)


def tone_controls(vm: Machine, tables: Tables) -> dict:
    """Hold the current gamma fixed and change the preceding result and its retention."""
    traces = []
    changes = 0
    examples = {}
    for previous in range(12, 17):
        for query in (84, 500, 700, 800):
            outputs = []
            for gate, masked in ((0, False), (1, False), (1, True)):
                before = Case(profile=previous, marker=0)
                now = Case(profile=12, marker=0, bank=1, query=query)
                start(vm, tables, before)
                vm.put(CONTROL + 0xB8A, gate, 1)
                # Give the preserved history byte a value distinct from the source.
                vm.put(HISTORY + 0x8DF, 0xA6, 1)
                retain_control(vm, False)
                produce(vm, tables, before)
                prior = tables.pair(before)[0]
                check("earlier EC result", vm.get(CONTROL + 0xB9C, 1), prior)
                flip(vm, before.bank)
                request(vm, now.profile)
                snapshot(vm)
                copy_descriptor(vm)
                retain_control(vm, masked)
                check("retained row", vm.get(HISTORY + 0xB9C, 1), 0 if masked else prior)
                vm.put(REQUEST + 0x11E4, query, 2)
                _, packet, inverse_code, tone = produce(vm, tables, now)
                check("reloaded row", vm.get(TONE + 0x515, 1), 0 if masked else prior)
                check("current row", vm.get(CONTROL + 0xB9C, 1), 31)
                check("tone retained in the EC bank", vm.get(BANKS + 0x748 + 0x41C, 2), tone)
                flip(vm, now.bank)
                publish(vm, packet)
                check("current packet unchanged", packet, tables.packet(31, now))
                check("current inverse unchanged", inverse_code, 5)
                outputs.append(tone)
                traces.append((prior, query, gate, masked, tone, table_hash(packet)))
            check("masked history control", outputs[2], outputs[0])
            if previous in (12, 16):
                check("neutral prior row", outputs[1], outputs[0])
            changes += outputs[0] != outputs[1]
            if query == 500:
                examples[str(prior)] = outputs
    check("prior row discriminator", examples["32"], [499, 551, 499])
    check("changed tone pairs", changes, 12)
    return {"sequences": len(traces), "changed_pairs": changes, "at_500": examples,
            "cases_sha256": digest(traces)}


def column_controls(vm: Machine, tables: Tables) -> dict:
    """Hold the selected row constant. Only the capture path applies this column gate."""
    cases = [Case(marker=0, primary=p) for p in (0, 8, 9, 10)]
    cases += [Case(marker=0, alternate=i) for i in (5, 6, 7, 8)]
    rows = {tables.pair(case)[0] for case in cases}
    check("all paired rows", rows, {slot // 2 for slot in tables.records if slot % 2 == 0})
    counts, traces, same_row = Counter(), [], {}
    for case in cases:
        for gate, inhibit, value, column in (
                (0, 0, 5, 1), (1, 0, 0, 1), (1, 0, 1, 0), (1, 0, 5, 0),
                (1, 0, 6, 1), (1, 0, 7, 1), (1, 1, 5, 1), (1, 0, 0x101, 1),
                (1, 0, 0xFFFFFFFF, 0)):
            start(vm, tables, case)
            vm.put(CONFIG + 0x460, 6, 1)
            vm.put(CONFIG + 0x461, gate, 1)
            vm.put(0x643E163C + 0x2A, inhibit, 1)
            vm.put(0x643E4B7C + 0x348, value)
            regs, packet, *_ = produce(vm, tables, case)
            capture_snapshot(vm, regs)
            flip(vm, case.bank)
            publish(vm, packet)
            pair = pack_capture(vm, tables, case, column)
            if vm.observe:
                expected = [(0, 1, column)]
                if gate and not inhibit and not value:
                    expected.insert(0, (0, 1, 0))
                check("column stores", vm.stores(PARAMS + 0xFD, 1), expected)
            final, code, dual, dual_code = develop(vm, tables, case, pair, column)
            check("same-row copies", (dual, dual_code), (final, code))
            check("column changes codes", packet[:96] != final[:96], column == 0)
            counts["changed_codes"] += int(packet[:96] != final[:96])
            counts["changed_metadata"] += int(packet[96:] != final[96:])
            traces.append((pair[0], gate, inhibit, value, column, table_hash(packet), table_hash(final)))
            if gate and not inhibit and value == 5:
                ec_positions = vm.words(WORK + 0x330, 96)
                dev_positions = vm.words(DEVELOP + 0x330, 96)
                same_row[str(pair[0])] = {
                    "changed_codes": sum(x != y for x, y in zip(packet[:96], final[:96])),
                    "changed_positions": sum(x != y for x, y in zip(ec_positions, dev_positions)),
                    "inverse_column_1": vm.get(WORK + 0x6C8, 2),
                    "inverse_column_0": code,
                }
    return dict(counts, cases=len(traces), paired_rows=len(rows), cases_sha256=digest(traces),
                column_1_to_0=same_row)


def coordinate_exports(vm: Machine, tables: Tables) -> dict:
    """Check how a second, full-precision build is paired with the first axis."""
    payload = FRAME + 0x5B2C
    results = []
    active = 0
    cases = (Case(), Case(cap_mode=17), Case(primary=8), Case(profile=10),
             Case(profile=12), Case(profile=16), Case(profile=12, adjust=-2), Case(effect=7))
    for case in cases:
        for mode, inhibit in ((0, 0), (1, 0), (2, 0), (3, 0), (1, 1), (2, 1)):
            start(vm, tables, case, mode, inhibit)
            vm.seed(payload - 4, b"\xB9" * 1032)
            regs, _, _, _ = produce(vm, tables, case)
            capture_snapshot(vm, regs)
            pair = pack_capture(vm, tables, case)
            saved = develop_args(vm, pre_review=False)
            check("forwarded export mode", vm.get(PARAMS + 0x110), mode)
            enabled = mode in (1, 2) and not inhibit
            # The enabled path ends before the first tag helper. The other
            # paths reach the ordinary copy and return to the outer caller.
            outputs = ((DEVELOP, DEVELOP + WORK_SIZE), REPORTS, (SIDE, SIDE + PACKET))
            outputs += ((payload, payload + 1024),) if enabled else ((OUTPUT, OUTPUT + PACKET),)
            vm.run("coordinate export", 0x63B7CFCC, 0x63BA98D6 if enabled else 0x63B7D030,
                   {i: saved[i] for i in (7, 9, 10)}, outputs, depth=56 if enabled else 0)
            row = pair[case.capture_index]
            record = tables.records[2 * row + 1]
            original = tables.packet(row, case)
            verify_transfer(vm, SIDE, original, "coordinate branch side packet")
            check("first packet retained", vm.words(DEVELOP, 105), original)
            check("first axis", vm.words(DEVELOP + 0x330, 96), record.positions)
            if vm.observe:
                check("builder passes", vm.blocks[BUILDER], 1 + enabled)
            if enabled:
                active += 1
                curve = tables.curves[case.correction][1] if case.correction else None
                values = record.corrected(curve)
                verify_transfer(vm, DEVELOP + 0x1B0, values, "full precision values")
                verify_transfer(vm, DEVELOP + 0x4B0, record.positions, "second axis")
                xs = packed(tuple(x << 8 for x in record.positions))
                ys = packed(tuple(y << 2 for y in values))
                expected = xs + bytes(128) + ys + bytes(128)
                if vm.observe:
                    writes = [(i, 4, 0) for i in range(0, 1024, 4)]
                    for i in range(0, 384, 4):
                        for off in (i, i + 512):
                            writes.extend((j, 1, expected[j]) for j in range(off, off + 4))
                    check("coordinate export writes", vm.stores(payload, 1024), writes)
                    check("axis source", [(a - DEVELOP, n) for a, n in vm.reads
                                          if DEVELOP + 0x330 <= a < DEVELOP + 0x630],
                          [(0x330 + 4 * i, 4) for i in range(96)])
            else:
                verify_transfer(vm, OUTPUT, original, "ordinary coordinate control")
                expected = b"\xB9" * 1024
            check("coordinate payload and guards", vm.read(payload - 4, 1032),
                  b"\xB9" * 4 + expected + b"\xB9" * 4)
            results.append((astuple(case), mode, inhibit, sha256(vm.read(payload, 1024)).hexdigest()))
    return {"cases": len(results), "exports": active, "cases_sha256": digest(results)}


def replay(path: Path) -> dict:
    image = ensure_ready(path)
    tables = Tables(image)
    observed = {}
    # Repeat the same inputs on a fresh machine without block or memory observers.
    for observe in (True, False):
        vm = Machine(image, observe)
        result = {
            "builder": sweep(vm, tables),
            "routes": pipeline(vm, tables),
            "banks": bank_controls(vm, tables),
            "markers": marker_controls(vm, tables),
            "columns": column_controls(vm, tables),
            "tone_history": tone_controls(vm, tables),
            "coordinates": coordinate_exports(vm, tables),
            "windows": dict(vm.windows),
        }
        if observe:
            observed = result
        else:
            check("replay without observation hooks", result, observed)
    return {
        "image_sha256": sha256(image).hexdigest(),
        "unicorn": uc.__version__,
        "no_observation_hooks_match": True,
        "nonnull_records": len(tables.records),
        "schedules": len({r.positions for r in tables.records.values()}),
        "correction_addresses": len({addr for addr, _ in tables.curves.values()}),
        "observed": observed,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", nargs="?", type=Path, default=DEFAULT_IMAGE)
    args = parser.parse_args(argv)
    try:
        result = replay(args.image)
    except (OSError, ValueError, uc.UcError) as error:
        print(f"Gamma replay failed: {error}", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
