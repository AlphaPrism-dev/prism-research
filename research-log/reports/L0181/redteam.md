# Red team L0181 (read-only; write only /home/alex/Bionz-x-research-QEMU/loop/scratch/L0181/redteam-report.md)

Claim (from /home/alex/Bionz-x-research-QEMU/loop/scratch/L0181/report.md and
/home/alex/Bionz-x-research-QEMU/.claude/worktrees/L0181/LEAD-RESULT.json): with MenuTouchFull ON, from 40
byte-identical start frames, 35 ms hold changed the tab 14/20 and 300 ms hold 15/20, so hold time does not decide a
tap; 9 of 40 trials had delta_i2c_bursts 0.

Check, with commands, each of these. Do not run QEMU.
1. Recount changed and delta_i2c_bursts per trial from the four CSVs (on-35.csv, on-300.csv, on-35b.csv, on-300b.csv
   in /home/alex/Bionz-x-research-QEMU/loop/scratch/L0181/). Do the totals 14/20, 15/20 and 9 zero-delta trials hold?
2. Was the hold actually applied? Read tools.diff and the copies rear_panel_qom.py / tap_test.py in that folder:
   does a 300 ms request reach the sleep between button down and up? Check on-300.log for the payload sent.
3. Are all 40 start hashes identical (start_hash column)? Do end frames that count as "changed" decode to Playback?
   (sha256 of the end_png files vs the end_hash column.)
4. Is "delta_i2c_bursts 0 = not delivered" supported, or could the counter window miss reads (when is it read
   relative to the tap and the 5 s wait; see tap_test.py)?
5. Were HOME/TMPDIR inside the out dir; any new /tmp/a6400-* left? (`ls -ld /tmp/a6400-* 2>/dev/null`)
Verdict line first: UPHELD / UPHELD WITH CORRECTION / REFUTED, then at most 12 lines with file:line evidence.
