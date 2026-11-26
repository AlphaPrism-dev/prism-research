# Red team L0174 — try to REFUTE the claim in .claude/worktrees/L0174/LEAD-RESULT.json

Claim: firmware static data declares on-chip memory at 0xFE000000 covering at least up to 0xFE20A880 (kernel cache
type predicate: 16 MiB window; kernel .data table at Image file 0x3d3d44: 0xFE000000-0xFE400000; av-cam constants
0x300000 / 0xC0000 near file 0x19b1c0); physical backing beyond 1 MiB is not verified. All paths under
/home/alex/Bionz-x-research-QEMU. Files: loop/scratch/L0174/{check.txt,analyze.py}; inputs
artifacts/qemu-a6400/inputs-a/ (read only). Graph first: graphify query "eSRAM region table 0xFE400000 allocator
dmm" --graph /home/alex/Bionz-x-research-QEMU/graphify-out/graph.json

1. Re-run analyze.py (to loop/scratch/L0174/rt_*) and re-read the bytes yourself.
2. Identity of the .data table at 0x3d3d44: find the code that references it and what it means (address-space
   attribute regions? bus decode? real memory?). A classifier or MMU attribute range is NOT proof of memory: say
   plainly what each source proves and what it does not.
3. The av-cam constants: find the function using them; is 0x300000 an eSRAM pool size, and what base does it get?
   Which allocator returns 0xfe060000 (trace the handle 0x32b table or the IPC reply source: kernel module, dmm,
   boot parameters)? Any firmware size record for eSRAM in kernel modules or the initrd (grep -a for esram).
4. State the strongest evidence AGAINST backing beyond 1 MiB.
No boots. No model change. Write only loop/scratch/L0174/rt_*; report in rt_report.txt. Final answer at most 10
lines: UPHELD / UPHELD WITH CORRECTION / REFUTED, each point PROVEN or INFERRED, and whether a model that backs
0xFE000000-0xFE3FFFFF as RAM is justified, justified only as a declared stand-in, or not justified.
