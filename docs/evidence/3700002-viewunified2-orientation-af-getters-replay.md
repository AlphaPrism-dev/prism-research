# E3700002 - viewUnified2.so V2D: ten per-orientation AF getters replayed from updater files only

Date: 2026-12-22

Offline Unicorn replay of packaged ILCE-6400 2.00 updater files. No camera, USB, network or
live memory capture was used. Ten exports of shard V2D
(`docs/viewunified2-map/shards/V2D_focus_af_magnify.json`) move `DECOMPILED -> SPEC_READY`.
Overall `viewUnified2.so` maturity moves from 97.33 % to 97.37 %, and V2D from 89.02 % to 91.46 %.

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
these ten as replayed, so they stayed `DECOMPILED`.

## Observed

**The object behind the call.** `0x35F424` returns a function-local static at `.bss` `0xB2EFF4`
(guard `0xB2EFF0`) and constructs it on first use through `0x30E9E8`. That constructor stores
the vtable address point `0x8E6228`. Its typeinfo names the class
`AfImplForOrientationRegisterAF`. In every case the target was entered once, with `r0` equal to
the singleton and its first word equal to that vtable.

**The contract.** Each target builds an empty `ParamList`, asks
`CmnViewModelIfWrapper::getModelInfo` for model `0x00B`, and returns the 32-bit value of one
parameter. If that parameter is absent it returns a fixed default.

| Getter | Wrapper | Slot | Target | Model info | Parameter | Default |
| --- | --- | --- | --- | --- | --- | ---: |
| `getCameraOrientation` | `0x35F494` | `+0x08` | `0x30C9F4` | `0xDB` | `0x612` | 1 |
| `getFocusAreaHorizontal` | `0x35F782` | `+0xB4` | `0x30C484` | `0x18` | `0x155` | 0 |
| `getFocusAreaVertical90` | `0x35F794` | `+0xB8` | `0x30C434` | `0x18` | `0x5D0` | 0 |
| `getFocusAreaVertical270` | `0x35F7A6` | `+0xBC` | `0x30C3E4` | `0x18` | `0x5F1` | 0 |
| `getTrackingModeHorizontal` | `0x35F7B8` | `+0xC0` | `0x30C390` | `0x18` | `0x4B0` | 2 |
| `getTrackingModeVertical90` | `0x35F7CA` | `+0xC4` | `0x30C33C` | `0x18` | `0x5EB` | 2 |
| `getTrackingModeVertical270` | `0x35F7DC` | `+0xC8` | `0x30C2E8` | `0x18` | `0x60C` | 2 |
| `getFlexibleSpotSizeHorizontal` | `0x35F7EE` | `+0xCC` | `0x30C294` | `0x18` | `0x446` | 3 |
| `getFlexibleSpotSizeVertical90` | `0x35F800` | `+0xD4` | `0x30C240` | `0x18` | `0x5E8` | 3 |
| `getFlexibleSpotSizeVertical270` | `0x35F812` | `+0xD8` | `0x30C1EC` | `0x18` | `0x609` | 3 |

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
- The test value is stored through `0x41CA10`. The other nine parameter ids hold different wrong
  values, so reading the wrong parameter changes the result.
- Each getter returned all five stored values (`0`, `1`, `7`, `0xA5A5`, `0xFFFFFFFF`) and its
  default when its parameter was left out: 60 of 60 cases. The defaults were read from the
  disassembly before the replay.
- Every byte of each wrapper executed, and SP and `r4`-`r11` were preserved.
- Control: with nothing stored, all ten getters stop at `ViewManager::getModelInfo`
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
- The rolled-back constructors were not repaired. None was needed by the replayed paths.

## Still open

- The other thirty `CmnWrpOrientationRegisterAF` exports of V2D remain `DECOMPILED`. Some use the
  same lookup; others read or write backup items or send model requests.
- The normal `ViewManager` branch, and the meaning of the returned values.
