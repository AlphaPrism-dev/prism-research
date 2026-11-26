# Red team L0160 — try to REFUTE: "SIRCS +0x008/+0x01C/+0x020 are never loaded; three write-only rules retire them"

Claim files: worktree /home/alex/Bionz-x-research-QEMU/.claude/worktrees/L0160 (commit 9e58c91, read-only for you),
loop/scratch/L0160/contract.txt, LEAD-RESULT.json in the worktree root, loop/findings/F-0095.md.
Out dir for your scripts and output: /home/alex/Bionz-x-research-QEMU/loop/scratch/L0160/ (new files rt_*).

KNOWN GAP: the lead did NOT disassemble the SIRCS driver. It copied F-0095. In emmc.ko a register-dump helper loads
whole ranges from the MMIO base, which refuted two eMMC offsets. Check SIRCS for the same thing yourself.

1. Get the SIRCS kernel module that the booted system loads (F-0095: kmod_sircs.ko sha256 956d6bcb...). It is not in
   artifacts/qemu-a6400/inputs-a/nflasha3-initrd; look in the eMMC rootfs inside
   /home/alex/Bionz-x-research-QEMU/artifacts/qemu-a6400/inputs-a/emmc.img (read-only, parse the partition and ext2/4
   with stdlib; an ext2 walk is in loop/scratch/L0115/rt_check.py) or any copy already under this repository folder
   (search only inside the folder). Record the path and sha256. If you cannot obtain bytes with sha256 956d6bcb, the
   static proof is NOT verified: verdict REFUTED (unproven), say so.
2. Disassemble it (/home/alex/Bionz-x-research-QEMU/loop/tools/venv/bin/python -I, capstone; parse ELF with struct).
   List EVERY load instruction whose address derives from the ioremapped base, including dump/debug/suspend helpers,
   loops over ranges, register offsets and passed-around pointers. Any load that can reach +0x008, +0x01C or +0x020,
   or any computed access you cannot bound, refutes that offset.
3. Check no other module or the kernel (inputs-a/nflasha3-Image) or av-cam.bin accesses 0xF2400000 +0x008/+0x01C/+0x020
   with a load.
4. Review the diff (`git -C .claude/worktrees/L0160 diff main..`): exactly three 4-byte windows, no other behaviour
   change for existing kinds, no window over +0x000 or any other address.
5. Synthetic read: run loop/builds/L0160/build/qemu-system-arm with the sony-a6400 machine under -S and -qtest stdio
   (or the QEMU gdb/qmp physical read) with `-d unimp -D <your out file>`, read 0xF2400008, 0xF240001C, 0xF2400020 and
   write one of them. Reads must log "cxd90045.sircs-wo-...unmodelled: unimplemented device read" in the form
   `^\S+\.unmodelled: unimplemented device (read|write)\s+\(size \d+, offset (0x...)`, writes must log nothing.
   Take the machine arguments from qemu-a6400/run.sh. One QEMU at a time; quit it afterwards. If the machine cannot
   start this way, report "synthetic read not run" and why.

Write /home/alex/Bionz-x-research-QEMU/loop/scratch/L0160/rt_report.txt. Final answer at most 10 lines: verdict
UPHELD / UPHELD WITH CORRECTION / REFUTED, with the load-site count per offset and the file paths. No disassembly
listings in any repository file.
