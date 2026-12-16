# ZV-E10 2.02 native color parameter and porting reference

Target: first-generation ZV-E10, firmware 2.02, av-cam.bin. The runtime mapping describes ZV-E10-Custom-LUT v0.3.3. These image-processing stages let the camera apply custom looks, such as film-style tone and color, to still photos and recorded video, with live-view preview. Function addresses below are file offsets. Runtime virtual address equals file offset plus 0x635C6000. Expressions such as B[3]+0x50 denote object-relative fields. B, T and S are analysis labels. Locate corresponding producers and consumers independently on the ILCE-6400.

## Matrix and chroma

| Offset or field | Role and evidence |
| --- | --- |
| 0x822740 | Style coordinator, parent anchor for matrix, chroma, grid and publication paths. |
| 0x53AAA4 | Chroma producer. Eight signed 16-bit effective terms at B[3]+0x36. The result is conditionally copied to B[2]+0x6A. |
| 0x53BA04 | Matrix producer. Nine signed 16-bit terms at B[3]+0x50 and a transposed representation at T+0xAE. |
| 0x53C268 | Tail-call publisher. Trace the output arguments to determine which active fields are consumed. |
| B[3]+0 and +1 | Active style identifiers. Observed pairs: Standard 0/0, Vivid 1/1, Portrait 2/2. |

Factory bank 0x30001 is an anchor for source matrices and chroma. Runtime tracing found Vivid coefficient index 1, while the static recipe had suggested slot 5. The plugin's post-calculation design preserves factory source tables. The tagged build script enables dynamic chroma for its normal build. The table below describes that configuration.

Trace producer output, conditional copy, publication and consumer in that order. Identify the destination's lifetime and whether an intermediate copy makes one field stale. Use an asymmetric matrix to detect transposition, and compare effective chroma at fixed and changed white balance. The exported 24 terms contain eight base terms and two eight-term correction groups. The live eight-term object contains the effective coefficients after calculation.

## Grid selection, source, packing and refresh

| Offset or object | Meaning |
| --- | --- |
| 0x539918 / 0x539C98 / 0x822EC6 | Grid and auxiliary path anchors. Identify source selection, generator and downstream consumer separately. |
| B[3]+0x64 | Runtime source pointer, potentially byte-aligned. Source record is 1,280 bytes. |
| B[3]+4 / +0x68 | Selector and generation-branch fields. Vivid grid bank 0x30006 is a source anchor. |
| 0x539280 | Grid generator containing the branch called ConvSD == 1. |
| 0x538DD0 / 0x538D94 | Color-difference expansion and compression readers. |
| 0x90F844 / 0xA17921 | Expansion and compression table file offsets. |
| 0x90F4FE | Logical-to-physical permutation table anchor. |

The source grid has three 405-byte planes starting at offsets 0, 405 and 810, followed by 65 trailing bytes. The public codec reads plane elements as signed bytes. The generated grid has 405 little-endian 32-bit words, 1,620 bytes total. For logical node i, store the word at physical index perm[i]. The three corrections lie in [−64,63]. Store each as its low seven bits in fields starting at bits 16, 8 and 0. The sign bit within each field is bit 6. Example: the triplet (−64,−1,63) gives word 0x00407F3F and bytes 3F 7F 40 00. Use a one-node test at an index moved by the permutation to detect reversal.

Source edits required a style switch to regenerate the grid in the documented experiment. Restoration required the same trigger. The post-calculation path has a different boundary. Capture the generated 1,620-byte block and follow the pointer accepted by the consumer. The tagged implementation switches a pointer in the destination descriptor, as detailed below. The ConvSD conversion branch and the fitted pixel-response model have separate validation data. Five published ILCE-6400 expansion nodes match the ZV-E10 table. Full-table identity and hardware interpolation remain open.

## Installed sites in the v0.3.3 dynamic-chroma build

| Function | File offset | Runtime address | Tagged implementation |
| --- | ---: | ---: | --- |
| Coordinator entry | `0x822740` | `0x63DE8740` | `zvc_fl24_coord_entry` |
| Chroma reader detour | `0x53A85E` | `0x63B0085E` | `reader_detour`, gated on the expected consumer context and full chroma mode |
| Packed-grid adapter | `0x8264A8` | `0x63DEC4A8` | `grid_adapter_entry(dest, compact)` |
| Shared EC Gamma selection | `0x61A182` | `0x63BE0182` | `ec_gamma_entry` |
| EC Gamma return | `0x61A598` | `0x63BE0598` | `ec_gamma_return` |
| Movie Gamma submission (primary, v0.4.2+) | `0x8549B2` | `0x63E1A9B2` | `movie_gamma_submit` |
| Movie Gamma submission (secondary, v0.4.2+) | `0x854AAA` | `0x63E1AAAA` | `movie_gamma_submit_alt` |
| Working style copy | `0xB990` | `0x635D1990` | `style_copy_entry` |

The build script enables dynamic chroma. The installer selects the coordinator entry and reader detour under that configuration. It also defines a legacy coordinator site at runtime `0x63DE876E` for an alternate build path. The site table and address constants take precedence over comments when interpreting the tagged implementation.

**Matrix.** After running the native stages in their original order, the coordinator applies the active snapshot before the final native continuation. With the matrix enabled and the relevant pointers valid, it writes nine signed 16-bit entries to `B[3]+0x50` and writes the transposed layout to `T+0xAE`; the second write uses index order `0,3,6,1,4,7,2,5,8`. Here `B[3]` is the pointer loaded from `B+0x0C`; `T` is the pointer loaded through the first pointer in `B`.

**Dynamic chroma.** The reader detour checks the caller context and full chroma mode before populating the consumer's 48-byte output. With eight signed 16-bit values per group, offsets 0, 16 and 32 receive the corrected base, corrected base plus the first delta group, and corrected base plus the second delta group. The corrected base includes the correction returned by the native helper at runtime `0x63B024B5` (Thumb function pointer). The coordinator may then adjust the effective eight-term result. It writes `B[3]+0x36` and also `B[2]+0x6A` when both `S+3` and `S+1` are nonzero and the secondary pointer is present. This post-stage requires valid objects and zero flags at `S+0x4E` and `S+0xC4`. It skips the adjustment when the detour already applied the recipe, strength is 10 and saturation adjustment is zero. Without a detour hit, the post-stage can derive the effective output from the base and the native correction helper.

**Packed grid.** The adapter copies 18 bytes from `compact+0x99` to the start of `dest`. The native packed-grid pointer is the little-endian word at `compact+0xAC` and the native enable byte is at `compact+0xB0`. The adapter writes the selected pointer at `dest+0x14` and the enable byte at `dest+0x18`. With an active grid, these refer to the plugin-owned packed buffer and enable value 1. The block contains 1,620 bytes elsewhere in memory. The adapter tracks each destination descriptor that received a nonzero custom grid. On bypass or disable, a tracked descriptor receives the native pointer and enable value, or an enabled zero grid if the native pointer is null. Ordinary bypass passes the native fields through. The tracking records descriptor handoff. Downstream image processor consumption is unconfirmed by the adapter.

## Shared EC Gamma selection and buffer lifetime

The tagged v0.3.3 implementation selected a custom curve inside the native EC Gamma routine for live view, still capture and movie. Real-hardware testing on ZV-E10 FW 2.02/2.03 later showed that relying solely on the upstream `EC_Gamma` hook can silently fall back to the stock curve in **Movie mode** (due to upstream mode/table gating or downstream stock overwrite), leaving only saturation active. In **v0.4.2**, still capture and live view remain on `EC_Gamma` (`0x63BE0182`), while Movie mode restores submission-layer 96-point resampling at `0x63E1A9B2` and `0x63E1AAAA` onto the final 9-knot axis supplied by the stock buffer (still stepping aside cleanly when LUT is Off or Picture Profile / Picture Effect is active). The entry hook changes the selected record pointer in the existing native frame. It allocates no extra stack space and makes no firmware calls. The continuation reconstructs the native settings read and condition flags. Native processing and the original return sequence remain in use.

The control path prepares Standard and G0S1 records before publishing a slot. Each record contains 96 curve values and nine exponent words. The control path resamples the G0S1 curve ahead of time. The runtime segment order used for that resampling is `0,1,3,2,5,4,7,6,8`. At selection, a generation check and reader-count increment are performed together. The return path releases the pin for the record consumed by the native routine. A writer skips pinned slots, and a stale selection cannot pin a recycled slot. Unsupported selections pass through to the native path.

## Standard working baseline and stock-mode bypass

While a custom look is selected, `style_copy_entry` forces a Standard working style in the runtime copy, preserving the surrounding native stores. The coordinator also reconciles the style slots in the descriptor and relevant downstream copies after the first native stage. The extra still-state copy is scoped to the known still caller. This covers looks applied over a saved black-and-white or sepia style without changing the saved style choice.

Picture Profile or Picture Effect takes priority over the custom look. The working style copy, coordinator, Gamma selector and grid adapter check those modes and use their native paths or restore the native descriptor as appropriate. When the stock effect is disabled, the selected custom look can resume.

Evidence: [installer and address constants](https://github.com/dino2048/ZV-E10-Custom-LUT/blob/v0.3.3/src/fl4_kmod/module_fl4.c), [wrappers and output writes](https://github.com/dino2048/ZV-E10-Custom-LUT/blob/v0.3.3/src/fl4_kmod/stub_fl4.c), [build configuration](https://github.com/dino2048/ZV-E10-Custom-LUT/blob/v0.3.3/src/fl4_kmod/build_fl4.py). The [ARM emulator tests](https://github.com/dino2048/ZV-E10-Custom-LUT/blob/v0.3.3/src/zvc_boot/test_fl4_arm.py) cover native pass-through, both 96-point axes, working style restoration and four pinned readers across publishes. This note records the tagged implementation and its test coverage. Independent ILCE-6400 validation is still needed.

## Validation sequence

1. Record firmware identity, function offsets, call frequency and consumed object fields. Compare observed producer output with the destination immediately before publication.
2. Run baseline, one-stage change and restoration with a fixed scene, exposure and white balance. Check live view, still photos and recorded movies independently.
3. Validate style switching, preset changes, disabling the effect and restart. Check whether downstream state regenerates and whether a modified value is copied into settings.
4. Add the full look only after individual stages pass. Attach the firmware build, mode, input recipe, changed fields and observed images to each result.

Sources: [ZV-E10 development notes](https://github.com/dino2048/ZV-E10-Custom-LUT/blob/main/docs/bionz-x-dev-notes.en.md), [grid codec](https://github.com/dino2048/ZV-E10-Custom-LUT/blob/main/training/zve10_grid_forward.py), [release history](https://github.com/dino2048/ZV-E10-Custom-LUT), [ILCE-6400 evidence](https://github.com/ivica00/bionz-x-research/issues/1186).
