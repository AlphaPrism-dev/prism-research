# C30 HDMI CEC controller (earlier called "CP transfer-engine page")

Status: model
Audit: audited (driver decoded 2026-12-24)

Index: [INVENTORY.md](../INVENTORY.md), section 2. The file name is kept because records link to it.

## Identity

- Side: CP (Cetus, AArch32).
- Block: HDMI CEC controller, not a transfer engine [O: the driver init 0xBE3FDC takes the window record
  0xF4810000, size 0x190; its users are the CEC stack].
- Base / IRQ: `0xF4810000`, a 32-bit register per word. The driver uses no interrupt, it polls every 20 ms [O].
- Clocks, resets and nets: [U].

## Status and options

- Status: **model** (`cp-cec`, default on). `cp-cec=off` gives the plain storage page of `cp-reg-store` back.

## Contract

| Offset | Meaning | Label |
| --- | --- | --- |
| +0x000..+0x03C | transmit bytes | [O] |
| +0x040 [4:0] | number of transmit bytes | [O] |
| +0x044 bit 0 | start the transmission | [O] |
| +0x048, +0x04C, +0x09C, +0x0A4, +0x0AC, +0x0B0 | set-up words, storage | [U] |
| +0x094 [4:0] | length of the received message | [O] |
| +0x098 bit 0 | receiver on | [O] |
| +0x0A0 [3:0] | logical address | [O] |
| +0x180 | status, write 1 to clear: bit 0 message received, bit 1 not acknowledged, bit 2 line error, bit 3 acknowledged | bits [O]; write-1-to-clear [I] |
| +0x184 | mask of the same bits, storage | [O] |

[A] Nothing is connected to the CEC line: no message arrives, and a transmission ends at once, not acknowledged.

Why it matters: as plain storage the page gave the driver its own clear of +0x180 bit 0 back as a received message.
The driver read length 0 from +0x094 and reported an error, the CEC stack switched the block off and on, and the same
happened again, about every 3 ms from 1.12 s on without an end. This kept the four CP cores about half busy.

## Sources audited

- cpapp: driver init 0xBE3FDC; receive 0xBE4229; transmit result 0xBE4414, 0xBE4639; byte copies 0xBEF612, 0xBEF618.

## Code

- hw/arm/sony-a6700-cp.c: `cp_cec`, `cp_regs_write`.

## Open

- A connected HDMI sink (received messages, acknowledged transmissions).

## Records

- E6700051 (cp-cec, runs fast-5 and fast-6)
- E9880, E9883 (old "transfer engine" reading, superseded)
