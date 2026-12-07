# E9558 - ILCE-6700 CP static census, local-model batch 3: 33 PIPE bit-31 setter functions DECODED, Unicorn-verified

Date: 2026-12-04. Static only; no emulator run, no camera, no USB, no Ghidra server use. Method of E9556/E9557: local-model worker (`qwen3.5-35b-a3b`, LM Studio, local endpoint, no tools, strict JSON schema) gated against a static listing, then an independent Unicorn trace (64 trials, random r0-r3, register reads and RAM, calls stubbed with random r0; no model) as verifier, with the E9557 rules (per-bit operations, traced call arguments, ranges, copy direction, gating, tail calls). Source run: the 263-function PIPE run of E9557 (worker `local-pipe-2`).

## 1. Verifier changes since E9557 [O]

- A function with no register write now fails the verifier (manual review): the trace cannot yet check return values,
  so a read-only accessor would otherwise pass with nothing checked. Applies to no item of batches 1-3.
- A note that shows an argument as the destination ("... -> arg0") fails when the trace writes the argument into
  the register. Rejected one note of the run (`0x00b844da`, stays LOCATED).
- The verifier note now states the traced readback instead of a fixed "yes".
Batches 1 and 2 still verify 15/15 and 22/22.

## 2. Batch 3 [O]

33 functions, verifier 33/33 PASS, `0x00b7f5aa` .. `0x00b833d6`, one per register:

| Registers | Traced store | Calls |
| --- | --- | --- |
| `0xF5410840`, `0xF5410848`, `0xF5410858`, `0xF5410878` .. `0xF54108E8` (step 0x10), `0xF5410900`, `0xF5410930`, `0xF5410950` .. `0xF5410980` (step 0x10), `0xF54109A8`, `0xF54109B0`, `0xF54109B8`, `0xF54109D0`, `0xF54109DC`, `0xF5410A00`, `0xF5410A18`, `0xF5410A2C`, `0xF5410A30`, `0xF5410A48`, `0xF5410A58`, `0xF5410A60`, `0xF5410A70`, `0xF5410A88`, `0xF5410A98`, `0xF5410AA0` | bit 31 := arg0 bit 0 (`bic #0x80000000; orr r0, r2, r0, lsl #31`), bits[30:0] kept; readback; `dsb sy` | flag-gated call `0xb7ee4a` (byte `0x01A684BE` == 1), then `0xb7ed80(0, 2, 0, 0)` (traced constants) |

Census: accessor functions DECODED -> 3,044 (51.08 %), overall 40.99 %.

## 3. Limits [U]

- Bit semantics, readback, gating and call arguments are machine-checked; register purpose is not claimed.
- The gate flag here is byte `0x01A684BE`; batches 1-2 use `0x01A684BD`.
