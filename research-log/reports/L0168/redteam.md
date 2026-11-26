# Red team L0168 — try to REFUTE: "no guest-programmed state explains 0xfe060000 / 0xfe16a400; only hardware can"

Claim files: .claude/worktrees/L0168/LEAD-RESULT.json, loop/scratch/L0168/{check.txt,analyze.py,probe*,run_boot_watch.py,
rsp_watch.py}. av-cam dd8f8d0c at VA 0x635C6000 (loop/tools/venv/bin/python -I loop/scratch/L0150/disasm2.py <VA>
<decimal bytes>). Tools: loop/tools/watch/ (read-only plugin), loop/scratch/L0163/run_boot.py.
1. Re-check the trace (descriptor word +4 <- memcpy 0x63ac79ac <- per-frame preview descriptor at caller r4+0xc).
2. GO ONE OR TWO LEVELS FURTHER: who first writes the value 0xfe060000 / 0xfe16a400 into the source structure?
   Search av-cam.bin, nflasha3-Image, initrd, emmc.img modules and Backup.bin for those constants and for the bases
   and sizes that would produce them (allocator or pool tables, memory map, DMM/udif records, kernel resource
   records). Is it a deliberate pool in on-chip SRAM, an allocator fallback after a failed allocation (which model gap
   made it fail?), or an address from another bus space? Why only after about 28 frames, without any key press?
3. Check the E0647 / E0415 statements about 0xFE000000-0xFEFFFFFF and the kernel's own mapping of that window.
4. At most 3 QEMU boots, one at a time, read-only plugin only, no guest writes, no model change.
Write only loop/scratch/L0168/rt_*; rt_report.txt. Final answer at most 10 lines: UPHELD / UPHELD WITH CORRECTION /
REFUTED, where the value originates (PROVEN or INFERRED) and the single best next check.
