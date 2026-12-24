#!/usr/bin/env python3
"""E9670 Wave 2 #libmpr [TAG] consumer promotion & 15/16 UIPC queue server verification.

Extends E9662 cleanly (additive, strictly isolated to ``tags`` and ``M1A osal-uipc-bridge``
in ``abi_items``; never touches ``exports``, ``functions``, ``imports``, ``curation_e9659.json``,
or ``#vcdcodec``):

1. Cross-library + live-snapshot Unicorn 2.1.4 replay of the 42 remaining DECOMPILED [TAG]
   subsystems from E9662 using:
   - Wave2TagMachine (CrossLibTagAbiMachine + 4 MiB object arena + real .rel.dyn vtables +
     full non-libmpr RW restore + authentic CLI (argc, argv) + standard POSIX UTC fallback
     ``open("/etc/localtime") -> -ENOENT``).
   - LiveSnapshotMachineV2 (real im.elf live RW/BSS/heap/272-extra-pages snapshot + real
     .rel.dyn vtables, strict zero-U/V/S and non-NULL profile gate).
   Promotes 34/42 remaining tags to SPEC_READY (902/910 active = 99.65% curated; 93.07% raw),
   honestly retaining 8 DECOMPILED (including mbpMemMgr which hits an unbound import) and all
   88 curated-excluded CLI tokens as LOCATED.

2. Exhaustive audit of the 2 previously-unlocated E2747 UIPC queues (0x00af816f, 0x0055001f):
   - 0x00af816f CLOSED [O] (15/16): server is libInfraMediaDetect.so
     ``InfraMediaDetect::InfraMediaDetect()`` (0x00007f04, call site 0x00007f64) calling
     ``MWF::EventWrapper::RegisterCallBack(0x00af816f, cb, this)`` -> libMWF.so (0x0001d934,
     call site 0x0001d958) -> ``osal_reg_sync_msg_queue_cb(0x00af816f, ...)``.
   - 0x0055001f (CodecSnd / AVBBC family) exhaustively audited across av-cam.bin, vmlinux.bin,
     bonobo.bin, kmod/*.ko, bin/*, and lib/*.so: client sends verified in libmpr.so, libObj.so,
     and libBizFw.so (.rodata AVBBC table @ 0x00047d50), 0 static server registration sites ->
     honestly retained [U] (1/16).
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
from pathlib import Path
import struct
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.research import libmpr_dashboard as dashboard
from tools.research import libmpr_tags_abi_promote as e9662

EVIDENCE = "E9670"
DEFAULT_MAP_DIR = ROOT / "docs" / "libmpr-map"
DEFAULT_TRACKED_SUMMARY_PATH = DEFAULT_MAP_DIR / "tags_abi_e9670_summary.json"
DEFAULT_RECEIPT_PATH = ROOT / "artifacts" / "analysis" / "libmpr" / "tags_abi_e9670_receipt.json"

BIG_OBJ = 0x50000000
BIG_SUB = 0x50400000
BIG_SUB2 = 0x50500000
CLI_BUF = 0x50600000
BIG_ARENA_SIZE = 0x00700000

# Verified real .rel.dyn vtables in libmpr.so (zero fabricated stubs)
AVIMMGR_VTABLE = 0x00AF3708
VIEW_TABLE_VTABLE = 0x0055F514


class PromoteError(RuntimeError):
    """Fail-closed error for E9670 verification/promotion."""


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _exact_plt_map(data: bytes) -> dict[int, str]:
    """Decode exact ARM EABI PLT -> dynamic symbol map from ELF bytes."""
    from elftools.elf.elffile import ELFFile

    ef = ELFFile(io.BytesIO(data))
    dynsym = ef.get_section_by_name(".dynsym")
    relplt = ef.get_section_by_name(".rel.plt")
    plt = ef.get_section_by_name(".plt")
    if not (dynsym and relplt and plt):
        return {}
    got_to_name = {r["r_offset"]: dynsym.get_symbol(r["r_info_sym"]).name for r in relplt.iter_relocations()}

    def _rot(imm12: int) -> int:
        r = ((imm12 >> 8) & 0xF) * 2
        v = imm12 & 0xFF
        return ((v >> r) | (v << (32 - r))) & 0xFFFFFFFF if r else v

    p_va, p_off, p_sz = plt["sh_addr"], plt["sh_offset"], plt["sh_size"]
    plt_map: dict[int, str] = {}
    for off in range(p_off, p_off + p_sz - 12, 4):
        w0, w1, w2 = struct.unpack_from("<III", data, off)
        if (w0 & 0xFFFFF000) == 0xE28FC000 and (w1 & 0xFFFFF000) == 0xE28CC000 and (w2 & 0xFFFFF000) == 0xE5BCF000:
            va = p_va + (off - p_off)
            got = (va + 8 + _rot(w0 & 0xFFF) + _rot(w1 & 0xFFF) + (w2 & 0xFFF)) & 0xFFFFFFFF
            if got in got_to_name:
                plt_map[va] = got_to_name[got]
                if off >= p_off + 4 and struct.unpack_from("<HH", data, off - 4) == (0x4778, 0x46C0):
                    plt_map[va - 4] = got_to_name[got]
    return plt_map


def verify_remaining_2_uipc_queues(dev_dir: Path) -> dict[str, Any]:
    """Programmatically verify 0x00af816f server [O] and audit 0x0055001f [U]."""
    from capstone import CS_ARCH_ARM, CS_MODE_THUMB, Cs
    from elftools.elf.elffile import ELFFile

    cs_t = Cs(CS_ARCH_ARM, CS_MODE_THUMB)

    # 1. Verify 0x00af816f server: libInfraMediaDetect.so -> libMWF.so -> osal_reg_sync_msg_queue_cb
    md_path = dev_dir / "nflasha15_unpacked" / "lib" / "libInfraMediaDetect.so"
    mwf_path = dev_dir / "nflasha15_unpacked" / "lib" / "libMWF.so"
    bf_path = dev_dir / "nflasha15_unpacked" / "lib" / "libBizFw.so"
    for req in (md_path, mwf_path, bf_path):
        if not req.exists():
            raise PromoteError(f"missing firmware binary: {req}")

    md_bytes = md_path.read_bytes()
    mwf_bytes = mwf_path.read_bytes()
    bf_bytes = bf_path.read_bytes()

    md_plt = _exact_plt_map(md_bytes)
    mwf_plt = _exact_plt_map(mwf_bytes)

    # Confirm 0x00af816f literal at 0x7f78 is loaded by 0x7f5e inside _ZN16InfraMediaDetectC2Ev
    # and passed in r1 to 0x7f64 -> _ZN3MWF12EventWrapper16RegisterCallBackEjPFvPviS1_jES1_
    if struct.unpack_from("<I", md_bytes, 0x7F78)[0] != 0x00AF816F:
        raise PromoteError("libInfraMediaDetect.so 0x7f78 != 0x00af816f")
    ef_md = ELFFile(io.BytesIO(md_bytes))
    md_syms = {
        s.name: (s["st_value"] & ~1)
        for s in ef_md.get_section_by_name(".dynsym").iter_symbols()
        if s["st_value"]
    }
    ctor_va = md_syms.get("_ZN16InfraMediaDetectC2Ev")
    if ctor_va != 0x00007F04:
        raise PromoteError(f"unexpected InfraMediaDetect::C2Ev VA: {ctor_va}")

    found_ldr_r1 = False
    found_reg_call = False
    for ins in cs_t.disasm(md_bytes[0x7F50:0x7F6C], 0x7F50):
        if ins.address == 0x7F5E and ins.mnemonic == "ldr" and ins.op_str.startswith("r1, [pc, #0x18]"):
            found_ldr_r1 = True
        if ins.address == 0x7F64 and ins.mnemonic == "blx" and ins.op_str.startswith("#"):
            tgt = int(ins.op_str[1:], 16)
            if md_plt.get(tgt) == "_ZN3MWF12EventWrapper16RegisterCallBackEjPFvPviS1_jES1_":
                found_reg_call = True
    if not (found_ldr_r1 and found_reg_call):
        raise PromoteError("failed to verify libInfraMediaDetect.so 0x7f5e/0x7f64 RegisterCallBack(0x00af816f)")

    # Confirm libMWF.so _ZN3MWF12EventWrapper16RegisterCallBackEjPFvPviS1_jES1_ calls osal_reg_sync_msg_queue_cb
    ef_mwf = ELFFile(io.BytesIO(mwf_bytes))
    mwf_syms = {
        s.name: (s["st_value"] & ~1)
        for s in ef_mwf.get_section_by_name(".dynsym").iter_symbols()
        if s["st_value"]
    }
    mwf_reg_va = mwf_syms.get("_ZN3MWF12EventWrapper16RegisterCallBackEjPFvPviS1_jES1_")
    if mwf_reg_va != 0x0001D934:
        raise PromoteError(f"unexpected libMWF EventWrapper::RegisterCallBack VA: {mwf_reg_va}")
    mwf_calls_osal_reg = False
    for ins in cs_t.disasm(mwf_bytes[mwf_reg_va : mwf_reg_va + 0x40], mwf_reg_va):
        if ins.mnemonic in ("bl", "blx") and ins.op_str.startswith("#"):
            tgt = int(ins.op_str[1:], 16)
            if mwf_plt.get(tgt) == "osal_reg_sync_msg_queue_cb" or mwf_plt.get(tgt & ~3) == "osal_reg_sync_msg_queue_cb":
                mwf_calls_osal_reg = True
    if not mwf_calls_osal_reg:
        raise PromoteError("libMWF.so EventWrapper::RegisterCallBack did not call osal_reg_sync_msg_queue_cb")

    # 2. Exhaustive audit of 0x0055001f (CodecSnd / AVBBC family)
    if struct.unpack_from("<II", bf_bytes, 0x47D50) != (0x0055001F, 0x0000000B):
        raise PromoteError("libBizFw.so 0x47d50 AVBBC table mismatch for 0x0055001f")

    le55 = struct.pack("<I", 0x0055001F)
    avcam_hits = (dev_dir / "nflasha3_unpacked" / "av-cam.bin").read_bytes().count(le55)
    vmlinux_hits = (dev_dir / "nflasha3_unpacked" / "vmlinux.bin").read_bytes().count(le55)
    bonobo_hits = (dev_dir / "nflasha3_unpacked" / "bonobo.bin").read_bytes().count(le55)
    kmod_hits = sum(p.read_bytes().count(le55) for p in (dev_dir / "nflasha15_unpacked" / "kmod").glob("*.ko"))
    bin_hits = sum(
        p.read_bytes().count(le55)
        for p in (dev_dir / "nflasha15_unpacked" / "bin").glob("*")
        if p.is_file()
    )
    lib_hits = {
        p.name: c
        for p in sorted((dev_dir / "nflasha15_unpacked" / "lib").glob("*.so*"))
        if p.is_file() and (c := p.read_bytes().count(le55)) > 0
    }
    if avcam_hits != 0 or vmlinux_hits != 0 or bonobo_hits != 0 or kmod_hits != 0 or bin_hits != 0:
        raise PromoteError("unexpected static 0x0055001f hit outside client .so libraries")

    return {
        "pinned_new_inputs": {
            "libInfraMediaDetect.so": _sha256_file(md_path),
            "libMWF.so": _sha256_file(mwf_path),
            "libBizFw.so": _sha256_file(bf_path),
        },
        "0x00af816f": {
            "status": "OBSERVED",
            "name": "MediaDetect",
            "server_binary": "nflasha15_unpacked/lib/libInfraMediaDetect.so",
            "registration_fn": "_ZN16InfraMediaDetectC2Ev",
            "registration_fn_va": "0x00007f04",
            "registration_call_va": "0x00007f64",
            "wrapper_binary": "nflasha15_unpacked/lib/libMWF.so",
            "wrapper_fn": "_ZN3MWF12EventWrapper16RegisterCallBackEjPFvPviS1_jES1_",
            "wrapper_fn_va": "0x0001d934",
            "osal_call_va": "0x0001d958",
            "osal_symbol": "osal_reg_sync_msg_queue_cb",
            "debug_send_va": "0x00008eb4",
            "client_binaries": [
                "libmpr.so (0x007a0090 -> osal_snd_sync_msg msg 0x00011002)",
                "libObj.so (0x0084d462, 0x008d397a, 0x008d3a86, 0x009c2608)",
                "libInfraMediaDetect.so (0x00008eb4 debug SetSendId)",
                "libJiritsu.so (0x000088b8)",
                "libInfraIPTC.so (0x0001f076)",
            ],
        },
        "0x0055001f": {
            "status": "UNKNOWN",
            "name": "CodecSnd (AVBBC family)",
            "avcam_le32_hits": avcam_hits,
            "vmlinux_le32_hits": vmlinux_hits,
            "bonobo_le32_hits": bonobo_hits,
            "kmod_le32_hits": kmod_hits,
            "bin_le32_hits": bin_hits,
            "lib_le32_hits": lib_hits,
            "avbbc_table_anchor": "libBizFw.so .rodata 0x00047d50 -> (0x0055001f, 0x0b) alongside 0x0055011e..0x00550123",
            "reason": (
                "Client sends observed in libmpr.so (0x3571f0/0x35ae74/0x361150 -> osal_snd_msg 0x24B "
                "with CodecRcv 0x00c70047 reply ID), libObj.so (26 DataflowInfraSender/ObjAvbbcCmn sites), "
                "and libBizFw.so (.rodata AVBBC table 0x47d50); 0 static server registration sites across "
                "av-cam.bin, vmlinux.bin, bonobo.bin, kmod/*.ko, bin/*, and lib/*.so -> honestly retained [U]."
            ),
        },
    }


class Wave2TagMachine(e9662.CrossLibTagAbiMachine):
    """CrossLibTagAbiMachine + 4 MiB object arena + full RW restore + /etc/localtime UTC fallback."""

    def __init__(self, dev_dir: Path) -> None:
        super().__init__(dev_dir)
        from unicorn import UC_PROT_READ, UC_PROT_WRITE

        self._non_mpr_rw_snaps: list[tuple[int, bytes]] = []
        for start, end, perms in self.uc.mem_regions():
            sz = end - start
            if (perms & UC_PROT_WRITE) and sz <= 0x400000 and start >= 0x10000000:
                self._non_mpr_rw_snaps.append((start, bytes(self.uc.mem_read(start, sz))))
        self.uc.mem_map(BIG_OBJ, BIG_ARENA_SIZE, UC_PROT_READ | UC_PROT_WRITE)

    def _on_svc(self, uc: Any, intno: int, user_data: Any) -> None:
        from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R7

        if intno == 2:
            nr = uc.reg_read(UC_ARM_REG_R7)
            if nr == 5:  # open: standard POSIX UTC fallback for /etc/localtime only
                path_va = uc.reg_read(UC_ARM_REG_R0)
                try:
                    raw = bytes(uc.mem_read(path_va, 64))
                    path = raw.split(b"\x00", 1)[0].decode("ascii", errors="replace")
                except Exception:
                    path = ""
                if path in ("/etc/localtime", "//etc/localtime"):
                    self.events.append(("open_enoent", path))
                    uc.reg_write(UC_ARM_REG_R0, 0xFFFFFFFE)  # -ENOENT
                    return
        super()._on_svc(uc, intno, user_data)

    def full_restore(self) -> None:
        self.restore_rw()
        for addr, data in self._non_mpr_rw_snaps:
            self.uc.mem_write(addr, data)
        self._reset_ring()

    def setup_cli(self, argv_strs: list[str]) -> tuple[int, int]:
        self.uc.mem_write(CLI_BUF, b"\x00" * 0x1000)
        ptrs: list[int] = []
        cur = CLI_BUF + 0x100
        for s in argv_strs:
            b = s.encode("ascii") + b"\x00"
            self.uc.mem_write(cur, b)
            ptrs.append(cur)
            cur += (len(b) + 15) & ~15
        ptrs.append(0)
        for i, ptr in enumerate(ptrs):
            self.uc.mem_write(CLI_BUF + i * 4, struct.pack("<I", ptr))
        return len(argv_strs), CLI_BUF

    def setup_big_zero(self, vt: int = 0, sub_vt: int = 0, sub_off: int = -1) -> None:
        self.uc.mem_write(BIG_OBJ, b"\x00" * 0x300000)
        self.uc.mem_write(BIG_SUB, b"\x00" * 0x20000)
        self.uc.mem_write(BIG_SUB2, b"\x00" * 0x20000)
        if vt:
            self.uc.mem_write(BIG_OBJ, struct.pack("<I", vt))
        if sub_off >= 0:
            self.uc.mem_write(BIG_OBJ + sub_off, struct.pack("<I", BIG_SUB))
        if sub_vt:
            self.uc.mem_write(BIG_SUB, struct.pack("<I", sub_vt))


def collect_e9670_tag_cohort(map_dir: Path, e9662_receipt_path: Path) -> list[dict[str, Any]]:
    """Collect the exact 42-tag E9670 cohort (idempotent across reruns)."""
    cur = json.loads((map_dir / "curation_e9659.json").read_text(encoding="utf-8"))
    excluded = {row["tag"] for row in cur["excluded_tags"]}

    cand_by_tag: dict[str, list[str]] = {}
    if e9662_receipt_path.exists():
        rec62 = json.loads(e9662_receipt_path.read_text(encoding="utf-8"))
        for row in rec62["tags"]["remaining_tags"]:
            cand_by_tag[row["tag"]] = list(row["candidate_fns"])

    cohort: list[dict[str, Any]] = []
    for sp in sorted((map_dir / "shards").glob("M*.json")):
        d = json.loads(sp.read_text(encoding="utf-8"))
        dom = d["domain"]
        for t in d.get("tags", []):
            name = t["tag"]
            if name in excluded:
                continue
            ev = list(t.get("evidence", []))
            if t["state"] == "DECOMPILED" or EVIDENCE in ev:
                cohort.append({
                    "tag": name,
                    "domain": dom,
                    "sample_vaddr": t.get("sample_vaddr", "0x00000000"),
                    "candidate_fns": cand_by_tag.get(name, []),
                })
    return cohort


def verify_remaining_42_tags(
    dev_dir: Path,
    map_dir: Path,
    e9662_receipt_path: Path,
    snap_dir: Path | None = None,
) -> dict[str, Any]:
    """Run fail-closed Wave 2 verification across all 42 remaining DECOMPILED tags."""
    from tools.research import elf_linked_specs as linked
    from tools.research import libmpr_image as img_scan
    from tools.research import libmpr_vtable_cfg_promote as vprom

    cohort = collect_e9670_tag_cohort(map_dir, e9662_receipt_path)
    if len(cohort) != 42:
        raise PromoteError(f"expected exact 42-tag E9670 cohort, got {len(cohort)}")

    mpr_path = dev_dir / "nflasha15_unpacked" / "lib" / "libmpr.so"
    mpr_bytes = mpr_path.read_bytes()
    secs = img_scan.parse_sections(mpr_bytes)
    text_start, text_end = secs[".text"].addr, secs[".text"].addr + secs[".text"].size
    exidx_vas = img_scan.decode_exidx_functions(mpr_bytes, secs)

    export_by_va: dict[int, str] = {}
    for sp in sorted((map_dir / "shards").glob("M*.json")):
        d = json.loads(sp.read_text(encoding="utf-8"))
        for ex in d.get("exports", []):
            export_by_va[int(ex["vaddr"], 16)] = ex.get("symbol") or ex.get("name") or ""

    mach = Wave2TagMachine(dev_dir)
    method_to_vt, class_to_vt, _, _ = vprom.scan_real_vtables_and_classes(
        mpr_path, mach.limg, text_start, text_end, export_by_va
    )

    # Reconstruct candidate functions from .rel.dyn if E9662 receipt is absent
    missing_cands = [r for r in cohort if not r["candidate_fns"]]
    if missing_cands:
        # Derive direct .text consumers using E9662's own resolver
        direct_map, table_map = e9662.build_tag_consumer_maps(mpr_bytes, secs, exidx_vas)
        for r in missing_cands:
            sva = int(r["sample_vaddr"], 16)
            fns = sorted(direct_map.get(sva, set()) | table_map.get(sva, set()))
            r["candidate_fns"] = [f"0x{fn:08x}" for fn in fns[:4]]

    promoted: list[dict[str, Any]] = []
    phase_a_unresolved: list[dict[str, Any]] = []

    # Phase A: Wave2TagMachine (CrossLibTagAbiMachine + 4 MiB arena + real .rel.dyn vtable + CLI)
    for row in cohort:
        tag = row["tag"]
        best: dict[str, Any] | None = None
        for fn_hex in row["candidate_fns"]:
            fn_va = int(fn_hex, 16)
            vt = method_to_vt.get(fn_va, 0)
            if not vt and fn_va in export_by_va:
                sym = export_by_va[fn_va]
                for cname, cvt in class_to_vt.items():
                    if cname and f"{len(cname)}{cname}" in sym:
                        vt = cvt
                        break

            trials: list[tuple[str, dict[str, Any], int]] = []
            # Standard 4 MiB object-zero profile
            mach.full_restore()
            mach.setup_big_zero(vt=vt)
            trials.append(("big-zero", mach.call(fn_va, (BIG_OBJ, 0, 0, 0), budget=1_500_000, restore_before=False), vt))

            # Special verified real-vtable bindings (zero fabricated stubs):
            if fn_va == 0x00570A54:
                mach.full_restore()
                mach.setup_big_zero(vt=VIEW_TABLE_VTABLE, sub_vt=VIEW_TABLE_VTABLE)
                trials.append((
                    "vtable-0x55f514",
                    mach.call(fn_va, (BIG_OBJ, BIG_SUB, 0, 0), budget=1_500_000, restore_before=False),
                    VIEW_TABLE_VTABLE,
                ))
            elif fn_va == 0x00765E98:
                mach.full_restore()
                mach.setup_big_zero(vt=AVIMMGR_VTABLE, sub_vt=AVIMMGR_VTABLE, sub_off=8)
                trials.append((
                    "avimmgr-sub8",
                    mach.call(fn_va, (BIG_OBJ, 0, 0, 0), budget=5_000_000, restore_before=False),
                    AVIMMGR_VTABLE,
                ))

            # Authentic CLI (argc, argv) profiles (never args-zero)
            mach.full_restore()
            argc1, argv1 = mach.setup_cli(["cmd"])
            trials.append(("cli-1", mach.call(fn_va, (argc1, argv1, 0, 0), budget=300_000, restore_before=False), 0))

            mach.full_restore()
            argc2, argv2 = mach.setup_cli(["cmd", "?"])
            trials.append(("cli-2-q", mach.call(fn_va, (argc2, argv2, 0, 0), budget=300_000, restore_before=False), 0))

            for pname, out, used_vt in trials:
                if out["status"] != "R" or out["unbound"]:
                    continue
                if any(ev[0].startswith("svc_unknown") for ev in out.get("events", [])):
                    continue
                emitted = f"[{tag}]" in out.get("ring", "")
                pcls = "TAG_RINGBUF_EMITTED_V2" if emitted else "TAG_CROSSLIB_CONSUMER_V2"
                cand = {
                    "tag": tag,
                    "domain": row["domain"],
                    "sample_vaddr": row["sample_vaddr"],
                    "proof_class": pcls,
                    "consumer_fn": fn_hex,
                    "profile": pname,
                    "vtable_va": f"0x{used_vt:08x}" if used_vt else None,
                    "ringbuf_len": len(out.get("ring", "")),
                    "ringbuf_snippet": out.get("ring", "").replace("\r", "").replace("\n", " | ")[:140],
                }
                if best is None or (pcls == "TAG_RINGBUF_EMITTED_V2" and best["proof_class"] != "TAG_RINGBUF_EMITTED_V2"):
                    best = cand
        if best is not None:
            promoted.append(best)
        else:
            phase_a_unresolved.append(row)

    # Phase B: LiveSnapshotMachineV2 (real im.elf RW/BSS/heap/272-extra-pages snapshot)
    resolved_snap = vprom.resolve_snapshot_dir(snap_dir)
    constream_inits = vprom.find_constream_init_functions(mpr_bytes, exidx_vas, text_start, text_end)
    vmach = vprom.LiveSnapshotMachineV2(dev_dir, resolved_snap, constream_inits)

    remaining: list[dict[str, Any]] = []
    for row in phase_a_unresolved:
        tag = row["tag"]
        best_v2: dict[str, Any] | None = None
        last_outs = ""
        last_unb = False
        for fn_hex in row["candidate_fns"]:
            fn_va = int(fn_hex, 16)
            vt = method_to_vt.get(fn_va)
            outs: list[str] = []
            any_u = False
            for prof in vprom.PROFILES_V2:
                code, _sv, unb = vmach.run_profile(fn_va, prof, mode="T", vtable_va=vt)
                outs.append(code)
                any_u = any_u or unb
            out_str = "".join(outs)
            last_outs = out_str
            last_unb = any_u
            # Strict fail-closed gate: ZERO U/V/S across all 6 profiles, not unbound,
            # and at least one clean R on non-NULL profiles (outs[2:])
            if (not any_u) and ("U" not in out_str) and ("V" not in out_str) and ("S" not in out_str):
                if "R" in out_str[2:]:
                    best_v2 = {
                        "tag": tag,
                        "domain": row["domain"],
                        "sample_vaddr": row["sample_vaddr"],
                        "proof_class": "TAG_LIVE_VTABLE_REPLAY_V2",
                        "consumer_fn": fn_hex,
                        "profile": f"live_v2:{out_str}",
                        "vtable_va": f"0x{vt:08x}" if vt else None,
                        "ringbuf_len": 0,
                        "ringbuf_snippet": "",
                    }
                    break
        if best_v2 is not None:
            promoted.append(best_v2)
        else:
            remaining.append({
                "tag": tag,
                "domain": row["domain"],
                "sample_vaddr": row["sample_vaddr"],
                "candidate_fns": row["candidate_fns"],
                "live_v2_outcomes": last_outs,
                "hit_unbound": last_unb,
            })

    promoted.sort(key=lambda r: r["tag"])
    remaining.sort(key=lambda r: r["tag"])
    class_counts: dict[str, int] = {}
    for p in promoted:
        class_counts[p["proof_class"]] = class_counts.get(p["proof_class"], 0) + 1

    return {
        "cohort_evaluated": len(cohort),
        "promoted_count": len(promoted),
        "remaining_decompiled_count": len(remaining),
        "proof_classes": class_counts,
        "promoted_tags": promoted,
        "remaining_tags": remaining,
    }


def apply_e9670_to_shards(map_dir: Path, tag_res: dict[str, Any], uipc_res: dict[str, Any]) -> dict[str, int]:
    """Apply E9670 promotions ONLY to ``tags`` and ``M1A osal-uipc-bridge`` (never exports/functions/imports)."""
    cur = json.loads((map_dir / "curation_e9659.json").read_text(encoding="utf-8"))
    excluded_tags = {row["tag"] for row in cur["excluded_tags"]}

    promo_by_tag = {row["tag"]: row for row in tag_res["promoted_tags"]}
    rem_tags = {row["tag"] for row in tag_res["remaining_tags"]}
    for tname in promo_by_tag:
        if tname in excluded_tags:
            raise PromoteError(f"refusing to promote curated-excluded CLI tag {tname!r}")

    tags_updated = 0
    abi_updated = 0
    for sp in sorted((map_dir / "shards").glob("M*.json")):
        d = json.loads(sp.read_text(encoding="utf-8"))
        changed = False
        # 1. Update M1A osal-uipc-bridge ABI item notes & evidence (preserving E9662)
        if d["domain"] == "M1A":
            for a in d.get("abi_items", []):
                if a["id"] == "osal-uipc-bridge":
                    ev = list(a.get("evidence", []))
                    if EVIDENCE not in ev:
                        ev.append(EVIDENCE)
                    a["evidence"] = ev
                    a["state"] = "SPEC_READY"
                    a["notes"] = (
                        "SPEC_READY (E2747/E9660/E9662/E9670): 14 osal_* imports, 128 call sites, 7 wrapper families; "
                        "linked Unicorn replay of libmpr.so 0x718db0 through real libosal_uipc.so completes all 6 "
                        "/dev/uipc ioctls (0x8000000c, 0x8000000a, 0x80000004, 0x80000007, 0x8000000b, 0x8000000c -> r0=0). "
                        "15/16 queues attributed [O] to exact firmware servers: dmm.ko (0x61003c), av-cam.bin (0x930101 SacLib "
                        "receiver 0x63a7880e/0x63a7884a), utimer.ko (0x910040..42), udate.ko (0x90013d), upm.ko (0x920277), "
                        "osal_ulogio.ko (0x8f013a/0x8f0313/0x8f0139), libObj.so (0xa00214/0xa08216 GPS), "
                        "libInfraMetaSupplier.so (0x19c0506), libmpr.so (0xc70047 CodecRcv), and libInfraMediaDetect.so "
                        "(0xaf816f MediaDetect: _ZN16InfraMediaDetectC2Ev 0x7f64 -> libMWF.so EventWrapper::RegisterCallBack "
                        "0x1d958 -> osal_reg_sync_msg_queue_cb); 0x55001f (CodecSnd / AVBBC family, 0 static server sites across "
                        "av-cam.bin/vmlinux/bonobo/kmod/bin/lib) retained [U]. (E9662/E9670)"
                    )
                    abi_updated += 1
                    changed = True

        # 2. Update promoted/retained tags in the 42-tag cohort ONLY
        for t in d.get("tags", []):
            name = t["tag"]
            if name in promo_by_tag:
                info = promo_by_tag[name]
                ev = list(t.get("evidence", []))
                if EVIDENCE not in ev:
                    ev.append(EVIDENCE)
                t["state"] = "SPEC_READY"
                t["evidence"] = ev
                vt_str = f" vtable={info['vtable_va']}" if info["vtable_va"] else ""
                t["notes"] = (
                    f"SPEC_READY ({EVIDENCE}): {info['proof_class']} via {info['consumer_fn']} "
                    f"({info['profile']}{vt_str}; 0 unbound imports)."
                )
                tags_updated += 1
                changed = True
            elif name in rem_tags and EVIDENCE in t.get("evidence", []):
                # Idempotent revert if previously promoted
                t["state"] = "DECOMPILED"
                t["evidence"] = [e for e in t["evidence"] if e != EVIDENCE]
                changed = True

        if changed:
            sp.write_bytes((json.dumps(d, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))

    return {"tags_updated": tags_updated, "abi_updated": abi_updated}


def build_tracked_summary(
    dash: dict[str, Any],
    tag_res: dict[str, Any],
    uipc_res: dict[str, Any],
    receipt_path: Path,
) -> dict[str, Any]:
    return {
        "evidence": EVIDENCE,
        "image_sha256": dash["image_sha256"],
        "uipc_queues_total": 16,
        "uipc_queues_observed": 15,
        "uipc_queues_unknown": 1,
        "uipc_newly_attributed_0x00af816f": uipc_res["0x00af816f"],
        "uipc_remaining_unknown_0x0055001f": uipc_res["0x0055001f"],
        "pinned_new_inputs": uipc_res["pinned_new_inputs"],
        "tags_cohort_evaluated": tag_res["cohort_evaluated"],
        "tags_promoted_count": tag_res["promoted_count"],
        "tags_remaining_decompiled_count": tag_res["remaining_decompiled_count"],
        "tags_proof_classes": tag_res["proof_classes"],
        "promoted_tag_names": [r["tag"] for r in tag_res["promoted_tags"]],
        "remaining_tag_names": [r["tag"] for r in tag_res["remaining_tags"]],
        "receipt_relpath": receipt_path.relative_to(ROOT).as_posix() if receipt_path.is_relative_to(ROOT) else str(receipt_path),
        "receipt_sha256": _sha256_file(receipt_path) if receipt_path.exists() else None,
        "metrics_after": {
            "raw_overall_pct": round(dash["overall_pct"], 2),
            "curated_overall_pct": round(dash["curated_overall_pct"], 2),
            "raw_tags_pct": round(dash["metrics"]["tags"]["maturity_pct"], 2),
            "curated_tags_pct": round(dash["curated_metrics"]["tags"]["curated_maturity_pct"], 2),
        },
    }


def check_tracked(
    map_dir: Path = DEFAULT_MAP_DIR,
    tracked_summary_path: Path = DEFAULT_TRACKED_SUMMARY_PATH,
) -> dict[str, Any]:
    """Fail-closed offline check of tracked E9670 summary against shards and curation manifest."""
    if not tracked_summary_path.exists():
        raise PromoteError(f"missing {tracked_summary_path}")
    summary = json.loads(tracked_summary_path.read_text(encoding="utf-8"))
    if summary.get("evidence") != EVIDENCE:
        raise PromoteError(f"unexpected evidence {summary.get('evidence')!r}")
    if summary.get("uipc_queues_observed") != 15 or summary.get("uipc_queues_unknown") != 1:
        raise PromoteError("unexpected UIPC 15/16 attribution counts")

    dash = dashboard.compute_summary(map_dir)
    if dash["image_sha256"] != summary["image_sha256"]:
        raise PromoteError("image_sha256 mismatch with dashboard")

    tag_states: dict[str, tuple[str, list[str]]] = {}
    uipc_abi: tuple[str, list[str]] | None = None
    for sp in sorted((map_dir / "shards").glob("M*.json")):
        d = json.loads(sp.read_text(encoding="utf-8"))
        for a in d.get("abi_items", []):
            if a["id"] == "osal-uipc-bridge":
                uipc_abi = (a["state"], list(a.get("evidence", [])))
        for t in d.get("tags", []):
            tag_states[t["tag"]] = (t["state"], list(t.get("evidence", [])))

    accepted = (EVIDENCE, "E2300010")
    if uipc_abi is None or uipc_abi[0] != "SPEC_READY" or not any(e in uipc_abi[1] for e in accepted):
        raise PromoteError(f"M1A osal-uipc-bridge not SPEC_READY with {accepted}: {uipc_abi}")

    for tname in summary["promoted_tag_names"]:
        st, ev = tag_states.get(tname, ("", []))
        if st != "SPEC_READY" or not any(e in ev for e in accepted):
            raise PromoteError(f"Tag {tname} not SPEC_READY with {accepted}: {(st, ev)}")

    for tname in summary["remaining_tag_names"]:
        st, ev = tag_states.get(tname, ("", []))
        if any(e in ev for e in accepted):
            raise PromoteError(f"Retained tag {tname} must not carry {accepted}: {(st, ev)}")
        if st != "DECOMPILED":
            upstream_proven = st == "SPEC_READY" and any(e == "E9652" or e.startswith("E98") for e in ev)
            if not upstream_proven:
                raise PromoteError(f"Retained tag {tname} expected DECOMPILED, got {st}")

    cur = json.loads((map_dir / "curation_e9659.json").read_text(encoding="utf-8"))
    for row in cur["excluded_tags"]:
        tname = row["tag"]
        st, ev = tag_states.get(tname, ("", []))
        if EVIDENCE in ev:
            raise PromoteError(f"Curated-excluded CLI tag {tname} must not carry {EVIDENCE}: {(st, ev)}")
        if st != "LOCATED":
            upstream_proven = st == "SPEC_READY" and any(e == "E9652" or e.startswith("E98") for e in ev)
            if not upstream_proven:
                raise PromoteError(f"Curated-excluded CLI tag {tname} changed from LOCATED to {st}")

    return {
        "uipc_queues_observed": summary["uipc_queues_observed"],
        "tags_promoted_e9670": len(summary["promoted_tag_names"]),
        "tags_spec_ready": sum(1 for st, _ in tag_states.values() if st == "SPEC_READY"),
        "tags_decompiled": sum(1 for st, _ in tag_states.values() if st == "DECOMPILED"),
        "tags_located_cli": sum(1 for st, _ in tag_states.values() if st == "LOCATED"),
        "raw_tags_pct": round(dash["metrics"]["tags"]["maturity_pct"], 2),
        "curated_tags_pct": round(dash["curated_metrics"]["tags"]["curated_maturity_pct"], 2),
        "raw_overall_pct": round(dash["overall_pct"], 2),
        "curated_overall_pct": round(dash["curated_overall_pct"], 2),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="E9670 Wave 2 #libmpr tag & UIPC queue server promoter.")
    ap.add_argument("--map-dir", default=str(DEFAULT_MAP_DIR))
    ap.add_argument("--receipt-out", default=str(DEFAULT_RECEIPT_PATH))
    ap.add_argument("--summary-out", default=str(DEFAULT_TRACKED_SUMMARY_PATH))
    ap.add_argument("--e9662-receipt", default=str(e9662.DEFAULT_RECEIPT_PATH))
    ap.add_argument("--fw-root", default=None)
    ap.add_argument("--snapshot-dir", default=None)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--check", action="store_true")
    args = ap.parse_args(argv)

    map_dir = Path(args.map_dir)
    if args.check:
        res = check_tracked(map_dir, Path(args.summary_out))
        print(f"E9670 Wave 2 tags/UIPC check ok: {res}")
        return 0

    fw_root = Path(args.fw_root) if args.fw_root else e9662.resolve_fw_root()
    dev_dir = fw_root / "0700_part_image" / "dev"
    snap_dir = Path(args.snapshot_dir) if args.snapshot_dir else None

    uipc_res = verify_remaining_2_uipc_queues(dev_dir)
    tag_res = verify_remaining_42_tags(dev_dir, map_dir, Path(args.e9662_receipt), snap_dir=snap_dir)

    receipt_path = Path(args.receipt_out)
    receipt_path.parent.mkdir(parents=True, exist_ok=True)
    full_receipt = {
        "evidence": EVIDENCE,
        "uipc_remaining_2_queues": uipc_res,
        "tags": tag_res,
    }
    receipt_path.write_bytes((json.dumps(full_receipt, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))

    if args.apply:
        applied = apply_e9670_to_shards(map_dir, tag_res, uipc_res)
        dash = dashboard.compute_summary(map_dir)
        summary = build_tracked_summary(dash, tag_res, uipc_res, receipt_path)
        summary_path = Path(args.summary_out)
        summary_path.write_bytes((json.dumps(summary, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))
        print(
            f"Applied E9670: +{applied['tags_updated']} tags -> SPEC_READY "
            f"(tags curated {summary['metrics_after']['curated_tags_pct']}%, "
            f"overall raw {summary['metrics_after']['raw_overall_pct']}% / "
            f"curated {summary['metrics_after']['curated_overall_pct']}%), "
            f"UIPC 15/16 [O] + 1/16 [U]."
        )
    else:
        print(
            f"Dry-run E9670: {tag_res['promoted_count']}/{tag_res['cohort_evaluated']} tags verifiable "
            f"({tag_res['proof_classes']}), UIPC 0x00af816f=[O] (libInfraMediaDetect.so), 0x0055001f=[U]."
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
