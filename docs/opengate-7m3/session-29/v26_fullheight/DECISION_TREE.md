# v26 decision tree: v25 + T1 outcomes -> what to build next

Date: 2026-12-18. Desk only. Inputs: `DESIGN.md` (this folder), `../v25/DESIGN_DRAFT.md`, `../research_fullheight/FINDINGS.md`.
Heights/widths are % of the 3:2 stills frame. [HW] = camera, [I] = inference.

## Tests

- **v25** (full width, 760 words): P800 (0.950 w/clk), P780 (0.974), P760 (1.000). Gives the floor at 760 words:
  `F760` = the lowest clean period.
- **T1** (4K30 crop, 632 words, pace only): P707 (0.894 w/clk); **T1b** P632 (1.000). Gives `F632`.
- Failure signature everywhere: the D1/A2 picture (content ends near 2/3, stale left, wrapped right). Anything else
  means the model is wrong: stop and analyse.

## Tree

```
T1 (C30 @ P707)
|
+-- BROKEN (2/3) -> minimum period >= 708, independent of width.
|     100 % at 23.976p in full-pixel 4K: NOT reachable.
|     Best at 24p = v25 winner:
|        P760 clean -> 94.5 x 94.5 (3:2 RC)   | P780 -> 92.7 x 92.7 | P800 -> 89.7 x 99.7 | none -> A3rL17 87.9 x 99.6 [HW]
|     100 % height only with a lower rate: fps = 72e6 x 0.983 / (4061 x Pmin)
|        Pmin 760 -> 22.9 fps | 780 -> 22.3 | 800 -> 21.8 | 823 -> 21.2   (non-standard; owner decision)
|
+-- CLEAN -> the floor depends on width (rate, or affine a + b*W). Build v26 (read-side crop, H100, P726).
      Choose W from the two brackets (F632 from T1/T1b, F760 from v25):
      |
      +-- T1b CLEAN (>= 1.0 w/clk at 632)
      |     +-- v25 P760 clean (>= 1.0 at 760)  -> v26-W720: 99.7 % x 94.4 %  (0.992 w/clk)
      |     |      optional bracket P740/P727 at full width (1.027/1.045): if clean -> W744 (97.5 %) or full width
      |     +-- v25 best P780                    -> v26-W696: 99.7 % x 91.2 %  (0.959)  [W720 needs 0.992 > 0.974]
      |     +-- v25 best P800                    -> v26-W664: 99.7 % x 87.0 %  (0.915)  or W688 (0.948) marginal
      |     +-- v25 none clean                   -> affine limit with a steep width term; v26-W664 is still inside
      |                                             the rate proven at 823 (0.923): build it, expect 87 %
      |
      +-- T1b BROKEN (floor in (0.894, 1.0] at 632 words)
            +-- v25 P780/P800 clean              -> v26-W664 (0.915): 99.7 % x 87.0 %
            +-- v25 none clean                   -> v26-W664 only if 0.915 < 0.923 holds as a rate: 99.7 % x 87.0 %;
                                                    if it breaks, H98 + W664 (0.899): 98.0 % x 87.0 %
```

Affine check (if T1 and v25 give brackets at both widths): with clean/broken periods Pc/Pb at 760 and 632 words,
the line through the two floors predicts the largest W at P 726:
`W_max = 632 + 128 x (726 - F632) / (F760 - F632)`, rounded down to a multiple of 8. Use it instead of the pure
rate rule whenever the two brackets disagree with a common words/clk floor.

## Best achievable per branch (summary)

| T1 | T1b | v25 best | build | expected result at 23.976p | area vs A3rL17 (87.6 %) |
|---|---|---|---|---|---|
| broken | - | P760 | v25 P760 | 94.5 x 94.5 | 89.3 % |
| broken | - | P800 | v25 P800 | 89.7 x 99.7 | 89.4 % |
| broken | - | none | keep A3rL17 | 87.9 x 99.6 [HW] | 87.6 % |
| clean | clean | P760 | v26-W720 | **99.7 x 94.4** | 94.1 % |
| clean | clean | P780 | v26-W696 | 99.7 x 91.2 | 90.9 % |
| clean | any | P800 / none | v26-W664 | 99.7 x 87.0 | 86.7 % (more height, less area) |

Notes:
- Full-height modes keep full-pixel readout (no skipping/binning); the cost is width. The owner's priority is height,
  so v26 wins over the v25 modes whenever T1 is clean, even at W664.
- Every v26 load needs: stock clip, A3rL17 control, the v26 mode with both mask origins (0x00040101 / 0x00000101),
  a centre-seam check (FE stitch) and the usual log read. Order slowest first.
- If the read-side crop fails with a Mode C signature (no valid frames) while T1 was clean, the fallback is the
  4K30-crop clone at 24p (82.8 % width, 0.871 w/clk; `DESIGN.md` C2), a much larger build.
