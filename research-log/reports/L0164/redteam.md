# Red team L0164 — try to REFUTE: "under PAL the flag M[0xBC8] stays 0 because the byte at 0x6440D80E is 0"

Claim files: .claude/worktrees/L0164/LEAD-RESULT.json, loop/scratch/L0164/{e1.c,run_one.sh,analyze.py,check.txt,
pal1,pal1b,pal2,ntsc1,ntsc2}. av-cam dd8f8d0c at VA 0x635C6000
(loop/tools/venv/bin/python -I loop/scratch/L0150/disasm2.py <VA> <decimal bytes>).
1. Re-parse the raw run logs with your own script (do not import analyze.py): per run, sl, ce, 0x6440D80E/F, force
   byte, M[0xBC8], report, with times.
2. Static check of the flag rule around 0x63BD5754..0x63BD5806: are 0x6440D80E/F really what is read there, is
   M[0x2C7] skipped only when M[0x2C6] is 0, and what are ALL the ways bc8 can become 1? Check the claimed object
   addresses (B=0x6440D814, C=0x6440D548) against the bytes and the logged pointers; check whether those objects are
   at fixed addresses in both systems.
3. pal1b: sl never reaches 0x32E, pal2: it does. Say what that does to the claim. pal1 was discarded as invalid:
   verify why, and whether discarding it hides a counterexample.
4. Is the difference a cause or a consequence (NTSC may set the flags only after something else succeeds)? Name the
   writer of 0x6440D80E if the logs or a static search show one.
5. At most 2 extra QEMU boots, one at a time, only if 1-4 leave a doubt (for example a watch on writes to
   0x6440D80E, PAL and NTSC, same plugin method, never writing guest memory).
Write only loop/scratch/L0164/rt_*; write rt_report.txt. Leave no QEMU running. Final answer at most 10 lines:
UPHELD / UPHELD WITH CORRECTION / REFUTED, and the single best next check.
