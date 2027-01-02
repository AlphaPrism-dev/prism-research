# E2800005 — DSC-ZV1 (ZV-1) 2.01: offline `config_start_param_avc`, `create_ch`, `Sequence_Movie` APL0 bypass, `EC_GAMMA`, DCV PSF tables, and `IMX373E` geometry map

Date: 2027-01-01. Scope: **offline only** (static binary verification and Cortex-A5 Thumb-2
Unicorn execution on unmodified `Update_DSCZV1V201.exe` extracted files). Zero physical
camera, USB, Wi-Fi, or SD card access.

## 0. What changes, in one paragraph

Offline analysis of `DSC-ZV1 2.01` `av-cam.bin` (`48db9510…`, `ORIL v4` @ `0x635C6000`,
data section VA `0x6459C080`, size `0xB9C5C`) establishes the complete static table set
required for `Cine422` (4K `High 10` 4:2:0, 4K `High 4:2:2` 10-bit All-Intra, 4K `High 4:2:2`
8-bit, HD `High 4:2:2` 10-bit @ 100M) and `BitrateBoost` (150 / 200 / 240 Mbps + GOP):
`config_start_param_avc` row 0 sits at `VA 0x63E9B4EC` (`PA 0x03E9B4EC`, stride `0x64`),
`create_ch` sits at `VA 0x63E9FE8C` (4K rows `0..5`) and `VA 0x63EA001C` (HD rows `10..14`,
stride `0x28`), and all 11 encoder rows and 11 `create_ch` rows match the `ILCE-6400` /
`ILCE-7C` / `ILCE-7M3` / `ILCE-7RM4A` stock byte layout 100%, alongside the same 23 stock
`High 4:2:2 10-bit` (`prof=0x7A`, `ch=2`, `bd=1`) rows starting at row 43 (`0x63E9C5B8`).
The `Sequence_Movie` APL0 bypass sits at `VA 0x639419F2` (`PA 0x039419F2`, Unicorn-verified),
`EC_GAMMA` (U32) sits at `VA 0x63EB4B60` (`PA 0x03EB4B60`), the movie DCV PSF tables in
`/usr/sabin/` are hash-pinned, and `IMX373E` 20MP 3:2 (`5472×3648`) and 4K 16:9
(`5472×3080` / `5472×3078`) geometry tables are located.

## 1. Inputs

| file | bytes | SHA-256 |
| --- | ---: | --- |
| `nflasha3_unpacked/av-cam.bin` (`ORIL v4` @ `0x635C6000`) | 17,410,440 | `48db9510ba1ae2e21b68b2db932755de1e6b83c47f6be084e18eddacd85912aa` |
| `nflasha15_unpacked/sabin/dcv_psf_table_movie_4k.bin` | 95,592 | `ff7add79c6eff0a606589a00f93bcb3de40420969642ccdb976735976304d2fe` |
| `nflasha15_unpacked/sabin/dcv_psf_table_movie.bin` | 95,592 | `6cf0c0ab3e56fd4daf25de91cd146a3dfd89cf317f56a2c0c95bd3debd1bbe92` |
| `nflasha15_unpacked/sabin/dcv_psf_table_still.bin` | 493,456 | `75077f8ce1f6366c02487cf460fe98b1bb24ed47a3ffb67b3ae73df46aa30650` |
| `nflasha15_unpacked/sabin/dcv_psf_table_dualrec.bin` | 493,456 | `858667af40b3876260213290f5dde2c904f20454226c63f35a3932727d2337c6` |
| `nflasha15_unpacked/sabin/sa_dcv.bin` | 18,564 | `2bb2f15f77f989286eb2069be9d948e97ab3156dd66840f8769322544e00e1a7` |

## 2. `Cine422` & `BitrateBoost` encoder tables (`av-cam.bin`)

| symbol / table | VA | PA | layout & verification |
| --- | --- | --- | --- |
| `ORIL` header (`+0xB8` / `+0xBC`) | `0x635C6000` | `0x035C6000` | `ORIL v4`, `data_va = 0x6459C080`, `data_sz = 0x000B9C5C` |
| `config_start_param_avc` row 0 | `0x63E9B4EC` | `0x03E9B4EC` | Stride `0x64`; 4K rows `0..5` (`PROF_4K_STK` `64 33 01 00 05 07`, `W100` on rows `0, 1, 4`) & HD rows `10..14` (`PROF_HD_L42`/`L41`, `W50`) 100% byte-exact |
| Stock `High 4:2:2 10-bit` rows (`prof=0x7A`) | `0x63E9C5B8` (row 43+) | `0x03E9C5B8` | **23** stock rows (`prof=0x7A`, `ch=2`, `+0x28=1`), matching `PXW-Z90` / `ILCE-6400` ([E0815](0815-a6400-cxd90045-10bit-pre-imola-donor-audit.md)) |
| `create_ch` 4K (`rows 0..5`) | `0x63E9FE8C` | `0x03E9FE8C` | `row0 + 0x49A0`, stride `0x28`; all 6 rows match `CH_STK` (`00 01 01 03 05 07`, `w0=0x03010100`, `w1=0x01000705`) |
| `create_ch` HD (`rows 10..14`) | `0x63EA001C` | `0x03EA001C` | `row0 + 0x4B30`, stride `0x28`; all 5 rows match `CH_STK` (`00 01 01 03 05 07`) |
| `Sequence_Movie` APL0 bypass | `0x639419F2` | `0x039419F2` | Unique 8-byte match `01 3b 04 2b 1a d8 e5 4b` → `00 2b 1b d0 01 23 17 e0` |
| `EC_GAMMA` (U32) | `0x63EB4B60` | `0x03EB4B60` | Unique 1-of-1 match for U32 `GAMMA_STOCK` (`0x1500, 0x2100, 0x29c0, ...`) |

### Unicorn verification of `Sequence_Movie` APL0 bypass (`0x639419F2`)

Executed `0x639419F2` in `UC_ARCH_ARM | UC_MODE_THUMB` on unmodified `DSC-ZV1 2.01` `av-cam.bin`
with the 8-byte patch `00 2b 1b d0 01 23 17 e0` (`cmp r3, #0; beq 0x63941a2e; movs r3, #1; b 0x63941a2a`):

- `r3_in = 0` → `PC = 0x63941A2E`, `r3 = 0`
- `r3_in = 1, 2, 5` → `PC = 0x63941A2A`, `r3 = 1`

## 3. `IMX373E` sensor geometry table anchors (`av-cam.bin`)

Static search for `IMX373E` (`5472×3648` 3:2 20MP full-gate vs `5472×3080` / `5472×3078` 16:9 4K)
dimensions locates candidate mode/descriptor tables:

- `5472×3648` (`u16` pairs): `0x63E717B4`, `0x63E717C8`, `0x63E717DC`, `0x63E7185C`, `0x63E71870`, `0x63E71CF4`
- `5472×3648` (`u32` pairs): `0x63EA5A14`, `0x63EA5A6C`, `0x63EA5AC4`, `0x63EA5B1C`, `0x63EA5B98`
- `5472×3080` (`u16` pairs): `0x63E785F4`, `0x63E78608`, `0x63E7861C`, `0x63E7869C`, `0x63E786B0`
- `5472×3078` (`u16` pairs): `0x63E95384`, `0x63E953D4`, `0x63E9554C`, `0x63E9560C`, `0x63E9575C`, `0x63E95770`

## 4. Boundaries

- **Offline only:** No physical ZV-1 recording, Mod Loader v2 deployment, or QEMU `sony-zv1`
  boot was performed.
- **Still open for ZV-1:**
  - `AlphaPrism-dev/devices` identity PR for `DSC-ZV1 2.01`
  - `AlphaPrism-dev/prism-loader` Mod Loader v2 hook table for `DSC-ZV1 2.01`
  - Runtime `YC` mode pool/comp words and `Movie NR` (`CamShadow` / `BK4`) addresses (for
    the optional 1080p APL0-bypass and Movie NR features of `Cine422`)
  - Full `IMX373E` sensor `reglist` / `FE` / `S-Ele` mapping (for vertical 3:2 Open Gate
    beyond the 1-site `SyncRCCalc` crop in [E2800003](2800003-dsc-zv1-offline-profile-and-usb-identity.md))
