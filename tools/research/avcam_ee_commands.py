"""E1300009. Exercise all 96 packaged CS command rows through the still EE selection.

Python drives the shared Unicorn windows from E1300008. The only command
choice supplied here is the low byte of mode-sequencer slot zero.
"""
from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import replace
import gc
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
from struct import pack

from tools.research import avcam_still_ee as ee
from tools.research._avcam_still_ee_vm import (
    ACTIVE, CANDIDATE, FLAGS, FRAME, GOT, Guest, IMAGE_SHA256, LOGGER, LR, PRIMARY,
    RETURN, check, ensure_ready,
)

COMMANDS, SEQUENCE = 0x63E1F978, 0x64330600
DIRECTORY, STRIDE = FRAME + 0x1018, 12
INITIAL = (0x100, 0x200, 0x300, 0x400, 0x500, 0x600, 0x700, 0, 0x900, 0xA00, 0xB01, 0, 0xD00)
ORDER = (0, 2, 1, 3, 5, 4, 6, 8, 10, 9, 12, 11)
PERIPHERAL, NO_OBJECT = 0x6376319E, 0x63CE05AA
BOTH = (2, 4, 0x12, 0x1C, 0x41, 0x47)
QUALITY = (0x18, 0x1A, 0x1E, 0x1F, 0x32)
READ_RATE = (*BOTH, 3, 0x0B, 0x1D, 0x33, 0x3C, 0x3F)
PROFILE = (*BOTH, *QUALITY, 3, 5, 0x3C, 0x4A)


def first_boundary(index: int, rate: int) -> int:
    if index not in range(96) or rate not in (0, 1):
        raise ValueError("Invalid CS command row or rate")
    if index == 0x4B or (index == 3 and rate):
        return PERIPHERAL
    if index in (0x11, 0x13, 0x33):
        return NO_OBJECT
    if 0x20 <= index <= 0x2E and index != 0x22:
        return LOGGER
    return ee.LOCK if index in PROFILE else ee.CLEAR_FLAG


def census(g: Guest) -> int:
    """Check all low bytes at three different high tags, including every rejected index."""
    dest = g.base + 0x800
    for upper, index in product((0, 0x100, 0xFF00), range(256)):
        marker = bytes([g.poison]) * (STRIDE + 8)
        g.vm.mem_write(dest - 4, marker)
        valid = index < 96
        g.run(0x638F54A4, RETURN if valid else LOGGER, {0: upper | index, 1: dest}, budget=24)
        if valid:
            row = g.read(COMMANDS + STRIDE * index, STRIDE)
            check(g.read(dest - 4, len(marker)), marker[:4] + row + marker[-4:], "row and guards")
        else:
            check(g.args()[:3], (0x63EF984D, 0x63F136FF, 0x80), "CS command diagnostic")
            check(g.vm.reg_read(LR), 0x638F54BD, "diagnostic caller")
            check(g.read(dest - 4, len(marker)), marker, "no rejected copy")
    return g.windows


def setup(g: Guest, index: int):
    """Run the initializer and change only slot zero through the stock halfword setter."""
    g.run(0x638E7EEC, 0x638E7F76)
    check(g.read(SEQUENCE + 0x18, 26), pack("<13H", *INITIAL), "startup slots")
    g.run(0x63D38186, RETURN, {0: SEQUENCE, 1: 0, 2: 0x100 | index})
    check(g.read(SEQUENCE + 0x18, 26), pack("<13H", 0x100 | index, *INITIAL[1:]), "selected slots")
    # Same discriminating policy and scene fixtures as the four reference cases.
    g.put(0x6442EC9E, 1, 1)
    g.put(0x6431D644, 1)


def inspect_entry(g: Guest, index: int, *, previous=None):
    control = g.read(COMMANDS + STRIDE * index, STRIDE)
    check(g.read(DIRECTORY, STRIDE), control, "packaged row reached VD_Pre")
    check(g.get(FRAME, 2), 0x100 | index, "image ID")
    if g.observed:
        check([v[0] for v in g.visits[0x638E8410]], list(ORDER), "sequencer slot order")
        check([v[:2] for v in g.visits[0x63D380E2]], [(SEQUENCE, k) for k in ORDER], "sequencer getter")
        lookups = [(0x100 | index, DIRECTORY)]
        if previous is not None:
            lookups.append((previous, g.sp + 0x400))
        check([v[:2] for v in g.visits[0x638F54A4]], lookups, "row selection")
        stores = [e for e in g.effects if DIRECTORY <= e[1] < DIRECTORY + STRIDE and e[3] is not None]
        check(stores, [(0x638F54CA, DIRECTORY + j, 4, int.from_bytes(control[j:j+4], "little"))
                       for j in (0, 4, 8)], "three CS stores")
    return control


def qualify_stop(g: Guest, pc: int, hint: int):
    if pc == ee.LOCK:
        args, caller = (17, g.sp - 0x74, 0x6914, 0), 0x63D4BFBB
    elif pc == ee.CLEAR_FLAG:
        args, caller = (27, 0xFFFFFFFB, 0x6914, 0), 0x639286A1
    elif pc == LOGGER:
        args, caller = (0x63F17469, 1, 1, ee.SUB), 0x6392185B
    elif pc == PERIPHERAL:
        args, caller = (1, 0, 0x6403D980, 0xF3C30000), 0x6379D653
    elif pc == NO_OBJECT:
        args, caller = (0, 0, hint, 0x641EACA0), 0x63CE05BB
    else:
        raise ValueError(f"Unqualified stop {pc:#x}")
    check((g.args(), g.vm.reg_read(LR)), (args, caller), f"{pc:#x} operands and LR")


def select(g: Guest, index: int, resolution: int, rate: int, reverse: bool):
    boundary = first_boundary(index, rate)
    case = ee.Case(resolution, rate)
    ee.construct(g)
    ee.request(g, case, reverse)
    setup(g, index)
    g.run(0x639276EA, boundary, {4: GOT, 5: FRAME, 6: PRIMARY, 7: g.get(FRAME + 0x14, 2),
                                 10: FLAGS, 11: g.get(FRAME, 2)})
    ctrl = inspect_entry(g, index)
    hint = 2 if not rate and index in READ_RATE else 0
    check(g.get(FRAME + 0xEB8), hint, "rate hint")
    qualify_stop(g, boundary, hint)
    ee.observe(g, 0x63927BBA, index in READ_RATE)
    ee.observe(g, 0x638F6216, index in BOTH + QUALITY or (index == 3 and not rate))
    ee.observe(g, 0x639233C2, boundary == ee.LOCK)
    row = dict(first_stop=hex(boundary), stop=hex(boundary), hint=hint)
    if boundary != ee.LOCK:
        check((g.get(ACTIVE), g.get(FRAME + 0xA64)), (0, 0), "unpublished key")
        return row

    key = {5: 1, 0x3C: 3, 0x4A: 0x11}.get(index, 3 if resolution else 1)
    selector = g.get(g.sp + 0x430)
    check(selector, 1 if index == 5 else hint, "first selector")
    check((g.get(CANDIDATE), g.get(ACTIVE), g.get(FRAME + 0xA64)), (key, key, key), "published key")
    row.update(key=key, selector=selector)
    if index == 0x4A:
        ee.observe(g, 0x6378D524, False)
        check(g.get(FRAME + 0xB20), 0, "special key without an imager record")
        return row
    row.update(ee.profile(g, key))
    # The independent post-event expectations use the table's three packed fields.
    stage, flags = ctrl[0] & 7, ctrl[4] & 15
    controls = ee.Case(resolution, rate, stage=stage, flags=flags)
    prediction = ee.predict(controls)
    if index in (5, 0x3C):
        # These dispatches choose fixed keys without loading the resolution word.
        prediction = replace(prediction, key=key, delay=(857 if key == 1 else 900) * 54)
    check((prediction.key, prediction.selector), (key, selector), "table controls")
    ee.finish(g, controls, prediction, row, command=index)
    return row


def check_contrasts(rows: dict):
    """Compare actual outputs only when all four settings reach the ZAF window."""
    completed = set()
    for index in range(96):
        group = [rows[f"{index:02x}/{q}/{r}"] for q, r in product(range(2), repeat=2)]
        if not any("zaf" in row for row in group):
            continue
        completed.add(index)
        if not all("zaf" in row for row in group):
            raise ValueError(f"Incomplete ZAF comparison at {index:#x}")
        keys = [row["key"] for row in group]
        check(keys, [1, 1, 3, 3] if index in BOTH + QUALITY else [3 if index == 0x3C else 1] * 4,
              "profile contrast")
        counts = [2, 1, 2, 1] if index in BOTH + (0x3C,) else [1] * 4
        check([row["shutter"] for row in group], counts, "shutter contrast")
        check([row["pending"] for row in group], [1] * 4, "pending control")
        check([row["zaf"] for row in group], [n - 1 for n in counts], "ZAF contrast")
    check(completed, set(BOTH + QUALITY + (5, 0x3C)), "complete row set")


def verify(path: Path, *, latch=False, reverse=False) -> dict:
    image = ensure_ready(path)
    rows = {}
    layouts = ee.LAYOUTS[::-1] if reverse else ee.LAYOUTS
    sequence = list(product(range(96), range(2), range(2)))
    if reverse:
        sequence.reverse()
    for scratch, observed in product(layouts, (False, True)):
        guest = Guest(image, scratch, observed, False, commands=True)
        try:
            check(census(guest), 768, "command census count")
        finally:
            guest.close()
        for number, (index, quality, rate) in enumerate(sequence):
            label = f"{index:02x}/{quality}/{rate}"
            guest = Guest(image, scratch, observed, latch, commands=True)
            try:
                row = select(guest, index, quality, rate, reverse)
                row["windows"] = guest.windows
                if label in rows:
                    check(row, rows[label], "observer or layout changed the outcome")
                rows[label] = row
            except ValueError as error:
                raise ValueError(f"{label} at {scratch:#x} observed={observed} {error}") from error
            finally:
                guest.close()
            if number % 12 == 0:
                gc.collect()
    first = Counter(row["first_stop"] for row in rows.values())
    last = Counter(row["stop"] for row in rows.values())
    check(first, {hex(ee.CLEAR_FLAG): 252, hex(ee.LOCK): 58, hex(LOGGER): 56,
                  hex(PERIPHERAL): 6, hex(NO_OBJECT): 12}, "VD_Pre boundaries")
    if latch:
        check_contrasts(rows)
    else:
        check(last[hex(ee.DELAY_STORE)], 54, "unserved delay stores")
    check(sha256(path.read_bytes()).hexdigest(), IMAGE_SHA256, "source after verification")
    return dict(image_sha256=IMAGE_SHA256, delay_latch=latch, passes=4, layouts=ee.LAYOUTS,
                cases=len(rows), first_stops=first, final_stops=last, rows=rows,
                direct_copies=288, rejected_indices=480, windows_per_pass=768 + sum(
                    row["windows"] for row in rows.values()))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", nargs="?", type=Path, default=ee.DEFAULT_IMAGE)
    parser.add_argument("--delay-latch", action="store_true", help="use the single E1300008 delay latch")
    parser.add_argument("--reverse", action="store_true", help="reverse walks, layouts and command order")
    args = parser.parse_args(argv)
    try:
        result = verify(args.image, latch=args.delay_latch, reverse=args.reverse)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
