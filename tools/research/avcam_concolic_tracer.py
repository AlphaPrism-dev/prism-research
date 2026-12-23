"""Input tracer for `avcam_concolic_v16_specs`: which supplied input did a compared value come from?

Python, not Rust: it is a set of Unicorn hooks on the existing Python harness.

The tracer follows one concrete run of the linked VM. Argument registers and
suppliable memory words become input variables; Thumb/ARM data processing and
memory copies inside `av-cam.bin` carry expressions over them. Kernel and module
code is opaque: values that pass through it become plain numbers. Unsupported
instructions also drop to plain numbers, so a gap loses a proposal, not
correctness.
"""

from __future__ import annotations

import struct

from capstone import CS_ARCH_ARM, CS_MODE_ARM, CS_MODE_THUMB, Cs
from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_INVALID, UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE, UC_MEM_WRITE, UcError
from unicorn import arm_const as ua

from tools.research import avcam_linked_v11_specs as lv11
from tools.research import avcam_linked_v12_specs as lv12
from tools.research.avcam_concolic_solver import CC_NEG, M32, Key, Node, Pred, Var, mk

BASE = lv12.BASE
CODE_END = lv12.CODE_END
#: Section bounds of build 90d515cf. The ORIL header words at 0x635c60b8 give `.data` as
#: 0x644d3380 + 0xcee64; the global offset table follows it up to the end of the image. Constants
#: run from the end of the code to the last nonzero byte before the zero-filled `.bss`.
BSS_START = 0x640395F0
DATA_START = 0x644D3380
GOT_START = 0x645A21E4
MEGA = lv11.MEGA_PIMPL_BASE
MEGA_END = MEGA + lv11.MEGA_PIMPL_SIZE
MAX_INPUTS = 600

UC_REG = [
    ua.UC_ARM_REG_R0, ua.UC_ARM_REG_R1, ua.UC_ARM_REG_R2, ua.UC_ARM_REG_R3,
    ua.UC_ARM_REG_R4, ua.UC_ARM_REG_R5, ua.UC_ARM_REG_R6, ua.UC_ARM_REG_R7,
    ua.UC_ARM_REG_R8, ua.UC_ARM_REG_R9, ua.UC_ARM_REG_R10, ua.UC_ARM_REG_R11,
    ua.UC_ARM_REG_R12, ua.UC_ARM_REG_SP, ua.UC_ARM_REG_LR, ua.UC_ARM_REG_PC,
]
REG_NAMES = {f"r{i}": i for i in range(13)} | {"sb": 9, "sl": 10, "fp": 11, "ip": 12, "sp": 13, "lr": 14, "pc": 15}
CC_NAMES = {i + 1: n for i, n in enumerate(("eq", "ne", "hs", "lo", "mi", "pl", "vs", "vc", "hi", "ls", "ge", "lt", "gt", "le"))}
SHIFT_IMM = {1: "asr", 2: "lsl", 3: "lsr", 4: "ror"}
SHIFT_REG = {6: "asr", 7: "lsl", 8: "lsr", 9: "ror"}
ALU = {
    "add": "add", "addw": "add", "sub": "sub", "subw": "sub", "and": "and", "orr": "or", "eor": "xor", "mul": "mul",
    "lsl": "lsl", "lsr": "lsr", "asr": "asr", "ror": "ror", "udiv": "udiv", "sdiv": "sdiv",
}
LOGIC_FLAGS = frozenset({"and", "orr", "eor", "bic", "orn", "mov", "mvn", "lsl", "lsr", "asr", "ror", "mul", "mla", "movw"})
JUMPS = frozenset({"b", "bl", "blx", "bx", "cbz", "cbnz", "tbb", "tbh", "svc"})
BLOCK_MEM = frozenset({"push", "pop", "ldm", "stm", "ldmdb", "stmdb", "vpush", "vpop", "vldmia", "vstmia"})


def link_time_pointers(img: bytes) -> set[int]:
    """`.data` words that already hold an image address in the file: vtables and pointer tables."""
    out: set[int] = set()
    for off in range(DATA_START - BASE, min(len(img) - 3, GOT_START - BASE), 4):
        if BASE <= struct.unpack_from("<I", img, off)[0] < 0x65000000:
            out.add(BASE + off)
    return out


def in_supply_range(a4: int, stack_args: int) -> bool:
    """Object scratch, stack arguments, `.bss`, `.data` and MMIO. Nothing else is ever supplied."""
    return (
        BSS_START <= a4 < GOT_START
        or 0x00010000 <= a4 < 0x00060000
        or stack_args <= a4 < stack_args + 0x40
        or 0x20000000 <= a4 < 0x20090000
        or MEGA <= a4 < MEGA_END - 8
        or 0x70000000 <= a4 < 0x7FF00000
        or 0xF0000000 <= a4 < 0xFF000000
    )


class Op:
    """Pre-decoded instruction."""

    __slots__ = ("size", "nm", "cc", "ops", "reads", "writes", "flags", "mem", "wb", "cbz", "it", "jumps", "target")


def lift(ins) -> Op:
    o = Op()
    o.size, o.nm = ins.size, ins.insn_name()
    mn = ins.mnemonic.split(".")[0]
    o.cc = CC_NAMES.get(ins.cc) if o.nm != "it" else None
    o.flags = bool(ins.update_flags) or o.nm in ("cmp", "cmn", "tst", "teq")
    o.mem = None
    o.cbz = mn if mn in ("cbz", "cbnz") else None
    o.ops = []
    o.it = None
    o.wb = bool(ins.writeback)
    for x in ins.operands:
        if x.type == 1:
            sh = None
            t, v = x.shift.type, x.shift.value
            if t and v:
                if t in SHIFT_IMM:
                    sh = (SHIFT_IMM[t], ("i", v))
                elif t in SHIFT_REG:
                    sh = (SHIFT_REG[t], ("r", REG_NAMES.get(ins.reg_name(v), 99)))
                else:
                    sh = ("?", ("i", 0))
            o.ops.append(("r", REG_NAMES.get(ins.reg_name(x.reg), 99), sh))
        elif x.type == 2:
            o.ops.append(("i", x.imm & M32, None))
        elif x.type == 3:
            b = REG_NAMES.get(ins.reg_name(x.mem.base), 99) if x.mem.base else 99
            i = REG_NAMES.get(ins.reg_name(x.mem.index), 99) if x.mem.index else None
            o.mem = (b, i, x.mem.disp, (x.shift.value if x.shift.type else x.mem.lshift) or 0)
            o.ops.append(("m", 0, None))
        else:
            o.ops.append(("x", 0, None))
    o.jumps = o.nm in JUMPS
    o.target = next((x[1] & ~1 for x in o.ops if x[0] == "i"), None) if o.jumps else None
    rd, wr = ins.regs_access()
    o.reads = tuple(sorted({REG_NAMES[n] for n in map(ins.reg_name, rd) if n in REG_NAMES}))
    o.writes = tuple(sorted({REG_NAMES[n] for n in map(ins.reg_name, wr) if n in REG_NAMES}))
    o.jumps = o.jumps or 15 in o.writes
    return o


class Tracer:
    """Follow supplied inputs through one concrete run."""

    def __init__(self, harness) -> None:
        self.h = harness
        self.mu = harness.mu
        self.md = {}
        for thumb, mode in ((True, CS_MODE_THUMB), (False, CS_MODE_ARM)):
            self.md[thumb] = Cs(CS_ARCH_ARM, mode)
            self.md[thumb].detail = True
        self.cache: dict[tuple[int, bool], Op | None] = {}
        self.on = False
        self.link_ptrs = link_time_pointers(harness.img)
        self.mu.hook_add(UC_HOOK_CODE, self._code)
        self.mu.hook_add(UC_HOOK_MEM_READ | UC_HOOK_MEM_WRITE, self._mem)
        self.mu.hook_add(UC_HOOK_MEM_INVALID, self._invalid)
        self.mu.ctl_flush_tb()
        self.begin_run(set())

    def suppliable(self, a4: int) -> bool:
        """Whether a memory word may be supplied as an assumption about the caller or the hardware."""
        return in_supply_range(a4, self.h.sp_init) and a4 not in self.link_ptrs

    # -- decoding -----------------------------------------------------------

    def _decode_one(self, pc: int, thumb: bool):
        off = pc - BASE
        return next(self.md[thumb].disasm(self.h.img[off : off + 4], pc, count=1), None)

    def _decode(self, pc: int, thumb: bool) -> Op | None:
        key = (pc, thumb)
        if key in self.cache:
            return self.cache[key]
        ins = self._decode_one(pc, thumb)
        op = self.cache[key] = None if ins is None else lift(ins)
        if thumb and op is not None and op.nm == "it":
            pattern = ins.mnemonic[1:]
            base = CC_NAMES.get(ins.cc, "eq")
            cur = pc + 2
            op.it = [base, [], [], cur]
            for c in pattern:
                sub = self._decode_one(cur, True)
                if sub is None:
                    break
                so = lift(sub)
                # Narrow data processing does not set flags inside an IT block.
                if so.size == 2 and so.nm not in ("cmp", "cmn", "tst"):
                    so.flags = False
                so.cc = base if c == "t" else CC_NEG[base]
                self.cache[(cur, True)] = so
                op.it[1 if c == "t" else 2].append(cur)
                cur += sub.size
                op.it[3] = cur
        return op

    # -- run state ------------------------------------------------------------

    def begin_run(self, local_pcs: set[int]) -> None:
        self.sreg: list = [None] * 16
        self.flag = None
        self.smem: dict[int, tuple | None] = {}
        self.vals: dict[Key, int] = {}
        self.vnode: dict[Key, Var] = {}
        #: (pc, predicate that held, branch taken or instruction executed, switch index or None)
        self.events: list[tuple[int, Pred, bool, int | None]] = []
        self.pend = None
        self.mev: list[tuple[int, int, int]] = []
        self.nextpc = -1
        #: Last address a straight-line Thumb instruction may continue at; `None` after a jump.
        self.straight: int | None = None
        #: The two addresses a direct branch may continue at.
        self.branch: tuple[int, int] | None = None
        #: The emulator left out an instruction, so the run proves nothing.
        self.skipped: tuple[int, int] | None = None
        self.thumb = True
        self.outside = False
        self.fault: tuple[int, int] | None = None
        self.steps = 0
        self.local = local_pcs
        self.path: list[int] = []
        self.last_base = None
        #: (av-cam instruction count, target expression) of the last call through a supplied pointer
        self.last_ind = None
        self.avcam_steps = 0
        #: IT instruction -> (then instructions, else instructions)
        self.it_arms: dict[int, tuple[list[int], list[int]]] = {}

    def seed_reg(self, i: int, value: int) -> None:
        key = ("r", i)
        self.vals[key] = value
        self.vnode[key] = self.sreg[i] = Var(key)

    def _input_word(self, a4: int) -> Var | None:
        key = ("m", a4)
        v = self.vnode.get(key)
        if v is None:
            if len(self.vnode) >= MAX_INPUTS or not self.suppliable(a4):
                return None
            # A word partly overwritten by this run is no longer an input.
            if any((a4 + k) in self.smem for k in range(4)):
                return None
            try:
                w = struct.unpack("<I", self.mu.mem_read(a4, 4))[0]
            except UcError:
                return None
            if BSS_START <= a4 < GOT_START and BASE <= (w & ~1) < CODE_END:
                return None
            self.vals[key] = w
            v = self.vnode[key] = Var(key)
        return v

    def _load(self, addr: int, size: int):
        sm = self.smem
        first = sm.get(addr, 0)
        if first == 0:
            if (addr & 3) + size > 4 or any((addr + k) in sm for k in range(1, size)):
                return None
            w = self._input_word(addr & ~3)
            e = mk("lsr", w, 8 * (addr & 3))
        else:
            if first is None:
                return None
            node, k0 = first
            if any(sm.get(addr + k) != (node, k0 + k) for k in range(1, size)):
                return None
            e = mk("lsr", node, 8 * k0)
        return mk("and", e, (1 << (8 * size)) - 1) if size < 4 else e

    # -- hooks ------------------------------------------------------------------

    def _mem(self, _u, acc, addr, size, _value, _d) -> None:
        if self.on:
            if not self.outside:
                self.mev.append((acc, addr, size))
            elif acc == UC_MEM_WRITE:
                for k in range(size):
                    self.smem[addr + k] = None

    def _invalid(self, _u, acc, addr, _size, _v, _d) -> bool:
        if self.on:
            self.fault = (acc, addr)
        return False

    def _val(self, i: int):
        s = self.sreg[i] if i < 15 else None
        if s is not None:
            return s
        if i > 15:
            return None
        v = self.mu.reg_read(UC_REG[i]) & M32
        return (v & ~1) + (4 if self.thumb else 8) if i == 15 else v

    def _src(self, opnd):
        kind, v, sh = opnd
        if kind == "i":
            return v
        if kind != "r":
            return None
        e = self._val(v)
        if sh is not None:
            if sh[0] == "?":
                return None
            e = mk(sh[0], e, sh[1][1] if sh[1][0] == "i" else self._val(sh[1][1]))
        return e

    def _cc(self, cc: str) -> bool:
        f = self.mu.reg_read(ua.UC_ARM_REG_CPSR)
        n, z, c, v = f >> 31 & 1, f >> 30 & 1, f >> 29 & 1, f >> 28 & 1
        return bool({
            "eq": z, "ne": not z, "hs": c, "lo": not c, "mi": n, "pl": not n, "vs": v, "vc": not v,
            "hi": c and not z, "ls": not c or z, "ge": n == v, "lt": n != v, "gt": not z and n == v, "le": z or n != v,
        }[cc])

    def _flag_pred(self, cc: str, taken: bool) -> Pred | None:
        if self.flag is None:
            return None
        kind, a, b = self.flag
        if a is None or b is None or not (isinstance(a, Node) or isinstance(b, Node)):
            return None
        if kind == "log" and cc not in ("eq", "ne", "mi", "pl"):
            return None
        return Pred(cc if taken else CC_NEG[cc], kind, a, b)

    def _finish(self) -> None:
        """Apply the memory effects of the previous instruction."""
        stores, dst, signed, post = self.pend
        self.pend = None
        sreg = self.sreg
        if stores is not None:
            k = 0
            for acc, addr, size in self.mev:
                if acc != UC_MEM_WRITE:
                    continue
                e = stores[k] if k < len(stores) else None
                k += 1
                for j in range(size):
                    self.smem[addr + j] = (e, j) if e is not None else None
        else:
            vals = [self._load(addr, size) for acc, addr, size in self.mev if acc != UC_MEM_WRITE]
            for j, r in enumerate(dst):
                if r > 14:
                    continue
                e = vals[j] if len(vals) == len(dst) else None
                if signed and e is not None:
                    e = mk("asr", mk("lsl", e, 32 - signed), 32 - signed)
                sreg[r] = e if isinstance(e, Node) else None
        if post is not None:
            sreg[post[0]] = post[1] if isinstance(post[1], Node) else None

    def _code(self, _u, pc, size, _d) -> None:
        if not self.on:
            return
        self.steps += 1
        if self.pend is not None:
            self._finish()
        if self.mev:
            self.mev.clear()
        if not BASE <= pc < CODE_END:
            self.outside = True
            self.straight = self.branch = None
            self.nextpc = -1
            return
        if self.branch is not None and pc not in self.branch:
            self.skipped = self.skipped or (self.branch[0], pc)
        if pc != self.nextpc:
            if self.straight is not None and not self.nextpc < pc <= self.straight:
                self.skipped = self.skipped or (self.nextpc, pc)
            if self.outside:
                self.outside = False
                for r in (0, 1, 2, 3, 12, 14):
                    self.sreg[r] = None
                self.flag = None
            self.thumb = bool(self.mu.reg_read(ua.UC_ARM_REG_CPSR) & 0x20)
        self.avcam_steps += 1
        self.nextpc = pc + size
        if pc in self.local:
            self.path.append(pc)
        op = self._decode(pc, self.thumb)
        sreg = self.sreg
        if op is None:
            for r in range(13):
                sreg[r] = None
            self.flag = None
            self.straight = self.branch = None
            return
        nm = op.nm
        self.branch = (op.target, pc + size) if op.target is not None else None
        # Inside an IT block the hook does not fire for skipped instructions, so the next
        # address may be anything up to the end of the block.
        if op.it is not None:
            self.straight = op.it[3]
        elif op.jumps or not self.thumb:
            self.straight = None
        elif self.straight is None or self.straight <= pc:
            self.straight = pc + size
        if op.it is not None:
            # The code hook does not fire for predicated instructions that are skipped,
            # so the decision is recorded at the IT instruction.
            taken = self._cc(op.it[0])
            p = self._flag_pred(op.it[0], taken)
            if p is not None:
                self.events.append((pc, p, taken, None))
                self.it_arms[pc] = (op.it[1], op.it[2])
            return
        if nm in ("nop", "dmb", "dsb", "isb", "pld"):
            return
        if op.cc is not None:
            taken = self._cc(op.cc)
            p = self._flag_pred(op.cc, taken) if nm == "b" else None
            if p is not None:
                self.events.append((pc, p, taken, None))
            if nm == "b" or not taken:
                return
        elif op.cbz is not None:
            r = op.ops[0][1]
            s = sreg[r]
            if s is not None:
                v = self.mu.reg_read(UC_REG[r])
                self.events.append((pc, Pred("ne" if v else "eq", "log", s), (v == 0) == (op.cbz == "cbz"), None))
            return
        if nm == "b":
            return
        if nm in ("bl", "blx", "bx"):
            if op.ops and op.ops[0][0] == "r" and op.ops[0][1] < 15 and sreg[op.ops[0][1]] is not None:
                self.last_ind = (self.avcam_steps, sreg[op.ops[0][1]])
            if nm != "bx":
                sreg[14] = None
            return
        if nm in ("tbb", "tbh"):
            i = op.mem[1] if op.mem else None
            if i is not None and sreg[i] is not None:
                v = self.mu.reg_read(UC_REG[i])
                self.events.append((pc, Pred("eq", "sub", sreg[i], v), True, v))
            return
        if op.mem is not None or nm in BLOCK_MEM:
            self._memory(op)
            return
        if any(sreg[r] is not None for r in op.reads if r < 15):
            self._alu(op)
            return
        for r in op.writes:
            sreg[r] = None
        if op.flags:
            self.flag = None

    def _memory(self, op: Op) -> None:
        nm = op.nm
        sreg = self.sreg
        regs = [o[1] for o in op.ops if o[0] == "r"]

        def stored(rs):
            return [sreg[r] if r < 15 else None for r in rs]

        post = None
        if op.mem is None:
            if nm not in ("push", "vpush", "pop", "vpop"):
                b, regs = regs[0], regs[1:]
                if sreg[b] is not None:
                    self.last_base = (self.steps, sreg[b])
                    if op.wb:
                        n = 4 * len(regs)
                        post = (b, mk("add", sreg[b], (-n if nm.endswith("db") else n) & M32))
            if nm.startswith("v"):
                self.pend = ([] if nm in ("vpush", "vstmia") else None, (), 0, post)
            elif nm in ("push", "stm", "stmdb"):
                self.pend = (stored(sorted(regs)), (), 0, post)
            else:
                self.pend = (None, tuple(sorted(regs)), 0, post)
            return
        b, i, disp, lsh = op.mem
        base = sreg[b] if b < 15 else None
        idx = sreg[i] if i is not None and i < 15 else None
        if base is not None or idx is not None:
            self.last_base = (self.steps, base if base is not None else idx)
            if op.wb and base is not None:
                d = op.ops[-1][1] if op.ops[-1][0] == "i" else disp
                post = (b, mk("add", base, d & M32))
        if nm.startswith("v"):
            self.pend = ([] if nm.startswith("vst") else None, (), 0, post)
        elif nm.startswith("str"):
            if nm.startswith("strex"):
                sreg[regs[0]] = None
                regs = regs[1:]
            self.pend = (stored(regs), (), 0, post)
        else:
            self.pend = (None, tuple(regs), {"ldrsb": 8, "ldrsh": 16}.get(nm, 0), post)

    def _alu(self, op: Op) -> None:
        nm = op.nm
        sreg = self.sreg
        ops = op.ops
        src = self._src

        def field(e, width: int, signed: bool):
            return mk("asr", mk("lsl", e, 32 - width), 32 - width) if signed else mk("and", e, (1 << width) - 1)

        if nm in ("cmp", "cmn", "tst", "teq"):
            a, b = src(ops[0]), src(ops[1])
            if nm in ("cmp", "cmn"):
                self.flag = ("sub" if nm == "cmp" else "add", a, b)
            else:
                self.flag = ("log", mk("and" if nm == "tst" else "xor", a, b), 0)
            return
        res = flag = None
        d = ops[0][1] if ops and ops[0][0] == "r" else 99
        # Two-operand forms such as `adds r0, #1` read their destination.
        a, b = (ops[1], ops[2]) if len(ops) >= 3 else (ops[0], ops[1]) if len(ops) == 2 else (None, None)
        if nm in ("mov", "movw"):
            res = src(ops[1])
        elif nm == "movt":
            res = mk("or", mk("and", self._val(d), 0xFFFF), (ops[1][1] << 16) & M32)
        elif nm == "mvn":
            res = mk("xor", src(ops[1]), M32)
        elif nm in ALU:
            x, y = src(a), src(b)
            res = mk(ALU[nm], x, y)
            if op.flags and nm in ("add", "sub"):
                flag = (nm, x, y)
        elif nm == "bic":
            res = mk("and", src(a), mk("xor", src(b), M32))
        elif nm == "orn":
            res = mk("or", src(a), mk("xor", src(b), M32))
        elif nm == "rsb":
            x, y = src(b), src(a)
            res = mk("sub", x, y)
            if op.flags:
                flag = ("sub", x, y)
        elif nm in ("uxtb", "uxth", "sxtb", "sxth"):
            res = field(src(ops[-1]), 8 if nm[-1] == "b" else 16, nm[0] == "s")
        elif nm in ("uxtab", "uxtah", "sxtab", "sxtah"):
            res = mk("add", src(ops[1]), field(src(ops[2]), 8 if nm[-1] == "b" else 16, nm[0] == "s"))
        elif nm in ("ubfx", "sbfx"):
            lsb, w = ops[2][1], ops[3][1]
            res = mk("lsr" if nm == "ubfx" else "asr", mk("lsl", src(ops[1]), 32 - w - lsb), 32 - w)
        elif nm == "bfc":
            res = mk("and", self._val(d), ~(((1 << ops[2][1]) - 1) << ops[1][1]) & M32)
        elif nm == "bfi":
            lsb, m = ops[2][1], ((1 << ops[3][1]) - 1) << ops[2][1]
            res = mk("or", mk("and", self._val(d), ~m & M32), mk("and", mk("lsl", src(ops[1]), lsb), m))
        elif nm == "mla":
            res = mk("add", mk("mul", src(ops[1]), src(ops[2])), src(ops[3]))
        elif nm == "mls":
            res = mk("sub", src(ops[3]), mk("mul", src(ops[1]), src(ops[2])))
        elif nm == "clz":
            res = mk("clz", src(ops[1]))
        elif nm in ("umull", "smull"):
            x, y = src(ops[2]), src(ops[3])
            lo, hi = mk("mul", x, y), mk("umulh" if nm == "umull" else "smulh", x, y)
            sreg[ops[0][1]] = lo if isinstance(lo, Node) else None
            sreg[ops[1][1]] = hi if isinstance(hi, Node) else None
            if op.flags:
                self.flag = None
            return
        for r in op.writes:
            sreg[r] = None
        if d < 15 and isinstance(res, Node):
            sreg[d] = res
        if op.flags:
            if flag is None and nm in LOGIC_FLAGS and isinstance(res, Node):
                flag = ("log", res, 0)
            self.flag = flag
