# SYNTHESIS: Mode C failure, the dev tbb[0] value, and the route to a full-height readout (ILCE-7M3 fw 4.04)

Inputs: `tbb0.md`, `descriptors.md`, `cbreak.md`, `fullheight.md` (this directory) and their adversarial verifications. Claims that verification refuted have been dropped or are listed as rejected. Also used: the camera receipts in `packs/a7m3-fw404-opengate-v17-probe/recibo_paso4/tmp_bt__mods__opengate_7m3.log` and the prior frame analysis in `a7m3-opengate-lab/artifacts/opengate-v17/camera/analysis/a1a3/` (clips C0022/C0023). Static analysis only. No QEMU run and no camera access in this step.
Tags: [O] observed in bytes/disassembly (or in a camera receipt/frame), [I] inferred, [3P] third-party kit. Address rule: file offset = VA - 0x635C6000, PA = VA - 0x60000000.

## 0. Executive summary

- **Mode C fails** because test 22 switches the sensor readout mode (`0x646F034A` 0x16 -> 0x18, plus `0x023C` at `0x646F0AFA`) without the rest of the mode-0x18 environment [O sites, I mechanism]. Left at 4K24 values:
  - the line timing (rec 28 `0x63E211F8` 525/2860/836/1718 vs crop 440/2730/800/1427);
  - 7 sensor registers (0x0012/0x002C/0x002E/0x0728-0x072B at `0x646F04E2/0662/067A/13CA/13E2/13FA/1412`);
  - the per-sync-mode receiver/link programs (sync +0x14/+0x1C);
  - 13 horizontal start offsets;
  - the rcv0 0x125C bit-15 flag (`0x63E1B340`).
- Camera receipts separate the failure types. Mode C gives 0 live rows (nothing ever delivered). A1 gives about 69 % live rows, then stale memory (delivered, cut short). A3 gives 100 % live rows. So the mode switch, not the vertical extension, kills Mode C. Repairing C is not worth it: it is the same FOV as the dev crop.
- **The dev tbb[0] value** (`0x635D6432` u16 0x1B14 -> 0x1B0E) is byte 0 of a Thumb-2 TBB in CalcRC (SyncRCCalc.cpp, `0x635D6230`). It switches on the aspect enum `[[ctx+8]+0x80]` and routes 16:9 to the 3:2 case [O]. FitAspect `0x63D4537A` then inscribes a 3:2 window in the unchanged 16:9 image: x 300..3540, sx 1.185, which matches hardware [I]. It is a post-readout digital crop. No table value adds rows. Never combine it with a full-height set.
- **No stock full-width, full-height movie set exists to select** [O]: the FE selector has no record above 3426 lines for sub 10/25, and the >=3900-line DFE descriptors are stills-only and single-channel. Full height must come from extending the 4K24 mode-0x16 chain vertically and coherently (the A1/A3 shape).
- **Ranked levers** (verified only):
  1. A3p: +244 rows at period 801, plus `0xFC0A1524` 635 -> 600 (`0x63E19CEC`). 98.2 % occupancy, the same as A3, which ran clean on hardware. 3412 -> 3656 rows.
  2. A2: A1 (+624 rows, period 707) + 0x1524 lead 635 -> 506. A single-variable test of whether A1's truncation came from the stale lead.
  3. A3d: 707 pace with +148 rows, to separate pace from line count.
  4. A1 at 727.
  5. Mode B on top.
- Refuted, do not use: the S1 start-only shift, composite sync records, the `0x6433AA50` debug override, and "0x68 reads 1/3 width".
- **Patch specs**: section 4 plus Appendix A (A3p, 208 rows, 422 B) and Appendix B (A2, 217 rows, 449 B). All file-resident stock bytes were checked against av-cam.bin (204/204 and 211/211 match). 3 RAM rows (T14 row 28 `0x64200D88/8C`, SGC0 derived `0x64201B6C`) are runtime-only.
- **QEMU checks before any camera test**:
  - probe PCs `0x637AE304` (list applier), `0x637AE764`/`0x637AE324` (descriptor and sync sub-object), `0x637872C4` (FE record), `0x637A4738` (SGC0), and `0x637A3F68`/`0x63CE86DA`/`0x637AB0B0` (must not fire);
  - last-writer MMIO values: `0xFC0A1520` = `0x03200E60`, `0xFC0A1524` = `0x258`, `0xFC0A1224/2224` = `0xEB3`, `0xFC0AD620` = `0x02F80E60`, `0xFC0A7018` = `0x002A8F50` (A3p);
  - SIO `0xF2405000` bursts carrying 0x0728..0x072B = FB 00 24 07.
- **Main risks**:
  - Transfer pace below 800 is unproven; the A1 cut may be a hard pace limit, which would cap the height at about 3656-3700 rows.
  - A3's FOV gain and its chroma row stripes are unmeasured.
  - The window is end-anchored (start+count = 2079/2080), so it is not a centred crop.
  - The sync mode 4K24 uses is unknown.
  - The task premise that "A1/A3 fail like C" is contradicted by the receipts.

---

## 1. Why Mode C (kit test 22) fails on hardware

### 1.1 What test 22 changed and what it left
- [O] Test 22 copies 2 of the 9 sensor registers that differ between reglist column 14 (4K24) and column 15 (the 4K30 1.185x crop mode). Table `0x646F0320`, 229 rows x 24 B, column-c byte at row+4+c:
  - mode byte `0x0001`: `0x646F034A` 0x16 -> 0x18
  - `0x023C`: `0x646F0AFA` 0x30 -> 0x6D
- [O] Test 22 leaves these 7 sensor registers at column-14 values. The column-15 byte sits at the column-14 address + 1:

  | reg | col-14 VA | col 14 | col 15 |
  |---|---|---|---|
  | 0x0012 | `0x646F04E2` | 0x17 | 0x13 |
  | 0x002C | `0x646F0662` | 0x04 | 0x08 |
  | 0x002E | `0x646F067A` | 0x11 | 0x0D |
  | 0x0728/0x0729 (window start) | `0x646F13CA/13E2` | 373 | 665 |
  | 0x072A/0x072B (window count) | `0x646F13FA/1412` | 1706 | 1415 |

  Calling these 7 "vertical" is [I]. Start+count = 2079/2080 holds in every programmed column [O], and test 22 keeps that invariant.
- [O] Timing is all column-14/record 28. Rec 28 at `0x63E211F8` = {525, 2860, 0, 836, 1718}; crop rec 26 at `0x63E211C8` = {440, 2730, 0, 800, 1427}. PAL rec 27 has VMAX 2740 at `0x63E2164C`. The runtime copies are T14 row 28 `0x64200D20` and `rt_t18[28]` `0x641FF298`; both are 0 in the image. With 72 MHz [I], the sensor in mode 0x18 gets a 7.29 us line instead of its native 6.11 us.
- [O] Sites that test 22 does **not** touch, where the crop tree differs from the 4K24 tree. All bytes were re-read by the verifiers:
  1. **Per-sync-mode FE programs.** Sync records +0x14/+0x1C differ structurally. In the stock 4K24 sub-objects `0x646EFCE4/0x646EEEAC/0x646EF4C4`, +0x14 = NULL and +0x1C = 4-register programs (`0x63E1AA20`, `0x63E18C7C`). In the crop sub-objects `0x646EF94C/0x646EF6A4/0x646EFFB4`, +0x14 = second-receiver programs `0x63E1E87C/0x63E1E9C4` and +0x1C = 70-register programs `0x63E1DE60/0x63E19920`. Verification correction: these encode a third geometry (1215x777, 1169x532; +0x14 1229x381, 1183x259), not crop geometry. They rewrite the same 0xFC0A1Cxx set as lnk0.
  2. **Horizontal start offsets** (lo halves). T22 changes only the hi halves of the same words:
     - rcv0 `0x12B0` at `0x63E1B3C8`: 74 vs 66
     - link-window `0x1350` at `0x63E1CA3C/0x63E18C58/0x63E19000/0x63E1C20C`: 64 vs 56
     - l54 `0xFC099120..` at `0x63E1B1E0/1F0/200/210`: 33 vs 25
     - lnk `0x1378` at `0x63E1ABB8/0x63E1BAE8`: 98 vs 80
     - img `0x1450` at `0x63E16A9C/0x63E17B18`: 34 vs 24

     Caveat: the crop mode's own programs use other values for some of these registers (74 at 0x12B0 in `0x63E1E87C`; 72/66 at 0x1378).
  3. **rcv0 `0x125C` lo**: crop = `0x8000|2927`, a bit-15 flag at `0x63E1B340`. T22 leaves stock [O, found by the cbreak verifier].
  4. **Sync-mode-2 link window `0x135C`**: `0x63E185B8/BA` = (37, 759) vs crop (29, 631). `0x63E18C7C` (26, 519) and `0x63E1BD00` (38, 759) also write 0x135C. Which one runs last is unknown.
  5. **Slot +92 window list**: 4 entries of 12 B. 4K24 `0x63E4DD4C` = (1520,42), (0,4), (1520,34), ... vs crop `0x63E4DD1C` = (1520,42), (128,8), (1264,26), .... The crop x-origin is 128 x 4 = 512 = (6080-5056)/2 [I]. Entries 3/4 (`0x63E4DD64..7A`) also differ. Drive row `0x63E15610` = (2,4,1516,34); T22 changes only its width.
  6. **FE records 10/26**: the width pair at +0x14/+0x1C is 3016/3016 (`0x63E0D7AC/0x63E0D7B4`) and 3008/3008 (`0x63E12BAC/0x63E12BB4`), vs crop 2512.
  7. **Size rows**: row 28 at `0x63E220A8..B4` = 12/6000/12/56 vs crop row 26 = 6/5012/6/32; PAL row 27 at `0x63E2205C..68`.

### 1.2 Most likely mechanism
- [O, camera] The three failure signatures differ:
  - **Mode C** (629 B written, readback ok): zero live rows. A static two-half diagonal pattern, identical in every frame.
  - **A1** (C0023; receipt `apply mode=A1 ... units=206 bytes=404 ... st=ok`): rows 0..1488 (left half) and 0..1511 (right half) are live and move with the camera. Below that is a stale buffer: a static bokeh pattern on the left, and on the right a wall-coloured band plus rows repeated from an earlier frame (NCC 0.93-0.96).
  - **A3** (C0022; receipt `apply mode=A3 ... units=203 bytes=253 ... st=ok`): every row live, 120/120 unique frames, no seam. Only fine horizontal chroma row stripes (V-U row rms about 2 vs 0.08 stock).
- [I, medium] In A1 the receiver locked and the frame was cut short, a delivery or deadline problem. Mode C never delivered **one** line, so the failure is upstream of any throughput limit. Vertical-only edits inside mode 0x16 (A3) work. So the poison in Mode C is the **readout-mode switch 0x16 -> 0x18 without the matching mode-0x18 environment**. That environment is:
  - (a) the line timing (440/2730/800/1427 vs the kept 525/2860/836/1718);
  - (b) the 7 untouched sensor registers in 1.1;
  - (c) the per-sync-mode receiver and link programs, start offsets and the 0x125C flag (items 1-4).

  The receiver or link never syncs to the mode-0x18 line format, the ports are never written, and the display and encoder read stale port memory at the new 5056 stride. That gives the two halves: port 5 at x 0, width 2432 and port 6 at x 2432, width 2624 [O bytes].
- [I, low] Second hypothesis, equally consistent with the bytes: the sensor itself outputs nothing usable in mode 0x18 with column-14 vertical registers and a 525-clock line. The cbreak verifier rated the two as equally supported.
- Items 5-7 (window origin, FE widths, size row) affect picture geometry, not frame delivery [I]. They are not the cause of zero live rows.
- **Decision**: do not repair Mode C. Even if it worked, it would show the same field of view as the dev patch (crop active width 5012 vs the dev patch's ~5062 sensor px) with only ~18 % more horizontal sampling, and no extra rows [I, confirmed by verifier]. A mode switch requires a coherent set (timing, 9 sensor registers, sync programs) that test 22 does not have, and that set is not open gate anyway.

## 2. What the dev's tbb[0] value selects

- [O] VA `0x635D6432` (PA `0x035D6432`) is not a data table. It is the inline byte table of a Thumb-2 switch:
  - code at `0x635D6424`: `a368` ldr r3,[r4,#8]; `d3f88030` ldr.w r3,[r3,#0x80]; `062b` cmp r3,#6; `05d8` bhi 0x635D643A; `0x635D642E` `dfe803f0` tbb [pc,r3]
  - table bytes `14 1b 0e 24 2d 33 3c 00`
  - the function is CalcRC at `0x635D6230` (strings "SyncRCCalc.cpp" `0x63F1F27D`, "CalcRC S/E")
  - its only direct caller is `0x63950F02` in RC_Updt `0x63950E8C`, taken when r5==2
- [O] Cases of the aspect enum `[[ctx+8]+0x80]`, stored as num:den at block+0x74/+0x76 and a class at block+0x24:

  | idx | num:den | case target | tbb byte |
  |---|---|---|---|
  | 0 | 16:9 | `0x635D645A` | 0x14 |
  | 1 | 4:3 | `0x635D6468` | 0x1B |
  | 2 | 3:2 | `0x635D644E` | 0x0E |
  | 3 | 16:6 | `0x635D647A` | 0x24 |
  | 4 | 1:1 | `0x635D648C` | 0x2D |
  | 5 | 15:9 | `0x635D6498` | 0x33 |
  | 6 | 17:9 | `0x635D64AA` | 0x3C |

  The default case logs FATAL (line 0x1C1) and falls through into 3:2.
- [O] u16 0x1B14 -> 0x1B0E changes only tbb[0], 0x14 -> 0x0E: aspect 16:9 now runs the 3:2 case. The worker `0x635D6AD8` passes the pair to FitAspect `0x63D4537A`. FitAspect inscribes the largest rectangle of that aspect in the RC input ({H*num/den, H} or {W, W*den/num}). ClampToSmaller `0x63D453EE` then keeps the smaller rectangle. Neither can enlarge it.
- [I, confirmed arithmetic] A 3:2 window inside 3840x2160 is 3240x2160 at x 300..3540, a 32/27 = 1.185x horizontal stretch. The hardware SIFT gave x 296..3538, sx 1.185, sy 0.9999. FE/DFE/APL and the sensor mode are untouched, which matches the unchanged QEMU probes.
- **Conclusion**: tbb[0] selects the **output aspect of the resize/crop calculator**, a post-readout digital crop of the unchanged 16:9 image. No value of this table can add rows. With sy = 1.0 on hardware, the RC input in 4K24 is exactly 16:9 [I].
  - It must **not** be combined with A1/A3/A3p. Those already squeeze the taller readout into the 16:9 intermediate in the FE, so a 3:2 RC case would crop the width again [I].
  - A second, unpatched switch on the same enum sits at `0x6394C538` (table `0x6394C53C` = `04 1d 06 09 1a 0c 0f 00`). It only lowers a clamp at param+0x5A [O]. It is irrelevant to open gate.

## 3. Ranked levers toward a coherent full-height readout (verified claims only)

Ground rules from the verified findings:
- No stock **full-width, full-height** movie configuration exists to select [O]. The FE selector `0x637872C4` returns no record taller than 3426 lines for the 4K sub-indices 10/25. The three >=3900-line DFE descriptors (`0x646EF230/0x646EF3FC/0x646F00CC`) are stills-only, single-channel ch1, with a different word format.
- So the only route is to **extend the stock 4K24 (mode 0x16, column 14) chain vertically and coherently**, keeping every horizontal quantity (the A1/A3 shape).
- The budget is the frame: 525 x 5720 = 3,003,000 clk per 23.976 frame [O, I clock]. Pace x lines must fit. Stock 836 x 3437 = 95.7 %, A3 823 x 3585 = 98.25 %.

| Rank | Lever | Status / evidence | What it tests | Confidence |
|---|---|---|---|---|
| **1** | **A3p: +244 rows at period 801, plus the 0x1524 fix** (`kitfind/A3p_801_plus244.csv` + `0x63E19CEC` 635 -> 600) | All 204 file-resident stock bytes match av-cam.bin [O]. Occupancy 801 x 3681 = 98.2 %, the same as A3, which ran clean on hardware. 801 sits at the stock minimum period (800, crop list `0x63E1E638`). Window 251/1828 keeps start+count = 2079 [O] | The largest gain inside the stock pacing envelope: 3412 -> 3656 sensor rows (+7.2 %); about 6000x3656 squeezed into 3840x2160 | medium |
| **2** | **A2 = A1 (kit test 24, +624 rows, period 707) + `0xFC0A1524` lead fix** (`round3/r3-fe-timing/A2_test24_plus1524.csv`; differs from A1 only at `0x63E19CEC` 635 -> 506 and PAL `0x63E16D8C` 635 -> 495) | All 211 file-resident stock bytes match [O]. A1 ran on hardware and was truncated at about 69 % of the frame [O camera]. The verifier found A1 left 0x1524 = 635, breaking the period-201 rule held by 6 of 7 non-PAL lists [O] | Single-variable test: was A1's truncation caused by the stale 0x1524 lead, or by the 707 pace? | low-medium |
| 3 | A3d discriminator: +148 rows at period 707 (`kitfind/A3_707_plus148_discriminator.csv`) | Stock bytes match [O]. It differs from A3 only in the 4 timing/period rows | Is a 707 pace accepted when the line count is small? If yes, A1's limit is lines or memory, not pace | medium (diagnostic) |
| 4 | A1 at a 727 fallback period (`0x63E19CE6` = 726, T14/ROM pair 727/2030, derived 33, 0x1524 = 526) | Arithmetic only [I] | Full height at 98.3 % occupancy | low |
| 5 | Mode B (kit test 25 + B-A6 `0x63E08B3C/4C`, B-A9 `0x63777784`, B-A10 `0x63E4C228/0x63E4C2C0`) on top of whichever of 1/2/4 works | Addresses confirmed [O]. B-A10 is a strip height 540 -> 576, not a 3840x2160 constant | Unsqueezed 3456x2304 recording | low-medium |
| - | Dev tbb[0] `0x635D6432` | Confirmed, crop only | Output aspect only. Never combine with 1-5 | n/a |

**Rejected or downgraded by verification (do not use):**
- S1 "window-start shift only" (`0x646F13CA/13E2` -> 61) is **refuted**: it breaks the start+count = 2079/2080 invariant.
- Composite sync records at `0x646EEF90/94/98` are **refuted**: the crop +0x1C programs would overwrite the lnk0 widths with a third geometry.
- Debug override `0x6433AA50` = 0x44 is **refuted/unverifiable**:
  - the field is writable through the ADJ page-0 byte table `0x64707558` (registered at `0x6392CAE6`);
  - on the cited 4K branch r8 is overwritten at `0x63933AEA..0x63933BA4`;
  - the value's semantics are unknown. QEMU exploration only.
- DFE-code swap `0x638E2D58` 04 -> 58 and sensor column `0x63E20300` 0x0E -> 0x01 are diagnostic only and expected to fail (low).
- "0x68 reads one third of the width" is **refuted**.

## 4. Exact patch specs and QEMU validation

Both are NTSC 4K 23.976 only. Apply in stills mode and enter 4K24 afterwards, as the existing mod does. The 3 runtime RAM rows (`0x64200D88/8C` T14 pair, `0x64201B6C` derived SGC0 +0x24 byte) are 0 in the image and must be written after the firmware builds T14. The full byte tables are in Appendix A and Appendix B.

### 4.1 Lever 1: A3p + 0x1524 fix (208 rows, 422 B)
Key rows (all stock values verified against av-cam.bin):

| VA | PA | len | stock | new | meaning |
|---|---|---|---|---|---|
| `0x646F04E2` | `0x046F04E2` | 1 | `17` | `1b` | sensor 0x0012 col14 (stills value) |
| `0x646F0662` | `0x046F0662` | 1 | `04` | `00` | sensor 0x002C coarse block start |
| `0x646F067A` | `0x046F067A` | 1 | `11` | `15` | sensor 0x002E coarse block size (sum 21 kept) |
| `0x646F13CA` | `0x046F13CA` | 1 | `75` | `fb` | 0x0728 window start lo (373 -> 251) |
| `0x646F13E2` | `0x046F13E2` | 1 | `01` | `00` | 0x0729 window start hi |
| `0x646F13FA` | `0x046F13FA` | 1 | `aa` | `24` | 0x072A window count lo (1706 -> 1828) |
| `0x646F1412` | `0x046F1412` | 1 | `06` | `07` | 0x072B window count hi |
| `0x63E19CE4` | `0x03E19CE4` | 2 | `6c0d` | `600e` | `0xFC0A1520` lines-1 3436 -> 3680 |
| `0x63E19CE6` | `0x03E19CE6` | 2 | `4303` | `2003` | `0xFC0A1520` period-1 835 -> 800 |
| `0x63E19CEC` | `0x03E19CEC` | 4 | `7b020000` | `58020000` | `0xFC0A1524` 635 -> 600 (period-201; **added here**, not in the CSV) |
| `0x63E19D5E` | `0x03E19D5E` | 2 | `6c0d` | `600e` | `0xFC0A1564` hi 3436 -> 3680 |
| `0x63E21204` | `0x03E21204` | 4 | `44030000` | `21030000` | ROM timing pair H2 836 -> 801 |
| `0x63E21208` | `0x03E21208` | 4 | `b6060000` | `30070000` | ROM timing pair V2 1718 -> 1840 (x2 = 3680) |
| `0x64200D88` | `0x04200D88` | 4 | runtime `44030000` | `21030000` | T14 row 28 H2 (RAM) |
| `0x64200D8C` | `0x04200D8C` | 4 | runtime `b6060000` | `30070000` | T14 row 28 V2 (RAM) |
| `0x64201B6C` | `0x04201B6C` | 1 | runtime `26` | `25` | SGC0 +0x24 = round(24 x 801/525) = 37 (RAM) |
| `0x63E0D79A ...` | | 2 x 65 | | | FE rec 10: heights +244 (3426 -> 3670, 3392 -> 3636, 3376 -> 3620) and step (Appendix A) |
| `0x63E12B9A ...` | | 2 x 65 | | | FE rec 26: same |
| rcv/lnk/img/of/mux/port/drv | | | | | +244 lines everywhere (Appendix A) |

**QEMU validation for lever 1** (one instance, after the current run finishes; 4K24 REC from live view as in q-dfe-1524):
- TCG probe PCs:
  - `0x637AE304`, the list applier: log r0 (list base) and each (reg, val). Expect the trs list `0x63E19CE0`, rcv0 `0x63E1B2CC`, rcv1 `0x63E1C500`, lnk0 `0x63E1AB1C`, img0/img1, of0 `0x63E17570`, mux `0x63E1BF00` to be applied with the patched values.
  - `0x637AE764` return: descriptor R must stay `0x646EEED4` (4K24).
  - `0x637AE324` return: the sync sub-object; record which sync mode 1..3 4K24 uses (open item).
  - `0x637872C4` return: must stay FE rec 10 `0x63E0D798` (sub 10) / rec 26 `0x63E12B98` (sub 25); read +0x20E (step) and the heights at the return.
  - `0x637B418C`: mode-set index n = 28, column u32 at `0x63E20300` = 0x0E.
  - `0x637A4738`: SGC0 programming. Expect H 525, V 2860, mult 2, unchanged.
  - `0x637A3F68` / `0x63CE86DA` / `0x637AB0B0`: must **not** fire in the movie path; if they do, they overwrite 0x1520/0x1524.
- MMIO (DFE window `0xFC000000-0xFC1FFFFF`): watch writes and read back after REC start and STOP. Expected final values:
  - `0xFC0A1520` = `0x03200E60`; `0xFC0A1524` = `0x00000258`; `0xFC0A1564` = `0x0E600000`
  - `0xFC0A1224` / `0xFC0A2224` = `0x00000EB3` (receiver 3763); `0xFC0A1244` / `0xFC0A2244` = `0x02FA0EB3`; `0xFC0A125C` = `0x017D0EB1`; `0xFC0A225C` = `0x02F90EB1`
  - `0xFC0A1320` = `0x03550EA5`; `0xFC0A2320` = `0x038C0EA5`; `0xFC0A1354` / `0xFC0A2354` = `0x02FB0EA5` / `0x03320EA5`
  - `0xFC0A1420` = `0x035A0E65`; `0xFC0A2420` = `0x03910E65`
  - `0xFC0AD620` = `0x02F80E60`; `0xFC0AD63C` = `0x3FFE0E56`; `0xFC0AD314` = `0x000555FE`
  - `0xFC0A7018` = `0x002A8F50` (760 x 3670)
  - SGC0 `0xFC0A1120`: identical to the stock baseline run (H/V/mult are not patched; SGC0 block `0x64326DC4` +0x38/+0x3C/+0x18 = 525/2860/2, and +0x98/+0x9C must read 801/1840)
  - The second transfer bank `0xFC0A2500` stayed 0 in earlier runs; any write there is new behaviour.
- SIO `0xF2405000` (sensor serial): log every write burst while the column-14 register list is sent. The payload must carry reg 0x0728 = 0xFB, 0x0729 = 0x00, 0x072A = 0x24, 0x072B = 0x07, 0x002C = 0x00, 0x002E = 0x15, 0x0012 = 0x1B, with 0x0001 = 0x16 unchanged. (The SIO framing is not decoded in these reports; diff against a stock run rather than decoding absolutely. The earlier run24B only showed values reaching the P2S bank.)
- Pass criterion in QEMU: every value above is the last writer, no `[DFE] Start Error` and no new `0x8208` errors relative to the stock baseline. QEMU's DFE model is store-and-return: this proves the programming is coherent, not that the hardware accepts it.
- Camera check afterwards (only with the user's go-ahead): a clip must show all rows live (as A3 did), and SIFT against a stock clip of the same scene must give sy about 0.933 (3412/3656) with sx = 1.0.

### 4.2 Lever 2: A2 (A1 + 0x1524 lead fix; 217 rows, 449 B)
Identical to A1 except for two rows. A1 itself already ran on hardware (receipt `units=206 bytes=404 st=ok`; the NTSC subset):

| VA | PA | len | stock | A1 | A2 | meaning |
|---|---|---|---|---|---|---|
| `0x63E19CEC` | `0x03E19CEC` | 4 | `7b020000` | unchanged | `fa010000` | `0xFC0A1524` 635 -> 506 (707-201) |
| `0x63E16D8C` | `0x03E16D8C` | 4 | `7b020000` | unchanged | `ef010000` | PAL `0xFC0A1524` 635 -> 495 (not needed for 23.976) |

Other key A1/A2 rows:

| VA | PA | len | stock | new | meaning |
|---|---|---|---|---|---|
| `0x646F04E2` | `0x046F04E2` | 1 | `17` | `1b` | sensor 0x0012 |
| `0x646F0662` | `0x046F0662` | 1 | `04` | `00` | sensor 0x002C |
| `0x646F067A` | `0x046F067A` | 1 | `11` | `15` | sensor 0x002E |
| `0x646F13CA` | `0x046F13CA` | 1 | `75` | `3d` | window start 373 -> 61 |
| `0x646F13E2` | `0x046F13E2` | 1 | `01` | `00` | |
| `0x646F13FA` | `0x046F13FA` | 1 | `aa` | `e2` | window count 1706 -> 2018 |
| `0x646F1412` | `0x046F1412` | 1 | `06` | `07` | |
| `0x63E19CE4` | `0x03E19CE4` | 2 | `6c0d` | `dc0f` | lines-1 3436 -> 4060 |
| `0x63E19CE6` | `0x03E19CE6` | 2 | `4303` | `c202` | period-1 835 -> 706 |
| `0x63E21204/08` | `0x03E21204/08` | 4+4 | `44030000` `b6060000` | `c3020000` `ee070000` | ROM pair 707/2030 |
| `0x64200D88/8C` | `0x04200D88/8C` | 4+4 | runtime | `c3020000` `ee070000` | T14 row 28 (RAM) |
| `0x64201B6C` | `0x04201B6C` | 1 | runtime `26` | `20` | SGC0 +0x24 = 32 (RAM) |

QEMU validation for lever 2 uses the same PCs as 4.1. Expected MMIO: `0xFC0A1520` = `0x02C20FDC`, `0xFC0A1524` = `0x000001FA`, receivers `0xFC0A1224/2224` = `0x0000102F` (4143), `0xFC0A7018` = 760 x 4050 = `0x002EF770` [O, list value after patch]. The earlier QEMU test-24 run already showed `0x1520` = `0x02C20FDC` with `0x1524` = `0x27B` [O, analysis doc q-dfe-1524]. This run only has to show `0x1FA` as the last writer.
Camera interpretation (go-ahead required):
- If all rows are live, the stale lead was A1's bug. Then add Mode B.
- If the cut moves, the pace is involved; run lever 3 (A3d) to separate pace from line count.
- If the cut is identical to C0023 (rows about 1489/1511), 0x1524 is not the cause.

## 5. Open risks

1. **Pacing below 800 is unproven on hardware** [I]. A1 at 707 truncated at about 69 % of the frame (0x1524 also stale). No stock list runs below 800. Full height at 23.976 needs 739 or less (100 % occupancy) or 727 (98.3 %). If the pace limit is real, the ceiling at stock pace is about 3656-3700 sensor rows (A3p), not 4000.
2. **A3's FOV gain is not measured.** C0022 proves frames are delivered and live. A same-scene SIFT against stock (expected sy 0.958 = 3412/3560) has not been done. The fine chroma row stripes in A3 (V-U rms ~2 vs 0.08) are unexplained and may be a vertical-phase or FE step artefact. A3p will likely show them too.
3. **Sensor window semantics** [I]. The start+count = 2079/2080 end-anchoring means the window may not be a centred crop. The extra rows may come from one sensor edge only, and vertical centring may live in the FE offsets.
4. **Which writer wins for 0x1520/0x1524 on real hardware.** QEMU showed the list as the last writer in the movie path. `TrsSgcStart` (`0x637A3F68`) can overwrite them in the stills exposure-read stage. Hardware latching is unobserved.
5. **Sync mode used by 4K24 is unknown** (`0x637AE324`). If 4K24 uses sync mode 2 or 3, the +0x1C programs (`0x63E18C7C` writes `0x135C` = (26,519); `0x63E1BD00` = (38,759)) run after the main lists and may override link windows that A1/A3/A3p raise. The +0x1C lists carry no line counts that were patched. Verify with the `0x637AE324` probe.
6. **Memory**: A1's 6080 x 4061 port is 93,664 B larger than the stills FF port, inside the kit's 24 MiB block [3P] with 474,944 B margin. A3p (6080 x 3681) is smaller. DmmConfig `0x2D9` extents were not re-traced.
7. **Mode C** stays unexplained between "receiver never syncs" and "sensor outputs nothing". Neither is needed for open gate. Do not reuse its mode-0x18 bytes in any full-height set.
8. **Task-premise conflict**: the task states A1/A3 "are expected to fail the same way" as C. The camera receipts and the C0022/C0023 analysis contradict this. A3 delivered complete live frames and A1 delivered partial live frames. This synthesis is built on the receipts.
9. The RC aspect class (block+0x24) consumers were not traced. Keep tbb[0] stock in every full-height test.

Scratch scripts: `scratch/synth/chk.py` (CSV stock-byte check against av-cam.bin), `scratch/synth/regs.py` (register/value expectations), `scratch/synth/appx.py` (appendix generator).


## Appendix A: Lever 1 full byte list (A3p_801_plus244.csv, sha256 prefix 85c4a2bd04445449, + added row 0x63E19CEC)

Patch only after the firmware has built T14 (RAM rows). Stock bytes verified against av-cam.bin for every non-RAM row.

| # | block | VA | PA | len | stock (LE hex) | new (LE hex) | stock -> new (dec) | note |
|---|---|---|---|---|---|---|---|---|
| 1 | fe_rec_0a | `0x63e0d79a` | `0x03e0d79a` | 2 | `620d` | `560e` | 3426 -> 3670 |  |
| 2 | fe_rec_0a | `0x63e0d7a2` | `0x03e0d7a2` | 2 | `400d` | `340e` | 3392 -> 3636 |  |
| 3 | fe_rec_0a | `0x63e0d7aa` | `0x03e0d7aa` | 2 | `300d` | `240e` | 3376 -> 3620 |  |
| 4 | fe_rec_0a | `0x63e0d7ae` | `0x03e0d7ae` | 2 | `400d` | `340e` | 3392 -> 3636 |  |
| 5 | fe_rec_0a | `0x63e0d7b6` | `0x03e0d7b6` | 2 | `400d` | `340e` | 3392 -> 3636 |  |
| 6 | fe_rec_0a | `0x63e0d7be` | `0x03e0d7be` | 2 | `300d` | `240e` | 3376 -> 3620 |  |
| 7 | fe_rec_0a | `0x63e0d7c2` | `0x03e0d7c2` | 2 | `400d` | `340e` | 3392 -> 3636 |  |
| 8 | fe_rec_0a | `0x63e0d7ca` | `0x03e0d7ca` | 2 | `400d` | `340e` | 3392 -> 3636 |  |
| 9 | fe_rec_0a | `0x63e0d7d2` | `0x03e0d7d2` | 2 | `300d` | `240e` | 3376 -> 3620 |  |
| 10 | fe_rec_0a | `0x63e0d7d6` | `0x03e0d7d6` | 2 | `400d` | `340e` | 3392 -> 3636 |  |
| 11 | fe_rec_0a | `0x63e0d7de` | `0x03e0d7de` | 2 | `400d` | `340e` | 3392 -> 3636 |  |
| 12 | fe_rec_0a | `0x63e0d7e6` | `0x03e0d7e6` | 2 | `300d` | `240e` | 3376 -> 3620 |  |
| 13 | fe_rec_0a | `0x63e0d81a` | `0x03e0d81a` | 2 | `400d` | `340e` | 3392 -> 3636 |  |
| 14 | fe_rec_0a | `0x63e0d822` | `0x03e0d822` | 2 | `400d` | `340e` | 3392 -> 3636 |  |
| 15 | fe_rec_0a | `0x63e0d82a` | `0x03e0d82a` | 2 | `300d` | `240e` | 3376 -> 3620 |  |
| 16 | fe_rec_0a | `0x63e0d842` | `0x03e0d842` | 2 | `400d` | `340e` | 3392 -> 3636 |  |
| 17 | fe_rec_0a | `0x63e0d84a` | `0x03e0d84a` | 2 | `400d` | `340e` | 3392 -> 3636 |  |
| 18 | fe_rec_0a | `0x63e0d852` | `0x03e0d852` | 2 | `300d` | `240e` | 3376 -> 3620 |  |
| 19 | fe_rec_0a | `0x63e0d856` | `0x03e0d856` | 2 | `400d` | `340e` | 3392 -> 3636 |  |
| 20 | fe_rec_0a | `0x63e0d85e` | `0x03e0d85e` | 2 | `400d` | `340e` | 3392 -> 3636 |  |
| 21 | fe_rec_0a | `0x63e0d866` | `0x03e0d866` | 2 | `300d` | `240e` | 3376 -> 3620 |  |
| 22 | fe_rec_0a | `0x63e0d8a0` | `0x03e0d8a0` | 2 | `620d` | `560e` | 3426 -> 3670 |  |
| 23 | fe_rec_0a | `0x63e0d8ac` | `0x03e0d8ac` | 2 | `610d` | `550e` | 3425 -> 3669 |  |
| 24 | fe_rec_0a | `0x63e0d8b4` | `0x03e0d8b4` | 2 | `610d` | `550e` | 3425 -> 3669 |  |
| 25 | fe_rec_0a | `0x63e0d8dc` | `0x03e0d8dc` | 2 | `620d` | `560e` | 3426 -> 3670 |  |
| 26 | fe_rec_0a | `0x63e0d8e4` | `0x03e0d8e4` | 2 | `610d` | `550e` | 3425 -> 3669 |  |
| 27 | fe_rec_0a | `0x63e0d8ec` | `0x03e0d8ec` | 2 | `610d` | `550e` | 3425 -> 3669 |  |
| 28 | fe_rec_0a | `0x63e0d8f4` | `0x03e0d8f4` | 2 | `610d` | `550e` | 3425 -> 3669 |  |
| 29 | fe_rec_0a | `0x63e0d8f8` | `0x03e0d8f8` | 2 | `620d` | `560e` | 3426 -> 3670 |  |
| 30 | fe_rec_0a | `0x63e0d928` | `0x03e0d928` | 2 | `650d` | `590e` | 3429 -> 3673 |  |
| 31 | fe_rec_0a | `0x63e0d930` | `0x03e0d930` | 2 | `610d` | `550e` | 3425 -> 3669 |  |
| 32 | fe_rec_0a | `0x63e0d938` | `0x03e0d938` | 2 | `610d` | `550e` | 3425 -> 3669 |  |
| 33 | fe_rec_0a | `0x63e0d940` | `0x03e0d940` | 2 | `610d` | `550e` | 3425 -> 3669 |  |
| 34 | fe_rec_0a | `0x63e0d948` | `0x03e0d948` | 2 | `610d` | `550e` | 3425 -> 3669 |  |
| 35 | fe_rec_0a | `0x63e0d950` | `0x03e0d950` | 2 | `610d` | `550e` | 3425 -> 3669 |  |
| 36 | fe_rec_0a | `0x63e0d954` | `0x03e0d954` | 2 | `630d` | `570e` | 3427 -> 3671 |  |
| 37 | fe_rec_0a | `0x63e0d958` | `0x03e0d958` | 2 | `650d` | `590e` | 3429 -> 3673 |  |
| 38 | fe_rec_0a | `0x63e0d95c` | `0x03e0d95c` | 2 | `650d` | `590e` | 3429 -> 3673 |  |
| 39 | fe_rec_0a | `0x63e0d964` | `0x03e0d964` | 2 | `610d` | `550e` | 3425 -> 3669 |  |
| 40 | fe_rec_0a | `0x63e0d96c` | `0x03e0d96c` | 2 | `650d` | `590e` | 3429 -> 3673 |  |
| 41 | fe_rec_0a | `0x63e0d97c` | `0x03e0d97c` | 2 | `af06` | `2907` | 1711 -> 1833 |  |
| 42 | fe_rec_0a | `0x63e0d984` | `0x03e0d984` | 2 | `9f06` | `1907` | 1695 -> 1817 |  |
| 43 | fe_rec_0a | `0x63e0d99a` | `0x03e0d99a` | 2 | `400d` | `340e` | 3392 -> 3636 |  |
| 44 | fe_rec_0a | `0x63e0d99e` | `0x03e0d99e` | 2 | `400d` | `340e` | 3392 -> 3636 |  |
| 45 | fe_rec_0a | `0x63e0d9a6` | `0x03e0d9a6` | 2 | `ba16` | `5c18` | 5818 -> 6236 |  |
| 46 | fe_rec_0a | `0x63e0d9b0` | `0x03e0d9b0` | 2 | `4f0d` | `430e` | 3407 -> 3651 |  |
| 47 | fe_rec_0a | `0x63e0d9b8` | `0x03e0d9b8` | 2 | `3f0d` | `330e` | 3391 -> 3635 |  |
| 48 | fe_rec_0a | `0x63e0d9c0` | `0x03e0d9c0` | 2 | `3f0d` | `330e` | 3391 -> 3635 |  |
| 49 | fe_rec_0a | `0x63e0d9c4` | `0x03e0d9c4` | 2 | `4f0d` | `430e` | 3407 -> 3651 |  |
| 50 | fe_rec_0a | `0x63e0d9c8` | `0x03e0d9c8` | 2 | `490d` | `3d0e` | 3401 -> 3645 |  |
| 51 | fe_rec_0a | `0x63e0d9da` | `0x03e0d9da` | 2 | `400d` | `340e` | 3392 -> 3636 |  |
| 52 | fe_rec_0a | `0x63e0d9e8` | `0x03e0d9e8` | 2 | `5003` | `8d03` | 848 -> 909 |  |
| 53 | fe_rec_0a | `0x63e0d9ec` | `0x03e0d9ec` | 2 | `5003` | `8d03` | 848 -> 909 |  |
| 54 | fe_rec_0a | `0x63e0db50` | `0x03e0db50` | 2 | `460d` | `3a0e` | 3398 -> 3642 |  |
| 55 | fe_rec_0a | `0x63e0db58` | `0x03e0db58` | 2 | `3f0d` | `330e` | 3391 -> 3635 |  |
| 56 | fe_rec_0a | `0x63e0db60` | `0x03e0db60` | 2 | `3f0d` | `330e` | 3391 -> 3635 |  |
| 57 | fe_rec_0a | `0x63e0db64` | `0x03e0db64` | 2 | `420d` | `360e` | 3394 -> 3638 |  |
| 58 | fe_rec_0a | `0x63e0db7e` | `0x03e0db7e` | 2 | `400d` | `340e` | 3392 -> 3636 |  |
| 59 | fe_rec_0a | `0x63e0db8c` | `0x03e0db8c` | 2 | `460d` | `3a0e` | 3398 -> 3642 |  |
| 60 | fe_rec_0a | `0x63e0db94` | `0x03e0db94` | 2 | `3f0d` | `330e` | 3391 -> 3635 |  |
| 61 | fe_rec_0a | `0x63e0db9c` | `0x03e0db9c` | 2 | `3f0d` | `330e` | 3391 -> 3635 |  |
| 62 | fe_rec_0a | `0x63e0dba0` | `0x03e0dba0` | 2 | `400d` | `340e` | 3392 -> 3636 |  |
| 63 | fe_rec_0a | `0x63e0dba4` | `0x03e0dba4` | 2 | `420d` | `360e` | 3394 -> 3638 |  |
| 64 | fe_rec_0a | `0x63e0dbbe` | `0x03e0dbbe` | 2 | `3f0d` | `330e` | 3391 -> 3635 |  |
| 65 | fe_rec_0a | `0x63e0dbca` | `0x03e0dbca` | 2 | `3f0d` | `330e` | 3391 -> 3635 |  |
| 66 | fe_rec_19 | `0x63e12b9a` | `0x03e12b9a` | 2 | `620d` | `560e` | 3426 -> 3670 |  |
| 67 | fe_rec_19 | `0x63e12ba2` | `0x03e12ba2` | 2 | `400d` | `340e` | 3392 -> 3636 |  |
| 68 | fe_rec_19 | `0x63e12baa` | `0x03e12baa` | 2 | `300d` | `240e` | 3376 -> 3620 |  |
| 69 | fe_rec_19 | `0x63e12bae` | `0x03e12bae` | 2 | `400d` | `340e` | 3392 -> 3636 |  |
| 70 | fe_rec_19 | `0x63e12bb6` | `0x03e12bb6` | 2 | `400d` | `340e` | 3392 -> 3636 |  |
| 71 | fe_rec_19 | `0x63e12bbe` | `0x03e12bbe` | 2 | `300d` | `240e` | 3376 -> 3620 |  |
| 72 | fe_rec_19 | `0x63e12bc2` | `0x03e12bc2` | 2 | `400d` | `340e` | 3392 -> 3636 |  |
| 73 | fe_rec_19 | `0x63e12bca` | `0x03e12bca` | 2 | `400d` | `340e` | 3392 -> 3636 |  |
| 74 | fe_rec_19 | `0x63e12bd2` | `0x03e12bd2` | 2 | `300d` | `240e` | 3376 -> 3620 |  |
| 75 | fe_rec_19 | `0x63e12bd6` | `0x03e12bd6` | 2 | `400d` | `340e` | 3392 -> 3636 |  |
| 76 | fe_rec_19 | `0x63e12bde` | `0x03e12bde` | 2 | `400d` | `340e` | 3392 -> 3636 |  |
| 77 | fe_rec_19 | `0x63e12be6` | `0x03e12be6` | 2 | `300d` | `240e` | 3376 -> 3620 |  |
| 78 | fe_rec_19 | `0x63e12c1a` | `0x03e12c1a` | 2 | `400d` | `340e` | 3392 -> 3636 |  |
| 79 | fe_rec_19 | `0x63e12c22` | `0x03e12c22` | 2 | `400d` | `340e` | 3392 -> 3636 |  |
| 80 | fe_rec_19 | `0x63e12c2a` | `0x03e12c2a` | 2 | `300d` | `240e` | 3376 -> 3620 |  |
| 81 | fe_rec_19 | `0x63e12c42` | `0x03e12c42` | 2 | `400d` | `340e` | 3392 -> 3636 |  |
| 82 | fe_rec_19 | `0x63e12c4a` | `0x03e12c4a` | 2 | `400d` | `340e` | 3392 -> 3636 |  |
| 83 | fe_rec_19 | `0x63e12c52` | `0x03e12c52` | 2 | `300d` | `240e` | 3376 -> 3620 |  |
| 84 | fe_rec_19 | `0x63e12c56` | `0x03e12c56` | 2 | `400d` | `340e` | 3392 -> 3636 |  |
| 85 | fe_rec_19 | `0x63e12c5e` | `0x03e12c5e` | 2 | `400d` | `340e` | 3392 -> 3636 |  |
| 86 | fe_rec_19 | `0x63e12c66` | `0x03e12c66` | 2 | `300d` | `240e` | 3376 -> 3620 |  |
| 87 | fe_rec_19 | `0x63e12ca0` | `0x03e12ca0` | 2 | `620d` | `560e` | 3426 -> 3670 |  |
| 88 | fe_rec_19 | `0x63e12cac` | `0x03e12cac` | 2 | `610d` | `550e` | 3425 -> 3669 |  |
| 89 | fe_rec_19 | `0x63e12cb4` | `0x03e12cb4` | 2 | `610d` | `550e` | 3425 -> 3669 |  |
| 90 | fe_rec_19 | `0x63e12cdc` | `0x03e12cdc` | 2 | `620d` | `560e` | 3426 -> 3670 |  |
| 91 | fe_rec_19 | `0x63e12ce4` | `0x03e12ce4` | 2 | `610d` | `550e` | 3425 -> 3669 |  |
| 92 | fe_rec_19 | `0x63e12cec` | `0x03e12cec` | 2 | `610d` | `550e` | 3425 -> 3669 |  |
| 93 | fe_rec_19 | `0x63e12cf4` | `0x03e12cf4` | 2 | `610d` | `550e` | 3425 -> 3669 |  |
| 94 | fe_rec_19 | `0x63e12cf8` | `0x03e12cf8` | 2 | `620d` | `560e` | 3426 -> 3670 |  |
| 95 | fe_rec_19 | `0x63e12d28` | `0x03e12d28` | 2 | `650d` | `590e` | 3429 -> 3673 |  |
| 96 | fe_rec_19 | `0x63e12d30` | `0x03e12d30` | 2 | `610d` | `550e` | 3425 -> 3669 |  |
| 97 | fe_rec_19 | `0x63e12d38` | `0x03e12d38` | 2 | `610d` | `550e` | 3425 -> 3669 |  |
| 98 | fe_rec_19 | `0x63e12d40` | `0x03e12d40` | 2 | `610d` | `550e` | 3425 -> 3669 |  |
| 99 | fe_rec_19 | `0x63e12d48` | `0x03e12d48` | 2 | `610d` | `550e` | 3425 -> 3669 |  |
| 100 | fe_rec_19 | `0x63e12d50` | `0x03e12d50` | 2 | `610d` | `550e` | 3425 -> 3669 |  |
| 101 | fe_rec_19 | `0x63e12d54` | `0x03e12d54` | 2 | `630d` | `570e` | 3427 -> 3671 |  |
| 102 | fe_rec_19 | `0x63e12d58` | `0x03e12d58` | 2 | `650d` | `590e` | 3429 -> 3673 |  |
| 103 | fe_rec_19 | `0x63e12d5c` | `0x03e12d5c` | 2 | `650d` | `590e` | 3429 -> 3673 |  |
| 104 | fe_rec_19 | `0x63e12d64` | `0x03e12d64` | 2 | `610d` | `550e` | 3425 -> 3669 |  |
| 105 | fe_rec_19 | `0x63e12d6c` | `0x03e12d6c` | 2 | `650d` | `590e` | 3429 -> 3673 |  |
| 106 | fe_rec_19 | `0x63e12d7c` | `0x03e12d7c` | 2 | `af06` | `2907` | 1711 -> 1833 |  |
| 107 | fe_rec_19 | `0x63e12d84` | `0x03e12d84` | 2 | `9f06` | `1907` | 1695 -> 1817 |  |
| 108 | fe_rec_19 | `0x63e12d9a` | `0x03e12d9a` | 2 | `400d` | `340e` | 3392 -> 3636 |  |
| 109 | fe_rec_19 | `0x63e12d9e` | `0x03e12d9e` | 2 | `400d` | `340e` | 3392 -> 3636 |  |
| 110 | fe_rec_19 | `0x63e12da6` | `0x03e12da6` | 2 | `ba16` | `5c18` | 5818 -> 6236 |  |
| 111 | fe_rec_19 | `0x63e12db0` | `0x03e12db0` | 2 | `4f0d` | `430e` | 3407 -> 3651 |  |
| 112 | fe_rec_19 | `0x63e12db8` | `0x03e12db8` | 2 | `3f0d` | `330e` | 3391 -> 3635 |  |
| 113 | fe_rec_19 | `0x63e12dc0` | `0x03e12dc0` | 2 | `3f0d` | `330e` | 3391 -> 3635 |  |
| 114 | fe_rec_19 | `0x63e12dc4` | `0x03e12dc4` | 2 | `4f0d` | `430e` | 3407 -> 3651 |  |
| 115 | fe_rec_19 | `0x63e12dc8` | `0x03e12dc8` | 2 | `490d` | `3d0e` | 3401 -> 3645 |  |
| 116 | fe_rec_19 | `0x63e12dda` | `0x03e12dda` | 2 | `400d` | `340e` | 3392 -> 3636 |  |
| 117 | fe_rec_19 | `0x63e12de8` | `0x03e12de8` | 2 | `5003` | `8d03` | 848 -> 909 |  |
| 118 | fe_rec_19 | `0x63e12dec` | `0x03e12dec` | 2 | `5003` | `8d03` | 848 -> 909 |  |
| 119 | fe_rec_19 | `0x63e12f50` | `0x03e12f50` | 2 | `460d` | `3a0e` | 3398 -> 3642 |  |
| 120 | fe_rec_19 | `0x63e12f58` | `0x03e12f58` | 2 | `3f0d` | `330e` | 3391 -> 3635 |  |
| 121 | fe_rec_19 | `0x63e12f60` | `0x03e12f60` | 2 | `3f0d` | `330e` | 3391 -> 3635 |  |
| 122 | fe_rec_19 | `0x63e12f64` | `0x03e12f64` | 2 | `420d` | `360e` | 3394 -> 3638 |  |
| 123 | fe_rec_19 | `0x63e12f7e` | `0x03e12f7e` | 2 | `400d` | `340e` | 3392 -> 3636 |  |
| 124 | fe_rec_19 | `0x63e12f8c` | `0x03e12f8c` | 2 | `460d` | `3a0e` | 3398 -> 3642 |  |
| 125 | fe_rec_19 | `0x63e12f94` | `0x03e12f94` | 2 | `3f0d` | `330e` | 3391 -> 3635 |  |
| 126 | fe_rec_19 | `0x63e12f9c` | `0x03e12f9c` | 2 | `3f0d` | `330e` | 3391 -> 3635 |  |
| 127 | fe_rec_19 | `0x63e12fa0` | `0x03e12fa0` | 2 | `400d` | `340e` | 3392 -> 3636 |  |
| 128 | fe_rec_19 | `0x63e12fa4` | `0x03e12fa4` | 2 | `420d` | `360e` | 3394 -> 3638 |  |
| 129 | fe_rec_19 | `0x63e12fbe` | `0x03e12fbe` | 2 | `3f0d` | `330e` | 3391 -> 3635 |  |
| 130 | fe_rec_19 | `0x63e12fca` | `0x03e12fca` | 2 | `3f0d` | `330e` | 3391 -> 3635 |  |
| 131 | dfe_drv | `0x63e15644` | `0x03e15644` | 2 | `400d` | `340e` | 3392 -> 3636 |  |
| 132 | dfe_drv | `0x63e15658` | `0x03e15658` | 2 | `400d` | `340e` | 3392 -> 3636 |  |
| 133 | dfe_drv | `0x63e15664` | `0x03e15664` | 2 | `400d` | `340e` | 3392 -> 3636 |  |
| 134 | dfe_drv | `0x63e15678` | `0x03e15678` | 2 | `400d` | `340e` | 3392 -> 3636 |  |
| 135 | dfe_drv | `0x63e15684` | `0x03e15684` | 2 | `400d` | `340e` | 3392 -> 3636 |  |
| 136 | dfe_drv | `0x63e15688` | `0x03e15688` | 2 | `300d` | `240e` | 3376 -> 3620 |  |
| 137 | dfe_drv | `0x63e1569a` | `0x03e1569a` | 2 | `400d` | `340e` | 3392 -> 3636 |  |
| 138 | dfe_drv | `0x63e156a0` | `0x03e156a0` | 2 | `6d0d` | `610e` | 3437 -> 3681 |  |
| 139 | dfe_drv | `0x63e156a8` | `0x03e156a8` | 2 | `400d` | `340e` | 3392 -> 3636 |  |
| 140 | dfe_drv | `0x63e156ac` | `0x03e156ac` | 2 | `300d` | `240e` | 3376 -> 3620 |  |
| 141 | dfe_drv | `0x63e156be` | `0x03e156be` | 2 | `400d` | `340e` | 3392 -> 3636 |  |
| 142 | dfe_drv | `0x63e156c4` | `0x03e156c4` | 2 | `6d0d` | `610e` | 3437 -> 3681 |  |
| 143 | dfe_img0 | `0x63e16a4c` | `0x03e16a4c` | 2 | `710d` | `650e` | 3441 -> 3685 |  |
| 144 | dfe_img0 | `0x63e16a64` | `0x03e16a64` | 2 | `710d` | `650e` | 3441 -> 3685 |  |
| 145 | dfe_img0 | `0x63e16a74` | `0x03e16a74` | 2 | `6c0d` | `600e` | 3436 -> 3680 |  |
| 146 | dfe_img0 | `0x63e16aa4` | `0x03e16aa4` | 2 | `610d` | `550e` | 3425 -> 3669 |  |
| 147 | dfe_img0 | `0x63e16af6` | `0x03e16af6` | 2 | `710d` | `650e` | 3441 -> 3685 |  |
| 148 | dfe_img0 | `0x63e16b26` | `0x03e16b26` | 2 | `3f0d` | `330e` | 3391 -> 3635 |  |
| 149 | dfe_img0 | `0x63e16b3e` | `0x03e16b3e` | 2 | `710d` | `650e` | 3441 -> 3685 |  |
| 150 | dfe_img0 | `0x63e16b6e` | `0x03e16b6e` | 2 | `3f0d` | `330e` | 3391 -> 3635 |  |
| 151 | dfe_img0 | `0x63e16bae` | `0x03e16bae` | 2 | `710d` | `650e` | 3441 -> 3685 |  |
| 152 | dfe_img0 | `0x63e16bd4` | `0x03e16bd4` | 2 | `3f0d` | `330e` | 3391 -> 3635 |  |
| 153 | dfe_img0 | `0x63e16be6` | `0x03e16be6` | 2 | `710d` | `650e` | 3441 -> 3685 |  |
| 154 | dfe_img0 | `0x63e16c5c` | `0x03e16c5c` | 2 | `3f0d` | `330e` | 3391 -> 3635 |  |
| 155 | dfe_of0 | `0x63e17584` | `0x03e17584` | 2 | `6c0d` | `600e` | 3436 -> 3680 |  |
| 156 | dfe_of0 | `0x63e17594` | `0x03e17594` | 2 | `6c0d` | `600e` | 3436 -> 3680 |  |
| 157 | dfe_of0 | `0x63e175a4` | `0x03e175a4` | 2 | `620d` | `560e` | 3426 -> 3670 |  |
| 158 | dfe_of0 | `0x63e17604` | `0x03e17604` | 4 | `72fb0400` | `fe550500` | 326514 -> 349694 |  |
| 159 | dfe_port9 | `0x63e1797c` | `0x03e1797c` | 2 | `6d0d` | `610e` | 3437 -> 3681 |  |
| 160 | dfe_img1 | `0x63e17ac8` | `0x03e17ac8` | 2 | `710d` | `650e` | 3441 -> 3685 |  |
| 161 | dfe_img1 | `0x63e17ae0` | `0x03e17ae0` | 2 | `710d` | `650e` | 3441 -> 3685 |  |
| 162 | dfe_img1 | `0x63e17af0` | `0x03e17af0` | 2 | `6c0d` | `600e` | 3436 -> 3680 |  |
| 163 | dfe_img1 | `0x63e17b20` | `0x03e17b20` | 2 | `610d` | `550e` | 3425 -> 3669 |  |
| 164 | dfe_img1 | `0x63e17b72` | `0x03e17b72` | 2 | `710d` | `650e` | 3441 -> 3685 |  |
| 165 | dfe_img1 | `0x63e17ba2` | `0x03e17ba2` | 2 | `3f0d` | `330e` | 3391 -> 3635 |  |
| 166 | dfe_img1 | `0x63e17bba` | `0x03e17bba` | 2 | `710d` | `650e` | 3441 -> 3685 |  |
| 167 | dfe_img1 | `0x63e17bea` | `0x03e17bea` | 2 | `3f0d` | `330e` | 3391 -> 3635 |  |
| 168 | dfe_img1 | `0x63e17c2a` | `0x03e17c2a` | 2 | `710d` | `650e` | 3441 -> 3685 |  |
| 169 | dfe_img1 | `0x63e17c50` | `0x03e17c50` | 2 | `3f0d` | `330e` | 3391 -> 3635 |  |
| 170 | dfe_img1 | `0x63e17c62` | `0x03e17c62` | 2 | `710d` | `650e` | 3441 -> 3685 |  |
| 171 | dfe_img1 | `0x63e17cd8` | `0x03e17cd8` | 2 | `3f0d` | `330e` | 3391 -> 3635 |  |
| 172 | dfe_lnkw11 | `0x63e18c60` | `0x03e18c60` | 2 | `b10d` | `a50e` | 3505 -> 3749 |  |
| 173 | dfe_lnkw30 | `0x63e19008` | `0x03e19008` | 2 | `b10d` | `a50e` | 3505 -> 3749 |  |
| 174 | dfe_trs_ntsc | `0x63e19ce4` | `0x03e19ce4` | 2 | `6c0d` | `600e` | 3436 -> 3680 |  |
| 175 | dfe_trs_ntsc | `0x63e19ce6` | `0x03e19ce6` | 2 | `4303` | `2003` | 835 -> 800 |  |
| 176 | dfe_trs_ntsc | `0x63e19cec` | `0x03e19cec` | 4 | `7b020000` | `58020000` | 635 -> 600 | ADDED by synthesis: 0xFC0A1524 = period-201 rule |
| 177 | dfe_trs_ntsc | `0x63e19d5e` | `0x03e19d5e` | 2 | `6c0d` | `600e` | 3436 -> 3680 |  |
| 178 | dfe_lnk0 | `0x63e1ab38` | `0x03e1ab38` | 2 | `b10d` | `a50e` | 3505 -> 3749 |  |
| 179 | dfe_lnk0 | `0x63e1ab70` | `0x03e1ab70` | 2 | `b10d` | `a50e` | 3505 -> 3749 |  |
| 180 | dfe_lnk0 | `0x63e1abc0` | `0x03e1abc0` | 2 | `a10d` | `950e` | 3489 -> 3733 |  |
| 181 | dfe_lnk0 | `0x63e1ac42` | `0x03e1ac42` | 2 | `b10d` | `a50e` | 3505 -> 3749 |  |
| 182 | dfe_port5 | `0x63e1adfc` | `0x03e1adfc` | 2 | `6d0d` | `610e` | 3437 -> 3681 |  |
| 183 | dfe_rcv0 | `0x63e1b2e0` | `0x03e1b2e0` | 2 | `bf0d` | `b30e` | 3519 -> 3763 |  |
| 184 | dfe_rcv0 | `0x63e1b310` | `0x03e1b310` | 2 | `bf0d` | `b30e` | 3519 -> 3763 |  |
| 185 | dfe_rcv0 | `0x63e1b340` | `0x03e1b340` | 2 | `bd0d` | `b10e` | 3517 -> 3761 |  |
| 186 | dfe_lnk1 | `0x63e1ba68` | `0x03e1ba68` | 2 | `b10d` | `a50e` | 3505 -> 3749 |  |
| 187 | dfe_lnk1 | `0x63e1baa0` | `0x03e1baa0` | 2 | `b10d` | `a50e` | 3505 -> 3749 |  |
| 188 | dfe_lnk1 | `0x63e1baf0` | `0x03e1baf0` | 2 | `a10d` | `950e` | 3489 -> 3733 |  |
| 189 | dfe_lnk1 | `0x63e1bb72` | `0x03e1bb72` | 2 | `b10d` | `a50e` | 3505 -> 3749 |  |
| 190 | dfe_port6 | `0x63e1bd14` | `0x03e1bd14` | 2 | `6d0d` | `610e` | 3437 -> 3681 |  |
| 191 | dfe_mux0 | `0x63e1bf1c` | `0x03e1bf1c` | 4 | `f0ba2700` | `508f2a00` | 2603760 -> 2789200 |  |
| 192 | dfe_lnkw31 | `0x63e1c214` | `0x03e1c214` | 2 | `b10d` | `a50e` | 3505 -> 3749 |  |
| 193 | dfe_rcv1 | `0x63e1c514` | `0x03e1c514` | 2 | `bf0d` | `b30e` | 3519 -> 3763 |  |
| 194 | dfe_rcv1 | `0x63e1c544` | `0x03e1c544` | 2 | `bf0d` | `b30e` | 3519 -> 3763 |  |
| 195 | dfe_rcv1 | `0x63e1c574` | `0x03e1c574` | 2 | `bd0d` | `b10e` | 3517 -> 3761 |  |
| 196 | dfe_lnkw10 | `0x63e1ca44` | `0x03e1ca44` | 2 | `b10d` | `a50e` | 3505 -> 3749 |  |
| 197 | timing_rom_ntsc | `0x63e21204` | `0x03e21204` | 4 | `44030000` | `21030000` | 836 -> 801 |  |
| 198 | timing_rom_ntsc | `0x63e21208` | `0x03e21208` | 4 | `b6060000` | `30070000` | 1718 -> 1840 |  |
| 199 | timing_rt_ntsc | `0x64200d88` | `0x04200d88` | 4 | `44030000` | `21030000` | 836 -> 801 | runtime RAM table (0 in image; write after boot) |
| 200 | timing_rt_ntsc | `0x64200d8c` | `0x04200d8c` | 4 | `b6060000` | `30070000` | 1718 -> 1840 | runtime RAM table (0 in image; write after boot) |
| 201 | timing_derived_ntsc | `0x64201b6c` | `0x04201b6c` | 1 | `26` | `25` | 38 -> 37 | runtime RAM table (0 in image; write after boot) |
| 202 | reglist | `0x646f04e2` | `0x046f04e2` | 1 | `17` | `1b` | 23 -> 27 |  |
| 203 | reglist | `0x646f0662` | `0x046f0662` | 1 | `04` | `00` | 4 -> 0 |  |
| 204 | reglist | `0x646f067a` | `0x046f067a` | 1 | `11` | `15` | 17 -> 21 |  |
| 205 | reglist | `0x646f13ca` | `0x046f13ca` | 1 | `75` | `fb` | 117 -> 251 |  |
| 206 | reglist | `0x646f13e2` | `0x046f13e2` | 1 | `01` | `00` | 1 -> 0 |  |
| 207 | reglist | `0x646f13fa` | `0x046f13fa` | 1 | `aa` | `24` | 170 -> 36 |  |
| 208 | reglist | `0x646f1412` | `0x046f1412` | 1 | `06` | `07` | 6 -> 7 |  |

## Appendix B: Lever 2 full byte list (A2_test24_plus1524.csv, sha256 prefix b40c709f6cd75435)

| # | block | VA | PA | len | stock (LE hex) | new (LE hex) | stock -> new (dec) | note |
|---|---|---|---|---|---|---|---|---|
| 1 | fe_rec_0a | `0x63e0d79a` | `0x03e0d79a` | 2 | `620d` | `d20f` | 3426 -> 4050 |  |
| 2 | fe_rec_0a | `0x63e0d7a2` | `0x03e0d7a2` | 2 | `400d` | `b00f` | 3392 -> 4016 |  |
| 3 | fe_rec_0a | `0x63e0d7aa` | `0x03e0d7aa` | 2 | `300d` | `a00f` | 3376 -> 4000 |  |
| 4 | fe_rec_0a | `0x63e0d7ae` | `0x03e0d7ae` | 2 | `400d` | `b00f` | 3392 -> 4016 |  |
| 5 | fe_rec_0a | `0x63e0d7b6` | `0x03e0d7b6` | 2 | `400d` | `b00f` | 3392 -> 4016 |  |
| 6 | fe_rec_0a | `0x63e0d7be` | `0x03e0d7be` | 2 | `300d` | `a00f` | 3376 -> 4000 |  |
| 7 | fe_rec_0a | `0x63e0d7c2` | `0x03e0d7c2` | 2 | `400d` | `b00f` | 3392 -> 4016 |  |
| 8 | fe_rec_0a | `0x63e0d7ca` | `0x03e0d7ca` | 2 | `400d` | `b00f` | 3392 -> 4016 |  |
| 9 | fe_rec_0a | `0x63e0d7d2` | `0x03e0d7d2` | 2 | `300d` | `a00f` | 3376 -> 4000 |  |
| 10 | fe_rec_0a | `0x63e0d7d6` | `0x03e0d7d6` | 2 | `400d` | `b00f` | 3392 -> 4016 |  |
| 11 | fe_rec_0a | `0x63e0d7de` | `0x03e0d7de` | 2 | `400d` | `b00f` | 3392 -> 4016 |  |
| 12 | fe_rec_0a | `0x63e0d7e6` | `0x03e0d7e6` | 2 | `300d` | `a00f` | 3376 -> 4000 |  |
| 13 | fe_rec_0a | `0x63e0d81a` | `0x03e0d81a` | 2 | `400d` | `b00f` | 3392 -> 4016 |  |
| 14 | fe_rec_0a | `0x63e0d822` | `0x03e0d822` | 2 | `400d` | `b00f` | 3392 -> 4016 |  |
| 15 | fe_rec_0a | `0x63e0d82a` | `0x03e0d82a` | 2 | `300d` | `a00f` | 3376 -> 4000 |  |
| 16 | fe_rec_0a | `0x63e0d842` | `0x03e0d842` | 2 | `400d` | `b00f` | 3392 -> 4016 |  |
| 17 | fe_rec_0a | `0x63e0d84a` | `0x03e0d84a` | 2 | `400d` | `b00f` | 3392 -> 4016 |  |
| 18 | fe_rec_0a | `0x63e0d852` | `0x03e0d852` | 2 | `300d` | `a00f` | 3376 -> 4000 |  |
| 19 | fe_rec_0a | `0x63e0d856` | `0x03e0d856` | 2 | `400d` | `b00f` | 3392 -> 4016 |  |
| 20 | fe_rec_0a | `0x63e0d85e` | `0x03e0d85e` | 2 | `400d` | `b00f` | 3392 -> 4016 |  |
| 21 | fe_rec_0a | `0x63e0d866` | `0x03e0d866` | 2 | `300d` | `a00f` | 3376 -> 4000 |  |
| 22 | fe_rec_0a | `0x63e0d8a0` | `0x03e0d8a0` | 2 | `620d` | `d20f` | 3426 -> 4050 |  |
| 23 | fe_rec_0a | `0x63e0d8ac` | `0x03e0d8ac` | 2 | `610d` | `d10f` | 3425 -> 4049 |  |
| 24 | fe_rec_0a | `0x63e0d8b4` | `0x03e0d8b4` | 2 | `610d` | `d10f` | 3425 -> 4049 |  |
| 25 | fe_rec_0a | `0x63e0d8dc` | `0x03e0d8dc` | 2 | `620d` | `d20f` | 3426 -> 4050 |  |
| 26 | fe_rec_0a | `0x63e0d8e4` | `0x03e0d8e4` | 2 | `610d` | `d10f` | 3425 -> 4049 |  |
| 27 | fe_rec_0a | `0x63e0d8ec` | `0x03e0d8ec` | 2 | `610d` | `d10f` | 3425 -> 4049 |  |
| 28 | fe_rec_0a | `0x63e0d8f4` | `0x03e0d8f4` | 2 | `610d` | `d10f` | 3425 -> 4049 |  |
| 29 | fe_rec_0a | `0x63e0d8f8` | `0x03e0d8f8` | 2 | `620d` | `d20f` | 3426 -> 4050 |  |
| 30 | fe_rec_0a | `0x63e0d928` | `0x03e0d928` | 2 | `650d` | `d50f` | 3429 -> 4053 |  |
| 31 | fe_rec_0a | `0x63e0d930` | `0x03e0d930` | 2 | `610d` | `d10f` | 3425 -> 4049 |  |
| 32 | fe_rec_0a | `0x63e0d938` | `0x03e0d938` | 2 | `610d` | `d10f` | 3425 -> 4049 |  |
| 33 | fe_rec_0a | `0x63e0d940` | `0x03e0d940` | 2 | `610d` | `d10f` | 3425 -> 4049 |  |
| 34 | fe_rec_0a | `0x63e0d948` | `0x03e0d948` | 2 | `610d` | `d10f` | 3425 -> 4049 |  |
| 35 | fe_rec_0a | `0x63e0d950` | `0x03e0d950` | 2 | `610d` | `d10f` | 3425 -> 4049 |  |
| 36 | fe_rec_0a | `0x63e0d954` | `0x03e0d954` | 2 | `630d` | `d30f` | 3427 -> 4051 |  |
| 37 | fe_rec_0a | `0x63e0d958` | `0x03e0d958` | 2 | `650d` | `d50f` | 3429 -> 4053 |  |
| 38 | fe_rec_0a | `0x63e0d95c` | `0x03e0d95c` | 2 | `650d` | `d50f` | 3429 -> 4053 |  |
| 39 | fe_rec_0a | `0x63e0d964` | `0x03e0d964` | 2 | `610d` | `d10f` | 3425 -> 4049 |  |
| 40 | fe_rec_0a | `0x63e0d96c` | `0x03e0d96c` | 2 | `650d` | `d50f` | 3429 -> 4053 |  |
| 41 | fe_rec_0a | `0x63e0d97c` | `0x03e0d97c` | 2 | `af06` | `e707` | 1711 -> 2023 |  |
| 42 | fe_rec_0a | `0x63e0d984` | `0x03e0d984` | 2 | `9f06` | `d707` | 1695 -> 2007 |  |
| 43 | fe_rec_0a | `0x63e0d99a` | `0x03e0d99a` | 2 | `400d` | `b00f` | 3392 -> 4016 |  |
| 44 | fe_rec_0a | `0x63e0d99e` | `0x03e0d99e` | 2 | `400d` | `b00f` | 3392 -> 4016 |  |
| 45 | fe_rec_0a | `0x63e0d9a6` | `0x03e0d9a6` | 2 | `ba16` | `e81a` | 5818 -> 6888 |  |
| 46 | fe_rec_0a | `0x63e0d9b0` | `0x03e0d9b0` | 2 | `4f0d` | `bf0f` | 3407 -> 4031 |  |
| 47 | fe_rec_0a | `0x63e0d9b8` | `0x03e0d9b8` | 2 | `3f0d` | `af0f` | 3391 -> 4015 |  |
| 48 | fe_rec_0a | `0x63e0d9c0` | `0x03e0d9c0` | 2 | `3f0d` | `af0f` | 3391 -> 4015 |  |
| 49 | fe_rec_0a | `0x63e0d9c4` | `0x03e0d9c4` | 2 | `4f0d` | `bf0f` | 3407 -> 4031 |  |
| 50 | fe_rec_0a | `0x63e0d9c8` | `0x03e0d9c8` | 2 | `490d` | `b90f` | 3401 -> 4025 |  |
| 51 | fe_rec_0a | `0x63e0d9da` | `0x03e0d9da` | 2 | `400d` | `b00f` | 3392 -> 4016 |  |
| 52 | fe_rec_0a | `0x63e0d9e8` | `0x03e0d9e8` | 2 | `5003` | `ec03` | 848 -> 1004 |  |
| 53 | fe_rec_0a | `0x63e0d9ec` | `0x03e0d9ec` | 2 | `5003` | `ec03` | 848 -> 1004 |  |
| 54 | fe_rec_0a | `0x63e0db50` | `0x03e0db50` | 2 | `460d` | `b60f` | 3398 -> 4022 |  |
| 55 | fe_rec_0a | `0x63e0db58` | `0x03e0db58` | 2 | `3f0d` | `af0f` | 3391 -> 4015 |  |
| 56 | fe_rec_0a | `0x63e0db60` | `0x03e0db60` | 2 | `3f0d` | `af0f` | 3391 -> 4015 |  |
| 57 | fe_rec_0a | `0x63e0db64` | `0x03e0db64` | 2 | `420d` | `b20f` | 3394 -> 4018 |  |
| 58 | fe_rec_0a | `0x63e0db7e` | `0x03e0db7e` | 2 | `400d` | `b00f` | 3392 -> 4016 |  |
| 59 | fe_rec_0a | `0x63e0db8c` | `0x03e0db8c` | 2 | `460d` | `b60f` | 3398 -> 4022 |  |
| 60 | fe_rec_0a | `0x63e0db94` | `0x03e0db94` | 2 | `3f0d` | `af0f` | 3391 -> 4015 |  |
| 61 | fe_rec_0a | `0x63e0db9c` | `0x03e0db9c` | 2 | `3f0d` | `af0f` | 3391 -> 4015 |  |
| 62 | fe_rec_0a | `0x63e0dba0` | `0x03e0dba0` | 2 | `400d` | `b00f` | 3392 -> 4016 |  |
| 63 | fe_rec_0a | `0x63e0dba4` | `0x03e0dba4` | 2 | `420d` | `b20f` | 3394 -> 4018 |  |
| 64 | fe_rec_0a | `0x63e0dbbe` | `0x03e0dbbe` | 2 | `3f0d` | `af0f` | 3391 -> 4015 |  |
| 65 | fe_rec_0a | `0x63e0dbca` | `0x03e0dbca` | 2 | `3f0d` | `af0f` | 3391 -> 4015 |  |
| 66 | fe_rec_19 | `0x63e12b9a` | `0x03e12b9a` | 2 | `620d` | `d20f` | 3426 -> 4050 |  |
| 67 | fe_rec_19 | `0x63e12ba2` | `0x03e12ba2` | 2 | `400d` | `b00f` | 3392 -> 4016 |  |
| 68 | fe_rec_19 | `0x63e12baa` | `0x03e12baa` | 2 | `300d` | `a00f` | 3376 -> 4000 |  |
| 69 | fe_rec_19 | `0x63e12bae` | `0x03e12bae` | 2 | `400d` | `b00f` | 3392 -> 4016 |  |
| 70 | fe_rec_19 | `0x63e12bb6` | `0x03e12bb6` | 2 | `400d` | `b00f` | 3392 -> 4016 |  |
| 71 | fe_rec_19 | `0x63e12bbe` | `0x03e12bbe` | 2 | `300d` | `a00f` | 3376 -> 4000 |  |
| 72 | fe_rec_19 | `0x63e12bc2` | `0x03e12bc2` | 2 | `400d` | `b00f` | 3392 -> 4016 |  |
| 73 | fe_rec_19 | `0x63e12bca` | `0x03e12bca` | 2 | `400d` | `b00f` | 3392 -> 4016 |  |
| 74 | fe_rec_19 | `0x63e12bd2` | `0x03e12bd2` | 2 | `300d` | `a00f` | 3376 -> 4000 |  |
| 75 | fe_rec_19 | `0x63e12bd6` | `0x03e12bd6` | 2 | `400d` | `b00f` | 3392 -> 4016 |  |
| 76 | fe_rec_19 | `0x63e12bde` | `0x03e12bde` | 2 | `400d` | `b00f` | 3392 -> 4016 |  |
| 77 | fe_rec_19 | `0x63e12be6` | `0x03e12be6` | 2 | `300d` | `a00f` | 3376 -> 4000 |  |
| 78 | fe_rec_19 | `0x63e12c1a` | `0x03e12c1a` | 2 | `400d` | `b00f` | 3392 -> 4016 |  |
| 79 | fe_rec_19 | `0x63e12c22` | `0x03e12c22` | 2 | `400d` | `b00f` | 3392 -> 4016 |  |
| 80 | fe_rec_19 | `0x63e12c2a` | `0x03e12c2a` | 2 | `300d` | `a00f` | 3376 -> 4000 |  |
| 81 | fe_rec_19 | `0x63e12c42` | `0x03e12c42` | 2 | `400d` | `b00f` | 3392 -> 4016 |  |
| 82 | fe_rec_19 | `0x63e12c4a` | `0x03e12c4a` | 2 | `400d` | `b00f` | 3392 -> 4016 |  |
| 83 | fe_rec_19 | `0x63e12c52` | `0x03e12c52` | 2 | `300d` | `a00f` | 3376 -> 4000 |  |
| 84 | fe_rec_19 | `0x63e12c56` | `0x03e12c56` | 2 | `400d` | `b00f` | 3392 -> 4016 |  |
| 85 | fe_rec_19 | `0x63e12c5e` | `0x03e12c5e` | 2 | `400d` | `b00f` | 3392 -> 4016 |  |
| 86 | fe_rec_19 | `0x63e12c66` | `0x03e12c66` | 2 | `300d` | `a00f` | 3376 -> 4000 |  |
| 87 | fe_rec_19 | `0x63e12ca0` | `0x03e12ca0` | 2 | `620d` | `d20f` | 3426 -> 4050 |  |
| 88 | fe_rec_19 | `0x63e12cac` | `0x03e12cac` | 2 | `610d` | `d10f` | 3425 -> 4049 |  |
| 89 | fe_rec_19 | `0x63e12cb4` | `0x03e12cb4` | 2 | `610d` | `d10f` | 3425 -> 4049 |  |
| 90 | fe_rec_19 | `0x63e12cdc` | `0x03e12cdc` | 2 | `620d` | `d20f` | 3426 -> 4050 |  |
| 91 | fe_rec_19 | `0x63e12ce4` | `0x03e12ce4` | 2 | `610d` | `d10f` | 3425 -> 4049 |  |
| 92 | fe_rec_19 | `0x63e12cec` | `0x03e12cec` | 2 | `610d` | `d10f` | 3425 -> 4049 |  |
| 93 | fe_rec_19 | `0x63e12cf4` | `0x03e12cf4` | 2 | `610d` | `d10f` | 3425 -> 4049 |  |
| 94 | fe_rec_19 | `0x63e12cf8` | `0x03e12cf8` | 2 | `620d` | `d20f` | 3426 -> 4050 |  |
| 95 | fe_rec_19 | `0x63e12d28` | `0x03e12d28` | 2 | `650d` | `d50f` | 3429 -> 4053 |  |
| 96 | fe_rec_19 | `0x63e12d30` | `0x03e12d30` | 2 | `610d` | `d10f` | 3425 -> 4049 |  |
| 97 | fe_rec_19 | `0x63e12d38` | `0x03e12d38` | 2 | `610d` | `d10f` | 3425 -> 4049 |  |
| 98 | fe_rec_19 | `0x63e12d40` | `0x03e12d40` | 2 | `610d` | `d10f` | 3425 -> 4049 |  |
| 99 | fe_rec_19 | `0x63e12d48` | `0x03e12d48` | 2 | `610d` | `d10f` | 3425 -> 4049 |  |
| 100 | fe_rec_19 | `0x63e12d50` | `0x03e12d50` | 2 | `610d` | `d10f` | 3425 -> 4049 |  |
| 101 | fe_rec_19 | `0x63e12d54` | `0x03e12d54` | 2 | `630d` | `d30f` | 3427 -> 4051 |  |
| 102 | fe_rec_19 | `0x63e12d58` | `0x03e12d58` | 2 | `650d` | `d50f` | 3429 -> 4053 |  |
| 103 | fe_rec_19 | `0x63e12d5c` | `0x03e12d5c` | 2 | `650d` | `d50f` | 3429 -> 4053 |  |
| 104 | fe_rec_19 | `0x63e12d64` | `0x03e12d64` | 2 | `610d` | `d10f` | 3425 -> 4049 |  |
| 105 | fe_rec_19 | `0x63e12d6c` | `0x03e12d6c` | 2 | `650d` | `d50f` | 3429 -> 4053 |  |
| 106 | fe_rec_19 | `0x63e12d7c` | `0x03e12d7c` | 2 | `af06` | `e707` | 1711 -> 2023 |  |
| 107 | fe_rec_19 | `0x63e12d84` | `0x03e12d84` | 2 | `9f06` | `d707` | 1695 -> 2007 |  |
| 108 | fe_rec_19 | `0x63e12d9a` | `0x03e12d9a` | 2 | `400d` | `b00f` | 3392 -> 4016 |  |
| 109 | fe_rec_19 | `0x63e12d9e` | `0x03e12d9e` | 2 | `400d` | `b00f` | 3392 -> 4016 |  |
| 110 | fe_rec_19 | `0x63e12da6` | `0x03e12da6` | 2 | `ba16` | `e81a` | 5818 -> 6888 |  |
| 111 | fe_rec_19 | `0x63e12db0` | `0x03e12db0` | 2 | `4f0d` | `bf0f` | 3407 -> 4031 |  |
| 112 | fe_rec_19 | `0x63e12db8` | `0x03e12db8` | 2 | `3f0d` | `af0f` | 3391 -> 4015 |  |
| 113 | fe_rec_19 | `0x63e12dc0` | `0x03e12dc0` | 2 | `3f0d` | `af0f` | 3391 -> 4015 |  |
| 114 | fe_rec_19 | `0x63e12dc4` | `0x03e12dc4` | 2 | `4f0d` | `bf0f` | 3407 -> 4031 |  |
| 115 | fe_rec_19 | `0x63e12dc8` | `0x03e12dc8` | 2 | `490d` | `b90f` | 3401 -> 4025 |  |
| 116 | fe_rec_19 | `0x63e12dda` | `0x03e12dda` | 2 | `400d` | `b00f` | 3392 -> 4016 |  |
| 117 | fe_rec_19 | `0x63e12de8` | `0x03e12de8` | 2 | `5003` | `ec03` | 848 -> 1004 |  |
| 118 | fe_rec_19 | `0x63e12dec` | `0x03e12dec` | 2 | `5003` | `ec03` | 848 -> 1004 |  |
| 119 | fe_rec_19 | `0x63e12f50` | `0x03e12f50` | 2 | `460d` | `b60f` | 3398 -> 4022 |  |
| 120 | fe_rec_19 | `0x63e12f58` | `0x03e12f58` | 2 | `3f0d` | `af0f` | 3391 -> 4015 |  |
| 121 | fe_rec_19 | `0x63e12f60` | `0x03e12f60` | 2 | `3f0d` | `af0f` | 3391 -> 4015 |  |
| 122 | fe_rec_19 | `0x63e12f64` | `0x03e12f64` | 2 | `420d` | `b20f` | 3394 -> 4018 |  |
| 123 | fe_rec_19 | `0x63e12f7e` | `0x03e12f7e` | 2 | `400d` | `b00f` | 3392 -> 4016 |  |
| 124 | fe_rec_19 | `0x63e12f8c` | `0x03e12f8c` | 2 | `460d` | `b60f` | 3398 -> 4022 |  |
| 125 | fe_rec_19 | `0x63e12f94` | `0x03e12f94` | 2 | `3f0d` | `af0f` | 3391 -> 4015 |  |
| 126 | fe_rec_19 | `0x63e12f9c` | `0x03e12f9c` | 2 | `3f0d` | `af0f` | 3391 -> 4015 |  |
| 127 | fe_rec_19 | `0x63e12fa0` | `0x03e12fa0` | 2 | `400d` | `b00f` | 3392 -> 4016 |  |
| 128 | fe_rec_19 | `0x63e12fa4` | `0x03e12fa4` | 2 | `420d` | `b20f` | 3394 -> 4018 |  |
| 129 | fe_rec_19 | `0x63e12fbe` | `0x03e12fbe` | 2 | `3f0d` | `af0f` | 3391 -> 4015 |  |
| 130 | fe_rec_19 | `0x63e12fca` | `0x03e12fca` | 2 | `3f0d` | `af0f` | 3391 -> 4015 |  |
| 131 | dfe_drv | `0x63e15644` | `0x03e15644` | 2 | `400d` | `b00f` | 3392 -> 4016 |  |
| 132 | dfe_drv | `0x63e15658` | `0x03e15658` | 2 | `400d` | `b00f` | 3392 -> 4016 |  |
| 133 | dfe_drv | `0x63e15664` | `0x03e15664` | 2 | `400d` | `b00f` | 3392 -> 4016 |  |
| 134 | dfe_drv | `0x63e15678` | `0x03e15678` | 2 | `400d` | `b00f` | 3392 -> 4016 |  |
| 135 | dfe_drv | `0x63e15684` | `0x03e15684` | 2 | `400d` | `b00f` | 3392 -> 4016 |  |
| 136 | dfe_drv | `0x63e15688` | `0x03e15688` | 2 | `300d` | `a00f` | 3376 -> 4000 |  |
| 137 | dfe_drv | `0x63e1569a` | `0x03e1569a` | 2 | `400d` | `b00f` | 3392 -> 4016 |  |
| 138 | dfe_drv | `0x63e156a0` | `0x03e156a0` | 2 | `6d0d` | `dd0f` | 3437 -> 4061 |  |
| 139 | dfe_drv | `0x63e156a8` | `0x03e156a8` | 2 | `400d` | `b00f` | 3392 -> 4016 |  |
| 140 | dfe_drv | `0x63e156ac` | `0x03e156ac` | 2 | `300d` | `a00f` | 3376 -> 4000 |  |
| 141 | dfe_drv | `0x63e156be` | `0x03e156be` | 2 | `400d` | `b00f` | 3392 -> 4016 |  |
| 142 | dfe_drv | `0x63e156c4` | `0x03e156c4` | 2 | `6d0d` | `dd0f` | 3437 -> 4061 |  |
| 143 | dfe_img0 | `0x63e16a4c` | `0x03e16a4c` | 2 | `710d` | `e10f` | 3441 -> 4065 |  |
| 144 | dfe_img0 | `0x63e16a64` | `0x03e16a64` | 2 | `710d` | `e10f` | 3441 -> 4065 |  |
| 145 | dfe_img0 | `0x63e16a74` | `0x03e16a74` | 2 | `6c0d` | `dc0f` | 3436 -> 4060 |  |
| 146 | dfe_img0 | `0x63e16aa4` | `0x03e16aa4` | 2 | `610d` | `d10f` | 3425 -> 4049 |  |
| 147 | dfe_img0 | `0x63e16af6` | `0x03e16af6` | 2 | `710d` | `e10f` | 3441 -> 4065 |  |
| 148 | dfe_img0 | `0x63e16b26` | `0x03e16b26` | 2 | `3f0d` | `af0f` | 3391 -> 4015 |  |
| 149 | dfe_img0 | `0x63e16b3e` | `0x03e16b3e` | 2 | `710d` | `e10f` | 3441 -> 4065 |  |
| 150 | dfe_img0 | `0x63e16b6e` | `0x03e16b6e` | 2 | `3f0d` | `af0f` | 3391 -> 4015 |  |
| 151 | dfe_img0 | `0x63e16bae` | `0x03e16bae` | 2 | `710d` | `e10f` | 3441 -> 4065 |  |
| 152 | dfe_img0 | `0x63e16bd4` | `0x03e16bd4` | 2 | `3f0d` | `af0f` | 3391 -> 4015 |  |
| 153 | dfe_img0 | `0x63e16be6` | `0x03e16be6` | 2 | `710d` | `e10f` | 3441 -> 4065 |  |
| 154 | dfe_img0 | `0x63e16c5c` | `0x03e16c5c` | 2 | `3f0d` | `af0f` | 3391 -> 4015 |  |
| 155 | dfe_trs_pal | `0x63e16d84` | `0x03e16d84` | 2 | `6c0d` | `dc0f` | 3436 -> 4060 |  |
| 156 | dfe_trs_pal | `0x63e16d86` | `0x03e16d86` | 2 | `3603` | `b702` | 822 -> 695 |  |
| 157 | dfe_trs_pal | `0x63e16d8c` | `0x03e16d8c` | 4 | `7b020000` | `ef010000` | 635 -> 495 |  |
| 158 | dfe_trs_pal | `0x63e16dfe` | `0x03e16dfe` | 2 | `6c0d` | `dc0f` | 3436 -> 4060 |  |
| 159 | dfe_of0 | `0x63e17584` | `0x03e17584` | 2 | `6c0d` | `dc0f` | 3436 -> 4060 |  |
| 160 | dfe_of0 | `0x63e17594` | `0x03e17594` | 2 | `6c0d` | `dc0f` | 3436 -> 4060 |  |
| 161 | dfe_of0 | `0x63e175a4` | `0x03e175a4` | 2 | `620d` | `d20f` | 3426 -> 4050 |  |
| 162 | dfe_of0 | `0x63e17604` | `0x03e17604` | 4 | `72fb0400` | `02e30500` | 326514 -> 385794 |  |
| 163 | dfe_port9 | `0x63e1797c` | `0x03e1797c` | 2 | `6d0d` | `dd0f` | 3437 -> 4061 |  |
| 164 | dfe_img1 | `0x63e17ac8` | `0x03e17ac8` | 2 | `710d` | `e10f` | 3441 -> 4065 |  |
| 165 | dfe_img1 | `0x63e17ae0` | `0x03e17ae0` | 2 | `710d` | `e10f` | 3441 -> 4065 |  |
| 166 | dfe_img1 | `0x63e17af0` | `0x03e17af0` | 2 | `6c0d` | `dc0f` | 3436 -> 4060 |  |
| 167 | dfe_img1 | `0x63e17b20` | `0x03e17b20` | 2 | `610d` | `d10f` | 3425 -> 4049 |  |
| 168 | dfe_img1 | `0x63e17b72` | `0x03e17b72` | 2 | `710d` | `e10f` | 3441 -> 4065 |  |
| 169 | dfe_img1 | `0x63e17ba2` | `0x03e17ba2` | 2 | `3f0d` | `af0f` | 3391 -> 4015 |  |
| 170 | dfe_img1 | `0x63e17bba` | `0x03e17bba` | 2 | `710d` | `e10f` | 3441 -> 4065 |  |
| 171 | dfe_img1 | `0x63e17bea` | `0x03e17bea` | 2 | `3f0d` | `af0f` | 3391 -> 4015 |  |
| 172 | dfe_img1 | `0x63e17c2a` | `0x03e17c2a` | 2 | `710d` | `e10f` | 3441 -> 4065 |  |
| 173 | dfe_img1 | `0x63e17c50` | `0x03e17c50` | 2 | `3f0d` | `af0f` | 3391 -> 4015 |  |
| 174 | dfe_img1 | `0x63e17c62` | `0x03e17c62` | 2 | `710d` | `e10f` | 3441 -> 4065 |  |
| 175 | dfe_img1 | `0x63e17cd8` | `0x03e17cd8` | 2 | `3f0d` | `af0f` | 3391 -> 4015 |  |
| 176 | dfe_lnkw11 | `0x63e18c60` | `0x03e18c60` | 2 | `b10d` | `2110` | 3505 -> 4129 |  |
| 177 | dfe_lnkw30 | `0x63e19008` | `0x03e19008` | 2 | `b10d` | `2110` | 3505 -> 4129 |  |
| 178 | dfe_trs_ntsc | `0x63e19ce4` | `0x03e19ce4` | 2 | `6c0d` | `dc0f` | 3436 -> 4060 |  |
| 179 | dfe_trs_ntsc | `0x63e19ce6` | `0x03e19ce6` | 2 | `4303` | `c202` | 835 -> 706 |  |
| 180 | dfe_trs_ntsc | `0x63e19cec` | `0x03e19cec` | 4 | `7b020000` | `fa010000` | 635 -> 506 |  |
| 181 | dfe_trs_ntsc | `0x63e19d5e` | `0x03e19d5e` | 2 | `6c0d` | `dc0f` | 3436 -> 4060 |  |
| 182 | dfe_lnk0 | `0x63e1ab38` | `0x03e1ab38` | 2 | `b10d` | `2110` | 3505 -> 4129 |  |
| 183 | dfe_lnk0 | `0x63e1ab70` | `0x03e1ab70` | 2 | `b10d` | `2110` | 3505 -> 4129 |  |
| 184 | dfe_lnk0 | `0x63e1abc0` | `0x03e1abc0` | 2 | `a10d` | `1110` | 3489 -> 4113 |  |
| 185 | dfe_lnk0 | `0x63e1ac42` | `0x03e1ac42` | 2 | `b10d` | `2110` | 3505 -> 4129 |  |
| 186 | dfe_port5 | `0x63e1adfc` | `0x03e1adfc` | 2 | `6d0d` | `dd0f` | 3437 -> 4061 |  |
| 187 | dfe_rcv0 | `0x63e1b2e0` | `0x03e1b2e0` | 2 | `bf0d` | `2f10` | 3519 -> 4143 |  |
| 188 | dfe_rcv0 | `0x63e1b310` | `0x03e1b310` | 2 | `bf0d` | `2f10` | 3519 -> 4143 |  |
| 189 | dfe_rcv0 | `0x63e1b340` | `0x03e1b340` | 2 | `bd0d` | `2d10` | 3517 -> 4141 |  |
| 190 | dfe_lnk1 | `0x63e1ba68` | `0x03e1ba68` | 2 | `b10d` | `2110` | 3505 -> 4129 |  |
| 191 | dfe_lnk1 | `0x63e1baa0` | `0x03e1baa0` | 2 | `b10d` | `2110` | 3505 -> 4129 |  |
| 192 | dfe_lnk1 | `0x63e1baf0` | `0x03e1baf0` | 2 | `a10d` | `1110` | 3489 -> 4113 |  |
| 193 | dfe_lnk1 | `0x63e1bb72` | `0x03e1bb72` | 2 | `b10d` | `2110` | 3505 -> 4129 |  |
| 194 | dfe_port6 | `0x63e1bd14` | `0x03e1bd14` | 2 | `6d0d` | `dd0f` | 3437 -> 4061 |  |
| 195 | dfe_mux0 | `0x63e1bf1c` | `0x03e1bf1c` | 4 | `f0ba2700` | `70f72e00` | 2603760 -> 3078000 |  |
| 196 | dfe_lnkw31 | `0x63e1c214` | `0x03e1c214` | 2 | `b10d` | `2110` | 3505 -> 4129 |  |
| 197 | dfe_rcv1 | `0x63e1c514` | `0x03e1c514` | 2 | `bf0d` | `2f10` | 3519 -> 4143 |  |
| 198 | dfe_rcv1 | `0x63e1c544` | `0x03e1c544` | 2 | `bf0d` | `2f10` | 3519 -> 4143 |  |
| 199 | dfe_rcv1 | `0x63e1c574` | `0x03e1c574` | 2 | `bd0d` | `2d10` | 3517 -> 4141 |  |
| 200 | dfe_lnkw10 | `0x63e1ca44` | `0x03e1ca44` | 2 | `b10d` | `2110` | 3505 -> 4129 |  |
| 201 | timing_rom_ntsc | `0x63e21204` | `0x03e21204` | 4 | `44030000` | `c3020000` | 836 -> 707 |  |
| 202 | timing_rom_ntsc | `0x63e21208` | `0x03e21208` | 4 | `b6060000` | `ee070000` | 1718 -> 2030 |  |
| 203 | timing_rom_pal | `0x63e21654` | `0x03e21654` | 4 | `37030000` | `b8020000` | 823 -> 696 |  |
| 204 | timing_rom_pal | `0x63e21658` | `0x03e21658` | 4 | `b6060000` | `ee070000` | 1718 -> 2030 |  |
| 205 | timing_rt_pal | `0x64200d10` | `0x04200d10` | 4 | `37030000` | `b8020000` | 823 -> 696 | runtime RAM table (0 in image; write after boot) |
| 206 | timing_rt_pal | `0x64200d14` | `0x04200d14` | 4 | `b6060000` | `ee070000` | 1718 -> 2030 | runtime RAM table (0 in image; write after boot) |
| 207 | timing_rt_ntsc | `0x64200d88` | `0x04200d88` | 4 | `44030000` | `c3020000` | 836 -> 707 | runtime RAM table (0 in image; write after boot) |
| 208 | timing_rt_ntsc | `0x64200d8c` | `0x04200d8c` | 4 | `b6060000` | `ee070000` | 1718 -> 2030 | runtime RAM table (0 in image; write after boot) |
| 209 | timing_derived_pal | `0x64201b3c` | `0x04201b3c` | 1 | `26` | `20` | 38 -> 32 | runtime RAM table (0 in image; write after boot) |
| 210 | timing_derived_ntsc | `0x64201b6c` | `0x04201b6c` | 1 | `26` | `20` | 38 -> 32 | runtime RAM table (0 in image; write after boot) |
| 211 | reglist | `0x646f04e2` | `0x046f04e2` | 1 | `17` | `1b` | 23 -> 27 |  |
| 212 | reglist | `0x646f0662` | `0x046f0662` | 1 | `04` | `00` | 4 -> 0 |  |
| 213 | reglist | `0x646f067a` | `0x046f067a` | 1 | `11` | `15` | 17 -> 21 |  |
| 214 | reglist | `0x646f13ca` | `0x046f13ca` | 1 | `75` | `3d` | 117 -> 61 |  |
| 215 | reglist | `0x646f13e2` | `0x046f13e2` | 1 | `01` | `00` | 1 -> 0 |  |
| 216 | reglist | `0x646f13fa` | `0x046f13fa` | 1 | `aa` | `e2` | 170 -> 226 |  |
| 217 | reglist | `0x646f1412` | `0x046f1412` | 1 | `06` | `07` | 6 -> 7 |  |
