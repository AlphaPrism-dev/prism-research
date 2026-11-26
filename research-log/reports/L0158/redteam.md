# Red team L0158 — "the report writer and its branch run in PAL too; only the upstream value stops short of 0x032E"

Claim (read loop/scratch/L0158/check.txt and LEAD-RESULT.json): report bit-2 halfword 0x6434CDDE is written only by
setter PC 0x63D49B00, reached from site 0x63935874 in function 0x63934e58 with the value read from RAM 0x6436FD18,
which PC 0x63DCFFDE writes. Branch 0x6393585A (status bit 2) is clear in both PAL and NTSC. NTSC stores 0x032E, PAL
never does. So the hypothesis "a writer or branch is absent in PAL" is refuted.

Do NOT boot QEMU. Use saved logs, plugin sources and static disassembly. Run `graphify query "<question>"` before any
grep, search or source read for a codebase question. Save to loop/scratch/L0158/rt_check.txt:
1. Re-extract report, request, counter and source values from every run.log under loop/scratch/L0158/*/ with your own
   parser. Note: pal_src appears to contain NO 0x326 in either source or report, while pal1 reports 0x326. Which PAL
   runs reach 0x326 and index 32 / 0x8A3C? Is pal_src truncated or a different trajectory? Does any PAL run show a
   0x326 report whose source write to 0x6436FD18 was also logged? If none, the "fed from 0x6436FD18" step is unproven
   for the value that matters.
2. Static check at 0x63935856..0x63935874 and 0x63d49afc..0x63d49b00 with
   `loop/tools/venv/bin/python -I loop/scratch/L0150/disasm2.py <hex VA> <count>` (av-cam VA base 0x635C6000): is the
   branch polarity read correctly, and are there other call sites of wrapper 0x638f7198 with r0=2 that never ran?
3. Are the two systems' runs comparable (Backup sha, TIMEOUT, plugin)? Does "PAL never writes 0x032E" hold for the
   whole run, or only until the log ends?
Verdict first line: UPHELD, UPHELD WITH CORRECTION, or REFUTED. At most 15 lines.
