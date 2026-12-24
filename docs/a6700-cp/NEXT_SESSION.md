# ILCE-6700 AP/CP co-sim: next-session handoff (2026-12-24, current through E6700063)

This file is the handoff only: current state, open items, next steps. It holds no rules; the rules are in
[AGENTS.md](AGENTS.md) (ILCE-6700 research) and `emulators/qemu-a6700/AGENTS.md` (emulators checkout).
Older handoffs: [docs/archives/next-session-history-2026-12.md](../archives/next-session-history-2026-12.md) and Git.

Look things up on demand: `python -m tools.research.knowledge_map query <id|address|term> --short`, then the one
section you need of [FINDINGS.md](FINDINGS.md), [INVENTORY.md](INVENTORY.md), [frontier/F33.toml](frontier/F33.toml) or
[A6700_SESSION_SETUP.md section 3.11](../A6700_SESSION_SETUP.md#311-rom-only-power-on-a6700-power-on-e6700020-e6700059).

**The simulator is not complete.** It cannot take a picture, has no lens, no audio and no movie recording, and does not
return to live view after playback.

## What works

From ROM, the way the camera boots: shooting screen with colour live view (a test pattern), menus, keys, dials, touch,
eye sensor, hinge, SD card, idle Wi-Fi and Bluetooth (E6700052 to E6700057); playback of card pictures, upright
(E6700059, E6700061); power-off by the switch with the setting kept (E6700060). Stand-ins and assumptions are labelled in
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

1. **Still capture** (E6700062, E6700058; F33-H6; model files [X1](models/X1-darwin.md), [C35](models/C35-cp-camcore.md)).
   The full raw frame reaches CP RAM and the CP sequence ends; the camera then shows its error screen, because the Darwin
   shutter step never sees the three curtain events.
   - (a) Set the value read at 0x4002F000 (revision byte = value & 3, plus 1) as an assumed parameter giving revision 2.
     First step: the model option in `hw/arm/sony-a6700-darwin.c` (row `blk-2f000`), labelled [A]; then one run with the
     keys `12500 shutter-half press`, `13500 shutter-full tap 1500`, `16000 shutter-half release` and
     `--window-trace "mem=off,cov" --window-trace-dw "mem=on,cov,watch=0x426680A8+4:w" --budget 17 --max-wall 3500`,
     to see which pins and what drives INT00 (0x1594A). Only a real-camera read can settle the value: owner decision.
   - (b) Curtain model: before the arm the sensor reads below 509 (10 bit), then crosses up, down, up, and ends above 521.
   - (c) The CP's MkOpen wait (P11.17 from Darwin, source unknown), then the development units: take their start writes
     from `--window-trace-cp "mem=on,cov"` over 0xF4000000..0xF43FFFFF and 0xF55A0000..0xF55EFFFF.
   - (d) JPEG encoder (`hw/misc/a6700-cpjpeg.c` decodes only), file on the card, review picture, second shot.
2. **Return to live view after playback** (E6700061; F33-H4). The CP side accepts the VGA-cache resize request and its
   SDF handler never gets it. First step, static: find the CP receiver of the queue 0x82830752 that answers or routes by
   header word. Then, with the playback keys of E6700061:
   `--window-trace-ap cov --window-trace-cp "cov,insn=1f9ea0-1f9ea4,insn_cap=10000" --budget 14`.
3. **Lens** (E6700063; [C31](models/C31-cp-lens-detect.md)). First step, static: decode the reply fields
   (`python -m tools.research.a6700_refs who 0xA76736`); then a `cp-lens` model (lens protocol, UART with DMA, pins).
   Tap focus and AF need it.
4. **SGC1 stop** (E6700062 section 4): the firmware clears +0x1000 and polls +0x1010 bit 16; the model only honours the
   run bit of +0x100C. First step: `hw/misc` and CP machine SGC1 code, then a capture run.
5. **Smaller:** power-off while a card picture is shown (E6700060); empty exposure value after a second start
   (`--storage-from`, run `po-18`); MENU from playback and a second return (never run); short dark green picture on
   return to live view; battery percentage (no number shown; closed, not pursued); ADC blade scan timer after a shot
   (host speed); audio; movie recording; NPU / AF; a long stability run; selfie touch axis (needs one real-camera
   observation: does a tap on a footer icon open it; not possible for now, E6700055); Wi-Fi op_mode and scans (E6700057);
   `boot-uart` regression head on the current HEAD.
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

- One guarded read of 0x4002F000 on the camera's Darwin MCU would settle item 1(a); no route to it is established [U].
- AP-14: accept a GIC saved-state change (every pinned rung refuses and must be re-pinned) to match the live
  288-INTID GIC?
- The selfie touch check above.
