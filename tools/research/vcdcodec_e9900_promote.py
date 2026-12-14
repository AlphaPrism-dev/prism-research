"""E9900 Wave 4b #vcdcodec MIPS32 + live hoisted-string promotion pipeline.

Stacks cleanly on top of E9895 (Wave 4):
1. Unmodified MBP (IMG2) boot-warmup RAM initialization executed live in Unicorn 2.1.4
   (``0x804e0424`` mbp_heap_init, ``0x804e0484`` mbp_ctors, ``0x8052a914`` mbp_atexit_init)
   merged on top of the E9895 SPU boot-warmup RAM seeds.
2. Concolic V5 dual-engine replay (Python + Unicorn 2.1.4, ``cp0_unicorn_parity=True``,
   0 mismatches committed):
   - Adds ``[O]``-proven UCP ready-bit0 register ``0x370`` (``0x80514830``) alongside
     ``e9668.READY_BIT0_UCP_REGS``, plus explicit ``ucp_idle`` fallback bank on timeout.
   - Adds ``[O]``-proven MBP ``exit`` (``0x80529ce4``) and ``_exit`` (``0x80529cd0``) to
     ``abort_vas`` so branch-guided concolic solving steers around MBP asserts.
   - Tracks dual-operand ``CMP_PAIR`` / ``BINOP`` taint on ``slt``/``sltu``/``addu``/``subu``
     so bounds checks of the form ``offset + k < size`` patch both sides cleanly.
   - Extends writable SPU ``.sbss`` patch floor to ``0x802EC800`` (strictly above ``.rodata``).
   - Caps all live-verified rows (including CP0/UCP/MMIO/JALR/UCP_IDLE) at ``DECOMPILED``;
     ``SPEC_READY`` is granted exclusively by ``compute_strict_rec_dag_v4``.
3. Strict ``REC_DAG_V4`` fixed-point closure (zero UCP, MMIO, CP0, ``jalr``, ``jr != $ra``,
   ``mtic``/``mfic``, ``halt``, ``sdbbp``, ``syscall``; exact CFG ``sp_delta == 0`` &
   callee-saved ABI balance):
   - Tier S1 (``REC_DAG_V4_CFG_PURE``): zero cold asserts and zero ``break``.
   - Tier S2 (``REC_DAG_V4_LIVE_ASSERT``): permits ONLY ``[O]``-proven cold abort handlers
     (``0x80006cec``, ``0x804e11ec``), GCC divide-by-zero ``break 7`` encodings
     (``0x0007000D`` and ``0x000001CD`` verified within 4 insns of ``div``/``divu``/branch),
     and cold-block-only calls to ``0x8011b528`` (verified at every site to pass ``$a1 == 7``
     or precede a direct cold abort within 10 insns), AND strictly requires membership in
     ``live_verified_pure_pool`` (live dual-engine Unicorn 2.1.4 proof on valid inputs).
4. Live Unicorn 2.1.4 verification of remaining ``.text``-referenced active strings via
   unmodified function-entry assert-path execution (``FN_ENTRY_ASSERT``) and direct
   ``lui+addiu`` execution (``LUI_ADDIU_W64``), promoting ``C9R`` ``UNMAPPED -> SPEC_READY``
   while keeping ``curation_e9895.json`` (``382 L + 22 U = 404``) untouched and valid.

Updates ONLY ``coverage.functions`` and ``coverage.strings`` in
``docs/vcdcodec-map/shards/C9R_residue.json``.
"""
from __future__ import annotations

import argparse
import bisect
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import sqlite3
import struct
from typing import Any

from tools.research import cxd_mips32_isa as cxd
from tools.research import vcdcodec_dashboard as dashboard
from tools.research import vcdcodec_e9668_promote as e9668
from tools.research import vcdcodec_e9895_promote as e9895
from tools.research import vcdcodec_mips_replay as vr

REPO_ROOT = Path(__file__).resolve().parents[2]
MAP_DIR_DEFAULT = REPO_ROOT / "docs" / "vcdcodec-map"
RECEIPT_DEFAULT = REPO_ROOT / "artifacts" / "tests" / "tier1-vcdcodec-e9900" / "e9900_promote_receipt.json"

FN_INDEX_NAME = "mips-cxd-e9900-index.json"
FN_PART_NAME = "mips-cxd-e9900-01.jsonl"
STR_INDEX_NAME = "strings-e9900-index.json"
STR_PART_NAME = "strings-e9900-01.jsonl"

# [O]-proven MBP (IMG2) boot-init sequence executed live in Unicorn 2.1.4:
#   0x804e0424: mbp_heap_init -> initializes [0x80532518]=0x80541d80, [0x80541d80]=0x00020001
#   0x804e0484: mbp_ctors     -> runs MBP global constructors table at 0x80530be4
#   0x8052a914: mbp_atexit    -> initializes [0x80532524]=0x8052a9ac, [0x8053bc5c]=1
MBP_BOOT_WARMUP_SEQUENCE: tuple[tuple[str, int, int, int], ...] = (
    ("mbp_heap_init", 0x804E0424, cxd.SENTINEL, 0),
    ("mbp_ctors", 0x804E0484, cxd.SENTINEL, 0),
    ("mbp_atexit_init", 0x8052A914, cxd.SENTINEL, 0),
)

# [O]-proven UCP ready-bit0 hardware poll register 0x370 (0x80514830: ucp_rd $a0, 0x370; andi 1; bnez)
READY_BIT0_UCP_REGS_V5: frozenset[int] = e9668.READY_BIT0_UCP_REGS | frozenset({0x370})

# [O]-proven MBP exit/_exit handlers added to abort_vas so concolic V5 steers around MBP asserts
EXTRA_ABORT_VAS_V5: frozenset[int] = frozenset({0x80529CE4, 0x80529CD0})

# [O]-proven GCC divide-by-zero trap words:
#   0x0007000D: break 7     (bits [25:16] = 7, emitted after div/divu + bnez)
#   0x000001CD: break 0, 7  (bits [15:6] = 7, emitted in delay slot of beql $div, $zero)
GCC_DIV0_BREAK7_WORDS: frozenset[int] = frozenset({0x0007000D, 0x000001CD})

# [O]-proven fatal assert logger 0x8011b528 (permitted in Tier S2 ONLY when every call site
# either passes $a1 == 7 [0x24050007/0x34050007] or precedes a direct cold abort within 10 insns)
COLD_ASSERT_LOG_VA = 0x8011B528
FATAL_LEVEL7_WORDS: frozenset[int] = frozenset({0x24050007, 0x34050007})

# Writable SPU/MBP RAM patch floor (strictly above IMG1 .rodata strings ending at 0x802ec3ec)
RAM_PATCH_LO = 0x802EC800
RAM_PATCH_HI = 0x84000000

INIT_ARG_SHAPES_V5: tuple[tuple[int, int, int, int], ...] = (
    (0x82000000, 0x82010000, 0x82020000, 0x82030000),
    (0x82000000, 0, 0, 0),
    (0x82000000, 1, 0, 0),
    (0x82000000, 0, 1, 0),
    (0x82000000, 0x82010000, 1, 0),
    (0x82000000, 1, 0x82010000, 0),
    (0, 0, 0, 0),
    (1, 0, 0, 0),
)

FN_ENTRY_ASSERT_HOOKS: frozenset[int] = frozenset(
    {0x80006CEC, 0x804E11EC, 0x8011B528, 0x80119868, 0x80006D38}
)


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def build_wave4b_mem_writes(
    raw: bytes,
    words: tuple[int, ...],
    raw_len: int,
) -> tuple[tuple[tuple[int, bytes], ...], dict[str, Any]]:
    """Run unmodified MBP boot warmup in live Unicorn 2.1.4 on top of Wave 4 SPU warmup."""
    from unicorn import UC_ARCH_MIPS, UC_MODE_LITTLE_ENDIAN, UC_MODE_MIPS32, Uc
    from unicorn.mips_const import UC_MIPS_REG_A0, UC_MIPS_REG_GP, UC_MIPS_REG_RA, UC_MIPS_REG_SP

    base_w4, meta_w4 = e9895.build_wave4_mem_writes(raw, words, raw_len)

    uc = Uc(UC_ARCH_MIPS, UC_MODE_MIPS32 | UC_MODE_LITTLE_ENDIAN)
    uc.mem_map(0x00000000, 0x04000000)
    uc.mem_write(0x00000000, raw)
    uc.mem_map(0x1E000000, 0x02000000)
    for addr, blob in base_w4:
        uc.mem_write(addr & 0x1FFFFFFF, blob)

    for _label, start_va, stop_va, a0 in MBP_BOOT_WARMUP_SEQUENCE:
        uc.reg_write(UC_MIPS_REG_GP, cxd.REAL_GP2)
        uc.reg_write(UC_MIPS_REG_SP, 0x8055F008)
        uc.reg_write(UC_MIPS_REG_RA, cxd.SENTINEL)
        uc.reg_write(UC_MIPS_REG_A0, a0)
        uc.emu_start(start_va, stop_va, count=200000)

    base_map: dict[int, int] = {}
    for addr, blob in base_w4:
        for off in range(0, len(blob), 4):
            base_map[addr + off] = struct.unpack_from("<I", blob, off)[0]

    mbp_writes: list[tuple[int, bytes]] = []
    seg_va, seg_len = 0x80530000, 0x30000
    blob = bytes(uc.mem_read(seg_va & 0x1FFFFFFF, seg_len))
    for off in range(0, seg_len, 4):
        va_w = seg_va + off
        if 0x8055E000 <= va_w < 0x80560000:
            continue
        orig = base_map.get(
            va_w,
            words[(va_w - cxd.IMAGE_BASE) >> 2] if (va_w - cxd.IMAGE_BASE + 4) <= raw_len else 0,
        )
        val = struct.unpack_from("<I", blob, off)[0]
        if val != orig:
            mbp_writes.append((va_w, struct.pack("<I", val)))

    merged: dict[int, bytes] = {}
    for addr, b in base_w4:
        for off in range(0, len(b), 4):
            merged[addr + off] = b[off : off + 4]
    for addr, w4 in mbp_writes:
        merged[addr] = w4

    meta = dict(meta_w4)
    meta["mbp_boot_warmup_funcs"] = [name for name, _, _, _ in MBP_BOOT_WARMUP_SEQUENCE]
    meta["mbp_boot_warmup_words"] = len(mbp_writes)
    meta["mbp_boot_warmup_addrs"] = [f"0x{a:08x}" for a, _ in mbp_writes]
    return tuple(sorted(merged.items())), meta


def _unwrap_all(src: Any) -> list[tuple[str, Any, tuple[int, int] | None]]:
    """Extract all underlying (MEM/ARG, node, ext_info) leaves from a symbolic taint tree."""
    out: list[tuple[str, Any, tuple[int, int] | None]] = []
    stack: list[tuple[Any, tuple[int, int] | None, int]] = [(src, None, 0)]
    seen: set[int] = set()
    while stack:
        cur, ext, depth = stack.pop()
        if cur is None or depth > 6 or not isinstance(cur, tuple):
            continue
        oid = id(cur)
        if oid in seen:
            continue
        seen.add(oid)
        tag = cur[0]
        if tag in ("MEM", "ARG"):
            out.append((tag, cur, ext))
        elif tag == "EXT":
            stack.append((cur[1], (int(cur[2]), int(cur[3])), depth + 1))
        elif tag in ("CMP_IMM", "MASK"):
            stack.append((cur[1], ext, depth + 1))
        elif tag in ("CMP_PAIR", "BINOP"):
            stack.append((cur[2], ext, depth + 1))
            stack.append((cur[1], ext, depth + 1))
    return out


def _run_concolic_trace_v5(
    words: tuple[int, ...],
    raw_len: int,
    va: int,
    a0: int,
    a1: int,
    a2: int,
    a3: int,
    base_writes: tuple[tuple[int, bytes], ...],
    extra_patches: tuple[tuple[int, int], ...],
    ucp_regs: dict[int, int],
    abort_vas: frozenset[int],
    ready_ucp_regs: frozenset[int] = READY_BIT0_UCP_REGS_V5,
    max_steps: int = 10000,
) -> tuple[str, Any, Any]:
    regs = [0] * 32
    reg_src: list[Any] = [None] * 32
    regs[4], regs[5], regs[6], regs[7] = a0 & cxd.MASK, a1 & cxd.MASK, a2 & cxd.MASK, a3 & cxd.MASK
    reg_src[4], reg_src[5], reg_src[6], reg_src[7] = ("ARG", 4), ("ARG", 5), ("ARG", 6), ("ARG", 7)
    regs[28] = cxd.REAL_GP2 if va >= cxd.IMG2_SPLIT else cxd.REAL_GP1
    regs[29] = cxd.SP_INIT
    regs[31] = cxd.SENTINEL
    for idx, r in enumerate((16, 17, 18, 19, 20, 21, 22, 23, 30)):
        regs[r] = 0x11110000 + idx
    hi_lo = [0, 0]
    cp0_regs: dict[tuple[int, int], int] = {(12, 0): 0x20400004}
    state = cxd.CxdCpuState(
        ic=1,
        ucp_regs=dict(ucp_regs),
        ucp_strict=True,
        ucp_fifo_ready_regs=ready_ucp_regs,
    )

    ram: dict[int, int] = {}
    ram_src: dict[int, Any] = {}
    for addr, blob in base_writes:
        for i in range(0, len(blob), 4):
            a = (addr + i) & cxd.MASK
            pa = (a & 0x1FFFFFFF) if (0x80000000 <= a < 0x84000000 or 0xA0000000 <= a < 0xA4000000) else a
            ram[pa] = struct.unpack_from("<I", blob, i)[0]
    for addr, val in extra_patches:
        ram[addr & 0x1FFFFFFF] = val & cxd.MASK

    def read_u32(addr: int) -> int | None:
        a = addr & cxd.MASK
        if (a & 3) != 0:
            return None
        if 0x80000000 <= a < 0x84000000 or 0xA0000000 <= a < 0xA4000000:
            pa = a & 0x1FFFFFFF
            if pa in ram:
                return ram[pa]
            if pa + 4 <= raw_len:
                return words[pa >> 2]
            return 0
        if 0xBE000000 <= a < 0xC0000000 or 0xB1000000 <= a < 0xB2000000:
            return 0
        return None

    def write_u32(addr: int, val: int, src: Any = None) -> bool:
        a = addr & cxd.MASK
        if (a & 3) != 0:
            return False
        if 0x80000000 <= a < 0x84000000 or 0xA0000000 <= a < 0xA4000000:
            pa = a & 0x1FFFFFFF
            ram[pa] = val & cxd.MASK
            ram_src[pa] = src
            return True
        if 0xBE000000 <= a < 0xC0000000 or 0xB1000000 <= a < 0xB2000000:
            return True
        return False

    def rbyte(addr: int) -> int | None:
        w = read_u32(addr & ~3)
        return None if w is None else ((w >> ((addr & 3) * 8)) & 0xFF)

    def wbyte(addr: int, bval: int) -> bool:
        al = addr & ~3
        w = read_u32(al)
        if w is None:
            return False
        sh = (addr & 3) * 8
        return write_u32(al, (w & ~(0xFF << sh)) | ((bval & 0xFF) << sh))

    def rhalf(addr: int) -> int | None:
        if addr & 1:
            return None
        w = read_u32(addr & ~3)
        return None if w is None else ((w >> ((addr & 2) * 8)) & 0xFFFF)

    def whalf(addr: int, hval: int) -> bool:
        if addr & 1:
            return False
        al = addr & ~3
        w = read_u32(al)
        if w is None:
            return False
        sh = (addr & 2) * 8
        return write_u32(al, (w & ~(0xFFFF << sh)) | ((hval & 0xFFFF) << sh))

    def rec_br(bpc: int, s_rs: Any, s_rt: Any, bop: int, v_rs: int, v_rt: int) -> None:
        if s_rs is not None or s_rt is not None:
            branch_hist.append((bpc, s_rs, s_rt, bop, v_rs, v_rt))
            if len(branch_hist) > 48:
                del branch_hist[:-24]

    pc = va
    delay_target: int | None = None
    branch_hist: list[Any] = []
    touched_mmio = False
    touched_ucp = False
    touched_cp0 = False
    used_jalr = False

    for step in range(max_steps):
        if pc == cxd.SENTINEL:
            if regs[29] != cxd.SP_INIT:
                return ("ABI_FAIL", pc, None)
            for idx, r in enumerate((16, 17, 18, 19, 20, 21, 22, 23, 30)):
                if regs[r] != 0x11110000 + idx:
                    return ("ABI_FAIL", pc, None)
            return ("OK", regs[2], (step, state.ic, touched_mmio, touched_ucp, touched_cp0, used_jalr))
        if pc in abort_vas or (pc == COLD_ASSERT_LOG_VA and regs[5] == 7):
            return ("ASSERT", pc, branch_hist[-16:])
        off = pc - cxd.IMAGE_BASE
        if off < 0 or (off & 3) or off + 4 > raw_len:
            return ("FETCH_FAIL", pc, None)
        w = words[off >> 2]
        nxt = delay_target if delay_target is not None else ((pc + 4) & cxd.MASK)
        delay_target = None

        cxd_i = cxd.decode_cxd_insn(w, pc)
        if cxd_i is not None:
            if cxd_i.mnemonic in ("ucp_rd", "ucp_wr", "ucp_wait"):
                touched_ucp = True
            ok_c = cxd.execute_cxd_on_regs(
                cxd_i,
                lambda r: regs[r],
                lambda r, v: regs.__setitem__(r, v & cxd.MASK) if r else None,
                lambda: hi_lo[0],
                lambda v: hi_lo.__setitem__(0, v & cxd.MASK),
                lambda: hi_lo[1],
                lambda v: hi_lo.__setitem__(1, v & cxd.MASK),
                state,
            )
            if not ok_c:
                return ("HALT" if state.halted else "CXD_FAIL", pc, None)
            if cxd_i.rd:
                reg_src[cxd_i.rd] = None
            regs[0] = 0
            pc = nxt
            continue

        op = (w >> 26) & 0x3F
        rs = (w >> 21) & 0x1F
        rt = (w >> 16) & 0x1F
        rd = (w >> 11) & 0x1F
        sa = (w >> 6) & 0x1F
        fn = w & 0x3F
        imm = w & 0xFFFF
        simm = cxd._s16(imm)

        if op == 0:
            if fn == 0x00:
                regs[rd] = (regs[rt] << sa) & cxd.MASK
                reg_src[rd] = reg_src[rt]
            elif fn == 0x02:
                regs[rd] = (
                    (((regs[rt] >> sa) | (regs[rt] << (32 - sa))) & cxd.MASK)
                    if rs == 1
                    else ((regs[rt] >> sa) & cxd.MASK)
                )
                reg_src[rd] = reg_src[rt]
            elif fn == 0x03:
                regs[rd] = (cxd._s32(regs[rt]) >> sa) & cxd.MASK
                reg_src[rd] = reg_src[rt]
            elif fn == 0x04:
                regs[rd] = (regs[rt] << (regs[rs] & 31)) & cxd.MASK
                reg_src[rd] = reg_src[rt] or reg_src[rs]
            elif fn == 0x06:
                sh = regs[rs] & 31
                regs[rd] = (
                    (((regs[rt] >> sh) | (regs[rt] << ((32 - sh) & 31))) & cxd.MASK)
                    if sa == 1
                    else ((regs[rt] >> sh) & cxd.MASK)
                )
                reg_src[rd] = reg_src[rt] or reg_src[rs]
            elif fn == 0x07:
                regs[rd] = (cxd._s32(regs[rt]) >> (regs[rs] & 31)) & cxd.MASK
                reg_src[rd] = reg_src[rt] or reg_src[rs]
            elif fn == 0x08:
                tgt = regs[rs]
                if rs != 31 and not (cxd.IMAGE_BASE <= tgt < cxd.IMAGE_BASE + raw_len):
                    return ("JALR_BAD", tgt, reg_src[rs])
                delay_target = tgt
            elif fn == 0x09:
                used_jalr = True
                tgt = regs[rs]
                if not (cxd.IMAGE_BASE <= tgt < cxd.IMAGE_BASE + raw_len):
                    return ("JALR_BAD", tgt, reg_src[rs])
                regs[rd] = (pc + 8) & cxd.MASK
                reg_src[rd] = None
                delay_target = tgt
            elif fn == 0x0A:
                if regs[rt] == 0:
                    regs[rd] = regs[rs]
                    reg_src[rd] = reg_src[rs]
            elif fn == 0x0B:
                if regs[rt] != 0:
                    regs[rd] = regs[rs]
                    reg_src[rd] = reg_src[rs]
            elif fn == 0x0D:
                return ("ASSERT", pc, branch_hist[-16:])
            elif fn == 0x0F:
                pass
            elif fn == 0x10:
                regs[rd] = hi_lo[0]
                reg_src[rd] = None
            elif fn == 0x11:
                hi_lo[0] = regs[rs]
            elif fn == 0x12:
                regs[rd] = hi_lo[1]
                reg_src[rd] = None
            elif fn == 0x13:
                hi_lo[1] = regs[rs]
            elif fn == 0x18:
                prod = cxd._s32(regs[rs]) * cxd._s32(regs[rt])
                hi_lo[1], hi_lo[0] = prod & cxd.MASK, (prod >> 32) & cxd.MASK
            elif fn == 0x19:
                prod = regs[rs] * regs[rt]
                hi_lo[1], hi_lo[0] = prod & cxd.MASK, (prod >> 32) & cxd.MASK
            elif fn == 0x1A:
                b = cxd._s32(regs[rt])
                if b == 0:
                    return ("DIV0", pc, reg_src[rt])
                a = cxd._s32(regs[rs])
                q = int(a / b)
                hi_lo[1], hi_lo[0] = q & cxd.MASK, (a - q * b) & cxd.MASK
            elif fn == 0x1B:
                b = regs[rt]
                if b == 0:
                    return ("DIV0", pc, reg_src[rt])
                hi_lo[1], hi_lo[0] = (regs[rs] // b) & cxd.MASK, (regs[rs] % b) & cxd.MASK
            elif fn in (0x20, 0x21):
                regs[rd] = (regs[rs] + regs[rt]) & cxd.MASK
                if reg_src[rs] is not None and reg_src[rt] is not None:
                    reg_src[rd] = ("BINOP", reg_src[rs], reg_src[rt])
                else:
                    reg_src[rd] = reg_src[rs] or reg_src[rt]
            elif fn in (0x22, 0x23):
                regs[rd] = (regs[rs] - regs[rt]) & cxd.MASK
                if reg_src[rs] is not None and reg_src[rt] is not None:
                    reg_src[rd] = ("BINOP", reg_src[rs], reg_src[rt])
                else:
                    reg_src[rd] = reg_src[rs] or reg_src[rt]
            elif fn == 0x24:
                regs[rd] = regs[rs] & regs[rt]
                reg_src[rd] = (
                    ("BINOP", reg_src[rs], reg_src[rt])
                    if (reg_src[rs] is not None and reg_src[rt] is not None)
                    else (reg_src[rs] or reg_src[rt])
                )
            elif fn == 0x25:
                regs[rd] = regs[rs] | regs[rt]
                if rt == 0:
                    reg_src[rd] = reg_src[rs]
                elif rs == 0:
                    reg_src[rd] = reg_src[rt]
                elif reg_src[rs] is not None and reg_src[rt] is not None:
                    reg_src[rd] = ("BINOP", reg_src[rs], reg_src[rt])
                else:
                    reg_src[rd] = reg_src[rs] or reg_src[rt]
            elif fn == 0x26:
                regs[rd] = regs[rs] ^ regs[rt]
                reg_src[rd] = (
                    ("BINOP", reg_src[rs], reg_src[rt])
                    if (reg_src[rs] is not None and reg_src[rt] is not None)
                    else (reg_src[rs] or reg_src[rt])
                )
            elif fn == 0x27:
                regs[rd] = (~(regs[rs] | regs[rt])) & cxd.MASK
                reg_src[rd] = reg_src[rs] or reg_src[rt]
            elif fn == 0x2A:
                regs[rd] = 1 if cxd._s32(regs[rs]) < cxd._s32(regs[rt]) else 0
                if reg_src[rs] is not None and reg_src[rt] is not None:
                    reg_src[rd] = ("CMP_PAIR", reg_src[rs], reg_src[rt], cxd._s32(regs[rs]), cxd._s32(regs[rt]))
                elif reg_src[rs] is not None:
                    reg_src[rd] = ("CMP_IMM", reg_src[rs], cxd._s32(regs[rt]))
                elif reg_src[rt] is not None:
                    reg_src[rd] = ("CMP_IMM", reg_src[rt], cxd._s32(regs[rs]))
                else:
                    reg_src[rd] = None
            elif fn == 0x2B:
                regs[rd] = 1 if regs[rs] < regs[rt] else 0
                if reg_src[rs] is not None and reg_src[rt] is not None:
                    reg_src[rd] = ("CMP_PAIR", reg_src[rs], reg_src[rt], regs[rs], regs[rt])
                elif reg_src[rs] is not None:
                    reg_src[rd] = ("CMP_IMM", reg_src[rs], regs[rt])
                elif reg_src[rt] is not None:
                    reg_src[rd] = ("CMP_IMM", reg_src[rt], regs[rs])
                else:
                    reg_src[rd] = None
            else:
                return ("UNK", w, pc)
        elif op == 1:
            s_v = cxd._s32(regs[rs])
            if rt == 0:
                cond = s_v < 0
            elif rt == 1:
                cond = s_v >= 0
            elif rt == 2:
                cond = s_v < 0
                if not cond:
                    rec_br(pc, reg_src[rs], None, 100 + rt, s_v, 0)
                    pc = (pc + 8) & cxd.MASK
                    continue
            elif rt == 3:
                cond = s_v >= 0
                if not cond:
                    rec_br(pc, reg_src[rs], None, 100 + rt, s_v, 0)
                    pc = (pc + 8) & cxd.MASK
                    continue
            elif rt == 0x10:
                regs[31] = (pc + 8) & cxd.MASK
                reg_src[31] = None
                cond = s_v < 0
            elif rt == 0x11:
                regs[31] = (pc + 8) & cxd.MASK
                reg_src[31] = None
                cond = s_v >= 0
            else:
                return ("UNK", w, pc)
            rec_br(pc, reg_src[rs], None, 100 + rt, s_v, 0)
            if cond:
                delay_target = (pc + 4 + (simm << 2)) & cxd.MASK
        elif op == 2:
            delay_target = ((pc + 4) & 0xF0000000) | ((w & 0x03FFFFFF) << 2)
        elif op == 3:
            regs[31] = (pc + 8) & cxd.MASK
            reg_src[31] = None
            delay_target = ((pc + 4) & 0xF0000000) | ((w & 0x03FFFFFF) << 2)
        elif op in (4, 5, 6, 7):
            cond = (
                (regs[rs] == regs[rt]) if op == 4 else
                (regs[rs] != regs[rt]) if op == 5 else
                (cxd._s32(regs[rs]) <= 0) if op == 6 else
                (cxd._s32(regs[rs]) > 0)
            )
            rec_br(pc, reg_src[rs], reg_src[rt] if op in (4, 5) else None, op, regs[rs], regs[rt])
            if cond:
                delay_target = (pc + 4 + (simm << 2)) & cxd.MASK
        elif op in (8, 9):
            regs[rt] = (regs[rs] + simm) & cxd.MASK
            reg_src[rt] = None if rs in (0, 28, 29) else reg_src[rs]
        elif op == 10:
            regs[rt] = 1 if cxd._s32(regs[rs]) < simm else 0
            reg_src[rt] = ("CMP_IMM", reg_src[rs], simm) if reg_src[rs] is not None else None
        elif op == 11:
            regs[rt] = 1 if regs[rs] < (simm & cxd.MASK) else 0
            reg_src[rt] = ("CMP_IMM", reg_src[rs], simm & cxd.MASK) if reg_src[rs] is not None else None
        elif op == 12:
            regs[rt] = regs[rs] & imm
            reg_src[rt] = ("MASK", reg_src[rs], imm) if reg_src[rs] is not None else None
        elif op == 13:
            regs[rt] = regs[rs] | imm
            reg_src[rt] = reg_src[rs] if rs != 0 else None
        elif op == 14:
            regs[rt] = regs[rs] ^ imm
            reg_src[rt] = reg_src[rs] if rs != 0 else None
        elif op == 15:
            regs[rt] = (imm << 16) & cxd.MASK
            reg_src[rt] = None
        elif op == 16:
            touched_cp0 = True
            if rs == 0 and (w & 0x7F8) == 0:
                regs[rt] = cp0_regs.get((rd, w & 7), 0) & cxd.MASK
                reg_src[rt] = None
            elif rs == 4 and (w & 0x7F8) == 0:
                cp0_regs[(rd, w & 7)] = regs[rt] & cxd.MASK
            elif rs == 11 and rd == 12 and (w & 0x7DF) == 0:
                regs[rt] = cp0_regs.get((12, 0), 0) & cxd.MASK
                reg_src[rt] = None
                sc = (w >> 5) & 1
                cp0_regs[(12, 0)] = (
                    (cp0_regs.get((12, 0), 0) | 1) if sc else (cp0_regs.get((12, 0), 0) & ~1)
                )
            else:
                return ("UNK", w, pc)
        elif op in (20, 21, 22, 23):
            cond = (
                (regs[rs] == regs[rt]) if op == 20 else
                (regs[rs] != regs[rt]) if op == 21 else
                (cxd._s32(regs[rs]) <= 0) if op == 22 else
                (cxd._s32(regs[rs]) > 0)
            )
            rec_br(pc, reg_src[rs], reg_src[rt] if op in (20, 21) else None, op, regs[rs], regs[rt])
            if cond:
                delay_target = (pc + 4 + (simm << 2)) & cxd.MASK
            else:
                pc = (pc + 8) & cxd.MASK
                continue
        elif op == 28:
            if fn == 2:
                regs[rd] = (cxd._s32(regs[rs]) * cxd._s32(regs[rt])) & cxd.MASK
                reg_src[rd] = reg_src[rs] or reg_src[rt]
            elif fn == 0:
                acc = ((hi_lo[0] << 32) | hi_lo[1]) + cxd._s32(regs[rs]) * cxd._s32(regs[rt])
                hi_lo[1], hi_lo[0] = acc & cxd.MASK, (acc >> 32) & cxd.MASK
            elif fn == 1:
                acc = ((hi_lo[0] << 32) | hi_lo[1]) + regs[rs] * regs[rt]
                hi_lo[1], hi_lo[0] = acc & cxd.MASK, (acc >> 32) & cxd.MASK
            elif fn == 4:
                acc = ((hi_lo[0] << 32) | hi_lo[1]) - cxd._s32(regs[rs]) * cxd._s32(regs[rt])
                hi_lo[1], hi_lo[0] = acc & cxd.MASK, (acc >> 32) & cxd.MASK
            elif fn == 5:
                acc = ((hi_lo[0] << 32) | hi_lo[1]) - regs[rs] * regs[rt]
                hi_lo[1], hi_lo[0] = acc & cxd.MASK, (acc >> 32) & cxd.MASK
            elif fn == 0x20:
                v = regs[rs]
                c = 0
                for b in range(31, -1, -1):
                    if (v >> b) & 1:
                        break
                    c += 1
                regs[rd] = c
                reg_src[rd] = reg_src[rs]
            elif fn == 0x21:
                v = regs[rs]
                c = 0
                for b in range(31, -1, -1):
                    if not ((v >> b) & 1):
                        break
                    c += 1
                regs[rd] = c
                reg_src[rd] = reg_src[rs]
            else:
                return ("UNK", w, pc)
        elif op == 31:
            if fn == 0:
                msbd = rd
                regs[rt] = (regs[rs] >> sa) & ((1 << (msbd + 1)) - 1)
                reg_src[rt] = ("EXT", reg_src[rs], sa, msbd + 1) if reg_src[rs] is not None else None
            elif fn == 4:
                msb = rd
                width = msb - sa + 1
                if width <= 0:
                    return ("UNK", w, pc)
                mask = ((1 << width) - 1) << sa
                regs[rt] = (regs[rt] & ~mask) | ((regs[rs] << sa) & mask)
                reg_src[rt] = reg_src[rs] or reg_src[rt]
            elif fn == 0x20:
                if sa == 0x10:
                    v = regs[rt] & 0xFF
                    regs[rd] = (v - 0x100) & cxd.MASK if v & 0x80 else v
                elif sa == 0x18:
                    v = regs[rt] & 0xFFFF
                    regs[rd] = (v - 0x10000) & cxd.MASK if v & 0x8000 else v
                elif sa == 0x02:
                    v = regs[rt]
                    regs[rd] = (
                        ((v & 0xFF) << 8)
                        | ((v >> 8) & 0xFF)
                        | (((v >> 16) & 0xFF) << 24)
                        | (((v >> 24) & 0xFF) << 16)
                    )
                else:
                    return ("UNK", w, pc)
                reg_src[rd] = reg_src[rt]
            else:
                return ("UNK", w, pc)
        elif op in (32, 33, 34, 35, 36, 37, 38):
            addr = (regs[rs] + simm) & cxd.MASK
            if 0xBE000000 <= addr < 0xC0000000 or 0xB1000000 <= addr < 0xB2000000:
                touched_mmio = True
            if op == 32:
                b = rbyte(addr)
                if b is None:
                    return ("RD_FAIL", addr, reg_src[rs])
                regs[rt] = (b - 0x100) & cxd.MASK if b & 0x80 else b
                reg_src[rt] = ("MEM", addr & ~3, addr & 3, b, 32)
            elif op == 36:
                b = rbyte(addr)
                if b is None:
                    return ("RD_FAIL", addr, reg_src[rs])
                regs[rt] = b
                reg_src[rt] = ("MEM", addr & ~3, addr & 3, b, 36)
            elif op == 33:
                h = rhalf(addr)
                if h is None:
                    return ("RD_FAIL", addr, reg_src[rs])
                regs[rt] = (h - 0x10000) & cxd.MASK if h & 0x8000 else h
                reg_src[rt] = ("MEM", addr & ~3, addr & 2, h, 33)
            elif op == 37:
                h = rhalf(addr)
                if h is None:
                    return ("RD_FAIL", addr, reg_src[rs])
                regs[rt] = h
                reg_src[rt] = ("MEM", addr & ~3, addr & 2, h, 37)
            elif op == 35:
                v = read_u32(addr)
                if v is None:
                    return ("RD_FAIL", addr, reg_src[rs])
                regs[rt] = v
                pa_r = addr & 0x1FFFFFFF
                reg_src[rt] = (
                    ram_src[pa_r]
                    if (pa_r in ram_src and ram_src[pa_r] is not None)
                    else ("MEM", addr, 0, v, 35)
                )
            elif op == 34:
                al = addr & ~3
                w0 = read_u32(al)
                if w0 is None:
                    return ("RD_FAIL", addr, reg_src[rs])
                shift = (3 - (addr & 3)) * 8
                regs[rt] = ((regs[rt] & ((1 << shift) - 1)) | ((w0 << shift) & cxd.MASK)) & cxd.MASK
                reg_src[rt] = ("MEM", al, 0, regs[rt], 35)
            elif op == 38:
                al = addr & ~3
                w0 = read_u32(al)
                if w0 is None:
                    return ("RD_FAIL", addr, reg_src[rs])
                shift = (addr & 3) * 8
                keep = (~((1 << (32 - shift)) - 1)) & cxd.MASK
                regs[rt] = ((regs[rt] & keep) | (w0 >> shift)) & cxd.MASK
                reg_src[rt] = ("MEM", al, 0, regs[rt], 35)
        elif op in (40, 41, 42, 43, 46):
            addr = (regs[rs] + simm) & cxd.MASK
            if 0xBE000000 <= addr < 0xC0000000 or 0xB1000000 <= addr < 0xB2000000:
                touched_mmio = True
            if op == 40:
                ok_w = wbyte(addr, regs[rt])
            elif op == 41:
                ok_w = whalf(addr, regs[rt])
            elif op == 43:
                ok_w = write_u32(addr, regs[rt], reg_src[rt])
            elif op == 42:
                al = addr & ~3
                w0 = read_u32(al)
                if w0 is None:
                    ok_w = False
                else:
                    sh = (3 - (addr & 3)) * 8
                    mask = (1 << (32 - sh)) - 1
                    ok_w = write_u32(al, (w0 & ~mask) | ((regs[rt] >> sh) & mask))
            else:
                al = addr & ~3
                w0 = read_u32(al)
                if w0 is None:
                    ok_w = False
                else:
                    sh = (addr & 3) * 8
                    mask = (1 << sh) - 1
                    ok_w = write_u32(al, (w0 & mask) | ((regs[rt] << sh) & cxd.MASK))
            if not ok_w:
                return ("WR_FAIL", addr, reg_src[rs])
        elif op in (47, 51):
            pass
        else:
            return ("UNK", w, pc)

        regs[0] = 0
        reg_src[0] = None
        pc = nxt
    return ("TIMEOUT", pc, None)


def solve_concolic_v5(
    words: tuple[int, ...],
    raw_len: int,
    va: int,
    base_writes: tuple[tuple[int, bytes], ...],
    ucp_regs: dict[int, int],
    vt_by_slot: dict[int, list[int]],
    abort_vas: frozenset[int],
    ready_ucp_regs: frozenset[int] = READY_BIT0_UCP_REGS_V5,
    max_steps: int = 10000,
) -> tuple[list[tuple[tuple[int, int, int, int], tuple[tuple[int, int], ...]]], bool]:
    """Find >= 2 distinct concrete (args, patches) profiles reaching SENTINEL cleanly.

    Returns ``(profiles, saw_timeout)``.
    """
    solved: list[tuple[tuple[int, int, int, int], tuple[tuple[int, int], ...]]] = []
    seen_keys: set[Any] = set()
    saw_timeout = False
    for init_args in INIT_ARG_SHAPES_V5:
        args = list(init_args)
        patches: dict[int, int] = {}
        buf_to_parent: dict[int, int] = {}
        vt_tried: dict[int, int] = defaultdict(int)
        val_tried: dict[int, set[int]] = defaultdict(set)
        arg_tried: dict[int, set[int]] = defaultdict(set)
        pool_idx = 0
        for _ in range(38):
            p_tuple = tuple(sorted(patches.items()))
            st, val, info = _run_concolic_trace_v5(
                words, raw_len, va, args[0], args[1], args[2], args[3],
                base_writes, p_tuple, ucp_regs, abort_vas,
                ready_ucp_regs=ready_ucp_regs, max_steps=max_steps,
            )
            if st == "TIMEOUT":
                saw_timeout = True
            if st == "OK":
                key = (tuple(args), p_tuple)
                if key not in seen_keys:
                    seen_keys.add(key)
                    solved.append((tuple(args), p_tuple))
                if len(solved) == 1:
                    for alt_args in (
                        (args[0], args[1] ^ 1, args[2], args[3]),
                        (args[0], args[1], args[2] ^ 1, args[3]),
                        (args[0], args[1], args[2], args[3] ^ 1),
                        (args[0] + 0x400, args[1], args[2], args[3]),
                    ):
                        if (alt_args, p_tuple) in seen_keys:
                            continue
                        st2, _, _ = _run_concolic_trace_v5(
                            words, raw_len, va, alt_args[0], alt_args[1], alt_args[2], alt_args[3],
                            base_writes, p_tuple, ucp_regs, abort_vas,
                            ready_ucp_regs=ready_ucp_regs, max_steps=max_steps,
                        )
                        if st2 == "OK":
                            seen_keys.add((alt_args, p_tuple))
                            solved.append((alt_args, p_tuple))
                            break
                break
            if st in ("RD_FAIL", "WR_FAIL") and info is not None:
                advanced = False
                for tag, node, _ext in _unwrap_all(info):
                    if tag == "MEM":
                        maddr = int(node[1])
                        if RAM_PATCH_LO <= maddr < RAM_PATCH_HI:
                            cur_p = patches.get(maddr, 0)
                            if 0x00100000 <= val < 0x04000000 and e9895._is_kseg0_ram(cur_p):
                                pa_v = cur_p & 0x1FFFFFFF
                                if pa_v not in val_tried[maddr]:
                                    val_tried[maddr].add(pa_v)
                                    patches[maddr] = pa_v
                                    advanced = True
                                    break
                            if (not e9895._is_kseg0_ram(cur_p)) or (cur_p & 3):
                                buf = 0x82D00000 + pool_idx * 0x4000
                                patches[maddr] = buf
                                buf_to_parent[buf] = maddr
                                pool_idx += 1
                                advanced = True
                                break
                    elif tag == "ARG":
                        idx_a = int(node[1]) - 4
                        if (not e9895._is_kseg0_ram(args[idx_a])) and (0x82000000 + idx_a * 0x10000) not in arg_tried[idx_a]:
                            nv = 0x82000000 + idx_a * 0x10000
                            arg_tried[idx_a].add(nv)
                            args[idx_a] = nv
                            advanced = True
                            break
                        elif e9895._is_kseg0_ram(args[idx_a]) and 0 not in arg_tried[idx_a]:
                            arg_tried[idx_a].add(0)
                            args[idx_a] = 0
                            advanced = True
                            break
                if advanced:
                    continue
            if st == "JALR_BAD" and info is not None:
                advanced = False
                for tag, node, _ext in _unwrap_all(info):
                    if tag == "MEM":
                        maddr = int(node[1])
                        buf_base = maddr & ~0x3FFF
                        slot_off = maddr - buf_base
                        parent = buf_to_parent.get(buf_base)
                        if parent is not None and slot_off in vt_by_slot:
                            vts = vt_by_slot[slot_off]
                            ti = vt_tried[parent]
                            if ti < len(vts):
                                patches[parent] = vts[ti]
                                vt_tried[parent] = ti + 1
                                advanced = True
                                break
                        if RAM_PATCH_LO <= maddr < RAM_PATCH_HI and slot_off in vt_by_slot:
                            vts = vt_by_slot[slot_off]
                            ti = vt_tried[maddr]
                            if ti < len(vts):
                                patches[maddr] = vts[ti]
                                vt_tried[maddr] = ti + 1
                                advanced = True
                                break
                if advanced:
                    continue
            if st == "DIV0" and info is not None:
                advanced = False
                for tag, node, _ext in _unwrap_all(info):
                    if tag == "MEM" and patches.get(int(node[1]), 0) == 0:
                        patches[int(node[1])] = 1
                        advanced = True
                        break
                    if tag == "ARG" and args[int(node[1]) - 4] == 0:
                        args[int(node[1]) - 4] = 1
                        advanced = True
                        break
                if advanced:
                    continue
            if st == "ASSERT" and info:
                advanced = False
                for br in reversed(info):
                    _bpc, src_rs, src_rt, bop, v_rs, v_rt = br
                    targets_to_try: list[tuple[str, Any, tuple[int, int] | None, list[int]]] = []
                    if isinstance(src_rs, tuple) and src_rs[0] == "CMP_PAIR":
                        s1, s2, val1, val2 = src_rs[1], src_rs[2], int(src_rs[3]), int(src_rs[4])
                        for tag, node, ext in _unwrap_all(s2):
                            targets_to_try.append(
                                (tag, node, ext, [max(0x1000, (val1 & 0xFFFF) + 0x40), 0x100, 0x10, 1, 0])
                            )
                        for tag, node, ext in _unwrap_all(s1):
                            targets_to_try.append(
                                (tag, node, ext, [0, 1, max(0, (val2 & 0xFFFF) - 4), 0x1000])
                            )
                    else:
                        for side_idx, side_src in enumerate((src_rs, src_rt)):
                            if side_src is None:
                                continue
                            leaves = _unwrap_all(side_src)
                            if not leaves:
                                continue
                            cands: list[int] = []
                            if isinstance(side_src, tuple) and side_src[0] == "CMP_IMM":
                                ic = int(side_src[2]) & cxd.MASK
                                if e9895._is_kseg0_ram(ic) and (ic & 3) == 0:
                                    cands.extend([ic - 4, ic, ic + 4, 0x82D80000])
                                else:
                                    cands.extend([0, 1, max(0, ic - 1), ic, ic + 1, 0x100, 0x1000])
                            elif isinstance(side_src, tuple) and side_src[0] == "MASK":
                                mk = int(side_src[2])
                                cands.extend([0, mk, 1, (~mk) & 0xFFFF])
                            elif bop in (4, 5, 20, 21):
                                other = v_rt if side_idx == 0 else v_rs
                                if other not in (0, 1):
                                    cands.append(int(other))
                                cands.extend([1, 0, 2, 0x40, 0x100, 0x1000, 0x82D80000, 0xFFFFFFFF])
                            else:
                                cands.extend([1, 0, 0x1000, 0xFFFFFFFF, 2, 0x40, 0x82D80000])
                            for tag, node, ext in leaves:
                                targets_to_try.append((tag, node, ext, cands))

                    for tag, node, ext_info, cands in targets_to_try:
                        if tag == "MEM":
                            _, maddr, boff, _oldv, lop = node
                            maddr, boff = int(maddr), int(boff)
                            if RAM_PATCH_LO <= maddr < RAM_PATCH_HI:
                                cur_w = patches.get(maddr, 0)
                                if e9895._is_kseg0_ram(cur_w) and lop in (32, 33, 36, 37):
                                    continue
                                sh = boff * 8
                                for cv in cands:
                                    if ext_info is not None and lop == 35:
                                        esa, ew = ext_info
                                        emask = ((1 << ew) - 1) << esa
                                        nw = (cur_w & ~emask) | ((cv << esa) & emask)
                                    elif lop in (32, 36):
                                        nw = (cur_w & ~(0xFF << sh)) | ((cv & 0xFF) << sh)
                                    elif lop in (33, 37):
                                        nw = (cur_w & ~(0xFFFF << sh)) | ((cv & 0xFFFF) << sh)
                                    else:
                                        nw = cv & cxd.MASK
                                    if nw != cur_w and nw not in val_tried[maddr]:
                                        val_tried[maddr].add(nw)
                                        patches[maddr] = nw
                                        advanced = True
                                        break
                        elif tag == "ARG":
                            idx_a = int(node[1]) - 4
                            for cv in cands:
                                if cv != args[idx_a] and cv not in arg_tried[idx_a]:
                                    arg_tried[idx_a].add(cv)
                                    args[idx_a] = cv
                                    advanced = True
                                    break
                        if advanced:
                            break
                    if advanced:
                        break
                if advanced:
                    continue
            break
        if len(solved) >= 2:
            break
    return solved, saw_timeout


def _is_cold_log_call_site(
    va: int,
    end_va: int,
    words: tuple[int, ...],
    call_va: int,
) -> bool:
    """Return True iff ``jal/j 0x8011b528`` at ``call_va`` is strictly a cold fatal-assert logger.

    Verified statically when EITHER:
    1. A direct ``jal``/``j`` to ``e9895.COLD_ASSERT_VAS`` occurs within 10 insns after ``call_va``; OR
    2. ``$a1`` is set to fatal level ``7`` (``0x24050007`` / ``0x34050007``) within [-6, +1] insns.
    """
    for off in range(8, 44, 4):
        va2 = call_va + off
        if va2 >= end_va:
            break
        w2 = words[(va2 - cxd.IMAGE_BASE) >> 2]
        if ((w2 >> 26) & 0x3F) in (0x02, 0x03):
            tgt = ((va2 + 4) & 0xF0000000) | ((w2 & 0x03FFFFFF) << 2)
            if tgt in e9895.COLD_ASSERT_VAS:
                return True
    for off in (-24, -20, -16, -12, -8, -4, 4):
        va2 = call_va + off
        if va <= va2 < end_va and words[(va2 - cxd.IMAGE_BASE) >> 2] in FATAL_LEVEL7_WORDS:
            return True
    return False


def check_cfg_pure_v4(
    va: int,
    end_va: int,
    words: tuple[int, ...],
    real_set: set[int],
    allow_cold: bool,
) -> tuple[bool, set[int], dict[str, Any]]:
    """Strict full-span pure-CPU + exact CFG ``sp_delta == 0`` & callee-saved ABI verifier.

    Extends ``check_cfg_pure_v3`` ONLY in Tier S2 (``allow_cold=True``):
    - Accepts GCC divide-by-zero ``break 0, 7`` (``0x000001CD``) when preceded within 4 insns by
      ``div``/``divu`` or a branch guard, alongside ``0x0007000D``.
    - Accepts cold-block-only calls to ``0x8011b528`` when EVERY call site passes
      ``_is_cold_log_call_site``.
    Still enforces ZERO UCP, MMIO, CP0, ``jalr``, ``jr != $ra``, ``mtic``/``mfic``, ``halt``,
    ``sdbbp``, ``syscall``, and exact CFG ``sp_delta == 0`` + callee-saved ABI balance.
    """
    nw = (end_va - va) // 4
    if nw <= 0:
        return False, set(), {}
    off0 = (va - cxd.IMAGE_BASE) >> 2

    has_break07 = False
    for i in range(nw):
        if words[off0 + i] == 0x000001CD:
            if not allow_cold:
                return False, set(), {}
            prev_ok = False
            for k in range(max(0, i - 4), i):
                pw = words[off0 + k]
                pop = (pw >> 26) & 0x3F
                pfn = pw & 0x3F
                if (pop == 0 and pfn in (0x1A, 0x1B)) or pop in (0x04, 0x05, 0x14, 0x15):
                    prev_ok = True
                    break
            if not prev_ok:
                return False, set(), {}
            has_break07 = True

    if not has_break07:
        ok, cs, meta = e9895.check_cfg_pure_v3(va, end_va, words, real_set, allow_cold)
    else:
        class _Break07Overlay:
            def __getitem__(self, idx: int) -> int:
                w = words[idx]
                return 0x0007000D if (off0 <= idx < off0 + nw and w == 0x000001CD) else w

        ok, cs, meta = e9895.check_cfg_pure_v3(va, end_va, _Break07Overlay(), real_set, allow_cold)  # type: ignore[arg-type]
        if ok:
            meta = dict(meta)
            meta["has_break7"] = True
            meta["has_break07"] = True

    if not ok:
        return False, set(), {}

    meta = dict(meta)
    if allow_cold and COLD_ASSERT_LOG_VA in cs:
        all_cold = True
        for i in range(nw):
            cur = va + i * 4
            w = words[off0 + i]
            if ((w >> 26) & 0x3F) in (0x02, 0x03):
                tgt = ((cur + 4) & 0xF0000000) | ((w & 0x03FFFFFF) << 2)
                if tgt == COLD_ASSERT_LOG_VA and not _is_cold_log_call_site(va, end_va, words, cur):
                    all_cold = False
                    break
        if all_cold:
            cs = set(cs) - {COLD_ASSERT_LOG_VA}
            meta["has_cold_assert"] = True
            meta["has_cold_log"] = True
    return True, cs, meta


def compute_strict_rec_dag_v4(
    real_vas: list[int],
    real_end: dict[int, int],
    words: tuple[int, ...],
    seed_spec_vas: set[int],
    live_verified_pure_pool: set[int],
) -> tuple[set[int], dict[int, dict[str, Any]]]:
    """Fixed-point strict REC_DAG_V4 closure over ``seed_spec_vas``."""
    real_set = set(real_vas)
    cands: dict[int, tuple[set[int], str, dict[str, Any]]] = {}
    for va in real_vas:
        if va in seed_spec_vas:
            continue
        ok1, cs1, m1 = check_cfg_pure_v4(va, real_end[va], words, real_set, False)
        if ok1 and not (cs1 & e9895.COLD_ASSERT_VAS) and COLD_ASSERT_LOG_VA not in cs1:
            cands[va] = (cs1, "S1", m1)
            continue
        if va in live_verified_pure_pool:
            ok2, cs2, m2 = check_cfg_pure_v4(va, real_end[va], words, real_set, True)
            if ok2:
                cs2_clean = set(cs2) - e9895.COLD_ASSERT_VAS
                cands[va] = (cs2_clean, "S2", m2)

    closed = set(seed_spec_vas)
    newly_closed: set[int] = set()
    meta_out: dict[int, dict[str, Any]] = {}
    while True:
        added = 0
        for va, (cs, tier, m) in list(cands.items()):
            if va in closed:
                continue
            if cs <= closed:
                closed.add(va)
                newly_closed.add(va)
                meta_out[va] = {
                    "tier": tier,
                    "callees": sorted(cs),
                    "has_cold_assert": bool(m.get("has_cold_assert")),
                    "has_break7": bool(m.get("has_break7")),
                    "has_break07": bool(m.get("has_break07")),
                    "has_cold_log": bool(m.get("has_cold_log")),
                    "custom_ops": m.get("custom_ops", []),
                }
                added += 1
        if added == 0:
            break
    return newly_closed, meta_out


def verify_wave4b_strings_unicorn(
    raw: bytes,
    words: tuple[int, ...],
    raw_len: int,
    active_vas: list[int],
    all_strings: list[tuple[int, str]],
    prior_verified_vas: set[int],
    excluded_str_vas: set[int],
    base_writes: tuple[tuple[int, bytes], ...],
    ucp_regs: dict[int, int],
) -> list[list[Any]]:
    """Verify remaining .text-referenced active strings live in Unicorn 2.1.4.

    1. ``FN_ENTRY_ASSERT``: execute unmodified containing active function from its real entry
       ``fn_va`` in Unicorn 2.1.4 (with full CXD custom-ISA hook) and capture exact string
       arguments passed into ``0x80006cec`` / ``0x804e11ec`` / ``0x8011b528`` / ``0x80119868``.
    2. ``LUI_ADDIU_W64``: execute unmodified ``lui_va..add_va+4`` directly in Unicorn 2.1.4
       for any remaining window-64 site not triggered from function entry.
    """
    from unicorn import UC_ARCH_MIPS, UC_HOOK_CODE, UC_MODE_LITTLE_ENDIAN, UC_MODE_MIPS32, Uc
    from unicorn.mips_const import (
        UC_MIPS_REG_A0, UC_MIPS_REG_A1, UC_MIPS_REG_A2, UC_MIPS_REG_A3,
        UC_MIPS_REG_AT, UC_MIPS_REG_FP, UC_MIPS_REG_GP, UC_MIPS_REG_HI,
        UC_MIPS_REG_LO, UC_MIPS_REG_PC, UC_MIPS_REG_RA, UC_MIPS_REG_S0,
        UC_MIPS_REG_S1, UC_MIPS_REG_S2, UC_MIPS_REG_S3, UC_MIPS_REG_S4,
        UC_MIPS_REG_S5, UC_MIPS_REG_S6, UC_MIPS_REG_S7, UC_MIPS_REG_SP,
        UC_MIPS_REG_T0, UC_MIPS_REG_T1, UC_MIPS_REG_T2, UC_MIPS_REG_T3,
        UC_MIPS_REG_T4, UC_MIPS_REG_T5, UC_MIPS_REG_T6, UC_MIPS_REG_T7,
        UC_MIPS_REG_T8, UC_MIPS_REG_T9, UC_MIPS_REG_V0, UC_MIPS_REG_V1,
    )

    uc_gprs = {
        1: UC_MIPS_REG_AT, 2: UC_MIPS_REG_V0, 3: UC_MIPS_REG_V1,
        4: UC_MIPS_REG_A0, 5: UC_MIPS_REG_A1, 6: UC_MIPS_REG_A2, 7: UC_MIPS_REG_A3,
        8: UC_MIPS_REG_T0, 9: UC_MIPS_REG_T1, 10: UC_MIPS_REG_T2, 11: UC_MIPS_REG_T3,
        12: UC_MIPS_REG_T4, 13: UC_MIPS_REG_T5, 14: UC_MIPS_REG_T6, 15: UC_MIPS_REG_T7,
        16: UC_MIPS_REG_S0, 17: UC_MIPS_REG_S1, 18: UC_MIPS_REG_S2, 19: UC_MIPS_REG_S3,
        20: UC_MIPS_REG_S4, 21: UC_MIPS_REG_S5, 22: UC_MIPS_REG_S6, 23: UC_MIPS_REG_S7,
        24: UC_MIPS_REG_T8, 25: UC_MIPS_REG_T9, 28: UC_MIPS_REG_GP, 29: UC_MIPS_REG_SP,
        30: UC_MIPS_REG_FP, 31: UC_MIPS_REG_RA,
    }

    str_by_va = dict(all_strings)
    rem_active = {
        va for va, _ in all_strings if va not in prior_verified_vas and va not in excluded_str_vas
    }
    if not rem_active:
        return []

    n_words = len(words)
    lui_by_hi: dict[int, list[tuple[int, int]]] = {}
    for a, b in e9895.EXEC_TEXT_RANGES:
        for i in range(a >> 2, b >> 2):
            w = words[i]
            if (w >> 26) == 0x0F and ((w >> 21) & 0x1F) == 0:
                lui_by_hi.setdefault(w & 0xFFFF, []).append((i, (w >> 16) & 0x1F))

    fn_to_strs: dict[int, set[int]] = defaultdict(set)
    w64_sites: dict[int, list[tuple[int, int, int]]] = defaultdict(list)
    for va in sorted(rem_active):
        lo = va & 0xFFFF
        hi_add = ((va >> 16) + (1 if lo >= 0x8000 else 0)) & 0xFFFF
        hi_ori = (va >> 16) & 0xFFFF
        for hi_t, op_t in ((hi_add, 0x09), (hi_ori, 0x0D)):
            for idx, rt in lui_by_hi.get(hi_t, []):
                for j in range(idx + 1, min(n_words, idx + 4096)):
                    w2 = words[j]
                    op2 = w2 >> 26
                    if op2 == op_t and ((w2 >> 21) & 0x1F) == rt and (w2 & 0xFFFF) == lo:
                        lva = cxd.IMAGE_BASE + 4 * idx
                        ava = cxd.IMAGE_BASE + 4 * j
                        dst = (w2 >> 16) & 0x1F
                        pos = bisect.bisect_right(active_vas, lva) - 1
                        if pos >= 0:
                            fn_to_strs[active_vas[pos]].add(va)
                        if j - idx <= 64 and dst in uc_gprs:
                            w64_sites[va].append((lva, ava, dst))
                        break
                    if op2 == 0x0F and ((w2 >> 16) & 0x1F) == rt:
                        break

    uc = Uc(UC_ARCH_MIPS, UC_MODE_MIPS32 | UC_MODE_LITTLE_ENDIAN)
    uc.mem_map(0x00000000, 0x04000000)
    uc.mem_write(0x00000000, raw)
    uc.mem_map(0x1E000000, 0x02000000)
    uc.mem_map(0x11000000, 0x01000000)
    for addr, blob in base_writes:
        uc.mem_write(addr & 0x1FFFFFFF, blob)

    def read_cstr_uc(va: int) -> str:
        if not (cxd.IMAGE_BASE <= va < cxd.IMAGE_BASE + raw_len):
            return ""
        pa = va & 0x1FFFFFFF
        b = bytes(uc.mem_read(pa, min(256, raw_len - pa)))
        nul = b.find(0)
        return b[:nul].decode("latin1") if nul >= 0 else ""

    captured_rows: dict[int, list[Any]] = {}
    cur_box: list[Any] = [0, (0, 0, 0, 0), 0]
    cxd_state_box = [
        cxd.CxdCpuState(
            ic=1, ucp_regs=dict(ucp_regs), ucp_strict=True, ucp_fifo_ready_regs=READY_BIT0_UCP_REGS_V5
        )
    ]

    def on_code(u: Any, addr: int, _size: int, _ud: Any) -> None:
        if addr in FN_ENTRY_ASSERT_HOOKS:
            for reg_id in (UC_MIPS_REG_A0, UC_MIPS_REG_A1, UC_MIPS_REG_A2, UC_MIPS_REG_A3):
                rv = u.reg_read(reg_id) & cxd.MASK
                if rv in rem_active and rv not in captured_rows:
                    if read_cstr_uc(rv) == str_by_va[rv]:
                        fva, args_t, bfill = cur_box[0], cur_box[1], cur_box[2]
                        arg_s = ",".join(f"0x{x:x}" for x in args_t)
                        captured_rows[rv] = [
                            f"0x{rv:08x}",
                            "FN_ENTRY_ASSERT",
                            f"0x{fva:08x}",
                            f"hook=0x{addr:08x};fill=0x{bfill:x};args={arg_s}",
                        ]
            if addr in (0x80006CEC, 0x804E11EC):
                u.emu_stop()
                return
        off = addr - cxd.IMAGE_BASE
        if 0 <= off <= raw_len - 4 and (off & 3) == 0:
            w = words[off >> 2]
            cxd_i = cxd.decode_cxd_insn(w, addr)
            if cxd_i is not None:
                ok_c = cxd.execute_cxd_on_regs(
                    cxd_i,
                    lambda r: 0 if r == 0 else (u.reg_read(uc_gprs[r]) & cxd.MASK),
                    lambda r, v: u.reg_write(uc_gprs[r], v & cxd.MASK) if r in uc_gprs else None,
                    lambda: u.reg_read(UC_MIPS_REG_HI) & cxd.MASK,
                    lambda v: u.reg_write(UC_MIPS_REG_HI, v & cxd.MASK),
                    lambda: u.reg_read(UC_MIPS_REG_LO) & cxd.MASK,
                    lambda v: u.reg_write(UC_MIPS_REG_LO, v & cxd.MASK),
                    cxd_state_box[0],
                )
                if ok_c:
                    u.reg_write(UC_MIPS_REG_PC, addr + 4)
                else:
                    u.emu_stop()

    hh = uc.hook_add(UC_HOOK_CODE, on_code)

    arg_grid: tuple[tuple[int, int, int, int], ...] = (
        (0, 0, 0, 0),
        (1, 0, 0, 0),
        (0xFF, 0xFF, 0, 0),
        (0x82000000, 0, 0, 0),
        (0x82000004, 0, 0, 0),
        (0x82000004, 0x82010000, 0, 0),
        (0x82000000, 1, 0, 0),
        (0x82000000, 0, 1, 0),
        (0x82000000, 0xFF, 0, 0),
        (0x82000000, 0, 0xFF, 0),
        (0x82000000, 0xFF, 0xFF, 0xFF),
        (0x82000000, 0x82010000, 0, 0),
        (0x82000000, 0x82010000, 1, 0),
        (0x82000000, 0x82010000, 0xFF, 0),
        (0x82000000, 0x82010000, 0x82020000, 0),
        (0x82000000, 0x82010004, 0x82020000, 0),
        (0x82000000, 0, 0x82010000, 0),
        (0x82000000, 1, 0x82010000, 0),
    )
    buf_fills = (0, 1, 0xFF, 0x82008000)

    for fn_va in sorted(fn_to_strs):
        targets = fn_to_strs[fn_va]
        for bfill in buf_fills:
            if targets <= set(captured_rows):
                break
            bpat = struct.pack("<I", bfill) * 0x1000
            for args_t in arg_grid:
                if targets <= set(captured_rows):
                    break
                cur_box[0], cur_box[1], cur_box[2] = fn_va, args_t, bfill
                cxd_state_box[0] = cxd.CxdCpuState(
                    ic=1,
                    ucp_regs=dict(ucp_regs),
                    ucp_strict=True,
                    ucp_fifo_ready_regs=READY_BIT0_UCP_REGS_V5,
                )
                uc.mem_write(0x02000000, bpat)
                uc.mem_write(0x02010000, bpat)
                uc.mem_write(0x02020000, bpat)
                uc.mem_write(0x03FEF000, b"\x00" * 0x2000)
                for addr, blob in base_writes:
                    uc.mem_write(addr & 0x1FFFFFFF, blob)
                uc.reg_write(UC_MIPS_REG_GP, cxd.REAL_GP2 if fn_va >= cxd.IMG2_SPLIT else cxd.REAL_GP1)
                uc.reg_write(UC_MIPS_REG_SP, 0x83FF0000)
                uc.reg_write(UC_MIPS_REG_RA, cxd.SENTINEL)
                uc.reg_write(UC_MIPS_REG_A0, args_t[0])
                uc.reg_write(UC_MIPS_REG_A1, args_t[1])
                uc.reg_write(UC_MIPS_REG_A2, args_t[2])
                uc.reg_write(UC_MIPS_REG_A3, args_t[3])
                try:
                    uc.emu_start(fn_va, cxd.SENTINEL, count=6000)
                except Exception:
                    pass

    uc.hook_del(hh)

    # 2. Direct LUI_ADDIU_W64 live Unicorn verification for any remaining window-64 site
    for str_va in sorted(w64_sites):
        if str_va in captured_rows:
            continue
        ok_v = False
        for lui_va, add_va, dst in w64_sites[str_va]:
            stop_va = add_va + 4
            for reg_fill in (0, 1, 0xFFFFFFFF, 0x82000000):
                uc.ctl_remove_cache(lui_va, max(lui_va + 256, stop_va + 8))
                for r_idx, r_id in uc_gprs.items():
                    if r_idx == 28:
                        uc.reg_write(r_id, cxd.REAL_GP2 if lui_va >= cxd.IMG2_SPLIT else cxd.REAL_GP1)
                    elif r_idx == 29:
                        uc.reg_write(r_id, 0x83FF0000)
                    elif r_idx == 31:
                        uc.reg_write(r_id, cxd.SENTINEL)
                    else:
                        uc.reg_write(r_id, reg_fill)
                try:
                    uc.emu_start(lui_va, stop_va, count=128)
                except Exception:
                    continue
                val_dst = uc.reg_read(uc_gprs[dst]) & cxd.MASK
                if val_dst == str_va and read_cstr_uc(str_va) == str_by_va[str_va]:
                    captured_rows[str_va] = [
                        f"0x{str_va:08x}",
                        "LUI_ADDIU_W64",
                        f"0x{lui_va:08x}",
                        f"0x{add_va:08x}",
                    ]
                    ok_v = True
                    break
            if ok_v:
                break

    return [captured_rows[va] for va in sorted(captured_rows)]


def read_e9900_fn_ledger(map_dir: Path) -> tuple[dict[str, Any], list[list[Any]]]:
    idx = json.loads((map_dir / FN_INDEX_NAME).read_text(encoding="utf-8"))
    rows: list[list[Any]] = []
    for part in idx["parts"]:
        p = map_dir / part["file"]
        blob = p.read_bytes()
        if len(blob) != int(part["bytes"]) or _sha256_bytes(blob) != part["sha256"]:
            raise RuntimeError(f"E9900 fn ledger integrity mismatch: {part['file']}")
        part_rows = [json.loads(ln) for ln in blob.decode("utf-8").splitlines() if ln.strip()]
        if len(part_rows) != int(part["rows"]):
            raise RuntimeError(f"E9900 fn ledger row count mismatch: {part['file']}")
        rows.extend(part_rows)
    return idx, rows


def read_e9900_str_ledger(map_dir: Path) -> tuple[dict[str, Any], list[list[Any]]]:
    idx = json.loads((map_dir / STR_INDEX_NAME).read_text(encoding="utf-8"))
    rows: list[list[Any]] = []
    for part in idx["parts"]:
        p = map_dir / part["file"]
        blob = p.read_bytes()
        if len(blob) != int(part["bytes"]) or _sha256_bytes(blob) != part["sha256"]:
            raise RuntimeError(f"E9900 str ledger integrity mismatch: {part['file']}")
        part_rows = [json.loads(ln) for ln in blob.decode("utf-8").splitlines() if ln.strip()]
        if len(part_rows) != int(part["rows"]):
            raise RuntimeError(f"E9900 str ledger row count mismatch: {part['file']}")
        rows.extend(part_rows)
    return idx, rows


def _load_prior_including_e9895(map_dir: Path) -> tuple[dict[int, str], set[int], set[int], set[int], set[int]]:
    state_by_va, live_verified_vas, excluded_fn_vas, prior_verified_str_vas = e9895._load_prior_ledgers(map_dir)
    _idx95, rows95 = e9895.read_e9895_fn_ledger(map_dir)
    for r in rows95:
        va = int(r[0], 16)
        state_by_va[va] = r[1]
        if r[6] and isinstance(r[6][0], list):
            live_verified_vas.add(va)
    _sidx95, srows95 = e9895.read_e9895_str_ledger(map_dir)
    for r in srows95:
        prior_verified_str_vas.add(int(r[0], 16))
    excluded_str_vas = {
        int(json.loads(ln)[0], 16)
        for ln in (map_dir / e9895.STR_CURATION_LEDGER_NAME).read_text(encoding="utf-8").splitlines()
        if ln.strip()
    }
    return state_by_va, live_verified_vas, excluded_fn_vas, prior_verified_str_vas, excluded_str_vas


def check_e9900_artifacts(map_dir: Path = MAP_DIR_DEFAULT) -> dict[str, Any]:
    """Fail-closed offline verification of committed E9900 ledgers and dashboard parity."""
    fn_idx, fn_rows = read_e9900_fn_ledger(map_dir)
    str_idx, str_rows = read_e9900_str_ledger(map_dir)

    base = dashboard.load_denominators(map_dir)
    shards = dashboard.load_shards(map_dir)
    fn_cur = dashboard.load_curation(map_dir)
    str_cur = dashboard.load_string_curation(map_dir)
    if fn_cur is None or str_cur is None:
        raise RuntimeError("missing curation manifests")
    dashboard.validate_curation(fn_cur, base, shards, map_dir)
    dashboard.validate_string_curation(str_cur, base, shards, map_dir)

    # 1. Function ledger: 0 overlap with E9668 artifact exclusions, 0 unicorn mismatches
    excluded_fn_vas = {
        int(json.loads(ln)[0], 16)
        for ln in (map_dir / "curation-e9668-artifacts.jsonl").read_text(encoding="utf-8").splitlines()
        if ln.strip()
    }
    fn_vas = {int(r[0], 16) for r in fn_rows}
    if fn_vas & excluded_fn_vas:
        raise RuntimeError("E9900 function ledger overlaps curation-e9668-artifacts.jsonl")
    if int(fn_idx.get("unicorn_mismatches", -1)) != 0:
        raise RuntimeError("E9900 unicorn_mismatches != 0")

    # 2. String ledger: 0 overlap with curation-e9895-strings.jsonl and prior string ledgers
    excluded_str_vas = {
        int(json.loads(ln)[0], 16)
        for ln in (map_dir / e9895.STR_CURATION_LEDGER_NAME).read_text(encoding="utf-8").splitlines()
        if ln.strip()
    }
    prior_str_vas: set[int] = set()
    for _idx_s, p_rows in (
        e9668.read_e9668_str_ledger(map_dir),
        e9895.e9891.read_e9891_str_ledger(map_dir),
        e9895.read_e9895_str_ledger(map_dir),
    ):
        for r in p_rows:
            prior_str_vas.add(int(r[0], 16))
    new_str_vas = {int(r[0], 16) for r in str_rows}
    if new_str_vas & excluded_str_vas:
        raise RuntimeError("E9900 strings overlap curation-e9895-strings.jsonl")
    if new_str_vas & prior_str_vas:
        raise RuntimeError("E9900 strings overlap prior string ledgers")

    vr.verify_shards_agree(map_dir)
    res = dashboard.compute(shards, curation=fn_cur, string_curation=str_cur)
    return {
        "fn_rows": len(fn_rows),
        "fn_artifact_overlap": 0,
        "str_new_rows": len(str_rows),
        "str_curation_overlap": 0,
        "str_prior_overlap": 0,
        "str_live_cumulative": int(str_idx["total_live_verified_cumulative"]),
        "raw_overall_pct": round(res["overall"] * 100.0, 2),
        "curated_overall_pct": round(res["curated_overall"] * 100.0, 2),
        "curated_fn_pct": round(res["curated_metrics"]["functions"]["score"] * 100.0, 2),
        "curated_str_pct": round(res["curated_metrics"]["strings"]["score"] * 100.0, 2),
    }


def run_promote(map_dir: Path = MAP_DIR_DEFAULT, receipt_path: Path = RECEIPT_DEFAULT) -> dict[str, Any]:
    vcd_path = e9668.resolve_vcd_path()
    db_path = e9668.resolve_db_path()
    raw = vcd_path.read_bytes()
    if _sha256_bytes(raw) != cxd.VCD_SHA256:
        raise RuntimeError("canonical vcd_firmware.bin SHA-256 mismatch")
    raw_len = len(raw)
    words = struct.unpack(f"<{raw_len // 4}I", raw[: (raw_len // 4) * 4])

    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    all_funcs = [int(r[0]) for r in conn.execute("SELECT va FROM function ORDER BY va")]
    all_strings = [(int(r[0]), r[1]) for r in conn.execute("SELECT va, text FROM string ORDER BY va")]
    conn.close()

    state_by_va, live_verified_vas, excluded_fn_vas, prior_str_vas, excluded_str_vas = _load_prior_including_e9895(map_dir)
    active_vas = [va for va in all_funcs if va not in excluded_fn_vas]
    real_set = set(active_vas)
    real_end: dict[int, int] = {}
    for idx, va in enumerate(active_vas):
        if idx + 1 < len(active_vas):
            nxt = active_vas[idx + 1]
            if va < 0x80170000 and nxt >= 0x80170000:
                real_end[va] = 0x80170000
            elif va < 0x80531000 and nxt >= 0x80531000:
                real_end[va] = 0x80531000
            else:
                real_end[va] = min(nxt, va + 0x10000)
        else:
            real_end[va] = min(va + 0x1000, cxd.IMAGE_BASE + raw_len)

    # 1. Build Wave 4b SPU + MBP boot-warmup RAM seeds and UCP banks
    base_writes, boot_meta = build_wave4b_mem_writes(raw, words, raw_len)
    ucp_ready_base, ucp_idle_base, _ = e9668.build_ucp_hardware_banks(words)
    ucp_ready = dict(ucp_ready_base)
    ucp_ready[0x370] = 1
    ucp_idle = dict(ucp_idle_base)
    ucp_idle[0x370] = 0
    vtables, vt_by_slot = e9895._discover_rodata_vtables_expanded(words, real_set, set(state_by_va.keys()))
    abort_vas = e9895._discover_abort_vas(words) | EXTRA_ABORT_VAS_V5

    # 2. Concolic V5 solver + MANDATORY live dual-engine Unicorn 2.1.4 + Python verification
    loc_vas = [va for va in active_vas if state_by_va.get(va) not in ("S", "D")]
    runner = cxd.UnicornCxdMipsRunner(raw)
    live_rows_by_va: dict[int, list[Any]] = {}
    newly_live_pure_vas: set[int] = set()
    unicorn_mismatches = 0

    for va in loc_vas:
        profs, saw_timeout = solve_concolic_v5(
            words, raw_len, va, base_writes, ucp_ready, vt_by_slot, abort_vas,
            ready_ucp_regs=READY_BIT0_UCP_REGS_V5, max_steps=10000,
        )
        used_bank_name = "READY"
        used_ucp_bank = ucp_ready
        used_ready_regs = READY_BIT0_UCP_REGS_V5
        if len(profs) < 2 and saw_timeout:
            profs_idle, _ = solve_concolic_v5(
                words, raw_len, va, base_writes, ucp_idle, vt_by_slot, abort_vas,
                ready_ucp_regs=frozenset(), max_steps=10000,
            )
            if len(profs_idle) >= 2:
                profs = profs_idle
                used_bank_name = "IDLE"
                used_ucp_bank = ucp_idle
                used_ready_regs = frozenset()
        if len(profs) < 2:
            continue

        verified_profs: list[list[Any]] = []
        verified_v0s: list[str] = []
        any_mmio = False
        any_ucp = False
        any_cp0 = False
        any_jalr = False
        for args_t, p_tuple in profs[:2]:
            a0, a1, a2, a3 = args_t
            mw = base_writes + tuple((addr, struct.pack("<I", val)) for addr, val in p_tuple)
            py_res = cxd.run_cxd_mips_py(
                words, raw_len, va, a0, a1, a2, a3, 0, 0, 0,
                max_steps=10000, ucp_regs=used_ucp_bank, ucp_strict=True, mem_writes=mw,
                ucp_fifo_ready_regs=used_ready_regs, cp0_unicorn_parity=True,
            )
            if py_res["status"] != "OK":
                continue
            uc_ok, uc_v0, uc_st = runner.run(
                va, a0, a1, a2, a3, 0, 0, 0,
                max_steps=10000, mem_writes=mw, ucp_regs=used_ucp_bank, ucp_strict=True,
                ucp_fifo_ready_regs=used_ready_regs,
            )
            if not uc_ok or uc_v0 != py_res["v0"] or uc_st.ic != 1 or py_res["ic"] != 1:
                unicorn_mismatches += 1
                continue
            any_mmio |= bool(py_res.get("touched_mmio"))
            any_ucp |= bool(py_res.get("touched_ucp"))
            any_cp0 |= bool(py_res.get("touched_cp0"))
            any_jalr |= bool(py_res.get("used_jalr"))
            verified_profs.append([
                [f"0x{a0:x}", f"0x{a1:x}", f"0x{a2:x}", f"0x{a3:x}"],
                [[f"0x{m:08x}", f"0x{v:08x}"] for m, v in p_tuple],
            ])
            verified_v0s.append(hex(uc_v0))

        if len(verified_profs) < 2:
            continue

        if used_bank_name == "IDLE":
            method = "MBP_WARMUP_CONCOLIC_V5_UCP_IDLE"
        elif any_cp0:
            method = "MBP_WARMUP_CONCOLIC_V5_CP0"
        elif any_ucp:
            method = "MBP_WARMUP_CONCOLIC_V5_UCP"
        elif any_mmio:
            method = "MBP_WARMUP_CONCOLIC_V5_MMIO"
        elif any_jalr:
            method = "MBP_WARMUP_CONCOLIC_V5_VTABLE"
        else:
            method = "MBP_WARMUP_CONCOLIC_V5_PURE"
            newly_live_pure_vas.add(va)

        sz = real_end[va] - va
        live_rows_by_va[va] = [
            f"0x{va:08x}", "D", "C9R", sz, method,
            [f"0x{va:08x}"], verified_profs, verified_v0s,
        ]

    # 3. Strict REC_DAG_V4 fixed-point closure (Tier S1 pure CFG + Tier S2 live-verified cold-assert/break7/cold-log)
    seed_spec = {va for va in active_vas if state_by_va.get(va) == "S"}
    live_pool_for_s2 = (live_verified_vas | newly_live_pure_vas | set(live_rows_by_va.keys()))
    newly_spec, dag_meta = compute_strict_rec_dag_v4(
        active_vas, real_end, words, seed_spec, live_pool_for_s2
    )

    final_rows: list[list[Any]] = []
    new_s_from_l = 0
    new_s_from_d = 0
    new_d_from_l = 0
    method_counts: Counter[str] = Counter()

    for va in sorted(newly_spec | set(live_rows_by_va.keys())):
        prior_st = state_by_va.get(va, "L")
        sz = real_end[va] - va
        if va in newly_spec:
            info = dag_meta[va]
            method = "REC_DAG_V4_CFG_PURE" if info["tier"] == "S1" else "REC_DAG_V4_LIVE_ASSERT"
            method_counts[method] += 1
            if prior_st == "D":
                new_s_from_d += 1
            else:
                new_s_from_l += 1
            live_row = live_rows_by_va.get(va)
            profs_field = live_row[6] if live_row is not None else [f"0x{c:08x}" for c in info["callees"][:8]]
            v0s_field = live_row[7] if live_row is not None else [
                f"tier={info['tier']}",
                f"cold={int(info['has_cold_assert'])}",
                f"brk7={int(info['has_break7'])}",
                f"brk07={int(info['has_break07'])}",
                f"clog={int(info['has_cold_log'])}",
            ]
            final_rows.append([
                f"0x{va:08x}", "S", "C9R", sz, method,
                [f"0x{c:08x}" for c in info["callees"][:8]],
                profs_field, v0s_field,
            ])
        elif va in live_rows_by_va:
            row = live_rows_by_va[va]
            method_counts[row[4]] += 1
            new_d_from_l += 1
            final_rows.append(row)

    # 4. Write function ledger (LF-only)
    fn_part_text = "".join(json.dumps(r, separators=(",", ":")) + "\n" for r in final_rows)
    fn_part_blob = fn_part_text.encode("utf-8")
    (map_dir / FN_PART_NAME).write_bytes(fn_part_blob)

    delta_located = -(new_s_from_l + new_d_from_l)
    delta_decompiled = new_d_from_l - new_s_from_d
    delta_spec_ready = new_s_from_l + new_s_from_d
    fn_index = {
        "schema_version": 1,
        "evidence": "E9900",
        "delta_by_shard": {
            "C9R": {
                "located": delta_located,
                "decompiled": delta_decompiled,
                "spec_ready": delta_spec_ready,
            }
        },
        "vcd_sha256": cxd.VCD_SHA256,
        "rows": len(final_rows),
        "new_spec_ready_from_located": new_s_from_l,
        "new_spec_ready_from_decompiled": new_s_from_d,
        "new_decompiled_from_located": new_d_from_l,
        "unicorn_mismatches": unicorn_mismatches,
        "mbp_boot_warmup_words": boot_meta["mbp_boot_warmup_words"],
        "rodata_vtables_discovered": len(vtables),
        "method_counts": dict(sorted(method_counts.items())),
        "parts": [
            {
                "file": FN_PART_NAME,
                "rows": len(final_rows),
                "bytes": len(fn_part_blob),
                "sha256": _sha256_bytes(fn_part_blob),
            }
        ],
    }
    (map_dir / FN_INDEX_NAME).write_text(
        json.dumps(fn_index, indent=2) + "\n", encoding="utf-8", newline="\n"
    )

    # 5. Live Unicorn verification of remaining active .text-referenced strings
    new_str_rows = verify_wave4b_strings_unicorn(
        raw, words, raw_len, active_vas, all_strings, prior_str_vas, excluded_str_vas,
        base_writes, ucp_ready,
    )
    str_part_text = "".join(json.dumps(r, separators=(",", ":")) + "\n" for r in new_str_rows)
    str_part_blob = str_part_text.encode("utf-8")
    (map_dir / STR_PART_NAME).write_bytes(str_part_blob)

    str_method_counts = Counter(r[1] for r in new_str_rows)
    str_cum = len(prior_str_vas) + len(new_str_rows)
    str_index = {
        "schema_version": 1,
        "evidence": "E9900",
        "vcd_sha256": cxd.VCD_SHA256,
        "rows": len(new_str_rows),
        "total_live_verified_cumulative": str_cum,
        "method_counts": dict(sorted(str_method_counts.items())),
        "parts": [
            {
                "file": STR_PART_NAME,
                "rows": len(new_str_rows),
                "bytes": len(str_part_blob),
                "sha256": _sha256_bytes(str_part_blob),
            }
        ],
    }
    (map_dir / STR_INDEX_NAME).write_text(
        json.dumps(str_index, indent=2) + "\n", encoding="utf-8", newline="\n"
    )

    # 6. Update ONLY coverage.functions and coverage.strings in C9R_residue.json!
    #    Strings promote from C9R UNMAPPED -> SPEC_READY (preserving C9R LOCATED=382 so
    #    curation_e9895.json remains untouched and 100% valid).
    c9r_path = map_dir / "shards" / "C9R_residue.json"
    c9r_data = json.loads(c9r_path.read_text(encoding="utf-8"))

    fn_cov = c9r_data["coverage"]["functions"]
    fn_cov["located"] = int(fn_cov["located"]) + delta_located
    fn_cov["decompiled"] = int(fn_cov["decompiled"]) + delta_decompiled
    fn_cov["spec_ready"] = int(fn_cov["spec_ready"]) + delta_spec_ready

    str_cov = c9r_data["coverage"]["strings"]
    if int(str_cov["unmapped"]) - len(new_str_rows) < 22:
        raise RuntimeError("C9R unmapped strings would drop below E9895 curated exclusion bound (22)")
    str_cov["unmapped"] = int(str_cov["unmapped"]) - len(new_str_rows)
    str_cov["spec_ready"] = int(str_cov["spec_ready"]) + len(new_str_rows)

    c9r_path.write_text(json.dumps(c9r_data, indent=2) + "\n", encoding="utf-8", newline="\n")

    # 7. Fail-closed verification & receipt write
    summary = check_e9900_artifacts(map_dir)
    receipt = {
        "evidence": "E9900",
        "vcd_sha256": cxd.VCD_SHA256,
        "boot_warmup": boot_meta,
        "functions": {
            "total_rows": len(final_rows),
            "new_spec_ready_from_located": new_s_from_l,
            "new_spec_ready_from_decompiled": new_s_from_d,
            "new_decompiled_from_located": new_d_from_l,
            "unicorn_mismatches": unicorn_mismatches,
            "method_counts": dict(sorted(method_counts.items())),
        },
        "strings": {
            "new_rows": len(new_str_rows),
            "total_live_verified_cumulative": str_cum,
            "method_counts": dict(sorted(str_method_counts.items())),
        },
        "summary": summary,
    }
    receipt_path.parent.mkdir(parents=True, exist_ok=True)
    receipt_path.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8", newline="\n")
    return receipt


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="E9900 Wave 4b MBP warmup, REC_DAG_V4, and live strings promoter")
    parser.add_argument("--map-dir", type=Path, default=MAP_DIR_DEFAULT)
    parser.add_argument("--receipt", type=Path, default=RECEIPT_DEFAULT)
    parser.add_argument("--check", action="store_true", help="verify committed E9900 artifacts offline")
    args = parser.parse_args(argv)
    if args.check:
        summary = check_e9900_artifacts(args.map_dir)
        print(json.dumps(summary, indent=2))
        return 0
    receipt = run_promote(args.map_dir, args.receipt)
    print(json.dumps(receipt["summary"], indent=2))
    print("Functions:", json.dumps(receipt["functions"], indent=2))
    print("Strings:", json.dumps(receipt["strings"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
