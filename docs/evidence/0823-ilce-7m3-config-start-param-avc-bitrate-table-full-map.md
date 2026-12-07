# E0823 — ILCE-7M3 4.04: the `config_start_param_avc` bitrate table, mapped in full, and the 4K 100M→200M raise

Date: 2026-12-01.

**Provenance.** The table extent, layout and record values were decoded by static struct-reading
of the public ILCE-7M3 `4.04` `av-cam.bin`, SHA-256
`e1b0f84e8323005a34b43de6dd0083fca712d2c654f0d9716512e0a54631bbe7` (the image this repository's
[`avcam-map-a7m3`](../avcam-map-a7m3/avcam_progress.md) map uses). The camera result (`C0171`) was
produced on the owner's own `ILCE-7M3` by the external fork
[`slicey64/a7iii`](https://github.com/slicey64/a7iii) (`GPL-3.0`) through its own `/dev/mem`
transport, which is outside this repository's camera authorization (see
[E0822](0822-ilce-7m3-hd-comp0-422-1080p-port-three-missing-imola-patches.md) §Provenance). Facts
only; no `GPL-3.0` prose copied.

## 0. What changes, in one paragraph

The AVC movie-mode parameter table (`config_start_param_avc`) occupies **`0x63e34054 .. 0x63e35a1b`**:
**66 records** at a fixed **`0x64`-byte (100-byte)** stride, indexed by the resolution / fps /
profile the UI selects. The per-record bitrate words are **table-driven with no software
level/`MaxBR` clamp** — stock 1080p High@L4.2 rows already ship a 120 Mbps peak, well above
L4.2's nominal ceiling. That is the firmware-side reason the 4K 100M→200M raise works: it is a
value edit of the existing 97/100 4K rows, not a new mode (clip `C0171`, measured ~193 Mbps,
clean). The same mechanism makes the 1080p 50M→100M "quick port" a value edit of known rows.

## 1. Table location and record layout

- **Extent:** `0x63e34054 .. 0x63e35a1b`, 66 records, stride `0x64`.
- Reached through a computed base pointer (no clean PC-relative literal to `0x63e34054`).

Little-endian record fields (`*` = cross-checked against known modes; others inferred):

| off | meaning | notes |
| --- | --- | --- |
| `+0x00` | record type tag | always `4` |
| `+0x04`\* | resolution `(height<<16)\|width` | `0x08700f00` = 3840×2160; `0x04380780` = 1920×1080; `0x02d00500` = 1280×720; `0x021c0780` = 1920×540 |
| `+0x14` | mode id | 2, 4, 5, 6, 11, 12, 13, 14, 15, 17 |
| `+0x20`\* | frame-rate code | low byte = fps (`0x1e`=30, `0x18`=24, `0x3c`=60, `0x78`=120, `0xf0`=240); upper bytes carry S&Q / region flags |
| `+0x24`\* | H.264 profile/level | byte1 = `profile_idc` (`0x64`=100 High, `0x7a`=122 High 4:2:2); byte2 = `level_idc` (`0x33`=5.1, `0x2a`=4.2, `0x29`=4.1, `0x28`=4.0) |
| `+0x38`\* | target (avg) bitrate | Mbps = `raw / 15625` |
| `+0x3c` | target RC/scale word | 6 or 7 |
| `+0x40`\* | peak (max) bitrate | Mbps = `raw * 8192 / 1e6` |
| `+0x44` | peak scale word | 4 or 5 |
| `+0x48` | CPB / HRD buffer | unit not pinned; scales with peak |

Scale anchor: the 4K-100M row reads target `0x00172068` → **97.0** and peak `0x00002fae` →
**100.0**.

## 2. Complete mode map (66 records, grouped)

| resolution | profile | level | target Mbps | peak Mbps | records |
| --- | --- | ---: | ---: | ---: | ---: |
| 3840×2160 | High | 5.1 | 97 | 100 | 6 |
| 3840×2160 | High | 5.1 | 57 | 120 | 6 |
| 1920×1080 | High | 5.1 | 97 | 100 | 2 |
| 1920×1080 | High | 5.1 | 57 | 120 | 2 |
| 1920×1080 | High | 4.2/4.1 | 50 | 120 | 7 |
| 1920×1080 | High 4:2:2 | 4.2/4.1 | 47 | 100 | 7 |
| 1920×1080 | High | 4.1 | 39 | 80 | 1 |
| 1920×1080 | High 4:2:2 | 4.2/4.1 | 33 | 70 | 5 |
| 1920×1080 | High | 4.2/4.1 | 24.5 | 104 | 7 |
| 1920×1080 | High | 4.1 | 20.5 | 104 | 1 |
| 1920×1080 | High | 4.0 | 15.5 | 128 | 4 |
| 1920×1080 | High | 4.0 | 12 | 102 | 1 |
| 1920×1080 | High 4:2:2 | 4.1 | 3 | 100 | 3 |
| 1920×540 | High 4:2:2 | 4.1 | 47 / 33 / 3 | 100 / 70 / 100 | 6 |
| 1280×720 | High | 5.1 | 97 / 57 / 50 | 100 / 120 / 120 | 6 |
| 1280×720 | High 4:2:2 | 4.1 | 47 | 100 | 2 |

The 1920×540 and 3 Mbps rows are the interlaced / proxy sub-modes; the repeated 4K rows are the
29.97 / 25 / 23.98 fps + region variants.

## 3. Findings that matter

1. **4K tops out at 100M natively** (97/100, High@L5.1) — there is no stock 4K row above 100M, so a
   higher-bitrate 4K is a value edit of the existing rows. L5.1 High has roughly 300 Mbps of VCL
   headroom, so ~200 Mbps is within hardware throughput; that matches `C0171`.
2. **`level_idc` does not clamp bitrate.** Stock 1080p High@L4.2 rows already ship a 120 Mbps peak,
   far above the nominal L4.2 ceiling. The encoder writes whatever the table says; the ceiling is
   hardware throughput, not a software level/`MaxBR` check.
3. **Stock firmware already carries High 4:2:2 (`profile_idc` 122) rows** (the 47/33/3 Mbps rows),
   so IMOLA's 4:2:2 capability is in Sony's own tables — the `hd_comp0` 4:2:2 chroma routing
   ([E0822](0822-ilce-7m3-hd-comp0-422-1080p-port-three-missing-imola-patches.md)) relies on an
   existing capability, not a forced one. Profile 122 is 8-bit 4:2:2; profile 110/244 (High 10 /
   High 4:2:2 Intra 10) do **not** appear, consistent with the 8-bit producer
   ([E0824](0824-ilce-7m3-10bit-internal-video-is-architectural-8bit-yc-sizer.md)).

## 4. The 4K 100M→200M raise (clip `C0171`)

The six 4K rows (target `0x00172068` / peak `0x00002fae`) were raised to `0x002E40D1` /
`0x00005F5D` = 194 / 200. The recording measured ~193 Mbps and was clean on the owner's camera.
This is a value edit of the existing 97/100 rows, not a new mode.

## 5. The 1080p 50M→100M candidate (not run)

The 1080p-50M row bases (target `+0x38`, peak `+0x40`, CPB `+0x48`):

```
idx10 0x63e3443c  idx11 0x63e344a0  idx12 0x63e34504  idx13 0x63e34568  idx14 0x63e345cc
idx22 0x63e348ec  idx23 0x63e34950
```

Stock: target `0x000bebc1` (50.0), peak `0x00003937` (120.0). The peak headroom already exists
(120 Mbps), so raising only the target toward ~100 is the conservative edit. Not run on a camera.

## 6. Observation, inference and limits

- **Observed (offline):** the extent, stride, record layout and the grouped mode map above, decoded
  against `e1b0f84e…`.
- **Observed (external fork, camera):** the 4K raise records ~193 Mbps cleanly (`C0171`).
- **Inference:** that every record field beyond those marked `*` carries the meaning listed; the
  CPB unit is not pinned.
- **Not done here:** no harness or QEMU replay of the raise; the 1080p raise is untested; no claim
  about bodies other than this `4.04` image.

## 7. Dependent implementation

Documentation only. Candidate source for a future `ilce_7m3` encoder/bitrate note in
[`docs/avcam-map-a7m3/`](../avcam-map-a7m3/shards/S2D_codecs_raw_aif.json). No `README.md` status
label is claimed (external-fork transport; see E0822 §5).

## 8. Next boundary

- Pin the `+0x48` CPB/HRD unit and the `+0x3c`/`+0x44` scale words.
- QEMU replay of the 4K raise inside the authorized harness.
- Run the 1080p 50M→100M target edit and record the result.
