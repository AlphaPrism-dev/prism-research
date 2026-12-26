# E6400001. Locale changes the ILCE-6400 packaged QEMU image

2026-12-26. Offline, macOS arm64, Python 3.15.2, dosfstools 4.2,
mtools 4.0.50. The [packaged builder](../../tools/research/qemu_packaged_inputs.py)
now sets `LC_ALL=C.UTF-8` in the same child environment as `TZ=UTC`.

## Result

Rebuilding the [E0785](0785-qemu-f01-wbi-playback-capture-and-movie-flows.md) inputs from two
independently unpacked ILCE-6400 2.00 updaters produced the same eight
output files on both attempts. With the old builder and a C locale, only
the 2 GiB eMMC image differed from the archived reference. There were
**203 unequal bytes**, all in two FAT root directories.

| Image byte range examined | Partition | Unequal bytes | Affected names |
| --- | --- | ---: | --- |
| `0x0100c000..0x0100c13f` | `/setting` | 114 | `facedmy.bin`, `kemco.txt` |
| `0x0b40c000..0x0b40c0ff` | `/tmp` | 89 | `images`, `toprc` |

In the reference, the two files with extensions use case bits `0x18`
in byte 12 of their short entries. The extensionless names use `0x08`.
In the C locale each name occupies an extra UTF-16 entry followed by a
short entry with those bits cleared. The shifted entries also move the
directory record for `Backup.bin`. All cluster contents match.

With just the locale changed to `en_US.UTF-8` or `C.UTF-8`, the setting
partition matches the reference. Changing `MTOOLS_LOWER_CASE`,
`MTOOLS_NO_VFAT` or `MTOOLS_FAT_COMPATIBILITY` individually to 0 or 1
under `LC_ALL=C` left the mismatch in place. The UTC override and
`mkfs.fat --invariant -i 00000000` were already present.

The reverse direction also depends on the locale. The seeded SDHC
fixture exported `DCIM_/100MSDCF/DSC00001.JPG` under `LC_ALL=C` and
`DCIM/100MSDCF/DSC00001.JPG` under both UTF-8 locales. The original
test failed on the extra underscore. Running both `mdir` and `mcopy`
under the pinned locale preserves the requested path and JPEG bytes
even when the parent explicitly requests the C locale.

| Output | SHA-256 |
| --- | --- |
| Old image, C locale | `9cb138ce9e69ee5fcb4ce58a46f1d303acbe4279802bf2d7a0119981632cc5a2` |
| Old manifest, C locale | `07891bab9a2d0fa3ec39ab51b30c387107b9bc04ff64e71ef1016d671293fba8` |
| Reference and both new images | `62425b59ef1ed9f6590e277f827d9da24a6ff33be07bd637122b164141f72dd7` |
| Reference and both new manifests | `bd3f4e92010450e0c491a6f637e9750ebc886f97702186f53500dec6eaf9e148` |

## Inputs and setup

Use the 2019 ILCE-6400 2.00 package with `av-cam.bin` SHA-256
`90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e`.
Set `A` and `B` to separately extracted `firmware.tar_unpacked` directories.
Install the above tools on the host. Run the following in a fresh output
directory on the old revision `c9acb6dba70f9a00f52b0cf6ec4bd41a276883f4`
and again on this change. The first comparison differs on the old revision.

```sh
set -eu
out=$(mktemp -d)
LC_ALL=C python -m tools.research.qemu_packaged_inputs "$A" "$out/a"
LC_ALL=en_US.UTF-8 python -m tools.research.qemu_packaged_inputs "$B" "$out/b"
cmp "$out/a/manifest.json" "$out/b/manifest.json"
for path in "$out/a/"*; do cmp "$path" "$out/b/$(basename "$path")"; done
python -m unittest -q tests.test_qemu_packaged_inputs
python -m unittest -v tests.test_qemu_wbi_media_flows.QemuWbiMediaFlowUnitTests.test_sdhc_empty_seeded_and_corrupt_export
```

The SDHC test uses Pillow and mtools. In the new runs, `cmp` also matched each output against the archived
reference. These are constructed files for an emulator. This experiment
does not identify the on-camera filesystem or test other tool versions,
platforms, user mtools configuration files or body variants.
