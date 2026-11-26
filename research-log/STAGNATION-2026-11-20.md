# Stagnation stop 2026-11-20 (last 6 closed leads unmoved: L0056, L0057, L0058, L0059, L0060, L0061)

Routes tried since the 2026-11-19 bars recertification: static gate reads (L0056), live-view runtime (L0057), static entry-code census (L0058), runtime order trace (L0059), runtime entry-force (L0060), speed profiles (L0061).
Root cause: camera-control state S (0x6431B594) ends at 19 because 0x6386CDBC is entered with r0=6 (poll task 0x6394ED7C) before the r0=1 entry; forcing the first entry to 1 with the gate probe off reaches index 42, a wait step (0x897F).
No score move in any of the six: L0060 is a debugger stimulus (not oracle-scorable); L0061 was inadmissible (mttcg and icount-auto both break the boot before the sequencer object appears).
Blocking facts: the queue order on handle 0x6431B628 is decided before the loop can observe it; the only named near-blocker device is PA 0xF6000000 (unmodelled, stub returns 0), whose real reply bytes need a hardware capture the offline loop cannot make.
The prepared L0064 (runtime message sequence) and L0065 (static senders) re-plan the same two families already run twice (L0059/L0060, L0062/L0063); the skill forbids a third re-plan without new evidence.
Options for the human:
A. Capture PA 0xF6000000 (len 0x11) on a real ILCE-6400 with and without a lens, then build the real device model (human only).
B. Ladder: allow the entry-force (6 -> 1 at the first 0x6386CDBC, S = 240) as a declared stimulus, move the frontier to index 42 and attack the 0x897F wait mask.
C. Name the device event (IRQ, MMIO completion or latency) that should order the two entries; authorize one new runtime lead only around that named register or timing.
D. Coverage only: model 0xF6000000 or the poll-message producer for real; this still needs A for honest values.
Not done at this stop: no upstream sync, no leads, no red teams, no oracle runs; L0062 and L0063 remain worker-done with their red teams unrun.
NOTICES (2026-11-20) still says "stop before running any leads"; that hold and this stagnation stop stand until the human picks a direction and lifts them.
Question: which option (A, B, C or D), and should the 2026-11-20 hold be lifted?
