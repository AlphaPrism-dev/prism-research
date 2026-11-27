# Red team L0195 (read-only; write only /home/alex/Bionz-x-research-QEMU/loop/scratch/L0195/redteam-report.md)

R = /home/alex/Bionz-x-research-QEMU, W = R/.claude/worktrees/L0195, S = R/loop/scratch/L0195. Claim:
W/LEAD-RESULT.json (blocked: no ON/OFF diff). No QEMU boot, no panel session. Host Python tests may run with
HOME and TMPDIR inside S. Check:
1. Relocation claim: the literal 0x056918b8 is not the live table; Mod Loader v2 relocates it by the live libSysDef
   base. Find the loader code that applies the mod's RLC1 records (R/tools/native_camera/mlv2/) and the record in the
   mod build (R/mods/silent_shutter_unlock/build_v2_wsl.sh, R/loop/scratch/L0185/mods/silent/). Is it observed from
   files (which lines) or inferred? Is base+0x208b8 confirmed by session 1 and 2 maps lines (quote them)? Is the
   lead's "target:" line (a fault in trampoline.S) justified, or is the mod correct as designed?
2. Session records: for SilentShutterUnlock, S2, S3 quote the line that ended each; verify "valid dump" of S2
   (md5, size, DD_RC) from guest.log; did any session press center / switch the mod ON (loader log)?
3. Driver review for the next session (S/drive_mod.py against S/drive_mod.py.orig and the raw guest.log of S3): trace
   the whole path after the fixed regex (dump before1, before2, ON, on, OFF, off, cmp -l, sed fetch, byte reader)
   and name every remaining step that never ran live and could fail with this guest (no od/wc/awk): reply size
   limits, 60 s /moddev/sh timeout for 1.3 MB dd or cmp, /tmp free space for 4 dumps, file offsets. Give line numbers.
4. Checker S/check_inh.py: rebuild the 425-bit target set yourself from
   R/mods/silent_shutter_unlock/silent_shutter_unlock.c and compare with the checker's set (count, symmetric
   difference); offset constant for the live base (page start changes with the base: does the checker or driver still
   assume 0x8b8 or skip=22161?); how are "before" bytes obtained; run its tests and quote the result.
5. S/pgrep-end.txt empty and `pgrep -ax qemu-system-arm` now; no change in W besides LEAD-RESULT.json.
Verdict line first (UPHELD / UPHELD WITH CORRECTION / REFUTED), then at most 16 lines with file:line evidence.
