# E9556 - ILCE-6700 CP static census, local-model batch 1: 15 PIPE bits[17:16] setter functions DECODED, verified by an independent Unicorn trace

Date: 2026-12-03. Static only; no emulator run, no camera, no USB, no Ghidra server use. Census tooling E9520,
rounds E9521-E9526. Contributor batch (wesknopp), run on a local model instead of the round agents.

## 1. Inputs and identities

| Item | Value |
| --- | --- |
| Image | `artifacts/a6700-boot/cp-fw/cpapp-b.bin`, SHA-256 `61b7fe5c...3559` (checked before every run), CP VA = file offset + `0x108000` |
| Slice | `cpmap_indexer slice --domain PIPE --state LOCATED --metric functions --limit 400` (read-only) |
| Model | `qwen3.5-35b-a3b` in LM Studio on the contributor's PC, local endpoint only, no tools, temperature 0.1, strict JSON schema |
| Worker file | `cpmap-worker-v1`, worker `local-pipe-1`, 15 updates (functions, LOCATED -> DECODED) |
| Verifier file | worker `verifier-local-pipe-1`, merged with `merge --verifier`, 15 marks |

## 2. Method [O]

1. **Static prep (no model).** Each function is decoded linearly (Capstone, Thumb) for its census instruction
   count. A conservative constant tracker (movw/movt/mov/add/sub immediates, PC-relative literals; forgets everything
   at branch targets and calls) annotates every load/store whose base is a known address. Items are eligible only if
   every memory operation has a resolved base and the set of device pages equals the census `pages` field: 264 of
   the first 400 PIPE LOCATED functions qualified.
2. **Worker (local model).** The model gets the annotated listing and returns the register accesses, call targets,
   readback flag and a note of at most 160 characters.
3. **Worker gate (no model).** An answer is discarded unless its accesses (instruction, register, read/write), calls
   and readback equal the static truth exactly; every hex number in the note occurs in the listing; every bit
   position in the note is named by a bit-field, shift or mask instruction; "field-read"/"read-only" is not used for
   a function that writes; and the note states no branch condition ("flag-gated call" instead).
   Trial: 20 functions run, **15 kept**. The 5 rejected: one hex/decimal bit misread (`bit10` for `#0x10`),
   one write mislabelled "field-read", one inverted call condition, two correct notes that stated the condition.
4. **Verifier (no model, independent method).** Each kept function is executed in Unicorn 2.1.2 from its entry to
   its return, 64 trials with random r0-r3, random values for every device-register read and random RAM, every call
   skipped with a random r0. For each store site and each bit of the stored value the trace decides whether the bit
   is constant, a fixed argument bit, the bit kept from the last read of the same register, or computed. The verifier
   passes an item only if the trace's store sites equal the static listing, every bit the note names lies in a traced
   field, the note gives each sub-word field position, and the note's readback claim equals the trace.

## 3. Result [O]

All 15 functions are one setter family, one function per register, `0xF5410100`..`0xF5410198` in steps of 8
(the trial's 20 functions are all family members; 15 kept, `0xf5410108`, `0xf5410168`, `0xf5410170`, `0xf5410188`, `0xf5410190`
were rejected by the worker gate and stay LOCATED):

| Functions | Register | Traced store (verifier) |
| --- | --- | --- |
| `0x00b7bb10`, `0x00b7bd28` .. `0x00b7c7d6`, `0x00b7cb0c`, `0x00b7cc1e`, `0x00b7cf54` (step `0x112`) | `0xF5410100 + 8*n` | bits[31:18] kept, **bits[17:16] = arg0 bits[1:0]**, bits[15:0] kept; readback of the same register, `dsb sy`; flag-gated call `0xb7ee4a` (byte at `0x01A684BD` == 1), then call `0xb7ed80` |

Verifier: **15/15 PASS**. Dashboard: accessor functions DECODED 2,974 -> 2,989 (50.49 % -> 50.61 %),
overall 40.90 % -> 40.92 %. Evidence per item: `disasm:` of its read, write and readback instructions.

## 4. Limits [U]

- The worker gate checks bit claims against the listing and the verifier checks them against the trace; register
  *purpose* is not claimed. A note's free wording (which of the two calls it mentions) is not checked; two notes
  omit the second call `0xb7ed80`.
- Functions with loops or unresolved bases (136 of 400) were not attempted; the constant tracker forgets state at
  branch targets, so looped accessors need a different prep.
- The verifier skips calls; a function whose stored value depends on a call result shows those bits as "computed"
  and its note would fail the field-position check rather than pass wrongly.
- Tooling (prep, gate, Unicorn verifier) lives in the contributor's local orchestrator, not in this repository;
  it can be upstreamed under `tools/research/` if wanted.

## 5. Next

Next batches: the remaining eligible PIPE functions (about 249) in branches of 15-50 functions, each with its own
verifier file and evidence record.
