# E1600001 — `#dmm-ko` & `#idtdmm` F03 Rule-0 Headroom and Dynamic Pool Resizing

- **Status:** Verified offline via `dmm.ko` ELF symbol/relocation inspection, Unicorn 2.1.4 (`UC_MODE_ARM`) replay of `dmm_ctrl_PoweronUnitHdlr` (`0x5494`), and cross-body `DmmConfig.bin` extent parsing (`artifacts/analysis/dmm/dmm_config_audit.json`).
- **Inputs:**
  - `ILCE-6400 2.00` (`8.2.6.0`) `dmm.ko` (`.text` `51,100` B)
  - `ILCE-6400 2.00` (`8.2.6.0` & `8.2.5.7`) `DmmConfig.bin` (`77,108` B, SHA-256 `3e68b4f482ba24fc...`, byte-identical across `8.2.6.0`/`8.2.5.7`)
  - `ILCE-7M3 4.04` `DmmConfig.bin` (`76,524` B, SHA-256 `3de50aead57d7ceb...`)

## 1. `dmm.ko` Parser & Unicorn ARM Replay

- **Symbol verification (`.symtab` + `.rel.text`):**
  - `0x5494`: `dmm_ctrl_PoweronUnitHdlr` (relocation `@0x54c0` -> `dmm_unit_ctrl_SetPoweronUnit`)
  - `0x9dc4`: `dmm_unit_tbl_Init`
  - `0xb8cc`: `dmm_ext_tbl_Init`
  - `0xbc60`: `dmm_ext_tbl_InitExtra` (`InitExtra` dynamic pool hook)
- **Unicorn ARM replay (`0x5494`, `r0=0x20001000` with `+0x0c=0x8003, +0x0e=0x0040, +0x20=0x0005`):** `PASS` — returns `r0 = 2`, writes `[0x8003, 0xffff, 0x0000, 0x0005]` to `r1`.

## 2. `DmmConfig.bin` Extent Table & Rule-0 Headroom Audit

- Both `ILCE-6400 2.00` (`77,108` B) and `ILCE-7M3 4.04` (`76,524` B) carry `22` identical primary `20`-byte extent records (`0x50..0x208`, `1,985,314,816` B = `1,893.34` MiB total from `0x09916000` through `0x80000000 + 1 GiB`).
- **Frame-size headroom vs `3840x2160` UHD NV12 (`12,441,600` B/frame):**
  - **8-bit Open Gate (`3264x2160` NV12):** `10,575,360` B/frame -> **`-1,866,240` B/frame (`-15.0%`)** (headroom positive; fits within stock Rule-0).
  - **10-bit Open Gate (`3264x2160` at `2 Bpp`):** `14,100,480` B/frame -> **`+1,658,880` B/frame (`+13.3%`)** (requires `dmm_ext_tbl_InitExtra` `0xbc60` / Rule-0 pool resizing when multi-frame rings are allocated).
- **Remaining gap:** Live `/proc/udm/dmm_extents` capture under concurrent Open Gate + 10-bit + UVC + RAM-app remains open on physical hardware.
