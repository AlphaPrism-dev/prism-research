"""E1300014. Check the original frame handler, timer callback and event-buffer handoff.

Python supplies explicit peripheral observations to the existing Unicorn
harness. All event payloads, ring links and wait results come from the guest.
"""
from __future__ import annotations

from dataclasses import dataclass

from tools.research._avcam_ec_kernel import (
    ADC_CACHE, ADC_HANDLE, ADC_QUEUE, CLOCK_SPAN, FLAGS, FRAME, MAIL, QUEUE_EC, QUEUE_MAIN,
    SEM, SERVICE_RETURNS, TAIL, TIMER, TIMING, Machine, check, stock,
)
from tools.research._avcam_ec_ports import ALARM, CLOCK, GPIO, PAIR, STATUS, Pins

FLAG20, FLAG26 = 0x645069E8, 0x64506AA8
SEM23 = 0x64505FA8
MAIN = 0x20
EC = 0x44
RING = {MAIN: 0x644526F4, EC: 0x64457E40}
CAPACITY = {MAIN: 320, EC: 252}
COUNTERS = {"preview60": (0x136, 0xA19B19), "rec60a": (0x2E8, 0x1856306), "rec60b": (0x372, 0x1CDBE72)}
SLOT = 0x63D1010F
POST, NORMAL = 0x6392542D, 0x639253E1
WORKER = 0x63921AD5
SEND, RECEIVE = 0x635DD026, 0x635DD042


def services(g: Machine, expected: dict[int, list[int]]) -> None:
    """Check completeness, original statuses and all bounded timer observations."""
    for pc in SERVICE_RETURNS:
        values = expected.get(pc, [])
        check(g.kernel.hits[pc], len(values), f"return count at {pc:#x}")
        if g.observed:
            check(g.visit(pc), values, f"service result at {pc:#x}")
    timer = dict(address=stock.COUNTER_ADDRESS, width=4, value=g.word(stock.COUNTER_ADDRESS), pc=0x6012571C)
    check(g.kernel.clock_reads, [timer] * len(expected.get(0x635DD432, [])), "separate utimer reads")


def logs(g: Machine, messages: list[tuple[int, int]]) -> dict[int, list[int]]:
    check(g.kernel.hits[0x6393FF0C], len(messages), "diagnostic count")
    if g.observed:
        check([(args[0], args[-1]) for args in g.calls.get(0x6393FF0C, [])], messages, "diagnostics")
    # Each observed diagnostic produces two native UIPC records.
    return {pc: [0] * (2 * len(messages)) for pc in (0x635DD4BE, 0x635DD432, 0x635DD3FA)}


def register(g: Machine):
    """Run the three complete creation loops, including the original BLX veneers."""
    g.run(0x635DCB22, end=0x635DCB82, limit=40000)
    services(g, {0x635DCE7C: [0] * 50, 0x635DCF0A: [0] * 36, 0x635DCFEE: [0] * 76})
    for base, stride, count, label in ((SEM, 36, 50, "CRE_SEM"), (FLAGS, 32, 36, "CRE_FLG"),
                                      (MAIL, 72, 76, "CRE_MBF")):
        ids = {g.word(base + i * stride) for i in range(count)}
        check(len(ids), count, f"unique {label} IDs")
        check(g.kernel.hits[g.kernel.symbols[label]], count, f"{label} calls")
    check([g.word(p - 16) for p in (SEM23, FLAG20, FLAG26)], [23, 20, 26], "selected static IDs")
    check(g.word(SEM23), 1, "available settings semaphore")
    check(g.kernel.words(QUEUE_MAIN + 0x14, 2), [0x42, MAIN], "frame task")
    check(g.kernel.words(QUEUE_EC + 0x14, 2), [0x7B, EC], "EC task")
    check(g.word(0x6453964C), 1, "dedicated routing selector")


def register_adc(g: Machine):
    """Run the updater's initialization call through registration, before the next peripheral."""
    check(g.word(ADC_CACHE + 4, 2), 0xFFFF, "captured ADC unit zero, channel two")
    check((g.word(0x642FF3B4), g.word(0x642FF3A8)), (0, 2), "captured ADC selectors")
    result = g.run(0x635DDB2E, end=0x63A59A1E, limit=6000)
    services(g, {0x635DD38A: [0] * 4, 0x635DD4A2: [0]})
    check(result["r0"], 0, "ADC registration")
    check(g.kernel.read(ADC_CACHE, 48), b"\xff" * 48, "original ADC cache initialization")
    handle = g.word(ADC_HANDLE)
    check(stock.POOL <= handle <= stock.POOL + stock.POOL_SIZE - 28, True, "registered ADC handle")
    check(g.word(handle + 8), g.kernel.uipc["__default_cb"], "UIPC callback")
    check(g.kernel.words(handle + 20, 2), [0x63A59709, 0], "registered ADC function and context")
    if g.observed:
        check(g.calls[0x635DD490][0][:4], (ADC_QUEUE, ADC_HANDLE, 0x63A59709, 0), "registration call")


def packet(frame: int) -> list[int]:
    """Expected seven words after the guest's separate MBF link word."""
    return [0x63CFDB61, 0, WORKER, 0, 0, frame, 0]


def buffer(g: Machine, identifier: int, queued: int, sent: int):
    address = {MAIN: 0x645050B0, EC: 0x64505A88}[identifier]
    record = g.kernel.words(address, 18)
    base = RING[identifier]
    expected = (identifier, CAPACITY[identifier], base, base + 32 * sent,
                base + 32 * (sent - queued) if queued else 0, CAPACITY[identifier] - 32 * queued)
    check(tuple(record[i] for i in (0, 5, 6, 13, 14, 17)), expected, f"MBF {identifier} cursors")
    for i in range(sent - queued, sent):
        check(g.word(base + i * 32), base + (i + 1) * 32 if i + 1 < sent else 0, "queued link")


def alarm(tick: int, phase: int, timing: int) -> list[int]:
    if phase not in (POST, NORMAL):
        raise ValueError("Unexpected timer destination")
    return [0, (tick + timing) & 0xFFFFFFFF, SLOT, 0, phase, 0, 0]


@dataclass(frozen=True)
class Schedule:
    prior: tuple[int, ...]
    armed: tuple[int, ...]
    next_tick: int
    original_flags: int


def timing(column: int) -> tuple[int, int, int]:
    """Values at timing +0x28, +0x2c and +0x30 under the observed four-way division."""
    if column not in (0, 1, 2):
        raise ValueError("Unmeasured timing column")
    total = (0x8257, 0x9C40, 0xA2EC)[column]
    return total, total // 4, total // 8


def arm(g: Machine, name: str, pins: Pins, column: int = 0, *, captured_ec=False) -> Schedule:
    """Rebuild the callback and time from the stock handler, with the old payload poisoned."""
    check((g.frame, g.tick), COUNTERS[name], "frame and clock input")
    check(g.word(CLOCK_SPAN), 17000, "captured post span")
    before = tuple(g.kernel.words(TIMER, 7))
    original = g.word(FLAG26)
    g.vm.mem_write(TIMER + 4, b"\xA7" * 24)
    g.run(0x63924A38, g.tick, limit=30000)
    messages = [] if name == "rec60a" else [(0x63F17F7C, 0x63924C25)]
    services(g, {**logs(g, messages), SEND: [0] * 5, 0x635DD3A6: [0], 0x635DD3C2: [0], 0x635DCF5E: [0]})
    check(g.word(FLAG26), original & ~0x6000, "arm clears two event bits")
    check(g.word(TIMING + 12), pins.field_bits & 1, "field bit")
    check(g.kernel.hits[0x63925054], 1, "dedicated timer route")
    buffer(g, MAIN, 5, 5)
    # Both REC snapshots retain a 32-byte cursor advance in the empty
    # EC buffer. Only the captured-waiter control keeps this record.
    buffer(g, EC, 0, int(captured_ec and name != "preview60"))
    check([g.word(RING[MAIN] + i * 32 + 12) for i in range(5)],
          [0x6392527D, 0x63927135, 0x63926105, 0x63922A51, 0x63929CC5], "main callbacks")
    check(g.word(RING[MAIN] + 32 + 24), g.frame, "published VD_Pre frame number")
    check(g.word(0x6442EC68 + 0x28, 1), 60, "EC interval byte")
    armed = alarm(g.tick, POST, 200 * 60)
    check(g.kernel.words(TIMER, 7), armed, "timer 0 payload")
    writes = [(addr, value) for _, op, addr, _, value in g.ports.events if op == "W" and addr >= ALARM]
    total, span, half_span = timing(column)
    check(g.kernel.words(TIMING + 0x28, 3), [total, span, half_span], "period and subdivisions")
    expected = [(1, half_span, 1), (2, half_span, 32), (3, half_span + 2, 1024),
                (5, 15000, 1), (0, 12000, 1)]
    check(writes, [item for slot, delta, mask in expected for item in
                   ((ALARM + 8 * slot + 4, g.tick + delta), (ALARM + 8 * slot, mask))], "timer stores")
    check(g.word(FRAME + 0x3268, 1), 4, "next timing multiplier input")
    # The producer's recorded branch uses tuning +0x14/15 or +0x19.
    offset = 0x15 - (pins.field_bits & 1) if name == "preview60" else 0x19
    delay = g.word(0x6442EC68 + offset, 1)
    check(delay, 38 if name == "preview60" else 24, "rearm delay")
    return Schedule(before, tuple(armed), 3 * span - 200 * delay, original)


def dispatch(g: Machine, schedule: Schedule, name: str, pending: int):
    """Deliver a status word, allowing the slot dispatcher to choose the next callback."""
    g.run(0x637635BC, limit=4000)
    check(g.ports.events[0][1:], ("R", STATUS, 4, pending), "interrupt status")
    if not pending & 1:
        check(len(g.ports.events), 1, "no pending slot zero")
        check(g.kernel.hits[POST - 1], 0, "missing event callback")
        services(g, {})
        buffer(g, EC, 0, 0)
        check(tuple(g.kernel.words(TIMER, 7)), schedule.armed, "unchanged alarm")
        return
    services(g, {SEND: [0]})
    check(g.kernel.hits[POST - 1], 1, "timer callback")
    check(g.kernel.hits[0x63921AD4], 0, "worker not executed during delivery")
    after = alarm(g.tick, NORMAL, schedule.next_tick)
    check(g.kernel.words(TIMER, 7), after, "rearmed slot")
    check([(addr, val) for _, _, addr, _, val in g.ports.events[1:]],
          [(ALARM, 0), (CLOCK + 0xFC, 1), (ALARM + 4, after[1]), (ALARM, 1)], "disable, ack and rearm")
    check(schedule.prior, tuple(after) if name == "rec60a" else schedule.armed, "saved timer bytes")
    buffer(g, EC, 1, 1)
    check(g.kernel.words(RING[EC] + 4, 7), packet(g.frame), "EC packet")
    if g.observed:
        check(g.visit(0x635DD014), [EC], "EC sender")
        check(g.visit(0x6392542C), [schedule.armed[1]], "alarm argument")


def post(g: Machine, pins: Pins, tail: int, registered: bool):
    """One original event-loop iteration, ending after its EC callback returned."""
    flags20, flags26 = g.word(FLAG20), g.word(FLAG26)
    slot = g.word(0x6448BC06, 1)
    check(slot in (0, 3), True, "ADC history index")
    selected = 0x644155B4 + 4 * slot
    g.run(0x6394002C, QUEUE_EC, end=0x63940076)
    services(g, {RECEIVE: [28], 0x635DCF5E: [0], 0x635DD7D6: [0, 0], 0x635DCF9A: [0],
                 0x635DD44E: [0xFFFFFC02] * 4, 0x635DD432: [0], 0x635DD4BE: [0],
                 0x635DD416: [0 if registered else 0xFFFFFC04], 0x635DD4DA: [0], 0x635DCF42: [0, 0]})
    buffer(g, EC, 0, 1)
    for pc in (0x63CFDB60, 0x63921AD4, 0x63B8C6E4, 0x63B8D234, 0x63B8D4C8, 0x63B9DC38):
        check(g.kernel.hits[pc], 1, f"EC call {pc:#x}")
    check((g.word(FLAG20), g.word(FLAG26)), (flags20 | 4, flags26 | 0x200), "post event bits")
    check(g.kernel.hits[0x63A59708], int(registered), "ADC handler dispatch")
    reply = 0xFFFF if registered else tail
    check(g.word(0x6448BC06, 1), slot + 1, "ADC history advance")
    for cell in (TAIL, 0x642FDEB4, 0x642FDF5A, 0x644155D2, selected):
        check(g.word(cell, 2), reply, f"ADC result at {cell:#x}")
    if g.observed:
        check(g.visit(0x635DD030), [EC], "EC receive ID")
        check(g.visit(0x63921AD4), [g.frame], "published frame argument")
        check([args[:2] for args in g.calls[0x635DD404]], [(ADC_QUEUE, TAIL - 6)], "original sync request")
        wanted = [(0x6386419C, TAIL - 6, 4, 0xFFF0), (0x638641A4, TAIL - 2, 1, 0),
                  (0x638641AC, TAIL - 1, 1, 2)]
        if registered:
            wanted += [(0x63A59708, TAIL - 6, 4, None), (0x63A596A8, TAIL - 2, 1, None),
                       (0x63A596B0, TAIL - 1, 1, None), (0x63A596C8, ADC_CACHE + 4, 2, None),
                       (0x63A596CC, TAIL, 2, reply)]
        wanted.append((0x638641B2, TAIL, 2, None))
        check([e for e in g.accesses if TAIL - 6 <= e[1] < TAIL + 2 or e[1] == ADC_CACHE + 4],
              wanted, "ordered request, reply and client load")
        for pc, dest in ((0x63864888, 0x644155D2), (0x63864892, selected), (0x63864898, 0x642FDF5A)):
            check((pc, dest, 2, reply) in g.accesses, True, f"ADC destination {dest:#x}")
    gpio = [(a, v) for _, _, a, _, v in g.ports.events if GPIO <= a < GPIO + 0x100]
    source = GPIO + (0x40 if pins.gpio_direction & 16 else 0x10)
    check(gpio, [(GPIO, pins.gpio_direction), (source, pins.gpio_level)] * 5, "GPIO selection")
    check([(a, v) for _, _, a, _, v in g.ports.events[-2:]],
          [(PAIR + 4, 0x1000100), (PAIR + 8, 0x1000100)], "paired transfer words")
