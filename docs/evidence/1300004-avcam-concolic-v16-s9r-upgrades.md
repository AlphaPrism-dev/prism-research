# E1300004 - av-cam.bin replay inputs derived from the branches (engine v16), 3,659 shard 9R functions to SPEC_READY

- **Date:** 2026-12-14
- **Status:** verified-offline
- **Shard:** [S9R_residue.json](../avcam-map/shards/S9R_residue.json), functions only (`decompiled: 11,878 -> 8,219`, `spec_ready: 43,957 -> 47,616`, total `56,782` unchanged)
- **Overall score:** `96.60 % -> 97.35 %` (functions `90.35 % -> 92.87 %`)
- **Ledger:** [concolic-v16-s9r-upgrades-1..3.jsonl](../avcam-map/)
- **Engine:** `tools/research/avcam_concolic_v16_specs.py` with `avcam_concolic_tracer.py` and `avcam_concolic_solver.py`
- **Tests:** `tests/test_avcam_concolic_engine.py` (hermetic), `tests/test_avcam_concolic_v16_ledger.py`

## 1. Inputs

| Item | Value |
| --- | --- |
| `av-cam.bin` (ILCE-6400 2.00 updater) | 16,674,456 B, SHA-256 `90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e`, ORIL base `0x635c6000` |
| Linked VM | `LinkedHarnessV15` of [E7060](7060-avcam-linked-scale-engine-v15-upgrades.md): `vmlinux.bin`, the kernel modules, the preset and `DmmConfig.bin` from the same updater |
| Index | `avcam_indexer build`, then `avcam_indirect apply` (58,144 functions) |
| Tools | Python 3.14.5, Unicorn 2.1.4, Capstone 5.0.9 |

All addresses belong to build `90d515cf`. No camera, USB or `/dev/mem` access was used.

## 2. What was left over, and why

E7060 scanned every open 9R function and closed 296. It tries fixed tables of
values in each argument and memory word. A branch such as
`r1 == [r0+0x21c]`, or `(x / 10) == 7`, is rarely hit by a table.

The v16 engine follows the values. It traces which supplied input each compared
value came from, works backwards to an input that should take the other side,
and runs the original bytes again with it. The tracer and the solver only
propose inputs. Neither is evidence.

## 3. Promotion rule

A row moves from DECOMPILED to SPEC_READY only if clean concrete runs of the
original bytes together

1. execute every local instruction of the function, including the instructions
   inside `IT` blocks;
2. take both sides of every conditional branch and every arm of every switch;
3. return with the stack pointer and the callee-saved registers restored;
4. reach no service stub and no unhandled external call.

At least two clean runs are required. This is the rule of E7055 to E7060,
with one part made stricter: the v15 rule also accepted a branch side as impossible
after a call to a constant-return function. v16 does not use that argument.
It keeps the two exhaustive bit-mask rules (E7041, E7055); no promoted row uses one.

Every row records the exact inputs of its runs: the snapshot, `r0..r3`, each
supplied memory word and the returned `r0`. `verify` replays only those
recorded inputs, in reverse order, in fresh processes and without the solver. It
then repeats each run with the tracer to check that the emulator left no
`av-cam.bin` instruction out, rebuilds the row and compares it.

### Three faults found and fixed while building the ledger

1. **State carried over between runs.** The inherited harness restores most state
   between two runs, but not the firmware's own writes to its `.data` and
   `.bss`. In a first trial 3 of 10 rows failed the independent replay. The v16
   harness saves each page before its first write, by guest code or by the VM's
   own services, and puts all of them back after the run.
2. **Constants were supplied as inputs.** The section bounds taken from E7049
   (`.data` copied from `0x63dd6000` to `0x64400000`) are wrong for this image. The ORIL
   header words at `0x635c60b8` give `.data` as `0x644d3380` with size
   `0xcee64`, the GOT follows at `0x645a21e4`, and the constants run
   from `0x63dd6000` to the last nonzero byte at `0x640395ed`. With the wrong bounds, 266
   rows supplied a constant, a GOT slot, a link-time pointer or an address beyond the image.
   They were removed and searched again under the correct bounds.
3. **The emulator leaves instructions out.** Unicorn 2.1.4 can carry the state of a
   Thumb `IT` block past a skipped conditional load or store. The first
   instruction after the next jump is then treated as conditional and may not
   execute. Example: `0x637a82d8` branches to `0x637a82de`, but execution
   continues at `0x637a82e2`. Attaching a memory-read hook avoids most cases. The tracer
   now checks every transfer inside `av-cam.bin`, and a run with a missing
   instruction counts as failed. This removed 44 rows.

**Lead for the earlier ledgers:** faults 2 and 3 come from shared code and from
Unicorn. The v2 to v15 rows do not record their inputs, so it was not
established whether any of them is affected, and none was changed.

## 4. Result

| | Count |
| --- | ---: |
| Open 9R rows examined | 11,565 |
| Promoted | 3,659 |
| Instructions in the promoted functions | 240,994 |
| Conditional branch and switch sites | 18,763 |
| Recorded clean runs | 21,660 |
| Differences in two full independent replays | 0 |

```powershell
python -m tools.research.avcam_concolic_v16_specs build --tar-root <firmware.tar_unpacked> --database artifacts/analysis/avcam-map/avcam_map.sqlite --jobs 8 --max-runs 500 --progress <log> --out <ledger>
python -m tools.research.avcam_concolic_v16_specs verify --tar-root <firmware.tar_unpacked> --database artifacts/analysis/avcam-map/avcam_map.sqlite --jobs 6 docs/avcam-map/concolic-v16-s9r-upgrades-*.jsonl
```

The build stops a function after 500 runs or 8 seconds, so a slower machine can
find fewer rows. The engine was also corrected while the search ran, so a fresh
build can return a slightly different set. `verify` has no such limit and is repeatable.

## 5. No double credit

The ledgers list 11,908 open 9R rows, but the shard counts 11,878. Two causes
were found, and both groups were left out of this slice:

- **229 rows are counted in another shard.** The shard totals come from the
  index at commit `c7835bc18`. Later index builds moved functions between
  shards. Rebuilding with that commit reproduces all ten totals exactly, and
  [function-owners.tsv](../avcam-map/function-owners.tsv) now records the
  owner of the 1,362 functions outside 9R.
- **114 more rows are named in shard notes**, mostly because they were promoted one at a
  time without a ledger row.

This leaves 11,565 rows.

**Lead, not corrected here:** the existing 9R ledgers also hold 256 SPEC_READY
rows whose owner is another shard. Whether the 9R counter includes them was not
established, and the old counters were not changed.

## 6. Assumptions and limits

- A supplied word is an assumption about the caller's object, a global variable
  or a hardware register. The runs show what the code does with that value, not
  that the camera ever holds it. 84 rows supply at least one MMIO word and 211 rows
  at least one word of initialised `.data`.
- Code, constants, the GOT, link-time pointers in `.data` and kernel or module
  state are never supplied. `check_ledger` and `verify` refuse such addresses.
- Where a function calls through a supplied pointer, the engine offers four
  original leaves: return `r0` unchanged, return 0, return 1, or return the field at `+0x2c`.
  The real callee is not identified by this record.
- SPEC_READY here is the local contract of a function. It does not name the
  function's role in the camera.
- The VM runs one thread. Waiting, interrupts and DMA completion are not modelled.

## 7. What stays open

The engine left 7,906 of the 11,565 rows open:

| Reason | Rows |
| --- | ---: |
| Search ended with a branch side, an instruction or a clean run missing | 7,619 |
| No complete control-flow graph | 169 |
| No caller or pointer proves the entry | 77 |
| Address outside the code range | 29 |
| More than 2,048 instructions | 12 |

In about two thirds of the 7,619 rows, the first branch side that was never reached follows a
call. In a sample of 70 open rows from the first part of the image, 59 stopped at a branch whose value no longer depended on a
supplied input, typically a result from the OSAL or kernel layer. The most frequent
direct callees are the message send `0x635dd3e8` and its neighbours
`0x635dd420`, `0x635dd404`, `0x635dd43c` and `0x635dd5a8`. Their error
returns need a real OSAL failure state, such as an exhausted pool or a full
queue. Supplying the return value would be a faked reply, so it was not done.
