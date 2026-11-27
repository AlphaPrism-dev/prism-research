# Red team L0184 (read-only; write only /home/alex/Bionz-x-research-QEMU/loop/scratch/L0184/redteam-report.md)

Folder /home/alex/Bionz-x-research-QEMU/loop/scratch/L0184/ (report.md, analysis.json, per-mod dirs), worktree
/home/alex/Bionz-x-research-QEMU/.claude/worktrees/L0184/LEAD-RESULT.json. Claim: of the 10 files in
/home/alex/Bionz-x-research-QEMU/mods/ilce_6400a/*.mod, 7 log `mod_on <addr>` and 3 (MenuTouchFull, ModsTabLook,
PhotonBin6MP) log `tgl_err 00000002`; the guest stayed alive 60 s after ON in 10/10.
Check with commands (no QEMU):
1. For each mod dir: does the moddev log really contain the claimed line, after the ON action, in THIS mod's
   session (not a previous one)? Each session loaded only that one mod (panel argv in panel.out/log or commands)?
2. "alive 60 s": verify from files (moddev-60s.txt, serial log grep for Oops/panic/Unable to handle/watchdog/reboot,
   frame change after the liveness key). Any run with two boots?
3. Header pattern (orchestrator's observation, check it): bytes 8..11 of each .mod file
   (`python3 -c "import sys;d=open(sys.argv[1],'rb').read();print(d[:16].hex())" <file>`): is bit 0x04 of byte 8 set
   in exactly the 3 failing files and none of the 7 ON files? Find what that field means in the loader source
   (grep the mod loader v2 source under /home/alex/Bionz-x-research-QEMU/mods/ and tools/native_camera/ for the SMOD
   header struct and the code path that returns 2 / tgl_err; graphify query first:
   `graphify query "SMOD header flags tgl_err" --graph /home/alex/Bionz-x-research-QEMU/graphify-out/graph.json`).
4. sha256.txt matches the mod files; no mod file modified (git status of mods/).
Verdict line first (UPHELD / UPHELD WITH CORRECTION / REFUTED), then at most 14 lines with file:line evidence.
