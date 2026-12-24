# E3600006 — ZIMA SA5 192-Bit PE VLIW Bit-Slice Architecture, 32-Bit PE Stream Format, Scalar<->PE Handshake, and Dead-PE-Stub Strict-Bar Proof

- **Date:** 2026-12-13
- **Builds on:** [E3600004](3600004-vcdcodec-zima-sabin-dsp-isa-and-replay.md) (ZIMA SA5 16-bit scalar RISC ISA, SABIN v5 parser, and 5 live binary replay proofs)
- **Inputs (canonical `ILCE-6400 2.00` only; `qemu-cp12` excluded):**
  - `58` magic `0x91130AAA` SABIN v5 containers under `firmware/extracted_Update_ILCE6400V200/firmware.tar_unpacked/0700_part_image/dev/nflasha15_unpacked/sabin/` (`189` top-level PE VLIW segments, `13,204` 192-bit bundles, `3,781` unique bundles).
  - Key Rosetta Stone binaries: `sa_aes_sha2.bin` (`sha256:8966f450591d7253058d4cbe9146d63831e0da128136c03d7c392ba830b25692`), `sa_rotate90.bin`, `sa_dcv.bin`, `sa_jpeg_dec_1core.bin`, `sa_bd_lpcmenc.bin` (`sha256:e57fa76b48843790ca90ab2c4beed12d46dad877c18f3f83031a19ca4f28a450`), `sa_zma_lpcmdec.bin` (`sha256:f2e07ea5d20a17f548f98c595d58f4cbbd6864e5c39f93ddd0e15eabce34039f`).
- **Tools & Tests:**
  - [zima_dsp_isa.py](../../tools/research/zima_dsp_isa.py) (`decode_pe_vliw_bundle`, `extract_pe_vliw_bundles`, `decode_pe_stream_word`, `parse_pe_stream`, `audit_dead_pe_stub_container`, `run_lpcm_binary_replay_proofs`, `audit_pe_vliw_corpus`, CLI `pe-audit`)
  - [test_zima_dsp_isa.py](../../tests/test_zima_dsp_isa.py) (`13` tests including `TestPeVliwAndStreamDecoder` and `test_e9666_pe_vliw_and_dead_stub_audit`)
- **Receipt (LF normalized, verified on-disk SHA-256):**
  - `artifacts/tests/tier1-vcdcodec-e9666/pe_vliw_audit.json` (`7808` B LF, SHA-256 `d005d11302ac839013a2ea294e5c6ca55bca15df00d6e51c983d9742f3049cf6`)

## 1. Scalar<->PE Handshake & Dictionary-Indexed VLIW Architecture (`[O]` / `[I]`)

1. **Codebook-indexed coprocessor model (`[O]`):** The ZIMA SA5 Processing Element (PE) does **not** fetch 192-bit VLIW words sequentially from DRAM. Instead, each PE IMEM segment holds a compact dictionary (codebook) of at most **`128`** unique 192-bit VLIW templates (`max_bundles_per_segment == 128` across all `189/189` segments; maximum reached in `sa_bdro2_bdex.bin:sub0:seg8`), indexed by a **32-bit-per-cycle PE instruction stream** stored in scalar memory (typically `base_va + 0x1c .. trampoline_va`).
2. **`0x000a` / `0x0009` trampoline ABI (`[O]` calling convention / `[I]` hardware sync timing):**
   Every PE trampoline (`PE_TRAMPOLINE_SIG = 0a 00 8f 18`) executes:
   ```text
   pe_sync (0x000a)
   push r8..r14, lr
   nop
   mov r0, r4          ; r0 = 32-bit PE stream entry VA (e.g., sa_aes_sha2: 0x001c AES / 0x0284 SHA-256)
   pe_exec (0x0009)    ; transfer control to 32-bit PE stream at PC = r0; r5..r7 & [sp+4..] carry runtime args
   pop lr, r14..r8
   ret
   ```
   Execution returns from 32-bit PE stream mode to 16-bit scalar mode when the PE stream executes template `0` (`0x00000000`, `CTRL = 0x8`, `PE_SLOT0_PLANES`). Across all **`30`** clean single/primary-bank PE streams (**`5,830`** 32-bit words), **`77/77` (`100.00%`)** return words `0x00000000` are followed immediately by **3 delay-slot PE NOPs** (`3 x 0x01000000`, `idx = 1`, `PE_SLOT1_NOP_PLANES`; `return_epilogue_3nop_bad == 0`).

## 2. Exact 32-Bit PE Instruction Stream Word Format (`[O]` / `[I]`)

Every 32-bit little-endian PE stream word `w` unpacks into five fields:

| Bits | Field | Width | Status | Proven Role |
| --- | --- | :---: | :---: | --- |
| `w[31]` | `sign_flag` | 1b | `[O]` | 9th (sign) bit for signed 9-bit immediates and backward PC-relative branch displacements (`87/87 = 100.00%` of `sign_flag == 1` words across 5,830 stream words have `>= 0x80` in `imm_a`, `imm_b`, or `imm_c`). |
| `w[30:24]` | `template_idx` | 7b | `[O]` | Codebook index `0..127` into `PE_IMEM[idx]`. Matches exact corpus max `128` (`189/189` segments). `0` = return (`slot0`), `1` = NOP (`slot1_NOP`). |
| `w[23:16]` | `imm_a` | 8b | `[O]` | Runtime immediate A (e.g. `32 - r` left-rotate count in SHA-256; branch disp when `L3 == 0x03F2`). |
| `w[15:8]` | `imm_b` | 8b | `[O]` | Runtime immediate B (e.g. `r` right-rotate count in SHA-256; branch disp when `L3 == 0x03F3`). |
| `w[7:0]` | `imm_c` | 8b | `[O]` | Runtime immediate C (e.g. `SHR` count in SHA-256 `sigma0`/`sigma1`; branch disp when `L3 == 0x03F4`). |

### 2.1 FIPS 180-4 SHA-256 Rosetta Stone Proof (`[O]`)
In `sa_aes_sha2.bin` (`0x02f4..0x0338`), all **`12/12`** FIPS 180-4 SHA-256 rotation and shift constants appear verbatim as `(32 - r, r)` pairs in `(imm_a, imm_b)` and right-shift counts in `imm_c`:

| Stream VA | Raw Word | `idx` | `(imm_a, imm_b, imm_c)` | Active Units in `PE_IMEM[idx]` | FIPS 180-4 Function |
| --- | --- | :---: | --- | --- | --- |
| `0x02f4` | `0x1c0b15b2` | 28 | `(11, 21, 0xb2)` | `XB, SH, L0/L1/L5` | `Sigma1` rot21/11 (`32-21, 21`) |
| `0x02f8` | `0x1d1a0600` | 29 | `(26, 6, 0)` | `XB, SH, L0/L1/L2` | `Sigma1` rot6 (`32-6, 6`) |
| `0x02fc` | `0x1e07190f` | 30 | `(7, 25, 15)` | `XB, SH, L1/L2` | `Sigma1` rot25 (`32-25, 25`) |
| `0x0300` | `0x1f1e0000` | 31 | `(30, 0, 0)` | `XB, SH, L1/L2` | `Sigma0` rot2 partial (`32-2=30`) |
| `0x0304` | `0x20130d00` | 32 | `(19, 13, 0)` | `SH, L1` | `Sigma0` rot13 (`32-13, 13`) |
| `0x0308` | `0x210a1600` | 33 | `(10, 22, 0)` | `XB, SH, L1/L3` | `Sigma0` rot22 (`32-22, 22`) |
| `0x031c` | `0x26071900` | 38 | `(7, 25, 0)` | **`SH` ONLY (`0` ALU, `0` M0/M1)** | `Sigma1` pure-shifter rot25 |
| `0x0328` | `0x29190700` | 41 | `(25, 7, 0)` | `XB, SH, L2/L3/L4` | `sigma0` rot7 (`32-7, 7`) |
| `0x032c` | `0x2a0e1203` | 42 | `(14, 18, 3)` | `XB, SH, L2/L3/L4/L5` | `sigma0` rot18 + `SHR 3` |
| `0x0330` | `0x2b0f1109` | 43 | `(15, 17, 9)` | `CTRL=1, XB, SH, L1/L2` | `sigma1` rot17 (`32-17, 17`) |
| `0x0334` | `0x2c0d130a` | 44 | `(13, 19, 10)` | **`SH` ONLY (`0` ALU, `0` M0/M1)** | `sigma1` pure-shifter rot19 + `SHR 10` |
| `0x0338` | `0x2d1a0600` | 45 | `(26, 6, 0)` | **`SH` ONLY (`0` ALU, `0` M0/M1)** | `Sigma1` pure-shifter rot6 |

### 2.2 PC-Relative 9-Bit Signed Branch Target Resolution (`[O]` / `[I]` outlier)
When `bundle.ctrl in {0x9, 0xA, 0xC, 0xD, 0xE, 0xF}` and ALU lane `L3` encodes an immediate selector `0x03F2` (`imm_a`), `0x03F3` (`imm_b`), or `0x03F4` (`imm_c`), computing `disp9 = (imm - 256) if sign_flag else imm` resolves a 4-byte aligned PC-relative target `target = pc + disp9` strictly inside the PE stream in **`166/167` (`99.40%`)** occurrences across the 30 clean streams (for example `sa_jpeg_dec_1core.bin 0x0050..0x0088` forward loop-exit `imm_b = 0x4c, 0x48, ..., 0x14 -> 0x009c` and backward loop back-edge `0x0078: 0x9510dc03 -> 0x0054`; `sa_rotate90.bin 0x0058: 0x900000e0 -> 0x0038`; `sa_dcv.bin 0x0048/0x005c/0x0070 -> 0x0040/0x0040/0x0028`).
- **Honest `[I]` outlier:** The single non-aligned occurrence is `sa_avce_performance_zma.bin:sub0@0x500004a0` (`0x84ff0000`, `CTRL = 0xF`, `L3 = 0x03F2`, `disp9 = -1`). The decoder explicitly marks non-4-byte aligned displacements as **`[I]`** with `branch_target = None` rather than fabricating a branch target.

## 3. Exact 192-Bit 3-Plane PE VLIW Word Bit-Slice Partition (`[O]` boundaries / `[U]` inner opcodes)

Concatenating the three 64-bit little-endian planes `W192 = plane0 | (plane1 << 64) | (plane2 << 128)` (`NOP = 0xbfffffffffffffff_f1c78f000701c3ee_1f70fb87dc3ee1f7`) partitions **all 192 bits with zero gaps**, verified across all `189/189` segments (`13,204` bundles, `3,781` unique):

| Bit Range (`W192`) | Plane Slice | Width | NOP Value | Boundary Status | Inner Opcode Status | Role / Corpus Evidence |
| --- | --- | :---: | --- | :---: | :---: | --- |
| `W[191:188]` | `p2[63:60]` | 4b | `0xB` | `[O]` | `[O]` (`0x8`/`0xB`), `[I]` (cond codes) | Flow control `CTRL`: `0xB` normal (`12,104`), `0x8` return (`242`), flow/branch `(1, 2, 9, 10, 12, 13, 14, 15)`. Values `(0, 3, 4, 5, 6, 7)` occur **`0`** times in `13,204` bundles. |
| `W[187:128]` | `p2[59:0]` | `15 x 4b` (60b) | `15 x 0xF` | `[O]` | `[I]` (port mapping) | 15 crossbar / register-file writeback slots `X0..X14` (`0xF` disabled = `162,707 / 198,060 = 82.15%`; active `0x0..0x7` = `32,582`; `0x8..0xE` = `2,771`). |
| `W[127:98]` | `p1[63:34]` | 30b (`7+6+7+9+1`) | `SA=0x78, SB=0x38, SC=0x78, SD=0x1E0, B34=0` | `[O]` | `[U]` | Barrel-shifter / rotator / immediate-routing unit (`272` shifter-only bundles across corpus; proven standalone in SHA-256 `0x031c`, `0x0334`, `0x0338` with all 6 ALU lanes and `M0`/`M1` at NOP). |
| `W[97:88]` | `p1[33:24]` | 10b | `0x007` | `[O]` | `[U]` | Functional unit `M1` (`4,203` active bundles), 100% bit-profile symmetric with `M0`. |
| `W[87:78]` | `p1[23:14]` | 10b | `0x007` | `[O]` | `[U]` | Functional unit `M0` (`4,808` active bundles), 100% bit-profile symmetric with `M1`. |
| `W[77:0]` | `p1[13:0] \| p0[63:0]` | `6 x 13b` (78b) | `6 x 0x01F7` | `[O]` | `[U]` (`L3` imm sel `[O]`) | Six identical contiguous 13-bit ALU execution lanes `L0..L5` (`[7120, 6593, 7051, 6725, 6326, 6884]` active bundles). `L3` low-3b immediate selector (`0x03F2=imm_a`, `0x03F3=imm_b`, `0x03F4=imm_c`) proven `[O]`; per-bit ALU opcodes remain **`[U]`** and unfabricated. |

## 4. Dead-PE-Stub Strict-Bar Proof & Live Binary Replay (`sa_bd_lpcmenc.bin`, `sa_zma_lpcmdec.bin`)

Across all `58` canonical SABIN containers, `11` containers have a single `pe_0200` DMA segment containing only `2` bundles (`slot0` + `slot1_NOP`). Auditing all `11` under strict fail-closed criteria cleanly separates them into two disjoint classes (`[O]`):

1. **9 Active Runtime-Overlay PE Containers (RETAINED `DECOMPILED`):** `sa_aaclcdec.bin`, `sa_aaclcenc.bin`, `sa_aaclcenc_aaclcdec.bin`, `sa_ac3dec.bin`, `sa_ac3enc_ac3dec.bin`, `sa_dd51enc.bin`, `sa_integdec.bin`, `sa_integenc.bin`, and `sa_zoom_nr.bin` embed `7..21` `slot0_p1` and `31..173` `slot1_nop_p0` runtime-loaded PE VLIW overlay tables inside their DRAM image AND carry `5..29` live `u32` pointer references to their `0x000a`/`0x0009` PE trampoline (`0x5fe007a8..0x5fe022c4`, `0x9e0`). They remain **`DECOMPILED`** honestly.
2. **2 Verified Dead-PE-Stub Pure-Scalar Containers (PROMOTED `DECOMPILED -> SPEC_READY` in `C2D`):**
   - `sa_bd_lpcmenc.bin` (`sha256:e57fa76b...`) and `sa_zma_lpcmdec.bin` (`sha256:f2e07ea5...`) satisfy **all 7 strict criteria**:
     1. Single sub-image with `0` trailing non-fill bytes (`0` nested sub-images).
     2. Sole `pe_0200` DMA segment has `2` empty bundles (`slot0` + `slot1_NOP`, `0` active templates).
     3. `raw_slot0_p1 == 1` and `raw_slot1_nop_p0 == 1` (`0` runtime-loaded overlay PE tables anywhere in the file).
     4. Sole crt0 trampoline at `0x5fe00050` has **`0`** raw `u32` references anywhere in the file.
     5. Low crt0 stream slots `0x5fe00040..0x5fe0004f` contain only empty return + 3x NOP padding (`0x00000000, 3x 0x01000000`).
     6. Fixpoint-expanded scalar CFG (entry `0x5fe00000` + all literal-pool `call`/`jmp` targets: `19` seeds in `sa_bd_lpcmenc.bin`, `20` seeds in `sa_zma_lpcmdec.bin`) decodes **`15,296/15,296 [O]`** and **`57,397/57,397 [O]`** with `I == 0`, `U == 0`, `0` `0x0009`/`0x000a` hits, and `0x5fe00050` unreachable (`2/2 [O]` boot stub).
     7. **Live unmodified binary replay (`ZimaScalarEmulator`):**
        - `sa_bd_lpcmenc.bin` `0x5fe00804` (`ctx_init`, calling unmodified `memset` at `0x5fe04430`): `70` steps, zeroes 20 B poisoned buffer and writes `[1]=0xff, [2]=0x01` (`00ff0100...00`), returns cleanly to sentinel.
        - `sa_zma_lpcmdec.bin` `0x5fe00a30` (`ctx_init`, calling unmodified `memset` at `0x5fe076d8`): `70` steps, zeroes 20 B poisoned buffer and writes `[1]=0xff, [2]=0x01` (`00ff0100...00`), returns cleanly to sentinel.

## 5. `#vcdcodec` Shard Update & Boundaries

- **Shard edited (`items.containers` ONLY):** `docs/vcdcodec-map/shards/C2D_codec_containers_adaptors.json` (`sa_bd_lpcmenc.bin`, `sa_zma_lpcmdec.bin`: `DECOMPILED -> SPEC_READY`). Zero edits to `coverage.functions`, `coverage.strings`, `items.anchors`, `items.questions`, or `#libmpr`.
- **Container weight (`20%`):** `64.83% (7/58 SPEC_READY, 51/58 DECOMPILED)` -> **`66.21% (9/58 SPEC_READY, 49/58 DECOMPILED)`**.
- **Overall `#vcdcodec` (container track alone):** `64.72%` -> **`64.99%`**.
- **Remaining boundary (explicit `[U]`):** Exact per-bit opcode tables inside the 6x13-bit ALU lanes (`W[77:0]`), 2x10-bit `M0`/`M1` units (`W[97:78]`), and 30-bit barrel-shifter/immediate unit (`W[127:98]`), plus `0x0009`/`0x000a` hardware pipeline/DMA timing, remain `[U]` and gate promotion of the remaining `49` active-PE / nested-PE containers.

## 6. Repeatability Commands

```powershell
python -m py_compile tools/research/zima_dsp_isa.py tests/test_zima_dsp_isa.py
python -m tools.research.zima_dsp_isa pe-audit --sabin-dir <canonical-sabin-dir> --json artifacts/tests/tier1-vcdcodec-e9666/pe_vliw_audit.json
python -m unittest tests.test_zima_dsp_isa tests.test_vcdcodec_phase0 -v
python -m tools.research.vcdcodec_dashboard --check --out docs/vcdcodec-map
python -m tools.research.render_vcdcodec_status --check
```
