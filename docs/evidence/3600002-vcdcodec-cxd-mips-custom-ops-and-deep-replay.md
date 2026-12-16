# E3600002 — `#vcdcodec` Live Unicorn String-Consumer Proof & KSEG1-MMIO Function Replay

- **Date:** 2026-12-13
- **Status:** Verified offline via `tools/research/vcdcodec_deep_verify.py` and `tests/test_vcdcodec_deep_verify.py`.
- **Inputs:** `ILCE-6400 2.00` (`8.2.6.0`) `vcd_firmware.bin` (`5,445,340` B, SHA-256 `18b06ba859d7849c...`) + `artifacts/analysis/vcdcodec-map/vcdcodec_map.sqlite`.
- **Ledger / Receipt:** `docs/vcdcodec-map/mips-deep-index.json` + `mips-deep-01.jsonl` (`21` rows), `artifacts/tests/tier1-vcdcodec-e9656/receipt.json`.

## 1. Results & Honest Strict-Bar Ceiling

- **`strings` (`1,937` total, `20%` weight):**
  - `204` strings promoted to **`SPEC_READY`** via live Unicorn MIPS32LE `lui + addiu/ori` materialization verification.
  - `982` additional strings promoted/kept at **`DECOMPILED`** (`1,186` of `1,937` total resolved across all `11,764` functions).
- **`functions` (`11,764` total, `30%` weight):**
  - Mapped KSEG1 MMIO scratch (`0x1F000000..0x1FFFFFFF`) in `UnicornMipsVerifier` and replayed remaining `LOCATED` functions across 4 profiles (`PROFILES[0,5,7,9]`), promoting `21` additional `C9R` functions to **`DECOMPILED`**.
  - `2,071` `UNMAPPED` functions with Sony CXD custom MIPS32 opcodes (`SPECIAL2 0x26`, `0x3f:0x3f`, etc.) and `58` SABIN ZIMA DSP containers (`20%` weight, locked at `DECOMPILED` `0.60`) remain fail-closed.
