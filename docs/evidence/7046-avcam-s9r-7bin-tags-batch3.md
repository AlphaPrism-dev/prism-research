# E7046: Shard 9R 7-Binary Linked Unicorn Closure of 10 State-Machine, SA & Subsystem Tags (`95.20% -> 95.28%`)

- **Date:** 2026-11-30
- **Status:** Verified offline (whole-image Thumb-2 PIC + SQLite + `.data` table census + Cleanroom Byte-Exact Unicorn + Forward & Reverse Order-Independent 7-Binary Linked Unicorn Execution)
- **Shard:** `docs/avcam-map/shards/S9R_residue.json` (`9R` tags only, strictly disjoint from open PR `#934`; `functions` counters untouched)
- **Maturity Advancement:** `95.19819257% -> 95.27840647%` (`+0.08021390%` overall; `tags`: `94.8930% -> 95.4278%`, `S9R` tags: `575 -> 585 SPEC_READY`, `31 -> 21 DECOMPILED`)

## 1. Input & Tool Identities

| Artifact / Binary | Base / Load VA | SHA-256 / Provenance |
| --- | --- | --- |
| `av-cam.bin` | `0x635C6000` (ORIL v4) | `90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e` (Sony ILCE-6400 Ver. 2.00 updater `00016147`) |
| `vmlinux.bin` | `0x60108000` | `8c18b4675059dbad9a18d712d4298dfbeaa4a2b8bece8aa21af5975a33bf25e7` (`0700_part_image/dev/nflasha2`, `adrs_conv` initialized from `kemco.txt`) |
| `osal_uipc.ko`, `liro.ko`, `backup.ko`, `utimer.ko`, `dmm.ko` | `0x00100000..0x00900000` | `nflasha3_unpacked/modules/2.6.35-arm1/*.ko` + `DmmConfig.bin` + `CX62600_UC2.bin` |
| Verification Suite | `tests/test_avcam_s9r_7bin_tags_batch3.py` | Cleanroom byte-exact Unicorn (`0x63768ce4..0x63768d20`) + 7-binary forward & reverse order-independent Unicorn replay |

## 2. Root-Cause Diagnosis & Contract Closure

1. **State-machine name resolvers (`0x63c19b9c`, `0x63c3ea9a`, `0x63c49e3a`) & enum-indexed transition tables (`0x6363f15c`, `0x6363f244`):**
   - All `18` `CANNOT_QUEUE_EVENT` and `19` `CHANGE_STATE` consumer functions take `(this, event_id, old_state, new_state)` where `event_id`/`state` index `.data` name pointer arrays `table[idx * 4]` (`idx in {0, 1}` rather than pointer addresses), while resolving the state-machine owner string through `[this + 0]` -> `[sub + 0]` -> `0x63c15e4a` (`ldr r0, [r0, #4]`), including wide sub-object offsets `+0x29400` (`0x6367b4c8`/`0x6367b5de`) and `+0x847b0` (`0x63682ecc`/`0x63682fe2`).
2. **2-slot unmodified `.data` vtable `0x644e33e8`, `+0x4d8` `RG` vptr (`0x636f4e20`), and `.bss` singleton structs (`0x641f3b2c`, `0x642fdb9c`):**
   - `0x636f4e20` (`RG`) calls `0x63c92a66` (`r0 + 0x4d8`) and dispatches `[vtable + 0]` directly (`[cam_ctx + 0x4d8] = 0x644e33e8`).
   - Allocating `Panorama`/`DEBUG` singleton `0x641f3b2c` and `EC` singleton `0x642fdb9c` (`+0 = 0`, `+4 = 2`), providing out-pointer slots `+0x18` (`IRO2G`) and `+0x5c` (`DETSA`), and resolving `byte`'s `PANELEVF` CLI option-help table entries (`0x63e936ef`, `0x63e9370f` at `0x6450d93c..0x6450d948` -> `0x6360c4c0`) closes all `12` tags with `stub_hits == []`.

## 3. Promoted Shard `9R` Tags (`10 DECOMPILED -> SPEC_READY`)

`CF` (`5` functions; `2` verified zero-xref/zero-pointer dead-stripped `.rodata` strings `0x63eee60a`, `0x63eee62f`), `CHANGE_STATE` (`19` functions), `DEBUG` (`10` functions), `DETSA` (`3` functions), `EC` (`6` functions), `IRO2G` (`4` functions), `Panorama` (`0x638c38ec`), `SA` (`14` functions), `byte` (`0x6360c4c0`, `0x63678eb0`), and `calcaddr` (`0x63678a54`) — `104` indexed `[TAG]` strings (`102` active + `2` verified dead-stripped) across `64` unique consumer functions, unmodified `.data` code-pointer tables (`0x644e33e8..0x6452be40`), forward & reverse order-independent, AAPCS `r4..r11` preserved.

## 4. Verification Commands & Repeatable Results

```powershell
.\venv\Scripts\python.exe -m unittest tests.test_avcam_s9r_7bin_tags_batch3 -v
.\venv\Scripts\python.exe -m tools.research.avcam_dashboard --check --out docs/avcam-map
.\venv\Scripts\python.exe -m unittest tests.test_avcam_status_svg tests.test_avcam_dashboard -q
.\venv\Scripts\python.exe -m tools.research.knowledge_map check
.\venv\Scripts\python.exe -m tools.research.ci_check --summary
```

## 5. Assumptions, Boundaries & What Is Not Established

- Only tag contracts in `S9R_residue.json` are promoted (`12 DECOMPILED -> SPEC_READY`); function-level state counters in `S9R_residue.json` remain unchanged (`functions untouched`).
- `19` `DECOMPILED` and `12` zero-xref `UNMAPPED` tags remain in `S9R_residue.json`. No physical camera hardware or `/dev/mem` reads were exercised.
