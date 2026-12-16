# AD1 Adam core, INTROM, NPU

Status: model
Audit: not audited

Index: [INVENTORY.md](../INVENTORY.md), section 3. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: Adam (AI unit, behind the CP).
- Block: Adam core (two Cortex-A cores), INTROM, NPU.
- Interface (as recorded): own address space; SRAM 0x0FE00000 (2 MiB [I]); loader entry 0x0FEC0000 on CPU0.
- Clocks, resets and nets: [U] (CRG, GIC and timer bases are phase 2 of plan AI).

## Status and options

- Status (as recorded): **model** from E6700042 (plan AI phase 1, owner decision 2026-12-16, emulators fa6c866): two cortex-a7 cores in their own cpu-cluster, held until the first boot request, which releases CPU0 at 0x0FEC0000 [A]. INTROM is replaced by its CP-visible behaviour (AD2, AD3). Peripherals, DDR and the NPU are not modelled: any access to them stops at the Adam catch-all.
- Options (`=off` controls; opt-in; names checked against a6700_options.json): `adam` (default on; needs cp-ospi-model and -icount; =off restores the storage-only CP); opt-in `adam-stub` (excluded while adam is on)

## Sources audited

- None (not audited).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |

## Code

- hw/arm/sony-a6700-cp.c: cp_adam_cpus_create, cp_adam_real_create, cp_adam_release_work, cp_adam_unmapped (catch-all "adam: UNMAPPED").

## Open

- Phase 2 (census of the loader and app): CRG, DDR controller and PHY, mailbox, GIC and timer bases, HIF, Adam DMA330, SPI, NPU.
- CPU1 release mechanism (phase 2) and the G8 AP file service for adam_app.bin.
- Acceptance run of plan AI: pending (no power-on run was made for it).

## Records

- E9409, E9423, E9428, E6700042
