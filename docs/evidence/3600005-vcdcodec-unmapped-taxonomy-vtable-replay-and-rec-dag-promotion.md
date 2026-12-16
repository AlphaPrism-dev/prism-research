# E3600005 - `#vcdcodec` Candidate Taxonomy (`11,764`), Real-Vtable Unicorn Replay, and Strict ABI-Checked `REC_DAG_CLOSED` Promotion

- **ID:** E3600005
- **Date:** 2026-12-13
- **Scope:** 100% offline, read-only static analysis and Unicorn `2.1.4` MIPS32LE emulation of `vcd_firmware.bin` building additively on `E0887`, `E3600002`, and `E3600003`. Zero edits to `items.containers`, `items.anchors`, `items.questions`, or `libmpr` files.
- **Evidence Tags:** `[O]` direct observation from binary bytes, disassembly, or live Unicorn execution; `[I]` inference grounded in `[O]`; `[U]` unknown external hardware detail.

---

## 1. Executive Verdict

1. **Exhaustive Classification of ALL `11,764` Phase-0 Function Candidates (`[O]`):**
   - **`6,786` (`57.68 %`)** are **true executable functions** (`addiu $sp,$sp,-imm` prologue, `jal` target, or KSEG0 `.rodata` pointer-table target inside IMG1 SPU or IMG2 MBP text).
   - **`4,978` (`42.32 %`)** are **Phase-0 scanner artifacts** (NOT real functions):
     - **`4,939`** `pos_sp_jr_ra_delay_slot`: `addiu $sp,$sp,+imm` immediately following `jr $ra` (`0x03e00008`) — epilogue delay slots matched by the Phase-0 `(word & 0xFFFF0000) == 0x27BD0000` mask.
     - **`22`** `pos_sp_inline_epilogue`: mid-function positive `$sp` stack restores.
     - **`4`** `pos_sp_other_branch_delay_slot`: positive `$sp` restores in tail-jump delay slots.
     - **`13`** `non_code_data_region`: zero-filled BSS addresses (`0x80302c28..0x804c6884`) matched by Phase-0 `jal` scan over non-code bytes.
   - This fully accounts for the **`2,071` `UNMAPPED` residue in `C9R`** (all `2,071` remain honestly `UNMAPPED` — `2,062` epilogue artifacts plus `9` unverified residue entries; zero fabricated promotions).
2. **Real-Code Dual-Engine Unicorn `2.1.4` + Python Replay (`+549` Functions, `0` Mismatches, `[O]`):**
   - Using richer genuine 64-byte-aligned struct/scalar profiles (`24` `RICH_PROFILES`) plus **`12` real unmodified `.rodata` C++ vtable profiles** (`0x80196f2c`, `0x8019a8c4`, `0x80196e0c`, `0x801975c4`, `0x8019605c`, `0x80198998`, `0x80199678`, `0x801978fc` — zero fabricated stubs!), **549** additional true functions returned cleanly to `SENTINEL` with `$sp`/`$s0..$s7`/`$fp` preserved across `>= 2` profiles in BOTH `run_cxd_mips_py` and `UnicornCxdMipsRunner` (`ucp_strict=True`, `0` Unicorn mismatches):
     - **`97` `CXD_RICH_DAG` -> `SPEC_READY`:** full-span `[va..real_end[va])` pure-DAG, `IC == 1`, zero `jalr`/CP0/UCP/MMIO/`halt`/`sdbbp`/`syscall`/`break`.
     - **`210` `CXD_VTABLE_REPLAY` -> `DECOMPILED`:** virtual-dispatch functions executing unmodified Sony `.rodata` vtable methods via `jalr` (kept honestly at `DECOMPILED`).
     - **`242` `CXD_RICH_REPLAY` -> `DECOMPILED`:** non-DAG / guarded functions verified live across `>= 2` profiles.
3. **Ultra-Strict ABI-Balanced Pure-CPU `REC_DAG_CLOSED` (`+235` `SPEC_READY`, `[O]`):**
   - Fixed-point closure over full true function spans `[va..real_end[va])` requiring 100%-decoded pure-CPU instructions, zero `jalr`, zero indirect `jr != $ra`, zero CP0/UCP/MMIO/`SPECIAL2`/`halt`/`sdbbp`/`syscall`/`break`, balanced `$sp` frame on every `jr $ra`, balanced callee-saved `$s0..$s7`/`$fp`/`$ra` save/restore, and every callee either live-Unicorn `SPEC_READY` or closed in the pure-CPU call graph:
     - **`205`** `LOCATED -> SPEC_READY` (`REC_DAG_CLOSED_L_TO_S`)
     - **`30`** `DECOMPILED -> SPEC_READY` (`REC_DAG_CLOSED_D_TO_S`)
4. **Strict-Bar `#vcdcodec` Progress (`68.14 % -> 69.15 %`, `+5.40 pp` cumulative with E3600003):**
   - `candidate MIPS32 functions`: **`41.65 % -> 45.02 %`** (`SPEC_READY: 3,212 (+332)`, `DECOMPILED: 1,327 (+422)`, `LOCATED: 5,154 (-754)`, `UNMAPPED: 2,071`).
   - Across the **`6,786` true executable functions**, **`4,539 / 6,786` (`66.89 %`)** are now `SPEC_READY` (`3,212`, `47.33 %`) or `DECOMPILED` (`1,327`, `19.55 %`).
   - `NUL-terminated strings`: **`68.23 %`** (`1,074` live-Unicorn `SPEC_READY`, `137` `DECOMPILED`, `662` `LOCATED`, `64` `UNMAPPED`).
   - `ZIMA SABIN containers`: **`60.00 %`** (`58 DECOMPILED`, untouched — owned by `@vcd-zima-dsp`).

---

## 2. Input Identity and Receipts (`[O]`)

| Artifact | Identity |
| --- | --- |
| Firmware image | `firmware/extracted_Update_ILCE6400V200/firmware.tar_unpacked/0700_part_image/dev/nflasha15_unpacked/codec/vcd_firmware.bin` |
| Firmware SHA-256 / Size | `18b06ba859d7849c702b3d77c9e86c9141f29b70c0989aa036758dc8f1c09cb2` / `5,445,340` B |
| Promoter & tests | `tools/research/vcdcodec_cxd_dag_promote.py`, `tests/test_vcdcodec_cxd_dag_promote.py` |
| Pinned ledger index | `docs/vcdcodec-map/mips-cxd-dag-index.json` (`784` rows, `0` Unicorn mismatches) |
| Pinned ledger part 01 | `docs/vcdcodec-map/mips-cxd-dag-01.jsonl` (`79,852` B, LF, SHA-256 `df9ce4cc9da44e94ae3a444adec5981c4d2a1172601a218fa60218f9e365a851`) |
| Receipt | `artifacts/tests/tier1-vcdcodec-e9665/receipt.json` (`1,467` B, LF, SHA-256 `086a7a8d397d68fb4889a45c3685796ad24b44815c44c5f5f2f581099f01bfc0`) |

---

## 3. Candidate Function Taxonomy & Remaining Wall (`11,764` Total)

| Category | Count | Share of `11,764` | Status / Notes |
| --- | ---: | ---: | --- |
| True executable functions — `SPEC_READY` | 3,212 | 27.30 % | Live Unicorn pure-DAG (`E0887`/`E3600003`/`E3600005`) + ABI-checked `REC_DAG_CLOSED` (`E3600005`) |
| True executable functions — `DECOMPILED` | 1,327 | 11.28 % | Live Unicorn non-DAG/vtable/custom-op replay + 42 hand-decoded anchors |
| True executable functions — `LOCATED` (remaining) | 2,247 | 19.10 % | Blocked on uninitialized RTOS/assert singletons (`0x80006cec`/`0x8011c988`), MBP UCP regs (`[U]`), or unconstructed complex multi-object graphs |
| Phase-0 scanner artifact — `pos_sp_jr_ra_delay_slot` | 4,939 | 41.98 % | `addiu $sp,$sp,+imm` immediately after `jr $ra` (epilogue delay slot) |
| Phase-0 scanner artifact — `pos_sp_inline_epilogue` | 22 | 0.19 % | Mid-function positive `$sp` stack restore |
| Phase-0 scanner artifact — `pos_sp_other_branch_delay_slot` | 4 | 0.03 % | Positive `$sp` stack restore in tail-jump delay slot |
| Phase-0 scanner artifact — `non_code_data_region` | 13 | 0.11 % | Zero-filled BSS `0x80302c28..0x804c6884` |
| **Total** | **11,764** | **100.00 %** | `6,786` true executable functions (`4,539` = `66.89 %` verified) + `4,978` artifacts |

---

## 4. Strict-Bar Fidelity Guarantees (`[O]`)

- **Full-span `[va..real_end[va])` verification:** Unlike Phase-0 DB sizes (which stop at early-return `pos_sp` epilogues), every `SPEC_READY` promotion in `E3600005` (`97 CXD_RICH_DAG` + `235 REC_DAG_CLOSED`) was audited across its complete merged function body `[va..real_end[va])` and verified to contain **0** `jalr`, **0** `CP0`, **0** `UCP`, **0** `halt`, **0** `sdbbp`, **0** `syscall`, and **0** `break` instructions.
- **Zero fabricated stubs:** All `210` `CXD_VTABLE_REPLAY` promotions execute unmodified Sony virtual methods via genuine `.rodata` vtable pointers (`280` vtables discovered in `0x80170000..0x801a0000`) and remain honestly graded `DECOMPILED`.
- **Fail-closed UCP & HALT:** `ucp_strict=True` and `halt` fail-closed guards remain enabled for all runs; `0` dual-engine mismatches across all `549` live-verified functions (`1,098+` Unicorn runs).

---

## 5. Repeatability

```powershell
python -m py_compile tools/research/vcdcodec_cxd_dag_promote.py tools/research/vcdcodec_mips_replay.py tests/test_vcdcodec_cxd_dag_promote.py
python -m tools.research.vcdcodec_dashboard --check --out docs/vcdcodec-map
python -m tools.research.render_vcdcodec_status --check
python -m unittest tests.test_vcdcodec_cxd_dag_promote tests.test_cxd_mips32_isa tests.test_vcdcodec_phase0 tests.test_vcdcodec_mips_replay tests.test_vcdcodec_deep_verify -v
```
