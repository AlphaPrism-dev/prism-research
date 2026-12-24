# E6700039 - ILCE-6700 parallel virtual time for the round-robin icount: a clock per vCPU inside a round (plan AF)

**Date:** 2026-12-16 (session) · **Round:** E6700039 · **Type:** timebase change (emulator model, default on with an `=off` control). Follows E6700038. Emulators commits `8178c7c` (patch 0021 `a6700-patch-rr_parallel_time`, machine property `parallel-time`) and `6ca664d` (the AP `parallel-time` default as a machine-state field). Build: `BUILD_ID=d222824b920b-0f896979`. The acceptance power-on runs of plan AF are not part of this record yet (section 6).

Labels: [O] observed in a log, a run summary, bytes or decoded code (source given), [O-neg] searched and absent, [I] inferred, [A] assumed, [U] unknown.

## 1 The time-sum problem [O, code read; numbers from the CP VA loop analysis]

- QEMU 11.1.4 round-robin icount (`accel/tcg/icount-common.c`, `icount_update_locked`) adds every executed instruction of every vCPU to the one `qemu_icount`. `tcg-accel-ops-rr.c` gives each vCPU `limit / cpu_count` per pass, and an unused slice is discarded (`icount_process_data` resets the budget). Virtual time is therefore the sum of the instructions of all vCPUs, not the time of any one core.
- CP memcfg, the boot step `0x60efb4` (`SOLID_MEM_SetAttr`): one `TLBIMVAIS` per 1 MiB section [O, disassembly]. CPU0 spends about 100-150 instructions per MiB in its own code [O]. The TLBI is a safe-work exit: CPU0's slice ends, and CPUs 1-3 burn their full slices in the SMP barrier spin at `0x5dbd8c` [I, mechanism].
- Measured: from `0x21400000` (2.08 s guest) to `0x91d00000` (5.08 s guest) the loop covers 777 MiB in 3.0 s, 3.86 ms of guest time per MiB [O, run summary]. About 1.9 M icount per MiB, against about 0.2-0.3 k CPU0 instructions [I, from the two figures]. The remaining 931 MiB put the end of memcfg near 8.7 s guest.
- On the camera the same loop is well below 1 ms of CPU time per run [I, instruction count against the core clock]. Because the cores run in parallel on hardware, a core's time advances with its own instructions. The time-sum is therefore a systematic AP/CP timing error whenever more than one core is busy [I].

## 2 Design (plan AF, rev 2)

- Core patch `0021-a6700-patch-rr_parallel_time` (generator `patch_rr_parallel_time.py`). With `a6700_parallel_time` set (machine property `parallel-time` on `sony-a6700` and `sony-a6700-cp`, default on; `=off` is the upstream shared clock) a round gives each vCPU its own clock `pt_local[cpu_index]`:
  - the round opens after the deadlines have run; `pt_target = min(icount_get_limit(), PT_ROUND_NS)` with PT_ROUND_NS = 10000 ns of guest time in icount units [A: the minimum of `cp-rr-slice-ns`, E9432];
  - executed instructions go to `pt_local`; the clock a vCPU reads is `qemu_icount` (the round start, `pt_base`) plus its own `pt_local`;
  - a vCPU runs while `pt_target - pt_local > 0`; halted (`EXCP_HALTED`) it is done for the round;
  - an interrupt from another vCPU to a halted one records the waker's time (the earliest recorded wins; no waker = round start); the halted vCPU runs again from `max(pt_local, wake)`;
  - an early exit (exit request, TLBI safe work, I/O) keeps the same vCPU as the pass cursor `pt_next`; a stop breaks the pass there, and the round resumes there after the resume;
  - the round closes when every vCPU is done: `qemu_icount = pt_base + max(pt_local)`, which never moves a vCPU's view backwards.
- Lockstep boundaries are deadlines, so `pt_target` does not pass them and the round ends on them, with the existing `icount_round` rounding [I].
- Round state: file-scope in the round-robin thread, saved as the vmstate subsection `a6700-tcg-rr-pt` of `a6700-tcg-rr` (`.needed = pt_open`). Old rungs have no subsection and load as a closed round. The AP machine state gets one bool (`parallel_time`, default on); the layout check reports `layout-neutral`.
- Darwin does not set the flag. With `=off` every new branch is inert.
- Cost: useful work costs the same host instructions. A spinning core costs its own full host time, up to N times host per guest second, as on hardware. Limit for the acceptance run: at most 2x the ae-accept wall time (426 s), so 850 s [A, plan].

## 3 Checks and build

- Emulators unit suite: 138 tests run, OK, 10 skipped (the skips are the existing real-QEMU ones). New patch test `tests/test_a6700_rr_parallel_time_patch.py`: 4 tests OK (applies once with the gate and subsection present; rerun is a no-op; missing prerequisite and missing anchor refuse without writing; a partly applied tree refuses).
- `a6700-layout-src check-source --base HEAD`: `layout-neutral by these checks`.
- Build: `a6700-build` at emulators `6ca664d` applied 22 patches, the 0021 patch included, and finished with rc 0 with `BUILD_ID=d222824b920b-0f896979`. The only compiler warning is in unchanged code (`sony-a6700-cp.c`, the `CP_DMAC_PEER_SIZE` format, line 9357).
- Unit suites in prism-research: `tests.test_a6700_timebase`, `tests.test_a6700_power_on`, `tests.test_a6700_default_on` (results in the session report).

## 4 Assumptions and unknowns

- [A] PT_ROUND_NS = 10 us bounds the cross-core causality skew (a spin-wait on another core's flag sees it at most one round late) and the lateness of a timer armed mid-round.
- [A] A timer armed inside a round fires at the next round open; the slice is not cut at it (the cap at `icount_get_limit` is skipped for parallel-time slices).
- [U] Whether the CP leaves the memcfg loop in one 5 s power-on run, and the AP/CP klog effect; [U] the wall time of a spinning-core run.

## 5 Not changed

- `icount_ff` (spin fast-forward) counts skipped units as executed; with parallel time they are executed locally. The `cp-rr-slice-ns` grid stays opt-in.
- Guest-time gates and rungs move with this timebase: they must be rebuilt, or loaded with `A6700_REBIND_QEMU` (E9551).

## 6 Acceptance runs (2026-12-16) [O]

1. Build d222824b920b-0f896979, runs `af-det1`, `af-det2` (0.5 s budget): both stall identically at CP guest 1.255 ms (`cp: no timebase STOP within 120 s`). Diagnosis run `af-stall` (0.003 s budget, host `sample` of the CP process): the TCG thread spins in `rr_cpu_thread_fn` with no `cpu_exec` (`qemu_clock_notify`, BQL unlock/lock) while the main loop waits on the BQL. A timer due on a list only the main loop runs keeps the deadline at 0, so every round opened with length 0 and closed without progress. Second defect from the code: WFI returns `EXCP_HLT` (cpu->halted), which the round did not count as done, so the idle warp could run with a round open.
2. Fix, emulators `dcbc649`: no round of length 0 (that iteration takes the upstream zero-budget slices, which drop the BQL); a halted vCPU is done for the round; an all-idle open round closes before the idle warp. Build `bd27eb5eff6a-78fba982`.
3. Runs `af-det3`, `af-det4` (0.5 s budget): identical per machine (dw icount 11729795, ap 229816500, guest 455.633 ms, 29159 boundaries, `max_skew_ns` 31 as in ae-accept; the plan's `<= 1` was a mis-statement of the existing contract). Wall 255 s / 253 s.
4. The CP is past memcfg and runs its app: by 455 ms it programs VPH_PNL/VPH_LINE, the CAMV sync timer and ADC scans (cp.log). Without parallel time it was still in the memcfg loop at 5.08 s (ae-accept).
5. Both runs end at guest 455.6 ms because the CP machine exits fail-closed on `UNMAPPED write addr=0xf3410158 size=4 val=0x1 pc=0x0076ca86`: the CAM0 RdcL0 group page 0xF3410000 (E9291), mapped only with the opt-in stand-in `cp-rdcl0-groups`. Next stop; the 5 s run and the wall-time check wait for it.
