# ZV-E10 2.03 Stage 2 IIF0

IIF0 uses base `0xf3120000`. The firmware accesses SGC2 at `+0x300` and SGC3 at `+0x400`. The nearby MIF banks at `0xf3122000` and `0xf3123000` have separate input, channel and mode setters. The register model covers these firmware routines and the observed preview profiles.

**Verification scope:** bit-exact replay is required for data-moving and control-path behavior — raw frame copies, padding/insertion, block enables, register programming, buses, windows and latches. Color-processing stages between `Ifmt_Pg` and the AIF3 tap (midtone gain, spatial shading, parity response) are treated as approximations for now and do not block Stage 2.

## Firmware replay

The model has 36 whole-word stores and packers, 9 masked updates, 12 scalar reads and 7 paired reads. The original ARM instructions use addition in the whole-word packers, including carry between fields. The paired reads extract bits 13:0 and 29:16 independently.

The native start at `0x637767c0` enables SGC2 then SGC3 at `0300` and `0400`. The stop request at `0x6377684c` writes `0410` then `0310`. Its final request is `1 | (object[0xa6] << 8)`. The disable prefix at `0x637768fc` clears `0310` and `0410` when the object byte is nonzero, then clears `0300` and `0400`. The verifier checks both starts, 8,192 stop-request cases and 512 disable prefixes. It records the optional wait call without simulating the OS wait or the hardware transition.

The stream consumer at `0x63776b24` calls `0x6377ec90` and `0x6377f1e4` with the same mode descriptor. The first writes 15 words to SGC2. The second skips those 15 words and writes the next 19 to SGC3. The order and values were verified with unique tagged words and both native descriptors. All 34 words matched the camera readbacks for each preview route. The monitor omits zero values from its snapshot.

The selector at `0x6377f690` maps a mode key and subkey to a firmware record. The builder at `0x63d0a214` copies `0x438` bytes beginning at record offset `0x108`. The original-code replay covers 1,536 selector inputs, including the 30 accepted key pairs, and sends each accepted descriptor through both hardware-write loops. Mode and subkey `(5, 0)` resolve to the route 0 profile read back from the camera, and `(1, 0)` resolve to the route 1 profile. Other pairs may share those same records.

## Native preview readback

| Scenario argument | Descriptor address | SGC2 0320 | SGC3 0420 | CamHead 0420 | Shared 0438 / 043c |
|---|---|---|---|---|---|
| `b:0 b:0` | `63e67dd8` | `0201048a` | `0208048a` | `0208048d` | `0001001c / 01f80489` |
| `b:1 b:0` | `63e692d8` | `0201025a` | `0208025a` | `0208025d` | `0001001c / 01f80259` |

The low field at `0420` differs by three in both routes. The same delta is present in the IIF0 and CamHead words in all 18 distinct firmware mode records. The matching `0438/043c` values describe inclusive windows of 2016 × 1134 and 2016 × 574 if IIF0 uses the CamHead coordinate units. This remains a prediction for IIF0. The corresponding CamHead units were measured in Stage 1.

Passively sampled `0310[16]` and `0410[16]` rose and fell together in both routes. On some `b:0` frames both were already high when AIF4 busy first rose. The polling gaps reached roughly 17 ms, so these observations do not establish exact edge timing.

The optional position probe writes one to `0314` and `0414` while both channels report bit 16 high. Both request bits had already cleared by the immediate reads in 40 trials. The low 14-bit field at `0318` was one greater than `0418` in 32 trials and equal in eight. These are sequential latch writes, leaving the exact offset at a shared clock edge unresolved.

## Reproduction

```powershell
$d = "research/device/zve10_ram_boot"
uv run "$d/verify_stage2_iif0.py" .local/dumps/firmware/av-cam.bin --captures .local/out/stage2-iif-route0-02 .local/out/stage2-iif-route1-02
```

For a fresh readback, use the Senser harness with `--mode iif0-monitor --iif0-preview 0` or `--iif0-preview 1` and a new output directory. Optional `--iif0-latch` enables the position requests. Each run uses native preview start and stop. The `IIF0_EDGE` state packs AIF4 busy, IIF0 SGC2, IIF0 SGC3 and CamHead status in bits 0 through 3 respectively, with timestamps in 2 MHz ticks.

## Bayer padding through the AIF3 tap

Single-frame live capture through ISP0 AIF3 left both CamHead TPG switches off. For the unity-gain tests, the CamHead processing and window registers retained their normal settings. The runner sampled the modified IIF0 register during the transfer, checked it again at transfer end and restored the original value before releasing the capture buffer.

With IIF0 `0468[0]=1`, the low field of `046c` selects the last active group. For the tested preview path, the source is the final Bayer pair in that group. Its first column is `4 * (group - 1) + 2`, and that pair repeats across the remaining columns on every row.

| IIF0 046c low field | Source pair begins at column | Copied samples per 2016 × 1122 frame |
|---|---:|---:|
| 9 | 34 | 2,221,560 |
| 257 | 1026 | 1,108,536 |
| 493 | 1970 | 49,368 |
| 497 | 1986 | 31,416 |
| 501 | 2002 | 13,464 |
| 502 | 2006 | 8,976 |
| 503 | 2010 | 4,488 |

Changing `0484` from 501 to 497 left the source pair at column 2002. Translating the `0438/043c` pair one group left or four rows up also left the border at column 2002. Frame-to-frame scene variation limits conclusions about translations of the interior. The `0468` readback remained one when written with three, so that trial cannot test what a value of three would do.

For a separate ordering test, the low field of `046c` was set to 493 and CamHead applied per-parity offsets of 17, 34, 51 and 68. The repeat spans CamHead's correction boundary at column 2004. The rightmost pair supplied the reference and the Stage 1 model predicted the copies on both sides of that boundary with zero differences. This places the copy operation upstream of CamHead's offsets in preview.

Clearing `0468[0]` exposed two fixed 12-sample rows of data in columns 2004–2015, one for each row parity. A second off capture used distinct sentinels in the destination for every row and word in the last 16 columns. The writer overwrote all those sentinels, and the 12-sample tails matched the first off capture byte for byte. With padding enabled and the source moved to column 2006 or 2010, the hardware repeated the corresponding pair from the same fixed tail. The model uses measured values for this preview configuration. The generator and its initialization are unresolved.

Across 15 accepted captures the replay checked 3,545,520 copied samples and 67,320 samples of the fixed tail with zero differences. Those counts overlap. The group-502 run was captured after the fixed-tail prediction was established using the off and group-503 runs. In the eight native mode records where padding is enabled, the padding endpoint field agrees with CamHead's configured correction endpoint.

```powershell
$d = "research/device/zve10_ram_boot"
$runs = Import-Csv "$d/stage2_padding.csv" | ForEach-Object { ".local/out/$($_.capture)" }
python "$d/verify_stage2_padding.py" @runs
```

## Upstream IFMT source and full-frame checks

The ZV-E10 2.03 firmware contains `Camera::DFECore::Ifmt_Pg`. Its first instance uses `0xfc0a3300`. The offline verifier executes the native start at `0x63d2422a` for modes 0 through 5 and the stop at `0x63d2436a`. The native control bits are `0xf1 | mode << 20` from reset. The six data words live at offsets 8 through 28. The first three contain two 13-bit fields each and the last three contain two 12-bit fields each.

The one-frame AIF3 harness programs these fields before enabling IFMT PG, checks them during transfer, disables the generator at EOF and restores its saved words. The CamHead generator stays off. Use `--mode stage1-tpg --live-gain iif-check` and a new output directory for the held-out pattern. The report includes the IFMT control during capture and at EOF, a restoration difference mask, the active field difference mask and the target fields. The harness uses native preview route 0.

With mode 2 and both levels of each color set to the same endpoint, color words at offsets 20, 24, 28 select even/even, mixed, odd/odd pixel parity respectively. Levels 0 and 4095 give W0 samples 0 and 16380 at unity gain. Five distinct constant Bayer tiles matched all pixels. Horizontal bars with data words `0, width << 16, 0x04000400` use the measured preview phase `(x + 20) % 1028 < width`. The 1024-wide case established the phase, 512 confirmed the period, and the 768-wide case tested the prediction after the model was written. Moving IIF0 `0438/043c` one group left preserved the black stripe at columns 1004–1007 in both trials. The bars are invariant across rows and cannot establish vertical alignment.

### Insertion at 046c

For first output group 1, let L and H be the low and high fields. Copy the first 4L input samples, insert 4(H−L) samples by repeating the last Bayer pair, then resume the input at 4L. Truncate at the 2016-sample destination width. This accounts for the earlier border tests where H was always 504. With L=252, H=300 and width 512, the edges at 1008 and 1520 moved to 1200 and 1712. With H=257 they moved to 1028 and 1540. With width 1024, L=252 copies black, while L=251 copies white. Clearing the enable again exposed the same parity-specific 12-sample tail.

The full-frame replay compares 19 captures, including calibration and repeats, totalling 42,977,088 samples with zero differences. It checks generator readback, IIF0 probes, CamHead unity state and cleanup. The expected image uses only the pattern parameters, measured phase and the previously measured tail.

```powershell
$d = "research/device/zve10_ram_boot"
$runs = Import-Csv "$d/stage2_patterns.csv" | ForEach-Object { ".local/out/$($_.capture)" }
python "$d/verify_stage2_patterns.py" @runs
```

### Midtone/color processing (approximate for now)

The IFMT output traverses additional color-processing corrections before the AIF3 observation. These are treated as approximate color behavior, not part of the bit-exact data-moving contract. Diagnostics in `.local/out/stage2-ifmt-*` document the observed response:

* `cg2-01` programs 128 on all channels. The output divided by four contains 137,123 samples at 128, 1,972,664 at 129 and 152,165 at 130. The three tagged levels in `tag-01` also show spatially varying gain.
* The two `pg0` captures differ at 231 positions. In the two stock `grid` captures the first column has a dark row every 17 rows through y=294. The next dark row is 307 in one run and 305 in the other. The frames differ at 199,801 samples. This variation also occurs with the IIF0 window untouched. The `grid2-01` shifted window reverted by EOF, so it cannot establish the effect of a two-row shift.
* The two `rows` runs show dark rows at 228, 479, 736 and 993. The two `rowsy` runs show 228, 481, 738 and 995. The stock grid variability prevents assigning this difference to IIF0 alone.

Most of this response (smooth ~±8% spatial gain around mean 1.08 shared across parities in `tag-01`, and the parity-structured 128/129/130 distribution in `cg2-01`) is consistent with an intervening shading/gain correction. Exact modeling of that color stage is deferred. The data-moving portions verified above — endpoint patterns, geometry, insertion/padding, fixed tail and control registers — remain the Stage 2 bit-exact contract.

The remaining non-color timing/routing items (three-row span delta, exact latch timing, MIF-to-SGC routing, and the origin of the fixed 12-sample tail) are tracked in the Stage 3 handoff.
