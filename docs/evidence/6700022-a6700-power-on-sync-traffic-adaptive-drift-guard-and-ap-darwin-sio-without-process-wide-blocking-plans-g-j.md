# E6700022 - ILCE-6700 power-on synchronisation: the fixed 1 ms lockstep becomes a traffic-adaptive drift guard (plan G), and the AP-Darwin SIO stops blocking the process (plan J, Darwin joins the guard)

**Date:** 2026-12-14 (session) · **Round:** E6700022 · **Type:** launcher and emulator model work with host-side power-on runs (no write to the camera, no camera access of any kind).

Labels: [O] observed in a run log, counter or summary (run name given), [I] inferred, [A] chosen or assumed, [U] unknown, [O-neg] searched and absent.

Source notes: run directories `g`/`i`/`j`/`k`/`l`/`m` E3 pairs, `j-gates` (plan J decode, build `82ffa9b`), `l-gates` (Darwin receipts, build `728b7f3`), `m2-dram` (end state, build `711ade1`). The reviewer-approved plan text was kept in the session scratchpad and is not durable.

## 1 Why (owner decision 2026-12-14)

The owner asked that the power-on follow the real camera. The AP (CXD90057) and CP (CXD90058) share no documented clock and exchange no time value; they order each other only by handshakes with long or unbounded waits [O, E6700003: "SPI 1st" REQ wait 3 s, ring replies time out at 0xFFFFFFFF]. The owner therefore removed the fixed 1 ms lockstep. A very generous bound is kept, because in emulation the AP runs about ten times faster than the CP (E9492) and, with no bound, would exhaust its 3 s REQ wait before the emulated CP is ready. That bound must stay well below the smallest firmware cross-chip wait.

## 2 Commits

| Change | emulators | prism-research |
| --- | --- | --- |
| Plan G: SPI0 frame counters in `timebase-boundary`; quantum settable between epochs | `d1baccf` | `c7f6bbbfe` (traffic-adaptive drift guard in `tools/research/a6700.py`) |
| Plan G follow-up: boundary skew tolerates each member's icount stop grain (2^shift ns) | none | `dff86311f` |
| Plan J: AP-Darwin SIO without process-wide blocking; Darwin `timebase-boundary`; SIO counters; `sio-timeout` stop | `0f6c2cf` | `877a478ce` |

## 3 Mechanism [O] code and counters, [I] safety argument

- **Drift guard (G).** Each boundary samples the frame counters `spi0 {tx, rx}` (and, after J, `sio {tx, rx}`) of every member. If any counter changed in the epoch just run, the next quantum is `Q_MIN` = 1 ms; otherwise it doubles up to `Q_MAX` = 100 ms. The quantum is set with `qom-set timebase-quantum-ns` while all members are paused, so it applies from the next epoch. Frames are still applied on arrival, so runs are not bit-identical across host loads [O, summary `timebase.delivery`].
- **Residual gap (accepted, cited in the launcher comment).** The first handshake after a quiet stretch can still cost the AP up to `Q_MAX`, because the quantum drops one epoch later. That is safe only because no single-handshake wait on either chip is shorter than about 100 ms, from the record survey (E6700003) [I].
- **Darwin in the group (J.3).** The barrier covers `dw`, `cp` and `ap`, driven only by the launcher's QMP lockstep path; the direct two-machine barrier stays unset. Darwin's `timebase-boundary` uses the same JSON builder with its `power_gate` sample added (plan K).
- **SIO slave (J.1, emulators `hw/arm/sony-a6700-darwin.c`).** Darwin decides by its hardware enable state (FM3 MFS5 CSIO: SMR mode 2 and SCR MS/RXE/TXE), not by a one-frame arming bookkeeping. RXE on: the AP's bytes are received (overflow sets ORE). TXE on: queued bytes are shifted, and bytes beyond the queue are a TX underrun that shifts 0xFF [A]. Slave off: the AP receives 0xFF [A]. The reply is made at once in the chardev read handler.
- **SIO master (J.2, emulators `hw/misc/a6700-sio.c`).** The synchronous exchange is kept. Before each blocking read of the RESP, the master polls the socket with a 10 s host-time budget per transfer. On expiry, a half-read frame or a peer close it logs the reason, keeps BUSY set and requests a VM shutdown with an error cause (never a synchronous stop inside an MMIO write). The launcher maps that line to `stop.reason` `sio-timeout`.
- **Why J.** In the free-running `j-gates` run (build `82ffa9b`) all 27 loader steps ran, then the AP hung. Darwin's log: "AP XFER seq 2 (128 bytes) held until the SIO slave is armed (icount 110,072,008)". Darwin had armed its slave once (XFER #1) and had not re-armed when XFER #2 arrived. Darwin ran free, about 110 M instructions ahead of the AP's 10 M, so its own 500 ms waits expired in Darwin time long before the AP sent again [O]. The real chips run concurrently; this stall was an emulator artifact.
- [I] A real SIO master clocks 128 bytes on START regardless of the slave; an unarmed slave shifts idle bytes and does not receive. The firmware tolerates that through CRC retries until its own timeout.

## 4 Results

- **Heads.** The E3 preload heads are unchanged after plans G and J: `g-e3-*`, `i-e3-*`, `j-e3-*` show icount 145,053,219 (default) and 145,058,138 (`scu-seed=off`).
- **Milestone run `m2-dram`** (budget 3.0 s AP time, build `6ed46cfb03b2-78eb5963`, the power-on launcher with plans G, J and K): `timebase.drift_policy` = `adaptive`, `q_min_ns` = 1000000, `q_max_ns` = 100000000, `boundaries` = 88, `max_skew_ns` = 0 (all three vclocks equal at every boundary up to the stop grain), `epochs_by_quantum_ns` = {1000000: 23, 2000000: 12, 4000000: 7, 8000000: 7, 16000000: 6, 32000000: 5, 64000000: 5, 100000000: 23}.
- **Counters at stop, `m2-dram`** (`timebase.frame_counts_at_stop`): `dw` sio tx 37 / rx 37, `ap` sio tx 37 / rx 37, `ap` spi0 tx 4 / rx 1, `cp` spi0 tx 1 / rx 4, `dw` spi0 0 / 0, `cp` sio 0 / 0.
- **Darwin log, `m2-dram` (`dw.log`).** 16 "XFER #" lines and 30 "TX underrun" lines. The log is rate-limited, so the counters (37 per side) are the count of record. The first XFER (seq 1) received `AP byte0 0x11, Darwin byte0 0x10` with CRC field `0x8d36` at icount 66706, the same byte-0 reply as in `l-gates`.
- **Timeout path.** `ap.log` of `m2-dram` has no `SIO-TIMEOUT` line [O-neg]; the run ended by budget. The `sio-timeout` path is coded but was not exercised in the receipts above.

## 5 Open items

- [U] Darwin's TX underruns on most later SIO XFERs (30 underrun lines against 37 transfers): the re-arm timing that causes them is not decoded. Each underrun is a visible firmware retry (the AP's byte-0 and CRC checks fail on 0xFF), never a faked success [O from the check rule].
- [I] Loader steps 15 and 16 (`ld mini-ldr.bin`, `snd bin BootRom`) carry the backup-state flag 0x8000 in the step table of `m2-dram`; the fact sheet records them as skipped by that flag, which is the loader's own choice [I, not a model fault].
- [U] CP and Darwin emulation speed bounds throughput; the speed-up measured for plan G (about 3.2x against the fixed 1 ms lockstep, per the plan note) is not re-derived in these receipts.
- [O] The `sio-timeout` stop and the peer-closed case (`SIO-PEER-CLOSED`) are coded and not exercised by any receipt here.
