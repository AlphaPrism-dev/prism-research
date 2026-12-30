# E1600022 — `#idtdmm` `D2B`: ten still-playback buffer units, 0x900000 to 0x1200000 bytes

- **Date:** 2026-12-29
- **Status:** Replayed offline and seen live in full-system QEMU. No camera or USB.
- **Test:** `tests/test_idtdmm_d2b_libmpr_still_ladder_medium.py` (5 tests). Shared code: `tests/idtdmm_libmpr_still_ladder.py`.
- **Receipt:** `docs/idtdmm-map/e1600021-live-still-ladder.json`.
- **Inputs:** ILCE-6400 2.00 `libmpr.so`, `av-cam.bin`, `dmm.ko`, `DmmConfig.bin` (`3e68b4f4…`).
- **Follows:** E1600021. E1600021 describes the path and the live run.

## Result

`libmpr.so`'s `StillReader` thread asks for a buffer that fits the picture it is about to read. The function at
`0x8e79f4` turns the size into a unit.

| Unit | Chosen for (bytes) | Picture shown live | Grant (bytes) |
| --- | --- | --- | --- |
| `0x1f2` | 0x800001 to 0x900000 | 0x880000 | 0xa00000 (5 x 0x200000) |
| `0x1f3` | 0x900001 to 0xa00000 | 0x980000 | 0xa00000 (5 x 0x200000) |
| `0x1f4` | 0xa00001 to 0xb00000 | 0xa80000 | 0xc00000 (6 x 0x200000) |
| `0x1f5` | 0xb00001 to 0xc00000 | 0xb80000 | 0xc00000 (6 x 0x200000) |
| `0x1f6` | 0xc00001 to 0xd00000 | 0xc80000 | 0xe00000 (7 x 0x200000) |
| `0x1f7` | 0xd00001 to 0xe00000 | 0xd80000 | 0xe00000 (7 x 0x200000) |
| `0x1f8` | 0xe00001 to 0xf00000 | 0xe80000 | 0x1000000 (8 x 0x200000) |
| `0x1f9` | 0xf00001 to 0x1000000 | 0xf80000 | 0x1000000 (8 x 0x200000) |
| `0x1fa` | 0x1000001 to 0x1100000 | 0x1080000 | 0x1200000 (3 x 0x600000) |
| `0x1fb` | 0x1100001 to 0x1200000 | 0x1180000 | 0x1200000 (3 x 0x600000) |

Every grant covers the largest size its unit is chosen for; for 5 of the 10 it is exactly that size.

## How it was checked

- **Replay.** The original size function runs at both ends of every step. The original `dmm.ko` then answers a request
  with the library's field values (message-equivalent, E2800) on a fresh VM.
- **Live.** The original firmware ran in full-system QEMU as in E1600020. The card held one 640x480 JPEG, padded with
  comment segments to a size inside each step. Folder View stepped through the pictures. The probe at the exit of
  `dmm.ko`'s `AllocUnitNew` handler logged each request, and the sending thread was `StillReader`.
- Both give the same number of extents and the same sizes.

## Assumptions and limits

- **Padded pictures.** The sizes are made up to reach every step. Whether a camera's own files reach a given step is
  not shown.
- **Busy replies.** While an older picture still held the memory, some live requests returned 6 and were sent again.
  Only grants are counted.
- **The picture itself was not checked on the screen.** The run shows the requests and grants, not a correct decode.
- **Emulator, not a camera.** The opt-in machine options are those of E1600020.

## Shard change

Ten units go to `SPEC_READY`: 8 from `DECOMPILED` and 2 from `LOCATED`. D2B: 468 `SPEC_READY`, 67 `DECOMPILED`, 57
`LOCATED`. All ten are among E1600011's 171 units, and 96 of those are still not `SPEC_READY`.
