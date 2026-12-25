# ILCE-6700 AP/CP co-sim: next-session handoff (2026-12-24, current through E6700066)

This file is the handoff only: current state, open items, next steps. It holds no rules; the rules are in
[AGENTS.md](AGENTS.md) (ILCE-6700 research) and `emulators/qemu-a6700/AGENTS.md` (emulators checkout).
Older handoffs: [docs/archives/next-session-history-2026-12.md](../archives/next-session-history-2026-12.md) and Git.

Look things up on demand: `python -m tools.research.knowledge_map query <id|address|term> --short`, then the one
section you need of [FINDINGS.md](FINDINGS.md), [INVENTORY.md](INVENTORY.md), [frontier/F33.toml](frontier/F33.toml) or
[A6700_SESSION_SETUP.md section 3.11](../A6700_SESSION_SETUP.md#311-rom-only-power-on-a6700-power-on-e6700020-e6700059).

**The simulator is not complete.** The section "State after E6700066" is newer than the rest of this file and wins where
they differ.

## State after E6700066 (2026-12-25, emulators `fd47a9d`; no evidence records written yet)

Seen in co-simulation runs, each on the build of its own package:

- Photos: developed pictures as JPEG files on the card (RAW+JPEG setting), playback of them, six quick shots in a row.
- A generic lens on the mount (AF/MF switch at MF by default), aperture and focus drive, automatic exposure.
- Movie live view (no recording), a 64 GiB UHS-I card, the CP's SPI link to Adam.

`fd47a9d` as a whole has host tests and the boot head only, **no co-simulation run**; simulator runs are paused by the
owner. Three branches are finished but not proven by a run: `fc-dgain` (digital gain, exposure at F11), `en-sacore`
(CP audio cores and ring, for a photo after the movie position) and `fb-af7` (contrast autofocus).

Next: one integration branch of the three; one run at MF (photos, F11, movie, photo after movie) and one at AF; then the
evidence records and model pages for this section. Still open: photo after the movie position, autofocus, brightness
jumps between quick shots, thumbnail bars, HEIF, movie recording, audio.

## What works

From ROM, the way the camera boots: shooting screen with colour live view (a test pattern), menus, keys, dials, touch,
eye sensor, hinge, SD card, idle Wi-Fi and Bluetooth (E6700052 to E6700057); playback of card pictures, upright
(E6700059, E6700061); return from playback to live view, also through MENU (E6700065); a shot that ends in live view
with the buffer count 1 and no camera error screen (E6700064, with assumed MCU revision and shutter times; no file, and
the CP stops about 10 s later); power-off by the switch with the setting kept (E6700060). Stand-ins and assumptions are labelled in
those records (test scene, battery stand-in `darwin-battery-sim`, pin levels). All new models are default on with `=off`.
Speed: a run resumes its own boot at 6.0 s; the running simulator needed 8.7 host s per guest s when measured, more on a
loaded host or with traces (E6700051).

## How to run

```sh
(cd ../emulators/emulators/qemu-a6700 && PRISM_RESEARCH_ROOT=<this checkout> sh a6700-build)   # prints QBIN=
export A6700_QBIN=<that QBIN>
python -m tools.research.a6700_sd_fixture --out <card.img>                                     # once
caffeinate -i python -m tools.research.a6700 power-on --run-dir <fresh> --sd-card <card.img> --keys <keys> --budget 17
```

Standard start keys, the first two lines of every key file (ENTER alone switches the camera off; E6700060):

```
3000 up tap 100
4000 enter tap 100
```

`caffeinate` is macOS; a host that sleeps kills a run. The first run of a new binary or option set boots for real (leave
it untraced to store the boot checkpoint). Keep runs short and ask one question per run.

## Open work, in order

1. **Development and JPEG** (in progress on an emulators branch; no result recorded). Starting point (E6700064): the CP
   flag wait 0x48CB86 (bit 0x8000, 10 s) times out, the CP stops on an unmapped write at 0xF54C1000 about 10 s after the
   shot, and no development unit is started. Then the JPEG encoder (`hw/misc/a6700-cpjpeg.c` decodes only), the file on
   the card, the review picture and a second shot. MkOpen is done (P11.17 is a CP output; the wait is on CP P11.15).
2. **Lens** (in progress on the emulators branch `ec-lens`, not on main; no result recorded). Static base: E6700063,
   [C31](models/C31-cp-lens-detect.md). Tap focus and AF need it.
3. **Mode dial turned after boot** (new item, being checked; no result recorded).
4. **Review findings** of the shutter and AP engine models (E6700066 section 2: L1 to L3, low).
5. **Smaller:** one dark green frame at the first return from playback (E6700065); AP rc copy jobs and other SABIN
   programs; power-off while a card picture is shown (E6700060); empty exposure value after a second start
   (`--storage-from`, run `po-18`); battery percentage (no number shown; closed, not pursued); audio; movie recording;
   NPU / AF; a long stability run; selfie touch axis (needs one real-camera observation: does a tap on a footer icon
   open it; not possible for now, E6700055); Wi-Fi op_mode and scans (E6700057); `boot-uart` regression head on the
   current HEAD.
   Older, not scheduled: R2 acceptance step 3 (E6700031 section 7); F12 frozen, F26 (owner go-ahead per run), F27 paused.

## Regression heads (the one place for these numbers)

AP `boot-uart` head (`--stop-on-uart 'Brought up 4 CPUs' --budget 60`, runner passes `-smp 4 -m 4G`):

| Configuration | icount | guest ns | Since |
| --- | --- | --- | --- |
| Default (every default-on model on, `parallel-time` on) | **144,962,536** | 595,665,208 | measured on emulators `8906696` (build `89066966da33-a09a3e34`), since `parallel-time` became default on (E6700039, plan AF, patch 0021) |
| `scu-seed=off` control (`parallel-time` on) | **144,967,455** | 595,675,208 | measured on emulators `8906696` (build `89066966da33-a09a3e34`), since E6700039 |
| `parallel-time=off` control (the shared clock) | **145,053,219** | 595,710,400 | the default head through `058d077` (ROM-path plans D-T.1, E6700020-E6700034; run x-e3-default); reproduced on `8906696` (build `89066966da33-a09a3e34`) by `--machine-opts gpe-execute=on,hwtimer-irq=on,parallel-time=off` |

PC `0xffffff80082f4ad4` in all three. A default-on head that moves is a signal, not a failure, as long as the
`=off` control reproduces its value (E6700019 section 1): here the `parallel-time=off` row does, so the move is
the parallel-time change (E6700039). The `scu-seed=off` control was not re-measured with `parallel-time=off`.
The pre-AP-02 control (`defon-r1`, 145,058,138) is no longer a row here. A ladder build must reproduce the head that
matches its options (E9431). The heads are from the legacy `boot-uart` preset and were not re-run on the builds of
E6700052 to E6700063.

Binaries: build from the current `emulators` HEAD; a run on an older binary is no receipt for newer code. Check an
option with `strings $QBIN | rg '<option>'`.

## Live camera data and owner questions

Live-state captures: E9566 and the dumps of 2026-12-13 (E6700012-E6700018). Camera access rules: root `AGENTS.md`
section 2 and [AGENTS.md](AGENTS.md) hard rules; no go-ahead is open.

- One guarded read of 0x4002F000 on the camera's Darwin MCU would replace the assumed revision 2 (E6700064); no route
  to it is established [U].
- AP-14: accept a GIC saved-state change (every pinned rung refuses and must be re-pinned) to match the live
  288-INTID GIC?
- The selfie touch check above.
