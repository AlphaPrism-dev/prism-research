# Red team L0187 (read-only; write only /home/alex/Bionz-x-research-QEMU/loop/scratch/L0187/redteam-report.md)

R = /home/alex/Bionz-x-research-QEMU, S = R/loop/scratch/L0187. Claim: S/report.md and
R/.claude/worktrees/L0187/LEAD-RESULT.json. Check with commands, no QEMU:
1. sha256 of S/libs/* vs CAPTURED_HASHES in tools/research/build_qemu_usb_stimulus.py; emmc.img before/after files
   (and recompute the current sha256 of R/artifacts/qemu-a6400/inputs-a/emmc.img).
2. Session S/USBStreamingTest-s1: exact argv; loaded mod = the S/mods build (sha, size); loader and QEMU sha; `-nic none`
   in the QEMU command line that actually ran (find where it is recorded; if nowhere, say so).
3. Loader and mod log lines: was mod_on logged after a driver action (not auto_on)? Per attempt counts, including
   attempt0. What do `gadget_created 00000000`, `configured_state 00000005`, `final_state 00000007` mean in
   mods/usb_streaming_test/*.c (graphify query "usb_streaming_test gadget_created uvc_mod_on" --graph
   R/graphify-out/graph.json first)? Did the uvc_mod_daemon or any stream start? State exactly what "ON" proves.
4. Firmware handling: are the extracted libraries or the generated header anywhere tracked by git
   (git -C R/.claude/worktrees/L0187 status --short --ignored | grep -i -E 'libs|usb_symbols'; git -C R ls-files | grep L0187)?
Verdict line first (UPHELD / UPHELD WITH CORRECTION / REFUTED), then at most 14 lines with file:line evidence.
