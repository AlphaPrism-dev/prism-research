VERDICT: UPHELD WITH CORRECTION: the five offsets are correctly typed by the baseline, but the RF rules return 0 before the first write, and no reset value has a source. Correct the claim to "RF after first write; reset value unknown (0 by construction)".
- Alternative: the same five pairs could be one driver's status block where reads before the first write return the kernel's real reset value (F-0106 quotes 0x3/0x40C at +0), which the window answers as 0.
- Check: loop/scratch/L0112/rt_check.py (python3 -I, stdlib), output loop/scratch/L0112/rt_check.txt, exit 0, checks_failed=0.
- Diff: 5 rule rows added (RF 0x0/0x4/0x11008, ZERO 0x11080/0x11084), 0 removed lines; no rule for any other offset; helper is exact-match and unlisted read/write still call the LOG_UNIMP log.
- Baseline (loop/oracle/BASELINE.json, unmodelled_top complete: 140 of 140): 0x231080 and 0x231084 appear only as write (ZERO valid); 0x220000, 0x220004, 0x231008 appear as both read and write (RF valid).
- Overlap: no F0xxxxxx base falls inside 0xF0220000..0xF023FFFF besides the new window; DWC3 at 0xF020C000 (size 0x4000 per the diff comment, not re-read from source) ends at 0xF0210000; XDMAC/LDEC/WDMA/DDRB end below 0xF0220000.
- Priority: window at -600 sits above the catch-all at -1000 (source comment at sony_a6400.c ~line 935; the catch-all's own priority was not found in the tree).
- Not re-run: no QEMU, so qtest (9 checks) and the 120 s boot (0 f022 lines) are unverified here; oracle not scored.
