"""E1300011. Run ILCE-6400 mode initialization, scripts and completion in Unicorn.

Python combines the original-kernel replay with a small, independent parser
for the halfword lists. Supplied replies model data only, never scheduling.
"""
from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import dataclass, replace
import gc
from hashlib import sha256
import json
from pathlib import Path
from struct import iter_unpack, pack, unpack

from tools.research._avcam_mode_kernel import (
    DEFAULT_DEV, FLAGS, FRAME, GOT, Inputs, Machine, PATH_SHA,
    PRESETS_SHA, SELECTOR, SEQUENCE, SETTINGS, STATE, TABLE, TABLE_COUNT, TABLE_SHA, VECTOR,
    check, ensure_ready, linked, pinned, stock,
)

SLOTS, REPLIES = SEQUENCE + 0x18, SEQUENCE + 0x32
SETUP, ADVANCE, GATE, FINISHED = 0x63D3813E, 0x63D3812A, 0x638E85A0, 0x63D380FA
REPORT, POLL, CONSUME = 0x638E8430, 0x638E8444, 0x638E8518
INITIAL = (0x100, 0x200, 0x300, 0x400, 0x500, 0x600, 0x700, 0, 0x900, 0xA00, 0xB01, 0, 0xD00)
INITIAL_RECORD = pack("<6I26H", TABLE, TABLE_COUNT, 0, 0, 0, 0, *INITIAL, *([0] * 13))


@dataclass(frozen=True)
class Step:
    cursor: int
    mask: int
    targets: tuple[int, ...]


def parse(words: tuple[int, ...]) -> tuple[Step, ...]:
    """Decode a single pinned-build script, preserving unchanged slots across waits."""
    if not 1 <= len(words) <= 48:
        raise ValueError("Script length outside measured range")
    slots = list(INITIAL)
    steps = []
    for pos, word in enumerate(words):
        if not 0 <= word <= 0xFFFF:
            raise ValueError("Expected a halfword")
        if word & 0x8000:
            if word & 0x6000:
                raise ValueError("Reserved bits outside the 13 response slots")
            steps.append(Step(pos, word & 0x1FFF, tuple(slots)))
        else:
            slot = (word >> 8) - 1
            if not 0 <= slot < 13:
                raise ValueError(f"Unknown module at script offset {pos}")
            slots[slot] = word
    if not steps or steps[-1].cursor != len(words) - 1:
        raise ValueError("Script does not end at a wait marker")
    return tuple(steps)


def script(g: Machine, pointer: int, length: int) -> tuple[Step, ...]:
    if not (1 <= length <= 48 and 0x63E7EE20 <= pointer and pointer % 2 == 0 and pointer + 2 * length <= 0x63E82000):
        raise ValueError("Mode script outside the pinned table range")
    return parse(unpack(f"<{length}H", g.read(pointer, 2 * length)))


def directory(g: Machine, start: int, count: int):
    rows = tuple(iter_unpack("<4I", g.read(start, count * 16)))
    check(len({row[:2] for row in rows}), count, "unique lookup pairs")
    return rows


def reply_bytes(targets: tuple[int, ...], different: int) -> bytes:
    if len(targets) != 13 or not 0 <= different <= 0x1FFF:
        raise ValueError("Expected 13 response words and a 13-bit difference mask")
    return pack("<13H", *(value ^ ((different >> i) & 1) for i, value in enumerate(targets)))


def check_step(g: Machine, pointer: int, length: int, step: Step):
    check(g.kernel.words(SEQUENCE + 8, 4), [1, pointer, length, step.cursor], "selected position")
    check(g.read(SLOTS, 26), pack("<13H", *step.targets), "command array")
    check(g.run(FINISHED, SEQUENCE), int(step.cursor == length - 1), "terminal marker")


def pending(step: Step, replies: tuple[int, ...]) -> tuple[int, ...]:
    """Selected slots that differ from the replies currently held by the sequencer."""
    if len(replies) != 13:
        raise ValueError("Expected thirteen prior replies")
    return tuple(i for i, value in enumerate(replies)
                 if step.mask & (1 << i) and step.targets[i] != value)


def retained_gate(g: Machine, step: Step, old: tuple[int, ...], reverse: bool) -> tuple[tuple[int, ...], int]:
    """Check readiness before and after the original setter supplies only differing selected words."""
    g.vm.mem_write(REPLIES, pack("<13H", *old))
    missing = pending(step, old)
    check(g.run(GATE, SEQUENCE, budget=256), int(not missing), "retained replies")
    held = list(old)
    for j, slot in enumerate(reversed(missing) if reverse else missing, 1):
        held[slot] = step.targets[slot]
        g.run(REPORT, slot, held[slot], budget=32)
        check(g.run(GATE, SEQUENCE, budget=256), int(j == len(missing)), "remaining selected replies")
    check(g.read(REPLIES, 26), pack("<13H", *held), "retained array")
    return tuple(held), len(missing)


def directory_counts(entries) -> dict:
    """Keep row, storage and content counts separate, including repeated lists."""
    by_address = {}
    for pointer, words in entries:
        if pointer in by_address and by_address[pointer] != words:
            raise ValueError("A script pointer has inconsistent extents")
        by_address[pointer] = words
    unique = set(by_address.values())
    return dict(script_pointers=len(by_address), distinct_scripts=len(unique),
                waits_by_pointer=sum(len(parse(words)) for words in by_address.values()),
                waits_by_content=sum(len(parse(words)) for words in unique))


def exercise_scripts(g: Machine, reverse: bool) -> dict:
    """Replay the full directory. Each row starts from the same native initializer output."""
    start = g.read(SEQUENCE, 76)
    check(start, INITIAL_RECORD, "initial mode record")
    rows = directory(g, TABLE, TABLE_COUNT)
    counts, ids, masks = Counter(), set(), set()
    phases, entries = [], []
    history = Counter()
    for src, dst, pointer, length in reversed(rows) if reverse else rows:
        g.vm.mem_write(SEQUENCE, start)
        steps = script(g, pointer, length)
        entries.append((pointer, unpack(f"<{length}H", g.read(pointer, 2 * length))))
        previous = selected_only = (0,) * 13
        check(g.run(SETUP, SEQUENCE, src, dst), 1, "selected script")
        check(g.kernel.hits[0x63D3810A], 1, "native script reader")
        counts["assignments"] += length - len(steps)
        for i, step in enumerate(steps):
            if i:
                g.run(ADVANCE, SEQUENCE)
            check_step(g, pointer, length, step)
            ids.add(step.targets[0] & 255)
            masks.add(step.mask)
            before = g.read(SEQUENCE, 50)
            # Compare a complete previous reply array with a history
            # that supplies only the selected words different at each step.
            _, full_count = retained_gate(g, step, previous, reverse)
            selected_only, selected_count = retained_gate(g, step, selected_only, reverse)
            previous = step.targets
            history["empty_masks"] += int(step.mask == 0)
            history["full_ready"] += int(full_count == 0)
            history["selected_ready"] += int(selected_count == 0)
            history["full_missing"] += full_count
            history["selected_missing"] += selected_count
            history["changed_decisions"] += int(bool(full_count) != bool(selected_count))
            for different in (0, *(1 << k for k in range(13))):
                g.vm.mem_write(REPLIES, reply_bytes(step.targets, different))
                ready = not (different & step.mask)
                check(g.run(GATE, SEQUENCE, budget=256), int(ready), f"gate {src}/{dst}@{step.cursor}")
                if different:
                    counts["ignored" if ready else "required"] += 1
                else:
                    counts["waits"] += 1
            check(g.read(SEQUENCE, 50), before, "predicate side effects")
            phases.append((src, dst, pointer, length, step.cursor, step.mask))
        # Reselecting the same pointer must not restart at its first step.
        before = g.read(SEQUENCE, 76)
        check(g.run(SETUP, SEQUENCE, src, dst), 1, "unchanged request")
        check(g.read(SEQUENCE, 76), before, "unchanged cursor")
        check(g.run(SETUP, SEQUENCE, src, 0xFFFF), 0, "missing transition")
        check(g.read(SEQUENCE, 76), before, "missing request retained state")
    g.vm.mem_write(SEQUENCE, start)
    check(dict(counts), {"assignments": 3969, "waits": 854, "required": 2490, "ignored": 8612},
          "script census")
    distinct = directory_counts(entries)
    check(distinct, dict(script_pointers=235, distinct_scripts=190, waits_by_pointer=553,
                         waits_by_content=472), "directory counts")
    check(dict(history), dict(full_ready=29, selected_ready=22, full_missing=2241,
                              selected_missing=2489, empty_masks=22, changed_decisions=7),
          "retained response controls")
    check((len(masks), len(ids)), (81, 72), "masks and first-slot values")
    return dict(counts, **distinct, rows=len(rows), retention=dict(history),
                masks=len(masks), first_slot_values=len(ids),
                phases_sha256=sha256(b"".join(pack("<6I", *p) for p in sorted(phases))).hexdigest())


@dataclass(frozen=True)
class Route:
    source: int
    command: int
    previous: int
    destination: int
    path: int
    table_index: int
    first_mask: int

    @property
    def generation(self):
        return ((self.previous + 1) & 0xFFFFFFFF) or 1


PREVIEW = Route(0x77, 0x3003, 3, 2, 0x63E8261C, 246, 0x17F)
RECORD = Route(8, 0x3001, 5, 9, 0x63E82782, 320, 0x197F)
COLD = Route(0, 0x3003, 0, 2, 0x63E826A4, 275, 0x347)
COUNTER = 0x456789


def state(g: Machine) -> bytes:
    return g.read(STATE, 124) + g.read(FLAGS, 3)


def start_request(g: Machine, route: Route):
    """The mode and generation seeds are explicit prior-state inputs."""
    g.run(0x63D3D11E, FRAME, VECTOR)
    check(g.kernel.words(VECTOR, 4), [FRAME, FRAME + 0x948, FRAME + 0x994, FRAME + 0x266C], "frame vector")
    g.kernel.put(STATE + 8, route.previous, route.source, route.source)
    g.kernel.put(STATE + 0x28, route.source)
    check(g.run(0x638E81CC, route.source, route.command), 1, "admitted request")
    check(g.run(0x638E81CC, route.source, 0xFFFF), 0, "unknown request")
    receiver = stock.FIXTURE + 0x4800
    check(g.read(receiver, 0x30), bytes(0x30), "private caller")
    check(g.run(0x63D39796, receiver, route.command, budget=20000), 0, "mode request")
    check(g.word(STATE + 8), route.generation, "generation")
    check(g.word(SETTINGS + 0x18), route.generation, "settings generation")
    check(g.word(STATE + 0x2C), route.command, "pending request")
    pending = state(g)
    check(g.run(0x638E81CC, route.source, route.command), 0, "busy selector")
    check(g.word(FRAME + 0x18), 0, "stale frame input")
    g.run(0x638E82DC, VECTOR)
    check(g.kernel.hits[0x638E82F8], 1, "generation comparison")
    check(state(g), pending, "stale frame cannot consume the request")
    # Independent frame refresh interval. No lock or event service is answered.
    g.run(0x63BE072A, regs={4: FRAME}, end=0x63BE073C)
    check(g.read(FRAME, 0x948), g.read(SETTINGS, 0x948), "settings snapshot")
    g.run(0x639276E4, regs={4: GOT, 5: FRAME, 6: VECTOR, 7: 0, 10: 0x643334E8, 11: 0},
          end=0x63927770, budget=20000)
    for pc in (0x638E82DC, 0x63D381C0, 0x63D3813E, 0x638F54A4):
        check(g.kernel.hits[pc], 1, f"frame caller {pc:#x}")
    check(g.kernel.hits[0x638E8410], 12, "frame getter count")
    row_id = g.word(SLOTS, 2)
    check(g.word(FRAME, 2), row_id, "frame command")
    check(g.read(FRAME + 0x1018, 12), g.read(0x63E1F978 + (row_id & 255) * 12, 12), "CS row")
    check(g.word(STATE + 0x2C), 0, "request consumed")
    check(g.word(STATE + 0x10), route.destination, "next mode")
    return row_id


def all_responses(g: Machine, step: Step, reverse: bool) -> int:
    """Enumerate all subsets of mismatched slots in an isolated predicate call."""
    before = state(g)
    original = g.read(REPLIES, 26)
    count = 0
    masks = range(8192)
    for difference in reversed(masks) if reverse else masks:
        g.vm.mem_write(REPLIES, reply_bytes(step.targets, difference))
        result = g.run(GATE, SEQUENCE, budget=256)
        check(result, int(not (difference & step.mask)), "combined response mask")
        count += result
    g.vm.mem_write(REPLIES, original)
    check(state(g), before, "restored reply fixture")
    check(count, 1 << (13 - step.mask.bit_count()), "passing masks")
    return count


def consume(g: Machine, route: Route, *, timer: bool, channel: bool):
    """Run the original ulogio listener once for each queued diagnostic."""
    messages = [(2, pack("<BI", 3, route.command))]
    if route.destination == 2:
        messages.append((0, pack("<HHII", 4, 0x2001, 0, 0)))
    calls = [(pc, values[0]) for pc, values in g.calls]
    check(calls, [(0x635DD4BE, 0), (0x635DD432, 0 if timer else 0xFFFFFC04),
                  (0x635DD3E8, stock.QUEUE), (0x635DD3FA, 0)] * len(messages), "diagnostic calls")
    k = g.kernel
    expected_clock = COUNTER + stock.COUNTER_OFFSET if timer else 0
    check([(e["address"], e["width"], e["value"]) for e in k.clock_reads],
          [(stock.COUNTER_ADDRESS, 4, COUNTER)] * len(messages) if timer else [], "timer reads")
    if channel:
        # E9809 supplies a private 1 KiB type-2 ring for ID 60. Route the
        # two legitimate mode messages (ID 3) to that recorder as a fixture.
        k.put(stock.FIXTURE + 0x100 + 3 * 8, 3, stock.FIXTURE + 0x300)
    expected = b""
    for i, (kind, payload) in enumerate(messages):
        source = g.at(0x635DD3E8)[i][1]
        if not stock.POOL <= source <= stock.POOL + stock.POOL_SIZE - 24 - len(payload):
            raise ValueError(f"Message {i} outside original UIPC pool")
        check(g.read(source, 24 + len(payload)),
              pack("<6I", 0x30002, kind, len(payload), 0, expected_clock, 0) + payload,
              "queued record")
        k.consume()
        if channel:
            expected += pack("<4I", len(payload), 3, expected_clock, 0) + payload
        check(k.words(k.ring + 0x14, 1)[0], k.ring_start + len(expected), "ring cursor")
        check(k.words(k.ring + 0x1C, 1)[0], i + 1 if channel else 0, "ring count")
        check(g.read(k.ring_start, stock.RING_SIZE), expected.ljust(stock.RING_SIZE, b"\0"), "records")
    return dict(queued=len(messages), consumed=len(messages), recorded_bytes=len(expected),
                timestamp=expected_clock, timer_status=0 if timer else 0xFFFFFC04)


def follow(g: Machine, route: Route, reverse=False, *, exhaustive=True, channel=True, timer=False):
    """Run the original transition and advance it with explicitly supplied replies."""
    if timer:
        g.kernel.register_timer()
        g.kernel.set_counter(COUNTER)
    g.watch(0x635DD4BE, 0x635DD432, 0x635DD3E8, 0x635DD3FA)
    try:
        row_id = start_request(g, route)
    finally:
        g.stop_observing()
    src, dst, pointer, size = g.kernel.words(TABLE + 16 * route.table_index, 4)
    check((src, dst), (route.source, route.destination), "transition identity")
    steps = script(g, pointer, size)
    check(steps[0].mask, route.first_mask, "initial selected responses")
    path = g.word(SELECTOR + 8)
    check(path, route.path, "selected path")
    check((g.word(path, 2), g.word(path + 2, 2)), (1, dst), "one-hop path")
    check(g.read(FLAGS, 3), bytes((0, 1, 1)), "busy and applied")
    passed = all_responses(g, steps[0], reverse) if exhaustive else None

    for n, step in enumerate(steps):
        check_step(g, pointer, size, step)
        if not n:
            no_response = state(g)
            g.run(POLL)
            check(state(g), no_response, "no response cannot complete")
            # With only module one stale, the original polling worker must
            # hold the same position, including at the E0550 step-12 gate.
            replies = g.read(REPLIES, 26)
            g.vm.mem_write(REPLIES, pack("<13H", 0x100, *step.targets[1:]))
            delayed = state(g)
            g.run(POLL)
            check(state(g), delayed, "first module still reports 0x0100")
            g.vm.mem_write(REPLIES, replies)
        if route == COLD and step.cursor == 26:
            # Mask 0x004 already matches the previous response. The
            # original poll advances to cursor 28 with no new reports.
            previous = g.read(REPLIES, 26)
            check((step.mask, pending(step, unpack("<13H", previous))), (4, ()), "module three ready")
            g.run(POLL)
            check((g.word(SEQUENCE + 20), g.read(REPLIES, 26)), (28, previous), "retained module three")
            check(g.kernel.hits[REPORT], 0, "fresh report at cursor 26")
        else:
            # No worker is implemented on the host. Exercise the original
            # response setter with explicit matching inputs for this command.
            for slot, token in enumerate(step.targets):
                g.run(REPORT, slot, token, budget=32)
            check(g.read(REPLIES, 26), g.read(SLOTS, 26), "matching responses")
            g.run(POLL)
        if n + 1 < len(steps):
            check(g.word(STATE + 4), 0, "no intermediate completion")
    check(g.read(FLAGS, 3), bytes(3), "released flags")
    check([g.word(STATE + off) for off in (0, 12, 16, 40)], [dst] * 4, "current modes")
    check(g.run(CONSUME), route.command, "one completion")
    check(g.run(CONSUME), 0, "completion consumed")
    logs = consume(g, route, timer=timer, channel=channel)
    g.check_preset()
    return dict(source=src, command=route.command, generation=route.generation, destination=dst,
                path=hex(path), script=hex(pointer), steps=len(steps), first_image=hex(row_id),
                passing_masks=passed, state_sha256=sha256(state(g)).hexdigest(),
                diagnostic=logs)


def collect_replies(g: Machine, name: str, data: bytes, route: Route, changed: int | None):
    """The HS task reads individual producer fields. Do not copy the destination array."""
    from tools.research._avcam_mode_paths import correlate, part

    def supply(address, width):
        value = part(data, address, width)
        g.vm.mem_write(address, value)
        return int.from_bytes(value, "little")

    slots = unpack("<13H", g.read(SLOTS, 26))
    before = state(g)
    # Live buffers differ even between the two E8146 recording samples.
    buffer_a, buffer_b, buffer_c = ((0x643AF874, 0x64362244, 0x64409C7C) if name == "rec60a"
                                    else (0x643AE684, 0x64361390, 0x64409C5C))
    for offset, target in ((0x3C, 0x641F392C), (0x40, buffer_a), (0x48, buffer_b), (0x50, buffer_c)):
        check(supply(VECTOR + offset, 4), target, "producer pointer")
    check(supply(0x64333576, 2), 0, "source override flags")
    supply(0x642FEA94, 4)
    sources = {
        0: 0x64351F28, 2: 0x64353570, 1: 0x641F3940, 3: buffer_a, 4: 0x643547CC, 6: buffer_b,
        8: 0x6435415C, 10: 0x64354166, 9: buffer_c, 11: 0x642FEA30, 12: 0x64354168,
    }
    for slot, address in sources.items():
        check(supply(address, 2), slots[slot], "sampled producer")
    check(g.word(FRAME + 10, 2), slots[5], "frame-derived slot five")
    if changed is not None:
        # A stale first module and an incorrect final module have different
        # effects because the two terminal masks differ in bit 12.
        g.vm.mem_write(sources[changed], pack("<H", 0x100 if changed == 0 else slots[changed] ^ 1))
    g.vm.mem_protect(0x64542000, 4096, stock.RW)
    g.vm.mem_protect(0x64354000, 4096, stock.RW)
    enabled = name == "rec60a"
    phase, index, request = (FRAME + offset for offset in (0x3268, 0x3269, 0x3270))
    check((supply(0x64542A58, 4), supply(0x64542A64, 4), supply(phase, 1), supply(index, 1),
           supply(request, 1)), (8, 7 if enabled else 0, 4, 3 if enabled else 0, int(enabled)), "HS phase")
    check(state(g), before, "report fixtures changed sequencer state")
    hs_regs = {5: GOT, 6: 0x6442EC68}
    if not enabled:
        g.run(0x63926ADA, regs={4: 0, **hs_regs}, end=0x63926C94)
        check(g.kernel.hits[REPORT], 0, "no reports while request is clear")
        check(state(g), before, "inactive request")
        # Six explicitly entered interrupt prefixes, not an interrupt source
        # or a time interval. No external service is reached in this prefix.
        for tick in range(1, 7):
            g.run(0x63925480, 0, end=0x639254CE, budget=150)
            check((g.word(0x64542A64), g.word(index, 1), g.word(request, 1)),
                  (tick, tick // 2, int(tick == 6)), "HS prefix")
        check(state(g), before, "interrupt prefix changed sequencer state")
    g.watch(REPORT)
    try:
        g.run(0x63926ADA, regs={4: g.word(index, 1), **hs_regs}, end=0x63926C78, budget=18000)
    finally:
        g.stop_observing()
    expected = list(slots)
    if changed is not None:
        expected[changed] = 0x100 if changed == 0 else slots[changed] ^ 1
    order = (0, 2, 1, 3, 4, 6, 8, 10, 9, 11, 5, 12)
    check([args[:2] for args in g.at(REPORT)], [(i, expected[i]) for i in order], "sampled reports")
    check(g.read(REPLIES, 26), pack("<13H", *expected), "HS stored replies")
    check((g.kernel.hits[0x63D380F6], g.kernel.hits[0x63D38228], g.kernel.hits[POLL]),
          (12, 1, 1), "response writer and poll")
    complete = changed is None or not (route.first_mask & (1 << changed))
    check(g.read(FLAGS, 3), bytes(3) if complete else bytes((0, 1, 1)), "HS state")
    check(g.run(CONSUME), route.command if complete else 0, "observed completion")
    check(g.run(CONSUME), 0, "one-shot completion")
    if changed is None:
        correlate(data, name, g)
    return dict(prefixes=0 if enabled else 6, reports=len(order), complete=complete)


def history_replies(inputs: Inputs, captures: dict[str, bytes], reverse: bool, timer: bool) -> dict:
    results = {}
    for name in sorted(captures, reverse=reverse):
        route = PREVIEW if name == "preview60" else RECORD
        for change in (None, 0, 12):
            g = Machine(inputs)
            g.initialize()
            if timer:
                g.kernel.register_timer()
                g.kernel.set_counter(COUNTER)
            start_request(g, route)
            results[f"{name}/{change if change is not None else 'saved'}"] = collect_replies(
                g, name, captures[name], route, change)
            g.check_preset()
            del g
            gc.collect()
    return results


def verify(inputs: Inputs, *, history: Path | None, timer: bool, reverse: bool):
    from tools.research import _avcam_mode_paths as historical

    if timer:
        pinned(inputs.dev / stock.KMOD_RVA / "utimer.ko", 20156, stock.PINS["utimer.ko"])
    captures = ({name: historical.capture(history, name, inputs) for name in historical.CAPTURES}
                if history is not None else {})
    # Each initializer sees a fresh original provider and a read-only preset.
    for name in sorted(inputs.presets, reverse=reverse):
        guest = Machine(inputs, name)
        guest.initialize()
        guest.check_preset()
        del guest
        gc.collect()
    guest = Machine(inputs)
    guest.initialize()
    scripts = exercise_scripts(guest, reverse)
    check(scripts["phases_sha256"], "c46d4ac45bb26ecbdcd850bc6e27fb00a0ad1848e917fa661154f0514d3c57e4",
          "script positions")
    guest.check_preset()

    cases = {"startup": COLD, "preview": PREVIEW, "recording": RECORD,
             "wrap": replace(PREVIEW, previous=0xFFFFFFFF), "no_channel": PREVIEW}
    routes = {}
    for label in sorted(cases, reverse=reverse):
        guest = Machine(inputs)
        guest.initialize()
        routes[label] = follow(guest, cases[label], reverse, exhaustive=label not in ("wrap", "no_channel"),
                               channel=label != "no_channel", timer=timer)
        if label == "preview" and captures:
            historical.correlate(captures["preview60"], "preview60", guest)
        if label == "recording" and captures:
            for name in ("rec60a", "rec60b"):
                historical.correlate(captures[name], name, guest)
        del guest
        gc.collect()
    check(routes["no_channel"]["state_sha256"], routes["preview"]["state_sha256"],
          "recording the diagnostic changed the selector")
    saved = historical.audit(inputs, captures, reverse) if captures else None
    if history is not None:
        saved["hs_reports"] = history_replies(inputs, captures, reverse, timer)
        for name, original in captures.items():
            check(historical.capture(history, name, inputs), original, f"{name} after verification")
    again = ensure_ready(inputs.dev)
    check(again.image, inputs.image, "updater after verification")
    for name, data in inputs.presets.items():
        check(again.presets[name], data, "preset after verification")
    return dict(avcam_sha256=linked.AVCAM_SHA256, presets=len(inputs.presets), presets_sha256=PRESETS_SHA,
                paths_sha256=PATH_SHA, directory_sha256=TABLE_SHA, scripts=scripts,
                routes=routes, timer_counter=COUNTER if timer else None, history=saved)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dev", type=Path, default=DEFAULT_DEV, help="updater's 0700_part_image/dev")
    parser.add_argument("--history", type=Path, help="optional E8146 dfeout-qemu-8143 directory")
    parser.add_argument("--timer-counter", action="store_true", help="register utimer and supply a fixed guest count")
    parser.add_argument("--reverse", action="store_true", help="reverse preset, transition and path order")
    parser.add_argument("--s1", action="store_true", help="run only the S1 experiment (includes the timer counter)")
    args = parser.parse_args(argv)
    try:
        inputs = ensure_ready(args.dev)
        if args.s1:
            from tools.research import _avcam_mode_s1

            report = _avcam_mode_s1.verify(inputs, args.history, args.reverse)
        else:
            report = verify(inputs, history=args.history, timer=args.timer_counter, reverse=args.reverse)
    except (OSError, ValueError, stock.ReplayBoundary) as error:
        parser.error(str(error))
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
