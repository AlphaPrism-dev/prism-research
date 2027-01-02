# E1300034 - av-cam.bin shard 2B: five functions to SPEC_READY from hand-derived start inputs

- **Date:** 2026-12-30
- **Status:** verified-offline
- **Shard:** [S2B_sensor_readout.json](../avcam-map/shards/S2B_sensor_readout.json), functions only (`decompiled: 49 -> 44`, `spec_ready: 118 -> 123`)
- **Overall score:** `97.4253 % -> 97.4263 %` (functions `93.1155 % -> 93.1190 %`)
- **Ledger:** [concolic-v16-s2b-upgrades-2.jsonl](../avcam-map/concolic-v16-s2b-upgrades-2.jsonl)
- **Start inputs:** [concolic-v16-s2b-seeds-2.json](../avcam-map/concolic-v16-s2b-seeds-2.json)
- **Tests:** `tests/test_avcam_concolic_v16_s1c_s2b_ledger.py`

## 1. Inputs and method

`av-cam.bin` of the ILCE-6400 2.00 updater, SHA-256
`90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e`, ORIL base
`0x635c6000`. The VM, the engine and the promotion rule are those of
[E1300002](1300002-avcam-concolic-v16-s1c-s2b-upgrades.md): clean runs of the
original bytes execute every local instruction and take every side of every
conditional branch, with no service stub and no unhandled external call. No
camera, USB or `/dev/mem` access was used.

The open rows are the 49 functions that E1300002 left. One has no proven entry.
Searching the other 48 again with a larger limit (6,000 runs or 60 seconds per
function) promoted none. Several
rows lacked one to three branch sides, and some of these need inputs that the
solver cannot derive, for example the inverse of a division helper.
`avcam_concolic_v16_specs build` now accepts `--seed-file`: inputs that the
search runs first. A seed is only a proposal. It counts through its concrete
runs, and the ledger records the inputs of every run that is kept.

```powershell
python -m tools.research.avcam_indexer index <av-cam.bin> --out artifacts/analysis/avcam-map
python -m tools.research.avcam_indirect --db <avcam_map.sqlite> --image <av-cam.bin> apply
python -m tools.research.avcam_concolic_v16_specs build --tar-root <firmware.tar_unpacked> --database <avcam_map.sqlite> --va-file <the five rows> --jobs 2 --max-runs 2000 --max-seconds 40 --seed-file docs/avcam-map/concolic-v16-s2b-seeds-2.json --out <ledger>
python -m tools.research.avcam_concolic_v16_specs verify --tar-root <firmware.tar_unpacked> --database <avcam_map.sqlite> --jobs 2 docs/avcam-map/concolic-v16-s2b-upgrades-2.jsonl
```

## 2. Result

| Function | Instructions | Branch sites | Runs | What was missing, and the input that reaches it |
| --- | ---: | ---: | ---: | --- |
| `0x63769612` | 74 | 6 | 4 | `0x637696c6 -> 0x637696d8`: a table with no bit above bit 16 |
| `0x63b29038` | 73 | 0 | 2 | instruction `0x63b2907e`: byte `+0x40` above bytes `+0x3e` and `+0x3f` |
| `0x63b3cd9c` | 172 | 9 | 7 | `0x63b3cf20 -> 0x63b3cf36` and `0x63b3cf2c -> 0x63b3cf36`: heights `0xffff` and `0xfffd` |
| `0x63b3f418` | 128 | 12 | 8 | `0x63b3f4c8 -> 0x63b3f4ee`: height at least 30 times the divisor at `+4` |
| `0x63b3f8a4` | 318 | 14 | 11 | `0x63b3fa38`, `0x63b3fa70`, `0x63b3fafe`: a window already within the size limits, for which both setup helpers return 0 |
| **Total** | **765** | **41** | **32** | |

`verify` replayed the 32 recorded inputs in fresh processes with 0 differences.
It also found no `av-cam.bin` instruction left out by the emulator, which is the
known Unicorn 2.1.4 fault after a skipped predicated load or store.

## 3. Observed behavior

These contracts come from the disassembly and the replays. The names of the
structures are not known.

- **`0x63769612`** converts 99 rows of 16 bytes, starting at `[r1] + 0x78c`, to
  pairs of 16-bit values. Each pair is the words at row `+4` and `+0xc` times
  `0x40000000 / word(+8)`, rounded and shifted right by 17, with a limit of
  `0xffff`. A zero divisor gives `0xffff` for both. The output goes to
  `[r1] + 0xdbc`, or to the pointer at `r1 + 4` when `r2` is 1 and that pointer is
  not zero. The function logs the OR of all input bits from bit 17 up when it is
  not zero.
- **`0x63b29038`** only reports: five log calls with fields of the structures in
  `r0` and `r1`. One of the values is the maximum of the bytes at `+0x3e`,
  `+0x3f` and `+0x40`.
- **`0x63b3cd9c`** computes the four halfwords at `r0 + 0x68..0x6e`. They are
  scaled by the size ratio to the structure in `r1`, or copied from
  `+0x1a..+0x20` when the byte at `r1 + 1` or a global byte is not zero. Option
  bits can replace them with debug values. When the byte at `+0xe1` is not zero,
  the halfword at `+0x6e` is rounded up to a multiple of 6 and stored in 16 bits.
  For a height of `0xffff` or `0xfffd` that store wraps. The function then reports
  the inconsistent value.
- **`0x63b3f418`** checks a region against fixed limits: width at most `0x1359`,
  height at most `0xe63` (each also limited by an argument-dependent minimum), and
  quotients of at least 40 by 30 and 64 by 48 for the divisors at `+2/+4` and
  `+6/+8`. Each failure is reported once. Bits 0 to 5 of the byte at `0x6449a9f8`
  hold the reports already made.
- **`0x63b3f8a4`** clips a window to the frame size at `+0x18/+0x1a`, then widens
  or narrows it to 64..`0x1359` by 48..`0xe63` (at most the frame size) with the helper `0x63db2a9e`. The
  helper returns 0 when the window already fits. The function passes the window with a
  40 by 30 and a 64 by 48 grid to `0x63b25810` and `0x63b25b38`, and calls
  `0x63b3f418` for the check.

## 4. Assumptions

Every supplied word is an assumption about the caller or a global, not an
observed camera state. The runs supply argument registers, fields of the
argument structures, and these words of writable firmware memory:

- `0x6455e734` (zero, in `0x63b29038`): without it the log output passes the
  VM's limit of 35,000 instructions
- `0x64499970` and `0x6449a9e0` (in `0x63b3cd9c`)
- `0x6449a9f8` (in `0x63b3f418` and `0x63b3f8a4`)
- `0x64439fd8` and `0x6443a004` (in `0x63b3f8a4`)

No code, constant, link-time pointer or MMIO word is supplied. The heights
`0xffff` and `0xfffd` show that the wrap exists in the code. They do not show that a
camera mode produces them.

## 5. What stays open

- `0x63b3cbb8` stays DECOMPILED. Index -24 reaches its last open instruction,
  the predicated store `0x63b3cbe0`. After that run, runs with the ordinary
  indexes 0, 1 and 2 fault, and the tracer reports an instruction left out. The same
  indexes run clean when they come first. The row was dropped instead of ordering
  the runs around the emulator fault.
- `0x63b34304` was tried and not promoted. A zero size at `+8` or `+0xa` reaches the
  missing report, but the run then stops in the division by that size.
- The other rows were not solved. Several stop on a value returned by the OSAL layer,
  for example `0x63b28fd4`, `0x63b2ad26` and `0x63b3ac6c`, which test the result
  of `0x63d40602`.
