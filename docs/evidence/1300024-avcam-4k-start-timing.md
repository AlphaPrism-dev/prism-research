# E1300024 — Why the ILCE-6400 misses its first 4K 24p picture in QEMU

2026-12-26. Verified offline on the packaged ILCE-6400 v2.00 updater,
`sony-a6400` F01 with IIF1 enabled. No camera access or guest changes.

**The first persistent divergence on the traced start path is the
timecode rate change.** The guest requests 24 Hz. The field supplied to
its timecode subsystem (TCUB) never satisfies the commit test. The
video-field queue keeps the initial rate of 30. The original 24p routine
then picks frame zero for both video and audio. By then the arriving
frames are already in the hundreds. The guest continues to examine
them without issuing a picture request.

The same frame-clock (SYSV) input in 30p leaves the correct initial rate in place.
The 30p routine picks a future frame. The distinction matters because
both paths display REC and send valid IMOLA `ENC_START` messages.

Across the four 24p runs with the complete SYSV probe list (d24, e24,
p24 and p100), the guest declined **1,609 of 1,609** attempts to apply
the new rate. All 736 first-picture comparisons missed. All 13 observed
24p cards, including the pilots and controls, lacked a clip entry.

[Observations](manifests/1300024-4k-start.csv) ·
[Probe list](manifests/1300024-4k-start.probes) ·
[QMP capture](../../tools/research/avcam_4k_capture.py) ·
[Original-code replay](../../tools/research/avcam_4k_start.py)

[E1300025](1300025-sysv-field-and-parity.md) adds two positive field
experiments and an important limit. With an odd current counter, even
the unchanged rate and ABCD 4 can produce picture requests.

## Three matched boots

The Movie1 screen and REC overlay showed the requested settings. All
three programmed 3840 × 2160, eight slices, M = 3 and a timescale of
240,000. The 24p and 30p labels denote 24000/1001 and 30000/1001.
TCUB uses nominal integer rate codes. The 100M control holds the encoder
target at 97,000,000 bit/s while changing the frame rate.

| Run | Movie1 | Target bit/s | SYSV snapshot reads | IRQ 98 shadow stores | 24 Hz tests / passed | FIFO lookups | YC comparisons / passed | Video requests |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| d24 | 24p 60M | 57,000,000 | 24,522 | 901 | 392 / 0 | 634 | 178 / 0 | 0 |
| e24 | 24p 100M | 97,000,000 | 31,256 | 1,172 | 436 / 0 | 759 | 201 / 0 | 0 |
| d30 | 30p 100M | 97,000,000 | 29,858 | 1,081 | — | 675 | 5 / 1 | 45 |

Counts cover each complete trace, including boot and the short interval
between the last paused sample and exit. The two 24p cards had only
`.` and `..` in `PRIVATE/M4ROOT/CLIP`. In d30 the model reported
`final_picture` at 45 and the directory contained a 20,975,322-byte
`C0001.MP4`. The codec model generates synthetic pictures. This record
concerns guest requests, timing and directory visibility.

## From SYSV to the pending rate

Addresses are original ORIL virtual addresses unless marked otherwise.
VFC denotes the video field counter. YC is the luma/chroma picture input.
Line numbers refer to d24's private v7 JSONL trace. The receipt table
identifies the exact trace by SHA-256. The probe names give stable
anchors for new boots.

1. **Request.** At lines 35356–35361, `0x63c8d880` handles
   `0x2010/0x10a`. Byte +8 is 2. The table at `0x63ddedb0`, read by
   `0x636ed0b8`, maps 2 to 24 and 0 to 30. The mode check at
   `0x63c8d89e` sees 2. At `0x63c88344` the notifier at `0x641b1320`
   changes +0x10 to 24 and sets byte +0x14. These are `0x641b1330` and
   `0x641b1334`. The applied word at `0x641b12cc` remains 30.
   All five samples from `a` through `after`
   show applied/requested/pending = 30/24/1 in d24 and e24. In d30,
   byte +8 is 0 and the triple remains 30/30/0.
2. **Field source.** [IRQ 98](1896-avcam-mode-differential-tasks-and-irqs.md)
   at `0x636d8944` calls `0x63d6749a`. The read at `0x63d674d6` passes
   `0x2028` to `0x63d66a3c`, which subtracts `0x0cc00000` and loads
   `0xf3402028`. The guest extracts bit 1 at `0x63d674e0` and stores it
   at output +7. The ISR copies this byte to halfword `0x641b08fc` at
   `0x636d8960`. Every d24 ISR store matched a preceding snapshot by
   destination, counter and value. The status was 0 on 451 of those
   reads and 1 on 450. Bit 1 was clear in every snapshot in the table.
3. **Field conversion.** The accessor at `0x636d8a10` supplies the
   halfword to `TBFieldSequencerImpl`. At `0x636ea2e6` exactly 1 becomes
   0 and any other value becomes 1. `0x63c83710` inverts this result
   only for an odd creation delay. The delay returned by `0x63c8c436`
   was 2. At `0x63c8c6b0` the video-field record gets the delayed frame
   counter at +0 and 1 at +4. For example, lines 35738–35740 give frame
   `0x217` and a clear bit 1. Lines 35769–35779 give `(0x219, 1)` at
   both the V-sync caller and the rate test.
4. **Commit test.** `0x63c960d6` reads the requested word and
   `0x63c881d6` selects the proxy. Its `0x63c85156` call uses
   `0x63c884cd` for true 24 Hz and `0x63c884d9` for 30 Hz (Thumb).
   Both pass record +4 to `0x63c81eca`, which returns 1 only for zero.
   On line 35780 the return is 0. The branch at `0x63c85158` skips the
   call at `0x63c85162`. All 901 tests in d24 returned 0, including
   the 392 after the change to 24. The 30p control also gets 0, with
   no change pending.
5. **Applied rate.** `0x63c96198` reads +0x10 of `0x641b12bc`.
   The paused object points to `0x644ee6d8` (`TCRunAttribute`). On
   lines 35781–35783 the result is 30 and `0x63c825be` registers it
   in the same frame's 28-byte FIFO entry at +0x14. Each successful
   lookup at `0x63c91426` in the three runs matched the complete
   preceding entry for that key. The same key can be read repeatedly.

The two prepared QEMU executables have the same behavior in
`_sysv_read`. The arm64 instruction at function +0x28 inserts only
the low counter bit into the stored word for offset +0x28. It is at
`0x100599700` in the current build (`98a74194ebfd`) and `0x100598438`
in the earlier one (`0d749026d3f1`). This agrees with
[the model](../../emulators/qemu-a6400/qemu-overlay/hw/misc/cxd90014_vph.c)
and [E0535](0535-qemu-a6400-sysv-phase-was-hidden-by-the-clock-stub.md).
The [archived E2291 observations](../avcam-map/live-mmio-msc-vs-liveview.jsonl)
contain `0x00070002` in MSC and `0x00070007` in live view. Both have
bit 1 set. [Those samples](2291-avcam-live-msc-vs-liveview-mmio-diff-and-pointers.md)
establish neither a waveform nor its value during physical recording.

## From the FIFO to the first picture

For key `0x236`, line 38445 supplies the entry and lines 39205–39209
read it. `VideoFieldInfoSupplierImpl` returns 30 at caller SP+0x30.
`0x63c91c20` calls `ABCDFrameConverterImpl` at `0x636f2148` with
timecode byte `0x40` and rate 30. Only rate 24 indexes the four words
at `0x63ddef44`, using `(byte + ((byte & 0x30) >> 3)) & 3`. Otherwise
the function returns 4. `0x63c91c24` stores 4 at `0x70971ca0+0x3c`.

The type-10 reader copies that same payload on lines 39292–39294.
The 92-byte copy at `0x63d86b16` puts the field at YC+0xd4+0x3c
(`0x71771ff0+0x110`). The getter at `0x63c3cd3c` copies from YC+0x70.
The load at `0x6369fe48` takes SP+0xc8 and the next store writes
SP+0x16c, or timing parameter +0x74. Lines 39327–39329 carry 4 all
the way to the indirect call. These are observations of data and
instructions, independent of the displayed REC icon.

| Run | Current VFC | Adjusted pin VFC | Handler (Thumb) | Timing result (main, sub, start) | Transfer VFC | Incoming main, step 2 |
|---|---|---|---|---|---|---|
| d24 | `0x238` | `0x236` | `0x6369bfa1` | `0, 0, 0xffffff` | `3` | `0x238..0x39a` |
| e24 | `0x31c` | `0x318` | `0x6369bfa1` | `0, 0, 0xffffff` | `3` | `0x31a..0x4aa` |
| d30 | `0x2f4` | `0x2f0` | `0x6369c555` | `0x2fa, 0, 0x2f9` | `0x2fd` | `0x2f2..0x2fa` |

In d24, `0x63c16eb4` converts the raw pin `0x235` using bytes 2 and
0 at timing +0x24 and +0x25, giving `0x235 − 1 + 2 = 0x236`. The 24p
handler loads the ABCD value at `0x6369bfc0`. Values 0–3 add 8, 6, 4
or 2 to the adjusted pin. Value 4 takes `0x6369c070` and starts from
zero. With an even current counter and the guest's `top_field?` flag
zero, `0x6369c08e` subtracts one modulo 2²⁴. The signed difference
`0xffffff − 0x238 = 0xfffdc7` exceeds the minimum lead of 5. There
is no eight-count adjustment. The even-pin normalization at
`0x63c57a12` adds one modulo 2²⁴. Lines 39334–39341 show the resulting
main target **zero**. The 30p calculation instead adds 4 and the lead
parameter 1 to its current counter, then aligns the result.

`0x6369fc0c` passes the main target and the target plus the measured
transport delta of 3 to `0x63678d5c`. The YC and audio actions store
the same main target at YC+0x24 and audio+0x10 (`0x63c3ce7c` and
`0x63c3b8b0`). YC+0x28 is zero. [E2350](2350-avcam-frame-start-match-and-clear-and-separate-native-text.md)
established the comparison at `0x63c3d2d0`. It requires equality of both
words. Zero is a valid target. No observed pair at 24p matched it.

In d30 the fifth pair matched. Lines 52823–52845 show the accepted
branch, the YC send, the `0x2103/0x103` dispatch at `0x639e2da4`
and the increment at `0x639d213e` of `0x6412d74c`. The dispatch passes
instance `0x6411e980` to `0x639c7ced` (Thumb). The count is at
instance +8+0xedc4. All 45 ordinals at message +0x10 equal the count
before its increment. This measures requests. The 24p traces
instead show `0x100, 0x101, 0x102, 0x10a` only at `0x639d1f8e`.
Both modes first stage SA commands `0x35, 3, 5, 0x38` of 8, 24, 24
and 12 bytes. In d30 commands 1 and `0x41` follow, then `0x43` at
stop. The four-command, 68-byte snapshot alone cannot diagnose a full
queue. The split movie return at `0x63919438` ran 364 times in d24
and 408 times in e24. Frame events continued. Neither trace hit the
CamCore assert at `0x638f8b20`. The [stop timing handler](9631-avcam-p2b-yc-pin-handoff-slice.md)
at `0x6369ffcc` is downstream of the start discrepancy.

## Independent original-code controls

The [replay](../../tools/research/avcam_4k_start.py) runs bounded ARM
and Thumb windows on Unicorn's Cortex-A9, with read-only code, private
objects, quiet logger state and a read-only register fixture. Each call
has a 12,000-instruction bound and a checked exit. A preliminary check
exercises the original ABCD converter for all 256 byte values and the
four codes selected by the filler factory at `0x63c91b64`. Rate 24
produces 64 occurrences of each phase. Codes 25, 30 and `0xe0` always
produce 4. The following three experiments run independently.

- **Field.** The real SYSV reader loads offsets `98, 94, 98, 28, 10`
  in hex. Separate ISR and accessor windows exercise the transfers inside
  the lock boundaries. The guest decodes the selector, sets pending for
  the change from 30 to 24 and chooses the proxy. Across status values
  0–7 and both archived words, only bit 1 determines whether it reaches
  the call. For a pending 24 Hz request, changing 0 to 2 or 1 to 3
  reaches `0x636e4266` and clears pending. Execution ends before
  publication at `0x636e4268` or at the proxy epilogue.
- **Rate consumer.** A cleared pending byte alone would not prove
  application. The continuation at `0x636e429a` supplies the requested
  word to `0x63c870b6`. A separate window starts after its logger at
  `0x63c870de`, with a `TCRunModeChangeRejector` and a
  `PresetTCRecRunMode` fixture compatible with the observed mode result
  of 2. A nonzero byte at the pointer in rejector +0xc takes the
  branch at `0x63c879a8` and leaves the applied rate at 30. With that
  byte clear, `0x63c87c2e → 0x63c87bc2` calls mediator slot +0x48.
  The original `0x63c84176` writes 24 to the attribute at +0x10.
  The normal accessor reads it back. The two fixtures differ only in
  the rejection byte. The live choice of object and byte on a successful
  transition is unknown.
- **Timing.** Supply the FIFO rate and timecode byte separately. The
  guest computes ABCD and copies it into the timing arguments. A second
  window begins immediately after the OS-dependent clock read. The
  original transition tables act on two PIN_RECEIVED fixtures. Both
  reach STARTING. The harness tests twelve successive pairs from the
  observed step-two sequence. With d24 and byte `0x40`, changing only
  the rate from 30 to 24 gives ABCD 0 and target `0x23e`, matching pair
  four. Keeping rate 30 and changing only the clock flag to 1 gives
  target `0x240`, matching pair five. The d30 target remains `0x2fa`
  for both rates and both flag values. The 48 timing cases cover all
  three profiles, two flag values, two rates and bytes `0x40..0x43`.
  Only the observed inputs are run evidence. No predicted target or
  successful service reply is injected.

These controls separate the rate test from the timing arithmetic. They
do not establish that a particular SYSV model would produce a working 24p clip.
A device experiment would need an independently justified field sequence,
then evidence of the rate becoming active, a matching first pair, picture
requests, final picture and a readable directory entry.

## Inputs and setup

Run from the research root. The baseline is `c9acb6dba70f9a00f52b0cf6ec4bd41a276883f4`.
Use an existing unpacked updater or the local `fwtool.py` checkout and
`python -m tools.research.unpack_firmware firmware/Update_ILCE6400V200.exe`.
No camera dump is needed.

```sh
python -m pip install -r requirements.txt
UPDATER="$PWD/firmware/extracted_Update_ILCE6400V200/firmware.tar_unpacked"
IMAGE="$UPDATER/0700_part_image/dev/nflasha3_unpacked/av-cam.bin"
python -O -m tools.research.avcam_4k_start "$IMAGE"
python -m unittest -q tests.test_avcam_4k_start
```

Both independent extractions have 16,674,456 bytes of ORIL v4 at
`0x635c6000`, SHA-256 `90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e`.
With Unicorn 2.1.4, Python 3.15.2 and optimized 3.13.18 produced the same
LF-terminated JSON, SHA-256 `3aa847dc47e7eeeb63cb71005a9e2bb7dd143321351b62a1aa70b2089378a65d`.

### QEMU reproduction

Use a prepared QEMU 11.1.3 tree. For a separate new build use
[the pinned setup](../../emulators/qemu-a6400/setup-qemu.sh) at the
baseline above, QEMU `005c61c0ef6f6ae615283440b4bb7be51b2c6ddd`.
All 35 overlay files match the current prepared tree. Configure from
its build directory with `../configure --target-list=arm-softmmu --enable-plugins --disable-werror --disable-docs --disable-sdl --disable-cocoa`
on macOS arm64, then `ninja qemu-system-arm qemu-io qemu-img`. The
observer build uses `pkg-config` and GLib. Put mtools (here 4.0.50)
on PATH. Set `A6400_QEMU_DIR` to the prepared source tree and use a
fresh directory for each run.

```sh
DATA="$PWD/artifacts/analysis/4k-package"
python -m tools.research.qemu_packaged_inputs "$UPDATER" "$DATA"
for setting in 24-60 24-100 30-100; do
    ALPHAPRISM_EMULATORS="$PWD" python -O -m tools.research.avcam_4k_capture "$setting" trace \
        "$UPDATER" "$DATA" "$A6400_QEMU_DIR" "artifacts/analysis/trace-$setting"
done
```

The [harness](../../tools/research/avcam_4k_capture.py) checks 77
inputs and eight outputs against the packaged manifest, SHA-256
`bd3f4e92010450e0c491a6f637e9750ebc886f97702186f53500dec6eaf9e148`.
It uses the original UC2 preset, the package's 3,772-byte WBI logger,
a fresh private overlay, a sparse 4 GiB FAT32 U3 card and the existing
[F01 profile](../../tools/research/qemu_wbi_media_flows.py) with
`-icount shift=0,sleep=on`, `-net none`, `cxd90045-campig.iif1-model=on`,
`CODEC_LIMITS=1` and `GOP_FIDELITY=1`. No force options, gdbstub,
single stepping or guest writes by the observer. The 480-second wall
limit covers a single process. Use `plain` in place of `trace` for
the same session without the v7 plugin.

In P after repair, MENU, Up, Right, Down ×3, Center, Up highlights
4K. Center applies it. For 100M, Down, Center, Up once (24p) or
three times (30p), Center. One more Up in 24p 100M puts the cursor
back on File Format. The harness checks the highlight and applied
screen hashes, exits MENU and presses MOVIE twice with 15 seconds of
waits between presses. After a further 28 seconds of waits it ejects
the virtual card, quits via QMP and checks `mdir` and `mtype` at
partition offset 4,194,304. Raw inputs, guest memory and cards stay
private. Only the trace, codec report and receipt remain in the output.

### Reading the evidence

The [run table](manifests/1300024-4k-start.csv) records the actual
executable, menu, codec, receipt, observer and trace hashes. Blank means
unobserved or inapplicable. `count_after` and SA counts are paused
samples. `requests` counts `0x639d213e` through exit. `stop_frames`
requires `final_picture`. `clip_entry` is a directory observation.
An unsuccessful `mtype` and a zero-byte host placeholder never count as
an empty file on the card. For all 16 retained private images (the
g-series and a24 through e24), an independent FAT32 walk from the MBR
through PRIVATE, M4ROOT and CLIP agreed with the two mtools checks.
Only g1-30, g2-30 and d30 had an MP4 entry, each at card offset
`0x3a34040` with first cluster 1,792. The five public-harness runs used
disposable images and retained the post-exit mtools results.

The `raw_pin`, `add1`, `add2` and `transport` columns come from the
`select` sample at +0x54, +0x24, +0x25 and +0x5c. In the measured
profiles the adjusted pin is `raw_pin − 1 + add1 + add2`. The difference
between transport and adjusted pin gives the transfer offset.

The 64-site profile caps events at 135,000.
Use the event `va`, registers and operand addresses. The PC register
can lag inside a translation block. The [CPU label issue](9613-a6700-resume-determinism-fixed-by-run-time-plugin-vcpu-index-and-rr-cursor-in-vmstate.md)
precludes attribution to a physical core.

Across all six `sysv` traces I checked the PC and per-site hit sequence
of 503,917 events, and the register-relative addresses and lengths of
62,417 attached reads. All 4,118 FIFO lookups matched a preceding
28-byte record with the requested key in the same boot.

For example, count a true-24 attempt at `committer` when r3 is
`0x63c884cd`. Read the field at +4 of the captured record, then r0
at `decision` on the same stack. A call would hit `commit`. At `cmp`,
compare r1 and r2 to the two little-endian words in the captured eight
bytes. The return is r0 at `gate`. This distinguishes a running input
task receiving nonmatching pairs from an empty input queue.

The probe list has a name, a hexadecimal Thumb instruction address and
optional v7 register-relative reads per line. Each boot checks four
bytes at every enabled PC against the original image. For an independent
width check, decode one instruction per site at offset PC − `0x635c6000`
as little-endian Thumb. Capstone 5.0.9 and Apple LLVM 21.0.0
(`thumbv7-none-eabi`) agreed on all 64 widths. Sorted by PC, the ASCII
lines `"%08x:%d\n" % (pc, width_in_bytes)` hash to SHA-256
`8b35a63eb08cc9d02cd92027b0009c02737134e1e44c93624a581c3a88795e5d`.

- The nine g-series pilots ran without a plugin. All five 24p pilots
  had valid starts and no clip, including GOP fidelity off. g1-30 and
  g2-30 each reached final picture at 45 and left a readable MP4.
  g3-30 and g4b-30 reached final
  picture at 75 and 120 respectively with no file. That separate closure
  problem remains open.
- a24, a30 and b24 were exploratory traces. The logger in a24 identified
  the 24p timing diagnostic. a30 matched the fifth pair and still had
  increasing input counts after the second key press, with no final
  picture by exit. c24 on the earlier prepared executable also armed
  zero and missed every pair. These runs used 0.42-second key presses.
- d24, e24 and d30 used the published probe list and 0.88-second MOVIE
  presses. The public harness repeated these settings as p24, p100
  and p30. Replaying their separate `select` and clock inputs on both
  extractions reproduced the targets and comparison outcomes. p24 and
  p100 armed zero and missed 183 and 174 pairs respectively. p30 armed
  `0x300`, matched pair four and reached final picture at 45. Its card
  had a readable MP4. Wall pacing changes the exact frame numbers.
- The same harness without a plugin gave 30/24/1 and zero requests in
  plain24, and 30/30/0 and 45 requests in plain30. Only plain30 had a
  clip entry (20,975,322 bytes). These controls include the paused RAM
  samples. They do not measure the instruction path.
- [E0817](0817-qemu-iif1-sgc-run-bit-unblocks-4k-movie-start.md)
  reported a 12-frame 24p clip with executable prefix `495dd616b45954b0`.
  Neither available executable has that identity. The IIF1 one-shot fix
  addresses the earlier CamCore error. No conclusion about a regression
  in that exact build, hardware cadence or other camera bodies follows.
