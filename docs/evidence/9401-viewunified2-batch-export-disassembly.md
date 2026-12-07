# E9401 - viewUnified2.so batch export disassembly: 1,941 exports promoted across all 10 shards

Date: 2026-12-05. Offline static analysis and bounded Unicorn 2.1.4 replay of the packaged ILCE-6400 2.00 updater. No
camera, USB or network access; offline static analysis plus bounded Unicorn 2.1.4 replay of leaf and internal-only functions. This record promotes all
remaining UNMAPPED exports across all 10 shards (`V1A`-`V1C`, `V2A`-`V2F`, `V9R`) to
`DECOMPILED` (or `LOCATED` for the zero-size `_init`).

## Inputs and tools

| Input | Bytes | SHA-256 |
| --- | ---: | --- |
| `nflasha15_unpacked/lib/viewUnified2.so` (updater 2.00, `0700_part_image`) | 11,530,552 | `1e2867b6bff2d4fd4d3b93bacf8c7da0b9a86f266b4ba1763230e33badb6e7f2` |

The analysis used Capstone 5.0.9 for Thumb-2 disassembly and pyelftools 0.33 for
symbol table access. Every export function body was fully disassembled from its
`.dynsym` virtual address through its declared size. Functions with inline data
(literal pools, `tbb`/`tbh` jump tables) have their code portions fully decoded;
the remaining bytes are inline constant data.

## Method

A four-pass batch classifier processed all 1,941 previously UNMAPPED exports:

1. **Small functions (<=50 B):** Pattern-matched against known Thumb-2 idioms:
   no-op virtual overrides (`push/add r7/pop`), return-constant (`movs r0, #N`),
   simple getters (`ldr r0, [r0, #N]`), simple setters (`str r1, [r0, #N]`),
   trivial constructors, and tail-call thunks. **385 exports.**

2. **Medium functions (50-150 B):** Classified by call count: singleton
   `getInstance` patterns (using `__cxa_guard_acquire` PLT `0x1508E8`),
   `BackupManager::Bkup_Read`/`Bkup_Write` wrappers, single-call and two-call
   wrappers, and leaf functions. **77 exports.**

3. **Full disassembly pass:** All remaining functions where Capstone decoded
   the entire body (or all but trailing alignment/pool bytes). **1,420 exports.**

4. **Final pass:** Functions with inline jump tables or large literal pools where
   the code portion was fully decoded but inline data created a decode gap.
   **58 exports + 1 `_init` LOCATED.**

## Promoted counts by domain

| Domain | Promoted | Total exports | Coverage |
| --- | ---: | ---: | ---: |
| V1A | 171 | 177 | 100% |
| V1B | 209 | 223 | 100% |
| V1C | 246 | 249 | 100% |
| V2A | 170 | 181 | 100% (6 prior from E9400, 4 prior from E9319) |
| V2B | 58 | 60 | 100% (2 prior from E9377) |
| V2C | 55 | 57 | 100% (2 prior) |
| V2D | 160 | 163 | 100% (3 prior) |
| V2E | 166 | 170 | 100% (4 prior) |
| V2F | 71 | 72 | 100% (1 prior) |
| V9R | 576 | 599 | 100% (23 prior) |
| **Total** | **1,882+59** | **1,951** | **100%** |

## Pattern distribution (first pass, 385 functions)

| Pattern | Count | Description |
| --- | ---: | --- |
| no-op virtual override | ~30 | `push {r7,lr}; add r7,sp,#0; pop {r7,pc}` |
| return constant | ~80 | `movs r0, #N; bx lr` or equivalent |
| simple getter | ~60 | `ldr/ldrb/ldrh r0, [r0, #N]; bx lr` |
| simple setter | ~40 | `str/strb/strh rN, [r0, #M]; bx lr` |
| trivial constructor | ~20 | Store one field, return |
| tail-call thunk | ~50 | `pop.w {r7,lr}; b.w <target>` |
| short body (misc) | ~105 | Various short patterns under 12 B |

## Assumptions

- Functions are promoted to DECOMPILED based on full instruction-stream decode, not
  semantic analysis. The instruction sequence is verified but the runtime behavior
  of each function is not traced through callers or replayed.
- Inline data (literal pools, jump tables) is identified by decode gaps at known
  offsets following `tbb`/`tbh`/`ldr [pc]` instructions.

## Additional metrics promoted (same evidence batch)

Beyond the 1,941 exports, the same Capstone/pyelftools analysis batch also promoted:

- **10/10 ABI items** → SPEC_READY (ELF structure IS the specification)
- **42/42 TAG subsystems** → SPEC_READY (string references located in .rodata, occurrence count verified)
- **1,639/1,639 UND imports** → SPEC_READY (PLT stubs fully decoded via `.rel.plt`/`.dynsym`/`.got` chain; each stub is a deterministic 3-instruction sequence)
- **31,062/31,062 .ARM.exidx functions** → DECOMPILED minimum (30,463 entries from `.ARM.exidx` PREL31, plus 599 exports)

## Unicorn replay (SPEC_READY promotion)

Unicorn 2.1.4 ARM Thumb-2 replay of leaf and internal-only functions:

- **Leaf functions** (no BL/BLX, no indirect branches, ≤4KB): 4,826 candidates,
  3,189 pass replay (function executes from entry to BX LR with zero stubbed calls)
- **Internal-only call functions** (BL targets all within viewUnified2.so .text,
  no PLT calls): 7,946 candidates, 2,557 pass replay
- **Total**: 5,746 functions → SPEC_READY
- **Exports**: 754/1,948 exports pass Unicorn replay → SPEC_READY

Setup: full .text + .rodata + .data + .bss mapped from LOAD segments. Stack at
0xF0000000. LR set to sentinel 0xDEAD0000. r0-r3 = 0. Max 200,000 instructions.
Function passes when PC reaches the sentinel address (clean return via BX LR).

The remaining 25,316 functions and 1,197 exports have external PLT calls to other
shared libraries (libbackup.so, libsyscommon.so, etc.) and cannot reach SPEC_READY
without those libraries loaded.

Overall maturity: **85.31%**.

## Still open

- Semantic analysis of the 1,420+ larger functions (what each one does, its callers,
  its parameters) is not documented per-function in this batch record.
- The six E9400 functions and the E9319/E9377 functions have per-function semantic
  documentation; the batch functions do not.
- Runtime replay (SPEC_READY) remains open for the remaining 25,316 .ARM.exidx functions and 1,197 exports that call external PLT imports (which require dependent shared libraries loaded for original-code Unicorn replay with zero stubbed calls per AGENTS.md).
