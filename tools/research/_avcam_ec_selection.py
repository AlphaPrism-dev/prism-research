"""E1300015. Python checks of the EC inputs and the linked frame-selection worker."""
from __future__ import annotations

from dataclasses import dataclass
from struct import pack

from tools.research._avcam_ec_events import (
    FLAG26, MAIN, RECEIVE, SEM23, SEND, buffer, logs, services,
)
from tools.research._avcam_ec_kernel import (
    AUX, FRAME, QUEUE_MAIN, SETTINGS, SOURCE, TIMING, Machine, check, stock,
)
from tools.research._avcam_ec_ports import CLOCK, DISABLED, LATCH
from tools.research.avcam_ec_counts import Thresholds

RECORDS = (0x204, 0x20C, 0x284, 0x28C)
AUX_FIELDS = (4, 0x10, 0x14, 0x18, 0x1C, 0x20)
OUTPUTS = (0xA44, 0xA50, 0xED0)
DELAY_WORDS = {1: 0xB4C6, 3: 0xBDD8, 5: 0x12168}


@dataclass(frozen=True)
class Request:
    recording: bool
    quality: int
    rate: int
    field: int
    delivered: bool = True
    column: int = 0

    def __post_init__(self):
        if any(value not in (0, 1) for value in (self.quality, self.rate, self.field)):
            raise ValueError("Only paired quality, rate and field inputs are measured")
        if self.column not in (0, 1, 2):
            raise ValueError("Invalid EC column")

    @property
    def key(self):
        return 5 if self.recording else 3 if self.quality else 1

    @property
    def hint(self):
        return 0 if self.recording or self.rate else 2

    @property
    def prior(self):
        return 2 if self.recording else 4

    @property
    def sends(self):
        destinations = [0x22] if self.delivered and not self.recording else []
        if not self.field or self.key == 1:
            destinations.extend((0x42, 0x22))
        return destinations


def auxiliary(table: Thresholds, recording: bool, words: tuple[int, ...], column=0) -> tuple[int, ...]:
    """Translate the two equality tests on timing +0x18. Secondary codes are tested separately."""
    if len(words) != 4 or any(not 0xFE8 <= word <= 0x15E8 for word in words):
        raise ValueError("Outside the ordinary EC frame experiment")
    if column not in (0, 1, 2):
        raise ValueError("Invalid EC column")
    active, pending, floor, other = (table.count(v, int(column == 1), int(column == 2))[0] for v in words)
    return active, 0, floor, active if recording else pending, 0, other


def rounded(count: int) -> int:
    if not 1 <= count <= 64:
        raise ValueError("Expected an ordinary EC count")
    return 1 if count == 1 else (count + 1) & ~1


def predict(request: Request, values: tuple[int, ...]) -> tuple[int, int, int]:
    active, code, minimum, pending, pending_code, _ = values
    if code or pending_code or not 1 <= minimum <= 64:
        raise ValueError("Unexpected secondary code or floor")
    current = rounded(max(active, request.hint))
    base = request.prior if request.field else current
    return current, rounded(pending), rounded(max(minimum, min(base, 2)))


def stores(g: Machine, addresses: tuple[int, ...]):
    return [(pc, va, width, value) for pc, va, width, value in g.accesses
            if value is not None and any(va < a + 4 and va + width > a for a in addresses)]


def check_producer(g: Machine, request: Request, words: tuple[int, ...], values: tuple[int, ...]):
    check(tuple(g.word(AUX + d) for d in AUX_FIELDS), values, "six EC output words")
    check(g.kernel.hits[0x63DB5676], 4, "conversions during post")
    check(g.kernel.hits[0x63B9F358], int(request.recording), "pending source selection")
    check((g.kernel.hits[0x63B9DD2E], g.kernel.hits[0x63B9DD32]),
          (int(values[5] == 1), int(values[5] > 1)), "conditional second floor writer")
    check(g.kernel.hits[0x63B9DD42], 1, "first load after the conditional pair")
    check(g.kernel.words(0x6416FAB0, 2), [values[2], values[5]], "two independent floor copies")
    if not g.observed:
        return
    for pc, offset in ((0x63B9DD42, 0x14), (0x63B9DD4E, 0x20)):
        check((pc, AUX + offset, 4, None) in g.accesses, True, "floor readback")
    for pc, offset in zip((0x63B79D6A, 0x63B79D6A, 0x63AB8214, 0x63AB8214), RECORDS, strict=True):
        check((pc, SOURCE + offset, 4, None) in g.accesses, True, f"source +{offset:#x}")
    flags = (int(request.column == 1), int(request.column == 2))
    check([args[:3] for args in g.calls[0x63DB5676]],
          [(words[i], *flags) for i in (0, 2, 3, 1)], "four scalar inputs and flags")
    cells = (0x643EBE98, 0x643EBEE4, 0x643EBEE8, AUX + 4, AUX + 0x14, AUX + 0x18)
    expected = [(pc, va, 4, values[i]) for pc, va, i in zip(
        (0x63DB5748, 0x63DB5748, 0x63DB5748, 0x63B9DCBC, 0x63B9DD24, 0x63B9F3D4),
        cells, (0, 2, 5, 0, 2, 3), strict=True)]
    check(stores(g, cells), expected, "intermediate and published inputs")


def commands(g: Machine, request: Request):
    # Independent dispatch at the two original command entries. No host
    # delivery to an IPC service or replacement of a receiver is implied.
    address = stock.STACK + 0x480
    for pc, command, byte, offset in ((0x63BDE580, 0x4033, request.quality, 0xAC),
                                      (0x63BDC3F0, 0x40E1, request.rate, 0xBC)):
        g.vm.mem_write(address, pack("<HHIB", 5, command, 0, byte))
        check(g.run(pc, address, limit=128)["r0"], 1, "original command return")
        check(g.word(SETTINGS + offset), byte, "command result")


def consume(g: Machine, request: Request, values: tuple[int, ...]) -> dict:
    """Process the first queued event and the measured prefix of the second, in FIFO order."""
    commands(g, request)
    g.run(0x6394002C, QUEUE_MAIN, end=0x63940076, limit=8000)
    services(g, {RECEIVE: [28], SEND: [0] * 3})
    check(g.kernel.hits[0x6392527C], 1, "first frame callback")
    check(g.ports.events, [(0x6376319E, "R", CLOCK + 0xE0, 4, g.ports.values[CLOCK + 0xE0])],
          "first frame callback counter read")
    buffer(g, MAIN, 4, 5)
    before = g.word(FLAG26)
    g.run(0x6394002C, QUEUE_MAIN, end=0x63928D8A, limit=60000)
    messages = [] if request.field else [(0x63F18526, 0x639287F7)]
    spin = int(0x42 in request.sends)
    services(g, {**logs(g, messages), RECEIVE: [28], 0x635DCF5E: [0] * (3 + int(request.recording)),
                 0x635DD7D6: [0], 0x635DCF7E: [0xFFFFFFCE] * 2, SEND: [0] * len(request.sends),
                 0x635DCED2: [0], 0x635DCEB6: [0], 0x635DCF42: [0, 0],
                 0x635DCFB6: [0] * spin, 0x635DCFD2: [0] * spin})
    buffer(g, MAIN, 3, 5)
    check(g.word(SEM23), 1, "balanced settings semaphore")
    check(g.word(FLAG26), (before & ~0x50) | 0x4000, "frame event flags")
    check((g.word(FRAME + 0xAC), g.word(FRAME + 0xBC)), (request.quality, request.rate), "frame settings")
    check(g.word(TIMING + 0xC), request.field, "field bit")
    check(g.word(FRAME + 0xECD, 1), 1 - request.field, "new versus prior selector")
    check(g.word(FRAME + 0xA24), request.prior, "previous count")
    check((g.word(FRAME + 0xED8) + request.field) & 1, 0, "phase parity")
    check(g.word(FRAME + 0xEB8), request.hint, "rate hint")
    check(g.word(FRAME + 0xA64), request.key, "active sensor key")
    height = g.word(FRAME + 0xB70)
    check(height, {1: 570, 3: 800, 5: 1122}[request.key], "selected height")
    output = tuple(g.word(FRAME + off) for off in OUTPUTS)
    check(output, predict(request, values), "active, pending and next counts")
    for pc in (0x63927134, 0x63BE071C, 0x63BE072A, 0x63928C30, 0x63928C62):
        check(g.kernel.hits[pc], 1, f"frame caller {pc:#x}")
    check(g.kernel.hits[0x63927BBA], int(not request.recording), "still-rate read")
    check(g.kernel.hits[0x63928BDE], request.field, "previous count branch")
    check(g.kernel.hits[0x63928BD8], 1 - request.field, "new count branch")
    delay = DELAY_WORDS[request.key]
    ports = [(0x60123670, "R", DISABLED, 4, 0)]
    if not request.field:
        ports.extend(((0x639F04C6, "W", LATCH, 4, delay), (0x639F04CC, "R", LATCH, 4, delay)))
    check(g.ports.events, ports, "monitor configuration and delay latch")
    if g.observed:
        check(g.visit(0x63927134), [g.frame], "second frame callback")
        check(g.visit(0x635DD014), request.sends, "outgoing event destinations")
        check(stores(g, (SEM23,)), [(0x606A1B78, SEM23, 4, 0), (0x606A1B0C, SEM23, 4, 1)],
              "semaphore take and release")
        addresses = tuple(FRAME + off for off in OUTPUTS)
        check(stores(g, addresses), [(pc, addr, 4, v) for pc, addr, v in
              zip((0x63928AE8, 0x63928B74, 0x63928C62), addresses, output, strict=True)],
              "all three frame stores")
        for pc, addr in ((0x638FADCA, AUX + 4), (0x63928B14, AUX + 0x18), (0x63928C30, AUX + 0x14)):
            check((pc, addr, 4, None) in g.accesses, True, f"selector input at {pc:#x}")
    return dict(key=request.key, height=height, hint=request.hint, counts=output,
                phase_word=g.word(FRAME + 0xED8), delay=None if request.field else delay)
