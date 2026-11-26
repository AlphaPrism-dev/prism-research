# Red team L0172 — try to REFUTE the claim in .claude/worktrees/L0172/LEAD-RESULT.json

Claim: message 0x920211/0xc reaches handler 0x638f80bc once per boot at sequencer index 42 through av-cam's own
notification/mailbox framework (object 0x643692b8, mailbox 0x20, receive wrapper 0x635dd0b8); no device read is on the
observed path; the poster (send site and thread) was not observed. All paths under
/home/alex/Bionz-x-research-QEMU. Files: loop/scratch/L0172/{check.txt,analyze.py},
loop/scratch/watch-tool/L0172_boot*/run.log. Build loop/builds/L0170. av-cam VA 0x635C6000:
loop/tools/venv/bin/python -I loop/scratch/L0150/disasm2.py <VA> <decimal bytes>. Plugin: loop/tools/watch/.
Graph first: graphify query "av-cam mailbox send notification 0x635dd0b8 post event" --graph
/home/alex/Bionz-x-research-QEMU/graphify-out/graph.json

1. Re-run analyze.py (to loop/scratch/L0172/rt_*); check the cited lines and that the call chain is what the stack
   values show.
2. Find the SEND side (which posts 0x920211 to mailbox 0x20 / queue 0x42): static search for the id and for the send
   slot, then one or two boots with at= on candidates. Name the posting PC, thread and the branch that decides.
3. Does anything call the handler again or set 0x6434ce28 back to 0, including after a rear-centre press at 130 s
   (REAR_CONTROLS=1; loop/scratch/L0163/run_boot.py)? The lead did not report this step.
At most 4 boots, one at a time, read-only plugin, no guest write, no model change, no gdb. Delete qcow2 and files over
100 MB. Write only loop/scratch/L0172/rt_*; report in rt_report.txt. Final answer at most 10 lines: UPHELD / UPHELD
WITH CORRECTION / REFUTED, each point PROVEN or INFERRED, and the single best next check.
