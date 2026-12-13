#!/usr/bin/env python3
"""E9658: Stateful C++ object-graph, fixed ARM NPTL TLS, bump heap, and bottom-up symbolic call-DAG verifier.

Verifies ``libmpr.so`` + ``DT_NEEDED`` closure (``LinkedImage``) across:
  - Fixed ARM NPTL TLS (``TPIDRURO = 0x08068800``, ``tid = 1`` at ``-0x4c0 + 0x68``)
  - Real bump-allocated heap (``brk`` at ``0x09000000``, anonymous ``mmap2`` at ``0x0A000000``)
  - Deterministic Linux ARM EABI SVCs (fail-closed on all I/O or unknown SVCs)
  - Clean ``.init_array`` baseline + real C++ vtable/constructor object-graph profiles
  - Bottom-up Tarjan SCC call-DAG closure (``DAG_PURE``, ``DAG_CLOSED``, ``STATEFUL_REPLAY``)

Zero fabricated returns for ``libmpr.so`` code. Writes an additive SHA-256-pinned
ledger (``docs/libmpr-map/linked-internal-dag-index.json`` + parts < 1.4 MiB) and
``artifacts/analysis/libmpr/symbolic_dag_receipt.json`` without modifying existing
ledgers or ``docs/libmpr-map/shards/*.json``.
"""
from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
import struct
import sys
from typing import Any

from capstone import CS_ARCH_ARM, CS_MODE_ARM, CS_MODE_THUMB, Cs
from capstone import arm as cs_arm
from elftools.elf.elffile import ELFFile
from unicorn import UC_PROT_READ, UC_PROT_WRITE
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

EVIDENCE = "E9658"
LIBRARY = "libmpr"
MAP_DIR = ROOT / "docs" / "libmpr-map"
SHARDS_DIR = MAP_DIR / "shards"
DAG_INDEX_NAME = "linked-internal-dag-index.json"
DAG_PART_PREFIX = "linked-internal-dag-"
MAX_PART_BYTES = 1_400_000
RECEIPT_PATH = ROOT / "artifacts" / "analysis" / "libmpr" / "symbolic_dag_receipt.json"

TLS_ADDR = 0x08068800
TLS_TID_ADDR = TLS_ADDR - 0x4C0 + 0x68
HEAP_BASE = 0x09000000
HEAP_SIZE = 0x01000000
MMAP_BASE = 0x0A000000
MMAP_SIZE = 0x01000000
RUN_BUDGET = 80_000

PROFILES = (
    "args-zero",
    "this-obj-zero",
    "obj-zero",
    "obj-ptr1",
    "obj-vtable",
    "stateful-cpp",
)

ALLOWLISTED_SVCS = {
    20: "getpid",
    45: "brk",
    78: "gettimeofday",
    91: "munmap",
    125: "mprotect",
    162: "nanosleep",
    192: "mmap2",
    199: "getuid32",
    200: "getgid32",
    201: "geteuid32",
    202: "getegid32",
    224: "gettid",
    240: "futex",
    263: "clock_gettime",
    0x0F0005: "ARM_set_tls",
}

_CTOR_RE = re.compile(r"^_ZN(\d+)([A-Za-z0-9_]+)C[12]")
_METHOD_RE = re.compile(r"^_ZN(?:K)?(\d+)([A-Za-z0-9_]+)")


def resolve_firmware_tree(tree: Path | None = None) -> Path:
    """Locate the unpacked ILCE-6400 2.00 ``0700_part_image/dev`` directory."""
    if tree is not None and tree.exists():
        return tree
    rel = Path("firmware") / "extracted_Update_ILCE6400V200" / "firmware.tar_unpacked" / "0700_part_image" / "dev"
    candidates = [
        ROOT / rel,
        Path(r"C:\Users\taylp\Documents\camera_modding\bionz-x-research") / rel,
    ]
    for cand in candidates:
        if cand.exists():
            return cand
    raise FileNotFoundError(f"Unpacked firmware tree not found in {candidates}")


def parse_cpp_class_name(symbol: str) -> str | None:
    """Extract outer C++ class name from Itanium mangled ``_ZN...`` symbol."""
    m = _METHOD_RE.match(symbol)
    if not m:
        return None
    length = int(m.group(1))
    rest = m.group(2)
    return rest[:length] if len(rest) >= length else None


@dataclass(frozen=True)
class StaticFuncInfo:
    va: int
    size: int
    insns: int
    mode: str
    body_sha256: str
    callees_internal: tuple[int, ...]
    callees_plt: tuple[str, ...]
    unbound_calls: tuple[str, ...]
    has_svc: bool
    has_indirect_call: bool
    has_indirect_branch: bool


def _collect_plt_map(image: linked.LinkedImage) -> dict[int, tuple[str, bool]]:
    """Map PLT entry VAs (and Thumb stubs) to ``(symbol_name, is_unbound)``."""
    plt_map: dict[int, tuple[str, bool]] = {}
    got_to_sym: dict[int, tuple[str, bool]] = {}
    for place, rec in image.places.items():
        if rec.get("module") == image.target.soname and rec.get("symbol"):
            sym = rec["symbol"]
            got_to_sym[place] = (sym, sym in image.unbound)
    for plt_va, got_va in image.plt_slots.items():
        if got_va in got_to_sym:
            plt_map[plt_va] = got_to_sym[got_va]
    for stub_va, plt_va in image.thumb_stubs.items():
        if plt_va in plt_map:
            plt_map[stub_va] = plt_map[plt_va]
    return plt_map


def _scan_vtables_and_ctors(mpr_path: Path) -> tuple[list[int], dict[str, int]]:
    """Discover real C++ vtable addresses and constructors in ``libmpr.so``."""
    vtables: list[int] = []
    ctors: dict[str, int] = {}
    with open(mpr_path, "rb") as f:
        elf = ELFFile(f)
        ds = elf.get_section_by_name(".dynsym")
        if ds:
            for sym in ds.iter_symbols():
                val = sym["st_value"]
                if val == 0 or sym["st_shndx"] == "SHN_UNDEF":
                    continue
                if sym.name.startswith("_ZTV"):
                    vtables.append(val + 8)
                else:
                    cm = _CTOR_RE.match(sym.name)
                    if cm:
                        n = int(cm.group(1))
                        cls = cm.group(2)[:n]
                        ctors.setdefault(cls, val & ~1)
    if not vtables:
        vtables.append(0)
    return vtables, ctors


def disassemble_all_functions(
    image: linked.LinkedImage,
    exidx_vas: list[int],
    text_end: int,
) -> dict[int, StaticFuncInfo]:
    """Disassemble every ``.ARM.exidx`` function and extract its static call-DAG edges."""
    thumb_md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
    thumb_md.detail = True
    arm_md = Cs(CS_ARCH_ARM, CS_MODE_ARM)
    arm_md.detail = True

    exidx_set = set(exidx_vas)
    plt_map = _collect_plt_map(image)
    out: dict[int, StaticFuncInfo] = {}

    for idx, va in enumerate(exidx_vas):
        next_va = exidx_vas[idx + 1] if idx + 1 < len(exidx_vas) else text_end
        size = max(2, min(next_va - va, 0x20000))
        try:
            raw = image.read(va, size)
        except Exception:
            raw = b""
        body_sha16 = hashlib.sha256(raw).hexdigest()[:16]

        insns = list(thumb_md.disasm(raw, va))
        mode = "T"
        covered = sum(i.size for i in insns)
        if not insns or (covered < size and len(insns) <= 1 and size >= 4):
            arm_insns = list(arm_md.disasm(raw, va))
            arm_covered = sum(i.size for i in arm_insns)
            if arm_covered > covered:
                insns, mode = arm_insns, "A"

        internal_callees: set[int] = set()
        plt_callees: set[str] = set()
        unbound_calls: set[str] = set()
        has_svc = False
        has_indirect_call = False
        has_indirect_branch = False

        for ins in insns:
            mnem = ins.mnemonic.lower()
            if mnem == "svc":
                has_svc = True
                continue
            if mnem in ("blx", "bx") and ins.operands and ins.operands[0].type == cs_arm.ARM_OP_REG:
                reg = ins.operands[0].reg
                if mnem == "blx":
                    has_indirect_call = True
                elif reg != cs_arm.ARM_REG_LR:
                    has_indirect_branch = True
                continue
            if mnem.startswith(("bl", "b")) and ins.operands and ins.operands[0].type == cs_arm.ARM_OP_IMM:
                target = ins.operands[0].imm & ~1
                if va <= target < next_va:
                    continue
                if target in plt_map:
                    sym, is_unb = plt_map[target]
                    if is_unb:
                        unbound_calls.add(sym)
                    else:
                        plt_callees.add(sym)
                elif target in exidx_set:
                    internal_callees.add(target)

        out[va] = StaticFuncInfo(
            va=va,
            size=size,
            insns=len(insns),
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


def compute_tarjan_sccs(funcs: dict[int, StaticFuncInfo]) -> list[list[int]]:
    """Return SCCs in bottom-up topological order (callees before callers)."""
    index_counter = 0
    indices: dict[int, int] = {}
    lowlink: dict[int, int] = {}
    stack: list[int] = []
    on_stack: set[int] = set()
    sccs: list[list[int]] = []

    def strongconnect(start: int) -> None:
        nonlocal index_counter
        call_stack: list[tuple[int, int]] = [(start, 0)]
        indices[start] = lowlink[start] = index_counter
        index_counter += 1
        stack.append(start)
        on_stack.add(start)

        while call_stack:
            node, ci = call_stack[-1]
            callees = funcs[node].callees_internal
            if ci < len(callees):
                call_stack[-1] = (node, ci + 1)
                w = callees[ci]
                if w not in funcs:
                    continue
                if w not in indices:
                    indices[w] = lowlink[w] = index_counter
                    index_counter += 1
                    stack.append(w)
                    on_stack.add(w)
                    call_stack.append((w, 0))
                elif w in on_stack and indices[w] < lowlink[node]:
                    lowlink[node] = indices[w]
            else:
                call_stack.pop()
                if call_stack:
                    parent = call_stack[-1][0]
                    if lowlink[node] < lowlink[parent]:
                        lowlink[parent] = lowlink[node]
                if lowlink[node] == indices[node]:
                    scc: list[int] = []
                    while True:
                        w = stack.pop()
                        on_stack.remove(w)
                        scc.append(w)
                        if w == node:
                            break
                    sccs.append(scc)

    for va in sorted(funcs):
        if va not in indices:
            strongconnect(va)
    return sccs


def compute_static_closure(
    funcs: dict[int, StaticFuncInfo],
    sccs: list[list[int]],
) -> tuple[set[int], set[int]]:
    """Bottom-up static closure returning ``(dag_pure_vas, dag_closed_vas)``."""
    dag_pure: set[int] = set()
    dag_closed: set[int] = set()

    for scc in sccs:
        scc_set = set(scc)
        pure_ok = True
        closed_ok = True
        for va in scc:
            info = funcs[va]
            if info.unbound_calls:
                pure_ok = False
                closed_ok = False
                break
            if info.has_svc or info.has_indirect_call or info.has_indirect_branch or info.callees_plt:
                pure_ok = False
            for callee in info.callees_internal:
                if callee in scc_set:
                    continue
                if callee not in dag_pure:
                    pure_ok = False
                if callee not in dag_closed:
                    closed_ok = False
        if pure_ok:
            dag_pure.update(scc_set)
        if closed_ok:
            dag_closed.update(scc_set)
    return dag_pure, dag_closed


class StatefulDagMachine(obj.ObjectMachine):
    """Unicorn ARM/Thumb engine with fixed ARM NPTL TLS, real bump heap, Linux SVCs, and C++ object-graph."""

    def __init__(self, image: linked.LinkedImage, vtables: list[int]) -> None:
        super().__init__(image)
        self.uc.mem_map(HEAP_BASE, HEAP_SIZE, UC_PROT_READ | UC_PROT_WRITE)
        self.uc.mem_map(MMAP_BASE, MMAP_SIZE, UC_PROT_READ | UC_PROT_WRITE)
        self.brk_ptr = HEAP_BASE
        self.mmap_ptr = MMAP_BASE
        self.svc_used: list[int] = []
        self.unbound_hit = False

        self._ptr1_blob = struct.pack("<I", obj.SCRATCH_LOW) * (obj.NUM_OBJS * obj.OBJ_SIZE // 4)
        vt_buf = bytearray(self._ptr1_blob)
        vt = vtables[0] if vtables else 0
        for i in range(obj.NUM_OBJS):
            struct.pack_into("<I", vt_buf, i * obj.OBJ_SIZE, vt)
        self._vtable_blob = bytes(vt_buf)

        self._init_baseline: dict[int, bytes] = {}
        self._init_brk = HEAP_BASE
        self._init_mmap = MMAP_BASE
        self._warmup_init_array()

    def _warmup_init_array(self) -> None:
        mpr_data = self.image.target.data
        secs = img_scan.parse_sections(mpr_data)
        entries = img_scan.scan_init_array(mpr_data, secs)
        uc, arm = self.uc, self.arm
        uc.mem_write(obj.TLS_LOW, self._zero_tls)
        uc.mem_write(TLS_TID_ADDR, struct.pack("<II", 1, 1))

        for va in entries:
            if va == 0 or va == 0xFFFFFFFF:
                continue
            prev_brk = self.brk_ptr
            prev_mmap = self.mmap_ptr
            self.dirty.clear()
            self.stop_reason = None
            uc.mem_write(obj.STACK_LOW, self._zero_stack)
            uc.reg_write(arm.UC_ARM_REG_R0, 0)
            uc.reg_write(arm.UC_ARM_REG_R1, 0)
            uc.reg_write(arm.UC_ARM_REG_R2, 0)
            uc.reg_write(arm.UC_ARM_REG_R3, 0)
            uc.reg_write(arm.UC_ARM_REG_SP, obj.STACK_INIT)
            uc.reg_write(arm.UC_ARM_REG_LR, obj.SENTINEL | 1)
            uc.reg_write(arm.UC_ARM_REG_CPSR, self.cpsr0 if (va & 1) else (self.cpsr0 & ~0x20))
            uc.reg_write(arm.UC_ARM_REG_C13_C0_3, TLS_ADDR)
            err = False
            try:
                uc.emu_start(va, obj.SENTINEL, count=50_000)
            except self.unicorn.UcError:
                err = True
            pc = uc.reg_read(arm.UC_ARM_REG_PC)
            if pc == obj.SENTINEL and self.stop_reason is None and not err:
                for page in self.dirty:
                    self._init_baseline[page] = bytes(uc.mem_read(page << 12, 4096))
            else:
                for page in self.dirty:
                    base_bytes = self._init_baseline.get(page) or bytes(self.image.mem.get(page, bytes(4096)))
                    uc.mem_write(page << 12, base_bytes)
                self.brk_ptr = prev_brk
                self.mmap_ptr = prev_mmap
        self.dirty.clear()
        self._init_brk = self.brk_ptr
        self._init_mmap = self.mmap_ptr

    def _on_invalid(self, uc, access, address, size, value, user) -> bool:
        if linked.UNBOUND_BASE <= address < linked.UNBOUND_BASE + 0x10000:
            self.unbound_hit = True
        return super()._on_invalid(uc, access, address, size, value, user)

    def _on_intr(self, uc, intno, user) -> None:
        if intno == 2:
            r7 = uc.reg_read(UC_ARM_REG_R7)
            r0 = uc.reg_read(UC_ARM_REG_R0)
            r1 = uc.reg_read(UC_ARM_REG_R1)
            r3 = uc.reg_read(UC_ARM_REG_R3)
            if r7 in ALLOWLISTED_SVCS:
                self.svc_used.append(r7)
                if r7 == 45:
                    if r0 == 0 or r0 < HEAP_BASE:
                        uc.reg_write(UC_ARM_REG_R0, self.brk_ptr)
                    elif r0 <= HEAP_BASE + HEAP_SIZE:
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
                if r7 in (91, 125, 162):
                    uc.reg_write(UC_ARM_REG_R0, 0)
                    return
                if r7 in (20, 224):
                    uc.reg_write(UC_ARM_REG_R0, 1)
                    return
                if r7 in (199, 200, 201, 202):
                    uc.reg_write(UC_ARM_REG_R0, 0)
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
                if r7 == 240:
                    uc.reg_write(UC_ARM_REG_R0, 0)
                    return
                if r7 == 0x0F0005:
                    uc.reg_write(UC_ARM_REG_C13_C0_3, r0)
                    uc.reg_write(UC_ARM_REG_R0, 0)
                    return
        super()._on_intr(uc, intno, user)

    def _exec_one(self, va: int, regs: tuple[int, int, int, int], mode: str = "T", budget: int = RUN_BUDGET) -> str:
        uc, arm = self.uc, self.arm
        uc.reg_write(arm.UC_ARM_REG_R0, regs[0])
        uc.reg_write(arm.UC_ARM_REG_R1, regs[1])
        uc.reg_write(arm.UC_ARM_REG_R2, regs[2])
        uc.reg_write(arm.UC_ARM_REG_R3, regs[3])
        for name, value in obj.MARKERS.items():
            uc.reg_write(getattr(arm, f"UC_ARM_REG_{name.upper()}"), value)
        uc.reg_write(arm.UC_ARM_REG_R12, 0)
        uc.reg_write(arm.UC_ARM_REG_SP, obj.STACK_INIT)
        uc.reg_write(arm.UC_ARM_REG_LR, obj.SENTINEL | 1)
        uc.reg_write(arm.UC_ARM_REG_CPSR, self.cpsr0 if mode == "T" else (self.cpsr0 & ~0x20))
        uc.reg_write(arm.UC_ARM_REG_C13_C0_3, TLS_ADDR)
        uc.reg_write(arm.UC_ARM_REG_FPSCR, 0)

        self.stop_reason = None
        self.unbound_hit = False
        run_addr = self.image.target.base + va
        start_addr = (run_addr | 1) if mode == "T" else (run_addr & ~1)
        error = False
        try:
            uc.emu_start(start_addr, obj.SENTINEL, count=budget)
        except self.unicorn.UcError:
            error = True

        pc = uc.reg_read(arm.UC_ARM_REG_PC)
        if pc == obj.SENTINEL and self.stop_reason is None and not error:
            preserved = uc.reg_read(arm.UC_ARM_REG_SP) == obj.STACK_INIT and all(
                uc.reg_read(getattr(arm, f"UC_ARM_REG_{name.upper()}")) == value
                for name, value in obj.MARKERS.items()
            )
            return "R" if preserved else "V"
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
    ) -> tuple[str, bool, bool]:
        """Run one profile, returning ``(outcome_code, used_svc, hit_unbound)``."""
        uc = self.uc
        self.brk_ptr = self._init_brk
        self.mmap_ptr = self._init_mmap
        self.svc_used.clear()
        self.dirty.clear()

        if profile == "obj-ptr1":
            uc.mem_write(obj.ARENA_LOW, self._ptr1_blob)
        elif profile in ("obj-vtable", "stateful-cpp"):
            uc.mem_write(obj.ARENA_LOW, self._vtable_blob)
        else:
            uc.mem_write(obj.ARENA_LOW, self._blobs[profile])

        uc.mem_write(obj.SCRATCH_LOW, self._zero_scratch)
        uc.mem_write(obj.STACK_LOW, self._zero_stack)
        uc.mem_write(obj.TLS_LOW, self._zero_tls)
        uc.mem_write(TLS_TID_ADDR, struct.pack("<II", 1, 1))

        if profile == "args-zero":
            regs = (0, 0, 0, 0)
            uc.mem_write(obj.STACK_INIT, self._stack_zero_args)
        elif profile == "this-obj-zero":
            regs = (obj.ARENA_LOW, 0, 0, 0)
            uc.mem_write(obj.STACK_INIT, self._stack_zero_args)
        else:
            regs = (
                obj.ARENA_LOW,
                obj.ARENA_LOW + obj.OBJ_SIZE,
                obj.ARENA_LOW + 2 * obj.OBJ_SIZE,
                obj.ARENA_LOW + 3 * obj.OBJ_SIZE,
            )
            uc.mem_write(obj.STACK_INIT, self._stack_ptr_args)

        if profile == "stateful-cpp" and ctor_va is not None and ctor_va != va:
            ctor_code = self._exec_one(ctor_va, regs, mode="T", budget=40_000)
            if ctor_code != "R":
                uc.mem_write(obj.ARENA_LOW, self._vtable_blob)
            uc.mem_write(obj.STACK_LOW, self._zero_stack)
            uc.mem_write(obj.STACK_INIT, self._stack_ptr_args)

        code = self._exec_one(va, regs, mode=mode, budget=RUN_BUDGET)
        used_svc = bool(self.svc_used)
        hit_unbound = self.unbound_hit

        if self.brk_ptr > self._init_brk:
            uc.mem_write(self._init_brk, bytes(self.brk_ptr - self._init_brk))
        for page in self.dirty:
            base_bytes = self._init_baseline.get(page) or bytes(self.image.mem.get(page, bytes(4096)))
            uc.mem_write(page << 12, base_bytes)
        self.dirty.clear()
        return code, used_svc, hit_unbound


_WORKER_STATE: dict[str, Any] = {}


def _init_worker(tree_str: str, vtables: list[int]) -> None:
    img = linked.LinkedImage(Path(tree_str), "libmpr.so")
    _WORKER_STATE["mach"] = StatefulDagMachine(img, vtables)


def _run_batch(batch: list[tuple[int, str, int | None]]) -> list[tuple[int, str, bool, bool]]:
    mach: StatefulDagMachine = _WORKER_STATE["mach"]
    results: list[tuple[int, str, bool, bool]] = []
    for va, mode, ctor_va in batch:
        codes: list[str] = []
        any_svc = False
        any_unbound = False
        for prof in PROFILES:
            code, used_svc, hit_unb = mach.run_profile(va, prof, mode=mode, ctor_va=ctor_va)
            codes.append(code)
            any_svc = any_svc or used_svc
            any_unbound = any_unbound or hit_unb
        results.append((va, "".join(codes), any_svc, any_unbound))
    return results


def load_target_sets(map_dir: Path, shards_dir: Path) -> tuple[dict[int, dict], dict[int, str], set[int]]:
    """Load current DECOMPILED exports, M9R current states (D/L), and already-SPEC_READY M9R VAs."""
    decompiled_exports: dict[int, dict] = {}
    for sp in sorted(shards_dir.glob("*.json")):
        d = json.loads(sp.read_text(encoding="utf-8"))
        shard_id = d.get("id", sp.stem.split("_")[0])
        for ex in d.get("exports", []):
            if ex.get("state") == "DECOMPILED":
                va = int(ex["vaddr"], 16)
                decompiled_exports[va] = {
                    "va": va,
                    "symbol": ex["symbol"],
                    "shard": shard_id,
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

    return decompiled_exports, m9r_states, spec_ready_m9r


def classify_target(
    va: int,
    outcomes: str,
    used_svc: bool,
    hit_unbound: bool,
    dag_pure: set[int],
    dag_closed: set[int],
) -> tuple[str, str]:
    """Classify a target into ``(new_state, proof_class)`` without fabricated returns."""
    if hit_unbound or "U" in outcomes or "V" in outcomes:
        return ("L", "NONE")
    clean = outcomes.count("R")
    ptr_clean = (outcomes[3] == "R" and outcomes[4] == "R" and outcomes[5] == "R")
    if ptr_clean and clean >= 3:
        if va in dag_pure and not used_svc and outcomes[2] == "R":
            return ("S", "DAG_PURE")
        if va in dag_closed:
            return ("S", "DAG_CLOSED")
        return ("S", "STATEFUL_REPLAY")
    if clean >= 3 and outcomes[5] == "R" and (outcomes[4] == "R" or outcomes[3] == "R"):
        return ("S", "STATEFUL_REPLAY")
    if clean >= 2:
        return ("D", "REPLAY_PARTIAL")
    return ("L", "NONE")


def run_verification(
    tree: Path | None = None,
    jobs: int = 8,
    limit: int | None = None,
    write_outputs: bool = True,
) -> dict[str, Any]:
    """Run full static call-DAG + stateful Unicorn verification over ``libmpr.so``."""
    fw_tree = resolve_firmware_tree(tree)
    image = linked.LinkedImage(fw_tree, "libmpr.so")
    mpr_path = image.target.path
    mpr_data = image.target.data
    secs = img_scan.parse_sections(mpr_data)
    text_sec = secs[".text"]
    exidx_vas = img_scan.decode_exidx_functions(mpr_data, secs)
    vtables, ctors = _scan_vtables_and_ctors(mpr_path)

    static_funcs = disassemble_all_functions(image, exidx_vas, text_sec.addr + text_sec.size)
    sccs = compute_tarjan_sccs(static_funcs)
    dag_pure, dag_closed = compute_static_closure(static_funcs, sccs)

    decompiled_exports, m9r_states, _ = load_target_sets(MAP_DIR, SHARDS_DIR)

    target_vas = sorted(set(decompiled_exports.keys()) | set(m9r_states.keys()))
    if limit is not None:
        target_vas = target_vas[:limit]

    work_items: list[tuple[int, str, int | None]] = []
    for va in target_vas:
        info = static_funcs.get(va)
        mode = info.mode if info else "T"
        ctor_va = None
        if va in decompiled_exports:
            cls = parse_cpp_class_name(decompiled_exports[va]["symbol"])
            if cls and cls in ctors:
                ctor_va = ctors[cls]
        work_items.append((va, mode, ctor_va))

    results: dict[int, tuple[str, bool, bool]] = {}
    if jobs <= 1 or len(work_items) < 64:
        mach = StatefulDagMachine(image, vtables)
        for va, mode, ctor_va in work_items:
            codes: list[str] = []
            any_svc = False
            any_unb = False
            for prof in PROFILES:
                c, sv, unb = mach.run_profile(va, prof, mode=mode, ctor_va=ctor_va)
                codes.append(c)
                any_svc = any_svc or sv
                any_unb = any_unb or unb
            results[va] = ("".join(codes), any_svc, any_unb)
    else:
        chunk_sz = max(1, (len(work_items) + jobs * 4 - 1) // (jobs * 4))
        batches = [work_items[i:i + chunk_sz] for i in range(0, len(work_items), chunk_sz)]
        with ProcessPoolExecutor(max_workers=jobs, initializer=_init_worker, initargs=(str(fw_tree), vtables)) as pool:
            for batch_res in pool.map(_run_batch, batches):
                for va, outs, any_svc, any_unb in batch_res:
                    results[va] = (outs, any_svc, any_unb)

    exports_promoted: list[dict[str, Any]] = []
    m9r_rows: list[list[Any]] = []
    proof_counts: Counter[str] = Counter()
    m9r_d_to_s = 0
    m9r_l_to_s = 0
    m9r_l_to_d = 0

    for va in target_vas:
        outs, any_svc, any_unb = results[va]
        new_state, proof_cls = classify_target(va, outs, any_svc, any_unb, dag_pure, dag_closed)
        info = static_funcs.get(va)

        if va in decompiled_exports and new_state == "S":
            ex = decompiled_exports[va]
            exports_promoted.append({
                "vaddr": ex["vaddr"],
                "symbol": ex["symbol"],
                "shard": ex["shard"],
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

    summary = {
        "evidence": EVIDENCE,
        "library": LIBRARY,
        "image_sha256": image.target.sha256,
        "linked_set_sha256": image.set_sha256,
        "exidx_total": len(exidx_vas),
        "static_dag_pure_count": len(dag_pure),
        "static_dag_closed_count": len(dag_closed),
        "targets_evaluated": len(target_vas),
        "exports_evaluated": len([v for v in target_vas if v in decompiled_exports]),
        "exports_promoted_spec_ready": len(exports_promoted),
        "m9r_evaluated": len([v for v in target_vas if v in m9r_states]),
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
            fname = f"{DAG_PART_PREFIX}{part_idx:02d}.jsonl"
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

        for old_p in MAP_DIR.glob(f"{DAG_PART_PREFIX}*.jsonl"):
            old_p.unlink()

        for row in m9r_rows:
            ln = json.dumps(row, separators=(",", ":"))
            if cur_bytes + len(ln) + 1 > MAX_PART_BYTES and cur_lines:
                flush_part()
            cur_lines.append(ln)
            cur_bytes += len(ln) + 1
        flush_part()

        dag_index = {
            **summary,
            "profiles": list(PROFILES),
            "columns": ["va", "state", "proof_class", "size", "insns", "mode", "callees_sample", "body_sha256", "outcomes"],
            "parts": parts,
        }
        (MAP_DIR / DAG_INDEX_NAME).write_text(json.dumps(dag_index, indent=2) + "\n", encoding="utf-8")

        receipt = {
            **summary,
            "profiles": list(PROFILES),
            "exports_promoted": exports_promoted,
            "ledger_index": str(DAG_INDEX_NAME),
            "ledger_parts": parts,
        }
        RECEIPT_PATH.parent.mkdir(parents=True, exist_ok=True)
        RECEIPT_PATH.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")

    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="E9658 libmpr.so symbolic call-DAG and stateful C++ verifier")
    parser.add_argument("--tree", type=Path, default=None, help="Path to 0700_part_image/dev")
    parser.add_argument("--jobs", type=int, default=8, help="Worker process count")
    parser.add_argument("--limit", type=int, default=None, help="Optional limit for quick smoke runs")
    parser.add_argument("--dry-run", action="store_true", help="Do not write ledger or receipt")
    args = parser.parse_args(argv)
    summary = run_verification(tree=args.tree, jobs=args.jobs, limit=args.limit, write_outputs=not args.dry_run)
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
