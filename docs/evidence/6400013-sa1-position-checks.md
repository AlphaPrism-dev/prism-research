# E6400013 — Distinguish an interior SA1 start from a normal ring start

2026-12-27. ILCE-6400 v2.00 in QEMU 11.1.3. Two immutable
recording states were replayed under two policies. Two further
cold boots used the ordinary movie keys with no debugger,
single stepping or instruction plugin.

**The original DSP and the new opt-in model agree on both
512-byte results.** The two states came from the third movie
of [the rejected lu2-30 attempt](6400011-static-luma-series.md).
The original receipt stays rejected. Both independent runs of
the model with the original policy also left those requests
pending.

## Where the measurements differ

Both rings started at `0x3e842400`. All four initial cursors
pointed to `0x3e843d08`. The retained producer at +0x1e4 held
`0x3e844988` in both observations, 3,200 bytes beyond that
position. Only the producer at +0x1e0 differed between the
recording and end cuts.

[The independent ARM and DSP investigation](https://github.com/AlphaPrism-dev/prism-research/pull/1667)
compares the two positions and their original scalar completions.
The original terminal operation changed the bank, consumed start
and published 3 in that order. The new [device option](https://github.com/AlphaPrism-dev/emulators/pull/23)
checks mode 9, the original inputs, both producers and the retained
position before permitting the same terminal operation. A different
initial position in even one of the four fields rejects the request.

The [collector](../../tools/research/_qemu_sa_zoom_release.py)
records the position in each half of a pair when explicitly
requested. The pair must keep the same origin. On the interior
path the recording must show bank zero, the end bank one and
the unused producer must match the measured step modulo capacity.
The original completion test still requires an active recording
and the matching signal, token and driver transition. A pending
share with signal 2 cannot qualify as a released movie.

## Fresh recording controls

| Run | XAVC S choice | Pictures per MP4 | Stereo frames at 48 kHz | Start positions |
| --- | --- | --- | ---: | --- |
| wphd | HD 60p 50M | 180, 150, 150, 150, 180 | 648,648 | Five at the base |
| wp30 | 4K 30p 100M | 75, 75, 75, 75, 75 | 600,600 | Five at the base |

These ten movies cover 1,185 decoded pictures, 1,249,248 stereo
frames and 260,091,905 MP4 bytes. Both edit policies matched the
visible input and both tracks had the same duration. All five
recordings on each card used group zero. The [observation ledger](manifests/6400013-sa1-position-cuts.csv)
includes each origin, both bank values, the two full-share hashes
and all per-file replay inputs. The paired timeline reports
matched under Python 3.15.2 and optimized 3.13.18 in opposite order.

All twenty new position cuts were at the base. The positive
interior comparison relies on the saved lu2-30 pair and isolated
device tests. There is no new observation of a spontaneous
interior start or a measurement of its physical frequency.
The actual input register before that earlier start was not
recorded. Physical timing and ordinary filtering remain open.

## Inputs and setup

Use [the combined recording setup](6400012-cold-channel-series.md#inputs-and-setup)
with the later [emulators #23](https://github.com/AlphaPrism-dev/emulators/pull/23)
at `4c98ea6520c48de1f6fce639a4710264bb66137c`. The system used here had
SHA-256 `f8dff5003d559beafb7ee4829b54163633e824a3d0066068d56b85eea39c4e5f`.
Supply the reviewed digest of your own executable. Append
`--zoom-nr-interior-start` to the capture command. It requires
`--zoom-nr-release on`. The collector checks the actual Boolean
property on SA1 before sending menu input.

```sh
record_position_checks() {
    output_name=$1
    shift
    python -m tools.research.qemu_gop_capture --updater "$updater" --data-dir "$work/data" \
        --qemu-dir "$A6400_QEMU_DIR" --system-sha256 "$system_sha" --out "$work/$output_name" \
        --gop-fidelity --thumbnail box8 --second on --recordings 5 --hold 23 \
        --settle 28 --zoom-nr-release on --zoom-nr-interior-start \
        --imola-static-luma --wait-encoder --cold-channel on "$@"
}
record_position_checks wphd --mode hd --hd-clock
record_position_checks wp30 --mode 4k30 --uhd-clock
```

Use the [same per-file timeline check](6400011-static-luma-series.md#inputs-and-setup)
with the receipt-specific hashes. For the isolated device controls,
use the [emulator checkout](https://github.com/AlphaPrism-dev/emulators/blob/4c98ea6520c48de1f6fce639a4710264bb66137c/emulators/qemu-a6400/README.md#interior-start-positions)
with `A6400_SABIN_DIR`, `A6400_ZOOM_NR_PRESET` and
`A6400_ZOOM_NR_TERMINAL` pointing to the verified local inputs.
The last variable names the `lu2-30/zoom-nr` subdirectory.
These inputs contain firmware and private guest memory. Keep
them outside version control.
