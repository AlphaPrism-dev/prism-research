# E3600032 — Zoom NR can finish from a common interior position

2026-12-27. ILCE-6400 v2.00. Two recorded QMP states, original
ZIMA scalar controller and worker, and an independent ARM input
control. All addresses below belong to the emulated system.

**Both recorded states allowed the original DSP to consume request
2.** In [the earlier lu2-30 series](https://github.com/AlphaPrism-dev/prism-research/blob/5723ddd22695eb641e9a11a3c34576a333231f11/docs/evidence/6400011-static-luma-series.md)
the guest created five complete movies. The third audio operation
did not pass the model's release check. The original acquisition
remains a failed control.

## The two observations

The program table, startup, integrated encoder, Zoom NR program,
16 KiB preset, mode 9, SYSV value 5 and both ring descriptors agree
with [E3600028](3600028-vcdcodec-sa-zoom.md). The 512-byte shares
differ only at +0x1e0. Both have bank 0, pending start 1, signal 2
and error zero.

| Share offset | Recording cut | End cut |
| --- | --- | --- |
| +0x1d0 and +0x1e8 | `0x3e842400` | `0x3e842400` |
| +0x1d4 and +0x1ec | `0x10e000` | `0x10e000` |
| +0x1d8, +0x1dc, +0x1f0 and +0x1f4 | `0x3e843d08` | `0x3e843d08` |
| +0x1e0, selected producer | `0x3e8aa3f4` | `0x3e8d08d8` |
| +0x1e4, retained producer | `0x3e844988` | `0x3e844988` |

The common position is 6,408 bytes beyond the base. The other
producer is exactly 3,200 bytes beyond that position. The
[ARM investigation](1300032-avcam-aip-positions.md) identified
those values as two different inputs to the start operation.

A constructed last-word address of `0x3e843d04` and channel 0
ready reproduce both values in the original ARM windows. The
earlier capture has no trace of this register read. That address
is an inverse check. The original order of the events is unknown.
The later two instrumented runs observed twelve starts at the base.
The interleaving control remains a hypothesis.

## Independent terminal iterations

Each comparison boots both programs separately from the captured
input and retains their own request and response exchange.
The observed command order was 1, 3 and 2. At `0x5de00bf2`
the controller toggled +0x1cc from 0 to 1. At `0x5de00c22`
it consumed the start. Only after the three commands did
`0x5de00c6a` change +0x1f8 from 2 to 3. No other word changed.
There were no PCM reads, PCM writes, preset writes or
application-side events.

| Cut | Observed input SHA-256 | Original DSP result SHA-256 |
| --- | --- | --- |
| c3record | `f4876827ca12d06eea240d1396fda64448db92a63792c7888c3ba37aed68556e` | `80ad6c0a0024031f951ea83e596952f31599b4c21b548340e48bfb39c1553326` |
| c3c | `e377ea83f627d0d7d9505cf7361e163d4bb198020f45b8a7f88af560f802cd79` | `a58f5b93b50db58f535991b131f15c04017cc778b2598ed791d384ee20805dd2` |

First change only the four positions in copies of the end cut.
Offsets 0, 4, 8, 6,408, 20,480, 552,960, 1,099,520 and 1,105,916
all gave the same three stores. A second series also moved the
retained producer to the wrapped 3,200-byte successor for each of
the seven nonzero positions. Those seven cases also passed.
The peer relationship is a conservative guard for the measured
ARM layout. The controller does not need it for every possible
terminal operation.

Positions four bytes before the base, at the exclusive end or
four bytes beyond it gave `0x200000` at the original setup
return. The verifier stops these three cases at that boundary.
A pilot that continued them left the mapped scalar state, so
those continuations establish no delivery result. The terminal
contract excludes all three.

The [optional emulator comparison](https://github.com/AlphaPrism-dev/emulators/pull/23)
checked the same two immutable inputs. With the new opt-in policy
the entire result matched each independent DSP digest. With only
the original release policy both inputs remained unchanged.
The result applies to this mode-9 terminal operation. It leaves
ordinary filtering, physical timing, other banks and arbitrary
layouts open.

## Inputs and setup

Use the [original updater inputs](1300032-avcam-aip-positions.md#inputs-and-setup).
The additional private input is the Zoom NR receipt from lu2-30,
including the third recording and end cuts. Use the manifest from that subdirectory. The replay reads
the original program images and the two status windows. It checks
that the earlier collector rejected the cycle.

```sh
python -m tools.research.avcam_sa_handoff --positions --terminal-cycle 3 \
    --dev "$dev" --capture "$work/lu2-30/zoom-nr/capture.json" \
    --capture-sha256 05e9ace97aa00fa17ef6f5778e00f01f7c3a6b65709ebf3a9eaaacd81493546f
PRISM_ZOOM_DEV="$dev" PRISM_ZOOM_TERMINAL="$work/lu2-30/zoom-nr" \
    python -m unittest -v tests.test_avcam_sa_handoff
```

The complete LF report had SHA-256
`ca96ed65c7105553811cd5bbcf5b4112c739f37aafb234d67fb34d27b720b0de`.
The two extracted firmware trees, opposite run order, Python 3.15.2
and optimized 3.13.18 produced identical output. All raw data stay
outside this repository.
