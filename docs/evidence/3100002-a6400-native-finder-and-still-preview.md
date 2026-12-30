# E3100002 — Which still preview requests reach av-cam from the ILCE-6400 menu?

2026-12-26. Verified offline in QEMU with the ILCE-6400 2.00 packaged updater.
With eye contact held, changing **FINDER/MONITOR** from Auto to Monitor(Manual)
and back changed the still EE request (`0x40e1`) from MAX to AUTO and back.
**Finder Frame Rate** changed the separate high-speed request (`0x410d`).
**Display Quality** showed High and refused input on this boot.

This extends the [two local handoffs in E2600013](2600013-a6400-display-quality-and-still-ee.md)
and the [preset reads in E3100001](3100001-a6400-panel-backup-returns-and-set-save.md).
The guest drew the UI, chose the messages and delivered them to its own handlers.
The host sent QMP key events. It did not edit the preset, write guest memory
or registers, pass messages between CPUs, draw UI or patch code.

## What changed

The steps below are groups of key presses in the replay. The columns give
request byte 8 at each observed setter entry. A dash means no such entry in
that interval. A number can be a repeated value. These are command enums.

| Step | Firmware screen or input | Resolution `4033` | Still EE `40e1` | High speed `410d` | EVF `40ec` |
| --- | --- | ---: | ---: | ---: | ---: |
| 03–05 | Setup2 (2/7), Display Quality, Center, dismiss | – | – | – | – |
| 09–11 | Camera 2 (6/9), Finder Frame Rate, highlight High, MENU to cancel | – | – | 1 then 0 | – |
| 13 | Auto, eye contact on | 1 | 1 | – | 1 |
| 16 | Confirm Monitor(Manual) with contact still on | 1 | 0 | – | 0 |
| 17–18 | Contact off and on while Monitor(Manual) stays selected | – | – | – | – |
| 21 | Confirm Auto while contact remains on | 1 | 1 | – | 1 |
| 22 | Contact off in Auto | 1 | 0 | – | 0 |
| 25 | Confirm Viewfinder(Manual) without contact | 0 | 0 | – | – |
| 26 | Contact on in Viewfinder(Manual) | 1 | 1 | – | 1 |
| 29–31 | Highlight High in the finder, confirm, return to P | – | – | 1 | – |

Step 25 changed the resolution word from 1 to 0 while the still EE word
stayed 0. Head 0 was black. Step 26 restored the menu. This shows a resolution
change on the idle finder path. It does not show a selectable lower resolution
on a lit rear monitor. At step 04 the exact response was “This function is
currently disabled.” The row was already dimmed before any finder edits.

At 17–18 the [eye input](0651-qemu-a6400-stock-finder-monitor-rear-lcd.md)
reached the original calls for key `0x708b` at `0x6361b12a` and `0x6361b0c8`
with r2 = 0 then 1. The firmware left both words unchanged. When the menu
choice changed at 16 and 21, `0x40ec` changed alongside `0x40e1`. Their
downstream effects cannot be separated by these observations.

## What the observer checked

The [setting dispatchers](0766-oril-loader-command-record-and-time.md) have
two call sites. In the action intervals above the setters entered with Thumb
LR `0x63be0d4f` (call at `0x63be0d4c`). Boot and tab navigation also produced batches with
LR `0x63be0cb3` and repeated values. Counting handler hits alone would confuse
those with changes. Each entry supplied a nine-byte message at r0, with
little-endian halfwords 5 and command, a four-byte sequence and the value.
The same CPU reached the word store at entry +10 and the next instruction
at +14. The observer checked the same message pointer, r1 against byte 8,
r2 = `0x64407c40`, and the target word on both sides of the store.

| Command | Entry | Word | Meaning on this build |
| --- | --- | --- | --- |
| `0x4033` | `0x63bde580` | `0x64407cec` | Display resolution, STD 0 / HIGH 1 |
| `0x40e1` | `0x63bdc3f0` | `0x64407cfc` | Still EE mode, AUTO 0 / MAX 1 |
| `0x410d` | `0x63bdc3b4` | `0x64407d00` | High-speed still EE mode |
| `0x40eb` | `0x63bdc378` | `0x64407d04` | HDMI mode, remained 0 |
| `0x40ec` | `0x63bdc33c` | `0x64407d08` | EVF mode |

The setting words follow [E2036](2036-avcam-preview-frame-rate-setting-records.md)
and [E0772](0772-avcam-additional-direct-setting-contracts.md).
The firmware's enum names come from E2600013. In the `pc` run, 12 resolution,
12 still EE, 6 high-speed, 1 HDMI and 6 EVF entries each had matching pre-
and post-store observations. This includes boot. For example, the `0x40e1`
sequence words at 16 and 21 were `0x80000184` and `0x8000019a`.
The sequence numbers and interleaving with `0x40ec` varied on repetition.

Each paused sample also read the words at F + `0xa44`, `0xa50`, `0xed0`, where
F = r3 = `0x64350f04` at `0x63928d5c`. They were 4, 4, 4 at the checkpoints.
All 1,324 hits from just after step 00 through step 31 also read 4, 4, 4.
Boot differed. A separate exploratory run switching panels with High already
selected included transient 1, 1, 1 and 2, 4, 4. These observations establish no cadence,
sensor response, physical EVF or LCD behaviour, persistence, or result on
another build.

The same 50 presses without the plugin reproduced all 32 rows of the 11
sampled values and every PPM hash at steps 01–28. Images differed at 00,
29 and 30. Both 29 images showed High and both 30 images showed P.
SHA-256 of the 352 bytes (one byte per printed value, row order) was
`11e1c56987206612f2e723c5c85cfef857bb5b5dbdeaecf8f9c8f8caafcaa791`.
The 1,566-line `pc` trace SHA-256 was
`43a6002dac2030b868b05160dd13d05ea879472e35e0615e3b264e322b00dd21`.
Running the recipe below again with a fresh plugin build reproduced the
352 bytes and all 37 setter commands and values by step. This time there
were 1,414 post-boot F hits, all 4, 4, 4.

## Preset bytes observed in RAM

The [BK4 mapping](0031-backup-boot-parameters-and-ram-mapping.md) starts at
physical `0x02e80000`. The [preset reader](../../src/a6400/execution/backup_service.py)
resolves the UC2 offsets. The byte for `0x01070c8a` at PA `0x02f3b0c0` stayed
1 at the checkpoints, even with High displayed. The bytes for `0x01070795`
and `0x010708e0` at `0x02f396be` and `0x02f3a53a` followed the menu.
They were 0/2 at boot, 0/1 at step 13, 1/2 at step 16, 0/1 at step 21,
0/2 at step 22 and 1/1 at steps 25 and 26.

The shorter `mem` route opens FINDER/MONITOR directly. The kernel's
`__copy_to_user` byte load at `0x60257280` read the following pairs.
The physical address for each key K here is
`0x02f3e460 + 2 * (K - 0x01071473)`. The plugin also saw the
stores to the resolution and still EE words at `0x63bde58a` and `0x63bdc3fa`.

| `mem` step | Output | Resolution key and byte | Rate key and byte | `4033`, `40e1` |
| --- | --- | --- | --- | --- |
| 07 | Viewfinder(Manual), no contact | `0x0107147f` = 1 | `0x01071473` = 1 | 0, 0 |
| 08, 14 | Finder | `0x01071481` = 2 | `0x01071475` = 0 | 1, 1 |
| 11, 15 | Monitor | `0x01071483` = 2 | `0x01071477` = 1 | 1, 0 |

Contact was on from 08 until the toggle at 15. Confirming Monitor(Manual)
at 11 and Auto at 14 switched both pairs without another eye event.
The guest's own stores at `0x60256e90` changed its private RAM settings.
No load from the selector byte appeared in these five intervals. The boot
trace also includes reads from the other key family, so this distinction
applies to the transitions above.

The saved selector alone would predict the wrong resolution from the
E2600013 no-adapter table. In the execution log, `viewUnified2.so`
entered `+0x2bfe4c`, took `+0x2bfe60` into `+0x2bfbb0`, then reached
`+0x2bfbc6 → +0x2bfbce → +0x2bfbd2 → +0x2bfbd6`. The branch tests show
that `+0x2aafe0` returned 2 and `isCameraNotBatteryPowered` returned true.
The original store at `+0x2bfbd8` sets the local selector to 0, bypassing
the read at `+0x2bfcc4`. The three rows took `+0x2bfc32`, `+0x2bfc24`
and `+0x2bfc14` respectively. All reached the model calls at `+0x2bfc82`
(parameter `0x172`, action 30) and `+0x2bfcae` (`0x28e`, action 90).
These are firmware predicates in this boot environment.
The precise menu disable predicate and the physical power source are outside
the result.

The plugin marked the return from `do_mmap_pgoff` at `0x6019f5b4` in
`sys_mmap_pgoff`. Match the unique executable mapping with r7 = `0xb78c40`,
r8 = 5, followed by the writable segment at base + `0x8b4000`, length
`0x253000`, and the anonymous tail at +`0xb07000`, length `0x71c40`.
This matches the two `PT_LOAD` segments in the updater library. Subtract the returned r0
(`0x12e3f000` here) from the guest PCs in the QEMU `Trace` lines. Other
boots placed the library elsewhere. A fixed address missed these calls.
Use execution blocks for branch evidence and plugin probes for counts.
The `.end` files delimit the execution log in bytes. At 08 the log printed
the rate entry twice, but there was one entry probe, one matched store
and one post-store probe. The `mem` run's SHA-256 values were
`da500db08e6b16c278f1a26ec0af593599ae90dfe6508e28bdf1b7140e870683`
for `trace.jsonl` and
`2557a2d8e96e082c49b4629db7a412a88eb11b6a7ebc9f3592c972cf4ccbd101`
for `tb.log`.

The memory watch matched all 21 setter stores in that run, including boot.
It also recorded 1,365 four-byte reads per watched word, all from the
[ARM copy loop](0765-oril-header-loader-roles.md). The load at `0x63ab80d0`
read `0x64407cfc` and the load at `0x63ab80c8` read the other four words.
The next boundary is the consumer of the copy. Read counts cannot establish
a frame rate.

## Inputs and replay

From research revision `4a8136f1b` use the [E8149](8149-dfeout-stock-mode-trace-recipe.md)
packaged ILCE-6400 inputs and WBI logger, and the [E8143](8143-dfeout-mode-timing-and-preview-callers.md) QEMU 11.1.3 build.
The prepared build's 35 overlay files matched revision `bf336e2d5`.
The runs used macOS arm64 and Python 3.15.2.

| Input | SHA-256 |
| --- | --- |
| QEMU system ARM | `0d749026d3f13fc131bb69837eb2df2f488a403e19bf13df558bfba02c66d441` |
| av-cam.bin | `90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e` |
| viewUnified2.so | `1e2867b6bff2d4fd4d3b93bacf8c7da0b9a86f266b4ba1763230e33badb6e7f2` |
| nflasha3-Image | `12eeec829407595e28265f7d0db3b88c56f63a9f0fdd725c9c53c66a49643707` |
| emmc.img | `62425b59ef1ed9f6590e277f827d9da24a6ff33be07bd637122b164141f72dd7` |
| v7 tcg_trace.c | `3798d07451d23dd295f162db94b97f211373290871a92cfaadb2e79543f2cc51` |
| Built plugin | `e9cddff7f9f5b407a5d4d1b463ff1aea7156681dbc10abe5d822d36132dc4075` |
| New sparse SDHC | `8f3436af3c8e8b61270096f4efe4129a27ced2d44f07b3f98fab0e01bab6d0b2` |

The macOS plugin embeds its output name. Building with the original relative
path `artifacts/analysis/dec26-lcd/sys/trace.dylib` reproduced the recorded
digest. Use the fresh path below to keep existing builds intact.

Set `A6400_QEMU_DIR` to the prepared tree, `D` to its packaged data directory
and `LOGGER` to the matching extracted logger. Use absolute paths without
commas or spaces. Each run gets a new qcow2 overlay and leaves the card
uninserted. The [WBI driver](../../tools/research/qemu_wbi_media_flows.py)
supplies powered sub-micro frames, bars, no lens, HDMI unplugged and
`-icount shift=0,sleep=on`. The English P screen at sequencer step 42 and
all menu screens come from VPH head 0. No camera, USB connection, network,
guest shell, debugger or force option was used.

Set `MODE` in the command below to `pc` for the table, `plain` without the plugin, or
`mem` for the shorter route with memory and execution logging. Each token
gives keys then an extra settle time in host seconds. A bare digit adds
an idle sample. Each line prints step, token, trace byte count, five words
in table order, three preset bytes, the F triple and the head-0 PPM digest.
Check the actual PPM files. In exploration a 260 ms press missed Center
and a 1.35 s Down repeated. A first run with both logs enabled reached
Camera 1 page 2 after pressing Up before the menu appeared. I ended that
run before confirmation. The timed replay below waits for activity and
checks the initial menu image in that slower configuration.

<details>
<summary>Run the QMP replay and collect private traces</summary>

```sh
(
umask 077
mkdir -p artifacts/analysis &&
work=$(mktemp -d "$PWD/artifacts/analysis/panel.XXXXXXXX") &&
python -m tools.research.qemu_tcg_trace build --out "$work/trace.so" &&
env -i PATH="$PATH" HOME="$HOME" TMPDIR=/tmp LC_ALL=C PYTHONDONTWRITEBYTECODE=1 \
    A6400_QEMU_DIR="$A6400_QEMU_DIR" D="$D" LOGGER="$LOGGER" PLUGIN="$work/trace.so" \
    MODE=pc OUT="$work/run" python -u - <<'PY'
import os, json, signal, struct, time
from pathlib import Path
from tools.research import qemu_wbi_media_flows as q, qemu_tcg_trace as tcg
from tools.research.inventory import digest

root, out, mode = Path(os.environ["D"]), Path(os.environ["OUT"]), os.environ["MODE"]
if mode not in ("pc","plain","mem") or not out.is_absolute():
    raise ValueError("use pc, plain or mem and a fresh absolute OUT")
out.mkdir(mode=0o700, parents=True, exist_ok=False)
sd, log = out/"sd.img", out/"trace.jsonl"
def verify():
    file = root/"manifest.json"
    if digest(file) != "bd3f4e92010450e0c491a6f637e9750ebc886f97702186f53500dec6eaf9e148":
        raise ValueError("packaged manifest")
    for item in json.loads(file.read_text())["outputs"]:
        p = root/item["path"]
        if (p.stat().st_size, digest(p)) != (item["bytes"], item["sha256"]):
            raise ValueError(p)
    if digest(Path(os.environ["LOGGER"])) != "a7b1aa1919c3f3273baa1e4a9ece71c620e0d755b9d9c197e49be74c4a790a44":
        raise ValueError("logger")
verify()
q.create_sdhc_fat32_image(sd, size_gib=4)
pc = dict(F=0x63928d5c, off=0x6361b12a, on=0x6361b0c8, cmp=0x6361b0a8)
reads = [f"F:r3+{o}:4" for o in ("0xa44", "0xa50", "0xed0")]
for tag, va, field in zip("QRHDV", (0x63bde580,0x63bdc3f0,0x63bdc3b4,0x63bdc378,0x63bdc33c),
                          (0xac,0xbc,0xc0,0xc4,0xc8)):
    pc[tag] = va
    reads.append(f"{tag}:r0+0:9")
    for phase, delta in (("pre",10), ("post",14)):
        pc[tag+phase] = va+delta
        reads.append(f"{tag}{phase}:r2+{field:#x}:4")
ranges = ["0x02f3e460:0x02f3e490","0x02f3b0c0:0x02f3b0c1","0x02f396be:0x02f396bf",
          "0x02f3a53a:0x02f3a53b","0x04407cec:0x04407cf0","0x04407cfc:0x04407d0c"]
if mode == "mem":
    pc["mapped"] = 0x6019f5b4
build = q.build_wbi_env
def profile(**kw):
    env = build(**kw)
    env["QEMU_EXTRA"] += " -net none -global cxd90045-campig.iif1-model=on"
    if mode != "plain":
        env["QEMU_EXTRA"] += " -plugin " + tcg.format_plugin_arg(
            Path(os.environ["PLUGIN"]), out_jsonl=log, ring=0, max_events=60000,
            probes=[f"{k}:{v:#x}" for k,v in pc.items()], derefs=reads,
            mem_ranges=ranges if mode == "mem" else [])
    if mode == "mem":
        env["QEMU_EXTRA"] += (f" -D {out}/tb.log -d exec,nochain -dfilter 0x11000000..0x16ffffff,"
                             "0x63bde580+1,0x63bdc3f0+1,0x63bdc33c+1,0x63bdc3b4+1,0x6361b0be+1,0x6361b120+1")
    return env
q.build_wbi_env = profile
keys = dict(m="m",u="up",d="down",l="left",r="right",c="ret",e="e")
path = ("m2 urrrrd1 rdd1 c2 c1 uuullld1 rrrrr1 dd1 c2 d2 m2 u1 e4 c1 dd1 c4 "
        "e4 e4 c1 uu1 c4 e4 c1 d1 c4 e5 d1 c2 d5 c5 4")
if mode == "mem":
    path = "m9 urd3 rrrrr3 d2 c4 d3 c9 e9 c4 d3 c9 c4 uu3 c9 e9"
def limit(*args):
    raise TimeoutError("run limit")
signal.signal(signal.SIGALRM, limit)
signal.alarm(640)
try:
    with q.WbiQemuSession(out, sd, digest(sd), Path(os.environ["LOGGER"]), data_dir=root) as s:
        if digest(out/"qemu-run"/"Backup.bin") != "241c8521035bc9ff1edbe66cf3d42d81879a4bef8ff9e21cbfb84530a1446154":
            raise ValueError("UC2")
        cmd = s.qmp.command
        def read(pa, size):
            dest = out/f"{i:02}-{pa:x}.bin"
            cmd("pmemsave", val=pa, size=size, filename=str(dest))
            b = dest.read_bytes()
            if len(b) != size:
                raise ValueError(dest)
            return b
        if mode == "mem":
            for _ in range(150):
                time.sleep(2)
                if log.read_bytes().count(b'"id":"F"') >= 110:
                    break
            else:
                raise TimeoutError("no F baseline")
        else:
            time.sleep(31)
        for i, group in enumerate(["0", *path.split()]):
            if mode == "mem" and i:
                mark = log.stat().st_size
            for k in group[:-1]:
                for down in (True,False):
                    key = dict(type="qcode", data=keys[k])
                    cmd("input-send-event", events=[dict(type="key",data=dict(key=key,down=down))])
                    hold, rest = (0.65, 2.8) if mode=="mem" and k!="e" else (0.42, 1.10)
                    time.sleep(hold if down else rest)
            if mode == "mem" and i:
                with log.open("rb") as trace:
                    trace.seek(mark)
                    count = 0
                    for _ in range(45):
                        count += trace.read().count(b'"id":"F"')
                        if count >= 30:
                            break
                        time.sleep(1)
                    else:
                        raise TimeoutError("too few F hits")
            time.sleep(int(group[-1]))
            cmd("stop")
            try:
                if cmd("query-status")["running"]:
                    raise ValueError("pause")
                if i == 0 and struct.unpack("<3I", read(0x433060c,12)) != (0x63e80f18,43,42):
                    raise ValueError("startup step")
                row = struct.unpack("<5I", read(0x4407cec,4) + read(0x4407cfc,16))
                bk = [read(a,1)[0] for a in (0x2f3b0c0,0x2f396be,0x2f3a53a)]
                f = [int.from_bytes(read(a,4),"little") for a in (0x4351948,0x4351954,0x4351dd4)]
                ppm, _ = s.screendump(f"{i:02}")
                print(i, group, log.stat().st_size if log.exists() else 0, *row, *bk, *f, digest(ppm))
                if mode == "mem":
                    if i == 1 and digest(ppm) != "8aac5d0071886b40ef46fd84af42d5fc20639d181a897e7cc39b2e844bd9a5a0":
                        raise RuntimeError("wrong start screen")
                    end = (out/"tb.log").stat().st_size
                    (out/f"{i:02}.end").write_text(str(end))
                    if end > 2**31:
                        raise RuntimeError("execution log limit")
            finally:
                cmd("cont")
    if s.proc.returncode or (mode!="plain" and not 0 < len(log.read_bytes().splitlines()) < 60000):
        raise RuntimeError("exit or trace limit")
finally:
    signal.alarm(0)
    verify()
PY
)
```

</details>
