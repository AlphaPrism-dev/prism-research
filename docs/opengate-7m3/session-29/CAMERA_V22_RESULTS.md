# Camera results, opengate v22 (2026-12-17)

Body ILCE-7M3 FW 4.04, NTSC 4K 23.976p, RC fit = Auto. Pack `packs/a7m3-fw404-opengate-v22`
(MLV2.TAR e5ea5475..., libJit.so af2784e2...). One battery load (an earlier v22 upload went unused because the
camera still had v21 in RAM; that load was ended by a battery pull before anything was applied).

## Apply log (recibo-A3s, read over USB before the battery pull)

- Several early OFF/ON toggles ran with Mode = Off (`mode=0`): the Mode item was set only after ON. Selection
  alone writes nothing; the mode must be selected while the mod is OFF, then toggled ON. Clips recorded in that
  phase are stock.
- `apply mode=A3r ... final_rb=ok units=204 bytes=254 batches=15 tbb=14->33 maps=59 st=ok`;
  `restore mode=A3r units restored=204 stock=0 skipped=0 err=0`.
- `apply mode=A3s ... final_rb=ok units=199 bytes=221 batches=14 tbb=14->33 maps=57 st=ok`;
  `restore mode=A3s units restored=199 stock=0 skipped=0 err=0`.
- A3r and A3s were tested in the same load, A3s after a clean A3r restore. No freeze, reboot or REC refusal.

## Clips

C0123 stock, C0124 A3r, C0125 A3s (Desktop). Frames at t = 2/5/8 s in `medida-v22/`.

SIFT (affine, vs C0123):

| Clip | sx | sy | predicted |
|---|---|---|---|
| C0124 A3r | 1.0210 | 0.9575 | 1.0213-1.0216 / 0.9575-0.9577 (= v21 A3) |
| C0125 A3s | 1.0388 | 0.9741 | about 1.040 / 0.975 (model) |

Row line metric (`medida-v22/rowhf.py`: YCbCr, central 3/4 of the width, row mean minus 9-row box mean, std; Cb
mean over the same area). Mean over t = 2/5/8:

| Clip | row HF Y | row HF Cb | row HF Cb, middle 40 % | Cb mean |
|---|---|---|---|---|
| C0123 stock | 0.142 | 0.034 | 0.031 | 127.8 |
| C0115 stock (v21) | 0.139 | 0.034 | 0.031 | 127.7 |
| C0114 A3 (v21) | 0.295 | 2.17 | 3.08 | 122.7 |
| C0124 A3r | 0.213 | 1.32 | 1.87 | 125.8 |
| C0125 A3s | 0.306 | 2.15 | 3.02 | 122.9 |

Per-tenth Cb row HF (`prof.py`, t = 5): A3r is 0.61-0.65 x A3 in every tenth; all three peak in tenths 4-5. A3r is
frame-locked (t5 vs t2 corr 0.999). C0124 and C0114 are different scenes, so the row-profile correlation between
them (-0.37, 0.58 at a 2-row lag) is not interpreted.

## Reading

1. The sensor block triple matters but is not the whole cause: the rule triple (2, 19, 25) cut the line amplitude
   by about 39 % and halved the Cb cast (127.7 - 125.8 vs 127.7 - 122.7), uniformly over the frame.
2. A3s (first row 329, stock triple 4/17/23, pre = 1, +88 rows) has the full A3 amplitude. A "stock triple" alone
   therefore does not remove the lines. Line amplitude by mode: A3 (row 299, pre 299) 1.0, A3r (row 299, pre 135)
   0.61, A3s (row 329, pre 1) 0.99. It is not monotone in pre or in the triple value.
3. Next candidates (VERIFY.md H-L3/H-L4): the window-relative compensation origin (window start 373 -> 299/329),
   the transfer period (A3/A3r 823, A3s 836 = stock), and anything indexed by the window start. A stock 4K
   geometry with only the window start moved (same row count) would separate H-L3 from the row count.
