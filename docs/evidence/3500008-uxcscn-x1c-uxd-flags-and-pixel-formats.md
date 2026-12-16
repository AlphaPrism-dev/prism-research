# E3500008 — X1C `uxd\x07` 20-byte descriptor `flags` bitfields, codec dispatch, and pixel-format tables

Date: 2026-12-15
Scope: Offline disassembly and 0-stub Unicorn leaf execution of `libObj.so` `uxd\x07` descriptor `flags` decoders and pixel-format tables across all 8 `image_*.uxc` atlases in `docs/uxcscn-map/shards/X1C_image_icon_atlases.json`. No camera, USB, Wi-Fi, SD card, service mode, `/dev/mem`, or hardware access.

## 1. Inputs and Identities

| Input | Size (B) | SHA-256 |
| --- | ---: | --- |
| `libObj.so` (captured ILCE-6400 `nflasha15`) | 20,862,756 | `e88b7e0fc61b8c98ac06c1979e6ebdd3fa8a2a49384b3fd5ffc8d06da4174ef1` |
| `image_DSC_Entry_Only_169.uxc` | 521,036 | `31b1770b43cec18267ee386aa2eac38a274b9189dba07368a7f836c91a262e3b` |
| `image_DSC_Only_169.uxc` | 12,142,684 | `35897e0409b8deaf9a4ed6a904256840df3da3d078d9e2dcab285a0818e8d98b` |
| `image_DSLR_Only_169.uxc` | 2,743,984 | `ebe8caa9880294296701fe8f12798122bf80e09f40badd799643130d3016fd21` |
| `image_EVF.uxc` | 2,929,504 | `76e1df60cf627a29926fb4d162643df7227686fba796ab8ceae953f7a32ca4b9` |
| `image_Fn_Menu_169.uxc` | 148,160 | `3f44e17e3bec9e63a5a5a1bc538fd6e8af06528a818c84be56ffd71932f3d7f0` |
| `image_Rich_Help_Guide_169.uxc` | 4,708,728 | `871772efc0cfcf5e48a8bd9585f1f3090dcc6171b50aa384ff468769952e7e2d` |
| `image_cmn_169.uxc` | 26,227,968 | `1a8f14c7b30ed0878aca2b50047dc5106e8712844c6e2fc3402a7fb50302972c` |
| `image_cmn_o_direct_169.uxc` | 1,229,312 | `770e377d7ce5721126d992e1fbbcbaa1eda74e032655d570acfc8db81b232fa8` |

Tools: `pyelftools 0.33`, `capstone 5.0.9`, `unicorn 2.1.4`, `tests/test_uxcscn_x1c_flags.py`.

## 2. `uxd\x07` `flags` Bitfields and Pixel-Format Tables (`libObj.so`)

| Address | Function | Decoded Operation |
| --- | --- | --- |
| `0x007a2630` | `uxd_flags_codec(const u32 *flags)` | `(flags >> 28) & 7` (bits 30:28) -> `tbb` codec/dispatch index `0..7` at `0x007a524c` |
| `0x007a263e` | `uxd_flags_fmt_idx(const u32 *flags)` | `(flags >> 16) & 0x3f` (bits 21:16, checked `<= 5` at `0x007a51ee`) |
| `0x007a264a` | `uxd_flags_bit27(const u32 *flags)` | `(flags >> 27) & 1` (`0x08000000`), unpacked into `[meta+0x0c] |= 1` at `0x007a27de` |
| `0x007a2656` | `uxd_flags_bit26(const u32 *flags)` | `(flags >> 26) & 1` (`0x04000000`), unpacked into `[meta+0x0c] |= 2` at `0x007a27ee` |
| `0x007a2662` | `uxd_flags_subfmt(const u32 *flags)` | `(flags & 0x4f00) >> 8`, stored at `[meta+0x0e]` when `bit 26` is set |
| `0x007aa798` | `uxd_fmt_bpp(u32 fmt_idx)` | Reads `u8` from `0x00fe3e3b[fmt_idx]`: `[2, 4, 4, 2, 1, 3]` bytes/pixel |
| `0x007aa7a8` | `uxd_fmt_gpu_id(u32 fmt_idx)` | Reads `u32` from `0x00fe3e44[fmt_idx]`: `[7, 1, 5, 4, 8, 3]` Sugilite GPU pixel format IDs |

### 2.1 `0x007a517c` (`tbb` dispatch at `0x007a524c`)

- When `uxd_flags_codec == 0` (`0x80000000`, e.g., `image_cmn_o_direct_169.uxc` `640x480` = `614,400` B = `640 * 480 * 2`): dispatches to `tbb[0]` (`0x007a5258`), passing raw dimensions, `stride = width * bpp`, `gpu_fmt = fmt_table[fmt_idx]`, and stream to `[r6+0x34] vtable+0x18`.
- When `uxd_flags_codec in {4, 5, 6, 7}` (`0xe0000000`, `0xe8000000`, `0x60000000`): dispatches to `tbb[4..7]` (`0x007a52a6` -> `[r6+0x34] vtable+0x18` compressed image path).
- When `uxd_flags_codec == 1` (`0x007a5274`) or `3` (`0x007a527e`): calls `[r6+0x34] vtable+0x04` with `r1 = 0x80` or `0x81`; `2` (`0x007a528e`) logs an error at line `0x155` and returns `0`.

### 2.2 Corpus Flag Inventory and Unicorn Replay

Scanning all 8 `image_*.uxc` files shows four valid `flags` values (`0x80000000`, `0xe0000000`, `0xe8000000`, `0x60000000`). In `image_DSC_Entry_Only_169.uxc`, `image_DSC_Only_169.uxc`, `image_DSLR_Only_169.uxc`, and `image_cmn_169.uxc`, entries with `0xe8000000` (`bit 27 = 1`) have `size = 65538` (`0x00010002`) and `data_off in {0, 1}` (shared/alias descriptor entries).

Replaying `0x007a2630`, `0x007a263e`, `0x007a264a`, `0x007a2656`, `0x007aa798`, and `0x007aa7a8` in Unicorn 2.1.4 against `libObj.so` (`0` stubs):
- `0x80000000` -> `codec=0, fmt_idx=0, bit27=0, bit26=0, bpp=2, gpu_fmt=7`
- `0xe0000000` -> `codec=6, fmt_idx=0, bit27=0, bit26=0, bpp=2, gpu_fmt=7`
- `0xe8000000` -> `codec=6, fmt_idx=0, bit27=1, bit26=0, bpp=2, gpu_fmt=7`
- `0x60000000` -> `codec=6, fmt_idx=0, bit27=0, bit26=0, bpp=2, gpu_fmt=7`
- `fmt_idx=0..5` -> `bpp=[2, 4, 4, 2, 1, 3]`, `gpu_fmt=[7, 1, 5, 4, 8, 3]`.

## 3. Shard Update and Open Boundary

All 8 containers in `docs/uxcscn-map/shards/X1C_image_icon_atlases.json` move `LOCATED -> DECOMPILED` (`E3500008`). End-to-end `/dev/ldec` `ioctl` decompression of the `codec=6` LZ77 payloads and GPU texture upload remain open for `SPEC_READY`.
