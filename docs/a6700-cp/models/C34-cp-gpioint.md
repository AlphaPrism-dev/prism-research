# C34 CP FUSB GPIO-interrupt block (GPIOINT, 0xF1030000)

Status: model
Audit: partial

Index: [INVENTORY.md](../INVENTORY.md), section 2. Added 2026-12-16 by E6700037 (plan AB); the index keeps one compact row.

## Identity

- Side: CP (Cetus, AArch32).
- Block: GPIOINT, the FUSB GPIO-interrupt block (GPIO port 19 in the GPL driver, `CXD900XX_GPIO(19)`).
- Base / IRQ (as recorded): `0xF1030000`, one 4 KiB page; INTID not known [U].
- Clocks, resets and nets: [U]; the pins that feed the block are not known.

## Status and options

- Status (as recorded): **model** (`cp-gpioint`, default on; `=off` leaves 0xF1030000 unmapped, as before).
- Options (`=off` controls, default on; names checked against a6700_options.json): `cp-gpioint`

## Sources audited

- Sony GPL `drivers/usb/f_usb/udif_usb_otg_gpioint.c` lines 27-50: register offsets and `CXD900XX_GPIO(19) = 0xF1030000` [O].
- CP dump labels for the block, cp-map contract `docs/a6700-cp/cp-map/contracts/p1-res-scu-peri.md` lines 324-340 [O].
- The CP 2nd loader "Ld Config REG" records of block 1 of `Backup.bin` (E6700037, section 1): the five stores to this block are the only accesses to it seen in the boot path so far [O, call-tree level].

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |
| INV +0x00, SET alias +0x04, CLR alias +0x08; record +0x04 = 0x100 sets bit 8 | GPL; E6700037 | CP 2nd loader "Ld Config REG" | yes | [O] |
| TTS +0x10 (0 edge, 1 level), SET and CLR aliases; record +0x14 = 0x100 | GPL; E6700037 | same | yes | [O] |
| HE +0x20, SET and CLR aliases; record +0x24 = 0x00A3E0D7 | GPL; E6700037 | same | yes | [O] |
| LE +0x30, SET and CLR aliases; record +0x34 = 0x00DAE0D7 | GPL; E6700037 | same | yes | [O] |
| OEMASK +0x50, SET alias +0x54, CLR alias +0x58; record +0x54 = 0x00FBE1D7 | E6700037 | same | partial | [I] the aliases follow the record pattern and the other groups |
| SET and CLR aliases read 0; a read of the base offset returns the stored value; reset 0 | code (a6700 gpio convention) | — | yes | [A] reset value |
| Other offsets: read 0 and ignore writes, with one log line | code | — | partial | [A] |
| Interrupt output: which pins feed it, which INTID it raises | — | — | no | [U] |

## Code

- hw/arm/sony-a6700-cp.c: `cp_gpioint_*` after the CP GPIO model (about line 5585); file-scope state, layout-neutral.

## Open

- Interrupt output: the pins that feed it and the INTID it raises are [U]. No interrupt is modelled; the boot path does not read it so far.
- The AP uses the same IP (the Linux FUSB driver) [I]. An AP mapping is a follow-up, done when the AP reaches it.

## Records

- E6700037
