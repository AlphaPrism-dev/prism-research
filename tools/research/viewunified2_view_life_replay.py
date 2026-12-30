"""Replay ViewBaseProduct and exposure value exports of the ILCE-6400 2.00 viewUnified2.so.

Python: a batch for the existing Unicorn harness in ``libobj_widget_replay``, with the method of
``viewunified2_icon_update_replay`` and the services of ``viewunified2_playback_service_replay``. The rule for
each export is its list of steps. The export must make the same calls, no others, and leave the same
memory. What a called routine does inside is not a claim.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

if __package__ in (None, ""):
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tools.research import libobj_widget_replay as first
from tools.research import viewunified2_icon_update_replay as icons
from tools.research import viewunified2_playback_service_replay as services
from tools.research.libobj_widget_replay import Case, Export, UiMachine, nothing
from tools.research.viewunified2_icon_update_replay import Recorder, Steps, symbol
from tools.research.viewunified2_value_update_replay import Prepare, Rule, Widgets

MAP_DIR = icons.MAP_DIR
SHARDS = {"V1A": "V1A_elf_abi_viewbase.json"}
VU = icons.VU
VIEW, FLASH, SOUND, ISO, APERTURE = \
    "ViewBaseProduct", "WrapperFlashCompensation", "WrapperAudioRecordingLevel", "WrapperIso", "CmnFnWrapper"
SURFACE = 0x6C  # virtual function: the surface number of the view
CARD_WARNING = 0xE7E  # caution that keeps the time code display as it is
FAILED = 0xFFFFFFFF
INPUT_SERVICE = 0x3D0708  # its constructor in libObj.so
MODE, F64_LENS, STEPS, SPECIAL = 0x3EE1C0, 0x3FA6AC, 18, 5  # settings byte 0xC2; is f/6.4 the lens's smallest number?
NORMAL_ROW, F64_ROW, OTHER_ROW = 0x7F24, 0x9304, 0x4694  # offset table entries of three rows of f-numbers
ANSWER = "answer"  # room for a number that the view returns
# Original screens of the camera and their constructors: root, playback of 4K movies, infrared shooting, beauty effect
SCREENS = {"ViewRoot": 0x22E974, "ViewSinglePb4K": 0x2B8BEC, "ViewIRShooting": 0x5D83FC, "ViewBeautyEffect": 0x1583AC}
SCREEN_BYTES = 0x20000  # more than any of these screens uses


# --- steps -----------------------------------------------------------------------------------
def hand_to(*slots: int) -> Rule:
    """Call these virtual functions of the view."""
    def rule() -> Steps:
        def steps(r: Recorder, w: int) -> None:
            for slot in slots:
                r.slot(w, slot)

        return steps

    return rule


def void(_value: Any) -> None:
    pass


def show_highlight(on: int) -> Steps:
    return lambda r, w: void(r.call(0x3F5670, r.slot(w, SURFACE), on))


def begin_view(answer: int) -> Steps:
    """Prepare a view: layout, power display, time code display and the small display on top of the camera."""
    def steps(r: Recorder, w: int) -> None:
        r.word(0x13C, 0)
        r.slot(w, 0xD8, answer)
        r.call(symbol(VIEW, "26UserAttachUpdateLayoutModeEv"), w)
        r.call(0x2F1BB0, w, r.slot(w, 0x148))
        warned = r.call("_ZN12SvcCautionIF12IsCautionHitEt", 1) and \
            r.call("_ZN12SvcCautionIF13GetHitCautionEt", 1) == CARD_WARNING
        if not warned and not r.call(0x41180C) and \
                not r.call("_ZN27CmnForUseMultipleViewStatus28getUserFeedBackCautionStatusEv"):
            r.call(symbol(VIEW, "22SetTcubDisplayForceOffEi"), w, 1)
        r.call(symbol(VIEW, "27UserUpdateTopSurfaceLCDInfoEv"), w)

    return steps


def end_view() -> Steps:
    """Give back what the view claimed: automatic power-off, its display, and the power display."""
    def steps(r: Recorder, w: int) -> None:
        r.word(0x13C, 0)
        r.call(symbol(VIEW, "12SetAPOStatusEi"), w, 0xFF)
        r.call(symbol(VIEW, "16SetDispAPOStatusEi"), w, 0xFF)
        r.call(0x2F1C34, w)
        r.slot(w, 0xE4)
        r.call(0x2F1BB0, w, 0xFF)

    return steps


def set_nfc() -> Steps:
    """Ask the view about NFC and pass 0, 1 or, for every other answer, 2 on for its surface."""
    def steps(r: Recorder, w: int) -> None:
        wish = r.slot(w, 0x138, r.call(0x1582F4, w))
        r.call(0x2CA69C, r.slot(w, SURFACE), wish if wish in (0, 1) else 2)

    return steps


def read_setting(setting: int, use: Callable[[Recorder, int, int, int], bool]) -> Rule:
    """Read a camera setting into the caller's word. The result is -1 for a missing or unknown value."""
    def rule(view: int, answer: int) -> Steps:
        def steps(r: Recorder, w: int) -> int:
            r.machine.put(answer, 0)
            found, value = r.out(r.call(services.SETTINGS, view), 0x0C, setting)
            return 0 if found and use(r, w, value, answer) else FAILED

        return steps

    return rule


def store_level(r: Recorder, _w: int, value: int, answer: int) -> bool:
    r.machine.put(answer, value)
    return True


def flash_steps(r: Recorder, w: int, value: int, answer: int) -> bool:
    return bool(r.call(0x2D7858, w, value, answer))


def read_iso(_view: int, value: int, upper: int, lower: int, mode: int) -> Steps:
    """Read the ISO value and the two limits of the automatic mode, and turn those that exist into numbers."""
    def steps(r: Recorder, w: int) -> int:
        table = r.call(0x3F6030)
        r.call(0x3F7590, w, mode, bytes(b"\xff" * 4))
        r.slot(table, 0x1C, *(bytes(b"\xff" * 4) for _ in range(4)))
        chosen, _unused, high, low = (r.machine.get(r.room(i)) for i in range(1, 5))
        for number, answer in ((high, upper), (low, lower), (chosen, value)):
            if number != FAILED:
                r.call(0x3F70B0, w, number, answer)
        return 0

    return steps


def aperture_limits(r: Recorder, view: int) -> tuple[int, int, int]:
    """Current, smallest and largest f-number of the lens, times 100. The limits stay within f/1.8 and f/11."""
    r.slot(r.call(services.SETTINGS, view), 0x54, 0x155, None, None, None)
    now, low, high = (r.machine.get(r.room(i)) for i in range(2, 5))
    return now, low if signed(low) > 0xB3 else 0xB4, high if signed(high) <= 0x44C else 0x44C


def signed(value: int) -> int:
    return value - (value >> 31 << 32)


def f_numbers(name: int, r: Recorder) -> tuple[int, ...]:
    return r.machine.words(r.machine.get(VU + 0x9446A0 + name), STEPS)


def aperture_value(view: int) -> Steps:
    """The place of the current f-number in the row that fits the lens and mode, or -1."""
    def steps(r: Recorder, w: int) -> int:
        now, _low, _high = aperture_limits(r, view)
        for i in range(STEPS):
            if r.call(MODE) != SPECIAL:
                row = NORMAL_ROW
            else:
                if r.call(F64_LENS, w, view) and f_numbers(F64_ROW, r)[i] == now:
                    return i
                if r.call(F64_LENS, w, view):
                    continue
                row = OTHER_ROW
            if f_numbers(row, r)[i] == now:
                return i
        return FAILED

    return steps


def aperture_range(view: int, first_step: int, last_step: int, macro: int) -> Steps:
    """The places of both limits in the row, and whether the row for mode 5 was used."""
    def steps(r: Recorder, w: int) -> None:
        _now, low, high = aperture_limits(r, view)
        for limit, answer in ((low, first_step), (high, last_step)):
            for i in range(STEPS):
                special = r.call(MODE) == SPECIAL
                row = (F64_ROW if r.call(F64_LENS, w, view) else OTHER_ROW) if special else NORMAL_ROW
                if f_numbers(row, r)[i] == limit:
                    r.machine.put(answer, i)
                    r.machine.put(macro, int(special))
                    break

    return steps


# --- cases -----------------------------------------------------------------------------------
def known(w: Widgets, args: tuple[int | str, ...]) -> list[int]:
    """Arguments may name an object of the machine."""
    return [w[value] if isinstance(value, str) else value for value in args]


def export(method: str, va: int, size: int, watch: int, rule: Rule, arguments: tuple[tuple[Any, ...], ...],
           states: tuple[Prepare, ...] = (nothing,)) -> Export:
    """Run the export on each of the original screens."""
    def cases() -> Iterator[Case]:
        for screen in SCREENS:
            for state in states:
                for args in arguments:
                    yield Case(state, lambda m, w, n=screen, a=args: (w[n], *known(w, a)),
                               lambda m, w, n=screen, a=args: icons.by_steps(m, w[n], size, watch, rule(*known(w, a)), None))

    return Export("V1A", symbol(VIEW, method), va, size, cases)


def warned(message: int) -> Prepare:
    return lambda m, _w: void(m.run(services.CAUTION, message, 1, 1))


def value_export(name: str, method: str, va: int, size: int, rule: Rule, answers: int, *more: int,
                 states: tuple[Prepare, ...] = (nothing,), not_run: str = "") -> Export:
    """The export of a small helper: it gets a screen and pointers to its answers."""
    def cases() -> Iterator[Case]:
        for state in states:
            for last in more or (None,):
                def args(w: Widgets, last: int | None = last) -> list[int]:
                    places = [w[ANSWER] + 0x10 * i for i in range(answers)]
                    return [w["ViewRoot"], *places, *(() if last is None else (last,))]

                yield Case(state, lambda m, w, a=args: (w[name], *a(w)),
                           lambda m, w, a=args: icons.by_steps(m, w[name], size, 0, rule(*a(w)), None))

    return Export("V1A", symbol(name, method), va, size, cases, not_run)


def mode(number: int) -> Prepare:
    """The mode byte that these helpers look at."""
    return lambda m, _w: m.uc.mem_write(m.get(VU + 0x9446A0 + 0x83D4) + 0xC2, bytes((number,)))


def lens(now: int, low: int, high: int, mode_number: int = 0) -> Prepare:
    """What a lens reports: current, smallest and largest f-number, times 100."""
    def state(m: Any, w: Widgets) -> None:
        mode(mode_number)(m, w)
        m.store(VU + CAMERA, {0x34: {0x27E: True, 0x1B5: now, 0x1B6: low, 0x1B7: high, 0x2F0: 280, 0x2F1: 800}})

    return state


def flash(steps: int) -> Prepare:
    """The flash compensation that the flash reports."""
    def state(m: Any, _w: Widgets) -> None:
        m.store(VU + 0x667861, {0x2C: {0x1B3: 0, 0x1B0: steps & 0xFFFFFFFF}})
        m.store(VU + CAMERA, {0x51: {0x287: 2}})

    return state


def iso(*numbers: int) -> Prepare:
    """ISO value, the two limits of the automatic mode and one more number, in the camera model's own numbers."""
    return lambda m, _w: m.store(VU + CAMERA, {0x48: dict(zip((0x1F4, 0x1F5, 0x1F6, 0x428), numbers))})


CAMERA = 0x667129
LENSES = (mode(0), mode(SPECIAL), lens(560, 350, 1100), lens(570, 100, 2200), lens(560, 350, 800, SPECIAL),
          lens(640, 640, 800, SPECIAL), lens(570, 640, 800, SPECIAL))
VALUE_EXPORTS: tuple[Export, ...] = (
    value_export(FLASH, "20getFlashCompensationEP15ViewBaseProductPi", 0x2D7908, 70, read_setting(0x0B, flash_steps), 1,
                 states=(nothing, flash(-3), flash(0), flash(6))),
    value_export(SOUND, "22getAudioRecordingLevelEP15ViewBaseProductPi", 0x3FB358, 54, read_setting(0x40, store_level), 1),
    value_export(ISO, "9getIsoNewEP15ViewBaseProductPNS_11WRAPPER_ISOES3_S3_S2_", 0x3F7A7C, 138, read_iso, 3, 0, 1, 5, 0x72,
                 states=(nothing, iso(0, 0, 0, 0), iso(0, 12, 30, 0))),
    value_export(APERTURE, "16GetApertureValueEP15ViewBaseProduct", 0x3FA82C, 176, aperture_value, 0,
                 states=LENSES),
    value_export(APERTURE, "16GetApertureRangeEP15ViewBaseProductPiS2_S2_", 0x3FA71C, 272, aperture_range, 3,
                 states=LENSES),
)
BEGIN = nothing, warned(CARD_WARNING), warned(0xA45)
VIEW_EXPORTS: tuple[Export, ...] = (
    export("12ProductEntryEv", 0x2F1334, 14, 0, hand_to(0xF8), ((),)),
    export("11ProductExitEv", 0x2F1342, 14, 0, hand_to(0xFC), ((),)),
    export("24ProductInitializeCautionEv", 0x2F141C, 26, 0, hand_to(0xCC, 0x124), ((),)),
    export("16SetDispHighlightEb", 0x2F1660, 22, 0, show_highlight, ((0,), (1,))),
    export("17ProductInitializeEPi", 0x2F1FB2, 96, 0x13C, begin_view, ((ANSWER,),), BEGIN),
    export("16ProductTerminateEv", 0x2F1C94, 54, 0x13C, end_view, ((),)),
    export("12SetNFCStatusEv", 0x2F1E16, 58, 0, set_nfc, ((),)),
)


def bring_up_input(machine: Any, utilities: int) -> None:
    """Do what libObj.so 0x3D3D38 does before it opens the button and dial drivers: build the input service."""
    machine.put(utilities + 0x10, machine.get(services.OBJ + 0x13EF1C4))
    service = machine.must(machine.allocators["_Znwj"], 0x18)
    machine.must(services.OBJ + INPUT_SERVICE | 1, service, utilities)
    machine.put(service + 8, utilities)
    machine.put(machine.get(services.OBJ + 0x136A320 + 0x3588), service)
    machine.run("_ZN14UtilityManager6registEiP11UtilityBase", utilities, 5, service)


def start_machine(fw_dev_dir: Path) -> tuple[UiMachine, Widgets, Any]:
    machine, started, _state = services.start_machine(fw_dev_dir)
    bring_up_input(machine, started["UtilityManager"])
    objects = {name: machine.alloc(SCREEN_BYTES) for name in (*SCREENS, FLASH, SOUND, ISO, APERTURE)}
    objects[ANSWER] = machine.alloc(0x40)
    for name, constructor in SCREENS.items():
        machine.must(VU + constructor | 1, objects[name], machine.get(first.requests.VIEW_MANAGER_POINTER))
    return machine, objects, machine.snapshot()


BATCHES = (
    first.Batch("E3700019", "view-life-replay.json", VIEW_EXPORTS, tuple(SCREENS), start_machine, MAP_DIR, SHARDS,
                "viewunified2-widget-replay-v1", services.STAND_INS),
    first.Batch("E3700020", "exposure-value-replay.json", VALUE_EXPORTS, ("ViewRoot",), start_machine, MAP_DIR, SHARDS,
                "viewunified2-widget-replay-v1", services.STAND_INS),
)


def main(argv: list[str] | None = None) -> int:
    return first.main(argv, BATCHES, __doc__.splitlines()[0])


if __name__ == "__main__":
    raise SystemExit(main())
