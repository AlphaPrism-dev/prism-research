#!/usr/bin/env python3
"""E2400002 (Wave 5): Live im.elf snapshot vtable/container/callback replay + parallel
recursive-descent CFG + strict bottom-up Tarjan SCC closure for libObj.so exports and
.ARM.exidx functions.

Strictly fail-closed under E0886/E9892/E2400002:
  - Zero fabricated returns for libObj.so code; zero faking of threads/locks/files/sockets.
  - Unconditionally rejects U (unbound import), V (ABI violation), S (disallowed SVC/ioctl),
    NULL-guard-only baselines (profile indices 0..2), and POSIX_IO_BLOCKED_PLT on BOTH
    LIVE_VTABLE_OBJ_REPLAY and REC_DAG_CLOSED_OBJ.
  - Handles Linux SYS_write (r7=4) ONLY for stdout/stderr (fd in (1, 2), bounded <= 4096 B,
    valid readable guest buffer) so UXEngine stderr diagnostic logs do not falsely abort
    clean functions; all other fds (fd == 0 or fd >= 3) fail closed as S.
  - Recomputes O1A..O9R shard function counts via exact VA-by-VA union across all ledgers
    and exports with zero overcounts.
  - Updates ONLY `exports` and `functions` in docs/libobj-map/shards/*.json (never
    `abi_items`, `tags`, or `imports`).
"""
from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import hashlib
import json
from pathlib import Path
import struct
import sys
from typing import Any

from elftools.elf.elffile import ELFFile
from unicorn import UcError, arm_const

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.research import elf_linked_specs as linked
from tools.research import libmpr_image as img_scan
from tools.research import libmpr_qemu_ipc_trace as ipc_mod
from tools.research import libmpr_qemu_live_promote as qprom
from tools.research import libmpr_symbolic_dag as dag
from tools.research import libmpr_vtable_cfg_promote as vprom

EVIDENCE = "E2400002"
LIBRARY = "libobj"
IMAGE_NAME = "libObj.so"
MAP_DIR = ROOT / "docs" / "libobj-map"
SHARDS_DIR = MAP_DIR / "shards"
WAVE5_INDEX_NAME = "linked-internal-wave5-index.json"
WAVE5_PART_PREFIX = "linked-internal-wave5-"
MAX_PART_BYTES = 1_350_000
DEFAULT_RECEIPT_PATH = ROOT / "artifacts" / "analysis" / "libobj" / "wave5_promote_receipt.json"
RUN_BUDGET_OBJ = 100_000

# Real unmodified libObj.so .rel.dyn vtables (verified via scan_real_vtables_and_classes)
VT_PRIM_VA = 0x012FED10   # 256-slot real .rel.dyn vtable
VT_SEC_VA = 0x00F070F0    # 113-slot real .rel.dyn vtable
VT_TER_VA = 0x0134B9A0    # 108-slot real .rel.dyn vtable
VT_QAT_VA = 0x00F0D180    # 90-slot real .rel.dyn vtable
# Real unmodified libObj.so Thumb leaf (`movs r0, #0; bx lr`, bytes 00 20 70 47)
NOOP_CALLBACK_REL_VA = 0x00E38C48
# Real unmodified libObj.so subsystem initializer (`ux::wgtlay::WidgetLayouter::sys_initialize`)
WIDGET_LAYOUTER_SYS_INIT_VA = 0x005CB700

STATE_RANK = {"UNMAPPED": 0, "LOCATED": 1, "DECOMPILED": 2, "SPEC_READY": 3}
SHORT_TO_FULL = {"U": "UNMAPPED", "L": "LOCATED", "D": "DECOMPILED", "S": "SPEC_READY"}
FULL_TO_SHORT = {v: k for k, v in SHORT_TO_FULL.items()}

PROFILES_OBJ = (
    # Baselines (indices 0..2 — strictly excluded from nontrivial_r)
    "args-zero",
    "this-obj-zero",
    "obj-zero",
    # Empty std::list / intrusive ring sentinels (node->next == &node)
    "self-all",
    "vt-self-prim",
    "vt-self-sec-n1",
    # Zero-member real vtable profiles (empty std::map / std::vector / count=0)
    "vt-zero-prim",
    "vt-zero-sec-n1",
    "vt-zero-cls-e1",
    # 1-level acyclic split-vtable profiles
    "1lvl-cls-ptrs",
    "1lvl-sec-n16",
    # 2-level acyclic real-vtable profiles
    "2lvl-cls-ptrs",
    "2lvl-cls-n4",
    "2lvl-ter",
    # Real libObj.so noop callback pointer profiles
    "vt-cb-2lvl",
    "vt-cb-both",
)

HOOKED_LIBC = {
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


class LiveSnapshotMachineLibObj(vprom.LiveSnapshotMachineV2):
    """Full 55-DSO live im.elf snapshot engine configured for libObj.so at its live base
    (0x0598c000), with VFP CP10/CP11 enabled, fail-closed SHN_UNDEF -> unbound trapping
    for libObj.so, bounded stdout/stderr-only SYS_write sink, unmodified .init_array +
    WidgetLayouter::sys_initialize warmup, and real libObj.so vtable/container/callback arenas."""

    def __init__(
        self,
        fw_dev_dir: Path,
        snapshot_dir: Path,
        init_array_ctors: list[int] | None = None,
    ) -> None:
        self._obj_init_ctors = list(init_array_ctors) if init_array_ctors else []
        self.stderr_write_count = 0
        super().__init__(fw_dev_dir, snapshot_dir, [])
        # Enable VFP CP10/CP11 so unmodified ARMv7 VFP code in libObj.so executes cleanly
        cpacr = self.uc.reg_read(arm_const.UC_ARM_REG_C1_C0_2)
        self.uc.reg_write(arm_const.UC_ARM_REG_C1_C0_2, cpacr | 0x00F00000)
        self.uc.reg_write(arm_const.UC_ARM_REG_FPEXC, 0x40000000)

        self.obj_base = self.so_bases[IMAGE_NAME]
        self.obj_path = self.lib_dir / IMAGE_NAME
        self._patch_libobj_unbound()

        # Redirect target execution base from libmpr.so to libObj.so
        self.mpr_base = self.obj_base
        self._capture_baseline_pages()

        ia_ok, ia_fail = (0, 0)
        if self._obj_init_ctors:
            ia_ok, ia_fail = self._warmup_constream_singletons(self._obj_init_ctors)
        sys_ok, sys_fail = self._warmup_constream_singletons([WIDGET_LAYOUTER_SYS_INIT_VA])
        self.warmup_status["libobj_base"] = f"0x{self.obj_base:08x}"
        self.warmup_status["libobj_init_array_total"] = len(self._obj_init_ctors)
        self.warmup_status["libobj_init_array_ok"] = ia_ok
        self.warmup_status["libobj_init_array_failed"] = ia_fail
        self.warmup_status["libobj_widget_layouter_sys_init_ok"] = sys_ok
        self.warmup_status["libobj_widget_layouter_sys_init_failed"] = sys_fail
        self._prepare_obj_blobs()

    def _patch_libobj_unbound(self) -> None:
        """Route any unresolved SHN_UNDEF relocation in libObj.so to fail-closed UNBOUND_BASE."""
        unb_idx = len(self._unbound_stubs)
        with self.obj_path.open("rb") as f:
            elf = ELFFile(f)
            ds = elf.get_section_by_name(".dynsym")
            if not ds:
                return
            for sec_name in (".rel.plt", ".rel.dyn"):
                rel_sec = elf.get_section_by_name(sec_name)
                if not rel_sec:
                    continue
                for rel in rel_sec.iter_relocations():
                    if (rel["r_info"] & 0xFF) not in (2, 21, 22):
                        continue
                    sym = ds.get_symbol(rel["r_info_sym"])
                    nm = sym.name
                    if not nm or nm in HOOKED_LIBC or nm in self._global_exports:
                        continue
                    if sym["st_shndx"] == "SHN_UNDEF":
                        addr = vprom.UNBOUND_BASE + unb_idx * 4
                        unb_idx += 1
                        self._unbound_stubs.add(addr)
                        self.uc.mem_write(self.obj_base + rel["r_offset"], struct.pack("<I", addr))

    def _on_intr(self, uc: Any, intno: int, user: Any) -> None:
        if intno == 2:
            r7 = uc.reg_read(arm_const.UC_ARM_REG_R7)
            if r7 == 4:
                # Linux SYS_write: allow ONLY stdout/stderr (fd 1/2) diagnostic logging
                # with valid readable guest buffer <= 4096 B; reject all other fds as S.
                fd = uc.reg_read(arm_const.UC_ARM_REG_R0)
                buf_ptr = uc.reg_read(arm_const.UC_ARM_REG_R1)
                count = uc.reg_read(arm_const.UC_ARM_REG_R2)
                if fd in (1, 2) and buf_ptr != 0 and 0 <= count <= 4096:
                    try:
                        if count > 0:
                            uc.mem_read(buf_ptr, count)
                        self.stderr_write_count += 1
                        uc.reg_write(arm_const.UC_ARM_REG_R0, count)
                        return
                    except UcError:
                        self.stop_reason = "F"
                        uc.emu_stop()
                        return
                self.stop_reason = "S"
                uc.emu_stop()
                return
        super()._on_intr(uc, intno, user)

    def _build_self_ptr_blob(self, vt_rel: int | None) -> bytes:
        buf = bytearray(vprom.ARENA_SIZE)
        for i in range(vprom.NUM_OBJS_V2):
            off = i * vprom.OBJ_SIZE_V2
            base_addr = vprom.ARENA_BASE + off
            for w in range(0, vprom.OBJ_SIZE_V2, 4):
                struct.pack_into("<I", buf, off + w, base_addr + w)
            if vt_rel is not None:
                struct.pack_into("<I", buf, off, (self.obj_base + vt_rel) & 0xFFFFFFFF)
        return bytes(buf)

    def _build_vtz_blob(self, vt_rel: int) -> bytes:
        buf = bytearray(vprom.ARENA_SIZE)
        vt = (self.obj_base + vt_rel) & 0xFFFFFFFF
        for i in range(vprom.NUM_OBJS_V2):
            struct.pack_into("<I", buf, i * vprom.OBJ_SIZE_V2, vt)
        return bytes(buf)

    def _build_acyc_blob(self, vt0_rel: int, vt1_rel: int, depth: int) -> bytes:
        buf = bytearray(vprom.ARENA_SIZE)
        vt0 = (self.obj_base + vt0_rel) & 0xFFFFFFFF
        vt1 = (self.obj_base + vt1_rel) & 0xFFFFFFFF
        for i in range(vprom.NUM_OBJS_V2):
            off = i * vprom.OBJ_SIZE_V2
            struct.pack_into("<I", buf, off, vt0 if i == 0 else vt1)
            if i < depth:
                nxt = vprom.ARENA_BASE + (i + 1) * vprom.OBJ_SIZE_V2
                buf[off + 4 : off + vprom.OBJ_SIZE_V2] = struct.pack("<I", nxt) * ((vprom.OBJ_SIZE_V2 - 4) // 4)
        return bytes(buf)

    def _build_vt_cb_blob(self, vt0_rel: int, vt1_rel: int, *, cb_on_0: bool) -> bytes:
        buf = bytearray(vprom.ARENA_SIZE)
        noop_live = (self.obj_base + NOOP_CALLBACK_REL_VA + 1) & 0xFFFFFFFF
        fill_cb = struct.pack("<I", noop_live)
        a1 = vprom.ARENA_BASE + vprom.OBJ_SIZE_V2
        vt0 = (self.obj_base + vt0_rel) & 0xFFFFFFFF
        vt1 = (self.obj_base + vt1_rel) & 0xFFFFFFFF
        struct.pack_into("<I", buf, 0, vt0)
        buf[4 : vprom.OBJ_SIZE_V2] = (fill_cb if cb_on_0 else struct.pack("<I", a1)) * (
            (vprom.OBJ_SIZE_V2 - 4) // 4
        )
        for i in range(1, vprom.NUM_OBJS_V2):
            off = i * vprom.OBJ_SIZE_V2
            struct.pack_into("<I", buf, off, vt1)
            if i <= 2:
                buf[off + 4 : off + vprom.OBJ_SIZE_V2] = fill_cb * ((vprom.OBJ_SIZE_V2 - 4) // 4)
        return bytes(buf)

    def _prepare_obj_blobs(self) -> None:
        self._wide_stack_ptr_args = struct.pack("<16I", *([vprom.ARENA_BASE + 4 * vprom.OBJ_SIZE_V2] * 16))
        self._self_all_blob = self._build_self_ptr_blob(None)
        self._vt_self_prim_blob = self._build_self_ptr_blob(VT_PRIM_VA)
        self._vt_self_sec_blob = self._build_self_ptr_blob(VT_SEC_VA)
        self._vtz_prim_blob = self._build_vtz_blob(VT_PRIM_VA)
        self._vtz_sec_blob = self._build_vtz_blob(VT_SEC_VA)
        self._1lvl_prim_blob = self._build_acyc_blob(VT_PRIM_VA, VT_SEC_VA, 1)
        self._1lvl_sec_blob = self._build_acyc_blob(VT_SEC_VA, VT_SEC_VA, 1)
        self._2lvl_prim_blob = self._build_acyc_blob(VT_PRIM_VA, VT_SEC_VA, 2)
        self._2lvl_ter_blob = self._build_acyc_blob(VT_TER_VA, VT_QAT_VA, 2)
        self._vt_cb_2lvl_blob = self._build_vt_cb_blob(VT_PRIM_VA, VT_SEC_VA, cb_on_0=False)
        self._vt_cb_both_blob = self._build_vt_cb_blob(VT_PRIM_VA, VT_SEC_VA, cb_on_0=True)
        self._cls_vtz_cache: dict[int, bytes] = {}
        self._cls_1lvl_cache: dict[int, bytes] = {}
        self._cls_2lvl_cache: dict[int, bytes] = {}

    def _get_cls_blob(self, kind: str, vt_rel: int | None) -> bytes:
        if not vt_rel:
            if kind == "vtz":
                return self._vtz_prim_blob
            return self._1lvl_prim_blob if kind == "1lvl" else self._2lvl_prim_blob
        cache = self._cls_vtz_cache if kind == "vtz" else (
            self._cls_1lvl_cache if kind == "1lvl" else self._cls_2lvl_cache
        )
        blob = cache.get(vt_rel)
        if blob is None:
            if kind == "vtz":
                blob = self._build_vtz_blob(vt_rel)
            elif kind == "1lvl":
                blob = self._build_acyc_blob(vt_rel, VT_SEC_VA, 1)
            else:
                blob = self._build_acyc_blob(vt_rel, VT_SEC_VA, 2)
            if len(cache) < 256:
                cache[vt_rel] = blob
        return blob

    def run_profile_obj(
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

        a0 = vprom.ARENA_BASE
        a1 = a0 + vprom.OBJ_SIZE_V2
        a2 = a0 + 2 * vprom.OBJ_SIZE_V2
        a3 = a0 + 3 * vprom.OBJ_SIZE_V2

        if profile in ("args-zero", "this-obj-zero", "obj-zero"):
            uc.mem_write(a0, self._zero_arena)
        elif profile == "self-all":
            uc.mem_write(a0, self._self_all_blob)
        elif profile == "vt-self-prim":
            uc.mem_write(a0, self._vt_self_prim_blob)
        elif profile == "vt-self-sec-n1":
            uc.mem_write(a0, self._vt_self_sec_blob)
        elif profile == "vt-zero-prim":
            uc.mem_write(a0, self._vtz_prim_blob)
        elif profile == "vt-zero-sec-n1":
            uc.mem_write(a0, self._vtz_sec_blob)
        elif profile == "vt-zero-cls-e1":
            uc.mem_write(a0, self._get_cls_blob("vtz", vtable_va))
        elif profile == "1lvl-cls-ptrs":
            uc.mem_write(a0, self._get_cls_blob("1lvl", vtable_va))
        elif profile == "1lvl-sec-n16":
            uc.mem_write(a0, self._1lvl_sec_blob)
        elif profile in ("2lvl-cls-ptrs", "2lvl-cls-n4"):
            uc.mem_write(a0, self._get_cls_blob("2lvl", vtable_va))
        elif profile == "2lvl-ter":
            uc.mem_write(a0, self._2lvl_ter_blob)
        elif profile == "vt-cb-2lvl":
            uc.mem_write(a0, self._vt_cb_2lvl_blob)
        else:
            uc.mem_write(a0, self._vt_cb_both_blob)

        uc.mem_write(vprom.SCRATCH_BASE, self._zero_scratch)
        uc.mem_write(vprom.STACK_BASE, self._zero_stack)
        uc.mem_write(vprom.TLS_BASE, self._zero_tls)
        uc.mem_write(vprom.TLS_TID_ADDR, struct.pack("<II", 1, 1))

        if profile == "args-zero":
            regs = (0, 0, 0, 0)
            uc.mem_write(vprom.STACK_INIT, self._stack_zero_args)
        elif profile == "this-obj-zero":
            regs = (a0, 0, 0, 0)
            uc.mem_write(vprom.STACK_INIT, self._stack_zero_args)
        elif profile in ("vt-self-sec-n1", "vt-zero-sec-n1"):
            regs = (a0, a1, 1, a2)
            uc.mem_write(vprom.STACK_INIT, self._wide_stack_ptr_args)
        elif profile == "vt-zero-cls-e1":
            regs = (a0, 1, a1, a2)
            uc.mem_write(vprom.STACK_INIT, self._wide_stack_ptr_args)
        elif profile == "1lvl-sec-n16":
            regs = (a0, a1, 16, a2)
            uc.mem_write(vprom.STACK_INIT, self._wide_stack_ptr_args)
        elif profile == "2lvl-cls-n4":
            regs = (a0, a1, 4, a2)
            uc.mem_write(vprom.STACK_INIT, self._wide_stack_ptr_args)
        else:
            regs = (a0, a1, a2, a3)
            uc.mem_write(vprom.STACK_INIT, self._wide_stack_ptr_args)

        code = self._exec_one(va, regs, mode=mode, budget=RUN_BUDGET_OBJ)
        used_svc = bool(self.svc_used)
        hit_unbound = self.unbound_hit

        for page in self.dirty:
            base_bytes = self._baseline_pages.get(page)
            if base_bytes is not None:
                uc.mem_write(page << 12, base_bytes)
        self.dirty.clear()
        return code, used_svc, hit_unbound


_CFG_WORKER: dict[str, Any] = {}
_REPLAY_WORKER: dict[str, Any] = {}


def _init_cfg_worker(fw_dev_str: str, all_vas: list[int], text_end: int) -> None:
    _CFG_WORKER["image"] = linked.LinkedImage(Path(fw_dev_str), IMAGE_NAME)
    _CFG_WORKER["all_vas"] = all_vas
    _CFG_WORKER["text_end"] = text_end


def _run_cfg_batch(indices: tuple[int, int]) -> list[tuple[int, dag.StaticFuncInfo]]:
    image = _CFG_WORKER["image"]
    all_vas = _CFG_WORKER["all_vas"]
    text_end = _CFG_WORKER["text_end"]
    i0, i1 = indices
    n = len(all_vas)
    slice_end = all_vas[i1] if i1 < n else text_end
    res = vprom.disassemble_all_functions_cfg(image, all_vas[i0:i1], slice_end)
    return list(res.items())


def disassemble_all_functions_cfg_parallel(
    fw_dev_dir: Path,
    all_vas: list[int],
    text_end: int,
    jobs: int = 8,
) -> dict[int, dag.StaticFuncInfo]:
    if jobs <= 1 or len(all_vas) < 256:
        image = linked.LinkedImage(fw_dev_dir, IMAGE_NAME)
        return vprom.disassemble_all_functions_cfg(image, all_vas, text_end)
    n = len(all_vas)
    chunk_sz = max(1, (n + jobs * 4 - 1) // (jobs * 4))
    spans = [(i, min(n, i + chunk_sz)) for i in range(0, n, chunk_sz)]
    out: dict[int, dag.StaticFuncInfo] = {}
    with ProcessPoolExecutor(
        max_workers=jobs,
        initializer=_init_cfg_worker,
        initargs=(str(fw_dev_dir), all_vas, text_end),
    ) as pool:
        for batch in pool.map(_run_cfg_batch, spans):
            for va, info in batch:
                out[va] = info
    return out


def _init_replay_worker(tree_str: str, snap_str: str, ia_ctors: list[int]) -> None:
    _REPLAY_WORKER["mach"] = LiveSnapshotMachineLibObj(Path(tree_str), Path(snap_str), ia_ctors)


def _run_replay_batch(batch: list[tuple[int, str, int | None]]) -> list[tuple[int, str, bool, bool]]:
    mach: LiveSnapshotMachineLibObj = _REPLAY_WORKER["mach"]
    results: list[tuple[int, str, bool, bool]] = []
    for va, mode, vt_va in batch:
        codes: list[str] = []
        any_svc = False
        any_unb = False
        for prof in PROFILES_OBJ:
            c, sv, unb = mach.run_profile_obj(va, prof, mode=mode, vtable_va=vt_va)
            codes.append(c)
            any_svc = any_svc or sv
            any_unb = any_unb or unb
        results.append((va, "".join(codes), any_svc, any_unb))
    return results


def classify_libobj_wave5(
    va: int,
    outcomes: str,
    used_svc: bool,
    hit_unbound: bool,
    rec_dag_closed_vas: set[int],
    *,
    has_blocked_plt: bool = False,
    has_valid_cfg: bool = True,
) -> tuple[str, str]:
    """Fail-closed E0886/E2400002 classification: unconditionally rejects POSIX_IO_BLOCKED_PLT,
    U/V/S, and NULL-guard-only baselines (indices 0..2)."""
    if has_blocked_plt or hit_unbound or "U" in outcomes or "V" in outcomes or "S" in outcomes:
        return ("L", "STATIC_CFG_LOCATED") if has_valid_cfg else ("U", "NONE")
    clean = outcomes.count("R")
    nontrivial_r = outcomes[3:].count("R") if len(outcomes) > 3 else 0
    if clean >= 3 and nontrivial_r >= 2:
        return ("S", "LIVE_VTABLE_OBJ_REPLAY")
    if va in rec_dag_closed_vas:
        return ("S", "REC_DAG_CLOSED_OBJ")
    if clean >= 2:
        return ("D", "LIVE_VTABLE_OBJ_PARTIAL")
    return ("L", "STATIC_CFG_LOCATED") if has_valid_cfg else ("U", "NONE")


def _promote_state(table: dict[int, str], va: int, state: str) -> None:
    prev = table.get(va)
    if prev is None or STATE_RANK[state] > STATE_RANK[prev]:
        table[va] = state


def load_all_prior_libobj_va_states(
    map_dir: Path,
    shards_dir: Path,
    *,
    include_wave5: bool = False,
) -> tuple[dict[int, str], dict[int, dict[str, Any]], dict[int, str], dict[str, set[int]]]:
    """Load exact VA-by-VA highest state across all tracked libobj ledgers and shards."""
    va_states: dict[int, str] = {}
    export_records: dict[int, dict[str, Any]] = {}
    export_by_va: dict[int, str] = {}
    non_o9r_vas_by_domain: dict[str, set[int]] = {}

    for sp in sorted(shards_dir.glob("O*.json")):
        sd = json.loads(sp.read_text(encoding="utf-8"))
        dom = sd["domain"]
        if dom != "O9R":
            non_o9r_vas_by_domain[dom] = set()
        for ex in sd.get("exports", []):
            va = int(ex["vaddr"], 16)
            st = ex["state"]
            _promote_state(va_states, va, st)
            export_by_va.setdefault(va, ex["symbol"])
            if va not in export_records or STATE_RANK[st] < STATE_RANK[export_records[va]["state"]]:
                export_records[va] = {
                    "vaddr": ex["vaddr"],
                    "symbol": ex["symbol"],
                    "shard": dom,
                    "shard_file": sp.name,
                    "state": st,
                }
            if dom != "O9R":
                non_o9r_vas_by_domain[dom].add(va)
        for k_hex, info in sd.get("functions", {}).get("states", {}).items():
            va = int(k_hex, 16)
            st = info.get("state")
            if st in STATE_RANK:
                _promote_state(va_states, va, st)

    for jp in sorted(map_dir.glob("*.jsonl")):
        if (not include_wave5) and jp.name.startswith(WAVE5_PART_PREFIX):
            continue
        for idx, line in enumerate(jp.read_text(encoding="utf-8").splitlines()):
            if not line.strip():
                continue
            obj = json.loads(line)
            if isinstance(obj, dict):
                if "schema" in obj and "rows" in obj:
                    continue
                raw_va = obj.get("va") or obj.get("vaddr") or obj.get("address")
                st = obj.get("state")
                if raw_va is None or st not in STATE_RANK:
                    continue
                va = int(raw_va, 16) if isinstance(raw_va, str) else int(raw_va)
                _promote_state(va_states, va, st)
            elif isinstance(obj, list) and len(obj) >= 2:
                if idx == 0 and isinstance(obj[0], str) and not obj[0].startswith("0x"):
                    continue
                raw_va = obj[0]
                va = int(raw_va, 16) if isinstance(raw_va, str) else int(raw_va)
                if jp.name.startswith("entry-witness-located"):
                    _promote_state(va_states, va, "LOCATED")
                else:
                    code = obj[1]
                    st = SHORT_TO_FULL.get(code, code)
                    if st in STATE_RANK:
                        _promote_state(va_states, va, st)

    return va_states, export_records, export_by_va, non_o9r_vas_by_domain


def compute_exact_libobj_shard_counts(
    map_dir: Path,
    shards_dir: Path,
    all_function_vas: set[int],
    *,
    include_wave5: bool = True,
) -> dict[str, dict[str, int]]:
    """Compute exact VA-by-VA function state counts for every libobj domain O1A..O9R."""
    va_states, _exp_rec, _exp_by_va, non_o9r_vas = load_all_prior_libobj_va_states(
        map_dir, shards_dir, include_wave5=include_wave5
    )
    out: dict[str, dict[str, int]] = {}
    used_non_o9r: set[int] = set()
    for dom, vas in sorted(non_o9r_vas.items()):
        used_non_o9r |= vas
        c = Counter(va_states.get(va, "UNMAPPED") for va in vas)
        out[dom] = {
            "total": len(vas),
            "unmapped": c.get("UNMAPPED", 0),
            "located": c.get("LOCATED", 0),
            "decompiled": c.get("DECOMPILED", 0),
            "spec_ready": c.get("SPEC_READY", 0),
        }
    o9r_vas = all_function_vas - used_non_o9r
    c9 = Counter(va_states.get(va, "UNMAPPED") for va in o9r_vas)
    out["O9R"] = {
        "total": len(o9r_vas),
        "unmapped": c9.get("UNMAPPED", 0),
        "located": c9.get("LOCATED", 0),
        "decompiled": c9.get("DECOMPILED", 0),
        "spec_ready": c9.get("SPEC_READY", 0),
    }
    return out


def verify_wave5_ledger(map_dir: Path = MAP_DIR, shards_dir: Path = SHARDS_DIR) -> dict[str, Any]:
    """Fail-closed offline verification of E2400002 Wave 5 ledger, hashes, chunk sizes, and
    strict zero-leak invariants (runs without firmware image in CI)."""
    idx_path = map_dir / WAVE5_INDEX_NAME
    if not idx_path.is_file():
        raise RuntimeError(f"missing Wave 5 index: {idx_path}")
    idx_raw = idx_path.read_bytes()
    if b"\r" in idx_raw:
        raise RuntimeError(f"{idx_path.name}: contains CR bytes (must be LF-only)")
    idx = json.loads(idx_raw.decode("utf-8"))
    parts = idx.get("parts", [])
    if not parts:
        raise RuntimeError("Wave 5 index has zero parts")

    total_rows = 0
    state_counts: Counter[str] = Counter()
    proof_counts: Counter[str] = Counter()
    seen_vas: set[str] = set()

    for part in parts:
        pf = map_dir / part["file"]
        if not pf.is_file():
            raise RuntimeError(f"missing Wave 5 part: {pf}")
        raw = pf.read_bytes()
        if b"\r" in raw:
            raise RuntimeError(f"{pf.name}: contains CR bytes (must be LF-only)")
        if len(raw) >= 1_400_000:
            raise RuntimeError(f"{pf.name}: {len(raw)} bytes >= 1.4 MiB cap")
        if len(raw) != int(part["bytes"]):
            raise RuntimeError(f"{pf.name}: byte count mismatch ({len(raw)} != {part['bytes']})")
        sha = hashlib.sha256(raw).hexdigest()
        if sha != part["sha256"]:
            raise RuntimeError(f"{pf.name}: sha256 mismatch ({sha} != {part['sha256']})")

        lines = [ln for ln in raw.decode("utf-8").splitlines() if ln.strip()]
        if len(lines) != int(part["rows"]):
            raise RuntimeError(f"{pf.name}: row count mismatch ({len(lines)} != {part['rows']})")

        for ln in lines:
            row = json.loads(ln)
            va_hex, st, pcls = row[0], row[1], row[2]
            outs = row[8] if len(row) > 8 else ""
            if va_hex in seen_vas:
                raise RuntimeError(f"duplicate VA {va_hex} in Wave 5 ledger")
            seen_vas.add(va_hex)
            if st == "S":
                if any(ch in outs for ch in ("U", "V", "S")):
                    raise RuntimeError(f"{va_hex}: SPEC_READY row has forbidden U/V/S in outcomes {outs!r}")
                if pcls == "LIVE_VTABLE_OBJ_REPLAY":
                    if outs.count("R") < 3 or outs[3:].count("R") < 2:
                        raise RuntimeError(f"{va_hex}: NULL-guard-only leak in outcomes {outs!r}")
            state_counts[st] += 1
            proof_counts[pcls] += 1
            total_rows += 1

    # Verify shard function totals match denominators.json and O1A..O2F export VA parity
    denom = json.loads((map_dir / "denominators.json").read_text(encoding="utf-8"))
    for sp in sorted(shards_dir.glob("O*.json")):
        sraw = sp.read_bytes()
        if b"\r" in sraw:
            raise RuntimeError(f"{sp.name}: contains CR bytes (must be LF-only)")
        sd = json.loads(sraw.decode("utf-8"))
        dom = sd["domain"]
        fb = sd["functions"]
        fsum = fb["unmapped"] + fb["located"] + fb["decompiled"] + fb["spec_ready"]
        if fsum != int(fb["total"]) or fsum != int(denom["domains"][dom]["functions"]):
            raise RuntimeError(f"{dom}: function sum mismatch ({fsum} != {denom['domains'][dom]['functions']})")
        if dom != "O9R":
            by_va: dict[str, str] = {}
            for ex in sd.get("exports", []):
                v = ex["vaddr"]
                s = ex["state"]
                if v not in by_va or STATE_RANK[s] > STATE_RANK[by_va[v]]:
                    by_va[v] = s
            c = Counter(by_va.values())
            for fld, st_name in (
                ("unmapped", "UNMAPPED"),
                ("located", "LOCATED"),
                ("decompiled", "DECOMPILED"),
                ("spec_ready", "SPEC_READY"),
            ):
                if int(fb[fld]) != c.get(st_name, 0):
                    raise RuntimeError(
                        f"{dom}: functions.{fld} ({fb[fld]}) != deduplicated export {st_name} ({c.get(st_name, 0)})"
                    )

    return {
        "status": "ok",
        "parts": len(parts),
        "total_rows": total_rows,
        "states": dict(sorted(state_counts.items())),
        "proof_classes": dict(sorted(proof_counts.items())),
    }


def run_promotion(
    tree: Path | None = None,
    snapshot_dir: Path | None = None,
    jobs: int = 8,
    limit: int | None = None,
    write_outputs: bool = True,
) -> dict[str, Any]:
    fw_dev_dir = (
        tree
        if (tree is not None and tree.exists())
        else (ipc_mod.resolve_firmware_root(ROOT) / "0700_part_image" / "dev")
    )
    snap_dir = vprom.resolve_snapshot_dir(snapshot_dir)
    obj_path = fw_dev_dir / "nflasha15_unpacked" / "lib" / IMAGE_NAME
    obj_data = obj_path.read_bytes()
    obj_sha = hashlib.sha256(obj_data).hexdigest()

    secs = img_scan.parse_sections(obj_data)
    text_sec = secs[".text"]
    text_start, text_end = text_sec.addr, text_sec.addr + text_sec.size
    exidx_vas = img_scan.decode_exidx_functions(obj_data, secs)
    ia_ctors = img_scan.scan_init_array(obj_data, secs)

    prior_va_states, _exp_recs, export_by_va, _non_o9r = load_all_prior_libobj_va_states(
        MAP_DIR, SHARDS_DIR, include_wave5=False
    )
    all_vas_set = set(exidx_vas) | set(export_by_va.keys())
    all_vas = sorted(all_vas_set)

    # Parallel recursive-descent CFG across all 60,213 libObj.so functions
    static_funcs = disassemble_all_functions_cfg_parallel(fw_dev_dir, all_vas, text_end, jobs=jobs)
    sccs = dag.compute_tarjan_sccs(static_funcs)

    image = linked.LinkedImage(fw_dev_dir, IMAGE_NAME)
    method_to_vt, class_to_vt, _ctors, total_vtables = vprom.scan_real_vtables_and_classes(
        obj_path, image, text_start, text_end, export_by_va
    )

    mach = LiveSnapshotMachineLibObj(fw_dev_dir, snap_dir, ia_ctors)
    warmup_status = mach.warmup_status

    prior_spec_ready = {va for va, st in prior_va_states.items() if st == "SPEC_READY"}
    candidate_vas = sorted(all_vas_set - prior_spec_ready)
    if limit is not None:
        candidate_vas = candidate_vas[:limit]

    work_items: list[tuple[int, str, int | None]] = []
    for va in candidate_vas:
        info = static_funcs.get(va)
        mode = info.mode if info else "T"
        vt_va = method_to_vt.get(va)
        sym = export_by_va.get(va)
        if vt_va is None and sym:
            cls = dag.parse_cpp_class_name(sym)
            if cls:
                vt_va = class_to_vt.get(cls)
        work_items.append((va, mode, vt_va))

    results: dict[int, tuple[str, bool, bool]] = {}
    if jobs <= 1 or len(work_items) < 64:
        for va, mode, vt_va in work_items:
            codes: list[str] = []
            any_svc = False
            any_unb = False
            for prof in PROFILES_OBJ:
                c, sv, unb = mach.run_profile_obj(va, prof, mode=mode, vtable_va=vt_va)
                codes.append(c)
                any_svc = any_svc or sv
                any_unb = any_unb or unb
            results[va] = ("".join(codes), any_svc, any_unb)
    else:
        chunk_sz = max(1, (len(work_items) + jobs * 6 - 1) // (jobs * 6))
        batches = [work_items[i : i + chunk_sz] for i in range(0, len(work_items), chunk_sz)]
        with ProcessPoolExecutor(
            max_workers=jobs,
            initializer=_init_replay_worker,
            initargs=(str(fw_dev_dir), str(snap_dir), ia_ctors),
        ) as pool:
            for batch_res in pool.map(_run_replay_batch, batches):
                for va, outs, any_svc, any_unb in batch_res:
                    results[va] = (outs, any_svc, any_unb)

    live_spec_vas: set[int] = set()
    blocked_vas: set[int] = {
        va for va, info in static_funcs.items() if vprom.has_blocked_posix_io_plt(info.callees_plt)
    }
    for va, (outs, _sv, hit_unb) in results.items():
        if va in blocked_vas or hit_unb or "U" in outs or "V" in outs or "S" in outs:
            blocked_vas.add(va)
            continue
        clean = outs.count("R")
        nontrivial_r = outs[3:].count("R") if len(outs) > 3 else 0
        if clean >= 3 and nontrivial_r >= 2:
            live_spec_vas.add(va)

    seed_spec_ready = set(prior_spec_ready) | live_spec_vas
    rec_dag_closed_vas = qprom.compute_live_dag_closure(static_funcs, sccs, seed_spec_ready, blocked_vas)

    ledger_rows: list[list[Any]] = []
    va_new_state: dict[int, tuple[str, str, str]] = {}
    proof_counts: Counter[str] = Counter()
    transitions: Counter[str] = Counter()

    for va in candidate_vas:
        outs, any_svc, any_unb = results[va]
        info = static_funcs.get(va)
        has_blk_plt = vprom.has_blocked_posix_io_plt(info.callees_plt) if info else False
        has_cfg = info is not None and info.insns > 0
        new_short, proof_cls = classify_libobj_wave5(
            va,
            outs,
            any_svc,
            any_unb,
            rec_dag_closed_vas,
            has_blocked_plt=has_blk_plt,
            has_valid_cfg=has_cfg,
        )
        new_full = SHORT_TO_FULL[new_short]
        prev_full = prior_va_states.get(va, "UNMAPPED")
        if STATE_RANK[new_full] > STATE_RANK[prev_full]:
            va_new_state[va] = (new_full, proof_cls, outs)
            proof_counts[proof_cls] += 1
            transitions[f"{prev_full}->{new_full}"] += 1
            ledger_rows.append([
                f"0x{va:08x}",
                new_short,
                proof_cls,
                info.size if info else 0,
                info.insns if info else 0,
                info.mode if info else "T",
                list(info.callees_internal[:16]) if info else [],
                info.body_sha256 if info else "",
                outs,
            ])

    # Track export promotions across all O1A..O9R shards
    exports_promoted: list[dict[str, Any]] = []
    export_transitions: Counter[str] = Counter()
    for sp in sorted(SHARDS_DIR.glob("O*.json")):
        sd = json.loads(sp.read_text(encoding="utf-8"))
        for ex in sd.get("exports", []):
            va = int(ex["vaddr"], 16)
            upd = va_new_state.get(va)
            if upd is None:
                continue
            new_full, proof_cls, outs = upd
            prev_st = ex["state"]
            if STATE_RANK[new_full] > STATE_RANK[prev_st]:
                export_transitions[f"{prev_st}->{new_full}"] += 1
                exports_promoted.append({
                    "vaddr": ex["vaddr"],
                    "symbol": ex["symbol"],
                    "shard": sd["domain"],
                    "shard_file": sp.name,
                    "from_state": prev_st,
                    "to_state": new_full,
                    "proof_class": proof_cls,
                    "outcomes": outs,
                })

    summary: dict[str, Any] = {
        "evidence": EVIDENCE,
        "library": LIBRARY,
        "image_sha256": obj_sha,
        "im_maps_sha256": qprom.sha256_file(snap_dir / "im_maps.txt"),
        "im_heap_live_sha256": qprom.sha256_file(snap_dir / "im_heap_live.bin"),
        "im_extra_pages_sha256": qprom.sha256_file(snap_dir / "im_extra_pages.bin"),
        "total_functions_cfg": len(static_funcs),
        "total_sccs": len(sccs),
        "real_vtables_discovered": total_vtables,
        "warmup": warmup_status,
        "candidates_tested": len(candidate_vas),
        "live_spec_ready_seeds": len(live_spec_vas),
        "rec_dag_closed_total": len(rec_dag_closed_vas),
        "blocked_posix_or_uvs": len(blocked_vas),
        "ledger_rows_written": len(ledger_rows),
        "function_transitions": dict(sorted(transitions.items())),
        "export_transitions": dict(sorted(export_transitions.items())),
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
            fname = f"{WAVE5_PART_PREFIX}{part_idx:02d}.jsonl"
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

        for old_p in MAP_DIR.glob(f"{WAVE5_PART_PREFIX}*.jsonl"):
            old_p.unlink()

        for row in ledger_rows:
            ln = json.dumps(row, separators=(",", ":"))
            if cur_bytes + len(ln) + 1 > MAX_PART_BYTES and cur_lines:
                flush_part()
            cur_lines.append(ln)
            cur_bytes += len(ln) + 1
        flush_part()

        w5_index = {
            **summary,
            "profiles": list(PROFILES_OBJ),
            "columns": ["va", "state", "proof_class", "size", "insns", "mode", "callees_sample", "body_sha256", "outcomes"],
            "parts": parts,
        }
        (MAP_DIR / WAVE5_INDEX_NAME).write_text(
            json.dumps(w5_index, indent=2) + "\n", encoding="utf-8", newline="\n"
        )

        # Pass 1: Update ONLY `exports` states/evidence in docs/libobj-map/shards/O*.json
        for sp in sorted(SHARDS_DIR.glob("O*.json")):
            sd = json.loads(sp.read_text(encoding="utf-8"))
            for ex in sd.get("exports", []):
                va = int(ex["vaddr"], 16)
                upd = va_new_state.get(va)
                if upd is None:
                    continue
                new_full = upd[0]
                if STATE_RANK[new_full] > STATE_RANK[ex["state"]]:
                    ex["state"] = new_full
                    ex.setdefault("evidence", [])
                    if EVIDENCE not in ex["evidence"]:
                        ex["evidence"].append(EVIDENCE)
            sp.write_text(json.dumps(sd, indent=2) + "\n", encoding="utf-8", newline="\n")

        # Pass 2: Recompute exact VA-by-VA `functions` counts across O1A..O9R (touching ONLY `functions`)
        exact_counts = compute_exact_libobj_shard_counts(MAP_DIR, SHARDS_DIR, all_vas_set, include_wave5=True)
        for sp in sorted(SHARDS_DIR.glob("O*.json")):
            sd = json.loads(sp.read_text(encoding="utf-8"))
            dom = sd["domain"]
            ec = exact_counts[dom]
            if ec["total"] != int(sd["functions"]["total"]):
                raise RuntimeError(f"{dom}: exact total {ec['total']} != shard total {sd['functions']['total']}")
            for fld in ("unmapped", "located", "decompiled", "spec_ready"):
                sd["functions"][fld] = ec[fld]
            sp.write_text(json.dumps(sd, indent=2) + "\n", encoding="utf-8", newline="\n")

        summary["exact_shard_function_counts"] = exact_counts
        receipt = {
            **summary,
            "exports_promoted_count": len(exports_promoted),
            "exports_promoted_sample": exports_promoted[:200],
            "ledger_index": WAVE5_INDEX_NAME,
            "ledger_parts": parts,
        }
        DEFAULT_RECEIPT_PATH.parent.mkdir(parents=True, exist_ok=True)
        DEFAULT_RECEIPT_PATH.write_text(
            json.dumps(receipt, indent=2) + "\n", encoding="utf-8", newline="\n"
        )

    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="E2400002 Wave 5 libObj.so functions/exports promoter")
    parser.add_argument("--tree", type=Path, default=None, help="Path to 0700_part_image/dev")
    parser.add_argument("--snapshot-dir", type=Path, default=None, help="Path to im_snapshot dir")
    parser.add_argument("--jobs", type=int, default=8, help="Worker process count")
    parser.add_argument("--limit", type=int, default=None, help="Optional limit for smoke runs")
    parser.add_argument("--dry-run", action="store_true", help="Do not write ledgers, shards, or receipt")
    parser.add_argument("--check", action="store_true", help="Verify existing Wave 5 ledger and shard parity")
    args = parser.parse_args(argv)
    if args.check:
        res = verify_wave5_ledger(MAP_DIR, SHARDS_DIR)
        print(json.dumps(res, indent=2))
        return 0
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
