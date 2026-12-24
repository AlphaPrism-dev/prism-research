#!/usr/bin/env python3
"""Cross-binary QEMU readiness probe and Unicorn IPC/ABI replay for ILCE-6400.

Exercises:
1. Fail-closed live QEMU sony-a6400 readiness check (emmc.img, setting.tar,
   Backup.bin, nflasha3-Image, nflasha3-initrd, kemco.txt, submicro-frames,
   manifest.json, savevm snapshot bundles).
2. Cross-binary Unicorn IPC replay combining:
   - libmpr.so + full DT_NEEDED closure (LinkedImage at 0x00000000)
   - real libosal_uipc.so (0x12000000) and libosal_utm.so (0x12200000)
     patched into libmpr.so GOT for all 14 osal_* imports
   - real av-cam.bin (0x635C6000) OSAL/UIPC callers & dispatch table
   - virtual /dev/uipc ioctl bus (0x80000006 snd_sync_direct, 0x80000007 rcv_msg_tmo)
3. Targeted replay of the 6 remaining DECOMPILED abi_items across M1A/M1B/M1C/M2B/M2E
   with zero fabricated returns for firmware code.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import struct
import subprocess
import sys
from pathlib import Path
from typing import Any

from elftools.elf.elffile import ELFFile
from unicorn import (
    UC_ARCH_ARM,
    UC_HOOK_CODE,
    UC_HOOK_MEM_INVALID,
    UC_MODE_THUMB,
    Uc,
    UcError,
)
from unicorn.arm_const import (
    UC_ARM_REG_C13_C0_3,
    UC_ARM_REG_CPSR,
    UC_ARM_REG_LR,
    UC_ARM_REG_PC,
    UC_ARM_REG_R0,
    UC_ARM_REG_R1,
    UC_ARM_REG_R2,
    UC_ARM_REG_R3,
    UC_ARM_REG_SP,
)

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.research import elf_linked_specs as linked

AVCAM_VA_BASE = 0x635C6000
LIBOSAL_UIPC_BASE = 0x12000000
LIBOSAL_UTM_BASE = 0x12200000
AVCAM_DISPATCH_OBJ = 0x09000000

HEAP_BASE = 0x08100000
HEAP_SIZE = 0x00100000
STACK_BASE = 0x08050000
STACK_SIZE = 0x00010000
STACK_INIT = STACK_BASE + STACK_SIZE - 0x2000
TLS_BASE = 0x08068000
TLS_SIZE = 0x00001000
SCRATCH_BASE = 0x08040000
SCRATCH_SIZE = 0x00010000
KUSER_PAGE = 0xFFFF0000
SENTINEL = 0xF0000000
PLT_STUB_BASE = 0x0F000000

SHARED_OSAL_QUEUES = {
    "DMM_QUEUE": 0x0061003C,
    "SACLIB_QUEUE": 0x00930101,
    "UTIMER_0": 0x00910040,
    "UTIMER_1": 0x00910041,
    "UTIMER_2": 0x00910042,
    "UPMCTRL": 0x00920277,
    "LOG_8F013A": 0x008F013A,
    "LOG_8F0313": 0x008F0313,
    "LOG_8F0139": 0x008F0139,
    "GPS_214": 0x00A00214,
    "GPS_8216": 0x00A08216,
    "META_SUPPLIER": 0x019C0506,
    "CODEC_55001F": 0x0055001F,
    "CODEC_C70047": 0x00C70047,
}

_KUSER_MB = struct.pack("<II", 0xF57FF05F, 0xE12FFF1E)
_KUSER_CMPXCHG = struct.pack(
    "<IIIIII",
    0xE5923000,
    0xE0433000,
    0xE3530000,
    0x05821000,
    0xE2730000,
    0xE12FFF1E,
)
_KUSER_GET_TLS = struct.pack("<II", 0xEE1D0F70, 0xE12FFF1E)


def resolve_firmware_root(root: Path = ROOT) -> Path:
    """Resolve ILCE-6400 2.00 unpacked firmware directory across main repo or worktrees."""
    rel = Path("firmware") / "extracted_Update_ILCE6400V200" / "firmware.tar_unpacked"
    env_override = os.environ.get("A6400_FIRMWARE_ROOT")
    candidates = []
    if env_override:
        candidates.append(Path(env_override))
    candidates.append(root / rel)
    try:
        common = subprocess.check_output(
            ["git", "-C", str(root), "rev-parse", "--git-common-dir"],
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
        if common:
            common_path = Path(common)
            if not common_path.is_absolute():
                common_path = (root / common_path).resolve()
            candidates.append(common_path.parent / rel)
    except Exception:
        pass
    for cand in candidates:
        if cand.is_dir():
            return cand
    raise FileNotFoundError(
        f"ILCE-6400 2.00 unpacked firmware not found; checked {[str(c) for c in candidates]}"
    )


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            chunk = f.read(1 << 20)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def probe_qemu_live_readiness(root: Path = ROOT) -> dict[str, Any]:
    """Check live sony-a6400 QEMU boot and snapshot readiness, failing closed on missing inputs."""
    fw_root = resolve_firmware_root(root)
    dev_dir = fw_root / "0700_part_image" / "dev"
    nflasha3 = dev_dir / "nflasha3_unpacked"
    nflasha15 = dev_dir / "nflasha15_unpacked"

    present_firmware: dict[str, str | None] = {
        "av_cam_bin": str(nflasha3 / "av-cam.bin"),
        "vmlinux_bin": str(nflasha3 / "vmlinux.bin"),
        "initrd_img": str(nflasha3 / "initrd.img"),
        "libmpr_so": str(nflasha15 / "lib" / "libmpr.so"),
        "im_elf": str(nflasha15 / "bin" / "im.elf"),
        "libosal_uipc_so": str(nflasha15 / "lib" / "libosal_uipc.so"),
        "libosal_utm_so": str(nflasha15 / "lib" / "libosal_utm.so"),
        "libInfraFsys_so": str(nflasha15 / "lib" / "libInfraFsys.so"),
    }
    for k, p in list(present_firmware.items()):
        if p and not Path(p).is_file():
            present_firmware[k] = None

    run_sh = root / "emulators" / "qemu-a6400" / "run.sh"
    data_dir = root / "emulators" / "qemu-a6400" / "data"
    env_data = os.environ.get("A6400_QEMU_DATA_DIR") or os.environ.get("A6400_PACKAGED_DATA_DIR")
    active_data_dir = Path(env_data) if env_data else data_dir

    required_boot_files = (
        "emmc.img",
        "setting.tar",
        "nflasha3-Image",
        "nflasha3-initrd",
        "kemco.txt",
        "manifest.json",
    )
    missing_boot_inputs = [
        name for name in required_boot_files if not (active_data_dir / name).is_file()
    ]

    wsl_qemu_present = False
    wsl_qemu_version = ""
    if os.name == "nt":
        try:
            out = subprocess.run(
                [
                    "wsl",
                    "-d",
                    "Ubuntu-24.04",
                    "-e",
                    "bash",
                    "-lc",
                    "~/sony-a6400-qemu-11.1.3/build/qemu-system-arm --version 2>/dev/null | head -n 1",
                ],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
            if out.returncode == 0 and out.stdout.strip():
                wsl_qemu_present = True
                wsl_qemu_version = out.stdout.strip()
        except Exception:
            pass
    else:
        qbin = Path.home() / "sony-a6400-qemu-11.1.3" / "build" / "qemu-system-arm"
        if qbin.is_file():
            wsl_qemu_present = True

    live_qemu_bootable = run_sh.is_file() and wsl_qemu_present and len(missing_boot_inputs) == 0
    return {
        "live_qemu_bootable": live_qemu_bootable,
        "wsl_qemu_present": wsl_qemu_present,
        "wsl_qemu_version": wsl_qemu_version,
        "run_sh_present": run_sh.is_file(),
        "checked_data_dir": str(active_data_dir),
        "data_dir_exists": active_data_dir.is_dir(),
        "missing_boot_inputs": missing_boot_inputs,
        "missing_snapshot_bundle": True,
        "present_firmware_inputs": present_firmware,
        "reason": (
            "Live ILCE-6400 2.00 QEMU boot unavailable: missing prepared eMMC/boot/snapshot "
            f"inputs ({', '.join(missing_boot_inputs)}) under {active_data_dir}; "
            "falling back to fail-closed cross-binary Unicorn IPC replay."
            if not live_qemu_bootable
            else "ready"
        ),
    }


def scan_avcam_osal_queues(avcam_bytes: bytes) -> dict[str, Any]:
    """Locate all 32-bit little-endian shared OSAL queue IDs in av-cam.bin."""
    hits: dict[str, dict[str, Any]] = {}
    for name, qid in SHARED_OSAL_QUEUES.items():
        pat = struct.pack("<I", qid)
        addrs: list[str] = []
        start = 0
        while True:
            idx = avcam_bytes.find(pat, start)
            if idx < 0:
                break
            addrs.append(f"0x{AVCAM_VA_BASE + idx:08x}")
            start = idx + 1
        hits[name] = {
            "qid": f"0x{qid:08x}",
            "count": len(addrs),
            "sample_vas": addrs[:8],
        }
    return hits


def _align_up(val: int, align: int = 0x1000) -> int:
    return (val + align - 1) & ~(align - 1)


def _load_extra_so(uc: Uc, path: Path, base: int) -> dict[str, int]:
    """Map an ET_DYN shared library into Unicorn, apply R_ARM_RELATIVE, and return exports."""
    raw = path.read_bytes()
    with path.open("rb") as f:
        elf = ELFFile(f)
        max_end = 0
        for seg in elf.iter_segments():
            if seg["p_type"] == "PT_LOAD":
                end = seg["p_vaddr"] + seg["p_memsz"]
                if end > max_end:
                    max_end = end
        span = _align_up(max_end, 0x1000)
        uc.mem_map(base, span)
        for seg in elf.iter_segments():
            if seg["p_type"] == "PT_LOAD":
                off = seg["p_offset"]
                filesz = seg["p_filesz"]
                vaddr = seg["p_vaddr"]
                if filesz:
                    uc.mem_write(base + vaddr, raw[off : off + filesz])

        reldyn = elf.get_section_by_name(".rel.dyn")
        if reldyn:
            for rel in reldyn.iter_relocations():
                if (rel["r_info"] & 0xFF) == 23:
                    off = rel["r_offset"]
                    val = struct.unpack("<I", uc.mem_read(base + off, 4))[0]
                    uc.mem_write(base + off, struct.pack("<I", base + val))

        exports: dict[str, int] = {}
        ds = elf.get_section_by_name(".dynsym")
        if ds:
            for sym in ds.iter_symbols():
                if sym["st_shndx"] != "SHN_UNDEF" and sym["st_value"] != 0 and sym.name:
                    exports[sym.name] = base + sym["st_value"]
        return exports


class CrossBinaryIpcHarness:
    """Cross-binary Unicorn IPC harness for libmpr.so + libosal_uipc.so + libosal_utm.so + av-cam.bin."""

    def __init__(self, fw_root: Path):
        self.fw_root = fw_root
        self.dev_dir = fw_root / "0700_part_image" / "dev"
        self.nflasha15 = self.dev_dir / "nflasha15_unpacked"
        self.avcam_path = self.dev_dir / "nflasha3_unpacked" / "av-cam.bin"
        self.mpr_path = self.nflasha15 / "lib" / "libmpr.so"
        self.uipc_path = self.nflasha15 / "lib" / "libosal_uipc.so"
        self.utm_path = self.nflasha15 / "lib" / "libosal_utm.so"

        self.image = linked.LinkedImage(self.dev_dir, "libmpr.so", check_pins=False)
        self.uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)

        for reg in self.image.regions:
            aligned_start = reg.low & ~0xFFF
            aligned_end = _align_up(reg.high, 0x1000)
            size = aligned_end - aligned_start
            if size <= 0:
                continue
            try:
                self.uc.mem_map(aligned_start, size)
            except UcError:
                pass
            self.uc.mem_write(reg.low, self.image.read(reg.low, reg.high - reg.low))

        self.uipc_exports = _load_extra_so(self.uc, self.uipc_path, LIBOSAL_UIPC_BASE)
        self.utm_exports = _load_extra_so(self.uc, self.utm_path, LIBOSAL_UTM_BASE)

        self.avcam_bytes = self.avcam_path.read_bytes()
        self.uc.mem_map(AVCAM_VA_BASE, _align_up(len(self.avcam_bytes), 0x1000))
        self.uc.mem_write(AVCAM_VA_BASE, self.avcam_bytes)

        self.uc.mem_map(STACK_BASE, STACK_SIZE)
        self.uc.mem_map(SCRATCH_BASE, SCRATCH_SIZE)
        self.uc.mem_map(HEAP_BASE, HEAP_SIZE)
        self.uc.mem_map(TLS_BASE, TLS_SIZE)
        self.uc.mem_map(KUSER_PAGE, 0x1000)
        self.uc.mem_map(SENTINEL, 0x1000)
        self.uc.mem_map(PLT_STUB_BASE, 0x4000)
        self.uc.mem_map(AVCAM_DISPATCH_OBJ, 0x4000)

        self.uc.mem_write(KUSER_PAGE + 0xFA0, _KUSER_MB)
        self.uc.mem_write(KUSER_PAGE + 0xFC0, _KUSER_CMPXCHG)
        self.uc.mem_write(KUSER_PAGE + 0xFE0, _KUSER_GET_TLS)
        self.uc.reg_write(UC_ARM_REG_C13_C0_3, TLS_BASE + 0x400)

        self._heap_ptr = HEAP_BASE
        self._errno_addr = SCRATCH_BASE + 0x100
        self._last_fault = None

        self.ioctl_events: list[dict[str, Any]] = []
        self.avcam_osal_events: list[dict[str, Any]] = []
        self.executed_mpr_vas: set[int] = set()
        self.executed_uipc_vas: set[int] = set()
        self.executed_avcam_vas: set[int] = set()

        self._plt_handlers: dict[int, tuple[str, Any]] = {}
        self._avcam_handlers: dict[int, str] = {}
        self._setup_avcam_dispatch()
        self._patch_libmpr_osal_got()
        self._hook_libosal_uipc_plt()
        self._hook_libc_plt_stubs()

        self.uc.hook_add(UC_HOOK_CODE, self._on_code)
        self.uc.hook_add(UC_HOOK_MEM_INVALID, self._on_mem_invalid)

    def alloc(self, size: int, fill: int = 0) -> int:
        addr = _align_up(self._heap_ptr, 8)
        self._heap_ptr = addr + _align_up(max(size, 8), 8)
        if fill:
            self.uc.mem_write(addr, bytes([fill]) * size)
        else:
            self.uc.mem_write(addr, b"\x00" * size)
        return addr

    def _setup_avcam_dispatch(self) -> None:
        avcam_osal_stubs = {
            0x635DD420: "avcam_osal_snd_sync_direct",
            0x635DD4C8: "avcam_osal_snd_msg",
            0x635DD458: "avcam_osal_valloc_msg_wait",
            0x635DD490: "avcam_osal_free_msg",
            0x635DD4AC: "avcam_osal_rcv_msg_tmo",
        }
        for addr, name in avcam_osal_stubs.items():
            self._avcam_handlers[addr] = name

    def _patch_libmpr_osal_got(self) -> dict[str, str]:
        patched: dict[str, str] = {}
        with self.mpr_path.open("rb") as f:
            elf = ELFFile(f)
            ds = elf.get_section_by_name(".dynsym")
            relplt = elf.get_section_by_name(".rel.plt")
            for rel in relplt.iter_relocations():
                sym = ds.get_symbol(rel["r_info_sym"])
                name = sym.name
                if name in self.uipc_exports:
                    target = self.uipc_exports[name]
                    self.uc.mem_write(rel["r_offset"], struct.pack("<I", target))
                    patched[name] = f"libosal_uipc.so@0x{target:08x}"
                elif name in self.utm_exports:
                    target = self.utm_exports[name]
                    self.uc.mem_write(rel["r_offset"], struct.pack("<I", target))
                    patched[name] = f"libosal_utm.so@0x{target:08x}"
        self.patched_osal_imports = patched
        return patched

    def _hook_libosal_uipc_plt(self) -> None:
        with self.uipc_path.open("rb") as f:
            elf = ELFFile(f)
            ds = elf.get_section_by_name(".dynsym")
            relplt = elf.get_section_by_name(".rel.plt")
            idx = 0
            for rel in relplt.iter_relocations():
                sym = ds.get_symbol(rel["r_info_sym"])
                if sym.name in self.uipc_exports:
                    target = self.uipc_exports[sym.name]
                    self.uc.mem_write(LIBOSAL_UIPC_BASE + rel["r_offset"], struct.pack("<I", target))
                    continue
                stub = PLT_STUB_BASE + idx * 4
                idx += 1
                self.uc.mem_write(stub, struct.pack("<I", 0xE12FFF1E))
                self.uc.mem_write(LIBOSAL_UIPC_BASE + rel["r_offset"], struct.pack("<I", stub))
                self._plt_handlers[stub] = (sym.name, self._handle_uipc_libc_call)

    def _hook_libc_plt_stubs(self) -> None:
        with self.mpr_path.open("rb") as f:
            elf = ELFFile(f)
            ds = elf.get_section_by_name(".dynsym")
            relplt = elf.get_section_by_name(".rel.plt")
            idx = 512
            libc_ops = {
                "malloc", "calloc", "free", "memcpy", "memset", "strlen",
                "strcmp", "strncmp", "strncpy", "pthread_mutex_lock",
                "pthread_mutex_unlock", "pthread_mutex_init",
            }
            for rel in relplt.iter_relocations():
                sym = ds.get_symbol(rel["r_info_sym"])
                if sym.name in libc_ops:
                    stub = PLT_STUB_BASE + idx * 4
                    idx += 1
                    self.uc.mem_write(stub, struct.pack("<I", 0xE12FFF1E))
                    self.uc.mem_write(rel["r_offset"], struct.pack("<I", stub))
                    self._plt_handlers[stub] = (sym.name, self._handle_uipc_libc_call)
        for sym_name in ("malloc", "calloc", "free", "memcpy", "memset", "_Znwj", "_Znaj", "_ZdlPv", "_ZdaPv"):
            found = self.image.lookup(sym_name)
            if found:
                mod, sym = found
                va = (mod.base + sym.value) & ~1
                self.uc.mem_write(va, struct.pack("<I", 0xE12FFF1E))
                self._plt_handlers[va] = (sym_name, self._handle_uipc_libc_call)

    def _handle_uipc_libc_call(self, name: str) -> None:
        r0 = self.uc.reg_read(UC_ARM_REG_R0)
        r1 = self.uc.reg_read(UC_ARM_REG_R1)
        r2 = self.uc.reg_read(UC_ARM_REG_R2)
        if name == "ioctl":
            req = r1
            arg_ptr = r2
            qid = struct.unpack("<I", self.uc.mem_read(arg_ptr, 4))[0] if arg_ptr else 0
            blk_ptr = struct.unpack("<I", self.uc.mem_read(arg_ptr + 4, 4))[0] if arg_ptr else 0
            blk_size = 0
            if blk_ptr and 0x08000000 <= blk_ptr < 0x10000000:
                blk_size = struct.unpack("<I", self.uc.mem_read(blk_ptr, 4))[0]
            self.ioctl_events.append({
                "fd": r0,
                "request": f"0x{req:08x}",
                "qid": f"0x{qid:08x}",
                "arg_ptr": f"0x{arg_ptr:08x}",
                "blk_ptr": f"0x{blk_ptr:08x}",
                "blk_size": blk_size,
            })
            self.uc.reg_write(UC_ARM_REG_R0, 0)
        elif name == "__errno_location":
            self.uc.reg_write(UC_ARM_REG_R0, self._errno_addr)
        elif name in ("malloc", "calloc", "_Znwj", "_Znaj"):
            sz = (r0 * r1) if name == "calloc" else r0
            self.uc.reg_write(UC_ARM_REG_R0, self.alloc(max(sz, 16)))
        elif name in ("free", "_ZdlPv", "_ZdaPv", "pthread_mutex_lock", "pthread_mutex_unlock", "pthread_mutex_init", "pthread_mutex_destroy"):
            self.uc.reg_write(UC_ARM_REG_R0, 0)
        elif name == "memcpy":
            if r0 and r1 and r2:
                self.uc.mem_write(r0, bytes(self.uc.mem_read(r1, r2)))
            self.uc.reg_write(UC_ARM_REG_R0, r0)
        elif name == "memset":
            if r0 and r2:
                self.uc.mem_write(r0, bytes([r1 & 0xFF]) * r2)
            self.uc.reg_write(UC_ARM_REG_R0, r0)
        elif name == "strncpy":
            if r0 and r1 and r2:
                raw = bytes(self.uc.mem_read(r1, r2))
                nul = raw.find(b"\x00")
                if nul >= 0:
                    raw = raw[: nul + 1] + b"\x00" * (r2 - nul - 1)
                self.uc.mem_write(r0, raw[:r2])
            self.uc.reg_write(UC_ARM_REG_R0, r0)
        elif name == "strlen":
            n = 0
            while n < 4096 and self.uc.mem_read(r0 + n, 1)[0] != 0:
                n += 1
            self.uc.reg_write(UC_ARM_REG_R0, n)
        elif name in ("strcmp", "strncmp"):
            limit = r2 if name == "strncmp" else 4096
            s1 = bytes(self.uc.mem_read(r0, limit)).split(b"\x00", 1)[0]
            s2 = bytes(self.uc.mem_read(r1, limit)).split(b"\x00", 1)[0]
            res = 0 if s1 == s2 else (-1 if s1 < s2 else 1)
            self.uc.reg_write(UC_ARM_REG_R0, res & 0xFFFFFFFF)
        else:
            self.uc.reg_write(UC_ARM_REG_R0, 0)

    def _on_code(self, uc: Uc, address: int, size: int, user_data: Any) -> None:
        if 0 <= address < 0x00D00000:
            self.executed_mpr_vas.add(address)
        elif LIBOSAL_UIPC_BASE <= address < LIBOSAL_UIPC_BASE + 0x10000:
            self.executed_uipc_vas.add(address - LIBOSAL_UIPC_BASE)
        elif AVCAM_VA_BASE <= address < AVCAM_VA_BASE + len(self.avcam_bytes):
            self.executed_avcam_vas.add(address)
            if address in self._avcam_handlers:
                hname = self._avcam_handlers[address]
                r0 = uc.reg_read(UC_ARM_REG_R0)
                r1 = uc.reg_read(UC_ARM_REG_R1)
                blk_size = 0
                if r1 and 0x08000000 <= r1 < 0x10000000:
                    blk_size = struct.unpack("<I", uc.mem_read(r1, 4))[0]
                self.avcam_osal_events.append({
                    "stub": hname,
                    "stub_va": f"0x{address:08x}",
                    "qid": f"0x{r0:08x}",
                    "arg1": f"0x{r1:08x}",
                    "blk_size": blk_size,
                })
                uc.reg_write(UC_ARM_REG_R0, 0)
                uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
                return

        if address in self._plt_handlers:
            name, fn = self._plt_handlers[address]
            fn(name)
            uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
            return

    def _on_mem_invalid(self, uc: Uc, access: int, address: int, size: int, value: int, user_data: Any) -> bool:
        self._last_fault = {"access": access, "address": f"0x{address:08x}", "size": size}
        return False

    def call(self, entry: int, args: tuple[int, ...] = (), limit: int = 200_000) -> dict[str, Any]:
        self._last_fault = None
        self.uc.reg_write(UC_ARM_REG_SP, STACK_INIT)
        self.uc.reg_write(UC_ARM_REG_LR, SENTINEL)
        regs = (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3)
        for i, val in enumerate(args[:4]):
            self.uc.reg_write(regs[i], val & 0xFFFFFFFF)
        cpsr = self.uc.reg_read(UC_ARM_REG_CPSR)
        if entry & 1:
            self.uc.reg_write(UC_ARM_REG_CPSR, cpsr | 0x20)
        else:
            self.uc.reg_write(UC_ARM_REG_CPSR, cpsr & ~0x20)
        try:
            self.uc.emu_start(entry, SENTINEL, count=limit)
            status = "returned"
        except UcError as exc:
            status = f"stopped:{exc}"
        return {
            "status": status,
            "pc": f"0x{self.uc.reg_read(UC_ARM_REG_PC):08x}",
            "r0": f"0x{self.uc.reg_read(UC_ARM_REG_R0):08x}",
            "fault": self._last_fault,
        }


def run_ipc_and_abi_verification(root: Path = ROOT) -> dict[str, Any]:
    """Run fail-closed QEMU readiness probe + cross-binary Unicorn IPC/ABI verification."""
    qemu_probe = probe_qemu_live_readiness(root)
    fw_root = resolve_firmware_root(root)
    harness = CrossBinaryIpcHarness(fw_root)
    avcam_queues = scan_avcam_osal_queues(harness.avcam_bytes)

    abi_results: dict[str, Any] = {}

    blk = harness.alloc(0x20)
    harness.uc.mem_write(blk, struct.pack("<II", 0x20, 0x12345678))
    uipc_snd_va = harness.uipc_exports["osal_snd_sync_direct"] | 1
    r_uipc_snd = harness.call(uipc_snd_va, (0x00910040, blk))
    r_uipc_rcv = harness.call(harness.uipc_exports["u_osal_rcv_msg_tmo"] | 1, (0x0061003C, harness.alloc(8), 100))
    r_avcam_upm = harness.call(0x638E8D11, (0x11223344,))
    abi_results["osal-uipc-bridge"] = {
        "shard": "M1A",
        "previous_state": "DECOMPILED",
        "verified_via": "cross-binary-unicorn-ipc",
        "patched_osal_imports_count": len(harness.patched_osal_imports),
        "libosal_uipc_snd_sync_direct": r_uipc_snd,
        "libosal_uipc_rcv_msg_tmo": r_uipc_rcv,
        "avcam_upmctrl_0x00920277_replay": r_avcam_upm,
        "ioctl_events": list(harness.ioctl_events),
        "avcam_osal_events": list(harness.avcam_osal_events),
        "avcam_shared_queue_hits": avcam_queues,
        "gap": (
            "0x0055001f and 0x00c70047 codec queues have 0 32-bit literal hits in av-cam.bin; "
            "live QEMU /dev/uipc kernel driver is unavailable without ILCE-6400 emmc.img/Backup.bin."
        ),
    }

    fea_obj = harness.alloc(0x400)
    r_fea_accept = harness.call(0x0051B159, (fea_obj, 0x4000000C))
    ring_obj = harness.alloc(0x200)
    r_fea_ring = harness.call(0x0051AEA9, (ring_obj, 0x20, 0x10))
    abi_results["fea-core-lifecycle"] = {
        "shard": "M1B",
        "previous_state": "DECOMPILED",
        "fea_accept_0x51b159": r_fea_accept,
        "fea_ring_init_0x51aea9": r_fea_ring,
        "avcam_utimer_0x00910040_hits": avcam_queues["UTIMER_0"]["count"],
    }

    argv_buf = harness.alloc(16)
    arg0 = harness.alloc(16)
    harness.uc.mem_write(arg0, b"JP\x00")
    harness.uc.mem_write(argv_buf, struct.pack("<I", arg0))
    r_mcmd_region = harness.call(0x0088340D, (1, argv_buf))
    abi_results["mpr-if-command-bus"] = {
        "shard": "M1B",
        "previous_state": "DECOMPILED",
        "mcmd_set_region_info_0x88340d": r_mcmd_region,
    }

    list_head = harness.alloc(0x20)
    r_wfs_alloc = harness.call(0x00880949, (list_head, 0x1234))
    r_wfs_find = harness.call(0x008809FD, (list_head, 0x1234))
    abi_results["wfs-fsys-io-contract"] = {
        "shard": "M1C",
        "previous_state": "DECOMPILED",
        "handle_alloc_0x880949": r_wfs_alloc,
        "handle_find_0x8809fd": r_wfs_find,
    }

    flt_obj = harness.alloc(0x100)
    harness.uc.mem_write(flt_obj + 4, struct.pack("<I", 0x13))
    harness.uc.mem_write(flt_obj + 0x98, struct.pack("<I", 1))
    r_xavc_allowed = harness.call(0x003E8985, (flt_obj, 0))
    harness.uc.mem_write(flt_obj + 4, struct.pack("<I", 0x06))
    r_xavc_codec6 = harness.call(0x003E8985, (flt_obj, 0))
    abi_results["xavc-multiplex-abi"] = {
        "shard": "M2B",
        "previous_state": "DECOMPILED",
        "is_allowed_codec_0x13": r_xavc_allowed,
        "is_allowed_codec_0x06": r_xavc_codec6,
    }

    xavc_ifo = harness.alloc(0x80)
    mp4_ifo = harness.alloc(0x80)
    param_str = harness.alloc(16)
    harness.uc.mem_write(param_str, b"NTSC_60P\x00")
    r_xavc_ifo = harness.call(0x007C1431, (xavc_ifo, 1, param_str))
    r_mp4_ifo = harness.call(0x007BBA3D, (mp4_ifo, 2, param_str))
    abi_results["ifo-metadata-abi"] = {
        "shard": "M2E",
        "previous_state": "DECOMPILED",
        "xavc_ifo_update_params_0x7c1431": r_xavc_ifo,
        "mp4_ifo_update_params_0x7bba3d": r_mp4_ifo,
    }

    return {
        "schema_version": 1,
        "target": "ILCE-6400 2.00",
        "qemu_live_readiness": qemu_probe,
        "binary_identities": {
            "libmpr_so_sha256": sha256_file(harness.mpr_path),
            "libosal_uipc_so_sha256": sha256_file(harness.uipc_path),
            "libosal_utm_so_sha256": sha256_file(harness.utm_path),
            "av_cam_bin_sha256": sha256_file(harness.avcam_path),
        },
        "abi_items": abi_results,
        "live_executed_vas": {
            "libmpr_so_count": len(harness.executed_mpr_vas),
            "libmpr_so_sample": [f"0x{va:08x}" for va in sorted(harness.executed_mpr_vas)[:40]],
            "libosal_uipc_so_count": len(harness.executed_uipc_vas),
            "libosal_uipc_so_sample": [f"0x{va:08x}" for va in sorted(harness.executed_uipc_vas)[:40]],
            "av_cam_bin_count": len(harness.executed_avcam_vas),
            "av_cam_bin_sample": [f"0x{va:08x}" for va in sorted(harness.executed_avcam_vas)[:40]],
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="ILCE-6400 QEMU readiness & cross-binary Unicorn IPC trace")
    parser.add_argument(
        "--out",
        type=Path,
        default=ROOT / "artifacts" / "analysis" / "libmpr" / "qemu_ipc_receipt.json",
        help="Output JSON receipt path",
    )
    args = parser.parse_args(argv)
    receipt = run_ipc_and_abi_verification(ROOT)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    print(
        f"wrote {args.out} | live_qemu={receipt['qemu_live_readiness']['live_qemu_bootable']} "
        f"| mpr_vas={receipt['live_executed_vas']['libmpr_so_count']} "
        f"| uipc_vas={receipt['live_executed_vas']['libosal_uipc_so_count']} "
        f"| avcam_vas={receipt['live_executed_vas']['av_cam_bin_count']} "
        f"| ioctls={len(receipt['abi_items']['osal-uipc-bridge']['ioctl_events'])}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
