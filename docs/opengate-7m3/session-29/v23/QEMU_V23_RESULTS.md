# v23 QEMU validation (A3rL, D1, D2, A3r control, Probe) at the 4K24 REC entry

Date: 2026-12-17/18. QEMU only. Strictly one instance at a time: `pgrep -f qemu-system-ar[m]` was checked before each
start, and every instance was started and quit by this session. No USB, camera, sudo or git operation.

No input was modified. These hashes were re-checked at the end and are unchanged:

| input | sha256 |
| --- | --- |
| `~/a7m3-media/sd31-v23.img` | `e3983b59...` |
| `~/a7m3-media/sd30-v22.img` (read by the control run in section 5) | `4e326abf...` |
| `v23/steps_v23.txt` | `5081fd51...` |
| `v23/runmode_v23.sh` | `a3904232...` |
| `v23/offstep_v23.sh` | `2e4d4eeb...` |
| `v23/qemu_gate_v23.py` | `f016becf...` |
| `packs/a7m3-fw404-opengate-v23/MLV2.TAR` | `845f796c...` |
| `v22/steps_v22.txt` | `db2165e8...` |

Each run used its own APFS clone of the card (`~/a7m3-media/<name>-og-run.img`), as the runner does.

## 0. Verdict

| check | A3rL | D1 | D2 | A3r (control) | Probe |
| --- | --- | --- | --- | --- | --- |
| apply log | PASS, 2 REC runs + 1 restore run: `units=206 bytes=258 batches=15 tbb=14->33 maps=60 st=ok` | PASS, 2 + 1 runs: `units=203 bytes=230 batches=15 maps=60 st=ok` | PASS: `units=199 bytes=221 batches=14 maps=58 st=ok` | PASS, 1 + 1 runs: `units=204 bytes=254 batches=15 maps=60 st=ok` | PASS: `stores=0 st=probe_done nothing_written` |
| expected MMIO values (BUILD.md 3.3) | PASS, all | PASS, all | PASS, all | PASS, = v22 A3r | n/a |
| gate `qemu_gate_v23.py`, as specified | **PASS** (run 1); run B fails only on a timing event | **PASS** (run 1); run B fails only on timing events | **FAIL**, 47 PAs, all explained (section 3) | **FAIL**, 62 PAs, all timing (control) | n/a |
| gate on anchor-aligned windows (section 3.1) | PASS (run 1); run B: 2 toggle registers | only the toggle register `f3115810` | the same explained D2 groups remain | only `f3115810` | n/a |
| setdiff vs the closest capture | only D14, plus window-phase noise | only `0xFC0A1520`/`0xFC0A1524`, plus noise | FE step, the `f3215` group (= v21 A2), plus timing | timing only | n/a |
| REC entry, REC, stop, no exception | PASS: 4K REC screen, `crash.txt` 0, 0 exceptions until quit | PASS | PASS | PASS | no REC (by design) |
| restore | PASS, **no REC**: `restored=206 stock=0 skipped=0 err=0 maps=17` | PASS, **no REC**: `restored=203 ... err=0 maps=17` | PASS, **after REC**: `restored=199 ... err=0 maps=16` | PASS, **no REC**: `restored=204 ... err=0 maps=17` | n/a |
| after OFF | no exception within 15 s | no exception within 15 s | known stock crash, PC `0x639357b0` | no exception within 15 s | n/a |

**Overall.** Every v23 mode applies exactly as BUILD.md predicts, programs exactly the predicted register words at the
4K REC entry, records without any exception, and restores with `err=0` and the predicted map counts.

The open points are:

1. **D2 does not pass the gate as specified (FAIL, 47 PAs).** The first two groups below are firmware
   consequences, not mod writes; the other two are QEMU timing.
   - Four registers `0xF321503C/68/70/78` take values that are byte-identical to v21 A2. A2 uses the same FE step 6888,
     but G3 did not list these registers.
   - A one-shot write about 8k trace lines before the 4K FE programming is missing. It is also missing in the stock
     run `p29L_stock-20261216T182026Z`. The gate's G3 prefix covers only the `f30153xx` part of it.
   - A REC-phase imager event falls inside D2's short window, because it happened earlier in D2 than in the other
     runs.
   - The `f31158xx` toggle registers differ.

   **D2 needs the owner's decision.** A D2 replicate run was not made.
2. **The REC-window gate depends on the window length.** The v23 A3r control proves it: A3r writes the same register
   image as v22 A3r, yet it fails the gate as specified with 62 PAs. Every one of them is a REC-phase event block that
   occurs at a variable time after the 4K entry. The anchor-aligned run in section 3.1 removes this effect.
3. **After REC, the MENU key was not accepted in QEMU** in 6 of 7 post-REC attempts, and the restore could not be
   driven after REC. The v22 binary in its own v22 procedure stalls the same way (control run in section 5), so this
   is not a v23 effect. Restore was therefore validated in restore-only runs (4K live-view entry with the mode
   applied, no REC) for A3rL, D1 and A3r. D2 restored after REC.

## 1. Runs

The setup is the same as v22:
- card `sd31-v23`, steps `v23/steps_v23.txt`;
- the p29L/p30 capture (`rcprobes.txt` + `mem=0xfc000000:0xfc200000,mem=0xf3000000:0xf3400000,mem=0xf3500000:0xf4000000`),
  `MAXEV=150000000`;
- slow wizard and 4K setup (`lines/wiz_slow.sh`, `lines/setup4k_slow.sh`), `KEEP=1`.

All REC runs show XAVC S 4K / 24p 60M on `s3.png` and the 4K REC screen. The run directories are
`~/a7m3-runs/<run>-mem`. `boot28og.sh` appends its own timestamp, so the names carry it twice.

| run | runner | mode | REC window (trace lines) | guest uptime before wizard / keys | `crash.txt` | OFF |
| --- | --- | --- | --- | --- | --- | --- |
| `p31_A3rL-20261217T214000Z-20261217T214000Z` | runmode_v23 | A3rL | 8317204-8666103 | 79 / 322 s | 0 | MENU not accepted (section 4) |
| `p31_D2-20261217T221034Z-20261217T221034Z` | runmode_v23 | D2 | 6256860-6364984 | 72 / 262 s | 0 | **restore logged** |
| `p31_D1-20261217T223221Z-20261217T223221Z` | runmode_v23 | D1 | 8277428-8505361 | 55 / 299 s | 0 | MENU not accepted |
| `p31_A3r-20261217T225542Z-20261217T225542Z` | runmode_v23 | A3r | 8757488-9131089 | 82 / 336 s | 0 | MENU not accepted |
| `p31_P-20261217T231840Z-20261217T231840Z` | runmode_v23 | Probe | none | 85 / 341 s | n/a | n/a |
| `p31_A3rLB-20261217T233707Z-20261217T233707Z` | runmode_v23 | A3rL (replicate) | 8571744-8816617 | 80 / 329 s | 0 | MENU not accepted |
| `p31_D1B-20261217T235832Z-20261217T235833Z` | runmode_v23 with `KF=1` (faster wizard, see 4) | D1 (replicate) | 7684633-8086195 | 81 / 251 s | 0 | MENU not accepted |
| `p31_A3rL_off-20261218T001640Z-20261218T001640Z` | runoff_v23 (no REC) | A3rL | none | 83 / 342 s | 0 | **restore logged** |
| `p31_D1_off-20261218T003703Z-20261218T003703Z` | runoff_v23 (no REC) | D1 | none | 83 / 336 s | 0 | **restore logged** |
| `p31_A3r_off-20261218T005730Z-20261218T005730Z` | runoff_v23 (no REC) | A3r | none | 84 / 341 s | 0 | **restore logged** |
| `p31_v22A3r_ctl-20261218T011800Z-20261218T011800Z` | `v22/runmode4.sh` + card `sd30-v22` | v22 A3r (control) | 8844691-9126057 | 83 / 338 s | 0 | MENU not accepted |

Bases for the comparisons:
- A3r: `p30_A3r-20261216T194329Z-mem`, `p30_A3rB-20261216T205241Z-mem`;
- A3s: `p30_A3s-20261216T200540Z-mem`, `p30_A3sB-20261216T211405Z-mem`;
- references: v21 A2 `p29L_A2-20261216T183556Z-mem`, and the stock runs `p29L_stock-20261216T182026Z-mem` and
  `p29L_stock-20261216T163806Z-mem`.

## 2. Apply, restore and Probe logs (raw, guest console)

Apply lines from `oglog-on.txt`. Every REC run and every restore run reports `tbl=ef897e38dfc051af`, which is the
BUILD.md table, and `tv=59.94 rcfit=auto`.

```
A3rL (3 runs): apply mode=A3rL ... guard=00+set dfelog@243=00+set final_rb=ok units=206 bytes=258 batches=15 tbb=14->33 maps=60 st=ok
D1   (3 runs): apply mode=D1   ... final_rb=ok units=203 bytes=230 batches=15 tbb=14->33 maps=60 st=ok
D2:            apply mode=D2   ... final_rb=ok units=199 bytes=221 batches=14 tbb=14->33 maps=58 st=ok
A3r  (2 runs): apply mode=A3r  ... final_rb=ok units=204 bytes=254 batches=15 tbb=14->33 maps=60 st=ok
v22 control:   apply mode=A3r tbl=193e4dcd72743b56 ... units=204 bytes=254 batches=15 maps=60 st=ok
```

Restore lines from `oglog-off.txt` (`offstep_v23.sh`):

```
p31_D2 (after REC):      restore mode=D2   mmdbg=0 dfelog@243=cleared guard=cleared units restored=199 stock=0 skipped=0 err=0 maps=16
p31_A3rL_off (no REC):   restore mode=A3rL mmdbg=0 dfelog@243=cleared guard=cleared units restored=206 stock=0 skipped=0 err=0 maps=17
p31_D1_off (no REC):     restore mode=D1   mmdbg=0 dfelog@243=cleared guard=cleared units restored=203 stock=0 skipped=0 err=0 maps=17
p31_A3r_off (no REC):    restore mode=A3r  mmdbg=0 dfelog@243=cleared guard=cleared units restored=204 stock=0 skipped=0 err=0 maps=17
                         st=off (all four)
```

**Map counts.** All counts equal the BUILD.md 3.1 QEMU column: apply 60/60/60/58 and restore 17/17/17/16. This
confirms the VERIFY correction for D1: apply = A3s + 2, restore = A3s + 1.

**After OFF.**
- D2 hit the known stock S-Ele NULL crash about 1 s after OFF: `crash_after_off=1 pc=0x639357b0`. This is the same
  as every v22 OFF and as stock (v22 QEMU results, section 3); it is not a failure.
- The three restore-only runs had no exception in the 15 s before quit.

**Probe on stock** (`p31_P`):

```
probe verdict A3p=would_apply A3=would_apply A2=would_apply B=would_apply
probe verdict22 A3r=would_apply A3s=would_apply
probe verdict23 A3rL=would_apply D1=would_apply D2=would_apply
probe maps=161 stores=0 st=probe_done nothing_written
```

The segment counts are A3rL 26/26, D1 27/27 and D2 26/26, all stock, with target=0, mixed=0, foreign=0 and maperr=0.

**Difference from BUILD.md 3.2.** BUILD.md predicts `B=would_refuse(mpr_ident)`; QEMU reports `B=would_apply`. The
host-sim log in BUILD.md shows `mpr=00000000 id=bad`, because the host sim has no libmpr. QEMU has `id=ok`. The
v21/v22 README Probe example (camera) also shows `B=would_apply`. This is therefore a host-sim artefact, not a
deviation. B is not in the v23 menu.

## 3. MMIO at the 4K REC entry

### 3.0 Mandatory values

Mandatory values are taken from `qemu_gate_v23.py` (BUILD.md 3.3). All of them are `OK` in every REC run of the mode,
including the replicates A3rLB and D1B.

| register | A3rL | D1 | D2 | A3r (v23) | A3s base (v22) |
| --- | --- | --- | --- | --- | --- |
| `0xFC0A1D14` / `0xFC0A2D14` | **0x00F60101** (both, PC 0x637AE312; 0x01440101 absent) | 0x01440101 | 0x01440101 | 0x01440101 | 0x01440101 |
| `0xFC0A1D20` | 0x0E050000 | 0x0DC90000 | 0x0DC90000 | 0x0E050000 | 0x0DC90000 |
| `0xFC0A1520` transfer | 0x03360E00 (822/3584) | **0x02C20DC4** (706/3524) | 0x03430DC4 (835/3524) | 0x03360E00 | 0x03430DC4 |
| `0xFC0A1524` lead | 0x27B | **0x1FA** (506) | 0x27B | 0x27B | 0x27B |
| `0xF3011210` / `0xF3111210` FE step | 0x17B81889 (6072) | 0x17511889 (5969) | **0x1AE81889** (6888, both halves; 5969 absent) | 0x17B81889 | 0x17511889 |
| p2s triple `0xFC0883B4/841C/8424` | 0x19 / 2 / 0x13 | 0x17 / 4 / 0x11 | 0x17 / 4 / 0x11 | 0x19 / 2 / 0x13 | 0x17 / 4 / 0x11 |
| p2s window `0xFC0885FC/8604` | 0x2B / 0xF4 | 0x49 / 0xD6 | 0x49 / 0xD6 | 0x2B / 0xF4 | 0x49 / 0xD6 |
| FE V in / crop `0xF3011204` | 3540 | 3480 | 3480 | 3540 | 3480 |
| RC H step / RC0 H start | 4084 / 0x28D35 | 4014 / 0x498B6 | 4014 / 0x498B6 | 4084 / 0x28D35 | 4014 / 0x498B6 |
| clmp rect (last) | 2349.90 x 1762.42 | 2309.74 x 1732.31 | 2309.74 x 1732.31 | 2349.90 x 1762.42 | 2309.74 x 1732.31 |

Notes:
- **D1 period-derived registers.** The sgc1 registers `0xF3120360/0xF3121360` change from 0x08B50000 (A3s) to
  **0x075D0000**, which is the v21 A2 value that VERIFY G2 predicted. The other G2 candidates (`0xF3021A14` 0x1C0025,
  `0xF3215AD0` 0x88/0x8A0000, `0xF3021548`) keep their A3s values.
- **D2 campig registers.** The G3 campig candidates `0xF3003514/18/2C` and `0xF3103514/18/2C` do not change.
- **Register extracts.** These are in `v23/qemu/regs_p31_*.txt` (made with `v22/qemu_regs_v22.py`).

### 3.1 Gate (`qemu_gate_v23.py`)

**Strict gate** (BUILD.md 3.3 command; the bases and noise pairs as specified). Output is in `v23/qemu/gate_<mode>.txt`.

| run | verdict | unexpected PAs |
| --- | --- | --- |
| A3rL | **PASS** | 0 |
| A3rLB | FAIL | 12 = the imager REC-phase event (see "timing events" below) |
| D1 | **PASS** | 0 (allowed: sgc1 pair, the two mod words) |
| D1B | FAIL | 63 = the REC-phase event block + imager event, plus 6 first-window-phase writes (`f3020484/88`, `f3040000/04`, `f3883008`, `f3983008`); its window is 401k lines long |
| D2 | **FAIL** | 47 (section 3.2) |
| A3r control | FAIL | 62 = the REC-phase event block + imager event; its window is 374k lines long |

**Timing events.** These are not mode writes. The trace was read up to 800k lines after the 4K FE programming
(the anchor); see `v23/qemu/seq_window_events.txt`.

- **REC-phase block** (`0xF3021A0C/78..AC`, `0xF3215B0C..BCC`, `0xF3031184..90`, `0xF3040128..38`,
  `0xF388/0xF398 00xx`).
  - It is written once, at a variable time after the anchor:
    - +255k in D2, +319k in A3r v23, +543k in A3sB, +677k in D1, +792k in A3rL;
    - not within +800k in stock, A2, A3s or A3rB.
  - It falls inside a REC window only when the window is long.
- **Imager event** (`0xFC0A3970..7C` and `0xFC0A4970..7C` = 5, `0xFC0A3C04/08` and `0xFC0A4C04/08` = 0x01840184).
  - It occurs in every mod run, at variable times:
    - +37k in D2, +85k in A3r v23, +136k in A3rB, +174k in A2, +410k in D1, +434k in A3s, +593k in A3rL, +652k in A3sB.
- **`0xF31158xx`.** These registers toggle between 0/1/3 throughout REC in every run.

**Anchor-aligned gate.** The window dependence can be removed without changing the gate: `qemu_gate_aligned_v23.py`
(new) gives every run the same window relative to its own anchor, [anchor−27000, anchor+80000]. That is the span that
every REC window covers; the shortest window is D2's, −27885..+80239. The wrapper then runs the unchanged
`qemu_gate_v23.py` with the same bases and noise pairs. Output is in `v23/qemu/gate_aligned_<mode>.txt`.

| run | verdict | remaining unexpected PAs |
| --- | --- | --- |
| A3rL | **PASS** | — |
| A3rLB | FAIL | `0xF3115814`, `0xF311581C` (toggles) |
| D1 | FAIL | `0xF3115810` (toggle) |
| D1B | FAIL | `0xF3115810/14/1C` (toggles) |
| A3r control | FAIL | `0xF3115810` (toggle) |
| D2 | FAIL | 47: groups 1-4 of 3.2, the same as the strict gate |

In every run, the mandatory values and the allowed mod words are the only programmed differences.

### 3.2 D2: the 47 unexpected PAs, classified

Each group was checked against v21 A2 (same FE step 6888), A3s/A3sB, stock and the other v23 runs; see
`v23/qemu/seq_window_events.txt`.

1. **`0xF321503C/68/70/78` (f3215): firmware-derived from the FE step.**
   - D2 writes 0x00C70148 / 0x0000213F / 0x00001421 / 0x00000005, at +2.8k to +4.0k after the anchor, in every frame.
   - v21 A2 writes **exactly the same four values**.
   - Other modes:

     | run | `0xF321503C` | `0xF3215068` | `0xF3215070` | `0xF3215078` |
     | --- | --- | --- | --- | --- |
     | stock (step 5818) | 0x00EC0148 | 0x0005213F | 0x00051421 | 0x00000505 |
     | A3r/A3rL (step 6072) | 0x00E20148 | 0x0005213F | 0x00051421 | 0x00000505 |
     | A3s/D1 (step 5969) | 0x00E60148 | 0x0005213F | 0x00051421 | 0x00000505 |

   - The high half of `0xF321503C` falls monotonically with the FE V step (236, 230, 226, 199). The upper byte of
     `0xF3215068/70/78` clears only at step 6888.
   - These are consequences of the intended FE step change. G3 did not list them.
2. **`0xF3015300..0xF301545C` and `0xF30154A8..B4` (campig table), and `0xFC0A3508..14` (imager): one-shot pre-entry
   write missing.**
   - Most runs write a second table (0x16, 0x2C, ... and 0xFFFFFFFC) once, about −8k lines before the anchor.
   - It is present in 8 of 10 runs: A2, A3s, A3sB, A3rB, A3r v23, A3rL, D1, and stock 163806.
   - It is absent in D2 **and in stock `p29L_stock-20261216T182026Z`**, so it is not a D2 effect.
   - G3 allows the `f30153xx` part by prefix; the continuation `f30154xx` and the imager words are not allowed.
   - Rerunning the gate with the two stock runs as a fourth noise pair (`gate_D2_plus_stocknoise.txt`) moves this whole
     group to replicate noise.
3. **Imager REC-phase event**: the timing event of 3.1, at +37k in D2.
4. **`0xF3115810`**: toggle.

**D2 conclusion.**
- The mod writes exactly the two FE step words. `setdiff_D2_vs_A3sB.txt` shows `0xF3011210` and `0xF3111210`, the
  f3215 group of item 1, and the timing and window-phase classes.
- No p2s, DFE transfer, RC or D14 value differs from A3s.
- **By the gate as written, D2 FAILS.** The failure is explained (G3 omitted the f3215 group, and the rest is timing
  and replicate behaviour), but D2 was **not replicated**. Whether D2 goes to the camera is the owner's decision.
  Before that, a D2 replicate, or a G3 amendment adding `0xF321503C/68/70/78` and `0xF30154xx`, is the clean way to
  close it.

### 3.3 setdiff against the closest existing capture

Made with `lines/mmio_diff3.py` + `lines/setdiff.py`; the filters are unchanged. Outputs are in `v23/qemu/`.

- **A3rL vs A3rB** (`setdiff_A3rL_vs_A3rB.txt`, 49 lines).
  - Programmed: only `fc0a1d14` / `fc0a2d14` 0x01440101 → 0x00F60101.
  - Everything else is window-phase noise. The A3rL window started before the 4K switch and caught live-view values
    (924/926/231, p2s 0x3E/0xB6/0xFF, imager 0x039E0000), which is the class already seen in v22 A3s vs A3sB. Also
    noise: `f3013010`=1, `f3103c00`=0x144 (also in p30_A3r), and the `f30145f0/f8` curves.
- **D1 vs A3sB** (`setdiff_D1_vs_A3sB.txt`, 6 lines). Only `fc0a1520` 0x03430DC4 → 0x02C20DC4 and `fc0a1524`
  0x27B → 0x1FA, plus `f3013010`, the `f30145f0/f8` curves and `f30313f4` buffer addresses. setdiff skips sgc1;
  sgc1 is covered by the gate (3.0).
- **D2 vs A3sB** (`setdiff_D2_vs_A3sB.txt`, 158 lines). The FE step pair, the f3215 group (3.2, item 1), the pre-entry
  one-shot group (item 2; 98 of the lines are `f30153xx`/`f30154xx`), the imager event, and the window-phase noise.
- **A3r v23 vs A3rB** (`setdiff_A3r_vs_A3rB.txt`, 114 lines). No programmed register differs. The lines are the
  REC-phase block, the imager event and window-phase noise. This is consistent with the v22 A3r image.

## 4. MENU not accepted after REC (QEMU)

**Symptom.** 60–150 s after REC stop, MENU (`k28.sh m`) does not open the menu. The following Down x4 + Enter then
raises "This operation or setting not available: Shoot Mode / Movie Program Auto" on the shooting screen. After that:
- further MENU presses, including 600 ms and 5 s holds, a shutter half-press (`h`) and a waiting period of several
  minutes, do not open it;
- the eye-sensor toggle `e` blanked the screen.

The guest console still answers (`/proc/uptime` advances, the mod log is readable), and no exception occurs. In
`p31_A3rL`, `r` still worked: it started and showed a new REC. The mod log shows no write after the apply. The
REC-window capture is complete in every case, because the window ends at REC stop.

| run | MENU after stop | result |
| --- | --- | --- |
| v22 p30_A3r / p30_A3 / p30_A3rB / p30_A3sB | 61 / 97 / 93 / 101 s | menu |
| v22 p30_A3s | 51 s | stall |
| p31_D2 | 97 s | **menu** |
| p31_A3rL / p31_D1 / p31_A3r | 150 / 96 / 97 s | stall |
| p31_A3rLB / p31_D1B | 61 / 61 s | stall |
| **p31_v22A3r_ctl** (v22 card, v22 `runmode4.sh`, v22 binary `tbl=193e4dcd`) | 96 s | **stall** |

**Findings.**
- **Not a v23 effect.** The v22 binary in its own v22 procedure stalls the same way.
- **Not caused by guest uptime.** I suspected that the guest uptime at MENU time was the cause and gave D1B a faster
  wizard (`KF=1`, keys at uptime 251 s). It still stalled. The restore-only runs open the menu at guest uptime 426 s.
- **Linked to the REC.** Without REC, the menu opened every time (3 of 3).

**QEMU key paths.** In the board model (`sony_a6400.c`, `sony_a6400_rear_key` / `sony_a6400_patch_slot_a`), MENU is
a front key delivered through the sub-micro slot-A packet. REC is a GPIO and the arrows/Enter are rear ADC keys, and
those still act. [inference: after REC the firmware's slot-A exchange that carries MENU is not serviced in QEMU;
not verified.]

**On hardware.** OFF after REC worked in the v22 camera test (CAMERA_V22_RESULTS.md: A3r and A3s restored with
`err=0`).

## 5. What the restore evidence covers

- **D2.** Apply → 4K REC → stop → OFF (stills shooting screen) → restore 199/err=0. This is the full intended
  sequence.
- **A3rL, D1, A3r** (`runoff_v23.sh`). Apply → menu exit (stills shooting screen, the same state as before REC in
  the REC runs) → 40 s → MENU → OFF → restore err=0 with the predicted unit and map counts.
  - This covers the new restore paths: the A3rL D14 units (sys 0) on the dfe_img pages, and the D1 extra segment page
    `0x04201000`.
  - It does not cover the restore after a recording. On hardware that sequence worked for v22 A3r and A3s.
- **Exceptions.** None in any REC run, from REC start to quit; quit was 5–10 minutes after REC stop in the stalled
  runs. The only exception seen in this phase is the known post-OFF stock crash in D2.

## 6. New files (sha256)

| file | sha256 |
| --- | --- |
| `v23/offnav_v23.sh` (opens the menu N s after REC stop) | `d97de90c15d197442cb0c5b7d6cc2ddbfecd25050eed7327f7e946fc4af882aa` |
| `v23/runoff_v23.sh` (restore-only runner: runmode_v23.sh with REC replaced by menu + OFF navigation) | `3adc189b75ea996cf1f49b93d38506c685f679661d6f619107c529f1a5fbe77a` |
| `v23/gate_cmd_v23.sh` (BUILD.md 3.3 gate command in bash) | `e104f956c2be59e23c4ed107c3411a7052585c7f56e70031a853a81178fc14a1` |
| `v23/qemu_gate_aligned_v23.py` (anchor-aligned wrapper; the gate itself is unchanged) | `30ef7ad9476f6155fd34e132b85d0a6913594af9084da5603b53f64fa8af4db7` |
| `v23/gate_aligned_cmd_v23.sh` | `37801332fc1107163945e1fb9a0fd4cdb5dfeab4acb991f4e3aac45beb37d9eb` |
| `v23/qemu_seq_v23.py` (write sequences of selected PAs relative to the anchor) | `8ae58699bfc6b5ba8fa68eb3a972bf85c418313a3ca633a422eedc9ad4789310` |
| `v23/qemu/*` (gate, aligned-gate, setdiff, diff json/md, regs, seq outputs) | see `shasum -a 256 v23/qemu/*` |

**Other files written.**
- Per-run files are in each run directory: `marks.txt`, `marks_off.txt` (`off_start`, `quit_no_menu` with the trace
  line and exception count), the screenshots, `oglog-on.txt` and `oglog-off.txt`.
- `boot28og.sh` wrote its usual `sesion-28/qemu/steps_og-p31_*.txt` copies.
- The guest-side commands `oglog.sh` / `offstep_v23.sh` and three manual `busybox cat /proc/uptime` checks were
  appended to the run's own steps copy.

**Commands to reproduce the gate output** (bash):

```
bash v23/gate_cmd_v23.sh <MODE> ~/a7m3-runs/<run>-mem                   # strict, as BUILD.md 3.3
bash v23/gate_aligned_cmd_v23.sh <MODE> ~/a7m3-runs/<run>-mem           # [anchor-27000, anchor+80000]
```

Both write caches to the session scratchpad. `gate_D2_plus_stocknoise.txt` adds
`--noise p29L_stock-20261216T182026Z-mem,p29L_stock-20261216T163806Z-mem`.

## 7. Notes for the next step

1. **A3rL and D1** satisfy every QEMU criterion. Their restore was shown without REC; after-REC restore was blocked by
   the QEMU MENU issue.
2. **D2.** Decide whether the explained gate exceptions are acceptable. Otherwise run one D2 replicate first: if the
   −8k one-shot write is present in it, group 2 is confirmed as run-to-run noise.
3. **Camera order in LEEME.** The order Off, A3r, A3rL, D2, D1 is unaffected by these results. On the camera, OFF
   after REC is expected to work, as it did for v22.
4. **Future QEMU gates** should compare anchor-aligned windows (`qemu_gate_aligned_v23.py`), or REC windows of equal
   length. As the v23 A3r control shows, the plain REC window makes the verdict depend on how long the run recorded.
