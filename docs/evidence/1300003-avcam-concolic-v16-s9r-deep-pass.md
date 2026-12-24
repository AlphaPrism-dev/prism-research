# E1300003 - av-cam.bin engine v16, deeper search: 272 more shard 9R functions to SPEC_READY

- **Date:** 2026-12-14
- **Status:** verified-offline
- **Shard:** [S9R_residue.json](../avcam-map/shards/S9R_residue.json), functions only (`decompiled: 8,219 -> 7,947`, `spec_ready: 47,616 -> 47,888`)
- **Overall score:** `97.37 % -> 97.43 %` (functions `92.93 % -> 93.12 %`), after [E1300001](1300001-avcam-concolic-v16-s9r-upgrades.md) and [E1300002](1300002-avcam-concolic-v16-s1c-s2b-upgrades.md)
- **Ledger:** [concolic-v16-s9r-upgrades-4.jsonl](../avcam-map/concolic-v16-s9r-upgrades-4.jsonl)
- **Tests:** `tests/test_avcam_concolic_v16_ledger.py` (covers all four 9R ledgers)

## 1. Method

The image, VM, engine, promotion rule and replay check are those of E1300001
(`av-cam.bin` SHA-256 `90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e`,
ORIL base `0x635c6000`). Only the search limit changed: 2,000 runs or 40 seconds
per function instead of 500 runs or 8 seconds. No camera, USB or `/dev/mem`
access was used.

## 2. Which rows were searched again

A random sample of 200 of the 7,428 open rows finished 12 (6 %) with the larger limit.
In that sample, rows that had at least two clean runs and missed exactly one branch side
finished 8 of 59 (14 %); the other groups finished 4 of 141. The second pass
therefore searched only that group: 2,134 rows besides the sample.

| | Rows | Promoted |
| --- | ---: | ---: |
| Random sample | 200 | 12 |
| Rows missing one branch side | 2,134 | 260 |
| **Total** | | **272** |

## 3. Result

| | Count |
| --- | ---: |
| Instructions in the promoted functions | 21,248 |
| Conditional branch and switch sites | 1,421 |
| Recorded clean runs | 1,556 |
| Rows that supply an MMIO word | 3 |
| Differences in three independent replays | 0 |

```powershell
python -m tools.research.avcam_concolic_v16_specs build --tar-root <firmware.tar_unpacked> --database <avcam_map.sqlite> --va-file <rows> --jobs 8 --max-runs 2000 --max-seconds 40 --progress <log> --out <ledger>
python -m tools.research.avcam_concolic_v16_specs verify --tar-root <firmware.tar_unpacked> --database <avcam_map.sqlite> docs/avcam-map/concolic-v16-s9r-upgrades-4.jsonl
```

## 4. Examined and not used: genuine OSAL failure states

Many open rows stop at the error side of an OSAL call, for example
`0x635e1360`, which tests the result of the message send `0x635dd3e8` to queue
`0x7a0020`. Producing that failure through the original `osal_uipc.ko` API was
tried: `osal_unreg_msg_queue_cb` returns `0xfffffc00` for this queue, because the queue was never registered.
After 64 genuine `osal_valloc_msg_wait` and `osal_snd_msg` calls the queue still
accepts messages, and the send inside the function still returns 0. The VM's
pools and queues have no limit that a run could reach, so no failure state was
supplied.

## 5. What stays open

7,947 shard 9R functions stay DECOMPILED. As before, most stop at a branch on a value
that no longer depends on a supplied input, typically an OSAL or kernel result.
