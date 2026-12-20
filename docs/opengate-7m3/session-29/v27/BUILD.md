# opengate v27 build record

Date: 2026-12-19. Design: `DESIGN.md`. QEMU: `QEMU_V27_RESULTS.md`.
- No camera, USB, sudo or /dev/mem access (the pack runner was only imported offline for `verify_bundle`; no
  `--check`, no `--run`, no `leer_logs.py`). No git operation. No network upload.
- No input file was modified. The v26 / v25 packs, the v26 folder and its camera logs, firmware, av-cam.bin and the
  earlier QEMU cards were only read. New outputs: `packs/a7m3-fw404-opengate-v27/`, `scripts_locales/sesion-29/v27/`,
  `a7m3-opengate-lab/build/opengate-v27/` and `build/opengate-v27-det/` (gitignored), `~/a7m3-media/sd32-v27.img`
  (+ `.json`), QEMU run folders `~/a7m3-runs/p34_*` and their step copies `scripts_locales/sesion-28/qemu/steps_og-p34_*.txt`
  (written by `boot28og.sh`, as for every earlier run). The lab worktree source files listed in 3.3 were edited
  (uncommitted, as v24-v26).

| item | value |
| --- | --- |
| writer table | `95c68890281ff8ac` (1268 units, 46 segments; v26 `44d34e4115ae650a`, 1482 / 53) |
| OpenGate7M3.mod | 49164 bytes (code 48400), `2ce1ae47b2d4dd25c48bf7537bbca05f7d78b357bd6519c86ca191baccc6e7be` |
| camera pack | `packs/a7m3-fw404-opengate-v27/`, MLV2.TAR 1003520 bytes `cb08612f...` (49 upload chunks) |
| QEMU card | `~/a7m3-media/sd32-v27.img` `37350380...` |

## 1. Inputs (read only)

| input | sha256 |
| --- | --- |
| av-cam.bin (`.../0700_part_image/dev`) | `e1b0f84e8323005a...` (as recorded in v26 BUILD.md 1; read only) |
| kit header `m3og_design.h` | `d6cdbae1501a5432b16f402498563090b9e6ac52b17f303f82d749b5cea38a5a` (as v24-v26) |
| stock pack `packs/a7m3-fw404-ram-test-pack-v7-alex` | as v24-v26 |
| LiveViewDesqueeze.mod (copied from `build/opengate-v26/mods`) | `a18d69f69e62d85e247d0141f68b070da5a7048c02ca1a3a75a0601f48a71e93` (as v25/v26) |
| v26 plan JSON (identity input) | `build/opengate-v26/opengate_7m3_plan.json` `d0411ec8...` |
| v26 .mod (identity input of `test_v27_extra.py`) | `build/opengate-v26/mods/opengate_7m3/OpenGate7M3.mod` `b276998d...` |

## 2. Steps

1. **Snapshot.** Before any edit the lab source (uncommitted v26 state) was copied to `v27/v26_source_snapshot/`
   with `SHA256SUMS.txt` (sha256 `ebd44cdb...`; 11 files: the five v26 BUILD 3.3 files, README, libmpr header, host
   sim build script, the two lab test files and `build_opengate_v17_pack.py`). The five pinned hashes equal v26
   BUILD 3.3 (plan `a37b3da4`, `.c 81ee0296`, `og_avcam_sites.h 19c93c2f`, `build_macos.sh ffc4289f`, host sim
   `a508040a`).
2. **v26 reproducibility, before editing.** The unmodified source regenerated the v26 plan JSON / headers
   byte-identical (`d0411ec8`, `19c93c2f`, `98933f3c`) and rebuilt the v26 .mod byte-identical:
   `b276998d1a6aff2df496d5018ad79d289c89385e6c5dee82703421822556167b` (scratch build, log in the scratchpad).
3. **Edits** (`v27.diff`, sha256 `eb0ba3d2c20b5ca557bd5bf843be6e024f05bfd73a7acb64240711ff0fb85a6e`, 5 files, diff
   against the snapshot):
   - `tools/research/opengate_7m3_plan.py`: R750 / T2 / R739m removed from `WRITER_MODES`, `V25_MODES` and the
     CalcRC tables; T2 no longer appended in `writer_blocks`; v26 T2 confinement check replaced by the v27 check
     (dropped modes absent, no unit at the T2 sites, no unit/segment with bits 0x1000/0x400/0x40, Mode item =
     R726 | R731 | R739 | A3rL17); `tables["v27"]`; header comment of the bit list.
   - `mods/opengate_7m3/opengate_7m3.c`: menu `menu_mode()` = {R726, R731, R739, A3rL17, Probe}; `pace_mode()`,
     `CFG_PACE`, `OG_SEL_CONFLICT`, the `refused_two_selections` path and the `pace=` log key removed; cfg layout
     back to v24 (PAL cfg[3], RC fit cfg[4]); enum without T2/R750/R739m (internal numbers after D1 move down);
     `lb_mode` names, `mode_bit`, `a3_rule`, `ntsc_only`; Probe: 12 passes, verdict line `verdict27`.
   - `mods/opengate_7m3/build_macos.sh`: SMNU items `Mode:0:OpenGate R726 3:2|R731 3:2|R739 3:2|A3rL17 17:10|Probe
     read-only`, Guard, DFE log, PAL B, RC fit (Full height removed).
   - `mods/opengate_7m3/og_avcam_sites.h`: regenerated (cmp equal to `build/opengate-v27/og_avcam_sites.h`).
   - `mods/opengate_7m3/hosttest/og_host_sim.c`: `og_sim_set_cfg` writes PAL to cfg[3], RC fit to cfg[4].
   The lab test files were not changed.
4. **Commands** (from `a7m3-opengate-lab/`; `O=build/opengate-v27`):
   ```
   PYTHONDONTWRITEBYTECODE=1 ~/.venv-a7m3/bin/python -m tools.research.opengate_7m3_plan --header <kit m3og_design.h> \
       --fw-dev <.../0700_part_image/dev> --json $O/opengate_7m3_plan.json --c-header $O/og_libmpr_sites.h \
       --avcam-header $O/og_avcam_sites.h > $O/gen_log.txt   # og_avcam_sites.h copied to mods/opengate_7m3/
   MOD_PY=~/.venv-a7m3/bin/python bash mods/opengate_7m3/build_macos.sh $O/mods/opengate_7m3 > $O/build_log.txt
   cp -R build/opengate-v26/mods/liveview_desqueeze_7m3 $O/mods/
   PYTHONDONTWRITEBYTECODE=1 python3 -m tools.research.build_opengate_v17_pack \
       --stock ../packs/a7m3-fw404-ram-test-pack-v7-alex --mods $O/mods --out $O \
       --version opengate-v27-experimental > $O/pack_log.txt
   ```
5. **Determinism.** A second .mod build (scratchpad) gave identical `.mod`, `.elf` and `.o`; a second pack build
   into `build/opengate-v27-det` gave identical TAR, libJit and manifest.
6. **Identity of the kept writes** (`identity_v27.py` -> `identity_v27.txt`, and `test_v27_extra.py`): see
   DESIGN.md 3. Result PASS: R726 / R731 / R739 209 units 409 bytes, A3rL17 208 / 260, ordered unit lists,
   segments and pages identical to v26; 0 units new in v27; Unicorn store sequences of the release binaries
   identical (apply and restore, RC fit Auto and Stock).
7. **Pack folder.** MLV2_OPENGATE.TAR -> MLV2.TAR, libJit_opengate.so -> libJit.so, `manifest_opengate.json`
   copied; `leer_logs.py` = v26 (byte-identical, `61166659...`); `run_a7m3_ram_test.py` = v26's with only the pins
   changed: line 26 TAR size 1013760 -> 1003520, line 27 TAR sha, line 31 libJit sha; `SHA256SUMS` covers MLV2.TAR
   and libJit.so; `LEEME_FASE_D.txt` = `v27/LEEME_FASE_D_v27.txt`. Offline `verify_bundle(<pack>)` (module imported
   with `-I`, `PYTHONDONTWRITEBYTECODE=1`, no USB code path) passed; no `__pycache__` was created.

## 3. Artefacts (sha256)

### 3.1 Camera pack `packs/a7m3-fw404-opengate-v27/`

| file | bytes | sha256 |
| --- | --- | --- |
| MLV2.TAR | 1003520 | `cb08612f5a5c6c112d6086db7d370e3ad05a3c0bab17d454799ce84f12443369` |
| libJit.so | 17116 | `3ff673ed801482d70a3ba44815c1cf4cbb811771638fbbcad0c5bf20ef88726f` |
| manifest_opengate.json (`opengate-v27-experimental`) | 2735 | `915066cc0ea7ab72b3115517733328746455573f58f4310c6d0d580118e6a914` |
| run_a7m3_ram_test.py | 15568 | `8dc9636531feb61547bcc14cf39cfd782aa4d3e0ef3dbb62286ac7eb5515ac96` |
| leer_logs.py (= v26) | 5990 | `61166659d7e1f79938fccca776ad5a8c772aab1cc76d29adcd50a123f6f3c87d` |
| SHA256SUMS | 151 | `43180c9ce31fd0def31e4f53db72c1781a7f206373462fe430ac7d616c294022` |
| LEEME_FASE_D.txt (= v27/LEEME_FASE_D_v27.txt, Spanish) | 10077 | `6e069bb1022ed6f9d2ddeb9e1dc2b61c661e59b1430c032d2b2e1355a44d9c62` |

TAR: the same 13 members as v26, same order, same headers; only OpenGate7M3.mod differs (54192 -> 49164 bytes).
The TAR is 10240 bytes shorter than v26 (1003520 = v24's size), so the `--run` upload is **49/49** chunks of
20480 bytes, not 50/50. The launcher in libJit.so concatenates `p[0-9][0-9][0-9]` and checks the pinned TAR sha
(`set -- cb08612f...`); it does not depend on the chunk count (v24 ran on the camera with 49).

### 3.2 Lab build `a7m3-opengate-lab/build/opengate-v27/` (gitignored)

| file | sha256 |
| --- | --- |
| opengate_7m3_plan.json | `6a645690c32fe87be6c8cb10457343d5687fc91812c55b0ceaf3f812bee466b9` |
| og_avcam_sites.h | `94b1f007e8ecf95b92ee030f7df2bdc317e30334ddd58c8fed182c2605ed632a` |
| og_libmpr_sites.h (unchanged) | `98933f3ccec1a613f8610eac9efc760670cb0d2f48a651a454a9ff5d6d2e986f` |
| mods/opengate_7m3/OpenGate7M3.mod | `2ce1ae47b2d4dd25c48bf7537bbca05f7d78b357bd6519c86ca191baccc6e7be` |
| mods/opengate_7m3/opengate_7m3.elf | `dcf9c5a27a26fcf0605b3ee181ecf4e792940d79676f46066c2e837c4d32f3ea` |
| mods/opengate_7m3/opengate_7m3.o | `d5093b7fbe7d3bc608f5d623027d6d71276635b02c9ba7859144ecc0fe6718c5` |
| mods/opengate_7m3/pack_opengate_7m3.json | `4b5f38194e9937bd1bbbdef05e26ebea06478c2d1e00a558a34ecfc1baa79e5f` |

### 3.3 v27 source (lab worktree, uncommitted)

| file | sha256 |
| --- | --- |
| tools/research/opengate_7m3_plan.py | `50df9270841fd88bec21cc6754e0b5cef5883c70dbb8f82f9398066dac0c767e` |
| mods/opengate_7m3/opengate_7m3.c | `cd1b74792bbb1bb091a8ad8a4584afd33f0f129cda3dafc68295a640a59d260b` |
| mods/opengate_7m3/og_avcam_sites.h | `94b1f007e8ecf95b92ee030f7df2bdc317e30334ddd58c8fed182c2605ed632a` |
| mods/opengate_7m3/build_macos.sh | `8e4ce5d7e408f75dce524b0ffc4c4cd5bcb24c33c16ba267399f64629dbef2cf` |
| mods/opengate_7m3/hosttest/og_host_sim.c | `7ddc178ab45f2df043f0139f0c28a9d2be3130d897fae760d35719f7fd13e2f3` |

### 3.4 QEMU card, steps, runners

**Card `~/a7m3-media/sd32-v27.img`**: sha256 `373503804b7704a63615ab3ac836902a144e859bedaca8a9168c5841cc428cc2`;
`.img.json` `8403c64ed54b934f21849b0ef7676ba7a7ef34cf827cd8f47e0555c888b12e47`.
```
~/.venv-a7m3/bin/python scripts_locales/sesion-28/qemu/make_card25.py packs/a7m3-fw404-opengate-v27 \
  ~/a7m3-media/sd32-v27.img --drop MenuTouchFull.mod,MovieNR.mod --probe scripts_locales/sesion-28/qemu/probe_og.sh
```

| card file | sector | bytes | sha256 |
| --- | --- | --- | --- |
| LAUNCH.SH | 12448 | 5210 | `4e863e72c9b36c3275e6849cc6f9e42ca86f0de1d79685dcbd4efae9a976d975` |
| MLV2.TAR (QEMU TAR, two mods dropped) | 12512 | 993280 | `c5e43b202482f5842b46385747c71238100a31859ee801673517d4b41f995478` |
| PROBE.SH | 14496 | 2336 | `02c55e5c...` (= v24-v26) |

| file (`scripts_locales/sesion-29/v27/`) | sha256 | note |
| --- | --- | --- |
| `steps_v27.txt` | `74a7f5cd...` | v26 steps, only launch sha and card TAR size/sha changed |
| `runmode_v27.sh` | `2ebb31d8...` | KIND R726/R731/R739/A3rL17/P = Mode index 0..4; `OFFONLY=1` restore-only; Enter count by `while` loop (QEMU_V27_RESULTS.md 3) |
| `offstep_v27.sh` / `batch_v27.sh` | `eee89047...` / `7fcc03cf...` | = v26 logic, v27 names, run prefix `p34_` |
| `qemu_regs_v27.py`, `qemu/analyze_run.sh` | `110ec28a...`, `6273631e...` | = v26 logic |
| `qemu_words_v27.py` | `5699a849...` | v26 logic with the v27 plan JSON |
| `qemu/linefam.py` (= v26), `qemu/recdiff_v27.py` | `45670db4...`, `92726009...` | REC-window MMIO diff |
| `identity_v27.py` | `7df510e0...` | plan identity proof |
| `test_v27_extra.py`, `test_work/runextra27.sh` | `ad3afc70...`, `3bcce13a...` | v27 extra tests (outputs `test_work/extra_v27.txt` `7ef0976e...`, `test_work/lab_v27.txt` `b605b086...`) |

## 4. Predicted logs (release .mod, DFE log Off, NTSC)

```
OG_ON rsn=1 mode=R726 guard=on dfelog=off pal=refuse rcfit=auto held=0 mpr=... id=ok sites=SSSSSSSSSSSSSSSSSS
 apply mode=R726 tbl=95c68890281ff8ac route=wb mmdbg=0 oril=ok tv=59.94 rcfit=auto
 chk segs=27 stock=27 target=0 other=0 xsegs=15 xdirty=0
 ... final_rb=ok units=209 bytes=409 batches=16 tbb=14->0e maps=<n> st=ok          (R731, R739 the same)
apply mode=A3rL17 ... units=208 bytes=260 batches=15 code_units=2 icache=unverified tbb=14->33 st=ok
restore mode=<m> ... units restored=<units> stock=0 skipped=0 err=0
probe ... probe verdict23 A3rL=would_apply D1=would_apply / probe verdict24 A3rL17=would_apply /
      probe verdict27 R726=would_apply R731=would_apply R739=would_apply ... stores=0 st=probe_done nothing_written
```

## 5. Tests (no QEMU, no camera)

Scratch mirror with identity `menu_mode` as in v24-v26 (`test_work/mkmirror.sh`, `test_work/runlab.sh` = v26
copies; mirror build `16f27977...`). Outputs: `test_work/lab_v27.txt`, `test_work/extra_v27.txt`.

| suite | result |
| --- | --- |
| lab mod + plan tests, v26 (`v26/test_work/lab_v26.txt`) | 92 passed, 11 failed (13 incl. sub-failures), 3 skipped |
| lab mod + plan tests, **v27** | **93 passed, 10 failed, 3 skipped** (80 subtests passed) |
| `v27/test_v27_extra.py` | **15 passed** (+16 subtests) |

The 10 v27 failures are a subset of the v26 set (same test ids): test_a2_ntsc_apply_restore_exact,
test_a2_to_a3p_switch_and_off, test_mode_b_qemu_r3_units_apply_restore, test_probe_stock_body,
test_rcfit_auto_writes_and_restores_the_tbb_byte, TestArmRelease::test_packaging, test_code_blocks_are_thumb_code,
test_unit_counts_and_layout, test_v20_menu_modes, test_v21_calcrc_unit_and_segment (pins of xsegs, probe bounds,
menu text, unit counts, calcrc segment). `TestArmRelease::test_rcfit_auto_and_stock_on_arm` (failing in v25/v26)
passes again because the RC fit byte is back at the v24 cfg index the lab test expects.

`test_v27_extra.py`: V27Tables (every kept mode's ordered units / segments / pages / byte counts = v26; no unit
new; dropped modes and their bits / T2 sites absent; body units only A3rL17's; hand-derived R726/R731/R739 key words;
R726 = A2 except pace/lead/D14; counts), V27Host (byte-exact apply/restore R726/R731/R739/A3rL/A3rL17, switch
sequence, RC fit Stock at cfg[4] and PAL at cfg[3], PAL refusal, Probe verdict lines and adopt), V27Release
(Unicorn: real menu text/order/defaults, fresh-load defaults apply R726, each Mode index applies the right mode with
DFE log Off and Every start, Probe read-only (PROT_READ only), out-of-range Mode = Off, and the v26-vs-v27 ordered
store sequence identity).

## 6. Documents

- `DESIGN.md`, `QEMU_V27_RESULTS.md`, this file, `v27.diff`, `identity_v27.txt`.
- `LEEME_FASE_D_v27.txt` (Spanish, owner) = pack `LEEME_FASE_D.txt` (byte-identical).
