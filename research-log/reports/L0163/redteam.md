# Red team L0163 — try to REFUTE: "a rear-centre press cannot make the frame check (Q3) pass under NTSC on L0160"

The lead (loop/scratch/L0163/{summary.txt,check.txt,run_boot.py,measure.py}, LEAD-RESULT.json in the worktree) found:
press at t=100 s no change (2/2); press at t=130 s dismisses the NTSC notice (ONE boot) and shows the shooting layout
with a black live-view centre (centre_nonblack_frac 0.0002 at t=150 and 175); state stays 42/0x897F/0.
Earlier record: docs/evidence/0591 saw a colour-bar chart after dismissing the notice; loop/findings/F-0143b.md saw
bars under the OSD with TV_SYSTEM=pal.

Check, one QEMU at a time, build loop/builds/L0160, same env plus REAR_CONTROLS=1, at most 5 boots:
1. Reproduce the late press twice, sampling the screendump every 20 s from t=135 to t=300 s: does the centre ever
   become non-black (delayed live view)?
2. Read-only reason for the black centre: is the live-view display channel (ch51) enabled and pointed at a buffer
   that holds the bars after the dismissal (compare with docs/evidence/0591 and 0651 and the PAL run in F-0143b)? Use
   QMP physical reads / the run log [VPH] lines; do not change the machine.
3. If you find a concrete cause, you may try ONE further declared variant of the same press (a second rear-centre
   press, or a different press time), nothing else: no other keys, no settings, no code change.
Do not touch loop/oracle/ or loop/builds/. Leave no QEMU running. Write only loop/scratch/L0163/rt_*; write
rt_report.txt. Final answer at most 10 lines: UPHELD / UPHELD WITH CORRECTION / REFUTED, with the best
centre_nonblack_frac seen and the cause of the black centre (PROVEN or INFERRED).
