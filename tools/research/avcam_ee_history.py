"""E1300010 and E1300018. Replay ILCE-6400 still EE decisions with E8146 QEMU data.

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
from tools.research._avcam_ee_finder import (
    HISTORICAL, Finder, counted, finder_cases, phase_count, retained_pair,
)
from tools.research._avcam_ee_timing import check_timing
from tools.research._avcam_ee_trace import verify_trace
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
DFS_STATUS, DFS_MASK = 0x64330680, 0x64330688
RETAINED, CONVERSIONS = 0x643ED99C, 0x643EBB5C


def publish_pair(g: Guest, flags: tuple[int, int, int], mode: int, code: int):
    """Execute the EC selection slice up to the instruction after the second store."""
    pair = retained_pair(flags, mode, code)
    check((g.get(CONVERSIONS + 0x33C), g.get(CONVERSIONS + 0x340)), (4, 0), "EC input pair")
    for offset, value in zip((0x3B5, 0xB8, 0x246), flags, strict=True):
        g.put(RETAINED + offset, value, 1)
    g.put(RETAINED + 0x258, mode)
    g.put(RETAINED + 0xB0, 0)
    g.put(RETAINED + 0xB4, code)
    for dest in (REQUEST, ee.AUX + 0x10):
        g.put(dest, g.poison * 0x01010101)
    g.run(0x63B9DC38, 0x63B9DCCE, {0: PRIMARY, 1: 0x643EC2F4, 2: CONVERSIONS, 3: 0x643EFC30},
          stack={0xC: 0x641778C8, 0x20: RETAINED, 0x24: ee.AUX}, budget=256)
    check((g.get(REQUEST), g.get(ee.AUX + 0x10)), pair, "published pair")
    check((g.reg(11), g.reg(3)), pair, "EC result registers")
    ee.observe(g, 0x63B9DC72, any(flags))
    ee.observe(g, 0x63BA15BA, pair[0] == 0)
    for site in (0x63B9DCBC, 0x63B9DCCC):
        ee.observe(g, site)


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


def predict(rate: int, inputs: tuple[int, int, int], finder: Finder | None = None) -> tuple[int, ...]:
    request, lower, other = inputs
    if rate not in (0, 1) or not 0 <= lower <= 5:
        raise ValueError("Unmeasured rate or shutter floor")
    hint = (0 if rate else 2) if finder is None else finder.request(rate)[1]
    selected = 2 if hint == 2 and request <= 1 else request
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


def refresh(g: Guest, quality: int, rate: int, finder: Finder | None = None):
    values = (quality, rate) if finder is None else (quality, rate, finder.evf, finder.high)
    for (_, cmd, entry, _, _, offset), value in zip(HANDLERS[:len(values)], values, strict=True):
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


def replay(g: Guest, data: bytes, recording: bool, quality: int, rate: int, inputs=None, finder=None):
    check(len(data), GOT - DATA, "import extent")
    g.vm.mem_write(DATA, data)
    captured(g, recording)
    if inputs is not None:
        if recording:
            raise ValueError("Preview controls cannot be applied to a recording")
        if finder and inputs == (0, 4, 4):
            # Keep the two 4s in the captured state. Both other words
            # must be produced by the preceding original EC slice.
            publish_pair(g, (0, 1, 0), 2, finder.code)
        else:
            for address, value in zip((REQUEST, LOWER, OTHER), inputs, strict=True):
                g.put(address, value)
    if finder is not None:
        if recording or inputs is None:
            raise ValueError("Finder controls require the preview window and explicit counts")
        check((g.get(DFS_MASK), g.get(DFS_STATUS)), (2, 1), "baseline DFS inputs")
        g.put(DFS_MASK, finder.mask)
        g.put(DFS_STATUS, finder.status)
        if inputs != (0, 4, 4):
            check(g.get(ee.AUX + 0x10), 0, "baseline secondary code")
            g.put(ee.AUX + 0x10, finder.code)
    registers = refresh(g, quality, rate, finder)
    candidate, key = finder.keys(quality) if finder else (1 + 2 * quality,) * 2
    end = ee.CLEAR_FLAG if recording else ee.SET_FLAG if key == 3 else ee.LOCK
    check(g.get(0x6448F9F7, 1), 0, "inactive path selector")
    g.run(0x639276E4, end, registers)
    ee.observe(g, 0x638E82DC)
    ee.observe(g, 0x638E82EA, False)
    if g.observed:
        check_stores(g.effects, end == ee.LOCK)
    # The high-speed branch reaches the same flag call without the
    # previous-row lookup at 0x63928934. Keep the two paths distinct.
    reread = end == ee.SET_FLAG and not (finder and finder.fast)
    inspect_entry(g, 9 if recording else 2, previous=registers[11] if reread else None)
    check((g.args(), g.vm.reg_read(LR)), {
        ee.CLEAR_FLAG: ((27, 0xFFFFFFFB, 0x6914, 0), 0x639286A1),
        ee.SET_FLAG: ((26, 0x4000, 0x6914, 0), 0x639289C5),
        ee.LOCK: ((17, g.sp - 0x74, 0x6914, 0), 0x63D4BFBB),
    }[end], "first service and caller")
    ee.observe(g, 0x63927BBA, not recording and (finder is None or finder.request(rate)[0]))
    ee.observe(g, 0x638F6216, not recording and candidate != 0x12)
    ee.observe(g, 0x639233C2, end == ee.LOCK)
    key = 5 if recording else key
    check((g.get(ACTIVE), g.get(FRAME + 0xA64)), (key, key), "frame key")
    row = dict(first_stop=hex(end), stop=hex(end), key=g.get(ACTIVE), height=g.get(FRAME + 0xB70))
    if recording:
        check((row["height"], g.get(FRAME + 0xEB8)), (1122, 0), "recording control")
        return row
    if key == 1:
        ee.profile(g, key)
    check((row["height"], g.get(FRAME + 0xB28), g.get(FRAME + 0xB2C)),
          (800 if key == 3 else 570, 619, 1940), "preview profile")
    request, lower, other = inputs or HISTORICAL
    hint, selected, active, pending, shutter = predict(rate, (request, lower, other), finder)
    check((g.get(FRAME + 0xEB8), g.get(g.sp + 0x430)), (hint, selected), "hint and first selector")
    ee.effect(g, 0x638FADCA, REQUEST, None)
    flag = 0 if finder is None or (request <= 1 and hint == 2) else finder.code
    if finder is not None:
        check((g.get(CANDIDATE), g.get(FRAME + 0x9B0), g.get(g.sp + 0x42C)),
              (candidate, 4 if finder.fast else 0, flag), "proposed key, mode and secondary code")
        row.update(candidate=candidate, flag=flag, rate_read=not finder.evf)
        ee.observe(g, 0x63927B78, bool(finder.evf))
        ee.observe(g, 0x63927BB4, not finder.fast)
        ee.observe(g, 0x63929ADC, finder.fast)
        ee.observe(g, 0x638FADD8, request <= 1)
        ee.effect(g, 0x63927B70, FRAME + 0xC8, None)
        ee.effect(g, 0x63927C7C, FRAME + 0xEB8, hint)
        ee.effect(g, 0x638F66EE, CANDIDATE, candidate)
        if g.observed:
            check([args[0] for args in g.visits[0x63927B86]],
                  [int(finder.blocked)] if finder.evf and finder.high else [], "DFS result")
    if g.observed:
        check(g.visits[0x638FAC84], [(PRIMARY, CANDIDATE, selected, flag)], "first selector argument")
    row.update(hint=g.get(FRAME + 0xEB8), selector=g.get(g.sp + 0x430))

    # The event or lock above has no response. This separate window keeps
    # the partial RAM, a new stack and the single measured selector input.
    target = 0x63928D8A if g.latch else ee.DELAY_STORE
    g.run(0x639289C4, target, {4: GOT, 5: g.get(GOT + 0xA628), 10: FLAGS},
          stack={0x430: row["selector"]})
    delay = 48600 if key == 3 else 46278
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


def check_finder_helpers(g: Guest, data: bytes, reverse: bool):
    """Direct calls with a fresh stack for each input. Neither helper uses the delay latch."""
    g.vm.mem_write(DATA, data)
    captured(g, False)
    counts = list(product(range(130), range(2)))
    masks = list(product(range(16), range(2), range(8)))
    for value, phase in reversed(counts) if reverse else counts:
        actual = g.run(0x638FB4E0, RETURN, {0: PRIMARY, 1: value, 2: ACTIVE, 3: phase}, budget=512)
        check(actual, phase_count(value, phase), f"count {value}, parity {phase}")
        ee.observe(g, 0x638FB668, bool(phase and value > 1))
    for mask, status, arg in reversed(masks) if reverse else masks:
        g.put(DFS_MASK, mask)
        g.put(DFS_STATUS, status)
        actual = g.run(0x638E91EC, RETURN, {0: arg}, budget=32)
        check(actual, status if arg & mask else 0, f"DFS {mask}/{status}/{arg}")
    for flags, mode, code in product(product(range(2), repeat=3), (0, 2, 4), (0, 1)):
        g.vm.mem_write(DATA, data)
        publish_pair(g, flags, mode, code)
    check(g.windows, 564, "additional direct calls and EC windows")


def verify(image_path: Path, history: Path, *, latch=False, reverse=False, finder=False) -> dict:
    image = ee.ensure_ready(image_path)
    captures = ensure_ready(history, image)
    rows = {}
    if finder:
        cases = [("preview60", *case) for case in finder_cases()]
    else:
        cases = [(name, q, r, None, None) for name, q, r in product(CAPTURES, range(2), range(2))]
        cases += [("preview60", q, r, values, None) for values, q, r in product(controls(), range(2), range(2))
                  if values != HISTORICAL]
    if reverse:
        cases.reverse()
    for scratch, observed in product(ee.LAYOUTS[::-1] if reverse else ee.LAYOUTS, (False, True)):
        if finder:
            g = Guest(image, scratch, observed, latch, commands=True, finder=True)
            try:
                check_finder_helpers(g, captures["preview60"], reverse)
            finally:
                g.close()
            g = Guest(image, scratch, observed, False, finder=True, timing=True)
            try:
                g.vm.mem_write(DATA, captures["preview60"])
                captured(g, False)
                check_timing(g, reverse)
            finally:
                g.close()
        for i, (name, quality, rate, values, gates) in enumerate(cases):
            label = f"{name}/{quality}/{rate}"
            if values is not None:
                label += "/" + "-".join(map(str, values))
            if gates:
                label += f"/evf{gates.evf}-high{gates.high}-dfs{gates.mask}.{gates.status}-code{gates.code}"
            g = Guest(image, scratch, observed, latch, commands=True, finder=finder)
            try:
                row = replay(g, captures[name], name != "preview60", quality, rate, values, gates)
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
    result = dict(image_sha256=IMAGE_SHA256, capture_sha256=CAPTURES, cases=len(rows), passes=4,
                  delay_latch=latch, first_stops=Counter(row["first_stop"] for row in rows.values()),
                  final_stops=Counter(row["stop"] for row in rows.values()),
                  windows_per_pass=sum(row["windows"] for row in rows.values()), rows=rows)
    if finder:
        result.update(dfs_calls_per_pass=256, parity_calls_per_pass=260, pair_windows_per_pass=48,
                      timing_windows_per_pass=357,
                      held_candidates=sum(r["key"] != r["candidate"] for r in rows.values()),
                      hints=Counter(r["hint"] for r in rows.values()))
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", nargs="?", type=Path, default=ee.DEFAULT_IMAGE)
    parser.add_argument("--history", type=Path, required=True, help="directory with the three E8146 run60 files")
    parser.add_argument("--reverse", action="store_true", help="reverse fixture and layout order")
    parser.add_argument("--delay-latch", action="store_true", help="use the single E1300008 delay latch")
    parser.add_argument("--finder", action="store_true",
                        help="run the independent E1300018 EVF and high-speed controls on preview60")
    parser.add_argument("--finder-log", type=Path, help="also check a pinned E1300018 v7 trace")
    args = parser.parse_args(argv)
    if args.finder_log and not args.finder:
        parser.error("--finder-log needs --finder")
    try:
        observation = verify_trace(args.finder_log) if args.finder_log else None
        result = verify(args.image, args.history, latch=args.delay_latch, reverse=args.reverse, finder=args.finder)
        if observation:
            result["tcg"] = observation
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
