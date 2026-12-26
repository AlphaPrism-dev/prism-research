# E1300010. A saved preview frame holds the next shutter count at four

2026-12-26. ILCE-6400 v2.00. Historical QEMU data and bounded Unicorn replays.

**Changing the still EE request from AUTO to MAX left the next shutter count
at 4 in the saved preview context.** The original handler stored the new
request. The mode code read it and changed its intermediate value from 2 to
0. Two other inputs still constrained the result. In contrast, the resolution
request selected different imager geometry and delay values in that same
context.

This qualifies the paired results of [E1300008](1300008-avcam-still-ee-profile-and-shutter-count.md)
and [E1300009](1300009-avcam-cs-command-rows.md) for
[#1535](https://github.com/AlphaPrism-dev/prism-research/issues/1535).
The saved inputs come from an earlier emulator boot. The changed requests
are counterfactual experiments on private copies. The count has no measured
conversion to rear-panel frames per second.

## What was already in RAM

[E8146](8146-dfeout-resource-mask-lifetime.md) captured the packaged
warm-boot guest with modeled IIF1 in preview, then twice after the REC
button. All three 24 MiB QMP captures cover PA `0x035c6000..0x04dc5fff`.
They are indexed here at ORIL VA `0x635c6000`. Nothing below assumes
that a QMP capture is an atomic snapshot of all the physical devices.

Let F be `0x64350f04`, S = F+0x994 and A = F+0x266c. They are the targets
of slots +0, +8 and +12 in the primary vector at `0x6434ca54`. Each saved
12-byte frame record matches the packaged command table exactly at the
low byte of sequencer slot zero. Both the global settings and the frame
contain resolution 1 and rate 0. The policy byte at `0x6442ec9e` and
the scene word at `0x6431d644` are both 1.

| Captured fields | preview60 | rec60a | rec60b |
| --- | ---: | ---: | ---: |
| Input command word | 0x102 | 0x109 | 0x109 |
| Active key in both record and frame | 3 | 5 | 5 |
| F+0xb50 × F+0xb70 | 1996 × 800 | 1996 × 1122 | 1996 × 1122 |
| A+4, A+0x14, A+0x18 | 4, 4, 4 | 2, 2, 2 | 2, 2, 2 |
| F+0xa44, F+0xa50, F+0xed0 | 4, 4, 4 | 2, 2, 2 | 2, 2, 2 |

## What changes in the original code

A new guest takes only the captured data range
`[0x64046000,0x645a21e4)`. Executable pages, service table and GOT stay
from the updater. The verifier also compares every byte of the code
interval after the vector page up to `0x63dd6000` between the capture and
the updater. The historical control uses no changes to A.

For each of the four request pairs the stock `0x4033` and `0x40e1` handlers
run to return. The prefix `0x639276c4..0x635dced0` saves the previous frame
values in r7, r8 and r11, then stops at the snapshot service with r0 = 23,
r1 = 0 and no bound target. A separate `0x63be072a..0x63be073c` window
copies 0x948 bytes under r4 = F. The verifier compares the entire result.
This isolates the data operation. It supplies no service response or
concurrency guarantee.

Two independent windows at `0x639276dc` and `0x639276e0` reach the flag
services for ID 26, with masks 0x10 and 0xffffffef respectively. Both
stop before the unbound BLX. The main VD_Pre interval starts at
`0x639276e4` with the original saved registers. It calls the
[path selector](0550-qemu-a6400-path-selector-already-accepted-0x3003.md)
at `0x639276e6`. The byte at `0x6448f9f7` is clear in all three captures.
The applicator returns at `0x638e83be` without reaching `0x638e82ea`.
The experiment leaves any intervening changes from the unserved events
and other tasks unverified.

- Preview, HIGH. Both rates retain the existing key 3. The observed
  interval contains no store to `0x6434cb50` or F+0xa64, including a
  same-value store. The previous command lookup at `0x63928934` uses r11 =
  0x102 and a different destination, SP+0x400. The window ends at
  `0x635dcf40`, r0 = 26, r1 = 0x4000, LR = `0x639289c5`.
- Preview, STD. Both rates produce and store key 1. The imager record
  changes to 1996 × 570, while H and V stay 619 and 1940. Both DFE
  parameter-family calls use drive 0x15. The first stop is `0x635dcfb4`,
  r0 = 17, r1 = starting SP − 0x74, LR = `0x63d4bfbb`.
- Both recording captures. All eight first windows retain key 5 and the
  original geometry. They reach `0x635dcf5c`, r0 = 27, r1 = `0xfffffffb`,
  LR = `0x639286a1`, before either tested load. They end there. This gives
  no prediction about how recording proceeds after the event.

The independent post-event interval uses the same partial RAM and a
fresh stack carrying the selector at +0x430. The default experiment stops
before the delay store. The opt-in latch consumes one write and its exact
readback as in E1300008. The interval ends at `0x63928d8a`. In preview,
resolution changes the delay word from 48600 (HIGH) to 46278 (STD).
Neither word has been calibrated against an external clock.

## Two inputs mask the rate difference

1. At `0x63927bba` the guest reads F+0xbc. The rate hint at F+0xeb8
   becomes 2 for AUTO or 0 for MAX. The code at `0x638fadca` takes
   A+4 = 4. The comparison at `0x638fadd4` skips the hint override when
   this input exceeds 1. Both requests therefore give selector 4 at
   `0x639286d0`.
2. `0x638fb4e0` handles both active and pending counts. The pending
   input comes separately from A+0x18 at `0x63928b14`. In this context
   values 0 and 1 give 1. Higher inputs round up to even and clamp at
   128 in the tested range.
3. `0x63928bd8` loads the active result. Values above 1 become 2 here.
   The row selects the A+0x14 path at `0x63928c30`. The comparison at
   `0x63928c32` applies this second lower bound. If the result exceeds 1,
   the call at `0x63928c3e` rounds it up to a multiple of 2. The observed
   phase is even. The store at `0x63928c62` therefore writes 4 to F+0xed0.

The following controls show the active result and final shutter count.
Only the three listed inputs differ from the saved data. The same outcomes
hold for both resolutions.

| A+4 | A+0x14 | A+0x18 | Active AUTO / MAX | Pending AUTO / MAX | Next AUTO / MAX |
| ---: | ---: | ---: | --- | --- | --- |
| 4 | 4 | 4 | 4 / 4 | 4 / 4 | 4 / 4 |
| 1 | 4 | 4 | 2 / 1 | 4 / 4 | 4 / 4 |
| 4 | 1 | 4 | 4 / 4 | 4 / 4 | 2 / 2 |
| 1 | 1 | 4 | 2 / 1 | 4 / 4 | 2 / 1 |
| 1 | 1 | 1 | 2 / 1 | 1 / 1 | 2 / 1 |
| 5 | 1 | 4 | 6 / 6 | 4 / 4 | 2 / 2 |
| 1 | 3 | 4 | 2 / 1 | 4 / 4 | 4 / 4 |

Across 53 distinct preview input triples, eight distinguish the two rates
at F+0xed0. Every distinguishing triple has both A+4 and A+0x14 at most
1. The sweep covers the full product of A+4 in {0, 1, 4}, A+0x14 in
0..5 and A+0x18 in {1, 4}, plus individual rounding and saturation controls
up to 129. These are selected tests, not a population frequency.

## Inputs and setup

Run [the optional history verifier](../../tools/research/avcam_ee_history.py)
with the pinned updater from E1300008 and the E8146 directory. The private
captures are neither distributed nor reconstructed by this tool. Without
those files the [packaged table experiment](1300009-avcam-cs-command-rows.md)
is independently reproducible.

| File under HISTORY/run60 | Required SHA-256 |
| --- | --- |
| preview60.bin | `5b3c6a95a666b90777d38906b4fc075f76c168cc2be6ace9bf13474cfc948ae6` |
| rec60a.bin | `98bf264b6a48e8031f6b972f5128dfe5c0592ab75acec42a149d664beeb4aad1` |
| rec60b.bin | `ce177351b45b61325c622578900af45454139788ffa0aba36d85fb84cf079c3d` |

```sh
python -m unittest -q tests.test_avcam_still_ee
out=$(mktemp -d)
python -m tools.research.avcam_ee_history --history "$HISTORY" "$IMAGE_A" > "$out/default-a.json"
python -m tools.research.avcam_ee_history --history "$HISTORY" --reverse "$IMAGE_B" > "$out/default-b.json"
python -m tools.research.avcam_ee_history --history "$HISTORY" --delay-latch "$IMAGE_A" > "$out/latch-a.json"
python -m tools.research.avcam_ee_history --history "$HISTORY" --reverse --delay-latch "$IMAGE_B" > "$out/latch-b.json"
cmp "$out/default-a.json" "$out/default-b.json"
cmp "$out/latch-a.json" "$out/latch-b.json"
```

The CPython 3.15.2 and optimized 3.13.18 runs used Unicorn 2.1.4 and
the two E1300008 updater extractions. Each receipt covers 220 cases and
1,752 execution windows per pass, once with and once without CPU observers
at each of two scratch layouts. Of 212 preview cases, 106 retain the
existing profile and 106 select the other one. The eight recording cases
end at the event service. LF output SHA-256 digests are
`afd24f44aeabe18d88c34f1928df140960abc48a7356e75ac0a1de7826807185`
by default and
`09540cae863b5e237e1df5443f594c6295eb5a75538f4043110349d0b84c4472`
with the delay latch. Reversing the layout and case order reproduces both.

All inputs use private guest RAM. The experiment neither accesses camera
hardware nor starts a new QEMU session. A first pass saved the image ID
after refreshing F and expected one CS lookup. The unchanged-profile
branch made a second lookup with the wrong previous ID. The final replay
uses the original pre-refresh saves and checks both commands and destinations.

**Next boundary.** Identify the producer of A+4 and A+0x14 under matched
illumination, shutter and exposure settings. Then compare the active records,
the time between exposures and distinct panel frames. The request names
and a single RAM count cannot answer that timing question.
