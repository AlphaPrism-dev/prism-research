# Red team capture-tool — try to REFUTE: "ro_words can only read the listed offsets of --go'ed allowlisted pages"

This tool will run as root on a physical camera, where one bad access can reboot it. Files (read-only for you):
/home/alex/Bionz-x-research-QEMU/loop/tools/capture/{ro_words.c,test_ro_words.py,README.md}, policy
/home/alex/Bionz-x-research-QEMU/tools/devmem_policy.py, handover loop/HANDOVER-capture.md.
Write your scripts and output only under /home/alex/Bionz-x-research-QEMU/loop/scratch/capture-tool/ (names rt_*).
Never open the host's real /dev/mem, never touch a camera or USB, no network.

1. Build it with the host gcc into your own directory. Fuzz the argument parser with --mem <sparse file>: look for any
   input that reads a page or offset not listed, skips the --go or allowlist check, truncates an address (32/64 bit),
   or reads before all arguments are validated. Use strace if present, else an LD_PRELOAD or gdb check of mmap
   offsets and sizes.
2. Check the compiled access: exactly one load of the requested width per address (disassemble the host build).
   Say whether an ARMv7 compiler could split or widen it, from the C code alone.
3. Check 32-bit off_t / mmap offset handling for pages above 0x80000000 with _FILE_OFFSET_BITS=64.
4. Check signal handling (siglongjmp from SIGBUS inside the access, repeated faults, fault during printing).
5. Check every command in README.md section "Capture commands" against the handover address list: any address not in
   the list, any wrong width.
6. Is there any way --mem makes it unsafe on the camera (for example /dev/kmem)?

Write loop/scratch/capture-tool/rt_report.txt. Final answer at most 10 lines: UPHELD / UPHELD WITH CORRECTION /
REFUTED, with each defect found and its reproduction command.
