Red team lead L0180 (diagnosis, no emulator change). R=/home/alex/Bionz-x-research-QEMU; every loop/ path is under R.
Read-only. Write only under R/loop/scratch/L0180/redteam/ (HOME and TMPDIR inside it). Do NOT start qemu-system-arm
and do not compile: another job is building and testing. Work from the saved run files.

CLAIM (R/loop/scratch/L0180/report.md, table.csv): over 8 boots of 300 s (control build L0175-v2 vs fix build L0179,
SRAM_STANDIN=1, with and without a rear-centre press), the fix adds exactly one store to page 0xF3040000 after 70 s
(offset 0x8, value 0, PC 0x63788506); nothing new reaches 0xF3041000; the screen is the same in both builds (no press:
black centre; press: bars from t140).

TRY TO FALSIFY, each with your own command and saved output:
1. Recount the stores per run from */run.log (before and after 70 s) and the fix-minus-control set.
2. Did the watch window cover 0xF3041000 at all (w=0xf3040000:0x1000)? If not, the "nothing reaches the preview group"
   claim is unsupported: say so.
3. Check each run's meta (build sha256, SRAM_STANDIN, press time, key delivery control in press.json) and that control
   and fix really used different binaries.
4. Compare the screendumps yourself (pixel counts or hashes per time and cell) and open at least one t200 per cell.
5. Does the evidence support the hypothesis "the firmware goes on to program the preview path", or only "one more
   store, no visible effect"? Say what was not measured (for example other device pages).
OUTPUT: R/loop/scratch/L0180/redteam/report.md, at most 15 lines, first line VERDICT: upheld / upheld with correction /
refuted.
