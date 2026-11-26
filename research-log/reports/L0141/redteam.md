# L0141 red team — opt-in TCG time-dilation

VERDICT: UPHELD WITH CORRECTION

1. Clock: `get_clock()/S` is the only VM-clock transform; `QEMU_CLOCK_VIRTUAL` (system/cpus.c:232) and `VIRTUAL_RT` (util/qemu-timer.c:661) both reach it; `REALTIME`/`HOST` and `cpu_get_ticks` stay host (separate), so no guest-visible timer is left undilated.
2. Monotonic and continuous: integer division is non-decreasing; `cpu_enable_ticks`/`cpu_disable_ticks` add and subtract the same dilated value (system/cpu-timers.c:120,138).
3. S=1 identity: default factor is 1 (system/cpu-timers.c:43); the icount refusal precedes the assignment (accel/tcg/tcg-all.c:113-120) and `do_configure_icount` runs before accel init (system/vl.c:2441); run C hit the refusal.
4. Control D matches L0135/A milestones (0.657233/0.742897 vs 0.657892/0.753503) and has no fault line.
5. M1/M4 quote `PC is at 0x639317b4` in `liro-kliro_66`; M8/M16 have zero `PC is at`/fault lines and reach D's last line.
6. Timer deadlines: `main_loop_wait` passes the raw VIRTUAL-ns delta to `os_host_main_loop_wait` (util/main-loop.c:591), so wake-ups are S times early (busy poll, never late virtual timers); this explains peak load 3.48/3.87.
7. Diff scope: only the v11 patch and the new test; HEAD~1 patch is an exact 10836-byte prefix of HEAD; numstat 141/0 and 111/0.
8. Bind hashes match the report: qemu 20cda3…, patch 9ec6b1…, run.sh b6f861…, av-cam dd8f8d….
9. Oracle: `ladder.json` has no `instrument_paths`; the `loop/oracle/instr` copy is untouched (sha256 3760098…), so no instrument was modified.
10. Correction: dilation slows guest time, not host wall time (M8 12.56 s / M16 13.62 s vs D 10.77 s to `end entry_main`); "speed" is guest-time reach.
11. Correction: vmstate `cpu_clock_offset` is saved in dilated ns; same-S restore is continuous, a different-S or icount restore would jump.
12. No device model, guest RAM, PC branch, constant return, `LOG_UNIMP`/`LOG_GUEST_ERROR`, or oracle-instrument change; evidence binding and run data reproduce.

Log: `loop/scratch/L0141/rt_check.py` -> `loop/scratch/L0141/rt_check.txt` (all checks pass, no QEMU started).
