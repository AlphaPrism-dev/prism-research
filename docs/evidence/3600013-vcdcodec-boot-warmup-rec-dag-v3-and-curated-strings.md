# E3600013 - `#vcdcodec` Wave 4 Unmodified SPU Boot-Warmup Concolic Replay, Strict Live-Verified `REC_DAG_V3`, and Fail-Closed Curated String Denominator (`curation_e9895.json`)

- **ID:** E3600013
- **Date:** 2026-12-13
- **Scope:** 100% offline, read-only static analysis and live Unicorn `2.1.4` MIPS32LE emulation of canonical ILCE-6400 2.00 `vcd_firmware.bin` building strictly additively on `E0887`, `E3600002`, `E3600003`, `E3600005`, `E3600008`, and `E3600010` (branched from verified Wave 3 PR #11 tip `4aad8141827e6f8bea5d3952f8143ac7631e0f0a`). Zero edits to `items.containers`, `items.anchors`, `items.questions`, `C1A..C2E`, `#libmpr`, `#uxcscn`, or global `README.md`/`research-status.svg`.
- **Evidence Tags:** `[O]` direct observation from canonical binary bytes, disassembly, or live Unicorn execution; `[I]` inference grounded in `[O]`; `[U]` unverified external hardware detail not observable offline.

---

## 1. Executive Verdict

1. **Fail-Closed Curated String Denominator (`curation_e9895.json`, `1,937` raw / `1,533` active strings, `[O]`):**
   - Extended `tools/research/vcdcodec_dashboard.py` (`--check` / `--curated`) and `tools/research/render_vcdcodec_status.py` (preserving raw `1,937` unchanged in every shard and table, and remaining 100% backward compatible when `curation_e9895.json` is absent) with fail-closed string curation manifest validation (`curation_e9895.json` + SHA-256-pinned `curation-e9895-strings.jsonl`).
   - Exhaustively scanned all `1,361,335` 32-bit words of canonical `vcd_firmware.bin` for 32-bit pointer-table references, `.text` `lui+addiu`/`lui+ori`/`lui+load` pairs (window `<= 4,096` insns across IMG1 `0x00000000..0x0016FF80` and IMG2 `0x004E0000..0x0052BD40`), and `$gp`-relative references.
   - Excluded **404** `[O]`-proven non-referenced string artifacts with **0** overlap against all promoted string ledgers (`E3600008` + `E3600010` + `E3600013`), **`0` `DECOMPILED`**, and **`0` `SPEC_READY`** excluded using the conservative pigeonhole bound (`382 LOCATED + 22 UNMAPPED`, leaving all `42` remaining active unverified strings conservatively `UNMAPPED`):
     - **`400` `unreferenced_duplicate_header_literal`:** zero `.text` / `$gp` / 32-bit pointer references anywhere in the 5,445,340-byte image, and exact string text matches an already live-Unicorn-verified string at another VA (compiled-out C++ header template assert literals).
     - **`4` `in_text_instruction_coincidence`:** unaligned mid-instruction byte sequences inside executable `.text` (`0x8000df15`, `0x800c10f6`, `0x800ef8fe`, `0x800ef946`) with zero references.
   - All `42` remaining unique or referenced `.rodata` strings (including `SW_VER_12_21_31_0` at `0x80000010` and hoisted-`lui` assert strings) stay honestly inside the `1,533` active string denominator.
2. **Live Unicorn `2.1.4` Table & Window-64 String Verification (`1,469 -> 1,491 SPEC_READY`, `+22`, `[O]`):**
   - Executed unmodified `0x800b0ab0(this, idx)` (`idx = 0..12`, Event table `0x8018a9d4`) and `0x800b0ad4(this, idx)` (`idx = 0..10`, State table `0x8018aaa4`) in live Unicorn `2.1.4`, verifying **`15` `STRIDE16_TABLE_CALL`** strings (`DecStart`..`WaitResetCmplt`) returning exact `$v0 == str_va` and matching exact NUL-terminated bytes read back from guest RAM.
   - Executed unmodified `.text` `lui`+`addiu` slices (window 64) in live Unicorn `2.1.4`, verifying **`7` `LUI_ADDIU_W64`** additional strings -> **`1,491 / 1,937` raw (`81.91 %`) / `1,491 / 1,533` curated active (`97.26 %`)**.
3. **Unmodified SPU Boot Warmup + Concolic V4 Dual-Engine Replay (`+249` `LOCATED -> DECOMPILED`, `[O]`):**
   - Executed six unmodified SPU boot-init functions live in Unicorn `2.1.4` (`crt0_heap 0x80004368` -> `rtos_init 0x800f2348..0x800f2498` -> `SharedMem_init 0x80007b60` -> `MsgLib::initFirst 0x80007f94` -> `PerCpu_init 0x80008814(0)` -> `MsgLib::initPerCpu 0x800080d8`), capturing `164` genuine initialized uITRON/`MsgLib` (`mqb[0..22]` at `0x8069a240`) / `SharedMem` RAM words (zero fabricated code stubs).
   - Added opt-in `cp0_unicorn_parity: bool = False` to `tools/research/cxd_mips32_isa.py` (`run_cxd_mips_py`, default `False` for 100% backward compatibility) matching Unicorn `2.1.4`'s native MIPS32 CP0 `mfc0`/`mtc0` behavior (`CP0 Status $12 = 0x20400004`, `$8/$22 = 0`), while strictly capping every CP0-touching function at **`DECOMPILED`**.
   - Upgraded the concolic solver (`tools/research/vcdcodec_e9895_promote.py`) with collision-free `0x82000000+` scratch args, fatal log entry interception (`0x8011b528` with `level == 7` so log formatting never evicts assert guards from `branch_hist`), `0x8065c150..0x8065c370` log-buffer loop filtering, `EXT` bitfield taint, aligned pointer `CMP_IMM`, PA-to-KSEG0 flip, and expanded real `.rodata` vtables.
   - Every promoted live function matched bit-exact across `>= 2` distinct concrete `(args, patches)` profiles in BOTH `run_cxd_mips_py(..., ucp_strict=True, cp0_unicorn_parity=True)` AND live Unicorn `2.1.4` `UnicornCxdMipsRunner` (`1` Unicorn mismatch rejected fail-closed; **0** mismatched rows committed):
     - **`124` `CXD_W4_BOOT_REPLAY` (`L -> D`)**
     - **`116` `CXD_W4_CP0_REPLAY` (`L -> D`)**
     - **`9` `CXD_W4_UCP_REPLAY` (`L -> D`)**
     - All `249` rows are strictly capped at **`DECOMPILED`**, never `SPEC_READY`.
4. **Strict Pure-CPU `REC_DAG_V3` Closure (`+251` `SPEC_READY`: `247 D -> S`, `4 L -> S`, `[O]`):**
   - Full-span `0` UCP, `0` MMIO, `0` CP0, `0` `jalr`, `0` `jr != $ra`, `0` `mtic`/`mfic`, `0` `halt`/`sdbbp`/`syscall`, exact CFG `sp_delta == 0` & callee-saved/`$ra` ABI balance across every basic block (supporting GCC shrink-wrapped early exits before `addiu $sp, -frame`):
     - **Tier S1 (`72` `REC_DAG_V3_CFG_D_TO_S`, `4` `REC_DAG_V3_CFG_L_TO_S`):** zero `assert` and zero `break`; all callees strictly in `SPEC_READY`.
     - **Tier S2 (`175` `REC_DAG_V3_LIVE_ASSERT_D_TO_S`):** zero UCP/MMIO/CP0/`jalr`/`jr!=ra`/`mtic`/`mfic`/`halt`/`sdbbp`/`syscall`, permitting ONLY `[O]`-proven cold SPU/MBP assert handlers (`0x80006cec`/`0x804e11ec`, `VCD33`) and/or GCC divide-by-zero `break 7` (`0x0007000d`), with all non-assert callees strictly `SPEC_READY` AND mandatory live dual-engine Unicorn `2.1.4` verification on valid non-asserting inputs (`0` static-only Tier S2 promotions).
   - Full-span opcode audit in `tests/test_vcdcodec_e9895_promote.py` re-verifies `0` disallowed instructions across all `251` `SPEC_READY` rows.
5. **Strict-Bar `#vcdcodec` Dashboard Result (`74.95 % -> 75.60 % raw` / `82.38 % -> 86.46 % curated active`):**
   - `address-pinned anchors` (15%): **`100.00 %`** (`7/7 SPEC_READY`)
   - `ZIMA SABIN containers` (20%): **`71.03 %`** (`16 SPEC_READY, 42 DECOMPILED / 58`, untouched)
   - `Phase-0 research questions` (15%): **`100.00 %`** (`12/12 SPEC_READY`)
   - `candidate MIPS32 functions` (30%): **`50.04 %` raw (`11,764`) / `76.01 %` curated active (`6,786`)** (`SPEC_READY: 3,896`, `DECOMPILED: 1,547`, `LOCATED: 4,250 raw / 1,334 active`, `UNMAPPED: 2,071 raw / 9 active`; **`5,443 / 6,786` = `80.21 %`** of true executable functions verified or closed)
   - `NUL-terminated strings` (20%): **`81.91 %` raw (`1,937`) / `97.26 %` curated active (`1,533`)** (`SPEC_READY: 1,491`, `DECOMPILED: 0`, `LOCATED: 382 raw / 0 active`, `UNMAPPED: 64 raw / 42 active`)

---

## 2. Input Identity and Pinned LF Receipts (`[O]`)

| Artifact | Bytes (LF) | SHA-256 |
| --- | ---: | --- |
| Canonical `vcd_firmware.bin` | `5,445,340` | `18b06ba859d7849c702b3d77c9e86c9141f29b70c0989aa036758dc8f1c09cb2` |
| `docs/vcdcodec-map/curation_e9895.json` | `684` | `d6b3a53e6641ee8c5677d6f9fb745154864b50a7518947536ca5511198e0b437` |
| `docs/vcdcodec-map/curation-e9895-strings.jsonl` (`404` rows) | `30,228` | `b40ec4f9331d432a49ecbb9479996355227aafada0c1f384e7974ed9796afc6b` |
| `docs/vcdcodec-map/mips-cxd-e9895-index.json` | `890` | `f0290272791ffb6f72e163d68a0ed9525d8b4eff18a698ca8ba2daa4b26f9cc1` |
| `docs/vcdcodec-map/mips-cxd-e9895-01.jsonl` (`500` rows) | `98,027` | `c92dc6f383da91a393e80cdbb617c7457d464abe916b07bb51c50ac184fb0ea8` |
| `docs/vcdcodec-map/strings-e9895-index.json` | `461` | `3f0e018bb7a530f38a2fe7b861fe76f5b586a24abf464123db2ffae8ef4a47db` |
| `docs/vcdcodec-map/strings-e9895-01.jsonl` (`22` rows) | `1,271` | `b48c99e71674105ea4463a794e72f5bd541b240314e708960afb2eaaf24d4311` |

- **Tools & Tests:** `tools/research/cxd_mips32_isa.py`, `tools/research/vcdcodec_mips_replay.py`, `tools/research/vcdcodec_dashboard.py`, `tools/research/render_vcdcodec_status.py`, `tools/research/vcdcodec_e9895_promote.py`, `tests/test_vcdcodec_e9895_promote.py`.
- **Shards updated:** `docs/vcdcodec-map/shards/C9R_residue.json` (`coverage.functions` and `coverage.strings` ONLY; zero changes to `items.containers`, `items.anchors`, `items.questions`, or `C1A..C2E`).

---

## 3. Observed Contracts Added in Wave 4 (`[O]` / `[U]`)

- **Unmodified SPU Boot-Init Sequence (`[O]`):** `crt0` (`0x80004368` heap init), `rtos_init` (`0x800f2348..0x800f2498`, 22 tasks at `0x802ed9c4`, 129 semaphores at `0x802edf24`, 6 event flags at `0x802ed994`), `0x80007b60` (`SharedMem` `0x8069a040`), `0x80007f94` (`MsgLib::initFirst`, 23 `MsgQueBlock`s at `0x8069a240` with `mqb[id].m_id == id` and real ring buffers/element sizes), `0x80008814(0)` (`PerCpu`), and `0x800080d8` (`MsgLib::initPerCpu`) execute to completion in live Unicorn `2.1.4`, writing `164` kernel table words with zero stubs.
- **Event/State 16-Byte-Stride String Table Getters (`[O]`):** `0x800b0ab0(this, idx)` returns `0x8018a9d4 + (idx << 4)` for `idx < 0xd` (Event names `DecStart`..`ParamSet`), and `0x800b0ad4(this, idx)` returns `0x8018aaa4 + (idx << 4)` for `idx < 0xb` (State names `NotInit`..`WaitResetCmplt`).
- **Remaining Honest Boundaries (`[U]`):** `1,343` unpromoted true executable functions (`1,334 LOCATED + 9 UNMAPPED`) remain bounded by `MemMgr` dynamic pool initialization (`0x800f3394`), deep multi-object polymorphic vtable graphs, and hardware DMA/interrupt synchronization loops; `42` active unverified strings remain conservatively `UNMAPPED` in the curated active denominator (including `SW_VER_12_21_31_0` at `0x80000010` and hoisted-`lui` / branch-guarded literals).

---

## 4. Repeatability

```powershell
python -m py_compile tools/research/cxd_mips32_isa.py tools/research/vcdcodec_mips_replay.py tools/research/vcdcodec_dashboard.py tools/research/render_vcdcodec_status.py tools/research/vcdcodec_e9895_promote.py tests/test_vcdcodec_e9895_promote.py
python -m tools.research.vcdcodec_dashboard --check --out docs/vcdcodec-map
python -m tools.research.vcdcodec_dashboard --curated --out docs/vcdcodec-map
python -m tools.research.render_vcdcodec_status --check
python -m tools.research.vcdcodec_e9895_promote --check
python -m tools.research.knowledge_map check
python -m tools.research.claim_coverage --check
python -m unittest tests.test_vcdcodec_e9895_promote tests.test_vcdcodec_e9891_promote tests.test_vcdcodec_e9668_promote tests.test_vcdcodec_cxd_dag_promote tests.test_cxd_mips32_isa tests.test_zima_dsp_isa tests.test_vcdcodec_phase0 tests.test_vcdcodec_mips_replay tests.test_vcdcodec_deep_verify -v
```
