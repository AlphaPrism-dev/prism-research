# E1600021 — `#idtdmm` `D2B`: ten still-playback buffer units, 0x40000 to 0x800000 bytes

- **Date:** 2026-12-29
- **Status:** Replayed offline and seen live in full-system QEMU. No camera or USB.
- **Test:** `tests/test_idtdmm_d2b_libmpr_still_ladder_small.py` (5 tests). Shared code: `tests/idtdmm_libmpr_still_ladder.py`.
- **Receipt:** `docs/idtdmm-map/e1600021-live-still-ladder.json`.
- **Inputs:** ILCE-6400 2.00 `libmpr.so`, `av-cam.bin`, `dmm.ko`, `DmmConfig.bin` (`3e68b4f4…`).
- **Follows:** E1600020. E1600020 first saw this path live, with `0x1e7` and `0x2f6`.

## Result

`libmpr.so`'s `StillReader` thread asks for a buffer that fits the picture it is about to read. The function at
`0x8e79f4` turns the size into a unit.

| Unit | Chosen for (bytes) | Picture shown live | Grant (bytes) |
| --- | --- | --- | --- |
| `0x1e8` | 0x20001 to 0x40000 | 0x30000 | 0x40000 (1 x 0x40000) |
| `0x1e9` | 0x40001 to 0x80000 | 0x60000 | 0x80000 (1 x 0x80000) |
| `0x1ea` | 0x80001 to 0x100000 | 0xc0000 | 0x100000 (1 x 0x100000) |
| `0x1eb` | 0x100001 to 0x200000 | 0x180000 | 0x200000 (2 x 0x100000) |
| `0x1ec` | 0x200001 to 0x300000 | 0x280000 | 0x300000 (3 x 0x100000) |
| `0x1ed` | 0x300001 to 0x400000 | 0x380000 | 0x400000 (4 x 0x100000) |
| `0x1ee` | 0x400001 to 0x500000 | 0x480000 | 0x500000 (5 x 0x100000) |
| `0x1ef` | 0x500001 to 0x600000 | 0x580000 | 0x600000 (6 x 0x100000) |
| `0x1f0` | 0x600001 to 0x700000 | 0x680000 | 0x700000 (7 x 0x100000) |
| `0x1f1` | 0x700001 to 0x800000 | 0x780000 | 0x800000 (8 x 0x100000) |

Every grant covers the largest size its unit is chosen for; for 10 of the 10 it is exactly that size.

## The path

- `0x8e7c80` receives the picture's size. It calls `0x8e79f4`, stores the unit in the reader object at `+0x10`,
  and requests it at `0x8e7cfa` through `0x716538`, `0x719174` and `0x718db0`.
- The message has opcode 1, the unit at `+4` and mode `0x11`, and goes to `dmm.ko`'s queue `0x0061003c`.
- The function has 46 steps, from `0x1e7` (up to 0x11000 bytes) to `0x317` (up to 0x2a00000 bytes). Larger sizes
  return 0, and the caller stops with an error. When the caller already has a non-zero fourth argument, unit
  `0x1bf` is used instead.
- Static searches missed it because the unit goes through an object between the choice and the request.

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

Ten units go to `SPEC_READY`: 9 from `DECOMPILED` and 1 from `LOCATED`. D2B: 458 `SPEC_READY`, 75 `DECOMPILED`, 59
`LOCATED`. All ten are among E1600011's 171 units, and 106 of those are still not `SPEC_READY`.
