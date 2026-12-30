# opengate v26 build record

Date: 2026-12-19. Design: `DESIGN.md`. QEMU: `QEMU_V26_RESULTS.md`.
- No camera, USB, sudo or /dev/mem access. No git operation. No network upload.
- No input file was modified. The v25 pack, v25 folder, firmware, av-cam.bin and the earlier QEMU cards were only
  read. All results are in new folders (`packs/a7m3-fw404-opengate-v26/`, `scripts_locales/sesion-29/v26/`,
  `a7m3-opengate-lab/build/opengate-v26/`, `~/a7m3-media/sd32-v26.img`).

| item | value |
| --- | --- |
| writer table | `44d34e4115ae650a` (1482 units, 53 segments; v25 `4475ea5768473617`) |
| OpenGate7M3.mod | 54192 bytes, `b276998d1a6aff2df496d5018ad79d289c89385e6c5dee82703421822556167b` |
| camera pack | `packs/a7m3-fw404-opengate-v26/`, MLV2.TAR 1013760 bytes `97a7967d...` |
| QEMU card | `~/a7m3-media/sd32-v26.img` `0065b7a3...` |

## 1. Inputs (read only)

| input | sha256 |
| --- | --- |
| av-cam.bin (`.../0700_part_image/dev`) | `e1b0f84e8323005a34b43de6dd0083fca712d2c654f0d9716512e0a54631bbe7` |
| kit header `m3og_design.h`, stock pack `a7m3-fw404-ram-test-pack-v7-alex` | as v24/v25 |
| LiveViewDesqueeze.mod (copied from `build/opengate-v25/mods`) | `a18d69f6...` (as v25) |
| v25 plan JSON (regression input of `test_v26_extra.py`) | `build/opengate-v25/opengate_7m3_plan.json` `ae2ccd7e...` |

## 2. Steps

1. **Snapshot.** The lab source (uncommitted v25 state) was copied to `v26/v25_source_snapshot/` with
   `SHA256SUMS.txt` (`439c98a4...`) before any edit; its hashes equal v25 BUILD 3.3 (plan `ccf38b0f`, `.c 5c285100`,
   `og_avcam_sites.h 81f83617`, `build_macos.sh 662a5b8d`, host sim `b5fa7c0d`).
2. **v25 reproducibility, before editing.** The unmodified source rebuilt the v25 .mod byte-identical
   (`41a79315...`).
3. **Edits** (`v26.diff`, sha256 `0682022e106f4adbfc5dfb22ae34418ed880cc037279108a35c5160919aa4e18`, 5 files, diff
   against the snapshot):
   - `tools/research/opengate_7m3_plan.py`: Pace-item modes P800/P780/P760/T1/T1b replaced by the Full height rungs
     R750 (bit 0x1000), R739 (0x2000), R731 (0x4000), R726 (0x8000), R739m (0x40); D2 removed, its bit 0x400 reused
     by T2; `d14_origin()` extended to c = 0 (terms 8/12, first row >= 61); `t2_blocks()` (8 sites, NTSC,
     fail-closed stock checks against av-cam.bin and the QEMU boot-built values); per-mode table checks.
   - `mods/opengate_7m3/opengate_7m3.c`: enum/name renames, Mode index 5 = T2, A3 rule set, probe verdict lines
     `verdict26` / `verdict26b`, conflict text.
   - `mods/opengate_7m3/build_macos.sh`: submenu text (Mode adds "T2 FHD24 P580"; 6th row "Full height").
   - `mods/opengate_7m3/og_avcam_sites.h`: regenerated (cmp equal to the build output).
   - `mods/opengate_7m3/hosttest/og_host_sim.c`: comment only.
   The lab test files were not changed.
4. **Commands** (from `a7m3-opengate-lab/`; `O=build/opengate-v26`): as v25 BUILD 2.5 with `O` and
   `--version opengate-v26-experimental`, LiveViewDesqueeze copied from `build/opengate-v25/mods`.
   Logs: `$O/gen_log.txt`, `$O/build_log.txt`, `$O/pack_log.txt`.
   One intermediate build (`3514cd3e...`) used the C file before the T2 patch had applied (pattern miss, nothing
   written); it was superseded before packing and never used.
5. **Determinism.** A second build (scratch) gave the identical .mod; a second pack build into
   `build/opengate-v26-det` gave identical TAR / libJit / manifest.
6. **Pack folder.** MLV2_OPENGATE.TAR -> MLV2.TAR, libJit_opengate.so -> libJit.so, `manifest_opengate.json`
   copied; `leer_logs.py` = v25 (unchanged); `run_a7m3_ram_test.py` = v25's with only the TAR sha (line 27) and
   libJit sha (line 31) pins changed (TAR size 1013760 unchanged); `SHA256SUMS` covers MLV2.TAR and libJit.so;
   `LEEME_FASE_D.txt` = `v26/LEEME_FASE_D_v26.txt`. Offline `verify_bundle(<pack>)` passed (its `__pycache__`
   was removed from the pack folder afterwards).

## 3. Artefacts (sha256)

### 3.1 Camera pack `packs/a7m3-fw404-opengate-v26/`

| file | bytes | sha256 |
| --- | --- | --- |
| MLV2.TAR | 1013760 | `97a7967d06e312367cb2f6f15cac0be4786133a7da50d8490a4bc2fb2e5a6ba1` |
| libJit.so | 17116 | `475a04d1ab80ad5de1546ea31ec9248ca9a6493e0d763d2a87afc78f51889968` |
| manifest_opengate.json (`opengate-v26-experimental`) | 2735 | `e0ce2cb9d2d2202ad2d84e667f27def0f62dc279165b41f628e82e78ef91af70` |
| run_a7m3_ram_test.py | 15568 | `22275640caebc16ecd4676e341e51c0130435c06445e0321fe5d41277828ba62` |
| leer_logs.py (= v25) | 5990 | `61166659d7e1f79938fccca776ad5a8c772aab1cc76d29adcd50a123f6f3c87d` |
| SHA256SUMS | 151 | `07beaf649c76ed1decd49ad3b0b41f48d8f24d9e51d0f7c6c310fdb904c8f0c6` |
| LEEME_FASE_D.txt (= v26/LEEME_FASE_D_v26.txt, Spanish) | 15447 | `a96cacaab1fcf5e24f5d1ff4ee77aec6070d3da33bb4984fea69dac9c64644dc` |

TAR: 13 members in the v25 order; only OpenGate7M3.mod differs. The `--run` upload is 50 chunks (as v25).

### 3.2 Lab build `a7m3-opengate-lab/build/opengate-v26/` (gitignored)

| file | sha256 |
| --- | --- |
| opengate_7m3_plan.json | `d0411ec8a0e14b09db6969b1775c0bb7054a9b5078ad7c66df559d60b4721934` |
| og_avcam_sites.h | `19c93c2ffd4c2d2ccea055b95909a1c7a7c040a5dd25b793d06db25030a93816` |
| og_libmpr_sites.h (unchanged) | `98933f3ccec1a613f8610eac9efc760670cb0d2f48a651a454a9ff5d6d2e986f` |
| mods/opengate_7m3/OpenGate7M3.mod | `b276998d1a6aff2df496d5018ad79d289c89385e6c5dee82703421822556167b` |
| mods/opengate_7m3/opengate_7m3.elf | `215ec134acf8733fc13c52ab86ddc49df6acf4618735a510fc90f449ec0dc46b` |
| mods/opengate_7m3/opengate_7m3.o | `8951505df551587ca1e218d43cfeb23bebae760d3d04b62a9fb4fb5a772d776e` |
| mods/opengate_7m3/pack_opengate_7m3.json | `7c7d99b2450d9be8266173f8230a2569ac91d6b0845d92c81cccfb68d479b6e9` |

### 3.3 v26 source (lab worktree, uncommitted)

| file | sha256 |
| --- | --- |
| tools/research/opengate_7m3_plan.py | `a37b3da476287c3023d15584873c5fa62ea6b671e625557bafe4063886362ffb` |
| mods/opengate_7m3/opengate_7m3.c | `81ee029617e52b23eb60dc5cee16d39a2c641352647ab9ced762fb3c13b737ed` |
| mods/opengate_7m3/og_avcam_sites.h | `19c93c2ffd4c2d2ccea055b95909a1c7a7c040a5dd25b793d06db25030a93816` |
| mods/opengate_7m3/build_macos.sh | `ffc4289fdba83e807fca32086fa939a7ef5b97f560a16093b41572bd04e965d4` |
| mods/opengate_7m3/hosttest/og_host_sim.c | `a508040a52f6d1db28ad6382142488219c10245c54eafd0abc5e7c31f7caf3b8` |

### 3.4 QEMU card, steps, runners

**Card `~/a7m3-media/sd32-v26.img`**: sha256 `0065b7a3d1a5e68187273df57cb20c613edcf3b176b95996f8cc9e258f6b648d`;
`.json` `2d7a62551cce9144044f99691c1a687ea73ae4e8edb18805426a45806dba7593`.
```
~/.venv-a7m3/bin/python scripts_locales/sesion-28/qemu/make_card25.py packs/a7m3-fw404-opengate-v26 \
  ~/a7m3-media/sd32-v26.img --drop MenuTouchFull.mod,MovieNR.mod --probe scripts_locales/sesion-28/qemu/probe_og.sh
```

| card file | sector | bytes | sha256 |
| --- | --- | --- | --- |
| LAUNCH.SH | 12448 | 5210 | `61111e14cf9c4ddd062b0418dc6966bc77e4e3610ab4052541ffeefefd10f5d2` |
| MLV2.TAR (QEMU TAR, two mods dropped) | 12512 | 1003520 | `9bb097fcdf770172cac96a504316a2e856bbc7172bfbea089ee3f8cabe49f491` |
| PROBE.SH | 14496 | 2336 | `02c55e5c...` (= v24/v25) |

| file (`scripts_locales/sesion-29/v26/`) | sha256 | note |
| --- | --- | --- |
| `steps_v26.txt` | `79491197...` | v25 steps, only launch sha and TAR sha changed |
| `runmode_v26.sh` | `3f0466a9...` | KIND A3r/A3rL/A3rL17/P/T2 (Mode item) or R750/R739/R731/R726/R739m (Full height item); FHD 24p setup for T2; `OFFONLY=1` restore-only |
| `offstep_v26.sh` / `batch_v26.sh` | `1e8c364d...` / `97049d61...` | = v25 logic, v26 names |
| `setupfhd24_slow.sh` | `15454cf2...` | XAVC S HD, Record Setting 24p 50M (4 down) |
| `stockrec_fhd24_v26.sh` | `d6ae5256...` | stock FHD 24p REC reference (mod never ON) |
| `qemu_regs_v26.py`, `qemu/analyze_run.sh` | `48406b96...`, `227d44e1...` | REC registers (= v25 logic); per-run analysis |
| `qemu_words_v26.py` | `3259e007...` | read-back of every unit in the dumped pages vs the v26 plan (pre / on / rec / off) |
| `test_v26_extra.py`, `test_work/runextra26.sh` | `a25f256a...`, `fa155e08...` | v26 extra tests |
| `qemu/linefam.py`, `qemu/recdiff.py` (+ outputs) | | line-count family audit, REC-window MMIO diff |

## 4. Predicted logs (release .mod, DFE log Off, NTSC)

```
apply mode=R750 tbl=44d34e4115ae650a ... final_rb=ok units=211 bytes=409 ... code_units=2 icache=unverified tbb=14->33 st=ok
apply mode=R739|R731|R726|R739m ... final_rb=ok units=209 bytes=409 ... tbb=14->0e st=ok
apply mode=T2 ... final_rb=ok units=8 bytes=14 ... st=ok
apply mode=A3rL17 ... units=208 bytes=260 ... code_units=2 icache=unverified tbb=14->33 st=ok   (= v24/v25)
restore mode=<m> ... units restored=<units> stock=0 skipped=0 err=0
probe ... probe verdict23 A3rL=would_apply D1=would_apply T2=would_apply
      probe verdict26 R750=would_apply R739=would_apply R731=would_apply
      probe verdict26b R726=would_apply R739m=would_apply ... stores=0 st=probe_done nothing_written
```

## 5. Tests (no QEMU, no camera)

Scratch mirror with identity `menu_mode` as in v24/v25 (`test_work/mkmirror.sh`, `runlab.sh`). Outputs:
`test_work/lab_v26.txt`, `test_work/extra_v26.txt`.

| suite | result |
| --- | --- |
| lab mod + plan tests, v25 | 92 passed, 11 failed, 3 skipped |
| lab mod + plan tests, **v26** | 92 passed, **11 failed** (the same 11 test ids as v25; pytest "13 failed" counts 2 sub-failures), 3 skipped |
| `v26/test_v26_extra.py` | **18 passed** (+14 subtests) |

The 11 failures are the v25 set (pins of xsegs, probe mmap bound, packaging/menu text, unit counts, rcfit body, v20
menu, calcrc segment, thumb list, rcfit cfg index); none is a behaviour change of a kept mode.

`test_v26_extra.py`: V26Tables (every kept mode A2/A3/B/A3p/A3r/A3s/A3rL/D1/A3rL17 has the same units, segments and
pages as the v25 plan; hand-derived key words per rung and T2 vs the expected image; rung word set = A3rL + 3;
R726 = A2 except pace/lead/D14; T2 confinement; 20:13 immediates decode; FitAspect arithmetic), V26Host
(byte-exact apply/restore, two-selection refusal, switch sequences, RC fit Stock, PAL refusal, T2 foreign runtime
refusal, Probe verdict lines), V26Release (Unicorn, real menu text and order, each Full height index applies the
right rung, Mode+Full height conflict writes nothing, Probe read-only). Host counts: R750 211/409, R739/R731/R726/
R739m 209/409, T2 8/14, A3rL 206/258, A3rL17 208/260.

## 6. Documents

- `DESIGN.md`, `QEMU_V26_RESULTS.md`, this file, `v26.diff`.
- `LEEME_FASE_D_v26.txt` (Spanish, owner) = pack `LEEME_FASE_D.txt` (byte-identical, `a96cacaa...`).
- T2 is in the binary (Mode index 5) but dropped from the protocol after QEMU showed FHD 24p does not use its list
  (DESIGN.md 4); the .mod was not rebuilt so that the QEMU validation of the R rungs applies to the packed file.
