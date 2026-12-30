#!/usr/bin/env python3
"""E3700003: replay the orientation AF setters, resets and one predicate against original backup.ko.

These fifteen ``CmnWrpOrientationRegisterAF`` exports read or write backup items or send
model requests, and every request first reads the shooting mode from backup. The backup
service is a kernel module, so the E3700002 machine alone stops at its ioctl. This tool
connects that machine to the E9858 kernel fixture: the stock osal_uipc.ko and backup.ko code
answers every call from a private copy of the packaged preset. No Sony function is replaced.

Expected requests and backup writes come from ``expect_*`` below, which restate the
disassembly. Each case compares them with the ParamList at ``requestModelExecute``, the event
handed to ``EventManager::push`` and a byte diff of the whole preset copy.

Python rather than Rust: it drives the Python Unicorn bindings and the E3700002/E9858 harnesses.

Inputs and setup: the unpacked ILCE-6400 2.00 updater including 0110_backup, found by
``viewunified2_e9902_promote.resolve_fw_dev_dir`` (``A6400_FW_DEV_DIR`` overrides it).

    python -m tools.research.viewunified2_orientation_requests --write   # replay, ledger, shard
    python -m tools.research.viewunified2_orientation_requests --replay  # replay, compare ledger
    python -m tools.research.viewunified2_orientation_requests --check   # offline check
"""
from __future__ import annotations

import argparse
from ctypes import addressof, create_string_buffer
import hashlib
from itertools import product
import json
from pathlib import Path
import struct
from types import SimpleNamespace
from typing import Any, Callable, Iterable, Iterator, NamedTuple

from tools.research import viewunified2_orientation_replay as base
from tools.research.viewunified2_orientation_replay import CLASS, MAP_DIR, OBJ_BASE, VU_BASE, ReplayError

EVIDENCE = "E3700003"
LEDGER_NAME = "orientation-af-requests.json"

OSAL_FD, OSAL_FD_SLOT = 17, 0x2510EF80        # libosal_uipc.so client state, as in E9809
VIEW_MANAGER_POINTER = OBJ_BASE + 0x13EF0C0   # read by viewManagerIf::requestModelExecute
MENU_SHARD = "V1C_menus_fn_settings.json"      # two exports of the class are filed there
FEATURE_FLAG = 0x1D6                          # in FeatureManager::TARGET_SETS_val
MODEL_NAME_SHA256 = "43f368190b94c78b14fe4f6b845d98d1d5dbe8cbb47d4fe4f613a1eee27e4831"
# Stock kernel leaves that the write path needs beyond the E9858 read set.
KERNEL_LEAVES = ("rt_down_write", "rt_up_write", "__aeabi_uidivmod", "_mutex_lock", "_mutex_unlock",
                 "_raw_spin_lock_irqsave", "_raw_spin_unlock_irqrestore")

# Model-info inputs (model, info, parameter).
MODE = (0x00B, 0xDC, 0x615)
STATUS = (0x00B, 0xDA, 0x62D)
RECALL = (0x00B, 0xDA, 0x621)
TRACKING = (0x00B, 0xDA, 0x62B)
TRACKING_GATED = (0x00B, 0xDA, 0x62C)
GATE = (0x00B, base.GATE_INFO, base.GATE_PARAM)
VIEW_PATTERN = (0x006, 0x0F, 0x12006015)
HDMI_STATE = (0x006, 0x06, 0x12006007)
HDMI_ITEM = 0x01070A47

SEED = 0x77  # written to every output item first, so that each expected write is visible
Info = dict[tuple[int, int, int], int]
Params = dict[int, tuple[int, ...]]


class Case(NamedTuple):
    args: tuple[int, ...]
    info: Info                       # stored model info
    items: dict[int, bytes]          # backup items set before the call
    requests: list[tuple[int, Params]]
    writes: dict[int, bytes]
    result: int | None = None        # checked only for the predicate
    mount: int = 0
    feature: int = 0


class Export(NamedTuple):
    method: str
    va: int
    size: int
    slot: int
    target: int
    cases: Callable[[], Iterator[Case]]
    shard: str = base.SHARD_NAME
    uses_backup: bool = True


def num(*pairs: tuple[int, int]) -> Params:
    return {param: (value,) for param, value in pairs}


# Per orientation (horizontal, vertical-90, vertical-270).
AREA = (0x153, 0x5CE, 0x5EF)
ZONE = (0x316, 0x5E0, 0x601)
SPOT = (0x444, 0x5E6, 0x607)
TRACK = (0x4AE, 0x5E9, 0x60A)
POINT = (0x319, 0x5D4, 0x5F5)
POINT_ITEMS = ((0x010718EC, 0x010718ED), (0x010718F0, 0x010718F1), (0x010718EE, 0x010718EF))
LOCAL = (0x156, 0x5D7, 0x5F8)
# 0x01070004 is a two-byte item, but the setter passes the address of a one-byte local. The second
# stored byte is the stack byte after it, which the setter never initializes: it is not compared.
OVERREAD_ITEMS = {0x01070004: 2}
LOCAL_ITEMS = ((0x010714A3, 0x01070004), (0x0107175B,), (0x0107175A,))
PHASE_ON = (0x2F5, 0x5DD, 0x5FE)
PHASE_TRACK = (0x4E1, 0x5EC, 0x60D)
PHASE_ITEMS = (0x01070D0E, 0x01071941, 0x01071940)
ZONE_RESET = {3: 1, 4: 1, 5: 1, 6: 5, 7: 5, 8: 2, 9: 2}


def states(tracking: tuple[int, ...] = (1, 0x5A)) -> Iterator[tuple[Info, int, int, int, int, int]]:
    """Every mode/status/recall branch, then the tracking gate, then nothing stored."""
    for mode, status, recall, track in product((1, 2, 3, 0), (1, 2, 3, 0), (2, 0), tracking):
        yield ({MODE: mode, STATUS: status, RECALL: recall, TRACKING: track, TRACKING_GATED: 0x66},
               mode, status, recall, track, 0)
    yield ({MODE: 1, STATUS: 1, RECALL: 2, TRACKING: 0x66, TRACKING_GATED: 0x5B, GATE: 1}, 1, 1, 2, 0x5B, 4)
    unrelated = (0x00B, 0xDA, 0x700)
    yield ({unrelated: 9, (0x00B, 0xDC, 0x700): 9}, 1, 1, 0, 0, 0)


def spread(mode: int, status: int) -> tuple[int, ...]:
    """Orientations touched by the per-status part: all in mode 1, else the current one."""
    if mode == 1:
        return (0, 1, 2)
    return (status - 1,) if mode in (2, 3) and status in (1, 2, 3) else ()


def expect_zone() -> Iterator[Case]:
    for value, (info, mode, status, recall, track, mount) in enumerate(states(), 0x20):
        here = spread(mode, status)
        shared = (0, 1, 2) if mode == 3 else here
        params = num(*((AREA[i], 0xB) for i in shared), *((ZONE[i], value) for i in here))
        if recall == 2:
            params |= num(*((TRACK[i], track) for i in shared))
        yield Case((value,), info, {}, [(0x16, params)], {}, mount=mount)


def expect_coord() -> Iterator[Case]:
    for value, (info, mode, status, _recall, _track, mount) in enumerate(states((1,)), 0x20):
        params = num(*((ZONE[i], value) for i in spread(mode, status)))
        yield Case((value,), info, {}, [(0x16, params)], {}, mount=mount)


def expect_spot() -> Iterator[Case]:
    for index, (info, mode, status, recall, track, mount) in enumerate(states()):
        size, x, y, kind = 0x20 + index, 1234 + 7 * index, 567 + 13 * index, index % 3
        pattern, hdmi, item = ((0, 0, 0), (1, 0, 1), (5, 4, 1), (1, 4, 0), (2, 4, 1))[index % 5]
        info = info | {VIEW_PATTERN: pattern, HDMI_STATE: hdmi}
        column = (x + 5) // 10
        if pattern in (1, 5) and not (hdmi == 4 and item == 1):
            column = 640 - column
        here = spread(mode, status)
        shared = (0, 1, 2) if mode == 3 else here
        params: Params = {POINT[i]: (column, (y + 5) // 10) for i in here}
        if recall == 2:
            area = 0xC if kind == 1 else 4
            params |= num(*((AREA[i], area) for i in shared), *((SPOT[i], size) for i in shared),
                          *((TRACK[i], track) for i in shared))
        writes = {}
        for i in here:
            writes |= {POINT_ITEMS[i][0]: struct.pack("<H", x), POINT_ITEMS[i][1]: struct.pack("<H", y)}
        yield Case((size, x, y, kind), info, {HDMI_ITEM: bytes([item])},
                   [(0x16, params)] if mode else [], writes, mount=mount)


def expect_local() -> Iterator[Case]:
    for value, (info, mode, status, recall, track, mount) in enumerate(states(), 0x20):
        here = spread(mode, status)
        shared = (0, 1, 2) if mode == 3 else here
        params = num(*((LOCAL[i], value) for i in here))
        if recall == 2:
            params |= num(*((PHASE_ON[i], 1) for i in shared), *((PHASE_TRACK[i], track) for i in shared))
        writes = {item: bytes([value]) for i in here for item in LOCAL_ITEMS[i]}
        if track == 1:
            writes |= {PHASE_ITEMS[i]: b"\x03" for i in shared}
        yield Case((value,), info, {}, [(0x16, params)] if mode else [], writes, mount=mount)


def expect_zone_reset() -> Iterator[Case]:
    steps = ((0x18, 0x155, 0x318, 0x316, 0x16), (0x18, 0x5D0, 0x5E2, 0x5E0, 0x16),
             (0x18, 0x5F1, 0x603, 0x601, 0x16), (0xD8, 0x56A, 0x57C, 0x57A, 0xBB),
             (0xD8, 0x58B, 0x59D, 0x59B, 0xBB), (0xD8, 0x5AC, 0x5BE, 0x5BC, 0xBB))

    def one(settings: list[tuple[int, int]]) -> Case:
        info: Info = {}
        requests = []
        for (group, area, kind, out, event), (area_now, kind_now) in zip(steps, settings):
            info |= {(0x00B, group, area): area_now, (0x00B, group, kind): kind_now}
            if area_now == 0xB and kind_now not in (1, 2, 5):
                requests.append((event, num((out, ZONE_RESET.get(kind_now, 1)))))
        return Case((), info, {}, requests, {})

    for kind in range(12):
        yield one([(0xB, kind)] * 6)
    for only in range(6):
        yield one([(0xB if i == only else 4, 6) for i in range(6)])
        yield one([(0xB, 1 if i == only else 8) for i in range(6)])


def expect_recall() -> Iterator[Case]:
    for value in (0, 1, 7, 0xA5A5, 0xFFFFFFFF):
        yield Case((value,), {}, {}, [(0xBC, num((0x5CB, value)))], {})


def expect_reset(flag: int, columns: tuple[int, int], params: tuple[int, int, int, int, int]
                 ) -> Callable[[], Iterator[Case]]:
    sources = (0x010717CB, 0x010718FC, 0x01071902, 0x0107190D)

    def cases() -> Iterator[Case]:
        views = ((0, 0, 0), (1, 0, 0), (5, 0, 1), (1, 4, 1), (5, 4, 0), (2, 4, 1))
        for index, (pattern, hdmi, item) in enumerate(views):
            x, y = 3204 + 11 * index, 1801 + 7 * index
            column = (x + 5) // 10
            if pattern in (1, 5) and not (hdmi == 4 and item == 1):
                column = 640 - column
            values = [0x11 * (k + 1) + index for k in range(4)]
            items = {key: bytes([value]) for key, value in zip(sources, values)}
            items |= {0x0107193C: struct.pack("<H", x), 0x0107193D: struct.pack("<H", y),
                      HDMI_ITEM: bytes([item])}
            out = num(*zip(params[:4], values)) | {params[4]: (column, (y + 5) // 10)}
            writes = {flag: b"\0", columns[0]: struct.pack("<H", x), columns[1]: struct.pack("<H", y)}
            yield Case((), {VIEW_PATTERN: pattern, HDMI_STATE: hdmi}, items, [(0xBB, out)], writes)
    return cases


def expect_phase_reset(flag: int, params: tuple[int, int, int, int]) -> Callable[[], Iterator[Case]]:
    sources = (0x01071908, 0x010718FD, 0x01071905, 0x01071912)

    def cases() -> Iterator[Case]:
        for values in ((0x11, 0x22, 0x33, 0x44), (0, 1, 2, 3), (0xFF, 0xFE, 0xFD, 0xFC)):
            yield Case((), {}, {key: bytes([value]) for key, value in zip(sources, values)},
                       [(0xBB, num(*zip(params, values)))], {flag: b"\0"})
    return cases


def expect_reset_all() -> Iterator[Case]:
    """One request with the parameters of all six single resets; it clears all six flags."""
    flags = {key: b"\0" for key in range(0x0107196B, 0x01071971)}
    spots = {0x010717CB: (0x568, 0x589, 0x5AA), 0x01071908: (0x577, 0x598, 0x5B9),
             0x010718FC: (0x583, 0x5A4, 0x5C5), 0x010718FD: (0x586, 0x5A7, 0x5C8),
             0x01071902: (0x580, 0x5A1, 0x5C2), 0x01071905: (0x571, 0x592, 0x5B3),
             0x01071912: (0x574, 0x595, 0x5B6), 0x0107190D: (0x57A, 0x59B, 0x5BC)}
    for index, (pattern, hdmi, item) in enumerate(((0, 0, 0), (1, 0, 0), (5, 0, 1), (1, 4, 1), (2, 4, 1))):
        x, y = 3204 + 11 * index, 1801 + 7 * index
        column = (x + 5) // 10
        if pattern in (1, 5) and not (hdmi == 4 and item == 1):
            column = 640 - column
        items = {key: bytes([0x11 * (k + 1) + index]) for k, key in enumerate(spots)}
        out = {param: (items[key][0],) for key, params in spots.items() for param in params}
        out |= dict.fromkeys((0x56E, 0x58F, 0x5B0), (column, (y + 5) // 10))
        items |= {0x0107193C: struct.pack("<H", x), 0x0107193D: struct.pack("<H", y), HDMI_ITEM: bytes([item])}
        writes = flags | {key + i: struct.pack("<H", (x, y)[i]) for key in (0x010718F2, 0x010718F4, 0x010718F6)
                          for i in (0, 1)}
        yield Case((), {VIEW_PATTERN: pattern, HDMI_STATE: hdmi}, items, [(0xBB, out)], writes)


def expect_mode() -> Iterator[Case]:
    for value in (0, 1, 2, 3, 0x5A):
        yield Case((), {MODE: value, (0x00B, 0xDC, 0x700): 9}, {}, [], {}, value)
    yield Case((), {(0x00B, 0xDC, 0x700): 9}, {}, [], {}, 1)


def expect_cycle() -> Iterator[Case]:
    for item, feature in product((0, 1, 2, 0xFF), (0, 1, 2)):
        yield Case((), {}, {0x01071B81: bytes([item])}, [], {}, int(item == 1 and feature == 1),
                   feature=feature)


EXPORTS: tuple[Export, ...] = (
    Export("29setParamsForContrastAfZonePosEi", 0x35F568, 20, 0x28, 0x31063C, expect_zone),
    Export("18setCoordForZonePosEi", 0x35F57C, 20, 0x2C, 0x30B3D4, expect_coord),
    Export("33setParamsForContrastAfFlexSpotPosEiiii", 0x35F590, 40, 0x30, 0x310020, expect_spot),
    Export("28setParamsForresetZoneAreaPosEv", 0x35F5E8, 16, 0x3C, 0x3137A8, expect_zone_reset),
    Export("26setRecallRegisteredAfFrameEi", 0x35F656, 22, 0x98, 0x30B784, expect_recall),
    Export("31setParamsForPhaseAfGPMALocalNumEh", 0x35F67E, 22, 0x9C, 0x30F7DC, expect_local),
    Export("25executeResetForHorizontalEv", 0x35F6A4, 16, 0x64, 0x30D004,
           expect_reset(0x0107196B, (0x010718F2, 0x010718F3), (0x568, 0x583, 0x580, 0x57A, 0x56E))),
    Export("25executeResetForVertical90Ev", 0x35F6B4, 16, 0x68, 0x30CE40,
           expect_reset(0x0107196D, (0x010718F6, 0x010718F7), (0x589, 0x5A4, 0x5A1, 0x59B, 0x58F))),
    Export("26executeResetForVertical270Ev", 0x35F6C4, 16, 0x6C, 0x30CC7C,
           expect_reset(0x0107196C, (0x010718F4, 0x010718F5), (0x5AA, 0x5C5, 0x5C2, 0x5BC, 0x5B0))),
    Export("30executeResetForPhaseHorizontalEv", 0x35F6D4, 16, 0x7C, 0x30B698,
           expect_phase_reset(0x0107196E, (0x577, 0x586, 0x571, 0x574))),
    Export("30executeResetForPhaseVertical90Ev", 0x35F6E4, 18, 0x80, 0x30B5AC,
           expect_phase_reset(0x01071970, (0x598, 0x5A7, 0x592, 0x595))),
    Export("31executeResetForPhaseVertical270Ev", 0x35F6F6, 18, 0x84, 0x30B4C0,
           expect_phase_reset(0x0107196F, (0x5B9, 0x5C8, 0x5B3, 0x5B6))),
    Export("22isAFAreaCyclesupportedEv", 0x35F92E, 16, 0x54, 0x30E990, expect_cycle),
    Export("35getCurrentOrientationAFPointSettingEv", 0x35F4B4, 16, 0x0C, 0x30C9A0, expect_mode, MENU_SHARD,
           uses_backup=False),
    Export("26doResetRegisteredAfSettingEv", 0x35F694, 16, 0x60, 0x30D490, expect_reset_all, MENU_SHARD),
)


def pinned_kernel_inputs() -> dict[str, str]:
    from tools.research import libmpr_original_backup as backup
    from tools.research import libmpr_original_logger_kernel as stock

    names = ("vmlinux.bin", "osal_uipc.ko", "osal_ulogio.ko")
    return {name: stock.PINS[name] for name in names} | {
        "backup.ko": backup.BACKUP_SHA256, "CX62600_UC2.bin": backup.DEFAULT_PRESET_SHA256}


class BackupMachine(base.UpdaterMachine):
    """The E3700002 process with its ioctls served by the stock kernel modules."""

    def __init__(self, fw_dev_dir: Path) -> None:
        self.ram: list[tuple[int, int, Any]] = []
        self.kernel: Any = None
        self.replies: list[tuple[int, int]] = []
        super().__init__(fw_dev_dir)
        self._connect(fw_dev_dir)

    def map_ram(self, start: int, size: int) -> None:
        """Back process memory with host pages that the kernel instance can map as well."""
        pages = create_string_buffer(size)
        self.ram.append((start, size, pages))
        self.uc.mem_map_ptr(start, size, self.u.UC_PROT_ALL, addressof(pages))

    def _connect(self, fw_dev_dir: Path) -> None:
        from tools.research import libmpr_original_backup as backup
        from tools.research import libmpr_original_logger_kernel as stock
        from tools.research.decode_kernel_kallsyms import decode

        preset = (fw_dev_dir.parents[1] / backup.PRESET_REL).read_bytes()
        if hashlib.sha256(preset).hexdigest() != backup.DEFAULT_PRESET_SHA256:
            raise ReplayError("the packaged backup preset differs from its pin")
        kernel = stock.KernelLogger(fw_dev_dir)
        leaves = {s["name"]: s["address"] for s in decode(kernel.image)["symbols"] if s["name"] in KERNEL_LEAVES}
        if len(leaves) != len(KERNEL_LEAVES):
            raise ReplayError("the stock kernel leaf set differs")
        kernel.symbols.update(leaves)
        backup.BackupBridge.initialize_backup(SimpleNamespace(kernel=kernel), preset)
        self.preset_span = (backup.PRESET, len(preset))
        self.layout = backup.BK4PresetState(preset, backup.DEFAULT_PRESET_SHA256)  # item offsets
        kernel.cpu.mem_protect(backup.PRESET, (len(preset) + 0xFFF) & ~0xFFF, stock.RW)
        for start, size, pages in self.ram:
            if start < base.TLS:
                kernel.cpu.mem_map_ptr(start, size, stock.RW, addressof(pages))
        self.uc.mem_map_ptr(stock.USER_POOL, stock.POOL_SIZE, stock.RW, addressof(kernel.pool_pages))
        self.uc.mem_write(OSAL_FD_SLOT, struct.pack("<I", OSAL_FD))
        self.kernel, self.stock, self.backup = kernel, stock, backup
        self.kernel_spans = ((stock.POOL, stock.POOL_SIZE), (stock.FALLBACK_POOL, 0x20000), self.preset_span,
                             (stock.FIXTURE, 0x10000), (stock.UIPC_BASE, 0x20000), (backup.MODULE_BASE, 0x20000))

    def snapshot(self) -> Any:
        state = super().snapshot()
        if self.kernel is None:
            return state
        return state, [(start, self.kernel.read(start, size)) for start, size in self.kernel_spans]

    def restore(self, state: Any) -> None:
        if self.kernel is not None:
            state, kernel = state
            for start, data in kernel:
                self.kernel.cpu.mem_write(start, data)
        super().restore(state)

    def _on_interrupt(self, uc: Any, number: int, data: Any) -> None:
        a = self.a
        fd, command, argument = (uc.reg_read(r) for r in (a.UC_ARM_REG_R0, a.UC_ARM_REG_R1, a.UC_ARM_REG_R2))
        if self.kernel is None or number != 2 or uc.reg_read(a.UC_ARM_REG_R7) != 54 or fd != OSAL_FD:
            super()._on_interrupt(uc, number, data)
            return
        queue, content = struct.unpack("<2I", uc.mem_read(argument, 8))
        if queue != self.backup.QUEUE or command not in self.backup.COMMANDS:
            self.stop = f"ioctl 0x{command:x} on queue 0x{queue:x}"
            uc.emu_stop()
            return
        try:
            result = self.kernel.ioctl(command, argument)["r0"]
        except self.stock.ReplayBoundary as error:
            self.stop = f"kernel: {error.receipt.get('reason')}"
            uc.emu_stop()
            return
        if command == self.backup.SYNC_MSG:
            message = struct.unpack("<I", uc.mem_read(content, 4))[0]
            self.replies.append(struct.unpack("<Ii", uc.mem_read(message, 8)))
        uc.reg_write(a.UC_ARM_REG_R0, result)

    def bring_up(self) -> None:
        self.bring_up_event_manager()
        self.must(self.exports["_ZN9CmnMRUtil11getInstanceEv"])
        self.must(self.exports["_ZN19CmnViewBigModelUtil11getInstanceEv"])
        # libObj.so 0x843CD8 stores the EventManager at +0x10 of this object. The rest stays zero.
        manager = self.alloc(0x100)
        self.uc.mem_write(manager + 0x10, bytes(self.uc.mem_read(self.exports["g_pEvtMgr"], 4)))
        self.uc.mem_write(VIEW_MANAGER_POINTER, struct.pack("<I", manager))

    def words(self, address: int, count: int) -> tuple[int, ...]:
        return struct.unpack(f"<{count}I", self.uc.mem_read(address, 4 * count))

    def params(self, plist: int) -> Params:
        """Read a ParamList: a vector of {vtable, type, id, sequence, value...}."""
        first, last = self.words(self.words(plist, 1)[0], 2)
        found: Params = {}
        for slot in range(first, last, 4):
            _vtable, kind, param, _sequence, one, two = self.words(self.words(slot, 1)[0], 6)
            if kind not in (1, 3) or param in found:
                raise ReplayError(f"unexpected parameter 0x{param:x} of type {kind}")
            found[param] = (one,) if kind == 1 else (one, two)
        return found

    def store_all(self, info: Info) -> None:
        grouped: dict[tuple[int, int], dict[int, int]] = {}
        for (model, group, param), value in info.items():
            grouped.setdefault((model, group), {})[param] = value
        for (model, group), values in grouped.items():
            self.store_model_info(group, values, model)

    def write_item(self, key: int, value: bytes) -> None:
        """Set one backup item through libObj.so's own BackupManager."""
        source = self.alloc(16)
        self.uc.mem_write(source, value)
        if self.must(self.exports["_ZN13BackupManager10Bkup_WriteEiPKv"], key, source) & 0x80000000:
            raise ReplayError(f"backup item 0x{key:08x} refused the test value")

    def preset(self) -> bytes:
        return self.kernel.read(*self.preset_span)


def observe(machine: BackupMachine, state: Any, features: dict[int, int], info: Info, items: dict[int, bytes],
            writes: Iterable[tuple[int, int]], call: Callable[[], tuple[str, int]]) -> dict[str, Any]:
    """Run one call from a clean state; return its requests, pushed events and backup changes.

    ``writes`` lists the (item, size) pairs that may change. Each starts as SEED bytes unless
    ``items`` sets it.
    """
    u, a, uc = machine.u, machine.a, machine.uc
    requests: list[tuple[int, Params]] = []
    names: list[str] = []
    pushed: list[Params] = []

    def on_request(*_: Any) -> None:
        name, event, plist = (uc.reg_read(r) for r in (a.UC_ARM_REG_R0, a.UC_ARM_REG_R1, a.UC_ARM_REG_R2))
        names.append(hashlib.sha256(bytes(uc.mem_read(name, 64)).split(b"\0")[0]).hexdigest())
        requests.append((event, machine.params(plist) if plist else {}))

    def on_push(*_: Any) -> None:
        pushed.append(machine.params(machine.words(uc.reg_read(a.UC_ARM_REG_R1) + 0xC, 1)[0]))

    machine.restore(state)
    for offset, value in features.items():
        uc.mem_write(machine.exports["_ZN14FeatureManager15TARGET_SETS_valE"] + offset, bytes([value]))
    machine.store_all(info)
    for key, size in writes:
        machine.write_item(key, bytes([SEED]) * size)
    for key, value in items.items():
        machine.write_item(key, value)
    before = machine.preset()
    machine.replies.clear()
    hooks = [
        uc.hook_add(u.UC_HOOK_CODE, handler, begin=machine.exports[name] & ~1, end=machine.exports[name] & ~1)
        for name, handler in (("_ZN13viewManagerIf19requestModelExecuteEPKcmP9ParamList", on_request),
                              ("_ZN12EventManager4pushEP5Eventb", on_push))]
    try:
        outcome, result = call()
    finally:
        for hook in hooks:
            uc.hook_del(hook)
    after = machine.preset()
    # Undo the expected writes in the result: anything left over is an unexpected change.
    rest = bytearray(after)
    written = {}
    for key, _size in writes:
        unit = machine.layout.search_id(key)
        span = slice(unit.data_offset, unit.data_offset + unit.size)
        written[key], rest[span] = after[span], before[span]
    return {
        "outcome": outcome, "result": result, "requests": requests, "names": names, "pushed": pushed,
        "writes": written, "other_backup_change": bytes(rest) != before,
        "backup_errors": [reply for reply in machine.replies if reply[1] < 0],
    }


def run_case(machine: BackupMachine, state: Any, export: Export, case: Case) -> dict[str, Any]:
    """Run one wrapper from a clean state and return everything it did."""
    u, a, uc = machine.u, machine.a, machine.uc
    start, target = VU_BASE + export.va, VU_BASE + export.target
    executed: set[int] = set()
    entries: list[tuple[int, int]] = []

    def on_target(*_: Any) -> None:
        this = uc.reg_read(a.UC_ARM_REG_R0)
        entries.append((this, machine.words(this, 1)[0]))

    hooks = [
        uc.hook_add(u.UC_HOOK_CODE, lambda _u, pc, size, _d: executed.update(range(pc, pc + size)),
                    begin=start, end=start + export.size - 1),
        uc.hook_add(u.UC_HOOK_CODE, on_target, begin=target, end=target),
    ]
    try:
        got = observe(machine, state, {base.MOUNT_BYTE: case.mount, FEATURE_FLAG: case.feature}, case.info,
                      case.items, [(key, len(value)) for key, value in case.writes.items()],
                      lambda: machine.call(start | 1, *case.args))
    finally:
        for hook in hooks:
            uc.hook_del(hook)
    for key, size in OVERREAD_ITEMS.items():
        if len(got["writes"].get(key, b"")) == size:
            got["writes"][key] = got["writes"][key][:1]
    return got | {
        "result": got["result"] if case.result is not None else None,
        "whole_body_ran": executed == set(range(start, start + export.size)),
        "dispatched": entries == [(VU_BASE + base.SINGLETON, VU_BASE + base.IMPL_VTABLE)],
    }


# The event adds 7 = model id, 8 = event id and 6 = 0. Both ids are -1: the table that resolves
# them by name is registered at run time by code this process does not run.
EVENT_PARAMS: Params = {7: (0xFFFFFFFF,), 8: (0xFFFFFFFF,), 6: (0,)}


def wanted(case: Case) -> dict[str, Any]:
    return {
        "outcome": "R", "result": case.result, "whole_body_ran": True, "dispatched": True,
        "requests": case.requests, "names": [MODEL_NAME_SHA256] * len(case.requests),
        "pushed": [params | EVENT_PARAMS for _event, params in case.requests],
        "writes": case.writes, "other_backup_change": False, "backup_errors": [],
    }


def describe(export: Export) -> dict[str, Any]:
    """Return the ledger row a passing replay of this export earns."""
    cases = list(export.cases())
    return {
        "symbol": CLASS + export.method, "vaddr": f"0x{export.va:08x}", "size": export.size,
        "vtable_slot": f"0x{export.slot:x}", "target": f"0x{export.target:08x}", "cases": len(cases),
        "uses_backup": export.uses_backup,
        "request_events": sorted({f"0x{event:x}" for case in cases for event, _ in case.requests}),
        "request_params": sorted({f"0x{p:x}" for case in cases for _, params in case.requests for p in params}),
        "partly_uninitialized_writes": sorted(
            {f"0x{key:08x}" for case in cases for key in case.writes if key in OVERREAD_ITEMS}),
        "backup_writes": sorted({f"0x{key:08x}" for case in cases for key in case.writes}),
    }


def document(ctors: dict[str, Any]) -> dict[str, Any]:
    rows = [describe(export) for export in EXPORTS]
    return {
        "schema": "viewunified2-orientation-af-requests/1",
        "evidence": EVIDENCE,
        "inputs": {name: digest for name, _part, _base, digest in base.LIBS} | pinned_kernel_inputs(),
        "init_array": ctors,
        "sony_functions_replaced": 0,
        "control_without_backup_service": CONTROL,
        "cases_passed": sum(row["cases"] for row in rows),
        "exports": rows,
    }


CONTROL = "svc:54 at libc-2.11.2.so+0x9b07c"


def replay(fw_dev_dir: Path) -> dict[str, Any]:
    """Replay every export; raise unless each case does exactly what is expected."""
    machine = BackupMachine(fw_dev_dir)
    machine.bring_up()
    state = machine.snapshot()
    for export in EXPORTS:
        if machine.words(VU_BASE + base.IMPL_VTABLE + export.slot, 1)[0] != (VU_BASE + export.target | 1):
            raise ReplayError(f"{export.method}: vtable slot does not hold the pinned target")
        for index, case in enumerate(export.cases()):
            got, want = run_case(machine, state, export, case), wanted(case)
            if got != want:
                diff = {key: (want[key], got[key]) for key in want if got[key] != want[key]}
                raise ReplayError(f"{export.method} case {index} {case.args}: (expected, got) {diff}")
        # Control: without the kernel service the same call must stop at its ioctl.
        first = next(export.cases())
        machine.restore(state)
        machine.store_all(first.info)
        kernel, machine.kernel = machine.kernel, None
        outcome, _ = machine.call(VU_BASE + export.va | 1, *first.args)
        machine.kernel = kernel
        if outcome != (CONTROL if export.uses_backup else "R"):
            raise ReplayError(f"{export.method}: control ended with {outcome}")
    return document(machine.ctors)


def check(map_dir: Path = MAP_DIR) -> int:
    """Verify, without firmware, that ledger, pins and shard agree. Return the export count."""
    raw = (map_dir / LEDGER_NAME).read_bytes()
    ledger = json.loads(raw)
    if raw != base.render(ledger):
        raise ReplayError("ledger is not in canonical form")
    if ledger != document(ledger["init_array"]):
        raise ReplayError("ledger differs from the pinned exports")
    credited = base.credits(map_dir, EVIDENCE, {export.shard for export in EXPORTS})
    if credited != {row["symbol"]: (row["vaddr"], row["size"], "SPEC_READY") for row in ledger["exports"]}:
        raise ReplayError("shard credits differ from the ledger")
    return len(credited)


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

        rendered = base.render(replay(resolve_fw_dev_dir(args.fw_dev)))
        if args.write:
            (MAP_DIR / LEDGER_NAME).write_bytes(rendered)
            for shard in sorted({e.shard for e in EXPORTS}):
                base.apply(MAP_DIR, frozenset(CLASS + e.method for e in EXPORTS), EVIDENCE, shard)
        elif rendered != (MAP_DIR / LEDGER_NAME).read_bytes():
            raise ReplayError("replay differs from the committed ledger")
    print(f"OK: {check()} exports, evidence {EVIDENCE}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
