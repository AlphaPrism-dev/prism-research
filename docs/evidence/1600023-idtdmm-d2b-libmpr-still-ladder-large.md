# E1600023 — `#idtdmm` `D2B`: ten still-playback buffer units, 0x1300000 to 0x1e00000 bytes

- **Date:** 2026-12-29
- **Status:** Replayed offline and seen live in full-system QEMU. No camera or USB.
- **Test:** `tests/test_idtdmm_d2b_libmpr_still_ladder_large.py` (5 tests). Shared code: `tests/idtdmm_libmpr_still_ladder.py`.
- **Receipt:** `docs/idtdmm-map/e1600021-live-still-ladder.json`.
- **Inputs:** ILCE-6400 2.00 `libmpr.so`, `av-cam.bin`, `dmm.ko`, `DmmConfig.bin` (`3e68b4f4…`).
- **Follows:** E1600022. E1600021 describes the path and the live run.

## Result

`libmpr.so`'s `StillReader` thread asks for a buffer that fits the picture it is about to read. The function at
`0x8e79f4` turns the size into a unit.

| Unit | Chosen for (bytes) | Picture shown live | Grant (bytes) |
| --- | --- | --- | --- |
| `0x1fc` | 0x1200001 to 0x1300000 | 0x1280000 | 0x1800000 (4 x 0x600000) |
| `0x1fd` | 0x1300001 to 0x1400000 | 0x1380000 | 0x1800000 (4 x 0x600000) |
| `0x1fe` | 0x1400001 to 0x1500000 | 0x1480000 | 0x1800000 (4 x 0x600000) |
| `0x1ff` | 0x1500001 to 0x1600000 | 0x1580000 | 0x1800000 (4 x 0x600000) |
| `0x2e3` | 0x1800001 to 0x1900000 | 0x1880000 | 0x1e00000 (5 x 0x600000) |
| `0x2e4` | 0x1900001 to 0x1a00000 | 0x1980000 | 0x1e00000 (5 x 0x600000) |
| `0x2e5` | 0x1a00001 to 0x1b00000 | 0x1a80000 | 0x1e00000 (5 x 0x600000) |
| `0x2e6` | 0x1b00001 to 0x1c00000 | 0x1b80000 | 0x1e00000 (5 x 0x600000) |
| `0x2e7` | 0x1c00001 to 0x1d00000 | 0x1c80000 | 0x1e00000 (5 x 0x600000) |
| `0x2e8` | 0x1d00001 to 0x1e00000 | 0x1d80000 | 0x1e00000 (5 x 0x600000) |

Every grant covers the largest size its unit is chosen for; for 1 of the 10 it is exactly that size.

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

Ten units go to `SPEC_READY`: 3 from `DECOMPILED` and 7 from `LOCATED`. D2B: 478 `SPEC_READY`, 64 `DECOMPILED`, 50
`LOCATED`. All ten are among E1600011's 171 units, and 86 of those are still not `SPEC_READY`.
