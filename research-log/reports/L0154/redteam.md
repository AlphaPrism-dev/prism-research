# Red team L0154 — "dwc3-gadget default on" (coverage)

Worktree /home/alex/Bionz-x-research-QEMU/.claude/worktrees/L0154 (commit 868f869, base main). Claim: with the E0590
DWC3 model default on, the 0xF020C000 unmodelled pairs disappear, zero "cxd90045-dwc3: unimp" lines appear, no new
unmodelled pair appears. Logs: loop/scratch/L0154/{off,new}/qemu-d.log and serial.log (off = DWC3_GADGET=0 on
build L0137; new = build L0154).

Do NOT boot QEMU (the orchestrator is measuring on this machine). Use the saved logs and the source only.
Check, with commands you run, and save them to loop/scratch/L0154/rt_check.txt:
1. Recompute with this regex, per log, the distinct (read|write, offset) set:
   ^\S+\.unmodelled: unimplemented device (read|write)\s+\(size \d+, offset (0x[0-9a-fA-F]+)
   List exactly which pairs are in "off" but not "new" and the reverse. Count "cxd90045-dwc3: unimp" lines.
2. Silencing: in qemu-a6400/qemu-overlay/hw/usb/cxd90045_dwc3.c, does EVERY offset in the 0x4000 window that has no
   case reach the LOG_UNIMP default, for read and write? Name any range or branch that returns 0 or drops a write
   with no log. For the removed pairs' offsets (+0x110, +0x200, +0x2c0, +0x704): what does read and write do, and
   is any reply a made-up value?
3. Does the guest path change? Compare off vs new logs/serial for new device activity, IRQ 229, USB/udc messages,
   missing or extra lines about 0xF020C000. DCTL bit 30 (soft reset): what does the model return after a write?
4. Does making it default on break an existing test or tool that assumes it is off (grep tests/, qemu-a6400/tests/,
   tools/ for dwc3-gadget, usb-vbus-test, DWC3_GADGET)? Run `python3 -m unittest <only the matching test files> -q`
   from the worktree only if they need no QEMU boot.
5. Diff scope: only sony_a6400.c, run.sh, the new test.
Verdict first line: UPHELD, UPHELD WITH CORRECTION, or REFUTED. At most 15 lines.
