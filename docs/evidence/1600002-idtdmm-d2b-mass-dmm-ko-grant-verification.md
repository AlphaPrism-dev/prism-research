# E1600002 — `#dmm-ko` & `#idtdmm` `D2B` Mass Firmware Reference + Original `dmm.ko` Unicorn Grant Verification

- **Date:** 2026-12-13
- **Status:** Verified offline via `tools/research/dmm_d2b_mass_grant_verify.py` and `tests/test_idtdmm_d2b_mass_grants.py`.
- **Inputs:**
  - `ILCE-6400 2.00` (`8.2.6.0`) `dmm.ko` + `DmmConfig.bin` (`77,108` B)
  - `ILCE-6400 2.00` unpacked `nflasha3_unpacked/`, `nflasha15_unpacked/{lib,bin,codec}`
- **Receipt:** `artifacts/tests/tier1-idtdmm-e9654/receipt.json` (SHA-256 `1e46b9f3387e3f90...`)

## 1. Results (`477` of `523` non-`SPEC_READY` `D2B` units promoted to `SPEC_READY`)

- Every promoted unit satisfied **both** strict-bar gates:
  1. **Firmware reference:** Exact 4-byte aligned 32-bit literal reference in `ILCE-6400 2.00` unpacked firmware (`av-cam.bin`, `lib*.so`, `bin/*`, or `vcd_firmware.bin`).
  2. **Original `dmm.ko` Unicorn grant:** `dmm_unit_ctrl_Alloc` (`tests.test_idtdmm_d2b_avcam_site_grants._grant(unit, 1, 0, rule)`) returned `ret == 0` with non-zero `PA > 0` and `size > 0`.
- **Updated `D2B` counts (`592` total):** `546 SPEC_READY`, `29 DECOMPILED`, `17 LOCATED`, `0 UNMAPPED` (`46` units without both a firmware reference and non-zero `dmm.ko` grant remain fail-closed at `DECOMPILED`/`LOCATED`).
- **`D1A` & `D1B` fail-closed:** `idt-header-words` (`LOCATED`), `rcraw-page` (`DECOMPILED`), and `vph-ch51-buffers` (`DECOMPILED`) remain unchanged pending hardware block/YUV geometry derivation.
