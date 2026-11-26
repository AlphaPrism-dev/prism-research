# Red team L0162 — try to REFUTE two claims

A: "no device-model-caused guest wait reaches 10% of guest samples" (loop/scratch/L0162/{summary.txt,profile.txt,
aggregate.py,boot_hmp.py,runs/full3}). Check with your own parser; whether QMP "info registers -a" on a running TCG
vCPU gives a usable PC (stale until a translation-block boundary? same value repeated?); whether the 54% WFI idle
hides a wait that a model causes (the guest idling for a late interrupt or a timer a model drives): say what would
distinguish that, using the sample timeline.
B: "a gdb stop makes the default-on CXD4115 watchdog fire (about 0.38 s stops) under -icount shift=0,sleep=on"
(LEAD-RESULT.json method_note; runs/pilot2, runs/detach0). Verify from the logs, then reproduce with one QEMU boot at
a time using loop/builds/L0160: one run with gdb stops and the watchdog on, one with WATCHDOG=0 (machine option
watchdog=off), same stops. Count "cxd4115-wdt" expiry lines and "Brought up 4 CPUs". Also state whether QEMU's
virtual clock advances while the VM is stopped here (read the source in loop/builds/L0160 if needed).
Write only loop/scratch/L0162/rt_*. Leave no QEMU running. Write rt_report.txt; final answer at most 10 lines with a
verdict per claim: UPHELD / UPHELD WITH CORRECTION / REFUTED.
