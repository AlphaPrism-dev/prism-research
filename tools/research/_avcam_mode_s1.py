"""E1300020. Python Unicorn orchestration for the S1 extension of avcam_mode_sequencer."""

from __future__ import annotations

import gc
from collections import Counter, defaultdict, deque
from pathlib import Path
from struct import pack, unpack

from unicorn import arm_const as arm

from tools.research import _avcam_mode_s1_frame as frame
from tools.research import avcam_mode_sequencer as modes
from tools.research._avcam_mode_kernel import (
    FLAGS,
    FRAME,
    GOT,
    SELECTOR,
    SETTINGS,
    STATE,
    TABLE,
    VECTOR,
    Inputs,
    Machine,
    check,
    check_imports,
    ensure_ready,
    linked,
    pinned,
    stock,
)

LIRO = 0x60740000
IMPORTS = {
    0x5C: "sig_sem",
    0x60: "twai_sem",
    0x78: "set_flg",
    0x7C: "clr_flg",
    0x1BC: "liro_osal_rcv_msg_tmo",
    0x1D0: "osal_free_msg",
    0x2BC: "Backup_read_4Byte",
    0x2E0: "arch_phys_to_noncache",
}
KEMCO = "5f9573148e6dc71d9ddf8f64de1311e6241a411eaba110288ae83f5cc02d50ca"
SCRATCH = stock.FIXTURE + 0x4800
TCB, SEM, FLAG = (stock.FIXTURE + off for off in (0x5400, 0x6000, 0x6100))
KEY, OUTER, INNER, NOTICE, PEER = 0x40193, 0x30001, 0x302D9, 0x7A0020, 0x20002
MANAGER, DISPATCH, REQUEST = 0x6431D248, 0x643306C4, 0x63D39796
# Receiver entry and the instruction after the matching free, before the next iteration.
WORKERS = {KEY: (0x638A3AF4, 0x638A3E74), OUTER: (0x638EDED0, 0x638EDF5A), INNER: (0x638ED098, 0x638ED0DC)}
WATCH = (
    0x63BE0738,
    0x635DD4BE,
    0x635DD420,
    0x635DD432,
    0x635DD3E8,
    0x635DD3FA,
    0x635DD43C,
    0x635DD44E,
    0x635DD4C8,
    0x635DD4DA,
    0x635DCED2,
    0x635DCEB6,
    0x635DCF42,
    0x635DCF5E,
    0x638E851E,
    0x638EC800,
    0x638EC806,
    0x638ED820,
    0x638EA7BC,
    0x63D38934,
    0x63D1F6D8,
    0x638A5304,
    0x63D381DC,
    REQUEST,
)


def dependencies(inputs: Inputs) -> list[bytes]:
    pinned(inputs.dev / stock.KMOD_RVA / "utimer.ko", 20156, stock.PINS["utimer.ko"])
    check_imports((inputs.dev / stock.KMOD_RVA / "liro.ko").read_bytes(), additional=IMPORTS)
    config = pinned(inputs.dev.parents[1] / "0800_appli/setting/kemco.txt", 1655, KEMCO)
    tokens = [line[7:] for line in config.splitlines() if line.startswith(b"memrsv=")]
    check(len(tokens), 7, "package reservations")
    return tokens


def setup(g: Machine, tokens: list[bytes]):
    k = g.kernel
    k.load_module("liro.ko", LIRO, expected_sha256=linked.LIRO_KO_SHA256)
    symbols = {
        row["name"]: row["address"]
        for row in stock.decode(k.image)["symbols"]
        if row["name"] == "arch_phys_to_noncache"
    }
    check(symbols, {"arch_phys_to_noncache": 0x6011F130}, "address converter")
    for offset, name in IMPORTS.items():
        cell = 0x635C60D8 + offset
        check(g.word(cell), 0, "unbound LIRO slot")
        target = (symbols | k.symbols)[name]
        check(k.executable(target), True, name)
        k.put(cell, target)
    # Private BSS for the reservation table and kernel log, plus their data pages.
    for page in (0x604FE000, 0x604F7000, 0x604F9000, 0x604FA000, 0x604FB000):
        g.vm.mem_map(page, 4096, stock.RW)
    for page in (0x604B9000, 0x604C3000, 0x604D8000, 0x604DC000, 0x6431D000):
        g.vm.mem_protect(page, 4096, stock.RW)
    check(k.words(0x604D8CA0, 2), [0x40000000, 0x90000000], "unconfigured thresholds")
    for i, spec in enumerate(tokens):
        address = stock.FIXTURE + 0x8000 + 64 * i
        g.vm.mem_write(address, spec + b"\0")
        check(k.execute(0x60492D54, address, budget=30000)["r0"], 0, "kernel memrsv parser")
    check(k.words(0x604D8CA0, 2), [0x14000000, 0x80000000], "registered thresholds")
    g.vm.mem_map(0x80028000, 4096, stock.RW)
    # Empty hook list, positive task ID. The original LIRO receive wrapper
    # disables and re-enables hooks around the original UIPC call.
    k.put(g.word(stock.STACK + 12) + 0x3C4, 0x35)
    k.put(TCB + 0x3C, TCB + 0x3C, TCB + 0x3C)
    g.vm.reg_write(arm.UC_ARM_REG_C13_C0_3, TCB)
    # Private preallocated storage and creation parameters. The two native
    # initializers install the slots, counts and waiter heads (E1906).
    k.put(SCRATCH, 0, 1, 1)
    k.execute(LIRO + 0x1764, 23, SCRATCH, SEM)
    k.put(SCRATCH, 0, 0)
    k.execute(LIRO + 0x3614, 26, SCRATCH, FLAG)
    check(k.words(SEM, 8), [1, 0, 0, 1, 1, SEM + 20, SEM + 20, 0], "semaphore")
    check(k.words(FLAG, 7), [1, 0, 0, 0, FLAG + 16, FLAG + 16, 0], "flag")


def message(g: Machine, queue: int, address: int) -> int:
    if not stock.POOL <= address <= stock.POOL + stock.POOL_SIZE - 12:
        raise ValueError("Message is outside the original UIPC pool")
    if queue == NOTICE:
        return g.word(address)
    if queue == INNER:
        return g.word(address + 4)
    if queue in (KEY, OUTER, PEER):
        return g.word(address + 2, 2)
    raise ValueError(f"Unexpected queue {queue:#x}")


class Trial:
    def __init__(self, inputs: Inputs, tokens: list[bytes], *, enabled: bool, admission: bool):
        g = self.g = Machine(inputs)
        g.initialize()
        # The cold start is the existing E1300011 fixture. All subsequent
        # sensor requests here come from original message handlers.
        boot = modes.follow(g, modes.COLD, exhaustive=False, channel=False, timer=True)
        check(boot["state_sha256"], "e7afcc25088154040e266e8719eb00b6741d195e9887bd84c10021bf72dc1636", "startup")
        setup(g, tokens)
        self.counts = Counter()
        self.pending = defaultdict(deque)  # Observer only. No queue data goes back to the VM.
        self.receives = 0
        self.requests = []
        self.codes = []
        self.sems = 0
        g.watch(*WATCH)
        self.run(0x638ECD34, 0x643306A0)
        self.run(0x63D384E2, DISPATCH)
        self.run(0x63D386E0, DISPATCH)
        check(g.kernel.words(DISPATCH + 4, 2), [0x64330730, 0x643306D0], "two dispatch destinations")
        if admission:
            g.kernel.put(SCRATCH, 2)
            self.run(0x63D38A4C, 0x64330744, SCRATCH)
        check(g.word(0x6433076C), int(admission), "action admission context")
        self.run(0x63D1F648, MANAGER)
        backup_read, convert = g.kernel.symbols["Backup_read_4Byte"], 0x6011F130
        g.watch(backup_read, convert)
        _, hits = self.run(0x638A3470, MANAGER)
        check((hits[backup_read], hits[convert]), (1, 1), "original key providers")
        check([r[0] for r in g.at(backup_read)], [0xFA006C], "key manager backup input")
        check([r[0] for r in g.at(convert)], [0x20028000], "uncached key buffer source")
        check(g.kernel.words(MANAGER, 4), [0x644FC778, 0x638A3F61, 0x638A3FD9, 0x638A4021], "priorities")
        check((g.word(MANAGER + 0x2A0), g.word(0x80028000)), (0x80028000, 0x400), "key buffer")
        if enabled:
            self.run(0x63D1E85A, MANAGER, 0, 1)
        check(g.word(MANAGER + 0x14), int(enabled), "previous key selection")

    def run(self, pc, *args, end=None, regs=None, receive=None, timeout=False):
        g = self.g
        k = g.kernel
        g.calls.clear()
        k.clock_reads.clear()
        value = g.run(pc, *args, end=end, regs=regs, budget=30000)
        if end:
            check(k.stop["pc"], end, "exact window end")
        hits = k.hits.copy()
        check(hits[0x6393FF0C], 0, "unexpected firmware error")
        sends = g.at(0x635DD3E8)
        check(hits[k.symbols["osal_snd_msg"]], len(sends), "UIPC send count")
        for after in (0x635DD4BE, 0x635DD3FA):
            check([r[0] for r in g.at(after)], [0] * len(sends), f"allocation/send status {after:#x}")
        for after in (0x635DD44E, 0x635DD4DA):
            check([r[0] for r in g.at(after)], [0] * int(receive is not None), "receive/free status")
        for after in (0x635DCED2, 0x635DCEB6, 0x635DCF42, 0x635DCF5E, 0x635DD432):
            expected = 0xFFFFFFCE if timeout and after == 0x635DCED2 else 0
            for values in g.at(after):
                check(values[0], expected, f"service result {after:#x}")
        self.sems += len(g.at(0x635DCED2))
        if receive:
            qid, ident = receive
            if not self.pending[qid]:
                raise ValueError("No matching original send observed")
            pointer, sent = self.pending[qid].popleft()
            check(sent, ident, "FIFO command")
            check([(a[0], a[2]) for a in g.at(0x635DD43C)], [(qid, 0xFFFFFFFF)], "receive arguments")
            check([a[:2] for a in g.at(0x635DD4C8)], [(qid, pointer)], "released the received block")
            for name in (
                "liro_osal_rcv_msg_tmo",
                "liro_disable_hook",
                "osal_rcv_msg_tmo",
                "liro_enable_hook",
                "osal_free_msg",
            ):
                check(hits[k.symbols[name]], 1, name)
            check((g.word(TCB + 8), *k.words(TCB + 0x38, 3)), (0, 0, TCB + 60, TCB + 60), "balanced LIRO hooks")
            self.receives += 1
        self.requests.extend(r[1] for r in g.at(REQUEST))
        logs = sum(q == stock.QUEUE for q, *_ in sends)
        check([r[0] for r in g.at(0x635DD420)], [stock.TIMER_QUEUE] * logs, "timer submissions")
        check(
            [(r["address"], r["width"], r["value"]) for r in k.clock_reads],
            [(stock.COUNTER_ADDRESS, 4, modes.COUNTER)] * logs,
            "timer operands",
        )
        for qid, ptr, *_ in sends:
            self.counts[qid] += 1
            if qid != stock.QUEUE:
                ident = message(g, qid, ptr)
                self.pending[qid].append((ptr, ident))
                if qid == INNER:
                    self.codes.append(ident)
        for _ in range(logs):
            k.consume()
        return value, hits

    def worker(self, qid, ident):
        pc, end = WORKERS[qid]
        _, hits = self.run(pc, end=end, receive=(qid, ident))
        g = self.g
        if qid == OUTER:
            for site in (0x638E9E14, 0x638E9B50, 0x635DCEC0, 0x635DCEA4):
                check(hits[site], 1, "outer receiver")
        if qid == INNER:
            check(
                [a[3] for a in g.at(0x638EA7BC)],
                [0x638EC4D5 if ident < 0x400 and ident >= 0x300 else 0x63D38921],
                "dispatch method",
            )
        return hits

    def key(self, down, enabled=True):
        g = self.g
        # These producer windows begin after the contact has been accepted.
        # The physical IRQ, scheduling and the debounce wait are not replayed.
        pc, end = (0x638A4952, 0x638A4984) if down else (0x638A489E, 0x638A48CE)
        self.run(pc, end=end)
        ptr, ident = self.pending[KEY][-1]
        check((ident, g.word(ptr, 1), g.word(ptr + 8, 2)), (0xD00F, 5, int(down) << 8), "body contact")
        self.worker(KEY, 0xD00F)
        check([a[:3] for a in g.at(0x638A5304)], [(0x1F1, int(down), int(enabled))], "key notice")
        check(
            [n for _, n in self.pending[OUTER]],
            ([0x302B, 0x3013, 0x3038] if down else [0x302C, 0x3015, 0x3039]) if enabled else [],
            "release priority output",
        )

    def dispatch(self, down, admitted=True):
        g = self.g
        ids = [0x8301, 0x102, 0x8307] if down else [0x8302, 0x8201, 0x103, 0x8308]
        for ident in [0x302B, 0x3013, 0x3038] if down else [0x302C, 0x3015, 0x3039]:
            self.worker(OUTER, ident)
        check([n for _, n in self.pending[INNER]], ids, "action messages")
        for ident in ids:
            hits = self.worker(INNER, ident)
            if ident == 0x102:
                check([r[0] for r in g.at(0x63D38934)], [int(not admitted)], "vtable admission result")
                check(hits[0x638EBAA4], int(admitted), "admitted S1 action")
                if admitted:
                    check(
                        [hits[pc] for pc in (0x638ED874, 0x638ED830, 0x63CE73AA)],
                        [1, 0, 0],
                        "ordinary trigger request",
                    )
                    check([r[:3] for r in g.at(0x638ED820)], [(0x6433079C, 1, 1)], "trigger inputs")
        check(g.word(STATE + 0x2C), (0x3012 if down else 0x3026) if admitted else 0, "queued request")

    def complete(self, command, reply):
        g = self.g
        check(g.word(STATE + 4), command, "published completion")
        self.run(0x63D39FD2, 1, end=0x63D39FF6)
        check([a[0] for a in g.at(0x638E851E)], [command], "original completion reader")
        check(g.run(modes.CONSUME), 0, "second completion read")
        hits = self.worker(INNER, reply)
        if reply == 0x310:
            check(
                [
                    hits[pc]
                    for pc in (0x63D39220, 0x638EC7FC, 0x638EC844, 0x637B44A8, 0x63D0D42C, 0x638ECCF2, 0x63D39870)
                ],
                [2, 1, 1, 1, 1, 1, 1],
                "successor calls",
            )
            check(hits[0x638EC80C], 0, "alternative successor not taken")
            for site in (0x638EC800, 0x638EC806):
                check([a[0] for a in g.at(site)], [0], "successor predicate")
            check(g.word(STATE + 0x2C), 0x3015, "distinct successor request")

    def refresh(self, *, timeout=False):
        g = self.g
        _, hits = self.run(0x639276C4, regs={4: GOT, 10: 0x643334E8}, end=0x63927770, timeout=timeout)
        for pc in (0x635DCEC0, 0x635DCF30, 0x635DCF4C, 0x638E82DC, 0x638F54A4):
            check(hits[pc], 1, f"VD_Pre service or lookup {pc:#x}")
        check(hits[0x635DCEA4], int(not timeout), "snapshot signal")
        check([r[:3] for r in g.at(0x63BE0738)], [] if timeout else [(FRAME, SETTINGS, 0x948)], "snapshot copy")
        check(g.word(FLAG + 12), 0, "event cleared")
        check(g.word(SEM + 12), int(not timeout), "semaphore count")
        check(hits[0x638E8410], 12, "frame getters")
        if not timeout:
            check(g.word(FRAME + 24), g.word(SETTINGS + 24), "snapshot generation")
        return hits


def selected_step(g: Machine, prior: tuple[int, ...], route: modes.Route, script: int) -> modes.Step:
    src, dst, address, length = g.kernel.words(TABLE + 16 * route.table_index, 4)
    check((src, dst, address), (route.source, route.destination, script), "selected transition")
    (step,) = modes.script(g, address, length)
    check((g.word(SELECTOR + 8), step.mask), (route.path, route.first_mask), "path and marker")
    # Row 25 inherits the previous slot 11. The ordinary parser starts with
    # a blank sequencer and is therefore insufficient for this transition.
    assigned = {word >> 8 for word in unpack(f"<{length}H", g.read(address, 2 * length)) if word < 0x8000}
    targets = tuple(value if i + 1 in assigned else prior[i] for i, value in enumerate(step.targets))
    step = modes.Step(step.cursor, step.mask, targets)
    modes.check_step(g, address, length, step)
    check(g.word(FRAME, 2), targets[0], "first frame command")
    check(g.word(FRAME + 2, 2), targets[2], "EC frame command")
    check(g.read(FRAME + 0x1018, 12), g.read(0x63E1F978 + 12 * (targets[0] & 255), 12), "packaged CS row")
    return step


def snapshot_control(trial: Trial):
    g = trial.g
    before = modes.state(g)
    check(g.run(0x635DCEC0, 23, 0), 0, "acquire private semaphore")
    hits = trial.refresh(timeout=True)
    check((hits[0x638E82F8], hits[0x63D381DC]), (1, 0), "stale snapshot cannot select")
    check((g.word(FRAME + 24), g.word(SETTINGS + 24), g.word(FRAME, 2)), (1, 2, 0x102), "prior frame")
    check(modes.state(g), before, "request held on snapshot timeout")
    check(g.run(0x635DCEA4, 23), 0, "release private semaphore")


def cycle(trial: Trial, extra: int, phase: int, reverse: bool):
    g = trial.g
    check(g.word(FRAME), 0x03200105, "prior cold-start frame snapshot")
    hits = trial.refresh()
    check((hits[0x63D381DC], hits[0x63D38122], g.word(FRAME)), (0, 0, 0x3020102), "settled preview snapshot")
    frame.setup(g)
    frame.process(g, trial.run, 0x302, 3, 3, False, 0x302)
    preview = frame.consume(g, 4)
    trial.key(True)
    trial.dispatch(True)
    snapshot_control(trial)
    routes = (
        (modes.Route(2, 0x3012, 1, 0x11, 0x63E8200C, 25, 0x26), 0x63E80C84, 0x310, 4),
        (modes.Route(0x11, 0x3015, 2, 0x3B, 0x63E824EA, 34, 0x27), 0x63E814B8, 0x311, 5),
        (modes.Route(0x3B, 0x3026, 3, 2, 0x63E823D8, 51, 0x0F), 0x63E7EE20, 0x321, 3),
    )
    old_index, old_ec = 3, 0x302
    states, samples, passing = [], [], []
    for route, script, reply, index in routes:
        release = route.command == 0x3026
        if release:
            trial.worker(KEY, 0xD005)
            trial.key(False)
            trial.dispatch(False)
        prior = unpack("<13H", g.read(modes.SLOTS, 26))
        hits = trial.refresh()
        check((hits[0x63D381DC], hits[0x63D3813E]), (1, 1), "one path and script")
        check([v[0] for v in g.at(0x63D381DC)], [VECTOR], "selector vector")
        step = selected_step(g, prior, route, script)
        command, ec = step.targets[0], step.targets[2]
        check((command, ec), {3: (0x102, 0x302), 4: (0x111, 0x303), 5: (0x103, 0x304)}[index], "CS/EC pair")
        if not phase:
            passing.append(modes.all_responses(g, step, reverse))
        for slot in (0, 1, 3, 4, 6, 8, 10, 9, 11, 5, 12):
            # Eleven explicit fixture replies. Slot 7 remains untouched.
            # Only slot 2 is produced by the EC decision and HS report.
            g.run(modes.REPORT, slot, step.targets[slot])
        waits = 13 + phase if release else 1
        for attempt in range(waits):
            if attempt:
                hits = trial.refresh()
                check((hits[0x63D381DC], hits[0x63D38122]), (0, 0), "no repeated assignment")
            counts = frame.consume(g, 4 if release else 2)
            samples.append((hex(command), *counts))
            ready = attempt == waits - 1
            frame.process(
                g, trial.run, old_ec, old_index, index, (attempt - phase) % 4 == 0, ec if ready else 0x304
            )
            check(g.word(frame.AGE, 1), attempt + 1, "response age")
            old_index, old_ec = index, ec
            previous = modes.state(g)
            g.run(modes.POLL)
            if not ready:
                check(modes.state(g), previous, "old EC report holds release")
                check(g.word(STATE + 4), 0, "no early completion")
        check(g.read(FLAGS, 3), bytes(3), "released flags")
        check(g.word(STATE + 4), route.command, "completed request")
        # Choose whether MAIN runs once before the completion reader.
        # Neither the transition nor its response is resent in the extra frame.
        if index == 4 and extra:
            hits = trial.refresh()
            check((hits[0x63D381DC], hits[0x63D38122], g.word(STATE + 4)), (0, 0, route.command), "retained slot")
            samples.append((hex(g.word(FRAME, 2)), *frame.consume(g, 2)))
            frame.process(g, trial.run, ec, index, index, False, ec)
        trial.complete(route.command, reply)
        if index == 5:
            trial.refresh()
            samples.append((hex(g.word(FRAME, 2)), *frame.consume(g, 4)))
            frame.process(g, trial.run, ec, index, index, False, ec)
        states.append((route.table_index, hex(route.command), hex(route.first_mask), waits))
    for ident in (0x4049, 0xD005, 0x4049):
        trial.worker(KEY, ident)
    check(trial.requests, [0x3012, 0x3015, 0x3026], "mode requests")
    check(trial.codes, [0x8301, 0x102, 0x8307, 0x310, 0x311, 0x8302, 0x8201, 0x103, 0x8308, 0x321], "all messages")
    check(trial.counts, Counter({stock.QUEUE: 38, KEY: 6, OUTER: 6, INNER: 10, NOTICE: 2, PEER: 3}), "sends")
    check(trial.receives, 22, "LIRO receives")
    check(
        {q: [n for _, n in items] for q, items in trial.pending.items() if items},
        {NOTICE: [0x1F1, 0x1F1], PEER: [0x202B, 0x202C, 0x202D]},
        "unserviced peer messages",
    )
    check(g.read(STATE, 20), pack("<5I", 2, 0, 4, 2, 2), "final state")
    return {
        "transitions": states,
        "preview": preview,
        "extra_before_read": extra,
        "passing": passing,
        "samples": samples,
        "received": trial.receives,
        "sends": {hex(q): n for q, n in trial.counts.items()},
        "waits": trial.sems,
        "inner": [hex(n) for n in trial.codes],
    }


def trigger_controls(g: Machine, reverse: bool):
    """Stop at the real enqueue entry, before changing any mode or generation."""
    g.vm.mem_protect(0x641F3000, 4096, stock.RW)
    cases = [(value, state) for value in (0, 1, 9, 10, 11, 20, 21, 22) for state in (0, 1)]
    results = {}
    for value, state in reversed(cases) if reverse else cases:
        g.kernel.put(FRAME + 0x7E4, state)
        g.run(0x638ED820, SCRATCH, 7, value, end=REQUEST)
        command = g.vm.reg_read(arm.UC_ARM_REG_R1)
        check((g.word(SCRATCH + 4), g.word(SCRATCH + 24)), (7, value), "saved token and trigger argument")
        expected = 0x301D if value == 10 else 0x3034 if value == 21 and state == 0 else 0x3012
        check(command, expected, "trigger alternatives")
        check(
            [g.kernel.hits[p] for p in (0x63CE73AA, 0x638ED874, 0x6393FF0C)],
            [int(value == 21), int(expected == 0x3012), 0],
            "trigger branch",
        )
        results[f"{value:#x}:{state}"] = hex(command)
    return results


def paths(g: Machine, reverse: bool):
    result = {}
    for case in range(7, -1, -1) if reverse else range(8):
        mode, status, selector = (case >> 2, (case >> 1) & 1, case & 1)
        g.vm.mem_write(g.word(VECTOR + 0x38) + 10, bytes([mode]))
        g.kernel.put(0x64330680, status)
        g.vm.mem_write(FRAME + 0x85C, bytes([selector]))
        check(g.run(0x63D381C0, SELECTOR, 2, 0x3012, VECTOR), 1, "path membership")
        check(g.kernel.hits[0x63BE3BD8], 1, "path callback")
        pointer = g.word(SELECTOR + 8)
        entry = ([0x0F] if mode else []) + ([0x29] if status or selector else []) + [0x11]
        check(
            g.read(pointer, 2 + 2 * len(entry)), pack(f"<{len(entry) + 1}H", len(entry), *entry), "path variants"
        )
        result[f"{mode}{status}{selector}"] = [hex(pointer), *[hex(n) for n in entry]]
    return result


def verify(inputs: Inputs, history: Path | None, reverse: bool):
    tokens = dependencies(inputs)
    if history is not None:
        from tools.research import _avcam_mode_paths as saved

        preview = saved.capture(history, "preview60", inputs)
        for addr, value in frame.history_fields().items():
            check(saved.part(preview, addr, len(value)), value, f"fixture {addr:#x}")
    results = {}
    for phase in reversed(range(4)) if reverse else range(4):
        t = Trial(inputs, tokens, enabled=True, admission=True)
        results[phase] = cycle(t, phase % 2, phase, reverse)
        if phase == 0:
            checks = frame.controls(t.g, reverse)
            checks["trigger"] = trigger_controls(t.g, reverse)
            checks["paths"] = paths(t.g, reverse)
        t.g.stop_observing()
        t.g.check_preset()
        del t
        gc.collect()
    for enabled in (reverse, not reverse):
        t = Trial(inputs, tokens, enabled=enabled, admission=not enabled)
        t.key(True, enabled)
        if enabled:
            t.dispatch(True, False)
        t.refresh()
        check((t.requests, t.g.word(FRAME, 2), t.counts[NOTICE]), ([], 0x102, 1), "notice without transition")
        checks["no_admission" if enabled else "no_selection"] = [hex(n) for n in t.codes]
        t.g.stop_observing()
        t.g.check_preset()
        del t
        gc.collect()
    again = ensure_ready(inputs.dev)
    check(dependencies(again), tokens, "input recheck")
    if history is not None:
        check(saved.capture(history, "preview60", again), preview, "preview recheck")
    return {
        "avcam_sha256": linked.AVCAM_SHA256,
        "kemco_sha256": KEMCO,
        "cycles": results,
        "controls": checks,
        "history_fields": len(frame.history_fields()) if history is not None else 0,
    }
