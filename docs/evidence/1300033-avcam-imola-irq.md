# E1300033 — IMOLA IRQ 58 and the original ARM message path

2026-12-27 UTC · ILCE-6400 v2.00 · nine QEMU 11.1.3 cold boots · verified offline

**The original ARM handler can drain two results under one notification.**
In all seven runs with grouped delivery it prepared two distinct OS
messages for the last type-2 record and STOP, then acknowledged only
the last position. Both controls with individual delivery used separate
notifications. The two policy switches were independent in the four
matched HD runs.

The [original MIPS and ARM comparison](https://github.com/AlphaPrism-dev/prism-research/blob/409e67a6fe7b42ea69a79fb848c19f01fc1d5407/docs/evidence/3600034-vcdcodec-result-ring.md)
used late errors with INIT pending and an independent continuation
after the OS boundary. Here the original ARM guest calls the real
allocator and send service. The video device is still the opt-in HLE.
These recordings verify the model's interoperability with the guest.
Native MIPS encoder admission, actual silicon timing and physical
recording remain open.

## What reached the guest

The [verifier](../../tools/research/avcam_imola_irq.py) checks 106,613
probe hits across the nine sessions. Each of the 1,859 IRQ entries
had number 58 and callback `0x639babf1`. Each traversed the five
table positions. The mask at `0x639bac08` selected one group per
interrupt and the handler restored `0x1f0` at exit.

- In seven versioned boots the selected mask was `0x100`, group
  255. ARM loaded `0x81221310` from `0xf4004104` and cleared the
  port. Both original-policy controls read `0x80000000` through
  group 0 with mask `0x10`. The two boot messages differ in the
  group byte.
- The other 1,850 notifications covered 1,857 result records. At
  `0x639d2932` r0 selected the uncached address of the indicated
  64-byte slot. Every observed input matched the independently
  captured RAM generation. Both memory cuts saw 1,440 records in
  common. In the 150-picture HD control the first cut preserved
  the 46 records in group 1 that the second cut had overwritten.
- The 1,866 messages include nine boot messages. The request to
  `0x635dd4ac` used object `0x6800f3`, a stack address, length 76
  and flag 1. At `0x639bab86` the guest observed return 0 and a
  nonzero aligned pointer. The call at `0x639baba8` used the same
  object and that exact pointer. All 76 bytes matched the original
  message and r0 was 0 on return at `0x639babac`.
- On each batch end the original consumer used `0x80000000 | index`
  at `0xf4004010` or `0xf4004014`. In m76-hd-off the final group-1
  notification named 45 after wrap. The handler visited 44, sent
  its message, visited 45, sent again and acknowledged 45. The
  separate INIT on group 0 had consumed just one position.
- CPU replays using the original updater and kernel services reproduced
  all translated records, 915 picture commands, the retirement slots
  and all 915 recorder reports. The picture windows preserved the
  original pool and quota across pictures. The 4,701 producer and
  callback windows per pass are separate from the result decoder
  windows. Runs with and without Unicorn hooks agreed.

## Control matrix

The [per-run ledger](manifests/1300033-imola-irq-runs.tsv) pins each
private capture and report, the input and translated records, messages,
commands, reports, MP4 and concatenated video samples. Counts exclude
the boot event in the two rightmost columns.

| Capture | Format | Channel | Versioned boot | Grouped | Hold (s) | Pictures | Results | Notices |
| --- | --- | ---: | --- | --- | ---: | ---: | ---: | ---: |
| m78-hd-base | HD 60p | 0 | off | off | 19 | 120 | 243 | 243 |
| m78b-hd-boot | HD 60p | 0 | on | off | 19 | 120 | 243 | 243 |
| m78-hd-batch | HD 60p | 0 | off | on | 19 | 120 | 243 | 242 |
| m78-hd | HD 60p | 0 | on | on | 19 | 120 | 243 | 242 |
| m76-hd-off | HD 60p | 1 | on | on | 24 | 150 | 303 | 302 |
| m76-30 | UHD 30p | 0 | on | on | 25 | 90 | 183 | 182 |
| m76-30-off | UHD 30p | 1 | on | on | 24 | 75 | 153 | 152 |
| m79-60 | UHD 24p 60M | 0 | on | on | 22 | 60 | 123 | 122 |
| m79-100 | UHD 24p 100M | 0 | on | on | 22 | 60 | 123 | 122 |

The four matched HD controls had identical command bytes, raw
records, translated bodies, recorder reports and 12,511,658 video
sample bytes each. The complete MP4 files had four different
digests. The OS message stream had two digests, one per boot route.
The number of distinct allocation addresses was two with individual
delivery and three with grouped delivery in these four runs.
This last observation does not establish a pool size.

Across the nine recordings, 1,875 command posts agreed with the
logged 48-byte prefixes and guest readbacks. All 180,610,982 video
sample bytes matched the second elementary-stream spans. Decoding
the MP4 with both edit policies gave 5,505,408,000 bytes per policy.
Every visible luma sample matched the static test plane and the two
chroma planes held 128. No audio or whole-file equivalence is inferred.

## Inputs and setup

Use the [stock updater and WBI recipe](1300028-avcam-imola-picture.md#inputs-and-setup),
[static scene](1300030-avcam-imola-static-luma.md#inputs-and-setup)
and [mailbox snapshots](1300031-avcam-imola-cold-channel.md#inputs-and-setup).
The combined board includes the ILCE-6000 overlay and these revisions.

| Emulator review | Revision |
| --- | --- |
| [#21](https://github.com/AlphaPrism-dev/emulators/pull/21) | `92ea034eb15a76c289b37d1870b3cc68e8ee1fe9` |
| [#22](https://github.com/AlphaPrism-dev/emulators/pull/22) | `5749df0eb2af990e4f451b1792040da387c34a8b` |
| [#23](https://github.com/AlphaPrism-dev/emulators/pull/23) | `4c98ea6520c48de1f6fce639a4710264bb66137c` |
| [#24](https://github.com/AlphaPrism-dev/emulators/pull/24) | `09cf6eacd95498fa6322508feb3971fd0f280dbe` |
| [#25](https://github.com/AlphaPrism-dev/emulators/pull/25) | `ef2f13ca94887c1767d86b69edc0b32a97db022d` |

The m78, m78b and m79 system executable had SHA-256
`d364ba894215096b683f606c2ae9d15885f0b3207fa71a201b9c8c702b7e26a5`
and its IMOLA C source had
`d6735d0887c823bc50eb79a39a86916b01cccd90632cd3a04f3d2fd804f0463a`.
The earlier m76 executable had
`f1d299c3316af5d9ecce46a0679e798ba86651fb85e7b6e8bfdf32a18a08f647`
and source
`d96d9698e804fcc2ff0a49cd80538dc684e1ef139dfc1861ee40e4271307e959`.
The two source files differ only in the formatting and wording of a
queue reservation comment. All identities are retained separately.

Use the [64 P75 probes](manifests/1300033-imola-irq-probes.tsv)
as a complete profile with the 95,000-event bound and `-d unimp`.
Use the cold policy from E1300031 for group 0 and the rotating policy
for group 1. Set `-global cxd90045-imola.boot-mailbox=on` and
`-global cxd90045-imola.result-batching=on` or their explicit off
values per row. Keep the 24p cadence enabled for both 24p modes,
odd field phase for 60M and even for 100M. Store the integer requests
as `requested_boot` and `requested_batch` and the QOM Boolean
readbacks as `boot_mailbox` and `result_batching`.

Keep both `trace` and `model` byte offsets at each pause.
For `c1before`, `c1a`, `c1record`, `c1c` and `c1after` also
retain eight bytes at `0x044951e7` and 32 bytes at `0x04370ae4`.
The prefixes must end on complete records outside the interrupt.
The slot and phase arrays must agree with the corresponding number
of results by group at every cut. A wrapped ring must have both
the active and the closed generation available. The archive is
private and a fresh acquisition will have a different digest.

With FFmpeg on PATH, the repository dependencies and `work` pointing
to the archive parent, run from the research root.

```sh
python -m tools.research.avcam_imola_irq --dev "$dev" \
    --capture "$work/m78-hd/capture.json" \
    --capture-sha256 4cedd03030952b37c039f92b08760fabe365c5e050eb5e2f6b4cb54f43f701e9 \
    --cold-channel on --boot-mailbox on --result-batching on
PRISM_IMOLA_DEV="$dev" PRISM_IMOLA_IRQ="$work" \
    python -m unittest -v tests.test_avcam_imola_irq
```

All nine reports matched between two extractions using Python 3.15.2
and optimized 3.13.18 in opposite order. The default tests require
neither firmware nor captures.

## Excluded runs

In m76-hd the first active snapshot came after 266 results. It
had already lost the first ten positions. Later m77 HD trials
also exceeded the live interval. The verifier refused missing
generations even with the corresponding raw trace hits present.
The matched HD runs therefore used a shorter hold. m78-hd-boot
timed out during a monitor screenshot and is excluded. Its separate
repeat m78b-hd-boot completed with the same settings. A plugin-free
HD pilot and a P73 UHD pilot are outside this P75 ledger.
