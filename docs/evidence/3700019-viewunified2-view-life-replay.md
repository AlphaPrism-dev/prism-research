# E3700019 - viewUnified2.so V1A: seven life-cycle exports of the camera screens replayed

Date: 2026-12-24

Offline Unicorn replay of packaged ILCE-6400 2.00 updater files. No camera, USB, network or live memory capture was
used. Seven exports of viewUnified2.so move to `SPEC_READY`: 7 from `DECOMPILED`.

| Part | Before | After |
| --- | ---: | ---: |
| V1A | 96.47 % | 97.92 % |
| Exported C++ API | 99.22 % | 99.37 % |
| Overall viewUnified2.so | 97.94 % | 97.98 % |

## Inputs and command

The inputs are those of [E3700010](3700010-viewunified2-pas-widget-replay.md).

```
python -m tools.research.viewunified2_view_life_replay --evidence E3700019 --write    # replay, ledger, shard
python -m tools.research.viewunified2_view_life_replay --evidence E3700019 --replay   # replay, compare with ledger
python -m tools.research.viewunified2_view_life_replay --evidence E3700019 --check    # no firmware needed
```

Ledger: [`view-life-replay.json`](../viewunified2-map/view-life-replay.json). It lists every address, the case count, and the bytes of each
export that no case executed.

## Observed

### Real screens without a camera

The classes of the camera's screens have constructors of their own in viewUnified2.so. A search over their method tables
built 27 of them, among them still and movie recording, playback and the menus. The cases use four: `ViewRoot` (`0x22E974`),
`ViewSinglePb4K` (`0x2B8BEC`), `ViewIRShooting` (`0x5D83FC`) and `ViewBeautyEffect` (`0x1583AC`).

### The exports of `ViewBaseProduct`

- `ProductInitialize(answer)` prepares a screen: it clears word `+0x13C`, calls virtual function `0xD8`,
  `UserAttachUpdateLayoutMode`, and passes the answer of virtual function `0x148` to `0x2F1BB0`. The time code display is switched
  off with `SetTcubDisplayForceOff(1)`, unless caution 0xE7E is shown, `0x41180C` answers yes, or the user feedback caution is on.
  `UserUpdateTopSurfaceLCDInfo` comes last.
- `ProductTerminate()` clears `+0x13C`, gives the automatic power-off (`SetAPOStatus`, `SetDispAPOStatus` with 0xFF) back, and calls
  `0x2F1C34`, virtual function `0xE4` and `0x2F1BB0` with 0xFF.
- `SetNFCStatus()` asks virtual function `0x138` and passes 0 or 1 on to `0x2CA69C` with the number of its surface; any other answer
  becomes 2.
- `SetDispHighlight(on)` calls `0x3F5670` with the number of the surface.
- `ProductEntry()` and `ProductExit()` call virtual functions `0xF8` and `0xFC`. `ProductInitializeCaution()` calls `0xCC` and `0x124`.

## Replay

- All widgets and objects come from their original constructors. No Sony function was replaced.
- 40 of 40 cases passed.
- The harness runs the listed steps one by one from the same state with the original routines, undoes them, and runs the
  export. The export must make the same calls in the same order with the same arguments. All writable library memory and
  the heap must match byte for byte, without the stack.
- Each export ran on all four screens, `ProductInitialize` also with cautions 0xE7E and 0xA45 set.
- As in E3700013, a call that the rule does not list fails the case.
- Three rules were made wrong on purpose (order at the end, display always off, NFC answer replaced). All were rejected.

## Assumptions and limits

- The rules cover how the exports use other routines, not what these routines do inside.
- The stand-ins of [E3700007](3700007-viewunified2-playback-icon-replay.md) apply. Nothing was drawn, and how this looks on the camera was not established.
- The input service was built with its original constructor `libObj+0x3D0708` and registered as `0x3D3D38` does it. The second
  half of that routine was not run, because it opens the drivers of buttons and dials.
- Not run: caution 0xE7E on the screen, and an NFC answer other than 0 and 1.
- No event loop ran. The life-cycle calls were made one by one.
