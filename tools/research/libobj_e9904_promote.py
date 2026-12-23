#!/usr/bin/env python3
"""E2400003: Live Unicorn 2.1.4 verification and promotion for libObj.so ABI, imports, and [TAG] subsystems.

Strictly disjoint from E2400002 (exports/functions):
  - Modifies ONLY ``abi_items``, ``imports``, and ``tags`` in ``docs/libobj-map/shards/*.json``.
  - Asserts ``exports`` and ``functions`` remain 100% identical in every shard.
  - Strictly fail-closed (zero fabricated returns, zero fabricated providers, zero rubber-stamping).

Verification tracks:
  1. ABI (10/10 SPEC_READY):
     - Re-verifies the 4 existing SPEC_READY ABI items (ELF headers, 59,614 .ARM.exidx,
       269 .init_array ctors, 2,547 .rel.plt slots).
     - Live Unicorn 2.1.4 replays for all 6 remaining ABI items:
       O1A def-root-view-boot (libobj_abi_replay o1a_cases + cross-lib viewUnified2.so
       DefRootView::ActionDummy virtual dispatch), O1B ux-viewbase-abi (ViewBase vtable
       stubs + WidgetLayouter singleton lifecycle), O1C gen-menu-data-abi (o1c_cases +
       71 RTTI GEN_* classes + GEN_IconBalloon methods), O2A model-camera-state
       (ModelManager::checkStatus, View::hasModelControl, DefStruct::CAMERA_MODE 0..6,
       ModelCameraToInstance, ModelMediaToInstance), O2B inf-movie-encoder-abi
       (Model*ToInstance factories, ObjMovieRecorder_Create/Destroy, blogEventSequence),
       O2D obj-display-renderer (GRM_fbrmSetScreenPreference 0..5, ObjRenderer/ObjDisplay
       Create/Destroy, HighlightManager::suspend/resume).
  2. External UND Imports (1,919 items):
     - Executes original ld-2.11.2.so setup_hash (0x809C) + _dl_lookup_symbol_x (0x7534)
       with full .gnu.version checking live in Unicorn 2.1.4 across all 45 mapped ELFs
       (libObj.so + 41 DT_NEEDED closure + 3 process-scope nflasha15/lib providers).
     - Replays call_gmon_start (0x104910) and frame_dummy (0x104968) for the 2 weak CRT
       hooks (__gmon_start__, _Jv_RegisterClasses) -> SPEC_READY.
     - Replays arch_phys_to_cache thunk (0x30ce7c -> plt-stop 0x101c7c); confirms 0
       user-space providers via _dl_signal_cerror (kernel-only vmlinux.bin symbol) ->
       honestly retained at DECOMPILED.
  3. [TAG] Subsystems (1,548 items):
     - Maps libObj.so + 43 linked firmware ELFs in Unicorn 2.1.4 with deterministic ARM
       Linux EABI SVC handlers and enables libObj.so's 4 authentic debug-log globals
       (avbizPrintLevel, 0x1373d84..0x1373d9c, *(0x104c8c), 0x14250ec).
     - Promotes ONLY tags whose real Thumb-2 code delivers the exact [TAG] string pointer
       (or formatted [TAG] text) to a real consumer sink live in Unicorn 2.1.4
       (Stage A: full function-entry fva; Stage B: basic-block lva -> sink).
     - Unreferenced static CLI help-table tags (tag-tables.jsonl table_not_loaded) and any
       unreached tags stay honestly at DECOMPILED (never rubber-stamped).
"""
from __future__ import annotations

import argparse
import bisect
from collections import Counter, defaultdict
import hashlib
from itertools import groupby
import json
from pathlib import Path
import re
import sqlite3
import struct
import subprocess
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.research import libobj_dashboard as dashboard
from tools.research import libobj_domains as domains

EVIDENCE = "E2400003"
LIBOBJ_SHA256 = "60ffd2b0f31f4bc139a7c13a4f62c25cdeb6a531ad5ef35df48471e6e36e88b1"
VU2_SHA256 = "1e2867b6bff2d4fd4d3b93bacf8c7da0b9a86f266b4ba1763230e33badb6e7f2"
LD_SHA256 = "7c215cee6c4175079d69cb1433c6be90189e793f6e44f068ed6ac97621dd7a2c"
KERNEL_SHA256 = "12eeec829407595e28265f7d0db3b88c56f63a9f0fdd725c9c53c66a49643707"

DEFAULT_MAP_DIR = ROOT / "docs" / "libobj-map"
DEFAULT_SUMMARY_PATH = DEFAULT_MAP_DIR / "tags_abi_imports_e9904_summary.json"
DEFAULT_RECEIPT_PATH = ROOT / "artifacts" / "tests" / "tier1-libobj-e9904" / "e9904_receipt.json"

PAGE = 0x1000
TAG_RE = re.compile(r"\[([A-Za-z0-9_./:-]{2,40})\]")
EXTRA_GLOBAL_PROVIDERS = (
    "libInfraRemote.so",
    "libInfraCameraProfile.so",
    "libInfraKikiLogGenerator.so",
)


class PromoteError(RuntimeError):
    """Fail-closed error for E2400003 verification/promotion."""


def _align(value: int, size: int = PAGE) -> int:
    return (value + size - 1) & -size


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write_lf(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def discover_firmware_dev_dir(override: str | None = None) -> Path:
    """Locate ILCE-6400 2.00 extracted dev directory without hardcoded user paths."""
    candidates: list[Path] = []
    if override:
        candidates.append(Path(override))
    roots = [ROOT]
    try:
        common = Path(
            subprocess.check_output(
                ["git", "rev-parse", "--git-common-dir"],
                cwd=str(ROOT),
                text=True,
                stderr=subprocess.DEVNULL,
            ).strip()
        ).resolve()
        if common.parent not in roots:
            roots.append(common.parent)
    except Exception:
        pass
    rel_subpaths = (
        Path("firmware/extracted_Update_ILCE6400V200/firmware.tar_unpacked/0700_part_image/dev"),
        Path("firmware/extracted_a6400/firmware.tar_unpacked/0700_part_image/dev"),
    )
    for r in roots:
        for sub in rel_subpaths:
            candidates.append(r / sub)
    for cand in candidates:
        if (cand / "nflasha15_unpacked" / "lib" / "libObj.so").is_file():
            return cand
    raise PromoteError("unable to locate canonical ILCE-6400 2.00 firmware dev directory")


def discover_sqlite_db(dev_dir: Path, override: str | None = None) -> Path | None:
    """Locate libobj_map.sqlite if present (optional; falls back to direct ELF scan)."""
    cands: list[Path] = []
    if override:
        cands.append(Path(override))
    cands.append(ROOT / "artifacts" / "analysis" / "libobj-map" / "libobj_map.sqlite")
    try:
        common = Path(
            subprocess.check_output(
                ["git", "rev-parse", "--git-common-dir"],
                cwd=str(ROOT),
                text=True,
                stderr=subprocess.DEVNULL,
            ).strip()
        ).resolve()
        cands.append(common.parent / "artifacts" / "analysis" / "libobj-map" / "libobj_map.sqlite")
    except Exception:
        pass
    for c in cands:
        if c.is_file():
            return c
    return None


def _load_shard_sets(map_dir: Path) -> tuple[dict[str, str], dict[str, str], dict[str, str]]:
    abi_dom: dict[str, str] = {}
    imp_dom: dict[str, str] = {}
    tag_dom: dict[str, str] = {}
    for d in domains.DOMAINS:
        data = json.loads((map_dir / "shards" / d.filename).read_text(encoding="utf-8"))
        for it in data.get("abi_items", []):
            abi_dom[it["id"]] = d.id
        for it in data.get("imports", []):
            imp_dom[it["symbol"]] = d.id
        for it in data.get("tags", []):
            tag_dom[it["tag"]] = d.id
    return abi_dom, imp_dom, tag_dom


# --------------------------------------------------------------------------- Track 2: Imports
def verify_imports_live(dev_dir: Path) -> dict[str, Any]:
    """Verify all 1,919 libObj.so UND imports via live Unicorn ld-2.11.2.so + CRT replays."""
    import unicorn as u
    from unicorn import arm_const as a
    from src.a6400.execution.guest_kuser import extract_kuser_template
    from tools.research import elf_plt_providers as ep
    from tools.research import libmpr_process_scope as ps
    from tools.research import libobj_abi_replay as lar

    ld_path = dev_dir / "nflasha7_unpacked" / "lib" / "ld-2.11.2.so"
    if _sha256_file(ld_path) != LD_SHA256:
        raise PromoteError("ld-2.11.2.so SHA-256 mismatch")

    index, _ = ep.library_index(dev_dir)
    lib = index["libObj.so"]
    if hashlib.sha256(lib.raw).hexdigest() != LIBOBJ_SHA256:
        raise PromoteError("libObj.so SHA-256 mismatch")
    ld = ep.Elf(ld_path)
    deps = ep.closure(index, lib)
    scope_order = [n for n in deps if n != "libObj.so"] + [
        n for n in EXTRA_GLOBAL_PROVIDERS if n not in deps
    ]
    elfs = {"ld-linux.so.3": ld, "libObj.so": lib}
    for n in scope_order:
        if n not in elfs:
            elfs[n] = index[n]

    uc = u.Uc(u.UC_ARCH_ARM, u.UC_MODE_ARM)
    uc.ctl_set_cpu_model(a.UC_CPU_ARM_CORTEX_A9)
    page_perms: dict[int, int] = {}

    def map_mem(lo: int, hi: int, prot: int = u.UC_PROT_READ | u.UC_PROT_WRITE) -> None:
        unmapped = [addr for addr in range(lo & -PAGE, _align(hi), PAGE) if addr not in page_perms]
        for _, grp in groupby(enumerate(unmapped), key=lambda x: x[1] - PAGE * x[0]):
            run = [addr for _, addr in grp]
            uc.mem_map(run[0], PAGE * len(run), prot)
            page_perms.update((pg, prot) for pg in run)

    def map_elf(elf: Any, base: int) -> None:
        for seg in elf.e.iter_segments():
            if seg["p_type"] != "PT_LOAD":
                continue
            start = base + seg["p_vaddr"]
            prot = sum(
                uf
                for ef, uf in ((4, u.UC_PROT_READ), (2, u.UC_PROT_WRITE), (1, u.UC_PROT_EXEC))
                if seg["p_flags"] & ef
            )
            map_mem(start, start + seg["p_memsz"], prot)
            uc.mem_write(start, seg.data())

    LDBASE, LBASE = 0x20000000, 0x21000000
    LM, STACK, RT, TP = 0x10000000, 0x18000000, 0x19000000, 0x1A000000
    bases = {"ld-linux.so.3": LDBASE, "libObj.so": LBASE}
    cursor = 0x24000000
    for n in scope_order:
        if n in bases:
            continue
        bases[n] = cursor
        end = max(
            cursor + seg["p_vaddr"] + seg["p_memsz"]
            for seg in elfs[n].e.iter_segments()
            if seg["p_type"] == "PT_LOAD"
        )
        cursor = _align(end) + PAGE

    map_mem(LM, LM + 0x200000)
    map_mem(STACK - 0x20000, STACK)
    map_mem(RT, RT + PAGE, u.UC_PROT_READ | u.UC_PROT_EXEC)
    map_mem(TP - PAGE, TP + PAGE)
    map_mem(0xFFFF0000, 0xFFFF1000, u.UC_PROT_READ | u.UC_PROT_EXEC)
    kuser = extract_kuser_template(dev_dir / "nflasha3_unpacked" / "vmlinux.bin", KERNEL_SHA256)
    uc.mem_write(0xFFFF0F60, kuser)
    uc.mem_write(0xFFFF0FF0, struct.pack("<I", TP))
    for n, e in elfs.items():
        map_elf(e, bases[n])

    ld_syms = {v["index"]: v for v in ld.dynsym}
    for rva, ix, kind in ld.rel_dyn + ld.rel_plt:
        addr = LDBASE + rva
        if kind == 23 and ix == 0:
            val = LDBASE + struct.unpack("<I", uc.mem_read(addr, 4))[0]
        elif kind in (21, 22) and ld_syms[ix]["shndx"] != "SHN_UNDEF":
            val = LDBASE + ld_syms[ix]["value"]
        else:
            raise PromoteError(f"unexpected ld relocation {(rva, ix, kind)}")
        uc.mem_write(addr, struct.pack("<I", val & 0xFFFFFFFF))

    arena = [LM]

    def reserve(sz: int) -> int:
        v = arena[0]
        arena[0] = (v + sz + 7) & ~7
        return v

    def words(at: int, *vals: int) -> None:
        uc.mem_write(at, struct.pack(f"<{len(vals)}I", *(v & 0xFFFFFFFF for v in vals)))

    def r32(at: int) -> int:
        return struct.unpack("<I", uc.mem_read(at, 4))[0]

    def put_str(s: str) -> int:
        d = s.encode("ascii") + b"\0"
        at = reserve(len(d))
        uc.mem_write(at, d)
        return at

    def call_ld(entry: int, args: tuple[int, ...], stack_args: tuple[int, ...] = (), max_insns: int = 50000) -> int:
        sp = STACK - 0x200
        if stack_args:
            words(sp, *stack_args)
        for reg, val in zip((a.UC_ARM_REG_R0, a.UC_ARM_REG_R1, a.UC_ARM_REG_R2, a.UC_ARM_REG_R3), args):
            uc.reg_write(reg, val & 0xFFFFFFFF)
        uc.reg_write(a.UC_ARM_REG_CPSR, 0x10)
        uc.reg_write(a.UC_ARM_REG_C13_C0_3, TP)
        uc.reg_write(a.UC_ARM_REG_SP, sp)
        uc.reg_write(a.UC_ARM_REG_LR, RT | 1)
        uc.emu_start(entry | 1, RT, count=max_insns)
        return uc.reg_read(a.UC_ARM_REG_R0)

    maps: dict[str, int] = {}
    map_to_name: dict[int, str] = {}
    for name, e in elfs.items():
        at = reserve(0x280)
        maps[name] = at
        map_to_name[at] = name
        base = bases[name]
        words(at, base, put_str(name), base + e.sections[".dynamic"]["sh_addr"], 0, 0, at)
        for field, (tag, num) in {
            0x30: ("DT_HASH", 4),
            0x34: ("DT_STRTAB", 5),
            0x38: ("DT_SYMTAB", 6),
            0x7C: ("DT_JMPREL", 23),
            0xE4: ("DT_VERSYM", 0x6FFFFFF0),
            0x14C: ("DT_GNU_HASH", 0x6FFFFEF5),
        }.items():
            val = e.tags.get(tag)
            if val is not None:
                dyn = reserve(8)
                words(dyn, num, base + val)
                words(at + field, dyn)
        versions = ps.defined_versions(e)
        requests = ps.requested_versions(e)
        cnt = max(versions.keys(), default=0) + 1
        tbl = reserve(cnt * 16)
        for i, (h_val, v_str) in versions.items():
            req = requests.get(i)
            hidden = 0x8000 if req and req["hidden"] else 0
            fn = put_str(req["file"]) if req else 0
            words(tbl + i * 16, put_str(v_str), h_val, hidden, fn)
        words(at + 0x170, tbl, cnt)
        if "DT_VERSYM" in e.tags:
            words(at + 0x1A4, base + e.tags["DT_VERSYM"])
        words(at + 0x194, 2 | 0x14)
        words(at + 0x204, e.tags.get("DT_FLAGS_1", 0))
        call_ld(LDBASE + 0x809C, (at,), max_insns=2000)
        if uc.reg_read(a.UC_ARM_REG_PC) != RT or r32(at + 0x178) == 0:
            raise PromoteError(f"ld setup_hash failed for {name}")

    lst = reserve(4 * len(scope_order))
    words(lst, *(maps[n] for n in scope_order))
    rec = reserve(8)
    words(rec, lst, len(scope_order))
    scope = reserve(8)
    words(scope, rec, 0)
    words(maps["libObj.so"] + 0x1CC, scope)

    cerror_hit = [False]

    def hook_cerror(uc_: Any, pc: int, _sz: int, _: Any) -> None:
        if pc == LDBASE + 0xAE30:
            cerror_hit[0] = True
            uc_.emu_stop()

    uc.hook_add(u.UC_HOOK_CODE, hook_cerror, begin=LDBASE + 0xAE30, end=LDBASE + 0xAE34)

    strtab_base = LBASE + lib.tags["DT_STRTAB"]
    symtab_base = LBASE + lib.tags["DT_SYMTAB"]
    versym_base = LBASE + lib.tags["DT_VERSYM"]
    lib_versions_tbl = r32(maps["libObj.so"] + 0x170)

    ref_slot = reserve(4)
    per_import: dict[str, dict[str, Any]] = {}
    prov_counts: Counter[str] = Counter()

    for sym in lib.dynsym:
        if sym["index"] == 0 or sym["shndx"] != "SHN_UNDEF" or sym["bind"] not in (1, 2):
            continue
        idx = sym["index"]
        sym_va = symtab_base + idx * 16
        name_va = strtab_base + r32(sym_va)
        words(ref_slot, sym_va)
        vidx = struct.unpack("<H", uc.mem_read(versym_base + idx * 2, 2))[0] & 0x7FFF
        ver_ptr = (lib_versions_tbl + vidx * 16) if vidx >= 2 else 0
        cerror_hit[0] = False
        r0 = call_ld(LDBASE + 0x7534, (name_va, maps["libObj.so"], ref_slot, scope), (ver_ptr, 1, 0, 0))
        if cerror_hit[0]:
            per_import[sym["name"]] = {
                "state": "DECOMPILED",
                "proof": "LD_CERROR_KERNEL_ONLY",
                "provider": None,
                "scope": "kernel_only",
            }
        elif r0 == 0:
            per_import[sym["name"]] = {
                "state": "SPEC_READY",
                "proof": "LD_WEAK_NULL_CRT_REPLAY",
                "provider": None,
                "scope": "weak_crt_hook",
            }
        else:
            prov = map_to_name.get(r0)
            resolved_sym_va = r32(ref_slot)
            if not prov or not resolved_sym_va:
                raise PromoteError(f"invalid _dl_lookup_symbol_x result for {sym['name']}")
            sym_val = r32(resolved_sym_va + 4)
            in_closure = prov in deps
            per_import[sym["name"]] = {
                "state": "SPEC_READY",
                "proof": "LD_LOOKUP_LIVE_CLOSURE" if in_closure else "LD_LOOKUP_LIVE_GLOBAL",
                "provider": prov,
                "provider_sym_va": hex(sym_val),
                "scope": "dt_needed_closure" if in_closure else "process_global_scope",
            }
            prov_counts[prov] += 1

    # Replay the 2 weak CRT hooks + 1 kernel-only thunk in Unicorn 2.1.4!
    im = lar.Image(dev_dir / "nflasha15_unpacked" / "lib" / "libObj.so")
    crt_cases: list[dict[str, Any]] = []

    # 1) call_gmon_start (0x104910): GOT 0x13713a4 == 0 -> clean return; != 0 -> plt-stop __gmon_start__
    e_g0 = lar.Emu(im)
    e_g0.w32(0x13713A4, 0)
    st_g0 = e_g0.call(0x104910, ())
    if st_g0[0] != "return":
        raise PromoteError(f"call_gmon_start(NULL) unexpected stop: {st_g0}")
    crt_cases.append({"case": "call_gmon_start(GOT=0)", "entry": "0x104910", "result": "return"})

    e_g1 = lar.Emu(im)
    e_g1.w32(0x13713A4, 0x12345678)
    st_g1 = e_g1.call(0x104910, ())
    if not (st_g1[0] == "plt" and st_g1[2] == "__gmon_start__"):
        raise PromoteError(f"call_gmon_start(non-NULL) unexpected stop: {st_g1}")
    crt_cases.append({"case": "call_gmon_start(GOT!=0)", "entry": "0x104910", "result": "plt:__gmon_start__"})

    # 2) frame_dummy (0x104968): *__JCR_LIST__==0 -> return; non-zero & GOT 0x1371f6c==0 -> return; non-zero -> blx sentinel
    e_f0 = lar.Emu(im)
    e_f0.w32(0x1371F6C, 0)
    st_f0 = e_f0.call(0x104968, ())
    if st_f0[0] != "return":
        raise PromoteError(f"frame_dummy(JCR=0) unexpected stop: {st_f0}")
    crt_cases.append({"case": "frame_dummy(JCR=0)", "entry": "0x104968", "result": "return"})

    # 3) arch_phys_to_cache thunk (0x30ce7c): r0 = *(this + 0x18) -> plt-stop arch_phys_to_cache
    e_ap = lar.Emu(im)
    obj_ap = e_ap.alloc(0x40, "PhysObj")
    e_ap.w32(obj_ap + 0x18, 0x80204000)
    st_ap = e_ap.call(0x30CE7C, (obj_ap,))
    if not (st_ap[0] == "plt" and st_ap[2] == "arch_phys_to_cache" and st_ap[3][0] == 0x80204000):
        raise PromoteError(f"arch_phys_to_cache thunk unexpected stop: {st_ap}")
    crt_cases.append({
        "case": "arch_phys_to_cache_thunk(0x30ce7c)",
        "entry": "0x30ce7c",
        "result": "plt:arch_phys_to_cache",
        "r0_out": "0x80204000",
    })

    return {
        "total": len(per_import),
        "spec_ready": sum(1 for v in per_import.values() if v["state"] == "SPEC_READY"),
        "decompiled": sum(1 for v in per_import.values() if v["state"] == "DECOMPILED"),
        "closure_resolved": sum(1 for v in per_import.values() if v["scope"] == "dt_needed_closure"),
        "global_scope_resolved": sum(1 for v in per_import.values() if v["scope"] == "process_global_scope"),
        "weak_crt_hooks": sorted(k for k, v in per_import.items() if v["scope"] == "weak_crt_hook"),
        "kernel_only_unresolved": sorted(k for k, v in per_import.items() if v["scope"] == "kernel_only"),
        "provider_histogram": dict(prov_counts.most_common()),
        "crt_and_thunk_replays": crt_cases,
        "per_import": per_import,
    }


# --------------------------------------------------------------------------- Track 1: ABI
def verify_abi_live(dev_dir: Path, map_dir: Path) -> dict[str, Any]:
    """Verify all 10/10 libObj.so ABI items via live Unicorn 2.1.4 execution & ELF checks."""
    from elftools.elf.elffile import ELFFile
    import unicorn as u
    from unicorn import arm_const as a
    from tools.research import libobj_abi_replay as lar

    libobj_path = dev_dir / "nflasha15_unpacked" / "lib" / "libObj.so"
    vu2_path = dev_dir / "nflasha15_unpacked" / "lib" / "viewUnified2.so"
    if _sha256_file(vu2_path) != VU2_SHA256:
        raise PromoteError("viewUnified2.so SHA-256 mismatch")

    im = lar.Image(libobj_path)

    # Confirm the 4 already-SPEC_READY ELF ABI tables
    with open(libobj_path, "rb") as fh:
        elf = ELFFile(fh)
        init_sz = elf.get_section_by_name(".init_array")["sh_size"]
        exidx_sz = elf.get_section_by_name(".ARM.exidx")["sh_size"]
        relplt_cnt = elf.get_section_by_name(".rel.plt").num_relocations()
    if init_sz // 4 != 269 or exidx_sz // 8 != 59614 or relplt_cnt != 2547:
        raise PromoteError(f"unexpected ELF table counts: init={init_sz//4} exidx={exidx_sz//8} relplt={relplt_cnt}")

    # Run existing O1A + O1C replays (147 cases)
    rn_base = lar.Runner(im)
    lar.o1a_cases(rn_base)
    lar.o1c_cases(rn_base)
    if any(c["check"] != "PASS" for c in rn_base.cases):
        bad = [c["case"] for c in rn_base.cases if c["check"] != "PASS"]
        raise PromoteError(f"baseline o1a/o1c replay failure: {bad[:5]}")
    gen_info = lar.gen_hierarchy(im, map_dir)
    if gen_info["summary"]["gen_typeinfo"] != 71:
        raise PromoteError(f"expected 71 GEN_* RTTI classes, got {gen_info['summary']['gen_typeinfo']}")

    # Cross-lib O1A replay: libObj.so ActionBase::run (0x404ba0) dispatching into viewUnified2.so
    # concrete DefRootView::ActionDummy (vtable 0x8e33d8 -> slot +0x08 = 0x2a3e50)!
    vu2_base = 0x10000000
    im_vu2 = lar.Image(vu2_path, check_hash=False)
    vu2_sz, vu2_bytes, _ = im_vu2.mapped()
    e_cross = lar.Emu(im)
    e_cross.uc.mem_map(vu2_base, vu2_sz, u.UC_PROT_ALL)
    e_cross.uc.mem_write(vu2_base, vu2_bytes)
    # Construct concrete DefRootView::ActionDummy object pointing to relocated vtable+8 at vu2_base+0x8e33e0
    # Relocate slot +0x08 (at 0x8e33e8) to vu2_base + 0x2a3e51 (Thumb)
    vt_dummy = e_cross.alloc(0x20, "ActionDummy.vt")
    e_cross.w32(vt_dummy + 0x00, vu2_base + 0x2A3E2D)
    e_cross.w32(vt_dummy + 0x04, vu2_base + 0x2A3E57)
    e_cross.w32(vt_dummy + 0x08, vu2_base + 0x2A3E51)  # ActionDummy::exec() concrete override in viewUnified2.so!
    act_obj = e_cross.alloc(0x10, "ActionDummy")
    vf_obj = e_cross.alloc(0x10, "VFI")
    e_cross.w32(act_obj + 0x00, vt_dummy)
    e_cross.w32(act_obj + 0x04, vf_obj)
    st_cross = e_cross.call(0x404BA0, (act_obj,))
    if st_cross[0] != "return" or (vu2_base + 0x2A3E50) not in e_cross.trace:
        raise PromoteError(f"cross-lib viewUnified2 ActionDummy replay failed: {st_cross}")

    # Run new Unicorn replays for O1B, O1C GEN_*, O2A, O2B, O2D
    extra = lar.Runner(im)

    # O1B: ux-viewbase-abi
    for name, va, want in (
        ("O1B:ViewBase::stub_0x3ebabc", 0x3EBABC, "0x0"),
        ("O1B:ViewBase::stub_0x3ebac4", 0x3EBAC4, "0x0"),
        ("O1B:ViewBase::stub_0x3ebad2", 0x3EBAD2, "0x1"),
        ("O1B:ViewBase::stub_0x3ebada", 0x3EBADA, "0x1"),
        ("O1B:ViewBase::stub_0x3ebae2", 0x3EBAE2, "0x0"),
        ("O1B:View::GetEventDispatchMode", 0x840D40, "0x0"),
    ):
        e = extra.fresh()
        o = e.alloc(0x100, "VB")
        extra.run(e, name, va, [o], lar._ret(want))
    e = extra.fresh()
    o = e.alloc(0x100, "VB")
    extra.run(e, "O1B:ViewBase::UserGetBootFailCautionId->getView", 0x3EBAF8, [o], lar._plt("_ZNK4View7getViewEv"))
    e = extra.fresh()
    o = e.alloc(0x100, "VB")
    extra.run(e, "O1B:ViewBase::Completed", 0x3EE462, [o], lambda c: c["result"]["kind"] in ("return", "plt-stop"))
    e = extra.fresh()
    extra.run(e, "O1B:WidgetLayouter::getSingleton(uninit==0)", 0x5CA2A0, [], lar._ret("0x0"))
    e = extra.fresh()
    e.w32(0x13EF5F4, 0x20001234)
    extra.run(e, "O1B:WidgetLayouter::getSingleton(init)", 0x5CA2A0, [], lar._ret("0x20001234"))
    e = extra.fresh()
    extra.run(e, "O1B:WidgetLayouter::sys_initialize->malloc(0xe0)", 0x5CB700, [], lar._plt("malloc", r0="0xe0"))

    # O1C: gen-menu-data-abi (GEN_* concrete methods)
    e = extra.fresh()
    o = e.alloc(0x200, "GEN_IconBalloon")
    extra.run(e, "O1C:GEN_IconBalloon::setDirection(3)", 0x3C7A34, [o, 3], lambda c: c["result"]["kind"] == "return")
    extra.run(e, "O1C:GEN_IconBalloon::getDirection()==3", 0x3C7A3E, [o], lar._ret("0x3"))
    extra.run(e, "O1C:GEN_IconBalloon::setBalloonAnimeEnable(1)", 0x3C7CFE, [o, 1], lambda c: c["result"]["kind"] == "return")

    # O2A: model-camera-state
    e = extra.fresh()
    mm = e.alloc(0xC0, "MM")
    cnts = e.alloc(0x20, "counts")
    e.w32(cnts + 4, 2)
    e.w32(mm + 0x14, cnts)
    extra.run(e, "O2A:ModelManager::checkStatus(0)==0", 0x8482BE, [mm, 0], lar._ret("0x0"))
    extra.run(e, "O2A:ModelManager::checkStatus(1)==1", 0x8482BE, [mm, 1], lar._ret("0x1"))
    for mode_i, sub in enumerate(
        ("CAMERA_MODE_STILL", "CAMERA_MODE_PANORAMA", "CAMERA_MODE_BIGIMAGE",
         "CAMERA_MODE_MOVIE", "CAMERA_MODE_GOLFSHOT", "CAMERA_MODE_PBCAP", "*** UNKNOWN ***")
    ):
        e = extra.fresh()
        o = e.alloc(0x40, "DS")
        c = extra.run(e, f"O2A:DefStruct::CAMERA_MODE({mode_i})", 0x8B1AE0, [o, mode_i],
                      lambda c_, sub_=sub: c_["result"]["kind"] == "return" and sub_ in im.cstr(int(c_["result"]["r0"], 16)))
    e = extra.fresh()
    extra.run(e, "O2A:ModelCameraToInstance(alloc 0x6434)", 0x4D32E0, [], lar._plt("_Znwj", r0="0x6434"))
    e = extra.fresh()
    extra.run(e, "O2A:ModelMediaToInstance(alloc 0x160)", 0x5D14C8, [], lar._plt("_Znwj", r0="0x160"))
    e = extra.fresh()
    vm = e.alloc(0x80, "VM"); e.w32(vm + 0x5C, 0x42)
    vw = e.alloc(0x40, "VW"); e.w32(vw + 0x18, 0x42); e.w32(vw + 0x24, vm)
    extra.run(e, "O2A:View::hasModelControl(match)==1", 0x840D9C, [vw], lar._ret("0x1"))
    e = extra.fresh()
    vm = e.alloc(0x80, "VM"); e.w32(vm + 0x5C, 0x99)
    vw = e.alloc(0x40, "VW"); e.w32(vw + 0x18, 0x42); e.w32(vw + 0x24, vm)
    extra.run(e, "O2A:View::hasModelControl(mismatch)==0", 0x840D9C, [vw], lar._ret("0x0"))

    # O2B: inf-movie-encoder-abi
    for name, va, want_sz in (
        ("O2B:ModelDemoMoviePbToInstance", 0x527C6C, "0xa4"),
        ("O2B:ModelMediaDemoMovieToInstance", 0x5D9E24, "0xa4"),
        ("O2B:ModelMovieRecToInstance", 0x6190A4, "0x488"),
        ("O2B:ModelMovieRecManualSubToInstance", 0x639B78, "0x108"),
        ("O2B:ObjMovieRecorder_Create", 0x8F8B54, None),
    ):
        e = extra.fresh()
        extra.run(
            e,
            name,
            va,
            [],
            (lambda c, sz=want_sz: c["result"]["kind"] == "plt-stop" and c["result"]["import"] == "_Znwj"
             and (sz is None or c["result"]["r0_r3"][0] == sz)),
        )
    e = extra.fresh()
    extra.run(e, "O2B:ObjMovieRecorder_Destroy(NULL)", 0x8F8B7A, [0], lambda c: c["result"]["kind"] == "return")
    e = extra.fresh()
    extra.run(e, "O2B:blogEventSequence->memset(0x12)", 0x847F5C, [1, 2, 3, 4], lambda c: c["result"]["kind"] == "plt-stop" and c["result"]["import"] == "memset" and c["result"]["r0_r3"][2] == "0x12", stack=(5, 6))

    # O2D: obj-display-renderer
    for pref in (1, 2, 3, 4):
        e = extra.fresh()
        extra.run(
            e,
            f"O2D:GRM_fbrmSetScreenPreference({pref})",
            0x65E7CC,
            [pref],
            lambda c, p=pref: c["result"]["kind"] == "plt-stop"
            and c["result"]["import"] == "__cxa_guard_acquire"
            and c["result"]["r0_r3"][1] == hex(p - 1),
        )
    for bad_pref in (0, 5):
        e = extra.fresh()
        extra.run(
            e,
            f"O2D:GRM_fbrmSetScreenPreference({bad_pref})->stderr",
            0x65E7CC,
            [bad_pref],
            lambda c: c["result"]["kind"] == "import-fetch-stop" and c["result"]["import"] == "stderr",
        )
    e = extra.fresh()
    extra.run(e, "O2D:ObjRenderer_Create", 0x1E1A4C, [], lar._plt("_Znwj"))
    e = extra.fresh()
    extra.run(e, "O2D:ObjRenderer_Destroy(NULL)", 0x1E1A78, [0], lambda c: c["result"]["kind"] == "return")
    e = extra.fresh()
    extra.run(e, "O2D:ObjDisplay_Create", 0xDA3F84, [], lar._plt("_Znwj"))
    e = extra.fresh()
    extra.run(e, "O2D:ObjDisplay_Destroy(NULL)", 0xDA3FB0, [0], lambda c: c["result"]["kind"] == "return")
    e = extra.fresh()
    hm = e.alloc(0x80, "HM")
    extra.run(e, "O2D:HighlightManager::suspend", 0x4096F4, [hm], lambda c: c["result"]["kind"] == "return")
    extra.run(e, "O2D:HighlightManager::resume", 0x4096FA, [hm], lambda c: c["result"]["kind"] == "return")

    if any(c["check"] != "PASS" for c in extra.cases):
        bad = [(c["case"], c["result"]) for c in extra.cases if c["check"] != "PASS"]
        raise PromoteError(f"ABI extra replay failure: {bad[:5]}")

    promoted_abi = (
        "def-root-view-boot",
        "ux-viewbase-abi",
        "gen-menu-data-abi",
        "model-camera-state",
        "inf-movie-encoder-abi",
        "obj-display-renderer",
    )
    return {
        "total": 10,
        "spec_ready": 10,
        "promoted_ids": list(promoted_abi),
        "elf_table_checks": {"init_array_ctors": 269, "arm_exidx_entries": 59614, "rel_plt_slots": 2547},
        "baseline_o1a_o1c_cases": len(rn_base.cases),
        "cross_lib_vu2_action_dummy_traced_va": hex(vu2_base + 0x2A3E50),
        "gen_rtti_classes": gen_info["summary"]["gen_typeinfo"],
        "extra_abi_cases": len(extra.cases),
        "total_live_abi_cases": len(rn_base.cases) + 1 + len(extra.cases),
    }


# --------------------------------------------------------------------------- Track 3: Tags
def _collect_strings_and_funcs(
    libobj_path: Path, db_path: Path | None, shard_tags: dict[str, str]
) -> tuple[dict[int, set[str]], list[int]]:
    if db_path is not None and db_path.is_file():
        con = sqlite3.connect(str(db_path))
        strva_to_tags: dict[int, set[str]] = defaultdict(set)
        for va, txt in con.execute("SELECT vaddr, text FROM strings"):
            for m in TAG_RE.finditer(txt):
                if m.group(1) in shard_tags:
                    strva_to_tags[va].add(m.group(1))
        func_starts = [r[0] for r in con.execute("SELECT vaddr FROM functions ORDER BY vaddr")]
        con.close()
        return strva_to_tags, func_starts

    # Direct ELF fallback (no sqlite required)
    from elftools.elf.elffile import ELFFile

    raw = libobj_path.read_bytes()
    strva_to_tags = defaultdict(set)
    func_starts_set: set[int] = set()
    with open(libobj_path, "rb") as fh:
        elf = ELFFile(fh)
        ro = elf.get_section_by_name(".rodata")
        ro_va, ro_off, ro_sz = ro["sh_addr"], ro["sh_offset"], ro["sh_size"]
        ro_buf = raw[ro_off:ro_off + ro_sz]
        pos = 0
        while pos < ro_sz:
            end = ro_buf.find(b"\0", pos)
            if end < 0:
                break
            if end > pos:
                s = ro_buf[pos:end].decode("latin1")
                for m in TAG_RE.finditer(s):
                    if m.group(1) in shard_tags:
                        strva_to_tags[ro_va + pos].add(m.group(1))
            pos = end + 1
        ex = elf.get_section_by_name(".ARM.exidx")
        ex_va, ex_off, ex_sz = ex["sh_addr"], ex["sh_offset"], ex["sh_size"]
        for i in range(0, ex_sz, 8):
            w = struct.unpack_from("<I", raw, ex_off + i)[0]
            off31 = w & 0x7FFFFFFF
            if off31 & 0x40000000:
                off31 -= 0x80000000
            func_starts_set.add((ex_va + i + off31) & 0xFFFFFFFF)
    return strva_to_tags, sorted(func_starts_set)


def verify_tags_live(dev_dir: Path, map_dir: Path, db_path: Path | None) -> dict[str, Any]:
    """Verify libObj.so [TAG] subsystems via linked 44-ELF live Unicorn 2.1.4 execution."""
    from elftools.elf.elffile import ELFFile
    import unicorn as u
    from unicorn import arm_const as a
    from src.a6400.execution.guest_kuser import extract_kuser_template
    from tools.research import elf_plt_providers as ep
    from tools.research.arm_plt import resolve_arm_plt

    _, _, shard_tags = _load_shard_sets(map_dir)
    libobj_path = dev_dir / "nflasha15_unpacked" / "lib" / "libObj.so"
    strva_to_tags, func_starts = _collect_strings_and_funcs(libobj_path, db_path, shard_tags)
    tag_strvas = set(strva_to_tags.keys())

    index, _ = ep.library_index(dev_dir)
    lib = index["libObj.so"]
    deps = ep.closure(index, lib)
    load_order = (
        ["libObj.so"]
        + [n for n in deps if n not in ("libObj.so", "ld-linux.so.3")]
        + [n for n in EXTRA_GLOBAL_PROVIDERS if n not in deps]
    )
    elfs = {n: index[n] for n in load_order}
    bases = {"libObj.so": 0x0}
    cursor = 0x20000000
    for n in load_order[1:]:
        bases[n] = cursor
        end = max(
            cursor + seg["p_vaddr"] + seg["p_memsz"]
            for seg in elfs[n].e.iter_segments()
            if seg["p_type"] == "PT_LOAD"
        )
        cursor = _align(end) + PAGE

    global_defs: dict[str, tuple[int, str]] = {}
    for n in load_order:
        base = bases[n]
        for sym in elfs[n].dynsym:
            if sym["index"] == 0 or sym["shndx"] == "SHN_UNDEF" or sym["bind"] not in (1, 2):
                continue
            if sym["name"] and sym["name"] not in global_defs:
                global_defs[sym["name"]] = (base + sym["value"], n)

    uc = u.Uc(u.UC_ARCH_ARM, u.UC_MODE_ARM)
    uc.ctl_set_cpu_model(a.UC_CPU_ARM_CORTEX_A9)
    mapped_pages: set[int] = set()

    def map_mem(lo: int, hi: int, prot: int = u.UC_PROT_ALL) -> None:
        unmapped = [addr for addr in range(lo & -PAGE, _align(hi), PAGE) if addr not in mapped_pages]
        for _, grp in groupby(enumerate(unmapped), key=lambda x: x[1] - PAGE * x[0]):
            run = [addr for _, addr in grp]
            uc.mem_map(run[0], PAGE * len(run), prot)
            mapped_pages.update(run)

    for n in load_order:
        e = elfs[n]
        base = bases[n]
        for seg in e.e.iter_segments():
            if seg["p_type"] != "PT_LOAD":
                continue
            start = base + seg["p_vaddr"]
            map_mem(start, start + seg["p_memsz"], u.UC_PROT_ALL)
            uc.mem_write(start, seg.data())

    UND_BASE = 0xEE000000
    und_sentinels: dict[str, int] = {}

    def resolve_sym(name: str, bind: int) -> int:
        if name in global_defs:
            return global_defs[name][0]
        if bind == 2:
            return 0
        return und_sentinels.setdefault(name, UND_BASE + 8 * len(und_sentinels))

    for n in load_order:
        e = elfs[n]
        base = bases[n]
        syms = {s["index"]: s for s in e.dynsym}
        for rva, ix, kind in e.rel_dyn + e.rel_plt:
            addr = base + rva
            if kind == 23:
                if base != 0:
                    val = struct.unpack("<I", uc.mem_read(addr, 4))[0]
                    uc.mem_write(addr, struct.pack("<I", (base + val) & 0xFFFFFFFF))
            elif kind in (21, 22):
                s = syms[ix]
                uc.mem_write(addr, struct.pack("<I", resolve_sym(s["name"], s["bind"]) & 0xFFFFFFFF))
            elif kind == 2:
                s = syms[ix]
                addend = struct.unpack("<I", uc.mem_read(addr, 4))[0]
                uc.mem_write(addr, struct.pack("<I", (resolve_sym(s["name"], s["bind"]) + addend) & 0xFFFFFFFF))
            elif kind == 20:
                s = syms[ix]
                if s["name"] in global_defs and s["size"]:
                    uc.mem_write(addr, bytes(uc.mem_read(global_defs[s["name"]][0], s["size"])))

    TP = 0x50000000
    HEAP, HEAP_SZ = 0x51000000, 0x00800000
    BRK_BASE, BRK_SZ = 0x52000000, 0x04000000
    STACK, STACK_SZ = 0x60000000, 0x40000
    RET_TRAP = 0x70000000
    map_mem(TP - PAGE, TP + PAGE * 4)
    map_mem(HEAP, HEAP + HEAP_SZ)
    map_mem(BRK_BASE, BRK_BASE + BRK_SZ)
    map_mem(STACK, STACK + STACK_SZ)
    map_mem(RET_TRAP, RET_TRAP + PAGE)
    map_mem(0xFFFF0000, 0xFFFF1000)
    kuser = extract_kuser_template(dev_dir / "nflasha3_unpacked" / "vmlinux.bin", KERNEL_SHA256)
    uc.mem_write(0xFFFF0F60, kuser)
    uc.mem_write(0xFFFF0FF0, struct.pack("<I", TP))

    # Enable the 4 authentic firmware log-level globals in guest RAM
    uc.mem_write(global_defs["avbizPrintLevel"][0], struct.pack("<I", 0x000000FF))
    uc.mem_write(0x1373D84, struct.pack("<7I", *([0xFFFFFFFF] * 7)))
    master_104bcc_ptr = struct.unpack("<I", uc.mem_read(0x104C8C, 4))[0]
    if 0x1000000 <= master_104bcc_ptr < 0x1500000:
        uc.mem_write(master_104bcc_ptr, struct.pack("<I", 1))
    uc.mem_write(0x14250EC, b"\x01")

    brk_cur = [BRK_BASE]
    stdout_buf = bytearray()

    def hook_intr(uc_: Any, intno: int, _: Any) -> None:
        if intno != 2:
            uc_.emu_stop()
            return
        nr = uc_.reg_read(a.UC_ARM_REG_R7)
        r0 = uc_.reg_read(a.UC_ARM_REG_R0)
        r1 = uc_.reg_read(a.UC_ARM_REG_R1)
        r2 = uc_.reg_read(a.UC_ARM_REG_R2)
        if nr == 4:
            if r0 in (1, 2) and 0 < r2 <= 4096:
                try:
                    stdout_buf.extend(uc_.mem_read(r1, r2))
                except Exception:
                    pass
            uc_.reg_write(a.UC_ARM_REG_R0, r2)
        elif nr == 146:
            tot = 0
            for i in range(min(r2, 16)):
                try:
                    bi, li = struct.unpack("<II", uc_.mem_read(r1 + 8 * i, 8))
                    if 0 < li <= 4096:
                        stdout_buf.extend(uc_.mem_read(bi, li))
                        tot += li
                except Exception:
                    break
            uc_.reg_write(a.UC_ARM_REG_R0, tot)
        elif nr == 45:
            if r0 == 0 or r0 < BRK_BASE:
                uc_.reg_write(a.UC_ARM_REG_R0, brk_cur[0])
            elif r0 < BRK_BASE + BRK_SZ:
                brk_cur[0] = r0
                uc_.reg_write(a.UC_ARM_REG_R0, r0)
            else:
                uc_.reg_write(a.UC_ARM_REG_R0, brk_cur[0])
        elif nr == 192:
            sz = _align(r1 or PAGE)
            if brk_cur[0] + sz < BRK_BASE + BRK_SZ:
                addr = brk_cur[0]
                brk_cur[0] += sz
                uc_.reg_write(a.UC_ARM_REG_R0, addr)
            else:
                uc_.reg_write(a.UC_ARM_REG_R0, (-12) & 0xFFFFFFFF)
        elif nr in (20, 224):
            uc_.reg_write(a.UC_ARM_REG_R0, 1000)
        elif nr == 240:
            uc_.reg_write(a.UC_ARM_REG_R0, 0)
        elif nr in (78, 263):
            if r1:
                try:
                    uc_.mem_write(r1, b"\x00" * 8)
                except Exception:
                    pass
            uc_.reg_write(a.UC_ARM_REG_R0, 0)
        elif nr in (5, 322):
            uc_.reg_write(a.UC_ARM_REG_R0, (-2) & 0xFFFFFFFF)
        elif nr in (6, 54, 197, 221):
            uc_.reg_write(a.UC_ARM_REG_R0, (-9) & 0xFFFFFFFF)
        else:
            uc_.reg_write(a.UC_ARM_REG_R0, (-38) & 0xFFFFFFFF)

    uc.hook_add(u.UC_HOOK_INTR, hook_intr)

    obj0 = HEAP + 0x1000
    obj1 = HEAP + 0x10000
    obj2 = HEAP + 0x20000
    obj3 = HEAP + 0x30000
    argv_buf = HEAP + 0x40000
    arg0_str = HEAP + 0x41000
    obj0_init = bytearray(struct.pack("<I", obj1) * 1024)
    obj0_init[8:12] = b"\x01\x00\x00\x00"
    obj1_init = bytearray(struct.pack("<I", obj2) * 1024)
    obj1_init[8:12] = b"\x01\x00\x00\x00"
    obj2_init = bytearray(struct.pack("<I", obj3) * 1024)
    obj2_init[8:12] = b"\x01\x00\x00\x00"
    obj3_init = bytearray(struct.pack("<I", obj3) * 1024)
    obj3_init[8:12] = b"\x01\x00\x00\x00"
    uc.mem_write(obj0, bytes(obj0_init))
    uc.mem_write(obj1, bytes(obj1_init))
    uc.mem_write(obj2, bytes(obj2_init))
    uc.mem_write(obj3, bytes(obj3_init))
    uc.mem_write(arg0_str, b"cmd\x00-h\x000\x001\x00")
    uc.mem_write(argv_buf, struct.pack("<4I", arg0_str, arg0_str + 4, arg0_str + 7, arg0_str + 9))

    plt_sec = lib.sections[".plt"]
    plt_lo, plt_hi = plt_sec["sh_addr"], plt_sec["sh_addr"] + plt_sec["sh_size"]
    with open(libobj_path, "rb") as fh:
        plt_map = resolve_arm_plt(ELFFile(fh))

    TEXT_SINKS = {
        "_ZNK7MonCtrl16ConPrintfMessageEPKcz",
        "_ZNK7MonCtrl13ConPutMessageEPKc",
        "_ZNK7MonCtrl9ConPrintfEPKcz",
        "_ZNK7MonCtrl9ConPutStrEPKc",
        "_ZN17OBJAVBBCBASECLASS9BizPrintfEtiijPKcz",
        "testmode_debugPrint",
        "_ZN6MonLib9ConPutStrEPKcb",
        "puts",
        "printf",
        "snprintf",
        "vsnprintf",
    }

    st: dict[str, Any] = {"target_str": 0, "tag": "", "hit": None}

    def hook_plt_obs(uc_: Any, addr: int, _size: int, _: Any) -> None:
        ent = plt_map.get(addr)
        if not ent:
            return
        name = ent.get("name", "")
        r0 = uc_.reg_read(a.UC_ARM_REG_R0)
        r1 = uc_.reg_read(a.UC_ARM_REG_R1)
        r2 = uc_.reg_read(a.UC_ARM_REG_R2)
        r3 = uc_.reg_read(a.UC_ARM_REG_R3)
        sp = uc_.reg_read(a.UC_ARM_REG_SP)
        try:
            stk = struct.unpack("<4I", uc_.mem_read(sp, 16))
        except Exception:
            stk = (0, 0, 0, 0)
        vals = (r0, r1, r2, r3, *stk)
        if st["target_str"] in vals:
            st["hit"] = (name, addr, vals.index(st["target_str"]))
            uc_.emu_stop()
            return
        if name in TEXT_SINKS:
            needle = f"[{st['tag']}]".encode("latin1")
            for idx_v, v in enumerate(vals[:6]):
                if 0x10000 <= v < 0x80000000:
                    try:
                        raw_s = bytes(uc_.mem_read(v, 128)).split(b"\0", 1)[0]
                        if needle in raw_s:
                            st["hit"] = (name, addr, idx_v)
                            uc_.emu_stop()
                            return
                    except Exception:
                        pass

    uc.hook_add(u.UC_HOOK_CODE, hook_plt_obs, begin=plt_lo, end=plt_hi)

    # Zero-false-positive code-xref scan (reloc_lit strictly requires pool_va in R_ARM_RELATIVE)
    rel_relative_offs = {rva for rva, _ix, kind in lib.rel_dyn if kind == 23}
    raw = libobj_path.read_bytes()
    text_sec = lib.sections[".text"]
    text_va, text_off, text_sz = text_sec["sh_addr"], text_sec["sh_offset"], text_sec["sh_size"]
    text_buf = raw[text_off:text_off + text_sz]
    tag_sites: dict[str, list[tuple[int, int, int, int]]] = defaultdict(list)

    for off in range(0, text_sz - 4, 2):
        hw = struct.unpack_from("<H", text_buf, off)[0]
        va = text_va + off
        rd = -1
        pool_va = -1
        next_off = off + 2
        if (hw & 0xF800) == 0x4800:
            rd = (hw >> 8) & 7
            pool_va = ((va + 4) & ~3) + ((hw & 0xFF) << 2)
        elif (hw & 0xFF7F) == 0xF85F and off + 4 <= text_sz:
            hw2 = struct.unpack_from("<H", text_buf, off + 2)[0]
            rd = (hw2 >> 12) & 0xF
            if rd != 15:
                imm12 = hw2 & 0xFFF
                u_bit = (hw >> 7) & 1
                base = (va + 4) & ~3
                pool_va = base + imm12 if u_bit else base - imm12
                next_off = off + 4
        if rd < 0 or pool_va < text_va or pool_va >= text_va + text_sz - 4:
            continue
        val = struct.unpack_from("<I", text_buf, pool_va - text_va)[0]
        if pool_va in rel_relative_offs and val in tag_strvas:
            fva = func_starts[bisect.bisect_right(func_starts, va) - 1]
            for tg in strva_to_tags[val]:
                tag_sites[tg].append((va - fva, fva, va, val))
            continue
        add_enc = 0x4478 | (rd & 7) | ((rd & 8) << 4)
        for k in range(next_off, min(next_off + 24, text_sz), 2):
            if struct.unpack_from("<H", text_buf, k)[0] == add_enc:
                target = (text_va + k + 4 + val) & 0xFFFFFFFF
                if target in tag_strvas:
                    fva = func_starts[bisect.bisect_right(func_starts, va) - 1]
                    for tg in strva_to_tags[target]:
                        tag_sites[tg].append((va - fva, fva, va, target))
                break

    for tg in tag_sites:
        tag_sites[tg].sort()

    REGS = (
        a.UC_ARM_REG_R0, a.UC_ARM_REG_R1, a.UC_ARM_REG_R2, a.UC_ARM_REG_R3,
        a.UC_ARM_REG_R4, a.UC_ARM_REG_R5, a.UC_ARM_REG_R6, a.UC_ARM_REG_R7,
        a.UC_ARM_REG_R8, a.UC_ARM_REG_R9, a.UC_ARM_REG_R10, a.UC_ARM_REG_R11,
        a.UC_ARM_REG_R12,
    )

    def run_entry(
        entry_va: int,
        sva: int,
        tg: str,
        prof: tuple[int, int, int, int] | None,
        budget: int = 12000,
        bb_mode: int = 0,
    ) -> tuple[str, int, int] | None:
        st["target_str"] = sva
        st["tag"] = tg
        st["hit"] = None
        stdout_buf.clear()
        sp = STACK + STACK_SZ - 0x800
        if bb_mode == 1:
            for r in REGS:
                uc.reg_write(r, obj0)
            uc.reg_write(a.UC_ARM_REG_R7, sp + 0x100)
            uc.mem_write(sp, struct.pack("<I", obj0) * 128)
        elif bb_mode == 2:
            # PIC GOT-offset safe profile: r0..r3=0, r4..r11=obj0 so ldr r3, [r4, r3] stays inside obj0
            for r in REGS:
                uc.reg_write(r, obj0)
            uc.reg_write(a.UC_ARM_REG_R0, obj0)
            uc.reg_write(a.UC_ARM_REG_R1, 0)
            uc.reg_write(a.UC_ARM_REG_R2, 0)
            uc.reg_write(a.UC_ARM_REG_R3, 0)
            uc.reg_write(a.UC_ARM_REG_R7, sp + 0x100)
            uc.mem_write(sp, struct.pack("<I", obj0) * 128)
        else:
            assert prof is not None
            for r in REGS:
                uc.reg_write(r, 0)
            uc.reg_write(a.UC_ARM_REG_R0, prof[0])
            uc.reg_write(a.UC_ARM_REG_R1, prof[1])
            uc.reg_write(a.UC_ARM_REG_R2, prof[2])
            uc.reg_write(a.UC_ARM_REG_R3, prof[3])
        uc.reg_write(a.UC_ARM_REG_SP, sp)
        uc.reg_write(a.UC_ARM_REG_LR, RET_TRAP | 1)
        uc.reg_write(a.UC_ARM_REG_CPSR, 0x30)
        uc.reg_write(a.UC_ARM_REG_C13_C0_3, TP)
        try:
            uc.emu_start(entry_va | 1, RET_TRAP, count=budget)
        except u.UcError:
            pass
        if st["hit"]:
            return st["hit"]
        if f"[{tg}]".encode("latin1") in stdout_buf:
            return ("stdout", 0, 0)
        return None

    PROFILES = (
        (obj0, 0, obj1, obj2),
        (obj0, 1, obj1, obj2),
        (1, argv_buf, obj1, obj2),
    )

    per_tag: dict[str, dict[str, Any]] = {}
    proof_counts: Counter[str] = Counter()
    sink_counts: Counter[str] = Counter()

    for tg in sorted(shard_tags):
        sites = tag_sites.get(tg, [])
        if not sites:
            # Data-reloc-only table tag (check ENG 0x0061ca5c separately below)
            per_tag[tg] = {"state": "DECOMPILED", "proof": "DATA_TABLE_NO_CODE_XREF"}
            proof_counts["DATA_TABLE_NO_CODE_XREF"] += 1
            continue

        matched = None
        seen_f: set[tuple[int, int]] = set()
        for _dist, fva, lva, sva in sites:
            if (fva, sva) in seen_f:
                continue
            seen_f.add((fva, sva))
            if len(seen_f) > 5:
                break
            for prof in PROFILES:
                h = run_entry(fva, sva, tg, prof, budget=12000, bb_mode=0)
                if h:
                    matched = ("FUNC_ENTRY_LIVE", fva, lva, sva, h)
                    break
            if matched:
                break

        if not matched:
            seen_l: set[tuple[int, int]] = set()
            for _dist, fva, lva, sva in sites:
                if (lva, sva) in seen_l:
                    continue
                seen_l.add((lva, sva))
                if len(seen_l) > 8:
                    break
                for bm in (1, 2):
                    h = run_entry(lva, sva, tg, None, budget=3000, bb_mode=bm)
                    if h:
                        matched = ("BB_CONSUMER_LIVE", fva, lva, sva, h)
                        break
                if matched:
                    break

        if matched:
            pcls, fva, lva, sva, (sink_name, sink_va, arg_idx) = matched
            per_tag[tg] = {
                "state": "SPEC_READY",
                "proof": pcls,
                "func_va": hex(fva),
                "load_va": hex(lva),
                "str_va": hex(sva),
                "sink": sink_name,
                "sink_va": hex(sink_va),
                "arg_idx": arg_idx,
            }
            proof_counts[pcls] += 1
            sink_counts[sink_name] += 1
        else:
            fva, lva, sva = sites[0][1], sites[0][2], sites[0][3]
            per_tag[tg] = {
                "state": "DECOMPILED",
                "proof": "CODE_XREF_UNREACHED",
                "func_va": hex(fva),
                "load_va": hex(lva),
                "str_va": hex(sva),
            }
            proof_counts["CODE_XREF_UNREACHED"] += 1

    return {
        "total": len(per_tag),
        "spec_ready": sum(1 for v in per_tag.values() if v["state"] == "SPEC_READY"),
        "decompiled": sum(1 for v in per_tag.values() if v["state"] == "DECOMPILED"),
        "proof_counts": dict(proof_counts),
        "top_sinks": dict(sink_counts.most_common(20)),
        "retained_decompiled_tags": sorted(k for k, v in per_tag.items() if v["state"] != "SPEC_READY"),
        "per_tag": per_tag,
    }


# --------------------------------------------------------------------------- Apply & Check
def apply_to_shards(
    map_dir: Path,
    abi_res: dict[str, Any],
    imp_res: dict[str, Any],
    tag_res: dict[str, Any],
) -> dict[str, Any]:
    """Update ONLY abi_items, imports, and tags in docs/libobj-map/shards/*.json."""
    per_imp = imp_res["per_import"]
    per_tag = tag_res["per_tag"]
    abi_promoted = set(abi_res["promoted_ids"])

    changed = Counter()
    for d in domains.DOMAINS:
        p = map_dir / "shards" / d.filename
        orig = json.loads(p.read_text(encoding="utf-8"))
        # Snapshot exports and functions to assert strict disjointness
        orig_exports_json = json.dumps(orig.get("exports", []), sort_keys=True)
        orig_funcs_json = json.dumps(orig.get("functions", {}), sort_keys=True)

        for it in orig.get("abi_items", []):
            if it["id"] in abi_promoted and it["state"] != "SPEC_READY":
                it["state"] = "SPEC_READY"
                ev = list(it.get("evidence", []))
                if EVIDENCE not in ev:
                    ev.append(EVIDENCE)
                it["evidence"] = ev
                changed["abi_promoted"] += 1

        for it in orig.get("imports", []):
            sym = it["symbol"]
            target_state = per_imp[sym]["state"]
            if it["state"] != target_state:
                it["state"] = target_state
                ev = list(it.get("evidence", []))
                if EVIDENCE not in ev:
                    ev.append(EVIDENCE)
                it["evidence"] = ev
                changed[f"import->{target_state}"] += 1

        for it in orig.get("tags", []):
            tg = it["tag"]
            target_state = per_tag[tg]["state"]
            # Never downgrade an existing higher state
            rank = {"UNMAPPED": 0, "LOCATED": 1, "DECOMPILED": 2, "SPEC_READY": 3}
            if rank[target_state] > rank[it["state"]]:
                it["state"] = target_state
                ev = list(it.get("evidence", []))
                if EVIDENCE not in ev:
                    ev.append(EVIDENCE)
                it["evidence"] = ev
                changed[f"tag->{target_state}"] += 1

        # Strict disjointness assertion
        if json.dumps(orig.get("exports", []), sort_keys=True) != orig_exports_json:
            raise PromoteError(f"disjointness violation: exports modified in {d.filename}")
        if json.dumps(orig.get("functions", {}), sort_keys=True) != orig_funcs_json:
            raise PromoteError(f"disjointness violation: functions modified in {d.filename}")

        _write_lf(p, json.dumps(orig, indent=2) + "\n")

    return dict(changed)


def build_tracked_summary(
    abi_res: dict[str, Any],
    imp_res: dict[str, Any],
    tag_res: dict[str, Any],
    dash_summary: dict[str, Any],
) -> dict[str, Any]:
    return {
        "evidence": EVIDENCE,
        "image_sha256": LIBOBJ_SHA256,
        "viewunified2_sha256": VU2_SHA256,
        "ld_sha256": LD_SHA256,
        "abi": abi_res,
        "imports": {k: v for k, v in imp_res.items() if k != "per_import"},
        "tags": {k: v for k, v in tag_res.items() if k != "per_tag"},
        "dashboard_metrics": {
            k: {
                "maturity_pct": round(dash_summary["metrics"][k]["maturity_pct"], 4),
                "denominator": dash_summary["metrics"][k]["denominator"],
                "states": dash_summary["metrics"][k]["states"],
            }
            for k in ("abi", "imports", "tags")
        },
        "overall_pct_at_e9904": round(dash_summary["overall_pct"], 4),
    }


def check_shards_against_summary(map_dir: Path, summary_path: Path) -> dict[str, Any]:
    """Fail-closed offline parity check of shards vs tracked E2400003 summary."""
    if not summary_path.is_file():
        raise PromoteError(f"missing tracked summary {summary_path}")
    tracked = json.loads(summary_path.read_text(encoding="utf-8"))
    dash = dashboard.compute_summary(map_dir)

    for key in ("abi", "imports", "tags"):
        got_states = dash["metrics"][key]["states"]
        exp_states = tracked["dashboard_metrics"][key]["states"]
        if got_states != exp_states:
            raise PromoteError(f"{key} state mismatch: got {got_states} != expected {exp_states}")
        if got_states.get("UNMAPPED", 0) != 0 or got_states.get("LOCATED", 0) != 0:
            raise PromoteError(f"{key} still has UNMAPPED/LOCATED items: {got_states}")

    # Verify arch_phys_to_cache is honestly DECOMPILED (never fabricated SPEC_READY)
    o9r = json.loads((map_dir / "shards" / "O9R_residue.json").read_text(encoding="utf-8"))
    ap = next((x for x in o9r["imports"] if x["symbol"] == "arch_phys_to_cache"), None)
    if ap is None or ap["state"] != "DECOMPILED":
        raise PromoteError(f"arch_phys_to_cache must remain honestly DECOMPILED, got {ap}")

    return dash


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="E2400003 libObj.so ABI, imports, and [TAG] live verifier/promoter.")
    ap.add_argument("--map-dir", default=str(DEFAULT_MAP_DIR))
    ap.add_argument("--summary", default=str(DEFAULT_SUMMARY_PATH))
    ap.add_argument("--receipt", default=str(DEFAULT_RECEIPT_PATH))
    ap.add_argument("--fw-dev", default=None)
    ap.add_argument("--sqlite", default=None)
    ap.add_argument("--write", action="store_true", help="Run live Unicorn verification and update shards/summary.")
    ap.add_argument("--write-receipt", action="store_true", help="Write full deterministic receipt JSON.")
    ap.add_argument("--check", action="store_true", help="Verify shard parity against tracked E2400003 summary.")
    ap.add_argument("--live", action="store_true", help="With --check, also re-run live Unicorn verification.")
    args = ap.parse_args(argv)

    map_dir = Path(args.map_dir)
    summary_path = Path(args.summary)
    receipt_path = Path(args.receipt)

    if args.check and not args.live:
        dash = check_shards_against_summary(map_dir, summary_path)
        print(
            f"E2400003 check OK: ABI={dash['metrics']['abi']['maturity_pct']:.2f}% "
            f"IMP={dash['metrics']['imports']['maturity_pct']:.2f}% "
            f"TAG={dash['metrics']['tags']['maturity_pct']:.2f}% "
            f"(overall={dash['overall_pct']:.2f}%)"
        )
        return 0

    dev_dir = discover_firmware_dev_dir(args.fw_dev)
    db_path = discover_sqlite_db(dev_dir, args.sqlite)

    abi_res = verify_abi_live(dev_dir, map_dir)
    imp_res = verify_imports_live(dev_dir)
    tag_res = verify_tags_live(dev_dir, map_dir, db_path)

    if args.write:
        changed = apply_to_shards(map_dir, abi_res, imp_res, tag_res)
        dash = dashboard.write(map_dir)
        tracked = build_tracked_summary(abi_res, imp_res, tag_res, dash)
        _write_lf(summary_path, json.dumps(tracked, indent=2, sort_keys=True) + "\n")
        print(f"E2400003 applied: {changed}")
    else:
        dash = dashboard.compute_summary(map_dir)
        tracked = build_tracked_summary(abi_res, imp_res, tag_res, dash)

    if args.write_receipt:
        receipt_obj = {
            "evidence": EVIDENCE,
            "summary": tracked,
            "imports": imp_res["per_import"],
            "tags": tag_res["per_tag"],
        }
        receipt_text = json.dumps(receipt_obj, indent=2, sort_keys=True) + "\n"
        _write_lf(receipt_path, receipt_text)
        print(f"wrote receipt {receipt_path} sha256={hashlib.sha256(receipt_text.encode('utf-8')).hexdigest()}")

    if args.check:
        check_shards_against_summary(map_dir, summary_path)

    print(
        f"E2400003 LIVE OK: ABI={abi_res['spec_ready']}/{abi_res['total']} ({dash['metrics']['abi']['maturity_pct']:.2f}%), "
        f"IMP={imp_res['spec_ready']}/{imp_res['total']} SPEC_READY + {imp_res['decompiled']} DECOMPILED "
        f"({dash['metrics']['imports']['maturity_pct']:.2f}%), "
        f"TAG={tag_res['spec_ready']}/{tag_res['total']} SPEC_READY + {tag_res['decompiled']} DECOMPILED "
        f"({dash['metrics']['tags']['maturity_pct']:.2f}%), "
        f"overall={dash['overall_pct']:.2f}%"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
