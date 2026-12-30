#!/usr/bin/env python3
"""E3700004: replay the twenty CmnFocusPos cursor moves of viewUnified2.so.

Ten ``moveCursor<Direction>`` exports pick a grid class from the current focus-area layout and
make one virtual call on it. Ten ``moveCursorSemiWide<Direction>`` exports step between fifteen
wide zones. Both end in ``CmnWrpAfWindow`` virtual calls that send a model request.

The replay reuses the E3700003 process, whose backup calls are answered by stock backup.ko.
Expected results come from ``LAYOUTS``, ``move`` and ``ZONES`` below, which restate the
disassembly. They do not read the layout tables in the firmware.

Python rather than Rust: it extends the Python E3700003 harness.

Inputs and setup: as for ``viewunified2_orientation_requests``.

    python -m tools.research.viewunified2_focus_cursor_replay --write   # replay, ledger, shard
    python -m tools.research.viewunified2_focus_cursor_replay --replay  # replay, compare ledger
    python -m tools.research.viewunified2_focus_cursor_replay --check   # offline check
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import struct
from typing import Any, Iterator, NamedTuple

from tools.research import viewunified2_orientation_replay as base
from tools.research import viewunified2_orientation_requests as requests
from tools.research.viewunified2_orientation_replay import MAP_DIR, VU_BASE, ReplayError

EVIDENCE = "E3700004"
LEDGER_NAME = "focus-cursor-replay.json"
SHARD_NAME = "V1A_elf_abi_viewbase.json"
CLASS = "_ZN11CmnFocusPos"
CONSTRUCTOR = CLASS + "C1Ev"
OTHER_MODEL_SHA256 = "ffb2a992c981c2f4ef9002925da0088c8cb422eac0ec9e57e55fd9c913ecaf6c"

AREA_ITEM = 0x01070004                    # current focus area, s16
CLEARED_ITEMS = (0x0107088A, 0x0107088B)  # set to -1 when CLEAR_FLAG is 1
MODE_ITEM = 0x01070B50                    # selects the layout family; 0 is the one replayed
CLEAR_FLAG, RATIO_FLAG = 0x13C, 0x095     # in FeatureManager::TARGET_SETS_val

# Model-info inputs (model, info, parameter).
ENABLED = (0x00B, 0xD4, 0x560)
WIDE_MODE = (0x0F3, 0x04, 0x113)
VARIANT_A = (0x00B, 0x94, 0x3EE)
VARIANT_B = (0x00B, 0xB9, 0x4BF)
RATIO = {1: (0x00B, 0x07, 0x112), 0: (0x00B, 0x07, 0x402)}   # by RATIO_FLAG
AREA_MODE = (0x00B, 0xDA, 0x622)
ZONE = (0x00B, 0xDA, 0x629)
# Read but unused in the replayed layout family. Its model is given by a name that needs the
# run-time name table, so here the lookup key is -1.
UNUSED = (0xFFFFFFFF, 0x0E, 0x215)

# An unrelated parameter keeps an info present when the one under test is absent.
FILLER: requests.Info = {(0x00B, 0x07, 0x700): 5, (0x00B, 0xDA, 0x700): 5}

ROWS, COLUMNS, CENTER = 19, 17, 162


class Layout(NamedTuple):
    """Selectable cells: a rectangle centered on row 9, column 8. One cell means center only."""
    rows: int
    columns: int

    def __contains__(self, cell: object) -> bool:
        row, column = cell  # type: ignore[misc]
        return abs(row - 9) <= self.rows // 2 and abs(column - 8) <= self.columns // 2

    @property
    def count(self) -> int:
        return self.rows * self.columns

    def areas(self) -> list[int]:
        return [r * COLUMNS + c + 1 for r in range(ROWS) for c in range(COLUMNS) if (r, c) in self]


SINGLE = Layout(1, 1)
# (variant A, variant B): (highest ratio in percent, layout); above the last one only SINGLE is left.
_LONG = ((174, Layout(11, 13)), (214, Layout(9, 11)), (264, Layout(7, 9)), (304, Layout(5, 7)))
_SHORT = ((114, Layout(11, 13)), (134, Layout(9, 11)), (174, Layout(7, 9)), (204, Layout(5, 7)))
LAYOUTS = {
    (0, 1): ((104, Layout(19, 17)), (144, Layout(15, 15))) + _LONG,
    (0, 0): ((104, Layout(17, 13)), (144, Layout(15, 13))) + _LONG,
    (1, 1): ((104, Layout(13, 15)),) + _SHORT,
    (1, 0): ((104, Layout(13, 13)),) + _SHORT,
}


def layout_for(variant: tuple[int, int], ratio: int | None) -> Layout:
    percent = -100 if ratio is None else int(ratio / 100.0 * 100.0)
    return next((layout for limit, layout in LAYOUTS[variant] if percent <= limit), SINGLE)


# Steps tried in order by the four diagonal moves, as (rows, columns).
DIAGONAL_STEPS = ((1, 1), (1, 2), (2, 2), (2, 3), (3, 2), (3, 3))
DIAGONALS = {"DownLeft": (1, -1), "DownRight": (1, 1), "UpLeft": (-1, -1), "UpRight": (-1, 1)}


def _step_vertical(layout: Layout, row: int, column: int, sign: int) -> tuple[int, int]:
    edge = 18 if sign > 0 else 0
    if row == edge:
        return row, column
    for distance in range(1, 5):
        if 0 <= row + sign * distance <= 18 and (row + sign * distance, column) in layout:
            return row + sign * distance, column
    # Nothing ahead: move one or two columns towards the center, and one row if that is outward.
    target = row + sign if (row - 9) * sign > 0 else row
    inward = (column < 8) - (column > 8)
    for distance in (1, 2) if inward else ():
        if (target, column + inward * distance) in layout:
            return target, column + inward * distance
    return row, column


def _step_horizontal(layout: Layout, row: int, column: int, sign: int) -> tuple[int, int]:
    edge = 16 if sign > 0 else 0
    if column == edge:
        return row, column
    for distance in range(1, 5):
        if 0 <= column + sign * distance <= 16 and (row, column + sign * distance) in layout:
            return row, column + sign * distance
    # Nothing ahead: try the neighboring row on one side, then the one on the other side.
    outward = column >= 8 if sign > 0 else column <= 8
    side = 0 if row == 9 else (1 if row < 9 else -1) * (1 if outward else -1)
    # Quirk: moving right from column 8 tries the same side twice.
    for shift in (side, side if sign > 0 and column == 8 else -side):
        for distance in (1, 2):
            if (row + shift, column + sign * distance) in layout:
                return row + shift, column + sign * distance
    return row, column


def move(direction: str, layout: Layout, area: int) -> int | None:
    """Return the new area, or None when the function changes nothing and returns 0."""
    if layout == SINGLE:
        return None if area == CENTER else CENTER
    if direction in ("SpiralClockwise", "SpiralAntiClockwise"):
        # Next or previous selectable cell in row order, with wrap-around.
        areas = layout.areas()
        if direction == "SpiralClockwise":
            return areas[(areas.index(area) + 1) % len(areas)] if area in areas else areas[0]
        return areas[areas.index(area) - 1] if area in areas else areas[-1]
    if not 1 <= area <= ROWS * COLUMNS:
        return CENTER
    row, column = divmod(area - 1, COLUMNS)
    if direction in DIAGONALS:
        down, right = DIAGONALS[direction]
        if 0 <= row + down < ROWS and 0 <= column + right < COLUMNS:
            for rows, columns in DIAGONAL_STEPS:
                if (row + down * rows, column + right * columns) in layout:
                    row, column = row + down * rows, column + right * columns
                    break
    elif direction in ("Down", "Up"):
        row, column = _step_vertical(layout, row, column, 1 if direction == "Down" else -1)
    else:
        row, column = _step_horizontal(layout, row, column, 1 if direction == "Right" else -1)
    return row * COLUMNS + column + 1


# Next zone for zones 1..15. A pair is (normal, extended); extended applies when more than 143
# cells are selectable and wide mode is on. A zone outside 1..15 always leads to zone 1.
ZONES: dict[str, tuple[int | tuple[int, int], ...]] = {
    "Left": (4, 8, 1, 4, 7, 5, 7, 8, 2, 12, 14, 12, 10, 14, 11),
    "Right": (3, 9, 3, 1, 6, 6, 5, 2, 9, 13, 15, 10, 13, 11, 15),
    "SpiralAntiClockwise": (4, 8, 1, 9, 7, 5, 3, (6, 13), 2, 12, 14, 15, 10, 6, 11),
    "SpiralClockwise": (3, 9, 7, 1, 6, (8, 14), 5, 2, 4, 13, 15, 10, 8, 11, 12),
    "LeftDown": (7, 4, 5, 4, (5, 14), (6, 11), 7, 8, 1, 8, 11, 12, 2, 14, 15),
    "RightDown": (6, 3, 3, 5, (5, 15), 6, (7, 11), 1, 9, 9, 11, 2, 13, 14, 15),
    "UpLeft": (8, (2, 12), 2, 4, 4, 1, 7, 8, (9, 10), 10, 7, 12, 13, 14, 5),
    "UpRight": (9, (2, 13), 3, 2, 3, 6, 1, (8, 10), 9, 10, 6, 12, 13, 5, 15),
    "Down": (5, 1, 6, 7, (5, 11), (6, 15), (7, 14), 4, 3, 2, 11, 8, 9, 14, 15),
    "Up": (2, (2, 10), 9, 8, 1, 3, 4, (8, 12), (9, 13), 10, 5, 12, 13, 7, 6),
}


class Export(NamedTuple):
    direction: str
    semi: bool
    va: int
    size: int
    target: int                      # virtual slot of the grid class, or address of the zone step

    @property
    def symbol(self) -> str:
        name = "moveCursor" + ("SemiWide" if self.semi else "") + self.direction
        return f"{CLASS}{len(name)}{name}EaP15ViewBaseProduct"


EXPORTS: tuple[Export, ...] = tuple(
    [Export(name, False, 0x308124 + 44 * i, 44, slot) for i, (name, slot) in enumerate((
        ("DownLeft", 0x24), ("DownRight", 0x20), ("UpLeft", 0x1C), ("UpRight", 0x18),
        ("SpiralAntiClockwise", 0x2C), ("SpiralClockwise", 0x28), ("Down", 0x10), ("Up", 0x14),
        ("Right", 0x0C), ("Left", 0x08)))]
    + [Export(name, True, 0x3082DC + 30 * i, 30, step) for i, (name, step) in enumerate((
        ("SpiralAntiClockwise", 0x2FAEBA), ("SpiralClockwise", 0x2FAF40), ("LeftDown", 0x2FAFC6),
        ("RightDown", 0x2FB040), ("UpLeft", 0x2FB0B8), ("UpRight", 0x2FB134), ("Down", 0x2FB1AE),
        ("Up", 0x2FB246), ("Right", 0x2FADEC), ("Left", 0x2FAD88)))])
GRID_VTABLES = {False: 0x8E59C0, True: 0x8E6608}   # several cells, single cell


class Case(NamedTuple):
    info: requests.Info
    features: dict[int, int]
    area: int                         # stored focus area
    product: bool                     # whether the ViewBaseProduct argument is non-null
    grid: bool | None                 # expected grid class (True: single), None: no virtual call
    result: int | None                # None: the export has no defined return value
    requests: list[tuple[int, requests.Params]]
    names: list[str]
    writes: dict[int, bytes]


def outcome(area_mode: int | None, params: requests.Params, clear: int
            ) -> tuple[list[tuple[int, requests.Params]], list[str], dict[int, bytes]]:
    """What both CmnWrpAfWindow setters do: one request, plus a reset when CLEAR_FLAG is 1."""
    sent, names, writes = [(0x16, params)], [requests.MODEL_NAME_SHA256], {}
    if clear == 1:
        sent.append((2, {}))
        names.append(OTHER_MODEL_SHA256)
        writes = {item: b"\xff\xff" for item in CLEARED_ITEMS}
    return sent, names, writes


def settings() -> list[tuple[tuple[int, int], int | None]]:
    """Every layout at both ends of its ratio range, plus an absent ratio."""
    found: list[tuple[tuple[int, int], int | None]] = [((0, 0), None)]
    for variant, limits in LAYOUTS.items():
        for limit, _layout in limits:
            found += [(variant, limit), (variant, limit + 1)]
    return found


def starts(layout: Layout) -> list[int]:
    """Center, the rectangle's corners and edges, cells just outside it, grid corners, bad areas."""
    top, left = 9 - layout.rows // 2, 8 - layout.columns // 2
    bottom, right = 18 - top, 16 - left
    lines = {(r, c) for r in (top - 2, top - 1, top, 9, bottom, bottom + 1, bottom + 2)
             for c in (left - 2, left - 1, left, 8, right, right + 1, right + 2)}
    cells = sorted((r, c) for r, c in lines if 0 <= r < ROWS and 0 <= c < COLUMNS)
    return [r * COLUMNS + c + 1 for r, c in cells] + [0, 324]


def path(direction: str, layout: Layout, area: int) -> tuple[Any, ...]:
    """Name the kind of move, so that cases can be chosen to cover every kind."""
    new = move(direction, layout, area)
    if new is None or not 1 <= area <= 323:
        return (layout == SINGLE, new)
    before, after = divmod(area - 1, COLUMNS), divmod(new - 1, COLUMNS)
    if "Spiral" in direction:
        return (layout == SINGLE, new - area in (-1, 0, 1), area in layout.areas())
    return (layout == SINGLE, after[0] - before[0], after[1] - before[1])


def grid_cases(export: Export) -> Iterator[Case]:
    seen: set[tuple[Any, ...]] = set()
    for index, (variant, ratio) in enumerate(settings()):
        # Vary where each layout starts, and add the first start that shows each new kind of move.
        layout = layout_for(variant, ratio)
        options = starts(layout)
        chosen = {options[(index * 7 + export.va) % len(options)]}
        for area in options:
            kind = path(export.direction, layout, area)
            if kind not in seen:
                seen.add(kind)
                chosen.add(area)
        for area in sorted(chosen):
            flag, clear = index % 2, int(index % 5 == 0)
            info = FILLER | {ENABLED: 1, WIDE_MODE: 0, VARIANT_A: variant[0], VARIANT_B: variant[1], UNUSED: index % 5}
            info[RATIO[1 - flag]] = 999                      # the parameter that must not be read
            if ratio is not None:
                info[RATIO[flag]] = ratio
            mode = None if index % 7 == 0 else index
            if mode is not None:
                info[AREA_MODE] = mode
            features = {RATIO_FLAG: flag, CLEAR_FLAG: clear}
            new = move(export.direction, layout, area)
            if new is None:
                yield Case(info, features, area, True, True, 0, [], [], {})
                continue
            params = requests.num((0x153, 0xFFFFFFFF if mode is None else mode), (0x156, new))
            sent, names, writes = outcome(mode, params, clear)
            yield Case(info, features, area, True, layout == SINGLE, 1, sent, names,
                       writes | {AREA_ITEM: struct.pack("<H", new)})
    yield Case(FILLER | {ENABLED: 1, WIDE_MODE: 0, UNUSED: 1, VARIANT_A: 0, VARIANT_B: 0, RATIO[1]: 104}, {CLEAR_FLAG: 1}, 100, False, None, 0, [], [], {})


def zone_cases(export: Export) -> Iterator[Case]:
    # 143 and 323 cells lie on either side of the extended-zone limit.
    for zone in (None, 0, *range(1, 17)):
        for ratio, extended in ((104, 1), (174, 0)):
            info = FILLER | {ENABLED: 1, WIDE_MODE: 0, VARIANT_A: 0, VARIANT_B: 1, RATIO[1]: ratio, UNUSED: 1}
            if zone is not None:
                info[ZONE] = zone
            step = ZONES[export.direction][zone - 1] if zone in range(1, 16) else 1
            if zone is None:
                step = ZONES[export.direction][0]            # an absent zone counts as zone 1
            new = step[extended] if isinstance(step, tuple) else step
            clear = int(zone == 3)
            sent, names, writes = outcome(8, requests.num((0x153, 8), (0x42C, new)), clear)
            yield Case(info, {RATIO_FLAG: 1, CLEAR_FLAG: clear}, 100, True, None, None, sent, names, writes)
    # 35 cells or fewer: nothing happens. 63 cells: the smallest layout that still steps.
    for ratio, moves in ((304, False), (305, False), (264, True)):
        info = FILLER | {ENABLED: 1, WIDE_MODE: 0, VARIANT_A: 0, VARIANT_B: 1, RATIO[1]: ratio, UNUSED: 1, ZONE: 1}
        step = ZONES[export.direction][0]
        sent, names, writes = outcome(8, requests.num((0x153, 8), (0x42C, step)), 0) if moves else ([], [], {})
        yield Case(info, {RATIO_FLAG: 1}, 100, True, None, None, sent, names, writes)


def cases(export: Export) -> Iterator[Case]:
    return zone_cases(export) if export.semi else grid_cases(export)


def run_case(machine: requests.BackupMachine, state: Any, export: Export, case: Case
             ) -> tuple[dict[str, Any], set[int]]:
    """Construct a CmnFocusPos, call the export once, and return what it did and what ran."""
    u, a, uc = machine.u, machine.a, machine.uc
    start = VU_BASE + export.va
    executed: set[int] = set()
    grids: list[bool] = []

    def call() -> tuple[str, int]:
        this, product = machine.alloc(16), machine.alloc(16)
        machine.must(machine.exports[CONSTRUCTOR], this)
        return machine.call(start | 1, this, 1, product if case.product else 0)

    def on_grid(_uc: Any, address: int, *_: Any) -> None:
        table = machine.words(uc.reg_read(a.UC_ARM_REG_R0), 1)[0]
        grids.append({VU_BASE + va: single for single, va in GRID_VTABLES.items()}[table])

    def step_target(single: bool) -> int:
        return machine.words(VU_BASE + GRID_VTABLES[single] + export.target, 1)[0] & ~1

    hooks = [uc.hook_add(u.UC_HOOK_CODE, lambda _u, pc, size, _d: executed.update(range(pc - start, pc - start + size)),
                         begin=start, end=start + export.size - 1)]
    if not export.semi:
        hooks += [uc.hook_add(u.UC_HOOK_CODE, on_grid, begin=step_target(single), end=step_target(single))
                  for single in GRID_VTABLES]
    items = {AREA_ITEM: struct.pack("<H", case.area), MODE_ITEM: b"\0"}
    try:
        got = requests.observe(machine, state, case.features, case.info, items,
                               [(key, len(value)) for key, value in case.writes.items()], call)
    finally:
        for hook in hooks:
            uc.hook_del(hook)
    got["grids"] = grids
    if case.result is None:
        got["result"] = None
    return got, executed


def wanted(case: Case) -> dict[str, Any]:
    return {
        "outcome": "R", "result": case.result, "grids": [] if case.grid is None else [case.grid],
        "requests": case.requests, "names": case.names,
        # The second request names its model by number, so both of its ids resolve.
        "pushed": [params | (requests.EVENT_PARAMS if event == 0x16
                             else {7: (0x125,), 8: (0x12125002,), 6: (0,)}) for event, params in case.requests],
        "writes": case.writes, "other_backup_change": False, "backup_errors": [],
    }


def describe(export: Export) -> dict[str, Any]:
    """Return the ledger row a passing replay of this export earns."""
    row = {"symbol": export.symbol, "vaddr": f"0x{export.va:08x}", "size": export.size,
           "cases": sum(1 for _ in cases(export))}
    if export.semi:
        return row | {"zone_step": f"0x{export.target:08x}", "next_zone": ZONES[export.direction]}
    return row | {"grid_slot": f"0x{export.target:x}"}


def document(ctors: dict[str, Any]) -> dict[str, Any]:
    rows = [describe(export) for export in EXPORTS]
    return {
        "schema": "viewunified2-focus-cursor-replay/1",
        "evidence": EVIDENCE,
        "inputs": {name: digest for name, _part, _base, digest in base.LIBS} | requests.pinned_kernel_inputs(),
        "init_array": ctors,
        "sony_functions_replaced": 0,
        "layouts": [{"variant_a": a, "variant_b": b,
                     "max_ratio_percent_rows_columns": [[limit, *layout] for limit, layout in limits]}
                    for (a, b), limits in LAYOUTS.items()],
        "cases_passed": sum(row["cases"] for row in rows),
        "exports": rows,
    }


def start_machine(fw_dev_dir: Path) -> tuple[requests.BackupMachine, Any]:
    """Return the E3700003 process, with its floating-point unit on, and a snapshot of it."""
    machine = requests.BackupMachine(fw_dev_dir)
    a, uc = machine.a, machine.uc
    # The camera's kernel enables VFP for user processes. Unicorn starts with it off.
    uc.reg_write(a.UC_ARM_REG_C1_C0_2, uc.reg_read(a.UC_ARM_REG_C1_C0_2) | 0xF << 20)
    uc.reg_write(a.UC_ARM_REG_FPEXC, 1 << 30)
    machine.bring_up()
    return machine, machine.snapshot()


def replay(fw_dev_dir: Path) -> dict[str, Any]:
    """Replay the exports; raise unless each case does exactly what is expected."""
    machine, state = start_machine(fw_dev_dir)
    for export in EXPORTS:
        covered: set[int] = set()
        for index, case in enumerate(cases(export)):
            got, executed = run_case(machine, state, export, case)
            covered |= executed
            want = wanted(case)
            if got != want:
                diff = {key: (want[key], got[key]) for key in want if got[key] != want[key]}
                raise ReplayError(f"{export.symbol} case {index} area {case.area} {case.info}: "
                                  f"(expected, got) {diff}")
        # The last two bytes of a zone wrapper return early for an object whose constructor did
        # not run. That case is not replayed.
        reachable = set(range(export.size - 2 if export.semi else export.size))
        if covered != reachable:
            raise ReplayError(f"{export.symbol}: bytes not executed {sorted(reachable - covered)}")
    return document(machine.ctors)


def check(map_dir: Path = MAP_DIR) -> int:
    """Verify, without firmware, that ledger, rules and shard agree. Return the export count."""
    raw = (map_dir / LEDGER_NAME).read_bytes()
    ledger = json.loads(raw)
    if raw != base.render(ledger):
        raise ReplayError("ledger is not in canonical form")
    if raw != base.render(document(ledger["init_array"])):
        raise ReplayError("ledger differs from the pinned exports")
    credited = base.credits(map_dir, EVIDENCE, (SHARD_NAME,))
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
            base.apply(MAP_DIR, frozenset(e.symbol for e in EXPORTS), EVIDENCE, SHARD_NAME)
        elif rendered != (MAP_DIR / LEDGER_NAME).read_bytes():
            raise ReplayError("replay differs from the committed ledger")
    print(f"OK: {check()} exports, evidence {EVIDENCE}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
