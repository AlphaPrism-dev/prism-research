"""Replay time counter, ISO and focus position exports of the ILCE-6400 2.00 viewUnified2.so.

Python: a batch for the existing Unicorn harness in ``libobj_widget_replay``, with the method of
``viewunified2_icon_update_replay``. The rule for each export is its list of steps. The harness runs
the steps one by one with the original routines, and the export must make the same calls and leave the
same memory. What a called routine does inside is not a claim of these records.
"""

from __future__ import annotations

import struct
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

if __package__ in (None, ""):
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tools.research import libobj_widget_replay as first
from tools.research import viewunified2_icon_update_replay as icons
from tools.research.libobj_widget_replay import Case, Export, ReplayError, UiMachine, nothing
from tools.research.viewunified2_icon_update_replay import (
    KIND, ONE, SHOOT, TWO, FILE_KIND, FRAME, FRAME_RECORD, RECORD_A, RECORD_B, SYNC, Info, Recorder, Steps, field,
    put_and_call, record, symbol, sync_cases)

MAP_DIR = icons.MAP_DIR
SHARDS = {"V2B": "V2B_movie_rec_hlg_audio.json", "V2C": "V2C_still_drive_wb_iso.json",
          "V2D": "V2D_focus_af_magnify.json", "V9R": "V9R_residue.json"}
VU = icons.VU
Widgets = dict[str, int]
Rule = Callable[..., Steps]
Prepare = Callable[[Any, Widgets], None]

COUNTER, FOCUS, MAGNIFIER, ISO = "PAS_TcUbCombo", "CmnViewFocus", "CmnViewFocusMagnificationCoordinateMgr", "CmnViewIsoDataMgr"
FORMAT, NUMBERS, FRAMES, SHOW = 0x31BC, 0x1E4, 0x1E0, 0x57566C  # fields of the time counter; its redraw routine
WRITE_BACKUP = "_ZN21CmnViewModelIfWrapper11backupWriteEiPKv"
REQUEST = "_ZN21CmnViewModelIfWrapper19requestModelExecuteEPKcmP9ParamList"
PROCESS_DATA, FIND_SETTING, ACTUAL_ISO, NO_ISO = 0x158350, 0x439088, 0x1B, 0xBC
AF_WINDOW, WINDOW, SETTING = 0x43A424, "CmnWrpAfWindow", "CmnViewProcessDataElementNormal"
CAMERA, FOCUS_KEY, KEY_TABLE = 0x667129, 0x6688B4, 0x9446A0 + 0x83D4  # model names; GOT entry of the settings that 0x19DDD8 reads


class CompleteMachine(icons.IconMachine):
    """Also rejects a call that the rule does not list. Alone, such a call shows only if it changes memory."""

    silent = frozenset(("malloc", "free", "_Znwj", "_ZdlPv", "snprintf"))  # memory shows them; or they make an argument

    def call(self, entry: int, *args: int) -> tuple[str, int]:
        if self.expected is None:
            return super().call(entry, *args)
        _watch, size, wanted = self.expected
        begin, listed = entry & ~1, {row[0] for row in wanted}
        listed |= {address & ~1 for address, name in self.stubs.items() if name in self.silent}
        listed |= {self.exports[name] & ~1 for name in self.silent if name in self.exports}
        inside, leaving, unlisted = False, False, []

        def block(uc: Any, address: int, _size: int, _data: Any) -> None:
            nonlocal inside, leaving
            if begin <= address < begin + size:
                inside, leaving = True, False
                return
            leaving, inside = leaving or inside, False
            code = bytes(uc.mem_read(address, 4)) if leaving and address != first.base.SENTINEL else b""
            if code and code[:2] != b"\x78\x47" and code[2:] != b"\x8f\xe2":  # not a part of an import stub
                leaving = False
                if address not in listed:
                    unlisted.append(self.where(address))

        hook = self.uc.hook_add(self.u.UC_HOOK_BLOCK, block)
        self.uc.ctl_flush_tb()  # code translated before the hook existed would not report its blocks
        outcome = super().call(entry, *args)
        self.uc.hook_del(hook)
        if unlisted:
            raise ReplayError(f"{self.where(entry)} also called {unlisted}")
        return outcome


# --- steps -----------------------------------------------------------------------------------
# format: how many numbers it has, where their text slots start, and the text of number i
def two_digits(i: int) -> str:
    return f"{i:02d}"


COUNTERS: dict[int, tuple[int, int, Callable[[int], str]]] = {
    0: (24, 0x1E8, two_digits), 1: (60, 0x368, two_digits), 2: (60, 0x368, two_digits), 3: (30, 0xD68, two_digits),
    4: (25, 0xF48, two_digits), 5: (6, 0x10D8, lambda i: f"{4 * i:02d}"), 6: (256, 0x1138, lambda i: f"{i:02X}"),
    7: (10, 0x2138, str), 8: (100, 0x728, str)}


def counter_steps(kind: int) -> Steps:
    """Give every number of a time code part its text, then draw. An unknown format counts as 4."""
    def steps(r: Recorder, widget: int) -> None:
        count, slots, text = COUNTERS.get(kind, COUNTERS[4])
        r.word(FORMAT, kind)
        r.word(NUMBERS, count)
        from_one = count == 60 and r.machine.uc.mem_read(widget + FRAMES, 1)[0]
        for i in range(count):
            shown = str(i + 1) if from_one else text(i)
            r.call("_ZN16VariantInfoArray9addVarStrEPcS0_", widget + slots + 0x10 * i, b"v1\0",
                   shown.encode().ljust(2 if count == 10 else 3, b"\0"))  # the whole text buffer
        r.call(SHOW, widget)

    return steps


def iso_steps() -> Steps:
    """Copy the ISO value in use to backup item 0x1071BE3, if there is one."""
    def steps(r: Recorder, _manager: int) -> None:
        found, value = r.out(r.call(PROCESS_DATA), 0xC, ACTUAL_ISO, start=NO_ISO)
        if found:
            r.call(WRITE_BACKUP, 0x1071BE3, struct.pack("<I", value))

    return steps


def pos_x_steps() -> Steps:
    return lambda r, w: r.call(0x353A76, w, r.call(0x353258, w))


def pos_y_steps() -> Steps:
    return lambda r, w: r.call(0x353ADE, w)


def coordinate_steps(x: int, y: int) -> Steps:
    """Send a focus point to the camera model, unless a custom setting is being recalled."""
    def steps(r: Recorder, focus: int) -> None:
        if r.call("_ZN29CmnViewModelWrpCameraCustomMR11isRecallingEv"):
            return
        r.call("_ZN12CmnViewFocus22doConvertCoordOsdtoYuvEPiS0_", focus, struct.pack("<I", x), struct.pack("<I", y))
        r.call(0x35F5B8, r.machine.get(r.room(1)), r.machine.get(r.room(2)))
        if r.call(0x19DDD8) == 1:
            r.call(WRITE_BACKUP, 0x107088A, b"\xff\xff")
            r.call(WRITE_BACKUP, 0x107088B, b"\xff\xff")
            r.call(REQUEST, VU + FOCUS_KEY, 2, 0)

    return steps


def window_steps(slot: int) -> Rule:
    """Hand the call to the one AF window object that fits the camera."""
    return lambda *args: lambda r, _w: r.slot(r.call(AF_WINDOW), slot, *args)


def invalid_steps() -> Steps:
    """Read the value of a setting and ask the setting whether that value is invalid. Without a value: no."""
    def steps(r: Recorder, item: int) -> int:
        known, value = r.out(item, 0x14)
        return r.slot(item, 0x4C, value) if known else 0

    return steps


# --- cases -----------------------------------------------------------------------------------
def cases_of(name: str, size: int, watch: int, rule: Rule, arguments: tuple[tuple[int, ...], ...],
             states: tuple[Prepare, ...], static: bool = False) -> Callable[[], Iterator[Case]]:
    def cases() -> Iterator[Case]:
        for state in states:
            for args in arguments:
                yield Case(state, lambda m, w, a=args: a if static else (w[name], *a),
                           lambda m, w, a=args: icons.by_steps(m, w[name], size, watch, rule(*a), None))

    return cases


def export(shard: str, name: str, method: str, va: int, size: int, watch: int, rule: Rule,
           arguments: tuple[tuple[int, ...], ...], states: tuple[Prepare, ...] = (nothing,), not_run: str = "",
           static: bool = False) -> Export:
    cases = cases_of(name, size, watch, rule, arguments, states, static)
    return Export(shard, symbol(name, method), va, size, cases, not_run)


# class, export address, size, sync byte, routine, models, answer of a model that shows the icon
SYNC_ICONS: dict[str, tuple[int, int, int, int, tuple[int, ...], Info]] = {
    "ACT_IconMovieFormat": (0x4A1328, 48, 0x1D8, 0x4A1138, TWO, {FILE_KIND: {KIND: 2}}),
    "ACT_MovieQuality": (0x514834, 48, 0x5DC, 0x514470, TWO,
                         {FILE_KIND: {KIND: 2}, SHOOT: {RECORD_B: record(w88=0x01000000)}, FRAME: {FRAME_RECORD: record()}}),
    "ACT_IsoSensitivityPlay": (0x4EA180, 32, 0xB54, 0x4E9DAC, ONE,
                               {SHOOT: {RECORD_A: record(), RECORD_B: record(w80=1, w84=100)}}),
}
SWITCH = (0, 1)


def sync_export(shard: str, name: str) -> Export:
    va, size, flag, routine, names, answer = SYNC_ICONS[name]
    return Export(shard, symbol(name, SYNC), va, size, sync_cases(name, size, flag, routine, names, answer))


def from_one(m: Any, w: Widgets) -> None:
    m.uc.mem_write(w[COUNTER] + FRAMES, b"\x01")


def setting(value: int) -> Prepare:
    """The setting that decides whether the flexible spot is reset as well."""
    return lambda m, _w: m.uc.mem_write(m.get(VU + KEY_TABLE) + 0x13C, bytes((value,)))


def sensitivity(value: int) -> Prepare:
    return lambda m, _w: m.store(VU + CAMERA, {0x48: {0x1F4: value, 0x1F5: value, 0x1F6: value}})


def recalling(m: Any, w: Widgets) -> None:
    setting(1)(m, w)
    m.store(VU + CAMERA, {0xE0: {0x8BE: 1}})


def moved(*args: int) -> Prepare:
    return lambda m, w: void(m.run(symbol(MAGNIFIER, "6setPosEii"), w[MAGNIFIER], *args))


def void(_value: Any) -> None:
    pass


def setting_cases() -> Iterator[Case]:
    for number in SETTINGS:
        yield from cases_of(f"setting {number}", 44, 0, invalid_steps, ((),), (nothing,))()


SETTINGS = 1, 3, 4, 11, 14  # of the updater's own table: valid, three times invalid and without a value (11)
AREAS = tuple((area,) for area in (0, 1, 2, 5, 0xFFFFFFFF))
POINTS = ((0, 0), (320, 240), (639, 479), (100, 300))
COUNTER_EXPORTS: tuple[Export, ...] = (
    sync_export("V2B", "ACT_IconMovieFormat"),
    sync_export("V2B", "ACT_MovieQuality"),
    export("V2B", COUNTER, "14setTimeCounterE14WGT_TimeFormat", 0x575888, 504, NUMBERS, counter_steps,
           tuple((kind,) for kind in (*range(10), 0xFFFFFFFF)), (nothing, from_one)),
)
ISO_EXPORTS: tuple[Export, ...] = (
    sync_export("V2C", "ACT_IsoSensitivityPlay"),
    field("V2C", "ACT_ISOSensitivity", "16WidgetUpdateSyncEb", 0x5592E2, 20, 0x177C, SWITCH,
          put_and_call("byte", 0x177C, 0x5591E0)),
    export("V2C", ISO, "23updateIsoActValToBackupEv", 0x2C6B14, 56, 0, iso_steps, ((),),
           (nothing, *(sensitivity(value) for value in (0, 100, 6400, 25600))), "the case without a value"),
)
FOCUS_EXPORTS: tuple[Export, ...] = (
    field("V2D", "ACT_BarFocus_MF", "16widgetUpdateSyncEv", 0x521A98, 12, 0, SWITCH, put_and_call("", 0, 0x521420)),
    export("V2D", MAGNIFIER, "7getPosXEv", 0x353AC8, 22, 0, pos_x_steps, ((),), (nothing, moved(100, 50), moved(500, 400))),
    export("V2D", MAGNIFIER, "7getPosYEv", 0x353B30, 12, 0, pos_y_steps, ((),), (nothing, moved(100, 50), moved(500, 400))),
    export("V2D", FOCUS, "31requestCoordinatesForFlexAndExpEii", 0x2D1618, 120, 0, coordinate_steps, POINTS,
           (setting(0), setting(1), recalling)),
)
WINDOW_EXPORTS: tuple[Export, ...] = (
    export("V9R", WINDOW, "15getSelectedZoneEv", 0x43A548, 16, 0, window_steps(0x34), ((),), static=True),
    export("V9R", WINDOW, "12setLocalAreaEi", 0x43A658, 20, 0, window_steps(0x68), AREAS, static=True),
    export("V9R", WINDOW, "15setSemiWideAreaEi", 0x43A680, 20, 0, window_steps(0x70), AREAS, static=True),
    Export("V9R", symbol(SETTING, "21isCurrentValueInvalidEv"), 0x4479E8, 44, setting_cases),
)
CONSTRUCTORS = {"ACT_IconMovieFormat": 0x50A9D0, "ACT_MovieQuality": 0x4B0A40, "ACT_IsoSensitivityPlay": 0x4DF00C,
                "ACT_ISOSensitivity": 0x50D9F8, "ACT_BarFocus_MF": 0x5531F4, COUNTER: 0x574CCC}


def start_machine(fw_dev_dir: Path) -> tuple[UiMachine, Widgets, Any]:
    machine = CompleteMachine(fw_dev_dir)
    machine.bring_up_ui()
    machine.bring_up_thread_data(fw_dev_dir)
    machine.bring_up_resources()
    objects = {name: machine.alloc(icons.OBJECT_BYTES) for name in (*CONSTRUCTORS, "ViewBaseProduct", FOCUS, MAGNIFIER, ISO, WINDOW)}
    for name, address in CONSTRUCTORS.items():
        machine.must(VU + address | 1, objects[name], 0)
    machine.run(symbol("ViewBaseProduct", "C2EP11ViewManager"), objects["ViewBaseProduct"], 0)
    machine.run(symbol(FOCUS, "C1EP15ViewBaseProduct"), objects[FOCUS], objects["ViewBaseProduct"])
    machine.run(symbol(MAGNIFIER, "C1Eiii"), objects[MAGNIFIER], 0, 0, 0)
    table = machine.must(VU + PROCESS_DATA | 1)
    objects |= {f"setting {number}": machine.must(VU + FIND_SETTING | 1, table, number) for number in SETTINGS}
    return machine, objects, machine.snapshot()


BATCHES = (
    first.Batch("E3700013", "time-counter-replay.json", COUNTER_EXPORTS, ("ACT_IconMovieFormat", "ACT_MovieQuality", COUNTER),
                start_machine, MAP_DIR, SHARDS, "viewunified2-widget-replay-v1", icons.STAND_INS),
    first.Batch("E3700014", "iso-value-replay.json", ISO_EXPORTS, ("ACT_IsoSensitivityPlay", "ACT_ISOSensitivity"),
                start_machine, MAP_DIR, SHARDS, "viewunified2-widget-replay-v1", icons.STAND_INS),
    first.Batch("E3700015", "focus-position-replay.json", FOCUS_EXPORTS, ("ACT_BarFocus_MF", FOCUS, MAGNIFIER),
                start_machine, MAP_DIR, SHARDS, "viewunified2-widget-replay-v1", icons.STAND_INS),
    first.Batch("E3700016", "af-window-replay.json", WINDOW_EXPORTS, (SETTING,),
                start_machine, MAP_DIR, SHARDS, "viewunified2-widget-replay-v1", icons.STAND_INS),
)


def main(argv: list[str] | None = None) -> int:
    return first.main(argv, BATCHES, __doc__.splitlines()[0])


if __name__ == "__main__":
    raise SystemExit(main())
