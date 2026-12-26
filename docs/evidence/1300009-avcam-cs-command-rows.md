# E1300009. Which packaged CS command rows consume the two still EE controls?

2026-12-26. ILCE-6400 v2.00 updater, verified offline. Six complete rows
(`02`, `04`, `12`, `1c`, `41`, `47`, hexadecimal) reproduce both the
imager profile change and the shutter-count change in
[E1300008](1300008-avcam-still-ee-profile-and-shutter-count.md).
This time the original program supplies all 12 control bytes. The two
shutter selectors disagree on AUTO in all six rows. Only the first value
reaches the ZAF comparison in these cases.

## Inputs and setup

The [verifier](../../tools/research/avcam_ee_commands.py) uses the same
[image, environment and window policies](1300008-avcam-still-ee-profile-and-shutter-count.md#inputs-and-setup)
as E1300008. The only required external input is the ILCE-6400 updater's
`nflasha3_unpacked/av-cam.bin`, ORIL base `0x635c6000`, 16,674,456 bytes,
SHA-256 `90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e`.
Run the following with two local extractions.

```sh
python -m unittest -q tests.test_avcam_still_ee
out=$(mktemp -d)
python -m tools.research.avcam_ee_commands "$IMAGE_A" > "$out/default-a.json"
python -m tools.research.avcam_ee_commands --reverse "$IMAGE_B" > "$out/default-b.json"
python -m tools.research.avcam_ee_commands --delay-latch "$IMAGE_A" > "$out/latch-a.json"
python -m tools.research.avcam_ee_commands --reverse --delay-latch "$IMAGE_B" > "$out/latch-b.json"
cmp "$out/default-a.json" "$out/default-b.json"
cmp "$out/latch-a.json" "$out/latch-b.json"
```

Measured with Unicorn 2.1.4 on CPython 3.15.2 and optimized CPython 3.13.18.
Both guest layouts ran with and without CPU observation hooks. Each pass
includes 768 direct helper cases and 384 independent frame cases. Order
reversal includes the command handlers. LF output SHA-256 digests follow.

| Policy | Windows per pass | Receipt |
| --- | ---: | --- |
| Default, stop before delay store | 5,430 | `a56f745833fe96665eca2c5f9dd4b7aef074a9642bcf28a9f19d1989fefef8e8` |
| Single private delay latch | 5,690 | `d0bac30971e921baf83cda7ef135c312e8466fa79fe7099ae1e6dc6147bfd4ee` |

## Source of the control bytes

The original initializer window at `0x638e7eec..0x638e7f76` sets up the
halfword slots in the mode sequencer at `0x64330600`. The control supplies
only the slot-zero choice through `0x63d38186` with index 0 and value
`0x0100 | row`. It keeps all other slots as initialized. The full scheduler
and any user action that might request this row are outside the experiment.

The frame window now starts at `0x639276ea`, r4 = GOT, r5 = F, r6 = the
primary vector and r10 = flags. The two saved halfwords in r7 and r11
come from F+0x14 and F. The original code calls `0x638e8410 → 0x63d380e2`
for slots 0, 2, 1, 3, 5, 4, 6, 8, 10, 9, 12 and 11. At `0x6392776c`
it passes the image ID in F and the output address F+0x1018 to the
CS_Command.cpp lookup `0x638f54a4`. Its UXTB takes the low byte, then
the CMP at `0x638f54a6` accepts indices 0 through 95. The address is
`0x63e1f978 + 12 × index`. A three-register load and store at
`0x638f54c8/ca` supplies the exact 12 bytes at S+0x684. All three stores,
the final bytes and slot order are checked.

The direct helper controls use high bytes 0, 1 and 255 with every low
byte. All 288 valid cases match the packaged row and retain both guards.
The 480 other calls stop at the fatal diagnostic entry with line 0x80,
LR `0x638f54bd` and an untouched destination. No error handler is answered.

## Frame results and exclusions

The rate load at `0x63927bba` executes in 48 of the 384 cases. The
resolution load at `0x638f6216` executes in 46. The counts measure these
two specific instructions. A load alone says nothing about a completed
profile update. The first window ends at the following boundaries.

| First stop | Cases | Observation |
| --- | ---: | --- |
| `0x635dcf5c` | 252 | Flag 27, mask `0xfffffffb`, no active key store |
| `0x635dcfb4` | 58 | Original active key store before the lock request |
| `0x6393ff0c` | 56 | ModeChangeable / IsMovieFormatComp diagnostic, both arguments 1 |
| `0x63ce05aa` | 12 | Entry with null r0, before the first object read |
| `0x6376319e` | 6 | Before an unsupported read of `0xf3c300e0`, LR `0x6379d653` |

Row 4a publishes key 0x11 in all four cases. The imager record load is
absent and its key field remains zero. Row 03 encounters the peripheral
boundary before selecting a profile on MAX. On AUTO it reaches the
lock boundary first, then the same unsupported read in the later window
with the latch enabled. The default experiment stops before the delay
write in all 54 ordinary profile cases.

The optional later windows reach ZAF for the following 13 complete rows.
Each row runs STD and HIGH with both AUTO and MAX. The two mode bytes are
the only differences within each four-way group. Each run retains the
same scene and policy inputs of 1 as the paired E1300008 cases.

| Rows (hex) | Key, STD → HIGH | Active count, AUTO → MAX | Pending count | ZAF value, AUTO → MAX |
| --- | --- | --- | --- | --- |
| 02, 04, 12, 1c, 41, 47 | 1 → 3 | 2 → 1 | 1 | 1 → 0 |
| 18, 1a, 1e, 1f, 32 | 1 → 3 | 1 → 1 | 1 | 0 → 0 |
| 3c | 3 → 3 | 2 → 1 | 1 | 1 → 0 |
| 05 | 1 → 1 | 1 → 1 | 1 | 0 → 0 |

For example, row 02 has the rate-read flag at S+0x688 but lacks bit 3
of that byte. The earlier reference fixture had both bits set. The active
selector still feeds the next shutter word. The pending selector takes
a different value on AUTO. Row 32 has bit 1 set but uses stage 6, so
the rate load is absent. This is why the test checks both bytes.

The initial HS report now reaches an unbound allocation at `0x635dd4bc`
with ID `0x8f013a`, length 64 and LR `0x638e8c53`. An early attempt to
run to the E1300008 notification boundary instead faulted on that missing
service. The verifier now checks the earlier boundary and the report's
command byte. The independent index-2 copy at `0x63926c94` starts with
no supplied allocation result. In 14 later ZAF cases the original code
requests a mismatch report. The remaining 38 reach the matching branch.

These experiments qualify the table consumer, the selected inputs and
the explicit stops. They do not measure sensor cadence, autofocus quality,
physical frame delivery or the probability of entering a particular row.
Testing an observed frame next requires its existing selector values and
the lower bound on the final shutter count. Both can survive across frames.
