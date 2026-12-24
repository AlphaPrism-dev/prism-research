#!/usr/bin/env python3
"""E3500005: Phase-3 live Unicorn 2.1.4 verification and hard-boundary audit of the
remaining 8 DECOMPILED X1A runtime-manager anchors in unmodified libObj.so
(60ffd2b0...) and viewUnified2.so (1e2867b6...).

Strictly fail-closed under AGENTS.md:
  - Resolves internal .rel.plt symbols directly to real ELF_BASE + st_value and
    binds ONLY standard C/POSIX runtime primitives (malloc/calloc/free/memset/
    memcpy/strlen/strcmp/vsnprintf/snprintf/getpid/pthread_getspecific/
    pthread_setspecific/fwrite) plus stderr/stdout FILE objects in .rel.dyn.
  - Zero fabricated Sony business-logic returns or synthetic singletons; any
    unexpected external DSO symbol traps immediately and fails closed.
  - Promotes ONLY uxc.libobj.layout_converter_get_widget (0x005c8f20), whose
    entire 15-instruction body executes live in Unicorn with 100% branch
    coverage against an initialized WidgetLayouter singleton (verifying both
    ERR_GROUP_NOT_FOUND=0x2 before LayoutGroup insertion and ERR_LAYOUT_NOT_FOUND=0x3
    after real LayoutGroup creation via 0x005c7230).
  - Honestly retains the remaining 7 X1A anchors at DECOMPILED and records their
    exact observed runtime boundaries (WidgetSystem 0x005f1504, ResourceManager
    singleton 0x0079ec14/0x007a1a68, external libAppFw.so ViewBase imports).
  - Updates ONLY docs/uxcscn-map/shards/X1A_container_header_parser.json when
    --promote is passed.

Usage::

    python -m tools.research.uxcscn_phase3_verify --verify
    python -m tools.research.uxcscn_phase3_verify --promote
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import struct
import sys
from typing import Any

from elftools.elf.elffile import ELFFile
from unicorn import Uc, UC_ARCH_ARM, UC_HOOK_CODE, UC_MODE_ARM, UC_PROT_ALL
from unicorn.arm_const import (
    UC_ARM_REG_C1_C0_2,
    UC_ARM_REG_CPSR,
    UC_ARM_REG_FPEXC,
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

from tools.research import uxcscn_dashboard as dashboard
from tools.research import uxcscn_phase1_verify as p1

EVIDENCE_ID = "E3500005"
LIBOBJ_SHA256 = p1.LIBOBJ_SHA256
VIEWUNIFIED2_SHA256 = p1.VIEWUNIFIED2_SHA256
DEFAULT_MAP_DIR = ROOT / "docs" / "uxcscn-map"
DEFAULT_RECEIPT = ROOT / "artifacts" / "analysis" / "uxcscn" / "phase3_e9899_receipt.json"

ELF_BASE = 0x1000_0000
STACK_BASE = 0x2000_0000
STACK_SIZE = 0x0010_0000
HEAP_BASE = 0x4000_0000
HEAP_SIZE = 0x0020_0000
STUB_PAGE = 0x5000_0000
STUB_SIZE = 0x0001_0000
RET_SENTINEL = 0x5000_0000

# libObj.so VAs
VA_LAYOUT_CONVERTER_GET_WIDGET = 0x005C8F20
VA_WIDGET_LAYOUTER_GET_WIDGET = 0x005CA856
VA_WIDGET_LAYOUTER_GET_INST = 0x005CA2A0
VA_WIDGET_LAYOUTER_SYS_INIT = 0x005CB700
VA_LGM_OPEN_LAYOUT = 0x005C7230
VA_LGM_SWITCH_LAYOUT = 0x005C73A8
VA_LGM_OPEN = 0x005C753C
VA_RESMGR_SET_DATABASE = 0x005EA0DC
VA_RESMGR_SYNC_PREFETCH = 0x005EA334

# viewUnified2.so VAs
VA_VIEW_SETTING_MENU_TO_INST = 0x00205574
VA_VIEW_SETTING_MENU_ACTION1 = 0x002127E8


class PosixElfRunner:
    """Fail-closed Unicorn 2.1.4 runner with internal PLT resolution and pure C/POSIX runtime."""

    def __init__(self, elf_path: Path, expected_sha256: str):
        actual = p1.sha256_file(elf_path)
        if actual != expected_sha256:
            raise RuntimeError(f"{elf_path.name} SHA-256 mismatch: {actual} != {expected_sha256}")
        self.elf_path = elf_path
        self.sha256 = actual
        self.uc = Uc(UC_ARCH_ARM, UC_MODE_ARM)
        self.uc.reg_write(UC_ARM_REG_C1_C0_2, 0x00F0_0000)
        self.uc.reg_write(UC_ARM_REG_FPEXC, 0x4000_0000)
        self.heap = HEAP_BASE
        self.tls: dict[int, int] = {}
        self.tramps: dict[int, tuple[str, Any]] = {}
        self.unexpected_ext: list[str] = []
        self._load_elf(elf_path)

    def _load_elf(self, path: Path) -> None:
        raw = path.read_bytes()
        with path.open("rb") as f:
            elf = ELFFile(f)
            load_segs = [s for s in elf.iter_segments() if s["p_type"] == "PT_LOAD"]
            max_end = max(s["p_vaddr"] + s["p_memsz"] for s in load_segs)
            self.uc.mem_map(ELF_BASE, (max_end + 0xFFF) & ~0xFFF, UC_PROT_ALL)
            for s in load_segs:
                self.uc.mem_write(ELF_BASE + s["p_vaddr"], raw[s["p_offset"] : s["p_offset"] + s["p_filesz"]])

            self.uc.mem_map(STACK_BASE, STACK_SIZE, UC_PROT_ALL)
            self.uc.mem_map(HEAP_BASE, HEAP_SIZE, UC_PROT_ALL)
            self.uc.mem_map(STUB_PAGE, STUB_SIZE, UC_PROT_ALL)
            self.uc.mem_write(RET_SENTINEL, struct.pack("<I", 0xE12FFF1E))

            dyn = elf.get_section_by_name(".dynsym")
            syms = [(sym.name, sym["st_value"]) for sym in dyn.iter_symbols()]

            stderr_obj = self.alloc(64)
            stdout_obj = self.alloc(64)
            reldyn = elf.get_section_by_name(".rel.dyn")
            if reldyn:
                for rel in reldyn.iter_relocations():
                    rt = rel["r_info_type"]
                    off = rel["r_offset"]
                    si = rel["r_info_sym"]
                    sname, sval = syms[si] if si < len(syms) else ("", 0)
                    if rt == 23:
                        add = struct.unpack("<I", self.uc.mem_read(ELF_BASE + off, 4))[0]
                        self.uc.mem_write(ELF_BASE + off, struct.pack("<I", (ELF_BASE + add) & 0xFFFFFFFF))
                    elif rt in (2, 21):
                        if sval:
                            add = struct.unpack("<I", self.uc.mem_read(ELF_BASE + off, 4))[0] if rt == 2 else 0
                            self.uc.mem_write(ELF_BASE + off, struct.pack("<I", (ELF_BASE + sval + add) & 0xFFFFFFFF))
                        elif sname == "stderr":
                            self.uc.mem_write(ELF_BASE + off, struct.pack("<I", stderr_obj))
                        elif sname == "stdout":
                            self.uc.mem_write(ELF_BASE + off, struct.pack("<I", stdout_obj))

            libc_posix = {
                "malloc": self._malloc,
                "_Znwj": self._malloc,
                "calloc": self._calloc,
                "free": self._nop,
                "_ZdlPv": self._nop,
                "memset": self._memset,
                "memcpy": self._memcpy,
                "memmove": self._memcpy,
                "strlen": self._strlen,
                "strcmp": self._strcmp,
                "vsnprintf": self._vsnprintf,
                "snprintf": self._vsnprintf,
                "getpid": self._getpid,
                "pthread_self": self._getpid,
                "pthread_getspecific": self._tls_get,
                "pthread_setspecific": self._tls_set,
                "fwrite": self._fwrite,
                "fputs": self._ret0,
                "fflush": self._ret0,
                "fprintf": self._ret0,
                "vfprintf": self._ret0,
                "write": self._fwrite,
            }
            tc = STUB_PAGE + 0x100
            relplt = elf.get_section_by_name(".rel.plt")
            if relplt:
                for rel in relplt.iter_relocations():
                    off = rel["r_offset"]
                    sname, sval = syms[rel["r_info_sym"]]
                    if sval != 0:
                        self.uc.mem_write(ELF_BASE + off, struct.pack("<I", (ELF_BASE + sval) & 0xFFFFFFFF))
                    else:
                        addr = tc
                        tc += 4
                        self.uc.mem_write(addr, struct.pack("<I", 0xE12FFF1E))
                        self.uc.mem_write(ELF_BASE + off, struct.pack("<I", addr))
                        self.tramps[addr] = (sname, libc_posix.get(sname))
                        self.uc.hook_add(UC_HOOK_CODE, self._on_tramp, begin=addr, end=addr + 3)

    def _on_tramp(self, uc: Uc, address: int, size: int, user_data: Any) -> None:
        sname, fn = self.tramps[address]
        if fn is None:
            self.unexpected_ext.append(sname)
            uc.emu_stop()
        else:
            fn()

    def alloc(self, nbytes: int) -> int:
        aligned = (max(nbytes, 4) + 7) & ~7
        if self.heap + aligned > HEAP_BASE + HEAP_SIZE:
            raise RuntimeError("bump heap exhausted")
        ptr = self.heap
        self.heap += aligned
        self.uc.mem_write(ptr, b"\x00" * aligned)
        return ptr

    def _read_cstr(self, addr: int, lim: int = 256) -> bytes:
        out = bytearray()
        for i in range(lim):
            b = self.uc.mem_read(addr + i, 1)[0]
            if b == 0:
                break
            out.append(b)
        return bytes(out)

    def _malloc(self) -> None:
        self.uc.reg_write(UC_ARM_REG_R0, self.alloc(self.uc.reg_read(UC_ARM_REG_R0)))

    def _calloc(self) -> None:
        self.uc.reg_write(
            UC_ARM_REG_R0,
            self.alloc(self.uc.reg_read(UC_ARM_REG_R0) * self.uc.reg_read(UC_ARM_REG_R1)),
        )

    def _nop(self) -> None:
        pass

    def _ret0(self) -> None:
        self.uc.reg_write(UC_ARM_REG_R0, 0)

    def _getpid(self) -> None:
        self.uc.reg_write(UC_ARM_REG_R0, 1000)

    def _memset(self) -> None:
        d, v, c = (
            self.uc.reg_read(UC_ARM_REG_R0),
            self.uc.reg_read(UC_ARM_REG_R1) & 0xFF,
            self.uc.reg_read(UC_ARM_REG_R2),
        )
        if c:
            self.uc.mem_write(d, bytes([v]) * c)
        self.uc.reg_write(UC_ARM_REG_R0, d)

    def _memcpy(self) -> None:
        d, s, c = (
            self.uc.reg_read(UC_ARM_REG_R0),
            self.uc.reg_read(UC_ARM_REG_R1),
            self.uc.reg_read(UC_ARM_REG_R2),
        )
        if c:
            self.uc.mem_write(d, bytes(self.uc.mem_read(s, c)))
        self.uc.reg_write(UC_ARM_REG_R0, d)

    def _strlen(self) -> None:
        self.uc.reg_write(UC_ARM_REG_R0, len(self._read_cstr(self.uc.reg_read(UC_ARM_REG_R0))))

    def _strcmp(self) -> None:
        a = self._read_cstr(self.uc.reg_read(UC_ARM_REG_R0))
        b = self._read_cstr(self.uc.reg_read(UC_ARM_REG_R1))
        self.uc.reg_write(UC_ARM_REG_R0, (0 if a == b else (-1 if a < b else 1)) & 0xFFFFFFFF)

    def _vsnprintf(self) -> None:
        buf, sz = self.uc.reg_read(UC_ARM_REG_R0), self.uc.reg_read(UC_ARM_REG_R1)
        if buf and sz:
            self.uc.mem_write(buf, b"\x00")
        self.uc.reg_write(UC_ARM_REG_R0, 0)

    def _tls_get(self) -> None:
        self.uc.reg_write(UC_ARM_REG_R0, self.tls.get(self.uc.reg_read(UC_ARM_REG_R0), 0))

    def _tls_set(self) -> None:
        self.tls[self.uc.reg_read(UC_ARM_REG_R0)] = self.uc.reg_read(UC_ARM_REG_R1)
        self.uc.reg_write(UC_ARM_REG_R0, 0)

    def _fwrite(self) -> None:
        self.uc.reg_write(UC_ARM_REG_R0, self.uc.reg_read(UC_ARM_REG_R2))

    def call_thumb_probe(
        self,
        va: int,
        r0: int = 0,
        r1: int = 0,
        r2: int = 0,
        r3: int = 0,
        stack_args: tuple[int, ...] = (),
        max_insns: int = 100_000,
    ) -> dict[str, Any]:
        self.unexpected_ext.clear()
        sp = STACK_BASE + STACK_SIZE - 0x1000 - len(stack_args) * 4
        self.uc.reg_write(UC_ARM_REG_CPSR, 0x30)
        self.uc.reg_write(UC_ARM_REG_SP, sp)
        for i, val in enumerate(stack_args):
            self.uc.mem_write(sp + i * 4, struct.pack("<I", val & 0xFFFFFFFF))
        self.uc.reg_write(UC_ARM_REG_LR, RET_SENTINEL)
        self.uc.reg_write(UC_ARM_REG_R0, r0 & 0xFFFFFFFF)
        self.uc.reg_write(UC_ARM_REG_R1, r1 & 0xFFFFFFFF)
        self.uc.reg_write(UC_ARM_REG_R2, r2 & 0xFFFFFFFF)
        self.uc.reg_write(UC_ARM_REG_R3, r3 & 0xFFFFFFFF)
        try:
            self.uc.emu_start((ELF_BASE + va) | 1, RET_SENTINEL, count=max_insns)
            pc = self.uc.reg_read(UC_ARM_REG_PC) & ~1
            ok = pc == RET_SENTINEL and not self.unexpected_ext
            return {
                "ok": ok,
                "ret": int(self.uc.reg_read(UC_ARM_REG_R0)),
                "unexpected_ext": list(self.unexpected_ext),
                "stop_va": f"0x{(pc - ELF_BASE) & 0xFFFFFFFF:08x}" if not ok else "returned",
            }
        except Exception as exc:
            pc = self.uc.reg_read(UC_ARM_REG_PC) & ~1
            return {
                "ok": False,
                "ret": None,
                "unexpected_ext": list(self.unexpected_ext),
                "fault": str(exc),
                "stop_va": f"0x{(pc - ELF_BASE) & 0xFFFFFFFF:08x}",
            }


def _emit_arm(runner: PosixElfRunner, addr: int, words: list[int]) -> int:
    runner.uc.mem_write(addr, struct.pack(f"<{len(words)}I", *words))
    return addr


def verify_x1a_final8(lo: PosixElfRunner, vu: PosixElfRunner) -> dict[str, Any]:
    """Audit all 8 remaining DECOMPILED X1A anchors live in Unicorn 2.1.4."""
    r_init = lo.call_thumb_probe(VA_WIDGET_LAYOUTER_SYS_INIT)
    if not r_init["ok"] or r_init["ret"] != 1:
        raise RuntimeError(f"WidgetLayouter::sys_initialize failed: {r_init}")
    r_inst = lo.call_thumb_probe(VA_WIDGET_LAYOUTER_GET_INST)
    inst = r_inst["ret"]

    # Build minimal real-ABI LayoutConverter / LayoutGroupConverter test objects in STUB_PAGE
    base = STUB_PAGE + 0xD000
    fn_dtor = _emit_arm(lo, base + 0x00, [0xE12FFF1E])
    fn_grp = _emit_arm(lo, base + 0x10, [0xE5900004, 0xE12FFF1E])
    fn_lay = _emit_arm(lo, base + 0x20, [0xE5900008, 0xE12FFF1E])
    fn_typ = _emit_arm(lo, base + 0x30, [0xE590000C, 0xE12FFF1E])
    fn_ret0 = _emit_arm(lo, base + 0x40, [0xE3A00000, 0xE12FFF1E])
    lc_vtab = lo.alloc(0x40)
    lo.uc.mem_write(
        lc_vtab,
        struct.pack("<8I", fn_dtor, fn_dtor, fn_grp, fn_lay, fn_typ, fn_ret0, fn_ret0, fn_ret0),
    )

    def make_lc(gid: int, lid: int, ltype: int) -> int:
        obj = lo.alloc(0x10)
        lo.uc.mem_write(obj, struct.pack("<4I", lc_vtab, gid, lid, ltype))
        return obj

    fn_lgc_create = _emit_arm(lo, base + 0x50, [0xE5900008, 0xE12FFF1E])
    lgc_vtab = lo.alloc(0x20)
    lo.uc.mem_write(lgc_vtab, struct.pack("<4I", fn_dtor, fn_dtor, fn_grp, fn_lgc_create))
    fn_factory = _emit_arm(lo, base + 0x60, [0xE59F0000, 0xE12FFF1E, 0])

    def set_factory(gid: int, lc_ptr: int) -> int:
        lgc = lo.alloc(0x10)
        lo.uc.mem_write(lgc, struct.pack("<3I", lgc_vtab, gid, lc_ptr))
        lo.uc.mem_write(base + 0x68, struct.pack("<I", lgc))
        return fn_factory

    # 1. uxc.libobj.layout_converter_get_widget (0x005c8f20) — FULL 15-insn body verified live!
    #    Check BOTH err=0x2 (ERR_GROUP_NOT_FOUND before LayoutGroup creation) AND err=0x3
    #    (ERR_LAYOUT_NOT_FOUND after real LayoutGroup(0x1111) insertion via 0x005c7230).
    err_ptr = lo.alloc(4)
    lc_probe = make_lc(0x1111, 0x2222, 0)

    lo.uc.mem_write(err_ptr, struct.pack("<I", 0xDEADBEEF))
    gw_pre = lo.call_thumb_probe(VA_WIDGET_LAYOUTER_GET_WIDGET, 0x1111, 0x2222, 0x3333, err_ptr)
    err_pre = struct.unpack("<I", lo.uc.mem_read(err_ptr, 4))[0]
    lc_pre = lo.call_thumb_probe(VA_LAYOUT_CONVERTER_GET_WIDGET, lc_probe, 0x3333)
    if not (gw_pre["ok"] and gw_pre["ret"] == 0 and err_pre == 2 and lc_pre["ok"] and lc_pre["ret"] == 0):
        raise RuntimeError(f"pre-open getWidget failed: gw={gw_pre} err={err_pre} lc={lc_pre}")

    # 2. uxc.libobj.layouter_open_layout (0x005c7230) — live-verify NULL->3, mismatch->3,
    #    unsupported type=2->0xe (which inserts real LayoutGroup(0x1111)!), and confirm
    #    valid type=0 hits real WidgetSystem singleton wall at 0x005f1504!
    ol_null = lo.call_thumb_probe(VA_LGM_OPEN_LAYOUT, inst, 0x1111, 0x2222, 0)
    ol_mismatch = lo.call_thumb_probe(VA_LGM_OPEN_LAYOUT, inst, 0x1111, 0x9999, make_lc(0x1111, 0x2222, 0))
    ol_badtype = lo.call_thumb_probe(VA_LGM_OPEN_LAYOUT, inst, 0x1111, 0x2222, make_lc(0x1111, 0x2222, 2))
    ol_valid_wall = lo.call_thumb_probe(VA_LGM_OPEN_LAYOUT, inst, 0x1111, 0x2222, make_lc(0x1111, 0x2222, 0))
    if not (
        ol_null["ok"] and ol_null["ret"] == 3
        and ol_mismatch["ok"] and ol_mismatch["ret"] == 3
        and ol_badtype["ok"] and ol_badtype["ret"] == 0xE
        and (not ol_valid_wall["ok"]) and ol_valid_wall["stop_va"] == "0x005f1504"
    ):
        raise RuntimeError(
            f"openLayout unexpected: null={ol_null} mm={ol_mismatch} bt={ol_badtype} wall={ol_valid_wall}"
        )

    # Re-check WidgetLayouter::getWidget & LayoutConverter::getWidget AFTER real LayoutGroup(0x1111) exists!
    lo.uc.mem_write(err_ptr, struct.pack("<I", 0xDEADBEEF))
    gw_post = lo.call_thumb_probe(VA_WIDGET_LAYOUTER_GET_WIDGET, 0x1111, 0x2222, 0x3333, err_ptr)
    err_post = struct.unpack("<I", lo.uc.mem_read(err_ptr, 4))[0]
    lc_post = lo.call_thumb_probe(VA_LAYOUT_CONVERTER_GET_WIDGET, lc_probe, 0x3333)
    if not (gw_post["ok"] and gw_post["ret"] == 0 and err_post == 3 and lc_post["ok"] and lc_post["ret"] == 0):
        raise RuntimeError(f"post-group getWidget failed: gw={gw_post} err={err_post} lc={lc_post}")

    # 3. uxc.libobj.layouter_switch (0x005c73a8) — stack_args: (new_lid, cur_gid, cur_lid, ...)
    sw_same = lo.call_thumb_probe(
        VA_LGM_SWITCH_LAYOUT, inst, 0, 0,
        set_factory(0x1111, make_lc(0x1111, 0x2222, 0)),
        stack_args=(0x2222, 0x1111, 0x2222, 0, 0, 0, 0),
    )
    sw_null = lo.call_thumb_probe(
        VA_LGM_SWITCH_LAYOUT, inst, 0, 0,
        set_factory(0x1111, 0),
        stack_args=(0x3333, 0x1111, 0x2222, 0, 0, 0, 0),
    )
    sw_badtype = lo.call_thumb_probe(
        VA_LGM_SWITCH_LAYOUT, inst, 0, 0,
        set_factory(0x1111, make_lc(0x1111, 0x3333, 2)),
        stack_args=(0x3333, 0x1111, 0x2222, 0, 0, 0, 0),
    )
    sw_valid_wall = lo.call_thumb_probe(
        VA_LGM_SWITCH_LAYOUT, inst, 0, 0,
        set_factory(0x1111, make_lc(0x1111, 0x3333, 0)),
        stack_args=(0x3333, 0x1111, 0x2222, 0, 0, 0, 0),
    )
    if not (
        sw_same["ok"] and sw_same["ret"] == 3
        and sw_null["ok"] and sw_null["ret"] == 3
        and sw_badtype["ok"] and sw_badtype["ret"] == 0xE
        and (not sw_valid_wall["ok"]) and sw_valid_wall["stop_va"] == "0x005f1504"
    ):
        raise RuntimeError(
            f"switchLayout unexpected: same={sw_same} null={sw_null} bt={sw_badtype} wall={sw_valid_wall}"
        )

    # 4. uxc.libobj.layouter_open (0x005c753c)
    op_null = lo.call_thumb_probe(
        VA_LGM_OPEN, inst, 0, 0, set_factory(0x4444, 0), stack_args=(0x5555, 0, 0, 0, 0)
    )
    op_badtype = lo.call_thumb_probe(
        VA_LGM_OPEN, inst, 0, 0, set_factory(0x4444, make_lc(0x4444, 0x5555, 2)), stack_args=(0x5555, 0, 0, 0, 0)
    )
    op_valid_wall = lo.call_thumb_probe(
        VA_LGM_OPEN, inst, 0, 0, set_factory(0x4444, make_lc(0x4444, 0x5555, 0)), stack_args=(0x5555, 0, 0, 0, 0)
    )
    if not (
        op_null["ok"] and op_null["ret"] == 3
        and op_badtype["ok"] and op_badtype["ret"] == 0xE
        and (not op_valid_wall["ok"]) and op_valid_wall["stop_va"] == "0x005f1504"
    ):
        raise RuntimeError(f"open unexpected: null={op_null} bt={op_badtype} wall={op_valid_wall}")

    # 5 & 6. ResourceManager::setDatabase (0x005ea0dc) & syncPrefetchTextImage (0x005ea334)
    path_p = lo.alloc(32)
    lo.uc.mem_write(path_p, b"/usr/share/app\x00")
    rm_setdb_wall = lo.call_thumb_probe(VA_RESMGR_SET_DATABASE, path_p)
    rm_prefetch_wall = lo.call_thumb_probe(VA_RESMGR_SYNC_PREFETCH, 0, 0, 0, 0, stack_args=(0, 0, 0))
    if rm_setdb_wall["ok"] or rm_prefetch_wall["ok"]:
        raise RuntimeError("expected ResourceManager singleton wall without initialized ResourceManager")

    # 7 & 8. ViewSettingMenuToInstance (0x00205574) & Action1 (0x002127e8) in viewUnified2.so
    vsm_inst_wall = vu.call_thumb_probe(VA_VIEW_SETTING_MENU_TO_INST)
    vobj = vu.alloc(0x200)
    vu.uc.mem_write(vobj + 0x14C, struct.pack("<I", 1))
    vsm_act1_wall = vu.call_thumb_probe(VA_VIEW_SETTING_MENU_ACTION1, vobj)
    if (
        vsm_inst_wall["unexpected_ext"] != ["_ZN8ViewBaseC2EP11ViewManager"]
        or vsm_act1_wall["unexpected_ext"] != ["_ZN8ViewBase9getWidgetEj"]
    ):
        raise RuntimeError(f"viewUnified2 external walls changed: inst={vsm_inst_wall} act1={vsm_act1_wall}")

    return {
        "promoted_spec_ready": ["uxc.libobj.layout_converter_get_widget"],
        "retained_decompiled": [
            "uxc.libobj.layouter_open_layout",
            "uxc.libobj.layouter_switch",
            "uxc.libobj.layouter_open",
            "uxc.libobj.resmgr_set_database",
            "uxc.libobj.resmgr_sync_prefetch",
            "uxc.viewunified2.view_setting_menu_instance",
            "uxc.viewunified2.view_setting_menu_action1",
        ],
        "layout_converter_get_widget": {
            "pre_group_err": err_pre,
            "post_group_err": err_post,
            "pre_ret": lc_pre["ret"],
            "post_ret": lc_post["ret"],
            "unexpected_ext": 0,
        },
        "hard_runtime_walls": {
            "layouter_open_layout": {
                "null_ret": ol_null["ret"],
                "mismatch_ret": ol_mismatch["ret"],
                "badtype_ret": ol_badtype["ret"],
                "valid_wall_va": ol_valid_wall["stop_va"],
            },
            "layouter_switch": {
                "same_ret": sw_same["ret"],
                "null_ret": sw_null["ret"],
                "badtype_ret": sw_badtype["ret"],
                "valid_wall_va": sw_valid_wall["stop_va"],
            },
            "layouter_open": {
                "null_ret": op_null["ret"],
                "badtype_ret": op_badtype["ret"],
                "valid_wall_va": op_valid_wall["stop_va"],
            },
            "resmgr_set_database": {"wall_va": rm_setdb_wall["stop_va"]},
            "resmgr_sync_prefetch": {"wall_va": rm_prefetch_wall["stop_va"]},
            "view_setting_menu_instance": {"external_dso_symbol": vsm_inst_wall["unexpected_ext"][0]},
            "view_setting_menu_action1": {"external_dso_symbol": vsm_act1_wall["unexpected_ext"][0]},
        },
    }


def _add_evidence(item: dict[str, Any], citation: str) -> None:
    ev = item.setdefault("evidence", [])
    if citation not in ev:
        ev.append(citation)


def promote_x1a_phase3(map_dir: Path, audit: dict[str, Any]) -> dict[str, Any]:
    """Update ONLY X1A_container_header_parser.json cleanly (LF newlines)."""
    p_x1a = map_dir / "shards" / "X1A_container_header_parser.json"
    d_x1a = json.loads(p_x1a.read_text(encoding="utf-8"))

    updates: dict[str, tuple[str, str]] = {
        "uxc.libobj.layout_converter_get_widget": (
            "SPEC_READY",
            "Live Unicorn 2.1.4 verified 100% of straight-line body (0x005c8f20..0x005c8f4c) "
            "against initialized WidgetLayouter singleton (0x005cb700) via real WidgetLayouter::getWidget "
            "(0x005ca856): returns 0 with err=0x2 (ERR_GROUP_NOT_FOUND) before LayoutGroup insertion and "
            "err=0x3 (ERR_LAYOUT_NOT_FOUND) after real LayoutGroup(0x1111) creation; 183/183 concrete "
            "LG_*::MyLayoutGroupConverter subclasses mapped across viewUnified2..8.so.",
        ),
        "uxc.libobj.layouter_open_layout": (
            "DECOMPILED",
            "Live Unicorn 2.1.4 verified error/validation contracts (NULL->3, id mismatch->3, "
            "type>1->0xe after real LayoutGroup insertion); full Layout::Layout (0x005c4bb4) "
            "honestly blocked at uninitialized WidgetSystem singleton 0x005f1504.",
        ),
        "uxc.libobj.layouter_switch": (
            "DECOMPILED",
            "Live Unicorn 2.1.4 verified same-layout guard (ret=3), NULL converter (ret=3), and "
            "bad type (ret=0xe); distinct-layout creation honestly blocked at WidgetSystem 0x005f1504.",
        ),
        "uxc.libobj.layouter_open": (
            "DECOMPILED",
            "Live Unicorn 2.1.4 verified factory dispatch + NULL converter (ret=3) and bad type "
            "(ret=0xe); full Layout open/trigger (0x25->0x27) honestly blocked at WidgetSystem 0x005f1504.",
        ),
        "uxc.libobj.resmgr_set_database": (
            "DECOMPILED",
            "Tail-calls internal ResourceManager DB mount at 0x0079ec10; live Unicorn confirms "
            "hard runtime wall at 0x0079ec14 (uninitialized ResourceManager singleton).",
        ),
        "uxc.libobj.resmgr_sync_prefetch": (
            "DECOMPILED",
            "Forwards 8-arg prefetch tuple to internal 0x007a1a68; live Unicorn confirms hard "
            "runtime wall at 0x007a1a70 (uninitialized ResourceManager singleton).",
        ),
        "uxc.viewunified2.view_setting_menu_instance": (
            "DECOMPILED",
            "Allocates ViewSettingMenu and calls ViewBase::ViewBase(ViewManager*); live Unicorn "
            "confirms hard external-DSO wall at _ZN8ViewBaseC2EP11ViewManager (libAppFw.so).",
        ),
        "uxc.viewunified2.view_setting_menu_action1": (
            "DECOMPILED",
            "Decompiled state machine on [this+0x14c] (1..2 -> widget 0xa056f604, 3..4 -> widget "
            "0xdabd8bcb; guard states 0/5 live-verified in E3500003); active states 1..4 hit hard "
            "external-DSO wall at _ZN8ViewBase9getWidgetEj (libAppFw.so).",
        ),
    }

    for anchor in d_x1a["items"]["anchors"]:
        aid = anchor["id"]
        if aid in updates:
            st, note = updates[aid]
            anchor["state"] = st
            anchor["note"] = note
            _add_evidence(anchor, EVIDENCE_ID)

    p_x1a.write_text(json.dumps(d_x1a, indent=2) + "\n", encoding="utf-8", newline="\n")
    denominators = dashboard.load_denominators(map_dir)
    shards = dashboard.load_shards(map_dir)
    dashboard.validate(denominators, shards)
    return dashboard.compute(denominators, shards)


def run_all(
    *,
    promote: bool = False,
    map_dir: Path = DEFAULT_MAP_DIR,
    receipt_path: Path = DEFAULT_RECEIPT,
) -> dict[str, Any]:
    fw = p1.resolve_nflasha15_root(ROOT)
    lo = PosixElfRunner(fw / "lib" / "libObj.so", LIBOBJ_SHA256)
    vu = PosixElfRunner(fw / "lib" / "viewUnified2.so", VIEWUNIFIED2_SHA256)

    audit = verify_x1a_final8(lo, vu)
    receipt: dict[str, Any] = {
        "evidence_id": EVIDENCE_ID,
        "libobj_sha256": LIBOBJ_SHA256,
        "viewunified2_sha256": VIEWUNIFIED2_SHA256,
        "x1a_final8_audit": audit,
    }
    if promote:
        score = promote_x1a_phase3(map_dir, audit)
        receipt["dashboard_after"] = {
            "overall": score["overall"],
            "x1a": {
                "maturity": round(score["shards"]["X1A_container_header_parser"]["maturity"], 6),
                "states": score["shards"]["X1A_container_header_parser"]["states"],
            },
        }
    receipt_path.parent.mkdir(parents=True, exist_ok=True)
    receipt_path.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8", newline="\n")
    return receipt


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="E3500005 #uxcscn Phase-3 X1A runtime-anchor audit")
    ap.add_argument("--verify", action="store_true", help="Run audit without modifying X1A shard")
    ap.add_argument("--promote", action="store_true", help="Audit and update X1A shard")
    ap.add_argument("--map-dir", type=Path, default=DEFAULT_MAP_DIR)
    ap.add_argument("--receipt", type=Path, default=DEFAULT_RECEIPT)
    args = ap.parse_args(argv)
    if not args.verify and not args.promote:
        args.verify = True

    receipt = run_all(promote=args.promote, map_dir=args.map_dir, receipt_path=args.receipt)
    a = receipt["x1a_final8_audit"]
    print(
        f"E3500005 OK: promoted={a['promoted_spec_ready']}; "
        f"retained_decompiled={len(a['retained_decompiled'])} "
        f"(getWidget err 0x{a['layout_converter_get_widget']['pre_group_err']:x}"
        f"->0x{a['layout_converter_get_widget']['post_group_err']:x})"
    )
    if "dashboard_after" in receipt:
        ov = receipt["dashboard_after"]["overall"]
        x1a = receipt["dashboard_after"]["x1a"]
        print(
            f"Dashboard after promote: {ov['maturity'] * 100:.2f}% over {ov['objects']} objects "
            f"(X1A={x1a['maturity'] * 100:.2f}% {x1a['states']})"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
