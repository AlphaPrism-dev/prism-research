# E1300014. From an ILCE-6400 frame timestamp to the EC callback

2026-12-26. Verified offline on ILCE-6400 2.00. All instruction and data
addresses are guest virtual addresses. The three historical inputs are
[E8146 QEMU observations](8146-dfeout-resource-mask-lifetime.md#stock-preview-and-recording-on-the-full-system-emulator).

**The separate EC worker explains two different callbacks in timer slot 0.**
With the saved state, the inline route at `0x63925d46` bypasses both EC
post calls. The frame handler first arms a callback at `0x6392542c`.
That callback replaces itself with `0x639253e0` and sends a 28-byte
message for the EC task. The first state of the timer matches preview
and the second recording sample. The replacement matches the first
recording sample. These are comparisons of data, without a measured
interrupt timeline.

## Reconstructing the alarm

Each run starts with a new Unicorn guest. The
[frame handler](../../tools/research/_avcam_ec_events.py) receives the
saved timestamp from the timing object at `0x6435184c`, offset +8.
Only the slot number survives at `0x641dcdd4`. The harness overwrites
the other 24 bytes with 0xa7 before calling `0x63924a38`. All 28 bytes
of the appropriate slot state must then match the original capture.

| E8146 sample | Frame | Input stamp | First alarm | Rearmed value | Matching saved phase |
| --- | ---: | --- | --- | --- | --- |
| preview60 | 310 | 0xa19b19 | 0xa1c9f9 | 0xa1df28 | First |
| rec60a | 744 | 0x1856306 | 0x18591e6 | 0x185b205 | Rearmed |
| rec60b | 882 | 0x1cdbe72 | 0x1cded52 | 0x1ce0d71 | First |

1. `0x63d3cf3c` compares the value at `0x6453964c` with 1. This word
   is 1 in all three observations. A separate control runs the inline
   choice at `0x63925d46..0x63925d94`. Neither `0x63dba2cc` nor
   `0x63dba350` is called. In the frame handler the same test at
   `0x639250ee` takes the branch to `0x63925054`.
2. The byte at `0x6442ec68 + 0x28` is 60. The guest multiplies it by
   200. This gives 12,000 ticks, inside the tested limits 2,000 and
   17,000. The guest constructs the Thumb target `0x6392542d` at
   `0x6392509e` and writes the timer through `0x63763500`. The first
   slot now contains seven words
   `[0, stamp + 12000, 0x63d1010f, 0, 0x6392542d, 0, 0]`.
3. The next explicit entry is the dispatcher at `0x637635bc`. It
   reads an experimental status word at `0xf3c300f4`. With bit zero
   set, the guest disables slot 0 at `0xf3c30110`, acknowledges the
   bit at `0xf3c300fc`, then calls the stored target through
   `0x63cd1626` and `0x63d1010e`. With status 0 or 0x400 no callback
   runs, no EC message appears and the first alarm stays in place.
4. `0x6392542c` loads the frame number and calls `0x63921048`.
   On the original inputs, timing +0x2c holds 8,341 and frame +0x3268
   holds 4. The next tick is `stamp + 3 * 8341 - 200 * delay`, with
   delay 38 for preview and 24 for recording. The target becomes
   `0x639253e1`. The guest writes the new tick at `0xf3c30114` and
   1 to `0xf3c30110`. The second alarm is left pending in this study.

The scalar register accessors were previously checked in
[E7002](7002-avcam-9r-f3c3-f50abc-mmio-and-powerstatus-replays.md).
This experiment tests their use in context. The harness supplies a
pending bit, with no autonomous clock advance or synthetic IRQ delivery.

## Service setup and delivery

The [kernel adapter](../../tools/research/_avcam_ec_kernel.py) verifies
26 original LIRO service slots. It checks the symbol and ABS32
relocation at each offset in the 209-word `.init.data` array before
linking the corresponding empty ORIL header cell at `0x635c60d8` plus
the offset. No return value is supplied by a hook. The execution guard
admits the pinned ORIL code and original kernel or loaded module
executable ranges. Unresolved imports and unknown data accesses stop
execution. The ORIL code from the second page to `0x63dd6000` agrees
with all three samples. Only `[0x64046000, 0x645a21e4)` is imported,
leaving linking and the GOT under the updater's control. The experiment
allows guest stores to 84 declared ORIL data pages. On the shared GOT
page only two byte stores to `0x645a20f1` are admitted.

The startup interval `0x635dcb22..0x635dcb82` executes the complete
creation loops for 50 semaphores, 36 event flags and 76 message buffers
(MBFs). All 162 calls return zero. The first two groups use the
captured objects. The MBFs use the **packaged startup records** at
`0x64504768` with stride 72. The guest creates the buffers and sends
the messages. The host writes no message, function pointer or queue
cursor into a ring. The task objects are recovered data. See
[E1906](1906-avcam-liro-task-sync-and-irq-delivery-abi.md) and
[E1916](1916-avcam-task-semaphore-flag-service-contract.md) for the
static records and service conventions.

| Task object | Task ID | MBF ID | Ring | Initial free bytes |
| --- | --- | --- | --- | ---: |
| `0x6434cb10` | 0x42 | 0x20 | `0x644526f4` | 320 |
| `0x6434cd38` | 0x7b | 0x44 | `0x64457e40` | 252 |

The frame handler publishes five messages to 0x20. Each consumes 32
bytes including a four-byte link. The callback words are
`0x6392527d`, `0x63927135`, `0x63926105`, `0x63922a51` and
`0x63929cc5`. The timer callback separately publishes one message to
0x44 through `0x6393ff78`, `0x63d404bc` and `tsnd_mbf`. The original
seven-word payload is `[0x63cfdb61, 0, 0x63921ad5, 0, 0, frame, 0]`.

The harness invokes the event loop at `0x6394002c` with the EC task
object. `trcv_mbf` returns 28, restoring all 252 free bytes. The guest
dispatches through `0x63d20a1c` and `0x63cfdb60` to `0x63921ad4`
with the published frame number. This executes the pre-stage
`0x63b8c6e4`, both post stages `0x63b8d234` and `0x63b8d4c8`, then
returns before the next receive at `0x63940076`. Bit 2 in event group
20 and bit 9 in group 26 are set. The host explicitly selects the
order between the two runnable tasks. The
[selection experiment](1300015-avcam-ec-shutter-selection.md) checks
the first two 0x20 messages through the three shutter-count stores.
The remaining work in the queues is outside the experiment.

## Boundary controls

- Without the frame register inputs the first read at `0x63d66a38`
  stops on `0xf3402098`, width 4. Register arguments are retained.
- Using the unmodified captured MBF records instead of the packaged
  records reaches a waiting task outside the 24 MiB capture. The first
  send to 0x20 stops on the load at linked LIRO PC `0x606a4b3c`,
  address `0x60b67f20`, width 4. No waiter, thread or wakeup was
  reconstructed.
- Restoring only the main task's original 72-byte buffer record lets
  the frame handler finish and leaves the captured EC record intact.
  On both REC samples the empty EC ring retains a cursor 32 bytes past
  its base. The EC send stops at the same linked LIRO instruction, now
  reading `0x68401f20`. All three negative controls repeat on every
  sample with and without the extra observers.
- The four nonblocking UIPC receives on 0x0e0218 return `0xfffffc02`.
  The frame prefix also makes two LIRO flag polls returning −50.
  These outcomes are checked and retained. The EC synchronous ADC
  exchange is independently checked with and without a registered
  callback.
- The replay checks the original diagnostics. The frame handler logs
  an HS jump on preview60 and rec60b. The frame-selection prefix
  logs an off-field condition on the field-zero trials. These records
  go to the private logger. Their presence limits conclusions about
  continuous operation.

## Register inputs and limits

The [fixture](../../tools/research/_avcam_ec_ports.py) allows specific
PC, address, width and direction combinations only. It stops on a
different access. Default supplied inputs include the captured frame
ID at `0xf3402098`, line 0x9b at +0x94, test field bits at +0x28 and
status 1 at +0x10 relative to `0xf3402000`. The ADC status halfword
is 0x80. The GPIO bank selector is zero and the sampled port value
is 0x32. The three read-modify-write words at `0xf3c04100` start with
0x5ad04003, 0x5ad04004 and 0x5ad04005. The independent counter input
at `0xf3c300e0` is the frame stamp plus the saved span. The registered
utimer uses a declared counter word of 0x456789 at `0xf240350c`.
The original kernel monitor reads a disabled configuration word at
`0x604f8d94`. A separate control varies the ADC busy bit, line,
status, port selection, level, timer, three register seeds and counter
offset together. The reported counts agree with the baseline.

The ADC mask and delay registers only read back prior guest writes.
Window and pair stores have no hardware effects. The setup includes
neither automatic MMIO discovery nor implicit reads of zero. It gives
no evidence of physical timing, sensor delivery, queue wakeup order or
the electrical behavior of these registers.

## Inputs and setup

Run [avcam_ec_dispatch](../../tools/research/avcam_ec_dispatch.py) from the
project root. This command opts into the declared frame and peripheral
fixtures. It needs the local updater contents and the three private QEMU
inputs. For independent extraction of the updater files, run
`python -m tools.research.unpack_firmware firmware/Update_ILCE6400V200.exe`.
Set `DEV_A` and `DEV_B` to two copies of the resulting
`firmware.tar_unpacked/0700_part_image/dev` directory. Set `RUN60` to
the archived directory containing the three E8146 files. A new boot
cannot reproduce those exact bytes. For an updater-only experiment see
[the count table](1300013-avcam-ec-count-table.md#inputs-and-setup).

| Input | SHA-256 |
| --- | --- |
| `nflasha3_unpacked/av-cam.bin` | `90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e` |
| `nflasha3_unpacked/vmlinux.bin` | `12eeec829407595e28265f7d0db3b88c56f63a9f0fdd725c9c53c66a49643707` |
| `nflasha15_unpacked/kmod/liro.ko` | `72cb5700d34ecac6f8a9475f05268e55c94bf972183884bdb0e6d95edc40d9f7` |
| `nflasha15_unpacked/kmod/osal_uipc.ko` | `3743275bc964a2804b80cde4f589f60876b795fbeeccd3cbf2c18a0da2dc8567` |
| `nflasha15_unpacked/kmod/osal_ulogio.ko` | `9645f7bfc8148a5fcf52829dd3161fcbf95c58b246691e5d24ec5e302237c074` |
| `nflasha15_unpacked/kmod/utimer.ko` | `10bf86d6b707dfaf5bc36b11cad2030d7f8e0fcc6603cddc4061c3b3dde29436` |
| `preview60.bin` | `5b3c6a95a666b90777d38906b4fc075f76c168cc2be6ace9bf13474cfc948ae6` |
| `rec60a.bin` | `98bf264b6a48e8031f6b972f5128dfe5c0592ab75acec42a149d664beeb4aad1` |
| `rec60b.bin` | `ce177351b45b61325c622578900af45454139788ffa0aba36d85fb84cf079c3d` |

```sh
set -eu
out=$(mktemp -d)
python -m unittest -q tests.test_avcam_ec_counts tests.test_avcam_ec_dispatch
python -m tools.research.avcam_ec_dispatch "$DEV_A" "$RUN60" > "$out/a.json"
python -O -m tools.research.avcam_ec_dispatch "$DEV_B" "$RUN60" --reverse > "$out/b.json"
cmp "$out/a.json" "$out/b.json"
python - "$out/a.json" <<'PY'
from hashlib import sha256
from pathlib import Path
import sys
expected = "40ccb6121bd759ae7b8f8cc2e4d1719ca1d1238090e1476eed309a088237e76f"
if sha256(Path(sys.argv[1]).read_bytes()).hexdigest() != expected:
    raise SystemExit("Unexpected EC frame receipt")
PY
```

The two local extractions reproduced the same 98,185-byte LF receipt
on CPython 3.15.2 and optimized CPython 3.13.18, Unicorn 2.1.4 and
pyelftools 0.33. The implementation uses
[the original kernel logger and UIPC pool](9809-libmpr-original-logger-contract.md).
See also the [GPIO accessors](3003-avcam-s1a-periph-gpio-combophy-mmio-replay.md)
and [SYSV windows](6003-avcam-2e-sugi-clk-sysv-vph-dcd-dst-mmio-replay.md).
There is no physical camera or USB step.

The 123 trials each run with and without the extra register and memory
observers. The mandatory executable guard and the explicit device
fixtures remain in both profiles. Besides the controls above, the
verifier checks 1,089 original-code windows per profile, excluding
kernel setup and allocator priming. The registered service path uses
a cap of 6,000 instructions for the ADC prefix, 40,000 for object
registration, 30,000 for the frame handler, 4,000 for the timer
dispatcher and 100,000 for the EC receiver. The two command entries
are limited to 128 each. The two main-task windows are limited to
8,000 and 60,000. The sum of the kernel guard's instruction counts
over these trial windows is 10,329,623 per profile. An early receipt
lost the read at `0x6376319e` from the first main-task iteration
when the next one began. The final register digest includes both.
The verifier separately checks every utimer address, width, PC and
counter value. None of the count results changed.

The experiment is bounded before a later dynamic semaphore diagnostic.
An exploratory continuation of the frame worker reached the unresolved
kernel `snprintf` import via UIPC at `0x60604404` for ID 0x3601d.
There is no result for the rest of that iteration. The next ownership
question is how the runtime allocates and retains that ID.
