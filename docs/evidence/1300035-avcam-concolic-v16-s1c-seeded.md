# E1300035 - av-cam.bin shard 1C: eight functions to SPEC_READY

- **Date:** 2026-12-30
- **Status:** verified-offline
- **Shard:** [S1C_memory_dma.json](../avcam-map/shards/S1C_memory_dma.json), functions only (`decompiled: 125 -> 117`, `spec_ready: 211 -> 219`)
- **Ledger:** [concolic-v16-s1c-upgrades-2.jsonl](../avcam-map/concolic-v16-s1c-upgrades-2.jsonl)
- **Start inputs:** [concolic-v16-s1c-seeds-2.json](../avcam-map/concolic-v16-s1c-seeds-2.json)
- **Tests:** `tests/test_avcam_concolic_v16_s1c_seeded_ledger.py`

## 1. Inputs and method

`av-cam.bin` of the ILCE-6400 2.00 updater, SHA-256
`90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e`, ORIL base
`0x635c6000`. The VM, the engine and the promotion rule are those of
[E1300002](1300002-avcam-concolic-v16-s1c-s2b-upgrades.md): clean runs of the
original bytes execute every local instruction and take every side of every
conditional branch, with no service stub and no unhandled external call. No
camera, USB or `/dev/mem` access was used.

E1300002 left 92 open 1C rows with an incomplete search. This record covers the
rows that lacked at most three branch sides and 13 instructions. A longer search
(6,000 runs or 45 seconds per function) finished `0x638d29a8` and
`0x63acd394`. The other six use start inputs that were derived by hand from the
disassembly and passed with `--seed-file`. A seed is only a proposal. It counts
through its concrete runs, and the ledger records the inputs of every run that
is kept.

```powershell
python -m tools.research.avcam_indexer index <av-cam.bin> --out artifacts/analysis/avcam-map
python -m tools.research.avcam_indirect --db <avcam_map.sqlite> --image <av-cam.bin> apply
python -m tools.research.avcam_concolic_v16_specs build --tar-root <firmware.tar_unpacked> --database <avcam_map.sqlite> --va-file <the eight rows> --jobs 2 --max-runs 6000 --max-seconds 90 --seed-file docs/avcam-map/concolic-v16-s1c-seeds-2.json --out <ledger>
python -m tools.research.avcam_concolic_v16_specs verify --tar-root <firmware.tar_unpacked> --database <avcam_map.sqlite> --jobs 2 docs/avcam-map/concolic-v16-s1c-upgrades-2.jsonl
```

## 2. Result

| Function | Instructions | Branch sites | Runs | Input that completed it |
| --- | ---: | ---: | ---: | --- |
| `0x637a5f60` | 49 | 3 | 3 | `r1 = 2`, and a non-zero byte at `0x644876b4` |
| `0x63873f30` | 116 | 6 | 4 | byte `0x64418b57` different from the halfword at `0x64418b58`, with a byte `0x8e` before the write pointer |
| `0x638d29a8` | 60 | 3 | 5 | longer search |
| `0x639d3e04` | 107 | 7 | 7 | index 2 in `r2` with its two enable bytes set |
| `0x63a5a846` | 136 | 12 | 10 | table rows whose third byte is `0xff` |
| `0x63acd394` | 79 | 1 | 2 | longer search |
| `0x63b3557c` | 114 | 6 | 6 | bit 3 of the option byte at `0x64439f52` |
| `0x63b4d870` | 118 | 20 | 18 | mode words at `r0 + 0x2b0/0x2d8/0x6e8`, option bytes and a stack argument |
| **Total** | **779** | **58** | **55** | |

`verify` replayed the 55 recorded inputs in fresh processes with 0 differences.
It also found no `av-cam.bin` instruction left out by the emulator, which is the
known Unicorn 2.1.4 fault after a skipped predicated load or store.

## 3. Observed behavior

These contracts come from the disassembly and the replays. The names of the
structures are not known.

- **`0x637a5f60`** stores `r0`, calls the setter `0x637e65ec` for `r1 = 1` or
  `0x637e65fc` for `r1 = 2`, and writes -2 to `[r2]`. It then adds the
  result of `0x637f9b0c` to the stored value when the byte at `0x644876b4` is not
  zero, and subtracts it otherwise.
- **`0x63873f30`** has two cases, selected by a halfword flag. With the flag set
  it searches forwards from the position returned by `0x6387a2c8` for a byte `0x90`
  and passes the distance to `0x6387a29c`. With the flag clear it appends six halfwords at the write pointer `0x64309e4c` when
  they still fit in the buffer. When the byte at `0x64418b57` and the halfword at
  `0x64418b58` differ, it searches backwards from that position
  for a byte `0x8e` and passes the negative distance to the same helper.
- **`0x638d29a8`** classifies two mode words of a context with `0x638d2664` and
  `0x638d2608`. Classes outside the expected ranges end in the report call
  `0x6393ff78`.
- **`0x639d3e04`** returns at once when the byte at `r0 + 0x1908` is set or one
  of the two enable bytes for the index in `r2` is zero. Otherwise it formats a text
  record with `0x639d3db4` and sends it with `0x639d3af8`. Index 2 takes the
  identifier byte from `+0xd` instead of the index position.
- **`0x63a5a846`** checks a transfer descriptor. The bytes at `+1` and `+2` must
  be at most `0x15`. Bits 2 to 4 of the first byte select which of them is translated
  through the three-byte rows at `0x63f5e6b1`. A row with `0xff` in its third byte
  (1, 9, 10 and 11) returns -9. The function returns -3 when `0x63a5a094` reports
  the channel busy, which it reads from the register at `+0x110` of the channel.
- **`0x63acd394`** optionally logs, then fills blocks of the structure in `r0`
  through helper calls. The log gate is its only branch.
- **`0x63b3557c`** selects a mode from its arguments and option bits, converts
  four halfwords in two pairs with the helpers `0x63db2196`, `0x63db21b4`,
  `0x63db21ca` and `0x63db21e0`, and stores them at the pointer in the third stack
  argument.
- **`0x63b4d870`** returns 0 or 1 from the mode words of the structure in `r0` and
  option bytes. The last word tested, a global override byte, can force
  either result.

## 4. Assumptions

Every supplied word is an assumption about the caller, a global or a register, not
an observed camera state. The ledger lists all of them. Besides argument
registers, object fields and words of `.data` and `.bss`:

- `0x639d3e04`, `0x63b3557c` and `0x63b4d870` get stack arguments
  (`0x0021fe00..0x0021fe3f`).
- `0x63a5a846` gets one MMIO word: `0xf0102110 = 1`, bit 0 of the channel register
  that the function polls, in the run that returns -3.
- `0x638d29a8` gets one word in one of the VM's scratch objects, at `0x0001a724` or
  `0x240d0724`, which is the field `+0x6724` of its context object in that run.

No code, constant or link-time pointer is supplied.

## 5. What stays open

117 shard 1C functions stay DECOMPILED. From the group examined here:

- `0x6392c2d6` stays open: its last instruction is the predicated load
  `0x6392c32a`, followed by a skipped predicated load. A seed for it did not give an
  accepted run.
- Four rows miss a side that the disassembly appears to rule out: `0x637cf344`
  (a value stored as 0 or 2 is compared with 1), `0x6397cfdc` (two bit masks that
  together cover all eight cases), `0x63888b18` (an unsigned value above 1 tested
  for at most 1) and `0x63821254` (a negative product of a value that is at least
  5). The dead-edge rules of the engine do not prove these, so the rows were not
  promoted.
- `0x63b2b71a`, `0x637ab424`, `0x637902f8` and the rows that test an OSAL result,
  such as `0x63aca734` and `0x63acb408`, were not solved.
