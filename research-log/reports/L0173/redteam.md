# Red team L0173 — try to REFUTE the claim in .claude/worktrees/L0173/LEAD-RESULT.json (declared PROBE)

Claim: holding guest word 0x6434ce28 at 0 (plugin loop/scratch/L0173/hold.c writes it after the store 0x638f8108)
keeps all 32 preview picks in the RAM ring, and after the 130 s rear-centre press the VPH centre shows the 8-column
bar pattern in 2/2 boots, while 2/2 log-only boots show 27 low / 5 high picks and a black centre; all four end at
index 42 / 0x897F / 0 mismatches. All paths under /home/alex/Bionz-x-research-QEMU. Build loop/builds/L0170.
Files: loop/scratch/L0173/{hold.c,analyze.py,check.txt}, loop/runs/L0173/{hold_1,hold_2,log_1,log_2}/.

1. Read hold.c: does it write anything besides that word, or change code or registers? Is the store address and value
   what is logged? Could the plugin itself (not the held word) cause the difference (log mode is the control)?
2. Re-run analyze.py (to loop/scratch/L0173/rt_*), open the screendumps and check bar values, dialog state and that
   the bars come from the firmware's display path (which buffer the display scans in each mode; LIVEVIEW_SOURCE=bars
   is the declared pixel source).
3. Side effects: compare hold and log runs for new errors, exceptions, unimp or guest_errors lines, other firmware
   state that differs (sequencer, OSD items such as NO CARD), and whether bars persist to a late screendump (300 s).
4. Timing: does a hold boot WITHOUT the key press show anything different at 128 s? 
At most 4 boots, one at a time, no repository or model change. Delete qcow2 and files over 100 MB. Write only
loop/scratch/L0173/rt_*; report in rt_report.txt. Final answer at most 10 lines: UPHELD / UPHELD WITH CORRECTION /
REFUTED, each point PROVEN or INFERRED, and the single best next step toward a real (non-probe) fix.
