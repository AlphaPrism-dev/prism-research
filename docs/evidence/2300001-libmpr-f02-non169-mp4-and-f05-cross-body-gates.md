# E2300001 — `#libmpr` F02 Non-16:9 MP4 (`tkhd`/`avc1`) & F05 Cross-Body Gate Signatures

- **Status:** Verified offline via Capstone (`ARM Thumb-2`), Unicorn 2.1.4 (`UC_MODE_THUMB`), `tests/test_libmpr_non169_mp4.py` (`2/2 OK`), and cross-body PIC signature scan (`artifacts/analysis/libmpr/cross_body_scan.json`).
- **Inputs:**
  - `ILCE-6400 2.00` (`8.2.6.0`) `libmpr.so` (`12,740,352` B, SHA-256 `40a86215a4a03d30...`)
  - `ILCE-6400 2.00` (`8.2.5.7`) `libmpr.so` (`12,740,352` B, SHA-256 `40a86215a4a03d30...`, byte-identical)
  - `ILCE-7M3 4.04` `libmpr.so` (`12,516,292` B, SHA-256 `16b0260a33748838...`)
  - `ILCE-7C 2.03` `libmpr.so` (`13,020,716` B, SHA-256 `1ea528de5f459ea9...`)

## 1. F02 — Non-16:9 MP4 `tkhd`/`avc1` & Gate A/B Contracts (`tests/test_libmpr_non169_mp4.py`)

- **Gate A (`+0x87F6AC`):** Thumb-2 `tbb [pc, r0]` switch for `r0 <= 0xc`.
  - **Unicorn replay:** `enum=5` returns `(1, 720, 480)`; out-of-range `enum=13` fails closed returning `(0, 0, 0)`.
- **Gate B (`+0x272570`):** `0xd8`-byte (`18 × 12`-byte) `(u16 w, u16 h, u8 fmt)` allowlist; rejects non-16:9 `(3240, 2160)` unless hooked/patched.
- **`avc1` box serializer (`+0x86F1EC`):** Reads `s16` width (`[r0+0x10]`) and height (`[r0+0x12]`) and serializes big-endian `avc1` sample entry via `0x85CD82`.
  - **Unicorn replay:** Both `(3240, 2160)` and `(1620, 1080)` serialize cleanly to `34`-byte stream with exact big-endian `(width, height)` at bytes `16..20`.
- **`tkhd` box serializer (`+0x836FA4`):** Writes `0x60`/`0x54`-byte `tkhd` atom with Q16.16 `(width, height)`.

## 2. F05 — Cross-Body PIC Signature Propagation (`artifacts/analysis/libmpr/cross_body_scan.json`)

| Body | SHA-256 (16) | `gate_A` | `gate_B` | `avc1_box` | `tkhd_box` |
|---|---|---|---|---|---|
| `ILCE-6400 2.00 (8.2.6.0)` | `40a86215a4a03d30` | `0x87f6ac` | `0x272570` | `0x86f1ec` | `0x836fa4` |
| `ILCE-6400 2.00 (8.2.5.7)` | `40a86215a4a03d30` | `0x87f6ac` | `0x272570` | `0x86f1ec` | `0x836fa4` |
| `ILCE-7M3 4.04` | `16b0260a33748838` | `0x85d798` | `0x26d8c8` | `0x84d130` | `0x817914` |
| `ILCE-7C 2.03` | `1ea528de5f459ea9` | `None` (differs) | `None` (differs) | `0x893490` | `0x85d2c4` |

- **Remaining gap:** Runtime MP4 container patching (`tkhd`/`avc1` + Gate A/B) and `ILCE-7C 2.03` `gate_A`/`gate_B` relocation + physical playback verification remain open.
