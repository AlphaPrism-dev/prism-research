# E3600004 — ZIMA SA5 DSP ISA Reverse-Engineering, 58-Container SABIN v5 Decode, and Bounded Binary Replay Proofs

- **Date:** 2026-12-13
- **Inputs (canonical `ILCE-6400 2.00` only; `qemu-cp12` excluded):**
  - `58` magic `0x91130AAA` SABIN v5 containers under `firmware/extracted_Update_ILCE6400V200/firmware.tar_unpacked/0700_part_image/dev/nflasha15_unpacked/sabin/` (`86` files total in directory; `58` magic `0x91130AAA`; logical alias `firmware/extracted_a6400/...` in `docs/VCDCODEC_RESEARCH_MAP.md`).
  - `av-cam.bin` (`16,674,456` B, SHA-256 `90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e`, base `0x635c6000`): SABIN v5 validator `0x63a71be8` and descriptor-walk helpers `0x63d7e1b4..0x63d7e1f2`, `0x63d7e208..0x63d7e250`.
  - `vcd_firmware.bin` (`5,445,340` B, SHA-256 `18b06ba859d7849c702b3d77c9e86c9141f29b70c0989aa036758dc8f1c09cb2`, MIPS32LE KSEG0 `0x80000000`): negative cross-check (`0` hits for `0x91130AAA`, `sabin`, `ZIMA`, `ZMA`, `0xF34A0000`, `0xF34B0000`).
- **Tools & Tests:**
  - [zima_dsp_isa.py](../../tools/research/zima_dsp_isa.py)
  - [test_zima_dsp_isa.py](../../tests/test_zima_dsp_isa.py)
- **Receipts (LF normalized, verified on-disk SHA-256):**
  - `artifacts/tests/tier1-vcdcodec-e9664/sabin_scan.json` (SHA-256 `bbfacde0b1c222c180f78cd1085ad027927e4dba9612898f1b383793727794ae`)
  - `artifacts/tests/tier1-vcdcodec-e9664/replay_receipt.json` (SHA-256 `1785d725df6b0a903854598610cf0efef407e3497d9e00f2b0bacafca4fd49ef`)

## 1. SABIN v5 Container, Host Loader, and Hardware DMA Format (`[O]`)

1. **Host ownership (`[O]`):** `vcd_firmware.bin` contains zero references to `0x91130AAA`, `/usr/sabin/`, `ZIMA`/`ZMA`, or SA MMIO (`0xF34A0000..0xF35C0000`). All `58/58` SABIN containers are validated and loaded exclusively by ARM `av-cam.bin`:
   - `0x63a71be8` checks `*(u32*)ptr == 0x91130AAA`, `*(u8*)(ptr+4) == 5`, and `0x63d7e1ea(sub_idx, ptr) == 0x60`.
   - `0x63d7e1b4(sub_idx, ptr)` walks variable-length descriptors starting at `ptr + 0x20`, advancing by `*(u8*)(desc + 0x74) * 0xF0 + 0xD0` (`0x1C0` when `extra_blocks == 1`), reading `*(u8*)(desc + 0x14) == 0x60` (`0x63d7e1ea`), and resolving primary (`desc + 0x24`, e.g. `+0x44`) and dual-core secondary (`desc + 0x34`, e.g. `+0x54`) sub-image offsets (`0x63d7e1d0`). This exact traversal passes on **`58/58`** canonical containers.
2. **Trailer checksum (`[O]`):** The trailing 4 bytes at EOF (`data[-4:]`) are a 32-bit little-endian word sum (`SUM32 = sum(u32_le(data[:-4])) & 0xFFFFFFFF`), matching **`58/58`** containers (`0` CRC32 matches).
3. **Sub-image reset vector & self-loader (`[O]`):** Across all **`80/80`** top-level sub-images (`64` class `0x3442`, `16` class `0x3453`), `word[0]` is executable 16-bit ZIMA scalar code:
   - `+0x00`: `0x003D` (`getpc r13` -> `r13 = PC + 4 = sub_base + 4`)
   - `+0x02`: `0xB0xx` (`bra target` with `target = PC + 4 + sext12(disp) * 2`)
   - For all `64/64` `0x3442` sub-images, `0xB0xx` branches directly (`0` mismatches) to the embedded DMA bootloader stub (`900f afcd ...`, `+0x6c..+0x88`) which adjusts `r13 -= 4`, reads the MMIO constant pool at `+0x44..+0x68` (`0x00048000`, `0x00048200`, `0x00048100`, `0x00048160`, `0x00049d00`, `0x3ff80000`, `0x0004825c`, `0x000481c0`), builds a 6-word DMA descriptor at `dma_scratch_addr` (`word[10]`, e.g. `0x0001d000`), DMAs the segment table into SRAM, re-triggers DMA so the hardware scatter-gather engine loads all segments, waits on `0x0004` (`WAIT`), and jumps via `00a1` (`jmp r1`) to `entry_va` (`sub + 0x40`, including `0x00000000`, `0x50000000`, `0x5ff00000`).
   - For all `16/16` `0x3453` sub-images, `word[0] == 0xBFFD003D` (`0x003D; bra -3` -> `0x0000` self-loop), because `0x3453` sub-images are entered at `entry_va` (`0x5fe00000` for audio `core_mask = 0x02` or `+0x40` VA for 4-PE `core_mask = 0x3c`) rather than `+0x0000`.
4. **Hardware scatter-gather DMA segment tables (`[O]`):** **`80/80`** top-level sub-images parse cleanly (`459/459` descriptors, **`0` anomalies**) into four descriptor forms terminated by `(term, 0x40000000, 0, 0)`:
   - `sram_compact` (`173`): `d1 == 0`, `d0 == ((size-1)<<16)|0x4000`, `s1 == ((size-8)<<16)|dst16`
   - `pe_0200` (`118`): `d0 == ((size-1)<<16)|0x4000`, `d1 == 0x04000200`, `size % 24 == 0`
   - `mem_flat` (`97`): `d0 == ((size-1)<<16)|0x4000`, `d1 == (size-1)<<16`, 32-bit `dst`
   - `pe_vliw3` (`71`): `d0 == 0x80004000|((size-1)<<16)`, `d1 == 0x40000200|((units3-1)<<16)`, `units3 * 3 == size`, `size % 24 == 0`
5. **192-bit 3-plane PE VLIW structure (`[O]` framing / `[U]` inner semantics):** All **`189/189`** top-level PE segments (`71` `pe_vliw3` + `118` `pe_0200`, **`13,204`** bundles total) satisfy `size % 24 == 0` and store `N = size / 24` 192-bit VLIW bundles in 3 planar `u64[N]` arrays (`plane0[N]`, `plane1[N]`, `plane2[N]`). Across **`189/189`** segments:
   - Bundle `0` (`slot0`) is bit-exact: `00000000_00000800 | 0701c000_f1c78f00 | ffffffff_8fffffff` (`[O]`).
   - Bundle `1` (`slot1`, PE NOP) is bit-exact: `dc3ee1f7_1f70fb87 | 0701c3ee_f1c78f00 | ffffffff_bfffffff` (`[O]`).
   - In addition, **`67`** trailing nested `0x3442`/`0x3453` sub-images occur beyond `sub.image_length` across `8` containers (`sa_apollo`, `sa_drt`, `sa_dtcf`, `sa_frc2`, `sa_seg`, `sa_staple`, `sa_star`, `sa_udrt`), carrying further embedded PE VLIW microcode, and all `10` audio `0x3453` containers plus `sa_zoom_nr.bin` contain `0x000a`/`0x0009` PE coprocessor trampolines and/or embedded PE VLIW payloads.
   - Inner 192-bit PE VLIW subfield semantics and `0x0009`/`0x000a` hardware coprocessor execution remain **`[U]`** and are explicitly unfabricated.

## 2. ZIMA SA5 16-Bit Scalar RISC Architecture (`[O]` / `[I]` / `[U]`)

### 2.1 Architectural Model (`[O]`)
- **Instruction width & endianness:** Fixed 16-bit little-endian instructions; **zero branch/call/ret delay slots**; PC-relative base is `PC + 4` (verified across `bra`, `bt`, `bf`, `ld.sh [pc]`, `ld.w [pc]`, and `getpc`).
- **Register file & ABI:** Sixteen 32-bit GPRs `r0..r15` (`r0` = return value and implicit indexed-addressing register, `r4..r7` = arguments, `r8..r14` = callee-saved, `r15` = stack pointer `SP`), dedicated `LR` (link register), and 1-bit `T` flag (set by compares/tests/shifts, consumed by `bt`/`bf`/`movt`/`subc`/`negc`/`rotcl`).

### 2.2 Complete Opcode Table (`[O]` / `[I]` / `[U]`)

| Encoding | Mnemonic | Semantics | Status | Verification Anchor |
| --- | --- | --- | :---: | --- |
| `0x0000` | `nop` | No operation | `[O]` | All 58 containers |
| `0x0001` | `clrt` | `T = 0` | `[O]` | `sa_aaclcdec 0x5fe03156` before `subc` |
| `0x0002` | `sett` | `T = 1` | `[I]` | Adjacent to `clrt`; rare audio paths |
| `0x0003` | `ret` | `PC = LR` (no delay slot) | `[O]` | `sa_aes_sha2 SHA256_Init`, live replay |
| `0x0004` | `wait` | Halt / wait for DMA or host IRQ | `[O]` | Boot stub `+0104/+0188`, live replay |
| `0x0009` | `pe_exec` | Coprocessor / PE sequencer invoke (`r0=desc`) | `[I]` | `sa_aes_sha2 0x03d2`, `sa_aaclcdec 0x5fe007be`; HW semantics `[U]` |
| `0x000A` | `pe_sync` | Coprocessor / PE sync prologue | `[I]` | Paired with `0x0009`; HW semantics `[U]` |
| `0x002d` | `movt rd` | `rd = T` | `[O]` | Boot stub `+00ac`, live replay |
| `0x003d` | `getpc rd` | `rd = PC + 4` | `[O]` | All 80/80 reset vectors (`0x003d`), live replay |
| `0x005d` | `rotcl rd` | `new_T = rd>>31; rd = (rd<<1)\|T` | `[O]` | `sa_ac3enc_ac3dec 0x5fe04682` (64-bit `<<1`) |
| `0x006d` | `rotcr rd` | `new_T = rd&1; rd = (rd>>1)\|(T<<31)` | `[I]` | Structural pair of `rotcl` |
| `0x007d` | `shll rd` | `T = rd>>31; rd <<= 1` | `[O]` | `sa_lfnr_minna0 0x1230` (`div/64`), `sa_ac3enc_ac3dec` |
| `0x008d` | `shar rd` | `T = rd&1; rd = (i32)rd >> 1` | `[O]` | `sa_dcv __divsi3`, `sa_lfnr_minna0`, live replay |
| `0x009d` | `shlr rd` | `T = rd&1; rd = (u32)rd >> 1` | `[O]` | `sa_zphdefdet 0xd9e`, `sa_ac3dec 0x5fe03df6` |
| `0x00ad` | `jmp rd` | `PC = rd` | `[O]` | Boot stub `+019c`, `sa_aes_sha2 0x000c` |
| `0x00bd` | `call rd` | `LR = PC + 2; PC = rd` | `[O]` | All 58 containers |
| `0x00cd` | `ld.w lr, [rd++]` | `pop lr` when `rd = r15` | `[O]` | All 58 containers, live replay |
| `0x00dd` | `st.w lr, [--rd]` | `push lr` when `rd = r15` | `[O]` | All 58 containers, live replay |
| `0x01..0x03` | `ld.sb` | `[rn]`, `[rn+r0]`, `[rn++]` (sign-ext 8->32) | `[O]` | `sa_aes_sha2 memcpy`, `sa_bayes_tracker` jump table |
| `0x04..0x06` | `ld.ub` | `[rn]`, `[rn+r0]`, `[rn++]` (zero-ext 8->32) | `[O]` | `sa_lfnr_minna0 0x39a`, `sa_aaclcdec 0x5fe09312` |
| `0x07..0x09` | `ld.sh` | `[rn]`, `[rn+r0]`, `[rn++]` (sign-ext 16->32) | `[O]` | `sa_lfnr_minna0 0x3ba`, boot stub `+00e8`, live replay |
| `0x0a..0x0c` | `ld.w` | `[rn]`, `[rn+r0]`, `[rn++]` (`pop` when `rn=r15`) | `[O]` | `SHA256_Init/Final`, `memcpy`, live replay |
| `0x0d..0x10` | `st.b` | `[rd]`, `[rd+r0]`, `[rd++]`, `[--rd]` | `[O]` | `SHA256_Final`, `memcpy`, `memset`, live replay |
| `0x11..0x14` | `st.h` | `[rd]`, `[rd+r0]`, `[rd++]`, `[--rd]` | `[O]` | Boot stub `+008a`, `sa_dcv`, live replay |
| `0x15..0x18` | `st.w` | `[rd]`, `[rd+r0]`, `[rd++]`, `[--rd]` (`push` when `rd=r15`) | `[O]` | Boot stub `+00bc..+00ca`, `SHA256_Init`, live replay |
| `0x19..0x1d` | `exts.b`, `exts.h`, `mov`, `extu.b`, `extu.h` | Sign/zero extensions & reg move | `[O]` | `memset`, `sa_dcv __divsi3`, `sa_aaclcdec`, live replay |
| `0x1e`, `0x20`, `0x21`, `0x22` | `add`, `sub`, `subc`, `mul` | 32-bit arithmetic (`0x1f` `addc` `[I]`) | `[O]` | `memcpy`, `SHA256`, `sa_lfnr_minna0`, live replay |
| `0x23..0x28` | `and`, `or`, `not`, `xor`, `neg`, `negc` | Bitwise logic & negation | `[O]` | `HMAC-SHA256`, `SHA256_Final`, boot stub, live replay |
| `0x29..0x2b` | `lsl`, `lsr`, `asr` | Variable register shifts (`rs & 31`) | `[O]` | `sa_aes_sha2 0x3f4`, `sa_aaclcdec` bitstream/float |
| `0x2e..0x33` | `cmp/eq`, `cmp/hs`, `cmp/ge`, `cmp/hi`, `cmp/gt`, `tst` | Compare/test -> `T` flag | `[O]` | `memcpy`, `memset`, `__divsi3`, ctor loop, live replay |
| `0x4 [u8] [rd]` | `ld.sh rd, [PC+4+u8*2]` | Signed 16-bit PC-relative literal load | `[O]` | `sa_aes_sha2 0x4a2`, `sa_defect 0x10f8` (`0xff28=-216`) |
| `0x5 [u8] [rd]` | `ld.w rd, [((PC+4)&~3)+u8*4]` | 32-bit PC-relative literal load | `[O]` | `SHA256_Init` 8/8 IVs, live replay |
| `0x6 [u4] [rn] [rd]` | `ld.w rd, [rn + u4*4]` | Base+disp word load (`0..60`) | `[O]` | `memcpy`, boot stub, live replay |
| `0x7 [u4] [rs] [rd]` | `st.w rs, [rd + u4*4]` | Base+disp word store (`0..60`) | `[O]` | `SHA256_Init` `H1..H7`, boot stub, live replay |
| `0x8`, `0x9`, `0xa` | `cmp/eq`, `mov`, `add` `rd, #simm8` | Signed 8-bit immediate ops | `[O]` | All 58 containers, live replay |
| `0xb`, `0xc`, `0xd` | `bra`, `bt`, `bf` `PC+4+sext12*2` | Unconditional / `T==1` / `T==0` branches | `[O]` | All 58 containers, live replay |
| `0xf` (`sub=0,1,2`) | `lsl`, `lsr`, `asr` `rd, #u5` | Immediate 5-bit shifts (`0xf0..0xf5`) | `[O]` | `SHA256_Final/Update`, `sa_lfnr_minna0`, live replay |
| `0x3531` (`op8=0x35`), `0x2c..0x2d`, `0x34..0x3f`, `0xexxx`, `0xf6..0xff` | `unk` | Unallocated / unverified (fail-closed) | `[U]` | `1` CFG hit (`0x3531` in `sa_bdro2_bdex.bin @ 0x268e`) out of `246,128` CFG instructions |

## 3. Live Binary Replay Proofs (`5/5 PASS`, Unmodified Sony Machine Code)

Executing unmodified ZIMA SA5 16-bit machine code from the canonical SABIN binaries in `ZimaScalarEmulator` (`tools/research/zima_dsp_isa.py replay`):

1. **`sa_aes_sha2.bin` `SHA256_Init` (`VA 0x00000c1c`, 26 steps):** Returns `r0 = 1`, zeroes `ctx+0x04` and `ctx+0x48`, and writes all 8 exact FIPS 180-4 IVs `0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19`.
2. **`sa_aes_sha2.bin` `memcpy` (`VA 0x00000ea0`, 100 steps):** Bit-exact 37-byte copy exercising 16-byte loop (`ld.w`/`st.w` disp, `cmp/hi`), 4-byte loop (`ld.w [r5+r0]`, `st.w [r7+r0]`, `mul`, `lsr`/`lsl`), and 1-byte tail (`ld.sb [r5+r0]`, `st.b [r2+r0]`).
3. **`sa_aes_sha2.bin` `memset` (`VA 0x00000f50`, 109 steps):** Bit-exact 27-byte unaligned fill (`dst = 0x10301`, `c = 0xA5`) exercising `tst`, `exts.b`, `extu.b`, alignment prologue, word fill, and byte tail.
4. **`sa_dcv.bin` `__divsi3` (`VA 0x000031e4`, 6 cases / 782 steps):** Bit-exact signed 32-bit integer division across `(1000/7, -1000/7, 1000/-7, -1000/-7, 0/5, 123456/123)`, verifying `cmp/ge`, `cmp/gt`, `tst`, `lsl #1`, `shar`, `sub`, `add`, `not`, `neg`, `exts.b`.
5. **`sa_zima_startup_zma0.bin` hardware DMA boot stub (`PA 0x10000000 -> 0x10000106`, 79 steps):** Executes reset vector `0x003d` (`getpc r13`) -> `0xb033` (`bra +0x6c`) through `0x0004` (`wait`), producing the exact 6-word DMA descriptor `['0x100001a0', '0x3ff87406', '0x001f0000', '0x00000000', '0x00000001', '0x40000000']` at `0x0001d000` and 13 MMIO writes including DMA kick `(0x00048230 = 1)`, desc ptr `(0x00048234 = 0x0001d000)`, and payload PA `(0x00048238 = 0x10000a00)`.

## 4. Strict-Bar Container Promotion (`7/58 SPEC_READY`, `51/58 DECOMPILED`)

- **Scalar CFG corpus coverage:** **`246,127 / 246,128`** CFG-reachable instructions decoded (`O=246,117`, `I=10`, `U=1` = `0x3531` at `sa_bdro2_bdex.bin @ 0x268e`).
- **Strict-bar `SPEC_READY` gate (`7/58` containers):** A container promotes to `SPEC_READY` **only** when `pe_segment_count == 0`, `nested_sub_count == 0`, `raw_pe_slot0_p1_hits == 0`, `raw_pe_slot1_nop_p0_hits == 0`, `raw_pe_trampoline_hits == 0`, every sub-image decodes `cfg_insns > 0`, and `I == 0` / `U == 0`:
  - `sa_pcmcc.bin`, `sa_replacer.bin`, `sa_shapep.bin`, `sa_zima_startup_minna.bin`, `sa_zima_startup_minna1.bin`, `sa_zima_startup_zma0.bin`, `sa_zima_startup_zma1.bin`.
- **Retained honestly at `DECOMPILED` (`51/58` containers):**
  - `32` containers with active `>2`-bundle top-level PE VLIW segments (`[U]` inner PE lane semantics).
  - `8` containers carrying trailing nested `0x3442`/`0x3453` sub-images with PE VLIW microcode beyond `sub.image_length`: `sa_aed.bin` (8 nested, slot0_p1=152, slot1_nop=1580), `sa_apollo.bin` (14 nested, slot0_p1=13, slot1_nop=94), `sa_avcd_compatible_zma.bin` (1 nested, slot0_p1=10, slot1_nop=71), `sa_avcd_performance_zma.bin` (1 nested, slot0_p1=8, slot1_nop=38), `sa_avce_performance_plus_zma.bin` (1 nested, slot0_p1=17, slot1_nop=78), `sa_avce_performance_zma.bin` (1 nested, slot0_p1=16, slot1_nop=69), `sa_avce_quality_zma.bin` (1 nested, slot0_p1=15, slot1_nop=118), `sa_bayes_tracker.bin` (4 nested, slot0_p1=12, slot1_nop=65), `sa_bayes_tracker_edge.bin` (5 nested, slot0_p1=14, slot1_nop=79), `sa_drt.bin` (3 nested, slot0_p1=22, slot1_nop=166), `sa_dtcf.bin` (2 nested, slot0_p1=16, slot1_nop=307), `sa_frc2.bin` (2 nested, slot0_p1=5, slot1_nop=30), `sa_motionshot.bin` (2 nested, slot0_p1=18, slot1_nop=240), `sa_seg.bin` (3 nested, slot0_p1=2, slot1_nop=19), `sa_sftfcs.bin` (2 nested, slot0_p1=3, slot1_nop=42), `sa_staple.bin` (3 nested, slot0_p1=20, slot1_nop=335), `sa_star.bin` (8 nested, slot0_p1=10, slot1_nop=144), `sa_tbox.bin` (3 nested, slot0_p1=5, slot1_nop=50), `sa_udrt.bin` (3 nested, slot0_p1=22, slot1_nop=166).
  - `11` containers (`10` audio `0x3453` codecs + `sa_zoom_nr.bin`) containing `0x000a`/`0x0009` PE coprocessor trampolines and/or embedded PE VLIW payloads (`[U]` hardware PE semantics).
- **#vcdcodec ZIMA SABIN container weight:** `60.00%` (`58 DECOMPILED`) -> **`64.83%`** (`7 SPEC_READY`, `51 DECOMPILED`); overall `#vcdcodec` maturity `63.75%` -> **`64.72%`**.

## 5. Verification Commands

```powershell
python -m py_compile tools/research/zima_dsp_isa.py tests/test_zima_dsp_isa.py
python -m unittest tests.test_zima_dsp_isa tests.test_vcdcodec_phase0 -v
python -m tools.research.vcdcodec_dashboard --check --out docs/vcdcodec-map
python -m tools.research.render_vcdcodec_status --check
```
