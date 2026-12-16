# E1300002 - av-cam.bin engine v16 on shards 1C and 2B: 90 functions to SPEC_READY

- **Date:** 2026-12-14
- **Status:** verified-offline
- **Shards:** [S1C_memory_dma.json](../avcam-map/shards/S1C_memory_dma.json) (`decompiled: 176 -> 125`, `spec_ready: 160 -> 211`) and [S2B_sensor_readout.json](../avcam-map/shards/S2B_sensor_readout.json) (`decompiled: 88 -> 49`, `spec_ready: 79 -> 118`), functions only
- **Overall score:** `97.35 % -> 97.37 %` (functions `92.87 % -> 92.93 %`), on top of [E1300001](1300001-avcam-concolic-v16-s9r-upgrades.md)
- **Ledgers:** [concolic-v16-s1c-upgrades-1.jsonl](../avcam-map/concolic-v16-s1c-upgrades-1.jsonl), [concolic-v16-s2b-upgrades-1.jsonl](../avcam-map/concolic-v16-s2b-upgrades-1.jsonl)
- **Tests:** `tests/test_avcam_concolic_v16_s1c_s2b_ledger.py`

## 1. Inputs and method

The same image, VM, engine and promotion rule as E1300001: `av-cam.bin` SHA-256
`90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e`, ORIL base
`0x635c6000`, `LinkedHarnessV15` with page restore and the instruction-skip
check. The search limit was raised to 800 runs or 15 seconds per function.
No camera, USB or `/dev/mem` access was used.

## 2. Which rows were open

The ledgers list almost none of these shards' DECOMPILED functions, because
E4008, E4009, E4011 and E4012 graded them in their tests. The open rows here
are the functions that [function-owners.tsv](../avcam-map/function-owners.tsv)
assigns to 1C or 2B, minus those the test lists grade SPEC_READY:

| Shard | Owned | SPEC_READY in the test lists | Open | Shard counter |
| --- | ---: | ---: | ---: | ---: |
| 1C | 336 | 160 | 176 | 176 |
| 2B | 167 | 79 | 88 | 88 |

Both open counts equal the shard counters, so no row is credited twice.

## 3. Result

| | 1C | 2B |
| --- | ---: | ---: |
| Promoted | 51 | 39 |
| Instructions | 5,743 | 3,259 |
| Conditional branch and switch sites | 328 | 262 |
| Recorded clean runs | 357 | 253 |
| Rows that supply an MMIO word | 1 | 6 |
| Differences in two independent replays | 0 | 0 |

The 1C search first promoted 52 rows. The independent replay rejected
`0x63b8c0b4`: in one run Unicorn left out the instruction at `0x63b8c2c8`
(fault 3 of E1300001). The row was removed.

```powershell
python -m tools.research.avcam_concolic_v16_specs build --tar-root <firmware.tar_unpacked> --database <avcam_map.sqlite> --va-file <open rows> --jobs 5 --max-runs 800 --max-seconds 15 --progress <log> --out <ledger>
python -m tools.research.avcam_concolic_v16_specs verify --tar-root <firmware.tar_unpacked> --database <avcam_map.sqlite> docs/avcam-map/concolic-v16-s1c-upgrades-1.jsonl docs/avcam-map/concolic-v16-s2b-upgrades-1.jsonl
```

## 4. Assumptions and what stays open

- Supplied words are assumptions about the caller, globals or hardware
  registers, as in E1300001. The contracts do not name a function's role.
- 1C keeps 125 DECOMPILED functions: 92 searches ended incomplete, 20 have no proven entry,
  10 have no complete control-flow graph, 2 exceed 2,048 instructions, and one was rejected by the replay.
- 2B keeps 49: 48 searches ended incomplete and one has no proven entry.
