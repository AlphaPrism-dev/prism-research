# Red team L0186 (read-only; write only /home/alex/Bionz-x-research-QEMU/loop/scratch/L0186/redteam-report.md)

R = /home/alex/Bionz-x-research-QEMU, S = R/loop/scratch/L0186. Claim: S/report.md and
R/.claude/worktrees/L0186/LEAD-RESULT.json. Check with commands, no QEMU:
1. For bcm-2 and ctl-1: quote the saved guest ap.log, mod log and serial lines; do they support "first failing step" per
   arm? Is bcmdhd really the first failure in bcm-2 (earlier insmod errors in dmesg/ap.log count)? Same mod, loader and
   build in both arms (commands.txt, sha256)? Did both start from the same frame?
2. qemu-cmdline.txt of every attempt including bcm-1: `-nic none` present, no -netdev/-net/hostfwd?
3. Counting: are all attempts reported with per-attempt totals? Any session without an exact argv?
4. docs/evidence/0700-qemu-touchscreen-peripherals-and-multimodel.md: what exactly does it claim about bcmdhd loading
   with the modelled BCM4339 (quote)? Does that record's method differ (module order, firmware path, build)? Check the
   si_attach path in qemu-a6400/qemu-overlay/hw/misc/cxd90045_bcm4339.c only as far as needed to say whether the claim's
   target file is plausible (run `graphify query "bcm4339 si_attach chipcommon backplane" --graph R/graphify-out/graph.json` first).
5. Does anything show WiFiSync itself is at fault or not at fault? State the limit.
Verdict line first (UPHELD / UPHELD WITH CORRECTION / REFUTED), then at most 14 lines with file:line evidence.
