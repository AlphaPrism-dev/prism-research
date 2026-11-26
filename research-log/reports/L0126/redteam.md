# Red team L0126: UPHELD WITH CORRECTION

Correction: `main` advanced 2767647 -> 31526fa after L0126 branched, so literal `git diff main..` now also lists test_qemu_l0122_zero_windows.py. The lead's own commit a44eb43 touches exactly sony_a6400.c + test_qemu_l0126_f30a0_rf.py, and the l0122 blob is identical at HEAD^ and HEAD (lead did not edit it).
Alternative: the 72->68 drop is a logging artefact (new device name or window-relative offset) and the RF read (0x303) diverges from the catch-all's 0.
Check: `python3 -I loop/scratch/L0126/rt_check.py` -> loop/scratch/L0126/rt_check.txt (32/32 PASS; no QEMU started).
1. Baseline log lines 1579-1582: write 0x30a0004=0x303, read, write 0x30a0008=0x715, read; first access to each is a write; no access to 0x30a0000 or 0x30a000c.
2. Unlisted path logs `VALUE = (s->base + off) - 0xF0000000`, i.e. absolute 0x30a0000-based: `cxd90045.f30a0.unmodelled: unimplemented device read  (size 4, offset 0x30a0000)`; the oracle UNMODELLED_RE matches and captures 0x30a0000. Unlisted in-window accesses are neither hidden nor remapped, so the drop is exactly the 4 real pairs.
3. Only f292 window over 0xF30A0000..F is 0xF30A0000/0x10; no misc/*.c maps it. Fill container 0xF30A0000/0x2000 prio -100 has its only leaf at +0x1280/0x80 (transparent at +0x0..+0xF); new window -600 beats the -1000 catch-all.
4. score.json: distinct 72 (L0122-r4) -> 68; read+write 0x30a0004/0x30a0008 gone; read+write 0x30a0010/0x30a0014/0x30a0018/0x30a001c remain.
Caveat: L0126's two oracle runs disagree on one request/report bit (`disagree_note`); the scored furthest run is seq_index 42, mismatch 0 both before and after, admissible.
