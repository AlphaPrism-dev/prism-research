# E6700017 - AP input path of the ILCE-6700 as read on 2026-12-13: wheel ADC raw 10-bit thresholds (not voltages), the GPIO-based C1 key, the front word (S1, AF-ON, PLAY, MENU), the 20-byte key message layout on AP queue 0x807A0020, the mode dial and photo/video switch codes, and which producers are known and which are not

**Date:** 2026-12-13 · **Round:** E6700017 · **Type:** live read-only capture analysis (AP ADC, GPIO, key queue), offline consolidation; no write to the camera, no new run.

Labels: [O] observed in a raw capture or a procfs file (path given), [I] inferred, [U] unknown, [O-neg] searched and absent.

Source notes: `artifacts/a6700-boot/analysis/notes/wifi-shell-20261213/AP_FINDINGS.md` (sections 7.1 to 7.5, 13.2, 13.8, 13.9), `keymap_live.md` (rounds E to I, "Corrections"), `keypath_pi.md`, `keysrc_pi.md`, `idle_hw_live.md`, `DATA_INDEX.md` section 4.3.

## 1 Inputs

| Input | Path (relative to prism-research) | Notes |
|---|---|---|
| KeyConfig tables | `artifacts/dumps/a6700-hwinv-20261213/hwinv2/drv/udm_input` | `/proc/udm/input` |
| GPIO register dump | `artifacts/dumps/a6700-hwinv-20261213/hw3/gpio_f101d000.bin` | port 0, 256 B |
| Idle GPIO noise | `artifacts/dumps/a6700-wifi-shell-20261213-normal/gpio_noise.txt` | 10 s |
| Round captures | `artifacts/dumps/a6700-wifi-shell-20261213-3-client/` (`input_adc.txt`, `input_front.txt`, `input_gpio.txt`, `input_table.txt`, `watch_keys.txt`, `roundA2/capture.txt` sha256 ace950471fc732ebf4e5ec6a1a650ac3a4842d31fc866f280d4c10ef0ea5d278, `roundB/capture.txt` sha256 d604ba3000dcfe36b5f6b3008ea6d3701bde4ba6e3daeea37567170e4c8e1069, `roundD/capture.txt` sha256 933717fb73326b154084cf43c6bf669ec62f35646c6d414b35c002a63b569231) | |
| Sensor record | `artifacts/dumps/a6700-wifi-shell-20261213-normal/sensor.txt` | one line |

## 2 Wheel ADC (raw 10-bit codes)

[O] KeyConfig from `udm_input` (ADC channel 0 of port 0):

| Band (raw ADC code, 10-bit) | Key code | Control |
|---|---|---|
| 0x000-0x05B | 0x1AC | wheel centre |
| 0x05C-0x111 | 0x003 | wheel up |
| 0x112-0x1B7 | 0x015 | wheel left |
| 0x1B8-0x257 | 0x030 | wheel down |
| 0x258-0x304 | 0x1AF | wheel right |
| above 0x304 (idle about 0x3F8) | none | released |

[O] These thresholds are raw ADC codes, not voltages. An earlier brief used "voltage thresholds"; that wording is wrong (AP_FINDINGS 13.2).

[O] Idle ADC readings (`idle_hw_live.md`): channel 0 port 0 = 0x03F7; other ports 0x0212 to 0x027F. Channel 1 ports all read 0xFFFF (not present or not connected).

[O] The wheel-direction key codes equal the ADC KeyConfig codes, so the AP driver makes them (`keymap_live.md`). [I] The AP ADC path is confirmed for the wheel.

## 3 GPIO and the C1 key

[O] GPIO port 0x11 (17) bit 0x12 (18), active low, maps to key 0x066 (C1). [O] Idle noise (10 s): port 00 bit 5 and port 04 bits 0 to 3 toggle; ports 17 and 18 count freely.

[O] Note on the port map: ports 9, 14, 15 and 16 are SIGBUS (E6700012).

## 4 Front word (CAkey1)

[O] Idle value 0x601. Bit 4 (0x10) = S1 and AF-ON (the same bit). Bit 1 (0x02) = PLAY. Bit 2 (0x04) = MENU. Bits 0, 9 and 10 change with power and other front inputs, not with the mode switch.

## 5 Key messages on AP queue 0x807A0020

[O] Layout (20 bytes), the same on the CP producer and the AP `input.ko`: `{code, 0, value, opt, 1}`, source tag 0x410025 (value 1 = press, 0 = release). CP sender FUN_0055524C; AP sender input.ko FUN_00101318 (`keypath_pi.md` 1.2).

[O] The AP receiver is libObj InfraInput. Thread `I-InputRecv` (tid 550) blocks in `ioctl(/dev/uipc, 0x80000007)` on queue 0x807A0020 (`keymap_live.md`, read via `/proc/534/mem`). Other threads: `I-InputMain` (548), `I-InputEvent` (948, x10), `I-InputRepeat` (913, flat 50/s).

[O] Observed codes (round E to I of `keymap_live.md`; the opt column is the fourth word):

| Control | code | opt | Producer as far as known |
|---|---|---|---|
| Wheel centre, up, left, down, right | 0x1AC, 0x003, 0x015, 0x030, 0x1AF | 0 | AP ADC (input.ko) |
| C1 | 0x066 | 0 | AP GPIO 17.18 (active low) |
| S1 (half) | 0x1F1 | 0x1 | front word bit 4 |
| AF-ON | 0x0F000004 | 0 | front word bit 4 |
| S2 (full) | 0x0A7 | 0x1 | nested in S1; no own front bit; producer [U] |
| PLAY | 0x1F7 | 0 | front word bit 1 |
| MENU | 0x1AB | 0 | front word bit 2 |
| MOVIE | 0x1F0 | 0 | producer [U] (no AP bit) |
| C2, C3, Fn | 0x70E7, 0x1F8, 0x7095 | 0 | producer [U] |
| Mode dial | 0x71CA | 0x10A | observed key message; values AUTO=1, P=2, S=3, A=4, M=5, MR1=6, MR2=7, MR3=8 |
| Photo/Video/S&Q switch | 0x71C9 | 0x102 | observed key message; 1 = Photo, 2 = Video, 3 = S&Q |
| Wheel rotation | 0x1000001D | 0 | +24 per detent, then 0; producer [U] |
| Rear dial | 0x1000001C | 0 | +22 per detent, then 0 |
| Front dial | 0x10000013 | 0 | +1028 per detent, then 0 |
| Eye sensor (EVF) | 0x0000708B | 0 | value 1 covered, 0 clear; source [I] |
| Vari-angle position | 0x000071BC | 0x20A | 5 stowed; 1 transient; 3 swung out to the lens (selfie); 10 further rotation |
| Vari-angle hinges | 0x71C3, 0x71C4, 0x71C5, 0x71C6, 0x71C8 | 0 | 0/1 contacts |
| Level sensor | 0x18000001 | 0 | pitch and roll as two s16 in 0.1 degree; about 10 per second while moving |
| Orientation | 0x13000001 | 0x10006 / 0x60001 | {from, to} pair; fires at about 45 degrees of roll |
| Unattributed | 0x000070C0 and 0x12000005 | 0 | short press; not a set-down detector (round J) |
| Touch (on queue 0x807B0026) | 0x06000001 | 0 | see section 6 |

[O] Correction: `keypath_pi.md` sections 2.3 and 2.6 say that the mode dial, the switch, C1, MOVIE, Fn and the dials never produce a key message or GPIO bit. `keymap_live.md` rounds E to H ("Corrections") show that the mode dial and the switch do arrive as key messages on 0x807A0020, and that C1 is a GPIO bit. The later rounds are used here.

## 6 Touch

[O] The touch report reaches `I-TpMain` (tid 919) and `I-TpRecv` (tid 662) on queue 0x807B0026; `I-TpMain` is idle except during a touch block (`keymap_live.md` round D). [O] The AP i2c0 and liro counters do not move on a swipe; [I] the touch controller is read by the CP and reports arrive over PCIe-IF.

[O] Two taps measured: top-left (x = 42, y = 88) and bottom-right (x about 559, y about 475) in a 640 x 480 space.

[U] On-wire layout. The CP source writes word0 = 0x01000000 and word1 = y | (x << 16) (`keypath_pi.md` 1.2). The memory read of the AP receive buffer shows type 0x06000001 with u16 x and y and a u32 state (`keymap_live.md` rounds E to F). The two sources disagree; which is the AP consumer's layout is not established.

## 7 Which AP path drives the UI

[O] Code presence: `input.ko` decodes the wheel and C1 and reads the front word through UIPC `front_key` (`keysrc_pi.md`). The CP keyboard worker also reads the AP ADC through `liro_adc` UIPC and synthesises arrow keys (`keypath_pi.md` 2.2).

[U] Which of the two drives the UI on hardware.

[O-neg] The AP has no I/O expander driver (`udm_ioexp` is empty, 0 bytes). The CP key table references an expander (`keysrc_pi.md`); the expander is not located on the AP.

## 8 Open items

- [U] Producers of S2, MOVIE, C2, C3, Fn and the wheel rotation and dial codes.
- [U] The on-wire touch layout for the AP consumer.
- [U] Which of the two key paths drives the UI.
