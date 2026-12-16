# E3600016: ZIMA SA5 192-bit PE VLIW Wave 5 ISA Extensions, Scalar FPU/ROTCR, and 11-Container Live Unmodified Replays

- **Date:** 2026-12-13
- **Area:** `vcdcodec` (`#vcdcodec` ZIMA SA5 SABIN containers, shards `C2D` and `C9R`)
- **Status:** Verified offline (`11/11` containers promoted `DECOMPILED -> SPEC_READY`, `27 -> 38/58` containers = `86.21%`, `#vcdcodec` `77.51% -> 79.03%` raw / `88.59% -> 90.11%` curated active)
- **Inputs & Tooling:**
  - Canonical SABIN directory: `firmware/extracted_Update_ILCE6400V200/firmware.tar_unpacked/0700_part_image/dev/nflasha15_unpacked/sabin/` (58 magic `0x91130AAA` containers; non-canonical `qemu-cp12` tree never used)
  - Disassembler & fail-closed cycle-accurate simulator: `tools/research/zima_dsp_isa.py` (opt-in `wave5=True`; default `wave4=False` and `wave4=True` preserved bit-for-bit)
  - Regression & live replay suite: `tests/test_zima_dsp_isa.py`, `tests/test_zima_codec_pe.py`, `tests/test_vcdcodec_phase0.py`
  - Receipt (LF-only, git-ignored): `artifacts/tests/tier1-vcdcodec-e9901/pe_vliw_replay_receipt.json` (`5,008` B, `sha256:bb858a443c87d67e34b98f4cabef05a07a46680ca90c4d5668a659851febcdac`)

## 1. Exact Reproduction Command & Policy

```powershell
$common = Split-Path (git rev-parse --git-common-dir) -Parent
$sabin = Join-Path $common "firmware\extracted_Update_ILCE6400V200irmware.tar_unpacked80_part_image\dev
flasha15_unpacked\sabin"
python -m tools.research.zima_dsp_isa pe-replay-e9901 --sabin-dir $sabin --json artifacts/tests/tier1-vcdcodec-e9901/pe_vliw_replay_receipt.json
python -m unittest tests/test_zima_dsp_isa.py tests/test_zima_codec_pe.py tests/test_vcdcodec_phase0.py -v
python -m tools.research.vcdcodec_dashboard --check --out docs/vcdcodec-map
python -m tools.research.render_vcdcodec_status --check
```

- **Opt-in policy:** Every Wave 5 scalar and PE VLIW extension is gated behind `wave5: bool = False`. Default `wave4=False` (`E3600007`/`E3600009`/`E3600011`/`E3600014`) and `wave4=True` (`E3600012`) behaviors, counts, and receipts remain 100% unchanged.
- **Fail-closed invariant:** `ZimaScalarEmulator(wave5=True)` and `ZimaPeVliwSimulator(wave5=True)` raise `ZimaFault` on any unproven `[I]`/`[U]` opcode, unverified `(m0, mode)` / `(m1, mode)` / `(lmem_op, lmem_rd)` / `(lane, ra)` signature, out-of-bounds memory access, or cycle-budget exhaustion.
- **Zero-unexecuted `[O]` invariant:** `run_e9901_pe_replay_proofs` asserts `unexecuted_wave5_O_count == 0` across all Wave 5 delta tables (`227` M0 pairs, `141` M1 pairs, `17` LMEM pairs, `6` CMOV pairs).

## 2. Proven Hardware Semantics (`[O]`)

### 2.1 Scalar SA5 RISC Extensions (`wave5=True`)
- **`0x34..0x39` IEEE-754 Single-Precision FPU (`[O]`):** `0x34 fadd rD, rN`, `0x35 fsub rD, rN`, `0x36 fmul rD, rN`, `0x37 fdiv rD, rN`, `0x38 ftoi rD, rN` (truncating to signed 32-bit integer), `0x39 itof rD, rN` (signed 32-bit integer to IEEE-754 float32). Proven live on unmodified `sa_seg.bin` `nested[1]` `0x03b0..0x0410` (region mean normalization `(240, 300, 600, 800, 120) / 12 -> (20, 25, 50, 67, 10)` using `1.0f / count` + `0.5f` rounding) and `0x0676..0x0680` (`itof` + `fsub`).
- **`0x006n rotcr rD` (`[O]`):** Rotate right through `T` flag (`old_t = T; T = rD & 1; rD = (rD >> 1) | (old_t << 31)`), promoted from `[I]` to `[O]` via live unmodified replay of `sa_star.bin` `nested[0]` `0x28a0..0x28ac` (64-bit sticky shift right `(0x00000003:0x00000005) -> (0x00000001:0x80000003)`).

### 2.2 Unified `pe_cfg[14]` Functional-Unit Mode Bitmask (`[O]`)
- **`bit 1 (0x02)` — PE IEEE-754 FPU (`[O]`):** Switches `L0/L1:op2(ra=F)` to `ftoi`, `L0/L1:op4(ra=F)` to `itof`, `L2/L3:op2` to 2-cycle `fadd`, `L2/L3:op4` to 2-cycle `fsub`, and `L4/L5:op2` to 2-cycle `fmul` (`ra=F, sb=0x17` drains without issuing). When `bit 1 == 0`, integer mode applies (including `L1:op4 R15, #0` as `cmp_hi_t1` in `sa_bayes_tracker.bin`). Proven live in `sa_seg.bin` `nested[0]` and `sa_bayes_tracker.bin` `nested[1]` (`var_xx=49.750, var_yy=54.500, cov_xy=-29.250`).
- **`bit 3 (0x08)` — PE IEEE-754 11-Cycle `fdiv` (`[O]`):** Switches `L1:op9` to an 11-cycle pipelined IEEE-754 float32 divider (`ra=F, sb=0x17` reads pipeline head without issuing). Proven live in `sa_seg.bin` `nested[0]` (`pe_cfg[14] = 0x0A`) during 4-connected BFS YCbCr 4:2:2 region-growing segmentation.
- **`bit 4 (0x10)` / `bit 5 (0x20)` — Hardware JPEG VLE / VLD Coprocessor (`[U]` boundary documented honestly):** Observed statically in `sa_jpeg_enc_*` (`pe_cfg[14]=0x10`) and `sa_jpeg_dec_*` (`pe_cfg[14]=0x20`); all 4 JPEG containers are honestly retained at `DECOMPILED` without inventing coprocessor behavior.

### 2.3 Wave 5 PE VLIW ALU, Memory, LMEM, and XBAR Operations (`[O]`)
- **`L0/L1:op6` (`tstz_t0` / `tstz_t1`):** Computes `v = va & vb`, sets `T0/T1 = (v == 0)`, outputs `v`. Proven live in `sa_apollo.bin` `nested[3]` (`INT64_MIN` clamp), `sa_kknr.bin`, and `sa_sweep_panorama.bin`.
- **`L2/L4/L5:op6` (`sub_sat0`):** `max(0, s32(va) - s32(vb))` (symmetric with Wave 4 `L3:op6`). Proven live in `sa_apollo.bin` `nested[2]`, `sa_kknr.bin`, and `sa_bdro2_bdex.bin`.
- **`L0:op7` (`abs_diff`):** `abs(s32(va) - s32(vb))` (symmetric with `L2/L3:op5`). Proven live in `sa_drt.bin` and `sa_udrt.bin`.
- **`L2/L3:op7` (`pack16_hi`):** `((va & 0xFFFF) << 16) | ((vb >> 16) & 0xFFFF)` (generalizing E3600007 `L3:ror16` when `va == vb`). Proven bit-exact in `sa_spica.bin` interlaced `s0@0x70 <-> s2@0x68` and `sa_kknr.bin` `s0 <-> s4` round-trips.
- **`L3:op4(ra=1)` (`shift_t0t1`):** `((vb << 2) | (T0 << 1) | T1)` 2-bit predicate shift-packer. Proven live in `sa_spica.bin` `s1` 3x3 Census/LBP NR (`88/88` bundles).
- **`L4/L5:op4` (`range_acc`):** Hardware bilateral range-filter accumulator testing both `u16` halves `(a_hi, a_lo)` of `va` against `[vb[31:16], vb[15:0]]` and summing `(half << 8) + 1` for each in-range half. Proven live in `sa_bdro2_bdex.bin` `s0` (`128/128`) and `sa_kknr.bin` `s2` (`109/109` PE0 + `73/73` PE1).
- **`L3:op1` (`pc_rel`):** Under `wave5=True`, 8-bit immediate displacements sign-extend strictly when `sign_flag == 1` (not unconditionally on `ctrl == 0x9`), proven live by `sa_seg.bin` `nested[0]` forward branch at `0x40d4` (`sign_flag=0, ctrl=0x9, imm_a=0x94 -> 0x4168`).
- **M0/M1 Memory Extensions:** `mode=0x1` (`ld.sb` signed byte load, proven in `sa_drt`/`sa_udrt`), `M1 wsrc=6` (`M1->M1` direct bypass, proven in `sa_star` `n[7]`), and `0x200..0x21F` (`[ptr{slot}-delta]`, proven in `sa_sweep_panorama` `s0` `0x201`).
- **Unified 6-Bit LMEM & Delayed Pipeline:** `lop=0, lrd=0x00` direct latch `lmem_dir = lmem[ic]`, `lop=3, lrd=0x00` `ptr_nop`, `lop=3, lrd=0x09` setting both `lmem_base` and `lmem_ptr`, `lop=3, lrd=0x0C` `set_ptr R4`, `lop=4/5/7` delayed `ld.w` (3-cycle pipeline arriving in `lmem_pipe[2]` at `t+1`, proven bit-exact in `sa_spica` `s0@0x70`) and delayed `st.w`, and `LMEM st.w wsrc=6/7` (`M1`/`M0` direct bypass, proven in `sa_drt` `n[1]` `123b`).
- **XBAR Extensions:** `pe_cfg[4]` predicate polarity (`bit 0 = T0 active-high`, `bit 1 = T1 active-high`, default `3`; `sa_kknr` sets `pe_cfg[4]=0`) and `XBAR 0xE` (`wb_pred M1`, proven in `sa_bdro2_bdex`).

## 3. Live Replay Results Across 11 Promoted Containers (`[O]`)

Total live execution: **`41,965` PE cycles**, **`7,815` PE bundles (`0` non-`[O]`)**, **`77,194` scalar CFG instructions (`0` non-`[O]` outside `0x0009`/`0x000A`)**, **`0` unexecuted Wave 5 `[O]` signatures** (`m0=227, m1=141, lmem=17, cmov=6`).

| Container | Shard | SHA-256 (prefix) | Embedded CBs | PE Bundles | Non-`[O]` PE | Scalar CFG Insns | Non-`[O]` Scalar | New State |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | --- |
| `sa_seg.bin` | `C2D` | `bf1a36fa432aac61...` | 2 | 152 | 0 | 4348 | 0 | `SPEC_READY` |
| `sa_apollo.bin` | `C9R` | `74951e95235b5610...` | 13 | 1065 | 0 | 17177 | 0 | `SPEC_READY` |
| `sa_bayes_tracker.bin` | `C9R` | `91c39dad2a9b3672...` | 12 | 758 | 0 | 11608 | 0 | `SPEC_READY` |
| `sa_bayes_tracker_edge.bin` | `C9R` | `be1b52bdd973b031...` | 14 | 842 | 0 | 12693 | 0 | `SPEC_READY` |
| `sa_spica.bin` | `C9R` | `d608ead1f236ce53...` | 3 | 159 | 0 | 1695 | 0 | `SPEC_READY` |
| `sa_kknr.bin` | `C9R` | `d95e8bedfe3b720a...` | 6 | 314 | 0 | 8453 | 0 | `SPEC_READY` |
| `sa_bdro2_bdex.bin` | `C9R` | `03a981da46b2218c...` | 3 | 273 | 0 | 9187 | 0 | `SPEC_READY` |
| `sa_sweep_panorama.bin` | `C9R` | `7f76e476afa98680...` | 2 | 116 | 0 | 842 | 0 | `SPEC_READY` |
| `sa_star.bin` | `C9R` | `c8744a1b224e67dc...` | 10 | 862 | 0 | 11191 | 0 | `SPEC_READY` |
| `sa_drt.bin` | `C9R` | `1dcca23c229d772e...` | 22 | 1637 | 0 | 0 | 0 | `SPEC_READY` |
| `sa_udrt.bin` | `C9R` | `bd634220c7a48eb4...` | 22 | 1637 | 0 | 0 | 0 | `SPEC_READY` |

### Independent Bit-Exact Reference Checks
- **`sa_seg.bin`:** 4-connected BFS YCbCr 4:2:2 segmentation with outlier merge -> exact `2` regions, label row `[0xFF, 0, 0, 0, 1, 1, 1, 0xFF]`, `124/124` + `28/28` templates (`sum_x=(24,60)`, `sum_y=(30,30)`, bboxes `(1,1,3,4)` & `(4,1,6,4)`), and unmodified scalar FPU region means `(20, 25, 50, 67, 10)`.
- **`sa_apollo.bin`:** 2D 16-bit interleaved tile unpack + 96-bit extended-precision FP `norm`, `mul(1.5, 2.5) = (0x78000000, 0, 65)`, `div(3.75, 1.5) = (0x50000000, 0, 2)`, `neg(0x123456789ABCDEF0) = 0xEDCBA98765432110`, and `INT64_MIN` overflow clamp `(0x80000000, 0, 5) -> (0x40000000, 0, 6)`.
- **`sa_bayes_tracker.bin` & `sa_bayes_tracker_edge.bin`:** PE IEEE-754 FPU 2nd-moment covariance `(var_xx=49.750, var_yy=54.500, cov_xy=-29.250)`, edge-orientation histogram (`count=64`), and 3x3 separable Sobel gradient + orientation LUT.
- **`sa_spica.bin`:** Bit-exact `s0@0x1c <-> s2@0x1c` progressive AND `s0@0x70 <-> s2@0x68` interlaced `UYVY <-> YUV422P` round-trips (`36/36`, `35/35`) + `s1` 3x3 Census/LBP NR (`88/88`).
- **`sa_kknr.bin`:** Bit-exact `s0 <-> s4` `UYVY <-> Y/Cb/Cr` round-trip (`13/13`, `15/15`) + `s1` (`31/31`) + `s2` 3-channel bilateral range NR (`109/109` PE0 + `73/73` PE1) + `s3` (`73/73`).
- **`sa_bdro2_bdex.bin`:** `s0` (`128/128` 9x9 bilateral `range_acc`) + `s1` (`121/121`) + `s2` (`24/24`).
- **`sa_sweep_panorama.bin`:** `s0` (`91/91` all 4 warp/blend modes) + `s1` (`25/25` bit-exact 2D `s16` matrix transpose `[0, 1, 100, 101, 200, 201]`).
- **`sa_star.bin`:** All 8 nested sub-images / 10 PE codebooks (incl. `n[2] 127/127`) + unmodified scalar `0x006n rotcr` 64-bit sticky shift right (`0x00000003:0x00000005 -> 0x00000001:0x80000003`).
- **`sa_drt.bin` & `sa_udrt.bin`:** All 3 nested sub-images + runtime PE overlays (`n[0] 124/124`, `n[1]` 62b/43b/123b/50b/69b, `n[2]` 104b/41b/42b/37b; byte-identical 22 PE codebooks).

## 4. Corpus Coverage & Honest Remaining Boundaries (`[O]` / `[U]`)

- **58-container ZIMA PE VLIW DMA corpus (`13,204` bundles) under `wave5=True`:**
  - Fully `[O]`-decoded bundles: **`11,760 / 13,204` (`89.06%`)** (up from `9,461 / 13,204` = `71.65%` in E3600012 Wave 4).
  - Zero-`[U]` bundles: **`13,194 / 13,204` (`99.92%`)** (up from `11,663 / 13,204` = `88.33%` in E3600012 Wave 4).
- **`#vcdcodec` maturity impact:**
  - ZIMA SABIN containers (`20%` weight): **`27 -> 38 / 58 SPEC_READY`** (`78.62% -> 86.21%`, `20 DECOMPILED`).
  - Overall `#vcdcodec`: **`77.51% -> 79.03%` raw / `88.59% -> 90.11%` curated active**.
- **Honestly retained at `DECOMPILED` (`20/58` containers):**
  - `10` Audio/Video-Codec containers (`sa_avce_*`, `sa_avcd_*`, `sa_aaclcenc*`, `sa_ac3enc_ac3dec`, `sa_dd51enc`, `sa_integenc`) — untouched by E3600016 (partial multi-sub-image codec scope per E3600014).
  - `4` JPEG HW coprocessor containers (`sa_jpeg_dec_1core`, `sa_jpeg_dec_1unit`, `sa_jpeg_enc_1core`, `sa_jpeg_enc_1unit`) — require unverified HW JPEG VLD/VLE coprocessor (`pe_cfg[14]=0x10/0x20`, the only remaining `10` `[U]` bundles in the entire 13,204-bundle DMA corpus).
  - `6` remaining C9R imaging/overlay containers (`sa_aed` 53 unique CBs, `sa_dfdet`, `sa_dtcf`, `sa_motionshot`, `sa_staple`, `sa_zoom_nr`) — queued for future live replay passes.
