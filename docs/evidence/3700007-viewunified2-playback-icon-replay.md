# E3700007 - viewUnified2.so V2E: six playback icon update exports replayed

Date: 2026-12-24

Offline Unicorn replay of packaged ILCE-6400 2.00 updater files. No camera, USB, network or live memory capture was
used. Six exports of viewUnified2.so move to `SPEC_READY`: 6 from `DECOMPILED`.

| Part | Before | After |
| --- | ---: | ---: |
| V2E | 96.97 % | 98.37 % |
| Exported C++ API | 97.87 % | 97.99 % |
| Overall viewUnified2.so | 97.65 % | 97.68 % |

## Inputs and command

The inputs are those of [E3700003](3700003-viewunified2-orientation-af-setters-and-resets-replay.md).

This record adds resource files from `0700_part_image/dev/nflasha15_unpacked/share/app`:

| File | SHA-256 |
| --- | --- |
| `fontlist.dat` | `8bbce5ce2949bcaf48d2fd954cf9df5da8ee923a1bd87686f5948c6b499ffa9c` |
| `global.xdb` | `1bebb77dfaf1ee2cb0b1a3c2acd9429875f512b563dd528b849612af518bfa43` |
| `image_EVF.uxc` | `76e1df60cf627a29926fb4d162643df7227686fba796ab8ceae953f7a32ca4b9` |
| `image_cmn_169.uxc` | `1a8f14c7b30ed0878aca2b50047dc5106e8712844c6e2fc3402a7fb50302972c` |
| `string_english.uxc` | `b62c58521eca7b0443c5e570aaf8554ae5b05d94f46940dce7d9bc01a94b2921` |

```
python -m tools.research.viewunified2_icon_update_replay --evidence E3700007 --write    # replay, ledger, shard
python -m tools.research.viewunified2_icon_update_replay --evidence E3700007 --replay   # replay, compare with ledger
python -m tools.research.viewunified2_icon_update_replay --evidence E3700007 --check    # no firmware needed
```

Ledger: [`playback-icon-replay.json`](../viewunified2-map/playback-icon-replay.json). It lists every address, the case count, and the bytes of each
export that no case executed.

## Observed

### `WidgetUpdateSync`

Each export sets the icon's sync byte to 1, calls the icon's update routine with a model name, and sets
the byte to 0. With more than one model it stops at the first for which the routine returns nonzero.
In these routines the byte skips the model question `0xD22`, which can otherwise end the update early.

| Icon | Export | Sync byte | Routine | Models |
| --- | ---: | ---: | ---: | ---: |
| `ACT_IconCreativeStylePb` | `0x4D0A30` | `+0x1D8` | `0x4D0888` | 1 |
| `ACT_FlashCompensationPb` | `0x4E53E0` | `+0x1D8` | `0x4E4FEC` | 1 |
| `ACT_IconLPFilterPb` | `0x51EBAC` | `+0x1D8` | `0x51EA14` | 1 |
| `ACT_FrameRatePb` | `0x5239C8` | `+0x1D8` | `0x523720` | 2 |
| `ACT_IconRating` | `0x530908` | `+0xDF4` | `0x530564` | 1 |

The first model is the same for all five.

### Rating icon

| Export | Stores | Calls |
| --- | --- | --- |
| `ACT_IconRating::setRatingScreenType(type)` | word `+0xDF0` | `0x5307CC` |

### Resource files

The original resource manager now runs in this process (`libObj+0x5E9F48`, then `setDatabase`). It opens
the updater's font list, resource database, image and string files, so icons get real image sizes.

## Replay

- All widgets and objects come from their original constructors. No Sony function was replaced.
- 88 of 88 cases passed.
- The harness runs the listed steps one by one from the same state with the original routines, undoes them, and runs the
  export. The export must make the same calls in the same order with the same arguments. All writable library memory and
  the heap must match byte for byte, without the stack.
- The sync cases cover no answering model, each model alone and all of them, for a hidden or shown icon and for sync byte
  0, 1 and 0xFF.
- Five rules of the tool, for this record and E3700008 and E3700009, were made wrong on purpose (flag moved, one model
  left out, two models swapped, wrong byte, property ignored). Each was rejected.
- A first run of this smaller record failed, because the harness restored memory between two runs but not its own list of
  open files. A resource file that was first opened inside a case then behaved differently the second time. The harness
  now restores that list and the mapped file area too, and all cases were run again.

## Assumptions and limits

- The rules cover how the exports use other routines, not what these routines do inside.
- The stand-ins of [E2400005](2400005-libobj-sprite-replay.md) apply. Nothing was drawn, and how this looks on the camera was not established.
- New stand-ins: files are served read-only from the updater image; a file that the updater does not have is reported
  as missing; thread creation reports success, but the two resource loader threads do not run; Sony's log mask is 0;
  per-thread data of libc is set up as a program loader does.
- Model answers were written through libObj's own override table, and no model was registered. They are the smallest
  answers found that make each icon show, not captured camera data. The meaning of the models was not established.
- An image file that the rating icon asks for is not in the updater and was reported as missing.
