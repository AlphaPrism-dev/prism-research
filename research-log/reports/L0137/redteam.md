UPHELD

- av-cam sha256 dd8f8d0cc74ad4b7…; 0x63A7EE5E ldr r4,[pc,#0x11c] -> lit 0x63A7EF7C=0x0093E01A, + add r4,pc (0x63A7EE66) = 0x643BCE80; r0 stored at +0/+4/+8/+C; 4 calls with r0=4 and r1=0,1,2,3.
- 0x63A7EF46/48 ldr.lit 0x63A7EFA0=0x0093DF32, 0x63A7EFA4=0x004F7994; + add r0/r1,pc at 0x63A7EF4A/4C = 0x643BCE80 and 0x63F768E4; 16 bytes at 0x63F768E4 = b"SA1_V1.0SA5_V1.0"; cmp #0x10 loop, strb at 0x63A7EF64.
- Accessor 0x63A7BAF0 maps index 4 -> 0xF35D0000 (0/1/2/3 -> 0xF34A/B/C/0xF35C); (0x3C+(n&3))*4 = +0xF0/+0xF4/+0xF8/+0xFC.
- Independent 7,461,344-insn scan: 0 direct 0xF35D00F0..FC literals, 0 MOVT #0xF35D, 15 base-0xF35D0000 loaders; only 0x63A7BB18/1A computes +0xF0..FC; the other 14 touch +0,4,8,C,1C,30,80,84,88.
- Handler returns the 4 constant words 0x5F314153/0x302E3156/0x5F354153/0x302E3156 and correct 1/2-byte bytes; LITTLE_ENDIAN, valid/impl 1..4.
- Writes log "cxd90045.sa4-id: write …" (LOG_UNIMP), not ".unmodelled:", so the oracle would not count one; baseline has no write at 0x35D00F0..FC.
- Map: sa_cores 0xF34A/B/C/0xF35C size 0x1000; all f292 windows below 0xF35D0000; catch-all 0xF0000000+0x8000000 @-1000; only >-1000 region in the 0xF35D0000 page is the 0x10-byte @-600 window; rest stays catch-all.
- Score 57->53 distinct / 37->33 reads; removed exactly read 0x35d00f0/f4/f8/fc, added none; both run_states 42/0x897F/[]; Q0,Q4 true; identity inputs match baseline.
- Caveat: repeated unmodelled accesses 1228->1230 (distinct pairs unchanged); value is the firmware-expected constant, not a bus capture (declared in the code).
- Diff HEAD 9f7e871: only sony_a6400.c + test_qemu_l0137_sa4_id.py; test reads only the overlay source, no loop/oracle; no instrument_paths touched.
- Check: loop/tools/venv/bin/python -I loop/scratch/L0137/rt_check.py -> loop/scratch/L0137/rt_check.txt (ALL CHECKS PASSED).
