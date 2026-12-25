# AD2 Adam boot GPIOs P8.4 / P9.7 / P9.4

Status: model
Audit: not audited

Index: [INVENTORY.md](../INVENTORY.md), section 3. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: Adam (AI unit, behind the CP).
- Block: Adam boot GPIOs P8.4 / P9.7 / P9.4.
- Interface (as recorded): CP GPIO (P8.4 out, P9.7 in, P9.4 in).
- Clocks, resets and nets: Adam-side pins are [U]; the CP side is the GPIO block at 0xF101D000.

## Status and options

- Status (as recorded): **model** from E6700042 (plan AI phase 1): P8.4 rising starts the boot; P9.7 (BOOT_RDY) rises after 1 ms [A]; P9.4 (BOOT_ERR) reads 1 from reset (no error, [O] the CP requires 1). Timing is [A]; the Adam-side pin map is [U].
- Options (`=off` controls; opt-in; names checked against a6700_options.json): `adam` (default on, drives these pins); opt-in `adam-stub` (same pins, excluded while adam is on)

## Sources audited

- None (not audited).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |

## Code

- hw/arm/sony-a6700-cp.c: cp_adam_boot_req, cp_adam_rdy_cb (shared with adam-stub), reset-high list in the GPIO wiring.

## Open

- Adam-side pins and the third pin pair [U]; BOOT_RDY timing [A].

## Records

- E9398, E9423, E9428, E6700042
