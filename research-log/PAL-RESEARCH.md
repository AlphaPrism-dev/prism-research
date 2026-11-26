# PAL-4: synthesis and cross-check of PAL-1/PAL-2/PAL-3

Read-only. No QEMU run. Inputs: `loop/scratch/pal-research/{history,producer,model}/report.md`.
Image re-checked: `artifacts/qemu-a6400/inputs-a/av-cam.bin`, sha256 `dd8f8d0cc74a…4740209`, VA base
`0x635C6000`. Disassembler: `loop/tools/venv/bin/python -I loop/scratch/L0150/disasm2.py <VA> <decimal bytes>`
(capstone, Thumb). Raw output: `loop/scratch/pal-research/synthesis/evidence/{gate_chain,overlay_grep}.txt`.

## 1. Independent re-checks

### 1a. Non-PAL index-32 endings (claim: same 0x032E/0x0326 ending without TV_SYSTEM=pal)

| Finding | Build / options | What actually ended there | Verdict |
|---|---|---|---|
| F-0002 | L0001, no code change; `icount-auto` profile run 1 `loop/runs/L0001-icount-auto/20261118T083348Z` | index 32 / step 0x8A3C / bit 2 request 0x032E, report 0x0326, t=98.3 s; profile inadmissible (host-tied); 1/4 runs, 2/4 liro crash | **CONFIRMED** (exact; perturbed profile) |
| F-0044 | `loop/builds/L0038`; declared `cond. PROBE record2=1` one-shot writes `0x6431A856=1`, `0x64319046=1` at index 26 | 26→28→32; report 0x0320→0x0323→0x0326; stable index 32 / 0x8A3C, request 0x032E / report 0x0326 to t=152 s | **CONFIRMED** (exact; declared probe) |
| F-0120 | `loop/builds/L0120` (qemu-system-arm sha256 `ca2883c3…`); oracle run `20261124T230704Z`, load1 ~2.0 after unit suite | index 32 / 0x8A3C, bit 2 0x032E/0x0326 **and bit 3 0x0481/0x0000**; 1 of 44 readable runs; index 28 at 47 s, 32 from 62 s | **CONFIRMED** (exact + extra bit 3; host-load perturbed) |
| F-0128b | `loop/builds/L0128b` (sha256 `36398da4…`); promote attempt-1 recheck, marked contended | index 32 / 0x8A3C, bit 2 0x032E/0x0326 | **CONFIRMED** (exact; contended) |
| F-0055 | `loop/builds/L0054` (baseline binary `a70a65f5…`), main `a1f09eb`; env `GATE_FORCE_PROBE=1` + `LIVEVIEW_SOURCE=bars` (declared synthetic) | 2/2 index 32 / 0x8A3C with slot 2 **satisfied (0x032E/0x032E)**, slot 11 0x0C01/0x0C00. The 0x032E/0x0326 pair is in the `GATE_FORCE_PROBE=1` **controls** (with slot 11), NOTICES 662-667 | **WRONG as stated** for the bars result: it is the index-32 barrier without PAL, not the same bit-2 mismatch. (Controls do show 0x032E/0x0326 + slot 11.) |

Qualification: none of the four exact non-PAL endings is a clean default oracle run (icount-auto / declared
probe / load-perturbed 1-of-44 / contended). The clean controls were 43/43 and 6/6 at index 42 (F-0120).
So "the same ending occurs without PAL" is observationally true only under perturbed/declared conditions;
"PAL is required" is not disproved, and "PAL causes it" is not proved.

### 1b. Gate chain from the image bytes (claim: M[0xBC8] -> 0x63BD5806 -> M[0xE42] > 6 -> ce -> reset unless sl==0x32E)

Command: `loop/tools/venv/bin/python -I loop/scratch/L0150/disasm2.py 0x63BD5754 320` (also 0x63BD5AD8/0x63BD5DE0,
0x63BC2700, 0x63BC2A90, 0x63BC31D0; full listing in `evidence/gate_chain.txt`).

- **CONFIRMED** `0x63BD5772 cmp r8,#0x32E` (r8=`[r6]`=M[0]); if not equal, `0x63BD57DE movs r3,#0`.
- **CONFIRMED** flag rule: `0x63BD577A/5784 ldrb r3,[r5,#0x2C6]/[#0x2C7]` (r3 = M[0x2C6]?M[0x2C7]:0);
  `0x63BD577E ldrh r2,[r6,#0xE42]`; `0x63BD5788 cmp r2,#6`; `0x63BD578C cbz r3` sets r3=1 (a==0 case).
- **CONFIRMED** force global: `0x63BD57E0..F4`, G+0x52: 1→0, 2→1.
- **CONFIRMED** store: `0x63BD5806 strb.w r3,[r6,#0xBC8]` writes M[0xBC8].
- **CONFIRMED** consumer: `0x63BC2720 ldrb r3,[r5,#0xBC8]` → `0x63BC2724 strb r3,[r4,#0x4F]` (input[0x4F]);
  case `0x32E` at `0x63BC31EC ldrb r3,[r4,#0x4F]; cmp #0; beq default; movw 0x32E; strh [r5]`.
  Case `0x326` at `0x63BC2AAE ldrb r3,[r4,#7]; cmp #1`; `input[7]<-M[0x41]` at `0x63BC261A/261E`.
- **CONFIRMED** counter increment: `0x63BD5B26 ldrb r3,[sp,#0xCE]; 0x63BD5B2C cbz` skips; else
  `0x63BD5B2E..32 ldrh/adds/strh [r7]`. `r7` = caller `[sp+4]` = `r5+0xE42` (`0x63B9C65C..62`), i.e. the
  measured `0x6440B0BA`.
- **CONFIRMED** reset: `0x63BD5DFE movw r3,#0x32E; 0x63BD5E02 cmp sl,r3; 0x63BD5E04 beq` skip; else
  `0x63BD5E08 strh 0,[r7]`. (A second `*[r5]=0` at `0x63BD5E16..18` if sl != a global; not the counter.)
- **WRONG (producer report)**: "M[0xBC8] is 0 unless force or the frame counter crosses 6." The `bls` path at
  `0x63BD578A→578E` sets r2=0 but does **not** clear r3, so when M[0x2C6]!=0 and M[0x2C7]!=0 the stored
  M[0xBC8]=1 even with counter ≤ 6. Counter > 6 is sufficient (when a==0), not necessary.
- NOT re-derived: identity M = `0x6440B0BA-0xE42 = 0x6440A278` (producer labels it INFERRED; not disproved).

Overall **(b): CONFIRMED with the one correction above.**

### 1c. Board model has no TV-system branch; NTSC-like periods

- **CONFIRMED**: `grep -rniE "\bntsc\b|\bpal\b|tv_system|tv system" qemu-a6400/qemu-overlay` → exit 1,
  zero matches. Only comments mention `Backup` IDs (touch.c:8-10, sony_a6400.c:85-97); no Backup read path.
- **CONFIRMED periods**: `CAMPIG_FRAME_NS 33366667` (cxd90045_cam.c:207; used :320,:548); `V_US 33367`
  (cxd90014_vph.c:114; used :137,:485); `NANOSECONDS_PER_SECOND/60` (:213,:483); `FRAME_US 33367`
  (cxd90014_evsel.c:63; live only when `!ext_vd`, :184,:282); `ev_counter` = virtual ns/1000, 1 MHz (:93-96).
  Board wires `ext-vd=true` and `late-us2=250` (sony_a6400.c:5113,5116). SYSV `+0x3C` is stored and never read
  (vph.c:456-460; comment vph.c:24).
- **WRONG/incomplete (model report summary)**: "the only hard-coded NTSC-like cadences … are [SYSV V, 60 Hz
  vsync, 1 MHz evsel]" omits its own item 1 `CAMPIG_FRAME_NS 33366667` (and the dead `FRAME_US`). The
  no-TV-branch claim stands; the enumeration does not.
- **UNVERIFIABLE** here: the PAL value written to SYSV `+0x3C` (model report correctly says no repo trace).

## 2. Contradictions between the three reports

1. **Is the barrier PAL-specific?** history §2 says the same ending occurs without PAL (and lists F-0002/0044/
   0120/0128b/0055); producer §1 and model §0 treat the PAL/NTSC split as the object. history is the cautious
   one; the four exact non-PAL cases are all perturbed (see 1a).
2. **Which layer causes it?** producer: `M[0xBC8]`/counter/event data (sl, ce); model: fixed model cadences
   (SYSV V, /60 vsync, 1 MHz evsel); history: CamPig teardown / missing 0x32E producer. Three different
   top experiments; none reconciles the others.
3. **`M[0xBC8]` rule:** producer "0 unless force or counter>6" vs the bytes (1b): M[0x2C6]&M[0x2C7] can set it
   with counter ≤ 6. producer is WRONG.
4. **PAL terminal value:** producer "PAL reaches 0x326 but never 0x32E" vs history N10 "0x326 (or 0x323)" and
   F-0158 red team "PAL never writes 0x032E holds only inside the logged windows / depends on timing".
   producer overstates.
5. **Counter peak:** producer "PAL max 1" vs history "0x32E only increments; PAL held at 0". Not a hard
   contradiction (peak vs steady state) but the reports should say "PAL transiently 1, steady 0".
6. **IRQ 36 TV-dependence:** model §4 says IRQ 36/37 are guest-armed and TV-independent; history N6 says PAL
   loses IRQ 36 after 5 frames at the 2736 ms teardown. Compatible only if the loss is guest-driven; history's
   wording reads as a timing/model effect.
7. **25 Hz vs 29.97 Hz:** history N4 gives PAL Sgc1 25.0 Hz; model item 2 notes SYSV/engine stays 29.97 Hz
   because `+0x3C` is ignored → a 6.6 ms/frame beat. history omits this; not a contradiction, a missing
   distinction that matters for a model-side cause.
8. **Model cadence enumeration** omits `CAMPIG_FRAME_NS` (model's own item 1) — internal conflict, see 1c.

## 3. Ranked plan (cheapest/most decisive first; ≤4 experiments)

**E1 — Which gate fails in PAL: `sl` or `[sp+0xCE]`?** (2 QEMU runs)
- Hypothesis: PAL's counter never accumulates because `sl != 0x32E` or `[sp+0xCE]==0` on the passes before
  NTSC's first 0x32E (t=2861 ms); the M[0x2C6..C8]/G+0x52 path stays 0.
- Check: one read-only TCG plugin (existing probes `loop/scratch/L0158/rep.c` / `rep_src.c`; model after
  `loop/scratch/L0155/pchit.c`) hooks `0x63BD5AD8` entry and `0x63BD5806`, logging per pass: `sl`
  (`[*(u32*)r4+2]`, 0x63B9C666 / cmp 0x63BD5E02), `[sp+0xCE]` at 0x63BD5B26, counter `0x6440B0BA`,
  M[0] `0x6440A278`, M[0x2C6]/M[0x2C7]/M[0x2C8], G+0x52 (0x63BD57E4), stored M[0xBC8]; 1 PAL run
  (Backup sha `8f22e5e7`) + 1 NTSC run (`13345a90`), build `loop/builds/L0147` (av-cam dd8f8d0c).
- Expected: PAL `sl!=0x32E` or `ce==0` and M[0xBC8]=0 before the stall; NTSC `sl==0x32E`, `ce!=0`,
  counter 1..6, M[0xBC8]=1.
- Refuted: same `sl`/`ce` pattern in both systems → the discriminator is the flags/force (covered by the
  same log) or downstream; not the counter.
- TCG plugin non-perturbing? **For event order, yes** (L0155: exec+mem, NO_REGS, no gdb). **But L0158 shows
  PAL's terminal report shifts (0x326/0x323) under plugin overhead**, so compare the per-pass pattern, not
  the final index.

**E2 — One-boot producer+consumer of the report value.** (2 runs)
- Hypothesis: NTSC writes 0x32E to `0x6436FD18` via `0x63DCFFDE` and the report stores it (`0x63D49B00`);
  PAL never sources 0x32E before its 0x326, so the loss is upstream of the writer.
- Check: one plugin logging `ldrh [r0]`/`strh [r2]` at `0x63DCFFDC/0x63DCFFDE` (src/dst `0x6436FD18`), the
  event payload at `0x63B9C666`, and the report store `0x63D49B00` (dst `0x6434CDDE`), PAL vs NTSC.
- Expected: NTSC 0x32E source then 0x32E report at t=2861 ms; PAL no 0x32E source before 0x326.
- Refuted: PAL sources 0x32E and the report still stores 0x326 (loss is downstream), or NTSC also never
  sources 0x32E (another writer).

**E3 — Model cadence: what does PAL program into SYSV/evsel?** (2 runs, diagnostic build)
- Hypothesis: PAL writes a 50 Hz SYSV period to `+0x3C` (or a different `+0xE8` evsel clock) that the model
  ignores, producing the 6.6 ms beat.
- Check: temporary `qemu_log` in `sysv_write` (cxd90014_vph.c:456) for `+0x3C/+0x98/+0x28`; in evsel writes
  for `+0xE8/+0xE4/+0xEC`; count IRQ 98/83/84/35/36/101/102 entries in t=1.5-3.0 s. 1 PAL + 1 NTSC boot.
- Not R-0008: that refuted `CAMPIG_FRAME_NS`/Iif VD derived from Sgc1 geometry, not SYSV `+0x3C`/evsel.
- Expected: PAL writes a different `+0x3C` (e.g. 50 Hz); model read-back/engine unchanged.
- Refuted: PAL and NTSC write the same `+0x3C` and the same `+0xE8` (model cadence is not the discriminator).

**E4 — PAL-specific or shared barrier?** (8 runs; most expensive)
- Hypothesis: the exact index 32 / 0x8A3C / 0x032E-0x0326 ending is a rare host-load-tied race, not PAL.
- Check: reproduce F-0120's condition (start at load1 ~2.0 immediately after a unit suite) with the current
  baseline build, 8 NTSC default oracle runs (no TV_SYSTEM); count exact endings.
- Expected: 0-1/8 (matches F-0120 1/44 and F-0128b 1/8; clean baseline was 43/43 at index 42).
- Refuted: ≥2/8 reach it (generic barrier, PAL only makes it deterministic) or a clean run reaches it
  (not load-tied).

Runs: 2+2+2+8 = 14. E1's log also covers the corrected M[0xBC8] flag path, so no separate flag experiment.

## 4. What remains best-supported

`TV_SYSTEM=pal` (one Backup byte) deterministically changes the guest video path (CamPig teardown 2736 ms)
and ends at index 32 / 0x8A3C with the module-2 report stuck at 0x326/0x323 against request 0x32E; the
writer, branch and pointer are identical in both systems, so the loss is in the input value. Not proved:
that PAL is necessary (perturbed non-PAL counterexamples), that the CamPig stop is necessary (only
insufficiency tested), or that the missing bit alone holds the sequencer (F-0055 slot 11). The static gate
is `M[0xBC8]`; its inputs (`sl`, `[sp+0xCE]`, M[0x2C6..C8], G+0x52) are the unmeasured fork.
