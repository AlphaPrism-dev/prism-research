# E2400001 — `libObj.so` `O2E` (Audio) & `O2F` (USB/PTP/Wi-Fi) Decode and Unicorn Verification

- **Status:** Verified offline via `elftools` `.dynsym`/string verification, Capstone (`ARM Thumb-2`), and Unicorn 2.1.4 (`UC_MODE_THUMB`).
- **Input:** `ILCE-6400 2.00` (`8.2.6.0`) `libObj.so` (`20,860,436` B, SHA-256 `60ffd2b0...`).

## 1. `O2E_audio_speaker_mixer.json` Promotions (`2` imports, `4` tags)

- Verified `2` `SHN_UNDEF` `.dynsym` imports (`_ZN5AVBIZ8UNIVERSE5AdfCh21PrcSetAudioOutpinMuteEjhb`, `_ZN5AVBIZ8UNIVERSE5AdfCh25PrcSetAudioOutpinMuteCompEjPKvPjb`) and `4` `.rodata` tag strings (`ObjAudioProcessor` `@0x0114d606`, `ObjMixer` `@0x00e88596`, etc.) and promoted them to `DECOMPILED` (`E2400001`).

## 2. `O2F_usb_ptp_network.json` Promotions (`3` exports, `74` imports, `18` tags)

- **Unicorn Thumb-2 replay of the `3` `LOCATED` exports (`artifacts/analysis/libobj/o2e_o2f_results.json`):**
  - `ObjNetMediaServer_Init` (`0x002c85a6`, `12` B): calls `0x2beca4` and returns `r0 = 0`.
  - `ObjNetExternalStreaming_Init` (`0x0031643c`, `12` B): calls `0x3172a8` and returns `r0 = 0`.
  - `_ZN7InfraTp15SetLineTpConfigEP22_InfraTpPositionConfig` (`0x00855e1c`, `1944` B): validates config bounds (`[r1+0..0x1c]`), invokes `0x104c90`/`0x104bcc` logging helpers, and handles invalid/zero bounds cleanly.
- Verified `74` `.dynsym` `SHN_UNDEF` imports and `18` `.rodata` tag strings and promoted all verified items to `DECOMPILED` (`E2400001`).
