# E3700021 - viewUnified2.so V2A: five display exports for HDMI output and icons replayed

Date: 2026-12-24

Offline Unicorn replay of packaged ILCE-6400 2.00 updater files. No camera, USB, network or live memory capture was
used. Five exports of viewUnified2.so move to `SPEC_READY`: 5 from `DECOMPILED`.

| Part | Before | After |
| --- | ---: | ---: |
| V2A | 98.69 % | 99.78 % |
| Exported C++ API | 99.47 % | 99.57 % |
| Overall viewUnified2.so | 98.00 % | 98.02 % |

## Inputs and command

The inputs are those of [E3700010](3700010-viewunified2-pas-widget-replay.md).

```
python -m tools.research.viewunified2_hdmi_mode_replay --evidence E3700021 --write    # replay, ledger, shard
python -m tools.research.viewunified2_hdmi_mode_replay --evidence E3700021 --replay   # replay, compare with ledger
python -m tools.research.viewunified2_hdmi_mode_replay --evidence E3700021 --check    # no firmware needed
```

Ledger: [`hdmi-mode-replay.json`](../viewunified2-map/hdmi-mode-replay.json). It lists every address, the case count, and the bytes of each
export that no case executed.

## Observed

### HDMI output next to the camera's own display

`CmnViewDisplayDeviceControl` decides which display is on. Three questions control the exports below: is the viewfinder in use
(`0x4098D8`, model value 0x12006007 = 4), is the output chosen (`0x409FD4`, backup item 0x1070B63 = 1), and is it active already
(`0x40A004`, backup item 0x1070A47 = 1 unless setting 0x170 forbids it).

- Each export first puts the three answers into a table choice with `0x2DC618` and hands the result to `0x409AC0`.
- `enterConcurrentHdmiMode(keep)` acts only if the output is chosen and not active. It leaves the viewfinder (`0x40AE08`) if that
  is in use, calls `0x40A0E8` unless `keep` is set, and then `0x40A098`.
- `enterConcurrentHdmiUsbMode()` does the same with `0x40A048` in place of `0x40A0E8`.
- `exitConcurrentHdmiMode()` acts if the output is chosen, active or not: viewfinder, `0x40A048`, `0x40A138`.

### Icons

`ACT_IconCautionSteady::forceDispState(on)` stores byte `+0x5ED` and calls `0x4E74BC`.
`ACT_IconPlaybackView::setForceDispState(on)` stores byte `+0x5E1` and calls `0x51DDD0`.

## Replay

- All widgets and objects come from their original constructors. No Sony function was replaced.
- 40 of 40 cases passed.
- The harness runs the listed steps one by one from the same state with the original routines, undoes them, and runs the
  export. The export must make the same calls in the same order with the same arguments. All writable library memory and
  the heap must match byte for byte, without the stack.
- The HDMI exports ran in all eight states of the three questions.
- As in E3700013, a call that the rule does not list fails the case.
- Three rules were made wrong on purpose (active output started again, `0x40A0E8` always called, viewfinder not left). All were
  rejected in the states where the change makes a difference.

## Assumptions and limits

- The rules cover how the exports use other routines, not what these routines do inside.
- The stand-ins of [E3700007](3700007-viewunified2-playback-icon-replay.md) apply. Nothing was drawn, and how this looks on the camera was not established.
- Widgets may register for backup messages. The number of threads that deliver such messages is normally given by the message
  driver at start-up; the harness gives 0, so no message arrives.
- Choice, state and viewfinder were set by the harness. No display and no HDMI device took part.
- The names of the two backup items are not known. Their meaning is read from the names of the exports.
- The limit of instructions for one call of the original backup.ko was raised from 2,000 to 200,000, because reading a large
  item takes longer.
