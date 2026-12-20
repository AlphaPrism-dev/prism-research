# tbb0: what the dev "SyncRCCalc tbb[0]" patch actually is (av-cam 4.04, static only)

Tags: [O] seen in bytes or disassembly (VA and bytes given), [I] inferred, [3P] from third-party material.
Address rule: file offset = VA - 0x635C6000. Image: `bionz-x-research/artifacts/qemu-a7m3-4.04/data-e0791/av-cam.bin`.
Scratch scripts: `scripts_locales/sesion-29/static/scratch/` (`tbb0_dis.py`, `tbb0_dis2.py` (Thumb disassembly with
literal and string resolution), `blscan.py` (BL/BLX caller scan over the whole image)). No QEMU, no camera, and no
input files were modified.

## 1. Short answer

* VA 0x635D6432 is **code, not a data table**. It is the inline byte table of a Thumb-2 `TBB [pc, r3]` instruction
  (a compiled `switch`) inside `CalcRC` (SyncRCCalc.cpp). "tbb[0]" means jump-table entry 0. [O]
* The switch is on an **image-aspect enum** (`cfg->+0x80`). Each case stores an aspect pair (num:den) into the
  resize/crop (RC) parameter block. Case 0 is **16:9**; the byte at tbb[2] (0x0E) is the **3:2** case. [O]
* The dev's u16 write `0x1B14 -> 0x1B0E` changes only the low byte: tbb[0] goes from 0x14 to 0x0E, and tbb[1]=0x1B
  stays the same. So **when the enum says 16:9, the code runs the 3:2 case**. [O]
* Downstream, the aspect pair goes into `FitAspect` (0x63D4537A). That function **inscribes** the largest rectangle of
  that aspect *inside* the available input image (it never grows it). A 3:2 window inside a 16:9 input has width
  H x 3/2, which is a horizontal crop of (16/9)/(3/2) = **32/27 = 1.18519**. The resizer then still outputs
  3840x2160, so the image is stretched horizontally. This matches the hardware SIFT result (sx 1.185, sy 0.9999,
  x 296..3538; predicted 300..3540). [O] for the math, [I] for the mapping to the output.
* **No value in this table (or anywhere in this RC path) can give a taller readout.** The path only crops inside the
  rectangle the sensor/FE already delivers. The hardware result also shows that this RC input rectangle is exactly 16:9
  in 4K 24p: if the sensor delivered spare rows, the 3:2 case would have added height (sy < 1) instead of cutting
  width. So there are no hidden extra rows to "uncrop" here. [O] math + [I] from the hardware measurement.
* QEMU showed no FE/DFE/APL change because this patch never reaches FE/DFE/APL. It only changes the RC (YC
  resize/crop) parameters written to the RC output struct (see section 6 for addresses to probe). [I], consistent with
  FASE_C_RESULTS item 6.

## 2. The bytes

`xxd` at file offset 0x10432 (VA 0x635D6432) [O]:

```
VA 635D6424: a3 68             ldr  r3, [r4, #8]          ; r3 = cfg (RC context ->+8)
VA 635D6426: d3 f8 80 30       ldr.w r3, [r3, #0x80]      ; r3 = cfg->aspect_enum
VA 635D642A: 06 2b             cmp  r3, #6
VA 635D642C: 05 d8             bhi  0x635D643A            ; >6 -> default (FATAL log, then 3:2)
VA 635D642E: df e8 03 f0       tbb  [pc, r3]
VA 635D6432: 14 1b 0e 24 2d 33 3c 00    <- TBB byte table: 7 entries + 1 pad byte
```

Stride is **1 byte** per entry and there are 7 entries (enum 0..6), plus a 0x00 alignment pad at 0x635D6439. A TBB
target is `0x635D6432 + 2*byte`. The dev's u16 at 0x635D6432 (little-endian 0x1B14) is tbb[0]=0x14 plus tbb[1]=0x1B.

| idx (enum) | byte | target VA | stores (block+0x24, num @sp+0x9C, den @sp+0x9E) | aspect |
|---|---|---|---|---|
| 0 | 0x14 | 0x635D645A | idx=1, 16, 9 | **16:9** (stock movie) |
| 1 | 0x1B | 0x635D6468 | idx=0, 4, 3 | 4:3 |
| 2 | 0x0E | 0x635D644E | idx=2, 3, 2 | **3:2** (dev patch target) |
| 3 | 0x24 | 0x635D647A | idx=3, 16, 6 | 16:6 (8:3) |
| 4 | 0x2D | 0x635D648C | idx=5, 1, 1 | 1:1 |
| 5 | 0x33 | 0x635D6498 | idx=6, 15, 9 | 15:9 (5:3) |
| 6 | 0x3C | 0x635D64AA | idx=4, 17, 9 | 17:9 |
| default (>6) | (0x04 would reach it) | 0x635D643A | FATAL "SyncRCCalc.cpp":0x1C1, then idx=2, 3, 2 | 3:2 |

Case bodies [O], for example:
```
635D645A: 01 23  movs r3,#1 ; 10 21 movs r1,#0x10 ; 13 93 str r3,[sp,#0x4c] ; 09 22 movs r2,#9
635D6462: ad f8 9c 10  strh.w r1,[sp,#0x9c] ; ... 635D6486: ad f8 9e 20 strh.w r2,[sp,#0x9e]   -> 16:9
635D644E: 02 23 movs r3,#2 ; 03 27 movs r7,#3 ; 13 93 str r3,[sp,#0x4c] ; ad f8 9c 70 strh.w r7,[sp,#0x9c]
635D6458: 2d e0 b 0x635D64B6 ; 635D64B6: ad f8 9e 30 strh.w r3,[sp,#0x9e]                          -> 3:2
```
sp+0x28 is the base of the RC "input param" block (0xBC bytes, filled by memcpy at 0x635D633E). So the aspect
numerator is **block+0x74**, the denominator **block+0x76**, and an aspect index is **block+0x24**. [O]

The bit test at 0x635D64FE `movs r3,#1; lsls r3,r0; tst.w r3,#0x17` accepts enum in {0,1,2,4} = {16:9, 4:3, 3:2, 1:1}.
These are exactly the four still-image aspect settings of the a7 III. So the enum is the user/scene **image aspect**
(stills use 2 = 3:2; movie uses 0 = 16:9). [O] mask, [I] meaning.

## 3. Function, names and call chain

* `CalcRC`: 0x635D6230 (`push.w {r4-r11,lr}; sub sp,#0x1fc`). It logs "CalcRC S" (0x63F1F391) / "CalcRC E"
  (0x63F1F4C1). Its asserts point to "SyncRCCalc.cpp" (0x63F1F27D), lines 0x1C1, 0x225, 0x231, 0x24D. It also logs
  "RcExpandClopInfo: MagFocus[%u] ExpFocusMode[%u] Ratio[0x%X]", "Get EEFrame-CropFrame Ratio API(Imager API) Error
  %x", "CS::GetImageAspectFromBackup() was run.", "[finder_coverage] ezoom[...] [CAP, EE, ASP] = H[..] V[..]", "cut
  pointX/Y error". [O]
* Only caller: `RC_Updt` (logs "RC_Updt S/E", 0x63F20022/0x63F2002C), function at 0x63950E8C. At 0x63950F02 it calls
  `bl 0x635D6230` when its arg r5 == 2, with r0 = RC context 0x64356128 and r1 = RC output 0x640E0998+0x3924 =
  **0x640E42BC**. r5 == 3 goes to 0x6394DA98 and other values to 0x6394DA60 (sibling calculators for other
  modes). `RC_Updt` is called from 0x6395155C and 0x63951DF6. [O]
* Inside CalcRC [O]:
  1. 0x635D6268 `bl 0x6394C60C` and 0x635D629A `bl 0x6394C094` (input-param helpers in SyncRCCalc.cpp; nearby
     string "SyncRCCalc::CreateInputParam: DIST_RSLT_NG SetDistMode1ForSync error!" at 0x63F1F28C).
  2. Geometry struct at sp+0x140 (from cfg+0x618/0x61C/0x620/0x624/0x638/0x63A/0x640/0x644/...; sizes of CAP/EE frames).
  3. **The TBB switch** (section 2) writes the aspect into block+0x74/+0x76/+0x24.
  4. Optional override (0x635D64BA..0x635D66D4) when `[[sb+0x5D00]+0x39]&1 == 0 && cfg+0x5E1 && [[ctx+0x24]+0x24]==1
     && cfg+0x5F4 in {0,3} && enum in {0,1,2,4}`. It recomputes block+0x74/+0x76 from EE/crop-frame sizes via
     0x63D1B634, with a cache at 0x64708588/0x64355AD0/0x64355ACC -> 0x6462A762. It is evidently not taken in 4K 24p
     movie, because the patch works on hardware. [O] code, [I] not taken.
  5. 0x635D6732 `bl 0x63D45756` (or 0x635D6824 `bl 0x63D4572A`) -> **0x6395FAA8** (RC core, args: geometry, block,
     out=ctx_out+0xCC). [O]
  6. The core calls **0x635D6AD8** (big SyncRCCalc worker, 0x635D6AD8..0x635D8798) with r0 = block. At
     0x635D76B2/0x635D76C2 it reads `ldrh r2,[r6,#0x74]` / `ldrh r3,[r6,#0x76]` (aspect num/den). It builds two ratio
     records: {num, den} at sp+0x158 and a fixed **{4, 3}** at sp+0x148 (0x635D7820..0x635D7840). Then:
     * `bl 0x63D4537A` (FitAspect) on the input frame size {W,H} (sp+0x1B0/0x1B4) for both ratios (0x635D784C,
       0x635D7856), and again on a second rectangle (0x635D78E4, 0x635D78EE);
     * `bl 0x63D453EE` (ClampToSmaller) twice (0x635D78F6, 0x635D78FA);
     * the results are scaled to fixed point and stored into the RC output: ctx_out+0x14/0x18/0x94/0x98/0x9C/0xA0/
       0xA4/0xA8/0xAC/0xB0/0xB4/0xB8 (0x635D79D4..0x635D7A8A). [O]
  7. The core also calls 0x63960FF8, which stores the float block+0x74/block+0x76 at record+0x28 (an "aspect" float in
     a 0x5C-byte coverage record copied to 0x64357EB4 + 0x5C*i). This is display/finder metadata. [O]

### FitAspect 0x63D4537A (the reason it can only crop) [O]
```
w' = in.H * ratio.num / ratio.den           ; 0x63D45380..0x63D453A8 (64-bit mul + __aeabi_ldivmod 0x63ADE728)
h' = in.W * ratio.den / ratio.num           ; 0x63D453AE..0x63D453CE
if (w' <= in.W) out = {w', in.H}            ; 0x63D453D8 cmp r7,r3 ; bgt
else            out = {in.W, h'}
```
ClampToSmaller 0x63D453EE: `if (b.w > a.w || b.h > a.h) b = a`. So every output dimension is <= the input. [O]

### Second consumer of the same enum (not touched by the patch)
In the input-param builder (function at 0x6394C0D0, called from 0x639544C6) there is a second `TBB` on the same
`cfg->+0x80` at **0x6394C538**, with table **0x6394C53C: 04 1D 06 09 1A 0C 0F 00**. It decodes to the same aspect
list (16:9, 4:3, 3:2, 16:6, 1:1, 15:9, 17:9; default FATAL "SyncRCCalc.cpp":0x137 -> 1:1). It is used to clamp
`param+0x5A` to `param+0x44 * (r8/r7) * den/num`, where r7:r8 comes from another 8-way TBB on `cfg->+0x164` at
0x6394C4CE (table 04 2B 08 0C 10 14 18 1C: 16:9, 4:3, 3:2, 8:3, 3:1, 17:9, 2:1, 15:9). This branch runs only when
`cfg+0x5D0 == 0`. [O] The dev patch leaves this site at 16:9. The hardware clip is coherent anyway. [O]+[I]

## 4. Why 0x1B0E gives a coherent 1.185x horizontal crop

1. The patch does not touch the sensor mode, FE, DFE, APL, the encoder size or the buffers. Those keep the stock
   4K 24p configuration, so the sensor/receiver keep producing valid frames (unlike Mode C). [I], consistent with QEMU.
2. CalcRC still sees enum 0 (movie 16:9) but takes the 3:2 case, so the RC block gets aspect 3:2 (index 2). [O]
3. FitAspect inscribes a 3:2 window in the 16:9 RC input: width = H*3/2, centred, full height. Scale factor =
   (16/9)/(3/2) = 32/27 = 1.18519. In 3840-wide output coordinates that is 3240 px, x = 300..3540. Hardware SIFT:
   sx 1.185, sy 0.9999, x 296..3538. [O] math, [O-hardware] measurement.
4. The output stays 3840x2160 (the movie size is fixed elsewhere), so the resizer stretches 3240 -> 3840 horizontally.
   The result is the "squeezed 3:2" the dev manifest describes ([3P]: "16:9 -> 3:2 horizontal crop (squeezed 3:2 in
   3840x2160; apply 1.185x Y scale in post)").
5. It is coherent because the firmware's own geometry code (FitAspect, clamps, cut-point checks at 0x635D67BC and
   0x635D67DC against cfg+0x650/0x654) derives every RC field from the one aspect pair. It is the firmware's normal
   still-image 3:2 path, reused. [I]
6. Timing: CalcRC runs only from RC_Updt, so the patch takes effect at the next RC update (mode/REC/zoom change). That
   fits the "no visible change until reconfigure" notes. TBB reads its table with a data load, so a coherent
   /dev/mem write is enough once the D-cache line is not stale. [I]

## 5. Other entries and "is there a taller analogue?"

Valid single-byte values for tbb[0] (u16 write keeps tbb[1]=0x1B), with predicted effect on a 16:9 RC input
(output stays 3840x2160) [I, from the FitAspect math]:

| u16 at 0x635D6432 | tbb[0] | aspect | predicted window (in 3840x2160 output coords) | stretch |
|---|---|---|---|---|
| 0x1B14 | 0x14 | 16:9 | 3840x2160 (stock) | none |
| 0x1B0E | 0x0E | 3:2 | 3240x2160 | sx 1.185 (verified on HW) |
| 0x1B1B | 0x1B | 4:3 | 2880x2160 | sx 1.333 |
| 0x1B33 | 0x33 | 15:9 | 3600x2160 | sx 1.067 |
| 0x1B2D | 0x2D | 1:1 | 2160x2160 | sx 1.778 |
| 0x1B3C | 0x3C | 17:9 | 3840x2033 | sy 1.0625 (vertical crop) |
| 0x1B24 | 0x24 | 16:6 | 3840x1440 | sy 1.5 (vertical crop) |
| 0x1B04 | 0x04 | default | FATAL log + 3:2 | avoid (assert path) |

Any other byte would jump into unrelated code between 0x635D6432 and 0x635D6630. Do not use one.

**Taller readout: no analogue exists in this table.** [O]+[I]
* Every case only selects an aspect for FitAspect, which inscribes into the existing input rectangle. Aspects
  narrower than 16:9 cut width, and wider ones cut height. Nothing can add rows. [O]
* The RC input size (sp+0x1B0/0x1B4, built at 0x635D7784..0x635D77F0 from the geometry struct fields +0x18/+0x1A and
  ctx+0x44/+0x48) comes from the FE/sensor-mode geometry (cfg+0x618.. block). That geometry is decided upstream by the
  drive/sensor-mode choice, not here. [O] data flow, [I] its upstream origin.
* The hardware result (sx 1.185 with sy exactly 1.0) shows that the RC input in 4K 24p is exactly 16:9. If the sensor
  delivered a 3:2 field and RC only cropped it to 16:9, the 3:2 case would have **revealed extra rows** (sy < 1, same
  width) instead of cropping width. It did not. So 4K 24p has no spare sensor rows reaching the RC stage. [I, strong]
* Therefore a coherent open gate needs the **upstream sensor/drive-mode selector** (which readout descriptor feeds FE,
  DFE, links and mux) to pick a taller mode. In stills/3:2 liveview the firmware already selects a 3:2 readout with
  enum 2. The lesson from tbb[0] is that one should look for an equivalent *selector* (a switch or index into
  descriptor tables keyed on movie format or aspect), so the firmware rebuilds everything itself. Hand-editing the
  descriptor tables (Mode C, and A1/A3 by extension) does not do that. [I]

## 6. Suggestions (static-derived, not executed)

* QEMU check of the mechanism (when QEMU is free): watch RC output 0x640E42BC + {0x14..0x18, 0x94..0xB8, 0xCC..0x106}
  and the block copy at 0x643577C0 (0xBC bytes), before and after an RC_Updt with tbb[0]=0x0E. These fields should
  change. FE/DFE/APL will not. [I]
* Hardware validation of the model (cheap, same mechanism as the dev patch): tbb[0]=0x1B (4:3) should give sx 1.333.
  tbb[0]=0x3C (17:9) should give a vertical crop with sy 1.0625. If both hold, it confirms that the RC input is the
  full 16:9 delivered frame and that this switch is pure crop. [I]
* Optional consistency: second table 0x6394C53C tbb[0] 0x04 -> 0x06 (3:2) aligns CreateInputParam's clamp with
  CalcRC. Low value: the hardware clip is already coherent without it. [I]
* For full height: search upstream of cfg+0x618..0x654 / the FE geometry for the movie-format -> sensor-mode index
  selection (the analogue of this enum switch, but for readout). Do not edit more descriptor rows. [I]

## Verification

Adversarial re-check against av-cam.bin (capstone 5, Thumb mode, file offset = VA - 0x635C6000). Static only: no QEMU and
no camera were used, and no input file was modified. Scratch script: a small disassembler plus a BL scanner (not kept in
the project).

### Claims

1. **TBB jump table, not data: CONFIRMED [O].** `xxd` at 0x10432 gives `14 1b 0e 24 2d 33 3c 00`. Disassembly:
   0x635D6424 `a368` ldr r3,[r4,#8]; 0x635D6426 `d3f88030` ldr.w r3,[r3,#0x80]; 0x635D642A `062b` cmp r3,#6;
   0x635D642C `05d8` bhi 0x635D643A; 0x635D642E `dfe803f0` tbb [pc,r3]. Every computed target (0x635D6432 + 2*byte)
   lands on a real case body, and the default 0x635D643A equals table + 8 (so byte 0x04 would reach it).
2. **Aspect cases: CONFIRMED [O].** The case bodies match exactly: 0x645A 16:9 (idx 1), 0x6468 4:3 (idx 0), 0x644E 3:2
   (idx 2, den stored by the shared 0x635D64B6 `strh.w r3,[sp,#0x9e]`), 0x647A 16:6 (idx 3), 0x648C 1:1 (idx 5),
   0x6498 15:9 (idx 6), 0x64AA 17:9 (idx 4). memcpy dest `add r0,sp,#0x28` / 0xBC bytes at 0x635D633C/0x635D633E, so
   sp+0x9C/0x9E/0x4C are block+0x74/+0x76/+0x24. Default: `movw r2,#0x1c1`. The literals resolve to "FATAL! %s:%d"
   (0x63F032B0) and "SyncRCCalc.cpp" (0x63F1F27D). Then bl 0x6396ABC0 (a vsnprintf-style logger that returns) and
   falls through into the 3:2 case. Nuance: this is a FATAL *log*, not a halt.
3. **CalcRC, only caller RC_Updt: CONFIRMED for direct calls, with a caveat [O].** Entry 0x635D6230 `2de9f04f ffb0`.
   The strings are at the claimed VAs. A whole-image BL/BLX scan finds exactly one caller, 0x63950F02, inside 0x63950E8C,
   guarded by `cmp r5,#2; beq` at 0x63950ECC. The literals resolve to r0 = 0x64356128 and r1 = 0x640E42BC, as stated.
   **Caveat:** the Thumb pointer 0x635D6231 also appears as a data word at VA 0x64757D7C, in a mixed table of code and
   data pointers with no direct literal reference found. That could be an indirect call or just a symbol/trace table.
   "Only from RC_Updt" holds for direct BLs; an indirect path is not excluded.
4. **FitAspect only inscribes: CONFIRMED [O].** At 0x63D4537A the ratio is two int64s {num, den}. The code computes
   w' = H*num/den (via __aeabi_ldivmod 0x63ADE728) and h' = W*den/num. At 0x63D453D8 `cmp r7,r3; bgt`, so the output is
   {w',H} if w'<=W, else {W,h'}. Both outputs are <= the input. 0x63D453EE: if b.w>a.w || b.h>a.h then b=a. In the worker,
   0x635D76B2 ldrh [r6,#0x74] goes to sp+0x50 and 0x635D76C2 ldrh [r6,#0x76] goes to sp+0x84 (stored at 0x635D76DC).
   The record built at sp+0x158 is {num,0,den,0}, with a fixed {4,0,3,0} at sp+0x148. FitAspect is called at
   0x635D784C/0x635D7856/0x635D78E4/0x635D78EE (these are its only 4 BL callers in the image). ClampToSmaller is called
   at 0x635D78F6/0x635D78FE, plus 0x635D7B6E/0x635D7C3A, which the report does not mention. r6 really is the block: the
   worker 0x635D6AD8 does `mov r6,r0`. Its sole caller is 0x6395FDBA with r0 = [sp+0x14] = the core's r1, and the core's
   r1 is `add r1,sp,#0x28` at 0x635D672C (and at 0x635D681E on the alternate path). Minor correction: the report says
   "0x635D784C/0x635D7856" are both (num:den); the second call actually uses the fixed 4:3 record.
5. **32/27 = 1.185x: CONFIRMED as inference [I].** The arithmetic checks out: 2160*3/2 = 3240, (3840-3240)/2 = 300, so
   x = 300..3540. The hardware result 296..3538 (about 3242 wide) agrees within SIFT error. Mapping the RC window to
   output coordinates assumes the RC input spans the whole delivered 3840-wide image. That is unproven statically, but
   consistent with the measurement.
6. **RC input exactly 16:9, no spare rows reach RC: CONFIRMED as inference [I], narrower than worded.** Given the
   FitAspect logic in (4), a taller input H > W*9/16 would make the stock case output {W, W*9/16} and the 3:2 case
   {1.5H, H}, so sy = W*9/16/H < 1. The measured sy = 0.9999 forces H_in ~ W*9/16. Limits: this applies to the
   rectangle at sp+0x1B0/0x1B4 *after* the optional margin trim at 0x635D77FA..0x635D7818 (subtracts from both
   dimensions when `[r0+0x11]&4`). It says nothing about rows that the sensor reads and FE/DFE windows drop before RC.
   "No spare rows *reach RC*" is supported. "The sensor reads no extra rows" is not.
7. **Second, unpatched switch: CONFIRMED [O].** 0x6394C530 `d3f88030` ldr.w r3,[r3,#0x80]; 0x6394C538 `dfe803f0` tbb;
   the table at 0x6394C53C is `04 1d 06 09 1a 0c 0f 00`. Decoded as (r1=num, r3=den): 0->0x6394C544 16:9,
   1->0x6394C576 4:3, 2->0x6394C548 3:2, 3->0x6394C54E 16:6, 4->0x6394C570 1:1, 5->0x6394C554 15:9, 6->0x6394C55A
   17:9. The default (0x6394C560, movw r2,#0x137, "FATAL! %s:%d"/"SyncRCCalc.cpp") falls into the 1:1 body. The clamp at
   0x6394C57A..0x6394C598 computes r0 = [p+0x44]*r8*den / (num*r7) (via 0x635DFF40), min'd with [p+0x44], and stores
   it to halfword p+0x5A only if p+0x5A is larger. The block is skipped when cfg+0x5D0 != 0 (0x6394C4BE..0x6394C4C4
   `bne 0x6394C59C`). The cfg+0x164 8-way TBB at 0x6394C4CE also checks out.
8. **No tbb value yields a taller readout: CONFIRMED for this table [O]+[I]; the upstream-selector part is UNVERIFIABLE
   statically.** Every case only writes num/den/idx. The size consumers are FitAspect and Clamp (both
   non-enlarging). The RC input is built at 0x635D7784..0x635D77DA as W = (([g+0x18]*[r4+0x44])>>8)*[r5+0x1C]>>12 and
   H = (([g+0x1A]*[r4+0x48])>>8)*[r5+0x20]>>12, which is independent of the aspect enum. I did not verify that g
   (= [sp+0x18]) traces back to cfg+0x618.. or that a "movie-format to sensor-mode selector" exists. Caveat: idx
   (block+0x24) and the float aspect (0x63960FF8) have other consumers that were not traced. An exotic idx could change
   other behaviour, though it cannot add rows through FitAspect.

### Levers

* **0x635D6432 u16 0x1B14 -> 0x1B0E: CONFIRMED.** Stock bytes `14 1b` [O]. tbb[0]=0x0E -> 0x635D644E (3:2). This is
  already verified on hardware.
* **0x1B14 -> 0x1B1B: CONFIRMED (mechanism) [O].** It selects 0x635D6468: num 4, den 3, idx 0. Predicted 2880-wide
  window, sx 1.333. Caveat [I]: idx changes from 1 to 0 at block+0x24, and the consumers of that index were not traced.
  Medium-high confidence is reasonable.
* **0x1B14 -> 0x1B3C: CONFIRMED (mechanism) [O], effect unverifiable.** It selects 0x635D64AA: 17:9, idx 4. FitAspect
  gives {3840, 3840*9/17 = 2032}, so sy = 1.0625 is correct arithmetic. Whether the vertical crop is stretched or
  letterboxed downstream, and how idx 4 is used, is not established. Keep confidence at medium.
* **0x6394C53C byte 0x04 -> 0x06: CONFIRMED (target) [O].** 0x06 -> 0x6394C548, the 3:2 body (num 3, den 2). Effect
  [I]: den/num goes from 9/16 to 2/3, so the p+0x5A bound becomes looser, and the result is still min'd with p+0x44.
  The clamp is therefore at most no stricter than stock, and only runs when cfg+0x5D0 == 0. "Probably no visible
  change, low confidence" is right.
* **Upstream sensor/drive-mode selector: UNVERIFIABLE.** No address is given. As a research direction it is
  consistent with (4) and (8): the RC path cannot add rows.

### Net

No claim is refuted. The address and byte errors found: none. Corrections and qualifications:

* The second FitAspect call uses a fixed 4:3 record, not num:den.
* There are two extra ClampToSmaller callers.
* The default case is a FATAL log that falls through, not an abort.
* A data pointer to CalcRC at 0x64757D7C leaves "only caller" true only for direct BLs.
* Claim 6 holds only at the RC input, not at the sensor readout.
