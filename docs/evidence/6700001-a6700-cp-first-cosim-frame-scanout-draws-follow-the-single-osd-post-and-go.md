# E6700001 - the first co-sim frame: the scanout tap shows 25 non-clear firmware draws on two OSD surfaces after the single OSD post and GO; the AP `sequence_display_setup::run()` completes on the mode-0 property-update path (resume run `gate-e6700001-h38-resume-r2`)

**Date:** 2026-12-13 · **Round:** E6700001 (follow-up of E9883) · **Type:** one gated resume run of 28000 epochs (rung `e9883c-e32000` -> epoch 60000) with the scanout tap, plus a static decode of the `appFw.so` display-setup sequence; no camera access, no probe, no model change.

Labels: [O] observed, [I] inferred, [A] chosen, [U] unknown.

Id note: `knowledge_map next-ids` printed E6700002 (the highest notes folder `e6700001` bumps the record counter); this record uses **E6700001**, the id of its working notes `notes/e6700001/` (git-ignored), following the E9883 precedent (the record takes its notes-folder id). Claim: **C6700001**.

## Inputs and tools

- Resume rung `e9883c-e32000` (identity_sha256 `2afe2cef7b3d0380e3767b5cb11dd788a99520b7fb9f8c6bf74189210ef0ec29`), binary `e9883-vout-ready-c5911a99` (sha256 `c5911a99eb1627afafc3255a39fe351c36e7e609c242734f032ab432d924f17e`), emulators `3e53b79` (`cp-vout-ready`) on `c381ddc` (`cp-disp-latch`) and `d39046a` (`timebase-boundary`); preset `e9883-head`.
- Gate plugin sha256 `22b50fd857a085246f6a69097a683f1dfa8f99ac9b364cbec532244b62b47f77` (identical to e9883). AP gates: 25 (`notes/e6700001/scripts/e6700001.ap_gates.txt`, sha256 `f4a036a092d6bd09c645563e24cb6ec695b64f32c599763874750696e7e9b837`) = the E9877 set (12) + 13 new run() poll/branch gates. CP gates: 164 (`gate-e9883-cold.cp_gates.txt`, sha256 `e4b9f588a36cdf69f69f38c79dd6fc8209d42d6774423275bad92090df267614`), including the 8 `E9883_F481_*` late-dispatch gates (H37 piggyback).
- Scanout tap via `--ap-opt` (the P-004 R2 supported channel; `ap_standins` -> `AP_MACHINE_OPTS`, `a6700_runspec.py:366`): `display-scanout=on`, `scanout-dir=/home/simon/a6700-runs/e6700001-scanout-r2`, `scanout-console=off`. The AP option check passed on the QEMU command line.
- Command: resume (loadvm rung `e9883c-e32000`), stop epoch 60000; launch script `notes/e6700001/scripts/launch-e6700001.sh`; run dir `gate-e670001-h38-resume-r2`. `--dry-run` passed. 28000 epochs, 336.1 s wall (12.0 ms/epoch), verdict `reached` (epoch 60000).
- Static side: `appFw.so` (`artifacts/firmware/a6700-2.00/rootfs15/lib/appFw.so`) via `a6700_strmap` + `a6700_disasm` (Ghidra 8090 `a6700-appfw-full`): `model::sequence_display_setup::run()` = FUN_0334dd84, `run_after_update_display_output` = FUN_0334dc94, `set_lcd_brightness` = FUN_0334da58.

## r1 abort (the tap gap) [O]

Run r1 (`gate-e67001-h38-resume`) was aborted at AP epoch 51000/60000: the scanout tap never engaged. The tap tokens were passed via the deprecated `A6700_REBIND_AP_OPTS` env, which is consumed only on the binary-mismatch rebind path (`a6700_cosim_snapshot.py` env_ok/layout_ok); the exact-binary load (`ACCEPTED via exact-binary`) skipped it, so the AP `-M` carried no tap tokens (DEV_FRICTION F-306). r1's partial AP gate data is kept (section 1); the census question moved to r2.

## 1 The run() chain completes on the mode-0 property-update path [O]

r1 + r2 (deterministic: the DSETUP chain has identical plugin-seq values in both runs):

1. `sequence_display_setup::run()` (0x334dd84) fires once in the resume window for object `0x10c1780` (DSETUP_RUN x1, epoch 33620; the cold run's first object `0xf938c0` fired at epoch 20378, before the rung).
2. The first-query block is skipped: w22 = `[this+0x204]` != 0 (ldrb @0x334dde8, cbnz @0x334de64 -> 0x334e230) - POLL1 x0.
3. All polls pass: MID2 (0x334e110) x6=0, MID3 (0x334e190) x6=0, MEMBER_B (0x334e208) x0=0, MID1 (0x334e080) x6=0, FINAL_POLL (0x334e3ac) x6=0. (MID2/MID3/MEMBER_B hit on vcpu=2, the rest on vcpu=0 - the step chain spans execution contexts [I].)
4. Step code 0x66 is stored at 0x334e398 (STEP_LOG x0=0x66); 0x334e398 falls through into the final member-6 query (bl 0x35a5244 @0x334e3a4 -> cbz 0x334e3ac), so it is a flow point, not a return.
5. `run_after_update_display_output` (0x334dc94) is called (DSETUP_AFTER x1), mode word `[0x10c1780+0x1d0]` = **0** (DEREF addr=0x10c1950 data=00000000) -> the mode-0 property-update path (0x334dc04: collects `[this+0x1f0/0x1f4/0x1e8/0x218/0x21c]`, applies via 0x35940c4). `set_lcd_brightness` (mode 1) is never reached (DSETUP_BRIGHT x0); USLEEP_PATH/MEMBER_A/MID4/MID5/MEMBER_A2 x0.
6. `vdf_update_yuv` (E9874_AP_UPDATE_YUV) x0, `set_panel_out` (SET_PANEL_OUT) x1 in the window. The AP does not call update_yuv or brightness in the boot window - confirmed (matches the cold run).

## 2 The first co-sim frame: scanout draws follow the post and the GO [O]

CP in the resume window: OSD_BUILDER x1 (the cold run's second builder call was before the rung), OSDPIN_RX x2, **OSD post 0xBA525A x1, GO 0xB44A36 x1**.

Scanout tap (`e6700001-scanout-r2/draws.jsonl`), guest time 36.378-36.448 s:

| metric | value |
|---|---|
| total draws | 29 |
| non-clear content draws | **25** |
| surfaces | 2 (surface 0: seq 0-12, surface 1: seq 13-28 - OSD A/B double buffer) |
| kinds | fill16, fill16-blend, blit16-spc, blit8to16-spc |
| pattern per surface | clear -> fill16-blend / blit16-spc content -> full-window fill |
| pixel capture | per-draw sha256 + a surface JSON (`surf0-c0000-draw0000000000000002-640x480-rgba4444.json`); tool label "diagnostic draw-destination tap, not a panel or scanout model; pixels are guest DRAM bytes written by the model's execution of the guest GPE command" |

Ordering [O/I]: the draw burst (AP guest 36.378-36.448 s) follows the CP GO. GO is at CP icount 1724148533; the CP runctl maps icount 3.83G <-> guest 32.0 s and 8.64G <-> 41.6 s, so GO is about CP guest 27.8 s < 36.4 s. Wall time agrees: GO at wall_ns 53.63 s; the draws at about job+75 s (draws.jsonl mtime). [I] The ~8-20 s gap suggests the frame is drawn after pipeline-up plus scene init, not immediately after the GO. The AP/CP guest clocks drift (~5 s), so a per-draw post-GO attribution from guest time alone is approximate [U]; the wall-time ordering is robust.

**This is the first co-sim frame**: firmware-drawn non-clear OSD content with pixel captures, in a run with both real firmwares (AP `appFw.so`, CP `cpapp-b.bin`) on the default path. F31-H38's "no scanout draw is shown" is refuted; "the single post produces a frame" = yes [I].

Lineage clarification [O]: the co-sim scanout draws of E9838-E9859 (1452 to 11676, FINDINGS section (c)) were probe lineage - `cp-stub=on` / stand-in CP replies (the E9605 probe token); they do not satisfy "both real firmwares". This run carries no `cp-stub` (preset `e9883-head`; the CP options in the run log are `cp-vph-pnl-frame cp-camv-sync cp-mtg-ref-tick cp-sio-window cp-sio-xfer cp-sio-peer-bonobo` plus the default-on hardware models `cp-disp-latch`/`cp-vout-ready`) and the CP runs the real `cpapp-b.bin` (image sha256 `61b7fe5c...`). This is the first default-path real-CP scanout census.

## 3 H37 piggyback: the F481 late-dispatch records [O/U]

The 8 `E9883_F481_*` gates fired **94 times** (WORKER 0xBE6714, WORKER_LATE, DISPATCH 0xBE6848, H0 0xBE6902, H12 0xBE7144, REG_RD 0xBEF4D8, REG_WR 0xBEF59A, REGSVC 0xBEF226; capped with `max=`, some with `after=E9877_CMD_6BF5A0`). The records exist for the F31-H37 late-dispatch classification (constant type with a growing retry word = missing completion, versus periodic work); the deref values are not decoded in this round [U]. H37 stays open.

## Public-source consultation (standing)

`docs/a6700-cp/PUBLIC_SOURCES_SURVEY.md` §8 (DavidBuchanan314/ILCE-7M4-RE, pinned `38edb6daf`) was consulted this round as a lead only: §8.3 notes the Cetus (CXD90058) drives the LCD on the A7IV, i.e. the display path is CP-side - consistent with the draws following the GO on the CP display pipeline. No offset, storage/crypto assumption or BootROM procedure was transplanted; the GPE-issuer question stays [U] and is not answered by the upstream lead.

## Assumptions, failures, limits

- [A] The draw burst is a response to the single OSD post + GO (temporal ordering); the exact trigger/sequence connecting the GO to the draw burst is not traced [U].
- [U] Whether the draws are the AP UI stack coming alive (superseding F31-H24's "AP UI idle at the `/ #` prompt, nothing delivered to queue 0x902804B7") or a CP-side boot/splash display: the GPE-command issuer is not correlated with the AP UI state.
- [U] Who writes `[this+0x1d0]` (the display mode word) and `[this+0x204]` (the skip-state byte); the property identity of type 0x1a members 6/0xa/0xb (reflection dispatcher 0x3718384, table 0x146F6BD0, sent via 0x3714F68).
- One resume run, no repeat (r1 aborted; r2 is the clean run). The census is a single burst (29 draws); no redraw within 16+ guest s afterwards - whether the OSD refreshes live or the scene is static is [U].
- The AP/CP guest-clock drift (~5 s) makes a per-draw guest-time attribution approximate; the wall-time ordering is used for robustness.
- VOUT_*/SETOSDLAYOUT gates: 0 hits in the resume window (they occurred before epoch 32000 in the cold run, or the gate names differ) - not re-verified this round.

## Supersedes

- F31-H38 owner_note "no scanout draw is shown" and C9505 "there is no scanout counter in the run, so no draw count exists and no frame was captured": superseded by this record - the scanout tap shows 25 content draws after the post+GO. The row stays open for the post-GO sequence identity and the GO->draw trigger.
- NEXT_SESSION "Current frame-path blocker" (F31-H24, set through E9804): the display path has progressed (E9883 post+GO; this round's draws); F31-H24's "nothing delivered" no longer stands as the current blocker (whether the AP UI stack is the draw source is [U]).

## Next boundary

1. F31-H38 (continued): name the sequence that follows `sequence_display_setup` and what the AP waits for after the GO; trace the GPE-command issuer to name the producer of the draw burst (AP UI stack versus CP-side boot display) and decide whether F31-H24 is superseded.
2. F31-H37: decode the 94 F481 late-dispatch records (deref values: constant type with a growing retry word versus periodic) to classify retry storm versus intended work; name the `+0x094` done bit and the `+0x098` writer.
3. Tooling: make the scanout tap record `wall_ns` per draw (draws.jsonl carries guest_time_ns only) so post-GO attribution does not depend on clock-skew interpolation.