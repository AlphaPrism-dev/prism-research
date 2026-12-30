# E1300013. Converting EC values into ordinary counts and secondary codes

2026-12-26. Verified offline on the ILCE-6400 v2.00 updater. Addresses
are ORIL virtual addresses. This study concerns raw integer values.
It establishes no physical frame rate or exposure time.

**The original routine at `0x63db5676` produces two words.** At lower
input values the first is a count in 1–64 and the second is zero. At
higher values the first becomes zero and the second selects one of seven
codes. Four binary flag pairs and every unsigned halfword give 262,144
comparisons. All agree with the table model.

## Which numbers matter

With the two flags clear, the converter returns counts 1, 2, 3 and 4
at `0x15e8`, `0x14e8`, `0x1453` and `0x13e8` respectively. The
first threshold is inclusive. Subtracting one from `0x15e8` changes the
count from 1 to 2. The [linked frame experiment](1300015-avcam-ec-shutter-selection.md)
checks these decisions inside the original exposure and frame handlers.

The inputs to the Thumb function are r0 (unsigned halfword in the
callers), r1 and r2 (two binary flags) and r3 (first destination).
The first stack word points to the second destination. The replay
sets the next two stack words to 0x15e8 and 0x3ca, as in the first
preview call. The fixed path at `0x63b4da32` reads zero from
`0x6441ca6a`, through the pointer at GOT +0x25b4. Both packaged and
archived inputs select this path. The alternate branch at `0x63db526c`
has different dependencies and remains outside this result.

1. Below the seven immediate cuts, `0x63db5742` calls `0x63b4da24`,
   which tail-branches to `0x63b4d32c`. If r1 is set, the guest selects
   column 1. Otherwise r2 selects column 2 when set and column 0 when clear.
2. Starting at `0x63e6ac2a`, row *i* and column *c* have byte offset
   `6*i + 2*c`. The first halfword load at `0x63b4d346` uses row **1**.
   The guest returns the first row whose threshold is at most the input.
   The loop at `0x63b4d350` terminates at 64. No matched execution
   reads the preceding triplet or row 64. The last result is the
   saturation case.
3. At `0x63db5748` the guest stores the count. The secondary store at
   `0x63db574a` writes zero. On the high branch earlier stores instead
   write zero to the first destination. The same final instruction
   writes the selected secondary code.

For the high branch, take the first satisfied lower bound, top to bottom.
Only r1 selects between the two threshold columns. The final column is
the result of calling the separate rank helper at `0x63b4d6e0` with that
code. It reads `0x63e6a066`. Inputs 0 and 8 returned zero.

| r1 clear | r1 set | Secondary code | Rank value |
| --- | --- | ---: | ---: |
| 0x1a3a | 0x19f8 | 7 | 1200 |
| 0x19e8 | 0x19a5 | 4 | 960 |
| 0x193a | 0x18f8 | 6 | 600 |
| 0x18e8 | 0x18a5 | 3 | 480 |
| 0x183b | 0x17f8 | 5 | 300 |
| 0x17e8 | 0x17a5 | 2 | 240 |
| 0x16e8 | 0x16a5 | 1 | 120 |

## Testing a logarithmic approximation

The three columns closely follow the **empirical** expression
`4096 + ceil(256 * log2(R / i))` with R equal to `60000/1001`,
`50` and `48` in column order. The comparison uses integers. For a
ratio a/b at least one, the smallest integer k satisfying
`b^256 * 2^k >= a^256` is the bit length of
`floor((a^256 - 1) / b^256)`. A ratio below one uses the negative
floor of the reciprocal logarithm. This avoids host floating-point
rounding at exact powers of two.

Of 192 halfwords at rows 1–64, 189 match. Three stored values are
**three units higher**. Replacing the ordinary table with that expression
while holding the seven high cutoffs fixed would change nine decisions.

| Flags r1,r2 | Row | Predicted | Stored | Affected input codes | Firmware count vs approximation |
| --- | ---: | --- | --- | --- | --- |
| 0,0 | 16 | 0x11e8 | 0x11eb | 0x11e8–0x11ea | 17 vs 16 |
| 0,0 | 32 | 0x10e8 | 0x10eb | 0x10e8–0x10ea | 33 vs 32 |
| 0,1 | 7 | 0x12c8 | 0x12cb | 0x12c8–0x12ca | 8 vs 7 |

The formula is a comparison hypothesis. It cannot replace the ROM table
in a bit-exact replay. In particular, a close match to 48 in the third
column does not identify a physical 48 Hz clock.

## Inputs and setup

Run [the verifier](../../tools/research/avcam_ec_counts.py) from the
project root using the pinned dependencies. For extraction use
`python -m tools.research.unpack_firmware firmware/Update_ILCE6400V200.exe`.
Set `DEV_A` and `DEV_B` to the two copies of `0700_part_image/dev`.
Each must contain `nflasha3_unpacked/av-cam.bin`, 16,674,456 bytes,
SHA-256 `90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e`,
loaded at `0x635c6000`. The 390 bytes from `0x63e6ac2a`, including
the preceding triplet, have SHA-256
`7c381f71d185d53308e066b279c05d34f022f67b25bee90c4e1ce9d9c0bf1420`.

```sh
set -eu
out=$(mktemp -d)
python -m unittest -q tests.test_avcam_ec_counts
python -m tools.research.avcam_ec_counts "$DEV_A" > "$out/a.json"
python -O -m tools.research.avcam_ec_counts "$DEV_B" --reverse > "$out/b.json"
cmp "$out/a.json" "$out/b.json"
python - "$out/a.json" <<'PY'
from hashlib import sha256
from pathlib import Path
import sys
expected = "989266de0726947682ce320122a3322e550e2edaa459e911ae9641132f2e3c05"
if sha256(Path(sys.argv[1]).read_bytes()).hexdigest() != expected:
    raise SystemExit("Unexpected EC count receipt")
PY
```

Unicorn 2.1.4 executes the unchanged routines with a 1,024-instruction
cap, one scratch stack, both result words prefilled with 0xa5 bytes and
no device or service mappings. At 860 boundary trials, read observers
check each selected halfword and write observers check both ordered
stores. The callee-saved registers are checked there. The exhaustive
sweep runs without these observers and checks the return PC, stack and
result pair every time. Each stream digest covers two bytes per input
in ascending input order, first count then secondary code. CPython
3.15.2 and optimized CPython 3.13.18 produced the same 1,186-byte LF
receipt after normalizing the order of reported differences.

No worker schedule, sensor delivery or physical output was assumed.
The remaining numerical boundary is the alternate conversion selected
by a nonzero mode byte.
