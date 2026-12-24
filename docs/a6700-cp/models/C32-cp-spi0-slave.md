# C32 CP SPI0 (PL022) slave and GPIO REQ/ACK

Status: opt-in
Audit: not audited

Index: [INVENTORY.md](../INVENTORY.md), section 2. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: CP (Cetus, AArch32).
- Block: CP SPI0 (PL022) slave + GPIO REQ/ACK.
- Base / IRQ (as recorded): `0xF1017000`; REQ P17.8, ACK P18.1.
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.
- Links: SPI0 link rows: [L2](L2-spi0-boot-link.md).

## Status and options

- Status (as recorded): **opt-in** (boot-mode alternative; host harness `a6700_spi0_link` plays the AP master)
- Options (`=off` controls; opt-in; names checked against a6700_options.json): opt-in `cp-spi0-slave` (needs `cp-loader-exec`), `cp-spi0-link`, `cp-spi0-req`, `cp-spi0-ack`

## Sources audited

- None (not audited).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |

## Code

- hw/arm/sony-a6700-cp.c (CP machine); function names not recorded in the old row (file level).

## Open

- the MINI Loader runs after the AP push (E6700027, E6700028); it aborts on the 2ND! poll at `0xB_FE0B0000` (E6700029, F32-H11); the `SPI 1st` payload [U]

## Records

- E6700003, E6700006, E6700007, E6700027, E6700028, E6700029
