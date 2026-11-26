# Red team L0171 — try to REFUTE the claim in .claude/worktrees/L0171/LEAD-RESULT.json

Claim: at preview pick 28 (t≈5163 ms, sequencer step 42) NTSC switches 0x150e8000 -> 0xfe060000 because predicate
0x638f7ed0 ([0x6434ce24]==2 && [0x6434ce28]==1) returns 1 at 0x6390c516, taking a fallback request handle 0x32b
instead of 0x296; PAL never sets B and stops at step 32; B is set from an IPC reply (INFERRED, not captured).
All paths under /home/alex/Bionz-x-research-QEMU. Files: loop/scratch/L0171/{check.txt,analyze.py},
loop/scratch/watch-tool/L0171_*/run.log. av-cam VA 0x635C6000:
loop/tools/venv/bin/python -I loop/scratch/L0150/disasm2.py <VA> <decimal bytes>. Plugin: loop/tools/watch/ (README).
Graph first: graphify query "predicate 0x638f7ed0 0x6434ce28 buffer manager request 0x32b" --graph
/home/alex/Bionz-x-research-QEMU/graphify-out/graph.json

1. Re-run analyze.py (to loop/scratch/L0171/rt_*); check the cited lines and the branch sense in the disassembly.
2. The lead used the OLD build loop/builds/L0147. The baseline is now loop/builds/L0170 (it models more registers,
   including the lens window). Repeat the NTSC trace on loop/builds/L0170 (build the plugin against it): does the
   switch still occur, at the same pick and step, with B going to 1?
3. Go one level further: who writes [0x6434ce28]=1 (store PC, value, time) and what input does that writer test?
   Is B really an error/message flag, or a normal state change (what A and B mean)? Is the reply of 0x638f7a78 the
   source, and what is its value (at= on the load at 0x638f7a9e)?
4. Is the PAL difference real, or only because PAL stops before the time NTSC sets B?
At most 4 boots, one at a time, read-only plugin, no guest write, no model change, no gdb. Delete qcow2 and files
over 100 MB. Write only loop/scratch/L0171/rt_*; report in rt_report.txt. Final answer at most 10 lines:
UPHELD / UPHELD WITH CORRECTION / REFUTED, each point PROVEN or INFERRED, and the single best next check.
