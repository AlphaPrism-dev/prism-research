# Local-only preview images

Optional images the app shows when they are bundled, with a drawn fallback
when they are not. Nothing in this folder except this README and the
`.gitignore` is ever committed: these are third-party photos for a private
preview build.

- `<body>.png`: cut-out photo of another camera body, shown in the Home card
  and the device page instead of the painted camera. The name is the model
  code in lower case with "ILCE-" written "a": `a6400a.png`, `zv-e10.png`,
  `a6100.png`, `a7m3.png`... The ILCE-6400 photo is not here: it is a
  contributor's own photo, committed in `../cameras/a6400.png` and shipped
  with the app.
- `looks/<stockId>.jpg`: one reference photo per film stock, shown on the
  Looks cards and the editor swatches. Stock ids: `neutral`, `portra_400`,
  `portra_160`, `gold_200`, `ektar_100`, `vision3_250d`, `cinestill_800t`,
  `pro_400h`, `velvia_50`, `hp5_400`.

Drop the files in place and rebuild; no code change is needed.
