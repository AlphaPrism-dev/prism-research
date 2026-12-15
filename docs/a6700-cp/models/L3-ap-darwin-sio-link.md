# L3 AP to Darwin SIO link

Status: opt-in
Audit: partial

Index: [INVENTORY.md](../INVENTORY.md), section 5. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row. Board-input rows added 2026-12-15 (plan T); the index row stays because Status and Audit did not change.

## Identity

- Side: Shared cross-side contract.
- Sides: AP SIO ch0 (A12, opt-in `darwin-link=<chardev>`); Darwin power IC ([X1](X1-darwin.md), separate machine sony-a6700-darwin). The Darwin end of the link is the MFS5 CSIO slave of X1 (plan X.1 rules).
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.
- Carried over the link: the Darwin reply fields that hold the board inputs (reply +0x18 pin bits, +0x30 battery, +0x31 AC adapter) [O]; the values are the board defaults of X1 (plan T.1).

## Status and options

- Status (the contract as a whole): A12 opt-in and X1 model, so **opt-in** for the contract.
- Options: `darwin-link=<chardev>` [harness] (A12 side); `darwin-mfs3-i2c`, `darwin-i2c-0x6b` (X1 side, default on); `board-power-on` (X1 side, default on, `=off` = the values before T.1).
- Plan X.1 (X1 side): `darwin-mfs-fm3` [model], default on: the Darwin slave follows the CM rules (UPCL, REC, FIFO2 overrun, FRIIE idle detection); `=off` is the pre-X.1 slave, which keeps the ORE lock. The answer and the apply of an XFER call one shift function, so they cannot diverge.
- Plan Y.1/Y.2: `sio-xfer-time` [model] on the AP (A12, default on, needs `darwin-link` and `sio-boundary-apply`); the XFER carries T and Darwin applies per character (`darwin-mfs-fm3` on, T > 0). `sio-xfer-time=off` or `darwin-mfs-fm3=off`: T = 0 (one frame at the stamp).
- Plan U.1/U.2: `sio-boundary-apply` [model] on the AP (A12) and Darwin (X1), must match, default on, needs `darwin-link` and `timebase-quantum-ns`; `=off` is the on-arrival exchange (HELLO version 1). `sio-vclock-offset-ns` [harness] on Darwin, set by the launcher while Darwin is paused (phase-1 offset).

## Sources audited

- Checked items (the audit as a whole is not complete): the reply field offsets +0x18, +0x30, +0x31 as read by the loader (X1 Sources audited).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |
| Reply carries the board pin bits (+0x18) | X1 0xD1F2, reply frame | AP loader psw_off | yes | [O] board defaults (T.1); value 0x4A09 seen in run x-gates (E6700033, E6700034) |
| Reply carries battery and AC adapter ADC bytes (+0x30, +0x31) | X1 ADC 0x5DB2..0x5E22 | AP loader lowbatt | yes | [A] values 0xB00 and 0x000 |
| Stamped link: HELLO version 3; XFER {u32 seq, u64 stamp (AP guest ns), u32 T (ns, 0 = one frame), n bytes}; XFER_RESP {u32 seq, n bytes} (plan Y.1 adds T) | hw/misc/a6700-sio.h wire, a6700-sio.c sio_exchange, sony-a6700-darwin.c dw_link_frame | AP START, Darwin link read | yes | [I] stamp = the START's guest ns; [A] one binary on both ends; default on, off = version 1 and on arrival |
| AP BUSY for T after the START (plan Y.1, sio-xfer-time): the answer is taken at the START, the done latch and IRQ at the end of T; a write during the frame stops the VM (`sio-abort-mid-frame`) | a6700-sio.c sio_start, sio_busy_fire, sio_write; E9865 contract (sony-a6700-cp.c) | AP loader poll of bit 29 (0xFE04DEB0..0xFE04DECC) | yes | [I] formula and BUSY self-clear (the CP latch is not copied); [O] div 3 from the loader; a 128-byte frame lasts 174297 ns |
| Darwin answers from its paused TX FIFO (first n bytes, not popped; 0xFF past the FIFO or slave off) and applies the frame at stamp + offset (plan Y.2: per character, see X1): RX gets the AP bytes, n TX bytes are popped and must equal the answer, else stop `sio-stale-answer` | sony-a6700-darwin.c dw_sio_receive, dw_sio_apply, dw_sio_drain; csio_shift (plan X.1) | AP XFER, Darwin MFS5 slave | yes | [I] the answer is the shift of a copy of the slave state and the apply shifts the real state with the same function; the compare catches any change between boundary and stamp |
| Darwin MFS5 overrun on the link: a frame that arrives with FIFO2 full sets ORE, clears FE2 and drops the bytes; ORE holds until SSR REC or UPCL | CM p.113-119, Fig 2-4 p.83 [W]; ISRs test ORE [O] | AP XFER #2 onwards (acceptance run gates) | yes | [W] semantics (plan X.1); the firmware writes UPCL before each transfer [O harness], never REC |
| Epoch order and cut: AP first; each AP cut stop (250 us after the stamp) followed by Darwin to the same stop; drains (post-drain: dw.due == 0, plan Y follow-up); quantum 250 us while SIO runs | tools/research/a6700.py ap_epoch, sio_follow, drain_sio, sio_quantum_ns | launcher lockstep | yes | [O] phase-1 offset 112000000 ns from the gate; [I] one frame per epoch (plan U notes 3); default on |
| Frame in flight across a full boundary (plan Y follow-up): Darwin fires the events due before its clock, the later character events keep their stamps and fire when Darwin passes them; the full-boundary drain waits for dw.due == 0, not queued == 0; a new XFER while a frame is in flight is still `sio-pending-at-answer` | sony-a6700-darwin.c dw_sio_due, dw_sio_ev_at, dw_sio_vm_change; tools/research/a6700.py sio_drained, drain_sio | full-boundary and cut drains (launcher) | yes | [I] events are clock-driven and a resume fires those at or before the clock; [A] an event exactly at the boundary fires at the resume, so it is not counted as due; [I] T < frame spacing (AP BUSY ends before the next START, ~1117 us apart) |
| XFER #1 (InitCom) held in Darwin's RX FIFO without consumption | E6700034 run x-gates (Darwin icount ~2.1M) | AP InitCom | no | [U] cause; acceptance gate set in gates-u3-dw.txt (coordinator run) |

## Code

- hw/misc/a6700-sio.c (AP-Darwin wire); hw/arm/sony-a6700-darwin.c (Darwin end).

## Open

- Function rows of the AP-Darwin SIO link are not audited yet; A12 and X1 link here.
- A full boundary may fall inside a frame's T (plan Y follow-up, coordinator run y-gates stopped at boundary 28206 on the queued-0 drain). The model keeps the frame's stamps; the launcher drains on `due`.
- Delivery is stamped with `sio-boundary-apply` on (plan U.1); determinism and the absence of overruns and underruns are for the acceptance run (gates-u3-dw.txt, coordinator). The `=off` control keeps on-arrival delivery (F32-H14). Darwin underruns on XFER #2..#15 [U] (F32-H9, F32-H15) until that run shows otherwise.
- The XCS line (AP P4.2 to a Darwin pin) is not on the wire; its edges are not sent (plan U.3.2, [U] pin).
- The board values in the reply are [A] until measured (X1 Open).
- Plan X: the XFER #1 hold is not explained by the overrun rule (the overrun is at XFER #2); the cause stays [U] until the acceptance gates (gates-x-dw.txt, coordinator) show the Darwin arm, ISR and completion stops.

## Records

- E6700033 (reply inputs and board defaults); E6700034 (run x-gates: 208 Darwin XFERs, 20 TX-underrun lines, on-arrival delivery, no repeat).
- None recorded in the old row otherwise.
- plan U (2026-12-15): stamped deterministic SIO link and launcher epoch order (emulators qemu-a6700 plan U.1/U.2 commit, prism-research commit of this plan); the run receipts are the coordinator's gates-u3-dw.txt and acceptance runs.
- plan X (2026-12-15): the Darwin slave end follows the CM (X1 plan X.1, emulators commit 58574a1); answer and apply share one shift; the link rows above. Acceptance run: coordinator.
- plan Y (2026-12-15, emulators commit of plan Y, prism-research commit of plan Y): AP BUSY for the frame time (`sio-xfer-time`, HELLO version 3 with T), per-character apply on Darwin, the drain counts a frame after its last event; the run receipts (power-on gate, =off control, determinism) are the coordinator's.
- plan Y follow-up (2026-12-15, emulators and prism-research commits "plan Y follow-up: in-flight SIO frames across boundaries"): boundary JSON `sio.due` (frames with an event before the clock not yet fired; read-only); the full-boundary and cut post-drains test `due == 0` instead of `queued == 0`; hermetic launcher cases for a frame spanning a full boundary.
