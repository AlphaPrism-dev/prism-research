# C30 HDMI CEC controller (earlier called "CP transfer-engine page")

Status: model
Audit: partial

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
| +0x044 bit 0 | a write of 1 starts a transmission; the bit clears itself | start [O]; clears itself [I] |
| +0x048, +0x04C, +0x09C, +0x0A4, +0x0AC, +0x0B0 | set-up words, storage | [U] |
| +0x094 [4:0] | length of the received message | [O] |
| +0x098 bit 0 | receiver on | [O] |
| +0x0A0 [3:0] | logical address | [O] |
| +0x180 | status, write 1 to clear: bit 0 message received, bit 1 not acknowledged, bit 2 line error, bit 3 acknowledged | bits [O]; write-1-to-clear [I] |
| +0x184 | mask of the same bits, storage | [O] |

[A] Nothing is connected to the CEC line: no message arrives, and a transmission ends at once, not acknowledged.

Start bit [O unless marked]: the driver works through lists of 20-byte steps (type, class, register descriptor, value,
function); a step of type 0 (0xBE6902) is one plain write of its value. The descriptor of +0x044 (0x11A8AFC) is used by four
steps: value 0 in the open list 0x11A86A8 and the close list 0x11A8798, value 1 in the lists that transmit a poll
(0x11A88B0) and a message (0x11A8950). A second poll, a retry and the next message therefore write 1 again without a 0
before it, and nothing reads the register: every write of 1 is a new transmission, so the bit clears itself [I].

Why it matters: as plain storage the page gave the driver its own clear of +0x180 bit 0 back as a received message.
The driver read length 0 from +0x094 and reported an error, the CEC stack switched the block off and on, and the same
happened again, about every 3 ms from 1.12 s on without an end. This kept the four CP cores about half busy.

## Sources audited

- cpapp: driver init 0xBE3FDC; receive 0xBE4229; transmit result 0xBE4414, 0xBE4639; byte copies 0xBEF612, 0xBEF618;
  step lists 0x11A86A8, 0x11A8798, 0x11A88B0, 0x11A8950, step type table 0xE7F80C.

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |
| Transmit with status (not acknowledged) | driver step lists | CEC stack | yes | [I] |
| Receive (no message ever arrives) | driver init and receive code | CEC stack | partial | [A] |
| Connected HDMI sink | - | - | no | [U] |

## Code

- hw/arm/sony-a6700-cp.c: `cp_cec`, `cp_regs_write`.

## Open

- A connected HDMI sink (received messages, acknowledged transmissions).

## Records

- E6700051 (cp-cec, runs fast-5 and fast-6)
- E9880, E9883 (old "transfer engine" reading, superseded)
