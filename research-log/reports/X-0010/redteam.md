Red team X-0010. Read-only except your report file. Do not boot QEMU or run the oracle.
Repo: /home/alex/Bionz-x-research-QEMU. Evidence: loop/scratch/X-0010/ (report.md, table_*.md, run1..run5/
{samples.json,serial.log}, harness.py, evidence/, recon2/kallsyms.txt), loop/scratch/X-0003/probe2.log.

CLAIMS
1. Guest time is not frozen after sequencer index 42: jiffies advances in all 5 runs.
2. In 1 of 5 runs the guest uptime heartbeat stops (shell starved) with the same signature as X-0003.

Try to falsify. Check: is 0x004be260 really jiffies (recompute from the evidence; compare jiffies delta with uptime
delta in runs where both exist); compute the guest-seconds per host-second RATE after index 42 for each run from
jiffies (HZ - derive it) and say whether a slow guest clock ALONE explains X-0003's "sleep 12 did not return in
420 s" and run2; did run2's heartbeat really stop, or was the run too short for the next line (look at the interval
between earlier heartbeat lines vs time left); which PCs are seen how often per CPU across all samples (idle vs
busy); is any CPU persistently busy after index 42.
Verdict per claim (upheld / upheld with correction / refuted) with the numbers, at most 20 lines, to
loop/scratch/X-0010/redteam-report.md in the main checkout.
