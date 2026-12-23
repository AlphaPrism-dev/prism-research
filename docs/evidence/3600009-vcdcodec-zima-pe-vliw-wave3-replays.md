# E3600009: ZIMA SA5 192-Bit PE VLIW Wave 3 ISA Expansion, Unified 4-Pointer AGU, and 9-Container Live Replays (`#vcdcodec`)

- **Date:** 2026-12-13
- **Area:** `#vcdcodec` — Sony CXD90045 ZIMA SA5 (`0x91130AAA`) SABIN containers
- **Predecessors:** `E3600004` (16-bit ZIMA SA5 scalar RISC ISA & 7 pure-scalar containers), `E3600006` (192-bit 3-plane PE VLIW field partition & 2 dead-PE-stub containers), `E3600007` (PE VLIW inner ISA, fail-closed simulator, and live `sa_aes_sha2.bin` + `sa_rotate90.bin` replays)
- **Status:** Verified offline (`[O]` live execution against unmodified canonical `ILCE-6400 2.00` SABIN binaries)

## 1. Inputs, Tooling, and Receipt Identity

| Artifact | Path / Identity | Size (B) | SHA-256 |
| --- | --- | ---: | --- |
| Canonical SABIN corpus | `firmware/extracted_Update_ILCE6400V200/firmware.tar_unpacked/0700_part_image/dev/nflasha15_unpacked/sabin/` (`58` magic `0x91130AAA` containers) | — | — |
| `sa_fec_enc32.bin` | `SAFECENC0x01` (`4` identical PE codebooks, `60` templates, `0` nested sub-images) | `16,772` | `5a1695826e55fe7a4c115917b370971e22d2734eeaaed75695ac5ae4d22729d1` |
| `sa_zphdefdet.bin` | `SA_ZPHD20x07` (`6` identical PE codebooks, `41` templates, `0` nested sub-images) | `18,820` | `0403b6faba1e9d1cbddcc26f0e1f05dfaf298aeaad2f0ae24edf7861c793cf47` |
| `sa_dcv.bin` | `SA_DCV__0x02` (`6` identical PE codebooks, `26` templates, `0` nested sub-images) | `18,564` | `2bb2f15f77f989286eb2069be9d948e97ab3156dd66840f8769322544e00e1a7` |
| `sa_nlap.bin` | `SA_NLAP_0x04` (`5` identical PE codebooks, `93` templates, `0` nested sub-images) | `22,276` | `71309c8402aa5f510061c5b835d8e87d8f040fad9e0341e2aebc82990440c500` |
| `sa_cecil.bin` | `SA_CECIL0x05` (`6` identical PE codebooks, `127` templates, `0` nested sub-images) | `36,228` | `ba947a5dd40d015f634e731c1b347e462712edc52afa22d0972a924462b84221` |
| `sa_bayes_tracker.bin` | `SABT____0x07` (`1` primary PE codebook `19` templates + `4` trailing nested sub-images) | `71,044` | `91c39dad2a9b36724e883b3590a46f5aa849dd183a37577e5bdceefdb5f37767` |
| `sa_bayes_tracker_edge.bin` | `SABTEDGE0x01` (`1` primary PE codebook `19` templates + `5` trailing nested sub-images) | `98,180` | `be1b52bdd973b031d40f00116acdba08cd907b245673ed15e6f78bda7f7ef497` |
| `sa_aed.bin` | `SA_AED__0x0E` (`6` primary PE codebooks `37` templates + `8` trailing nested sub-images) | `1,075,588` | `6b5520f19b5784c972945fad77a7d1a9e449c65123ee877ff20507a72be6eef3` |
| `sa_sftfcs.bin` | `SASFTFCS0x02` (`2` primary PE codebooks `85` templates + `2` trailing nested sub-images) | `43,908` | `ddd7df35721ef602454185a8b86ce28b4abbc24d588c1f290332e052f7c45a05` |
| Decoder & simulator | `tools/research/zima_dsp_isa.py` (`ZimaPeVliwSimulator`, `run_e9890_pe_replay_proofs`, CLI `pe-replay-e9890`) | — | — |
| Unit & live test suite | `tests/test_zima_dsp_isa.py` (`20` tests) + `tests/test_vcdcodec_phase0.py` (`15` tests) | — | — |
| Live replay receipt (LF) | `artifacts/tests/tier1-vcdcodec-e9890/pe_vliw_replay_receipt.json` | `7,398` | `a717b08ab70b478efd8a27d750d69b96c8fab318132d87701f14e040674a38d9` |

Exact commands:

```powershell
python -m tools.research.zima_dsp_isa pe-replay `
  --sabin-dir firmware/extracted_Update_ILCE6400V200/firmware.tar_unpacked/0700_part_image/dev/nflasha15_unpacked/sabin
python -m tools.research.zima_dsp_isa pe-replay-e9890 `
  --sabin-dir firmware/extracted_Update_ILCE6400V200/firmware.tar_unpacked/0700_part_image/dev/nflasha15_unpacked/sabin `
  --json artifacts/tests/tier1-vcdcodec-e9890/pe_vliw_replay_receipt.json
python -m unittest tests.test_zima_dsp_isa tests.test_vcdcodec_phase0 -v
```

## 2. Wave 3 Architectural Discoveries (`[O]` vs `[I]` vs `[U]`)

All semantics below were derived from unmodified canonical `ILCE-6400 2.00` SABIN binaries and live-executed across `11` active-PE containers (`2` `E3600007` + `9` `E3600009`, `0` unexecuted corpus `[O]` signatures across all `13,204` corpus bundles):

1. **Universal `XBAR16` Even/Odd Predicate Bank Rule (`[O]`):** For writeback selectors `0x8..0xD` (`L0..L5` predicated writeback), even destination registers (`R0, R2, ..., R14`) predicate on `t0_flag` (`wb_t0`) and odd destination registers (`R1, R3, ..., R15`) predicate on `t1_flag` (`wb_t1`). All `12` `(src, parity)` pairs (`8..13` x `{even, odd}`) are live-executed across `sa_cecil.bin`, `sa_sftfcs.bin`, `sa_zphdefdet.bin`, and `sa_aes_sha2.bin` (`39,968 / 39,976` corpus XBAR ops `[O] = 99.98%`; `XBAR=0xE` stays `[U]` fail-closed).
2. **`L0:op4` & `CTRL=0xE` Disambiguation (`[O]`):** `sa_cecil.bin` disambiguated `L0:op4` from `E3600007`'s `cmp_eq_clrc` into unsigned `cmp_hi_clrc` (`new_t0 = 1 if u32(Ra) > u32(srcB) else 0`, `new_carry = 0`, `L0 = (Ra - srcB) & 0xFFFFFFFF`) and `CTRL=0xE` into `br_if_nt0_imm0` (0-delay-slot branch when `not old_t0`). Both `sa_cecil.bin` and `sa_aes_sha2.bin` (12/12 AES-256-CTR + carry wraparound) pass bit-exact under this single unified semantics.
3. **`p1[56:51]` 3-Bit + 3-Bit Split (`[O]`):** `lmem_op = p1[56:54]` (`0`=RD, `1`=WR, `3`=PTR, `7`=NOP) and `m1_wsrc = p1[53:51]` (`0..5`, ALU lane supplying M1 store data). When `lmem_op == 7` and `lmem_rd == 0`, LMEM is idle while `m1_wsrc` independently drives M1 stores.
4. **Unified 4-Pointer AGU Model for M0 & M1 (`[O]`):** Both M0 (`idx=R1, imm=imm_b`) and M1 (`idx=R0, imm=imm_a`) maintain 4 pointer registers `ptr[0..3]`:
   - `0x280..0x2FF`: `slot = 7 - (m & 7)`, `rn = (m >> 3) & 0xF` -> `ptr[slot] = regs[rn]` plus optional memory op at `[ptr[slot]]` if `h != 0xF` (no post-increment).
   - `0x380..0x39F` (pre-add) / `0x180..0x19F` (pre-sub): `slot = (m >> 3) & 3`, `ssel = m & 7` (`0`: `idx_reg`, `1`: `LMEM`, `2`: `imm`, `5`: `1`, `6`: `2`, `7`: `4`) -> `ptr[slot] +/-= delta`, plus optional memory op if `h != 0xF`.
   - `0x300..0x31F` (indexed): `slot = (m >> 3) & 3`, `isel = m & 7` (`0`: `idx_reg`, `2`: `imm`, `3`: `2*imm`, `7`: `4`) -> memory op at `[ptr[slot] + off]` without modifying `ptr[slot]`.
   - `0x000..0x0FF` (register-direct): `[Rn + off]` (`off=0` for `bit7=0,low3=7`; `+1` for `bit7=1,low3=5`; `+2` for `bit7=1,low3=6`) plus special `M1=0x089 (h1=0)` `ld.w [LMEM+R1]`.
   - Proven `[O]` width/sign modes `h`: `0x0` `ld.w`, `0x2` `ld.sh`, `0x3` `ld.ub`, `0x4` `ld.uh`, `0x5` `ld.2uh` (dual-register), `0x7` `ld.2ub` (dual-register), `0x8` `st.b`, `0x9` `st.h`, `0xA` `st.w`, `0xC` `ld.4ub_unpack16`, `0xF` pointer-only/NOP.
   - Exact live-executed sets `_PE_M0_PROVEN` (`61` pairs), `_PE_M1_PROVEN` (`63` pairs), and `_PE_LMEM_PROVEN` (`25` `(lmem_op, lmem_rd)` pairs) are enforced fail-closed; symmetry generalizations outside these sets stay `[I]` and raise `ZimaFault`.
5. **New Proven `[O]` ALU, LMEM, and CTRL Opcodes:**
   - `op0 (ra=4..7)`: predicated `cmov_{t0,nt0,t1,nt1}` suppressing XBAR writeback when false (`15` live-executed `(lane, ra)` pairs in `_PE_OP0_CMOV_PROVEN`; remaining `9` pairs stay `[I]` fail-closed).
   - `L0/L1:op1`: general `cmp_eq_{t0,t1}(Ra, srcB)`; `L3:op1 (ra=0xF)` accepts both immediates and GPRs.
   - `L2:op2`: `sub_cmp_lt` (`Ra - srcB`, sets `T0 = s32(Ra) < s32(srcB)`); `L3:op2`: `min(s32)`.
   - `L0/L1:op3`: `cmp_ge_{t0,t1}(s32)`; `L3:op3 (ra=0/1)`: `clz32(srcB)` / `clo32(srcB)`.
   - `L2:op4`: `max(s32)`; `L0/L1:op5`: `cmp_gt_{t0,t1}(s32)`; `L2/L3:op5`: `abs_diff = |s32(Ra) - s32(srcB)|`.
   - `L4/L5:op7`: `max(s32)`; `L0/L1:op8`: `add_shr = (s32(Ra) + s32(srcB)) >> pe_cfg[3]` (default `pe_cfg[3] = 1`); `L4/L5:op8`: `min(s32)`.
   - `L4:op9`: `pack8` (`pe_cfg[8]==1` right funnel `(va>>8)|((vb&0xFF)<<24)`, else left `(va<<8)|(vb&0xFF)`); `L5:op9`: `agu_cfg` (`pe_cfg[ra] = srcB`).
   - `L0..L5:opB`: `asr`; `L1:opC`: `lsr` (all 6 lanes now `[O]`); `L4/L5:opD`: signed 32-bit `mul` (correcting `E3600007`'s `[I]` `and` hypothesis on `L4/L5`); `L0,L2,L3:opE`: `sub` (all 6 lanes now `[O]`).
   - `CTRL=0x8` (non-slot-0): `jmp_rel` (4 delay slots); `CTRL=0xA`: `br_if_t0` (4 delay slots).
   - `LMEM`: register-indexed `rd=0x04..0x07` (`[R4..R7]`), `rd=0x0B` (`[ptr=1]`).
   - All unproven ops (`op6`, `L4/L5:opA`, `CTRL=0xC/0xF`, `XBAR=0xE`, unproven `srcB`/M0/M1/LMEM) remain `[I]`/`[U]` and raise `ZimaFault` fail-closed.

## 3. Live Unmodified Binary Replay Proofs (`9` Containers, `507` Unique Templates Executed)

Every kernel ran unmodified firmware bytes extracted directly from canonical `ILCE-6400 2.00` SABINs on `ZimaPeVliwSimulator`, exercising **100% of its primary codebook templates** (`0` unknown ops) against independent pure-Python mathematical/DSP references:

| Container | Primary Codebook | Live-Executed | Total Embedded CBs (`[O]`/Total) | Nested Sub-Images | Verified Algorithm & Result | Strict-Bar Verdict |
| --- | ---: | ---: | --- | ---: | --- | --- |
| `sa_fec_enc32.bin` | `4x60` (`240`) | `60/60` (`100%`) | `1` (`60/60`, `0 U`) | `0` | GF(2^8, `0x11D`) systematic Reed-Solomon `RS(N,N-32)` encoder (`7` vectors incl. `RS(255,223)` + 3-way column-interleaved codewords; `seg[5]` matches `g(x)=prod(x-alpha^i)` bit-exact) | **`SPEC_READY`** |
| `sa_zphdefdet.bin` | `6x41` (`246`) | `41/41` (`100%`) | `1` (`41/41`, `0 U`) | `0` | 1-/2-row strided 16-bit Bayer gather+shift (`3/3`) + 18-sample order-statistic/median finder (`5/5` even/odd parity vectors bit-exact) | **`SPEC_READY`** |
| `sa_dcv.bin` | `6x26` (`156`) | `26/26` (`100%`) | `1` (`26/26`, `0 U`) | `0` | Q9 vertical polyphase FIR filter (`2` output rows x `4` taps x `12` pixels bit-exact) | **`SPEC_READY`** |
| `sa_nlap.bin` | `5x93` (`465`) | `93/93` (`100%`) | `1` (`93/93`, `0 U`) | `0` | 2-plane Bayer Nonlinear Laplacian sharpening filter (5-pt Laplacian, 3-zone luma gain, coring/soft-knee clip, pos/neg overshoot, H 2-tap blend, `[0,4095]<<2`; `8/8` row planes bit-exact) | **`SPEC_READY`** |
| `sa_cecil.bin` | `6x127` (`762`) | `127/127` (`100%`) | `1` (`127/127`, `0 U`) | `0` | 2D affine EIS motion-vector residual evaluator (normalized `(s32 mant, s32 exp)` software FP + weighted squared-error accumulator; `5/5` points bit-exact) | **`SPEC_READY`** |
| `sa_bayes_tracker.bin` | `1x19` (`19`) | `19/19` (`100%`) | `12` (`475/758`, `145 U`) | `4` | Primary kernel: 4-to-2 UYVY nibble packer (`4/4` vectors across `%12 == 0, 4, 8` tails bit-exact) | **`DECOMPILED`** (nested overlays open) |
| `sa_bayes_tracker_edge.bin` | `1x19` (`19`) | `19/19` (`100%`) | `14` (`526/842`, `152 U`) | `5` | Primary kernel: 4-to-2 UYVY nibble packer (`4/4` vectors across `%12 == 0, 4, 8` tails bit-exact) | **`DECOMPILED`** (nested overlays open) |
| `sa_aed.bin` | `6x37` (`222`) | `37/37` (`100%`) | `152` (`3,172/10,805`, `6,317 U`) | `8` | Primary kernel: 2D Q23 affine-warp Q12 bilinear interpolator (`6x4` warp bit-exact) | **`DECOMPILED`** (nested overlays open) |
| `sa_sftfcs.bin` | `2x85` (`170`) | `85/85` (`100%`) | `3` (`213/315`, `65 U`) | `2` | Primary kernel: 3-stage `4x4/4x4/2x2` YUV box-filter pyramid downsampler (`9/9` output planes bit-exact) | **`DECOMPILED`** (nested overlays open) |

All `5` promoted `SPEC_READY` containers also passed full scalar CFG verification (`0 [I]`, `0 [U]` across both `seg[0]` base and `seg[1]` `entry_va`: `384+23`, `1,285+29`, `831+29`, `1,181+27`, `136+23`), `0` trailing nested sub-images, and `100.00% [O]` across every embedded PE codebook (`1,869/1,869` DMA PE bundles). All `E3600007` regression replays (`sa_aes_sha2.bin` SHA-256 4/4, HMAC-SHA256 co-sim 2/2, AES-256-CTR 12/12 + co-sim + 128-bit wraparound; `sa_rotate90.bin` 4/4 UYVY CW/CCW) remain 100% passing on the unified simulator.

## 4. Corpus PE VLIW Decode Coverage & `#vcdcodec` Maturity Impact

Across all `58` canonical SABIN containers (`189` DMA PE segments, `13,204` 192-bit bundles):

- **Fully `[O]`-decoded bundles:** **`2,955 -> 6,563 / 13,204`** (`22.38% -> 49.70%`, `+3,608` bundles)
- **Zero-unknown (`0 [U]`) bundles:** **`8,676 / 13,204`** (`65.71%`)
- **Per-unit `[O]` / `[I]` / `[U]`:**
  - `CTRL`: `12,988 O / 0 I / 216 U` (`98.36% [O]`)
  - `XBAR`: `39,968 O / 0 I / 8 U` (`99.98% [O]`)
  - `ALU`: `35,338 O / 0 I / 4,227 U` (`89.32% [O]`)
  - `LMEM`: `5,543 O / 47 I / 1,112 U` (`82.71% [O]`)
  - `M0`: `1,415 O / 2,310 I / 1,083 U`
  - `M1`: `1,688 O / 2,058 I / 457 U`
- **Zero unexecuted `[O]` invariant:** `test_e9667_every_corpus_O_signature_is_live_executed` proves **`0`** unexecuted corpus `[O]` raw opcode signatures across all `13,204` bundles (`258/258` corpus `[O]` signatures live-executed inside the `11` verified containers).
- **`#vcdcodec` dashboard (`docs/vcdcodec-map/shards/C9R_residue.json` `items.containers` only):**
  - Containers: **`67.59% -> 71.03%`** (`11 -> 16 / 58` `SPEC_READY`; `42 / 58` honestly retained `DECOMPILED`)
  - Overall `#vcdcodec` (on `4e657ade2` base): **`73.44% -> 74.12%` raw** / **`80.36% -> 81.05%` curated active**

## 5. Assumptions, Boundaries, and Next Frontier

- **Hardware boundary:** All executions ran offline against unmodified canonical `ILCE-6400 2.00` SABIN bytes on `ZimaPeVliwSimulator`; no physical camera memory or hardware DSP registers were accessed.
- **Unresolved frontiers (Wave 4):**
  1. Nested overlay sub-images inside `sa_bayes_tracker*`, `sa_aed`, `sa_sftfcs`, and multi-codebook DSP pipelines (`sa_lfnr_minna0/1/zma0`, `sa_kknr`, `sa_spica`, `sa_motionshot`, `sa_sweep_panorama`) introducing new M0/M1 width mode `h=0x6`, AGU encodings (`0x383`, `0x30A`), and remaining `[U]` ALU opcodes (`op6`, `L4/L5:opA`, FP/audio opcodes).
  2. Full scalar+PE co-simulation wrappers for the 5 newly promoted containers beyond direct PE kernel replay.
