# opengate v25 build record

Date: 2026-12-18/19. The design is in `DESIGN.md` and QEMU in `QEMU_V25_RESULTS.md`.
- No camera, USB, sudo or /dev/mem access. No git operation. No network upload.
- No input file was modified. The v24 pack, v24 folder, firmware, av-cam.bin and the earlier QEMU cards were only
  read. All results are in new folders.

| item | value |
| --- | --- |
| writer table | `4475ea5768473617` (1480 units, 50 segments; v24 `592724cc10a85110`) |
| OpenGate7M3.mod | 54084 bytes (code 53184), `41a79315e82150f26fab570336317ad66a42bae3d9da9ce2368c350d6d18985c` |
| camera pack | `packs/a7m3-fw404-opengate-v25/`, MLV2.TAR 1013760 bytes `f17a2ad6...` |
| QEMU card | `~/a7m3-media/sd32-v25.img` `282bc15c...` |

## 1. Inputs (read only)

| input | sha256 |
| --- | --- |
| av-cam.bin (`.../0700_part_image/dev`) | `e1b0f84e8323005a34b43de6dd0083fca712d2c654f0d9716512e0a54631bbe7` |
| kit header `m3og_design.h` | as v24 |
| stock pack `packs/a7m3-fw404-ram-test-pack-v7-alex` | as v24 |
| LiveViewDesqueeze.mod (copied from `build/opengate-v24/mods`) | `a18d69f6...` (as v24) |

## 2. Steps

1. **Snapshot.** The lab source (the uncommitted v24 state) was copied to `v25/v24_source_snapshot/` with
   `SHA256SUMS.txt` before any edit. Its hashes equal v24 BUILD 3.3 (`.c ad37c773`, `og_avcam_sites.h c921dd74`,
   plan `edbd33e3`, `build_macos.sh 6c1b7dd9`).
2. **v24 reproducibility, before editing.** The unmodified source rebuilt the v24 .mod byte-identical
   (`7bd7ea6e...`).
3. **Edits** (`v25.diff`, sha256 `ddbe86c75da5a2e749793a378ce12d367fc76a6c6f442063ab33f4ffb3258854`; 5 files):
   `tools/research/opengate_7m3_plan.py`, `mods/opengate_7m3/opengate_7m3.c`, `mods/opengate_7m3/og_avcam_sites.h`
   (regenerated), `mods/opengate_7m3/build_macos.sh`, `mods/opengate_7m3/hosttest/og_host_sim.c` (cfg layout only).
   The lab test files were not changed.
4. **Second build (menu layout).** The first v25 build (`f42d57f7...`, Pace test as the 6th item) was replaced
   before any camera use because QEMU showed that page 2 of the submenu cannot be reached with the buttons
   (DESIGN.md 1). Only `opengate_7m3.c` (CFG_* indices), `build_macos.sh` (item order) and the host sim changed;
   the writer table and headers are byte-identical. Pack, card and steps were regenerated; the `f42d57f7` outputs
   were overwritten in the v25 folders (never used, never on a camera).
5. **Commands** (from `a7m3-opengate-lab/`; `O=build/opengate-v25`):
   ```
   PYTHONDONTWRITEBYTECODE=1 ~/.venv-a7m3/bin/python -m tools.research.opengate_7m3_plan --header <kit m3og_design.h> \
       --fw-dev <.../0700_part_image/dev> --json $O/opengate_7m3_plan.json --c-header $O/og_libmpr_sites.h \
       --avcam-header $O/og_avcam_sites.h                    # = mods/opengate_7m3/og_avcam_sites.h (cmp)
   MOD_PY=~/.venv-a7m3/bin/python bash mods/opengate_7m3/build_macos.sh $O/mods/opengate_7m3
   cp -R build/opengate-v24/mods/liveview_desqueeze_7m3 $O/mods/
   python3 -m tools.research.build_opengate_v17_pack --stock ../packs/a7m3-fw404-ram-test-pack-v7-alex \
       --mods $O/mods --out $O --version opengate-v25-experimental
   ```
   Logs: `$O/gen_log.txt`, `$O/build_log.txt`, `$O/pack_log.txt`.
6. **Determinism.** A second build into the scratchpad gave the identical .mod `41a79315...`.
7. **Pack folder.** MLV2_OPENGATE.TAR → MLV2.TAR, libJit_opengate.so → libJit.so, `manifest_opengate.json`
   copied; `leer_logs.py` unchanged from v24; `run_a7m3_ram_test.py` = v24's with only lines 26/27/31 changed (TAR
   size 1003520 → 1013760, TAR sha, libJit sha); `SHA256SUMS` covers MLV2.TAR and libJit.so;
   `LEEME_FASE_D.txt` = `v25/LEEME_FASE_D_v25.txt`.

## 3. Artefacts (sha256)

### 3.1 Camera pack `packs/a7m3-fw404-opengate-v25/`

| file | bytes | sha256 |
| --- | --- | --- |
| MLV2.TAR | 1013760 | `f17a2ad65ac6dcdfa771d6b669e5bf5946e00e718f8e724c03bc7789c13261a0` |
| libJit.so | 17116 | `f2161a6ed2c9f1638667655867926edb561b385198f5afd4a9e105020ba60996` |
| manifest_opengate.json (`opengate-v25-experimental`) | 2735 | `f9b54d87dc7d3536cf5a1d080043f6e1c3055be98ba184a0bfd916ab1f4cfd70` |
| run_a7m3_ram_test.py | 15568 | `5957e722cf2e0b44640b349bce092b640051484bf61c69f36c455ce0be8114ca` |
| leer_logs.py (= v24) | 5990 | `61166659d7e1f79938fccca776ad5a8c772aab1cc76d29adcd50a123f6f3c87d` |
| SHA256SUMS | 151 | `3d1c63d266802677c7a936b0f195addebede25c031ddb14f18af2eeeaa8bf231` |
| LEEME_FASE_D.txt (= v25/LEEME_FASE_D_v25.txt, Spanish) | 14070 | `0c3eb75738d81134bc01dc331ca514a437661e75964a5e4b3fc28ea291456caf` |

Pack checks:
- 13 TAR members in the v24 order; only OpenGate7M3.mod differs (`41a79315...` inside).
- The manifest differs from v24 only in the version, TAR/libJit sha and size, and the mod bytes/sha.
- Offline `verify_bundle(<pack>)` (imported from the runner, `main` not run) passed.
- **The TAR grows 1003520 → 1013760 bytes: the `--run` upload is 50 chunks, not 49.**

### 3.2 Lab build `a7m3-opengate-lab/build/opengate-v25/` (gitignored)

| file | sha256 |
| --- | --- |
| opengate_7m3_plan.json | `ae2ccd7e3bac68c4411e97c5bff4a09a9d66192b0d5010194e932e96ef8e5bac` |
| og_avcam_sites.h | `81f83617c22e4b15271a09343b39f12abd8ad332b2e9ad9ed2a632bd075ad9ee` |
| og_libmpr_sites.h (unchanged) | `98933f3ccec1a613f8610eac9efc760670cb0d2f48a651a454a9ff5d6d2e986f` |
| mods/opengate_7m3/OpenGate7M3.mod | `41a79315e82150f26fab570336317ad66a42bae3d9da9ce2368c350d6d18985c` |
| mods/opengate_7m3/opengate_7m3.elf | `59bbd3ed6beafc6a1066d15d538caadbfcd077ad18062bbbe64d10355b3260b5` |
| mods/opengate_7m3/opengate_7m3.o | `c98d2070bdfc2c713fca88b1236cf5ad3d94693e8f386ad96cb81fadde05529e` |
| mods/opengate_7m3/pack_opengate_7m3.json | `6da618e2232c7095a51a13c9e23e1db8869a2f1f685a7905fef066a6aa3fa649` |

### 3.3 v25 source (lab worktree, uncommitted)

| file | sha256 |
| --- | --- |
| tools/research/opengate_7m3_plan.py | `ccf38b0fc7db61fa56bd738bd771fb87ce4094657a9201c60b9a7a485fbe4fcb` |
| mods/opengate_7m3/opengate_7m3.c | `5c2851009fe5b74894befc7dd2d0e96303ddeb59549d94d13b22132e8b04dcb9` |
| mods/opengate_7m3/og_avcam_sites.h | `81f83617c22e4b15271a09343b39f12abd8ad332b2e9ad9ed2a632bd075ad9ee` |
| mods/opengate_7m3/build_macos.sh | `662a5b8d78f47b031c3de43e5b241179874105bd0045841ffab87209e3c264d8` |
| mods/opengate_7m3/hosttest/og_host_sim.c | `b5fa7c0dbe6feca0876d20fc7183ffa7269752fa6393f319a428a95b5038df7c` |

### 3.4 QEMU card, steps, runners

**Card `~/a7m3-media/sd32-v25.img`** (new): sha256 `282bc15cd3f2649b26ce90424f57b7ba7635b2b436c73872b5b93097fe5a6a7f`;
`.json` `a287cd55e48546dbef8dd944545f560b41ff09c96d02450ecae138c049844bc6`.
```
~/.venv-a7m3/bin/python scripts_locales/sesion-28/qemu/make_card25.py packs/a7m3-fw404-opengate-v25 \
  ~/a7m3-media/sd32-v25.img --drop MenuTouchFull.mod,MovieNR.mod --probe scripts_locales/sesion-28/qemu/probe_og.sh
```

| card file | sector | bytes | sha256 |
| --- | --- | --- | --- |
| LAUNCH.SH | 12448 | 5210 | `76bbd65188c97cbf91fae69dca9e9a80fc7b2838ea650bc7ac9153ffa299a553` |
| MLV2.TAR (QEMU TAR, two mods dropped; 11 members) | 12512 | 1003520 | `be006132065efe0573d6fb847e44cf07a9e2c3a149691b3d8eb3d82772f30937` |
| PROBE.SH | 14496 | 2336 | `02c55e5c...` (= v24) |

All three were re-read from their sectors and match; the TAR ends at sector 14472 (< 14496); the launcher pins
the card TAR; the card's OpenGate7M3.mod is `41a79315...`.

**Steps** `v25/steps_v25.txt` (`8aea21e570b72af5002efe7e016b0e2313d9cfcaa03b9d7b6c38369e4edf8607`) = v24 steps with
only the launch sha and the TAR size/sha lines changed.

| runner | sha256 | note |
| --- | --- | --- |
| `runmode_v25.sh` | `888cfcaf...` | KIND A3r/A3rL/A3rL17/P (Mode item) or P800/P780/P760/T1/T1b (Pace test item, row 6 of page 1); 4K30 setup for T1/T1b; pmemsave read-back; `OFFONLY=1` restore-only |
| `offstep_v25.sh` | `0aa7e6a6...` | v24 offstep + pm_off dumps + quit |
| `batch_v25.sh` | `f74ab3c3...` | sequential passes, one QEMU at a time |
| `setup4k30_slow.sh` | `d9f5f35a...` | Record Setting 4K 30p 60M |
| `qemu_words_v25.py` | `2a4c8ec9...` | read-back of written words vs expected per kind (pre / on / rec / off) |
| `qemu_regs_v25.py` | `5a0248cf...` | REC-window MMIO values (adds D14, sgc1, 1120, camcore 1548) |
| `dev4k30_v25.sh`, `menu_explore_v25.sh` | | stock 4K30 discovery run, submenu navigation exploration |

## 4. Predicted logs (release .mod, DFE log Off, NTSC)

```
apply mode=P800 tbl=4475ea5768473617 ... final_rb=ok units=209 bytes=406 batches=16 tbb=14->33 maps=.. st=ok
apply mode=P780 ... units=211 bytes=408 batches=16 code_units=2 icache=unverified tbb=14->33 st=ok
apply mode=P760 ... units=211 bytes=410 batches=16 code_units=2 icache=unverified tbb=14->33 st=ok
apply mode=T1   ... units=5 bytes=9 batches=4 st=ok          (T1b identical counts)
apply mode=A3rL17 ... units=208 bytes=260 ... code_units=2 icache=unverified tbb=14->33 st=ok   (= v24)
restore mode=<m> ... units restored=<units> stock=0 skipped=0 err=0
probe ... probe verdict25 P800=would_apply P780=would_apply P760=would_apply
      probe verdict25t T1=would_apply T1b=would_apply  ... stores=0 st=probe_done nothing_written
```
`maps=` is a forecast only (QEMU with DFE log Every start: 63 for P modes, 39 for T1).

## 5. Tests (no QEMU, no camera)

As in v24, the lab tests ran in a scratch mirror whose `menu_mode` is the identity (`test_work/mkmirror.sh`,
`runlab.sh`); mirror release build `7b20928c...`, never packed. Outputs: `test_work/lab_v25.txt`,
`test_work/extra_v25.txt`.

| suite | result |
| --- | --- |
| lab mod + plan tests, v24 baseline | 94 passed, 9 failed, 3 skipped |
| lab mod + plan tests, **v25** | 92 passed, **11 failed**, 3 skipped (pytest "13 failed" counts 2 sub-failures) |
| `v25/test_v25_extra.py` | **17 passed** (+13 subtests) |

The 11 failures = the 9 v24 failures (same causes: pins of xsegs, packaging/menu text, unit counts, rcfit body,
v20 menu, calcrc segment, thumb-code list) plus 2 new pins, none a behaviour change of an old mode:
- `test_probe_stock_body`: probe mmap bound 236 > 205 (Probe now runs 15 passes, 5 more).
- `test_rcfit_auto_and_stock_on_arm`: the test sets RC fit at cfg[4]; in v25 RC fit is cfg[5] (cfg[4] = PAL), so
  the test's "Stock" selection lands on PAL Allow. The v25 extra test `test_rc_stock_and_pal_allow_layout` covers RC
  fit Stock and PAL Allow at their new bytes.

`test_v25_extra.py` (env `OG_V25_MOD` = the release .mod): V25Tables (unit counts, A3rL reproduction, word sets,
T1 confinement, decode of the new immediates), V25Host (byte-exact apply/restore of each new mode, conflict
refusal, switch sequences, Probe verdict lines), V25Release (Unicorn, real menu: exact submenu text and order,
each pace index applies the right mode, Mode+Pace conflict writes nothing, Probe read-only). Host counts: P800
209/406, P780 211/408, P760 211/410, T1 5/9, T1b 5/9, A3rL 206/258, A3rL17 208/260.

## 6. Documents

- `DESIGN.md`, `QEMU_V25_RESULTS.md`, this file.
- `LEEME_FASE_D_v25.txt` (Spanish, owner) = pack `LEEME_FASE_D.txt`.
