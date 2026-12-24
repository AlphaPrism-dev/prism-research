# E3600007: ZIMA SA5 192-Bit PE VLIW Inner ISA, Fail-Closed Simulator, Live NIST Crypto & UYVY Rotation Replays (`#vcdcodec`)

- **Date:** 2026-12-13
- **Area:** `#vcdcodec` — Sony CXD90045 ZIMA SA5 (`0x91130AAA`) SABIN containers
- **Predecessors:** `E3600004` (16-bit ZIMA SA5 scalar RISC ISA & 7 pure-scalar containers), `E3600006` (192-bit 3-plane PE VLIW field boundaries, 32-bit PE stream format, SHA-256 Rosetta Stone anchors, and 2 dead-PE-stub containers)
- **Status:** Verified offline (`[O]` live execution against unmodified canonical `ILCE-6400 2.00` SABIN binaries)

## 1. Inputs, Tooling, and Receipt Identity

| Artifact | Path / Identity | Size (B) | SHA-256 |
| --- | --- | ---: | --- |
| Canonical SABIN corpus | `firmware/extracted_Update_ILCE6400V200/firmware.tar_unpacked/0700_part_image/dev/nflasha15_unpacked/sabin/` (`58` magic `0x91130AAA` containers) | — | — |
| `sa_aes_sha2.bin` | Canonical `nflasha15_unpacked/sabin/sa_aes_sha2.bin` (`SA_AESSH0x01`, `13` embedded PE codebooks) | `54,020` | `8966f450591d7253058d4cbe9146d63831e0da128136c03d7c392ba830b25692` |
| `sa_rotate90.bin` | Canonical `nflasha15_unpacked/sabin/sa_rotate90.bin` (`SA_ROT900x01`, `28` PE bundles) | `3,972` | `f09dab0d882849e105b450be67ee177e401b6bc830f6380adac7a20de83aaca1` |
| Decoder & simulator | `tools/research/zima_dsp_isa.py` (`disassemble_pe_bundle`, `extract_embedded_pe_codebooks`, `ZimaPeVliwSimulator`, `ZimaScalarEmulator.pe_handler`, `run_e9667_pe_replay_proofs`) | — | — |
| Unit & live test suite | `tests/test_zima_dsp_isa.py` (`19` tests) | — | — |
| Live replay receipt (LF) | `artifacts/tests/tier1-vcdcodec-e9667/pe_vliw_replay_receipt.json` | `7,800` | `84d47361697b6153241b4513891492634c7cb1f917e7a94c466eda221e795550` |

Exact command:

```powershell
python -m tools.research.zima_dsp_isa pe-replay `
  --sabin-dir firmware/extracted_Update_ILCE6400V200/firmware.tar_unpacked/0700_part_image/dev/nflasha15_unpacked/sabin `
  --json artifacts/tests/tier1-vcdcodec-e9667/pe_vliw_replay_receipt.json
python -m unittest tests.test_zima_dsp_isa tests.test_vcdcodec_phase0 -v
```

## 2. Refined 192-Bit PE VLIW Microarchitecture (`[O]` vs `[I]` vs `[U]`)

Form the 192-bit template word as `W = plane0 | (plane1 << 64) | (plane2 << 128)`. `E3600007` refines `E3600006`'s `15`-slot `XBAR` + `shft_a..shft_b34` partition into the exact hardware fields proven live by unmodified `sa_aes_sha2.bin` and `sa_rotate90.bin`:

| Bit Slice | Plane Bits | Width | Field | Proven `[O]` Semantics / Boundary |
| --- | --- | ---: | --- | --- |
| `W[191:188]` | `p2[63:60]` | 4b | `CTRL` | `0xB` normal; `0x8` (slot 0) return w/ 3 delay-slot NOPs; `0x1`/`0x4` HW loop A check (4 delay slots); `0x2` HW loop B check (4 delay slots); `0x5` HW loop B check when `loop_a_cnt==0` (4 delay slots); `0x9` branch if `not T0` (4 delay slots); `0xE` branch if `T0` (0 delay slots). Non-slot-0 `0x8` (`jmp_rel`) is `[I]`; other nibbles remain `[U]`. |
| `W[187:124]` | `p2[59:0]`, `p1[63:60]` | 64b | `XBAR[0..15]` | **`16 x 4b` GPR writeback mux for `R0..R15`** (`R0` is `p1[63:60]`, resolving `E3600006`'s `shft_a` top nibble): `0..5`=`L0..L5` (0-cycle), `6`=`M1` load (3-cycle), `7`=`M0` load (3-cycle), `8`=`L0` predicated on `T0`, `0xC`=`L4` predicated on `T1`, `0xF`=disabled. `9,10,11,13` are `[I]` predicated `L1..L5`; `14` is `[U]`. |
| `W[123:121]` | `p1[59:57]` | 3b | `lmem_wsrc` | ALU lane `0..5` supplying write data to `LMEM` (NOP `0`). |
| `W[120:115]` | `p1[56:51]` | 6b | `lmem_wr` | `0x38` disabled (NOP), `0x00` LMEM read (3-cycle latency -> `srcB=0x11`), `0x08` LMEM write, `0x18` pointer/base-set only. Other encodings remain `[U]`. |
| `W[114:111]` | `p1[50:47]` | 4b | `m1_mode` (`h1`) | `0xF` NOP/base-init; `0x0` 32-bit word load; `0x3` unsigned byte load; `0xC` 4-byte dual-register unpacked 2x16-bit load (`R_even=(b3<<16)|b2`, `R_odd=(b1<<16)|b0`, matching 100% of 1,514 corpus dual-reg writes). Other modes remain `[U]`. |
| `W[110:108]` | `p1[46:44]` | 3b | `m0_wsrc` | ALU lane `0..5` supplying store data to `M0` (NOP `0`). |
| `W[107:104]` | `p1[43:40]` | 4b | `m0_mode` (`h0`) | `0xF` NOP/base-init; `0x0` 32-bit word load; `0x3` unsigned byte load; `0x8` byte store; `0xA` 32-bit word store. Other modes remain `[U]`. |
| `W[103:98]` | `p1[39:34]` | 6b | `lmem_rd` | Unified 256-word local scratchpad (`LMEM[0..255]`, mapped to scalar VA `0x00040000..0x000403ff`) address generator: `0x00` NOP; reads (`lmem_wr=0x00`) `[O]` for `0x01` `[imm_c]`, `0x09` `[ptr=imm_c]`, `0x0A` `[ptr=0]`, `0x0F` `[ptr=R7]`, `0x21` `[ptr+imm_c]`, `0x22` `[ptr]`, `0x26` `[base+R6]`, `0x31` `[ptr+=imm_c]`, `0x33` `[++ptr]`, `0x3B` `[--ptr]`; writes (`lmem_wr=0x08`) `[O]` for executed `{0x01,0x09,0x21,0x31,0x33,0x3B}` (`{0x0A,0x0F,0x22,0x26}` `[I]`); ptr-set (`lmem_wr=0x18`) `[O]` for `{0x09,0x0F,0x31}`. |
| `W[97:88]` | `p1[33:24]` | 10b | `M1` | Dual-port AGU/load unit (3-cycle load latency, NOP `0x007`). Proven `[O]` ops: `0x2E7/0x2F6/0x286` (base/sync), `0x2AF/0x300/0x302/0x308/0x380` (`h1=0` word loads), `0x2AF/0x2B7/0x387` (`h1=0xC` 4-byte unpack16 loads; other base regs `[I]`), `0x2E6/0x38D` (`h1=3` byte loads). |
| `W[87:78]` | `p1[23:14]` | 10b | `M0` | Dual-port AGU/load-store unit (3-cycle load latency, NOP `0x007`). Proven `[O]` ops: `0x2EE/0x2FC/0x2B7` (base/ptr), `0x308/0x318` (`h0=0` word loads), `0x2AF/0x2D7/0x2DF/0x385/0x387` (`h0=3` byte loads; other base regs `[I]`), `0x2E7/0x385` (`h0=8` byte stores), `0x380/0x180/0x302` (`h0=0xA` word stores). |
| `W[77:0]` | `p1[13:0]`, `p0[63:0]` | 78b | `L0..L5` | `6 x 13b` specialized ALU lanes (`op4[12:9]`, `ra[8:5]`, `srcB[4:0]`, NOP `0x01F7`). |

### 2.1 Proven `[O]` ALU `srcB` and Lane Opcodes

- **`srcB[4:0]` (`[O]`):** `0x00..0x0F` = `R0..R15`, `0x11` = `LMEM` (3-cycle read port), `0x12` = `imm_a`, `0x13` = `imm_b`, `0x14` = `imm_c`, `0x15` = `(imm_b << 8) | imm_c`, `0x17` = `#0`, `0x18` = `#1`, `0x19` = `#2`, `0x1A` = `#4`, `0x1E` = `#0xFF`. All other `srcB` values remain `[U]`.
- **ALU `op4[12:9]` (`[O]`):**
  - `0x0`: `ra=0xF` `mov(srcB)` (all lanes); `ra=0xA/0xB` on `L2/L3` = `set_loop_{a,b}_{start,cnt}`
  - `0x1`: `L0 (sb=0x17)` `cmpz_t0(Ra)`; `L1 (sb=0x17)` `cmpz_t1(Ra)`; `L2` `addc(Ra, srcB, carry)`; `L3 (ra=0xF)` `pc + disp`; `L4/L5` `and(Ra, srcB)`
  - `0x4`: `L0` `cmp_eq_clrc(Ra, srcB)` (sets `T0 = (Ra == srcB)` and clears `carry`)
  - `0x7`: `L1 (sb=0x17)` `not(Ra)`; `L3 (sb=ra)` `ror16(Ra)`
  - `0x8`: `L1` `add_shr1(Ra, srcB) = (Ra + srcB) >> 1`
  - `0x9`: `L0/L1/L2` `pack16(Ra, srcB) = (Ra << 16) | (srcB & 0xFFFF)`; `L4` `pack8(Ra, srcB) = (Ra << 8) | (srcB & 0xFF)`; `L5` AGU stride/mode config
  - `0xA`: `L0/L1` `xor(Ra, srcB)`; `L2/L3` `lsl(Ra, srcB & 31)`
  - `0xC`: `lsr(Ra, srcB & 31)` (`L0, L2..L5` `[O]`; `L1` `[I]`)
  - `0xD`: `and(Ra, srcB)` (`L0..L3` `[O]`; `L4..L5` `[I]`)
  - `0xE`: `sub(Ra, srcB)` (`L1, L4, L5` `[O]`; `L0, L2, L3` `[I]`)
  - `0xF`: `add(Ra, srcB)` (`L0..L5` `[O]`)
  - All other `(lane, op4)` combinations remain strictly `[U]` and cause `ZimaPeVliwSimulator` to raise `ZimaFault`.

### 2.2 Multi-Codebook Discovery in `sa_aes_sha2.bin`

`extract_embedded_pe_codebooks()` proves `[O]` that `sa_aes_sha2.bin` embeds **13** 3-plane PE VLIW codebooks: `seg[16..21]` hold 6 copies of the `117`-bundle AES-256-CTR codebook (`0x05b70`), and the trailing runtime-DMA overlay region (`0x06668..0x0d304`) holds paired AES (`117`-bundle) and SHA-256 (`73`-bundle, starting at file offset `0x072e0`) codebooks.

## 3. Live Unmodified Binary Replay Proofs (`[O]`)

All replays execute unmodified canonical `ILCE-6400 2.00` bytes inside the fail-closed `ZimaPeVliwSimulator` and `ZimaScalarEmulator` (opt-in `pe_handler`; default `pe_handler=None` still fails closed on `0x0009`/`0x000a`):

### 3.1 `sa_aes_sha2.bin` (`8966f450...`) — Promoted to `SPEC_READY`

- **Static completeness:** `1,304` reachable scalar CFG instructions across `seg[0]` + `seg[1]` (`0` non-`[O]` outside the live-verified `0x03bc`/`0x03d2` `pe_sync`/`pe_exec` trampoline); `117/117` AES bundles executed (`0` unknown ops); `73/73` SHA-256 bundles executed (`0` unknown ops).
- **SHA-256 Direct PE Replay (`0x0284..0x03ac`, `73`-bundle codebook @ `0x072e0`) — 4/4 Bit-Exact NIST FIPS 180-4 PASS:**
  - `""` (`1` block, `802` cycles): `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855`
  - `"abc"` (`1` block, `802` cycles): `ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad`
  - `"abcdbcde...mnopnopq"` (`2` blocks, `1,581` cycles): `248d6a61d20638b8e5c026930c3e6039a33ce45964ff2167f6ecedd419db06c1`
  - `"a" * 1000` (`16` blocks, `12,487` cycles): `41edece42d63e8d9bf515a9ba6932e1c20cbc9f5a5d134645adb5db1b9737ea3`
- **End-to-End Scalar + PE Co-Simulation (`HMAC-SHA256` @ `0x0d9c` -> `SHA256_Init`/`Update`/`Final` -> `0x03bc` trampoline -> PE `0x0284`) — 2/2 Bit-Exact RFC 4231 PASS:**
  - `rfc4231_tc2_jefe_32bkey` (`1,325` scalar steps + `4` PE launches x `802` cycles): `16`-byte output `5bdcc146bf60754e6a042426089575c7` (`HMAC-SHA256-128`) and full `32`-byte `LMEM[8..15]` digest `5bdcc146bf60754e6a042426089575c75a003f089d2739839dec58b964ec3843` match Python `hmac.new(..., sha256)` bit-for-bit.
  - `multiblock_154b` (`1,352` scalar steps + `5` PE launches): `89dd04a967ac8e2b92c279264ca1d290` / `89dd04a967ac8e2b92c279264ca1d2908cd86173cce7c37131126090ec3fa474` match bit-for-bit.
- **AES-256-CTR Direct PE Replay from True Entry `0x001c..0x0274` (`117`-bundle codebook in `seg[16]`) — 12/12 Bit-Exact NIST SP 800-38A F.5.5 PASS:**
  - Verified full & partial block lengths `1, 2, 7, 15, 16, 17, 29, 31, 32, 47, 63, 64` bytes (`466..1,279` cycles, `16`-byte `0xAA` guard bytes intact on every length, proving exact `CTRL=0xE` 0-delay partial-block exit and `M1(h=0xC)` 4-byte dual-reg unpack16 key/IV loader).
- **AES-256-CTR Scalar + PE Co-Simulation (`0x0bee` -> `0x03bc` -> PE `0x001c`) & 128-Bit Carry Wraparound PASS:**
  - `0x0bee` (`37` scalar steps + `1,279` PE cycles) produces the exact `64`-byte NIST SP 800-38A F.5.5 ciphertext.
  - `IV = 0x00000000_ffffffff_ffffffff_ffffffff` across 2 blocks advances `LMEM[0x3c..0x3f]` to `[0x00000001, 0x00000000, 0x00000000, 0x00000001]`, proving `L2:addc` carry propagation across all 4 32-bit counter words.

### 3.2 `sa_rotate90.bin` (`f09dab0d...`) — Promoted to `SPEC_READY`

- **Static completeness:** `466` reachable scalar CFG instructions across all `8` functions (`0` non-`[O]` outside the `0x019c`/`0x01b6` trampoline); `28/28` PE bundles executed (`0` unknown ops).
- **Live UYVY 4:2:2 90-Degree CW & 270-Degree CCW Tile Rotation — 4/4 Bit-Exact PASS (`17,408 / 17,408` bytes):**
  - `16x16_cw_0x001c` (`512` B, `219` cycles), `16x16_ccw_0x007c` (`512` B, `219` cycles), `64x64_cw_0x00dc` (`8,192` B, `3,339` cycles), `64x64_ccw_0x013c` (`8,192` B, `3,339` cycles), including `(0xFF + 0xFF + 1) >> 1` chroma-averaging saturation edge cases.

## 4. Corpus-Wide PE VLIW Decode Coverage & Honest Boundaries (`[U]`)

Across all `13,204` 192-bit PE VLIW bundles (`189` DMA segments, `58` canonical SABIN containers):

| Functional Unit | `[O]` Ops | `[I]` Ops | `[U]` Ops | `[O]` Share |
| --- | ---: | ---: | ---: | ---: |
| `CTRL` (`13,204` bundles) | `12,739` | `53` | `412` | `96.48%` |
| `ALU` (`L0..L5` active) | `26,275` | `3,840` | `9,450` | `66.41%` |
| `LMEM` active ops | `5,116` | `10` | `2,096` | `70.84%` |
| `XBAR16` active writebacks | `37,921` | `2,047` | `8` | `94.86%` |
| `M0` active ops | `449` | `52` | `4,307` | `9.34%` |
| `M1` active ops | `552` | `2` | `3,649` | `13.13%` |
| **Fully `[O]`-decoded bundles** | **`2,955`** | — | **`10,249`** (`[I]`/`[U]`) | **`22.38%`** |

- **Promoted to `SPEC_READY` (`+2`):** `sa_aes_sha2.bin` (`C1B`) and `sa_rotate90.bin` (`C9R`), bringing ZIMA SABIN containers from `9/58` (`66.21%`) to **`11/58` (`67.59%`)**.
- **Honestly retained at `DECOMPILED` (`47/58`):** All remaining active-PE containers — including `sa_bayes_tracker.bin` / `sa_bayes_tracker_edge.bin` (whose `19`-bundle PE kernel is understood, but whose scalar setup `0x109a..0x10d8` uses unproven floating-point opcodes `0x35xx..0x39xx` `[U]`), `sa_dcv.bin`, and video/audio codecs (`sa_avce_*`, `sa_avcd_*`, `sa_jpeg_*`, `sa_aaclc*`, etc.) — remain `DECOMPILED` pending proof of their remaining video/codec `M0`/`M1`/SIMD ALU opcodes and scalar FP opcodes.
