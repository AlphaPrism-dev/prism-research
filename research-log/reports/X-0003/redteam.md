# Red team X-0003 — try to falsify loop/scratch/X-0003/report.md (read-only, no QEMU boot)

Repository root: /home/alex/Bionz-x-research-QEMU. Write only into loop/scratch/X-0003/ (file rt_report.txt).
Graph first: graphify query "moddev im.elf /usr mount qemu inputs native mod loader boot" --budget 4000 --graph /home/alex/Bionz-x-research-QEMU/graphify-out/graph.json

Attack these claims, one verdict each (UPHELD / UPHELD WITH CORRECTION / REFUTED / UNSUPPORTED), with file:line proof:
1. Rows (a),(b) "custom kernel and initrd load today": open the E0710 record in docs/evidence/. Which input directory,
   QEMU build and machine options did it use? Is its custom kernel or initrd present in this repository, or private?
2. Row (d) "native mod loads today, work 0": open the E0575 and E0577 records. Which input set mounted /usr and ran
   im.elf? Check loop/runs/sync-merged-r4-promote/20261126T234134Z/serial.log: does /usr mount, and does im.elf or any
   moddev line appear? Can a native mod load on artifacts/qemu-a6400/inputs-a as it is today? If not, name exactly what
   differs (which input file or partition) and whether artifacts/ or another directory in this repository has it.
3. Row (e) "patched av-cam needs reprepare": read tools/research/qemu_boot_inputs.py prepare() and main(). Can prepare
   take a patched av-cam, or does it only extract from a capture dump (so a patched file is impossible without a patched
   dump or a code change)? Is the capture source it needs present on this machine inside the repository?
4. Any claim in the report that has no file:line or command output behind it.

Rules: no QEMU, no camera, no network, edit no repository file, create no manifest or hash.
Output: loop/scratch/X-0003/rt_report.txt at most 60 lines, starting with one line per claim: "claim N: VERDICT - reason".
Your final answer: at most 15 lines.
