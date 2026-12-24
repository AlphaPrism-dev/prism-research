# A5 SPI0..4 (PL022)

Status: opt-in
Audit: not audited

Index: [INVENTORY.md](../INVENTORY.md), section 1. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: AP (CXD90057).
- Block: SPI0..4 (PL022).
- Base / IRQ (as recorded): `0xF1017000..0xF101B000`, SPI 193..197.
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.
- Links: SPI0 link: every function row of the link is in [L2](L2-spi0-boot-link.md); this file states the AP PL022 side only.

## Status and options

- Status (as recorded): SPI0 is the AP-to-CP boot link: **opt-in** `a6700-spi0` master/slave with a link chardev, created only by `spi0-link`, forwards the SCU `+0xF1C`/`+0xF20` writes; on the ROM path the loader's CP push runs over it (E6700027), and words are applied only at the paused timebase boundaries with `spi0-boundary-apply` (E6700028); SPI1-4 not checked
- Options (`=off` controls; opt-in; names checked against a6700_options.json): `spi0-link` [harness], `spi0-req`/`spi0-ack` [param]; `spi0-boundary-apply` (default on, `=off` on-arrival)

## Sources audited

- None (not audited).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |

## Code

- hw/arm/sony-a6700.c (AP PL022 instances); the link wire is hw/misc/a6700-spi0.c (see L2).

## Open

- the CP MINI Loader's 2ND! poll aborts on the 0xB_ window (F32-H11, E6700029); AP-16

## Records

- E6700003, E6700006, E6700007, E6700027, E6700028
