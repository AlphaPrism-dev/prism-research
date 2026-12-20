# Phase D (camera) results - session 28, Open Gate v19 pack

Pack: MLV2.TAR 671c8da5..., libJit.so 76dfbbb7... (`packs/a7m3-fw404-opengate-v19`). All [E] on the owner's ILCE-7M3 FW 4.04.

## Load (one battery charge)
- `--check`: PREFLIGHT READY 054C:0C02 (venv `~/.venvs/a7m3-usb`; `~/.venv-a7m3` lacks libusb_package).
- `--run`: SUCCESS, 49/49 chunks, service mode exited. In-run receipt read skipped (status 0x10000201, same as every earlier load).
- Receipt via `leer_logs.py`: `INSTALLED`, `A7M3_RAM_INSTALLED`, `A7M3_RAM_PERSISTENT_UNCHANGED`.

## Probe (`recibo-probe/`)
- id=ok, tv=59.94, row5994=344/6b6, guard=40 already set.
- C/A3/A1/B segments all stock; verdict would_apply for all four; maps=73 stores=0 st=probe_done nothing_written.

## Mode C (`recibo-C/`, clips C0084 = ON, C0085 = OFF)
- Apply: 23/23 stock, 364 units / 629 B in 12 pages, every rb=ok, final_rb=ok, st=ok (same counts as QEMU).
- Restore: 364 restored, 0 skipped, 0 err.
- C0084 (ON): 3840x2160 AVC 23.98p, 264 frames, decodes without errors, but the picture is **garbage**: a static
  pattern of diagonal pink/grey/green stripes, split into a left and a right half with different slopes, identical
  at t=1 s and t=5 s, no scene content. Typical of a row stride / line length mismatch between the producer and
  the consumer of the frame buffer.
- C0085 (OFF): normal picture, 3840x2160.
- Stop criterion hit (garbled image). Session stopped; battery pull advised.
