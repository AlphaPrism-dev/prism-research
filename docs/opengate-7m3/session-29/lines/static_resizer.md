# static_resizer: from the CalcRC rectangle to the movie RC (resize/crop) engine, and what makes the v21 lines

Static analysis only. No QEMU run, no USB, no camera; no input file modified. Image:
`bionz-x-research/artifacts/qemu-a7m3-4.04/data-e0791/av-cam.bin` (file offset = VA - 0x635C6000).
The only dynamic data used is what earlier runs already logged (`~/a7m3-runs/p29rcstock-*`, `p29v21A3-*`,
`p29v21A2-*`, `p29v21A3p-*`, FitAspect/ClampToSmaller probe dumps), re-read with `scratch/clmp.py`.
Tags: [O] seen in bytes, disassembly or logged probe values; [I] inferred; [HW] camera result.
Scratch (listings and scripts): `lines/scratch/` (`calcrc.txt`, `core.txt`, `worker.txt`, `job_rchv.txt`,
`fill838.txt`, `fillcrop.txt`, `getcutout.txt`, `f840.txt`, `pcscan.py`, `blscan.py`, `clmp.py`).

## 0. Short answers

1. **Where the RC result goes.** The RC export (core output at RC out+0xCC) is a sub-pixel crop rectangle,
   `{offset x, offset y, size x, size y}` as integers plus four 12-bit fractions, together with one Q16 ratio. The
   chain that carries it to the hardware is:
   - CalcRC publishes the RC state (0x304 bytes) to a second copy;
   - the movie sync object copies the export into its crop block, `sync+0x844..0x852`;
   - `job_RCHV_dataset_main` copies that block into the `RC_RESIZE` parameter and calls `rcct_Resize`
     (`0x63A41A34`).

   `rcct` is the YC-domain resize/crop engine. In this chain the firmware adds **no** even-row,
   multiple-of-4/8/16 or Bayer alignment to the vertical start or height. The only alignments are:
   - buffer pitches, rounded up to 64 (`0x63D423E6`) or with a bank rule (`0x63D3C530`);
   - the optional cut point (cfg+0x63C path), aligned to X/4 and Y/2;
   - a lower bound on the x offset, truncated to an integer (`0x63D452DA` with shift 12).

   Sections 2-3.
2. **The 15:9 rectangle is not odd or misaligned vertically. It is the cleanest of all cases.** The export scales the
   ClampToSmaller rectangle `a` by `ref/base` (cfg+0x620/0x624 over cfg+0x618/0x61C). With `a.H = base.H = 1762.42`,
   the RC reads the whole FE output height, with y offset 0 and an integer height. The vertical RC ratio is then
   2376/2160 = 1.100, the same as stock (1.0996). Only the horizontal side becomes fractional, because 2937.37 of
   3000.67 gives an x offset of about 1.05 % of the width on each side. An x offset cannot make horizontal lines.
   **The RC is therefore not the source of the v21 lines [I, strong].** Section 4.
3. **What the hardware numbers imply.** The measured sy 0.9575 equals `a.H(stock)/a.H(A3)`, so the FE output does
   hold the full 3524.8 A3 rows squeezed into its stock 2376/2388 lines. The A3 FE vertical step (6072) **does** act;
   rcgeom item 7 is reversed.

   v19 A3 looked "unchanged" only because the 16:9 RC then cropped 2275.5 of the 2376 FE rows (y offset 50.25),
   which gives back exactly the stock field of view.

   The lines therefore come from the **A3 FE Bayer-domain vertical squeeze (5818 -> 6072)**, and the RC resampling
   changes how visible they are:
   - v17 A3 C0022 already showed fine chroma row stripes, V-U row rms 2 vs 0.08 [HW, SYNTHESIS sec. 1.2];
   - the RC vertical ratio is 1.0535 in v19 and 1.100 in v21, so the same row-periodic FE defect aliases into a
     different, irregular beat [I, medium].

   Section 5.
4. **The aspect-type id ([sp+0x4c] = block+0x24) is written and never read** in CalcRC, the core, the worker, or the
   functions they pass the block to. The block is a stack copy that is not exported [O].
   - The id uses the core class enum: 0 = 4:3, **1 = 16:9**, 2 = 3:2, 3 = 16:6, 4 = 17:9, 5 = 1:1, 6 = 15:9.
   - What is exported is num:den, as the float at record+0x28 in `0x63960FF8`, plus the rectangles.
   - **A2's over-squeeze is not an aspect-id effect.** A1 (v19, stock 16:9 RC) and A2 (3:2) both show live content
     in exactly the top 2/3 of the 2376-row FE output, at 66.0-66.8 % and 66.7 % (section 6).
   - The common factor is the FE vertical step 6888 (4000 -> 2388). The effective vertical scale on hardware is
     **1.5 x** the programmed step (2.52 vs 1.68).
   - Pattern across all modes [I]: every FE V step <= 6144 (1.5 x 4096) works, and every step above it fails.
     - Works: stock 5818 and A3 6072.
     - Fails: A1/A2 6888 (1.5 x over-squeeze into 2/3 of the buffer) and A3p 6236 (frozen live view).
5. **What a mod can set (section 7):**
   - (i) Keep 15:9, but replace its immediates with a custom num:den that just fits the A3 base. This removes the
     2.1 % horizontal crop and the anamorphic squeeze. Example: 17:10 (2 code bytes).
   - (ii) Do not rely on case 0. With 16:9 the RC can only inscribe a 16:9 window in the input, so the extra rows are
     always cropped away (proved by v19).
   - (iii) For the lines, move the vertical squeeze out of the Bayer FE. Keep the stock FE step 5818 and raise the FE
     output height and ref.H by the same rows x 4096/5818, so that the YC-domain RC does the squeeze. Or test whether
     a step that is an exact simple ratio removes the beat.
   - (iv) Keep any FE V step <= 6144 until the 1.5 x rule is understood. For more rows, grow the FE output, not the
     step.

## 1. Inputs re-read from the earlier runs [O]

Logged probe values (`clmp.py`). These are the 4K movie calls with lr `0x635D78FB` (first ClampToSmaller), Q12
half-sensor units:

| Run | FitAspect input (= RC input, base) | `a` = sp+0x1A8 (kept) | `b` = sp+0x198 (class rect, FE-output half units) | num:den |
|---|---|---|---|---|
| stock | 3000.67 x 1688.43 | 3000.67 x 1687.87 | 1969.89 x 1108.07 | 16:9 |
| v21 A3 | 3000.67 x 1762.42 | **2937.37 x 1762.42** (raw `0x00B795EC`, `0x006E26C1`) | 1969.89 x 1181.94 | 15:9 |
| v21 A3p | 3000.67 x 1810.3 | 3000.67 x 1800.4 | - | 15:9 |
| v21 A2 | 3000.67 x 2000.02 | 3000.03 x 2000.02 | 1969.89 x 1313.26 | 3:2 |

How the rectangles relate:
- `b` is smaller than `a`, so ClampToSmaller leaves both unchanged.
- The worker stores `a` (divided by the Q12 scale pair at sp+0x10/sp+0x20) to r5+0x14/+0x18/+0x94/+0x98/+0x9C/+0xA0.
- It stores `b` to r5+0xA4/+0xA8.

Listing `worker.txt`, `0x635D79D4..0x635D7A04`:
```
635d79d8 c5f89c70   str.w r7, [r5, #0x9c]     ; a.W / sx
635d79dc c5f8a090   str.w sb, [r5, #0xa0]     ; a.H / sy
635d79e8 c5f81890   str.w sb, [r5, #0x18]     ; final H
635d79f4 6f61       str r7, [r5, #0x14]       ; final W
635d7a14 c5f8a470   str.w r7, [r5, #0xa4]     ; b.W (r7 reloaded from sp+0x40)
635d79fc c5f8a8b0   str.w fp, [r5, #0xa8]     ; b.H
```
The hardware matched the prediction built from `a` (stock -> A3: sx 1.0216, sy 0.9577 vs measured 1.0213 / 0.9575),
so `a` is the rectangle that reaches the image [O + HW].

## 2. The RC export: format and rounding (core `0x6395FAA8`, tail) [O]

After the worker returns (`bl 0x635D6AD8` at `0x6395FDBA`):
- `0x63D45B00(ratio = r4+0x4C/+0x50, rect)` scales both the size (r5+0x14/+0x18) and the offset (r5+0x44/+0x48)
  by `ref/base`.
- `r4+0x4C/0x50 = (cfg+0x620 << 12)/base.W` and `(cfg+0x624 << 12)/base.H` (rcgeom sec. 1).
- `0x63D45674` then clamps `offset + size` to the bound. The results are stored as integer + 12-bit fraction:
```
6395fe14 97e80300   ldm.w r7, {r0, r1}        ; r7 = r4+0x4c : (ref.W<<12)/base.W, (ref.H<<12)/base.H
6395fe18 e5f372fe   bl #0x63d45b00            ; size  := a * ref/base   (smull, >>12, no rounding)
6395fe24 e5f36cfe   bl #0x63d45b00            ; offset:= off * ref/base
6395fe38 e5f31cfc   bl #0x63d45674            ; if off+size > W<<12: size = (W<<12) - off   (x)
6395fe52 e5f30ffc   bl #0x63d45674            ; same for y
6395fe60 e8b1       cbz r0, #0x6395fe9e       ; [r5+0x4c] != 0 -> centre-x clamp, lower bound via
6395fe80 e5f32bfa   bl #0x63d452da            ;   0x63D452DA(x,12): truncate to integer (x only)
6395fe98 e5f3e9f9   bl #0x63d4526e            ;   clamp(x, lo, hi)
6395fe9e 4fea2833   asr.w r3, r8, #0xc ; strh r3,[r6]       ; +0 offset x (int)
6395fea4 4fea2933   asr.w r3, sb, #0xc ; strh r3,[r6,#2]    ; +2 offset y (int)
6395feaa 3b13       asrs r3, r7, #0xc  ; strh r3,[r6,#4]    ; +4 size x (int)
6395feae 4fea2a33   asr.w r3, sl, #0xc ; strh r3,[r6,#6]    ; +6 size y (int)
6395fec2 b381       strh r3, [r6, #0xc] ; ...[r6,#8]/[r6,#0xa]/[r6,#0xe]  ; Q12 fractions (lsl 20, lsr 20)
6395ff28 00eb6700   add.w r0, r0, r7, asr #1 ; bl 0x635e01b8 ; str r0,[r6,#0x30] ; ratio = (W<<16 + w/2)/w, Q16
6395ff36 7363       str r3, [r6, #0x34]   ; = 16 (fraction bits of the ratio)
```
The layout is confirmed by the firmware's own debug print in `GetCutOutParam` (`0x63921178..0x639211A8`):
- "rc_export.target size[x,y] offset[x,y]" prints `[+4],[+6],[+0],[+2]`;
- "rc_export.decimal.target ..." prints `[+0xC],[+0xE],[+8],[+0xA]`;
- "distMargin" prints `[+0x2C],[+0x2E]`.

**Rounding rules [O]:**
- The products are truncated with `>>12`.
- No even, multiple-of-4/8/16 or Bayer-parity rule applies to y or H anywhere in the core tail.
- Only x gets an integer lower bound (`0x63D452DA` with shift 12, and only when r5+0x4C is non-zero).

The other alignments in the RC module:
- **Cut-point path** (CalcRC `0x635D6796`, taken when `cfg+0x63C != 0`). `0x6395F840` uses the alignment words
  written at `0x635D6780/0x635D6784` (`sp+0x1D8 = 4`, `sp+0x1DC = 2`):
  ```
  6395f852 c76b  ldr r7,[r0,#0x3c]          ; 4  (x alignment)
  6395f878 d31a  subs r3,r2,r3 ; asrs r0,r3,#1 ; bl 0x635e01b8 (/4) ; muls r0,r7,r0   ; x = ((W-w)/2 /4)*4
  6395f88e 276c  ldr r7,[r4,#0x40]          ; 2  (y alignment)
  6395f89a d31a  subs ; asrs #1 ; bl /2 ; muls ; strh [r6,#2]   ; y = ((H-h)/2 /2)*2  -> even
  ```
  It then clamps to cfg+0x650/0x654 ("cut pointX/Y error", `0x635D67BC/0x635D67DC`) and writes RC out+0x104/+0x106.
  Out+0x94/+0x96 = 0 and out+0x98/+0x9A = (u16)cfg+0x618/0x61C on both branches (`0x635D67A4..0x635D67B8`,
  `0x635D6832..0x635D683E`).
- **Buffer pitches** (`0x63D423E6`: `(w+63)&~63`; `0x63D3C530`: the same with a 1 KiB bank-skew rule) for the
  RC_RESIZE input/output pitch (section 3).

## 3. Downstream chain to the RC engine [O]

1. **Publish.** `0x63952252..0x63952284`: `memcpy(0x640DFB84, 0x640E42A4, 0x304)` (RC state, which includes RC out at
   +0x18 and the export at +0xE4), then `memcpy(0x6435606C, 0x64356128, 0xBC)` (RC ctx), and
   `[0x6435606C+0x24] = 0x640DFB84`. Readers fetch the ctx through `0x6394D76C(1)` (returns `0x6435606C`; with 0 it
   returns the live `0x64356128`). There are 46 BL callers, all in camera-system code `0x6393xxxx-0x6394xxxx`.
2. **Sync crop block.** `0x6393ED02..0x6393ED88` (r5 = published state, r4 = movie sync object):
   ```
   6393ed02 b5f8e430  ldrh.w r3,[r5,#0xe4] ; strh.w r3,[r4,#0x844]   ; export off x
   6393ed06 b5f8e600  ldrh.w r0,[r5,#0xe6] ; strh.w r0,[r4,#0x846]   ; export off y
   6393ed1e b5f8e800  ldrh.w r0,[r5,#0xe8] ; strh.w r0,[r4,#0x848]   ; size x
   6393ed0a b5f8ea10  ldrh.w r1,[r5,#0xea] ; strh.w r1,[r4,#0x84a]   ; size y
   6393ed16 ... [r5,#0xec]->[r4,#0x84c], [r5,#0xee]->[r4,#0x84e], [r5,#0xf0]->[r4,#0x850], [r5,#0xf2]->[r4,#0x852] ; fractions
   6393ed26 d5f81431  ldr.w r3,[r5,#0x114] ; str.w r3,[r4,#0xd04]    ; export ratio Q16 (+0x30)
   6393ed6a b5f8ac30  ldrh.w r3,[r5,#0xac] ; strh.w r3,[r4,#0x838]   ; out+0x94 (0)
   6393ed52 ... [r5,#0xae]->[r4,#0x83a], [r5,#0xb0]->[r4,#0x840], [r5,#0xb2]->[r4,#0x842]  ; 0, base W, base H
   6393ec64 05f59071  add.w r1,r5,#0x120 ; f2 ; memcpy(r4+0x880, ...)       ; RC H filter table (out+0x108)
   6393ec7a ...       memcpy(r4+0x972, r5+0x212, 0xf2)                     ; RC V filter table (out+0x1FA)
   ```
   The filter tables are set up at CalcRC entry (`0x6394C60C`): out+0x6C/+0x70 point at out+0x108/+0x1FA, and
   `0x63961918` loads them from adjustment data. They are not derived from the new vertical ratio [O code, I meaning].
3. **RC_RESIZE build and engine call** (sync job, caller `0x6393E3F4` / `0x6393E42A`, switch on `[sync+0xE54]`):
   - `0x63938600(acq, in=sync+0x694, C=sync+0x838, out=sync+0xCDC, ...)` builds a full-frame pass. It computes
     separate X and Y ratios `(out<<12)/in` and their inverses (`0x6393878C..0x639387DA`:
     `str [r5,#0x14]`, `[r5,#0x18]`, `0x800000/ratio` -> `+0xC/+0x10`), and pointers to the filter tables
     (`r5+0x38 = C+0x48`, `r5+0x3C = C+0x13A`).
   - `job_RCHV_dataset_main` `0x639388DC(acq, in=sync+0x6FC, C=sync+0x838, insize=sync+0x14A, [sp]=outsize sync+0x14E, ...)`:
   ```
   6393897a f389  ldrh r3,[r6,#0xe] ... 6393899a strh.w r3,[r4,#0x42]  ; param+0x34..+0x42 = C+0xC..+0x1A (export int+dec)
   63938940/6393895e strh [ip/r3,#0x28]        ; in pitch = align64 / bank rule of in.W
   6393896a strh r3,[r4,#0x2a] ; 63938978 strh [r4,#0x30] ; 6393897e strh [r4,#0x32]  ; in H, in W/H
   63938a02 strh.w r0,[r3,#0x80] ; 63938a1c strh [r3,#0x82]  ; out pitch, out H
   63938a24/a34 strh [r3,#0x88]/[r3,#0x8a]   ; out W/H
   63938a76 stm r7,{r0,r1,r2}  (r7 = param+0xac, from C+0x1c)   ; 63938a90 str [r3,#0xb8] = C+0x28
   63938af0 08f1a0ff   bl #0x63a41a34      ; rcct_Resize(acq, &RC_RESIZE, cb, ...)  -> "job_RCHV_dataset_main ... rcct_Resize error!"
   ```
   So the engine receives the crop as integer + fraction and works out its own vertical/horizontal phase steps from
   it and from the output size (stored separately per axis). Nothing in this chain forces even y/H. Because the RC
   runs on YC data, Bayer parity does not apply there [I, strong: rcct is the same engine SDF uses for YC develop
   and resize].

Open link [I]: I did not trace the per-axis ratio into MMIO; `rcct_*` is a library inside av-cam (`0x63A41A34`,
`0x63A42830`). The p29 MMIO captures (0xFC000000-0xFC1FFFFF) show no dev-patch difference, so the RC engine
registers lie outside that window.

## 4. Numbers for each mode (export = a x ref/base; refH = FE output 2376 [I])

| Mode | export H / refH | y offset (refH = 2376) | export H (rows) | RC V ratio (/2160) | x offset (refW 3936) | sensor rows shown | sensor rows per output row |
|---|---|---|---|---|---|---|---|
| stock | 0.99967 | 0.39 | 2375.21 | 1.0996 | 0 | 3375.7 | 1.563 |
| v19 A3 (16:9) | 0.95770 | **50.25** | 2275.50 | 1.0535 | 0 | 3375.7 | 1.563 |
| **v21 A3 + 15:9** | **1.00000** | **0** | **2376.00** | **1.1000** | **41.5** | 3524.8 | 1.632 |
| v21 A3p + 15:9 | 0.99453 | 6.50 | 2363.01 | 1.0940 | 0 | 3600.8 | 1.667 |
| v21 A2 + 3:2 | 1.00000 | 0 | 2376.00 | 1.1000 | 0.4 | 4000.0 | 1.852 (expected) |

Answers to (a):
- 1762.4 half-units (3524.8 rows) gives **no** odd or fractional vertical start and no odd height at the RC. Vertically
  the RC is integer-exact and equal to stock in ratio.
- The fractional .42 is not a row count. It comes from the PAR term in `H_in = g.H*PAR*base.H` (`0x635D7794..77E6`),
  and stock is fractional too (1688.43).
- The horizontal 2937.4 does give a fractional x offset (41.5 + fraction) and an anisotropic 2.1 % H squeeze.
  Horizontal geometry cannot produce row-wise lines.

A side result: v19's sy 1.0001 and v21's sy 0.9575 both follow from **one** model, in which the FE squeezes all
3524.8 rows into 2376 lines and the RC crops a 16:9 window (v19) or takes all of it (v21). rcgeom's "the FE step did
not act" is withdrawn.

## 5. Where the lines most likely come from [I]

- **Not the RC** (section 4). Its vertical parameters in v21 A3 match stock: ratio 1.100, offset 0, integer height.
- **The FE Bayer-domain squeeze is shared by v17, v19 and v21 A3.**
  - All three use the same FE record edits: input/crop 3540/3524, V step 5818 -> 6072 (`0x63E0D9A6`, `0x63E12DA6`),
    output 2388/2376 unchanged.
  - v17 A3 (C0022) showed fine horizontal chroma row stripes (V-U rms 2 vs 0.08 stock) [HW, SYNTHESIS 1.2].
  - v19 C0108 was judged clean, but with the 16:9 RC crop (ratio 1.0535, offset 50.25) any row-periodic FE defect is
    resampled differently than at 1.100. Irregular spacing is what a periodic row defect looks like after a
    non-integer second resample (a beat).
- **FE crop and Bayer parity look fine.** FE crop y-offsets stay even (34/42, 12/8; FE rec 10 u16 dump). The sensor
  window start keeps its parity (373 -> 299, both odd). The heights stay even (+148).
  - The squeeze ratio itself, 6072/4096 = 1.4824, is not a simple ratio.
  - If the FE vertical scaler interpolates Bayer rows in quad units with a fixed-point phase, the colour-row phase
    error drifts across the frame and can peak mid-frame [I, low-medium].
- **The RC V filter table** (out+0x1FA -> `sync+0x972`) is chosen at CalcRC entry from adjustment data, not from the
  new vertical ratio. With 15:9 the V and H ratios differ by 4.4 %, so the V low-pass may be mismatched. That can add
  aliasing but does not explain a Cb offset [I, low].

Discriminators (cheap, no new code):
- **D1.** v21 A3 with a custom num:den that keeps the full base width (section 7 (i)). If the lines stay, they are not
  from the horizontal 2.1 % crop or the anisotropy.
- **D2.** A3 rows with FE step 6072 and the 16:9 RC (= v19). Grab the same scene and measure the row high-pass std on
  the camera output (C0108 vs C0115 statistics, as in `lineas_115_vs_114.jpg`). If C0108 also shows a raised row
  high-pass, the defect is FE-side and only its visibility changed.

## 6. The aspect-type id and A2's 16/9-like over-squeeze

### Id consumers [O]
- The cases store `[sp+0x4C]`: 0x635D6452 (3:2 -> 2), 0x635D645E (16:9 -> 1), 0x635D646C (4:3 -> 0),
  0x635D6480 (16:6 -> 3), 0x635D648E (1:1 -> 5), 0x635D649E (15:9 -> 6), 0x635D64AC (17:9 -> 4).
- The block is `sp+0x28` (copied from `0x63960A88()`, 0xBC bytes, `0x635D6334..0x635D633E`), so the id is block+0x24.
- Readers checked:
  - CalcRC itself: no load of sp+0x4C after the switch;
  - the wrappers `0x63D4572A` / `0x63D45756`;
  - the core (block kept at sp+0x14);
  - the worker (`r6` = block: 54 field offsets read, **not** +0x24);
  - `0x6395D334`, `0x6395F9EC` and `0x63960FF8`, where every `+0x24` read is from r4 = `0x643579F4` (zoom), not the
    block;
  - the worker callees taking `r0 = r6` (`0x6396114C`, `0x639611BC`, `0x63961238`, `0x63D455DC`).
- None reads it. The block is not copied anywhere: the core's three memcpys are geom (0x5C), the worker local
  (0xBC -> `0x643577C0`) and r4 (0xD4 -> `0x64357DE0`).
- So no 16:9 assumption can hang off the id in this path. num:den travels as numbers (FitAspect, the float at
  `0x63960FF8` record+0x28 -> `0x64357EB4 + 0x5C*i`, display/finder metadata).

### A2's 2/3 content is upstream of the RC [O + HW, I mechanism]
- **A2 (3:2):** the RC takes the full FE height (table above). Content (full sensor height) fills 1440 of 2160 rows,
  that is 2376 x 1440/2160 = **1584 FE rows (66.7 %)**.
- **A1 (v19, stock 16:9 RC, C0023):** rows 0..1488/1511 are live. In FE rows that is 185.4 + 1488..1511 x
  2005.2/2160 = **1567..1588 (66.0-66.8 %)**, using A1 export H = 1687.9/2000 x 2376 = 2005.2 and y offset 185.4.
- Same fraction with different RC aspect cases, so the RC/aspect id is not involved.
- Sensor rows per FE row: 4000/1584 = 2.525. The record step is 0x1AE8 = 6888 (`og_avcam_sites.h`
  `0x03E0D9A4 -> 0x1AE81889`, modes 0x5), that is 1.682. The ratio is **1.50**.
- FE V step per mode vs a 1.5 x 4096 = 6144 limit:

  | Mode | Step | Ratio | Result |
  |---|---|---|---|
  | stock | 5818 | 1.42 | ok |
  | A3 | 6072 | 1.48 | ok, lines |
  | A3p | 6236 (0x185C) | 1.52 | live view froze |
  | A1/A2 | 6888 | 1.68 | exactly 1.5 x over-squeeze |

- Hypothesis [I, medium]: above 1.5 the FE (or its driver) inserts a fixed 2:3 vertical pre-reduction and still
  applies the programmed step. Content then fills 2/3 of the output, and the rest of the 2376-line buffer holds stale
  or wrapped data.
  - "Right half at x>1920 with yellow noise": the two FE halves (sub 10/25) do not behave the same. That is consistent
    with a per-half FE limit and not with an RC aspect effect.
- I did not find the FE code that applies such a rule. The only nearby FE compares are `cmp #0x2000` at `0x6378A25E`
  and `0x63CC9326` (unrelated). This needs the FE register writer (QEMU: probe the FE record copy `0x63CCCA90` and
  the FE step register writes).

## 7. What a mod could set instead

**(i) A custom 15:9-case ratio (fixes the 2.1 % horizontal crop and the anisotropy; keeps all extra rows).** The 15:9
case body is:
```
635d6498 0623  movs r3,#6           ; id 6
635d649a 0f27  movs r7,#0xf         ; num  (imm8 at 0x635D649A)
635d649c 0921  movs r1,#9           ; den  (imm8 at 0x635D649C)
635d649e 1393  str r3,[sp,#0x4c] ; 635d64a0 strh.w r7,[sp,#0x9c] ; 635d64a4 strh.w r1,[sp,#0x9e]
```
FitAspect keeps the full height when `H*num/den <= W`. For the A3 base W/H = 3000.67/1762.42 = 1.70258:
- 206/121 (bytes `0x635D649A` 0x0F -> 0xCE, `0x635D649C` 0x09 -> 0x79) gives 3000.48 x 1762.42;
- 17/10 (0x11, 0x0A) is the robust choice: 2996.1 x 1762.42, 0.15 % crop, margin for PAR jitter.

For A3p (W/H 1.65755): 121/73, or 33/20 for margin. 15:9 as it stands crops A3p by 9.9 half-units vertically.
- tbb[0] stays `0x33` and the id stays 6 (unused, section 6).
- Expected sx about 1.000 and sy 0.9577 for A3.
- This does not by itself remove the lines if they are FE-side (D1 in section 5).

**(ii) Case 0 with a larger 16:9 input cannot work.** FitAspect inscribes 16:9 inside the input, and the width is
already the full sensor, so a taller input only moves the window (v19 proved this). Extra rows need num/den < 16/9 or
a taller output (Mode B).

**(iii) For the lines: do the vertical squeeze in the YC-domain RC, not in the Bayer FE.**
- Keep the stock FE V step 5818 (do not apply A3's 6072).
- Raise the FE output heights by Δ = 148 x 4096/5818 ≈ 104 (2388 -> 2492, 2376 -> 2480). That means the rec 10/25 u16
  sites listed in vchain row 15 and rcgeom sec. 2, plus every post-FE buffer sized from them.
- Make ref.H (cfg+0x624) and the RC input buffer size (`sync+0x14A/+0x14C`) follow, so that export H = ref.H and the
  RC scales 2480 -> 2160 (1.148).
- The RC then gets an integer height, offset 0 and its own separate Y ratio. This is the costliest option (buffers);
  verify in QEMU first that `sync+0x14A/0x14E` and the export follow.

**(iv) Height budget.** Until the 1.5 x rule (section 6) is understood:
- keep the FE V step <= 6144;
- with output 2388 that caps the input at 3582 rows (A3 3540 is inside, A3p 3636 and A1/A2 4000 are not);
- for more rows, grow the FE output instead of the step;
- or split the reduction, with the FE at <= 1.5 and the RC doing the rest.

## 8. QEMU probes for the next run (one instance; none was run here)

- **`0x6393ED02`** (r5 = published state):
  - deref `r5+0xE4:16` (export int/dec);
  - deref `r5+0x110:12` (margin, ratio);
  - deref `r5+0xAC:8` (0, 0, base W/H);
  - this confirms section 4's export H = 2376 for v21 A3.
- **`0x639388DC`** (job_RCHV):
  - deref `r2+0xC:16` (crop block);
  - deref `r3+0:4` (RC input W/H);
  - deref `r13+0:4` (pointer to out size; read `sync+0x14E` through the sync base in r4 of the caller, `r4+0x14E:4`).
- **`0x63938796` / `0x639387A8`**: r0/r1 give the full-frame pass X/Y ratios.
- **FE:**
  - `0x63CCCA90` (FE record copy): deref `r1+0x20C:4` (H/V step) and `r1+0x1F8:16`;
  - MMIO watch on the FE block, to find the register that receives 0x16BA / 0x17B8 / 0x1AE8 and whether a 2:3 mode
    bit appears with 0x1AE8.
