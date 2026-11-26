# Stagnation stop 2026-11-19 (option C: 6 closed leads without a score move: L0048-L0053)

1. F-0047: forcing the gate producer 0x63874FD4 (r3 = 1) releases step 26 (3/3 vs 0/3) and lands on the E0561 step-32 stall.
2. Gate r3 = p228 | p250 | p284 | byte[0x644A8C3E]. p228/p250 need lens-detect (R-0001: not enough alone);
   p284 needs S in {0,242,244}: S goes 240 -> 3 -> 19 (F-0017, re-measured clean in F-0050).
3. byte[0x644A8C3E] is set to 1 only by callback W1 0x63872C9C when called with r1 = 0 (F-0048).
4. W1 is posted at 9.6 s (gate 0x63869EA4: A = byte[0x644A8410] = 1, B = byte[0x644A83FF] = 0), enqueued, then PARKED
   in registry 0x6431B490 because its ready byte is 0 (F-0050, F-0052).
5. The drain 0x63D24792 (sets ready, calls parked slots with r1 = r2) runs on key 0x55 from the tick 0x6386A230 list
   (r2 = 0: W1 stores 1) or via 0x63D2499A (r2 = 3: W1 stores 0). Neither ran in 150 s.
6. B = 0 itself only comes from the UNMODELLED window PA 0xF6000000 (QEMU stub reads 0, F-0050/F-0053). 17 bytes;
   code reads word1, word2, byte+9; no captured value in the repository.
7. Errors caught on the way: probe artifact (L0049), 2-byte address slip (840E vs 8410), inverted predicate column
   (L0053), my "12% build speed" claim (the 5 s grid). All recorded in LESSONS.
8. Options for the human:
   C2. One more runtime lead: who should add key 0x55 to the 0x6386A230 list (breaks at 0x6386A230 / 0x6386A16C /
       0x63D24792 / 0x63D2499A plus the list's writers). Names the missing event, or shows it is the lens window again.
   B.  Ladder: allow the declared stimulus "cond. PROBE gate-force" (F-0047) so step-32 work can be scored, and move
       the loop to the step-32 barrier (E0561-E0569, module 3 0x032E/0x0326).
   H.  Hardware capture (human only, the loop is offline): read PA 0xF6000000, length 0x11, on a real ILCE-6400 with
       and without a lens; then a real 0xF6000000 model can be scored.
   D.  Coverage only (2024 unmodelled; 0xF6000000 is now a named target, but needs H for honest values).
9. PRs: #46 (L0028) ready for review; L0031/L0036/L0038 wait on it.
