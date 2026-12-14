#!/usr/bin/env python3
"""E9661: Recursive-descent CFG + full im.elf snapshot + 2-level real-vtable C++ promoter.

Strictly fail-closed under E0886 (zero fabricated returns for libmpr.so code):
  1. Recursive-descent CFG disassembly across all 37,576 functions (exidx | exports),
     handling Thumb-2 IT blocks and tbb/tbh jump tables while eliminating linear-sweep
     literal-pool false positives (phantom SVC / indirect branch / indirect call flags).
  2. LiveSnapshotMachineV2: mirrors im.elf /proc/<pid>/maps dynamically from im_maps.txt
     (libmpr.so text, RW at exact rw-p base, BSS at exact adjacent anon rw-p base,
     im_heap_live.bin, and all 272 runs of im_extra_pages.bin), maps data arenas
     non-executable (RW only), wires the verified libosal_uipc.so /dev/uipc ioctl ABI
     (0x80000000..0x8000000f, including u_osal_valloc_msg_wait 0x8000000a), and warms up
     unmodified libmpr.so ConsoleLog::Init (0x007cbd80) + ConsoleLog::GlobalInit (0x007cc8ac)
     backed by a 1 MiB RW DMM pool table at 0x00ce91a0.
  3. Multi-core 2-level real-vtable C++ object-graph replay using libmpr.so's 731 real
     .rel.dyn vtables (class-matched where available, falling back to MMgrIf 0x00b0cb78
     and BgmMMgrIf 0x00b0a0a0) + class constructors, followed by strict bottom-up Tarjan
     SCC closure (REC_DAG_CLOSED) over the recursive-descent CFG.
  4. Emits SHA-256-pinned docs/libmpr-map/linked-internal-vtable-index.json + parts
     (< 1.4 MiB), artifacts/analysis/libmpr/vtable_cfg_promote_receipt.json, and updates
     only `exports` and `functions` fields in docs/libmpr-map/shards/*.json (synchronizing
     M1A..M2F function counts with their deduplicated export vaddr states without touching
     abi_items, tags, or imports).
"""
from __future__ import annotations

import argparse
import bisect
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

from tools.research import elf_linked_specs as linked
from tools.research import libmpr_image as img_scan
from tools.research import libmpr_object_replay as obj
from tools.research import libmpr_qemu_ipc_trace as ipc_mod
from tools.research import libmpr_qemu_live_promote as qprom
from tools.research import libmpr_symbolic_dag as dag

EVIDENCE = "E9661"
LIBRARY = "libmpr"
MAP_DIR = ROOT / "docs" / "libmpr-map"
SHARDS_DIR = MAP_DIR / "shards"
VTABLE_INDEX_NAME = "linked-internal-vtable-index.json"
VTABLE_PART_PREFIX = "linked-internal-vtable-"
MAX_PART_BYTES = 1_400_000
DEFAULT_RECEIPT_PATH = ROOT / "artifacts" / "analysis" / "libmpr" / "vtable_cfg_promote_receipt.json"

# Primary & secondary real libmpr.so .rodata vtables (282 slots each, >70% already SPEC_READY)
PRIMARY_VTABLE_VA = 0x00B0CB78    # MMgrIf vtable (282 slots)
SECONDARY_VTABLE_VA = 0x00B0A0A0  # MMgrIf / BgmMMgrIf vtable (282 slots)
INIT_ARRAY_VA = 0x00C07AE4

# Verified libmpr.so console-log warmup addresses (original firmware code)
MEM_REGION_TABLE_VA = 0x00CE91A0
CONSOLE_LOG_INIT_VA = 0x007CBD80
CONSOLE_LOG_GLOBAL_INIT_VA = 0x007CC8AC
CONSOLE_RX_RINGBUF_VA = 0x00CEC3C0
CONSOLE_TX_RINGBUF_VA = 0x00CEC3CC
CONSOLE_FLUSH_THRESH_VA = 0x00CEC910
CONSTREAM_CTOR_VA = 0x007CB0A4
CONSTREAM_REG_VA = 0x007CCF38

# Non-executable RW runtime arenas (256 KiB per C++ object -> 2 MiB arena for 8 objects)
OBJ_SIZE_V2 = 0x00040000
NUM_OBJS_V2 = 8
STACK_BASE = 0x40000000
STACK_SIZE = 0x00010000
STACK_INIT = STACK_BASE + STACK_SIZE - 0x2000
SCRATCH_BASE = 0x40010000
SCRATCH_SIZE = 0x00010000
TLS_BASE = 0x40080000
TLS_SIZE = 0x00001000
TLS_ADDR = TLS_BASE + 0x800
TLS_TID_ADDR = TLS_ADDR - 0x4C0 + 0x68
ARENA_BASE = 0x40200000
ARENA_SIZE = OBJ_SIZE_V2 * NUM_OBJS_V2  # 0x00200000 (2 MiB)
BUMP_HEAP_BASE = 0x41000000
BUMP_HEAP_SIZE = 0x01000000
MMAP_BASE = 0x42000000
MMAP_SIZE = 0x01000000
PLT_STUB_BASE = 0x43000000
PLT_STUB_SIZE = 0x00010000
DMM_POOL_BASE = 0x44000000
DMM_POOL_SIZE = 0x00100000
UNBOUND_BASE = 0x50000000
UNBOUND_SIZE = 0x00010000
KUSER_PAGE = 0xFFFF0000
SENTINEL = 0xF0000000

RUN_BUDGET = 80_000
PROFILES_V2 = (
    "args-zero",
    "this-obj-zero",
    "obj-zero",
    "obj-vtable-2lvl",
    "obj-vtable-alt",
    "stateful-cpp-2lvl",
)
STATE_RANK = {"UNMAPPED": 0, "LOCATED": 1, "DECOMPILED": 2, "SPEC_READY": 3}

POSIX_IO_BLOCKED_PLT = frozenset({
    "open", "open64", "close", "read", "write", "ioctl",
    "lseek", "lseek64", "fopen", "fopen64", "fclose", "fread", "fwrite",
    "fsync", "fdatasync", "stat", "stat64", "__xstat", "__xstat64",
    "lstat", "lstat64", "__lxstat", "__lxstat64", "fstat", "fstat64",
    "__fxstat", "__fxstat64", "unlink", "mkdir", "rmdir", "rename",
    "socket", "connect", "send", "recv", "pthread_create",
    "opendir", "readdir", "readdir64", "closedir", "dirfd", "fcntl",
})


def has_blocked_posix_io_plt(callees_plt: tuple[str, ...] | list[str]) -> bool:
    """Return True if any PLT callee is an unverified POSIX/device/thread I/O symbol."""
    for sym in callees_plt:
        if sym in POSIX_IO_BLOCKED_PLT or sym.startswith(("lseek", "stat", "__xstat", "__lxstat", "__fxstat")):
            return True
    return False



def _align_up(val: int, align: int = 0x1000) -> int:
    return (val + align - 1) & ~(align - 1)


def resolve_snapshot_dir(snapshot_dir: Path | None = None) -> Path:
    """Locate artifacts/analysis/libmpr/im_snapshot across worktree or main repo."""
    if snapshot_dir is not None and snapshot_dir.is_dir():
        return snapshot_dir
    rel = Path("artifacts") / "analysis" / "libmpr" / "im_snapshot"
    candidates = [ROOT / rel]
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
    env_snap = os.environ.get("A6400_IM_SNAPSHOT_DIR")
    if env_snap:
        candidates.insert(0, Path(env_snap))
    for cand in candidates:
        if cand.is_dir() and (cand / "im_maps.txt").is_file():
            return cand
    raise FileNotFoundError(f"im_snapshot not found; checked {[str(c) for c in candidates]}")


def _is_uncond(ins: Any) -> bool:
    return ins.cc in (cs_arm.ARM_CC_AL, cs_arm.ARM_CC_INVALID)


def _is_return(base_mnem: str, ops: str) -> bool:
    if base_mnem == "bx" and ops == "lr":
        return True
    if base_mnem.startswith("pop") and "pc" in ops:
        return True
    if base_mnem.startswith("ldm") and "pc" in ops:
        return True
    if base_mnem.startswith("ldr") and ops.startswith("pc,"):
        return True
    if base_mnem.startswith("mov") and ops == "pc, lr":
        return True
    return False


def disassemble_all_functions_cfg(
    image: linked.LinkedImage,
    all_vas: list[int],
    text_end: int,
) -> dict[int, dag.StaticFuncInfo]:
    """Recursive-descent CFG disassembly over all 37,576 functions (exidx | exports).

    Follows reachable Thumb-2 / ARM basic blocks (including IT blocks and pc-relative
    tbb/tbh jump tables) and stops at unconditional returns/branches so trailing literal
    pools are never decoded as phantom instructions.
    """
    thumb_md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
    thumb_md.detail = True
    arm_md = Cs(CS_ARCH_ARM, CS_MODE_ARM)
    arm_md.detail = True

    all_vas_set = set(all_vas)
    plt_map = dag._collect_plt_map(image)
    out: dict[int, dag.StaticFuncInfo] = {}

    for idx, va in enumerate(all_vas):
        next_va = all_vas[idx + 1] if idx + 1 < len(all_vas) else text_end
        size = max(2, min(next_va - va, 0x20000))
        try:
            raw = image.read(va, size)
        except Exception:
            raw = b""
        body_sha16 = hashlib.sha256(raw).hexdigest()[:16]

        first_t = list(thumb_md.disasm(raw[:16], va, count=2))
        mode = "T"
        if not first_t and size >= 4:
            first_a = list(arm_md.disasm(raw[:16], va, count=2))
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
            for ins in md.disasm(raw[off:], pc):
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
                uncond = (not was_in_it) and _is_uncond(ins)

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
                        while pos + step <= min_target:
                            val = raw[pos - va] if step == 1 else struct.unpack_from("<H", raw, pos - va)[0]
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

                if _is_return(base_mnem, ops):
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


def scan_real_vtables_and_classes(
    mpr_path: Path,
    image: linked.LinkedImage,
    text_start: int,
    text_end: int,
    export_by_va: dict[int, str],
) -> tuple[dict[int, int], dict[str, int], dict[str, int], int]:
    """Scan all real .rel.dyn C++ vtables in libmpr.so.

    Returns (method_to_vtable, class_to_vtable, class_to_ctor, total_vtables).
    """
    _, ctors = dag._scan_vtables_and_ctors(mpr_path)
    rel_slots: dict[int, int] = {}
    with mpr_path.open("rb") as f:
        elf = ELFFile(f)
        reldyn = elf.get_section_by_name(".rel.dyn")
        if reldyn:
            for rel in reldyn.iter_relocations():
                if (rel["r_info"] & 0xFF) == 23:
                    off = rel["r_offset"]
                    try:
                        val = image.word(off)
                    except Exception:
                        continue
                    if text_start <= (val & ~1) < text_end:
                        rel_slots[off] = val

    sorted_offs = sorted(rel_slots.keys())
    method_to_vt: dict[int, tuple[int, int]] = {}
    class_to_vt: dict[str, tuple[int, int]] = {}
    total_vtables = 0
    i = 0
    while i < len(sorted_offs):
        start = sorted_offs[i]
        j = i
        while j + 1 < len(sorted_offs) and sorted_offs[j + 1] == sorted_offs[j] + 4:
            j += 1
        length = j - i + 1
        if length >= 3 and start != INIT_ARRAY_VA:
            total_vtables += 1
            for k in range(length):
                mva = rel_slots[start + 4 * k] & ~1
                prev = method_to_vt.get(mva)
                if prev is None or length > prev[1]:
                    method_to_vt[mva] = (start, length)
                sym = export_by_va.get(mva)
                if sym:
                    cls = dag.parse_cpp_class_name(sym)
                    if cls:
                        cprev = class_to_vt.get(cls)
                        if cprev is None or length > cprev[1]:
                            class_to_vt[cls] = (start, length)
        i = j + 1

    return (
        {m: vt for m, (vt, _) in method_to_vt.items()},
        {c: vt for c, (vt, _) in class_to_vt.items()},
        ctors,
        total_vtables,
    )


def parse_libmpr_rw_and_bss(entries: list[dict[str, Any]]) -> tuple[int, int | None]:
    """Extract exact libmpr.so rw-p base and adjacent anonymous .bss base from im_maps.txt."""
    for i, e in enumerate(entries):
        if e["path"].endswith("/libmpr.so") and "w" in e["perms"]:
            rw_base = e["start"]
            bss_base = None
            if i + 1 < len(entries) and entries[i + 1]["path"] == "" and "w" in entries[i + 1]["perms"]:
                bss_base = entries[i + 1]["start"]
            return rw_base, bss_base
    raise RuntimeError("Could not locate libmpr.so rw-p mapping in im_maps.txt")



def find_constream_init_functions(mpr_data: bytes, exidx_vas: list[int], text_start: int, text_end: int) -> list[int]:
    """Find all .ARM.exidx functions in libmpr.so that directly BL to ConStream::ConStream
    (0x007cb0a4) or ConStream::Register (0x007ccf38)."""
    targets = {CONSTREAM_CTOR_VA, CONSTREAM_REG_VA}
    inits: set[int] = set()
    for off in range(text_start, text_end - 4, 2):
        hw1, hw2 = struct.unpack_from("<HH", mpr_data, off)
        if (hw1 & 0xF800) == 0xF000 and (hw2 & 0xD000) == 0xD000:
            s_bit = (hw1 >> 10) & 1
            imm10 = hw1 & 0x3FF
            j1 = (hw2 >> 13) & 1
            j2 = (hw2 >> 11) & 1
            imm11 = hw2 & 0x7FF
            i1 = 1 - (j1 ^ s_bit)
            i2 = 1 - (j2 ^ s_bit)
            imm = (s_bit << 24) | (i1 << 23) | (i2 << 22) | (imm10 << 12) | (imm11 << 1)
            if s_bit:
                imm -= 1 << 25
            tgt = (off + 4 + imm) & 0xFFFFFFFF
            if tgt in targets:
                idx = bisect.bisect_right(exidx_vas, off) - 1
                if idx >= 0:
                    inits.add(exidx_vas[idx])
    return sorted(inits)

class LiveSnapshotMachineV2:
    """Upgraded fail-closed Unicorn ARM/Thumb engine with full im.elf snapshot,
    real ConsoleLog warmup, verified /dev/uipc ioctl ABI, and 2-level real-vtable objects."""

    def __init__(self, fw_dev_dir: Path, snapshot_dir: Path, constream_inits: list[int] | None = None) -> None:
        self.fw_dev_dir = fw_dev_dir
        self.snapshot_dir = snapshot_dir
        self.nflasha15 = fw_dev_dir / "nflasha15_unpacked"
        self.lib_dir = self.nflasha15 / "lib"
        self.usr_lib_dir = self.nflasha15 / "usr" / "lib"
        self.mpr_path = self.lib_dir / "libmpr.so"
        self.avcam_path = fw_dev_dir / "nflasha3_unpacked" / "av-cam.bin"

        self.maps_path = snapshot_dir / "im_maps.txt"
        self.rw_live_path = snapshot_dir / "libmpr_rw_live.bin"
        self.bss_live_path = snapshot_dir / "libmpr_bss_live.bin"
        self.heap_live_path = snapshot_dir / "im_heap_live.bin"
        self.extra_bin_path = snapshot_dir / "im_extra_pages.bin"
        self.extra_json_path = snapshot_dir / "im_extra_pages.json"

        self.so_bases, self.heap_range, self.map_entries = qprom.parse_proc_maps(self.maps_path)
        self.mpr_base = self.so_bases["libmpr.so"]
        self.mpr_rw_base, self.mpr_bss_base = parse_libmpr_rw_and_bss(self.map_entries)

        self.uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        self.cpsr0 = self.uc.reg_read(UC_ARM_REG_CPSR) | 0x20

        self._mapped_ranges: list[tuple[int, int]] = []
        self._global_exports: dict[str, int] = {}
        self._baseline_pages: dict[int, bytes] = {}
        self.dirty: set[int] = set()
        self.svc_used: list[int] = []
        self.ioctl_events: list[dict[str, Any]] = []
        self.avcam_osal_events: list[dict[str, Any]] = []
        self.unbound_hit = False
        self.stop_reason: str | None = None

        self.brk_ptr = BUMP_HEAP_BASE
        self.mmap_ptr = MMAP_BASE
        self._alloc_ptr = BUMP_HEAP_BASE + 0x00800000
        self._warmup_alloc_ptr = self._alloc_ptr
        self._dyn_id_counter = 0x00900001
        self._errno_addr = SCRATCH_BASE + 0x100
        self._plt_handlers: dict[int, tuple[str, Any]] = {}
        self._avcam_handlers: dict[int, str] = {}
        self._unbound_stubs: set[int] = set()
        self._vtable_blob_cache: dict[int, bytes] = {}

        self._load_all_live_sos()
        self._overlay_full_live_snapshot()
        self._load_avcam()
        self._map_runtime_arenas()
        self._patch_live_got_and_plt()
        self._setup_hooks()
        self._constream_inits = list(constream_inits) if constream_inits else []
        self.warmup_status = self._warmup_console_log()
        self._capture_baseline_pages()
        self._prepare_blobs()
        if self._constream_inits:
            cs_ok, cs_fail = self._warmup_constream_singletons(self._constream_inits)
            self.warmup_status["constream_inits_total"] = len(self._constream_inits)
            self.warmup_status["constream_inits_ok"] = cs_ok
            self.warmup_status["constream_inits_failed"] = cs_fail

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

    def _load_all_live_sos(self) -> None:
        loaded_sos: list[tuple[str, Path, int]] = []
        bases = dict(self.so_bases)
        if "libosal_uipc.so" not in bases:
            bases["libosal_uipc.so"] = ipc_mod.LIBOSAL_UIPC_BASE
        if "libosal_utm.so" not in bases:
            bases["libosal_utm.so"] = ipc_mod.LIBOSAL_UTM_BASE

        for so_name, base in sorted(bases.items(), key=lambda kv: kv[1]):
            so_path = self._find_so_file(so_name)
            if so_path is None:
                continue
            raw = so_path.read_bytes()
            with so_path.open("rb") as f:
                elf = ELFFile(f)
                max_end = 0
                for seg in elf.iter_segments():
                    if seg["p_type"] == "PT_LOAD":
                        max_end = max(max_end, seg["p_vaddr"] + seg["p_memsz"])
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
                ds = elf.get_section_by_name(".dynsym")
                if ds:
                    for sym in ds.iter_symbols():
                        if sym["st_shndx"] != "SHN_UNDEF" and sym["st_value"] != 0 and sym.name:
                            self._global_exports.setdefault(sym.name, base + sym["st_value"])
                loaded_sos.append((so_name, so_path, base))
        self._loaded_sos = loaded_sos

    def _overlay_full_live_snapshot(self) -> None:
        """Overlay exact libmpr RW, libmpr BSS, im.elf heap, and all 272 im_extra_pages runs."""
        if self.rw_live_path.is_file():
            rw_bytes = self.rw_live_path.read_bytes()
            self._safe_map(self.mpr_rw_base, _align_up(len(rw_bytes), 0x1000), UC_PROT_READ | UC_PROT_WRITE)
            self.uc.mem_write(self.mpr_rw_base, rw_bytes)
        if self.bss_live_path.is_file() and self.mpr_bss_base is not None:
            bss_bytes = self.bss_live_path.read_bytes()
            self._safe_map(self.mpr_bss_base, _align_up(len(bss_bytes), 0x1000), UC_PROT_READ | UC_PROT_WRITE)
            self.uc.mem_write(self.mpr_bss_base, bss_bytes)
        if self.heap_live_path.is_file() and self.heap_range is not None:
            heap_start, _ = self.heap_range
            heap_bytes = self.heap_live_path.read_bytes()
            self._safe_map(heap_start, _align_up(len(heap_bytes), 0x1000), UC_PROT_READ | UC_PROT_WRITE)
            self.uc.mem_write(heap_start, heap_bytes)
        if self.extra_json_path.is_file() and self.extra_bin_path.is_file():
            extra_meta = json.loads(self.extra_json_path.read_text(encoding="utf-8"))
            extra_bytes = self.extra_bin_path.read_bytes()
            for run in extra_meta.get("runs", []):
                va = int(run["va"], 16)
                off = int(run["offset"])
                sz = int(run["size"])
                self._safe_map(va, _align_up(sz, 0x1000), UC_PROT_READ | UC_PROT_WRITE)
                self.uc.mem_write(va, extra_bytes[off : off + sz])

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

    def _map_runtime_arenas(self) -> None:
        rw_only = UC_PROT_READ | UC_PROT_WRITE
        for base, sz, perms in (
            (STACK_BASE, STACK_SIZE, rw_only),
            (SCRATCH_BASE, SCRATCH_SIZE, rw_only),
            (TLS_BASE, TLS_SIZE, rw_only),
            (ARENA_BASE, ARENA_SIZE, rw_only),
            (BUMP_HEAP_BASE, BUMP_HEAP_SIZE, rw_only),
            (MMAP_BASE, MMAP_SIZE, rw_only),
            (DMM_POOL_BASE, DMM_POOL_SIZE, rw_only),
            (PLT_STUB_BASE, PLT_STUB_SIZE, UC_PROT_ALL),
            (KUSER_PAGE, 0x1000, UC_PROT_ALL),
            (SENTINEL, 0x1000, UC_PROT_ALL),
        ):
            self._safe_map(base, sz, perms)

        self.uc.mem_write(KUSER_PAGE + 0xFA0, ipc_mod._KUSER_MB)
        self.uc.mem_write(KUSER_PAGE + 0xFC0, ipc_mod._KUSER_CMPXCHG)
        self.uc.mem_write(KUSER_PAGE + 0xFE0, ipc_mod._KUSER_GET_TLS)

    def _patch_live_got_and_plt(self) -> None:
        hooked_libc = {
            "ioctl",
            "__errno_location",
            "malloc",
            "calloc",
            "realloc",
            "free",
            "_Znwj",
            "_Znaj",
            "_ZdlPv",
            "_ZdaPv",
            "pthread_mutex_lock",
            "pthread_mutex_unlock",
            "pthread_mutex_trylock",
            "pthread_mutex_init",
            "pthread_mutex_destroy",
        }
        stub_idx = 0
        unbound_idx = 0

        def get_stub(name: str) -> int:
            nonlocal stub_idx
            for addr, (nm, _) in self._plt_handlers.items():
                if nm == name:
                    return addr
            addr = PLT_STUB_BASE + stub_idx * 4
            stub_idx += 1
            self.uc.mem_write(addr, struct.pack("<I", 0xE12FFF1E))
            self._plt_handlers[addr] = (name, self._handle_libc_stub)
            return addr

        def get_unbound() -> int:
            nonlocal unbound_idx
            addr = UNBOUND_BASE + (unbound_idx * 4)
            unbound_idx += 1
            self._unbound_stubs.add(addr)
            return addr

        for so_name, so_path, base in self._loaded_sos:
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
                        if name in hooked_libc:
                            self.uc.mem_write(slot_va, struct.pack("<I", get_stub(name)))
                        elif name in self._global_exports:
                            if so_name == "libmpr.so":
                                cur = struct.unpack("<I", self.uc.mem_read(slot_va, 4))[0]
                                if cur == 0 or (self.mpr_base <= cur < self.mpr_base + 0xC00000):
                                    self.uc.mem_write(slot_va, struct.pack("<I", self._global_exports[name]))
                            else:
                                self.uc.mem_write(slot_va, struct.pack("<I", self._global_exports[name]))
                        elif sym["st_shndx"] == "SHN_UNDEF" and so_name == "libmpr.so":
                            self.uc.mem_write(slot_va, struct.pack("<I", get_unbound()))

    def _setup_hooks(self) -> None:
        self.uc.hook_add(UC_HOOK_MEM_WRITE, self._on_mem_write)
        self.uc.hook_add(UC_HOOK_MEM_INVALID, self._on_mem_invalid)
        self.uc.hook_add(UC_HOOK_INTR, self._on_intr)
        self.uc.hook_add(UC_HOOK_CODE, self._on_code)

    def _warmup_console_log(self) -> dict[str, Any]:
        """Populate libmpr.so's 14-entry DMM pool table and execute unmodified ConsoleLog::Init
        (0x007cbd80) + ConsoleLog::GlobalInit (0x007cc8ac)."""
        for idx in range(14):
            reg_base = DMM_POOL_BASE + idx * 0x10000
            self.uc.mem_write(
                self.mpr_base + MEM_REGION_TABLE_VA + idx * 0x20,
                struct.pack("<III", reg_base, 0x10000, 0),
            )
        self.uc.mem_write(TLS_TID_ADDR, struct.pack("<II", 1, 1))
        c_init = self._exec_one(CONSOLE_LOG_INIT_VA, (0, 0, 0, 0), mode="T", budget=80_000)
        c_glob = self._exec_one(CONSOLE_LOG_GLOBAL_INIT_VA, (0, 0, 0, 0), mode="T", budget=80_000)
        rx_ptr = struct.unpack("<I", self.uc.mem_read(self.mpr_base + CONSOLE_RX_RINGBUF_VA, 4))[0]
        tx_ptr = struct.unpack("<I", self.uc.mem_read(self.mpr_base + CONSOLE_TX_RINGBUF_VA, 4))[0]
        thresh = struct.unpack("<I", self.uc.mem_read(self.mpr_base + CONSOLE_FLUSH_THRESH_VA, 4))[0]
        if c_init != "R" or c_glob != "R" or rx_ptr == 0 or tx_ptr == 0:
            raise RuntimeError(
                f"ConsoleLog warmup failed: init={c_init}, glob={c_glob}, rx=0x{rx_ptr:x}, tx=0x{tx_ptr:x}"
            )
        self._warmup_alloc_ptr = _align_up(self._alloc_ptr + 0x1000, 0x1000)
        self.dirty.clear()
        return {
            "console_init_va": f"0x{CONSOLE_LOG_INIT_VA:08x}",
            "console_init_outcome": c_init,
            "console_global_init_va": f"0x{CONSOLE_LOG_GLOBAL_INIT_VA:08x}",
            "console_global_init_outcome": c_glob,
            "rx_ringbuf": f"0x{rx_ptr:08x}",
            "tx_ringbuf": f"0x{tx_ptr:08x}",
            "flush_threshold": f"0x{thresh:08x}",
        }

    def _capture_baseline_pages(self) -> None:
        for s, e in self._mapped_ranges:
            for p in range(s, e, 0x1000):
                self._baseline_pages[p >> 12] = bytes(self.uc.mem_read(p, 0x1000))

    def _warmup_constream_singletons(self, init_vas: list[int]) -> tuple[int, int]:
        """Run unmodified zero-arg libmpr.so ConStream subsystem initializers, committing
        dirty pages only when the initializer returns cleanly with R."""
        ok = 0
        fail = 0
        for va in init_vas:
            prev_alloc = self._alloc_ptr
            self.dirty.clear()
            self.uc.mem_write(STACK_BASE, self._zero_stack)
            self.uc.mem_write(TLS_BASE, self._zero_tls)
            self.uc.mem_write(TLS_TID_ADDR, struct.pack("<II", 1, 1))
            res = self._exec_one(va, (0, 0, 0, 0), mode="T", budget=40_000)
            if res == "R":
                ok += 1
                for page in self.dirty:
                    self._baseline_pages[page] = bytes(self.uc.mem_read(page << 12, 0x1000))
            else:
                fail += 1
                for page in self.dirty:
                    base_bytes = self._baseline_pages.get(page)
                    if base_bytes is not None:
                        self.uc.mem_write(page << 12, base_bytes)
                self._alloc_ptr = prev_alloc
            self.dirty.clear()
        self._warmup_alloc_ptr = _align_up(self._alloc_ptr + 0x1000, 0x1000)
        return ok, fail

    def _build_2lvl_vtable_blob(self, vtable_rel_va: int) -> bytes:
        cached = self._vtable_blob_cache.get(vtable_rel_va)
        if cached is not None:
            return cached
        vt_live = (self.mpr_base + vtable_rel_va) & 0xFFFFFFFF
        buf = bytearray(ARENA_SIZE)
        for i in range(NUM_OBJS_V2):
            nxt = ARENA_BASE + ((i + 1) % NUM_OBJS_V2) * OBJ_SIZE_V2
            base_off = i * OBJ_SIZE_V2
            struct.pack_into("<I", buf, base_off, vt_live)
            # Fill entire object with pointer to next vtable-equipped object
            chunk = struct.pack("<I", nxt) * ((OBJ_SIZE_V2 - 4) // 4)
            buf[base_off + 4 : base_off + OBJ_SIZE_V2] = chunk
        blob = bytes(buf)
        if len(self._vtable_blob_cache) < 64:
            self._vtable_blob_cache[vtable_rel_va] = blob
        return blob

    def _prepare_blobs(self) -> None:
        self._zero_arena = bytes(ARENA_SIZE)
        self._zero_scratch = bytes(SCRATCH_SIZE)
        self._zero_stack = bytes(STACK_SIZE)
        self._zero_tls = bytes(TLS_SIZE)
        self._primary_vt_blob = self._build_2lvl_vtable_blob(PRIMARY_VTABLE_VA)
        self._secondary_vt_blob = self._build_2lvl_vtable_blob(SECONDARY_VTABLE_VA)
        self._stack_zero_args = b"\x00" * 64
        self._stack_ptr_args = struct.pack("<16I", *([ARENA_BASE + 4 * OBJ_SIZE_V2] * 16))

    def _on_mem_write(self, uc: Uc, access: int, address: int, size: int, value: int, user: Any) -> None:
        p0 = address >> 12
        p1 = (address + max(1, size) - 1) >> 12
        for p in range(p0, p1 + 1):
            self.dirty.add(p)

    def _on_mem_invalid(self, uc: Uc, access: int, address: int, size: int, value: int, user: Any) -> bool:
        if UNBOUND_BASE <= address < UNBOUND_BASE + UNBOUND_SIZE:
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
                    if r0 == 0 or r0 < BUMP_HEAP_BASE:
                        uc.reg_write(UC_ARM_REG_R0, self.brk_ptr)
                    elif r0 <= BUMP_HEAP_BASE + 0x00800000:
                        self.brk_ptr = r0
                        uc.reg_write(UC_ARM_REG_R0, r0)
                    else:
                        uc.reg_write(UC_ARM_REG_R0, 0xFFFFFFF4)
                    return
                if r7 == 192:
                    sz = (r1 + 0xFFF) & ~0xFFF
                    if (r3 & 0x20) and sz > 0 and self.mmap_ptr + sz <= MMAP_BASE + MMAP_SIZE:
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
                if r7 == 78:
                    if r0:
                        uc.mem_write(r0, struct.pack("<II", 1700000000, 0))
                    uc.reg_write(UC_ARM_REG_R0, 0)
                    return
                if r7 == 263:
                    if r1:
                        uc.mem_write(r1, struct.pack("<II", 1700000000, 0))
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
        if addr + sz > BUMP_HEAP_BASE + BUMP_HEAP_SIZE:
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
            # Verified /dev/uipc kernel ioctl ABI from libosal_uipc.so (0x23e8..0x296c)
            if 0x80000000 <= r1 <= 0x8000000F:
                if r1 == 0x8000000A and r2:
                    # u_osal_valloc_msg_wait: req={id, &sub}, sub={ppMsg, size, tmo}
                    try:
                        _qid, sub_ptr = struct.unpack("<II", self.uc.mem_read(r2, 8))
                        pp_msg, sz, _tmo = struct.unpack("<III", self.uc.mem_read(sub_ptr, 12))
                        alloc_sz = max(64, min(sz, 0x4000)) if sz else 256
                        buf = self._alloc(alloc_sz)
                        if pp_msg and buf:
                            self.uc.mem_write(pp_msg, struct.pack("<I", buf))
                    except UcError:
                        self.stop_reason = "F"
                        self.uc.emu_stop()
                        return
                elif r1 == 0x8000000C and r2:
                    # u_osal_dynamic_id: req={id_out_ptr, ...}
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
        elif name in (
            "free", "_ZdlPv", "_ZdaPv",
            "pthread_mutex_lock", "pthread_mutex_unlock",
            "pthread_mutex_trylock", "pthread_mutex_init", "pthread_mutex_destroy",
        ):
            self.uc.reg_write(UC_ARM_REG_R0, 0)

    def _on_code(self, uc: Uc, address: int, size: int, user: Any) -> None:
        if address in self._avcam_handlers:
            hname = self._avcam_handlers[address]
            r0 = uc.reg_read(UC_ARM_REG_R0)
            r1 = uc.reg_read(UC_ARM_REG_R1)
            self.avcam_osal_events.append({"stub": hname, "qid": f"0x{r0:08x}", "arg1": f"0x{r1:08x}"})
            uc.reg_write(UC_ARM_REG_R0, 0)
            uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
            return
        if address in self._plt_handlers:
            name, fn = self._plt_handlers[address]
            fn(name)
            if self.stop_reason is None:
                uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))

    def _exec_one(self, va: int, regs: tuple[int, int, int, int], mode: str = "T", budget: int = RUN_BUDGET) -> str:
        uc = self.uc
        arm_mod = sys.modules["unicorn.arm_const"]
        uc.reg_write(UC_ARM_REG_R0, regs[0])
        uc.reg_write(UC_ARM_REG_R1, regs[1])
        uc.reg_write(UC_ARM_REG_R2, regs[2])
        uc.reg_write(UC_ARM_REG_R3, regs[3])
        for name, value in obj.MARKERS.items():
            uc.reg_write(getattr(arm_mod, f"UC_ARM_REG_{name.upper()}"), value)
        uc.reg_write(UC_ARM_REG_R12, 0)
        uc.reg_write(UC_ARM_REG_SP, STACK_INIT)
        uc.reg_write(UC_ARM_REG_LR, SENTINEL | 1)
        uc.reg_write(UC_ARM_REG_CPSR, self.cpsr0 if mode == "T" else (self.cpsr0 & ~0x20))
        uc.reg_write(UC_ARM_REG_C13_C0_3, TLS_ADDR)
        uc.reg_write(UC_ARM_REG_FPSCR, 0)

        self.stop_reason = None
        self.unbound_hit = False
        run_addr = self.mpr_base + va
        start_addr = (run_addr | 1) if mode == "T" else (run_addr & ~1)
        error = False
        try:
            uc.emu_start(start_addr, SENTINEL, count=budget)
        except UcError:
            error = True

        pc = uc.reg_read(UC_ARM_REG_PC)
        if pc == SENTINEL and self.stop_reason is None and not error:
            preserved = uc.reg_read(UC_ARM_REG_SP) == STACK_INIT and all(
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

    def run_profile(
        self,
        va: int,
        profile: str,
        mode: str = "T",
        vtable_va: int | None = None,
        ctor_va: int | None = None,
    ) -> tuple[str, bool, bool]:
        uc = self.uc
        self.brk_ptr = BUMP_HEAP_BASE
        self.mmap_ptr = MMAP_BASE
        self._alloc_ptr = self._warmup_alloc_ptr
        self.svc_used.clear()
        self.dirty.clear()

        if profile in ("args-zero", "this-obj-zero", "obj-zero"):
            uc.mem_write(ARENA_BASE, self._zero_arena)
        elif profile == "obj-vtable-alt":
            uc.mem_write(ARENA_BASE, self._secondary_vt_blob)
        else:
            blob = self._build_2lvl_vtable_blob(vtable_va) if vtable_va else self._primary_vt_blob
            uc.mem_write(ARENA_BASE, blob)

        uc.mem_write(SCRATCH_BASE, self._zero_scratch)
        uc.mem_write(STACK_BASE, self._zero_stack)
        uc.mem_write(TLS_BASE, self._zero_tls)
        uc.mem_write(TLS_TID_ADDR, struct.pack("<II", 1, 1))

        if profile == "args-zero":
            regs = (0, 0, 0, 0)
            uc.mem_write(STACK_INIT, self._stack_zero_args)
        elif profile == "this-obj-zero":
            regs = (ARENA_BASE, 0, 0, 0)
            uc.mem_write(STACK_INIT, self._stack_zero_args)
        else:
            regs = (
                ARENA_BASE,
                ARENA_BASE + OBJ_SIZE_V2,
                ARENA_BASE + 2 * OBJ_SIZE_V2,
                ARENA_BASE + 3 * OBJ_SIZE_V2,
            )
            uc.mem_write(STACK_INIT, self._stack_ptr_args)

        if profile == "stateful-cpp-2lvl" and ctor_va is not None and ctor_va != va:
            ctor_code = self._exec_one(ctor_va, regs, mode="T", budget=40_000)
            if ctor_code != "R":
                blob = self._build_2lvl_vtable_blob(vtable_va) if vtable_va else self._primary_vt_blob
                uc.mem_write(ARENA_BASE, blob)
            uc.mem_write(STACK_BASE, self._zero_stack)
            uc.mem_write(STACK_INIT, self._stack_ptr_args)

        code = self._exec_one(va, regs, mode=mode, budget=RUN_BUDGET)
        used_svc = bool(self.svc_used)
        hit_unbound = self.unbound_hit

        for page in self.dirty:
            base_bytes = self._baseline_pages.get(page)
            if base_bytes is not None:
                uc.mem_write(page << 12, base_bytes)
        self.dirty.clear()
        return code, used_svc, hit_unbound


_WORKER_STATE: dict[str, Any] = {}


def _init_worker(tree_str: str, snap_str: str, constream_inits: list[int]) -> None:
    _WORKER_STATE["mach"] = LiveSnapshotMachineV2(Path(tree_str), Path(snap_str), constream_inits)


def _run_batch(batch: list[tuple[int, str, int | None, int | None]]) -> list[tuple[int, str, bool, bool]]:
    mach: LiveSnapshotMachineV2 = _WORKER_STATE["mach"]
    results: list[tuple[int, str, bool, bool]] = []
    for va, mode, vt_va, ctor_va in batch:
        codes: list[str] = []
        any_svc = False
        any_unb = False
        for prof in PROFILES_V2:
            c, sv, unb = mach.run_profile(va, prof, mode=mode, vtable_va=vt_va, ctor_va=ctor_va)
            codes.append(c)
            any_svc = any_svc or sv
            any_unb = any_unb or unb
        results.append((va, "".join(codes), any_svc, any_unb))
    return results


def classify_v2_target(
    va: int,
    outcomes: str,
    used_svc: bool,
    hit_unbound: bool,
    rec_dag_closed_vas: set[int],
) -> tuple[str, str]:
    """Fail-closed E0886/E9661 classification (zero fabricated returns; rejects U/V/S)."""
    if hit_unbound or "U" in outcomes or "V" in outcomes or "S" in outcomes:
        return ("L", "NONE")
    clean = outcomes.count("R")
    vtable_clean = len(outcomes) >= 6 and outcomes[3] == "R" and outcomes[4] == "R" and outcomes[5] == "R"
    stateful_clean = len(outcomes) >= 6 and clean >= 3 and outcomes[5] == "R" and (outcomes[4] == "R" or outcomes[3] == "R")
    if (vtable_clean and clean >= 3) or stateful_clean:
        return ("S", "LIVE_VTABLE_REPLAY")
    if va in rec_dag_closed_vas:
        return ("S", "REC_DAG_CLOSED")
    if clean >= 2:
        return ("D", "LIVE_VTABLE_PARTIAL")
    return ("L", "NONE")


def load_post_e9660_states(
    map_dir: Path,
    shards_dir: Path,
) -> tuple[dict[int, dict[str, Any]], dict[int, str], set[int], dict[int, str]]:
    """Load remaining non-SPEC_READY exports, M9R states (D/L), all prior SPEC_READY VAs
    (including E9660), and export_by_va symbol map."""
    decompiled_exports, m9r_states, spec_ready_m9r = qprom.load_all_prior_states(map_dir, shards_dir)
    for p in sorted(map_dir.glob("linked-internal-qemu-*.jsonl")):
        for line in p.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            va = int(row[0], 16)
            st = row[1]
            if st == "S":
                spec_ready_m9r.add(va)
                m9r_states.pop(va, None)
            elif st == "D" and va in m9r_states:
                m9r_states[va] = "D"

    export_by_va: dict[int, str] = {}
    spec_ready_exports: set[int] = set()
    for sp in sorted(shards_dir.glob("*.json")):
        d = json.loads(sp.read_text(encoding="utf-8"))
        for ex in d.get("exports", []):
            va = int(ex["vaddr"], 16)
            export_by_va.setdefault(va, ex["symbol"])
            if ex.get("state") == "SPEC_READY":
                spec_ready_exports.add(va)

    return decompiled_exports, m9r_states, spec_ready_m9r | spec_ready_exports, export_by_va


def sync_domain_function_counts_from_exports(shard_data: dict[str, Any]) -> dict[str, int] | None:
    """For non-M9R domain shards (M1A..M2F), synchronize `functions` counts from
    deduplicated export vaddr states (since M1A..M2F functions == unique export vaddrs)."""
    if shard_data.get("domain") == "M9R":
        return None
    fblock = shard_data["functions"]
    total = int(fblock["total"])
    by_va: dict[str, str] = {}
    for ex in shard_data.get("exports", []):
        va = ex["vaddr"]
        st = ex["state"]
        prev = by_va.get(va)
        if prev is None or STATE_RANK[st] > STATE_RANK[prev]:
            by_va[va] = st
    if len(by_va) != total:
        raise RuntimeError(
            f"{shard_data.get('domain')}: unique export vaddr count ({len(by_va)}) != functions.total ({total})"
        )
    counts = Counter(by_va.values())
    new_vals = {
        "unmapped": counts.get("UNMAPPED", 0),
        "located": counts.get("LOCATED", 0),
        "decompiled": counts.get("DECOMPILED", 0),
        "spec_ready": counts.get("SPEC_READY", 0),
    }
    delta = {k: new_vals[k] - int(fblock[k]) for k in new_vals}
    for k, v in new_vals.items():
        fblock[k] = v
    return delta


def run_promotion(
    tree: Path | None = None,
    snapshot_dir: Path | None = None,
    jobs: int = 8,
    limit: int | None = None,
    write_outputs: bool = True,
) -> dict[str, Any]:
    fw_dev_dir = tree if (tree is not None and tree.exists()) else (ipc_mod.resolve_firmware_root(ROOT) / "0700_part_image" / "dev")
    snap_dir = resolve_snapshot_dir(snapshot_dir)
    mpr_path = fw_dev_dir / "nflasha15_unpacked" / "lib" / "libmpr.so"
    mpr_data = mpr_path.read_bytes()
    mpr_sha = hashlib.sha256(mpr_data).hexdigest()

    secs = img_scan.parse_sections(mpr_data)
    text_sec = secs[".text"]
    text_start, text_end = text_sec.addr, text_sec.addr + text_sec.size
    exidx_vas = img_scan.decode_exidx_functions(mpr_data, secs)

    decompiled_exports, m9r_states, prior_spec_ready, export_by_va = load_post_e9660_states(MAP_DIR, SHARDS_DIR)
    all_vas = sorted(set(exidx_vas) | set(export_by_va.keys()))

    image = linked.LinkedImage(fw_dev_dir, "libmpr.so")
    static_funcs = disassemble_all_functions_cfg(image, all_vas, text_end)
    sccs = dag.compute_tarjan_sccs(static_funcs)
    method_to_vt, class_to_vt, ctors, total_vtables = scan_real_vtables_and_classes(
        mpr_path, image, text_start, text_end, export_by_va
    )

    constream_inits = find_constream_init_functions(mpr_data, exidx_vas, text_start, text_end)
    # First run warm-up check in main process
    mach = LiveSnapshotMachineV2(fw_dev_dir, snap_dir, constream_inits)
    warmup_status = mach.warmup_status

    candidate_vas = sorted((set(decompiled_exports.keys()) | set(m9r_states.keys())) - prior_spec_ready)
    if limit is not None:
        candidate_vas = candidate_vas[:limit]

    work_items: list[tuple[int, str, int | None, int | None]] = []
    for va in candidate_vas:
        info = static_funcs.get(va)
        mode = info.mode if info else "T"
        vt_va = method_to_vt.get(va)
        ctor_va = None
        sym = export_by_va.get(va)
        if sym:
            cls = dag.parse_cpp_class_name(sym)
            if cls:
                if vt_va is None:
                    vt_va = class_to_vt.get(cls)
                ctor_va = ctors.get(cls)
        work_items.append((va, mode, vt_va, ctor_va))

    results: dict[int, tuple[str, bool, bool]] = {}
    if jobs <= 1 or len(work_items) < 64:
        for va, mode, vt_va, ctor_va in work_items:
            codes: list[str] = []
            any_svc = False
            any_unb = False
            for prof in PROFILES_V2:
                c, sv, unb = mach.run_profile(va, prof, mode=mode, vtable_va=vt_va, ctor_va=ctor_va)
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
            initargs=(str(fw_dev_dir), str(snap_dir), constream_inits),
        ) as pool:
            for batch_res in pool.map(_run_batch, batches):
                for va, outs, any_svc, any_unb in batch_res:
                    results[va] = (outs, any_svc, any_unb)

    live_vtable_vas: set[int] = set()
    blocked_vas: set[int] = {
        va for va, info in static_funcs.items() if has_blocked_posix_io_plt(info.callees_plt)
    }
    for va, (outs, _sv, hit_unb) in results.items():
        if hit_unb or "U" in outs or "V" in outs or "S" in outs:
            blocked_vas.add(va)
            continue
        clean = outs.count("R")
        vtable_clean = len(outs) >= 6 and outs[3] == "R" and outs[4] == "R" and outs[5] == "R"
        stateful_clean = len(outs) >= 6 and clean >= 3 and outs[5] == "R" and (outs[4] == "R" or outs[3] == "R")
        if (vtable_clean and clean >= 3) or stateful_clean:
            live_vtable_vas.add(va)

    seed_spec_ready = set(prior_spec_ready) | live_vtable_vas
    rec_dag_closed_vas = qprom.compute_live_dag_closure(static_funcs, sccs, seed_spec_ready, blocked_vas)

    exports_promoted: list[dict[str, Any]] = []
    m9r_rows: list[list[Any]] = []
    proof_counts: Counter[str] = Counter()
    m9r_d_to_s = 0
    m9r_l_to_s = 0
    m9r_l_to_d = 0

    for va in candidate_vas:
        outs, any_svc, any_unb = results[va]
        new_state, proof_cls = classify_v2_target(va, outs, any_svc, any_unb, rec_dag_closed_vas)
        info = static_funcs.get(va)

        if va in decompiled_exports and new_state == "S":
            ex = decompiled_exports[va]
            exports_promoted.append({
                "vaddr": ex["vaddr"],
                "symbol": ex["symbol"],
                "shard": ex["shard"],
                "shard_file": ex["shard_file"],
                "proof_class": proof_cls,
                "outcomes": outs,
            })
            proof_counts[f"export:{proof_cls}"] += 1

        if va in m9r_states:
            prev_state = m9r_states[va]
            if new_state == "S":
                if prev_state == "D":
                    m9r_d_to_s += 1
                else:
                    m9r_l_to_s += 1
                proof_counts[f"m9r:{proof_cls}"] += 1
            elif new_state == "D" and prev_state == "L":
                m9r_l_to_d += 1
            if new_state == "S" or (new_state == "D" and prev_state == "L"):
                m9r_rows.append([
                    f"0x{va:08x}",
                    new_state,
                    proof_cls,
                    info.size if info else 0,
                    info.insns if info else 0,
                    info.mode if info else "T",
                    list(info.callees_internal[:16]) if info else [],
                    info.body_sha256 if info else "",
                    outs,
                ])

    # Compute M1A..M2F function sync preview (even on dry-run)
    exp_vas_prom = {e["vaddr"] for e in exports_promoted}
    domain_sync_deltas: dict[str, dict[str, int]] = {}
    domain_sync_spec_added = 0
    for sp in sorted(SHARDS_DIR.glob("*.json")):
        sd = json.loads(sp.read_text(encoding="utf-8"))
        if sd.get("domain") == "M9R":
            continue
        for ex in sd.get("exports", []):
            if ex["vaddr"] in exp_vas_prom and ex.get("state") == "DECOMPILED":
                ex["state"] = "SPEC_READY"
        delta = sync_domain_function_counts_from_exports(sd)
        if delta and any(v != 0 for v in delta.values()):
            domain_sync_deltas[sd["domain"]] = delta
            domain_sync_spec_added += delta["spec_ready"]

    summary: dict[str, Any] = {
        "evidence": EVIDENCE,
        "library": LIBRARY,
        "image_sha256": mpr_sha,
        "im_maps_sha256": qprom.sha256_file(snap_dir / "im_maps.txt"),
        "libmpr_rw_live_sha256": qprom.sha256_file(snap_dir / "libmpr_rw_live.bin"),
        "libmpr_bss_live_sha256": qprom.sha256_file(snap_dir / "libmpr_bss_live.bin"),
        "im_heap_live_sha256": qprom.sha256_file(snap_dir / "im_heap_live.bin"),
        "im_extra_pages_sha256": qprom.sha256_file(snap_dir / "im_extra_pages.bin"),
        "total_functions_cfg": len(static_funcs),
        "real_vtables_discovered": total_vtables,
        "virtual_methods_mapped": len(method_to_vt),
        "classes_mapped_to_vtables": len(class_to_vt),
        "console_warmup": warmup_status,
        "candidates_tested": len(candidate_vas),
        "exports_promoted_spec_ready": len(exports_promoted),
        "m9r_decompiled_to_spec_ready": m9r_d_to_s,
        "m9r_located_to_spec_ready": m9r_l_to_s,
        "m9r_total_spec_ready_promoted": m9r_d_to_s + m9r_l_to_s,
        "m9r_located_to_decompiled": m9r_l_to_d,
        "domain_sync_spec_ready_added": domain_sync_spec_added,
        "domain_sync_deltas": domain_sync_deltas,
        "proof_class_breakdown": dict(sorted(proof_counts.items())),
    }

    if write_outputs:
        parts: list[dict[str, Any]] = []
        cur_lines: list[str] = []
        cur_bytes = 0
        part_idx = 1

        def flush_part() -> None:
            nonlocal cur_lines, cur_bytes, part_idx
            if not cur_lines:
                return
            fname = f"{VTABLE_PART_PREFIX}{part_idx:02d}.jsonl"
            raw = ("\n".join(cur_lines) + "\n").encode("utf-8")
            (MAP_DIR / fname).write_bytes(raw)
            parts.append({
                "file": fname,
                "rows": len(cur_lines),
                "bytes": len(raw),
                "sha256": hashlib.sha256(raw).hexdigest(),
            })
            cur_lines = []
            cur_bytes = 0
            part_idx += 1

        for old_p in MAP_DIR.glob(f"{VTABLE_PART_PREFIX}*.jsonl"):
            old_p.unlink()

        for row in m9r_rows:
            ln = json.dumps(row, separators=(",", ":"))
            if cur_bytes + len(ln) + 1 > MAX_PART_BYTES and cur_lines:
                flush_part()
            cur_lines.append(ln)
            cur_bytes += len(ln) + 1
        flush_part()

        vt_index = {
            **summary,
            "profiles": list(PROFILES_V2),
            "columns": ["va", "state", "proof_class", "size", "insns", "mode", "callees_sample", "body_sha256", "outcomes"],
            "parts": parts,
        }
        (MAP_DIR / VTABLE_INDEX_NAME).write_text(json.dumps(vt_index, indent=2) + "\n", encoding="utf-8", newline="\n")

        # Update ONLY `exports` and `functions` in docs/libmpr-map/shards/*.json
        # (never touch abi_items, tags, or imports!)
        for sp in sorted(SHARDS_DIR.glob("*.json")):
            sd = json.loads(sp.read_text(encoding="utf-8"))
            changed = False
            for ex in sd.get("exports", []):
                if ex["vaddr"] in exp_vas_prom and ex.get("state") == "DECOMPILED":
                    ex["state"] = "SPEC_READY"
                    ex.setdefault("evidence", [])
                    if EVIDENCE not in ex["evidence"]:
                        ex["evidence"].append(EVIDENCE)
                    changed = True
            if sd.get("domain") == "M9R":
                fblock = sd["functions"]
                fblock["located"] = int(fblock["located"]) - (m9r_l_to_s + m9r_l_to_d)
                fblock["decompiled"] = int(fblock["decompiled"]) - m9r_d_to_s + m9r_l_to_d
                fblock["spec_ready"] = int(fblock["spec_ready"]) + (m9r_d_to_s + m9r_l_to_s)
                changed = True
            else:
                delta = sync_domain_function_counts_from_exports(sd)
                if delta and any(v != 0 for v in delta.values()):
                    changed = True
            if changed:
                sp.write_text(json.dumps(sd, indent=2) + "\n", encoding="utf-8", newline="\n")

        receipt = {
            **summary,
            "exports_promoted": exports_promoted,
            "ledger_index": VTABLE_INDEX_NAME,
            "ledger_parts": parts,
        }
        DEFAULT_RECEIPT_PATH.parent.mkdir(parents=True, exist_ok=True)
        DEFAULT_RECEIPT_PATH.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8", newline="\n")

    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="E9661 recursive-descent CFG + 2-level vtable promoter")
    parser.add_argument("--tree", type=Path, default=None, help="Path to 0700_part_image/dev")
    parser.add_argument("--snapshot-dir", type=Path, default=None, help="Path to im_snapshot dir")
    parser.add_argument("--jobs", type=int, default=8, help="Worker process count")
    parser.add_argument("--limit", type=int, default=None, help="Optional limit for smoke runs")
    parser.add_argument("--dry-run", action="store_true", help="Do not write ledgers, shards, or receipt")
    args = parser.parse_args(argv)
    summary = run_promotion(
        tree=args.tree,
        snapshot_dir=args.snapshot_dir,
        jobs=args.jobs,
        limit=args.limit,
        write_outputs=not args.dry_run,
    )
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
