# v22 QEMU validation (A3r, A3s, A3 control) at the 4K24 REC entry

Date: 2026-12-16. QEMU only, one instance at a time (checked with `pgrep` before each start; every instance was
started and quit by this session). No USB, camera, sudo or git operation. No input file was modified: the card
`~/a7m3-media/sd30-v22.img` still hashes `4e326abf5fd0bc06bddfe4fb9ef8db8d5d2a849eef8b129f65263dc56a1183b8`, and
`steps_v22.txt` still hashes `db2165e89bbb9d21e944ebd0d6e2cae3ec94ee9c44000b33b2f03c537df6b2ce`. Each run used
its own APFS clone of the card (`~/a7m3-media/<name>-og-run.img`), as `runmode3.sh` does.

## 0. Verdict

| Check (VERIFY.md section 4) | A3r | A3s | A3 control |
| --- | --- | --- | --- |
| apply log | PASS: `units=204 bytes=254 tbb=14->33 maps=60 final_rb=ok st=ok` | PASS: `units=199 bytes=221 tbb=14->33 maps=58 final_rb=ok st=ok` | PASS: `units=204 bytes=254 tbb=14->33 maps=60 final_rb=ok st=ok` |
| restore (OFF in stills) | PASS (rerun A3rB): `restored=204 stock=0 skipped=0 err=0 maps=17` | PASS (rerun A3sB): `restored=199 stock=0 skipped=0 err=0 maps=16` | PASS: `restored=204 stock=0 skipped=0 err=0 maps=17` |
| p2s triple `0xFC0883B4/841C/8424` | PASS: 0x19 / 2 / 19 (0x13) | PASS: stock 0x17 / 4 / 17 (0x11) | PASS: 0x1B / 0 / 21 (0x15), = v21 A3 |
| p2s window `0xFC0885FC/8604` | PASS: 0x2B / 0xF4 | PASS: 0x49 / 0xD6 | PASS: 0x2B / 0xF4 |
| FE (both halves) | PASS: in 3540, step 6072 | PASS: in 3480, step 5969 | PASS: in 3540, step 6072 |
| RC H step / RC0 H start | PASS: 4084 / 0x28D35 | 4014 / 0x498B6 (consistent with the model, see 2) | PASS: 4084 / 0x28D35 |
| DFE transfer `0xFC0A1520` / lead `1524` | 822/3584 (= v21 A3) / 635 | PASS: 835/3524 (period stock, 3524 lines) / 635 | 822/3584 / 635 |
| setdiff vs v21 A3 | PASS: only the three triple values among programmed registers (two independent runs); rest is run-to-run noise | expected geometry diffs only (section 4) | PASS: no programmed register differs; noise only |
| REC entry, REC, stop | PASS (REC screen, `crash.txt` = 0) | PASS (`crash.txt` = 0) | PASS (`crash.txt` = 0) |
| after OFF | known stock S-Ele NULL crash, PC `0x639357b0` (Guard 0x40 cleared by OFF; see 3) | same | same |

Overall: v22 programs exactly what BUILD.md and VERIFY.md predict, A3 is register-identical to v21 A3, A3r differs
from v21 A3 only in the three triple bytes, and all three modes apply, record and restore cleanly. The only
event after OFF is the already-known stock crash, which QEMU shows whenever Guard 0x40 is not set.

## 1. Runs

All with `v22/runmode4.sh` (section 6), card `sd30-v22`, steps `v22/steps_v22.txt`, the same capture as the p29L
runs: `rcprobes.txt` + `mem=0xfc000000:0xfc200000,mem=0xf3000000:0xf3400000,mem=0xf3500000:0xf4000000`,
`MAXEV=150000000` (never reached). The p29L capture options were reconstructed from `qemu_resizer_diff.md` section 1
and checked against the PA ranges and probe ids present in `p29L_A3-20261216T180125Z-mem/trace.jsonl`.
All s3.png screens show XAVC S 4K / 24p 60M.

| run id (`~/a7m3-runs/`) | mode (menu label) | REC window (trace lines) | guest uptime before wizard / keys | crash after REC | OFF |
| --- | --- | --- | --- | --- | --- |
| `p30_A3r-20261216T194329Z` | A3r ("A3r rule triple") | 7101254-7268787 | 64 / 276 s | 0 | log lost (see 3) |
| `p30_A3s-20261216T200540Z` | A3s ("A3s +88 4K triple") | 7776376-8073431 | 74 / 306 s | 0 | not done (menu did not appear, see 3) |
| `p30_A3-20261216T202805Z` | A3 ("A3 823+148 NTSC") | 6478420-6611365 | 68 / 271 s | 0 | restore logged |
| `p30_A3rB-20261216T205241Z` | A3r, rerun | 6327524-6479266 | 71 / 258 s | 0 | restore logged |
| `p30_A3sB-20261216T211405Z` | A3s, rerun | 6446525-6606614 | 61 / 258 s | 0 | restore logged |

Reference captures: stock `p29L_stock-20261216T182026Z-mem`, v21 A3 `p29L_A3-20261216T180125Z-mem`.

## 2. Register table (values written inside the REC window)

The p2s sensor-bank addresses carry the 4K register image interleaved with another image (0x2E / 0x36, and
0x1A at `0x0012`), rewritten every few thousand trace lines. The table lists the 4K-image value.

| PA | meaning | stock p29L | v21 A3 p29L | v22 A3 | v22 A3r (both runs) | v22 A3s (both runs) |
| --- | --- | --- | --- | --- | --- | --- |
| `0xFC0883B4` | sensor 0x0012 | **0x17** | 0x1B | 0x1B | **0x19** | 0x17 |
| `0xFC08841C` | sensor 0x002C | **4** | 0 | 0 | **2** | 4 |
| `0xFC088424` | sensor 0x002E | **17 (0x11)** | 21 (0x15) | 21 | **19 (0x13)** | 17 |
| `0xFC0885FC` | window lo | 0x75 | 0x2B | 0x2B | 0x2B | **0x49** |
| `0xFC088604` | window hi | 0xAA | 0xF4 | 0xF4 | 0xF4 | **0xD6** |
| `0xFC0A1520` | transfer hi/lo | 835/3436 | 822/3584 | 822/3584 | 822/3584 | **835/3524** |
| `0xFC0A1524` | transfer lead | 635 | 635 | 635 | 635 | 635 |
| `0xF3011204/08`, `0xF3111204/08` | FE V in / crop (H 3096) | 3392 | 3540 | 3540 | 3540 | **3480** |
| `0xF3011210`, `0xF3111210` | FE V step / H step | 5818/6281 | 6072/6281 | 6072/6281 | 6072/6281 | **5969**/6281 |
| `0xF388300C`, `0xF398300C` | RC +0C | 251/256 | 256/256 | 256/256 | 256/256 | 256/256 |
| `0xF3883018`, `0xF3983018` | RC H step | 4172 | 4084 | 4084 | 4084 | **4014** |
| `0xF388301C`, `0xF398301C` | RC +1C | 5818 | 5818 | 5818 | 5818 | 5818 |
| `0xF3883020` | RC0 H start (Q12 FE px) | 0 | 0x28D35 (40.83) | 0x28D35 | 0x28D35 | **0x498B6 (73.18)** |
| `0xF3983020` | RC1 H start | 0xFB30 | 0xF305 | 0xF305 | 0xF305 | **0xF06E** |
| clmp probe, last before window end | ClampToSmaller rect (raw Q12 words) | 2251.24 x 1688.43 | 2349.90 x 1762.42 | 2349.90 x 1762.42 | 2349.90 x 1762.42 | **2309.74 x 1732.31** |

The stock run confirms the inferred addresses: `0xFC0883B4` = 0x17, `0xFC08841C` = 4, `0xFC088424` = 0x11, all
written by `pc=0x637b0426` (the p2s writer), so VERIFY.md's address inference for 0x002C/0x002E is correct.

A3s against the BUILD.md predictions:
- window 0x49 / 0xD6, FE in/crop 3480, FE V step 5969, triple untouched (stock 0x17/4/17): all as predicted;
- transfer: the register holds 835 (period-1 encoding: v21/v22 A3 period 823 is written as 822, stock 836 as 835),
  so the period is stock 836, lead 635; the low half is 3524 = the predicted transfer line count;
- RC: the clmp height is 1732.31 (model 1731.6, +0.04 %). The RC H step 4014 gives the width
  3000.7 x 4014/4172 = 2887.1 (model 2886.1). Predicted SIFT factors: sx = 4172/4014 = 1.039,
  sy = 1688.43/1732.31 = 0.975, as BUILD.md (1.040 / 0.975). The RC0 H start 73.2 FE px matches
  (3000.7 - 2887.1) sensor px x 2016/3096 = 74.0 to within one Q12 rounding of the half-unit inset.

A3 and A3r: FE step 6072, input 3540, RC H step 4084, H start and clmp rect are identical to v21 A3, as required.

## 3. Restore and the crash after OFF

Restore lines (`offstep_v22.sh`, raw from the guest console):

```
p30_A3:   restore mode=A3 mmdbg=0 dfelog@243=cleared guard=cleared units restored=204 stock=0 skipped=0 err=0 maps=17
p30_A3rB: restore mode=A3r mmdbg=0 dfelog@243=cleared guard=cleared units restored=204 stock=0 skipped=0 err=0 maps=17
p30_A3sB: restore mode=A3s mmdbg=0 dfelog@243=cleared guard=cleared units restored=199 stock=0 skipped=0 err=0 maps=16
          st=off   (all three)
```

About 1 s after every OFF the guest enters the exception monitor:
`Unhandled fault: page domain fault (0x81b) at 0x00000000`, `PC is at 0x639357b0`, process `liro-kliro_101`.
This is the known "S-Ele NULL 0x639357b0 (no guard)" crash: the same PC appears in the stock runs
`p29L_stock-20261216T182026Z`, `p29stock-20261216T003332Z` and the dev run `p29dev-20261216T005542Z`
(`../../sesion-28/FASE_C_RESULTS.md`, `../QEMU_MMIO_RESULTS.md`). OFF clears Guard 0x40 (`guard=cleared` in the
log; the guard byte is restored to its original 0x00), so QEMU returns to the stock no-guard state and the
crash follows, exactly as in stock. It is a QEMU stock behaviour, not a v22 effect.

Because the console stops at that crash, `oglog.sh` after OFF is too late. In `p30_A3r` the log could not be read
(the guest was already in the exception monitor). `offstep_v22.sh` therefore puts a guest-side waiter on the console
before pressing Enter; it prints the log tail as soon as the restore line exists. The reruns A3rB/A3sB were done
for this. Indirect evidence for `p30_A3r` as well: after OFF the firmware reprogrammed the stock values
(`0xFC0883B4` 0x17, `0xFC08841C` 4, `0xFC088424` 0x11, window 0x75, FE step 5818 at trace line 8532493, transfer
835/3436 at 8533407).

`p30_A3s` OFF: the first MENU press 51 s after REC stop showed no menu (live view without OSD; `off1.png`). The
four Down + Enter then produced a "This operation or setting not available: Shoot Mode / Movie Program Auto"
dialog (`off2.png`). After dismissing it, MENU and DISP showed nothing more (`off3`-`off5`, `chk1`-`chk4`), while
the guest console still answered (`oglog-mid.txt`: no OFF and no new mod line). The cause was not found. That
attempt was stopped and QEMU quit without crash. In all later runs MENU was pressed 90-110 s after REC stop, and
the menu appeared each time. The A3r stop screenshot also shows no OSD, so the post-REC OSD gap is a QEMU
timing effect and not related to the mode. The mod is unaffected: the guest log showed no foreign write and no
restore.

## 4. setdiff against v21 A3 (`p29L_A3-20261216T180125Z-mem`)

Built with `lines/mmio_diff3.py` (base = v21 A3) and `lines/setdiff.py`. Outputs are in `v22/qemu/`. The same
filters apply (AIF, evsel, fopd, sgc1, unmodelled, ccnr). Note that `setdiff.py` compares only the first 32
distinct values of each PA (`seq[:32]` in the JSON).

**A3 control (`setdiff_v22_A3.txt`, 21 lines): no programmed register differs.** Every line is run-to-run
noise:
- per-scene curves `0xF30145F0/F8`;
- buffer addresses `0xF30313F4`;
- RC core counters `0xF388/0xF398 00xx` (only-base: the v21 window is longer);
- frame counter `0xF3030110`;
- `0xF3000038/0xF3100038` toggles;
- AE-like `0xF3215xxx`;
- a later REC-phase event that the v21 window ends before: `0xF3021564` = 0x1180001 and imager
  `0xFC0A5F00/6F00` = 0x58585800.

These same values appear in the stock run and in every v22 run. No p2s, FE resizer, RC pbl or DFE timing PA
differs.

**A3r (`setdiff_v22_A3r.txt` and rerun `setdiff_v22_A3rB.txt`, 15 lines each).** The only programmed differences
are the three triple values:

```
fc0883b4 p2s | only-base: 1b(0/27) | only-mode: 19(0/25)
fc08841c p2s | only-base:  | only-mode: 2(0/2)
fc088424 p2s | only-base:  | only-mode: 13(0/19)
```

The remaining lines are the same noise classes as the A3 control. Two lines appear in only one A3r run:
- `fc08856c p2s only-mode 1`. This is a p2s handshake register that cycles 0/1/2/3/0x81. Value 1 also occurs in
  the v22 A3 control window, so it is noise.
- `f3013010 campig only-mode 1`. This is one write of 1 by the per-frame live-view FE setup (pc `0x63cd38a6`) in
  the last live-view frame before the 4K switch. It occurs once in `p30_A3r` and once in `p30_A3s`, but **not** in
  the A3r rerun `p30_A3rB`, the A3s rerun, the A3 control, v21 A3, v21 A2 or stock. It is therefore a
  transition-timing race [inference: probably a last-frame or stop flag], not a mode effect.

So A3r differs from v21 A3 only in the three triple values, in both independent runs.

**A3s (`setdiff_v22_A3s.txt` 224 lines, rerun `setdiff_v22_A3sB.txt` 183 lines).** These are the expected geometry
changes, all of them proportional:
- FE 3540 -> 3480 and step 6072 -> 5969;
- RC H step 4084 -> 4014 and H start;
- p2s 0x0012/0x002C/0x002E back to stock and window 0x2B/0xF4 -> 0x49/0xD6;
- transfer 822/3584 -> 835/3524 and `0xFC0A1564` 3584 -> 3524;
- receiver/imager/FE-input/grid line counts in `0xFC0Axxxx`, `0xF300xxxx`, `0xF310xxxx`, `0xF302xxxx`.

The A3s-vs-A3sB comparison (`setdiff_A3sB_vs_A3s.txt`, 45 lines) shows only window-phase differences. The first A3s
window started about 32k lines before the 4K switch and so caught live-view-image writes: p2s `0x0380..0x03AC`
stock bytes, values 924/926/231 in camcore/imager/f3203, and `f3013010` = 1. No 4K-image value differs between the
two A3s runs.

## 5. Raw evidence excerpts

Apply (`p30_A3r-...-mem/oglog-on.txt`):
```
OG_ON rsn=1 mode=A3r guard=on dfelog=every pal=refuse rcfit=auto held=0 mpr=077fa000 id=ok sites=SSSSSSSSSSSSSSSSSS
 apply mode=A3r tbl=193e4dcd72743b56 route=wb mmdbg=0 oril=ok tv=59.94 rcfit=auto
 chk segs=26 stock=26 target=0 other=0 xsegs=15 xdirty=0
 wr pg=046f0000 n=3 rb=ok
 guard=00+set dfelog@243=00+set final_rb=ok units=204 bytes=254 batches=15 tbb=14->33 maps=60 st=ok
```
Apply A3s (`p30_A3s`, identical in `p30_A3sB`):
```
 apply mode=A3s tbl=193e4dcd72743b56 route=wb mmdbg=0 oril=ok tv=59.94 rcfit=auto
 guard=00+set dfelog@243=00+set final_rb=ok units=199 bytes=221 batches=14 tbb=14->33 maps=58 st=ok
```
Apply A3 control (`p30_A3`):
```
 apply mode=A3 tbl=193e4dcd72743b56 route=wb mmdbg=0 oril=ok tv=59.94 rcfit=auto
 guard=00+set dfelog@243=00+set final_rb=ok units=204 bytes=254 batches=15 tbb=14->33 maps=60 st=ok
```
The writer table id `193e4dcd72743b56` equals BUILD.md's v22 writer table. v21 A3 logged `cd1750f25a41f2ec`.

p2s writes in the REC window, stock vs A3r (trace lines, `pc=0x637b0426`):
```
stock  5191583 fc0883b4=0x17  5191609 fc08841c=0x4  5191611 fc088424=0x11  5191729 fc0885fc=0x0 ... 0x75
A3r    fc0883b4 {0x2e,0x1a,0x19}  fc08841c {0x36,0x0,0x2}  fc088424 {0x36,0x15,0x13}  fc0885fc {0x0,0x2b}  fc088604 {0x0,0xf4}
```
Crash after OFF (`p30_A3r-20261216T194329Z.out`, identical PC in all OFF runs):
```
[  388.735598] Unhandled fault: page domain fault (0x81b) at 0x00000000
[  388.736263] PC is at 0x639357b0
[  388.736644] Process liro-kliro_101 (pid: 234, stack limit = 0x6092c128)
```

## 6. New files (sha256)

| file | sha256 |
| --- | --- |
| `v22/runmode4.sh` | `57ad0c79769881a3aa5e9d32b0f8e9f15be8fe351c97d3867792ddbb6a6227c5` |
| `v22/offstep_v22.sh` | `2e4d4eeb7064bf02125ee723645e59d04f4db0675ee574ea79be72caa633c09a` |
| `v22/qemu_regs_v22.py` | `ca732fc2250ae4ced7fe2ad67c73846d93ecd9834173b875ee9da8939e3caf23` |
| `v22/qemu/setdiff_v22_A3.txt` | `ae2d173448113dfc044eee0b0de76f2b5c6680c05fb4d719fff78cb06d21e831` |
| `v22/qemu/setdiff_v22_A3r.txt` | `78235d4a5017b5b33e23a4eb5cd211f789543eea73a62380fa214e7978dcd23f` |
| `v22/qemu/setdiff_v22_A3rB.txt` | `0a230a57a48916a198a2c375be16c968524d4449c9937190dbcfe41a3b42c456` |
| `v22/qemu/setdiff_v22_A3s.txt` | `27b0324c4a44657a5f89ae23a9c176014b98b0020eb597c8be445a154b7b4059` |
| `v22/qemu/setdiff_v22_A3sB.txt` | `8a0f10accdb1bc348c07946b5c843a427daef31fb3490258beaddda0aace73fe` |
| `v22/qemu/setdiff_A3sB_vs_A3s.txt` | `61740a0478ff49b1c8f61ca7f4b50b553f7427413c6853d07c471d9fe5e53484` |
| `v22/qemu/diff_v22.json` | `434bbcf8c864d5725764c2d8162ab058a19dfac76c9517a5dffee7e84375edec` |
| `v22/qemu/diff_v22B.json` | `7f77d94167eeabfbacbd51a8f889b3bb40d3216e92c7d92d1bfe47b858c102ef` |
| `v22/qemu/diff_v22_s.json` | `716b4f977c18819b0bb0a524c809f05336d43b0a25702be5a7bbcd31c55bf14d` |
| `v22/qemu/regs_*.txt` (7 files) | see `shasum -a 256 v22/qemu/regs_*` |

How `runmode4.sh` differs from `runmode_v22.sh` (itself `lines/runmode3.sh` with the v22 Enter counts A3 = 1,
A3r = 2, A3s = 3):
- default `CARD=sd30-v22` and `STEPSRC=../../sesion-29/v22/steps_v22.txt`;
- default `EXTRAP` = the p29L capture and `MAXEV=150000000`;
- `KEEP=1` skips the final quit, so OFF can be driven by screenshot.

The originals (`lines/runmode3.sh`, helpers, `runmode_v22.sh`) were not edited. `boot28og.sh` wrote its usual
per-run copies `sesion-28/qemu/steps_og-p30_*.txt`.

## 7. Notes for the camera step

- The QEMU no-guard crash after OFF is the stock QEMU behaviour (section 3). On hardware, CAMERA_V21_RESULTS.md
  records a clean v21 OFF in stills (`restore mode=A3 units restored=204 ... err=0`). VERIFY.md section 5 item 1
  still applies.
- In QEMU, press MENU no sooner than about 90 s (wall clock) after REC stop with the broad capture. Use
  `offstep_v22.sh` to capture the restore line before the stock crash.
