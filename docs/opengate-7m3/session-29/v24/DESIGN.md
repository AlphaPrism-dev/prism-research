# opengate v24 design: A3rL17 (CalcRC 15:9 case patched to 17:10)

Date: 2026-12-18. Scope: ILCE-7M3 FW 4.04, RAM-only mod `OpenGate7M3.mod`. This document covers the design only.
For hashes and commands see `BUILD.md`; for the QEMU evidence see `QEMU_V24_RESULTS.md`.

## 1. What changes from v23

| item | v23 | v24 |
| --- | --- | --- |
| Mode menu | Off \| A3r rule triple \| A3rL mask 246 \| D1 A3s pace 707 \| D2 A3s FE 6888 \| Probe read-only | Off \| A3r rule triple \| A3rL mask 246 \| **A3rL17 246 17:10** \| Probe read-only |
| new mode | none | **A3rL17** = A3rL + 2 av-cam code bytes. Internal mode 11, mode bit 0x800, NTSC (59.94) only |
| D1 / D2 | in the menu | removed from the menu; their units stay in the tables, and Probe still reports them |
| writer tables | 857 units, 45 segments, sha `ef897e38dfc051af` | 859 units, 46 segments, sha `592724cc10a85110` |
| unit classes | 0-4 data, 5 = CalcRC `tbb[0]` | adds **6 = CLS_RCCODE**: the two imm8 bytes of the CalcRC 15:9 case body |
| Probe | `tbb=` | adds `rc159=<num><den>` (data-side read of the two body bytes) and a `probe verdict24 A3rL17=...` line |

**Menu label deviation.** The requested label was `A3rL17 mask 246 17:10`, which is 21 bytes. The SMNU packer
(`tools/pack_mod_v2.py`, line 72) allows at most 17 ASCII bytes per option, so the label is `A3rL17 246 17:10`
(16 bytes).

A3r, A3rL, A3s, A3, A3p, A2, B, D1 and D2 are unchanged. Their units, segments and pages are identical to the v23 plan
JSON; `test_v24_extra.py::V24Tables::test_v23_modes_unchanged` checks this.

## 2. The patch

### 2.1 Site (verified against av-cam.bin `e1b0f84e...`)

File offset = VA − 0x635C6000. PA = VA − 0x60000000.

The CalcRC aspect switch is at 0x635D642A: `cmp r3,#6 ; bhi ; tbb [pc,r3]`. Its table at 0x635D6432 is
`14 1b 0e 24 2d 33 3c`. v21 and later write `tbb[0]` 0x14 → 0x33 (class 5), so the 16:9 case jumps into the
**15:9 case body**, case 5, at 0x635D6432 + 2·0x33 = 0x635D6498:

```
635d6498  06 23        movs   r3, #6
635d649a  0f 27        movs   r7, #0xf      <- imm8 byte at VA 0x635D649A / PA 0x035D649A: 0x0F -> 0x11
635d649c  09 21        movs   r1, #9        <- imm8 byte at VA 0x635D649C / PA 0x035D649C: 0x09 -> 0x0A
635d649e  13 93        str    r3, [sp, #0x4c]
635d64a0  ad f8 9c 70  strh.w r7, [sp, #0x9c]   (aspect numerator)
635d64a4  ad f8 9e 10  strh.w r1, [sp, #0x9e]   (aspect denominator)
635d64a8  07 e0        b      0x635d64ba
```

Thumb T1 `MOVS Rd,#imm8` is encoded as `0x2000 | Rd<<8 | imm8`. The imm8 is the low (first, little-endian) byte of
the halfword, so only the immediate changes: `270F` → `2711` (movs r7,#17) and `2109` → `210A` (movs r1,#10).

### 2.2 Reachability and exclusivity (static, whole av-cam)

- **Branches into the body.** No B, Bcc, CBZ/CBNZ, B.W, BL or BLX target lies in 0x635D6498..0x635D64A8.
  No 32-bit literal points there.
- **Jump tables.** All 2427 tbb/tbh instructions were scanned. Only entry 5 of the tbb at 0x635D642E reaches the body,
  and it reaches the body's first instruction. Two other entries (139 and 144) also point at it, but they lie beyond
  the `cmp #6` bound and cannot be taken.
- **Who executes the body.** Only the 15:9 case: native index 5, or index 0 when the mod's `tbb[0]` = 0x33 is in place.
  A3rL17 always writes `tbb[0]` too. A native 15:9 request (index 5) would also get 17:10 while the patch is live.
  [inference] The 7M3 4K movie path selects index 0 (QEMU `aspect=0`), so this has no effect there.
- **Flags.** The body's flag results are overwritten (`tst` at 0x635D64C6) before any use. N and Z are the same
  for every candidate immediate: all are positive and non-zero.
- **The aspect id** (r3 = 6, stored at sp+0x4c) is never read (lines/static_resizer.md), and it is unchanged anyway.

### 2.3 Arithmetic (QEMU Q12 values from the v23 A3rL run `p31_A3rL-20261217T214000Z`)

FitAspect input (A3r/A3rL): W = 0x00BB8AA4 (3000.67), H = 0x006E26C1 (1762.42). FitAspect keeps the full height when
floor(H·num/den) ≤ W:

| num:den | floor(H·num/den) | result rectangle | QEMU |
| --- | --- | --- | --- |
| 15:9 (A3rL) | 0x00B795EC = 2937.37 | 2937.37 x 1762.42 | logged in p31_A3rL (clmp `a`) |
| **17:10 (A3rL17)** | 12272097 = **2996.12** | **2996.12 x 1762.42**, still ≤ W, full height kept | predicted |
| 17:9 (torn store) | > W | width-limited (3000.67 x 1588.6) | not reachable in normal order, see 3.3 |

**Predicted probe values** at the 4K REC entry (rcprobes):
- `rcw` (0x635d6ad8, deref r0+0x70): `00000000 1100 0a00 00100000 00000000` (num 0x0011, den 0x000A).
  A3rL has `0f00 0900`.
- `fasp` (lr 0x635d7851) r0: `17 0 10 0`.
- `clmp` (lr 0x635d78fb) `a` = 2996.12 x 1762.42.

**RC H step** (≈ proportional to a.W): stock 4172 (a.W 3000.67), A3r/A3rL 4084, A3s 4014. Prediction for A3rL17:
about 4165–4166. RC0 H start: much smaller than A3rL's 0x28D35. These two are predictions only; the QEMU run gives the
real values.

**QEMU result** (QEMU_V24_RESULTS.md section 3): rcw `1100 0a00`, fasp 17/10, clmp a = 2996.12 x 1762.42, RC H step
0x1046 = 4166, RC0 H start 0x287D. All match the predictions. RC +0C also changed (0x01000100 → 0x00FB0100); that
was not predicted. QEMU executes the patched bytes directly, so these values show the D-side outcome only.

**SIFT prediction** (clip-vs-stock scale, model calibrated on the A3rL camera measurement):
- Model: sx = 3000.67/a.W, sy = 1687.87/1762.42 = 0.9577. For A3rL this gives 1.02155 / 0.9577; measured was
  1.0198 / 0.9562, a ratio of 0.99829 / 0.99843.
- **A3rL17 (patch applied):** sx = 3000.67/2996.12 = 1.0015 → calibrated **sx ≈ 1.000**, **sy ≈ 0.956** (unchanged).
  In words: the same vertical gain as A3rL, and the horizontal field returns to stock width, so the sides lost in
  A3rL come back.
- **A3rL17 ignored by the camera** (stale I-cache): identical to A3rL, sx ≈ 1.020, sy ≈ 0.956.
- **Torn 17:9** (theoretical): width-limited, model sx ≈ 1.00 and sy = 1687.87/1588.6 ≈ 1.06, i.e. less vertical
  field than even stock 16:9. It would show as an obviously different crop.

## 3. I-cache analysis and GO decision

### 3.1 How the bytes are written

The v23 writer (unchanged in v24) uses `/dev/mem` without O_SYNC, which gives a Normal write-back write-allocate
shareable mapping. It maps one page per batch, stores bytes, issues dmb, and reads every unit back. The two bytes
share page 0x035D6000 with the `tbb` unit, so the A3rL17 map count equals A3rL's: apply 60, restore 17, in both
host sim and Unicorn.

- **D-side.** The SCU keeps the D-caches of the 4 Cortex-A5 cores coherent. PL310 is the shared L2. Readback
  verifies the D-side value.
- **I-side.** The mod does **not** maintain the av-cam I-cache: there is no ICIMVAU/ICIALLU on the av-cam VA, and no
  clean to PoU of that line on the cores. This repo has no proven path to do so:
  - the libmpr `cacheflush` syscall works by caller VA and is unreliable for another mapping's VA (VIPT aliasing,
    r3-coherent-write REPORT/VERIFY);
  - the E0203 kernel-module approach is an a6400 artefact and is not part of this mod.
  v24 adds no I-cache path.
- **Log.** The existing in-code reporting applies. The body (PA 0x035D6498, 18 bytes) was added to `OG_AV_CODE`,
  so the apply line ends with `code_units=2 icache=unverified`, as Mode B's code units do.

### 3.2 What the CPU can execute

The Cortex-A5 I-cache is not coherent with D-side stores. A core fetches the body either from a still-valid I-cache
line (the old bytes) or from a line it refills after eviction. A refill from L2/memory gets the new bytes, provided the
dirty D-line has reached the point of unification. That is not guaranteed while the line sits dirty in the writer
core's L1 D-cache.

The window 0x635D6480–0x635D649F holds both bytes in one 32-byte line, so a refill sees both new bytes at once, unless
a refill happens between the two stores. Every mix of old and new bytes is a valid instruction stream with the same
length, registers and flags (checked in `test_v24_extra.py::test_body_decode_every_byte_mix`):

| num byte | den byte | executed | effect |
| --- | --- | --- | --- |
| 0x0F | 0x09 | 15:9 | = A3rL (patch ignored) |
| 0x11 | 0x0A | 17:10 | intended |
| 0x11 | 0x09 | 17:9 | width-limited crop (only if a refill falls between the two apply stores, or between the two restore stores) |
| 0x0F | 0x0A | 15:10 = 3:2 | **not reachable**: apply writes num then den (PA order); restore and rollback write den then num (reverse) |

All of these are firmware-native FitAspect ratio classes: 15:9, 17:10 and 3:2 are table cases, and 17:9 is the same
arithmetic. A wrong mix gives a different crop rectangle, not an invalid instruction, a bad branch or a bad address.
No mix can crash the CPU or corrupt memory.

### 3.3 Bounded worst cases

1. **The camera ignores the patch.** The I-cache keeps the old line, so the clip is A3rL. This is the accepted
   worst case. SIFT tells it apart (sx 1.020 instead of 1.000).
2. **Different behaviour per core or per clip.** Each core has its own I-cache, so one clip may be 17:10 and the next
   15:9. Report each clip separately.
3. **Stale 17:10 after OFF.** After restore, the bytes in memory are stock (verified by readback), but an I-cache line
   may still hold 17:10 until it is evicted. A later A3rL clip in the same battery load could then be framed 17:10.
   This is why the protocol records the A3rL comparison clip before the first A3rL17 clip, and why the confirmation
   block's A3rL clips are judged by SIFT, not assumed. Pulling the battery clears it.
4. **Torn 17:9.** This needs an I-line refill exactly between two stores a few instructions apart. It is very unlikely,
   and if it occurred it would be a crop change that SIFT shows clearly.

The writer's other safety properties are unchanged:
- check-before-write over all segments, including the new 18-byte body segment;
- refused_not_stock / refused_mixed on foreign bytes or leftovers (tested with torn body images, A3rL and A3rL17
  leftovers);
- readback with rollback;
- restore that skips foreign bytes and keeps the mode held.

### 3.4 Ordering

Class 6 sorts after class 5, so the table order ends `... tbb (0x035D6432), num (0x035D649A), den (0x035D649C)`.
- Apply writes these three last.
- Restore and rollback run in reverse, so den, num and tbb come first.

**Was another order safer?** If the body were written before `tbb`, the body would change while case 5 is still only
natively reachable, and the tear exposure would be the same. The requested "written last, restored first" order was
therefore kept. With RC fit = Stock 16:9, classes 5 and 6 are both skipped (`unit_on`), so the body is never written
without the `tbb` redirect it is meant for.

### 3.5 Decision

**GO**, within the stated acceptance (the worst case is that the camera ignores the patch). Every reachable state
decodes to valid code with a firmware-native ratio. The bytes are written and restored with readback. The I-cache
outcome is **not proven** by QEMU, which has no cache model: QEMU executes from memory and shows the effect of the
D-side value only. The camera test decides it, using the clips and SIFT.

## 4. Code changes (summary; full diff `v24.diff`)

**`tools/research/opengate_7m3_plan.py`**
- `WRITER_MODES`: D1/D2 `menu: None`; adds `A3rL17` (menu 3, bit 0x800).
- `CLS_RCCODE = 6` and `RCBODY_*` constants.
- `rcbody_blocks()` fails closed. It raises unless:
  - the stock body bytes and the three Thumb movs decode exactly;
  - tbb case 5 → body start, and no case enters mid-body;
  - only the two imm8 bytes differ;
  - 15:9 < num:den and floor(H·num/den) ≤ W with the QEMU Q12 values.
- `writer_blocks`: A3rL17 = A3rL rule targets + the body block (class 6, max width 1).
- `writer_tables`:
  - checks that class-6 units are exactly the two A3rL17 bytes;
  - checks that A3rL17 = A3rL + those two units;
  - adds the body to `code`, and a `v24` JSON block.
- `rcfit_predict` aspect override 17/10.
- Header comments and `OG_CLS_RCCODE`, `OG_RCCODE_NUM_PA`, `OG_RCCODE_DEN_PA`.

**`mods/opengate_7m3/opengate_7m3.c`**
- `OG_MODE_A3RL17 = 11`, `OG_N_MODES = 12`, `mode_bit` 0x800.
- `menu_mode` map {Off, A3r, A3rL, A3rL17, Probe}.
- `ntsc_only` and the A3-family lists.
- `unit_on` skips classes 5 and 6 without RC fit Auto.
- `lb_mode` rows widened from 5 to 7 bytes.
- Probe: 10 passes, a `verdict24` line, and `rc159=`.

**`mods/opengate_7m3/build_macos.sh`**: the menu string.

The libmpr header is unchanged.
