# E2300010 — `#libmpr` Wave 2 `[TAG]` Consumer Replay (`99.65%` Curated) & `0x00af816f` MediaDetect UIPC Server Attribution (`15/16` `[O]`)

- **Date:** 2026-12-13
- **Status:** Verified offline via Unicorn 2.1.4 execution (`tools/research/libmpr_tags_abi_e9670_promote.py`) and offline + live-firmware tests (`tests/test_libmpr_tags_abi_e9670.py`). Strictly isolated to `tags` and `M1A osal-uipc-bridge` in `docs/libmpr-map/shards/*.json` (zero edits to `exports`, `functions`, `imports`, `curation_e9659.json`, or `#vcdcodec`).
- **Backlog Claim Discipline (`docs/map/CLAIM_DISCIPLINE.md`):** `U-01..U-14` ledger verdicts are unchanged by this offline map/UIPC verification record (`python -m tools.research.claim_coverage --check` remains `delivered=2 partial=12 untouched=0 blocked=0`).

## 1. Newly Pinned Firmware Inputs & Artifacts (`ILCE-6400` 2.00 Updater)

| Input (`firmware/extracted_Update_ILCE6400V200/firmware.tar_unpacked/0700_part_image/dev/...`) | SHA-256 |
| --- | --- |
| `nflasha15_unpacked/lib/libmpr.so` (`12,740,352` B) | `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12` |
| `nflasha15_unpacked/lib/libInfraMediaDetect.so` (`78,248` B) | `c983799c8a7647797c6f4072821dbe7c75aca81bcbcdfb41dd4a3ffbf46e7025` |
| `nflasha15_unpacked/lib/libMWF.so` (`238,152` B) | `a79dc0d558e6454e31e57ea3b026364be924d0e78c1b6101015125a249f7e274` |
| `nflasha15_unpacked/lib/libBizFw.so` (`317,900` B) | `f2e786235890bd008ea8212741dbcb45bd95979a75b045d23177ecf568dea332` |

- **Tool & Tests:** `tools/research/libmpr_tags_abi_e9670_promote.py`, `tests/test_libmpr_tags_abi_e9670.py`, `tests/test_libmpr_tags_abi_promote.py`
- **Tracked Summary (LF):** `docs/libmpr-map/tags_abi_e9670_summary.json` (`3,500` B, `sha256:6dbd6ea31da0c03e78313aca9c2826ef0112b748ab0150fd857d482c99c27a3b`)
- **Full Receipt (LF):** `artifacts/analysis/libmpr/tags_abi_e9670_receipt.json` (`15,947` B, `sha256:49d385b21f971944ead75729d0a8ac740bb9a316dfef0a40a3edef997bddf4aa`)

## 2. Track A — Remaining `42` `DECOMPILED` `[TAG]` Subsystems (`+34` Promoted -> `99.65%` Curated; `8` Retained `DECOMPILED`)

- `[O]` Evaluated all `42` remaining `DECOMPILED` subsystem tags from `E2300008` (`868 SPEC_READY`, `42 DECOMPILED`, `88 LOCATED` CLI tokens) across two fail-closed Unicorn 2.1.4 execution stages (`0` `args-zero`-only promotions, `0` `U`/`V`/`S` leaks, `0` fabricated stubs):
  1. **`TAG_RINGBUF_EMITTED_V2` (`5`):** Executed unmodified `libmpr.so` consumers in `Wave2TagMachine` (`4 MiB` object arena + full non-`libmpr` RW restore + real `.rel.dyn` vtable matching + authentic CLI `(argc, argv)`), returning `R` (`unbound=False`) AND emitting `f"[{tag}]"` verbatim into the real `0x007ccf68` print ringbuffer:
     - `MODE` (`0x007cba08`, CLI `(1, ["cmd"])` -> `DRW OPEN [P.ADDR] [SIZE] [NO] [MODE]` without opening `/dev/ipcm`).
     - `VIEW_0`, `VIEW_1`, `VIEW_2`, `VIEW_3` (`0x00570a54`, real `.rel.dyn` vtable `0x0055f514` -> `###### mp_auiVideoTable[VIEW_0..3] ...`, `556` bytes).
  2. **`TAG_CROSSLIB_CONSUMER_V2` (`21`):** Executed unmodified `libmpr.so` consumers in `Wave2TagMachine` returning `R` (`unbound=False`, `0` unknown SVCs) on non-zero object/CLI/vtable profiles (including standard POSIX UTC fallback `open("/etc/localtime") -> -ENOENT` for `glibc` `localtime_r`, and real `7AviMMgr` vtable `0x00af3708` for `EXT_MS` `0x00765e98`, which emitted `2,633` bytes into the ringbuffer):
     - `AES`, `AInfo`, `DstCHP`, `EXT_MS`, `FileFullPath`, `HEADER`, `MInfo`, `ResumeFlag`, `RootDirName`, `VES`, `VInfo`, `VOBU`, `cancelFlg`, `hasTakeInfo`, `lastFlag`, `msec`, `playType`, `powerScore`, `successCount`, `successFlg`, `take`.
  3. **`TAG_LIVE_VTABLE_REPLAY_V2` (`8`):** Executed unmodified `libmpr.so` consumers in `E2300007`'s `LiveSnapshotMachineV2` (live `im.elf` RW/BSS/heap/272-extra-pages snapshot + real `.rel.dyn` vtables), returning `R` on non-NULL profiles (`outs[2:]`) with `0` `U`/`V`/`S` outcomes and `unbound=False`:
     - `BeforeLast` (`0x007007ec`, `FFFRRR`), `BitMap` (`0x0051fb1c`, `FFFRRR`), `Disc` (`0x00392778`, `FFFRRR`), `DubbinbListPostProcess` (`0x00378330`, `FFFRRR`), `Full_Frame` (`0x003c1bdc`, `vt=0x009ced00`, `FFFFRF`), `MMgrMbpAcsr` (`0x007c75a8`/`0x007c763c`, `FFFRRR`), `RECBUF` (`0x005dfbc0`/`0x005e2c54`/`0x005e4814`/`0x005e7838`, `FFFRRR`), `YCbCr` (`0x0051fb1c`, `FFFRRR`).
- `[O]` **Honest fail-closed residue (`8` `DECOMPILED` + `88` `LOCATED`):**
  - `mbpMemMgr` (`0x007041ae`) genuinely hits an unbound import (`outs=UUUUUU`, `hit_unbound=True`).
  - `CNTWT` (`0x005fc39c`), `DubMgr` (`0x004d326c..`), `MakeWavContents` (`0x002685d4` — requires initialized `libc` `PT_TLS` `_nl_C_locobj` + full audio path), `NoticeRecClipName` (`0x0060fa38`), `codecType` (`0x0057112c`), `nextPbFile` (`0x005c7ed4`), and `numOfSoundData-1` (`0x00440010`) still require deeper runtime state and remain `DECOMPILED`.
  - All `88` curated-excluded CLI/punctuation/numeric/format tokens remain untouched as `LOCATED` per `E0886`/`E2300005`.

## 3. Track B — Exhaustive Audit of the `2` Remaining `E2747` UIPC Queues (`15/16` `[O]`, `1/16` `[U]`)

- `[O]` **`0x00af816f` (`MediaDetect`) — Server Located (`15/16` `[O]`):**
  - **Server Binary:** `nflasha15_unpacked/lib/libInfraMediaDetect.so` (`c983799c...`).
  - **Registration Chain:** `InfraMediaDetect::InfraMediaDetect()` (`_ZN16InfraMediaDetectC2Ev` @ `0x00007f04`) loads `0x00af816f` from `0x00007f78` into `r1` at `0x00007f5e` and calls PLT `0x00007448` -> `_ZN3MWF12EventWrapper16RegisterCallBackEjPFvPviS1_jES1_` at `0x00007f64`. In `libMWF.so` (`a79dc0d5...`), `_ZN3MWF12EventWrapper16RegisterCallBackEjPFvPviS1_jES1_` (`0x0001d934`) directly calls `osal_reg_sync_msg_queue_cb` at `0x0001d958`.
  - **Debug / Client Sites:** `InfraMediaDetectMcmd::CreateDebugInfo()` (`0x00008eb4`) calls `MWF::EventWrapper::SetSendId(0x00af816f)`; clients confirmed in `libmpr.so` (`0x007a0090` -> `osal_snd_sync_msg(0x00af816f, msg 0x00011002)`), `libObj.so` (`0x0084d462`, `0x008d397a`, `0x008d3a86`, `0x009c2608`), `libJiritsu.so` (`0x000088b8`), and `libInfraIPTC.so` (`0x0001f076`).
- `[U]` **`0x0055001f` (`CodecSnd` / `AVBBC` Family) — Exhaustively Audited Unknown (`1/16` `[U]`):**
  - Client sends verified in `libmpr.so` (`0x003571f0`, `0x0035ae74`, `0x00361150` -> `osal_valloc_msg_wait` + `osal_snd_msg` `0x24`-byte payloads with `CodecRcv` `0x00c70047` reply ID), `libObj.so` (`26` sites via `DataflowInfraSender` `0x0050d27c`/`0x0050d2e0` / `ObjAvbbcCmn`), and `libBizFw.so` (`.rodata` AVBBC routing table at `0x00047d50` mapping `0x0055001f -> 0xb` alongside sibling `0x0055011e..0x00550123`, `0x005502f2`).
  - Exhaustive scan across `av-cam.bin`, `vmlinux.bin`, `bonobo.bin`, all `kmod/*.ko` (incl. `osal_uipc.ko` and `codec_drv.ko`), all `bin/*` (incl. `im.elf`, `sen.elf`), and all `lib/*.so` (scanning LE32, BE32, ARM/Thumb-2 `MOVW`/`MOVT`, bit-15 `0x8000` variants, and all `av-cam.bin` `osal_rcv_msg_tmo`/`osal_reg_*` callers) confirms **`0` static server registration sites** for `0x0055001f` (while `av-cam.bin` carries `[%s][RcvMPR]DEC_*` / `[%s][SndMPR]` strings, indicating runtime/dynamic or cross-CPU registration). Honestly retained `[U]`.

## 4. Before -> After Metrics (Wave 1 `E2300007+E2300008` -> Wave 2 `E2300010`)

| Metric | Weight | Wave 1 Raw | Wave 2 Raw | Active Denom | Wave 1 Curated | Wave 2 Curated |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| ELF ABI & Init | 15% | 100.00 % | **100.00 %** (`15/16` UIPC `[O]`) | 12 | 100.00 % | **100.00 %** |
| Exported C++ API | 20% | 96.70 % | 96.70 % | 3,020 | 96.70 % | 96.70 % |
| `[TAG]` Subsystems | 15% | 91.70 % | **93.07 %** | 910 (`88` excl.) | 98.15 % | **99.65 %** |
| `.ARM.exidx` Functions | 30% | 90.49 % | 90.49 % | 37,576 | 90.49 % | 90.49 % |
| External `UND` Imports | 20% | 80.15 % | 80.15 % | 297 (`289` excl.) | 100.00 % | 100.00 % |
| **Overall `#libmpr`** | **100%** | **91.27 %** | **91.48 %** | — | **96.21 %** | **96.43 %** |

## 5. Repeatability

```powershell
python -m py_compile tools/research/libmpr_tags_abi_e9670_promote.py tests/test_libmpr_tags_abi_e9670.py tests/test_libmpr_tags_abi_promote.py
python -m tools.research.libmpr_tags_abi_e9670_promote --check
python -m tools.research.libmpr_tags_abi_promote --check
python -m tools.research.libmpr_dashboard --check --out docs/libmpr-map
python -m tools.research.render_libmpr_status --check
python -m tools.research.knowledge_map check
python -m tools.research.claim_coverage --check
python -m unittest tests.test_libmpr_tags_abi_e9670 tests.test_libmpr_tags_abi_promote tests.test_libmpr_process_scope tests.test_libmpr_vtable_cfg_promote tests.test_libmpr_object_replay tests.test_libmpr_phase0 -q
```
