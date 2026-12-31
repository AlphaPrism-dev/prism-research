# E1300036 - av-cam.bin shard 9R: nine functions to SPEC_READY from hand-derived start inputs

- **Date:** 2026-12-30
- **Status:** verified-offline
- **Shard:** [S9R_residue.json](../avcam-map/shards/S9R_residue.json), functions only (`decompiled: 7,947 -> 7,938`, `spec_ready: 47,888 -> 47,897`)
- **Ledger:** [concolic-v16-s9r-upgrades-5.jsonl](../avcam-map/concolic-v16-s9r-upgrades-5.jsonl)
- **Start inputs:** [concolic-v16-s9r-seeds-5.json](../avcam-map/concolic-v16-s9r-seeds-5.json)
- **Tests:** `tests/test_avcam_concolic_v16_ledger.py`

## 1. Inputs and method

`av-cam.bin` of the ILCE-6400 2.00 updater, SHA-256
`90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e`, ORIL base
`0x635c6000`. The VM, the engine and the promotion rule are those of
[E1300003](1300003-avcam-concolic-v16-s9r-deep-pass.md): clean runs of the
original bytes execute every local instruction and take every side of every
conditional branch, with no service stub and no unhandled external call. No
camera, USB or `/dev/mem` access was used.

After E1300003, 1,847 open 9R rows with at least two clean runs lack exactly one
branch side. Most of these branches test a value that a call returned, and many
others look impossible in the disassembly. This record takes nine small functions
whose last side depends on supplied state. Their inputs were derived by hand and
passed with `--seed-file`. A seed is only a proposal. It counts through its
concrete runs, and the ledger records the inputs of every run that is kept.

```powershell
python -m tools.research.avcam_indexer index <av-cam.bin> --out artifacts/analysis/avcam-map
python -m tools.research.avcam_indirect --db <avcam_map.sqlite> --image <av-cam.bin> apply
python -m tools.research.avcam_concolic_v16_specs build --tar-root <firmware.tar_unpacked> --database <avcam_map.sqlite> --va-file <the nine rows> --jobs 3 --max-runs 3000 --max-seconds 40 --seed-file docs/avcam-map/concolic-v16-s9r-seeds-5.json --out <ledger>
python -m tools.research.avcam_concolic_v16_specs verify --tar-root <firmware.tar_unpacked> --database <avcam_map.sqlite> --jobs 2 docs/avcam-map/concolic-v16-s9r-upgrades-5.jsonl
```

## 2. Result

| Function | Instructions | Branch sites | Runs | Missing side, and the input that reaches it |
| --- | ---: | ---: | ---: | --- |
| `0x63603068` | 60 | 7 | 8 | `0x6360309a -> 0x636030e8`: both presence words zero |
| `0x636a66a4` | 68 | 3 | 5 | `0x636a66e0 -> 0x636a6760`: a 64-bit difference of zero across a wrap |
| `0x63828214` | 60 | 7 | 4 | `0x63828274 -> 0x6382827e`: a table entry above the limit |
| `0x639d5ce0` | 69 | 6 | 4 | `0x639d5d48 -> 0x639d5d4a`: an enabled entry of type `0xb4` |
| `0x63cec33c` | 45 | 3 | 4 | `0x63cec386 -> 0x63cec398`: the first check returns 1 with a count of 1 or 2 |
| `0x63d06372` | 84 | 7 | 6 | `0x63d063a2 -> 0x63d06418`: an upper halfword of `0xffff` |
| `0x63d6b1ba` | 44 | 3 | 3 | `0x63d6b1fa -> 0x63d6b1fc`: a quotient above `0x3f8` |
| `0x63d89bec` | 46 | 9 | 8 | `0x63d89c36 -> 0x63d89c4a`: first type byte 1, second type byte not 1 |
| `0x63dbb980` | 64 | 9 | 7 | `0x63dbb9fe -> 0x63dbba04`: result 1 while the previous result is set |
| **Total** | **540** | **54** | **49** | |

`verify` replayed the 49 recorded inputs in fresh processes with 0 differences.
It also found no `av-cam.bin` instruction left out by the emulator, which is the
known Unicorn 2.1.4 fault after a skipped predicated load or store.

The first version of the `0x63828214` seed replaced the pointer at `0x645328ec`.
That word is a link-time pointer, so `verify` rejected the row. The final seed keeps
the pointer and supplies the entry that it addresses, `0x642e5448`.

## 3. Observed behavior

These contracts come from the disassembly and the replays. The names of the
structures are not known.

- **`0x63603068`** returns 0 or 1. It returns 0 when the type byte is not 1, bit 1
  of `+0x40` is clear, or both words at `+0x34` and `+0x38` are zero. Otherwise it
  compares the 24-bit successor of a stored position with a window of half the
  24-bit range, including the wrap.
- **`0x636a66a4`** compares the word pair at `+0xd0/+0xd4` with `r1/r2`. It returns
  1 only when the first words are equal and the stored second word is not smaller.
  When the stored first word is ahead and the 64-bit difference exceeds `0xdbba0`
  (900,000), it also makes three report calls.
- **`0x63828214`** walks table entries with a stride of `0x320` and calls
  `0x638280ac` for the entries selected by a range. One loop handles a range that
  wraps and the other a range that does not.
- **`0x639d5ce0`** copies `0x18c` bytes to `+0x3340`, checks the word
  `0x4d50444d` at `+0x3350`, and handles the 5-byte entries that follow. Each entry
  type selects a handler from a table in the object. Types `0xb0..0xcf` also set
  the output byte at `+0xec`.
- **`0x63cec33c`** combines three checks into the bytes at `+0` and `+1`. A count
  argument other than 1 or 2 clears both.
- **`0x63d06372`** shifts the words at `+8` and `+0xc` right by the same amount
  until both fit in 16 bits and stores them as bytes. It returns 0 at once when the
  halfword at `+0x1c` is `0x19c` or more.
- **`0x63d6b1ba`** fills a small descriptor. In mode 2 the size field is a
  multiple of 8 for a total of `0x160000` and `0x110` otherwise, with a limit of
  `0x3f8`.
- **`0x63d89bec`** reads one or two typed values, selected by the low three option
  bits, and combines them into the word at `r1 + 0xc`. A type byte other than 1
  gives the return value 1.
- **`0x63dbb980`** updates a result byte at `+0x65` and a saturating counter byte at
  `+0x64`. The counter returns to 0 when the result changes from set to clear.

## 4. Assumptions

Every supplied word is an assumption about the caller or a global, not an
observed camera state. The ledger lists all of them. Besides argument registers and
fields of supplied objects:

- `0x63cec33c` and `0x63dbb980` get one stack argument (`0x0021fe00`).
- `0x63603068` gets `0x641b08f4`, `0x63dbb980` gets `0x6448f9a4`, and
  `0x63828214` gets `0x642e5440`, `0x642e5448` and `0x642f3c24`.
- `0x63d89bec` gets words in the VM's scratch objects (`0x00024000`,
  `0x00024008`, `0x00044008`).

No code, constant, link-time pointer or MMIO word is supplied.

## 5. What stays open

7,938 shard 9R functions stay DECOMPILED. In the group read for this record, these
rows miss a side that the disassembly appears to rule out, so they were not
promoted: `0x63cfbdfe`, `0x63d3f0c2`, `0x63d97192`, `0x63dbe55a`, `0x63ab7b0c`,
`0x63d96496`, `0x63bf620c`, `0x63cf4236` and `0x637d250c`. The dead-edge rules of the engine do
not prove them. `0x63cbdec8`, `0x63c2875e`, `0x63cef65a` and `0x63d5a710` were
tried without an accepted run.
