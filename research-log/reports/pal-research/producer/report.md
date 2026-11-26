# PAL-2 — static backward trace of the value behind report 0x0326 / request 0x032E

Status: read-only static research. No QEMU run. Builds are named on every address.

## 0. Builds / inputs

- PROVEN input image: `artifacts/qemu-a6400/inputs-a/av-cam.bin`, sha256 prefix `dd8f8d0cc74ad4b7`
  (full `dd8f8d0cc74ad4b70100e5728cf8b159b5155e7fb50eaf1147b99c9054740209`, same as L0158), loaded at
  VA base `0x635C6000`. Every address below is this build unless prefixed "E0561/old build".
- Disassembler: `loop/tools/venv/bin/python -I loop/scratch/L0150/disasm2.py <VA> <bytecount>` (capstone 5.0.6,
  Thumb, skipdata). Listings saved under `loop/scratch/pal-research/producer/`.
- E0561 (`docs/evidence/0561-...md`) is a *different* build (ORIL `90d515cf...`, QEMU `2720703c...`). Its
  addresses do NOT match this image; only its semantics are reused, and they are labelled as such.
- Terminology: F-0158 calls this "module-2"; E0561 calls the same sequencer slot index 2 "module 3" (1-based).
  Both mean sequencer mask bit 2. The report halfword is `0x6434CDDE`.

## 1. Proven chain, from the report writer backwards (current build dd8f8d0c)

| # | site (current build) | what it does | label |
|---|---|---|---|
| 1 | `0x63D49B00` | `strh r2,[r1,#0x32]` with `r1 = r0 + 2*r1` and `r0 = 0x6434CDA8` sets report halfword `0x6434CDDE`; the only nonzero writer (init `strh 0` at `0x63D49ADC`) [F-0158, red-team] | PROVEN |
| 2 | `0x63935874` in `0x63934E58` | only `r0=2` call of wrapper `0x638F7198`; passes `r1 = *(u16*)0x6436FD18`, reached via `0x6393585A tst r3,#4` + clear path (bit 2 of `0x6434FD1E`), literal `0x63935BD4 = 0x643691FC`, `[+0xC]` | PROVEN |
| 3 | `0x63DCFFDE` in leaf `0x63DCFFBC` | `ldrh r3,[r0]` (`0x63DCFFDC`); `strh r3,[r2]` (`0x63DCFFDE`) copies source halfword `src[0]` to the shared status pointer `r2` (`0x6436FD18`) and also `src[0]` to `[r1,#6]` | PROVEN |
| 4 | `0x63B9CCE0` in `0x63B9CC58` | calls `0x63DCFFBC` with `r0 = sp+0xD8` (snapshot), `r1 = r5` (manager), `r2 = sl` = this function's own 2nd arg (the shared status pointer); `sl` set at `0x63B9CC60 mov sl,r1` | PROVEN |
| 5 | `0x63B9CCD6` / `0x63B9CCCC` | snapshot `sp+0xD8` is built by `0x63BC2900(r0=sp+0x1C, r1=sp+0xD8, r2=r5)`; the input struct `sp+0x1C` is filled by `0x63BC25D8(r0=r5, ..., stack arg [sp+0x10]=sp+0x1C)` (push 9 regs: callee `[sp+0x34]` = caller `[sp+0x10]`, `[sp+0x38]` = caller `[sp+0x14]`) | PROVEN |
| 6 | `0x63BC25D8` | copies manager fields into the input struct: `input[0]=M[0]` (`0x63BC25E2 ldrh r2,[r0]` -> `0x63BC25F4 strh r2,[r4]`), `input[7]=M[0x41]` (`0x63BC261A`/`0x63BC261E`), `input[0x4F]=M[0xBC8]` (`0x63BC2720 ldrb r3,[r5,#0xbc8]` -> `0x63BC2724 strb r3,[r4,#0x4f]`) | PROVEN |
| 7 | `0x63BC2936` in `0x63BC2900` | transition by TBH on `input[0]-0x301` (143 cases; `input[0]` = `M[0]`; that `M[0]` is the requested/next state is INFERRED from E0561's old-build semantics, not proven here). Case `0x326` = `0x63BC2AAE`: `ldrb r3,[r4,#7]; cmp #1; bne default`, then `movw #0x326; strh [r5]`. Case `0x32E` = `0x63BC31EC`: `ldrb r3,[r4,#0x4f]; cbz default`, then `movw #0x32e; strh [r5]` | PROVEN |
| 8 | `0x63BD5806` in `0x63BD5754` | writes `M[0xBC8]` (`strb r3,[r6,#0xbc8]`); flag rule: if `[r6]==0x32E` (`0x63BD576C`), `a = M[0x2C6] ? M[0x2C7] : 0`; if counter `[r6+0xE42] > 6` (`0x63BD5788 cmp #6`) and `a==0` then `a=1`; force global `G+0x52` overrides (1->0, 2->1) at `0x63BD57E0..0x63BD57F4`. So `M[0xBC8]` is 0 unless force or the frame counter crosses 6 | PROVEN |
| 9 | `0x63BD5AD8` (called `0x63B9C670`) | owns counter `M[0xE42]`: increments `[r7]` (`0x63BD5B2E..32`) only if byte `[sp+0xCE]!=0`; at `0x63BD5DFE..E08` zeroes `[r7]` unless stack arg `sl == 0x32E` (`cmp sl,#0x32e` at `0x63BD5E02`, `strh 0,[r7]` at `0x63BD5E08`). `r7` = caller `[sp+4]` = `r5+0xE42` (`0x63B9C65C..62`), the measured counter `0x6440B0BA` [F-0158] | PROVEN |
| 10 | `0x63B9C666` in `0x63B9C5CA` | `sl` = `*(u16*)(*(u32*)r4 + 2)`: the event object's payload halfword. `0x63B9C5CA` has **0** static BL/BLX callers (indirect dispatch) | PROVEN (instruction) / producer unknown |

Derived address (INFERRED by arithmetic, consistent layout): `M = 0x6440B0BA - 0xE42 = 0x6440A278`, so
`M[0xBC8] = 0x6440AE40`, `M[0] = 0x6440A278`, `M[0x41] = 0x6440A2B9`, `M[0xE42] = 0x6440B0BA`. F-0158
measured `0x6440B0BA` directly; the base identity follows from `r7 = r5+0xE42` in step 9.

Result: report `0x32E` is stored iff the switch index `M[0]` is `0x32E` (INFERRED as the requested state) **and** `M[0xBC8]!=0`. Report `0x326`
is stored iff `M[0]` is `0x326` and `M[0x41]==1`. PAL reaches `0x326` but never `0x32E`; NTSC reaches `0x32E`
(F-0158). So the discriminator is not the writer, branch, pointer or switch (all identical) — it is `M[0xBC8]`
and its upstream counter/flag.

## 2. Inputs to the choosing value, and whether PAL/NTSC can differ

| input | where | PAL vs NTSC | label |
|---|---|---|---|
| report emitter + status bit 2 (`0x6434FD1E`) | `0x63935856..74` | cannot differ: same function, same path, bit 2 = 0 in both logged runs [F-0158/red-team] | PROVEN (logged window) |
| source pointer `0x6436FD18` | fixed literal `0x643691FC+0xC` | address cannot differ; the *value* can | PROVEN |
| switch index `M[0]` (requested state, INFERRED) | `0x63BC25E2/0x63BC2936` | both reach `0x32E` (sequencer request `0x6434CDC4` = `0x32E` in both, t=2764 PAL) [F-0158] | PROVEN |
| gate `M[0x41]` for `0x326` | `0x63BC261A` | both reach `0x326` report [F-0158] | PROVEN |
| **gate `M[0xBC8]` for `0x32E`** | `0x63BC2720`, `0x63BC31EC` | **differs**: NTSC stores `0x32E`, PAL does not [F-0158] | PROVEN (effect), cause inferred below |
| flag-rule flags `M[0x2C6..C8]` | `0x63BD577A..84` | can differ; set by `0x63BD5AD8` from `0x63DD9346` output (see below); not measured | unknown |
| force byte `G+0x52` | `0x63BD57E0..F4` | can differ only if TV_SYSTEM changes this captured global; unknown [E0561 old build read 0] | unknown |
| **frame counter `M[0xE42]` (= `0x6440B0BA`)** | `0x63BD577E/0x63BD57FA`, `0x63BD5B32`, `0x63BD5E08` | **differs**: PAL max 1, NTSC 1..6 then reset [F-0158] | PROVEN (measurement) |
| increment enable `[sp+0xCE]` | `0x63BD5B26`; produced by `0x63DD9346` -> `0x63BFD5DC` (`strb r8,[&ce]` at `0x63BFD64A`) | can differ (depends on camera status struct at `sp+0x168` from `0x63BFE060`); not measured | unknown |
| event code `sl` | `0x63BD5E02`, value from `0x63B9C666` (`[r4]+2`) | must equal `0x32E` or the counter is zeroed every pass; whether PAL's `sl` is `0x326` is not measured | unknown |

Mechanism the disassembly supports (INFERRED): `M[0xE42]` is only allowed to accumulate when `sl==0x32E` and
the status byte `ce!=0`. NTSC reaches 7+ and the flag rule sets `M[0xBC8]=1`, so `0x32E` is accepted. PAL's
measured counter stays <=1, so either `sl!=0x32E` or `ce==0` every pass; `M[0xBC8]` stays 0 and `0x32E` is
rejected. This is exactly the observed PAL/NTSC report split, but the static image cannot say which of `sl`/`ce`
differs.

Cross-build semantics (E0561, old build, PROVEN there / INFERRED here): `M[0xE42]` is the per-frame PQD Ydet
counter; it increments only on a fresh **valid** luminance-statistics record from the PQD Ydet producer
(`PQD_YdetRegReadManager.cpp`, old `0x63BEE670` via adapter `0x63DC6F58`), whose consumer is old `0x63BEDD04`;
the producer reads the PQD Ydet hardware block (old assumption: a5000 OPD `0xF3030000/0xF3031000`, IRQ 67-72).
The producer had no static xref in E0561. Current build still carries the strings
`PQD_YdetRegReadManager.cpp` at `0x63FA07B6`, `job_PQD_YdetGetLatestVal()` at `0x63FA07F4`, `CUS_YDET_PASS_*`
at `0x63F9F8C5..`, and RTTI `CamCore::DevYdetGetter` at `0x63F323F1` (PROVEN strings; no absolute xref found by
a movw/movt scan).

## 3. First point where the static trace cannot continue

**The event/status source that feeds `0x63B9C5CA` (event object `r0`, code at `[r4]+2`) and, through
`0x63DD9346 -> 0x63BFD5DC <- 0x63BFE060`, the increment byte `ce`.** `0x63B9C5CA` has zero static BL/BLX
parents; its sibling producer `0x63B9CC58` is reached only through `0x63DCC706`, which also has zero static
parents. The image therefore fixes the whole value-selection chain (writer -> switch -> flag rule -> counter
gate) but not the producer of the event/status fields. Below this break the only named hardware-facing source
is the PQD Ydet valid-record producer (E0561, old build; string still present in this build), i.e. the PQD Ydet
register block / completion event behind `CamCore::DevYdetGetter` / `job_PQD_YdetGetLatestVal`. Whether the
CXD90045 Ydet block is at the a5000 `0xF3030000/0xF3031000` and IRQ 67-72 is **not established** (E0561 marks
it as an assumption).

## 4. What is explicitly not claimed

- No measurement was made in this task; PAL/NTSC counter and report numbers are quoted from F-0158.
- No claim that `sl` or `ce` is the discriminator; the static code permits either, and both are event-driven.
- No claim that the Ydet producer runs or does not run in this build/config; E0561's "0 hits" was another
  build and the default stimulus (this L0158 boot uses `LIVEVIEW_SOURCE=bars`, which E0561 did not).
- `0x32E` also appears in two parallel handlers (`0x63BD581C` zeroes a global at `0x63BD585C`; `0x63BD5AD8`
  zeroes `0x6440B0BA`), so a zero counter alone is not independent proof of the report state (F-0157 red team).

## 5. Ranked next experiments (each one executable check with a refutation)

1. **Which gate fails in PAL: `sl` or `ce`.** TCG plugin (no guest writes, read-only) logs, per call of
   `0x63BD5AD8`, the 16-bit `sl` at `0x63BD5E00` and byte `[sp+0xCE]` at `0x63BD5B26`, PAL vs NTSC, one boot
   each, counters checked by Backup sha (PAL `8f22e5e7`, NTSC `13345a90`). Refuted if PAL and NTSC show the
   same `sl==0x32E` and `ce!=0` pattern on the frames before t=2861 ms; then the differentiator is `M[0x2C6..C8]`
   or `G+0x52`, not the counter.
2. **Is `sl` the sequencer request?** One PAL and one NTSC boot logging both `sl` and the request halfword
   `0x6434CDC4` at each `0x63B9C670` call. Refuted if `sl` equals the request (both `0x32E`) in PAL, because
   then `sl` cannot be the zeroing cause and experiment 1 must point at `ce`.
3. **Producer of the event object.** Add a read watchpoint on `M+0xE42` and on the event payload halfword
   (`*(r4)+2`) in one PAL boot, logging the writing PC. Refuted if no write to the payload code precedes the
   first `0x63B9C5CA` call (event object is read-only in that window), meaning the code is produced before the
   observable window.
4. **Ydet validity in current build.** Read-only plugin on the old-build consumer/producer analogues: count
   executions of the string-anchored `PQD_YdetRegReadManager.cpp` producer and the valid bit of the record fed
   to `M[0xE42]`, PAL vs NTSC. Refuted if the producer/valid bit is identical in PAL and NTSC while the counter
   still differs.
5. **Force global (`G+0x52`).** Read (not write) `*(GOT+off)+0x52` on the `0x63BD57E0` path in one PAL and one
   NTSC boot. Refuted if both are 0 on every `0x32E` pass (then force is not the discriminator, consistent with
   E0561's old-build 0).

## 6. Commands and output paths (all under loop/scratch/pal-research/producer/)

- `loop/tools/venv/bin/python -I loop/scratch/L0150/disasm2.py <VA> <n>` for every listing.
- `dis_63dcfe00.txt` (0x63DCFFBC/DE), `dis_63b9cc00.txt` (0x63B9CC58/CE0), `dis_63b9c5f0.txt` (0x63B9C5CA/
  C666/C670), `dis_63bc25d8_full.txt` (input fill), `dis_case_0x63bc2a70.txt` (0x323/0x326),
  `dis_case_0x63bc31e0.txt` (0x32E), `dis_63bd5ad8.txt` (counter zero/increment), `dis_63bd5680.txt` and
  `dis_63bd5754` region (`dis_63bd5754` is in `dis_63bd5680.txt`) (flag rule), `dis_63dd9346.txt`,
  `dis_63bfd5dc.txt`, `dis_63ba7420.txt`, `dis_63bb1580.txt`, `dis_63bb13d4` start in `dis_63bb1580.txt`.
- helper scans: `scan_consts.py`/`consts.txt` (MOVW/literal 0x300/302/320/323/326/32e),
  `scan_off.py`/`off_bc8.txt` (offset 0xBC8), `scan_off2.py` (0xE40/0xE42/0xE44), `tbh_63bc2900.py`
  (TBH target per code), `find_str.py` (PQD/Ydet strings), `xref_abs.py` (absolute movw/movt xrefs),
  `find_prologue.py`/`find_prologue2.py` (function starts), `blscan.py` (BL/BLX parents).
