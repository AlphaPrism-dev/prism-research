# E3700008 - viewUnified2.so V9R: eight WidgetUpdateSync icon exports replayed

Date: 2026-12-24

Offline Unicorn replay of packaged ILCE-6400 2.00 updater files. No camera, USB, network or live memory capture was
used. Eight exports of viewUnified2.so move to `SPEC_READY`: 8 from `DECOMPILED`.

| Part | Before | After |
| --- | ---: | ---: |
| V9R | 93.56 % | 93.58 % |
| Exported C++ API | 97.99 % | 98.16 % |
| Overall viewUnified2.so | 97.68 % | 97.71 % |

## Inputs and command

The inputs are those of [E3700007](3700007-viewunified2-playback-icon-replay.md).

```
python -m tools.research.viewunified2_icon_update_replay --evidence E3700008 --write    # replay, ledger, shard
python -m tools.research.viewunified2_icon_update_replay --evidence E3700008 --replay   # replay, compare with ledger
python -m tools.research.viewunified2_icon_update_replay --evidence E3700008 --check    # no firmware needed
```

Ledger: [`sync-icon-replay.json`](../viewunified2-map/sync-icon-replay.json). It lists every address, the case count, and the bytes of each
export that no case executed.

## Observed

Each export sets the icon's sync byte to 1, calls the icon's update routine with a model name, and sets
the byte to 0. With more than one model it stops at the first for which the routine returns nonzero.
In these routines the byte skips the model question `0xD22`, which can otherwise end the update early.

| Icon | Export | Sync byte | Routine | Models |
| --- | ---: | ---: | ---: | ---: |
| `ACT_IconPrintDpof` | `0x4A3CC8` | `+0x5E0` | `0x4A3B78` | 1 |
| `ACT_GPSinfo` | `0x4AD6E4` | `+0x10C1` | `0x4AD424` | 2 |
| `ACT_IconPanorama` | `0x4C68CC` | `+0x5E0` | `0x4C671C` | 3 |
| `ACT_IconPanoramaSizePlay` | `0x553EE8` | `+0x5DC` | `0x553C5C` | 3 |
| `ACT_AutoHDRPlay` | `0x4DB5FC` | `+0x1D8` | `0x4DB14C` | 1 |
| `ACT_DROPlay` | `0x51E960` | `+0x1D8` | `0x51E594` | 1 |
| `ACT_ExpCompensationPlay` | `0x52366C` | `+0x1D8` | `0x5232A0` | 1 |
| `ACT_AutoHDRErrorPlay` | `0x52C638` | `+0x1D8` | `0x52C504` | 1 |

The first model is the same for all eight. The two panorama icons share their second and third model.

## Replay

- All widgets and objects come from their original constructors. No Sony function was replaced.
- 144 of 144 cases passed.
- The harness runs the listed steps one by one from the same state with the original routines, undoes them, and runs the
  export. The export must make the same calls in the same order with the same arguments. All writable library memory and
  the heap must match byte for byte, without the stack.
- The cases cover no answering model, each model alone and all of them, for a hidden or shown icon and for sync byte 0, 1
  and 0xFF.
- The older check of E3700001 pinned the number of finished V9R functions. It now counts the exports that later replay
  records finished on top of its own number, so both still have to match exactly.

## Assumptions and limits

- The rules cover how the exports use other routines, not what these routines do inside.
- The stand-ins of [E3700007](3700007-viewunified2-playback-icon-replay.md) apply. Nothing was drawn, and how this looks on the camera was not established.
- Model answers were written through libObj's own override table, and no model was registered. They are the smallest
  answers found that make each icon show, not captured camera data. The meaning of the models was not established.
- An image file that the print icon asks for is not in the updater and was reported as missing.
