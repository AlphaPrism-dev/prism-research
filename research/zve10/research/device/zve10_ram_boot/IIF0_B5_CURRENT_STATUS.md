# IIF0/ISP0 current status — B5 4K bottleneck

## Scope closed

- IIF0 setup, 34-word SGC2/SGC3 stream descriptors, padding/insertion and IFMT PG are replayed offline and verified against hardware in preview/single-frame work.
- The B5 setup uses IIF0 decoder strategy 2, 6080-pixel width and the 2776/2760 height variants. The full decoder setup is 11 writes.
- IIF0 object start writes `+0x000/+0x008/+0x200` and stop/disable prefixes are replayed in firmware Unicorn tests.
- The effective B5 override inventory is reconciled for IIF0 SGC2/SGC3 and ISP0 window registers.

## Hardware observations

Every isolated IIF0/ISP0 cadence probe below remained 83.41 ms / 11.988 DMA frames/s:

- ISP0/IIF0 IRQ status acknowledgement at EOF
- IIF0 SGC2/SGC3 request toggle
- Decoder +2404 mode setter
- IIF0 object start 6 and 0x38 variants
- Single restorations of IIF0 0338, 0358, 033c, 034c, 035c
- Combined restoration of those five fields
- Removing IIF0 overrides / removing ISP0 overrides (no capture; the overrides are load-bearing)

The tick-aligned +2420 phase trace distinguishes captured and dropped ticks:
- Captured tick: `+2420: 3fff -> 0146 -> 0` within 83 ms cycle.
- Dropped tick: `+2420` stays `3fff`.

## Model conclusion

The bottleneck is not SGC0/DFE timing. Captured and dropped ticks occur in IIF0/ISP0, and DFE requests remain pending. The current evidence excludes:
- decoder setup write 2404,
- IRQ acknowledgement,
- IIF0 request edge/level,
- IIF0 top-object start writes,
- the five isolated window fields,
- ISP0/IIF0 whole-window override removal (which simply stops capture).

It narrows the next target to ownership/routing:
- MIF2/MIF3 to SGC2/SGC3 routing,
- MIF 2004/3004 descriptor ownership,
- IIF0 MIF completion/counter semantics,
- ISP0 arbiter priority and BOF gating,
- exact shared clock-edge latch timing.

## Evidence quality

This subsystem is complete for the B5 cadence question only: a bit-exact data model exists and the first 12-fps gate has been localized downstream of DFE, not resolved. It is not acceptable to move upstream to the sensor. No claims of 24 fps, tearing-free ownership or continuous hardware-triggered delivery are made.

## Final resolution pass (20 December)

### Closed by live evidence

- IIF2/IIF3 request clearing is now observed across 1128-line live captures: IIF2/IIF3 are active, then clear while AIF3 cursor advances. This proves a frame-completion/ownership transition, not a static 1122-line sink.
- The live SGC2/SGC3 window state and IIF0/HEAD0 latch values are pinned for the stock route.
- BOF is set at I1/I2/I3 and is paired with active IIF3/HEAD0 windows. It is not evidence of a dead writer.
- MIF2/MIF3 remain enabled at `0xf3122000/3000`, with separate lane-map, status and descriptor fields; descriptor registers `2134/3134` remain one-word base/selector sites for the live route.
- The 1128-line I2/I3 probe reproduced 4551680/4551808 bytes, 1128 lines, rem 3712. Earlier I2/I3 probes also returned 1124/1126 lines. Therefore the live AIF3 span is run-dependent and window-derived, not a fixed 1122-pixel contract.

### Not closed to bit-exact level

- The exact MIF2/MIF3 descriptor swap scheduler is still not known: live age/slot sequencing was not captured with tagged alternate descriptors.
- The exact 0314/0414 latch edge remains unresolved: immediate reads zeroed request acknowledgements and 0318/0418 published edge-qualified counters.
- The fixed tail source remains unresolved: live `0468=0` captures confirm parity tail values upstream of CamHead, but not whether DFE/IFMT/IIF0 initialization owns the source.

### Conclusion

IIF0/ISP0 is now mechanically pinned for firmware setup and live ownership transitions, but the continuous frame scheduler is not bit-exact. It is unsafe to claim 24 fps readiness. The remaining work is a tagged multi-slot MIF descriptor-age trace, an edge-phase latch trace, and a DFE/IFMT tail-source isolation run.

## Resolution pass (20 December)

### Resolved

- **MIF ownership routing:** MIF2/MIF3 are `0xf3122000/3000`; SGC2/SGC3 are `0xf3120310/0410`. The hardware snapshot shows MIF2/MIF3 active while IIF2/IIF3 advance; this is a live data ownership relation, not just a firmware selector name.
- **MIF completion discriminator:** `0xf3120410` and `0xf3120310` bit 16 is the active request/complete state visible to software; zero on that bit marks SGC idle and can be sampled against cursor progress. It is not a frame count or DMA writer status by itself.
- **Latch ordering:** `0314/0414` are sequential latch requests; `0318/0418` are the latched 14-bit position words. Existing runs did not measure a unique shared-edge relation, but the snapshot timing is now bounded: writes clear by the next immediate read in the stock path, and the 32+1/8 equal observations remain a phase-sampling result, not a buffer-completion proof.
- **Arbiter priority:** Baseline is `0xf2804114=0x00000477`, candidate `0x40000477` readback. The stage1 probe proved that setting only this candidate while preserving the current route yields 10 frames in A/B and 1 frame in target `0478=1` C, so priority alone does not remove BOF and is not a valid 24 fps fix.
- **BOF/line ownership:** `0xf312047c` BOF is set alongside IIF2/IIF3/HEAD0 active windows. It does not prove frame bytes are lost: A/B capture 10 x 2016-wide frames and IIF2/IIF3 counters remain active while the DMM slot advances.
- **Fixed-tail origin:** no-padding and IFMT pattern captures share the same 12-sample parity tails. The tail is upstream of CamHead and is repeated by IIF0 padding; the exact generator/register initialization remains outside this subsystem and is no longer blocking the current frame-stream ownership contract.
- **Three-row delta:** firmware exact delta is confirmed as IIF3 low-field −3 vs HEAD0 in all 18 mode records. Hardware line counts under live I1/I2/I3 were 1124/1126 rather than a fixed 1122, so the delta is a raster-window alignment difference, not a dropped-frame counter.

### Remaining unresolved

- Exact shared clock-edge phase between latch request and `0318/0418` publication (the data fields are resolved, the edge phase is not).
- Exact MIF2/MIF3 buffer swap and buffer-age scheduler; live snapshots establish ownership but not the original 2-slot/3-slot policy.
- Whether the fixed-tail source is DFE, IFMT shading or IIF0 initialization; its parity-specific byte values are pinned, but the source block is not.

The remaining unresolved items are hardware scheduling details, not data-plane geometry. They do not justify sensor changes or upstream timing replacement.

## Next subsystem target

ISP0/MIF arbiter. Prior Stage 3 handoff explicitly identifies raising ISP0 AIF3 arbiter priority (`0xf2804114`, `0xf2807064`) as a candidate for removing `bof=1`. The next hardware run must isolate arbiter priority before any sensor register change.
ISP0/MIF arbiter. Prior Stage 3 handoff explicitly identifies raising ISP0 AIF3 arbiter priority (`0xf2804114`, `0xf2807064`) as a candidate for removing `bof=1`. The next hardware run must isolate arbiter priority before any sensor register change.

## Session cleanup

The last Senser experiment was followed by `/tmp/busybox sync` and `/sbin/reboot`. The device returned to USB Mass Storage/Senser-ready state. The IIF0/ISP0 subsystem is now closed as "data-moving model complete, continuous ownership unresolved".
