VERDICT: UPHELD WITH CORRECTION: ladder.json has no `instrument_paths` key (the rule's named list); the closest is `instr_files`, which lists sony_a6400.c, the file this lead edits (as L0114 did). Treat the instrument-snapshot change as an orchestrator matter, not a refutation.

Evidence (rt_check.py -> loop/scratch/L0116/rt_check.txt):
1. Catch-all: unimp_read returns constant 0 (valid 1..8); cxd90045.unmodelled = 0xF0000000 size 0x08000000 at -1000 (unimp.h). f290 read: v=0 unless RF; table has no RF row, so ZERO reads are 0 for all sizes (size 8 splits into two 4-byte reads, both 0).
2. Table in worktree: exactly +0x004,008,028,034,038,044,0A4,0A8,0C4, all CXD90045_F292_ZERO; no +0x030 row; one create at 0xF2900000 size 0x1000 at -600.
3. Unlisted offsets still log via cxd90045_f292_log_unlisted on read and write paths.
4. BASELINE unmodelled_top (119 entries, under the 200 cap) holds 13 pairs at 0x29000xx; all 9 ruled offsets appear; 12 ruled pairs; the only unruled pair is read +0x030.
5. Other mappings: none covers 0xF2900000..0xF2900FFF (regfile 0xF2800000/0x8000, LDEC 0xF2903000/0x1000, xdmac 0xF0000000/0x10000 checked; literal scan shows no other base in range).
6. Row comments agree with baseline read/write (no-read/write-only rows have no baseline read; read-returns-0 rows have one); the LDEC and priority comments match the code.
7. Diff touches only sony_a6400.c and tests/test_qemu_f290.py; no edit to loop/oracle/**.
8. Caveat: an 8-byte access to an unruled offset (e.g. read +0x030) now logs as two 4-byte lines; state unchanged, log count may differ.
9. No emulator run; the oracle score is still the only settling evidence.
