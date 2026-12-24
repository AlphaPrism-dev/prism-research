# E6700054 - ILCE-6700 simulator: camera V at 54 MHz, short launcher epochs while the CP link is live, and repeatable runs

**Date:** 2026-12-24 · **Type:** model and launcher timing; repeatability fix in the QEMU core.

Labels: [O] observed in a run, dump or source; [I] inferred; [A] assumed; [U] unknown; [W] upstream lead.
Run ids name directories under `artifacts/a6700-runs/` (git-ignored).

Emulators commits include `7e4966f`, `8920a19`, `294e25e`, `bec1ed3`, `6fc827e`, `83925e6`, `1117005`, `f2a2ff1`;
prism-research `5324ae57d`, `904eaede9`, `2d4966ddd`.

## 1 Camera V clock

- [I] Camera V is 59.94 Hz: MTG CAM0_1 is 900900 clocks, 16.68 ms at 54 MHz. At 27 MHz the CP logged "LongV" on every V [O].
- At 54 MHz the run stopped with a camera error [O]. Cause [O]: Darwin's P09 line reached the CP up to 19 ms late, because
  launcher epochs grew to 20 ms while the CP tick is 16.7 ms. The CP read stale bytes of an earlier frame.
- Fix: epochs of at most 0.5 ms within 50 ms of a CP frame. Run `dc-17`: no bad frame, no LongV, history step 0x104AD/E
  (33.4 ms per picture, as in the real camera RAM).
- Dummy camera V (`cp-camv-dmy`): with DMYCAMLV enabled each camera V arms one pulse OFST (54216 clocks, 1.004 ms) later on
  event unit 0 input 25 [O register values and the real RAM stamp]. The free-running version tried first was wrong.

## 2 CP SIO lockstep

- A CP frame samples the Darwin slave state at the frame start, not when the transfer arrives [O code].
- A CP cut less than 64 ns before a boundary made CP and Darwin epochs differ; the launcher now lets Darwin stay at the
  boundary (unit test; no simulator run of the case).

## 3 Repeatability

- [O] Runs of one binary differed sometimes (icounts, later pictures). Cause: after a time-base stop the round-robin vCPU
  thread dropped the big lock before parking, so the main thread's stop and resume raced it.
- Fix: patch 0028 parks the thread inside the wait, only when every vCPU is stopped (the first version hung a guest reset,
  found in review).
- [O] Proof: 6 runs of 1.5 s identical at all 31647 boundaries, 2 runs of 7 s with identical logs, dumps and pictures.
- Results of builds before this patch are not comparable with later builds.

## 4 Cost [O]

- The 0.5 ms epochs cost host time (54 host s per guest s measured then). E6700051 records the later speed work.
