# E3600003 - `vcd_firmware.bin` Sony CXD Custom MIPS32LE ISA Reverse Engineering, Unicorn 2.1.4 Hook, and `#vcdcodec` Promotion

- **ID:** E3600003
- **Date:** 2026-12-13
- **Scope:** 100% offline, read-only static analysis and Unicorn `2.1.4` MIPS32LE emulation of `vcd_firmware.bin`. No camera, USB, `/dev/mem`, Ghidra server, or Git remote was touched. No `libmpr` or ZIMA SABIN container states were modified.
- **Evidence Tags:** `[O]` direct observation from binary bytes, disassembly, register dataflow, or live Unicorn execution; `[I]` inference grounded in `[O]`; `[U]` unknown hardware detail not observable offline.

---

## 1. Executive Verdict

All **10,017** non-standard / custom MIPS32LE instruction words across the entire **454,110-word** executable text of `vcd_firmware.bin` (both cores: IMG1 **SPU** `0x80000040..0x8016fd94` and IMG2 **MBP** `0x804e0000..0x8052bc34`) are now **100.00% decoded (`0` remaining unknown instruction words)** (`[O]`).

1. **True ISA settled (`[O]` — closes E9566 §2.2 & §9):** `vcd_firmware.bin` is **Sony CXD Allegrex-derived MIPS32r2LE**, **not** MIPS64. Every instruction that E9566 §2.2 saw decode only in MIPS64 mode (`dadd`, `daddu`, `dsub`, `dmult`, `dclz`, `ldl`, `sdl`) is a Sony CXD / Allegrex 32-bit custom opcode reusing free MIPS64 encoding slots.
2. **Correction to E9566 §6.2 (`0x8007ff00` VBV debit, `[O]`):** Words `0x8007ff40..0x8007ff4c` are Allegrex `max`/`min` clamping both `$a1` (old fullness) and `$v0` (post-debit fullness) into `[0, ceiling]` (`[0, +0x8]`), not MIPS64 `dadd`/`daddu` additions. Live Unicorn `2.1.4` + Python dual-engine proofs confirm exact clamping across negative, in-range, and over-ceiling inputs.
3. **`op=0x3f` (`fn=0x3f`) negative (`[O]`):** Across the entire 5,445,340-byte image, `op=0x3f` has **0 occurrences in executable text** (`2,504` in IMG1 data + `201` in IMG2 data, dominated by `1,784` `0xFFFFFFFF` sentinel words).
4. **Dual-core architecture & SABIN boundary (`[O]`):** `vcd_firmware.bin` packs two distinct MIPS32LE firmware images:
   - **IMG1 / SPU** (`0x80000040..0x8016fd94`, `$gp = 0x802f2920`, `Spu_SYS`, `../BSP/FPGA_IMOLA/spu_isr.cxx`): uses Sony Allegrex `mtic`, `mfic`, `halt`, `madd`, `msub`, `max`, `min`, `wsbw`.
   - **IMG2 / MBP** (`0x804e0000..0x8052bc34`, `$gp = 0x80538bec`, `Dump_Mbp`, `../../Mbp/Enc/AVC/enc_avc_mbl_ucp_cmn.h`): uses Sony Allegrex `halt`, `madd`, `msub`, `max`, `min` plus MBP User-Coprocessor (UCP) local hardware register bus instructions (`ucp_rd`, `ucp_wr`, `ucp_wait`).
   - **SABIN negative (`[O]`):** `0` hits for `0x91130AAA`, `sabin`, `ZIMA`, or `ZMA` in `vcd_firmware.bin` (cross-verified with `@vcd-zima-dsp`; all 58 SABIN v5 containers are loaded by ARM `av-cam.bin` at `0x63a71be8`).
5. **Strict-bar `#vcdcodec` promotion (`63.75 % -> 68.14 %`, `+4.39 pp`):**
   - **Functions (`+490` dual-engine verified, `0` Unicorn mismatches):** `+266 SPEC_READY` (now `2,880`), `+224 DECOMPILED` (now `905`), `LOCATED` `6,398 -> 5,908`, `UNMAPPED` `2,071` preserved honestly (`2,062` are Phase-0 `addiu $sp, $sp, +imm` epilogue artifacts). `241` of the `490` newly verified functions actively execute CXD custom opcodes.
   - **Strings (`+870` live Unicorn `SPEC_READY`):** `1,074` strings live-verified in Unicorn `2.1.4` (up from `204`), `137` `DECOMPILED`, `662` `LOCATED`, `64` `UNMAPPED` (`49.82 % -> 68.23 %`).
   - **SABIN containers:** `58 DECOMPILED` (`60.00 %`), untouched.

---

## 2. Input Identity and Toolchain (`[O]`)

| Property | Value |
| --- | --- |
| Firmware image | `firmware/extracted_Update_ILCE6400V200/firmware.tar_unpacked/0700_part_image/dev/nflasha15_unpacked/codec/vcd_firmware.bin` |
| SHA-256 | `18b06ba859d7849c702b3d77c9e86c9141f29b70c0989aa036758dc8f1c09cb2` |
| Size / Base / Version | `5,445,340` B, KSEG0 `0x80000000..0x805316dc`, `SW_VER_12_21_31_0` |
| Static index | `artifacts/analysis/vcdcodec-map/vcdcodec_map.sqlite` (`11,764` candidate functions, `1,937` strings) |
| Tools | `tools/research/cxd_mips32_isa.py`, `tests/test_cxd_mips32_isa.py`, Capstone `5.0.7`, Unicorn `2.1.4` |
| Pinned ledger | `docs/vcdcodec-map/mips-cxd-isa-index.json` + `docs/vcdcodec-map/mips-cxd-isa-01.jsonl` (`490` rows, `< 1.4 MiB`) |
| Receipt | `artifacts/tests/tier1-vcdcodec-e9663/receipt.json` |

---

## 3. Exhaustive Custom Opcode Corpus (`454,110` Text Words, `0` Remaining Unknowns)

Excluding the 64-byte image header (`0x80000000..0x80000040`, containing `SW_VER_12_21_31_0` at `0x80000010`) and two identical 264-byte (8 B bitmask + 256 B lookup) RTOS tables embedded inside text (`0x800046ac..0x800047b4` in SPU and `0x804e076c..0x804e0874` in MBP, starting with `0x08040201`, `0x80402010`, which account for all 27 remaining Capstone-rejected words in each core), every single word across `454,110` text words decodes cleanly:

- Standard Capstone MIPS32LE valid words: **444,093**
- Sony CXD custom MIPS32LE words: **10,017** (including 4 `0x70000000` `halt` words that stock Capstone misdecodes as `madd $zero, $zero`)
- Remaining unexplained words: **0** (`0.000%`)

| # | Encoding | Mnemonic | IMG1 (SPU) | IMG2 (MBP) | Total | Delay Slot | Semantics & Grade |
| --- | --- | --- | ---: | ---: | ---: | ---: | --- |
| 1 | `op=0x1c, rs=0, rt, rd=0, sa=0, fn=0x26` | `mtic rt` | 6,117 | 0 | 6,117 | 0 | `[O]` Write interrupt control (`IC = GPR[rt]`); `[I]` Allegrex `MTIC` (`bit 0 = IE`). `mtic $zero` (2,223x) disables IRQs; `addiu $v0,$zero,1; mtic $v0` (2,011x) enables IRQs; `nop; nop` hazard barrier follows 2,773x. |
| 2 | `op=0x1c, rs=0, rt, rd=0, sa=0, fn=0x24` | `mfic rt` | 550 | 0 | 550 | 0 | `[O]` Read interrupt control (`GPR[rt] = IC`); `[I]` Allegrex `MFIC`. 550/550 (100%) immediately followed by `sw rt, off($sp)` before `mtic $zero; nop; nop` critical section and later `lw; mtic` restore (e.g. `0x8016fba4..0x8016fbd4`). |
| 3 | `op=0x1c, rs=0, rt=0, rd=0, sa=0, fn=0x00` (`0x70000000`) | `halt` | 3 | 1 | 4 | 0 | `[O]` CPU idle/exception halt (`0x80000200`, `0x80002200`, `0x80004524`, `0x804e05e4`); `[I]` Allegrex `HALT`. At `0x80004504..0x8000453c` & `0x804e05c4..0x804e05fc`, enables COP0 Status IE bit 0, executes `0x70000000; nop; nop`, then polls wakeup counter. Stock Capstone misdecodes as `madd $zero,$zero`. |
| 4 | `op=0x00, rs, rt, rd=0, sa=0, fn=0x1c` | `madd rs, rt` | 378 | 199 | 577 | 0 | `[O]` Signed multiply-accumulate into `LO` (`mtlo`/`mult` -> `madd` -> `mflo`, e.g. `0x80005a7c..88` stride indexing `$s4 + i*0xa20`, `0x80114e40..64` 4-term dot product, `0x8052b570..84` ring-buffer end); `[I]` full 64-bit `(HI:LO) += s32(rs)*s32(rt)` matching Allegrex `MADD` (0 sites read `HI` after `madd`). |
| 5 | `op=0x00, rs, rt, rd=0, sa=0, fn=0x2e` | `msub rs, rt` | 5 | 7 | 12 | 0 | `[O]` Signed multiply-subtract from `LO` (all 12/12 sites preceded by `mtlo` and followed by `mflo`, e.g. `0x80519e00..1c` conditional wraparound `LO = t4 - a1*t2` and `0x80158bf8..c10`); `[I]` full 64-bit `(HI:LO) -= s32(rs)*s32(rt)` matching Allegrex `MSUB`. |
| 6 | `op=0x00, rs, rt, rd, sa=0, fn=0x2c` | `max rd, rs, rt` | 158 | 275 | 433 | 16 | `[O]` Signed 32-bit maximum: `GPR[rd] = (s32(rs) >= s32(rt)) ? rs : rt`. Proved signed by clamping pairs (`0x8002a7e8..800`: `max(v0,-128)` + `min(v0,127)` + `seb`; `0x805227d4..ec`: `max(-a1,a0)` + `min(a1-1,t3)`; `0x8007ff40..4c`: `[0, ceiling]`). Exact Allegrex `MAX`. |
| 7 | `op=0x00, rs, rt, rd, sa=0, fn=0x2d` | `min rd, rs, rt` | 135 | 260 | 395 | 25 | `[O]` Signed 32-bit minimum: `GPR[rd] = (s32(rs) <= s32(rt)) ? rs : rt`. Proved signed by same clamping pairs (`0x8002a7f8`, `0x805227ec`, `0x8007ff48..4c`, `0x80047ac4..b44`). Exact Allegrex `MIN`. |
| 8 | `op=0x1f, rs=0, rt, rd, sa=0x03, fn=0x20` | `wsbw rd, rt` | 4 | 0 | 4 | 0 | `[O]` 32-bit word byte-swap (`GPR[rd] = bswap32(GPR[rt])`). All 4 sites (`0x80061820`, `0x800618cc`, `0x8007911c`, `0x800791c0`) load `0x494d4944`, run `wsbw $a0,$a0` alongside `wsbh $v1,$v1`, and store big-endian FourCC `"IMID"` (`0x44494d49`). Exact Allegrex `WSBW`. |
| 9 | `op=0x1a, rs=7, rt, imm12` (`imm & 0xf000 == 0`) | `ucp_rd rt, reg12` | 0 | 498 | 498 | 3 | `[O]` Writes GPR `rt` from local hardware register `imm12` (`122` unique indices `0x000..0xc23`, e.g. `0x804e1ad0` reads `0x010` and masks `1<<(a0-8)`; `0x804fb034`/`0x805292ec` poll `0x401` bit 0). `[I]` MBP UCP bus read reusing MIPS64 `LDL` slot. `[U]` Silicon register definitions & side effects. |
| 10 | `op=0x2c, rs=7, rt, imm12` (`imm & 0xf000 == 0`) | `ucp_wr rt, reg12` | 0 | 1,373 | 1,373 | 51 | `[O]` Reads GPR `rt` and writes local hardware register `imm12` (`334` unique indices `0x000..0xd03`, `64` overlap `ucp_rd`, e.g. `0x804e1acc` writes `0x010` immediately before `0x804e1ad0` reads it; `0x804f76fc` streams 16 packed words to `0x493`). `[I]` MBP UCP bus write reusing MIPS64 `SDL` slot. `[U]` Silicon register definitions. |
| 11 | `op=0x1a, rs=0, rt=0, imm=0x6000\|reg12` | `ucp_wait reg12` | 0 | 54 | 54 | 0 | `[O]` No GPR operand (`rs=rt=$zero`); exactly 5 unique encodings (`0x63d0`, `0x6401`, `0x6408`, `0x6409`, `0x6901`), each immediately preceding `ucp_rd` of result registers in the same hardware block (`0x6901` -> `0x905/90f/90b`, `0x6409` -> `0x440/441/442`, `0x63d0` -> `0x3d1`). `[I]` Hardware ready/sync wait on UCP reg `reg12`. `[U]` Exact hardware stall condition. |

### 3.1 Additional Architectural Observation: `CP0 $22` (`[O]` / `[I]`)

Standard MIPS32 `mfc0 rt, $22, 0` occurs **541** times in `vcd_firmware.bin` and is consistently compared against byte-sized core/processor IDs loaded via `lbu` (e.g., `0x80005a24`, `0x80008170`), matching Sony Allegrex `CP0_CPU_ID` (`$22`).

### 3.2 Per-Function Decode Impact (`11,751` Code-Region Candidates)

- Candidate functions with zero unknown words **before** `cxd_mips32_isa`: `10,324 / 11,751`
- Candidate functions with zero unknown words **after** `cxd_mips32_isa`: **`11,749 / 11,751`** (**`+1,425`** newly 100%-decoded functions; the only 2 remaining are the two `addiu $sp,$sp,4` candidates at `0x800046a8` and `0x804e0768` whose trailing span covers the two 264-byte RTOS bit-lookup tables).

---

## 4. Live Unicorn 2.1.4 + Python Dual-Engine Proofs (`[O]`)

All 7 custom-opcode anchor proofs pass with exact agreement between `run_cxd_mips_py` and `UnicornCxdMipsRunner` (`python -m tools.research.cxd_mips32_isa verify-anchors`):

1. **`0x8007ff00` (E9566 VBV debit, `2x max`, `2x min`):**
   - `old=850, debit=300, ceiling=1000` -> `+0x2c = 850`, `+0x30 = 150`
   - `old=-50, debit=300, ceiling=1000` -> `+0x2c = 0`, `+0x30 = 0`
   - `old=1500, debit=300, ceiling=1000` -> `+0x2c = 1000`, `+0x30 = 800`
2. **`0x80006c04` (SPU critical-section counter, `2x mtic`):** `a0=0` -> `v0=0x0`, final `IC=1`.
3. **`0x80114e30` (SPU 4-term dot product + 32 KiB align, `3x madd`):** `[100,200,300,400,50,60,70,80]` -> `v0 = 0x28000` (`(148600 + 0x400 + 0x7fff) & ~0x7fff`).
4. **`0x80158bf8` (SPU `msub` helper, `1x msub`):** `a2=2, a3=1000, +0x1a0=150, +0x1a4=50` -> `v0 = 600`.
5. **`0x80061814..0x80061820` (SPU `wsbw` FourCC slice, `1x wsbw`):** `0x494d4944` -> `$a0 = 0x44494d49` (LE bytes `"IMID"`).
6. **`0x804e1ad0` (MBP `ucp_rd 0x010`):** Fail-closed (`ucp_blocked_reg = 0x010`) when `ucp_strict=True` with no register config; with explicit `ucp_regs={0x010: 0x0014}` and `a0=10`, returns `v0 = 0x4`.
7. **`0x80000200` (Allegrex `halt` vector):** Both Unicorn and Python stop fail-closed with `halted=True` / `"HALT"`.

### 4.1 Unicorn 2.1.4 MIPS32 Delay-Slot Hook Finding (`[O]`)

During dual-engine verification, attaching `UC_HOOK_MEM_WRITE` on Unicorn `2.1.4` MIPS32LE caused a reproducible TCG bug on stores inside branch delay slots (e.g., `0x80007d18: beqz $a2, 0x80007d48; 0x80007d1c: sw $a3, ($v1)` raised a spurious `INTR_20` on the subsequent `jr $ra`, causing 203 false mismatches). Replacing `UC_HOOK_MEM_WRITE` with delay-slot-safe store-page tracking inside `UC_HOOK_CODE` reduced dual-engine mismatches from `203` to **`0 / 490`**, covered by a dedicated synthetic regression test (`test_delay_slot_store_does_not_corrupt_unicorn_state`).

---

## 5. `#vcdcodec` Promotion & Strict-Bar Dashboard Results (`63.75 % -> 68.14 %`)

| Metric | Weight | Before (E3600002) | After (E3600003) | States (After E3600003) |
| --- | ---: | ---: | ---: | --- |
| address-pinned anchors | 15% | 100.00 % | 100.00 % | `SPEC_READY: 7` |
| ZIMA SABIN containers | 20% | 60.00 % | 60.00 % | `DECOMPILED: 58` (untouched) |
| Phase-0 research questions | 15% | 100.00 % | 100.00 % | `SPEC_READY: 12` |
| candidate MIPS32 functions | 30% | 39.29 % | **41.65 %** | `SPEC_READY: 2,880 (+266)`, `DECOMPILED: 905 (+224)`, `LOCATED: 5,908 (-490)`, `UNMAPPED: 2,071` |
| NUL-terminated strings | 20% | 49.82 % | **68.23 %** | `SPEC_READY: 1,074 (+870)`, `DECOMPILED: 137`, `LOCATED: 662`, `UNMAPPED: 64` |
| **Overall `#vcdcodec` maturity** | **100%** | **63.75 %** | **68.14 %** | **`+4.39 pp`** |

- **Function promotion discipline:** Every row in `mips-cxd-isa-01.jsonl` (`490` rows, disjoint from E0887 and E3600002, `0` Unicorn mismatches) passed `>= 2` profiles in BOTH `run_cxd_mips_py` and `UnicornCxdMipsRunner` with `ucp_strict=True` and preserved `$sp`/`$s0..$s7`/`$fp`. `SPEC_READY` (`266` rows, including E9566 `0x8007ff00` in `C2E`) required static CXD-aware pure-DAG closure (zero `jalr`, zero MMIO, zero UCP, zero `halt`). `241` of the `490` functions actively execute CXD custom opcodes (`mtic`: 160, `mfic`: 127, `madd`: 56, `max`: 18, `min`: 14, `wsbw`: 4, `msub`: 2).
- **String promotion discipline:** Scanning real function boundaries (without splitting at `addiu $sp,$sp,+imm` epilogues) found `1,211` `lui + addiu/ori` string materializations; `1,074` straight-line slices (`<= 16` instructions, zero intervening branches) were executed live in `UnicornCxdMipsRunner.verify_string_slice` and verified to produce the exact string VA in the destination GPR without pre-loading the answer.
- **`UNMAPPED` residue (`2,071` functions in `C9R`):** Preserved honestly. `2,062` of the `2,071` are Phase-0 `addiu $sp,$sp,+imm` epilogue artifacts rather than true function entries.

---

## 6. Assumptions, Open Boundaries, and Next Boundary

1. `[U]` **MBP UCP hardware register map (`0x000..0xd03`):** The instruction encodings (`ucp_rd`, `ucp_wr`, `ucp_wait`) and GPR dataflow are observed/inferred, but the exact silicon hardware semantics of individual MBP accelerator registers (`0x010`, `0x3c0`, `0x401`, `0x490..0x493`, `0x901..0x917`, etc.) remain unknown offline. `UnicornCxdMipsRunner` and `run_cxd_mips_py` therefore fail closed (`ucp_strict=True`) whenever a function touches an unconfigured UCP register.
2. `[I]` **Allegrex `IC` bitfield beyond bit 0 (`IE`):** `mfic`/`mtic` preserve the full 32-bit `IC` word across save/restore pairs; any hardware-specific interrupt-priority or mask bits beyond bit 0 (`0`=disable, `1`=enable) are not observable offline.
3. **Next boundary:** Supplying real captured/emulated vtable objects and MBP UCP register contracts (and resolving ZIMA SABIN DSP microcode on the sibling `@vcd-zima-dsp` track) to advance the remaining `LOCATED` stateful/vtable functions and `58` SABIN containers.

---

## 7. Repeatability

```powershell
python -m py_compile tools/research/cxd_mips32_isa.py tools/research/vcdcodec_mips_replay.py tests/test_cxd_mips32_isa.py
python -m tools.research.cxd_mips32_isa corpus --vcd <path-to-vcd_firmware.bin>
python -m tools.research.cxd_mips32_isa verify-anchors --vcd <path-to-vcd_firmware.bin>
python -m tools.research.vcdcodec_dashboard --check --out docs/vcdcodec-map
python -m tools.research.render_vcdcodec_status --check
python -m unittest tests.test_cxd_mips32_isa tests.test_vcdcodec_phase0 tests.test_vcdcodec_mips_replay tests.test_vcdcodec_deep_verify -v
```
