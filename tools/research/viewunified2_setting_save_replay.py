"""Replay three exports of the ILCE-6400 2.00 viewUnified2.so: saving a set of settings, remote helper, exposure icon.

Python: a batch for the existing Unicorn harness in ``libobj_widget_replay``, with the method of
``viewunified2_icon_update_replay`` and the services of ``viewunified2_hdmi_mode_replay``. The rule for each
export is its list of steps. The export must make the same calls, no others, and leave the same memory.
What a called routine does inside is not a claim.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

if __package__ in (None, ""):
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tools.research import libobj_widget_replay as first
from tools.research import viewunified2_hdmi_mode_replay as displays
from tools.research import viewunified2_icon_update_replay as icons
from tools.research import viewunified2_orientation_replay as base
from tools.research import viewunified2_orientation_requests as requests
from tools.research.libobj_widget_replay import Export, UiMachine, nothing
from tools.research.viewunified2_icon_update_replay import Recorder, Steps, symbol
from tools.research.viewunified2_value_update_replay import Prepare, Rule, Widgets, cases_of

MAP_DIR = icons.MAP_DIR
SHARDS = {"V9R": "V9R_residue.json"}
VU = icons.VU
SAVER, REMOTE, EXPOSURE, DATA = "CmnViewMgrSetSave", "CmnViewRemoteUtil", "ACT_ExposureCompensation_Classic", "CmnViewMenuData"
OFFSET_TABLE = 0x9446A0
MISSING = "udif_km_debug", "__kmalloc"  # symbols of the kernel side that backup.ko wants for its change log
RETURN_TO_CALLER = bytes.fromhex("1eff2fe1")
MENU_BUDGET = 60_000_000  # instructions; a menu of 1,168 items needs more than the shared limit
SETTINGS, VALUES, LIVE = 0x2F8, 0x14C, 8  # number of settings; where the saver keeps them; mode "ask the camera"
NUMBERS = 0x3360, 0x5FA8  # offset table entries of the two lists of backup items
MENU, MORE, ITEMS = 0xAD0F84, 0xAD591C, 0x490  # menu of the remote helper
FILL = "12initMenuDataEP21CmnViewMenuItemStructP26CmnViewMenuItemInconstPartP22CmnViewMenuExclusiveIF"
CURRENT, BY_INDEX, HAS_ITEMS_GREYED = 0x08, 0x74, 0xA4  # virtual functions of the menu data
# Members of the remote helper in the order of their creation: offset, bytes, constructor.
MEMBERS: tuple[tuple[int, int, int | str], ...] = (
    (0x38, 8, 0x405AFC), (0x3C, 8, "WrapperSettingUtil"), (0x28, 0x28, "WrapperDriveMode"), (0x0C, 8, 0x3525D8),
    (0x10, 8, 0x429A08), (0x14, 8, "WrapperWhiteBalance"), (0x18, 8, "WrapperFocusMode"), (0x1C, 8, 0x3FB91C),
    (0x20, 8, 0x2DBD18), (0x24, 0xC, 0x305D44), (0x2C, 8, "WrapperIso"), (0x30, 8, 0x302364), (0x34, 8, 0x338AF0),
    (0x40, 8, 0x322A9C), (0x5C, 4, 0x3E9F68), (0x7C, 4, 0x354CC0), (0x64, 8, 0x43C9CC), (0x6C, 0x14, 0x2C4B9C),
    (0x74, 8, 0x2D72EC), (0x68, 8, 0x2D58E8), (0x70, 8, "WrapperSettingUtil"), (0x48, 8, 0x43CD04), (0x60, 8, 0x42A034),
    (0x50, 8, "WrapperFocusArea"), (0x54, 8, 0x305820), (0x44, 8, 0x2D79AC), (0x58, 8, 0x42A90C), (0x4C, 8, 0x3F4924),
    (0xD4, 0x50, DATA))
CLEARED = 0x38, 0x3C, 0x28, 0x0C, 0x10, 0x14, 0x18, 0x24, 0x2C, 0x30, 0x34, 0x40, 0x5C, 0x48, 0x4C, 0x60, 0x50, 0x54, 0x44, 0x58
LISTS = 0x80, 0x8C, 0x98, 0xA4, 0xB0, 0xBC
# Images of the exposure icon: offset of the picture and its number, for property 1 and for all others.
PICTURES = {True: ((0x1DF4, 0x205C1A4), (0x15EC, 0x205C6BE), (0x19F0, 0x205C6BF)),
            False: ((0x1DF4, 0x205C1A3), (0x2E04, 0x205C1A3), (0x3208, 0x205C1A3), (0x360C, 0x205C1A3), (0x3A10, 0x205C1A3),
                    (0x15EC, 0x205C1A5), (0x19F0, 0x205C1A6))}


# --- steps -----------------------------------------------------------------------------------
def save_steps(place: int, kind: int) -> Steps:
    """Write all settings of one of two lists to a memory place of the camera. Item number 0 marks a gap."""
    def steps(r: Recorder, w: int) -> None:
        get = r.machine.get
        turned = r.call(0x2E5C42, w)
        if place > 7 or kind > 1:
            return
        numbers = get(VU + OFFSET_TABLE + NUMBERS[kind])
        for i in range(SETTINGS):
            item, kept = get(numbers + 4 * i), w + VALUES + 4 * i
            if not item:
                continue
            if get(w + 4) == LIVE:
                value = r.call(0x2E5C58, w, i)
            else:
                if kind == 0 and place == 0 and turned:
                    r.call(0x2EC77C, i, kept)
                value = get(kept)
            r.call("_ZN13BackupManager23Bkup_Write_Setting_AttrEiiPKv", place, item, value.to_bytes(4, "little"))

    return steps


def remote_steps() -> Steps:
    """Create the helpers for each kind of setting, load a menu and make all its greyed-out items available."""
    def steps(r: Recorder, w: int) -> int:
        for offset in LISTS:
            r.call(0x230854, w + offset)
        r.byte(8, 0)
        for offset in CLEARED:
            r.word(offset, 0)
        for offset, size, constructor in MEMBERS:
            member = r.machine.alloc(size)
            r.call(symbol(constructor, "C1Ev") if isinstance(constructor, str) else constructor, member)
            r.word(offset, member)
        data = r.machine.get(w + 0xD4)
        r.word(0xC8, 0)
        r.call(symbol(DATA, FILL), data, VU + MENU, VU + MORE, 0)
        r.slot(data, CURRENT, w + 0xC8)
        r.byte(0xD8, 1)
        item = 0
        for i in range(ITEMS):
            item = r.out(data, BY_INDEX, i, start=item)[1]
            if item and r.slot(data, HAS_ITEMS_GREYED, item):
                r.call(symbol(DATA, "10setGreyOutEP21CmnViewMenuItemStructb"), data, item, 0)
        for offset in LISTS[:3]:
            r.call(0x23080A, w + offset)
        for offset in (0xCC, 0xD0, 0x78):
            r.word(offset, 0)
        return w

    return steps


def picture_steps(kind: int) -> Steps:
    """Property 1 chooses other pictures than all other numbers."""
    def steps(r: Recorder, w: int) -> None:
        for offset, image in PICTURES[kind == 1]:
            r.call(0x575C40, w + offset, image)
        r.call(0x5C6316, w + 0x5228, 0x207A001 if kind == 1 else 0x207A000)
        r.call(0x4A5238, w)
        if kind == 1:
            r.call(0x4A51CC, w)
        r.call(0x4A6830, w)

    return steps


# --- cases -----------------------------------------------------------------------------------
def export(name: str, method: str, va: int, size: int, watch: int, rule: Rule, arguments: tuple[tuple[int, ...], ...],
           states: tuple[Prepare, ...] = (nothing,)) -> Export:
    return Export("V9R", symbol(name, method), va, size, cases_of(name, size, watch, rule, arguments, states))


def keeping(mode: int, display: int = 0) -> Prepare:
    """The saver holds a different number for every setting. ``display``: a value of the display model."""
    def state(m: Any, w: Widgets) -> None:
        m.put(w[SAVER] + 4, mode)
        if display:
            m.store(VU + 0x668876, {0xF: {0x12006015: display}})
        for i in range(SETTINGS):
            m.put(w[SAVER] + VALUES + 4 * i, 0x100 + i)

    return state


SAVE_EXPORTS: tuple[Export, ...] = (
    export(SAVER, "8saveInfoEiNS_7ValtypeE", 0x2ECA2C, 212, 4, save_steps, ((0, 0), (1, 0), (7, 1), (8, 0), (0, 2)),
           (keeping(0), keeping(LIVE), keeping(0, 1), keeping(0, 5))),
    export(REMOTE, "C1Ev", 0x3310D8, 780, 0xD4, remote_steps, ((),)),
    export(EXPOSURE, "15UserSetPropertyEi", 0x4A6B30, 212, 0, picture_steps, ((0,), (1,), (2,))),
)


def drop_change_log(machine: Any) -> None:
    """backup.ko logs a change of some items. Give the debug level 0 and no memory for the record, so that it skips the log.

    Only the address of the memory routine counts as code, so a call of any other missing routine still stops the run.
    """
    kernel, unicorn, arm = machine.kernel, machine.u, machine.a
    level, memory = (next(at for at, name in kernel.unresolved.items() if name == wanted) for wanted in MISSING)
    if level & ~0xFFF != memory & ~0xFFF:
        raise base.ReplayError("the missing driver symbols are not in one page")
    kernel.cpu.mem_map(level & ~0xFFF, 0x1000, unicorn.UC_PROT_READ | unicorn.UC_PROT_EXEC)
    kernel.cpu.mem_write(memory, RETURN_TO_CALLER)
    kernel.code_ranges.append((memory, memory + 4))
    kernel.cpu.hook_add(unicorn.UC_HOOK_CODE, lambda cpu, *_rest: cpu.reg_write(arm.UC_ARM_REG_R0, 0), begin=memory, end=memory)


def start_machine(fw_dev_dir: Path) -> tuple[UiMachine, Widgets, Any]:
    leaves = requests.KERNEL_LEAVES
    requests.KERNEL_LEAVES = (*leaves, "strlen")  # backup.ko calls it for items that hold text
    try:
        machine, _objects, _state = displays.start_machine(fw_dev_dir)
    finally:
        requests.KERNEL_LEAVES = leaves
    drop_change_log(machine)
    objects = {name: machine.alloc(0x40000) for name in (SAVER, REMOTE, EXPOSURE)}
    machine.run(symbol(SAVER, "C1Ev"), objects[SAVER])
    machine.must(VU + 0x533A98 | 1, objects[EXPOSURE], 0)
    return machine, objects, machine.snapshot()


STAND_INS = (*displays.STAND_INS, "no change log of backup.ko")
BATCHES = (
    first.Batch("E3700024", "setting-save-replay.json", SAVE_EXPORTS, (SAVER, REMOTE, EXPOSURE), start_machine, MAP_DIR, SHARDS,
                "viewunified2-widget-replay-v1", STAND_INS),
)


def main(argv: list[str] | None = None) -> int:
    base.BUDGET = MENU_BUDGET
    return first.main(argv, BATCHES, __doc__.splitlines()[0])


if __name__ == "__main__":
    raise SystemExit(main())
