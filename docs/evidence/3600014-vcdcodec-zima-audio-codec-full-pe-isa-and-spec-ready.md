# E3600014: ZIMA Audio-Codec Full PE VLIW ISA, 31 Live Unmodified Replays, and Strict-Bar SPEC_READY Promotion of AAC-LC, AC-3, and Integrated Decoders

- **Date:** 2026-12-13
- **Area / Track:** `#vcdcodec` — Sony CXD90045 (ILCE-6400 2.00) ZIMA SA5 Audio/Video-Codec SABIN containers (`C2A` 3 + `C2D` 10 = 13 disjoint containers)
- **Claim ID:** `VCD58` (`docs/map/sources/vcdcodec.toml`)
- **Predecessors:** `E0886`, `E0887`, `E3600004`, `E3600006`, `E3600007`, `E3600009`, `E3600011`
- **Tooling & Tests:**
  - `tools/research/zima_codec_pe.py` (imports `tools.research.zima_dsp_isa` read-only; zero edits to `zima_dsp_isa.py`)
  - `tests/test_zima_codec_pe.py`
- **Deterministic LF Receipt (git-ignored):**
  - `artifacts/tests/tier1-vcdcodec-e9897/audio_codec_pe_replay_receipt.json`
  - **Size:** `25,891` bytes (LF-only, `0` `\r`, `0` BOM)
  - **SHA-256:** `aafa3363bfaed6c8dcd86dd3de4f816b133e63e1c9133b664aa0aac856c51a92`
- **Exact Reproduction Commands:**
  ```powershell
  python -m py_compile tools/research/zima_codec_pe.py tests/test_zima_codec_pe.py
  python -m tools.research.zima_codec_pe --write-receipt --verify
  python -m unittest tests/test_zima_codec_pe.py tests/test_zima_dsp_isa.py tests/test_vcdcodec_dashboard.py -v
  python -m tools.research.vcdcodec_dashboard --check
  python -m tools.research.vcdcodec_dashboard --curated
  python -m tools.research.render_vcdcodec_status --check
  python -m tools.research.knowledge_map check
  python -m tools.research.claim_coverage --check
  ```

---

## 1. Objective and Strict-Bar Promotion Verdict

`E3600014` completes the ZIMA SA5 (`ISA=0x3453`) PE VLIW inner ISA specification and live unmodified binary verification for all three standalone/integrated audio decoders in the canonical ILCE-6400 2.00 `sabin/` corpus (`nflasha15_unpacked/sabin/`):

| Container | Shard | Sub-Images | Codebooks (Active) | Scalar CFG Non-`[O]` (excl. tramp) | Fully-`[O]` Bundles (Base -> E3600014) | Active Codebooks Replayed | Verdict |
|---|---|---:|---:|---:|---:|---:|---|
| `sa_aaclcdec.bin` (`44cd3090f9d31442`) | `C2D` | 1 | 7 (6 + 1 stub) | 0 / 27,022 | `130 -> 367 / 367` (100.0%) | `6 / 6` (100%) | **PROMOTED `SPEC_READY`** |
| `sa_ac3dec.bin` (`493dc95ebb0bb779`) | `C2D` | 1 | 8 (7 + 1 stub) | 0 / 24,626 | `206 -> 574 / 574` (100.0%) | `7 / 7` (100%) | **PROMOTED `SPEC_READY`** |
| `sa_integdec.bin` (`50bb78883e4d50d6`) | `C2D` | 1 | 14 (13 + 1 stub) | 0 / 10,962 | `334 -> 939 / 939` (100.0%) | `13 / 13` (100%) | **PROMOTED `SPEC_READY`** |
| `sa_aaclcenc.bin` (`38424c4270a86c02`) | `C2D` | 1 | 9 (8 + 1 stub) | 0 / 11,799 | `259 -> 482 / 675` (71.4%) | `1 / 8` | Retained `DECOMPILED` |
| `sa_aaclcenc_aaclcdec.bin` (`daaa3f0d39a8d476`) | `C2D` | 1 | 15 (14 + 1 stub) | 0 / 7,217 | `387 -> 847 / 1,040` (81.4%) | `2 / 14` | Retained `DECOMPILED` |
| `sa_ac3enc_ac3dec.bin` (`1d1e9775bd6d69a9`) | `C2D` | 1 | 20 (19 + 1 stub) | 0 / 43,574 | `441 -> 1,070 / 1,305` (82.0%) | `2 / 19` | Retained `DECOMPILED` |
| `sa_dd51enc.bin` (`1724d3f97a7f6e2e`) | `C2D` | 1 | 13 (12 + 1 stub) | 0 / 18,834 | `237 -> 498 / 733` (67.9%) | `1 / 12` | Retained `DECOMPILED` |
| `sa_integenc.bin` (`be96d41105adf2e6`) | `C2D` | 1 | 21 (20 + 1 stub) | 0 / 10,092 | `494 -> 978 / 1,406` (69.6%) | `2 / 20` | Retained `DECOMPILED` |
| `sa_avce_performance_zma.bin` (`b67347410e58d599`) | `C2A` | 2 | 16 (16) | 0 / 530 | `256 -> 468 / 1,674` (28.0%) | `1 / 16` | Retained `DECOMPILED` |
| `sa_avce_performance_plus_zma.bin` (`db18de6c170a829d`) | `C2A` | 2 | 17 (17) | 0 / 530 | `271 -> 486 / 1,702` (28.6%) | `1 / 17` | Retained `DECOMPILED` |
| `sa_avce_quality_zma.bin` (`51181a81f723e33c`) | `C2A` | 2 | 15 (15) | 0 / 530 | `303 -> 560 / 1,633` (34.3%) | `1 / 15` | Retained `DECOMPILED` |
| `sa_avcd_compatible_zma.bin` (`e21f6ced366810f7`) | `C2D` | 2 | 10 (10) | 0 / 257 | `252 -> 505 / 1,089` (46.4%) | `0 / 10` | Retained `DECOMPILED` |
| `sa_avcd_performance_zma.bin` (`706b15e14ee21b93`) | `C2D` | 2 | 8 (8) | 0 / 257 | `148 -> 235 / 630` (37.3%) | `0 / 8` | Retained `DECOMPILED` |
| **Total (13 Codec Containers)** | `C2A+C2D` | — | **173** | **0 / 155,835** | **`3,718 -> 8,009 / 13,767`** | **31 replays** | **`+3 SPEC_READY`, `10 DECOMPILED`** |

Every promoted container satisfies all four strict-bar invariants computed directly from unmodified binaries:
1. `sub_images == 1` (zero unanalyzed nested sub-images).
2. `0` non-`[O]` scalar CFG instructions outside the `0x0009`/`0x000a` PE trampoline.
3. `100%` `[O]` across ALL embedded PE codebooks (`0` `[I]`/`[U]` bundles; the sole trailing 2-bundle DMA crt0 stub is `[slot0_return, slot1_nop]`).
4. `100%` of active codebooks executed at `100%` template coverage (`bundles_executed == bundles_total`) and verified against independent ISO/IEC 13818-7 (AAC-LC) and ATSC A/52 (AC-3) mathematical references.

**Zero Unexecuted `[O]` Keys:** All `156 / 156` `E3600014` `[O]` opcode keys (`24` ALU, `18` M0, `95` M1, `12` LMEM, `2` CTRL, `5` XBAR) are live-executed by the replay suite (`unexecuted_declared_e9897_O_keys = []`, `unexecuted_corpus_e9897_O_keys = []` across all 13 codec containers).

---

## 2. Verified ZIMA SA5 PE VLIW Hardware Discoveries & `E3600011` Errata

1. **`pe_cfg[4]` XBAR16 Predicate Polarity Control (`L5:agu_cfg r4, imm`):**
   - Verified live in `sa_aaclcdec.bin cb[5]` (Inverse Quantizer & Rescaler). Default `pe_cfg[4] = 3` (`0b11`): bit 0 selects the active level for `T0` (even destination GPRs), bit 1 selects the active level for `T1` (odd destination GPRs). `L5:agu_cfg r4, #0` inverts both to active-low (`pred == 0`) for conditional `XBAR 0x8..0xE` writebacks; `L5:agu_cfg r4, #3` restores active-high polarity.
2. **Predicated XBAR Writebacks `0xB` (`L3`) and `0xE` (`M1`):**
   - Proven live in `sa_ac3dec.bin cb[1]` (`0xB`), `cb[2]` (`0xB`, `0xE`), and `cb[4]` (`0xB`), completing the predicated XBAR bank `0x8..0xE` (`L0..L5, M1`).
3. **Unified Signed `L0/L1:op5` (`cmp_gt_t0/t1`) — Corrects `E3600011` `sa_avce_* cb[1]` Erratum:**
   - `E3600011` previously modeled `L1:op5` (`sb < 16`) as unsigned `va < vb` (`cmp_lt_u`) because `sa_avce_* cb[1]` initializes `R9 = 0xFFFFFFFF` (`-1` via `sf=1` sign extension). Unified live evidence across AAC-LC, AC-3, and AVC proves `L0/L1:op5` is universally signed `s32(va) > s32(vb)` (`cmp_gt_t0/t1`). Consequently, `sa_avce_* cb[1]` computes the **2D `17x65` 2x2 sliding-window `argmax`** (maximum 2x2 sum, `argmax_idx=626, max_sum=3660` bit-exact across all 3 `sa_avce_*` containers + unmodified scalar `0x5000ac60` co-simulation).
4. **Unified 4-Delay-Slot `CTRL=0x8` (`jmp_rel`) and Flushing Immediate Branches `0xC`/`0xE`/`0xF`:**
   - Bit-identical 192-bit bundles (`p0=0x1f71f907dc3ee1f7, p1=0xf0c78f000701c3ee, p2=0x8fffffffffffffff`) across `sa_ac3dec.bin cb[3] b[21]`, `cb[4] b[42]`, and `cb[5] b[27]` prove `CTRL=0x8` universally has **4 delay slots** (matching `0x9`/`0xA`), superseding `E3600011`'s 0-delay-slot approximation on `cb[5]`. Immediate branches `0xC`, `0xE` (`if not t0`), and `0xF` (`if t0`) take effect with **0 delay slots** and flush any pending delayed branches (proven live in `sa_ac3dec cb[0] b[58..59]` where `CTRL=0xE` cancels an in-flight `CTRL=0x8`).
5. **1-Cycle Delayed-Address LMEM Read Pipeline (`lmem_wr=0x20, lmem_rd=0x00` -> `lmem_wr=0x38, lmem_rd=0x01`):**
   - Proven live in `sa_ac3dec.bin cb[4] b[6..7]` (`S4` IMDCT post-twiddle): when `imm_c` in cycle `t` is occupied by `imm_bc16`, `lm_op=0x20` initiates a read whose address arrives in cycle `t+1` (`lm_op=0x38, lrd=0x01`) while preserving total 3-cycle read latency (`t -> t+3`, landing in `lmem_pipe[1]` after the cycle `t+1` shift).
   - Also proven live: `lm_op=0x08, lrd=0x00` stores to `[last_lm_addr + 1]` (`sa_ac3dec cb[6] b[83]`), plus `lrd=0x02/0x03/0x06/0x07/0x0C` (`[0]`, `[1]`, `[R6]`, `[R7]`, `[ptr=R4]`).
6. **`L0/L1:op4 (ra=15) = itof` and `L0:opA = or` (`|`):**
   - `L0/L1:op4 (ra=15)` converts signed `s32` to IEEE-754 float32 (`0`-cycle; proven live in AAC PNS/IFFT/InvQuant and AC-3 Window+OLA+PCM; `L0:op4 ra!=15` remains `E3600009`'s `cmp_hi_clrc`).
   - `L0:opA` is proven live bitwise `OR` (`|`) in `sa_ac3dec cb[2] b[36]` (`(bap>5) | (q_cnt==0)`) and `b[69]` (fast-path bitstream extract where `R8 == R15`), as well as `sa_ac3dec cb[1]`, `sa_aaclcdec cb[2]` (PNS restoring `sqrtf`), and `cb[5]` (InvQuant sign bit).
7. **Unified 10-Bit `M0`/`M1` AGU Addressing (`top3`, `rn`, `sel`, `mode`):**
   - Exact live-executed `(m, mode)` whitelist (`18` M0 + `95` M1 pairs) covering `[Rn]`, `[Rn +/- delta]`, `[ptr(slot) +/-= delta]`, `[ptr(slot) + delta]`, and `ptr(7-sel) = Rn` across `ld.w`, `ld.sh`, `ld.ub`, `ld.uh`, `st.h`, `st.w`, and `ptr_only`. Unproven encoder-only modes (`top3=4`, `ld.sb`, `ld.2uh`) remain fail-closed non-`[O]`.

---

## 3. Live Unmodified Binary Replay Summary (31 Replays)

### 3.1 `sa_aaclcdec.bin` (6/6 Active Codebooks, 365/365 Active + 2/2 Stub = 367/367 Bundles)
- **`cb[0]` (`S0` `0x5fe00050`, 19/19):** ISO/IEC 13818-7 AAC-LC `f32 -> i16` PCM (mono/stereo bit-exact, `103` cyc) + unmodified scalar wrapper `0x5fe08982 -> 0x5fe007a8` co-sim (`64` scalar steps, `7,687` PE cycles, `1,024`-sample stereo `4,096 B` bit-exact).
- **`cb[1]` (`S6` `0x5fe005f0`, 46/46):** ISO/IEC 13818-7 AAC-LC TNS all-pole AR filter (`fwd_ord7`, `bwd_ord5`, `fwd_ord2`; `3,724` cyc, `max_abs_err = 1.038e-7` vs f64).
- **`cb[2]` (`S1a` `0x5fe000a4` + `S1b` `0x5fe00150`, 46/46):** AAC-LC PNS (Numerical Recipes LCG `0x0019660D * s + 0x3C6EF35F`, energy sum, restoring `0-ULP` IEEE-754 `sqrtf`, in-place rescale; `225` cyc, `max_abs_err = 4.22e-8`).
- **`cb[3]` + `cb[4]` (`S2` `0x5fe00190` -> `S3` `0x5fe0027c` -> `S4` `0x5fe002d8`, 63/63 + 128/128):** 1024-sample IMDCT pre-twiddle + quarter-wave ROM `cos/sin` (`0x5fe20290`) + `bitrev9` (`0x5fe20d20`) -> 512-pt radix-2 + radix-4 complex IFFT (`0x5fe211a4`); `21,386` cyc, `S2 err = 2.431e-7`, `S4 err = 1.298e-5` (relative `< 1e-6`).
- **`cb[5]` (`S5` `0x5fe004ec`, 63/63):** ISO/IEC 13818-7 Inverse Quantizer & Rescaler (`sign(q) * |q|^(4/3) * 2^(0.25*(sf-100))`, ROM `pow2`/`pow43` LUTs `0x5fe1d504..0x5fe10c80`, `pe_cfg[4]` polarity switching; `618` cyc, `max_rel_err = 4.391e-7`).
- **`cb[6]` (2/2):** DMA crt0 empty PE stub (`[slot0_return, slot1_nop]`).

### 3.2 `sa_ac3dec.bin` (7/7 Active Codebooks, 572/572 Active + 2/2 Stub = 574/574 Bundles)
- **Scalar Init (`0x5fe0969c`):** Unmodified scalar init runs `4,993` steps on `ZimaScalarEmulator`, populating persistent `LMEM[0x64..0x9e]` pointers (`hth`, `bndtab`, `latab`, `baptab`, `q3..q15`, `tw64`, `tw128`, `xcos1/xsin1/xcos2/xsin2`, `bitrev7`) and SRAM `0x13400..0x14500`.
- **`cb[0]` (`S0` `0x5fe00050`, 60/60):** AC-3 Multi-Channel Downmix (`gain==0` skip, `flag==0` overwrite, `flag!=0` accumulate; `1,584` cyc, `max_abs_err = 2.576e-7`).
- **`cb[1]` (`S1` `0x5fe001cc`, 88/88):** ATSC A/52 Section 7.2.2 Bit Allocation (`psd`, `bndpsd`/`logadd`, `excite`, `lowcomp`, `mask`, `bap`; `6,499` cyc, `0 / 253` mismatches bit-exact, `125` nonzero bins).
- **`cb[2]` (`S2` `0x5fe00348`, 108/108):** ATSC A/52 Section 7.3 Mantissa Unpack + Dequant + Dither + Error Path (all `bap = 0..15`, 1/2/3/4-byte refills, `max_abs_err = 2.55e-8`, `0-ULP` bit-exact on `bap 6..15`, invalid grouped code returns `-600`; `4,326` cyc).
- **`cb[3]` (`S3` `0x5fe0054c`, 90/90):** ATSC A/52 Kaiser-Bessel 4-way Folded Window (`0x5fe10460`) + Overlap-Add + Interleaved 16-bit PCM (`0xFF`/`0xFE` skip codes, `512` stereo samples, **`0-LSB` error** + bit-exact `128`-sample next-block OLA update; `8,936` cyc).
- **`cb[4]` + `cb[5]` + `cb[6]` (`S5` `0x5fe0082c` -> `S6` `0x5fe008dc` -> `S4` `0x5fe00718`, 42/42 + 126/126 + 58/58):** Complete end-to-end ATSC A/52 Section 7.9.4 IMDCT (both 512-pt long `max_err = 3.823e-6` and 256x2 short `max_err = 1.717e-6` vs direct `O(N^2)` cosine sums; `8,826` cyc + unmodified scalar `0x5fe0ecc6 -> 0x5fe00b08` co-sim).
- **`cb[7]` (2/2):** DMA crt0 empty PE stub.

### 3.3 `sa_integdec.bin` (13/13 Active Codebooks, 937/937 Active + 2/2 Stub = 939/939 Bundles)
- Unmodified AC-3 scalar init `0x5fe0a5d8` (`4,993` steps) + ALL `13/13` active PE codebooks (`cb[0..6]` AC-3 decoder at `0x5fe00050..0x5fe00b08`, ROM delta `+0x9a10`; `cb[7..12]` AAC-LC decoder at `0x5fe00b08..0x5fe01260`, ROM delta `+0xa4c0`; `cb[13]` 2/2 stub) replayed live on `sa_integdec.bin` with identical bit-exact / `<= 1.30e-5` parity.

### 3.4 Retained Partial-Container Replays (`DECOMPILED`, 8 Additional Replayed Containers + 2 Unreplayed AVCD)
- `sa_dd51enc.bin`, `sa_ac3enc_ac3dec.bin`, `sa_integenc.bin`: IEEE-754 23-step bisection `sqrtf` (`13/13`, 7/7 bit-exact).
- `sa_aaclcenc.bin` (+ scalar `0x5fe07d54` co-sim), `sa_aaclcenc_aaclcdec.bin`, `sa_integenc.bin`: AAC-LC `pow(4/3)` SFB MSE (`38/38`, `max_rel_err = 3.334e-7`).
- `sa_aaclcenc_aaclcdec.bin` (`cb[8]` AAC PCM), `sa_ac3enc_ac3dec.bin` (`cb[17]` AC-3 IMDCT pre-twiddle with 4-delay-slot `CTRL=0x8`).
- `sa_avce_performance_zma.bin` (+ scalar `0x5000ac60` co-sim), `sa_avce_performance_plus_zma.bin`, `sa_avce_quality_zma.bin`: corrected H.264/AVC 2D `17x65` 2x2 `argmax` (`17/17`, `argmax_idx=626, max_sum=3660` bit-exact).

---

## 4. Dashboard Impact & Remaining Boundaries

- **Container Track (`#vcdcodec`):** `16 -> 19 / 58 SPEC_READY` (`71.03% -> 73.10%` on Wave 3 `4aad81418` base; additive with concurrent Wave 4 `E3600012` Image/Transform/JPEG promotions).
- **Overall `#vcdcodec` (on `4aad81418` base):** `74.95% -> 75.36%` raw / `82.38% -> 82.80%` curated active.
- **Honest Open Boundaries:**
  - The 5 audio-encoder containers (`sa_aaclcenc.bin`, `sa_aaclcenc_aaclcdec.bin`, `sa_ac3enc_ac3dec.bin`, `sa_dd51enc.bin`, `sa_integenc.bin`) still contain encoder-only PE opcodes (`L4:opA`, `sb=0x1F`, `M0/M1 top3=4`, `ld.sb`, `ld.2uh`, `LMEM rd=0x23`) and unreplayed encoder codebooks -> honestly retained `DECOMPILED`.
  - The 5 H.264/AVC containers (`sa_avce_*`, `sa_avcd_*`) each contain a second `ISA=0x3453` sub-image and 10–17 codebooks -> honestly retained `DECOMPILED`.
  - Zero hardware/camera access occurred (`offline-only`).
