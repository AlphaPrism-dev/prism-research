VERDICT: upheld (L0117: CAM_ZERO rows at 0x4048, 0x5044, 0x5114 in camcore_rules_f291)
- Check: python3 -I /home/alex/Bionz-x-research-QEMU/loop/scratch/L0117/rt_check.py -> rt_check.txt, exit 0, 0 FAIL.
- (1) BASELINE.json unmodelled_top (119 = distinct, complete): exactly one entry each, "write 0x2914048", "write 0x2915044", "write 0x2915114"; none is a read.
- (2) sony_a6400.c cc_windows: 0xF2914000 (-4000) and 0xF2915000 (-5000), size 0x1000, base 0xF2910000; key = window-base+off gives 0x4048 / 0x5044 / 0x5114. realize() selects camcore_rules_f291 for base 0xF2910000.
- (3) camcore_rule() is a linear scan (no bsearch/qsort); the table is strictly sorted and unique (19 rows, ends 0x4048, 0x5010, 0x5044, 0x5114).
- (4) Shadowing: the only other owner in 0xF2915xxx is the 4-byte MODEREAD subregion at 0x5010 (memory_region_add_subregion, priority 0), so the new rows cannot shadow it. E0643 cites reads only at 0x000/0x010 (zero-checked 0x004-0x00C, 0x014-0x03C); no documented register at 0x044 or 0x114.
- Behaviour: camcore_write() stores the value regardless of rule; CAM_ZERO and unlisted reads both return 0. Final state is unchanged; only the LOG_UNIMP line for these 3 offsets is suppressed.
- Residual risk (not a refutation): "write-only" rests on a single 120 s boot; a later read would now be silent in the log (still reads 0).
- Side note: the 0x5010 rule is unreachable (MODEREAD subregion wins); not part of this claim.
- Not run: no QEMU started, no oracle run. Lead diff touches no oracle instrument path, no LOG_UNIMP change, no guest-RAM or PC logic.
