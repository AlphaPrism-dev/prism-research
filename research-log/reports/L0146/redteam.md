# Red team L0146 (read-only on /home/alex/Bionz-x-research-QEMU/.claude/worktrees/L0146; no QEMU run)

Claim: under TV_SYSTEM=pal the E0591 live-view chain stops at CamPig IRQ 36 (S3, handler 0x63CD521C): 5 hits
(80.0-91.1 s) vs NTSC 24 (85.7-149.4 s), while Sgc1 IRQ 35 (S1) keeps firing (PAL 84, NTSC 78 hits); downstream
S4-S9 and the counter S11 stop with it (PAL counter never above 1; NTSC reaches 6 and the state advances).
Evidence: /home/alex/Bionz-x-research-QEMU/loop/scratch/L0146/check.txt and the run dirs ntsc/, pal/ (rsp logs,
samples.json, run.log, serial.log) plus any focus run there.

Alternatives: (1) breakpoint overhead differs between the runs so PAL simply had less guest time (compare guest
progress markers / sequencer index at the same host time); (2) a PC in S1..S11 is not an instruction start in the
current av-cam (the counts would be meaningless); (3) the PAL run hit a different boot state for an unrelated
reason (compare run.log milestones: entry-force applied, camera ACTIVE, live view started).

## Your ONE check
Recompute the per-stage hit counts and first/last times directly from the raw rsp logs of both runs (your own
script under /home/alex/Bionz-x-research-QEMU/loop/scratch/L0146/rt/), compare with the claimed table, check the
milestone alignment (alternative 3) and the guest-time progress (alternative 1), and confirm with capstone
(/home/alex/Bionz-x-research-QEMU/loop/tools/venv/bin/python -I, CS_MODE_THUMB, file offset = VA - 0x635C6000 of
/home/alex/Bionz-x-research-QEMU/artifacts/qemu-a6400/inputs-a/av-cam.bin) that S3 0x63CD521C and S11 0x63BD5B32
are instruction starts. Save to /home/alex/Bionz-x-research-QEMU/loop/scratch/L0146/rt_check.txt. Verdict upheld /
refuted / upheld with correction, at most 10 lines.
