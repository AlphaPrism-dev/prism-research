# E1300027 — Follow an SA1 stop from the ARM writer through the DSP and back

2026-12-27. ILCE-6400 v2.00. Offline ARM and ZIMA execution,
full-system QEMU captures and separate plugin-free controls.

**The original ARM and DSP windows reproduced every byte at 25
handoffs in 12 movie sessions.** They also reproduced all twelve
20-byte close commands. The comparison covers four formats. It includes
thirteen early stops in which ARM changes one producer cursor on
each side of the DSP response. A comparison that accounts for only
the DSP's three stores misses these writes.

The [original scalar programs](3600028-vcdcodec-sa-zoom.md) supply the
controller and its worker. The new [ARM replay](../../tools/research/avcam_sa_handoff.py)
builds the loader table, posts the request and consumes the resulting
word using the original code in `av-cam.bin` and `vmlinux.bin`.
The [full-system measurements](../../tools/research/_avcam_sa_trace.py)
check the corresponding behavior of the
[optional emulator change](https://github.com/AlphaPrism-dev/emulators/pull/23).
The high-level device schedules a terminal operation once per virtual
poll when eligible. The physical clock, IRQ timing, PE activity and
camera response remain open.

## Why one stop can lead to two outcomes

The same driver at `0x6438d314` holds a primary state at +0x24,
a secondary state at +0x28 and a token at +0x30.
At `0x639eef50` a final stop entering with secondary state 3
uses `0x63d66190` to post 2. A separate path at `0x639eec94`
can issue that same request earlier. The store at `0x63d661a4`
targets +0x1f8 in the uncached share. The following instruction
mirrors the value at driver +0x104.

Both paths first request secondary state 4. In the next dispatch at
`0x639eefb0`, the primary state at `0x639eefcc` selects the continuation.

| Observed branch | Primary state | Next phase | Receiving code and result |
| --- | ---: | ---: | --- |
| Early stop | 3 | 2 | `0x639eeda2` permits another start on 0 or 3. A retained 2 reaches the diagnostic path. |
| Final stop | 4 | 5 | `0x639eefec` needs exactly 3. Other tested words return without a close command. |
| Final stop already in phase 2 | 4 | 5 | `0x639eef86` takes a separate direct route through `0x639eef00`. |

The ARM signal sweep covered all 256 byte values and five wider
counterexamples ending in `03` or `ff`. Only 3 admitted the close.
The original packet builder at `0x639eef00` constructs a 20-byte
message with first halfword `0x1394`, callback `0x63d662a1` at
+4, the token at +8 and function `0xb2` at +9. Sweeping all 256
tokens gave 256 distinct packets. The replay stops at `0x639ee654`
before delivery. In the full-system traces the corresponding
`0x13` callback at `0x639ef128` has the same token.

The state notification at `0x639eec2c` is a boundary. The harness
checks the requested state and starts a separate window with that
observed input. It never runs through an unimplemented logger or
supplies a return value for a missing service. The view and model
consequences are covered in
[E2400027](https://github.com/AlphaPrism-dev/prism-research/blob/b59771158150116934e1b895745ded71491a0cf9/docs/evidence/2400027-movie-start-readiness.md).

## Boot and address identity

The original code at `0x63a7d1fe` loads the selected control block.
The two inputs at +0x31 and +0x36 are `ef` and `de`. The first
table byte is translated from `ef` to `d9`. `0x63a71cc8` resolves
the entries and checks the SABIN headers. The two payload addresses
stored at `0x63a7d24e` and `0x63a7d27c` are 512 bytes past the
original file origins. The third lookup uses selector `fb`.

| File | Slot within the 39-entry row | ARM VA | PA | Full size |
| --- | ---: | ---: | ---: | ---: |
| `sa_integenc.bin` | `0x1c` | `0xfe000000` | `0xfe000000` | 380,804 |
| `sa_zoom_nr.bin` | `0x18` | `0xfe2cb680` | `0xfe2cb680` | 94,212 |
| `sa_zima_startup_minna1.bin` | `0x24` | `0x83fea000` | `0x23fea000` | 3,204 |

The table is 64 bytes at VA `0x83fe8180`, PA `0x23fe8180`.
Its SHA-256 is
`1a28d3ef91bc76c03f57bdf5b690bce00c110a95ebb6b5af0d2b9d40b0451a93`.
The verifier checks its entire content. It checks each 128-byte
header from the actual instruction trace and each complete image
in the corresponding paused recording checkpoint. The observed
SA1 operands at `0x63a6cf80`, `0x63a6cd68` and `0x63a6ca94`
give the mailbox table, share PA and startup entry, in that order.

The initial registration values are fixtures taken from the observed
rows. The read-only firmware table at `0x63e308f0` selects the index.
The first attempted 30-bit interpretation of the program words read
zeros at `0x3e000200` and `0x3e2cb880`. The physical memory trace
in m50 instead put the header reads at `0xfe000000`, `0xfe2cb680`
and `0x23fea000`. The complete files subsequently matched in m51,
including in the run without an instruction plugin. This pins the
ARM mapping. The internal address views of the scalar interpreter
remain the declared inputs in E3600028.

### Kernel services

[E2776](2776-idtdmm-d1a-idt-load-pa-backup-and-noncache-window.md)
identifies the original uncached address conversion. The ELF
relocations in `liro.ko` at +0x2e0 and +0x2e8 name
`arch_phys_to_noncache` and `arch_va_to_phys`. Both are
`R_ARM_ABS32`. The ORIL service header is `0x635c60b4`.
The words at `0x635c63b8` and `0x635c63c0` select ARM entry
points `0x6011f130` and `0x6011f410`. Those are the only
two populated service bindings in this replay. The guest maps the
share from PA `0x3e978400` to VA `0x9e978400` and loads its
signal at `0x63d661be`.

Each `:uc` reservation in `kemco.txt` runs from `0x60492d54`
up to the count check at `0x60492e80`. The decoded base, size and
attribute become the inputs to a separate original range importer
at `0x60495530`. This avoids the intermediate kernel print.
The limits at `0x604d8ca0` become `14000000 80000000 74000000
a0000000`. Paused cuts confirm all four words, the zero attribute
at `0x604f77e8`, the service binding, the loader gate at
`0x64497fb5` and the three registration rows on every session.

## Accounting for concurrent producers

P55 records the 512-byte share immediately after the ARM request
store and before the next receiver load. Each checkpoint is made up
of four adjacent 128-byte reads. The preceding 56-byte tail and
32-byte prefix at the writer allow the original request operation
to be checked independently on a copy. The middle of this input
comes from the post-store cut. The ARM writer is checked for its
exact two writes, one to the share and one to the local mirror.

For an early stop, dispatch can move an input cursor before the DSP
response. The first ARM window at `0x639ef248` selects the published
bank and stores the current pointer at `0x639ef24e`. P55 captures its
operand and its index. After the controller publishes the other
bank, `0x639ef27c` calculates a second pointer. It subtracts twice
the product of the words at SP+4 and SP+0x10 from the observed
input. The store at `0x639ef290` uses the new index.

In m56-60 the first early request was posted at VD 1195. The first
ARM update moved +0x1e0 from `0x3e859e3c` to `0x3e85aa0c`.
The controller published bank 1. The second ARM path used
`0x3e8433a0 - 0x258` and changed +0x1e4 from `0x3e842e28` to
`0x3e843148`. At VD 1197 the first read agreed with all 512 bytes.
An earlier m55-60 experiment captured only the first ARM store and
left an unexplained +0x1e4 change. It is excluded from the matched
sessions. A rejected pilot profile had a duplicate address and
another launch used the wrong launcher path. Both ended before a
recording.

The scalar controller and worker restart only when a new SA1 program
loads. For another request in the same session they retain their
internal state. The only caller inputs allowed to change between
terminal iterations are +0x1c8, +0x1e0, +0x1e4 and +0x1f8.
For mode 9 the original peer commands are 1, 3 and 2. The controller
publishes the new bank, consumes the start and stores 3 last.
No PCM window is mapped in these terminal iterations. The observed
ordering within the interval constrains the reconstruction. It
does not measure the duration of a DSP instruction.

| Run | Format | Logged events | Sessions | Early / final posts | Close packets | First / later hold, host seconds |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| m56-hd | HD60 50M | 5,706 | 3 | 2 / 3 | 3 | 20 / 22 |
| m56-30 | 4K30 100M | 6,260 | 3 | 3 / 3 | 3 | 23 / 22 |
| m56-60 | 4K24 60M | 5,491 | 3 | 3 / 3 | 3 | 23 / 22 |
| m56-100 | 4K24 100M | 6,358 | 3 | 5 / 3 | 3 | 25 / 22 |
| m56-off | HD60 control | 8,482 | 3 | 2 / 1 | 2 | 21 / 22 |
| m56b-off | HD60 control | 8,199 | 1 | 0 / 1 | 0 | 18 / 20 |

The second 100M 24p session alone exercised four terminal iterations
in order, selecting banks 0, 1, 0, 1. In all four enabled runs the
closing poll saw 3 at the next recorded VD count. The early route
saw it two counts later. These are intervals in the emulator.

In m56-off the first two sessions took the direct route. The third
closed its movie but still read 2 on 337 closing polls. In m56b-off
the first movie closed, the next attempt reached channel creation
and the host saw 1,023 retained polls without another encoder start.
The offline controller still computes a transition for each disabled
case. The comparison keeps this counterfactual separate from the
unmodified receiver input. The first two controls in E2400027
reproduced the pending status and missing next start using QMP only,
without a plugin, GDB stub or stepping. The positive QMP-only run
m52-control produced four closed HD movies on the experimental build.
All observations are finite and depend on the input timing.

## Inputs and setup

Run from the repository root with its Python dependencies and the
owner's unmodified ILCE-6400 2.00 extraction. The ARM component
requires the following files in addition to the three pinned
programs in [E3600028](3600028-vcdcodec-sa-zoom.md#inputs-and-setup).

| Input | SHA-256 |
| --- | --- |
| `av-cam.bin` | `90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e` |
| `vmlinux.bin` | `12eeec829407595e28265f7d0db3b88c56f63a9f0fdd725c9c53c66a49643707` |
| `liro.ko` | `72cb5700d34ecac6f8a9475f05268e55c94bf972183884bdb0e6d95edc40d9f7` |
| `kemco.txt` | `5f9573148e6dc71d9ddf8f64de1311e6241a411eaba110288ae83f5cc02d50ca` |

```sh
python -m tools.research.unpack_firmware firmware/ILCE6400V200.exe
dev=firmware/extracted_ILCE6400V200/firmware.tar_unpacked/0700_part_image/dev
python -m tools.research.avcam_sa_handoff --dev "$dev"
PRISM_ZOOM_DEV="$dev" python -m unittest -v tests.test_avcam_sa_handoff
```

Without a recording the harness uses E3600028's constructed
mode `0x28` ring. Here the worker handles command 1. The resulting
word drives the same two ARM decisions. This is a separate control
from the mode-9 comparison. Each pass covers 796 ARM windows.
The run with instruction and memory hooks is checked against one
without them, with different stack fill and opposite traversal order.
The 1,126-byte JSON including its final newline had SHA-256
`1869feb79442d4079c63603126f6a52bda3bb6f37c6f544e1f18092ef4344ed6`
on two extractions with Python 3.15.2 and optimized 3.13.18.

### Optional private P55 comparisons

The [six-run ledger](manifests/1300027-sa-zoom-runs.tsv) pins each
private capture, log, report and count. The [probe profile](manifests/1300027-sa-zoom-probes.tsv)
lists 64 absolute instruction addresses, their labels and 41 optional
register-relative reads. Use the existing [TCG workflow](../TCG_TRACE_WORKFLOW.md)
with ring 0 and a limit of 95,000 events. The plugin's instruction VA
identifies the trigger. Keep the saved translation-block PC separately.

The source is QEMU 11.1.3 `005c61c0ef6f6ae615283440b4bb7be51b2c6ddd`
with [the clock change](https://github.com/AlphaPrism-dev/emulators/pull/21)
at `98172741b6a4921d5bc54b1563c3e14dd870784d`, [the VFX change](https://github.com/AlphaPrism-dev/emulators/pull/22)
at `5749df0eb2af990e4f451b1792040da387c34a8b` and [SA1](https://github.com/AlphaPrism-dev/emulators/pull/23)
at `438ad4adf8ccf21e9d1afd22c19f12d53a0bc54c`.
HD and 24p 60M use executable SHA-256
`ede67bdb4743560cbb12041f052923110b562051d5a4ee1abc3475672fe595bc`.
The other two formats include the ILCE-6000 overlay and use
`ce14d13cbab65d9cf6451a298841a61808c7d36d30a3f1ac7e723bd99215b42a`.
Use a fresh virtual card per cold boot, the stock movie button,
four host seconds between settled attempts, the corresponding movie
clock and box8 thumbnails. The 24p runs also use the VPH cadence
and odd (60M) or even (100M) SYSV phase. The disabled controls omit
the SA1 option only.

For each `cNrecord` paused cut keep SHA-256 pins indexed by hexadecimal
PA and raw files named `cNrecord-<pa>.bin` in the private directory.
The checker reads the three complete program windows above, 128 bytes
at the table PA, 16 KiB at `0x3e974400`, the four limits, 4 bytes at
`0x004f77e8` and `0x035c6014`, 12 at `0x035c63b8`, 1 at
`0x04497fb5`, 4 at `0x043a5c1c` and 52 at `0x043a378c`.
The optional check requires the finished capture manifest, P55
profile and log for that same process. No original binaries, data
samples or raw events are included.

The private manifest records the following fields. The digest on the
command line covers the JSON bytes, including any extra acquisition
metadata. Save the original measurements even if a later attempt fails.

| Key | Value from acquisition |
| --- | --- |
| `exit`, `finished` | QEMU exit status and completion time as a zoned ISO 8601 string |
| `manifest`, `qemu` | F01 package manifest digest and local executable SHA-256 |
| `boot.sequencer.step`, `cap` | Reached step 42 and configured trace limit 95,000 |
| `args` | Object with `cold` true, `profile` set to `p55`, `mode` as in the movie collector and `count` requested attempts |
| `arm`, `phase` | Integer 0 or 1 for the requested property and `off`, `even` or `odd` for field phase |
| `sa_properties["3"]` | Array of QOM values for `zoom-nr-release`, `movie-codec-hle` and `base` on SA1 |
| `logs` | SHA-256 strings keyed by `profile.tsv` and `tcg.jsonl`, both in the same directory |
| `samples` | Array of objects with `tag` such as `c1record` and `hashes` mapping lowercase unpadded `0x` addresses to SHA-256 strings |

```sh
python -m tools.research.avcam_sa_handoff --dev "$dev" \
    --capture "$work/m56-60/capture.json" \
    --capture-sha256 b8d3c63cd5f640ac0c3e5c8ee65c7b12a171f183248f727193edc2a432f3a73e
PRISM_ZOOM_DEV="$dev" PRISM_ZOOM_P55="$work" python -m unittest -v tests.test_avcam_sa_handoff
```
