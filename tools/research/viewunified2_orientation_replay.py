#!/usr/bin/env python3
"""E3700002: replay the per-orientation AF getters of viewUnified2.so from updater files only.

The ``CmnWrpOrientationRegisterAF`` getters covered here are thin wrappers: they fetch a function-local
singleton and call one virtual slot. Shared-library call-graph closure cannot follow that
indirect call, so they stayed DECOMPILED. This tool runs each wrapper, its virtual target and
the libObj.so model-info lookup below it as unmodified original code in Unicorn.

The value under test is stored by libObj.so's own model-info override setter (0x41CA10), which
``viewManagerIf::getModelInfo`` consults before it asks ViewManager. No Sony function is
replaced. An unbound import, any other system call or an invalid access stops the case.

Python rather than Rust: it drives the Python Unicorn/pyelftools bindings and reuses the
existing viewunified2 shard helpers.

Inputs and setup: the unpacked ILCE-6400 2.00 updater, found by
``viewunified2_e9902_promote.resolve_fw_dev_dir`` (``A6400_FW_DEV_DIR`` overrides it).

    python -m tools.research.viewunified2_orientation_replay --write   # replay, ledger, shard
    python -m tools.research.viewunified2_orientation_replay --replay  # replay, compare ledger
    python -m tools.research.viewunified2_orientation_replay --check   # offline ledger/shard check
"""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import struct
import sys
from typing import Any, Iterable, NamedTuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

EVIDENCE = "E3700002"
MAP_DIR = ROOT / "docs" / "viewunified2-map"
SHARD_NAME = "V2D_focus_af_magnify.json"
LEDGER_NAME = "orientation-af-replay.json"
CLASS = "_ZN27CmnWrpOrientationRegisterAF"

VU_BASE = 0x10000000
OBJ_BASE = 0x20000000
# (file, partition, load base, sha256). Bases are arbitrary; every relocation is applied.
LIBS: tuple[tuple[str, str, int, str], ...] = (
    ("viewUnified2.so", "nflasha15", VU_BASE, "1e2867b6bff2d4fd4d3b93bacf8c7da0b9a86f266b4ba1763230e33badb6e7f2"),
    ("CautionConfig.so", "nflasha15", 0x12000000, "bfd1bd7bad0ab3478b894da5dbb51c15464b1bedc4201240ccb61cd743150ef7"),
    ("libObj.so", "nflasha15", OBJ_BASE, "60ffd2b0f31f4bc139a7c13a4f62c25cdeb6a531ad5ef35df48471e6e36e88b1"),
    ("libMWF.so", "nflasha15", 0x24000000, "a79dc0d558e6454e31e57ea3b026364be924d0e78c1b6101015125a249f7e274"),
    ("libbackup.so", "nflasha15", 0x25000000, "ab3ad7b492a1654bfa3f1468106785f933539fffcbe709f808af8dc2c59bbc15"),
    ("libosal_uipc.so", "nflasha15", 0x25100000, "b6ded35add9582413b401cf4db78ec2c9a201b632e78c2731d6bbb379249b3eb"),
    ("libosal_utm.so", "nflasha15", 0x25200000, "dcdb2ac0cae38fe6a1960e3bc9d9aca9cfdf117068db06fecf76ffbaab1023e8"),
    ("libosal_ulogio.so", "nflasha15", 0x25300000, "41d7e6c96537cb50619a733cf8732428c9ce2f0cbc7800d16792ae66d48a0f86"),
    ("libpthread-2.11.2.so", "nflasha7", 0x30000000, "938387093567f5721bdeafa5bf68275d3a8705c8c6536745358e229af27fcab8"),
    ("libc-2.11.2.so", "nflasha7", 0x31000000, "bceb5cfb7769b54bf9c9d178b8a5f4579531c0f60e673cbcae872a8c7a3508fb"),
    ("libstdc++.so.6.0.14", "nflasha7", 0x32000000, "aee778e0f0d6a4dc6031d3e50940ff831a4222d9efa438fcdd28599e07e75918"),
    ("libm-2.11.2.so", "nflasha7", 0x33000000, "242ead6d18e4daf0654e77dacab176a6bda111e2471295a90c41e1808e01dcf2"),
    ("libgcc_s.so.1", "nflasha7", 0x34000000, "8bd5d5090857668a81b23077a662a7749279ff1c729fb205b9c886d2178a51a9"),
    ("libdl-2.11.2.so", "nflasha7", 0x35000000, "ec86a3438cf7df1951be3023b3ddc90d5b6360fa48e60d20cc8b497a6345ef35"),
)
CTOR_ORDER = ("libstdc++.so.6.0.14", "libObj.so", "CautionConfig.so", "viewUnified2.so")

# libc services the harness supplies, as in E3700001. None of them is Sony code.
HOST_SERVICES = frozenset({
    "malloc", "calloc", "realloc", "free", "_Znwj", "_Znaj", "_ZdlPv", "_ZdaPv",
    "pthread_mutex_lock", "pthread_mutex_unlock", "pthread_mutex_trylock",
    "pthread_mutex_init", "pthread_mutex_destroy", "__cxa_atexit",
})
ALLOCATORS = frozenset({"malloc", "calloc", "realloc", "_Znwj", "_Znaj"})

HEAP, HEAP_SIZE = 0x40000000, 0x04000000
STACK, STACK_SIZE = 0x52000000, 0x00100000
TLS, STUB, SENTINEL = 0x61000000, 0x62000000, 0x63000000
STACK_TOP = STACK + 0xF0000
TLS_POINTER = TLS + 0x1000
BUDGET = 3_000_000

# viewUnified2.so (image virtual addresses)
GET_INSTANCE = 0x35F424
SINGLETON = 0xB2EFF4
IMPL_VTABLE = 0x8E6228  # AfImplForOrientationRegisterAF address point
# libObj.so (image virtual addresses)
CONFIG_CREATE = 0x667BF4
CONFIG_GET = 0x667BC0
EVENT_MANAGER_CTOR = 0x84248C
EVENT_NOTIFY = 0x843834
PRM_NUMBER_CTOR = 0x345604
MODEL_INFO_OVERRIDE = 0x41CA10
VIEW_MANAGER_GET_INFO = 0x8448F4

MODEL_ID = 0x00B
VALUES = (0, 1, 7, 0xA5A5, 0xFFFFFFFF)


class Getter(NamedTuple):
    method: str       # mangled tail after the class name
    va: int
    size: int
    slot: int         # byte offset from the vtable address point
    target: int
    info: int         # model-info id
    params: tuple[int, ...]  # parameter id read; indexed getters list arguments 1, 2, 3, other
    default: int      # result when the parameter is absent
    phase_param: int = 0     # parameter read instead when the phase-detect gate is open
    mask: int = 0xFFFFFFFF   # bits of the stored value that reach the caller


GETTERS: tuple[Getter, ...] = (
    Getter("20getCameraOrientationEv", 0x35F494, 16, 0x08, 0x30C9F4, 0xDB, (0x612,), 1),
    Getter("26getRecallRegisteredAfFrameEv", 0x35F66C, 18, 0x94, 0x30C578, 0xD9, (0x5CD,), 0),
    Getter("23getStsCameraOrientationEv", 0x35F75E, 18, 0xAC, 0x30C524, 0xDA, (0x62D,), 1),
    Getter("26getStsRecallRegisteredModeEv", 0x35F770, 18, 0xB0, 0x30C4D4, 0xDA, (0x621,), 0),
    Getter("22getFocusAreaHorizontalEv", 0x35F782, 18, 0xB4, 0x30C484, 0x18, (0x155,), 0),
    Getter("22getFocusAreaVertical90Ev", 0x35F794, 18, 0xB8, 0x30C434, 0x18, (0x5D0,), 0),
    Getter("23getFocusAreaVertical270Ev", 0x35F7A6, 18, 0xBC, 0x30C3E4, 0x18, (0x5F1,), 0),
    Getter("25getTrackingModeHorizontalEv", 0x35F7B8, 18, 0xC0, 0x30C390, 0x18, (0x4B0,), 2),
    Getter("25getTrackingModeVertical90Ev", 0x35F7CA, 18, 0xC4, 0x30C33C, 0x18, (0x5EB,), 2),
    Getter("26getTrackingModeVertical270Ev", 0x35F7DC, 18, 0xC8, 0x30C2E8, 0x18, (0x60C,), 2),
    Getter("29getFlexibleSpotSizeHorizontalEv", 0x35F7EE, 18, 0xCC, 0x30C294, 0x18, (0x446,), 3),
    Getter("29getFlexibleSpotSizeVertical90Ev", 0x35F800, 18, 0xD4, 0x30C240, 0x18, (0x5E8,), 3),
    Getter("30getFlexibleSpotSizeVertical270Ev", 0x35F812, 18, 0xD8, 0x30C1EC, 0x18, (0x609,), 3),
    Getter("27getFocusAreaHorizontalPhaseEv", 0x35F824, 18, 0xDC, 0x30C18C, 0x18, (0x155,), 0, 0x2F7),
    Getter("27getFocusAreaVertical90PhaseEv", 0x35F836, 18, 0xE0, 0x30C12C, 0x18, (0x5D0,), 0, 0x5DF),
    Getter("28getFocusAreaVertical270PhaseEv", 0x35F848, 18, 0xE4, 0x30C0CC, 0x18, (0x5F1,), 0, 0x600),
    Getter("30getTrackingModeHorizontalPhaseEv", 0x35F85A, 18, 0xE8, 0x30C068, 0x18, (0x4B0,), 2, 0x4E3),
    Getter("30getTrackingModeVertical90PhaseEv", 0x35F86C, 18, 0xEC, 0x30C004, 0x18, (0x5EB,), 2, 0x5EE),
    Getter("31getTrackingModeVertical270PhaseEv", 0x35F87E, 18, 0xF0, 0x30BFA0, 0x18, (0x60C,), 2, 0x60F),
    Getter("35getZoneAreaPosHorizontalOrientationEv", 0x35F8FE, 16, 0x48, 0x30BEF8, 0x18, (0x317,), 1, 0, 0xFF),
    Getter("35getZoneAreaPosVertical90OrientationEv", 0x35F90E, 16, 0x4C, 0x30BEA4, 0x18, (0x5E1,), 1, 0, 0xFF),
    Getter("36getZoneAreaPosVertical270OrientationEv", 0x35F91E, 16, 0x50, 0x30BE50, 0x18, (0x602,), 1, 0, 0xFF),
    Getter("21getModelInfoRegAFAreaEi", 0x35F93E, 20, 0x70, 0x30BD18, 0xD8, (0x569, 0x58A, 0x5AB, 0x569), 0),
    Getter("27getModelInfoRegTrackingModeEi", 0x35F952, 20, 0x74, 0x30BD80, 0xD8, (0x584, 0x5A5, 0x5C6, 0x584), 2),
    Getter("27getModelInfoRegFlexSpotSizeEi", 0x35F966, 20, 0x78, 0x30BDE8, 0xD8, (0x581, 0x5A2, 0x5C3, 0x581), 0),
    Getter("20getRegAFAreaForPhaseEi", 0x35F97A, 22, 0x88, 0x30BC48, 0xD8, (0x578, 0x599, 0x5BA, 0x578), 0),
    Getter("26getRegTrackingModeForPhaseEi", 0x35F990, 22, 0x8C, 0x30BCB0, 0xD8, (0x587, 0x5A8, 0x5C9, 0x587), 2),
)

# isGPMAPhaseDetectSensorAvailable: mount byte, model-info 0x66 parameter 0x2DB (None: absent),
# and whether the gate opens.
MOUNT_BYTE = 0x2E  # in FeatureManager::TARGET_SETS_val
GATE_INFO, GATE_PARAM = 0x66, 0x2DB
GATES: tuple[tuple[int, int | None, bool], ...] = (
    (4, 1, True), (4, 2, True), (5, 1, True), (5, 2, True),
    (0, 1, False), (3, 2, False), (6, 1, False), (4, 0, False), (4, 3, False), (4, None, False),
)
OTHER_ARGUMENTS = (0, 4, 0xFFFFFFFF)


class Variant(NamedTuple):
    argument: int
    gate: tuple[int, int | None, bool] | None
    param: int


def variants(getter: Getter) -> list[Variant]:
    """List every way the arguments and the gate can select a parameter."""
    if getter.phase_param:
        return [Variant(0, gate, getter.phase_param if gate[2] else getter.params[0]) for gate in GATES]
    if len(getter.params) == 1:
        return [Variant(0, None, getter.params[0])]
    return [Variant(index + 1, None, param) for index, param in enumerate(getter.params[:3])] + [
        Variant(argument, None, getter.params[3]) for argument in OTHER_ARGUMENTS]


def cases(getter: Getter) -> list[tuple[Variant, int | None]]:
    """Every variant runs with a stored value and an absent one; the first runs all values."""
    listed = []
    for position, variant in enumerate(variants(getter)):
        values = VALUES if position == 0 else (0xA5A5,)
        listed += [(variant, value) for value in (*values, None)]
    return listed


class ReplayError(RuntimeError):
    """An input, ledger or replay does not match its pin."""


class UpdaterMachine:
    """viewUnified2.so and its real libraries in one address space, with no live snapshot."""

    def __init__(self, fw_dev_dir: Path) -> None:
        from elftools.elf.elffile import ELFFile
        import unicorn as u
        from unicorn import arm_const as a

        self.u, self.a = u, a
        self.uc = uc = u.Uc(u.UC_ARCH_ARM, u.UC_MODE_THUMB)
        self.exports: dict[str, int] = {}
        self.ranges: list[tuple[int, int, str]] = []
        self.stubs: dict[int, str] = {}
        self._stub_by_name: dict[str, int] = {}
        self.services: Counter[str] = Counter()
        self.writable: list[tuple[int, int]] = []
        self.heap = HEAP
        self.stop: str | None = None
        images = []
        for name, part, base, digest in LIBS:
            path = fw_dev_dir / f"{part}_unpacked" / "lib" / name
            raw = path.read_bytes()
            if hashlib.sha256(raw).hexdigest() != digest:
                raise ReplayError(f"{name}: SHA-256 does not match the pinned updater file")
            with path.open("rb") as handle:
                elf = ELFFile(handle)
                loads = [s for s in elf.iter_segments() if s["p_type"] == "PT_LOAD"]
                end = (max(s["p_vaddr"] + s["p_memsz"] for s in loads) + 0xFFF) & ~0xFFF
                self.map_ram(base, end)
                self.ranges.append((base, base + end, name))
                for s in loads:
                    if s["p_flags"] & 2:
                        first = (base + s["p_vaddr"]) & ~0xFFF
                        last = (base + s["p_vaddr"] + s["p_memsz"] + 0xFFF) & ~0xFFF
                        self.writable.append((first, last - first))
                    uc.mem_write(base + s["p_vaddr"], raw[s["p_offset"]:s["p_offset"] + s["p_filesz"]])
                symbols = [(y.name, y["st_value"], y["st_shndx"], y["st_info"]["bind"])
                           for y in elf.get_section_by_name(".dynsym").iter_symbols()]
                relocs = []
                for section in (".rel.dyn", ".rel.plt"):
                    table = elf.get_section_by_name(section)
                    if table is not None:
                        relocs += [(r["r_offset"], r["r_info"]) for r in table.iter_relocations()]
                init = elf.get_section_by_name(".init_array")
                span = (init["sh_addr"], init["sh_size"]) if init is not None else (0, 0)
            for sym, value, index, _bind in symbols:
                if index != "SHN_UNDEF" and value and sym:
                    self.exports.setdefault(sym, base + value)
            images.append((name, base, symbols, relocs, span))
        for start, size in ((HEAP, HEAP_SIZE), (STACK, STACK_SIZE), (TLS, 0x10000),
                            (STUB, 0x10000), (SENTINEL, 0x1000), (0xFFFF0000, 0x1000)):
            self.map_ram(start, size)
        # ARM Linux kuser helpers: memory barrier, cmpxchg, get_tls.
        uc.mem_write(0xFFFF0FA0, struct.pack("<I", 0xE12FFF1E))
        uc.mem_write(0xFFFF0FC0, struct.pack("<4I", 0xE5923000, 0xE0530000, 0x05821000, 0xE12FFF1E))
        uc.mem_write(0xFFFF0FE0, struct.pack("<5I", 0xE59F0008, 0xE12FFF1E, 0, 0, TLS_POINTER))
        for _name, base, symbols, relocs, _span in images:
            self._relocate(base, symbols, relocs)
        uc.hook_add(u.UC_HOOK_CODE, self._on_stub, begin=STUB, end=STUB + 0xFFFF)
        uc.hook_add(u.UC_HOOK_INTR, self._on_interrupt)
        uc.hook_add(u.UC_HOOK_MEM_INVALID, self._on_invalid)
        # Unicorn 2.1.4 can skip the instruction after a skipped conditional load in a Thumb IT
        # block unless a memory-read hook is attached. The range keeps the callback idle.
        uc.hook_add(u.UC_HOOK_MEM_READ, lambda *_: None, begin=SENTINEL, end=SENTINEL)
        self.writable += [(STACK, STACK_SIZE), (TLS, 0x10000)]
        self.ctors: dict[str, dict[str, int]] = {}
        spans = {name: (base, span) for name, base, _s, _r, span in images}
        for name in CTOR_ORDER:
            base, (start, size) = spans[name]
            entries = struct.unpack(f"<{size // 4}I", uc.mem_read(base + start, size))
            self.ctors[name] = self._run_constructors(entries)

    def map_ram(self, start: int, size: int) -> None:
        self.uc.mem_map(start, size)

    def _run_constructors(self, entries: tuple[int, ...]) -> dict[str, int]:
        """Run .init_array in order. A constructor that cannot return leaves no trace."""
        state, skipped = self.snapshot(), set()
        while True:
            for index, entry in enumerate(entries):
                if index not in skipped and self.call(entry)[0] != "R":
                    skipped.add(index)
                    self.restore(state)
                    break
            else:
                return {"returned": len(entries) - len(skipped), "rolled_back": len(skipped)}

    def _stub(self, name: str) -> int:
        if name not in self._stub_by_name:
            address = STUB + 4 * len(self.stubs)
            self.uc.mem_write(address, struct.pack("<I", 0xE12FFF1E))
            self._stub_by_name[name] = address
            self.stubs[address] = name
        return self._stub_by_name[name]

    def _relocate(self, base: int, symbols: list, relocs: list) -> None:
        uc = self.uc
        for offset, info in relocs:
            kind, slot = info & 0xFF, base + offset
            if kind == 23:  # R_ARM_RELATIVE
                value = struct.unpack("<I", uc.mem_read(slot, 4))[0] + base
            elif kind in (2, 21, 22):  # ABS32, GLOB_DAT, JUMP_SLOT
                name, _value, _index, bind = symbols[info >> 8]
                if name in HOST_SERVICES and kind != 2:
                    value = self._stub(name)
                elif name in self.exports:
                    value = self.exports[name]
                else:
                    value = 0 if bind == "STB_WEAK" else self._stub(name)
                if kind == 2:
                    value += struct.unpack("<I", uc.mem_read(slot, 4))[0]
            else:
                continue
            uc.mem_write(slot, struct.pack("<I", value & 0xFFFFFFFF))

    def where(self, address: int) -> str:
        for start, end, name in self.ranges:
            if start <= address < end:
                return f"{name}+0x{address - start:x}"
        return f"0x{address:x}"

    def alloc(self, size: int) -> int:
        size = (max(size, 16) + 15) & ~7
        if self.heap + size > HEAP + HEAP_SIZE:
            raise ReplayError("harness heap exhausted")
        address, self.heap = self.heap, self.heap + size
        self.uc.mem_write(address, bytes(size))
        return address

    def snapshot(self) -> tuple[int, list[tuple[int, bytes]]]:
        spans = [*self.writable, (HEAP, self.heap - HEAP)]
        return self.heap, [(start, bytes(self.uc.mem_read(start, size))) for start, size in spans if size]

    def restore(self, state: tuple[int, list[tuple[int, bytes]]]) -> None:
        # alloc() clears each block it hands out, so heap bytes past the mark need no reset.
        self.heap, spans = state
        for start, data in spans:
            self.uc.mem_write(start, data)

    def _on_stub(self, uc: Any, address: int, _size: int, _data: Any) -> None:
        name, a = self.stubs[address], self.a
        if name not in HOST_SERVICES:
            self.stop = f"unbound:{name}"
            uc.emu_stop()
            return
        self.services[name] += 1
        r0, r1 = uc.reg_read(a.UC_ARM_REG_R0), uc.reg_read(a.UC_ARM_REG_R1)
        result = 0
        if name in ALLOCATORS:
            result = self.alloc({"calloc": r0 * r1, "realloc": r1}.get(name, r0))
            if name == "realloc" and r0:
                self.uc.mem_write(result, bytes(uc.mem_read(r0, r1)))
        uc.reg_write(a.UC_ARM_REG_R0, result)

    def _on_interrupt(self, uc: Any, number: int, _data: Any) -> None:
        a = self.a
        call, op = uc.reg_read(a.UC_ARM_REG_R7), uc.reg_read(a.UC_ARM_REG_R1)
        if number == 2 and call == 240 and op & 0x7F == 1:
            # futex(FUTEX_WAKE): this process has one thread, so the kernel wakes nobody.
            self.services["futex_wake"] += 1
            uc.reg_write(a.UC_ARM_REG_R0, 0)
            return
        self.stop = f"svc:{call} at {self.where(uc.reg_read(a.UC_ARM_REG_PC))}"
        uc.emu_stop()

    def _on_invalid(self, uc: Any, _access: int, address: int, _size: int, _value: int, _data: Any) -> bool:
        self.stop = f"fault:0x{address:x} at {self.where(uc.reg_read(self.a.UC_ARM_REG_PC))}"
        return False

    def call(self, entry: int, *args: int) -> tuple[str, int]:
        """Run one function. The outcome is "R" only for a clean return with SP preserved."""
        uc, a = self.uc, self.a
        self.stop = None
        for index in range(4):
            uc.reg_write(a.UC_ARM_REG_R0 + index, args[index] if index < len(args) else 0)
        saved = {a.UC_ARM_REG_R4 + i: 0x51A70000 + i for i in range(8)}
        for register, marker in saved.items():
            uc.reg_write(register, marker)
        uc.reg_write(a.UC_ARM_REG_SP, STACK_TOP)
        uc.reg_write(a.UC_ARM_REG_LR, SENTINEL | 1)
        uc.reg_write(a.UC_ARM_REG_C13_C0_3, TLS_POINTER)
        cpsr = uc.reg_read(a.UC_ARM_REG_CPSR) & ~0x20
        uc.reg_write(a.UC_ARM_REG_CPSR, cpsr | (0x20 if entry & 1 else 0))
        try:
            uc.emu_start(entry, SENTINEL, count=BUDGET)
        except self.u.UcError as error:
            self.stop = self.stop or str(error)
        result = uc.reg_read(a.UC_ARM_REG_R0)
        if self.stop:
            return self.stop, result
        if uc.reg_read(a.UC_ARM_REG_PC) != SENTINEL:
            return "budget", result
        kept = uc.reg_read(a.UC_ARM_REG_SP) == STACK_TOP and all(
            uc.reg_read(register) == marker for register, marker in saved.items())
        return ("R" if kept else "abi"), result

    def must(self, entry: int, *args: int) -> int:
        outcome, result = self.call(entry, *args)
        if outcome != "R":
            raise ReplayError(f"setup call {self.where(entry)} stopped: {outcome}")
        return result

    def bring_up_event_manager(self) -> None:
        """Build g_pEvtMgr as libObj.so 0x843CD8 does, with the library's built-in config."""
        self.must(OBJ_BASE + CONFIG_CREATE | 1)
        config = self.must(OBJ_BASE + CONFIG_GET | 1)
        manager = self.alloc(0x28)
        self.must(OBJ_BASE + EVENT_MANAGER_CTOR | 1, manager, OBJ_BASE + EVENT_NOTIFY | 1, config)
        self.uc.mem_write(self.exports["g_pEvtMgr"], struct.pack("<I", manager))

    def store_model_info(self, info: int, params: dict[int, int], model: int = MODEL_ID) -> None:
        """Store a ParamList through libObj.so's own override setter."""
        plist = self.alloc(0x40)
        self.must(self.exports["_ZN9ParamListC1Ej"], plist, 0)
        for param, value in params.items():
            number = self.alloc(0x14)
            self.must(OBJ_BASE + PRM_NUMBER_CTOR | 1, number, value)
            self.must(self.exports["_ZN9ParamList3addEmP9ParamBase"], plist, param, number)
        if self.must(OBJ_BASE + MODEL_INFO_OVERRIDE | 1, model, info, plist, 0) != 1:
            raise ReplayError("model-info override setter refused the ParamList")


def decoys(param: int) -> dict[int, int]:
    """Give every other parameter used by any getter a distinct wrong value."""
    used = {p for g in GETTERS for p in (*g.params, g.phase_param) if p}
    return {other: 0x0DEC0011 + 0x101 * index for index, other in enumerate(sorted(used - {param}))}


def run_getter(machine: UpdaterMachine, state: Any, getter: Getter,
               variant: Variant, stored: dict[int, int] | None) -> dict[str, Any]:
    """Run one wrapper from a clean state and report what the original code did."""
    u, a, uc = machine.u, machine.a, machine.uc
    executed: set[int] = set()
    entries: list[tuple[int, int]] = []
    start, target = VU_BASE + getter.va, VU_BASE + getter.target
    hooks = [
        uc.hook_add(u.UC_HOOK_CODE, lambda _u, pc, size, _d: executed.update(range(pc, pc + size)),
                    begin=start, end=start + getter.size - 1),
        uc.hook_add(u.UC_HOOK_CODE, lambda _u, _pc, _s, _d: entries.append(
            (uc.reg_read(a.UC_ARM_REG_R0),
             struct.unpack("<I", uc.mem_read(uc.reg_read(a.UC_ARM_REG_R0), 4))[0])),
            begin=target, end=target),
    ]
    machine.restore(state)
    try:
        if stored is not None:
            machine.store_model_info(getter.info, stored)
            if variant.gate:
                mount, level, _open = variant.gate
                machine.uc.mem_write(
                    machine.exports["_ZN14FeatureManager15TARGET_SETS_valE"] + MOUNT_BYTE, bytes([mount]))
                machine.store_model_info(GATE_INFO, {} if level is None else {GATE_PARAM: level})
        outcome, result = machine.call(start | 1, variant.argument)
    finally:
        for hook in hooks:
            uc.hook_del(hook)
    return {
        "outcome": outcome,
        "result": result if outcome == "R" else None,
        "whole_body_ran": executed == set(range(start, start + getter.size)),
        "dispatched": entries == [(VU_BASE + SINGLETON, VU_BASE + IMPL_VTABLE)],
    }


def describe(getter: Getter) -> dict[str, Any]:
    """Return the ledger row a passing replay of this getter earns."""
    row: dict[str, Any] = {
        "symbol": CLASS + getter.method, "vaddr": f"0x{getter.va:08x}", "size": getter.size,
        "vtable_slot": f"0x{getter.slot:x}", "target": f"0x{getter.target:08x}",
        "model_info": f"0x{getter.info:x}", "params": [f"0x{param:x}" for param in getter.params],
        "absent_param_result": getter.default, "result_mask": f"0x{getter.mask:x}",
        "cases": len(cases(getter)),
    }
    if getter.phase_param:
        row["phase_param"] = f"0x{getter.phase_param:x}"
    return row


def replay(fw_dev_dir: Path) -> dict[str, Any]:
    """Replay every getter; raise unless each case gives the pinned result."""
    machine = UpdaterMachine(fw_dev_dir)
    machine.bring_up_event_manager()
    machine.must(machine.exports["_ZN9CmnMRUtil11getInstanceEv"])
    state = machine.snapshot()
    total = 0
    rows = []
    boundary = f"fault:0x18 at libObj.so+0x{VIEW_MANAGER_GET_INFO + 4:x}"
    for getter in GETTERS:
        table = struct.unpack("<I", machine.uc.mem_read(VU_BASE + IMPL_VTABLE + getter.slot, 4))[0]
        if table != (VU_BASE + getter.target | 1):
            raise ReplayError(f"{getter.method}: vtable slot does not hold the pinned target")
        for variant, value in cases(getter):
            stored = decoys(variant.param)
            if value is not None:
                stored[variant.param] = value
            expected = getter.default if value is None else value & getter.mask
            got = run_getter(machine, state, getter, variant, stored)
            if got != {"outcome": "R", "result": expected, "whole_body_ran": True, "dispatched": True}:
                raise ReplayError(f"{getter.method} {variant}: expected {expected:#x}, got {got}")
            total += 1
        # Control: with nothing stored the lookup must reach the absent ViewManager and stop.
        control = run_getter(machine, state, getter, variants(getter)[0], None)
        if control["outcome"] != boundary:
            raise ReplayError(f"{getter.method}: control ended with {control}")
        rows.append(describe(getter))
    return {
        "schema": "viewunified2-orientation-af-replay/2",
        "evidence": EVIDENCE,
        "inputs": {name: digest for name, _part, _base, digest in LIBS},
        "init_array": machine.ctors,
        "host_services": sorted(machine.services),
        "sony_functions_replaced": 0,
        "model_id": MODEL_ID,
        "singleton": f"0x{SINGLETON:08x}",
        "impl_vtable": f"0x{IMPL_VTABLE:08x}",
        "control_without_stored_value": boundary,
        "cases_passed": total,
        "getters": rows,
    }


def render(document: dict[str, Any]) -> bytes:
    return (json.dumps(document, indent=2) + "\n").encode("ascii")


def check(map_dir: Path = MAP_DIR) -> int:
    """Verify, without firmware, that ledger, pins and shard agree. Return the getter count."""
    raw = (map_dir / LEDGER_NAME).read_bytes()
    ledger = json.loads(raw)
    if raw != render(ledger):
        raise ReplayError("ledger is not in canonical form")
    if ledger["inputs"] != {name: digest for name, _part, _base, digest in LIBS}:
        raise ReplayError("ledger inputs differ from the pinned files")
    if ledger["evidence"] != EVIDENCE or ledger["sony_functions_replaced"] != 0:
        raise ReplayError("ledger header is wrong")
    pinned = [describe(getter) for getter in GETTERS]
    if ledger["getters"] != pinned or ledger["cases_passed"] != sum(row["cases"] for row in pinned):
        raise ReplayError("ledger rows differ from the pinned getters")
    shard = json.loads((map_dir / "shards" / SHARD_NAME).read_text(encoding="utf-8"))
    credited = {e["symbol"]: (e["vaddr"], e["size"], e["state"]) for e in shard["exports"]
                if EVIDENCE in e["evidence"]}
    if credited != {row["symbol"]: (row["vaddr"], row["size"], "SPEC_READY") for row in pinned}:
        raise ReplayError("shard credits differ from the ledger")
    return len(pinned)


def credits(map_dir: Path, evidence: str, shards: Iterable[str]) -> dict[str, tuple[str, int, str]]:
    """Return the exports that these shards credit to one evidence id."""
    rows = (e for name in shards
            for e in json.loads((map_dir / "shards" / name).read_text(encoding="utf-8"))["exports"])
    return {e["symbol"]: (e["vaddr"], e["size"], e["state"]) for e in rows if evidence in e["evidence"]}


def apply(map_dir: Path = MAP_DIR, names: frozenset[str] = frozenset(CLASS + g.method for g in GETTERS),
          evidence: str = EVIDENCE, shard_name: str = SHARD_NAME) -> None:
    """Credit the replayed exports in one shard."""
    from tools.research.viewunified2_e9902_promote import sync_non_v9r_functions_from_exports

    path = map_dir / "shards" / shard_name
    before = path.read_bytes()
    shard = json.loads(before)
    for export in shard["exports"]:
        if export["symbol"] in names:
            export["state"] = "SPEC_READY"
            if evidence not in export["evidence"]:
                export["evidence"].append(evidence)
    sync_non_v9r_functions_from_exports(shard)
    indent = 2 if b'\n  "schema"' in before else 1
    path.write_bytes((json.dumps(shard, indent=indent, ensure_ascii=False) + "\n").encode("utf-8"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true", help="replay, then write the ledger and shard")
    mode.add_argument("--replay", action="store_true", help="replay and compare with the ledger")
    mode.add_argument("--check", action="store_true", help="offline ledger and shard check")
    parser.add_argument("--fw-dev", type=Path, help="0700_part_image/dev of the unpacked updater")
    args = parser.parse_args(argv)
    if not args.check:
        from tools.research.viewunified2_e9902_promote import resolve_fw_dev_dir

        document = render(replay(resolve_fw_dev_dir(args.fw_dev)))
        if args.write:
            (MAP_DIR / LEDGER_NAME).write_bytes(document)
            apply()
        elif document != (MAP_DIR / LEDGER_NAME).read_bytes():
            raise ReplayError("replay differs from the committed ledger")
    print(f"OK: {check()} getters, evidence {EVIDENCE}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
