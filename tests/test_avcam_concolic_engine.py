"""Hermetic tests of the av-cam input tracer and solver on constructed Thumb code."""

from __future__ import annotations

import struct
import unittest

try:
    from unicorn import UC_ARCH_ARM, UC_MODE_THUMB, Uc, UcError
    from unicorn import arm_const as ua

    from tools.research import avcam_concolic_solver as sv
    from tools.research import avcam_concolic_tracer as ct
except ImportError as exc:
    raise unittest.SkipTest(f"optional dependency missing: {exc}") from exc

OBJ = 0x20010000
RET = 0x001FF000


class _Harness:
    """The three attributes the tracer needs, over a private Unicorn instance."""

    sp_init = 0x0021FE00

    def __init__(self, code: bytes) -> None:
        self.img = code
        self.mu = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        self.mu.mem_map(ct.BASE, 0x1000)
        self.mu.mem_map(OBJ, 0x1000)
        self.mu.mem_map(RET, 0x1000)
        self.mu.mem_map(0x0021F000, 0x2000)
        self.mu.mem_write(ct.BASE, code)


def _run(tr: ct.Tracer, regs: tuple[int, int, int, int], mem: dict[int, int], local: set[int]) -> int | None:
    mu = tr.mu
    mu.mem_write(OBJ, b"\x00" * 0x100)
    for a, v in mem.items():
        mu.mem_write(a, struct.pack("<I", v))
    tr.begin_run(local)
    for i, v in enumerate(regs):
        mu.reg_write(ct.UC_REG[i], v)
        tr.seed_reg(i, v)
    mu.reg_write(ua.UC_ARM_REG_SP, tr.h.sp_init)
    mu.reg_write(ua.UC_ARM_REG_LR, RET | 1)
    tr.on = True
    try:
        mu.emu_start(ct.BASE | 1, RET, count=1000)
    except UcError:
        return None
    finally:
        tr.on = False
    return mu.reg_read(ua.UC_ARM_REG_R0)


def _flip(tr: ct.Tracer, pc: int) -> dict:
    """Best input change that reverses the first recorded decision at `pc`."""
    i = next(k for k, e in enumerate(tr.events) if e[0] == pc)
    return sv.solve([e[1] for e in tr.events[:i]], tr.events[i][1].negated(), dict(tr.vals), OBJ)[0]


class SolverTest(unittest.TestCase):
    def test_conditions_match_the_arm_definition(self) -> None:
        for a, b in ((1, 2), (2, 1), (5, 5), (0x80000000, 1), (1, 0x80000000), (0xFFFFFFFF, 0)):
            sa, sb = sv.s32(a), sv.s32(b)
            want = {"eq": a == b, "ne": a != b, "hs": a >= b, "lo": a < b, "hi": a > b, "ls": a <= b,
                    "ge": sa >= sb, "lt": sa < sb, "gt": sa > sb, "le": sa <= sb}
            for cc, value in want.items():
                self.assertEqual(sv.cond_holds(cc, "sub", a, b), value, (cc, a, b))
                self.assertEqual(sv.cond_holds(sv.CC_NEG[cc], "sub", a, b), not value)

    def test_inversion_round_trips(self) -> None:
        key = ("m", OBJ)
        x = sv.Var(key)
        cases = [
            (sv.mk("add", sv.mk("lsl", x, 2), 5), 0x45),
            (sv.mk("and", sv.mk("lsr", x, 8), 0xFF), 0x7E),
            (sv.mk("sub", 100, x), 58),
            (sv.mk("udiv", x, 10), 7),
            (sv.mk("xor", sv.mk("mul", x, 3), 0xFF), 0xC5),
            (sv.mk("asr", sv.mk("lsl", x, 16), 16), 0xFFFFFFFE),
        ]
        for expr, want in cases:
            got = [v & sv.M32 for _k, v in sv.invert(expr, want, {key: 0x11223344})]
            self.assertTrue(got)
            self.assertIn(want, [sv.ev(expr, {key: v}) for v in got])

    def test_solution_keeps_earlier_decisions(self) -> None:
        a, b = sv.Var(("r", 0)), sv.Var(("r", 1))
        prior = [sv.Pred("eq", "sub", a, b), sv.Pred("hi", "sub", a, 4)]
        goal = sv.Pred("eq", "sub", sv.mk("and", b, 7), 3)
        best = sv.solve(prior, goal, {("r", 0): 16, ("r", 1): 16}, OBJ)[0]
        self.assertTrue(all(p.holds(best) for p in (*prior, goal)))

    def test_inversion_of_a_long_chain_is_bounded(self) -> None:
        key = ("r", 0)
        expr = sv.Var(key)
        for i in range(45):
            expr = sv.mk("or", sv.mk("and", expr, 0xFFFFFFF0 | i), 1 << (i % 32))
        self.assertLessEqual(len(sv.invert(expr, 0xFFFFFFFF, {key: 5})), sv.MAX_INVERT)

    def test_both_halves_of_a_64_bit_value_can_be_cleared(self) -> None:
        a, b = sv.Var(("m", OBJ)), sv.Var(("m", OBJ + 4))
        goal = sv.Pred("eq", "log", sv.mk("or", a, b))
        best = sv.solve([], goal, {a.key: 7, b.key: 9}, OBJ)[0]
        self.assertEqual((best[a.key], best[b.key]), (0, 0))

    def test_unknown_operands_stay_unknown(self) -> None:
        self.assertIsNone(sv.mk("add", None, 1))
        self.assertEqual(sv.mk("sub", 5, 5), 0)


class TracerTest(unittest.TestCase):
    def test_register_against_memory_and_byte_fields(self) -> None:
        # ldr r3,[r0,#4]; cmp r1,r3; bne out; ldrb r2,[r0,#9]; cmp r2,#0x41; bne out; movs r0,#1; bx lr; out: movs r0,#0; bx lr
        code = bytes.fromhex("4368" "9942" "04d1" "427a" "412a" "01d1" "0120" "7047" "0020" "7047")
        tr = ct.Tracer(_Harness(code))
        local = {ct.BASE + 2 * i for i in range(10)}
        self.assertEqual(_run(tr, (OBJ, 7, 0, 0), {}, local), 0)
        first = _flip(tr, ct.BASE + 4)
        regs = tuple(first[("r", i)] for i in range(4))
        mem = {k[1]: v for k, v in first.items() if k[0] == "m"}
        self.assertEqual(_run(tr, regs, mem, local), 0)
        self.assertIn(ct.BASE + 10, tr.path)
        second = _flip(tr, ct.BASE + 10)
        mem.update({k[1]: v for k, v in second.items() if k[0] == "m"})
        self.assertEqual(_run(tr, tuple(second[("r", i)] for i in range(4)), mem, local), 1)

    def test_skipped_it_instruction_is_reachable(self) -> None:
        # cmp r0,#9; it hi; movhi r0,#0; bx lr
        tr = ct.Tracer(_Harness(bytes.fromhex("0928" "88bf" "0020" "7047")))
        local = {ct.BASE + 2 * i for i in range(4)}
        self.assertEqual(_run(tr, (3, 0, 0, 0), {}, local), 3)
        self.assertNotIn(ct.BASE + 4, tr.path)
        self.assertEqual(tr.it_arms[ct.BASE + 2], ([ct.BASE + 4], []))
        sol = _flip(tr, ct.BASE + 2)
        self.assertEqual(_run(tr, (sol[("r", 0)], 0, 0, 0), {}, local), 0)
        self.assertIn(ct.BASE + 4, tr.path)

    def test_value_survives_a_stack_spill(self) -> None:
        # push {r1,lr}; ldr r3,[sp]; cbz r3,+2; movs r0,#1; pop {r1,pc}
        tr = ct.Tracer(_Harness(bytes.fromhex("02b5" "009b" "03b1" "0120" "02bd")))
        local = {ct.BASE + 2 * i for i in range(5)}
        self.assertEqual(_run(tr, (5, 0, 0, 0), {}, local), 5)
        sol = _flip(tr, ct.BASE + 4)
        self.assertNotEqual(sol[("r", 1)], 0)
        self.assertEqual(_run(tr, tuple(sol[("r", i)] for i in range(4)), {}, local), 1)

    def test_code_and_link_time_pointers_are_never_inputs(self) -> None:
        tr = ct.Tracer(_Harness(bytes.fromhex("7047")))
        tr.link_ptrs = {ct.DATA_START + 0x40}
        for a in (ct.BASE, ct.CODE_END, ct.BSS_START - 0x10, ct.DATA_START + 0x40, ct.GOT_START, 0x645ACE98, 0x60108000, 0x00100000):
            self.assertFalse(tr.suppliable(a), hex(a))
        for a in (ct.BSS_START, ct.DATA_START + 0x44, ct.GOT_START - 4, OBJ, 0xF2400000):
            self.assertTrue(tr.suppliable(a), hex(a))

    def test_a_left_out_instruction_is_reported(self) -> None:
        # cmp r0,#9; it hi; movhi r0,#0; adds r0,#1; bx lr
        tr = ct.Tracer(_Harness(bytes.fromhex("0928" "88bf" "0020" "0130" "7047")))
        for value in (3, 12):
            _run(tr, (value, 0, 0, 0), {}, set())
            self.assertIsNone(tr.skipped)
        tr.begin_run(set())
        tr.on = True
        tr._code(None, ct.BASE, 2, None)
        tr._code(None, ct.BASE + 2, 2, None)
        tr._code(None, ct.BASE + 8, 2, None)
        tr.on = False
        self.assertEqual(tr.skipped, (ct.BASE + 4, ct.BASE + 8))

    def test_a_left_out_branch_target_is_reported(self) -> None:
        # b +4; nop; nop; movs r0,#1; bx lr
        tr = ct.Tracer(_Harness(bytes.fromhex("01e0" "00bf" "00bf" "0120" "7047")))
        self.assertEqual(_run(tr, (0, 0, 0, 0), {}, set()), 1)
        self.assertIsNone(tr.skipped)
        tr.begin_run(set())
        tr.on = True
        tr._code(None, ct.BASE, 2, None)
        tr._code(None, ct.BASE + 8, 2, None)
        tr.on = False
        self.assertEqual(tr.skipped, (ct.BASE + 6, ct.BASE + 8))


if __name__ == "__main__":
    unittest.main()
