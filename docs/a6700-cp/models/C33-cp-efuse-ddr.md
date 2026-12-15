# C33 CP eFuse block and DDR controller/PHY after it

Status: missing
Audit: not audited

Index: [INVENTORY.md](../INVENTORY.md), section 2. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: CP (Cetus, AArch32).
- Block: CP eFuse block and the DDR controller/PHY after it.
- Base / IRQ (as recorded): eFuse `0xF13B8000`; DDR `0xF105E000..0xF1061FFF`.
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.
- Links: DDR PHY 0xF105E000..0xF1061FFF facts are owned by [A19](A19-ddrc-ddr-phy.md); this file states the CP-side instantiation.

## Status and options

- Status (as recorded): **missing** (fail-closed `UNMAPPED read 0xF13B8003`)
- Options (`=off` controls; opt-in; names checked against a6700_options.json): -

## Sources audited

- None (not audited).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |

## Code

- hw/misc/a6700-ddr.c (shared PHY and eFuse contract); CP instantiation hw/arm/sony-a6700-cp.c (cp-ddr-phy, default on, :5227; maps DDRC, PHY and eFuse at :8300-8304).

## Open

- owner decision of E6700003: model eFuse and DDR together, fail-closed
- Stale row (code check 2026-12-15): cp-ddr-phy is default on (sony-a6700-cp.c :5227) and maps the eFuse 0xF13B8000..0xF13B8013 and the PHY at :8300-8304, so the "missing, fail-closed UNMAPPED read 0xF13B8003" text describes the =off state. Status left unchanged by this migration; owner decision.

## Records

- E6700003
