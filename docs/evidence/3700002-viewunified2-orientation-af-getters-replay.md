# E3700002 - viewUnified2.so V2D: 27 per-orientation AF getters replayed from updater files only

Date: 2026-12-22, extended 2026-12-23

Offline Unicorn replay of packaged ILCE-6400 2.00 updater files. No camera, USB, network or
live memory capture was used. Twenty-seven exports of shard V2D
(`docs/viewunified2-map/shards/V2D_focus_af_magnify.json`) move `DECOMPILED -> SPEC_READY`.
Overall `viewUnified2.so` maturity moves from 97.33 % to 97.45 %, and V2D from 89.02 % to 95.61 %.

## Inputs and command

| Input | SHA-256 |
| --- | --- |
| `viewUnified2.so` (11,530,552 B) | `1e2867b6bff2d4fd4d3b93bacf8c7da0b9a86f266b4ba1763230e33badb6e7f2` |
| `libObj.so` (20,860,436 B) | `60ffd2b0f31f4bc139a7c13a4f62c25cdeb6a531ad5ef35df48471e6e36e88b1` |

The other twelve libraries (CautionConfig, libMWF, libbackup, three libosal, and glibc/libstdc++
from the same updater) are pinned by hash in the tool and in the ledger. Unicorn 2.1.4.

```
python -m tools.research.viewunified2_orientation_replay --write    # replay, ledger, shard
python -m tools.research.viewunified2_orientation_replay --replay   # replay, compare with ledger
python -m tools.research.viewunified2_orientation_replay --check    # no firmware needed
```

Ledger: [`orientation-af-replay.json`](../viewunified2-map/orientation-af-replay.json).
Addresses below are image virtual addresses. Function addresses are Thumb.

## Why these were still open

Each `CmnWrpOrientationRegisterAF` getter calls the instance accessor `0x35F424`, loads one
vtable slot and calls it. E3700001 closes call graphs only over direct calls and did not count
these as replayed, so they stayed `DECOMPILED`.

## Observed

**The object behind the call.** `0x35F424` returns a function-local static at `.bss` `0xB2EFF4`
(guard `0xB2EFF0`) and constructs it on first use through `0x30E9E8`. That constructor stores
the vtable address point `0x8E6228`. Its typeinfo names the class
`AfImplForOrientationRegisterAF`. In every case the target was entered once, with `r0` equal to
the singleton and its first word equal to that vtable.

**The contract.** Each target builds an empty `ParamList`, asks
`CmnViewModelIfWrapper::getModelInfo` for model `0x00B`, and returns the 32-bit value of one
parameter. If that parameter is absent it returns a fixed default. Three variations occur:

- The six `...Phase` getters first call `CmnViewFeatureManager::isGPMAPhaseDetectSensorAvailable`
  and read a second parameter when it is true. It is true when the byte at `+0x2E` of
  `FeatureManager::TARGET_SETS_val` is 4 or 5 and model info `0x66` parameter `0x2DB` is 1 or 2.
- The five getters that take an `int` choose the parameter from a three-entry table for
  arguments 1, 2 and 3. Any other argument reads the same parameter as 1.
- The three zone-position getters return only the low 8 bits.

| Getter | Wrapper | Slot | Target | Model info | Parameter | Default |
| --- | --- | --- | --- | --- | --- | ---: |
| `getCameraOrientation` | `0x35F494` | `+0x08` | `0x30C9F4` | `0xDB` | `0x612` | 1 |
| `getRecallRegisteredAfFrame` | `0x35F66C` | `+0x94` | `0x30C578` | `0xD9` | `0x5CD` | 0 |
| `getStsCameraOrientation` | `0x35F75E` | `+0xAC` | `0x30C524` | `0xDA` | `0x62D` | 1 |
| `getStsRecallRegisteredMode` | `0x35F770` | `+0xB0` | `0x30C4D4` | `0xDA` | `0x621` | 0 |
| `getFocusAreaHorizontal` | `0x35F782` | `+0xB4` | `0x30C484` | `0x18` | `0x155` | 0 |
| `getFocusAreaVertical90` | `0x35F794` | `+0xB8` | `0x30C434` | `0x18` | `0x5D0` | 0 |
| `getFocusAreaVertical270` | `0x35F7A6` | `+0xBC` | `0x30C3E4` | `0x18` | `0x5F1` | 0 |
| `getTrackingModeHorizontal` | `0x35F7B8` | `+0xC0` | `0x30C390` | `0x18` | `0x4B0` | 2 |
| `getTrackingModeVertical90` | `0x35F7CA` | `+0xC4` | `0x30C33C` | `0x18` | `0x5EB` | 2 |
| `getTrackingModeVertical270` | `0x35F7DC` | `+0xC8` | `0x30C2E8` | `0x18` | `0x60C` | 2 |
| `getFlexibleSpotSizeHorizontal` | `0x35F7EE` | `+0xCC` | `0x30C294` | `0x18` | `0x446` | 3 |
| `getFlexibleSpotSizeVertical90` | `0x35F800` | `+0xD4` | `0x30C240` | `0x18` | `0x5E8` | 3 |
| `getFlexibleSpotSizeVertical270` | `0x35F812` | `+0xD8` | `0x30C1EC` | `0x18` | `0x609` | 3 |
| `getFocusAreaHorizontalPhase` | `0x35F824` | `+0xDC` | `0x30C18C` | `0x18` | `0x155`, gate `0x2F7` | 0 |
| `getFocusAreaVertical90Phase` | `0x35F836` | `+0xE0` | `0x30C12C` | `0x18` | `0x5D0`, gate `0x5DF` | 0 |
| `getFocusAreaVertical270Phase` | `0x35F848` | `+0xE4` | `0x30C0CC` | `0x18` | `0x5F1`, gate `0x600` | 0 |
| `getTrackingModeHorizontalPhase` | `0x35F85A` | `+0xE8` | `0x30C068` | `0x18` | `0x4B0`, gate `0x4E3` | 2 |
| `getTrackingModeVertical90Phase` | `0x35F86C` | `+0xEC` | `0x30C004` | `0x18` | `0x5EB`, gate `0x5EE` | 2 |
| `getTrackingModeVertical270Phase` | `0x35F87E` | `+0xF0` | `0x30BFA0` | `0x18` | `0x60C`, gate `0x60F` | 2 |
| `getZoneAreaPosHorizontalOrientation` | `0x35F8FE` | `+0x48` | `0x30BEF8` | `0x18` | `0x317` | 1 |
| `getZoneAreaPosVertical90Orientation` | `0x35F90E` | `+0x4C` | `0x30BEA4` | `0x18` | `0x5E1` | 1 |
| `getZoneAreaPosVertical270Orientation` | `0x35F91E` | `+0x50` | `0x30BE50` | `0x18` | `0x602` | 1 |
| `getModelInfoRegAFArea(int)` | `0x35F93E` | `+0x70` | `0x30BD18` | `0xD8` | `0x569`, `0x58A`, `0x5AB` | 0 |
| `getModelInfoRegTrackingMode(int)` | `0x35F952` | `+0x74` | `0x30BD80` | `0xD8` | `0x584`, `0x5A5`, `0x5C6` | 2 |
| `getModelInfoRegFlexSpotSize(int)` | `0x35F966` | `+0x78` | `0x30BDE8` | `0xD8` | `0x581`, `0x5A2`, `0x5C3` | 0 |
| `getRegAFAreaForPhase(int)` | `0x35F97A` | `+0x88` | `0x30BC48` | `0xD8` | `0x578`, `0x599`, `0x5BA` | 0 |
| `getRegTrackingModeForPhase(int)` | `0x35F990` | `+0x8C` | `0x30BCB0` | `0xD8` | `0x587`, `0x5A8`, `0x5C9` | 2 |

**An override store in libObj.so.** `viewManagerIf::getModelInfo` (`0x3F2A10`) calls `0x41C644`
before it asks `ViewManager`. When the flag at `0x13EF3B4` is set, `0x41C644` looks up
(model id, info id) and copies a stored `ParamList` to the caller. `0x41CA10` stores such a
list, sets the flag and pushes one event through `g_pEvtMgr`.

## Replay

- All fourteen libraries are mapped with their relocations applied, and `.init_array` is run for
  the four C++ libraries. A constructor that cannot return is rolled back in full: 16 of 269 in
  libObj.so, 2 of 6 in CautionConfig.so and 69 of 1,429 in viewUnified2.so.
- `g_pEvtMgr` is built by libObj.so's own `EventManager` constructor (`0x84248C`) with the
  library's built-in config object (`0x667BF4`, `0x667BC0`).
- The test value is stored through `0x41CA10`. Every other parameter id in the table
  holds a different wrong value, so reading the wrong parameter changes the result.
- Each getter returned all five stored values (`0`, `1`, `7`, `0xA5A5`, `0xFFFFFFFF`; low 8 bits
  for the zone getters) and its default when its parameter was left out. The `Phase` getters
  ran under ten gate settings, four open and six closed, and the `int` getters with arguments
  1, 2, 3, 0, 4 and `0xFFFFFFFF`. All five values were used for the first setting or argument;
  each other one used `0xA5A5` and the absent case. In total 320 of 320 cases passed. Parameters and
  defaults were read from the disassembly before the replay.
- Every byte of each wrapper executed, and SP and `r4`-`r11` were preserved.
- Control: with nothing stored, all 27 getters stop at `ViewManager::getModelInfo`
  (`0x8448F8`), because no `ViewManager` exists. The returned values therefore come from the store.

No Sony function is replaced. The harness supplies only the allocator, `pthread_mutex_*`,
`__cxa_atexit` and `futex(FUTEX_WAKE)`, which returns 0 because the process has one thread. Any
other system call, unbound import or invalid access ends the case as a failure.

## Assumptions and limits

- Calling the replayed path "original" covers the wrapper, its target and the override branch of
  the lookup. The normal branch, through a live `ViewManager` and the model itself, was not run.
- Whether production code ever uses the override store was not traced.
- The numeric values are opaque here. Which focus area, tracking mode, spot size or orientation
  a number means is not established, and no camera setting was compared.
- The mount byte of the gate was written directly by the harness. What sets it on a camera, and
  which lens mounts 4 and 5 stand for, was not traced.
- The rolled-back constructors were not repaired. None was needed by the replayed paths.

## Still open

- The other thirteen `CmnWrpOrientationRegisterAF` exports (six setters, six `executeReset...`
  requests and `isAFAreaCyclesupported`) are covered by
  [E3700003](3700003-viewunified2-orientation-af-setters-and-resets-replay.md).
- The normal `ViewManager` branch, and the meaning of the returned values.
