# X1 Darwin power IC, Cortex-M3

Status: model
Audit: partial

Index: [INVENTORY.md](../INVENTORY.md), section 4. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row. Board inputs added 2026-12-15 (plan T); the index row stays because Status and Audit did not change.

## Identity

- Side: Aux MCU or module.
- Block: Darwin power IC, Cortex-M3.
- Identity (as recorded): `MB9AF004BGL` [W, high].
- Bus and side (as recorded): AP SIO ch0.
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.
- Links: Darwin SIO link rows: [L3](L3-ap-darwin-sio-link.md).
- Board inputs (plan T.1, machine defaults with `board-power-on=on`; the launcher passes none). Pin levels are the
  backup-derived state of the last real boot (backup 0x510014 = 0xFFFFB5F6, so reply +0x18 = 0x4A09 [O]).

| Input | Level | Meaning | Label |
| --- | --- | --- | --- |
| P2A | 0 | power switch, ON = 0 | level [O], meaning [I] (loader psw predicate, real value) |
| P63 | 1 | AC adapter present = 0, 1 = none ("PWR ACV" path, ext-int 19 handler 0x135C0) | level [O], meaning [I] |
| P0D | 1 | enables the power-source wait 0x941A | level [O], meaning [I] |
| P5B | 1 | AP XPWR_OFF line, high | level [O], meaning [I] (E6700011) |
| P2B 1, P30 1, P33 0, P32 1, P3F 1, P3D 1, P3E 0, P62 1, P59 1, P5D 0 | as listed | keys, doors, dial [U] | level [O], meaning [U] |

- ADC inputs (Darwin ADC units 0 and 1): unit 0 ch 0 = battery, ch 1 = AC adapter voltage [O]; byte = raw12 >> 4
  (x 1316/1470 when config 0x2000000A == 1; 0 here [O]). Values (12-bit): ch 0 0xB00 [A] (owner assumption
  2026-12-15), ch 1 0x000 [A] (no adapter, consistent with P63 = 1), unit 0 ch 2 and ch 3 0x800 [A], unit 1 ch 4
  (power-switch ladder) 0xE00 [A] (E6700011). Ladder 0x3AC50 (unit 1 ch 4): >= 0xCF8 pos 0, 0x8F8..0xCF7 pos 2,
  0x718..0x8F7 pos 1, else pos 3; USB/charger related [I].
- Darwin power-source wait 0x941A: battery byte > 0x79 gives "PWR BATT" [O]; divider and reference [U].

## Status and options

- Status (as recorded): **model**: separate machine `sony-a6700-darwin` running the unmodified `darwin_core.bin`, linked by `darwin-link` (opt-in); MFS3 I2C master `darwin-mfs3-i2c` (model) with the 0x6B stand-in `darwin-i2c-0x6b` [A] (default on, ACKs writes); the MFS5 slave answers by its enable state; the power word `0x200026D4` gates AP and CP power-up (Seton, [A]) (E6700023).
- Options (plan U.1/U.2): `sio-boundary-apply` [model], default on, needs `darwin-link` and timebase-quantum-ns (must match the AP); `sio-vclock-offset-ns` [harness], set by the launcher while paused. Darwin's stop is cut to the AP's cut (250 us after each stamped XFER).
- Options (plan T.1): `board-power-on` [model], default on; `=off` restores the values before T.1 (P5B high, battery 0x800, ladder 0xE00, no other pin set). `darwin-adc` and `darwin-pins` [param] override per channel and per pin on top of the board inputs (an override of one input keeps the others).

## Sources audited

Checked items (the audit as a whole is not complete):

- `darwin_core.bin` reply builder 0xD1F2: 13-entry table 0x37EA4 of {mask, input id}; each input is read through 0xD5C4 -> 0x13E88 -> pin table 0x39240 -> bit-band read 0x536E; a mask is ORed when the pin reads 0 (active low), id 14 inverted; bit 4 skipped when config 0x2000004D != 0 [O].
- Reply bits of the real camera: 0x4A09 <=> P2A 0, P2B 1, P30 1, P33 0, P32 1, P3F 1, P3D 1, P3E 0, P62 1, P0D 1, P63 1, P59 1, P5D 0 [O].
- Loader (AP eMMC image, not Darwin code): lowbatt at 0xFE060C28..0xFE060C60 uses reply +0x30 (Batt) and +0x31 (ACV) = 0x80 in the old run, threshold 0x9D, lowbatt = Batt < th AND ACV < th [O]; psw_off at 0xFE05186C reads reply +0x18 bit 0 through backup 0x510014 [O]; boot mode 7 (power off) chosen when lowbatt or psw_off [O].
- ADC conversions of unit 0 ch 0..3 and unit 1 ch 4 before the first exchange: 0x5DB2..0x5E22 [O]; ADC IRQ handlers 0x5E61 / 0x5ECD (NVIC 25 + unit) [O].
- EXTI driver: configure 0x6684 (ENIR bit cleared, ELVR/ELVR1 2-bit field written, EICL written, ENIR bit set), disable 0x66F4, clear EICL 0x6712, dispatch 0x671E (ENIR AND EIRR, handler table 0x37890, EICL clear) [O]. EXTI base 0x40030000; registers used: +0x00 ENIR, +0x04 EIRR, +0x08 EICL, +0x0C ELVR (ch 0..15), +0x10 ELVR1 (ch 16..31) [O usage; the FM3 names [W]].
- NVIC mapping of the EXTI groups (handler stubs 0x675E..0x67AA; the table entries that match the comment-numbered IRQs 14 and 25, see Open): IRQ 4..8 -> ext-int 1..5 (one channel each); IRQ 12 -> ext-int 0, 6, 7; IRQ 13 -> ext-int 8..15; IRQ 11 -> ext-int 16..23; IRQ 41 -> ext-int 24..31 [O].
- Ext-int channels configured by immediate call sites: 0, 3, 5, 9, 17, 23, 30, 31 [O]; channel 6 (P2A) is configured through a table, not an immediate [O].
- EPFR06 (bit-band 0x4266C300): function 0x5668 writes EPFR06 bits 1:0 from its argument. Its one call site is inside 0x594A, which passes 3 and then configures ext-int 0 with mode 2 [O]; the callers of 0x594A were not found [U]. The routing of pins to ext-int channels through EPFR is not decoded [U].

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |
| Input pins of the reply +0x18 (13 inputs, 0xD1F2) | darwin 0xD1F2, table 0x37EA4, pin read 0x536E | loader psw_off, power-source wait | yes | [O] levels, [I]/[U] meanings; reply 0x4A09 seen in run x-gates (E6700033 section 3, E6700034) |
| Battery ADC, unit 0 ch 0 (reply +0x30) | ADC 0x5DB2..0x5E22 | loader lowbatt, power-source wait 0x941A | yes | [A] value 0xB00 |
| AC adapter ADC, unit 0 ch 1 (reply +0x31) | ADC 0x5DB2..0x5E22 | loader lowbatt | yes | [A] value 0x000 |
| ADC units 0/1 scan, comparator (NVIC 25/26) | 0x5E61 / 0x5ECD | power-switch ladder | yes | [O] (E6700011, existing) |
| EXTI 0x40030000 register model (ENIR, EIRR, EICL, ELVR, ELVR1) | driver 0x6684..0x67AA | ext-int 0..31 | no | [O] usage, [W] layout; T.2 not built |
| Pin -> ext-int routing through EPFR and PFR | 0x5668, 0x53BA, EPFR06 | ext-int 6 (P2A), 17, 19, 9, 25 | no | [U] decode open (blocks T.2) |
| Deep standby (DSRAMR retention, WIER/WILVR wake, reset type 3) | E6700011 (storage only) | after power-off | no | [O] storage only; next plan (T.3) |
| Debounce timing of P2A | none | P2A ext-int | no | [U] |
| MFS5 CSIO slave: 128-byte RX and TX FIFOs, ORE (SSR bit 3) on RX overflow, TX underrun shifts 0xFF, RX and TX IRQs 21/22 from RDRF and TDRE, SMR 0x41 / SCR 0x5B arming by SioStart 0xBA04 | [O] darwin.lst (SioStart 0xBA04 -> 0xB658, RX ISR 0xBB46, TX ISR 0xBBF2, completion 0xBAD4); [I] FM3 MFS CSIO registers | AP SIO XFER (L3) | yes | [O] protocol, [I] register semantics, [A] TX underrun 0xFF; the answer and the delivery use the slave-enable FIFO rules |
| MFS5 XFER answered from the paused TX FIFO and applied at the stamp (`sio-boundary-apply`, plan U.1) | sony-a6700-darwin.c dw_sio_receive, dw_sio_apply | AP START | yes | [I] FIFO unchanged between boundary and stamp, enforced by the stale-answer compare; default on, =off (dw_serve_xfer) answers and applies at arrival |
| CSIO chip-select error (+0x20 bit 11) and the +0x20 / +0x24 control words | darwin.lst [I] FM3 CSIO layout | not read on the DwnCom path | no | [U] meaning; plain storage; the AP's XCS (P4.2) never reaches the slave, so the bit is not driven (plan U.3.2) |
| XCS chip select: AP P4.2 edges to Darwin pin SCS5 | AP side only (A12, Backup map A [O]) | not seen by Darwin | no | [U] the Darwin pin is not decoded; no LINE frames are added (plan U.3.2) |

## Code

- hw/arm/sony-a6700-darwin.c (Darwin machine; board block `dw_board_pins` / `dw_board_adc`, option `board-power-on`).

## Open

- Battery 0xB00 [A] and adapter 0x000 [A] until a real value exists (owner assumption 2026-12-15; measure on the camera).
- Pin meanings other than P2A, P63, P0D and P5B are [U] (keys, doors, dial, P2B, P30, P33, P32, P3F, P3D, P3E, P62, P59, P5D).
- ADC divider and reference voltage [U].
- EXTI: register model and pin routing not built. The routing through EPFR/PFR and the EPFR bit that selects each INT pin are not decoded; the firmware's pin table 0x39240 is only its own view [U].
- Vector base: the comment-numbered IRQs (DTIM 14, ADC 25) and the EXTI stubs match a handler table at 0x42FC (IRQ n at 0x433C + 4n). The model starts VTOR = 0x4200 (IRQ n at 0x4240 + 4n), where IRQ 14 and IRQ 25 read 0x7227 [U]. Check with an observer-free run before any NVIC claim.
- Deep standby, wake and reset type 3 not modelled (T.3).
- the supply-enable signal the Seton gate stands for [U] (F32-H8); the 0x6B device identity [U]; TX underruns on XFER #2..#15 on the ROM path [U] (F32-H9, F32-H15); the SIO exchange is stamped and applied at the stamp with `sio-boundary-apply` on (plan U.1), its determinism and the overrun and underrun counts are for the acceptance run (gates-u3-dw.txt, coordinator).
- XFER #1 (InitCom) held unconsumed in the RX FIFO for about 2.1M Darwin instructions (broken run): cause [U] (plan U.3.3).

## Records

- R3, E6700011, E6700022, E6700023, E6700028, E6700032 (lowbatt and psw_off inputs), E6700033 (reply inputs, board defaults, EXTI facts), E6700034 (run x-gates)
- plan T (2026-12-15): board inputs as machine defaults; EXTI and routing not built (see Open).
- plan U (2026-12-15): stamped SIO slave (answer from the paused TX FIFO, apply at the stamp, stale-answer stop), `sio-vclock-offset-ns`; XCS and the U.3.1 transfer-time check (not evidenced) recorded in the Function coverage rows of A12 and here.
