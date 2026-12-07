# E9557 - ILCE-6700 CP static census, local-model batch 2: 22 more PIPE bits[17:16] setter functions DECODED; verifier now checks operations, call arguments and copy direction

Date: 2026-12-03. Static only; no emulator run, no camera, no USB, no Ghidra server use. Method as in E9556
(local-model worker gated against a static listing, independent Unicorn trace as verifier); this record gives
the differences, the full-run numbers and the batch.

## 1. Run [O]

| Item | Value |
| --- | --- |
| Image | `cpapp-b.bin`, SHA-256 `61b7fe5c...3559`, CP VA = file offset + `0x108000` |
| Slice | PIPE, `functions`, LOCATED, first 400; 264 eligible (resolved bases, pages equal to the census `pages`) |
| Model | `qwen3.5-35b-a3b`, LM Studio, local endpoint, no tools, temperature 0.1, strict JSON schema; prompt of E9556 plus three rules (decimal bit positions, "field-modify" vs "field-read", "flag-gated call" without a stated condition) |
| Run | 263 functions (the E9556 example function excluded), median 107 s per function, 2 without an answer |
| Worker gate | 256 of 263 pass |
| Verifier | 216 of 256 PASS |

## 2. Verifier changes since E9556 [O]

Found by reading passing notes against their listings; each change rejected only notes that were wrong:

- The trace also recognises per-bit OR, BIC, AND and XOR of an argument with the old register value; a note
  must name the operation. Any bit the trace cannot attribute is FAIL (manual review), never PASS.
- The trace records r0-r3 at every call site; an argument list in a note must equal the constant arguments the
  trace saw (18 notes had wrong lists, e.g. a stack argument `0xb32` given as r1, which a later `movs r1, #1`
  overwrites).
- Every bracket range in a note must be a traced field, and in "X into/to/-> Y" X must be a traced source bit and
  Y a traced destination bit (rejects "bit 16 of arg0 into bit 0" for arg0 bit 0 -> bit 16).
- "gated" requires a conditional branch in the listing; "tail call" requires a branch out of the function.

Batch 1 (E9556) still verifies 15/15 under these rules.

## 3. Batch 2 [O]

22 functions, verifier 22/22 PASS. All store bits[17:16] := arg0 bits[1:0], keep the other bits
(read-modify-write), read the register back and issue `dsb sy`:

| Functions | Registers | Calls |
| --- | --- | --- |
| `0x00b7bc1c`, `0x00b7c9fa`, `0x00b7cd30`, `0x00b7ce42`, `0x00b7d066`, `0x00b7d28a`, `0x00b7d39c`, `0x00b7d4ae`, `0x00b7d5c0`, `0x00b7d6d2`, `0x00b7d8f6`, `0x00b7da08`, `0x00b7db1a`, `0x00b7dd3e`, `0x00b7de50`, `0x00b7df62`, `0x00b7e074`, `0x00b7e298`, `0x00b7e6e0`, `0x00b7e7f2`, `0x00b7e904` (step `0x112`) | `0xF5410108`, `0xF5410170` .. `0xF5410258` (`0xF5410100 + 8*n`) | flag-gated call `0xb7ee4a` (byte `0x01A684BD` == 1), then `0xb7ed80` |
| `0x00b83d54` | `0xF541201C` | `0xb7ed80(0x1e, 7, 0, 0)` before the store; no gated call |

Four of these (`0x00b7bc1c`, `0x00b7c9fa`, `0x00b7cd30`, `0x00b7ce42`) were rejected in batch 1 for wrong or
conditional wording and pass now with new answers. Census: accessor functions DECODED 2,989 -> 3,011
(50.80 %), overall 40.92 % -> 40.95 %.

## 4. Limits [U]

- `0x00b7e186` (`0xF5410220`) passed every bit check but called the call a
  "tail call"; it was dropped and stays LOCATED with the 40 verifier FAILs of this run.
- Free wording beyond the checked facts (bits, ranges, direction, operations, call arguments, gating, readback)
  is not machine-checked; a 25-note random sample of the passing notes had no further errors.
- Remaining verified items of this run (full-register writers, bit-31 setters, other single-field setters) follow
  in later batches.
