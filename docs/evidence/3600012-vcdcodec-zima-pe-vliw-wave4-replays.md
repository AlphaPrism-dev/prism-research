# E3600012: ZIMA SA5 192-Bit PE VLIW Wave 4 ISA Expansion, Nested-Overlay Dispatch, and 8-Container Live Replays (`#vcdcodec`)

- **Date:** 2026-12-13
- **Area:** `#vcdcodec` — Sony CXD90045 ZIMA SA5 (`0x91130AAA`) SABIN containers
- **Predecessors:** `E3600004` (16-bit ZIMA SA5 scalar RISC ISA & 7 pure-scalar containers), `E3600006` (192-bit 3-plane PE VLIW field partition & 2 dead-PE-stub containers), `E3600007` (PE VLIW inner ISA & `sa_aes_sha2.bin` + `sa_rotate90.bin`), `E3600009` (Wave 3 unified 4-pointer AGU & 5 promoted + 4 primary-replayed nested containers), `E3600011` (Audio/Video-Codec PE ISA extension)
- **Status:** Verified offline (`[O]` live execution against unmodified canonical `ILCE-6400 2.00` SABIN binaries)

## 1. Inputs, Tooling, and Receipt Identity

| Artifact | Path / Identity | Size (B) | SHA-256 |
| --- | --- | ---: | --- |
| Canonical SABIN corpus | `firmware/extracted_Update_ILCE6400V200/firmware.tar_unpacked/0700_part_image/dev/nflasha15_unpacked/sabin/` (`58` magic `0x91130AAA` containers) | — | — |
| `sa_smod.bin` (`C1A`) | `SA_SMOD_0x21` (`1` sub-image, inline `0x50000000` scalar CFG, `8` unique / `26` total PE codebooks, `482` unique / `1,499` total bundles) | `80,516` | `abf1be258ef1c1a72f7d17057883d2ddcae328b750c16940d83dc273a6c497c4` |
| `sa_lfnr_minna0.bin` (`C9R`) | `SALFNRM00x03` (`1` sub-image, `4` unique PE codebooks, `246` bundles) | `22,660` | `6cf8f066d0c83673f1cca31d2d0878445081f9634b448b3bfc4795b430d29b85` |
| `sa_lfnr_minna1.bin` (`C9R`) | `SALFNRM10x03` (`1` sub-image, `4` unique PE codebooks, `246` bundles, byte-identical PE codebooks) | `22,660` | `adce5e393c5dd41a652dc7d26359a2a890e46b5e625d9b28800bf92ab7f34c4d` |
| `sa_lfnr_zma0.bin` (`C9R`) | `SALFNRZ00x03` (`1` sub-image, `4` unique PE codebooks, `246` bundles, byte-identical PE codebooks) | `22,660` | `97fc00078c860571e60cb60eca13084ffc8f6dda0b887df89c882635ee2771f8` |
| `sa_defect.bin` (`C9R`) | `SADEFECT0x01` (`1` sub-image, `5` unique PE codebooks, `250` bundles) | `37,124` | `de95fec85067d937ff304d3bb148b621a4a1e8b5e6f935361767a37a5b18006d` |
| `sa_sftfcs.bin` (`C9R`) | `SASFTFCS0x02` (`1` primary + `2` concatenated nested overlays `@0x2da0`/`@0x6e10`, `3` unique PE codebooks, `315` bundles) | `43,908` | `ddd7df35721ef602454185a8b86ce28b4abbc24d588c1f290332e052f7c45a05` |
| `sa_tbox.bin` (`C9R`) | `SATBOX__0x01` (`1` primary + `3` `w7`-table nested overlays `@0x4400`/`@0x8e00`/`@0xdf00`, `4` unique / `5` total PE codebooks, `338` unique / `463` total bundles) | `77,828` | `d17638632b76deec46199f087cd56d087e9664953eea2d5021b533bdf3d7910d` |
| `sa_frc2.bin` (`C9R`) | `SA_FRC2_0x00` (`1` primary + `2` `w7`-table nested overlays `@0x800`/`@0xe180`, `5` unique PE codebooks, `292` bundles) | `62,084` | `e174eec7d91d840e9cde52a3370637451e22903744e8c1e814bbca1b8472ba3b` |
| Decoder, parser & simulator | `tools/research/zima_dsp_isa.py` (`extract_nested_sub_images`, opt-in `wave4=True` PE VLIW decoder & `ZimaPeVliwSimulator`, `run_e9894_pe_replay_proofs`, CLI `pe-replay-e9894`) | — | — |
| Unit & live test suites | `tests/test_zima_dsp_isa.py` (`24` tests), `tests/test_zima_codec_pe.py` (`7` tests, 100% untouched parity), `tests/test_vcdcodec_phase0.py` (`15` tests) | — | — |
| Live replay receipt (LF) | `artifacts/tests/tier1-vcdcodec-e9894/pe_vliw_replay_receipt.json` | `7,178` | `32de388ca3d9730eed5d0eca4789456d88827f6f72bfc092cdf00e17003fd03c` |

Exact commands:

```powershell
python -m tools.research.zima_dsp_isa pe-replay `
  --sabin-dir firmware/extracted_Update_ILCE6400V200/firmware.tar_unpacked/0700_part_image/dev/nflasha15_unpacked/sabin
python -m tools.research.zima_dsp_isa pe-replay-e9890 `
  --sabin-dir firmware/extracted_Update_ILCE6400V200/firmware.tar_unpacked/0700_part_image/dev/nflasha15_unpacked/sabin
python -m tools.research.zima_dsp_isa pe-replay-e9894 `
  --sabin-dir firmware/extracted_Update_ILCE6400V200/firmware.tar_unpacked/0700_part_image/dev/nflasha15_unpacked/sabin `
  --json artifacts/tests/tier1-vcdcodec-e9894/pe_vliw_replay_receipt.json
python -m unittest tests.test_zima_dsp_isa tests.test_zima_codec_pe tests.test_vcdcodec_phase0 -v
```

## 2. Wave 4 Architectural & PE VLIW Discoveries (`[O]` vs `[I]` vs `[U]`)

All Wave 4 contracts are exposed via explicit opt-in `wave4=True` (`wave4=False` retains 100% bit-for-bit `E3600007`/`E3600009`/`E3600011` regression parity) and every single newly promoted `[O]` entry is live-executed across our 8 unmodified containers (`0` unexecuted Wave 4 `[O]` signatures across all `13,204` corpus DMA bundles):

1. **Nested-Overlay Sub-Image Dispatch (`[O]`, `extract_nested_sub_images`):** Every nested overlay across the 58-container corpus shares the identical `0x40`-byte `SubImage` header (`vec0 = 0x003D`, `w11 = 0x0682`, `isa_class in {0x3442, 0x3452, 0x3453}`, standard DMA segment table). Two deterministic layouts exist across all `97` discovered nested overlays (`55` `0x3442` + `30` `0x3452` + `12` `0x3453`):
   - `table` mode (`w7 > 0` in `sub0` header at `+0x1c`, table spans `sub0.file_offset + w7 .. sub0.file_offset + w6`): `u32[]` offsets relative to `sub0.file_offset` (verified on `sa_tbox.bin` `w7=0x12d80` -> `[@0x4400, @0x8e00, @0xdf00]` and `sa_frc2.bin` `w7=0xf000` -> `[@0x800, @0xe180]`, plus `sa_aed`, `sa_apollo`, `sa_avcd_*`, `sa_avce_*`, `sa_bayes_tracker*`, `sa_drt`, `sa_dtcf`, `sa_motionshot`, `sa_seg`, `sa_staple`, `sa_star`, `sa_udrt`).
   - `concat` mode (`w7 == 0`): overlays concatenated sequentially starting at `sub0.file_offset + sub0.image_length` (verified on `sa_sftfcs.bin` -> `[@0x2da0, @0x6e10]`).
2. **Packed 2x16-Bit SIMD Mode (`[O]`, `L0:op0 ra=8, sb` -> `set_simd16`):** Sets `simd16_mask = vb & 0x3F`; bit `i` switches ALU lane `L_i` into packed 2x16-bit signed/unsigned SIMD (`add`, `sub`, `asr`, `lsr`, `lsl`, `add_shr`, `clamp_asr`, `min`, `max`), broadcasting scalar immediates to both 16-bit lanes. Live-verified bit-exact in `sa_lfnr_*` Core0 K4 (`0x0114`).
3. **AGU Pointer Readback (`[O]`, `L2:op0 ra=2, sb` -> `get_agu_ptr`):** Reads `m0_ptr[sb]` for `sb = 0..3` and `m1_ptr[sb - 4]` for `sb = 4..7`. Live-verified in `sa_sftfcs.bin` nested[1] `cb[2]` K6 (`0x108/0x10c/0x110`).
4. **Packed Signed/Unsigned Clamp-Shift (`[O]`, `L2/L3:op8` -> `clamp_asr`):** `pe_cfg[0]` packs `(min16 << 16) | max16`: `lo_b = s16(pe_cfg[0] >> 16)`, `hi_b = s16(pe_cfg[0] & 0xFFFF) if lo_b < 0 else (pe_cfg[0] & 0xFFFF)`, computing `min(max(s32(Ra) >> (sb & 0x1F), lo_b), hi_b)`. Live-verified bit-exact for both unsigned `[0, 0x3FFC]` (`sa_lfnr_*`) and signed `0xFF80007F -> [-128, +127]` (`sa_sftfcs.bin` nested[0] 3x3 & 5x5 Cb/Cr FIR blur).
5. **New Proven ALU Ops (`[O]`):** `L0/L1:op2` (`cmp_hs_t0`/`cmp_hs_t1`), `L2:op3 ra=0xF` (`neg`), `L1:op4 ra!=0xF` (`cmp_hi_t1`; `ra=0xF` remains fail-closed `[U]` FPU boundary), `L4/L5:op5` (`smuad` dual 16x16 signed multiply-accumulate), `L3:op6` (`sub_sat0` = `max(0, s32(Ra)-s32(sb))`), `L3:op9` (`pack16`), `L4/L5:opA` (`sel_t0`), and shift-by-`>=32` saturation to `0` on `L2/L3` `lsl`/`lsr` (`sa_smod.bin` `cb[3]` K4).
6. **New Proven `srcB` Encodings (`[O]`):** `0x16` (`imm_bc16s` always-signed 16-bit immediate), `0x1B` (`lmem_u16` high/low 16-bit LMEM unpack on even/odd lanes, verified against `sa_frc2.bin` real constant `0x09e004c0`), `0x1C` (`lmem_s16` signed 16-bit LMEM unpack on even/odd lanes), `0x1F` (`#0xffff`).
7. **Complete `CTRL` Priority Matrix (`[O]`, 100.00% of corpus `13,204/13,204` CTRL ops `[O]`):**
   - `0x9` (`br_if_nt0`) / `0xA` (`br_if_t0`): 4-delay-slot high-priority branches that override/cancel any already-pending branch when taken (proven by `sa_frc2.bin` cascade `0x09c`/`0x0ac` exit override).
   - `0xC` (`br_if_nt0_low`) / `0xD` (`br_if_t0_low`): 4-delay-slot low-priority branches that yield when a branch is already pending (`sa_sftfcs`, `sa_smod`, `sa_tbox`).
   - `0xF` (`br_if_t0_imm0`): 0-delay-slot branch when `old_t0 == 1` (`sa_defect`, `sa_smod`, `sa_frc2`).
8. **Unified 3-Bit M0/M1 Delta Table, Negative-Offset Addressing, `ld.2sh`, Direct `M0->M1` Bypass, and `pe_cfg[8] & 2` (`[O]`):**
   - Unified 3-bit delta `{0: idx_reg, 1: LMEM, 2: imm, 3: 2*imm, 4: 4*imm, 5: 1, 6: 2, 7: 4}` across `0x080..0x0FF` (`[Rn+delta]`), `0x100..0x17F` (`[Rn-delta]`), `0x180..0x19F`/`0x380..0x39F` (ptr step), and `0x300..0x31F` (`[ptr+delta]`), plus `0x205` (`[ptr]`) and `0x200` (`[idx_reg]`).
   - `h = 0x6`: `ld.2sh` (signed 2x16-bit dual-reg load); `M1 wsrc = 7`: direct `M0->M1` zero-register bypass (`m0_even`, live-verified bit-exact on `sa_tbox.bin` `cb[2]` 64B & 32-row column memcpy; `M0 wsrc=7` and `M1 wsrc=6` remain fail-closed `[U]`).
   - `pe_cfg[8] & 2` (`L5:agu_cfg r8, #2`) inverts `T1` on odd-register predicated XBAR writeback (`sa_defect`, `sa_smod`).
   - `8` new proven LMEM read encodings (`0x02 [0]`, `0x03 [1]`, `0x07 [R7]`, `0x0C [ptr=R4]`, `0x0D [ptr=R5]`, `0x11 [R2+imm_c]`, `0x12 [R2]`, `0x13 [R2+1]`).

## 3. Live Unmodified Binary Replay Results (8/8 Promoted `SPEC_READY`)

| Container | Shard | Sub-images | Codebooks (uniq/tot) | Bundles Executed (uniq/tot) | Scalar CFG Insns (non-`[O]`) | Cycles | Bit-Exact Independent Reference Proof |
| --- | --- | ---: | ---: | ---: | ---: | ---: | --- |
| `sa_smod.bin` | `C1A` | `1` | `8 / 26` | `482 / 1,499` | `1,807 (0)` | `4,196` | `cb[0]` K4 `memset16`, `cb[3]` K2 3x3 morphological dilation, `cb[3]` K5 4x4 block splat (closes `C1A` containers to `6/6 = 100%`) |
| `sa_lfnr_minna0.bin` | `C9R` | `1` | `4 / 4` | `246 / 246` | `2,074 (0)` | `6,770` | Core0 `memset32` + `SIMD16` LFNR blend `[0, 0x3ffc]`, Core5 2x4 additive delta upsampler, Core1/Core3 full coverage |
| `sa_lfnr_minna1.bin` | `C9R` | `1` | `4 / 4` | `246 / 246` | `2,063 (0)` | `6,770` | Byte-identical PE codebooks (`cb_sha256` match) + independent live execution of all 4 cores |
| `sa_lfnr_zma0.bin` | `C9R` | `1` | `4 / 4` | `246 / 246` | `2,066 (0)` | `6,770` | Byte-identical PE codebooks (`cb_sha256` match) + independent live execution of all 4 cores |
| `sa_defect.bin` | `C9R` | `1` | `5 / 5` | `250 / 250` | `6,597 (0)` | `13,214` | Core0 `0x1800B` zero-fill, Core0/Core1 Bayer 4-subplane scatter + `0x88ff` OOB sink + `0x1fff` sentinel, Core2 linear interp (`1242`) & surrounded `0` fallback |
| `sa_sftfcs.bin` | `C9R` | `3` | `3 / 3` | `315 / 315` | `5,561 (0)` | `7,065` | Primary 3-stage UYVY pyramid + nested[0] 4 Gaussian 3x3/5x5 Y/CbCr FIR blurs (`0xFF80007F`) + nested[1] bilinear upsamplers & 4-tap `smuad` blend |
| `sa_tbox.bin` | `C9R` | `4` | `4 / 5` | `338 / 463` | `3,996 (0)` | `1,403` | `cb[2]` K2 64B zero-reg `M0->M1` (`wsrc=7`) memcpy + K4 32-row strided column memcpy + all 4 unique / 5 total codebooks |
| `sa_frc2.bin` | `C9R` | `3` | `5 / 5` | `292 / 292` | `759 (0)` | `18,503` | `cb[0..3]` Haar cascade (full-pass & early-reject) + `cb[0]` K3 2D affine face rotation warp + `cb[4]` K2 per-feature LUT L1-distance sum (`928`) |
| **Total** | **`C1A`+`C9R`** | **`15`** | **`37 / 56`** | **`2,415 / 3,557`** | **`24,923 (0)`** | **`64,751`** | **100.00% `[O]` across all sub-images & codebooks, `0` missed templates, `0` unknown ops** |

## 4. Corpus Coverage Impact, Maturity Lift, and Honest Boundaries

- **Corpus PE VLIW coverage (`13,204` DMA bundles across `58` SABINs, `wave4=True`):**
  - Fully-`[O]` bundles: `2,955` (`E3600007`) -> `6,563` (`E3600009`) -> **`9,461 / 13,204` (`71.65%`, `+2,898` bundles)**.
  - Zero-`[U]` bundles: `8,676` (`E3600009`) -> **`11,663 / 13,204` (`88.33%`, `+2,987` bundles)**.
  - Per-unit `[O]` breakdown: `CTRL` **`13,204 / 13,204` (`100.00%`)**, `XBAR` **`39,968 / 39,976` (`99.98%`)**, `ALU` `38,548 / 39,565` (`97.43%`), `M0` `2,989 [O] / 1,779 [I] / 40 [U]`, `M1` `2,710 [O] / 1,474 [I] / 19 [U]`, `LMEM` `5,871 [O] / 33 [I] / 798 [U]`.
  - Unexecuted `[O]` signatures across all `13,204` corpus DMA bundles (`E3600007 + E3600009 + E3600012`): **`0`** (`test_e9894_every_wave4_corpus_O_signature_is_live_executed`).
- **Shard & maturity lift (base `4aad81418`, strictly disjoint `items.containers` edits in `C1A` & `C9R` only):**
  - `C1A` containers: `5/6 -> 6/6` (**`100.00% SPEC_READY`**).
  - `C9R` containers: `7/30 -> 14/30` (`46.67% SPEC_READY`).
  - Total `#vcdcodec` containers: `16/58 -> 24/58 SPEC_READY` (`71.03% -> 76.55%`, `+5.52 pp` containers / `+1.10 pp` overall `#vcdcodec`).
  - Zero edits to `C2A`, `C2D`, `coverage.functions`, `coverage.strings`, `items.anchors`, `items.questions`, `#libmpr`, `#uxcscn`, `README.md`, or `research-status.svg`.
- **Honest open boundaries retained at `DECOMPILED` (`[I]`/`[U]` fail-closed):**
  - Scalar FPU opcodes (`0x34mn`/`0x36mn`/`0x38mn`/`0x39mn`) in nested overlays of `sa_bayes_tracker.bin`, `sa_bayes_tracker_edge.bin`, and `sa_seg.bin` (deferred to Wave 5).
  - Hardware JPEG VLD/VLE coprocessor (`pe_cfg[14] in {0x10, 0x20}`) in `sa_jpeg_*`.
  - Remaining vision/NR containers (`sa_aed`, `sa_apollo`, `sa_drt`, `sa_dtcf`, `sa_kknr`, `sa_motionshot`, `sa_staple`, `sa_star`, `sa_sweep_panorama`, `sa_udrt`) containing unproven `L0:op6`/`L4/L5:op4`/`LMEM off_src=0` ops.
  - All `13` Audio/Video-Codec containers (`C2A`/`C2D`) remain untouched in `E3600012` (disjoint partition owned by `E3600011`/`E3600014`).
