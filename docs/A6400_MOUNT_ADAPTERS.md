# A-mount to E-mount adapters on the ILCE-6400: what the firmware shows

Research notes, not a compatibility guide. No adapter was tested on hardware while writing
this, and no adapter firmware was analyzed.

## Adapter family byte

`FeatureManager::TARGET_SETS_val + 0xC1`, read by `getMountAdapterType`
(`viewUnified2.so+0x2aafe0` on `8.2.5.7`, `+0x2ada0c` on `8.2.6.0`):

| Value | Family |
| ---: | :--- |
| `0` | no adapter |
| `2` | LA-EA2 / LA-EA4 (AF-module adapters) |
| `3` | LA-EA1 / LA-EA3 (passive adapters) |

The family values come from the `RearLCD 60fps` mod's code and tests (E0829), which skip
the adapter paths; the getter offsets are from E0740. Other values are not documented.

## Focus-type pipeline in `libObj.so`

The body carries a complete parameter/message path:

```text
PARAMID_MOUNT_ADAPTER_FOCUS_TYPE{,_SET,_ACT}
  -> pvt_ChangeMountAdapterFocusTypeParamApp2Obj / Obj2App   (short name MntAdptrFcTy)
  -> pvt_ProcessMountAdapterFocusTypeCmpEvt
  -> pvt_ActionSetMountAdapterFocusType
  -> ObjCamera::MSGID_SET_MOUNT_ADAPTER_FOCUS_TYPE_CMD / _CMP
  -> pvt_ActionNotifyMountAdapterFocusTypeEvt
  -> SetMountAdapterFocusTypeForLiro        (CamMsgConv)
  -> N7CamUser32SequenceSetMountAdapterFocusTypeE
```

Parameter and message names sit in pointer tables at `libObj.so 0x1301e9c` and
`0x130dad4` (8.2.5.7).

## RTOS side

`av-cam.bin` (`90d515cf…`) has dispatch row ID `0x4107` at base `0x64578278`:

| Field | Value |
| :--- | :--- |
| Handler (`+4`) | `0x63bdba91` |
| Callback (`+12`) | `0x63dc41df` (shared no-op, 66 rows) |
| Effect | stores `message[8]` at `0x644081f8` and returns 1 |

No reader of `0x644081f8` is mapped, and the address has no literal data word in the image
(the store uses `MOVW`/`MOVT`).

## Lens ("BL") protocol

E0648 inventories the E-mount BL command set (`0x41`, `0x43`, `0x44`, `0x45`, `0x49`,
`0x4A`, first-generation `0x1C/0x1D/0x1F/0x3C`, the capability gate and `BL_LENS_DATA`).
The `BL` tag is SPEC_READY in `docs/avcam-map` and a `BLSequencerState_Focus` vtable exists
(`0x644fc540`, slot `+8` = `0x63855505`). The BL set contains **no LA-EA, PDAF/SLT or SSM
crossing**.

## What is not established

- Whether `MountAdapterFocusType` reaches the adapter or changes its AF.
- Whether Liro forwards the stored word to the mount bus.
- What the LA-EA2's own firmware/protocol does, and whether phase-detect data crosses.
- How an SSM lens negotiates BL command generations.
- Any `8.2.6.0` equivalent: no binary is available.

## Safety

These are read-only observations. Nothing here justifies writing to a camera, flashing
adapter or lens firmware, or loading cross-body `.mod` files.
