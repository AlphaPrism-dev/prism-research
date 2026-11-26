# Red team L0151 (read-only on /home/alex/Bionz-x-research-QEMU/.claude/worktrees/L0151; no QEMU run)

Claim: the teardown selector byte that E (0x638b85f8) loads at 0x638b8610 for unit 1 / index 1 is static image data
at VA 0x6451abf0 (table base 0x6451abd0 from [0x645cac20]; av-cam.bin offset 0xF54BF0 holds 0x01, command word 0).
No CPU store writes it (write watchpoint: 0 writes from reset over 60 s, and over 150 s in PAL and NTSC). E loads 1
in BOTH PAL and NTSC (first hit 12.26 s / 12.56 s, 180 E hits each), so this byte cannot select the PAL-only
teardown. Evidence: /home/alex/Bionz-x-research-QEMU/loop/scratch/L0151/check.txt and run dirs palA, ntscA, palAW,
ntscW, palEarly2, palMeter, ctrMeter, ctrEarly (hits.log files).

Alternatives: (1) r0+r3 at 0x638b8610 is not 0x6451abf0 on every hit (another unit/index is the one that leads to
the teardown, and its byte differs PAL vs NTSC or is written); (2) the watchpoint did not arm (rsp_hitcount Z2
rejected or the address was wrong), so "0 writes" is an absence of evidence; (3) the 180 E hits in NTSC never take
the state==1 branch for the index that leads to D command 0.

## Your ONE check
1. From palA/hits.log and ntscA/hits.log: list the distinct (r0, r3, r4, r6) values at E_ldrb/E_cmp hits, with
   counts. Is 0x6451abf0 the only address? Do any hits load a value other than 1?
2. In palAW/hits.log (and ntscW): confirm the Z2 watchpoint was accepted (an OK reply or "armed" line, not an error)
   and quote it. If the log cannot show that, say the watchpoint result is unverified.
3. Disassemble E 0x638b85f8..0x638b8640 (/home/alex/Bionz-x-research-QEMU/loop/tools/venv/bin/python -I, capstone
   Thumb; av-cam /home/alex/Bionz-x-research-QEMU/artifacts/qemu-a6400/inputs-a/av-cam.bin, VA base 0x635C6000)
   and state what E does after `cmp r4,#1` when equal (which call, with which argument), to judge alternative 3.
Save to /home/alex/Bionz-x-research-QEMU/loop/scratch/L0151/rt_check.txt. Verdict upheld / refuted / upheld with
correction, at most 10 lines.
