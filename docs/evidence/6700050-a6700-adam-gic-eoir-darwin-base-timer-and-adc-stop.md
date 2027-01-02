# E6700050 - ILCE-6700 Adam GIC idle EOIR, Darwin Base Timer, the Darwin flash-store drop and the Darwin ADC stop (plan AQ)

**Date:** 2026-12-17 to 2026-12-23 (session) · **Round:** E6700050 · **Type:** Adam GIC behaviour (patch 0024), Darwin Base Timer block (`base-timer`), a Darwin store rule, and the results of runs `aq-acc`, `aq-diag` and `ar0-diag`. Follows E6700049. Emulators commits `751acce` (GIC EOIR and Base Timer), `b16c8f0` (flash-store drop; in the history before `eb2c3d1`, the build of `ar0-diag`), and `eb2c3d1` (merge). Builds: `83e11974a85c-dec814cd` (aq-acc, aq-diag), `a11e4eba5870-133d715d` (ar0-diag). Acceptance not reached: the Darwin stop moves to the ADC (section 5); the Adam tick handler has not run (section 6).

Labels: [O] observed (commit message, code, run log, `summary.json`), [I] inferred, [A] assumed or stand-in, [U] unknown, [O-neg] negative observation.

**Source note.** The plan AQ text is not in `artifacts/a6700-work/recovered/` (only plans AO and AP are). The goal below is taken from the commit messages of `751acce` and `b16c8f0`, and from the milestones in `artifacts/a6700-work/STEERING.md` (M3, M4).

## 1 Goal [O commit messages, STEERING]

- Adam: the app's tick never runs, because its interrupt-controller setup writes an idle Active ID to the end-of-interrupt register and QEMU's GIC ignores it.
- Darwin: the power sequencer's step 0x0A arms a Base Timer channel and waits for its interrupt; the Base Timer block was storage only.
- Darwin: a store to the code flash below the image was refused, which stopped the run at icount 32603055 (section 3, `aq-diag`).
- STEERING M4: Darwin tasks run on (flash-below-image fix), Adam tick, B004 = 3.

## 2 Commits [O commit messages]

**`751acce` (plan AQ), Adam GIC.** The app's tick init (0xFE45F10..0xFE45F8C) sets INTID 27 Active through GICD_ISACTIVER, enables it, and writes GICC_EOIR = 27 with nothing in service. A GIC-400 with EOImode 0 deactivates the ID on that write [I]. QEMU's `gic_complete_irq` ignored it, so the tick never ran. Patch 0024 `a6700-patch-gic_eoir_idle` (hand-made, like 0023): GIC property `a6700-eoir-idle-deactivates` (bool, default false). When set, with nothing running, EOImode 0 and the ID Active, the EOIR write clears Active and updates the GIC. Only the Adam GIC sets it (`sony-a6700-cp.c`); the CP and AP GICs are unchanged. The build integration is renumbered to 0025 and stays last.

**`751acce` (plan AQ), Darwin Base Timer.** The power sequencer's step 0x0A arms Base Timer ch11 (8.5 ms one-shot) and waits for IRQ 39. New pure block `bt_*` (test block `darwin-fm3-core`) and glue `dw_bt_*`: 14 channels (table 0x394D4), the reload-timer, PPG and PWM modes the drivers select, TMR and the flags computed from the trigger time, a QEMU timer (`QEMU_CLOCK_VIRTUAL`) only where a flag edge can raise an interrupt, STC flags written 0 clear, NVIC lines 28..31, 39, 40 and 46 recomputed on every STC or TMCR write, on timer expiry and on read, IRQ031MON (+0x90: bit 2n = IRQ0, bit 2n+1 = IRQ1 of channel n [W MP 7-3 Table 4-1; O handler 0x1ABD6]). Count clock 10 MHz [I] / CKS. Refused by name: start with FMD 0 or 4..7, T32/EGS/RTGEN, undefined CKS, IO select other than 0, PCSR or PDUT written while counting, TMR write, accesses across registers. Option `base-timer` (model, default on; `=off` is the stored block); the options manifest is regenerated. Block at 0x40025000 (commit title). `tests/test_a6700_darwin_bt.py` drives the pure block (commit message; not run in this record).

**`9148c3739` (prism-research), tests.** `tests/test_a6700_default_on.py` gets 7 lines for the Darwin `base-timer` default-on option [O stat].

**`b16c8f0`, Darwin store rule.** A store to the code flash below the image (0x0..0x3FFF) in read mode is dropped, not refused. Commit message: "0x24A64 cancels two uninitialised timers".

## 3 Runs [O]

All three runs are default power-on with a 5 s budget. Receipts are `artifacts/a6700-runs/<name>/`.

| Run | Build | Wall | Stop | Facts |
| --- | --- | --- | --- | --- |
| aq-acc | `83e11974a85c-dec814cd` (sha256 `dec814cd…4bd00e`) | 61.147 s | machine, `dw: QMP socket closed by the machine`, epoch 29177 | `stop=machine ap_guest_ns=1107383000 icount={'dw': None, 'cp': 307608881, 'ap': 556227765}`. Kernel log empty (`no-text`). Loader 27 steps, table terminator, first failure none. |
| aq-diag | same build, with `window-trace/` | 62.772 s | machine, same stop, epoch 29177 | `dw.log` line 108: `REFUSE write 0x0 to unmapped 0x00000000 size 4 (icount 32603055); stopping the run`. The store is to the code flash below the image, the case that `b16c8f0` drops. Same loader result; `AP disconnected after 22 XFERs`. |
| ar0-diag | `a11e4eba5870-133d715d` (emulators `eb2c3d1b7043e89564e4d3f085e92dfa3c06fa86`) | 82.629 s | machine, `dw: QMP socket closed by the machine`, epoch 29268 | `stop=machine ap_guest_ns=1728383000`, icount ap 824727765, cp 349649675. `dw.log`: four `store 0x0 to flash 0x0/0x4 in read mode dropped` lines (icount 32603055..32603084, lines 110..113), then line 114: `REFUSE adc unit 0 ch 7: conversion without a darwin-adc value (add 0.7:<12-bit>) (icount 51633570); stopping the run`. Kernel log 160 lines, last `[1.582733] Restarting tasks ... done.` |

The `ar0-diag` results are also in `artifacts/a6700-work/ar0-diag.md` (written by the run's analysis) and are the source of the lists in sections 4 to 6.

Darwin sequencer state, from the aq-diag trace (`artifacts/a6700-runs/aq-diag/window-trace/dw`, `--side cp`) [O]:
- `a6700_trace watch --dir artifacts/a6700-runs/aq-diag/window-trace/dw --side cp --limit 100000` prints 32357 records. The last write to 0x200039d1 is `W1 0x200039d1 = 0x29 pc 0x2729e ic 1440006`. Later records are reads of 0x29 (last one at pc 0x2719a, ic 1440576).
- `a6700_trace never-ran 0x1A7EC 0x1ABD6 0x2B1FC 0x9A16 0x9A52 --dir <same> --side cp`: 0x1A7EC ran 4 times (ic 1119568..1441769); 0x1ABD6 ran once (ic 1441654); 0x2B1FC ran once (ic 853362); 0x9A16 ran once (ic 34600586, inside block 0x9a0c+0x10); 0x9A52 NEVER RAN (1 of 5 never ran).
- So task creation starts at 0x9A16 and has not reached 0x9A52 in this window. The command output does not show which channel each 0x1A7EC run served [U]. The label "Base Timer ISR" for 0x1A7EC is the coordinator's reading, not a trace output.
- STEERING M3 ("Darwin sequencer reaches 0x29, creates tasks") is consistent with the 0x29 write but is not used as evidence here. The 0x29 threshold in `artifacts/a6700-work/recovered/darwin-phase.md` belongs to run `ao-dw`, a different run.

## 4 Darwin, ar0-diag [O `ar0-diag.md`]

- Last Darwin blocks: 0x15412 -> 0x5e24 -> 0x5d4e (ADC start setup) -> 0x62a0 -> 0x5db2 -> 0x5dd4 (poll loop 0x5e32 / 0x5dd4, `bne 0x5e32` until it returns 1).
- The function at about 0x153f0..0x1543e is an averaging read of ADC channel 7: 8 loops of `0x5e24(7)` (start, wait for done, read), sums, adds 4, shifts right 3 [O code shape]. The result is 10 bits, and 0x3ff is returned if 0x14338(8) says the channel is unusable [I]. The wrapper 0x15446 stores the result to 0x20002934; its callers 0x973a and 0x9c44 are not decoded [U].
- Config table 0x37788, 3 bytes per channel. Channel 7 bytes at 0x3779d are `0e 00 0e`: unit = bit 0 = 0, channel = bits 1..4 = 7 [O from bytes].
- Unit register blocks: bit-band aliases 0x424e0000 (unit 0) and 0x424e2000 (unit 1) [I: 0x40027000 / 0x40027100]; per-unit state at 0x200026f4[unit]. 0x5dd4 returns 1 when bit 7 of state byte [1] is set (conversion complete), then clears bit 2 of state[9] [O].
- So the firmware starts a conversion of unit 0 channel 7, and the Darwin ADC model has no value for it and stops by policy. What channel 7 measures (battery or temperature, probably) is not decoded [U].
- The stop is at Darwin icount 51633570, with the AP at guest time 1.728383 s (`summary.json` `ap_guest_ns`).

Darwin-side plan hints from `ar0-diag.md` [I]: give every channel the firmware's config table lists a value from evidence (the table at 0x37788 lists all unit and channel pairs), and model the completion state flags. Values need a source (live-camera notes or firmware thresholds), otherwise they are stated as [A]. Expect further Darwin stops after the ADC; tasks 0xA108 and others are not reached.

## 5 Next stop [O]

The next stop is the Darwin ADC unit 0 channel 7 refusal (`REFUSE adc unit 0 ch 7`, `ar0-diag/dw.log` line 114). The model needs a channel 7 value (or a decoded source) before the Darwin tasks can run on.

Not checked in `ar0-diag.md`: which Darwin task or caller (0x973a or 0x9c44) starts the read and what it gates; the other channels in table 0x37788.

## 6 Adam [O]

- **The Adam tick handler 0xFE65C48 has not been seen running yet.** `ar0-diag.md` never-ran list: 0xFE65C48, 0xFE46080, 0xFE2693C, 0xFE1DF90 and 0xFE1DFB0 all NEVER RAN, so B004 = 3 is not reached [O-neg].
- The GIC EOIR patch (`751acce`, patch 0024) has no run in this record that shows its effect: the tick handler did not run in `ar0-diag` [O-neg].
- **The missing `adam: boot 2` line in ar0-diag is explained by its early stop [I].** The line is at `ap-acc/cp.log` line 3381 (`ap-diag/cp.log` line 3381 too). The nearest CP timestamps around it are 2526977673 ns before it (line 3005, REF_24 tick) and 2827425000 ns after it (line 3492, camv timer), so the line falls at CP guest time between 2.527 s and 2.827 s. `ar0-diag` stopped with CP vclock 1728383000 ns (`summary.json` stop history, epoch 29268); its last CP timestamp in `cp.log` is 1651252000 ns (line 2692). ar0 stopped before the point where the boot 2 line appears in ap-acc, so it never reached it. `ar0-diag/cp.log` has the `adam: boot 1` line (line 1147), as ap-acc does (line 1145).
- The CP in `ar0-diag` (from `ar0-diag.md`): 0x58FD94 Board_Daemon_Task ran once; the validator 0xBFBE86 ran 39 times; Board_Monitor 0xBFC908 never ran [O]. The Darwin stop ends the run by lockstep, so the CP and Adam state at the stop is not the CP's own stop [I, `ar0-diag.md` "Not checked"].

## 7 Device completeness [O]

Model files touched by this record: [X1](../a6700-cp/models/X1-darwin.md) (Darwin Base Timer and the flash-store rule), [AD5](../a6700-cp/models/AD5-adam-peripherals.md) (Adam GIC EOIR). Taken from them.

- Modelled: the Adam GIC EOIR rule for an idle Active ID (property `a6700-eoir-idle-deactivates`, default false); the Darwin Base Timer block (14 channels, reload, PPG and PWM modes, interrupt lines 28..31, 39, 40 and 46, IRQ031MON), `base-timer` on by default [O commit].
- Open [U]: which channel each Base Timer ISR run (0x1A7EC, 4 runs in the aq-diag trace) served: not shown by the trace commands, and the arm of ch11 at step 0x0A is not checked; the Darwin ADC channels other than those with a value; the value of unit 0 channel 7; the Adam tick after the EOIR rule (no run shows it).
- Refused by name in the Base Timer (commit list): the start modes and register accesses in section 2.

## 8 Refused and open items

- Plan AQ text is not among the recovered artifacts (section source note); the goal is from the commit messages and STEERING.
- `b16c8f0` changes a refusal into a drop. The drop is logged (four `dropped` lines in `ar0-diag/dw.log`) [O]. Whether any firmware path depends on the dropped store is [U].
- The model files of the link (A34, A25, C6, C7, C10, L1) are not touched by this record.

## Records

- E6700049 (Adam boot 2, app devices, link gaps; the Adam state that this record follows).
- E6700048 (PCIe link; corrected in place, see its correction note).
- E9423, E6700042, E6700044 (Adam loader devices).
- E6700011, E6700033 (Darwin board inputs and ADC values; the ADC policy this record meets).
- Model files: [X1](../a6700-cp/models/X1-darwin.md), [AD5](../a6700-cp/models/AD5-adam-peripherals.md).
- Analysis: `artifacts/a6700-work/ar0-diag.md`, `artifacts/a6700-work/STEERING.md`, `artifacts/a6700-work/recovered/darwin-phase.md` (run `ao-dw`).
