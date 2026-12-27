# SPICA and CCNR research map (Phase 0 scaffold)

This page is the working map of the SPICA 2D polynomial engine at `0xF3810000` /
`0xF3910000` and the register banks the `av-cam` driver calls APL and the QEMU
models call CCNR at `0xF3850000` / `0xF3950000` / `0xF3A50000`. It is a **Phase 0
scaffold**: it records what is already measured or cited, assigns every item to
one shard, and states the questions a worker must answer. It does not claim that
any block has been reimplemented or verified. The page around the
generated status block is hand-written; the block is regenerated from
`docs/spica-map/` and must not be edited by hand.

| Item | Value |
| --- | --- |
| Input | `firmware/extracted_a6400/firmware.tar_unpacked/0700_part_image/dev/nflasha3_unpacked/av-cam.bin` |
| SHA-256 | `90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e` |
| Size / format | 16,674,456 B, flat `ORIL` v4 at `0x635c6000` |
| Index | `artifacts/analysis/avcam-map/avcam_map.sqlite` (built by `tools.research.avcam_indexer`) |
| Shard data | `docs/spica-map/denominators.json`, `docs/spica-map/shards/*.json` |
| Generated block | the `SPICA-STATUS` block below |

> The image identity above is the one E0602, E0604, E1816 and E2128 pin. A
> different revision has different addresses: build the index and this map only
> from the matching bytes.

## 1. Sources this scaffold reads

Only the following sources seeded items, and every item cites one of them:

| Source | What it contributes |
| --- | --- |
| [E0602](evidence/0602-sabin-dcv-psf-and-spica-tap-mtf-vs-arri.md) | `/usr/sabin/` `spica_musashi_mov_4k_*` tap tables and their role (sabin half of the record only) |
| [E0603](evidence/0603-a6400-arri-spatial-texture-emulation-synthesis.md) | synthesis context for the `av-cam` SPICA/APL taps |
| [E0604](evidence/0604-av-cam-dcv-psf-spica-ram-addresses-and-prototypes.md) | shared loader global `0x6435cc38`, `spica_4k_sizes` at `0x6435fe90` |
| [E0605](evidence/0605-live-a6400-msc-dcv-psf-spica-state-check.md) | live MSC read of those addresses |
| [E1816](evidence/1816-avcam-spica-zoom-and-noise-reports.md) | the two YC report windows, formats and logger entry |
| [E2128](evidence/2128-avcam-native-spica-zoom-and-noise-report-text.md) | native text and arguments of the same reports |
| [E0845](evidence/0845-avcam-yc-pin-token-scan-and-callers.md) | `YC_PIN` token scan across the stock images and its indexed callers |
| [E0846](evidence/0846-avcam-spica-4k-tap-descriptor-boundary.md) | the original 4K descriptor store at `0x64351e44` |
| `map:spica` (`docs/map/sources/spica.toml`) | current claims, corrections and frontiers F01-F04 |
| [Open Gate handoff](OPEN_GATE_RESEARCH_HANDOFF.md) | dual-stripe geometry words and the YC_PIN backlog entry |

`YC_PIN` is present in every distinct stock `av-cam` image in the checkout, in two
symbol clusters: encoder/stream control (`CdYCPinSender`, `STATE_YC_PIN_WAITING*`,
`sfmc_dec_yc_pin.cpp`, `ApiYcPin*`) and the VDF display path (`VDF_YC_PIN_INDEX`,
`VphUpdateYuvCall*`, `VdfDisplayCmdSet*OutPin.cpp`). E0845 counts the occurrences and
traces the indexed callers. [E3000005](evidence/3000005-spica-movie-yc-handoff.md)
follows the recording row and the SFMC wait through the encoder-side code.
The relationship to the VDF display path remains open.

### Movie tap replay

[E3000001](evidence/3000001-spica-movie-tap-aif.md) follows the ILCE-6400
movie path from a cached four-file request to AIF register writes. The reader
at `0x6392d7b2` uses the primary record at `0x64351e44` or its HS copy at
`0x6434dce4`.
The selected length and address reach unit offsets `+0x1324` and `+0x1320`.

[E3000002](evidence/3000002-spica-vd-pre-frame-selection.md) replays
seven VD_Pre publications on saved preview and HD recording states.
The YC callback reads the DCV pointer at `0x64355f20`. None of the
tested windows reads the 16-byte tap copy at `0x64355f24`. The saved
movie tasks use the primary vector. A counter fixture admits the
resource requests, with DMM and RC still outside the later AIF replay.

[E3000003](evidence/3000003-spica-scheduled-movie-taps.md) follows the stock
menu and MOVIE button through scheduled HD and 4K tasks in QEMU. The split
path submits the first pair to channels `0x34` and `0x37`. Zooming across
the HD threshold changes the address at `0xf3811320` before the retained
ratio reaches the second selector. That result chooses tables for a
32-word core register block. U-05 remains partial pending a device-side
read of the selected span and a measured image effect.

[E3000004](evidence/3000004-spica-stripe-geometry.md) follows the two
image paths beside those tap channels. The 4K job gives RC the horizontal
intervals `[0,1984)` and `[1856,3840)`. SPICA uses local origins of zero.
Each APL bank programs 1920×540 and 1920×2160. The two full-width
records have separate DMM owners. Actual pixel disposal or blending at
the seam remains open.

[E3000007](evidence/3000007-spica-apl-output.md) identifies the two
width fields. The 1440×920 key returns 1472 for the buffer and 1440
for the image. Both fields are 3840 for the 4K pair. The right
call takes the saved left MBL address plus 1920. Two additional
eSRAM addresses alternate independently. The physical byte pitch
and image packing remain unverified.

### Movie REC pin

The split caller offers the full record to slot 1 at `0x639195de`.
[E3000005](evidence/3000005-spica-movie-yc-handoff.md) locates the
active pair, numeric buffer width, picture address and metadata index.
The HD SizeH control gives 1440×1080 nominal, 1440×920 active and
buffer width 1472. In split controls, changing Asp alters a tag while
the image arguments remain 3840×2160 with buffer width 3840.
The SFMC wait advances on the combined video and audio notifications.
IMOLA can already have queued pictures.

[E3000006](evidence/3000006-spica-movie-yc-binding.md) connects the
scheduled owner to the DMM reply and reader +0x3c. The address and
the separately allocated metadata index reach different fields in
the picture message. All 300 observed addresses match the input at
`0x639d131c`. Hardware fetch and any 3:2 producer remain open.
The original P2B questions below retain the historical scope of the shard.

#### Inputs and setup

Use the repository Python environment and the local updater image pinned above.
The [verifier](../tools/research/spica_tap_replay.py) checks the image directly.
The test cases below use constructed inputs only.

```sh
python -m tools.research.spica_tap_replay firmware/extracted_a6400/firmware.tar_unpacked/0700_part_image/dev/nflasha3_unpacked/av-cam.bin
python -m tools.research.spica_stripe_replay firmware/extracted_a6400/firmware.tar_unpacked/0700_part_image/dev/nflasha3_unpacked/av-cam.bin
python -m unittest tests.test_spica_tap_replay tests.test_spica_stripe_replay -q
```

The [saved-frame verifier](../tools/research/spica_frame_replay.py) additionally
needs the extracted movie DCV table and three private E8146 RAM samples.
See [input identities and commands](evidence/3000002-spica-vd-pre-frame-selection.md#inputs-and-setup).

The [REC verifier](../tools/research/spica_yc_replay.py) uses the updater
and [five retained HD cuts](evidence/3000005-spica-movie-yc-handoff.md#inputs-and-setup).
It also accepts the private 4K traces for a separate callback check.

The [binding verifier](../tools/research/spica_yc_binding.py) uses the updater
and [three retained QEMU runs](evidence/3000006-spica-movie-yc-binding.md#inputs-and-setup).
It also checks the earlier 14 timing traces when supplied.

The [APL output verifier](../tools/research/spica_apl_output.py)
checks all 19 keys from the updater alone. The [optional archive](evidence/3000007-spica-apl-output.md#inputs-and-setup)
adds the original 24p, 30p and HD programs and two paused controls.

For fresh WBI runs, see [the QMP capture and Rust trace checks](../tools/native/spica-wbi/README.md).

## 2. How the denominators are built

`tools/research/spica_indexer.py` reads the shared av-cam index and keeps only
what the declared windows and the cited records establish:

- an **MMIO page** is in scope when the index records a literal load inside a
  declared window; an unmeasured page is not invented;
- a **function** is in scope when it loads a measured page, or when a record
  names its entry address exactly;
- an **anchor** is an address, offset, format or function range that a cited
  source pins exactly; every anchor carries an address pinned by a record;
- a **tag** is a string tag an evidence record interprets (`Zoom`, `Vol`).

The indexer writes to `artifacts/analysis/spica-map/` only. The reviewed copies
under `docs/spica-map/` are what the dashboard and the renderer read.

```powershell
# build the shared index from the identity-matched image
.\venv\Scripts\python.exe -m tools.research.avcam_indexer index `
    firmware\extracted_a6400\firmware.tar_unpacked\0700_part_image\dev\nflasha3_unpacked\av-cam.bin `
    --out artifacts\analysis\avcam-map

# export denominators and shard skeletons (git-ignored)
python -m tools.research.spica_indexer build `
    firmware\extracted_a6400\firmware.tar_unpacked\0700_part_image\dev\nflasha3_unpacked\av-cam.bin `
    --avcam-db artifacts\analysis\avcam-map\avcam_map.sqlite `
    --out artifacts\analysis\spica-map `
    --map-out artifacts\analysis\spica-map\tmp_shards

# read-only validation and page refresh
python -m tools.research.spica_dashboard --check --out docs\spica-map
python -m tools.research.render_spica_status --write
python -m unittest tests.test_spica_phase0 -q
```

## 3. States

| State | Meaning |
| --- | --- |
| `UNMAPPED` | The subject or address is named, but its contract is unknown. No address-pinned item stays here. |
| `LOCATED` | The address and its role are known from a cited source. |
| `DECOMPILED` | Control flow and data are written down. |
| `SPEC_READY` | A replayable contract exists. |

A percentage is a reading of these states over the tracked objects, not a claim
that the block works. The skeleton starts most items at `LOCATED` only because a
record pins their address; the questions below remain open.

## 4. Shard ownership

| Shard | Phase | Question it must close |
| --- | --- | --- |
| `P1A_spica_core` | 1 | Control, kick and IRQ layout of `0xF3810000..0xF3811FFF`, the Q11 monomial inputs, and the 3:2 Open Gate height limits. |
| `P1B_ccnr_block` | 1 | Stripe overlap maths on `0xF3850000..0xF3851FFF`, the 2160 versus 3:2 height checks, and whether CCNR and APL are one block or two roles. |
| `P1C_open_scope` | 1 | [Movie tap record and AIF span](evidence/3000001-spica-movie-tap-aif.md) and [saved HD frame selection](evidence/3000002-spica-vd-pre-frame-selection.md). Verify the scheduled 4K fetch and resulting image. |
| `P2A_dual_stripe_split` | 2 | How a 4K frame splits into the `0xF3011000` / `0xF3111000` tiles and hands off to SPICA/CCNR. |
| `P2B_yc_pin_handoff` | 2 | [Recording row and SFMC wait](evidence/3000005-spica-movie-yc-handoff.md), [DMM binding and metadata lifetime](evidence/3000006-spica-movie-yc-binding.md). Verify physical image transfer. |
| `P2C_open_scope` | 2 | The two YC report windows; scope is open until a reviewed move names their owner. |
| `P9R_residue` | 2 | Record-pinned items whose owning shard is not decided: the loader state, the tap loader and the report formats. |

[E0901](evidence/0901-yc-clamp-diagnostic-arguments.md) corrects the
E0869/E0880 labels retained in the P2A shard. Both diagnostic routines
pass values from the `0xf301118c` and `0xf311118c` banks to the ARC clamp logger.
The NR_STL clamp inputs start at `0xf3014a00` and `0xf3114a00`.
The geometry and handoff remain open.

<!-- BEGIN SPICA-STATUS (generated by tools.research.render_spica_status from docs/spica-map/; edit the shard JSON, not this block) -->

## Generated status (Phase 0)

- image sha256 `90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e` (16,674,456 B), ORIL base `0x635c6000`
- scope: 7 windows, 12 measured MMIO pages, 2 tags, 35 anchors, 18 functions
- **overall maturity 97.61 %** over 67 tracked objects; states: UNMAPPED: 0, LOCATED: 0, DECOMPILED: 4, SPEC_READY: 63

| Shard | Phase | Owner | Items | Functions | UNMAPPED | LOCATED | DECOMPILED | SPEC_READY | Maturity |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `P1A_spica_core` | 1 | unassigned | 13 | 3 | 0 | 0 | 0 | 16 | 100.00 % |
| `P1B_ccnr_block` | 1 | unassigned | 17 | 9 | 0 | 0 | 0 | 26 | 100.00 % |
| `P1C_open_scope` | 1 | unassigned | 1 | 0 | 0 | 0 | 0 | 1 | 100.00 % |
| `P2A_dual_stripe_split` | 2 | unassigned | 8 | 3 | 0 | 0 | 4 | 7 | 85.45 % |
| `P2B_yc_pin_handoff` | 2 | unassigned | 3 | 0 | 0 | 0 | 0 | 3 | 100.00 % |
| `P2C_open_scope` | 2 | unassigned | 0 | 0 | 0 | 0 | 0 | 0 | 0.00 % |
| `P9R_residue` | 2 | unassigned | 7 | 3 | 0 | 0 | 0 | 10 | 100.00 % |

### `P1A_spica_core` - SPICA core: units 0 and 1 register block

Deliverable: Register map with write order, completion condition and the height limit for a 3:2 dual-stripe frame.

- Which addresses inside 0xF3810000..0xF3811FFF carry the control word, the kick/start bit and the completion or IRQ source, and in what order may they be written?
- What are the 3:2 Open Gate height limits of the engine: does it constrain the tile height, the number of tiles, or only the output frame?
- What do +0x34 (pbl_clkctl) and +0x38 (SYSV slot) select, and what breaks when they disagree with the SYSV frame clock?

### `P1B_ccnr_block` - CCNR engine and APL register banks

Deliverable: Stripe geometry contract: overlap rule, height checks and the input/output frame addresses.

- How do the stripe overlap rows combine when two tiles are written into one output: by discard, by blend, or by a programmed overlap height?
- What is the 2160 check (3840x2160 canvas) versus the 3:2 Open Gate height, and which register carries the limit?
- Is the engine at 0xF3850000 one block named CCNR and APL, or two roles over one window (SPC07)? Which offsets belong to which role?
- What do +0x418/+0x428 and +0x420/+0x42C/+0x450 address (input strips and two alternating frames), and where does chroma live?

### `P1C_open_scope` - SPICA/CCNR ingest and loader path (scope open)

Deliverable: Correlate the programmed tap address and length with a DMA read and a measured output change.

- Which settings admit the size mirror stores at 0x6435fe90, bypassed in the E3000003 runs, and who reads the mirror afterwards?
- Which shard owns the shared dcv_psf/spica loader global at 0x6435cc38: this one or the imaging pipeline?
- Does a scheduled 4K frame fetch the selected span on channel 0x34 or 0x37, and does any path beyond the tested HD and 4K workers read the VD_Pre tap copy at 0x64355f24?

### `P2A_dual_stripe_split` - Dual-stripe 4K left/right tile split

Deliverable: Tile-split contract: geometry words, handoff point and completion.

- How is a 4K frame split into the left and right tiles, and does each tile carry its own SPICA/CCNR job or one job with two strip descriptors?
- Which of 0xF301118C/0xF3011198 and 0xF3011204 is in_h, v_step and stride, and what does the difference between the stripe bases change?
- Where does the split hand off to 0xF3810000/0xF3850000, and what signals that a stripe is complete?

### `P2B_yc_pin_handoff` - 4K 3:2 Open Gate YC_PIN handoff

Deliverable: A located YC_PIN producer/consumer chain with the advance trigger, or a reviewed statement that the handoff is not in this image.

- Where in av-cam.bin (or in the YC descriptors) does the name YC_PIN occur, and what produces and consumes it? E0845 answers the occurrence half; the producer/consumer direction is still open.
- Which producer ISR chain and which descriptor rings carry the YC pin, and what is the exact trigger that advances ENC_WAIT_ENCODE out of "state yc pin waiting"?
- Is the QEMU-only ENC_WAIT_ENCODE stall a missing model, a missing ring, or a genuinely unprogrammed SPICA/CCNR handoff?

### `P2C_open_scope` - SPICA/CCNR reporting and diagnostics (scope open)

Deliverable: A scoped reporting note, or a reviewed decision that this shard has no items.

- Which caller stages the live zoom, threshold and noise values that the two report windows format?
- Do the TapStep and noise reports gate a hardware path, or only a log line?
- Should the report windows, the formats and the logger move here from P9R, or stay in the residue with the tags?

### `P9R_residue` - Residue: SPICA-adjacent items without an owner yet

Deliverable: Each residue item moved to an owner in a reviewed change, or kept here with a reason.

- Which shard owns the shared 0x6435cc38 global once the imaging pipeline also claims it?
- Does the tap loader belong to P1C, the sensor readout, or the encoder path?

A state is what a cited source establishes: `UNMAPPED` (named, contract unknown), `LOCATED` (address and role known), `DECOMPILED` (control flow and data written down), `SPEC_READY` (a replayable contract exists). An address pinned by a record is never `UNMAPPED`. The table repeats the graded state of every tracked item and function; the per-shard `status` field in the shard JSON is a bootstrap marker, not an input to the score. The prose above and below this block is hand-written.

<!-- END SPICA-STATUS -->

## 5. Working a shard

1. Read the cited record and the shard's question before touching `state`.
2. Change one item, cite the exact source that moved it, and keep the shard's
   `scope` counters equal to its item lists.
3. Run `python -m tools.research.spica_dashboard --check --out docs/spica-map`.
   A missing, duplicated or uncited item is an error, not a warning.
4. Regenerate the status block with `render_spica_status --write`; do not edit
   inside the markers.
5. A state above `LOCATED` needs a replayable or written-down contract in an
   evidence record. Planned work stays a question.

## 6. Limits

- This map covers only the declared windows. The `dcv_psf` deconvolution tables,
  the `PP_Detail` maths, VPH display and the optical/ISP path are out of scope.
- The QEMU `ENC_WAIT_ENCODE` stall is a model boundary, not evidence that the
  handoff is missing from this image.
- Nothing here authorizes a camera write or a `/dev/mem` read; the standing
  rules in `AGENTS.md` still apply.
