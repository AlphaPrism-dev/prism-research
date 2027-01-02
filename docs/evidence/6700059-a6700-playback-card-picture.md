# E6700059 - ILCE-6700 simulator: PLAY shows the card's JPEG picture with date and number; the picture is turned by 180 degrees

**Date:** 2026-12-24 · **Type:** JPEG codec, resize engine and plain video plane models.

Labels: [O] observed in a run, dump or source; [I] inferred; [A] assumed; [U] unknown; [W] upstream lead.
Run ids name directories under `artifacts/a6700-runs/` (git-ignored).

Emulators commits include `f22fb8c`..`6709cd5`, `f22fb8c`, `480a992`, `0a46212`, `6665f84`, `bdcefd4`, `5a16b11`.

## 1 Path [O unless marked]

- PLAY needs the 0x3007 reply (E6700056). Then appFw sends SDF decode requests to the CP.
- The CP decodes with its JPEG units (`cp-jpeg`), fills and resizes on its resize (rc) engines (twelve engines, INTIDs from
  the CP handler table) into its VGA caches and display buffers, which R4 reads as plain 4:2:2.
- Model faults fixed on the way: AIF space 1, rate 2/4/8 and trim; the JPEG busy bit left set; the resize port's start-address
  mask; a write port that runs backwards.
- Result (runs `pc-8`, `pc-9`): the card picture 2/2, wheel 1/2 and back, with date, time and folder-file number.

## 2 Card

- The fixture `a6700_sd_fixture` (synthetic 1920 x 1280 baseline 4:2:2 JPEGs, plain Exif) is accepted. No thumbnail or
  MakerNote was needed.

## 3 Open

- The picture is turned by 180 degrees. The firmware programs the backwards write port; the OSD and the VGA caches are
  upright. Why it chooses that is [U].
- After a half press the shooting OSD returns but the video plane keeps the playback buffer; live view does not restart [O].
- Which CP message starts the video port in playback is [U]. Work continues.
