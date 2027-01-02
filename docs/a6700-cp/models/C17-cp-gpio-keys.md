# C17 CP key, eye, dial and touch inputs

Status: model
Audit: not audited

Index: [INVENTORY.md](../INVENTORY.md), section 2. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: CP (Cetus, AArch32).
- Block: CP GPIO key/eye pins (eye sensor, panel open).
- Base / IRQ (as recorded): pins [U].
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.

## Status and options

- Status: **model**, default on: `cp-gpio-pin` (key, lever, hinge and eye pins), `cp-adc-port` (mode dial), `cp-input`
  (rear dial and control wheel counters, front dial ring, touch controller at i2c0 0x20, eye proximity sensor at 0x38).
- Inputs: `cp-dial`, `cp-touch`; the launcher key script and the web panel use them.

## Sources audited

- None (not audited).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |

## Code

- hw/arm/sony-a6700-cp.c (CP machine); function names not recorded in the old row (file level).

## Open

- Selfie touch axis; what a tap on the live view changes with a lens.

## Records

- E9447
- E6700055
