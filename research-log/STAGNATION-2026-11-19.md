# Stagnation stop 2026-11-19 ~05:00 (6 closed leads without a score move: L0039 L0040 L0041 L0043 L0042 L0044)

1. Accepted this shift: L0038 (d453955) TPU block 0xF2404000, unmodelled 2069 -> 2024; state still step 26 / 0x8004.
2. L0039 DMA 0xF0102000: oracle 2024 -> 2007 but refuted (writes guest RAM, control word undecoded; safety.md forbids it).
3. Step-26 chain, each hop red-team checked: barrier 0x638f7308 compares module-2 request 0x0323 with report 0x0320.
4. The report builder picks the 0x0323 source only if bit 2 of 0x6434FD1E is set, and that bit is captured Backup.bin
   u16[0x4C36A] = 0 (F-0042): closed, like F-0030.
5. Otherwise the report = status code, 0x0323 only if gate 0x6440AFBE == 1 (F-0043) = record+2 = staging byte 0x6431A856.
6. 0x6431A856 is the F-0014 gate: p228 | p250 | p284 | byte[0x644A8C3E], all false. The chain L0040..L0044 came back
   to F-0014 from the barrier side; the descriptor D / selector S / G0 route (F-0030..F-0040) is frame feedback, not it.
7. L0044 probe: a ONE-SHOT write of 0x6431A856 at index 26 -> index 26 -> 28 -> 32 and the E0561 step-32 stall
   (0x032E/0x0326) in one clean run; the gate never read 1 afterwards; no clean control (red team: unsupported as worded).
8. Route families tried twice now: predicate inputs (L0020-L0024, L0030-L0034), barrier-side tracing (L0040-L0044).
9. Not re-planned a third time, per the skill. Options for the human:
   A. Settle L0044 causality: clean probe pair (pulse vs no pulse, no breakpoints, n >= 3 each). Cheap, 1 lead.
   B. Ladder: allow a declared one-shot stimulus "cond. PROBE gate-pulse" so the oracle can score step-32 work, and
      move the loop to the step-32 barrier (module 3 0x032E/0x0326, the E0561 stall).
   C. Back to the predicates: which device event should make p228/p250/p284/byte[0x644A8C3E] true (F-0014 Next).
   D. Coverage only (0xF30A0000, 0xF2400000 +0x10 statuses, remaining camcore write-only offsets).
10. Also blocking: upstream sync 24068f1 refused, the main checkout has an untracked symlink scripts ->
    loop/builds/L0016/scripts (tracked scripts/*.bat show deleted) and QEMU configure leftovers in the repo root.
11. PRs: #39, #40 merged upstream; #42 (L0027) opened as draft; L0028/L0031/L0036/L0038 wait on #42.
