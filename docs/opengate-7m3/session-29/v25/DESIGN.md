# opengate v25: transfer-pace floor experiment (final design)

Date: 2026-12-18. Supersedes `DESIGN_DRAFT.md` (kept unchanged as the desk input). Deviations from the draft are
listed in section 6. Build: `BUILD.md`. QEMU: `QEMU_V25_RESULTS.md`. Owner procedure: `LEEME_FASE_D_v25.txt`.

Tags: [O] observed in firmware bytes or QEMU, [HW] measured on the camera, [I] inferred, [H] hypothesis.

## 1. What v25 is

v24 plus five new modes. Everything that v24 had is unchanged:
- The **Mode** item is byte-for-byte the v24 item: `Off | A3r rule triple | A3rL mask 246 | A3rL17 246 17:10 |
  Probe read-only`. A3r was kept: the menu limit (6 options per SMNU item, `tools/native_camera/mlv2/mlv2.h`
  `SUBMENU_MAX_OPTS`) was avoided with a second item, so nothing had to be dropped.
- The units, segments and pages of every v24 mode (A2, A3, B, A3p, A3r, A3s, A3rL, D1, D2, A3rL17) are identical to
  the v24 plan (test `V25Tables.test_v24_modes_unchanged`).

New submenu item, inserted as the fourth item (after DFE log) so that it is on page 1 of the submenu:

```
page 1: < Back | Mod Status | Mode | Guard 0x40 | DFE log | Pace test
page 2:  PAL B | RC fit
Pace test   Off | P800 +252 15:9 | P780 +344 16:10 | P760 +416 11:7 | T1 4K30 P707 | T1b 4K30 P632
```

- Why page 1: QEMU (`menu_explore_v25.sh`, run `p33_menu2`, and the first P800 attempt) showed that the buttons do
  not reach page 2 of a loader submenu: down from the last row of page 1 goes to the page header and then wraps to
  "< Back"; right on the header jumps to the next menu tab (Camera 1, 1/14), not to page 2/2. The draft and the
  first v25 build had the item at the end (page 2). The owner has never changed a page-2 item on the camera either
  (every camera log has `rcfit=auto`).
- cfg bytes (one per SMNU item, in menu order): [0] Mode, [1] Guard, [2] DFE log, **[3] Pace test, [4] PAL B,
  [5] RC fit** (v24: PAL [3], RC fit [4]). The C code uses `CFG_*` index macros. PAL B and RC fit keep their
  defaults (Refuse, Auto), which are the values every load uses. The host simulator (`hosttest/og_host_sim.c`) was
  updated to write PAL / RC fit to their new bytes.

Selection rule (C `sel_mode()`):
- Pace test = Off: the Mode item decides, exactly as v24.
- Pace test != Off and Mode = Off: the pace mode.
- Both != Off: Mod Status ON logs `st=refused_two_selections nothing_written` and does nothing (no restore, no
  apply, no store). A held mode stays held; Mod Status OFF always restores whatever is held.
- `OG_CFG` and `OG_ON` log `pace=<index>`; `mode=conflict` / `selected=conflict` in the conflict case.

| mode | bit | menu | what it changes | TV system |
| --- | --- | --- | --- | --- |
| P800 | 0x1000 | Pace 1 | A3rL rule at +252 rows, period 800, lead 635, D14 0x00C20101, CalcRC tbb 0x33 (stock 15:9 body) | 59.94 only |
| P780 | 0x2000 | Pace 2 | A3rL rule at +344 rows, period 780, lead 635, D14 0x00940101, tbb 0x33 + body immediates 16:10 | 59.94 only |
| P760 | 0x4000 | Pace 3 | A3rL rule at +416 rows, period 760, lead 635, D14 0x00700101, tbb 0x33 + body immediates 11:7 | 59.94 only |
| T1 | 0x8000 | Pace 4 | stock 4K 29.97p crop drive, transfer period 800 -> 707 only | 59.94 only |
| T1b | 0x40 | Pace 5 | stock 4K 29.97p crop drive, transfer period 800 -> 632 only | 59.94 only |

Bit 7 (0x80, `OG_BIT_RCFIT`) stays reserved. After v25 every u16 mode bit is used.

## 2. P800 / P780 / P760

Built by the lab generator itself (`v25_modes()` in `tools/research/opengate_7m3_plan.py`):
`rule_targets(parsed, R, {"ntsc": P}, triple="rule")` (the A3r/A3rL rule, lead left at stock 635) + the two D14
words. Fail-closed checks (generation aborts otherwise):
- the same construction at +148 / 823 reproduces A3rL's changed bytes exactly;
- D14 origin = 324 - (R/2 + 2 x (4 - c)) with c = `block_triple(first)[0x002C]`, and c must be 2 (first row 247 /
  201 / 165, all >= 164). So the uncertain c = 0 term (draft Q7) is never used;
- occupancy period x (lines + 1 + R) under `OCC_CAP` and period < 823;
- against A3rL, the only aligned words outside A3rL's words are the derived byte `0x64201B6C` and the reglist window
  high bytes (`0x646F13E0`, `0x646F1410`), as the draft predicted (Appendix A);
- transfer period / lead read back as P-1 / 635.

| item | A3rL (control) | P800 | P780 | P760 |
| --- | --- | --- | --- | --- |
| extra rows R / window first row | 148 / 299 | 252 / 247 | 344 / 201 | 416 / 165 |
| transfer `0xFC0A1520` | 0x03360E00 | 0x031F0E68 | 0x030B0EC4 | 0x02F70F0C |
| lead `0xFC0A1524` | 635 | 635 | 635 | 635 |
| FE V step | 6072 | 6250 | 6408 | 6531 |
| D14 word (origin) | 0x00F60101 (246) | 0x00C20101 (194) | 0x00940101 (148) | 0x00700101 (112) |
| derived byte `0x64201B6C` | 0x26 (stock) | 0x25 | 0x24 | 0x23 |
| sgc1 `+0x360` hi expected | 2194 | 2133 | 2080 | 2026 |
| CalcRC | tbb 0x33, 15:9 | tbb 0x33, 15:9 | tbb 0x33, body 16:10 | tbb 0x33, body 11:7 |
| writer log `units` / `bytes` | 206 / 258 | **209 / 406** | **211 / 408** | **211 / 410** |
| code bytes (I-cache unverified) | 0 | 0 | 2 | 2 |

`units`/`bytes` are the build values (draft Q6, resolved). P780 / P760 have two more bytes than the draft's 406 / 408
because of the two body immediates (section 3).

### 2.1 Geometry (RC aspect against the real field)

Field = FitAspect input W x H (Q12 half-units). W = 3000.67 for every A3-rule mode [O QEMU]. H grows by 0.5 per extra
sensor row [O QEMU: stock 1688.4, A3s 1732.3, A3r 1762.42], so H = 1762.42 + 0.5 x (R - 148):

| mode | field H | field W/H | 15:9 case (stock 0x33) | 3:2 case (0x0E, draft) | v25 choice | result rectangle |
| --- | --- | --- | --- | --- | --- | --- |
| P800 | 1814.4 | 1.6538 | crops 0.8 % of the height | crops 9.3 % of the width | **15:9 (stock case)** | 3000.7 x 1800.4 |
| P780 | 1860.4 | 1.6129 | crops 3.3 % of the height | crops 7.0 % of the width | **16:10 body** | 2976.7 x 1860.4 (crops 0.8 % of width) |
| P760 | 1896.4 | 1.5823 | crops 5.2 % of the height | crops 5.2 % of the width | **11:7 body** | 2980.1 x 1896.4 (crops 0.7 % of width) |

- P800: 15:9 is within 1 % of the field, so the stock case is used (pure data mode, no code byte).
- P780 / P760: the field aspect differs clearly from every stock case (16:9, 4:3, 3:2, 16:6, 1:1, 15:9, 17:9), so the
  A3rL17-style immediates patch of the 15:9 case body is used with the nearest small-integer ratio that keeps the
  full height with >= 0.5 % width margin (generator check `rcbody_blocks`: 15:9 would crop the height, the new ratio
  must be wider than 3:2 and <= 99.5 % of W). The draft's 3:2 would throw away 7.0 % / 5.2 % of the width.
- Torn state (one immediate written, the other not): the writer stores num first on apply and den first on restore,
  so the only reachable mixes are 16:9 / 11:9 (and 15:10 / 15:7 never happen with that order; all four decode to the
  same instructions, test `test_body_decode_new_immediates`). 16:9 is the stock aspect; 11:9 = 1.22 is inside the
  stock FitAspect range [1:1, 16:6]. Either keeps the picture valid, only framed differently.
- Same mechanism and same unit classes as A3rL17 (class 6, `code_units=2 icache=unverified`). The v24 camera load
  showed restore takes effect with no stale I-cache (C0127 A3rL after A3rL17 OFF = exactly A3rL), but the apply side
  of the immediates on hardware is still only proven if the A3rL17 control clip shows 17:10.

Expected recorded geometry (3840 x 2160 file; % of the stills frame; stock-relative SIFT model of the draft):

| mode | height % | width % | file desqueeze (vertical stretch) |
| --- | --- | --- | --- |
| A3rL (HW) | 87.8 | 97.6 | 1.0667 |
| P800 | 89.7 | 99.6 | 1.0667 (15:9 -> 16:9) |
| P780 | 92.7 | 98.8 | 1.1111 (16:10 -> 16:9) |
| P760 | 94.5 | 98.9 | 1.1313 (11:7 -> 16:9) |

## 3. T1 / T1b: pace-only test at 4K 29.97p

Purpose: separate a per-line *rate* limit from a *period* limit. The stock 4K 30p (1.2x crop) drive moves 632-word
lines at period 800 (0.79 words/clk) [O]. T1 runs that drive at period 707, the period where D1 broke with 760-word
lines (1.075 w/clk), but here with 632-word lines: 632/707 = 0.894 w/clk, below the proven 0.923. T1b runs period
632 = exactly 1.000 w/clk (draft model M1).

| result | meaning |
| --- | --- |
| T1 clean | period 707 is fine with shorter lines: the floor is a rate limit (words/clk), not a period limit |
| T1 broken (2/3 signature) | the period itself is the limit (anything at 707 fails, whatever the line length) |
| T1b clean | 1 word/clk is achievable: model M1 is a ceiling at or above 1.0 |
| T1b broken, T1 clean | the rate limit lies in (0.894, 1.000] w/clk |

Writes (5 units, 9 bytes, all NTSC, bit 0x8000 / 0x40; `t1_blocks()`):

| PA | what | stock | T1 | T1b | source of stock |
| --- | --- | --- | --- | --- | --- |
| 0x03E1E63C | C30 transfer word (u32: period-1 hi, lines-1 lo) | 0x031F0B26 | 0x02C20B26 | 0x02770B26 | av-cam.bin, QEMU REC read-back |
| 0x03E1E644 | C30 lead (P - 201) | 0x257 (599) | 0x1FA (506) | 0x1AF (431) | av-cam.bin, QEMU REC read-back |
| 0x03E211D4 | timing ROM NTSC row 26 H2 | 0x320 (800) | 0x2C3 (707) | 0x278 (632) | av-cam.bin |
| 0x04200C98 | boot-built T14 row 26 H2 twin | 0x320 | 0x2C3 | 0x278 | QEMU (file holds 0) |
| 0x04201B0C | boot-built derived byte row 26, round(24 x H2 / 440) | 0x2C | 0x27 | 0x22 | QEMU (file holds 0) |

- The C30 transfer list `0x63E1E620` is referenced only by record `0x646EFC18` (+0x4C). The row-26 ROM pair
  (0x320, 0x593) occurs only at `0x63E211D4`. The generator re-checks both, the list layout, lines 2855 and the lead
  rule before emitting anything.
- The boot-built addresses were located in the first QEMU 4K30 pass (`p33_dev4k30`): T14 row 26 at
  `0x64200C30` (= 0x64200000 + 26 x 0x78), H2/V2 at +0x68/+0x6C = 800/1427; derived bytes at stride 0x30 (row 26
  0x2C at `0x64201B0C`, row 28 0x26 at `0x64201B6C`). Unchanged from stills to REC to after REC.
- **Confinement** (generator, fail closed): each T1 mode's units are exactly these 5 PAs, sys NTSC, bits only
  0x8040; no T1 segment shares a byte with any segment of another mode. No 4K 23.976 word is written. Lines (V2,
  0x0B26), the row-26 V2 1427, masks, FE, RC are untouched. The CalcRC tbb byte is not written by T1 (no RC unit).
- Common to every apply: Guard 0x40 (menu default On) and the optional DFE-log flag bytes are set as for every mode.
- T1 is applied in stills like every mode; it only takes effect when the camera is set to XAVC S 4K 30p.

## 4. Mod (C) changes

- Enum: P800 12, P780 13, P760 14, T1 15, T1B 16, `OG_N_MODES` 17; `lb_mode` rows "P800", "P780", "P760", "T1",
  "T1b"; `mode_bit()`; `pace_mode()`; `sel_mode()` with `OG_SEL_CONFLICT`.
- `ntsc_only()`: all five new modes. The A3-rule refusal (`OG_A3_ENABLED` = 0 builds) now covers P800/P780/P760
  through `a3_rule()`; T1 / T1b are not A3-rule modes.
- Probe: 15 passes (adds P800, P780, P760, T1, T1b); verdict lines `probe verdict25` (P modes) and
  `probe verdict25t` (T1 / T1b), every line < 199 characters. Probe stays read-only (`stores=0`).
- cfg index macros `CFG_MODE 0, CFG_GUARD 1, CFG_DFE 2, CFG_PACE 3, CFG_PAL 4, CFG_RCFIT 5`.
- `build_macos.sh`: the new `--submenu-item` as the fourth item.
- `hosttest/og_host_sim.c`: `og_sim_set_cfg` writes PAL / RC fit to bss + 8 / + 9 (cfg[4] / cfg[5]) and Pace = Off.

## 5. Open questions of DESIGN_DRAFT §8

| # | question | status |
| --- | --- | --- |
| 1 | where the floor is | camera only (QEMU does not model the hardware rate limit) |
| 2 | firmware accepts 760-800 without clamping | QEMU: **yes**. 0x1520 carries the written period in REC; sgc1 follows it (hi = 2133 x P / 800). `QEMU_V25_RESULTS.md` 3 |
| 3 | `0xF3021548` value in the taller modes | QEMU: P800 0x4000 (as A3rL); **P780 / P760 0x6666** (A2's value); stock 4K30 / T1 / T1b 0x5555. Meaning still unknown |
| 4 | clean picture above FE step 6072 | camera only |
| 5 | A3p freeze cause | camera only (P800 runs first) |
| 6 | exact `units` | resolved: 209 / 211 / 211 (bytes 406 / 408 / 410); T1 5 / 9 |
| 7 | c = 0 triple term | not needed: all v25 windows keep c = 2 (fail-closed check); stays open for > +418 rows |

## 6. Deviations from DESIGN_DRAFT and why

1. **Menu.** The draft dropped A3r and A3rL17 from a 6-option Mode item. v25 keeps the v24 Mode item intact and adds
   a "Pace test" item instead (the loader allows 8 items, 6 options each), on page 1 (section 1). This keeps A3rL17
   available as the in-load control the task asks for and does not change any v24 Mode index. PAL B and RC fit
   moved to page 2 (defaults only).
2. **RC for P780 / P760.** Draft: 3:2 (tbb 0x0E). v25: tbb 0x33 + 15:9 body immediates 16:10 / 11:7. The 3:2 case
   would crop 7.0 % / 5.2 % of the width against fields of 1.613 / 1.582; the new ratios crop < 1 %. This adds two
   code bytes per mode (the A3rL17 mechanism, I-cache maintenance not available). If the A3rL17 control shows that
   immediates do not take effect on the camera, P780 / P760 fall back to 15:9 framing (height cropped 3.3 % / 5.2 %),
   never to a broken picture. P800 keeps the draft's stock 15:9 case.
3. **Log counts.** P780 / P760 `bytes` are 408 / 410 (draft 406 / 408): the two body bytes.
4. **T1 / T1b** are new against the draft (task addition), confined to the 5 sites above.
