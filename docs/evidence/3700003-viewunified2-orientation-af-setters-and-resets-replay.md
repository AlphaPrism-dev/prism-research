# E3700003 - viewUnified2.so V2D: orientation AF setters and resets replayed against original backup.ko

Date: 2026-12-23

Offline Unicorn replay of packaged ILCE-6400 2.00 updater files. No camera, USB, network or live
memory capture was used. The last fifteen `CmnWrpOrientationRegisterAF` exports move
`DECOMPILED -> SPEC_READY`: thirteen in shard V2D and two in V1C. With the twenty-seven of E3700002,
all forty-two exports of the class are now covered. Overall `viewUnified2.so` maturity moves from
97.45 % to 97.52 %, V2D from 95.61 % to 98.78 % and V1C from 97.74 % to 97.91 %.

## Inputs and command

The fourteen libraries are those of
[E3700002](3700002-viewunified2-orientation-af-getters-replay.md). Five more files are needed:

| Input | SHA-256 |
| --- | --- |
| `vmlinux.bin` | `12eeec829407595e28265f7d0db3b88c56f63a9f0fdd725c9c53c66a49643707` |
| `osal_uipc.ko` | `3743275bc964a2804b80cde4f589f60876b795fbeeccd3cbf2c18a0da2dc8567` |
| `osal_ulogio.ko` | `9645f7bfc8148a5fcf52829dd3161fcbf95c58b246691e5d24ec5e302237c074` |
| `backup.ko` | `63c69e991a8da77e301a7090c8ba6e4dcced43921e88415e3591cf0e96dbb2c6` |
| `CX62600_UC2.bin` (packaged preset) | `241c8521035bc9ff1edbe66cf3d42d81879a4bef8ff9e21cbfb84530a1446154` |

```
python -m tools.research.viewunified2_orientation_requests --write    # replay, ledger, shard
python -m tools.research.viewunified2_orientation_requests --replay   # replay, compare with ledger
python -m tools.research.viewunified2_orientation_requests --check    # no firmware needed
```

Ledger: [`orientation-af-requests.json`](../viewunified2-map/orientation-af-requests.json).

## Why the E3700002 machine was not enough

`CmnViewModelIfWrapper::requestModelExecute` reads the shooting mode before every request, and
that read goes to the backup service in the kernel. Without the service, fourteen of the
fifteen exports stop at the same `ioctl`. This is also the control: with the service disconnected,
each one ends at `libc-2.11.2.so+0x9B07C`. `getCurrentOrientationAFPointSetting` reads only model
info, so its control still returns.

## Observed

Inputs shared by the four `setParams...` and `setCoord...` functions below, all from model `0x00B`:

| Name | Source | If absent |
| --- | --- | ---: |
| mode | info `0xDC`, parameter `0x615` | 1 |
| status | info `0xDA`, parameter `0x62D` | 1 |
| recall | info `0xDA`, parameter `0x621` | 0 |
| track | info `0xDA`, parameter `0x62B`, or `0x62C` when the phase-detect gate is open | 0 |

Mode 1 writes the parameters of all three orientations. Modes 2 and 3 write those of the current
status only (1, 2 or 3). In mode 3 the parameters marked † still go to all three. "If recall"
means recall equals 2. Triples are horizontal / vertical-90 / vertical-270.

| Export | Wrapper | Slot | Target | Event | Request parameters |
| --- | --- | --- | --- | --- | --- |
| `setParamsForContrastAfZonePos(v)` | `0x35F568` | `+0x28` | `0x31063C` | `0x16` | `0x153/0x5CE/0x5EF`† = 11; `0x316/0x5E0/0x601` = v; if recall `0x4AE/0x5E9/0x60A`† = track |
| `setCoordForZonePos(v)` | `0x35F57C` | `+0x2C` | `0x30B3D4` | `0x16` | `0x316/0x5E0/0x601` = v |
| `setParamsForContrastAfFlexSpotPos(s,x,y,k)` | `0x35F590` | `+0x30` | `0x310020` | `0x16` | `0x319/0x5D4/0x5F5` = point; if recall `0x153/0x5CE/0x5EF`† = 12 when k is 1, else 4; `0x444/0x5E6/0x607`† = s; `0x4AE/0x5E9/0x60A`† = track |
| `setParamsForPhaseAfGPMALocalNum(n)` | `0x35F67E` | `+0x9C` | `0x30F7DC` | `0x16` | `0x156/0x5D7/0x5F8` = n; if recall `0x2F5/0x5DD/0x5FE`† = 1; `0x4E1/0x5EC/0x60D`† = track |
| `setRecallRegisteredAfFrame(v)` | `0x35F656` | `+0x98` | `0x30B784` | `0xBC` | `0x5CB` = v |
| `setParamsForresetZoneAreaPos()` | `0x35F5E8` | `+0x3C` | `0x3137A8` | `0x16`, `0xBB` | up to six requests, see below |
| `executeResetForHorizontal()` | `0x35F6A4` | `+0x64` | `0x30D004` | `0xBB` | `0x568`, `0x583`, `0x580`, `0x57A`, point `0x56E` |
| `executeResetForVertical90()` | `0x35F6B4` | `+0x68` | `0x30CE40` | `0xBB` | `0x589`, `0x5A4`, `0x5A1`, `0x59B`, point `0x58F` |
| `executeResetForVertical270()` | `0x35F6C4` | `+0x6C` | `0x30CC7C` | `0xBB` | `0x5AA`, `0x5C5`, `0x5C2`, `0x5BC`, point `0x5B0` |
| `executeResetForPhaseHorizontal()` | `0x35F6D4` | `+0x7C` | `0x30B698` | `0xBB` | `0x577`, `0x586`, `0x571`, `0x574` |
| `executeResetForPhaseVertical90()` | `0x35F6E4` | `+0x80` | `0x30B5AC` | `0xBB` | `0x598`, `0x5A7`, `0x592`, `0x595` |
| `executeResetForPhaseVertical270()` | `0x35F6F6` | `+0x84` | `0x30B4C0` | `0xBB` | `0x5B9`, `0x5C8`, `0x5B3`, `0x5B6` |
| `doResetRegisteredAfSetting()` | `0x35F694` | `+0x60` | `0x30D490` | `0xBB` | the parameters of all six resets above in one request |
| `getCurrentOrientationAFPointSetting()` | `0x35F4B4` | `+0x0C` | `0x30C9A0` | none | returns mode |
| `isAFAreaCyclesupported()` | `0x35F92E` | `+0x54` | `0x30E990` | none | returns 1 only if backup item `0x01071B81` and `TARGET_SETS_val+0x1D6` are both 1 |

- **Unknown mode.** For a mode outside 1 to 3, the zone and coordinate setters send an empty
  request. The flexible-spot and local-number setters send none.
- **Points.** A point is `((x + 5) / 10, (y + 5) / 10)`. The column becomes `640 - column` when the
  panel is rotated (model `0x006`, info `0x0F`, parameter `0x12006015` is 1 or 5), unless HDMI
  output is active (info `0x06`, parameter `0x12006007` is 4 and backup item `0x01070A47` is 1).
- **Flexible-spot writes.** The raw x and y go to items `0x010718EC/ED`, `0x010718F0/F1` and
  `0x010718EE/EF`.
- **Local-number writes.** n goes to `0x010714A3` and `0x01070004`, `0x0107175B`, `0x0107175A`.
  When track is 1, the value 3 also goes to `0x01070D0E`, `0x01071941`, `0x01071940`†.
- **Zone reset.** Six area/zone pairs are read (info `0x18`: `0x155`/`0x318`, `0x5D0`/`0x5E2`,
  `0x5F1`/`0x603`; info `0xD8`: `0x56A`/`0x57C`, `0x58B`/`0x59D`, `0x5AC`/`0x5BE`). A request is sent
  only if the area is 11 and the zone is not 1, 2 or 5. It sets `0x316`, `0x5E0`, `0x601` (event
  `0x16`), `0x57A`, `0x59B` or `0x5BC` (event `0xBB`) to 5 for zones 6 and 7, 2 for zones 8 and 9,
  and 1 otherwise.
- **Resets.** The first three read items `0x010717CB`, `0x010718FC`, `0x01071902`, `0x0107190D` and the
  point `0x0107193C`/`0x0107193D`. They clear one flag (`0x0107196B`, `0x0107196D`, `0x0107196C`) and copy the
  raw point to `0x010718F2/F3`, `0x010718F6/F7` or `0x010718F4/F5`. The phase resets read `0x01071908`,
  `0x010718FD`, `0x01071905`, `0x01071912` and clear `0x0107196E`, `0x01071970` or `0x0107196F`.
  `doResetRegisteredAfSetting` does all of this at once: it clears the six flags and copies the raw
  point to all three pairs.

**A one-byte local written to a two-byte item.** Item `0x01070004` is two bytes wide, but
`setParamsForPhaseAfGPMALocalNum` passes the address of a one-byte stack local. The second stored
byte is the next stack byte, which the function never initializes. Only the first byte is part of
the contract. Whether any reader uses the second byte was not traced.

## Replay

- The [E9858](9858-libmpr-original-backup-read-ipc.md) fixture runs the stock `osal_uipc.ko` and
  `backup.ko`. Process memory is shared with it, so every backup call goes through original
  `libbackup.so`, UIPC and module code. Here it also serves writes, into a private copy of the preset.
- 311 of 311 cases passed. The three setters that use every input cover each combination of mode
  (1, 2, 3, other), status (1, 2, 3, other), recall (2, other) and two track values, plus the open
  gate and absent inputs.
- Each case compares the event number and complete parameter list at `requestModelExecute`, the
  same list in the event given to `EventManager::push`, and a byte diff of the whole preset. Output
  items are first set to a wrong value, and any other changed byte fails the case.
- The expected values restate the disassembly and were not taken from the replay, with one
  exception: the two-byte item above was found when the replay disagreed.

## Assumptions and limits

- The model and event ids in the pushed event are `-1`. Sony code resolves them by name through a
  table that other code registers at run time, and that table is empty here. The event number was
  therefore checked where the function passes it. Delivery to the model and its reaction were not run.
- The harness builds the object behind the `ViewManager` pointer (`0x13EF0C0`) and sets only its
  event manager at `+0x10`, as libObj.so `0x843CD8` does. It also sets the client descriptor of
  `libosal_uipc.so` and the two `TARGET_SETS_val` bytes.
- The kernel fixture keeps the limits of E9858: module setup is bracketed, and locks run without
  contention. Persistence of the written items to flash was not run.
- Model info comes from the override store described in E3700002, not from a live model.
- What the parameters, items and values mean to the user was not established.
- The host-service and rolled-back-constructor limits of E3700002 also apply.
