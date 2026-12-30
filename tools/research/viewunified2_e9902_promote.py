#!/usr/bin/env python3
"""E3700001 (Wave 5): Live im.elf snapshot + libObj/viewUnified2 .init_array warmup +
multi-level real .rel.dyn vtable replay + recursive-descent CFG & strict Tarjan SCC
closure (REC_DAG_CLOSED) for viewUnified2.so (ILCE-6400 2.00).

Strictly fail-closed under E0886/E9661/E9892:
  - Zero fabricated returns for viewUnified2.so / libObj.so / CautionConfig.so code.
  - Maps all 55 live im_snapshot libraries (excluding ld-*.so from global symbol table so
    libc/libstdc++ win) + CautionConfig.so (0x12000000) + viewUnified2.so (0x10000000),
    relocating R_ARM_RELATIVE, R_ARM_ABS32 (preserving in-place addends), R_ARM_GLOB_DAT,
    and R_ARM_JUMP_SLOT cleanly across all loaded SOs, overlaying live im_snapshot pages,
    and re-applying .rel.plt JUMP_SLOTs + minimal hooked libc allocator/mutex/uipc-ioctl
    (0x80000000..0x8000000f only; all other ioctls fail-closed with S).
  - Runs unmodified libObj.so .init_array (269 ctors), 5 verified libObj.so zero-arg
    subsystem initializers, and unmodified viewUnified2.so .init_array (1,429 ctors),
    committing dirty pages ONLY on clean R returns.
  - Unconditionally rejects U (unbound import), V (ABI violation), S (disallowed SVC/ioctl),
    NULL-guard-only baselines (indices 0..2), and POSIX_IO_BLOCKED_PLT on BOTH
    LIVE_VTABLE_REPLAY and REC_DAG_CLOSED.
  - Emits SHA-256-pinned LF-only docs/viewunified2-map/linked-internal-e9902-index.json +
    chunked parts (< 1.4 MiB each) and updates ONLY `exports` and `functions` in
    docs/viewunified2-map/shards/V*.json (exact VA-by-VA accounting; zero edits to
    abi_items, tags, or imports).
"""
from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
from typing import Any

from capstone import CS_ARCH_ARM, CS_MODE_ARM, CS_MODE_THUMB, Cs
from capstone import arm as cs_arm
from elftools.elf.elffile import ELFFile
from unicorn import (
    UC_ARCH_ARM,
    UC_HOOK_CODE,
    UC_HOOK_INTR,
    UC_HOOK_MEM_INVALID,
    UC_HOOK_MEM_WRITE,
    UC_MODE_THUMB,
    UC_PROT_ALL,
    UC_PROT_READ,
    UC_PROT_WRITE,
    Uc,
    UcError,
)
from unicorn.arm_const import (
    UC_ARM_REG_C13_C0_3,
    UC_ARM_REG_CPSR,
    UC_ARM_REG_FPSCR,
    UC_ARM_REG_LR,
    UC_ARM_REG_PC,
    UC_ARM_REG_R0,
    UC_ARM_REG_R1,
    UC_ARM_REG_R2,
    UC_ARM_REG_R3,
    UC_ARM_REG_R7,
    UC_ARM_REG_R12,
    UC_ARM_REG_SP,
)

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.research import libmpr_image as img_scan
from tools.research import libmpr_object_replay as obj
from tools.research import libmpr_qemu_ipc_trace as ipc_mod
from tools.research import libmpr_qemu_live_promote as qprom
from tools.research import libmpr_symbolic_dag as dag
from tools.research import libmpr_vtable_cfg_promote as vprom
from tools.research import render_viewunified2_status as vu_renderer
from tools.research import viewunified2_dashboard as vu_dashboard

EVIDENCE = "E3700001"
VU_SHA256 = "1e2867b6bff2d4fd4d3b93bacf8c7da0b9a86f266b4ba1763230e33badb6e7f2"
VU_BYTES = 11530552
MAP_DIR = ROOT / "docs" / "viewunified2-map"
SHARDS_DIR = MAP_DIR / "shards"
LEDGER_INDEX_NAME = "linked-internal-e9902-index.json"
LEDGER_PART_PREFIX = "linked-internal-e9902-"
MAX_PART_BYTES = 1_400_000
DEFAULT_RECEIPT_PATH = ROOT / "artifacts" / "analysis" / "viewunified2" / "e9902_promote_receipt.json"

VU_BASE = 0x10000000
CC_BASE = 0x12000000
RUN_BUDGET = 60_000

# [O]-proven viewUnified2.so .rel.dyn real vtable anchors (74/78/61 slots)
VBP_VTABLE_VA = 0x008E386C    # ViewBaseProduct real .rel.dyn vtable (74 slots)
PRIM_VTABLE_VA = 0x008E6228   # 78-slot real .rel.dyn vtable
ALT_VTABLE_VA = 0x008DEE54    # 61-slot real .rel.dyn vtable

# [O]-proven libObj.so zero-arg subsystem initializers (all return clean R in Unicorn 2.1.4)
LIBOBJ_SUBSYSTEM_INITS: tuple[tuple[str, int], ...] = (
    ("WidgetLayouter::sys_initialize", 0x005CB701),
    ("LayouterWrapper::initialize", 0x003CE66D),
    ("DataService::dataInitialize", 0x003E15A9),
    ("initializeModelConfig", 0x0038E609),
    ("initializeModelTree", 0x0039CC99),
)

PROFILES_VU2: tuple[str, ...] = (
    # Baselines (indices 0..2 — strictly excluded from nontrivial_r)
    "args-zero",
    "this-obj-zero",
    "obj-zero",
    # Zero-member real vtable profiles (terminates RB-trees / linked lists in 0 iters)
    "vt-zero-cls",
    "vt-zero-cls-ptrs",
    "vt-zero-vbp-n1",
    # 1-level acyclic split-vtable profiles (populates member pointers & empty C-strings)
    "1lvl-cls-ptrs",
    "1lvl-cls-n0",
    "1lvl-vbp-n1",
    # 2-level acyclic split-vtable profile (obj0 -> obj1 -> obj2 zeroed leaf)
    "2lvl-cls-ptrs",
)

STATE_RANK = {"UNMAPPED": 0, "LOCATED": 1, "DECOMPILED": 2, "SPEC_READY": 3}


def _align_up(val: int, align: int = 0x1000) -> int:
    return (val + align - 1) & ~(align - 1)


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def resolve_fw_dev_dir(explicit: Path | None = None) -> Path:
    """Locate firmware/extracted_Update_ILCE6400V200/.../0700_part_image/dev without hardcoded user paths."""
    if explicit is not None and explicit.is_dir():
        return explicit
    rel = (
        Path("firmware")
        / "extracted_Update_ILCE6400V200"
        / "firmware.tar_unpacked"
        / "0700_part_image"
        / "dev"
    )
    candidates: list[Path] = []
    env_p = os.environ.get("A6400_FW_DEV_DIR")
    if env_p:
        candidates.append(Path(env_p))
    candidates.append(ROOT / rel)
    try:
        common = subprocess.check_output(
            ["git", "-C", str(ROOT), "rev-parse", "--git-common-dir"],
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
        if common:
            cp = Path(common)
            if not cp.is_absolute():
                cp = (ROOT / cp).resolve()
            candidates.append(cp.parent / rel)
    except Exception:
        pass
    for cand in candidates:
        if (cand / "nflasha15_unpacked" / "lib" / "viewUnified2.so").is_file():
            return cand
    raise FileNotFoundError(f"viewUnified2.so firmware dev dir not found; checked {[str(c) for c in candidates]}")


def scan_vu2_vtables(
    vu_path: Path,
    raw: bytes,
    text_s: int,
    text_e: int,
    exp_by_va: dict[int, str],
) -> tuple[dict[int, int], dict[str, int], int]:
    """Scan all real .rel.dyn C++ vtables in viewUnified2.so (excluding .init_array/.fini_array)."""
    with vu_path.open("rb") as f:
        elf = ELFFile(f)
        segs = [
            (s["p_vaddr"], s["p_vaddr"] + s["p_filesz"], s["p_offset"])
            for s in elf.iter_segments()
            if s["p_type"] == "PT_LOAD"
        ]

        def rd32(va: int) -> int:
            for lo, hi, off in segs:
                if lo <= va < hi:
                    return struct.unpack_from("<I", raw, off + (va - lo))[0]
            return 0

        rd = elf.get_section_by_name(".rel.dyn")
        ds = elf.get_section_by_name(".dynsym")
        init_sec = elf.get_section_by_name(".init_array")
        fini_sec = elf.get_section_by_name(".fini_array")
        skip_ranges: list[tuple[int, int]] = []
        for s in (init_sec, fini_sec):
            if s is not None:
                skip_ranges.append((s["sh_addr"], s["sh_addr"] + s["sh_size"]))

        slots: dict[int, int] = {}
        if rd and ds:
            for rel in rd.iter_relocations():
                rt = rel["r_info"] & 0xFF
                off = rel["r_offset"]
                if any(lo <= off < hi for lo, hi in skip_ranges):
                    continue
                if rt == 23:
                    v = rd32(off)
                    if text_s <= (v & ~1) < text_e:
                        slots[off] = v & ~1
                elif rt == 2:
                    sym = ds.get_symbol(rel["r_info_sym"])
                    if sym["st_info"]["type"] == "STT_FUNC":
                        slots[off] = (sym["st_value"] & ~1) if sym["st_shndx"] != "SHN_UNDEF" else -1

    soffs = sorted(slots)
    method_to_vt: dict[int, tuple[int, int]] = {}
    class_to_vt: dict[str, tuple[int, int]] = {}
    total_vts = 0
    i = 0
    while i < len(soffs):
        j = i
        while j + 1 < len(soffs) and soffs[j + 1] == soffs[j] + 4:
            j += 1
        cnt = j - i + 1
        if cnt >= 2:
            total_vts += 1
            vt_va = soffs[i]
            for k in range(i, j + 1):
                fva = slots[soffs[k]]
                if fva > 0:
                    prev = method_to_vt.get(fva)
                    if prev is None or cnt > prev[1]:
                        method_to_vt[fva] = (vt_va, cnt)
                    sym = exp_by_va.get(fva)
                    if sym:
                        cls = dag.parse_cpp_class_name(sym)
                        if cls:
                            p2 = class_to_vt.get(cls)
                            if p2 is None or cnt > p2[1]:
                                class_to_vt[cls] = (vt_va, cnt)
        i = j + 1
    return {k: v[0] for k, v in method_to_vt.items()}, {k: v[0] for k, v in class_to_vt.items()}, total_vts


def build_vu2_plt_map(
    vu_path: Path,
    raw: bytes,
    resolved_symbols: set[str],
) -> dict[int, tuple[str, bool]]:
    """Decode every ARM PLT stub in viewUnified2.so -> (symbol_name, is_unbound)."""
    with vu_path.open("rb") as f:
        elf = ELFFile(f)
        plt_sec = elf.get_section_by_name(".plt")
        relplt = elf.get_section_by_name(".rel.plt")
        ds = elf.get_section_by_name(".dynsym")
        if not plt_sec or not relplt or not ds:
            return {}
        plt_base = plt_sec["sh_addr"]
        plt_off = plt_sec["sh_offset"]
        plt_size = plt_sec["sh_size"]
        got_to_sym: dict[int, str] = {}
        for rel in relplt.iter_relocations():
            sym = ds.get_symbol(rel["r_info_sym"])
            if sym.name:
                got_to_sym[rel["r_offset"]] = sym.name

    # Standard ARM EABI PLT entry (12 bytes after 20-byte header):
    #   add ip, pc, #imm1
    #   add ip, ip, #imm2
    #   ldr pc, [ip, #imm3]!
    plt_map: dict[int, tuple[str, bool]] = {}
    pos = 20
    while pos + 12 <= plt_size:
        va = plt_base + pos
        w0, w1, w2 = struct.unpack_from("<III", raw, plt_off + pos)
        if (w0 & 0xFFFFF000) == 0xE28FC000 and (w1 & 0xFFFFF000) == 0xE28CC000 and (w2 & 0xFFFFF000) == 0xE5BCF000:
            rot0 = ((w0 >> 8) & 0xF) * 2
            imm0 = w0 & 0xFF
            imm0 = ((imm0 >> rot0) | (imm0 << (32 - rot0))) & 0xFFFFFFFF if rot0 else imm0
            rot1 = ((w1 >> 8) & 0xF) * 2
            imm1 = w1 & 0xFF
            imm1 = ((imm1 >> rot1) | (imm1 << (32 - rot1))) & 0xFFFFFFFF if rot1 else imm1
            imm2 = w2 & 0xFFF
            got_va = (va + 8 + imm0 + imm1 + imm2) & 0xFFFFFFFF
            sym_name = got_to_sym.get(got_va)
            if sym_name:
                plt_map[va] = (sym_name, sym_name not in resolved_symbols)
        pos += 12
    return plt_map


def disassemble_vu2_functions_cfg(
    vu_path: Path,
    raw: bytes,
    all_vas: list[int],
    text_end: int,
    plt_map: dict[int, tuple[str, bool]],
) -> dict[int, dag.StaticFuncInfo]:
    """Recursive-descent ARM/Thumb-2 CFG disassembly across all 31,062 viewUnified2.so functions."""
    with vu_path.open("rb") as f:
        elf = ELFFile(f)
        segs = [
            (s["p_vaddr"], s["p_vaddr"] + s["p_filesz"], s["p_offset"])
            for s in elf.iter_segments()
            if s["p_type"] == "PT_LOAD"
        ]

    def read_va(va: int, sz: int) -> bytes:
        for lo, hi, off in segs:
            if lo <= va < hi:
                end = min(hi, va + sz)
                return raw[off + (va - lo) : off + (end - lo)]
        return b""

    thumb_md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
    thumb_md.detail = True
    arm_md = Cs(CS_ARCH_ARM, CS_MODE_ARM)
    arm_md.detail = True

    all_vas_set = set(all_vas)
    out: dict[int, dag.StaticFuncInfo] = {}

    for idx, va in enumerate(all_vas):
        next_va = all_vas[idx + 1] if idx + 1 < len(all_vas) else text_end
        size = max(2, min(next_va - va, 0x20000))
        body = read_va(va, size)
        body_sha16 = hashlib.sha256(body).hexdigest()[:16]

        # ARM vs Thumb detection: check PLT/ARM stubs or Thumb-2 first
        mode = "T"
        if va < 0x00156588:
            mode = "A"
        else:
            first_t = list(thumb_md.disasm(body[:16], va, count=2))
            if not first_t and size >= 4:
                first_a = list(arm_md.disasm(body[:16], va, count=2))
                if first_a:
                    mode = "A"
        md = thumb_md if mode == "T" else arm_md

        visited: dict[int, int] = {}
        work = [va]
        internal_callees: set[int] = set()
        plt_callees: set[str] = set()
        unbound_calls: set[str] = set()
        has_svc = False
        has_indirect_call = False
        has_indirect_branch = False
        lit_targets: set[int] = set()

        while work:
            pc = work.pop()
            if pc in visited or not (va <= pc < next_va):
                continue
            off = pc - va
            in_it = 0
            for ins in md.disasm(body[off:], pc):
                if ins.address in visited:
                    break
                visited[ins.address] = ins.size
                mnem = ins.mnemonic.lower()
                base_mnem = ins.insn_name().lower()
                ops = ins.op_str.lower()

                was_in_it = in_it > 0
                if base_mnem == "it":
                    in_it = len(mnem) - 1
                    continue
                if in_it > 0:
                    in_it -= 1
                uncond = (not was_in_it) and vprom._is_uncond(ins)

                if base_mnem in ("ldr", "ldrb", "ldrh", "ldrd", "vldr") and "[pc" in ops:
                    for op in ins.operands:
                        if op.type == cs_arm.ARM_OP_MEM and op.mem.base == cs_arm.ARM_REG_PC:
                            base_pc = (ins.address + 4) & ~3 if mode == "T" else (ins.address + 8)
                            lit_addr = base_pc + op.mem.disp
                            if va <= lit_addr < next_va:
                                lit_targets.add(lit_addr)

                if base_mnem == "svc":
                    has_svc = True
                    continue

                if base_mnem in ("tbb", "tbh"):
                    if "[pc," in ops:
                        tbl_start = ins.address + ins.size
                        step = 1 if base_mnem == "tbb" else 2
                        pos = tbl_start
                        min_target = next_va
                        after_tbl = [t for t in lit_targets if t > tbl_start]
                        if after_tbl:
                            min_target = min(min_target, min(after_tbl))
                        while pos + step <= min_target and (pos - va + step) <= len(body):
                            val = body[pos - va] if step == 1 else struct.unpack_from("<H", body, pos - va)[0]
                            tgt = tbl_start + val * 2
                            if not (tbl_start < tgt < next_va):
                                break
                            if tgt < min_target:
                                min_target = tgt
                            work.append(tgt)
                            pos += step
                    else:
                        has_indirect_branch = True
                    break

                if base_mnem in ("blx", "bx") and ins.operands and ins.operands[0].type == cs_arm.ARM_OP_REG:
                    reg = ins.operands[0].reg
                    if base_mnem == "blx":
                        has_indirect_call = True
                    elif reg == cs_arm.ARM_REG_LR:
                        if uncond:
                            break
                    else:
                        has_indirect_branch = True
                        if uncond:
                            break
                    continue

                if base_mnem in ("bl", "blx") and ins.operands and ins.operands[0].type == cs_arm.ARM_OP_IMM:
                    target = ins.operands[0].imm & ~1
                    if target in plt_map:
                        sym, is_unb = plt_map[target]
                        if is_unb:
                            unbound_calls.add(sym)
                        else:
                            plt_callees.add(sym)
                    elif target in all_vas_set:
                        if target != va:
                            internal_callees.add(target)
                    elif va <= target < next_va:
                        work.append(target)
                    continue

                if base_mnem in ("cbz", "cbnz") and ins.operands:
                    for op in ins.operands:
                        if op.type == cs_arm.ARM_OP_IMM:
                            tgt = op.imm & ~1
                            if va <= tgt < next_va:
                                work.append(tgt)
                    continue

                if base_mnem == "b" and ins.operands and ins.operands[0].type == cs_arm.ARM_OP_IMM:
                    target = ins.operands[0].imm & ~1
                    if va <= target < next_va:
                        work.append(target)
                    elif target in plt_map:
                        sym, is_unb = plt_map[target]
                        if is_unb:
                            unbound_calls.add(sym)
                        else:
                            plt_callees.add(sym)
                    elif target in all_vas_set:
                        internal_callees.add(target)
                    if uncond:
                        break
                    continue

                if vprom._is_return(base_mnem, ops):
                    if uncond:
                        break
                    continue

                if base_mnem not in ("cmp", "tst", "str", "strb", "strh", "strd") and ops.startswith("pc,"):
                    has_indirect_branch = True
                    if uncond:
                        break

        out[va] = dag.StaticFuncInfo(
            va=va,
            size=size,
            insns=len(visited),
            mode=mode,
            body_sha256=body_sha16,
            callees_internal=tuple(sorted(internal_callees)),
            callees_plt=tuple(sorted(plt_callees)),
            unbound_calls=tuple(sorted(unbound_calls)),
            has_svc=has_svc,
            has_indirect_call=has_indirect_call,
            has_indirect_branch=has_indirect_branch,
        )
    return out


class ViewUnified2LiveMachine:
    """Fail-closed Unicorn 2.1.4 ARM/Thumb engine for viewUnified2.so inside im.elf snapshot."""

    def __init__(
        self,
        fw_dev_dir: Path,
        snapshot_dir: Path,
        libobj_init_ctors: list[int],
        vu_init_ctors: list[int],
    ) -> None:
        self.fw_dev_dir = fw_dev_dir
        self.snapshot_dir = snapshot_dir
        self.nflasha15 = fw_dev_dir / "nflasha15_unpacked"
        self.lib_dir = self.nflasha15 / "lib"
        self.usr_lib_dir = self.nflasha15 / "usr" / "lib"
        self.vu_path = self.lib_dir / "viewUnified2.so"
        self.cc_path = self.lib_dir / "CautionConfig.so"
        self.avcam_path = fw_dev_dir / "nflasha3_unpacked" / "av-cam.bin"

        self.so_bases, self.heap_range, self.map_entries = qprom.parse_proc_maps(snapshot_dir / "im_maps.txt")
        self.mpr_base = self.so_bases["libmpr.so"]
        self.mpr_rw_base, self.mpr_bss_base = vprom.parse_libmpr_rw_and_bss(self.map_entries)
        self.obj_base = self.so_bases["libObj.so"]
        self.vu_base = VU_BASE
        self.cc_base = CC_BASE

        self.uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        self.cpsr0 = self.uc.reg_read(UC_ARM_REG_CPSR) | 0x20
        self._mapped_ranges: list[tuple[int, int]] = []
        self._global_exports: dict[str, int] = {}
        self._baseline_pages: dict[int, bytes] = {}
        self.dirty: set[int] = set()
        self.svc_used: list[int] = []
        self.unbound_hit = False
        self.stop_reason: str | None = None

        self.brk_ptr = vprom.BUMP_HEAP_BASE
        self.mmap_ptr = vprom.MMAP_BASE
        self._alloc_ptr = vprom.BUMP_HEAP_BASE + 0x00800000
        self._warmup_alloc_ptr = self._alloc_ptr
        self._dyn_id_counter = 0x00900001
        self._errno_addr = vprom.SCRATCH_BASE + 0x100
        self._plt_handlers: dict[int, tuple[str, Any]] = {}
        self._avcam_handlers: dict[int, str] = {}
        self._unbound_stubs: set[int] = set()
        self._vtable_blob_cache: dict[tuple[Any, ...], bytes] = {}
        self._plt_slot_patches: list[tuple[int, int]] = []

        self._load_all_sos()
        self._map_runtime_arenas()
        self.reloc_stats = self._patch_all_relocs()
        self._overlay_snapshot()
        self._repatch_plt_slots()
        self._load_avcam()
        self._setup_hooks()
        self._capture_baseline_pages()
        self._prepare_blobs()

        obj_ok, obj_fail = self._warmup_at_base(self.obj_base, libobj_init_ctors, budget=60_000)
        sub_ok, sub_fail = self._warmup_at_base(
            self.obj_base, [va for _, va in LIBOBJ_SUBSYSTEM_INITS], budget=250_000
        )
        vu_ok, vu_fail = self._warmup_at_base(self.vu_base, vu_init_ctors, budget=60_000)
        self.warmup_status = {
            "libobj_init_array_ok": obj_ok,
            "libobj_init_array_fail": obj_fail,
            "libobj_subsystem_inits_ok": sub_ok,
            "libobj_subsystem_inits_fail": sub_fail,
            "vu2_init_array_ok": vu_ok,
            "vu2_init_array_fail": vu_fail,
        }

    def _safe_map(self, addr: int, size: int, perms: int = UC_PROT_ALL) -> None:
        aligned = addr & ~0xFFF
        end = _align_up(addr + size, 0x1000)
        span = end - aligned
        if span <= 0:
            return
        for s, e in self._mapped_ranges:
            if not (end <= s or aligned >= e):
                for p in range(aligned, end, 0x1000):
                    if not any(ms <= p < me for ms, me in self._mapped_ranges):
                        try:
                            self.uc.mem_map(p, 0x1000, perms)
                            self._mapped_ranges.append((p, p + 0x1000))
                        except UcError:
                            pass
                return
        self.uc.mem_map(aligned, span, perms)
        self._mapped_ranges.append((aligned, end))

    def _find_so_file(self, name: str) -> Path | None:
        nflasha7 = self.fw_dev_dir / "nflasha7_unpacked"
        for d in (self.lib_dir, self.usr_lib_dir, nflasha7 / "lib", nflasha7 / "usr" / "lib"):
            cand = d / name
            if cand.is_file():
                return cand
        return None

    def _load_one_elf(self, so_name: str, so_path: Path, base: int) -> None:
        raw = so_path.read_bytes()
        with so_path.open("rb") as f:
            elf = ELFFile(f)
            max_end = max(
                (seg["p_vaddr"] + seg["p_memsz"]) for seg in elf.iter_segments() if seg["p_type"] == "PT_LOAD"
            )
            self._safe_map(base, _align_up(max_end, 0x1000), UC_PROT_ALL)
            for seg in elf.iter_segments():
                if seg["p_type"] == "PT_LOAD" and seg["p_filesz"]:
                    self.uc.mem_write(
                        base + seg["p_vaddr"],
                        raw[seg["p_offset"] : seg["p_offset"] + seg["p_filesz"]],
                    )
            reldyn = elf.get_section_by_name(".rel.dyn")
            if reldyn:
                for rel in reldyn.iter_relocations():
                    if (rel["r_info"] & 0xFF) == 23:
                        off = rel["r_offset"]
                        val = struct.unpack("<I", self.uc.mem_read(base + off, 4))[0]
                        self.uc.mem_write(base + off, struct.pack("<I", (base + val) & 0xFFFFFFFF))
            if not so_name.startswith("ld-"):
                ds = elf.get_section_by_name(".dynsym")
                if ds:
                    for sym in ds.iter_symbols():
                        if sym["st_shndx"] != "SHN_UNDEF" and sym["st_value"] != 0 and sym.name:
                            self._global_exports.setdefault(sym.name, base + sym["st_value"])
        self._loaded_sos.append((so_name, so_path, base))

    def _load_all_sos(self) -> None:
        self._loaded_sos: list[tuple[str, Path, int]] = []
        bases = dict(self.so_bases)
        if "libosal_uipc.so" not in bases:
            bases["libosal_uipc.so"] = ipc_mod.LIBOSAL_UIPC_BASE
        if "libosal_utm.so" not in bases:
            bases["libosal_utm.so"] = ipc_mod.LIBOSAL_UTM_BASE
        for so_name, base in sorted(bases.items(), key=lambda kv: kv[1]):
            so_path = self._find_so_file(so_name)
            if so_path is not None:
                self._load_one_elf(so_name, so_path, base)
        self._load_one_elf("CautionConfig.so", self.cc_path, self.cc_base)
        self._load_one_elf("viewUnified2.so", self.vu_path, self.vu_base)

    def _map_runtime_arenas(self) -> None:
        rw_only = UC_PROT_READ | UC_PROT_WRITE
        for base, sz, perms in (
            (vprom.STACK_BASE, vprom.STACK_SIZE, rw_only),
            (vprom.SCRATCH_BASE, vprom.SCRATCH_SIZE, rw_only),
            (vprom.TLS_BASE, vprom.TLS_SIZE, rw_only),
            (vprom.ARENA_BASE, vprom.ARENA_SIZE, rw_only),
            (vprom.BUMP_HEAP_BASE, vprom.BUMP_HEAP_SIZE, rw_only),
            (vprom.MMAP_BASE, vprom.MMAP_SIZE, rw_only),
            (vprom.DMM_POOL_BASE, vprom.DMM_POOL_SIZE, rw_only),
            (vprom.PLT_STUB_BASE, vprom.PLT_STUB_SIZE, UC_PROT_ALL),
            (vprom.KUSER_PAGE, 0x1000, UC_PROT_ALL),
            (vprom.SENTINEL, 0x1000, UC_PROT_ALL),
        ):
            self._safe_map(base, sz, perms)
        self.uc.mem_write(vprom.KUSER_PAGE + 0xFA0, ipc_mod._KUSER_MB)
        self.uc.mem_write(vprom.KUSER_PAGE + 0xFC0, ipc_mod._KUSER_CMPXCHG)
        self.uc.mem_write(vprom.KUSER_PAGE + 0xFE0, ipc_mod._KUSER_GET_TLS)

    def _patch_all_relocs(self) -> dict[str, int]:
        hooked_libc = {
            "ioctl", "__errno_location",
            "malloc", "calloc", "realloc", "free",
            "_Znwj", "_Znaj", "_ZdlPv", "_ZdaPv",
            "pthread_mutex_lock", "pthread_mutex_unlock", "pthread_mutex_trylock",
            "pthread_mutex_init", "pthread_mutex_destroy",
            "__cxa_atexit",
        }
        stub_idx = 0
        unbound_idx = 0
        stats: Counter[str] = Counter()

        def get_stub(name: str) -> int:
            nonlocal stub_idx
            for addr, (nm, _) in self._plt_handlers.items():
                if nm == name:
                    return addr
            addr = vprom.PLT_STUB_BASE + stub_idx * 4
            stub_idx += 1
            self.uc.mem_write(addr, struct.pack("<I", 0xE12FFF1E))
            self._plt_handlers[addr] = (name, self._handle_libc_stub)
            return addr

        def get_unbound() -> int:
            nonlocal unbound_idx
            addr = vprom.UNBOUND_BASE + unbound_idx * 4
            unbound_idx += 1
            self._unbound_stubs.add(addr)
            return addr

        for so_name, so_path, base in self._loaded_sos:
            if so_name.startswith("ld-"):
                continue
            with so_path.open("rb") as f:
                elf = ELFFile(f)
                ds = elf.get_section_by_name(".dynsym")
                if not ds:
                    continue
                for sec_name in (".rel.plt", ".rel.dyn"):
                    rel_sec = elf.get_section_by_name(sec_name)
                    if not rel_sec:
                        continue
                    for rel in rel_sec.iter_relocations():
                        rtype = rel["r_info"] & 0xFF
                        if rtype not in (2, 21, 22):
                            continue
                        sym = ds.get_symbol(rel["r_info_sym"])
                        name = sym.name
                        if not name:
                            continue
                        slot_va = base + rel["r_offset"]
                        if name in hooked_libc and rtype in (21, 22):
                            st_addr = get_stub(name)
                            self.uc.mem_write(slot_va, struct.pack("<I", st_addr))
                            self._plt_slot_patches.append((slot_va, st_addr))
                            stats["hooked"] += 1
                        elif name in self._global_exports:
                            target = self._global_exports[name]
                            if rtype == 2:
                                addend = struct.unpack("<I", self.uc.mem_read(slot_va, 4))[0]
                                self.uc.mem_write(slot_va, struct.pack("<I", (target + addend) & 0xFFFFFFFF))
                                stats["abs32_ok"] += 1
                            else:
                                self.uc.mem_write(slot_va, struct.pack("<I", target & 0xFFFFFFFF))
                                if rtype == 22:
                                    self._plt_slot_patches.append((slot_va, target & 0xFFFFFFFF))
                                stats["plt_glob_ok"] += 1
                        elif sym["st_shndx"] == "SHN_UNDEF" and so_name in ("viewUnified2.so", "CautionConfig.so", "libObj.so"):
                            if rtype == 22:
                                uaddr = get_unbound()
                                self.uc.mem_write(slot_va, struct.pack("<I", uaddr))
                                self._plt_slot_patches.append((slot_va, uaddr))
                            stats["unbound"] += 1
        return dict(stats)

    def _overlay_snapshot(self) -> None:
        for path, va in (
            (self.snapshot_dir / "libmpr_rw_live.bin", self.mpr_rw_base),
            (self.snapshot_dir / "libmpr_bss_live.bin", self.mpr_bss_base),
            (self.snapshot_dir / "im_heap_live.bin", self.heap_range[0] if self.heap_range else None),
        ):
            if path.is_file() and va is not None:
                b = path.read_bytes()
                self._safe_map(va, _align_up(len(b), 0x1000), UC_PROT_READ | UC_PROT_WRITE)
                self.uc.mem_write(va, b)
        ej = self.snapshot_dir / "im_extra_pages.json"
        eb = self.snapshot_dir / "im_extra_pages.bin"
        if ej.is_file() and eb.is_file():
            meta = json.loads(ej.read_text(encoding="utf-8"))
            blob = eb.read_bytes()
            for run in meta.get("runs", []):
                va = int(run["va"], 16)
                off = int(run["offset"])
                sz = int(run["size"])
                self._safe_map(va, _align_up(sz, 0x1000), UC_PROT_READ | UC_PROT_WRITE)
                self.uc.mem_write(va, blob[off : off + sz])

    def _repatch_plt_slots(self) -> None:
        for slot_va, target in self._plt_slot_patches:
            self.uc.mem_write(slot_va, struct.pack("<I", target))

    def _load_avcam(self) -> None:
        if not self.avcam_path.is_file():
            return
        av_bytes = self.avcam_path.read_bytes()
        self._safe_map(qprom.AVCAM_VA_BASE, _align_up(len(av_bytes), 0x1000), UC_PROT_ALL)
        self.uc.mem_write(qprom.AVCAM_VA_BASE, av_bytes)
        for addr, name in (
            (0x635DD420, "avcam_osal_snd_sync_direct"),
            (0x635DD4C8, "avcam_osal_snd_msg"),
            (0x635DD458, "avcam_osal_valloc_msg_wait"),
            (0x635DD490, "avcam_osal_free_msg"),
            (0x635DD4AC, "avcam_osal_rcv_msg_tmo"),
        ):
            self._avcam_handlers[addr] = name

    def _setup_hooks(self) -> None:
        self.uc.hook_add(UC_HOOK_MEM_WRITE, self._on_mem_write)
        self.uc.hook_add(UC_HOOK_MEM_INVALID, self._on_mem_invalid)
        self.uc.hook_add(UC_HOOK_INTR, self._on_intr)
        self.uc.hook_add(UC_HOOK_CODE, self._on_code)

    def _capture_baseline_pages(self) -> None:
        for s, e in self._mapped_ranges:
            for p in range(s, e, 0x1000):
                self._baseline_pages[p >> 12] = bytes(self.uc.mem_read(p, 0x1000))

    def _prepare_blobs(self) -> None:
        self._zero_arena = bytes(vprom.ARENA_SIZE)
        self._zero_scratch = bytes(vprom.SCRATCH_SIZE)
        self._zero_stack = bytes(vprom.STACK_SIZE)
        self._zero_tls = bytes(vprom.TLS_SIZE)
        self._stack_zero_args = b"\x00" * 64
        self._stack_ptr_args = struct.pack("<16I", *([vprom.ARENA_BASE + 4 * vprom.OBJ_SIZE_V2] * 16))

    def _build_zero_vt_blob(self, vt0_rel: int) -> bytes:
        key = ("zero", vt0_rel)
        cached = self._vtable_blob_cache.get(key)
        if cached is not None:
            return cached
        buf = bytearray(vprom.ARENA_SIZE)
        vt0 = (self.vu_base + vt0_rel) & 0xFFFFFFFF
        for i in range(vprom.NUM_OBJS_V2):
            struct.pack_into("<I", buf, i * vprom.OBJ_SIZE_V2, vt0)
        blob = bytes(buf)
        if len(self._vtable_blob_cache) < 96:
            self._vtable_blob_cache[key] = blob
        return blob

    def _build_1lvl_blob(self, vt0_rel: int, vt1_rel: int) -> bytes:
        key = ("1lvl", vt0_rel, vt1_rel)
        cached = self._vtable_blob_cache.get(key)
        if cached is not None:
            return cached
        buf = bytearray(vprom.ARENA_SIZE)
        vt0 = (self.vu_base + vt0_rel) & 0xFFFFFFFF
        vt1 = (self.vu_base + vt1_rel) & 0xFFFFFFFF
        a1 = vprom.ARENA_BASE + vprom.OBJ_SIZE_V2
        struct.pack_into("<I", buf, 0, vt0)
        buf[4 : vprom.OBJ_SIZE_V2] = struct.pack("<I", a1) * ((vprom.OBJ_SIZE_V2 - 4) // 4)
        for i in range(1, vprom.NUM_OBJS_V2):
            struct.pack_into("<I", buf, i * vprom.OBJ_SIZE_V2, vt1)
        blob = bytes(buf)
        if len(self._vtable_blob_cache) < 96:
            self._vtable_blob_cache[key] = blob
        return blob

    def _build_2lvl_blob(self, vt0_rel: int, vt1_rel: int, vt2_rel: int) -> bytes:
        key = ("2lvl", vt0_rel, vt1_rel, vt2_rel)
        cached = self._vtable_blob_cache.get(key)
        if cached is not None:
            return cached
        buf = bytearray(vprom.ARENA_SIZE)
        vt0 = (self.vu_base + vt0_rel) & 0xFFFFFFFF
        vt1 = (self.vu_base + vt1_rel) & 0xFFFFFFFF
        vt2 = (self.vu_base + vt2_rel) & 0xFFFFFFFF
        a1 = vprom.ARENA_BASE + vprom.OBJ_SIZE_V2
        a2 = vprom.ARENA_BASE + 2 * vprom.OBJ_SIZE_V2
        struct.pack_into("<I", buf, 0, vt0)
        buf[4 : vprom.OBJ_SIZE_V2] = struct.pack("<I", a1) * ((vprom.OBJ_SIZE_V2 - 4) // 4)
        struct.pack_into("<I", buf, vprom.OBJ_SIZE_V2, vt1)
        buf[vprom.OBJ_SIZE_V2 + 4 : 2 * vprom.OBJ_SIZE_V2] = struct.pack("<I", a2) * ((vprom.OBJ_SIZE_V2 - 4) // 4)
        for i in range(2, vprom.NUM_OBJS_V2):
            struct.pack_into("<I", buf, i * vprom.OBJ_SIZE_V2, vt2)
        blob = bytes(buf)
        if len(self._vtable_blob_cache) < 96:
            self._vtable_blob_cache[key] = blob
        return blob

    def _on_mem_write(self, uc: Uc, access: int, address: int, size: int, value: int, user: Any) -> None:
        p0 = address >> 12
        p1 = (address + max(1, size) - 1) >> 12
        for p in range(p0, p1 + 1):
            self.dirty.add(p)

    def _on_mem_invalid(self, uc: Uc, access: int, address: int, size: int, value: int, user: Any) -> bool:
        if vprom.UNBOUND_BASE <= address < vprom.UNBOUND_BASE + vprom.UNBOUND_SIZE:
            self.unbound_hit = True
            self.stop_reason = "U"
        else:
            self.stop_reason = "F"
        return False

    def _on_intr(self, uc: Uc, intno: int, user: Any) -> None:
        if intno == 2:
            r7 = uc.reg_read(UC_ARM_REG_R7)
            r0 = uc.reg_read(UC_ARM_REG_R0)
            r1 = uc.reg_read(UC_ARM_REG_R1)
            r3 = uc.reg_read(UC_ARM_REG_R3)
            if r7 in dag.ALLOWLISTED_SVCS:
                self.svc_used.append(r7)
                if r7 == 45:
                    if r0 == 0 or r0 < vprom.BUMP_HEAP_BASE:
                        uc.reg_write(UC_ARM_REG_R0, self.brk_ptr)
                    elif r0 <= vprom.BUMP_HEAP_BASE + 0x00800000:
                        self.brk_ptr = r0
                        uc.reg_write(UC_ARM_REG_R0, r0)
                    else:
                        uc.reg_write(UC_ARM_REG_R0, 0xFFFFFFF4)
                    return
                if r7 == 192:
                    sz = (r1 + 0xFFF) & ~0xFFF
                    if (r3 & 0x20) and sz > 0 and self.mmap_ptr + sz <= vprom.MMAP_BASE + vprom.MMAP_SIZE:
                        ptr = self.mmap_ptr
                        self.mmap_ptr += sz
                        uc.mem_write(ptr, bytes(sz))
                        uc.reg_write(UC_ARM_REG_R0, ptr)
                        return
                    self.stop_reason = "S"
                    uc.emu_stop()
                    return
                if r7 in (91, 125, 162, 199, 200, 201, 202, 240):
                    uc.reg_write(UC_ARM_REG_R0, 0)
                    return
                if r7 in (20, 224):
                    uc.reg_write(UC_ARM_REG_R0, 1)
                    return
                if r7 in (78, 263):
                    p = r0 if r7 == 78 else r1
                    if p:
                        uc.mem_write(p, struct.pack("<II", 1700000000, 0))
                    uc.reg_write(UC_ARM_REG_R0, 0)
                    return
                if r7 == 0x0F0005:
                    uc.reg_write(UC_ARM_REG_C13_C0_3, r0)
                    uc.reg_write(UC_ARM_REG_R0, 0)
                    return
        self.stop_reason = "S"
        uc.emu_stop()

    def _alloc(self, size: int) -> int:
        addr = _align_up(self._alloc_ptr, 8)
        sz = _align_up(max(size, 16), 8)
        if addr + sz > vprom.BUMP_HEAP_BASE + vprom.BUMP_HEAP_SIZE:
            self.stop_reason = "F"
            self.uc.emu_stop()
            return 0
        self._alloc_ptr = addr + sz
        self.uc.mem_write(addr, b"\x00" * sz)
        return addr

    def _handle_libc_stub(self, name: str) -> None:
        r0 = self.uc.reg_read(UC_ARM_REG_R0)
        r1 = self.uc.reg_read(UC_ARM_REG_R1)
        r2 = self.uc.reg_read(UC_ARM_REG_R2)
        if name == "ioctl":
            if 0x80000000 <= r1 <= 0x8000000F:
                if r1 == 0x8000000A and r2:
                    try:
                        _qid, sub_ptr = struct.unpack("<II", self.uc.mem_read(r2, 8))
                        pp_msg, sz, _tmo = struct.unpack("<III", self.uc.mem_read(sub_ptr, 12))
                        buf = self._alloc(max(64, min(sz, 0x4000)) if sz else 256)
                        if pp_msg and buf:
                            self.uc.mem_write(pp_msg, struct.pack("<I", buf))
                    except UcError:
                        self.stop_reason = "F"
                        self.uc.emu_stop()
                        return
                elif r1 == 0x8000000C and r2:
                    try:
                        out_ptr = struct.unpack("<I", self.uc.mem_read(r2 + 4, 4))[0]
                        if out_ptr:
                            self.uc.mem_write(out_ptr, struct.pack("<I", self._dyn_id_counter))
                            self._dyn_id_counter += 1
                    except UcError:
                        pass
                self.uc.reg_write(UC_ARM_REG_R0, 0)
            else:
                self.stop_reason = "S"
                self.uc.emu_stop()
        elif name == "__errno_location":
            self.uc.reg_write(UC_ARM_REG_R0, self._errno_addr)
        elif name in ("malloc", "calloc", "_Znwj", "_Znaj"):
            sz = (r0 * r1) if name == "calloc" else r0
            self.uc.reg_write(UC_ARM_REG_R0, self._alloc(sz))
        elif name == "realloc":
            new_ptr = self._alloc(r1)
            if r0 and new_ptr and r1:
                try:
                    self.uc.mem_write(new_ptr, bytes(self.uc.mem_read(r0, min(r1, 4096))))
                except UcError:
                    pass
            self.uc.reg_write(UC_ARM_REG_R0, new_ptr)
        else:
            self.uc.reg_write(UC_ARM_REG_R0, 0)

    def _on_code(self, uc: Uc, address: int, size: int, user: Any) -> None:
        if address in self._avcam_handlers:
            uc.reg_write(UC_ARM_REG_R0, 0)
            uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
            return
        if address in self._plt_handlers:
            name, fn = self._plt_handlers[address]
            fn(name)
            if self.stop_reason is None:
                uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))

    def _exec_one_at(
        self,
        base: int,
        va: int,
        regs: tuple[int, int, int, int],
        mode: str = "T",
        budget: int = RUN_BUDGET,
    ) -> str:
        uc = self.uc
        arm_mod = sys.modules["unicorn.arm_const"]
        uc.reg_write(UC_ARM_REG_R0, regs[0])
        uc.reg_write(UC_ARM_REG_R1, regs[1])
        uc.reg_write(UC_ARM_REG_R2, regs[2])
        uc.reg_write(UC_ARM_REG_R3, regs[3])
        for name, value in obj.MARKERS.items():
            uc.reg_write(getattr(arm_mod, f"UC_ARM_REG_{name.upper()}"), value)
        uc.reg_write(UC_ARM_REG_R12, 0)
        uc.reg_write(UC_ARM_REG_SP, vprom.STACK_INIT)
        uc.reg_write(UC_ARM_REG_LR, vprom.SENTINEL | 1)
        uc.reg_write(UC_ARM_REG_CPSR, self.cpsr0 if mode == "T" else (self.cpsr0 & ~0x20))
        uc.reg_write(UC_ARM_REG_C13_C0_3, vprom.TLS_ADDR)
        uc.reg_write(UC_ARM_REG_FPSCR, 0)
        self.stop_reason = None
        self.unbound_hit = False
        run_addr = base + va
        start_addr = (run_addr | 1) if mode == "T" else (run_addr & ~1)
        error = False
        try:
            uc.emu_start(start_addr, vprom.SENTINEL, count=budget)
        except UcError:
            error = True
        pc = uc.reg_read(UC_ARM_REG_PC)
        if pc == vprom.SENTINEL and self.stop_reason is None and not error:
            preserved = uc.reg_read(UC_ARM_REG_SP) == vprom.STACK_INIT and all(
                uc.reg_read(getattr(arm_mod, f"UC_ARM_REG_{name.upper()}")) == value
                for name, value in obj.MARKERS.items()
            )
            return "R" if preserved else "V"
        if self.unbound_hit:
            return "U"
        if self.stop_reason is not None:
            return self.stop_reason
        if error:
            return "F"
        return "B"

    def _warmup_at_base(self, base: int, raw_vas: list[int], budget: int = 60_000) -> tuple[int, int]:
        ok = fail = 0
        for raw_va in raw_vas:
            mode = "T" if (raw_va & 1) else "A"
            prev_alloc = self._alloc_ptr
            self.dirty.clear()
            self.uc.mem_write(vprom.STACK_BASE, self._zero_stack)
            self.uc.mem_write(vprom.TLS_BASE, self._zero_tls)
            self.uc.mem_write(vprom.TLS_TID_ADDR, struct.pack("<II", 1, 1))
            res = self._exec_one_at(base, raw_va & ~1, (0, 0, 0, 0), mode=mode, budget=budget)
            if res == "R":
                ok += 1
                for p in self.dirty:
                    self._baseline_pages[p] = bytes(self.uc.mem_read(p << 12, 0x1000))
            else:
                fail += 1
                for p in self.dirty:
                    bb = self._baseline_pages.get(p)
                    if bb is not None:
                        self.uc.mem_write(p << 12, bb)
                self._alloc_ptr = prev_alloc
            self.dirty.clear()
        self._warmup_alloc_ptr = _align_up(self._alloc_ptr + 0x1000, 0x1000)
        return ok, fail

    def run_profile(
        self,
        va: int,
        profile: str,
        mode: str = "T",
        vtable_va: int | None = None,
    ) -> tuple[str, bool, bool]:
        uc = self.uc
        self.brk_ptr = vprom.BUMP_HEAP_BASE
        self.mmap_ptr = vprom.MMAP_BASE
        self._alloc_ptr = self._warmup_alloc_ptr
        self.svc_used.clear()
        self.dirty.clear()

        v_cls = vtable_va if vtable_va is not None else VBP_VTABLE_VA
        v_sec = VBP_VTABLE_VA if v_cls != VBP_VTABLE_VA else PRIM_VTABLE_VA
        a0 = vprom.ARENA_BASE
        a1 = vprom.ARENA_BASE + vprom.OBJ_SIZE_V2
        a2 = vprom.ARENA_BASE + 2 * vprom.OBJ_SIZE_V2
        a3 = vprom.ARENA_BASE + 3 * vprom.OBJ_SIZE_V2

        if profile == "args-zero":
            uc.mem_write(a0, self._zero_arena)
            regs = (0, 0, 0, 0)
            s_args = self._stack_zero_args
        elif profile == "this-obj-zero":
            uc.mem_write(a0, self._zero_arena)
            regs = (a0, 0, 0, 0)
            s_args = self._stack_zero_args
        elif profile == "obj-zero":
            uc.mem_write(a0, self._zero_arena)
            regs = (a0, a1, a2, a3)
            s_args = self._stack_ptr_args
        elif profile == "vt-zero-cls":
            uc.mem_write(a0, self._build_zero_vt_blob(v_cls))
            regs = (a0, 0, 0, 0)
            s_args = self._stack_zero_args
        elif profile == "vt-zero-cls-ptrs":
            uc.mem_write(a0, self._build_zero_vt_blob(v_cls))
            regs = (a0, a1, a2, a3)
            s_args = self._stack_ptr_args
        elif profile == "vt-zero-vbp-n1":
            uc.mem_write(a0, self._build_zero_vt_blob(VBP_VTABLE_VA))
            regs = (a0, 1, 0, 0)
            s_args = self._stack_zero_args
        elif profile == "1lvl-cls-ptrs":
            uc.mem_write(a0, self._build_1lvl_blob(v_cls, v_sec))
            regs = (a0, a1, a2, a3)
            s_args = self._stack_ptr_args
        elif profile == "1lvl-cls-n0":
            uc.mem_write(a0, self._build_1lvl_blob(v_cls, v_sec))
            regs = (a0, 0, 0, 0)
            s_args = self._stack_zero_args
        elif profile == "1lvl-vbp-n1":
            uc.mem_write(a0, self._build_1lvl_blob(VBP_VTABLE_VA, PRIM_VTABLE_VA))
            regs = (a0, 1, 1, 0)
            s_args = self._stack_zero_args
        elif profile == "2lvl-cls-ptrs":
            uc.mem_write(a0, self._build_2lvl_blob(v_cls, v_sec, ALT_VTABLE_VA))
            regs = (a0, a1, a2, a3)
            s_args = self._stack_ptr_args
        else:
            raise ValueError(f"unknown profile {profile!r}")

        uc.mem_write(vprom.SCRATCH_BASE, self._zero_scratch)
        uc.mem_write(vprom.STACK_BASE, self._zero_stack)
        uc.mem_write(vprom.TLS_BASE, self._zero_tls)
        uc.mem_write(vprom.TLS_TID_ADDR, struct.pack("<II", 1, 1))
        uc.mem_write(vprom.STACK_INIT, s_args)

        code = self._exec_one_at(self.vu_base, va, regs, mode=mode, budget=RUN_BUDGET)
        used_svc = bool(self.svc_used)
        hit_unb = self.unbound_hit

        for p in self.dirty:
            bb = self._baseline_pages.get(p)
            if bb is not None:
                uc.mem_write(p << 12, bb)
        self.dirty.clear()
        return code, used_svc, hit_unb


_WORKER_STATE: dict[str, Any] = {}


def _init_worker(fw_str: str, snap_str: str, libobj_ctors: list[int], vu_ctors: list[int]) -> None:
    _WORKER_STATE["mach"] = ViewUnified2LiveMachine(Path(fw_str), Path(snap_str), libobj_ctors, vu_ctors)


def _run_batch(batch: list[tuple[int, str, int | None]]) -> list[tuple[int, str, bool, bool]]:
    mach: ViewUnified2LiveMachine = _WORKER_STATE["mach"]
    out: list[tuple[int, str, bool, bool]] = []
    for va, mode, vt_va in batch:
        codes: list[str] = []
        any_svc = False
        any_unb = False
        for prof in PROFILES_VU2:
            c, sv, unb = mach.run_profile(va, prof, mode=mode, vtable_va=vt_va)
            codes.append(c)
            any_svc = any_svc or sv
            any_unb = any_unb or unb
        out.append((va, "".join(codes), any_svc, any_unb))
    return out


def classify_vu2_target(
    va: int,
    outcomes: str,
    used_svc: bool,
    hit_unbound: bool,
    rec_dag_closed_vas: set[int],
    has_blocked_plt: bool = False,
) -> tuple[str, str]:
    """Fail-closed E0886/E3700001 classification: rejects U/V/S, NULL-guard-only, and POSIX_IO_BLOCKED_PLT."""
    if has_blocked_plt or hit_unbound or "U" in outcomes or "V" in outcomes or "S" in outcomes:
        return ("D", "NONE")
    clean = outcomes.count("R")
    nontrivial_r = outcomes[3:].count("R") if len(outcomes) > 3 else 0
    if clean >= 3 and nontrivial_r >= 2:
        return ("S", "LIVE_VTABLE_REPLAY")
    if va in rec_dag_closed_vas:
        return ("S", "REC_DAG_CLOSED")
    return ("D", "NONE")


def _write_chunked_ledger(
    map_dir: Path,
    rows: list[list[Any]],
    meta: dict[str, Any],
) -> dict[str, Any]:
    for old in map_dir.glob(f"{LEDGER_PART_PREFIX}*.jsonl"):
        old.unlink()
    parts_meta: list[dict[str, Any]] = []
    cur_lines: list[bytes] = []
    cur_bytes = 0
    part_num = 1

    def flush() -> None:
        nonlocal part_num, cur_lines, cur_bytes
        if not cur_lines:
            return
        fname = f"{LEDGER_PART_PREFIX}{part_num:02d}.jsonl"
        blob = b"".join(cur_lines)
        (map_dir / fname).write_bytes(blob)
        parts_meta.append({
            "file": fname,
            "rows": len(cur_lines),
            "bytes": len(blob),
            "sha256": _sha256_bytes(blob),
        })
        part_num += 1
        cur_lines = []
        cur_bytes = 0

    for row in rows:
        line = (json.dumps(row, separators=(",", ":")) + "\n").encode("utf-8")
        if cur_lines and cur_bytes + len(line) > MAX_PART_BYTES:
            flush()
        cur_lines.append(line)
        cur_bytes += len(line)
    flush()

    idx_doc = dict(meta)
    idx_doc["parts"] = parts_meta
    idx_doc["rows"] = len(rows)
    (map_dir / LEDGER_INDEX_NAME).write_text(
        json.dumps(idx_doc, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    return idx_doc


def read_e9902_ledger(map_dir: Path = MAP_DIR) -> tuple[dict[str, Any], list[list[Any]]]:
    idx = json.loads((map_dir / LEDGER_INDEX_NAME).read_text(encoding="utf-8"))
    rows: list[list[Any]] = []
    for part in idx["parts"]:
        p = map_dir / part["file"]
        blob = p.read_bytes()
        if b"\r\n" in blob:
            raise RuntimeError(f"CRLF in {part['file']}")
        if len(blob) > MAX_PART_BYTES:
            raise RuntimeError(f"part exceeds 1.4 MiB: {part['file']} ({len(blob)} B)")
        if len(blob) != int(part["bytes"]) or _sha256_bytes(blob) != part["sha256"]:
            raise RuntimeError(f"integrity mismatch on {part['file']}")
        part_rows = [json.loads(ln) for ln in blob.decode("utf-8").splitlines() if ln.strip()]
        if len(part_rows) != int(part["rows"]):
            raise RuntimeError(f"row count mismatch on {part['file']}")
        rows.extend(part_rows)
    return idx, rows


def check_e9902_artifacts(map_dir: Path = MAP_DIR) -> dict[str, Any]:
    """Fail-closed offline verification of E3700001 ledgers, shards, dashboard, and invariants."""
    idx, rows = read_e9902_ledger(map_dir)
    if idx.get("image_sha256") != VU_SHA256:
        raise RuntimeError("image_sha256 mismatch in E3700001 index")

    seen_vas: set[int] = set()
    spec_vas: set[int] = set()
    proof_counts: Counter[str] = Counter()
    for r in rows:
        va = int(r[0], 16)
        if va in seen_vas:
            raise RuntimeError(f"duplicate VA 0x{va:08x} in E3700001 ledger")
        seen_vas.add(va)
        st, pcls, outs = r[1], r[2], r[6]
        if st != "S":
            raise RuntimeError(f"non-S row in E3700001 ledger: {r[0]} {st}")
        if int(r[4]) <= 0:
            raise RuntimeError(f"zero-instruction row in E3700001 ledger: {r[0]}")
        if "U" in outs or "V" in outs or "S" in outs:
            raise RuntimeError(f"disallowed outcome U/V/S in {r[0]}: {outs}")
        if pcls == "LIVE_VTABLE_REPLAY":
            if outs.count("R") < 3 or outs[3:].count("R") < 2:
                raise RuntimeError(f"NULL-guard/insufficient replay in {r[0]}: {outs}")
        elif pcls != "REC_DAG_CLOSED":
            raise RuntimeError(f"unexpected proof class in {r[0]}: {pcls}")
        spec_vas.add(va)
        proof_counts[pcls] += 1

    # Verify shard parity
    summary = vu_dashboard.compute_summary(map_dir)
    shards = vu_dashboard.load_shards(map_dir)
    non_v9r_vas: set[int] = set()
    for s in shards:
        dom = s["domain"]
        if dom != "V9R":
            by_va: dict[str, str] = {}
            for ex in s["exports"]:
                v, st = ex["vaddr"], ex["state"]
                if v not in by_va or STATE_RANK[st] > STATE_RANK[by_va[v]]:
                    by_va[v] = st
            non_v9r_vas.update(int(v, 16) for v in by_va)
            c = Counter(by_va.values())
            fb = s["functions"]
            if (
                fb["spec_ready"] != c.get("SPEC_READY", 0)
                or fb["decompiled"] != c.get("DECOMPILED", 0)
                or fb["located"] != c.get("LOCATED", 0)
                or fb["unmapped"] != c.get("UNMAPPED", 0)
            ):
                raise RuntimeError(f"{dom}: functions block out of sync with dedup export vaddrs")

    v9r = next(s for s in shards if s["domain"] == "V9R")
    v9r_ledger_spec = len(spec_vas - non_v9r_vas)
    if v9r["functions"]["spec_ready"] < v9r_ledger_spec:
        raise RuntimeError(f"V9R spec_ready ({v9r['functions']['spec_ready']}) < ledger ({v9r_ledger_spec})")
    # Exports that a later replay record (lane 37) finished are counted on top of the pinned total.
    later = {ex["vaddr"] for ex in v9r["exports"]
             if ex["state"] == "SPEC_READY" and any(e.startswith("E37") and e != EVIDENCE for e in ex["evidence"])}
    if int(idx.get("v9r_spec_ready_total", -1)) + len(later) != int(v9r["functions"]["spec_ready"]):
        raise RuntimeError("V9R spec_ready mismatch with E3700001 index")

    return {
        "ledger_rows": len(rows),
        "parts": len(idx["parts"]),
        "proof_counts": dict(sorted(proof_counts.items())),
        "overall_pct": round(summary["overall_pct"], 2),
        "exports_pct": round(summary["metrics"]["exports"]["maturity_pct"], 2),
        "functions_pct": round(summary["metrics"]["functions"]["maturity_pct"], 2),
        "exports_states": summary["metrics"]["exports"]["states"],
        "functions_states": summary["metrics"]["functions"]["states"],
    }


def sync_non_v9r_functions_from_exports(shard_data: dict[str, Any]) -> None:
    if shard_data.get("domain") == "V9R":
        return
    fblock = shard_data["functions"]
    by_va: dict[str, str] = {}
    for ex in shard_data.get("exports", []):
        va, st = ex["vaddr"], ex["state"]
        prev = by_va.get(va)
        if prev is None or STATE_RANK[st] > STATE_RANK[prev]:
            by_va[va] = st
    if len(by_va) != int(fblock["total"]):
        raise RuntimeError(f"{shard_data['domain']}: unique export vaddrs {len(by_va)} != total {fblock['total']}")
    counts = Counter(by_va.values())
    fblock["unmapped"] = counts.get("UNMAPPED", 0)
    fblock["located"] = counts.get("LOCATED", 0)
    fblock["decompiled"] = counts.get("DECOMPILED", 0)
    fblock["spec_ready"] = counts.get("SPEC_READY", 0)


def run_promotion(
    tree: Path | None = None,
    snapshot_dir: Path | None = None,
    jobs: int = 8,
    limit: int | None = None,
    write_outputs: bool = True,
    receipt_path: Path = DEFAULT_RECEIPT_PATH,
) -> dict[str, Any]:
    fw_dev_dir = resolve_fw_dev_dir(tree)
    snap_dir = vprom.resolve_snapshot_dir(snapshot_dir)
    vu_path = fw_dev_dir / "nflasha15_unpacked" / "lib" / "viewUnified2.so"
    obj_path = fw_dev_dir / "nflasha15_unpacked" / "lib" / "libObj.so"

    vu_raw = vu_path.read_bytes()
    if _sha256_bytes(vu_raw) != VU_SHA256:
        raise RuntimeError("canonical viewUnified2.so SHA-256 mismatch")
    obj_raw = obj_path.read_bytes()

    vu_secs = img_scan.parse_sections(vu_raw)
    text_s, text_e = vu_secs[".text"].addr, vu_secs[".text"].addr + vu_secs[".text"].size
    exidx_vas = img_scan.decode_exidx_functions(vu_raw, vu_secs)
    vu_init_ctors = img_scan.scan_init_array(vu_raw, vu_secs)
    obj_init_ctors = img_scan.scan_init_array(obj_raw, img_scan.parse_sections(obj_raw))

    # Load current shards & build export map
    shards_by_dom: dict[str, tuple[Path, dict[str, Any]]] = {}
    export_by_va: dict[int, str] = {}
    prior_spec_exports: set[int] = set()
    non_v9r_vas: set[int] = set()
    for sp in sorted(SHARDS_DIR.glob("V*.json")):
        d = json.loads(sp.read_text(encoding="utf-8"))
        dom = d["domain"]
        shards_by_dom[dom] = (sp, d)
        for ex in d.get("exports", []):
            va = int(ex["vaddr"], 16)
            export_by_va.setdefault(va, ex["symbol"])
            if ex.get("state") == "SPEC_READY":
                prior_spec_exports.add(va)
            if dom != "V9R":
                non_v9r_vas.add(va)

    all_vas = sorted(set(exidx_vas) | set(export_by_va.keys()))
    if len(all_vas) != 31062:
        raise RuntimeError(f"expected 31,062 viewUnified2.so functions, got {len(all_vas)}")

    # Initialize main machine to extract exact resolved symbol set & verify warmups
    mach = ViewUnified2LiveMachine(fw_dev_dir, snap_dir, obj_init_ctors, vu_init_ctors)
    resolved_syms = set(mach._global_exports.keys())
    plt_map = build_vu2_plt_map(vu_path, vu_raw, resolved_syms)
    static_funcs = disassemble_vu2_functions_cfg(vu_path, vu_raw, all_vas, text_e, plt_map)
    sccs = dag.compute_tarjan_sccs(static_funcs)
    method_to_vt, class_to_vt, total_vtables = scan_vu2_vtables(vu_path, vu_raw, text_s, text_e, export_by_va)

    target_vas = all_vas[:limit] if limit is not None else all_vas
    work_items: list[tuple[int, str, int | None]] = []
    for va in target_vas:
        info = static_funcs[va]
        vt_va = method_to_vt.get(va)
        if vt_va is None:
            sym = export_by_va.get(va)
            if sym:
                cls = dag.parse_cpp_class_name(sym)
                if cls:
                    vt_va = class_to_vt.get(cls)
        work_items.append((va, info.mode, vt_va))

    results: dict[int, tuple[str, bool, bool]] = {}
    if jobs <= 1 or len(work_items) < 64:
        for va, mode, vt_va in work_items:
            codes: list[str] = []
            any_svc = False
            any_unb = False
            for prof in PROFILES_VU2:
                c, sv, unb = mach.run_profile(va, prof, mode=mode, vtable_va=vt_va)
                codes.append(c)
                any_svc = any_svc or sv
                any_unb = any_unb or unb
            results[va] = ("".join(codes), any_svc, any_unb)
    else:
        chunk_sz = max(1, (len(work_items) + jobs * 4 - 1) // (jobs * 4))
        batches = [work_items[i : i + chunk_sz] for i in range(0, len(work_items), chunk_sz)]
        with ProcessPoolExecutor(
            max_workers=jobs,
            initializer=_init_worker,
            initargs=(str(fw_dev_dir), str(snap_dir), obj_init_ctors, vu_init_ctors),
        ) as pool:
            for batch_res in pool.map(_run_batch, batches):
                for va, outs, any_svc, any_unb in batch_res:
                    results[va] = (outs, any_svc, any_unb)

    blocked_vas: set[int] = {
        va
        for va, info in static_funcs.items()
        if info.insns <= 0 or vprom.has_blocked_posix_io_plt(info.callees_plt)
    }
    live_spec_vas: set[int] = set()
    for va, (outs, _sv, hit_unb) in results.items():
        if va in blocked_vas or hit_unb or "U" in outs or "V" in outs or "S" in outs:
            blocked_vas.add(va)
            continue
        if outs.count("R") >= 3 and outs[3:].count("R") >= 2:
            live_spec_vas.add(va)

    # Seed Tarjan SCC closure with live-verified VAs + prior non-blocked SPEC_READY exports
    seed_spec = live_spec_vas | (prior_spec_exports - blocked_vas)
    rec_dag_vas = qprom.compute_live_dag_closure(static_funcs, sccs, seed_spec, blocked_vas)

    ledger_rows: list[list[Any]] = []
    proof_counts: Counter[str] = Counter()
    e9902_spec_vas: set[int] = set()
    for va in target_vas:
        outs, any_svc, any_unb = results[va]
        info = static_funcs[va]
        has_blk = vprom.has_blocked_posix_io_plt(info.callees_plt)
        new_st, pcls = classify_vu2_target(va, outs, any_svc, any_unb, rec_dag_vas, has_blocked_plt=has_blk)
        if new_st == "S":
            e9902_spec_vas.add(va)
            proof_counts[pcls] += 1
            ledger_rows.append([
                f"0x{va:08x}",
                "S",
                pcls,
                info.size,
                info.insns,
                info.mode,
                outs,
                info.body_sha256,
            ])

    # Monotonic union with prior SPEC_READY exports
    all_spec_vas = e9902_spec_vas | prior_spec_exports
    v9r_vas = set(all_vas) - non_v9r_vas
    v9r_spec_total = len(v9r_vas & all_spec_vas)
    prior_v9r_spec = int(shards_by_dom["V9R"][1]["functions"]["spec_ready"])
    if limit is None and v9r_spec_total < prior_v9r_spec:
        raise RuntimeError(f"V9R spec_ready regression: {v9r_spec_total} < {prior_v9r_spec}")

    exports_newly_promoted = 0
    if write_outputs and limit is None:
        # 1. Update ONLY exports & functions across V1A..V9R
        for dom, (sp, d) in sorted(shards_by_dom.items()):
            for ex in d.get("exports", []):
                va = int(ex["vaddr"], 16)
                if ex.get("state") != "SPEC_READY" and va in e9902_spec_vas:
                    ex["state"] = "SPEC_READY"
                    ev = ex.setdefault("evidence", [])
                    if EVIDENCE not in ev:
                        ev.append(EVIDENCE)
                    exports_newly_promoted += 1
            if dom != "V9R":
                sync_non_v9r_functions_from_exports(d)
            else:
                fb = d["functions"]
                tot = int(fb["total"])
                fb["unmapped"] = 0
                fb["located"] = 0
                fb["spec_ready"] = v9r_spec_total
                fb["decompiled"] = tot - v9r_spec_total
            sp.write_text(json.dumps(d, indent=2) + "\n", encoding="utf-8", newline="\n")

        # 2. Write chunked SHA-256-pinned ledger (< 1.4 MiB/part, LF-only)
        idx_meta = {
            "schema_version": 1,
            "evidence": EVIDENCE,
            "image_sha256": VU_SHA256,
            "image_bytes": VU_BYTES,
            "profiles": list(PROFILES_VU2),
            "run_budget": RUN_BUDGET,
            "vtables_discovered": total_vtables,
            "warmup_status": mach.warmup_status,
            "reloc_stats": mach.reloc_stats,
            "blocked_vas_count": len(blocked_vas),
            "proof_counts": dict(sorted(proof_counts.items())),
            "exports_newly_promoted": exports_newly_promoted,
            "v9r_spec_ready_total": v9r_spec_total,
        }
        idx_doc = _write_chunked_ledger(MAP_DIR, ledger_rows, idx_meta)

        # 3. Refresh dashboard & SVG
        vu_dashboard.write(MAP_DIR)
        vu_renderer.main(["--map-dir", str(MAP_DIR), "--write"])

        # 4. Offline fail-closed verification
        check_summary = check_e9902_artifacts(MAP_DIR)
    else:
        idx_doc = {"parts": []}
        check_summary = {
            "sample_size": len(target_vas),
            "e9902_spec_vas": len(e9902_spec_vas),
            "proof_counts": dict(sorted(proof_counts.items())),
        }

    receipt = {
        "evidence": EVIDENCE,
        "image_sha256": VU_SHA256,
        "warmup_status": mach.warmup_status,
        "reloc_stats": mach.reloc_stats,
        "vtables_discovered": total_vtables,
        "blocked_vas_count": len(blocked_vas),
        "proof_counts": dict(sorted(proof_counts.items())),
        "exports_newly_promoted": exports_newly_promoted,
        "v9r_spec_ready_total": v9r_spec_total,
        "parts": idx_doc.get("parts", []),
        "summary": check_summary,
    }
    if write_outputs:
        receipt_path.parent.mkdir(parents=True, exist_ok=True)
        receipt_path.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8", newline="\n")
    return receipt


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="E3700001 Wave 5 viewUnified2.so LiveSnapshotMachine + REC_DAG_CLOSED promoter")
    ap.add_argument("--tree", type=Path, default=None)
    ap.add_argument("--snapshot-dir", type=Path, default=None)
    ap.add_argument("--jobs", type=int, default=min(12, max(1, os.cpu_count() or 8)))
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--check", action="store_true", help="verify committed E3700001 ledgers and shard parity offline")
    ap.add_argument("--no-write", action="store_true")
    args = ap.parse_args(argv)
    if args.check:
        res = check_e9902_artifacts(MAP_DIR)
        print(json.dumps(res, indent=2))
        return 0
    receipt = run_promotion(
        tree=args.tree,
        snapshot_dir=args.snapshot_dir,
        jobs=args.jobs,
        limit=args.limit,
        write_outputs=not args.no_write,
    )
    print(json.dumps(receipt["summary"], indent=2))
    print("Proof counts:", json.dumps(receipt["proof_counts"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
