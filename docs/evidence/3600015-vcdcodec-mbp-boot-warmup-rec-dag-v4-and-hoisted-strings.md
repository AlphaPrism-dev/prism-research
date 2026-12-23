# E3600015: `#vcdcodec` Wave 4b — Unmodified MBP Boot Warmup, Concolic V5 (`CMP_PAIR` / UCP `0x370`), Strict `REC_DAG_V4`, and Live Function-Entry Assert Strings

- **Date:** 2026-12-14
- **Track:** `#vcdcodec` (Sony CXD4236 / `vcd_firmware.bin` MIPS32r2 + CXD custom ISA)
- **Map Claim:** `VCD59` (`docs/map/sources/vcdcodec.toml`)
- **Primary Input:** `firmware/extracted_a6400/firmware.tar_unpacked/0700_part_image/dev/nflasha15_unpacked/codec/vcd_firmware.bin` (`5,445,340` bytes, SHA-256 `18b06ba859d7849c702b3d77c9e86c9141f29b70c0989aa036758dc8f1c09cb2`, KSEG0 `0x80000000`)
- **Base Checkpoint:** Wave 4 `E3600013` (`VCD57`, commit `418c9e494814ce14f25ff88f37ac88d288a77906`; `#vcdcodec` `75.60%` raw / `86.46%` curated active)
- **Tools:** `tools/research/vcdcodec_e9900_promote.py`, `tools/research/vcdcodec_mips_replay.py`, `tools/research/cxd_mips32_isa.py` (Python `3.12`, Unicorn `2.1.4`, Capstone `5.0.7`)

## 1. Objective and Scope

Stack cleanly on top of `E3600013` (`418c9e494`) to lift `#vcdcodec` curated active functions and strings via four zero-fabrication, live-verified advances while strictly preserving `E3600008`/`E3600010`/`E3600013` baselines and shard isolation (`C9R_residue.json` `coverage.functions` & `coverage.strings` only; `curation_e9895.json` untouched):

1. **[O] Unmodified MBP (IMG2) Boot Warmup in Unicorn `2.1.4`:** Execute the unmodified MBP startup routines (`0x804e0424` `mbp_heap_init`, `0x804e0484` `mbp_ctors`, `0x8052a914` `mbp_atexit_init`, `$gp = 0x80538bec`) live on top of the `E3600013` SPU warmup, capturing 4 genuine MBP RAM initialization words (`[0x80532518] = 0x80541d80`, `[0x80532524] = 0x8052a9ac`, `[0x8053bc5c] = 0x00000001`, `[0x80541d80] = 0x00020001`).
2. **[O] Concolic V5 Dual-Engine Replay (`Python + Unicorn 2.1.4`, `cp0_unicorn_parity=True`, `0` mismatches committed):**
   - Adds `[O]`-proven UCP ready-bit0 hardware poll register `0x370` (observed directly at `0x80514830: ucp_rd $a0, 0x370; andi $v1, $a0, 1; bnez $v1, 0x8051489c`) to `READY_BIT0_UCP_REGS_V5`.
   - Adds `[O]`-proven MBP `exit` (`0x80529ce4`) and `_exit` (`0x80529cd0`) to `abort_vas` so branch-guided solving steers around MBP asserts.
   - Propagates dual-operand `CMP_PAIR` / `BINOP` symbolic taint across `slt`/`sltu`/`addu`/`subu` so bounds checks (`offset + k < size`) solve both operands cleanly; lowers writable SPU `.sbss` patch floor to `0x802EC800` (strictly above IMG1 `.rodata` ending at `0x802ec3ec`).
   - Strictly caps all live-verified rows (`MBP_WARMUP_CONCOLIC_V5_CP0`, `_MMIO`, `_UCP`) at `DECOMPILED`; `SPEC_READY` is granted exclusively by `compute_strict_rec_dag_v4`.
3. **[O] Strict Pure-CPU `REC_DAG_V4` Fixed-Point Closure:**
   - Enforces full-span zero UCP, MMIO, CP0, `jalr`, `jr != $ra`, `mtic`/`mfic`, `halt`, `sdbbp`, `syscall`, and exact CFG `sp_delta == 0` & callee-saved ABI balance.
   - Tier S1 (`REC_DAG_V4_CFG_PURE`): zero cold asserts and zero `break`.
   - Tier S2 (`REC_DAG_V4_LIVE_ASSERT`): permits ONLY `[O]`-proven cold abort handlers (`0x80006cec`, `0x804e11ec`), GCC divide-by-zero `break 7` words (`0x0007000D` and `0x000001CD` `break 0, 7`, each verified within 4 instructions of `div`/`divu` or a zero-check branch such as `beql`), and cold-block-only calls to fatal assert logger `0x8011b528` (every call site statically verified to pass `$a1 == 7` or precede a direct cold abort within 10 instructions), AND strictly requires membership in `live_verified_pure_pool` (live Unicorn `2.1.4` execution on valid non-asserting inputs).
4. **[O] Live Unicorn `2.1.4` Verification of Hoisted-`lui` Active Strings:** Execute unmodified containing active functions from real function entry (`fn_va`) with full CXD-ISA Unicorn hooks (`FN_ENTRY_ASSERT`, capturing `$a0..$a3` at `0x80006cec`/`0x804e11ec`/`0x8011b528`/`0x80119868` with exact guest RAM C-string parity) plus direct `LUI_ADDIU_W64` verification, promoting `16` active strings from `C9R` `UNMAPPED -> SPEC_READY` while keeping `curation_e9895.json` (`382 LOCATED + 22 UNMAPPED = 404`) untouched and valid.

## 2. Exact Commands and Reproducibility

```powershell
python -m tools.research.vcdcodec_e9900_promote
python -m tools.research.render_vcdcodec_status --write
python -m tools.research.vcdcodec_e9900_promote --check
python -m tools.research.vcdcodec_dashboard --check --out docs/vcdcodec-map
python -m tools.research.vcdcodec_dashboard --curated --out docs/vcdcodec-map
python -m tools.research.render_vcdcodec_status --check
python -m unittest tests.test_vcdcodec_e9900_promote -v
```

## 3. Observed Results `[O]`

### 3.1 Function Promotions (`207` total rows, `0` Unicorn mismatches)

| Method | State | Count | Notes `[O]` |
|---|---:|---:|---|
| `REC_DAG_V4_CFG_PURE` | `SPEC_READY` | 25 | Tier S1 pure-CPU CFG closure (0 cold/break/HW ops) |
| `REC_DAG_V4_LIVE_ASSERT` | `SPEC_READY` | 119 | Tier S2 live-verified pure-CPU + cold abort / `break 7` / `break 0,7` / cold-only `0x8011b528` |
| `MBP_WARMUP_CONCOLIC_V5_CP0` | `DECOMPILED` | 28 | Live dual-engine (`cp0_unicorn_parity=True`, strictly capped `D`) |
| `MBP_WARMUP_CONCOLIC_V5_MMIO` | `DECOMPILED` | 20 | Live dual-engine MMIO-touching (strictly capped `D`) |
| `MBP_WARMUP_CONCOLIC_V5_UCP` | `DECOMPILED` | 15 | Live dual-engine UCP-touching incl. `0x370` (strictly capped `D`) |
| **Total** | | **207** | **`+144 S` (`34 L->S`, `110 D->S`), `+63 L->D`** |

- **`C9R_residue.json` `coverage.functions` delta:** `located -97`, `decompiled -47`, `spec_ready +144` (post-`E3600015` `C9R`: `{'total': 10177, 'unmapped': 2071, 'located': 2672, 'decompiled': 1450, 'spec_ready': 3984}`).
- **Active functions (`6,786` curated active):** `4,040 SPEC_READY / 1,500 DECOMPILED / 1,237 LOCATED / 9 UNMAPPED` -> **`77.35%`** curated active (`+1.34 pp` over `E3600013` `76.01%`), crossing `4,000+` `SPEC_READY` functions (`81.64%` at `D+S`).

### 3.2 Live Unicorn String Promotions (`+16` rows -> `1,507 / 1,533 = 98.30%` curated active)

- **`FN_ENTRY_ASSERT` (`15` strings):** Executed unmodified containing active functions from `fn_va` in Unicorn `2.1.4` (`0x80005b8c`, `0x800ca0f4`, `0x800f56e0`, `0x8000b08c`, `0x80028a40`, `0x8003070c`, `0x80043b28`, `0x80156dd8`, `0x80158f00`, `0x800ff4a0`, `0x80108a04`, `0x8010b524`, `0x8052b984`), capturing exact string VAs (`0x8016ffa4`, `0x8018c540`, `0x80191b90`, `0x80191bac`, `0x802eaa3c`, `0x802eac70`, `0x802ead90`, `0x802eaf3c`, `0x802eb950`, `0x802eba48`, `0x802eba98`, `0x802ec0a8`, `0x802ec350`, `0x802ec3ec`, `0x8052c1ac`) at `0x80006cec`/`0x804e11ec` with exact guest RAM string parity.
- **`LUI_ADDIU_W64` (`1` string):** `0x80170144` (`sig_sem(m_count_sem) == E_OK`) live-executed via `0x8011b8a4..0x8011b8c0` in Unicorn `2.1.4`.
- **`C9R_residue.json` `coverage.strings` delta:** `unmapped -16` (`64 -> 48`), `located 0` (`382` preserved), `spec_ready +16` (`1,095 -> 1,111`); `curation_e9895.json` (`382 LOCATED + 22 UNMAPPED = 404`) stays untouched and valid (`26` active unverified strings remaining: `17` deeper assert-path strings + `9` unreferenced-by-`lui` strings).

### 3.3 Overall `#vcdcodec` Dashboard Impact (on `E3600013` Base, Before Folding Wave 4 ZIMA Containers)

| Metric | Raw (`E3600013 -> E3600015`) | Curated Active (`E3600013 -> E3600015`) |
|---|---:|---:|
| Functions | `50.04% -> 50.82%` (`+0.78 pp`) | `76.01% -> 77.35%` (`+1.34 pp`, `n=6,786`) |
| Strings | `81.91% -> 82.73%` (`+0.82 pp`) | `97.26% -> 98.30%` (`+1.04 pp`, `n=1,533`) |
| Containers (untouched) | `71.03%` (`16/58`) | `71.03%` (`16/58`) |
| Anchors / Questions (untouched) | `100.00%` / `100.00%` | `100.00%` / `100.00%` |
| **Overall `#vcdcodec`** | **`75.60% -> 76.00%` (`+0.40 pp`)** | **`86.46% -> 87.07%` (`+0.61 pp`)** |

## 4. Artifact Digests (LF-only, 0 BOM)

| File | Bytes | SHA-256 |
|---|---:|---|
| `docs/vcdcodec-map/mips-cxd-e9900-index.json` | `874` | `e097e23b2ecae94d5073d317b5e47a6a9f6f760692306afa2e5f8bac2dacf00d` |
| `docs/vcdcodec-map/mips-cxd-e9900-01.jsonl` | `60216` | `f9539a5f431a00271df1b8dc2d4dca340c4ff7373daacfd8a9734ee4fb73e1e2` |
| `docs/vcdcodec-map/strings-e9900-index.json` | `457` | `c1ea18b01f61cafe87ac1e6a687f12fa73586be8cd9a695e7bc8c6c1eabe8c7a` |
| `docs/vcdcodec-map/strings-e9900-01.jsonl` | `1652` | `d9b18b0749f37398757e40c8e2512227967c255a2b6d26377bf25fd20d0f487b` |

## 5. Honest Boundaries & Open Gaps `[U]`

- `1,500` live-verified active functions remain capped at `DECOMPILED` because they touch hardware MMIO, UCP coprocessor registers, CP0 control registers, `mtic`/`mfic`, or indirect `jalr`/`jr != $ra` dispatch; none were promoted to `SPEC_READY`.
- `1,237` active `LOCATED` + `9` `UNMAPPED` functions remain blocked by deeper multi-field RTOS object invariants, `eret` ISR handlers, or hardware/DMA state machines.
- `26` active strings remain unverified (`17` behind deeper assert preconditions, `9` with no `.text` `lui+addiu/ori` or 32-bit pointer reference).
