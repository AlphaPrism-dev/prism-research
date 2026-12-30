# E3600035 — Replay the observed result schedule through the MIPS writer

2026-12-27 UTC · ILCE-6400 v2.00 · vcdcodec C1C · verified offline · [#1405](https://github.com/AlphaPrism-dev/prism-research/issues/1405)

**The original IMG1 writer reproduced all 1,850 result notifications
read by ARM.** The inputs were 1,857 existing HLE records and the
guest's actual acknowledgement words from
[the nine P75 recordings](https://github.com/AlphaPrism-dev/prism-research/blob/6d6610ffb21c835cd839921dd2fa6dbc7e844179/docs/evidence/1300033-avcam-imola-irq.md).
The eight-byte notification pairs and the final memory comparison
are independent checks of the routing and positions.

This experiment tests the result queue in isolation. The HLE
supplies the 64-byte inputs. The guest code chooses whether to
signal a position immediately or to defer the notification.
No successful encode, device-ready value or native result
generation is implied. The manager remains in state 1 throughout.

## Procedure and independence

[The verifier](../../tools/research/vcdcodec_observed_ring.py)
authenticates the P75 manifests and the previously published
record digests. It uses the setup arguments, INIT and parameter
blocks from each recording. The same independent startup callee
and missing device boundary as [E3600034](3600034-vcdcodec-result-ring.md)
apply here. The verified signal stream excludes the separate boot
word. Two controls used the earlier BOOTED route.

1. At `0x639d2932` the guest's r0 points at the uncached result
   slot. Keep all 64 bytes before translation. Match each group,
   type, position and bus address to its publication in the QEMU log.
   The raw stream SHA-256 must equal the
   [prior ARM ledger](https://github.com/AlphaPrism-dev/prism-research/blob/6d6610ffb21c835cd839921dd2fa6dbc7e844179/docs/evidence/manifests/1300033-imola-irq-runs.tsv).
2. Pass each observed record as an ordinary function argument to
   `0x800e0f44`. The argument is at the harness scratch address
   `0x82012100`, outside the service, rings and queues. The original
   guest copies the input, performs the cache operation and advances
   the cursor. Verify all bytes at the computed destination. Do not
   initialize a cursor, set a notification bit or enqueue a message
   from the host.
3. Check every store at `0x800e17cc` against the corresponding
   observed load at ARM `0x639bac22`. Check the absence of that
   store on writes while an earlier index is still outstanding.
   A notification from an acknowledgement has the same obligation.
4. Use the actual ARM r1 at `0x639d3974` or `0x639d3982` as the
   input to the corresponding MIPS ISR. Its queue-3 message reaches
   the original task and `0x800e12d8`. The batching traces determine
   the relative order of writes and returns. In the two individual
   controls the model waits for each return before publishing the next
   result, so the input order alternates. Every acknowledgement word
   still comes from the trace.
5. After **each** operation compare the four state words and all
   twenty descriptor fields. At the end compare every live slot
   against the paused ARM mailbox. A second bus origin changes local
   addresses. Both origins must produce the same result.

## Measurements

| Capture | Group 0 / 1 posts | Notifications | Maximum unread in a group | Live slots at close |
| --- | --- | ---: | ---: | ---: |
| m78-hd-base | 243 / 0 | 243 | 1 | 243 |
| m78b-hd-boot | 243 / 0 | 243 | 1 | 243 |
| m78-hd-batch | 243 / 0 | 242 | 3 | 243 |
| m78-hd | 243 / 0 | 242 | 3 | 243 |
| m76-hd-off | 1 / 302 | 302 | 3 | 257 |
| m76-30 | 183 / 0 | 182 | 3 | 183 |
| m76-30-off | 1 / 152 | 152 | 3 | 153 |
| m79-60 | 123 / 0 | 122 | 3 | 123 |
| m79-100 | 123 / 0 | 122 | 3 | 123 |

The [per-run ledger](manifests/3600035-vcdcodec-observed-ring.tsv)
distinguishes publication order from final physical slot order.
The writer inputs and outputs agreed for all 1,857 records, including
the first 46 positions later overwritten in m76-hd-off. The final
cuts retained 1,811 records or 115,904 bytes. That HD control
finished with group 0 holding the single INIT and group 1 holding
the latest 256 records, with the last result in slot 45.

The nine recordings contain 3,707 operations per origin. The states
below are the four independent words at the head of the result service.

| Transition | Count | Observed action |
| --- | ---: | --- |
| 0 → 1 | 1,175 | Publish and announce the first outstanding position |
| 1 → 0 | 1,175 | Release the last announced position with no backlog |
| 1 → 2 | 675 | Write the next result while an acknowledgement is pending |
| 2 → 1 | 675 | Return the earlier position and announce the new endpoint |
| 2 → 2 | 7 | Write the terminal STOP behind two pending results |

In particular the seven grouped runs reached state 2 once per
picture. A further write while already in state 2 occurred only
on the terminal sequence. The last notification covered type 2
and STOP. Each of the four matched HD controls had the same
record stream despite the different notification counts.

The two 24p inputs also produced identical raw notification payloads
and endpoints despite different recorder reports and video sample
totals (17,829,747 and 30,342,267 bytes). The result slots carry
references to other objects. A matching ring digest alone cannot
establish equal encoded content.

## Inputs and setup

Run from the root with the [pinned dependencies](../../requirements.txt).
Extract the unmodified updater with
`python -m tools.research.unpack_firmware firmware/ILCE6400V200.exe`.
The original VCD image has 5,445,340 bytes and SHA-256
`18b06ba859d7849c702b3d77c9e86c9141f29b70c0989aa036758dc8f1c09cb2`.

Use the nine original P75 directories under `work`. The tool reads
only the manifests, probe and device logs, two mailbox windows and the
active parameter pool. The observed payload digests are fixed in the
verifier. A fresh recording has a different identity.

```sh
dev=firmware/extracted_ILCE6400V200/firmware.tar_unpacked/0700_part_image/dev
vcd="$dev/nflasha15_unpacked/codec/vcd_firmware.bin"
python -m tools.research.vcdcodec_observed_ring --vcd "$vcd" \
    --captures "$work" > observed.json
python -O -m tools.research.vcdcodec_observed_ring --vcd "$vcd" \
    --captures "$work" --reverse > reverse.json
cmp observed.json reverse.json && shasum -a 256 observed.json
PRISM_IMOLA_DEV="$dev" PRISM_IMOLA_IRQ="$work" \
    python -m unittest -v tests.test_vcdcodec_observed_ring
```

The two extractions, Python 3.15.2 and optimized 3.13.18, both orders
and both conditional bus origins gave a 6,518-byte report with SHA-256
`995901de4b30bc5998343955c3a1ec875f399df9ceb1ea2c59cd89c2b0aa50cd`.
The signal and return digests concatenate little-endian pairs of
32-bit group and word. The terminal digest uses ascending group and
physical position. The default tests reconstruct both index streams
without firmware. No payload, guest memory or movie is distributed.
