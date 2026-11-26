VERDICT: UPHELD WITH CORRECTION
Check: python3 -I loop/scratch/L0128b/rt_check.py -> loop/scratch/L0128b/rt_check.txt (30 checks, 0 failed).
DDR-B read: +0xA0 = s->rank_config | bit24 (rank_config written at +0xA0), +0x138 = s->control, +0x148 = s->status; +0xA4 = DDRB_IDLE_RANK1 (=1, which E0650 documents) is the only literal; default stops still LOG_UNIMP. Not a blanket reply.
Model also answers +0x118/+0x218 (limits) and +0x14C (status clear), which E0650 does not name; none is on the rank-idle/command path.
Score L0128b vs L0127-promote: removed {read 0x1050a0}, added {}; distinct 66->65, reads 42->41; index 42 / 0x897F / 0 mismatches / VPH sha256 identical.
No 0x290e entry in L0128b; the pre-window L0128 ~97 s run logged only write 0x290e004/0x290e008/0x290e210 and no 0x290e read.
Helper: cxd90045_f292_read returns 0 without logging for a listed non-RF (ZERO) row, so a read at +0x004/+0x008/+0x210 would be hidden; unlisted offsets still call cxd90045_f292_log_unlisted.
Correction: "write-only for the whole boot" is measured only to ~97 s (80 s capture + 97 s oracle); state it as observed, not proven for the whole boot.
Region: only cxd90045.f290e (0xF290E000/0x1000, prio -600) and catch-all cxd90045.unmodelled (0xF0000000/0x08000000, prio -1000) cover the page; clkrst3 0xF2900000/0x1000 ends 0xF2900FFF; DFS 0xF2916000 and the f291 pages start >= 0xF2910000.
Diff ef2e79c..HEAD is only sony_a6400.c, tests/test_qemu_l0128b_f290e.py, tests/test_qemu_liveview.py; nothing under loop/ or artifacts/.
Liveview diff is one start_qtest pin to ddrb-control=off and no assertion change; note the test named test_default_machine_keeps_liveview_blocks_unmodelled no longer exercises the default machine (test-only).
New test reads only qemu-a6400/qemu-overlay/hw/arm/sony_a6400.c; oracle instr_digest 12529d00... unchanged; input hashes match the certified ladder.
