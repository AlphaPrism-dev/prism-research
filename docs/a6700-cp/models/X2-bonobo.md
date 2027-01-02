# X2 Bonobo IS/lens MCU, Renesas H8

Status: model
Audit: partial

Index: [INVENTORY.md](../INVENTORY.md), section 4. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: Aux MCU or module.
- Block: Bonobo IS/lens MCU, Renesas H8.
- Identity (as recorded): `R2J30503LG` [W, high].
- Bus and side: CP SIO channel 4 (0xF1009000), CP master, full duplex [O] (the old row said ch0/ch1).
- Ready line P11.9, polled before each status exchange (0xA8BCEE) [O].
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.

## Status and options

- Status: **model** of the CP-side link with replies; the H8 itself is not emulated.
- `cp-sio-peer-bonobo` (default on, needs `cp-sio-xfer`): download replies (E9873) and the 40-byte status replies.
- `cp-camera-posture` (`level` default, `inverted`, `off`): the two acceleration vectors of the status replies, about one g on
  the first axis (E6700061).
- `cp-frc-2mhz` (default on): the CP event-router counters run at 2 MHz; at 1 MHz the CP dropped every status tick.

## Sources audited

- Not complete: CP parser and send code, real CP RAM.

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |
| Firmware download, word-sum and command ack | E9873, 0xA50490/0xA50922 | CP boot | yes | [I]/[A] |
| Status reply: kind echo, count byte, XOR check | 0xA8BFBA, 0xA8C31C, real CP RAM | parser 0x40DA90 | yes | [O] |
| Two-axis-plus position words (bytes 4..9) | 0xA8D576, real CP RAM | stabiliser ready check 0x411A64 | partial | [A] |
| Stabiliser and lens commands in the TX frame | logged, not decoded | - | no | [U] |
| Other status fields | - | parser | no | [U] |

## Code

- hw/arm/sony-a6700-cp.c (cp-sio-peer-bonobo, cp-frc-2mhz).

## Open

- F31-H31
- Command fields of the TX frame and a position model that follows them.

## Records

- R3, E9873
- E6700052, E6700061
