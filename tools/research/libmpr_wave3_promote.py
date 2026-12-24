#!/usr/bin/env python3
"""E9892 (Wave 3): 3-hop ConStream + .init_array warmup, zero-member & 1-level split-vtable,
small-size/index argument tuples, 3-level Fea-MMgr chains (0x00a5b6a0/0x00a5b898/0x00a5bb18),
2/3-level real mp4lib_io_ops callback tables, and strict Tarjan SCC closure for libmpr.so.

Strictly fail-closed under E0886/E9669/E9892:
  - Zero fabricated returns for libmpr.so code; zero faking of pthread_create/pthread_join/MprEvent::Wait
  - Unconditionally rejects U (unbound import), V (ABI violation), S (disallowed SVC/ioctl),
    NULL-guard-only baselines (indices 0..2), and POSIX_IO_BLOCKED_PLT on BOTH LIVE_VTABLE_V4_REPLAY
    and REC_DAG_CLOSED_V4
  - Recomputes M9R shard function counts using the exact VA-by-VA union across all ledgers and
    upstream overlays (matching tests/test_libmpr_object_replay.py with zero overcounts)
  - Updates ONLY exports and functions in docs/libmpr-map/shards/*.json (never abi_items, tags, imports).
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

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.research import elf_leaf_specs as specs
from tools.research import elf_linked_specs as linked
from tools.research import libmpr_image as img_scan
from tools.research import libmpr_m9r_alternate_flow as alternate_flow
from tools.research import libmpr_m9r_arm_mode as arm_mode
from tools.research import libmpr_m9r_entry_chains as entry_chains
from tools.research import libmpr_m9r_guarded_tables as guarded_tables
from tools.research import libmpr_m9r_pcode as pcode
from tools.research import libmpr_m9r_pcode_continuation as continuation
from tools.research import libmpr_m9r_unwind_entries as unwind_entries
from tools.research import libmpr_m9r_vtable_entries as vtable_entries
from tools.research import libmpr_object_replay as obj_replay
from tools.research import libmpr_qemu_ipc_trace as ipc_mod
from tools.research import libmpr_qemu_live_promote as qprom
from tools.research import libmpr_symbolic_dag as dag
from tools.research import libmpr_vtable_cfg_promote as vprom
from tools.research import libmpr_wave2_promote as w2
from tools.research import libmpr_xavc_record_callback as xavc_cb

EVIDENCE = "E9892"
LIBRARY = "libmpr"
MAP_DIR = ROOT / "docs" / "libmpr-map"
SHARDS_DIR = MAP_DIR / "shards"
WAVE3_INDEX_NAME = "linked-internal-wave3-index.json"
WAVE3_PART_PREFIX = "linked-internal-wave3-"
MAX_PART_BYTES = 1_400_000
DEFAULT_RECEIPT_PATH = ROOT / "artifacts" / "analysis" / "libmpr" / "wave3_promote_receipt.json"
RUN_BUDGET_V4 = 150_000

# Additional real unmodified libmpr.so .rel.dyn vtable (18 slots, slot +0x18 = 0x005dbbd6 returns [this+4])
FEA_INNER_VT_C_VA = 0x00A5BB18
ALT_LARGE_VT_A_VA = 0x00A0C9A0       # 282-slot real .rel.dyn vtable
ALT_LARGE_VT_B_VA = 0x009EFCB0       # 282-slot real .rel.dyn vtable
ALT_LARGE_VT_C_VA = 0x009F0170       # 259-slot real .rel.dyn vtable
ALT_LARGE_VT_D_VA = 0x00B80A80       # 254-slot real .rel.dyn vtable

PROFILES_V4 = (
    # Baselines (indices 0..2 — strictly excluded from nontrivial_r)
    "args-zero",
    "this-obj-zero",
    "obj-zero",
    # Zero-member real vtable profiles (breaks count=0x40240000 billion-iteration loops)
    "vt-zero-prim",
    "vt-zero-sec-n1",
    "vt-zero-sec-n16",
    "vt-zero-cls-e1",
    # 1-level acyclic split-vtable profiles (obj0 -> obj1 leaf with zeroed members)
    "1lvl-cls-ptrs",
    "1lvl-sec-n1",
    "1lvl-sec-n16",
    # Small-length & small-enum acyclic 2-level profiles
    "acyc-cls-n4",
    "acyc-cls-n64",
    "acyc-sec-p1-n1",
    "acyc-sec-e2",
    # 3-level Fea-MMgr real-vtable chains
    "fea-chain-a",
    "fea-chain-b",
    "fea-chain-c",
    "fea-chain-d",
    # 2/3-level real mp4lib_io_ops B (0x007e8bac) callback tables
    "cb-mp4-3lvl",
    "vt-cb-2lvl",
    "vt-cb-both",
    # Additional real 254-282 slot .rel.dyn vtable families (3-level acyclic)
    "alt-vt-a0c9a0",
    "alt-vt-9efcb0",
    "alt-vt-9f0170",
    "alt-vt-b80a80",
)


def find_constream_init_functions_3hop(
    mpr_data: bytes,
    exidx_vas: list[int],
    text_start: int,
    text_end: int,
) -> list[int]:
    """Find 1-hop, 2-hop, AND 3-hop callers of ConStream::ConStream (0x007cb0a4) and
    ConStream::Register (0x007ccf38) so nested derived ConStream singletons warm up natively."""
    hop1 = w2._find_bl_callers(
        mpr_data, exidx_vas, text_start, text_end, {vprom.CONSTREAM_CTOR_VA, vprom.CONSTREAM_REG_VA}
    )
    hop2 = w2._find_bl_callers(mpr_data, exidx_vas, text_start, text_end, hop1)
    hop3 = w2._find_bl_callers(mpr_data, exidx_vas, text_start, text_end, hop2)
    return sorted(hop1 | hop2 | hop3)


class LiveSnapshotMachineV4(w2.LiveSnapshotMachineV3):
    """Wave 3 engine extending LiveSnapshotMachineV3 with 3-hop ConStream warmup,
    zero-member & 1-level split-vtable arenas, small-size/enum tuples, 3rd Fea-MMgr
    chain (0x00a5bb18), and 2/3-level real mp4lib_io_ops callback tables."""

    def __init__(
        self,
        fw_dev_dir: Path,
        snapshot_dir: Path,
        constream_inits: list[int] | None = None,
        init_array_ctors: list[int] | None = None,
    ) -> None:
        super().__init__(fw_dev_dir, snapshot_dir, constream_inits, init_array_ctors)
        self._prepare_v4_blobs()

    def _build_1lvl_split_blob(self, vt0_rel: int, vt1_rel: int) -> bytes:
        buf = bytearray(vprom.ARENA_SIZE)
        vt0 = (self.mpr_base + vt0_rel) & 0xFFFFFFFF
        vt1 = (self.mpr_base + vt1_rel) & 0xFFFFFFFF
        a1 = vprom.ARENA_BASE + vprom.OBJ_SIZE_V2
        struct.pack_into("<I", buf, 0, vt0)
        buf[4 : vprom.OBJ_SIZE_V2] = struct.pack("<I", a1) * ((vprom.OBJ_SIZE_V2 - 4) // 4)
        for i in range(1, vprom.NUM_OBJS_V2):
            struct.pack_into("<I", buf, i * vprom.OBJ_SIZE_V2, vt1)
        return bytes(buf)

    def _build_cb_3lvl_blob(self) -> bytes:
        buf = bytearray(vprom.ARENA_SIZE)
        cb_ptrs = [
            struct.unpack("<I", self.uc.mem_read(self.mpr_base + w2.MP4_CB_TABLE_B_VA + 4 * k, 4))[0]
            for k in range(13)
        ]
        fill_word = struct.pack("<I", cb_ptrs[3])
        vt = (self.mpr_base + vprom.SECONDARY_VTABLE_VA) & 0xFFFFFFFF
        for idx in (0, 1, 2):
            off = idx * vprom.OBJ_SIZE_V2
            for k in range(13):
                struct.pack_into("<I", buf, off + 4 * k, cb_ptrs[k])
            buf[off + 52 : off + vprom.OBJ_SIZE_V2] = fill_word * ((vprom.OBJ_SIZE_V2 - 52) // 4)
        for i in range(3, vprom.NUM_OBJS_V2):
            struct.pack_into("<I", buf, i * vprom.OBJ_SIZE_V2, vt)
        return bytes(buf)

    def _build_vt_cb_2lvl_blob(self, vt0_rel: int, vt1_rel: int, *, cb_on_0: bool = False) -> bytes:
        buf = bytearray(vprom.ARENA_SIZE)
        cb3 = struct.unpack("<I", self.uc.mem_read(self.mpr_base + w2.MP4_CB_TABLE_B_VA + 12, 4))[0]
        fill_word = struct.pack("<I", cb3)
        a1 = vprom.ARENA_BASE + vprom.OBJ_SIZE_V2
        vt0 = (self.mpr_base + vt0_rel) & 0xFFFFFFFF
        vt1 = (self.mpr_base + vt1_rel) & 0xFFFFFFFF
        struct.pack_into("<I", buf, 0, vt0)
        buf[4 : vprom.OBJ_SIZE_V2] = (fill_word if cb_on_0 else struct.pack("<I", a1)) * (
            (vprom.OBJ_SIZE_V2 - 4) // 4
        )
        for i in range(1, vprom.NUM_OBJS_V2):
            off = i * vprom.OBJ_SIZE_V2
            struct.pack_into("<I", buf, off, vt1)
            if i <= 2:
                buf[off + 4 : off + vprom.OBJ_SIZE_V2] = fill_word * ((vprom.OBJ_SIZE_V2 - 4) // 4)
        return bytes(buf)

    def _prepare_v4_blobs(self) -> None:
        self._1lvl_cls_cache: dict[int, bytes] = {}
        self._1lvl_prim_blob = self._build_1lvl_split_blob(vprom.PRIMARY_VTABLE_VA, vprom.SECONDARY_VTABLE_VA)
        self._1lvl_sec_blob = self._build_1lvl_split_blob(vprom.SECONDARY_VTABLE_VA, vprom.SECONDARY_VTABLE_VA)
        self._vtz_prim_blob = self._build_zero_member_vtable_blob(vprom.PRIMARY_VTABLE_VA)
        self._vtz_sec_blob = self._build_zero_member_vtable_blob(vprom.SECONDARY_VTABLE_VA)
        self._fea_chain_c_blob = self._build_fea_mmgr_chain_blob(
            vprom.PRIMARY_VTABLE_VA, FEA_INNER_VT_C_VA, vprom.PRIMARY_VTABLE_VA
        )
        self._cb_3lvl_blob = self._build_cb_3lvl_blob()
        self._vt_cb_2lvl_blob = self._build_vt_cb_2lvl_blob(
            vprom.PRIMARY_VTABLE_VA, vprom.SECONDARY_VTABLE_VA, cb_on_0=False
        )
        self._vt_cb_both_blob = self._build_vt_cb_2lvl_blob(
            vprom.PRIMARY_VTABLE_VA, vprom.SECONDARY_VTABLE_VA, cb_on_0=True
        )
        self._alt_vt_blobs = {
            "alt-vt-a0c9a0": self._build_depth3_vtable_blob(ALT_LARGE_VT_A_VA),
            "alt-vt-9efcb0": self._build_depth3_vtable_blob(ALT_LARGE_VT_B_VA),
            "alt-vt-9f0170": self._build_depth3_vtable_blob(ALT_LARGE_VT_C_VA),
            "alt-vt-b80a80": self._build_depth3_vtable_blob(ALT_LARGE_VT_D_VA),
        }

    def _build_depth3_vtable_blob(self, vt_rel: int) -> bytes:
        buf = bytearray(vprom.ARENA_SIZE)
        vt = (self.mpr_base + vt_rel) & 0xFFFFFFFF
        for i in range(vprom.NUM_OBJS_V2):
            off = i * vprom.OBJ_SIZE_V2
            struct.pack_into("<I", buf, off, vt)
            if i < 3:
                nxt = vprom.ARENA_BASE + (i + 1) * vprom.OBJ_SIZE_V2
                buf[off + 4 : off + vprom.OBJ_SIZE_V2] = (
                    struct.pack("<I", nxt) * ((vprom.OBJ_SIZE_V2 - 4) // 4)
                )
        return bytes(buf)

    def _get_1lvl_cls_blob(self, vtable_rel_va: int | None) -> bytes:
        if not vtable_rel_va:
            return self._1lvl_prim_blob
        cached = self._1lvl_cls_cache.get(vtable_rel_va)
        if cached is not None:
            return cached
        blob = self._build_1lvl_split_blob(vtable_rel_va, vprom.SECONDARY_VTABLE_VA)
        if len(self._1lvl_cls_cache) < 128:
            self._1lvl_cls_cache[vtable_rel_va] = blob
        return blob

    def run_profile_v4(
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
        elif profile == "vt-zero-prim":
            uc.mem_write(a0, self._vtz_prim_blob)
        elif profile in ("vt-zero-sec-n1", "vt-zero-sec-n16"):
            uc.mem_write(a0, self._vtz_sec_blob)
        elif profile == "vt-zero-cls-e1":
            uc.mem_write(a0, self._get_vt_zero_blob(vtable_va))
        elif profile == "1lvl-cls-ptrs":
            uc.mem_write(a0, self._get_1lvl_cls_blob(vtable_va))
        elif profile in ("1lvl-sec-n1", "1lvl-sec-n16"):
            uc.mem_write(a0, self._1lvl_sec_blob)
        elif profile in ("acyc-cls-n4", "acyc-cls-n64"):
            uc.mem_write(a0, self._get_acyc_cls_blob(vtable_va, self._acyc_prim_blob))
        elif profile in ("acyc-sec-p1-n1", "acyc-sec-e2"):
            uc.mem_write(a0, self._acyc_sec_blob)
        elif profile in ("fea-chain-a", "fea-chain-d"):
            uc.mem_write(a0, self._fea_chain_a_blob)
        elif profile == "fea-chain-b":
            uc.mem_write(a0, self._fea_chain_b_blob)
        elif profile == "fea-chain-c":
            uc.mem_write(a0, self._fea_chain_c_blob)
        elif profile == "cb-mp4-3lvl":
            uc.mem_write(a0, self._cb_3lvl_blob)
        elif profile == "vt-cb-2lvl":
            uc.mem_write(a0, self._vt_cb_2lvl_blob)
        elif profile == "vt-cb-both":
            uc.mem_write(a0, self._vt_cb_both_blob)
        else:
            uc.mem_write(a0, self._alt_vt_blobs[profile])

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
        elif profile in ("vt-zero-sec-n1", "1lvl-sec-n1", "acyc-sec-p1-n1", "fea-chain-d"):
            regs = (a0, a1, 1, a2)
            uc.mem_write(vprom.STACK_INIT, self._wide_stack_ptr_args)
        elif profile in ("vt-zero-sec-n16", "1lvl-sec-n16"):
            regs = (a0, a1, 16, a2)
            uc.mem_write(vprom.STACK_INIT, self._wide_stack_ptr_args)
        elif profile == "vt-zero-cls-e1":
            regs = (a0, 1, a1, a2)
            uc.mem_write(vprom.STACK_INIT, self._wide_stack_ptr_args)
        elif profile == "acyc-cls-n4":
            regs = (a0, a1, 4, a2)
            uc.mem_write(vprom.STACK_INIT, self._wide_stack_ptr_args)
        elif profile == "acyc-cls-n64":
            regs = (a0, a1, 64, a2)
            uc.mem_write(vprom.STACK_INIT, self._wide_stack_ptr_args)
        elif profile == "acyc-sec-e2":
            regs = (a0, 2, a1, a2)
            uc.mem_write(vprom.STACK_INIT, self._wide_stack_ptr_args)
        elif profile == "fea-chain-c":
            regs = (a0, a1, 0, a2)
            uc.mem_write(vprom.STACK_INIT, self._wide_stack_ptr_args)
        else:
            regs = (a0, a1, a2, a3)
            uc.mem_write(vprom.STACK_INIT, self._wide_stack_ptr_args)

        code = self._exec_one(va, regs, mode=mode, budget=RUN_BUDGET_V4)
        used_svc = bool(self.svc_used)
        hit_unbound = self.unbound_hit

        for page in self.dirty:
            base_bytes = self._baseline_pages.get(page)
            if base_bytes is not None:
                uc.mem_write(page << 12, base_bytes)
        self.dirty.clear()
        return code, used_svc, hit_unbound


_WORKER_STATE: dict[str, Any] = {}


def _init_worker(tree_str: str, snap_str: str, cs_inits: list[int], ia_ctors: list[int]) -> None:
    _WORKER_STATE["mach"] = LiveSnapshotMachineV4(Path(tree_str), Path(snap_str), cs_inits, ia_ctors)


def _run_batch(batch: list[tuple[int, str, int | None]]) -> list[tuple[int, str, bool, bool]]:
    mach: LiveSnapshotMachineV4 = _WORKER_STATE["mach"]
    results: list[tuple[int, str, bool, bool]] = []
    for va, mode, vt_va in batch:
        codes: list[str] = []
        any_svc = False
        any_unb = False
        for prof in PROFILES_V4:
            c, sv, unb = mach.run_profile_v4(va, prof, mode=mode, vtable_va=vt_va)
            codes.append(c)
            any_svc = any_svc or sv
            any_unb = any_unb or unb
        results.append((va, "".join(codes), any_svc, any_unb))
    return results


def classify_v4_target(
    va: int,
    outcomes: str,
    used_svc: bool,
    hit_unbound: bool,
    rec_dag_closed_vas: set[int],
    has_blocked_plt: bool = False,
) -> tuple[str, str]:
    """Fail-closed E0886/E9892 classification: unconditionally rejects POSIX_IO_BLOCKED_PLT,
    U/V/S, and NULL-guard-only baselines (indices 0..2)."""
    if has_blocked_plt or hit_unbound or "U" in outcomes or "V" in outcomes or "S" in outcomes:
        return ("L", "NONE")
    clean = outcomes.count("R")
    nontrivial_r = outcomes[3:].count("R") if len(outcomes) > 3 else 0
    if clean >= 3 and nontrivial_r >= 2:
        return ("S", "LIVE_VTABLE_V4_REPLAY")
    if va in rec_dag_closed_vas:
        return ("S", "REC_DAG_CLOSED_V4")
    if clean >= 2:
        return ("D", "LIVE_VTABLE_V4_PARTIAL")
    return ("L", "NONE")


def load_post_wave2_states(
    map_dir: Path,
    shards_dir: Path,
) -> tuple[dict[int, dict[str, Any]], dict[int, str], set[int], dict[int, str]]:
    """Load remaining non-SPEC_READY exports, M9R states (D/L), all prior SPEC_READY VAs
    (including E9669 + upstream original-m9r-contracts.jsonl + shard states + xavc_cb), and export_by_va."""
    decompiled_exports, m9r_states, prior_spec_ready, export_by_va = w2.load_post_e9661_states(
        map_dir, shards_dir
    )
    for p in sorted(map_dir.glob("linked-internal-wave2-*.jsonl")):
        for ln in p.read_text(encoding="utf-8").splitlines():
            if not ln.strip():
                continue
            row = json.loads(ln)
            va = int(row[0], 16)
            st = row[1]
            if st == "S":
                prior_spec_ready.add(va)
                m9r_states.pop(va, None)
            elif st == "D" and va in m9r_states:
                m9r_states[va] = "D"

    # Include upstream M9R SPEC_READY contracts, shard states, and xavc callback
    contracts_p = map_dir / "original-m9r-contracts.jsonl"
    if contracts_p.exists():
        for ln in contracts_p.read_text(encoding="utf-8").splitlines():
            if not ln.strip():
                continue
            rec = json.loads(ln)
            if "schema" in rec and "rows" in rec:
                continue
            raw_va = rec.get("vaddr") or rec.get("address") or rec.get("va")
            if raw_va is not None:
                va = int(raw_va, 16) if isinstance(raw_va, str) else int(raw_va)
                prior_spec_ready.add(va)
                m9r_states.pop(va, None)

    m9r_shard = json.loads((shards_dir / "M9R_residue.json").read_text(encoding="utf-8"))
    for k_hex, info in m9r_shard["functions"].get("states", {}).items():
        va = int(k_hex, 16)
        if info.get("state") == "SPEC_READY":
            prior_spec_ready.add(va)
            m9r_states.pop(va, None)
        elif info.get("state") == "DECOMPILED" and va in m9r_states:
            m9r_states[va] = "D"

    cb_p = map_dir / xavc_cb.FUNCTION_GRADE
    if cb_p.exists():
        raw_cb = json.loads(cb_p.read_text(encoding="utf-8"))["address"]
        va = int(raw_cb, 16) if isinstance(raw_cb, str) else int(raw_cb)
        prior_spec_ready.add(va)
        m9r_states.pop(va, None)

    return decompiled_exports, m9r_states, prior_spec_ready, export_by_va


def compute_exact_m9r_function_counts(map_dir: Path, m9r_shard: dict[str, Any]) -> tuple[int, int, int]:
    """Exact VA-by-VA computation of M9R (located, decompiled, spec_ready) matching
    tests/test_libmpr_object_replay.py so zero overcounts can ever occur."""
    _obj_idx, historical_rows = obj_replay.read_ledger(map_dir)
    promoted = pcode.graded_addresses(map_dir, historical_rows)
    additional = continuation.graded_addresses(map_dir, historical_rows, promoted)
    unwind = unwind_entries.graded_addresses(map_dir, historical_rows)
    chains = entry_chains.graded_addresses(map_dir, historical_rows)
    alternate_mode = arm_mode.graded_addresses(map_dir, historical_rows)
    tables = guarded_tables.graded_addresses(map_dir, historical_rows)
    typed = vtable_entries.graded_addresses(map_dir, historical_rows)

    hist_located = {
        (int(r[0], 16) if isinstance(r[0], str) else int(r[0]))
        for r in historical_rows
        if r[1] == "L"
    }
    up_dec = {
        (int(v, 16) if isinstance(v, str) else int(v))
        for v in (
            promoted | additional | unwind | chains | alternate_mode | tables | typed
            | alternate_flow.proven_addresses(map_dir, historical_rows)
        )
    }
    up_spec: set[int] = set()
    contracts_p = map_dir / "original-m9r-contracts.jsonl"
    if contracts_p.exists():
        for ln in contracts_p.read_text(encoding="utf-8").splitlines():
            if not ln.strip():
                continue
            rec = json.loads(ln)
            if "schema" in rec and "rows" in rec:
                continue
            raw_va = rec.get("vaddr") or rec.get("address") or rec.get("va")
            if raw_va is not None:
                up_spec.add(int(raw_va, 16) if isinstance(raw_va, str) else int(raw_va))
    for k_hex, info in m9r_shard["functions"].get("states", {}).items():
        if info.get("state") in ("DECOMPILED", "SPEC_READY"):
            up_spec.add(int(k_hex, 16))

    our_graded: set[int] = set()
    unnamed_spec: set[int] = {
        int(r["va"], 16)
        for r in specs.internal_rows_of(map_dir)
        if r.get("shard") == "M9R" and r.get("state") == "SPEC_READY"
    }
    idx_2751 = json.loads((map_dir / specs.LINKED_INTERNAL_INDEX).read_text(encoding="utf-8"))
    for part in idx_2751["parts"]:
        for ln in (map_dir / part["file"]).read_text(encoding="utf-8").splitlines():
            if ln.strip():
                row = json.loads(ln)
                if row[1] == "S":
                    unnamed_spec.add(int(row[0], 16))

    for idx_name in (
        "linked-internal-deep-index.json",
        "linked-internal-dag-index.json",
        "linked-internal-qemu-index.json",
        "linked-internal-vtable-index.json",
        "linked-internal-wave2-index.json",
        WAVE3_INDEX_NAME,
    ):
        ip = map_dir / idx_name
        if not ip.exists():
            continue
        idoc = json.loads(ip.read_text(encoding="utf-8"))
        for part in idoc.get("parts", []):
            for ln in (map_dir / part["file"]).read_text(encoding="utf-8").splitlines():
                if not ln.strip():
                    continue
                row = json.loads(ln)
                va = int(row[0], 16) if isinstance(row[0], str) else int(row[0])
                if row[1] in ("S", "D"):
                    our_graded.add(va)
                if row[1] == "S":
                    unnamed_spec.add(va)

    unnamed_spec |= up_spec
    cb_p = map_dir / xavc_cb.FUNCTION_GRADE
    if cb_p.exists():
        raw_cb = json.loads(cb_p.read_text(encoding="utf-8"))["address"]
        unnamed_spec.add(int(raw_cb, 16) if isinstance(raw_cb, str) else int(raw_cb))

    base_named_spec = {
        int(ex["vaddr"], 16)
        for ex in m9r_shard.get("exports", [])
        if ex.get("state") == "SPEC_READY" and "E0882" not in ex.get("evidence", [])
    }
    expected_located = len(hist_located - up_dec - up_spec - our_graded)
    expected_spec_ready = len(unnamed_spec) + len(base_named_spec)
    expected_decompiled = int(m9r_shard["functions"]["total"]) - expected_located - expected_spec_ready
    return expected_located, expected_decompiled, expected_spec_ready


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
    mpr_path = fw_dev_dir / "nflasha15_unpacked" / "lib" / "libmpr.so"
    mpr_data = mpr_path.read_bytes()
    mpr_sha = hashlib.sha256(mpr_data).hexdigest()

    secs = img_scan.parse_sections(mpr_data)
    text_sec = secs[".text"]
    text_start, text_end = text_sec.addr, text_sec.addr + text_sec.size
    exidx_vas = img_scan.decode_exidx_functions(mpr_data, secs)
    init_array_ctors = img_scan.scan_init_array(mpr_data, secs)

    decompiled_exports, m9r_states, prior_spec_ready, export_by_va = load_post_wave2_states(
        MAP_DIR, SHARDS_DIR
    )
    all_vas = sorted(set(exidx_vas) | set(export_by_va.keys()))

    image = linked.LinkedImage(fw_dev_dir, "libmpr.so")
    static_funcs = vprom.disassemble_all_functions_cfg(image, all_vas, text_end)
    sccs = dag.compute_tarjan_sccs(static_funcs)
    method_to_vt, class_to_vt, _ctors, total_vtables = vprom.scan_real_vtables_and_classes(
        mpr_path, image, text_start, text_end, export_by_va
    )
    constream_inits = find_constream_init_functions_3hop(mpr_data, exidx_vas, text_start, text_end)

    mach = LiveSnapshotMachineV4(fw_dev_dir, snap_dir, constream_inits, init_array_ctors)
    warmup_status = mach.warmup_status

    candidate_vas = sorted((set(decompiled_exports.keys()) | set(m9r_states.keys())) - prior_spec_ready)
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
            for prof in PROFILES_V4:
                c, sv, unb = mach.run_profile_v4(va, prof, mode=mode, vtable_va=vt_va)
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
            initargs=(str(fw_dev_dir), str(snap_dir), constream_inits, init_array_ctors),
        ) as pool:
            for batch_res in pool.map(_run_batch, batches):
                for va, outs, any_svc, any_unb in batch_res:
                    results[va] = (outs, any_svc, any_unb)

    live_v4_vas: set[int] = set()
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
            live_v4_vas.add(va)

    seed_spec_ready = set(prior_spec_ready) | live_v4_vas
    rec_dag_closed_vas = qprom.compute_live_dag_closure(static_funcs, sccs, seed_spec_ready, blocked_vas)

    exports_promoted: list[dict[str, Any]] = []
    m9r_rows: list[list[Any]] = []
    proof_counts: Counter[str] = Counter()
    m9r_d_to_s = 0
    m9r_l_to_s = 0
    m9r_l_to_d = 0

    for va in candidate_vas:
        outs, any_svc, any_unb = results[va]
        info = static_funcs.get(va)
        has_blk_plt = vprom.has_blocked_posix_io_plt(info.callees_plt) if info else False
        new_state, proof_cls = classify_v4_target(
            va, outs, any_svc, any_unb, rec_dag_closed_vas, has_blocked_plt=has_blk_plt
        )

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
        delta = vprom.sync_domain_function_counts_from_exports(sd)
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
        "warmup": warmup_status,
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
            fname = f"{WAVE3_PART_PREFIX}{part_idx:02d}.jsonl"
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

        for old_p in MAP_DIR.glob(f"{WAVE3_PART_PREFIX}*.jsonl"):
            old_p.unlink()

        for row in m9r_rows:
            ln = json.dumps(row, separators=(",", ":"))
            if cur_bytes + len(ln) + 1 > MAX_PART_BYTES and cur_lines:
                flush_part()
            cur_lines.append(ln)
            cur_bytes += len(ln) + 1
        flush_part()

        w3_index = {
            **summary,
            "profiles": list(PROFILES_V4),
            "columns": ["va", "state", "proof_class", "size", "insns", "mode", "callees_sample", "body_sha256", "outcomes"],
            "parts": parts,
        }
        (MAP_DIR / WAVE3_INDEX_NAME).write_text(json.dumps(w3_index, indent=2) + "\n", encoding="utf-8", newline="\n")

        # Update ONLY `exports` and `functions` in docs/libmpr-map/shards/*.json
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
                loc, dec, spec_r = compute_exact_m9r_function_counts(MAP_DIR, sd)
                sd["functions"]["located"] = loc
                sd["functions"]["decompiled"] = dec
                sd["functions"]["spec_ready"] = spec_r
                changed = True
            else:
                delta = vprom.sync_domain_function_counts_from_exports(sd)
                if delta and any(v != 0 for v in delta.values()):
                    changed = True
            if changed:
                sp.write_text(json.dumps(sd, indent=2) + "\n", encoding="utf-8", newline="\n")

        receipt = {
            **summary,
            "exports_promoted": exports_promoted,
            "ledger_index": WAVE3_INDEX_NAME,
            "ledger_parts": parts,
        }
        DEFAULT_RECEIPT_PATH.parent.mkdir(parents=True, exist_ok=True)
        DEFAULT_RECEIPT_PATH.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8", newline="\n")

    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="E9892 Wave 3 libmpr functions/exports promoter")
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
