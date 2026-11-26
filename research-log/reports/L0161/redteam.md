# Red team L0161 — try to REFUTE: "no single QEMU function or device-model callback reaches 10% of host wall time"

Read-only: loop/scratch/L0161/{summary.txt,profile.txt,check.txt,aggregate.py,boot.py} and runs/dense_then_free,
runs/unsampled4 under /home/alex/Bionz-x-research-QEMU/loop/scratch/L0161/. Run NO QEMU (another lead is profiling).
Write only loop/scratch/L0161/rt_*.
Check from the raw samples: (1) re-run the aggregation with your own parser; (2) gdb cost was about 0.35 s per 0.5 s
interval: does that bias which states are sampled (icount sleep=on, virtual timers bursting after each stop)? compare
the sampled run's guest log timing with the unsampled run; (3) inclusive time: is there a function that is NOT the
leaf but appears in >= 10% of samples' call chains and is attackable (for example a device model, notify or dirty-log
path)? list every such function with its share; (4) the "???" frames: how much is unnamed, and can it hide a hot spot;
(5) does the run reach the final state, or only the same late serial lines?
Write loop/scratch/L0161/rt_report.txt. Final answer at most 10 lines: UPHELD / UPHELD WITH CORRECTION / REFUTED.
