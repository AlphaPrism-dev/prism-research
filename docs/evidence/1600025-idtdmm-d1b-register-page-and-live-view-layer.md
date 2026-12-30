# E1600025 — `#idtdmm` `D1B`: the register page `0xF3030000`, and the live-view layer on display channel 51

- **Date:** 2026-12-29
- **Status:** Full-system QEMU run of the original firmware, plus offline replay. No camera or USB.
- **Test:** `tests/test_idtdmm_d1b_register_page_and_layer.py` (8 tests).
- **Receipt:** `docs/idtdmm-map/e1600025-live-d1b-registers.json`.
- **Inputs:** ILCE-6400 2.00 `av-cam.bin` (`90d515cf…`), `dmm.ko` and `DmmConfig.bin`, all from the updater.
- **Follows:** E2774 and E0886, which left both items at `DECOMPILED`.

## Register page: result

`av-cam.bin` reaches the page in two ways.

1. **By a fixed address.** 108 registers, found from every constant in the binary that points into the page.
2. **By number.** `0x63778e08` writes, and `0x63779300` reads, word *n* of `0xF3031000`. `0x637792e8` clears that
   whole block (512 words) at start-up.

| Class | Count | What a model must do |
| --- | ---: | --- |
| write-only | 53 | Accept the write. No read by fixed address exists. |
| read-back | 20 | Return the value last written: `+0x0000`, `0x0004`, `0x000C`, `0x0510`, `0x10F8`, `0x10FC`, `0x1150`, `0x1154`, `0x1168`, `0x116C`, `0x13F0`–`0x13FC`, `0x159C`, `0x17C0`, `0x17C4`, `0x17C8`, `0x17D4`, `0x17DC`. |
| read-only | 28 | Supply a value. The firmware reads these by fixed address and never writes them that way. |
| interrupt cause | 7 | `+0x0104`, `0x0144`, `0x0204`, `0x0304`, `0x0404`, `0x0504`, `0x0604`. Read as status and written to acknowledge. |

The receipt lists the class of every register. This answers the item's question: 55 registers can be read by fixed
address, and any word of `0xF3031000`–`0xF30317FC` by number.

**Live check.** The run logged every access to the page in live view, a still, the menu, a movie start and seven
dial positions (P, M, Auto, Panorama, S&Q, Scene and Movie). 62 of the 108 registers were used, always in a direction the code map predicts. The number-based
reader was used for one register, `+0x10B8`. The number-based writer filled 172 words, mostly the table at
`+0x1180`–`+0x13EC`; ten of those words were also written by `memcpy`.

## Channel 51: result

The live-view picture is one plane of 8-bit pixels. `0x63d76c10` turns the picture's settings into a layer, and
`0x63d76a48` and `0x63d76a74` write the layer to DMA port 57 (`0xF3441200`).

| Quantity | Rule in `0x63d76c10` | Live value |
| --- | --- | --- |
| Start (`+0x20`) | base + ((stride × y + x) rounded down to 64) × bytes per pixel | the buffer's base |
| Bytes per line (`+0x24`) | width rounded up to 64, × bytes per pixel | `0x400` |
| Gap after each line (`+0x28`) | (stride − width) × bytes per pixel | `0x80` (stride `0x480`) |
| Lines minus one (`+0x2C`) | height − 1 | `0x239` (570 lines) or `0x2AB` (684 lines) |

The buffers are DMM unit `0x296`, 0x10a400 bytes each, at `0x14E90000`, `0x14FBC000` and `0x150E8000`, which are
0x12c000 apart. The largest layer needs 0x480 × 684 = 0xC0600 bytes, so it fits. In other screens the same port
showed buffers of unit `0x32b` at `0xFE060000` and `0xFE16A400`; their settings were not recorded.

**Replay.** With the settings recorded live, the original code produces the same registers in the same order as the
live run, for all four base and height combinations.

## How the run was made

The machine and its declared options are those of E1600020. The register log is `tcg_trace` with
`mem=0xf3030000:0xf303ffff,mem=0xf3441200:0xf344127f`. A second run added probes at the entry of `0x63d76c10`,
`0x63d76a48` and the port opener `0x639b1198`. The dial was turned with the local change E1600020 describes.

## Assumptions and limits

- **Read-back is an assumption about the hardware**, as in E0796. The firmware reads these words after writing them,
  but no camera reading confirms what the hardware returns. The meaning of the interrupt-cause class comes from how
  the driver uses it and from the emulator's model.
- **Values the firmware reads live are the emulator's.** They are not recorded as hardware facts.
- **The code map follows an address only inside its basic block.** The live run found no access it had missed, but
  that run covers 62 registers.
- **Most registers still have no name.** This record gives their direction and class, not their meaning.
- **Colour is not covered.** Channel 51 reads one plane. Where the display takes the colour samples from is not
  shown here.
- **Emulator, not a camera.** The picture is a test pattern and the emulator stands in for the image hardware.

## Shard change

`rcraw-page` and `vph-ch51-buffers` go from `DECOMPILED` to `SPEC_READY`. D1B is 3 of 3.
