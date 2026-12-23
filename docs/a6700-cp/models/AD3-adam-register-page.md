# AD3 Adam register page and status word

Status: model
Audit: not audited

Index: [INVENTORY.md](../INVENTORY.md), section 3. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: Adam (AI unit, behind the CP).
- Block: Adam register page 0x0101B000..0x0101B07F and the status word 0x0101B004.
- Interface (as recorded): the Adam address space (Adam's own view), and the OSPI direct window `0xD4000000 + adam` from the CP.
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.

## Status and options

- Status (as recorded): **model** from E6700042 (plan AI phase 1). Boot request 0x0101B000 (value 0; the first request releases CPU0), entry 0x0101B010 and the four security words 0x0101B070..7C are checked on the CP write path. The status word is Adam's own: the CP read of 0x0101B004 refuses until Adam's code has written it, because 0 is the G11 success value. E6700049 (plan AO part 1, emulators ceadadf): opcode 0x93 with the ext byte 0x6C is a read request on the Adam window. A 4-byte write whose value is a multiple of 4 between 4 and 0x2000, with address and value inside the readable set, is accepted, logged once and not stored. Anything else on 0x93 refuses by name. Opcode 0x12 keeps today's semantics.
- Options (`=off` controls; opt-in; names checked against a6700_options.json): `adam` (default on); opt-in `adam-stub`, `adam-stub-status=<path>` (declared [A] status script, excluded while adam is on)

## Sources audited

- None (not audited).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |

## Code

- hw/arm/sony-a6700-cp.c: cp_adam_real_reg_write, cp_adam_real_win_read, cp_adam_rp_read and cp_adam_rp_write (Adam view), cp_adam_release_work.

## Open

- The G11/G17 status values are Adam's own computation [U]; the value an Adam app writes is not decoded yet.

## Records

- E9423, E9428, E6700042, E6700049
