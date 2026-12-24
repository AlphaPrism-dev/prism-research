# E3600010 - `#vcdcodec` Wave 3 Concolic Vtable/UCP FIFO-Ready Dual-Engine Replay, Strict Fall-Through `REC_DAG_V2`, and Live Unicorn String Ceiling

- **ID:** E3600010
- **Date:** 2026-12-13
- **Scope:** 100% offline, read-only static analysis and live Unicorn `2.1.4` MIPS32LE emulation of canonical ILCE-6400 2.00 `vcd_firmware.bin` building strictly additively on `E0887`, `E3600002`, `E3600003`, `E3600005`, and `E3600008` (branched from verified Wave 2 tip `4e657ade2eda8656a3c5cc36eae20aac7983afb2`). Zero edits to `items.containers`, `items.anchors`, `items.questions`, `C1A..C2E`, `#libmpr` files, or global `README.md`/`research-status.svg`.
- **Evidence Tags:** `[O]` direct observation from canonical binary bytes, disassembly, or live Unicorn execution; `[I]` inference grounded in `[O]`; `[U]` unverified external hardware detail not observable offline.

---

## 1. Executive Verdict

1. **Concolic Dual-Engine Unicorn `2.1.4` + Python Replay with `[O]` UCP FIFO-Ready Split & Real `.rodata` Vtables (`+271` `LOCATED -> DECOMPILED`, `0` Mismatches, `[O]`):**
   - Extended `tools/research/cxd_mips32_isa.py` with opt-in `ucp_fifo_ready_regs: frozenset[int] = frozenset()` (default empty, 100% backward compatible) to model the `[O]`-observed Sony CXD UCP FIFO write/status-read split: `ucp_wr` to a ready-poll register pushes the 32-bit payload into `ucp_writes` without clearing bit 0 ready status for subsequent `ucp_rd; andi 1; beqz loop` polls (`34` `[O]`-proven registers in `READY_BIT0_UCP_REGS`), while `ucp_strict=True` continues to fail closed on any undeclared UCP register ID.
   - Added `[O]` MMIO ready register `0xbf072010 = 2` (observed at `0x8010b200..0x8010b228`: `lw $v0, 0x2010(0xbf070000); andi $v0, $v0, 2; bnez $v0, ready` before writing `0xbf072000`).
   - Built an iterative concolic taint/patch solver (`tools/research/vcdcodec_e9891_promote.py`) over KSEG0/KSEG1 RAM loads (`0x802F0000..0x84000000`, `0xA02F0000..0xA4000000`) and `$a0..$a3` argument registers that repairs null-dereference (`RD_FAIL`/`WR_FAIL`), divide-by-zero (`DIV0`), bad indirect calls (`JALR_BAD` -> patches parent struct/`SBSS_POOL` pointers with unmodified `.rodata` vtables from all `287` discovered vtables), and SPU/MBP `assert()` branch guards (`0x80006cec`, `0x804e11ec`, `0x80119868`, `0x80529cd4`) without fabricating code stubs or silent-zero returns.
   - Every promoted live function passed BOTH `run_cxd_mips_py` AND live Unicorn `2.1.4` `UnicornCxdMipsRunner` across `>= 2` distinct concrete `(args, patches)` profiles with **`0` Unicorn mismatches** and **`0` artifact overlap**:
     - **`137` `CXD_CONCOLIC_REPLAY` (`L -> D`)**
     - **`128` `CXD_CONCOLIC_UCP` (`L -> D`)**
     - **`6` `CXD_CONCOLIC_VTABLE` (`L -> D`)**
     - All `271` rows are strictly capped at **`DECOMPILED`**, never `SPEC_READY`.
2. **Strict ABI-Balanced Pure-CPU `REC_DAG_V2` Closure (`+417` `SPEC_READY`: `390 D -> S`, `27 L -> S`, `[O]`):**
   - Extended strict pure-CPU closure (`0` `jalr`, `jr != $ra`, CP0, UCP, MMIO, `mtic`, `mfic`, `halt`, `sdbbp`, `syscall`, `break` across the entire span `[va..real_end[va])`, `IC == 1`) with two `[O]`-proven GCC MIPS32 codegen patterns:
     - **Hoisted prologues:** GCC schedules `lui`/argument setup before `addiu $sp, $sp, -frame` at instruction index `0..5`, preserving exact ABI-balanced `$sp` restoration (`+257 D -> S`, `+19 L -> S`).
     - **Pure-CPU fall-through thunks:** `frame == 0`, zero `$sp` or callee-saved (`$s0..$s7`, `$fp`, `$ra`) writes, zero `jal`/`jr`/tail `j`, falling straight into a `SPEC_READY`/closed target at `real_end[va]` (`+133 D -> S`, `+8 L -> S`).
   - Full-span opcode audit in `tests/test_vcdcodec_e9891_promote.py` re-verifies `0` disallowed instructions across all `417` `SPEC_READY` rows.
3. **Live Unicorn `2.1.4` Fall-Through String Verification & Honest Forensic Ceiling (`1,452 -> 1,469 SPEC_READY`, `+17`, `[O]`):**
   - Executed unmodified `vcd_firmware.bin` conditional branch fall-through `lui` + `addiu` sites in live Unicorn `2.1.4` (`17` `BR_FALLTHROUGH_ADDIU`), verifying exact register value (`reg[rt] == str_va`) and NUL-terminated guest RAM bytes -> **`1,469 / 1,937` (`75.84 %` exact `SPEC_READY`, `81.05 %` weighted metric)**.
   - Forensic census of all `468` remaining non-`SPEC_READY` strings (`404 LOCATED + 64 UNMAPPED`): **`425`** are exact text duplicates of already live-verified strings (compiled-out C++ header template assert literals in `.rodata` with zero `.text` loads) and **`4`** are instruction-byte coincidences inside `.text`. Excluding those `429` non-referenced literals/coincidences, **`1,469 / 1,508` (`97.41 %`)** of genuinely referenced strings are live-Unicorn verified (`[O]`).
4. **Strict-Bar `#vcdcodec` Dashboard Result (`73.44 % -> 74.26 % raw` / `80.36 % -> 81.69 % curated active`):**
   - `address-pinned anchors` (15%): **`100.00 %`** (`7/7 SPEC_READY`)
   - `ZIMA SABIN containers` (20%): **`67.59 %`** (`11 SPEC_READY, 47 DECOMPILED / 58`, untouched)
   - `Phase-0 research questions` (15%): **`100.00 %`** (`12/12 SPEC_READY`)
   - `candidate MIPS32 functions` (30%): **`48.43 %` raw (`11,764`) / `73.22 %` curated active (`6,786`)** (`SPEC_READY: 3,645`, `DECOMPILED: 1,545`, `LOCATED: 4,503 raw / 1,587 active`, `UNMAPPED: 2,071 raw / 9 active`; **`5,190 / 6,786` = `76.48 %`** of true executable functions verified or closed)
   - `NUL-terminated strings` (20%): **`81.05 %`** (`SPEC_READY: 1,469`, `DECOMPILED: 0`, `LOCATED: 404`, `UNMAPPED: 64`)

---

## 2. Input Identity and Pinned LF Receipts (`[O]`)

| Artifact | Bytes (LF) | SHA-256 |
| --- | ---: | --- |
| Canonical `vcd_firmware.bin` | `5,445,340` | `18b06ba859d7849c702b3d77c9e86c9141f29b70c0989aa036758dc8f1c09cb2` |
| `docs/vcdcodec-map/mips-cxd-e9891-index.json` | `980` | `dbcbe4513a9154f7b1a6ece27c72b950c9460a4b1a15756ebadf7bf29a369cf4` |
| `docs/vcdcodec-map/mips-cxd-e9891-01.jsonl` (`688` rows) | `129,143` | `cb96fb9cc67e8c3004febf4dd23c72a0da5de47513022c5e091284b9d9cc11d4` |
| `docs/vcdcodec-map/strings-e9891-index.json` | `687` | `aa973bf41bd774b424df16a1830cc7aba3e25febcf9f235c72147437a4ed0486` |
| `docs/vcdcodec-map/strings-e9891-01.jsonl` (`17` rows) | `1,445` | `2b4a79d26a51fd672a305dbf2d5b7eee48b5fb02a93fbb7e4aa7c36c92bd3c6c` |

- **Tools & Tests:** `tools/research/cxd_mips32_isa.py`, `tools/research/vcdcodec_mips_replay.py`, `tools/research/vcdcodec_e9891_promote.py`, `tests/test_vcdcodec_e9891_promote.py`.
- **Shards updated:** `docs/vcdcodec-map/shards/C9R_residue.json` (`coverage.functions` and `coverage.strings` ONLY; zero changes to `items.containers`, `items.anchors`, `items.questions`, or `C1A..C2E`).

---

## 3. Observed Hardware Contracts Added in Wave 3 (`[O]` / `[U]`)

- **UCP FIFO Write / Ready-Status Register Split (`[O]`):** In MBP firmware loops (e.g., `0x80514704`, `0x80514830`), the same 12-bit UCP register ID in `READY_BIT0_UCP_REGS` (`34` registers: `0x300..0x302`, `0x350`, `0x360..0x361`, `0x390`, `0x3c0..0x3c1`, `0x3d0`, `0x3d9`, `0x401`, `0x408..0x40b`, `0x4b0`, `0x500..0x501`, `0x520..0x523`, `0x600..0x601`, `0x800`, `0x900..0x901`, `0xc00..0xc01`, `0xc20..0xc23`) is polled via `ucp_rd; andi $t, $r, 1; beqz $t, loop` before each `ucp_wr` command word push. Because a `ucp_wr` payload with bit 0 = 0 writes to a command FIFO rather than overwriting the read-only FIFO-ready status bit, preserving bit 0 = 1 via opt-in `ucp_fifo_ready_regs` unlocks `128` additional MBP UCP functions (`CXD_CONCOLIC_UCP`) across dual-engine Unicorn + Python replay while keeping internal UCP arithmetic `[U]` and capping every row at **`DECOMPILED`**.
- **MMIO `0xbf072010` Bit-1 Ready Status (`[O]`):** `0x8010b200..0x8010b228` polls `lw $v0, 0x2010(0xbf070000); andi $v0, $v0, 2; bnez $v0, ready` prior to writing `0xbf072000`. Seeding `0xbf072010 = 2` models the hardware-ready poll explicitly; internal peripheral semantics behind `0xbf072000` remain `[U]`, so all callers stay capped at **`DECOMPILED`**.

---

## 4. Remaining Honest Boundaries (`[O]` / `[U]`)

- **Remaining `1,596` unpromoted true executable functions (`1,587 LOCATED + 9 UNMAPPED`):** dominated by deep multi-object codec session/ring-buffer/RTOS-mailbox pipelines, `0x800f03c0` D-cache flush / `0xbf07xxxx` silicon DMA completion wait loops, and complex multi-field SPU/MBP `assert()` preconditions beyond single-depth concolic field repair.
- **Remaining `468` non-`SPEC_READY` strings (`404 LOCATED + 64 UNMAPPED`):** `425` duplicate compiled-out C++ header template literals with zero `.text` references, `4` `.text` instruction-byte coincidences, and `39` remaining unverified strings (including image header tag `SW_VER_12_21_31_0` at `0x80000010` and deep table-indexed strings). No synthetic xrefs are fabricated.

---

## 5. Repeatability

```powershell
python -m py_compile tools/research/cxd_mips32_isa.py tools/research/vcdcodec_mips_replay.py tools/research/vcdcodec_e9891_promote.py tests/test_vcdcodec_e9891_promote.py
python -m tools.research.vcdcodec_dashboard --check --out docs/vcdcodec-map
python -m tools.research.vcdcodec_dashboard --curated --out docs/vcdcodec-map
python -m tools.research.render_vcdcodec_status --check
python -m tools.research.vcdcodec_e9891_promote --check
python -m tools.research.knowledge_map check
python -m tools.research.claim_coverage --check
python -m unittest tests.test_vcdcodec_e9891_promote tests.test_vcdcodec_e9668_promote tests.test_vcdcodec_cxd_dag_promote tests.test_cxd_mips32_isa tests.test_zima_dsp_isa tests.test_vcdcodec_phase0 tests.test_vcdcodec_mips_replay tests.test_vcdcodec_deep_verify -v
```
