# E2000010 - ILCE-7RM2 4.01 stabilization replies and a single still exposure

2026-12-31 · frozencaviar · CXD90014 · Static checks, synthetic qtests and prior guest observations

A working reply to the stabilization controller and a completed photo need
different evidence. SIO4 carries the modeled stabilization exchange. SIO3
carries shutter traffic. The guest still needs image data, a completed write
and a readable file after these handshakes.

## Reproduce

Use [the public board](https://github.com/frozencaviar/a7r2-emulator/blob/b90534fca117a0366d30fa4b1df99122c4c9c8ef/qemu-overlay/hw/arm/sony_a7r2.c#L481-L544)
and [tests](https://github.com/frozencaviar/a7r2-emulator/blob/b90534fca117a0366d30fa4b1df99122c4c9c8ef/tests/test_a7r2_frontend.py#L162-L241) at
`b90534fca117a0366d30fa4b1df99122c4c9c8ef`. Build using the external
[build guide](https://github.com/frozencaviar/a7r2-emulator/blob/b90534fca117a0366d30fa4b1df99122c4c9c8ef/docs/BUILD.md). From that checkout run

```sh
export A7R2_QEMU="$PWD/qemu/build/qemu-system-arm"
python3 -B -m unittest discover -s tests -p 'test_a7r2_frontend.py' \
  -k test_sio4 -k test_caif -k test_still_path_irq -k test_idt_events \
  -k test_iif1 -k test_jpeg_preview -k test_craw2 -v
```

Seven tests passed on macOS arm64 with Python 3.13.0 and the local 10.1.0
release build, SHA-256 `c5861ad674823954947a507a701f3296a6672c5ac18d398dde1d1dcf6668e53b`. qtest drives virtual time without a running
camera CPU. A failed truncated JPEG decode is the intentional negative control.
There was no physical camera, firmware upload to an IBIS controller or NAND input.

## Independent firmware landmarks

For offline inspection, use the [extraction guide](https://github.com/frozencaviar/a7r2-emulator/blob/b90534fca117a0366d30fa4b1df99122c4c9c8ef/docs/RUN.md) and the
4.01 Windows package (SHA-256 `257690fc2a8e3cc81cc0bfb257de89de3c4cd30c846526fba20c8ebfe2210cb8`). Check the flat `av-cam.bin`
digest before assigning addresses. All addresses in this section refer to
Thumb instructions in that image, base `0x43541000`.

```sh
cd artifacts/fw/firmware.tar_unpacked/0700_part_image/dev/nflasha3_unpacked_unpacked
shasum -a 256 av-cam.bin
arm-none-eabi-objdump -D -b binary -m arm -M force-thumb --adjust-vma=0x43541000 \
    --start-address=0x43730990 --stop-address=0x437309da av-cam.bin
```

Expected SHA-256 is `a7ba80fca928a77c47d6b99c8f64660992d9f59f4a0852ead1d715aaa1e8b417`. The table gives additional locations to inspect
with the same base. These observations were checked by offline Thumb decoding.

| Virtual address | Narrow observation |
| --- | --- |
| `0x43733028` | Block builder loads the command family value `0x39` at `0x43733042`. |
| `0x43734340` | A reply check compares byte 3 to the shifted sequence under mask `0x7f`. |
| `0x437343d0` | The next check reads the low nibble of byte 3 and bytes 4 and 5. |
| `0x43730990` | The loop XORs halfwords at offsets 0 through 98, ending at 100 bytes. The reference value is `0x0f0f`. |
| `0x437305a8` | The consumer reads a byte at offset `0x1c`. Its use as mode feedback below is a model interpretation. |
| `0x438896b8` and `0x438896de` | References to the CAIF diagnostics for CAP_REQ and CAP_START, respectively. |

## Executable fixture contracts

- **SIO4.** The serial window starts at `0xf2405800`. A transfer encodes
  length minus one. The test resets the running sum with `0x0e`. With
  `0x0f` it adds the big-endian payload words modulo 65536, excluding the
  final check word. The reply reports the previous block sum. In the test
  `0xfffe + 0x1234` appears as `0x1232` on the following transfer. Commands
  5 through 8 use 100-byte test replies. Command 8 echoes the requested
  mode from transmit byte 5 at receive offset `0x1c`. The fixture tests
  both `0x40` and `0x11`. Its query response came from a related model.
- **SIO3.** In the [single-shot model](https://github.com/frozencaviar/a7r2-emulator/blob/b90534fca117a0366d30fa4b1df99122c4c9c8ef/qemu-overlay/hw/arm/sony_a7r2.c#L870-L895)
  GPIO bank 7 bit 16 initiates the shot. The test checks the request before
  and after 20 virtual milliseconds. Each eight-byte header announces a
  command and length. The ordered command/byte pairs in decimal are
  `0/11, 1/31, 2/75, 10/2, 3/2, 5/1536, 12/6`. Command 1 polls settings.
  An intervening SIO0 transfer must leave the queued SIO3 payload intact.
  The timing and placeholder metadata belong to this fixture.
- **Image events.** The [interrupt tests](https://github.com/frozencaviar/a7r2-emulator/blob/b90534fca117a0366d30fa4b1df99122c4c9c8ef/tests/test_a7r2_frontend.py#L288-L316)
  independently exercise the still path and two IDT events. At `0xf302042c`
  the fixture observes `0x01000001` followed by `0x02000100`. It checks
  acknowledgement both before and after the second event becomes due.
  The [second input test](https://github.com/frozencaviar/a7r2-emulator/blob/b90534fca117a0366d30fa4b1df99122c4c9c8ef/tests/test_a7r2_frontend.py#L333-L347) covers
  three independent run bits and cancellation, including `0xf3121410`.
  The register layout leaves the number of physical ISPs unresolved.

## File-level evidence and limits

The [published comparison](https://github.com/frozencaviar/a7r2-emulator/blob/b90534fca117a0366d30fa4b1df99122c4c9c8ef/STATUS.md#L49-L56) reports a compressed ARW
strip of 42,560,000 bytes in each of two scenes at different file offsets.
For each image the contributor matched that strip to the FE1 channel 0
buffer by SHA-256. LibRaw decoded an 8000 x 5320 mosaic with a 7952 x 5304
active area. The model constructs the mosaic and JPEG scan from a common
scene. The guest creates the containers. The two images do not test a
physical RAW development pipeline.

To repeat this separate test follow [the capture procedure](https://github.com/frozencaviar/a7r2-emulator/blob/b90534fca117a0366d30fa4b1df99122c4c9c8ef/docs/RUN.md#photograph-and-replay)
using a disposable virtual card. Select compressed RAW plus JPEG, hold S,
press Space and release both. After the writes finish, restart with the same
card and a different scene. Verify the saved shot in playback and run
`python tools/verify_a7r2_still.py artifacts/DSC00001.ARW` on the matching
pair, substituting the actual basename. The seven qtests alone do not
establish persistence. No new captured files were collected for this record.

Credit goes to the A7C and A7R IIIA contributors for the serial comparison,
the [second input analysis](0817-qemu-iif1-sgc-run-bit-unblocks-4k-movie-start.md)
and the [ARW buffer comparison](0822-ilce-7rm4a-ilce-6400-arw-strip-is-fe-aif-craw2-buffer.md)
for transferable methods. See the [port credits](https://github.com/frozencaviar/a7r2-emulator/blob/b90534fca117a0366d30fa4b1df99122c4c9c8ef/NOTICE.md) for Oein,
Kagander, voxivoid, AlphaPrism and the ILCE-7RM2 adaptations. Mechanical
stabilization, real gyro data and actuator timing remain unverified.
