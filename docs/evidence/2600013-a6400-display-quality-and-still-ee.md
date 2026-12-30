# E2600013 — Separate rear LCD resolution from still live-view rate on ILCE-6400

2026-12-26. Verified offline on the ILCE-6400 2.00 **updater**. The two
properties assigned to frame rate and resolution in
[E0740](0740-rear-lcd-60fps-high-quality-mod.md) have the opposite roles on
this build. The archived mod also checks a return convention that the
updater uses only after a wrapper has translated the byte count.

[dino2048's ZV-E10 report in #1535](https://github.com/AlphaPrism-dev/prism-research/issues/1535)
suggested testing the two properties separately. The ILCE-6400 still path
uses key `0x28e` and action 90. The ZV-E10 report gives `0x28b` and 89.
None of the addresses, rates or physical observations in that report was
assumed for the ILCE-6400.

## What changes

In both panel routines, device 1 selects the following pairs. The quality
selector is `0x01070c8a`. All 11 packaged DX2 presets in this update use
selector 1 and agree on the four LCD and four EVF values checked by the
[verifier](../../tools/research/lcd_replay.py). Selector 0 (High) is a
controlled input to the replay. The High and Standard labels follow E0740.

| Property | High / Standard keys | Preset bytes | Event parameter | Original command | Setting word |
| --- | --- | --- | --- | --- | --- |
| Display resolution | `0x01071489` / `0x0107148a` | 2 / 1 | `0x172` | `0x4033` | `0x64407cec` |
| Still EE frame-rate mode | `0x0107147d` / `0x0107147e` | 1 / 1 | `0x28e` | `0x40e1` | `0x64407cfc` |

The rows below use device 1, selector 0. Only the returned bytes in the
caller's frame were varied, after verifying the original Backup result.
Each setting was observed in a separate local dispatch of the corresponding
original nine-byte message.

| Resolution byte | Rate byte | `0x4033` payload | `0x40e1` payload |
| ---: | ---: | --- | --- |
| 2 | 1 | 1 (HIGH) | 0 (AUTO) |
| 1 | 1 | 0 (STD) | 0 (AUTO) |
| 2 | 0 | 1 (HIGH) | 1 (MAX) |
| 1 | 0 | 0 (STD) | 1 (MAX) |

**AUTO and MAX are the firmware's enum names.** This does not measure sensor,
live-view or panel cadence. An indirect interaction downstream is still possible.
In particular, changing the resolution byte alone is insufficient evidence of
a 59.94 fps live view.

## Why the earlier test passed

1. [E3100001](3100001-a6400-panel-backup-returns-and-set-save.md) replays the
   original read through `libbackup.so+0x1204`, the OSAL library, kernel UIPC
   and `backup.ko`. On the tested one-byte keys, the library returns 1 and
   `BackupManager::Bkup_Read` returns 0. The archive checks the lower return.
2. The [E0740 test fixture](../../mods/rear_lcd_60fps/test_mod_v2_unicorn.py)
   supplies zero on a successful mock read. Its synthetic reapply routine
   observes the value sent as `0x172`. It never exercises the original
   model translation that distinguishes the two commands.
3. In a separate Unicorn guest, the exact 768-byte E0740 archive enters at
   code offset `0x118`, reaches the original-call boundary at `+0x1a8`, then
   resumes at the saved return `+0x122`. The control supplies a non-null
   guarded byte 2, the enabled flag, and key `0x01071489`. With input return
   1, the consumer preserves byte 2 and leaves both counters zero. With
   return 0 it stores 1 and increments both counters. With −1 it preserves
   the byte. Each path returns the supplied status. The substituted returns
   are explicit fixtures, not a loaded mod or a physical-camera observation.
4. The actual updater reapply helper at `viewUnified2.so+0x4029a0` reads
   both properties. Only the byte at frame offset 6 reaches the constructor
   at `+0x402a2c`. It sends one resolution event. There is no paired still EE
   event on this path. This holds even with the rate byte changed.
   The key range given in [E0860](0860-viewunified2-v2f-external-ui-and-v2a-panel-contracts.md)
   for that helper misses six keys. In this build the no-adapter pairs
   cover `0x01071479..7e` and `0x01071485..8a`, in addition to the selector.

E0740 used captured libraries with prefixes `fa534aa2` and `e88b7e0f`.
This record does not assign updater addresses to those libraries or to
ILCE-6400A. It supersedes use of the old key assignment as an ILCE-6400
contract. It leaves the original hook lifecycle tests and panel clock analysis
as separate historical observations. The UC2 preset with E0740's exact digest
is 1,148,036 bytes here, differing from its printed size.

## Original instruction path and boundaries

All library addresses are module-relative even Thumb entries. The ORIL
addresses are absolute. Two provider layouts and opposite case orders
produce the same observations. See [the CPU and IPC setup](../../tools/research/lcd_runtime.py)
and [the model calls](../../tools/research/lcd_models.py).

- **Linked environment.** The [E2749](2749-libmpr-libobj-linked-export-replay.md)
  `libObj` closure at `0x02000000` is checked before appending the
  [E2755](2755-viewunified2-im-elf-process-scope-import-providers.md) view
  group at `0x04000000` and `0x06000000`. Providers start at `0x10000000`
  or `0x14000000`. The original [loader TLS and allocator](9864-libmpr-legacy-mp4-factories-and-loader-tls.md)
  and [NPTL callback installation](9812-libmpr-initialized-object-family-contracts.md)
  run with a single-thread fixture. The app configuration prefix stops at
  `libObj+0x3fd6a0` before dynamic loading. Explicit calls initialize model
  config and tree. The fragment at `+0x843d3e..+0x843d5c` constructs the
  EventManager and four original queues. A partial ViewManager receiver
  supplies its queue pointer at `+0x10` (store at `+0x845cfe`). No pipe,
  application main loop, complete GUI or real-time scheduling is supplied.
- **Reading and posting.** The panel functions at `viewUnified2+0x2bfd0c`
  and `+0x2bffcc` receive the device in r2. Each constructs two original
  parameter lists and calls `+0x2f11e4`. Under the preset-backed fixture,
  the current still model resolves from `@M00F` to `model/STILL_REC`.
  The original model table registration (`libObj+0x38e64c`),
  `IdGenerator::Get` (`+0x402db4`) and `+0x402ec4` resolve model IDs 11
  and 15 and events `0x1200b01e` and `0x1200f05a`.
- **Queue.** `+0x8430ac` constructs `0x11004003`, destination 2, priority 0.
  The harness checks the original parameters 6, 7 and 8, the one applicable
  payload and absence of the other. The original `EventManager::push` at
  `+0x842598` receives the original pointers. Each delivery starts from
  the same post-call snapshot. For the second, the first is popped by
  `+0x842574`. The application fragment at `+0x84409a` pops the selected
  event, calls `+0x843a84` and reaches the ModelManager at `+0x84a830`.
  This extends [E8507](8507-libobj-o2a-model-request.md) and
  [E8509](8509-libobj-o2a-model-camera.md) for two routes only.
- **Model readiness.** The stock constructor `+0x84986a` and registration
  `+0x849d88` select `ModelCameraToInstance` and `ModelStillRecToInstance`
  from the loaded libraries. Both factories run. The harness stages record
  pointers, per-model filters, active record kind `0x30000` and states 2
  and 4 respectively. Two fragments `+0x4d4940..+0x4d495a` and
  `+0x4d9e70..+0x4d9e88` construct and link the Camera display setting.
  At record kinds `0x10001` and `0x6ffff` both requests reach ObjMsg
  construction. With the initial kind `0x10000` or with `0x70000` each
  request instead posts `0x11004004` to destination 4 and never reaches the
  model handler.
  The original logger uses real UIPC allocation, a fixture counter and an
  explicitly scheduled original listener iteration for each diagnostic send.
- **State controls.** For these event IDs the Camera decision at `+0x4a52ec`
  returns action selector `0x19` in states 2 and 5. The StillRec decision
  at `+0x6ee770` selects `0x2a` in states 4 through 13. The sweep includes
  every index in both jump tables, the initial −10 and one beyond each table.
  Each trial starts from the actual queued request and runs to the original
  state decision return at `+0x3fe7ae`.
  No other tested state selects an action. This does not prove which states
  a live camera reaches.
- **Message formation.** Camera `+0x4e56fc → +0x4bdea4 → +0x48d3b8 → +0x46af40`
  builds category `0x3100`, message `0x7578`, parameter `0x960a`, value
  `0x154` / `0x155` for 1 / 2. StillRec
  `+0x6d98f0 → +0x6d7eec → +0x6d7e10 → +0x6ed88c` builds message
  `0x768c`, parameter `0x9980`, value `0x44e` / `0x44d` for 0 / 1.
  The guest's own name functions `+0xa0bbcc`, `+0xa0bc24` and `+0xa0bc50`
  independently check all eight message, parameter and value labels.
- **First handoff.** At `+0x4bdf20` or `+0x6d7e80` the harness retains the
  built ObjMsg in its caller's stack. It passes the same object to
  `CamMgr+0xa2b9c0` in libObj with a separate stack top, empty sequence
  vector, native mutexes, zero flag at `+0xac` and initial counter −1.
  Asynchronous ObjIf delivery is outside the experiment. The guest chooses
  constructor `+0xab706c` or `+0xa61780`, copies the object, starts the
  sequence via `+0xab4900` and calls `+0xab6ed0` or `+0xa61604`.
  Its converter `+0xa9be80` reaches `+0xa83ae8` or `+0xa7e9ac`.
  At `+0xae096c` the send arguments include a nine-byte packet and the
  original counter result `0x80000001`. The endpoint is opaque. The fifth
  argument at `[sp]` is zero. It contributes to allocation size and copy
  offset in the sender (load at `+0xae097a`). Changing it to 4 left both
  packet bytes and register arguments unchanged. The earlier packet-only
  check missed this. The verifier now rejects it on both routes.
- **Second handoff.** The local [av-cam replay](../../tools/research/lcd_avcam.py)
  receives those exact nine bytes. No OSAL transfer to another CPU is claimed.
  The dispatcher at `0x63be0cd4` finds original table rows 33 and 198,
  invokes the checkers and stores byte 8 as a word. Only the rate row also
  sets event byte `0x6448703c`. Following [E0769](0769-avcam-local-setting-dispatch.md)
  and [E0772](0772-avcam-additional-direct-setting-contracts.md), marker 0
  permits the store. A second run with marker 1 and the same low byte but
  bit 8 set in the saved word reaches the mismatch logger `0x6393ff0c`
  with both operands before either setter. The harness checks every
  non-stack store and stops there without supplying a logger response.

## Inputs and setup

Base `c9acb6dba`, macOS arm64, CPython 3.15.2 and 3.13.18, Unicorn 2.1.4,
Capstone 5.0.9 and pyelftools 0.33. See [E3100001](3100001-a6400-panel-backup-returns-and-set-save.md)
for the preset, kernel, one byte-identical store to a private RAM copy and read ABI.

| Input | SHA-256 |
| --- | --- |
| `viewUnified2.so` | `1e2867b6bff2d4fd4d3b93bacf8c7da0b9a86f266b4ba1763230e33badb6e7f2` |
| `libObj.so` | `60ffd2b0f31f4bc139a7c13a4f62c25cdeb6a531ad5ef35df48471e6e36e88b1` |
| `CautionConfig.so` | `bfd1bd7bad0ab3478b894da5dbb51c15464b1bedc4201240ccb61cd743150ef7` |
| `libMWF.so` | `a79dc0d558e6454e31e57ea3b026364be924d0e78c1b6101015125a249f7e274` |
| `av-cam.bin`, base `0x635c6000` | `90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e` |
| Optional E0740 archive | `7767a887ffed98217d99fe7a6b7701a7e33bca2c299e7b2109c312700d3eb2af` |

From the repository root, use a local extraction of the ILCE-6400 2.00
updater with all 11 DX2 presets. The second argument adds the frozen control.

```sh
DEV=firmware/extracted_ILCE6400V200/firmware.tar_unpacked/0700_part_image/dev
python -m tools.research.lcd_replay "$DEV"
python -m tools.research.lcd_replay "$DEV" mods/rear_lcd_60fps/RearLcd60fps.mod
python -m unittest -q tests.test_lcd_replay
```

Per layout there are 39 scenarios, 60 generated requests (36 resolution,
24 rate), 60 successful local dispatches and 60 pre-store mismatch stops.
Cases cover both LCD quality settings with independent changes to neither,
either or both returned bytes, devices 0 and 2 with inactive LCD keys changed,
and invalid selector 255. Each entry emits no request in the invalid case.
The reapply entry takes r0. Device 2 uses the separate EVF keys. Device 0
is a selector control without a physical panel assignment.

Two independent extraction trees produced identical JSON on both Python
versions. SHA-256 of stdout with LF endings, including the final newline:

- Core replay: `024f4fb2022f3aafadda505dc01a581b0666662767b8b36cffbf2ec6de156093`.
- With the archive: `63e6423f74fabc08e9d275275d18aeb7d28757261abebd8a181618df0f7964e0`.

Each call has an instruction limit, at most six million during setup.
The cold size-table setup permits 2,283 service calls. Panel calls allow
180,000 instructions and 48 services. Each local ORIL run allows 3,600
instructions. Failed early runs exposed a missing thread descriptor, the
uninitialized display setting link, a second diagnostic size (50 bytes),
and the difference between the libc mutex wrapper and its libpthread
implementation. The final replay installs the original NPTL table and checks
the actual mutex initializer. A broader initialization reached guest
`chdir("/usr/share/app/")`. It was not serviced. The smaller queue setup
above does not claim that broader path.

The immediate next checks are the two captured-library return paths and
the original consumers of the two setting words. A physical cadence claim
requires synchronized timing observations on the matching build. This work
did not connect a camera, change a setting file or update a shipped mod.
