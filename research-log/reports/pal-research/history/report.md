# PAL-1: causal map from TV_SYSTEM=pal to the index-32 stall

Read-only research. No QEMU run. Sources read: `loop/findings/F-0140..F-0159*.md` (plus F-0002,
F-0044, F-0055, F-0120, F-0128b, F-0163 for the same signature), every PAL line in `loop/LESSONS.md`
and `loop/NOTICES.md`, the red-team files under `loop/scratch/L014*/` and `L015*/`, and
`loop/refuted.jsonl`. Graph was queried first; it did not contain PAL-specific nodes, so the map is built
from the named records.

Build/address note. Current build av-cam `dd8f8d0c` (sha256 `dd8f8d0cc74a...`). Every av-cam address below
(F-0140 onward: `0x63b*`/`0x63c*`/`0x63d*` code, `0x643*`/`0x644*` RAM, `0x6451*` data) is from that build.
QEMU builds differ (L0143b `sync-290fe3c`/`eb53cb7b`; L0145 `a2f8dd32`; L0147 `2cf383bc`, later rebuilt
`7a60dcfd`; L0159 `eb54ee51`) but all bind the same av-cam. The banner/TV-system addresses (`0x010704FD`,
`0x0204E9E2`, `0x01070000`) are Backup-image firmware, not av-cam. Older-build addresses: the Ydet/live-view
counter `0x643EE7DE` (F-0055) is the pre-`dd8f8d0c` address; its current address is `0x6440B0BA` (F-0157:9,
LESSONS 231).

## 0. The stimulus and the scored outcome

`TV_SYSTEM=pal` is a declared, oracle-admitted opt-in that rewrites one byte of the per-run `Backup.bin` copy:
unit `0x010704FD` `0x01 -> 0x00` plus the BK4 checksum (`0x0695AD3C -> 0x0695AD3B`). The captured
`Backup.bin` is not modified, no device model is changed, and it is not camera input.
PROVEN: F-0143b:4-5; `loop/scratch/L0143b/rt_check.txt` "Inputs"; `loop/NOTICES.md` 129-137.

The scored outcome, repeated 2/2 quiet: NTSC control `index 42 / step 0x897F / 0 mismatches / 53 unmodelled`
becomes PAL `index 32 / step 0x8A3C / 1 mismatch` where module 2 requests `0x032E` and reports `0x0326`;
PAL also drives a new page `0xF30B0004..1C` (`+0xF30A +0/+C`) and unmodelled rises 53 -> 66.
PROVEN: F-0143b:7-12; `loop/scratch/L0143b/rt_check.txt` "Sequencer"; registry R-0006.
`0x032E ^ 0x0326 = 0x0008`, i.e. the missing report bit is bit 3 (`0x0008`), as F-0143b:16 states.
PROVEN arithmetic from the two values.

## 1. Causal map

```
TV_SYSTEM=pal  (Backup unit 0x010704FD 01->00, declared)
  |
  | INFERRED (only the byte changed; the firmware reader->mode path was never instrumented)
  v
firmware PAL video mode: Sgc1 960x1500 then 619x2325 @ ~25.0 Hz; PAL CamPig mode
  |
  | PROVEN (PAL-only, deterministic without gdb)
  v
CamPig unit 1 registers both IRQ paths at 2536 ms, then the guest calls
CamPigInterruption23 stop slots (vtable 0x64517af4; +0x14 0x63cd4f30, +0x18 0x63cd4ef0)
at 2736 ms: clears u1 +0x50 bits 26/27, re-arms +0x10=4/8; nothing restarts it
  |
  | PROVEN (correlation), but NOT sufficient: suppressing case 0 keeps the IRQ alive
  | and still leaves report 0x326 (L0157)
  v
IRQ 36 stops after 5 frames (NTSC 24) while Sgc1 IRQ 35 keeps firing
  |
  | UNTESTED / UNSUPPORTED as the causal link
  v
module-2 report stays 0x326 (NTSC reaches 0x32E); request is 0x32E in both
  |
  | The oracle scores "1 mismatch at bit 0x0008" as the index-32 gate; whether
  | raising the report alone advances to 42 is UNTESTED (F-0055 shows index 32
  | can also be reached with bit 2 satisfied and slot 11 mismatched)
  v
sequencer holds at index 32 / step 0x8A3C instead of index 42 / 0x897F

Refuted side branches (not on the surviving chain):
  block B 0xF30B zero read-backs (R-0007, F-0145)
  fixed NTSC Iif VD / CAMPIG_FRAME_NS (R-0008, F-0149)
  a report writer or branch absent in PAL (F-0158)
  "0xF30B accesses are non-CPU/device" (L0144 rt, REFUTED)
  E's teardown "selector" byte (always 1 static; L0151 rt)
```

### Proven links
- N1. PAL flips Backup `0x010704FD` `01->00`; this is the only guest input changed. PROVEN: F-0143b:4-5;
  L0143b rt inputs.
- N2. Firmware carries both banners and the TV-system reader: `Running on NTSC.` at `0x0204E9E2`,
  `Running on PAL.` at `0x0204E9DF`, `MprCtrl::GetTvSystem` reads unit `0x010704FD`, table `{1,0}`.
  PROVEN static: F-0143:4-6; L0143 rt:1-3. A PAL boot then shows no banner and shows the bars under the
  guest OSD. PROVEN: F-0143b:8-12; L0143b rt "Images".
- N3. The scored PAL ending is `index 32 / 0x8A3C / bit 2 0x032E/0x0326 / 1 mismatch`, NTSC control
  `42 / 0x897F / 0`. PROVEN: F-0143b:7-12; L0143b rt sequencer (PAL 2/2, NTSC control).
- N4. PAL Sgc1 geometry is `960x1500` (boot) then `619x2325` (~25.0 Hz, 39.977 ms); NTSC is `840x1430`
  then `619x1940` (33.357 ms). PROVEN: F-0148:10-11 (guest-programmed `+0x220`); F-0147:6. The link from
  N1 to N4 is INFERRED (no instrumented read of the unit leading to the Sgc1 write).
- N5. PAL registers CamPig u1 (0xF3000000, IRQ 36) at 2536 ms and unregisters it at 2736 ms through the
  `CamPigInterruption23` stop slots: `+0x50` bits 26/27 cleared, `+0x10=4/8`, no later u1 write.
  PROVEN: F-0148:5-13; L0148 rt:51-81 (vtable 0x64517af4, stop code 0x63cd4ef0/0x63cd4f30,
  accessors 0x63cd4c00/06/5e/68). This is an unregister, the exact inverse of the 2536 ms registration.
- N6. PAL live-view chain loses CamPig IRQ 36 after 5 frames (80.0-91.1 s host) while Sgc1 IRQ 35 keeps
  firing (84 hits); downstream S4-S9 and the counter stop; the handler has no TV-system branch.
  PROVEN: F-0146:5-8; L0146 rt (all 11 stages recomputed).
- N7. The teardown caller chain is `F 0x6393c348 -> E 0x638b85f8 -> D 0x63902224` (command 0, case
  `0x639022c2`) `-> C 0x63764d78 -> B 0x63ccd94a -> A 0x63cce22e -> T 0x63765ef0 -> stop bodies`, with
  real BL/BLX call sites and no MMIO read on the path. PROVEN: F-0150:5; L0150 rt:1-5.
- N8. The command-0 gate flag is `0x6435A37D` (entry base `0x6435A378 + 5`). It is armed by `0x639039E8`
  in both systems; only PAL then loads 1, runs case `0x639022c2`, and clears it; NTSC never does.
  PROVEN: F-0153:3-10; L0153 rt:1-3.
- N9. Under NTSC the periodic E cycle's last hit is ~309 ms before the arm (E last t=2227/2294 ms, arm
  t=2536/2603 ms); under PAL E continues to the teardown (last t=2770 ms). The arm does not stop E; E's
  non-re-entry is upstream, and it happens before the arm. PROVEN observation: F-0155:6-14; L0155 rt:1-36.
- N10. The module-2 report halfword `0x6434CDDE` is written by one setter, store `0x63D49B00` (function
  0x63d49afc), reached from the only r0=2 call site `0x63935874`; the value is read through pointer
  `0x6436FD18` (written by PC `0x63DCFFDE`). Branch `0x6393585A` tests `0x6434FD1E` bit 2 and is clear in
  both systems; it is not the discriminator. PAL reports cap at `0x326` (or `0x323`), NTSC reaches `0x32E`
  at t=2861/2894/2928 ms. PROVEN: F-0158:7-15; L0158 rt:1-11; L0158/check.txt static + Step 5.
- N11. The request is `0x32E` in PAL too (drain `0x6434CDC4`, t=2764 ms); PAL reports `0x326`. So the
  mismatch is in the report value, not the request. PROVEN: L0158/check.txt Step 3/4; F-0158:14.
- N12. Counter `0x6440B0BA` (current; `0x643EE7DE` is the old-build address) increments only when the
  state is `0x32E`; the clear `0x63BD5E08` runs every pass unless state == `0x32E`, so at `0x326` it is
  zeroed. PAL `0x326` is therefore sufficient to hold the counter at 0. PROVEN: F-0157:9-11;
  L0157 rt:7-8.

### Refuted links
- R1. Block B `0xF30B0000` zero read-backs are the stall: answering all 15 PAL-only pairs leaves
  `index 32 / 0x8A3C / 0x032E vs 0x0326`. REFUTED: F-0145; registry R-0007.
- R2. The fixed NTSC Iif VD period (`CAMPIG_FRAME_NS`) triggers the 2736 ms teardown: deriving it from
  Sgc1 geometry leaves the stall. REFUTED: F-0149; registry R-0008.
- R3. `0xF30B` accesses are device/DMA, not CPU: REFUTED, they are the CPU driver's write/read-back on the
  sibling block; the traced boots never reached the camera path. REFUTED: L0144 rt:1-6 (F-0144 lead).
- R4. A report writer or branch is absent in PAL: both systems use the same setter, call site, branch and
  source pointer, and PAL does feed `0x326`. REFUTED: F-0158:7-15; L0158 rt:1,11.
- R5. E's teardown byte is a PAL/NTSC selector: it is static av-cam data, all 30 entries = 1, loaded in
  both. REFUTED: F-0151; L0151 rt:5.
- R6. `TV_SYSTEM=pal` reaches the baseline final state: Q3 true but index 32. REFUTED: registry R-0006.
- R7. The EVF eye sensor P0.2 is the Q3 blocker: byte-identical VPH. REFUTED: F-0142, registry R-0005
  (not PAL, but it is the Q3 step that led to the TV-system decision).

### Correlated but not proven causal
- C-a. CamPig teardown -> missing `0x32E`. Suppressing command-0 (clearing `0x6435A37D`) keeps the CamPig
  IRQ path live (827/840 edges over ~35 s) and still ends at `index 32`, report `0x326`.
  PROVEN observation: F-0157:6-7; L0157 rt:1-3. Because the probe skips all of case 0 (release/reconfigure
  chain, not only the `+0x50` write), the stop's necessity is UNTESTED: L0157 rt:5,14.
- C-b. E cycle non-re-entry -> command 0 not redelivered. The observation is proven (N9), but the cause of
  E's stop is not: a first-execution TB diff found no NTSC-only stop path (25 shared-code blocks, none on
  the E/F cycle), and such a diff is blind to the same code taking a different decision on different data.
  UNTESTED: F-0156:6; L0156 rt:2-3.
- C-c. Missing `0x0008` -> index 32. The oracle scores exactly this mismatch, but F-0055 shows NTSC with
  synthetic bars reaches index 32 with slot 2 satisfied (`0x032E/0x032E`) and slot 11 mismatched
  (`0x0C01/0x0C00`), so satisfying bit 2 alone is not obviously sufficient. UNTESTED as an intervention:
  F-0055:5-6,13.

### Untested links / open questions
- U1. The firmware mechanism from Backup `0x010704FD` to the PAL Sgc1 geometry and the 2736 ms teardown is
  not instrumented; it is INFERRED from "only that byte changed".
- U2. Who produces the `0x32E` value written to `0x6436FD18` under NTSC, and why PAL never receives it.
  The F-0158 follow-up (producer + consumer in ONE boot) was never run; no single PAL run logs a `0x326`
  source write and the matching report (L0158 rt:8).
- U3. Whether the CamPig stop is necessary for the stall (only insufficiency was tested).
- U4. Why E's cycle stops before the arm under NTSC; the wake source of F/E is unidentified (F-0155/F-0156).
- U5. Whether the missing report bit itself, rather than a shared upstream data value, holds the sequencer.
- U6. Whether PAL's deterministic `index 32` is the same barrier/race that NTSC reaches without PAL (see
  section 2).
- U7. The writer of the `CamPigInterruption23` state-table entry remained unlocated (L0150 rt:5), though
  that byte turned out to be always 1 (L0151 rt:5), so it may be moot.

## 2. The key contradiction: the same stall occurs without PAL

The exact `index 32 / step 0x8A3C / bit 2 request 0x032E report 0x0326` ending is recorded in non-PAL runs:

- F-0002:8-9,23-24 - one `icount-auto` run reached index 32 with exactly that bit-2 pair; 1x index 32,
  1x index 26, 2x `liro-kliro_66` crash over 4 runs (a perturbed, host-tied profile).
- F-0044:12-13 - the L0044 probe run advanced 26 -> 28 -> 32 and stabilised at request `0x032E` /
  report `0x0326`, step `0x8A3C` (a declared `cond. PROBE`, no PAL).
- F-0120:13-16 - one NTSC L0120 promote run ended `index 32 / 0x8A3C / bit 2 0x032E vs 0x0326` (plus bit 3
  `0x0481/0`), the only such ending in 44 readable oracle runs; it began at load1 ~2.0 after the unit suite.
- F-0128b:9 - another NTSC promote attempt had one recheck run at `index 32 / 0x8A3C / 0x032E vs 0x0326`.
- F-0055:5-6 - NTSC + declared synthetic bars reaches `index 32 / 0x8A3C` with slot 2 satisfied
  (`0x032E/0x032E`) and slot 11 `0x0C01/0x0C00` mismatched: the index-32 barrier is reachable even when
  bit 2 is not the failing bit.

Against this, F-0143b:7-12 and L0143b rt show PAL landing there 2/2 deterministically. Contradiction to
name: "PAL stalls at index 32" as a PAL-specific effect (F-0143b; NOTICES 120-124) versus records where the
same barrier/signature occurs with no PAL setting (F-0002, F-0044, F-0120, F-0128b, F-0055). The records do
not settle whether PAL merely makes a pre-existing step-32 barrier deterministic or opens a distinct path.
F-0120's own load probe is a caution: 2/2 baseline runs under two CPU hogs still reached index 42, so plain
host load is not a sufficient explanation; the NTSC off-states were rare (1/44, 1/8) and load-correlated.

## 3. Contradictions between records (both named)

| # | Claim A | Claim B / correction | Status |
|---|---------|----------------------|--------|
| 1 | F-0152:8-11: the PAL/NTSC teardown difference is a timing race perturbed by gdb; the unprobed asymmetry was not trusted | L0152 rt:5-6: unprobed teardown is deterministic, PAL 3/3 vs NTSC 0/4; gdb perturbs it; L0147/pal & pal2 are NTSC | A's causal wording refuted; deterministic asymmetry stands |
| 2 | F-0144:3-6: `0xF30B` accesses are non-CPU (device/DMA) | L0144 rt:1-6: REFUTED; it is the CPU driver's write/read-back; trace was a coverage gap | B wins |
| 3 | F-0143:5-7: writing `0x00` suppresses the banner | L0143 rt:2,5: a `Running on PAL.` banner exists; `0x00` could swap, not remove | Resolved by L0143b boot: no banner, bars (F-0143b:11-12) |
| 4 | F-0157:1,12: "the CamPig stop is not the cause" | L0157 rt:1,5,14: overstates; the probe clears all of case 0 and removes the only counter increment | Insufficiency proven, necessity open |
| 5 | F-0158:11-12: NTSC report counts = PAL plus `0x32E x3` | L0158 rt:3: false; it omits `0x302 x81` and the counts differ | B wins |
| 6 | F-0155:6-9: 47/48 gate loads before the first arm | L0155 rt:16-17: 45/46 pre-arm; the other 2 are post-arm and read 1 | B wins (numbers only) |
| 7 | F-0151:1-5: E's byte is a teardown "selector" | L0151 rt:5: all 30 entries are 1; it is an always-true enable flag | B wins (label only) |
| 8 | F-0153:8-10: the clear at `0x639028F0` gates the teardown | L0153 rt:4: the clear follows the case body; absence in NTSC is a symptom | B wins |
| 9 | F-0150:5: NTSC never runs F/E/D | L0150 rt:6: the write-only trace proves no NTSC stop write, not that F/E/D never ran | Qualified |
| 10 | F-0143b / NOTICES 120-124: PAL stalls at index 32 (PAL-specific) | F-0002, F-0044, F-0120, F-0128b, F-0055: same signature without PAL | Unresolved; section 2 |
| 11 | F-0146:6-7: counter reaches 6, state advances | L0146 rt:9: the 1..6 sequence is from the third `ntsc_focus` run, not primary NTSC | Caveat, not refutation |

## 4. Conclusions that rest on perturbed or mislabelled runs

- Mislabelled: `loop/scratch/L0147/pal` and `L0147/pal2` carry the NTSC `Backup.bin` (`13345a90`), not PAL
  (`8f22e5e7`), despite the directory names. PROVEN: L0152 rt:6; LESSONS 226; NOTICES 69. Any PAL/NTSC
  comparison that treated them as PAL is invalid. F-0152's early tabulation did; F-0147's final numbers
  use `pal3` and were re-verified, so F-0147's published counts stand.
- Perturbed by gdb: the L0152 breakpoint runs (15 breakpoints never reach the teardown; the reduced set
  perturbs it; one `ntscGate2` "NTSC teardown" did not reproduce in 4 repeats) cannot settle ordering or
  reached/not-reached. PROVEN: F-0152; L0153 rt:4; L0152 rt.
- Coverage gap, not evidence: the L0144 traced boots (`palB`, `pal2`, `pal3`) never applied
  `entry-force-probe` and never brought up the camera (ch51/ch53 = 0), so their zero `0xF30B` events are
  absence of the path, not absence of CPU access. PROVEN: L0144 rt:3.
- Declared PROBE that over-reaches: L0157's `nostop.c` writes guest byte `0x6435A37D`, skipping all of
  case 0; it is never mergeable, not oracle-scored, and its "stop not cause" reading is unsupported.
  PROVEN: F-0157:4; L0157 rt:5.
- Evidence provenance gone: `loop/builds/L0147` was rebuilt by L0148 during the L0147 red team; the check
  binary sha `35528f...` no longer exists on disk (now `7a60dcfd...`), though both revisions were
  logging-only. PROVEN: F-0147:12; L0147 rt.
- Perturbed profiles: F-0002's `icount-auto` (host-tied time, 1/4 reached index 32, 2/4 crash) and F-0141's
  time-dilation/mttcg are not the certified baseline; they show the same barrier but cannot be used as
  baseline evidence. PROVEN: F-0002:8-9,23-24; F-0141.
- Declared synthetic stimulus: F-0055's `LIVEVIEW_SOURCE=bars` + `GATE_FORCE_PROBE=1` is a synthetic
  live-view source (declared), and it is not oracle-scorable. PROVEN: F-0055:5,9-10.
- Load-perturbed but genuine NTSC: F-0120's off-state run (load1 ~2.0, after the unit suite) and F-0128b's
  promote attempt 1 are real NTSC runs; they are timing-perturbed, not PAL, and must not be cited as PAL
  evidence. PROVEN: F-0120:13-16; F-0128b:9.
- One contended run: F-0149's PAL rerun had one contended run; it only affects speed, not the state.
  PROVEN: F-0149:6.

## 5. What this leaves as the best-supported statement

PROVEN: `TV_SYSTEM=pal` (one Backup byte) deterministically changes the guest video path, produces a
PAL-only CamPig teardown at 2736 ms, and ends at `index 32 / 0x8A3C` with module 2 reporting `0x326` while
requesting `0x32E`. PROVEN: the report setter, branch and call site are identical in both systems; the
difference is the value supplied through `0x6436FD18`. NOT PROVEN: that the CamPig stop causes the missing
value (suppressing case 0 did not restore it), and that the missing value is the only thing holding the
sequencer (index 32 is also reachable with bit 2 satisfied). The producer of the `0x32E` value is the
single most important unmeasured node.

## 6. Ranked next experiments (one executable check each)

1. Find the `0x32E` producer in one boot (highest value; F-0158's unwritten follow-up).
   Check: one TCG-plugin boot per system logging writes to `0x6436FD18` (PC `0x63DCFFDE`) together with the
   loader's `[r0]` at `0x63DCFFDE` and the report store `0x63D49B00`, PAL vs NTSC, in the SAME run; require
   a PAL run where a source write of `0x32E` and the report are both logged.
   Refuted if: PAL writes `0x32E` to `0x6436FD18` and the report still stores `0x326` (the loss is
   downstream of the producer, not in the input value).

2. Test the CamPig stop's necessity with a selective intervention (not the whole case 0).
   Check: one declared PROBE that suppresses only the `+0x50` CamPig stop writes in `CamPigInterruption23`
   (leave the rest of case 0 running), then score/replay to 150 s; read index/step/report.
   Refuted if: index stays 32 with report `0x326` while the rest of case 0 ran (stop is not necessary);
   if it advances toward 42, the stop is on the causal path.

3. Settle PAL-specific vs shared step-32 barrier (section 2).
   Check: 8 oracle-equivalent NTSC default runs started at the load that produced F-0120's off-state
   (load1 ~2.0 immediately after a unit suite), and count runs ending `index 32 / 0x8A3C / 0x032E/0x0326`.
   Refuted if: 0/8 reach that exact ending (a rare generic race is not the explanation; PAL is required).

4. Test whether the missing report bit alone holds the sequencer (C-c).
   Check: one declared intervention that forces only the module-2 report store to `0x032E` in PAL after the
   normal upstream value is written, then score; compare index/step/mismatch list with F-0055's slot-11 case.
   Refuted if: index stays 32 (bit 2 alone is not the gate; the sequencer waits on another module,
   consistent with F-0055 slot 11).

5. Find what stops/re-enters the periodic E cycle before the arm (U4).
   Check: one TCG-plugin NTSC boot logging every F/E/D execution plus the interrupt/timer event between
   t=2227 and t=2536 ms; name the event that does not start the next E burst.
   Refuted if: the next E burst does start and is skipped only by an already-logged branch inside E/F
   (then E non-reentry is downstream, not the divergence).

## Evidence index (paths)

- Findings: `loop/findings/F-0002.md`, `F-0044.md`, `F-0055.md`, `F-0120.md`, `F-0128b.md`,
  `F-0140..F-0159*.md`, `F-0163.md`.
- Registry: `loop/refuted.jsonl` (R-0005, R-0006, R-0007, R-0008 relevant).
- Red teams: `loop/scratch/L0141/rt_check.txt`, `L0142*`, `L0143/rt_check.txt`, `L0143b/rt_check.txt`,
  `L0144/rt_check.txt`, `L0146/rt_check.txt`, `L0147/rt_check.txt`, `L0148/rt_check.txt`,
  `L0150/rt_check.txt`, `L0151/rt_check.txt`, `L0152/rt_check.txt`, `L0153/rt_check.txt`,
  `L0155/rt_check.txt`, `L0156/rt_check.txt`, `L0157/rt_check.txt`, `L0158/rt_check.txt`,
  `L0159/rt_check.txt`.
- Loop notes: `loop/LESSONS.md` lines 202-233, 245-246; `loop/NOTICES.md` lines 55-100, 108-160;
  `loop/STAGNATION-2026-11-25.md`.
