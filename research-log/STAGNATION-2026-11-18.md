# Stagnation stop — 2026-11-18 ~15:00

Fired after 6 closed leads in a row with no oracle move (L0020, L0019, L0022, L0021, L0023, L0024).
The loop is stopped; it needs a new direction from the human.

Routes tried since the last move (L0016, coverage, accepted aa34be5):
1. device-model probe (L0020): lens-detect P1.4 held low makes cd4 = 1, but the sequencer still stalls at 26 (R-0001).
2. runtime-watchpoint chain (L0021, L0023, L0024): with P1.4 low, state S stops at 3; the S dispatcher
   0x6386EBD6 runs once with code 1. It is internal to av-cam; codes 3..7 (which open the gate) come from av-cam
   RAM state: obj+0x22 & 3 (via 0x645C8698; = 1 now, 2 needed) and [P] != [P+8] (P = *0x645C4EF0).
   0x640C0960 is a Backup.bin value (captured input, off limits).
3. speed (L0013, L0015, L0018, L0019, L0022): host flags and jmp cache give nothing; t_reach is quantised to the
   oracle's 5 s sample grid; a valid guest profile shows no busy loop >= 10% of non-idle samples. Speed is frozen.
4. coverage (L0014, L0016 accepted): 3065 -> 2322 unmodelled addresses this day; the remaining big blocks
   (0xF3010000, 0xF3000000, 0xF3120000) are polled and need real models, not read-back.

Why it stagnated: every progress lead since L0017 is a diagnostic with no code change, so it cannot move the oracle.
The blocker is now a chain of av-cam RAM state, at least two steps upstream of any device.

Options for the human:
A. Allow one more diagnostic (writers of obj+0x22 and [P]/[P+8] from power-on) to name the upstream device, then
   a device-model lead. Expect 1-2 more unmoved leads before a model change.
B. Switch to coverage of the polled CamCore blocks (0xF3000000/0xF3010000) with real register models (bigger work,
   likely moves Q4, unknown effect on step 26).
C. Oracle (human-owned): a finer sample_s or a guest-side timing marker, so speed changes under 5 s are visible.
Details: loop/findings/F-0017 .. F-0024, loop/LESSONS.md.
