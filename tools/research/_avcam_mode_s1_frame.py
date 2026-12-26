"""E1300020. Python glue for bounded Unicorn windows in the S1 frame and EC workers."""

from __future__ import annotations

from itertools import product
from struct import pack

import unicorn as uc
from unicorn import arm_const as arm

from tools.research._avcam_mode_kernel import FRAME, GOT, VECTOR, Machine, check, stock

A, SUB = FRAME + 0x266C, FRAME + 0x994
WORK, SENSOR, CODES = 0x643F0F38, 0x643ED99C, 0x643EBB5C
BANK, GROUP, STAGE = 0x643F07BC, 0x643EC174, 0x643EB840
LOW, HIGH = 0x13E8, 0x14E8
SECONDARY, FLAG, COMPARISON = 0x6434C998, 0x6435000C, 0x64354470
PHASE_OBJECT = 0x6434C3C8
AGE, ACTIVE = 0x6449E19A, 0x64565134
DESCRIPTORS = {3: 0x64565138, 4: 0x645651BC, 5: 0x645650A0}
HANDLERS = {3: 0x63BB3B81, 4: 0x63DBDEE3, 5: 0x63BB25C1}
AUX_OFFSETS = (4, 16, 20, 24, 28, 32)
# Prior-state inputs from the E8146 preview. These include supporting lens
# descriptors, the existing imager key and the prior EC descriptor.
WORDS = {
    0x641EACDC: 2,
    0x641EACE0: 11,
    0x641EACEC: 0x641EE14C,
    0x641EACF0: 1,
    0x641EAD1C: 0x641EACCC,
    0x641EE150: 12,
    0x641EE158: 2,
    0x641EE168: 0x63CE3C29,
    0x641EE16C: 0x641EE178,
    0x642A80F4: 1,
    0x642A8134: 0x642A8168,
    0x642A8168: 0x644FC380,
    0x642FDB9C: 0x63E18438,
    0x6431D644: 1,
    0x6431D5AC: 4,
    VECTOR + 0x3C: 0x641F392C,
    VECTOR + 0x64: 0x641F3AD4,
    VECTOR + 0x80: 0x643E7A20,
    0x641F3B2C: FRAME,
    0x641F39B0: 1,
    0x6434CB50: 3,
    0x6434CB60: 3,
    FRAME + 0xA64: 3,
    FRAME + 0xB20: 3,
    FRAME + 0xA24: 4,
    ACTIVE: DESCRIPTORS[3],
    VECTOR + 0x38: 0x643E72D8,
}
BYTES = {0x6434CB68: 1, SUB + 0x174: 1, 0x645911BF: 0, 0x6442F728 + 0xCA: 1, 0x64353C28 + 15: 1}


def auxiliary(g):
    return tuple(g.word(A + off) for off in AUX_OFFSETS)


def setup(g: Machine):
    for page in (
        0x6416E000,
        0x6416F000,
        0x64170000,
        0x64171000,
        0x64177000,
        0x64178000,
        0x641E5000,
        0x641F5000,
        0x642A8000,
        0x64353000,
        0x643AA000,
        0x643E8000,
        0x643E9000,
        0x643EB000,
        0x643EC000,
        0x643ED000,
        0x643EE000,
        0x643EF000,
        0x643F0000,
        0x643F1000,
        0x643F2000,
        0x643F3000,
        0x64412000,
        0x64413000,
        0x6443F000,
        0x64487000,
        0x6448B000,
        0x6448C000,
        0x64493000,
        0x6449A000,
        0x6449C000,
        0x6449D000,
        0x6449E000,
        0x6449F000,
        0x644A0000,
        0x644D1000,
        0x6455E000,
        0x64565000,
        0x64590000,
        0x64591000,
    ):
        g.vm.mem_protect(page, 4096, stock.RW)
    for address, value in WORDS.items():
        g.kernel.put(address, value)
    for address, value in BYTES.items():
        g.vm.mem_write(address, bytes([value]))
    g.run(0x6378F4C4, 0x641E42A4, 0)
    g.run(0x63CDDB74, 0x641E46D4, 0x641E42A4)
    check((g.word(0x641E46D4), g.word(0x641E42A4)), (0x641E42A4, 0x644FB4A0), "imager dispatch")
    # Start with the settled preview reply and the observed scalar inputs.
    g.vm.mem_write(A, pack("<H", 0x302))
    g.kernel.put(WORK, 0x3020302, 0x3020000, 0x303)
    g.kernel.put(WORK + 0x208, 4)
    g.kernel.put(WORK + 0x6E8, 2)
    g.vm.mem_write(SENSOR + 0xF3C, b"\x05")
    g.vm.mem_write(SENSOR + 0xC1E, b"\x01")
    g.watch(0x63B96EF0, 0x63B79DA8, 0x63DB8E46, 0x63DB5676)


def transition(g: Machine, command: int, previous: int, expected: int):
    check(g.word(ACTIVE), DESCRIPTORS[previous], "prior EC state")
    g.vm.mem_write(WORK, pack("<H", command))
    g.run(0x63BB2C40, WORK)
    check(g.kernel.hits[g.word(DESCRIPTORS[previous] + 20) & ~1], 1, "state-specific EC branch")
    check(g.read(WORK + 8, 2), bytes([expected, previous]), "current and previous EC indices")
    check(
        (g.word(ACTIVE), g.word(g.word(ACTIVE) + 12)),
        (DESCRIPTORS[expected], HANDLERS[expected]),
        "EC method selected",
    )


def record_codes(index: int, change: int | None):
    """The measured bank inputs and an optional one-field counterfactual."""
    values = [LOW] * 8
    values[5] = HIGH
    if index == 4:
        values[0] = HIGH
    if change is not None:
        values[change] = 0x15E8
    return values


def records(values):
    return b"".join(pack("<4H", 4096, 4096, v, 2304) for v in values)


def history_fields():
    """Additional E8146 preview operands, separate from the constructor fixture."""
    codes = record_codes(3, None)
    return {
        **{p: pack("<I", v) for p, v in WORDS.items()},
        **{p: bytes([v]) for p, v in BYTES.items()},
        A: pack("<H", 0x302),
        WORK + 0x208: pack("<I", 4),
        WORK + 0x6E8: pack("<I", 2),
        SENSOR + 0xC1E: b"\x01",
        SENSOR + 0xF3C: b"\x05",
        BANK + 0x200: records(codes[:4]),
        BANK + 0x280: records(codes[4:]),
        PHASE_OBJECT + 20: pack("<I", 0x17),
        SECONDARY: pack("<4I", FRAME, FRAME + 0x948, SUB, A),
        SECONDARY + 0x24: pack("<2I", FLAG, COMPARISON),
        SUB + 0x21A: b"\x01",
        SUB + 0x46E: b"\x01",
        FLAG + 8: b"\x00",
    }


def calculate(g: Machine, command: int, index: int, change: int | None = None):
    """Execute the actual transfer and lane selection from two QEMU input groups."""
    k = g.kernel
    values = record_codes(index, change)
    first, second = records(values[:4]), records(values[4:])
    g.vm.mem_write(BANK + 0x200, first)
    g.vm.mem_write(BANK + 0x280, second)
    g.calls.clear()
    # Read immediately after memcpy, before the original +0x8df restoration.
    copied = []

    def observe(vm, pc, width, data):
        copied.append(g.read(SENSOR, 0xC16) == g.read(WORK, 0xC16))

    hook = g.vm.hook_add(uc.UC_HOOK_CODE, observe, begin=0x63B96EF4, end=0x63B96EF4)
    try:
        g.run(0x63B8D0F4, VECTOR, budget=30000)
    finally:
        g.vm.hook_del(hook)
    check(copied, [True], "timer input copy")
    check([r[:3] for r in g.at(0x63B96EF0)], [(SENSOR, WORK, 0xC16)], "worker copy call")
    check(g.at(0x63B79DA8), [(GROUP + 0x13E, BANK + 0x280, 32, 1)], "enabled second bank copy")
    check(g.read(GROUP + 0x114, 32), first, "first record bank")
    check(g.read(GROUP + 0x13E, 32), second, "second record bank")
    check(g.read(GROUP + 0x1CC, 32), second, "staged bank")
    check((k.hits[0x63B7A038], k.hits[0x6393FF0C]), (int(index == 4), 0), "first bank adjustment")
    check([(r[0], r[2]) for r in g.at(0x635DD43C)], [(0xE0218, 0)] * 4, "nonblocking ancillary polls")
    check([r[0] for r in g.at(0x635DD44E)], [0xFFFFFC02] * 4, "empty ancillary queue")
    for name in ("liro_osal_rcv_msg_tmo", "osal_rcv_msg_tmo", "liro_disable_hook", "liro_enable_hook"):
        check(k.hits[k.symbols[name]], 4, "ancillary " + name)
    check(
        (k.hits[k.symbols["osal_snd_msg"]], k.hits[k.symbols["osal_free_msg"]]),
        (0, 0),
        "no unobserved ancillary messages",
    )
    check((g.word(SENSOR, 2), g.word(SENSOR + 8, 1)), (command, index), "timer input identity")
    check(g.word(SENSOR + 0x720, 1), g.word(WORK + 0x720, 1), "retained response gate")

    # Confirm the two writes in the one-field controls. Keep the positive
    # cycles independent of this extra observer (see E1300020).
    stores = []

    def record_store(vm, op, address, width, value, data):
        stores.append((vm.reg_read(arm.UC_ARM_REG_PC), address, width, value))

    witness = None
    if change is not None:
        witness = g.vm.hook_add(uc.UC_HOOK_MEM_WRITE, record_store, begin=CODES + 0x388, end=CODES + 0x38F)
    try:
        g.run(0x63B8D234, VECTOR, end=0x63B8D28C, budget=30000)
    finally:
        if witness is not None:
            g.vm.hook_del(witness)
    check(
        [k.hits[p] for p in (0x63B76EC0, 0x63B7910A, 0x63B79148, 0x63B7915E, 0x63DB5748, 0x6393FF0C)],
        [1, 1, 1, 1, 3, 0],
        "three original lookups",
    )
    check(
        (g.word(STAGE + 4, 1), g.read(STAGE + 0x23C, 32), g.read(CODES + 0x440, 32)),
        (index, second, second),
        "second bank handoff",
    )
    offset = (index - 3) * 8
    picks = g.at(0x63DB8E46)
    check(len(picks), 3, "independent lane selections")
    check(picks[:2], [(p + 32, p + offset, 8, p) for p in (GROUP + 0x1CC, CODES + 0x440)], "EC lane addresses")
    check(g.read(CODES + 0x460, 8), second[offset : offset + 8], "selected record")
    check((picks[2][0], picks[2][2:]), (CODES + 0x488, (8, CODES + 0x468)), "separate neighboring destination")
    check(g.read(CODES + 0x488, 8), g.read(picks[2][1], 8), "neighbor copied")
    # Predict arguments from input fields and compare only after guest execution.
    active, pending = {3: (0, 1), 4: (2, 2), 5: (2, 1)}[index]
    ids = (active, index + 1, 5, pending)
    codes = tuple(values[i] for i in ids)
    check(
        g.at(0x63DB5676),
        [(v, 0, 0, CODES + off) for v, off in zip(codes, (0x33C, 0x388, 0x38C))],
        "scalar selection",
    )
    check(g.word(CODES + 12, 2), codes[3], "fourth code source")
    counts = [{LOW: 4, HIGH: 2, 0x15E8: 1}[v] for v in codes]
    check(k.words(CODES + 0x33C, 2), [counts[0], 0], "first conversion")
    check(k.words(CODES + 0x388, 2), counts[1:3], "two floor conversions")
    if change is not None:
        check(
            stores,
            [(0x63DB5748, CODES + 0x388 + 4 * i, 4, n) for i, n in enumerate(counts[1:3])],
            "two original floor stores",
        )
    return codes


def publish(g: Machine, index: int):
    k = g.kernel
    k.put(stock.SP + 0x20, SENSOR, A)
    g.run(0x63B9DC38, VECTOR, 0, CODES, 0, end=0x63B9DD52)
    check((k.hits[0x63B9DD24], k.hits[0x63B9DD32]), (1, 1), "ordinary EC floor stores")
    # Separate window. The intervening calculation is not executed here.
    k.put(stock.SP + 0xFC, 0x643EC404)
    g.run(0x63B9F314, regs={4: SENSOR, 5: A, 6: CODES, 9: VECTOR}, end=0x63B9F3DE)
    check((k.hits[0x63DB5748], k.hits[0x63B9F3D4]), (1, 1), "pending count conversion")
    check(g.at(0x63DB5676)[-1][:3], (LOW, 0, 0), "fourth lookup")
    check(auxiliary(g), (4, 0, 2 if index == 4 else 4, 4, 0, 2), "six EC outputs")


def consume(g: Machine, expected: int):
    """Independent main-worker intervals. The active selector supplies the count input."""
    sp = stock.SP - 0x600
    alt = bool(g.word(FRAME + 0x101A, 1) & 0x80)
    g.run(0x63927B44, regs={4: GOT, 5: FRAME}, end=0x63927C80)
    check((g.kernel.hits[0x63927BBA], g.word(FRAME + 0xEB8)), (0, 0) if alt else (1, 2), "monitor rate and hint")
    g.run(0x638FADA4, VECTOR, sp + 0x430, sp + 0x42C)
    hits = g.kernel.hits
    check((hits[0x638FADC2], hits[0x638FADCA]), (int(alt), int(not alt)), "source branch")
    check(g.kernel.words(sp + 0x42C, 2), [0, 4], "selected pair")
    g.kernel.execute(
        0x63928ABD,
        registers={arm.UC_ARM_REG_SP: sp, arm.UC_ARM_REG_R4: GOT, arm.UC_ARM_REG_R10: 0x643334E8},
        budget=30000,
        bracket=(0x63928C66, "after third store"),
        expected_stop="after third store",
    )
    hits = g.kernel.hits
    check((hits[0x63928C2A], hits[0x63928C30]), (int(alt), int(not alt)), "floor branch")
    check(
        [hits[pc] for pc in (0x638FB4E0, 0x63928AE8, 0x63928B74, 0x63928C32, 0x63928C62, 0x6393FF0C)],
        [2, 1, 1, 1, 1, 0],
        "clamps and stores",
    )
    values = tuple(g.word(FRAME + off) for off in (0xA44, 0xA50, 0xED0))
    check(values, (4, 4, expected), "three frame words")
    return values


def process(g: Machine, run_report, old: int, prior_index: int, index: int, changed: bool, expected: int):
    """Run the EC decision and report. The phase of the incoming tag is a fixture."""
    command = g.word(FRAME + 2, 2)
    previous = g.word(A, 2)
    g.vm.mem_write(WORK, pack("<HH", command, old))
    g.vm.mem_write(WORK + 6, pack("<H", previous))
    tag = (g.word(WORK + 0x7F8, 1) + int(changed)) & 255
    g.vm.mem_write(0x6449DF12, bytes([tag, 1]))
    g.run(0x63B8BE20, regs={4: 0x6449D481, 7: WORK, 8: 0}, end=0x63B8BEDE)
    check((g.word(WORK + 11, 1), g.word(WORK + 0x7F8, 1)), (int(changed), tag), "incoming tag comparison")
    transition(g, command, prior_index, index)
    g.run(0x63BA3AD8, regs={4: WORK, 6: 0x643F07BC, 8: 0x643E89F4}, end=0x63BA3B08)
    check(g.kernel.hits[0x63B9C640], 1, "strict age comparison")
    calculate(g, command, index)
    source, result = stock.SP + 0x1C, stock.SP + 0xD8
    g.vm.mem_write(source, bytes(0xD4))
    check(g.word(SENSOR + 0xF3C, 1), 5 if old == 0x302 else 0, "prior report state")
    _, hits = run_report(
        0x63B8D3CE,
        regs={4: GOT, 5: SENSOR, 6: VECTOR, 7: 0x643EE954, 8: source, 9: 0x643EB840, 10: A},
        end=0x63B8D40C,
    )
    check(
        [hits[p] for p in (0x63BB2D00, 0x63BB3028, 0x63DBDBF6, 0x63DBDC18, 0x6393FF0C)],
        [1, 1, 1, 1, 0],
        "three original report calls",
    )
    check(g.word(SENSOR + 0xF3C, 1), 5 if command == 0x302 else 0, "new report state")
    check(hits[0x63BB33B6], int(command == 0x302 and g.word(WORK + 0x720, 1) == 1), "release store")
    check(
        (g.word(source, 2), g.word(result, 2), g.word(source + 15, 1), g.word(A, 2)),
        (command, expected, g.word(WORK + 0x720, 1), expected),
        "EC response and gate",
    )
    publish(g, index)
    g.run(0x63926B06, regs={7: 0x643334E8}, end=0x63926B28)
    check(g.kernel.hits[0x63926B20], 1, "HS reads EC, no override")
    check(g.word(0x64330636, 2), expected, "actual HS slot 2")


def age_result(age, scale, changed, inhibit):
    """Independent prediction for mode 0, thresholds 3*max(1, scale) and 30."""
    return int(age > 30 or (age > 3 * max(1, scale) and changed == 1 and not inhibit))


def controls(g: Machine, reverse: bool):
    matrix = {}
    transitions = list(product((3, 4, 5), (0x302, 0x303, 0x304)))
    for previous, ec in reversed(transitions) if reverse else transitions:
        expected = 3 if ec == 0x302 else 4 if ec == 0x303 else 3 if previous == 3 else 5
        g.kernel.put(ACTIVE, DESCRIPTORS[previous])
        g.vm.mem_write(WORK + 8, bytes([previous]))
        transition(g, ec, previous, expected)
        matrix[f"{previous}:{ec:#x}"] = expected
    lanes = {}
    changes = list(product((3, 4, 5), range(8)))
    for index, change in reversed(changes) if reverse else changes:
        command = index + 0x2FF
        g.kernel.put(WORK, command | 0x3020000, 0x3020000, index | 0x300)
        codes = calculate(g, command, index, change)
        lanes[f"{index}:{change}"] = [n for n, v in enumerate(codes) if v == 0x15E8]
    cases = list(product((0, 1, 2, 4, 9, 10, 11), (0, 1), (0, 1), range(32)))
    yes = 0
    for scale, tag, block, previous in reversed(cases) if reverse else cases:
        g.kernel.put(WORK, 0x3020302)
        g.kernel.put(WORK + 0x208, scale)
        g.vm.mem_write(WORK + 11, bytes([tag]))
        g.vm.mem_write(WORK + 0xBCB, bytes([block]))
        g.vm.mem_write(AGE, bytes([previous]))
        value = g.run(0x63B9C5E4, WORK)
        check(
            (value, g.word(AGE, 1)), (age_result(previous + 1, scale, tag, block), previous + 1), "age predicate"
        )
        yes += value
    return {
        "transitions": matrix,
        "record_fields": lanes,
        "age_cases": len(cases),
        "eligible": yes,
        "source_tests": source_tests(g, reverse),
        "publication_tests": publication_tests(g, reverse),
        "hs": hs_tests(g, reverse),
    }


def publication_tests(g: Machine, reverse: bool):
    """Separate the two EC producer maxima from the later MAIN selection."""
    k = g.kernel
    cases = list(product((3, 4, 5), (0, 1), (1, 2, 3, 4, 5), (2, 4)))
    replaced = alternate = fallback = 0
    for index, enable, minimum, normal in reversed(cases) if reverse else cases:
        g.vm.mem_write(SENSOR + 8, bytes([index]))
        g.vm.mem_write(0x6442F728 + 0xCA, bytes([enable]))
        g.vm.mem_write(0x64353C28 + 15, bytes([minimum]))
        k.put(CODES + 0x33C, 4, 0)
        k.put(CODES + 0x388, normal, 2)
        k.put(stock.SP + 0x20, SENSOR, A)
        g.run(0x63B9DC38, VECTOR, 0, CODES, 0, end=0x63B9DD52)
        first = max(normal, minimum) if index in (4, 5) else normal
        expected = (first, max(minimum, 2)) if enable else (4, 4)
        check((g.word(A + 0x14), g.word(A + 0x20)), expected, "EC lower-bound publication")
        ge_first = int(enable and index != 3 and minimum >= normal)
        ge_second = int(enable and minimum >= 2)
        check(
            [k.hits[pc] for pc in (0x63B9DD18, 0x63B9DD2E, 0x63B9DD32, 0x63B9DD36, 0x6393FF0C)],
            [ge_first, ge_second, enable - ge_second, 1 - enable, 0],
            "independent unsigned comparisons",
        )
        replaced += ge_first
        alternate += ge_second
        fallback += 1 - enable
    return {"cases": len(cases), "first_hs": replaced, "second_hs": alternate, "fallback": fallback}


def source_tests(g: Machine, reverse: bool):
    """Distinguish both active pairs and both floors, even when the real operands tie."""
    scratch = stock.FIXTURE + 0x7400
    inputs = list(product((2, 4, 6), repeat=2))
    bounds = list(product(range(1, 7), range(1, 7), (0, 1)))
    gains = overrides = 0
    for cmd in (0x103, 0x111, 0x102) if reverse else (0x102, 0x111, 0x103):
        g.run(0x638F54A4, cmd, FRAME + 0x1018)
        alt = cmd == 0x111
        for rate, eye in product((0, 1), repeat=2):
            g.kernel.put(FRAME + 0xBC, rate, 0, 0, eye)
            g.run(0x63927B44, regs={4: GOT, 5: FRAME}, end=0x63927C80)
            loads = int(not alt and not eye)
            check(
                (g.kernel.hits[0x63927BBA], g.word(FRAME + 0xEB8)),
                (loads, 2 * loads * (1 - rate)),
                "rate/eye matrix",
            )
            # The captured pair is (4,0) in both branches. Below the
            # original >1 comparison only hint 2 can change these inputs.
            for active in (1, 4):
                g.kernel.put(A + 4, active, 0, 0, 0, 1, active, 0, 1)
                g.run(0x638FADA4, VECTOR, scratch, scratch + 4)
                promoted = int(active == 1 and loads and not rate)
                check(
                    (g.kernel.hits[0x638FADDC], g.kernel.hits[0x638FADE0]),
                    (int(active == 1), promoted),
                    "hint threshold and exact value",
                )
                check(g.kernel.words(scratch, 2), [active + promoted, 0], "active count after hint")
        # Give the two equal captured counts different values, with both
        # lower bounds set to one to expose the new/previous decision.
        for use_new, (current, prior) in product((0, 1), ((1, 4), (4, 1))):
            g.kernel.put(FRAME + 0xA44, current)
            g.kernel.put(FRAME + 0xA24, prior)
            g.kernel.put(FRAME + 0x954, 0)
            g.kernel.put(FRAME + 0xED8, 0)
            g.vm.mem_write(FRAME + 0xECD, bytes([use_new]))
            g.run(0x63928BCE, regs={4: GOT}, end=0x63928C66)
            check((g.kernel.hits[0x63928BD8], g.kernel.hits[0x63928BDE]), (use_new, 1 - use_new), "active input")
            check(g.word(FRAME + 0xED0), min(2, current if use_new else prior), "cap before the floor")
        g.kernel.put(FRAME + 0xA44, 4)
        g.kernel.put(FRAME + 0xA24, 4)
        for first, second in reversed(inputs) if reverse else inputs:
            g.kernel.put(A + 4, first, 0, 0, 1, 4, second, 2, 2)
            g.run(0x638FADA4, VECTOR, scratch, scratch + 4)
            check(g.kernel.words(scratch, 2), [second, 2] if alt else [first, 1], "unequal source pairs")
        for normal, other, odd in reversed(bounds) if reverse else bounds:
            g.kernel.put(A + 20, normal, 4, 0, other)
            g.kernel.put(FRAME + 0x954, 0)
            g.kernel.put(FRAME + 0xED8, odd)
            g.run(0x63928BCE, regs={4: GOT}, end=0x63928C66)
            floor = other if alt else normal
            n = max(2, floor)
            check(g.word(FRAME + 0xED0), 1 if odd else n + (n & 1), "floor, rounding and parity")
            gains += int(n > 2 and not odd)
            overrides += odd
    threshold = {}
    for value, expected in ((0x13E7, 5), (0x13E8, 4), (0x13E9, 4), (0x14E7, 3), (0x14E8, 2), (0x14E9, 2)):
        g.kernel.put(stock.SP, scratch + 4, 0, 0)
        g.run(0x63DB5676, value, 0, 0, scratch)
        check(g.kernel.words(scratch, 2), [expected, 0], "threshold endpoint")
        threshold[hex(value)] = expected
    return {
        "pairs": 3 * len(inputs),
        "bounds": 3 * len(bounds),
        "floors_above_two": gains,
        "odd": overrides,
        "rate_eye": 12,
        "hint_threshold": 24,
        "active_input": 12,
        "thresholds": threshold,
    }


def hs_tests(g: Machine, reverse: bool):
    """Check the phase latch, HS inputs and independent ZAF comparison windows."""
    k = g.kernel
    secondary, flag, table = SECONDARY, FLAG, COMPARISON
    # Pins from the comparison profile. Only the consumed vector slots are supplied.
    g.vm.mem_protect(0x64354000, 4096, stock.RW)
    k.put(secondary, FRAME, FRAME + 0x948, SUB, A)
    k.put(secondary + 0x24, flag, table)
    for address in (SUB + 0x21A, SUB + 0x46E, flag + 8):
        g.vm.mem_write(address, b"\x01")
    check(g.word(SUB + 0x174, 2), 1, "VD factor")
    g.watch(0x63923F76, 0x63923FD6)
    resets = list(product((0, 0x17), range(4), range(4)))
    for selector, phase, rem in reversed(resets) if reverse else resets:
        k.put(PHASE_OBJECT + 20, selector)
        k.put(FRAME + 0xEC0, rem)
        k.put(FRAME + 0xED8, phase)
        g.run(0x639289D2, regs={5: PHASE_OBJECT, 6: FRAME}, end=0x63928A16)
        actual = phase if selector else rem
        check(
            (k.hits[0x639289DE], g.word(FRAME + 0xED8), g.word(FRAME + 0xECD, 1), g.word(FRAME + 0xEDC, 1)),
            (int(not selector), actual, int(rem == 0), int(actual == 0)),
            "independent countdown selectors",
        )
    k.put(PHASE_OBJECT + 20, 0x17)
    cases = list(product(range(4), (2, 4), (2, 4), (1, 3), (0, 255)))
    compares = mismatches = 0
    for phase, now, new, old, count in reversed(cases) if reverse else cases:
        k.put(FRAME + 0xEC0, (phase + 2) % 4)
        k.put(FRAME + 0xED0, new, count, phase)
        k.put(FRAME + 0xA3C, now, 0x5A)
        k.put(table + 32, old)
        g.calls.clear()
        g.run(0x639289D2, regs={5: PHASE_OBJECT, 6: FRAME}, end=0x63928A16)
        gate = int(phase == 0)
        check(g.word(FRAME + 0xEDC, 1), gate, "phase selector")
        g.run(0x63928C66, end=0x63928C88)
        tag = (count + gate) & 255
        check(g.word(FRAME + 0xED4, 1), tag, "byte wrap")
        g.run(0x63923EE6, regs={4: secondary, 5: GOT}, end=0x63923F5C if gate else 0x639240F8)
        check(k.hits[0x63923F36], gate, "gated HS next load")
        if gate:
            check(k.words(stock.SP + 0x9C, 3), [4, (phase + 2) % 4, new], "HS stack")
            # A separate window after the service and copy, observed together in
            # QEMU. The latched halfword above is an input to this comparison.
            mismatch = old != new - 1
            g.run(
                0x63923F72, regs={4: secondary, 5: GOT, 7: 0x643334E8}, end=0x63923FEC if mismatch else 0x63924004
            )
            check([r[0] for r in g.at(0x63923F76)], [1], "classification permits ZAF")
            check([(r[0], r[3]) for r in g.at(0x63923FD6)], [(new - 1, old)], "computed and loaded halfwords")
            check(
                [k.hits[p] for p in (0x63923FA4, 0x63923FAE, 0x63923FB2, 0x63923FDA, 0x6393FF0C)],
                [1, 0, 1, int(mismatch), 0],
                "compare branch before any logger",
            )
            compares += 1
            mismatches += mismatch
        g.run(0x63924D14, end=0x63924D4A)
        check(k.hits[0x63924D30], gate, "copy next only on open gate")
        check(
            (g.word(FRAME + 0xA3C), g.word(FRAME + 0xED8), g.word(FRAME + 0xA40, 1), g.word(FRAME + 0xA41, 1)),
            (new if gate else now, (new if gate else phase) - 1, tag if gate else 0x5A, gate),
            "next tick",
        )
    return {
        "phase_inputs": len(resets),
        "cases": len(cases),
        "compares": compares,
        "diagnostic_calls_not_entered": mismatches,
    }
