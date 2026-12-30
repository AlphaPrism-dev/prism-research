# Open Gate 7M3 v23: build record

v23 is v22 with A3r kept as the control and three new NTSC-only modes taken from DESIGN.md: A3rL (GO) and D1/D2
(FIX). Every VERIFY.md correction is applied (B1, G1, G2, G3, D1 maps, C1, C2, C3). VERIFY had no DROP items.

| item | value |
|---|---|
| menu | `Off \| A3r rule triple \| A3rL mask 246 \| D1 A3s pace 707 \| D2 A3s FE 6888 \| Probe read-only` (6 options, at most 17 chars each) |
| menu index → mode | 0 Off, 1 A3r, 2 A3rL, 3 D1, 4 D2, 5 Probe. **Index 3 was A3s in v22 and is D1 now.** |
| table sha256 | `ef897e38dfc051af5f9a01bce5cd4ad3e7f6caac8333dc3f5697a7c0e4d659fe` (857 units, 45 segments) |
| OpenGate7M3.mod | 40596 bytes, `0e85e4b191c6e1c04f904f6bb3bcb5c57ba001f53528c24e33594bbc860ee93a` |
| camera pack | `packs/a7m3-fw404-opengate-v23/`, MLV2.TAR 1003520 bytes `845f796c...` |
| QEMU card | `~/a7m3-media/sd31-v23.img` `e3983b59...`. QEMU was **not** run in this phase. |

Scope of this phase: desk work only. There was no USB, no camera, no sudo and no QEMU start. No inputs were modified:
the v19/v21/v22 packs, the existing cards, and the v22 docs and results are untouched. No git operations were run in
the lab worktree (`git status` shows the same untracked files as before).

## 1. v22 reproducibility (done first)

- **Snapshot.** The v22 sources were copied to `v23/v22_source_snapshot/` (with `SHA256SUMS.txt`) before any edit.
  Their hashes equal v22 BUILD 4.3:

  | file | sha256 prefix |
  |---|---|
  | `.c` | `2fd68601` |
  | `og_avcam_sites.h` | `32054a20` |
  | `og_libmpr_sites.h` | `98933f3c` |
  | `build_macos.sh` | `ad611dd6` |
  | `plan.py` | `80de0bbc` |
  | mod tests | `a4cc909e` |
  | plan tests | `990044e6` |

- **Rebuild.** The v22 sources were rebuilt into `a7m3-opengate-lab/build/opengate-v22-repro/`:
  - the generator outputs are `cmp`-identical;
  - OpenGate7M3.mod is `6e0720b2...`;
  - MLV2_OPENGATE.TAR is `e5ea5475...`;
  - libJit is `af2784e2...`;
  - the manifest is `5643b7e4...`.

  **v22 rebuilds byte-identically.**

## 2. What changed

`v23/v23.diff` is the unified diff from `v22_source_snapshot` to the current lab files. It is 1935 lines, sha256
`8755165f25101d2f1046562c0a2ac4dab9afe9b080e9e9a164f7ebe199d7af83`.

| file | + / − lines |
|---|---|
| `tools/research/opengate_7m3_plan.py` | +142 / −17 |
| `mods/opengate_7m3/og_avcam_sites.h` (regenerated) | +458 / −455 |
| `mods/opengate_7m3/opengate_7m3.c` | +72 / −44 |
| `mods/opengate_7m3/build_macos.sh` (menu string) | +1 / −1 |
| `og_libmpr_sites.h`, README, hosttest, tests | unchanged |

### 2.1 Generator (`opengate_7m3_plan.py`)

**WRITER_MODES.**
- A3 and A3s lose their menu slots (menu None). A3r keeps menu 1.
- New entries:
  - A3rL: menu 2, bit `0x100`;
  - D1: menu 3, bit `0x200`;
  - D2: menu 4, bit `0x400`.
- `RCFIT_BIT_RESERVED = 0x80`. The run flag `OG_BIT_RCFIT` is never a mode bit.
- `writer_tables` asserts that the mode bits are distinct, are single bits, are below 0x10000, and are never 0x80.

**Mode field width.** The `modes` field of units and segments is now **u16**.
- `_table_blob` formats are `<IIIBBHB` (unit) and `<IIHBHHH` (segment).
- The C typedefs use `uint16_t modes`. The positional field order is unchanged.

**New `v23_modes(parsed, v22)`.** It is fail-closed: any deviation raises and stops the build.

- **A3rL = A3r + 2 D14 units.**
  - Targets: PA `0x03E16AEC` (dfe_img0 +0xB4, after the register word `0xFC0A1D14` at +0xB0) and PA `0x03E17B68`
    (dfe_img1 +0xB4, after `0xFC0A2D14`).
  - Value: `0x01440101` → `0x00F60101` (`(324-78)<<16 | 0x0101`).
  - Checks:
    - the register words and stock words match;
    - A3r and kit test 24 leave D14 untouched;
    - the image differs from A3r by exactly 4 bytes.
- **D1 = A3s + the A2 pace.** It is built as `lead_fix(rule_targets(parsed, 88, {"ntsc": 707}, triple="rule"), ...)`.
  The build asserts that it differs from A3s only in these places:
  - dfe_trs_ntsc +0x1E (706) and +0x24 (506): `0x03E19CE4` = `0x02C20DC4`, `0x03E19CEC` = `0x1FA`;
  - timing_rom/rt_ntsc word 0 (707): `0x03E21204` and `0x04200D88` = `0x2C3`;
  - the derived byte: `0x04201B6C` = `0x20`;
  - with lines 3524.
- **D2 = A3s with FE step 6888.** It is a copy of A3s with the FE step set to 6888
  (`0x03E0D9A4` = `0x03E12DA4` = `0x1AE81889`).
  - The step is changed only where A3s has 5969 and kit test 24 has 6888.
  - The build requires exactly the `fe_rec_0a`/`fe_rec_19` units (VA `0x63E0D9A4`/`0x63E12DA4`).

**Other generator changes.**
- RCFIT_MODE_CASE / ROWS / A3_RULE include the new modes; all of them use RC fit case 5 (tbb 14->33).
- `writer_blocks` gets a `v23` argument, the rules entries and the rcfit skips.
- The JSON gains a `"v23"` block.

**Deviation from DESIGN (recorded).** DESIGN says "tag sys=1" for the D14 units. They are generated with **sys 0**,
because dfe_img0/1 are BLK_COMMON blocks.
- This is safe because `ntsc_only` refuses PAL before any write: `apply mode=A3rL ... tv=50 ... st=refused_ntsc_only`
  in the host sim.
- On restore the units go back to their fnv-stock value like every other unit.

### 2.2 Mod (`opengate_7m3.c`)

- **Enum.** `OG_MODE_A3RL = 8`, `OG_MODE_D1 = 9`, `OG_MODE_D2 = 10`, `OG_N_MODES = 11`.
  `OG_MODE_BITS = (uint16_t)~OG_BIT_RCFIT`.
- **Mode masks (VERIFY B1).** Every run mask is now `uint16_t` and masked with `OG_MODE_BITS` instead of `0x7f`.
  This covers `mode_bit`/`run_bit`, `unit_on`, `seg_on`, `seg_state`, `av_rollback`, `batch_readback`, `av_write`,
  `av_verify`, `seg_classify`, `seg_has_units`, `og_restore` and `og_apply`.
- **Labels.** The lb_mode rows are 5 bytes wide and add `A3rL`, `D1` and `D2`.
- **Menu.** `menu_mode[6] = {OFF, A3R, A3RL, D1, D2, PROBE}`. Out-of-range values (6, 7, 8, 200) are treated as Off;
  this is tested.
- **Gating.** `ntsc_only`, the OG_A3_ENABLED refusal and Probe's PV_A3_DISABLED all include the new modes.
- **Probe.** The order is `{A3p, A3, A2, B, A3r, A3s, A3rL, D1, D2}` (`OG_PROBE_N = 9`). There is a third verdict line,
  `" probe verdict23 A3rL= D1= D2="`. Every Probe line is under the 199-char buffer; this is tested.

## 3. Modes (59.94 Hz, RC fit = Auto)

### 3.1 Counts

| mode | menu | bit | units | bytes | pages | batches | maps apply QEMU / camera | maps restore QEMU / camera | RC fit Stock units/bytes |
|---|---|---|---|---|---|---|---|---|---|
| A3r | 1 | 0x10 | 204 | 254 | 16 | 15 | 60 / 59 | 17 / 15 | 203 / 253 |
| A3rL | 2 | 0x100 | 206 | 258 | 16 | 15 | 60 / 59 | 17 / 15 | 205 / 257 |
| D1 | 3 | 0x200 | 203 | 230 | 17 (+0x04201000) | 15 | 60 / 59 | 17 / 15 | 202 / 229 |
| D2 | 4 | 0x400 | 199 | 221 | 16 | 14 | 58 / 57 | 16 / 14 | 198 / 220 |
| (A3s, v22 ref) | — | 0x20 | 199 | 221 | 16 | 14 | 58 / 57 | 16 / 14 | — |

The v22 modes not in the menu are unchanged: A2 208/407, A3 204/254, B 248/521, A3p 208/403 (tested against the v22
plan JSON).

**Unit diffs.**
- A3rL vs A3r: only the 2 D14 units.
- D1 vs A3s: the 5 pace units, which replace A3s's own `0x03E19CE4` unit, plus one extra segment, `0x04201B6C`.
- D2 vs A3s: only the 2 FE units, with the value swapped.

**Correction to VERIFY (maps).** VERIFY predicted "D1 maps = A3s + 1 (camera 58 / QEMU 59)". This is off by one.
- The check pass already maps page `0x04201000`, because it is an other-mode segment (A2's derived byte).
- So D1 adds one write batch plus one verify map: apply = A3s **+ 2**, restore = A3s + 1.
- The host sim equals the v22 QEMU numbers for A3r and A3s (60/58 apply, 17/16 restore).

**Camera vs QEMU maps.** The camera offsets come from the v22 camera receipts
(`recibo-*/tmp_bt__mods__opengate_7m3.log`): A3r 59/15 and A3s 57/14, against QEMU 60/17 and 58/16.
- Camera apply is QEMU − 1.
- Camera restore is QEMU − 2.
- On the camera the apply line reads `guard=40+already`.

### 3.2 Expected log lines (host sim, DFE log = Every start; QEMU should match)

```
A3r : OG_ON og_test_build rsn=1 mode=A3r  ... rcfit=auto ...
      guard=00+set dfelog@243=00+set final_rb=ok units=204 bytes=254 batches=15 tbb=14->33 maps=60 st=ok
      restore mode=A3r  mmdbg=0 dfelog@243=cleared guard=cleared units restored=204 stock=0 skipped=0 err=0 maps=17
A3rL: ... final_rb=ok units=206 bytes=258 batches=15 tbb=14->33 maps=60 st=ok
      restore mode=A3rL ... units restored=206 stock=0 skipped=0 err=0 maps=17
D1  : ... final_rb=ok units=203 bytes=230 batches=15 tbb=14->33 maps=60 st=ok
      restore mode=D1   ... units restored=203 stock=0 skipped=0 err=0 maps=17
D2  : ... final_rb=ok units=199 bytes=221 batches=14 tbb=14->33 maps=58 st=ok
      restore mode=D2   ... units restored=199 stock=0 skipped=0 err=0 maps=16
PAL : apply mode=A3rL tbl=ef897e38dfc051af route=wb mmdbg=0 oril=ok tv=50 rcfit=auto st=refused_ntsc_only
Probe (stock):
       probe verdict A3p=would_apply A3=would_apply A2=would_apply B=would_refuse(mpr_ident)
       probe verdict22 A3r=would_apply A3s=would_apply
       probe verdict23 A3rL=would_apply D1=would_apply D2=would_apply
       ... stores=0 st=probe_done nothing_written
```

The full host-sim logs are in `build_work/host_sim_logs.txt`.

### 3.3 Expected MMIO values per mode (QEMU gate; DESIGN 2.6 with VERIFY G1–G3)

All values are the ones written inside the REC window (marks.txt last `<tag> start end` line).

| register | stock | A3r (v22 QEMU) | A3s (v22 QEMU) | **A3rL** | **D1** | **D2** |
|---|---|---|---|---|---|---|
| 0xFC0A1D14 / 0xFC0A2D14 (D14 mask origin) | 0x01440101 | 0x01440101 | 0x01440101 | **0x00F60101** (writer PC 0x637AE312) | 0x01440101 | 0x01440101 |
| 0xFC0A1D20 | | 0x0E050000 | 0x0DC90000 | 0x0E050000 (unchanged) | = A3s | = A3s |
| 0xFC0A1520 (transfer period/lines) | 0x03430D6C | 0x03360E00 | 0x03430DC4 | 0x03360E00 | **0x02C20DC4** | 0x03430DC4 |
| 0xFC0A1524 (lead) | 0x27B | 0x27B | 0x27B | 0x27B | **0x1FA** | 0x27B |
| 0xF3011210 / 0xF3111210 (FE step) | 0x16BA1889 | 0x17B81889 | 0x17511889 | 0x17B81889 | 0x17511889 | **0x1AE81889** |
| p2s triple 0xFC0883B4 / 0xFC08841C / 0xFC088424 | | 0x19 / 2 / 0x13 among the window values | 4/17/23 rule | = A3r | = A3s | = A3s |

The step register 0xF3011210 also carries 0x10001FBF inside the window in every run. The p2s triple registers are
multiplexed (they also hold 0x1A/0x2E, 0x0/0x36, 0x15/0x36). The gate therefore checks "the expected value is
written in the window and the base value of a mode word is absent", not "only value".

**Allowed changed PAs per mode** (relative to its base; anything else is UNEXPECTED and stops the line):

- **A3rL** (bases A3r: `p30_A3r-20261216T194329Z-mem`, `p30_A3rB-20261216T205241Z-mem`): only 0xFC0A1D14 and
  0xFC0A2D14 (G1).
- **D1** (bases A3s: `p30_A3s-20261216T200540Z-mem`, `p30_A3sB-20261216T211405Z-mem`), G2:
  - the mod words 0xFC0A1520 and 0xFC0A1524;
  - the firmware-derived period registers:
    - 0xF3021A14 (hi ≈ 0x21 in A2);
    - the sgc1 registers 0xF3120360 / 0xF3121360 (hi 0x75D in A2). These are checked explicitly, because
      `lines/setdiff.py` skips sgc1;
    - 0xF3215AD0 (hi ≈ 0x8C in A2);
  - 0xF3021548.
- **D2** (same A3s bases), G3:
  - the FE step pair;
  - campig 0xF3003518 / 0xF3103518 (A2 lo 0x1C), 0xF300352C / 0xF310352C (A2 0x12) and 0xF3003514 / 0xF3103514;
  - 0xF30153xx;
  - 0xF3021548.
- **All modes.** Devices that `lines/setdiff.py` skips (aif, evsel, fopd, unmodelled, ccnr) are listed but never fail
  the gate. A PA whose value also differs between the two replicates of one mode (A3r/A3rB, A3s/A3sB,
  p29L_A3/p30_A3) is reported as replicate noise.

**Gate script.** These rules are implemented in **`v23/qemu_gate_v23.py`** (new; reads trace.jsonl only). It was
checked on the existing p30 captures; no new capture was made:
- `A3r` mode, new = p30_A3rB, bases = A3r + A3rB: **PASS** (0 changed PAs).
- `A3r` mode, new = p30_A3 (the v22 A3 control, different triple), bases = A3r + A3rB: **FAIL**, flagging exactly the
  three p2s triple registers (0xFC0883B4, 0xFC08841C, 0xFC088424). The gate therefore detects a one-word programming
  difference.

Command after a v23 run (use bash; zsh does not split `$N`):

```
R=~/a7m3-runs; N="--noise $R/p30_A3r-20261216T194329Z-mem,$R/p30_A3rB-20261216T205241Z-mem --noise $R/p30_A3s-20261216T200540Z-mem,$R/p30_A3sB-20261216T211405Z-mem --noise $R/p29L_A3-20261216T180125Z-mem,$R/p30_A3-20261216T202805Z-mem"
python3 qemu_gate_v23.py A3rL $R/p31_A3rL-<ts>-mem $R/p30_A3r-20261216T194329Z-mem $R/p30_A3rB-20261216T205241Z-mem $N --cache <scratch dir>
python3 qemu_gate_v23.py D1   $R/p31_D1-<ts>-mem   $R/p30_A3s-20261216T200540Z-mem $R/p30_A3sB-20261216T211405Z-mem $N --cache <scratch dir>
python3 qemu_gate_v23.py D2   $R/p31_D2-<ts>-mem   $R/p30_A3s-20261216T200540Z-mem $R/p30_A3sB-20261216T211405Z-mem $N --cache <scratch dir>
python3 qemu_gate_v23.py A3r  $R/p31_A3r-<ts>-mem  $R/p30_A3r-20261216T194329Z-mem $R/p30_A3rB-20261216T205241Z-mem $N --cache <scratch dir>
```

The window/FE/triple values of A3r, and of A3s for D1 and D2, are expected exactly as in v22 (QEMU_V22_RESULTS.md).

## 4. Artefacts and sha256 (every new file)

### 4.1 Camera pack `packs/a7m3-fw404-opengate-v23/`

| file | bytes | sha256 |
|---|---|---|
| MLV2.TAR | 1003520 | `845f796cb6f9392f62fa3d3cb397989cefb7e18ab031272a89a75746ec452b0a` |
| libJit.so | 17116 | `664b373ebbf465680715c67e796a689185a193f380bf29dd388db352a7fbc6ce` |
| manifest_opengate.json (version opengate-v23-experimental) | 2735 | `ef801ddc75a9f3836326218c008959b9e3596c5420302a5d2fd388559f622e39` |
| run_a7m3_ram_test.py (v22 runner, only the TAR/libJit pins changed) | 15568 | `1e68e3067fad9dd2b1c06b5a25ddeaa44932060b8b9424a199b8e9d70a1167af` |
| leer_logs.py (identical to v22) | 5990 | `61166659d7e1f79938fccca776ad5a8c772aab1cc76d29adcd50a123f6f3c87d` |
| SHA256SUMS (MLV2.TAR + libJit.so) | 151 | `1cd0ee6b2bae7bf97157a48a6d87e7535cf7e1f2d262cbcca9d116cf5d1b2baa` |
| LEEME_FASE_D.txt (Spanish, owner) | 7283 | `3d71108c89fa9bd4f2721dd7e73de4f4dad59939104776a56d89b4b5160aeb3a` |

Pack checks:
- The TAR has the same 13 members in the same order as v22; only OpenGate7M3.mod changed.
- The offline `verify_bundle('.')` check passed.
- The TAR grew by 10 KB. /tmp_bt is a 4096k tmpfs; the risk is low.

LEEME implements the corrected camera plan:
- C1: confirm A3rL/D1/D2 in the menu first; the mod's fail-closed apply replaces the field log check; the log is read
  by USB at the end.
- C2: A3rL records two clips.
- C3: D1 and D2 clips include 3–4 s of full-height vertical motion.
- Order: Off, A3r, A3rL, D2, D1 in one battery load.

### 4.2 Lab build `a7m3-opengate-lab/build/opengate-v23/` (gitignored)

| file | sha256 |
|---|---|
| opengate_7m3_plan.json | `9462622af10bb58cad95524b5046ea8aaf1b47997bb2ae12bda8b92e92c6ad61` |
| og_avcam_sites.h (= mods/opengate_7m3/og_avcam_sites.h) | `5a858f4c8d4d9558862bab3127eb26c2d80c3a09b3728d993ef1ff9c46835656` |
| mods/opengate_7m3/OpenGate7M3.mod (40596 bytes, code 39832) | `0e85e4b191c6e1c04f904f6bb3bcb5c57ba001f53528c24e33594bbc860ee93a` |
| mods/opengate_7m3/opengate_7m3.elf | `7b7bf9e678bf83120bcc69b61b004e5a3220d445952655fe0515afb2b5bad4e5` |
| mods/opengate_7m3/opengate_7m3.o | `0ebda6f4089a6a5e06563626d35005c68085435e1cf82ece765bccf679dc0a0d` |
| mods/opengate_7m3/pack_opengate_7m3.json | `ed35469e4024b68a787de171d4f5b09319d87c24427b6d814f6d85b9255c71a6` |
| MLV2_OPENGATE.TAR / libJit_opengate.so / manifest_opengate.json | same as 4.1 |

Build notes:
- Logs: `gen_log.txt`, `build_log.txt`, `pack_log.txt`.
- Determinism: `build/opengate-v23-repro` has an identical JSON, identical headers and an identical .mod sha.
- The kit header is `m3og_design.h` (`d6cdbae1...`).
- The commands are the same as in v22 BUILD (generator, `MOD_PY=~/.venv-a7m3/bin/python bash
  mods/opengate_7m3/build_macos.sh`, `python3 -m tools.research.build_opengate_v17_pack ... --version
  opengate-v23-experimental`).

### 4.3 v23 source (lab worktree, uncommitted)

| file | sha256 |
|---|---|
| tools/research/opengate_7m3_plan.py | `979de03374cc04c211654817eb57d7bcef1c3bdcb595949ddb70b6659f6938ec` |
| mods/opengate_7m3/opengate_7m3.c | `5b8a3b90769014527a7bf7df8976aad0d37025b850a18646049d671b1acfb590` |
| mods/opengate_7m3/og_avcam_sites.h | `5a858f4c8d4d9558862bab3127eb26c2d80c3a09b3728d993ef1ff9c46835656` |
| mods/opengate_7m3/og_libmpr_sites.h (unchanged) | `98933f3ccec1a613f8610eac9efc760670cb0d2f48a651a454a9ff5d6d2e986f` |
| mods/opengate_7m3/build_macos.sh | `68276575533ebda606e08fdc1337ce8b322f0d9d68bcc0ff3bde9c26f70ee449` |

### 4.4 QEMU card and steps

**Card `~/a7m3-media/sd31-v23.img`.**
- Card sha256: `e3983b5951f0364065216dbdef204d1552131f17813bb55a73a70143d1c9a260`.
- `sd31-v23.img.json` sha256: `36f2f7739d83ec6f45a4f6b6e7fedc02e908c49419b10eccc7b5833812dc940e`.
- Built with:

  ```
  ~/.venv-a7m3/bin/python scripts_locales/sesion-28/qemu/make_card25.py packs/a7m3-fw404-opengate-v23 \
    ~/a7m3-media/sd31-v23.img --drop MenuTouchFull.mod,MovieNR.mod --probe scripts_locales/sesion-28/qemu/probe_og.sh
  ```

| card file | sector | bytes | sha256 |
|---|---|---|---|
| LAUNCH.SH | 12448 | 5210 | `49b13b8a82a4eb8cfb7877bb327957056f7e8d7cfcf58e1fac7b1d878a04a5e2` |
| MLV2.TAR (QEMU TAR without the two dropped mods) | 12512 | 993280 | `9dd8053399fc3c13ae5eb9134e4228812aba81ed36cffe2382633ad2cab6d2cf` |
| PROBE.SH | **14496** (v22: 14432) | 2336 | `02c55e5c...` |

Card checks:
- All three files were re-read from their sectors and match.
- The TAR ends at sector 14452, before 14496.
- The launcher pin equals the card TAR.
- The card's OpenGate7M3.mod is `0e85e4b1...`.

**Steps.** `v23/steps_v23.txt` (sha256 `5081fd5125a344e256576218d99bac5087df12e4a48a1c5c87ad45532d2cd453`) is
`v22/steps_v22.txt` with only two lines changed:
- line 202: probe sector 14496 and launch sha `49b13b8a...`;
- line 208: TAR 993280 / `9dd80533...`.

### 4.5 QEMU runner `v23/runmode_v23.sh` (new; not run)

sha256 `a390423253431b50cb622c4e97d26ad5a48777857dbdac98eba686d1db24ba5f`.

**Do not use `runmode4.sh` / `runmode_v22.sh` with the v23 card.** Their Enter counts select the wrong modes: v22
index 3 (A3s) is D1 in v23.

`runmode_v23.sh` is `v22/runmode4.sh`, the runner of the p30 captures, with these changes:
- defaults `CARD=sd31-v23` and `STEPSRC=../../sesion-29/v23/steps_v23.txt`;
- KIND → Enter presses: A3r 1, A3rL 2, D1 3, D2 4, P 5;
- KIND `P` checks `st=probe_done nothing_written` and stops without REC;
- after ON, the log must contain ` mode=<KIND> ` as well as `st=ok`;
- the `dev` kind is removed.

Unchanged: the EXTRAP default (rcprobes + mem 0xFC000000-0xFC1FFFFF, 0xF3000000-0xF33FFFFF, 0xF3500000-0xF3FFFFFF),
MAXEV 150000000, WWAIT/WWAIT2/KWN, KEEP=1, and the one-QEMU wait loop (it never kills a QEMU).

`v23/offstep_v23.sh` (sha256 `2e4d4eeb7064bf02125ee723645e59d04f4db0675ee574ea79be72caa633c09a`) is a verbatim copy of
`v22/offstep_v22.sh`. It drives Mod Status OFF, has no Mode index, and reads the newest steps file.

Suggested QEMU phase (one QEMU at a time; check `pgrep -f qemu-system-ar[m]` first):

```
cd "scripts_locales/sesion-29/v23"
KEEP=1 bash runmode_v23.sh p31_A3rL-$(date -u +%Y%m%dT%H%M%SZ) A3rL   # then screenshot-check, bash offstep_v23.sh off_A3rL
KEEP=1 bash runmode_v23.sh p31_D2-...  D2
KEEP=1 bash runmode_v23.sh p31_D1-...  D1
KEEP=1 bash runmode_v23.sh p31_A3r-... A3r     # control (optional; v22 already has two A3r captures)
bash runmode_v23.sh p31_P-... P                # Probe on stock
python3 qemu_gate_v23.py <MODE> ...            # section 3.3
```

`qemu_gate_v23.py` sha256 `f016becfcb99a52e418a968862c077e38278d26706e9c77fb5c1aad4898f3da8`.

## 5. Verification done (no QEMU, no camera)

**Mirror setup.** The tests ran in a scratch mirror of the lab (tools, mods/opengate_7m3, tests, project_paths.py).
Its menu_mode is identity, so the host sim can reach every mode; it was used for host-sim runs only and never packed.
The lab worktree was only read by the test runs (`PYTHONDONTWRITEBYTECODE=1`).

**Lab mod tests (v23):** 64 passed, 2 failed. Both failures are expected v22 pins:
- `test_rcfit_auto_writes_and_restores_the_tbb_byte`: mask 0x3A → 0x73A;
- `test_packaging`: the v21 menu strings.

**Lab plan tests:** 37 passed, 3 failed, all expected pins:
- unit count 857 vs 653;
- the menu map;
- the rcfit mask 1850 vs 10.

These are the same pin categories that v22 had.

**`v23/test_v23_extra.py`:** **12/12 passed** (plus 4 subtests). sha256
`100d78bfe056a4be843f27cfa11c723ee7ffbde39638939aed310df6188f7083`. It uses the v22 `test_v22_extra.py` pattern;
environment variables `OG_V23_MOD`, `OG_V22_PLAN`.
- **V23Tables:**
  - the v22 modes are unchanged against the v22 plan JSON;
  - the new mode bits, segments and pages are correct.
- **V23Host:**
  - apply/restore is exact per mode, with maps;
  - RC fit Stock works;
  - PAL is refused;
  - the switch sequence works;
  - leftovers are refused;
  - adopt works;
  - Probe works.
- **V23Release** (Unicorn, release .mod):
  - packaging is correct;
  - menu apply/restore works: maps A3r 60, A3rL 60, D1 60, D2 58; batches 15/15/15/14;
  - Probe works, and out-of-range menu values 6/7/8/200 are handled;
  - every Probe line is under 199 chars.

`build_work/host_sim_logs.txt` sha256: `d22d798d49f6d39c70a4493628d5458e9a1d27d815c48421f14c271671fda688`.

## 6. Not done / open

- **QEMU gate.** Not run in this phase, by rule; this phase must not start QEMU. Next: runs `p31_*` with
  `runmode_v23.sh`, then `qemu_gate_v23.py`, OFF restore via `offstep_v23.sh`, and Probe.
- **Camera.** Nothing was done. The pack is not to be used before the QEMU gate passes and the owner gives the OK.
- **D14 sys tag.** It is sys 0, not DESIGN's sys 1 (section 2.1). This is safe through `ntsc_only`.
- **VERIFY's D1 maps prediction** was corrected (section 3.1).
- **Lab tests.** The pinned lab tests still carry v22 pins; they were not updated (5 known pin failures).
- **QEMU log differences.** The `maps=` values expected in QEMU (60/60/60/58, restore 17/17/17/16) are host-sim and
  Unicorn values. QEMU v22 matched the host sim for A3r and A3s.
