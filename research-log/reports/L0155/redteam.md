# Red team L0155 — "in NTSC the periodic caller E stops about 309 ms before the arm, so command 0 is never redelivered"

Claim (read loop/scratch/L0155/check.txt): TCG-plugin logs (loop/scratch/L0155/{pal1,pal2,ntsc1,ntsc2}/run.log,
plugin pchit.c, parser analyze.py). PAL: after each arm (store 1 to 0x6435A37D) the gate load reads 1, case
0x639022c2 runs, the byte is cleared. NTSC: after its one arm there is no further gate load; E (0x638B8620) has its
last hit before the arm; D (0x63902224) runs 6 more times.

Do NOT boot QEMU. Use the saved logs and static disassembly (av-cam artifacts/qemu-a6400/inputs-a/av-cam.bin, VA
base 0x635C6000; loop/tools/venv/bin/python -I loop/scratch/L0150/disasm2.py <hex VA> <count>; xref scripts in
loop/scratch/L0150/). Save to loop/scratch/L0155/rt_check.txt:
1. With your own parsing (not analyze.py), per run: arm line(s), gate loads of vaddr 6435a37d after the first arm,
   E and D hit counts after the arm, last E hit t. Does the plugin print for every execution (is n= monotonic with no
   gaps, any n cap, lines interleaved or lost)? Is exec at 0x638b8620 the right instruction (is it the `bl` to D)?
2. Static: list every direct call site of D 0x63902224. Is E's 0x638B8620 the only caller that can pass command id 0?
   Which callers produce NTSC's 6 post-arm D hits?
3. Is "E stops" a cause or only a correlate: does E stop because the arm path or something before it stopped its
   caller, and does PAL's E run past its arms only until the teardown (last E t vs last teardown t)?
Verdict first line: UPHELD, UPHELD WITH CORRECTION, or REFUTED. At most 15 lines.
