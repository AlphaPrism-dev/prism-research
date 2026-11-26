# Red team L0147 (read-only on /home/alex/Bionz-x-research-QEMU/.claude/worktrees/L0147; no QEMU run)

Claim: under TV_SYSTEM=pal the guest stops arming CamPig unit 1 (0xF3000000, IRQ 36) after 2736 ms virtual; the
model keeps delivering frames (Sgc1 at the guest-programmed 25.0 Hz, 619 x 2325 at 36 MHz); at 2736 ms the guest
writes u1 +0x50 = 0x04000000, +0x10 = 0x8, +0x50 = 0, +0x10 = 0x4 and never touches u1 again, so no IRQ 36 after 5
edges (NTSC: 449 edges, no such sequence). Raster and Ydet floor are not the cause.
Evidence: /home/alex/Bionz-x-research-QEMU/loop/scratch/L0147/check.txt, pal_transition.txt, irq_summary.txt,
ntsc3/campig.log, pal3/campig.log, parse_trace.py; the trace patch is in loop/builds/L0147 (hw/misc/cxd90045_cam.c,
compare with qemu-a6400/qemu-overlay/hw/misc/cxd90045_cam.c in the main checkout).

Alternatives: (1) the trace patch changed model behaviour (not only logging); (2) the unit numbering (u=0 Sgc1,
u=1 0xF3000000, u=2 0xF3100000) is wrong; (3) the NTSC comparison window is not the same boot phase (NTSC also has
a mode switch, just later or earlier).

## Your ONE check
1. Diff the trace build's cxd90045_cam.c against the overlay source: every change must be logging only.
2. From the code, confirm how u is assigned to each instance (sony_a6400.c creates them; base addresses).
3. Recompute from the two campig.log files with your own script (loop/scratch/L0147/rt/): per unit, count of +0x10
   arm writes, +0x50 writes with values, inframe calls with armed != 0, IRQ rising edges, and the time of the last
   u1 write; search the NTSC log for ANY u1 +0x50 = 0 write. Compare with the claim.
Save to /home/alex/Bionz-x-research-QEMU/loop/scratch/L0147/rt_check.txt. Verdict upheld / refuted / upheld with
correction, at most 10 lines.
