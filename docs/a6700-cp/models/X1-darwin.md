# X1 Darwin power IC, Cortex-M3

Status: model
Audit: partial

Index: [INVENTORY.md](../INVENTORY.md), section 4. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row. Board inputs added 2026-12-15 (plan T); the index row stays because Status and Audit did not change. The MFS5 CSIO rules, the EXTI register model with its pin routing, and the IRQ batch block were added 2026-12-15 (plan X, emulators commit b13922f); the index row stays because Status and Audit did not change. Plan Z (2026-12-16, E6700036) adds the generic MFS core for all eight channels, the I2C bus and its devices, and the MFS2 wire: [X6](X6-darwin-mfs.md) to [X13](X13-mfs2-peer.md); the index row stays because Status and Audit did not change.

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

- Status (as recorded): **model**: separate machine `sony-a6700-darwin` running the unmodified `darwin_core.bin`, linked by `darwin-link` (opt-in); MFS3 I2C master `darwin-mfs3-i2c` (model) with its devices (plan Z, [X7](X7-darwin-i2c-bus.md) to [X12](X12-pwrmon.md)); the MFS5 slave answers by its enable state; the power word `0x200026D4` gates AP and CP power-up (Seton, [A]) (E6700023).
- Options (plan U.1/U.2): `sio-boundary-apply` [model], default on, needs `darwin-link` and timebase-quantum-ns (must match the AP); `sio-vclock-offset-ns` [harness], set by the launcher while paused. Darwin's stop is cut to the AP's cut (250 us after each stamped XFER).
- Options (plan T.1): `board-power-on` [model], default on; `=off` restores the values before T.1 (P5B high, battery 0x800, ladder 0xE00, no other pin set). `darwin-adc` and `darwin-pins` [param] override per channel and per pin on top of the board inputs (an override of one input keeps the others).
- Options (plan X.1/X.2): `darwin-mfs-fm3` [model], default on; `=off` is the pre-X.1 slave (ORE is cleared by SCR bit 2, UPCL and REC do nothing, the ORE lock of run uv-gates). `darwin-exti-fm3` [model], default on; `=off` stores the EXTI and IRQ batch registers only (pre-X.2). `board-pin` [harness] sets a pad level at run time (`board-pin=P2A=1`, values `P<port><pin>=<0|1>` separated by `/`).
- Options (plan Z, 2026-12-16): `darwin-mfs-fm3` now covers all eight channels ([X6](X6-darwin-mfs.md)); its `=off` gives the pre-Z.1 behaviour for every channel (plan R4), which supersedes the pre-X.1 wording above for the generic core. The I2C devices and the MFS2 wire have their own options in [X7](X7-darwin-i2c-bus.md) to [X13](X13-mfs2-peer.md): `darwin-mfs3-i2c`, `darwin-i2c-0x6b`, `darwin-pmbus-rails`, `darwin-pmbus-nvm`, `darwin-pmic`, `darwin-pmic-addr`, `darwin-pd-ccg`, `darwin-pwrmon`, `darwin-pwrmon-shunt-uv`, `darwin-mfs2-wire`, `darwin-mfs2-wiring` and `darwin-mfs2-pull`.
- Options (E6700052, E6700058): `nvic-level-yield` [model], `darwin-shutter` and `darwin-ocu` [model] (shutter pins and
  output-compare timer), all default on with `=off`. Darwin P3E is the SD card detect.
- Options (E6700064): `darwin-mcu-rev` [param, assumption] and `darwin-shutter` [model], default on, `=off`.
  `darwin-mcu-rev`: the byte at 0x4002F000 gives revision 2 [A] (revision = (value & 3) + 1; `=off` reads 0).
  `darwin-shutter`: release by P4C; blade sensor rest 0x400, then 0xC00, 0x400, 0xC00 with one INT00_2 pulse each, 1 ms
  apart [A]; cam motor on P40 (P41 low) with switches P25 (INT01), P26 (INT02), P60 (INT16): turn 60 ms, coast 3 ms
  [A]; busy P65 20 ms after P66, high 100 ms [A]. DMAC channels 4..7 interrupt lines (input capture on channel 6).
- Options (plan AQ, E6700050): `base-timer` [model], default on; `=off` is the stored block (pre-AQ). The Base Timer block at 0x40025000 has 14 channels with reload-timer, PPG and PWM modes (table 0x394D4), NVIC lines 28..31, 39, 40 and 46 and the IRQ031MON batch word at +0x90. Refused by name: start with FMD 0 or 4..7, T32, EGS and RTGEN, undefined CKS, IO select other than 0, PCSR or PDUT written while counting, TMR write, and accesses across registers. Source: commit `751acce`; the test is `tests/test_a6700_darwin_bt.py` (emulators checkout).

## Sources audited

Checked items (the audit as a whole is not complete):

- `darwin_core.bin` reply builder 0xD1F2: 13-entry table 0x37EA4 of {mask, input id}; each input is read through 0xD5C4 -> 0x13E88 -> pin table 0x39240 -> bit-band read 0x536E; a mask is ORed when the pin reads 0 (active low), id 14 inverted; bit 4 skipped when config 0x2000004D != 0 [O].
- Reply bits of the real camera: 0x4A09 <=> P2A 0, P2B 1, P30 1, P33 0, P32 1, P3F 1, P3D 1, P3E 0, P62 1, P0D 1, P63 1, P59 1, P5D 0 [O].
- Loader (AP eMMC image, not Darwin code): lowbatt at 0xFE060C28..0xFE060C60 uses reply +0x30 (Batt) and +0x31 (ACV) = 0x80 in the old run, threshold 0x9D, lowbatt = Batt < th AND ACV < th [O]; psw_off at 0xFE05186C reads reply +0x18 bit 0 through backup 0x510014 [O]; boot mode 7 (power off) chosen when lowbatt or psw_off [O].
- ADC conversions of unit 0 ch 0..3 and unit 1 ch 4 before the first exchange: 0x5DB2..0x5E22 [O]; ADC IRQ handlers 0x5E61 / 0x5ECD (NVIC 25 + unit) [O].
- EXTI driver (plan X, darwin.lst): configure 0x6684 (ENIR bit cleared, ELVR/ELVR1 2-bit field written, poll until read back, EICL written 0, ENIR bit set), disable 0x66F4, clear EICL 0x6712, dispatch 0x671E (ENIR AND EIRR under a channel mask, handler table 0x37890 indexed by channel, EICL cleared after each handler) [O]. Base 0x40030000; registers used: +0x00 ENIR, +0x04 EIRR, +0x08 EICL, +0x0C ELVR (INT00..15), +0x10 ELVR1 (INT16..31) [O usage; names and layout [W] MP §4.1-4.5 p.427-431 (PDF)].
- ADC scan as a device (emulators 04de47d): a scan conversion takes 2 us [A], SSTR restarts a running scan, and the DMA request needs ADCR.SCIE [public FM4 analog macro manual 3.6, the same ADC]. The unit 1 blade scan (0x616E/0x15ADA) sets DRQSEL but not SCIE, so it moves nothing; whether the real part fills 0x20002946 is [U].
- Blade sensor, unit 1 ch 8 (emulators 638b600, `darwin-shutter`): reads closed from the P1A fall after EXP_READY until the drive P66 changes [I], value [A]. The check 0x2AA8C passes with it. The three curtain events: at revision 2 [A] they come from INT00_2 pulses captured by DMA, modelled with the cam motor (E6700064).
- EXTI handler dispatch (plan X, [O]): the image's vector table is flash at 0x4200 and every entry is 0x7227; 0x7226 reads ICSR VECTACTIVE and calls the handler at word 0x4300 + 4 x (vector - 1), so IRQ n has its word at 0x433C + 4n. The stubs installed there: IRQ 4 -> channel 1, IRQ 5 -> 2, IRQ 6 -> 3, IRQ 7 -> 4, IRQ 8 -> 5, IRQ 11 -> channels 16..23, IRQ 12 -> channels 0, 6, 7, IRQ 13 -> channels 8..15, IRQ 41 -> channels 24..31 [O]; IRQ 14 = dual timer handler 0x1AE97 [O]; IRQ 25 = ADC unit 0 handler 0x5E61 [O].
- EXTI pin table 0x39240 (plan X, [O]): 17 entries of 8 bytes: pointer, pin code at +4, EXTI channel at +6. The pin code is the PDIR bit-band offset 0x80 x port + 4 x pin (the bit-band read 0x536E uses base 0x42666000 [O]). Decoded: P2A ch 6, P2B ch 7, P30 ch 8, P32 ch 10, P33 ch 11, P3D ch 13, P3E ch 14, P3F ch 15, P62 ch 18, P63 ch 19, P67 ch 23 (two entries), P59 ch 24, P5A ch 25, P5B ch 26, P5D ch 28, P0D ch 31 [O].
- EPFR06 / EPFR15 (plan X, [O]), from the bit-band aliases (EPFR06 base 0x4266C300, EPFR15 base 0x4266C780; bit-band address = 0x42000000 + 32 x (register - 0x40000000) + 4 x bit): (a) the reset routine 0x5BF8 stores 0 to EPFR06 / EPFR15 (0x5C06, 0x5C12); (b) the writer 0x5668 sets EINT00S from its argument (bits 1:0); its callers pass 0 (0x15932) and 3 (0x594A, which then configures channel 0 with mode 2 at 0x6684) [O]; (c) an EPFR setup list at 0x369DC of 22 entries (12 bytes: pin code at +0, EXTI channel at +4, EINTnS bit-band address at +8) covers channels 1..19, 24, 28 and 31 and is walked by the routine at 0x5484 / 0x5558; each entry writes (halfword at +6) + 1 = 1, so EINTnS = 01 (INTnn_0) for those channels [O]. The reply pin table 0x39240 adds channels 23, 25 and 26 (P67, P5A, P5B) [O]. Channels 0, 20, 21, 22, 27, 29 and 30 have no firmware pin; EINT00S = 3 (INT00_2) is not a firmware pin [U].
- IRQ batch block 0x40031000 (plan X, [O]): the firmware writes only DRQSEL (+0x00, value 0, 0x64B2) and reads IRQ14MON (+0x4C), IRQ31MON (+0x90), IRQ32MON (+0x94) and IRQ33MON (+0x98). It never writes IRQCMODE (+0x0C) or RCINTSEL0/1 (+0x210 / +0x214) [O].
- MFS5 channel configuration (plan X, [O]): SioOpen 0xB404 writes the channel record (0x39628 table family) into the MFS block; the value SCR 0x80 (UPCL) then 0x5B and FBYTE2 0x80 are the harness observations of plan U [O harness].
- CM [W] (Communication Macro Part, Doc. 002-04843 Rev. *C; PDF page = printed + 2): SCR bits (UPCL 15, MS 14, SPI 13, RIE 12, TIE 11, TBIE 10, RXE 9, TXE 8) p.113-116 (PDF 115-116); UPCL resets the CSIO state, all interrupt factors and BGR reload p.113 (PDF 115); SSR (REC 15, ORE 11, RDRF 10, TDRE 9, TBI 8; reset TDRE = TBI = 1) p.119-120 (PDF 121-122); ORE timing p.81 (Fig 2-2) and p.83 (Fig 2-4, FIFO full) (PDF 83, 85); RDRF with FRIIE idle detection (8 baud clocks, reset by an RDR read) p.120 (PDF 122); TDRE/TBI and the FIFO interrupt p.84-85 (PDF 86-87); ESCR L2:L0 = 000 is the 8-bit length p.122 (PDF 124); FCR1 FRIIE, FDRQ, FTIE, FSEL p.127-128 (PDF 128-129); FCR0 FLST, FLD, FSET, FCL2, FCL1, FE2, FE1 p.128 (PDF 130); FIFO sizes and FBYTE p.128-132 (PDF 130-134).
- MP [W] (Main Part, Doc. 002-05586 Rev. *C; PDF = printed + 2): EXTI chapter 8, register map p.427-433 (PDF 428-435): ENIR (reset 0), EIRR (read only), EICL (reset 0xFFFFFFFF, write 0 clears, reads 1), ELVR / ELVR1 (LB:LA at 2n+1:2n, 00 L level, 01 H level, 10 rising, 11 falling), NMIRR, NMICL; level factors held while the level is active, cleared by EICL and set again while it holds (p.420-422, PDF 422-424). EPFR06 / EPFR15 EINTnS (p.539-542, PDF 541-544): 00 and 01 INTnn_0, 10 INTnn_1, 11 INTnn_2. IRQCMODE (p.382, PDF 384) and RCINTSEL0/1 (p.383-386, PDF 385-388) with the Table 1-2 vector layout (chapter 7-1, p.271-273, PDF 273-275): IRQCMODE 0 puts EXTI 00..07 on IRQ 4 and 08..31 on IRQ 5; IRQCMODE 1 puts them on IRQ 12 and IRQ 13; the MFS5 RX/TX IRQs 21/22 and the dual timer IRQ 14 exist in IRQCMODE 1 only. Batch registers (p.711-716, PDF 712-717): IRQ04MON +0x24, IRQ05MON +0x28, IRQ12MON +0x44, IRQ13MON +0x48, IRQ14MON +0x4C.
- DS [W] (MB9A100A data sheet DS706-00022-1v0-E, closest public part; not the MB9AF004 which is not public): the INTnn_0/_1/_2 alternatives per pin [W]. For the MB9A100A pin P63 the data sheet lists INT03_0; the Darwin firmware table puts P63 on channel 19. The two parts differ, so the data sheet is not used for the Darwin pin map [U].

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |
| Input pins of the reply +0x18 (13 inputs, 0xD1F2) | darwin 0xD1F2, table 0x37EA4, pin read 0x536E | loader psw_off, power-source wait | yes | [O] levels, [I]/[U] meanings; reply 0x4A09 seen in run x-gates (E6700033 section 3, E6700034) |
| Battery ADC, unit 0 ch 0 (reply +0x30) | ADC 0x5DB2..0x5E22 | loader lowbatt, power-source wait 0x941A | yes | [A] value 0xB00 |
| AC adapter ADC, unit 0 ch 1 (reply +0x31) | ADC 0x5DB2..0x5E22 | loader lowbatt | yes | [A] value 0x000 |
| ADC units 0/1 scan, comparator (NVIC 25/26) | 0x5E61 / 0x5ECD | power-switch ladder | yes | [O] (E6700011, existing) |
| EXTI 0x40030000 register rules (ENIR, EIRR latch, EICL, ELVR / ELVR1 levels and edges, level re-latch) | MP §4.1-4.5 p.427-431 [W]; driver 0x6684..0x671E [O] | ext-int 0..31 | yes | [W] register rules, [O] use; NMIRR/NMICL not modelled (NMI pin [U]) |
| EXTI routing INTxx from EPFR06 / EPFR15 EINTnS (pad to channel) | MP p.539-542 [W]; EPFR setup list 0x369DC, reply table 0x39240, writer 0x5668 [O] | ext-int 0..31 | partial | [W] rule; [O] INTnn_0 pins of 25 channels (1..19, 23, 24, 25, 26, 28, 31; the list and the reply table); channels 0, 20, 21, 22, 27, 29, 30 have no firmware pin [U]; channel 0 is set to INT00_2 at 0x594A [O]; INTnn_1 / _2 (EINTnS 10 / 11) unknown [U]; an unknown selection logs once and sees no input |
| Pad levels for EXTI (board inputs and board-pin) | darwin-pins, board-power-on (plan T.1), board-pin (plan X.2.3) | P2A and the other table pins | yes | [A] pull-up baseline as PDIR; ADE not applied (the firmware writes ADE = 0 only, 0x5BFC [O]) [U] for pins with ADE set |
| EXTI NVIC lines by IRQCMODE (IRQ 4/5 at IRQCMODE 0, IRQ 12/13 at IRQCMODE 1) | MP Table 1-2 p.271-273 [W]; firmware stubs [O] | EXTI to NVIC | partial | [W] layout; the firmware's own stub map (IRQ 4..8, 11, 12, 13, 41) matches neither layout for IRQ 4..8, 11 and 41; see Open |
| IRQ batch block 0x40031000: IRQCMODE (+0x0C), RCINTSEL0/1 (+0x210 / +0x214), IRQ04/05/12/13MON, IRQ14MON | MP p.382-386, p.711-716 [W]; reads at 0x1ABD8 / 0x1AE98 / 0x1B23A [O] | IRQ 14 (dual timer), EXTI batch | partial | [W] layout; RCINTSEL non-zero refused; the firmware writes none [O]; IRQ31/32/33MON reads still refused (sources not modelled) |
| MFS5 CSIO registers (SMR, SCR, ESCR, SSR, BGR, FCR0, FCR1, FBYTE1 / 2, TDR, RDR) | CM §5.1-5.8 p.113-133 [W]; arming by SioOpen 0xB404 / SioStart 0xBA04 [O harness] | AP SIO XFER (L3) | yes | [W] bits and reset values; [O] the arming sequence (SCR 0x80 then 0x5B, SMR 0x41, FBYTE2 0x80) |
| MFS5 ORE, REC, UPCL and the FIFO2 overrun (FE2 cleared, the character dropped) | CM p.113-119, Fig 2-2 p.81, Fig 2-4 p.83 [W]; ISRs test SSR ORE (0xBB88, 0xBC52) [O] | AP SIO XFER (L3) | yes | [W] semantics; the firmware writes UPCL before every transfer (0xB404 [O harness]) and never REC, so an overrun clears at the next UPCL |
| MFS5 RDRF by FBYTE2 threshold and FRIIE idle detection (8 baud clocks, restarted by an RDR read) | CM p.120, p.127 [W] | RX ISR 0xBB46 | yes | [W] rule; the baud clock = (BGR + 1) / 40 MHz [A] |
| MFS5 TDRE, TBI, FDRQ / FTIE and the TX interrupt; 0xFF underrun | CM p.84-87 [W] | TX ISR 0xBBF2 | yes | [W] FIFO empty = interrupt; TBI after the last bit (plan Y.2); FCR1 writes do not set FDRQ (plan Y.2.4, [W] p.129); [A] underrun value 0xFF (the CM does not define it) |
| MFS5 XFER answered from the paused TX FIFO and applied at the stamp (`sio-boundary-apply`, plan U.1) | sony-a6700-darwin.c dw_sio_receive, dw_sio_apply | AP START | yes | [I] answer and apply both call csio_shift (plan X.1), so they cannot diverge; stale-answer compare kept; `=off` (dw_serve_xfer) uses the same shift at arrival |
| MFS5 per-character apply of an XFER of T ns (plan Y.2): character k's start (TX byte k leaves TDR) at stamp + k * T / n, its end (AP byte enters FIFO2) at stamp + (k + 1) * T / n; the frame counts as applied after its last event | sony-a6700-darwin.c dw_sio_ev_at, dw_sio_char_event, csio_char_start / csio_char_end | AP START with sio-xfer-time (L3) | yes | [I] the AP's frame time (E9865 macro, A12); [W] CM p.84-87: TDRE / FDRQ at the last TDR-to-shift move, RDRF at the last RX, TBI after the last bit; the stale check is per character; `darwin-mfs-fm3=off` or T = 0: one frame at the stamp |
| FCR0 FSET / FLD re-transmit pointer | CM p.128 | none | no | [W] rule; logged once, not modelled |
| ESCR data length other than 8 bits | CM p.122 | none | no | [W] rule; logged once, 8 bits assumed [A] |
| CSIO chip-select error (+0x20 bit 11) and the +0x20 / +0x24 control words | darwin.lst [I] FM3 CSIO layout | not read on the DwnCom path | no | [U] meaning; plain storage; the AP's XCS (P4.2) never reaches the slave, so the bit is not driven (plan U.3.2) |
| XCS chip select: AP P4.2 edges to Darwin pin SCS5 | AP side only (A12, Backup map A [O]) | not seen by Darwin | no | [U] the Darwin pin is not decoded; no LINE frames are added (plan U.3.2) |
| Deep standby (DSRAMR retention, WIER/WILVR wake, reset type 3) | E6700011 (storage only) | after power-off | no | [O] storage only; next plan (T.3) |
| Debounce timing of P2A | none | P2A ext-int | no | [U] |
| Base Timer block 0x40025000 (14 channels; ch11 armed by the power sequencer's step 0x0A, 8.5 ms one-shot, IRQ 39; reload-timer, PPG and PWM modes; NVIC lines 28..31, 39, 40, 46; IRQ031MON +0x90) | commit 751acce (E6700050); aq-diag trace: ISR 0x1A7EC ran 4 times, channel not shown | power sequencer | partial | [O] step 0x0A arm (commit message); [W] register rules MP 7-3 Table 4-1; [I] count clock 10 MHz; refused modes named, see the option above |
| Shutter unit: curtains (P4C, ADC unit 1 ch 8, INT00_2 capture by DMAC ch6), cam motor and switches, busy P65 | 0x1594A, 0x2C1A4, 0x2838A; runs ea-1..ea-6 (E6700064) | still capture | partial | [O] firmware path, [A] all values and times |
| Store to the code flash 0x0..0x3FFF in read mode | commit b16c8f0; `ar0-diag` dw.log (4 drops) | Darwin code (icount 32603055) | yes | [O] dropped and logged; whether the firmware depends on the store is [U] |

## Code

- hw/arm/sony-a6700-darwin.c (Darwin machine). Pure block `darwin-fm3-core` (MFS5 CSIO register rules, csio_shift, EXTI register rules, pin table) between the `test-block-begin/end` markers, board block `dw_board_pins` / `dw_board_adc`, options `board-power-on`, `darwin-mfs-fm3`, `darwin-exti-fm3`, `board-pin`, IRQ batch block `irqmon_*`, EXTI glue `dw_exti_update`.
- tests/test_a6700_darwin_fm3.py (emulators checkout): compiles the pure block alone and checks the CM and MP rules and the EXTI routing; 17 cases (no QEMU build). Plan Z tests: tests/test_a6700_darwin_mfs.py (7 cases) and tests/test_a6700_darwin_i2c_devices.py (5 cases), listed in [X6](X6-darwin-mfs.md) to [X13](X13-mfs2-peer.md).

## Open

- Battery 0xB00 [A] and adapter 0x000 [A] until a real value exists (owner assumption 2026-12-15; measure on the camera).
- Pin meanings other than P2A, P63, P0D and P5B are [U] (keys, doors, dial, P2B, P30, P33, P32, P3F, P3D, P3E, P62, P59, P5D).
- ADC divider and reference voltage [U].
- Interrupt layout conflict (plan X): the firmware never writes IRQCMODE, so the reset value 0 applies (IRQCMODE 0: EXTI 00..07 -> IRQ 4, 08..31 -> IRQ 5). The firmware's own NVIC use fits IRQCMODE 1 for the dual timer (IRQ 14), the MFS5 RX/TX (IRQ 21/22) and the EXTI groups on IRQ 12 and 13, and it adds single channels on IRQ 4..8 and channels 16..23 on IRQ 11 and 24..31 on IRQ 41, which neither layout of Table 1-2 gives. The model keeps the firmware's numbers for MFS5 / dual timer / ADC and never forces IRQCMODE = 1; the EXTI lines follow IRQCMODE as the manual says. Under IRQCMODE 0 a pad event on channels 0..7 raises IRQ 4, whose firmware stub services channel 1 only, so the request can stay pending: a possible stall, not yet observed [U]. Decide with a run that shows the boot block's IRQCMODE (the absent block at 0x0..0x41FF may set it [I]).
- EXTI pin routing: alternatives 2 and 3 (INTnn_1 / _2) have no firmware pin, and channels 0, 20, 21, 22, 27, 29 and 30 have none in any table [U]; those channels see no input (fail-visible). Channel 0 is written to INT00_2 at 0x594A [O].
- EXTI ADE: the pad input ignores ADE (per-analog-channel register, the mapping to pins is [U]); the firmware writes ADE = 0 only [O].
- NMI input (NMIX pin, NMIRR / NMICL): not modelled [U].
- FSET / FLD re-transmit pointer and ESCR lengths other than 8 bits: not modelled (logged once) [W rule, U firmware use].
- MB9AF004 TYPE and the package's pin table: [U]; the Darwin pin table 0x39240 is the firmware's own view.
- Review findings L1, L2 on the DMAC channel 4..7 interrupt lines (E6700066).
- FIFO contents on UPCL: the CM does not say whether they are cleared; kept [W not stated, A].
- Vector base: the model starts VTOR = 0x4200; the firmware's dispatch words are at 0x433C + 4n (flash table, read through 0x7226) [O]. The NVIC number of a line is the hardware line; no run has yet shown the reset IRQCMODE of the camera [U].
- Deep standby, wake and reset type 3 not modelled (T.3).
- the supply-enable signal the Seton gate stands for [U] (F32-H8); the 0x6B device identity (BQ25703A by register layout [I], [X10](X10-charger-bq25703a.md)); TX underruns on XFER #2..#15 on the ROM path [U] (F32-H9, F32-H15); the SIO exchange is stamped and applied at the stamp with `sio-boundary-apply` on (plan U.1), its determinism and the overrun and underrun counts are for the acceptance run (gates-u3-dw.txt, coordinator).
- XFER #1 (InitCom) held unconsumed in the RX FIFO for about 2.1M Darwin instructions (broken run): cause [U] (plan U.3.3). Plan X: the overrun at XFER #2 is the FIFO2 rule (CM p.119); the acceptance gates (gates-x-dw.txt) show whether the firmware's ISRs and completion explain the XFER #1 stay.
- Darwin ADC unit 0 channel 7 has no value (E6700050, `ar0-diag`): the run stops at `REFUSE adc unit 0 ch 7` (icount 51633570). The config table 0x37788 lists the unit and channel pairs; their values need a source or are [A]. What channel 7 measures is [U] (the averaging read is at 0x153f0..0x1543e; callers 0x973a and 0x9c44 not decoded).
- Base Timer: the channel the sequencer arms (ch11) and the step 0x0A wait are not seen in the runs read for E6700050 [U]; the block is not yet checked in a run.

## Records

- R3, E6700011, E6700022, E6700023, E6700028, E6700032 (lowbatt and psw_off inputs), E6700033 (reply inputs, board defaults, EXTI facts), E6700034 (run x-gates)
- plan T (2026-12-15): board inputs as machine defaults; EXTI and routing not built (see Open).
- plan U (2026-12-15): stamped SIO slave (answer from the paused TX FIFO, apply at the stamp, stale-answer stop), `sio-vclock-offset-ns`; XCS and the U.3.1 transfer-time check (not evidenced) recorded in the Function coverage rows of A12 and here.
- plan X (2026-12-15, emulators commits b13922f and a4de5df): MFS5 CSIO per CM (UPCL, REC/ORE, FIFO2 overrun, FRIIE idle detection, FDRQ), one shared shift for answer and apply, `darwin-mfs-fm3`; EXTI per MP ch.8 with the EPFR routing (alternative 0 pins from the EPFR setup list 0x369DC and table 0x39240), IRQCMODE / RCINTSEL / IRQ batch registers, `darwin-exti-fm3`, `board-pin`; the layout conflict is in Open. a4de5df corrects the pin map (the first draft missed the setup list).
- plan Y (2026-12-15, emulators commit of plan Y): per-character apply of the stamped XFER (csio_char_start / csio_char_end, TBI after the last bit, FCR1 FDRQ rule), the TX event before the RX event of each character; the two-flag completion test in test_a6700_darwin_fm3 (equal-priority tie). Acceptance run: coordinator.
- plan Z (2026-12-16, E6700036): the generic MFS core (emulators commit d3931af), the I2C devices (eef7b13) and the MFS2 wire (1f7846b, 48aef90, 10e869e) are in X6 to X13. The MFS5 rules are unchanged. Acceptance run z-accept2 is recorded in E6700036.
- plan AQ (2026-12-17 to 2026-12-23, E6700050): Base Timer block and `base-timer` (emulators 751acce), the flash-store drop below the image (b16c8f0); runs aq-acc, aq-diag and ar0-diag; the stop at the ADC unit 0 channel 7 value.
- E6700052, E6700058
- E6700064 (shutter unit, revision parameter), E6700066 (check and review)
