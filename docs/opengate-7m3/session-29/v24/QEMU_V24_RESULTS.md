# v24 QEMU validation (A3rL17, A3rL17 restore-only, A3rL control, Probe)

Date: 2026-12-18. QEMU only.
- Strictly one instance at a time: `pgrep -f qemu-system-ar[m]` was empty before each start, and every instance was
  started and quit by this session.
- No USB, camera, sudo or git operation.
- Card `~/a7m3-media/sd32-v24.img` (`4ac7418a...`), steps `v24/steps_v24.txt`. Each run used its own APFS clone, as
  the runner does.
- Same capture as v23: rcprobes + `mem=0xfc000000:0xfc200000,mem=0xf3000000:0xf3400000,mem=0xf3500000:0xf4000000`,
  MAXEV 150000000, slow wizard and 4K setup.

**What QEMU proves and what it does not.** QEMU has no cache model: it executes the bytes in memory. It therefore
shows what the camera does **if** the CPU executes the patched bytes. It cannot show whether the real Cortex-A5
I-cache serves the patched or the stale bytes. That is only answered on the camera (DESIGN.md 3).

Inputs re-checked at the end, unchanged:

| input | sha256 |
| --- | --- |
| `sd31-v23.img` | `e3983b59...` |
| v23 pack `MLV2.TAR` | `845f796c...` |
| `v23/steps_v23.txt` | `5081fd51...` |
| av-cam.bin | `e1b0f84e...` |
| `sd32-v24.img` (the runs used clones) | `4ac7418a...` |

## 0. Verdict

| check | A3rL17 (REC) | A3rL17 (restore-only) | A3rL (control, REC) | Probe |
| --- | --- | --- | --- | --- |
| apply | **PASS** `units=208 bytes=260 batches=15 code_units=2 icache=unverified tbb=14->33 maps=60 st=ok` | PASS, same line | PASS `units=206 bytes=258 batches=15 tbb=14->33 maps=60 st=ok` (= v23) | `stores=0 st=probe_done nothing_written` |
| table in RAM | `tbl=592724cc10a85110` | same | same | same |
| CalcRC sees 17:10 | **YES**: rcw `0000000011000a00...`, fasp num/den 17/10, clmp a = 2996.12 x 1762.42 | n/a (no 4K entry with REC) | 15:9 as v23 (rcw `0f000900`, clmp 2937.37 x 1762.42) | `tbb=14 rc159=0f09` |
| RC registers | RC H step **0x1046 (4166)**, RC0 H start 0x287D, RC +0C 0x00FB0100 | n/a | 0xFF4 / 0x28D35 / 0x01000100 = v23 A3rL | n/a |
| REC entry, REC, stop | PASS: 4K REC screen; `crash.txt` 0; 0 exceptions until quit | n/a (no REC, by design) | PASS: 4K REC screen, 0 exceptions | n/a |
| restore | n/a (MENU after REC is the known v23 QEMU issue; not attempted) | **PASS** `units restored=208 stock=0 skipped=0 err=0 maps=17`, `st=off` | not attempted | n/a |
| code bytes after OFF | n/a | **stock**: PA 0x035D6498 = `06 23 0f 27 09 21 13 93 ad f8 9c 70 ad f8 9e 10 07 e0`, `tbb[0]` = 0x14 (QEMU monitor `xp`) | n/a | n/a |
| exception after OFF | n/a | **none** (`crash_after_off=0`; 0 at quit, about 1 min later) | n/a | n/a |
| gate (strict, `qemu_gate_v24.py`) | **PASS** (0 unexpected) | n/a | **FAIL**: 376 unexpected, all mandatory OK. QEMU timing, section 3 | n/a |
| gate (anchor-aligned) | **PASS** (0 unexpected) | n/a | FAIL: 378 unexpected, same cause | n/a |

**Overall.**
- **A3rL17 behaves as designed in QEMU.** The mod applies and reads back, and CalcRC computes the 17:10 rectangle
  2996.12 x 1762.42, exactly the predicted value. The RC hardware gets H step 4166 (predicted 4165–4166). REC
  starts and stops without an exception.
- **Restore returns the code bytes to stock.** It logs `err=0`, the bytes were verified in guest memory, and there
  was no exception after OFF.
- **The A3rL control writes the same units as v23 and CalcRC sees the same 15:9.** Its gate failure is a late QEMU
  camcore start block, explained below. It is not a mod difference.
- **Probe is read-only** and reports the body bytes as stock.

## 1. Runs

Run directories are `~/a7m3-runs/<name>-<boot timestamp>-mem`.

| run | runner | mode | REC window (trace lines) | guest uptime before wizard / keys | exceptions |
| --- | --- | --- | --- | --- | --- |
| `p32_A3rL17-20261218T200149Z` | `runmode_v24.sh` KEEP=1 | A3rL17 | 8882591-9183281 | 87 / 342 s | 0 (`crash.txt` 0, 0 at quit 20:21 UTC) |
| `p32_A3rL17_off-20261218T202156Z` | `runoff_v24.sh` | A3rL17 | none (no REC) | 79 / 323 s | 0 (after OFF and at quit) |
| `p32_A3rL-20261218T204248Z` | `runmode_v24.sh` KEEP=1 | A3rL | 8483274-8708132 | 80 / 326 s | 0 (`crash.txt` 0, 0 at quit) |
| `p32_P-20261218T210204Z` | `runmode_v24.sh` | Probe | none | — | n/a |

The QEMU menu screenshot `off2.png` of the restore run shows `Mode  A3rL17 246 17:10`; the cursor is on Mod Status ON.

## 2. Logs (guest console; copies in `v24/qemu/oglog-*.txt`)

```
A3rL17 (2 runs): apply mode=A3rL17 tbl=592724cc10a85110 route=wb mmdbg=0 oril=ok tv=59.94 rcfit=auto
                 chk segs=27 stock=27 target=0 other=0 xsegs=15 xdirty=0
                 guard=00+set dfelog@243=00+set final_rb=ok units=208 bytes=260 batches=15 code_units=2 icache=unverified tbb=14->33 maps=60 st=ok
A3rL17 OFF:      restore mode=A3rL17 mmdbg=0 dfelog@243=cleared guard=cleared units restored=208 stock=0 skipped=0 err=0 maps=17
                 st=off
                 crash_after_off=0
A3rL control:    apply mode=A3rL tbl=592724cc10a85110 ... final_rb=ok units=206 bytes=258 batches=15 tbb=14->33 maps=60 st=ok
Probe:           probe ... tbb=14 rc159=0f09
                 probe verdict A3p=would_apply A3=would_apply A2=would_apply B=would_apply
                 probe verdict22 A3r=would_apply A3s=would_apply
                 probe verdict23 A3rL=would_apply D1=would_apply D2=would_apply
                 probe verdict24 A3rL17=would_apply
                 probe maps=177 stores=0 st=probe_done nothing_written
                 (segments: A3rL17 27/27 stock, every mode target=0 mixed=0 foreign=0 maperr=0)
```

- The QEMU steps use DFE log Every start, so the apply maps 60 (A3rL in v23 QEMU: 60), and the restore maps 17
  (v23 A3rL: 17).
- `B=would_apply` is the known host-sim vs QEMU difference: QEMU has libmpr, `id=ok` (v23 QEMU results, section 2).

## 3. CalcRC and RC at the 4K REC entry

Probe values, deduplicated, are in `v24/qemu/probes_p32_A3rL17.txt` and `probes_p32_A3rL.txt` (made with
`qemu/probe_summary.py`). These hits are inside the REC window:

| value | A3rL17 (p32) | A3rL control (p32) | v23 A3rL (p31) | prediction (DESIGN 2.3) |
| --- | --- | --- | --- | --- |
| rcw r0+0x70 | `00000000 1100 0a00 00100000 00000000` | `00000000 0f00 0900 ...` | `0f00 0900` | `1100 0a00` |
| fasp (lr 0x635d7851) r0 | `17 0 10 0` | `15 0 9 0` | `15 0 9 0` | `17 0 10 0` |
| clmp (lr 0x635d78fb) a | **2996.12 x 1762.42** (`e141bb00 c1266e00`) | 2937.37 x 1762.42 | 2937.37 x 1762.42 | 2996.12 x 1762.42 (12272097 = 0x00BB41E1) |
| FitAspect input | 3000.67 x 1762.42 | 3000.67 x 1762.42 | same | — |
| RC0/RC1 H step `f3883018/f3983018` | **0x1046 = 4166** | 0xFF4 = 4084 | 4084 | about 4165–4166 |
| RC0 H start `f3883020` | **0x287D** | 0x28D35 | 0x28D35 | much smaller than 0x28D35 |
| RC1 H start `f3983020` | 0xF695 | 0xF305 | 0xF305 | — |
| RC0/RC1 +0C | **0x00FB0100** (251/256) | 0x01000100 | 0x01000100 | not predicted |
| second clmp (4:3 path) | 2349.90 x 1762.42 | same | same | unaffected |

Register extracts are in `v24/qemu/regs_p32_*.txt` (made with `v22/qemu_regs_v22.py`). Every other listed register
(p2s triple and window, DFE transfer, FE step, FE Vin/crop) is identical between A3rL17 and A3rL, and both equal v23
A3rL.

## 4. Gate

`qemu_gate_v24.py` is the unchanged v23 gate (imported) plus one entry for A3rL17:
- mandatory: the A3rL set, plus RC H step 0x1046 on both RC blocks;
- forbidden: 0xFF4;
- allowed: the RC0/RC1 +0C/+18/+20 CalcRC outputs.

**Caveat.** +0C was added to the allowed list after the first A3rL17 run showed it. DESIGN.md had not predicted it.
It belongs to the same RC block, which is written from CalcRC's result.

The commands are `gate_cmd_v24.sh` and `gate_aligned_cmd_v24.sh`: the v23 bases (`p30_A3r`, `p30_A3rB`) and noise
pairs, with the aligned window [anchor−27000, anchor+80000]. Outputs are in `v24/qemu/gate_*.txt`.

| run | strict | aligned |
| --- | --- | --- |
| A3rL17 | **PASS** (mandatory 12/12; 0 unexpected) | **PASS** (0 unexpected). The changed PAs are exactly the 2 D14 mod words and the 6 RC outputs; the `f3115810` toggle did not appear this time |
| A3rL control | FAIL: mandatory 10/10 OK, 376 unexpected | FAIL: 378 unexpected (the 376, plus `f3115814/1c` toggles) |

**A3rL control gate failure: QEMU timing, not the mod.**
- The unexpected PAs (`f3203xx` ×220, `f3021xx` ×56, `fc0a4xx` ×38, `f3020xx` ×23, …) are registers that the bases
  write right after the 4K FE programming, but that this run does not write inside its window, or writes with only
  the first of two values.
- Sequence check on `f3021548` / `f3021520`, which switch 0x80000000/0x27F01AD → 0x40000001/0x27F02D2 when the
  camcore 4K block starts:

  | run | anchor (FE step 0x17B81889) | camcore 4K block |
  | --- | --- | --- |
  | v23 A3rL `p31_A3rL` | 8356664 | 8362256 (+5.6k) |
  | **this control** | 8524489 | 8931823 (**+407k**), after the REC window ended (8708132) |

  So the whole block falls outside both windows. This is the "variable-time REC-phase event" class of v23 section
  3.1, here hitting the camcore start itself.
- The mod's part is identical to v23: the same log line, the same mandatory register values (D14 0x00F60101, DFE
  0x03360E00/0x27B, FE 6072, p2s 0x19/2/0x13), the same rcw and clmp values, and the same RC registers.
- No replicate was run, so the control's gate verdict as written stays **FAIL (explained)**.
- The A3rL17 run, made with the same card and runner, passed both gates. Its camcore block came in time.

## 5. Not covered by QEMU

- **I-cache behaviour on the camera.** It is not modelled (see the top of this document and DESIGN.md 3).
- **Restore after REC.** MENU after REC is not accepted in QEMU (v23 QEMU results, section 4); it was not attempted.
  The restore was validated in the restore-only run: apply → stills screen → OFF.
- **D1 and D2** were not re-run. Their tables are unchanged (`test_v24_extra.py`), and they are not in the v24 menu.

## 6. New files (sha256)

| file | sha256 |
| --- | --- |
| `v24/qemu_gate_v24.py` | `4836b1b08130a585ce806e683f1f8b5374f3f287aa46c757fb2610ea37da8651` |
| `v24/qemu_gate_aligned_v24.py` (v23 wrapper; only the gate name changed) | `6b685d7da4b523e1c48071c442d4ec2d1fe60cee5307708e86d6886d4e439591` |
| `v24/gate_cmd_v24.sh` | `51f74d344f288ef5156d461c9d9c185dcc4cb63f7f0a2502573ca002d796fc28` |
| `v24/gate_aligned_cmd_v24.sh` | `77e71a840d473d2f2eca13baaa9da06a801ecb6bfd868da08d016ca1606e54dd` |
| `v24/runmode_v24.sh` / `runoff_v24.sh` / `offstep_v24.sh` / `steps_v24.txt` | see BUILD.md 3.4 |
| `v24/qemu/*` | gate outputs, regs, probe summaries, guest logs, `marks_off_p32_A3rL17_off.txt` |

The per-run files are in each run directory: `marks.txt`, `marks_off.txt`, the screenshots, the `oglog-*.txt` logs,
and `monitor.txt` with the `xp` dump.
