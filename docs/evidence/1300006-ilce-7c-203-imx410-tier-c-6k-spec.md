# E1300006 — ILCE-7C FW 2.03 `IMX410` Tier C 6K Full-Gate (`163`-Site Research Spec, Default OFF)

- **Date:** 2026-12-21
- **Status:** Verified offline (static disassembly, stock-byte checks against `0c77df57...`, `100.0%` `FE` parity with `ILCE-7M3` `e1b0f84e...`, Cortex-A5 Thumb-2 Unicorn 2.1.4). **Not yet tested on physical `ILCE-7C` silicon.** Kept separate (default OFF) from the verified Tier A `OpenGate.mod` (`3,988 B`, `OG_PATCH_COUNT=3`).

## 1. DFE Descriptor `0x645e2f80` Root Structure (`ILCE-7C` 4K 24p)

Resolving pointers to `Ifmt1` (`0x63e86318`) pinpointed `ILCE-7C` FW 2.03's 4K 24p DFE descriptor at **`0x645e2f80`**:

| Slot | Pointer | Meaning |
| :--- | :--- | :--- |
| `+0x00` | `0x63e86318` | `Ifmt1` (`0xfc0a14xx/1dxx/1exx`, `13` ceiling/Y_START sites) |
| `+0x04` | `0x63e8711c` | **`Ifmt2`** (`0xfc0a24xx/2dxx/2exx`, `13` mirror ceiling/Y_START sites) |
| `+0x08` | `0x00000000` | **`NULL` — no `DrvSGC1` (`0xfc0a12xx`) table on this descriptor** (confirmed `0` 4K-height `0xfc0a1224/1244/125c` or `0xfc0a13xx/1cxx` pairs across the entire `17.4 MB` `av-cam.bin`) |
| `+0x0C` | `0x63e86bc4` | `DFE_D6` (`0xfc0ad620/d62c/d63c`, `3` sites) |
| `+0x20` | `0x63e8a290` | `DFE_70` (`0xfc0a7018`: `0x0027baf0` → `0x002ef770`; hardware stride `0xfc0a701c = 760`, raw line width `0xfc0a7068 = 6080`) |

## 2. Complete `163`-Site Candidate Spec (`0` Overlap with Tier A)

| Group | Count | `ILCE-7C` FW 2.03 VA / PA | Formula / Change |
| :--- | ---: | :--- | :--- |
| `FE_REC_0A` (`0x500 B`) | `65` | `0x63e7d06c` (`PA 0x03e7d06c`) | `dy = +624` (`3392→4016`), `half +312`, `quarter +156`, `+0x20e: 5818 → 6888`; `+0x0FA = 0` skipped (`IMX410` vs `IMX284`). `1,280/1,280 B` identical to `ILCE-7M3` `0x63e0d798`. |
| `FE_REC_19` (`+0x5400`) | `65` | `0x63e8246c` (`PA 0x03e8246c`) | Identical `65` offsets; `1,280/1,280 B` identical to `ILCE-7M3` `0x63e12b98`. |
| `Ifmt1` (`U32`) | `13` | `0x63e8632c..0x63e8653c` | `12` line-ceiling words `+624`; `0xfc0a1d14` `Y_START`: `324 → 12` (`0x01440101 → 0x000c0101`). |
| `Ifmt2` (`U32`) | `13` | `0x63e87130..0x63e87340` | Exact channel-2 mirror of `Ifmt1`: `0xfc0a2420/2434/243c/2454/2d20/2d44/2d50/2d74/2e74/2e88/2e90/2ecc` `+624`; `0xfc0a2d14` `Y_START`: `324 → 12`. |
| `DFE_D6` (`U32`) | `3` | `0x63e86bd8..0x63e86bf8` | `0xfc0ad620/d62c/d63c` `+624` (`3436→4060`, `3436→4060`, `3426→4050`). |
| `DFE_70` (`U32`) | `1` | `0x63e8a2ac` (`PA 0x03e8a2ac`) | `0xfc0a7018`: `0x0027baf0` (`760 × 3426`) → **`0x002ef770`** (`760 × 4050`). |
| `FUN_63bbc330` `VTOTAL` | `3` | `0x63bbc774`, `0x63bbc7a4`, `0x63bbc81c` | `movw #0x1296` (`4758`) → **`movw #0x1496`** (`5270`, `+0x200`, matching Sony's own full-gate `IMX410` branch at `0x63bbc804`, height limit `0x1000 = 4096`). |

## 3. Verification (`tests/test_opengate_ilce7c_tier_c.py`)

- `DFE_70` arithmetic: `760 × 3426 == 0x0027baf0`, `760 × 4050 == 0x002ef770` (stride `760` confirmed by `0xfc0a701c = 0x02f8`).
- Non-overlap: `163` unique PAs, `0` overlap with Tier A's `3` sites (`0x03964C8E`, `0x03DDEB38`, `0x03DDEB52`).
- Stock bytes: **`30/30`** DFE `(reg, val)` pairs, `130/130` `FE_REC` offsets, `3/3` `FUN_63bbc330` `movw #0x1296` sites matched `ILCE-7C` FW 2.03 `av-cam.bin`.
- Cross-body parity: `FE_REC_0A` and `FE_REC_19` (`2,560 B` total) matched `ILCE-7M3` FW 4.04 byte-for-byte.
- Unicorn (`FUN_63bbc330` tail `0x63bbc818..0x63bbc844`): stock `[r8+6] = 0x1296` (`4758`), patched **`0x1496`** (`5270`).
- **Live booted `-M sony-a7c` QEMU `11.1.3` RAM check (`QMP pmemsave` at `[VPH] ch53`):** **`163/163` exact match (`0` mismatches)** across `6` distinct 4 KiB pages (`0x03bbc000` [3], `0x03e7d000` [65], `0x03e82000` [65], `0x03e86000` [16], `0x03e87000` [13], `0x03e8a000` [1]), with **`0` page crossings**.

## 4. `IMX410` `0x645e43c6..0x645e59fe` Table Decode (Negative for `Y_START`/`Y_SIZE`)

- Decoded all `237` rows (`stride = 0x18`, 5 columns): each row stores `[val[0..4], pad, ptr->(flags:u16, reg_addr:u16)]` pointing into `0x64640000..0x64650000` (e.g. `row[186] 0x645e5536 → reg 0x0794`, `row[188..189] → reg 0x0236/0x0237 = [1706, 1415, 1097, 569, 550]`, `row[207] → reg 0x0001`).
- Exhaustive scan confirmed **`0` rows** in `0x645e43c6..0x645e59fe` encode `Y_START`/`Y_SIZE` (`3370..3468` or `4000..4050`), and **`0`** `(Y_START, Y_SIZE)` `U16` pairs appear in `0x645c0000..0x64650000`. Sensor window height/start must therefore live outside this analog/timing table (likely dynamic inside the `IMX41019C_Imager` driver).

## 5. Remaining Boundaries Before Physical 6K Test

1. Sensor `Y_START`/`Y_SIZE` write path inside `IMX41019C_Imager` remains to be located dynamically (not stored in `0x645e43c6..0x645e59fe`).
2. Full 4K 24p movie capture MMIO trace of the patched `163` sites (not just boot-time RAM parity) and guarded physical `ILCE-7C` silicon testing remain pending.
