# E0759 — Boot score for write-only SIRCS offsets at `0xF2400008`, `0xF240001C` and `0xF2400020`

Date: 2026-11-26.

This record covers one emulator change: three SIRCS config offsets are given write-only rules.
The scores below were produced by this project's boot scorer (oracle version 3) on the scored
build, configured with `--disable-sdl`. This record does not claim any physical camera result.

## Observation

- Before the change, the baseline boot listed 44 distinct unmodelled address pairs. Three of
  them are single 4-byte writes in the SIRCS block at `0xF2400000` (size `0x1000`): `+0x008`,
  `+0x01C` and `+0x020`. Every access fell through to the device-wide catch-all, which drops
  writes.
- In the baseline boot the driver `sircs.ko` writes each of the three offsets once (values `0x12`,
  `0x1` and `0xA01`); the driver never loads them. The claim is a **static driver contract**: these three are write-only,
  not a modelled device.

## Change

The change is in `qemu-a6400/qemu-overlay/hw/arm/sony_a6400.c`:
- **New rule kind:** `CXD90045_F292_WO`, documented as "write-only by static driver contract:
  writes accepted; a read still logs as unmodelled and reads 0".
- **Three windows:** one 4-byte window at each of `0xF2400008`, `0xF240001C` and `0xF2400020`,
  each holding one `WO` row at relative `+0x000`. The write path is unchanged, so a write to a
  ruled offset is accepted and stops logging, with no device side effect; the read path for a
  `WO` rule calls the same unmodelled-read logger as an unruled offset and returns 0, so the
  stored word is never exposed.
- **Out of scope:** the block's `+0x000` is a read-modify-write in the interrupt handler and
  gets no rule, and two eMMC controller offsets are not modelled (see Result).
- **Tests:** a new static test (five checks, no QEMU boot) asserts that the `WO` kind exists and
  is documented, that a read of a `WO` rule calls the unmodelled-read logger, that each window's
  table has exactly one `WO` row at `+0x000`, that each base is created once with size `0x4`
  and its own table, and that no window covers an out-of-scope offset.

## Result

Each column is one score file as recorded. No values are averaged. The second scoring round
was flagged contended, so its speed is not judged.

| Measure | Before (baseline) | After (round 1) | After (round 2) | After (round 3) | After (promotion) |
| --- | --- | --- | --- | --- | --- |
| Identity check | ok | ok | ok | ok | ok |
| Final sequencer step | 42 of 43, `0x897F` | same | same | same | same |
| Mismatch count | 0 | 0 | 0 | 0 | 0 |
| Distinct unmodelled pairs | 44 | **41** | **41** | **41** | **41** |
| Unmodelled reads | 31 | 31 | 31 | 31 | 31 |
| Accesses to unmodelled space | 478 | 471 | 645 | 472 | 472 |
| `t_reach` | 51.61 / 51.75 s | 52.68 / 51.71 s | 125.28 / 52.28 s (not judged) | 51.67 / 52.15 s | 51.66 / 51.84 s |
| Contended host | no | no | yes | no | no |

- **Scorer verdict:** the comparison was accepted as coverage. The change removed three distinct
  pairs and added none: the writes at `+0x008`, `+0x01C` and `+0x020` leave the unmodelled list,
  and the final machine state is the same. Coverage only, not new behaviour, and not a modelled
  device.
- **No-load proof:** the change's own evidence rested on an earlier static map. An independent
  red-team check re-derived it by disassembling the driver module taken from the booted system's
  storage: 0 load sites at each of the three offsets, and 2 store sites each, in the driver's
  start and stop paths. The module's only large reader formats a software state structure and
  never dereferences the register base, and no other code in the booted storage builds the base.
  On the new build a synthetic read of any of the three still logs as unmodelled, while a write
  logs nothing and a later read still logs (it is not read-back).
- **Refuted offsets:** the same proof refuted two eMMC controller offsets, `0xF0304100` and
  `0xF0304208`: a register-dump path in the eMMC driver loads them, so they keep no rule and
  stay unmodelled. SIRCS `+0x000` is read in the interrupt handler and also stays unmodelled.
- **Reproduction:** six boots in three scoring rounds plus two promotion boots reach the same
  final sequencer state and the same distinct count, 41. One of the three rounds was flagged
  contended; its speed is not judged.
- **Timing:** the scorer samples every 5 s, so the `t_reach` differences outside the contended
  round are about one sampling step and are not a speed claim.

Identity: the instruction digest, the boot manifest digest and the submicro camera page digest
are the same in every round and in the promotion. The QEMU binary digest is `0dd32822…` in all
four scored post-change files, as expected for one scored build (`eb54ee51…` before).

## Inputs

- Camera-captured boot inputs: the boot manifest and the submicro camera page. Neither is in
  the repository.
- Camera-captured storage images holding the boot initrd and the driver modules. Not in the
  repository; their contents are not described here.
- The camera-captured `IDT_CAM` preload. Not in the repository. Its contents are not described
  here.
- Boot options of the scored runs: `EVSEL_LATE_US=500`, `CAMPIG_ENABLE_READBACK=1`,
  `SGC1_EVENT_A=1`, `GATE_FORCE_PROBE=1`, `LIVEVIEW_SOURCE=bars`, `ENTRY_FORCE_PROBE=1`,
  `WORK_DMA=1`, speed profile `default`, `-icount shift=0,sleep=on`. `GATE_FORCE_PROBE=1` and
  `ENTRY_FORCE_PROBE=1` are declared probes that the scorer allows. Every option is identical
  before and after, so the difference is this change alone.

## Build and commands

- QEMU v11.1.3 with this repository's `qemu-a6400` overlay, built in a fresh build directory,
  configured with `--disable-sdl`.
- Test: the new static write-only check (five cases, no QEMU boot); all five pass.
- Each boot was scored by the boot scorer, oracle version 3, with two runs per score.

## Limits

- Emulator only. The camera-captured inputs are not in the repository, so these counts cannot
  be reproduced without them. The record claims no physical camera result.
- The change adds coverage only. It does not move the firmware past its sequencer step, which
  stays at 42 of 43 with 0 mismatches.
- The write-only claim is a static driver contract, not a bus capture: writes are accepted with
  no side effect, and a read of any of the three offsets still logs as unmodelled and returns 0.
- SIRCS interrupt behaviour and register meaning are not modelled and not checked on hardware.
- Two eMMC controller offsets and SIRCS `+0x000` are deliberately left unmodelled; this record
  makes no claim about them.
