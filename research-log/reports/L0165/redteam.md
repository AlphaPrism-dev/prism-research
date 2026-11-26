# Red team L0165 — try to REFUTE: "under PAL the event-code publisher stops after 1-3 writes, so no 0x32E status arms"

Claim files: .claude/worktrees/L0165/LEAD-RESULT.json, loop/scratch/L0165/{report.md,check.txt,analyze.py,dis_*.txt,
e1b.c and the run directories}. Prior: loop/findings/F-0165.md, loop/findings/F-0157.md, F-0147.md, F-0148.md,
F-0150.md, F-0155.md (the PAL CamPig stop / teardown at about 2736 ms). av-cam dd8f8d0c at VA 0x635C6000
(loop/tools/venv/bin/python -I loop/scratch/L0150/disasm2.py <VA> <decimal bytes>).
1. Re-parse the raw logs with your own script: per run, all writes to record+0x142 (writer PC, value, CAMPIG t),
   ce, cf, status on sl==0x32E passes.
2. Static: confirm 0x63BFD5DC compares record+0x142 against a latch, and the chain 0x63BFDF4C -> 0x63BFE14C ->
   0x63DD9BFE writes it. What CALLS 0x63BFDF4C (interrupt, thread, callback)?
3. Cause or consequence: compare the time of PAL's LAST publisher write with the CamPig teardown (about 2736 ms) and
   with L0157 (suppressing the stop did NOT pass index 32). Is the publisher stop simply the known teardown seen from
   further downstream? If so, say so: then the finding links two chains but is not a new root cause.
4. At most 2 extra QEMU boots, one at a time, only if needed: log executions of the publisher's caller(s) under PAL
   and NTSC to see which caller stops, and what it waits for. No guest writes, no register reads.
Write only loop/scratch/L0165/rt_*; write rt_report.txt. Leave no QEMU running. Final answer at most 10 lines:
UPHELD / UPHELD WITH CORRECTION / REFUTED, whether it is the same event as the teardown, and the best next check.
