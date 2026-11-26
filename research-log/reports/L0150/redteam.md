# Red team L0150 (read-only on /home/alex/Bionz-x-research-QEMU/.claude/worktrees/L0150; no QEMU run)

Claim: under TV_SYSTEM=pal the CamPig stop slots (0x63cd4ef0/0x63cd4f30, writing CamPig u1 +0x50) are called by a
controller teardown T=0x63765ef0 through the chain F=0x6393c348 -> E=0x638b85f8 -> D=0x63902224 (command id 0,
case 0x639022c2) -> C=0x63764d78 -> B=0x63ccd94a (virtual +0x4c) -> A=0x63cce22e -> T -> stop bodies via
[controller+0x48] vtable. The deciding condition is E at 0x638b8610/0x638b8618 `ldrb r4,[state_table]; cmp r4,#1;
bne` on a firmware RAM state byte (unit 1, table index 1); no MMIO/status/IRQ value is read on the path. Stops at
t=2569 and 2770 ms (traced build) with identical chains; NTSC never runs F/E/D's teardown.
Evidence: /home/alex/Bionz-x-research-QEMU/loop/scratch/L0150/check.txt, pal2/campig.log, ntsc/campig.log (STACK
lines = words from the guest SP in the av-cam code range), scripts disasm2.py, xref2.py, cands.py in the same dir.

Alternatives: (1) the chain is stale stack garbage: some candidate words are old return addresses, not live frames,
so the real caller is different; (2) a function on the chain DOES read a model-provided value (an MMIO load, a
field written by an ISR, a semaphore/event result) that the lead missed, e.g. inside C, B or A before the call;
(3) the state byte compared in E is written from a device-driven path (ISR/IRQ handler), so it is model-dependent
after all; (4) NTSC does reach E but with state != 1 (the lead says NTSC never runs it: check the NTSC STACK lines).

## Your ONE check
1. For each chain link X -> Y, disassemble (/home/alex/Bionz-x-research-QEMU/loop/tools/venv/bin/python -I,
   capstone; av-cam /home/alex/Bionz-x-research-QEMU/artifacts/qemu-a6400/inputs-a/av-cam.bin, VA base 0x635C6000)
   the call site in X and confirm it is a real BL/BLX/indirect call whose return address equals the STACK word, and
   that the STACK words appear in deepest-to-shallowest order at increasing SP offsets in pal2/campig.log for the
   2569 ms stop. Flag any link that is not a call site.
2. In A, B, C and T, list every load between function entry and the call to the next link: is any of them an MMIO
   address (0xF0000000..0xFFFFFFFF literal) or a field also written elsewhere by an IRQ path? At most 40 lines each.
3. Find the writers of E's state byte (the store instructions that write that table, by literal/xref search) and say
   whether any is in an interrupt/ISR context or follows a device read. Name at most 3 writers with addresses.
4. grep the NTSC STACK lines for E (0x638b85f8..0x638b8700) and D return addresses.
Save to /home/alex/Bionz-x-research-QEMU/loop/scratch/L0150/rt_check.txt. Verdict upheld / refuted / upheld with
correction, at most 10 lines.
