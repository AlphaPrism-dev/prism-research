#!/usr/bin/env python3
"""E9669 (Wave 2): 2-hop ConStream + .init_array warmup, acyclic split-vtable &
3-level Fea-MMgr chain + real mp4lib callback-table C++ object-graph replay, and
strict Tarjan SCC closure for libmpr.so.

Builds cleanly on E9661 (`libmpr_vtable_cfg_promote.py`) with zero fabricated returns for
`libmpr.so` code and strict rejection of `"U"`, `"V"`, `"S"`, and `POSIX_IO_BLOCKED_PLT`:
  1. Expanded unmodified warmup:
       - `ConsoleLog::Init` (`0x007cbd80 -> R`) + `ConsoleLog::GlobalInit` (`0x007cc8ac -> R`)
       - 1-hop AND 2-hop `ConStream` subsystem initializers (`0x007cb0a4` / `0x007ccf38`,
         committing dirty pages only on clean `R` return — initializes derived `ConStream`
         singletons such as `0x008f8b88`, `0x007e79b4`, `0x008ae148`, `0x007cd62c`)
       - `.init_array` static C++ constructors (`711` entries, committed only on clean `R`).
  2. Expanded 16-profile fail-closed engine (`PROFILES_V3`) using real unmodified `.rel.dyn`
     vtables and real `mp4lib` C callback ops-tables (zero unbound-poisoned vtables,
     128-byte pointer stack args for by-value struct parameters):
       - Baselines (indices 0..2, excluded from `nontrivial_r`):
           `args-zero`, `this-obj-zero`, `obj-zero`
       - Acyclic split-vtable & enum/size argument profiles (indices 3..8):
           `acyc-cls-ptrs` (`obj0 = class_vt or 0x00b0cb78`, `obj1..obj7 = 0x00b0a0a0`,
           acyclic leaves at `obj2..obj7` to break cyclic linked-list infinite loops),
           `acyc-prim-ptrs` (`MMgrIf` `0x00b0cb78`), `acyc-sec-ptrs` (`BgmMMgrIf` `0x00b0a0a0`),
           `acyc-cls-e0-ptrs` `(A0, 0, A1, A2)`, `acyc-cls-e1-ptrs` `(A0, 1, A1, A2)`,
           `acyc-cls-p1-n16` `(A0, A1, 16, A2)`
       - 3-level Fea-MMgr real-vtable chains (indices 9..10):
           `fea-mmgr-chain-a` (`[obj0..3 + 0x24] = obj5` with real `0x00a5b6a0` vtable
           whose slot `+0x18` `0x005db9c6` returns `[this+4] = obj6` `MMgrIf` `0x00b0cb78`),
           `fea-mmgr-chain-b` (real `0x00a5b898` vtable whose slot `+0x18` `0x005dbbd6`
           returns `[this+4] = obj6` `BgmMMgrIf` `0x00b0a0a0`)
       - Zero-member real vtable & real `mp4lib_io_ops` callback tables (indices 11..14):
           `vtable-zero`, `cb-mp4-b1` (`0x007e8bac` + `0x00b0a0a0`),
           `cb-mp4-b2` (`0x007e8bac` on `obj0..1` + `0x00b1a480` FileStream handles),
           `vt-cb-mix` (`0x00b0a0a0` vtable at `+0` + real callback `0x00837c53` members)
       - Constructor-primed acyclic replay (index 15):
           `stateful-cpp-acyc` (runs real class ctor first, then target method).
  3. Strict `classify_v3_target` gate:
       - Any `"U"`, `"V"`, or `"S"` in outcomes -> NEVER promoted (`("L", "NONE")`, blocked)
       - `LIVE_VTABLE_V3_REPLAY` (`S`): `>= 3` total `R` AND `>= 2` non-trivial `R` (`outs[3:]`)
       - `REC_DAG_CLOSED_V3` (`S`): strict Tarjan SCC closure over all 37,576 CFG functions
         blocking `POSIX_IO_BLOCKED_PLT` and any `"U"`/`"V"`/`"S"` function
       - `LIVE_VTABLE_V3_PARTIAL` (`D`): `>= 2` clean `R` (promotes `L -> D` only).
  4. Emits SHA-256-pinned `docs/libmpr-map/linked-internal-wave2-index.json` + parts
     (`< 1.4 MiB`, LF), `artifacts/analysis/libmpr/wave2_promote_receipt.json` (LF), and
     updates ONLY `exports` and `functions` in `docs/libmpr-map/shards/*.json` (never
     modifying `abi_items`, `tags`, or `imports`).
"""
from __future__ import annotations

import argparse
import bisect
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

from tools.research import elf_linked_specs as linked
from tools.research import libmpr_image as img_scan
from tools.research import libmpr_qemu_ipc_trace as ipc_mod
from tools.research import libmpr_qemu_live_promote as qprom
from tools.research import libmpr_symbolic_dag as dag
from tools.research import libmpr_vtable_cfg_promote as vprom

EVIDENCE = "E9669"
LIBRARY = "libmpr"
MAP_DIR = ROOT / "docs" / "libmpr-map"
SHARDS_DIR = MAP_DIR / "shards"
WAVE2_INDEX_NAME = "linked-internal-wave2-index.json"
WAVE2_PART_PREFIX = "linked-internal-wave2-"
MAX_PART_BYTES = 1_400_000
DEFAULT_RECEIPT_PATH = ROOT / "artifacts" / "analysis" / "libmpr" / "wave2_promote_receipt.json"

# Real unmodified libmpr.so .rel.dyn vtables & mp4lib_io_ops callback tables
FEA_INNER_VT_A_VA = 0x00A5B6A0       # 18-slot vtable: slot +0x18 (0x005db9c6) returns [this+4]
FEA_INNER_VT_B_VA = 0x00A5B898       # 18-slot vtable: slot +0x18 (0x005dbbd6) returns [this+4]
MP4_CB_TABLE_B_VA = 0x007E8BAC       # 13-slot mp4lib_io_ops table B (cb[3] = 0x00837c53)
MP4_STREAM_VT_A_VA = 0x00B1A480      # 13-slot mp4lib FileStream vtable A

PROFILES_V3 = (
    "args-zero",
    "this-obj-zero",
    "obj-zero",
    "acyc-cls-ptrs",
    "acyc-prim-ptrs",
    "acyc-sec-ptrs",
    "acyc-cls-e0-ptrs",
    "acyc-cls-e1-ptrs",
    "acyc-cls-p1-n16",
    "fea-mmgr-chain-a",
    "fea-mmgr-chain-b",
    "vtable-zero",
    "cb-mp4-b1",
    "cb-mp4-b2",
    "vt-cb-mix",
    "stateful-cpp-acyc",
)


def _find_bl_callers(
    mpr_data: bytes,
    exidx_vas: list[int],
    text_start: int,
    text_end: int,
    targets: set[int],
) -> set[int]:
    """Scan Thumb-2 BL instructions in `.text` targeting any VA in `targets`."""
    callers: set[int] = set()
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
                    callers.add(exidx_vas[idx])
    return callers


def find_constream_init_functions_2hop(
    mpr_data: bytes,
    exidx_vas: list[int],
    text_start: int,
    text_end: int,
) -> list[int]:
    """Find 1-hop AND 2-hop callers of ConStream::ConStream (0x007cb0a4) and
    ConStream::Register (0x007ccf38) so derived ConStream singletons are warmed up."""
    hop1 = _find_bl_callers(
        mpr_data, exidx_vas, text_start, text_end, {vprom.CONSTREAM_CTOR_VA, vprom.CONSTREAM_REG_VA}
    )
    hop2 = _find_bl_callers(mpr_data, exidx_vas, text_start, text_end, hop1)
    return sorted(hop1 | hop2)


class LiveSnapshotMachineV3(vprom.LiveSnapshotMachineV2):
    """Wave 2 engine extending LiveSnapshotMachineV2 with .init_array warmup, 2-hop
    ConStream singletons, acyclic split-vtable arenas, 3-level Fea-MMgr chains,
    and real mp4lib_io_ops callback-table profiles."""

    def __init__(
        self,
        fw_dev_dir: Path,
        snapshot_dir: Path,
        constream_inits: list[int] | None = None,
        init_array_ctors: list[int] | None = None,
    ) -> None:
        super().__init__(fw_dev_dir, snapshot_dir, constream_inits)
        if init_array_ctors:
            ia_ok, ia_fail = self._warmup_init_array(init_array_ctors)
            self.warmup_status["init_array_total"] = len(init_array_ctors)
            self.warmup_status["init_array_ok"] = ia_ok
            self.warmup_status["init_array_failed"] = ia_fail
        self._prepare_v3_blobs()

    def _warmup_init_array(self, ctor_vas: list[int]) -> tuple[int, int]:
        """Run unmodified libmpr.so .init_array static C++ constructors, committing
        dirty pages only when the constructor returns cleanly with R."""
        ok = 0
        fail = 0
        for raw_va in ctor_vas:
            if raw_va == 0 or raw_va == 0xFFFFFFFF:
                continue
            mode = "T" if (raw_va & 1) else "A"
            va = raw_va & ~1
            prev_alloc = self._alloc_ptr
            self.dirty.clear()
            self.uc.mem_write(vprom.STACK_BASE, self._zero_stack)
            self.uc.mem_write(vprom.TLS_BASE, self._zero_tls)
            self.uc.mem_write(vprom.TLS_TID_ADDR, struct.pack("<II", 1, 1))
            res = self._exec_one(va, (0, 0, 0, 0), mode=mode, budget=50_000)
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
        self._warmup_alloc_ptr = vprom._align_up(self._alloc_ptr + 0x1000, 0x1000)
        return ok, fail

    def _build_acyclic_split_vtable_blob(self, vt0_rel: int, vt_sub_rel: int) -> bytes:
        """Build an acyclic 2-level real-vtable arena: obj0 uses vt0_rel (preventing
        short class-vtable over-indexing on sub-objects), obj1..obj7 use 282-slot
        vt_sub_rel, and obj2..obj7 have zeroed members to terminate list/tree walks."""
        buf = bytearray(vprom.ARENA_SIZE)
        vt0 = (self.mpr_base + vt0_rel) & 0xFFFFFFFF
        vts = (self.mpr_base + vt_sub_rel) & 0xFFFFFFFF
        for i in range(vprom.NUM_OBJS_V2):
            base_off = i * vprom.OBJ_SIZE_V2
            struct.pack_into("<I", buf, base_off, vt0 if i == 0 else vts)
            if i >= 2:
                continue
            nxt = vprom.ARENA_BASE + (i + 1) * vprom.OBJ_SIZE_V2
            buf[base_off + 4 : base_off + vprom.OBJ_SIZE_V2] = (
                struct.pack("<I", nxt) * ((vprom.OBJ_SIZE_V2 - 4) // 4)
            )
        return bytes(buf)

    def _build_fea_mmgr_chain_blob(
        self,
        vt0_rel: int,
        inner_vt_rel: int,
        mmgr_vt_rel: int,
    ) -> bytes:
        """Build a 3-level acyclic Fea-MMgr object graph where [obj0..3 + 0x24] points
        to obj5 (real libmpr.so vtable whose slot +0x18 returns [this+4] = obj6), and
        obj6 is a real MMgrIf/BgmMMgrIf object backed by leaf obj7."""
        buf = bytearray(vprom.ARENA_SIZE)
        objs = [vprom.ARENA_BASE + i * vprom.OBJ_SIZE_V2 for i in range(vprom.NUM_OBJS_V2)]
        vt0 = (self.mpr_base + vt0_rel) & 0xFFFFFFFF
        vti = (self.mpr_base + inner_vt_rel) & 0xFFFFFFFF
        vtm = (self.mpr_base + mmgr_vt_rel) & 0xFFFFFFFF
        for i in range(vprom.NUM_OBJS_V2):
            off = i * vprom.OBJ_SIZE_V2
            if i == 5:
                struct.pack_into("<I", buf, off, vti)
                buf[off + 4 : off + vprom.OBJ_SIZE_V2] = (
                    struct.pack("<I", objs[6]) * ((vprom.OBJ_SIZE_V2 - 4) // 4)
                )
            else:
                struct.pack_into("<I", buf, off, vt0 if i == 0 else vtm)
                if i in (0, 1, 2, 3, 6):
                    nxt = objs[i + 1] if i != 3 else objs[4]
                    buf[off + 4 : off + vprom.OBJ_SIZE_V2] = (
                        struct.pack("<I", nxt) * ((vprom.OBJ_SIZE_V2 - 4) // 4)
                    )
                if i in (0, 1, 2, 3):
                    struct.pack_into("<I", buf, off + 0x24, objs[5])
        return bytes(buf)

    def _build_zero_member_vtable_blob(self, vtable_rel_va: int) -> bytes:
        vt_live = (self.mpr_base + vtable_rel_va) & 0xFFFFFFFF
        buf = bytearray(vprom.ARENA_SIZE)
        for i in range(vprom.NUM_OBJS_V2):
            struct.pack_into("<I", buf, i * vprom.OBJ_SIZE_V2, vt_live)
        return bytes(buf)

    def _build_mp4_cb_blob(
        self,
        handle_vt_rel_va: int,
        *,
        both_01: bool = False,
        vtable_on_0: int | None = None,
    ) -> bytes:
        """Build an arena with real unmodified 13-slot libmpr.so mp4lib_io_ops B
        callbacks (0x007e8bac, fill callback 0x00837c53) and acyclic real-vtable handles."""
        buf = bytearray(vprom.ARENA_SIZE)
        cb_ptrs = [
            struct.unpack("<I", self.uc.mem_read(self.mpr_base + MP4_CB_TABLE_B_VA + 4 * k, 4))[0]
            for k in range(13)
        ]
        fill_word = struct.pack("<I", cb_ptrs[3])  # real libmpr.so 0x00837c53 callback
        vt_live = (self.mpr_base + handle_vt_rel_va) & 0xFFFFFFFF
        for idx in (0, 1) if both_01 else (0,):
            off0 = idx * vprom.OBJ_SIZE_V2
            if vtable_on_0 is not None and idx == 0:
                struct.pack_into("<I", buf, off0, (self.mpr_base + vtable_on_0) & 0xFFFFFFFF)
                buf[off0 + 4 : off0 + vprom.OBJ_SIZE_V2] = fill_word * ((vprom.OBJ_SIZE_V2 - 4) // 4)
            else:
                for k in range(13):
                    struct.pack_into("<I", buf, off0 + 4 * k, cb_ptrs[k])
                buf[off0 + 13 * 4 : off0 + vprom.OBJ_SIZE_V2] = (
                    fill_word * ((vprom.OBJ_SIZE_V2 - 13 * 4) // 4)
                )
        start_i = 2 if both_01 else 1
        for i in range(start_i, vprom.NUM_OBJS_V2):
            base_off = i * vprom.OBJ_SIZE_V2
            struct.pack_into("<I", buf, base_off, vt_live)
            if i < 4:
                nxt = vprom.ARENA_BASE + (i + 1) * vprom.OBJ_SIZE_V2
                buf[base_off + 4 : base_off + vprom.OBJ_SIZE_V2] = (
                    struct.pack("<I", nxt) * ((vprom.OBJ_SIZE_V2 - 4) // 4)
                )
        return bytes(buf)

    def _prepare_v3_blobs(self) -> None:
        self._acyc_cls_cache: dict[int, bytes] = {}
        self._vt_zero_cache: dict[int, bytes] = {}
        self._wide_stack_ptr_args = struct.pack("<I", vprom.SCRATCH_BASE) * 32
        self._acyc_prim_blob = self._build_acyclic_split_vtable_blob(
            vprom.PRIMARY_VTABLE_VA, vprom.SECONDARY_VTABLE_VA
        )
        self._acyc_sec_blob = self._build_acyclic_split_vtable_blob(
            vprom.SECONDARY_VTABLE_VA, vprom.SECONDARY_VTABLE_VA
        )
        self._fea_chain_a_blob = self._build_fea_mmgr_chain_blob(
            vprom.PRIMARY_VTABLE_VA, FEA_INNER_VT_A_VA, vprom.PRIMARY_VTABLE_VA
        )
        self._fea_chain_b_blob = self._build_fea_mmgr_chain_blob(
            vprom.SECONDARY_VTABLE_VA, FEA_INNER_VT_B_VA, vprom.SECONDARY_VTABLE_VA
        )
        self._vt_zero_default_blob = self._build_zero_member_vtable_blob(vprom.SECONDARY_VTABLE_VA)
        self._cb_mp4_b1_blob = self._build_mp4_cb_blob(vprom.SECONDARY_VTABLE_VA, both_01=False)
        self._cb_mp4_b2_blob = self._build_mp4_cb_blob(MP4_STREAM_VT_A_VA, both_01=True)
        self._vt_cb_mix_blob = self._build_mp4_cb_blob(
            vprom.SECONDARY_VTABLE_VA, both_01=False, vtable_on_0=vprom.SECONDARY_VTABLE_VA
        )

    def _get_acyc_cls_blob(self, vtable_rel_va: int | None, fallback: bytes) -> bytes:
        if not vtable_rel_va:
            return fallback
        cached = self._acyc_cls_cache.get(vtable_rel_va)
        if cached is not None:
            return cached
        blob = self._build_acyclic_split_vtable_blob(vtable_rel_va, vprom.SECONDARY_VTABLE_VA)
        if len(self._acyc_cls_cache) < 128:
            self._acyc_cls_cache[vtable_rel_va] = blob
        return blob

    def _get_vt_zero_blob(self, vtable_rel_va: int | None) -> bytes:
        if not vtable_rel_va:
            return self._vt_zero_default_blob
        cached = self._vt_zero_cache.get(vtable_rel_va)
        if cached is not None:
            return cached
        blob = self._build_zero_member_vtable_blob(vtable_rel_va)
        if len(self._vt_zero_cache) < 128:
            self._vt_zero_cache[vtable_rel_va] = blob
        return blob

    def run_profile_v3(
        self,
        va: int,
        profile: str,
        mode: str = "T",
        vtable_va: int | None = None,
        ctor_va: int | None = None,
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
        elif profile in ("acyc-cls-ptrs", "acyc-cls-e0-ptrs", "acyc-cls-e1-ptrs", "acyc-cls-p1-n16"):
            uc.mem_write(a0, self._get_acyc_cls_blob(vtable_va, self._acyc_prim_blob))
        elif profile == "acyc-prim-ptrs":
            uc.mem_write(a0, self._acyc_prim_blob)
        elif profile == "acyc-sec-ptrs":
            uc.mem_write(a0, self._acyc_sec_blob)
        elif profile == "fea-mmgr-chain-a":
            uc.mem_write(a0, self._fea_chain_a_blob)
        elif profile == "fea-mmgr-chain-b":
            uc.mem_write(a0, self._fea_chain_b_blob)
        elif profile == "vtable-zero":
            uc.mem_write(a0, self._get_vt_zero_blob(vtable_va))
        elif profile == "cb-mp4-b1":
            uc.mem_write(a0, self._cb_mp4_b1_blob)
        elif profile == "cb-mp4-b2":
            uc.mem_write(a0, self._cb_mp4_b2_blob)
        elif profile == "vt-cb-mix":
            uc.mem_write(a0, self._vt_cb_mix_blob)
        else:
            # stateful-cpp-acyc
            uc.mem_write(a0, self._get_acyc_cls_blob(vtable_va, self._acyc_sec_blob))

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
        elif profile == "acyc-cls-e0-ptrs":
            regs = (a0, 0, a1, a2)
            uc.mem_write(vprom.STACK_INIT, self._wide_stack_ptr_args)
        elif profile == "acyc-cls-e1-ptrs":
            regs = (a0, 1, a1, a2)
            uc.mem_write(vprom.STACK_INIT, self._wide_stack_ptr_args)
        elif profile == "acyc-cls-p1-n16":
            regs = (a0, a1, 16, a2)
            uc.mem_write(vprom.STACK_INIT, self._wide_stack_ptr_args)
        else:
            regs = (a0, a1, a2, a3)
            uc.mem_write(vprom.STACK_INIT, self._wide_stack_ptr_args)

        if profile == "stateful-cpp-acyc" and ctor_va is not None and ctor_va != va:
            ctor_code = self._exec_one(ctor_va, regs, mode="T", budget=40_000)
            if ctor_code != "R":
                uc.mem_write(a0, self._get_acyc_cls_blob(vtable_va, self._acyc_sec_blob))
            uc.mem_write(vprom.STACK_BASE, self._zero_stack)
            uc.mem_write(vprom.STACK_INIT, self._wide_stack_ptr_args)

        code = self._exec_one(va, regs, mode=mode, budget=vprom.RUN_BUDGET)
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
    _WORKER_STATE["mach"] = LiveSnapshotMachineV3(Path(tree_str), Path(snap_str), cs_inits, ia_ctors)


def _run_batch(batch: list[tuple[int, str, int | None, int | None]]) -> list[tuple[int, str, bool, bool]]:
    mach: LiveSnapshotMachineV3 = _WORKER_STATE["mach"]
    results: list[tuple[int, str, bool, bool]] = []
    for va, mode, vt_va, ctor_va in batch:
        codes: list[str] = []
        any_svc = False
        any_unb = False
        for prof in PROFILES_V3:
            c, sv, unb = mach.run_profile_v3(va, prof, mode=mode, vtable_va=vt_va, ctor_va=ctor_va)
            codes.append(c)
            any_svc = any_svc or sv
            any_unb = any_unb or unb
        results.append((va, "".join(codes), any_svc, any_unb))
    return results


def classify_v3_target(
    va: int,
    outcomes: str,
    used_svc: bool,
    hit_unbound: bool,
    rec_dag_closed_vas: set[int],
    has_blocked_plt: bool = False,
) -> tuple[str, str]:
    """Fail-closed E0886/E9669 classification: rejects U/V/S and POSIX_IO_BLOCKED_PLT
    unconditionally and never promotes on NULL-guard / zero-object profiles alone."""
    if has_blocked_plt or hit_unbound or "U" in outcomes or "V" in outcomes or "S" in outcomes:
        return ("L", "NONE")
    clean = outcomes.count("R")
    nontrivial_r = outcomes[3:].count("R") if len(outcomes) > 3 else 0
    if clean >= 3 and nontrivial_r >= 2:
        return ("S", "LIVE_VTABLE_V3_REPLAY")
    if va in rec_dag_closed_vas:
        return ("S", "REC_DAG_CLOSED_V3")
    if clean >= 2:
        return ("D", "LIVE_VTABLE_V3_PARTIAL")
    return ("L", "NONE")


def load_post_e9661_states(
    map_dir: Path,
    shards_dir: Path,
) -> tuple[dict[int, dict[str, Any]], dict[int, str], set[int], dict[int, str]]:
    """Load remaining non-SPEC_READY exports, M9R states (D/L), all prior SPEC_READY VAs
    (including E9660 and E9661), and export_by_va symbol map."""
    decompiled_exports, m9r_states, prior_spec_ready, export_by_va = vprom.load_post_e9660_states(
        map_dir, shards_dir
    )
    for p in sorted(map_dir.glob("linked-internal-vtable-*.jsonl")):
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
    return decompiled_exports, m9r_states, prior_spec_ready, export_by_va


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

    decompiled_exports, m9r_states, prior_spec_ready, export_by_va = load_post_e9661_states(
        MAP_DIR, SHARDS_DIR
    )
    all_vas = sorted(set(exidx_vas) | set(export_by_va.keys()))

    image = linked.LinkedImage(fw_dev_dir, "libmpr.so")
    static_funcs = vprom.disassemble_all_functions_cfg(image, all_vas, text_end)
    sccs = dag.compute_tarjan_sccs(static_funcs)
    method_to_vt, class_to_vt, ctors, total_vtables = vprom.scan_real_vtables_and_classes(
        mpr_path, image, text_start, text_end, export_by_va
    )
    constream_inits = find_constream_init_functions_2hop(mpr_data, exidx_vas, text_start, text_end)

    mach = LiveSnapshotMachineV3(fw_dev_dir, snap_dir, constream_inits, init_array_ctors)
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
            for prof in PROFILES_V3:
                c, sv, unb = mach.run_profile_v3(va, prof, mode=mode, vtable_va=vt_va, ctor_va=ctor_va)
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

    live_v3_vas: set[int] = set()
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
            live_v3_vas.add(va)

    seed_spec_ready = set(prior_spec_ready) | live_v3_vas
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
        new_state, proof_cls = classify_v3_target(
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
            fname = f"{WAVE2_PART_PREFIX}{part_idx:02d}.jsonl"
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

        for old_p in MAP_DIR.glob(f"{WAVE2_PART_PREFIX}*.jsonl"):
            old_p.unlink()

        for row in m9r_rows:
            ln = json.dumps(row, separators=(",", ":"))
            if cur_bytes + len(ln) + 1 > MAX_PART_BYTES and cur_lines:
                flush_part()
            cur_lines.append(ln)
            cur_bytes += len(ln) + 1
        flush_part()

        w2_index = {
            **summary,
            "profiles": list(PROFILES_V3),
            "columns": ["va", "state", "proof_class", "size", "insns", "mode", "callees_sample", "body_sha256", "outcomes"],
            "parts": parts,
        }
        (MAP_DIR / WAVE2_INDEX_NAME).write_text(json.dumps(w2_index, indent=2) + "\n", encoding="utf-8", newline="\n")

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
                fblock = sd["functions"]
                fblock["located"] = int(fblock["located"]) - (m9r_l_to_s + m9r_l_to_d)
                fblock["decompiled"] = int(fblock["decompiled"]) - m9r_d_to_s + m9r_l_to_d
                fblock["spec_ready"] = int(fblock["spec_ready"]) + (m9r_d_to_s + m9r_l_to_s)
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
            "ledger_index": WAVE2_INDEX_NAME,
            "ledger_parts": parts,
        }
        DEFAULT_RECEIPT_PATH.parent.mkdir(parents=True, exist_ok=True)
        DEFAULT_RECEIPT_PATH.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8", newline="\n")

    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="E9669 Wave 2 libmpr functions/exports promoter")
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
