# Red team L0129: UPHELD

Alternative: the 65 -> 57 drop could come from widening the window to 0x20 (silencing +0x000/+0x00C or acting as a blanket region) or from a trajectory change hidden by an identical final state, not from the four RF rows. Rejected: the baseline log never accesses +0x000/+0x00C, unruled in-window offsets still call `cxd90045_f292_log_unlisted`, the exact set difference is the 8 read/write pairs with nothing added, and both runs end 42/0x897F/[].
Check: `python3 -I loop/scratch/L0129/rt_check.py` -> `loop/scratch/L0129/rt_check.txt` (37/37 PASS; no QEMU started).
1. Replay of `loop/scratch/L0125/boot1/qemu-d.log` 1579-1598: first read of +0x10/14/18/1C returns 0 (the catch-all value); the only changed reads are lines 1587/1592/1595/1598 returning 0x100 = the guest's last write. No read returns an unwritten value besides reset 0.
2. All four rows are `CXD90045_F292_RF` and each string contains "ASSUMED reset 0"; the table comment says "DECLARED ASSUMPTION ... 2026-11-25" and cites F-0125.
3. Window 0xF30A0000 size 0x20 (helper -600) ends 0xF30A0020, below the fill leaf 0xF30A1280 size 0x80 (0x2000 container at -100, transparent elsewhere); no other f292 create window overlaps; AIF group 0xF30A1000 starts above; +0x000/+0x00C have no row and still log.
4. Score L0128b-promote -> L0129: `unmodelled_top` is the complete set (65/57 < 200); removed exactly read/write 0x30a0010/14/18/1c, added none; distinct 65 -> 57; run_states 42/0x897F/[] both runs of both scores; 0 mismatches; Q0 and Q4 true.
5. Diff 0e743b7 touches only sony_a6400.c, test_qemu_l0126_f30a0_rf.py (only WINDOW_SIZE/EXPECTED_ROWS/OUT_OF_SCOPE/len(rows)/kinds lines) and the new test; the new test reads only the overlay source, no loop/oracle.
