# E2300002 — `#libmpr` Deep Verification: `imports`, `ABI`, `tags`, `exports`, and TLS-Fixed `M9R` Replay

- **Date:** 2026-12-13
- **Status:** Verified offline via `tools/research/libmpr_deep_verify.py` and `tests/test_libmpr_deep_verify.py`.
- **Inputs:** `ILCE-6400 2.00` (`8.2.6.0`) `libmpr.so` (`40a86215a4a03d30...`) + `273` `.so` files in `firmware.tar_unpacked`.
- **Ledger / Receipt:** `docs/libmpr-map/linked-internal-deep-index.json` + `linked-internal-deep-01.jsonl` (`3,171` rows), `artifacts/tests/tier1-libmpr-e9655/receipt.json`.

## 1. Verified Promotions (`52.65% -> 64.65%` Strict-Bar Maturity)

- **`imports` (`+279 -> SPEC_READY`):** Resolved `279` (excluding `18` `E2752` out-of-process OSAL/DMM imports kept `LOCATED`) of `586` `UND` imports against `273` firmware `.so` files (`289` symbols such as `ff4_l_vurec_*` and `DvdRecBufferFilter::*` have no `.so` provider in the firmware tree and remain fail-closed at `DECOMPILED`/`LOCATED`).
- **`abi` (`+1 -> SPEC_READY`):** Promoted `tkhd-stsd-writer-abi` (`M2B`) backed by `E2300001` / `tests/test_libmpr_non169_mp4.py`.
- **`tags` (`+904 -> DECOMPILED`):** Verified `904` non-CLI subsystem `.rel.dyn` `R_ARM_RELATIVE` string pointer loads in Unicorn; `88` CLI/punctuation/unreferenced tokens (`-c`, `-f`, `-options`, `----`, etc. per `E0886`) remain `LOCATED`.
- **`exports` (`+663 -> SPEC_READY`) & `M9R functions` (`+3,171 LOCATED -> DECOMPILED`):** Fixed ARM NPTL `TPIDRURO = 0x08068800` (`[TPIDRURO - 0x4c0 + 0x68] = tid=1`) in `ObjectMachine`, resolving `libpthread` null-TLS faults (`0x10806bbe`) without synthesizing any `libmpr.so` returns.

## 2. Honest Strict-Bar Ceiling

- Under `E0886`'s strict bar, `#libmpr` reaches **`64.65%`** (capped below `90%` by `289` absent-provider `UND` imports, `E0886`-downgraded CLI/punctuation `tags`, `7` `DECOMPILED` ABI items like `osal-uipc-bridge` whose `av-cam.bin` peer is open, and `M9R` concrete-replay functions earning `DECOMPILED` `0.60` rather than `SPEC_READY` `1.0`).
