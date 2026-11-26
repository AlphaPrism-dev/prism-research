# Stagnation stop 2026-11-25 (6 non-exempt closed leads without a score move)

Baseline unchanged all day after L0137: index 42 / 0x897F / 0 mismatches, 53 unmodelled, Q3 false (centre 0.0314).
Route family this shift: the Q3 frame gate (firmware live view on VPH).
1. L0142 device-model: P0.2 eye sensor idles high -> VPH byte-identical. Eye sensor is not the blocker.
2. L0142b boot-state-diff: VPH constant 60-240 s; it IS the stock "Running on NTSC." modal banner (b2705bc0).
3. L0143 static-xref: banner driven by TV-system Backup unit 0x010704FD (captured 0x01 = NTSC).
4. L0143b tool-build: TV_SYSTEM=pal (declared, per-run Backup copy; oracle admitted it with your one-time OK):
   banner gone, Q3 TRUE (centre 1.0, bars under the guest OSD), but the boot stalls at index 32 / 0x8A3C,
   bit 2 request 0x032E vs report 0x0326; PAL drives a sibling block 0xF30B0000.
5. L0144 runtime trace: block B gets block A's exact write/read-back sequence (CPU driver, red team).
6. L0145 device-model: block B read-back rows: PAL's 15 new pairs answered (66 -> 51), stall unchanged.
Not tried: why the module-2 report lacks 0x0008 under PAL (the bars stimulus satisfied that bit under NTSC,
F-0055: model Ydet sums tied to NTSC frame geometry/timing?); a declared rear-centre press under NTSC (option a).
Other routes: coverage needs captures (53 left, read-first/holdouts); speed needs perf or more CPUs; mttcg closed.
Directions for you to pick: (a) PAL step-32: trace the module-2 0x0008 producer under PAL vs NTSC (runtime diff);
(b) NTSC + declared press stimulus at ~100 s (ladder change); (c) camera captures for coverage (F-0131/F-0125 asks);
(d) install perf for a speed profile; (e) another area entirely.
