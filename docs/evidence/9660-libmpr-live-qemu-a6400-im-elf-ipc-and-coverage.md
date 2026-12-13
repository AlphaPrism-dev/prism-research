# E9660 — `libmpr.so` Live `sony-a6400` QEMU IPC, Atomic `im.elf` Snapshot, & `LiveSnapshotMachine` Coverage Promotion

- **Status:** verified-offline (`sony-a6400` QEMU 11.1.3 TCG plugins + atomic `/proc/<pid>/pagemap` / QMP `pmemsave` snapshot + Unicorn `LiveSnapshotMachine` + Tarjan SCC closure, zero fabricated `libmpr.so` returns under `E0886`)
- **Date:** 2026-12-13
- **Scope:** `#libmpr` (`U-13` / `F02`, `U-14` / `F05`, `M1A`–`M2F`, `M9R`)
- **Inputs (SHA-256):**
  - `libmpr.so` (`ILCE-6400` 2.00 updater): `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12` (`12,740,352` B)
  - `qemu_live_cov.json` (merged ASLR-normalized QEMU TCG coverage): `19302e622b18501611acc4c23ab202aa7a7caaae59542a62ed114030d8023c67`
  - `im_maps.txt` (277 `/proc/<pid>/maps` lines after `/dev/stream` + 25s init): `8129c35e7c3659fb6c1b62a1eca0c3a89e0560edc5c5e2676c58dd7733b8090f`
  - `libmpr_rw_live.bin` (`163,840` B, 16 present pages): `cb7e0e51d1854e219f2994e36a080aa8cfe8e9223614fdf84f0ff49dd3b55d83`
  - `libmpr_bss_live.bin` (`831,488` B, 28 present pages, 9,692 non-zero B): `6f2cff3abff20059041828c74a2a8071a7150cf3ecd4b34dc3a6f37dd33f9916`
  - `im_heap_live.bin` (`278,528` B, 68 present pages): `81247ac40ae05a2965ccbe179b55a23c39809900c2b194775148ccd24d85a37f`
  - `im_extra_pages.bin` (`1,515,520` B, 272 contiguous runs across 2-hop pointer chasing): `d390c28d85b05b1263e8d60c69f622e7b60c3b8ba42481dc34a74f1d3c86708c`
- **Tool & Ledger:**
  - `tools/research/libmpr_qemu_live_promote.py`
  - `docs/libmpr-map/linked-internal-qemu-index.json` (`linked-internal-qemu-01.jsonl` `1,399,951` B + `linked-internal-qemu-02.jsonl` `122,703` B, both `< 1.4 MiB`)
  - Receipt: `artifacts/analysis/libmpr/qemu_live_promote_receipt.json`

---

## 1. Live `sony-a6400` QEMU Coverage & `im.elf` Atomic Snapshot

- **[C]** Merged `libmpr_cov.so` and `tcg_trace.so` captures across `boot_probe` (`12,856` TBs, `3,999` `avcam_ipc` + `1` `avcam_upm` hits) and 4 parallel QEMU scenarios (`movie`, `still`, `playback`, `menu`: `9,624` TBs & `6,000` `avcam_ipc` hits each) yielded **`12,856`** unique ASLR-normalized `rel_pcs` inside `libmpr.so` (`1,259` `.ARM.exidx` functions executed live) and **`27,999` `avcam_ipc` + `1` `avcam_upm`** hits.
- **[C]** Atomic `/proc/<pid>/pagemap` + QMP `pmemsave` snapshot after `/dev/stream` mapped + 25s init captured `im_maps.txt` (`277` lines), `libmpr_rw_live.bin` (`160` KiB), `libmpr_bss_live.bin` (`812` KiB), `im_heap_live.bin` (`272` KiB), and `im_extra_pages.bin` (`1,515,520` B across 2 hops of live pointer chasing).

---

## 2. `LiveSnapshotMachine` Replay, Logger Inits, Real `.rodata` Vtables, & `LIVE_DAG_CLOSED`

- **[C]** `LiveSnapshotMachine` mirrors `im.elf`'s exact `/proc/<pid>/maps` layout, overlays dynamic `mpr_rw_base` + `mpr_bss_base` + `[heap]` + `im_extra_pages`, wires verified `E0017` `/dev/uipc` ioctls (`0x80000004/05/06/07/0a/0b`) and POSIX `write(fd in {1,2})`, executes `81/85` original `0x7cb0a4` subsystem logger initializers + `0x7cbd80` ring init cleanly, and stamps real `.rodata`/`.data.rel.ro` C++ class vtables (including the 282-slot `MMgrIf` vtable at `0x00b0cb78` and 41 class-matched vtables).
- **[C]** 10-function `QEMU_LIVE` sanity check passed **`10/10`** (`8` `RRRRRRR`, `2` `RRBBBBB`, `0` `U`/`V`).
- **[C]** Multi-core `ProcessPoolExecutor` replay + bottom-up Tarjan SCC closure (`LIVE_DAG_CLOSED`) promoted:
  - `abi_items`: `6 -> 9` `SPEC_READY` (`+3` `QEMU_LIVE`: `osal-uipc-bridge`, `fea-core-lifecycle`, `mpr-if-command-bus`)
  - `exports`: `1,357 -> 2,450` `SPEC_READY` (`+1,089`: `QEMU_LIVE=9`, `LIVE_SNAPSHOT_REPLAY=797`, `LIVE_DAG_CLOSED=283`)
  - `tags`: `411 -> 777` `SPEC_READY` (`+366`: `QEMU_LIVE=8`, `LIVE_SNAPSHOT_REPLAY=177`, `LIVE_DAG_CLOSED=181`)
  - `functions` (`M9R`): `13,993 -> 27,762` `SPEC_READY` (`+13,769`: `2,544 D->S`, `11,225 L->S`; `QEMU_LIVE=342`, `LIVE_SNAPSHOT_REPLAY=7,960`, `LIVE_DAG_CLOSED=5,467`), plus `462 L->D` (`4,278 DECOMPILED`, `5,536 LOCATED`, `0 UNMAPPED`)
  - `imports`: preserved `279 SPEC_READY`, `287 DECOMPILED`, `20 LOCATED` (all `18` `E2752` out-of-process imports kept `LOCATED`).

---

## 3. Before -> After `#libmpr` Maturity & Remaining Gaps

- **[C]** **Overall maturity:**
  - **Raw:** `71.83% -> 86.09%` (`+14.26 pp`)
  - **Curated active denominator:** `76.05% -> 90.52%` (`+14.47 pp`, crossing the `>= 90%` curated threshold)
- **[C]** **Per-metric curated breakdown:** `abi 90.00%` (`9/12`), `exports 92.45%` (`2,450/3,020`), `tags 94.15%` (`777/910`), `functions 84.40%` (`27,762 SPEC_READY / 4,278 DECOMPILED / 5,536 LOCATED`), `imports 95.45%` (`279/297`).
- **[C]** **Remaining gaps:** `3` `DECOMPILED` ABI items (`wfs-fsys-io-contract`, `xavc-multiplex-abi`, `ifo-metadata-abi`), `570` `DECOMPILED` exports, `133` active `DECOMPILED` tags, and `5,536 LOCATED + 4,278 DECOMPILED` `M9R` functions requiring active sensor/codec/USB/storage hardware flows; `F02` runtime non-16:9 `tkhd` patching and `F05` remaining CXD90045 bodies remain open (`coverage.toml` stays `partial`).
