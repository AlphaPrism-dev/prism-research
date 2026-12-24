# E6700033 - ILCE-6700 Darwin reply inputs (+0x18, +0x30, +0x31, +0x75), the board state of the Darwin power IC (plan T.1), the EXTI facts (plan T.2, not implemented)

**Date:** 2026-12-15 (session) · **Round:** E6700033 · **Type:** static decode of the Darwin and AP firmware, board-state contract change and power-on run (host-side emulator only; no camera access). Follows E6700032.

Labels: [O] observed in a run log, gate file or register dump (run name given), [O static] read from the Darwin or AP firmware image, [I] inferred, [A] chosen or assumed (owner decision or model choice), [U] unknown, [W] upstream reference (the FM3 manual, not a camera read).

## 1 The Darwin reply frame [O static]

- The reply frame builder is at `0x4B58` in `darwin_core.bin` (loaded at `0x4200`); InitCom at `0x4D0E`, its call at `0x4D9E`, the CRC at `0x4D00`.
- Reply +0x18 = `0xD1F2()`: a 13-entry table `0x37EA4` of {mask, input id}. Each input is read through `0xD5C4` -> `0x13E88` -> pin table `0x39240` (pin code at +4, ext-int at +6) -> bit-band read `0x536E`. The mask is ORed when the pin reads 0 (active low); input id 14 is inverted; bit 4 is skipped when config `0x2000004D` is not 0.
- Bits and pins: 0 P2A, 1 P2B, 2 P30, 3 P33, 4 P32, 5 P3F, 8 P3D, 9 P3E, 10 P62, 11 P0D (inverted), 12 P63, 13 P59, 14 P5D.
- The real value 0x4A09 (E6700032 section 4) is the state: P2A 0, P2B 1, P30 1, P33 0, P32 1, P3F 1, P3D 1, P3E 0, P62 1, P0D 1, P63 1, P59 1, P5D 0 [O static decode; the pin levels are inferred from the value].

## 2 Battery and AC inputs [O static]

- Reply +0x30 Batt = ADC `0x200028E0` (ADC id 3 = unit 0 channel 0). Reply +0x31 ACV = ADC `0x200028DF` (ADC id 2 = unit 0 channel 1). The byte is raw12 >> 4; with config `0x2000000A` == 1 the value is scaled by x1316/1470 (config 0 here).
- Reply +0x0E bit 0 = flag `0x20002971` (AP-commanded). Reply +0x75..+0x7B are a copy of `0x2000070C`, cleared at boot (0 after a cold start).
- Power-source wait `0x941A` (runs when P0D = 1): Batt byte > 0x79 -> "PWR BATT"; P63 = 0 -> "PWR ACV".
- Ladder `0x3AC50` (unit 1 channel 4: >= 0xCF8 position 0, 0x8F8..0xCF7 position 2, 0x718..0x8F7 position 1, else 3): [I] USB or charger related.
- [I] P2A is the power switch (ON = 0; the loader's psw predicate and the real value agree). P63 low = AC adapter present (the "PWR ACV" path, ext-int 19 handler `0x135C0`); the real 1 = no adapter. P0D = 1 enables the power-source wait. The meanings of the other pins (keys, doors, dial) are [U].
- Divider and reference voltage of the battery ADC: [U].

## 3 The board state in the model (plan T.1; emulators `51f9d82`, `5c310ca`) [A]

- The Darwin machine holds the board state as its default property values (one "board" block with per-input labels). Option `board-power-on` (default on; `=off` restores today's values: pull-up reads and battery 0x800) selects it. The launcher no longer passes `darwin-adc` or `darwin-pins`.
- [O] Darwin log of run x-gates: `board-power-on on; link 'dw', adc '', pins ''`.
- Pin defaults (power-on state = the last real boot, from section 1): P2A 0 [I switch ON], P2B 1, P30 1, P33 0, P32 1, P3F 1, P3D 1, P3E 0, P62 1, P0D 1, P63 1 [I no AC adapter], P59 1, P5D 0, and P5B 1 (as before).
- ADC defaults: unit 0 channel 0 (Batt) = `0xB00` [A, owner decision 2026-12-15, "Annahme 0xB00", until a measured value exists]; unit 0 channel 1 (ACV) = `0x000` [A, no adapter, consistent with P63 = 1]; unit 0 channels 2 and 3 = `0x800` and unit 1 channel 4 = `0xE00` unchanged [A, E6700011].
- [O] Run x-gates: reply +0x30 = 0xB0 (= 0xB00 >> 4), +0x31 = 0x00, reply +0x18 = 0x4A09. The reply frame copy is read at offset `0x26C200` of the run's `ap-esram-end.bin` (run x-gates).
- [O] Run x-gates: `lowbatt` = 0 and `psw_off` = 0 with these values (E6700032 sections 2 and 3).

## 4 The AP-side board pin FIQ_STATE [O static]

- `LDR:FIQ_STATE:[1]` (the AP loader's board pin read): `0xFE05C98C`, reached from `0xFE05DFFC`, reads GPIO data `0xF101D010 + port*0x1000`, with port and bit from backup IDs `0xF90AD3` and `0xF90AD4` (0x11 and 0x11, that is `0xF102E010` bit 17). 1 = pin low.
- Used only by Setup PCIe and DDR Log Init [O static].
- The board level of this pin is [U]; no run in this record sets it (the value the AP reads on the ROM path is not part of plan T.1).

## 5 The EXTI facts (plan T.2, not implemented) [O static, W]

- EXTI block at `0x40030000`: ENIR +0, EIRR +4, EICL +8 (write 0 clears), ELVR +0xC, ELVR1 +0x10 (register names from the FM3 manual [W]).
- Dispatch: ENIR AND EIRR -> handler table `0x37890` -> EICL.
- NVIC groups (vector base [U]): IRQ 4..8 = ext-int 1..5, IRQ 12 = ext-int 0, 6, 7, IRQ 13 = ext-int 8..15, IRQ 11 = ext-int 16..23, IRQ 41 = ext-int 24..31 [O].
- The firmware's use [O static, plan T.2]: opposite-level re-arm on P2A (ext-int 6), P61 (17), P63 (19), P31 (9); ext-int 25 falling edge -> the fast-off `0x7B12`.
- Pin -> ext-int routing (the port function registers EPFR06 / PFR) needs the FM3 manual [W, not in the evidence set]; the firmware's table `0x39240` (+6) is its own view, to be cross-checked.
- The Darwin EXTI is storage only in the model (E6700011). Deep standby is not modelled (plan T.3).

## 6 Limits

- [A] The battery value 0xB00 and the ACV value 0x000 are owner or model choices until a measured value exists; [U] the divider.
- [U] The pins other than P2A, P63 and P0D: meanings and real levels beyond the backup-derived value.
- [U] Pin -> ext-int routing (section 5); T.2 is not implemented, so no EXTI IRQ is raised by the model's pins.
- The board override (`darwin-pins`, `darwin-adc`) merges per pin and per channel over these defaults (plan T.1 reviewer note; the merge is not exercised by the runs cited here).

## 7 Claims and frontier

- Claim C6700035: the reply inputs (section 1 and 2) as decoded, the board state defaults (section 3) with the [A] battery value, and the EXTI facts (section 5) with T.2 open.
- Frontier F32: new row F32-H18 (EXTI routing, open) and new row F32-H19 (battery value 0xB00, [A], open; camera read needs an owner go-ahead).
