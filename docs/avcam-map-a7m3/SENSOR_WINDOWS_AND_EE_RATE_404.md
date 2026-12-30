# ILCE-7M3 4.04 av-cam.bin: sensor window records, EE frame-rate commands, MMIO gaps

Offline work: static analysis plus `sony-a7m3` QEMU runs (sections 5 and 6).
No camera or USB was involved. Nothing from the
firmware image is stored in the repository: only offsets, addresses and
dimensions.

## Input identity

| Item | Value |
| --- | --- |
| Image | `av-cam.bin`, 18,449,784 bytes |
| SHA-256 | `e1b0f84e8323005a34b43de6dd0083fca712d2c654f0d9716512e0a54631bbe7` (the image `docs/avcam-map-a7m3/` maps) |
| Source | FAT12 partition `nflasha3` (`/system`) of a read-only full dump of a retail ILCE-7M3 on 4.04, read with a host-side FAT12 reader. The same bytes come from Sony's 4.04 updater (`0700_part_image/dev/nflasha3`). |
| Addressing | ORIL base `0x635c6000`; `VA = 0x635c6000 + file offset`; on the camera `PA = VA - 0x60000000` |
| ISA | ARM/Thumb-2 (BIONZ X), as `tools/research/avcam_a7m3_phase3.py` assumes |

Reproduce:

```bash
python -m tools.research.avcam_a7m3_fe_windows <av-cam.bin>
python -m unittest tests.test_avcam_a7m3_fe_windows
```

`python -m tools.research.avcam_indexer index <av-cam.bin> --out <dir>` on the
same image gives the denominators `docs/avcam-map-a7m3/` publishes (57,567
candidate functions, 322 commands, 759 tags, 177 MMIO pages).

## 1. Front-end sensor window records

Observation. 30 records of `0x540` bytes start at VA `0x63e0a318` (file
`0x844318`). Each record starts with window descriptors of ten little-endian
`u16`:

`read_w, read_h, org_x, org_y, valid_w, valid_h, off_x, off_y, out_w, out_h`

with `off + out <= read` and `out <= valid <= read` in every record. The first
descriptor of each record:

| # | VA | read | valid | offset | out | out aspect |
| ---: | --- | --- | --- | --- | --- | ---: |
| 0 | `0x63e0a318` | 3040x340 | 3032x336 | 4,12 | 3024x320 | 9.450 |
| 1 | `0x63e0a858` | 1248x1146 | 1244x1136 | 0,16 | 1238x1124 | 1.101 |
| 2 | `0x63e0ad98` | 2720x2852 | 2720x2828 | 0,28 | 2714x2820 | 0.962 |
| 3 | `0x63e0b2d8` | 1056x732 | 1048x708 | 12,36 | 1024x684 | 1.497 |
| 4 | `0x63e0b818` | **6048x4064** | 6024x4024 | 12,44 | **6000x4000** | 1.500 |
| 5 | `0x63e0bd58` | 1952x1112 | 1936x1096 | 8,24 | 1920x1080 | 1.778 |
| 6 | `0x63e0c298` | 1248x1146 | 1248x1136 | 6,16 | 1242x1124 | 1.105 |
| 7 | `0x63e0c7d8` | **6048x4064** | 6024x4024 | 12,44 | **6000x4000** | 1.500 |
| 8 | `0x63e0cd18` | 1216x1112 | 1216x1096 | 8,24 | 1208x1080 | 1.119 |
| 9 | `0x63e0d258` | 2016x578 | 2012x574 | 6,6 | 2000x570 | 3.509 |
| 10 | `0x63e0d798` | 3168x3426 | 3168x3392 | 12,42 | 3156x**3376** | 0.935 |
| 11 | `0x63e0dcd8` | 1344x942 | 1324x880 | 6,66 | 1312x872 | 1.505 |
| 12 | `0x63e0e218` | 2016x1146 | 2012x1136 | 6,16 | 2000x1124 | 1.779 |
| 13 | `0x63e0e758` | 1216x1112 | 1216x1096 | 0,24 | 1208x1080 | 1.119 |
| 14 | `0x63e0ec98` | 2016x578 | 2012x574 | 6,6 | 2000x570 | 3.509 |
| 15 | `0x63e0f1d8` | **4032x2976** | 3960x2648 | 12,186 | **3936x2624** | 1.500 |
| 16 | `0x63e0f718` | 2176x2208 | 2176x2176 | 12,40 | 2164x2160 | 1.002 |
| 17 | `0x63e0fc58` | 2016x808 | 2012x802 | 6,8 | 2000x798 | 2.506 |
| 18 | `0x63e10198` | 2208x2208 | 2200x2176 | 0,40 | 2188x2160 | 1.013 |
| 19 | `0x63e106d8` | 2016x808 | 2012x802 | 6,8 | 2000x798 | 2.506 |
| 20 | `0x63e10c18` | 2752x2852 | 2752x2828 | 6,28 | 2746x2820 | 0.974 |
| 21 | `0x63e11158` | 1344x406 | 1324x382 | 6,28 | 1312x374 | 3.508 |
| 22 | `0x63e11698` | 2016x4056 | 2008x4024 | 4,44 | 2000x4000 | 0.500 |
| 23 | `0x63e11bd8` | 1344x406 | 1324x382 | 6,28 | 1312x374 | 3.508 |
| 24 | `0x63e12118` | 2016x4056 | 2008x4024 | 4,44 | 2000x4000 | 0.500 |
| 25 | `0x63e12658` | 1344x564 | 1324x532 | 6,36 | 1312x524 | 2.504 |
| 26 | `0x63e12b98` | 3200x3426 | 3176x3392 | 0,42 | 3164x**3376** | 0.937 |
| 27 | `0x63e130d8` | 1344x2822 | 1320x2648 | 4,186 | 1312x2624 | 0.500 |
| 28 | `0x63e13618` | 2016x1350 | 2012x1340 | 6,14 | 2000x1332 | 1.502 |
| 29 | `0x63e13b58` | **4032x2976** | 3960x2648 | 12,186 | **3936x2624** | 1.500 |

The following descriptors in each record (`+0x14`, `+0x28`, `+0x3c`) are
crops of the same readout (for record 4: `6024x4024 -> 6000x4000`,
`6028x4024 -> 6000x4000`, `1736x1126 -> 1728x1118`).

Inference (not yet tied to a code path):

- Records 4 and 7 are the full-frame 3:2 still readout: the whole active area
  `6048x4064` (origin row 32) is read and `6000x4000` is published. This is
  the widest window in the table, and the open-gate 3:2 reference.
- Records 15 and 29 are the APS-C (1.5x) 3:2 still readout, `4032x2976 ->
  3936x2624`, starting at row 174.
- Records 10 and 26 publish 3376 lines, the 16:9 height of a 6000-pixel-wide
  frame (`6000 * 9 / 16 = 3375`). They are the only 3376-line windows and are
  the 16:9 movie candidates. Their horizontal values (3156/3164) are not
  6000/2 and are probably not pixels; the unit is open.
- Records 22/24 (`2000x4000`) and 27 (`1312x2624`) keep the full still height
  at one third of the width: the 1/3 horizontal sub-sampled variants of the
  full-frame and APS-C still windows.
- Records 5, 12 and 28 (1920x1080, 2000x1124, 2000x1332) are live-view or HD
  windows; records 9, 14, 17, 19, 21, 23, 25 (aspect 2.5 to 3.5) look like
  short AF / high-frame-rate readouts.

So the 16:9 movie windows use 3376 of the 4024 valid lines, and an open-gate
3:2 movie mode would need a window with the record 4 geometry
(`read_h 4064`, `valid_h 4024`) on the movie path. No movie record in this
table has it.

Open:

- No literal or GOT pointer holds `0x63e0a318` or any record start; the table is
  reached through a computed base. The indexing function is not located yet.
  (Readers and the record used per movie setting are now measured; see
  "Horizontal window: front-end records per mode".)
- The sensor class is `Camera::Imager::IMX410::C_ImagerCtrl_IMX410` (type name
  at `0x63f02ca4`; `ImagerDrvParam_IMX410` at `0x63f02cd1`). Note: the `2B`
  domain title in `avcam_progress.md` says IMX284, the ILCE-6400 sensor; the
  ILCE-7M3 image carries IMX410 classes.
- The pages `0xfc0b0000`-`0xfc0be000` are written by `0x637a7e1c`,
  `0x637a8060` and `0x637a8b8c` (the imager/DFE window, see section 3); whether
  these functions copy the records above into the front end is not checked.

## 2. EE (live-view) frame-rate mode commands

Observation. Four `av_command_table` entries carry a one-byte request at
`msg + 8` into words of the LiroSeq parameter block at `0x645ff774`:

| Command | Handler | Checker (`LiroSeq ParamCheckErr@%s[...]`) | Field | Word |
| --- | --- | --- | --- | --- |
| `0x40E1` | `0x63be1590` | `0x63be97a0` `ee_frate_mode_req` | `+0xb4` | `0x645ff828` |
| `0x410D` | `0x63be1558` | `0x63be97d4` `ee_frate_mode_req_hi_speed` | `+0xb8` | `0x645ff82c` |
| `0x40EB` | `0x63be1520` | `0x63be9808` `ee_frate_mode_by_hdmi` | `+0xbc` | `0x645ff830` |
| `0x40EC` | `0x63be14e8` | `0x63be983c` `ee_frate_mode_by_evf` | `+0xc0` | `0x645ff834` |

- Each handler logs `SET_EE_FRAME_RATE_MODE_BY_EVF[%d]` (and the HDMI,
  still and still-hi-speed variants) through the `FW:` logger `0x6396abc0`
  when the byte at `+0x32` of the object behind GOT slot `0x647582ac` is set,
  and returns 1.
- Each checker calls `0x63be5844` (returns the block at `0x645ff774`) and
  compares the stored word with the new request byte.
- The four words are 0 in the image (`.data`).
- No other reader of these four words was found. The scans covered direct
  `ldr [rX,#off]` after every PC-relative base in `0x645ff4a0..0x645ff834`, and
  after all 275 `bl` call sites of the two getter thunks that return
  `0x645ff774` (`0x63be5764`, `0x63be5844`; shape `ldr r0,[pc]; add r0,pc; bx lr`).
  Only the four checkers read the words. The consumer probably copies the block
  (`ldm`/memcpy) or indexes it with a register. Open.

Relation to the rear-panel 60 fps work: the panel/EVF live-view rate request
reaches av-cam as command `0x40EC` (by EVF) and `0x40E1` / `0x410D` (still
live view). A QEMU write watchpoint on guest PA `0x045ff828`-`0x045ff837`,
with Display Quality toggled from the menu, will show which value each panel
setting sends and lead to the consumer.

### EE frame-rate words in QEMU (2026-12-05, run `run23G`, stock)

Run `run23G`: cold boot. Then Setup2 → Display Quality, Slot 2, XAVC S HD
60p, MOVIE 12 s, STOP. Probes: `vmem` on `0x645ff828`-`0x645ff837`, the
mode-set method `0x637b418c`, and SGC0. Local script: `run23g.sh`.

[C] Writes, all with value 0:
- boot: `0x63beac2a`-`0x63beac36` (all four words, an init path not listed
  above);
- then the four handlers once each: `0x63be14f2` (`+0xc0`, by EVF),
  `0x63be152a` (`+0xbc`, by HDMI), `0x63be1562` (`+0xb8`), `0x63be159a`
  (`+0xb4`);
- `+0xb4` and `+0xb8` are written again when live view starts (driver
  mode 0x01 → 0x03), when the menu opens, and when REC starts (mode 0x05).

[C] Reads: about 6 160 reads of each word, all by the copy routine at
`0x63ad2a88`/`0x63ad2a90`. The same routine copies the FE records and the
mode request block. So the consumer copies the whole parameter block every
frame, as guessed above. The code that uses the copy is the next step (it
needs the copy's caller, for example a probe on `0x63ad2a54` with `lr`).

[C] In this emulator Display Quality shows "High" greyed out, and Enter
answers "This function is currently disabled". So the request byte could not
be changed, and all requests stayed 0. Whether 0 means 60 fps or 30 fps is
open. The same factory presets give the rear LCD 29.97 fps under High
(section 7).

## 3. `sony-a7m3` MMIO gaps against the 177 av-cam pages

Static heuristic over `emulators/qemu-a6400/qemu-overlay` at
`origin/main` `36653406`: a page counts as modelled when the overlay names an
address in it or maps a range over it. This is a lower bound on coverage
(device bases computed at run time are missed); confirm with a `-d unimp`
run before modelling anything.

- 99 of 177 pages are named or mapped by a device.
- 42 pages sit only inside a plain read-back register file
  (`cxd90014-regfile`): `cxd90045.imager` `0xfc000000`+`0x200000` (34 pages,
  among them `0xfc0b0000`-`0xfc0be000`), `clkgen-f28` (`0xf2801000`,
  `0xf2806000`), `f35-cfg` (`0xf3502000`, `0xf3503000`, `0xf3506000`) and
  `f388-cfg` (`0xf388c000`-`0xf388e000`). Writes read back; status bits,
  busy flags and interrupts do not exist there.
- 36 pages reach only `cxd90045.unmodelled` / `unassigned`:

  `0xf07c2000 0xf2007000 0xf2913000 0xf292b000 0xf3002000 0xf3003000
  0xf300c000 0xf300d000 0xf3011000 0xf3014000 0xf3015000 0xf30ad000
  0xf3102000 0xf3103000 0xf3111000 0xf3114000 0xf3115000 0xf3405000
  0xf3408000 0xf3442000 0xf3443000 0xf3480000 0xf3580000 0xf3851000
  0xf3951000 0xf3a50000 0xf3a51000 0xf4001000 0xf4004000 0xf4005000
  0xf500e000 0xf50a0000 0xf50b0000 0xf50c0000 0xf8cd9000 0xfb89d000`

  Busiest referencing functions: `0x63773824` (`0xf3851000`, `0xf3951000`,
  `0xf3a50000`, `0xf3a51000`, register strides of `0x100`), `0x6397c3ce` /
  `0x6397c86a` / `0x6397cd42` (`0xf3003000`, `0xf3011000`, `0xf3014000`,
  `0xf3103000`, `0xf3111000`, `0xf3114000`, offsets `+0x18c`/`+0x198`/`+0xa00`),
  `0x63a19b4c` / `0x63a194a8` / `0x63a19870` (`0xf2806000`, `0xf3405000`,
  `0xf3408000`, `0xf3442000`, `0xf388c000`-`0xf388e000`) and `0x63aa1c82`
  (`0xf50a0000`/`0xf50b0000`/`0xf50c0000`, `+0x80`-`+0x8c`).

How this relates to the 64.40 % in `avcam_progress.md`: that figure is a
static mapping score. 168 of the 177 MMIO pages stay `DECOMPILED` because
`avcam_a7m3_phase3.verify_mmio` needs a referencing function that returns from
a zero-stub Unicorn replay with at least one access to the page. Callee stubs
for the functions listed above (and register models with read values that let
the polling loops exit) are what moves pages to `SPEC_READY`; the other weights
are commands (96.02 %, 290/322 already `SPEC_READY`), tags (224 `UNMAPPED`) and
candidate functions (7,703 `UNMAPPED`).

## 4. Cross-check with slicey64/a7iii

[slicey64/a7iii](https://github.com/slicey64/a7iii) at commit `4a2910769f`
(`GPL-3.0`; see [RELATED_REPOSITORIES.md](../RELATED_REPOSITORIES.md)) maps the
same image independently. Its repository was read only, none of its tools were
run, and nothing of its text or code is copied here. Each point below was
re-derived from the local bytes.

| Upstream claim | Local check |
| --- | --- |
| `av_command_table` at `0x64739ca0`, 322 entries; names from the firmware's strings | Same table (file `0x1173ca0`, first entry `0x4000`). Its names for `0x40E1`/`0x40EB`/`0x40EC`/`0x410D` match section 2 (`SET_STILL_EE_FRAME_RATE_MODE`, `SET_EE_FRAME_RATE_MODE_BY_HDMI`, `SET_EE_FRAME_RATE_MODE_BY_EVF`, `SET_STILL_HI_SPEED_EE_FRAME_RATE_MODE`) |
| One LiroSeq parameter block at `0x645ff774`, reached through getter `0x63be5844` | Same; a second getter `0x63be5764` returns it too |
| Receiver V-total base `0x1296` (4758) — but see section 6: in `rt_t18` 0x1296/0x0e96 are line periods (µs × 256), not line counts | `movw r1/r1/ip, #0x1296` at `0x63b7536c`, `0x63b7539c`, `0x63b75414` |
| V-total baseline `+0x1000` in `FUN_63b652d0` | `add.w r1,r1,#0x1000` at `0x63b65f48`/`0x63b66126` and `add.w r2,r2,#0x1000` at `0x63b65f5e`/`0x63b6613c`; the upstream byte list (`0x63b65f4a`/`0x63b65f60`/`0x63b66128`/`0x63b6613e`) addresses each instruction's immediate byte. `FUN_63b652d0` (4,982 bytes) has one caller, `0x63b7081c`; it calls `0x63b74f28` twice and `0x63b74e18` six times |
| Runtime V-total tables `rt_t18` `0x641fece8`, `rt_t40` `0x641ff674` are built at mode init | Zero in the image (consistent). In QEMU they are built at boot by `0x635ca230`, not by `FUN_63b652d0`; entries 8/9 hold 4758/3734/3478 (section 5) |
| 4K output 3840x2160 at `0x63de8ed8`; output raster H455 x V3300 at `0x63e21120` | Same values; `0x63e21120` is the sensor HMAX/VMAX record of mode 19 (47.952 Hz), not an output raster (section 6) |
| 3376-line capture height in the `size_rows` block `0x63e22044` | 3376 sits at `+0x3c` (`0x63e22080`) and `+0x88` (`0x63e220cc`) of that block, not at its first word |

How it fits section 1 (inference): the 16:9 movie windows (records 10/26) read
3426 lines, inside a receiver V-total of 3734. The full-frame 3:2 window
(record 4) reads 4064 lines, more than 3734. So a movie mode using that window
cannot complete a frame under the stock V-total. This matches the upstream
account of the open-gate freeze: frame 1 never completes and the next start
misfires.

Upstream reports that on the camera its RAM patch of the `+0x1000`
immediates reverted while a data byte patched in the same pass persisted (its
test18). The QEMU `sony-a7m3` machine offers a test bench without that limit.
Patch the immediates in a copy of the emulator's `av-cam.bin` input, enter movie
mode, then read `rt_t18`/`rt_t40` with `pmemsave` at guest PA `0x041fece8` /
`0x041ff674` (`VA - 0x60000000`). That shows
whether the generator follows the patch, before anyone writes camera RAM.

The same upstream kit predicts that `/usr/lib/libJiritsu.so`,
`/usr/lib/libsencore.so`, `/usr/codec/vcd_firmware.bin`,
`/usr/share/pmbp/DeviceInfo.xml` and `/system/av-cam.bin` on a 4.04 body equal
the update's files. All five SHA-256 values match its expected values in our 4.04
partition dump (`nflasha15`/`nflasha3`), so that check needs no service mode. Its `DmmConfig.bin` prediction (`/setting`) stays open: the dump excludes
`/setting` by policy.

## 5. QEMU V-total bench

Inputs:
- `tools/research/avcam_a7m3_vtotal_bias.py` writes a new file. It never
  modifies its source.
- It accepts only the pinned 4.04 image.
- It checks that each of the four sites decodes as `add.w rX, rX, #0x1000`.
- It re-encodes the immediate as `0x1000 + bias` and checks the round trip.

With the default `--bias 0x140` (+320, the upstream test18 value), only the imm8
byte of each instruction changes (`0x80` → `0x8a`). The four bytes are
`0x63b65f4a`, `0x63b65f60`, `0x63b66128` and `0x63b6613e`. Output SHA-256:
`377617ba91631f805ad02d03d75ab724df9d3d82187b885da4161235d2f4017b`.

`emulators/qemu-a6400/run.sh` gains `AVCAM_VTOTAL_BIAS=<bias>`, a declared
stimulus and not a fix:
- All hash gates, `IDT_CAM` included, still check the original packaged
  av-cam.
- Only the run-directory copy loaded at PA `0x035c6000` is patched.
- The receipt is written to `vtotal-bias.json`.

Where the generator runs (static): `FUN_63b652d0` has one caller, `0x63b7081c`.
That function has 11 callers, among them still-capture paths
(`0x63bd3c68` ← `0x63b91f00`, `EC_CaptureRaw_DSLRGP.cpp`; `0x63bd3cd8` ←
`0x6391ce2c`, `RawDevInit`). So the generator is probably not movie-only, and
the live-view shooting screen already reached in E0796 may build `rt_t18`.

Procedure:
1. Run A: the E0796 live-view recipe (base + F01 + `IMAGER_THERMISTOR=1
   DFE_DDR_LP=1 IDT_CAM DFE_DRAM_MR8=0x1F IDT_REG_READBACK=1`). Use the TCG
   trace plugin with a probe at PA `0x03b652d0`, to record whether the generator
   ran.
2. At the shooting screen, run HMP `pmemsave 0x041fece8 0x208 rt_t18.bin` (10 ×
   0x34-byte entries) and `pmemsave 0x041ff674 0x208 rt_t40.bin`.
3. Run B: the same with `AVCAM_VTOTAL_BIAS=0x140`.

Reading the results:

| Result | Meaning |
| --- | --- |
| Both dumps zero | The generator did not run; the test needs movie mode |
| A has 3734 (`0x0e96`); B has `0x0e96 + 0x140` | The generator follows the code patch; on the camera, the revert seen in test18 is what blocks it |
| A and B equal and non-zero | V-total comes from another path; re-check the chain |

### Result (2026-12-03, runs `run17A`/`run17B`, QEMU 11.1.3 + overlay)

Both runs used the E0796 live-view recipe plus `DFE_DRAM_MR8=0x1F`, with a
cold boot and the first-boot wizard replayed over HMP. Both reached the P
shooting screen with live-view bars and no kernel fault. The TCG plugin
(`tools/tcg_trace.c`) had exact-PC probes at `0x63b652d0` (`gen`) and
`0x63b7081c` (`caller`), plus a write watch on VA `0x641fece8..0x641ff87c`.
Run B added `AVCAM_VTOTAL_BIAS=0x140`; HMP `xp` at the shooting screen read
`f501 518a` at PA `0x03b65f48` and `0x03b66126`, so the patch was in RAM.

[C] Observed:
- `rt_t18` and `rt_t40` are built during boot, before any movie mode.
  All 1308 watched writes come from one function, `0x635ca230`. It computes
  each field in VFP double precision and stores it with `vstr`, the first at
  `0x635ca29e`. Its caller chain is `0x637b5b14` ← `0x637b4a90` (string
  `calcDrvParamWithArg ZAF Skip`).
- `rt_t18` holds ten 0x34-byte entries. Entries 8 and 9 start with `0x1296`
  (4758) and `0x0e96` (3734) and carry `0x0d96` (3478) at `+0x2a`: the same
  values upstream read on the camera. Entries 0..7 start with `0x0fab`/`0x0bab`
  (4011/2987), the same 0x400 apart.
- `0x63b7081c` ran 619 times (607 from return address `0x63bb7229`).
  `FUN_63b652d0` (`0x63b652d0`) ran **0** times in both runs.
- With the bias in RAM, `rt_t18` and `rt_t40` are byte-identical between A and B
  (`cmp` clean, 0x208 bytes each).

[I] Reading: at least in still live view, the 3734 V-total in `rt_t18` is
computed by `0x635ca230` from driver parameters. It does not pass through the
`add.w #0x1000` sites. That alone explains why upstream's test18 saw `rt_t18`
unchanged, whether or not its code bytes reverted on the camera. Whether
`FUN_63b652d0` runs in movie mode, and what it writes there (receiver
registers rather than `rt_t18`?), stays open: QEMU has not reached movie mode
on this body. The lever to study next is the input of `0x635ca230`: the byte
table reached through `r5`, and the double constants in its VFP chain.

## 6. What the `rt_t18` words are: line period and VMAX

Run `run17C` was a short boot with probes on the `0x635ca230` call site
(`0x637b5bc6`), after its first helper call (`0x635ca250`), and on
`0x63ced8da`. It read the builder's inputs for all 47 modes. Every input
pointer lands in the image, and the bytes read at runtime equal the file's
bytes. Tool: `tools/research/avcam_a7m3_sensor_timing.py`.

| Input | Address | Content |
| --- | --- | --- |
| Context | `0x641fec38` | `+0x18` = `0x641fece8` (output), `+0x24` = C, `+0x28` = D, `+0x30`/`+0x34` = per-mode tables |
| Mode timing A | `0x63e20f58 + n * 0x18` | `u32 hmax` (sensor clocks per line), `u32 vmax` (lines per frame), `u32`, `u32 hmax2` |
| Descriptor D | `0x63e22724 + n * 0x24` | `u8` at +1 = 2 for every mode (lines per stored unit) |
| Clock C | `0x63e4e79c` | `u16 72, 72, 2173, 2350`; 72 = sensor clock in MHz |

`0x63ced8da` returns `hmax / 72` µs. `0x635ca230` then stores, at entry
`0x641fece8 + n * 0x34`:
- `+0x04`: `ceil(256 * 2 * hmax / 72)`, the period of two sensor lines in
  1/256 µs;
- `+0x00`: `+0x04` plus `256 * D.h4 / C.h0`. With `D.h4` = 288 and `C.h0` = 72,
  that adds 4 µs = 0x400 (the descriptor's `+0x08` half-word is a multiplier, 1 here);
- `+0x08`: `256 * D.h2 / C.h0` = 256 × 36 / 72 = 0x80 (0.5 µs);
- `+0x18`/`+0x1a`: `vmax / 2`.

[C] For all ten dumped entries, `+0x04` and `+0x18` equal these formulas exactly.
`+0x04 / 256 * +0x18` is the frame period: 59.94, 119.88, 239.76 and 252.10 Hz.

So **3734 (`0x0e96`) is not a line count**. It is 14.586 µs, the period of two
lines at HMAX 525 (mode 8, 59.94 Hz, VMAX 2288). The sibling `0x1296` (4758)
is that period plus 4 µs (1024/256). The match with `0x1296` literals in
`FUN_63b74f28` is a numeric coincidence of value, not a data path.

Selected modes (all 47 in the tool output):

| n | A record | HMAX | VMAX | Frame rate |
| --- | --- | --- | --- | --- |
| 0, 5, 6, 16 | `0x63e20f58`… | 420 | 2860 | 59.94 |
| 8, 13, 14, 17 | `0x63e21018`… | 525 | 2288 | 59.94 |
| 18, 21, 24 | `0x63e21108`… | 455 | 2640 | 59.94 |
| **19**, 22, 25 | **`0x63e21120`**, `0x63e21168`, `0x63e211b0` | **455** | **3300** | 47.952 (2 × 23.976) |
| 26 | `0x63e211c8` | 440 | 2730 | 59.94 |
| 28 | `0x63e211f8` | 525 | 2860 | 47.952 |
| 30–32 | `0x63e21228`… | 1120 | 4500 | 14.286 |
| 33, 34 | `0x63e21270` | 637 | 4500 | 25.118 |
| 35–37 | `0x63e212a0`… | 1120 | 3260 | 19.720 |

Mode 19 is the camlog line upstream quotes for the open-gate freeze
(`DrvSgc0Start … H455,V3300`). Its record `0x63e21120` is the one upstream
called the "output raster". It is the sensor HMAX/VMAX pair of that movie mode,
and its `rt_t18` entry is at `0x641ff0c4` (`+0x04` = `0x0ca4`, 12.64 µs).

[I] For the open-gate question this moves the lever:
- The frame length in lines for the H455/V3300 mode is the constant VMAX
  word at `0x63e21124` (with the same pair at `0x63e2116c` and `0x63e211b4`).
  This is data in the image, not code.
- `rt_t18` is built from it at boot. A change to the record after boot does not
  reach `rt_t18` unless the builder runs again.
- Readout of a taller window at the same HMAX needs a larger VMAX, which
  lowers the frame rate (3300 → 4064 lines would give ~38.9 Hz).
- Whether the sensor registers and the receiver take VMAX from this record or
  from `rt_t18` is not established. The next QEMU bench is to patch
  `0x63e21124` in a copy, as `AVCAM_VTOTAL_BIAS` does for code, and watch
  `rt_t18` entry 19 and the DFE/SGC register writes.

### VMAX data bench (2026-12-03, runs `run17D0`/`run17D1`)

Setup:
- `tools/research/avcam_a7m3_vmax_patch.py` writes a copy with per-mode VMAX
  words changed (pinned image only; each target must hold VMAX > 1).
- `run.sh` gains `AVCAM_MODE_VMAX=19=4064`. Like `AVCAM_VTOTAL_BIAS`, it
  patches only the run-directory copy and writes a receipt; the two options
  cannot be combined.
- Both runs were short cold boots without the wizard. They used the
  live-view recipe and a read watch on the whole table A
  (`0x63e20f58..0x63e213c0`). At about 170 s, `pmemsave` dumped the full
  47-entry array (`0x041fece8`, 0x98c bytes).
- HMP `xp` in `run17D1` read `0x00000fe0` (4064) at `0x63e21124`.

[C] Observed:
- Readers of table A: in both runs, 1313 reads from 24 PCs, all inside the
  boot-time builders `0x63ced75a`, `0x63ced824`, `0x63ced8da`, `0x635ca230` and
  `0x635ca440`. Each mode is read once. Nothing else read the table up to the
  language screen.
- With mode 19 at VMAX 4064, only entry 19 (`0x641ff0c4`) changed, in 9 bytes:
  `+0x18`/`+0x1a` 1650 → 2032 (VMAX/2), `+0x10` 1649 → 2031, and `+0x24`
  `0x0051762b` → `0x00645239`. The other 46 entries and every other byte of
  entry 19 are identical, including the `+0x04` line period `0x0ca4`.
- `+0x24` is the frame period in 1/256 µs: 20854.2 µs (47.952 Hz) → 25681.2 µs
  (38.94 Hz).

[I] The record → `rt_t18` data path is confirmed. A data patch of `0x63e21124`
made before the builder runs changes the mode-19 frame length and nothing else.
QEMU has not reached the movie mode, so this bench cannot say whether the DFE/SGC
receiver and the sensor registers then follow entry 19. That needs movie-mode
entry in the emulator, or a read of entry 19 on a camera.

### Live-view consumer and movie entry (2026-12-03, runs `run17E0`, `run17F0`/`run17F1`)

[C] Movie button and card (run17E0):
- The a6400 MOVIE input (host key `r`, GPIO P0.10) also works on the ILCE-7M3.
  Without a card, the stock dialog reads "No memory card. Cannot record movie.
  Slot 1".
- The card is a fresh SDHC FAT32 image made with `qemu_media create-sdhc`,
  inserted over QMP with `sd-attach`. It mounts (`[MMCD_IOCTL_MOUNT] END`,
  `mmca10: p1`) and the slot-1 icon turns orange. 90 s later, MOVIE still shows
  the same no-card dialog, so recording, and hence movie-mode entry, was not
  reached. Formatting the card in the camera menu is the untried next step.

[C] Readers of `rt_t18` in live view (run17E0, read watch on the whole array):
- Entry 18 (HMAX 455, VMAX 2640, 59.94 Hz) is read 58,267 times, entry 5
  5,903 times and entry 0 342 times. Every other entry is read 14 times.
- The bulk reader is `0x63ced4f2..0x63ced50c` inside `0x63ced432`. That function
  maps a mode id to an index (`0x63cecfe6`) and fills a capture-parameter block
  from six per-mode tables reached through `[this+0x270]` vtable `+0x14..+0x2c`.
  The `rt_t18` entry lands at `+0xa8`. It then calls `this` vtable `+0xec`.
- So the P live view on this emulator runs mode 18, the HMAX-455 family that
  mode 19 also belongs to.

[C] Mode-18 VMAX bench (run17F0 stock, run17F1 `AVCAM_MODE_VMAX=18=3300`):
- Both runs reached live view without faults. A probe after the copy
  (`0x63ced50a`, deref `r5+0xa8`) shows the patched values in every copy: VMAX/2
  1320 → 1650 and frame period `0x00412b56` → `0x0051762b` (16683 → 20854 µs).
- A physical watch on `0xfc000000..0xfc200000` (72,038 writes in F0) found the
  same 3773 registers written in both runs. Only four differed: frame or
  sequence counters `0xfc088380` and `0xfc088398`, and buffer pointers
  `0xfc0a5158` and `0xfc0a6158`.
- No write in that window carries HMAX/VMAX values (455, 910, 2640, 1320).

[I] Superseded by the next subsection: the search above looked for raw
HMAX/VMAX values, but SGC0 stores them minus one and packed into one word.
In F0/F1 (no card) `0xfc0a1120` was written only at boot, with the mode-0 word
`0x01a30b2b`, so the mode-18 patch could not change it. With a card inserted,
live view re-programs it with mode-18 timing (`run17J1`, below).

### SGC0 timing register (2026-12-03, runs `run17I0`/`run17I1`)

[S] Static chain (Thumb, 4.04 image):
- `0x638e4d60` (string "Sync DrvSgc0Start Error %d") calls `DrvSgc0Start`
  `0x63d25e78` with `r1 = 0x64326dc4`, the global capture-parameter block that
  `0x63ced432` fills.
- `DrvSgc0Start` calls `0x637a4738(block, …)`. That function reads
  `H = u16 [block+0x38]` and `V = u16 [block+0x3c]`. If `u16 [block+0x18]` is
  non-zero, `V` is multiplied by it. It then calls `0x63ce9128(sgc, H, V, …)`.
- `0x63ce9128` passes `V − 1` to `0x63ce8e62` and `H − 1` to `0x63ce8e74`.
  Both setters do a read-modify-write of the DrvSGC0 register `0xfc0a1120`:
  - `0x63ce8e62` inserts `V − 1` into bits 0–13 (`bfi #0, #14`; store at pc
    `0x63ce8e70`);
  - `0x63ce8e74` inserts `H − 1` into bits 16–29 (`bfi #16, #14`; store at pc
    `0x63ce8e82`).
- So `0xfc0a1120 = ((HMAX − 1) << 16) | (VMAX − 1)`, with 14 bits per field.
- These are the only two branch-and-link callers of the setters. The only
  callers of `0x63ce9128` are `0x637a4778` (this path) and `0x63ce630a`.

[C] Probe runs: first-boot wizard; probes at `0x637a4738` (block dump) and
`0x63ce9128`; physical watch on `0xfc0a1100..0xfc0a1200`:
- The write happens only after the first-boot wizard. A boot without the wizard
  waits at the language screen and never starts SGC0.
- Stock (`run17I0`): `DrvSgc0Start` runs twice with block `0x64326dc4`. In both
  calls `+0x18 = 1`, `+0x38 = 420` and `+0x3c = 2860`. `0x63ce9128` gets
  `H = 0x1a4` and `V = 0xb2c`, and the register ends at `0x01a30b2b`.
  The two calls differ only in byte `+0x0a` of the block (`07`, then `05`).
- `run17I1` (`AVCAM_MODE_VMAX=0=3000`, receipt `mode-vmax.json`):
  - the first call carries `+0x3c = 3000`;
  - `0x63ce9128` gets `V = 0xbb8`;
  - the register is written `0x01a30bb7`, exactly the patched mode 0
    `(420 − 1, 3000 − 1)`;
  - the second call (byte `+0x0a = 05`) still carries 2860 and writes
    `0x01a30b2b` back.
  Modes 5, 6 and 16 share mode 0's H420/V2860, so the second call is one of
  those modes. Which one is not identified.

[I] This is a causal link from the per-mode timing record
(`0x63e20f58 + n * 0x18`) through the capture-parameter block to an imager
register. On this emulator SGC0 runs on a timing sequence built from HMAX/VMAX
(the emulator's `cxd90045.imager` device accepts the write). Whether the real
IMX sensor's own VMAX is this register, or is sent over the sensor serial link
from the same block, is still open. The movie modes (19 and the other
HMAX-455 modes) were not reached, so their write was not observed.

### Card, movie recording and live-view SGC0 (2026-12-03, runs `run17J0`/`run17J1`)

[C] Getting MOVIE to start (`run17J0`, stock image; first-boot wizard; fresh
4 GiB SDHC image hot-attached over QMP; probes as in `run17I*`):
- The camera menu lists the virtual card as **Slot 2**. Format → Slot 1 is greyed
  out and Slot 2 is selectable.
  - Format → Slot 2 → Enter shows "Formatting memory card...".
  - The guest logs `emmc_trim() failed` three times, then a re-mount
    (`mmca10: p1`).
  - The image now holds the camera's own tree: `PRIVATE/SONY/SONYCARD.IND`,
    `PRIVATE/M4ROOT/...`, `PRIVATE/AVCHD/BDMV/...` and `AVF_INFO/...`.
- Rec. Media Settings → Prioritize Rec. Media starts at Slot 1. That is why
  earlier runs showed "No memory card. Cannot record movie. Slot 1". After
  switching it to Slot 2, the shooting screen shows the slot-2 icon and 440 shots.
- MOVIE with the default XAVC S HD 60p 50M shows "Cannot record in this recording
  setting ... SDXC Class10 or UHS-I/UHS-II ... Slot 2".
- After switching to File Format AVCHD, Record Setting 60i 17M (FH), MOVIE starts
  recording. The OSD shows `REC`, `AVCHD 60i FH`, slot 2, 33 min left, and audio
  meters.
  - The counter stays at `0:00`, and no clip is written to `STREAM`.
  - Stopping clears the whole OSD to the green background.
  - So the recording pipeline does not run on this emulator. AVCHD on this area
    setting offers 60i only.

[C] SGC0 during live view and movie start:
- With the card in, `DrvSgc0Start` → `0x63ce9128` runs about 320 times in J0
  (109 in J1). Except for the boot calls, every call carries `H = 455`,
  `V = 2640` (block byte `+0x0a = 03`), i.e. the mode-18 timing. The register
  reads `0x01c60a4f`.
  - Between calls the register reads back `0x00800080`, then the setters write
    `0x00800a4f`, then `0x01c60a4f`.
  - The press of MOVIE (AVCHD 60i) causes one more call with the same 455/2640.
    In this setting, movie and live view use the same sensor timing.
- `run17J1` (`AVCAM_MODE_VMAX=18=3300`, same steps up to card attach, no menu):
  every live-view call carries `V = 0xce4` (3300), and the register is written
  `0x01c60ce3` 109 times. The boot calls still write the mode-0 word
  `0x01a30b2b`.

[I] So SGC0's line/frame counts follow the per-mode record of whichever mode
is active:
- mode 0 at boot;
- mode 18 in P live view and in AVCHD 60i recording.

Patching record `n` changes the register for mode `n` (two modes tested, two
results). The live-view re-programming is seen only in runs with a card.
Card admission restarts the capture pipeline, as on the ILCE-7RM4A
([E0816](../evidence/0816-ilce-7rm4a-sd-slot-1-and-2-admitted-with-live-view-prerequisites.md)),
which would explain why. This was not isolated.

Mode 19 (47.952 Hz) needs a 24p setting: XAVC S 24p, which asks for an SDXC
card, or AVCHD 24p, which needs a 50/24p area setting. Neither was reached here.

### Mode 19 on SGC0: XAVC S HD 24p on an SDXC-sized card (2026-12-04, run `run18A`)

[S] How the emulator presents a card larger than 32 GiB (QEMU 11.1.3 tree
used for these runs, `hw/sd/sd.c` and `hw/arm/sony_a6400.c`):
- Any card above 2 GiB gets a CSD version 2.0 register (`csd[0] = 0x40`) with
  `C_SIZE = size / 512 KiB - 1` in a 22-bit field, and OCR bit 30 (CCS) set.
  SD has no separate SDXC flag: a CSD 2.0 card with `C_SIZE` above `0xFFFF`
  (more than 32 GiB) is SDXC. A 64 GiB image gives `C_SIZE = 0x1FFFF`.
- Speed class is advertised only with `SD_UHS_U3=1` (machine option
  `sd-uhs-u3=on`): SD Status reports Class 10, UHS speed grade 3 and V30, and the
  host reports UHS-I. Without it the speed class is 0.
- `tools.research.qemu_media` `sd-attach` / `sd-blockdev` accept any regular
  file above 2 GiB that is 512 KiB-aligned (power of two up to 2 GiB), so a
  64 GiB image is accepted. Only `create-sdhc` is capped at 32 GiB. That cap
  does not matter here, because the camera formats the card itself.

Setup:
- `truncate -s 64g` raw image (all zeros, no partition table), SHA-256 checked.
- First-boot wizard, then `sd-attach` over QMP, with `SD_UHS_U3=1`.
- Probes as in `run17I*`/`run17J*`: `0x637a4738` with a 0x48-byte dump of the
  block, `0x63ce9128`, and a physical watch on `0xfc0a1100..0xfc0a1200`.

[C] Card admission and format:
- The guest log reads `mmc_mmcp_detect_uhs() ... card_ocr:0x1FFFF00` and
  `mmca10: unknown partition table`.
- The camera shows "Unable to use memory card. Format? Slot 2". Enter, then
  Enter again, formats it.
- The format writes the whole card: the host image grows at about 35 MB/s
  until all 64 GiB are allocated (about 33 minutes of wall time).
- The result has an MBR with one type `0x07` partition at LBA 32768 and an
  `EXFAT` boot sector. It holds the camera's tree (`PRIVATE/SONY`,
  `PRIVATE/M4ROOT`, `PRIVATE/AVCHD/BDMV`, `AVF_INFO`). `MEDIAPRO.XML` names
  `systemKind="ILCE-7M3"` and `mediaKind="AffordableMemoryCard"`.

[C] Recording:
- Prioritize Rec. Media = Slot 2, then Movie1 → Record Setting → 24p 50M, with
  File Format XAVC S HD.
- MOVIE (host key `r`) starts recording. The OSD shows `REC`,
  `XAVC S HD 24p 50`, slot 2 and 2h53m left. The counter reaches `0:05` after
  about 45 s of wall time. In AVCHD 60i (run `run17J0`) it stayed at `0:00`.
- Stopping clears the OSD to the green background, as in run `run17J0`.
- The card then holds `PRIVATE/M4ROOT/CLIP/C0001.MP4`, 541,277 bytes. Its
  first 0xc1 bytes are zero, and it has no `ftyp`, `moov` or `mdat` box, so the
  container was never finalized. At 0xc1 the file holds SMPTE universal labels
  (`06 0e 2b 34`). Five seconds at 50 Mbit/s would be about 31 MB, so most of
  the video essence is missing. The emulator's encoder path is a high-level
  model (`MOVIE_CODEC_HLE=1`).

[C] SGC0 (151 calls of `DrvSgc0Start` → `0x63ce9128`):

| Calls | When | `H`, `V` | Block `+0x0a` | Block `+0x30` | `0xfc0a1120` |
| --- | --- | --- | --- | --- | --- |
| 1 | boot | 420, 2860 | `07` | `01` | `0x01a30b2b` |
| 2 | boot, and once after the card was admitted and formatted | 420, 2860 | `05` | `03` | `0x01a30b2b` |
| 147 | P live view with the card | 455, 2640 | `03` | `05` | `0x01c60a4f` |
| **1** | **MOVIE pressed, XAVC S HD 24p** | **455, 3300** | **`03`** | **`07`** | **`0x01c60ce3`** |

- The 24p write is `0x01c60ce3 = ((455 − 1) << 16) | (3300 − 1)`. This is the
  mode-19 timing H455/V3300 (47.952 Hz), from the stock image with no patch.
  The setters write `0x00800ce3` and then `0x01c60ce3`, after a read-back of
  `0x00800080`, as in the mode-18 calls.
- No further call follows the stop of the recording.
- The 24p block and the mode-18 live-view block differ in only two places in the
  first 0x48 bytes: `+0x30` (`05` → `07`) and `+0x3c` (2640 → 3300). `+0x0a` is
  `03` in both, so `+0x0a` does not tell mode 18 from mode 19. `+0x18` (V
  multiplier) is 1 in every call.
- After the format, live view did not program the mode-18 word again before
  MOVIE. The register held the mode-0 word from the format until the 24p write.

[S] Where the block comes from:
- `0x638e4814` copies 0x144 bytes from its argument into `0x64326dc4`
  (`blx` memcpy with `r0 = 0x64326dc4`, `r2 = 0x144`). It also stores `u16
  [block+0x18]` in a nearby global.
- The layout matches the output of `0x63ced432`, which fills `+0x00..+0x2f`,
  `+0x30..+0xa7` (0x78 bytes), `+0xa8`, `+0xdc`, `+0xf0` and `+0xfc` from six
  per-mode tables behind `[this+0x270]` vtable `+0x14..+0x2c`. The block's
  `+0x0a` byte comes from the first table (`+0x14`). `+0x30`, `+0x38` (H) and
  `+0x3c` (V) come from the second (`+0x18`).
- The image never holds `0x64326dc4` as an absolute literal. Code reaches it
  through `ldr rX, [pc, #i]` + `add rX, pc` pairs. All ten such references to
  the block start lie in `0x638e4818..0x638e4f46`, the module around the
  `DrvSgc0Start` callers (`0x638e4c6e`, `0x638e4c9c`, `0x638e4e66`). The
  surrounding globals (`0x64326d00..0x64326f40`) have 90 such references, all
  in `0x638e347e..0x638e5470`.

[I] Result: on this emulator, choosing a 24p movie setting and pressing MOVIE
programs DrvSGC0 with the mode-19 HMAX/VMAX record (`0x63e21120`). This is the
camlog line `DrvSgc0Start … H455,V3300` upstream quotes for open gate. With
the `run17D`/`run17I1`/`run17J1` benches, every link from the record to the
register is now observed: record, `rt_t18` (boot), capture-parameter block,
`0x637a4738`, `0x63ce9128`, `0xfc0a1120`. Whether the real IMX sensor's own
VMAX is set from this block over the serial link is still open. No serial-link
writer was identified in this session.

### Readers of the block and a patched mode 19 (2026-12-04, runs `run18B`/`run18C`)

Setup:
- Both runs use APFS clones of the card formatted in `run18A`, so no format
  prompt appears. The steps are those of `run18A`: Slot 2, 24p 50M, MOVIE for
  about 40 s, then stop. The counter reached `0:04` in both runs.
- Probes as in `run18A`, plus a physical read/write watch on the whole block
  copy (`PA 0x04326dc4..0x04326f08`).
- `run18C` also watches SyncSeq (`0xfc080000..0xfc080100`) and runs with
  `AVCAM_MODE_VMAX=19=4064` (receipt `mode-vmax.json`: `0x63e21124`
  3300 → 4064).
- `run18B` is the stock image.

[C] Patched mode 19 (`run18C`): the MOVIE press makes one `DrvSgc0Start` call with
`H = 455`, `V = 4064`. The register is written `0x01c60fdf` =
`((455 − 1) << 16) | (4064 − 1)`. A data patch of the mode-19 record therefore
reaches the SGC0 register for the 24p setting, as it did for modes 0 and 18.

[C] Every PC that reads block `+0x38` (H) or `+0x3c` (V), with the same set in
both runs (counts from `run18C`):

| PC | Function | Reads | Values seen |
| --- | --- | --- | --- |
| `0x637a4758`/`0x637a475a` | `0x637a4738`, the SGC0 path | 3 | 420/2860 ×2, 455/4064 |
| `0x635c9d3c`/`0x635c9d3e`, `0x635c9ec0` | `0x635c9ce8`, called from `0x637a4750` | 3 | the same three calls |
| `0x63cd2e54`/`0x63cd2e5e` | `0x63cd2e1a` → `0x63780038` | about 7,300 | 455/2640, 420/2860, 455/4064 |
| `0x63ced5ae`/`0x63ced5b0` | `0x63ced432` (the block filler) | about 4,300 | 455/2640 |

- No other PC reads H or V from the block during these runs.
- In live view, `0x63ced432` writes the block itself (its output pointer is
  `0x64326dc4`; the `+0x30` copy goes through memcpy at `0x63ad2a8c`). It then
  passes `V`, `H` to the helper at `0x63cec28c`.
- In both runs, as after the format in `run18A`, live view filled the block
  with mode-18 timing about 4,300 times but did not call `DrvSgc0Start`. The
  SGC0 register kept the boot word until MOVIE.

[S] `0x635c9ce8(block, cfg)`:
- If `u8 [block+0x40]` is 0, it forms `H × V`. Otherwise it forms
  `(H × [+0x41] + sxtb([+0x40]) × [+0x42]) × f(V)`.
- It multiplies by `u16 [block+0x18]` when that is non-zero.
- It compares the product with a limit computed in floating point from `cfg`.
- It writes the product, or 0 if the product is not below the limit, through
  `0x63ce83aa` to SyncSeq `0xfc080038` (`0xfc000000 + 0x80000 + 0x38`).
- At `0x635c9ec0` it multiplies three `cfg` words by `H`, clamps each to at
  least 0x11, and passes them to further SyncSeq setters.

[C] SyncSeq writes (`run18C`):
- `0xfc080038` is written 0 in all three calls (both boot calls and the patched
  24p call). The limit test failed each time, so the frame length in clocks is
  not stored there on this emulator.
- The MOVIE call also writes `0xfc08006c = 0x954c` (38,220 = 455 × 84),
  `0xfc080084 = 0xfc08009c = 0x11` (the clamp), `0xfc0800f4 = 0x152f20`, and
  zeros to a dozen other SyncSeq words.

[I] On this emulator the sensor timing reaches hardware through one path: the
block feeds `0x637a4738`, which writes SGC0 `0xfc0a1120` and SyncSeq event
times in units of `H`. No reader of the block's H/V looks like a serial-link
writer. If the IMX VMAX is sent over a serial link, its writer takes the value
from somewhere else:
- the per-mode tables behind `0x63ced432`;
- the helpers it calls (`0x63cec28c`, vtable `+0xec`);
- the periodic calculator `0x63780038`.

The patched-record runs show that what this emulator programs follows the
record.

### Sensor serial link (P2S channel 1) with stock and patched mode 19 (2026-12-04, runs `run18D`/`run18E`)

[S] The emulator models the sensor register writer as P2S ("parallel to
serial"), channel 1 at `0xFC088000`. The payload is one byte per word at
`+0x340 + 4 * i`, in packets `0x81, len, chip, reg_hi, reg_lo, data[len − 3]`.
Chip `0x81` is the image sensor. With `mode2-kick`, a transfer starts on a
rising bit 0 of `+0xE08` while `+0xE00` mode is 2. This follows the QEMU model
(`hw/misc/cxd90014_p2s.c`). Bit meanings beyond that are the model's.

Setup:
- Same 24p steps as `run18B`/`run18C` on fresh clones of the formatted card.
- `P2S_TRACE=1`, and a physical watch on P2S channel 1 (`0xFC088000..0xFC089000`),
  channel 0 (`0xF3C00000..0xF3C01000`) and SGC0.
- `run18D` is stock. `run18E` runs with `AVCAM_MODE_VMAX=19=4064`.
- The transfers were rebuilt from the watched writes and decoded into a
  sensor register bank, then compared over the MOVIE-to-STOP interval
  (about 40 s, counter `0:04` in both runs).

[C] Link activity:
- All sensor traffic goes over channel 1, written from PC `0x637b0456`: 2,478
  transfers in `run18D` and 2,379 in `run18E`. Channel 0 gets no payload.
- During recording the firmware re-sends the bank in three transfers
  (registers `0x0000..0x0444`, `0x044d..0x07d2`, `0x07da..0x07dc`), 114 times in
  `run18D`.
- Live view to 24p recording changes 132 sensor registers (stock run).
- SGC0 gets `0x01c60ce3` in `run18D` and `0x01c60fdf` in `run18E`.

[C] Stock against patched VMAX, recording interval:
- No sensor register holds VMAX, as a 16-bit value in either byte order, or
  VMAX − 1 or VMAX / 2 (3300, 3299 or 1650 stock; 4064, 4063 or 2032 patched).
- Only eight registers take a different set of values. The steady values
  (more than 110 of about 120 writes) are:

| Register (u16 LE) | Live view, both runs | 24p stock (V3300) | 24p patched (V4064) |
| --- | --- | --- | --- |
| `0x0005`/`0x0006` | 4 | 7 | 771 |
| `0x000b`/`0x000c` | 4 | 7 | 771 |
| `0x0007`, `0x000d` | 3 | 1 | 1 |

- `771 − 7 = 764 = 4064 − 3300`, so the two words move one for one with the
  VMAX change.
- The other differences (`0x0009`, `0x000f`, `0x05e2`, and the first frames
  after MOVIE) occur in a few writes only.
- Live view, which runs mode 18 and is not patched in either run, sends
  identical values in both runs.

[I] On this emulator the frame length reaches the sensor only indirectly:
- The sensor is never sent VMAX itself. That fits a sensor running as a timing
  slave, with SGC0 (`0xfc0a1120`) generating the frame (XVS) and line (XHS)
  timing.
- The sensor is sent two shutter-type words (`0x0005`, `0x000b`), counted in
  lines from the end of the frame. They grow by exactly the added VMAX, so the
  exposure time stays the same while the frame gets longer.
- A taller-window or lower-rate mode therefore needs the record's VMAX (for
  SGC0) and these shutter words to agree. The firmware derives the shutter
  words from the same mode data, as the patch shows.
- Whether the real IMX is configured this way rests on the QEMU P2S model and
  on the fact that the emulated sensor never answers. The register names are
  not established.

### Where the shutter words come from (2026-12-04, runs `run18F`-`run18Q`)

[S] Static disassembly of the 4.04 `av-cam.bin` gives the packet path for the
sensor register writes:
- `0x637b40b0` writes one register `(drv, reg, val, chip = 0x81)`. It goes
  through `0x63ceceb4`, which builds the packet: `0x63cece4c` starts it,
  `0x63cece3a` adds a byte and `0x63cecd0a` closes it with the length. The
  packet is staged at `0x641feb0c` (0x100 bytes).
- `0x637b02d0` sends the staged bytes. `0x637b0408` copies them into the P2S
  payload and `0x637b043c`/`0x637b0456` start the transfer.
- Register lists are sent through `0x63cecf00` (a list of entry pointers) and
  `0x63cecf46` (an array of entries plus a count). An entry is 4 bytes:
  `{u16 reg, u8 value, pad}`. The entries are scattered across `0x6474xxxx`.

[C] Runs `run18F`-`run18I` (24p steps as before; `run18I` with
`AVCAM_MODE_VMAX=19=4064`) probed `0x637b0408`, `0x637b02d0`, `0x63cecf00` and
`0x63cecf46`, and watched the staging buffer and four list entries:
- The entry value bytes for registers `0x0005`, `0x0006`, `0x000b` and `0x000c`
  are at `0x6474594e`, `0x64745cce`, `0x64745bd2` and `0x647459ea`.
- `0x637b3dee` writes the low byte of `0x0005` and `0x637b3dfe` the low six bits
  of `0x0006`. `0x637b2a8e` and `0x637b2a9e` do the same for `0x000b`/`0x000c`.
- In the patched recording both bytes become `0x03`, so the value is
  `0x0303` = 771, as on the link.

[S] The two writers and their callers:
- `0x637b3dee` is in the method `0x637b3d30`, and `0x637b2a8e` in `0x637b29b4`.
  Both are reached only through the sensor-driver method table at
  `0x646bb138`: `0x637b3d30` is slot `+0x2c`, `0x637b29b4` is the next slot,
  and the timing-block filler `0x63ced433` sits two slots before.
- `0x637b3d30(drv, p)` takes the 14-bit value from the low half of `u32 p[0]`,
  unless a global override byte (`+0x31` of a driver object) is not `0xff`.
  The low byte goes to `0x0005`, bits 8-13 to `0x0006`. `u16 p[4]` and
  `u16 p[6]` feed two more register pairs the same way.
- Thin wrappers dispatch to those methods: `0x637b2554` through slot `+0x2c`,
  and `0x637b257c` through slot `+0x30`. The `run18J` probes return into them
  (`lr` `0x637b2571` and `0x637b2599`).
- `0x6391127e` calls `0x637b2554` with `p = obj + 0x6c4`. A direct-branch scan
  finds no caller of `0x637b257c`.

[C] `run18J` (patched mode 19, VMAX 4064) probed the entries of `0x637b3d30`
and `0x637b29b4` and dumped `p[0..0x20]`:

| Phase | `0x637b3d30` `p` (u32, u16) | `0x637b29b4` `p` (u16, u16) |
| --- | --- | --- |
| Live view, steady | 4, 3 | 3, 4 |
| 24p recording, steady (about 90 calls) | 771, 1 | 1, 771 |

- The first recording frames pass 0x334 (820) and 0x2ca (714) before 771.
- So the value arrives already computed in the caller's struct.

[C] The static caller `0x6391127e` is not the live path. `run18K0` (stock 24p)
probed `0x63bcf8fc`, the routine that fills `obj + 0x6c4` at `0x63911238`, and
`0x63bbec64`, which it calls. Neither ran once during boot, live view or
recording.

[C] `run18L` (patched mode 19) probed the entries of the two wrappers and
watched `0x6462a970..0x6462a990`, the struct passed for `0x000b`:
- Live view and recording reach both wrappers through tail calls:
  - `0x637b2554` from the call at `0x6393c8a6` (return address `0x6393c8ab`),
    via `0x638e41b0`;
  - `0x637b257c` from the call at `0x6394f914` (return address `0x6394f919`),
    via `0x638e41e0`.
- The structs carry the same values as in `run18J` (4 in live view, 771 in
  recording).
- The `0x000b` struct at `0x6462a97e` is written only by the ARM copy routine
  around `0x63ad2b1c`/`0x63ad2c18` (a `memcpy`).

[S] Static disassembly of the `0x0005` caller:
- Before the call at `0x6393c8a6`, the function copies 20 bytes from the
  pointer at `[r6 + 0x28]` into its stack struct (`sp + 0x20`), at
  `0x6393c798`-`0x6393c7ac`.
- It then only adjusts a few fields (`+0x04`, `+0x06`, `+0x08`, `+0x09`) on
  some flag paths.
- So the shutter value arrives in a parameter block from further upstream.
  Where it is computed has not been found.

[C] `run18M` and `run18N` (patched mode 19) followed the parameter block one
step further up:
- At `0x6393c798`, `r6` is a static descriptor, `0x64356128` in BSS. It is
  returned by `0x6394d76c` from the byte at `[obj + 0xe94]`.
- `[r6 + 0x28]` points to `0x640e45a8` in all 988 calls (`run18M`).
- In `run18N` the block at `0x640e45a8..0x640e45bc` was written only by
  `0x63ba9aa4`/`0x63ba9aae`. That is about 26,000 writes in live view and 850
  in recording, with the same values the driver receives (4 in live view; 771
  in recording, after 0x334 and 0x2ca).

[S] `0x63ba9a84` is one more copy:
- It copies 20 bytes from `r1 + 0x114` into the block whose address arrives on
  the stack, then 12 bytes from `r1 + 0x128` to the block's `+0x14`.
- Its only direct caller is `0x63bd6210`, which passes `r1 = [sp + 0x1c]` (the
  caller's `r7`) and the block pointer in `r11`.
- A scan for conditional stores to `+0x114` finds nothing related. The code
  that computes the value is still not located.

[C] `run18P` and `run18Q` (patched mode 19) went two copies further:
- `0x63ba9a84` receives `r1 = 0x645feb94`, a static object in BSS reached
  through the pointer table at `0x6475a710`, in every call. Its `+0x114` block
  carries the same values (4 in live view; 0x334, then 771 in recording).
- That block is written only by `0x63dbd39c`/`0x63dbd3a0`. `run18Q` hit the
  trace's event limit before MOVIE, so its writers were seen in live view
  only.
- A first attempt (`run18O`) was stopped during boot once the object address
  had been found statically.

[S] Both writers copy:
- `0x63dbd38a(obj)` copies the 20-byte entry `obj + 4 + 20 * obj[0]` to
  `obj + 0x114`. The object holds a ring of 20-byte entries indexed by its
  first byte.
- `run18Q` shows the ring written by `0x63b98594`
  (`0x63b9869e`/`0x63b98716`/`0x63b9872a`/`0x63b98732`). That function copies
  four 20-byte entries from its second argument at `+0x2c` to `obj + 0x8c`,
  and from there to `obj + 4`, together with 12-byte companions. It reads like
  a four-frame queue handed over from further upstream.
- So the value passes through at least five copies:
  `arg + 0x2c` → `obj + 0x8c` → `obj + 4` (ring) → `obj + 0x114` →
  `0x640e45a8` → stack → driver.
- The computation is still not located.

[I] Reading of the numbers, without the code:
- The stock frame gives `3300 − 7 = 3293` and the patched frame
  `4064 − 771 = 3293`. The line time is the same in both. This fits a
  start-of-exposure line counted back from the end of the frame: frame lines
  minus an unchanged exposure of 3293 lines. In the dark bars scene the
  exposure sits near the slowest 24p speed.
  The next section replaces this reading: the units are line pairs, and the
  exposure in lines is not unchanged.
- `AVCAM_MODE_VMAX=19=4064` patches only the VMAX field of the mode-19 entry in
  the mode table (`0x63e20f58 + n * 0x18`). The word follows it one for one, so
  whatever computes it takes the frame length from that table entry, directly
  or through a copy. This is a causal link (patch → value), not a located
  read.

[C] Live view to 24p, the 132 changed registers (`run18D` stock against
`run18E` patched, same interval):
- Only `0x0005`/`0x0006` and `0x000b`/`0x000c` take different recording values
  in the two runs. All other changes are the same with VMAX 3300 and 4064, so
  they follow the mode, not the frame length.
- By address band:

| Band | Changed | Pattern |
| --- | --- | --- |
| `0x0001`-`0x000d` | 6 | Mode bytes (`0x0001` 0x0a → 0x1d, `0x0003` 0x13 → 0x12; first written here as decimal with a `0x` prefix, corrected after `run21B`), shutter words and `0x0007`/`0x000d` (3 → 1) |
| `0x0012`-`0x0094` | 29 | Four equal u16 at `0x003d`/`0x003f`/`0x0047`/`0x0049` (0x0efc → 0x0f54, 3836 → 3924); a timing group at `0x0081`-`0x008a` that repeats at `0x0571`-`0x0578`; 8 registers cleared to 0 |
| `0x0240`, `0x0244` | 2 | Cleared to 0 |
| `0x0429`-`0x05d8` | 63 | Mostly small increases (+2 to +28) in repeated pairs, a few decreases, and the repeat of the `0x0081` group; reads as timing-pulse positions |
| `0x0716`-`0x079f` | 32 | 0 in live view, non-zero in recording; a block that only recording turns on |

[I] Readout window: none of the changed or unchanged registers holds an
obvious size (6000, 4000, 3840, 2160, 1920 or 1080 as a u16), apart from one
3840 at `0x0046` under a 13-bit mask, which is taken to be a coincidence. The
3836 → 3924 group is the best candidate for a row-related setting, but its
meaning is not established. (Later shown to be the analog gain, see
"Registers `0x003d`-`0x004a`: analog gain" below.) On this emulator, with a sensor that never
answers, the window cannot be read from the register values.

### The shutter computation (2026-12-04, runs `run18R`-`run18Y2`)

All runs below are patched (`AVCAM_MODE_VMAX=19=4064`, `SD_UHS_U3=1`) and
record 24p with the same steps as `run18J`. Each uses an APFS clone of the
`run18A` card, hash-checked before it is attached. `run18Y` hung at boot with
an empty trace (the host most likely slept) and gave no data. `run18Y2` repeats
it under `caffeinate`.

[C] Going upstream from the queue to the computation:
- `run18U`/`run18V`: the queue entry is written by `0x63b8b248` (r0 = the static
  object `0x645fbd88`). In recording its multiply branch is not taken
  (`obj + 0x28` = 0). The function only copies `obj + 0x134`, which already
  holds 771 (4 in live view), into the entry at `0x63b8b312`. `obj + 0x18` holds
  2032 in recording and 1430 in live view.
- `run18W`, a write watch on `obj + 0x134` (`0x645fbebc`): the only
  non-boot writer is `0x63b8a286`, with the values 4, 771, 820, 574, 1347 and
  others. That line is in `0x63b89ff4`, called once from `0x63bd5eae`. It copies
  `[r8 + 0x360]`, where r8 is the fourth argument.
- [S] At `0x63bd5eae` the fourth argument is `G + 0x2e0`. `G` is loaded
  through the GOT at `0x64758d9c` and holds `0x645f8084`, so the source word is
  `0x645f86c4`. The same block of GOT loads gives `r10 = 0x645fbd88`, the
  object above.
- `run18X`, a write watch on `0x645f86c4`: the writer is `0x63b8c0e4`
  (`0x63b8c0dc` on the clamped path), inside `0x63b8c060`.

[S] `0x63b8c060(r0 = T, r1 = d, r2 = frames out, r3 = shutter out)`. With
`[global + 0x2c]` = 0 (the only path that fits every recorded call,
see "Shutter inputs" below):

```text
frames = (int)T / (int)[d + 0x24]           ; signed divide, truncates; stored to *r2
r      = T - frames * [d + 0x24]            ; time left inside the frame (mod 2^32)
off    = [d] - [d + 8]                      ; 0x63b8c0b8 calls max(off, 0), unsigned: off unchanged
lines  = (r > off) ? (r - off) / [d + 4] : 0 ; unsigned divide, truncates
*r3    = (u16[d + 0x10] - u16[d + 0x14] < lines) ? u16[d + 0x14]
                                             : u16[d + 0x10] - lines
```

With `[global + 0x2c]` ≠ 0 the frame period is `[d + 4] * u16[d + 0x18]` and
`frames` drops by one when `T` is an exact multiple. A first version of this
section showed that branch as the recording path; it is not taken in any run.

[C] `run18Y2`, probes at the entry (`0x63b8c060`) and after the line count
(`0x63b8c0ce`). The descriptor `d` is `0x645f80c0` or `0x645f82c0` (`[d + 0xc]`
differs between them):

| State | `T` | `[d]` | `[d + 4]` | `[d + 8]` | `u16 +0x10` | `u16 +0x14` | `u16 +0x18` | `[d + 0x24]` | lines | Result |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Live view | 17,074,218 | 9,984 | 2,987 | 128 | 1,427 | 3 | 1,430 | 4,270,934 | 1,423 | 1427 − 1423 = **4** |
| 24p REC, patched | 10,659,423 | 4,502 | 3,236 | 128 | 2,031 | 2 | 2,032 | 6,574,649 | 1,260 | 2031 − 1260 = **771** |

- Both results match the words sent on the sensor link (`run18E`).
- `u16[d + 0x18]` is VMAX / 2 (2032 = 4064 / 2) and `u16[d + 0x10]` is
  VMAX / 2 − 1, the same fields as the per-mode descriptor `0x635ca230` builds
  (`0x641ff0c4` for mode 19). So the frame length that reaches the computation
  is the mode-table VMAX, halved. The firmware counts in line pairs.
- `[d + 0x24]` is the frame period. `[d + 4]` is the line-pair time
  (`6,574,649 / 2032 = 3235.6`), rounded.

[I] Units and the stock value (superseded: the tick is 1/256 MHz, see
"Shutter inputs" below; the frame rates here are half the real ones):
- The tick appears to be 1/128 MHz:
  - live view: `128e6 / 4,270,934` = 29.97 fps;
  - patched 24p: `128e6 / 6,574,649` = 19.47 fps, which is
    `23.976 × 3300 / 4064`.
- So the patched mode really does lengthen the frame. Under that unit, `T` in
  recording is 83.3 ms, longer than one frame: one whole frame goes to `frames`
  and the rest to `lines`.
- Stock VMAX 3300, assuming the same `T` and line time:
  - frame period `3236 × 1650 = 5,339,400`;
  - `lines = (10,659,423 − 5,339,400 − 4,374) / 3236 = 1642`;
  - shutter `1649 − 1642 = 7`, the stock word of `run18D`.
- This is why the word follows VMAX one for one: when VMAX grows, `+0x10` grows
  by ΔVMAX / 2, and the time left in the frame shrinks by the same number of
  line pairs. The "3293 lines" reading above is a coincidence of these two
  halves.
- How `g` and the division round is not settled. The live-view row needs
  rounding up (1422.9 → 1423), the recording row needs truncation
  (1260.6 → 1260). (Settled in "Shutter inputs": both truncate; the
  live-view mismatch came from using the wrong frame-period branch.)

[C] So the path from the mode table to the sensor word is:

```text
mode table VMAX
  → per-mode descriptor (VMAX/2, VMAX/2 − 1, frame period)
  → d (0x645f80c0)
  → 0x63b8c060 (shutter = VMAX/2 − 1 − lines)
  → 0x645f86c4
  → obj + 0x134 (0x63b8a286)
  → queue (0x63b8b248)
  → five copies
  → registers 0x0005/0x000b
```

Who fills `d` and who supplies `T`: see "Shutter inputs" below.

### Shutter inputs (2026-12-04, runs `run19B`-`run19E`, stock)

`run19B`-`run19E` are stock runs (no `AVCAM_MODE_VMAX`), on APFS clones of
the `run18A` card, recording XAVC S HD 24p for 20 s with the `run18J` steps.

#### Rounding and the tick

[S] Helpers called by `0x63b8c060`:
- `0x63dba378` (frames) returns 0 for a zero divisor, otherwise calls
  `0x635e01b8`, a signed divide (sign from `eor r0, r1`, truncation toward 0);
- `0x63d42f12` (the `0x63b8c0b8` call) is `r1 >= r0 ? r1 : r0` with an
  unsigned compare; with `r1 = 0` it returns `[d] - [d + 8]` unchanged;
- `0x63dbc966` (lines) returns 0 for a zero divisor, otherwise calls
  `0x635dff40`, an unsigned divide (truncates).

[C] A replay of the formula from the entry-probe registers and descriptor:
- on the `run18Y2` trace, all 149,680 calls with a non-zero descriptor give the
  line count read at `0x63b8c0ce`. That includes the live-view row
  (`(4,261,416 − 9,856) / 2,987` = 1423.3 → 1423), which needs no rounding up
  once the period is `[d + 0x24]`;
- calls with `T` ≥ 2^31 (`0xffffffff`, 2,728,812,500, ...) only match with the
  signed first division: `frames` comes out ≤ 0 and `lines` is huge. The final
  clamp then stores `u16[d + 0x14]` (2 or 3). These calls come from caller
  `0x63b8c14c`, not from the queue path.

[S] The time unit is 1/256 MHz, not 1/128 MHz as assumed above. All three
callers of `0x63b8c060` (`0x63b8c19c`, `0x63b8d59e`, `0x63b8dd90`) get `T` from
`0x63b63bdc(code, 0x1000, 0x0f424000)`:

```text
code <= 0xc00 : T = 0xffffffff
otherwise     : T = 256,000,000 * 2^((0x1000 - code) / 256)   ; table for the fraction, shift for the integer part
```

`0x0f424000` = 256,000,000 is one second, and `code` is a log2 time with 256
steps per stop (`0x1000` = 1 s). In these units:
- live-view descriptor: `256e6 / 4,270,934` = 59.94 Hz with 1430 line pairs
  (2860 lines, mode 0's VMAX);
- stock 24p descriptor: `256e6 / 5,338,667` = 47.952 Hz with 1650 line pairs
  (VMAX 3300), mode 19's SGC0 rate;
- patched 24p (`run18Y2`): `256e6 / 6,574,649` = 38.94 Hz = 47.952 × 3300 / 4064.

[I] So the sensor runs mode 19 at twice the 24p rate. The recording `T` of
10,659,423 is 41.6 ms, about two sensor frames (1/24 s).

#### The stock shutter word

[C] `run19B`, entry probe on `0x63b8c060` (stock, recording):

| `T` | `[d]` | `[d + 4]` | `[d + 8]` | `u16 +0x10` | `u16 +0x14` | `u16 +0x18` | `[d + 0x24]` | frames | lines | Result |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 10,659,423 | 4,502 | 3,236 | 128 | 1,649 | 2 | 1,650 | 5,338,667 | 1 | 1,642 | 1649 − 1642 = **7** |

This is the stock word of `run18D`, and the prediction made above from the
patched run. The camera showed `1/25` in P mode during recording; the exposure
code was `0x1496` (`2^(−1174/256)` s = 1/24.02 s).

#### Who fills the descriptor `d`

[C] Write watches on `d` (`run19B`), on its source in `S` (`run19C`), and on
that source's source (`run19E`), recording stock 24p. Every hop is a plain
copy of the 0x34-byte block; the values do not change on the way:

```text
rt_t18[19] 0x641ff0c4          built at boot by 0x635ca230 (0x635ca29e..0x635ca420, +0x0c/+0x30/+0x32 fixed by 0x635ca0b0..0x635ca0e2)
  → 0x640e15cc                 0x63ced4f2/0x63ced4f6 (ldm/stm), in the SGC0 block filler 0x63ced432;
                               pointer from the virtual call [[r4 + 0x270]] + 0x1c
  → S + 0x678 (0x645fa4f4)     0x63b9e39e/0x63b9e3a2, source [[0x64356128 + 8]] + 0x208 = 0x640e15cc;
                               S is also refreshed whole by memcpy(S, 0x645fd28c, 0xc85) at 0x63b9de64
  → d = G + 0x3c (0x645f80c0)  0x63b8bb06/0x63b8bb0a in 0x63b8ba68 (called from 0x63bd5e6c and 0x63bd4074)
```

- [S] In `0x63bd5e38`, `S` (`0x645f9e7c`) comes from the GOT slot
  `0x6475437c` and `G` (`0x645f8084`) from `0x64758d9c`.
- The second descriptor `G + 0x23c` (`0x645f82c0`) takes the same path:
  `0x63ced55c` writes `0x640e1620` from the virtual call `+ 0x28`,
  `0x63b9e3f8` copies `+ 0x25c` to `S + 0x8b0`, and `0x63b8bcea` copies that
  to `G + 0x23c` (only when the byte at `+ 0xca` of a global is 1). It differs
  from the first only in `+ 0x0c` (`0x4bd6` against `0x30f9d` in recording)
  and in the last word. Which table the `+ 0x28` call reads is not traced.
- In recording, only `0x63ced4f2`..`0x63ced50c` read the `rt_t18[19]`
  entry (four times per mode switch). So `u16[d + 0x10]` = 1649 =
  VMAX / 2 − 1 is the mode-table VMAX as `0x635ca230` converts it at boot.
  [I] The `run18Y2` patch most likely reached the shutter word along this
  path (the patched run was not watched hop by hop).

#### Where `T` comes from

[S] The three callers of `0x63b8c060` read a u16 exposure code and convert
it with `0x63b63bdc` (above). `0x63b8d556` reads it from `G + 0x3dc`
(`0x645f8460`, one code per field, four fields). If `u16[G]` = `0x319` and
the code equals `u16[G + 0xdc]`, `[G + 0xd8]` replaces `T`.

[C] Writers of `G + 0x3d8..0x3eb` and of the records behind them
(`run19B`-`run19E`):
- `G + 0x3d8` (20 bytes, codes at `+ 4`) is written by `memcpy` from
  `0x63b8b794` (returns `0x63b8b7f5`/`0x63b8b7ff`, called from `0x63b8d3c6`).
  `0x63b8b794` picks one 20-byte record by a selector byte: `r1`, `r1 + 0x14`,
  `r1 + 0x28` or `r2`. In all calls `r1 = G + 0x380` (`0x645f8404`) and
  `r2 = G + 0x3bc` (`0x645f8440`). The selector was 3 in most calls.
- The records at `G + 0x380..0x3cf` are written by `0x63dbd520` (four u16
  exposure codes at `+ 4`) and `0x63dbd52a` (four u16 at `+ 0xc`: `0x1000`,
  `0x0f00`, `0x0fff`, `0x0800`, ... ; meaning not checked). The values come
  from locals filled by the call at `0x63dbd50c`. `0x63b8c21a` writes other
  fields of the same records; `0x63bb246a..0x63bb24dc` set them up at boot
  (code `0x15e8`).

[C] The code moves on its own in live view, with no key pressed:
`0x15e8` (1/60 s) at boot, then `0x1a00`, `0x16a5` (1/100), `0x150f` (1/33),
`0x14e8` (1/30), `0x14c2`, `0x13ed`, and it settles at `0x13e8` (1/15 s). In
recording it is `0x1496` (1/24 s). The emulated sensor gives a dark frame and
the camera is in P mode. [I] So `T` is the auto-exposure output, not a menu
shutter speed. With a dark scene the AE settles at the slowest time the mode
allows: 1/15 s in live view, and about one 24p frame (two sensor frames) in
recording. The AE stage that fills the locals at `0x63dbd50c` is not traced.

### Registers `0x003d`-`0x004a`: analog gain (2026-12-04, run `run20A`, stock)

The four equal u16 at `0x003d`/`0x003f`/`0x0047`/`0x0049` were the first
readout-window candidate. They are the analog gain.

[C] Over time in `run18D` (stock), the u16 at `0x003d` follows the
auto-exposure in live view: 0, 11, 2064, 3480, 2113, 2735, 3071, 3752, then
3836 until the end of live view. In recording it is 3924 (3967 or 0 in some
frames, alternating by field like the shutter words).

[S] Writers. The register entries are 4-byte records `{u16 register, u8 value,
u8}` reached through the GOT (`0x003d` at `0x64745b9c`, slot `0x6475cdd8`).
The only code that loads the slots of `0x003d`-`0x0040` is in
`0x637b3a2c` (driver table `0x646bb138` + 0x34). For `0x0047`-`0x004a` it is
`0x637b2fb0` (table + 0x38). Both compute the value with `0x637b4b80`:

```text
g     = min(max(code, lo), hi)        ; lo = u16 rt_t18[mode] + 0x1c (+ 2 per field), hi = + 0x20 (0x1000)
gain  = 2^((0x1000 - g) / 256)        ; table 0x63e4eb8c for the fraction
value = 0xfff - round(0xfff / gain)   ; constants 0xfff, 0xfff at 0x63e4e8b0
```

[C] `run20A`, probes on `0x637b3a2c` and `0x637b4b80`, recording stock 24p:

| State | `code` | `lo` | Gain | Register value |
| --- | --- | --- | --- | --- |
| Live view, settled | `0x0c04` | `0x0c04` | 23.99 dB | 3836 |
| Live view, converging | `0x0efd` | `0x0c04` | 6.09 dB | 2064 |
| 24p recording | `0x0b6a` | `0x0a06` | 27.61 dB | 3924 |
| 24p recording | `0x0b00` | `0x0a06` | 30.1 dB | 3967 |

- The formula gives the `run18D` register values exactly.
- The code reaches `0x637b3a2c` in `param + 2`, from the caller
  `0x637b25bc`; `param + 1` is a frame counter.
- `rt_t18[mode] + 0x1c` caps the analog gain per mode: `0x0c04`
  (24 dB) in the live-view descriptor, `0x0a06` (36 dB) for mode 19.
  `+ 0x1e` is `0x1000` (0 dB) in both, and the fields that use it get 0.
- [I] The code is not the u16 at `+ 0xc` of the AE records (those ran
  `0x0d44`, `0x0c8a`, `0x0bff`, ... down to `0x0800` while the method got
  `0x0d44`, `0x0ef4`, `0x0e69`, ... `0x0c04`). An intermediate stage splits or
  limits the AE gain; it is not traced.

[I] So none of the 132 changed registers is an explicit window. The ones
that change with the mode and not with VMAX are mode bytes (`0x0001`
0x0a → 0x1d, `0x0003` 0x13 → 0x12), the gain cap, a timing group
(`0x0081`-`0x008a`, `0x0571`-`0x0578`), the `0x0429`-`0x05d8` pulse positions
and the `0x0716`-`0x079f` block. The most likely reading is that the sensor
takes its readout window from an internal mode table selected by `0x0001`.
The emulated sensor never answers, so this cannot be checked here.

[S] Only 130 sensor registers have their own GOT-reached entry; the
`0x0429`-`0x05d8` and `0x0716`-`0x079f` blocks have almost none: only scattered registers
(`0x041f`, `0x0424`, `0x04d1`-`0x04f0`, `0x05a2`-`0x05f8`, `0x0771`,
`0x078c`, `0x07a1`, `0x07ba`-`0x07dc`), loaded by code in
`0x637b3000`-`0x637b4500`. The live-view burst for `0x0505`
(`36 00 20 00 03 36 00 03 36 03 ...`) is not in `av-cam.bin` as bytes, as
`{u16 register, value}` records of 3 to 8 bytes, or as a column with a stride
of 2 to 129 bytes. (Superseded: the burst is not stored as one record. Each register's value
comes from its own entry, either a per-mode table column or the entry's
static default; see "The per-mode register table" below.)

### The per-mode register table (2026-12-04, runs `run21A`/`run21B`, stock)

Runs `run21A` (probes on the list senders) and `run21B` (the same probes, plus
a `vmem` watch on the entry array `0x64745800`-`0x64745e00`, 215 147 writes).
Both use the stock setup: cold boot, SD, Slot 2, XAVC S HD 24p, record,
stop.

[S] How the sensor bank is sent:
- `0x63cecf00(drv, x, list)` walks a null-terminated list of entry pointers.
  For each entry `{u16 reg, u8 value, u8}` it calls `0x637b40b0`, a wrapper
  around the packet builder `0x63ceceb4`. Nothing is skipped: there is no
  dirty flag, so every list entry is sent each time.
- The list `0x646f18b0` (lr `0x637b45fd`, 1055 sends in `run21A`) holds 336
  entries: two pointers to `0x6460bb5c`/`0x6460bb58`, then 334 registers from
  `0x0001` to `0x07dc`. These include the whole `0x0429`-`0x05d8` and
  `0x0716`-`0x079f` ranges.
- The "bursts" of the sensor link are this list. The packet builder merges
  consecutive register numbers into one packet.

[S] The per-mode table:
- `0x637b280c(drv, idx)` is method `+ 0xf4` of the driver vtable
  `0x646bb138`. It reads `col = u32[0x63e20220 + idx * 8]`.
- It then walks the table `0x646f0320`: 229 rows of 0x18 bytes,
  `{u32 &entry.value, u8 value[20]}`, ending with a null pointer. For each row
  it stores `value[col]` into the entry (`0x637b2826: strb`).
- If `[drv + 0x244]` ≠ 0 it walks a second table at `0x641fecd0` (RAM). In
  `run21B` it was never taken: no write came from the second loop.
- Its 229 rows cover 228 of the list's registers, including every
  `0x0429`-`0x05d8` and `0x0716`-`0x079f` register that changes with the mode.
- The mode-set method `0x637b418c` (vtable `+ 0x20`):
  - takes `mode = [param]`, with 1 ≤ mode ≤ 0xca, and stores it at `[drv + 0x10c]`;
  - stores `param[4]` at `[drv + 0x244]` (cleared when it is above 1);
  - looks the mode up in the 0x2f-word table `0x63e20978` through
    `0x63cecfe6`, stores the index at `[drv + 0x118]`, and calls `+ 0xf4`
    with it.

Mode → column (from `0x63e20978` and `0x63e20220`):

| Column | Driver modes |
| --- | --- |
| 0 | 0x0b, 0x37, 0x50, 0xac, 0xaf, 0xb0, 0xb3, 0xc6, 0xc9 |
| 1 / 2 / 3 / 4 | 0x68, 0x4e / 0x35, 0x38, 0x51 / 0x69, 0x4f / 0x0f |
| 5 / 6 | 0x44 / 0x45 |
| 7 | 0x03, 0x55 |
| 8 | 0xa8 |
| 9 / 10 | 0x31, 0x57 / 0xa9 |
| 11 | 0x01, 0x08, 0x0a, 0x12, 0x66 |
| 12 | 0x30, 0x36, 0x3f, 0x58, 0x67 |
| 13 / 14 / 15 / 16 | 0x2f / 0x1f, 0x89 / 0x13 / 0x4c, 0x4d |
| 17 | 0x05, 0x07, 0x46 |
| 18 | 0x32, 0x33, 0x59 |

[S] `run21B`, writes from `0x637b2826`:
- 725 passes. Each writes all 228 values and equals one table column byte for
  byte.
- Column 11: 15 passes at boot. Column 7: 646 passes in live view before
  MOVIE and 5 after it. Column 17: 27 passes during recording and 32 after
  STOP.
- No code changes the table values at run time.

[I] So live view runs as driver mode 0x03 or 0x55, and XAVC S HD 24p as 0x05,
0x07 or 0x46. The mode number itself was not captured.

[C] Rebuilding the `run18D` sensor bank. Model: for each register in the list
`0x646f18b0`, the table column if the register has a row, otherwise the
entry's static default in `av-cam.bin`.
- Against the P2S bank decoded from `run18D` (355 registers on channel `0x81`;
  21 are not in the list), the model matches 312 of the 334 list registers in
  live view (column 7) and 312 in recording (column 17).
- This includes every register of both blocks except `0x05a6`/`0x05a8`, and
  the `0x0505` burst (`0x36 00 20 00 03 36`).
- The 22 that differ are exactly the registers that `run21B` shows with their
  own writers after the table pass:
  - the shutter words `0x0005`-`0x000d`;
  - the analog gain `0x003d`-`0x004a`;
  - `0x005c`/`0x005d` (`0x637b32bc`/`0x637b32ca`);
  - `0x041f`/`0x0424` (`0x637b3bc6`/`0x637b30c4`);
  - `0x05a6`/`0x05a8`/`0x05e1`/`0x05e2`/`0x05f7`/`0x05f8` (`0x637b3204`-`0x637b3242`, `0x637b3090`, `0x637b3b92`).

[S] Per-mode content (column 7 → 17) of the blocks:
- `0x0001` (mode byte): 0x0a → 0x1d.
- `0x0003`: 0x13 → 0x12.
- `0x0012`: 0x1a → 0x16.
- `0x0429`-`0x05d8`: small per-mode steps (for example `0x0505` 0x36 → 0x3f,
  `0x042d` 0x72 → 0x7e).
- `0x0716`-`0x079f`: all zero in column 7. Columns 6, 17 and 18 (and most
  of 0-4 and 13-16) fill them. `0x0728`/`0x0729` and `0x072a`/`0x072b` read
  as two u16: 0x0173/0x0239 in column 17 and 0x0257/0x01ed in column 6.

[I] None of these values is a recognisable window size, either as a byte or
as a little-endian u16 (6000, 4000, 3840, 2160, 1920, 1080 or halves). So the
bulk blocks are per-mode timing settings; the readout window is still taken
to be selected inside the sensor by `0x0001`. The u16 pairs at
`0x0728`-`0x072b` are the only candidates left in the blocks for a size or
offset in some unit (for example lines/2 or 8-pixel steps), but nothing here
supports that.
(Revised in "Camera mode → driver mode → table column": the pair is a
vertical start and count in line pairs, with a step.)

### Camera mode → driver mode → table column (2026-12-04, runs `run22A`-`run22D`, stock)

Four stock boots, one movie setting each (the emulated UI stops responding
after the first STOP, so each setting needs its own boot). Cold boot, SD
in Slot 2, then the setting, MOVIE, 10 s, STOP. Probes:
- `0x637b418c` (mode-set method, 8 bytes at `r1`);
- `0x637b280c` (table writer, `r1` = index);
- `0x63ced4f2` (`r12` = `&rt_t18[n]`, the descriptor copy, so
  `n = (r12 − 0x641fece8) / 0x34`);
- `0x637a4738` (SGC0 block).

[S] The driver mode list `0x63e20978` (47 words) and the timing source
table `0x63e20f58` (47 × 0x18, the source of `rt_t18`) are parallel arrays
with the same index. The sensor driver constructor `0x637b2dc0` passes
both to the same init call `0x637b4a2c`, with the count `0x2f`. The other
tables it passes are `0x63e1fef8`, `0x63e4e79c`, `0x63e20398`, `0x63e21840`,
`0x63e20f58 + 0x468` (= `0x63e213c0`, the next 47 × 0x18 table),
`0x63e22724`, `0x63e4e7a4` and `0x63e20a34`. `tabs22.py` (local) prints
index, driver mode, column and the `rt_t18` source row side by side. Rows
with equal H/V share a column: for example indices 30-32 (H1120/V4500) all
use column 0.

[C] Observed (each line is the first new value after the mode change; all
probes agree):

| Camera setting | Run | `rt_t18` n | `[r1]` at `0x637b418c` | Index at `0x637b280c` | Column | SGC0 H/V | SGC0 block `+0x30` |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Boot (before live view) | all | 0 | 0x01 | 0 | 11 | 420/2860 | 0x01 |
| Photo live view (P) | all | 5 | 0x03 | 5 | 7 | 420/2860 | 0x03 |
| XAVC S HD 60p 50M, REC | `run22A` | 18 | 0x05 | 18 | 17 | 455/2640 | 0x05 |
| XAVC S HD 24p 50M, REC | `run18A`, `run21B` | 19 | (0x07) | (19) | 17 | 455/3300 | 0x07 |
| XAVC S HD 120p 100M, REC | `run22C` | 20 | 0x46 | 20 | 17 | 455/1320 | 0x46 |
| XAVC S 4K 30p 100M, REC | `run22D` | 26 | 0x13 | 26 | 15 | 440/2730 | 0x13 |
| XAVC S 4K 24p 60M, REC | `run22B` | 28 | 0x1f | 28 | 14 | 525/2860 | 0x1f |

In brackets: the HD 24p row was not probed at `0x637b418c` in these runs. Its
values are the table entries for n = 19, and they agree with the column 17
that `run21B` measured.

- [C] In every case the index the driver stores at `[drv + 0x118]` equals the
  `rt_t18` index that SGC0 uses. There is no translation table: both sides
  index the same 47-entry set.
- [C] The SGC0 block byte `+0x30` (listed as open in "Next boundary") is the
  driver mode number (0x01, 0x03, 0x05, 0x07, 0x13, 0x1f, 0x46).
- [S] Before the first real mode, `0x637b418c` is called about 4 360 times
  with mode 0x11. That number is not in `0x63e20978`, so no table pass
  follows. After that the method is still called once per frame, but it
  reaches `+ 0xf4` only when the mode changes (`tc` lr is always
  `0x637b41e5`).
- [C] After STOP the driver stays in the recording mode (no return to n = 5
  before the UI stops responding). This agrees with `run21B` (column 17 after
  STOP).
- [I] All XAVC S HD rates seen (24p, 60p, 120p) share one sensor column (17).
  They differ only in the SGC0 VMAX (3300, 2640, 1320). 4K 24p and 4K 30p have
  their own columns (14 and 15).

#### The `0x0728`-`0x072b` pairs are a vertical window

[S] Table values for the columns that fill the `0x0716`-`0x079f` block.
`A` = u16 at `0x0728`, `B` = u16 at `0x072a` (little-endian), `k` = byte
`0x0717` / 2.

| Column | Driver modes | `A` | `B` | `0x0717` | `k` | `A + B·k` | `2·B·k` (rows) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 0, 1, 4 | stills (H1120/H637/H1300) | 59 | 2021 | 2 | 1 | 2080 | 4042 |
| 2, 3 | 0x35/0x38/0x51, 0x69/0x4f | 605 | 1475 | 2 | 1 | 2080 | 2950 |
| 6 | 0x45 | 599 | 493 | 6 | 3 | 2078 | 2958 |
| 14 | 0x1f (4K 24p), 0x89 | 373 | 1706 | 2 | 1 | 2079 | 3412 |
| 15 | 0x13 (4K 30p) | 665 | 1415 | 2 | 1 | 2080 | 2830 |
| 16 | 0x4c, 0x4d | 983 | 1097 | 2 | 1 | 2080 | 2194 |
| 17 | 0x05/0x07/0x46 (HD) | 371 | 569 | 6 | 3 | 2078 | 3414 |
| 18 | 0x32, 0x33, 0x59 | 977 | 550 | 4 | 2 | 2077 | 2200 |

- [C] `A + B·k` is 2077-2080 in all eleven columns that use the block. A
  scan of every u16 pair in the table (`pairs22.py`, local) finds no other
  pair with this property.
- [I] Reading: `A` is a start position and `B` a count, both in line pairs.
  `k` is the vertical step (1 = every pair, 2 or 3 = skipping), and the window
  ends at pair ~2080 in all modes. Under this reading:
  - stills read 4042 rows, which fits the sensor's ~4024 active rows plus
    margins;
  - 4K 24p reads 3412 rows, which fits a full-width 16:9 window
    (6048 · 9/16 = 3402);
  - XAVC S HD reads the same 3412-row span (1707 pairs) with a step of 3;
  - 4K 30p reads 2830 rows, which fits the same 16:9 window with a ~1.2×
    crop (3412 / 1.2 = 2843). The ~1.2× crop for 4K 30p on this body is
    outside knowledge, not something read from the firmware.
- [I] So the vertical readout window does scale with the setting (4K vs HD
  vs 4K 30p), and it is set by the table, not only by the mode byte `0x0001`.
  This replaces the earlier reading ("none of these values is a recognisable
  window size"): the sizes are in line pairs, and they become recognisable
  only once multiplied by `k`. No horizontal size has been found in the
  table yet. Column 7 (photo live view) leaves the block at zero, which
  suggests the block is only used by modes that set it.
- [S] Other block registers follow the same step: `0x072c` equals `0x0717`,
  and `0x071e`/`0x0734` are 1/3/5 and `0x0792` is 0x10/0x30/0x22 in the
  k = 1/3/2 columns.

### Horizontal window: front-end records per mode (2026-12-05, runs `run23A`-`run23C`, stock)

Question: where is the horizontal readout width set (6000 px stills vs the
16:9 movie windows)? Two places were checked: the per-mode sensor table
`0x646f0320` and the front-end (FE) window records `0x63e0a318 + n * 0x540`
of section 1.

#### The sensor table carries no horizontal size

[S] Columns 14 (4K 24p) and 15 (4K 30p, the ~1.2× crop) differ in only
six registers outside the vertical block `0x0716`-`0x079f`:

| Register | Col 14 (4K 24p) | Col 15 (4K 30p) | Col 17 (HD) | Col 7 (photo LV) |
| --- | --- | --- | --- | --- |
| `0x0001` (mode byte) | 0x16 | 0x18 | 0x1d | 0x0a |
| `0x0012` | 0x17 | 0x13 | 0x16 | 0x1a |
| `0x002c` | 4 | 8 | 4 | 0 |
| `0x002e` | 17 | 13 | 17 | 21 |
| `0x023c` | 0x30 | 0x6d | 0x6d | 0x6d |
| `0x0728`-`0x072b` (vertical window) | 373 / 1706 | 665 / 1415 | 371 / 569 | 0 / 0 |

- [C] The whole `0x0429`-`0x05d8` block is identical in columns 14 and 15
  (and in columns 5-12). So that block cannot hold the 4K 30p crop. Read as
  u16 (little-endian), at /8 or /16, or with the `0x0717` step, none of its
  values gives 3840, 6000, 6048 or a 1.2 ratio between the two 4K columns
  (`diff23.py`, local). Its three value groups follow the line-period
  families instead: columns 0/2/13 (H960/H1120), 1/3/4/16/17/18 (H455-H1300)
  and 5-12/14/15 (H420/H440/H525).
- [C] `0x002c + 0x002e` = 21 in every column except 13 (both 0). The pair is
  a start and a count with a fixed end, like `0x0728`/`0x072a`:
  0/21 (stills, photo LV), 6/15 (columns 2, 3, 6, 9, 10, 12), 4/17 (4K 24p,
  HD), 8/13 (4K 30p), 10/11 (columns 16, 18).
- [I] The count tracks the vertical window, not a horizontal one: columns
  with 4042, ~2950, ~3412, 2830 and ~2200 rows get 21, 15, 17, 13 and 11. A
  horizontal reading fails, because 4K 24p reads the full sensor width but
  gets 17 of 21. Best reading: a coarse vertical block window (about 200 rows
  per unit), on top of the fine window `0x0728`/`0x072a`.
- [I] So the only sensor-side difference between 4K 24p and 4K 30p that is
  not vertical is `0x0001` (mode byte), `0x0012` and `0x023c`. If the sensor
  crops horizontally in 4K 30p, it does so inside the mode byte, not through
  a width register in the table.

#### The FE window record follows the camera setting

Runs `run23A` (XAVC S 4K 24p 60M), `run23B` (XAVC S 4K 30p 100M) and
`run23C` (XAVC S HD 60p 50M), each one stock boot with one recording. Same flow as `run22A`-`run22D`. Probes as
`run22A` plus a `vmem` watch (reads) on the 30 FE records
`0x63e0a318`-`0x63e14098`, and a `mem` watch on the imager/DFE pages
`0xfc0b0000`-`0xfc0bf000`. Local tools: `run23a.sh`, `seg23.py` (timeline
of record reads and driver modes), `fe23.py`.

[C] Which record is read, by driver mode (each record is read again every
frame while the mode is active; readers `0x63ccca4c` (descriptor copy),
`0x63cc9892`-`0x63cc98ac`, `0x63ad2a88`/`0x63ad2a90`):

| State | Driver mode | Column | FE records read | Record 0 descriptor `read` / `out` |
| --- | --- | --- | --- | --- |
| Boot | 0x01 | 11 | 9 | 2016×578 / 2000×570 |
| Photo live view | 0x03 | 7 | 17 | 2016×808 / 2000×798 |
| XAVC S 4K 24p, REC | 0x1f | 14 | 10 and 26 (alternating) | 3168×3426 / 3156×3376 and 3200×3426 / 3164×3376 |
| XAVC S 4K 30p, REC | 0x13 | 15 | 2 and 20 (alternating) | 2720×2852 / 2714×2820 and 2752×2852 / 2746×2820 |
| XAVC S HD 60p, REC (`run23C`) | 0x05 | 17 | 12 | 2016×1146 / 2000×1124 |

- [C] The switch to the new record happens a few hundred trace lines before
  the mode-set call (`0x637b418c`) and the new SGC0 value. The record reads
  are part of the same mode change.
- [C] The imager/DFE pages `0xfc0b1000`-`0xfc0be000` are written once at
  boot by `0x63cec172` (bit-pattern tables) and never again. No FE width or
  height value (3168, 3200, 3426, 2720, 2016, 808 and so on) is written to
  any `0xfc......` page watched in `run23A`. The records feed software
  structures (`0x63ccca4c` copies each u16 into a u32 slot). The hardware
  block that finally gets the window is not in the watched pages.
- [I] Vertical agreement: the FE `read_h` of the movie records matches the
  sensor's vertical window plus a margin: 4K 24p 3426 vs 3412 rows, 4K 30p
  2852 vs 2830 rows. Photo live view (column 7, no vertical window)
  reads 808 ≈ 4042 / 5 lines, boot reads 578 ≈ 4042 / 7.
- [I] Horizontal: live view, boot and XAVC S HD all read 2016 = 6048 / 3
  columns, which fits a 1/3 horizontal skip of the full 6048-pixel row. HD
  reads 1146 lines, the 4K 24p span (3412 rows) at the vertical step 3 of
  column 17, so HD is a 1/3 × 1/3 skip of the same 16:9 window. The 4K records read
  3168/3200 (4K 24p) and 2720/2752 (4K 30p). Between the two 4K settings the
  read width shrinks 1.165× (out width 1.163×) and the read height 1.201×.
  So the 4K 30p horizontal crop is visible in the FE record, not in the
  sensor table. 3168 is not a plain fraction of 6048 (6048 / 3168 = 1.91),
  so the horizontal unit of the 4K records is still open (2:1 binning plus a
  margin is one possibility).
- [I] Consequence for an open-gate 3:2 movie: the horizontal size is set on
  the FE side (record per mode). A 3:2 movie window would need both a taller
  sensor window (`0x0728`/`0x072a`, `0x002c`/`0x002e`, VMAX) and an FE record
  with stills-like geometry (record 4: 6048×4064 → 6000×4000) on the movie
  path. Section 1 already notes that no movie record has that geometry.

### Who picks the driver mode, and AVCHD / HD 30p (2026-12-05, runs `run23C`-`run23E`, stock)

Runs: `run23C` (XAVC S HD 60p 50M), `run23D` (AVCHD 60i 17M FH) and
`run23E` (XAVC S HD 30p 50M), one setting per boot. Same probes as
`run23A`, plus:
- probes on `0x638e41b0`, `0x638e41e0`, `0x6393c8a6` (`r4 + 0x1a0`, 0x20
  bytes) and `0x6394f914` (`r3 + 0xd0`, 0x10 bytes);
- `vmem` watches on the mode words `0x640e1498` and `0x6434986c`
  (`run23D`);
- `vmem` watches on the request blocks `0x64356224` and `0x64356498`
  (0x5c bytes each, `run23E`).

Local scripts: `run23c.sh`, `run23d.sh`, `run23e.sh`.

#### Call chain from the request to the driver

[C] Measured order, from the camera side down to the sensor driver (all
writers and readers below are from the watches; each step carries the
same mode number 0x01 → 0x03 → 0x05 as the run moves from boot to photo
live view to HD recording):

1. `0x63933290(mode, flag, ...)` builds a request block. It stores the mode
   at `0x64356498 + 0` (`0x639332cc`) and the flag byte at `+4`. It is
   called through thin wrappers `0x63933538`, `0x6393358c` and `0x639335bc`.
   `0x63933568` is the same wrapper with the mode fixed at 0x11. That is
   the boot-time dummy (4 072 of 6 559 writes in `run23E`), which the driver
   ignores because 0x11 is not in its list.
2. `0x6394ed60` copies the 0x5c-byte block to `0x64356224` (memcpy) and
   stores word 0 at `S + 0xb00` = `0x640e1498` (`0x6394edb6`), where
   `S` = `0x640e0998`. This is the `[x + 0xd4]` field read at
   `0x6394f55e`/`0x6394f90e`, with `x` = `0x640e13c4`. The same structure
   holds the descriptor copy `0x640e15cc` ("Who fills the descriptor
   `d`").
3. `0x63934620` reads `0x640e1498` and stores it at `+ 0x1b0` of four
   pipeline objects (`0x643496bc`, `0x6434a574`, `0x6434c2e4`,
   `0x6434d19c`) at `0x63934624`.
4. `0x6393c8a6` calls `0x638e41b0(mode = [obj + 0x1b0], param, lock)`.
   `0x638e41b0` writes the mode into the driver parameter block, then
   calls `0x638e414c(3)`. That stage function tail-calls the wrapper
   `0x637b252c`, which calls driver method `+ 0x20` = `0x637b418c`
   (mode-set). The probe on `0x637b252c` sees `lr` = `0x638e41c3` for every
   real mode (0x01, 0x03, 0x05, 0x1f). `lr` = `0x6394f575` appears only for
   the 0x11 dummy (stage 2 of `0x638e414c`).
5. `0x638e41e0` (called from `0x6394f914` with `[x + 0xd4]`) is a second
   entry. It reaches `0x638e414c(3)` too, but its calls were never the ones
   that reached the driver in these runs.

[S] The mode number is chosen above step 1, in the large function around
`0x63933700`-`0x63934000`. It switches on fields of a settings structure
(`+0x1c`, `+0x28`, `+0x48`, `+0x4c`, `+0x58`, `+0x5d`, `+0x60`, `+0x6c`)
and on `[[r4] + 0x544]`/`+0x630`. Every case ends in one of the wrappers of
step 1 with a mode in `r0`. Two cases are plain constants:
- `0x63933ea8`: `mode = ([s + 0x1c] == 3) ? 0x07 : 0x05`, which is
  HD 24p vs HD 60p/30p;
- the 0x11 cases at `0x63933c98`-`0x63933cda`.
Others call helpers (`0x63932e4c`, `0x63932cec`, `0x63937f18`) or pick
values 0x21-0x2e and 0x40-0x43 (`0x63933ae0`-`0x63933d64`). Those values
are not in the driver list `0x63e20978`. They are probably request codes
of another class (S&Q/HFR or stills), not checked.
- [I] So `[s + 0x1c]` is a frame-rate code with 3 = 24p, and HD 30p uses
  the 60p sensor mode. This agrees with the next table.
- `0x63933290` also tests `mode == 0x46` (HD 120p) against a global and
  sets byte `+0x19` of the request (`0x639332b4`-`0x639332be`).

#### AVCHD 60i and HD 30p

[C] Measured (seg23.py):

| Setting | Run | Driver mode | `rt_t18` n | FE record | SGC0 register |
| --- | --- | --- | --- | --- | --- |
| AVCHD 60i 17M (FH), REC | `run23D` | 0x05 | 18 | 12 | `0x01c60a4f` (H455/V2640) |
| XAVC S HD 30p 50M, REC | `run23E` | 0x05 | 18 | 12 | `0x01c60a4f` (H455/V2640) |
| XAVC S HD 60p 50M, REC | `run23C` | 0x05 | 18 | 12 | `0x01c60a4f` (H455/V2640) |

- [C] AVCHD 60i, XAVC S HD 30p and XAVC S HD 60p use the same sensor mode,
  the same column (17) and the same FE window. They differ only after the
  sensor (encoder). AVCHD 60i on mode 18 agrees with `run17J`.
- [I] Of the HD settings measured, only HD 24p (mode 0x07, VMAX 3300) and
  HD 120p (mode 0x46, VMAX 1320) change the sensor timing.

S&Q was not measured. S&Q is a mode-dial position on this body, and the
`sony-a7m3` machine models no mode dial (no key or QMP input in
`run.sh`, the overlay or `rear_panel.py`). In the movie menu, "S&Q
Exposure Mode" is greyed out. Open: a dial input for the emulator, or
reaching the S&Q request codes another way.

### Mode codes, the crop remap and the FE record selector (2026-12-05, static, 4.04)

[S] What the driver accepts. `0x637b418c` takes any code 1-0xca, but looks
it up in the 47 codes of `0x63e20978` (`0x63cecfe6`, 0x2f entries). When the
code is not there the lookup returns 0xff and the method stores it and
returns without calling `+0xf4`: no table column is written and the sensor
keeps its previous bank. So the A7III driver silently ignores every request
code outside its list.

[S] Codes the selector can produce. Every case of `0x639336dc` ends in the
wrapper `0x63933538` (tail at `0x63933eca`) or its siblings with the code in
`r0`. Constant codes: 0x03, 0x05, 0x07, 0x09, 0x0f, 0x11, 0x21, 0x25, 0x26,
0x28, 0x2a-0x2e, 0x47, 0x6a, 0x70. The helper `0x63937f1c` adds 0x47,
0x5b-0x65 and 0x71-0x76 (by `[s + 0x60]` = 2..7, `[s + 0x6c]` and
`[s + 0x1c]` = 3). Only 0x03, 0x05, 0x07 and 0x0f are in the A7III list.
[I] The rest are request codes for other sensor drivers of the same
platform build. The 4K codes 0x13 and 0x1f do not appear as constants here;
they come from another path (not traced).

[S] Crop remap. `0x63933290` calls `0x63d42290(code)` before storing the
code when its first stack argument is non-zero (`0x639332c0`). That argument
is the selector's `[sp + 0x4c]`, which the only caller (`0x639379fc`) sets
to `[[obj + 8] + 0x568] != 0`. `0x63d42290` is a pure code-to-code map
(local `remap24.py`):

| Code | → | Code | Columns | Driver timing (H/V) |
| --- | --- | --- | --- | --- |
| 0x01 | → | 0x30 | 11 → 12 | H420/V2860 → H525/V2288 |
| 0x03 (photo LV) | → | 0x31 | 7 → 9 | H420/V2860 → H525/V2288 |
| 0x05 (HD 60p/30p) | → | 0x32 | 17 → 18 | H455/V2640 (same) |
| 0x07 (HD 24p) | → | 0x33 | 17 → 18 | H455/V3300 (same) |
| 0x46 (HD 120p) | → | 0x59 | 17 → 18 | H455/V1320 (same) |
| 0x13 (4K 30p) | → | 0x4c | 15 → 16 | H440/V2730 → H455/V2640 |
| 0x1f (4K 24p) | → | 0x4d | 14 → 16 | H525/V2860 → H455/V3300 |

Other pairs: 0x08 → 0x58, 0x0a → 0x36, 0x0b → 0x35, 0x10 → 0x34,
0x12 → 0x3f, 0x37 → 0x38, 0x39 → 0x3a, 0x44 → 0x45, 0x47 → 0x5a,
0x54 → 0x56, 0x55 → 0x57, 0x89 → 0x4c, 0xa8 → 0xa9, and 0x5b-0x5f,
0x71-0x73 → 0x92-0x99.

[S] The vertical window of the remapped columns is about 1.5 times
smaller and centred lower on the sensor (same end row ≈ 2080):

| Column | `0x0728` start | `0x072a` count | `0x0717` step | Rows ≈ | `0x002c`/`0x002e` |
| --- | --- | --- | --- | --- | --- |
| 14 (4K 24p) | 373 | 1706 | 2 | 3412 | 4 / 17 |
| 15 (4K 30p) | 665 | 1415 | 2 | 2830 | 8 / 13 |
| 16 (remapped 4K) | 983 | 1097 | 2 | 2194 | 10 / 11 |
| 17 (HD) | 371 | 569 | 6 | 3414 | 4 / 17 |
| 18 (remapped HD) | 977 | 550 | 4 | 2200 | 10 / 11 |

[I] 3412 / 2194 = 1.56 and 3414 / 2200 = 1.55, close to the 1.5 crop of
APS-C / Super 35. So the remap is very likely the "APS-C/Super 35mm"
setting, with `[settings + 0x568]` its flag. Confirmed in QEMU (`run24A`,
below).

[S] FE record selector. `0x637872c4(req)` returns the front-end window
record `0x63e0a318 + n * 0x540` for `req[0]` = driver code and
`req[2]` (`+8`) = a sub-index. Most codes accept one sub-index (0 or 1);
the movie codes take 10 or 25, which picks one of two records (local
`fesel24.py`, a small interpreter over the disassembly):

| Code | Sub 10 | Sub 25 | Read (w × h) → out |
| --- | --- | --- | --- |
| 0x1f, 0x89 (4K 24p) | 10 | 26 | 3168/3200 × 3426 → 3156/3164 × 3376 |
| 0x13 (4K 30p) | 20 | 2 | 2752/2720 × 2852 → 2746/2714 × 2820 |
| 0x4c, 0x4d (remapped 4K) | 16 | 18 | 2176/2208 × 2208 → 2164/2188 × 2160 |
| 0x46 (HD 120p) | 6 | 1 | 1248 × 1146 → 1242/1238 × 1124 |
| 0x59 (remapped HD 120p) | 8 | 13 | 1216 × 1112 → 1208 × 1080 |

With a single sub-index: 0x01/0x08/0x12 → 9, 0x03/0x55 → 17, 0x05/0x07 →
12, 0x32/0x33 → 5 (1952 × 1112 → 1920 × 1080), 0x0f → 3, 0x31/0x57/0xa9
→ 25, 0x30/0x3f/0x58 → 21, 0x44 → 28, 0x45 → 11, stills codes 0x0b/0x37/0x50
→ 22, 0xac/0xb0 → 4 (6048 × 4064 → 6000 × 4000).
- [C] This reproduces every record measured in `run23A`-`run23E`: boot 9,
  photo live view 17, HD 12, 4K 24p 10/26, 4K 30p 2/20.
- [I] The remapped 4K records keep the 4K height 2160 at the output. The
  HD 120p records read only 1248 columns (FE units) against 2016 for the
  other HD modes. The meaning of the two sub-indices (10, 25) is open.

#### APS-C / Super 35 in QEMU (run `run24A`, stock)

Setup: `run23a.sh` plus probes on `0x63933290` (request builder, with the
first stack word) and `0x63d42290` (remap), and a `vmem` watch on the mode
word `0x640e1498` (local `run24a.sh`). Card as in `run23A` (clone of
`sd-18x.img`, Slot 2). Menu: XAVC S 4K, 24p 60M, then Camera 1 →
APS-C/Super 35mm → "APS-C S35 Shooting" = Manual and
"APS-C S35 Shoot.: Manual" = On. MOVIE, 12 s of REC, STOP.

[C] Measured:

| State | Request (`0x63933290` r0, flag) | Driver mode | Table column | FE records | SGC0 register |
| --- | --- | --- | --- | --- | --- |
| Photo live view, APS-C off | 0x03, flag 0 | 0x03 | 7 | 17 | `0x01a30b2b` |
| Live view after APS-C on | 0x03, flag 1 → remap | 0x31 | 9 | (not checked) | `0x020c08ef` (H525/V2288) |
| 4K 24p REC, APS-C on | 0x4d, flag 1 (from `0x63933c62`) | 0x4d | 16 | 16 / 18 | `0x01c619c7` (H455/V6600 = 2 × 3300) |

- [C] The flag on the request is 1 once APS-C is on, and the remap runs
  for every request (`0x63d42290` sees 0x03 and 0x4d; 0x4d maps to itself).
- [C] In REC the FE reader alternates between records 16 and 18, as the
  selector table predicts, instead of 10 and 26 for full-frame 4K 24p.
- [C] The 4K request arrives already as 0x4d from the selector path at
  `0x63933c62` (`r0` = the selector's second argument). That argument comes
  from `0x63937a30`, which reads the code from `[[obj + 0xc] + 4]` (or
  `+ 0x18` when bit 7 of `[[obj + 8] + 0x68a]` is set). So the 4K codes
  are prepared in a settings object, not chosen by the selector's
  constants.
- [S] `0x63937a30` ends with an override: if the word at
  `0x6433aa40 + 0x10` is non-zero it replaces the code (`0x63937abc`). The
  structure is zero in the image; its writer was not found (the other
  users of the same GOT slot read bytes `+0x1`..`+0x2b`). Not watched in
  this run.
- [C] The emulator fault 8 s after STOP at `pc 0x639357b0` happens here
  too, as in every 4K run.
- [I] On this body Super 35 4K 24p runs the sensor at H455/V3300 per two
  lines, the same as HD 24p, with the 1.5 crop vertical window (column 16)
  and an FE window that outputs 2160 lines.

### Emulator-only tall window on the 4K 24p mode (2026-12-05, run `run23F`, patched)

Purpose: check whether av-cam's own software accepts a stills-sized (3:2)
window on a movie mode. Only the run-dir copy of `av-cam.bin` is patched
(`run.sh AVCAM_WINDOW_PATCH=tall32`, new tool
`tools/research/avcam_a7m3_window_patch.py`). The emulated sensor and FE do
not check their registers, so this says nothing about the real sensor or
about real pixel throughput.

Preset `tall32` (receipt `window-patch.json`, output SHA-256 `e1c5b72c…`):
- per-mode table column 14 (4K 24p) takes the stills values of column 0:
  `0x0728`/`0x072a` = 59/2021 (was 373/1706) and `0x002c`/`0x002e` = 0/21
  (was 4/17);
- FE records 10 and 26 take the four window descriptors of record 4
  (6048×4064 read, 6000×4000 out; were 3168/3200×3426);
- `rt_t18` mode 28 VMAX 2860 → 3400 (×1.19, for about 4042/3412 more
  rows; about 20.2 fps instead of 23.976).

Run: cold boot, SD in Slot 2, XAVC S 4K 24p 60M, MOVIE 12 s, STOP. Probes
as `run23A`.

[C] Results:
- the driver goes to mode 0x1f as in the stock run, and the SGC0 timing
  register gets `0x020c1a8f` (H 525, 6800 lines = 2 × 3400). Stock
  `run23A` gives `0x020c1657` (5720 lines = 2 × 2860). So SGC0 counts 2 ×
  VMAX lines on this mode;
- the patched FE records 10/26 are read every frame by the same readers as
  in `run23A`;
- the UI enters REC (counter 0:00, as in every stock run of this
  emulator). The log shows no new error between MOVIE and STOP;
- 8 s after STOP, av-cam faults at `pc 0x639357b0` (page domain fault at
  address 0, task `liro-kliro_101`). The same fault, at the same pc, ends
  the stock 4K runs `run22B`, `run23A` and `run23B`. It does not appear in
  the HD/AVCHD runs `run23C`-`run23E`. It is an emulator-side 4K STOP fault,
  not caused by the patch. It is probably what lies behind "the UI stops
  responding after STOP" on 4K.

[I] Reading: on the emulator, av-cam's mode, timing and FE-record path
takes a 6048×4064 window and a longer frame on the 4K 24p mode without any
software check firing before STOP. This is a necessary condition for an
open-gate movie mode, not a sufficient one. Still unchecked:
- the real sensor (column 14 with a stills vertical window, and the
  `0x0001` mode byte 0x16 that may still fix the horizontal readout);
- the real FE, ISP, resizer and encoder buffer sizes (this emulator runs
  the codec as a high-level model with no real pixels);
- the P2S bank actually sent: checked in `run24B`, below.

#### Sensor-link bank with the tall window (run `run24B`, patched)

Same patch (`AVCAM_WINDOW_PATCH=tall32`, output SHA `e1c5b72c…`), plus a
physical watch on P2S ch1 `0xfc088000`-`0xfc089000` with `P2S_TRACE=1`
(local `run24b.sh`; decoded with the session-18 `p2sdec.py`). XAVC S 4K
24p 60M, MOVIE, 12 s of REC, STOP.

[C] Driver mode 0x1f, SGC0 `0x020c1a8f`, FE records 10/26 (patched),
exactly as in `run23F`. Bank sent up to STOP compared with the patched
table column 14 (local `bank24.py`):
- 204 of 229 table registers are sent with the column value; 7 rows were
  not sent in the window;
- the 18 differing registers are the ones with their own run-time writer
  already listed in "Sensor bursts" (shutter `0x0005`-`0x0007`,
  `0x000b`/`0x000c`; gain `0x003d`-`0x004a`; `0x005c`/`0x005d`;
  `0x041f`/`0x0424`; `0x05e2`);
- the patched window reaches the link: `0x0728`/`0x0729` = 59, 0 and
  `0x072a`/`0x072b` = 229, 7 (2021 line pairs), step `0x0717` = 2,
  `0x002c`/`0x002e` = 0 / 21, all as in column 0. `0x0001` stays 0x16
  (column 14).
- In REC the shutter words read `0x0005`/`0x0006` = 0x08b3 and
  `0x000b`/`0x000c` = 0x0222 (not interpreted for this patched VMAX).
- The 4K STOP fault at `0x639357b0` happens again.

[I] So in the emulator the sensor would receive the full stills vertical
window on the 4K 24p mode. Whether the real IMX accepts that window with
mode byte `0x0001` = 0x16 and the 4K horizontal setup is still the open
question; this cannot be answered without hardware.

## 7. Rear LCD refresh: `Display Quality` backup properties (static, 4.04)

> Correction (2026-12-26). [E2600013](../evidence/2600013-a6400-display-quality-and-still-ee.md)
> supersedes the ILCE-6400 key interpretation used in the inference below.
> The ILCE-7M3 preset bytes remain observations. Their roles and the proposed
> rate change need an independent 4.04 consumer trace.

Question: does the ILCE-6400 `RearLcd60fps` finding
([E0740](../evidence/0740-rear-lcd-60fps-high-quality-mod.md)) carry over to
the ILCE-7M3 4.04? Inputs: the 4.04 updater's extracted `nflasha15`
userland (`viewUnified2.so` SHA-256 `f561a1e5…`, `libbackup.so`
`b6420f8f…`) and the 30 factory BK4 presets in
`0110_backup/SYSASTRA-DSLR/TI*/` (CX62200/CX62201 and CH62200/CH62201).
Nothing from these files is stored here.

[S] Facts:
- `libbackup.so` of the ILCE-7M3 4.04 is byte-identical to the ILCE-6400A
  1.01 one listed in E0740 (same SHA-256 `b6420f8f…`). The `Backup_read`
  prologue at `+0x1204` is the same 14 bytes
  (`80b584b002af07f108034ff0ff32`).
- `viewUnified2.so` holds the Display-Quality/EE-rate property group in
  five literal pools (file offsets `0x28cd20`, `0x2a26dc`, `0x397fd0`,
  `0x398290`, `0x46ad88`). Each pool holds `0x01070c8a`, the resolution IDs
  `0x0107147a`-`0x0107147e` and the rate IDs `0x01071486`-`0x0107148a`,
  the same group as on the ILCE-6400. `0x0107154d` (Finder Frame Rate)
  appears twice, and `0x12006054` nine times.
- All 30 factory presets hold the same values (`bk4dq23.py`, local; BK4
  layout as in `tools/research/a6100_picture_profile.py`):

| ID | `0c8a` | `147a` | `147b` | `147c` | `147d` | `147e` | `1486` | `1487` | `1488` | `1489` | `148a` |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Value | 1 | 1 | 0 | 0 | 1 | 1 | 1 | 2 | 1 | 2 | 1 |

- [I] With the E0740 meaning of these IDs, the ILCE-7M3 factory table does
  what the ILCE-6400 does. `0x01071489` = 2 (rear LCD, High → 29.97 fps)
  and `0x0107148a` = 1 (rear LCD, Standard → 59.94 fps). The factory
  default is `0x01070c8a` = 1. So, on this body too, "Display Quality: High"
  halves the rear-LCD live-view rate, and a `Backup_read` override of
  `0x01071489` → 1 (the E0740 method, in RAM only) is the matching lever.
- Not done: the ILCE-7M3 load address of `libbackup.so` and the
  `viewUnified2.so` helper offsets that a `RearLcd60fps` port would need,
  and a check on a camera. The VPH panel timing presets that E0740 found in
  the ILCE-6400 av-cam were not found in the ILCE-7M3 av-cam by a plain
  search for the 858×525 / 864×625 totals (u16 or u32, within 24 bytes).
  Their layout may differ.

## 8. Video output path: IMOLA, YC/RC channels and limits (static, 4.04)

[S] What the 4.04 images contain (string inventory, no code path traced):
- `av-cam.bin` carries the IMOLA codec family, 181 strings
  (`common/imola_common*.cpp`, `enc/imola_enc_ctrl.cpp`,
  `dec/imola_dec_*.cpp`, `ImolaEncStart`, `IMOLA_ENC_*_DONE`). This is the
  encoder that the QEMU movie model replaces on the ILCE-6400
  ([E0802](../evidence/0802-qemu-imola-codec-limits-measurement-layer.md)).
  The ZIMA noise-reduction channel appears too (`Rch_Rcv_Zima_Base`,
  `CasDcvNrDevRchvSpcZima_Base`).
- Resource channels `RC0` (`GetRC(RC0)`, `DistResizeHV_RC(RC0)`,
  `Release_RC(RC0)`) and `YC0`/`YC1` (`arg1 [0:YC0 1:YC1]`,
  `PROC_PIN_STOCER_YC0_DATA`).
- Codec class names shared by the platform: `145_422_8BIT`,
  `220_422_8BIT`, `220_422_10BIT`, `MPEG2_HD422`, `PRO_RES_422*`,
  `XAVC_INTRA`, `XAVC_LONG`, `XAVC_CLASS_100/300`, `XAVC_MXF_L/I`,
  `XAVC_PROXY_AVC/HEVC`. The 10-bit and ProRes names are table entries of a
  shared platform. Their presence does not show that the body uses them.
- `libObj.so` has the media-rate limits as Mbps fields
  (`m_movXavcRecLimit`, `m_movDvRecLimit`, `movMultiRecLimit`, "Rec Media
  Rate Limit"). It has the time counters as notifications
  (`recTimeInContent`, `recTimeInTotal`, `PARAMID_SHS_REC_TIME_SEC/MSEC`).
  `viewUnified2.so` has the setting node `AutoPowerOffTemp` ("Auto Pwr OFF
  Temp.", seen in the Setup2 menu of `run23G`).

[I] Reading:
- Internal 10-bit is architecturally closed on this body
  ([E0824](../evidence/0824-ilce-7m3-10bit-internal-video-is-architectural-8bit-yc-sizer.md):
  the YC producer buffers are sized 8-bit). The IMOLA/RC/YC names alone do
  not show a 10-bit 4:2:2 path like the ILCE-6400 HDMI one. Not checked
  here.
- No 29:59-style constant recording limit was found as a string or a
  named parameter. A search for `1799`, `29:59`, `TimeLimit`, `MaxRecTime`
  and `RecLimit` (time) in `av-cam.bin`, `libObj.so` and `viewUnified2.so`
  found only the Mbps media limits above. The recording stop on this body is
  probably governed by temperature ("Auto Pwr OFF Temp.") and media, not by
  a fixed time. Finding the stop condition needs a code path (for example
  the `recTimeInTotal` producer), not done.

## Next boundary

1. Mode 19 is observed on SGC0, stock (`run18A`) and patched (`run18C`). On
   the sensor link (`run18D`/`run18E`) VMAX itself is never sent; the shutter
   words `0x0005`/`0x000b` move with it. Next:
   - `0x0005`/`0x000b` are computed by `0x63b8c060` as
     `VMAX/2 − 1 − exposure lines`, from a descriptor holding VMAX/2 (see
     "The shutter computation"). The descriptor is `rt_t18[mode]` copied
     four times, and `T` is the AE exposure code converted at 1/256 MHz (see
     "Shutter inputs"). Still open: the AE stage behind `0x63dbd50c`, the
     table behind the second descriptor (`+ 0x28` call), and the
     `[global + 0x2c]` ≠ 0 branch;
   - the readout window is not readable from the 132 changed registers (see
     above). The `0x003d`-`0x004a` group is the analog gain (see "Registers
     `0x003d`-`0x004a`: analog gain"). Byte by byte no size is readable;
     the vertical size is there as line pairs (below). The
     `0x0429`-`0x05d8` and `0x0716`-`0x079f` blocks are columns of the
     per-mode table `0x646f0320` (see "The per-mode register table"); they
     hold a vertical window in line pairs (`0x0728` start, `0x072a`
     count, step `0x0717`/2; see "Camera mode → driver mode → table
     column"). The driver mode index equals the `rt_t18` index (photo live
     view 5, HD 18/19/20, 4K 30p 26, 4K 24p 28). The horizontal size is not
     in the sensor table: it is in the FE window record chosen per mode
     (photo LV 17, HD 12, 4K 24p 10/26, 4K 30p 2/20; see "Horizontal window:
     front-end records per mode"). The camera side picks the mode in the
     selector around `0x63933700`-`0x63934000` and hands it down through the
     request block `0x64356498` (see "Who picks the driver mode"). The
     driver ignores codes outside its 47-code list, the APS-C/Super 35
     setting remaps codes through `0x63d42290` (4K → 0x4c/0x4d, column 16,
     FE records 16/18; confirmed in `run24A`), and `0x637872c4` maps every
     driver code to its FE record (see "Mode codes, the crop remap and the
     FE record selector"). Open: who fills the movie code at
     `[[obj + 0xc] + 4]`, the override word `0x6433aa40 + 0x10`, the meaning
     of the FE sub-indices 10/25, the unit of the 4K record widths, the
     hardware block that receives the record values, S&Q (no mode dial in
     the emulator), and what the remaining `0x0429`-`0x05d8` values do;
   - the emulator-only tall-window run is done (`run23F`, preset `tall32`):
     av-cam takes a 6048×4064 FE window, the stills vertical window and VMAX
     3400 on the 4K 24p mode up to STOP, and the P2S bank carries the patched
     window (`run24B`). Next: the stock 4K STOP fault at `0x639357b0`.
   - Block `+0x30` is the driver mode number (run22A-D); `+0x0a` (07/05/03)
     does not separate modes 18 and 19.
2. The record table index is resolved statically (`0x637872c4`, see "Mode
   codes, the crop remap and the FE record selector"). Next: the caller that
   fills the sub-index (`req + 8`, 10 or 25) and the consumer of the copied
   record.
3. EE frame-rate words: watched in `run23G` (writes on live view, menu and
   REC; the block is copied every frame by `0x63ad2a88`/`0x63ad2a90`).
   Display Quality is disabled in the emulator, so the request stayed 0.
   Next: the caller of that copy, and a way to enable Display Quality in QEMU.
   Rear LCD: the factory presets match the ILCE-6400 (section 7).
4. `-d unimp` run of `sony-a7m3` to confirm the 36 unmodelled pages, then
   behaviour models for the ones on the boot path.
