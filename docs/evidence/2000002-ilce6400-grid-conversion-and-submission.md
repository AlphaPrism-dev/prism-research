# E2000002 — ILCE-6400 nonlinear grid conversion and eight-window submission

2026-12-26. Verified offline on the ILCE-6400 2.00 updater, build 8.2.5.7.

**LutMode `0x12` does not by itself imply conversion.** The callback and
SetDevelopParam paths both read reference 2 in the matched fixtures.
Only the callback sets ConvSD. At level 8 this changes 403 of the 405
packed words. Both paths carry the original eight chroma terms unchanged
in that comparison. These are CPU-side results for
[#1186](https://github.com/AlphaPrism-dev/prism-research/issues/1186).
They establish no physical pixel interpolation law.

## Inputs and setup

Use the [E2000001 commands, fixture definitions and receipt](2000001-ilce6400-dynamic-chroma-publication.md#inputs-and-setup).
The same two unpacked copies of `av-cam.bin` (16,674,456 bytes, ORIL base
`0x635c6000`, SHA-256
`90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e`)
run the complete [verifier](../../tools/research/avcam_cc_replay.py).
The [independent integer model](../../tools/research/_avcam_cc_oracle.py)
reads the image's permutation, expansion and compression tables. The three
405-byte signed input planes are constructed. No ZV-E10 file, firmware
patch, captured memory or external model is used.

[E1788](1788-avcam-color-lut-and-gamma-inverse.md) isolated the packer
and two unscaled copy loops. [E2187](2187-avcam-color-lut-parameter-comparison-and-cache-updates.md)
checked the parameter cache. [E0902](0902-zve10-chroma-grid-entry-and-tables.md)
compared tables and exercised the individual readers.
[E9287](9287-m3-subgates-lutmode-b8-live-verify.md) observed a level-8
conversion in QEMU. The new comparison runs from original selection through
complete bank generation and CPU submission with both routes, checks the
scaled arithmetic and separates a write request from subsequent enablement.

## Route selection

Use `F`, `H`, `B`, `O`, `C` and tuning base `T` as in
[E2000001](2000001-ilce6400-dynamic-chroma-publication.md). The selector
`0x63ad396c` distinguishes the two tested values of `H[3]`. With color
code 1, the callback reads `T+0x150` and develop reads `T+0x154`.
The value 1 at `F+0x2e` selects +0x152 and +0x156 respectively. The value
2 retains the ordinary row. On the callback path the setter for command
`0x4051` supplies this byte through the snapshots. Changing `0x404e`
instead changes `F+0x2f` and leaves these selections intact.

The header producer `0x63ad4418` can replace this initial choice. With
the tested scene input 0, the following offsets apply to the measured
color codes.

| Color code at `F+0x28` | Row relative to `T` |
| --- | --- |
| 0–3, 5–14 | Ordinary route row above |
| 4 | Next byte after the ordinary route row |
| 15, 21 | +0x15e |
| 16 | +0x15f |
| 17–20, 23 | +0x15c |
| 22, 24, 25 | +0x160 |
| 26, 27 | +0x161 |

At `0x63ad0fc8` the low nibble of `O[4]` selects one of the three
reference addresses `0x64490025`, `0x64490659`, `0x64490cf9`.
For the admitted three-plane cases with `F[0x30] = 0`, the helper at
`0x63ad08c8` reaches the bit-4 test on `H[3] = 1`. On `H[3] = 2` it
takes `0x63ad0922` and returns zero. In both paths `O+0x64` receives
the reference pointer, `O+0x68` the type 1, and `O+0x69` the conversion
decision. The replay does not generalize this rule to other selectors,
the six-axis path, or disabled and two-plane modes.

## Numerical oracle

Let `i = 81*y + 9*b + r` with integer indices in `5 × 9 × 9`. The image
axes at `0x63e69562` and `0x63e6956c` give `Y = 64*y`,
`Cb = 32*b−128`, `Cr = 32*r−128`. Source bytes are at offsets
`i`, `405+i` and `810+i` from the reference pointer. Level 1–7 scales
each signed delta by `floor(level * d / 8)`. Levels 0, 8, 9 and 255
retain the input in the tests. In particular, zero is not a zero-strength
blend. With conversion off, the packer takes the low seven bits of each
delta. The fixtures use values in [−64,63].

With conversion on, the builder at `0x63ad0930` first forms
`u = Cb + floor(3*db/4)` and `v = Cr + floor(3*dr/4)`. When both are
zero, `0x63ad0c92` branches directly to the packer setup and preserves
the three scaled deltas. Otherwise the two calls at
`0x63ad0cb0` and `0x63ad0cba` expand u and v. Let the signed results be
U and V. Expansion uses the magnitude clamped to 128 to index 129
halfwords at `0x63e6957e`. Compression K clamps magnitude to 512 and
indexes 513 bytes at `0x63f6bdf7`. Both restore sign. The five positive
axis magnitudes 0, 32, 64, 96, 128 expand to 0, 55, 143, 285, 512.

The following expressions are equivalent on the tested input domain.
Right shifts are arithmetic and `sat` clips to [−64,63].

```text
Y1 = clamp(clamp(Y + dy, 0, 256) + ((0x6eb*U + 0xd17*V) >> 16), 0, 256)
B1 = K((0x3f45*U - 0x71e*V) >> 14)
R1 = K((0x3ef2*V - 0x4b1*U) >> 14)
out = (sat(Y1-Y), sat(((B1-Cb)*0x1555) >> 12), sat(((R1-Cr)*0x1555) >> 12))
```

The actual luma code uses a fourfold input scale and successive shifts
by 14 and 2. The chroma multiplier is 5461. A separate control kept all
earlier operations and replaced each final chroma shift by
`floor(4 * difference / 3)` before clipping. At level 8 this disagreed
with the submitted reference-2 bank on 119 components at 110 nodes,
on both extracts. For example, at node 2 the compressed Cb changes
from −128 to −110. The stock calculation gives `(18*5461) >> 12 = 23`
where exact scaling gives 24.

The packer writes Cr, then Cb and
Cr, then the full word with Y at bit 16. The word address is
`bank + 4*permutation[i]`, where the 405 halfwords at `0x63e69238`
form a bijection. The verifier compares all 1,215 ordered stores per
build in the stock loop order, including both intermediate values.

| Logical node | Physical word | Source at level 8 | Plain | Converted |
| ---: | ---: | --- | --- | --- |
| 0 | 0 | 13, −14, −41 | 0x0d7257 | 0x000906 |
| 2 | 1 | 47, 20, −7 | 0x2f1479 | 0x1b1702 |
| 40 | 12 | −11, 0, 0 | 0x750000 | 0x750000 |
| 205 | 106 | 42, 15, −12 | 0x2a0f74 | 0x367572 |
| 372 | 236 | 17, −42, 43 | 0x11562b | 0x11562b |

At node 372 the original chroma coordinates are (32, −32). The shifted
increments are (−32, 32), so both displaced coordinates are zero even
though neither input delta is zero. At level 8 this and node 40 are
the only two skipped nodes in the constructed reference-2 bank. At
levels 1–7 only node 40 skips. Both table readers are called twice per
converted node.

In the 44 matched cases (11 levels, two LutMode values and two routes),
both develop modes `0x02` and `0x12` match callback mode `0x02` at
every level. Callback mode `0x12` differs at every level. At level 8
the full 1,620-byte bank digests are

| Path | SHA-256 |
| --- | --- |
| Plain | `a30707004f3e6a33635e99525234084dcc7d5b723338f7fd983e25f91eae3c99` |
| Converted | `580735d3954cbf4e0db0fea91b6a6235b5f83bf0539e712617849724c0285c10` |

## Write request, tag comparison and transfer

The callback alternates the two containing objects with stride 0x11f0
but uses grid bank 0 on all tested passes. The develop producer writes
bank 2 for caller flag zero and bank 3 for nonzero inputs 1 and 2.
`H[6]` is zero here. The selected destination is the supplied buffer at
`*(B[4]+0x6b8) + bank*0x654`, with `B[4]` the pointer at byte +0x10.

For the repeated callbacks, input tag `F[0x218]` comes from the first
byte of the record at snapshot +0x2d44. Code at `0x63d91ed0` compares
that tag to the **old** counter at `0x643b5a5e`. The flag at +1 is
one for equality only when neither operand is 255. The counter increments
through 254 and restarts at zero from 254 or 255. `0x63d91f12` reads
the flag. With stable settings, initial counter zero, tag 2 and a clear
valid byte, the original windows produce the following sequence.

| Callback | Phase before → after | Build | Pointer / request | Valid and enable | Window transfer |
| ---: | --- | --- | --- | --- | --- |
| 1 | 0 → 1 | No | 0 / 0 | 0 | No |
| 2 | 1 → 2 | Yes | Bank 0 / 1 | 0 | Yes |
| 3 | 2 → 3 | No | 0 / 0 | 1 | No |
| 4 | 3 → 3 | No | 0 / 0 | 1 | No |

At tag 3 the third pass stays in phase 2. It issues the unchanged bank
again without rebuilding, and the fourth pass clears the request.
Tags 0 and 255 both leave the request set through pass four. Separate
cases start the counter at 253, 254 and 255. The matched transition in
phase 2 sets the selected byte at `0x643b0c4c + bank`. The develop
path builds, requests and sets valid on the same invocation. These
are observed CPU predicates, with no evidence of a hardware completion
signal or an actual frame interval.

The pointer and request at `O+0x14/+0x18` pass through
`C+0xac/+0xb0` and the adapter `0x63d9307c` to the LUT stage at
+0x14/+0x18. The two calls to `0x63bea654` at `0x63beaeca` and
`0x63dc6c14` reach `0x63cc5cd4` when the selected object and request
are present. A missing grid object suppresses this transfer independently
of chroma. The setup writes zero to base+0x15d40. The transfer then writes
one, copies the following contiguous source slices to the supplied base
with the stock ARM copy routine, and writes zero to base+0x15d40.

| Destination offset | 0x17000 | 0x17200 | 0x17300 | 0x17400 | 0x17500 | 0x17600 | 0x17700 | 0x17800 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Bytes | 300 | 240 | 240 | 192 | 200 | 160 | 160 | 128 |

Per extraction and profile, 208 builds generated 84,240 packed nodes.
The model matched 26,606 nonlinear conversions and 217 transfers, including
repeated requests. Reassembling the eight fragments reproduces every
packed byte. The negative cases leave the unused banks, inactive object
and gaps intact. The targets are write-only private sinks. This does not
establish which bank is sampled by the ISP, a color standard for the
matrix, or the camera's pixel response. A useful next test would compare
matched image-derived probes at the two zero-displacement controls and
their adjacent nodes.
