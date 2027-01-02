# Unpacking the ILCE-6400 2.00 updater offline

How to go from Sony's public `Update_ILCE6400V200.exe` to the firmware partitions without
writing to a camera. The updater build is **`8.2.5.7`** (`38111_03.2019052701`); a captured
`8.2.6.0` flash dump differs (see [A6400_FW200_SUBBUILDS.md](A6400_FW200_SUBBUILDS.md)).

Input identity used here: 314,230,712 B, SHA-256
`ea460cbec5f8b62119630f0a653eeca4f4ffad887670e60c0fd9c0345e6b30a6`.

> Firmware is Sony's. Never commit it, its extracts or its decrypted contents. `firmware/`
> is git-ignored; keep everything there.

## Option A: the fwtool path

Requires a `ma1co/fwtool.py` checkout at the repository root (`fwtool.py/`, git-ignored), plus
`pycryptodomex` and `pyyaml`:

```bash
python -m tools.research.unpack_firmware "path/Update_ILCE6400V200.exe"
```

It finds the UFU container in the `.exe`, writes `firmware_extracted.dat` and runs
`fwtool.py unpack`.

## Option B: without fwtool (used for these notes)

### 1. Extract the UFU/DAT payload

```bash
python -m tools.research.sony_updater_payload "path/Update_ILCE6400V200.exe" firmware/payload
```

It walks the `89 55 46 55 0D 0A 1A 0A` chunk container (`DATV`, `PROV`, `UDID`, `FDAT`,
`SDAT`, `DEND`) and never decrypts or executes anything. For PackMan updaters it inverts the
`MSCF` cabinet instead.

### 2. Take the FDAT chunk

```python
import struct, pathlib
src = pathlib.Path("firmware/payload/Update_ILCE6400V200.ufu")
dst = src.with_suffix(".fdat")
data = src.read_bytes()
pos = 8
while pos + 8 <= len(data):
    size, tag = struct.unpack_from(">I4s", data, pos)
    if tag == b"FDAT":
        dst.write_bytes(data[pos + 8:pos + 8 + size])
        print("FDAT", size)
        break
    pos += 8 + size
```

### 3. Decrypt and list the firmware tar

The CXD90045 FDAT scheme is implemented in
`research/zve10/research/firmware/fdat_decrypt.py` (AES-128-ECB/ CBC blocked scheme,
per-block checksums). It needs `pycryptodome`:

```bash
python research/zve10/research/firmware/fdat_decrypt.py firmware/payload/Update_ILCE6400V200.fdat \
    --out firmware/extracted_Update_ILCE6400V200 --payload --list
```

The decoder validates the `UDTRFIRM` header, the per-block checksum and the CramFS magic;
a wrong key or a truncated package fails loudly instead of producing plausible garbage.

### 4. Extract partitions

```python
import tarfile, pathlib
src = pathlib.Path("firmware/extracted_Update_ILCE6400V200/fdat_payload.bin")
out = pathlib.Path("firmware/extracted_Update_ILCE6400V200/firmware.tar_unpacked")
out.mkdir(parents=True, exist_ok=True)
with tarfile.open(src) as tf:
    tf.extractall(out)
```

`0700_part_image/dev/nflasha15` is ext2, `nflasha3` is FAT; a 7-Zip-capable extractor
(`7z x`) unpacks them read-only.

## Verify the result

| File | 8.2.5.7 identity |
| :--- | :--- |
| `lib/libObj.so` | 20,860,436 B, `60ffd2b0…` |
| `lib/libmpr.so` | 12,740,352 B, `40a86215…` |
| `lib/viewUnified2.so` | 11,530,552 B, `1e2867b6…` |
| `lib/libInfraFsys.so` | 411,548 B, `75f24fd0…` |
| `bin/im.elf` | 21,868 B, `866729eb…` |
| `nflasha3_unpacked/av-cam.bin` | 16,674,456 B, `90d515cf…` |

Compare with `tools/fw_profiles/profiles/ilce6400-fw200-8257.json`.

## Boundaries

- No camera access, no flashing, no USB: this is file work only.
- No adapter or lens firmware is part of this workflow.
- The public updater is not the captured `8.2.6.0` build; do not mix their addresses.
