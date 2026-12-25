# E3700006 - viewUnified2.so V2A-V2E/V9R: 25 icon update exports replayed

Date: 2026-12-24

Offline Unicorn replay of packaged ILCE-6400 2.00 updater files, on the process of
[E2400005](2400005-libobj-widget-replay.md). No camera, USB, network or live memory capture was used.
Twenty-five exports of viewUnified2.so move `DECOMPILED -> SPEC_READY`.

| Part | Before | After |
| --- | ---: | ---: |
| V2A (1 export) | 98.69 % | 98.91 % |
| V2B (2 exports) | 98.10 % | 99.37 % |
| V2C (2 exports) | 98.03 % | 99.34 % |
| V2D (1 export) | 98.78 % | 99.02 % |
| V2E (6 exports) | 96.97 % | 98.37 % |
| V9R (13 exports) | 93.56 % | 93.59 % |
| Exported C++ API | 97.87 % | 98.38 % |
| Overall viewUnified2.so | 97.65 % | 97.76 % |

## Inputs and command

The libraries and kernel modules are those of [E3700003](3700003-viewunified2-orientation-af-setters-and-resets-replay.md).
This record adds resource files from `0700_part_image/dev/nflasha15_unpacked/share/app`:

| File | SHA-256 |
| --- | --- |
| `fontlist.dat` | `8bbce5ce2949bcaf48d2fd954cf9df5da8ee923a1bd87686f5948c6b499ffa9c` |
| `global.xdb` | `1bebb77dfaf1ee2cb0b1a3c2acd9429875f512b563dd528b849612af518bfa43` |
| `image_EVF.uxc` | `76e1df60cf627a29926fb4d162643df7227686fba796ab8ceae953f7a32ca4b9` |
| `image_cmn_169.uxc` | `1a8f14c7b30ed0878aca2b50047dc5106e8712844c6e2fc3402a7fb50302972c` |
| `string_english.uxc` | `b62c58521eca7b0443c5e570aaf8554ae5b05d94f46940dce7d9bc01a94b2921` |

```
python -m tools.research.viewunified2_icon_update_replay --write    # replay, ledger, shards
python -m tools.research.viewunified2_icon_update_replay --replay   # replay, compare with ledger
python -m tools.research.viewunified2_icon_update_replay --check    # no firmware needed
```

Ledger: [`icon-update-replay.json`](../viewunified2-map/icon-update-replay.json). It lists every address,
the case count, and the bytes of each export that no case executed. Those bytes are constants and one
jump table behind the code.

## Observed

### `WidgetUpdateSync` of 16 icons

Each export sets the icon's sync byte to 1, calls the icon's update routine with a model name, and sets
the byte to 0. With more than one model it stops at the first for which the routine returns nonzero.
In these routines the byte skips the model question `0xD22`, which can otherwise end the update early.

| Icon | Export | Sync byte | Routine | Models |
| --- | ---: | ---: | ---: | ---: |
| `ACT_IconMovieFormat` | `0x4A1328` | `+0x1D8` | `0x4A1138` | 2 |
| `ACT_MovieQuality` | `0x514834` | `+0x5DC` | `0x514470` | 2 |
| `ACT_IsoSensitivityPlay` | `0x4EA180` | `+0xB54` | `0x4E9DAC` | 1 |
| `ACT_IconCreativeStylePb` | `0x4D0A30` | `+0x1D8` | `0x4D0888` | 1 |
| `ACT_FlashCompensationPb` | `0x4E53E0` | `+0x1D8` | `0x4E4FEC` | 1 |
| `ACT_IconLPFilterPb` | `0x51EBAC` | `+0x1D8` | `0x51EA14` | 1 |
| `ACT_FrameRatePb` | `0x5239C8` | `+0x1D8` | `0x523720` | 2 |
| `ACT_IconRating` | `0x530908` | `+0xDF4` | `0x530564` | 1 |
| `ACT_IconPrintDpof` | `0x4A3CC8` | `+0x5E0` | `0x4A3B78` | 1 |
| `ACT_GPSinfo` | `0x4AD6E4` | `+0x10C1` | `0x4AD424` | 2 |
| `ACT_IconPanorama` | `0x4C68CC` | `+0x5E0` | `0x4C671C` | 3 |
| `ACT_IconPanoramaSizePlay` | `0x553EE8` | `+0x5DC` | `0x553C5C` | 3 |
| `ACT_AutoHDRPlay` | `0x4DB5FC` | `+0x1D8` | `0x4DB14C` | 1 |
| `ACT_DROPlay` | `0x51E960` | `+0x1D8` | `0x51E594` | 1 |
| `ACT_ExpCompensationPlay` | `0x52366C` | `+0x1D8` | `0x5232A0` | 1 |
| `ACT_AutoHDRErrorPlay` | `0x52C638` | `+0x1D8` | `0x52C504` | 1 |

The first model is the same for all 16. The second of a pair is the same for all four pairs. The two
panorama icons share their second and third model.

### Exports that store a value and update

| Export | Stores | Calls |
| --- | --- | --- |
| `ACT_IconRating::setRatingScreenType(type)` | word `+0xDF0` | `0x5307CC` |
| `ACT_IconCautionSteady::forceDispState(on)` | byte `+0x5ED` | `0x4E74BC` |
| `ACT_ISOSensitivity::WidgetUpdateSync(sync)` | byte `+0x177C` | `0x5591E0` |
| `ACT_IconZoomBarAssist::checkViewType(view)` | word `+0x1318` | `0x51A39C` |
| `ACT_IconZoomBarAssist::UserSetProperty(on)` | byte `+0x12E8` | `0x51A39C` |
| `ACT_BarFocus_MF::widgetUpdateSync()` | - | `0x521420` |
| `ACT_IconBattery::WidgetUpdateSync()` | - | `0x4EF41C` |

### `UserSetProperty` of two widgets

- `ACT_ExposureCompensation_Evf::UserSetProperty(value)` sets the image of seven child icons and then calls
  `0x4F3F70`. Value 1 selects image `0x20E8080` for the five at `+0x15EC`, `+0x19F0`, `+0x1DF4`, `+0x21F8` and
  `+0x25FC`, and `0x20E820E` and `0x20E820F` for those at `+0xDE4` and `+0x11E8`. Any other value selects
  `0x20E807F`, `0x20E8081` and `0x20E8082`.
- `ACT_MeterIrisSS::UserSetProperty(property, value)` first styles the meter at `+0x1D8` with
  `0x59C6C8(meter, a, b, c)`. The meter kind comes from `0x4D6C84`. For kind 3 the style is (2, 1, result of
  `0x4D6E18`) if `0x4D6EE6` returns nonzero, else (2, 0, 0). For every other kind it is (3, 0, 0). The meter is
  then shown. Only for property 0, a value of 0 to 3 goes to `0x59BB04` and to word `+0x1B90`, and `0x4D736C`
  runs. Any other value stores 4 there and calls nothing more.

## Replay

- The rule for each export is its list of steps. The harness runs these steps one by one from the same
  state, calling the original routines, and takes the resulting memory as the prediction. It then undoes
  them and runs the export. All writable library memory and the heap must match byte for byte. The stack is
  excluded.
- The export must also call the same routines in the same order, with the same arguments and with the
  same value in the flag or property word at the time of each call. Memory alone would not show a call
  without effect.
- 497 of 497 cases passed. The sync cases cover no answering model, each model alone and all of them, for
  an icon that was hidden or shown and for sync byte 0, 1 and 0xFF. For each the routine's answer had to be the
  intended one.
- Five rules were made wrong on purpose (flag moved, one model left out, two models swapped, wrong byte,
  property ignored). Each was rejected, in every case where the change makes a difference to the calls.
- All 23 classes were built by their original constructors, which the tool names by address. No Sony function
  was replaced.

The original resource manager now runs in this process (`libObj+0x5E9F48`, then `setDatabase`). It opens
the updater's font list, resource database, image and string files, so icons get real image sizes.

## Assumptions and limits

- This record proves how the exports drive the icons' routines. It does not describe what the
  routines do inside. A routine that behaves differently on the camera would do so for the export too.
- Model answers were written through libObj's own override table, and no model was registered. The answers are
  the smallest ones found that make each icon show; they are not captured camera data.
- The stand-ins of E2400005 apply. New ones: files are served read-only from the updater image; a file that
  the updater does not have is reported as missing, which happened for an image file that the rating and print
  icons ask for; thread creation reports success, but the two resource loader threads do not run; Sony's log
  mask is 0; per-thread data of libc is set up as a program loader does.
- The meaning of the models, of the meter kinds and of the two image sets was not established. Nothing was
  drawn.
- `ACT_IconPlaybackView`, `ACT_IconTrinityShotPb`, `ACT_FolderView` and `ACT_ExposureCompensation_Classic`
  have exports of the same form. Their constructors need backup or message services that this process does not
  have, so they are not part of this record.
