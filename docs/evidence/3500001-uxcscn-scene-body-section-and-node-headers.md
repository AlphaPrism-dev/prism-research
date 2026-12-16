# E3500001 — Scene-body section word and node headers across the ILCE-6400 `.uxc` corpus

- **Date:** 2026-12-12
- **Target:** ILCE-6400 2.00 `nflasha15_unpacked/share/app/*.uxc`: 228 containers (220 `uxc\x07` + 8 `uxd\x07`), read through the `libObj.so` offset-table contract (E0513, E0857; `libObj.so` SHA-256 `60ffd2b0f31f4bc139a7c13a4f62c25cdeb6a531ad5ef35df48471e6e36e88b1`).
- **Method:** `tools/research/uxc_scene_scan.py` (new) parses every valid entry whose first word is a `0x7e` scene resource, bounds each record by the next valid entry offset, and measures the body fields listed below. Exact command:
  `python -m tools.research.uxc_scene_scan --app-dir "firmware/extracted_Update_ILCE6400V200/firmware.tar_unpacked/0700_part_image/dev/nflasha15_unpacked/share/app" --out artifacts/analysis/uxcscn-scan/report.json --detail`
  Full per-record JSON: `artifacts/analysis/uxcscn-scan/report.json` (untracked). Static only; no camera contact.
- **Labels:** [C] observed. [I] inference.

## Observed

- [C] 183 of the 228 containers carry `0x7e` records: **1,539 scene records** in total (`master_camera.uxc` has the most, 294). Every scene header stores body offset `0x38` at `+0x1c` (1,539/1,539; the report's `scene_header.body_offsets` aggregates this as `{"0x38": 1539}`).
- [C] Every scene body starts with a zero word, then a four-field section word `[u8 A][u8 B][u16 big-endian C]` (1,539/1,539 have the leading zero). `A` spans `0..83`: `A = 0` in 19 records, `A = 1` in 202, `A >= 2` in 1,318. For every record with `A >= 1`, `B == 2*A + 1` exactly (1,520/1,520; the comparison is not truncated to 8 bits).
- [C] `C == 2*A + 0x2e` in only 844/1,539 records, so `C` is an independent field, not a derived size: all 19 `A = 0` records and all 202 `A = 1` records miss it, as do 474 of the 1,318 `A >= 2` records.
- [C] `C` is a body offset only in the `A >= 2` shape: `C + 20 <= body size` in 1,318/1,318 of them, and the 20 bytes at `C` parse as `[u32 word0][u32 word1][u32 word2][u32 word3][u16 big-endian child_count]`. The names `type`/`instance` used by the tool are provisional labels, not decoded meanings. `word3` is zero in 1,259/1,318, and `child_count` fits the bytes remaining after the header in 1,307/1,318 (range 1..262); the other 11 are counted in the node totals but not interpreted.
- [C] The node words are not unique noise: the 1,318 nodes have **95 distinct `word1` values** and **280 distinct `word2` values**, including the 11 nodes above. The most frequent `word1` is `0x169a28b3` (534 nodes), then `0x5f07f17d` (226), `0x43c8f9bb` (101), `0x1a5a41f5` (77), `0x76f0b37a` (57).
- [C] For `A = 1`, `C` is out of the body in 190/202 records (only 12 are in bounds), and those 12 do not carry a zero `word3` or a sane child count. `A = 1` is therefore not a node record.
- [C] Aligned little-endian `res_id` words are rare inside scene bodies: exactly 1 reference in 1,539 bodies (`0x7e020001` at body offset `0x10` of `viewIroiroCon.uxc` record `0x7e0da023`). Three further byte matches at unaligned offsets are not word references and are excluded by the aligned scan. Scene cross-references are not stored as bare `0x7e...` words in the body.
- [C] A heuristic search for four consecutive big-endian `u16` values inside `1024x768` finds 4,556 in-bounds tuples in 1,516 records. This is a search space only; no tuple is shown to be a rectangle.

## Answer

[I] A scene body is a shaped record, not an opaque blob: `A` selects the shape. `A = 0` is an empty form, `A = 1` is a non-node form whose `C` is not a body offset, and `A >= 2` is a node form whose header sits at `C` and carries two opaque 32-bit words plus a child count. `B = 2A + 1` is a derived size field for all non-empty forms. The two node words are stable across files, but their meaning and hash function are not identified, and no child stream, rectangle, or touch target has been decoded yet.

## Not answered here

- **Child stream and property semantics:** the bytes after the 20-byte node header are not decoded. The 59 nodes with a non-zero fourth word are not yet explained.
- **Rectangle / touch-target extraction:** needs the `LayoutConverter` control flow or a runtime trace; the in-bounds `u16` tuples above are not evidence of a rectangle.
- **Cross-body comparison:** only the ILCE-6400 extraction is populated in this worktree; the ILCE-7M3 4.04 and ILCE-7C 2.03 updater trees were not unpacked here, so the cross-body question is not attempted.

## Shard update

Map claims UXC08–UXC11 in `docs/map/sources/uxcscn.toml` reference the X2A/X2B/X2C scene-record containers with E3500001. No shard JSON under `docs/uxcscn-map/` was edited and no container state changed there: the body section word and node header shape are measured, while the child stream, rectangle semantics and cross-body comparison remain open.
