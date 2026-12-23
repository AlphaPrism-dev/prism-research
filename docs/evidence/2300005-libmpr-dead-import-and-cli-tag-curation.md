# E2300005 — `#libmpr` Dead-Import & CLI-Tag Denominator Curation + Unicorn Tag-Consumer Verification

- **Date:** 2026-12-13
- **Status:** Verified offline via `tools/research/libmpr_denom_curation.py` and `tests/test_libmpr_denom_curation.py`.
- **Inputs:**
  - `ILCE-6400 2.00` (`8.2.6.0`) `libmpr.so` (`12,740,352` B, `sha256:40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12`)
  - All `455` ELF files (`273` `.so` shared libraries) under `firmware/extracted_Update_ILCE6400V200/firmware.tar_unpacked/`
  - `docs/libmpr-map/denominators.json` and `docs/libmpr-map/shards/*.json` (left byte-untouched)
- **Artifacts / Manifests:**
  - `docs/libmpr-map/curation_e9659.json` (SHA-256-pinned curation manifest)
  - `artifacts/analysis/libmpr/tag_spec_ready_receipt.json` (Unicorn-verified consumer functions for `411` genuine subsystem tags)
  - `docs/libmpr-map/libmpr_progress.json`, `docs/libmpr-map/libmpr_progress.md`, `docs/images/libmpr-status.svg`

## 1. Fail-Closed Curation Rules & Counts

1. **Absent-Provider `UND` Imports (`289` excluded; `18` `E2752` preserved):**
   - Scanned all `455` ELF files (`273` `.so` libraries) in the `ILCE-6400 2.00` firmware tree.
   - Confirmed `0` providers for all `289` non-`SPEC_READY`, non-`E2752` `UND` imports (`287` `DECOMPILED` + `2` `LOCATED` weak CRT hooks `_Jv_RegisterClasses`, `__gmon_start__`).
   - Decoded all `571` `.plt` stubs to exact `.rel.plt` GOT slots and disassembled `.ARM.exidx` functions in `.text`: `11` have `0` `.text` PLT call sites and `278` belong to unshipped/dead-linked feature modules (`ff4_l_vurec_*`, `ff4_l_vuplay_*`, `Dvd*Filter`, `DvAvi*Filter`, `M2ps*Filter`, `MovieConvertorIf`, `cca*`) with `0` firmware providers.
   - All `18` `E2752` out-of-process imports (`DmmAccess::*`, `date_time_add_seconds`, `osal_*`) are explicitly preserved in the active denominator (`297 = 586 - 289`).

2. **Non-Subsystem CLI / Punctuation / Format `LOCATED` Tags (`88` excluded):**
   - Documented all `88` `LOCATED` tokens (`-c`, `-f`, `-options`, `-r`, `----`, numeric tokens `10..17`, 2-char tokens, and CLI shell/parameter help strings such as `[AccessPath]`, `[BgmNo01]`, `[writeSize]`), reducing the active `tags` denominator from `998` to `910`.

3. **Unicorn Tag-Consumer Verification (`+411` `SPEC_READY` tags):**
   - Mapped `846` of `910` `DECOMPILED` subsystem tags to `636` unique `.ARM.exidx` consumer functions in `.text` via their `.rel.dyn` `R_ARM_RELATIVE` literal-pool slots.
   - Executed each consumer function in `ObjectMachine` (`LinkedImage("libmpr.so")` + `E2300002` ARM NPTL TLS `TPIDRURO=0x08068800`, `[TPIDRURO-0x4c0+0x68]=tid=1`, zero fabricated `libmpr.so` returns).
   - `411` subsystem tags had at least one consumer function return cleanly (`"R"`) across `>= 2/4` object-buffer profiles, recorded in `artifacts/analysis/libmpr/tag_spec_ready_receipt.json`.

## 2. Raw vs. Curated Active-Denominator Maturity

| Metric | Weight | Raw Maturity | Raw Denom | Excluded | Active Denom | Curated Maturity |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| ELF ABI & Init | 15% | 80.00 % | 12 | 0 | 12 | 80.00 % |
| Exported C++ API | 20% | 76.05 % | 3,020 | 0 | 3,020 | 76.05 % |
| `[TAG]` Subsystems | 15% | 56.91 % | 998 | 88 | 910 | 78.07 % |
| `.ARM.exidx` Functions | 30% | 44.45 % | 37,576 | 0 | 37,576 | 44.45 % |
| External `UND` Imports | 20% | 77.85 % | 586 | 289 | 297 | 95.45 % |
| **Overall** | **100%** | **64.65 %** | — | **377** | — | **71.35 %** |

## 3. Repeatability

```powershell
& "C:\Program Files\Python312\python.exe" -m tools.research.libmpr_denom_curation --check
& "C:\Program Files\Python312\python.exe" -m tools.research.libmpr_dashboard --out docs/libmpr-map --check
& "C:\Program Files\Python312\python.exe" -m tools.research.render_libmpr_status --check
& "C:\Program Files\Python312\python.exe" -m unittest tests.test_libmpr_denom_curation tests.test_libmpr_phase0 tests.test_libmpr_process_scope -q
```
