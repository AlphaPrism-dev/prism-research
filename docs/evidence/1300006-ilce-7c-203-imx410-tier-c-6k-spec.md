# E1300006 — ILCE-7C FW 2.03 `IMX410` Tier C 6K Full-Gate (`150`-Site Research Spec, Default OFF)

- **Date:** 2026-12-21
- **Status:** Verified offline (static disassembly, stock-byte checks against `0c77df57...`, `100.0%` `FE` parity with `ILCE-7M3` `e1b0f84e...`, Cortex-A5 Thumb-2 Unicorn 2.1.4). **Not yet tested in QEMU 4K 24p MMIO or on physical `ILCE-7C` silicon.** Kept out of the default Tier A `OpenGate.mod` (`3,988 B`, `OG_PATCH_COUNT=3`) until `IMX410` `reglist` Y-window + `DrvSGC1` are confirmed.

## 1. Complete `150`-Site Candidate Spec (`0` Overlap with Tier A)

| Group | Count | `ILCE-7C` FW 2.03 VA / PA | Formula / Change |
| :--- | ---: | :--- | :--- |
| `FE_REC_0A` (`0x500 B`) | `65` | `0x63e7d06c` (`PA 0x03e7d06c`) | `dy = +624` (`3392→4016`), `half +312`, `quarter +156`, `+0x20e: 5818 → 6888`; `+0x0FA = 0` skipped (`IMX410` vs `IMX284`). `1,280/1,280 B` identical to `ILCE-7M3` `0x63e0d798`. |
| `FE_REC_19` (`+0x5400`) | `65` | `0x63e8246c` (`PA 0x03e8246c`) | Identical `65` offsets; `1,280/1,280 B` identical to `ILCE-7M3` `0x63e12b98`. |
| `Ifmt1` (`U32`) | `13` | `0x63e8632c..0x63e8653c` | `0xfc0a1420/1434/143c/1454/1d20/1d44/1d50/1d74/1e74/1e88/1e90/1ecc` lifted by `+624`; `0xfc0a1d14` `Y_START`: `0x01440101 → 0x000c0101` (`324 → 12`). |
| `DFE_D6` (`U32`) | `3` | `0x63e86bd8..0x63e86bf8` | `0xfc0ad620/d62c/d63c` lifted by `+624` (`3436→4060`, `3436→4060`, `3426→4050`). |
| `DFE_70` (`U32`) | `1` | `0x63e8a2ac` (`PA 0x03e8a2ac`) | `0xfc0a7018`: `0x0027baf0` (`760 × 3426`) → **`0x002ef770`** (`760 × 4050`). |
| `FUN_63bbc330` `VTOTAL` | `3` | `0x63bbc774`, `0x63bbc7a4`, `0x63bbc81c` | `movw #0x1296` (`4758`) → **`movw #0x1496`** (`5270`, `+0x200`), matching Sony's own full-gate `IMX410` branch at `0x63bbc804` (`0x1496`, height limit `0x1000 = 4096`). |

## 2. Verification (`tests/test_opengate_ilce7c_tier_c.py`)

- `DFE_70` arithmetic: `760 × 3426 == 0x0027baf0`, `760 × 4050 == 0x002ef770`.
- Non-overlap: `150` unique PAs, `0` overlap with Tier A's `3` sites (`0x03964C8E`, `0x03DDEB38`, `0x03DDEB52`).
- Stock bytes: `17/17` DFE `(reg, val)` pairs, `130/130` `FE_REC` offsets, `3/3` `FUN_63bbc330` `movw #0x1296` sites matched `ILCE-7C` FW 2.03 `av-cam.bin`.
- Cross-body parity: `FE_REC_0A` and `FE_REC_19` (`2,560 B` total) matched `ILCE-7M3` FW 4.04 byte-for-byte.
- Unicorn (`FUN_63bbc330` tail `0x63bbc818..0x63bbc844`): stock `[r8+6] = 0x1296` (`4758`), patched **`0x1496`** (`5270`).

## 3. Honest Remaining Gaps Before Any Physical 6K Test

1. `IMX410` `reglist` Y-window rows (`Y_START` / `Y_SIZE` / full-gate unlock around `0x645e5536`) are not yet decoded.
2. `DrvSGC1` (`0xfc0a1224 / 1244 / 125c`) and `Ifmt0` (`0xfc0a13xx / 1cxx`) equivalents for `4K 24p` are not yet isolated in `ILCE-7C`.
3. `FUN_63bbc330` `0x1296 → 0x1496` raises `[r8+6]` by `+0x200` (`+512` lines); full-system `-M sony-a7c` QEMU 4K 24p MMIO replay of all `150` sites is still required before any silicon test.
