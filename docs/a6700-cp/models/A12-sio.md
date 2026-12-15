# A12 SIO ch0..2

Status: opt-in
Audit: partial

Index: [INVENTORY.md](../INVENTORY.md), section 1. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: AP (CXD90057).
- Block: SIO ch0..2.
- Base / IRQ (as recorded): `0xF1005000 + 0x1000*n`, INTID 261..263.
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.
- Links: AP-Darwin SIO link rows (owner of the link): [L3](L3-ap-darwin-sio-link.md).

## Status and options

- Status (as recorded): ch0: **opt-in** `a6700-sio` link master to the Darwin machine (X1); the START no longer blocks the process, a host-side 10 s budget stops the VM as `sio-timeout` (fail-closed); ch1/ch2 **missing**. Plan U.1 (2026-12-15): with `sio-boundary-apply` (default on, [model]) the START sends a stamped XFER and asks for a stop 250 us later; the answer comes from Darwin's paused state and the frame is applied by Darwin at its stamp (L3). Plan Y.1 (2026-12-15): `sio-xfer-time` (default on, [model]) holds BUSY for the frame time T and Darwin applies the frame per character (plan Y.2).
- Options (`=off` controls; names checked against a6700_options.json): `darwin-link=<chardev>` [harness]; `sio-boundary-apply` [model], default on, needs `darwin-link` and timebase-quantum-ns; `sio-xfer-time` [model], default on, needs `darwin-link` and `sio-boundary-apply`; `=off`: T = 0, BUSY clears at the START. `=off` of `sio-boundary-apply` is the on-arrival exchange (HELLO version 1)

## Sources audited

- Checked items (the audit as a whole is not complete): the SIO channel table in the GPL tree (`drivers/udif/mach-cxd900xx/platform.c`: base `0xF1005000 + 0x1000 n`, IRQ `261 + n`, no clock or rate descriptor); the AP master register contract in `hw/misc/a6700-sio.c` against the loader's Darwin primitive 0xFE04DD3C (plan U.3.1, 2026-12-15); the chip-select path in the loader's Backup writes (plan U.3.2).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |
| START as the transaction: one XFER of LEN+1 bytes, answered before the write returns (BQL held, 10 s host budget) | a6700-sio.c sio_start / sio_exchange; loader Darwin primitive 0xFE04DD3C (CTRL bit 29, poll to 0) | AP eMMC loader DwnCom and the Darwin primitives | yes | [O] register contract, [A] START as the transaction, [I] bit 29 self-clears; with sio-boundary-apply=off the answer is on arrival |
| Stamped XFER {seq, u64 guest ns, n bytes} and the stop cut 250 us after the stamp (plan U.1, U.1.2) | a6700-sio.c sio_exchange, a6700-timebase.h a6700_timebase_cut | DwnCom:SndBkup frames (about 1117 us apart) | yes | [I] stamp = AP guest ns at START; [A] the cut keeps one frame per epoch (L3, plan U notes 3); default on |
| Transfer time: BUSY for T = 8 * n * 2 * (div + 1) / 47 MHz (div from +0x14 bits 31:24), done latch and IRQ (SPI 0xE5) at the end of T | rate 3 from the loader primitive 0xFE04DD3C (`+0x14 = rate << 24`, E6700011); the formula is the CP's cp-sio-xfer contract (sony-a6700-cp.c, E9865, "Open conflict" block); the GPL udif platform.c SIO entry has no rate or clock descriptor (checked again, plan Y.1) | AP loader wait for BUSY clear (self-clearing bit 29 kept) | yes | [I] the same SIO macro on the AP as on the CP (E9865); [O] div 3 (+0x14 = 0x03000000 for the 128-byte frames); for a 128-byte frame T = 174297 ns (t_c about 1362 ns), below the 250 us cut; the 100 us fallback only for a zero +0x14 word [A] |
| Chip select XCS (P4.2, loader Backup 0xF900B1/0xF9006D, WDATA_CLR/SET around the transfer) | loader Backup map A [O] | DwnCom frame | no | [U] the Darwin pin (SCS5) is not decoded; not on the wire, no edges sent (plan U.3.2) |

## Code

- hw/arm/sony-a6700.c (AP SIO ch0..2); the link wire is hw/misc/a6700-sio.c (see L3).

## Open

- bit 29 self-clearing [W] vs latch [A]; AP-16
- Delivery is stamped and applied by Darwin at its stamp with `sio-boundary-apply` on (plan U.1); the acceptance run (gates-u3-dw.txt, coordinator) decides whether the overruns and underruns are gone (F32-H14, F32-H9, F32-H15).
- Transfer time (plan Y.1): the formula is [I] from E9865; the rate 3 is [O] from the loader. Not yet measured: the BUSY poll count per START (must stay below 0x10000) and the AP icount shift of the acceptance run (coordinator).
- XCS chip select: the Darwin pin is [U]; no edges are sent (U.3.2).
- XFER #1 (InitCom) stays unconsumed in Darwin's RX FIFO for about 2.1M Darwin instructions in the broken run; cause [U] (U.3.3 gates on Darwin 0xB658, 0xBB46, 0xBBF2, 0xBAD4).

## Records

- E6700006, E6700011, E6700022, E6700028
- plan U (2026-12-15): stamped SIO master, stop cut, launcher epoch order (emulators commit and prism-research commit of plan U); U.3.1 evidence check negative.
