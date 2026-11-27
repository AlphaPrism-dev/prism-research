# Red team L0198 (read-only; write only /home/alex/Bionz-x-research-QEMU/loop/scratch/L0198/redteam-report.md)

R = /home/alex/Bionz-x-research-QEMU, W = R/.claude/worktrees/L0198, S = R/loop/scratch/L0198. Claim:
W/LEAD-RESULT.json (Arrivederci ON/OFF read by QMP pmemsave: GAMMA, COLOR, REFADR0 stock -> ARRI -> before exactly;
CC_TUNING 0x0442d8b8 reads 0xffff at ON although the mod writes 0x0000). No QEMU boot, no panel session. Host tests
may run with HOME and TMPDIR inside S (outputs in S/redteam-tmp). Try to REFUTE it:
1. Recompute the four regions from the saved snapshot files in S/s2/session with your own code and constants parsed
   from R/loop/scratch/L0185/mods/arrivederci/arrivederci_data.h and R/mods/arri_isp/arrivederci/arrivederci.c
   (non-ILCE6400A branch). Count every changed byte in the sampled pages between before2, on, on-menuout and off.
2. CC_TUNING: quote the source lines (arri_life, swap) and state what ON and OFF should write. Quote the mod's own
   log lines from S/s2 (lut3d=?, which code). What does the code 'w' prove about the write at that moment (read-back
   in swap)? Is "written then refilled by the firmware" observed or inferred; are other explanations open (write to
   another mapping, cached /dev/mem mapping, code not the same as the source: check the packed .mod bytes)?
3. Did anything else write 0x0442d8b8 (before1 vs before2; on vs on-menuout)? What does R/docs/evidence E0679 say
   about this value, for which camera build, and does it apply here?
4. Times: ON key, snapshot on, OFF key, snapshot off (quote the clock). Mount counts evidence lines.
5. Both sessions counted; is s1's abort as described (quote the error); the replacement-session rule (one, after a
   unit test) met? `-nic none` quote; S/pgrep-end.txt empty; `pgrep -ax qemu-system-arm` now; no change in W besides
   LEAD-RESULT.json.
Note: S/task.md wrongly says CC_TUNING ON = 0xffff; that is the brief author's error, judge against the source.
Verdict line first (UPHELD / UPHELD WITH CORRECTION / REFUTED), then at most 16 lines with file:line evidence.
