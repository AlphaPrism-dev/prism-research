# rcgeom: where the RC (resize/crop) input geometry comes from, and why it stays 16:9 (av-cam 4.04, static only)

Tags: [O] seen in bytes or disassembly (VA and bytes given); [I] inferred; [E] earlier emulation/hardware result;
[HW] the 2026-12-16 camera result (A3 applied, st=ok, clip clean and live; SIFT stock -> A3: sx 0.9999, sy 1.0001,
ty +6.6 px at 3840x2160).
Address rule: file offset = VA - 0x635C6000. Image `bionz-x-research/artifacts/qemu-a7m3-4.04/data-e0791/av-cam.bin`.
No QEMU, no camera or USB, no input modified. Scratch: `scratch/rcgeom/` (`worker.txt` = disassembly of the worker
0x635D6AD8..0x635D8798, `core.txt` = RC core 0x6395FAA8.., `calcrc.txt`, `got4304.txt`, `ctxrefs.txt`).

## 0. Short answer

1. **g = [sp+0x18] is not a size table. It is the global object at `0x6433D580`** (BSS), loaded through GOT slot
   `0x647538B4 + 0x4304` = `0x64757BB8` (image word `0x6433D580`). The worker sets it at `0x635D72F8..0x635D72FE`
   [O]. That object is **CamShadow backup item 77, bkid `0x30057`**: the CamShadow item-pointer table
   `0x64707EC8` (GOT+0xA71C) holds `0x6433D580` at index 77 (`0x64707FFC`), and the bk lists `0x64707C18` /
   `0x64707964` hold `0x30057` at index 77. It is filled by `CamShadowReadBackup` (`0x6392E2D4..0x6392E2DE`:
   `ldr r1,[table, idx*4]; bl 0x635E39C4`) [O]. `g+0x18` / `g+0x1A` act as Q8 scale factors (256 = 1.0) on the RC
   input W/H [I, from the fixed-point chain in section 2]. Runtime values are unknown statically.
2. **r4 = `0x643579F4`**, a static RC state block (core `0x6395FAD0..0x6395FAD6`, pc-relative) [O]:
   - `r4+0x44` = constant `0x1000` (Q12 1.0), written at `0x6395FB78/0x6395FB7E` (`mov.w r3,#0x1000; str r3,[r4,#0x44]`) [O];
   - `r4+0x48` = pixel-aspect factor PAR (Q12) = `(geom+0x10 * geom+0x04) << 12 / (geom+0x08 * geom+0x0C)`
     (`0x6395FB80..0x6395FB96`), with geom+0x04/08/0C/10 = cfg bytes `+0x169/+0x16B/+0x168/+0x16A` [O].
3. **r5 = the core's local struct at core `sp+0xFC`** (passed as r3 at `0x6395FDB2`, call `0x6395FDBA`) [O]:
   - `r5+0x1C` / `r5+0x20` = **base W / base H** in Q12 (from `0x63D45AC6`, results stored at `0x6395FC1A/0x6395FC22`).
     Base = `cfg+0x618 / cfg+0x61C`, or `cfg+0x640 / cfg+0x644` when RC-block byte `+0xA5` is set
     (`0x63D4568A`, flag via `0x63D45BC0`) [O];
   - `r5+0x04` / `r5+0x08` = a **class rectangle**: `W = base.W`, `H = base.W * k / PAR`. k comes from a 7-way TBB on
     the class `geom+0` at `0x6395FCAA` (table `0x6395FCAE` = `09 27 04 0f 2d 27 34 00`): 0 = 4:3, **1 = 16:9**,
     2 = 3:2, 3 = 16:6.5, 4 = 17:9, 5 = 16:9, 6 = 15:9 [O].
   - geom+0 = `EnumConverter(cfg+0x120)` = `0x6394C094` (TBB table `0x6394C09E` = `0a 12 0c 0e 03 10`).
     Input 0 -> class 1 (16:9), 1 -> 0 (4:3), 2 -> 2 (3:2), 3 -> 3, 5 -> 4 (17:9); 4 and >5 -> FATAL "Utility/EnumConverter.h":0xD9,
     then class 1. CalcRC `0x635D629A` is its only BL caller [O].
4. cfg = `[ctx+8]`, ctx = `0x64356128`. At run time cfg = `0x640E13C4` [E, session 19]. Statically, getter
   `0x6394D9E0` returns `0x640E0998 + 0xA2C` = `0x640E13C4` [O]; a second instance `0x6394D9F0` returns
   `0x640DC278 + 0xA2C`. **Runtime VAs:** `cfg+0x618` = `0x640E19DC`, `+0x61C` = `0x640E19E0`, `+0x640` = `0x640E1A04`,
   `+0x644` = `0x640E1A08`, `+0x120` = `0x640E14E4`, `+0x168` = `0x640E152C`.
   I did **not** find the static writer of `cfg+0x618/0x61C` (section 4).
5. **Where the RC fixes the height to 16:9.** The final crop is
   `ClampToSmaller(FitAspect(num:den, input rect), FitAspect(num:den, class rect))`
   (`0x635D784C`, `0x635D78E4`, `0x635D78F6`). The class rect has height `base.W * 9/16` for class 1, **whatever base.H is**.
   So the RC returns a 16:9 window even if a taller base arrived. Two independent 16:9 locks therefore exist in the RC:
   - the CalcRC aspect TBB `0x635D6432` (dev-patch site; num:den);
   - the class path, `cfg+0x120` -> `0x6394C09E` -> core TBB `0x6395FCAE`.

   A third value, **base.H** (`cfg+0x61C`), decides whether any extra rows exist at the RC input at all [O code, I semantics].
6. **A3 cannot change any RC input.** None of A3's 203 units touches any of these:
   - `0x6433D580` (g), `0x643579F4` (r4) or `0x640E13C4` (cfg);
   - the three TBBs;
   - FE output-size fields.

   The A3 units are FE recs 10/25 input heights and step, the DFE lists, ROM/T14 timing, and reglist [O, `og_avcam_sites.h`].
   The FE records' **output** height, 2376 (crop) / 2388 (resize), stays stock under A3 [O]. So if base.H is the FE output
   (the natural reading, [I]), it is 2376 in stock and in A3 alike.
7. **The [HW] result refutes the "FE squeeze" model** that SYNTHESIS sec. 2 and fullheight sec. 3 used ("A1/A3 already
   squeeze in the FE") [I, strong]. A3 raised the FE vertical step 5818 -> 6072 (`0x63E0D9A6`, `0x63E12DA6`) and left the
   output at 2376/2388. If that step had acted, 3524 rows would be squeezed into the stock 2376, which predicts sy ≈ 0.958.
   The measured sy is 1.0001. So either the FE record step is not what scales the image on hardware, or the FE did not
   take A3's record. Either way, the extra sensor rows never reached the RC as extra content.
   - Corollary: the SYNTHESIS rule "never combine tbb[0] with A1/A3" rests on that refuted model. Combining the RC aspect
     change with a taller base is in fact **required** for open gate (section 5).

## 1. The RC input build, decoded [O]

`0x635D7784..0x635D77F0` (worker; r6 = RC input block, r4 = `0x643579F4`, r5 = core `sp+0xFC`):

```
635d7784 ldr r0,[sp,#0x18]        ; g = 0x6433D580 (stored at 635d72fe from [GOT+0x4304])
635d778a ldrh r2,[r0,#0x18]       ; g.W
635d778c ldr r0,[r4,#0x44]        ; 0x1000
635d778e muls r0,r2,r0 ; asrs #8   ; Wpre = g.W*16
635d7790 ldrh r2,[r1,#0x1a]       ; g.H
635d7794 ldr r1,[r4,#0x48]        ; PAR (Q12)
635d77a2 mul ip,r1,r2 ; asr #8    ; Hpre = g.H*PAR>>8
635d77a6 ldr lr,[r5,#0x1c] ; ldr sb,[r5,#0x20]   ; base.W, base.H (Q12)
635d77c0 smull r0,r1,r0,lr ; >>12 -> [sp+0x1b0]  ; W_in  = Wpre*base.W>>12
635d77e6 smull r2,r3,ip,sb ; >>12 -> [sp+0x1b4]  ; H_in  = Hpre*base.H>>12
635d77bc smull ..,r0,[r5+4] ; >>12 -> fp          ; W_cls = Wpre*clsW>>12
635d77cc smull ..,ip,[r5+8] ; >>12 -> [sp+0x8c]   ; H_cls = Hpre*clsH>>12
635d77f2 ldrb r7,[g,#0x11]; &4 -> optional margin trim of both rects (0x635D77FC..0x635D7818)
```

Then [O]:
- `sp+0x1A0/0x1A4` = class rect (minus margin) times a zoom ratio from `0x6395F598` (>>16);
- FitAspect `0x63D4537A` is applied with (num:den = block+0x74/+0x76) to the input rect (`0x635D784C` -> `sp+0x1A8`) and to the class
  rect (`0x635D78E4` -> `sp+0x198`), and with the fixed 4:3 to two other rects;
- `ClampToSmaller(sp+0x1A8, sp+0x198)` at `0x635D78F6` sets `b = a` when b exceeds a, so the **class-derived rect is kept
  unless it is larger than the input-derived rect**.

Algebra [I from O]: with g = 256 and PAR cancelling in the class rect,
- `W_in = base.W`, `H_in = base.H * PAR`;
- `W_cls = base.W`, `H_cls = base.W * k` (k = 9/16 for class 1).

So the final height is at most `base.W*9/16` in stock, independent of base.H.

How base reaches r5+0x1C (core) [O]:
- `memcpy(sp+0x1B8, geom, 0x5C)` at `0x6395FB3C`.
- `0x63D4568A` picks (W,H) = geom+0x44/+0x48 if `[RCblock+0xA5]`, else geom+0x3C/+0x40.
- `r4+0x4C/0x50` = `geom.0x14<<12 / W`, `geom.0x18<<12 / H`.
- `0x63D45AC6` gives `out = (geom.0x14<<12)<<12 / r4.0x4C`, which is approximately `W<<12`. It is stored to `sp+0x118/0x11C`, which is r5+0x1C/+0x20.

The CalcRC geometry struct `sp+0x140` (`0x635D629E..0x635D6332`) [O]:

| geom | source | meaning [I] |
|---|---|---|
| +0x00 | `0x6394C094(cfg+0x120)` | aspect class |
| +0x04/+0x08/+0x0C/+0x10 | cfg bytes +0x169/+0x16B/+0x168/+0x16A | PAR terms |
| +0x14/+0x18 | cfg +0x620/+0x624 | reference rect for scaling |
| +0x1C/+0x20 | cfg u16 +0x638/+0x63A | |
| +0x28..+0x34 | [ctx0]+0x60/+0x62/+0x58/+0x5A | |
| **+0x3C/+0x40** | **cfg +0x618/+0x61C** | **RC base W/H** |
| +0x44/+0x48 | cfg +0x640/+0x644 | alternate base (flag +0xA5) |
| +0x4C..+0x58 | cfg +0x628..+0x634 | |

## 2. Values: stock vs A3

| Quantity | Location | Stock | A3 | Evidence |
|---|---|---|---|---|
| g ptr | `0x64757BB8` -> `0x6433D580` | CamShadow item 77 (bkid 0x30057) | same | [O] |
| g.W, g.H | `0x6433D598/0x6433D59A` | runtime (expected 0x100 = 1.0) | not touched | [O] site, [I] value |
| r4+0x44 | `0x64357A38` | 0x1000 (constant) | same | [O] |
| r4+0x48 PAR | `0x64357A3C` | from cfg bytes +0x168..+0x16B; FE steps 6281/5818 imply about 1.08 | not touched | [O] code, [I] value |
| base.W/H | `cfg+0x618/0x61C` = `0x640E19DC/0x640E19E0` | runtime; [I] = FE output 2x1968 x 2376 | no A3 unit; if derived from FE output fields, those are stock | [O] sites, [I] value |
| FE out crop H | FE rec 10 `0x63E0D7FA/0x63E0D816/0x63E0D83E/0x63E0D86A` (u32 `b0074809` = 1968, 2376); rec 26 `0x63E12BFA..` | 2376 | 2376 (not in A3) | [O] |
| FE resize out H | FE rec 10 +0x52/+0x56/+0x6E/+0x76/+0x92/+0x9A/+0x20A | 2388 | 2388 | [O] |
| FE V step | `0x63E0D9A6`, `0x63E12DA6` | 5818 (3392 -> 2388) | 6072 | [O] |
| class | `cfg+0x120` -> `0x6394C09E[0]` = 0x0A | class 1 (16:9) | same | [O] table, [I] cfg+0x120 = 0 in movie |
| core class TBB | `0x6395FCAE` = `09 27 04 0f 2d 27 34 00` | class 1 -> `0x6395FCFC` (9W/16) | same | [O] |
| CalcRC aspect TBB | `0x635D6432` = `14 1b ..` | 16:9 | same | [O] |

FE record 10 layout (u16 view) [O]:
- input 3168x3426, crop 3156x3376;
- resize steps (H 6281, V 5818) give 2016x2388 per half;
- output crop 1968x2376 per half.

H scale 6281/4096 = 1.533 and V scale 5818/4096 = 1.420, so the FE output is anamorphic (PAR about 1.08). 3936*1.08/2376 = 1.79, which is 16:9 [I]. This is why the RC carries a PAR term.

## 3. Can A3's table edits change g, r4 or r5?

No [O for the site lists, I for the derivations]:
- g: a CamShadow (backup) RAM item. No A3 unit is in `0x6433xxxx`.
- r4+0x44 is a code constant. r4+0x48 depends only on cfg bytes +0x168..+0x16B (RAM). No A3 unit is in `0x640Exxxx`.
- r5+0x1C/+0x20 depend on cfg+0x618/0x61C (or +0x640/0x644) and +0x620/+0x624. r5+0x04/+0x08 depend on cfg+0x120 and two
  code TBBs. A3 touches none of them. If cfg+0x61C is copied from the FE record output fields (2376), A3 still leaves it stock.
- Even if base.H did grow, the class-1 rect caps H at base.W*9/16 and FitAspect(16:9) re-inscribes 16:9. With the window
  centred, the only visible effect would be a small vertical offset. That fits [HW] sy 1.0001 and ty +6.6 px (about 10
  sensor rows) qualitatively. The exact ty is not explained [I].

## 4. Open link: the writer of cfg+0x618/0x61C

Candidates checked and rejected [O]:
- `0x638E7042/0x638E703A`: an init routine whose layout differs (+0x620/+0x62C/+0x640 are bytes there, but u32 in CalcRC's cfg);
- `0x6361E620`: zeroing of another object;
- `0x636D52DA`: a strh/str mix from +0xD00 fields;
- `0x637D122E`: an `stm` of 3 words to r4+0x618, with an unrelated object.

cfg is a large drive-configuration object: callers of `0x6394D9E0` pass cfg+0x6E0/+0xFA0 to FE-module functions
`0x63782714/0x63781624`, cfg+0x1480 to DFE `0x637ACFA0`, and cfg+0x1700 to sensor `0x63CEA61A` [O]. A QEMU write-watch on
`0x640E19DC..0x640E19E3` and `0x640E1A04..0x640E1A0B` resolves the link in one run.

## 5. What must change for extra rows to reach the output, and a minimal coherent proposal

The RC contributes three required changes. None of them helps unless the upstream FE output really carries more rows.

1. **Upstream (prerequisite, other reports):** the FE must emit more rows **at the stock vertical scale**:
   - keep step 5818 (do not apply A3's 6072);
   - raise the FE output heights 2388/2376 by Δ = rows x 4096/5818 (A3 +148 rows: Δ = 104; A3p +244: Δ = 172; full 4000: 2816);
   - raise every post-FE buffer sized from them.

   Whether the FE record step acts at all on hardware must be settled first ([HW] says A3's step did not squeeze).
2. **base.H:** `cfg+0x61C` (and `+0x644`) must equal the new FE output height. Write `0x640E19E0` after mode set and before
   the next RC_Updt (CalcRC runs only from RC_Updt `0x63950F02`), or patch its writer once the watch finds it [I].
3. **Aspect, both locks, to the new sensor aspect** (6000/rows: 3524 -> 1.70, 3620 -> 1.66 ≈ 15:9, 4000 -> 1.5 = 3:2) [I]:
   - **A3p (+244 rows, 15:9):**
     - CalcRC TBB: u16 `0x635D6432` `0x1B14 -> 0x1B33` (case `0x635D6498`, 15:9, idx 6);
     - core class TBB: byte `0x6395FCAF` `0x27 -> 0x34` (class 1 -> 15:9 case `0x6395FD16`).

     The converter cannot output class 6, so patch the core table rather than `0x6394C09E`.
   - **Full height (3:2):** `0x635D6432` `0x1B14 -> 0x1B0E` plus byte `0x6394C09E` `0x0A -> 0x0C` (cfg+0x120 = 0 -> class 2).
     Alternatively, `0x6395FCAF` `0x27 -> 0x04`.
   - Optional for consistency: CreateInputParam's clamp TBB, `0x6394C53C` `0x04 -> 0x06` (3:2) or `-> 0x0C` (15:9) [O target, low value].
   - The output stays 3840x2160, so the result is a **vertically squeezed** taller frame:
     - A3p: sy = 2160/(3840*9/15) = 0.9375 relative to a 16:9 crop of the same width;
     - 3:2: 0.844.

     Recording taller instead needs Mode B (3456x2304, `og_avcam_sites.h` B sites + libmpr), with aspect 3:2.
   - Risk: CalcRC idx (block+0x24) becomes 6 or 2. Its other consumers are untraced (tbb0.md).

**Cheap discriminator, which needs no FE change.** Apply A3 plus the two A3p RC bytes above (CalcRC tbb -> 15:9, core class -> 15:9).
- If the RC input is still 16:9: a horizontal crop, sx 1.067, sy 1.0.
- If base.H had grown: full width, more rows, sy < 1.

This separates "rows dropped before RC" from "RC cropped them" [I].

## 6. QEMU probes (when free)

- `0x635D7788` (worker, after the g loads):
  - r0 = g: `r0+0x18:4` (W,H);
  - `r4+0x44:8`;
  - `r5+0x4:8` (class W,H);
  - `r5+0x1C:8` (base W,H Q12).
- `0x635D77F2`: `r13+0x1B0:8` (W_in, H_in), `r13+0x8C:4`.
- `0x635D78F2`: `r13+0x198:8`, `r13+0x1A8:8` (before the clamp).
- `0x635D62D2` (CalcRC; r7 = cfg):
  - `r7+0x618:8`, `r7+0x640:8`, `r7+0x620:8`;
  - `r7+0x120:4`, `r7+0x168:4`;
  - r0 = class.
- `0x6395FDBA` (core, worker call): `r4+0x44:16`, `r13+0xFC:48`.
- `0x6392E2DE` (CamShadowReadBackup): r1 = item ptr, r6 = index (expect 77 -> `0x6433D580`).
- Write-watch `0x640E19DC..0x640E19E3` and `0x640E1A04..0x640E1A0B` to find the base writer; compare stock vs A3.

## Verification

Adversarial re-check against the av-cam bytes, static only (2026-12-15). Scripts and listings are in
`scratch/rcgeom_verify/`: `d.py` (capstone helper), `worker.txt`, `core1.txt`, `core2.txt`. No QEMU, no camera.
Verdicts: **CONFIRMED** (bytes or disassembly match), **CORRECTED** (the claim holds but a detail was wrong or missing),
**REFUTED**.

### V1. g = [sp+0x18] — CONFIRMED [O]
- The worker computes its GOT base from the literal at `0x635D6E80` plus the pc: **`0x647538B4`**. It saves it to `sp+0x38` at `0x635D6AEC`.
- The literal `0x635D7AB0` is `0x4304`, and `0x64757BB8` holds `0x6433D580`.
- The store at `0x635D72FE` is the last write to `sp+0x18` before `0x635D7784`. The earlier write at `0x635D6DC4`, of `[r6+0x89]`, is overwritten first.
- The CamShadow side checks out:
  - GOT+0xA71C holds `0x64707EC8`, and entry [77] of that table is `0x6433D580`;
  - both bk lists hold `0x30057` at [77];
  - the literal at `0x6392E344` is `0xA71C`;
  - `0x6392E2DA` does `ldr r1,[r3,r6,lsl#2]`, then `bl 0x635E39C4`.
- Probe caveat: at `0x6392E2DE`, `r1+0x18` holds the value **before** the restore. The probe there is good only for `r6` (expect 77) and `r1` (expect `0x6433D580`). The live g.W/g.H are read by `rcin r0+0x18:4`.

### V2. r4 = 0x643579F4, +0x44 = 0x1000, +0x48 = PAR — CONFIRMED code, value CORRECTED [O]/[I]
- The literal at `0x6395FFE4` plus the pc gives `0x643579F4`.
- `0x6395FB78/7E` does `mov.w r3,#0x1000; str r3,[r4,#0x44]`.
- PAR = `(geom.10*geom.04)<<12 / (geom.08*geom.0C)` at `0x6395FB80..96`, using the divide helper `0x635E01B8`. With the CalcRC loads `0x635D62A0..62B6`, that is `(cfg.16A*cfg.169)<<12/(cfg.16B*cfg.168)`. The formula is correct.
- **Correction [I]:** the worker multiplies **H** by PAR (`0x635D7794..77A2`). If the RC works in square pixels, an FE output with H step 6281 and V step 5818 needs PAR ≈ **5818/6281 = 0.926** (Q12 ≈ `0x0ED2`), not 1.08. The report's "3936*1.08/2376 = 1.79" applies the factor to W. Either way the 16:9 conclusion is unchanged, but **which rect is binding in stock depends on the runtime PAR:**
  - PAR 0.926: H_in = 2376*0.926 = 2201 < 3936*9/16 = 2214, so the **input** rect is binding (final about 3913x2201). Extra base.H could add at most about 13 RC rows before the class cap acts.
  - PAR 1.08: H_in = 2566 > 2214, so the **class** rect is binding.

  Probe `r4+0x44:16` at `0x6395FDBA` decides between the two.

### V3. r5 = core sp+0xFC — CONFIRMED with a missing detail, CORRECTED [O]
- Call site: `0x6395FDB2 add r3,sp,#0xfc`, then `bl 0x635D6AD8` at `0x6395FDBA`. The worker does `mov r5,r3` at `0x635D6ADC`.
- **Missing detail: `r5+0x00` = `sh`, a down-shift.** sh = clamp(bitlen(max(geom.3C, geom.14, geom.1C, [geom.44 if +0xA5])) - 12, 0, 12). The code is at `0x6395FAD8..0x6395FB3A`, using bitlen `0x63D452F2` and clamp `0x63D4526E`.
- After `memcpy(sp+0x1B8, geom, 0x5C)`, the core shifts the copy's +0x14..+0x20 and +0x3C..+0x48 right by sh (`0x6395FB40..0x6395FB76`).
- So `r5+0x1C/+0x20 = (base.W>>sh)<<12`, `(base.H>>sh)<<12`, through `0x63D45B2C`. That is a format converter (flags: [0] = shifted, [1] = Q12) followed by `0x63D45AC6`, which gives out = `(ref<<24)/((ref<<12)/W')` ≈ `W'<<12`. ref = cfg+0x620/0x624 cancels except for rounding.
- The report's "Q12 base W/H" is right only if sh = 0. Read `r5+0x0` (= `r13+0xFC` in the core) along with them.
- Class rect, verified:
  - `r7 = ((base.W>>sh)<<12)/0x1000`. The alternate base is used when the +0xA5 flag is set (`0x6395FC84..9C`).
  - `r8 = k*r7<<12/(den*PAR)`.
  - `0x6395FD4E/5C` store them as Q12 to `sp+0x100/0x104` (`r5+4/+8`).
- New detail [O]: `r5+0x24/+0x28` (`sp+0x120/0x124`) = `((cls - base)<<12)>>1`, the centring offsets of the class rect inside the base (`0x6395FD66..0x6395FDB6`). When base.H grows, the y offset changes. That is the natural carrier of a pure vertical shift (`ty`) [I].
- The geom layout at `sp+0x140` (`0x635D629E..0x635D6332`) matches the report's table exactly. The CalcRC call into the core goes through wrappers: `0x635D6732 -> 0x63D45756 -> 0x6395FAA8` and `0x635D6824 -> 0x63D4572A -> 0x6395FAA8`. CalcRC does not call the core directly; the report did not say otherwise.
- `0x63D4568A` picks geom+0x44/+0x48 when `[0x63960A88()+0xA5]` is set (`0x63D45BC0`), otherwise geom+0x3C/+0x40. CONFIRMED.

### V4. Input build 0x635D7784..0x635D77F0 — CONFIRMED [O]
- Every load, multiply and shift matches. W_cls goes to `fp`, H_cls to `sp+0x8C`, W_in/H_in to `sp+0x1B0/0x1B4`.
- The g.flags&4 margin trim (`0x635D77F2..0x635D7818`) subtracts from the input rect. Its amounts (`sl`, `r7`) are then also subtracted from the class rect at `0x635D785E` and `0x635D788C`, so "both rects" is right.

### V5. Aspect, FitAspect, Clamp — CONFIRMED [O]
- num:den = `[r6+0x74]`/`[r6+0x76]` (`0x635D76B2`, `0x635D76C2`, stored at `sp+0x50`/`sp+0x84`, 64-bit with high word 0).
- `0x63D4537A` FitAspect computes w = num*H/den. If w <= W the output is (w, H); otherwise it is (W, W*den/num). This is an inscribe.
- `0x63D453EE` ClampToSmaller: if b.W > a.W or b.H > a.H, then b = a.
- Order:
  - `0x635D784C` FitAspect(asp, input) -> `sp+0x1A8`;
  - `0x635D7856` FitAspect(4:3, input) -> `sp+0x180`;
  - the class rect, after the margin, is zoomed by `0x6395F598` (>>16) into `sp+0x1A0`, and by a second ratio into `sp+0x188`;
  - `0x635D78E4` FitAspect(asp, `sp+0x1A0`) -> `sp+0x198`;
  - `0x635D78EE` FitAspect(4:3, `sp+0x188`) -> `sp+0x190`;
  - Clamp(`0x1A8`, `0x198`) at `0x635D78F6`; Clamp(`0x180`, `0x190`) at `0x635D78FE`.

  The probe at `0x635D78F2` sees both operands.
- What reads `sp+0x198` after `0x635D78FE` was not traced. "Final window" is [I], as the report says.

### V6. The three TBBs and the patch bytes — CONFIRMED [O]
- **CalcRC TBB** `0x635D6432` = `14 1b 0e 24 2d 33 3c 00`, cmp #6.
  - `0x1B14 -> 0x1B33`: entry 0 = 0x33 -> `0x635D6498`, which sets num 15, den 9, block idx 6.
  - `0x1B14 -> 0x1B0E`: -> `0x635D644E` (3:2, idx 2).

  The report's "idx 6" means the block index, not the table slot; slot 5 holds 0x33. CONFIRMED.
- **EnumConverter** `0x6394C094`: cmp #5, table `0x6394C09E` = `0a 12 0c 0e 03 10`.
  - 0 -> `C0B2` returns 1; 1 -> `C0C2` returns 0; 2 -> 2; 3 -> 3; 5 -> 4;
  - 4 -> FATAL 0xD9, then falls into `C0B2`, which returns 1.
  - The only BL caller is `0x635D629A` (full-image scan).
  - `0x0A -> 0x0C` selects `C0B6`, which returns 2. CONFIRMED.
- **Core class TBB** `0x6395FCAA`, cmp #6 / bhi -> `0x6395FCFC` (16:9), table `09 27 04 0f 2d 27 34 00`:

  | Class | Target | Height | Aspect |
  |---|---|---|---|
  | 0 | FCC0 | 3W/(4·PAR) | 4:3 |
  | 1 | FCFC | 9W/(16·PAR) | 16:9 |
  | 2 | FCB6 | 2W/(3·PAR) | 3:2 |
  | 3 | FCCC | 6.5W/(16·PAR) | VFP |
  | 4 | FD08 | 9W/(17·PAR) | 17:9 |
  | 5 | FCFC | 9W/(16·PAR) | 16:9 |
  | 6 | FD16 | 9W/(15·PAR) | 15:9 |

  - Byte `0x6395FCAF` `0x27 -> 0x34` gives 15:9; `-> 0x04` gives 3:2. CONFIRMED.
- **CreateInputParam TBB** `0x6394C53C` = `04 1d 06 09 1a 0c 0f`.
  - Entry 0 `0x04` -> `C544` (16:9); `0x06` -> `C548` (3:2); `0x0C` -> `C554` (15:9). CONFIRMED.

### V7. cfg and its getter — CONFIRMED [O]
- `0x6394D9E0` returns `0x640E0998 + 0xA2C = 0x640E13C4`.
- That address lies inside the image (the image ends at `0x6475E578`), and the image bytes at cfg+0x120/0x168/0x618..0x644 are all zero. So the values are set at run time, as the report says; there is no static initial value.

### V8. A3 does not touch the RC inputs — CONFIRMED [O]
- All 203 A3 units (modes bit 1) in `og_avcam_sites.h` were scanned by PA (= VA - 0x60000000).
- None falls in g, r4, cfg+0..0x740, the four TBBs, or the FE output-height words: the 2376 u16 at rec 0x0A `+0x62/+0x7E/+0xA6/+0xD2` (`0x63E0D7FA/816/83E/86A`) and the rec 0x19 equivalents.
- The A3 hits near those words are the input heights, 3392/3376 -> 3540/3524, at `0x63E0D818..0x63E0D864`, and the V step `0x63E0D9A4` (`0x16BA1889 -> 0x17B81889`, 5818 -> 6072).
- Bytes at the four 2376 sites read `48 09` (= 2376). The 5818 step reads `ba 16` at `0x63E0D9A6` and `0x63E12DA6`.
- Label nit: the second record is `fe_rec_19` (hex 0x19 = 25) in the site header. The report writes both "rec 25" and "rec 26"; the addresses are right.

### V9. Points left open (not refuted)
- The writer of cfg+0x618/0x61C was not found. Its runtime value is still unknown.
- The value of g (expected 0x100) is still unknown.
- What consumes `sp+0x198` downstream was not traced.
- The model "the hardware sy 1.0001 refutes the FE squeeze" is [I]. It stands: A3's 5818 -> 6072 step, if it had acted, predicts sy = 5818/6072 = 0.958.

### V10. Probe list changes
- **rcin:** replace `r5+0x4:8` with `r5+0x0:12` (sh + class W/H). Without sh, the base and class values cannot be read as pixels.
- **csread:** drop `r1+0x18:4`, which shows the value before the restore. Keep the PC (read r1 and r6).
- **New:**
  - `par:0x6395FB96` (r0 = PAR Q12);
  - `base:0x6395FBA0` with `r13+0x29C:4` (W'/H' u16 after the base pick) and `r13+0xFC:4` (sh);
  - `rcasp:0x635D76C2` with `r6+0x74:4` (num:den actually used).
