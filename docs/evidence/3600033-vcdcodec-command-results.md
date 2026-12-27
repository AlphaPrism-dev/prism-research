# E3600033 — Command acknowledgement and the ARM decision

2026-12-27 · ILCE-6400 v2.00 · vcdcodec C1C / C2B · verified offline · [#1405](https://github.com/AlphaPrism-dev/prism-research/issues/1405)

**An acknowledgement can agree with the model even when the MIPS
manager rejects the command.** The original Thumb consumers produce
the same immediate decision in 549 of 1,104 comparisons. For 543 of
those matches the native manager then calls the state reporter with
`0x2000`. No 32-bit response words match. Channel selection, command
status and asynchronous results must be checked separately.

The comparison uses the [six cold boots and ARM command checks](https://github.com/AlphaPrism-dev/prism-research/blob/4acc4cdb78e85375039c45ad89346e29648937a5/docs/evidence/1300031-avcam-imola-cold-channel.md)
of E1300031. The left input below is the actual response observed by ARM
under the modeled video device. The right input comes from independent
MIPS dispatches with INIT still incomplete. The two sides have different
device state. The discrepancies measure this specific boundary and do
not predict the replies of a working camera.

## Inputs and setup

Run [the original-code verifier](../../tools/research/vcdcodec_picture_opa.py)
with [the repository dependencies](../../requirements.txt) from the root.
Extract an unmodified updater using
`python -m tools.research.unpack_firmware firmware/ILCE6400V200.exe`.
Set `CAPTURES` to the parent of the six archived directories below.

```sh
DEV=firmware/extracted_ILCE6400V200/firmware.tar_unpacked/0700_part_image/dev
python -m tools.research.vcdcodec_picture_opa --channel-comparison \
  --avcam "$DEV/nflasha3_unpacked/av-cam.bin" \
  --vcd "$DEV/nflasha15_unpacked/codec/vcd_firmware.bin" \
  --captures "$CAPTURES" > commands.json
shasum -a 256 commands.json
python -m unittest -q tests.test_vcdcodec_picture_opa
```

| Input | SHA-256 |
| --- | --- |
| ARM, 16,674,456 bytes | `90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e` |
| VCD, 5,445,340 bytes | `18b06ba859d7849c702b3d77c9e86c9141f29b70c0989aa036758dc8f1c09cb2` |
| QEMU 11.1.3 used for capture | `0191d5df86059b9d7377c27f59551c08f56a613dd33d792cfecfa5aa56465d74` |
| Verifier stdout | `02fcb76e3e9433f05043dea3a9ffd33661cee58de15769d1ce436bb7f6ce666a` |

The verifier reads existing inputs. It does not launch a system or
acquire new recordings. `COLD_PINS` fixes all six manifests. They
authenticate each trace, probe definition, device log and RAM range used.
A new recording has a different identity. The optional selector belongs
to [emulators #25](https://github.com/AlphaPrism-dev/emulators/pull/25).
The two controls leave it off. The earlier [P62 experiment](3600030-vcdcodec-picture-opa.md)
keeps its own pins, command line and exact output.

Two extractions gave the same report under Python 3.15.2 and 3.13.18
with Unicorn 2.1.4, including optimized Python. A separate reverse-order
run checks the per-capture fields. The [ledger](manifests/3600033-vcdcodec-command-results.tsv)
contains only measurements and digests. The hermetic test derives the
register and decision digests from the tables without a capture.

## Comparing the two sides

| Command | Count | Observed by ARM | MIPS with INIT pending | Thumb entry | Immediate outcomes |
| --- | ---: | --- | --- | --- | --- |
| INIT 0x0d | 6 | 00010000 | 80000000 | 639d2612 | Both 0 |
| CREATE 0x0f | 6 | 80000000 ×4, 00010000 ×2 | 80ff2000 | 639d26ca | Index 0 or 1 vs 255 |
| START 0x1e | 6 | 00010000 | 80000000 | 639d2d4c | Both 0, later state error |
| PICTURE 0x1f | 537 | 00010000 | 80000000 | 639d2f8e | Both 0, later state error |
| Release 0x23 | 537 | 00010000 | 80002000 | 639d30d8 | 0 vs 10002000 |
| Close 0x10 | 6 | 00010000 | 80002000 | 639d2748 | 0 vs 10002000 |
| END 0x11 | 6 | 00010000 | 80002000 | 639d27d4 | 0 vs 10002000 |

Addresses, words and nonzero status codes in the table are hexadecimal.
Each Thumb window begins after the response read with the measured
nonzero word in r0. Only code and literals are mapped. The result
register starts with a sentinel. Execution ends before the first
external call. The six paths reaching a lock operation independently
select `0x6805e7 + group`. END reaches the first teardown operation.

For each capture the original MIPS INIT receives its own packet. The
guest collects mask `0x1c` of `0x1e` as in [E3600031](3600031-vcdcodec-activation.md).
The next 1,098 commands across the six captures each start from a copy
of that capture's pending snapshot. The primary reader copies all 64
bytes and the primary validator returns 0. A separate trial runs the
notification, queue 3 and manager. The program writes to
`0xbf044020 + 4 × group` at `0x800dc834`. START and PICTURE call
the formatter at `0x800de8c0` and reach the entry of `0x800dc2a4`
with r7 = `0x2000` and return address `0x800de8e0`. The current
132-byte queue-3 entry still holds tag `0x200 + group` at this cut.
CREATE, release, close and END reach `0x800dac18` after release.
No test advances the manager to state 2.

## Recorded picture inputs and independent downstream windows

| Capture | Channel | HD/UHD cadence | Pictures | Nested | First source | IDs still present at the late cut |
| --- | ---: | --- | ---: | ---: | --- | --- |
| m73-hd | 0 | HD 60p | 120 | 4 | 0x27dd7c00 | 44–89 |
| m73-30 | 0 | UHD 30p | 60 | 4 | 0x287bb000 | 6–51 |
| m73-60 | 0 | UHD 24p 60M | 60 | 5 | 0x2978d000 | 7–52 |
| m73-100 | 0 | UHD 24p 100M | 72 | 6 | 0x277e9000 | 14–59 |
| m73-hd-off | 1 | HD 60p | 150 | 5 | 0x271fa400 | 78–123 |
| m73-30-off | 1 | UHD 30p | 75 | 5 | 0x287bb000 | 13–58 |

Both 24p recordings have timing pair (5005, 240000). Their stream
words at +0x24 differ, `0x0d970000` and `0x17206800`. The verifier
checks the 48-byte device prefixes, full ARM slots and independent
[producer and retirement digests](https://github.com/AlphaPrism-dev/prism-research/blob/4acc4cdb78e85375039c45ad89346e29648937a5/docs/evidence/manifests/1300031-imola-create-runs.tsv).
All 29 nested transfers preserve the 22-byte body. The early snapshot
in m73-hd and m73-30 came between CREATE and START. The 4 KiB
parameter region still matched the empty pre-recording cut. In the
other four recordings START was already visible. The exact trace
offset distinguishes these cases. Every later parameter block agrees.

Separate channel calls use the native allocator's first index, 0.
The two captured channel-1 START packets first give `0x2001` with
that index. A second call uses the explicit recorded index 1. Each
picture starts from its own copy of the corresponding START state.
All 537 reach the VBB driver with their input token in RX +0x10 and
channel in RX +0x3d. The macroblock grid is 120×68 or 240×135.
The same checks run at both conditional bus origins, `0x81000000`
and `0x80000000`. No image memory is supplied. Hook-free controls
with the device page absent independently identify the two loads at
`0xbf072010` and `0xbf073100`.

Register and decision digests concatenate little-endian `<BBII`
tuples in command order, with opcode, group and the two values.
The driver digest uses the 44-byte RX prefix, the one-byte channel
and the four grid bytes in picture order. Each digest covers one
origin and must agree at the other.

[E3600034](3600034-vcdcodec-result-ring.md) follows the late error
through the original writer and ARM request in separate windows.
The hardware source of the outstanding INIT transition remains open.
No asynchronous error delivery, continuous VCD stream, pixel fetch,
encoded slice or camera behavior follows from this comparison.
