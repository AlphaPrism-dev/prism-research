# E1300037 - ILCE-7RM2 4.01 IMX251 gain limits and Beaune identity

2026-12-31 · frozencaviar · CXD90014 · Offline firmware analysis

Two checks help port the sensor and movie paths to this body. First, a
lower clamp on the analog gain code does not by itself explain the lowest
code at the nominal input. Second, the external codec has its own PCI ID and
two versioned images. Driver initialization and completed recording need
separate tests.

## Inputs and reproducible checks

Use an owner-supplied 4.01 Windows package (SHA-256 `257690fc2a8e3cc81cc0bfb257de89de3c4cd30c846526fba20c8ebfe2210cb8`).
Follow the [pinned extraction guide](https://github.com/frozencaviar/a7r2-emulator/blob/b90534fca117a0366d30fa4b1df99122c4c9c8ef/docs/RUN.md).
From the external checkout run the following read-only check with Python 3.

```sh
cd artifacts/fw/firmware.tar_unpacked/0700_part_image/dev
python3 -B - <<'PY'
from pathlib import Path
from hashlib import sha256
from struct import unpack_from
a = Path("nflasha3_unpacked_unpacked/av-cam.bin").read_bytes()
d = Path("nflasha15_unpacked_unpacked")
k, i, f = [(d / p).read_bytes() for p in
           ("kmod/beaune_drv.ko", "beaune/ipl.bin", "beaune/firmware.bin")]
for name, data in zip(("av-cam", "driver", "IPL", "firmware"), (a, k, i, f)):
    print(name, len(data), sha256(data).hexdigest())
assert sha256(a).hexdigest() == "a7ba80fca928a77c47d6b99c8f64660992d9f59f4a0852ead1d715aaa1e8b417"
def at(fmt, va):
    return unpack_from("<" + fmt, a, va - 0x43541000)
assert at("I", 0x44197b90 + 0x30) == (0x43716385,)
assert at("3H", 0x43cb2142) == (1333, 4095, 4095)
for delta in (53, 52, 0):
    scale = 65536 + at("H", 0x43cb2618 + 2 * delta)[0]
    code = 4095 - ((4095 << 16) + scale // 2) // scale
    print(delta, hex(code), hex(max(code, 0x220)))
assert b"alias=pci:v0000104Dd00009093" in k
assert all(x in k for x in (b"/usr/beaune/ipl.bin", b"/usr/beaune/firmware.bin"))
tag = b"SW_VER_03_11_03"
assert (i.find(tag), f.find(tag)) == (0x108, 0)
print("Beaune", tag.decode())
PY
```

| File | Bytes | SHA-256 |
| --- | ---: | --- |
| `av-cam.bin` | 13386980 | `a7ba80fca928a77c47d6b99c8f64660992d9f59f4a0852ead1d715aaa1e8b417` |
| `beaune_drv.ko` | 11592 | `fd7578c2c1d180c150099bc7eff624a4f3915982d337af438e1aa17e60d3f9ed` |
| `ipl.bin` | 18892 | `acdd031e508b90aa6054ca2dbb42d5ea08d61eda017aa42716149e4855a8bbb6` |
| `firmware.bin` | 2953492 | `a57aa8b4b717f9040dc9d761aa0ae92da4121a2a52b866669c5f73d58d49c504` |

## IMX251 control path

The addresses below are Thumb instruction addresses in the flat image.
The vtable stores the entry with bit 0 set. To inspect the first window
locally with GNU Arm binutils, from the same `dev` directory run

```sh
arm-none-eabi-objdump -D -b binary -m arm -M force-thumb --adjust-vma=0x43541000 \
  --start-address=0x43716384 --stop-address=0x43716596 nflasha3_unpacked_unpacked/av-cam.bin
```

- **Gain.** The `C_ImagerCtrl_IMX251` vtable at `0x44197b90` has a slot at
  `+0x30` for `0x43716384`. The path subtracts `0x35` from the request and
  two mode limits before conversion at `0x4371780c`. The result is clamped
  at `0x43716530` to at least `0x220`. The upper limit is `0xf22` when the
  checked field equals 11 and `0xf91` otherwise. The call at `0x43716574`
  uses the descriptors for registers `0x20` and `0x1f`.
- **Numerical control.** The snippet evaluates three constructed inputs to
  the fractional lookup. At delta 53 the raw and clamped codes are both
  `0x223`. At delta 52 they are `0x21a` and `0x220`. At zero they are zero
  and `0x220`. Removing only the clamp leaves the delta-53 case unchanged.
  These values cannot establish which request a physical ISO setting selects.
- **Mode.** At `0x43715a9a` a parameter at `+0x26` equal to `0x1000` forces
  register `0x22` bit 7 clear. Otherwise the input byte at `+6` participates
  in selecting bit 7, subject to an override.

## Beaune evidence and the 4K boundary

The `av-cam` diagnostic at `0x43d35fe7` names Zima and Beaune among the
synchronization choices. A second diagnostic at `0x43d62a4b` refers to an
external encoder delay. Their code references are `0x435d5d98` and
`0x4362fd4c`. The Linux module identifies PCI `104d:9093` in its alias.
The version label is present at file offset `0x108` of the IPL and offset
zero of the main image. A static string match does not demonstrate execution.

In a separate contributor-local experiment with a modeled peer and a
plugin-free cold boot, the driver reported boot completion after IRQ 240.
The peer acknowledged result 6. The stop attempt still showed REC, with
zero SD block writes in that run and no MP4 on the closed card. This early
boot control predates the [working recording experiment](https://github.com/frozencaviar/a7r2-emulator/blob/43c5086fc08e8239b588e35e0301f28999d4d9f4/docs/MOVIES.md#two-clips-on-one-card).
The version check above is independently reproducible. The verified map
claim covers image identification and the gain calculation only.

Comparison sources include the [AlphaPrism PCIe study](0790-ilce-7m3-qemu-boot-pcie-fe-dmac-dfe-ddr.md),
the [codec instruction study](3600003-vcdcodec-cxd-mips32-custom-isa-and-unicorn-promotion.md),
[Oein's A5000 movie work](https://github.com/Oein/a5000-emulator/tree/05742f1b2e236e271f1829902358b9be7ec45182/docs/RE/movie)
and [Gimmer268's ILCE-7RM2 research](https://github.com/Gimmer268/lzpt-tools/tree/main/research).
The locations, digests and numerical control above concern the 4.01 inputs only.
