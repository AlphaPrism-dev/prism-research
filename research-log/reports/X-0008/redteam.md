Red team X-0008. Read-only except your report file. Do not boot QEMU, compile, or run the oracle.
Repo: /home/alex/Bionz-x-research-QEMU. Evidence: loop/scratch/X-0008/ (report.md, trials.csv, trial-*.csv,
test-*.csv, frames/, rear_panel_qom.diff, panel-run.out, guest logs) and loop/tools/mods/tap_test.py, rear_panel_qom.py.

CLAIMS
1. 20 trials from a byte-identical start frame: mod OFF 0/10 taps changed the tab, mod ON 8/10.
2. The 2 unchanged ON taps (trials 5, 8) were read by the guest (delta i2c_bursts 9 and 4).

Try to falsify. Check at least: recompute the counts and frame hashes from frames/ for all 20 rows; were there extra
trials that were run and left out (test-*.csv, panel-run.out: count every tap request); is the changed/unchanged rule
(tab strip hash) applied the same to both states; does a nonzero i2c_bursts delta prove THIS tap was read
(qemu-a6400/qemu-overlay/hw/misc/cxd90045_touch.c; consider reads not caused by the tap); what does the "retries"
column mean and does it bias the sample; mod state per block confirmed by the guest log.

Verdict per claim (upheld / upheld with correction / refuted), at most 20 lines, to
loop/scratch/X-0008/redteam-report.md in the main checkout.
