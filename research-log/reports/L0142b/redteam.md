# Red team L0142b (read-only on /home/alex/Bionz-x-research-QEMU/.claude/worktrees/L0142b)

Claims under test:
A. With the oracle's env, the VPH head-0 image is constant from 60 s to 180 s host time and identical for P0.2 low
   (loop/builds/sync-290fe3c) and high (loop/builds/L0142): files
   /home/alex/Bionz-x-research-QEMU/loop/scratch/L0142b/{low,high}/vph-*.ppm.
B. (orchestrator's reading) That image IS the opaque NTSC notice of E0591: whole-file sha256 starts b2705bc0, the
   prefix E0591 gives for "the identical opaque NTSC notice" at 110 s
   (/home/alex/Bionz-x-research-QEMU/docs/evidence/0591-qemu-a6400-first-live-view-frame.md, around line 25).
   So the Q3 blocker in the oracle configuration is a modal notice that occludes the live view until a user press,
   not the panel selection and not capture timing.

## Your ONE check (no QEMU run)
1. sha256sum every /home/alex/Bionz-x-research-QEMU/loop/scratch/L0142b/*/vph-*.ppm and the oracle's run images
   /home/alex/Bionz-x-research-QEMU/loop/runs/L0142/*/vph.ppm (read-only).
2. grep -rn "b2705bc0" /home/alex/Bionz-x-research-QEMU/docs /home/alex/Bionz-x-research-QEMU/qemu-a6400 and quote
   every hit with context (is a full hash given anywhere? what is the image said to be?).
3. Render the image as text: write a python3 script under /home/alex/Bionz-x-research-QEMU/loop/scratch/L0142b/rt/
   that reads low/vph-90.ppm (P6, 640x480) and prints an 80x30 ASCII map (non-black '#', else '.'), the bounding box
   of non-black pixels, and the count of distinct colours. Does it look like a centred text dialog?
Save everything to /home/alex/Bionz-x-research-QEMU/loop/scratch/L0142b/rt_check.txt.
Verdict per claim (A, B): upheld / refuted / unsupported, at most 10 lines, with the evidence lines.
