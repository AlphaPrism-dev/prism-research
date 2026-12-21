# ZV-E10 2.03 Stage 3 Handoff (Upstream DFE / IFMT → IIF0 → CamHead → ISP0_AIF3)

This document consolidates the recent Stage 1 (`CamHead` / `ISP0`) and Stage 2 (`IIF0` + `Ifmt_Pg`) hardware and firmware findings into a single handoff for **Stage 3** research (upstream DFE / IFMT pixel path, intervening corrections, and multi-frame live streaming).

**Scope:** bit-exact replay is required for data-moving and control-path behavior (raw frame movement, padding/insertion, block enables, register programming, buses, windows and latches). Color processing (midtone gain, shading, parity-dependent color response) is approximated for now.

---

## 1. Current End-to-End Pipeline & Verified Boundaries

```text
[Stage 3: Upstream DFE / IFMT]        [Stage 2: IIF0]              [Stage 1: CamHead / HEAD0]      [Stage 0: ISP0_AIF3]
Ifmt_Pg (0xfc0a3300) / Sensor  --->  SGC2 (+0x300) / SGC3 (+0x400) --->  HEAD0 (0xf3000400)    --->  ISP0_AIF3 (0xf3002380) -> DDR
                                     (0xf3120000, MIF 2000/3000)         0xf3000478[0] = W0           4-slot REPEAT ring
                                     Padding/insert: 0468, 046c          TPG/Gain/Scale/Dither        AIC arbiter: 0xf2804114 / 7064
```

### Stage 0 (`ISP0_AIF3`, `0xf3002380`) — Verified
- **Gate ordering:** `0xf3000008 = 0x08` (clock/power W1S) must precede `0xf3000000 = 0x08` (functional W1S); disable via `0xf3000004 = 0x08`, `0xf300000c = 0x08`.
- **DMA & `REPEAT` contract:** `CTRL` (`+0x00`) requires `[2:1] = 1` (`0x02`), `bit 4 = REPEAT_EN` (`0x12 -> 0x13`), `bit 11 = IIB_EN` (`0` DDR, `1` eSRAM `0xff000000` on `AIF4`); `+0x08[31]` (`CLR_FIFO`) is required after an abort/stall; `+0x1c CAP = 0x00001c0b` enforces 8-byte alignment; `+0x50 = 3` + `+0x54..+0x5c` auto-cycles 4 DDR slots without CPU re-arming (`stage0-aif3-verify-01`, `stage1-eof-01`).
- **AIC bus arbiter (`0xf2804114`, `0xf2807064`):** Passive baseline (`stage1-probe-03b`) sits at `0x00000477` (`pri0 = 7`, lowest) while active DDR channels `AIF1` (`0xf2804008`) and `AIF5` (`0xf280411c`) run at `0x40000470` (`pri0 = 0`, highest). Writing `0x40000476` read back `0x40000477`; testing `0x40000470` (`stage1-probe-04`) is patched in `senser_bayer_runner.c` and pending hardware run.

### Stage 1 (`CamHead` / `HEAD0`, `0xf3000400`) — Arithmetic & TPG/Dither Pinned
- **Output gate & geometry:** `0xf3000478[0]` enables W0 (`ISP0_AIF3`). `HEAD0` outputs `2016 × 1134` (`4,572,288 B`, `LOOP0 = 1133`, `042c = 0x01f80489`, `0430 = 0x0001001c`), while downstream `ARC0`/`DEV0` (`082c = 0x01f5046d`, `0c34 = 0x07d70467`) crop to `2016 × 1122` (`4,523,904 B`).
- **Exact Stage 1 pixel arithmetic ([STAGE1_ISP0.md](STAGE1_ISP0.md)):**
  - **TPG + Gain (`0xf3003300..332c`, `0xf3003400..3418`):** `sample = max(0, min(4095, 128 + (((code - 128) * g + 128) >> 8))) << 2`, verified across 18,095,616 samples (`8 × 2016 × 1122`).
  - **Live CamHead processing (`3000..302c` + `3400..3414`):**
    ```python
    scaled = ((P - subtract) * scale + 2048) >> 12
    code = min(4 * ceiling + 3, max(0, scaled + reg3020))
    bias = 64 * D if reg3418 & 1 else 128
    value = 128 + (((code - 128) * gain + bias) >> 8)
    W0 = min(4095, max(0, value)) << 2
    ```
    Matched 29,812,338 scene-independent samples across 29 live captures ([stage1_live.csv](../../research/device/zve10_ram_boot/stage1_live.csv)) and 40,392 edge pairs ([stage1_pairs.csv](../../research/device/zve10_ram_boot/stage1_pairs.csv)).
  - **Correction window boundaries:** Default `[0, 2004)` horizontally (`0438/043c` and `0458/045c` control left/right and top/bottom; vertical correction covers 12 extra rows beyond the 1122-line transfer).
  - **LFSR dither (`reg3418[0]`):** Seeded calibration across `stage1-counter-*` runs ([stage1_timing.csv](../../research/device/zve10_ram_boot/stage1_timing.csv)); offline timing test suite passes (`5 passed, 10 subtests` in `tests/test_stage1_timing.py`).

### Stage 2 (`IIF0`, `0xf3120000`) — Firmware Replay, Padding & Insertion Pinned
See [STAGE2_IIF0.md](STAGE2_IIF0.md) for full details:
- **Firmware dispatch & mode records (`stage2_iif0.py`, `verify_stage2_iif0.py`):**
  - Native start (`0x637767c0`) enables `SGC2` (`0x300`) then `SGC3` (`0x400`); stop (`0x6377684c`) writes `0410` then `0310` (`1 | (object[0xa6] << 8)`); disable (`0x637768fc`) clears `0310`/`0410` then `0300`/`0400`.
  - Stream consumers `0x6377ec90` (15 words to `SGC2`) and `0x6377f1e4` (19 words to `SGC3`) matched all 34 camera readback words across preview route 0 (`b:0 b:0`, `0x63e67dd8`, `0438/043c = 0001001c / 01f80489` → `2016 × 1134`) and route 1 (`b:1 b:0`, `0x63e692d8`, `0438/043c = 0001001c / 01f80259` → `2016 × 574`).
  - Selector `0x6377f690` + builder `0x63d0a214` (copies `0x438` bytes from record `+0x108`) verified across 1,536 selector inputs (30 accepted `(mode, subkey)` pairs).
- **Right-edge padding & mid-row insertion (`0468`, `046c`):**
  - With `0468[0] = 1` and `046c` low field `L` / high field `H`, IIF0 copies `4L` input samples, inserts `4(H - L)` samples by repeating the last Bayer pair (at column `4 * (L - 1) + 2` for `first_output_group = 1`), and resumes input at `4L` truncated to `2016`.
  - Verified **upstream of CamHead's `3000..302c` offsets** (spanning CamHead's column-2004 boundary with zero error) across 15 captures (3,545,520 copied samples + 67,320 fixed-tail samples, [stage2_padding.csv](../../research/device/zve10_ram_boot/stage2_padding.csv)).
  - Clearing `0468[0]` exposes two parity-specific 12-sample fixed rows in columns `2004..2015` (`PREVIEW_TAIL_START = 2004`).
- **Upstream `Ifmt_Pg` (`0xfc0a3300`) full-frame replay:**
  - `Camera::DFECore::Ifmt_Pg` (`0xfc0a3300`, native start `0x63d2422a` modes `0..5`, stop `0x63d2436a`, control `0xf1 | (mode << 20)`, 6 data words at `+8..+28`).
  - Mode 2 constant Bayer tiles and horizontal bars (`(x + 20) % 1028 < width`) matched **42,977,088 samples** across 19 captures (`stage2_patterns.csv`, `verify_stage2_patterns.py`) with zero differences.

---

## 2. Open Boundaries & Stage 3 Objectives

The following hardware behaviors are **unresolved** and form the Stage 3 target list:

1. **Intervening color processing between `Ifmt_Pg` (`0xfc0a3300`) and `IIF0` (`0xf3120000`) — approximate for now:**
   - `stage2-ifmt-cg2-01` (all channels = `128`) and `tag-01` show spatially varying gain (`128/129/130` distribution instead of uniform `128`), indicating an active gain/shading stage sits between `Ifmt_Pg` and `IIF0`.
   - `stage2-ifmt-grid*`, `rows*`, and `pg0` show scene/frame-dependent row dark lines (e.g., every 17 rows through `y=294`, then `305` vs `307`, and `228/479/736/993` vs `228/481/738/995`) even with the IIF0 window untouched; `grid2-01` reverted by EOF.
   - **Status:** endpoints, geometry, padding/insertion and control are bit-exact; the intervening midtone/shading color response is accepted as approximate and does not block the data-moving contract.
2. **Multi-frame live streaming (`>= 8` frames, `0xf312047c bof = 0`):**
   - `stage1-probe-02` Case D proved `IIF3 bof = 1` still fires with `ARC0/CAS0/DEV0/E00` stopped (`0`).
   - Run `stage1-probe-04` (`0xf2804114 = 0x40000470`, `0xf2807064 = 0x40000470`, already patched in `senser_bayer_runner.c`) to verify whether raising `ISP0_AIF3` arbiter priority eliminates `bof = 1` and unlocks continuous 30 fps streaming.
3. **Unresolved timing / routing details from Stage 1 & Stage 2:**
   - Exact cause of the 3-row span delta (`0420` low field differs by `3` between `IIF0` `048a`/`025a` and `CamHead` `048d`/`025d` across all 18 firmware records).
   - Shared clock-edge latch timing (`0314`/`0414` sequential writes gave `0318 = 0418 + 1` in 32/40 trials, equal in 8/40).
   - MIF-to-SGC routing (`0xf3122000`, `0xf3123000`) and the generator/initialization behind the parity-specific 12-sample fixed tail at columns `2004–2015` when `0468[0] = 0`.
   - Independent reset/frame-clock source of the Stage 1 LFSR dither phase (`seed` in `stage1_timing.csv`).

---

## 3. Quick Verification Commands

```powershell
# Offline Stage 1 unit & timing tests (pmca-re root)
.\.venv\Scripts\python.exe -m pytest tests\test_stage1_*.py -q

# Stage 2 IIF0 firmware + padding + pattern verifiers (requires local av-cam.bin & .local/out captures)
$d = "research/device/zve10_ram_boot"
.\.venv\Scripts\python.exe "$d/verify_stage2_iif0.py" .local/dumps/firmware/av-cam.bin --captures .local/out/stage2-iif-route0-02 .local/out/stage2-iif-route1-02
$pad = Import-Csv "$d/stage2_padding.csv" | ForEach-Object { ".local/out/$($_.capture)" }
.\.venv\Scripts\python.exe "$d/verify_stage2_padding.py" @pad
$pat = Import-Csv "$d/stage2_patterns.csv" | ForEach-Object { ".local/out/$($_.capture)" }
.\.venv\Scripts\python.exe "$d/verify_stage2_patterns.py" @pat

# Next hardware probe (AIF3 AIC bus arbiter 0x40000470)
.\.venv\Scripts\python.exe "$d/test_bayer_senser.py" --mode stage1-probe --out .local\bayer_runs\stage1-probe-04
```
