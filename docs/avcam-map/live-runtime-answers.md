# Live MSC Runtime Answers for `av-cam.bin` Static Researchers

This note summarizes read-only runtime observations from a physical `ILCE-6400` in **MSC mode** ([E2290](../evidence/2290-avcam-live-msc-oracle-and-mmio-baseline.md)), translated back to the map build (`90d515cf…`) via `tools.research.avcam_xbuild` where applicable.

## Tracked Machine-Readable Outputs

- [`live-bss-pointers.tsv`](live-bss-pointers.tsv) — 26 aligned Thumb code pointers extracted from live `ORIL_RAM` (`.bss`/`.data`) reads and reverse-translated to `90d515cf…`.
- [`live-mmio-msc.jsonl`](live-mmio-msc.jsonl) — MSC-mode non-zero 32-bit register snapshots across 13 `ALLOWED` MMIO/SRAM pages (`0xF1000000`, `0xF1001000`, `0xF2800000`, `0xF2915000`, `0xF2927000`, `0xF3000000`, `0xF3002000`, `0xF3020000`, `0xF3030000`, `0xF3031000`, `0xF3102000`, `0xF3881000`, `0xFE005000`).

## Quick-Start for Static Researchers (Per-Shard Guide)

| Shard | Ready-to-Use Ground Truth | Actionable Use in Static PRs |
| --- | --- | --- |
| `S1A_oril_boot_rtos` | `0xF2800000`, `0xF2915000`, `0xF2927000`, `0xFE005000` in `live-mmio-msc.jsonl` | Confirm CLKGEN, MISCREG, ASV, and SRAM mailbox MSC values; cite `E2290`. |
| `S1B_liro_ipc_commands` | Service table tail `0x635c63e0..0x635c63fc` + `/proc/osal/{uipc,minfo}` | Completes `E1880` (`209/209` slots); confirms `OSAL 4.2` live resource counts. |
| `S2B_sensor_readout` | `live-bss-pointers.tsv` (`dfezpdctl_644facc0`, 23 `function-exact` targets) + `0xF3020000` | Resolves `DfeZpdCtl` vtable dispatch targets in `90d515cf…`; confirms `0xF3020000` is zero-idle in MSC. |
| `S2C_isp_imaging` | `0xF3000000`, `0xF3002000`, `0xF3102000` in `live-mmio-msc.jsonl` | Confirms clocked MSC baseline register values for CamPig/EE, AIF0 W2, and CamPig 1. |
| `S2D_codecs_raw_aif` | `0xF3030000` (`"IDT_V1.0SA6_V1.0"`) & `0xF3031000` in `live-mmio-msc.jsonl` | Confirms cRAW2/IDT hardware ID and populated DDR/ORIL buffer pointers in MSC. |
| `S2F_peripherals_lens` | `0xF3881000` (`rc0_f3881`) in `live-mmio-msc.jsonl` | Confirms `+0x200..+0x2ff` is zero-idle in MSC mode. |
| `S9R_residue` | `0xF1000000`, `0xF1001000` in `live-mmio-msc.jsonl` | Confirms GPES/Sugilite BAR0/BAR1 MSC register values. |

## Per-Domain Runtime Answers

### 1A / 1B — Service Table Tail, OSAL & SRAM Mailbox
- **Service table tail (`E1880` completion):** Words at camera VA `0x635c63e0..0x635c63fc` (`+0x308..+0x324`) read:
  `0x6011eff4 0x6011ef9c 0x6011ef40 0x5f49d768 0x00000000 0x00000000 0x601230c4 0x601230d8`
  (Linux kernel text `0x6011xxxx`/`0x6012xxxx` and `dma330` module `0x5f49d768`).
- **OSAL runtime state (`/proc/osal/uipc`, `/proc/osal/minfo`):** `OSAL Version 4.2` (`Aug 10 2021 13:04:04`), `proxy threads=4`, `msgqs=834`, `sems=193`, `msgs=11`, `cbs=1129`, `misc=353`, `fblock free=330144`.
- **CLKGEN (`0xF2800000`):** Active MSC values at `+0x000=0x7e`, `+0x004=0x06`, `+0x010=0x7f`, `+0x014=0x07`, `+0x100=0x21`.

### 2B — `DfeZpdCtl` Controller Vtable (`zve10-function-workings.md`)
- `0x644facc0` (map) → `0x64518c80` (camera, `data-bracketed`) yielded 26 live Thumb pointers; 23 reverse-translated cleanly with `function-exact` (`0x63cd7b60`, `0x63cd7b24`, `0x63cd7a76`, `0x63cd7bf6`, `0x63cd7af4`, `0x63cd7a90`, `0x63cd7aac`, `0x63cd7ac8`, `0x63cd7ade`, `0x63cd7c92`, `0x63cd7c74`, `0x63780c50`, `0x63cd7c56`, `0x63780c10`, `0x63cd7ca4`, `0x63cd7cb8`, `0x63780cd4`, `0x63780bf8`, `0x63cd7c44`, `0x63cd7d94`, `0x63cd7e76`, `0x63cd7e24`, `0x63cd7db4`, `0x63cd6b4c`), 21 of which are indexed functions in `avcam_map.sqlite`.
- `0xF3020000` (`pqd_camcore_f3020` offsets `+0x200..+0x4ff`) is all zeros in MSC mode.

### 2C / 2D — Imaging & cRAW2/IDT Live State
- `0xF3030000` (`craw2_f3030`) carries the hardware ID string `"IDT_V1.0SA6_V1.0"` at `+0x0f0..+0x0ff`.
- `0xF3031000` (`craw2_idt_f3031`) holds populated DDR/ORIL buffer pointers (`0x64411be0` at `+0x7dc`, `0x643cf4f4` at `+0x7e0`) and `0x167xxxxx`/`0xfe413e80` descriptors in MSC mode.
- `0xF3000000`, `0xF3002000`, and `0xF3102000` are clocked and populated in MSC mode (see `live-mmio-msc.jsonl`).
- `0xF3881000` (`rc0_f3881` `+0x200..+0x2ff`) is all zeros in MSC mode.
