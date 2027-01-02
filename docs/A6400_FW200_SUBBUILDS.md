# ILCE-6400 FW 2.00: two sub-builds (`8.2.5.7` and `8.2.6.0`)

Both builds report **FW 2.00** in `MENU -> Setup -> Version`, but they are different
Sony CE Linux builds with different files. Mods, hooks and addresses are build-specific.

## Identity

| Artifact | `8.2.5.7` (public updater) | `8.2.6.0` (captured layout) |
| :--- | :--- | :--- |
| System version (`nflasha7/version.txt`) | `38111_03.2019052701` | `38111_06.2021081003` |
| Kernel build | updater `vmlinux.bin` | 2021-08-10, `dic-build-scm-348` |
| `im.elf` | 21,868 B, `866729eb…` | 21,820 B, `ab7eed01…` |
| `libObj.so` | 20,860,436 B, `60ffd2b0…` | 20,862,756 B, `e88b7e0f…` |
| `libmpr.so` | 12,740,352 B, `40a86215…` | 12,665,872 B, `bb31351c…` |
| `viewUnified2.so` | 11,530,552 B, `1e2867b6…` | 11,530,508 B, `fa534aa2…` |
| `libInfraFsys.so` | 411,548 B, `75f24fd0…` | 411,504 B, `0cc7cd1f…` |
| `av-cam.bin` | 16,674,456 B, `90d515cf…` | `dd8f8d0c…` (size not recorded) |
| `getMountAdapterType` | `viewUnified2.so+0x2aafe0` | `viewUnified2.so+0x2ada0c` |

Full per-file hashes live in `tools/fw_profiles/profiles/ilce6400-fw200-{8257,8260}.json`.

## There is no global shift

Porting an address from one build to the other with a single offset is wrong.

- Firmware-profile sites: 45 shared keys, 30 equal, 15 moved with **six distinct deltas**
  (`-0x78`, `-0x70`, `-0x60`, `-0x18`, `+0x940`, `-0xF480`).
- External 8.2.6.0 `libmpr` replay map (496 address rows): **nine region-constant deltas**
  (`-0x1428`, `-0xf480/-0xf478`, `-0x11b38`, `-0x11b58`, `-0x122c0/-0x122cc`, `+0xe0` for libc,
  and one `-0x1448` row).
- Even inside `libmpr`, the delta differs by region; `viewUnified2` uses another delta
  (`-0x2A2C` for the adapter-type getter).

## Practical rules

1. Read the build from `/proc/version` or `nflasha7/version.txt`, not from the menu version.
2. Never copy a `.mod` file between the two builds or between bodies.
3. Qualify every address with the record that states its build; `docs/avcam-map` mixes
   records from both (`meta` says `90d515cf`, some records analyze `dd8f8d0c`).
4. `0x644081f8` is an **8.2.5.7** address (E0769 input `90d515cf`); do not attribute it to
   8.2.6.0.
5. Treat deltas as per item, never per library.

## Evidence

- `tools/fw_profiles/profiles/ilce6400-fw200-8257.json` and `...-8260.json`
- E0740 (`getMountAdapterType` offsets), E4021 (LensData zero-site closure on `dd8f8d0c`)
- `docs/evidence/external-a6400-8260-libmpr-replay-map/address-map.tsv`

## Limits

No 8.2.6.0 binary is part of this repository. The 8.2.6.0 column is documented identity
only; nothing on that side can be re-measured offline without the owner's files.
