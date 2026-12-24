# E6700028 - ILCE-6700 power-on: SPI0 frames are applied only at the paused timebase boundaries (micro-quanta while the link is busy), so the AP-CP download is bit-identical across runs; the AP-Darwin SIO stays on arrival (plan P)

**Date:** 2026-12-15 (session) · **Round:** E6700028 · **Type:** model and determinism record (host-side emulator runs; no write to the camera, no camera access of any kind). Follows E6700027. Frontier F32.

Labels: [O] observed in a run log or run summary (run name and file given), [I] inferred, [A] chosen or assumed, [U] unknown, [O-neg] searched and absent.

## 1 Owner decision (2026-12-15) "boundary micro-quanta"

The owner chose the design: frames between machines are applied only at the shared timebase boundaries while all members are paused; while link traffic runs the quantum drops to a few microseconds. The goal is bit-identical runs. The standing decision is listed once, in [docs/a6700-cp/AGENTS.md](../a6700-cp/AGENTS.md) (standing owner decisions), and links here.

## 2 Before (on-arrival delivery) [O]

Plugin-free repeats `r-rep1`..`r-rep3` (build `aa13dd8f8e88-df45b813`, budget 3.5 s, AP stops at 3.50 to 3.59 s; `ap-bootmode` `0x131`):

| Run | AP SPI0 tx | AP SPI0 rx | CP firmware DOWNLOAD |
| --- | --- | --- | --- |
| r-rep1 | 25,613 | 25,610 | completed (CP runs the MINI Loader) |
| r-rep2 | 648,223 | 648,220 | stalls in the CP ROM monitor |
| r-rep3 | 25,599 | 25,596 | completed |

- [O] The same result with the option off: `s-off` (build `c6788568d912-dbbc1743`, `spi0-boundary-apply=off`, budget 3.5 s) stalls at AP SPI0 tx 674,254 / rx 674,251.
- [O] Mechanism (emulators `hw/misc/a6700-spi0.c`): the master's DR write queues words and a bottom half sends one XFER; the CP slave computes its reply from its TX FIFO when the frame is applied, which is at whatever CP guest time the frame arrives. LINE (REQ/ACK) and SCU frames behave the same way. Plan P notes a first divergence at XFER #5 (reply `0xFFFF` against `0x10C3`) between two q-series gate runs (`q4-cpexc`, not one of the summaries cited here). [O plan note, receipt not cited]
- [O] `a6700-sio.c`: the AP START blocks under the BQL until Darwin's RESP, and Darwin answers from its MFS5 state at arrival, the same host-timing leak. The real AP primitive `0xFE04DD3C` polls START bit 29 up to `0x10000` reads, so an asynchronous completion is how the hardware is used.

## 3 The model (emulators `c678856`, option `spi0-boundary-apply`) [O] in code, [A] in the timing

- Default-on option `spi0-boundary-apply` on both `sony-a6700` (AP) and `sony-a6700-cp` (CP); `=off` restores on-arrival delivery. Machine-level trigger `spi0-apply` (QMP `qom-set`), accepted only while paused.
- Data words leave only at the boundary stop and at the end of `spi0-apply`. The XFER bottom half is not used while the option is on. One XFER carries every word in the TX FIFO, so grouping is a function of guest state only.
- Received frames are queued with their sender stamp. Per link direction the receiver keeps the last due time; level frames (REQ/ACK, CP_RESET/CP_BOOTMODE) keep their spacing with `G_LINK` = 10 ms [A], so a CP_RESET 0 -> 1 ms -> 1 hold is exact unless the receiving boundary's latency is longer. Data frames are due at their arrival boundary unless queued behind a pending level frame.
- Guarantees stated in the code: no reordering within a direction; level spacing is stretched, never compressed; a level gap above `G_LINK` resets the level latency. `cp-reset-hold=off` together with the option is refused at init (its VM start from the SCU path would resume the CP without the launcher's cont).
- [I] Worst-case DOWNLOAD guest time is about one `Q_SPI` per word round trip (about 25,600 round trips at 1 us, roughly 26 ms) plus the CP ROM's own processing; the co-simulation timing rules are [A] (the real SPI and GPIO are continuous).

## 4 The launcher (prism-research `bb3d57d36`) [O]

- At each boundary, after every running member is paused: loop { read every member's SPI0 counters; if `sender.tx == receiver.rx + receiver.queued` for both directions and no member has `queued` > 0, stop; else write `spi0-apply` to every member with `queued` > 0 }. A word's round trip completes inside one boundary. Host-time limit 10 s, stop reason `link-drain-timeout` (fail-stop, no value).
- Quantum: `Q_SPI_NS` = 1,000 ns after a boundary at which SPI0 counters moved (one 16-bit word at the 16 MHz SCK the loader programs, E6700006 Init SPI [I]); SIO traffic keeps 1 ms; a quiet stretch doubles to 100 ms.
- Phase 1 (Darwin only, AP and CP not running): the drain is skipped while either SPI0 end is not running.
- `summary.json` `timebase`: `spi0_policy` (`boundary-apply` or `on-arrival`), `q_spi_ns`, `apply_iterations_total`, `apply_iterations_max_per_boundary`, `drain_host_s_max`; `delivery` = `boundary-apply (SPI0), on-arrival (SIO)`. The run prints a `wall:` line. Tests and the default-on classification: prism-research `a0f9cad61`.

## 5 After (receipts) [O]

All on build `c6788568d912-dbbc1743` (emulators `c678856`), launcher with `ap-bootmode` `0x131`, budget 3.5 s, stop `budget` at AP guest time 3,597,079,000 ns.

| Run | Host load | Wall (host s) | AP SPI0 tx / rx | CP SPI0 tx / rx | Apply iterations | Drain host max (s) |
| --- | --- | --- | --- | --- | --- | --- |
| s-det1 | none | 162.4 | 25,578 / 25,575 | 25,575 / 25,578 | 51,153 | 0.037 |
| s-det2 | none | 160.6 | 25,578 / 25,575 | 25,575 / 25,578 | 51,153 | 0.011 |
| s-det3 | deliberate (parallel E3 runs) | 161.7 | 25,578 / 25,575 | 25,575 / 25,578 | 51,153 | 0.023 |
| t-cpexc | none | 182.7 | 25,578 / 25,575 | 25,575 / 25,578 | 51,153 | 0.016 |

- [O] Identical across `s-det1`..`s-det3`: the `cp.log` XFER lines (md5 `96c0130d...`), the whole `cp.log` (124 lines) and the whole `dw.log` (40 lines) are byte-identical; `boundaries` 28,213; `q_spi_ns` 1,000; `max` 3 apply iterations per boundary; icount `dw` 112,340,269, `cp` 1,798,028,001, `ap` 1,798,539,500 (the same in `t-cpexc`).
- [O] Every P run reaches the CP MINI Loader (`cp_ml_entry` hit at `0xFE0A4000`, `t-cpexc` `cp-gates.log`); no SPI wait expires (no timeout or error line in `loader-log.txt` or `ap.log` of `s-det1` and `t-cpexc`; `t-cpexc` loader summary `failure` = none, 27 steps, the last `SPI 1st`); the AP reaches its step 27 (`ap-gates.log`, icount 35,272,740).
- [O] `s-off` (same build, `spi0-boundary-apply=off`) reproduces the on-arrival stall (674,254 frames). The on-arrival runs of section 2 used the earlier build `aa13dd8` (no boundary apply), so the comparison of sections 2 and 5 crosses builds; the same-build control is `s-off`.
- [O] Wall per run: 160 to 183 s for 3.5 s AP time (before: about 130 s for `s-off`); the ceiling of 8 min is met.

## 6 Not deterministic yet: SIO (open)

- The AP-Darwin SIO is still on arrival. In every P run the SIO counters at the stop are one frame each way (`s-det1..3`, `t-cpexc`), against 37 each way in `m3-klog` (ROM path before P). [O] The AP is at its step 27 in the P runs (section 5), so the link carries only the InitCom XFER #1 before the stop [I].
- Darwin's `icount` is identical in the three P runs (112,340,269), but this is a single-frame exchange, so SIO determinism over longer traffic is open (F32-H14).
- The Darwin early TX underruns recorded in E6700025 (`m3-klog`: XFER #2..#15 answered `0xFF`, later replies mixed `0x10` and `0xFF`; 30 underrun lines in `dw.log`) are not reproduced on the P path, because the P runs do not reach those transfers. Whether they are a Darwin re-arm effect or an artifact of on-arrival delivery is open (F32-H9, F32-H15).
- Darwin SIO firmware facts (reported in the session notes; no receipt cited here, so the label is [U] as to source): PendSV priority `0xF0` (SHPR3 write `0x6A70`); scheduler `0x7156` runs inside PendSV. Not the main blocker.

## 7 SPI0 patience [O static]

- The AP word primitive `0xFE0626CC` bounds each TX-empty and BSY-clear wait with `0x2DC6C0` us (3 s guest, CNTPCT-based, `0xFE05B094`). The ready, ack and response waits (`0xFE061C98`) have no overall bound. The CP Cetus ROM monitor waits (`0xFFFF17FC` recv 8 words with the RFF gate, `0xFFFF17A0`, `0xFFFF1870`) are unbounded. Any added per-word latency below 3 s guest keeps the firmware path.

## 8 Claims and frontier

- Map claim C6700029 (sections 2 to 5): on-arrival SPI0 delivery gives run-dependent download results (25,599 to 648,223 frames); the boundary apply gives identical SPI0 counts, XFER lines and icount across three runs, one under host load.
- Frontier F32: F32-H14 (new, open): SIO determinism. F32-H15 (new, open): the Darwin early underruns on the on-arrival path.

## 9 Limits

- [A] the 1 us `Q_SPI`, the `G_LINK` of 10 ms and the boundary-instant data path are co-simulation rules, not measured hardware timing.
- Sample size: three P runs plus one `t-cpexc` run, all on one build; no P run with SIO traffic beyond one frame.
