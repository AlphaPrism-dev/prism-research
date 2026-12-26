"""E1300018. Python binds the finder timing controls to the existing Unicorn guest."""
from __future__ import annotations

from itertools import product
from struct import pack_into

from tools.research._avcam_still_ee_vm import FRAME, RETURN, Guest, check
from tools.research.avcam_still_ee import observe

TIMING = FRAME + 0x948
PENDING = 0x6433F504
ACTIVE = 0x6433F500
REMAINING = 0x6433F4F4
SECONDARY = 0x644935B3
MASK = (1 << 24) - 1
MODES = (0, 1, 2, 4, 5)
STAMPS = (0, 1, 682, MASK - 2, MASK, MASK + 1, 0xFFFFFFFF)


def deadline(number: int, field: int, mode: int, extra: int) -> int:
    """Local equation for the branch without the separate mode 3 call."""
    if not 0 <= number <= 0xFFFFFFFF or mode not in MODES or field not in (0, 1) or extra not in (0, 1):
        raise ValueError("Unsupported transition deadline input")
    delta = (field != 1) + 4 * (mode == 2)
    return (number + 1 + delta + (7 if extra else 1)) & MASK


def enabled_tuple(mode: int, other: int, previous: tuple[int, int, int]):
    """For +0x3b5 = +0x246 = 0. A cleared enable can leave a stale pair."""
    if mode not in (*range(7), 0xFFFF) or other not in (0, 1):
        raise ValueError("Unsupported EC timing state")
    if mode == 4:
        return (2 if other else 3), 0, 1, 1
    if mode == 5:
        return 5, 0, 2, 1
    return (*previous, 0)


def check_deadlines(g: Guest, reverse: bool):
    rows = list(product(STAMPS, range(2), MODES, range(2)))
    for n, field, mode, extra in reversed(rows) if reverse else rows:
        actual = g.run(0x63C12EDA, RETURN, {0: 0x64191F54, 1: n, 2: field, 3: mode},
                       stack={0: extra}, budget=64)
        check(actual, deadline(n, field, mode, extra), "24-bit deadline")
        observe(g, 0x63C12F16)
    # Mode 3 leaves the tested arithmetic path and calls a different helper.
    g.run(0x63C12EDA, 0x63D73C86, {0: 0x64191F54, 1: 682, 2: 0, 3: 3}, stack={0: 0}, budget=32)
    check((g.reg(0), g.get(g.reg(0)), g.reg(4)), (g.sp - 20, 1, 682), "mode 3 boundary")


def check_enable(g: Guest):
    address = g.base + 0x1000
    previous = g.poison, 0x9898, 0x8787
    for mode, other in product((*range(7), 0xFFFF), range(2)):
        state = bytearray(1024)
        state[0xAA], state[0x204] = previous[0], other
        pack_into("<IIB", state, 0xB0, *previous[1:], 0xFF)
        pack_into("<I", state, 0x224, mode)
        g.vm.mem_write(address, bytes(state))
        g.run(0x63B98B90, RETURN, {0: address}, budget=128)
        tag, a, b, enabled = enabled_tuple(mode, other, previous)
        state[0xAA] = tag
        pack_into("<IIB", state, 0xB0, a, b, enabled)
        check(g.read(address, 1024), bytes(state), "EC timing object")
        observe(g, 0x63B98EAE)


def check_countdown(g: Guest):
    """The post window reads supplied status. The tick window consumes its actual RAM writes."""
    for old, new in ((4, 0), (0, 4)):
        for start in (682, MASK - 1):
            for gap in range(7):
                g.put(REMAINING - 4, start)
                g.put(ACTIVE, old)
                g.put(PENDING, new)
                g.put(SECONDARY, 0, 1)
                g.put(SECONDARY + 1, 0, 1)
                g.run(0x638F5208, 0x638F5278, {6: SECONDARY, 7: PENDING},
                      stack={12: (start + gap) & MASK, 24: new, 28: old}, budget=64)
                check(g.get(REMAINING), gap, "computed delay")
                observe(g, 0x638F526C)
                for step in range(1, 7):
                    g.run(0x638F539C, 0x638F53FE, {4: TIMING}, budget=96)
                    left = max(0, gap - step)
                    applied = old if left else new
                    check((g.get(REMAINING), g.get(ACTIVE), g.get(PENDING),
                           g.get(TIMING + 0x44), g.get(TIMING + 0x14), g.get(TIMING + 0x38)),
                          (left, applied, new) * 2, "delay and both timing rows")
                    observe(g, 0x638F53BC, left == 0)
    # Stop before the external diagnostic in both sentinel paths. The
    # following independent tick must hold the old mode for a negative count.
    for sentinel, stored, event in ((0xFFFF0000, 0xFFFFFFFF, 0x2016), (0xFFFFFFFF, 0xFFFFFFFE, 0x2047)):
        g.put(ACTIVE, 0)
        g.put(PENDING, 4)
        g.run(0x638F5208, 0x63D403E0, {6: SECONDARY, 7: PENDING},
              stack={12: sentinel, 24: 4, 28: 0}, budget=32)
        check((g.get(REMAINING), g.args()[:2]), (stored, (4, event)), "sentinel diagnostic")
        g.run(0x638F539C, 0x638F53FE, {4: TIMING}, budget=96)
        check((g.get(TIMING + 0x44), g.get(TIMING + 0x14), g.get(TIMING + 0x38)),
              (stored, 0, 4), "negative delay")
        observe(g, 0x638F53BC, False)


def check_timing(g: Guest, reverse: bool):
    check_deadlines(g, reverse)
    check_enable(g)
    check_countdown(g)
    check(g.windows, 140 + 1 + 16 + 28 * 7 + 4, "timing windows")
