# opengate v24 build record

Date: 2026-12-18. The design is in `DESIGN.md` and QEMU in `QEMU_V24_RESULTS.md`.
- No camera, USB, sudo or /dev/mem access.
- No git operation.
- No input file was modified. The v23 pack, v23 folder, firmware, av-cam.bin and the earlier QEMU cards were only read.

| item | value |
| --- | --- |
| writer table | `592724cc10a85110` (859 units, 46 segments); v23 was `ef897e38dfc051af` (857 / 45) |
| OpenGate7M3.mod | 40892 bytes (code 40128), `7bd7ea6e4ce2cf0b0e5b60b5e7ba4c3f067706a5641f86fe96967f09f08547ba` |
| camera pack | `packs/a7m3-fw404-opengate-v24/`, MLV2.TAR 1003520 bytes `5a508f54...` |
| QEMU card | `~/a7m3-media/sd32-v24.img` `4ac7418a...` |

## 1. Inputs (read only)

| input | sha256 |
| --- | --- |
| av-cam.bin (`.../0700_part_image/dev`, re-checked) | `e1b0f84e8323005a34b43de6dd0083fca712d2c654f0d9716512e0a54631bbe7` |
| kit header `m3og_design.h` | `d6cdbae1501a5432...` (as v23) |
| stock pack `packs/a7m3-fw404-ram-test-pack-v7-alex` | as v23 |
| LiveViewDesqueeze.mod (copied from `build/opengate-v23/mods`) | `a18d69f69e62d85e247d0141f68b070da5a7048c02ca1a3a75a0601f48a71e93` |

## 2. Steps

1. **Snapshot.** The current lab source (the uncommitted v23 state) was copied to `v24/v23_source_snapshot/`, with
   `SHA256SUMS.txt`, before any edit. Its hashes equal v23 BUILD 4.3 (`.c 5b8a3b90`, `og_avcam_sites.h 5a858f4c`,
   plan `979de033`, `build_macos.sh 68276575`, libmpr `98933f3c`).
2. **v23 reproducibility, before editing.** The generator reproduced the lab headers and the v23 plan JSON
   byte-for-byte, and the rebuilt v23 .mod is `0e85e4b1...` (= v23).
3. **Edits** (`v24.diff`, sha256 `02da89a245065dfda2f891a28b935dd92dc37addada198344e046a5fa126b647`; 4 files):
   `tools/research/opengate_7m3_plan.py`, `mods/opengate_7m3/opengate_7m3.c`, `mods/opengate_7m3/og_avcam_sites.h`
   (regenerated) and `mods/opengate_7m3/build_macos.sh`. The lab test files and the host sim were not changed.
4. **Commands** (from `a7m3-opengate-lab/`; `O=build/opengate-v24`):
   ```
   PYTHONDONTWRITEBYTECODE=1 ~/.venv-a7m3/bin/python -m tools.research.opengate_7m3_plan --header <kit m3og_design.h> \
       --fw-dev <.../0700_part_image/dev> --json $O/opengate_7m3_plan.json --c-header $O/og_libmpr_sites.h \
       --avcam-header $O/og_avcam_sites.h                    # then cp $O/og_avcam_sites.h mods/opengate_7m3/
   MOD_PY=~/.venv-a7m3/bin/python bash mods/opengate_7m3/build_macos.sh $O/mods/opengate_7m3
   cp -R build/opengate-v23/mods/liveview_desqueeze_7m3 $O/mods/
   python3 -m tools.research.build_opengate_v17_pack --stock ../packs/a7m3-fw404-ram-test-pack-v7-alex \
       --mods $O/mods --out $O --version opengate-v24-experimental
   ```
   Logs: `$O/gen_log.txt`, `$O/build_log.txt`, `$O/pack_log.txt`.
5. **Determinism.** A second build into the scratchpad gave the identical .mod sha `7bd7ea6e...`. Regenerating the
   headers gave identical headers.
6. **Pack folder.**
   - MLV2_OPENGATE.TAR → MLV2.TAR and libJit_opengate.so → libJit.so; `manifest_opengate.json` copied.
   - `leer_logs.py` copied unchanged from v23.
   - `run_a7m3_ram_test.py` is v23's with only the TAR and libJit pins (lines 27 and 31) changed.
   - `SHA256SUMS` covers MLV2.TAR and libJit.so.

## 3. Artefacts (sha256)

### 3.1 Camera pack `packs/a7m3-fw404-opengate-v24/`

| file | bytes | sha256 |
| --- | --- | --- |
| MLV2.TAR | 1003520 | `5a508f54906e6441e306ab8b13970d171133d14c3b8442da700835e5d748c1f7` |
| libJit.so | 17116 | `3f2186d59ef84f4254f710664c9015b99f83043cbfb5f1f173f0429042931253` |
| manifest_opengate.json (version `opengate-v24-experimental`) | 2735 | `29f0c389ddef05dd7b52ff4725da67d1a51b9e0fcf9526b487e1b2d6bb489912` |
| run_a7m3_ram_test.py (v23 runner; only the TAR/libJit pins changed) | 15568 | `2758c94cca5c0c7d8ec32635cdde3b1c0d3f5b07534b5fc3669da4f631168e7b` |
| leer_logs.py (identical to v23) | 5990 | `61166659d7e1f79938fccca776ad5a8c772aab1cc76d29adcd50a123f6f3c87d` |
| SHA256SUMS (MLV2.TAR + libJit.so) | 151 | `07d8d09e3674e6125c429d335383e87912829973ec900738a74a514f93fc84d6` |
| LEEME_FASE_D.txt (Spanish, owner) | 11670 | `522f72317b8ed1143d1a15a70a73c69ca3e89bc99ac75866ff042cdce4f7b84d` |

Pack checks:
- The TAR has the same 13 members in the same order as v23. Only OpenGate7M3.mod changed (`7bd7ea6e...` inside).
- The manifest differs from v23 only in the version, the TAR/libJit sha and the OpenGate7M3.mod bytes/sha.
- The offline `verify_bundle(<pack>)` check, imported from the runner without running `main`, passed.
- The TAR size is unchanged (1003520), so the /tmp_bt footprint is the same as v23.

### 3.2 Lab build `a7m3-opengate-lab/build/opengate-v24/` (gitignored)

| file | sha256 |
| --- | --- |
| opengate_7m3_plan.json | `ec215606317927b8a5dc80776eabbccd5d371f6d414fcfbc61b41fa4f5806c21` |
| og_avcam_sites.h (= mods/opengate_7m3/og_avcam_sites.h) | `c921dd748cbbbf46fbca25ee64bd10e558505c7ffba2dc43f74f294b1b6d32f7` |
| og_libmpr_sites.h (unchanged) | `98933f3ccec1a613f8610eac9efc760670cb0d2f48a651a454a9ff5d6d2e986f` |
| mods/opengate_7m3/OpenGate7M3.mod | `7bd7ea6e4ce2cf0b0e5b60b5e7ba4c3f067706a5641f86fe96967f09f08547ba` |
| mods/opengate_7m3/opengate_7m3.elf | `eb33b08f9baa0ffee8f3edeffe960b90ae834e6e0a40110af264b9808f6abc0c` |
| mods/opengate_7m3/opengate_7m3.o | `f015e75e060fb6bc6c37c340e8c29d91efe276196f3e056e17b2b7467da275f7` |
| mods/opengate_7m3/pack_opengate_7m3.json | `dab1ecb62905dc8d2748d8d46249b55fe3b8c5297ac208ed3d493fa23a291800` |
| MLV2_OPENGATE.TAR / libJit_opengate.so / manifest_opengate.json | same as 3.1 |

### 3.3 v24 source (lab worktree, uncommitted)

| file | sha256 |
| --- | --- |
| tools/research/opengate_7m3_plan.py | `edbd33e3464f5efc5308a21777c6c9173de46ab0ff70d47450cfd10d1b4a7075` |
| mods/opengate_7m3/opengate_7m3.c | `ad37c773e56d9c639a1a37c1a048a082866b9473948e462ef15816a0985f3e82` |
| mods/opengate_7m3/og_avcam_sites.h | `c921dd748cbbbf46fbca25ee64bd10e558505c7ffba2dc43f74f294b1b6d32f7` |
| mods/opengate_7m3/build_macos.sh | `6c1b7dd923192979a1ead732f92a3f3dab5e5a60e4b6fe5fb5ff9c6e4ff40127` |

### 3.4 QEMU card and steps

**Card `~/a7m3-media/sd32-v24.img`** (new; `sd31-v23.img` untouched).
- Card sha256: `4ac7418a7ceadc09f7364415e8ff91f0a0b758f6717a1d2929b96c25c72f9445`.
- `sd32-v24.img.json` sha256: `035dbddfaf4928b37f0efcedb4565835120d94d96f07af5eb0d962c2011f91d5`.
- Built with:
  ```
  ~/.venv-a7m3/bin/python scripts_locales/sesion-28/qemu/make_card25.py packs/a7m3-fw404-opengate-v24 \
    ~/a7m3-media/sd32-v24.img --drop MenuTouchFull.mod,MovieNR.mod --probe scripts_locales/sesion-28/qemu/probe_og.sh
  ```

| card file | sector | bytes | sha256 |
| --- | --- | --- | --- |
| LAUNCH.SH | 12448 | 5210 | `157837462057274f936d606bab66d11bb81d11e0ca06c95075c9882ea046dd96` |
| MLV2.TAR (QEMU TAR without the two dropped mods) | 12512 | 993280 | `ef168eb1e1d74dd0e469322e5fe263972133985e43c7c8f892833849cb6d8ff5` |
| PROBE.SH | 14496 | 2336 | `02c55e5c...` (= v23) |

Card checks:
- All three files were re-read from their sectors and match.
- The TAR ends at sector 14452, before 14496.
- The launcher pin is the card TAR (`ef168eb1...`).
- The card's OpenGate7M3.mod is `7bd7ea6e...`.

**Steps.** `v24/steps_v24.txt` (sha256 `886606571139be2e499a2ee98ddaaf7e1c457c6632cede012982b09f6f5eacaa`) is
`v23/steps_v23.txt` with only the launch sha on line 202 and the TAR sha on line 208 changed (sizes and sectors are
equal).

**Runners.**

| file | sha256 | note |
| --- | --- | --- |
| `runmode_v24.sh` | `70b20c4a7a30d6cca0ef023a0c9c21ced8d1712e7a7313b43556f38915bff88a` | v23 runner; CARD `sd32-v24`, STEPSRC `v24/steps_v24.txt`, KIND→Enter: A3r 1, A3rL 2, A3rL17 3, P 4 |
| `runoff_v24.sh` | `e373ab16d2d68bb9e714a0b04bc723f8bfadaba447429468f93a298f92e1bda7` | restore-only variant, same changes |
| `offstep_v24.sh` | `2e4d4eeb7064bf02125ee723645e59d04f4db0675ee574ea79be72caa633c09a` | verbatim copy of `offstep_v23.sh` |

**Do not use the v23 runners with the v24 card.** v23 index 3 is D1 and index 5 is Probe; in v24, index 3 is A3rL17
and index 4 is Probe.

## 4. Predicted logs (release .mod under Unicorn, DFE log Off, NTSC)

```
apply mode=A3rL17 tbl=592724cc10a85110 route=wb mmdbg=0 oril=ok tv=59.94 rcfit=auto
chk segs=27 stock=27 target=0 other=0 xsegs=15 xdirty=0
guard=00+set final_rb=ok units=208 bytes=260 batches=15 code_units=2 icache=unverified tbb=14->33 maps=59 st=ok
restore mode=A3rL17 mmdbg=0 guard=cleared units restored=208 stock=0 skipped=0 err=0 maps=16
probe ... tbb=14 rc159=0f09 ... probe verdict24 A3rL17=would_apply ... probe maps=177 stores=0 st=probe_done nothing_written
```

Map counts:
- Apply: A3r, A3rL and A3rL17 all map 59 (DFE log Off) or 60 (DFE log Every start or Mode change). The body shares
  page 0x035D6000 with `tbb`, so A3rL17 = A3rL.
- Restore: host sim 17 and Unicorn 16.
- Camera: in v23 the camera gave apply 59 and restore 15 for A3r/A3rL with DFE log Off. The same is expected for
  A3rL17. maps= is a forecast; units, bytes, err=0 and st=ok are what count.

## 5. Tests (no QEMU, no camera)

**Mirror.** As in v23, the lab tests ran in scratch mirrors whose `menu_mode` is the identity, so the host sim
reaches every internal mode.
- The mirror script is `test_work/mkmirror.sh`; the runners are `test_work/runlab.sh` and `test_work/runextra.sh`.
- The mirrors were used for host-sim runs only and never packed. Mirror release builds: v23 `c6389e00...`,
  v24 `1ca9a4e8...`.
- The lab worktree was only read by the tests.
- `OG_KIT_HEADER` was set to the kit header; the default `/tmp` path is absent.

| suite | result | failures |
| --- | --- | --- |
| lab mod + plan tests, **v23 baseline** (snapshot mirror) | 98 passed, 5 failed, 3 skipped | the 5 known pins: `test_rcfit_auto_writes_and_restores_the_tbb_byte`, `test_packaging`, `test_unit_counts_and_layout`, `test_v20_menu_modes`, `test_v21_calcrc_unit_and_segment` |
| lab mod + plan tests, **v24** | 94 passed, **9 failed**, 3 skipped | the same 5, plus **4 new pins**, listed below |
| v24 with only those 4 pins updated (`test_work/pinsadj.diff`, scratch only) | 97 passed, 6 failed | the 5 known, plus `test_code_blocks_are_thumb_code` (assertion: every code range is a `mov.w`) |
| `v24/test_v24_extra.py` | **16 passed** (+6 subtests) | none |

The 4 new pin failures:
- `test_a2_ntsc_apply_restore_exact` and `test_a2_to_a3p_switch_and_off`: `xsegs=14` → 15, because the new body
  segment is one more other-mode segment.
- `test_mode_b_qemu_r3_units_apply_restore`: `xsegs=1` → 2, for the same reason.
- `test_code_blocks_are_thumb_code`: the set of code blocks now includes `rcfit_body_15_9`.

None of these is a behaviour change in an old mode. After the update, the 6th failure is the same test's next
assertion, which assumes every code range is a Thumb-2 `mov.w`. The body uses 16-bit `movs` (T1), which
`test_v24_extra.py` decodes instead. The lab tests were left unchanged, as in v23.

**`test_v24_extra.py`** (sha256 `4d8fed754f899c5948ed1574b5a074244a6ada11644e8d4ded7ae9cee2aef011`; env
`OG_V24_MOD` = the release .mod, `OG_V23_PLAN` = `build/opengate-v23/opengate_7m3_plan.json`; output
`test_work/extra_v24.txt`):

- **V24Tables**
  - Every v23 mode (A2, A3, B, A3p, A3r, A3s, A3rL, D1, D2) has the same units, segments and pages as the v23 plan.
    The only new segment is the 18-byte body; the only new code range is the body.
  - A3rL17 = A3rL + exactly `(0x035D649A 0x0F→0x11)` and `(0x035D649C 0x09→0x0A)`, class 6. In table order they
    come after `tbb`. It has 208 units and 260 NTSC bytes, and no 0x80 bit.
  - All four byte mixes decode (capstone) to the same 7 instructions with `movs r7,#num` / `movs r1,#den`. No tbb
    case enters mid-body.
  - Arithmetic: floor(H·15/9) = the logged 0x00B795EC; floor(H·17/10) = 12272097 ≤ W; 17:9 > W.
- **V24Host**
  - A3r/A3rL/A3rL17 apply and restore are byte-exact. The store order ends `tbb, num, den`; restore begins
    `den, num, tbb`. Maps are 60/17 for each.
  - With RC fit Stock, both `tbb` and the body are skipped (205 units / 257 bytes).
  - PAL is refused.
  - Switch sequence A3rL → A3rL17 → A3rL17 → A3rL → A3r → A3rL17 → Off is exact.
  - Leftover or torn body images are refused with no store (`refused_not_stock` or `refused_mixed`), for A3rL17,
    A3rL, A3r, D1 and D2 leftovers and for the three torn/body-only byte pairs.
  - A foreign den byte on OFF is skipped, the mode stays held, and 207 units are restored.
  - A readback mismatch on the den byte rolls back the rest.
  - Adopt works.
  - Probe: `verdict24`, `rc159=0f09`/`110a`, would_adopt, refused under PAL, and lines < 199 chars.
- **V24Release** (Unicorn, real menu indices)
  - The menu text is exactly `Off | A3r rule triple | A3rL mask 246 | A3rL17 246 17:10 | Probe read-only`, followed
    by the unchanged items.
  - A3r/A3rL/A3rL17 apply and restore byte-exact, with DFE log Off and Every start. `code_units=2
    icache=unverified` appears only for A3rL17. No /dev/mem reads; one live map.
  - Probe is read-only. Out-of-range indices 5–8 and 200 → Off.

## 6. Documents

- `DESIGN.md`: the patch, the I-cache analysis and the decision.
- `QEMU_V24_RESULTS.md`: the QEMU runs.
- `SUMMARY_ES.md` and the pack's `LEEME_FASE_D.txt`: in Spanish, for the owner.
