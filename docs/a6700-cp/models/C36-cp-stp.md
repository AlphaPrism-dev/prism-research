# C36 CP STP block (PBL STP engine, 7 units)

Status: model
Audit: partial

Index: [INVENTORY.md](../INVENTORY.md), section 2. Added 2026-12-16 by E6700045 (plan AJ); the index keeps one compact row.

## Identity

- Side: CP (Cetus, AArch32).
- Units: seven windows, `0xF4030000 + n*0x100000` for n = 0..6 (`F4030000`, `F4130000`, `F4230000`, `F4330000`, `F4430000`, `F4530000`, `F4630000`), each 0x2000 bytes. Base table at VA `0x0119E5A0` in `cpapp-b.bin` [O].
- Driver: the PBL "STP" engine (`[STP_ERROR]`, `[STP_BOOT]: boot_init_stp` at 0x53C6EC, `pbl_stp_start/stop`, `acl_stp_*` HAL at 0xB8D6xx..0xB8DB30). The exact function of the engine (face, AF or statistics) is [U].
- Boot path: the ctor `0xB8EEDC` (tail of `boot_init_stp`) drives **unit 4 only** (hard-coded `movs r0,#4`, F4430000) [O]. Units 0..3 and 5..6 are reached through runtime paths only (`pbl_stp_start` masks) [I].
- Interrupts: INTIDs `0x86..0x89` are enabled at boot (ctor tail) and disabled in the reset path [O]. GIC input mapping (INTID - 32) [I]. No boot-path wait on them is known [I].

## Status and options

- Status (as recorded): **model** (`cp-stp`, default on; `=off` leaves the seven windows unmapped, fail-closed).
- Options (`=off` control, default on; names checked against a6700_options.json): `cp-stp`.
- Layout: a file-scope static (`cp_stp`), the seven windows created in the machine init, and the `+0x1000` seed on each window; no struct field, no qdev property beyond the bool, no VMSTATE change (`a6700-layout-src check-source`: layout-neutral).

## Sources audited

- `cpapp-b.bin` (VA = file offset + 0x108000): base table at 0x0119E5A0, the accessors 0xB8D6xx..0xB8DB30, the boot ctor 0xB8EEDC and its call sites (0xB8EEA6, 0xB8ECE2, 0xB8EF14), the boot-init list 0x66D87E (boot_init_stp is its last entry, 0x66DD5E) [O].
- Run log `artifacts/a6700-runs/ai2-look/cp.log` lines 978-1048 and the default run `ai2-acc` stop `UNMAPPED write 0xf4431028 val=0xffff00ef pc=0x00b8d966` [O].
- Static decode record E6700045 section 2 [O]; the register contract below is from the driver accessors [I].

## Register contract

Offsets are relative to each unit base.

| Offset | Access (accessor) | Meaning [I] | Boot path? | Model |
| --- | --- | --- | --- | --- |
| +0x00 .. +0x0C | W 0xB or 0x3000B (0xB8D6D2, 0xB8D6EA); R +0x08 discarded (0xB8D70C) | control word pairs | yes (unit 4) | storage |
| +0x10, +0x14, +0x18, +0x20 | RMW bit setters/clearers (0xB8D722..0xB8D7FE) | enable bits | yes (unit 4) | storage, reset 0 |
| +0x24, +0x28, +0x2C | W window/size parameters (0xB8D802..0xB8D82A) | parameters | no | storage |
| +0x40 | W mode, RMW bits (0xB8D83E..0xB8D896) | mode | no | storage |
| +0x80 .. +0x90 | W per-ip geometry (0xB8D8A8..0xB8D900) | geometry | no | storage |
| +0x1000 | R, compared == 1, up to 5 tries, else `[STP_ERROR] ... status != ACL_STP_REG_READY` (0x53B888) | READY | runtime only | storage, reset 1 [I] |
| +0x1028 | W 0xFFFF00EF (0xB8D950, unit 4 on boot, the first stop), W 0xFF10 (0xB8D92C); R in the ISR (0x53DCD8) | interrupt factor | yes (write) | storage [I] |
| +0x102C | W 0xFF10 (0xB8D976), W composed mask (0xB8D99A) | ack/enable | no | storage [I, W1C vs enable undecided] |
| +0x1400 .. +0x141C | W job parameters (0xB8DA32..0xB8DABE, 8 words) | per-job parameters | no | storage |
| +0x1400, +0x1404 | R bit 0 poll, max 5 reads (0xB8DAD2, 0xB8DAFA) | exec/busy | no | storage [U sense] |

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |
| Unit 4 boot-path writes and RMW (ctor 0xB8EEDC) | run ai2-acc stop; static decode E6700045 §2 | boot_init_stp | yes | [O] storage |
| READY poll +0x1000 == 1 (0x53B888) | driver accessor | pbl_stp_start/stop (runtime) | yes | [I] seed 1, held after reset |
| Interrupt factor +0x1028 and ack/enable +0x102C | driver accessors, ISR 0x53DCD8 | ISR (runtime) | partial | [I] storage; no IRQ source |
| Bit-0 polls +0x1400/+0x1404 | accessors 0xB8DAD2, 0xB8DAFA | STP job (runtime) | no | [U] storage, not a wait model |
| STP interrupts (INTIDs 0x86..0x89) | enables at boot, no source | ISR | no | [U] no source modelled |
| Engine function (face, AF, statistics) | strings only | — | no | [U] |

## Code

- hw/arm/sony-a6700-cp.c: the constants `CP_STP_*` and the file-scope `cp_stp` with its comment block (after `cp_camcore_pages`), the seven-window loop in `sony_a6700_cp_init_body` (after the camcore loop), the property (`cp_get_cp_stp`/`cp_set_cp_stp` and the `cp-stp` registration) in the class init.

## Not modelled

- STP interrupts and any IRQ source: no boot-path wait is known [I].
- The +0x1400/+0x1404 bit 0 polls: plain storage, no job completes [U].
- The +0x102C W1C semantics and the function of the engine [U].
- The +0x8000 pages: not mapped (none is used).

## Open

- Acceptance: pending (one default power-on, E6700045 section 7). The next stop after the STP ctor is the test of the boot path beyond 0xB8EEDC.
- Which runtime callers (0x4DB220, 0x4DB380) start a capture mode that uses units 0..3, 5, 6 [U].
- Whether the ISR installer (0xB8EC78, via 0x559CB0) runs on the boot path; harmless without an IRQ source [U].

## Records

- E6700045
