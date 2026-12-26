# E1300019 — EC reads the av-cam ADC cache through synchronous UIPC

2026-12-26. Verified offline on the ILCE-6400 2.00 updater. The eight-byte
request on `0x00720018` is **ADC_GET_DATA**. For unit 0, channel 2, the
original callback reads `0xffff` at `0x64438968` and stores it in the
message at +6. This is the initialization value and the value in all
three [E8146](8146-dfeout-resource-mask-lifetime.md) QEMU captures.
It establishes no physical ADC reading. The same client can return
`0xffff` after a failed send without any callback.

## Inputs and setup

Run the [verifier](../../tools/research/avcam_ec_adc.py) from the repository
root with [the pinned dependencies](../../requirements.txt). The stock
case requires only the extracted updater. The optional second argument
requires all three E8146 images. The verifier checks each 24 MiB image
against its published SHA-256 before use. The captures and updater stay local.
For a fresh extraction use
`python -m tools.research.unpack_firmware firmware/Update_ILCE6400V200.exe`.
Set `DEV` to the extracted `0700_part_image/dev` directory. The optional
`RUN60` variable points to the archived directory containing the three
QEMU images.

```sh
set -eu
out=$(mktemp -d)
python -m tools.research.avcam_ec_adc "$DEV" > "$out/updater.json"
if [ -n "${RUN60:-}" ]; then
    python -m tools.research.avcam_ec_adc "$DEV" "$RUN60" > "$out/history.json"
fi
python - "$out" <<'PY'
from hashlib import sha256
from pathlib import Path
import sys
directory = Path(sys.argv[1])
expected = {"updater": "97c168f3b797522c29522a8b61bf992f0b1e7194aaa43266c5a5e85a397f06f6",
            "history": "ef547be961b46e79cb508bc5040f8dad5d03d45681d54a9dc34dc8e774c82a99"}
for report in directory.glob("*.json"):
    if sha256(report.read_bytes()).hexdigest() != expected[report.stem]:
        raise SystemExit(f"Unexpected ADC receipt in {report}")
PY
python -m unittest -v tests.test_avcam_ec_adc
```

| Updater or extracted file | SHA-256 |
| --- | --- |
| `Update_ILCE6400V200.exe` | `ea460cbec5f8b62119630f0a653eeca4f4ffad887670e60c0fd9c0345e6b30a6` |
| `nflasha3_unpacked/av-cam.bin` | `90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e` |
| `nflasha3_unpacked/vmlinux.bin` | `12eeec829407595e28265f7d0db3b88c56f63a9f0fdd725c9c53c66a49643707` |
| `liro.ko` | `72cb5700d34ecac6f8a9475f05268e55c94bf972183884bdb0e6d95edc40d9f7` |
| `osal_uipc.ko` | `3743275bc964a2804b80cde4f589f60876b795fbeeccd3cbf2c18a0da2dc8567` |
| `osal_ulogio.ko` | `9645f7bfc8148a5fcf52829dd3161fcbf95c58b246691e5d24ec5e302237c074` |
| `backup.ko` | `63c69e991a8da77e301a7090c8ba6e4dcced43921e88415e3591cf0e96dbb2c6` |
| `0110_backup/SYSASTRA-DSLR/DX2/CX62600_UC2.bin` | `241c8521035bc9ff1edbe66cf3d42d81879a4bef8ff9e21cbfb84530a1446154` |

Both extractions (`extracted_ILCE6400V200`, `recheck-goal20-ILCE6400V200`)
gave byte-identical JSON with the captures on Python 3.15.2 and 3.13.18,
Unicorn 2.1.4 and pyelftools 0.33. SHA-256 of stdout including LF was
`ef547be961b46e79cb508bc5040f8dad5d03d45681d54a9dc34dc8e774c82a99`.
The updater-only JSON reproduced independently with SHA-256
`97c168f3b797522c29522a8b61bf992f0b1e7194aaa43266c5a5e85a397f06f6`.
A missing or mismatched input fails the selected run. The unit tests use
constructed observations.

## Ownership and boundary

Querying `literal_ref` for `value = 0x720018` in the hash-matched, read-only
av-cam index returned 13 candidate functions. The [service roots](../avcam-map/service-roots.tsv)
distinguish the callback from task 55 (`0x63a5994c`). The task's
`0x63a59c88` references `TSK_ADC` and the command table at `0x64559474`.
Its `get_d` / `ADC_GET_DATA` entry `0x63a59c45` parses two decimal arguments
and creates the same `0xfff0` message. The synchronous route runs in the
sender's call chain. It needs no scheduled task 55 iteration.

The [E9809 kernel fixture](9809-libmpr-original-logger-contract.md) runs
the original UIPC pool initialization from an allocated arena with an
uncontended task and stack. Its logger is unused. Following
[E9858](9858-libmpr-original-backup-read-ipc.md), the harness runs the
256 lock pairs through `backup_init+0x5c` (exclusive) and `Data_init`
on the read-only packaged preset. No device registration or storage I/O
runs. Only seven zero-addend `R_ARM_ABS32` imports from `liro.ko`
`.rel.init.data` populate data words at `0x635c60d8 + offset`. Their
saved pointers independently match UIPC and Backup text bases
`0x5f047000` and `0x5f05e000`. The harness links them at `0x60600000`
and `0x60700000`. Executed ORIL pages match all three captures at
`0x635c6000` plus file offset. The memory and PC hooks only observe.

1. The setup slice `0x6386422e..0x63864246` (end exclusive) calls
   `Backup_read_4Byte` via `0x635dd754` (slot +0x2bc). Keys `0x00f90235`
   and `0x00f90234` supply words 0 and 2 at `0x642ff3b4` and `0x642ff3a8`.
2. The BL at `0x635ddb2e` enters `0x63a599d0`. Four `osal_stat_sem`
   calls (+0x19c) inspect `0x7201de/0x7204c4/0x720205/0x720206`.
   None takes the conditional signal path in the fresh pool. The
   original fill at `0x63a599de` sets all 48 cache bytes to 0xff.
   `0x63a59a1a` calls `0x635dd490` (+0x1c8) with queue `0x00720018`,
   handle cell `0x6439f180`, Thumb pointer `0x63a59709` and context 0.
   The bracket at `0x63a59a1e` excludes the next service.
3. EC enters at `0x63864184`, four bytes before the stack argument at
   `0x63864188`. It allocates 8 bytes with flag 1 via `0x635dd4ac`
   (+0x1cc), stores the word `0xfff0` and selector bytes at +4/+5,
   sends via `0x635dd404` (+0x1b4), reads +6 at `0x638641b2` regardless
   of status and frees the same block via `0x635dd4c8` (+0x1d0). The
   allocator's pointer store at UIPC +0x2a94 matches both calls.
4. In `osal_uipc.ko` text, the registration and send paths test bit 15
   and narrow the ID to `0x0018` at +0x3088 and +0x3394 respectively.
   +0x3054 installs the descriptor in the same queue field that +0x33d0
   reads. +0x3478 calls
   `__default_cb` with the 12-byte header. +0x2464 calls the registered
   Thumb pointer with the payload and context. `0x63a59708` dispatches
   `0xfff0` to `0x63a596a8`. For unit < 2 and channel < 12,
   `0x63a596c8` loads a halfword at `0x64438964 + 2*(12*unit + channel)`.
   `0x63a596cc` copies it to +6. An invalid selector uses `0x63a596ba`
   to write `0xffff` without reading that table. The wrapper returns
   zero at +0x2470 on both paths.

## Controls and data freshness

| EC call | +6 at send entry | Send status | Callback store | EC return |
| --- | --- | --- | --- | --- |
| First send on a fresh CPU after registration | 0 | 0 | `0x63a596cc` | `0xffff` |
| Before registration | `0xa5a5` | `0xfffffc04` | none | `0xa5a5` |
| Registered | `0x5a5a` | 0 | `0x63a596cc` | `0xffff` |
| After unregistration | `0xffff` | `0xfffffc04` | none | `0xffff` |

The separate updater run starts with registration and has no earlier
send, diagnostic call or marker. For the other three rows, the two
markers come from prior allocations, kernel `memset` and free.
The three calls reused `0x6201a00c` in this fixture. The original
unregistration prefix `0x63a59aec..0x63a59afa` uses +0x1c4, removes
the link at UIPC +0x2f80 and frees the callback. The final control
inherits the previous real reply. A returned number alone cannot prove
service delivery, including the earlier isolated [client samples](../avcam-map/linked-v2-functions-3.jsonl).

The separate source-fill loop `0x638f1e86..0x638f1e96` starts with
r3 = 0 as at `0x638f1e66` and initializes twelve halfwords at
`0x6442fed6` to `0xffff`. With state word `0x6433d800` zero,
`0x638f2184` sends nothing. In each E8146 image the state is 2,
the inhibit byte at `0x64496bcd` is zero, and both this source and
unit zero's cache match the two original fills. Only the state word
and unit one's 24 cache bytes are imported. The saved handle
`0x68882700` points outside these captures and is never installed.
The original publisher now sends `0xfff2` on the same queue. Twelve
loads at `0x63a5974e` and stores at `0x63a59750` copy the unit-zero
payload into the cache. The EC reply still comes from original code.

The upstream scan path was inspected statically. The callback table
written at `0x63a595d4` holds `0x638f21fd` and `0x63a598dd` at
`0x6439f174` and `0x6439f178` respectively in all three
captures. The first path can update selected source halfwords at
`0x638f23da`. The second writes the unit-one cache at `0x63a598f2`.
Both call `0x63d79ede`, whose valid-unit path reads a halfword at
`0xf2406014 + 0x1000*unit + 4*channel` (PC `0x63a590aa`). This gives
`0xf240601c` for the EC selection. The verifier maps no ADC registers
and never calls either scan callback.

Each run also checks all 24 valid `get_d` selections and rejections
`(2,0)` and `(0,12)`. The valid unit-one stores are `0x03ff` with
the captures and `0xffff` at initialization. The diagnostic command
itself returns zero. Each full client call checks the stack, preemption
depth, callee-saved registers and original allocator lifetime. ORIL calls
have a 4,000-instruction bound. Prefixes end at explicit brackets.

The harness chooses the slices and their order. The snapshots establish
values at three instants, without a timestamped EC send or evidence
that the publisher ran then. Boot, ADC conversion and interrupts, sample
freshness, normal scheduling and live camera behavior remain open.
