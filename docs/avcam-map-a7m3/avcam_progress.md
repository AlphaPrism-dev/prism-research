# av-cam.bin research progress

- image `av-cam.bin`
- sha256 `e1b0f84e8323005a34b43de6dd0083fca712d2c654f0d9716512e0a54631bbe7`
- ORIL base `0x635c6000`, `322` commands at `0x1173ca0`

**Overall maturity: 64.40 %** (infrastructure complete, evidence pending)

| Metric | Weight | Maturity | Denominator | States |
| --- | ---: | ---: | ---: | --- |
| ABI & boot contract | 15% | 74.12 % | 17 | DECOMPILED: 11, SPEC_READY: 6 |
| `av_command_table` commands | 20% | 96.02 % | 322 | DECOMPILED: 32, SPEC_READY: 290 |
| `[TAG]` subsystems | 15% | 41.77 % | 759 | DECOMPILED: 515, LOCATED: 16, SPEC_READY: 4, UNMAPPED: 224 |
| candidate functions | 30% | 51.36 % | 57,567 | DECOMPILED: 8,116, LOCATED: 22,732, SPEC_READY: 19,016, UNMAPPED: 7,703 |
| MMIO pages | 20% | 62.03 % | 177 | DECOMPILED: 168, SPEC_READY: 9 |

Formula: `0.15*A + 0.20*C + 0.15*T + 0.30*F + 0.20*M`; an item is `UNMAPPED` 0, `LOCATED` 0.25, `DECOMPILED` 0.6, `SPEC_READY` 1.0.

## Domains

| Domain | Phase | Milestone | Functions | Commands | Tags | MMIO | ABI | Maturity |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 1A ORIL boot, RTOS kernel and task scheduler | 1 | M1 | 59 | 0 | 4 | 36 | 17 | 52.11 % |
| 1B Linux-LIRO boundary, UIPC/ADF/SDF and the command dispatcher | 1 | M1 | 209 | 322 | 11 | 0 | 0 | 68.48 % |
| 1C DMM memory map, cache and DMA coherency | 1 | M1 | 8 | 0 | 3 | 5 | 0 | 34.38 % |
| 2A Mode sequencer, camera state machine and diagnostics | 2 | M3 | 27 | 0 | 25 | 0 | 0 | 30.48 % |
| 2B IMX284 sensor, readout timing and P2S | 2 | M3 | 193 | 0 | 5 | 51 | 0 | 43.82 % |
| 2C ISP, imaging pipeline and AE/AF/AWB front end | 2 | M3 | 161 | 0 | 30 | 19 | 0 | 32.24 % |
| 2D Still/video encoders, RAW develop and AIF DMA | 2 | M4 | 100 | 0 | 17 | 3 | 0 | 41.79 % |
| 2E Display, EVF/LCD, HDMI, CEC and audio | 2 | M3 | 52 | 0 | 10 | 26 | 0 | 45.23 % |
| 2F Peripherals, sub-micro, E-mount lens and touch | 2 | M4 | 75 | 0 | 25 | 22 | 0 | 36.31 % |
| 9R Residue: unclassified tags, pages and functions | 2 | none | 56,683 | 0 | 629 | 15 | 0 | 51.55 % |

A domain's maturity counts its own item states and its function counts; it is a reading aid, not part of the five weighted metrics.

## What a zero means

The skeleton assigns every item to exactly one shard and leaves it `UNMAPPED`. The dashboard therefore reports 0.00 % until a worker records evidence in a shard. That is the intended meaning: the denominators are measured, the numerators are not.
