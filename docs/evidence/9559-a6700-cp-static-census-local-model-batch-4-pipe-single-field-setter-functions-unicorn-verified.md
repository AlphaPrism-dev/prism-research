# E9559 - ILCE-6700 CP static census, local-model batch 4: 48 PIPE single-field setter functions DECODED, Unicorn-verified

Date: 2026-12-04. Static only; no emulator run, no camera, no USB, no Ghidra server use. Method of E9556/E9557: local-model worker (`qwen3.5-35b-a3b`, LM Studio, local endpoint, no tools, strict JSON schema) gated against a static listing, then an independent Unicorn trace (64 trials, random r0-r3, register reads and RAM, calls stubbed with random r0; no model) as verifier, with the E9557 rules (per-bit operations, traced call arguments, ranges, copy direction, gating, tail calls). Source run: the 263-function PIPE run of E9557 (worker `local-pipe-2`). Verifier rules as in E9558.

## 1. Batch 4 [O]

48 functions, verifier 48/48 PASS. Each reads the register, changes one field, writes it, reads it back and issues
`dsb sy`; the traced store per function:

| Registers | Functions | Traced fields |
| --- | --- | --- |
| `0xF5411100`, `0xF5411104`, `0xF5411000`, `0xF5411004`, `0xF5410014` | `0x00b7ebce`, `0x00b7ec12`, `0x00b7f32a`, `0x00b7f36e`, `0x00b7f0fe` | [0]=arg0[0]; [3:0]=arg0[3:0]; [1:0]=arg0[1:0]; [0]=arg0[0]; [21:0]=arg0[21:0] |
| `0xF5410A2C` (7 functions) | `0x00b824a8` .. `0x00b8273a` | one bit each: 0, 3, 4, 7, 8, 15, 27 := arg0 bit 0; flag-gated call `0xb7ee4a` (byte `0x01A684BE`) then `0xb7ed80` |
| `0xF5412014` (7) | `0x00b83622` .. `0x00b8379c` | one bit each: 29, 28, 17, 16, 13, 12, 0 |
| `0xF5412018` (7) | `0x00b83872` .. `0x00b83a58` | one bit each: 28, 13, 12, 8, 3, 2, 1 |
| `0xF541201C` (13) | `0x00b83c10` .. `0x00b83f70` | bits 28, 27, 25, 24, 19, 13, 12, 9, 8, 7; [15:14]=arg0[1:0]; [6:4]=arg0[2:0]; [3:2]=arg0[1:0] |
| `0xF541203C`, `0xF5412040`, `0xF5412044` | `0x00b84284`, `0x00b84332`, `0x00b843b0`, `0x00b8445a`, `0x00b84584` | [31:24]=arg0[7:0] (`0x...203C`); [31:28]=arg0[3:0] (`0x...2040`); low byte cleared then ORed with arg0: [7:0]=arg0[7:0], [31:8] \|= arg0[31:8] (all three) |
| `0xF5411400` (3), `0xF5411408` | `0x00b846e2`, `0x00b84726`, `0x00b8476a`, `0x00b8493e` | [0]; [4]; [10:8]=arg0[2:0]; `0x00b8493e` writes the constant `0x3ff` (argument unused) |

Every function also calls `0xb7ed80`; only the `0xF5410A2C` group has the flag-gated call `0xb7ee4a`.
Census: accessor functions DECODED -> 3,092 (51.49 %), overall 41.06 %.

## 2. Limits [U]

- `0x00b844da` (`0xF5412044` [31:28]) stays LOCATED: its note showed the argument as the destination.
- Register purpose is not claimed.
