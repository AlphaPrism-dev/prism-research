# E1300018 — Why the ILCE-6400 keeps the previous finder timing for four intervals

2026-12-26. Verified offline on the ILCE-6400 2.00 updater with full-system
QEMU and independent Unicorn controls. The relevant menu is **Finder Frame
Rate**. The resolution control and the still EE request from
[E1300008](1300008-avcam-still-ee-profile-and-shutter-count.md) have separate roles.

On all nine exits from fast finder mode across three QEMU boots, the old
timing word remained active for four intervals. During each interval the
exposure worker selected a retained pair `(0,1)` in place of its ordinary
`(4,0)`. The next frame used that pair. This explains the short excursions
to **2/4/4** even though the four scalar lookup results were unchanged
in the detailed finder trace. A separate parity test explains **1/1/1**.
The same route with Finder Frame Rate left at Standard stayed at 4/4/4.
None of these numbers measures physical panel refresh.

## What actually ran

I booted each run on a new private overlay with live-view bars, no lens
and no inserted card. QMP presses selected Viewfinder (Manual), toggled
eye contact, opened Finder Frame Rate, selected High or reconfirmed
Standard, switched to Monitor (Manual), then back to Auto. I checked the
head-0 screenshots, including the highlighted value before confirmation.
No application setting, camera decision, event result or RAM word was
supplied by the host in these runs.

The four logs below use three v7 observer profiles, all with the same
firmware. Each starts at the paused checkpoint before the first key.
Each interval runs from a hit at `0x63924a38` to just before the next hit.
I discarded partial intervals at both ends. Counts are the original CPU
stores at `0x63928ae8`, `0x63928b74` and `0x63928c62`, checked against
F+`0xa44`, F+`0xa50` and F+`0xed0` at `0x63928d5c`. F is `0x64350f04`.

| Trace | Intervals | 4/4/4 | 2/4/4 | 1/1/1 | Alternate pair | Partial hits before / after |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| High | 1,394 | 1,379 | 9 | 6 | 12 | 26 / 56 |
| Standard | 1,702 | 1,702 | 0 | 0 | 0 | 22 / 55 |
| Applied timing, High | 1,445 | 1,428 | 12 | 5 | 12 | 17 / 56 |
| Deadline, High | 1,448 | 1,432 | 10 | 6 | 12 | 13 / 32 |

All 5,989 intervals carried command `0x102` and the same eight observed
bytes of [CS row 2](1300009-avcam-cs-command-rows.md). In all 5,985
adjacent pairs the six EC results at A+`4,10,14,18,1c,20` (hex offsets,
A = `0x64353570`) matched the values present in the following frame.
The detailed profiles also sample the selector reads. The sample
at F precedes the post callback for the same frame number.

The first two runs used the [finder profile](../../tools/research/avcam_ee_finder_probes.json).
The active imager keys 1 and 3 still gave 1996 × 570 and 1996 × 800,
both with H/V 619/1940. High spent 111 intervals on key 1 and 1,283 on
key 3. In four intervals the active key differed from the new resolution
request. Standard gave 133 and 1,569 with no such difference.

## Why the recorded rate byte is insufficient

The observed inputs at F are the resolution (+`0xac`), still EE rate
(+`0xbc`), high-speed selection (+`0xc0`), HDMI (+`0xc4`) and EVF
(+`0xc8`). The guest tests EVF at `0x63927b70` before it tests High at
`0x63927b78`. With both set it calls `0x638e91ec(7)`. In the High trace
the result was 0 on all 477 calls. This reaches `0x63929adc`, selecting
mode 4 at F+`0x9b0` and hint 4 at F+`0xeb8`.

Otherwise the second EVF test at `0x63927bb4` can skip the rate load at
`0x63927bba`. In these two traces EVF and rate changed together.
Every observed rate load read **0**, even though the frame contained 1
while the finder was active. High gave 767 loads and hints 2/0/4 in
767/150/477 intervals. Standard gave 874 loads and hints 2/0 in 874/828.
The independent settings below test combinations that the menus did not produce.

## The four-interval delay

In the High trace, compare the EC enable with the predicate “hint equals
4” from an earlier interval. On the common 1,385 observations for lags
0 through 9 the mismatch counts are `28 21 14 7 0 7 14 21 28 35`.
The Standard control is constant, so every lag fits. Two further boots
observed the producer and consumer directly, using the
[timing](../../tools/research/avcam_ee_timing_probes.json) and
[deadline](../../tools/research/avcam_ee_stamp_probes.json) profiles.

1. In interval **n**, the call at `0x63922f08` enters `0x638f50ac` with
   `(1, requested mode, 0)`. The change reaches `0x63c13222(3, mode)`.
   The pending and applied modes now differ. At `0x638f5228` the deadline
   on the stack is `0xffff0000`. The store at `0x638f5238` sets
   `0x6433f4f4` to −1. A negative count holds the old timing.
2. In **n+1**, the call at `0x63c1293e` passes that interval's number,
   0 and 0 after the object pointer. The path through `0x6362abe4` and
   `0x63c12f4e` enters `0x63c12eda` with r3 = the old mode (0 or 4)
   and stack argument 0. The calculation yields
   `((n+1) + 3) & 0x00ffffff`. For example, 682 gives 685.
   At `0x63c129b8` the original store puts this deadline in
   `0x64191ef0 + 0x1c`. The object state changes from 2 to 3.
3. The next three calls at `0x638f5262` subtract the current stamp.
   The result passes through the 24-bit mask at `0x63cfdb76` to
   `0x638f526c`. The counts stored at the ends of **n+1, n+2, n+3**
   are 3, 2 and 1. At the next tick the routine at `0x638f539c`
   decrements only a positive count. On **n+4** it reaches zero and
   `0x638f53bc` copies `0x6433f504` to `0x6433f500`. The applied mode
   goes to timing +`0x14` at `0x638f53e0`.
4. The EC job sees the same frame number and mode in its timing copy
   at `0x6435592c`. The load and store at `0x63b91706/08` supply
   W+`0x224`, W = `0x643f0f38`. W+`0x258` already contains the
   current hint. The original helper starts at `0x63b98b90`, four bytes
   before the indexed push. For the measured side inputs at W+`0x204`,
   +`0x246` and +`0x3b5` (all zero), mode 4 writes the pair 0/1 at
   +`0xb0/b4` and enables it at +`0xb8`. Mode 0 clears the enable and
   can leave the pair in memory. All twelve observed bytes at +`0xb0`
   reappear at the post callback's object `0x643ed99c`.

The seven change stamps in the timing run were 663, 787, 856, 1091,
1428, 1455 and 1494. The deadline run gave 681, 804, 868, 1099, 1444,
1475 and 1506. In both runs the post callback saw the old mode for
four intervals at every change.

## Two effects on the shutter fields

In the detailed High and Standard logs all four scalar inputs to
`0x63db5676` were `13e8,13e8,14e8,13e8` (hex). Their outputs were
`4,4,2,4`, all flags clear. The choice at `0x63b9dc38` starts with
`(4,0)` from `0x643ebb5c + 0x33c`. With the retained enable set
and the new hint different from 4, the guest loads the alternate
pair at `0x63ba15ba` and writes it at `0x63b9dcbc/cc`.
The detailed High trace shows this at 785–788, 1078–1081 and 1424–1427.

On the next interval `0x638fadca` reads A+4 = 0. The new hint 2 turns the
pair into `(2,0)`. A+`0x18` and the lower bound A+`0x14` both remain 4.
That gives 2/4/4 in nine of twelve cases. The other three overlap a phase
override. In six intervals overall, the sum of F+`0xec0` and the field
bit is odd. Both clamp calls reach `0x638fb668` and return 1. The separate
sum of F+`0xed8` and the field bit is also odd, producing the third 1.
The position of those overrides varies by boot.

## Independent controls

The [history verifier](../../tools/research/avcam_ee_history.py) uses the
[E8146 preview data](1300010-avcam-preview-shutter-floor.md#inputs-and-setup)
and executable bytes from the updater. The four original handlers receive
independent binary settings. Each of the 16 combinations runs with
three DFS mask/status inputs at `0x64330688/680` (2/1 from the saved
state, 2/0 and 8/1 as controls) and five count/code cases. These are
fixture inputs. The result 0 for argument 7 alone cannot identify a mask.

Each pass checks 240 cases over 2,496 original-code windows. Of these
cases, 140 reach the flag boundary at `0x635dcf40` and 100 reach the lock
at `0x635dcfb4`. No response is supplied. The independent count window
stops before the delay store by default. With the single-store latch it ends
at `0x63928d8a`. In 28 cases the candidate differs from the active key.
Sixteen propose `0x12` without the quality read. Twelve propose key 1
while the active key remains 3. The initial expectation that every flag
path also looked up the previous CS row failed. The fast path skips that
lookup, which the verifier now checks separately.

The same pass also makes 256 DFS calls, 260 clamp calls and 48 independent
pair-selection runs through both stores. A separate guest permits the
timing globals on page `0x6433f000` for 357 further windows. These cover
140 calls of the deadline arithmetic including wrap, one stop at the
mode 3 helper `0x63d73c86`, 16 checks of a full 1 KiB EC object, 28
delay settings followed by six ticks each and two negative sentinels.
Both sentinel paths stop before `0x63d403e0` with r0 = 4 and r1 = `0x2016`
or `0x2047`. A separate tick checks the hold. The timing windows supply
the stack status explicitly and do not simulate task scheduling.

## Inputs and setup

Use the ILCE-6400 updater, two independent extractions and three
private E8146 files from [E1300010](1300010-avcam-preview-shutter-floor.md#inputs-and-setup).
The replay authenticates each input. Only the optional log comparison
needs a log from the table. The QMP recipe below can collect new observations
without any of these historical captures.

```sh
python -m unittest -q tests.test_avcam_still_ee
python -m tools.research.avcam_ee_history "$IMAGE_A" --history "$HISTORY" --finder
python -m tools.research.avcam_ee_history "$IMAGE_A" --history "$HISTORY" --finder --delay-latch --finder-log "$TRACE"
python -O -m tools.research.avcam_ee_history "$IMAGE_B" --history "$HISTORY" --finder --delay-latch --finder-log "$TRACE" --reverse
```

The four private v7 logs have the following SHA-256 digests and paused offsets.

| Run | SHA-256 | Bytes before interval search |
| --- | --- | ---: |
| High | `670035def03cff0e4dd14c5b06f87570fe9bba2cc99821c99cd71f4d5a2ff037` | 3,292,318 |
| Standard | `3b586f6771faa1e7e44f93e6fd047929619a31f2e1a896ecb0cf1dac7f45e99a` | 2,403,953 |
| Applied timing | `154a819506c5d3e0210c44a0fbf9843f4cdd449159bc6b1ab5dee612a7ebf0a4` | 3,082,375 |
| Deadline | `66bac52e7a00b2cd9d816008ec8236404a004252aa0f403b4e6209880848d0b4` | 3,372,872 |

CPython 3.15.2 and optimized 3.13.18 with Unicorn 2.1.4 gave identical
LF receipts in opposite case order. Each pass uses two scratch layouts
with and without passive CPU observers. The older 220-case latch receipt
still matches E1300010. The new receipt digests are as follows.

| Comparison | SHA-256 |
| --- | --- |
| Finder, default delay policy, no log | `5b04275ec663fbf6db88a2a184e13da593dabe30354dfff488e8f5bec5e06feb` |
| Finder, delay latch, High | `59d3386981750892cc4249ab582c2033e905de8e6241a6bcb7995315c62489d9` |
| Finder, delay latch, Standard | `a1bb1ae50f6523b1011aa2377a15bf0fb2ee60912e056ddd7b5776706a3aa9d0` |
| Finder, delay latch, applied timing | `5c0b1bf0a0c782e074dcdb27f1b60e270637dab5a45e0ebd9c2c336f8fc0d7b1` |
| Finder, delay latch, deadline | `f2e3dcc1c6abd3bff5288f12a3d8156ea09578b66e06f482cf7b75004e21ce98` |

## Fresh QEMU runs

The reference build used QEMU 11.1.3, upstream
`005c61c0ef6f6ae615283440b4bb7be51b2c6ddd` with the E8146 sony-a6400
overlay. The ARM system executable SHA-256 was
`0d749026d3f13fc131bb69837eb2df2f488a403e19bf13df558bfba02c66d441`.
The [v7 source](../../emulators/qemu-a6400/tools/tcg_trace.c)
hashed to `3798d07451d23dd295f162db94b97f211373290871a92cfaadb2e79543f2cc51`
and the plugin to `e9cddff7f9f5b407a5d4d1b463ff1aea7156681dbc10abe5d822d36132dc4075`.
Plugin binary hashes can change with the output name on macOS.
The driver uses the probe's registered VA and hit index. The sampled
PC register can still contain the translation block's address.

Two additional boots without the plugin repeated all 29 checkpoints for
each route. The five request words, three preset bytes, three counts and
twelve frame fields matched, including the two extra timing runs for High.
The digest of compact JSON over those four lists per checkpoint in order
(no final newline) was
`a923b22e6f9dd29c03a57533e2ebcf15b496b587afc2fd8bfc42901f9d409c8f`
for High and
`48a82b99d3017bcc6530c31aa7f71ac7d39b2347fcd9a02dcc419ce3f49366d4`
for Standard. Counts were 4/4/4 at every pause, including on routes
with shorter excursions. The five separate DFS words and PPM digests
are excluded from this agreement. In the control without the plugin,
DFS differed at step 03 for High and 00/05 for Standard. The PPM
differed at 12/13/15/28 for High and 12 for Standard.

<details>
<summary>Collect the observations on a new private overlay</summary>

Use the repository's QEMU 11.1.3 setup with plugins enabled. The tested
headless configure options were `--target-list=arm-softmmu --enable-plugins
--disable-werror --disable-docs --disable-sdl --disable-cocoa`. Build
`qemu-system-arm`, `qemu-io` and `qemu-img`. Set `A6400_QEMU_DIR` to this
source tree and `UPDATER` to the unpacked `firmware.tar_unpacked` directory.
Use the repository Python environment and absolute paths without spaces.
Build the data once with dosfstools 4.2 and mtools 4.0.50. Use UTF-8 for
the FAT build. The recipe checks the manifest, all outputs and the WBI
logging input. Keep all data, screenshots and logs private.

```sh
umask 077
export ALPHAPRISM_EMULATORS="$PWD"
mkdir -p artifacts/analysis
work=$(mktemp -d "$PWD/artifacts/analysis/ee-finder.XXXXXXXX")
D="$work/data"
LOGGER="$work/ulogio.bin"
LC_ALL=C.UTF-8 LANG=C.UTF-8 python -m tools.research.qemu_packaged_inputs "$UPDATER" "$D"
python - "$UPDATER" "$LOGGER" <<'PY'
from hashlib import sha256
from pathlib import Path
import struct, sys
from tools.research import wbi_logging_trace as wbi
if not __debug__:
    raise SystemExit("Use normal Python")
src = (Path(sys.argv[1])/"0700_part_image/dev/nflasha5").read_bytes()
assert sha256(src).hexdigest() == "19a702b030306a32f4287131da314e5c89d66163997f0f9a23b0967981b0001b"
mem = wbi.PackageMemory(src)
p, n, name = struct.unpack("<III", mem.read(wbi.STATE_PHYSICAL, 12))
assert n == 3772 and mem.read(wbi.cached_physical(name), 20) == b"/setting/ulogio.bin\0"
blob = mem.read(wbi.cached_physical(p), n)
assert sha256(blob).hexdigest() == "a7b1aa1919c3f3273baa1e4a9ece71c620e0d755b9d9c197e49be74c4a790a44"
with Path(sys.argv[2]).open("xb") as f:
    f.write(blob)
PY
```

Set `CASE` to `high`, `standard`, `timing`, `stamp`, `plain-high` or
`plain-standard`. Each token in the route gives keys followed by
settling time in host seconds. The first token pauses before any input.
`e` toggles eye contact, `m` presses MENU and `c` presses Center.
At step 11 the Standard control waits for the duration of a Down press
without sending it. The driver starts a fresh process for each experiment.
It changes only the host launcher options. The session has no guest shell,
GDB, network or camera connection. A new log gets a new identity. The
interval checker reports a mismatch if the route or frame model differs.
It never registers a new log as one of the historical inputs.

```sh
CASE=stamp
env -i PATH="$PATH" HOME="$HOME" LANG=C LC_ALL=C TMPDIR=/tmp D="$D" LOGGER="$LOGGER" \
  PYTHONDONTWRITEBYTECODE=1 A6400_QEMU_DIR="$A6400_QEMU_DIR" ALPHAPRISM_EMULATORS="$PWD" \
  CASE="$CASE" OUT="$work/$CASE" PKG_CONFIG_PATH="${PKG_CONFIG_PATH:-}" python -u - <<'PY'
import os, json, re, signal, struct, time
from pathlib import Path
from tools.research import qemu_wbi_media_flows as q, qemu_tcg_trace as tcg
from tools.research import _avcam_ee_trace as ee
from tools.research.inventory import digest

root, log, out, tree = [Path(os.environ[k]).resolve() for k in ("D", "LOGGER", "OUT", "A6400_QEMU_DIR")]
case = os.environ["CASE"]
kind, role = {"high": ("finder", "High"), "standard": ("finder", "Standard"),
              "timing": ("timing", "Applied timing"), "stamp": ("stamp", "Deadline"),
              "plain-high": (None, "High"), "plain-standard": (None, "Standard")}[case]
if not __debug__ or not all(re.fullmatch(r"[/A-Za-z0-9._+-]+", str(p)) for p in (out, tree, root, log)):
    raise ValueError("Use normal Python and simple absolute paths")

def timeout(*args):
    raise TimeoutError("580 s limit")

def inputs():
    assert not (root/"boot-manifest.json").exists()
    assert digest(root/"manifest.json") == "bd3f4e92010450e0c491a6f637e9750ebc886f97702186f53500dec6eaf9e148"
    for r in json.loads((root/"manifest.json").read_bytes())["outputs"]:
        p = root/r["path"]
        assert p.stat().st_size == r["bytes"] and digest(p) == r["sha256"]
    assert digest(log) == "a7b1aa1919c3f3273baa1e4a9ece71c620e0d755b9d9c197e49be74c4a790a44"

signal.signal(signal.SIGALRM, timeout)
signal.alarm(580)
inputs()
out.mkdir(mode=0o700, exist_ok=False)
trace = out/"tcg.jsonl"
extra = " -net none -global cxd90045-campig.iif1-model=on"
print("QEMU", digest(tree/"build/qemu-system-arm"))
if kind:
    ee.profile(kind)
    spec = json.loads(Path(ee.__file__).with_name(f"avcam_ee_{kind}_probes.json").read_bytes())
    plugin = tcg.build_plugin(out/"trace.so", tree)
    print("plugin", digest(plugin))
    extra += " -plugin " + tcg.format_plugin_arg(plugin, out_jsonl=trace, probes=spec["probes"],
        derefs=spec["derefs"], ring=0, max_events=240000 if kind == "stamp" else 175000)
original = q.build_wbi_env

def configure(**kw):
    env = original(**kw)
    env["QEMU_EXTRA"] += extra
    return env

q.build_wbi_env = configure
route = "0 m2 urd1 rrrrr1 d2 c2 d2 c4 e5 d2 c2 d4 c5 4 e6 e8 m2 u2 c2 d2 c6 e5 e5 c2 uu2 c7 e6 e6 7"
keys = dict(m="m", u="up", d="down", r="right", c="ret", e="e")
sd = out/"sd.img"
q.create_sdhc_fat32_image(sd, size_gib=4)
pin = digest(sd)
assert pin == "8f3436af3c8e8b61270096f4efe4129a27ced2d44f07b3f98fab0e01bab6d0b2"
with q.WbiQemuSession(out, sd, pin, log, data_dir=root, idt_cam=root/"idt_cam.bin") as session:
    assert digest(out/"qemu-run/Backup.bin") == "241c8521035bc9ff1edbe66cf3d42d81879a4bef8ff9e21cbfb84530a1446154"
    cmd = session.qmp.command
    time.sleep(33)
    for i, group in enumerate(route.split()):
        if i == 11 and role == "Standard":
            time.sleep(1.52)
            group = "4"
        for key in group[:-1]:
            for down, wait in ((True, 0.42), (False, 1.10)):
                cmd("input-send-event", events=[dict(type="key", data=dict(
                    key=dict(type="qcode", data=keys[key]), down=down))])
                time.sleep(wait)
        time.sleep(int(group[-1]))
        cmd("stop")
        try:
            assert not cmd("query-status")["running"]
            end = trace.stat().st_size if kind else 0
            def read(a, n):
                p = out/f"{i:02}-{a:x}.bin"
                cmd("pmemsave", val=a, size=n, filename=str(p))
                assert p.stat().st_size == n
                return p.read_bytes()
            if i == 0:
                cut = end
                assert struct.unpack("<3I", read(0x433060C, 12)) == (0x63E80F18, 43, 42)
            words = struct.unpack("<5I", read(0x4407CEC, 4)+read(0x4407CFC, 16))
            preset = [read(a, 1)[0] for a in (0x2F3B0C0, 0x2F396BE, 0x2F3A53A)]
            counts = [int.from_bytes(read(a, 4), "little") for a in (0x4351948, 0x4351954, 0x4351DD4)]
            gate = struct.unpack("<5I", read(0x4330678, 20))
            data = read(0x4350F04, 0x2700)
            fields = [struct.unpack_from("<I", data, j)[0] for j in
                      (0xAC,0xBC,0xC0,0xC4,0xC8,0xEB8,0xA64,0xB20,0xB50,0xB70,0x2670,0x2680)]
            ppm = digest(session.screendump(f"{i:02}")[0])
            assert not cmd("query-status")["running"] and (not kind or trace.stat().st_size == end)
            print(i, end, json.dumps([words, preset, counts, fields], separators=(",", ":")), gate, ppm, flush=True)
            if i == 1:
                assert ppm == "8aac5d0071886b40ef46fd84af42d5fc20639d181a897e7cc39b2e844bd9a5a0"
            if i == 13:
                assert words == (1, 1, int(role != "Standard"), 0, 1)
        finally:
            cmd("cont")
assert session.proc.returncode == 0
inputs()
if kind:
    assert 0 < trace.stat().st_size <= 128 << 20
    print(json.dumps(ee.inspect_intervals(trace.read_bytes(), kind, cut, role), sort_keys=True))
PY
```

</details>

## Independent rebuild and limits

I rebuilt the same upstream QEMU commit with the research repository's
overlay at `c9acb6dba70f9a00f52b0cf6ec4bd41a276883f4`. Its VPH source
differs from E8146, including an optional AIF busy timer, left at its
default zero. The rebuilt ARM system binary hashed to
`98a74194ebfdb928f302a7c32de08e9becb768c4758e97638780c8807258ed50`.
I rebuilt the packaged inputs too and matched the original manifest.

The first new deadline log
(`9ae40aeda9791d158b1013546ad7ffbcc328dc0984002fb4056fa9bd247d3c65`,
cut 2,728,613) **failed** an initial ordering check. For input stamps
598 and 771 the deadline task had already finished before MAIN began.
It ran on CPU 2 in this boot and CPU 0 in the reference run. The old
checker required it to start after F and on CPU 0. The corrected test
requires the complete calculation on one CPU between the tick and the
interval's delay consumer. It independently checks the number, object,
store, readback and consumer operands. The original failed log then
matched for 1,320 intervals. The separate High log
(`f8a93607f9246a580d49e2e0f47bf6a9207993325efea545fe84178694751e2f`,
cut 2,497,260) matched for 1,334 intervals with the same lag residuals
and twelve alternate pairs. All 29 checkpoints of both runs matched
the four lists in the High control.

I then repeated both menu paths from scratch using the corrected checker.
All 29 checkpoints matched their respective controls. The new deadline
log (`3fd228e0dd3464696ce2447f07b894f8e5201694cc1a7d0deafbdb7c447a98c8`,
cut 3,367,178) gave 1,473 complete intervals, twelve alternate pairs
and seven mode changes. The new Standard log
(`a4b8b127ea4e344a8fc7e18e57b55e0c93b1423214fb7a3ccea33f78b5a443f2`,
cut 3,264,218) gave 1,714 intervals, all 4/4/4. Across both builds the
eight traced boots cover 11,830 intervals and 11,822 adjacent pairs.
Every one of 18 exits from fast finder mode gave four alternate pairs.
There were 59 observations of 2/4/4 and 29 of 1/1/1. This is a count
of the sampled intervals, without weighting by host or guest time.

Across the four reference logs, all 5,985 consecutive frame stamp
differences were between 33,367 and 37,045. Changing the finder setting
does not halve this interval in these runs. The [board model](../../emulators/qemu-a6400/qemu-overlay/hw/misc/cxd90014_vph.c)
rearms the engine interrupt at 33,367 virtual microseconds and uses a
separate 60 Hz timer for the display. The first build's source SHA-256 was
`2f68961b44c14cb458d8ae3443b3ff6c2654794a6cdfb411f1fcae24b287e205`.
Both implementations have those timers. No physical panel, exposure
duration, thermal behavior or deployment claim follows. A useful next
comparison would pair the same settings with a different CS row and
identify which EC input the selector actually loads.
