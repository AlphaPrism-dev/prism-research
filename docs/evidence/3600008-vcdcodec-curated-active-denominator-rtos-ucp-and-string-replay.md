# E3600008 - `#vcdcodec` Curated Active-Denominator (`curation_e9668.json`), RTOS/UCP/Vtable Dual-Engine Unicorn Replay, and Live CFG-Edge String Verification

- **ID:** E3600008
- **Date:** 2026-12-13
- **Scope:** 100% offline, read-only static analysis and live Unicorn `2.1.4` MIPS32LE emulation of canonical ILCE-6400 2.00 `vcd_firmware.bin` building strictly additively on `E0887`, `E3600002`, `E3600003`, and `E3600005`. Zero edits to `items.containers` (owned by `@vcd-zima-dsp`), `items.anchors`, `items.questions`, or `#libmpr` files.
- **Evidence Tags:** `[O]` direct observation from canonical binary bytes, disassembly, or live Unicorn execution; `[I]` inference grounded in `[O]`; `[U]` unverified external hardware detail not observable offline.

---

## 1. Executive Verdict

1. **Fail-Closed Curated Active-Denominator Report (`11,764` raw / `6,786` active functions, `[O]`):**
   - Added opt-in `--curated` reporting and fail-closed manifest validation (`curation_e9668.json` + SHA-256-pinned `curation-e9668-artifacts.jsonl`, `4,978` unique rows) to `tools/research/vcdcodec_dashboard.py` and `tools/research/render_vcdcodec_status.py`, matching `#libmpr`'s `E9659` discipline.
   - Raw `11,764` denominator is preserved unchanged in every shard and dashboard table.
   - All **`4,978`** excluded entries are `[O]`-proven Phase-0 prologue-scanner artifacts (`4,939` `pos_sp_jr_ra_delay_slot`, `22` `pos_sp_inline_epilogue`, `4` `pos_sp_other_branch_delay_slot`, `13` `non_code_data_region`) with **0** overlap against all promoted ledgers (`E0887`..`E3600008`).
   - Conservative state accounting subtracts `E0879`'s measured `2,062` non-prologue `UNMAPPED` artifacts + `2,916` `LOCATED` epilogue artifacts (`0` `DECOMPILED`, `0` `SPEC_READY` excluded), retaining `9` genuine `UNMAPPED` true-prologue functions in the `6,786` active denominator.
2. **Genuine RTOS RAM Seed + Explicit `[O]` UCP Hardware Bank Dual-Engine Replay (`+367` Functions, `[O]`):**
   - Auto-discovered from unmodified `vcd_firmware.bin` text (zero fabricated code stubs; identical `mem_writes` and `ucp_regs` passed to BOTH `run_cxd_mips_py` and live Unicorn `2.1.4` `UnicornCxdMipsRunner` with `ucp_strict=True`):
     - **`28` SPU/MBP trace-ring descriptors** (`0x80660050`..`0x80686378`) paired with hardware timer MMIO `0xbe0000ac`.
     - **SPU & MBP heap freelists** matching `spu_heap_init` (`0x80119720` -> `REAL_GP1 - 0x5ff4 = 0x802ec92c`) and `mbp_heap_init` (`0x80529c9c` -> `REAL_GP2 - 0x66d4 = 0x80532518`).
     - **`53` uninitialized `.sbss`/`.bss` context singleton pointers** (`43` auto-discovered `$gp`-`.sbss` + `10` verified `.bss` singletons; bus-to-KSEG0 translation base `0x80660004` preserved at `0`) plus MIPS32 O32 stack args (`+0x10..+0x1c($sp)`).
     - **Real unmodified IMG2 + IMG1 `.rodata` C++ vtables** (`287` discovered; top IMG2 `0x80530a00` [31 slots], `0x80530604` [23 slots] and IMG1 `0x80196f2c`, `0x8019ac48`, `0x80197eb4`, `0x80198d70`, `0x801999e0`, `0x8019605c`, `0x8019a8c4`).
     - **Explicit `[O]`-observed 392-register UCP hardware bank (`ucp_strict=True`):** `34` `[O]`-proven ready-poll registers (`ucp_rd; andi 1; beqz loop` -> bit 0 = `1`), `5` `[O]`-proven busy-poll registers (`bne loop` -> bit 0 = `0`), and `0x400` tested under both ready (`1`) and idle (`0`) states. Undeclared UCP register IDs still fail closed.
   - **Promoted `+367` functions** (`2` Unicorn mismatches rejected fail-closed; **0** mismatched rows committed):
     - **`2` `CXD_RTOS_DAG` (`L -> S`):** full-span `[va..real_end[va])` pure-CPU DAG, `IC == 1`, zero `jalr`/CP0/UCP/MMIO/`halt`/`sdbbp`/`syscall`/`break`.
     - **`14` `REC_DAG_CLOSED` (`D -> S`):** ultra-strict ABI-balanced pure-CPU closure over the expanded live-Unicorn `SPEC_READY` base.
     - **`107` `CXD_UCP_HW_REPLAY` (`L -> D`):** MBP UCP hardware-bank functions verified live across `>= 2` profiles (strictly capped at `DECOMPILED`; inner UCP coprocessor datapath remains `[U]`).
     - **`13` `CXD_VTABLE_E9668` (`L -> D`):** real `.rodata` vtable dispatch functions (strictly capped at `DECOMPILED`).
     - **`231` `CXD_RTOS_REPLAY` (`L -> D`):** RTOS/MMIO/guarded functions verified live across `>= 2` profiles (strictly capped at `DECOMPILED`).
3. **Live Unicorn `2.1.4` CFG-Edge & Delay-Slot String Verification (`1,074 -> 1,452 SPEC_READY`, `+378`, `[O]`):**
   - Executed unmodified `vcd_firmware.bin` control flow in live Unicorn `2.1.4` (with per-site `ctl_remove_cache` TB flushing) covering pre-`addiu $sp` prologues, conditional branch delay-slot `lui` -> cold assert block -> `addiu`, `jal` delay-slot `addiu`, and `$gp`-relative `addiu`:
     - `1,064` `LUI_ADDIU`, `353` `BR_DS_LUI_ADDIU`, `22` `BR_DS_JAL_DS_ADDIU`, `9` `JAL_DS_ADDIU`, `4` `GP_ADDIU` = **`1,452 / 1,937` (`74.96 %` exact `SPEC_READY`)**.
   - Every promoted string verified both target register value (`reg[rt] == str_va`) and exact NUL-terminated bytes read back from Unicorn guest RAM (`str_va & 0x1FFFFFFF`).
4. **Strict-Bar `#vcdcodec` Dashboard Result (`70.40 % -> 73.16 % raw / 80.09 % curated active`):**
   - `address-pinned anchors` (15%): **`100.00 %`** (`7/7 SPEC_READY`)
   - `ZIMA SABIN containers` (20%): **`66.21 %`** (`9 SPEC_READY, 49 DECOMPILED / 58`, untouched)
   - `Phase-0 research questions` (15%): **`100.00 %`** (`12/12 SPEC_READY`)
   - `candidate MIPS32 functions` (30%): **`46.13 %` raw (`11,764`) / `69.23 %` curated active (`6,786`)** (`SPEC_READY: 3,228`, `DECOMPILED: 1,664`, `LOCATED: 4,801 raw / 1,885 active`, `UNMAPPED: 2,071 raw / 9 active`; **`4,892 / 6,786` = `72.09 %`** of true executable functions verified)
   - `NUL-terminated strings` (20%): **`80.39 %`** (`SPEC_READY: 1,452`, `DECOMPILED: 0`, `LOCATED: 421`, `UNMAPPED: 64`)

---

## 2. Input Identity and Pinned LF Receipts (`[O]`)

| Artifact | Bytes (LF) | SHA-256 |
| --- | ---: | --- |
| Canonical `vcd_firmware.bin` | `5,445,340` | `18b06ba859d7849c702b3d77c9e86c9141f29b70c0989aa036758dc8f1c09cb2` |
| `docs/vcdcodec-map/curation_e9668.json` | `1,353` | `dd30027e11036a47e3446dfa4c32f0eeac08f093f73c2fd8dfe4b8c0ae51110b` |
| `docs/vcdcodec-map/curation-e9668-artifacts.jsonl` (`4,978` rows) | `333,493` | `6cb011de265d539fc8c5a334903456f61d01fc0f78bc325c9f01ddb2fa886130` |
| `docs/vcdcodec-map/mips-cxd-e9668-index.json` | `1,630` | `9bb69906ee0e7b5f09ba048c6b3900e502094a4d3f6c71b3d314e7b2404f6b0f` |
| `docs/vcdcodec-map/mips-cxd-e9668-01.jsonl` (`367` rows) | `40,650` | `997a7aeb0f6e8bc6fb578608d64dca71a79fba166e7a3401ec66877f2aa30309` |
| `docs/vcdcodec-map/strings-e9668-index.json` | `493` | `7b312eab738da65327b394338074a6e29f4cb1fc7fee4b7aa2e7baf74224c637` |
| `docs/vcdcodec-map/strings-e9668-01.jsonl` (`1,452` rows) | `109,805` | `6dee302400a5080d4eb91816feec9ae30a71adac1e995dc2bfde793fcc003a65` |

- **Tools & Tests:** `tools/research/vcdcodec_dashboard.py`, `tools/research/render_vcdcodec_status.py`, `tools/research/vcdcodec_e9668_promote.py`, `tests/test_vcdcodec_e9668_promote.py`.
- **Shards updated:** `docs/vcdcodec-map/shards/C9R_residue.json` (`coverage.functions` and `coverage.strings` ONLY; zero changes to `items.containers`, `items.anchors`, `items.questions`, or `C1A..C2E`).

---

## 3. Observed Sony CXD UCP Hardware Polling Contract (`[O]` / `[U]`)

Scanning all `498` `ucp_rd`, `1,373` `ucp_wr`, and `54` `ucp_wait` instructions across `vcd_firmware.bin` (`392` unique 12-bit register IDs) directly observed:

- **34 Ready-Poll Registers (`[O]`: `ucp_rd; andi $t, $r, 1; beqz $t, loop` -> bit 0 = `1` READY):** `0x300..0x302`, `0x350`, `0x360..0x361`, `0x390`, `0x3c0..0x3c1`, `0x3d0`, `0x3d9`, `0x401`, `0x408..0x40b`, `0x4b0`, `0x500..0x501`, `0x520..0x523`, `0x600..0x601`, `0x800`, `0x900..0x901`, `0xc00..0xc01`, `0xc20..0xc23`.
- **5 Busy-Poll Registers (`[O]`: `ucp_rd; [andi 1]; bnez $t, loop` -> bit 0 = `0` IDLE):** `0x370`, `0x380`, `0x3b0`, `0x700`, `0x740`.
- **Dual-Phase Control/Status (`[O]`):** `0x400` is polled for `bit0==1` at 4 sites and `bit0==0` at 4 sites.
- **5 Hardware `ucp_wait` Completion Barriers (`[O]`):** `0x3d0` (followed by `ucp_rd 0x3d1`), `0x401`, `0x408`, `0x409` (followed by `ucp_rd 0x440`/`0x441`), and `0x901` (followed by `ucp_rd 0x905`/`0x90f`).
- **Unknowns (`[U]`):** Internal MBP video-encoder/CABAC/motion-estimation UCP pipeline arithmetic and exact result-register encodings (`0x3d1`, `0x440`, `0x441`, `0x905`, `0x90f`) remain `[U]`, so all `107` `CXD_UCP_HW_REPLAY` functions remain strictly graded **`DECOMPILED`**, never `SPEC_READY`.

---

## 4. Remaining Honest Boundaries (`[O]` / `[U]`)

- **Remaining `1,894` unpromoted true executable functions (`1,885 LOCATED + 9 UNMAPPED`):** dominated by functions hitting SPU/MBP `assert()` fatal `sdbbp` traps (`0x80119868` / `0x80529cd4`) on unconstructed multi-level codec session graphs, hardware-DMA/MMIO polling loops (`0x800f03c0` D-cache flush loops / `0xbf07xxxx` hardware wait bits), or multi-object virtual-callback pipelines.
- **Remaining `485` non-`SPEC_READY` strings (`421 LOCATED + 64 UNMAPPED`):** dominated by duplicate compiled-out C++ header template assert literals in `.rodata` (no `lo16` `addiu`/`ori` reference anywhere in `.text`), 4 instruction-byte coincidences inside `.text`, and the `SW_VER_12_21_31_0` image header tag at `0x80000010`.

---

## 5. Repeatability

```powershell
python -m py_compile tools/research/vcdcodec_dashboard.py tools/research/render_vcdcodec_status.py tools/research/vcdcodec_e9668_promote.py tests/test_vcdcodec_e9668_promote.py
python -m tools.research.vcdcodec_dashboard --check --out docs/vcdcodec-map
python -m tools.research.vcdcodec_dashboard --curated --out docs/vcdcodec-map
python -m tools.research.render_vcdcodec_status --check
python -m tools.research.vcdcodec_e9668_promote --check
python -m unittest tests.test_vcdcodec_e9668_promote tests.test_vcdcodec_cxd_dag_promote tests.test_cxd_mips32_isa tests.test_zima_dsp_isa tests.test_vcdcodec_phase0 tests.test_vcdcodec_mips_replay tests.test_vcdcodec_deep_verify -v
```
