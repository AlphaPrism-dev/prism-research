# External receipt: Open Gate 3:2 on ILCE-6400 retail FW 2.00 (`8.2.5.7`)

Date: 2026-11-28. Contributor: the author of the pull request that adds this file, working with
AI assistants (Claude Opus and Gemini Neon, which located and cross-reviewed the addresses).
Scope: a new `ilce_6400_8257` build target for `mods/open_gate/` (`OpenGate32.mod` and
`OpenGateSensor.mod`) for the build that Sony's public updater installs. This record is **not an
upstream a6400 milestone**. It does not change the a6400 status snapshot or its test count.

## Inputs

| Input | Size (B) | SHA-256 |
| --- | ---: | --- |
| `Update_ILCE6400V200.exe` (Sony public updater) | `314,230,712` | `ea460cbec5f8b62119630f0a653eeca4f4ffad887670e60c0fd9c0345e6b30a6` |
| `nflasha3_unpacked/av-cam.bin` | `16,674,456` | `90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e` |
| `nflasha15_unpacked/lib/libmpr.so` | `12,740,352` | `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12` |
| `nflasha15_unpacked/lib/libtestcmd.so` | `10,128` | retail size, see [8.2.5.7 notes](../notes/ilce6400-fw200-8257-macos-patch-notes.md) |

The captured `8.2.6.0` `av-cam.bin` (`dd8f8d0c…`) was not available. Every address was found
again from content in the retail files, never by applying one guessed offset. No firmware is
included in this change.

## Why the existing package refuses this build

`OpenGate32.mod` checks the `ORIL` header at `PA 0x035C6000 + 0xB8/0xBC` before writing.
Retail reads `0x644D3380 / 0x000CEE64`; the `ilce_6400` package expects
`0x644F1000 / 0x000D0798`, so it logs `OG32_ON … err=oril_hdr` and writes nothing (observed in
QEMU on the packaged retail inputs of [E0665](../0665-qemu-boots-from-the-public-updater.md)).

## How the addresses were located

- **Data tables** (timing rows T10/T16/T17 NTSC and PAL, `size_rows` M16/M17, FE6, FE9, RCV,
  IMX284 reglist col 11, DMM x3, VPI_0/1/2, 42 VENC words): each matched by the full set of
  stock values at their reference relative offsets, unique in the image. `.rodata` tables moved by
  `-0x12588`, the reglist/VPI_1/VPI_2 group by `-0x1F0E0`. A second reviewer re-derived each one
  from its code references (literal pools, GOT entries) and executed the consumers in Unicorn.
- **`rt_t14` rows** (M10/M16/M17): `av-cam.bin` is zero-filled there. Found in live QEMU RAM
  (stride `0x78`, M16 = M10 + `0x2D0`) and confirmed statically through `GOT[0x00AC]` and the
  IMX284 constructor.
- **Code sites** (six movie drive-key selectors, two `ExlHelper` aspect loads, `buf_sel` `bne`,
  `S-Ele` deliberate fault): unique instruction neighbourhoods with the reference sibling
  distances; [E0620](../0620-a6400-open-gate-4k-and-6k-paths.md) already describes `buf_sel` at
  `0x63C9D13A` on this same `av-cam.bin`.
- **`libmpr.so`**: `MprLibCore::GetPictureSize` immediates and 19 table words; `.text` moved by
  `+0xF480`, `.rodata` by `+0x11B38`.

## Verification

**QEMU, packaged retail inputs, Mod Loader v2 from current source (`SHIM_ADDR 0x05662800`).**
The rear panel was started with `--loader` and `--mod`; its `--loader needs --inputs` guard was
relaxed locally for this run only (not part of this change). Mods tab, `Open Gate 3:2` submenu,
`Mod Status` toggled through the original menu:

```
OG32_ON  rsn=1 cfg=0000 st=ok w=032 u=0e2 nhv=294x8e3 mpr=071bd000
OG32_ON  rsn=2 cfg=1000 st=ok w=0ac u=068 nhv=294x8e3 mpr=071bd000
OG32_ON  rsn=2 cfg=2000 st=ok w=0af u=065 nhv=294x8e3 mpr=071bd000
OG32_OFF rsn=0 cfg=2000 st=ok w=035 u=0df nhv=294x71c mpr=071bd000
```

The written/unchanged counts equal the `8.2.6.0` receipts in
[E0741](../0741-open-gate-32-mode10-smod-v2.md) for all four states. This is counter parity, not
byte-level identity (see Boundaries). These receipts are for `OpenGate32.mod`.

**Unicorn.** `tests/test_open_gate_32_mod.py` gains `COORDS_6400_8257`, the synthetic packaging
and matrix checks for `mods/ilce_6400_8257`, and
`test_real_ilce_6400_retail_200_firmware_e2e`, which runs the package and Sony's original
functions on the retail `av-cam.bin` and `libmpr.so` (skipped when they are not unpacked under
`firmware/extracted_a6400/`). Local result: 7 tests, OK, 2 skipped (captured `8.2.6.0` and
`ILCE-6400A` inputs not present).

Mutation check (run with `PYTHONDONTWRITEBYTECODE=1`): the e2e test fails for a wrong
`va_drive_keys`, `va_stripe_chk_fn`, `pa_t10_ntsc` or `pa_rt_t14_m16`, and for a package rebuilt
with a wrong `PA_BUF_BNE`, `PA_EXL_MAIN` or `PA_SEL24_HD`.

**Regression.** `--target ilce_6400` and `--target ilce_6400a` still rebuild byte-identical to the
shipped packages (`cf782455…`, `f6cfed52…`, `bfc03026…`, `4237297f…`).

## Boundaries

- No physical camera was used. Whether a given body runs `8.2.5.7` or `8.2.6.0` is not visible in
  the menu (both show 2.00) and must be checked before any RAM-only trial.
- The QEMU receipts show counter parity with E0741 (the same written/unchanged counts), not
  byte-level identity; the byte-level checks are the Unicorn assertions. Counts alone cannot prove
  placement: the stock halfword `41 41` at `PA_REGLIST_R1_AL` (`PA 0x0452D3C6`) also occurs 4 bytes
  earlier, at `PA 0x0452D3C2`.
- The real-image Unicorn test and the four QEMU receipts cover `OpenGate32.mod`.
  `OpenGateSensor.mod` is covered by the synthetic Unicorn matrix and its static package checks only.
- No recorded 3:2 clip. With the emulator used for this port, movie recording did not start in QEMU
  on these inputs, also with `MOVIE_CODEC_HLE=1`, a mounted virtual U3 SDHC
  card and `DDRB_CONTROL`, `DFS_CONTROL`, `ZMA1_STARTUP`, `SHUTTER_EDGE_IRQ`, `STILL_CAPTURE`,
  `CLKRST_MODEL`. `IDT_CAM` refuses non-captured inputs.
- With the emulator of [E0786](../0786-qemu-f01-packaged-fsys-media-flows.md), the stock headless
  movie flow (`python -m tools.research.qemu_wbi_media_flows movie`) records
  `PRIVATE/M4ROOT/CLIP/C0001.MP4` (`4,197,693 B`, XAVC S HD `1920x1080` `59.94p`,
  `AVC_1920_1080_HP@L42` in `C0001M01.XML`) on these same packaged retail inputs.
- A modded recording was not obtained. Every E0786 boot of these inputs that ran past 34 s, with or without the mods
  and with or without the rear panel, hits a kernel BUG in Sony's NFC driver (`nfc_event.c:319`,
  process `nfc_rsrc_event_`) at about 34 s guest uptime. In a stock headless control run the movie
  flow had finished and ejected the card at 22.51 s uptime; the BUG followed at 34.06 s.
  [E0789](../0789-qemu-f01-raw-jpeg-capture-and-shutter-determinism.md) lists the same
  `nfc_rsrc_event_` Oops as open.
- E0741 recorded a 16:9 live output boundary on the captured `8.2.6.0` build. The live output of
  this port on retail `8.2.5.7` is unverified.
