# Red team L0169 — try to REFUTE the claim in .claude/worktrees/L0169/LEAD-RESULT.json

Claim: 0xfe060000 / 0xfe16a400 are av-cam CPU stores; globals 0x643acfb8 / 0x643ace40 are filled by 0x63a245f4,
loaded at 0x63a25d2c, stored into the preview descriptor at 0x63d7d998 / 0x63d7da26, memcpy'd to descriptor +0x18.
Files: loop/scratch/L0169/{check.txt,analyze.py,boot1,boot2,boot3,run_boot_watch.py} (paths under
/home/alex/Bionz-x-research-QEMU). av-cam dd8f8d0c at VA 0x635C6000
(loop/tools/venv/bin/python -I loop/scratch/L0150/disasm2.py <VA> <decimal bytes>). Plugin: loop/tools/watch/ (read its
README). Graph first: graphify query "block copy 0x63a245f4 0x643acfb8 preview buffer list" --graph
/home/alex/Bionz-x-research-QEMU/graphify-out/graph.json

1. Re-run analyze.py (output under loop/scratch/L0169/rt_*) and check the cited log lines exist. Note the memcpy and
   AIF-read rows come from different boots (L0168 probe2 and L0169 boot1): is the chain still sound?
2. A copy is not an origin. Go ONE level further: what is [r4] at 0x63a245f4 (a stack message, an IPC/kernel reply, a
   pool in av-cam, a device read)? Which function and which caller? If the value enters av-cam from a syscall, shared
   memory or message queue, say so with the PC. Use peek=/at=/w= watches.
3. Compare the full list of values this copy delivers (all slots): do low and high addresses come from one list, and in
   what order? Is the high pair a normal ring member or an error / fallback result?
At most 3 boots, one at a time, read-only plugin, no guest write, no model change, no gdb. Delete qcow2 and files over
100 MB. Write only loop/scratch/L0169/rt_*; report in rt_report.txt. Final answer at most 10 lines:
UPHELD / UPHELD WITH CORRECTION / REFUTED, each point PROVEN or INFERRED, and the single best next check.
