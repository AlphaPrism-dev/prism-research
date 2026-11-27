# E0742 — Declared stand-in memory `0xFE100000..0xFE3FFFFF` lets the AIF fill the NTSC preview buffers

Date: 2026-11-26.

This record covers one opt-in emulator change and one declared stimulus. It is **not** a claim
about physical hardware: backing memory beyond the modelled 1 MiB at `0xFE000000` is a declared
stand-in. The bars below are the declared `LIVEVIEW_SOURCE=bars` pixel source, not a
sensor image. The scored request keeps the option **off**.

## Observation

- Baseline boot with a rear-centre press near 130 s ends at the normal wait (index 42 of 43,
  `0x897F`, 0 mismatches) but the NTSC screen centre stays black.
- `qemu-d.log` shows the cause in the AIF model:
  `cxd90045-aif: invalid Y8 PA 0xfe060000` and `cxd90045-aif: invalid Y8 PA 0xfe16a400`.
  The AIF accepted only `0x04800000..0x40000000` (`hw/misc/cxd90045_cam.c`), so the firmware's
  late high buffers (`0xfe060000` and `0xfe16a400`) were never filled. A review boot with the option
  on found the second buffer's fill ending at `0xfe22a97f` (684 lines); the display's 570-line read of
  it ends at `0xfe20a880`. Both lie inside the stand-in range. The first buffer starts in the
  modelled 1 MiB SRAM, so the option also adds writes there.
- The modelled SRAM backs only `0xFE000000..0xFE100000` (1 MiB, `hw/arm/sony_a6400.c`).

## Change

- **Machine property:** `sram-standin`, startup-only, **default off**. When on it adds one RAM
  region `0xFE100000..0xFE3FFFFF` (3 MiB) and prints
  `[SRAM-STANDIN] backing 0xfe100000..0xfe3fffff as RAM (stand-in memory, not proven hardware)`.
- **AIF range check:** with the option on, a Y8 buffer is also accepted when its whole span lies
  in `0xFE000000..0xFE3FFFFF`. A span crossing `0xFE100000` is accepted only in that mode. All
  other checks are unchanged; with the option off no region or check differs from the baseline.
- **Wiring:** `SRAM_STANDIN=1` sets `sram-standin=on` in `qemu-a6400/run.sh`; the machine forwards
  the flag to every AIF group.
- **Tests:** a new static test asserts the defines, the default-off flag, the startup check, the
  guarded region and warning, the property registration, the `run.sh` wiring, and the guarded AIF
  range check with unchanged RAM0 bounds (`11` checks, no QEMU boot).

## Result

Three boots, one at a time, same environment as the baseline request plus `REAR_CONTROLS=1`,
press at 130 s, screendumps at 100/140/200 s. QEMU sha256 `5f57460bb808…` for all three.
`centre` is the non-black fraction of the central half; `bars` is the match to
`235,210,170,145,106,81,41,16` (tolerance ±8).

| Run | Option | End state | Rejected Y8 | Centre t140 | Centre t200 |
| --- | --- | --- | --- | --- | --- |
| off1 | off | idx 42 / `0x897F` / 0 mism | `0xfe060000`, `0xfe16a400` | 0.0002 black, 0/8 bars | 0.0002 black, 0/8 bars |
| on1 | on | idx 42 / `0x897F` / 0 mism | none | 1.0000, 8/8 bars | 1.0000, 8/8 bars |
| on2 | on | idx 42 / `0x897F` / 0 mism | none | 1.0000, 8/8 bars | 1.0000, 8/8 bars |

- **On 2/2:** the centre shows the 8-column bar pattern after the press; the AIF logs no rejected
  Y8 buffer; the startup warning appears once; the final state is the baseline state.
- **Off 1/1:** the centre stays black and both high buffers are rejected; the startup warning is
  absent; the final state is the baseline state. The off boot is the control that the difference
  comes from accepting/backing the high buffers, not from timing.
- All three: 4 CPUs, `qemu_rc=0`, no run errors, no guest-memory poke.

## Limits

- The stand-in aperture is a declared assumption, not a datasheet result; the allocating peer and
  the real eSRAM size are unresolved. Backing beyond 1 MiB is unverified.
- The bar pattern is the declared `bars` pixel source; the record does not claim a sensor image,
  live capture or physical-camera behaviour.
- The oracle request keeps the option off: the scored result is the unchanged baseline state and
  the static test, not the bar screenshot.

## Reproduce

Build `qemu-system-arm` from this overlay, then boot the captured inputs with the baseline boot options plus
`REAR_CONTROLS=1` (and `SRAM_STANDIN=1` for the on runs), send one rear-centre press near 130 s and take
screendumps at 100, 140 and 200 s. The boot driver and the analysis script are private tooling, not part of
this repository.

Screendumps are not part of this repository.

## 2026-11-26 port onto the merged main (L0175-v2)

The 2026-11-26 upstream merge (`da24881`) moved the same functions, so the change was edited
back in by hand (no cherry-pick). Behaviour is intended to be identical:
property `sram-standin` default off, `SRAM_STANDIN=1` in `run.sh`, RAM
`0xFE100000..0xFE3FFFFF` **only** when on, Y8 spans accepted inside
`0xFE000000..0xFE3FFFFF` **only** when on, and the one-line startup warning.

**No overlap.** In `0xFE000000..0xFE3FFFFF` the machine maps only the pre-existing 1 MiB SRAM at
`0xFE000000..0xFE100000`; `0xFE100000..0xFE3FFFFF` was unmapped. The only other in-range
addresses the model already uses are the SMP mailbox `0xFE005010` and the SRAM power-down stub
`0xFE020000`, both below `0xFE100000`. With the option off the AIF range test is logically
identical to main (`in_ram0` equals the old `base < 0x04800000u || base + span > 0x40000000ULL`
guard), and no region or log line is added.

**Other address-limited AIF/display paths were not widened.** The bars need only
`aif_write_liveview_plane`, so the following keep their own RAM0-only limits:

- `aif_find_dram_read_ch` (DRAM-to-DRAM copy source): `0x04000000..0x40000000`.
- `aif_copy_dram_to_dram` (RcDriver resize/copy, new upstream path): source and destination rows
  must end at or below `0x40000000`.
- `aif_fill_bayer_if_still` (still-capture Bayer fill): `base >= 0x04800000` and row end at or below
  `0x40000000`.
- `cxd90045_rcraw_idt_exec` (`0xF3030000` cRAW2 still-capture compressor): destination
  `0x04000000..0x40000000`.

None of these carry the NTSC live-view bars, so widening them would add unneeded mapping and
coverage risk.

**Port result.** A build seeded from the accepted merged build
(its `sony_a6400.c`/`cxd90045_cam.c` were byte-identical to the worktree before the edit). QEMU
sha256 `0540a6e4b616…`, `sony_a6400.c` `c47ca3e6…`, `cxd90045_cam.c` `77902a63…` in every boot.
Three boots one at a time, same environment as the baseline request plus `REAR_CONTROLS=1`, press at
130 s, screendumps at 100/140/200 s:

| Run | Option | End state | Rejected Y8 | Centre t140 | Centre t200 |
| --- | --- | --- | --- | --- | --- |
| off1 | off | idx 42 / `0x897F` / 0 mism | `0xfe060000`, `0xfe16a400` | 0.0002 black, 0/8 bars | 0.0002 black, 0/8 bars |
| on1 | on | idx 42 / `0x897F` / 0 mism | none | 1.0000, 8/8 bars | 1.0000, 8/8 bars |
| on2 | on | idx 42 / `0x897F` / 0 mism | none | 1.0000, 8/8 bars | 1.0000, 8/8 bars |

On 2/2: bars at 140/200 s, no rejected Y8, the `[SRAM-STANDIN]` warning once. Off 1/1: black centre,
both high buffers rejected, no warning. All three: 4 CPUs, `qemu_rc=0`, same final state, no run
errors, no guest-memory poke. The contributor's analysis script reports
`VERDICT: PASS`. The port section re-measures only the option/isolation claims above; the historical
fill-end figures in the Observation remain from the L0175 run and were not re-measured here.

Static check: `python3 -m unittest qemu-a6400/tests/test_qemu_l0175_sram_standin.py -q` passes
11/11.

**Reproduce (port).**

Same procedure as above.
