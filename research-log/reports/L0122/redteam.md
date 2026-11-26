# Red team L0122: UPHELD WITH CORRECTION

Correction: "same final state" is a static argument (ZERO reads equal the catch-all's 0, and writes are never read back). Runtime equality is still for the oracle to score; no emulator run was made here.
Alternative explanation: the 10 pairs vanish by renaming the log, not by a behaviour change. Rejected: the 10 offsets now have rules, so they no longer reach the unmodelled log at all, and unruled offsets in the same pages still log under the same offset base (rt_check.txt, check 1 and check 2).
1. Baseline: the 10 write-only rows (0x2931100/104/12C/130, 0x3203384/904, 0x321205C/068/06C, 0x3215B00) match the rule set exactly. No read rows, and no baseline entry in the four pages lacks a row.
2. f292_read: v=0 is the ZERO result; s->regs is loaded only in the RF branch; the value is masked for sizes 1, 2 and 4. The catch-all, qemu unimp_read (loop/builds/L0122/hw/misc/unimp.c, falling back to L0114), returns 0 and logs LOG_UNIMP.
   The catch-all sits at priority -1000 (include/hw/misc/unimp.h), so the -600 windows win over it.
3. No other mapping overlaps the four pages at priority >= -600. The only overlap is the -1000 catch-all. Table of 100+ mappings with sizes in rt_check.py; literal bases are all covered.
4. Diff touches exactly sony_a6400.c and the L0122 test. No RF rule row is added (the two RF mentions are a comment and a test assertion). loop/refuted.jsonl is untouched.
Source of the 0 value: the baseline catch-all capture (F-0115, NEEDS-CAPTURE), not a datasheet. That fits the "capture source" rule.
Checks: loop/scratch/L0122/rt_check.py, output loop/scratch/L0122/rt_check.txt (0 failed).
