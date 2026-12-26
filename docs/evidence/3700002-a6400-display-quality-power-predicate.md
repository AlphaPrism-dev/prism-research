# E3700002 — Why Display Quality is dimmed at High on the ILCE-6400 in QEMU

2026-12-26. Verified offline on the packaged ILCE-6400 2.00 updater.
[The Setup2 row in E3100002](3100002-a6400-native-finder-and-still-preview.md)
is gray because the power model reports **battery supply unused**.
The firmware classified the powered profile's slot A input as ACV.
The row checks whether information request 5 on `@M007` succeeds and
returns a type-1 parameter `0x110` whose 32-bit value equals **3**.
The same test makes the value getter return High (index 0) without reading
the saved selector `0x01070c8a`. Its byte remained 1 in the sampled guest RAM.

Switching from the rear monitor to the finder changed the preview requests.
It left the row gray and Center produced the same warning on both outputs.
This identifies the UI decision for this boot profile. There was no physical
camera test, change of Display Quality, persistence test or timing measurement.

V, C and O denote ELF virtual offsets in `viewUnified2.so`,
`CautionConfig.so` and `libObj.so`, respectively. K denotes a byte
offset in the ARM `.text` of `upm.ko` (file offset `0x34`).
Thumb addresses omit the low bit except in the replay code.

## QEMU observations

The firmware drew every screen. I used QMP key events for the menu
and the eye sensor. The eight values per row are the five av-cam words in
[E3100002 order](3100002-a6400-native-finder-and-still-preview.md)
(`4033,40e1,410d,40eb,40ec`) and the three sampled preset bytes
(`01070c8a,01070795,010708e0`). They were read while paused.
The keys `m u r d c e` are MENU, Up, Right, Down, Center and the
eye-contact toggle. Each letter is a press and release.

| Step | Keys | Head 0 | Words | Bytes |
| --- | --- | --- | --- | --- |
| 00 | — | P | 1 0 0 0 0 | 1 0 2 |
| 01 | `m` | Menu | 1 0 0 0 0 | 1 0 2 |
| 02 | `urrrrd` | Setup1 | 1 0 0 0 0 | 1 0 2 |
| 03 | `rdd` | Display Quality, High, gray | 1 0 0 0 0 | 1 0 2 |
| 04 | `c` | Disabled warning | 1 0 0 0 0 | 1 0 2 |
| 05 | `c` | High, gray | 1 0 0 0 0 | 1 0 2 |
| 06 | `e` | High, gray | 1 1 0 0 1 | 1 0 1 |
| 07 | `c` | Disabled warning | 1 1 0 0 1 | 1 0 1 |
| 08 | `c` | High, gray | 1 1 0 0 1 | 1 0 1 |
| 09 | `e` | High, gray | 1 0 0 0 0 | 1 0 2 |

The plugin-free control (`plain4`), UI block log (`menu2`), power
probes (`power3`) and complete slot-to-notification probes (`slot9`)
agree on all 80 values and the raw PPM files for 01–09. The idle
image at 00 varied. SHA-256 of the 80 values as one byte each in
step order was `93382092e6d01dfcf2605323a65b0d62376996f60c1b6a3b82199c6ab6d8cf80`.
The row and warning PPM hashes match the earlier E3100002 control.
The row (03, 05, 06, 08 and 09) hashed to
`e605b5bd313e0670d23bf8dfc3ae756f0f18a1d2498922ae409570c061b403c6`.
The warning (04 and 07) hashed to
`381d1ebec9a72b83db107b7ef1ef90ded96d1490e4c710edc9ef74ad70a76a16`.

- In `menu2` the block log for step 03 recorded three entries into V+`0x492aec`
  and six into V+`0x492b00`. All nine paths reached `0x492ae4`.
  Each value path reached `0x492b20`. None reached `0x492b24` or
  the setter at `0x492eb4`. The selector watch recorded reads at
  boot and none during 01–09. At 06 the same two methods took
  the same paths. Block entries can repeat, so their counts alone
  do not establish the number of calls.
- In a single boot (`observe11`) the power probes and block log covered
  the path from slot A through Center. The power notification took
  O+`0x671db2`. Step 03 logged one gray test and two value reads
  on CPU 0. Between entry and return, **all three** went from
  V+`0x454a70` through the controller's model dispatch at O+`0x3f2a10`,
  case 5 at O+`0x6716a6` and the success conversion at O+`0x8495b4`,
  back to V+`0x454a8c`, through O+`0x841ea4` (`ParamList::get`), then
  V+`0x454aa0 → 0x492ae4`. The two value reads reached
  V+`0x492b20`. The cached-state check and warning followed at 04.
  Images 01–05 matched `plain4`. The difference in repeat counts
  relative to `menu2` does not affect the branch result.
- In `slot9` all 522 hits at `0x63a64bc8` read the same two input
  bytes and all 522 reached `0x63a64c1c`. Neither `0x63a64c10` nor
  `0x63a63044` fired. Each of seven notifications at K+`0xc7a0`
  had type 1, USB supply 0 and battery supply 3, including the first
  one before the jack status was initialized. The boot-only
  `upstream8` run also logged the individual stores to `0x64438b6b`,
  `0x6455a131` and `0x6455a134` across 126 row updates.

### Runs that did not reach the target

The first controller block log (`menu1`) reached the power notification
and model reads. It hit the 125 s startup observation limit after 43
frame probes, before any menu input. Its evidence is limited to boot.
With logging enabled, `supply5` was still on Setup1
at step 03 and `source7` had the tab selected at step 02. An initial
combined trace (`joined10`) exceeded a per-key wait during step 02.
All three ended before Center.

With the documented `SUBMICRO_SYNTHETIC=1` alternative, the guest printed a
kernel BUG at `env_heat_check.c:769` both with probes and without any
plugin or execution logging. The sequencer sample was zero after 31 s
in each run. I sent no keys and did not pursue that error. This gives
no alternate battery-powered menu observation.

## The row, the displayed value and Center

For PLT calls I decoded the ARM add/add/load sequence to its GOT relocation,
including the optional Thumb veneer as in [E0858](0858-libobj-o2b-movie-encoder-and-o1a-defroot-contracts.md).

1. **Identity.** The [V1C import](../viewunified2-map/shards/V1C_menus_fn_settings.json)
   `cmnViewSettingNodeRootLCDQuality` resolves to C+`0xc59628`.
   C+`0x939c00` constructs its six properties from C+`0xa70470`.
   Triple `(0x0e, 1, 0xe6)` supplies the process ID. C+`0x93d9fc` binds
   those properties and the two children at C+`0xb7d480`. Their relocations
   name High then Standard. Their property lists at C+`0x9af6d8` and
   C+`0x9a0e5c` give values 0 and 1 for both `0x0f` and `0x10`.
2. **Dispatch.** V+`0x2078c8` asks the node for integer property `0x0e`.
   V+`0x439088` indexes `0x7af2c4` by process ID. Only entry `0xe6` of
   `0..0x242` maps to `0x77`. The table at V+`0x437ab8` maps it to
   `0x438458 → 0x430b94`. Its constructor at `0x492ab4` installs the
   vtable address point `0x90f680`. RTTI at `0x90f668` names
   `CmnViewProcessDataElementCustomLCDQuality`.
3. **Gray test.** V+`0x20790c` invokes the manager at `0x4391d4`,
   which calls slot `+0x38` at `0x4391e2`. The override at `0x492aec`
   calls `0x492ad8 → 0x454a70`. That last helper makes the model request
   at `0x454a88`, calls `ParamList::get(0x110, 1)` through `0x158214` and
   reads the word at parameter +`0x10` through `0x15820c`. The subtraction
   and carry sequence at `0x454aa0` tests equality with 3. A failed
   request or missing parameter yields false. On true, `0x492ae4` sets
   a local word to 3 and returns 1. This helper duplicates the test in
   `isCameraNotBatteryPowered` at V+`0x322cf4`. The menu calls its own copy.
   The feature byte and output selection in the panel path of E3100002
   are absent from this test.
4. **Value.** Slot `+0x14` at V+`0x492b00` checks the same local word.
   The observed `0x492b18 → 0x492b1a → 0x492b20 → 0x492b3c` path
   subtracts 3 from that word and stores index 0. Otherwise `0x492b24`
   starts the backup path. After the call at `0x492b30`, the getter copies
   the byte to the result if it is 0 or 1. Other bytes leave it untouched.
5. **Remembered row state.** With the gray test true, V+`0x207912`
   checks whether the value is invalid. The node receives
   `setItemGrayout(true, false)` through slot `+0xc8` at `0x20792a`.
   The first row update took C+`0x7c7190 → 0x7c7192 → 0x7c7198 →
   0x7c7180` in `setItemGrayout` at C+`0x7c715c`. This stores 3
   (gray, unselected) at node +`0x24`. The selection path at
   C+`0x7c70b8` stores 4 (gray, selected). Redraws at steps 06 and
   09 followed C+`0x7c717c → 0x7c7186 → 0x7c718c → 0x7c7180`,
   retaining 4. These UI states are separate from the supply enum.
6. **Center.** V+`0x20c93a` uses slot `+0xa0`,
   C+`0x7c6f8c` (`isItemGrayout`), which accepts node states 3–6.
   The trace takes V+`0x20c942 → 0x20c944` and the additional widget
   check through `0x2088f0` is false. Condition `0x1d` therefore reaches
   `0x20e452` and selects action `0x31`. The jump at `0x213814` enters
   `0x20c51a`. The manager at `0x439204` calls the inherited
   `getCaution` at `0x4479a2`. Initialization at `0x44792c` looked up
   `[0x8d78a8 + 4 * 0xe6] = 0xaf6a38`, whose first word is `0x0a45`.
   The nonnegative path at `0x4479b0` supplies that code to
   `ViewBase::setCautionTrigger` at `0x20c61e`. Both Center intervals
   reached this path without another call to the custom gray test
   or value getter. Head 0 showed “This function is currently disabled.”

## What supplied the 3

### Controller

V+`0x2f1212 → 0x339b18 → 0x339910` takes the direct model request
at `0x339b06` on this screen. O+`0x3f2a10` is
`viewManagerIf::getModelInfo`. On the model path, O+`0x8448f4 →
0x849590 → 0x8411ba` calls slot `+0x2c`. The `ModelPower` address
point at O+`0x134e160` maps it to `0x3fdcf8`. At `0x3fdd28`
the ordinary request uses slot `+0x48`, O+`0x670ef4`. The model must
be ready (byte +`0xb0`), with a destination list. Case 5 of the halfword
table at `0x670f58` selects `0x6716a6`. It loads model word +`0x90`
at `0x6716ac`, builds a number at `0x345604` and adds it to the list
as `0x110` through `0x6716ba → 0x67163e → 0x67128a`. The controller
returns 0 on this path. The view manager converts that to true at
`0x8495b4`. The diagnostic reader at `0x67072c` names this parameter
`PARAMID_BATTERY_SUPPLY_STATE`. Request 0 exposes **power type**
at +`0x88` as `0x100` and **jack status** at +`0x8c` as `0x101`.

O+`0x35cfec` registers `changePowerStatusCb` at `0x35d33c` for queue
`0x00924126`. It copies a 32-byte status block through `0x350ab8`.
At `0x35d3ba..0x35d3d0` it uses `0x16040001` as both event ID and
parameter key for ModelPower. The event check at `0x6719f0` selects
action 4 at `0x671a2a`. The dispatch at `0x672af0` sends it through
`0x672b36` to `0x671cc4`. The table at `0x671d96` maps the word at
status +`0x14` to model +`0x90` unchanged for 0–4. Out-of-range
values take the diagnostic path and store zero. The logged path
`0x671d8e → 0x671d96 → 0x671db2 → 0x671dac` specifically selects 3.

### Power manager

The original diagnostic switches at K+`0xc634` and `0xc6c8` supply the
enum names. These are the guest's classifications.

| Field in the 32-byte notification | Meaning | Observed after initialization |
| --- | --- | --- |
| `+4` | Power type, 1 ACV or 2 battery | 1 (`PS_TYPE_ACV`) |
| `+8` | Jack status | 1 (`PS_AC_CONNECT_OK`) |
| `+0x10` | USB supply status | 0 (`PS_USB_POWER_SUPPLY_NONE`) |
| `+0x14` | Battery supply state | 3 (`PS_BATT_SUPPLY_UNUSED`) |

Entry 24 in the table of 36-byte records at `upm.ko` `.data+0x3a4`
specifies queue `0x00280261` and size 5. The callback receives selector
`0x18`. With bit 0 of byte 3 set, K+`0xc7e4..0xc814` converts byte 4
into three arguments for `k_upm_update_power_status`. On this run
the byte was 4 and the arguments were `(1, 1, 0)`. At K+`0xc36c`
these become three requests to `0x00924126` with IDs `0x00920131`,
`0x00920132` and `0x00920134`, respectively.

K+`0xc76c` passes the power type and USB supply status to K+`0xc004`.
The latter returns 0 for power type −1. It also reads key `0x0092005c`
on the other path. The classification at `0xc03c..0xc058` uses the
saved input registers and does not consume the returned backup data.
Type 1 selects 3 regardless of USB status. For type 2, USB status
−1 or 0 selects 1 (`ALONE`) and 1 or 2 selects 2
(`WITH_USB`). The diagnostic also names state 4 (`UNCLEAR`).
K+`0xc788` stores the result and `0xc7a0` passes the 32-byte block to
`upm_notify_wrapper_async` for `0x00924126`. The jack field and the
battery supply state are distinct. The UI tests the latter.

### Where the emulated ACV input comes from

The relevant bytes are in **slot A**. The first 128 bytes of the packaged
and powered sub-micro files are identical (SHA-256
`ff9b9056afe2c8667daaac93e243cc97e2e04e5e497489a77572ee6030d6e5f6`).
Only slot B differs. I used the powered input unchanged.

The following addresses are guest PCs in `av-cam.bin`. The
[decoder](../avcam-map/dag-functions-7.jsonl),
[row builder](../avcam-map/linked-decompiled-functions-4.jsonl) and
[sender](../avcam-map/linked-decompiled-functions-3.jsonl) were located in
the existing maps. The observations below are from new runs.

1. At `0x6374d9b6` the source pointer was `0x634433a4`, corresponding to
   the [slot A RX location](0527-qemu-a6400-real-submicro-frames-power-on-holds.md).
   The 256-byte copy goes to queue `0x002804b6` via `0x6374d9be`.
   The copy at `0x63a6ab18` puts it at `0x64497562`.
   `0x63a6aaac` and `0x63a68dfa` copy it through the stack to the decoder input.
   The first sampled transfer had three zero bytes at offsets 0, `0x3b`
   and `0x62`. The transfer leading to the first power notification had
   `0x20`, `0x60` and `0x18` at each stage.
2. The call at `0x63a68f48` entered `0x63a64b7c` with the format selector
   equal to 1 after masking at `0x63a64b88`. It copies the low nibble
   of input +`0x62` to bits 0–3 of `0x64438b6b`. At `0x63a64c0c`,
   `(input[0x3b] & 0x30) == 0x20` takes `0x63a64c1c`, setting bits
   4–5 to the value 1. The alternative test at `0x63a64c10` would also
   select 1 if bit 4 of input +`0x62` were set. That bit was set, but the
   first comparison had already succeeded and the second test did not run.
   The first store at `0x63a64c2e` produced `0x18`.
   `0x63a62cd8` then set bit 7, yielding `0x98`.
3. At `0x63a6303a` that byte's mask `0x30` gives `0x10`. The branch at
   `0x63a63042` goes directly to `0x63a6304a`, skipping the low-bit test.
   `0x63a6304c` stored 0 at `0x6455a134` and `0x63a63066` stored 1 at
   `0x6455a131`. The `0x128`-byte copy at `0x63a69e04` took bytes
   `+0x29..+0x2c` from `0x6455a108` to the same offsets in `0x6455a230`.
   The sender read `01 98 00 00` there.
4. `0x63a64d78..0x63a64da8` packs byte 3 bit 0 from `+0x29` bit 0,
   and byte 4 bits 0, 1, 2 from `+0x2c` bit 0, `+0x2b` bit 0 and
   `+0x2a` bit 7. The call at `0x63a64dda` entered `0x63a64a74`
   with r0 = `0x01000000`, r1 = 4. At `0x63a64ac0` the guest sent
   `02 00 00 01 04` to `0x00280261` and returned 0 at `0x63a64ac4`.
   K+`0xc7ac` and K+`0xc7e4` read the same five bytes. The sender ran once
   in the recorded interval despite repeated row reads.

## Constructed predicate checks

These are separate Unicorn 2.1.4 executions of original ARM and Thumb
instructions. They do not represent additional QEMU inputs. I supplied
registers and scratch data at the listed boundaries. Each block runs to
an exact exit PC in at most 32 instructions. The power classification
starts after the backup call and stops before logging. The getter stops
at the backup path or after storing High. No external call is answered,
no branch is redirected and no firmware, backup or guest state is edited.

For the five model states 0–4 the gray results were `[0, 0, 0, 1, 0]`.
A second sweep used all 256 byte-4 patterns after the valid-report test
and four USB status enum values (−1, 0, 1, 2). All 1,024 cases matched
the decoded classification. I checked the node result for each initial
state 1–4, covering unselected and selected rows. For example, power
type 2 with status 0 produces state 1, and with status 2 produces state 2.
In both cases the getter reached the backup path. An actual enabled
menu and selection on battery power remain unobserved.

<details>
<summary>Replay the predicate blocks on an existing, verified extraction</summary>

Use Python 3.15.2 with Unicorn 2.1.4 and set `DEV` to the updater's
`firmware.tar_unpacked/0700_part_image/dev` directory. I ran this on two
independent extractions. The script checks the four input hashes before
execution. Code pages are guest RX. The only writable page is scratch.
The Thumb start PCs below include the low bit.

```sh
python - "$DEV" <<'PY'
from hashlib import sha256
from pathlib import Path
from struct import pack
import sys
import unicorn as u
from unicorn import arm_const as a

if not __debug__:
    raise SystemExit("Run without -O")
dev = Path(sys.argv[1])
cpu = u.Uc(u.UC_ARCH_ARM, u.UC_MODE_ARM)
cpu.ctl_set_cpu_model(a.UC_CPU_ARM_CORTEX_A9)
def load(name, digest, *pages, offset=0):
    data = (dev / 'nflasha15_unpacked' / name).read_bytes()
    assert sha256(data).hexdigest() == digest
    for page in pages:
        cpu.mem_map(page, 4096, u.UC_PROT_READ | u.UC_PROT_EXEC)
        cpu.mem_write(page, data[page+offset:page+offset+4096])

load('kmod/upm.ko', 'b0f93d87c25fe399b14e727d79d91cc427d1162adc2e64bb5b0ff79f274e660c', 0xc000, offset=0x34)
load('lib/libObj.so', '60ffd2b0f31f4bc139a7c13a4f62c25cdeb6a531ad5ef35df48471e6e36e88b1', 0x671000)
load('lib/viewUnified2.so', '1e2867b6bff2d4fd4d3b93bacf8c7da0b9a86f266b4ba1763230e33badb6e7f2', 0x454000, 0x492000)
load('lib/CautionConfig.so', 'bfd1bd7bad0ab3478b894da5dbb51c15464b1bedc4201240ccb61cd743150ef7', 0x7c6000, 0x7c7000)
p, model, node, ret = 0x800000, 0x800100, 0x800200, 0x800f00
cpu.mem_map(p, 4096, u.UC_PROT_READ | u.UC_PROT_WRITE)
def run(start, end, **args):
    for name, value in args.items():
        cpu.reg_write(getattr(a, 'UC_ARM_REG_' + name.upper()), value & 0xffffffff)
    cpu.emu_start(start, end, timeout=100000, count=32)
    assert cpu.reg_read(a.UC_ARM_REG_PC) == end
    return tuple(cpu.reg_read(a.UC_ARM_REG_R0 + i) for i in range(8))

def check(state):
    cpu.mem_write(p+0x14, pack('<I', state))
    cpu.mem_write(model+0x90, pack('<I', 99))
    run(0x671d8f, 0x671dea, r4=model, r5=p)
    observed = run(0x6716ad, 0x6716b2, r4=model)[1]
    assert observed == state
    gray = run(0x454aa1, 0x454aae, r0=observed)[4]
    assert gray == int(state == 3)
    cpu.mem_write(p, pack('<I', 2))
    result = run(0x492ae3, 0x492aea, r0=gray, r4=p)[0]
    assert result == gray and cpu.mem_read(p, 4) == pack('<I', 3 if gray else 2)
    cpu.mem_write(model, pack('<I', 99))
    run(0x492b19, 0x492b3e if gray else 0x492b24, r0=result, r7=p, r4=model)
    assert cpu.mem_read(model, 4) == pack('<I', 0 if gray else 99)
    for seed in (1, 2, 3, 4):
        cpu.mem_write(node+0x24, pack('<I', seed))
        run(0x7c715d, ret, r0=node, r1=gray, r2=0, sp=p+0xe00, lr=ret|1)
        expected = (1 if seed % 2 else 2) + 2 * gray
        assert cpu.mem_read(node+0x24, 4) == pack('<I', expected)
        assert run(0x7c6f8d, ret, r0=node, r1=0, sp=p+0xe00, lr=ret|1)[0] == gray
    return gray

print([check(state) for state in range(5)])
for flags in range(256):
    cpu.mem_write(p+4, bytes([flags]))
    power, jack, batt = run(0xc7e4, 0xc814, r4=p)[:3]
    assert (power, jack, batt) == (1+(flags&1), 1+((flags>>1)&1), 1-((flags>>2)&1))
    for aux in (-1, 0, 1, 2):
        state = run(0xc03c, 0xc058, r4=power, r5=aux)[5]
        assert state == (3 if power == 1 else 1+int(aux > 0))
        assert check(state) == int(flags % 2 == 0)
print('1024 power cases passed')
PY
```

</details>

## QEMU inputs and replay

I used research revision `5f04d8474eabe5c489d1488aace481181083817a`
and [E3100002's WBI setup and QMP driver](3100002-a6400-native-finder-and-still-preview.md#inputs-and-replay).
Its QEMU 11.1.3, av-cam, kernel, plugin, WBI logger and sparse
SDHC digests apply here. I checked the manifest
`bd3f4e92010450e0c491a6f637e9750ebc886f97702186f53500dec6eaf9e148`
and every listed output by length and SHA-256 before and after each run.
The 214,664,192 bytes at `emmc.img` offset `0x2e000000` matched the
updater's `nflasha15` (SHA-256
`0e9b19144b021d8b1b1908554a7ac9cdc6f8b9599eeeb1d53118b8832a296e56`).
I also compared the ext2 contents for V, C, O and K (inodes 14273, 14199,
14169 and 10084) to both extractions. All matched the four digests above.
The powered frame file SHA-256 is
`7dfdd07a5b9292ec20187c934663f39bc470718372d33a4d9e2a7872fbc664c2`.
The packaged file used only for the slot comparison is
`ef44b519be116c9827e3d4498646e4efcafa89a90dbe7c9d787450930ecffbc9`.
Each fresh overlay started with UC2 backup
`241c8521035bc9ff1edbe66cf3d42d81879a4bef8ff9e21cbfb84530a1446154`.
All runs used a clean explicit environment, `-net none`, the uninserted
virtual card, no lens and HDMI disconnected. There was no guest shell,
debugger, real media, hardware connection, forced input result or UI overlay.

### Reproduce the checkpoints

Use a fresh private output directory per boot. For the uninstrumented
control, replace the E3100002 path with
`m2 urrrrd1 rdd1 c2 c1 e4 c1 c1 e4` and take step 00 after 31 seconds
plus one second to settle. Use 0.42 s down and 1.10 s released.
Stop before Center unless the firmware image matches the expected
Display Quality row. Check the warning before dismissing it. On a
long host path I used short relative Unix socket paths under each
private directory. I checked the same input identities for every run.

For the UI trace use the E3100002 `mem` driver with the same keys,
0.65 s down and 2.8 s released (0.42 and 1.10 for the eye toggle).
Wait for 115 hits at `0x63928d5c` before step 00, then at least 30
new hits and three seconds to settle per group. Use only these
changes to the observer.

- Keep the `mapped` and `F` probes. Keep the three entry probes for
  `4033`, `40e1` and `40ec`, reading nine bytes through r0. Watch
  `0x02f3b0c0:0x02f3b0c1` and use `-d exec,nochain -dfilter
  0x11000000..0x16ffffff`. Bound the trace to 16,000 events and 640 seconds.
  Record the log offsets at each pause. Require intact lines and
  verify module identity on every run.
- For O, V and C, the `sys_mmap_pgoff` return at `0x6019f5b4` has
  r8 = 5 and r7 = `0x142afe0`, `0xb78c40` and `0xc5b720`,
  respectively. Verify the following writable mapping and BSS tail
  against the ELF program headers. In `menu2` the three bases were
  `0x05d0c000`, `0x119c3000` and `0x1253c000`. Subtract the correct
  base from the guest PC between slashes on each QEMU Trace line.
  The UI filter covers V and C here. The boot-only `menu1` also
  included `0x05f00000..0x066fffff`. With O at `0x05c36000` and
  V at `0x12a65000`, it showed the controller notification, then
  O+`0x3fdd28 → 0x670ef4 → 0x6716a6` inside the panel power reader
  V+`0x322cf4`. This separate boot trace also recorded
  O+`0x35d33c`, which is outside the combined filter below.

For the supply observations, use the E3100002 plugin-only driver and
the same short path as the control. Retain the `mapped`, `F` and three
entry probes above, with no memory watch or execution log. Use `ring=0`,
at most 60,000 events and a 640 s limit. The `slot9` run allowed two extra seconds
after Right in step 03 to check the page. These are the probes needed
to follow the values. Offsets in brackets denote read-only dereferences.

| Site | Register or range to check |
| --- | --- |
| `0x6011216c` (`module_finalize` in the packaged kernel) | `[r2+0xc:12]` starts with the module name. For `upm`, `[r1+0x34:12]` gives the address, file offset and size of section 1, `.text`. Require `0x34`, `0x14718` for the latter two. I used the observed base `0x5f3d1000` on subsequent boots and checked it again. |
| `0x6374d9b6`, `0x6374d9be`, `0x63a6ab18`, `0x63a6aaac`, `0x63a68dfa` | Read one byte at each of r1 + `0,0x3b,0x62`. Match the producer and consumer pointers for each copy. |
| `0x63a64b88`, `0x63a64bc8`, `0x63a64c0c`, `0x63a64c10`, `0x63a64c1c`, `0x63a64c30` | Check r3, the two frame bytes at `0x63a64bc8` and `[r0+0x1d:1]` at the last site. |
| `0x63a6303a`, `0x63a63044`, `0x63a6304c`, `0x63a63056`, `0x63a63066` | `[r0+0x1d:1]` at the first site. Inspect r2 and r3 at the stores. |
| `0x63a69e04`, `0x63a64d74`, `0x63a64a74`, `0x63a64ac0`, `0x63a64ac4` | `[r1+0x29:4]`, `[r6+0x29:4]`, r0/r1, `[r1:5]`, r0 respectively. |
| K+`0xc7ac`, `0xc7e4`, `0xc36c`, `0xc004`, `0xc058`, `0xc788`, `0xc7a0` | `[r1:5]`, `[r4:5]`, r0–r2, r0/r1, r5, r0, then r0/r2 and `[r1:32]`. |

For the boot-only store check, additionally watch the physical ranges
`0x04438b68:0x04438b6c` and `0x0455a130:0x0455a138`, then quit at
the first settled P screen.

For the combined check (`observe11`) I used the `slot9` probes through
step 05, adding `-d exec,nochain -dfilter 0x06080000..0x0659ffff,0x11000000..0x16ffffff`.
The O, V and C bases were `0x05cf3000`, `0x12d9f000` and `0x13918000`.
Check that the filters include the target PCs before interpreting the log.
I waited for 115 frame probes at boot, then at least three with the key held
(minimum 0.42 s), eight after release (minimum 1.10 s), at least
18 per group and three seconds to settle. I compared the page images
between presses. The bounds were 900 s, 60,000 events, a 10 GiB
stream limit and 608 MiB per output file after sparse card creation.
The 8,094,184,280-byte stream occupied 371,058,123 bytes as gzip.
Keep the resulting traces private.

For block logging I pointed `-D` at a private FIFO with a gzip reader
started before QEMU. I used the count of bytes read while paused in
place of the regular file size in E3100002 and computed the digest on
the uncompressed stream. Each hash identifies one run. Scheduling, mapping
addresses and host pointers can change.

| Local receipt | SHA-256 |
| --- | --- |
| `observe11` execution blocks | `5ee169d36a26003f688dfb400285c5caa50b6f90a1567bb9296366a272445c29` |
| `observe11` plugin events | `38e68336a5d19deb1e9325e580bcd61407a070af9aa7625342fb040d9bdbddf6` |
| `menu2` execution blocks | `4f3275b095f4c0a816d84912757e1ab1605c9a98c5fee4e2e6d9444187e21de0` |
| `menu2` plugin events | `296ad12f49316fb8d3ee1e511e91fe133d5bdcbe98b07b2a155800692cf39822` |
| `menu1` startup blocks only | `fab35527e009a9e0712c4d8b5f7f9b78f8fc4c6cc49163b264354b91f4100231` |
| `power3` plugin events | `a730d7d92f79a1d68dd8828403444b036862e73a926c13d77c3c5f12960c5704` |
| `upstream8` boot-only plugin events | `84c8d63bd72185ee7e3b2f1567d3159a317549ebe46a92f8f95c5921fcb8ed4c` |
| `slot9` plugin events | `b37b7dc3eb30d79c4a3b081fcb4e33b5e4d7c03bba58460930e84e24588516cc` |

## Remaining boundary

An untouched input that natively reports battery supply and reaches
Setup2 would test whether the user can select Standard on a lit monitor.
These runs establish no frame cadence or behavior on another firmware
or body.
