# E2300008 — `#libmpr` Cross-Library `[TAG]` Consumer Replay, 16-Queue UIPC Peer Attribution, Remaining ABI Contracts, and `E2752` Import Verification

- **Date:** 2026-12-13
- **Status:** Verified offline via cross-library Unicorn 2.1.4 execution (`tools/research/libmpr_tags_abi_promote.py`) and unit + live-firmware tests (`tests/test_libmpr_tags_abi_promote.py`). Zero fabricated returns for firmware code; zero edits to `exports`, `functions`, `curation_e9659.json`, or `#vcdcodec`.
- **Backlog Claim Discipline (`docs/map/CLAIM_DISCIPLINE.md`):** `U-01..U-14` ledger verdicts are unchanged by this offline map/ABI verification record (`python -m tools.research.claim_coverage --check` remains `delivered=2 partial=12 untouched=0 blocked=0`).

## 1. Pinned Inputs & Artifacts (`ILCE-6400` 2.00 Updater)

| Input (`firmware/extracted_Update_ILCE6400V200/firmware.tar_unpacked/0700_part_image/dev/...`) | SHA-256 |
| --- | --- |
| `nflasha15_unpacked/lib/libmpr.so` (`12,740,352` B) | `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12` |
| `nflasha15_unpacked/lib/libosal_uipc.so` | `b6ded35add9582413b401cf4db78ec2c9a201b632e78c2731d6bbb379249b3eb` |
| `nflasha15_unpacked/lib/libosal_utm.so` | `dcdb2ac0cae38fe6a1960e3bc9d9aca9cfdf117068db06fecf76ffbaab1023e8` |
| `nflasha15_unpacked/lib/libmprctrl.so` | `c2a2512a8c4f59addb2fbd4c8f658fc74b62a3a7eed0e281ce09d03c20e1bdd9` |
| `nflasha15_unpacked/lib/libutil_date.so` | `2b8a0b4f24039940ffe55b58ca530b5d18cbdf054a99f1604e9405291bf61143` |
| `nflasha3_unpacked/av-cam.bin` (`ORIL`, VA base `0x635C6000`) | `90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e` |
| `nflasha15_unpacked/kmod/dmm.ko` | `c5cb62579f4719bed9248b8e3dabe4d95c6fa57481e07908f10b68098e54a74f` |
| `nflasha15_unpacked/kmod/upm.ko` | `b0f93d87c25fe399b14e727d79d91cc427d1162adc2e64bb5b0ff79f274e660c` |
| `nflasha15_unpacked/kmod/udate.ko` | `5d7adf8252cdcb34ce61a974b6da483ef821151e0f6cdb852eac98e14a94e2fc` |
| `nflasha15_unpacked/kmod/utimer.ko` | `10bf86d6b707dfaf5bc36b11cad2030d7f8e0fcc6603cddc4061c3b3dde29436` |
| `nflasha15_unpacked/kmod/osal_ulogio.ko` | `9645f7bfc8148a5fcf52829dd3161fcbf95c58b246691e5d24ec5e302237c074` |

- **Tool & Tests:** `tools/research/libmpr_tags_abi_promote.py`, `tests/test_libmpr_tags_abi_promote.py`, `tests/test_libmpr_process_scope.py`
- **Tracked Summary (LF):** `docs/libmpr-map/tags_abi_e9662_summary.json` (`5,161` B, `sha256:d6ba1d02527ece690717e8d9936a399e9b9e93f010db619b9c99dd4de7682e1f`)
- **Full Receipt (LF):** `artifacts/analysis/libmpr/tags_abi_e9662_receipt.json` (`114,132` B, `sha256:6ddfd191bc1a9990170ba7ede7e222a2350e3245aca8f67c60e4083126d596ec`)

## 2. Execution Architecture (`CrossLibTagAbiMachine`)

- `[O]` Maps `libmpr.so` + its 16 `DT_NEEDED` libraries (`LinkedImage`) together with all 4 `E2752` `im.elf` process-scope libraries (`libosal_uipc.so` at `0x30000000`, `libosal_utm.so` at `0x30200000`, `libmprctrl.so` at `0x30400000`, `libutil_date.so` at `0x30600000`), wiring all `62` previously-unbound process-scope relocation slots across the closure.
- `[O]` Initializes `libmpr.so`'s real print ringbuffer via original `0x007ccf68(obj, &r, &w, buf, 0x7bf0)` (storing `obj` at `0x00cec3cc`, threshold `0x7bf0` at `0x00cec910`, mode `0` at `0x00cec920`) so `0x7ccdc0`/`0x7ccdf0`/`0x7cce48`/`0x7cbf38`/`0x7cbe90`/`0x7ccfec` run unmodified and write formatted log lines directly into `buf`.
- `[O]` Intercepts only allowlisted ARM Linux EABI SVCs (`brk`, `mmap2`, `munmap`, `mprotect`, `getpid`/`gettid`, `getuid32..getegid32`, `gettimeofday`, `clock_gettime`, `futex`, `nanosleep`, `sched_getaffinity`, `sched_setaffinity`, `fstat64`/`write` on fd `1`/`2`, `ARM_set_tls`, and `/dev/uipc` `open` (strictly `"/dev/uipc"` only)/`close` (strictly fd `77` only)/`ioctl` `0x80000004..0x8000000c` using the `{qid, sub}` kernel struct ABI decoded directly from `libosal_uipc.so` `u_osal_*` wrappers; `ioctl 0x80000007` returns a constructed DMM reply header `(0x0105, 0, 0x0018, 0x0004, 0)` on the `/dev/uipc` kernel boundary). Any unknown SVC, unmapped fault, unbound dead import (`UNBOUND_BASE`), or SP/ABI mismatch fails closed.

## 3. Track A — `[TAG]` Subsystems (`+220` Promoted to `SPEC_READY`; `42` Retained `DECOMPILED`; `88` CLI Excluded)

- `[O]` Evaluated all `262` remaining `DECOMPILED` subsystem tags from the `E2300006` baseline (`648 SPEC_READY`, `262 DECOMPILED`, `88 LOCATED` CLI/non-subsystem tokens):
  - **`TAG_RINGBUF_EMITTED` (`45`):** Unmodified `libmpr.so` consumer function executed in Unicorn and emitted `f"[{tag}]"` verbatim into the `0x7ccf68` print ringbuffer (e.g. `0x3626e8` -> `DUMMYCALL : [MENC], [MDEC], [ADEC], ...`; `0x361058` -> `MsgSnd : [MsgID] [CmdID] [CodecId] [FileFormat]`; `0x360fd0` -> `ENC_THM : [CodecType] [StartTarget] ...`).
  - **`TAG_TABLE_RETURNED` (`11`):** Unmodified `libmpr.so` `0x00259718(0..12)` returned exact pointers into the 13-entry subsystem tag table at `0x00967b04` (`[COMMON]`, `[DUB]`, `[EDIT]`, `[FLUSH]`, `[HIGHLIGHT]`, `[IMPORT]`, `[MEDIA]`, `[PLAY]`, `[REC]`, `[REPAIR]`, `[SAL]`).
  - **`TAG_TABLE_CONSUMER_REPLAY` (`47`):** Tag string sits in a verified `.rel.dyn` `R_ARM_RELATIVE` `.rodata`/`.data` table (including `0x00a75ae4`/`0x00a76084`/`0x00a764e0`/`0x00a759e8` walked by `0x0062bae0(2, ["cmd", "?"]) -> 0x007ca370`, which printed `1,224` bytes of command listings cleanly into the `0x7ccf68` ringbuffer), and the table consumer returned cleanly on non-NULL profiles with `0` unbound imports.
  - **`TAG_DIRECT_CONSUMER_REPLAY` (`117`):** Tag string is loaded via a verified `.rel.dyn` `R_ARM_RELATIVE` literal-pool slot inside `.text` (including `0x0025b754` covering 30 `AUDIO_CODEC_*`/`VIDEO_CODEC_*`/profile tags with global pointer table `[0x00c36d08]` mapped, and `0x00718db0`..`0x00719174` `Mem_DmmAccess` wrappers executing through real `libosal_uipc.so`), and the consumer returned cleanly on at least one non-NULL profile (`0` tags promoted on `args-zero` alone).
- `[O]` **Honest fail-closed residue (`42` `DECOMPILED` + `88` `LOCATED`):** `42` tags whose consumer functions still require deeper multi-object state or only passed `args-zero` (`DstCHP`, `MprLib`, `hasTakeInfo`, `take`, `VIEW_0..3`, `AES`/`AInfo`/`VES`/`VInfo`/`MInfo`/`HEADER`, `DubMgr`, `RECBUF`, `mbpMemMgr`, etc.) remain `DECOMPILED`. All `88` curated-excluded CLI/punctuation/numeric/format tokens remain untouched as `LOCATED` per `E0886`/`E2300005`.

## 4. Track B — Cross-Core ELF ABI (`12/12 SPEC_READY = 100.00%`) & 16-Queue UIPC Peer Attribution

### 4.1 `M1A osal-uipc-bridge` (Hardened `SPEC_READY`: Linked `libosal_uipc.so` Replay + 16-Queue Peer Map)

- `[O]` Linked Unicorn replay of `libmpr.so` `0x00718db0` (`Mem_DmmAccess::SendAndReceiveDmmMsg`) through real `libosal_uipc.so` (zero constructed OSAL stubs) executed all 6 `/dev/uipc` ioctls in sequence and returned `r0 = 0`: `0x8000000c` (`dynamic_id` alloc) -> `0x8000000a` (`valloc` on `0x0061003c`) -> `0x80000004` (`snd_msg` on `0x0061003c`) -> `0x80000007` (`rcv_msg_tmo` on `0x80001001`, returning the constructed `/dev/uipc` DMM reply header `(0x0105, 0, 0x0018, 0x0004, 0)`) -> `0x8000000b` (`free_msg` on `0x80001001`) -> `0x8000000c` (`dynamic_id` release).
- `[O]` **16-Queue Server Attribution (`14/16` observed `[O]`, `2/16` honestly `[U]`):**

| Queue ID | Name | Server Binary | Observed Server Symbols / Sites `[O]` | `av-cam.bin` Hits / Role |
| --- | --- | --- | --- | --- |
| `0x0061003c` | `DMM` | `kmod/dmm.ko` | `dmm_ctrl_Init` (`dmm_uipc_EntrySyncMsgQueCb`), `dmm_udm_procfs_ReadGlobalQue` (`osal_rcv_msg_tmo`), `dmm_ctrl_{Open,Close,Free}UnitHdlr` | `98` (`client`) |
| `0x00930101` | `SacLib` | `av-cam.bin` | `0x63a7880e` (`osal_rcv_msg_tmo`), `0x63a7884a` (`osal_free_msg`); `0` `.ko` hits | `14` (`server`) |
| `0x00910040..42` | `utimer0..2` | `kmod/utimer.ko` | `utimer_open_interface` (`osal_reg_sync_msg_queue_cb` x3), `utimer_thread_entry` (`osal_rcv_msg_tmo`) | `122` / `66` / `139` (`client`) |
| `0x0090013d` | `udate` | `kmod/udate.ko` | `udate_open_kif` (`osal_reg_sync_msg_queue_cb`), `udate_close_kif` | `6` (`client`) |
| `0x00920277` | `UpmCtrl` | `kmod/upm.ko` | `k_upm_init_dfs2010` (`osal_reg_sync_msg_queue_cb`), `k_dfs_tsk` (`osal_rcv_msg_tmo`) | `11` (`client`) |
| `0x008f013a`, `0x008f0313`, `0x008f0139` | `ulog` | `kmod/osal_ulogio.ko` | `ulogio_reg_listener` (`osal_reg_sync_msg_queue_cb`), `__ulogio_listener_thread_entry` (`osal_rcv_msg_tmo`), `ulogio_unreg_listener` | `218` / `100` / `7` (`client`) |
| `0x00a00214`, `0x00a08216` | `GPS_GID`/`LID` | `lib/libObj.so` | `0x008294f4`/`0x008294fc`, `0x008295d8`/`0x008295e0` (`osal_reg_sync_msg_queue_cb`) | `1` / `0` |
| `0x019c0506` | `META_SUPPLIER` | `lib/libInfraMetaSupplier.so` | `0x00001548`/`0x000015f8` (`osal_reg_sync_msg_queue_cb`), `0x000016e0`/`0x00001ee8` (`osal_rcv_msg_tmo`) | `2` (`client`) |
| `0x00c70047` | `CodecRcv` | `lib/libmpr.so` | `0x00360104` (`osal_reg_msg_queue_cb` -> callback `0x0035b891`) | `0` |
| `0x0055001f`, `0x00af816f` | `CodecSnd`, `q_00af816f` | `[U]` external/unlocated | Client sends observed in `libmpr.so`/`libObj.so`/`libBizFw.so` and `libObj.so`/`libInfraMediaDetect.so`/`libJiritsu.so`/`libInfraIPTC.so`; consumer outside static ELF `.text` literals | `0` |

### 4.2 Closing the 3 Remaining `DECOMPILED` ABI Items (`DECOMPILED` -> `SPEC_READY`)

1. **`M1C wfs-fsys-io-contract` (`[O]`):** Closes all 3 `E2747` §4.2 gaps:
   - Concrete `MMgr` class vtable decoded at `0x00af3708` (RTTI `7AviMMgr`, `217` slots: `Open +0x2b8 = 0x0075e4dd`, `Close +0x2c8 = 0x0075e3b1`, `Stat +0x2f4 = 0x0075cf51`, `GetMediaRemainInfo +0x300 = 0x0075ce01`).
   - Single caller of `MMgrFileAccessCtrl::CreateFileAccessCtrl` (`0x007c68f4`) programmatically verified at `0x00767f64` (`AviMMgr`, storing result at `[this+0xbe0]`).
   - Cross-library Unicorn replay with `libInfraFsys.so` mapped and real `0x7ccf68` ringbuffer verifies factory `/dev/sxs_blk0 -> 0x00b14c88` (WFS) vs `/dev/mmcblk0 -> 0x00b12708` (DFS), `CanAccess` (`1` vs `0`), `ChangeSeparator` (`A:\DCIM\... -> A:/DCIM/...`), `DeleteUtilityFile` (`0x31000001`), `SyncIfNeeded` (`0x31000003`), `MprFileIfCore` handle list (`0x880948`/`0x8809fc`), and `MMgrMbpAcsr::mbpMifFSwfsSync` (`0x7c7cd4`) / `mbpMifFSwfsFileDelete` (`0x7c7d54`) ringbuffer output.
2. **`M2B xavc-multiplex-abi` (`[O]`):** Unicorn replay verifies `XavcMRecFltMgr_bni` constructor (`0x003e7b14`, setting vptr `0x009db7f0`, flags `0x3` for `CodecType 0x06`/`0x14` vs `0xf` for `0x13`) and the full `IsAllowedChangeProxyRecType` (`0x003e8984`) decision matrix (`0x00->[0,0]`, `0x06->[1,0]`, `0x13->[1,0]`, `0x14->[1,1]`, `0x15->[1,1]`, `0x16->[0,0]`), cross-linked with `E2300001`/`E2300002` `mp4lib` writers (`0x8705d4`/`0x86f4d4`/`0x86f1ec`), plus `0`-provider confirmation across all `273` `.so` libraries for the 3 dead `XavcMultiplexFilter` imports.
3. **`M2E ifo-metadata-abi` (`[O]`):** Unicorn replay verifies `MMgrIfoAcsr::UpdateParams` (`0x007af210`), `MMgrMp4IfoAcsr::UpdateParams` (`0x007bba3c`), and `MMgrXavcIfoAcsr::UpdateParams` (`0x007c1430`) returning cleanly with `0` unbound imports, anchored to pinned `.rodata` XML strings (`\PRIVATE\M4ROOT\MEDIAPRO.XML` `0x00b6a704` -> `0x91b000`, `\PRIVATE\PXROOT\MEDIAPRO.XML` `0x00b6acbc` -> `0x91b81c`, `<NonRealTimeMeta` `0x00b67bb3` -> `0x90fa94`, `</NonRealTimeMeta>` `0x00b681d3` -> `0x911488`) and `xavcIfo_AVISequence` vtable `0x00b75250`.

## 5. Track C — `18` `E2752` Out-of-Process Imports (`LOCATED` -> `SPEC_READY`) & `289` Dead-Import Audit

- `[O]` Re-confirmed `0` providers across all `273` `.so` (`455` ELF) firmware binaries for all `289` curated-excluded dead imports (`287 DECOMPILED` + `2 LOCATED` weak CRT hooks).
- `[O]` Executed and verified all `18` `E2752` out-of-process imports directly inside their real provider ELFs:
  - `libutil_date.so` (`1`): `date_time_add_seconds` (`NULL -> 1`; `2024-02-28T23:59:50 + 20s -> 2024-02-29T00:00:10`, `r0 = 0`).
  - `libosal_utm.so` (`5`): `osal_thread_id` (`R`), `osal_set_cpu` (`R`, `r0 = 0` via `sched_getaffinity` + `sched_setaffinity(mask=0x3)`), `osal_wait_thread_exit` (`R`, `NULL -> 0xfffffc00` and self-join `handle->tid == pthread_self() -> 0xfffffc00`), `osal_create_waitable_thread` (`R`, `NULL -> 0xfffffc00`), `osal_exit_thread` (exact 10-byte body `80b5002000affff7d0ee` verified calling real `libpthread.so.0` `pthread_exit(0)` with `0` unbound imports).
  - `libosal_uipc.so` (`9`): all 9 verified (`0x80000004` `osal_snd_msg`, `0x80000005` `osal_snd_sync_msg`, `0x80000006` `osal_snd_sync_direct`, `0x80000007` `osal_rcv_msg_tmo`, `0x80000008` `osal_reg_msg_queue_cb` + `cb=NULL -> 0xfffffc00`, `0x80000009` `osal_unreg_msg_queue_cb`, `0x8000000a` `osal_valloc_msg_wait`, `0x8000000b` `osal_free_msg`, `0x8000000c` `osal_dynamic_id`).
  - `libmprctrl.so` (`3`): `DmmAccess::DmmCloseAndFree`, `DmmAccess::DmmAllocateAndOpen`, and `DmmAccess::AllocDmmMemory` all returned `R (r0 = 0)` executing real `libmprctrl.so -> libosal_uipc.so` `/dev/uipc` ioctls (`0x80000004`, `0x80000006`, `0x8000000a`).

## 6. Before -> After Metrics (`E2300006` -> `E2300008`, Tags/ABI/Imports Track Only)

| Metric | Weight | Raw Before | Raw After | Active Denom | Curated Before | Curated After |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| ELF ABI & Init | 15% | 90.00 % | **100.00 %** | 12 | 90.00 % | **100.00 %** |
| Exported C++ API | 20% | 84.26 % | 84.26 % | 3,020 | 84.26 % | 84.26 % |
| `[TAG]` Subsystems | 15% | 82.89 % | **91.70 %** | 910 (`88` excl.) | 88.48 % | **98.15 %** |
| `.ARM.exidx` Functions | 30% | 78.02 % | 78.02 % | 37,576 | 78.02 % | 78.02 % |
| External `UND` Imports | 20% | 77.85 % | **80.15 %** | 297 (`289` excl.) | 95.45 % | **100.00 %** |
| **Overall** | **100%** | **81.76 %** | **85.05 %** | — | **86.12 %** | **89.98 %** |

## 7. Repeatability

```powershell
python -m py_compile tools/research/libmpr_tags_abi_promote.py tests/test_libmpr_tags_abi_promote.py tests/test_libmpr_process_scope.py
python -m tools.research.libmpr_tags_abi_promote --check
python -m tools.research.libmpr_dashboard --check --out docs/libmpr-map
python -m tools.research.render_libmpr_status --check
python -m tools.research.knowledge_map check
python -m tools.research.claim_coverage --check
python -m unittest tests.test_libmpr_tags_abi_promote tests.test_libmpr_process_scope tests.test_libmpr_phase0 tests.test_elf_abi_tables -q
```
