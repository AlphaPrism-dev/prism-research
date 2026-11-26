# Red team L0148 (read-only on /home/alex/Bionz-x-research-QEMU/.claude/worktrees/L0148; no QEMU run)

Claim: at 2736 ms (TV_SYSTEM=pal) the guest deliberately STOPS the CamPig EE path: it calls the stop slots of
CamCore::CamPigInterruption23 (vtable 0x64517af4; +0x14 -> 0x63cd4f30, +0x18 -> 0x63cd4ef0), which clear CamPig
u1 +0x50 bits 26/27 and re-arm +0x10, and nothing restarts it; NTSC never calls these slots. The `armed |=` model
semantics only change the latched mask, not the stall. The only NTSC-locked model parameter is CAMPIG_FRAME_NS
(= NTSC 840 x 1430 at 36 MHz). Evidence: /home/alex/Bionz-x-research-QEMU/loop/scratch/L0148/check.txt and
{pal,ntsc}/campig.log (PC/LR per write).

Alternatives: (1) the PC/LR attribution is wrong (TCG regs[15] is the TB start; LR may be stale), so the writer is
another function; (2) the "stop" is part of a normal restart that the guest would follow with a start, which the
model blocks by something else (e.g. a status it polls); (3) NTSC also calls the slots but less visibly.

## Your ONE check
1. Disassemble (loop/tools/venv/bin/python -I, capstone, Thumb; av-cam VA = 0x635C6000 + file offset of
   /home/alex/Bionz-x-research-QEMU/artifacts/qemu-a6400/inputs-a/av-cam.bin) 0x63cd4f30 and 0x63cd4ef0 and confirm
   they write +0x50/+0x10 of the CamPig base with the claimed values; read the vtable words at 0x64517af4 if that VA
   lies in av-cam's data (else say it is not checkable statically).
2. In pal/campig.log and ntsc/campig.log, list every write whose PC/LR falls in 0x63cd4e00..0x63cd5000, with time.
3. Find callers of the two slots (literal/vtable use) and what happens right after the stop on the PAL path: is a
   start slot expected next, and what condition gates it? At most 40 disassembly lines per excerpt.
Save to /home/alex/Bionz-x-research-QEMU/loop/scratch/L0148/rt_check.txt. Verdict upheld / refuted / upheld with
correction, at most 10 lines.
