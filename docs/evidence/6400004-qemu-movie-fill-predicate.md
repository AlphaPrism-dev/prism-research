# E6400004 — One QEMU color check changes the ILCE-6400 return from Movie

2026-12-26. Offline full-system QEMU, ILCE-6400 2.00, 2019 update
(8.2.5.7). Stock WBI, modeled bars and movie codec.

**Restoring the old color check alone reproduced the missing thumbnail
and the late 2,2,2 counts on the newer build.** With the current model
the firmware received the callback, wrote the thumbnail and reacquired
the preview resource with handle 4. Both variants wrote an MP4 and XML.
The split also occurred without instruction observers.

[E6400003](6400003-qemu-ec-grid-return.md) compared two different
executables. Their display, input and codec models differed. Here both
executables came from the same build directory and link command.
The experiment changes the acceptance of a fill in the emulator.
The firmware supplies the color, handles completion or timeout, and
chooses the subsequent resource and file operations.

## What changed

I used the newer F4 build as the source of all link inputs. For each
variant I compiled a private copy of `hw/misc/cxd90014_sa.c` and
relinked `qemu-system-arm` independently. The **current** copy matches
the source byte for byte. The **equal** copy adds just
`color != 0x00800080 ||` to the rejection condition in `sa_jpeg_fill`,
immediately after `height > 2160 ||`. Removing that fragment recovers
the current file exactly. The parent of
`f8ab077e9f236b440bc332fc03c32e40db16dbd7` contains the historical
line. The [ILCE-7RM4A change](0825-ilce-7rm4a-movie-live-view-and-thumbnail-fill.md)
also modified the CCNR model. Both arms here retain the newer CCNR
and all other models.

I also preprocessed each copy with the compile flags preceding `-MD`,
`-E -P` and the same filename mapping as below. The outputs were
788,813 and 788,836 bytes. Removing the 23 additional bytes, including
the leading space, left identical preprocessed text.

In this model, a ready SA accepts a source-A DGI request and schedules
`sa_done`. For operation `0x1300`, `sa_exec_dgi_op` dispatches to
`sa_jpeg_fill`. Its descriptor checks include geometry, alignment, extent,
reserved words and RAM access. On success it fills each row with the
descriptor color and writes the report. On rejection `sa_done` clears
the pending request and send bit, omits the completion factor and
logs the unsupported operation if `unimp` is enabled. No callback,
status, file or count was supplied by the experiment.

## Observations

Run labels below are local to this record. The
[manifest](manifests/6400004-qemu-movie-fill.csv) binds each run to
its executable, receipt, observer and log hashes, paused frames and
byte cuts, available native report and separately read card contents.
All digests in this record use SHA-256.

| Run in order | Arm | Frames at after / settled / late | Counts at each | Thumbnail | Native reader |
| --- | --- | --- | --- | --- | --- |
| N1 | Current | 532 / 753 | 4,4,4 | Yes | v4 pass |
| N2 | Equal | 571 / 782 | 2,2,2 | No | v4 pass |
| T1 | Equal | 548 / 754 / 978 | 2,2,2 | No | Diagnostic |
| T2 | Current | 520 / 740 / 985 | 4,4,4 | Yes | Diagnostic |
| G1 | Equal | 578 / 783 | 2,2,2 | No | v5 pass |
| G2 | Current | 534 / 744 | 4,4,4 | Yes | v5 rejected, incomplete final loop |
| T3 | Current + log | 534 / 741 / 975 | 4,4,4 | Yes | Diagnostic |
| T4 | Equal + log | 530 / 718 / 931 | 2,2,2 | No | Diagnostic |
| G3 | Current | 526 / 736 | 4,4,4 | Yes | v5 pass, fresh repeat |

The four matched pairs were N1/N2, T1/T2, G1/G2 and T3/T4.
G2's RAM and card are independently readable. Its trace failed
verification after the final pause. I kept it and ran the current
arm once more as G3. All nine boots reached step 42. The first
booted sample varied, including 2,2,2 in T4. Comparisons start at
the two preview samples after virtual card insertion and repair.

- **N** used the stock driver with no plugin. **T** used the two
  [E6400003 fill observers](6400003-qemu-ec-grid-return.md#reproducing-the-auxiliary-diagnostics)
  and an extra pause 20 wall seconds after `settled`.
  **G** used the separate [grid profile](../../tools/native/ilce6400-ec-trace/grid.tsv).
  G and N have seven pauses. No native verdict applies to the T diagnostics.
- The two preview pauses had resource `0x37`, handle 2 and drive `0x1e`.
  After the first Movie input both `recA` and `recB` had `0x39`,
  handle 3, drive `0x17` and counts 2,2,2. The second input followed
  `recB`. At `after` and `settled`, 10 and 28 wall seconds after that
  input, **current** had `0x37`, handle 4, drive `0x1e` and 4,4,4.
  **Equal** retained the Movie resource and 2,2,2. The extra T pauses
  preserved these respective states.
- The count addresses are `0x64351948`, `0x64351954` and `0x64351dd4`.
  Check the two handle/drive pairs at `0x641e395c` and `0x641e3a7c`
  (offsets 0 and 8). The inactive pair is `0xffffff,0xaf`.
  The four original halfwords at `0x643f09c0`, `0x643f09c8`,
  `0x643f0a40` and `0x643f0a48` read `13e8 13e8 13e8 14e8` in the
  preview state and `14e8` throughout in the Movie state.

### The first request precedes the second button press

| T run | Arm | Fill / recA / recB frame | Callback frames | First wait returns | Fill result | Joined hits |
| --- | --- | --- | --- | --- | --- | ---: |
| T1 | Equal | 401 / 408 / 431 | None observed | −50 in 692 | `0x24` | 2,945 |
| T2 | Current | 408 / 414 / 437 | 408, 410, 410 | 0 in 408 | 0 | 3,219 |
| T3 | Current + log | 413 / 428 / 450 | 413, 415, 415 | 0 in 413 | 0 | 3,168 |
| T4 | Equal + log | 378 / 395 / 417 | None observed | −50 in 669 | `0x24` | 2,807 |

In both equal runs 291 VD_Pre intervals separated the request
and the timeout. The `after` pause already showed 2,2,2 **before**
the error return. The `settled` and `late` pauses show that state
**after** the return. In T2 and T3 the first successful callback
preceded `recA`, yet the counts stayed at 2,2,2 through `recB`.
A successful fill did not itself switch the counts immediately.

At `0x639f4370` the original Thumb store writes r3 = `0x10801080`
to `[r0 + 0x68]`. The four source bytes at `0x6403f03c` are
`10 10 80 80`. Two consecutive 192-byte reads at `0x639fc9e8`
cover the entire descriptor at VA `0x75ef8180`. The 24-byte request
at `0x639fc9f6` has the Thumb callback `0x639fc81d` at +4, byte
`0x13` at +18 and descriptor PA `0x15ef8180` at +20. The first
descriptor and request match across the T series and the rechecked F3
and F4 observations from E6400003.

| Bytes | SHA-256 |
| --- | --- |
| First descriptor | `e23d0ffd12a36befd1ec3956245e47159752a009604e2527890475a6ea9c5530` |
| First submission | `9f23d8288e0d88f9fed9f2b3e92354668cede2b73dfd44998d176fa9dd113b7f` |

Only ten descriptor words are nonzero. Width, height and pitch at
`+0x18/+0x1c/+0x20` are 1,280, 720 and 1,920. Destination (`+0x44`),
first base (`+0x118`) and extent base (`+0x124`) all read `0x1e800000`.
Report (`+0x5c`) is `0x15ef8580`. The single extent (`+0x110` = 1)
has `+0x120` = `0x003fc001`. The last row ends at relative offset
2,763,520 exclusive, within the 4,177,920-byte extent. The tenth word
is the color. It fails the restored equality requirement.

Filter the **second** stream by translated `va`, since the primary EC
stream also has probes named `submit` and `callback` at other addresses.
Use the last `vdpre` r0 as the frame label. The first fill is bracketed
by the `previewB` and `recA` cuts. Its wait at `0x639fc9fe` uses mask
`0x40`. The inner call at `0x639f87d0` has lr `0x639fca03`. Match
stack pointers on each call and return pair, allowing CPU migration.

- **Current.** The callback entry `0x639fc81c` occurs between the inner
  call and its return at `0x639f87d4`. The latter, `0x639fca02` and
  `0x63d67918` all have r0 = 0. Two more 160 × 15 fills also get
  callbacks and return zero. Separate waits with mask 4 share the
  inner site and must be excluded from the fill count.
- **Equal.** There is no hit at the callback site through the end of
  either log. The first wait returns `0xffffffce` (−50). The original
  comparison at `0x639f8820` tests exactly −50. It loads `0x24` at
  `0x639f8828`. The log call at `0x639f884e` has r1 = `0x63f58e18`
  (`jpegErr`) and r2 = r3 = `0x24`. Both outer return sites have
  r0 = `0x24`. At `0x636a2302` and `0x636a236e`, r0 points at
  `0x63ec67c4` (`SDF_INTRA_ERR_TIMEOUT`) and r1 is `0x400`.
  These are traced firmware arguments. The ordinary serial log alone
  does not establish that sequence.

### Independent SA1 log in the reversed pair

T3 and T4 repeat the T1/T2 comparison in reverse acquisition order,
with `-d unimp` on both. Both model logs show the same six SA1 accesses
starting with the only write of `0x15ef8180` to `+0x114`. The next write
puts `0x01001300` at `+0x110`. The guest reads 0 and writes 1 at
`+0x00c` (send), then reads 0 and writes `0xff` at `+0x108` (mask).

- In T3 the address write starts at byte 4,075,638. The next two
  reads after the mask write return 0 at `+0x100` and **1 at `+0x104`**
  (factor A). The guest reads the factor again and writes 1 there.
  No unsupported DGI operation appears. Two `0x1400` JPEG
  encodes report success, the first from `0x1e800000` at height 720
  and pitch 1,920.
- In T4 the address write starts at byte 3,785,674. At byte 3,785,896
  the model reports exactly one **unsupported DGI operation `0x1300`
  at `0x15ef8180`**. This was the final SA1 line. Neither the factor
  read of 1 nor a successful `0x1400` encode appears.

The offsets are zero-based. The first Movie call, including its
10-second settle, brackets bytes `[3471191,4508222)` in T3 and
`[3225228,4300874)` in T4. This places the rejection inside the
first input window independently of the guest instruction probes.
The firmware timeout came later, after the second input.

### Cross-check against the exposure grid

The unchanged [v5 verifier](../../tools/native/ilce6400-ec-trace/README.md)
accepted G1 and G3. With the equality check G1 has 48 ordinary loops
and 63,360 calls. The last observed mode and selector are 1 and 10.
G3 has 108 loops and 142,488 calls. The mode cleared at frame 490
with selector 10, publishing 117. Frame 491 used that coefficient
for all 1,248 calls of the 48 × 26 loop (argument 234, output prefix
2,014). The selector was zero at frame 492 and the counts were 4,4,4.
T2 and T3 show the alternate grid exit in frames 477 and 513.
Their fill profile omits the per-cell probes, so those two runs
cannot verify the entire loop.

## Cards and scope

Read the closed sparse files after QEMU exits. At MBR LBA 8,192
check the FAT32 boot sector, both FAT copies, root cluster 2 and
32 KiB clusters. Follow live short-name entries, reject loops and
out-of-range clusters and stop each file at its directory length.
I also read the named files independently with mtools 4.0.50.
The two methods gave identical bytes.

All nine cards contain `PRIVATE/M4ROOT/CLIP/C0001.MP4` and
`C0001M01.XML` (1,424 bytes, `NonRealTimeMeta`). The five top-level
boxes consume the file exactly. In order they are `ftyp` 28, `uuid`
148, `mdat` 4,194,128, `moov` 2,169 and `meta` 1,504 bytes. T2
and G3 have a smaller `moov` of 2,033 bytes. Their `avc1` and `rtmd`
sample counts are 60 each, versus 90 in the other seven files. The
`stsz` counts for those tracks and `twos` agree with ffprobe 9.0.2
on seekable copies. Every MP4 digest differs. Both sample counts
occur in the current arm. These runs do not establish a fixed effect
on clip length.

All nine `PRIVATE/M4ROOT/THMBNL` directories exist. Each of the four
equal directories is empty. The five current ones each have one
`C0001T01.JPG`, 73,628 bytes. There are three file hashes. Compared
with N1, T3 and G3 each differ at 12 offsets inside Exif APP1. Bytes
from offset 8,192 to EOF match throughout. Decoding the five files
with Pillow 13.0.0 (libjpeg-turbo 3.2.0) gives identical 1280 × 720
RGB rasters, SHA-256
`c96f3b2bfbbb8f37785ab5ab4bd2347a78c65ebdef5ab17cdbe888265d7e66b5`.

For an independent check use `OUT` from a closed run. Require a
regular emulator file, and write extracted files only under a new
private directory. A missing thumbnail must be established by the
directory listing, not a failed extraction.

```sh
set -eu
test -f "$OUT/sd.img"
test ! -L "$OUT/sd.img"
export LC_ALL=C.UTF-8
card="$OUT/sd.img@@4194304"
dir=$(mktemp -d "$A/media.XXXXXX")
mdir -b -i "$card" ::/PRIVATE/M4ROOT/THMBNL > "$dir/list"
mcopy -i "$card" ::/PRIVATE/M4ROOT/CLIP/C0001.MP4 "$dir/clip.mp4"
mcopy -i "$card" ::/PRIVATE/M4ROOT/CLIP/C0001M01.XML "$dir/clip.xml"
ffprobe -v error -f mov -show_entries stream=codec_type,codec_tag_string,nb_frames \
  -of json -protocol_whitelist file -i "$dir/clip.mp4"
if test -s "$dir/list"; then
  mcopy -i "$card" ::/PRIVATE/M4ROOT/THMBNL/C0001T01.JPG "$dir/thumb.jpg"
  shasum -a 256 "$dir/thumb.jpg"
  python - "$dir/thumb.jpg" <<'PY'
import hashlib, sys
from PIL import Image
with Image.open(sys.argv[1]) as im:
    im.load()
    print(im.mode, im.size, hashlib.sha256(im.tobytes()).hexdigest())
PY
fi
shasum -a 256 "$dir"/clip.* "$OUT/sd.img"
```

The card digests were measured after shutdown. The driver pins the
blank file before insertion. It does not attest later writes. An MP4
sample table describes the container. I did not verify movie playback,
video or audio fidelity, an end-to-end recording, correct thumbnail
colors, physical display timing or behavior on a camera.

The single source change is sufficient to reproduce this split on
this build and input sequence. It applies to every DGI fill handled by
this function. The comparison cannot isolate a particular pixel write,
callback or later control as the sole mediator. It identifies a
divergence in this request. Earlier boot differences remain possible.
Whether removing the check alone would restore the older build is
untested, as is the duration of the retained state beyond the last
pause.

## Inputs and setup

Run from the research root at
`c54493186c4e3eac8cb9a48d071a71ad78953ccb`. Use the
[EC setup](../../tools/native/ilce6400-ec-trace/README.md) with an
existing [E6400001](6400001-qemu-packaged-fat-locale.md) extraction
`FW` and verified packaged directory `DATA` (set A). The
[input pins](../../tools/native/ilce6400-ec-trace/inputs.json)
cover all eight boot files, WBI, recovered 3,772-byte logging input,
initial card, launcher, rear controls and observer. Original ORIL
`av-cam.bin` is 16,674,456 bytes at `0x635c6000`, SHA-256
`90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e`.
Each run used a fresh process, eMMC overlay and generated sparse 4 GiB
file. No physical media, network, guest commands, forced input states,
debugger or guest patches.

### One-object relink

`Q` is the existing E6400003 F4 source directory with a complete
`build/` and the dependencies it was configured against. This recipe
uses that local macOS arm64 graph. It does not reconstruct the graph
from a QEMU version string. The base checkout is QEMU 11.1.3
(`005c61c0ef6f6ae615283440b4bb7be51b2c6ddd` plus local board sources,
`v11.1.3-dirty`). The SA file matches the overlay at
`c9acb6dba70f9a00f52b0cf6ec4bd41a276883f4`. The existing configuration
used `--target-list=arm-softmmu --enable-plugins --disable-werror
--disable-docs --disable-sdl --disable-cocoa` and its build Python.
The host had Apple Clang 21.0.0 (clang-2100.4.1.1), Ninja 1.13.2,
GLib 2.90.2, Python 3.15.2 and Rust 1.100.0. Supply the original compiler
and Ninja on `PATH` and GLib through `PKG_CONFIG_PATH`.

| File | SHA-256 |
| --- | --- |
| Source, current | `52db89d0e986f8584d866fbd497938041bfcea09ea5ae380485973e33e79f1cc` |
| Source, equal | `a5714a8af09eaa3599b876f382954e7ce0275c2e8540323b045fdcb9fd4533bf` |
| SA object, current and original | `63373c5afa158f938e35294688c56d922261dd56b0abb07458726bff588ed45d` |
| SA object, equal | `4177c5440512b96851e26ffa6e4d0022c2c9e75bd0c4e3ab4a32f5a78112ba38` |
| Original F4 system executable | `98a74194ebfdb928f302a7c32de08e9becb768c4758e97638780c8807258ed50` |
| Current relink | `8bd1af6fc9680ee29174dc62a8009e16e008471a30d83bb0347e4512dfda39f2` |
| Equal relink | `3c49909e9c4a3c3ec71fa5cdc464eaf50a8da76281889c832ba2e30bf0f739b1` |
| Shared `qemu-img` | `d5c337de898e00c7757080647f5c1e2be217b69247c5fef6a6a3ab9560b232ad` |
| Shared `qemu-io` | `2a9d03b438a5b026f395e2cf8f9d953f660ff902bf1e31e37d84d4eeaa449b07` |

I used the same staging pathname and argument vectors twice, moving
the finished directory aside between builds. All 368 non-source
compiler dependencies matched. The other 1,162 objects, three archives,
nine explicitly named dynamic libraries and the export list gave the
same ordered digest before and after each link:
`1ca38c3dcff07f9ebd220292c09388ad339fc08db72ca4ce4cb705e6e672296d`.
This digest excludes system libraries named by switch. The two
`otool -L` dependency lists agreed. The symbol export, compiler and
link inputs were read in place. Ninja only printed commands.

The current object is byte-identical to the original. The relinked
current executable differs as a file, but all 17 Mach-O section layouts
match F4. The contiguous file-backed section range `[23072,26650736)`
including padding matches exactly, SHA-256
`9f9b09da178571fc9aab52e184f062d7592ca43a5172aabf0afa16f9ab78665e`.
The code section changes from 8,463,804 to 8,463,668 bytes in equal.
The one-change claim concerns C source. Optimization and relocation
can change many host instructions.

Repeating the recipe under a longer private pathname reproduced both
objects and all 17 sections of each corresponding executable. Both
files grew by 16 bytes outside that region. An initial bounded
`cmp` command reported EOF on the shorter file. The check below
compares just the stated byte ranges. Whole-file hashes identify the
executables actually run.

Use a fresh private directory. The following commands replay just
the compile, link and standard macOS finalization steps.

```sh
set -eu
umask 077
export A="$PWD/artifacts/analysis/jpeg-color-causality"
export FW DATA Q PYTHONDONTWRITEBYTECODE=1
test ! -e "$A"
mkdir -p "$A/tmp"
export TMPDIR="$A/tmp" CLANG_MODULE_CACHE_PATH="$A/tmp/clang-cache"
python - <<'PY'
import hashlib, os, shlex, shutil, subprocess
from pathlib import Path
assert __debug__
a, q = (Path(os.environ[k]).resolve() for k in ("A", "Q"))
b, w = q/"build", a/"pair/stage"
assert a.is_relative_to(Path("artifacts").resolve()) and not (a/"pair").exists()
def digest(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()
n = "qemu-system-arm"
src = "../hw/misc/cxd90014_sa.c"
obj = "libsystem_arm.a.p/hw_misc_cxd90014_sa.c.o"
assert digest(b/src) == "52db89d0e986f8584d866fbd497938041bfcea09ea5ae380485973e33e79f1cc"
base = (b/src).read_bytes()
old = b"        !height || height > 2160 ||\n"
new = old[:-1] + b" color != 0x00800080 ||\n"
assert base.count(old) == 1
rows = subprocess.check_output(["ninja", "-t", "commands", n], cwd=b, text=True).splitlines()
cc, ld, icon = map(shlex.split, [r for r in rows if r.endswith(" -c "+src)] + rows[-2:])
assert cc[0] == "cc" and ld[:3] == ["clang", "-o", n+"-unsigned"] and ld.count(obj) == 1
assert icon == [str(q/"scripts/entitlement.sh"), n, n+"-unsigned", "../pc-bios/qemu.rsrc"]
files = [v for v in ld[3:] if v.endswith((".o", ".a", ".dylib")) and v != obj]
files += [v.split(",")[-1] for v in ld if "exported_symbols_list" in v]
def inputs():
    return hashlib.sha256("".join(digest(b/v)+"\n" for v in files).encode()).hexdigest()
pin = inputs()
print(len(files), pin)
for flag, suffix in (("-o", ""), ("-MQ", ""), ("-MF", ".d")):
    i = cc.index(flag)+1
    assert cc[i] == obj+suffix
    cc[i] = str(w/("sa.o"+suffix))
cc[-1] = str(w/"cxd90014_sa.c")
cc.append("-ffile-prefix-map="+str(w)+"=../hw/misc")
ld[2] = str(w/"build"/(n+"-unsigned"))
ld[ld.index(obj)] = str(w/"sa.o")
icon[1:3] = [str(w/"build"/n), ld[2]]
for arm, source in (("current", base), ("equal", base.replace(old, new))):
    (w/"build").mkdir(parents=True)
    (w/"include/plugins").mkdir(parents=True)
    (w/"cxd90014_sa.c").write_bytes(source)
    for f in ("build/qemu-img", "build/qemu-io", "include/plugins/qemu-plugin.h"):
        shutil.copy2(q/f, w/f)
    for cmd in (cc, ld, icon):
        subprocess.run(cmd, cwd=b, check=True)
    assert (digest(w/"sa.o") == digest(b/obj)) == (arm == "current")
    assert inputs() == pin and digest(w/"build"/n) == digest(Path(ld[2]))
    data = (w/"build"/n).read_bytes()[23072:26650736]
    if arm == "current":
        assert data == (b/n).read_bytes()[23072:26650736]
    print(arm, "section range", hashlib.sha256(data).hexdigest())
    print(arm, digest(w/"sa.o"), digest(w/"build"/n))
    Path(ld[2]).unlink()
    w.rename(w.parent/arm)
PY
diff -u "$A/pair/current/cxd90014_sa.c" "$A/pair/equal/cxd90014_sa.c" || test "$?" -eq 1
```

### Acquisition

Use the [E6400002 waits and controls](6400002-qemu-ec-frame-order.md#inputs-and-setup).
The two Movie inputs have the same fixed host delays in each arm.
`-icount shift=0,sleep=on`, `-net none`, no lens, IIF1, bars and
`movie-codec-hle=on` are common. The following block copies the pinned
[E6400003 auxiliary diagnostic](6400003-qemu-ec-grid-return.md#reproducing-the-auxiliary-diagnostics)
into the private directory. The second copy also requests the model
log for T3/T4 and records byte offsets around both Movie calls.
It checks a 192 MiB host log bound every half second.

```sh
python - <<'PY'
from pathlib import Path
import hashlib, os
a = Path(os.environ["A"])
doc = Path("docs/evidence/6400003-qemu-ec-grid-return.md").read_text()
fill = doc.split("python - <<'PY'\n")[1].split("\nPY\n")[0] + "\n"
assert hashlib.sha256(fill.encode()).hexdigest() == "73df7e49ae5bb8eb4dc858ee6f0a47d07e464b39ed426b15db9a876bbb7ba052"
logged = fill.replace("signal.alarm(540)", "signal.alarm(540)\nt0 = time.monotonic()")
logged = logged.replace("class Diagnostic(ec.Session):", '''host = out/"host.log"
keys = []
def limit(*_):
    if time.monotonic()-t0>=538 or (host.exists() and host.stat().st_size>192<<20):
        signal.setitimer(signal.ITIMER_REAL, 0)
        raise TimeoutError("time or host log budget")
class Diagnostic(ec.Session):
    def press(self, key, settle_s=2.0):
        before = host.stat().st_size
        super().press(key, settle_s)
        keys.append([key, before, host.stat().st_size])''')
logged = logged.replace('" -plugin " + args', '" -plugin " + args + " -d unimp -D " + str(host)')
logged = logged.replace("    s.grid = True", """    signal.signal(signal.SIGALRM, limit)
    signal.setitimer(signal.ITIMER_REAL, 0.5, 0.5)
    s.grid = True""")
logged = logged.replace("if s.proc.returncode:", """    signal.setitimer(signal.ITIMER_REAL, 0)
if s.proc.returncode:""")
logged = logged.replace("ec.boot_inputs(data)", '''with (out/"host.json").open("x") as f:
    json.dump(dict(keys=keys,sha256=ec.digest(host),size=host.stat().st_size),f,indent=2)
ec.boot_inputs(data)''')
for name, text in (("fill.py", fill), ("logged.py", logged)):
    with (a/name).open("x") as f:
        f.write(text)
PY
```

An initial launch attempt failed before sampling with `AF_UNIX path too long`.
That attempt has no result. I used the following private adapter so
the same temporary directory is addressed relative to the repository
root. It keeps both Unix sockets inside the private output tree.

```sh
export ALPHAPRISM_EMULATORS="$PWD"
export A6400_SOCKET_DIR=artifacts/analysis/jpeg-color-causality/tmp
export CARGO_TARGET_DIR="$A/cargo"
cargo build --offline --locked --release -j 1 --manifest-path tools/native/ilce6400-ec-trace/Cargo.toml
reader="$CARGO_TARGET_DIR/release/ilce6400-ec-trace"
cat > "$A/shortpath.py" <<'PY'
"""Express the framework's own unique socket path relative to the repo working directory."""
from pathlib import Path
import runpy,sys
from tools.research import qemu_runtime, qemu_wbi_media_flows
def short_path(prefix):
    full=qemu_runtime.socket_dir(prefix)
    path=full.relative_to(Path.cwd())
    assert path.resolve()==full.resolve() and path.parts[0]=='artifacts' and len(str(path/'qmp.sock')) < 104
    return path
qemu_wbi_media_flows.socket_dir=short_path
if sys.argv[1:]==['diagnostic']:
    exec(compile(sys.stdin.read(), '<E6400003>', 'exec'))
else:
    runpy.run_module('tools.research.qemu_ec_capture',run_name='__main__')
PY
collect_movie_fill() {
    label=$1
    arm="$A/pair/$2"
    out="$A/$label"
    module=artifacts.analysis.jpeg-color-causality.shortpath
    case "$label" in
      N*) python -m "$module" "$FW" "$out" --qemu-dir "$arm" --data-dir "$DATA"
          "$reader" "$out" > "$out.report.json" ;;
      T*) PROFILE=fill Q="$arm" OUT="$out" python -m "$module" diagnostic < "$A/$3.py" ;;
      G*) python -m "$module" "$FW" "$out" --qemu-dir "$arm" --data-dir "$DATA" --trace-grid
          rc=0
          "$reader" --grid "$out" > "$out.report.json" 2> "$out.report.err" || rc=$?
          echo "$rc" > "$out.report.rc" ;;
    esac
}
collect_movie_fill N1 current
collect_movie_fill N2 equal
collect_movie_fill T1 equal fill
collect_movie_fill T2 current fill
collect_movie_fill G1 equal
collect_movie_fill G2 current
collect_movie_fill T3 current logged
collect_movie_fill T4 equal logged
collect_movie_fill G3 current
```

### Independent checks and negatives

To inspect the T series, the following prints the paused counts and
the diagnostic events at the relevant instruction addresses. For
events with RAM reads it also prints the digest of the joined bytes.
Use the first mask-0x40 wait for the comparison. The extra waits
return with r2 = 4.

```sh
python - <<'PY'
from pathlib import Path
import hashlib, json, os
sites = {"0x639fc9e8", "0x639fc9f6", "0x639fc81c", "0x639f87d4",
         "0x639f884e", "0x639fca02", "0x63d67918", "0x636a2302"}
for name in ("T1", "T2", "T3", "T4"):
    p = Path(os.environ["A"])/name
    c = json.loads((p/"diagnostic.json").read_bytes())
    raw = (p/"grid.jsonl").read_bytes()
    assert c["schema"] == "ECFILL02" and hashlib.sha256(raw).hexdigest() == c["grid_trace"]
    print(name, [(s["frame"], s["counts"]) for s in c["samples"]])
    for line in raw.splitlines():
        e = json.loads(line)
        r = e["regs"]
        if e["va"] == "0x63927134":
            frame = int(r["r0"], 16)
        if e["va"] in sites:
            buf = b"".join(bytes.fromhex(d["hex"]) for d in e.get("deref", []))
            print(frame, e["id"], e["hit"], r["r0"], r["r1"], r["r2"],
                  hashlib.sha256(buf).hexdigest() if buf else "-")
PY
for run in T3 T4; do
  grep -nE '0x15ef8180|unsupported DGI|jpeg_encode ok op=0x1400' "$A/$run/host.log"
done
```

Verify hashes of each executable, probe list, plugin, trace and sample
against the receipt and relevant input profile. The host command
lines match within each pair after substituting the build and run
directories, unique temporary submicro filenames and socket directories.
All 14 observer binaries share the same Mach-O code section digest,
`0f3f9acd35c93a99999c3bb29d22b2474a6124e59833a7980fe7c3a2c38664f8`.
For each of 67 pauses compare the original executable slice
`[0x1000,0x810000)` against the 24 MiB ORIL sample, then read the
fields above from the same paused bytes. Check the boot sequencer
at step 42, virtual mount marker and post-insertion repair screen
threshold of at least 200,000 nonblack pixels.

For both T streams require complete newline-terminated events below
the 220,000-hit limit, correct `va` and per-site hit number, CPU,
17 register fields, and the specified address and width for every
read. Join `vdpre`, `shutter`, `tag`, `plane` and `grid` in order by
site, CPU, all registers, hit number and overlapping bytes. At each
pair of byte cuts require complete lines and an equal number of
joined events. Compare the latest `shutter` readback to RAM without
moving an event across a cut. Recheck the Thumb instructions in the
packaged image at base `0x635c6000` with Capstone 5.0.7.

- The four T runs joined 12,139 hits at shared sites. Every T pause
  had matching counts and frame at the last selection. The E6400003
  F3 and F4 receipts and media also matched the earlier manifest,
  and their two observers again joined 2,992 and 3,342 hits.
- In memory only, after acquisition, I independently changed one
  parsed observation at a time. The T2 checks rejected a changed
  source color, descriptor color, submission callback or PA, missing
  or reordered callback, nonzero wait result, shifted stack and a cut
  before the inner call. T1 rejected a changed −50, error argument,
  timeout string pointer or outer return and an extra callback.
  No adverse fixture was passed to QEMU.
- The unmodified native reader rejected N1 with `--grid` and G1
  without it. G2 failed even with the correct option. The last pause
  was frame 744 at byte cuts 18,004,901 and 57,669,800. The primary
  trace continued for 31 events through `plane` hit 108 in frame 745.
  The second continued for 1,102 events. After `vdpre`, `tag` and
  `plane` came 1,099 of 1,320 `cell` hits, with r4 from 1 to 1,099,
  r10 = 1,320 and r0 = 226. Neither stream has a corresponding grid
  exit. The [grid reader](../../tools/native/ilce6400-ec-trace/src/grid.rs)
  consumes cells on the primary exit. The first leftover cell causes
  `extra trace events` at end of input. The original files remain
  rejected. The separate G3 run used the same profile from startup.
- A first card parser read only 32-bit box lengths and failed on the
  extended `mdat` size. With length 1, read the 64-bit length at +8
  and account for a 16-byte header. Probing a nonseekable stream also
  produced a partial-file warning when the reader sought backwards.
  The checks above use seekable copies.

Run repository checks in a fresh shell with the default resolver and
the system temporary directory. The private acquisition socket adapter
does not apply to the test suite. An initial suite with a long
worktree-local `TMPDIR` had 5 failures and 27 errors in socket-related
fixtures. Restoring the standard macOS temporary directory passed all
146 tests in the affected modules. The full rerun with
`PRISM_DOC_TESTS=1 python -m unittest discover -s tests -q` ran 6,928
tests with 1,123 skips and no failures or errors.
