# E2400027 — Why an HD channel can open without a recording

2026-12-27. ILCE-6400 v2.00. Stock application code in full-system
QEMU and bounded ARM replays of the packaged ELF files. Offline.

**After the third HD clip the application requested audio again and
received a successful submission result. The completion never reached
the movie model during the recorded interval.** The video completion
did arrive. At the final three queries the model had bytes
`01 01 01 00` at +0x31a. It returned integer 0 under key `0x108`,
and the view left action 9 unselected. A second run reproduced this
after the first clip. The same channel creation had preceded each
successful recording. It is an earlier milestone than encoder start.

This narrows the intermittent restart in
[E6400007](https://github.com/AlphaPrism-dev/prism-research/blob/00adccd6238a6719983bffd42754fa5e6c864926/docs/evidence/6400007-movie-channel-sequence.md).
Earlier work mapped [the movie factories](8530-libobj-o2b-blog-objmovierec.md) and
the linked ELF runtime ([E2749](2749-libmpr-libobj-linked-export-replay.md)). The evidence here covers
the manual model, one view branch and a timing-sensitive audio release.
No hardware result or delivery status changes.

## Six attempts in two instrumented sessions

A and B used the same saved boot, the same software and separate
virtual cards. The first column identifies the request. The numbers
in the next five columns are the latest `VD_Pre` count at the event,
read at `0x63927134` in `av-cam.bin`. They order the observations
within each session. They are independent of MP4 picture numbers.

| Attempt | Audio request | Audio result parameter | Create channel | Action 9 | Encoder start | Decoded pictures |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| A1 | 1214 | 1216 | 1221 | 1224 | 1242 | 90 |
| A2 | 1629 | 1631 | 1635 | 1656 | 1668 | 120 |
| A3 | 2092 | 2093 | 2097 | 2100 | 2114 | 150 |
| A4 | 2563 | — | 2570 | — | — | — |
| B1 | 1200 | 1203 | 1207 | 1210 | 1227 | 120 |
| B2 | 1638 | — | 1644 | — | — | — |

The two P43 logs contain 5,703 and 3,907 probe events. None of the
requested dereferences failed. Of the 33 complete queries, 23 took the
early exit at the video check, six at the audio check and four went
through the final exclusion test to action 9. On A4, the last three
queries occurred at VD 2592, 2594 and 3180. On B2, they occurred at
1664, 1666 and 2280. All six ended with `+0x31d = 0` and the
diagnostic `0x4eb` result was also zero.

In both runs the encoder report on the last attempt ended with a
lone `create_ch`. Each preceding complete triple was `create_ch`,
`enc_start`, `enc_stop`. Reopening the virtual FAT32 cards and
checking the media index and exported files gave four closed movies,
480 decoded neutral pictures and 384,384 stereo sample frames in total.
The audio and image content
reflect the selected emulation models.

## Application path

Addresses in this section are ELF-relative offsets. O means `libObj.so`,
V means `viewUnified2.so` and M means `libMWF.so`.

1. O `0x62247e` submits the audio command. At `0x622482` the return
   register was 0 on **all six** attempts. On four attempts event
   `0x3430200c` reached `prvMwCmpEvtEeAudioStart` at O `0x622a44`.
   The original request asks for key `0x2001`, type 8. The returned
   object held 0 at +0 and the linked type descriptor M `0x40688`
   at +4. At O `0x622a7e` that 0 took the branch to `0x622b72`.
2. O `0x622b86` selects operation 7 after diagnostics. At O `0x620078`
   the caller LR is `0x622b8f` for this case. O `0x620244` stores
   1 to the same object's +0x31d. The separate video caller O `0x62289e`
   selects operation 4 and O `0x620200` sets +0x31c. Both paths reach
   the change notifier O `0x3fe7e4`. On A4 and B2 the video store
   occurred at VD 2592 and 1664. No matching operation 7 was present.
3. V `0x62d5f0` requests information `0x25` for `@M0D4`.
   The code at O `0x63135c` selects `0x631884`, tests +0x94 for
   exactly 1, and checks the family. The manual-name comparison
   at O `0x6318b6` saw `r0 = r9 = 0xd4` every time.
   O `0x631910` starts `INFO_STS_AUTO_REC_START_READY`.
4. The model puts its signed integer in the word at +0x10 of a
   20-byte object. On the observed branch its first two words are
   O `0xf05648` and type 1. O `0x6319b6` inserts it at `0x108`.
   At V `0x62d5f4` the query succeeded on all 33 calls. V `0x62d5fc`
   looks up that key and V `0x62d608` reads the value. The object
   pointer agrees at insertion and consumption on every call.
5. The view tests for **exactly 1** at V `0x602412`. The return
   from guard `0x2b` at V `0x62290a` selects 9 or continues to
   guard `0x3e`. Dispatch at V `0x62801c` reaches V `0x612d34`
   for action 9. The original path at V `0x62d13c` requests model
   event 3. O `0x634530` and `0x634794` precede recorder command
   `0x2001` and `av-cam.bin` `0x639d2c34`. The independent command
   and parameter both use the number `0x2001` in different messages.

The error label in early experiments was misleading. The probe named
`ee_fail` is O `0x622b3e`, a reporting path also reachable after
the readiness store. Only the **first** branch into the report in
the bounded replay distinguishes a rejected parameter value.

## What the linked CPU actually distinguishes

The [harness](../../tools/research/movie_start_readiness.py) executes
209 bounded windows per pass. It compares an execution without
instruction or data hooks to one with PC counts and a read watch on the
model. It reverses the traversal order between passes and rebuilds
translation blocks at each window. Reusing an earlier translation
through a later window's exit originally continued into a string service
outside the mapped image. That failed pilot is excluded.

| Input deliberately varied | Original-code result |
| --- | --- |
| `0x2001` as unsigned 0 or 4 | reaches O `0x622b72` after one or two value reads |
| 1, 2, 3, 5, 256 or `0xffffffff` | first reaches O `0x622b3e` without selecting operation 7 |
| key `0x2000` or Boolean type 1 | missing parameter diagnostic O `0x3fe464` |
| All four initial video/audio bit pairs | operation 2 clears both, 4 and 6 set video, 7 sets audio, 8 and 26 clear audio, 28 preserves both |
| Inactive request at +0x31a | `r6 = -1` before allocation |
| Active request and nonzero status at index `0x4b` | stops before the original RAW-only diagnostic |
| Normal status and a zero at +0x31b, +0x31c or +0x31d | first missing byte selects O `0x633442` |
| All four bytes nonzero | reaches O `0x626598` with `r1 = 0x4eb` |
| Constructed Boolean 0 or 1 for that comparison | resulting readiness is 1 or 0 respectively |
| Model integer −1, 0, 1, 2, 4, 255 or 65537 | only 1 writes action 9 |

The 32 binary request/status combinations include the RAW boundary.
Four additional trials set one byte at a time to `0xff`. The read watch
checked the short-circuit order. O `0x61f73c` calls the original
`ModelManager::checkStatus` at O `0x8482be`, reading the table at
`[[model+0x20]+0x14]`. It reads +0x31b on the ordinary path.
The reporting code can query `0x4eb` even if a byte has already
excluded the start. In eight early video exits that reporting read
was 1. In all four positive decisions both reads were zero.

### Boundaries

- Each trial starts with an empty arena. The only mapped providers
  in addition to the model and view are M and the packaged C library.
  Original PLT targets resolve through the pinned linked image.
  O `0x402db4` decodes both compact ID literals, O `0xf04707`
  and V `0x6688f0`, including the original `strncmp`. The `@MFFE`
  exception returns `0xfffffffe`. A pilot starting with the long
  model name reached an unprovided initialization routine. The replay
  stops before name resolution and tests the numeric comparison
  separately using the observed ID.
- M `0x229c8` initializes the parameter map. A fixture provides
  capacity and storage for five slots. The original constructor and
  `ObjMsgBody::AddParam` copy one entry. Adding it twice returns
  `0xffff` and leaves one entry. The request runs up to the mutex
  entry. A second window executes the lookup between lock and unlock.
  A third passes the resulting pointer into the completion decision.
  An exploratory linked call resolved a single-threaded C library
  path, so no synchronization effect is inferred.
- Logger calls, event delivery, the external `0x4eb` service,
  dynamic allocation, list insertion on the reply side and the view
  state machine are separate boundaries. The Boolean control uses
  a constructed key `0x1000` and the original typed getter. The
  report input varies separately. The model's integer constructor at
  O `0x345604` and the view's reader at V `0x15820c` operate on
  the same object. The emulator receives no host-written status,
  call result, queue element or UI decision from this harness.

## The earlier audio release

In A3 and B1, ADF controller `0x641801bc` went to state 3.
The Zoom NR EE driver at `0x6438d314` had +0x24 = 4 and +0x28 = 5.
At `0x639eefec` the code compares the value at shared offset +0x1f8
with 3 before issuing the close command. It read 2 on **905** consecutive
VD counts in A and **919** in B. The close callback
was still outstanding when the next audio submission arrived.
The endpoints are finite observation windows.

**The value 2 alone does not classify the result.** The other
two completed releases reached `0x639eef5c` with driver state 2
and used the direct close path. A3 and B1 entered it with state 3.
The following independent controls used only QMP for input and
bounded paused RAM checkpoints. There was no TCG plugin, GDB stub
or single stepping. All three observed shared word 2 after release.

| Control | First late VD | ADF state / sequencer | Next attempt | Final VD |
| --- | ---: | --- | --- | ---: |
| m41-control | 1413 | 3 / 8 | create only | 2084 |
| m44-control | 1568 | 3 / 8 | create only | 2238 |
| m46b-control | 1674 | 0 / 0 | second closed movie | 2303 |

The ADF state was read at PA `0x041801cc` and the sequencer at
`0x0417f7cc`. The driver pair is PA `0x0438d338` and `0x0438d33c` and the shared
word is PA `0x3e9785f8`. The application evidence here does not
establish how a physical DSP processes a frame or when it replies.

## Inputs and setup

Run from the repository root with the pinned Python dependencies and
the owner's ILCE-6400 2.00 extraction. The dependency list and all
42 ELF pins come from [E2749's linker](../../tools/research/elf_linked_specs.py).
The additional view pin is [VU2](../../tools/research/viewunified2_process_scope.py).
The executable segments and relocated data in the CPU tests are
read-only. A missing dependency or mismatched file is an error.

```sh
python -m tools.research.unpack_firmware firmware/ILCE6400V200.exe
dev=firmware/extracted_ILCE6400V200/firmware.tar_unpacked/0700_part_image/dev
python -m tools.research.movie_start_readiness --dev "$dev"
python -O -m tools.research.movie_start_readiness --dev "$dev" --reverse
PRISM_MOVIE_DEV="$dev" python -m unittest -v tests.test_movie_start_readiness
```

The 2,556-byte deterministic JSON including the final LF has SHA-256
`f5a3eb561a43c6d1a7db21bae476eb74f261acdb4bd7c5ec84dae97cfcd7f31b`.
Both independent extractions matched across Python 3.15.2 and 3.13.18
with Unicorn 2.1.4 and both load layouts.

### Optional private recording checks

These runs used the Q7 HD60 50M setup in E6400007, QEMU 11.1.3
`5c15d557b402cff26bb1d005986011099a7568df2eef8b5cfd908454a7d6a782`
and saved boot `f0ebc89dc74f0fb7ce5ad6960f1dd37e47e1559e90e214bd89717048a395e81a`.
Restore a fresh instance, use its own executable maps and mount a fresh
virtual card. Follow the [TCG workflow](../TCG_TRACE_WORKFLOW.md).
The [P43 probe profile](manifests/2400027-movie-start-probes.tsv)
has columns for provider, hexadecimal offset, probe ID and optional
dereferences. `av` uses absolute addresses. Add the executable base
of each other provider from the matching `im.elf` process maps.
Set ring capacity to 0 and the event limit to 95,000. The trigger VA
is the plugin's instruction address. At 16 sites the separately
sampled R15 can precede the instruction by 2–20 bytes. The validator
admits only the measured offsets and checks every probe counter,
dereference, address, width and mode.

Use the stock movie button for both transitions. First and later hold
times were 17 and 20 host seconds in A, 20 and 22 in B. Wait 28 seconds
after stop and four more before the next request. Quit after the first
incomplete attempt. Timing changes which path runs. Preserve the new
log's digest and the number of attempted starts for replay.

```sh
python -m tools.research.movie_start_readiness --dev "$dev" \
    --tcg-log "$work/m43-hd/tcg.jsonl" --maps "$work/apmap1/execmaps.txt" \
    --tcg-sha256 1cff8f6be00d1c145f1b95939982592b8862622b61337386182273a579c1ac26 \
    --attempts 4
PRISM_MOVIE_DEV="$dev" PRISM_MOVIE_P43="$work" python -m unittest -v tests.test_movie_start_readiness
```

| Session | Trace SHA-256 | Report SHA-256 with recording checks |
| --- | --- | --- |
| A, m43-hd | `1cff8f6be00d1c145f1b95939982592b8862622b61337386182273a579c1ac26` | `282a37604a4c94da7bf48329de2b39f11f8e0e731a81572757f1e156a3fc9aa7` |
| B, m43b-hd | `05c8ba570eaca125fbebe27ba271f5634f7abe0d75046a3f8f02bb1985de604b` | `f51641651bb4b1bbeec4cfcf61985e4266e232f6b92d9436b4d0b69b94c08de0` |

The executable maps file has SHA-256
`9e46d72cf0c55fb636b9793b6ba676f2929a03ad283bcc1ef15829a299be8b5c`.
The [optional checker](../../tools/research/_movie_readiness_trace.py)
binds the manual query to the observed result object, selector,
audio writer and recorder sequence for this profile. It rejects a
missing intermediate event or a partial final query. The chronological
audio-release counts above come from the separate `stop_state`,
`z_change` and `progress5` probes and the QMP cuts. No proprietary
inputs or raw traces are included.
