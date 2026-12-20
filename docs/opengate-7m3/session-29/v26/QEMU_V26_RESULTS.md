# v26 QEMU validation (R750, R739, R731, R726, R739m, T2, restores, A3rL17 control, Probe)

Date: 2026-12-19. QEMU only.
- Strictly one instance at a time (`batch_v26.sh` runs passes in sequence; `runmode_v26.sh` waits for any running
  QEMU). Every instance was started and quit by this session (the last exploration instance by QMP `quit` after
  the HMP monitor stopped answering).
- No USB, camera, sudo or git operation.
- Card `~/a7m3-media/sd32-v26.img` (`0065b7a3...`, mod `b276998d...`), steps `v26/steps_v26.txt` (`79491197...`).
  Each run used its own APFS clone. Re-checked after the last run, unchanged: `sd32-v26.img` `0065b7a3...`,
  `sd32-v25.img` `282bc15c...`, v25 pack MLV2.TAR `f17a2ad6...`, v26 pack MLV2.TAR `97a7967d...`.
- Capture as v25: rcprobes + MMIO `fc000000-fc200000`, `f3000000-f3400000`, `f3500000-f4000000`, MAXEV 150000000;
  R739 additionally RAM `0x04201aa0-0x04201b70` (derived bytes) and `0x03e4dd40-0x03e4dd80` (s92 block).
- Written pages dumped with `pmemsave` (read only) before ON / after ON / during REC / after OFF;
  `qemu_words_v26.py` checks **every writer unit of the plan inside the dumped pages** (40-42 target words per R
  rung, 8 for T2, plus every other mode's units in those pages = stock).
- Tables: `qemu/regs_p33_<run>.txt` (`qemu_regs_v26.py` = v25 logic), `qemu/words_*.txt`, `qemu/oglog_*.txt`
  (`qemu/analyze_run.sh` regenerates them from the run folders `~/a7m3-runs/<run>-mem`).

**What QEMU proves and what it does not.** No cache model, no sensor/DFE timing model, no image path. It shows that
the mod writes and restores exactly what was designed, that the firmware takes the values into its own register
programming, and that REC starts and stops. Whether the picture is clean at a period (the floor), whether the c = 0
mask origin is right, and whether the I-cache serves R750's two code bytes are camera questions.

## 0. Verdict

| check | R750 | R739 | R731 | R726 | R739m |
| --- | --- | --- | --- | --- | --- |
| menu (Full height, page 1, `pace=`) | PASS 1 | PASS 2 | PASS 3 | PASS 4 | PASS 5 |
| apply (`tbl=44d34e4115ae650a`) | `chk segs=28 stock=28`, `units=211 bytes=409 batches=16 code_units=2 icache=unverified tbb=14->33 maps=63 st=ok` | `segs=27 stock=27`, `units=209 bytes=409 batches=16 tbb=14->0e maps=63 st=ok` | same as R739 | same | same |
| written words pre / ON / REC | all stock / 42 target / 42 target | 40 / 40 | 40 / 40 | 40 / 40 | 40 / 40 |
| 0xFC0A1520 in REC | **0x02ED0F5C** (P750, 3933 lines) | **0x02E20F98** (739, 3993) | **0x02DA0FC4** (731, 4037) | **0x02D50FDC** (726, 4061) | 0x02E20F98 |
| lead 0xFC0A1524 | 0x27B | 0x27B | 0x27B | 0x27B | 0x27B |
| D14 ch0/ch1 | **0x00440101** | **0x00260101** | **0x00100101** | **0x00040101** | **0x00220101** |
| FE0 +1204 V in | 3888 (3392+496) | 3948 (+556) | 3992 (+600) | 4016 (+624) | 3948 |
| FE0/FE1 +1210 V step | 6669 | 6771 | 6847 | 6888 | 6771 |
| RC0/RC1 +18 H step | 0x102E | 0x1005 | 0x1034 | 0x104B | 0x1005 |
| FitAspect H in -> output (clmp) | 1936.35 -> 1969.89 x 1280.43 = **20:13** | 1966.08 -> 1969.89 x 1313.26 = **3:2** | 1988.58 -> 3:2 | 2000.02 -> 3:2 | 1966.08 -> 3:2 |
| sgc1 0xF3120360 hi (= 8P/3) | 2000 | 1970 | 1949 | 1936 | 1970 |
| camcore 0xF3021548 hi | 0x6666 | 0x6666 | 0x6666 | 0x6666 | 0x6666 |
| 4K 24p REC entry / REC / stop | PASS, 0 exceptions | PASS, 0 | PASS, 0 | PASS, 0 | PASS, 0 |
| restore-only run | **PASS** `units restored=211 stock=0 skipped=0 err=0 maps=18`, `st=off` | **PASS** 209 err=0 | **PASS** 209 err=0 | **PASS** 209 err=0 | **PASS** 209 err=0 |
| words after OFF | all stock (incl. body bytes, tbb 0x14, twin 836, derived 0x26) | all stock | all stock | all stock | all stock |
| exception after OFF | none | none | none | none | none |

Every value equals the generator's prediction (DESIGN.md 1, test_v26_extra.py key words). R739m differs from R739
only in D14 (0x22 vs 0x26), as designed.

**T2** (Mode index 5): applies (`segs=7 stock=7`, `units=8 bytes=14 batches=4 maps=39 st=ok`), all 8 words at target
through REC, restore-only `units restored=8 stock=0 skipped=0 err=0 maps=6`, words stock after OFF, 0 exceptions.
**But FHD 24p does not use the list it changes** (section 3): T2 is dropped from the camera protocol.

A3rL17 control and Probe: section 4.

## 1. Runs

| run | kind | REC window (trace lines) | exceptions |
| --- | --- | --- | --- |
| `p33_R739-20261219T064451Z` | R739 REC (+ RAM ranges) | 8540568-8925284 | 0 |
| `p33_R726-20261219T070356Z` | R726 REC | 8889701-9159432 | 0 |
| `p33_R750-20261219T072319Z` | R750 REC | 8899031-9269887 | 0 |
| `p33_R731-20261219T074220Z` | R731 REC | 8869495-9349036 | 0 |
| `p33_R739m-20261219T080136Z` | R739m REC | 8993820-9226522 | 0 |
| `p33_A3rL17-20261219T082106Z` | A3rL17 control REC | 8602852-9034957 | 0 |
| `p33_P-20261219T084003Z` | Probe | none | 0 |
| `p33_R750_off-20261219T085825Z` ... `p33_R739m_off-20261219T102001Z` | restore-only x5 | none | 0 |
| `p33_T2x-20261219T104057Z` | FHD menu exploration (setup only, then 24p 50M selected) | none | 0 |
| `p33_T2-20261219T105601Z` | T2 REC, XAVC S HD 24p 50M | 9129346-9573525 | 0 |
| `p33_T2_off-20261219T111533Z` | T2 restore-only | none | 0 |
| `p33_stockfhd24-20261219T113659Z` | stock FHD 24p REC (mod loaded, never ON; `stockrec_fhd24_v26.sh`) | 6042783-6513217 | 0 |
| `p33_T2s35x-20261219T115314Z` | stock FHD 24p REC with APS-C/S35 = Manual/On (manual keys, screenshots x1-x7) | 8546755-9035554 | 0 |

FHD setup path (`setupfhd24_slow.sh`): File Format stays XAVC S HD (default), Record Setting list = 60p 50M
(default), 60p 25M, 30p 50M, 30p 16M, **24p 50M** (4 down), 120p 100M. APS-C/S35: Camera 1 tab, page 1, row 6
"APS-C/Super 35mm" -> "APS-C S35 Shooting" Auto/Manual, "Shoot.: Manual" On/Off.

## 2. Line-count word audit (lead item: the a6400 32-word list)

`qemu/linefam.py STOCK MODE ROWS` lists every MMIO word written in the stock 4K24 REC window (`p29L_stock`) whose
lo or hi half, x2, or 760/95 x value falls in 3380..3540, and its value in the mode's REC window
(`qemu/linefam_{P760,A2,R726,R750}.txt`; 166 words each):

| delta | P760 (+416) | A2 (+624) | R726 (+624) | R750 (+496) |
| --- | --- | --- | --- | --- |
| +rows (lo or hi half) | all line-count words | all | 136 | 136 |
| +rows/2 (half-line words) | all | all | 20 | 20 |
| mux 0xFC0A7018 = 760 x (3426 + rows) | yes | yes | 3078000 | 2980720 |
| of0 0xFC0AD314 = 95 x (3437 + rows) - 1 | yes | yes | 385794 | 373634 |
| 0xFC0A1520 | period + lines | | P726 / 4061 | P750 / 3933 |
| unchanged | 6 | 6 | 6 | 6 |

The 6 unchanged words are `0xF3017310/7710`, `0xF3217310/7710` (0x00120D72) and `0xFC0982B0/B8` (0xFFFE0D40); they
hold the same values in the stock 4K30 crop run (2855 lines), so they are mode-independent constants, not line
counts. The a6400 list's equivalents (DrvSGC1 `0xFC0A1224` 3519 and `1244/125C`, `0xFC0A1320/1344/1354/137C/13BC`,
Ifmt `0xFC0A1420..1454`, `0xFC0A1D20..1ECC`, `0xFC0A2420..2ECC`, DFE_70 `0xFC0A7018`, port 9 `0xFC0AC32C`, of0
`0xFC0AD620/D62C/D63C/D314`) all move. **Every R rung sets the line-count family consistently** (limited to words
the firmware writes in the REC window).

R726 vs A2 (`qemu/recdiff_A2_vs_R726.txt`, summary `qemu/recdiff_A2_vs_R726_summary.txt`): every DFE / imager /
FE / RC / port / p2s-window word is identical except 0xFC0A1520 (P707 -> P726), 0xFC0A1524 (506 -> 635) and D14
(stock origin in A2 -> 0x00040101). The other differences are pace-derived sgc1 (x 726/707), buffer addresses,
event timestamps and image-processing tables. R726 is A2's camera-tested geometry with only the pace, lead and mask
origin changed.

## 3. T2 and the derived byte

**FHD 24p transfer list.** Stock FHD 24p (full frame) REC: 0xFC0A1520 = 0x038D0481 (P910, 1154 lines), lead 0x2C5,
D14 0x006A0101; with APS-C/S35 On: 0x038D045F (P910, 1120 lines), D14 0x01CE0101. Neither is the P880 / 2219-line
list (0x63E1ED74) T2 changes. T2 REC = stock FHD 24p REC in every DFE / imager / FE / RC word
(`qemu/recdiff_stockfhd24_vs_T2.txt`: only campig/aif/ccnr/LUT tables, buffer addresses, evsel timestamps and one
sgc1 flag 0xF3120038 0x101 -> 0x10101 differ). av-cam: the 1154-line list is 0x63E1C230 (record ref 0x646EF9A8,
ROM rows 18/19), the 1120-line list 0x63E1F404 (ref 0x646EFAAC, rows 21/22); the P880 list (ref 0x646EF5FC, rows
24/25) belongs to a mode not identified here. -> T2 dropped from the protocol (DESIGN.md 4); retarget data there.

**Derived byte -> hardware register? No (as far as QEMU sees).** R739 RAM trace: 0x04201B6C written 0x26 once at
boot (av-cam PC 0x63ced812), 0x22 by the mod, then read 182 times as part of word 0x04201B6C by av-cam
0x63ced4bc (with +0x60/+0x64/+0x68 of the same row). In the REC windows of P760 (0x26 -> 0x23) and A2 (0x26 -> 0x20)
no captured MMIO word changes between those values in any byte or halfword (`qemu/recdiff_P760.txt`,
`qemu/recdiff_A2.txt`). The byte is consumed by firmware code; no register carries it directly.
(`qemu/derived_s92_R739.txt`.)

**s92 block** 0x03E4DD4C..57: read only (59x per halfword, av-cam 0x63ce981e..0x63ce9832), never written after
boot -> keep stock (open item c).

## 4. A3rL17 control and Probe

**A3rL17 (v26 card) = v24/v25.** `units=208 bytes=260 batches=15 code_units=2 icache=unverified tbb=14->33 maps=61
st=ok`; REC: transfer 0x03360E00, lead 0x27B, D14 0x00F60101, FE V step 6072, FE V in 3540, RC H step 0x1046, sgc1
2194, camcore 0x4000; FitAspect 1762.42 -> 1969.89 x 1158.76 = 17:10. Words pre / ON / REC all stock / 41 target.
0 exceptions. Identical to v25 `p33_A3rL17`.

**Probe** (`qemu/oglog_p33_P.txt`): `probe tbl=44d34e4115ae650a ... prot=read`, `tbb=14 rc159=0f09`, every mode
stock, verdict lines `probe verdict23 A3rL=would_apply D1=would_apply T2=would_apply`, `probe verdict24
A3rL17=would_apply`, `probe verdict26 R750=would_apply R739=would_apply R731=would_apply`, `probe verdict26b
R726=would_apply R739m=would_apply`, `probe maps=250 stores=0 st=probe_done nothing_written`. 0 exceptions.

## 5. Not covered by QEMU (camera only)

- Whether 750 / 739 / 731 / 726 give a clean picture (the floor).
- Which c = 0 mask origin is right (R739 term 8 vs R739m term 12); bottom rows beyond the 4096-row mask at +600/+624.
- Whether the I-cache serves R750's 20:13 immediates (if not: framed 15:9, cropped top/bottom, not broken).
- QEMU used DFE log Every start (runner default); the LEEME uses Off (only `maps=` depends on it).

## 6. Documents and hashes

`LEEME_FASE_D_v26.txt` = pack `LEEME_FASE_D.txt` (byte-identical; sha256 in BUILD.md 3.1 after the final copy).
