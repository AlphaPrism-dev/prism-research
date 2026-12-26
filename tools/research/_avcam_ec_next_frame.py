"""E1300016. Schedule original EC work from a paused frame using the Python Unicorn harness.

The schedule takes a Cut, never an Expected. Only the comparison below
uses the TCG operands observed after the pause.
"""
from __future__ import annotations

from collections import Counter
from hashlib import sha256
import gc
import json
from pathlib import Path
from struct import unpack_from

import unicorn as uc
from unicorn import arm_const as arm

from tools.research import _avcam_ec_events as e, _avcam_ec_witness as logs
from tools.research._avcam_ec_kernel import (
    AUX, CLOCK_SPAN, DATA, FRAME, GOT, ORIL_BASE, QUEUE_EC, QUEUE_MAIN, SOURCE, TIMER, TIMING,
    check, stock,
)
from tools.research._avcam_ec_next_machine import EXIT, RECEIVE, NextMachine, firmware
from tools.research._avcam_ec_ports import SYSV
from tools.research._avcam_ec_selection import AUX_FIELDS, OUTPUTS, RECORDS
from tools.research._avcam_ec_witness import (
    COMPLETE, GRID, HANDOFF, METER, QUEUE_JOB, TASK, Cut, Expected,
)

JOB_MBF, JOB_RING = 0x645052F0, 0x64453538
TICK_COUNT, SWITCH, SELECTOR = 0x64542A64, 0x643EC410, 0x643E9ABC
TAG, SLOT = 0x6449DF12, 0x6449D480
INDEX, STAGING, INPUT_ROW = 0x643D0128, 0x643D006C, 0x643D0070
BANKS = (0x643F5304, 0x643F5B68)
PREVIOUS = ("ecvd", "work", "plane")
NEGATIVE = {
    ("R9", "booted"): ("restart", 0x606A3320, 0x18),
    ("R9", "recA"): ("publication", 0x606A4B3C, 0x60B63F20),
    ("R11", "after"): ("restart", 0x606A4B3C, 0x60B93F20),
    ("R14", "booted"): ("high_speed", 0x606A4B3C, 0x60B35F20),
}


def digest(value):
    return sha256(json.dumps(value, separators=(",", ":"), sort_keys=True).encode()).hexdigest()


def schedule(target, count, phase):
    """Only choose a supported stage, using the timer and the last pre-pause event."""
    if target == e.NORMAL and phase in ("main", "converted") and 3 <= count <= 7:
        return False, 0
    if target == e.POST and phase in ("callback", "main", *PREVIOUS) and 0 <= count <= 2:
        return True, 2 - count
    raise ValueError(f"Unmeasured timer {target:#x}, counter {count}, cut {phase}")


def job_buffer(g, sent: int, pending: bool):
    check(sent in (1, 2), True, "observed job buffer span")
    offset = JOB_RING + (sent - 1) * 32
    check(g.kernel.words(QUEUE_JOB + 20, 2), [0x4F, 0x26], "exposure worker")
    record = g.kernel.words(JOB_MBF, 18)
    check(tuple(record[i] for i in (0, 5, 6, 13, 14, 17)),
          (0x26, 124, JOB_RING, offset + 32, offset if pending else 0, 124 - 32 * pending),
          "job queue cursors")
    check(tuple(g.kernel.words(offset, 8)), (0, *TASK, 0, 0), "original job message")
    check(tuple(g.kernel.words(COMPLETE, 6)), (*HANDOFF, 4), "original release descriptor")


def check_calls(g, targets):
    for pc, count in targets.items():
        check(g.kernel.hits[pc], count, f"executions of {pc:#x}")


def receive(g, address, callback):
    limit = 650000 if address == QUEUE_JOB else 200000
    g.run(RECEIVE, address, end=EXIT, limit=limit)
    check_calls(g, {callback: 1, e.RECEIVE: 1})


def post(g, sent):
    check(g.kernel.words(TIMER, 7), e.alarm(g.tick, e.POST, 12000), "original slot zero before post")
    g.at(12000, pending=1)
    g.run(0x637635BC)
    check_calls(g, {e.POST - 1: 1, e.WORKER - 1: 0, e.SEND: 1})
    e.buffer(g, e.EC, 1, sent)
    check(g.kernel.words(e.RING[e.EC] + (sent - 1) * 32 + 4, 7), e.packet(g.frame), "EC message")
    check(g.word(TIMER + 16), e.NORMAL, "rearmed slot zero")
    g.at(12120)
    receive(g, QUEUE_EC, e.WORKER - 1)
    check_calls(g, {0x63A59708: 1, 0x63B9DC38: 1, 0x63DB5676: 4, 0x63B9F3DE: 1})
    check(g.word(e.TAIL, 2), 0xFFFF, "ADC reply")
    e.buffer(g, e.EC, 0, sent)


def high_speed(g, nalarms):
    if not nalarms:
        return 0
    for count in range(2 - nalarms, 2):
        delay = 4170 * (count + 1)
        check((g.word(TIMER + 32), g.word(TIMER + 44)), ((g.tick + delay) & 0xFFFFFFFF, 0x63925481),
              "earlier slot one")
        g.at(delay, pending=2)
        g.run(0x637635BC)
        check_calls(g, {0x63925480: 1})
    e.buffer(g, e.MAIN, 4, 4)
    g.at(8660)
    for callback in (0x6392527C, 0x63926104, 0x63922A50, 0x63929CC4):
        receive(g, QUEUE_MAIN, callback)
        if callback == 0x63926104:
            check_calls(g, {0x63B8C744: 1})
    e.buffer(g, e.MAIN, 0, 4)
    return 4


def producer(g):
    """An independent IDT tag publication, between two scheduled frame inputs."""
    index = g.word(INPUT_ROW)
    old = g.word(STAGING)
    check((index in (0, 1), old in (0, 1), g.word(INDEX)), (True, True, old), "IDT bank state")
    base = BANKS[old ^ 1]
    check(tuple(g.kernel.words(0x643CE094, 2)), BANKS, "IDT record pointers")
    row = g.kernel.read(0x643D0074 + 56 * index + 0x28, 12)
    g.at(18000)
    result = g.run(0x63B2EBA4)
    check(result["r0"], 3, "tag producer result")
    check_calls(g, {0x63B2ED74: 1, 0x63B2EDEC: 0, 0x63B2EE16: 1})
    check((g.word(INDEX), g.word(STAGING)), (old ^ 1, old ^ 1), "published bank")
    check(g.kernel.read(base + 0x84C, 12) == row, True, "twelve-byte IDT publication")
    return row[1]


def prepare_cut(g, phase, *, omit=None):
    """Restart selected prior work. There is no CPU context or arbitrary queue restoration."""
    carry, alarms = schedule(g.word(TIMER + 16), g.word(TICK_COUNT), phase)
    if omit not in (None, "publication", "high_speed", "restart"):
        raise ValueError(f"Unknown control {omit}")
    if not carry:
        return 0, 0, 0
    sent = 0
    if phase in PREVIOUS and omit != "restart":
        g.at(400)
        if phase == "ecvd":
            g.finish_cut_submission()
            sent = 1
            job_buffer(g, sent, True)
            receive(g, QUEUE_JOB, 0x63B8C7E4)
            job_buffer(g, sent, False)
        else:
            # The consumer had already taken this message. The intact descriptor
            # in RAM is the prerequisite for restarting the original worker.
            check(tuple(g.kernel.words(COMPLETE, 6)), (*HANDOFF, 4), "interrupted worker descriptor")
            g.run(0x63B8C7E4, limit=650000)
        check_calls(g, {0x63B8C814: 1, 0x63D3CECC: 1})
        g.samples = 0
    used = 0 if omit == "high_speed" else high_speed(g, alarms)
    post(g, 1)
    if omit != "publication":
        producer(g)
    return sent, used, 1


def auxiliary(g):
    return tuple(g.word(AUX + d) for d in AUX_FIELDS)


class Observation:
    """Additional code-only probes. None of their values feed guest execution."""

    def __init__(self, g):
        self.g = g
        self.rows = []
        self.query = None
        self.saved = ()
        for pc in (0x63B8BE42, 0x63B8C814, 0x63B8C81A, 0x63D3CECC, 0x63DB5676,
                   0x63DB8316, 0x63B8CF78, 0x63BABE3C, 0x63DBBA26, 0x6393FF0C):
            g.hook(uc.UC_HOOK_CODE, self.observe, pc, pc)

    def observe(self, vm, pc, size, data):
        regs = tuple(vm.reg_read(arm.UC_ARM_REG_R0 + i) for i in range(4))
        self.rows.append((pc, regs))
        if pc == 0x63DB8316:
            self.query = self.g.kernel.read(METER + 0x130, 40)
        if pc == 0x63B8CF78:
            self.saved = tuple(self.g.kernel.read(SOURCE + off, 16) for off in (0x200, 0x280))

    def values(self, address):
        return [r for pc, r in self.rows if pc == address]

    def compare(self, w):
        check([r[2:] for r in self.values(0x63B8BE42)], [w.pair], "both tag operands")
        check([r[3] for r in self.values(0x63B8C814)], [w.slot], "worker slot")
        check([r[:2] for r in self.values(0x63B8C81A)], [(COMPLETE, 4)], "release arguments")
        check(self.values(0x63D3CECC), [(4, 4, 0, 0x63D3CECD)], "release callback")
        check(tuple(r[0] for r in self.values(0x63DB5676)), w.lookups, "four lookup inputs")
        check(self.saved == w.before, True, "pre-dispatch record prefixes")
        check(self.query == w.query, True, "40-byte query state")
        check(len(self.values(0x63BABE3C)), int(bool(w.samples)), "grid visits")
        check([r[3] for r in self.values(0x63DBBA26)], [self.g.word(SELECTOR)], "selector store")
        for row in self.values(0x6393FF0C):
            check(row[0], 0x63F17F7C, "known frame diagnostic")


class Statuses:
    """Keep the original negative replies even when the caller continues."""

    ENTRIES = {0x635DCF7E: 0x635DCF68, 0x635DD416: 0x635DD404, 0x635DD44E: 0x635DD43C}

    def __init__(self, g):
        self.pending = {}
        self.results = Counter()
        self.jumps = 0
        for pc in (*self.ENTRIES.values(), *self.ENTRIES, 0x6393FF0C):
            g.hook(uc.UC_HOOK_CODE, self.observe, pc, pc)

    def observe(self, vm, pc, size, data):
        r0 = vm.reg_read(arm.UC_ARM_REG_R0)
        if pc == 0x6393FF0C:
            check((r0, vm.reg_read(arm.UC_ARM_REG_LR)), (0x63F17F7C, 0x63924C25), "HS jump origin")
            self.jumps += 1
        elif pc in self.ENTRIES:
            start = self.ENTRIES[pc]
            if start not in self.pending:
                raise ValueError(f"Unpaired service return at {pc:#x}")
            self.results[(*self.pending.pop(start), r0)] += 1
        else:
            check(pc in self.pending, False, "overlapping service calls")
            r1, r2 = vm.reg_read(arm.UC_ARM_REG_R1), vm.reg_read(arm.UC_ARM_REG_R2)
            self.pending[pc] = (pc, r0, r1 if pc == 0x635DCF68 else r2)

    def report(self, prior):
        main, post = int(bool(prior[1])), prior[2]
        check(self.pending, {}, "unfinished services")
        check(self.jumps in (0, 1), True, "HS jump count")
        expected = Counter({
            (0x635DCF68, 33, 0x2000000, 0xFFFFFFCE): 1 + main,
            (0x635DCF68, 33, 0x4000000, 0xFFFFFFCE): 1 + main,
            (0x635DD43C, 0xE0218, 0, 0xFFFFFC02): 4 * (1 + post),
            (0x635DD404, 0x1504CF, 1, 0xFFFFFC04): 1,
            (0x635DD404, 0x720018, 1, 0): 1 + post,
            (0x635DD404, 0x720018, 2, 0): main,
        })
        check(self.results, expected, "flag and UIPC responses")
        return dict(hs_jump=self.jumps, flag33_minus50=2 * (1 + main),
                    receive_e0218_minus1022=4 * (1 + post), sync_1504cf_minus1020=1,
                    adc_720018_zero=1 + post + main)


def advance(g, prior, *, traced, startup=False):
    """Schedule one new frame without consulting the post-cut log."""
    sent_jobs, sent_main, sent_ec = prior
    check(g.word(CLOCK_SPAN), 17000, "post limit")
    check(g.word(TIMING + 0x28), 33367, "nominal period")
    g.frame += 1
    g.tick = (g.tick + 33367) & 0xFFFFFFFF
    g.ports.values.update({SYSV + 0x98: g.frame, SYSV + 0x28: g.frame & 1})
    monitor = Observation(g) if traced else None
    g.at(0)
    g.run(0x63924A38, g.tick)
    check_calls(g, {e.SEND: 5, 0x63925054: 1})
    check((g.word(TIMING), g.word(TIMING + 8), g.word(TIMING + 12)),
          (g.frame, g.tick, g.frame & 1), "handler inputs")
    e.buffer(g, e.MAIN, 5, sent_main + 5)
    addr = e.RING[e.MAIN] + sent_main * 32
    check([g.word(addr + i * 32 + 12) for i in range(5)],
          [0x6392527D, 0x63927135, 0x63926105, 0x63922A51, 0x63929CC5], "MAIN callback order")
    g.at(200)
    receive(g, QUEUE_MAIN, 0x6392527C)
    receive(g, QUEUE_MAIN, 0x63927134)
    check_calls(g, {0x63929600: 1, 0x63B8C8B6: 1, 0x63B8C7E4: 0, 0x63928D5C: 1})
    e.buffer(g, e.MAIN, 3, sent_main + 5)
    job_buffer(g, sent_jobs + 1, True)
    used = auxiliary(g)
    triple = tuple(g.word(FRAME + off) for off in OUTPUTS)
    gate = g.word(FRAME + 0xEC0), g.word(FRAME + 0xECD, 1), g.word(FRAME + 0xED8)
    old = g.word(0x643F1730, 1)
    slot = g.word(SLOT, 1)
    if startup:
        previous = tuple(g.kernel.read(SOURCE + off, 32) for off in (0x200, 0x280))
    g.at(400)
    receive(g, QUEUE_JOB, 0x63B8C7E4)
    suppressed = startup and g.kernel.hits[0x63B8BF62] == 1
    if startup:
        check(g.kernel.hits[0x63B8BF62], int(suppressed), "result flag stores")
        check(g.word(0x643F1171, 1), int(suppressed), "result flag")
        check_calls(g, {0x63B8CF7C: 1})
        if suppressed:
            check_calls(g, {0x63BB3BCE: 1, 0x63BB3BE0: 0, 0x63B5B5CE: 0, 0x63B59220: 0})
    check_calls(g, {0x63B8C694: 1, 0x63B8CE5C: 1, 0x63B8BE42: 1, 0x63B8C814: 1, 0x63D3CECC: 1,
                    0x63B5B5DA: int(not suppressed), 0x63B5922A: int(not suppressed)})
    job_buffer(g, sent_jobs + 1, False)
    pair = old, g.word(TAG, 1)
    check(g.word(SLOT, 1), slot ^ 1, "slot toggle")
    check_calls(g, {0x63B8BE50: int(pair[0] == pair[1]), 0x63DB8316: int(pair[0] != pair[1] and not suppressed)})
    check(g.samples, 1320 * g.kernel.hits[0x63BABE3C], "grid read count")
    check(g.shared_reads, 1, "single external load")
    buffers = tuple(g.kernel.read(SOURCE + off, 32) for off in (0x200, 0x280))
    if suppressed:
        check(buffers == previous, True, "both retained records")
    records = tuple(g.word(SOURCE + off, 2) for off in RECORDS)
    grid = (g.kernel.read(logs.PLANE, 16), g.kernel.read(GRID, 16), g.kernel.read(GRID + 0xB40, 16))
    post(g, sent_ec + 1)
    check(tuple(g.word(FRAME + off) for off in OUTPUTS), triple, "counts after EC post")
    check((g.word(e.FLAG20), g.word(e.FLAG26)), (0x84, 0x4240), "terminal event flags")
    result = dict(frame=g.frame, counts=triple, gate=gate, inputs=used, pair=pair, slot=slot ^ 1,
                  selector=g.word(SELECTOR), records=records, samples=g.samples, outputs=auxiliary(g),
                  instructions=sum(n for _, n in g.windows), windows=len(g.windows),
                  ram=sha256(g.kernel.read(DATA, GOT - DATA)).hexdigest(), ports=digest(g.ports.all_events()))
    if startup:
        result.update(suppressed=suppressed, changed_bytes=sum(x != y for x, y in
                      zip(b"".join(previous), b"".join(buffers), strict=True)))
    return result, buffers, grid if g.samples else (), monitor


def compare(result, buffers, grid, monitor, expected: Expected):
    for name in ("counts", "gate", "inputs", "pair", "slot", "outputs"):
        check(result[name], getattr(expected, name), name)
    check(buffers == expected.records, True, "both 32-byte output records")
    check(grid == expected.samples, True, "observed plane and two grid prefixes")
    if monitor:
        monitor.compare(expected)


def trial(dev, image, cut: Cut, expected: Expected, *, traced):
    g = NextMachine(dev, image, cut)
    try:
        g.start()
        audit = Statuses(g) if traced else None
        prior = prepare_cut(g, cut.phase)
        run = advance(g, prior, traced=traced)
        compare(*run, expected)
        check(g.kernel.read(GOT, 4096 - (GOT & 4095)) == image[GOT - ORIL_BASE:(GOT | 4095) + 1 - ORIL_BASE],
              True, "GOT integrity")
        result = dict(run[0], cut=cut.phase, carry=bool(prior[2]), restarted=cut.phase in PREVIOUS,
                      prior_main=prior[1], query=expected.query is not None)
        if audit:
            result["services"] = audit.report(prior)
        return result
    finally:
        g.close()


def compare_omission(omit, other, baseline):
    """All four omissions pass an output-only comparison."""
    for key in ("counts", "outputs"):
        check(other[key], baseline[key], f"{omit} same {key}")
    if omit == "restart":
        check(other["slot"], baseline["slot"] ^ 1, "wrong slot after a dropped call")
    elif omit == "publication":
        check((other["pair"], baseline["pair"]), ((242, 242), (242, 243)), "lost update")
    elif omit == "high_speed":
        check((other["selector"], baseline["selector"]), (1, 2), "missing HS input")
        check(other["records"], (0x150F, 0x14E8, 0x150F, 0x14E8), "previous table")
        check(baseline["records"], (0x14E8,) * 4, "new table")
    else:
        raise ValueError(f"Unknown omission {omit}")


def controls(dev, image, cut, baseline, spec):
    """Separate guests for a missing phase and for the original captured wait lists."""
    omit, pc, address = spec
    g = NextMachine(dev, image, cut)
    try:
        g.start()
        prior = prepare_cut(g, cut.phase, omit=omit)
        other = advance(g, prior, traced=False)[0]
        compare_omission(omit, other, baseline)
    finally:
        g.close()
    g = NextMachine(dev, image, cut, original_objects=True)
    try:
        g.start()
        prior = prepare_cut(g, cut.phase)
        advance(g, prior, traced=False)
    except stock.ReplayBoundary as exc:
        fault = exc.receipt
        check((fault["pc"], fault.get("address"), fault.get("size"), fault.get("access")),
              (pc, address, 4, uc.UC_MEM_READ_UNMAPPED), "retained object control")
    else:
        raise ValueError("The retained-object control did not reach its documented fault")
    finally:
        g.close()
    return dict(omitted=omit, changed={key: other[key] for key in ("slot", "selector", "records", "pair")
                                      if other[key] != baseline[key]}, captured_fault=fault)


def verify(dev: Path, capture: Path, *, explicit_pin=None, reverse=False):
    image = firmware(dev)
    pin, trace, cases = logs.load(capture, image, explicit_pin)
    reference = logs.REFERENCES.get(pin, "user-pinned local run")
    results, negative = {}, {}
    for cut, expected in reversed(cases) if reverse else cases:
        stage = "base"
        try:
            for traced in (False, True):
                stage = "extra observations" if traced else "base"
                result = trial(dev, image, cut, expected, traced=traced)
                if traced:
                    check({k: v for k, v in result.items() if k != "services"}, results[cut.role],
                          "optional observations changed the result")
                results[cut.role] = result
                gc.collect()
            spec = NEGATIVE.get((reference, cut.role))
            if spec:
                stage = "negative controls"
                negative[cut.role] = controls(dev, image, cut, result, spec)
                gc.collect()
        except (ValueError, stock.ReplayBoundary) as exc:
            raise ValueError(f"{cut.role} before frame {cut.frame + 1}, cut {cut.phase}, {stage}: {exc}") from exc
    check(image == firmware(dev), True, "updater identity after replay")
    return dict(capture=pin, trace=trace, reference=reference, negative=negative,
                image_sha256=sha256(image).hexdigest(), passes=2, phases=Counter(c.phase for c, _ in cases),
                rows_sha256=digest(results), rows=results)
