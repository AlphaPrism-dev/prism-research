# Stagnation stop 2026-11-19 (6 closed leads without a score move: L0041 L0043 L0042 L0044 L0045 L0046)

1. Option A (settle the L0044 gate-pulse causality) ran as L0045 and L0046; neither settled it.
2. L0045: one-shot write of 0x6431A856/0x64319046 at index 26, no breakpoints: pulse 0/3, control 0/3 released.
   The firmware overwrites the bytes within one frame, before G is sampled.
3. L0046: a "level hold" from a halted gdb (50 x 20 ms rewrites): level 0/3, control 0/3, and G stayed 00.
   Red team: the writes are only phase samples. Producer 0x63874FD4 resets S every frame, and guest time was never measured.
4. So L0044's 26 -> 28 -> 32 release (n=1) is still unexplained: it needed the write right after breakpoint 0x63854B58.
5. Gate chain (upheld): barrier 0x638f7308 -> report 0x0323 only if G 0x6440AFBE == 1 <- record+2 0x64319046
   <- staging 0x6431A856 = F-0014 predicate OR (p228 | p250 | p284 | byte[0x644A8C3E]), all false.
6. Route families now tried 2+ times: predicate inputs, barrier-side tracing, debugger gate probes (L0044-L0046).
7. Not dispatched: L0047 = hbreak at producer store 0x63874FD4 with 'set $r3=1; continue' vs the same hbreak with
   'continue' only, n=3 each, interleaved. Unlike L0045/L0046, it forces the producer's own value. Cheap, 1 lead.
8. Options for the human:
   A2. Run L0047 (forced producer value + identical-breakpoint control) as the last probe of this family.
   B.  Ladder: allow a declared stimulus "cond. PROBE gate-force" and move the loop to the step-32 barrier
       (module 3 0x032E/0x0326, the E0561 stall).
   C.  Back to the predicates: which device event should make p228/p250/p284/byte[0x644A8C3E] true (F-0014 Next).
   D.  Coverage only (0xF30A0000, 0xF2400000 +0x10 statuses, camcore rule-less offsets; 2024 unmodelled).
9. Housekeeping this tick: #42 (L0027) merged upstream; L0028 offered as draft PR #46; L0031/L0036/L0038 wait on #46.

## Addendum after A2 (L0047, F-0047)
- Force r3 = 1 at 0x63874FD4: released 3/3 vs control 0/3 (26 -> 28 -> 32, then the E0561 step-32 stall 0x032E/0x0326).
  Red team: upheld with correction (G = 0 was a blind spot; second S consumer 0x6385A0AC). S = 1 is sufficient.
- Oracle: no state change (probe not in request). The 32.5 s vs 37.0 s "speed" was the 5 s sample grid (L0048 rerun on
  the same build: 37.58 / 32.05 s), not a build difference. (Corrected after L0048.)
- Loop stopped again (7 unmoved). Best next options now: C (find the real event behind S) or B (stimulus + step 32).
