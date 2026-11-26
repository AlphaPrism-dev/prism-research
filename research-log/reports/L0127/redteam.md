# Red team L0127: UPHELD

Alternative: the two rows disappear because the scored run never reaches those writes (timing/stall variance — `unmodelled_accesses` rose 5,055,245 -> 5,479,807), not because of the windows; and a ZERO row would hide a read if one occurred. Rejected by the baseline log source, the window priority, and the identical final state with the c0 read row intact.
Check: `python3 -I loop/scratch/L0127/rt_check.py` -> `loop/scratch/L0127/rt_check.txt` (31/31 PASS; no QEMU started).
1. Baseline `loop/scratch/L0125/boot1/qemu-d.log`: offset 0x2006000 write size 4 value 0x40 (line 131); offset 0x29320c8 write size 4 value 0 (line 464); zero reads in either 4-byte range; 0x29320c0 read 341 times (line 683+).
2. `cxd90045_f292_read`: v=0 initial; only the RF branch loads `s->regs`; shift/mask return 0 for sizes 1/2/4. The only regions above the -1000 catch-all over the two ranges are the new 4-byte windows at -600; nothing else covers 0xF2006000..3 or 0xF29320C8..B.
3. 0xF29320C0 is covered by no window above -1000, so it still logs; UART0/3 (0xF2000000/0xF2003000, 0x1000), f2931 (0xF2931000/0x1000) and every f290/f2a clock window end outside both targets; no hw/misc/*.c maps a region.
4. `score.json`: unmodelled_top 68 -> 66, removed exactly `write 0x2006000` and `write 0x29320c8`, added none; `read 0x29320c0` remains; unmodelled_reads 42; seq_index 42 / 0x897F / 0 mismatches; identity inputs match L0126.
5. Lead commit 654aa49 touches only `sony_a6400.c` and `test_qemu_l0127_write_only.py`; the test reads only the source (no loop/oracle); ladder.json has no instrument_paths key.
