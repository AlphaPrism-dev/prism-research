# Red team L0142 (read-only on /home/alex/Bionz-x-research-QEMU/.claude/worktrees/L0142)

Claim under test: "With L0142 (P0.2 idles high by default), the oracle-scored boot is unchanged: same final state
index 42 / 0x897F / 0 mismatches AND a VPH screendump byte-identical to the baseline (sha256 1cb47093..., centre
non-black 0.0314). So P0.2 high alone does not make stock firmware show the live-view frame on the VPH head."
Oracle score: /home/alex/Bionz-x-research-QEMU/loop/scores/L0142/score.json (do not rerun the oracle).

The open alternative: the change never reached the pin (P0.2 still reads 0 in the guest), which would make the
"not moved" result say nothing about the hypothesis.

## Your ONE check
1. Source: in the worktree's qemu-a6400/qemu-overlay/hw/arm/sony_a6400.c confirm the "0.2," reset-high string is
   appended for the default a6400 machine (eye-contact off) and that nothing later in sony_a6400_init or in
   qemu-a6400/qemu-overlay/hw/gpio/cxd90014_gpio.c (or wherever cxd90014-gpio lives; grep for "reset-high")
   overrides P0.2 low. Quote file:line.
2. Runtime: start the built QEMU with no firmware stepping needed, exactly like
   tests/test_qemu_peripherals_and_models.py does its GPIO read (read that test's start_harness and rd32 helpers and
   copy the approach into a script under /home/alex/Bionz-x-research-QEMU/loop/scratch/L0142/rt/), using
   /home/alex/Bionz-x-research-QEMU/loop/builds/L0142/build/qemu-system-arm with machine sony-a6400. Read PA
   0xF2910010 and print bit 2. Do the same with machine option eye-contact=on (expect bit 2 = 0). One short run each,
   kill QEMU afterwards; no full firmware boot.
Save all output to /home/alex/Bionz-x-research-QEMU/loop/scratch/L0142/rt_check.txt.

Verdict: "upheld" if bit 2 reads 1 by default and 0 with eye-contact=on (the change reached the pin, so the
hypothesis is falsified as stated); "refuted" if bit 2 reads 0 by default. At most 10 lines.
