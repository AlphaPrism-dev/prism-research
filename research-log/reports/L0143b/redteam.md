# Red team L0143b (read-only on /home/alex/Bionz-x-research-QEMU/.claude/worktrees/L0143b)

Claim: with opt-in TV_SYSTEM=pal (per-run Backup.bin copy: unit 0x010704FD 0x01 -> 0x00, BK4 checksum -1), the
stock firmware shows no "Running on NTSC." banner and the VPH head-0 centre is 1.0 non-black (bars live view) at
every sample 60-240 s; the captured-NTSC control shows the banner (0.0314). Evidence:
/home/alex/Bionz-x-research-QEMU/loop/scratch/L0143b/check.txt, {pal,ntsc}/vph-*.ppm, samples.json, serial.log.
The oracle cannot score it yet (its frozen run.sh copy does not know TV_SYSTEM), so YOUR check is the gate.

Alternatives to rule out:
(a) the bright image is not firmware output (e.g. VPH scanning a host/model buffer directly, or a test pattern the
    VPH model draws when the guest is broken), or a "Running on PAL." banner is visible somewhere;
(b) PAL changed the boot: the mode sequencer does not reach index 42 / step 0x897F with 0 mismatched modules.

## Your ONE check
1. Images: sha256sum whole files; render pal/vph-150.ppm as 80x30 ASCII and list the 8 most common colours. Do
   bars appear with the OSD composited on top (OSD pixels at the edges)? Compare with E0591's bar description in
   /home/alex/Bionz-x-research-QEMU/docs/evidence/0591-qemu-a6400-first-live-view-frame.md (bar centres
   [235, 210, 170, 145, 106, 81, 41, 16] luminance) and E0678 item 4 (bars behind the P + NO CARD OSD).
2. Sequencer state, one boot each, sequential, never two QEMU at once (`pgrep -c qemu-system-arm` must print 0):
   copy /home/alex/Bionz-x-research-QEMU/loop/scratch/L0143b/sample.py to
   /home/alex/Bionz-x-research-QEMU/loop/scratch/L0143b/rt/seq.py and change it to take ONE sample at 150 s: QMP
   `stop`, `pmemsave` val=0x0434CDA8 size=0x400 filename=<out>/seq.bin, then decode index/step/mismatches with the
   SAME logic the oracle uses (read /home/alex/Bionz-x-research-QEMU/loop/oracle/oracle.py, find how it decodes the
   sequencer object and the module request/report pairs; copy that code; never edit or write anything under
   loop/oracle), then `quit`. Run it with --env TV_SYSTEM=pal and once without (control), qemu-dir
   /home/alex/Bionz-x-research-QEMU/loop/builds/sync-290fe3c, out dirs loop/scratch/L0143b/rt/{pal,ntsc}.
   If the oracle's decode needs the step table address found by its scan, reproduce that scan the same way.
Save everything to /home/alex/Bionz-x-research-QEMU/loop/scratch/L0143b/rt_check.txt. Verdict: upheld / refuted /
upheld with correction, with index, step and mismatch count for both runs. At most 12 lines.
