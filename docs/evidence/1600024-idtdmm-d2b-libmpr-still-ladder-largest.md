# E1600024 — `#idtdmm` `D2B`: six still-playback buffer units, 0x1f00000 to 0x2400000 bytes

- **Date:** 2026-12-29
- **Status:** Replayed offline and seen live in full-system QEMU. No camera or USB.
- **Test:** `tests/test_idtdmm_d2b_libmpr_still_ladder_largest.py` (5 tests). Shared code: `tests/idtdmm_libmpr_still_ladder.py`.
- **Receipt:** `docs/idtdmm-map/e1600021-live-still-ladder.json`.
- **Inputs:** ILCE-6400 2.00 `libmpr.so`, `av-cam.bin`, `dmm.ko`, `DmmConfig.bin` (`3e68b4f4…`).
- **Follows:** E1600023. E1600021 describes the path and the live run.

## Result

`libmpr.so`'s `StillReader` thread asks for a buffer that fits the picture it is about to read. The function at
`0x8e79f4` turns the size into a unit.

| Unit | Chosen for (bytes) | Picture shown live | Grant (bytes) |
| --- | --- | --- | --- |
| `0x2e9` | 0x1e00001 to 0x1f00000 | 0x1e80000 | 0x2400000 (6 x 0x600000) |
| `0x2ea` | 0x1f00001 to 0x2000000 | 0x1f80000 | 0x2400000 (6 x 0x600000) |
| `0x2eb` | 0x2000001 to 0x2100000 | 0x2080000 | 0x2400000 (6 x 0x600000) |
| `0x2ec` | 0x2100001 to 0x2200000 | 0x2180000 | 0x2400000 (6 x 0x600000) |
| `0x2ed` | 0x2200001 to 0x2300000 | 0x2280000 | 0x2400000 (6 x 0x600000) |
| `0x2ee` | 0x2300001 to 0x2400000 | 0x2380000 | 0x2400000 (6 x 0x600000) |

Every grant covers the largest size its unit is chosen for; for 1 of the 6 it is exactly that size.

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

Six units go to `SPEC_READY`: 6 from `DECOMPILED`. D2B: 484 `SPEC_READY`, 58 `DECOMPILED`, 50
`LOCATED`. All six are among E1600011's 171 units, and 80 of those are still not `SPEC_READY`.
