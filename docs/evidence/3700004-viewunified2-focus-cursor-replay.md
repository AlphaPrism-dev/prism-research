# E3700004 - viewUnified2.so V1A: twenty CmnFocusPos cursor moves replayed

Date: 2026-12-23

Offline Unicorn replay of packaged ILCE-6400 2.00 updater files. No camera, USB, network or live
memory capture was used. Twenty `CmnFocusPos` exports of shard V1A move
`DECOMPILED -> SPEC_READY`. V1A moves from 91.06 % to 95.22 %. Overall `viewUnified2.so` maturity,
together with the two V1C exports of
[E3700003](3700003-viewunified2-orientation-af-setters-and-resets-replay.md), moves from 97.51 % to
97.61 %.

## Inputs and command

The inputs are those of E3700003.

```
python -m tools.research.viewunified2_focus_cursor_replay --write    # replay, ledger, shard
python -m tools.research.viewunified2_focus_cursor_replay --replay   # replay, compare with ledger
python -m tools.research.viewunified2_focus_cursor_replay --check    # no firmware needed
```

Ledger: [`focus-cursor-replay.json`](../viewunified2-map/focus-cursor-replay.json).

## Observed

Every export takes a signed char and a `ViewBaseProduct*`. It first counts the selectable cells
(`0x307FEC`).

| Grid export | Address | Slot | Zone export | Address | Zone step |
| --- | --- | --- | --- | --- | --- |
| `moveCursorDownLeft` | `0x308124` | `+0x24` | `moveCursorSemiWideSpiralAntiClockwise` | `0x3082DC` | `0x2FAEBA` |
| `moveCursorDownRight` | `0x308150` | `+0x20` | `moveCursorSemiWideSpiralClockwise` | `0x3082FA` | `0x2FAF40` |
| `moveCursorUpLeft` | `0x30817C` | `+0x1C` | `moveCursorSemiWideLeftDown` | `0x308318` | `0x2FAFC6` |
| `moveCursorUpRight` | `0x3081A8` | `+0x18` | `moveCursorSemiWideRightDown` | `0x308336` | `0x2FB040` |
| `moveCursorSpiralAntiClockwise` | `0x3081D4` | `+0x2C` | `moveCursorSemiWideUpLeft` | `0x308354` | `0x2FB0B8` |
| `moveCursorSpiralClockwise` | `0x308200` | `+0x28` | `moveCursorSemiWideUpRight` | `0x308372` | `0x2FB134` |
| `moveCursorDown` | `0x30822C` | `+0x10` | `moveCursorSemiWideDown` | `0x308390` | `0x2FB1AE` |
| `moveCursorUp` | `0x308258` | `+0x14` | `moveCursorSemiWideUp` | `0x3083AE` | `0x2FB246` |
| `moveCursorRight` | `0x308284` | `+0xC` | `moveCursorSemiWideRight` | `0x3083CC` | `0x2FADEC` |
| `moveCursorLeft` | `0x3082B0` | `+0x8` | `moveCursorSemiWideLeft` | `0x3083EA` | `0x2FAD88` |

### Selectable cells

Areas are numbered 1 to 323, row by row, on a grid of 19 rows and 17 columns. The center is area
162. The selectable cells form a rectangle around the center. Its size depends on a ratio in
percent: model `0x00B`, info 7, parameter `0x112` when `TARGET_SETS_val+0x95` is 1, else `0x402`. A
missing ratio counts as -100. Variant A is parameter `0x3EE` of info `0x94` being 1. Variant B is
parameter `0x4BF` of info `0xB9` being 1.

| Variant A | Variant B | Highest ratio: rows x columns |
| ---: | ---: | --- |
| 0 | 1 | 104: 19 x 17, 144: 15 x 15, 174: 11 x 13, 214: 9 x 11, 264: 7 x 9, 304: 5 x 7 |
| 0 | 0 | 104: 17 x 13, 144: 15 x 13, 174: 11 x 13, 214: 9 x 11, 264: 7 x 9, 304: 5 x 7 |
| 1 | 1 | 104: 13 x 15, 114: 11 x 13, 134: 9 x 11, 174: 7 x 9, 204: 5 x 7 |
| 1 | 0 | 104: 13 x 13, 114: 11 x 13, 134: 9 x 11, 174: 7 x 9, 204: 5 x 7 |

Above the last ratio only the center is selectable.

This is one of several layout families. It applies when parameter `0x560` of info `0xD4` is 1,
parameter `0x113` of model `0x0F3` info 4 is 0, backup item `0x01070B50` is 0 and the signed char
argument is not 2. All cases pass 1 for that argument. The other families were not replayed.

### Grid moves

The export creates one of two objects (vtable `0x8E59C0` for several cells, `0x8E6608` for the
center only), makes one virtual call and deletes the object. The current area comes from backup item
`0x01070004`.

- **Center only.** Every move goes to area 162. If that is already the current area, the export
  returns 0 and changes nothing.
- **Down, Up, Right, Left.** Move to the first selectable cell within four steps. If there is none,
  the move tries one or two cells to the side of the straight path, toward the rectangle in most
  cases. The exact rules are `_step_vertical` and `_step_horizontal` in the tool. If nothing fits,
  the area stays the same.
- **Diagonals.** Try (1,1), (1,2), (2,2), (2,3), (3,2), (3,3) as (rows, columns) and take the first
  selectable cell.
- **Spirals.** Despite the name, these take the next (clockwise) or previous selectable area number,
  with wrap-around. An area that is not selectable leads to the first or last one.
- **Bad area.** Outside 1 to 323, the directional and diagonal moves go to 162.

Each move sends request `0x16` with `0x153` = the current value of info `0xDA` parameter `0x622`
(-1 if absent) and `0x156` = the new area. It stores the area in `0x01070004` and returns 1. This
also happens when the area did not change. A null product pointer returns 0 and does nothing.

### Zone moves

With 35 selectable cells or fewer, nothing happens. Otherwise the current zone is info `0xDA`
parameter `0x629` (1 if absent), and the export sends request `0x16` with `0x153` = 8 and `0x42C` =
the next zone. A zone outside 1 to 15 leads to zone 1. In `a/b` entries, b applies when more than
143 cells are selectable. These exports return no defined value.

| Direction | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 | 11 | 12 | 13 | 14 | 15 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `Left` | 4 | 8 | 1 | 4 | 7 | 5 | 7 | 8 | 2 | 12 | 14 | 12 | 10 | 14 | 11 |
| `Right` | 3 | 9 | 3 | 1 | 6 | 6 | 5 | 2 | 9 | 13 | 15 | 10 | 13 | 11 | 15 |
| `SpiralAntiClockwise` | 4 | 8 | 1 | 9 | 7 | 5 | 3 | 6/13 | 2 | 12 | 14 | 15 | 10 | 6 | 11 |
| `SpiralClockwise` | 3 | 9 | 7 | 1 | 6 | 8/14 | 5 | 2 | 4 | 13 | 15 | 10 | 8 | 11 | 12 |
| `LeftDown` | 7 | 4 | 5 | 4 | 5/14 | 6/11 | 7 | 8 | 1 | 8 | 11 | 12 | 2 | 14 | 15 |
| `RightDown` | 6 | 3 | 3 | 5 | 5/15 | 6 | 7/11 | 1 | 9 | 9 | 11 | 2 | 13 | 14 | 15 |
| `UpLeft` | 8 | 2/12 | 2 | 4 | 4 | 1 | 7 | 8 | 9/10 | 10 | 7 | 12 | 13 | 14 | 5 |
| `UpRight` | 9 | 2/13 | 3 | 2 | 3 | 6 | 1 | 8/10 | 9 | 10 | 6 | 12 | 13 | 5 | 15 |
| `Down` | 5 | 1 | 6 | 7 | 5/11 | 6/15 | 7/14 | 4 | 3 | 2 | 11 | 8 | 9 | 14 | 15 |
| `Up` | 2 | 2/10 | 9 | 8 | 1 | 3 | 4 | 8/12 | 9/13 | 10 | 5 | 12 | 13 | 7 | 6 |

If `TARGET_SETS_val+0x13C` is 1, both kinds of move also write -1 to backup items `0x0107088A` and
`0x0107088B` and send request 2, without parameters, to model `0x125`.

## Replay

- The process is that of E3700003: original libraries, stock `osal_uipc.ko` and `backup.ko`, and a
  private copy of the packaged preset. The floating-point unit is switched on, as the camera's
  kernel does for user processes.
- 1,135 of 1,135 cases passed: 745 grid moves and 390 zone moves. The grid cases use both ends of
  every ratio range, and starts at the center, the edges and corners of the rectangle, just outside
  it, the grid corners and bad areas. The zone cases use zones 0 to 16 and an absent zone, each with
  143 and with 323 cells.
- Each case compares the grid object, the return value, every request, the pushed event and a byte
  diff of the whole preset.
- The expected results come from the rules above, not from the layout tables in the firmware. The
  first run exposed one transcription error in the tool: variants (0,0) and (0,1) were swapped. It
  was corrected from the lookup table at `0x3FDE00`.

## Assumptions and limits

- The limits of E3700003 apply: requests were followed up to `EventManager::push`, the ids of
  request `0x16` are -1 because the run-time name table is empty, and the harness builds the object
  behind the `ViewManager` pointer.
- One value that is read but not used in this layout family (info `0x0E`, parameter `0x215`) belongs
  to a model given by name. It was stored under id -1 for the same reason.
- `CmnModelAndTreeId::isModeMR` returned 0 throughout. The branch that uses item `0x01070831` instead
  of `0x01070004` was not replayed.
- The zone wrappers skip the move if the object's step pointer is null. The constructor always sets
  it, so this branch was not run.
- Only viewUnified2.so was examined. Where an area or zone lies on the sensor or screen was not
  established.
