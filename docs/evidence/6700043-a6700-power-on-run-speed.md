# E6700043 - ILCE-6700 power-on run speed: the timebase-ctl boundary channel and the DMA330 exec-line limit take the 0.46 s ROM power-on from 255 s to 25 s with identical results; checkpoint-resume is not implementable under the current snapshot guards

**Date:** 2026-12-16 · **Type:** host tooling and diagnostics (no guest-visible change), with the receipts that prove it.
Emulators commits `253717e` (timebase-ctl) and `329b7e7` (DMA330 exec-line limit, patch 0022); prism-research commit
`b08109cc4` (launcher). Build `329b7e7c5661-855c489a`; baseline build `01ae8ba58572-e5a7b491`.

Labels: [O] observed in a run summary, log, profile or source; [I] inferred; [A] assumed; [U] unknown.

## 1 Where the wall time went (baseline) [O]

Run `sp-b1` (build `01ae8ba58572-e5a7b491`, `power-on --budget 0.5`, stop `machine` at AP 459.633 ms: the CP exits at its
UNMAPPED read) took 254.9 s; `sp-b1` is byte-identical to `ai-accept` (build `79d3e570dd04-80e00457`) in every
deterministic summary field, every log and every dump. Host profiles: launcher function and QMP timers (`sp-b1`), a CPU
timeline and `sample` stacks at 100, 200 and 238 s (`sp-b2`).

| Part | Share | Evidence |
| --- | --- | --- |
| Boundary protocol over QMP | about 200 s | about 830,000 QMP commands, 28 per boundary over 29160 boundaries, 115-340 us each (`qom-get` about 280 us: monitor iothread, dispatcher coroutine, bottom half, iothread); all QEMU threads and the launcher idle in `select`/condition waits between them |
| DMA330 exec log lines | about 45 s | 8,462,712 `pl330-reg: exec` lines (322 MB `ap-unimp.log`); at 238 s 76 % of the AP vCPU thread samples are in `qemu_log` -> `fflush` -> `write` (one syscall per line) |
| Everything else | about 10 s | TCG, the PL330, crypt and eMMC models, start-up, input hashing (about 1 s at the start and 2.5 s at the end), dumps |

## 2 Changes [O source]

- **`timebase-ctl` (emulators `253717e`, `hw/arm/a6700-tbctl.h`, included by `a6700-timebase.h`).** A run-time harness
  property, set over QMP while paused (`connect:<path>`); unset, nothing runs. The machine serves one-line requests in
  its main loop: `S` (the `timebase-boundary` getter), `T` (the `timebase-epoch` and `vclock-ns` getters and
  `qmp_query_status`), `A` (the `spi0-apply` setter), `Q <ns>` (the `timebase-quantum-ns` setter), `C` (`qmp_cont`).
  After every stop of a running VM it writes `P <epoch> <run state>` from a bottom half. Each request calls the function
  the QMP command calls; no vmstate, argv option or struct field is added. It and the P-003b barrier refuse each other.
- **Launcher (prism-research `b08109cc4`).** `--boundary-channel ctl` (default) or `qmp` (the `=off` control);
  `a6700_timebase.CtlClient` keeps the QmpClient interface; one P per cont (fail-closed otherwise); reads of paused
  machines go to all machines before the first reply is read; the AP's epoch at a stop comes from its P line; one
  sample per machine after the SPI0 drain serves the SIO drain check, the PCIe read and the frame counters (a SIO drain
  that needs a second poll reads afresh). Every drain gate (`link_drained`, `sio_drained`, `pcie_drained`) is unchanged.
  `summary.json` gains a top-level `boundary_channel`.
- **DMA330 exec lines (emulators `329b7e7`, patch 0022, generator `patch_pl330_exec_limit.py`).** The `pl330-reg: exec`
  line is written for the first 64 executions of each (pc, opcode); later ones are counted, and
  `a6700-log: summary site=pl330-exec total=N shown=M suppressed=K` goes to stderr at exit. The machines' existing
  `log-level=full` writes every line as before. Only 36 distinct (pc, opcode) pairs occur [O sp-b1]; no tool or test
  parses the exec lines [O-neg grep of prism-research tools/tests and emulators].

## 3 Determinism receipts [O]

| Pair | Compared | Result |
| --- | --- | --- |
| `sp-q45` (build `329b7e7c5661-855c489a`, `--boundary-channel qmp`) vs `sp-c45` (same build, ctl), budget 0.45 | `stop` (reason, detail, AP guest ns 451,883,000, vclocks, icount dw 11,487,608 / cp 225,430,001 / ap 225,941,500, history), `timebase` (29155 boundaries, epochs by quantum, frame counts, stagger from 28194, pcie_mem, sio), `power_on`, `loader`, `kernel_log`, machine states, exit status and option lines; `ap.log`, `cp.log`, `dw.log`, `ap-unimp.log`, UART logs, loader log; `ap-esram-end.bin`, `ap-klog.bin`, `dw-sram.bin` | all identical |
| `sp-b1` (baseline build, QMP) vs `sp-n1` and `sp-n5` (new build, ctl), budget 0.5 | the same fields and files | all identical except the intended log change: `ap.log` gains the one `pl330-exec` summary line, and `ap-unimp.log` equals the baseline with every exec line after the 64th per (pc, opcode) removed (sha256 of the filtered baseline = the new file) |

Review follow-ups: emulators `916e831` (the P bottom half runs on the iohandler context, where the requests are
served, so P leaves after `do_vm_stop()` returns; a hello that was not sent sets the error) and prism-research
`354c9242f` (a failed fire-and-forget cont stops the run at once instead of at the 120 s stall guard). Receipts on
build `916e8310b8fc-1db7a8f5`: `sp-c45b` (ctl, budget 0.45) is identical to `sp-q45`, and `sp-n6` (ctl, budget 0.5,
26.0 s) is identical to `sp-n5`.

`apply_iterations_total` (51155) is also equal, although it is a host-timing count. Method: the deterministic fields
above compared as JSON, the logs and dumps by sha256 with the run-directory path replaced in every line; host fields
(wall, drain host seconds, apply iteration counts) left out.

## 4 Wall time after the change [O]

| Run | Channel | Budget | Wall |
| --- | --- | --- | --- |
| `sp-b1` (baseline) | QMP | 0.5 | 254.9 s |
| `sp-q45` | QMP (control, new build) | 0.45 | 185.8 s |
| `sp-n5` | ctl | 0.5 | 24.9 s (10.2x) |
| `sp-c45` | ctl | 0.45 | 25.8 s |

Remaining parts of `sp-n5` [O profile]: start-up and Darwin phase about 1.5 s; boundaries 0..28378 in about 15 s
(0.48 ms per boundary: the AP+CP and the Darwin run-and-stop cycles, median 78, 134 and 66 us from `C` to `P`, and about
ten 16-55 us channel round trips); the last 782 boundaries (stagger, long epochs) about 7 s with the AP vCPU busy (31 %
of it in eMMC SDMA reads, one 512-byte `blk_pread` through the block thread pool per sector); input re-hash and dumps
about 1.5 s. A run directory shrinks from 324 MB to 18 MB.

## 5 Checkpoint-resume: evaluated, not implementable now [O source, I]

Resuming `power-on` from a saved triple would need every guest-visible state of the three machines and of the launcher
in the checkpoint. Today the ROM path refuses that on purpose:

- migration blockers registered on the ROM path: the Darwin machine (`the peripheral and link state is not migrated`;
  no vmstate at all), `spacc-engine` / `emmc-boot-op`, `crypt-emmc-xts`, the SPI0 link (`a6700-spi0.c`) and the SIO link
  (`a6700-sio.c`) [O source];
- the link queues and stamps (SPI0 inq/schq/outq, level history, PCIe MEM queues, SIO stamps) are file-scope state with
  no vmstate by design; about 250 file-scope state variables exist across the machine sources (CP 83, AP 75, Darwin 46,
  SPI0 23, SIO 7) [O grep, approximate];
- the time base `pre_save` refuses a save after a quantum change, and the power-on quantum changes adaptively [O
  `a6700-timebase.h`];
- the launcher's own lockstep state (quantum, last counters, SIO recency, stagger) is not persisted, and `summary.json`
  records `snapshot_blockers: no snapshots on the ROM path` [O].

A resume with any missed field diverges silently, and a cold-vs-resumed comparison at one frontier does not show state
that matters only later [I]. Removing the blockers before that state is covered would weaken the guards. The path to a
sound resume: blobs for the Darwin machine and every ROM-path model (the `a6700-snap.h` mechanism), vmstate for the link
queues at a drained boundary, a pre_save rule for quanta that changed, launcher state in the checkpoint, a source check
that every new file-scope state variable is either saved or declared non-state, and a resume check against the saving
run's boundary stream over the overlap.

## 6 Not done, with reasons [I]

- eMMC read-ahead in `hw/sd/sd.c` (about 1 s now, more once the kernel and rootfs load): a QEMU-core block-path change;
  left for its own record.
- Running Darwin while the CP finishes its epoch (about 1.5 s): guest-invisible by analysis but it changes the epoch
  order the lockstep tests pin.
- Changing the quantum policy or the icount shift: guest-visible timing, out of scope.
