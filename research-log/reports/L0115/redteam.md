VERDICT: UPHELD WITH CORRECTION: no static owner is found in the 6 initrd modules, but the scan's F3123000 attribution for +0x138/+0x148 is unsupported (no call edge), and the other F312 bases were never checked.

Evidence (script: loop/scratch/L0115/rt_check.py, output: loop/scratch/L0115/rt_check.txt):
1. ext2 walk (own parser, no lead code): 6 .ko modules confirmed (nand, lld, dmac, emmc, ldec, devno), 12 regular files in total. The 9 allocated-but-unreached inodes are reserved inodes 1 and 3-10, so the unpacker missed no files.
2. Literal and movt search over the initrd ELF files: 0 aligned hits for the 17 targets or their page words in any .ko. The 2 unaligned hits are in lib/libc-2.11.2.so, which is not a module. movt-with-page-high candidates in all 6 .ko: 0.
3. Pool 0xF3123000 (0x63799C5C, 0x63799C84, 0x63799CFC) has the 7 Thumb loaders the lead cites (0x63799C48, C70, CBE, CC6, CCE, CD6, CDE), all into r0.
4. BL at 0x63799CAE and BL at 0x63799CD2 both call 0x63CEF180 (LDR.W r3,[r0,#0x160]; STR.W r3,[r0,#0x160]). The +0x160 access is call-linked. Offset +0x000 is not touched on this path.
5. Correction: scan.txt lines 138-139 (ST ea=0xF3123138 at 0x63CEF16E, ea=0xF3123148 at 0x63CEF17A) sit in stubs 0x63CEF168 and 0x63CEF174. A whole-file BL scan finds no BL/B into those stubs, so base_lit=F3123000 there is assumed, not traced from the 7 loaders.
6. Correction: F3122000 is a neighbouring base in the same cluster (pool 0x63799C58/C80/CF8, loader at 0x63799C44). F3120000 (18 pool words) and F3121000 also exist. The scan covers only pages F3123/F3203/F3212/F3215/F35D0, so "other pages: literals without loaders or absent" is unverified. An imm12 offset cannot reach F3123000 from F3122000 (it needs +0x1000), so this does not refute the claim.
7. F35D0000 (13 pool words, Thumb loaders into r3) and the F35D0100/0200 bases: the window tracker found 0 exact-target EA hits for F0..FC. It does not follow calls, so this is not proof of absence. Check 3 is not resolved.
8. Limit: the tracker follows a linear 96-halfword window with no interprocedural flow, so the +0x000 result rests on the window plus the BL-edge check, not on a full CFG.
