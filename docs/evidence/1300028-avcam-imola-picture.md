# E1300028 — From an ARM picture argument to the exact MP4 sample

2026-12-27. ILCE-6400 v2.00. Original updater ARM and Thumb code,
four instrumented full-system QEMU boots and independent MP4 reads.

**The first address in the picture command is easy to misread.**
At command +0x0c, only one byte is written. The other three bytes
retain part of an earlier pointer. The guest puts the address of the
picture parameter block at +0x10. The first word of **that block**
is the image address.

In [four runs](manifests/1300028-imola-runs.tsv) the original ARM
windows reproduced all **357 commands and 357 result reports**.
The second range of each report identified the corresponding MP4
video sample byte for byte, across 100,222,209 bytes. The first
ranges accounted for another 2,994 bytes. They contained exactly
the parameter sets stored in `avcC` or a six-byte delimiter.

This follows the [CPU-side movie handoff](https://github.com/AlphaPrism-dev/prism-research/pull/1642)
from its input at `0x639d131c`. It adds an independent memory-side
comparison to [the file measurements](https://github.com/AlphaPrism-dev/prism-research/pull/1660).
The footage is synthetic. The emulated codec produces neutral video.
Matching the address, mailbox and encoded bytes establishes no
physical image fetch or 3:2 capability.

## What reached the device

The input node passed to `0x63d5690c` contains the image address at
+0x10. `0x63d56932` loads it and `0x63d56934` stores it at +0x0c in
the 524-byte picture parameter. The nodes in these recordings cycle
over 32 locations 48 bytes apart, starting at `0x641209d8`. HD image
addresses cycle over ten bases and UHD over six. All four series
start at a nonzero image index.

`0x639b95f0` takes one of 24 command credits. It obtains seven
blocks through `0x639baa08` and reserves four more through
`0x639baac0`. At `0x639baa6c` the original copy receives the
destination, source and byte count. The first source is the
parameter at +0x0c and the count is 64.

| Relative block | Normal input size | Observed use |
| --- | ---: | --- |
| 0 | 64 | Image descriptor. First word comes from the node. |
| 1 | 256 | Additional parameters. The probe samples only the first 64 output bytes. |
| 2, 3 | 64, 0 or 22 | Optional nested data. On selected pictures the guest rewrites the inner address at block 2 +4. |
| 4, 5 | 64, 0 | Second descriptor pair. No payload in block 5 in these captures. |
| 6 | 64 | Parameter at +0x1cc. |
| 7, 8, 9, 10 | Reserved | The first two provide the result spans. All four return to the pool. |

The instance at `0x643778f4` keeps an entire parameter copy at
+0x4bc8. `0x639ba702` calls `0x639d2d8c` with nine addresses
on the stack. The first one is in R9 at the pointer conversion.
In a flagged picture the nested source is 22 bytes at `0x6411f1a0`.
At `0x639d2e42` the caller changes the pointer in the descriptor
from the ARM view to the bus view. The first HD example at ordinal
2 changes `0xa1f15e00` to `0x81f15e00`. The command carries
`0x81f15a00` at +0x18. Across the four series this happened 21
times, first at ordinal 2 and then at intervals of N pictures.

### Which words are actually written

The original boot function `0x639d35ec` programs `0x81000000` at
both `0xf4000084` and `0xf4000088`, `0x81d80000` at `0xf4000090`
and `0x68` at `0xf4005000` in these runs. This extends the mapped
[MMIO leaf](7004-avcam-9r-remaining-real-mmio-replays.md). The ARM
readback leads to a table at bus address `0x81d800c0`. The byte at
+0x38 is 1 and channel 1 has a command slot at `0x81d84140`.
The uncached aliases are `0xa1d800c0` and `0xa1d84140`.

| Picture command field | Original writer or observation |
| --- | --- |
| +0, +1 | `0x63d5a6b4` writes the channel and opcode `0x1f`. |
| +4 through +0x0c | `0x639d2e66..0x639d2e8a` writes the control fields and picture ordinal. The final store is one byte. |
| +0x10 | `0x639d2ea0` stores all 32 bits of the first block address. |
| +0x24, +0x28 | Output descriptors for the two reported ranges. |
| +0x2c, +0x30 | Two other reserved blocks in this mode. |

The first picture follows `0x1e`. Later ones follow `0x23` in the
same slot. The apparent address `0x81f0ea00` at +0x0c survives
because its low byte was already zero. With two complementary prior
fills only bytes 2, 3, 13–15 and 56–63 retain the earlier pattern.
The word at +0x0c changes with the fill. The word at +0x10 stays
`0x81f0fa00` in both first-picture controls. Changing just the
image from `0x27000000` to `0x271fa400` changes the descriptor
and leaves all 64 command bytes identical.

The hardware lock remains a boundary. The first replay window ends
at `0x639d2e0e` with lock `0x6805e8` and timeout `0xffffffff`.
A separate post-lock window starts at `0x639d2e12`. Original code
selects R6 from R4 and writes `0x80000000` to `0xf4004004`.
The replay stops before reading any acknowledgement. The comparison
checks the 64-byte slot before notification, all 48 bytes printed
by the QEMU command reader and the actual notification operands.
It never supplies an acknowledgement or runs a synthetic interrupt.

## Returning the blocks

The pool begins at `0x64371b28`. The original population loop
`0x639bb278..0x639bb298` inserts 512 blocks of 1,024 bytes each,
starting at `0xa1f0ea00`. Four are reserved for the start command.
The picture call reduces the free count from 508 to 497.

The result callback at `0x639b6194` consumes a sampled 64-byte
type-2 result. At `0x639b6742` and `0x639b68c2` the firmware
copies the descriptor words into a 140-byte caller buffer and
adds the current elementary-stream base to both offsets. The
result delivery, both descriptor inputs and the pre-call buffer
are independent trace inputs. The checker compares all 140 bytes
at `0x639be26c`, including unchanged bytes.

The return sites call `0x639bab1c` in the observed block order
`0 1 2 3 4 5 6 7 9 8 10`. `0x639b6a52` releases the command
credit. The cursor wraps inside the 47th picture. In that picture
the first seven allocations select indices 510, 511, 4, 5, 6, 7, 8.
The next four are 9, 10, 11, 13. The following picture starts at 12.
A linear modulo counter disagrees with the original pool here.
The replay checks all 4,108 bytes of the live pool after 128, 62,
53 and 60 completed pictures respectively, then again after the
four start blocks return. All four end with 512 available.

## Comparing the bytes

| Run | Pictures | OPA returns including start | Pool wraps | MP4 video bytes | Separate prefix bytes |
| --- | ---: | ---: | ---: | ---: | ---: |
| m64-hd | 150 | 1,654 | 3 | 15,639,537 | 1,113 |
| m64-30 | 75 | 829 | 1 | 30,342,162 | 663 |
| m64-60 | 60 | 664 | 1 | 17,829,747 | 573 |
| m64-100 | 72 | 796 | 1 | 36,410,763 | 645 |

The [media reader](../../tools/research/_avcam_imola_media.py)
walks `stsc`, `stco` and `stsz`. It uses no predicted frame size
to locate a sample. Each 140-byte report has an address and length
at +0x0c/+0x10 and a second pair at +0x4c/+0x50. Both starts are
aligned to 64 bytes in this emulation. The intervening padding is
outside the reported lengths. The comparison independently reconstructs
the 12 SPS/PPS pairs from `avcC`, including four-byte lengths, and
checks the 345 six-byte access unit delimiters. All 357 second spans
equal the complete video samples, including any leading SEI and filler.
This accounts for the byte difference at the ARM report boundary. The
capture does not identify which subsequent muxer instruction selected
each range.

### Image input is a separate question

At `0x6375058a` the guest programs the MBL address. It uses
`0xf38504a4` alone for HD and both that address and `0xf39504a4`
for 4K. The second base is 1,920 bytes above the first. Compare
[the original stripe calculations](https://github.com/AlphaPrism-dev/prism-research/pull/1642).
The live emulation's test pattern occupies every HD plane. For 4K the
existing model writes two overlapping buffers of 1,984 × 2,160 bytes.
The first 1,920 bytes of the first write followed by the entire second
write predict all 4,287,360 covered bytes. The remaining 4,007,040
bytes of each 8,294,400-byte extent are zero. The opposite order of
writes fails the comparison.

Every byte matched across ten HD and eighteen UHD extents. All were
zero before recording. With bars, the complete HD SHA-256 was
`18bce65b9258b4917a650969d605d90cd770cd65f24df854ca3915d5799c167f`.
The 4K value was
`7598dde2fd234a0a23ab26a3f78a91aafcf101637675570b15572ec6f1852759`.
These are QEMU buffer observations. The physical storage layout
and any hardware blend across the overlap remain open.

All encoded picture addresses followed the observed ring order.
An initial check of every MBL write including later preview failed
once. In m64-60, the last release was line 11,003. At line 11,075
the left output selected index 2 after 0 instead of the expected
index 1. The right remained paired. The reader keeps the discrepancy
in `post_close_changes` and rejects any discontinuity through the
last release. No picture in this run used the later preview interval.

## Inputs and setup

Run from the research root. The [Unicorn driver](../../tools/research/avcam_imola_picture.py)
uses the stock ILCE-6400 v2.00 updater with Python dependencies from
the repository. No virtual machine or private capture is required
for the eight argument and error controls.

| File | SHA-256 |
| --- | --- |
| `av-cam.bin` | `90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e` |
| `vmlinux.bin` | `12eeec829407595e28265f7d0db3b88c56f63a9f0fdd725c9c53c66a49643707` |
| `liro.ko` | `72cb5700d34ecac6f8a9475f05268e55c94bf972183884bdb0e6d95edc40d9f7` |

```sh
python -m tools.research.unpack_firmware firmware/ILCE6400V200.exe
dev=firmware/extracted_ILCE6400V200/firmware.tar_unpacked/0700_part_image/dev
python -m tools.research.avcam_imola_picture --dev "$dev"
PRISM_IMOLA_DEV="$dev" python -m unittest -v tests.test_avcam_imola_picture
```

The driver checks the two `liro.ko` relocations, binds only
`arch_phys_to_noncache` and `arch_va_to_phys` and supplies the
observed limits and channel fields. The original pool and eleven
lookup trees are initialized before use. The [address service
comparison](https://github.com/AlphaPrism-dev/prism-research/pull/1667)
documents the bindings separately. With 24 credits already in use,
the updater reaches `0x639b9608`. With no available block it reaches
`0x639baa7e`. A 63-byte first block is too short at `0x639baa34`.
The controls stop before the diagnostics. They took 77 windows per
pass with the report SHA-256
`c25ce766fe3e3d34775af150d47a2b273448f8faee37c1b114a5ce053f771c77`.

### Optional private P62 replay

Use the [F01 recording setup](https://github.com/AlphaPrism-dev/prism-research/blob/30efc25033196a569bbac0f22483c38e2eae56ec/docs/evidence/6400010-sa1-movie-series.md#inputs-and-setup)
with the same executable hashes, movie clock, thumbnail policy and
SA1 property. The P62 runs use one recording on each cold boot.
The ledger gives the actual first hold and field phase. Use the
[TCG workflow](../TCG_TRACE_WORKFLOW.md) with the
[57 probe definitions](manifests/1300028-imola-probes.tsv), ring zero,
95,000-event cap and `-d unimp`. The [trace reader](../../tools/research/_avcam_imola_capture.py)
checks the instruction VA independently of the sampled block PC.
The probes observe a modeled codec. No original MIPS encoder, hardware
clock or interrupt schedule is claimed here.

The SHA-256 argument pins a completed local `capture.json`. It records
the F01 manifest and system hashes (`manifest` and `qemu`), `exit`,
zoned `finished` time, `boot.sequencer.step`, `cap`, `phase` and
`args` with `mode`, `count` 1, `profile` set to `p62`, `cold` true
and `unimp` true. The `logs` object maps `profile.tsv`, `tcg.jsonl`,
`unimp.log` and `codec.jsonl` to digests. The `export` entry for
`CLIP/C0001.MP4` gives `sha256` and `size`. The clip and logs are
siblings of the manifest. Each `samples` entry uses `tag` and
`hashes` with unpadded lowercase `0x` physical addresses as keys.
Write each paused window as `<tag>-<address-without-0x>.bin`.

| Cut | Required QEMU RAM |
| --- | --- |
| `c1before` and `c1record` | Ten HD or six 4K extents from `0x27000000` with stride and length equal to the full frame area in bytes for this experiment |
| `c1record` | 16 bytes at `0x004d8ca0`, four at `0x004f77e8`, 40 at `0x035c63b8`, `0x5100` at `0x043778f4`, `0xd000` at `0x81d80000` |
| `c1record` and `c1c` | `0x1010` bytes at `0x04371b28`, during a settled picture gap and after the final returns |
| `c1after` | At `0xb3800000`, the reported ES byte total plus 128 bytes per picture, rounded up to 4 KiB, within the 100 MiB reservation |

These windows are private files from the virtual machine only.
Do not collect them from hardware. The comparison deliberately
excludes wrapped ES rings, incomplete clips and cases that are
still active at the comparison cuts.

```sh
python -m tools.research.avcam_imola_picture --dev "$dev" \
    --capture "$work/m64-hd/capture.json" \
    --capture-sha256 578a58dfaaf69419bdef14663049fcb8007d8727884350be3b08dbb94e7f171b
PRISM_IMOLA_DEV="$dev" PRISM_IMOLA_P62="$work" python -m unittest -v tests.test_avcam_imola_picture
```

The four trace comparisons covered 61,220 events and 1,119 replay
windows per pass. The checker repeated the CPU windows with and
without selected instruction hooks and with different scratch fill.
Python 3.15.2 and optimized 3.13.18 reproduced all five JSON reports
from two extractions in opposing order. Their file digests also agree
with an independent media audit. The ledger contains identifiers and
counts only.
