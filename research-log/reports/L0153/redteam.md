# Red team L0153 — "PAL clears teardown command flag 0x6435A37D, NTSC never does"

Claim (read loop/scratch/L0153/check.txt): with one write watchpoint, PAL writes the byte 00,01,00,01,00 (writers
0x63AC8090, 0x639039E8, 0x639028F0) with 2 CamPig teardowns; NTSC (2 runs) writes 00,01 only, never executes the
clear at 0x639028F0, 0 teardowns. The lead calls 0x639028F0 D's post-dispatch consume of command entry 0.

Do NOT boot QEMU. Use the saved logs and static disassembly only (av-cam artifacts/qemu-a6400/inputs-a/av-cam.bin,
VA base 0x635C6000; loop/tools/venv/bin/python -I loop/scratch/L0150/disasm2.py <hex VA> <count>). Also read
loop/findings/F-0152.md. Save to loop/scratch/L0153/rt_check.txt:
1. From pal1, pal2, ntsc1, ntsc2 (hits.log, result.json backup_sha256, run.log): re-extract the write sequence
   (pc, new) and the CamPig u=1 +0x50 writes. Do they match the claim? Does any run stop its watchpoint early?
2. Static: which function contains 0x639028F0, and on which path is it reached: which command id / case, and is it
   reached only after the gate `ldrb [entry+5]` at 0x6390224a read nonzero? Is the entry cleared at 0x639028F0
   necessarily the same entry as 0x6435A378? Name the instructions that decide.
3. Is "NTSC never consumes because no command-0 call to D arrives after the arm" supported or contradicted by the
   saved F-0152 data (loop/scratch/L0152: gate sample hit times in palG1/ntscG1b versus the arm time)? Give numbers
   and say if these gdb-perturbed runs can settle it.
Verdict first line: UPHELD, UPHELD WITH CORRECTION, or REFUTED. At most 15 lines.
