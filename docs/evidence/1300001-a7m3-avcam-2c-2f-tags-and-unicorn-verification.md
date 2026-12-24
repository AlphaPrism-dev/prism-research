# E1300001 — `ILCE-7M3` `av-cam.bin` (`e1b0f84e...`) `2C` & `2F` Tag Decode and Unicorn Verification

- **Status:** Verified offline via Thumb-2 PIC (`ldr rN, [pc, #imm]` + `add rN, pc`) consumer resolution and Unicorn 2.1.4 (`UC_MODE_THUMB`) execution.
- **Input:** `ILCE-7M3 4.04` `av-cam.bin` (`18,449,784` B, SHA-256 `e1b0f84e8323005a...`, load base `0x635c6000`).

## 1. Promoted Tags (`10` of `16` non-`DECOMPILED` tags in `S2C` + `S2F`)

- **`S2C_isp_imaging.json` (`4` promoted):**
  - `CC` (`93` PIC refs; sample `0x63f1f27d@0x635d65b4`)
  - `CCNR` (`13` PIC refs; sample `0x63ed1308@0x636c7e5c` -> `MSG_ID_SDF_CCNR_ENCODE`)
  - `face_priority_tracking_mode` (`0x63f91191@0x63be8b3e`)
  - `face_record_on` (`0x63f90c94@0x63be8692`)
- **`S2F_peripherals_lens.json` (`6` promoted):**
  - `BLSeq` (`0x63f0aeba@0x63896e06`)
  - `SPI` (`56` PIC refs; sample `0x63f160b5@0x639145bc`)
  - `glee_reg` (`0x63ea3cb0@0x6362d034`)
  - `lens_chroma_aberr_data` (`0x63f90f5a@0x63be88fa`)
  - `lens_distortion_data` (`0x63f90ee3@0x63be88ce`)
  - `sio_hibiki` (`0x63ea4094@0x63634672`)
- **Remaining `6` `UNMAPPED` tags (fail-closed):** `cmp_fill`, `cmp_fill_validArea`, `cmp_resizeMirror`, `LensData0`, `LensData1`, `LensDrive` had `0` `ldr+add pc` hits in the scanned Thumb-2 window and remain `UNMAPPED`.

## 2. Unicorn Thumb-2 Verification (`4/4 PASS`)

- `0x635d65b0..0x635d65b6`: `r1 = 0x63f1f27d` (`'SyncRCCalc.cpp'`)
- `0x636c7e5a..0x636c7e5e`: `r0 = 0x63ed1308` (`'MSG_ID_SDF_CCNR_ENCODE'`)
- `0x63be8b3a..0x63be8b40`: `r0 = 0x63f91191` (`'LiroSeq ParamCheckErr@%s[face_pr'`)
- `0x63be868e..0x63be8694`: `r0 = 0x63f90c94` (`'LiroSeq ParamCheckErr@%s[face_re'`)
