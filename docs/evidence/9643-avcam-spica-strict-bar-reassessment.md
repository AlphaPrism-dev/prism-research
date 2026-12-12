# E9643 — SPICA strict-bar reassessment: per-item replay contracts (supersedes E0886 recalibration in part)

- **Date:** 2026-12-12
- **Target:** ILCE-6400 `av-cam.bin`, SHA-256 `90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e` (same image as E9631–E9642).
- **Method:** Disposition record for the E0886 strict-bar recalibration (SPC34), based on the replay evidence in E9631–E9642 (original-code Unicorn execution with recorded MMIO writes/call traces) plus the pre-existing E6004/E2128 native-execution records cited per item. No new execution in this record.
- **Labels:** [C] read from the cited records. [I] judgment.

## Decision

E0886 restored strict states (3 SPEC_READY / 62 DECOMPILED / 2 LOCATED, 60.75%) because 21 open hardware questions remained across P1A–P9R, retracting E0880's blanket promotions. This record supersedes that recalibration **per item, not wholesale**: an item is SPEC_READY when its own contract is replay-proven on original code (the `SPICA_RESEARCH_MAP.md` §3 definition: "a replayable contract exists"), even if neighbouring hardware questions remain open and are tracked in `docs/remaining_opens.md`. Items whose contracts are not replay-proven stay DECOMPILED/LOCATED regardless of shard mates.

## Disposition of the residual questions

Closed or narrowed by E9631–E9642 (programming-path contracts):
- SPICA write order, kick sequence, IRQ ack bit, monomial words (E9632/E9634).
- CCNR/APL setter, wrapper, block-writer, dispatcher, and geometry-leaf writes across all three banks (E9636); the CCNR-vs-APL identity question (SPC07) is answered operationally: the APL setters program the CCNR registers (E0856/SPC20, replayed in E9636) — one window, two firmware roles.
- YC_PIN advance triggers at firmware level (E9631/E9635); tap descriptor writer store + frame-copy consumer (E9637/E9640); reporter gates/formats (E9637/E9642, with formatter execution per E2128).

Still open (tracked in `remaining_opens.md`, not blockers to the per-item contracts above):
- Writers of the YC gating bytes `[ctx+0x36a]`/`[ctx+0x35a]` and the ApiYcPin reply peer (producer ISR chain).
- Paired-QEMU correspondence of the `[ctx+0x24c]` state writes to the `ENC_WAIT_ENCODE` exit.
- SYSV frame-clock disagreement effects; pbl/SYSV acquire struct semantics beyond ids/params.
- CCNR chroma plane location and frame semantics beyond the replayed writes (frontier F04).
- VD_Pre entry conditions gating the tap store; noise-reporter end-to-end replay (faults after stubbed helpers, E9642).
- AIF DMA window internals (submit helpers stubbed in E9642).
- Stripe mode-word channel-base provenance and encode-size field (E9641) — the two remaining DECOMPILED anchors; correspondingly the P2A mmio pages are held at DECOMPILED because their anchors are incomplete (demoted in this change).

## Resulting map state

63 SPEC_READY, 4 DECOMPILED (the two `stripe.*.mode_word` anchors plus the two P2A mmio pages `0xf3011000`/`0xf3111000`, demoted from an earlier SPEC_READY promotion in this branch because their anchor set is incomplete), 0 LOCATED/UNMAPPED. Maturity after demotion: 97.61% over 67 objects (dashboard-weighted, DECOMPILED credited 0.6). SPC34 is superseded by SPC35 in `docs/map/sources/spica.toml`; this record is the evidence citation for that supersession.
