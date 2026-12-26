# E1300011. How the ILCE-6400 mode sequencer builds its directory and waits for replies

2026-12-26. Verified offline on the ILCE-6400 2.00 updater. ARM/Thumb
addresses are ORIL virtual addresses unless labeled otherwise.

**The same request can produce different image commands and different
reply requirements.** Starting at state 0, request 0x3003 first publishes
0x0105 and waits at step 12. Starting at state 0x77, it publishes 0x0102
and can finish at that first wait. The latter case produces the state in
a saved QEMU preview. A separate 0x3001 request from state 8 produces
the recording state. The original code clears a completion when read.

| Prior state | Request | First command | First mask | Wait markers | Accepted mismatch patterns out of 8,192 |
| --- | --- | --- | --- | ---: | ---: |
| 0 | 0x3003 | 0x0105 | 0x0347 | 7 | 128 |
| 0x77 | 0x3003 | 0x0102 | 0x017f | 1 | 32 |
| 8 | 0x3001 | 0x0109 | 0x197f | 1 | 8 |

Each pattern specifies which of the thirteen response words differs
from its target by one low bit. The first mask in the table omits the
0x8000 marker bit. These are exhaustive subsets of unequal slots, not
exhaustive halfword values. [E1300012](1300012-avcam-mode-history.md)
tests the result against three earlier emulator captures and replays
the original HS report path without supplying the destination array.

## Inputs and setup

Run [the verifier](../../tools/research/avcam_mode_sequencer.py) from the
repository root with the pinned Python dependencies. Use the existing
`python -m tools.research.unpack_firmware firmware/Update_ILCE6400V200.exe`
workflow for the owner-supplied updater. Set `DEV_A` and `DEV_B` to
`0700_part_image/dev` in two independent extractions. The following
commands need no live camera, external index, trace service or QEMU.

```sh
set -eu
python -m unittest -q tests.test_avcam_mode_sequencer
python -m tools.research.libmpr_original_backup verify --tree "$DEV_A"
out=$(mktemp -d)
python -m tools.research.avcam_mode_sequencer --dev "$DEV_A" > "$out/a.json"
python -m tools.research.avcam_mode_sequencer --dev "$DEV_B" --reverse > "$out/b.json"
cmp "$out/a.json" "$out/b.json"
python - "$out/a.json" <<'PY'
from hashlib import sha256
from pathlib import Path
import sys
expected = "efd2eb62399d6d9448357dec622dc1ad920e4e52ed60da6e288bb9b8716b138b"
if sha256(Path(sys.argv[1]).read_bytes()).hexdigest() != expected:
    raise SystemExit("Unexpected sequencer receipt")
PY
```

Measured with CPython 3.15.2 and optimized CPython 3.13.18, Unicorn 2.1.4
and pyelftools 0.33. Both orders give LF JSON SHA-256
`efd2eb62399d6d9448357dec622dc1ad920e4e52ed60da6e288bb9b8716b138b`.
The original [E9858](9858-libmpr-original-backup-read-ipc.md) ledger
also reproduced byte for byte after sharing its kernel-only initializer.
Input hashes are checked before use. The kernel module identities and the
default preset are independently checked in the original harness.

| File under DEV | Bytes | SHA-256 |
| --- | ---: | --- |
| nflasha3_unpacked/av-cam.bin | 16,674,456 | `90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e` |
| nflasha3_unpacked/vmlinux.bin | 4,085,888 | `12eeec829407595e28265f7d0db3b88c56f63a9f0fdd725c9c53c66a49643707` |
| nflasha15_unpacked/kmod/backup.ko | 73,860 | `63c69e991a8da77e301a7090c8ba6e4dcced43921e88415e3591cf0e96dbb2c6` |
| nflasha15_unpacked/kmod/liro.ko | 65,276 | `72cb5700d34ecac6f8a9475f05268e55c94bf972183884bdb0e6d95edc40d9f7` |
| nflasha15_unpacked/kmod/osal_uipc.ko | 38,940 | `3743275bc964a2804b80cde4f589f60876b795fbeeccd3cbf2c18a0da2dc8567` |
| nflasha15_unpacked/kmod/osal_ulogio.ko | 39,080 | `9645f7bfc8148a5fcf52829dd3161fcbf95c58b246691e5d24ec5e302237c074` |
| nflasha15_unpacked/kmod/utimer.ko (optional) | 20,156 | `10bf86d6b707dfaf5bc36b11cad2030d7f8e0fcc6603cddc4061c3b3dde29436` |

The verifier requires eleven 1,148,036-byte `CX6260*.bin` files from
`0110_backup/SYSASTRA-DSLR/DX2`. The SHA-256 of the filename-to-digest
mapping serialized with Python `json.dumps(..., sort_keys=True)` is
`77a845c8f02a05f7d5bfb3590f185d70aa5f0435d442863e54ee1778cae3262a`.
`CX62600_UC2.bin`, used for the transition experiments, has SHA-256
`241c8521035bc9ff1edbe66cf3d42d81879a4bef8ff9e21cbfb84530a1446154`.

## Original code builds two different directories

The [kernel adapter](../../tools/research/_avcam_mode_kernel.py) reuses the
E9858 read-only preset, lock initialization, UIPC registration, private
task, pool and recorder setup. The original kernel, UIPC and Backup
instructions execute together with the original updater code. The receiver
and task fixtures are declared guest RAM. The four installed data pointers
are checked against the ABS32 relocations in LIRO's `.rel.init.data`.
The host neither supplies provider return values nor changes code bytes.

The two ways to index the service table name the same cell. The pointer in
the ORIL header at +0x14 is 0x635c60b4. The veneer `0x635dd5a8` adds
0x298. This equals 0x635c60d8 plus the LIRO array offset 0x274 for
`Backup_read`. The other three offsets in LIRO are 0x1b0, 0x1b8 and
0x1cc for send, sync direct and allocation.

1. The caller at `0x638e7eec` installs default slot halfwords and the
   392-entry path selector at `0x643305e4`. Its table at `0x6457b5f0`
   contains a source state, a request, a Thumb callback and a result ID.
2. In the same call, `0x63be269c` reads keys 0x300a5, 0x300a6, 0x300a7,
   0x300a8, 0x30101 and 0x3015e through `backup.ko`. All eleven presets
   produce 5, 0, 0, 4, 1, 0. Each original call returns **4** and reaches
   the read lock, ID lookup, data lookup, size query, copy and unlock.
   The six stack destinations are checked before any subsequent invocation.
3. At `0x63be26e2` the guest copies 275 rows from `0x64579548` with
   1,100 word stores. The indirect call at `0x63be2702` then runs 66
   builders. The 264 word stores at `0x63be2712` finish a 341-entry
   transition directory at `0x644086cc`. The initializer returns the
   sequencer at `0x64330600` and leaves that directory installed.

The 341 ordered 16-byte entries have SHA-256
`32c31b2eb64835de20c9abc8d7ba5bfd3ae97f7788a1961a13e73ef1a616c649`.
The 392 path entries have SHA-256
`b6b3065d5b40976bf86740f98bc974167c20550819b4b8f7bef3693f452308fc`.
Each preset runs the full initializer in a new guest. The experiment
establishes equality for the packaged presets. Other calibration values
and other camera builds have not been tested.

## The 341 transitions

Each transition entry gives a source, destination, halfword pointer and
length. The 341 unique lookup pairs reference 235 different pointers.
The contents of the halfword lists give 190 distinct scripts. Counting
markers once per row gives 854, once per pointer 553 and once per
distinct script 472. No pointer occurs with different lengths.
A fresh copy of the initialized 76-byte object precedes each experiment.

- `0x63d3813e` finds the pair. `0x63d3810a` reads assignments up to a
  halfword with bit 15 set. A regular assignment uses its high byte
  minus 1 as the slot index and stores **the entire halfword** at
  object +0x18 + 2 × index. Slots not assigned in this step survive.
- The marker stays at the current cursor. `0x638e85a0` compares target
  and response words at +0x18 and +0x32, only for the low 13 mask bits.
  `0x63d380fa` recognizes the terminal cursor. When separately exercised,
  `0x63d3812a` advances and executes the following assignments.
- An independent parser predicts every cursor and all 13 targets. The
  sweep covers 3,969 assignments and 854 markers with 81 distinct masks.
  Seventy-two distinct low bytes appear in slot zero at these boundaries.
  Each marker admits the all-equal control. Toggling each slot in turn
  gives 11,102 single-slot controls, of which 2,490 block and 8,612
  pass. These counts include repeated scripts reached via different pairs.
- Reselecting the same script pointer retains the terminal cursor in
  every case. A missing destination 0xffff returns zero and preserves
  the complete object. The SHA-256 of the sorted little-endian six-word
  tuples (source, destination, pointer, length, cursor, mask) is
  `c46d4ac45bb26ecbdcd850bc6e27fb00a0ad1848e917fa661154f0514d3c57e4`.

The parser supplies expectations and artificial response patterns only.
The script reader, comparison, pointer decisions and stores run in the
original firmware.

## When a stored response is sufficient

A marker does not always require a new reply. Each row begins with
thirteen zero response words. At every marker, two explicit controls
provide different histories of these words. The guest checks readiness,
calls the original response setter at `0x638e8430` for each selected
mismatch, then checks again after **each** update. Readiness becomes
true when the final selected mismatch clears. Reversing the order of
these updates gives the same counts.

| Response array on entry | Already ready out of 854 | Total selected mismatches |
| --- | ---: | ---: |
| Previous marker's complete target array, zero at the first marker | 29 | 2,241 |
| Retain only updates required by past masks | 22 | 2,489 |

Both controls pass the 22 empty masks immediately. The seven further
passes in the first control explain all differences in readiness.
An earlier update to an unselected response can matter when a later
mask includes it. These are counts under two supplied policies. They
give neither a measured number of task wakeups nor an elapsed time.

## From request to one-shot completion

The three concrete routes use a private zeroed caller, the original
[frame-vector constructor](2006-avcam-imaging-snapshot-descriptor-constructor.md)
at `0x63d3d11e`, and the declared prior modes in the first table. The
prior generation is 0, 3 or 5 respectively. No capture is loaded in these
runs. The source and generation inputs were chosen to test the histories
and do not prove which earlier events took place.

1. The membership check at `0x638e81cc` admits the pair and rejects
   request 0xffff. `0x63d39796` validates the request, calls
   `0x638e81f0` and writes the new generation at settings +0x18.
   A second admission check returns zero while busy. The wrap control
   starts at 0xffffffff and obtains 1.
2. Without a fresh generation in the frame, `0x638e82dc` returns at the
   comparison before consuming the request. The 124-byte state and
   three flags remain unchanged. The separate `0x63be072a..0x63be073c`
   interval runs the original settings copy. Neither the lock nor
   intervening frame events are answered.
3. The next interval at `0x639276e4..0x63927770` invokes the path
   selector, callback, script reader and frame getters. The first
   unmodified frame command selects the proper 12-byte CS row.
   The same request 0x3003 reaches different scripts depending on
   the prior state. The startup case reproduces the first mismatch
   reported in [E0550](0550-qemu-a6400-path-selector-already-accepted-0x3003.md).
4. All 8,192 subsets of mismatched responses run through the first gate
   of each route. The number admitted is two raised to the number of
   unselected slots. The actual poll at `0x638e8444` also retains its
   state with no replies, or with only module one stale at 0x0100.
5. The positive controls pass matching command words through the
   original response setter and poll at every marker. At cursor 26
   on the startup path the poll runs **without a new report**. Mask
   0x004 already matches the third module's stored response. The
   cursor advances to 28 with all thirteen response words unchanged.
   The reader `0x638e8518` then returns the request once and zero on the
   second call. The test visits all seven markers on the startup path.
   This does not model worker scheduling. The historical comparison in
   E1300012 separately exercises the twelve HS calls.

## Diagnostic controls and limits

The default kernel has no registered timer. The original sync-direct call
returns `0xfffffc04`. The clock field stays zero while the original
allocation and send calls each return zero. The opt-in `--timer-counter`
uses the [E9809](9809-libmpr-original-logger-contract.md) original timer registration
and a private fixed 0x456789 counter. The clock field then reads 0x4579bd,
with one observed 32-bit read from the guest fixture per message. This
checks the counter offset, not elapsed time.

The original listener consumes one command message for all three cases
and another event for both transitions to state 2. With a private type-2
recorder also enabled for log ID 3, the verified ring spans 21 or 49 bytes.
The control without that channel still consumes and frees the messages
and leaves the ring empty. The preview sequencer state is identical in
the two cases. The fixture establishes no physical logging behavior.

Early trials stopped at unresolved diagnostic calls and one
incorrectly seeded the previous state but left the target state at zero.
This produced a setup diagnostic for 0x77 → 0. The final prior-state
fixture sets all three current-state cells together. The original kernel
trace guard and non-executable import boundaries remain active. Fresh
experiments run with explicit instruction caps and no debugger or
single-stepping. A fault or unexpected endpoint fails verification.

The remaining boundary is the full producer and scheduler chain behind
the individual module reports. In particular this experiment does not
replace [E0557](0557-qemu-a6400-hs-root-order-passes-step-12.md)'s observed
interrupt ordering with a timing or hardware claim. No camera, device
memory, installation or flash access was used.
