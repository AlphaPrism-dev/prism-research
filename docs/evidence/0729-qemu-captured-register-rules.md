# E0729 — Captured-register rules at exact offsets retire 35 unmodelled pairs

Date: 2026-11-26. Lead L0170.

This record covers one emulator change: exact-offset rules for the captured registers behind
35 of those 41 pairs (29 addresses, 20 words), whose values were observed on an ILCE-6100,
built from a no-lens snapshot and the guest's own read/write order. This record does not claim
any physical camera result.

## Observation

- Before the change the baseline boot listed 41 distinct unmodelled `(read|write, address)`
  pairs in 34 addresses, and reached sequencer step 42 of 43 with `0x897F` and 0 mismatches.
- A read-only register capture from an ILCE-6100 (kernel 3.0.27 build scm-354, idle USB mass
  storage; the emulated firmware is an ILCE-6400, kernel build scm-348) observed a value for
  every one of those pairs. The capture file is private and is not in the repository.
- The values are post-init observations, not reset values. The lens window was captured with
  no lens (all bytes `0xFF`); the attached-lens state is not modelled.

## Change

All edits are in `qemu-a6400/qemu-overlay/hw/arm/sony_a6400.c`:
- **New rule kinds:** `CXD90045_F292_CONST` returns the captured constant and
  `CXD90045_F292_RFI` reads back the guest's writes but starts at the captured post-init value.
  The existing `ZERO`, `RF` and `WO` kinds are unchanged.
- **Smallest windows:** each window holds only the listed words; an unlisted offset in a mapped
  window still logs through the same `<name>.unmodelled` format and offset base, so mapping
  does not silence anything.
- **Lens `0xF6000000..0x10`:** five `CONST` words, all `0xFFFFFFFF` (no lens).
- **eMMC0 `0xF0304000`:** `+0x100`, `+0x108`, `+0x158`, `+0x204`, `+0x208`, `+0x244` and
  `+0x4FC` are `RFI`; `+0x10C` is `CONST` (`0x008000F7`).
- **`+0x124` is not modelled:** in a trial boot that used its captured post-init value
  `0x01000200` as the initial read, the final state was never reached; the cause was not
  established. No other value was observed, so the offset stays counted as unmodelled.
- **Read-only status:** `0xF2404010`/`0xF2404110` = 0, `0xF2404210` = 1, `0xF2900030` =
  `0x008E56FC`, `0xF29320C0` = 0; these exact 4-byte windows sit above the existing TPU and
  f292 page models.
- **Write-then-read-back words:** SIRCS `0xF2400000` (`0x654C`) and AudioIp `0xF3428000`
  (`0x1000`) are `RFI`.
- **Not modelled:** the four `0xF2401xxx` I2C reads stay with the existing `cxd90045-i2c`
  model (L0036). That page is not overlaid because its config writes drive the `+0x1038`
  status handshake.
- **Property:** `captured-regs` defaults on; `captured-regs=off` skips the whole block for a
  control boot.

## Modelled values (observed on ILCE-6100, idle)

| Address | Value | Rule |
| --- | --- | --- |
| `0xF6000000` +0x00/+0x04/+0x08/+0x0C/+0x10 | `0xFFFFFFFF` | constant |
| `0xF0304100` | 7 | read-back, initial 7 |
| `0xF0304108` | `0x0E010000` | read-back, initial captured |
| `0xF030410C` | `0x008000F7` | constant |
| `0xF0304124` | `0x01000200` captured | not modelled (see Change) |
| `0xF0304158` | `0x340` | read-back, initial captured |
| `0xF0304204` | `0x10033` | read-back, initial captured |
| `0xF0304208` | 7 | read-back, initial 7 |
| `0xF0304244` | `0x8770` | read-back, initial captured |
| `0xF03044FC` | 0 | read-back, initial 0 |
| `0xF2404010` / `0xF2404110` / `0xF2404210` | 0 / 0 / 1 | constant |
| `0xF2900030` | `0x008E56FC` | constant |
| `0xF29320C0` | 0 | constant |
| `0xF2400000` | `0x654C` | read-back, initial captured |
| `0xF3428000` | `0x1000` | read-back, initial captured |

## Result

This project's boot scorer (oracle version 3), run by the contributor on the submitted build:
three scoring runs of two boots each, all admissible and uncontended, compared with the
accepted baseline build.

| Measure | Baseline | This change (6 boots) |
| --- | --- | --- |
| Final sequencer step | 42 of 43, `0x897F` | same in 6 of 6 |
| Mismatch count | 0 | 0 in 6 of 6 |
| Distinct unmodelled `(read\|write, address)` pairs | 41 | **6** |
| of which reads | 31 | 5 |
| Accesses to unmodelled space | 472 | 8 |
| Time to final state, per boot | 51.66 s, 51.84 s | 46.88 s to 52.90 s (5 s sampling; no speed claim) |

The remaining pairs are `read` and `write 0xF0304124` and reads of `0xF2401000`, `0xF2401010`,
`0xF2401014` and `0xF2401020`.

A second automated agent that did not write the change booted the same binary once with the
property on (6 pairs) and once with `captured-regs=off` (41 pairs), with the same final state in
both, found every table value equal to the captured value, and saw no new driver error.

## Build and commands

- QEMU v11.1.3 with this repository's `qemu-a6400` overlay, fresh build directory,
  `--disable-sdl`, `ninja -j3 qemu-system-arm qemu-img qemu-io`.
- Scored `qemu-system-arm` SHA-256: `16c64dc5202e57df87ee33ce9b201cd5cfe2f3c60d734244383c3bb90e4156f7`.
- New static test `qemu-a6400/tests/test_qemu_l0170_captured_regs.py` (9 checks, no QEMU boot)
  passes; the full `qemu-a6400` suite passes 24 of 24.
- The L0160 static test's out-of-scope assertion now skips only the `cxd90045.l0170-*` windows,
  which model some of those offsets from captured values; every other window is still checked.
- Every boot uses `EVSEL_LATE_US=500`, `CAMPIG_ENABLE_READBACK=1`, `SGC1_EVENT_A=1`,
  `GATE_FORCE_PROBE=1`, `LIVEVIEW_SOURCE=bars`, `ENTRY_FORCE_PROBE=1`, `WORK_DMA=1`,
  `IDT_CAM` pointing at a private sidecar input that is not in the repository,
  speed profile `default`, `-icount shift=0,sleep=on`. The control changes only the
  `captured-regs` machine property.

## Limits

- Emulator only; no physical camera action. The capture file is private and not in the
  repository, so the exact counts cannot be reproduced without the camera inputs.
- The values are one post-init snapshot from an ILCE-6100, not the emulated ILCE-6400 and not
  reset values. Apart from the lens window and
  `0xF29320C0` (100 samples), each value is one sample.
- The change adds coverage only. It does not move the firmware past step 42 of 43.
- `0xF0304124` stays unmodelled; the reason is stated above. Where a rule starts from a value,
  that value is the captured one.
- The lens rule for word `+0x10` also answers the bytes `+0x11..+0x13`, which were not captured.
  No access to them was observed.
- Register meaning and side effects are not established; the rules only reproduce observed
  idle values and the guest's write order.
