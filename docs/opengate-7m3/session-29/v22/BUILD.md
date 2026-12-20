# Open Gate 7M3 v22: build record

Date: 2026-12-16. This was desk work only:
- no USB, no camera and no sudo;
- no QEMU run (the card was built, not booted);
- no input file was modified.

The v22 mode set follows `lines/VERIFY.md` sections 2-4:
- **A3** is the control, exactly v21 A3;
- **A3r** is A3 with the block triple given by the stock rule;
- **A3s** is +88 rows with the stock triple.

A2, B and A3p are still in the tables and the code, but they are no longer in the menu (see 3.3).

## 1. v21 reproducibility (sanity check, done first)

Source snapshot taken before any edit: `v21_source_snapshot/` (`mods/opengate_7m3/`, `tools/research/opengate_7m3_plan.py`; hashes in `v21_source_snapshot/SHA256SUMS.txt`).

v21 build procedure, reconstructed from the lab tree:
1. Generator: `python3 -m tools.research.opengate_7m3_plan --header <kit m3og_design.h, sha256 d6cdbae1...> --fw-dev <4.04 0700_part_image/dev> --json ... --c-header ... --avcam-header ...`.
2. Mod: `MOD_PY=~/.venv-a7m3/bin/python bash mods/opengate_7m3/build_macos.sh <out>/mods/opengate_7m3`. The venv supplies the LLVM 22 clang / ld.lld of the `ziglang` wheel. Homebrew llvm@22 is not installed, and the system `python3` (3.9) has no ziglang.
3. Pack: `python3 -m tools.research.build_opengate_v17_pack --stock packs/a7m3-fw404-ram-test-pack-v7-alex --mods <out>/mods --out build/<dir> --version opengate-v21-experimental`. `LiveViewDesqueeze.mod` is the v21 binary (`a18d69f6...`).
4. Pack folder: `MLV2_OPENGATE.TAR` -> `MLV2.TAR`, `libJit_opengate.so` -> `libJit.so`, plus `manifest_opengate.json`, `leer_logs.py` and `run_a7m3_ram_test.py` (its two pins are the only difference from the v20 runner), plus `SHA256SUMS` (MLV2.TAR + libJit.so).

Result: **v21 rebuilds byte-identically.** The tar has fixed mtime 0 and root:root, so it carries no timestamps.

| artefact | rebuilt sha256 | recorded v21 |
|---|---|---|
| `og_avcam_sites.h`, `og_libmpr_sites.h`, `opengate_7m3_plan.json` | identical (`cmp`) | lab / `build/opengate-v21` |
| `OpenGate7M3.mod` (and the `.elf`) | `829b326235dd735d2d559ab1442d9d39e2412cba2e7023e40983fd17c35853c8` | same |
| `MLV2_OPENGATE.TAR` | `2c971c74705bb36461726ab568a718b739de8c96a2fee93817ae131fcd55257a` | same |
| `libJit_opengate.so` | `d2d61e3e9f8898e8ff7047698502496617306407c54dd7942fab4e75b3138978` | same |
| `manifest_opengate.json` | `3f493c9077b1726801c6131e06686f458309a550f723240ea8df849239df5851` | same |
| QEMU card `sd29-v21.img` (`make_card25.py`, same flags; scratch copy, deleted after the check) | `5ac848474bcc88799630731b8c5cf422cf163f6514c536ae00ad4e1981cb8103` | same, all three file records equal |

The reproduction output is in lab `build/opengate-v21-repro/`, a new folder, gitignored like all of `build/`.

## 2. What changed

The unified diff of v21 against v22 for all four changed source files is `v22.diff` (sha256 `4f76ee45e59c672c6e1ec741cdc2a4efd500b56cb74ec832108be9bfeb11d0da`).

| file | lines +/- | content |
|---|---|---|
| `tools/research/opengate_7m3_plan.py` | +116 / -16 | Triple rule, occupancy rule, A3r/A3s, rcfit for A3r/A3s, checks (2.1) |
| `mods/opengate_7m3/og_avcam_sites.h` | +447 / -245 | Regenerated, not hand-edited (750 -> 952 lines; units 653 -> 854, segments 45, table sha `193e4dcd72743b56`) |
| `mods/opengate_7m3/opengate_7m3.c` | +49 / -21 | Mode enum, menu map, bits, NTSC-only, A3-disabled path, Probe (2.2) |
| `mods/opengate_7m3/build_macos.sh` | +1 / -1 | Mode menu strings |

The following are unchanged:
- `og_libmpr_sites.h`, the hosttest sources and `README.md`;
- the lab tests (see 6).

### 2.1 Generator (`opengate_7m3_plan.py`)

- **`WRITER_MODES`** gains:
  - `A3r` (bit 16 = bit 4);
  - `A3s` (bit 32 = bit 5).

  `menu` now holds the v22 menu index. It is `None` for A2, B and A3p.
- **`block_triple(first)`** implements the stock rule (`0x002C = 2*floor(first/164)`, `0x002E = 21 - 0x002C`, `0x0012 = 27 - 0x002C`, column 14 has `0x0717 = 2`). **`TRIPLE_VA`** gives the column-14 bytes:
  - `0x0012` at `0x646F04E2`;
  - `0x002C` at `0x646F0662`;
  - `0x002E` at `0x646F067A`.
- **`rule_targets(..., triple="kit"|"rule")`**:
  - `"kit"` is the v21 behaviour (copy the kit's triple). A2, A3 and A3p use it unchanged.
  - `"rule"` sets the triple from the new window first row.
  - New fail-closed checks in the reglist branch:
    - the kit changes no other byte than the window and the triple;
    - stock column 14 equals `block_triple(373)`;
    - kit test 24 equals `block_triple(61)`.
- **`occupancy_period(rows)`** = `min(836, floor(0.983 x 3,003,000 / (3437 + rows)))`. `occupancy_period_check()` asserts that it reproduces every rule-built variant: +0 -> 836 (stock), +148 -> 823 (A3), +244 -> 801 (A3p), +252 -> 800 and +312 -> 787 (r3-fe-timing `variants*.py`). Any cap in [0.98275, 0.98307) gives the same periods, so 98.3 % is the rule these values follow.
- **`v22_modes()`** builds A3r and A3s and refuses (raises) unless:
  - the triple rule reproduces kit test 24 byte for byte (all blocks);
  - A3r differs from A3 in exactly the three triple bytes, with the values below;
  - A3s leaves the triple stock, has window 329/1750, FE step 5969 in every changed FE record, and transfer period / lead 836 / 635.
- **`RCFIT_MODE_CASE`** gains A3r and A3s at case 5 (15:9, byte 0x33). The CalcRC consistency check now loops over all mode bits instead of `(1, 2, 4, 8)`.
- The JSON gets `writer.a3r` / `writer.a3s` blocks (params, triple, window, FE step, occupancy constants).
- The header comment lists bits 4/5.

### 2.2 Mod (`opengate_7m3.c`)

| VERIFY section 3 item | v22 |
|---|---|
| mode enum / `OG_N_MODES` | `OG_MODE_A3R = 6`, `OG_MODE_A3S = 7`, `OG_N_MODES = 8` (v21 values 0-5 unchanged) |
| menu strings | `Off \| A3 823+148 NTSC \| A3r rule triple \| A3s +88 4K triple \| Probe read-only`. The SMNU limit is 6 options (`SMOD_SUBMENU_MAX_OPTS`), so a new `menu_mode()` maps the index: 0 Off, 1 A3, 2 A3r, 3 A3s, 4 Probe, anything else Off |
| `mode_bit()` | A2..A3p as before (`1 << (m-1)`), A3r `0x10`, A3s `0x20`. `OG_BIT_RCFIT` stays `0x80` |
| `ntsc_only()` | includes A3r and A3s (50 Hz body: `st=refused_ntsc_only`) |
| `order[]` (Probe) | `{A3p, A3, A2, B, A3r, A3s}`. `mcls[6][...]`. The verdict loop now runs over `order[]` |
| A3 enable path | `#if !OG_A3_ENABLED` refuses A3, A3r and A3s (apply and Probe `PV_A3_DISABLED`). The generator emits A3r/A3s only when the A3 rule is enabled |
| class-5 rcfit unit mask | generated: the 0x33 unit has modes `0x3A` (A3, A3p, A3r, A3s) instead of `0xA` |
| `lb_mode()` | names `A3r`, `A3s` |
| restore | unchanged: `og_restore` uses `run_bit(applied, applied_cfg[3])`, and a unit is written stock only where it holds its target |

One more fix came out of the tests. With six verdicts the Probe line exceeded the 199-character log buffer: it was truncated and lost its newline. A3r/A3s are therefore logged on a second line `probe verdict22 A3r=... A3s=...`. The first line `probe verdict ...` is exactly as in v21, with 4 modes.

## 3. Modes

### 3.1 Counts (59.94 Hz, RC fit = Auto; writer log `final_rb=ok units=N bytes=M`)

| mode | menu | bit | units | bytes | pages | tbb | units / bytes with RC fit = Stock |
|---|---|---|---|---|---|---|---|
| A3 (control) | 1 | 0x02 | **204** | **254** | 16 | 14->33 | 203 / 253 |
| **A3r** | 2 | 0x10 | **204** | **254** | 16 (same as A3) | 14->33 | 203 / 253 |
| **A3s** | 3 | 0x20 | **199** | **221** | 16 (same as A3) | 14->33 | 198 / 220 (derived: minus the CalcRC unit; not run) |
| A2 (not in menu) | - | 0x01 | 208 | 407 | 17 | 14->0e | 207 / 406 |
| B (not in menu) | - | 0x04 | 248 | 521 | 25 | - | - |
| A3p (not in menu) | - | 0x08 | 208 | 403 | 17 | 14->33 | 207 / 402 |

The A2, A3, B and A3p unit sets (PA, width, stock, target, sys, class) and their segment sets are **identical to v21**. I compared them against the v21 plan JSON, and the lab plan tests that pin the v20 digests pass.

### 3.2 A3r target words (re-derived from av-cam.bin, `sha256 e1b0f84e...`; file offset = VA - 0x635C6000)

The reglist rows are 24 bytes: a u32 descriptor pointer, then 19 column bytes. Column 14 sits at row + 4 + 14. The stock u32s were read from the file.

| unit PA (VA) | reglist row | register | stock u32 | v21 A3 target | **A3r target** | only byte changed |
|---|---|---|---|---|---|---|
| `0x046F04E0` (`0x646F04E0`) | `0x646F04D0` | 0x0012 | `0x1317AE15` | `0x131BAE15` | **`0x1319AE15`** | `0x646F04E2`: 0x17 (23) -> 0x19 (25) |
| `0x046F0660` (`0x646F0660`) | `0x646F0650` | 0x002C | `0x08040006` | `0x08000006` | **`0x08020006`** | `0x646F0662`: 0x04 -> 0x02 |
| `0x046F0678` (`0x646F0678`) | `0x646F0668` | 0x002E | `0x0D11000F` | `0x0D15000F` | **`0x0D13000F`** | `0x646F067A`: 0x11 (17) -> 0x13 (19) |

Each word holds columns 12..15. Only the column-14 byte differs between stock, v21 A3 and A3r:
- `0x1317AE15` = cols 12..15 `15 ae 17 13`;
- `0x08040006` = `06 00 04 08`;
- `0x0D11000F` = `0f 00 11 0d`.

Rule check on the file:
- stock col 14 = 4/17/23 = `block_triple(373)`;
- col 0 (first row 59) = 0/21/27;
- col 15 (665) = 8/13/19;
- col 16 (983) = 10/11/17;
- col 17 (371, `0x0717` = 6) = 4/17/22 (minus 1);
- col 18 (977) = 10/11/16.

These match VERIFY section 2. The register identities (0x0012 / 0x002C / 0x002E) are taken from VERIFY; the descriptor pointers were not decoded here. The A3r triple is the kit test 17 triple, decoded from the kit header: test 17 changes these three bytes to 25 / 2 / 19.

A3r = A3 in everything else (same 204 units, same segments, period 823, FE step 6072, window 299/1780). The geometry prediction is unchanged (sx 1.0213-1.0216, sy 0.9575-0.9577). Pre-window scan: 299 - 82 x 2 = 135.

### 3.3 A3s (+88 rows, generated cleanly, kept)

| quantity | stock | v21 A3 | **A3s** |
|---|---|---|---|
| window first / count (`0x046F13C8` / `0x046F13F8` u32) | 373 / 1706 | 299 / 1780 | **329 / 1750** (`0x99750000 -> 0x99490000`, `0x87AA0000 -> 0x87D60000`). Start + count = 2079 kept |
| sensor rows | 3412 | 3560 | **3500** |
| block triple 0x002C/0x002E/0x0012 | 4/17/23 | 0/21/27 | **4/17/23 (stock, = rule at 329; pre = 1)**. No unit at the three triple words |
| DFE / transfer lines field | 3436 | 3584 | **3524** (`0x63E19CE4`: `0x03430D6C -> 0x03430DC4`) |
| ROM / T14 timing pair (H2, V2) | 836 / 1718 | 823 / 1792 | **836 / 1762** (`0x63E21208` / `0x64200D8C` `0x6B6 -> 0x6E2`; word 0 unchanged) |
| transfer period / lead `0xFC0A1524` | 836 / 635 | 823 / 635 | **836 / 635 (both stock)** |
| FE input / crop (rec 10/25) | 3392 | 3540 | **3480** |
| FE V step | 5818 | 6072 | **5969** = round(5818 + 1070 x 88/624) |
| CalcRC tbb[0] | 0x14 | 0x33 | **0x33** |
| occupancy | 95.7 % | 98.25 % | 98.13 % |

Period rule: `floor(0.983 x 3003000 / 3525) = 837`, which is above stock, so the rule's `min(836, ...)` keeps the stock period 836. With the cap, the rule gives stock at +0 rows and still reproduces 823 and 801. The A3s timing changes are therefore lines only, with no pacing change. This also means:
- the derived byte `round(24 x 836/525)` = 38 stays stock;
- the 59.94 Hz lead 635 = 836 - 201 stays consistent without a lead fix.

Units versus A3: 199 = 204 minus
- the 3 triple units;
- the 2 timing-pair word-0 units (period).

In place of A3's units, A3s writes the lines words above.

Differences from kit test 16 (the geometry VERIFY cites):
- test 16 uses first row 329 with count **1752** (start + count 2081); its only reglist change is the window bytes (its other blocks were not compared);
- A3s keeps the repository invariant start + count = 2079, so its count is 1750.

Model estimate of the CalcRC output for A3s with 15:9 (`rcfit_predict`), not a measurement:
- input 3000.7 x 1731.6, output **2886.1 x 1731.6**;
- vertical gain +2.6 % over stock 16:9, at a 3.8 % horizontal crop;
- predicted SIFT stock->A3s about sx 1.040, sy 0.975.

15:9 is what the task specifies. It suits A3s less well than A3: 1731.6 x 15/9 < 3000.7, so 15:9 crops the width.

## 4. Artefacts and sha256

### 4.1 Camera pack `packs/a7m3-fw404-opengate-v22/` (same files as v21; no recibo/medida folders, those are camera output)

| file | bytes | sha256 |
|---|---|---|
| `MLV2.TAR` | 993280 | `e5ea547500ee87735f916db20cc8fe17d330d7df7e51f57b3b123f468524066b` |
| `libJit.so` (launcher pin = the TAR above, same-length swap) | 17116 | `af2784e21609e3fb7ae5e99d6a8d32b8618b14198c99a61ae61be117c0f2efc0` |
| `manifest_opengate.json` (version `opengate-v22-experimental`) | 2734 | `5643b7e46d70b42e03c9d313033a2a50de1f936a4de9532853b5beb2904cd96b` |
| `SHA256SUMS` (MLV2.TAR + libJit.so, as v21) | 151 | `c4e77e4beb7286195e40d39499099fba22d63e42035324c6fa3c51c72462e055` |
| `run_a7m3_ram_test.py` (v21 runner, only the two `PINNED_FILES` shas changed; sizes are unchanged) | 15567 | `7b692a7c05605dd0ea25c3604f965861675002ffeb48f8c8b004d83d18c4931e` |
| `leer_logs.py` (identical to v20/v21) | 5990 | `61166659d7e1f79938fccca776ad5a8c772aab1cc76d29adcd50a123f6f3c87d` |
| `LEEME_FASE_D.txt` (**placeholder**, to be written) | 265 | `e653b7f77cf553e356ba2b76f75af1d78d145009b18d7dff77c69d41fbbcd4bc` |

TAR members: the same 13 as v21, in the same order. Only `OpenGate7M3.mod` changed (33092 -> 36808 bytes):

| member | sha256 |
|---|---|
| `OpenGate7M3.mod` (v22) | `6e0720b21e1eb71195c6507fee6f4fe4d701fbccc6ecb8208bd919134ac5373c` |
| `LiveViewDesqueeze.mod` (= v21) | `a18d69f69e62d85e247d0141f68b070da5a7048c02ca1a3a75a0601f48a71e93` |
| the other 11 (guard, mlv2.req, core.bin, 8 mods) | = v7 stock pack / v21, see `manifest_opengate.json` |

### 4.2 Lab build `a7m3-opengate-lab/build/opengate-v22/` (gitignored)

| file | sha256 |
|---|---|
| `MLV2_OPENGATE.TAR` | `e5ea547500ee87735f916db20cc8fe17d330d7df7e51f57b3b123f468524066b` |
| `libJit_opengate.so` | `af2784e21609e3fb7ae5e99d6a8d32b8618b14198c99a61ae61be117c0f2efc0` |
| `manifest_opengate.json` | `5643b7e46d70b42e03c9d313033a2a50de1f936a4de9532853b5beb2904cd96b` |
| `opengate_7m3_plan.json` (writer table sha `193e4dcd72743b56618d76abd6bbbd065c7123e569911ca6e516bf547d82f592`) | `4e0f881ee24bd6fa5780034195b3e1a75d8b51712347ddc4bba551f9651c7c59` |
| `mods/opengate_7m3/OpenGate7M3.mod` | `6e0720b21e1eb71195c6507fee6f4fe4d701fbccc6ecb8208bd919134ac5373c` |
| `mods/opengate_7m3/opengate_7m3.elf` | `368870ed98051b007a3e495a3b19444cbb4316f5385672e22f4ba558c9cb5120` |
| `mods/opengate_7m3/opengate_7m3.o` | `5a074ce4e09255c4ed8e8b94aded62613aaa43a7bd3d528f9c50f7a78808a5b6` |

### 4.3 v22 source (lab worktree, uncommitted)

| file | sha256 |
|---|---|
| `mods/opengate_7m3/opengate_7m3.c` | `2fd686019a3841f9678c3229ec22bf4062ae9fc82162d2265975d4cf2d5bd99b` |
| `mods/opengate_7m3/og_avcam_sites.h` | `32054a20a7c72df3044ffd84390c7c87e800e85e00395df5c88e313092cd8718` |
| `mods/opengate_7m3/og_libmpr_sites.h` (unchanged) | `98933f3ccec1a613f8610eac9efc760670cb0d2f48a651a454a9ff5d6d2e986f` |
| `mods/opengate_7m3/build_macos.sh` | `ad611dd61f8cf076dd2afc5e06c38bc45c55521aba66be88310f16d90caa4eca` |
| `tools/research/opengate_7m3_plan.py` | `80de0bbc113026b012a1431120321e9ea2d79b42b45ffcf0fb23a4ebdb374309` |

### 4.4 QEMU card and steps

The card `~/a7m3-media/sd30-v22.img` was built exactly like sd29-v21:

```
~/.venv-a7m3/bin/python scripts_locales/sesion-28/qemu/make_card25.py packs/a7m3-fw404-opengate-v22 \
    ~/a7m3-media/sd30-v22.img --drop MenuTouchFull.mod,MovieNR.mod --probe scripts_locales/sesion-28/qemu/probe_og.sh
```

| item | sector | bytes | sha256 |
|---|---|---|---|
| `RAM/LAUNCH.SH` (pin = card TAR) | 12448 | 5210 | `2e3e71bd314971c50bf8811584dc43113778f6b4ca0d98ee32c4c7f6027a4132` |
| `RAM/MLV2.TAR` (pack TAR minus MenuTouchFull/MovieNR) | 12512 | 983040 | `d2d8ad7ca68a413ba2a75326e82d114347bd74f05c0e87a6738c63ecfd6d4c78` |
| `RAM/PROBE.SH` (= v21) | 14432 | 2336 | `02c55e5c4809039f5883746a94eb41629143c2328552d8db571871fe6fcea91a` |
| card image (8 GiB) | - | 8589934592 | `4e326abf5fd0bc06bddfe4fb9ef8db8d5d2a849eef8b129f65263dc56a1183b8` |
| `sd30-v22.img.json` | - | - | `5f685fffe6e73cf29563a45b3cd8d81d46d1d4c5924b1bde39915a3b6e4c1f0c` |

Card checks:
- Each sector was re-read from the image with a direct seek, and all three hashes match the JSON.
- The sectors are the same as sd29-v21: the TAR size is unchanged at 983040.
- The `set --` pin in the card's LAUNCH.SH equals the card TAR sha.
- The card TAR's `OpenGate7M3.mod` is `6e0720b2...`.

Other v22 files in this folder:
- `test_v22_extra.py`: sha256 `6c462e8920150c546c04a23759046637aa5f22aa9f978e613a7a3deb2f790659`;
- `runmode_v22.sh`: sha256 `268fb8bbc53c31531a48e60b3267b95f1cc28cf0151f081908ad369d936fa04e`.

`steps_v22.txt` is a copy of `sesion-28/qemu/steps_v21.txt` with only the LAUNCH.SH and MLV2.TAR sha256 changed (sectors 14432 / 12448 / 12512 and sizes verified as above). Its sha256 is `db2165e89bbb9d21e944ebd0d6e2cae3ec94ee9c44000b33b2f03c537df6b2ce`.

### 4.5 Runner for the QEMU runs: `runmode_v22.sh` (new)

**`lines/runmode3.sh` must not be used with the v22 card for mode runs.** It presses Enter 2 times for `A3`, which is **A3r** in the v22 menu. `runmode_v22.sh` is runmode3.sh with only two changes:
- kinds `A3` (1 press), `A3r` (2) and `A3s` (3);
- `wiz_slow.sh` / `setup4k_slow.sh` taken from `sesion-29/lines`.

`boot28og.sh` reads `$H/$STEPSRC` with H = `sesion-28/qemu`, so pass the steps file relative to that folder:

```
CARD=sd30-v22 STEPSRC=../../sesion-29/v22/steps_v22.txt WWAIT=<as p29L> WWAIT2=<as p29L> \
    bash scripts_locales/sesion-29/v22/runmode_v22.sh p30_A3r-<UTC timestamp> A3r
```

Check `ps aux | grep [q]emu-system-arm` first. The script itself also waits while any QEMU is running.

## 5. Verification done (no QEMU, no camera)

1. **Generator determinism.** A re-run reproduces the lab `og_avcam_sites.h`, `og_libmpr_sites.h` and `build/opengate-v22/opengate_7m3_plan.json` byte for byte. Rebuilding the mod and the pack a second time gives the same `.mod`, TAR and manifest.
2. **Lab plan tests** (`tests/test_opengate_7m3_plan.py`, run in the lab with the r3-fe-timing / kitfind CSVs present): 37 passed and 3 failed. The 3 failures are only the v21 pins that v22 changes on purpose:
   - unit count 653 -> 854;
   - menu indices;
   - rcfit 0x33 unit mask `0xA` -> `0x3A`.

   The tests still pass that pin the v20 digests, compare A3 to `A3_823_plus148.csv` and compare A3p / A2 to the CSVs.
3. **Lab mod tests on the v22 writer.** These ran in a scratch mirror of the lab tree. The only edit in the mirror: `menu_mode()` returns its index unchanged, so the v21 tests, which pass internal mode numbers, drive A2/B/A3p/A3 as before. Both the host simulator and the identity-menu ARM release build under Unicorn were used.

   | tree | passed | failed | skipped |
   |---|---|---|---|
   | v21 snapshot (baseline) | 103 | 0 | 3 (CSVs absent in the mirror) |
   | v22 | 98 | 5 | 3 |

   The 5 v22 failures are expected pins:
   - the 3 plan pins above;
   - `test_rcfit_auto_writes_and_restores_the_tbb_byte` (mask `0x3A`);
   - `test_packaging` (v21 menu strings).

   The Probe-line overflow (2.2) was found and fixed here.
4. **v22-specific checks** (10/10 pass; `tests/test_v22_extra.py`, copy in this folder):
   - **Host simulator, A3r and A3s:**
     - apply gives the exact expected image, with `units=204 bytes=254` / `units=199 bytes=221` and `tbb=14->33`;
     - A3r holds the three target words, and A3s leaves them stock;
     - OFF restores byte-exact stock with `restored=N err=0`;
     - RC fit Stock gives 203/253;
     - a 50 Hz body is refused (`refused_ntsc_only`);
     - the switches A3 -> A3r -> A3s -> A3 -> Off each restore, then apply;
     - cross-mode leftovers (A3r/A3, A3/A3r, A3s/A3r, A3r/A3s, A3s/A3p) are refused (`refused_not_stock nothing_written`);
     - adopt works;
     - Probe verdicts for all 6 modes are right, every log line is under 199 characters, and a held A3r gives `A3r=would_adopt`.
   - **Real v22 release `.mod` under Unicorn:**
     - the SMNU items are exactly as in the menu above;
     - no relocations and no test tag;
     - menu 1/2/3 apply A3/A3r/A3s with the counts above, a byte-exact image, one live mapping, no `/dev/mem` reads, and a byte-exact restore;
     - menu 4 = Probe (stores=0);
     - menu 5, 6, 7 and 200 map to Off.

   B reports `would_refuse(mpr_ident)` in these runs because no libmpr mapping is simulated, as in v21.

## 6. Not done / dropped / open

- **Nothing was dropped from the requested mode set.** A3s generated cleanly under the existing rules: the triple rule gives the stock triple at 329, and the occupancy rule gives the stock period 836.
- **A2, B and A3p are not selectable in v22** because of the SMNU 6-option limit. Their units and code are unchanged and still compiled, and Probe still classifies them.
- **The lab tests were not updated**, to keep the diff minimal. To make the lab suite green for v22, change the 5 pins above and the `MODE` indices (A3 = 1; A2/B/A3p only through a test hook). The scratch mirror and `test_v22_extra.py` show what is needed.
- **The mod `README.md` was not updated.** The v22 notes are in the `opengate_7m3.c` header comment and in this file.
- **No QEMU run was done.** Expected QEMU results:

  | check | A3r | A3s |
  |---|---|---|
  | apply log | `units=204 bytes=254 tbb=14->33 st=ok` | `units=199 bytes=221 tbb=14->33` |
  | `0xFC0883B4` | 0x19 | 0x17 (stock) |
  | `0xFC08841C` / `0xFC088424` | 2 / 19 (VERIFY 4, inferred addresses) | 4 / 17 (stock) |
  | window `0xFC0885FC` / `0xFC088604` | 0x2B / 0xF4 (as v21 A3) | 0x49 / 0xD6 |
  | FE | as A3 | 3480 / step 5969 |
  | transfer period | as A3 | 836 (stock) |

  - restore should log `restored=N err=0`;
  - `setdiff.py` against `p29L_A3-20261216T180125Z-mem` should show only the three p2s values for A3r.
- `LEEME_FASE_D.txt` is a placeholder.
- The v22 lab source is uncommitted, as instructed: no git commit, push, stash, reset or checkout was done.
