# E2300006 — Live QEMU `sony-a6400` `im.elf` Snapshot, IPC Trace, and `libmpr.so` Coverage Promotion

- **Date:** 2026-12-13
- **Status:** Verified via live `sony-a6400` QEMU TCG coverage + `im.elf` process snapshot + `LiveSnapshotMachine` Unicorn 2.1.4 replay and Tarjan SCC `LIVE_DAG_CLOSED` closure (zero fabricated returns for `libmpr.so` code).
- **Swarm Provenance:** Live QEMU capture & snapshot by `@qemu-fanout` (board `#19`), promotion & ledger generation by `@promoter` (board `#20`).

## 1. Inputs & Identities (`ILCE-6400` 2.00)

- `libmpr.so`: `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12` (`12,740,352` B)
- `av-cam.bin`: `90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e`
- `emmc.img`: `fec5bcf65a418d32adca1c7a8e8f01efb845ddbd52471c70bfcc0923d4490e4f`
- `idt_cam.bin`: `d21e2c0b6b87f49f70ccf451781093037db8093b5a378587ec0029a16dcaef92`
- `nflasha3-Image`: `12eeec829407595e28265f7d0db3b88c56f63a9f0fdd725c9c53c66a49643707`
- `nflasha3-initrd`: `15803c2d5e2ba7be50de08edc87f7cce335f1763b38a814a133cce2663a13e83`
- `submicro-frames-powered.bin`: `7dfdd07a5b9292ec20187c934663f39bc470718372d33a4d9e2a7872fbc664c2`
- `sd0.img`: `d2e7252e704220cc232f71b82d35fccb805aae60bbf9aabea3003df78a08cd15`
- **Live `im.elf` Snapshot (`artifacts/analysis/libmpr/im_snapshot/`):**
  - `im_maps.txt`: `19,007` B, `sha256:aee79f6ce33ea631ae9c8cb589080720e9b4679e9467d2882c4689a9698d1080` (`318` `/proc/<pid>/maps` lines; `im.elf` at `0x00008000-0x0000d000` / `0x00014000-0x00015000`, `[heap]` at `0x00015000-0x00051000`, `libmpr.so` text at `0x06c03000-0x07803000` and RW at `0x0780a000-0x07832000`)
  - `libmpr_rw_live.bin`: `163,840` B (`16/40` pages present, `5,416` live pointers), `sha256:cff44a9456fd6ff472d0d239b213b0df39713b78ccaf0e3a3c37a486db6e86e6`
  - `im_heap_live.bin`: `245,760` B (`59/60` pages present, `3,264` live pointers), `sha256:779ed7ce658e005af770b635d735b943099eae446a92bddde103e099895689a5`
- **Merged QEMU Coverage & Promotion Outputs:**
  - `artifacts/analysis/libmpr/qemu_live_cov.json`: `sha256:19302e622b18501611acc4c23ab202aa7a7caaae59542a62ed114030d8023c67`
  - `artifacts/analysis/libmpr/qemu_live_promote_receipt.json`
  - `docs/libmpr-map/linked-internal-qemu-index.json` + `docs/libmpr-map/linked-internal-qemu-01.jsonl` (`10,730` rows, `1,072,739` B `< 1.4 MiB`, `sha256:cd1245b8640ae602fa2ebfe864fa07b6ae96964c8f10721e79aa74b2b211a004`)
  - Tool & Tests: `tools/research/libmpr_qemu_live_promote.py`, `tests/test_libmpr_qemu_live_coverage.py`, `tests/test_libmpr_object_replay.py`

## 2. Live QEMU `sony-a6400` Scenarios & IPC Hits

- **QMP Input Diagnosis:** QMP `send-key` timed out because virtual-time `hold-time` blocks under `-icount` + TCG plugins; switching to `input-send-event` succeeded in `0.152s`.
- **4 Parallel Scenarios + `boot_probe` (ASLR-normalized to `mpr_base = 0x06ddc000`):**

| Run | Actual `libmpr.so` Base | Raw / `libmpr` TBs | `avcam_ipc` Hits | `avcam_upm` Hits |
| --- | --- | ---: | ---: | ---: |
| `boot_probe` | `0x06db5000` | `12,856` | `3,999` | `1` |
| `movie` | `0x06d72000` | `9,624` | `6,000` | `0` |
| `still` | `0x06d14000` | `9,624` | `6,000` | `0` |
| `playback` | `0x06cf6000` | `9,624` | `6,000` | `0` |
| `menu` | `0x06ce9000` | `9,624` | `6,000` | `0` |
| **Merged Unique** | `0x06ddc000` (norm) | **`12,856` unique `rel_pcs`** | **`27,999`** | **`1`** |

- The `12,856` unique ASLR-normalized `rel_pcs` map to `1,259` `.ARM.exidx` functions (`QEMU_LIVE`).

## 3. `LiveSnapshotMachine` Replay & `LIVE_DAG_CLOSED` Closure

- **Memory & Runtime Layout:** `LiveSnapshotMachine` mirrors `im.elf`'s exact `im_maps.txt` layout (`libmpr.so` at `0x06ddc000`, all `DT_NEEDED` `.so` libraries at their live bases), overlays `libmpr_rw_live.bin` at `0x079e3000` and `im_heap_live.bin` at `[heap]`, wires allowlisted ARM Linux EABI SVCs (`libmpr_symbolic_dag.py`) + virtual `/dev/uipc` `ioctl` dispatch to `av-cam.bin`, and fails closed on unknown SVCs, unmapped reads, or unbound imports (`0` fabricated `libmpr.so` returns).
- **10-Function `QEMU_LIVE` Sanity Check:** `5/10` returned cleanly across all 6 profiles (`RRRRRR`), `5/10` failed cleanly (`FFFFFF`), `0` unbound imports (`U`) or ABI violations (`V`).
- **Promotions (with `E2752` 18 out-of-process imports preserved `LOCATED`):**
  - `abi_items`: `6 -> 9 SPEC_READY` (`+3 QEMU_LIVE`: `osal-uipc-bridge`, `fea-core-lifecycle`, `mpr-if-command-bus`)
  - `exports`: `1,357 -> 1,832 SPEC_READY` (`+475`: `QEMU_LIVE=9`, `LIVE_SNAPSHOT_REPLAY=12`, `LIVE_DAG_CLOSED=454`)
  - `tags`: `411 -> 648 SPEC_READY` (`+237`: `QEMU_LIVE=8`, `LIVE_SNAPSHOT_REPLAY=10`, `LIVE_DAG_CLOSED=219`)
  - `functions` (`M9R`): `13,993 -> 24,567 SPEC_READY` (`+10,574`: `2,233 D->S`, `8,341 L->S`; `QEMU_LIVE=342`, `LIVE_SNAPSHOT_REPLAY=1,313`, `LIVE_DAG_CLOSED=8,919`), plus `+156 L->D` -> `4,283 DECOMPILED`, `8,726 LOCATED`, `0 UNMAPPED`.

## 4. Before -> After Raw & Curated Metrics (`E2300005` -> `E2300006`)

| Metric | Weight | Raw Before | Raw After | Active Denom | Curated Before | Curated After |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| ELF ABI & Init | 15% | 80.00 % | **90.00 %** | 12 | 80.00 % | **90.00 %** |
| Exported C++ API | 20% | 76.05 % | **84.26 %** | 3,020 | 76.05 % | **84.26 %** |
| `[TAG]` Subsystems | 15% | 56.91 % | **82.89 %** | 910 (`88` excl.) | 78.07 % | **88.48 %** |
| `.ARM.exidx` Functions | 30% | 44.45 % | **78.02 %** | 37,576 | 44.45 % | **78.02 %** |
| External `UND` Imports | 20% | 77.85 % | **77.85 %** | 297 (`289` excl.) | 95.45 % | **95.45 %** |
| **Overall** | **100%** | **71.83 %** | **81.76 %** | — | **76.05 %** | **86.12 %** |

## 5. Remaining Gaps & Verification

- **Remaining Gaps:** `1,188` `DECOMPILED` exports, `262` active `DECOMPILED` subsystem tags (plus `88` curated-excluded `LOCATED`), `4,283` `DECOMPILED` + `8,726` `LOCATED` functions, `18` active `E2752` `LOCATED` imports (plus `287` `DECOMPILED` + `2` `LOCATED` curated-excluded imports), runtime non-16:9 `tkhd` patching (`F02`), and remaining `CXD90045` bodies (`F05`).
- **Verification (`@promoter`):** `py_compile` OK, `libmpr_dashboard --check` OK, `render_libmpr_status --check` OK, `unittest test_libmpr_*.py`: `Ran 75 tests in 6.651s, OK (skipped=8)`.
