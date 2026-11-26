# E0710 — Boot score for ZERO rows on two write-only addresses at `0xF2006000` and `0xF29320C8`

Date: 2026-11-25 (measurement date). Written 2026-11-26.

This record covers one emulator change: two addresses whose baseline traffic is write-only are given a
4-byte ZERO-only window each. The scores below were produced by this project's boot scorer (oracle
version 3) on the scored build. This record does not claim any physical camera result.

## Observation

Before the change, the baseline boot listed 68 distinct unmodelled address pairs. Two of them are
single 4-byte writes: `0xF2006000` (one write, value `0x40`) and `0xF29320C8` (one write, value `0`).
Neither address is read in the baseline boot. In the same page as the second address, the guest reads
`0xF29320C0` 341 times, with a value that was not captured. Both write pairs were logged as unmodelled
before the change.

## Change

The change is in the board source file `sony_a6400.c`:

- **Two windows:** one `0x4`-byte window at each of `0xF2006000` and `0xF29320C8`, each created by
  `cxd90045_f292_create`, each with its own rule table and each at priority `-600` (above the `-1000`
  catch-all).
- **Two rows:** one `CXD90045_F292_ZERO` row at offset `+0x000` in each table. The code comment
  states that a read returns 0, the catch-all value, so the write pair retires with the same final
  state.
- **Out of scope:** `0xF29320C0` in the same page is read 341 times with an uncaptured value; the
  comment says it keeps no window and still logs.
- **Tests:** a new static check (`test_qemu_l0127_write_only.py`, no QEMU boot) asserts one ZERO row
  at `+0x000` per table, one create call per base with size `0x4` and its own table, the helper
  priority `-600`, and that no create window covers `0xF29320C0`.

## Result

Each column is one score file as recorded. No values are averaged. Both the scored rerun and the
promotion re-measure were quiet, and their two runs agreed.

| Measure | Before (baseline) | Scored rerun | Promotion |
| --- | --- | --- | --- |
| Identity check | ok | ok | ok |
| Final sequencer step | 42 of 43, `0x897F` | same | same |
| Mismatch count | 0 | 0 | 0 |
| Distinct unmodelled pairs | 68 | **66** | **66** |
| Unmodelled reads | 42 | 42 | 42 |
| Accesses to unmodelled space | 5,055,245 | 5,479,807 | 5,394,507 |
| `t_reach` | 46.61 / 51.54 s | 52.12 / 51.64 s | 51.71 / 47.01 s |
| Contended host | no | no | no |

- **Before:** identity ok, sequencer index 42 of 43 at `0x897F`, 0 mismatches, 68 distinct pairs,
  42 unmodelled reads, 5,055,245 accesses to unmodelled space, `t_reach` 46.61 / 51.54 s, not
  contended.
- **Scored rerun:** both runs at index 42, `0x897F`, 0 mismatches, 66 distinct pairs, 42 unmodelled
  reads, 5,479,807 accesses, `t_reach` 52.12 / 51.64 s, not contended.
- **Promotion re-measure:** both runs at index 42, `0x897F`, 0 mismatches, 66 distinct pairs,
  42 unmodelled reads, 5,394,507 accesses, `t_reach` 51.71 / 47.01 s, not contended.
- **Total:** four post-change runs, all at `42 / 0x897F / 0` mismatches.
- **Scorer comparison:** accepted as coverage. The change removed exactly the two pairs
  `write 0x2006000` and `write 0x29320c8`, added none, and the final machine state is unchanged
  (68 to 66).
- **Red team:** verdict upheld, 31/31 checks pass. It checked in the baseline boot log that each
  4-byte range has zero reads and exactly one write (values `0x40` and `0`), and that `0xF29320C0`
  is read 341 times. It checked that the two windows sit at priority `-600` above the `-1000`
  catch-all, and that no other mapping above `-1000` covers `0xF29320C0`. It checked that the score
  removed exactly `write 0x2006000` and `write 0x29320c8`, added none, kept `read 0x29320c0`, and
  that the final state is `42 / 0x897F / 0` mismatches. It checked that the lead commit touches only
  the board file and the new static check, and that the check does not read the scorer directory.

## Silent reads

Both offsets are write-only in the scored baseline: each 4-byte range has exactly one write and zero
reads. The ZERO row returns 0 at every access size, so a read of either offset would receive 0. The
red team noted that a ZERO row would hide such a read if one occurred; no read occurred in this boot,
so this record does not test what the firmware would do with one.

## Inputs

The boot inputs are camera-captured and are not in the repository, so these counts cannot be
reproduced without them.

Boot options of the scored runs: `EVSEL_LATE_US=500`, `CAMPIG_ENABLE_READBACK=1`, `SGC1_EVENT_A=1`,
`GATE_FORCE_PROBE=1`, `LIVEVIEW_SOURCE=bars`, `ENTRY_FORCE_PROBE=1`, `WORK_DMA=1`, speed profile
`default`, `-icount shift=0,sleep=on`. Every option is identical before and after, so the difference
is this change alone.

## Build and commands

- Each boot was scored by the boot scorer, oracle version 3, with two runs per score.
- Scored rerun: `oracle.py rerun L0127 ... --repeat 2`. Promotion re-measure: `promote L0127`.
- Unit tests: the existing suite has the same 143 pre-existing errors; the new check and the two
  earlier static checks pass on the main branch after the commit.

## Limits

- Emulator only. This record claims no physical camera result.
- The change adds coverage only. It does not move the firmware past its sequencer step, which stays
  at 42 of 43 with 0 mismatches.
- The write-only claim is a static classification of the observed traffic, not a bus capture.
- No driver or firmware code was analysed, so it is not shown that the firmware never reads either
  offset.
- `0xF29320C0` was not captured; it stays unmodelled and still logs, and this record makes no claim
  about its value.
- The access count to unmodelled space rose from 5,055,245 to 5,479,807 while two pairs retired, so
  that count is not a per-address accounting and is not used as evidence for the change.
