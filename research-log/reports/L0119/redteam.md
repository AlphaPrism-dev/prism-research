Verdict: upheld (static checks only; no QEMU run; the oracle score is still needed for acceptance)

- Baseline: BASELINE.json unhandled.unmodelled_top has "write 0x3123000" once and no "read 0x3123000" (rt_check.txt check 1).
- Mapping: 0xF3123000 is inside the camcore block at 0xF3120000 (+0x10000, -600, sony_a6400.c:3828); offset 0x3000.
- SGC1 CamPig (-400, size 0x2000) covers 0xF3120000..0xF3121FFF only, so it does not answer 0xF3123000.
- Lookup: camcore_realize selects camcore_rules_f312 for base 0xF3120000; window is 0, so key = offset; camcore_rule() is a linear scan (no bsearch), and the table is sorted anyway (14 rows).
- Other mappings: SIF 0xF3122000 (0x1000, -400) ends at 0xF3122FFF; PIG 0xF3000000/0xF3100000 (0x20000, -400) end at 0xF311FFFF; AIF bases 0xF31A1000+ are above the target and 0x800 wide. No mapping at priority above -600 covers 0xF3123000.
- Diff: only camcore.c (+2 lines, one CAM_ZERO row at 0x3000) and a test file; no device model writes guest RAM or branches on PC; no catch-all, LOG_UNIMP is not disabled blanket-wise, and no oracle instrument path is touched (ladder.json has no instrument_paths key).
- Weak point: "read 0" is not sourced from any read (the baseline has none for this offset); the row is marked "not a decoded contract" and follows the L0111 write-only Z0 precedent. Final state is unchanged because CAM_ZERO still stores writes in the hash table.
- Unverified: the lead's test passed (3 tests, 0.000 s) and check.txt hash was not re-derived; no emulator run was done.
- Scripts and output: /home/alex/Bionz-x-research-QEMU/loop/scratch/L0119/rt_check.py and /home/alex/Bionz-x-research-QEMU/loop/scratch/L0119/rt_check.txt
