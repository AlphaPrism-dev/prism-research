"""E1300010. Replay ILCE-6400 still EE decisions with three E8146 QEMU data captures.

Python binds the E1300008 Unicorn harness to an optional historical dataset.
Execution always uses the updater's code. No camera, QEMU or live I/O is needed.
"""
from __future__ import annotations

import argparse
from collections import Counter
import gc
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
from struct import pack

from tools.research import avcam_still_ee as ee
from tools.research.avcam_ee_commands import COMMANDS, SEQUENCE, inspect_entry
from tools.research._avcam_still_ee_vm import (
    ACTIVE, CANDIDATE, CODE_END, COMMANDS as HANDLERS, DELAY, FLAGS, FRAME, GOT, Guest,
    IMAGE_SHA256, LR, ORIL_BASE, PRIMARY, RETURN, SETTINGS, check,
)

# QMP captures at PA 0x035c6000. Only non-executable data below the GOT is imported.
CAPTURES = {
    "preview60": "5b3c6a95a666b90777d38906b4fc075f76c168cc2be6ace9bf13474cfc948ae6",
    "rec60a": "98bf264b6a48e8031f6b972f5128dfe5c0592ab75acec42a149d664beeb4aad1",
    "rec60b": "ce177351b45b61325c622578900af45454139788ffa0aba36d85fb84cf079c3d",
}
DATA = 0x64046000
REQUEST, LOWER, OTHER = ee.AUX + 4, ee.AUX + 0x14, ee.AUX + 0x18
HISTORICAL = (4, 4, 4)


def ensure_ready(history: Path, image: bytes) -> dict[str, bytes]:
    result = {}
    for name, digest in CAPTURES.items():
        path = history / "run60" / f"{name}.bin"
        if not path.is_file():
            raise ValueError(f"Missing E8146 QEMU capture {path}. Supply the dfeout-qemu-8143 "
                             "directory with --history, or run python -m tools.research.avcam_ee_commands "
                             "for the independent packaged inputs")
        check(path.stat().st_size, 24 << 20, f"{name} size")
        data = path.read_bytes()
        check(sha256(data).hexdigest(), digest, f"{name} SHA-256")
        stop = CODE_END - ORIL_BASE
        check(data[4096:stop], image[4096:stop], f"{name} code after vectors")
        result[name] = data[DATA - ORIL_BASE:GOT - ORIL_BASE]
    return result


def controls():
    """Vary the two selector inputs and the independent final lower bound."""
    inputs = set(product((0, 1, 4), (0, 1, 2, 3, 4, 5), (1, 4)))
    for n in (0, 1, 2, 3, 4, 5, 6, 8, 127, 128, 129):
        inputs.update(((n, 1, 4), (4, 4, n)))
    return sorted(inputs)


def counted(value: int) -> int:
    if not 0 <= value <= 129:
        raise ValueError("Unmeasured selector count")
    return min(128, (value + 1) & ~1) if value > 1 else 1


def predict(rate: int, inputs: tuple[int, int, int]) -> tuple[int, ...]:
    request, lower, other = inputs
    if rate not in (0, 1) or not 0 <= lower <= 5:
        raise ValueError("Unmeasured rate or shutter floor")
    hint = 0 if rate else 2
    selected = 2 if hint and request <= 1 else request
    active, pending = counted(selected), counted(other)
    before_floor = min(active, 2)
    return hint, selected, active, pending, counted(max(lower, before_floor))


def captured(g: Guest, recording: bool):
    command, key, height, count = (0x109, 5, 1122, 2) if recording else (0x102, 3, 800, 4)
    check([g.get(PRIMARY + d) for d in (0, 4, 8, 12)], [FRAME, ee.TIMING, ee.SUB, ee.AUX], "vector")
    check([g.get(a) for a in (REQUEST, LOWER, OTHER)], [count] * 3, "captured prior counts")
    check([g.get(a) for a in (CANDIDATE, ACTIVE, FRAME + 0xA64, FRAME + 0xB20)], [key] * 4, "keys")
    check((g.get(SEQUENCE + 0x18, 2), g.get(FRAME, 2)), (command, command), "captured ID")
    check(g.read(FRAME + 0x1018, 12), g.read(COMMANDS + 12 * (command & 255), 12), "captured CS row")
    check([g.get(FRAME + k) for k in (0xA44, 0xA50, 0xED0)], [count] * 3, "captured output")
    check((g.get(0x6442EC9E, 1), g.get(0x6431D644)), (1, 1), "policy and scene")
    check((g.get(FRAME + 0xB50), g.get(FRAME + 0xB70)), (1996, height), "captured geometry")
    for start in (SETTINGS, FRAME):
        check((g.get(start + 0xAC), g.get(start + 0xBC)), (1, 0), "captured command bytes")


def refresh(g: Guest, quality: int, rate: int):
    for (_, cmd, entry, _, _, offset), value in zip(HANDLERS[:2], (quality, rate), strict=True):
        g.vm.mem_write(g.base + 0x20, pack("<HHIB", 5, cmd, 0, value))
        check(g.run(entry, RETURN, {0: g.base + 0x20}, budget=64), 1, "handler")
        check(g.get(SETTINGS + offset), value, "updated input")
        ee.effect(g, entry + 10, SETTINGS + offset, value)
    g.run(0x639276C4, 0x635DCED0, {4: GOT, 10: FLAGS}, budget=32)
    check(g.args(), (0x17, 0, 0x6914, 0), "unbound snapshot service")
    saved = {k: g.reg(k) for k in (5, 6, 7, 8, 10, 11)}
    check(tuple(saved.values()), (FRAME, PRIMARY, g.get(FRAME + 0x14, 2),
                                  g.get(FRAME + 0x28C), FLAGS, g.get(FRAME, 2)), "previous frame")
    # Independent copy interval in the original routine. No lock return is provided.
    g.run(0x63BE072A, 0x63BE073C, {4: FRAME})
    check(g.read(FRAME, 0x948), g.read(SETTINGS, 0x948), "frame refresh")
    # Each independent entry stops before BLX. Neither flag operation gets
    # a fabricated return. The next interval cannot assume event delivery.
    for pc, stop, mask in ((0x639276DC, ee.SET_FLAG, 0x10), (0x639276E0, ee.CLEAR_FLAG, 0xFFFFFFEF)):
        g.run(pc, stop, budget=32)
        check((g.args(), g.vm.reg_read(LR)), ((26, mask, 0x6914, 0), pc + 5), "frame event boundary")
    return {4: GOT, **saved}


def check_stores(effects, update: bool):
    """Include same-value and partial writes in the two active key cells."""
    frame_key = FRAME + 0xA64
    stores = [e for e in effects if e[3] is not None
              and any(e[1] < addr + 4 and e[1] + e[2] > addr for addr in (ACTIVE, frame_key))]
    expected = [(0x63AB80CC, ACTIVE, 4, 1), (0x639233C2, frame_key, 4, 1)] if update else []
    check(stores, expected, "active key writes")


def replay(g: Guest, data: bytes, recording: bool, quality: int, rate: int, inputs=None):
    check(len(data), GOT - DATA, "import extent")
    g.vm.mem_write(DATA, data)
    captured(g, recording)
    if inputs is not None:
        if recording:
            raise ValueError("Preview controls cannot be applied to a recording")
        for address, value in zip((REQUEST, LOWER, OTHER), inputs, strict=True):
            g.put(address, value)
    registers = refresh(g, quality, rate)
    end = ee.CLEAR_FLAG if recording else ee.SET_FLAG if quality else ee.LOCK
    check(g.get(0x6448F9F7, 1), 0, "inactive path selector")
    g.run(0x639276E4, end, registers)
    ee.observe(g, 0x638E82DC)
    ee.observe(g, 0x638E82EA, False)
    if g.observed:
        check_stores(g.effects, end == ee.LOCK)
    inspect_entry(g, 9 if recording else 2, previous=registers[11] if end == ee.SET_FLAG else None)
    check((g.args(), g.vm.reg_read(LR)), {
        ee.CLEAR_FLAG: ((27, 0xFFFFFFFB, 0x6914, 0), 0x639286A1),
        ee.SET_FLAG: ((26, 0x4000, 0x6914, 0), 0x639289C5),
        ee.LOCK: ((17, g.sp - 0x74, 0x6914, 0), 0x63D4BFBB),
    }[end], "first service and caller")
    ee.observe(g, 0x63927BBA, not recording)
    ee.observe(g, 0x638F6216, not recording)
    ee.observe(g, 0x639233C2, end == ee.LOCK)
    key = 5 if recording else 3 if quality else 1
    check((g.get(ACTIVE), g.get(FRAME + 0xA64)), (key, key), "frame key")
    row = dict(first_stop=hex(end), stop=hex(end), key=g.get(ACTIVE), height=g.get(FRAME + 0xB70))
    if recording:
        check((row["height"], g.get(FRAME + 0xEB8)), (1122, 0), "recording control")
        return row
    if not quality:
        ee.profile(g, key)
    check((row["height"], g.get(FRAME + 0xB28), g.get(FRAME + 0xB2C)),
          (800 if quality else 570, 619, 1940), "preview profile")
    request, lower, other = inputs or HISTORICAL
    hint, selected, active, pending, shutter = predict(rate, (request, lower, other))
    check((g.get(FRAME + 0xEB8), g.get(g.sp + 0x430)), (hint, selected), "hint and first selector")
    ee.effect(g, 0x638FADCA, REQUEST, None)
    if g.observed:
        check(g.visits[0x638FAC84], [(PRIMARY, CANDIDATE, selected, 0)], "first selector argument")
    row.update(hint=g.get(FRAME + 0xEB8), selector=g.get(g.sp + 0x430))

    # The event or lock above has no response. This separate window keeps
    # the partial RAM, a new stack and the single measured selector input.
    target = 0x63928D8A if g.latch else ee.DELAY_STORE
    g.run(0x639289C4, target, {4: GOT, 5: g.get(GOT + 0xA628), 10: FLAGS},
          stack={0x430: row["selector"]})
    delay = 48600 if quality else 46278
    row["stop"] = hex(target)
    if not g.latch:
        check(g.args()[:2], (DELAY, delay), "unserved delay store")
        return row
    check(g.latch.events, [delay, delay], "delay store and readback")
    ee.effect(g, 0x63928B14, OTHER, None)
    ee.effect(g, 0x63928C30, LOWER, None)
    ee.effect(g, 0x63928AE8, FRAME + 0xA44, active)
    ee.effect(g, 0x63928B74, FRAME + 0xA50, pending)
    ee.effect(g, 0x63928C62, FRAME + 0xED0, shutter)
    if g.observed:
        check([v[1] for v in g.visits[0x638FB4E0]], [selected, other], "clamp inputs")
        check([(v[0], v[3]) for v in g.visits[0x63928C32]], [(min(active, 2), lower)], "floor inputs")
        ee.observe(g, 0x63928C3E, max(min(active, 2), lower) > 1)
    actual = [g.get(FRAME + d) for d in (0xA44, 0xA50, 0xED0)]
    check(actual, [active, pending, shutter], "active, pending and next shutter")
    row.update(active=actual[0], pending=actual[1], shutter=actual[2])
    return row


def verify(image_path: Path, history: Path, *, latch=False, reverse=False) -> dict:
    image = ee.ensure_ready(image_path)
    captures = ensure_ready(history, image)
    rows = {}
    cases = [(name, q, r, None) for name, q, r in product(CAPTURES, range(2), range(2))]
    cases += [("preview60", q, r, values) for values, q, r in product(controls(), range(2), range(2))
              if values != HISTORICAL]
    if reverse:
        cases.reverse()
    for scratch, observed in product(ee.LAYOUTS[::-1] if reverse else ee.LAYOUTS, (False, True)):
        for i, (name, quality, rate, values) in enumerate(cases):
            label = f"{name}/{quality}/{rate}"
            if values is not None:
                label += "/" + "-".join(map(str, values))
            g = Guest(image, scratch, observed, latch, commands=True)
            try:
                row = replay(g, captures[name], name != "preview60", quality, rate, values)
                row["windows"] = g.windows
                if label in rows:
                    check(row, rows[label], "layout or observer changed the result")
                rows[label] = row
            except ValueError as error:
                raise ValueError(f"{label} at {scratch:#x} observed={observed} {error}") from error
            finally:
                g.close()
            if i % 12 == 0:
                gc.collect()
    check(len(rows), len(cases), "distinct history cases")
    check(sha256(image_path.read_bytes()).hexdigest(), IMAGE_SHA256, "updater after verification")
    if ensure_ready(history, image) != captures:
        raise ValueError("Captured data changed during verification")
    return dict(image_sha256=IMAGE_SHA256, capture_sha256=CAPTURES, cases=len(rows), passes=4,
                delay_latch=latch, first_stops=Counter(row["first_stop"] for row in rows.values()),
                final_stops=Counter(row["stop"] for row in rows.values()),
                windows_per_pass=sum(row["windows"] for row in rows.values()), rows=rows)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", nargs="?", type=Path, default=ee.DEFAULT_IMAGE)
    parser.add_argument("--history", type=Path, required=True, help="directory with the three E8146 run60 files")
    parser.add_argument("--reverse", action="store_true", help="reverse fixture and layout order")
    parser.add_argument("--delay-latch", action="store_true", help="use the single E1300008 delay latch")
    args = parser.parse_args(argv)
    try:
        result = verify(args.image, args.history, latch=args.delay_latch, reverse=args.reverse)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
