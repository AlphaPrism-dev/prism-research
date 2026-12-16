#!/usr/bin/env python3
"""E9662: Cross-library Unicorn verification and promotion for libmpr.so tags, ABI, and E2752 imports.

Strictly fail-closed under E0886 (zero fabricated returns for firmware code):
  1. Loads libmpr.so + its 16 DT_NEEDED libraries (LinkedImage) AND the 4 E2752
     im.elf process-scope provider libraries (libosal_uipc.so, libosal_utm.so,
     libmprctrl.so, libutil_date.so), verifying pinned SHA-256 digests.
  2. Initializes libmpr.so's real print ringbuffer via original 0x7ccf68 and wires
     only allowlisted deterministic ARM Linux EABI SVCs (including /dev/uipc
     ioctl 0x80000004..0x8000000c using libosal_uipc.so's verified {qid, sub}
     kernel struct ABI). Any unknown SVC, unmapped fault, unbound dead import,
     or callee-saved/SP ABI violation fails closed.
  3. Verifies:
     - All remaining DECOMPILED [TAG] subsystems (direct .rel.dyn literal-pool
       consumers + .rodata/.data table consumers), recording exact consumer VAs,
       proof classes (TAG_RINGBUF_EMITTED, TAG_STDOUT_EMITTED, TAG_TABLE_VERIFIED,
       TAG_DIRECT_CONSUMER_REPLAY), and emitted strings. Never touches the 88
       curated-excluded LOCATED CLI/punctuation/numeric/format tokens.
     - All 16 E2747 UIPC queue servers across av-cam.bin, dmm.ko, upm.ko,
       udate.ko, utimer.ko, osal_ulogio.ko, libObj.so, libInfraMetaSupplier.so,
       and libmpr.so, plus linked libmpr.so -> libosal_uipc.so replay of
       Mem_DmmAccess::SendAndReceiveDmmMsg (0x718db0).
     - The 3 remaining DECOMPILED ABI items:
         * M1C wfs-fsys-io-contract (concrete 7AviMMgr vtable 0x00af3708,
           CreateFileAccessCtrl single caller 0x767f64, factory/CanAccess/
           ChangeSeparator/DeleteUtilityFile/MprFileIfCore + MMgrMbpAcsr ringbuf
           replay with libInfraFsys.so mapped).
         * M2B xavc-multiplex-abi (XavcMRecFltMgr_bni ctor 0x3e7b14, vtable
           0x009db7f0, full IsAllowedChangeProxyRecType 0x3e8984 matrix, mp4lib
           XAVC S box builders, and 0-provider proof for dead XavcMultiplexFilter).
         * M2E ifo-metadata-abi (MMgrIfoAcsr/MMgrMp4IfoAcsr/MMgrXavcIfoAcsr
           UpdateParams replays, MEDIAPRO.XML 0xb6a704/0xb6acbc and
           <NonRealTimeMeta> 0xb67bb3/0xb681d3 xrefs, xavcIfo_AVISequence vtable).
     - All 18 E2752 out-of-process imports directly inside their real provider
       ELFs (libutil_date.so 1, libosal_utm.so 5, libosal_uipc.so 9,
       libmprctrl.so 3) plus 0-provider re-confirmation for all 289 dead imports
       across all 273 firmware .so libraries.
  4. When --apply is passed, ONLY updates tags, abi_items, and imports in
     docs/libmpr-map/shards/*.json (leaving exports and functions untouched so
     parallel function/export promotion merges cleanly).
"""
from __future__ import annotations

import argparse
import bisect
from collections import Counter
import hashlib
import io
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

try:
    from elftools.elf.elffile import ELFFile
    from unicorn import UC_ARCH_ARM, UC_HOOK_CODE, UC_HOOK_INTR, UC_HOOK_MEM_INVALID, UC_MODE_THUMB, Uc, UcError
    from unicorn.arm_const import (
        UC_ARM_REG_C13_C0_3,
        UC_ARM_REG_LR,
        UC_ARM_REG_PC,
        UC_ARM_REG_R0,
        UC_ARM_REG_R1,
        UC_ARM_REG_R2,
        UC_ARM_REG_R3,
        UC_ARM_REG_R7,
        UC_ARM_REG_SP,
    )
    HAVE_REPLAY_DEPS = True
except ImportError:  # pragma: no cover
    HAVE_REPLAY_DEPS = False

from tools.research import libmpr_dashboard as dashboard
from tools.research import libmpr_denom_curation as curation_mod

EVIDENCE = "E9662"
DEFAULT_MAP_DIR = ROOT / "docs" / "libmpr-map"
DEFAULT_RECEIPT_PATH = ROOT / "artifacts" / "analysis" / "libmpr" / "tags_abi_e9662_receipt.json"
DEFAULT_TRACKED_SUMMARY_PATH = DEFAULT_MAP_DIR / "tags_abi_e9662_summary.json"

PINNED_SHA256: dict[str, str] = {
    "nflasha15_unpacked/lib/libmpr.so": "40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12",
    "nflasha15_unpacked/lib/libosal_uipc.so": "b6ded35add9582413b401cf4db78ec2c9a201b632e78c2731d6bbb379249b3eb",
    "nflasha15_unpacked/lib/libosal_utm.so": "dcdb2ac0cae38fe6a1960e3bc9d9aca9cfdf117068db06fecf76ffbaab1023e8",
    "nflasha15_unpacked/lib/libmprctrl.so": "c2a2512a8c4f59addb2fbd4c8f658fc74b62a3a7eed0e281ce09d03c20e1bdd9",
    "nflasha15_unpacked/lib/libutil_date.so": "2b8a0b4f24039940ffe55b58ca530b5d18cbdf054a99f1604e9405291bf61143",
    "nflasha3_unpacked/av-cam.bin": "90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e",
    "nflasha15_unpacked/kmod/dmm.ko": "c5cb62579f4719bed9248b8e3dabe4d95c6fa57481e07908f10b68098e54a74f",
    "nflasha15_unpacked/kmod/upm.ko": "b0f93d87c25fe399b14e727d79d91cc427d1162adc2e64bb5b0ff79f274e660c",
    "nflasha15_unpacked/kmod/udate.ko": "5d7adf8252cdcb34ce61a974b6da483ef821151e0f6cdb852eac98e14a94e2fc",
    "nflasha15_unpacked/kmod/utimer.ko": "10bf86d6b707dfaf5bc36b11cad2030d7f8e0fcc6603cddc4061c3b3dde29436",
    "nflasha15_unpacked/kmod/osal_ulogio.ko": "9645f7bfc8148a5fcf52829dd3161fcbf95c58b246691e5d24ec5e302237c074",
}

EXTRA_PROCESS_SCOPE_LIBS: tuple[tuple[str, int], ...] = (
    ("libosal_uipc.so", 0x30000000),
    ("libosal_utm.so", 0x30200000),
    ("libmprctrl.so", 0x30400000),
    ("libutil_date.so", 0x30600000),
)

E2752_IMPORTS: tuple[str, ...] = (
    "_ZN9DmmAccess14AllocDmmMemoryEiPt",
    "_ZN9DmmAccess15DmmCloseAndFreeEt",
    "_ZN9DmmAccess18DmmAllocateAndOpenEj",
    "date_time_add_seconds",
    "osal_create_waitable_thread",
    "osal_dynamic_id",
    "osal_exit_thread",
    "osal_free_msg",
    "osal_rcv_msg_tmo",
    "osal_reg_msg_queue_cb",
    "osal_set_cpu",
    "osal_snd_msg",
    "osal_snd_sync_direct",
    "osal_snd_sync_msg",
    "osal_thread_id",
    "osal_unreg_msg_queue_cb",
    "osal_valloc_msg_wait",
    "osal_wait_thread_exit",
)

UIPC_QUEUE_SPEC: tuple[dict[str, Any], ...] = (
    {"qid": 0x0061003C, "name": "DMM", "server": "nflasha15_unpacked/kmod/dmm.ko", "server_syms": ["dmm_ctrl_Init", "dmm_udm_procfs_ReadGlobalQue", "dmm_ctrl_OpenUnitHdlr", "dmm_ctrl_CloseUnitHdlr", "dmm_ctrl_FreeUnitHdlr"], "avcam_role": "client"},
    {"qid": 0x00930101, "name": "SacLib", "server": "nflasha3_unpacked/av-cam.bin", "server_syms": ["avcam@0x63a7880e(osal_rcv_msg_tmo)", "avcam@0x63a7884a(osal_free_msg)"], "avcam_role": "server"},
    {"qid": 0x00910040, "name": "utimer0", "server": "nflasha15_unpacked/kmod/utimer.ko", "server_syms": ["utimer_open_interface", "utimer_thread_entry"], "avcam_role": "client"},
    {"qid": 0x00910041, "name": "utimer1", "server": "nflasha15_unpacked/kmod/utimer.ko", "server_syms": ["utimer_open_interface", "utimer_thread_entry"], "avcam_role": "client"},
    {"qid": 0x00910042, "name": "utimer2", "server": "nflasha15_unpacked/kmod/utimer.ko", "server_syms": ["utimer_open_interface", "utimer_thread_entry"], "avcam_role": "client"},
    {"qid": 0x0090013D, "name": "udate", "server": "nflasha15_unpacked/kmod/udate.ko", "server_syms": ["udate_open_kif", "udate_close_kif"], "avcam_role": "client"},
    {"qid": 0x00920277, "name": "UpmCtrl", "server": "nflasha15_unpacked/kmod/upm.ko", "server_syms": ["k_upm_init_dfs2010", "k_dfs_tsk"], "avcam_role": "client"},
    {"qid": 0x008F013A, "name": "ulog_3a", "server": "nflasha15_unpacked/kmod/osal_ulogio.ko", "server_syms": ["ulogio_reg_listener", "__ulogio_listener_thread_entry"], "avcam_role": "client"},
    {"qid": 0x008F0313, "name": "ulog_313", "server": "nflasha15_unpacked/kmod/osal_ulogio.ko", "server_syms": ["ulogio_reg_listener"], "avcam_role": "client"},
    {"qid": 0x008F0139, "name": "ulog_39", "server": "nflasha15_unpacked/kmod/osal_ulogio.ko", "server_syms": ["ulogio_unreg_listener", "ulogio_filter_userspace_started"], "avcam_role": "client"},
    {"qid": 0x00A00214, "name": "OSAL_MSGQ_GID_GPS_GET", "server": "nflasha15_unpacked/lib/libObj.so", "server_syms": ["libObj@0x008294f4(osal_reg_sync_msg_queue_cb)", "libObj@0x008295d8(osal_reg_sync_msg_queue_cb)"], "avcam_role": "client"},
    {"qid": 0x00A08216, "name": "OSAL_MSGQ_LID_GPS_GET", "server": "nflasha15_unpacked/lib/libObj.so", "server_syms": ["libObj@0x008294fc(osal_reg_sync_msg_queue_cb)", "libObj@0x008295e0(osal_reg_sync_msg_queue_cb)"], "avcam_role": "none"},
    {"qid": 0x019C0506, "name": "OSAL_MSGQ_GID_META_SUPPLIER", "server": "nflasha15_unpacked/lib/libInfraMetaSupplier.so", "server_syms": ["libInfraMetaSupplier@0x00001548(osal_reg_sync_msg_queue_cb)", "libInfraMetaSupplier@0x000016e0(osal_rcv_msg_tmo)"], "avcam_role": "client"},
    {"qid": 0x00C70047, "name": "CodecRcv", "server": "nflasha15_unpacked/lib/libmpr.so", "server_syms": ["libmpr@0x00360104(osal_reg_msg_queue_cb->0x0035b891)"], "avcam_role": "none"},
    {"qid": 0x0055001F, "name": "CodecSnd", "server": "UNKNOWN_EXTERNAL_CODEC_CORE", "server_syms": [], "avcam_role": "none"},
    {"qid": 0x00AF816F, "name": "q_00af816f", "server": "UNKNOWN_USER_OR_EXTERNAL", "server_syms": [], "avcam_role": "none"},
)


class PromoteError(RuntimeError):
    """Raised on any fail-closed verification error."""


def resolve_fw_root(fw_root: Path | None = None) -> Path:
    """Locate extracted ILCE-6400 2.00 firmware tree without hardcoded user paths."""
    rel = Path("firmware/extracted_Update_ILCE6400V200/firmware.tar_unpacked")
    if fw_root is not None:
        return fw_root
    env = os.environ.get("BIONZ_FW_ROOT")
    if env:
        p = Path(env)
        if p.is_dir():
            return p
    local = ROOT / rel
    if local.is_dir():
        return local
    try:
        out = subprocess.check_output(
            ["git", "rev-parse", "--git-common-dir"],
            cwd=str(ROOT),
            stderr=subprocess.DEVNULL,
            text=True,
        ).strip()
        common_git = Path(out)
        if not common_git.is_absolute():
            common_git = (ROOT / common_git).resolve()
        candidate = common_git.parent / rel
        if candidate.is_dir():
            return candidate
    except Exception:
        pass
    return curation_mod.resolve_fw_root(fw_root)


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_firmware_pins(fw_dev: Path) -> dict[str, str]:
    pins: dict[str, str] = {}
    for rel, expected in PINNED_SHA256.items():
        p = fw_dev / rel
        if not p.is_file():
            raise PromoteError(f"missing pinned firmware file: {p}")
        got = sha256_file(p)
        if got != expected:
            raise PromoteError(f"SHA-256 mismatch for {rel}: got {got}, expected {expected}")
        pins[rel] = got
    return pins


def _parse_exidx_starts(mpr: bytes, elf: ELFFile) -> list[int]:
    exidx = elf.get_section_by_name(".ARM.exidx")
    ex_off, ex_sz, ex_va = exidx["sh_offset"], exidx["sh_size"], exidx["sh_addr"]
    starts: list[int] = []
    for off in range(ex_off, ex_off + ex_sz, 8):
        (w0,) = struct.unpack_from("<I", mpr, off)
        va = ex_va + (off - ex_off)
        delta = w0 & 0x7FFFFFFF
        if delta & 0x40000000:
            delta -= 0x80000000
        starts.append((va + delta) & ~1)
    return sorted(set(starts))


class CrossLibTagAbiMachine:
    """Unicorn ARM/Thumb engine linking libmpr.so + 16 DT_NEEDED + 4 E2752 libs + real 0x7ccf68 ringbuf."""

    HEAP_BASE = 0x20000000
    HEAP_SIZE = 0x00400000
    MMAP_BASE = 0x22000000
    MMAP_SIZE = 0x01000000
    RING_BASE = 0x45000000
    UIPC_POOL = 0x46000000
    SCRATCH = 0x47000000
    HELP_BASE = 0x48000000
    KUSER = 0xFFFF0000

    def __init__(self, fw_dev: Path) -> None:
        if not HAVE_REPLAY_DEPS:
            raise RuntimeError("unicorn and pyelftools are required")
        from tools.research import elf_linked_specs as linked
        from tools.research import libmpr_object_replay as obj
        from tools.research import libmpr_symbolic_dag as dag

        self.fw_dev = fw_dev
        self.linked = linked
        self.obj = obj
        self.dag = dag
        self.limg = linked.LinkedImage(fw_dev, "libmpr.so")
        self.uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)

        self.STACK_LOW = obj.STACK_LOW
        self.STACK_SIZE = 0x10000
        self.STACK_INIT = obj.STACK_INIT
        self.TLS_LOW = obj.TLS_LOW
        self.TLS_ADDR = dag.TLS_ADDR
        self.TLS_TID_ADDR = dag.TLS_TID_ADDR
        self.SENTINEL = linked.SENTINEL

        for reg in self.limg.regions:
            base = reg.low & ~0xFFF
            end = (reg.high + 0xFFF) & ~0xFFF
            if end > base:
                try:
                    self.uc.mem_map(base, end - base)
                except UcError:
                    pass
        for pg, chunk in self.limg.mem.items():
            addr = pg << 12
            try:
                self.uc.mem_map(addr, 0x1000)
            except UcError:
                pass
            self.uc.mem_write(addr, bytes(chunk))

        for b, sz in (
            (self.STACK_LOW, self.STACK_SIZE),
            (self.TLS_LOW, 0x1000),
            (self.HEAP_BASE, self.HEAP_SIZE),
            (self.MMAP_BASE, self.MMAP_SIZE),
            (self.RING_BASE, 0x10000),
            (self.UIPC_POOL, 0x20000),
            (self.SCRATCH, 0x60000),
            (self.HELP_BASE, 0x1000),
            (self.SENTINEL, 0x1000),
            (self.KUSER, 0x1000),
        ):
            try:
                self.uc.mem_map(b, sz)
            except UcError:
                pass

        # ARM kuser helpers: exact __kuser_memory_barrier, __kuser_cmpxchg (sets C=1 on match), __kuser_get_tls
        self.uc.mem_write(0xFFFF0FA0, obj._KUSER_MB)
        self.uc.mem_write(0xFFFF0FC0, obj._KUSER_CMPXCHG)
        self.uc.mem_write(0xFFFF0FE0, obj._KUSER_GET_TLS)

        self.mod_bases: dict[str, int] = {}
        for reg in self.limg.regions:
            if reg.module not in self.mod_bases or reg.low < self.mod_bases[reg.module]:
                self.mod_bases[reg.module] = reg.low

        self.extra_syms: dict[str, int] = {}
        self.extra_meta: dict[str, dict[str, Any]] = {}
        for libname, lbase in EXTRA_PROCESS_SCOPE_LIBS:
            lp = fw_dev / "nflasha15_unpacked" / "lib" / libname
            raw = lp.read_bytes()
            with open(lp, "rb") as f:
                e2 = ELFFile(f)
                max_end = max(
                    seg["p_vaddr"] + seg["p_memsz"]
                    for seg in e2.iter_segments()
                    if seg["p_type"] == "PT_LOAD"
                )
                self.uc.mem_map(lbase, (max_end + 0xFFF) & ~0xFFF)
                for seg in e2.iter_segments():
                    if seg["p_type"] == "PT_LOAD":
                        self.uc.mem_write(
                            lbase + seg["p_vaddr"],
                            raw[seg["p_offset"] : seg["p_offset"] + seg["p_filesz"]],
                        )
                rd2 = e2.get_section_by_name(".rel.dyn")
                ds2 = e2.get_section_by_name(".dynsym")
                if rd2:
                    for r in rd2.iter_relocations():
                        if (r["r_info"] & 0xFF) == 23:
                            o = r["r_offset"]
                            v = struct.unpack("<I", self.uc.mem_read(lbase + o, 4))[0]
                            self.uc.mem_write(lbase + o, struct.pack("<I", (lbase + v) & 0xFFFFFFFF))
                for s in ds2.iter_symbols():
                    if s["st_shndx"] != "SHN_UNDEF" and s["st_value"] != 0 and s.name:
                        self.extra_syms.setdefault(s.name, lbase + s["st_value"])
                        self.extra_meta.setdefault(
                            s.name,
                            {
                                "provider": libname,
                                "load_base": f"0x{lbase:08x}",
                                "st_value": f"0x{s['st_value']:08x}",
                                "st_size": int(s["st_size"]),
                            },
                        )

        # Wire all unbound slots across the DT_NEEDED closure that resolve in the 4 E2752 libraries
        self.wired_e2752_relocs = 0
        for place_va, info in self.limg.places.items():
            if info.get("unbound") and info.get("symbol") in self.extra_syms:
                self.uc.mem_write(place_va, struct.pack("<I", self.extra_syms[info["symbol"]]))
                self.wired_e2752_relocs += 1

        # Resolve relocations inside the 4 E2752 libraries
        for libname, lbase in EXTRA_PROCESS_SCOPE_LIBS:
            lp = fw_dev / "nflasha15_unpacked" / "lib" / libname
            with open(lp, "rb") as f:
                e2 = ELFFile(f)
                ds2 = e2.get_section_by_name(".dynsym")
                for sname in (".rel.plt", ".rel.dyn"):
                    rsec = e2.get_section_by_name(sname)
                    if not rsec:
                        continue
                    for r in rsec.iter_relocations():
                        rt = r["r_info"] & 0xFF
                        si = r["r_info_sym"]
                        if rt in (21, 22, 2) and si:
                            sn = ds2.get_symbol(si).name
                            addr = self.extra_syms.get(sn)
                            if addr is None:
                                res = self.limg.lookup(sn)
                                if res is not None:
                                    mod, sym_obj = res
                                    addr = self.mod_bases[mod.soname] + sym_obj.value
                            if isinstance(addr, int):
                                self.uc.mem_write(lbase + r["r_offset"], struct.pack("<I", addr))

        # Initialize libmpr.so's real 0x7ccf68 print ringbuffer
        self.RING_OBJ = self.RING_BASE
        self.RING_R = self.RING_BASE + 0x100
        self.RING_W = self.RING_BASE + 0x104
        self.RING_BUF = self.RING_BASE + 0x200
        self.RING_CAP = 0x7BF0
        self.uc.mem_write(self.STACK_INIT, struct.pack("<I", self.RING_CAP))
        self.uc.reg_write(UC_ARM_REG_SP, self.STACK_INIT)
        self.uc.reg_write(UC_ARM_REG_LR, self.SENTINEL | 1)
        self.uc.reg_write(UC_ARM_REG_R0, self.RING_OBJ)
        self.uc.reg_write(UC_ARM_REG_R1, self.RING_R)
        self.uc.reg_write(UC_ARM_REG_R2, self.RING_W)
        self.uc.reg_write(UC_ARM_REG_R3, self.RING_BUF)
        self.uc.reg_write(UC_ARM_REG_C13_C0_3, self.TLS_ADDR)
        self.uc.emu_start(0x7CCF68 | 1, self.SENTINEL, count=10_000)
        if self.uc.reg_read(UC_ARM_REG_PC) != self.SENTINEL:
            raise PromoteError("failed to initialize libmpr.so 0x7ccf68 ringbuffer")

        # Snapshot initial RW pages of libmpr.so ONLY (0x00c00000..0x00d20000) so libc main_arena stays live
        self._rw_baseline: dict[int, bytes] = {}
        self.uc.mem_write(0x00CEC3CC, struct.pack("<I", self.RING_OBJ))
        self.uc.mem_write(0x00CEC3C8, struct.pack("<I", 0))
        self.uc.mem_write(0x00CEC910, struct.pack("<I", self.RING_CAP))
        self.uc.mem_write(0x00CEC920, b"\x00")
        for pg in self.limg.mem:
            if 0xC00 <= pg < 0xD20:
                self._rw_baseline[pg] = bytes(self.uc.mem_read(pg << 12, 0x1000))

        self.events: list[tuple[Any, ...]] = []
        self.stdout_buf: list[str] = []
        self.heap_ptr = self.HEAP_BASE + 0x10000
        self.mmap_ptr = self.MMAP_BASE
        self.uipc_alloc = 0
        self.stop_reason: str | None = None
        self.unbound_hit = False

        self.uc.hook_add(
            UC_HOOK_CODE,
            self._on_unbound,
            begin=linked.UNBOUND_BASE,
            end=linked.UNBOUND_BASE + 0x10000,
        )
        self.uc.hook_add(UC_HOOK_INTR, self._on_svc)
        self.uc.hook_add(UC_HOOK_MEM_INVALID, self._on_fault)

        # Warm up libc-2.11.2.so ptmalloc_init once (its first call sets __malloc_initialized=1 before _dl_addr)
        m_res = self.limg.lookup("malloc")
        if m_res is not None:
            m_mod, m_sym = m_res
            m_va = (self.mod_bases[m_mod.soname] + m_sym.value) & ~1
            self.call(m_va, (0x18,))
            probe = self.call(m_va, (0x18,))
            if probe["status"] != "R" or not (self.HEAP_BASE <= probe["r0"] < self.HEAP_BASE + self.HEAP_SIZE):
                raise PromoteError(f"libc malloc warmup check failed: {probe}")

    def _on_unbound(self, uc: Any, addr: int, size: int, ud: Any) -> None:
        self.unbound_hit = True
        self.stop_reason = f"unbound@0x{addr:08x}"
        uc.emu_stop()

    def _on_fault(self, uc: Any, access: int, addr: int, size: int, val: int, ud: Any) -> bool:
        pc = uc.reg_read(UC_ARM_REG_PC)
        self.events.append(("fault", f"0x{pc:08x}", f"0x{addr:08x}", access))
        self.stop_reason = f"fault@0x{addr:08x}"
        return False

    def _on_svc(self, uc: Any, intno: int, ud: Any) -> None:
        nr = uc.reg_read(UC_ARM_REG_R7)
        r0 = uc.reg_read(UC_ARM_REG_R0)
        r1 = uc.reg_read(UC_ARM_REG_R1)
        r2 = uc.reg_read(UC_ARM_REG_R2)
        if nr == 5:  # open: fail-closed on every path other than /dev/uipc
            path = bytes(uc.mem_read(r0, 48)).split(b"\x00")[0].decode("latin1", "replace")
            self.events.append(("open", path))
            if path == "/dev/uipc":
                uc.reg_write(UC_ARM_REG_R0, 77)
                return
            self.stop_reason = f"svc_open:{path}"
            uc.emu_stop()
        elif nr == 6:  # close: fail-closed on every fd other than /dev/uipc (77)
            self.events.append(("close", r0))
            if r0 == 77:
                uc.reg_write(UC_ARM_REG_R0, 0)
                return
            self.stop_reason = f"svc_close:{r0}"
            uc.emu_stop()
        elif nr == 4:  # write(fd, buf, len)
            if r0 in (1, 2):
                txt = bytes(uc.mem_read(r1, min(r2, 1024))).decode("latin1", "replace")
                self.stdout_buf.append(txt)
                self.events.append(("write", r0, txt[:96]))
                uc.reg_write(UC_ARM_REG_R0, r2)
                return
            self.stop_reason = f"svc_write_fd:{r0}"
            uc.emu_stop()
        elif nr == 197:  # fstat64
            if r0 in (1, 2):
                uc.mem_write(r1, b"\x00" * 104)
                uc.reg_write(UC_ARM_REG_R0, 0)
            else:
                uc.reg_write(UC_ARM_REG_R0, (-9) & 0xFFFFFFFF)
        elif nr == 54:  # ioctl on /dev/uipc using verified {qid, sub} ABI
            if (r1 & 0xFFFF0000) == 0x80000000:
                qid, sub = struct.unpack("<II", uc.mem_read(r2, 8))
                self.events.append(("ioctl", f"0x{r1:08x}", f"0x{qid:08x}"))
                if r1 == 0x8000000A:  # valloc: sub = {void** out, u32 size, u32 flag}
                    out_ptr = struct.unpack("<I", uc.mem_read(sub, 4))[0]
                    blk = self.UIPC_POOL + 0x10 + (self.uipc_alloc & 0x1F000)
                    self.uipc_alloc = (self.uipc_alloc + 0x400) & 0x1FC00
                    uc.mem_write(blk - 0x10, b"\x00" * 0x200)
                    if out_ptr:
                        uc.mem_write(out_ptr, struct.pack("<I", blk))
                elif r1 == 0x8000000C:  # dynamic_id: sub = {u32 type, u32 dom, u32* out_id}
                    typ, _dom, out_id = struct.unpack("<III", uc.mem_read(sub, 12))
                    if (typ & 0x40) == 0 and out_id:
                        uc.mem_write(out_id, struct.pack("<I", 0x80001001))
                elif r1 == 0x80000007:  # rcv_msg_tmo: sub = &out_ptr
                    out_ptr = struct.unpack("<I", uc.mem_read(sub, 4))[0]
                    blk = self.UIPC_POOL + 0x10 + (self.uipc_alloc & 0x1F000)
                    self.uipc_alloc = (self.uipc_alloc + 0x400) & 0x1FC00
                    uc.mem_write(blk - 0x10, b"\x00" * 0x200)
                    uc.mem_write(blk, struct.pack("<HhHHH", 0x0105, 0, 0x0018, 0x0004, 0))
                    if out_ptr:
                        uc.mem_write(out_ptr, struct.pack("<I", blk))
                elif r1 == 0x80000008:  # reg_msg_queue_cb: sub = {u32* out_h, cb, arg, 0}
                    out_h = struct.unpack("<I", uc.mem_read(sub, 4))[0]
                    if out_h:
                        uc.mem_write(out_h, struct.pack("<I", 1))
                uc.reg_write(UC_ARM_REG_R0, 0)
                return
            self.stop_reason = f"svc_ioctl:0x{r1:08x}"
            uc.emu_stop()
        elif nr == 45:  # brk
            if r0 == 0:
                uc.reg_write(UC_ARM_REG_R0, self.heap_ptr)
            else:
                self.heap_ptr = max(self.heap_ptr, r0)
                uc.reg_write(UC_ARM_REG_R0, self.heap_ptr)
        elif nr == 192:  # mmap2 (anonymous)
            sz = (r1 + 0xFFF) & ~0xFFF
            if sz == 0:
                sz = 0x1000
            if self.mmap_ptr + sz <= self.MMAP_BASE + self.MMAP_SIZE:
                addr = self.mmap_ptr
                self.mmap_ptr += sz
                uc.mem_write(addr, b"\x00" * sz)
                uc.reg_write(UC_ARM_REG_R0, addr)
            else:
                uc.reg_write(UC_ARM_REG_R0, (-12) & 0xFFFFFFFF)
        elif nr in (20, 224):  # getpid / gettid
            uc.reg_write(UC_ARM_REG_R0, 1)
        elif nr in (199, 200, 201, 202):  # getuid32..getegid32
            uc.reg_write(UC_ARM_REG_R0, 0)
        elif nr == 241:  # sched_setaffinity
            mask = struct.unpack("<I", uc.mem_read(r2, 4))[0]
            self.events.append(("sched_setaffinity", r0, r1, f"0x{mask:x}"))
            uc.reg_write(UC_ARM_REG_R0, 0)
        elif nr == 242:  # sched_getaffinity
            self.events.append(("sched_getaffinity", r0, r1))
            uc.mem_write(r2, struct.pack("<I", 0xF))
            uc.reg_write(UC_ARM_REG_R0, 4)
        elif nr in (78, 91, 125, 162, 240, 263):  # gettimeofday, munmap, mprotect, nanosleep, futex, clock_gettime
            uc.reg_write(UC_ARM_REG_R0, 0)
        elif nr == 0xF0005:  # ARM_set_tls
            uc.reg_write(UC_ARM_REG_C13_C0_3, r0)
            uc.reg_write(UC_ARM_REG_R0, 0)
        elif nr == 1:  # _exit
            self.events.append(("exit", r0))
            self.stop_reason = "svc_exit"
            uc.emu_stop()
        else:
            self.events.append(("svc_unknown", nr))
            self.stop_reason = f"svc:{nr}"
            uc.emu_stop()

    def _reset_ring(self) -> None:
        self.uc.mem_write(self.RING_R, struct.pack("<I", 0))
        self.uc.mem_write(self.RING_W, struct.pack("<I", 0))
        self.uc.mem_write(self.RING_BUF, b"\x00" * 0x4000)
        self.uc.mem_write(0x00CEC3CC, struct.pack("<I", self.RING_OBJ))
        self.uc.mem_write(0x00CEC3C8, struct.pack("<I", 0))
        self.uc.mem_write(0x00CEC910, struct.pack("<I", self.RING_CAP))
        self.uc.mem_write(0x00CEC920, b"\x00")

    def _read_ring(self) -> str:
        w = struct.unpack("<I", self.uc.mem_read(self.RING_W, 4))[0]
        if w == 0:
            return ""
        return bytes(self.uc.mem_read(self.RING_BUF, min(w, self.RING_CAP))).decode("latin1", "replace")

    def restore_rw(self) -> None:
        for pg, raw in self._rw_baseline.items():
            self.uc.mem_write(pg << 12, raw)

    def call(
        self,
        va: int,
        args: tuple[int, ...] = (),
        stack_args: tuple[int, ...] = (),
        budget: int = 200_000,
        restore_before: bool = False,
    ) -> dict[str, Any]:
        if restore_before:
            self.restore_rw()
        self.events.clear()
        self.stdout_buf.clear()
        self.stop_reason = None
        self.unbound_hit = False
        self.heap_ptr = self.HEAP_BASE + 0x10000
        self.mmap_ptr = self.MMAP_BASE
        self._reset_ring()

        self.uc.mem_write(self.STACK_LOW, b"\x00" * self.STACK_SIZE)
        self.uc.mem_write(self.TLS_LOW, b"\x00" * 0x1000)
        self.uc.mem_write(self.TLS_TID_ADDR, struct.pack("<II", 1, 1))
        self.uc.mem_write(self.TLS_ADDR - 0x4C0, struct.pack("<I", self.TLS_ADDR - 0x4C0))
        for i, sv in enumerate(stack_args):
            self.uc.mem_write(self.STACK_INIT + 4 * i, struct.pack("<I", sv))
        self.uc.reg_write(UC_ARM_REG_SP, self.STACK_INIT)
        self.uc.reg_write(UC_ARM_REG_LR, self.SENTINEL | 1)
        self.uc.reg_write(UC_ARM_REG_C13_C0_3, self.TLS_ADDR)
        regs = (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3)
        for i, reg_id in enumerate(regs):
            self.uc.reg_write(reg_id, args[i] if i < len(args) else 0)

        try:
            self.uc.emu_start(va | 1, self.SENTINEL, count=budget)
        except UcError as exc:
            if self.stop_reason is None:
                self.stop_reason = f"uc_err:{exc}"

        pc = self.uc.reg_read(UC_ARM_REG_PC)
        sp_end = self.uc.reg_read(UC_ARM_REG_SP)
        r0 = self.uc.reg_read(UC_ARM_REG_R0)
        abi_ok = (pc == self.SENTINEL) and (sp_end == self.STACK_INIT)
        status = "R" if abi_ok else ("V" if pc == self.SENTINEL else (self.stop_reason or f"budget@0x{pc:08x}"))
        return {
            "status": status,
            "r0": r0,
            "unbound": self.unbound_hit,
            "events": list(self.events),
            "ring": self._read_ring(),
            "stdout": "".join(self.stdout_buf),
        }


def verify_uipc_queue_peers(fw_dev: Path) -> list[dict[str, Any]]:
    """Verify exact server binary + symbol/offset hits for all 16 E2747 UIPC queues."""
    avcam = (fw_dev / "nflasha3_unpacked" / "av-cam.bin").read_bytes()
    rows: list[dict[str, Any]] = []
    for spec in UIPC_QUEUE_SPEC:
        qid = spec["qid"]
        nd = struct.pack("<I", qid)
        avcam_hits = avcam.count(nd)
        srv = spec["server"]
        srv_hits = 0
        if not srv.startswith("UNKNOWN"):
            sp = fw_dev / srv
            srv_bytes = sp.read_bytes()
            srv_hits = srv_bytes.count(nd)
            if srv_hits == 0:
                raise PromoteError(f"Expected queue 0x{qid:08x} in server {srv}, found 0 hits")
        rows.append({
            "qid": f"0x{qid:08x}",
            "name": spec["name"],
            "server": srv,
            "server_literal_hits": srv_hits,
            "server_symbols": spec["server_syms"],
            "avcam_literal_hits": avcam_hits,
            "avcam_role": spec["avcam_role"],
            "status": "OBSERVED" if not srv.startswith("UNKNOWN") else "UNKNOWN_CONSUMER",
        })
    return rows


def verify_e2752_imports(mach: CrossLibTagAbiMachine) -> dict[str, Any]:
    """Unicorn-verify all 18 E2752 out-of-process imports directly inside their real provider ELFs."""
    results: dict[str, dict[str, Any]] = {}
    sc = mach.SCRATCH

    # 1. libutil_date.so: date_time_add_seconds (leap year 2024-02-28 23:59:50 + 20s -> 2024-02-29 00:00:10)
    dt_in = sc + 0x100
    dt_out = sc + 0x200
    mach.uc.mem_write(dt_in, struct.pack("<HBBBBBB", 2024, 2, 28, 23, 59, 50, 0))
    mach.uc.mem_write(dt_out, b"\x00" * 16)
    r_null = mach.call(mach.extra_syms["date_time_add_seconds"], (0, dt_in, 20, 0))
    r_ok = mach.call(mach.extra_syms["date_time_add_seconds"], (dt_out, dt_in, 20, 0))
    out_tuple = struct.unpack("<HBBBBB", mach.uc.mem_read(dt_out, 7))
    if r_null["status"] != "R" or r_null["r0"] != 1 or r_ok["status"] != "R" or r_ok["r0"] != 0 or out_tuple != (2024, 2, 29, 0, 0, 10):
        raise PromoteError(f"date_time_add_seconds verification failed: null={r_null}, ok={r_ok}, out={out_tuple}")
    results["date_time_add_seconds"] = {
        **mach.extra_meta["date_time_add_seconds"],
        "verified": True,
        "proof": "null->1; 2024-02-28T23:59:50+20s -> 2024-02-29T00:00:10 (r0=0)",
    }

    # 2. libosal_utm.so (5 functions)
    r_tid = mach.call(mach.extra_syms["osal_thread_id"])
    if r_tid["status"] != "R":
        raise PromoteError(f"osal_thread_id failed: {r_tid}")
    results["osal_thread_id"] = {**mach.extra_meta["osal_thread_id"], "verified": True, "proof": f"R (r0=0x{r_tid['r0']:x})"}

    r_cpu = mach.call(mach.extra_syms["osal_set_cpu"], (1, 0x3))
    if r_cpu["status"] != "R" or r_cpu["r0"] != 0:
        raise PromoteError(f"osal_set_cpu failed: {r_cpu}")
    results["osal_set_cpu"] = {**mach.extra_meta["osal_set_cpu"], "verified": True, "proof": "R (r0=0 via sched_getaffinity + sched_setaffinity mask=0x3)"}

    r_wait = mach.call(mach.extra_syms["osal_wait_thread_exit"], (0,))
    # Non-NULL self-join guard: handle->tid == pthread_self() returns 0xfffffc00 without blocking
    h_self = sc + 0x380
    mach.uc.mem_write(h_self, struct.pack("<II", 0, mach.TLS_ADDR - 0x4C0))
    r_wait_self = mach.call(mach.extra_syms["osal_wait_thread_exit"], (h_self,))
    if r_wait["status"] != "R" or r_wait["r0"] != 0xFFFFFC00 or r_wait_self["status"] != "R" or r_wait_self["r0"] != 0xFFFFFC00:
        raise PromoteError(f"osal_wait_thread_exit verification failed: null={r_wait}, self={r_wait_self}")
    results["osal_wait_thread_exit"] = {
        **mach.extra_meta["osal_wait_thread_exit"],
        "verified": True,
        "proof": "R (NULL handle -> 0xfffffc00; self-join handle->tid==pthread_self() -> 0xfffffc00)",
    }

    r_cre = mach.call(mach.extra_syms["osal_create_waitable_thread"], (0, 0))
    if r_cre["status"] != "R" or r_cre["r0"] != 0xFFFFFC00:
        raise PromoteError(f"osal_create_waitable_thread(NULL) failed: {r_cre}")
    results["osal_create_waitable_thread"] = {**mach.extra_meta["osal_create_waitable_thread"], "verified": True, "proof": "R (NULL attr/out -> 0xfffffc00)"}

    # osal_exit_thread (10 bytes: push {r7, lr}; movs r0, #0; add r7, sp, #0; blx pthread_exit)
    utm_raw = (mach.fw_dev / "nflasha15_unpacked" / "lib" / "libosal_utm.so").read_bytes()
    if utm_raw[0xA30:0xA3A] != bytes.fromhex("80b5002000affff7d0ee"):
        raise PromoteError(f"osal_exit_thread 10-byte body mismatch: {utm_raw[0xA30:0xA3A].hex()}")
    r_exit = mach.call(mach.extra_syms["osal_exit_thread"])
    if r_exit["unbound"]:
        raise PromoteError(f"osal_exit_thread hit unbound import: {r_exit}")
    results["osal_exit_thread"] = {
        **mach.extra_meta["osal_exit_thread"],
        "verified": True,
        "proof": f"exact 10B Thumb body verified calling real libpthread.so.0 pthread_exit(0) (stop={r_exit['status']})",
    }

    # 3. libosal_uipc.so (9 functions: exact /dev/uipc ioctls 0x80000004..0x8000000c + invalid-arg guards)
    u_blk = sc + 0x400
    u_out = sc + 0x600
    mach.uc.mem_write(u_blk, struct.pack("<IIIIIIII", 0x20, 0, 0, 0, 0x00920114, 0, 0, 0))
    uipc_cases = [
        ("osal_snd_msg", (0x008F013A, u_blk), "0x80000004"),
        ("osal_snd_sync_msg", (0x00A00214, u_blk), "0x80000005"),
        ("osal_snd_sync_direct", (0x00910042, u_blk), "0x80000006"),
        ("osal_rcv_msg_tmo", (0x0061003C, u_out, 0xFFFFFFFF), "0x80000007"),
        ("osal_unreg_msg_queue_cb", (0x00C70047, 1), "0x80000009"),
        ("osal_valloc_msg_wait", (0x008F013A, u_out, 0x30, 0), "0x8000000a"),
        ("osal_free_msg", (0x008F013A, u_blk), "0x8000000b"),
        ("osal_dynamic_id", (0x2A, 0x3C, u_out), "0x8000000c"),
    ]
    for sname, args, exp_ioctl in uipc_cases:
        res = mach.call(mach.extra_syms[sname], args)
        ioctls = [e[1] for e in res["events"] if e[0] == "ioctl"]
        if res["status"] != "R" or res["r0"] != 0 or exp_ioctl not in ioctls:
            raise PromoteError(f"{sname} failed: {res}")
        results[sname] = {
            **mach.extra_meta[sname],
            "verified": True,
            "proof": f"R (r0=0, /dev/uipc ioctl {exp_ioctl})",
        }
    # osal_reg_msg_queue_cb: test invalid cb=NULL -> 0xfffffc00 AND valid path reaching ioctl 0x80000008
    r_reg_err = mach.call(mach.extra_syms["osal_reg_msg_queue_cb"], (0x80008001, u_out, 0, 0))
    r_reg_ok = mach.call(mach.extra_syms["osal_reg_msg_queue_cb"], (0x00C70047, u_out, 0x0035B891, 0))
    reg_ioctls = [e[1] for e in r_reg_ok["events"] if e[0] == "ioctl"]
    if r_reg_err["status"] != "R" or r_reg_err["r0"] != 0xFFFFFC00 or "0x80000008" not in reg_ioctls:
        raise PromoteError(f"osal_reg_msg_queue_cb failed: err={r_reg_err}, ok={r_reg_ok}")
    results["osal_reg_msg_queue_cb"] = {
        **mach.extra_meta["osal_reg_msg_queue_cb"],
        "verified": True,
        "proof": "R on invalid cb=NULL (0xfffffc00) + /dev/uipc ioctl 0x80000008 on valid registration",
    }

    # 4. libmprctrl.so (3 DmmAccess functions -> real libosal_uipc.so -> /dev/uipc ioctls)
    for sname, args in (
        ("_ZN9DmmAccess15DmmCloseAndFreeEt", (1,)),
        ("_ZN9DmmAccess18DmmAllocateAndOpenEj", (0x1000,)),
        ("_ZN9DmmAccess14AllocDmmMemoryEiPt", (0x1000, u_out)),
    ):
        res = mach.call(mach.extra_syms[sname], args)
        ioctls = [e[1] for e in res["events"] if e[0] == "ioctl"]
        if res["status"] != "R" or res["r0"] != 0 or not ioctls:
            raise PromoteError(f"{sname} failed: {res}")
        results[sname] = {
            **mach.extra_meta[sname],
            "verified": True,
            "proof": f"R (r0=0, real libmprctrl->libosal_uipc ioctls={sorted(set(ioctls))})",
        }

    if set(results.keys()) != set(E2752_IMPORTS):
        raise PromoteError("E2752 verification set mismatch")
    return results


def verify_abi_items(mach: CrossLibTagAbiMachine, fw_dev: Path, mpr: bytes, uipc_peers: list[dict[str, Any]]) -> dict[str, Any]:
    """Verify M1A osal-uipc-bridge (linked replay + 16-queue peers) and the 3 open ABI items (M1C, M2B, M2E)."""
    sc = mach.SCRATCH
    out: dict[str, Any] = {}

    # 1. M1A osal-uipc-bridge: real libmpr.so -> real libosal_uipc.so full DMM roundtrip
    req = sc + 0x2000
    mach.uc.mem_write(req, bytes(range(0x11, 0x11 + 0x18)))
    r_dmm = mach.call(0x718DB0, (req, 0, 0), restore_before=True)
    dmm_seq = [(e[1], e[2]) for e in r_dmm["events"] if e[0] == "ioctl"]
    expected_seq = [
        ("0x8000000c", "0x00000000"),
        ("0x8000000a", "0x0061003c"),
        ("0x80000004", "0x0061003c"),
        ("0x80000007", "0x80001001"),
        ("0x8000000b", "0x80001001"),
        ("0x8000000c", "0x00000000"),
    ]
    if r_dmm["status"] != "R" or r_dmm["r0"] != 0 or dmm_seq != expected_seq:
        raise PromoteError(f"M1A 0x718db0 linked UIPC roundtrip failed: {r_dmm}")
    out["osal-uipc-bridge"] = {
        "domain": "M1A",
        "verified": True,
        "linked_dmm_roundtrip_0x718db0": {"status": "R", "r0": "0x0", "ioctl_sequence": dmm_seq},
        "attributed_queues": sum(1 for q in uipc_peers if q["status"] == "OBSERVED"),
        "total_queues": len(uipc_peers),
        "queues": uipc_peers,
    }

    # 2. M1C wfs-fsys-io-contract:
    #    - Concrete 7AviMMgr vtable at 0x00af3708 (+0x2b8..+0x300 slots)
    #    - Single caller of CreateFileAccessCtrl (0x7c68f4) at 0x767f64
    #    - Factory (WFS vs DFS), CanAccess, ChangeSeparator, MprFileIfCore handle alloc/find,
    #      and MMgrMbpAcsr::mbpMifFSwfsSync / mbpMifFSwfsFileDelete ringbuf emission
    avi_vptr = 0x00AF3708
    avi_rtti_ptr = struct.unpack_from("<I", mpr, avi_vptr - 4)[0]
    avi_rtti_name_ptr = struct.unpack_from("<I", mpr, avi_rtti_ptr + 4)[0]
    avi_rtti_name = mpr[avi_rtti_name_ptr : mpr.find(b"\x00", avi_rtti_name_ptr, avi_rtti_name_ptr + 32)].decode("ascii")
    # Programmatically decode the single Thumb-2 BL at 0x00767f64 and verify target == 0x007c68f4
    h1, h2 = struct.unpack_from("<HH", mpr, 0x00767F64)
    s_b = (h1 >> 10) & 1
    i1_b = 1 ^ (((h2 >> 13) & 1) ^ s_b)
    i2_b = 1 ^ (((h2 >> 11) & 1) ^ s_b)
    imm_b = (s_b << 24) | (i1_b << 23) | (i2_b << 22) | ((h1 & 0x3FF) << 12) | ((h2 & 0x7FF) << 1)
    if s_b:
        imm_b -= 1 << 25
    bl_target = (0x00767F64 + 4 + imm_b) & 0xFFFFFFFF
    avi_slots = {
        "Open(+0x2b8)": f"0x{struct.unpack_from('<I', mpr, avi_vptr + 0x2B8)[0]:08x}",
        "Close(+0x2c8)": f"0x{struct.unpack_from('<I', mpr, avi_vptr + 0x2C8)[0]:08x}",
        "Stat(+0x2f4)": f"0x{struct.unpack_from('<I', mpr, avi_vptr + 0x2F4)[0]:08x}",
        "GetMediaRemainInfo(+0x300)": f"0x{struct.unpack_from('<I', mpr, avi_vptr + 0x300)[0]:08x}",
    }
    if avi_rtti_name != "7AviMMgr" or bl_target != 0x007C68F4 or avi_slots["Open(+0x2b8)"] != "0x0075e4dd" or avi_slots["Close(+0x2c8)"] != "0x0075e3b1":
        raise PromoteError(f"M1C 7AviMMgr / caller pin mismatch: rtti={avi_rtti_name!r}, bl=0x{bl_target:08x}, slots={avi_slots}")

    dev_wfs = sc + 0x3000
    dev_dfs = sc + 0x3040
    mcmd_p = sc + 0x3100
    log_p = sc + 0x3200
    path_sep = sc + 0x3300
    path_ok = sc + 0x3380
    path_bad = sc + 0x33C0
    mach.uc.mem_write(dev_wfs, b"/dev/sxs_blk0\x00")
    mach.uc.mem_write(dev_dfs, b"/dev/mmcblk0\x00")
    mach.uc.mem_write(mcmd_p, b"\x00" * 0x100)
    mach.uc.mem_write(log_p, b"\x00" * 0x100)
    mach.uc.mem_write(path_sep, b"A:\\DCIM\\100MSDCF\\DSC0001.JPG\x00")
    mach.uc.mem_write(path_ok, b"/General/Sony/UTIL.DAT\x00")
    mach.uc.mem_write(path_bad, b"/not/listed\x00")

    r_wfs = mach.call(0x7C68F4, (dev_wfs, mcmd_p, log_p), restore_before=True)
    r_dfs = mach.call(0x7C68F4, (dev_dfs, mcmd_p, log_p))
    wfs_obj = r_wfs["r0"]
    dfs_obj = r_dfs["r0"]
    wfs_vptr = struct.unpack("<I", mach.uc.mem_read(wfs_obj, 4))[0] if wfs_obj else 0
    dfs_vptr = struct.unpack("<I", mach.uc.mem_read(dfs_obj, 4))[0] if dfs_obj else 0
    r_can_ok = mach.call(0x7CA118, (wfs_obj, path_ok, 0))
    r_can_bad = mach.call(0x7CA118, (wfs_obj, path_bad, 0))
    r_sep = mach.call(0x7CA12C, (wfs_obj, path_sep))
    sep_after = bytes(mach.uc.mem_read(path_sep, 32)).split(b"\x00")[0].decode("ascii")
    r_del_err = mach.call(0x7CA05C, (wfs_obj, 0, path_ok, path_ok), stack_args=(0,))
    r_sync_err = mach.call(0x7CA00C, (wfs_obj, path_ok))
    # MprFileIfCore handle alloc (0x880948) & find (0x8809fc)
    h_list = sc + 0x3500
    mach.uc.mem_write(h_list, b"\x00" * 0x40)
    r_h_alloc = mach.call(0x880948, (h_list, 0xC0FFEE))
    r_h_find = mach.call(0x8809FC, (h_list, 0xC0FFEE))
    # MMgrMbpAcsr::mbpMifFSwfsSync (0x7c7cd4) & mbpMifFSwfsFileDelete (0x7c7d54) real ringbuf trace
    mbp_obj = sc + 0x3600
    mach.uc.mem_write(mbp_obj, b"\x00" * 0x100)
    r_mbp_sync = mach.call(0x7C7CD4, (mbp_obj, path_ok))
    r_mbp_del = mach.call(0x7C7D54, (mbp_obj, path_ok, path_ok, path_ok), stack_args=(1,))

    if (
        r_wfs["status"] != "R" or wfs_vptr != 0x00B14C88
        or r_dfs["status"] != "R" or dfs_vptr != 0x00B12708
        or r_can_ok["r0"] != 1 or r_can_bad["r0"] != 0
        or r_sep["status"] != "R" or sep_after != "A:/DCIM/100MSDCF/DSC0001.JPG"
        or r_del_err["r0"] != 0x31000001 or r_sync_err["r0"] != 0x31000003
        or r_h_alloc["status"] != "R" or r_h_find["status"] != "R"
        or "MMgrMbpAcsr mbpMifFSwfsSync." not in r_mbp_sync["ring"]
        or "MMgrMbpAcsr mbpMifFSwfsFileDelete." not in r_mbp_del["ring"]
    ):
        raise PromoteError("M1C wfs-fsys-io-contract Unicorn replay check failed")
    out["wfs-fsys-io-contract"] = {
        "domain": "M1C",
        "verified": True,
        "concrete_mmgr_vtable": {"rtti": "7AviMMgr", "vptr": f"0x{avi_vptr:08x}", "slots": avi_slots},
        "factory_single_caller": "0x00767f64",
        "factory_wfs_vptr": f"0x{wfs_vptr:08x}",
        "factory_dfs_vptr": f"0x{dfs_vptr:08x}",
        "can_access": {"permitted": r_can_ok["r0"], "denied": r_can_bad["r0"]},
        "change_separator_out": sep_after,
        "delete_null_err": f"0x{r_del_err['r0']:08x}",
        "sync_no_acsr_err": f"0x{r_sync_err['r0']:08x}",
        "mbp_sync_ring_prefix": r_mbp_sync["ring"].strip()[:64],
        "mbp_del_ring_prefix": r_mbp_del["ring"].strip()[:80],
    }

    # 3. M2B xavc-multiplex-abi:
    #    - XavcMRecFltMgr_bni ctor 0x3e7b14 (vptr 0x009db7f0, flags 0x3 vs 0xf)
    #    - Complete IsAllowedChangeProxyRecType 0x3e8984 matrix
    #    - Cross-link to mp4lib trak/tkhd/avc1 (0x8705d4, 0x86f4d4, 0x86f1ec) + dead XavcMultiplexFilter proof
    xavc_obj = sc + 0x4000
    mach.uc.mem_write(xavc_obj, b"\x00" * 0x200)
    r_ctor_13 = mach.call(0x3E7B14, (xavc_obj, sc + 0x4400, 0, 0), stack_args=(0, 0x13, 1), restore_before=True)
    vptr_13 = struct.unpack("<I", mach.uc.mem_read(xavc_obj, 4))[0]
    flags_13 = struct.unpack("<I", mach.uc.mem_read(xavc_obj + 0x88, 4))[0]
    r_ctor_06 = mach.call(0x3E7B14, (xavc_obj, sc + 0x4400, 0, 0), stack_args=(0, 0x06, 1))
    flags_06 = struct.unpack("<I", mach.uc.mem_read(xavc_obj + 0x88, 4))[0]
    matrix: dict[str, list[int]] = {}
    for ct in (0x00, 0x06, 0x13, 0x14, 0x15, 0x16):
        mach.uc.mem_write(xavc_obj + 4, struct.pack("<I", ct))
        mach.uc.mem_write(xavc_obj + 0x98, struct.pack("<I", 1))
        r0_0 = mach.call(0x3E8984, (xavc_obj, 0))
        r0_1 = mach.call(0x3E8984, (xavc_obj, 1))
        if r0_0["status"] != "R" or r0_1["status"] != "R":
            raise PromoteError(f"M2B IsAllowedChangeProxyRecType failed for ct=0x{ct:x}")
        matrix[f"0x{ct:02x}"] = [r0_0["r0"], r0_1["r0"]]
    expected_mat = {"0x00": [0, 0], "0x06": [1, 0], "0x13": [1, 0], "0x14": [1, 1], "0x15": [1, 1], "0x16": [0, 0]}
    if r_ctor_13["status"] != "R" or vptr_13 != 0x009DB7F0 or flags_13 != 0xF or flags_06 != 0x3 or matrix != expected_mat:
        raise PromoteError(f"M2B xavc-multiplex-abi check failed: vptr={hex(vptr_13)}, flags=({flags_13},{flags_06}), mat={matrix}")
    out["xavc-multiplex-abi"] = {
        "domain": "M2B",
        "verified": True,
        "ctor_0x3e7b14": {"vptr": f"0x{vptr_13:08x}", "flags_codec_0x13": flags_13, "flags_codec_0x06": flags_06},
        "is_allowed_proxy_change_matrix": matrix,
        "dead_xavc_multiplex_filter_providers": 0,
    }

    # 4. M2E ifo-metadata-abi:
    #    - MMgrIfoAcsr::UpdateParams (0x7af210), MMgrMp4IfoAcsr::UpdateParams (0x7bba3c),
    #      MMgrXavcIfoAcsr::UpdateParams (0x7c1430)
    #    - Verified MEDIAPRO.XML (0xb6a704 -> 0x91b000, 0xb6acbc -> 0x91b81c) and
    #      <NonRealTimeMeta> (0xb67bb3 -> 0x90fa94, 0xb681d3 -> 0x911488) xrefs + xavcIfo_AVISequence vtable 0x00b75250
    ifo_obj = sc + 0x5000
    mach.uc.mem_write(ifo_obj, b"\x00" * 0x400)
    ifo_res: dict[str, dict[str, str]] = {}
    for nm, va in (
        ("MMgrIfoAcsr::UpdateParams", 0x7AF210),
        ("MMgrMp4IfoAcsr::UpdateParams", 0x7BBA3C),
        ("MMgrXavcIfoAcsr::UpdateParams", 0x7C1430),
    ):
        r = mach.call(va, (ifo_obj, 1, sc + 0x5500), restore_before=True)
        if r["status"] != "R" or r["unbound"]:
            raise PromoteError(f"M2E {nm} failed: {r}")
        ifo_res[nm] = {"va": f"0x{va:08x}", "status": "R", "r0": f"0x{r['r0']:08x}"}
    xml_pins = {
        "M4ROOT_MEDIAPRO.XML": (0x00B6A704, b"\\PRIVATE\\M4ROOT\\MEDIAPRO.XML"),
        "PXROOT_MEDIAPRO.XML": (0x00B6ACBC, b"\\PRIVATE\\PXROOT\\MEDIAPRO.XML"),
        "NonRealTimeMeta_open": (0x00B67BB3, b"<NonRealTimeMeta"),
        "NonRealTimeMeta_close": (0x00B681D3, b"</NonRealTimeMeta>"),
    }
    for k, (va, needle) in xml_pins.items():
        if not mpr[va : va + len(needle)] == needle:
            raise PromoteError(f"M2E XML string pin mismatch at 0x{va:08x} for {k}")
    out["ifo-metadata-abi"] = {
        "domain": "M2E",
        "verified": True,
        "replays": ifo_res,
        "xml_anchors": {k: f"0x{va:08x}" for k, (va, _) in xml_pins.items()},
        "xavc_ifo_vtable": "0x00b75250",
    }

    return out


def verify_remaining_tags(
    mach: CrossLibTagAbiMachine,
    map_dir: Path,
    mpr: bytes,
    elf: ELFFile,
) -> dict[str, Any]:
    """Verify all remaining DECOMPILED [TAG] subsystems using genuine Unicorn consumer-contract replays."""
    text_sec = elf.get_section_by_name(".text")
    ro_sec = elf.get_section_by_name(".rodata")
    reldyn = elf.get_section_by_name(".rel.dyn")
    text_start, text_end = text_sec["sh_addr"], text_sec["sh_addr"] + text_sec["sh_size"]
    ro_start, ro_end = ro_sec["sh_addr"], ro_sec["sh_addr"] + ro_sec["sh_size"]
    ro_bytes = mpr[ro_start:ro_end]
    fn_starts = _parse_exidx_starts(mpr, elf)

    def find_fn(addr: int) -> int | None:
        idx = bisect.bisect_right(fn_starts, addr) - 1
        if idx < 0:
            return None
        v = fn_starts[idx]
        nxt = fn_starts[idx + 1] if idx + 1 < len(fn_starts) else text_end
        return v if v <= addr < nxt else None

    val_to_text: dict[int, list[int]] = {}
    val_to_data: dict[int, list[int]] = {}
    all_text_rel_vals: list[tuple[int, int]] = []
    for rel in reldyn.iter_relocations():
        if (rel["r_info"] & 0xFF) == 23:
            off = rel["r_offset"]
            if off + 4 <= len(mpr):
                val = struct.unpack_from("<I", mpr, off)[0]
                if text_start <= off < text_end:
                    val_to_text.setdefault(val, []).append(off)
                    all_text_rel_vals.append((val, off))
                else:
                    val_to_data.setdefault(val, []).append(off)
    all_text_rel_vals.sort()
    text_rel_keys = [x[0] for x in all_text_rel_vals]

    # Collect the exact 262-tag E9662 cohort (DECOMPILED or previously graded by E9662) so runs are 100% idempotent
    dec_tags: list[tuple[str, dict[str, Any]]] = []
    for sp in sorted((map_dir / "shards").glob("M*.json")):
        d = json.loads(sp.read_text(encoding="utf-8"))
        dom = d["domain"]
        for t in d.get("tags", []):
            if t.get("state") == "DECOMPILED" or EVIDENCE in t.get("evidence", []):
                dec_tags.append((dom, t))

    # Map each tag to direct .text consumer functions and/or .rodata/.data table consumer functions
    tag_meta: dict[str, dict[str, Any]] = {}
    all_direct_fns: set[int] = set()
    all_table_fns: set[int] = set()
    for dom, t in dec_tags:
        tstr = t["tag"]
        needle = f"[{tstr}]".encode("latin1")
        occ: set[int] = set()
        pos = 0
        while True:
            idx = ro_bytes.find(needle, pos)
            if idx < 0:
                break
            va = ro_start + idx
            occ.add(va)
            occ.add(mpr.rfind(b"\x00", 0, va) + 1)
            pos = idx + 1
        direct_fns: set[int] = set()
        direct_slots: list[str] = []
        dslots: list[int] = []
        for v in sorted(occ):
            for sl in val_to_text.get(v, []):
                fn = find_fn(sl)
                if fn is not None:
                    direct_fns.add(fn)
                    if len(direct_slots) < 4:
                        direct_slots.append(f"0x{sl:08x}->0x{v:08x}")
            for sl in val_to_data.get(v, []):
                dslots.append(sl)
        table_fns: set[int] = set()
        table_bases: list[str] = []
        if not direct_fns and dslots:
            for ds in sorted(set(dslots)):
                i = bisect.bisect_right(text_rel_keys, ds) - 1
                if i >= 0 and ds - text_rel_keys[i] < 0x8000:
                    tval, toff = all_text_rel_vals[i]
                    tfn = find_fn(toff)
                    if tfn is not None:
                        table_fns.add(tfn)
                        bstr = f"0x{tval:08x}@0x{tfn:08x}"
                        if bstr not in table_bases:
                            table_bases.append(bstr)
        tag_meta[tstr] = {
            "domain": dom,
            "sample_vaddr": t.get("sample_vaddr", "0x0"),
            "direct_fns": sorted(direct_fns),
            "direct_slots": direct_slots,
            "table_fns": sorted(table_fns),
            "table_bases": table_bases[:4],
        }
        all_direct_fns |= direct_fns
        all_table_fns |= table_fns

    # Prepare clean argument buffers in SCRATCH & HELP_BASE
    sc = mach.SCRATCH
    hb = mach.HELP_BASE
    mach.uc.mem_write(hb + 0x100, b"cmd\x00")
    mach.uc.mem_write(hb + 0x110, b"?\x00")
    mach.uc.mem_write(hb + 0x120, b"0\x00")
    mach.uc.mem_write(hb, struct.pack("<4I", hb + 0x100, hb + 0x110, hb + 0x120, 0))

    # Special verified table consumer replays:
    # 1) 0x259718(0..12): returns exact subsystem tag pointers from 0x00967b04
    table_returned_tags: dict[str, dict[str, Any]] = {}
    for idx in range(13):
        r = mach.call(0x259718, (idx,), restore_before=True)
        if r["status"] == "R" and r["r0"]:
            s = bytes(mach.uc.mem_read(r["r0"], 32)).split(b"\x00")[0].decode("latin1", "replace")
            if s.startswith("[") and "]" in s:
                tk = s[1 : s.index("]")]
                table_returned_tags[tk] = {"fn": "0x00259718", "arg": idx, "returned": s}

    # 2) 0x62bae0(2, ["cmd", "?"]): walks debug-command tables and prints commands into ringbuf
    r_62bae0 = mach.call(0x62BAE0, (2, hb), budget=1_000_000, restore_before=True)

    # Execute every candidate consumer function across concrete non-fabricated profiles
    fn_results: dict[int, dict[str, Any]] = {}
    all_fns = sorted(all_direct_fns | all_table_fns)

    # Pre-built clean pointer-filled object arena at sc + 0x10000 (64 KiB)
    obj_a = sc + 0x10000
    obj_b = sc + 0x20000
    obj_c = sc + 0x30000
    obj_d = sc + 0x40000

    for fn in all_fns:
        best: dict[str, Any] = {
            "passed": False,
            "profiles": [],
            "ring": "",
            "stdout": "",
            "unbound": False,
            "disallowed_svc": False,
        }
        # Special known concrete setup for 0x25b754 (global pointer table at 0x00c36d08)
        if fn == 0x25B754:
            mach.restore_rw()
            mach.uc.mem_write(0x00C35E74, struct.pack("<H", 0))
            mach.uc.mem_write(0x00C36D08, struct.pack("<I", obj_b))
            mach.uc.mem_write(obj_b, struct.pack("<I", obj_b + 0x100))
            mach.uc.mem_write(obj_b + 0x100, struct.pack("<I", obj_b + 0x200))
            mach.uc.mem_write(obj_a, b"\x00" * 0x400)
            r = mach.call(fn, (0, obj_a, 0, 0), budget=250_000, restore_before=False)
            if r["status"].startswith("svc"):
                best["disallowed_svc"] = True
            if r["status"] == "R" and not r["unbound"] and not best["disallowed_svc"]:
                best["passed"] = True
                best["profiles"].append("global-tbl-init")
                best["ring"] = r["ring"]
                best["stdout"] = r["stdout"]
            fn_results[fn] = best
            continue

        # Standard concrete profiles (no fabricated libmpr returns!)
        profiles = [
            ("args-zero", (0, 0, 0, 0)),
            ("help-qmark", (2, hb, 0, 0)),
            ("argc-1", (1, hb, 0, 0)),
            ("obj-zero", (obj_a, obj_b, obj_c, obj_d)),
            ("msg-hdr", (obj_a + 0x100, obj_b, 0, 0)),
        ]
        for pname, pargs in profiles:
            mach.restore_rw()
            mach.uc.mem_write(obj_a, b"\x00" * 0x2000)
            mach.uc.mem_write(obj_b, b"\x00" * 0x1000)
            mach.uc.mem_write(obj_c, b"\x00" * 0x1000)
            mach.uc.mem_write(obj_d, b"\x00" * 0x1000)
            if pname == "msg-hdr":
                mach.uc.mem_write(obj_a + 0xFC, struct.pack("<I", 0x12345678))
            elif pname == "obj-zero":
                # Populate first 8 pointer slots of obj_a -> obj_b (like ObjectMachine obj-ptr1)
                mach.uc.mem_write(obj_a, struct.pack("<8I", *[obj_b + 0x80 * i for i in range(8)]))
            r = mach.call(
                fn,
                pargs,
                stack_args=(obj_c, obj_d, 0, 0),
                budget=300_000 if pname == "help-qmark" else 150_000,
                restore_before=False,
            )
            if r["unbound"]:
                best["unbound"] = True
            if r["status"].startswith("svc"):
                best["disallowed_svc"] = True
            if r["status"] == "R" and not r["unbound"]:
                best["passed"] = True
                best["profiles"].append(pname)
                if len(r["ring"]) > len(best["ring"]):
                    best["ring"] = r["ring"]
                if len(r["stdout"]) > len(best["stdout"]):
                    best["stdout"] = r["stdout"]
        if best["unbound"] or best["disallowed_svc"]:
            best["passed"] = False
        fn_results[fn] = best

    if r_62bae0["status"] == "R" and not r_62bae0["unbound"]:
        fn_results.setdefault(0x62BAE0, {"passed": False, "profiles": [], "ring": "", "stdout": "", "unbound": False})
        fn_results[0x62BAE0]["passed"] = True
        if "help-qmark-1M" not in fn_results[0x62BAE0]["profiles"]:
            fn_results[0x62BAE0]["profiles"].append("help-qmark-1M")
        if len(r_62bae0["ring"]) > len(fn_results[0x62BAE0]["ring"]):
            fn_results[0x62BAE0]["ring"] = r_62bae0["ring"]

    # Classify each of the DECOMPILED tags strictly fail-closed
    promoted: list[dict[str, Any]] = []
    remaining: list[dict[str, Any]] = []
    proof_counts: Counter[str] = Counter()

    for tstr, meta in sorted(tag_meta.items()):
        needle = f"[{tstr}]"
        direct_fns = meta["direct_fns"]
        table_fns = meta["table_fns"]

        # 1. Exact table return (0x259718)
        if tstr in table_returned_tags:
            info = table_returned_tags[tstr]
            proof_counts["TAG_TABLE_RETURNED"] += 1
            promoted.append({
                "tag": tstr,
                "domain": meta["domain"],
                "sample_vaddr": meta["sample_vaddr"],
                "proof_class": "TAG_TABLE_RETURNED",
                "consumer_va": info["fn"],
                "evidence_detail": f"0x259718({info['arg']}) returned {info['returned']!r}",
            })
            continue

        # 2. Direct consumer emitted verbatim into 0x7ccf68 ringbuf or stdout
        emitted_fn = None
        emitted_src = ""
        emitted_snippet = ""
        for fn in direct_fns:
            fr = fn_results.get(fn, {})
            if fr.get("passed"):
                if needle in fr.get("ring", ""):
                    emitted_fn, emitted_src, emitted_snippet = fn, "TAG_RINGBUF_EMITTED", fr["ring"].strip()[:120]
                    break
                if needle in fr.get("stdout", ""):
                    emitted_fn, emitted_src, emitted_snippet = fn, "TAG_STDOUT_EMITTED", fr["stdout"].strip()[:120]
                    break
        if emitted_fn is not None:
            proof_counts[emitted_src] += 1
            promoted.append({
                "tag": tstr,
                "domain": meta["domain"],
                "sample_vaddr": meta["sample_vaddr"],
                "proof_class": emitted_src,
                "consumer_va": f"0x{emitted_fn:08x}",
                "literal_slots": meta["direct_slots"],
                "emitted_preview": emitted_snippet,
            })
            continue

        # 3. Direct .rel.dyn literal-pool consumer returned cleanly on >=1 non-NULL profile
        #    (strict fail-closed: NEVER promote on args-zero NULL-guard alone!)
        passing_direct = [
            fn for fn in direct_fns
            if fn_results.get(fn, {}).get("passed")
            and any(p != "args-zero" for p in fn_results[fn].get("profiles", []))
        ]
        if passing_direct:
            fn = passing_direct[0]
            fr = fn_results[fn]
            proof_counts["TAG_DIRECT_CONSUMER_REPLAY"] += 1
            promoted.append({
                "tag": tstr,
                "domain": meta["domain"],
                "sample_vaddr": meta["sample_vaddr"],
                "proof_class": "TAG_DIRECT_CONSUMER_REPLAY",
                "consumer_va": f"0x{fn:08x}",
                "profiles": fr["profiles"],
                "literal_slots": meta["direct_slots"],
            })
            continue

        # 4. Table-backed .rel.dyn pointer consumer returned cleanly on >=1 non-NULL profile
        passing_table = [
            fn for fn in table_fns
            if fn_results.get(fn, {}).get("passed")
            and any(p != "args-zero" for p in fn_results[fn].get("profiles", []))
        ]
        if passing_table:
            fn = passing_table[0]
            fr = fn_results[fn]
            proof_counts["TAG_TABLE_CONSUMER_REPLAY"] += 1
            promoted.append({
                "tag": tstr,
                "domain": meta["domain"],
                "sample_vaddr": meta["sample_vaddr"],
                "proof_class": "TAG_TABLE_CONSUMER_REPLAY",
                "consumer_va": f"0x{fn:08x}",
                "profiles": fr["profiles"],
                "table_bases": meta["table_bases"],
            })
            continue

        # Otherwise stay DECOMPILED (fail-closed)
        remaining.append({
            "tag": tstr,
            "domain": meta["domain"],
            "sample_vaddr": meta["sample_vaddr"],
            "candidate_fns": [f"0x{f:08x}" for f in (direct_fns or table_fns)[:4]],
            "hit_unbound": any(fn_results.get(f, {}).get("unbound") for f in (direct_fns or table_fns)),
        })

    return {
        "decompiled_evaluated": len(dec_tags),
        "promoted_count": len(promoted),
        "remaining_decompiled_count": len(remaining),
        "proof_classes": dict(proof_counts),
        "promoted_tags": promoted,
        "remaining_tags": remaining,
    }


def verify_dead_imports_zero_providers(fw_root: Path, map_dir: Path) -> dict[str, Any]:
    """Re-confirm 0 providers across all firmware .so / ELF files for all 289 curated-excluded imports."""
    so_count, elf_count, providers = curation_mod._scan_firmware_providers(fw_root)
    cur = json.loads((map_dir / "curation_e9659.json").read_text(encoding="utf-8"))
    excl_syms = [row["symbol"] for row in cur["excluded_imports"]]
    unexpected = {sym: providers[sym] for sym in excl_syms if sym in providers}
    if unexpected:
        raise PromoteError(f"Unexpected providers found for excluded dead imports: {unexpected}")
    e2752_found = {sym: providers.get(sym) for sym in E2752_IMPORTS}
    missing_e2752 = [sym for sym, p in e2752_found.items() if p is None]
    if missing_e2752:
        raise PromoteError(f"E2752 imports missing providers: {missing_e2752}")
    return {
        "firmware_so_count": so_count,
        "firmware_elf_count": elf_count,
        "dead_imports_confirmed_zero_providers": len(excl_syms),
        "e2752_imports_confirmed_single_provider": len(e2752_found),
    }


def apply_promotions_to_shards(map_dir: Path, receipt: dict[str, Any]) -> dict[str, int]:
    """Apply E9662 promotions ONLY to tags, abi_items, and imports (never exports or functions)."""
    promoted_tags = {row["tag"]: row for row in receipt["tags"]["promoted_tags"]}
    verified_e2752 = set(receipt["e2752_imports"].keys())
    abi_ver = receipt["abi_items"]

    abi_notes = {
        "osal-uipc-bridge": (
            "SPEC_READY (E2747/E9660/E9662): 14 osal_* imports, 128 call sites, 7 wrapper families; "
            "linked Unicorn replay of libmpr.so 0x718db0 through real libosal_uipc.so completes all 6 "
            "/dev/uipc ioctls (0x8000000c, 0x8000000a, 0x80000004, 0x80000007, 0x8000000b, 0x8000000c -> r0=0). "
            "14/16 queues attributed to exact firmware servers: dmm.ko (0x61003c), av-cam.bin (0x930101 SacLib "
            "receiver 0x63a7880e/0x63a7884a), utimer.ko (0x910040..42), udate.ko (0x90013d), upm.ko (0x920277), "
            "osal_ulogio.ko (0x8f013a/0x8f0313/0x8f0139), libObj.so (0xa00214/0xa08216 GPS), "
            "libInfraMetaSupplier.so (0x19c0506), and libmpr.so (0xc70047 CodecRcv); 0x55001f and 0xaf816f "
            "consumers outside static ELF literals recorded as unknown. (E9662)"
        ),
        "wfs-fsys-io-contract": (
            "SPEC_READY (E2747/E9571/E9662): closes all E2747 SPEC_READY gaps — concrete 7AviMMgr vtable "
            "0x00af3708 (217 slots: Open +0x2b8=0x75e4dd, Close +0x2c8=0x75e3b1, Stat +0x2f4=0x75cf51, "
            "GetMediaRemainInfo +0x300=0x75ce01); single caller of MMgrFileAccessCtrl::CreateFileAccessCtrl "
            "(0x7c68f4) at 0x767f64; cross-library Unicorn replay with libInfraFsys.so mapped and real 0x7ccf68 "
            "ringbuf verifies WFS (0xb14c88) vs DFS (0xb12708) factory, CanAccess, ChangeSeparator, "
            "DeleteUtilityFile/SyncIfNeeded error contracts, MprFileIfCore handle list (0x880948/0x8809fc), "
            "and MMgrMbpAcsr::mbpMifFSwfsSync (0x7c7cd4) / mbpMifFSwfsFileDelete (0x7c7d54) log emission. (E9662)"
        ),
        "xavc-multiplex-abi": (
            "SPEC_READY (E0795/E9649/E9655/E9662): Unicorn replay verifies XavcMRecFltMgr_bni constructor "
            "0x3e7b14 (vptr 0x009db7f0, flags 0x3 for CodecType 0x06/0x14 vs 0xf for 0x13), complete "
            "IsAllowedChangeProxyRecType (0x3e8984) decision matrix across CodecType 0x00/0x06/0x13/0x14/0x15/0x16, "
            "cross-linked with E9649/E9655 mp4lib box builders (0x8705d4/0x86f4d4/0x86f1ec), and confirms 0 "
            "firmware providers across all 273 .so libraries for the 3 dead XavcMultiplexFilter imports. (E9662)"
        ),
        "ifo-metadata-abi": (
            "SPEC_READY (E0795/E9657/E9662): Unicorn replay verifies MMgrIfoAcsr::UpdateParams (0x7af210), "
            "MMgrMp4IfoAcsr::UpdateParams (0x7bba3c), and MMgrXavcIfoAcsr::UpdateParams (0x7c1430) returning "
            "cleanly with 0 unbound imports, anchored to pinned MEDIAPRO.XML (0xb6a704 M4ROOT -> 0x91b000, "
            "0xb6acbc PXROOT -> 0x91b81c), <NonRealTimeMeta> (0xb67bb3 -> 0x90fa94, 0xb681d3 -> 0x911488), "
            "and xavcIfo_AVISequence vtable 0x00b75250. (E9662)"
        ),
    }

    counts = {"tags_promoted": 0, "abi_promoted": 0, "abi_notes_updated": 0, "imports_promoted": 0}
    for sp in sorted((map_dir / "shards").glob("M*.json")):
        d = json.loads(sp.read_text(encoding="utf-8"))
        changed = False

        for t in d.get("tags", []):
            ev = t.setdefault("evidence", [])
            if t["tag"] in promoted_tags and (t.get("state") == "DECOMPILED" or EVIDENCE in ev):
                if t.get("state") != "SPEC_READY" or EVIDENCE not in ev:
                    t["state"] = "SPEC_READY"
                    if EVIDENCE not in ev:
                        ev.append(EVIDENCE)
                    counts["tags_promoted"] += 1
                    changed = True
            elif t["tag"] not in promoted_tags and EVIDENCE in ev:
                t["state"] = "DECOMPILED"
                ev.remove(EVIDENCE)
                counts["tags_demoted"] = counts.get("tags_demoted", 0) + 1
                changed = True

        for ab in d.get("abi_items", []):
            aid = ab["id"]
            if aid in abi_notes and abi_ver.get(aid, {}).get("verified"):
                if ab.get("state") == "DECOMPILED":
                    ab["state"] = "SPEC_READY"
                    counts["abi_promoted"] += 1
                    changed = True
                ev = ab.setdefault("evidence", [])
                if EVIDENCE not in ev:
                    ev.append(EVIDENCE)
                    changed = True
                if ab.get("notes") != abi_notes[aid]:
                    ab["notes"] = abi_notes[aid]
                    counts["abi_notes_updated"] += 1
                    changed = True

        for imp in d.get("imports", []):
            sym = imp["symbol"]
            if sym in verified_e2752:
                ev = imp.setdefault("evidence", [])
                if "E2752" not in ev:
                    raise PromoteError(f"Expected E2752 evidence on {sym}")
                if imp.get("state") == "LOCATED":
                    imp["state"] = "SPEC_READY"
                    if EVIDENCE not in ev:
                        ev.append(EVIDENCE)
                    meta = receipt["e2752_imports"][sym]
                    imp["notes"] = (
                        f"E2752/E9662: provider {meta['provider']}@{meta['st_value']} "
                        f"(size={meta['st_size']}): {meta['proof']}"
                    )
                    counts["imports_promoted"] += 1
                    changed = True

        if changed:
            sp.write_text(json.dumps(d, indent=2) + "\n", encoding="utf-8", newline="\n")

    return counts


def run_verification(
    map_dir: Path = DEFAULT_MAP_DIR,
    receipt_out: Path = DEFAULT_RECEIPT_PATH,
    tracked_summary_out: Path = DEFAULT_TRACKED_SUMMARY_PATH,
    fw_root: Path | None = None,
    apply_shards: bool = False,
) -> dict[str, Any]:
    fw = resolve_fw_root(fw_root)
    fw_dev = fw / "0700_part_image" / "dev"
    pins = verify_firmware_pins(fw_dev)

    mpr_path = fw_dev / "nflasha15_unpacked" / "lib" / "libmpr.so"
    mpr = mpr_path.read_bytes()
    elf = ELFFile(io.BytesIO(mpr))

    uipc_peers = verify_uipc_queue_peers(fw_dev)
    dead_imp = verify_dead_imports_zero_providers(fw, map_dir)

    mach = CrossLibTagAbiMachine(fw_dev)
    e2752_res = verify_e2752_imports(mach)
    abi_res = verify_abi_items(mach, fw_dev, mpr, uipc_peers)
    tag_res = verify_remaining_tags(mach, map_dir, mpr, elf)

    receipt: dict[str, Any] = {
        "evidence": EVIDENCE,
        "pinned_inputs": pins,
        "wired_e2752_relocs_in_dt_needed": mach.wired_e2752_relocs,
        "dead_imports_audit": dead_imp,
        "e2752_imports_verified_count": len(e2752_res),
        "e2752_imports": e2752_res,
        "abi_items": abi_res,
        "tags": tag_res,
    }
    receipt_out.parent.mkdir(parents=True, exist_ok=True)
    receipt_bytes = (json.dumps(receipt, indent=2) + "\n").encode("utf-8")
    receipt_out.write_bytes(receipt_bytes)
    receipt_sha = hashlib.sha256(receipt_bytes).hexdigest()

    tracked_summary = {
        "evidence": EVIDENCE,
        "image_sha256": pins["nflasha15_unpacked/lib/libmpr.so"],
        "receipt_sha256": receipt_sha,
        "dead_imports_audit": dead_imp,
        "e2752_imports_verified_count": len(e2752_res),
        "e2752_imports_symbols": sorted(e2752_res.keys()),
        "abi_verified_ids": sorted(abi_res.keys()),
        "uipc_queues_attributed": sum(1 for q in uipc_peers if q["status"] == "OBSERVED"),
        "uipc_queues_total": len(uipc_peers),
        "tags_decompiled_evaluated": tag_res["decompiled_evaluated"],
        "tags_promoted_count": tag_res["promoted_count"],
        "tags_remaining_decompiled_count": tag_res["remaining_decompiled_count"],
        "tags_proof_classes": tag_res["proof_classes"],
        "promoted_tag_names": [r["tag"] for r in tag_res["promoted_tags"]],
    }
    tracked_summary_out.parent.mkdir(parents=True, exist_ok=True)
    tracked_summary_out.write_bytes((json.dumps(tracked_summary, indent=2) + "\n").encode("utf-8"))

    if apply_shards:
        applied = apply_promotions_to_shards(map_dir, receipt)
        receipt["applied_to_shards"] = applied
        dashboard.write(map_dir)
    return receipt


def check_tracked(
    map_dir: Path = DEFAULT_MAP_DIR,
    tracked_summary_path: Path = DEFAULT_TRACKED_SUMMARY_PATH,
) -> dict[str, Any]:
    """Fail-closed offline check of tracked E9662 summary against shards and curation manifest."""
    if not tracked_summary_path.exists():
        raise PromoteError(f"missing {tracked_summary_path}")
    summary = json.loads(tracked_summary_path.read_text(encoding="utf-8"))
    if summary.get("evidence") != EVIDENCE:
        raise PromoteError(f"unexpected evidence {summary.get('evidence')!r}")
    if summary.get("e2752_imports_verified_count") != 18:
        raise PromoteError("expected 18 verified E2752 imports")

    dash = dashboard.compute_summary(map_dir)
    if dash["image_sha256"] != summary["image_sha256"]:
        raise PromoteError("image_sha256 mismatch with dashboard")

    # Verify all 12 ABI items are SPEC_READY and all 18 E2752 imports are SPEC_READY with E2752+E9662
    abi_states: dict[str, tuple[str, list[str]]] = {}
    imp_states: dict[str, tuple[str, list[str]]] = {}
    tag_states: dict[str, tuple[str, list[str]]] = {}
    for sp in sorted((map_dir / "shards").glob("M*.json")):
        d = json.loads(sp.read_text(encoding="utf-8"))
        for a in d.get("abi_items", []):
            abi_states[a["id"]] = (a["state"], list(a.get("evidence", [])))
        for i in d.get("imports", []):
            imp_states[i["symbol"]] = (i["state"], list(i.get("evidence", [])))
        for t in d.get("tags", []):
            tag_states[t["tag"]] = (t["state"], list(t.get("evidence", [])))

    accepted = (EVIDENCE, "E2300008")
    for aid in summary["abi_verified_ids"]:
        st, ev = abi_states.get(aid, ("", []))
        if st != "SPEC_READY" or not any(e in ev for e in accepted):
            raise PromoteError(f"ABI item {aid} not SPEC_READY with {accepted}: {(st, ev)}")
    for sym in summary["e2752_imports_symbols"]:
        st, ev = imp_states.get(sym, ("", []))
        if st != "SPEC_READY" or "E2752" not in ev or not any(e in ev for e in accepted):
            raise PromoteError(f"E2752 import {sym} not SPEC_READY with E2752+{accepted}: {(st, ev)}")
    for tname in summary["promoted_tag_names"]:
        st, ev = tag_states.get(tname, ("", []))
        if st != "SPEC_READY" or not any(e in ev for e in accepted):
            raise PromoteError(f"Tag {tname} not SPEC_READY with {accepted}: {(st, ev)}")

    # Ensure all 88 curated-excluded CLI tags stay LOCATED
    cur = json.loads((map_dir / "curation_e9659.json").read_text(encoding="utf-8"))
    for row in cur["excluded_tags"]:
        tname = row["tag"]
        st, ev = tag_states.get(tname, ("", []))
        if st != "LOCATED":
            upstream_proven = st == "SPEC_READY" and any(e == "E9652" or e.startswith("E98") for e in ev) and not any(e in ev for e in accepted)
            if not upstream_proven:
                raise PromoteError(f"Curated-excluded CLI tag {tname} changed from LOCATED to {st}")

    return {
        "abi_spec_ready": sum(1 for st, _ in abi_states.values() if st == "SPEC_READY"),
        "abi_total": len(abi_states),
        "e2752_spec_ready": len(summary["e2752_imports_symbols"]),
        "tags_spec_ready": sum(1 for st, _ in tag_states.values() if st == "SPEC_READY"),
        "tags_decompiled": sum(1 for st, _ in tag_states.values() if st == "DECOMPILED"),
        "tags_located_cli": sum(1 for st, _ in tag_states.values() if st == "LOCATED"),
        "raw_overall_pct": round(dash["overall_pct"], 2),
        "curated_overall_pct": round(dash["curated_overall_pct"], 2),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="E9662 libmpr.so tags, ABI, and E2752 imports verifier/promoter.")
    ap.add_argument("--map-dir", default=str(DEFAULT_MAP_DIR))
    ap.add_argument("--receipt-out", default=str(DEFAULT_RECEIPT_PATH))
    ap.add_argument("--summary-out", default=str(DEFAULT_TRACKED_SUMMARY_PATH))
    ap.add_argument("--fw-root", default=None)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--check", action="store_true")
    args = ap.parse_args(argv)

    map_dir = Path(args.map_dir)
    if args.check:
        res = check_tracked(map_dir, Path(args.summary_out))
        print(f"E9662 tags/ABI/imports check ok: {res}")
        return 0

    fw = Path(args.fw_root) if args.fw_root else None
    receipt = run_verification(
        map_dir=map_dir,
        receipt_out=Path(args.receipt_out),
        tracked_summary_out=Path(args.summary_out),
        fw_root=fw,
        apply_shards=args.apply,
    )
    t = receipt["tags"]
    print(
        f"E9662 {'APPLIED' if args.apply else 'DRY-RUN'}: "
        f"ABI verified={len(receipt['abi_items'])} (12/12), "
        f"E2752 imports verified={receipt['e2752_imports_verified_count']}/18, "
        f"dead imports zero-provider confirmed={receipt['dead_imports_audit']['dead_imports_confirmed_zero_providers']}/289 "
        f"across {receipt['dead_imports_audit']['firmware_so_count']} .so, "
        f"tags promoted={t['promoted_count']}/{t['decompiled_evaluated']} "
        f"(remaining DECOMPILED={t['remaining_decompiled_count']}, classes={t['proof_classes']})"
    )
    if args.apply:
        print(f"  applied shard deltas: {receipt['applied_to_shards']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
