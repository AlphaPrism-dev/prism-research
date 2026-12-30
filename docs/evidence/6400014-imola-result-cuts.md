# E6400014 — Check the final IMOLA ring generation across movie restarts

2026-12-27 UTC · ILCE-6400 v2.00 · QEMU 11.1.3 · two cold WBI boots · no instruction plugin or debugger

**The original guest closed five movies on each card.** The HD boot
used channel 0 throughout. The UHD boot used 1, 2, 3, 1, 2. In every
closed movie the announced and processed cursors agreed on all four
groups. The active slots agreed with the channel, packet order,
picture numbers and terminal STOP implied by the encoder report.

The [P75 interrupt study](https://github.com/AlphaPrism-dev/prism-research/blob/6d6610ffb21c835cd839921dd2fa6dbc7e844179/docs/evidence/1300033-avcam-imola-irq.md)
follows complete guest messages. This experiment uses QMP alone
to check the final state across repeated starts. It needs no trace
of the interrupts. The model still supplies the encoder output.
Physical readiness and native MIPS encoding remain open.

## Ten complete movies

| Run | Format | Channel sequence | Pictures per file | Stereo frames at 48 kHz | MP4 bytes |
| --- | --- | --- | --- | ---: | ---: |
| rbhd | HD 60p 50M | 0, 0, 0, 0, 0 | 210, 180, 180, 180, 180 | 744,744 | 109,077,559 |
| rb30 | UHD 30p 100M | 1, 2, 3, 1, 2 | 90, 75, 75, 75, 75 | 624,624 | 171,987,070 |

The [per-file ledger](manifests/6400014-imola-result-cuts.csv)
includes raw cut identities, the retained record digests, independent
timeline outputs, driver and PCM ring digests, static plane, audio
release checks and card identities. The FAT32 directory and chains
were checked independently of the mtools export. Both exports and
sidecars agreed. Every recording had a distinct material identity
within the card, a matching MP4, XML and thumbnail, matching track
durations and a return to the expected preview resources.

All 1,320 pictures matched the sampled monochrome input under both
edit policies. All 1,369,368 stereo frames matched the original guest
audio rings without a missing prefix. Each SA1 pair showed the expected
bank transition and signal 3. The source remains synthetic.

## What survives in memory

The fixed directory at `0x81d800c0` describes four groups and 256
positions each. Each group consists of a 64-byte command slot and
a 16 KiB result ring. INIT publishes in group zero. START, two results
per picture and STOP use the selected group. A clip with N pictures
therefore accounts for 2N+3 results across the groups.

For each group with K records, the final index is `(K-1) mod 256`.
The phase is the low bit of `ceil(K/256)`. At boot an unused group
has position 255 and phase 0. The collector reads both copies of
the positions and both phase arrays in one pause. It checks END
in the control slot, the last frame number in the selected command
slot, both picture identifiers in the live result sequence and
the status and type of every retained record.

| Run | Results implied by complete reports | Live records checked | Already overwritten |
| --- | ---: | ---: | ---: |
| rbhd | 1,875 | 1,280 | 595 |
| rb30 | 795 | 795 | 0 |

Only the **2,075 retained records** were available in the final cuts.
For the first HD movie the 423 results leave the cursor at 166,
phase zero. The other four HD movies each leave it at 106, phase
zero. High-level counts and the last position cannot reconstruct
the overwritten records or identify a unique recording.

In UHD movies two and five, group 2 has 152 records and group 0
has the single INIT. The live record hashes match. The complete cut
hashes differ. Of the 1,162 changed bytes, 13 are in inactive group 1
and 1,149 are in inactive group 3. This is why the verifier authenticates
all bytes while interpreting only the current generation. In contrast,
the last four HD cuts are byte-identical despite distinct MP4 files.
The individual parent receipts, timing reports and file hashes remain
necessary.

## Inputs and setup

Use the [previous recording setup](6400013-sa1-position-checks.md#inputs-and-setup)
with the following overlay revisions. The IMOLA switches follow the
[separate CPU study](https://github.com/AlphaPrism-dev/prism-research/blob/409e67a6fe7b42ea69a79fb848c19f01fc1d5407/docs/evidence/3600034-vcdcodec-result-ring.md).

| Emulator review | Revision |
| --- | --- |
| [#21](https://github.com/AlphaPrism-dev/emulators/pull/21) | `92ea034eb15a76c289b37d1870b3cc68e8ee1fe9` |
| [#22](https://github.com/AlphaPrism-dev/emulators/pull/22) | `5749df0eb2af990e4f451b1792040da387c34a8b` |
| [#23](https://github.com/AlphaPrism-dev/emulators/pull/23) | `4c98ea6520c48de1f6fce639a4710264bb66137c` |
| [#24](https://github.com/AlphaPrism-dev/emulators/pull/24) | `09cf6eacd95498fa6322508feb3971fd0f280dbe` |
| [#25](https://github.com/AlphaPrism-dev/emulators/pull/25) | `ef2f13ca94887c1767d86b69edc0b32a97db022d` |

The combined system, including the ILCE-6000 overlay, had SHA-256
`d364ba894215096b683f606c2ae9d15885f0b3207fa71a201b9c8c702b7e26a5`.
Use the reviewed digest of the local build. The collector applies
each requested policy separately and reads it back as a QOM Boolean
before sending the first key. If both options are absent it skips
the new checks and snapshots.

```sh
record_result_series() {
    output_name=$1
    shift
    python -m tools.research.qemu_gop_capture --updater "$updater" --data-dir "$work/data" \
        --qemu-dir "$A6400_QEMU_DIR" --system-sha256 "$system_sha" --out "$work/$output_name" \
        --gop-fidelity --thumbnail box8 --second on --recordings 5 --hold 23 \
        --settle 28 --zoom-nr-release on --zoom-nr-interior-start \
        --imola-static-luma --wait-encoder --boot-mailbox on --result-batching on "$@"
}
record_result_series rbhd --mode hd --hd-clock --cold-channel on
record_result_series rb30 --mode 4k30 --uhd-clock --cold-channel off
```

The [cut reader](../../tools/research/_qemu_imola_cut.py) authenticates
the following fixed files as a single concatenation in table order.

| Private file | Emulated RAM address | Bytes |
| --- | --- | ---: |
| imola-cursors.bin | 0x044951e7 | 8 |
| imola-phases.bin | 0x04370ae4 | 32 |
| imola-rings.bin | 0x81d80000 | 66,048 |

No lookup in guest data selects a host path or another guest range.
The timeline command uses the rows of the ledger. For clip one
`cut` is the recording directory. For later clips it is the
`second`, `third`, `fourth` or `fifth` subdirectory.

```sh
python -m tools.research.qemu_codec_report "$dir/$clip.jsonl" --clip "$dir/$clip.MP4" \
    --timeline "$report_sha256" "$mp4_sha256" \
    --audio-cut "$cut/driver.bin" "$driver_sha256" "$cut/ring.bin" "$ring_sha256" \
    --luma-cut "$cut/luma.bin" "$luma_sha256" --result-cut "$cut" "$cut_sha256"
PRISM_IMOLA_CUTS="$work" python -m unittest -v tests.test_qemu_imola_cut
```

The two card audits in opposite order on Python 3.15.2 and optimized
3.13.18 gave identical ledgers. The public timeline CLI independently
reproduced all ten per-file reports under both versions. Original
media, firmware and RAM cuts stay private.
