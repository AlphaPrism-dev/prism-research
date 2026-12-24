# E3500002 — Complete `0x7e` scene node/property decode, Unicorn Q16.16 replay, and ILCE-6400 vs ILCE-7M3 UI rect extraction

- **Date:** 2026-12-12
- **Targets:**
  - `libObj.so` (ILCE-6400 2.00 updater, SHA-256 `60ffd2b0f31f4bc139a7c13a4f62c25cdeb6a531ad5ef35df48471e6e36e88b1`).
  - ILCE-6400 2.00 `share/app/*.uxc` (228 containers, 183 with `0x7e` scene records).
  - ILCE-7M3 4.04 `share/app/*.uxc` (251 containers, 206 with `0x7e` scene records).
- **Tools:** Capstone Thumb-2 (`0x005c21f0`, `0x005c24cc`, `0x005c7a80..0x005c7b88`), Unicorn 2.1.4 ARMv7-A VFPv3 (`0x005c21f0`), `tools/research/uxc_scene_decode.py`, `tests/test_uxc_scene_scan.py` (8/8 PASS). Static only; no camera contact.
- **Labels:** [C] observed. [I] inference.

## Observed

- [C] **Scene-body node offset table (`1,539 / 1,539` records):** Every `0x7e` scene body begins with `[u32 0][u8 A][u8 B][u8 0][u16 LE off_1 .. off_{A-1}]`. `A = 0` in `19` empty records; for all `1,520 / 1,520` non-empty records (`A >= 1`), `B == 2 * A + 1` and node `0` starts at `body + 4 + B`, with `A - 1` strictly monotonic little-endian `u16` offsets relative to `body + 4` (clarifying E3500001, which read `body[6..7]` as a big-endian `u16`).
- [C] **Node header & recursive property decoder (`libObj.so` `0x005c24cc`, `0x005c7a80..0x005c7b88`):**
  - Each node starts with a 14-byte header: `[u32 LE class_hash][u32 LE instance_hash][u32 LE style_or_parent_hash][u8 sub_flags][u8 prop_count]`, followed by `prop_count` properties `[u32 LE prop_id][u8 argc][typed_val * argc]`.
  - `0x005c24cc` dispatches value tags `0x00/0x04/0x11` (1B), `0x01/0x03/0x05/0x07` (2B), `0x02/0x06/0x08/0x0c/0x0d/0x10` (4B; `0x08` is Q16.16 signed fixed-point), `0x12/0x13` (8B), `0x0a/0x0b` (`u16 LE len` + string), `0x0e` (recursive 2-arg `Vector2`), `0x0f` (recursive 4-arg `Color`), and `0x80..0x94` (`u16 LE` table reference).
  - `0x005c7a80..0x005c7b88` extracts `Position` (`0x0422571b`, `Vector2`) and `Size` (`0x5580021f`, 2 scalars) and calls `0x005c21f0` (`vcvt.f32.s32` + `vmul.f32` by `1/65536`).
- [C] **Unicorn 2.1.4 ARM Thumb-2 + VFP verification (`0x005c21f0`):** Replaying original `libObj.so` `0x005c21f0` on `LayoutMaster_Menu.uxc` Q16.16 words returned exact IEEE-754 `float32`: `0x02800000 -> 640.0`, `0x01e00000 -> 480.0`, `0x01740000 -> 372.0`, `0x00000000 -> 0.0` (4/4 PASS).
- [C] **100% corpus decode & cross-body rect extraction (`artifacts/analysis/uxcscn-scan/decoded_scenes.json`):**
  - **ILCE-6400 2.00:** `183 / 183` scene containers, `1,539 / 1,539` records, `10,335 / 10,335` nodes, `9,131` extracted `(x, y, w, h)` widget rects, **`0` decode errors** (`292` distinct widget `class_hash` values; top: `0x169a28b3` 2,448, `0x5f07f17d` 1,694, `0x1a5a41f5` 923, `0x76f0b37a` 827).
  - **ILCE-7M3 4.04:** `206 / 206` scene containers, `1,619 / 1,619` records, `11,054 / 11,054` nodes, `9,815` extracted widget rects, **`0` decode errors** (`330` distinct widget classes).
  - **Cross-body comparison:** `176` shared scene containers (`127` byte-for-byte decoded identical, `129` rect-structure matched, `49` differing; `7` ILCE-6400-only, `30` ILCE-7M3-only).

## Shard & Map Update

- All `183` `0x7e` scene containers across `X2A`, `X2B`, `X2C`, and `X9R` are promoted to `DECOMPILED` with exact node/rect counts in `docs/uxcscn-map/shards/`.
- Remaining boundary: symbolic hash-to-class-name table (`class_hash` -> C++ `GEN_*` name) and `style_or_parent_hash` tree linkage remain open in `libObj.so` / `viewUnified2.so`.
