# E0711 — Boot score for the DDR-B controller model on by default and ZERO rows at `0xF290E000`

Date: 2026-11-25 (measurement date). Written 2026-11-26.

This change turns a model ON BY DEFAULT: the DDR-B controller model (`ddrb-control`) is now enabled
unless the machine option `ddrb-control=off` is given. The change also gives one `0x1000` page at
`0xF290E000` three ZERO-only rows. The scores below were produced by this project's boot scorer
(oracle version 3) on the scored build. This record does not claim any physical camera result.

## Observation

An 80 s capture on the build before the ZERO rows logged exactly three accesses in the
`0xF290E000` page: `0x290e210`, `0x290e008` and `0x290e004`, each a single 4-byte write of 0, with no
reads and no other offset in the page.

The baseline score in the history file has 66 distinct unmodelled pairs, 5,394,507 unmodelled
accesses and 42 unmodelled reads; its first `unmodelled_top` entry is `read 0x1050a0`.

## Change

From the change's diff:

- **Default on:** the board file changes `static bool sony_a6400_ddrb_control;` to
  `static bool sony_a6400_ddrb_control = true;`. The machine property description now says the model
  is "(on by default; ddrb-control=off disables it)".
- **Three ZERO rows:** a new rule table `cxd90045_f290e_rules` holds `CXD90045_F292_ZERO` rows at
  `+0x004`, `+0x008` and `+0x210`. No row is a read-back (`RF`) row. The comments say each offset was
  write-only in the captured boot, with one write of 0, and that a read returns 0, the catch-all
  value.
- **One window:** `cxd90045_f292_create` creates `cxd90045.f290e` at `0xF290E000` with size `0x1000`
  and that table. A comment says any other offset in the page still logs.
- **Tests:** a new static check (no QEMU boot) asserts the three rows, that the window is created
  once at `0xF290E000` with size `0x1000`, and that the default is on; its three tests pass. The
  liveview test changes one `start_qtest` argument to `sony-a6400,ddrb-control=off` and changes no
  assertion, so the test named `test_default_machine_keeps_liveview_blocks_unmodelled` no longer
  exercises the default machine.

## Result

Each column is one run recorded in the score files. The count rows are score-level: the same value
covers both runs of that score. No values are averaged.

| Measure | Baseline run 1 | Baseline run 2 | Rerun run 1 | Rerun run 2 | Promotion run 1 | Promotion run 2 |
| --- | --- | --- | --- | --- | --- | --- |
| Final sequencer step | 42 of 43, `0x897F` | same | same | same | same | same |
| Mismatch count | 0 | 0 | 0 | 0 | 0 | 0 |
| Distinct unmodelled pairs | 66 | 66 | 65 | 65 | 65 | 65 |
| Unmodelled reads | 42 | 42 | 41 | 41 | 41 | 41 |
| Accesses to unmodelled space | 5,394,507 | 5,394,507 | 1,200 | 1,200 | 1,236 | 1,236 |
| `t_reach` | 51.71 s | 47.01 s | 47.52 s | 51.5 s | 52.06 s | 51.93 s |
| Host load1 (max) | 2.16 | 2.0 | 2.14 | 1.65 | 1.94 | 2.03 |
| Contended | no | no | no | no | no | no |

- **End state:** all six runs ended at index 42 of 43, step `0x897F`, 0 mismatches. No run in these
  score files ended in a different state.
- **Accesses and reads:** the change removes exactly `read 0x1050a0` and adds no distinct pair;
  distinct falls 66 -> 65 and reads 42 -> 41.
- **Earlier recheck:** one earlier recheck run is not in these score files. The lead's promotion
  notes record it at index 32, step `0x8A3C`, bit 2 (`0x032E`/`0x0326`), in a pair the scorer marked
  contended; that attempt was refused. The notes count 1 off-state run in 8 for the lead's runs,
  against about 1 in 26 for the baseline, and call it not significant.
- **Scorer verdict:** the comparison was accepted as coverage; the final sequencer state is the same
  as the baseline.
- **Red team:** verdict upheld with correction, 30 checks 0 failed. It found the DDR-B read handler
  returns state for `+0xA0` (`rank_config | bit24`), `+0x138` (`control`) and `+0x148` (`status`);
  the only literal is `+0xA4 = 1`. The model also answers `+0x118`/`+0x218` and `+0x14C`, none on the
  rank-idle/command path. It confirmed the exact removed and added pair, that only the new window and
  the catch-all cover the page, with the catch-all below the window, and that the diff touches only
  the board file and two tests. Correction: the write-only property is observed only to about 97 s
  (80 s capture plus a 97 s oracle run), not proven for the whole boot.
- **Timing:** this record makes no speed claim.

## Silent reads

The ZERO rows are silent on a read. The red team's helper quote shows that a listed ZERO row returns 0
without logging, while an unlisted offset in the same window still calls the unlisted-log path. A
later read at `+0x004`, `+0x008` or `+0x210` would therefore be hidden.

## Inputs

The boot inputs are camera-captured and are not in the repository, so these counts cannot be
reproduced without them.

Boot options of the scored runs: `EVSEL_LATE_US=500`, `CAMPIG_ENABLE_READBACK=1`, `SGC1_EVENT_A=1`,
`GATE_FORCE_PROBE=1`, `LIVEVIEW_SOURCE=bars`, `ENTRY_FORCE_PROBE=1`, `WORK_DMA=1`, speed profile
`default`, `-icount shift=0,sleep=on`. Every option is identical before and after.

## Build and commands

- The scored QEMU binary digest is `36398da4…` in both post-change score files; the baseline digest is
  `9f10f4b4…`.
- New static check, run from the worktree root:
  `python3 -m unittest qemu-a6400/tests/test_qemu_l0128b_f290e.py -q`; result `Ran 3 tests ... OK`.
- Boot scorer: oracle version 3, two runs per score.

## Limits

- Emulator only. This record claims no physical camera result.
- Coverage only: the final state stays at index 42, `0x897F`, 0 mismatches, the same as the baseline.
- The write-only claim is a static classification of the captured traffic, observed to about 97 s
  only and not proven for the whole boot. A read returns 0, the catch-all value.
- A read at any of the three ruled offsets returns 0 silently, with no unmodelled record, so a needed
  value would not appear. Unlisted offsets in the page still log.
- Not checked: whether the firmware ever reads these offsets after the observed window, and any
  physical camera behaviour. This record does not compare the model with the physical hardware.
- The baseline is not deterministic: the promotion notes count about 1 off-state run in 26 baseline
  runs and call the lead's 1-in-8 difference not significant.
