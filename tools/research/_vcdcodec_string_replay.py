"""E3600018. Python glue for the two existing CXD MIPS engines used by Wave 4b.

A checkpoint witnesses arguments before a diagnostic or a selected boundary.
It never completes a function on behalf of the guest.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from hashlib import sha256
import struct

from tools.research import cxd_mips32_isa as cxd

Writes = tuple[tuple[int, bytes], ...]
Args = tuple[int, int, int, int]
ASSERT = frozenset({0x80006CEC, 0x804E11EC})
STACK = 0x83FF0000
ENTRY = cxd.MipsWindow(ASSERT, STACK)
OBJECT = 0x82000000
BUFFERS = (OBJECT, OBJECT + 0x10000, OBJECT + 0x20000)
PAIR = 0x800F56E0
PAIR_READY = 0x800F5A4C
PAIR_ARGS = (*BUFFERS, 0)
SUB = OBJECT + 0x8000
MAIL = (0x80028A40, 0x8003070C, 0x80043B28)
PARENTS = {0x80156DD8: 0x54C4, 0x80158F00: 0x4A68}
SIGNAL = 0x8011B8A4
SIGNAL_END = 0x8011B8C0
SIGNAL_DONE = 0x8011B8DC
COUNT1 = 0x802EDF28
COUNT2 = 0x802EDF30
LEGACY_READS = {
    PAIR: (0x800F5740, 0x20),
    0x80028A40: (0x80028A78, 0),
    0x8003070C: (0x80030744, 0),
    0x80043B28: (0x80043B60, 0),
    0x80156DD8: (0x80156DFC, 0x3C),
    0x80158F00: (0x80158F24, 0x3C),
}


def require(ok: bool, message: str) -> None:
    if not ok:
        raise ValueError(message)


def words_at(fields: dict[int, int]) -> Writes:
    return tuple((address, struct.pack("<I", value)) for address, value in fields.items())


@dataclass(frozen=True)
class Case:
    entry: int
    args: Args
    writes: Writes
    window: cxd.MipsWindow = ENTRY
    budget: int = 6000
    profile: str = "wave4b"


def frame(entry: int, args: Args, fill: int, base: Writes, *, complete: bool) -> Case:
    """Apply the recorded fill, then the Wave 4b warmup, then any named object fields."""
    require(len(args) == 4, "Expected four MIPS arguments")
    # Both engines begin with zeroed scratch RAM outside the firmware.
    buffers = tuple((va, struct.pack("<I", fill) * 4096) for va in BUFFERS) if fill else ()
    writes = buffers + base
    if complete and entry == PAIR and args == PAIR_ARGS and fill == SUB:
        # Two empty output cells, a primary semaphore index, an empty
        # pair of candidate cells and a distinct secondary count index.
        fields = {
            OBJECT + 0x14: 3, OBJECT + 0x20: SUB, OBJECT + 0x24: SUB + 0x1000,
            OBJECT + 0x2C: 2, OBJECT + 0x30: 2, SUB: 1,
            SUB + 0x1000: 0, SUB + 0x1010: 0,
            BUFFERS[1]: 0, BUFFERS[2]: 0, COUNT1: 1, COUNT2: 0,
        }
        return Case(entry, args, writes + words_at(fields), profile="pair")
    if complete and args == (OBJECT, 0, 0, 0) and fill == 0:
        if entry in MAIL:
            return Case(entry, args, writes + words_at({OBJECT: SUB, SUB: 15}), profile="message-id")
        if entry in PARENTS:
            fields = {OBJECT + PARENTS[entry]: SUB, SUB + 0x3C: 0}
            return Case(entry, args, writes + words_at(fields), profile="parse-parent")
    return Case(entry, args, writes)


def signal(base: Writes, count: int, remaining: int, *, materialize: bool = False) -> Case:
    """One bounded interval through the actual sig_sem call, before the next list operation."""
    require(count in (0, 1) and remaining in (0, 1), "Outside the measured semaphore controls")
    stops = ASSERT | {SIGNAL_END if materialize else SIGNAL_DONE}
    window = cxd.MipsWindow(stops, STACK, ((16, remaining), (17, OBJECT)))
    writes = base + words_at({OBJECT + 4: 1, COUNT1: count})
    return Case(SIGNAL, (0, 0, 0, 0), writes, window, 128 if materialize else 512, "signal")


def string_at(raw: bytes, address: int) -> bytes:
    """Return one bounded C string including its terminator."""
    off = address - cxd.IMAGE_BASE
    require(0 <= off < len(raw), f"String outside the image: {address:#x}")
    end = raw.find(b"\0", off, off + 256)
    require(end > off, f"Empty or unterminated string at {address:#x}")
    return raw[off:end + 1]


def fault_address(words: tuple[int, ...], result: dict) -> int:
    """Recover the effective address of a failed ordinary MIPS data load."""
    instruction = words[(result["pc"] - cxd.IMAGE_BASE) // 4]
    require(instruction >> 26 in (0x21, 0x23, 0x25), "Unexpected failed load")
    base = result["registers"][(instruction >> 21) & 31]
    return (base + cxd._s16(instruction & 0xFFFF)) & cxd.MASK


class Reader(cxd.UnicornCxdMipsRunner):
    """Run only reference-checked windows with the existing custom-op and delay-slot hooks."""

    def __init__(self, raw: bytes, bank: dict[int, int], ready: frozenset[int]):
        require(len(raw) == 5445340 and sha256(raw).hexdigest() == cxd.VCD_SHA256,
                "Expected the original ILCE-6400 v2.00 vcd_firmware.bin")
        super().__init__(raw)
        self.bank = dict(bank)
        self.ready = ready
        self.initial = self.uc.context_save()
        self.stops = frozenset()

    def reference(self, case: Case) -> dict:
        return cxd.run_cxd_mips_py(
            self._words, len(self.raw), case.entry, *case.args, max_steps=case.budget,
            mem_writes=case.writes, ucp_regs=self.bank, ucp_strict=True, ucp_fifo_ready_regs=self.ready,
            cp0_unicorn_parity=True, window=case.window,
        )

    def _hook_code(self, uc, addr, size, data):
        if addr == cxd.SENTINEL:
            # The inherited ABI runner otherwise executes the sentinel's NOP.
            uc.emu_stop()
            return
        if addr in self.stops:
            self.hit = addr
            uc.emu_stop()
            return
        # The taken branch at 0x8052ba18 reaches six instructions
        # inside E9895's IMG2 extent, beyond the general ISA index.
        if not (cxd.IMG1_TEXT_RANGE[0] <= addr < cxd.IMG1_TEXT_RANGE[1] or
                cxd.IMG2_TEXT_RANGE[0] <= addr < cxd.IMG2_TEXT_RANGE[1] or
                0x8052BCDC <= addr <= 0x8052BCF0) or cxd._is_embedded_table(addr):
            self._stop_reason = f"outside executable text at {addr:#x}"
            uc.emu_stop()
            return
        self.last_instruction = addr
        super()._hook_code(uc, addr, size, data)

    def verify(self, case: Case, result: dict, *, strings: tuple[int, ...] = (), dst: int | None = None) -> dict:
        """A reference fault or a missing stop rules out the candidate before native execution."""
        desc = f"entry {case.entry:#x} args {tuple(map(hex, case.args))}"
        require(result["status"] == "STOP_BEFORE" and result["pc"] in case.window.stops,
                f"{desc}: reference {result['status']} at {result['pc']:#x}")
        self._restore_dirty()
        self.uc.context_restore(self.initial)
        for va, blob in case.writes:
            pa = va & 0x1FFFFFFF
            self.uc.mem_write(pa, blob)
            self._mark_dirty_range(pa, len(blob))
        saved = {r: 0x11110000 + i for i, r in enumerate((*range(16, 24), 30))}
        saved.update(case.window.saved)
        gp = cxd.REAL_GP2 if case.entry >= cxd.IMG2_SPLIT else cxd.REAL_GP1
        registers = {**saved, **dict(enumerate(case.args, 4)), 28: gp, 29: case.window.sp, 31: cxd.SENTINEL}
        for index, value in registers.items():
            self.uc.reg_write(self.uc_gprs[index], value)
        self.state = cxd.CxdCpuState(ic=1, ucp_regs=dict(self.bank), ucp_strict=True,
                                     ucp_fifo_ready_regs=self.ready)
        self._steps = 0
        self.last_instruction = self.hit = self._stop_reason = None
        self.stops = case.window.stops
        try:
            self._execute(case, desc)
        finally:
            self.stops = frozenset()
        pc = self.uc.reg_read(self.mc.UC_MIPS_REG_PC)
        require(not self._stop_reason and self.hit == result["pc"] == pc,
                f"{desc}: {self._stop_reason or 'unexpected stop'} at {pc:#x}, wanted {result['pc']:#x}")
        if dst is not None or pc == SIGNAL_END:
            require(self.last_instruction == pc - 4, f"{desc}: did not execute the final address instruction")
        args = tuple(self.uc.reg_read(self.uc_gprs[i]) for i in range(4, 8))
        require(args == result["registers"][4:8], f"{desc}: argument disagreement at {pc:#x}")
        for address in strings:
            expected = string_at(self.raw, address)
            values = args if dst is None else (self.uc.reg_read(self.uc_gprs[dst]),)
            require(address in values and bytes(self.uc.mem_read(address - cxd.IMAGE_BASE, len(expected))) == expected,
                    f"{desc}: missing or changed diagnostic argument {address:#x} at {pc:#x}")
        return dict(entry=hex(case.entry), pc=hex(pc), args=list(map(hex, args)), profile=case.profile,
                    python_steps=result["steps"], unicorn_hooks=self._steps)

    def _execute(self, case: Case, desc: str) -> None:
        from unicorn import UcError
        pc = case.entry
        while self._steps < case.budget:
            self._resume_pc = None
            try:
                self.uc.emu_start(pc, cxd.SENTINEL, count=case.budget - self._steps)
            except UcError as ex:
                raise ValueError(f"{desc}: {ex} at {self.uc.reg_read(self.mc.UC_MIPS_REG_PC):#x}") from ex
            if self.hit is not None or self._stop_reason or self._resume_pc is None:
                break
            pc = self._resume_pc


def diagnostics(reader: Reader, case: Case, hooks: frozenset[int]):
    """Observe the first hit per requested site. Restart to see past a nonterminal logger."""
    while hooks:
        observed = replace(case, window=replace(case.window, stops=hooks))
        result = reader.reference(observed)
        if result["status"] != "STOP_BEFORE":
            return
        yield observed, result
        if result["pc"] in ASSERT:
            return
        hooks = hooks - {result["pc"]}


def slices(start: int, add: int, base: Writes):
    """Try the saved-register controls only on a bounded address-materialization window."""
    require(0 < add - start <= 64 * 4 and not (start | add) & 3, "Outside the 64-instruction window")
    if (start, add + 4) == (SIGNAL, SIGNAL_END):
        yield signal(base, 1, 0, materialize=True)
        return
    for fill in (0, 1, 0xFFFFFFFF, OBJECT):
        saved = tuple((index, fill) for index in (*range(16, 24), 30))
        window = cxd.MipsWindow(ASSERT | {add + 4}, STACK, saved)
        yield Case(start, (fill,) * 4, base, window, 128, "slice")


def materialized(reader: Reader, case: Case, add: int, dst: int, target: int) -> bool:
    result = reader.reference(case)
    if (result["status"] != "STOP_BEFORE" or result["pc"] != add + 4
            or result["registers"][dst] != target):
        return False
    reader.verify(case, result, strings=(target,), dst=dst)
    return True
