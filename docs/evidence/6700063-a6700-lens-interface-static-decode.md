# E6700063 - ILCE-6700 CP: the lens interface (UART, pins, frame format, power-up handshake, start-up commands) decoded statically; no model

**Date:** 2026-12-24 · **Type:** static decode of `cpapp-b.bin`; no run, no model, no camera.

Labels: [O] observed in the firmware or a dump; [I] inferred; [A] assumed; [U] unknown.
CP addresses are `cpapp-b` virtual addresses (file offset + 0x108000, Thumb).

## 1 Wiring [O unless marked]

- The CP's own module "LIF" talks to the lens, not the stabiliser MCU (that link's role for lens data is [U]) and not Darwin.
- PL011 at 0xF1001000 (PBL UART channel 1; open 0x3D6778), 750000 baud default, 1500000 and 3000000 optional; DMA both
  ways (receive peripheral 9; transmit peripheral [U]). Interrupts 0x1B3 [I UART], 0x17B [I DMAC], 0x136 (body chip
  select), 0x135.
- Pins (names from log strings, [I]): P17.21 lens detect (input, 0 = lens) [O]; P17.22 lens-to-body chip select; P5.7
  body-to-lens chip select; P3.2 / P3.3 UART data lines, used as GPIO in the handshake; P11.22, P11.7 lens drive power
  (lens type 1 / 2); P0.19 option line [U].
- Today's model: P17.21 = 1 (empty mount, `cp-lens-detect-open`), no receive data, no UART interrupt, no DMA request.

## 2 Frame [O, parser 0x3F9700]

`F0 | u16 LE frame length | b3 (bits 2:0 = type 1..3) | b4 sequence | items from +5 | u16 LE byte sum | 55`.
Sum over bytes 1 .. length-4 (0xA2C696); length 9..0x220; one trailing 0 byte tolerated. Header, size, footer, checksum
and type errors are fatal asserts. Type 1 V-synchronous, 2 synchronous command, 3 asynchronous ([I]). An item is
`[id][payload]` with a fixed length per id and direction: a 6-byte-per-id table at 0x11D4E0E (pointer 0x10D699C) holds the
send and receive lengths.

## 3 Capability and power-up [O code]

- Command 0x01 sends a 32-byte mask; the lens answers with its own; an id is used only if both set bit id-1.
- Handshake: P5.7=1, P17.22 goes 0 then 1; P3.3=1, P3.2=1; open the UART, P5.7=0; P17.22 goes 0. Poll 5 ms, at most 400
  times, then an assert. Power-off: P3.2 goes 0, then P3.3=0.
- Attach order: handshake, 0x01, 0x07 (lens record), 0x4E, 0x0C (baud) and handshake again, 0x4C (protocol), lens power,
  0x0B, 0x3F/0x32/0x3D/0x5A, 0x08 (202 bytes), 0x09, 0x0A; the optional ids only if the capability bit is set.
- In the 0x07 record (offsets from the item's id byte at +0x21): +0x22 bits 1:0 lens type, 1 or 2; bits 9, 10 offer 1.5M
  and 3M; +0x26 must be 0; +0x2B u16 model id (some values change behaviour).
- [I] The smallest lens for a first model: type 1, 750k only, mask with 0x01, 0x07, 0x08, 0x09, 0x0A, 0x0B plus the
  per-frame and focus ids still to be decoded. Whether that reaches the attached state is [U].

## 4 Open [U]

The fields behind F-number, focal length, focus position and AF / touch focus (candidates 0x07, 0x08, 0x05, 0x06, 0x0A;
a zoom x F-number table near 0x3DB1C0); the per-frame exchange; aperture and focus commands; reply time limits. No
authentication step was seen on the decoded paths; three large items (0x15, 0x31, 0x3B) are not decoded. A model must use
neutral assumed values, never a real lens's data.

## 5 Commands

```
python -m tools.research.a6700_refs who 0xA76736
python -m tools.research.a6700_refs strings 0x3F9F48
```
First reads: 0xA76736 (0x0A reply), 0xA762B8, 0x3F9F48 (receive completion), LIF state machine 0x3FD7BC / 0x3FE3C0.
