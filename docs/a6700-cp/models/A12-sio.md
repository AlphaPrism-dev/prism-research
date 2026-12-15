# A12 SIO ch0..2

Status: opt-in
Audit: not audited

Index: [INVENTORY.md](../INVENTORY.md), section 1. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: AP (CXD90057).
- Block: SIO ch0..2.
- Base / IRQ (as recorded): `0xF1005000 + 0x1000*n`, INTID 261..263.
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.
- Links: AP-Darwin SIO link rows (owner of the link): [L3](L3-ap-darwin-sio-link.md).

## Status and options

- Status (as recorded): ch0: **opt-in** `a6700-sio` link master to the Darwin machine (X1); the START no longer blocks the process, a host-side 10 s budget stops the VM as `sio-timeout` (fail-closed); ch1/ch2 **missing**
- Options (`=off` controls; opt-in; names checked against a6700_options.json): `darwin-link=<chardev>` [harness]

## Sources audited

- None (not audited).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |

## Code

- hw/arm/sony-a6700.c (AP SIO ch0..2); the link wire is hw/misc/a6700-sio.c (see L3).

## Open

- bit 29 self-clearing [W] vs latch [A]; AP-16; delivery on arrival, so not deterministic while SIO traffic runs (F32-H14); Darwin underruns on XFER #2..#15 [U] (F32-H9, F32-H15)

## Records

- E6700006, E6700011, E6700022, E6700028
