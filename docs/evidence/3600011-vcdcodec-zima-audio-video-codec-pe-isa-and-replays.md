# E3600011: ZIMA SA5 Audio/Video-Codec PE VLIW ISA Extension, Scalar+PE Co-Simulation, and 15 Live Unmodified Binary Replays

- **Date:** 2026-12-13
- **Area:** `vcdcodec` (`CXD90045` / ILCE-6400 2.00 `/usr/sabin/*.bin` ZIMA DSP Audio/Video-Codec partition)
- **Claim:** `VCD55` in `docs/map/sources/vcdcodec.toml`
- **Status:** `verified-offline` (deterministic unmodified Sony binary execution + fail-closed unit suite; zero camera access)
- **Parent baseline:** Wave 2 PR #11 (`4e657ade2`, `E3600007` / `VCD52`: `11/58` SABIN containers `SPEC_READY`, `67.59%`)

## 1. Objective and Disjoint Scope

Extend the E3600007 ZIMA SA5 192-bit 3-plane PE VLIW ISA model into the 13 Audio/Video-Codec SABIN containers (strictly disjoint from the 34 Image/Transform/JPEG/DCV/AF/Utility containers owned by `E3600009` / `VCD53`):

- **`C2A_avce_encoder_limits.json` (3):** `sa_avce_performance_zma.bin`, `sa_avce_performance_plus_zma.bin`, `sa_avce_quality_zma.bin`
- **`C2D_codec_containers_adaptors.json` (10):** `sa_aaclcdec.bin`, `sa_aaclcenc.bin`, `sa_aaclcenc_aaclcdec.bin`, `sa_ac3dec.bin`, `sa_ac3enc_ac3dec.bin`, `sa_dd51enc.bin`, `sa_integdec.bin`, `sa_integenc.bin`, `sa_avcd_compatible_zma.bin`, `sa_avcd_performance_zma.bin`

`tools/research/zima_dsp_isa.py` is imported read-only and never modified. All E3600011 decoder extensions, the fail-closed cycle-accurate `ZimaCodecPeSimulator`, and the scalar+PE trampoline bridge live in `tools/research/zima_codec_pe.py` with tests in `tests/test_zima_codec_pe.py`.

Under the established `E0886` / `E3600004` / `E3600007` strict bar, promoting a SABIN container to `SPEC_READY` requires `0` `[I]`/`[U]` PE bundles across **all** of its embedded codebooks plus complete sub-image contract closure. Because all 13 Audio/Video-Codec containers still retain `[I]`/`[U]` bundles in non-replayed codebooks (ranging from `37.6%` to `83.7%` non-`[O]` across their 7–21 embedded codebooks, plus a second `ISA=0x3453` sub-image in `sa_avce_*`), **all 13 containers are honestly retained at `DECOMPILED`** (`0` container `SPEC_READY` promotions in E3600011).

## 2. Inputs, Tools, and Exact Verification Commands

- **Canonical inputs:** 13 unmodified Sony ILCE-6400 2.00 SABIN v5 (`0x91130AAA`) binaries under `firmware/extracted_Update_ILCE6400V200/firmware.tar_unpacked/0700_part_image/dev/nflasha15_unpacked/sabin/` (auto-discovered via `BIONZ_SABIN_DIR`, repo root, or `git rev-parse --git-common-dir`; zero hardcoded user paths).
- **Tool & test files:**
  - `tools/research/zima_codec_pe.py`
  - `tests/test_zima_codec_pe.py`
- **Pinned on-disk LF receipt (git-ignored):**
  - `artifacts/tests/tier1-vcdcodec-e9893/codec_pe_replay_receipt.json`
  - Byte size: `15,865` B (LF-only, 0 CR)
  - SHA-256: `055b45cec36833cc86f01b12ed0eb3a8372dc70d463eab0c8323b374b397311e`
- **Exact commands:**
  ```powershell
  python -m py_compile tools/research/zima_codec_pe.py tests/test_zima_codec_pe.py
  python -m tools.research.zima_codec_pe --write-receipt
  python -m unittest tests/test_zima_codec_pe.py tests/test_zima_dsp_isa.py tests/test_vcdcodec_phase0.py tests/test_vcdcodec_e9668_promote.py -v
  python -m tools.research.vcdcodec_dashboard --check --out docs/vcdcodec-map
  python -m tools.research.vcdcodec_dashboard --curated --out docs/vcdcodec-map
  python -m tools.research.render_vcdcodec_status --check
  python -m tools.research.knowledge_map check
  python -m tools.research.claim_coverage --check
  ```

## 3. Proven `[O]` Codec PE VLIW Microarchitecture Extensions (60/60 Live-Executed)

Every single one of the **60** `[O]` opcode keys added or promoted by E3600011 (`CODEC_ALU_O_KEYS` = 22, `CODEC_M0_O_KEYS` = 10, `CODEC_M1_O_KEYS` = 20, `CODEC_LMEM_O_KEYS` = 2, `CODEC_CTRL_O_KEYS` = 3, `CODEC_XBAR_O_KEYS` = 3) is live-executed by the 15 unmodified binary replays (`0` unexecuted declared keys, `0` unexecuted corpus keys across all 13 codec containers).

### 3.1 ALU Lanes (`L0..L5`) & Pipelined IEEE-754 Float32 Units (22 `[O]` keys)

| Unit / Encoding | Mnemonic | Latency / Semantics | Proven Live In |
|---|---|---|---|
| `L2:op2`, `L3:op2` | `fadd` | 2-cycle IEEE-754 float32 add (`ra=15, sb=0x17` drains pipeline) | `sqrtf`, `aac_f32_i16`, `aacenc_mse`, `ac3_imdct` |
| `L2:op4`, `L3:op4` | `fsub` | 2-cycle IEEE-754 float32 sub (`ra=15, sb=0x17` drains pipeline) | `aac_f32_i16`, `aacenc_mse`, `ac3_imdct` |
| `L4:op2`, `L5:op2` | `fmul` | 2-cycle IEEE-754 float32 mul (`ra=15, sb=0x17` drains pipeline) | `sqrtf`, `aacenc_mse`, `ac3_imdct` |
| `L0:op2`, `L1:op2` (`ra=15`) | `ftoi` | 0-cycle float32 -> signed int32 truncation toward zero | `aac_f32_i16` |
| `L2:op3` (`ra=15`) | `neg` | 0-cycle two's-complement integer negate `-s32(vb)` | `aacenc_mse` |
| `L0:op1` (`sb=0x18`) | `cmp_eq` | 0-cycle `va == 1` -> `T0` & `pred` | `aac_f32_i16` |
| `L0:op3`, `L0:op5` | `cmp_ge`, `cmp_gt` | 0-cycle signed `s32(va) >=/> s32(vb)` -> `lane_out[0]`, `T0`, `pred` | `sqrtf`, `aac_f32_i16`, `aacenc_mse`, `ac3_imdct` |
| `L1:op5` (`sb=0x17`) | `fcmp_ge0` | 0-cycle float32 `u2f(va) >= 0.0` -> `pred` (does not alter `T0`) | `aac_f32_i16` |
| `L1:op5` (`sb<16`) | `cmp_lt_u` | 0-cycle unsigned `va < vb` -> `pred` (does not alter `T0`) | `avce_2d_argmin` |
| `L4:op8`, `L5:op7` | `min_s32`, `max_s32` | 0-cycle signed 32-bit clamp (`min`/`max`) | `aac_f32_i16` |
| `L5:opA` | `sel_t0` | 0-cycle conditional select `vb if T0 else va` (switches AC-3 long vs short ROM twiddles) | `ac3_imdct` |
| `L4:opD`, `L5:opD` | `mul` | 0-cycle 32-bit integer multiply `(va * vb) & 0xffffffff` (corrects E3600007 `[I]` `and` on L4/L5; `L0..L3:opD` remain `and [O]`) | `aac_f32_i16`, `aacenc_mse`, `avce_2d_argmin` |
| `L0:opE`, `L2:opE` | `sub` | 0-cycle 32-bit integer subtract `(va - vb) & 0xffffffff` | `aacenc_mse`, `ac3_imdct`, `avce_2d_argmin` |
| `L4:op0` (`ra=15, sb=0x16`) | `mov imm_bc16s` | 0-cycle signed 16-bit immediate `(imm_b<<8)|imm_c` | `aacenc_mse` |

### 3.2 Memory / AGU (`M0`/`M1`), LMEM, Control Flow & Predicated XBAR (38 `[O]` keys)

- **`M0` (10 `[O]` keys):** Register-direct u32 loads (`0x037/h0 [R6]`, `0x03F/h0 [R7]`), dual-pointer AGU u32 loads (`0x2B7/h0 ptr0=[R6]`, `0x2BE/h0 ptr1=[R7]`, `0x387/h0 [ptr0+=4]`, `0x38F/h0 [ptr1+=4]`), and H.264 halfword AGU loads/steps (`0x2EF/hF set_ptr0 R13`, `0x186/hF sub_ptr0 #2`, `0x386/h4 ld.uh [ptr0+=2]`, `0x183/hF sub_ptr0 imm_b*2`).
- **`M1` (20 `[O]` keys):** Register-direct loads (`0x017/h0 [R2]`, `0x027/h0 [R4]`, `0x037/h0 [R6]`, `0x067/h2 ld.sh [R12]`) and halfword store (`0x007/h9 st.h [R0]`), dual-pointer AGU loads/stores (`0x2B7/hF`, `0x2BE/hF`, `0x2C7/h0`, `0x2AE/h0`, `0x180/h0 [ptr0-=R0]`, `0x388/h0 [ptr1+=R0]`, `0x387/h0`, `0x38F/h0`, `0x287/hA st.w_init [R0]`, `0x28F/hA st.w_init [R1]`, `0x387/hA st.w [ptr0+=4]`), and H.264 halfword AGU (`0x2FF/hF`, `0x186/hF`, `0x386/h4`, `0x183/hF sub_ptr0 imm_a*2`). When `m1_mode in (0x9, 0xA)`, `lmem_wr[2:0]` carries `m1_wsrc` (ALU lane 0..5) while `lmem_wr[5:3]` remains the LMEM op.
- **`LMEM` (2 `[O]` keys):** `(0x00, 0x00)` direct 1-cycle L3 read latch (`lmem[ic]` consumed by `L3` when the 3-cycle `lmem_rd=0x01` pipe is idle, verified independently in both `sa_aaclcenc` and `sa_ac3dec`) and `(0x18, 0x00)` LMEM pointer NOP.
- **`CTRL` (3 `[O]` keys):** `0x8` non-slot0 `jmp_rel` (0 delay slots), `0xA` `br_if_t0` (4 delay slots), `0xC` `br_if_nt0_imm0` (0 delay slots in `0x3442`).
- **`XBAR` (3 `[O]` keys):** Predicated writeback muxes `0x9` (`wb_pred L1`), `0xA` (`wb_pred L2`), and `0xD` (`wb_pred L5`); unproven `0xB` remains `[I]`.

## 4. Live Unmodified Binary Replay Matrix (15 Replays Across 11/13 Containers; All 13 Retained `DECOMPILED`)

Across all 13 Audio/Video-Codec containers, entry-reachable scalar CFG tracing from `(base_va,)` records `155,835` entry-reachable scalar CFG instructions (`0` non-`[O]` outside the PE trampoline; note indirect/jump-table scalar targets such as `sa_avce_performance_zma.bin` `0x5000ac60` are verified separately by live scalar+PE co-simulation). Across the 13-container PE VLIW corpus (`173` codebooks, `13,767` bundles), fully-`[O]` bundles rise from **`1,649` (`E3600007`) -> `3,718` (`E3600007+E3600009`) -> `6,192 / 13,767` (`44.98%`, `+2,474` over `E3600009` / `+4,543` over `E3600007`)**.

| Container | Shard | SHA-256 (first 16) | Kernel(s) Replayed Live | Kernel Bundles | Container `[O]` Bundles | Shard State |
|---|---|---|---|---|---|---|
| `sa_avce_performance_zma.bin` | `C2A` | `b67347410e58d599` | H.264 2D `17x65` 2x2 SAD argmin (`cb[1]@0xd300`, `0x50000484`) + **scalar+PE co-sim** (`0x5000ac60 -> 0x500005ec`, 36 steps, `argmin=626/min_sad=48`) | `17/17` | `273/1,674` (`16.3%`, 16 cbs) | `DECOMPILED` |
| `sa_avce_performance_plus_zma.bin` | `C2A` | `db18de6c170a829d` | H.264 2D `17x65` 2x2 SAD argmin (`cb[1]@0xda60`, `0x500004d8`, `argmin=626/min_sad=48`) | `17/17` | `284/1,702` (`16.7%`, 17 cbs) | `DECOMPILED` |
| `sa_avce_quality_zma.bin` | `C2A` | `51181a81f723e33c` | H.264 2D `17x65` 2x2 SAD argmin (`cb[1]@0xe0c0`, `0x50000998`, `argmin=626/min_sad=48`) | `17/17` | `344/1,633` (`21.1%`, 15 cbs) | `DECOMPILED` |
| `sa_aaclcdec.bin` | `C2D` | `44cd3090f9d31442` | AAC-LC f32->i16 PCM (`cb[0]@0x2a510`, `0x5fe00050`) + **scalar+PE co-sim** (`0x5fe08982 -> 0x5fe007a8`, 64 steps, 1,024-sample stereo `4,096` B bit-exact) | `19/19` | `229/367` (`62.4%`, 7 cbs) | `DECOMPILED` |
| `sa_aaclcenc.bin` | `C2D` | `38424c4270a86c02` | AAC-LC `pow(4/3)` SFB MSE (`cb[2]@0x266d0`, `0x5fe00528`, 6 `+/-sf_diff` cases vs ROM tables, `3.33e-7`) + **scalar+PE co-sim** (`0x5fe07d54 -> 0x5fe00ee4`, `7.9e-9`) | `38/38` | `358/675` (`53.0%`, 9 cbs) | `DECOMPILED` |
| `sa_aaclcenc_aaclcdec.bin` | `C2D` | `daaa3f0d39a8d476` | AAC-LC f32->i16 (`cb[8]@0x53850`, `0x5fe00ee4`) + AAC-LC MSE (`cb[2]@0x50bf0`, `0x5fe00528`, ROM tables) | `19/19` + `38/38` | `585/1,040` (`56.3%`, 15 cbs) | `DECOMPILED` |
| `sa_ac3dec.bin` | `C2D` | `493dc95ebb0bb779` | AC-3 512/256-pt IMDCT pre-twiddle (`cb[5]@0x196e0`, `0x5fe0082c`, ROM `cos/sin` via `L5:sel_t0`, long `1.25e-7`/short `1.44e-7`) + **scalar+PE co-sim** (`0x5fe0ecc6 -> 0x5fe00b08`) | `42/42` | `313/574` (`54.5%`, 8 cbs) | `DECOMPILED` |
| `sa_ac3enc_ac3dec.bin` | `C2D` | `1d1e9775bd6d69a9` | IEEE-754 23-step `sqrtf` (`cb[1]@0x38c18`, `0x5fe00158`) + AC-3 IMDCT (`cb[17]@0x3f250`, `0x5fe01c0c`, ROM twiddles) | `13/13` + `42/42` | `645/1,305` (`49.4%`, 20 cbs) | `DECOMPILED` |
| `sa_dd51enc.bin` | `C2D` | `1724d3f97a7f6e2e` | IEEE-754 23-step bisection `sqrtf` (`cb[1]@0x326d0`, `0x5fe00158`, 7/7 bit-exact, `9.54e-8` vs f64) | `13/13` | `334/733` (`45.6%`, 13 cbs) | `DECOMPILED` |
| `sa_integdec.bin` | `C2D` | `50bb78883e4d50d6` | AAC-LC f32->i16 (`cb[7]@0x3acf0`, `0x5fe00b08`) + AC-3 IMDCT (`cb[5]@0x39be0`, `0x5fe0082c`, ROM twiddles) | `19/19` + `42/42` | `540/939` (`57.5%`, 14 cbs) | `DECOMPILED` |
| `sa_integenc.bin` | `C2D` | `be96d41105adf2e6` | IEEE-754 23-step `sqrtf` (`cb[1]@0x44b28`, `0x5fe00158`) + AAC-LC MSE (`cb[14]@0x4a410`, `0x5fe01908`, ROM tables) | `13/13` + `38/38` | `690/1,406` (`49.1%`, 21 cbs) | `DECOMPILED` |
| `sa_avcd_compatible_zma.bin` | `C2D` | `e21f6ced366810f7` | Unreplayed boundary (H.264 CABAC/bitstream/deblock PE ops `[U]`: `op6`/`opB`/`CTRL=0xF`) | `0` | `280/1,089` (`25.7%`, 10 cbs) | `DECOMPILED` |
| `sa_avcd_performance_zma.bin` | `C2D` | `706b15e14ee21b93` | Unreplayed boundary (H.264 CABAC/bitstream/deblock PE ops `[U]`: `op6`/`opB`/`CTRL=0xF`) | `0` | `139/630` (`22.1%`, 8 cbs) | `DECOMPILED` |

## 5. Dashboard Parity & Honest Next Boundaries

- **`#vcdcodec` Containers (20% weight):** Unchanged at `11/58` `SPEC_READY` (`67.59%`), and `#vcdcodec` overall remains unchanged at `73.44%` raw / `80.36%` curated active on the `4e657ade2` base — zero partial-coverage containers are promoted prematurely.
- **Concrete ISA & verification progress delivered by E3600011:**
  - `+60` live-executed `[O]` codec PE VLIW opcode keys (`0` unexecuted), lifting fully-`[O]` bundles across the 13 Audio/Video-Codec containers from `1,649` (`E3600007`) / `3,718` (`E3600007+E3600009`) to `6,192 / 13,767` (`44.98%`, `+2,474` over `E3600009`).
  - `15` bit-exact unmodified binary kernel replays + `4` full unmodified scalar+PE trampoline co-simulations across 11 containers.
- **Honest next boundaries to reach `SPEC_READY` on these containers:**
  - Closing the remaining `7–20` auxiliary PE codebooks per container (e.g., `sa_aaclcdec.bin` `cb[1..5]` FFT/MDCT/TNS/PNS kernels using unproven `CTRL=0xF`, `L2/L4:opB`, `L1:op4`, `M1:0x0b4`/`0x308/hA`, `LMEM rd=0x0c/0x05/0x02/0x03`), the second `ISA=0x3453` sub-images in `sa_avce_*`, and the H.264 CABAC/bitstream/deblock kernels in `sa_avcd_*`.
