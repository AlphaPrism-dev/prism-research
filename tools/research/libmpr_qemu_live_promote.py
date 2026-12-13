#!/usr/bin/env python3
"""E9660: Live QEMU coverage + im.elf snapshot replay + Tarjan SCC closure promoter.

Strictly fail-closed under E0886 (zero fabricated returns for libmpr.so code):
  1. QEMU_LIVE: map every merged relative TB PC in qemu_live_cov.json to its
     containing .ARM.exidx function [va, end), promoting live-executed
     abi_items, DECOMPILED exports, DECOMPILED tag consumers, and M9R functions
     to SPEC_READY (E9660).
  2. LiveSnapshotMachine: mirror im.elf /proc/<pid>/maps layout (mapping all
     nflasha15_unpacked/lib/*.so at their exact live base addresses, libmpr.so
     at 0x06ddc000), overlay libmpr_rw_live.bin at 0x079e3000 and
     im_heap_live.bin at [heap], wire deterministic ARM Linux EABI SVCs
     (ALLOWLISTED_SVCS) + virtual /dev/uipc ioctl dispatch to av-cam.bin,
     fail-closed on unknown SVCs / unmapped reads / unbound imports.
  3. Sanity-check LiveSnapshotMachine on 10 live-QEMU-executed functions first.
  4. Multi-core ProcessPoolExecutor sweep over remaining non-SPEC_READY exports,
     tag consumer functions, and M9R (DECOMPILED + LOCATED) functions, followed
     by bottom-up Tarjan SCC call-DAG closure (LIVE_DAG_CLOSED) seeded with
     E2745 + E2751 + E9655 + E9658 + QEMU_LIVE + LIVE_SNAPSHOT_REPLAY.
  5. Emit SHA-256-pinned docs/libmpr-map/linked-internal-qemu-index.json +
     parts (< 1.4 MiB), artifacts/analysis/libmpr/qemu_live_promote_receipt.json,
     and update docs/libmpr-map/shards/*.json.
"""
from __future__ import annotations

import argparse
import bisect
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import hashlib
import io
import json
from pathlib import Path
import re
import struct
import sys
from typing import Any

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

from tools.research import elf_leaf_specs as specs
from tools.research import elf_linked_specs as linked
from tools.research import libmpr_image as img_scan
from tools.research import libmpr_object_replay as obj
from tools.research import libmpr_qemu_ipc_trace as ipc_mod
from tools.research import libmpr_symbolic_dag as dag

EVIDENCE = "E9660"
LIBRARY = "libmpr"
MAP_DIR = ROOT / "docs" / "libmpr-map"
SHARDS_DIR = MAP_DIR / "shards"
QEMU_INDEX_NAME = "linked-internal-qemu-index.json"
QEMU_PART_PREFIX = "linked-internal-qemu-"
MAX_PART_BYTES = 1_400_000

DEFAULT_COV_PATH = ROOT / "artifacts" / "analysis" / "libmpr" / "qemu_live_cov.json"
DEFAULT_SNAPSHOT_DIR = ROOT / "artifacts" / "analysis" / "libmpr" / "im_snapshot"
DEFAULT_RECEIPT_PATH = ROOT / "artifacts" / "analysis" / "libmpr" / "qemu_live_promote_receipt.json"

MPR_LIVE_BASE = 0x06DDC000
MPR_RW_LIVE_BASE = 0x079E3000
AVCAM_VA_BASE = 0x635C6000

STACK_BASE = 0x40000000
STACK_SIZE = 0x00010000
STACK_INIT = STACK_BASE + STACK_SIZE - 0x2000
SCRATCH_BASE = 0x40010000
SCRATCH_SIZE = 0x00010000
ARENA_BASE = 0x40020000
ARENA_SIZE = 0x00200000
TLS_BASE = 0x40080000
TLS_SIZE = 0x00001000
TLS_ADDR = TLS_BASE + 0x800
TLS_TID_ADDR = TLS_ADDR - 0x4C0 + 0x68
BUMP_HEAP_BASE = 0x41000000
BUMP_HEAP_SIZE = 0x01000000
MMAP_BASE = 0x42000000
MMAP_SIZE = 0x01000000
PLT_STUB_BASE = 0x43000000
PLT_STUB_SIZE = 0x00010000
LOG_POOL_BASE = 0x44000000
DEFAULT_MMGR_VTABLE = 0x00B0CB78
UNBOUND_BASE = 0x50000000
UNBOUND_SIZE = 0x00010000
KUSER_PAGE = 0xFFFF0000
SENTINEL = 0xF0000000

RUN_BUDGET = 80_000
PROFILES = tuple(dag.PROFILES) + ("obj-deep-graph",)
NON_IO_EXTRA_SVCS = {158: "sched_yield", 175: "rt_sigprocmask", 191: "ugetrlimit", 264: "clock_getres"}

_MAPS_RE = re.compile(
    r"^([0-9a-fA-F]+)-([0-9a-fA-F]+)\s+([rwxps-]+)\s+([0-9a-fA-F]+)\s+\S+\s+\d+(?:\s+(.*))?$"
)


def _align_up(val: int, align: int = 0x1000) -> int:
    return (val + align - 1) & ~(align - 1)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            chunk = f.read(1 << 20)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def parse_proc_maps(maps_path: Path) -> tuple[dict[str, int], tuple[int, int] | None, list[dict[str, Any]]]:
    """Parse /proc/<pid>/maps into (so_bases, heap_range, entries)."""
    so_bases: dict[str, int] = {}
    heap_range: tuple[int, int] | None = None
    entries: list[dict[str, Any]] = []
    for line in maps_path.read_text(encoding="utf-8", errors="replace").splitlines():
        m = _MAPS_RE.match(line.strip())
        if not m:
            continue
        start = int(m.group(1), 16)
        end = int(m.group(2), 16)
        perms = m.group(3)
        offset = int(m.group(4), 16)
        pathname = (m.group(5) or "").strip()
        entries.append({
            "start": start,
            "end": end,
            "perms": perms,
            "offset": offset,
            "path": pathname,
        })
        if pathname == "[heap]":
            heap_range = (start, end)
        elif ".so" in pathname:
            name = Path(pathname).name
            if name not in so_bases or offset == 0:
                so_bases.setdefault(name, start)
    return so_bases, heap_range, entries


def _scan_rodata_class_vtables(
    mpr_path: Path,
    mpr_data: bytes,
    secs: dict[str, Any],
) -> dict[str, int]:
    """Scan .rodata/.data.rel.ro/.data and _ZTV symbols for real C++ class vtables."""
    text_sec = secs[".text"]
    text_s, text_e = text_sec.addr, text_sec.addr + text_sec.size
    va_to_cls: dict[int, str] = {}
    class_vtables: dict[str, tuple[int, int]] = {}
    with mpr_path.open("rb") as f:
        elf = ELFFile(f)
        ds = elf.get_section_by_name(".dynsym")
        if ds:
            for s in ds.iter_symbols():
                if s.name.startswith("_ZTV") and s["st_value"] != 0:
                    cls = dag.parse_cpp_class_name(s.name.replace("_ZTV", "_ZN", 1) + "1xEv")
                    if cls:
                        class_vtables[cls] = ((s["st_value"] & ~1) + 8, 1)
                elif s["st_shndx"] != "SHN_UNDEF" and s["st_value"] != 0 and s.name:
                    cls = dag.parse_cpp_class_name(s.name)
                    if cls:
                        va_to_cls[s["st_value"] & ~1] = cls

    for sname in (".data.rel.ro", ".data.rel.ro.local", ".rodata", ".data"):
        sec = secs.get(sname)
        if not sec:
            continue
        base = sec.addr
        blob = mpr_data[sec.offset : sec.offset + sec.size]
        i = 0
        while i <= len(blob) - 16:
            w = struct.unpack_from("<I", blob, i)[0]
            if text_s <= (w & ~1) < text_e and (w & ~1) in va_to_cls:
                j = i
                while j >= 4:
                    pw = struct.unpack_from("<I", blob, j - 4)[0]
                    if text_s <= (pw & ~1) < text_e:
                        j -= 4
                    else:
                        break
                k = i
                votes: Counter[str] = Counter()
                while k <= len(blob) - 4:
                    nw = struct.unpack_from("<I", blob, k)[0]
                    if text_s <= (nw & ~1) < text_e:
                        c = va_to_cls.get(nw & ~1)
                        if c:
                            votes[c] += 1
                        k += 4
                    else:
                        break
                slots = (k - j) // 4
                if slots >= 3 and votes:
                    top_cls = votes.most_common(1)[0][0]
                    vtab_va = base + j
                    if top_cls not in class_vtables or slots > class_vtables[top_cls][1]:
                        class_vtables[top_cls] = (vtab_va, slots)
                i = k
            else:
                i += 4
    return {k: v[0] for k, v in class_vtables.items()}


def map_rel_pcs_to_exidx(
    rel_pcs: dict[str, int] | list[int] | set[int],
    exidx_vas: list[int],
    text_end: int,
) -> set[int]:
    """Map every relative libmpr.so TB PC to its containing .ARM.exidx function [va, end)."""
    live_funcs: set[int] = set()
    if isinstance(rel_pcs, dict):
        items = [int(k, 16) if isinstance(k, str) else int(k) for k in rel_pcs.keys()]
    else:
        items = [int(k, 16) if isinstance(k, str) else int(k) for k in rel_pcs]
    for pc in items:
        rel = pc & ~1
        if rel >= text_end or not exidx_vas:
            continue
        idx = bisect.bisect_right(exidx_vas, rel) - 1
        if idx < 0:
            continue
        va = exidx_vas[idx]
        next_va = exidx_vas[idx + 1] if idx + 1 < len(exidx_vas) else text_end
        if va <= rel < next_va:
            live_funcs.add(va)
    return live_funcs


def load_tag_consumer_map(
    map_dir: Path,
    shards_dir: Path,
    mpr_data: bytes,
    exidx_vas: list[int],
) -> tuple[dict[str, dict[str, Any]], dict[str, list[int]]]:
    """Load DECOMPILED tags and map each tag to its consumer .ARM.exidx functions."""
    decompiled_tags: dict[str, dict[str, Any]] = {}
    for sp in sorted(shards_dir.glob("*.json")):
        d = json.loads(sp.read_text(encoding="utf-8"))
        dom = d.get("domain", sp.stem.split("_")[0])
        for t in d.get("tags", []):
            if t.get("state") == "DECOMPILED":
                decompiled_tags[t["tag"]] = {
                    "tag": t["tag"],
                    "domain": dom,
                    "sample_vaddr": t.get("sample_vaddr", "0x0"),
                    "shard_file": sp.name,
                }

    secs = img_scan.parse_sections(mpr_data)
    text_sec = secs[".text"]
    text_start, text_end = text_sec.addr, text_sec.addr + text_sec.size

    va_to_slots: dict[int, list[int]] = {}
    elf = ELFFile(io.BytesIO(mpr_data))
    reldyn = elf.get_section_by_name(".rel.dyn")
    if reldyn:
        for rel in reldyn.iter_relocations():
            if (rel["r_info"] & 0xFF) == 23:
                off = rel["r_offset"]
                if text_start <= off < text_end:
                    val = struct.unpack_from("<I", mpr_data, off)[0]
                    va_to_slots.setdefault(val, []).append(off)

    def find_fn(addr: int) -> int | None:
        idx = bisect.bisect_right(exidx_vas, addr) - 1
        if idx < 0:
            return None
        va = exidx_vas[idx]
        nxt = exidx_vas[idx + 1] if idx + 1 < len(exidx_vas) else text_end
        return va if va <= addr < nxt else None

    tag_to_fns: dict[str, set[int]] = {}
    for tstr, meta in decompiled_tags.items():
        sva = meta["sample_vaddr"]
        va = int(sva, 16) if isinstance(sva, str) and sva.startswith("0x") else 0
        if not va:
            continue
        cstr_start = mpr_data.rfind(b"\x00", 0, va) + 1
        fns: set[int] = set()
        for v in (va, cstr_start):
            for sl in va_to_slots.get(v, []):
                fn = find_fn(sl)
                if fn is not None:
                    fns.add(fn)
        if fns:
            tag_to_fns[tstr] = fns

    xref_path = map_dir / "tag-xrefs.jsonl"
    if xref_path.exists():
        for line in xref_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            rec = json.loads(line)
            if rec.get("record") != "tag":
                continue
            tstr = rec.get("tag")
            if tstr not in decompiled_tags:
                continue
            for cr in rec.get("code_refs", []):
                fn_hex = cr[7] or cr[5]
                if fn_hex:
                    fn_va = int(fn_hex, 16)
                    fn = find_fn(fn_va)
                    if fn is not None:
                        tag_to_fns.setdefault(tstr, set()).add(fn)

    return decompiled_tags, {k: sorted(v) for k, v in tag_to_fns.items()}


class LiveSnapshotMachine:
    """Unicorn ARM/Thumb engine mirroring im.elf live /proc/<pid>/maps + RW/heap overlays."""

    def __init__(
        self,
        fw_dev_dir: Path,
        snapshot_dir: Path,
        vtables: list[int] | None = None,
        logger_init_vas: list[int] | None = None,
    ) -> None:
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
        self.extra_pages_bin = snapshot_dir / "im_extra_pages.bin"
        self.extra_pages_json = snapshot_dir / "im_extra_pages.json"

        self.so_bases, self.heap_range, self.map_entries = parse_proc_maps(self.maps_path)
        if "libmpr.so" not in self.so_bases:
            self.so_bases["libmpr.so"] = MPR_LIVE_BASE
        self.mpr_base = self.so_bases["libmpr.so"]
        self.mpr_rw_base = next(
            (e["start"] for e in self.map_entries if "libmpr.so" in e["path"] and "rw" in e["perms"] and (e["end"] - e["start"]) < 0x100000),
            MPR_RW_LIVE_BASE,
        )
        mpr_rw_end = next(
            (e["end"] for e in self.map_entries if e["start"] == self.mpr_rw_base),
            self.mpr_rw_base + 0x28000,
        )
        self.mpr_bss_base = next(
            (e["start"] for e in self.map_entries if e["start"] == mpr_rw_end and "rw" in e["perms"] and e["path"] == ""),
            mpr_rw_end,
        )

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
        self._alloc_base = BUMP_HEAP_BASE + 0x00800000
        self._alloc_ptr = self._alloc_base
        self._errno_addr = SCRATCH_BASE + 0x100
        self._plt_handlers: dict[int, tuple[str, Any]] = {}
        self._avcam_handlers: dict[int, str] = {}
        self._unbound_stubs: set[int] = set()
        self.logger_inits_ok = 0

        self._load_all_live_sos()
        self._overlay_live_snapshots()
        self._load_avcam()
        self._map_runtime_arenas()
        self._patch_live_got_and_plt()
        self._setup_hooks()
        self._prepare_blobs(vtables or [0])
        self.uc.mem_protect(ARENA_BASE, ARENA_SIZE, UC_PROT_READ | UC_PROT_WRITE)
        if logger_init_vas:
            self.logger_inits_ok = self._init_original_loggers(logger_init_vas)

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
        """Map all .so libraries from im_maps.txt at their exact live base addresses."""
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
                self._safe_map(base, _align_up(max_end, 0x1000))
                for seg in elf.iter_segments():
                    if seg["p_type"] == "PT_LOAD":
                        filesz = seg["p_filesz"]
                        if filesz:
                            self.uc.mem_write(
                                base + seg["p_vaddr"],
                                raw[seg["p_offset"] : seg["p_offset"] + filesz],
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

    def _overlay_live_snapshots(self) -> None:
        """Overlay live RW, .bss, [heap], pointer-chased pages, and anon rw segments."""
        for e in self.map_entries:
            if "rw" in e["perms"] and e["path"] != "/dev/stream" and (e["end"] - e["start"]) <= 4 * 1024 * 1024:
                self._safe_map(e["start"], e["end"] - e["start"])
        if self.rw_live_path.is_file():
            rw_bytes = self.rw_live_path.read_bytes()
            self._safe_map(self.mpr_rw_base, _align_up(len(rw_bytes), 0x1000))
            self.uc.mem_write(self.mpr_rw_base, rw_bytes)
        if self.bss_live_path.is_file():
            bss_bytes = self.bss_live_path.read_bytes()
            self._safe_map(self.mpr_bss_base, _align_up(len(bss_bytes), 0x1000))
            self.uc.mem_write(self.mpr_bss_base, bss_bytes)
        if self.heap_live_path.is_file() and self.heap_range is not None:
            heap_start, _ = self.heap_range
            heap_bytes = self.heap_live_path.read_bytes()
            self._safe_map(heap_start, _align_up(len(heap_bytes), 0x1000))
            self.uc.mem_write(heap_start, heap_bytes)
        if self.extra_pages_bin.is_file() and self.extra_pages_json.is_file():
            ep_raw = self.extra_pages_bin.read_bytes()
            ep_meta = json.loads(self.extra_pages_json.read_text(encoding="utf-8"))
            for run in ep_meta.get("runs", []):
                va = int(run["va"], 16)
                off = int(run["offset"])
                sz = int(run["size"])
                if sz > 0 and off + sz <= len(ep_raw):
                    self._safe_map(va, _align_up(sz, 0x1000))
                    self.uc.mem_write(va, ep_raw[off : off + sz])

    def _load_avcam(self) -> None:
        if not self.avcam_path.is_file():
            self._avcam_len = 0
            return
        av_bytes = self.avcam_path.read_bytes()
        self._avcam_len = len(av_bytes)
        self._safe_map(AVCAM_VA_BASE, _align_up(len(av_bytes), 0x1000))
        self.uc.mem_write(AVCAM_VA_BASE, av_bytes)
        for addr, name in (
            (0x635DD420, "avcam_osal_snd_sync_direct"),
            (0x635DD4C8, "avcam_osal_snd_msg"),
            (0x635DD458, "avcam_osal_valloc_msg_wait"),
            (0x635DD490, "avcam_osal_free_msg"),
            (0x635DD4AC, "avcam_osal_rcv_msg_tmo"),
        ):
            self._avcam_handlers[addr] = name

    def _map_runtime_arenas(self) -> None:
        for base, sz in (
            (STACK_BASE, STACK_SIZE),
            (SCRATCH_BASE, SCRATCH_SIZE),
            (ARENA_BASE, ARENA_SIZE),
            (TLS_BASE, TLS_SIZE),
            (BUMP_HEAP_BASE, BUMP_HEAP_SIZE),
            (MMAP_BASE, MMAP_SIZE),
            (PLT_STUB_BASE, PLT_STUB_SIZE),
            (KUSER_PAGE, 0x1000),
            (SENTINEL, 0x1000),
        ):
            self._safe_map(base, sz)

        self.uc.mem_write(KUSER_PAGE + 0xFA0, ipc_mod._KUSER_MB)
        self.uc.mem_write(KUSER_PAGE + 0xFC0, ipc_mod._KUSER_CMPXCHG)
        self.uc.mem_write(KUSER_PAGE + 0xFE0, ipc_mod._KUSER_GET_TLS)

        for s, e in self._mapped_ranges:
            for p in range(s, e, 0x1000):
                self._baseline_pages[p >> 12] = bytes(self.uc.mem_read(p, 0x1000))

    def _patch_live_got_and_plt(self) -> None:
        """Resolve .rel.plt / .rel.dyn slots across loaded .so libraries; fail-closed on unbound."""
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
            "pthread_cond_init",
            "pthread_cond_destroy",
            "pthread_cond_signal",
            "pthread_cond_broadcast",
            "pthread_cond_wait",
            "pthread_cond_timedwait",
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
                            target = get_stub(name)
                            self.uc.mem_write(slot_va, struct.pack("<I", target))
                        elif name in self._global_exports:
                            if so_name == "libmpr.so":
                                cur = struct.unpack("<I", self.uc.mem_read(slot_va, 4))[0]
                                if cur == 0 or (self.mpr_base <= cur < self.mpr_base + 0xC00000):
                                    self.uc.mem_write(slot_va, struct.pack("<I", self._global_exports[name]))
                            else:
                                self.uc.mem_write(slot_va, struct.pack("<I", self._global_exports[name]))
                        elif sym["st_shndx"] == "SHN_UNDEF" and so_name == "libmpr.so":
                            self.uc.mem_write(slot_va, struct.pack("<I", get_unbound()))

        for s, e in self._mapped_ranges:
            for p in range(s, e, 0x1000):
                self._baseline_pages[p >> 12] = bytes(self.uc.mem_read(p, 0x1000))

    def _init_original_loggers(self, logger_init_vas: list[int]) -> int:
        """Execute original libmpr.so ring_init (0x7cbd80) and 0x7cb0a4 subsystem logger initializers."""
        self._safe_map(LOG_POOL_BASE, 16 * 0x10000, UC_PROT_READ | UC_PROT_WRITE)
        tbl_va = self.mpr_base + 0x00CE91A0
        for slot in range(15):
            buf_va = LOG_POOL_BASE + slot * 0x10000
            self.uc.mem_write(tbl_va + slot * 0x20, struct.pack("<III", buf_va, 0x8000, buf_va))

        self.uc.mem_write(STACK_BASE, self._zero_stack)
        self.uc.mem_write(TLS_BASE, self._zero_tls)
        self.uc.mem_write(TLS_TID_ADDR, struct.pack("<II", 1, 1))
        self.dirty.clear()
        self._exec_one(0x007CBD80, (0, 0, 0, 0), mode="T", budget=RUN_BUDGET)
        flag_va = self.mpr_base + 0x00CEC920
        self.uc.mem_write(flag_va, b"\x01")
        for pg in self.dirty:
            self._baseline_pages[pg] = bytes(self.uc.mem_read(pg << 12, 0x1000))
        self.dirty.clear()
        for p in range(LOG_POOL_BASE, LOG_POOL_BASE + 16 * 0x10000, 0x1000):
            self._baseline_pages[p >> 12] = bytes(self.uc.mem_read(p, 0x1000))
        self._baseline_pages[tbl_va >> 12] = bytes(self.uc.mem_read(tbl_va & ~0xFFF, 0x1000))
        self._baseline_pages[flag_va >> 12] = bytes(self.uc.mem_read(flag_va & ~0xFFF, 0x1000))

        ok_set: set[int] = set()
        for fva in logger_init_vas:
            self.uc.mem_write(STACK_BASE, self._zero_stack)
            self.uc.mem_write(TLS_BASE, self._zero_tls)
            self.uc.mem_write(TLS_TID_ADDR, struct.pack("<II", 1, 1))
            self.uc.mem_write(ARENA_BASE, self._zero_arena[:0x10000])
            self.dirty.clear()
            st = self._exec_one(fva, (0, 0, 0, 0), mode="T", budget=RUN_BUDGET)
            if st == "R":
                ok_set.add(fva)
                for pg in self.dirty:
                    self._baseline_pages[pg] = bytes(self.uc.mem_read(pg << 12, 0x1000))
            else:
                for pg in self.dirty:
                    base_bytes = self._baseline_pages.get(pg)
                    if base_bytes is not None:
                        self.uc.mem_write(pg << 12, base_bytes)
            self.dirty.clear()

        for fva in logger_init_vas:
            if fva in ok_set:
                continue
            self.uc.mem_write(STACK_BASE, self._zero_stack)
            self.uc.mem_write(TLS_BASE, self._zero_tls)
            self.uc.mem_write(TLS_TID_ADDR, struct.pack("<II", 1, 1))
            self.uc.mem_write(ARENA_BASE, self._deep_blob)
            self.uc.mem_write(STACK_INIT, self._stack_deep_args)
            self.dirty.clear()
            st = self._exec_one(
                fva,
                (ARENA_BASE, ARENA_BASE + 4096, ARENA_BASE + 8192, ARENA_BASE + 12288),
                mode="T",
                budget=RUN_BUDGET,
            )
            if st == "R":
                ok_set.add(fva)
                for pg in self.dirty:
                    self._baseline_pages[pg] = bytes(self.uc.mem_read(pg << 12, 0x1000))
            else:
                for pg in self.dirty:
                    base_bytes = self._baseline_pages.get(pg)
                    if base_bytes is not None:
                        self.uc.mem_write(pg << 12, base_bytes)
            self.dirty.clear()
        ok = len(ok_set)
        self._alloc_base = _align_up(self._alloc_ptr + 0x10000, 0x1000)
        self._alloc_ptr = self._alloc_base
        return ok

    def _setup_hooks(self) -> None:
        self.uc.hook_add(UC_HOOK_MEM_WRITE, self._on_mem_write)
        self.uc.hook_add(UC_HOOK_MEM_INVALID, self._on_mem_invalid)
        self.uc.hook_add(UC_HOOK_INTR, self._on_intr)
        self.uc.hook_add(UC_HOOK_CODE, self._on_code)

    def _prepare_blobs(self, vtables: list[int]) -> None:
        self._zero_arena = bytes(ARENA_SIZE)
        self._zero_scratch = bytes(SCRATCH_SIZE)
        self._zero_stack = bytes(STACK_SIZE)
        self._zero_tls = bytes(TLS_SIZE)
        self._ptr1_blob = struct.pack("<I", SCRATCH_BASE) * (obj.NUM_OBJS * obj.OBJ_SIZE // 4)
        vt_buf = bytearray(self._ptr1_blob)
        vt = self.mpr_base + DEFAULT_MMGR_VTABLE
        for i in range(obj.NUM_OBJS):
            struct.pack_into("<I", vt_buf, i * obj.OBJ_SIZE, vt)
        self._vtable_blob = bytes(vt_buf)
        self._self_blob = bytearray(obj.NUM_OBJS * obj.OBJ_SIZE)
        for i in range(obj.NUM_OBJS):
            addr = ARENA_BASE + i * obj.OBJ_SIZE
            for off in range(0, obj.OBJ_SIZE, 4):
                struct.pack_into("<I", self._self_blob, i * obj.OBJ_SIZE + off, addr)
        self._self_blob_bytes = bytes(self._self_blob)
        self._stack_zero_args = b"\x00" * 64
        self._stack_ptr_args = struct.pack("<16I", *([ARENA_BASE + 4 * obj.OBJ_SIZE] * 16))
        deep_sz = 4096
        deep_cnt = 32
        deep_buf = bytearray(deep_sz * deep_cnt)
        for i in range(deep_cnt):
            nxt = ARENA_BASE + ((i + 1) % deep_cnt) * deep_sz
            for off in range(0, deep_sz, 4):
                struct.pack_into("<I", deep_buf, i * deep_sz + off, nxt)
            struct.pack_into("<I", deep_buf, i * deep_sz, vt)
        self._deep_blob = bytes(deep_buf)
        self._stack_deep_args = struct.pack("<16I", *([ARENA_BASE + 4 * deep_sz] * 16))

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
            r2 = uc.reg_read(UC_ARM_REG_R2)
            r3 = uc.reg_read(UC_ARM_REG_R3)
            if r7 == 4 and r0 in (1, 2):
                self.svc_used.append(4)
                uc.reg_write(UC_ARM_REG_R0, r2)
                return
            if r7 in NON_IO_EXTRA_SVCS:
                self.svc_used.append(r7)
                uc.reg_write(UC_ARM_REG_R0, 0)
                return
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
            if r1 == 0x8000000A:
                qid = 0
                if r2:
                    try:
                        qid, sub = struct.unpack("<II", self.uc.mem_read(r2, 8))
                        if sub:
                            out_ptr, sz = struct.unpack("<II", self.uc.mem_read(sub, 8))
                            buf = self._alloc(max(sz, 64))
                            if out_ptr and buf:
                                self.uc.mem_write(out_ptr, struct.pack("<I", buf))
                    except UcError:
                        pass
                self.ioctl_events.append({"fd": r0, "request": f"0x{r1:08x}", "qid": f"0x{qid:08x}"})
                self.uc.reg_write(UC_ARM_REG_R0, 0)
            elif r1 in (0x80000004, 0x80000005, 0x80000006, 0x80000007, 0x8000000B):
                qid = 0
                if r2:
                    try:
                        qid = struct.unpack("<I", self.uc.mem_read(r2, 4))[0]
                    except UcError:
                        pass
                self.ioctl_events.append({"fd": r0, "request": f"0x{r1:08x}", "qid": f"0x{qid:08x}"})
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
            "pthread_cond_init", "pthread_cond_destroy", "pthread_cond_signal",
            "pthread_cond_broadcast", "pthread_cond_wait", "pthread_cond_timedwait",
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
        ctor_va: int | None = None,
        class_vtable: int | None = None,
    ) -> tuple[str, bool, bool]:
        uc = self.uc
        self.brk_ptr = BUMP_HEAP_BASE
        self.mmap_ptr = MMAP_BASE
        self._alloc_ptr = self._alloc_base
        self.svc_used.clear()
        self.dirty.clear()

        if profile == "obj-ptr1":
            uc.mem_write(ARENA_BASE, self._ptr1_blob)
        elif profile == "obj-deep-graph":
            uc.mem_write(ARENA_BASE, self._deep_blob)
            if class_vtable:
                for i in range(32):
                    uc.mem_write(ARENA_BASE + i * 4096, struct.pack("<I", self.mpr_base + class_vtable))
        elif profile in ("obj-vtable", "stateful-cpp"):
            uc.mem_write(ARENA_BASE, self._vtable_blob)
            if class_vtable:
                vt_bytes = struct.pack("<I", self.mpr_base + class_vtable)
                for i in range(obj.NUM_OBJS):
                    uc.mem_write(ARENA_BASE + i * obj.OBJ_SIZE, vt_bytes)
        elif profile in ("this-obj-zero", "obj-zero", "args-zero"):
            uc.mem_write(ARENA_BASE, self._zero_arena[: obj.NUM_OBJS * obj.OBJ_SIZE])
        else:
            uc.mem_write(ARENA_BASE, self._self_blob_bytes)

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
        elif profile == "obj-deep-graph":
            regs = (
                ARENA_BASE,
                ARENA_BASE + 4096,
                ARENA_BASE + 8192,
                ARENA_BASE + 12288,
            )
            uc.mem_write(STACK_INIT, self._stack_deep_args)
        else:
            regs = (
                ARENA_BASE,
                ARENA_BASE + obj.OBJ_SIZE,
                ARENA_BASE + 2 * obj.OBJ_SIZE,
                ARENA_BASE + 3 * obj.OBJ_SIZE,
            )
            uc.mem_write(STACK_INIT, self._stack_ptr_args)

        if profile == "stateful-cpp" and ctor_va is not None and ctor_va != va:
            ctor_code = self._exec_one(ctor_va, regs, mode="T", budget=40_000)
            if ctor_code != "R":
                uc.mem_write(ARENA_BASE, self._vtable_blob)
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


def _init_worker(tree_str: str, snap_str: str, vtables: list[int], logger_init_vas: list[int]) -> None:
    _WORKER_STATE["mach"] = LiveSnapshotMachine(Path(tree_str), Path(snap_str), vtables, logger_init_vas)


def _run_batch(batch: list[tuple[int, str, int | None, int | None]]) -> list[tuple[int, str, bool, bool]]:
    mach: LiveSnapshotMachine = _WORKER_STATE["mach"]
    results: list[tuple[int, str, bool, bool]] = []
    for va, mode, ctor_va, cls_vt in batch:
        codes: list[str] = []
        any_svc = False
        any_unbound = False
        for prof in PROFILES:
            code, used_svc, hit_unb = mach.run_profile(va, prof, mode=mode, ctor_va=ctor_va, class_vtable=cls_vt)
            codes.append(code)
            any_svc = any_svc or used_svc
            any_unbound = any_unbound or hit_unb
        results.append((va, "".join(codes), any_svc, any_unbound))
    return results


def sanity_check_live_snapshot(
    mach: LiveSnapshotMachine,
    qemu_live_vas: set[int],
    static_funcs: dict[int, dag.StaticFuncInfo],
    limit: int = 10,
) -> dict[str, Any]:
    """Sanity-check LiveSnapshotMachine on 10 live-QEMU-executed functions before full sweep."""
    candidates = [va for va in sorted(qemu_live_vas) if va in static_funcs][:limit]
    rows: list[dict[str, Any]] = []
    any_clean = 0
    for va in candidates:
        mode = static_funcs[va].mode
        codes = [mach.run_profile(va, p, mode=mode)[0] for p in PROFILES]
        outs = "".join(codes)
        if "R" in outs:
            any_clean += 1
        rows.append({"va": f"0x{va:08x}", "mode": mode, "outcomes": outs})
    return {
        "tested": len(rows),
        "passed_any_r": any_clean,
        "samples": rows,
    }


def classify_live_target(
    va: int,
    outcomes: str,
    used_svc: bool,
    hit_unbound: bool,
    qemu_live_vas: set[int],
    live_dag_closed_vas: set[int],
) -> tuple[str, str]:
    """Fail-closed E0886 classification (zero fabricated returns)."""
    if va in qemu_live_vas:
        return ("S", "QEMU_LIVE")
    if hit_unbound or "U" in outcomes or "V" in outcomes:
        return ("L", "NONE")
    clean = outcomes.count("R")
    ptr_clean = len(outcomes) >= 6 and outcomes[3] == "R" and outcomes[4] == "R" and outcomes[5] == "R"
    if ptr_clean and clean >= 3:
        return ("S", "LIVE_SNAPSHOT_REPLAY")
    if len(outcomes) >= 6 and clean >= 3 and outcomes_has_stateful(outcomes):
        return ("S", "LIVE_SNAPSHOT_REPLAY")
    if va in live_dag_closed_vas:
        return ("S", "LIVE_DAG_CLOSED")
    if clean >= 2:
        return ("D", "LIVE_SNAPSHOT_PARTIAL")
    return ("L", "NONE")


def compute_live_dag_closure(
    funcs: dict[int, dag.StaticFuncInfo],
    sccs: list[list[int]],
    seed_spec_ready: set[int],
    blocked_vas: set[int],
) -> set[int]:
    """Bottom-up Tarjan SCC closure seeded with E2745+E2751+E9655+E9658+QEMU_LIVE+LIVE_SNAPSHOT_REPLAY."""
    closed: set[int] = set(seed_spec_ready)
    newly_closed: set[int] = set()
    for scc in sccs:
        scc_set = set(scc)
        if scc_set <= closed:
            continue
        ok = True
        for va in scc:
            if va in closed:
                continue
            if va in blocked_vas:
                ok = False
                break
            info = funcs[va]
            if info.unbound_calls or info.has_indirect_call or info.has_indirect_branch or info.has_svc:
                ok = False
                break
            for callee in info.callees_internal:
                if callee in scc_set:
                    continue
                if callee not in closed:
                    ok = False
                    break
            if not ok:
                break
        if ok:
            for va in scc_set:
                if va not in closed:
                    newly_closed.add(va)
            closed.update(scc_set)
    return newly_closed


def load_all_prior_states(
    map_dir: Path,
    shards_dir: Path,
) -> tuple[dict[int, dict[str, Any]], dict[int, str], set[int]]:
    """Load remaining non-SPEC_READY exports, M9R states (D/L), and all prior SPEC_READY VAs."""
    decompiled_exports: dict[int, dict[str, Any]] = {}
    for sp in sorted(shards_dir.glob("*.json")):
        d = json.loads(sp.read_text(encoding="utf-8"))
        shard_id = d.get("domain", sp.stem.split("_")[0])
        for ex in d.get("exports", []):
            if ex.get("state") == "DECOMPILED":
                va = int(ex["vaddr"], 16)
                decompiled_exports[va] = {
                    "va": va,
                    "symbol": ex["symbol"],
                    "shard": shard_id,
                    "shard_file": sp.name,
                    "vaddr": ex["vaddr"],
                }

    spec_ready_m9r: set[int] = set()
    for r in specs.internal_rows_of(map_dir):
        if r.get("state") == "SPEC_READY":
            spec_ready_m9r.add(int(r["va"], 16))
    idx_e2751 = json.loads((map_dir / specs.LINKED_INTERNAL_INDEX).read_text(encoding="utf-8"))
    for part in idx_e2751["parts"]:
        for line in (map_dir / part["file"]).read_text(encoding="utf-8").splitlines():
            if line.strip():
                row = json.loads(line)
                if row[1] == "S":
                    spec_ready_m9r.add(int(row[0], 16))

    deep_d: set[int] = set()
    for p in sorted(map_dir.glob("linked-internal-deep-*.jsonl")):
        for line in p.read_text(encoding="utf-8").splitlines():
            if line.strip():
                deep_d.add(int(json.loads(line)[0], 16))

    m9r_states: dict[int, str] = {}
    for p in sorted(map_dir.glob("linked-internal-object-*.jsonl")):
        for line in p.read_text(encoding="utf-8").splitlines():
            if line.strip():
                row = json.loads(line)
                va = int(row[0], 16)
                m9r_states[va] = "D" if va in deep_d else row[1]
    for part in idx_e2751["parts"]:
        for line in (map_dir / part["file"]).read_text(encoding="utf-8").splitlines():
            if line.strip():
                row = json.loads(line)
                va = int(row[0], 16)
                if row[1] != "S":
                    m9r_states[va] = row[1]
    tail_path = map_dir / specs.TAIL_WITNESS_LEDGER
    if tail_path.exists():
        for line in tail_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                row = json.loads(line)
                m9r_states[int(row[0], 16)] = row[1]
    for r in specs.internal_rows_of(map_dir):
        va = int(r["va"], 16)
        if va not in spec_ready_m9r and va not in m9r_states:
            m9r_states[va] = "D" if r.get("state") == "DECOMPILED" else "L"

    for p in sorted(map_dir.glob("linked-internal-dag-*.jsonl")):
        for line in p.read_text(encoding="utf-8").splitlines():
            if line.strip():
                row = json.loads(line)
                va = int(row[0], 16)
                st = row[1]
                if st == "S":
                    spec_ready_m9r.add(va)
                    m9r_states.pop(va, None)
                elif st == "D" and va in m9r_states:
                    m9r_states[va] = "D"

    return decompiled_exports, m9r_states, spec_ready_m9r


def _evaluate_abi_items(
    shards_dir: Path,
    qemu_live_vas: set[int],
    ipc_probes: dict[str, Any],
) -> list[dict[str, Any]]:
    """Determine which of the 6 DECOMPILED abi_items have direct QEMU_LIVE execution proof."""
    probe_map = {
        "osal-uipc-bridge": ("avcam_ipc",),
        "fea-core-lifecycle": ("feacore_recstop", "feacore_crank"),
        "mpr-if-command-bus": ("mprif_recstate", "mprif_unload", "mprif_region"),
        "wfs-fsys-io-contract": ("wfs_sep", "wfs_del"),
        "xavc-multiplex-abi": ("xavc_mgr", "mp4_div"),
        "ifo-metadata-abi": ("ifo_lastclip",),
    }
    promoted: list[dict[str, Any]] = []
    for sp in sorted(shards_dir.glob("*.json")):
        d = json.loads(sp.read_text(encoding="utf-8"))
        dom = d.get("domain", sp.stem.split("_")[0])
        live_exp = [
            ex["symbol"]
            for ex in d.get("exports", [])
            if (int(ex["vaddr"], 16) in qemu_live_vas)
        ]
        for abi in d.get("abi_items", []):
            if abi.get("state") != "DECOMPILED":
                continue
            aid = abi["id"]
            probes = probe_map.get(aid, ())
            probe_hits = {p: int(ipc_probes.get(p, 0)) for p in probes if int(ipc_probes.get(p, 0)) > 0}
            if probe_hits or live_exp:
                promoted.append({
                    "id": aid,
                    "domain": dom,
                    "shard_file": sp.name,
                    "probe_hits": probe_hits,
                    "live_exports_count": len(live_exp),
                })
    return promoted


def run_promotion(
    tree: Path | None = None,
    cov_path: Path = DEFAULT_COV_PATH,
    snapshot_dir: Path = DEFAULT_SNAPSHOT_DIR,
    jobs: int = 8,
    limit: int | None = None,
    write_outputs: bool = True,
) -> dict[str, Any]:
    """Run QEMU_LIVE + LiveSnapshotMachine + LIVE_DAG_CLOSED promotion pipeline."""
    fw_dev_dir = dag.resolve_firmware_tree(tree)
    mpr_path = fw_dev_dir / "nflasha15_unpacked" / "lib" / "libmpr.so"
    mpr_data = mpr_path.read_bytes()
    mpr_sha = hashlib.sha256(mpr_data).hexdigest()

    secs = img_scan.parse_sections(mpr_data)
    text_sec = secs[".text"]
    text_end = text_sec.addr + text_sec.size
    exidx_vas = img_scan.decode_exidx_functions(mpr_data, secs)
    vtables, ctors = dag._scan_vtables_and_ctors(mpr_path)

    image = linked.LinkedImage(fw_dev_dir, "libmpr.so")
    static_funcs = dag.disassemble_all_functions(image, exidx_vas, text_end)
    sccs = dag.compute_tarjan_sccs(static_funcs)

    cov_doc = json.loads(cov_path.read_text(encoding="utf-8"))
    rel_pcs = cov_doc.get("rel_pcs", {})
    ipc_probes = cov_doc.get("ipc_probe_hits") or cov_doc.get("ipc_probes") or {}
    qemu_live_vas = map_rel_pcs_to_exidx(rel_pcs, exidx_vas, text_end)

    decompiled_exports, m9r_states, spec_ready_m9r = load_all_prior_states(MAP_DIR, SHARDS_DIR)
    decompiled_tags, tag_to_fns = load_tag_consumer_map(MAP_DIR, SHARDS_DIR, mpr_data, exidx_vas)

    logger_init_set: set[int] = set()
    for _off in range(0x160000, min(len(mpr_data) - 3, 0xB00000), 2):
        _hw1, _hw2 = struct.unpack_from("<HH", mpr_data, _off)
        if (_hw1 & 0xF800) == 0xF000 and (_hw2 & 0xD000) == 0xD000:
            _s = (_hw1 >> 10) & 1
            _j1 = (_hw2 >> 13) & 1
            _j2 = (_hw2 >> 11) & 1
            _i1 = (~(_j1 ^ _s)) & 1
            _i2 = (~(_j2 ^ _s)) & 1
            _imm = (_s << 24) | (_i1 << 23) | (_i2 << 22) | ((_hw1 & 0x3FF) << 12) | ((_hw2 & 0x7FF) << 1)
            if _s:
                _imm -= 1 << 25
            if ((_off + 4 + _imm) & 0xFFFFFFFF) == 0x007CB0A4:
                _idx = bisect.bisect_right(exidx_vas, _off) - 1
                if _idx >= 0:
                    logger_init_set.add(exidx_vas[_idx])
    logger_init_vas = sorted(logger_init_set)

    mach = LiveSnapshotMachine(fw_dev_dir, snapshot_dir, vtables, logger_init_vas)
    sanity = sanity_check_live_snapshot(mach, qemu_live_vas, static_funcs, limit=10)
    if sanity["tested"] == 0:
        raise RuntimeError("LiveSnapshotMachine sanity check found 0 testable QEMU_LIVE functions")

    tag_consumer_vas = {fn for fns in tag_to_fns.values() for fn in fns}
    all_candidate_vas = sorted(
        (set(decompiled_exports.keys()) | set(m9r_states.keys()) | tag_consumer_vas) - spec_ready_m9r
    )
    replay_vas = [va for va in all_candidate_vas if va not in qemu_live_vas]
    if limit is not None:
        replay_vas = replay_vas[:limit]

    class_vtables = _scan_rodata_class_vtables(mpr_path, mpr_data, secs)

    work_items: list[tuple[int, str, int | None, int | None]] = []
    for va in replay_vas:
        info = static_funcs.get(va)
        mode = info.mode if info else "T"
        ctor_va = None
        cls_vt = None
        if va in decompiled_exports:
            cls = dag.parse_cpp_class_name(decompiled_exports[va]["symbol"])
            if cls:
                ctor_va = ctors.get(cls)
                cls_vt = class_vtables.get(cls)
        work_items.append((va, mode, ctor_va, cls_vt))

    results: dict[int, tuple[str, bool, bool]] = {}
    if jobs <= 1 or len(work_items) < 64:
        for va, mode, ctor_va, cls_vt in work_items:
            codes: list[str] = []
            any_svc = False
            any_unb = False
            for prof in PROFILES:
                c, sv, unb = mach.run_profile(va, prof, mode=mode, ctor_va=ctor_va, class_vtable=cls_vt)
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
            initargs=(str(fw_dev_dir), str(snapshot_dir), vtables, logger_init_vas),
        ) as pool:
            for batch_res in pool.map(_run_batch, batches):
                for va, outs, any_svc, any_unb in batch_res:
                    results[va] = (outs, any_svc, any_unb)

    live_replay_vas: set[int] = set()
    blocked_vas: set[int] = set()
    for va, (outs, _sv, hit_unb) in results.items():
        if hit_unb or "U" in outs or "V" in outs:
            blocked_vas.add(va)
            continue
        clean = outs.count("R")
        ptr_clean = len(outs) >= 6 and outs[3] == "R" and outs[4] == "R" and outs[5] == "R"
        if (ptr_clean and clean >= 3) or (
            len(outs) >= 6 and clean >= 3 and outcomes_has_stateful(outs)
        ):
            live_replay_vas.add(va)

    seed_spec_ready = set(spec_ready_m9r) | set(qemu_live_vas) | live_replay_vas
    for sp in sorted(SHARDS_DIR.glob("*.json")):
        d = json.loads(sp.read_text(encoding="utf-8"))
        for ex in d.get("exports", []):
            if ex.get("state") == "SPEC_READY":
                seed_spec_ready.add(int(ex["vaddr"], 16))

    live_dag_closed_vas = compute_live_dag_closure(static_funcs, sccs, seed_spec_ready, blocked_vas)

    promoted_vas: set[int] = set(qemu_live_vas) | live_replay_vas | live_dag_closed_vas
    exports_promoted: list[dict[str, Any]] = []
    m9r_rows: list[list[Any]] = []
    proof_counts: Counter[str] = Counter()
    m9r_d_to_s = 0
    m9r_l_to_s = 0
    m9r_l_to_d = 0

    eval_vas = sorted((set(decompiled_exports.keys()) | set(m9r_states.keys())) - spec_ready_m9r)
    if limit is not None:
        eval_vas = [v for v in eval_vas if v in qemu_live_vas or v in results]

    for va in eval_vas:
        outs, any_svc, any_unb = results.get(va, ("QEMU6", False, False))
        new_state, proof_cls = classify_live_target(
            va, outs, any_svc, any_unb, qemu_live_vas, live_dag_closed_vas
        )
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

    tags_promoted: list[dict[str, Any]] = []
    for tstr, fns in sorted(tag_to_fns.items()):
        for fn in fns:
            if fn in promoted_vas:
                pcls = (
                    "QEMU_LIVE"
                    if fn in qemu_live_vas
                    else ("LIVE_SNAPSHOT_REPLAY" if fn in live_replay_vas else "LIVE_DAG_CLOSED")
                )
                tags_promoted.append({
                    "tag": tstr,
                    "domain": decompiled_tags[tstr]["domain"],
                    "shard_file": decompiled_tags[tstr]["shard_file"],
                    "consumer_va": f"0x{fn:08x}",
                    "proof_class": pcls,
                })
                proof_counts[f"tag:{pcls}"] += 1
                break

    abi_promoted = _evaluate_abi_items(SHARDS_DIR, qemu_live_vas, ipc_probes)
    for _ab in abi_promoted:
        proof_counts["abi:QEMU_LIVE"] += 1

    summary: dict[str, Any] = {
        "evidence": EVIDENCE,
        "library": LIBRARY,
        "image_sha256": mpr_sha,
        "cov_json_sha256": sha256_file(cov_path),
        "im_maps_sha256": sha256_file(snapshot_dir / "im_maps.txt"),
        "libmpr_rw_live_sha256": sha256_file(snapshot_dir / "libmpr_rw_live.bin"),
        "libmpr_bss_live_sha256": sha256_file(snapshot_dir / "libmpr_bss_live.bin") if (snapshot_dir / "libmpr_bss_live.bin").is_file() else "",
        "im_heap_live_sha256": sha256_file(snapshot_dir / "im_heap_live.bin"),
        "im_extra_pages_sha256": sha256_file(snapshot_dir / "im_extra_pages.bin") if (snapshot_dir / "im_extra_pages.bin").is_file() else "",
        "original_logger_inits_ok": mach.logger_inits_ok,
        "original_logger_inits_total": len(logger_init_vas),
        "qemu_live_tb_pcs": len(rel_pcs),
        "qemu_live_exidx_funcs": len(qemu_live_vas),
        "live_snapshot_sanity": sanity,
        "abi_promoted_spec_ready": len(abi_promoted),
        "exports_promoted_spec_ready": len(exports_promoted),
        "tags_promoted_spec_ready": len(tags_promoted),
        "m9r_decompiled_to_spec_ready": m9r_d_to_s,
        "m9r_located_to_spec_ready": m9r_l_to_s,
        "m9r_total_spec_ready_promoted": m9r_d_to_s + m9r_l_to_s,
        "m9r_located_to_decompiled": m9r_l_to_d,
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
            fname = f"{QEMU_PART_PREFIX}{part_idx:02d}.jsonl"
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

        for old_p in MAP_DIR.glob(f"{QEMU_PART_PREFIX}*.jsonl"):
            old_p.unlink()

        for row in m9r_rows:
            ln = json.dumps(row, separators=(",", ":"))
            if cur_bytes + len(ln) + 1 > MAX_PART_BYTES and cur_lines:
                flush_part()
            cur_lines.append(ln)
            cur_bytes += len(ln) + 1
        flush_part()

        qemu_index = {
            **summary,
            "profiles": list(PROFILES),
            "columns": ["va", "state", "proof_class", "size", "insns", "mode", "callees_sample", "body_sha256", "outcomes"],
            "parts": parts,
        }
        (MAP_DIR / QEMU_INDEX_NAME).write_text(json.dumps(qemu_index, indent=2) + "\n", encoding="utf-8")

        abi_ids_prom = {a["id"] for a in abi_promoted}
        exp_vas_prom = {e["vaddr"] for e in exports_promoted}
        tag_names_prom = {t["tag"] for t in tags_promoted}

        for sp in sorted(SHARDS_DIR.glob("*.json")):
            sd = json.loads(sp.read_text(encoding="utf-8"))
            changed = False
            for ab in sd.get("abi_items", []):
                if ab["id"] in abi_ids_prom and ab.get("state") == "DECOMPILED":
                    ab["state"] = "SPEC_READY"
                    ab.setdefault("evidence", [])
                    if EVIDENCE not in ab["evidence"]:
                        ab["evidence"].append(EVIDENCE)
                    changed = True
            for ex in sd.get("exports", []):
                if ex["vaddr"] in exp_vas_prom and ex.get("state") == "DECOMPILED":
                    ex["state"] = "SPEC_READY"
                    ex.setdefault("evidence", [])
                    if EVIDENCE not in ex["evidence"]:
                        ex["evidence"].append(EVIDENCE)
                    changed = True
            for tg in sd.get("tags", []):
                if tg["tag"] in tag_names_prom and tg.get("state") == "DECOMPILED":
                    tg["state"] = "SPEC_READY"
                    tg.setdefault("evidence", [])
                    if EVIDENCE not in tg["evidence"]:
                        tg["evidence"].append(EVIDENCE)
                    changed = True
            if sd.get("domain") == "M9R":
                fblock = sd["functions"]
                fblock["located"] = int(fblock["located"]) - (m9r_l_to_s + m9r_l_to_d)
                fblock["decompiled"] = int(fblock["decompiled"]) - m9r_d_to_s + m9r_l_to_d
                fblock["spec_ready"] = int(fblock["spec_ready"]) + (m9r_d_to_s + m9r_l_to_s)
                changed = True
            if changed:
                sp.write_text(json.dumps(sd, indent=2) + "\n", encoding="utf-8")

        receipt = {
            **summary,
            "abi_promoted": abi_promoted,
            "exports_promoted": exports_promoted,
            "tags_promoted": tags_promoted,
            "ledger_index": QEMU_INDEX_NAME,
            "ledger_parts": parts,
        }
        DEFAULT_RECEIPT_PATH.parent.mkdir(parents=True, exist_ok=True)
        DEFAULT_RECEIPT_PATH.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")

    return summary


def outcomes_has_stateful(outcomes: str) -> bool:
    return any(outcomes[i] == "R" for i in range(5, len(outcomes))) and (outcomes[4] == "R" or outcomes[3] == "R")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="E9660 live QEMU + im.elf snapshot promoter")
    parser.add_argument("--tree", type=Path, default=None, help="Path to 0700_part_image/dev")
    parser.add_argument("--cov", type=Path, default=DEFAULT_COV_PATH, help="Path to qemu_live_cov.json")
    parser.add_argument("--snapshot-dir", type=Path, default=DEFAULT_SNAPSHOT_DIR, help="Path to im_snapshot dir")
    parser.add_argument("--jobs", type=int, default=8, help="Worker process count")
    parser.add_argument("--limit", type=int, default=None, help="Optional limit for smoke runs")
    parser.add_argument("--dry-run", action="store_true", help="Do not write ledgers, shards, or receipt")
    args = parser.parse_args(argv)
    summary = run_promotion(
        tree=args.tree,
        cov_path=args.cov,
        snapshot_dir=args.snapshot_dir,
        jobs=args.jobs,
        limit=args.limit,
        write_outputs=not args.dry_run,
    )
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
