# E2400003 - libObj.so ELF ABI (10/10), External UND Imports (1,918/1,919), and [TAG] Subsystems (1,512/1,548) Live Unicorn Verification

- **Date:** 2026-12-14
- **Scope:** 100% offline analysis and live ARM/Thumb-2 Unicorn 2.1.4 execution of the packaged ILCE-6400 firmware 2.00 updater (`libObj.so` + 44 linked firmware ELFs + `ld-2.11.2.so` + `viewUnified2.so`). No camera, USB, `/dev/mem`, SD, or network access.
- **Disjointness:** Modifies **only** `abi_items`, `imports`, and `tags` in `docs/libobj-map/shards/*.json`. All `exports` (1,853) and `functions` (60,213) remain 100% byte-identical to `4741d7012` (disjoint from E2400002).

## 1. Summary of Results

| Metric | Weight | Before (base `4741d7012`) | After (`E2400003`) | States (`E2400003`) | Denominator |
| --- | ---: | ---: | ---: | --- | ---: |
| ELF ABI & Init | 15% | 72.50 % | **100.00 %** | `10 SPEC_READY` | 10 |
| External `UND` Imports | 20% | 37.82 % | **99.98 %** | `1,918 SPEC_READY`, `1 DECOMPILED` | 1,919 |
| `[TAG]` Subsystems | 15% | 31.11 % | **99.07 %** | `1,512 SPEC_READY`, `36 DECOMPILED` | 1,548 |
| Exported C++ API | 20% | 56.44 % | 56.44 % (untouched) | unchanged | 1,853 |
| `.ARM.exidx` Functions | 30% | 29.89 % | 29.89 % (untouched) | unchanged | 60,213 |
| **Overall `#libobj` Maturity** | **100%** | **43.36 %** | **70.11 %** | raw weighted score | — |

## 2. Inputs, Tools, and Pinned Receipts

| Artifact | Size | SHA-256 |
| --- | ---: | --- |
| `nflasha15_unpacked/lib/libObj.so` (ELF32 LE ARM, Thumb-2) | 20,860,436 B | `60ffd2b0f31f4bc139a7c13a4f62c25cdeb6a531ad5ef35df48471e6e36e88b1` |
| `nflasha15_unpacked/lib/viewUnified2.so` (cross-lib DefRootView replay) | 11,530,552 B | `1e2867b6bff2d4fd4d3b93bacf8c7da0b9a86f266b4ba1763230e33badb6e7f2` |
| `nflasha7_unpacked/lib/ld-2.11.2.so` (live dynamic linker replay) | 101,720 B | `7c215cee6c4175079d69cb1433c6be90189e793f6e44f068ed6ac97621dd7a2c` |
| `nflasha3_unpacked/vmlinux.bin` (kuser helper page template) | — | `12eeec829407595e28265f7d0db3b88c56f63a9f0fdd725c9c53c66a49643707` |
| Deterministic receipt `artifacts/tests/tier1-libobj-e9904/e9904_receipt.json` | — | `fda922992470462ac8f49c23494454824bccf6d8a61a894b4a30a7f7976bcf50` |
| Tracked summary `docs/libobj-map/tags_abi_imports_e9904_summary.json` | tracked | verified by `--check` and unit tests |

- **Tool:** `tools/research/libobj_e9904_promote.py` (`--write`, `--write-receipt`, `--check`, `--live`)
- **Tests:** `tests/test_libobj_e9904_promote.py`
- **Runtime:** Python 3.12, Unicorn 2.1.4, Capstone, pyelftools.

## 3. Track 1 — ELF ABI & Init (`10/10 SPEC_READY`, 100.00 %)

The 4 existing `SPEC_READY` ELF ABI items (`elf-header-phdr`, `arm-exidx-unwind` 59,614 entries, `init-array-ctors` 269 entries, `plt-rel-plt-abi` 2,547 `.rel.plt` slots) were re-confirmed directly from the ELF sections. All 6 remaining ABI items were verified through **194 live Unicorn 2.1.4 test cases** with zero fabricated firmware returns:

1. **`O1A` `def-root-view-boot` (`DECOMPILED -> SPEC_READY`):** All 98 baseline `libobj_abi_replay.o1a_cases` (DefRootView abstract bases, `ModelRoot::onGetInfo` cases `0..10`, `getAppBootType`/`getAppEeCap`/`getModelBaseBootType`, `ViewManager::getModelInfo`) **plus** live cross-library replay mapping `viewUnified2.so` at `0x10000000` and invoking concrete `DefRootView::ActionDummy` (`vtable 0x8e33d8` -> concrete override `0x102a3e50`) through `libObj.so` `ActionBase` run helper `0x404ba0` (clean return with `0x102a3e50` verified in execution trace).
2. **`O1B` `ux-viewbase-abi` (`DECOMPILED -> SPEC_READY`):** Live Unicorn replays of `ViewBase` primary vtable (`0x0133cb50`) relative stubs (`0x3ebabc`, `0x3ebac4`, `0x3ebad2`, `0x3ebada`, `0x3ebae2`), `View::GetEventDispatchMode` (`0x840d40`), `ViewBase::UserGetBootFailCautionId` (`0x3ebaf8` -> `View::getView`), `ViewBase::Completed` (`0x3ee462`), and `WidgetLayouter` singleton lifecycle (`0x5ca2a0` reading `.bss 0x013ef5f4` both uninitialized `0` and initialized, plus `sys_initialize` `0x5cb700` -> `malloc(0xe0)`).
3. **`O1C` `gen-menu-data-abi` (`DECOMPILED -> SPEC_READY`):** All 49 baseline `CmnViewMenuData` live replays (`o1c_cases`), all 71 RTTI-verified `GEN_*` classes (`gen_hierarchy`), plus live Unicorn replays of concrete `GEN_IconBalloon::setDirection(3)` (`0x3c7a34`), `getDirection()==3` (`0x3c7a3e`), and `setBalloonAnimeEnable(1)` (`0x3c7cfe`).
4. **`O2A` `model-camera-state` (`LOCATED -> SPEC_READY`):** Live Unicorn replays of `ModelManager::checkStatus` (`0x8482be`, 0/1), `View::hasModelControl` (`0x840d9c`, match/mismatch), all 7 arms of `DefStruct::CAMERA_MODE` `tbb` mapper (`0x8b1ae0`: `0..5 -> CAMERA_MODE_STILL..PBCAP`, `6 -> *** UNKNOWN ***`), `ModelCameraToInstance` (`0x4d32e0` -> `_Znwj(0x6434)`), and `ModelMediaToInstance` (`0x5d14c8` -> `_Znwj(0x160)`).
5. **`O2B` `inf-movie-encoder-abi` (`DECOMPILED -> SPEC_READY`):** Live Unicorn replays of `ModelDemoMoviePbToInstance` (`0x527c6c` -> `_Znwj(0xa4)`), `ModelMediaDemoMovieToInstance` (`0x5d9e24` -> `_Znwj(0xa4)`), `ModelMovieRecToInstance` (`0x6190a4` -> `_Znwj(0x488)`), `ModelMovieRecManualSubToInstance` (`0x639b78` -> `_Znwj(0x108)`), `ObjMovieRecorder_Create` (`0x8f8b54`), `ObjMovieRecorder_Destroy(NULL)` (`0x8f8b7a`), and `blogEventSequence` (`0x847f5c` -> `memset(buf, 0, 0x12)`).
6. **`O2D` `obj-display-renderer` (`DECOMPILED -> SPEC_READY`):** Live Unicorn replays of `GRM_fbrmSetScreenPreference` (`0x65e7cc`: `1..4` mapped to indices `0..3` at `__cxa_guard_acquire`; `0` and `5` rejected to `stderr`), `ObjRenderer_Create`/`Destroy(NULL)` (`0x1e1a4c`/`0x1e1a78`), `ObjDisplay_Create`/`Destroy(NULL)` (`0xda3f84`/`0xda3fb0`), and `HighlightManager::suspend`/`resume` (`0x4096f4`/`0x4096fa`).

## 4. Track 2 — External `UND` Imports (`1,918/1,919 SPEC_READY`, 99.98 % raw)

Original `ld-2.11.2.so` (`setup_hash` at `0x809C` and `_dl_lookup_symbol_x` at `0x7534`, with full `.gnu.version` checking) was executed live in Unicorn 2.1.4 across all 45 mapped firmware ELFs (`libObj.so` + its 41-library `DT_NEEDED` closure + 3 sibling `nflasha15/lib/` process-scope provider libraries):

- **`1,911 / 1,919` (`SPEC_READY`, `LD_LOOKUP_LIVE_CLOSURE`):** Resolved live inside `libObj.so`'s 41-library `DT_NEEDED` closure (`libmpr.so` 370, `libMWF.so` 323, `libBizFw.so` 236, `libBizFw2.so` 197, `libc.so.6` 159, `dataflowInfraFramework.so` 138, `libmprctrl.so` 93, `libstdc++.so.6` 93, and 21 additional libraries).
- **`5 / 1,919` (`SPEC_READY`, `LD_LOOKUP_LIVE_GLOBAL`):** Resolved live in sibling `nflasha15_unpacked/lib/` process-scope libraries (`libInfraRemote.so` 2: `InfraRemoteUsb::InfraRemoteUsb/D1`; `libInfraCameraProfile.so` 1: `InfraCameraProfile::ReleaseInstance`; `libInfraKikiLogGenerator.so` 2: `kikilog_set_notify_cb`, `kikilog_clear_notify_cb`).
- **`2 / 1,919` (`SPEC_READY`, `LD_WEAK_NULL_CRT_REPLAY`):** Standard GCC weak CRT hooks (`__gmon_start__`, `_Jv_RegisterClasses`) returned `NULL` cleanly in `_dl_lookup_symbol_x` and were live-replayed through `call_gmon_start` (`0x104910`, both `GOT=0 -> return` and `GOT!=0 -> plt:__gmon_start__`) and `frame_dummy` (`0x104968`, `JCR=0 -> return`).
- **`1 / 1,919` (`DECOMPILED`, `LD_CERROR_KERNEL_ONLY`):** `arch_phys_to_cache` (`STB_GLOBAL`) triggered `_dl_signal_cerror` (`0xAE30`) cleanly as an unresolved user-space symbol (it is a kernel-only symbol in `vmlinux.bin` / `kmod/*.ko`). Its single 14-byte Thumb-2 tail-call thunk `0x30ce7c` was replayed live up to `plt-stop` `0x101c7c` confirming `r0_out = *(uint32_t*)(this + 0x18)` (`0x80204000`). No provider was fabricated; it remains honestly `DECOMPILED`.

## 5. Track 3 — `[TAG]` Subsystems (`1,512/1,548 SPEC_READY`, 99.07 % raw)

All 44 linked firmware ELFs (`libObj.so` at base `0x0` + 43 provider libraries relocated in place) were executed live in Unicorn 2.1.4 with deterministic ARM Linux EABI SVC handlers (`write`/`writev`, bounded `brk`/`mmap2`, `futex`, `clock_gettime`, `-ENOENT` for `open`) and `libObj.so`'s 4 authentic debug-log globals enabled in guest RAM (`avbizPrintLevel = 0xFF` in `libBizFw.so`, `0x1373d84..0x1373d9c = 0xFFFFFFFF`, `*(0x104c8c) = 1`, `0x14250ec = 1`).

Code xrefs were scanned with a strict zero-false-positive rule (`reloc_lit` requires `pool_va in R_ARM_RELATIVE`):

- **`750 / 1,548` (`SPEC_READY`, `FUNC_ENTRY_LIVE`):** Entered at full `.ARM.exidx` function start `fva` and delivered the exact `[TAG]` string pointer (or formatted `[TAG]` text) to a real PLT consumer sink.
- **`762 / 1,548` (`SPEC_READY`, `BB_CONSUMER_LIVE`):** Entered at the guarded basic-block tag-load site `lva` inside the owning `.ARM.exidx` function and delivered the exact `[TAG]` string pointer to a real PLT consumer sink.
- **Top verified live consumer sinks (`1,512` total):** `MonCtrl::ConPrintfMessage` (632), `OBJAVBBCBASECLASS::BizPrintf` (266), `testmode_debugPrint` (192), `MonCtrl::ConPutMessage` (125), `MonLib::ConPutStr` (80), `MonCtrl::ConPutMessageHeader` (55), `MonCtrl::GetFlag` (54), `strncpy` (32), `MonCtrl::ConPutStr` (29), `vsnprintf` (28), `MonCtrl::ConPrintf` (7), `printf` (3), `__assert_fail` (3), `stella_print_log` (2), `memset` (2), `puts` (1), `strcmp` (1).
- **`36 / 1,548` (`DECOMPILED`, honestly retained):**
  - `26` data-reloc-only table tags (`DATA_TABLE_NO_CODE_XREF`: `0-3`, `0-A`, `1-8`, `CropType`, `DimensionType`, `DualRecSize`, `ENG`, `FileFormat`, `GPS`, `JpgQuqlity`, `MovieAspect`, `NUM`, `PanoramaDirection`, `PanoramaSize`, `ParamId`, `PbCapSize`, `Rotate`, `RotateImageSize`, `RotateSize`, `StillAspect`, `StillSize`, `handle`, `itemNo`, `pbSpeed`, `rootHandle`, `value`).
  - `10` code-referenced tags whose sink was not reached within the bounded budget (`CODE_XREF_UNREACHED`: `BkupOpt`, `INFRALANC`, `MSGID_CAM_INFO_EVT`, `MSG_CLOSE_AND_FREE_COMP`, `MSG_FREE_COMP`, `PARAMID_LENS_AF_C`, `PARAMID_LENS_INFO`, `PARAMID_LENS_PHASE_SHIFT`, `PARAMID_LENS_SIZE`, `colorimetry`).

## 6. Reproduction and Verification Commands

```powershell
# Re-run full live Unicorn verification and emit deterministic receipt
python -m tools.research.libobj_e9904_promote --write --write-receipt

# Offline fail-closed parity and dashboard checks
python -m tools.research.libobj_e9904_promote --check
python -m tools.research.libobj_dashboard --out docs/libobj-map --check
python -m tools.research.render_libobj_status --check
python -m unittest tests/test_libobj_e9904_promote.py tests/test_libobj_phase0.py tests/test_libobj_abi_replay.py -v
```
