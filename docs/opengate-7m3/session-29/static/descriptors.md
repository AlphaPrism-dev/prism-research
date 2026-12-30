# ILCE-7M3 4.04 av-cam: sensor/DFE drive descriptors, full enumeration

Static analysis only (capstone listing `opengate-v17/scratch/a2/full.lst`, Unicorn used only to run pure selector
functions on the unmodified image). No QEMU, no camera, no input file modified.
Image: `av-cam.bin` sha1 `2fbfdda3...` (identical to the nflasha3 copy). VA = file offset + 0x635C6000.
Tags: [O] observed in bytes/disassembly, [E] earlier emulator measurement (cited doc), [I] inferred, [3P] kit claim.
Scratch scripts (all re-runnable): `scripts_locales/sesion-29/static/scratch/` -
`sel.py` (DFE selector), `d2f.py` (driver->DFE code), `fesel.py` (FE record selector), `reglist.py`,
`dfedec.py` (descriptor decoder), `master.py`, `tables.py` (generates the two tables below: `t_desc.md`, `t_modes.md`,
`master.json`).

## 0. Answers in short

1. **There is one table of 24 DFE descriptors** of 0xC8 bytes in `.data` `0x646EED1C..0x646F025C`, interleaved with
   0x14-byte "sync sub-objects". They have no absolute pointer anywhere in the image; they are reached only through the
   PC-relative switch `0x637AE764(_, dfe_code)` [O]. 0x646EFC18 (crop) and 0x646EEED0 (4K 24p) of the earlier docs
   are `R-4` of the descriptors `R = 0x646EFC1C` and `R = 0x646EEED4`; the "flag word" at `R-4` is **not** part of the
   descriptor, it is the last word of the preceding sync sub-object [O] (correction to A1/VERIFY_A1).
2. **Complete selection chain** [O]: camera settings -> driver mode code (`0x639336DC`/`0x63937A30`, APS-C remap
   `0x63D42290`) -> driver mode-set `0x637B418C` -> index n in `0x63E20978` (47 codes) -> {sensor register column
   `u32 0x63E20220+8n`, timing rows `0x63E20F58+0x18n` (NTSC) / `0x63E213C0+0x18n` (PAL), rt row `0x63E20398+0x20n`}
   ; driver code -> FE window record `0x637872C4(code, sub)`; driver code -> **DFE code** `0x638E2B64` (TBH switch,
   1..0xCA -> 0..0xA8) -> **descriptor** `0x637AE764` -> sync sub-object `0x637AE324(.., sync_mode 1..3)` ; DFE code ->
   RAM state object `0x637AE364` (`0x641FE5EC + k*0x1C`).
3. **Existing descriptors with >= 3900 lines: three, all stills, all single-channel (ch1)** [O]:
   `0x646EF230` (drv 0x0b/0x37/0x50/0xb0), `0x646EF3FC` (drv 0x68/0x4e/0xac), `0x646F00CC` (drv 0xc6):
   receiver 4343 lines x 763 words, link 4329 x 1526, image 4071 -> 4066, output 1517 words x 4066 (out 4064),
   ports 6048 px x 4067 lines, transfer list a template (period 800, lines 0 = filled at run time).
   Only the **"stills hi" drive 0x68 / 0x4e (n = 33/34, sensor column 1)** pairs it with a frame time short enough for
   24p: T14 `637,4500 / 637,4064`, mult 1 -> 2,866,500 clk = **25.12 fps at the 72 MHz clock** [O numbers, I clock];
   sensor window 59/2021 line pairs, step 1 -> **4042 rows**, mode byte `0x0001 = 0x01`. The 14-bit-looking stills
   drive 0x0b (column 0, H 1120) only reaches 14.29 fps.
4. **No movie descriptor reads more than 3519 receiver lines / 3412 sensor rows** [O]. All movie descriptors
   (4K24 `0x646EEED4`, 4K25 `0x646EF4EC`, 4K30 crop `0x646EFC1C`) are dual-channel (ch0 + ch1, left/right halves
   2816 + 3264 px written to ports +5C/+60, full line to +6C) and their FE records are selected with sub-index 10/25.
   The stills descriptors are single-channel ch1 and their FE record is only defined for sub-index 1;
   `0x637872C4(0x68, 10 or 25)` returns **NULL** [O, Unicorn]. So no existing full-height set is plug-compatible with
   the 4K movie pipeline; a hand-built hybrid (what kit tests 24/A1/A3 do) is the only route through the movie
   descriptors.
5. **The third-party "dev" patch does not select a descriptor** [O]: `0x635D6432` is byte 0 of a `tbb` jump table at
   `0x635D642E` (`tbb [pc, r3]`, r3 = `[[r4+8]+0x80]`, 0..6). Byte 0x14 -> 0x0E redirects case 0 to the code of case 2.
   The cases store a pair into `[sp+0x9C]/[sp+0x9E]`: case0 16/9, case1 4/3, case2 3/2, case3 16/6, case4 1/1,
   case5 15/9, case6 17/9, plus a class byte `[sp+0x4C]` (1,0,2,3,5,6,4) [O]. Reading [I, strong]: this is an
   aspect-ratio switch; the patch makes the 16:9 movie compute a **3:2 crop of the unchanged 16:9 readout**
   ((16/9)/(3/2) = 1.185, exactly the measured crop), which is why no FE/DFE/APL value changed in QEMU. It cannot add
   rows.

## 1. Where the descriptors are and how they are reached

### 1.1 The DFE descriptor selector `0x637AE764` [O]

- Signature `R = f(r0 unused, r1 = dfe_code, r2 unused)`; a compare tree on r1 (`0x637AE764 cmp r1,#0x3e ...`) ends in
  24 stubs `ldr r0,[pc,#imm]; add r0,pc; bx lr`. Example: code 4 -> stub `0x637AE8BE` (`1e 48 78 44`), literal
  `0x637AE938 = 0x00F40610`, `0x00F40610 + 0x637AE8C4 = 0x646EEED4`. Code 0 -> `0x637AE8CA`, literal `0x00F4134C`
  -> `0x646EFC1C`. Code 0x68 -> `0x637AE8C4`, literal `0x00F40C22` -> `0x646EF4EC`. Every code not listed returns the
  default `0x646F0194`.
- Callers: `0x637A1CD4` (DFE start, result passed to `0x637A23D4`), `0x637A44E6` (SGC/start block builder
  `0x637A4448`, r1 = `[param+4]` = DFE code), `0x637AE32C` (sync sub-object getter), and the "is any mode using slot X"
  scanners `0x63CE56C8`, `0x63CE5CA4..0x63CE5CF6` (loop code 0..0xA8, test `[R+0x18]`, `[R+0x38..0x44]`).
- `0x637AE324(a, code, c, d)`: `R = 0x637AE764(..)`, returns `[R + 0xB8 + 4*c]`, falling back to a GOT default when 0.
  `c` = sync mode: `+0xB8` (c=0) is 0 in every descriptor, `+0xBC/+0xC0/+0xC4` = sync modes 1/2/3.
- `0x637AE364(code, ch)`: parallel switch that returns a 0x1C-byte RAM state object `0x641FE5EC + k*0x1C` per
  descriptor group (`scratch/` run output); not geometry.
- Proof that the table is only reachable this way: a scan of every aligned word of the image for values in
  `0x646EED00..0x646F0250` finds only internal pointers (sync sub-object links), no GOT slot and no literal [O];
  a PC-relative scan (`pcrel.py`) finds exactly the 24 stubs above (+1 hit `0x637B48BA` into the sensor driver object
  `0x646F026C`).

### 1.2 Driver mode -> DFE code `0x638E2B64` [O]

`0x638E2B64(obj, drv_code)`: `subs r2,r1,#1; cmp r2,#0xc9; tbh [pc,r2,lsl#1]` -> one DFE code per driver code.
Callers `0x638E2FBC`, `0x638E309C`, `0x638E30B6`, `0x638E329E`, `0x638E32C8`, and `0x63D25DA8`, which stores it into
the start parameter block (`[sp+0x10]` = `param+4`) handed to `0x637A4448` [O]. Values for all 47 driver codes are in
the master table (Unicorn, pure function). Key ones: 0x1f -> 4, 0x89 -> 0x68, 0x13 -> 0, 0x68 -> 0x58, 0x4e -> 0x47,
0x0b -> 0x16, 0xac -> 0x8a.

### 1.3 The rest of the chain (for completeness, mostly from the map doc, re-checked statically)

| Step | Function / data | Input | Output | Tag |
| :--- | :--- | :--- | :--- | :--- |
| movie code source | `0x63937A30(obj, &code, &sub)` called from `0x63953CFA` | `[[obj+0xC]+4]` / `+0x10` (or `+0x18`/`+0x1C` if bit 7 of `[[obj+8]+0x68A]`); special cases on `[[obj+8]+0x528]==2`, `[[obj+8]+0x68C]` bits 0/2 | code, second word | [O] |
| **debug override** | `0x63937ABC..0x63937AC4`: `ldr r3,[GOT+0x4298]` = `0x6433AA40`; `ldr r3,[r3,#0x10]`; `cbz`; `str r3,[r1]` | word **`0x6433AA50`** (RAM, 0 in image) | if non-zero replaces the code | [O] |
| request builder | `0x63933290`, remap `0x63D42290` when `[[obj+8]+0x568]` (APS-C) | code | code' (0x1f->0x4d, 0x13->0x4c, 0x05->0x32 ...) | [O]/[E run24A] |
| aspect / RC crop | `0x635D642E tbb` on `[[r4+8]+0x80]` | 0..6 | aspect pair, class (see 0.5) | [O] / role [I] |
| driver mode-set | `0x637B418C` (vtable +0x20) -> `0x63CECFE6` lookup in `0x63E20978` (0x2F words) -> `+0xF4` `0x637B280C` | code | n; column `u32 0x63E20220+8n`; reglist `0x646F0320` column written to the sensor shadow | [O]/[E run21/22] |
| timing | T14/rt_t18 rows n: NTSC `0x63E20F58+0x18n` `{H,V,-,H2,V2,-}`, PAL `0x63E213C0+0x18n`, mult `u16 0x63E20398+0x20n+0x12` | n | SGC0 H/V, transfer pair | [O] |
| FE window record | `0x637872C4(req)`, `req[0]` = code, `req+8` = sub (10/25 movie, 0/1 others) | code, sub | `0x63E0A318 + rec*0x540` or NULL | [O, Unicorn] |
| DFE | `0x638E2B64` -> `0x637AE764` -> `0x637AE324` | code; sync mode | descriptor R; sync sub-object | [O] |

Selector inputs that matter for geometry: the driver code (one value, set per camera setting) and, for FE only, the
sub-index (10/25 alternate per channel in 4K, [E run23A]); the DFE sync mode (1..3); the APS-C flag (remap) and the
aspect index `[[settings]+0x80]` (crop computed after readout).

## 2. Descriptor layout (0xC8 bytes, base R as returned by `0x637AE764`) [O]

Every slot is either 0 or a pointer. "List" = `{u32 reg, u32 value}` pairs ending with reg 0, applied by
`0x637AE304` (`ldr r3,[r0],#8; ... str r2,[r3]`). ch0 = bank `0xFC0A1xxx`, ch1 = bank `0xFC0A2xxx`.

| Slot | Content | Vertical fields used below |
| :--- | :--- | :--- |
| +00 / +04 | receiver list ch0 / ch1 (`0xFC0A?208..?2C0`, 35 regs) | `?224` lines; `?244` hi = words-1; `?220` hi = H total-1 |
| +08 / +0C | link generator list (`?304..?3EC` + `?C00..?C7C`) | `?320` lo lines, hi H-1; `?344` hi words-1 |
| +10, +14, +20, +34, +40, +44, +64, +68, +74..+80, +B8 | always 0 | |
| +18 / +1C | image generator list (`?404..?478`, `?D00..?ED0`) | `?420` lines; `?43C` lo output lines |
| +24 / +28 / +2C | output-format lists, banks `0xFC0AD/AE/AF000` | `..620` hi words, lo lines; `..63C` lo out lines; `..314` total |
| +30 | `0xFC0A7A00..7C54` list (only `0x646EF5B4`) | |
| +38 / +3C | mux list (`0xFC0A7008..`, `0xFC0AD0D0..`) / short mux list | `7018` total, `701C` words/line, `7068` stride |
| +48 / +4C | transfer (TrsSgc) list ch0 / ch1 (`?508..?5B0`) | `?520` = (period-1)<<16 \| lines; `?524`; `?564` last line |
| +50 | transfer list bank `0xFC0AB5xx` (only `0x646EF5B4`) | |
| +54 | "l54" list `0xFC099100..913C` (12 regs) | |
| +58 | 16-word horizontal pair table `0x63E4DDxx` (`1520,42 / ...`), = the "+92 slot" of VERIFY_A1 | none |
| +5C / +60 / +6C / +70 | frame-memory port records, u16 `{stride, x, 0, width, lines, 0}` (A1's port5/6/9; +70 only in stills) | `lines` |
| +84..+90 | bit-pattern tables (LV descriptors only) | |
| +94/+98, +A4/+A8, +AC/+B0 | bit-pattern tables per channel (`0x63E19024`, `0x63E1DAF8`, `0x63E1D270` in 4K) | |
| +B4 | u32: 0x80 (4K, stills, 0x0f), 0x1E, 0x2D, 0x41, 0x17, 0 | role unknown |
| +BC / +C0 / +C4 | sync-mode 1/2/3 sub-objects, 0x14 B `{0, 0, lnkw ch0 list, lnkw ch1 list, flags 1/0x100/0x101}` | lnkw `+0x0C` lines |

Consumer example [O]: `0x637A7E1C` (link generator setup) gets R from its parameter (`0x63CE51A0` = `ldr r0,[r0,#4]`),
applies `[R+8]` (ch0) or `[R+0xC]` (ch1) through `0x637AE304`, then reads `[R+0x84]/[R+0x8C]` or `[R+0x88]/[R+0x90]`.

Correction [O]: A1 named `0x646EEED0` (0x101), `0x646EF4E8` (0x100), `0x646EFC18` (0x1) "flag words" of the
descriptors. They are the `flags` word of the sync sub-objects that sit just before the descriptors
(`0x646EEEC0`, `0x646EF4D8`, `0x646EFC08`) and belong to other descriptors' sync lists. A1's slot offsets "+4 rcv0 ...
+112 port9" are R+0x00 ... R+0x6C. The kit's lnkw10/11 (`0x63E1CA38/0x63E18C54`) are sync-mode-1 sub-object
`0x646EFCE4` of the 4K 24p descriptor (its `+BC`), lnkw30/31 (`0x63E18FFC/0x63E1C208`) its sync-mode-3 sub-object
`0x646EF4C4` (`+C4`). The crop descriptor uses different sub-objects (`0x646EF94C/0x646EF6A4/0x646EFFB4`).

## 3. All 24 DFE descriptors [O]

Values decoded from the lists (`dfedec.py`). "rcv" = lines / words / H total; "lnk" = lines / words; "img" =
lines / words / out lines; ports u16. ch = channels with lists (0 = bank 0xFC0A1, 1 = bank 0xFC0A2).

| # | descriptor R | DFE codes (selector 0x637AE764) | driver modes (n) | ch | rcv lines/words/Htot | lnk lines/words | img lines/words/out | OF +24 words x lines (out), total | OF +28 | mux +38 total/words/stride | trs ch period/lines/0x?524 | ports {slot: stride,x,width,lines} | +B4 | sync subobjs +BC/+C0/+C4 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | `0x646eed1c` | 0x38 | 0x44(16) | 0 | 0:1438/382/432 | 0:1424/778/868 | - | 520x1354 (1352), 0x1580a | - | 703040/520/2080 | - | - | 0x0 | 0x646efcf8,0x646efbf4,0x646eef9c |
| 1 | `0x646eede4` | 0x48,0x59,0x8d | 0x4f(39) 0x69(38) 0xaf(44) | 1 | 1:3239/503/553 | 1:3225/1019/1109 | 1:2979/1008/2974 | 1013x2974 (2972), 0x1e815 | 1008x2978 (2976) | 998592/336/1344 | 1:800/0/599 | +60:4032,0,4032,2975 +70:4032,0,4032,2979 | 0x80 | 0,0,0 |
| 2 | `0x646eeed4` | 0x4 | 0x1f(28) | 0+1 | 0:3519/763/813 ; 1:3519/763/813 | 0:3505/764/854 ; 1:3505/819/909 | 0:3441/764/3436 ; 1:3441/819/3436 | 760x3436 (3426), 0x4fb72 | - | 2603760/760/6080 | 0:836/3436/635 | +5c:6080,0,2816,3437 +60:6080,2816,3264,3437 +6c:6080,0,6080,3437 | 0x80 | 0x646efce4,0x646eeeac,0x646ef4c4 |
| 3 | `0x646eefc4` | 0x1d | 0x2f(40) | 0 | 0:356/382/432 | 0:354/764/854 | - | 760x342 (340), 0x7f48 | - | 258400/760/3040 | - | - | 0x0 | 0,0,0 |
| 4 | `0x646ef08c` | 0x39 | 0x45(17) | 0 | 0:1068/252/302 | 0:1054/522/612 | - | 352x996 (994), 0xab5b | - | 349888/352/1408 | - | - | 0x0 | 0x646ef85c,0x646f00a4,0x646efa50 |
| 5 | `0x646ef154` | 0x24,0x2a,0x35,0x42,0x57 | 0x30(8) 0x36(12) 0x3f(9) 0x58(10) 0x67(11) | 0 | 0:500/252/302 | 0:486/522/612 | - | 352x428 (426), 0x49bb | - | 149952/352/1408 | - | - | 0x0 | 0x646ef690,0x646ef67c,0x646efec4 |
| 6 | `0x646ef230` | 0x16,0x2b,0x84,0x8e | 0x0b(30) 0x37(31) 0x50(32) 0xb0(42) | 1 | 1:4343/763/813 | 1:4329/1526/1616 | 1:4071/1512/4066 | 1517x4066 (4064), 0x3e8dc | 1512x4066 (4064) | 2048256/504/2016 | 1:800/0/599 | +60:6048,0,6048,4067 +70:6048,0,6048,4067 | 0x80 | 0,0,0 |
| 7 | `0x646ef30c` | 0x86 | 0xa8(6) | 0 | 0:894/382/432 | 0:880/778/868 | - | 520x810 (808), 0xcdea | - | 420160/520/2080 | - | - | 0x1e | 0x646eed08,0x646efa28,0x646efe9c |
| 8 | `0x646ef3fc` | 0x47,0x58,0x8a | 0x4e(34) 0x68(33) 0xac(41) | 1 | 1:4343/763/813 | 1:4329/1526/1616 | 1:4071/1512/4066 | 1517x4066 (4064), 0x3e8dc | 1512x4066 (4064) | 2048256/504/2016 | 1:800/0/599 | +60:6048,0,6048,4067 +70:6048,0,6048,4067 | 0x80 | 0,0,0 |
| 9 | `0x646ef4ec` | 0x68 | 0x89(27) | 0+1 | 0:3519/763/813 ; 1:3519/763/813 | 0:3505/764/854 ; 1:3505/819/909 | 0:3441/764/3436 ; 1:3441/819/3436 | 760x3436 (3426), 0x4fb72 | - | 2603760/760/6080 | 0:823/3436/635 | +5c:6080,0,2816,3437 +60:6080,2816,3264,3437 +6c:6080,0,6080,3437 | 0x80 | 0x646efce4,0x646eeeac,0x646ef4c4 |
| 10 | `0x646ef5b4` | 0x3d,0x3e | 0x4c(24) 0x4d(25) | 0 | 0:2289/523/573 | 0:2275/1013/1103 | 0:2223/976/2218 | 488x2218 (2216), 0x210be | 492x2210 (2208) | 1081408/488/3904 | 0:880/2218/679 | +5c:3904,0,3904,2219 +6c:3904,0,3904,2219 | 0x80 | 0x646efc08,0x646efeb0,0x646eeec0 |
| 11 | `0x646ef6b8` | 0x45 | 0x59(23) | 0 | 0:1183/260/310 | 0:1169/533/623 | 0:1119/504/1114 | 504x1114 (1112), 0x11264 | - | 560448/504/2016 | - | - | 0x41 | 0x646ef3e8,0x646ef938,0x646effc8 |
| 12 | `0x646ef780` | 0x25,0x44 | 0x31(13) 0x57(15) | 0 | 0:668/252/302 | 0:654/522/612 | - | 352x596 (594), 0x669b | - | 209088/352/1408 | - | - | 0x17 | 0x646f00b8,0x646ef2f8,0x646eefb0 |
| 13 | `0x646ef870` | 0xa7 | 0xc9(46) | 1 | 1:3239/503/553 | 1:3225/1019/1109 | 1:2979/1008/2974 | 1013x2974 (2972), 0x1e815 | 1008x2978 (2976) | 998592/336/1344 | 1:800/0/599 | +60:4032,0,4032,2975 +70:4032,0,4032,2979 | 0x80 | 0,0,0 |
| 14 | `0x646ef960` | 0x17,0x18 | 0x05(18) 0x07(19) | 0 | 0:1229/382/432 | 0:1215/778/868 | 0:1153/520/1148 | 520x1148 (1146), 0x123bc | - | 595920/520/2080 | 0:910/1153/709 | +5c:2080,0,2080,1149 +6c:2080,0,2080,1149 | 0x2d | 0x646effa0,0x646ef4d8,0x646ef848 |
| 15 | `0x646efa64` | 0x26,0x27 | 0x32(21) 0x33(22) | 0 | 0:1183/260/310 | 0:1169/533/623 | 0:1119/504/1114 | 504x1114 (1112), 0x11264 | - | 560448/504/2016 | 0:910/1119/709 | +5c:2016,0,2016,1115 +6c:2016,0,2016,1115 | 0x41 | 0x646ef3e8,0x646ef938,0x646effc8 |
| 16 | `0x646efb2c` | 0x87 | 0xa9(14) | 0 | 0:668/252/302 | 0:654/522/612 | - | 352x596 (594), 0x669b | - | 209088/352/1408 | - | - | 0x17 | 0x646f00b8,0x646ef2f8,0x646eefb0 |
| 17 | `0x646efc1c` | 0x0 | 0x13(26) | 0+1 | 0:2929/635/685 ; 1:2929/635/685 | 0:2915/635/725 ; 1:2915/658/748 | 0:2859/635/2854 ; 1:2859/658/2854 | 632x2854 (2852), 0x37108 | - | 1802464/632/5056 | 0:800/2854/599 | +5c:5056,0,2432,2855 +60:5056,2432,2624,2855 +6c:5056,0,5056,2855 | 0x80 | 0x646ef94c,0x646ef6a4,0x646effb4 |
| 18 | `0x646efd0c` | 0x1c | 0x0f(29) | 0 | 0:831/763/813 | 0:771/1529/1619 | 0:739/1519/734 | 1519x734 (732), 0x22125 | - | 1111908/1519/6076 | - | - | 0x80 | 0,0,0 |
| 19 | `0x646efdd4` | 0x3a | 0x46(20) | 0 | 0:1229/382/432 | 0:1215/778/868 | 0:1153/520/1148 | 520x1148 (1146), 0x123bc | - | 595920/520/2080 | - | - | 0x2d | 0x646effa0,0x646ef4d8,0x646ef848 |
| 20 | `0x646efed8` | 0x29,0x2c,0x85,0x91 | 0x35(35) 0x38(36) 0x51(37) 0xb3(45) | 1 | 1:3239/503/553 | 1:3225/1019/1109 | 1:2979/1008/2974 | 1013x2974 (2972), 0x1e815 | 1008x2978 (2976) | 998592/336/1344 | 1:800/0/599 | +60:4032,0,4032,2975 +70:4032,0,4032,2979 | 0x80 | 0,0,0 |
| 21 | `0x646effdc` | 0x15,0x1a,0x1b,0x3f,0x56 | 0x01(0) 0x0a(4) 0x12(1) 0x08(2) 0x66(3) | 0 | 0:664/382/432 | 0:650/778/868 | - | 520x580 (578), 0x9384 | - | 300560/520/2080 | - | - | 0x0 | 0x646ef21c,0x646ef3d4,0x646efa3c |
| 22 | `0x646f00cc` | 0xa4 | 0xc6(43) | 1 | 1:4343/763/813 | 1:4329/1526/1616 | 1:4071/1512/4066 | 1517x4066 (4064), 0x3e8dc | 1512x4066 (4064) | 2048256/504/2016 | 1:800/0/599 | +60:6048,0,6048,4067 +70:6048,0,6048,4067 | 0x80 | 0,0,0 |
| 23 | `0x646f0194` | default (all others) | 0x03(5) 0x55(7) | 0 | 0:894/382/432 | 0:880/778/868 | - | 520x810 (808), 0xcdea | - | 420160/520/2080 | - | - | 0x1e | 0x646eed08,0x646efa28,0x646efe9c |

Groups (identical vertical geometry): 4K 24p/25p (2, 9; differ only in the transfer list, 836 vs 823 period);
FF stills (6, 8, 22; differ only in `+28` OF word `0xFC0AE008` and mux `+38/+3C` bit fields); APS-C stills (1, 13, 20);
HD (14, 19; 19 has no transfer list); APS-C HD (11, 15); LV families 0/3/4/5/7/12/16/21/23.

## 4. All 47 driver modes with their full selection (sensor + timing + FE + DFE)

Sensor registers from reglist `0x646F0320` column `u32 0x63E20220+8n` (rows: `0x0001` at `0x646F0338`, `0x0003`
`0x646F0368`, `0x0012` `0x646F04D0`, `0x002C` `0x646F0650`, `0x002E` `0x646F0668`, `0x023C` `0x646F0AE8`, `0x0717`
`0x646F12E0`, `0x0728/29` `0x646F13B8/D0`, `0x072A/2B` `0x646F13E8/1400`; byte for column c at row+4+c).
Sensor rows = `2*B*k` with A = `0x0728` start, B = `0x072A` count (line pairs), k = `0x0717`/2 (map doc reading [I]).
fps = 72e6 / (H*V*mult) [O numbers, I clock; 4K24 gives exactly 23.976]. "FE rec" from `0x637872C4` (Unicorn).
"DFE vertical" = receiver / image / output (out) / port lines of the selected descriptor. Role column: [E] = seen in
QEMU runs of the map doc, [O remap] = from the `0x63D42290` pairs, others [I].

| n | drv | role (tag) | col | 0x0001 | 0x0003 | 0x0012 | 0x002C/2E | 0x023C | sensor V window A/B/k -> rows | NTSC H,V [H2,V2] xmult | fps (72 MHz) | PAL H,V fps | FE record(sub) read -> out | DFE code | descriptor R | DFE vertical rcv/img/of(out)/port lines | DFE width (of words, port px) | trs period/lines |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | 0x01 | boot / default LV [E run22] | 11 | 0x10 | 0x12 | 0x1b | 0/21 | 0x6d | none (decimated) | 420,2860 x1 | 59.940 | 400,3600 50.00 | r9(s0) 2016x578 -> 2000x570 | 0x15 | `0x646effdc` | 664/-/580(578)/- | 520 w, - px | - |
| 1 | 0x12 | LV 119.88 (col 11) [I] | 11 | 0x10 | 0x12 | 0x1b | 0/21 | 0x6d | none (decimated) | 420,1430 x1 | 119.880 | 400,1800 100.00 | r9(s0) 2016x578 -> 2000x570 | 0x1b | `0x646effdc` | 664/-/580(578)/- | 520 w, - px | - |
| 2 | 0x08 | LV/AF 239.76 [I] | 11 | 0x10 | 0x12 | 0x1b | 0/21 | 0x6d | none (decimated) | 420,715 x1 | 239.760 | 400,900 200.00 | r9(s0) 2016x578 -> 2000x570 | 0x3f | `0x646effdc` | 664/-/580(578)/- | 520 w, - px | - |
| 3 | 0x66 | LV/AF 252 [I] | 11 | 0x10 | 0x12 | 0x1b | 0/21 | 0x6d | none (decimated) | 420,680 x1 | 252.101 | 400,680 264.71 | r14(s1) 2016x578 -> 2000x570 | 0x56 | `0x646effdc` | 664/-/580(578)/- | 520 w, - px | - |
| 4 | 0x0a | LV/AF 252 [I] | 11 | 0x10 | 0x12 | 0x1b | 0/21 | 0x6d | none (decimated) | 420,680 x1 | 252.101 | 400,680 264.71 | r14(s1) 2016x578 -> 2000x570 | 0x1a | `0x646effdc` | 664/-/580(578)/- | 520 w, - px | - |
| 5 | 0x03 | photo live view 59.94 [E run22] | 7 | 0x0a | 0x13 | 0x1a | 0/21 | 0x6d | none (decimated) | 420,2860 x1 | 59.940 | 400,3600 50.00 | r17(s0) 2016x808 -> 2000x798 | 0x1e | `0x646f0194` | 894/-/810(808)/- | 520 w, - px | - |
| 6 | 0xa8 | LV variant (col 8) [I] | 8 | 0x0c | 0x13 | 0x1a | 0/21 | 0x6d | none (decimated) | 420,2860 x1 | 59.940 | 400,3600 50.00 | r17(s0) 2016x808 -> 2000x798,r19(s1) 2016x808 -> 2000x798 | 0x86 | `0x646ef30c` | 894/-/810(808)/- | 520 w, - px | - |
| 7 | 0x55 | photo LV 119.88 [I] | 7 | 0x0a | 0x13 | 0x1a | 0/21 | 0x6d | none (decimated) | 420,1430 x1 | 119.880 | 400,1800 100.00 | r17(s0) 2016x808 -> 2000x798 | 0x41 | `0x646f0194` | 894/-/810(808)/- | 520 w, - px | - |
| 8 | 0x30 | APS-C remap of 0x01 [O remap] | 12 | 0x12 | 0x12 | 0x15 | 6/15 | 0x6d | none (decimated) | 525,2288 x1 | 59.940 | 576,2500 50.00 | r21(s0) 1344x406 -> 1312x374 | 0x24 | `0x646ef154` | 500/-/428(426)/- | 352 w, - px | - |
| 9 | 0x3f | APS-C remap of 0x12 [O] | 12 | 0x12 | 0x12 | 0x15 | 6/15 | 0x6d | none (decimated) | 525,1144 x1 | 119.880 | 576,1250 100.00 | r21(s0) 1344x406 -> 1312x374 | 0x35 | `0x646ef154` | 500/-/428(426)/- | 352 w, - px | - |
| 10 | 0x58 | APS-C remap of 0x08 [O] | 12 | 0x12 | 0x12 | 0x15 | 6/15 | 0x6d | none (decimated) | 525,572 x1 | 239.760 | 576,625 200.00 | r21(s0) 1344x406 -> 1312x374 | 0x42 | `0x646ef154` | 500/-/428(426)/- | 352 w, - px | - |
| 11 | 0x67 | APS-C 263.7 [I] | 12 | 0x12 | 0x12 | 0x15 | 6/15 | 0x6d | none (decimated) | 525,520 x1 | 263.736 | 525,520 263.74 | r23(s1) 1344x406 -> 1312x374 | 0x57 | `0x646ef154` | 500/-/428(426)/- | 352 w, - px | - |
| 12 | 0x36 | APS-C remap of 0x0a [O] | 12 | 0x12 | 0x12 | 0x15 | 6/15 | 0x6d | none (decimated) | 525,520 x1 | 263.736 | 525,520 263.74 | r23(s1) 1344x406 -> 1312x374 | 0x2a | `0x646ef154` | 500/-/428(426)/- | 352 w, - px | - |
| 13 | 0x31 | APS-C photo LV [E run24A] | 9 | 0x0d | 0x12 | 0x14 | 6/15 | 0x6d | none (decimated) | 525,2288 x1 | 59.940 | 576,2500 50.00 | r25(s0) 1344x564 -> 1312x524 | 0x25 | `0x646ef780` | 668/-/596(594)/- | 352 w, - px | - |
| 14 | 0xa9 | APS-C remap of 0xa8 [O] | 10 | 0x0f | 0x13 | 0x14 | 6/15 | 0x6d | none (decimated) | 525,2288 x1 | 59.940 | 576,2500 50.00 | r25(s0) 1344x564 -> 1312x524 | 0x87 | `0x646efb2c` | 668/-/596(594)/- | 352 w, - px | - |
| 15 | 0x57 | APS-C remap of 0x55 [O] | 9 | 0x0d | 0x12 | 0x14 | 6/15 | 0x6d | none (decimated) | 525,1144 x1 | 119.880 | 576,1250 100.00 | r25(s0) 1344x564 -> 1312x524 | 0x44 | `0x646ef780` | 668/-/596(594)/- | 352 w, - px | - |
| 16 | 0x44 | 3:2 full-height LV, 1/3x1/3 (FE rec 28) [I] | 5 | 0x04 | 0x13 | 0x1a | 0/21 | 0x6d | none (decimated) | 420,2860 x1 | 59.940 | 400,3600 50.00 | r28(s0) 2016x1350 -> 2000x1332 | 0x38 | `0x646eed1c` | 1438/-/1354(1352)/- | 520 w, - px | - |
| 17 | 0x45 | APS-C remap of 0x44 [O] | 6 | 0x07 | 0x12 | 0x14 | 6/15 | 0x6d | 599/493/3 -> 2958 | 525,2288 x1 | 59.940 | 576,2500 50.00 | r11(s0) 1344x942 -> 1312x872 | 0x39 | `0x646ef08c` | 1068/-/996(994)/- | 352 w, - px | - |
| 18 | 0x05 | XAVC S HD 60p/30p, AVCHD [E run23] | 17 | 0x1d | 0x12 | 0x16 | 4/17 | 0x6d | 371/569/3 -> 3414 | 455,2640 [910,1154] x1 | 59.940 | 525,2740 50.05 | r12(s0) 2016x1146 -> 2000x1124 | 0x17 | `0x646ef960` | 1229/1153/1148(1146)/1149 | 520 w, 2080 px | 910/1153 |
| 19 | 0x07 | XAVC S HD 24p [E run18/21] | 17 | 0x1d | 0x12 | 0x16 | 4/17 | 0x6d | 371/569/3 -> 3414 | 455,3300 [910,1154] x1 | 47.952 | 1,1 n/a | r12(s0) 2016x1146 -> 2000x1124 | 0x18 | `0x646ef960` | 1229/1153/1148(1146)/1149 | 520 w, 2080 px | 910/1153 |
| 20 | 0x46 | XAVC S HD 120p [E run22C] | 17 | 0x1d | 0x12 | 0x16 | 4/17 | 0x6d | 371/569/3 -> 3414 | 455,1320 x1 | 119.880 | 525,1370 100.10 | r6(s10) 1248x1146 -> 1242x1124,r1(s25) 1248x1146 -> 1238x1124 | 0x3a | `0x646efdd4` | 1229/1153/1148(1146)/- | 520 w, - px | - |
| 21 | 0x32 | APS-C HD 60p/30p [O remap] | 18 | 0x24 | 0x12 | 0x10 | 10/11 | 0x6d | 977/550/2 -> 2200 | 455,2640 [910,1120] x1 | 59.940 | 525,2740 50.05 | r5(s0) 1952x1112 -> 1920x1080 | 0x26 | `0x646efa64` | 1183/1119/1114(1112)/1115 | 504 w, 2016 px | 910/1119 |
| 22 | 0x33 | APS-C HD 24p [O remap] | 18 | 0x24 | 0x12 | 0x10 | 10/11 | 0x6d | 977/550/2 -> 2200 | 455,3300 [910,1120] x1 | 47.952 | 1,1 n/a | r5(s0) 1952x1112 -> 1920x1080 | 0x27 | `0x646efa64` | 1183/1119/1114(1112)/1115 | 504 w, 2016 px | 910/1119 |
| 23 | 0x59 | APS-C HD 120p [O remap] | 18 | 0x24 | 0x12 | 0x10 | 10/11 | 0x6d | 977/550/2 -> 2200 | 455,1320 x1 | 119.880 | 525,1370 100.10 | r8(s10) 1216x1112 -> 1208x1080,r13(s25) 1216x1112 -> 1208x1080 | 0x45 | `0x646ef6b8` | 1183/1119/1114(1112)/- | 504 w, - px | - |
| 24 | 0x4c | APS-C/S35 4K 30p [O remap] | 16 | 0x1a | 0x12 | 0x11 | 10/11 | 0x6d | 983/1097/1 -> 2194 | 455,2640 [880,1109] x2 | 29.970 | 525,2740 25.03 | r16(s10) 2176x2208 -> 2164x2160,r18(s25) 2208x2208 -> 2188x2160 | 0x3d | `0x646ef5b4` | 2289/2223/2218(2216)/2219 | 488 w, 3904 px | 880/2218 |
| 25 | 0x4d | APS-C/S35 4K 24p [E run24A] | 16 | 0x1a | 0x12 | 0x11 | 10/11 | 0x6d | 983/1097/1 -> 2194 | 455,3300 [880,1109] x2 | 23.976 | 1,1 n/a | r16(s10) 2176x2208 -> 2164x2160,r18(s25) 2208x2208 -> 2188x2160 | 0x3e | `0x646ef5b4` | 2289/2223/2218(2216)/2219 | 488 w, 3904 px | 880/2218 |
| 26 | 0x13 | 4K 30p (1.2x crop) [E run22D] | 15 | 0x18 | 0x12 | 0x13 | 8/13 | 0x6d | 665/1415/1 -> 2830 | 440,2730 [800,1427] x2 | 29.970 | 1,1 n/a | r20(s10) 2752x2852 -> 2746x2820,r2(s25) 2720x2852 -> 2714x2820 | 0x00 | `0x646efc1c` | 2929/2859/2854(2852)/2855 | 632 w, 5056 px | 800/2854 |
| 27 | 0x89 | 4K 25p (PAL) [I] | 14 | 0x16 | 0x12 | 0x17 | 4/17 | 0x30 | 373/1706/1 -> 3412 | 1,1 x2 | n/a | 525,2740 25.03 | r10(s10) 3168x3426 -> 3156x3376,r26(s25) 3200x3426 -> 3164x3376 | 0x68 | `0x646ef4ec` | 3519/3441/3436(3426)/3437 | 760 w, 6080 px | 823/3436 |
| 28 | 0x1f | 4K 24p [E run22B] | 14 | 0x16 | 0x12 | 0x17 | 4/17 | 0x30 | 373/1706/1 -> 3412 | 525,2860 [836,1718] x2 | 23.976 | 1,1 n/a | r10(s10) 3168x3426 -> 3156x3376,r26(s25) 3200x3426 -> 3164x3376 | 0x04 | `0x646eeed4` | 3519/3441/3436(3426)/3437 | 760 w, 6080 px | 836/3436 |
| 29 | 0x0f | full-width, ~1/5 vertical, 59.94; role unknown [I] | 4 | 0x01 | 0x13 | 0x1b | 0/21 | 0x6d | 59/2021/1 -> 4042 | 1300,924 x1 | 59.940 | 1440,1000 50.00 | r3(s0) 1056x732 -> 1024x684 | 0x1c | `0x646efd0c` | 831/739/734(732)/- | 1519 w, - px | - |
| 30 | 0x0b | FF stills, 14-bit readout [I] | 0 | 0x00 | 0x12 | 0x1b | 0/21 | 0x6d | 59/2021/1 -> 4042 | 1120,4500 [1120,4064] x1 | 14.286 | 1120,4500 14.29 | r22(s1) 2016x4056 -> 2000x4000 | 0x16 | `0x646ef230` | 4343/4071/4066(4064)/4067 | 1517 w, 6048 px | 800/runtime |
| 31 | 0x37 | FF stills [I] | 0 | 0x00 | 0x12 | 0x1b | 0/21 | 0x6d | 59/2021/1 -> 4042 | 1120,4500 [1120,4064] x1 | 14.286 | 1120,4500 14.29 | r22(s1) 2016x4056 -> 2000x4000 | 0x2b | `0x646ef230` | 4343/4071/4066(4064)/4067 | 1517 w, 6048 px | 800/runtime |
| 32 | 0x50 | FF stills [I] | 0 | 0x00 | 0x12 | 0x1b | 0/21 | 0x6d | 59/2021/1 -> 4042 | 1120,4500 [1120,4064] x1 | 14.286 | 1120,4500 14.29 | r22(s1) 2016x4056 -> 2000x4000 | 0x84 | `0x646ef230` | 4343/4071/4066(4064)/4067 | 1517 w, 6048 px | 800/runtime |
| 33 | 0x68 | FF stills hi-speed (12-bit?) [I] | 1 | 0x01 | 0x12 | 0x1b | 0/21 | 0x6d | 59/2021/1 -> 4042 | 637,4500 [637,4064] x1 | 25.118 | 637,4500 25.12 | r24(s1) 2016x4056 -> 2000x4000 | 0x58 | `0x646ef3fc` | 4343/4071/4066(4064)/4067 | 1517 w, 6048 px | 800/runtime |
| 34 | 0x4e | FF stills hi-speed [I] | 1 | 0x01 | 0x12 | 0x1b | 0/21 | 0x6d | 59/2021/1 -> 4042 | 637,4500 [637,4064] x1 | 25.118 | 637,4500 25.12 | r24(s1) 2016x4056 -> 2000x4000 | 0x47 | `0x646ef3fc` | 4343/4071/4066(4064)/4067 | 1517 w, 6048 px | 800/runtime |
| 35 | 0x35 | APS-C stills [I] | 2 | 0x02 | 0x12 | 0x15 | 6/15 | 0x6d | 605/1475/1 -> 2950 | 1120,3260 [1120,2976] x1 | 19.720 | 1120,3260 19.72 | r27(s1) 1344x2822 -> 1312x2624 | 0x29 | `0x646efed8` | 3239/2979/2974(2972)/2979 | 1013 w, 4032 px | 800/runtime |
| 36 | 0x38 | APS-C stills [I] | 2 | 0x02 | 0x12 | 0x15 | 6/15 | 0x6d | 605/1475/1 -> 2950 | 1120,3260 [1120,2976] x1 | 19.720 | 1120,3260 19.72 | r27(s1) 1344x2822 -> 1312x2624 | 0x2c | `0x646efed8` | 3239/2979/2974(2972)/2979 | 1013 w, 4032 px | 800/runtime |
| 37 | 0x51 | APS-C stills [I] | 2 | 0x02 | 0x12 | 0x15 | 6/15 | 0x6d | 605/1475/1 -> 2950 | 1120,3260 [1120,2976] x1 | 19.720 | 1120,3260 19.72 | r27(s1) 1344x2822 -> 1312x2624 | 0x85 | `0x646efed8` | 3239/2979/2974(2972)/2979 | 1013 w, 4032 px | 800/runtime |
| 38 | 0x69 | APS-C stills hi-speed [I] | 3 | 0x03 | 0x12 | 0x15 | 6/15 | 0x6d | 605/1475/1 -> 2950 | 800,3260 [800,2976] x1 | 27.607 | 800,3260 27.61 | r27(s1) 1344x2822 -> 1312x2624 | 0x59 | `0x646eede4` | 3239/2979/2974(2972)/2979 | 1013 w, 4032 px | 800/runtime |
| 39 | 0x4f | APS-C stills hi-speed [I] | 3 | 0x03 | 0x12 | 0x15 | 6/15 | 0x6d | 605/1475/1 -> 2950 | 800,3260 [800,2976] x1 | 27.607 | 800,3260 27.61 | r27(s1) 1344x2822 -> 1312x2624 | 0x48 | `0x646eede4` | 3239/2979/2974(2972)/2979 | 1013 w, 4032 px | 800/runtime |
| 40 | 0x2f | thin strip 197 fps (flicker/AF?) [I] | 13 | 0x15 | 0x17 | 0xae | 0/0 | 0x6d | none (decimated) | 960,380 x1 | 197.368 | 960,380 197.37 | r0(s1) 3040x340 -> 3024x320 | 0x1d | `0x646eefc4` | 356/-/342(340)/- | 760 w, - px | - |
| 41 | 0xac | FF capture, ext. timed (V=1) [I] | 0 | 0x00 | 0x12 | 0x1b | 0/21 | 0x6d | 59/2021/1 -> 4042 | 800,1 [256,16002] x1 | n/a (V=1) | 800,1 n/a | r4(s1) 6048x4064 -> 6000x4000 | 0x8a | `0x646ef3fc` | 4343/4071/4066(4064)/4067 | 1517 w, 6048 px | 800/runtime |
| 42 | 0xb0 | FF capture, ext. timed [I] | 0 | 0x00 | 0x12 | 0x1b | 0/21 | 0x6d | 59/2021/1 -> 4042 | 800,1 [293,16002] x1 | n/a (V=1) | 800,1 n/a | r4(s1) 6048x4064 -> 6000x4000 | 0x8e | `0x646ef230` | 4343/4071/4066(4064)/4067 | 1517 w, 6048 px | 800/runtime |
| 43 | 0xc6 | FF capture, ext. timed [I] | 0 | 0x00 | 0x12 | 0x1b | 0/21 | 0x6d | 59/2021/1 -> 4042 | 800,1 [330,8001] x1 | n/a (V=1) | 800,1 n/a | r7(s1) 6048x4064 -> 6000x4000 | 0xa4 | `0x646f00cc` | 4343/4071/4066(4064)/4067 | 1517 w, 6048 px | 800/runtime |
| 44 | 0xaf | APS-C capture, ext. timed [I] | 0 | 0x00 | 0x12 | 0x1b | 0/21 | 0x6d | 59/2021/1 -> 4042 | 800,1 [256,7812] x1 | n/a (V=1) | 800,1 n/a | r29(s1) 4032x2976 -> 3936x2624 | 0x8d | `0x646eede4` | 3239/2979/2974(2972)/2979 | 1013 w, 4032 px | 800/runtime |
| 45 | 0xb3 | APS-C capture [I] | 0 | 0x00 | 0x12 | 0x1b | 0/21 | 0x6d | 59/2021/1 -> 4042 | 800,1 [293,7812] x1 | n/a (V=1) | 800,1 n/a | r29(s1) 4032x2976 -> 3936x2624 | 0x91 | `0x646efed8` | 3239/2979/2974(2972)/2979 | 1013 w, 4032 px | 800/runtime |
| 46 | 0xc9 | APS-C capture [I] | 0 | 0x00 | 0x12 | 0x1b | 0/21 | 0x6d | 59/2021/1 -> 4042 | 800,1 [330,3906] x1 | n/a (V=1) | 800,1 n/a | r15(s1) 4032x2976 -> 3936x2624 | 0xa7 | `0x646ef870` | 3239/2979/2974(2972)/2979 | 1013 w, 4032 px | 800/runtime |

## 5. Full-height candidates (goal: >= 3900 rows at <= 30 fps)

| Drive | Sensor rows | Frame (72 MHz) | DFE descriptor | FE record | Movie-pipeline compatible? |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **0x68 / 0x4e (n33/34, col 1)** | 4042 (59/2021, k1), mode byte 0x01 | 637 x 4500 = 2,866,500 clk, **25.12 fps**; readout pair 637 x 4064 | `0x646EF3FC`: rcv 4343, img 4071->4066, OF 1517 w x 4066 (4064), ports 6048 x 4067, ch1 only | rec 24, sub 1 only: 2016x4056 -> 2000x4000 | no: single channel, FE sub 10/25 -> NULL, ports +60/+70 (stills), mux 504 w / stride 2016 |
| 0x0b / 0x37 / 0x50 (n30-32, col 0) | 4042, mode byte 0x00 | 1120 x 4500, 14.29 fps | `0x646EF230` (same geometry) | rec 22 (2016x4056) | no, and too slow for 24p |
| 0xac / 0xb0 / 0xc6 (n41-43, col 0) | 4042 | V = 1 sentinel (externally timed capture), pair 2 = 256..330 x 16002/8001 | `0x646EF3FC`/`0x646EF230`/`0x646F00CC` | rec 4/7: **6048x4064 -> 6000x4000** | no (capture, not streaming) |
| 0x0f (n29, col 4) | window 4042 but `0x0003 = 0x13` (decimated) | 1300 x 924, 59.94 | `0x646EFD0C`: rcv 831, OF 1519 w x 734 | rec 3 (1056x732) | full width, ~1/5.5 height only |
| 0x44 (n16, col 5) / 0x03 (n5, col 7) | no window, decimated | 59.94 | LV descriptors, 1354 / 808 lines | rec 28 2016x1350 (3:2) / rec 17 2016x808 | full height but 1/3 H x 1/3 or 1/5 V |

Facts that follow [O arithmetic on the tables]:
- The **only stock streaming-rate full-height, full-width readout** is drive 0x68/0x4e: 4064 rows in 4064 x 637 =
  2,588,768 clk = 35.95 ms, inside a 23.976 frame (3,003,000 clk, 86.2 %). For exact 23.976 at H 637 the V total
  would be 4714.3 (not an integer); at the stock V 4500 it runs at 25.12 fps.
- Its transfer template has period 800 and lines 0 (`0xFC0A2520 = 0x031F0000`, `0xFC0A2564 = 0x0FE20000` = 4066).
  The run-time writer `TrsSgcStart` (`0x637A3F68`, stills exposure-read stage) writes (H-1, V*mult-1) from the
  capture block (r3 report) [O code]; for n33 that block holds 637/4500, so **a stock 637-clock period with 4066
  full-width lines very probably exists in stills hi-speed** [I]. If confirmed, the "707 is below every stock period"
  objection to test 24 is weaker than stated (637 < 707), but the 637 run is single-channel with a different mux format
  (504 words/line, stride 2016, vs 760 / 6080 in 4K) [O], so it is not a like-for-like bandwidth precedent [I].
- Per-port memory for stills: 6048 x 4067 = 24,597,216 B < 0x1800000 (25,165,824) [O arithmetic]; same order as
  test 24's 6080 x 4061.
- Width units differ between pipelines: receiver words are 763 in 4K24 and in stills (same sensor line), link words
  764+819 (two channels) vs 1526 (one channel), OF 760 vs 1517 words [O]. FE units also differ (4K rec 10: 3168 read
  width; stills rec 4: 6048) [O].

## 6. What this means for Modes A1/A3/B and Mode C

- A1/A3 keep the 4K dual-channel descriptor and stretch its vertical numbers by hand. The nearest stock reference for
  those numbers is the stills-hi set (rcv 4343, lnk 4329, img 4071, OF 4066/4064, port 4067, sensor window 59/2021)
  [O]; A1 uses 61/2018 and +624 everywhere (4143/4129/4065/4060/4061) - i.e. receiver/link margins 200 lines smaller
  than the stock full-height receiver (4343) [O arithmetic]. If A1 is rebuilt, the stills-hi descriptor is the
  in-firmware template for the vertical words (rcv `?224`, lnk `?320`, img `?420/?43C`, OF `..620/..63C`, ports)
  [I].
- Mode C (test 22) took the crop descriptor's horizontal list words but kept from 4K24: sensor `0x0012=0x17`,
  `0x002C/2E = 4/17`, window 373/1706, T14 525/2860 + 836/1718, FE heights, sync sub-objects `+BC..+C4`
  (it patched their lists in place), slot `+58` (`0x63E4DD4C` vs crop `0x63E4DD1C`), and the crop transfer list
  (`0x63E1E620`, 800/2854/599) [O]. The sensor was therefore in crop mode byte 0x18 with a 4K24 line time (525 vs
  crop 440 clk) and a 4K24 window [O values]; the stuck/striped output is consistent with the receiver never
  locking [I]. There is no stock "crop at 24p" set; the dev patch gets the visual result through the aspect switch
  without touching any of these.

## 7. Open items

- Bit-level role of `+B4`, `+58`, `+54` and the bit tables; the sync-mode value used in 4K24 REC.
- Whether `TrsSgcStart` really writes 637 for drive 0x68 on hardware (it would answer the bandwidth question).
- Role of drive 0x0f (col 4) and 0x44 (col 5); no "focus magnifier" descriptor exists - magnifier presumably reuses
  an LV drive with an FE/scaler crop [I].
- Who writes `0x6433AA50` (no writer found statically; probably a debug/adjust hook) and what consumes
  `[sp+0x4C]/[sp+0x9C]/[sp+0x9E]` after `0x635D64BA`.

## 8. Single-value levers found (none is a ready open-gate switch)

| Address | Stock | Proposed | Expected effect | Confidence |
| :--- | :--- | :--- | :--- | :--- |
| `0x635D6432` (tbb case 0 byte) | `0x14` | `0x0E` (dev patch, 3:2) / `0x1B` (4:3) / `0x2D` (1:1) / `0x33` (15:9) / `0x3C` (17:9) | movie crop of the unchanged 16:9 readout to that aspect; no extra rows. 0x0E verified on hardware [3P/user]; others [I] | high for mechanism, medium for other values |
| `0x638E2D58` `movs r0,#4` (DFE code returned for drv 0x1f) | `04 20` | `58 20` (DFE code of drv 0x68) | 4K24 would program the full-height stills-hi DFE descriptor while sensor/T14/FE stay 4K24 -> Mode-C-like mismatch, plus single-channel vs dual-channel FE; diagnostic only (code patch, I-cache rule applies) | low |
| `0x63E20300` (column index for n28) | `0x0E` | `0x01` | 4K24 would send the stills-hi sensor bank (mode 0x01, 4042 rows, 637-type timing) with 4K24 T14 and DFE -> mismatch | low |
| `0x6433AA50` (RAM override word in `0x63937A30`) | 0 | 0x68 | replaces the movie drive code; `0x637872C4(0x68, 10/25)` = NULL -> probable fault | low; do not use without FE fix |
| Vertical template for a rebuilt A1 (descriptor `0x646EF3FC` lists, read only) | - | rcv 4343, lnk 4329, img 4071/4066, OF 4066/4064, ports 4067, window 59/2021 | stock-consistent vertical numbers instead of "+624" | medium (values [O], applicability [I]) |

## Verification

Adversarial re-check, static only (no QEMU, no camera, no input modified). Image `av-cam.bin` sha1
`2fbfdda38cf9113ca52ef7b1ba073558a58768d6`, VA = file offset + 0x635C6000. Independent scripts (they do not reuse the
report's scratch code): `scripts_locales/sesion-29/static/scratch/verify_desc/` (`v.py` reader/disassembler, `emu.py`
Unicorn harness, `sel.py`, `d2f.py`, `tbh.py`, `desc.py`, `slots.py`, `vert.py`, `tab.py`, `win.py`, `fe.py`,
`rec2.py`, `w4298.py`).

### Claims

| # | Claim | Verdict | Evidence / correction |
|---|---|---|---|
| 1 | DFE selector `0x637AE764`, 24 descriptors, default `0x646F0194` | **confirmed** | [O] `0x637AE764 3e29 cmp r1,#0x3e` compare tree. Stub `0x637AE8BE 1e48 7844 7047`: literal `0x637AE938=0x00F40610` + pc `0x637AE8C4` = `0x646EEED4`. `0x637AE8C4 1d48`: lit `0x637AE93C=0x00F40C22` + `0x637AE8CA` = `0x646EF4EC`. `0x637AE8CA 1d48`: lit `0x637AE940=0x00F4134C` + `0x637AE8D0` = `0x646EFC1C`. My own Unicorn sweep over codes 0..0xFF gives exactly 24 distinct results, same code->R mapping as table 3; 211 codes -> `0x646F0194`. No aligned word in the image equals any descriptor R [O]. |
| 2 | Driver code -> DFE code via TBH `0x638E2B64` | **confirmed** | [O] `0x638E2B64 4a1e subs r2,r1,#1`; `0x638E2B6A c92a cmp r2,#0xc9`; `0x638E2B70 dfe812f0 tbh [pc,r2,lsl#1]`, table base `0x638E2B74`. Entry for 0x1f at `0x638E2BB0 = 0x00F2` -> `0x638E2D58 0420 movs r0,#4`; entry for 0x68 at `0x638E2C42 = 0x0178` -> `0x638E2E64 5820 movs r0,#0x58`. Unicorn: 0x1f->4, 0x89->0x68, 0x13->0, 0x68->0x58, 0x4e->0x47, 0x0b->0x16, 0xac->0x8a, 0x4d->0x3e, 0x4c->0x3d. |
| 3 | Descriptor = 0xC8 B; "flag word" at R-4 belongs to preceding 0x14-B sync sub-object | **confirmed** | [O] `0x646EEEC0..D3 = {0,0,0x63E18C7C,0,0x101}`; its only reference in the whole image is `0x646EF678` = `0x646EF5B4+0xC4`. Every gap between consecutive descriptors minus 0xC8 is 0, 0x14, 0x28 or 0x3C and is filled exactly by sub-objects referenced from some `+BC/+C0/+C4` (23/23 gaps), the remaining one `0x646EED08` ends exactly at the first descriptor `0x646EED1C`. `+B8` is 0 in all 24. Getter `0x637AE324`: `adds r5,#0x2e` (r5=r2) then `ldr.w r0,[r0,r5,lsl#2]` = `[R+0xB8+4c]`, GOT default when 0. |
| 4 | Slot layout | **confirmed** | [O] Register range per slot over all 24 descriptors: +00 `FC0A1208..12C0`, +04 `FC0A2208..22C0`, +08 `FC0A1304..1C7C`, +0C `FC0A2304..2C4C`, +18 `FC0A1404..1ED0`, +1C `FC0A2404..2ED0`, +24/+28/+2C `FC0AD/AE/AF000..654`, +30 `FC0A7A00..7C54`, +38 `FC0A7008..FC0AD0DC`, +3C `FC0A7010..7094`, +48/+4C `FC0A1508/2508..15B0/25B0`, +50 `FC0AB508..B5B0`, +54 `FC099100..913C`; +58/+5C/+60/+6C/+70/+84..+B4/+BC..+C4 non-list values. List applier `0x637AE304` (`ldr r3,[r0],#8` / `ldr r2,[r0,#-4]` / `str r2,[r3]`). Consumer `0x637A7E1C`: `0x637A7E40 8068 ldr r0,[r0,#8]` / `0x637A7E62 c068 ldr r0,[r0,#0xc]` -> `bl 0x637AE304`; then `[R+0x84]/[R+0x8C]` or `[R+0x88]/[R+0x90]`; R from `0x63CE51A0 4068 ldr r0,[r0,#4]`. Port record decoding u16 `{stride,x,0,width,lines,0}` matches e.g. `+5C` of 4K24 = `17c0 0000 0000 0b00 0d6d 0000`. |
| 5 | Only 3 descriptors >= 3900 lines (stills, ch1 only) | **confirmed** | [O] decoded all 24: only `0x646EF230/0x646EF3FC/0x646F00CC` have rcv `0xFC0A2224 = 0x10F7` (4343); lnk `?320` 4329 (hi 1615 = H-1); img `?420 = 0x06460FE7` (4071), `?43C` lo 4066; OF `0xFC0AD620 = 0x05ED0FE2` (1517 w x 4066), `0xFC0AD63C` lo 4064; trs `0xFC0A2520 = 0x031F0000`, `0xFC0A2564 = 0x0FE20000`; ports `+60/+70 {6048,0,0,6048,4067,0}`. No ch0 lists in these three. |
| 6 | Drive 0x68/0x4e (n33/34, col 1): 637x4500, 25.12 fps, 4042 rows, mode byte 0x01 | **confirmed** (fps tagged I correctly) | [O] index table `0x63E20978`: n28=0x1f, n33=0x68, n34=0x4e. Column u32 `0x63E20328 = 1` (n33 and n34). T14 NTSC `0x63E21270 = {0x27D,0x1194,0,0x27D,0xFE0,0}` = {637,4500,0,637,4064,0}; PAL row identical. rt mult u16 at `0x63E20398+0x20*33+0x12 = 1` (n28 = 2). Reglist: `0x646F033D = 0x01` (row 0x0001, col 1), `0x646F034A = 0x16` (col 14). Window col 1: 0x0728/29 = 59/0 -> 59, 0x072A/2B = 0xE5/0x07 -> 2021, 0x0717 = 2 -> 2*2021 = 4042 [O values, I formula]. 72e6/(525*2860*2) = 23.976 exactly supports the 72 MHz assumption [I]. |
| 7 | No movie descriptor > 3519 rcv lines / 3412 sensor rows; 4K descriptors dual-channel | **partly refuted** | Receiver part confirmed [O]: no non-stills descriptor exceeds rcv 3519 (`0x646EEED4` `0xFC0A1224 = 0xDBF`), ports as stated. Two overstatements: (a) "4K descriptors are dual-channel" is false for the S35/APS-C 4K descriptor `0x646EF5B4` (DFE 0x3d/0x3e, drv 0x4c/0x4d): ch0 only, rcv 2289, ports `+5C/+6C {3904,..,3904,2219}`; only the full-frame 4K24/4K25/4K30-crop descriptors are dual-channel. (b) "3412 sensor rows" is not the maximum among movie columns under the report's own formula: HD column 17 (n18/19/20) has A=371, B=569, k=3 -> 3414 window rows (table 4 row n18 lists it). It is subsampled, so the conclusion "no movie set reads a taller full-resolution window" survives, but the sentence as written is wrong by its own data. |
| 8 | FE selector `0x637872C4` returns NULL for drive 0x68 with sub 10/25, rec 24 for sub 1 | **confirmed** | [O, own Unicorn run] req[0]=code, req+8=sub (`0x637874B8 8368 ldr r3,[r0,#8]`). 0x68 and 0x4e: sub0->0, sub1->`0x63E12118`, sub10->0, sub25->0. `0x63E12118 = 0x63E0A318 + 24*0x540`; record u16 +0/+2 = 2016/4056, +0x10/+0x12 = 2000/4000. Contrast 0x1f/0x89: sub10 -> `0x63E0D798` (3168x3426 -> 3156x3376), sub25 -> `0x63E12B98`; 0x0b sub1 -> `0x63E11698`. |
| 9 | Dev patch byte = tbb case 0 of an aspect switch; 0x14->0x0E routes 16/9 to 3/2 | **confirmed** (role still I) | [O] `0x635D6424 a368 ldr r3,[r4,#8]`; `d3f88030 ldr.w r3,[r3,#0x80]`; `cmp r3,#6`; `0x635D642E dfe803f0 tbb [pc,r3]`; table bytes at `0x635D6432` = `14 1b 0e 24 2d 33 3c 00`, base 0x635D6432. Targets: 0x14->`0x635D645A` ({16,9}, class 1), 0x1B->`0x635D6468` ({4,3}, 0), 0x0E->`0x635D644E` ({3,2}, 2), 0x24->`0x635D647A` ({16,6}, 3), 0x2D->`0x635D648C` ({1,1}, 5), 0x33->`0x635D6498` ({15,9}, 6), 0x3C->`0x635D64AA` ({17,9}, 4). Stores `[sp+0x4C]` class, `[sp+0x9C]/[sp+0x9E]` pair. (16/9)/(3/2) = 1.185 matches the hardware SIFT scale [I/user fact]. |
| 10 | Movie drive code overridable by RAM word `0x6433AA50` | **confirmed**, with additions | [O] `0x63937A34 ldr r3,[pc,#0x90]` lit `0x63937AC8 = 0x00E1BE74`, + pc `0x63937A40` = GOT `0x647538B4`; `0x63937ABC 044a ldr r2,[pc,#0x10]` lit `0x63937AD0 = 0x4298`; slot `0x64757B4C = 0x6433AA40`; `0x63937AC0 1b69 ldr r3,[r3,#0x10]`; `cbz`; `0x63937AC4 0b60 str r3,[r1]`. Image value 0. Additions: only the code (`[r1]`) is replaced, the second output (`[r2]`) is kept. `0x64707558..` is a table of byte pointers `0x6433AA40, 0x6433AA41, ... 0x6433AA59` (one per byte), i.e. the struct is a byte-addressable debug/adjust variable block; 17 other literal `0x4298` sites read bytes +1..+0x2B of it [O]. So a writer probably exists through that generic table [I]; "no writer found" is not evidence of no writer. |
| 11 | Stills-hi transfer probably runs at period 637 at run time | **unverifiable** | [O] mechanism: `0x637A3F94 3e8f ldrh r6,[r7,#0x38]`, `0x637A3F96 ldrh.w r8,[r7,#0x3c]`, times `ldrh [r2,#0x2a]`, then `0x63CE86DA(obj,H,V)` which writes V-1 into bits 0..13 (`0x63CE859A`, bfi) and H-1 into bits 16..29 of `obj+0xA1520`. But which block/obj is used for drive 0x68 at run time is not static. Internal inconsistency: if block +0x38/+0x3C held T14 pair 1 (as the r3 report states, 525/2860 in 4K24), TrsSgcStart would rewrite the 4K24 transfer to 525/5720, contradicting the stock 836/3436 list; so either the block is not the pair-1 capture block or the routine does not run in that path. Section 5 also says the block holds "637/4500", while the transfer-shaped pair of n33 is pair 2 = 637/4064. Keep as open [I]; it must not be used to relax the "707 below stock periods" objection until observed. |

### Levers

| Lever | Verdict | Notes |
|---|---|---|
| `0x635D6432` tbb case-0 byte, 0x14 -> 0x0E/0x1B/0x2D/0x33/0x3C | **confirmed** (bytes/targets); effect of non-3:2 values unverified | [O] stock `14`, targets as in claim 9. 0x0E is the hardware-verified dev patch. Caveats [I]: 0x3C (17:9) is wider than 16:9, so it cannot be a horizontal crop like 3:2; it would need a vertical crop or a different branch downstream, and is untested. 0x24 (16:6) exists but is not listed. Whatever other context reads `[[r4+8]+0x80]==0` through this switch is also affected (consumers after `0x635D64BA` not identified). None adds rows. |
| `0x638E2D58` `04 20` -> `58 20` | **confirmed** (address, bytes, uniqueness) | [O] `0x638E2D58 0420` is reached only by TBH entry of drv 0x1f (all 0xCA entries scanned), so the patch affects 4K24 NTSC only. `0x58` selects `0x646EF3FC` [O]. Expected failure (Mode-C-like) is [I]; low confidence is appropriate. Code patch: I-cache caveat applies. |
| `0x63E20300` column index n28, 0x0E -> 0x01 | **confirmed** (address/value) | [O] `0x63E20300 = 0x0000000E` = `0x63E20220+8*28`; n27 (4K25, drv 0x89) has its own entry, so only NTSC 4K24 is affected. Column 1 gives mode 0x01, window 59/2021 [O]. Mismatch with T14 525/2860x2 and 3436-line DFE is [I]. |
| `0x6433AA50` RAM override = 0x68 | **confirmed** (mechanism) | [O] as claim 10. FE NULL for 0x68 with sub 10/25 confirmed [O]. Additional risk: the override keeps the original second word, and the block `0x6433AA40` is a shared debug-variable block (other fields read elsewhere). "Coherent full-height set at 25.12 fps" is true only for sensor/T14/DFE indexing; the DFE set is single-channel while 4K movie FE records come in sub 10/25 pairs; fault likely as stated. |
| Descriptor `0x646EF3FC` vertical template for rebuilt A1 | **confirmed** (values); applicability unverified | [O] rcv 4343, lnk 4329, img 4071 / out 4066, OF 4066 (4064), ports 4067, window 59/2021. A1 arithmetic (3519+624=4143 etc., 200 lines short) correct. Caveat [I]: stills margins differ from 4K24 margins (rcv - img = 272 in stills vs 78 in 4K24; lnk - img = 258 vs 64), so the stills numbers are tied to a single-channel 637/4500 timing and are not automatically "more correct" for a dual-channel 836-period hybrid. Medium confidence is the upper bound. |

### Net assessment

The structural results (selector, TBH map, 0xC8 layout, sub-object correction to A1, 24-descriptor table, FE NULL,
aspect switch, override word) all reproduce byte-for-byte. Corrections: (1) not every 4K descriptor is dual-channel
(`0x646EF5B4` S35 4K is ch0 only); (2) the "3412 sensor rows" maximum is contradicted by HD column 17 (3414,
subsampled); (3) the 637-period stills transfer remains unproven and the report's description of the TrsSgcStart input
block is internally inconsistent; (4) `0x6433AA50` sits in a byte-addressable debug variable block with a pointer table
at `0x64707558`, so it most likely has a generic writer.
