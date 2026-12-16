# E3600001 — `#vcdcodec` F01, VCD10, F03, and F04 Offline Contracts

- **Status:** Verified offline via Capstone (`MIPS32LE` + `ARM Thumb-2`), Unicorn 2.1.4 (`MIPS32LE`), and `/usr/sabin/*.bin` container parsing.
- **Inputs:**
  - `ILCE-6400 2.00` (`8.2.6.0`) `vcd_firmware.bin` (`5,445,340` B, SHA-256 `18b06ba859d7849c...`)
  - `ILCE-6400 2.00` (`8.2.6.0`) `av-cam.bin` (`16,674,456` B, SHA-256 `90d515cf...`)
  - `nflasha15_unpacked/sabin/*.bin` (`86` files) + `nflasha3_unpacked/sabin/*.bin` (`4` files) = `90` files (`artifacts/analysis/vcdcodec/zima_sabin_manifest.json`)
- **Fail-closed absences:** Raw `ILCE-6100` boot dump is absent on this host (`VCD10` silicon 40-bit packing and `ILCE-6100` `3240x2160` ARM stride patching remain unverified on `ILCE-6100` binary).

## 1. F01 — Rate Vtable, `+5` Selector Range, and HRD/VBV

- **Rate vtable (`0x80047a70`):** Called from `0x800477f4` and `0x80048310`. Reads `+0x2f($a1)` (`lb $s0, 0x2f($a1)`) and `+0x2dc($a1)`, invokes vtable slots `+0x38` and `+0x24` on `[$a1 + 0xfbc]`, and calls `0x8003c22c` with `+0x2d9($s3)` and `+0x2dc($s3)`.
- **`+5` selector range writers (`+0x2d9` / `+0x2dc` / `+0x2e0` / `+0x2e4`):** Static scan across `vcd_firmware.bin` found `52` instructions touching `+0x2d9`, `49` touching `+0x2dc`, `24` touching `+0x2e0`, and `18` touching `+0x2e4`. In `0x80049ba4`, `5($s1) == 0` clears `+0x2d9` (`+0x2e0 = 0x16a`, `+0x2e4 = 0x16a0`), whereas `5($s1) != 0` branches to `0x8004a388` (`sb $v0, 0x2d9($s0)` with `+0x2e0 = 0x5a8`, `+0x2e4 = 0x5a82`).
- **HRD/VBV (`0x8007fd58`, `0x8007fedc`, `0x8007ff00`):**
  - `0x8007fd58` callers: `0x80080c0c`, `0x80080c84`.
  - `0x8007fedc` callers: `0x8007fd44`, `0x80080e24`, `0x80080e50`.
  - **Unicorn MIPS32LE replay (`0x8007fedc`, `a0=0x81001000`):** `PASS` — sets fullness `+0x0c = 0`, `+0x1c = 0x2faf0800` (`800,000,000`), `+0x24 = 0x2faf0800`, `+0x28 = 0x005265c0` (`5,400,000`).

## 2. VCD10 & F03 — `VBB_validate` (`0x80118c98`) and `VBB_RX` (`0x8000e6c0`)

- **`VBB_validate` (`0x80118c98`):** Called from `0x8011656c`, `0x80117268`, `0x80117c78`.
  - **Unicorn MIPS32LE replay:** `(type=0, 1920x1080, a1=0) -> v0 = 0x1` (valid); `(type=0, 1920x1080, a1=1) -> v0 = 0x301f` (error).
- **`VBB_RX` (`0x8000e6c0`):** Called from `0x8000cbe0`. Reads `lbu $a3, 0xc($a3)` (`InputFormat`):
  - **Unicorn MIPS32LE replay (`1920x1080`):**
    - `InputFormat = 1 -> 0xbf0751b0 = 2`, `0xbf075114 = 0x04380780` (`1080<<16 | 1920`)
    - `InputFormat = 2 -> 0xbf0751b0 = 6`, `0xbf075114 = 0x04380780`
    - `InputFormat = 3 -> 0xbf0751b0 = 4`, `0xbf075114 = 0x04380780`
    - `InputFormat = 5 -> 0xbf0751b0 = 0` (skipped/unmapped in `VBB_RX`; `10`-bit `InputFormat=5` producer requires `VBB_RX` + silicon 40-bit packing verification).
- **`av-cam.bin` (`90d515cf...`):** `0x639d6c98` (`create_imola_enc_start_param` Thumb-2 body) logs `Imola` start parameters (`0x243..0x246` via `0x63d5ad58`). No `3240`/`3264` literal `movw` instructions appear in `0x639d5000..0x639d8000`; `ILCE-6100` `3240x2160` ARM stride fix requires the absent `ILCE-6100` dump.

## 3. F04 — Slice/MB Loop (`0x8007d7a4`) & ZIMA DSP Manifest

- **`venc_ctrl_avc` (`0x8007d7a4`):** Invoked via vtable/indirect dispatch (`0` direct `jal` callers). Unpacks `0x188($s2)` buffer descriptor (KSEG0/PA mask `0x3fffffff`), calls `0x80049ba4`, invokes 3 vtable slots on `0x4730($s6)` (`+0x08`, `+0x14`, `+0x0c`), then calls `0x8004a6d0` and `0x8005766c`.
- **`av-cam.bin` ZIMA validator (`0x63a71be8`):** Thumb-2 routine checking `[r0] == magic`, `[r0, #4] == 5`, and copying `0x60` bytes via `0x63d7e1ea`.
- **`/usr/sabin/*.bin` manifest (`artifacts/analysis/vcdcodec/zima_sabin_manifest.json`):** All `90` `.bin` files parsed (`86` in `nflasha15`, `4` in `nflasha3`): `57` `0x91130aaa` DSP microcode blobs + `2` `ZITT` (`0x5454495a`) DSP blobs = `59` DSP microcode containers, `3` `ZIMA_0x3442` (`idt_cam.bin`, `ssboot.bin`, `ssboot_any.bin`), `4` `IMX0`/`IMX2` blobs, and `24` coefficient/table blobs.
