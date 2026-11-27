# Red team L0197 (read-only; write only /home/alex/Bionz-x-research-QEMU/loop/scratch/L0197/redteam-report.md)

R = /home/alex/Bionz-x-research-QEMU, W = R/.claude/worktrees/L0197, S = R/loop/scratch/L0197. Claim:
W/LEAD-RESULT.json (confirmed: SilentShutterUnlock ON cleared exactly 425 source-named DefInh bits in rows
0..0x0832, OFF restored every byte). No QEMU boot, no panel session. Host tests may run with HOME and TMPDIR inside S
(put outputs in S/redteam-tmp). Try to REFUTE it:
1. Could the diff be produced by something other than the mod? Quote times: dumps before1/before2, the ON and OFF
   key presses, loader log lines mod_on/mod_off (which clock), and the cmpmem runs. Is there any ON-state change that
   also happens with the mod OFF (is there a no-toggle control longer than the ON interval)? OFF TOTAL 0 bounds what?
2. Does memdiff cmpmem really read live guest memory (not the stored file twice)? Inspect S/memdiff.c cmpmem and the
   guest command lines in S/SilentShutterUnlockL0197a/session/guest.log: pid, address 0x52bc8b8, length, RC lines.
3. Recompute from the saved D lines with your own code and your own target set from
   R/mods/silent_shutter_unlock/silent_shutter_unlock.c; check the D offset convention against memdiff.c (row =
   offset//640, factor = bit within row) and that the table base is right (libSysDef base + 0x208b8; evidence it is
   the mod's table, not only the address the mod writes: stock file bytes at that offset if available without
   extracting new files, else say the check is address-circular).
4. Scope of the claim: what is NOT shown (rows above 0x0832, other writable memory, the libObj.so ExcMgr hook, menu
   behaviour, a second run, the owner's prebuilt mod vs this source build — compare the sha with
   R/mods/silent_shutter_unlock/SilentShutterUnlock.mod).
5. All sessions counted (any directory in S besides the one named)? `-nic none` quote; S/pgrep-end.txt empty;
   `pgrep -ax qemu-system-arm` now; no change in W besides LEAD-RESULT.json.
Verdict line first (UPHELD / UPHELD WITH CORRECTION / REFUTED), then at most 16 lines with file:line evidence.
