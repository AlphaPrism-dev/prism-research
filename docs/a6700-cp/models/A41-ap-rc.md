# A41 AP rc resize engines

Status: model
Audit: partial

Index: [INVENTORY.md](../INVENTORY.md), section 1. Added 2026-12-24 (E6700065).

## Identity

- Side: AP.
- Units 0xF30A0000, 0xF30B0000, 0xF30C0000, 0xF31A0000, 0xF31B0000, 0xF31C0000 [O]; engine page +0x1000, scaler page +0x2000; INTID 0x22 + unit [I].

## Status and options

- **model**: `aprc`, default on; `=off` leaves the pages to the AP catch-all.

## Sources audited

- av-cam RC driver unit table and handler table (dh-playback notes Parts 9, 10) [O].

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |
| Fill of the write port; scaled resize, format 0, pixels C then Y | run eb-7 (1616x1080 to 640x480, unit 0) | return from playback | yes | [O]; units 1..5 not run |
| Copy jobs, reverse direction, formats 2 and 3 | none | - | no | [U]; GO kept and reported |
| Control page 0xF30x0000, pages 0xF30AC000..0xF30AE000 | av-cam writes | - | no | [U] |

## Code

- hw/arm/sony-a6700.c (`a6700_aprc_*`); scaler shared with the CP in hw/misc/a6700-rcpix.h.

## Open

- No reset handler (E6700066 L3).
- A restore with a job in flight was not run.

## Records

- E6700065, E6700066 (check and review)
