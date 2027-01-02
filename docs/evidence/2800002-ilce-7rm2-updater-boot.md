# E2800002 - ILCE-7RM2 4.01 boots from updater inputs on the external sony-a7r2 machine

2026-12-31 · frozencaviar · Sony Alpha 7R II · CXD90014 · External emulator evidence

The Windows update supplies the kernel, camera application and factory defaults
needed for a reproducible UC2 starting point. The external emulator adds a boot
stub, synthetic storage and replies for missing hardware. This record describes
that combination. It adds no CXD90045 profile or hardware qualification.

## Inputs checked offline

The [source snapshot](https://github.com/frozencaviar/a7r2-emulator/blob/b90534fca117a0366d30fa4b1df99122c4c9c8ef/STATUS.md) and [emulators PR 27](https://github.com/AlphaPrism-dev/emulators/pull/27)
identify the public implementation. The pinned revision is
`b90534fca117a0366d30fa4b1df99122c4c9c8ef`. All binary inputs stayed local.

| Input | Bytes | SHA-256 |
| --- | ---: | --- |
| `Update_ILCE7RM2V401.exe` | 274158784 | `257690fc2a8e3cc81cc0bfb257de89de3c4cd30c846526fba20c8ebfe2210cb8` |
| Embedded DAT at decimal offset 454002, length `0x0fd12cb0` | 265366704 | `4be43aa29547648bf247b18271b7fffb027b745d20a885170ed83e70c88ac2a3` |
| `nflasha3` kernel, `vmlinux.bin` | 3955840 | `7bd6240cc295c81f042e66f1d471916d4039cfed3e0435c706afbd88a0780c81` |
| `nflasha3` RTOS image, `av-cam.bin` | 13386980 | `a7ba80fca928a77c47d6b99c8f64660992d9f59f4a0852ead1d715aaa1e8b417` |

The kernel version string reads `3.0.27_nl-rt106`. The same release occurs in
the Beaune module's vermagic. USB identifiers remain unverified.

## Reproduce the offline checks

Use a clean checkout of [the external project](https://github.com/frozencaviar/a7r2-emulator/tree/b90534fca117a0366d30fa4b1df99122c4c9c8ef).
Follow [BUILD.md](https://github.com/frozencaviar/a7r2-emulator/blob/b90534fca117a0366d30fa4b1df99122c4c9c8ef/docs/BUILD.md) for QEMU 10.1.0 and the ARM guest helper.
The test suite requires the board executable and uses synthetic fixtures.
From its root, in a shell with the Python dependencies installed, run

```sh
export A7R2_QEMU="$PWD/qemu/build/qemu-system-arm"
"$A7R2_QEMU" --version
shasum -a 256 "$A7R2_QEMU"
python3 -B -m unittest discover -s tests -q
```

On macOS arm64 with Python 3.13.0 the clean source checkout initially lacked
the binary, so 26 tests errored before launching the board. Setting
`A7R2_QEMU` to the existing local release build gave **42 passes**. That
executable reported `10.1.0 (v10.1.0-dirty)` and SHA-256 `c5861ad674823954947a507a701f3296a6672c5ac18d398dde1d1dcf6668e53b`. The build
digest identifies this run only. The JPEG negative control deliberately
logs a failed decode before accepting a valid preview. The suite checks
that machine startup without the explicit high-level emulation opt-in fails.

## Reproduce the contributor's boot observation

The following is the published procedure, separate from the offline rerun.
Place the matching package in `firmware/`. Follow the [unpacker setup](https://github.com/frozencaviar/a7r2-emulator/blob/b90534fca117a0366d30fa4b1df99122c4c9c8ef/docs/RUN.md)
for ma1co's fwtool.py at `cdba742b73eed5981480c326aeb30033aabf0223`.
Use a fresh private workspace with no dump, previous profile or card.
The [unpacker](https://github.com/frozencaviar/a7r2-emulator/blob/b90534fca117a0366d30fa4b1df99122c4c9c8ef/tools/unpack_a7r2.py) treats the installer as data.

```sh
python tools/unpack_a7r2.py
dev=artifacts/fw/firmware.tar_unpacked/0700_part_image/dev
shasum -a 256 firmware/Update_ILCE7RM2V401.exe "$dev/nflasha3_unpacked_unpacked/vmlinux.bin" "$dev/nflasha3_unpacked_unpacked/av-cam.bin"
python - <<'PY'
from hashlib import sha256
from pathlib import Path
with Path("firmware/Update_ILCE7RM2V401.exe").open("rb") as f:
    f.seek(454002)
    data = f.read(0x0fd12cb0)
    assert len(data) == 0x0fd12cb0
    print(sha256(data).hexdigest())
PY
python tools/prepare_a7r2.py --synthetic
export A7R2_SYNTHETIC=CX79500_UC2
./tools/run_a7r2.sh -icount shift=1,sleep=off \
  -M still-capture=on,sd-uhs-u3=on \
  -global cxd90014-aif.lv-source=ramp
```

The [builder](https://github.com/frozencaviar/a7r2-emulator/blob/b90534fca117a0366d30fa4b1df99122c4c9c8ef/tools/synth_a7r2.py) uses 30 partition entries. The last
occupied end is `0x1b6c0000` within a `0x1e300000` logical image. Partitions
3, 5, 7, 15 and 16 use update data. Partition 4 is erased. Partition 2
contains two settings copies from the factory template. The guest flash
driver provisions virtual NAND. The [board model](https://github.com/frozencaviar/a7r2-emulator/blob/b90534fca117a0366d30fa4b1df99122c4c9c8ef/qemu-overlay/hw/arm/sony_a7r2.c)
uses four Cortex-A5 CPUs and 1 GiB DDR. The launcher opts into modeled
sub-controller replies, initial state and partial register behavior.

Confirm database creation with Enter. Check for the shooting UI over a moving
ramp. The pinned report documents a RAW and JPEG pair and playback in a new
process using the same virtual card. The original capture files stay private.
A useful negative control is a fresh card without that shot. The live ramp
alone cannot establish that the guest reopened an image.

## Scope and credit

No fresh full boot or physical capture was part of this offline rerun. UC2
defaults do not recover per-unit calibration. UHS negotiation here establishes
no factory clock, SDR104 support or measured card throughput. See the
[earlier SD study](0715-qemu-f01-playback-capture-uhs-mmio-and-kexec-prereqs.md)
for context. A useful independent replication would report the package digest,
region and a cold restart result with a fresh synthetic card.

The [source credits](https://github.com/frozencaviar/a7r2-emulator/blob/b90534fca117a0366d30fa4b1df99122c4c9c8ef/NOTICE.md) trace the board to Oein's A5000 work,
Kagander, voxivoid and the AlphaPrism A6000 contributors. André Domingues'
[A6000 builder](https://github.com/AlphaPrism-dev/emulators/blob/c73a6d0653abed745153dc603652f6c42a480364/emulators/a6000/tools/mknand_synth.py)
informed updater-only provisioning. Gimmer268 contributed ILCE-7RM2 research.
The 4.01 adaptation and test report are by frozencaviar.
