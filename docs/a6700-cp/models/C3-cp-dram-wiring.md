# C3 CP DRAM (wiring and windows)

Status: model
Audit: not audited

Index: [INVENTORY.md](../INVENTORY.md), section 2. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: CP (Cetus, AArch32).
- Block: CP DRAM.
- Base / IRQ (as recorded): `cp.dram` `[0, 0x10000000)` + `cp.memcfg2..4`; live windows `0xC0000000..0xD3FFFFFF`.
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.
- Links: CP DRAM (`cp.dram`, memcfg windows) is owned by [M2](M2-cp-dram-d9xfn.md); this file keeps the CP-side wiring and windows per row.

## Status and options

- Status (as recorded): **model**, partly: 256 MiB block plus the overrun window, the live windows (CP-02) and `memcfg4` as Device (CP-03)
- Options (`=off` controls; opt-in; names checked against a6700_options.json): `cp-dram-window`, `cp-live-windows`, `cp-memcfg4-device`

## Sources audited

- None (not audited).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |

## Code

- hw/arm/sony-a6700-cp.c (CP machine); function names not recorded in the old row (file level).

## Open

- physical extent above 1 GiB [U]

## Records

- E9358, E6700014, E6700019
