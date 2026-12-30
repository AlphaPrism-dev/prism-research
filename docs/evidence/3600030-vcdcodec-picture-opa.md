# E3600030 — PICTURE mailbox receipt, OPA selection and the VBB request

2026-12-27 · ILCE-6400 v2.00 · vcdcodec C1C / C2B · verified offline · [#1405](https://github.com/AlphaPrism-dev/prism-research/issues/1405)

**The first image word travels through two distinct pointers.** For the
first HD packet, the group-1 slot at `0x81d84140` contains `0x81f0fa00`
at +0x10. The first word there is `0x271fa400`. The corresponding UHD
word is `0x287bb000`. The stock MIPS reader and primary validator use
that slot and that OPA block. In a separate channel window, both image
words reach RX +0x10 and the driver retains the RX pointer at its first
unresolved device read.

**A mailbox response alone does not establish admission.** The original
manager received only three of four required INIT reports. It wrote
`0x80000000` to `0xbf044024` for every recorded PICTURE, then reached
the error reporter with `0x2000`. The downstream calls below have a
separate, explicit channel precondition. [U-03](../map/coverage.toml)
remains partial.

## Inputs and setup

Run [the verifier](../../tools/research/vcdcodec_picture_opa.py) from the
repository root with [the pinned dependencies](../../requirements.txt).
Extract the unmodified updater with
`python -m tools.research.unpack_firmware firmware/ILCE6400V200.exe`.
The IMG1 runner requires `nflasha15_unpacked/codec/vcd_firmware.bin`,
5,445,340 bytes, SHA-256
`18b06ba859d7849c702b3d77c9e86c9141f29b70c0989aa036758dc8f1c09cb2`.

The second input is a private pair of existing P62 WBI captures. The
verifier checks each `capture.json` before using its digests for
`profile.tsv`, `tcg.jsonl`, `unimp.log` and the named samples. No firmware,
trace, media content or RAM dump is included. Without those receipts only
the constructed tests are reproducible. A new capture would have its own
identity and needs separate review.

| Directory | SHA-256 of `capture.json` | SHA-256 of `tcg.jsonl` |
| --- | --- | --- |
| `m64-hd` | `578a58dfaaf69419bdef14663049fcb8007d8727884350be3b08dbb94e7f171b` | `a813ad4503b91e6aca8255b1d0282814bd36891f3c15278cb688b844f96f7924` |
| `m64-30` | `fbd695c67c1109f0be7f4e1b3d59bd1574eaafcc81d56396a43c596df92bd801` | `979ffaa37cb6c8bfc3a08b4930bd18f7387d9b2ee8b69ac26c9eefc43ef40910` |

```sh
set -e
dev=firmware/extracted_ILCE6400V200/firmware.tar_unpacked/0700_part_image/dev
out=$(mktemp -d)
python -m unittest -q tests.test_vcdcodec_picture_opa
python -m tools.research.vcdcodec_picture_opa \
  --vcd "$dev/nflasha15_unpacked/codec/vcd_firmware.bin" \
  --captures "$P62_ARCHIVE" > "$out/opa.json"
python - "$out/opa.json" <<'PY'
from hashlib import sha256
from pathlib import Path
import sys
if sha256(Path(sys.argv[1]).read_bytes()).hexdigest() != "2a85458f96e08dd1fd8afa0b1ac93db927d7d9a7ac3cc1284005ca36792112be":
    raise SystemExit("unexpected P62 receipt")
PY
```

The stock extraction on Python 3.15.2 and a second extraction on optimized
Python 3.13.18 produced identical LF JSON. Both used Unicorn 2.1.4.
The captures record the original ARM producer in a QEMU environment with
modelled devices, IMOLA HLE responses and emulator-provided media inputs.
The verifier starts no QEMU instance. It replays the MIPS image separately
and supplies no response from that HLE to MIPS.

## 1. Which snapshot belongs to a picture?

The [ARM replay in E1300028](https://github.com/AlphaPrism-dev/prism-research/blob/195152c70552593865faf515e72e295d145259ff/docs/evidence/1300028-avcam-imola-picture.md)
independently checks the two inputs used here and two further 24p
recordings. In particular, the ARM store at command +0x0c writes a
single byte and leaves three bytes from the earlier slot. The MIPS
experiment uses the measured +0x10 word for P0. The virtual board's
HLE result and the stock MIPS manager's decision are separate observations.

The two traces have 305 and 155 model command prefixes. For INIT, CREATE,
START and each PICTURE the first 48 bytes agree with the corresponding
ARM 64-byte slot before notification. The full CREATE bank pairs also
agree with the context at `0x043778f4`. At `0x63d5a828` the header alias
`0xa1d800c0` gives four groups. Its +0x18 and +0x20 words select
`0x81d80100` and `0x81d84140`. The latter is reused by START, PICTURE
and the intervening `0x23`. The next pre-PICTURE snapshot retains that
paired command, with the preceding PICTURE opcode changed to `0x23`.

For each event the verifier joins the 40-byte node at `0x639d130c` to
the 524-byte parameter at `0x639d131c`, all seven copies at `0x639baa6c`,
the alias table, conversion sites and the packet at `0x639d2f84` in trace
order. It compares up to the **captured first 64 bytes** per copy.
P0 is the complete 64-byte block from parameter +0x0c. Its first word
matches node +0x10. The final P0 is visible through r9 at `0x639d2e66`.
The HLE log alone cannot recover this block.

| Captured input | Pictures | First image word | Distinct tokens | Token step | P0 IDs still present at c1record |
| --- | ---: | --- | ---: | ---: | --- |
| HD 1920×1080 | 150 | `0x271fa400` | 10 | `0x1fa400` | 82–127 |
| UHD 3840×2160 | 75 | `0x287bb000` | 6 | `0x7e9000` | 16–61 |

The image tokens cycle from a minimum of `0x27000000`. Their step equals
width times visible height, including HD where the coded height is 1088.
This arithmetic gives no pixel packing, chroma plane size or sample
precision. Each run has distinct P0 addresses but the late 512 KiB pool
at `0x81f0ea00` agrees with just 46 P0 blocks. Reusing the late first
block passed the isolated checks with **zero** in RX +0x10. In contrast,
the first 4096 bytes containing the START blocks agreed at c1a, c1record
and c1c and matched the four immediate copy prefixes. Only those stable
blocks come from the late pool in the main replay.

## 2. Original receiver and the incomplete INIT

1. At ARM `0x639d35ec`, r0/r1/r2 are `0x81000000 / 0x81d80000 / 0x68`.
   The stores at `0x639d362a..0x639d3636` target ARM offsets
   `0x84 / 0x88 / 0x90 / 0x5000` under `0xf4000000`. The bridge to the
   MIPS registers is **assumed**. The MIPS window `0x80005254..0x80005574`
   takes the equal base twice and the packet base at `0xbe000060/64/90`.
   It writes `0x80660000/+4/+8` through the uncached alias. Unequal bases
   assert at line `0xae`. The header's third pointer receives
   `0x81660000 / 0x3a040` in this window. The same area in the HLE
   c1record snapshot is zero. Using `0x80000000` for both base operands
   instead relocates the descriptor and CPU views by 16 MiB. The same
   packet, OPA, control and RX checks passed for all 225 events at each
   origin. Equality of the results cannot select the physical origin.
2. ARM doorbell r2 is `0x80000000`. The experiment supplies that word at
   `0xbf044000` or `0xbf044004` and selects the corresponding ISR.
   Separate exception entry and exit slices increment and decrement
   `0x802ec910`, giving the guest its IRQ stack. Vector routing and
   scheduling remain assumptions. The group-1 ISR `0x800078cc` calls
   `0x800079d0`, enqueues tag `0x201` with a four-byte body via
   `0x8011d100` and clears the input register. Group 0 uses `0x200`.
   Task 3 constructs its manager at `0x800dba24`. The receive loop
   `0x800dab90 → 0x800dacc4 → 0x800db68c` copies 64 bytes to its own
   stack and calls `0x800dbc24`. The reader uses header +0x18 + 8×group.
3. INIT uses the recorded packet and original allocator. Stock diagnostic
   ring operations freeze logging. The interrupt-mask inputs
   `0x5a5a8000` and `0xa5a54000` retain their other bits through four
   guest updates. Tasks 11 and 12 return `0x345` to the task-4 proxy.
   At `0x800dd1b8` the three `0x4c1` senders 6, 13 and 10 give
   `0x08 → 0x18 → 0x1c`. The comparison needs `0x1e`. The table at
   `0x8018d708` maps sender 21 to `0x800dd294`, which adds bit 1.
   Task 21 receives the original `0x8300`, performs four setup writes
   and reaches `0x8010b204` before reading `0xbf072010`. No sender-21
   reply was observed or inserted. The manager remains in state 1.
4. From the same pre-poll snapshot, group-0 CREATE gives `0x80ff2000` at
   `0xbf044020`. START and PICTURE each pass the primary check. The
   group-1 store at `0x800dc834` precedes the state error at `0x800de8e0`.
   No dependent check or queue-6 job followed on that path.

## 3. Separate channel and driver windows

The recorded CREATE has no observed native allocation result. In a fresh
manager `0x800dcbf0` selects channel 0. Opening its pools and applying the
recorded channel-1 START gives `0x2001` at `0x800e25f0`. The second case
uses START's channel byte as an explicit CREATE caller argument where
`0x800ddd48` normally stores the selected index. It calls the original
pool, state, checker and adaptor methods individually. No manager status,
channel occupancy bit, message, semaphore result or device-ready flag is
written by the host. A manager transition to state 2 and a native reason
for choosing channel 1 remain missing.

Each picture starts from the same post-START snapshot. Counts here are
independent trials, **not consecutive encode jobs**. The primary validator,
`0x800e25f0` and `0x800e39a4` must all pass before the state update and
`0x800e1a8c`. Both inputs use scan 1, input ID 3 and stream +0x19/+0x1a
bytes 1/0. The regular channel state becomes 3. The last packet's bit 0
at +8 gives state 4 and an extra `0x8306` update with mask `0x800`.

- Packet +0x0c retains upper bytes from the old slot. Substituting
  `0x5a5a5a00` preserved the result. Changing its low byte to 1 with
  +0x20 empty gave `0x3c00`. Misaligning +0x10 gave `0x3900` and
  misaligning P0[0] gave `0x3901`. The ISR cases wrote `0x80000000` OR
  the primary error. Relocating P0 to the next observed address with
  the same contents preserved RX. Switching to that address's real
  contents switched the RX source. P0[0] +16 propagated. A value of 2
  at P0 +0x14 with +0x10 bit 0 set gave `0x3906`.
- Ten packets set +0x0b bit 0. HD IDs are 2, 32, 62, 92, 122 and UHD
  IDs are 2, 17, 32, 47, 62. Packet +0x18 selects P2. Its +4 changes
  from the ARM nested alias to a bus address between `0x639d2e42` and
  `0x639d2e46`. The 22-byte source at r5+0x808 matches copy 3.
  The alias and a one-byte bus misalignment each gave `0x3b03`. A zero
  first length gave `0x3b04`. The valid case reached the cache operation
  at `0x800eb3e0` with the translated interval. The object behind
  queue-6 `0x8306` body +0x68 retained the bus address, length 22 and
  selector 1 at +0x658. This is descriptor and cache-range evidence only.
- `0x800ecfac/0x800ecfb4` supply P0 +4/+0 to `0x800ebc88`. P0 +4 is
  zero in all captures. A control value of 33 survived at RX +0x18.
  Packet +0x24/+0x28 travel in `0x8316` body +4/+8 and in the pending
  controller record. Swapping the pair preserved RX. A one-byte offset
  gave `0x3d00` at the first check for +0x24 and `0x3d40` at the
  dependent check for +0x28. Misaligned +0x34 gave `0x3f00`.
- Queue 6 forwards the RX handle from `0x8316` +0x20 to queue 7
  `0x8320` +0x18. The driver consumes its own INIT and `0x8302` before
  `0x80009cb8 → 0x8000b654 → 0x8000ca24` resolves that handle. At
  `0x800089d8`, s2 still points to RX and a2+4 holds the macroblock
  grid. The next load needs `0xbf073100`. Separate hook-free Unicorn
  runs from `0x8010b1e4` and `0x8000897c` with only instruction, stack
  and operand pages faulted on the respective unmapped loads. They test
  the offline boundary and say nothing about how a camera responds.

| Input | Visible RX +8 / +0x24 | Coded RX +0x0c | Pitch +0x14 / +0x1c | Grid |
| --- | --- | --- | --- | --- |
| Recorded HD | 1920×1080 | 1920×1088 | 1920 | 120×68 |
| Recorded UHD | 3840×2160 | 3840×2160 | 3840 | 240×135 |
| Synthetic HD geometry | 1920×1280 | 1920×1280 | 1920 | 120×80 |
| Synthetic UHD geometry | 3240×2160 | 3248×2160 | 3264 or 3840 | 203×135 |

Holding each recorded rectangle fixed and increasing pitch by 64 changed
both RX pitch fields while preserving the grid. Pitch +1 and 3240×2160
at pitch 3248 failed START with `0x3708`. These are geometry substitutions
against the original first picture. They imply neither sufficient backing
storage nor a new recording mode. See [E3600024](3600024-vcdcodec-avc-geometry.md)
for SPS and recorder limits, [E3600025](3600025-vcdcodec-input-format.md)
for independent format controls and [E3600027](3600027-vcdcodec-mbp-lengths.md)
for the later MBP contract. Real address translation, cache coherence,
pixel fetch, interrupts, release and slice data remain open.
