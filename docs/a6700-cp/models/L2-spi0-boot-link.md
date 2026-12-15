# L2 SPI0 boot link (AP PL022 master, CP PL022 slave)

Status: opt-in
Audit: partial

Index: [INVENTORY.md](../INVENTORY.md), section 5. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: Shared cross-side contract.
- Sides: AP PL022 SPI0 master (A5, opt-in `spi0-link` [harness]); CP PL022 SPI0 slave (C32, opt-in `cp-spi0-slave`, `cp-spi0-link`).
- Wire: chardev link frames (XFER, XFER_RESP, LINE REQ/ACK, SCU CP_RESET/CP_BOOTMODE); words applied at the paused timebase boundaries (`spi0-boundary-apply`, default on).
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.

## Status and options

- Status (the contract as a whole; model only if every side is model): A5 opt-in, C32 opt-in, so **opt-in** for the contract.
- Options: `spi0-link` [harness], `spi0-req`/`spi0-ack` [param]; `spi0-boundary-apply` (default on, `=off` on-arrival); `cp-spi0-link`, `cp-spi0-req`, `cp-spi0-ack` (CP side, opt-in).

## Sources audited

- Plan P decodes (2026-12-15): a6700-spi0.c (plan P cites ~281-379, ~433-445, ~479-505; line numbers may have moved); AP word primitive 0xFE0626CC (bound 0x2DC6C0 us = 3 s guest); ready/ack/response waits 0xFE061C98 (no bound).
- CP ROM monitor waits (plan P): 0xFFFF17FC (recv 8 words, RFF gate), 0xFFFF17A0, 0xFFFF1870 (unbounded).
- E6700027 (DOWNLOAD path), E6700028 (determinism stops s-det1..3 bit-identical; on-arrival repeats r-rep1..3 and the off run s-off).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |
| Master DR writes queue words; the bottom half sends one XFER (on-arrival mode, `spi0-boundary-apply=off`) | E6700028; plan P | AP loader and CP push | partial | [O] |
| Slave computes the reply from its TX FIFO when the frame is applied (chardev read handler) | E6700028; plan P | CP ROM monitor and MINI Loader | partial | [O] |
| LINE (REQ/ACK) and SCU frames (CP_RESET, CP_BOOTMODE): level frames carry the sender stamp | E6700028; plan P | AP and CP loader | partial | [O] stamp; [A] G_LINK 10 ms |
| Boundary apply (`spi0-boundary-apply`, default on): data words sent only at the boundary stop or at `spi0-apply`; due = max(B, last_due); level spacing kept | E6700028; plan P.1 | both machines | partial | [A] co-simulation rule |
| Launcher apply loop to a fixpoint at each boundary; Q_SPI 1 us; `link-drain-timeout` 10 s host | E6700028; plan P.2 | launcher (tools/research/a6700.py) | partial | [I] 1 us = one 16-bit word at 16 MHz SCK (E6700006) |
| AP word primitive 0xFE0626CC: TX-empty and BSY waits bounded at 0x2DC6C0 us (3 s guest) | E6700028; plan P | AP loader | partial | [O] patience; the model must answer inside the bound |
| AP ready, ack and response waits 0xFE061C98: no overall bound | E6700028; plan P | AP loader | yes | [O] |
| CP ROM monitor waits 0xFFFF17FC, 0xFFFF17A0, 0xFFFF1870: unbounded | E6700028; plan P | CP ROM monitor | yes | [O] |
| CP firmware DOWNLOAD (size 0x9F40 to 0xFE0A3FF0, entry 0xFE0A4000) reaches the CP MINI Loader | E6700027; E6700028 | CP ROM monitor, then MINI Loader | partial | [O] decode; the MINI Loader 2ND! poll is answered in L1 (E6700029, E6700030, E6700034) |
| Determinism: plugin-free power-on runs bit-identical with boundary apply (s-det1..3); the off run stalls (on-arrival) | E6700028 | co-simulation | partial | [O] |

## Code

- hw/misc/a6700-spi0.c (link wire, boundary apply); hw/arm/sony-a6700.c and hw/arm/sony-a6700-cp.c (wiring); launcher tools/research/a6700.py (apply loop, quantum).

## Open

- SIO (AP to Darwin) is still on arrival, not deterministic (see L3).
- The MINI Loader 2ND! poll (0xB_FE0B0000) is answered in L1 (E6700030, E6700034); the memory frames of this link carry the write.
- SPI1-4 not checked (A5); the "SPI 1st" payload [U] (C32).

## Records

- E6700027, E6700028, E6700029 (plans N to Q stops); E6700030 (PRSNT LINE frame and the MEM_WR, MEM_RD and MEM_RD_RESP frame family on this link, HELLO version 3); E6700034 (run x-gates: the CP download, the jump to the pushed block).
