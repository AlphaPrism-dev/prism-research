# L3 AP to Darwin SIO link

Status: opt-in
Audit: partial

Index: [INVENTORY.md](../INVENTORY.md), section 5. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row. Board-input rows added 2026-12-15 (plan T); the index row stays because Status and Audit did not change.

## Identity

- Side: Shared cross-side contract.
- Sides: AP SIO ch0 (A12, opt-in `darwin-link=<chardev>`); Darwin power IC (X1, separate machine sony-a6700-darwin).
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.
- Carried over the link: the Darwin reply fields that hold the board inputs (reply +0x18 pin bits, +0x30 battery, +0x31 AC adapter) [O]; the values are the board defaults of X1 (plan T.1).

## Status and options

- Status (the contract as a whole): A12 opt-in and X1 model, so **opt-in** for the contract.
- Options: `darwin-link=<chardev>` [harness] (A12 side); `darwin-mfs3-i2c`, `darwin-i2c-0x6b` (X1 side, default on); `board-power-on` (X1 side, default on, `=off` = the values before T.1).

## Sources audited

- Checked items (the audit as a whole is not complete): the reply field offsets +0x18, +0x30, +0x31 as read by the loader (X1 Sources audited).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |
| Reply carries the board pin bits (+0x18) | X1 0xD1F2, reply frame | AP loader psw_off | yes | [O] board defaults (T.1); value 0x4A09 seen in run x-gates (E6700033, E6700034) |
| Reply carries battery and AC adapter ADC bytes (+0x30, +0x31) | X1 ADC 0x5DB2..0x5E22 | AP loader lowbatt | yes | [A] values 0xB00 and 0x000 |

## Code

- hw/misc/a6700-sio.c (AP-Darwin wire); hw/arm/sony-a6700-darwin.c (Darwin end).

## Open

- Function rows of the AP-Darwin SIO link are not audited yet; A12 and X1 link here.
- Delivery on arrival, not deterministic while SIO traffic runs (F32-H14); Darwin underruns on XFER #2..#15 [U] (F32-H9, F32-H15).
- The board values in the reply are [A] until measured (X1 Open).

## Records

- E6700033 (reply inputs and board defaults); E6700034 (run x-gates: 208 Darwin XFERs, 20 TX-underrun lines, on-arrival delivery, no repeat).
- None recorded in the old row otherwise.
