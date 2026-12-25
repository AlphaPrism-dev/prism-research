"""Replay ViewBaseProduct and exposure value exports of the ILCE-6400 2.00 viewUnified2.so.

Python: a batch for the existing Unicorn harness in ``libobj_widget_replay``, with the method of
``viewunified2_icon_update_replay`` and the services of ``viewunified2_playback_service_replay``. The rule for
each export is its list of steps. The export must make the same calls, no others, and leave the same
memory. What a called routine does inside is not a claim.
"""

from __future__ import annotations

from collections.abc import Iterator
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
INPUT_SERVICE = 0x3D0708  # its constructor in libObj.so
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
)


def main(argv: list[str] | None = None) -> int:
    return first.main(argv, BATCHES, __doc__.splitlines()[0])


if __name__ == "__main__":
    raise SystemExit(main())
