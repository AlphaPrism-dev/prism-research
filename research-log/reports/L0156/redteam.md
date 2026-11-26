# Red team L0156 — "no NTSC-only stop code runs between the last E hit and the arm"

Claim (read loop/scratch/L0156/check.txt): TB first-execution logs (loop/scratch/L0156/{pal1,pal2b,ntsc1,ntsc2}/
run.log). In the window W (after the last E hit 0x638B8620, before the arm) only 25 TB starts are NTSC-only, all in
shared numeric/image code; F's call site 0x6393C414 stops with E.

Do NOT boot QEMU. Use saved logs and static disassembly only. Save to loop/scratch/L0156/rt_check.txt:
1. Recompute A, B, C from the four logs with your own parsing (not diff.py). Do the numbers match?
2. Is the window able to hold the cause at all? A stop request could run BEFORE the last E burst. Repeat the set
   difference for the 200 ms of CamPig trace time before the last E hit in NTSC (TBs first seen there in both NTSC
   runs, minus every PAL TB before teardown). Report the count, the first 30 addresses in execution order, and for at
   most 4 of them the containing function and any caller on the E/F cycle (loop/scratch/L0150/xref2.py, disasm2.py).
3. Does first-execution logging miss the case where NTSC and PAL run the same code with different data? State it.
Verdict first line: UPHELD, UPHELD WITH CORRECTION, or REFUTED. At most 15 lines.
