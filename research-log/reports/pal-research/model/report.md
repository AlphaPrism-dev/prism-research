# PAL-3 — audit of `qemu-a6400/qemu-overlay/**` for NTSC-only assumptions

Build/address note: all guest addresses below are from the current `av-cam` image `dd8f8d0c`
(F-0148/F-0158). The PAL/NTSC traces used for "what the firmware programs" are from
`loop/builds/L0145`/`L0147` (same av-cam) and are named by file. Model line numbers are from the
checkout this task ran in (`qemu-a6400/qemu-overlay/`). No QEMU was run for this report; every
runtime value is quoted from an existing log.

Supporting file: `pal_unimpl.txt` (the 66 distinct (direction, offset) pairs the PAL boot logged as
unmodelled in `loop/scratch/L0144/unimp/qemu-d.log`; offsets are the model's `-d unimp` base
`0xF0000000`, so `0x30a0000` = `0xF30A0000`).

## 0. The one structural fact

**PROVEN (grep):** the overlay contains no TV-system token at all —
`grep -rniE "\bntsc\b|\bpal\b|tv_system|tv system" qemu-a6400/qemu-overlay` returns nothing.
The model cannot branch on the setting. Any PAL divergence therefore comes only from a
hard-coded cadence, geometry, address or register rule that the firmware reads, or from a
register the model does not implement. TV_SYSTEM itself is a per-run byte edit of the guest
`Backup.bin` (Section 8), never a model input.

## 1. Frame/field rates and line/pixel counts

| # | Code line | Fixed value | What PAL programs / expects | Verdict |
|---|---|---|---|---|
| 1 | `hw/misc/cxd90045_cam.c:207` `CAMPIG_FRAME_NS 33366667ULL`, used at `:319-320` (iif tick) and `:547-548` (reset) | 33 366 667 ns = exactly 840×1430 / 36 MHz (F-0148) | PAL Sgc1 geometry is guest-programmed: 960×1500 (40.000 ms) at t≈0.7 s, then 619×2325 (39.977 ms, 25.01 Hz) from t≈2.3 s (`loop/scratch/L0147/check.txt:20-23`; `loop/scratch/L0148/pal/campig.log:524,536`). The Iif VD still ticks every 33.36 ms in PAL (`L0147/check.txt:24`). | NTSC-only constant, **but refuted as the step-32 trigger** by F-0149 (R-0008): re-arming from Sgc1 geometry changed nothing. Do not repeat. |
| 2 | `hw/misc/cxd90014_vph.c:114` `V_US 33367`, used `:136-137` (vtick) and `:484-485` (reset) | 33.367 ms SYSV master V (IRQ 98, V counter +0x98, phase +0x28). Board wires SYSV V into the evsel engine frame: `sony_a6400.c:5113` `ext-vd=true`, `:5116` `late-us2=250`. | PAL guest programs its raster to 25.01 Hz (`L0147/check.txt:20-23`). No log in the repo records the PAL value written to SYSV `+0x3C` (period). The model stores `+0x3C` (`vph.c:456-460`) and never uses it; the source comment (`vph.c:24`) says av-cam writes 64800. In the model the engine frame therefore stays 29.97 Hz while the PAL raster is 25.0 Hz — a 6.6 ms/frame beat that does not exist on NTSC. | **Strongest NTSC-only cadence found.** PAL expectation of SYSV period is *unknown* (no trace); the model also ignores the guest period register. Test E1/E2. |
| 3 | `hw/misc/cxd90014_vph.c:213` and `:483` `NANOSECONDS_PER_SECOND / 60` | Panel/line vsync IRQ 101/102 at 60 Hz, independent of `+0x410` format | PAL is a 50-field/s standard. No repo log records IRQ 101/102 rate under PAL or a guest field-rate register write, so the PAL expectation is *unknown*. E0529 calls the 60 Hz vsync an a5000 value assumed for the a6400 (`docs/evidence/0529-...md:73`). | NTSC-only cadence; test E3. |
| 4 | `hw/misc/cxd90045_cam.c:206` `SGC1_CLOCK_HZ 36000000ULL`; `:286-309` uses guest `+0x220/+0x224` | 36 MHz; lines/hclks from the guest | PAL `619×2325@36 MHz` = 39.977 ms, which matches the logged period (`L0147/check.txt:21-22`; `L0148/pal/campig.log:536`). | **No NTSC assumption**: the raster follows the guest in both systems. 36 MHz is consistent with PAL 25.01 Hz. E0591 lists the 36 MHz clock as a declared assumption, not an NTSC value. |
| 5 | `hw/misc/cxd90014_evsel.c:63` `FRAME_US 33367`, used only when `!ext_vd` (`:183-184`, `:281-282`) | 33.367 ms internal engine frame | Dead on this board because `ext-vd=true` (`sony_a6400.c:5113`); the evsel frame follows SYSV `V_US` instead. | Not independently live; inherits item 2. |
| 6 | `hw/misc/cxd90014_evsel.c:93-96` `ev_counter()` = virtual-ns/1000 | Fixed 1 MHz event counter, ignores `+0xE8` clock-select; comparators `+0x110/+0x114` and the 1/8-frame steps run on it | Guest `+0xE8` value under PAL is *unknown* (no trace). The 1 MHz matches the a5000 value `0x17+1` (`evsel.c:14-19`). | Candidate NTSC-only clock; test E4. |

## 2. Image / Ydet geometry

| # | Code line | Fixed value | What PAL programs | Verdict |
|---|---|---|---|---|
| 7 | `hw/misc/cxd90045_cam.c:208-212` `YDET_STAT_OFF 0x15700`, `YDET_WIN_OFF 0x15848`, 8×5 words | CXD90045 register map | PAL and NTSC log the same window `(14,1600,2,570)` and the same `ydet0=0x0051525c` (`loop/scratch/L0148/pal/campig.log:635`; `loop/scratch/L0147/ntsc*/campig.log`). | **Not TV-system-dependent** in the observed runs. |
| 8 | `hw/misc/cxd90045_cam.c:265-266` `total_w=MAX(x0+w,1628)`, `total_h=MAX(y0+h,574)` | 1628×574 sampling floor; `x0+w=1614`, `y0+h=572` in both logs | Guest window is identical in PAL and NTSC (item 7). The floor only rescales the declared synthetic `LIVEVIEW_SOURCE`; it is not firmware geometry. | Not NTSC-specific, but a fixed model image size. Test: compare `ydet0` PAL vs NTSC (already identical). |
| 9 | `hw/misc/cxd90045_cam.c:78-79` default source `1600×570` | Test-stimulus default (bars/ramp/pgm) | Not a firmware value; declared stimulus (`LIVEVIEW_SOURCE`). | Not an NTSC assumption. |

## 3. Buffers, addresses, sizes

| # | Code line | Fixed value | What PAL programs | Verdict |
|---|---|---|---|---|
| 10 | `hw/misc/cxd90045_cam.c:646-692` AIF liveview plane: `base +0x20`, `lb +0x24`, `skip +0x28`, `lines +0x2C`; reject if `lb>8192`, `lines>4096`, `pitch>16384`, `base<0x04800000`, `base+span>0x40000000` (`:658-667`) | Guest-programmed addresses, generic RAM-range guard | PAL and NTSC use the **same** buffers/sizes: ch+0x380 → PA `0x14e90000`/`0x14fbc000`, `lb=0x400` (1024), `skip=0x80`, `lines=570` (`loop/scratch/L0143b/pal/run.log:101-111` vs `.../ntsc/run.log:100-117`). | **No NTSC assumption**: address and size come from the guest and match PAL. |
| 11 | `hw/misc/cxd90045_cam.c:614` `AIF_DONE_NS 2000000` | 2 ms experimental transfer time, non-frame-sync AIF groups | PAL/NTSC RC0 liveview is frame-sync (`liveview_ch=3`); this constant is on the async groups only. | Not TV-system-specific. |
| 12 | `hw/misc/cxd90014_vph.c:241` ch51 checks (`lb<=8192`, `lines<4096`); `:256-264` ch53; `:319-320` enables from `+0x144`/`+0x140`; bpp from `+0x404`/`+0x414` | Guest-programmed VPH/AIF channel registers | PAL and NTSC log the same OSD ch53 buffers: `0x23a80000`/`0x23b16000`, `lb=0x500` (1280), `lines=480` (`L0143b/pal/run.log:64-67` vs `.../ntsc/run.log:63-66`). ch51 later `0x14e90000`/`0x14fbc000`, `lb=0x400`, `lines=570` in both. | **No NTSC assumption** in buffers/sizes; display layer enable bit differs (`en144` 0x3000233/0x1000233) only by mode timing, not by a hard-coded NTSC value. |
| 13 | `hw/misc/cxd90014_vph.c:343-353`, `:491-496` | HDMI size from `+0x454`; no-signal/default console 640×480 | 640×480 is the QEMU console default only; real composition is resized from `+0x454`. PAL `+0x454` is *unknown* (no trace). | Not a boot-path assumption; test E5 if HDMI/panel sizing is suspected. |
| 14 | `hw/arm/sony_a6400.c:3808,3810` `liveview_ch = 3` for RC0 `0xF3881000`/RC1 `0xF3981000`; AIF map `:3805-3823` | Fixed liveview DMA channel inside the RC groups | PAL also writes channel 3 (`ch+0x380`) and the same buffers (`L0143b/pal/run.log:101`). | Consistent with PAL; not NTSC-specific. |
| 15 | `hw/arm/sony_a6400.c:3868-3871` front-end AIF groups `frame-sync=true` | CamPig frame GPIO drives AIF completion | Driven by Sgc1 frame_done (`cxd90045_cam.c:344,377`), i.e. guest raster geometry, not a fixed period. | Follows the guest in both systems. |

## 4. Interrupt cadence summary (where each IRQ's timing comes from)

- IRQ 35 (Sgc1): guest `+0x220/+0x224` geometry, 36 MHz (`cxd90045_cam.c:286-309`) — TV-independent.
- IRQ 36/37 (CamPig): Sgc1 `frame_done` (`:344`) plus the guest-armed `+0x10` bits (`:430-435,361-365`).
- IRQ 83/84 (evsel): SYSV V via `ext-vd` (`sony_a6400.c:5113`) for group A; group B on the fixed
  1 MHz counter (`evsel.c:93-96`) — the two NTSC-like clocks of items 2 and 6.
- IRQ 98 (SYSV): `V_US 33367` (item 2); IRQ 101/102: `/60` (item 3).
- IRQ 40-50 (AIF): guest-armed channels, completion via `AIF_DONE_NS` or the frame-sync GPIO
  (`cxd90045_cam.c:707-756`), plus the board `irq0-mask=0xF0` (`sony_a6400.c:3805-3823`).

So the only hard-coded NTSC-like cadences in the whole overlay are the SYSV master V
(item 2), the 60 Hz panel/line vsync (item 3) and the 1 MHz evsel counter (item 6).

## 5. Blocks A `0xF30A0000` and B `0xF30B0000`

- **PROVEN (current main):** block A has a 0x20-byte read-back window with RF rows
  `+0x004,+0x008,+0x010..+0x01C` and no rows for `+0x000/+0x00C`
  (`sony_a6400.c:3626-3648`, created `:4882-4884`). `grep -n "0xF30B0000\|f30b0"` finds
  **nothing** in the overlay: block B is not mapped at all, so the catch-all answers 0.
- **PROVEN (PAL log):** PAL runs the block-A sequence on **block B** and additionally touches A
  `+0x000`/`+0x00C`:
  `write +0x30b0004=0x303`/read, `+0x30b0008=0x715`/read, `+0x30b0010..1C`
  read/write-0/read/write-0x100/read, and `write +0x30a000c=0x77FFF`/read,
  `write +0x30a0000=0x303` (`loop/scratch/L0144/unimp/qemu-d.log:1580-1599,1649-1651`;
  summarised in `loop/scratch/L0145/task.md:7-16`).
- **Refuted as the step-32 blocker:** F-0145/R-0007 gave block B block A's rows (and A the two
  extra rows); all 15 PAL-only pairs retired but the boot still ended at index 32 / 0x8A3C /
  bit 2 request 0x032E vs report 0x0326. Do not redo this as a progress change.

## 6. Registers the PAL boot touches that the model does not implement

**PAL-only (new versus the NTSC baseline, per F-0143b/F-0145):**

| PA | Access | Notes |
|---|---|---|
| `0xF30A0000` | write 0x303 | no rule (block A has no `+0x000` row) |
| `0xF30A000C` | write 0x77FFF, read | no rule (block A has no `+0x00C` row) |
| `0xF30B0000` block: `+0x004`, `+0x008`, `+0x010`, `+0x014`, `+0x018`, `+0x01C` | each read + write | block B is entirely unmapped (no `0xF30B0000` window) |

**Common with the NTSC baseline** (all 66 pairs are in `pal_unimpl.txt`; these are the remaining
coverage backlog, not PAL discriminators): `0xF2400000/08/1C/20` SIRCS (some now `WO`),
`0xF2402000/04/08` watchdog, `0xF2401010/14` and `0xF2404010/110/210` I2C/TPU reads,
`0xF0304100..44FC` eMMC0, `0xF020C110/200/2C0/704` DWC3, `0xF2900030`,
`0xF29320C0` (read 238×), `0xF3428000` AudioIp, `0xF6000000` bytes (`0x00`-`0x10`).
`0xF30B1000` itself *is* mapped as an AIF group (`sony_a6400.c:3812`); only `0xF30B0000` is not.

## 7. Backup settings reads

- **PROVEN:** the overlay has **no Backup read path**; grep for `backup`, `010704FD`, `BEBCE`,
  `tv_system` in `qemu-a6400/` returns only comments about GPIO defaults keyed to captured Backup
  IDs (`sony_a6400.c:80-100`). TV_SYSTEM is applied to the per-run `Backup.bin` by the oracle
  instrument (`loop/oracle/instr/qemu-a6400/tools/backup_tv_system.py`,
  `loop/oracle/instr/qemu-a6400/run.sh:142-143`), and the firmware reads unit `0x010704FD`
  itself (F-0143). The model never sees the setting.
- Consequence: the PAL/NTSC difference must be produced by the guest's response to that setting
  and by the model's fixed cadences above, not by a modelled setting read.

## 8. Ranked next experiments (one executable check each)

1. **Trace the guest's SYSV period programming, PAL vs NTSC.** Add a temporary `qemu_log` in
   `sysv_write` (`cxd90014_vph.c:456`) for `+0x3C/+0x98/+0x28` (diagnostic build, not oracle
   scored), run one PAL and one NTSC boot with `TV_SYSTEM=...`, and `grep` the two logs for the
   `+0x3C` value. **Refuted if** PAL and NTSC write the same `+0x3C` (then SYSV period is not a
   PAL discriminator and item 2 is a dead end).
2. **Correlate the av-cam E-cycle bursts (F-0155) with the model's frame IRQs.** Reuse the
   `loop/scratch/L0155/pchit.c` plugin (or the `loop/scratch/L0146` rsp_hitcount method) to count
   IRQ 98/83/35/36/101/102 entries in t=1.5-3.0 s, PAL vs NTSC. **Refuted if** every IRQ cadence
   in that window is identical in both systems (then the divergence is not an interrupt rate).
3. **Declared probe: 50 Hz panel/line vsync.** Build a branch that changes the two
   `NANOSECONDS_PER_SECOND / 60` sites to `/50` and run the PAL request once, logging IRQ 101/102
   rate and the sequencer end state. **Refuted if** the boot still ends at index 32 / 0x8A3C with
   report 0x0326, or if IRQ 101/102 already fires at 50/s in the unmodified PAL run.
4. **Trace the evsel clock select.** Log guest writes to evsel `+0xE8/+0xE4/+0xEC` and Sgc1
   `+0x224` under PAL and NTSC. **Refuted if** both systems write the same `+0xE8` (so the fixed
   1 MHz `ev_counter` is not a PAL discriminator).
5. **Instrument the module-2 report input** `[r0]` of the copy at `0x63DCFFDE` together with the
   ISR that publishes it (F-0158's open check), PAL vs NTSC, and record which of the model's frame
   IRQs immediately precedes a new value. **Refuted if** the input changes with no model-driven
   ISR (98/83/84/35/36/101/102) in either system, i.e. the producer is purely guest-timer driven.
