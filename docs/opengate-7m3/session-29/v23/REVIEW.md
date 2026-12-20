# Adversarial review of Open Gate 7M3 v23 (before the camera test)

Date: 2026-12-17/18. Desk work only:
- no USB, no camera, no sudo, no `/dev/mem`;
- no QEMU was started (`pgrep -f qemu-system-ar[m]`: none running before or during this review);
- no git operation;
- no input was modified. The only files changed outside this folder are noted in section 9 (the v23 pack README).

Every claim below was re-derived from primary data:
- `av-cam.bin` sha256 `e1b0f84e8323005a34b43de6dd0083fca712d2c654f0d9716512e0a54631bbe7` (file offset = VA - 0x635C6000,
  that is PA - 0x035C6000);
- the generated header `og_avcam_sites.h` (v23) and the v22 snapshot header, parsed by `review_work/review_units_v23.py`;
- the pack, the QEMU card and the binaries (re-hashed, TAR members extracted, `.mod` rebuilt);
- the raw QEMU traces (`trace.jsonl`) and guest console logs (`oglog-on.txt`, `oglog-off.txt`, `*.out`) of the
  `~/a7m3-runs/p31_*` runs, read with my own extractors (`review_work/review_rec_regs_v23.py`,
  `review_work/review_preanchor_v23.py`), not with the QEMU phase's tools.

Verdicts: **CONFIRMED** (re-derived here, holds), **PLAUSIBLE** (consistent, not proven here), **REFUTED**.

## 0. Bottom line

No defect was found that makes v23 less safe than v22 on the camera.

- A3r is unit-for-unit the v22 A3r that ran on the camera (204 units, same PA/stock/target/width/sys/class).
- A3rL = A3r + exactly the two D14 value words (`0x01440101 -> 0x00F60101`), and QEMU shows exactly that value
  reaching `0xFC0A1D14/0xFC0A2D14` at every 4K start, with the stock value absent.
- D1 = A3s + exactly the A2 pace (transfer word, lead, H2 timing pair, derived byte); every D1 pace target except the
  transfer word is the very unit A2 already writes (shared unit rows), and the transfer word differs from A2 only in
  the line count. QEMU shows D1's period-derived sgc1 registers taking A2's value.
- D2 = A3s + exactly A2's FE step (the D2 units are the A2/B units; shared rows `modes=0x405`). QEMU shows the four
  `0xF3215xxx` registers taking byte-identical v21 A2 values.
- The camera pack is the reviewed source: I rebuilt `OpenGate7M3.mod` byte-identically, and the QEMU card carries the
  same `.mod`.

**D2's gate FAIL is adjudicated here as explained (section 5)**: I re-checked its two non-timing groups in the raw
traces and both hold (A2-identical f3215 values; the missing pre-anchor one-shot write is also missing in stock run
`p29L_stock-20261216T182026Z`). Nothing in the D2 trace is unexplained.

**Two procedure findings** that the old (build-phase) README got wrong or left open (section 7):
1. It told the owner to set **DFE log = Every start**, while its `maps=` predictions come from the v22 camera load,
   which ran with **DFE log = Off**. Use Off (the default), as in v22.
2. All modes run in one battery load and D1 (the freeze candidate) runs last. A freeze recovered by a battery pull
   would erase the whole load's log (the log lives in RAM, `/tmp_bt`), including A3r/A3rL/D2. A USB log read after
   D2 and before D1 closes this. The v22 load proves a mid-load USB read is harmless (receipts A3r..A3r5 were read
   before A3s was applied in the same load).

Verdicts per mode are in section 8: **A3r GO, A3rL GO, D2 GO (documented gate exception), D1 GO (last, after a log
checkpoint, with a freeze plan), Probe GO.**

## 1. Target words against av-cam.bin

Output: `review_work/review_units_v23.out.txt`.

| Claim | Verdict | Re-check |
|---|---|---|
| The v22 mode unit sets are unchanged (A2 208, A3 204, B 248, A3p 208, A3r 204, A3s 199) | CONFIRMED | Set comparison of (PA, stock, target, width, sys, class) between the v23 header and the v22 snapshot header: identical for all six. |
| A3rL = A3r + 2 units | CONFIRMED | A3rL - A3r = {`0x03E16AEC` and `0x03E17B68`: `0x01440101 -> 0x00F60101`}; A3r - A3rL = {}. 206 units; bytes +4 (0x44->0xF6 and 0x01->0x00 per word) = 258. |
| D14 words are the value words of `0xFC0A1D14` / `0xFC0A2D14` | CONFIRMED | av-cam.bin: the word before each target is `0xFC0A1D14` / `0xFC0A2D14`; both values are `0x01440101`. `0x00F60101` = (324 - 78) << 16 \| 0x0101. |
| D1 = A3s + A2 pace | CONFIRMED | D1 - A3s = `0x03E19CE4` `0x02C20DC4` (period field 706 = 707 - 1, lines 3524), `0x03E19CEC` `0x1FA` (lead 506), `0x03E21204` and `0x04200D88` `0x2C3` (707), `0x04201B6C` `0x20`. A3s - D1 = the A3s transfer word `0x03430DC4`. The lead, both H2 rows and the derived byte are the same unit rows as A2 (`modes` 0x201 / 0x205); A2's transfer word is `0x02C20FDC` (same period, 4060 lines). |
| D2 = A3s with the FE step 6888 | CONFIRMED | D2 - A3s = `0x03E0D9A4` and `0x03E12DA4` `0x1AE81889`; A3s - D2 = the same two PAs at `0x17511889`. The D2 rows are the A2/B rows (`modes` 0x405). Counts 199/221 = A3s, as designed. |
| Every unit's stock value equals av-cam.bin | CONFIRMED | 16 mismatches, all runtime classes (2: 9, 3: 3, 4: 4), which are zero in the file and boot-built, as in v22. No file-backed new-mode unit mismatches. |
| Every new-mode unit lies inside a segment that carries its mode bit, within one page | CONFIRMED | 0 failures for bits 0x100/0x200/0x400 (segments `dfe_img0/1` and all A3s/A3r segments `0x73F`, `timing_derived_ntsc` `0x20D`). |
| Segment FNV-1a of file-backed segments = av-cam.bin | CONFIRMED | 0 mismatches over the 39 file-backed segments (the 6 boot-built segments at 0x0420xxxx/0x0433xxxx are not in the file). |
| No PA/mode-bit collision | CONFIRMED | No PA carries the same mode bit in two units. Union of mode bits `0x73F`; `0x80` (RC fit flag) is never a mode bit; class-5 unit mask `0x73A` includes the new bits, A2's `0x0E` unit is `0x01`. |
| D14 units are sys 0, not DESIGN's sys 1 (BUILD deviation 1) | CONFIRMED, harmless | `ntsc_only()` returns before any store for A3rL/D1/D2 when tv=50. The dfe_img lists serve only 4K24 and 4K25 (VERIFY), and 4K25 is PAL, which is refused. |

## 2. C diff (`opengate_7m3.c`, v22 snapshot -> lab)

| Item | Verdict | Re-check |
|---|---|---|
| Mode masks widened to u16 everywhere a mode bit is tested | CONFIRMED | Every `uint8_t bit` parameter (`unit_on`, `seg_on`, `seg_state`, `av_rollback`, `batch_readback`, `av_write`, `av_verify`, `seg_classify`, `seg_has_units`, `og_restore`, `og_apply`, Probe) is now `uint16_t`; the `& 0x7f` masks are `& OG_MODE_BITS` (`(uint16_t)~0x80`). No `0x7f` mask remains (grep). `ST->applied` stays `uint8_t` but holds the mode number (max 10), not a bit. |
| `mode_bit()` / `menu_mode()` | CONFIRMED | 0x100/0x200/0x400 for A3rL/D1/D2; `menu_mode` map of 6 = {Off, A3r, A3rL, D1, D2, Probe}; any other index is Off. |
| Menu strings match the map | CONFIRMED | Strings in the rebuilt `.mod`, in order: `Mode / Off / A3r rule triple / A3rL mask 246 / D1 A3s pace 707 / D2 A3s FE 6888 / Probe read-only`, then `Guard 0x40 On/Off`, `DFE log Off/Every start/Mode change`, `PAL B Refuse/Allow exp.`, `RC fit Auto/Stock 16:9`. |
| `lb_mode` table | CONFIRMED | 11 rows x 5 bytes = 55 = `sizeof names` (`_Static_assert`); "A3rL" fits with its terminator. |
| NTSC-only and A3-disabled gates include the new modes | CONFIRMED | `ntsc_only`, `#if !OG_A3_ENABLED` in apply and Probe. |
| Probe | CONFIRMED | 9 passes, `mcls[9][45]` (405 B on stack, +135 B vs v22), third verdict line. QEMU Probe ran clean (`maps=161 stores=0 st=probe_done nothing_written`). |
| ON/OFF/menu semantics unchanged | CONFIRMED | `og_cfg` (menu press) only logs `nothing_written`; `og_run(on)` restores a held mode before applying another; a mode selected while the mod is ON is applied only on the next OFF->ON. This is the v22 camera lesson and is why the README orders "OFF, choose Mode, ON". |
| No other logic change | CONFIRMED | The diff is limited to the items above plus comments; `build_macos.sh` changes only the Mode menu string. |

## 3. Pack, binaries and card integrity

| Claim | Verdict | Re-check |
|---|---|---|
| Pack hashes (BUILD.md 4.1) | CONFIRMED | `MLV2.TAR` `845f796c...` (1003520 B), `libJit.so` `664b373e...`, `manifest_opengate.json` `ef801ddc...`, `run_a7m3_ram_test.py` `1e68e306...`, `leer_logs.py` `61166659...`, `SHA256SUMS` `1cd0ee6b...`; `shasum -c SHA256SUMS`: OK. |
| TAR contents | CONFIRMED | 13 members in the v22 order; only `OpenGate7M3.mod` differs (40596 B, `0e85e4b1...`); the other 12 hash identically to v22. |
| libJit.so changes only the TAR pin | CONFIRMED | 60 differing bytes, all inside the 64-hex pin at offset 9905, which reads `845f796c...` (= MLV2.TAR). |
| Runner / manifest / leer_logs | CONFIRMED | Runner differs from v22 only in the TAR size+sha and libJit sha pins; manifest only in version, pins and mod size/sha; `leer_logs.py` byte-identical. |
| `.mod` is built from the reviewed source | CONFIRMED | Lab source hashes equal BUILD.md 4.3. Rebuilt here into the scratchpad with `MOD_PY=~/.venv-a7m3/bin/python bash mods/opengate_7m3/build_macos.sh <scratch>`: `.mod` `0e85e4b1...`, `.elf` `7b7bf9e6...`, `.o` `0ebda6f4...`, all identical to the lab build (the pack JSON differs only in its `file` path field). |
| QEMU card = camera binary | CONFIRMED | `sd31-v23.img` `e3983b59...`, json `36f2f773...`. The card TAR re-read from sector 12512 is `9dd80533...` and contains the `0e85e4b1...` `.mod`; LAUNCH.SH from sector 12448 is `49b13b8a...`. So QEMU tested the exact `.mod` that goes to the camera. |
| `QEMU_V23_RESULTS.md` | note | Its current sha256 is `5480d002de5e0d0592410e82e446d9fa3b97ebedc118ac3e1d3dbf10f807f20f`, which is the value the QEMU phase recorded, despite its remark that the file had changed. |

## 4. QEMU evidence (raw traces and console logs)

REC windows from each run's `marks.txt`; writes extracted from `trace.jsonl` by `review_rec_regs_v23.py`.

| Claim | Verdict | Raw evidence |
|---|---|---|
| Apply lines and table | CONFIRMED | `oglog-on.txt`: A3rL x3 `units=206 bytes=258 batches=15 tbb=14->33 maps=60 st=ok`; D1 x3 `203/230/15 maps=60`; D2 `199/221/14 maps=58`; A3r x2 `204/254/15 maps=60`; all `tbl=ef897e38dfc051af tv=59.94 rcfit=auto`, `chk ... other=0`. |
| Restore lines | CONFIRMED | `oglog-off.txt`: D2 after REC `restored=199 stock=0 skipped=0 err=0 maps=16`; A3rL_off `206 ... err=0 maps=17`; D1_off `203 ... err=0 maps=17`; A3r_off `204 ... err=0 maps=17`; each followed by `st=off`. |
| A3rL at the 4K REC entry | CONFIRMED | `p31_A3rL`: `0xFC0A1D14` and `0xFC0A2D14` = `0x00F60101` in all 43 writes (pc `0x637AE312`), `0x01440101` never written. `0xFC0A1D20` `0x0E050000`, `0xFC0A1520` `0x03360E00`, `0xFC0A1524` `0x27B`, FE step `0x17B81889` both halves, p2s triple 0x19/2/0x13, window 0x2B/0xF4, RC `0xFF4`/`0x28D35` = A3r. |
| D1 at the 4K REC entry | CONFIRMED | `p31_D1`: `0xFC0A1520` `0x02C20DC4` and `0xFC0A1524` `0x1FA` (17 writes each, no other value); FE step `0x17511889`; D14 stock; sgc1 `0xF3120360/0xF3121360` `0x075D0000`, the same value v21 A2 writes (`p29L_A2`: `0x075D0000`, 13 writes); triple 0x17/4/0x11, window 0x49/0xD6, RC `0xFAE`/`0x498B6` = A3s. |
| D2 at the 4K REC entry | CONFIRMED | `p31_D2`: FE step `0x1AE81889` on both halves (5969 absent); transfer `0x03430DC4`/`0x27B`; D14 stock; `0xF321503C/68/70/78` = `0x00C70148/0x213F/0x1421/0x5`, byte-identical to `p29L_A2`. |
| No exception from REC start to quit; known crash after OFF only in D2 | CONFIRMED | `crash.txt` 0 in every REC and restore run. The only exception text in any `p31_*.out` is in D2, after `restore ... err=0` and `st=off`: `PC is at 0x639357b0`, the same PC as in stock `p29L_stock-20261216T182026Z.out` (known stock S-Ele NULL crash after the guard is cleared; on the camera the guard is `40+already` and never cleared). |
| Probe on stock | CONFIRMED | `verdict23 A3rL=would_apply D1=would_apply D2=would_apply`, `stores=0 st=probe_done nothing_written`. `B=would_apply` instead of the host-sim `would_refuse(mpr_ident)` is a host-sim artefact (no libmpr there), and B is not in the menu. |
| MENU not accepted after REC in QEMU | PLAUSIBLE QEMU artefact | The v22 binary with its own v22 procedure stalls the same way (`p31_v22A3r_ctl`), and on the camera v22 OFF after REC worked for A3r and A3s (`recibo-A3s`: `restored=204 ... err=0`, `restored=199 ... err=0`). Restore after REC is therefore shown in QEMU only for D2; for A3rL/D1 it is shown without REC. The fail-closed apply bounds the consequence on the camera: an incomplete restore makes the next ON refuse. |

## 5. Gate adjudication

| Run | Strict gate | Aligned gate | Adjudication |
|---|---|---|---|
| A3rL | PASS | PASS | PASS. |
| A3rLB | FAIL (12: imager event) | 2 toggle registers | Timing only. |
| D1 | PASS | `0xF3115810` toggle | PASS. |
| D1B | FAIL (63: REC-phase block, imager event, window phase) | toggles | Timing only; 401k-line window. |
| A3r control | FAIL (62) | `0xF3115810` | Timing only; register image = v22 A3r. Shows the strict gate depends on window length. |
| D2 | FAIL (47) | FAIL (47) | **Explained, accepted (below).** |

D2's 47 PAs, re-checked in the raw traces:
1. `0xF321503C/68/70/78` (4): **CONFIRMED** firmware consequence of the intended FE step. v21 A2, the only other run
   with step 6888, writes byte-identical values from the same PCs (`0x63CD4CA4/4D20/4D30/4D40`). G3 simply did not
   list them.
2. `0xF30154xx` and `0xFC0A3508..14` (about 30): **CONFIRMED** run-to-run variance, not D2. In the 20k lines before
   the 4K FE anchor, `0xFC0A3508` gets `0xFFFFFFFC` in `p29L_stock-20261216T163806Z` and `p30_A3sB`, but stays `0x0`
   in `p29L_stock-20261216T182026Z` and `p31_D2`. With the two stock runs as a noise pair, this whole group drops
   out (`qemu/gate_D2_plus_stocknoise.txt`: 16 left = groups 1 and 3).
3. Imager event `0xFC0A3970..7C`, `0xFC0A4970..7C` (=5), `0xFC0A3C04/08`, `0xFC0A4C04/08` (`0x01840184`, half of the
   usual `0x03080308`) (12): **PLAUSIBLE timing**. It occurs in every mod run at a variable offset (D2 +37k, A3r
   +85k, A3rB +136k, A2 +174k, D1 +410k, A3s +434k, A3rL +593k, A3sB +652k) and was not seen in the two stock traces
   within their traced range. Caveat: it may be a property of any moved window rather than pure timing, but it is
   already present in v22 A3r/A3s, which ran on the camera without problems, so it is not a new v23 risk.
4. `0xF3115810` (1): toggle present in every run.

Conclusion: the mod writes for D2 are exactly the two FE-step words, and every flagged register is either an
A2-identical consequence of that step or run-to-run behaviour seen elsewhere. D2 was not replicated in QEMU; I do not
consider a replicate necessary for the camera, because D2's writes are a subset of A2 (camera-run) on top of A3s
(camera-run). For future gates, G3 should add `0xF321503C/68/70/78` and the stock noise pair, and gates should
compare anchor-aligned windows (`qemu_gate_aligned_v23.py`).

## 6. Hardware risk (what QEMU cannot show)

- **A3r.** Byte-identical units to the v22 A3r that ran on the camera (apply/restore clean, C0124). Risk: none new.
- **A3rL.** Changes no timing and no geometry word. The D14 consumer is not disassembled; if D14 is ignored, A3rL
  equals A3r. D14 + D20 = 246 + 3585 = 3831 < 4096 (mask height). After OFF, the hardware register keeps `0x00F6`
  until the next 4K start (stills do not use it; the next 4K start rewrites it from the restored list). Risk: low.
- **D2.** A3s geometry and timing (camera-proven) with A2's FE step (camera-run in v21 C0111, which recorded, with
  the known band/wrap but no freeze). Expected failure mode: a band or stale area in the frame, not a freeze. Risk:
  low.
- **D1.** The only new timing combination: period 707/lead 506 (A2's, camera-run) with 3524 lines instead of A2's
  4060 (less occupancy, 83 % vs 95.6 %). A3p's frozen 801/600 pair is not reused. Failure mode: frozen live view or
  REC, recovered by a battery pull (all RAM). Risk: low to medium. It must run last, and only after the log has been
  read over USB.
- **Interpretation.** A3rL has the same geometry as A3r, so only the log (and the lines) tell them apart. D1 and D2
  have the same counts/geometry family as A3s; the log line `mode=` is the proof of which one ran.

## 7. Procedure findings (camera README)

| # | Finding | Fix in the new README |
|---|---|---|
| P1 | Build-phase README says "DFE log: usar Every start". The v22 camera load ran with DFE log = Off (`dfelog=off` in every `OG_ON` line of `recibo-A3s`), and the camera `maps=` predictions (QEMU - 1 on apply, - 2 on restore) come from that load. QEMU ran with Every start (`dfelog@243=00+set`), which explains part of the offset. DFE log only enables a console printf the owner cannot see. | Leave DFE log = Off. Expected camera `maps=` 59/59/59/57 (apply) and 15/15/15/14 (restore), stated as a forecast; units, bytes, `err=0`, `st=ok` are what matter. |
| P2 | One battery load for all modes with D1 last: a D1 freeze + battery pull would lose the log of the whole load. | USB log read (checkpoint) after D2 OFF and before D1; final read after D1 OFF. Proven harmless in the v22 load. |
| P3 | v22 load lost its first upload because v21 was still in RAM. | Battery pull before `--check`/`--run`; first on-camera check that the Mode list shows A3rL/D1/D2; first log check `tbl=ef897e38dfc051af`. |
| P4 | v22 load: several OFF/ON toggles ran with Mode = Off because the mode was chosen after ON. | Explicit order: Mod Status OFF -> choose Mode -> Mod Status ON; a choice made while ON writes nothing. |
| P5 | Commands must be run from the v23 pack folder (the runner and `leer_logs.py` load the files next to them). | `cd` into `packs/a7m3-fw404-opengate-v23` first. |
| P6 | VERIFY C2/C3 (A3rL second clip; vertical motion in D1/D2 clips) | Kept. |

## 8. Final verdict per mode (camera)

| Mode | Verdict | Condition |
|---|---|---|
| Off (stock clip) | **GO** | First clip of the load. |
| A3r (control) | **GO** | Must reproduce v22 (sx 1.021 / sy 0.958, Cb row HF about 1.3). If it does not, the session is not comparable. |
| A3rL | **GO** | Two consecutive clips. Same geometry as A3r; the log is the proof of the apply. |
| D2 | **GO, with the documented gate exception** (section 5) | The owner accepts that the strict QEMU gate failed for explained reasons. Before D1. |
| D1 | **GO, last, with a freeze plan** | Only after a USB log checkpoint following D2 OFF, and only if A3r/A3rL/D2 applied and restored cleanly and the camera behaved normally. |
| Probe | **GO (optional)** | Read-only. |
| A2 / A3 / A3s / B / A3p | Not selectable in v23 | - |

Nothing goes to the camera without the owner's explicit OK.

## 9. Files written by this review (sha256)

| file | sha256 |
|---|---|
| `packs/a7m3-fw404-opengate-v23/LEEME_FASE_D.txt` (replaced; camera README in Spanish) | `d7781dcfe5f309df7ceef86dae72039ab8c12f67b96dc22bd29d433edd9cb900` |
| `v23/review_work/LEEME_FASE_D.build_phase.txt` (verbatim copy of the replaced build-phase README) | `3d71108c89fa9bd4f2721dd7e73de4f4dad59939104776a56d89b4b5160aeb3a` (= BUILD.md 4.1) |
| `v23/review_work/review_units_v23.py` | `adac8524d19de76fab1fc3924a079876c4a526382c5072ad85c75826689fa4d1` |
| `v23/review_work/review_units_v23.out.txt` | `228c40f8f1e7aff1dd2ee1deadcbc2cbe9f16a852ce7f8d234770631b3073791` |
| `v23/review_work/review_rec_regs_v23.py` | `bafb4d5873dea8963411a5f56062910e9264b4538629433fca72f3f3339910cf` |
| `v23/review_work/review_preanchor_v23.py` | `dccbcd42acc5161ae8097a000693707e12394966917f216dacfcbfaa9c9088d3` |
| `v23/SUMMARY_ES.md` | `6d68497eacf51febc6be4fb481c229eb88c455d06986a790a594a5ecb98f479c` |
| `v23/review_work/SHA256SUMS_review.txt` | lists all of the above |

The pack's `SHA256SUMS` covers only `MLV2.TAR` and `libJit.so`, which are unchanged. The README replacement changes
no pin. This REVIEW.md is not listed in its own hash file; its sha256 is reported to the coordinator.
