# Red team L0143 (read-only on /home/alex/Bionz-x-research-QEMU/.claude/worktrees/L0143)

Claim: the oracle's VPH banner "Running on NTSC." is driven by Backup unit 0x010704FD (TV system, 1 byte,
data_offset 781262 = 0xBEBCE, captured 0x01 = NTSC; 0x00 = PAL suppresses it). Deciding code: MprCtrl::GetTvSystem
in libmprctrl.so at 0x14420 (literal 0x010704FD at 0x14474, table 0x26E3C = {1,0}); viewUnified2 0x1E5426 caches
the byte; CautionRsrcConfig.so holds the NTSC/PAL banner pair at 0x5DE4 / 0x695C. 0x01070148 is only the Setup
menu availability. Evidence: /home/alex/Bionz-x-research-QEMU/loop/scratch/L0143/check.txt and the files the lead
extracted under /home/alex/Bionz-x-research-QEMU/loop/scratch/L0143/ (reproducer: gen_check.py).

Alternative to rule out: the banner is chosen by a DIFFERENT condition (e.g. a region/destination unit compared
with the TV system, or a "first boot after change" flag), so flipping 0x010704FD alone might show "Running on PAL."
or another notice instead of removing it.

## Your ONE check (no QEMU run)
1. Independently disassemble (loop/tools/venv/bin/python -I, capstone, CS_MODE_THUMB) the code that SELECTS and
   SHOWS the power-on banner (start from the CautionRsrcConfig.so entries at 0x5DE4 / 0x695C and their callers or
   the caller of GetTvSystem that leads to the caution display). Does any path show a banner for PAL too (e.g.
   "Running on PAL.")? Search the extracted string_english.uxc for "Running on PAL" and report it.
2. List every Backup unit literal (0x0107xxxx and 0x01xxxxxx near the decision) the banner path reads, with its
   current bytes via `PYTHONPATH=/home/alex/Bionz-x-research-QEMU python3` +
   `from src.a6400.execution.backup_service import BK4PresetState` on
   /home/alex/Bionz-x-research-QEMU/artifacts/qemu-a6400/inputs-a/Backup.bin (read-only).
Save to /home/alex/Bionz-x-research-QEMU/loop/scratch/L0143/rt_check.txt. Verdict: upheld / refuted / upheld with
correction (e.g. "PAL shows its own banner"), at most 10 lines.
