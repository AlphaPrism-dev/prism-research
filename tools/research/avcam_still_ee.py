"""E1300008. Follow ILCE-6400 display requests into IMX284 and ZAF frame records.

Python orchestrates bounded Cortex-A9 runs in Unicorn. The two profiles use
identical firmware and data, one without CPU observation hooks. Explicit
entry windows do not supply returns for missing OS or hardware services.
"""
from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import asdict, dataclass, replace
import gc
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
from struct import pack

from tools.research._avcam_still_ee_vm import (
    ACTIVE, CANDIDATE, COMMANDS, COPY, CTRL, DEFAULT_IMAGE, DELAY, FLAGS, FRAME, GOT, Guest,
    IMAGE_SHA256, IMAGER, LOGGER, LR, MANAGER, PRIMARY, RETURN, SECONDARY, SENSOR,
    SETTINGS, SP, check, ensure_ready,
)

LAYOUTS = (0x18000000, 0x21000000)
IMAGER_KEYS = (11, 55, 104, 78, 1, 18, 8, 102, 10, 3, 68, 5, 7, 70, 15, 19, 31, 137, 47)
SUB, AUX, TIMING = FRAME + 0x994, FRAME + 0x266C, FRAME + 0x948
CLEAR_FLAG, SET_FLAG, LOCK = 0x635DCF5C, 0x635DCF40, 0x635DCFB4
DELAY_STORE, ZAF_DONE = 0x639F04C6, 0x63924004


@dataclass(frozen=True)
class Case:
    """Inputs at the selected windows. No field describes a measured camera default."""

    resolution: int
    rate: int
    stage: int = 2
    phase: int = 1
    flags: int = 10
    policy: int = 1
    scene: int = 1
    evf: int = 0
    fast: int = 0
    inhibit: int = 0
    force: int = 0
    alternate: int = 0
    prior: int = 0
    override: int = 0
    delay_control: int = 0
    cycle: int = 0
    timing: int = 0
    temperature: int | None = None
    held: int = 0
    index: int = 2
    old_zaf: int = 0

    @property
    def packets(self):
        return self.resolution, self.rate, self.evf, self.fast


def scenarios():
    """Full setting pairs, single-variable controls and matched state interactions."""
    for q, rate in product(range(2), repeat=2):
        root = Case(q, rate)
        yield "reference", root
        sweeps = {
            "stage": range(8), "flags": range(16), "phase": (0,), "policy": (0, 2),
            "scene": (0, 2), "evf": (1,), "fast": (1,), "inhibit": (1,), "force": (1, 4),
            "alternate": (2,), "prior": (1, 2, 4), "override": (1,), "cycle": (1,),
            "timing": (2, 3), "delay_control": (0x8002, 0xC340), "index": (1,), "old_zaf": (1,),
        }
        for field, variants in sweeps.items():
            for value in variants:
                if value != getattr(root, field):
                    yield f"{field}/{value}", replace(root, **{field: value})
        yield "evf-fast", replace(root, evf=1, fast=1)
        for previous, value in ((0, -500), (0, 3999), (0, 4000), (1, 3799), (1, 3800), (1, 3999)):
            yield f"heat/{previous}/{value}", replace(root, held=previous, temperature=value)


@dataclass(frozen=True)
class Prediction:
    stop: int
    rate_read: bool
    hint: int
    mode: int
    heat: int | None = None
    key: int | None = None
    selector: int | None = None
    active: int | None = None
    pending: int | None = None
    delay: int | None = None
    shutter: int | None = None


def predict(c: Case) -> Prediction:
    """Independent expectations for the measured control set, not a camera policy."""
    if any(v not in (0, 1) for v in c.packets):
        raise ValueError("The four command operands must be binary")
    if c.stage not in range(8) or c.flags not in range(16) or c.index not in (1, 2):
        raise ValueError("Unmeasured stage, flag or HS index")
    fast = c.evf and c.fast
    read = bool(c.stage == 2 and c.force != 1 and c.flags & 2 and not c.evf and not c.inhibit)
    hint = 2 if read and not c.rate else 0
    mode = c.force
    if c.stage == 4 or c.force == 1:
        mode = hint = 1
    elif fast:
        mode = hint = 4
    if not c.phase:
        return Prediction(CLEAR_FLAG, read, hint, mode)
    heat = int(c.temperature is not None and c.temperature >= (3800 if c.held else 4000))
    key = 3 if (not c.policy or (c.resolution and not heat)) and not c.override else 1
    selected = 1 if c.flags & 1 or c.scene != 1 else (2 if hint == 2 else 0)
    if mode:
        return Prediction(SET_FLAG, read, hint, mode, heat, key, selected)

    other = 2 if c.prior <= 1 and c.flags & 8 and hint == 2 else c.prior
    unscaled = (c.delay_control & 0x3FFF) if c.delay_control else (757 if key == 1 else 800) + 100
    delay = unscaled * 54
    minimum = 2 if c.delay_control & 0x4000 else 1

    def clamp(value):
        if c.timing in (2, 3) and value < 2:
            value = 2
        if c.cycle and value > 1:
            value = 1
        return max(minimum, value)

    return Prediction(LOCK, read, hint, mode, heat, key, selected, clamp(selected), clamp(other),
                      delay, clamp(selected))


def observe(g: Guest, pc: int, expected: bool = True):
    if g.observed:
        check(bool(g.visits[pc]), expected, f"executed {pc:#x}")


def effect(g: Guest, pc: int, address: int, value: int | None, width=4):
    if g.observed:
        check([e[2:] for e in g.effects if e[:2] == (pc, address)], [(width, value)],
              f"access at {pc:#x} to {address:#x}")


def construct(g: Guest):
    """Run the two original initializer bodies and initialize parameter bank zero."""
    g.run(0x637898C4, RETURN)
    g.run(0x6378D7F0, 0x6378D80C)
    observe(g, 0x6378F4C4)
    check(g.args()[:3], (CTRL, 0x6378D491, 0x6455E7A0), "registration request")
    check((g.reg(4), g.reg(5), g.get(IMAGER)), (GOT, CTRL, 0), "pre-registration frame")
    # Separate tail uses only saved registers and the original stack. The BL
    # to destructor registration is outside both windows. No status is used.
    g.run(0x6378D810, RETURN, resume=True)
    observe(g, 0x63CDDB74)
    check((g.get(IMAGER), g.get(CTRL), g.get(CTRL + 0x280), g.get(SENSOR)),
          (CTRL, 0x644FB4A0, SENSOR, 0x644FB5C8), "IMX284 object graph")
    check((g.get(g.get(CTRL) + 0xEC), g.get(g.get(SENSOR) + 8)),
          (0x63CDE04D, 0x63CDE7AD), "sensor vtable")
    check((g.get(SENSOR + 4), g.get(SENSOR + 8)), (19, 0x63E12F8C), "profile table")
    check(g.read(0x63E12F8C, 76), pack("<19I", *IMAGER_KEYS), "nineteen keys")
    check(g.run(0x63CDE7AC, RETURN, {0: SENSOR, 1: 0, 2: g.base + 0x100}, budget=70000),
          0, "bank initialization")


def request(g: Guest, c: Case, reverse: bool):
    requests = list(zip(COMMANDS, c.packets, strict=True))
    for (_, cmd, entry, _, _, offset), value in reversed(requests) if reverse else requests:
        packet = pack("<HHIB", 5, cmd, 0, value)
        g.vm.mem_write(g.base + 0x20, packet)
        # An opposite value distinguishes a real zero store from an untouched cell.
        g.put(SETTINGS + offset, 1 - value)
        check(g.run(entry, RETURN, {0: g.base + 0x20}, budget=64), 1, f"handler {cmd:#x}")
        check(g.get(SETTINGS + offset), value, "setting readback")
        check(g.read(g.base + 0x20, 9), packet, "packet preserved")
        effect(g, entry + 10, SETTINGS + offset, value)

    g.put(0x644073C0, g.base + 0x4000)
    g.run(0x639220A0, 0x6392237E, {0: g.base + 0x800, 1: 1, 2: 0x5C})
    observe(g, 0x63BE0710)
    observe(g, 0x63D3D11E)
    check(tuple(g.get(PRIMARY + p) for p in (0, 4, 8, 12)), (FRAME, TIMING, SUB, AUX), "primary vector")
    check(g.read(FRAME, 0x948), g.read(SETTINGS, 0x948), "settings snapshot")
    for (_, _, _, _, _, offset), value in requests:
        check(g.get(FRAME + offset), value, f"copied word +{offset:#x}")
    effect(g, 0x63AB80CC, FRAME + 0xAC, c.resolution)
    effect(g, 0x63AB80D4, FRAME + 0xBC, c.rate)


def select(g: Guest, c: Case, p: Prediction):
    """One VD_Pre window through the native IMX284 and DFE decisions, or an earlier event."""
    for address, value in (
        (SUB + 0x684, c.stage), (SUB + 0x685, c.phase), (SUB + 0x688, c.flags),
        (0x6442EC9E, c.policy), (0x6448F9A6, c.inhibit),
    ):
        g.put(address, value, 1)
    for address, value in (
        (0x6431D644, c.scene), (0x6434BAC4, c.override), (AUX + 12, c.alternate),
        (AUX + 0x18, c.prior), (MANAGER + 0x54, c.force), (TIMING + 12, c.cycle),
        (TIMING + 0x14, c.timing),
    ):
        g.put(address, value)
    if c.temperature is not None:
        g.put(0x6441ED84, 40, 1)
        g.put(0x6441ED85, 38, 1)
        g.put(0x644D135B, c.held, 1)
        g.put(0x64590B22, c.temperature & 0xFFFF, 2)
    g.put(FLAGS + 0x14, c.delay_control, 2)
    g.run(0x639277E2, p.stop, {4: GOT, 10: FLAGS})
    observe(g, 0x63927BBA, p.rate_read)
    if p.rate_read:
        effect(g, 0x63927BBA, FRAME + 0xBC, None)
    if c.stage == 2:
        effect(g, 0x63927C7C, FRAME + 0xEB8, p.hint)
    mode, hint = g.get(FRAME + 0x9B0), g.get(FRAME + 0xEB8)
    check((mode, hint), (p.mode, p.hint), "VD_Pre mode and rate hint")
    operands = {LOCK: (17, g.sp - 0x74), SET_FLAG: (26, 0x4000), CLEAR_FLAG: (27, 0xFFFFFFFB)}
    check(g.args(), (*operands[p.stop], 0x6914, 0), "unbound service arguments")
    row = dict(first_stop=hex(p.stop), mode=mode, hint=hint)
    if p.stop == CLEAR_FLAG:
        observe(g, 0x639286D0, False)
        check((g.get(CANDIDATE), g.get(ACTIVE)), (0, 0), "event before selection")
        return row

    for pc in (0x639286D0, 0x638FAC84, 0x638F6B30, 0x638F61A4):
        observe(g, pc)
    observe(g, 0x638F6216, not p.heat)
    if not p.heat:
        effect(g, 0x638F6216, FRAME + 0xAC, None)
    key, selector = g.get(CANDIDATE), g.get(g.sp + 0x430)
    check((key, selector, g.get(0x644D135B, 1)), (p.key, p.selector, p.heat), "candidate")
    if g.observed:
        check(g.visits[0x638FAC84], [(PRIMARY, CANDIDATE, selector, 0)], "caller inputs")
    effect(g, 0x638F66EE, CANDIDATE, key)
    row.update(key=key, selector=selector, heat=g.get(0x644D135B, 1))
    observe(g, 0x639233C2, p.stop == LOCK)
    if p.stop == SET_FLAG:
        check((g.get(ACTIVE), g.get(FRAME + 0xA64)), (0, 0), "no mode update")
        return row
    if g.observed and c.alternate and c.resolution:
        check([args[1] for args in g.visits[0x63CDDBB4]], [0xA8, 3], "unsupported key fallback")
    row.update(profile(g, key))
    return row


def profile(g: Guest, key: int) -> dict:
    """Cross-check the profile that UpdateModeState actually copied against three stock tables."""
    for pc in (0x638A6954, 0x6378D524, 0x638A81E4, 0x637897C8, 0x63CE7290):
        observe(g, pc)
    effect(g, 0x63AB80CC, ACTIVE, key)
    effect(g, 0x639233C2, FRAME + 0xA64, key)
    check(g.read(ACTIVE, 0x5C), g.read(CANDIDATE, 0x5C), "accepted descriptor")
    check((g.get(FRAME + 0xA64), g.get(FRAME + 0xB20)), (key, key), "sensor key")
    index = IMAGER_KEYS.index(key)
    geometry, timing = 0x63E129E8 + index * 0x4C, 0x63E13284 + index * 24
    values = tuple(g.get(FRAME + x) for x in (0xB50, 0xB70, 0xB28, 0xB2C))
    check(values, tuple(g.get(x) for x in (geometry + 28, geometry + 60, timing, timing + 4)),
          "stock width, height, H and V")
    check(values, (1996, 570 if key == 1 else 800, 619, 1940), "selected record")
    for pc, offset, value in ((0x63AB80CC, 0xB20, key), (0x63AB80CC, 0xB28, values[2]),
                              (0x63AB80CC, 0xB2C, values[3]), (0x63AB80D4, 0xB50, values[0]),
                              (0x63AB80D4, 0xB70, values[1])):
        effect(g, pc, FRAME + offset, value)
    check((g.get(SUB + 0x5D1, 1), g.get(SUB + 0x16E, 2)),
          (1, 757 if key == 1 else 800), "delay input")
    check(g.read(FRAME + 0xD78, 0x8C), g.read(FRAME + 0xE04, 0x8C), "DFE records")
    drive = 0x15 if key == 1 else 0x1E
    if g.observed:
        check([args[:2] for args in g.visits[0x637897C8]], [(drive, 0), (drive, 1)], "DFE families")
        check([args[:2] for args in g.visits[0x638A81E4]], [(0x6431D7B4, key)] * 2, "DFE keys")
    check((g.get(0x6431D5AC), g.get(SUB + 0x46E, 1)), (4, 1), "imager classification")
    return dict(index=index, drive=drive, geometry=values[:2], timing=values[2:])


def finish(g: Guest, c: Case, p: Prediction, row: dict, *, command=None):
    """Independent post-event window in the same RAM, with the original selector."""
    target = 0x6376319E if command == 3 else 0x63928D8A
    if not g.latch:
        target = DELAY_STORE
    check(g.get(GOT + 0xA628), 0x6434C3C8, "timing manager")
    g.run(0x639289C4, target, {4: GOT, 5: g.get(GOT + 0xA628), 10: FLAGS},
          stack={0x430: row["selector"]})
    observe(g, 0x6392C2FC, not c.delay_control)
    check(g.get(0x64542A6C) * 54, p.delay, "delay scale")
    if g.observed:
        check([args[0] for args in g.visits[0x63D3D9A6]], [p.delay // 54], "unscaled delay")
    row["delay_destination"] = hex(DELAY)
    if not g.latch:
        check(g.args()[:2], (DELAY, p.delay), "unserved SystemDelay store")
        row.update(stop=hex(target), delay=g.reg(1))
        return
    check(g.latch.events, [p.delay, p.delay], "delay write and readback")
    check(g.get(0x6438D644), p.delay, "delay mirror")
    if target == 0x6376319E:
        check((g.reg(3), g.vm.reg_read(LR)), (0xF3C30000, 0x6379D653), "unserved read")
        row.update(stop=hex(target), delay=g.latch.events[0])
        return
    check(g.get(FRAME + 0xEA8, 1), int(bool(c.delay_control & 0x4000)), "delay minimum flag")
    check(g.get(g.sp + 0x2B8), row["key"], "pending profile")
    check(g.get(FRAME + 0xA64), row["key"], "active profile")
    first, other, shutter = tuple(g.get(FRAME + offset) for offset in (0xA44, 0xA50, 0xED0))
    check((first, other, shutter), (p.active, p.pending, p.shutter), "two selectors and next shutter")
    effect(g, 0x63928AE8, FRAME + 0xA44, first)
    effect(g, 0x63928B74, FRAME + 0xA50, other)
    effect(g, 0x63928C62, FRAME + 0xED0, shutter)
    observe(g, 0x63928B32, bool(c.flags & 8 and c.prior <= 1))
    observe(g, 0x63928B56)
    if g.observed:
        check([args[2] for args in g.visits[0x638FB4E0]], [ACTIVE, g.sp + 0x2B8], "selector sources")
        check(len(g.visits[0x63D3C1FE]), 2, "clamp count")
    row.update(delay=g.latch.events[0], active=first, pending=other, shutter=shutter)
    handoff(g, c, row, command=command)


def handoff(g: Guest, c: Case, row: dict, *, command=None):
    """Use both native HS descriptor paths and check the ZAF arithmetic and diagnostic."""
    check(g.get(FRAME + 0x3270, 1), 1, "HS request")
    notification = 0x63926C90 if command is None else 0x635DD4BC
    g.run(0x63926ADA, notification, {4: c.index, 5: GOT, 6: 0x6442EC68})
    if command is None:
        check(g.args()[:2], (0x6434CD7C, g.sp + 0x4C), "notification boundary")
    else:
        check(g.args(), (0x8F013A, g.sp - 0x14, 0x40, 0), "unserved HS report")
        check((g.reg(4), g.vm.reg_read(LR)), (0, 0x638E8C53), "report slot and caller")
        check(g.get(0x6433064E, 2) >> 8, command, "HS report command")
        row["hs_stop"] = hex(notification)
    # New window after the notification, no dispatch or completion supplied.
    copied = c.index == 2
    g.run(0x63926C94, 0x63926CB2 if copied else 0x63926F16, {4: c.index}, budget=16000)
    source = COPY if copied else FRAME
    observe(g, 0x63D3D7BE, copied)
    observe(g, 0x63D3D11E, copied)
    if copied:
        effect(g, 0x63D3D4D4, FRAME + 0xED0, None)
        effect(g, 0x63D3D4D8, COPY + 0xED0, row["shutter"])
    else:
        # 0x63926f12 redirects just the +0x24 slot to a private 772-byte
        # subrecord after copying all 47 primary pointers.
        check(g.read(COPY + 0x3268, 0x304), g.read(FRAME + 0x3268, 0x304), "HS subrecord")
        pointers = bytearray(g.read(PRIMARY, 0xBC))
        pointers[0x24:0x28] = pack("<I", COPY + 0x3268)
        check(g.read(SECONDARY, 0xBC), bytes(pointers), "HS pointer copy")
    sub = g.get(SECONDARY + 8)
    check((g.get(SECONDARY), sub), (source, source + 0x994), "HS view")
    check(tuple(g.get(sub + offset, width) for offset, width in (
        (0x46E, 1), (0x548, 1), (0xA8, 4), (0x53C, 4), (0x174, 2), (0x21A, 1))),
        (1, 1, 1, row["shutter"], 1, 1), "ZAF inputs")
    args = {4: SECONDARY, 5: GOT, 6: 0x6442EC68, 7: FLAGS}
    g.run(0x63923EE6, 0x63923F5C, args)
    effect(g, 0x63923F36, source + 0xED0, None)
    check((g.reg(0), g.reg(1), g.get(g.sp + 0xA4)),
          (g.sp + 0x9C, g.sp + 0x11C, row["shutter"]), "pre-service shutter")
    # The arithmetic branch starts after the external handoff. Its old SVD
    # value is a separate control, never a fabricated service result.
    old = g.get(SECONDARY + 0x28) + 0x20
    check(g.get(old, 2), 0, "initial comparison field")
    if c.old_zaf:
        g.put(old, c.old_zaf, 2)
    result = g.run(0x63923F72, 0x63923FCE, args)
    effect(g, 0x63923F82, source + 0xED0, None)
    effect(g, 0x63923F96, source + 0xED0, None)
    observe(g, 0x63923FA4)
    check(result, row["shutter"] - 1, "ZAF value")
    diagnostic = result != c.old_zaf
    target = LOGGER if diagnostic else ZAF_DONE
    g.run(0x63923FCE, target, resume=True, budget=32)
    if diagnostic:
        check(g.args(), (0x63F17D14, 1, row["shutter"], c.old_zaf), "shut(now)/shut(next)")
        check((g.get(g.sp), g.vm.reg_read(LR)), (result, 0x63923FF1), "SVD diagnostic")
    row.update(zaf=result, stop=hex(target))


def replay(image: bytes, scratch: int, observed: bool, latch: bool, c: Case, reverse=False) -> dict:
    expected = predict(c)
    g = Guest(image, scratch, observed, latch)
    try:
        construct(g)
        request(g, c, reverse)
        row = select(g, c, expected)
        row["stop"] = row["first_stop"]
        if expected.stop == LOCK:
            finish(g, c, expected, row)
        row["windows"] = g.windows
        return row
    finally:
        g.close()


def verify(path: Path, *, latch: bool = False, reverse: bool = False) -> dict:
    image = ensure_ready(path)
    cases = list(scenarios())
    rows = {}
    for i, (name, case) in enumerate(reversed(cases) if reverse else cases):
        label = f"{name}/{case.resolution}/{case.rate}"
        if label in rows:
            raise ValueError(f"Duplicate case {label}")
        try:
            for base, observed in product(reversed(LAYOUTS) if reverse else LAYOUTS, (False, True)):
                row = replay(image, base, observed, latch, case, reverse=reverse)
                if label in rows:
                    check(row, rows[label], "layout or observer changed the result")
                rows[label] = row
        except ValueError as error:
            raise ValueError(f"{label} at {base:#x} observed={observed} {error}") from error
        if not i % 8:
            gc.collect()
    check(sha256(path.read_bytes()).hexdigest(), IMAGE_SHA256, "source after verification")
    return dict(image_sha256=IMAGE_SHA256, delay_latch=latch, layouts=LAYOUTS, passes=4, cases=len(rows),
                first_stops=Counter(row["first_stop"] for row in rows.values()),
                final_stops=Counter(row["stop"] for row in rows.values()),
                windows_per_pass=sum(row["windows"] for row in rows.values()),
                controls={label: asdict(c) for label, c in cases if not c.rate and not c.resolution},
                rows=rows)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", nargs="?", type=Path, default=DEFAULT_IMAGE)
    parser.add_argument("--delay-latch", action="store_true",
                        help="allow one 32-bit guest SystemDelay store and readback in a private VM")
    parser.add_argument("--reverse", action="store_true", help="reverse cases, layouts and command order")
    args = parser.parse_args(argv)
    try:
        result = verify(args.image, latch=args.delay_latch, reverse=args.reverse)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
