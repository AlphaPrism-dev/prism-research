# `ro_words` — word-targeted physical register reader

Small read-only reader for the ILCE-6400 capture sessions. It maps one 4 KiB
page of a memory file at a time, makes one volatile load of exactly the
requested width per listed address, and prints one JSON line per read.

It never writes, never maps more than one page, never dumps a whole page, and
refuses every address that is not an exact `(address, width)` pair in its
hard-coded approved table, on a page that is both in its hard-coded allowlist
and explicitly authorised with `--go`.

## Build

Camera build (this is the normal build; it reads only `/dev/mem` and rejects
`--mem` as an unknown option):

```sh
cd /home/alex/Bionz-x-research-QEMU/loop/tools/capture
gcc -std=c99 -D_GNU_SOURCE -Wall -Wextra -Werror -O2 -o ro_words ro_words.c
```

Host test build (adds `--mem <file>` and prints `HOST TEST BUILD` to stderr):

```sh
cd /home/alex/Bionz-x-research-QEMU/loop/tools/capture
gcc -std=c99 -D_GNU_SOURCE -DRO_HOST_TEST -Wall -Wextra -Werror -O2 \
  -o ro_words_host ro_words.c
```

ARMv7 static build intended for the camera:

```sh
arm-linux-gnueabihf-gcc -std=c99 -D_GNU_SOURCE -Wall -Wextra -Werror -O2 \
  -static -march=armv7-a -o ro_words_arm ro_words.c
```

**No ARM cross-compiler is installed in this environment. The ARM build has not
been run and is untested.** Build it on a machine that has
`arm-linux-gnueabihf-gcc`, then push it with the debugger as usual. The source
uses `_FILE_OFFSET_BITS=64` so the 32-bit `off_t` still addresses the pages
above 2 GiB.

## Usage

```
ro_words --go <page> [--go <page> ...] [--samples N] [--interval-ms M]
         [--state TEXT] [--lens-extended] <addr>:<width> [<addr>:<width> ...]
```

The camera build has no `--mem` option; the host test build (`-DRO_HOST_TEST`)
adds `--mem <file>`.

- `<addr>` is a full physical address in hex, `<width>` is `1`, `2` or `4`, and
  the address must be aligned to the width.
- A read is refused unless `(addr, width)` is exactly one of the approved pairs
  in the "Capture commands" below (group A bytes `0xF6000000..0xF6000010`,
  group A words `0xF6000000 +0x00/+0x04/+0x08/+0x0C`, and the group B, C, D
  pairs). Any other offset inside an allowed page, or a different width at an
  approved offset, exits `2` with no read.
- The optional lens bytes `0xF6000011..0xF60000FF` (width `1` only) are refused
  unless `--lens-extended` is also given.
- The only pages accepted are:
  `0xF0304000 0xF2400000 0xF2401000 0xF2404000 0xF2900000 0xF2932000
  0xF3428000 0xF6000000`.
  A read is also refused unless its page was passed with `--go`.
- `--samples` defaults to 1, maximum 1000. `--interval-ms` defaults to 0.
  At most 64 addresses per invocation.
- The camera build always opens `/dev/mem`. The host test build's `--mem`
  points at a regular file and prints `HOST TEST BUILD` to stderr.
- All arguments are validated before the memory file is opened. Any invalid
  argument exits `2` with no read and no `attempting` line.

Exit codes: `0` all reads succeeded, `2` invalid arguments, `3` at least one
SIGBUS/SIGSEGV was caught (the scan still continued), `1` open/mmap failure.

Each read produces one stdout line, for example:

```json
{"pa":"0xF6000000","width":1,"value":"0x5A","sample":0,"uptime_s":1234.56,"state":"lens attached"}
```

A caught fault prints `"error":"bus error"` instead of `"value"`. The
`attempting <addr>` line is written to stderr immediately before each access.
stdout is unbuffered. `--state` is JSON-escaped.

## Test

```sh
cd /home/alex/Bionz-x-research-QEMU/loop/tools/capture
python3 -m unittest test_ro_words.py -v
```

The tests compile two host binaries into `build/`: the test build
(`-DRO_HOST_TEST`) and the normal camera build. They use large sparse regular
files via `--mem`, and cover all allowed widths, missing/foreign `--go`,
misalignment, bad widths, "no read when any argument is invalid", an unlisted
in-page address, the `--lens-extended` gate, the normal build rejecting
`--mem`, every command in "Capture commands" running against a sparse file, a
caught SIGBUS with the scan continuing, and an unchanged file hash.

## Capture commands

Run these only during the interactive session, with the per-page go-ahead
ticked, from the pushed helper directory (the handover uses `/tmp_bt`). Append
stdout to `reads.jsonl` in `artifacts/captures/<YYYYMMDD>-mmio/`. Replace
`<MODEL>` with the lens model actually mounted.

### A. Lens window, `0xF6000000` (14 unmodelled addresses; 21 reads)

Only the 17 bytes `+0x00..+0x10` that the firmware itself reads, then the words. Repeat both commands
with `--state "no lens"`. Bytes `+0x11..+0xFF` are optional and come last: nothing shows the firmware reads
them, so their side effects are unknown.

```sh
args=""
for i in $(seq 0 16); do
  args="$args $(printf '0x%08X:1' $((0xF6000000 + i)))"
done
./ro_words --go 0xF6000000 --samples 5 --interval-ms 1000 \
  --state "lens attached, <MODEL>" $args >> reads.jsonl

./ro_words --go 0xF6000000 --samples 5 --interval-ms 1000 \
  --state "lens attached, <MODEL>" \
  0xF6000000:4 0xF6000004:4 0xF6000008:4 0xF600000C:4 >> reads.jsonl
```

The optional bytes `+0x11..+0xFF` are allowed only with `--lens-extended`
(width `1` only). At most 64 addresses fit in one invocation, so split the
range. Example for the first three bytes:

```sh
./ro_words --go 0xF6000000 --lens-extended --samples 1 \
  --state "lens attached, <MODEL>, extended" \
  0xF6000011:1 0xF6000012:1 0xF6000013:1 >> reads.jsonl
```

### B. Status reads (9 pairs)

`0xF29320C0` is polled: a 100-sample, ~10 ms time series. The rest are idle
snapshots.

```sh
./ro_words --go 0xF2404000 --samples 1 --state "session B idle" \
  0xF2404010:2 0xF2404110:2 0xF2404210:2 >> reads.jsonl

./ro_words --go 0xF2900000 --samples 1 --state "session B idle" \
  0xF2900030:4 >> reads.jsonl

./ro_words --go 0xF2932000 --samples 100 --interval-ms 10 \
  --state "session B polled" 0xF29320C0:4 >> reads.jsonl

./ro_words --go 0xF2401000 --samples 1 --state "session B idle I2C" \
  0xF2401000:2 0xF2401010:2 0xF2401014:2 0xF2401020:2 >> reads.jsonl
```

### C. eMMC0 vendor registers, `0xF0304000` (15 unmodelled read/write pairs; 9 reads)

Camera idle, no card activity, no file access. First the offsets covered by the
driver's own register dump, then `+0x244` and `+0x4FC` last, one at a time.

```sh
./ro_words --go 0xF0304000 --samples 1 \
  --state "session C idle, no card activity" \
  0xF0304100:4 0xF0304108:4 0xF030410C:4 0xF0304124:4 0xF0304158:4 \
  0xF0304204:4 0xF0304208:4 >> reads.jsonl

./ro_words --go 0xF0304000 --samples 1 \
  --state "session C idle, +0x244 last" 0xF0304244:4 >> reads.jsonl

./ro_words --go 0xF0304000 --samples 1 \
  --state "session C idle, +0x4FC last" 0xF03044FC:4 >> reads.jsonl
```

### D. AudioIp and SIRCS

```sh
./ro_words --go 0xF3428000 --samples 1 --state "session D idle" \
  0xF3428000:4 >> reads.jsonl

./ro_words --go 0xF2400000 --samples 1 --state "session D idle" \
  0xF2400000:4 >> reads.jsonl
```

## Safety rules

- The unattended loop never touches the camera. This tool is run only in an
  interactive session with a human present, after the per-address/per-page
  go-ahead checklist in `loop/HANDOVER-capture.md` is ticked.
- One page, one `mmap`, `O_RDONLY|O_SYNC`, `PROT_READ`, 4 KiB. No `read()` on
  `/dev/mem`, no bulk scans, no DRAM.
- Read only the listed offsets. The hard-coded approved `(address, width)` table
  refuses everything else, so a typo inside an allowed page is not read. Do not
  dump whole pages: other offsets can pop a FIFO or clear a status (for example
  the eMMC data port).
- Writes: none. Helpers live under `/tmp_bt`; remove your own helper afterwards.
- The SIGBUS/SIGSEGV handler only makes a *precise* abort survivable, and it is
  armed only while a load is in progress. A fault at any other time restores
  the default action and kills the process. It does not cover imprecise aborts,
  and a kernel-mode fault still reaches Sony's exception monitor and
  warm-boots the camera.
- Before and after every session record `/proc/uptime` (it must rise), the
  debugger ping, the `/tmp_bt` listing and `/proc/klog`.
- Results stay in `artifacts/captures/<YYYYMMDD>-mmio/` (git-ignored). Never
  upstream, never in a pull request.
- The camera build has no `--mem`: it always opens `/dev/mem`, so a physical
  page number cannot be redirected into another file. `--mem` exists only in
  the host test build (`-DRO_HOST_TEST`) with a regular file, and proves the
  argument and fault logic, not hardware behaviour.
