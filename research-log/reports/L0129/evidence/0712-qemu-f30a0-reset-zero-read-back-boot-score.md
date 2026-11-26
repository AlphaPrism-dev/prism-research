# E0712 — Boot score for reset-0 read-back registers at `0xF30A0010`..`0xF30A001C`

Date: 2026-11-25 (measurement date). Written 2026-11-26.

This record covers one emulator change: four configuration offsets at `0xF30A0010`, `0xF30A0014`,
`0xF30A0018` and `0xF30A001C`, which the guest reads once before its first write, are given
read-back rows that start at 0. **The reset value is a declared assumption approved by the human:**
the true value was never captured on hardware, and 0 is what the catch-all returned. The scores
below were produced by this project's boot scorer (oracle version 3) on the scored build. This
record does not claim any physical camera result.

## Declared assumption

The four offsets are read once before their first write in the baseline boot. Their reset value
was never captured on hardware. The change makes each offset a read-back register that starts at 0
and returns the guest's last write after a write. The code marks each new row `ASSUMED reset 0`,
and the table comment calls it a `DECLARED ASSUMPTION` approved by the human on 2026-11-25. The
true reset value remains uncaptured.

## Observation

Before the change, the baseline boot listed 65 distinct unmodelled address pairs and 41 unmodelled
reads. Eight of those pairs are the reads and writes of the four offsets: `read 0x30A0010`,
`write 0x30A0010`, `read 0x30A0014`, `write 0x30A0014`, `read 0x30A0018`, `write 0x30A0018`,
`read 0x30A001C` and `write 0x30A001C`.

In the baseline access order, `+0x010` is read, written with 0, read, written with `0x100`, and
read; `+0x014` has the same order; `+0x018` and `+0x01C` are read, written with `0x100`, and read.
The first read of each offset was answered by the catch-all, which returned 0.

## Change

The change is in the board file of the `qemu-a6400` overlay:

- **Four rows:** `CXD90045_F292_RF` rows are added at relative offsets `0x010`, `0x014`, `0x018`
  and `0x01C` of the existing `cxd90045_f30a0_rules` table. Each row string says
  `ASSUMED reset 0` and gives the observed access order.
- **Window widened:** the `cxd90045_f292_create` call for `0xF30A0000` changes size from `0x10` to
  `0x20`, covering `+0x00`..`+0x1F`. The existing `+0x004` and `+0x008` rows are kept.
- **Offsets without a row:** `+0x000` and `+0x00C` keep no row, so the helper still logs them as
  unmodelled if touched.
- **Read path:** a read of a new offset returns the stored word: 0 before the first write and the
  guest's last write after a write. This is what the table comment and row strings say.
- **Tests:** a new static check, `test_qemu_l0129_f30a0_reset0.py`, checks the rows, the assumed
  reset text, the single window at `0xF30A0000` with size `0x20`, and that the `+0x1280` fill window
  is untouched, without a QEMU boot. The earlier `test_qemu_l0126_f30a0_rf.py` changes only the
  window size (`0x10` to `0x20`), the expected row set (two rows to six) and the out-of-scope set
  (empty).

## Result

Each column is one score file as recorded. No values are averaged.

| Measure | Baseline | Scored rerun | Promotion |
| --- | --- | --- | --- |
| Identity check | ok | ok | ok |
| Final sequencer step | 42 of 43, `0x897F` | same | same |
| Mismatch count | 0 | 0 | 0 |
| Distinct unmodelled pairs | 65 | **57** | **57** |
| Unmodelled reads | 41 | 37 | 37 |
| Accesses to unmodelled space | 1,236 | 1,161 | 1,228 |
| `t_reach` | 52.06 / 51.93 s | 52.12 s (runs 47.14 / 52.12 s) | 52.31 s (runs 52.07 / 52.31 s) |
| Host load1 max | 1.94 / 2.03 | 1.33 / 1.83 | 1.54 / 1.53 |
| Contended host | no | no | no |

- **Every run:** the quoted files contain six runs in total (two baseline, two scored rerun, two
  promotion). All six ended at index 42, step `0x897F`, with 0 mismatches. **No off-state run
  appears in these files.**
- **Earlier recheck pair:** the change commit message records that an earlier recheck pair had one
  run with the known bit-0 `0x0102`/`0x0118` race; that pair is not one of the files quoted here.
  The first promotion attempt was refused because the recheck ran on a busy machine; the quiet
  promotion re-measure then promoted.
- **Scorer verdict:** all three files are admissible with no reasons. The change removed exactly
  the eight read/write pairs at `0x30A0010`, `0x30A0014`, `0x30A0018` and `0x30A001C` and added
  none; distinct pairs fall 65 to 57 and unmodelled reads fall 41 to 37, while the final machine
  state is unchanged.
- **Gates:** the scored rerun records `Q0` true and `Q4` true; the promotion file records `Q0` true
  and `Q4` false.
- **Red team (static):** verdict upheld, 37/37 checks pass, no QEMU started. It replayed the
  baseline access sequence for the four offsets: the first read of each returns 0, the catch-all
  value, and the only changed reads are the four post-write read-backs returning `0x100`; no read
  returns a value the guest did not write, other than reset 0. It confirmed that all four rows are
  read-back rows and that each string contains `ASSUMED reset 0`, that the table comment names the
  declared assumption, that the `0x20` window ends at `0xF30A0020` below the `0xF30A1280` fill leaf
  of size `0x80`, that no other window overlaps, and that `+0x000`/`+0x00C` keep no row and still
  log. It also confirmed that the score removed exactly the eight read/write pairs and added none,
  that both runs of both compared scores end at 42/`0x897F`/no mismatches, that `Q0` and `Q4` are
  true in the scored rerun, and that the diff touches only the board file, the updated earlier
  test (only window-size and row-set lines) and the new test, which reads only the overlay source.
- **Timing:** the change is a coverage change. The `t_reach` values are reported as recorded; the
  record makes no speed claim.

## Inputs

The boot inputs are camera-captured and are not in the repository.

Boot options of the scored runs: `EVSEL_LATE_US=500`, `CAMPIG_ENABLE_READBACK=1`, `SGC1_EVENT_A=1`,
`GATE_FORCE_PROBE=1`, `LIVEVIEW_SOURCE=bars`, `ENTRY_FORCE_PROBE=1`, `WORK_DMA=1`, speed profile
`default`, `-icount shift=0,sleep=on`. Every option is identical before and after, so the
difference is this change alone. The score identity block names a boot manifest and a submicro
camera page, and the run environment names an `IDT_CAM` preload; this record does not describe
their contents.

## Build and commands

- QEMU with this repository's `qemu-a6400` overlay, built in the scored build directory. The scored
  QEMU binary digest is `ef287356…` in both post-change score files; the baseline digest is
  `36398da4…`.
- Each boot was scored by the boot scorer, oracle version 3, with two runs per score.
- The two static tests pass: 13 tests, exit 0; `ldd` reports 0 `not found`; the built binary digest
  is `ef287356…`.
- The first promotion attempt was refused as busy; the quiet re-measure promoted.

## Limits

- Emulator only. The captured inputs are not described here, so these counts cannot be reproduced
  from this record alone. The record claims no physical camera result.
- The change adds coverage only. It does not move the firmware past its sequencer step, which stays
  at 42 of 43 with 0 mismatches in every quoted run.
- The reset value 0 is a declared assumption, not a capture. The true reset value is uncaptured,
  and the record makes no claim that the hardware resets these registers to 0.
- No driver or firmware code was analysed in this change or its red team, so it is not shown that
  the firmware never reads these offsets or that it does not depend on the true reset value.
- The baseline has a known bit-0 race. One off-state run is recorded in the change commit message
  for an earlier recheck pair (bit 0, `0x0102`/`0x0118`); it is not among the files quoted here, and
  the six quoted runs are all on-state.
