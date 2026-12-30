# ILCE-7M3 FW 4.04: can the body do a coherent full-height (3:2) readout at 24p?

Session 29, task `fullh`. This was static analysis only: capstone and Unicorn reads of `av-cam.bin` (SHA-256 `e1b0f84e...31bbe7`; file offset = VA - `0x635C6000`; PA = VA - `0x60000000`). I did not run QEMU, did not use USB or the camera, and modified no input file.

- Scratch scripts are in `scripts_locales/sesion-29/static/scratch/fullh/`:
  - `avdis.py`: disassembler and readers;
  - `fesel.py`: Unicorn sweep of the FE-record selector;
  - `dfeinit.py`: Unicorn run of the DFE drive-table init;
  - `refs.py`, `gotoff.py`, `blcallers.py`: cross-reference helpers;
  - `ctx_dump.txt`: the DFE descriptor region `0x646EE800..0x646EFD40`.
- Tags:
  - [O] observed in bytes or disassembly (VA and bytes given);
  - [I] inferred;
  - [3P] from the third-party kit;
  - [E] measured earlier on hardware or in emulation (session 28 and earlier reports).

---

## 0. Answer in short

1. **[O] The dev patch does not change the readout. It changes the aspect argument of a post-readout crop calculator.**
   - The patched halfword at `0x635D6432` is byte 0 of a `tbb` jump table in `SyncRCCalc` (function `0x635D6230`, source `SyncRCCalc.cpp`).
   - The switch selects on `[[this+8]+0x80]`, a 0..6 aspect enum, and stores an aspect pair:
     - case 0 = 16:9 (movie);
     - case 2 = 3:2.
   - `0x14 -> 0x0E` sends the movie's 16:9 case to the 3:2 case. RcCalc then takes the largest 3:2 region of the 16:9 input (3240 of 3840 columns, full height) and maps it to the 3840x2160 output.
   - This matches the camera result exactly: crop x 296..3538, sx 1.185, sy 1.0 [E].
   - It also explains why QEMU saw no FE/DFE/APL change: the patch acts after the front end. **No selector value of this kind can add rows**, because the switch only chooses which part of the already-read image is kept.
2. **[O] The fullest readout the firmware ever programs is the stills window. No stock movie-capable configuration reads it at full width.**
   - Sensor window `0x0728/0x072A` = 59/2021 line pairs (4042 rows) in reglist columns 0, 1 and 4.
   - FE records 4 and 7: 6048x4064 -> 6000x4000.
   - Stills DFE descriptor `0x646EF22C`: output 4066 lines x 1517 words; frame-memory port 6048 x 4067; transfer template 4066 lines at period 800.
   - The full-height drive modes are:

     | Mode | Line period | Lines | Frame | Readout type |
     | --- | --- | --- | --- | --- |
     | 0x0b/0x37/0x50 (col 0) | 1120 clk = 15.6 us | 4064 | 14.29 Hz | stills |
     | 0x68/0x4e (col 1) | 637 clk = 8.85 us | 4064 | 25.12 Hz | 1/3-width FE record 24, 2016x4056 |
     | 0xac/0xb0/0xc6/... | (V = 1 sentinel) | | one-shot | single stills read |

   - The realtime (live-view-capable) full-height 3:2 modes are all subsampled:
     - 0x44: 2000x1332 at 59.94;
     - 0x0f: 1024x684;
     - 0x03/0x55: 2000x798;
     - 0x45: APS-C 1312x872.
   - **No mode exists, and no selector value can pick one, that is full width, full height and runs continuously at 24p.**
3. **Timing feasibility at 24p** [O numbers, I interpretation].
   - **Sensor side: fits.** The 4K24 movie line is 525 clk = 7.29 us (HMAX 525, VMAX 2860 x 2 = 5720 lines = 41.71 ms). 4036-4042 rows x 7.29 us = 29.4 ms, which is 71 % of the 41.7 ms frame. Test 24 (A1) correctly leaves H/V 525/2860 alone. The sensor already has a vertical-window register in the 4K mode byte (column 14 sets `0x0728/0x072A`).
   - **DFE transfer pacing: this is the hard limit.**
     - Stock transfer lists spread a frame over 95-98 % of the frame time (836 x 3437 = 95.7 %; PAL 823 x 3437 = 98.3 %).
     - 4061 full-width lines (760 words) at 23.976 need a period of 739 or less (100 %), 727 or less (stock maximum occupancy) or 707 (stock NTSC occupancy, the kit's choice).
     - The shortest stock transfer period in any list is 800, and the highest stock movie rate is 760/823 = 0.923 words/clk. Full height needs 1.03-1.075 words/clk (+12-16 %).
     - At stock pacing (823), 4061 lines take 46.4 ms, i.e. 21.5 fps maximum.
   - **Memory: fits.** A1's port 6080 x 4061 = 24,690,880 B is the same size class as the stills FF port 6048 x 4067 = 24,597,216 B (`0x63E1D758`).
   - **Downstream: unchanged by design in A1.** The FE vertical step 5818 -> 6888 scales 4000 lines back to the stock intermediate (about 2376 lines). Everything after the FE resizer sees stock geometry.
4. **Strategy.**
   - A **coherent full-width full-height 24p readout has to be synthesized**: no existing descriptor can be selected.
   - The best route is the A1 shape: vertical-only, keep the sensor mode byte 0x16, keep all horizontal quantities, scale every DFE vertical count by +624, and let the FE step absorb the rows.
   - Validate it in stages that isolate the two unknowns: (a) does the sensor honour the window at run time? (b) does the DFE/FE accept a transfer period of 707-739?
   - Mode C's failure comes from mixing column-15 horizontal and mode-byte state into a column-14 timing set. That is a different risk class from A1.
   - **Do not combine A1 with the dev tbb patch.** A1 already squeezes in the FE, so tbb[0] would crop the squeezed frame again.
   - A cheap **selector-style experiment** for full height at lower resolution exists:
     - the debug drive-mode override word `0x6433AA50`, read only at `0x63937AC0`;
     - set to the 3:2 live-view mode 0x44 (FE record 28: 2016x1350 -> 2000x1332, 59.94 Hz);
     - plus tbb[0] -> 3:2.
   - Whether the override reaches the movie path for a format whose FE sub-index matches is not proven (section 6.2).

---

## 1. The dev patch decoded (`SyncRCCalc`)

### 1.1 Disassembly [O]

Function start `0x635D6230` (`push.w {r4-r11,lr}`). Its strings: `SyncRCCalc.cpp` (`0x63F1F27D`); `FATAL! %s:%d` at line `0x1C1`; `SyncRCCalc::CreateInputParam: DIST_RSLT_NG SetDistMode1ForSync error!`.

```
635d6424: a368      ldr  r3,[r4,#8]          ; settings object
635d6426: d3f88030  ldr.w r3,[r3,#0x80]      ; aspect enum 0..6
635d642a: 062b      cmp  r3,#6
635d642c: 05d8      bhi  fatal
635d642e: dfe803f0  tbb  [pc,r3]
635d6432: 14 1b 0e 24 2d 33 3c 00            ; table (dev: byte0 0x14 -> 0x0E)
```

| idx | tbb byte | target | `[sp+0x4c]` (enum) | `[sp+0x9c]:[sp+0x9e]` |
| --- | --- | --- | --- | --- |
| 0 (movie) | `0x14` | `0x635D645A` | 1 | 16:9 |
| 1 | `0x1B` | `0x635D6468` | 0 | 4:3 |
| 2 | `0x0E` | `0x635D644E` | 2 | 3:2 |
| 3 | `0x24` | `0x635D647A` | 3 | 16:6 (as coded) |
| 4 | `0x2D` | `0x635D648C` | 5 | 1:1 |
| 5 | `0x33` | `0x635D6498` | 6 | 15:9 |
| 6 | `0x3C` | `0x635D64AA` | 4 | 17:9 |

The dev's u16 `0x1B14 -> 0x1B0E` changes only entry 0 (`0x14 -> 0x0E`): the 16:9 case runs the 3:2 case [O].

### 1.2 What that means [I, strongly supported by E]

- The enum and ratio go into the RcCalc input block (`sp+0x28`, copied with `0xBC` bytes at `0x635D633E`). They pick the largest region of that aspect inside the sync image:
  - 16:9 inside 16:9 = whole image (stock);
  - 3:2 inside 16:9 = full height, width 2160 x 1.5 = 3240.
- The resizer then maps the region to 3840x2160. Camera: x 296..3538 (3242 px), sx 1.185, sy 0.9999 [E].
- The firmware "built a coherent crop" because nothing upstream of the resize changed. That is also why the QEMU probes (DFE `1520/1524`, APL, SGC0, OPEN) were identical to stock [E, session 28 phase C item 6].
- **Consequence for full height:** this lever can only remove pixels from what the front end already delivers. It cannot add rows.
- It becomes useful for open gate only if a taller-than-16:9 image reaches RcCalc **un-squeezed**. Then tbb[0] = 3:2 makes RcCalc keep the whole 3:2 frame and squeeze it into the output. With stock 16:9 it would crop the top and bottom away.

---

## 2. Fullest readout the firmware programs

### 2.1 Driver modes, timing and line rates [O]

Tables:
- mode list: `0x63E20978` (47 u32);
- column: `0x63E20220 + 8n`;
- NTSC timing `{H,V,-,H2,V2,-}`: `0x63E20F58 + 0x18n`;
- rt_t10 source `+0x12` mult and `+0x18` f: `0x63E20398 + 0x20n`.

The clock is 72 MHz [I; SGC frame 525 x 5720 = 3,003,000 = 1/23.976 s].

| n | code | col | H, V (mult) | H2, V2 | f | FE record (sub) | FE geometry | Sensor window (pairs) | Rows | Line | Frame |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 28 | 0x1f 4K24 | 14 | 525, 2860 (x2) | 836, 1718 | 235 | 10 (sub 10), 26 (sub 25) | 3168/3200x3426 -> 3156/3164x3376 | 373 / 1706 | 3412 | 7.29 us | 23.976 |
| 26 | 0x13 4K30 crop | 15 | 440, 2730 (x2) | 800, 1427 | 222 | 20/2 | 2752/2720x2852 -> 2820 | 665 / 1415 | 2830 | 6.11 us | 29.97 |
| 18/19 | 0x05/0x07 HD | 17 | 455, 2640/3300 | 910, 1154 | 212 | 12 (sub 0) | 2016x1146 -> 2000x1124 | 371 / 569, step 3 | 3414 span | 6.32 us | 59.94 / 47.95 |
| 30-32 | 0x0b/0x37/0x50 | 0 | 1120, 4500 | 1120, 4064 | 0 | 22 (sub 1) | 2016x4056 -> 2000x4000 | 59 / 2021 | 4042 | 15.56 us | 14.29 |
| 33/34 | 0x68/0x4e | 1 | 637, 4500 | 637, 4064 | 0 | 24 (sub 1) | 2016x4056 -> 2000x4000 | 59 / 2021 | 4042 | 8.85 us | 25.12 |
| 29 | 0x0f | 4 | 1300, 924 | 1300, 924 | 182 | 3 (sub 0) | 1056x732 -> 1024x684 (3:2) | 59 / 2021 | subsampled | 18.1 us | 59.94 |
| 16 | 0x44 | 5 | 420, 2860 | 420, 2860 | 154 | 28 (sub 0) | 2016x1350 -> 2000x1332 (3:2), step 4589 | internal (mode byte 4) | 1/3 V | 5.83 us | 59.94 |
| 17 | 0x45 (APS-C of 0x44) | 6 | 525, 2288 | 525, 2288 | 192 | 11 (sub 0) | 1344x942 -> 1312x872 (3:2) | 599 / 493, step 3 | 2958 span | 7.29 us | 59.94 |
| 5 | 0x03 photo LV | 7 | 420, 2860 | = | 144 | 17 (sub 0) | 2016x808 -> 2000x798 | internal | 1/5 V | 5.83 us | 59.94 |
| 41-46 | 0xac/0xb0/0xc6/0xaf/0xb3/0xc9 | 0 | 800, **1** (one-shot) | 256-330, 16002/8001/7812/3906 | 0 | 4/4/7/29/29/15 (sub 1) | 6048x4064 -> 6000x4000 (4, 7) | 59 / 2021 | 4042 | - | one-shot |

- Byte evidence:
  - row 28 `0x63E211F8` = `0d020000 2c0b0000 00000000 44030000 b6060000` (525, 2860, 0, 836, 1718);
  - row 33 `0x63E21270` = `7d020000 94110000 ... 7d020000 e00f0000` (637, 4500, 637, 4064);
  - row 16 `0x63E210D8` = 420, 2860, 0, 420, 2860;
  - row 43 `0x63E21360` = `20030000 01000000 ... 4a010000 411f0000` (800, 1, 330, 8001).
- The FE selector map comes from a Unicorn sweep of `0x637872C4(req={code,0,sub})` over sub = 0..39 (`fesel.py`). It reproduces the measured records of `SENSOR_WINDOWS_AND_EE_RATE_404.md` (boot 9, LV 17, HD 12, 4K24 10/26, 4K30 20/2).
- **The sub-index is a pipeline class:**
  - 0 = live view and HD movie;
  - 1 = stills;
  - 10/25 = the two 4K records.
- **No record with read_h > 3426 accepts sub 10/25** [O]. A full-height record cannot be selected on the 4K movie path by any code value.
- Stills rows 30-46 have f = 0 and `+0x12` = 0 in `0x63E20398` [O]. The SGC0 parameters that the live-view and movie capture block builds (section 6.3 of the analysis doc) are not defined for them. This supports [I] that stills codes are not movie-capable.

### 2.2 The sensor register families [O]

Reglist `0x646F0320` holds 229 rows `{u32 &entry+2, u8 value[20]}`. The register number is the u16 at `ptr-2`; for example, row `0x646F04D0` -> `0x64745CF8` = `12 00`.

| Register | col 0 | col 1 | col 4 | col 5 (0x44) | col 7 (LV) | col 14 (4K24) | col 17 (HD) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `0x0001` mode byte (`0x646F0338+4+col`) | 0 | 1 | 1 | 4 | 10 | **22 (0x16)** | 29 |
| `0x0012` (`0x646F04D0`) | 0x1b | 0x1b | 0x1b | 0x1a | 0x1a | **0x17** | 0x16 |
| `0x042A` | 88 | 62 | 62 | 58 | 58 | 58 | 62 |
| `0x04E2` | 0 | 112 | 112 | 191 | 191 | 191 | 0 |
| `0x0728/29` start (`0x646F13B8`/`0x646F13D0`) | 59 | 59 | 59 | 0 | 0 | 373 | 371 |
| `0x072A/2B` count (`0x646F13E8`/`0x646F1400`) | 2021 | 2021 | 2021 | 0 | 0 | 1706 | 569 |

- The analogue/timing block (`0x0429..0x05D8` and others) falls into three families:
  - col 0 (14-bit-like, 1120 clk);
  - cols 1/4/17/18 (637-1300 clk);
  - cols 5-12/14/15 (420-525 clk).
- **The 4K24 column shares the fast live-view family, not the stills-hi family** [O values; family = ADC/line-time class is I].
- So the fastest full-width line the firmware drives is the movie one (525 clk = 7.29 us). Stills-hi 0x68 is slower per line (637 clk) and reads only one third of the columns (FE record 24, 2016 wide).
- [I] The line time is set by the ADC class, not the width. This fits a column-parallel ADC sensor: the 4K line does not get slower when the window gets taller. A taller window only adds lines.

### 2.3 DFE descriptors and frame memory [O]

Flag-word records in `0x646EED00..0x646EFD00`, with slot layout +4 rcv0, +8 rcv1, +12 lnk0, +16 lnk1, +28 img0, +32 img1, +40 of0, +60 mux0, +76 trs, +88 l54, +92 s92, +96 port5, +100 port6, +112 port9 (`ctx_dump.txt`):

| Record | Flag | Use | Ports `{stride, x, 0, width, lines}` |
| --- | --- | --- | --- |
| `0x646EEED0` | 0x101 | 4K24 NTSC (trs `0x63E19CC8`) | p5 {6080,0,0,2816,3437}, p6 {6080,2816,0,3264,3437}, p9 {6080,0,0,6080,3437} |
| `0x646EF4E8` | 0x100 | 4K25 PAL (trs `0x63E16D68`) | same |
| `0x646EFC18` | 0x1 | 4K30 crop (trs `0x63E1E620`) | stride 5056, 2432/2624/5056, 2855 lines |
| `0x646EF95C` | 0x1 | HD 18/19 (trs `0x63E1C230`) | {2080,0,0,2080,1149} x2 |
| `0x646EFA60` | 0x101 | HD 21/22 (trs `0x63E1F404`) | {2016,0,0,2016,1115} x2 |
| **`0x646EF22C`** / `0x646EF3F8` | 0x1 | **stills full frame** | **p6 `0x63E1D758` = `a0170000 0000a017 e30f0000` = {6048,0,0,6048,4067}** |
| `0x646EF86C` | 0x1 | stills APS-C | p6 {4032,0,0,4032,2975} |

- Stills FF output list `0x63E18D04`: register `0xFC0AD620` = `0x05ED0FE2`, i.e. 1517 words x 4066 lines [O].
- FF transfer template `0x63E1F214` (channel 2 `0xFC0A2520`): lines field 0, filled at run time; period `+0x1E` = 799 (period 800); `0x2524` = 599 [O bytes `20250afc 00001f03 24250afc 57020000`].
- [I] The 4K movie path uses **two receiver/link channels** (rcv0+rcv1, lnk0+lnk1, ports 5 and 6 at x = 0 and 2816), i.e. two halves. Stills use one channel at full width. This fits Mode C's two-halves garbage.
- So **the stills FF descriptor is not a drop-in movie descriptor**: it differs in channel topology, word format (1517 vs 760 words per line) and transfer channel.

### 2.4 Selector table for the DFE drive rows (partial) [O/I]

- `getDfeCoreResouces` (string `getDfeCoreResouces unknown : driveMode(%d) Zaf(%d) Snr(%d) Store(%d) Trans(%d)`) uses `0x637AE548`: `cmp r0,#0xa7; ldr r0,[0x63E15CFC + 4*r0]`. Then `0x637AE364` maps the id to one of 22 drive-table objects (RAM `0x641FE5EC..0x641FE838`, each with a `dfe_drv` ROM row in `0x63E14FF8..0x63E1605C`). This was emulated in `dfeinit.py`.
- Indexing that table with the sensor driver code gives 0x1f -> row `0x63E156D0`. The kit's 4K24 `dfe_drv` is `0x63E15610` (object id 4).
- [I] So the DFE uses its own drive-mode numbering. The key that chooses the DFE descriptor records of 2.3 was **not resolved**. This is the main open link between "pick a drive code" and "get a coherent DFE configuration".

---

## 3. Can 24p hold a full-height frame?

### 3.1 Sensor [O numbers / I clock]

| Quantity | 4K24 stock | Full height (A1 window 61/2018) | Stills window (59/2021) |
| --- | --- | --- | --- |
| rows | 3412 | 4036 | 4042 |
| line (H 525 @ 72 MHz) | 7.29 us | 7.29 us | 7.29 us |
| readout | 24.9 ms | 29.4 ms | 29.5 ms |
| frame (V 2860 x 2 = 5720 lines) | 41.71 ms | 41.71 ms | 41.71 ms |
| fraction of frame | 60 % | 71 % | 71 % |

- [I] The kit's "6.1 vs 7.3 us" line-time remark [3P] equals H 440 vs 525 at 72 MHz, which supports the 72 MHz sensor clock.
- The sensor side of full height at 24p therefore needs no faster line and no new VMAX, only the window and block registers. Those registers exist in column 14 (start/count `0x646F13CA/13E2/13FA/1412`; coarse block `0x002C/0x002E` at `0x646F0662/0x646F067A`).
- The stills columns program exactly this window (59/2021; `0x002C/0x002E` = 0/21; `0x0012` = 0x1b) [O].

### 3.2 DFE transfer (the binding constraint) [O tables, I model]

Stock transfer lists (`0xFC0A1520` = (H2-1) << 16 | (lines-1)):

| Mode | List | Period | Lines | Transfer frame | SGC frame | Occupancy | Words/line | Words/clk |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 4K24 NTSC | `0x63E19CC8` (`6c0d4303` = 0x03430D6C) | 836 | 3437 | 2,873,332 | 3,003,000 | 95.7 % | 760 | 0.909 |
| 4K25 PAL | `0x63E16D68` | 823 | 3437 | 2,828,651 | 2,877,000 | 98.3 % | 760 | 0.923 |
| 4K30 crop | `0x63E1E620` (`260b1f03`) | 800 | 2855 | 2,284,000 | 2,402,400 | 95.1 % | 632 | 0.790 |
| FF stills template | `0x63E1F214` | 800 | 4066 (run time) | 3,252,800 | n/a (stills) | - | 1517 (other unit) | - |

- [I] The pattern (95-98 % in all 4K lists) says the transfer generator paces a frame across almost the whole frame period. It does not run at the sensor's own speed. The DFE input is buffered (ports 5/6/9) and the transfer generator feeds the realtime pipe.
- `TrsSgcStart` refuses a period ratio below 1 ("ratio too small", `0x637A9EFC`) [O, earlier report].

For 4061 lines at 23.976 (3,003,000 clk):
- period 739 or less (100 %);
- period 727 or less (98.3 %, the stock maximum);
- period 707 or less (95.65 %, the stock NTSC occupancy; kit A1 = 707).

Needed rates and gaps:
- Words/clk needed: 1.028-1.075, against a stock maximum of 0.923. That is **+11 % to +16 %**.
- No stock list has a period below 800 [O, 8 lists].
- At the stock PAL pace (823), a full-height frame takes 4061 x 823 = 3.342 M clk = 46.4 ms, i.e. **21.5 fps maximum**.

**Verdict for 24p.** Full height is inside the sensor's demonstrated envelope and inside the memory envelope. It needs an unprecedented DFE transfer pace of 707-739 clk per 760-word line [O/I]. Nothing in the static tables proves the hardware accepts it, and nothing excludes it. It is the single largest hardware unknown.

### 3.3 Memory [O arithmetic]

- A1 ports: 6080 x 4061 = 24,690,880 B. Stills FF port: 6048 x 4067 = 24,597,216 B (allocated whenever stills FF runs).
- The kit's 24 MiB (25,165,824 B) block [3P] leaves 474,944 B of margin.
- The `0x2D9` extent sizes in DmmConfig were not re-traced here (open item 8 of the doc).

---

## 4. What the movie pipeline needs for full height (and what A1 and B change)

| Stage | Stock 4K24 | Needed for 3:2 full height (squeeze) | A1 (= kit test 24) | Mode B (3456x2304) |
| --- | --- | --- | --- | --- |
| Sensor mode byte `0x0001` col 14 `0x646F034A` | 0x16 | keep 0x16 [I] | keep | keep (B = A1 + encoder) |
| Window `0x0728/0x072A` | 373/1706 (3412 rows) | about 59-61 / 2018-2021 | 61/2018 (4036 rows) | as A1 |
| Coarse block `0x002C/0x002E`, `0x0012` | 4/17, 0x17 | 0/21, 0x1b (stills values) | 0/21, 0x1b | as A1 |
| Sensor H/V | 525/2860 x2 | unchanged | unchanged | unchanged |
| DFE rcv/lnk/img/of/mux/drv/link windows | 3519/3505/3441/3436 ... | +624 | +624 everywhere | as A1 |
| Transfer period/lines (`0x63E19CE6`/`0x63E19CE4`) | 835/3436 | lines 4060, period 739 or less | 706/4060 (+ timing pair 707/2030, derived 38 -> 32) | as A1 |
| Ports 5/6/9 lines (`+8` of `0x63E1ADF4/0x63E1BD0C/0x63E17974`) | 3437 | 4061 | 4061 | as A1 |
| FE records 10/26 heights / step (`0x63E0D9A6`, `0x63E12DA6`) | 3426/3392/3376, step 5818 | 4050/4016/4000, step 6888 (same intermediate) | yes | B1 keeps A1's FE (post-scaler V x0.970) |
| Post-FE (strips, APL, YC pin) | 3840x2160 | unchanged (squeeze done in FE) | unchanged | APL rows B-A6, strip width B-A9, T180 B-A10, descriptor `0x6433A378` |
| Encoder / libmpr | 3840x2160 | unchanged | unchanged | AVC/CREATE_CH rows, `enc_ch_size`, libmpr gates G1-G3 |
| SyncRCCalc tbb[0] | 16:9 | **must stay 16:9** (the frame is already squeezed) | stays | stays |

- [I] A1's design is the right *shape*. All its edits are vertical counts that the stock 4K24 chain already parameterises, plus one pacing change. The FE step keeps every later stage at stock geometry, so it adds no new downstream risk.
- Its two unknowns are the run-time acceptance of the taller window in mode 0x16, and the 707 transfer period.
- **Mode C (test 22) failed in a different way** [E + O]. It wrote column 15's mode byte (`0x646F034A` 0x16 -> 0x18) and `0x023C` into a column-14 timing set, plus stride 6080 -> 5056 and every horizontal list. "No valid frames" fits a sensor readout and link packet format (mode 0x18 uses H440 lines) that no longer match the receiver and link programming [I].
- A1 keeps the mode byte and all horizontal programming, so Mode C's failure is not direct evidence against A1. It does show that a single inconsistent quantity gives a stale buffer rather than a degraded picture.

---

## 5. Proposed strategy (ordered by risk)

### 5.1 Recommended: staged A1-shape synthesis (full width, full height, squeeze) [I]

Each stage is a strict subset of A1 bytes (`round3/r3-fe-timing/A1_kit_test24.csv`). Each one answers one question with a clean expected picture.

- **S1, sensor-window shift (2 bytes; 5 with the block registers). Question: does mode 0x16 honour the window at run time?**
  - Write `0x646F13CA` `75 -> 3D` and `0x646F13E2` `01 -> 00` (start 373 -> 61), with count 1706 kept.
  - Expected: a valid 4K clip with the field of view moved by 312 line pairs (624 rows, about 15 % of the height) towards one sensor edge. Rows may be black if the coarse block also gates.
  - If the moved band is black, add `0x646F0662` `04 -> 00` and `0x646F067A` `11 -> 15` (block 0/21) and, if needed, `0x646F04E2` `17 -> 1B`.
  - Nothing in the DFE changes, so the receiver still takes 3437 lines.
  - This proves or refutes sensor-side full height with no throughput change.
- **S2, A3 (+148 rows at stock PAL period 823, NTSC only, already built).**
  - Question: does the chain take more lines when the pace stays inside the stock envelope?
  - Expected: a 6000x3524 picture squeezed into 3840x2160.
- **S3, A1 full (+624 rows, period 707).**
  - Question: does the DFE/FE accept a transfer pace about 16 % above the stock maximum?
  - If S2 passes and S3 fails, the pace is the limit. Try period 727 (98.3 % occupancy), by changing the `0x63E19CE6` value and the T14/ROM pair consistently: H2 = 727, V2 = 2030 is still 4060 lines. Then derived = round(24 x 727/525) = 33.
- **S4, Mode B on top of S3 (kit test 25 + B-A6/A9/A10)** for unsqueezed 3456x2304.

### 5.2 Selector-style experiment (subsampled full height, HD-class) [I, low confidence on reachability]

- **Lever:** u32 `0x6433AA50` (PA `0x0433AA50`). This is `[GOT+0x4298] + 0x10`, with GOT = `0x647538B4` and `[GOT+0x4298]` = `0x6433AA40`.
  - Its only reader is `0x63937ABC..0x63937AC4`: `ldr r3,[r3,r2]; ldr r3,[r3,#0x10]; cbz r3; str r3,[r1]`.
  - If it is non-zero it replaces the drive-mode request code returned by `0x63937A30`. That function's only caller is `0x63953CFA`, and the result goes to `0x63937910 -> 0x639379FC -> 0x639336DC` (the mode selector).
  - No writer exists in the image (16 other users of the struct touch only bytes `+0x01..+0x2B`) [O]. It is a dormant debug override.
- **Value:** 0x44, the full-height 3:2 live-view mode. It is coherent in every table keyed by the driver code:
  - reglist col 5;
  - timing row 16 (59.94 Hz, f = 154);
  - FE record 28 at sub 0 (2016x1350 -> 2000x1332, step 4589 ≈ 1188 intermediate lines);
  - remap twin 0x45 for APS-C.
- **Plus** the dev's `0x635D6432` `14 -> 0E`, so RcCalc keeps the whole 3:2 frame instead of cropping it to 16:9.
- **Expected if reachable:** an HD 60p/30p clip (0x05 also runs at 59.94) carrying the full 3:2 field squeezed into 1920x1080 (desqueeze sy 1.185). Resolution is HD-class, the same 1/3 subsample as stock HD.
- **Why low confidence:**
  - (a) The selector uses the argument code (r8) in many branches (for example the 4K branch `0x63933C44/0x63933C5A -> 0x63933290`), but the HD branch uses constants 5/7 (`0x63933EA8`, earlier report). The override may not reach HD at all.
  - (b) On the 4K branch the FE sub-index is 10/25, and 0x44 only accepts sub 0, so `0x637872C4` would return NULL.
  - (c) The DFE descriptor key for 0x44 is not resolved (2.4).
  - (d) HD movie buffers are sized for 1146-1149 lines, against 1350.
- It is worth a QEMU run (probe `0x63937ABC`, `0x637872C4` return, driver index at `0x637B280C`) before any camera use.
- **Not recommended as override values:**
  - 0x68/0x4e/0x0b/0xac/0xc6: stills, sub 1, f = 0 and one-shot rows;
  - full-width full-height selections: none exist.

### 5.3 What will not work [O]

- Any one-value selector for a **full-width** full-height 24p movie:
  - the FE selector has no full-height record for sub 10/25;
  - stills FF descriptors are single-channel with a different word format;
  - stills timing rows lack SGC0 movie parameters (f = 0).
- The dev tbb patch alone, or combined with A1 (2 and 4).

---

## 6. Open items

1. Which key selects the DFE descriptor records (2.3/2.4): the sensor code, a DFE drive id, or a sync mode? Needed to know whether an override is coherent on the DFE side.
2. The source of the FE sub-index 10/25 on the 4K path, and of `[r2]` (second output) of `0x63937A30`.
3. The hardware acceptance of transfer periods below 800 at 760 words per line (S2/S3).
4. Whether the sensor honours `0x0728/0x072A` at run time in mode 0x16 (S1). QEMU run24B only showed the value reaching the P2S bank.
5. The unit of stills V2 (16002/8001/7812/3906 scale with pixel count, 1536 or 3072 px per unit) and whether the 0xc6 read (330 x 8001 = 36.7 ms) is a sensor readout time [I].

---

## Verification

Adversarial re-check, session 29. This was static only. I re-read `av-cam.bin` with capstone and ran a Unicorn sweep of `0x637872C4`. I did not run QEMU, did not touch USB or the camera, and modified no input file. My own scripts are in `scratch/verify_fullh/`:
- `v.py`: readers;
- `sweep.py`, `sweep2.py`: FE selector, all codes 0..255 x sub 0..63;
- `got.py`, `got2.py`: GOT-offset users;
- `sel.txt`, `f2cec.txt`: disassembly dumps.

Verdicts: **C** = confirmed, **R** = refuted (fully or in the part named), **U** = cannot be settled statically.

### V.1 Claims

| # | Claim | Verdict | Notes |
| --- | --- | --- | --- |
| 1 | The dev patch selects 3:2 in the SyncRCCalc switch; it is a crop calculator, not a readout selector | **C** (bytes); the "post-readout" part is [I] | See V.1.1. |
| 2 | No FE record taller than 3426 lines is reachable on the 4K path; full-height records come only through sub 1 | **C** | See V.1.2. |
| 3 | The fullest window is 59/2021 in cols 0/1/4; 4K24 is 373/1706 | **C** (values) | The units ("line pairs", "4042 rows") are [I]. See the new invariant in V.3. |
| 4 | The sensor fits 24p: 525 clk, 7.29 us, 29.4 ms | **C** (bytes and arithmetic) | See V.1.3. |
| 5 | DFE pace is the binding constraint: 739 or less needed, no stock period below 800 | **C** (numbers); "binding" is [I] | See V.1.4. |
| 6 | The A1 frame memory matches the stills FF port | **C** with a correction | See V.1.5. |
| 7 | 4K uses two DFE channels; the stills FF descriptor is not drop-in | **C** | Two missed differences; see V.1.6. |
| 8 | Dormant debug override at `0x6433AA50`, no writer | **R** in two parts | The reader is confirmed, but there is a generic writer and the selector overwrites the argument. See V.2. |
| 9 | 4K24 shares the fast LV register family; 0x68 is slower and reads 1/3 width | **C** (families); **R** ("reads only one third") | See V.1.7. |
| 10 | The A1 FE step keeps everything after the FE at stock geometry | **U** (arithmetic C) | See V.1.8. |
| 11 | Do not combine the dev patch with A1 | **C** (as reasoning) | It follows from claim 1: after A1 the FE output is still 16:9-shaped, so tbb[0] = 3:2 would crop it to 1/1.185 width again. |
| 12 | Kit keys 0x0a/0x19 and test 22 composition | **C** [3P] | See V.1.9. |

#### V.1.1 Claim 1: dev patch decode

- [O] `0x635D6424..0x635D642E`: `a368 d3f88030 062b 05d8 dfe803f0`.
- [O] The table at `0x635D6432` is `14 1b 0e 24 2d 33 3c 00`. The targets are `0x635D6432 + 2*b`:
  - 0x14 -> `0x635D645A`: `movs r3,#1; movs r1,#0x10; str r3,[sp,#0x4c]; movs r2,#9; strh r1,[sp,#0x9c]`, then `strh r2,[sp,#0x9e]` at `0x635D6486`. This gives 16:9.
  - 0x0E -> `0x635D644E`: `movs r3,#2; movs r7,#3; str r3,[sp,#0x4c]; strh r7,[sp,#0x9c]`, then `strh r3,[sp,#0x9e]` at `0x635D64B6`. This gives 3:2.
  - The other cases also match the report's table: 4:3, 16:6, 1:1, 15:9, 17:9.
- [O] The string `SyncRCCalc.cpp` at `0x63F1F27D` is referenced inside the function: `0x635D6442 ldr.w r1,[pc,#0x48c]` loads `0x00948E31`, and `add r1,pc` at `0x635D6448` gives `0x63F1F27D`. Line `0x1C1` is passed in `movw r2,#0x1c1`.
- "Post-readout" is not in the bytes. It is supported by [E]: the camera crop 296..3538 (3240 = 2160 x 1.5) and the unchanged FE/DFE values in QEMU.

#### V.1.2 Claim 2: FE selector sweep

- I wrote my own Unicorn harness: `req = {code, 0, sub}`, all 256 codes, sub 0..63. It reproduces every mapping in the claim:
  - 0x1f/0x89: sub 10 -> rec 10, sub 25 -> rec 26;
  - 0x13: sub 10 -> rec 20, sub 25 -> rec 2;
  - 0x0b/0x37/0x50: sub 1 -> rec 22;
  - 0x68/0x4e: sub 1 -> rec 24;
  - 0xac/0xb0: sub 1 -> rec 4;
  - 0xc6 -> rec 7;
  - 0x44: sub 0 -> rec 28.
- Record dimensions [O] (record = `0x63E0A318 + 0x540*k`):
  - rec 4/7 = 6048x4064 -> 6000x4000;
  - rec 22/24 = 2016x4056 -> 2000x4000;
  - rec 28 = 2016x1350 -> 2000x1332, `+0x20E` = 4589.
- No code at any sub other than 0/1 returns a record taller than 3426.
- The only code outside the 47-entry mode list that hits is 0x04 (sub 0 -> rec 9, 578 lines).
- Caveat [I]: "the 4K path uses sub 10/25" is still the report's open item 2. The sub-index source was not traced.

#### V.1.3 Claim 4: sensor timing

- [O] Row 28 at `0x63E211F8` (`0x63E20F58 + 0x18*28`) = 525, 2860, 0, 836, 1718. Mode list entry 28 = 0x1f, column 14.
- [O] Mult u16 at `0x63E20398 + 28*0x20 + 0x12` = 2.
- [O] The "f" at `+0x18` is a float32 (`0x436B0000` = 235.0). It is not an integer.
- Correction [O]: the report (2.1) says stills rows have `+0x12` = 0. They have `+0x12` = **1** (row 30 bytes `...0000 0100 000e...`). Only f = 0 holds, so this supporting argument is weaker than written.
- The 72 MHz clock is [I].
- Further caveat [I]: "1 row per HMAX" is assumed. If the window registers count line pairs, as the report assumes, one HMAX may cover one or two rows. That is not shown.

#### V.1.4 Claim 5: transfer pacing

- [O] I scanned every literal-pool write to `0xFC0A1520`/`0xFC0A2520`. There are 8 lists:

  | List | Period | Lines |
  | --- | --- | --- |
  | `0x63E16D80` | 823 | 3437 |
  | `0x63E19CE0` | 836 | 3437 |
  | `0x63E1C248` | 910 | 1154 |
  | `0x63E1E638` | 800 | 2855 |
  | `0x63E1ED8C` | 880 | 2219 |
  | `0x63E1F41C` | 910 | 1120 |
  | `0x63E185DC` | 800 | runtime |
  | `0x63E1F22C` | 800 | runtime |

  The minimum period is 800, as claimed.
- **Missed by the report [O]:** the next register in every list, `0xFC0A1524`, follows **period - 201** in 6 of the 7 non-PAL cases:

  | Period | `0x1524` |
  | --- | --- |
  | 836 | 635 |
  | 910 | 709 |
  | 800 | 599 |
  | 880 | 679 |

  PAL 823 keeps 635. A1 (`A1_kit_test24.csv`) moves the period to 707 but leaves `0x63E19CEC` = 635. Its "active" share then rises from 76 % to 90 % of the period.
- The round-3 set already has a variant for this (`A2_test24_plus1524.csv`, 635 -> 506) and A3 sets 622. The words/clk model in 3.2 ignores this register.

#### V.1.5 Claim 6: frame memory

- [O] `0x63E1D758` = {6048,0,0,6048,4067}.
- [O] `0x63E17974` = {6080,0,0,6080,3437}.
- [O] Ports 5/6 (`0x63E1ADF4`/`0x63E1BD0C`) = {6080,0,0,2816,3437} and {6080,2816,0,3264,3437}.
- Correction: the sizes do not "match". A1's 6080 x 4061 = 24,690,880 B is **93,664 B larger** than the stills port (24,597,216 B), and the stride differs. They are the same size class, nothing more.

#### V.1.6 Claim 7: DFE channels

- [O] Record `0x646EEED0`: rcv0 `0x63E1B2CC`, rcv1 `0x63E1C500`, trs at +76 `0x63E19CC8`, p5/p6/p9 as stated.
- [O] Stills `0x646EF22C`: rcv0/lnk0/img0/p5 = 0; rcv1 `0x63E16248`; of0 `0x63E18D04` writes `0xFC0AD620` = `0x05ED0FE2` (1517 / 4066).
- [O] The movie of0 `0x63E17570` writes `0xFC0AD620` = `0x02F80D6C` (760 / 3436), and the movie mux `0x63E1BF00` writes `0xFC0A701C` = 760 and `0xFC0A7068` = 6080.
- Two differences the report missed [O]:
  - The stills record puts its transfer list in a **different slot** (+80 = `0x63E1F214`, channel `0xFC0A25xx`; +76 = 0). It also fills slots +44, +64 and +116, which the movie record leaves empty.
  - Its mux0 `0x63E19BF8` is **2016 wide / 504 words**. In the stills FF descriptor, the realtime side is already a 1/3-width stream, and the full width goes only through of0.
- The two-halves reading of rcv0/rcv1 is [I], but consistent with the port x offsets.

#### V.1.7 Claim 9: register families

- [O] The reglist rows match. Each row is `0x646F0320 + 24*k` = {u32 ptr, u8[20]}, with the register number at `ptr-2`:
  - `0x042A` (row `0x646F0C38`): col0 88, col1 62, col5/7/14 58, col17 62;
  - `0x04E2` (row `0x646F0F20`): col1 112, col5/7/14 191.
- **Refuted part:** "reads only one third of the width" rests on FE record 24 being 2016 wide. The FE record is the realtime stream. V.1.6 shows a stills descriptor whose FE-side mux is 2016 wide while of0 carries the full 1517-word (6048 px) line. So the FE width does not show the sensor width for 0x68. Which DFE record 0x68 uses is unresolved (open item 1).

#### V.1.8 Claim 10: FE step

- [O] The u16 at `0x63E0D9A6` (rec 10 + 0x20E) = 5818, and at `0x63E12DA6` (rec 26 + 0x20E) = 5818.
- [O] 3376 x 4096 / 5818 = 2376.9; 4000 x 4096 / 6888 = 2378.6.
- That `+0x20E` is the *vertical* step, and that nothing downstream reads the FE input height, are [I]. The only support is that 2376 = 1.1 x 2160 and stills rec 4 gives 1119.
- The value 3392 appears at 10 offsets in each record (`+10, +22, +30, +42, +50, +62, +70, +130, +138, +170`, ...). All of them must move together, which A1's CSV does.

#### V.1.9 Claim 12: kit naming

- [3P] `helper/m3og_design.h:1144-1145`: `fe_rec_0a` = `0x63E0D798` (= rec 10) and `fe_rec_19` = `0x63E12B98` (= rec 26).
- The kit's "keys" 0x0a/0x19 are exactly the selector sub-indices 10/25.
- The analysis doc (lines 253-254) shows test 22 writing the values of crop records 20/2 into them.

### V.2 Claim 8 in detail (debug override)

**Confirmed [O]:**
- `0x63937A3C add r3,pc` with literal `0x00E1BE74` gives GOT `0x647538B4`.
- `0x63937ABC ldr r2,[pc,#0x10]` loads 0x4298. `[GOT+0x4298]` = `0x6433AA40`, so the field is at `0x6433AA50`. Its image value is 0.
- The code is `ldr r3,[r3,#0x10]; cbz; str r3,[r1]`.
- The only `bl` to `0x63937A30` is at `0x63953CFA`.

**Refuted: "no writer in the image".** Absolute pointers to every byte `0x6433AA40..0x6433AB3F` form a 256-entry byte-pointer table at `0x64707558..0x64707957`. It sits right after the `Camera::ADJ_MAIN` responder type-info.
- `GOT+0x4C48` = `0x64707558`.
- Its only user, `0x6392CACE..0x6392CAE6`, registers it as `{id 0, table, 0x100}` in a page registry at `0x647069D4` through `0x6392CA8C`.
- Accessors at `0x6392B014..0x6392B260` index that registry by page/offset/size, with read and write variants (`0xFF` selects one).
- So the struct is page 0 of a generic byte-addressable ADJ/debug data interface. A writer exists; it just never uses the immediate offset `+0x10`.
- That makes the field more likely a real service/debug knob, and less certain to be 0 at run time.

**Weakened: "replaces the drive-mode request code".**
- [O] `0x63937A30` writes only `[r4+4]`/`[r4+0x18]` (runtime), or the constants 1 and 2, into the same `[r1]` slot.
- [O] Inside the selector `0x639336DC` the value becomes r8. Case 2 tests it with `cmp.w r8,#0` and passes it on as r2 to `0x637CAD08` and as r1 to `0x63932FD8`.
- [O] On the path that contains `0x63933C44/0x63933C5A` (cited by the report as the 4K branch, mode-enum case 7 at `0x63933AD8`), **r8 is overwritten on every route before use**:
  - constants: `0x63933AEA/AEE` (0x41/0x22), `0x63933B06` (0x43), `0x63933B16` (0x40), `0x63933B88`/`0x63933B9E` (0x20), `0x63933BA4` (0x42);
  - or a call result: `0x63933B84 mov r8,r0`.
- So the override does not reach `0x63933290` on that path.
- Whether 0x44 is a meaningful value for this slot (a sensor driver code, or a small request enum) is **not established**.

### V.3 New observation that bears on the levers [O]

Every reglist column with a non-zero step-1 window has `0x0728|0x0729` + `0x072A|0x072B` = 2079..2080:

| Columns | Start | Count | Sum |
| --- | --- | --- | --- |
| 0/1/4 | 59 | 2021 | 2080 |
| 2/3 | 605 | 1475 | 2080 |
| 14 | 373 | 1706 | 2079 |
| 15 | 665 | 1415 | 2080 |
| 16 | 983 | 1097 | 2080 |

- The subsampled columns end at the same place: col 6 `599 + 3*493` = 2078 and col 17 `371 + 3*569` = 2078.
- The coarse block `0x002C + 0x002E` = 21 in every column: 0+21, 4+17, 6+15, 8+13, 10+11.
- So every programmed window is anchored at the same far end.
- Either the start/count pair is not a centred physical window, or vertical centring happens elsewhere, for example in the FE offsets. In both cases the report's unit interpretation (line pairs, centred crop) is [I] at best.
- A1 (61 + 2018 = 2079) and A3 (299 + 1780 = 2079, from `A3_823_plus148.csv`) both keep the invariant. **S1 (61 + 1706 = 1767) breaks it.** S1 would be the only configuration in the image whose window does not reach 2079/2080.

### V.4 Levers

| Lever | Address/stock check | Verdict | Notes |
| --- | --- | --- | --- |
| S1 window start `0x646F13CA`/`0x646F13E2` | stock `75`/`01` = 373 [O] | **C** (address), **R** (expected effect stated as the likely outcome) | Breaks the start+count invariant (V.3). "Valid clip, field of view moved 624 rows" is one possible result. A failed or garbage readout is just as plausible, so S1 does not cleanly isolate the question. A start-only test that keeps the invariant cannot exist. The cleanest sensor-only probe is A3's window (299/1780) with stock DFE counts. |
| Coarse block `0x646F0662`/`0x646F067A`/`0x646F04E2` | stock `04`/`11`/`17`; stills cols 0/1/4 = `00`/`15`/`1B` [O] | **C** | Keeps the block-sum invariant (21). 0x1A is used by the full-block LV cols 5/7, so `0x0012` is not a pure block width. |
| Window count `0x646F13FA`/`0x646F1412` | stock `AA`/`06` = 1706 [O] | **C** (address/value) | 2018 = `E2 07`. 1780 (A3) is valid only together with start 299 (`2B 01`), as `A3_823_plus148.csv` does. The lever text omits that pairing. |
| Transfer `0x63E19CE4/E6`, `0x63E19D5E`, ROM `0x63E21204/08` | 3436/835, 3436, 836/1718 [O] | **C** (static), **U** (runtime) | The runtime pair `0x64200D88/8C` and derived byte `0x64201B6C` are 0 in the image (filled at run time), so 0x26 cannot be checked statically. Derived formula: round(24 x P/525) gives 38/32/33 for 836/707/727. **Missing:** `0x63E19CEC` (`0xFC0A1524` = 635 = period - 201) is not adjusted (V.1.4). |
| FE step `0x63E0D9A6`, `0x63E12DA6` | 5818 / 5818 [O] | **C** (address), **U** (effect) | Heights 3426/3392/3376 appear at many offsets per record (V.1.8). The kit CSV covers them. |
| Override `0x6433AA50` = 0x44 | 0 [O] | **R/U** | See V.2. The field can be written through the ADJ page-0 byte interface. On the cited 4K path the argument is overwritten, and the value's semantics are unknown. Treat as QEMU-only exploration. |
| tbb[0] `0x635D6432` 0x14 -> 0x0E | `141b...` [O] | **C** (mechanism) | Benefit for full height depends on the override, which is unproven. |
| Mode B set | `0x63E08B3C/4C` = `000f7008` (3840x2160) [O]; `0x63777782` = `4ff47063` (`mov.w r3,#0xf00`, imm byte at `0x63777784` = 0x70) [O]; `0x63E4C228`/`0x63E4C2C0` = `0x021C` = 540 [O] | **C** (addresses) | B-A10 is a strip height (540 -> 576), not a "3840x2160 constant". 3456/6000 = 2304/4000 = 0.576 holds. |

### V.5 What to change in the report

1. Section 2.1: stills rows have `+0x12` = 1, not 0. "f" is a float32 at `+0x18`.
2. Section 2.2 and lever S1:
   - add the start+count = 2079/2080 invariant;
   - drop or downgrade S1's "clean shift" prediction;
   - consider A3's sensor window with stock DFE counts as the sensor-only probe.
3. Sections 3.2 and 5.1 S3: add `0xFC0A1524` (`0x63E19CEC`) to the pacing change, either A2's 506 or period - 201.
4. Sections 0.4 and 5.2:
   - the override field is **not** writer-less (ADJ page-0 table `0x64707558`, registered at `0x6392CAE6`);
   - the claim that it carries a drive code reaching the 4K branch is contradicted at `0x63933AD8..0x63933C62`.
5. Section 2.2 claim "0x68 reads one third of the width": unsupported. The FE width is not the sensor width (stills FF descriptor: mux 2016 next to a full-width of0).
6. Section 3.3: A1's port is 93,664 B larger than the stills port. It does not match it.
