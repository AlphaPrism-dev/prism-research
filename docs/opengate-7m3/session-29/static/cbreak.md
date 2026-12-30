# cbreak: why Mode C (kit test 22) gives no frames while the dev patch works

- Date: 2026-12-15 (session 29). Static analysis only. No QEMU, no Unicorn run, no USB, no camera. No input file was modified.
- Inputs: `av-cam.bin` 4.04 (`.../qemu-a7m3-4.04/data-e0791/av-cam.bin`, file offset = VA - `0x635C6000`);
  kit header `arcane-kit/.../K2_open_gate/helper/m3og_design.h` (m3kit2_v19; test 22 = index 21, re-parsed:
  629 bytes, same per-block counts as the v17 audit in `ILCE_7M3_OPENGATE_V17_ANALYSIS.md` 2.4).
- Scripts (all mine, read-only): `scripts_locales/sesion-29/static/scratch/cbreak/`
  `av.py` (loader/disasm), `dis_sync.py` (disassembler with literal resolution), `modes.py` (mode, column and timing
  tables), `reglist.py` (sensor table columns 14 vs 15), `kit.py` (kit header parser, test-22 byte map),
  `desc.py` / `subrec.py` / `ddiff.py` (front-end descriptor walk and list diff), `resid.py` (residuals with register
  names), `fe.py` (FE records and drive table). Outputs: `ddiff.txt`, `resid.txt`, `ptrs.json`.
- Tags: [O] observed in bytes or disassembly (VA and bytes given), [I] inferred, [3P] third-party kit claim.

## 0. Summary

1. **The two cases are not comparable. The dev patch does not touch the sensor or the front end.** [O] `0x635D6432`
   is the TBB jump table of a 7-way switch in `SyncRCCalc.cpp` (function `0x635D6230`, strings `CalcRC S`,
   `RcExpandClopInfo`, `Get EEFrame-CropFrame Ratio API(Imager API) Error`). The switch is on `[[ctx+8]+0x80]`.
   Case 0 stores ratio (16, 9); case 2 stores (3, 2). The patch sends case 0 to case 2. [I] The resize/crop (RC)
   stage then cuts a 3:2 window out of the unchanged 16:9 frame: 2160 x 1.5 = 3240 px wide, against 3242 measured.
   It stretches that window to 3840, so sx = (16/9)/(3/2) = 1.185 and sy = 1. This is a digital crop after the
   sensor, so it says nothing about the firmware building a sensor crop configuration. It fits QEMU, where no
   FE/DFE/APL value changed.
2. **If Mode C worked, it would show the same field of view as the dev patch.** [I] Mode C would cover about
   5056 x 3376 sensor pixels. The dev patch covers 3240/3840 of 6000 = 5062 px at the same 3376-row height. Mode C
   would only give about 18 % more horizontal samples (5056 -> 3840 instead of 3240 -> 3840 upscaled). Neither one
   is open gate.
3. **Sensor side.** [O] The sensor table columns 14 (drive 0x1f/0x89, 4K 24p) and 15 (drive 0x13, 4K 30p crop)
   differ in only **9 registers**. Test 22 copies 2 of them (`0x0001`, `0x023C`). The other 7 are all vertical:
   `0x0012`, `0x002C`, `0x002E` and the window `0x0728-0x072B` (373/1706 vs 665/1415). No sensor register holds
   HMAX or VMAX.
4. **Timing.** [O] Mode-timing record 28 (4K 24p) = HMAX 525 / VMAX 2860 at 72 MHz, which is 7.29 us per line and
   47.952 Hz. Record 26 (crop) = HMAX 440 / VMAX 2730, which is 6.11 us and 59.94 Hz. These are the kit's
   "7.3 vs 6.1 us". Test 22 keeps the 4K 24p values everywhere: the SGC0 sync generator, the transfer pair
   836/1718 and the runtime copies. [I] The sensor is a timing slave and gets a longer line than its crop mode
   needs. On its own this is probably tolerated.
5. **Front end (DFE).** [O] After test 22, **152 u16 words** of the 4K 24p descriptor tree still differ from the
   crop descriptor tree. About 90 are vertical counts that the kit keeps on purpose. About 45 are
   "active width + constant" horizontal totals and positions, which fit the kept line period. **The rest are real
   gaps**, in four classes:
   - (a) the per-sync-mode DFE programs. In the crop mode they are structurally different: an extra second receiver
     program at sync-record `+0x14`, and a 0x230-byte program at `+0x1C` instead of a 4-register one.
   - (b) the horizontal start offsets, all 8 units smaller in crop: 74->66, 64->56, 33->25, 98->80, 34->24.
   - (c) the horizontal origin of the window, x 0/2 -> 128, in the slot `+92` list and the drive-table row.
   - (d) one width pair in each FE record (3016/3008 -> 2512) and the size-table width 6000 -> 5012.
6. **Most likely failure mechanism** [I, medium-low]: the DFE chain never finishes a frame, so the frame-memory
   ports never write. Test 22 switches the sensor to readout mode 0x18, whose line has a different horizontal layout
   (the crop mode's own DFE program starts every window 8 units earlier and uses different per-sync-mode programs).
   But the DFE still runs the 4K 24p receiver/link/sync programs with only the widths swapped. Each capture window
   then ends about 8 units after the last active word of the mode-0x18 line. The sync programs (link-generator
   registers `0xFC0A1304-0x13EC`, `0xFC0A1C00-0x1C7C`, second receiver) are those of a different mode. The kit's
   own camera history (tests 12-17) shows that one DFE window out of step with its next stage freezes the chain.
   A frozen chain plus the new 5056 stride on ports 5/6 explains the symptom:
   - a static diagonal shear, because a stale buffer is read at the new stride;
   - in two halves, because port 5 = left (x 0, width 2432) and port 6 = right (x 2432, width 2624);
   - identical in every frame.
7. For the real goal (more rows), the lesson is [I]: do not take the sensor mode byte from one column and the
   geometry and timing from another. Keep the 4K 24p mode byte (0x16) and its own horizontal layout, and change only
   the vertical chain coherently (test-24 style). Raise the timing (record 28 and its runtime copies) instead of
   shortening the line period.

## 1. The dev patch decoded (SyncRCCalc)

[O] Function `0x635D6230` (`push.w {r4-r11,lr}; sub sp,#0x1FC`). Strings via `add r0,pc`:
`0x63F1F391 "CalcRC S"`, `0x63F1F39A "RcExpandClopInfo: MagFocus[%u] ExpFocusMode[%u] Ratio[0x%X]"`,
`0x63F1F3D6 "Get EEFrame-CropFrame Ratio API(Imager API) Error %x"`, `0x63F1F27D "SyncRCCalc.cpp"`.

```
635d6424: a368       ldr r3,[r4,#8]
635d6426: d3f88030   ldr.w r3,[r3,#0x80]      ; selector 0..6
635d642a: 062b       cmp r3,#6 ; bhi -> FATAL SyncRCCalc.cpp:0x1c1
635d642e: dfe803f0   tbb [pc,r3]
635d6432: 14 1b 0e 24 2d 33 3c 00             ; <- dev patch: u16 0x1B14 -> 0x1B0E (tbb[0] 0x14 -> 0x0e)
case0 635d645a: [sp+0x4c]=1, [sp+0x9c]=0x10, [sp+0x9e]=9      (16:9)
case1 635d6468: [sp+0x4c]=0, [sp+0x9c]=4,    [sp+0x9e]=3      (4:3)
case2 635d644e: [sp+0x4c]=2, [sp+0x9c]=3,    [sp+0x9e]=2      (3:2)   <- case 0 now lands here
case3 635d647a: 3, 16, 6 ; case4 635d648c: 5, 1, 1 ; case5 635d6498: 6, 15, 9 ; case6 635d64aa: 4, 17, 9
```

- `sp+0x28` is a 0xBC-byte RC struct, copied in by `blx 0x63AD2A58` from the default that `0x63960A88` returns.
  `+0x24` = ratio id and `+0x74/+0x76` = ratio numerator/denominator, so case 0 becomes id 2, (3,2) [O for the
  stores; I for the field names]. The struct goes to `0x63D45756` / `0x63D4572A` with `r5+0xCC` (the RC output).
- [I] Read as an aspect-ratio selector, the measured result is exact: 3:2 of 3840x2160 at full height = 3240 wide,
  against the measured 296..3538 (3242), and x1.185 = 32/27. The patch changes no FE record, DFE list, sensor
  register or timing word. This agrees with the QEMU observation that the patch changed none of the probed FE/DFE/APL
  values.
- Consequence: "the firmware built a coherent crop configuration from one value" means only that the RC stage
  accepts another output aspect. It is no evidence about sensor-mode mixing.

## 2. Complete stock-vs-crop data set

### 2.1 Mode index, sensor column, timing [O]

Tables: driver modes `0x63E20978` (47 u32), column `u32[0x63E20220 + i*8]`, mode-timing A
`0x63E20F58 + i*0x18` (6 u32), PAL A `0x63E213C0 + i*0x18`.

| idx | drive | column | A record | HMAX | VMAX | pair 2 (`+0x0C`,`+0x10`) | line time | frame rate |
| ---: | :--- | ---: | :--- | ---: | ---: | :--- | :--- | :--- |
| 28 | 0x1f (4K 24p, 59.94 system) | 14 | `0x63E211F8` = `0d 02 00 00 2c 0b 00 00 00 00 00 00 44 03 00 00 b6 06 00 00` | 525 | 2860 | 836, 1718 (`0x63E21204`, the kit's `timing_rom_ntsc`) | 7.29 us | 47.952 Hz (2 x 23.976) |
| 27 | 0x89 (4K 24p, 50 system) | 14 | `0x63E211E0` = 1,1,0,0 (placeholder); PAL A row 27 `0x63E21648` = 525, 2740, ..., 823, 1718 | 525 | 2740 | 823, 1718 | 7.29 us | 50.0 Hz |
| 26 | 0x13 (4K 30p crop) | 15 | `0x63E211C8` = `b8 01 00 00 aa 0a 00 00 00 00 00 00 20 03 00 00 93 05 00 00` | 440 | 2730 | 800, 1427 | 6.11 us | 59.94 Hz |

- Clock `0x63E4E79C` = 72 MHz. 525/72 = 7.29 us and 440/72 = 6.11 us: the kit's 7.3 vs 6.1 us [3P confirmed].
- Pair 2 is the DFE transfer timing. 836 x 1718 pairs = 3436 output lines at 11.6 us (kit v11 "11.6 us"). Crop:
  800 x 1427 = 2854 lines. These match `dfe_trs` (`0xFC0A1520` = (3436, 835) vs (2854, 799)).
- Runtime copies made at boot [O addresses, values runtime]: T14 row 28 `0x64200D20` (+0x08 HMAX, +0x68 pair 2;
  kit `T14_HMAX_OFF 8`) and `rt_t18[28]` `0x641FF298` (crop: T14 row 26 `0x64200C30`, `rt_t18[26]` `0x641FF230`).
  SGC0 is programmed as `((H-1)<<16)|(V-1)` at `0xFC0A1120` (map doc).
- [O] Test 22 writes none of this (`timing_*`, `dfe_trs`, T14, rt_t18 are not in its 629 bytes).

### 2.2 Sensor register table, column 14 vs 15 [O]

Table `0x646F0320`, 229 rows `{u32 &entry.value, u8 value[20]}`; register = u16 at `ptr - 2`. Only 9 rows differ:

| reg | cell (col 14) | col 14 (4K24p) | col 15 (crop) | test 22 | class |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `0x0001` | `0x646F034A` | `16` | `18` | **writes `18`** | readout mode byte |
| `0x023C` | `0x646F0AFA` | `30` | `6d` | **writes `6d`** | unknown; `0x30` only in col 14, `0x6d` in all others |
| `0x0012` | `0x646F04E2` | `17` | `13` | stock | vertical block (= `0x002E` + 6 in cols 0/14/15/16) |
| `0x002C` | `0x646F0662` | `04` | `08` | stock | vertical block start (sum with `0x002E` = 21 in cols 0/14/15) |
| `0x002E` | `0x646F067A` | `11` | `0d` | stock | vertical block count |
| `0x0728/29` | `0x646F13CA`/`E2` | `75 01` (373) | `99 02` (665) | stock | window start (line pairs) |
| `0x072A/2B` | `0x646F13FA`/`0x646F1412` | `aa 06` (1706) | `87 05` (1415) | stock | window count (3412 vs 2830 rows) |

- No other register differs, including the timing group `0x0081-0x008A`, `0x0571-0x0578` and the pulse blocks
  `0x0429-0x05D8`. No register carries 525/440 or 2860/2730.
- [I] So the horizontal crop is chosen only by `0x0001` (plus `0x023C`), and the line timing comes from outside
  (XHS/XVS from SGC0). This fits the map doc: the sensor is never sent VMAX.
- [O] Arithmetic: 4K 24p reads rows 746..4158, crop 1330..4160. Both end at the same sensor row (about 4159). This
  agrees with the kit's v7-v9 camera result: the valid data ends at the stock last row, whatever the count register
  says.

### 2.3 FE descriptor trees (DFE) [O]

Descriptors are 0xCC bytes with three 0x24-byte sync-mode records (pointers at `+0xC0/+0xC4/+0xC8`):

- 4K 24p, 59.94 system: `0x646EEED0` (flag 0x101). Sync records `0x646EFCE4`, `0x646EEEAC`, `0x646EF4C4`
  (pointers at `0x646EEF90` = `e4 fc 6e 64 ac ee 6e 64 c4 f4 6e 64`).
- 4K 24p, 50 system: `0x646EF4E8` (flag 0x100). Same sync records and the same lists except trs.
- Crop: `0x646EFC18` (flag 0x1). Sync records `0x646EF94C`, `0x646EF6A4`, `0x646EFFB4` (pointers at `0x646EFCD8` =
  `4c f9 6e 64 a4 f6 6e 64 b4 ff 6e 64`).
- Sync-mode record layout: `{0, 0, ptr link-window ch0, ptr link-window ch1, mask, ptr +0x14, 0, ptr +0x1C, 0}`.

Every list is a `{u32 register, u32 value}` program ending in reg 0, for example rcv0 `0xFC0A1208..0x12C0`,
link `0xFC0A13xx`, image `0xFC0A14xx/1Dxx/1Exx`, trs `0xFC0A15xx`, l54 `0xFC0991xx`; ch1 = `+0x1000`. The full
diff is in `scratch/cbreak/ddiff.txt` (words) and `resid.txt` (with register names).

| slot | stock list | crop list | words differ | left by T22 | of which vertical (kept by design) | real residuals |
| :--- | :--- | :--- | ---: | ---: | ---: | :--- |
| +4 rcv0 | `0x63E1B2CC` | `0x63E173B8` | 10 | 7 | 4 | `0x1220`hi 812/684, `0x126C` 788,796/660,668, `0x12B0`lo 74/66 |
| +8 rcv1 | `0x63E1C500` | `0x63E186E4` | 13 | 6 | 4 | `0x2220`hi, `0x226C` (same values) |
| +12 lnk0 | `0x63E1AB1C` | `0x63E16670` | 18 | 11 | 4 | `0x1320`hi/`0x1324` 853/724, `0x1368-0x1374` 844,838,807,844 / 715,709,678,715, **`0x1378`lo 98/80** |
| +16 lnk1 | `0x63E1BA4C` | `0x63E176E0` | 18 | 11 | 4 | ch1 908/747, 899,893,862,899 / 738,732,701,738, **`0x2378`lo 98/80** |
| +28 img0 | `0x63E16A38` | `0x63E1BFD0` | 39 | 25 | 14 | 858/729 (x5), 854/725, 857/728, 825/696, 828,832/699,703, 815/686, **`0x1450`lo 34/24**, **`0x1D14`hi 324/606** |
| +32 img1 | `0x63E17AB4` | `0x63E19224` | 34 | 25 | 13 | ch1 913/752 (x5) ..., **`0x2450`lo 34/24**, **`0x2D14`hi 324/606** |
| +40 of0 | `0x63E17570` | `0x63E1BC44` | 7 | 5 | 3 | `+0x94` u32 frame total recomputed by T22 (79 x 3437 - 1), consistent |
| +60 mux0 | `0x63E1BF00` | `0x63E1F334` | 4 | 2 | 0 | `+0x1C` u32 recomputed by T22 (3426 x 632), consistent |
| +76 trs | `0x63E19CC8` | `0x63E1E620` | 4 | 4 | 2 | `0x1520`hi period 835/799, `0x1524` 635/599 (= period - 200): timing |
| +88 l54 | `0x63E1B1B4` | `0x63E194C4` | 8 | 4 | 0 | **`0xFC099120/12C/134/13C` lo 33/25** |
| +92 (unnamed) | `0x63E4DD4C` | `0x63E4DD1C` | 4 (+2 in 2nd window) | all | - | **window `(x 0, y 4, w 1520, h 34)` -> `(128, 8, 1264, 26)`; 2nd `(260,6,1008,30)` -> `(240,10,1040,22)`** |
| +96/100/112 ports | `0x63E1ADF4/BD0C/7974` | `0x63E18FDC/A130/AA48` | 3/4/3 | 1 each | 1 each | none (lines 3437 kept) |
| sync1 +8/+C | `0x63E1CA38`/`0x63E18C54` | `0x63E163F0`/`0x63E17048` | 3/3 | 2/2 | 1/1 | **`0x1350`/`0x2350` lo 64/56** |
| sync1 +14 | NULL | **`0x63E1E87C`** | - | - | - | **second receiver program (0x1208-0x12C0: 1229 lines x 381, `0x126C` 407/415, `0x12B0` 74/83)** |
| sync1 +1C | `0x63E1AA20` (4 regs `0x1350-0x135C`) | **`0x63E1DE60` (70 regs `0x1304-0x13EC`, `0x1C00-0x1C7C`, 0x230 B)** | all | all | - | **different program** |
| sync2 +8 | `0x63E1859C` | `0x63E197AC` | 2 | 2 | 0 | **`0x135C` (37,759)/(29,631)** (T22 fixed this word only in sync3) |
| sync2 +14 | NULL | **`0x63E1E9C4`** | - | - | - | **second receiver program (1183 x 259)** |
| sync2 +1C | `0x63E18C7C` (4 regs) | **`0x63E19920` (70 regs)** | all | all | - | **different program** |
| sync3 +8/+C | `0x63E18FFC`/`0x63E1C208` | `0x63E1A220`/`0x63E17520` | 5/3 | 2/2 | 1/1 | **`0x1350`/`0x2350` lo 64/56** |
| sync3 +1C | `0x63E1BCE4` | `0x63E19DE8` | 6 | 6 | 0 | **`0x1350` off/(50,16), `0x1354` off/(1169,519), `0x135C` (38,759)/(26,519)** |

[O] Pattern of the "active width + k" words: every one is the list's own active width plus the same constant in both
modes:
- rcv: 762+50 = 812 / 634+50 = 684; +26/+34 -> 788/796 vs 660/668;
- lnk0: 763 + 90/81/75/44;
- lnk1: 818 + 90/81/75/44;
- img0: 763 + 95/91/94/62/65/69/52;
- img1: 818 + 95/91/94/62/65/69/52.

[I] They are horizontal totals/positions behind the active region (blanking). Test 22 leaves them at stock, which
lengthens the blanking at an unchanged line period. That is consistent with the kept 525-clock line, so they are
**not** ranked as gaps. The start offsets are different: in crop they are **8 units smaller** (74->66, 64->56,
33->25), and 98->80 and 34->24 also drop. That is a property of the sensor mode's line layout, not of the width.

### 2.4 FE window records (camera core) [O]

Records at `0x63E0A318 + n*0x540`. 4K 24p uses 10 (`0x63E0D798`) and 26 (`0x63E12B98`); crop uses 20 (`0x63E10C18`)
and 2 (`0x63E0AD98`).

- After test 22: rec 10 still differs from rec 20 in 139 words, and rec 26 from rec 2 in 135. Almost all are heights
  (3426/2852, 3392/2828, 3376/2820, 2388/2384 family, step `+0x20E` 5818/4858, 1711/1429, 848/707), which the kit
  keeps on purpose.
- Non-height residuals:
  - **`+0x14` and `+0x1C` = 3016 (rec 10) / 3008 (rec 26) vs 2512.** The words are laid out as (w,h) pairs:
    `+0x10/+0x12` = (3156, 3376), which test 22 sets to (2746, 3376); `+0x14/+0x16` = (3016, 3392) and
    `+0x1C/+0x1E` = (3016, 3392) stay. Bytes at `0x63E0D7A8`: `54 0c 30 0d c8 0b 40 0d 00 00 00 00 c8 0b 40 0d`.
    This is a width the kit did not copy. It belongs to the same class as its own v17 fix (`+0x264` 3012->2512).
  - rec 10: `+0x84` 0/16, `+0x3D0` 0/1, `+0x3D4` 0/3, `+0x512` 6/7, `+0x120` 1/0.
  - rec 26: `+0x3D2` 0/1, `+0x3D6` 0/679, `+0x4FC` 6/2, `+0x120` 1/0.
  - Roles unknown. Several were deliberately reverted by v17 (BX-F004/F013) [3P].

### 2.5 Drive table row and size table [O]

- `dfe_drv` row `0x63E15610` vs crop row `0x63E156D0`: 24 words still differ. Non-height ones:
  - `+0x00` **2 / 128** (x origin);
  - `+0x04` 4/8 and `+0x0C` 34/26 (y origin/height, vertical);
  - `+0x30/+0x50` 98/80;
  - `+0x38/+0x58` 64/56;
  - `+0x6C` 240/120;
  - `+0x70/+0x94` 34/24.
  - The row start `[2,0,4,0,1516,0,34]` vs `[128,0,8,0,1264,0,26]` is the same window as slot +92, in 4-px units
    (1520 x 4 = 6080, 1264 x 4 = 5056, 128 x 4 = 512 = (6080-5056)/2: a centred crop). Test 22 writes the width
    (1516->1264) with the stock origin x = 2.
- Size table `0x63E21840 + idx*0x4C` (the kit's `size_rom_ntsc` = row 28 +0x3C):
  - row 28 `0x63E22090` u32: `3,1,0,0,0,0, 12, 6000, 12, 56, 6, 0, 22, 12, 8, 3376, 8, 8, 1`;
  - row 26 `0x63E21FF8`: `3,1,0,0,0,0, 6, 5012, 6, 32, 6, 0, 22, 2, 4, 2820, 4, 0, 1`.
  - Horizontal words left stock: `0x63E220A8` 12/6, **`0x63E220AC` 6000/5012**, `0x63E220B0` 12/6,
    `0x63E220B4` 56/32. The runtime copy lives in T14 row 28 (`0x64200D20 + 0x14 + offset`; RAM, built at boot).
- Descriptor D `0x63E22724 + idx*0x24`: rows 26/27/28 are identical. No gap.

## 3. Ranked list of sites test 22 does not apply

Ranking = my estimate of how likely each one is to stop frame delivery, from the kit's own camera rule ("a generator
whose window/frame disagrees with the next one freezes the chain", tests 12-17 [3P]) and from whether the word is
mode geometry (must follow the sensor mode) or line timing (must follow the kept 525/2860).

| # | Site (VA) | 4K24p stock | crop value | role | why it matters |
| ---: | :--- | :--- | :--- | :--- | :--- |
| 1 | sync-record programs: `+0x1C` of `0x646EFCE4`/`0x646EEEAC`/`0x646EF4C4` -> lists `0x63E1AA20`, `0x63E18C7C`, `0x63E1BCE4` | 4-register programs on `0xFC0A1350-0x135C` | `0x63E1DE60`, `0x63E19920` (70 regs each: `0xFC0A1304-0x13EC`, `0x1C00-0x1C7C`), `0x63E19DE8` | per-sync-mode DFE program at DrvSgc0Start [I] | the crop mode reprograms the link-generator range and a `0x1Cxx` block that the 4K 24p mode never writes; nothing in test 22 covers it |
| 2 | sync-record `+0x14` (`0x646EFCF8`, `0x646EEEC0`) | NULL | `0x63E1E87C`, `0x63E1E9C4` | second receiver program (`0xFC0A1208-0x12C0`: 1229x381, 1183x259) [I] | a receiver configuration that exists only in the crop mode |
| 3 | horizontal start offsets: rcv0 `0x63E1B3C8` (`0xFC0A12B0`lo); lnkw `0x63E1CA3C`, `0x63E18C58`, `0x63E19000`, `0x63E1C20C` (`0x1350`/`0x2350`lo); l54 `0x63E1B1E0`, `0x63E1B1F0`, `0x63E1B200`, `0x63E1B210`; lnk `0x63E1ABB8`, `0x63E1BAE8` (`0x1378`/`0x2378`lo); img `0x63E16A9C`, `0x63E17B18` (`0x1450`/`0x2450`lo) | 74; 64; 33; 98; 34 | 66; 56; 25; 80; 24 | first active word / window start per generator [I] | mode 0x18 starts its line earlier; with stock starts plus crop widths every window ends about 8 units past the mode-0x18 active data |
| 4 | sync2 link window `0x63E185B8`/`0x63E185BA` (`0xFC0A135C`) | 37, 759 | 29, 631 | link window for the image generator, sync mode 2 | test 22 changed the same word in sync mode 3 only; if 4K 24p uses sync mode 2 on any path, the window is wider than the 634-wide image (a mismatch of the kind that froze tests 12-17) |
| 5 | slot +92 list `0x63E4DD4C` (`+4` x, `+6` y, `+8` w, `+0xA` h; 2nd window at `+0x10`) | x 0, y 4, w 1520, h 34; 260, 6, 1008, 30 | 128, 8, 1264, 26; 240, 10, 1040, 22 | full-sensor-referenced window in 4-px units (consumer not traced) [I] | a unit that expects 1520 units per line on a 1264-unit line may never finish its line; at least its x origin is wrong by 512 px |
| 6 | `dfe_drv` `0x63E15610` `+0x00` | 2 | 128 | x origin of the readout in full-sensor coordinates | width moved to crop, origin not; calibration that uses absolute sensor x (defects, shading, PDAF) would be misplaced by about 504 px |
| 7 | FE rec 10 `0x63E0D7AC`, `0x63E0D7B4`; rec 26 `0x63E12BAC`, `0x63E12BB4` | 3016 / 3008 | 2512 | width half of a (w,h) pair | same class as the kit's v17 fix; affects the camera core, not delivery |
| 8 | size table row 28 `0x63E220A8/AC/B0/B4` (+ T14 row 28 runtime copy) | 12, 6000, 12, 56 | 6, 5012, 6, 32 | readout width + margins | camera-core input size; the kit showed the height word of the same row did not set the last row, so a low effect on delivery is expected |
| 9 | FE small words: rec 10 `+0x84`, `+0x120`, `+0x3D0`, `+0x3D4`, `+0x512`; rec 26 `+0x120`, `+0x3D2`, `+0x3D6`, `+0x4FC` | 0,1,0,0,6 / 1,0,0,6 | 16,0,1,3,7 / 0,1,679,2 | unknown; part of them reverted on purpose by v17 [3P] | low |
| 10 | image `0xFC0A1D14`/`0x2D14` hi: `0x63E16AEE`, `0x63E17B6A` | 324 | 606 | unknown | low |
| - | timing set, kept by design: A rec 28 `0x63E211F8/FC` (525/2860), pair `0x63E21204/08` (836/1718), PAL `0x63E21654`, trs `0x63E19CE6` (835), `0x63E19CEC` (635), T14 row 28, `rt_t18[28]` | 525/2860, 836/1718 | 440/2730, 800/1427 | SGC0 XHS/XVS, transfer | consistent with each other and with the "width + k" totals; the sensor gets a longer line than its native 6.11 us |
| - | sensor vertical set, kept by design: `0x646F04E2`, `0x646F0662`, `0x646F067A`, `0x646F13CA/E2/FA`, `0x646F1412` | 0x17, 4, 17, 373, 1706 | 0x13, 8, 13, 665, 1415 | vertical blocks and window | self-consistent with col 14, but never combined with mode 0x18 by the firmware |
| - | "active width + k" totals (rcv `0x1220`/`0x126C`, lnk `0x1320-0x1374`, img `0x1420-0x1470`, `0x1Dxx`, `0x1Exx`), 45 words | width + const | crop width + const | blanking/totals | consistent with the kept line period; changing them alone would shorten the generators' lines under an unchanged XHS |

## 4. Failure mechanism

**Most likely [I, medium-low]: the DFE front end never completes a frame in the mixed configuration, so ports 5/6/9
are never written.**

- Mode C (test 22) puts the sensor in readout mode 0x18. This is not "4K 24p with a narrower line": in the
  firmware's own crop mode the DFE uses
  - its own start offsets (8 units earlier on every generator),
  - its own origin (x 128 in a 1520 grid),
  - its own per-sync-mode programs (a second receiver program and a 70-register link program, instead of a
    4-register one).
- Test 22 keeps all of those at the 4K 24p (mode 0x16) values and swaps only the active widths. It also swaps the
  link-window width in sync records 1 and 3, but not in sync record 2.
- On the camera, one window out of step with the next generator stops the chain without a reboot, because the kit's
  bit 0x40 suppresses the S-Ele forced exception. Tests 12-17 froze from a single unraised link window [3P].
- The display and encoder then read the last (stale) port buffers with the new stride 5056 and the new x-offsets
  (port 5 x 0, width 2432; port 6 x 2432, width 2624). This gives a fixed diagonal shear in two halves, the same in
  every frame and with no scene content. This matches the hardware observation.

**Less likely [I, low]: the sensor itself outputs nothing usable.**

- Mode 0x18 runs at XHS 525 instead of 440 and with the col-14 vertical window (1706 pairs instead of 1415).
- A slave-mode sensor normally tolerates a longer line and a frame inside its VMAX, and the two modes end on the same
  sensor row (about 4159). So this is ranked second.
- It cannot be excluded: `0x023C` (`0x30` only for 4K 24p) and the block registers `0x002C/0x002E` are coupled to the
  mode in ways that were not decoded.

**Not the cause [O/I]:**
- the recomputed frame totals (`of0 +0x94`, `mux0 +0x1C`), which are arithmetically consistent;
- the transfer `+0x24` (period - 200), which is timing kept with the period;
- the ports' line count;
- the dev-patch path, which does not touch this machinery at all.

What would separate the hypotheses (static or emulator only, for a later step):
1. QEMU under Mode C: log `DrvSgc0Start ... syncMode%d` (gate `0x6404D243`) to learn which sync record 4K 24p uses.
2. Log the DFE generator status registers after the switch (kit "status print": which generator stopped and at which
   line/column). A stop at a column, not a line, would confirm the horizontal mechanism.
3. Find the consumer of descriptor slot +92 and of sync-record `+0x14`/`+0x1C` (not traced here). The generic copier
   `0x637AD7B0..0x637AD892` (writes `regbase+0xA5120..0xA5188`) is **not** it.

## 5. Consequences for the full-height goal

- The dev patch shows that the RC stage takes another output aspect from one selector value (`[ctx+0x80]`, TBB at
  `0x635D6432`). It does not need more sensor rows. For open gate, the barrier is still the vertical readout chain
  (test 24 / Mode A1), not the RC.
- Mode C fails from a cross-column mix. A1/A3 keep the 4K 24p mode byte (`0x16`) and the 4K 24p horizontal layout,
  so the class-1/3/5/6 gaps above do not apply to them. Their risk is vertical consistency: the same freeze rule on
  line counts, plus the runtime copies (T14/`rt_t18`) and the SGC0 VMAX, which test 24 leaves at 2860.
- Test 24 shortens the line period (836 -> 707) to keep the frame time. Alternative [I]: keep the line period and
  raise VMAX/frame time. Record 28 runs at 47.952 Hz (2 x 23.976). Whether one or two sensor frames make one 24p
  frame is not settled, so the budget for extra rows at 525 clocks is open.

## 6. Limits

- The roles of the DFE registers are inferred from value patterns. The sync-mode semantics and the slot-+92 consumer
  were not traced.
- The drive -> descriptor mapping (`0x646EFC18` = drive 0x13) stays [I], as in VERIFY_A1. Its geometry
  (5056 x 2852, 2855-line ports, 2854/799 transfer = A rec 26) agrees with A record 26.
- Runtime tables (T14, `rt_t18`, `rt_t10`, `0x6460BD5C/66`) are zero in the file. Their row addresses are given;
  their values are not checkable statically.

## Verification

Adversarial re-check, 2026-12-15, static only (no QEMU, no USB, no input file modified). All values re-read from
`av-cam.bin` (offset = VA - `0x635C6000`) and the kit header `m3og_design.h` with new scripts that do not import the
report's own code: `scratch/vcb/av.py` (loader + capstone), `prog.py` ({reg,val} list walker), `kit22.py` (independent
PATCHES parser; test 22 = index 21 gives **629 bytes**, test 24 = index 23 gives 419 bytes).

### Claims

| # | claim (short) | verdict | notes |
| ---: | :--- | :--- | :--- |
| 1 | dev patch = RC aspect selector, case 0 (16:9) -> case 2 (3:2) | **confirmed** | [O] `0x635D6424: a3 68 d3 f8 80 30 06 2b 05 d8 df e8 03 f0` = `ldr r3,[r4,#8]; ldr.w r3,[r3,#0x80]; cmp r3,#6; bhi; tbb [pc,r3]`; table `0x635D6432` = `14 1b 0e 24 2d 33 3c 00`. Targets: 0x6432+2*0x14 = `0x635D645A` (r3=1, `strh 0x10`->[sp+0x9c], 9->[sp+0x9e]), 0x1B -> `0x635D6468` (0,4,3), 0x0E -> `0x635D644E` (`movs r3,#2; movs r7,#3; str r3,[sp,#0x4c]; strh.w r7,[sp,#0x9c]; b 0x635D64B6` which stores r3=2 to [sp+0x9e]). Cases 3-6 as reported. Strings at `0x63F1F27D`, `0x63F1F391`, `0x63F1F3D6` match. `blx 0x63AD2A58` with `add r0,sp,#0x28` at `0x635D633C` and `bl 0x63960A88` at `0x635D6334` present. Extra [O]: the same selector `[ctx+0x80]` is re-read at `0x635D64F0` (`cmp r0,#4; tst 0x17` bitmask) **after** the switch, and that read is not affected by the patch: only the stored ratio changes, which supports "RC-only". "Not a sensor crop" stays [I] (supported by QEMU and by no FE byte changing). |
| 2 | Mode C and dev patch = same FOV (~5056 x 3376) | **confirmed (approx.), with a correction** | Arithmetic right (3240/3840 x 6000 = 5062). But 5056 is the **port stride** (`0x63E18FDC` u16 = 5056, stock 6080), not the active width. The analogous stock pair is 6080 stride / 6000 active (size row 28 `+0x1C` = 6000); crop size row 26 `0x63E21FF8+0x1C` = **5012** (margins 6/6). So Mode C's active width is ~5012-5024 sensor px, i.e. about 1 % narrower than the dev patch's ~5062. Conclusion ("neither is open gate", same FOV within ~1 %) unchanged. |
| 3 | only 9 sensor registers differ col 14 vs 15; T22 copies 2, other 7 vertical | **confirmed** | [O] Table `0x646F0320`, 229 rows x 24 B (ends `0x646F1898`); diff gives exactly 0x0001 (16/18 at `0x646F034A`), 0x0012 (17/13), 0x002C (4/8), 0x002E (0x11/0x0D), 0x023C (0x30/0x6D at `0x646F0AFA`), 0x0728/29 (373/665), 0x072A/2B (1706/1415). Kit T22 writes only `0x646F034A` 0x16->0x18 and `0x646F0AFA` 0x30->0x6D in this block. Patterns `0x12 = 0x2E + 6` and `0x2C + 0x2E = 21` hold. No adjacent register pair (LE or BE) in col 14/15 equals 525/440/2860/2730. "Vertical" for 0x0012/0x002C/0x002E is [I], not [O] as tagged. |
| 4 | rec 28 = 525/2860, rec 26 = 440/2730; T22 keeps 4K24p timing | **confirmed** | [O] `0x63E211F8` = (525, 2860, 0, 836, 1718, 0); `0x63E211C8` = (440, 2730, 0, 800, 1427, 0); rec 27 = (1,1,0,...) placeholder; PAL `0x63E21648` = (525, 2740, ..., 823, 1718). Mode table `0x63E20978[26/27/28]` = 0x13/0x89/0x1F, column `0x63E20220+i*8` = 15/14/14. `0x63E4E79C` holds `48 00 48 00` (u16 72 twice): "72 MHz" is [I], but 525/72 MHz x 2860 = 20.85 ms = 47.95 Hz fits. Kit: T22 (index 21) has npatch 0 in `timing_rom_ntsc` (`0x63E21204`), `timing_rt_*`, `size_*`, `readout_*`, `dfe_trs_*`; none of its 629 bytes is in `0x63E20F58..0x63E21700`. |
| 5 | per-sync-mode programs structurally different; T22 does not touch them | **confirmed (bytes), with a material correction** | [O] Sync records exactly as reported (`0x646EEF90` = `e4 fc 6e 64 ac ee 6e 64 c4 f4 6e 64`; crop `0x646EFCD8`). Stock `+0x1C` `0x63E1AA20`/`0x63E18C7C` = 4 regs `0x1350-0x135C`; crop `0x63E1DE60`/`0x63E19920` = 70 regs (0x230 B, terminator at `0x63E1E090`/`0x63E19B50`); crop `+0x14` = `0x63E1E87C`/`0x63E1E9C4` (35 regs `0x1208-0x12C0`); sync3 `+0x14` NULL in both. No T22 byte in any of them. **Correction:** (a) the 70-register crop `+0x1C` programs use *exactly the same register set* as the slot +12 lnk0 list, which the stock 4K24p descriptor also writes (`0x63E1AB1C` writes 26 regs `0xFC0A1C00-0x1C7C`, e.g. `0x1C20`=(4,37), `0x1C2C`=(0,759)). The report's "a `0x1Cxx` block that the 4K 24p mode never writes" (sec. 3 row 1) is **refuted**. (b) They are not crop-geometry programs: 46/70 words equal crop lnk0, the rest encode a third geometry: `0x1344` = 1215 lines x **777** wide (sync1) and 1169 x 532 (sync2), totals `0x1320` hi 867/622 (= width + 90), extra windows `0x1394/0x139C` (506,513)/(514,521), `0x1384`=(37,759) i.e. the 4K24p link-window value. The second receiver programs are 1229 x 381 and 1183 x 259 (381 = 762/2, the 4K24p half width). So these sync modes describe some other sub-readout (role unknown), not "the mode-0x18 version" of the stock programs. |
| 6 | H start offsets 8 units smaller in crop; T22 leaves them stock | **confirmed (values), wording partly wrong** | [O] lo halves: `0x63E1B3C8` 74/66; `0x63E1CA3C`, `0x63E18C58`, `0x63E19000`, `0x63E1C20C` 64/56; `0x63E1B1E0/F0/200/210` 33/25; `0x63E1ABB8`, `0x63E1BAE8` 98/80; `0x63E16A9C`, `0x63E17B18` 34/24. T22 writes none of these lo halves, but **does** change the hi halves of the same words (`0x63E1B3CA` 109->91, `0x63E1ABBA` 7->4, `0x63E16A9E` 7->4, `0x63E1B1E2` 768->640, `0x63E1B1F2/202/212`). Only 3 of the 5 classes differ by 8 (98->80 is 18, 34->24 is 10). Counter-evidence to "a property of the mode-0x18 line layout": inside the crop mode's own programs the same registers take other values: crop sync1 second receiver `0x63E1E87C` has `0x12B0` lo = **74** (the stock value), crop sync2 second receiver has 0; crop `+0x1C` programs have `0x1378` lo 72 and 66 (not 80); rcv1 `0x22B0` lo is 0 in both modes. So these are per-program values, not one per-mode shift. |
| 7 | slot +92 list and drive row carry a centred crop origin (4-px units) T22 omits | **confirmed (bytes), list understated** | [O] `0x63E4DD4C` u16 = (1520,42, 0,4, 1520,34, 1520,42, 260,6, 1008,30, 1520,42, 0,4, 1520,34, 1520,42, 256,6, 1008,30); crop `0x63E4DD1C` = (1520,42, 128,8, 1264,26, 1520,42, 240,10, 1040,22, 1520,42, 260,6, 1008,30, 1520,42, 244,10, 1040,22). Each list is **4 entries** of 12 B, not 2: entries 3/4 also differ (stock (0,4,1520,34)/(256,6,1008,30) vs crop (260,6,1008,30)/(244,10,1040,22)); the report and lever 5 cover only entries 1-2. No T22 byte in `0x63E4DDxx`. Drive row `0x63E15610` u32 = (2, 4, 1516, 34, ...), crop `0x63E156D0` = (128, 8, 1264, 26, ...); T22 writes `0x63E15618/19` (1516->1264) only. Note stock drive row (x 2, w 1516) is not identical to slot +92 (x 0, w 1520) while crop is identical. "4-px units / centred" stays [I]; 128 x 4 = 512 = (6080-5056)/2 holds. |
| 8 | FE recs 10/26 keep a 3016/3008 width pair | **confirmed** | [O] `0x63E0D798` u16[0..15] = 3168,3426,0,34,3168,3392,12,42,3156,3376,**3016**,3392,0,0,**3016**,3392; bytes at `0x63E0D7A8` = `54 0c 30 0d c8 0b 40 0d 00 00 00 00 c8 0b 40 0d` as reported. Rec 26 `0x63E12B98` has 3008 at +0x14/+0x1C; crop recs 20/2 have 2512. T22 writes +0x10 (3156->2746) and +0x264 (3012->2512) but no byte of +0x14..+0x17 / +0x1C..+0x1F. Record addresses = `0x63E0A318 + n*0x540` hold. |
| 9 | "width + constant" totals consistent with kept line period, not gaps | **arithmetic confirmed; conclusion unverifiable** | [O] rcv 812=762+50 / 684=634+50, `0x126C` +26/+34; lnk0 +90/+81/+75/+44; img0 +95/+91/+94/+62/+65/+69/+52; lnk1/img1 with 818/657 likewise; even the crop sync `+0x1C` programs keep +90 (867=777+90). Two readings fit the bytes: "total tracks the line period" (stock 853/525 vs crop 724/440, both ratio ~1.6) or "total = width + fixed blanking" (then Mode C's 853 total at width 634 is a 219-unit blanking the firmware never uses). Not decidable statically. One non-vertical residual the report classed as vertical: crop rcv0 `0x125C` lo = **35695 = 0x8000 + 2927** (`0x63E1B340`, stock 3517, no flag; ch1 `0x225C` crop = 2927 without the flag). Bit 15 is a flag left at stock by T22 (resid.txt marks it "V"). |
| 10 | most likely failure = FE chain stall + stale buffers at new stride | **unverifiable** | Port bytes confirmed: p5 `0x63E1ADF4` (6080,0,0,2816,3437) -> T22 (5056,0,0,2432,3437); p6 `0x63E1BD0C` -> (5056,2432,0,2624,3437); p9 -> 5056. Mux `+0x1C` T22 = 3426 x 632 = 2165232. Weaknesses: the kit history (m3og.c levels 51-57) shows tests 12-17 froze on a **vertical** count (link generator stood at line 156 = 64+92) and "stood still after one frame", i.e. one real frame was shown; Mode C shows no scene at all, and no horizontal-window freeze has ever been observed. The horizontal-stall mechanism is extrapolated, not supported by an observed precedent; the "sensor outputs nothing usable" alternative (mode 0x18 with col-14 vertical block regs and 0x023C coupling) is not weaker on the static evidence. |

### Levers

| lever | verdict | notes |
| :--- | :--- | :--- |
| `0x635D6432` 0x1B14 -> 0x1B0E | **confirmed** | Bytes `14 1b`; 0x0E retargets case 0 to `0x635D644E` (3:2). Output-aspect selector only. |
| `0x646EEF90/94/98` composite sync records | **refuted (rationale)** | Pointer bytes correct. But the crop `+0x14/+0x1C` programs are not "crop programs with crop heights to swap": `+0x1C` rewrites the entire 70-register link generator (same set as lnk0 slot +12) to a 1215 x 777 / 1169 x 532 geometry, and `+0x14` adds a 1229 x 381 / 1183 x 259 receiver. Pointing 4K24p at them (even with vertical counts replaced) would overwrite the lnk0 values T22 sets (width 634) with 777/532 widths and their own windows. The statement "pointing straight at the crop records would also bring crop heights (2915)" is true only for the `+8/+C` link-window lists (`0x63E163F0` 0x1354 = (2915,634)); the `+0x1C` programs carry 1215/1169. Also: the NTSC and PAL 4K24p descriptors share the same three sync records, so editing records (instead of the descriptor pointers) would hit both. Which sync mode 4K24p uses is still unknown. |
| H start offsets (13 addresses) | **confirmed (addresses/values)** | All 13 lo halves read as stated (74; 64 x4; 33 x4; 98 x2; 34 x2) and are untouched by T22. Effect unverifiable; the "crop value" is not unique per register (crop programs also use 74 at 0x12B0 and 72/66 at 0x1378). |
| `0x63E185B8/BA` sync2 0x135C 37,759 -> 29,631 | **confirmed (bytes), effect doubtful** | `0x63E1859C` list: 0x135C value `0x02F70025` at `0x63E185B8` = (37,759); crop `0x63E197AC` = (29,631). T22 fixes the same word only in sync3 `+8` (`0x63E19018/1A`). But stock sync2 `+0x1C` (`0x63E18C7C`) also writes 0x135C = (26,519), and stock sync3 `+0x1C` (`0x63E1BCE4`, entry at `0x63E1BD00`) writes (38,759), also untouched by T22 (crop (26,519)). Which list runs last in a sync mode is unknown, so the lever may be overwritten or may be incomplete without `0x63E1BD00`. |
| slot +92 `0x63E4DD50..56`, `0x63E4DD5C..62`; drive `0x63E15610` | **confirmed (bytes), incomplete** | Offsets and stock values correct (x 0, y 4, w 1520, h 34; 260, 6, 1008, 30; drive x 2). The list has 4 entries; entries 3/4 (`0x63E4DD64..7A`) also differ from crop and are not covered. Drive row stock width 1516 (not 1520): proposed "x 128" + T22 width 1264 gives 128+1264+128 = 1520, consistent with crop. |
| FE rec 10/26 `0x63E0D7AC/B4`, `0x63E12BAC/B4` -> 2512 | **confirmed** | 3016,3016 / 3008,3008 as stated; crop 2512; untouched by T22. |
| size row 28 `0x63E220A8/AC/B0/B4` | **confirmed (bytes), incomplete** | Row 28 `0x63E22090` u32[6..9] = 12, 6000, 12, 56; crop row 26 = 6, 5012, 6, 32. PAL row 27 (`0x63E22044`, same 12/6000/12/56 at `0x63E2205C..68`) not listed. T14 runtime copy (`0x64200D20` + 0x14 + row offset, consistent with the kit's `size_rt_ntsc` `0x64200D70` = row +0x3C) is zero in the file. |
| VMAX `0x63E211FC` + T14/rt_t18 | **unverifiable** | `0x63E211FC` = 2860 (`2c 0b 00 00`) correct; HMAX 525 at `0x63E211F8`; test 24 pair (707, 2030) confirmed at `0x63E21204` (836x1718 = 1436248 vs 707x2030 = 1435210, same frame time) and test 24 does not touch VMAX. `0x64200D20` and `0x641FF298` are all zero in the file (runtime). Effect not modelled. |

### Net result

- The bytes and addresses in the report are accurate throughout; no wrong address was found.
- The dev-patch decode (claim 1, lever 1) holds.
- Three corrections matter for planning:
  1. The crop per-sync-mode `+0x1C`/`+0x14` programs are full link-generator / receiver reprogrammings to a third,
     smaller geometry (1215 x 777, 1169 x 532, 1229 x 381, 1183 x 259). The 4K24p mode *does* write the `0x1Cxx` block
     (through lnk0). Lever 2 as designed is unsound.
  2. The horizontal start offsets are not a uniform "8 units" mode property. The crop mode itself uses 74 in one
     receiver program.
  3. The failure mechanism (claim 10) has no horizontal precedent. The kit's freezes were vertical and still showed
     one real frame. It should stay at "hypothesis", ranked equal with "sensor outputs nothing usable".
- Minor issues: the active crop width is about 5012 (not 5056, which is the stride); the slot +92 lists have 4
  entries; the rcv0 `0x125C` bit-15 flag (crop 0x8000|2927) is a non-vertical residual left by test 22; PAL
  counterparts are missing from the size lever (row 27, `0x63E2205C..68`) and the VMAX lever (PAL row 27, VMAX 2740 at
  `0x63E2164C`).
