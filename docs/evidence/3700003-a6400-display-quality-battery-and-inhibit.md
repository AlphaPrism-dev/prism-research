# E3700003 — Display Quality can be gray at Standard on the ILCE-6400

2026-12-26. Verified offline on the packaged ILCE-6400 2.00 updater with
bounded Unicorn calls. The inputs here are **constructed power notifications**
and original DX2 preset data. There is no new camera or QEMU menu observation.

Two checks affect this row. The [power check in E3700002](3700002-a6400-display-quality-power-predicate.md)
controls the value and the panel key family. A separate menu check can gray
the row while leaving that value alone. With battery supply 1 or 2,
the firmware read the saved byte 1 at `0x01070c8a` and selected **Standard**.
With supply 3 it selected **High** without that read. The second check
turned Standard gray when capture factor `0x1ca` was active. It also
grayed Standard when the inhibit model was unavailable.

| Input to the row refresh | Custom power check | Inhibit result | Root state | Selected child |
| --- | ---: | --- | --- | --- |
| Battery alone (1) or with USB (2), empty inhibit table | 0 | 100 | 1 | 2 Standard |
| Battery alone, factor `0x1c9` or `0x1cb` | 0 | 100 | 1 | 2 Standard |
| Battery alone, factor `0x1ca` | 0 | 200 | 3 | 2 Standard |
| Battery alone, inactive inhibit record | 0 | request failed | 3 | 2 Standard |
| Supply unused (3), empty table or factor `0x1ca` | 1 | 100 or 200 | 3 | 1 High |
| Supply 3 in the model, power record unavailable or instance missing | 0 | 100 | 1 | 2 Standard |

States 1 and 3 mean unselected normal and unselected gray on this node.
The child numbers are one-based. The getter returns indices 0 and 1.
The firmware updated the actual setting nodes. No pixels were drawn here.
The cached gray check used by Center reached its false exit for state 1
and the next widget check for state 3. This does not establish that pressing
Center would open an enabled picker on a camera.

## What reached the display dispatcher

The UI and the panel request are **separate calls on the same guest state**.
A panel refresh reads its own keys. It does not consume the selected child,
and it does not depend on a successful Center action. The prepared UC2
preset remained byte-identical. All 11 packaged DX2 presets agree on the
selector and the 24 keys `0x01071473..0x0107148a`.

| Supply | Device input | Resolution and still EE keys, low halves | Bytes | Local `4033`, `40e1` |
| --- | --- | --- | --- | --- |
| 1 or 2 | 1, monitor | `148a`, `147e` | 1, 1 | 0 STD, 0 AUTO |
| 3 | 1, monitor | `1483`, `1477` | 2, 1 | 1 HIGH, 0 AUTO |
| 1 or 2 | 2, finder | `1488`, `147c` | 1, 0 | 0 STD, 1 MAX |
| 3 | 2, finder | `1481`, `1475` | 2, 0 | 1 HIGH, 1 MAX |
| 1 or 2 | 0 | `1486`, `147a` | 1, 1 | 0 STD, 0 AUTO |
| 3 | 0 | `147f`, `1473` | 1, 1 | 0 STD, 0 AUTO |

The prefixes are all `0x0107`. The output names for inputs 1 and 2 follow
[E3100002](3100002-a6400-native-finder-and-still-preview.md). Input 0
has no physical panel assignment here. **Supply changed the resolution
request on both active outputs. The still EE request followed the output.**
In particular, a gray Standard row due to `0x1ca` still gave STD on the
independently invoked monitor refresh. These are command enums, with
no measurement of sensor, monitor or finder cadence.

V, O, C, W and S below mean ELF virtual offsets in `viewUnified2.so`,
`libObj.so`, `CautionConfig.so`, `libMWF.so` and `libSysDef.so`.
All Thumb PCs below omit bit zero. Fragment end PCs are exclusive.

### The two power reads on the adapter branch

- V+`0x40acd6..0x40ace2` obtains the actual panel singleton and passes
  context `0xff` and the device in r2 to V+`0x2bfe4c`. With a null
  context the latter returns without a model query, Backup read or post.
  Otherwise V+`0x322cf4` asks `@M007` for information 5. A false result
  from the equality test against 3 selects V+`0x2bfd0c`. It reads
  `0x01070c8a` and then the no-adapter pair from
  [E2600013](2600013-a6400-display-quality-and-still-ee.md).
- True selects V+`0x2bfbb0`. It reads `FeatureManager::TARGET_SETS_val`
  at V+`0xb2f431 + 0xc1` through V+`0x2aafe0`. Values 2 and 3 lead
  to a **second** call of V+`0x322cf4`. When that also returns true,
  V+`0x2bfbd8` stores zero locally. The saved selector is never read.
  The two model calls saw the same value in these runs.
- **Where the 2 came from.** V+`0x3f42d8` read key `0x0107146d` = 52.
  The switch at V+`0x3ef544` copied 504 bytes from V+`0x7a0509`.
  The original `Backup_read` for `0x00880000` returned 1,024 and
  `Bkup_Read` returned zero. All 1,024 bytes were `0xff` in all 11
  presets. The 504 comparisons at V+`0x3f42fe` caused zero override
  stores at `0x3f4310`. The resulting table SHA-256 was
  `ebcde1333ae64020acafd7a40ddef083178d77fbcc010cf778149f69715f0794`.
- **Cold control.** Before running the initializer the feature byte
  was zero. Supply 3 still gave High in the UI, but the monitor path
  now read the saved 1 at V+`0x2bfcc4` and selected `1484`, `1478`.
  Those keys also hold 2, 1. Identical command bytes can therefore hide
  different key paths. No feature byte was supplied by the harness.
- A second caller at V+`0x22edd0..0x22eddc` supplies device 0 to
  V+`0x2c010c`. It selected V+`0x2bffcc` on battery and V+`0x2bfe80`
  on supply 3. The latter repeated the power check without the feature
  lookup. The key pairs agreed with input 0 above. Null context again
  stopped before any query or request.

### Power notification and queue accounting

[The linked harness](../../tools/research/lcd_power.py) starts with
E2600013's allocator, loader TLS, NPTL, EventManager, ModelManager,
Camera and StillRec. The original ModelPower factory at O+`0x671908`
and subscription routine at O+`0x670e68` installed the six filters and
returned initial state 0 via the supplied pointer. Its ready byte was
zero. An unready request reached the diagnostic at O+`0x670f1e` before
case 5. The main fixtures supply active record kind `0x30000`, state
0 and ready byte 1 at model +`0xb0`. The startup store is O+`0x671b4a`.
No startup sequence or external service response is inferred.

1. Input words at offsets `+4,+8,+0x10,+0x14` are power type, jack, USB
   and battery supply. The main tuples were `(2,2,0,1)`, `(2,2,1,2)`
   and `(1,1,0,3)`. The rest of the 32-byte input was zero. The conflicting
   tuples `(1,1,0,1)` and `(2,2,0,3)` followed the last word for the
   value and requests. States 0 and 4 also took the saved path. These
   are data controls. No sub-micro report or upstream power decision
   was generated.
2. O+`0x35d33c..0x35d3b4` made two real copies and two original
   diagnostic sends. It stopped before releasing the input, which was
   scratch data. A separate block starting at O+`0x35d3b8` took the
   first copied parameter in r6 and built event `0x16040001`, destination
   2 and priority 1. The original push queued it before the pipe write
   at O+`0x843848`. The harness scheduled the priority-1 pop and passed
   that same pointer to O+`0x843a84`. No pipe write, OSAL release or
   second notification was simulated.
3. The ModelManager dispatched action 4 through O+`0x672b36` and
   `0x671cc4` to normal return. The type, jack and supply landed at
   model +`0x88,+0x8c,+0x90`. The jack drove the separate
   `SvcCautionIF::SetFactor(0xbf, ...)` call. Jack 2 set it and jack 1
   cleared it. This is separate from the MWF inhibit factor below.
4. Each fresh delivery posted `0x12007001` to priority 0. Jack 2
   first posted `0x17001001`. The panel posted its pair behind these
   pending events. The original pop verified each prior pointer in order
   without dispatching those notifications. Each panel event ran from
   the same post-call snapshot through the original queue, model,
   ObjMsg and sequence. The two explicit handoffs of E2600013 remain.
   The [local receiver](../../tools/research/lcd_avcam.py) checked the
   stores at `0x64407cec` and `0x64407cfc` and the pre-store mismatch
   diagnostic for each packet.
5. Without restoring the CPUs or the objects between reports, supplies
   `3,1,2,3,1` gave root states `3,1,1,3,1` and getter values
   `0,1,1,0,1`. I popped the pending events without delivering them.
   O+`0x3ff2be` set the caution object's byte +`0x1848` on the first
   jack change. It stayed set and the subsequent changes did not enqueue
   another `0x17001001`. No notification acknowledgment was supplied.

### Why the row can still be gray

[The UI replay](../../tools/research/lcd_quality.py) uses the linked
CautionConfig property and node constructors at C+`0x939c00..0x939c52`,
`0x939c5c..0x939c70` and `0x93d9fc..0x93da1e`, without the intervening
exit registrations. V+`0x43905c` constructed the process manager. Its
pointer at view +`0x16c` and the current root pointer in the loop frame
are declared inputs. Before `initSettingNode` at C+`0x7c6aea`, the value
getter ran but V+`0x207930` returned −1. Initialization registered the
parent and one-based child serials and selected High initially.

- V+`0x2111bc..0x2111e2` calls `WrapperSettingUtil::isInhOn` with
  `0x64b`. V+`0x412584` submits `@M096` request 1, with `0x101 = 0x64b`
  and `0x102 = 200`. O+`0x5c199c` handles it on the registered
  ModelInhWrapper. O+`0x5c0a7c` translates the MWF boolean `0x1000`
  to number `0x103`, 100 for false and 200 for true. V+`0x4125f8`
  compares against 200. Failure or absence of that parameter returns
  true at V+`0x412604`.
- W+`0x1dbf4` initialized the data. The real MWF query
  W+`0x1e32c → 0x1e16c` intersected the live words with the 160-word
  row at S+`0x208b8 + 0x64b * 640 = 0x11c438`. It masked out bit 0
  of the first live word. The reference row has only word 14 bit 10,
  factor 458 (`0x1ca`). The original `InhMgr` methods W+`0x1ecf8`
  and `0x1edac` published each single-factor test. Both neighbors also
  made the live set nonempty, and neither asserted this inhibit result.
- With the prologue's actual r9, V+`0x211260..0x2112b0` processed the
  LCD node. Key `0x010708bf` was 2, and V+`0x20b1d4` returned false
  for process `0xe6`. With inhibition true and the custom power check
  false, V+`0x21129c` called the node's gray setter with true.
  Otherwise V+`0x2112de` called V+`0x2078ec`. In either case
  V+`0x207bae → 0x207930 → 0x43931c → 0x492b00` fetched the value.
  The getter read `0x01070c8a` through the full
  [E3100001 bridge](3100001-a6400-panel-backup-returns-and-set-save.md)
  when supply was not 3 or the model query failed.
- V+`0x207ab4` called C+`0x7c70fc` by serial number.
  `getSelectedItem` returned C+`0xb91e48` for Standard and C+`0xc36108`
  for High. Normal rows reached two child gray checks. Gray rows reached
  none. The two exits from the Center fragment at V+`0x20c926` were
  `0x20c958` for normal and `0x20c944` for gray.

**A capture-side source.** The `SequenceStillCaptureStart` constructor
installs the vtable address point O+`0x135d370` and registers method
O+`0xa47bc0` through O+`0xa498ac`. The latter calls O+`0xa4766c` at
`0xa47cd0` on the `4/0x1000` path with sequence byte +`0xa4` clear.
The destructor at O+`0xa47a18` tests the same byte before releasing slot 0
at `0xa47ae0`. This caller analysis is static.

The bounded execution used three explicit object links and original
registrations at O+`0xa33348..0xa3340e`. O+`0xa476c6` entered slot 0
through `0xab17bc → 0xa32182 → 0xa01cc6`. The registered callback
`0xa321be` published `0x1ca = 1` before slot 5 reached the allocation for
queue `0x00920572` at `0xa325f6`. No allocation was answered. In a separate
run with the same factor active, the paired callback `0xa32280` published
zero and constructed category `0x3130`, message `0xa020`
(`MID_NOTIFY_CAP_END`). The run ended before delivery. This identifies a
source of the inhibit bit. It does not establish menu access during capture
or the complete lifetime of a still sequence.

## Missing data and the write boundary

- Reusing a nonempty result list across `@M007` requests 5, 0 and 5
  replaced the supply parameter with the type and jack pair, then vice
  versa. A subsequent failed request 5 cleared all three. The typed
  lookup at V+`0x454a8e` on the nonempty type and jack list returned
  false. Inactive records and missing model instances independently
  exercised the full power-query failure path.
- All packaged selector reads succeeded. A separate absent-key
  `0x0107ffff` read returned −1, then manager status 1, leaving the
  preloaded byte `0xff`. The getter suffix V+`0x492b34..0x492b40`
  preserved a nonempty destination on that byte yet set r0 to 1.
  Across all 256 independent post-read byte inputs only 0 and 1
  replaced the destination. This does not claim that the actual
  selector is missing.
- On the battery path the setter V+`0x43914c → 0x492eb4 → 0x492b4c`
  asks `@M006` for information `0x20`. Both an absent and a constructed
  but unready ModelDisplay returned failure. The setter returned zero,
  posted nothing and did not write. An earlier attempt to follow the
  ready path reached the uninitialized object registry at O+`0x394cee`.
  No display service reply was provided.
- Independently, the packaging block O+`0x5311ca..0x531578` took device
  word 1 or 2 as data and built parameter `0x1200600b` in a real
  ParamList. The V+`0x492b70` consumer received that list and proposed
  value 0 or 1. It read the corresponding two keys directly and posted
  **both requests before** preparing the selector write. On the monitor
  those requests gave HIGH/AUTO or STD/AUTO, on the finder HIGH/MAX or
  STD/MAX. The harness stopped at V+`0x492c8e` before `Bkup_Write` with
  the key and proposed byte. An empty list or input 2 or 255 posted nothing
  and never reached the write. This block does not prove a successful
  `@M006` request or an applied setting.

## Inputs and setup

Research base `089c94290579c3ba42ce44cd4e894d87a4a54b5b`, macOS arm64,
CPython 3.15.2, Unicorn 2.1.4, pyelftools 0.33 and Capstone 5.0.7.
Use a stock ILCE-6400 2.00 updater extraction including the 11 DX2
presets. The two local extractions matched the V, O, C, W and av-cam
digests in E2600013, the preset, kernel and Backup digests in E3100001,
and the `upm.ko` digest in E3700002. Both also reproduced E3700002's
1,024 isolated power cases. The new checks use the same linked provider
verification and the following additional SHA-256 identities.

| Subject | SHA-256 |
| --- | --- |
| `ModelCautionConfig.so`, 6,764 bytes | `ea0e734d4ae7de82c3f55752c3bfee24be90ac5b0b4a6aa60a310b7094894e3d` |
| `libSysDef.so` | `4b132f759fd427872de01f25fdc6d4d3d02b3dd294d143436627f32e7c93a6f7` |
| Linked set at provider base `0x10000000` | `0148eb7560caaaa3d7c27aea73e65d9d99bec643152870c6ee093b8821e78540` |
| Linked set at provider base `0x14000000` | `50f8e55ab99df439e1021b8da307f4db0b7e053a137e209704b8621fa4e9a4b3` |

From the repository root, run the following for each extraction.

```sh
set -o pipefail
DEV=firmware/extracted_ILCE6400V200/firmware.tar_unpacked/0700_part_image/dev
python -m tools.research.lcd_quality "$DEV" | shasum -a 256
python -m tools.research.lcd_replay "$DEV" | shasum -a 256
python -m unittest -q tests.test_lcd_quality tests.test_lcd_replay
```

Per layout the quality verifier checks 26 cases with 48 local packet
dispatches plus eight dispatches from separate proposed-value inputs.
Each dispatch has a mismatch control. The two layouts use opposite case
orders. The JSON `reads` and `panel_reads` rows give key, library count,
manager status and byte. The latter omit the ten checked still-model
lookups after the panel keys. A null element in `panel_checks` means a
failed power request. An empty array means no query. In `nonempty_list`
the columns are request, view result, type, jack and supply.
The two extractions produced identical JSON including the final LF,
SHA-256 `3b2fed60068bad449bda2533dd1d655466ba5dca5ea2c0f1aa3a15ab4db4746f`.
The original LCD verifier retained its E2600013 digest
`024f4fb2022f3aafadda505dc01a581b0666662767b8b36cffbf2ec6de156093`.

### Scope, controls and failed attempts

- The [E0527 capture](0527-qemu-a6400-real-submicro-frames-power-on-holds.md)
  and its `6d5026e3…` RX extract were absent at their documented local
  paths. No local capture configuration was present. A filename and size
  check in the available project analysis, hardware and inventory trees
  and the supplied QEMU data directory found 56 candidate files, all
  copies of the E3700002 packaged or powered frames. The supplied
  `ilce_6400` manifest matched E3700002, as did the lengths and individual
  digests of its two 384-byte files. Their identical
  128-byte slot A hashed to
  `ff9b9056afe2c8667daaac93e243cc97e2e04e5e497489a77572ee6030d6e5f6`.
  That leaves the historical capture's power state unknown. No QEMU boot
  with a battery input was possible from these files.
- All code came from the pinned images. The replay scheduled explicit
  fragments, with the original IPC, application and kernel code used
  for every answered call. The ViewManager prefix ends at O+`0x845d04`
  after the queue and model pointers. A broader run encountered
  `chdir` in resource setup. Dynamic loading, exit handlers, the page
  traversal preceding the current row and the widget check after the
  cached gray test were outside the replay.
- The [E8514 singleton](8514-libobj-o2f-net.md) needed UtilityManager
  and two linked configuration providers. Using a queue as a utility
  receiver failed inside libstdc++. The verifier now runs the utility
  constructor and link logic. It uses the two provider entry-point pairs
  in place of loading DSOs, sharing only the additional writable page
  containing C+`0xb8aa04` for the one-byte subtype read. A broader
  CautionConfig initializer exceeded a 1,400-service trial limit. The
  node constructors are therefore separate. The first attempt to check
  child selection watched the index method at C+`0x7c70da`. The original
  serial-number call is at C+`0x7c70fc`.
- An uninitialized MWF monitor failed at W+`0x24ab0`. The final runs use
  W+`0x1d97c` and `0x1dbf4`. Their 1,401,600-byte allocation exceeds
  the earlier 512 KiB heap. A 2 MiB heap completed isolated cases, but
  repeated refreshes encountered a zero allocator page-size field and
  a signal request. Supplying the original libc page-size query result
  (4096) exposed an unsupported `brk` request, also at 1,600 KiB.
  The final 1,536 KiB heap fit the repeated trial without a `brk` service.
  The isolated cases and other controls matched the 2 MiB run.
- Calls retain E2600013's instruction and service ceilings. Feature setup
  uses six ioctls, the row body at most six, notification dispatch at most
  15 and the panel at most 48. The original logger also consumes type 8
  and 10 records, with lengths checked against O+`0x1002e38`. The only
  permitted preset store is E3100001's idempotent SetSave constructor
  store to a private RAM copy. No packaged input, backup, machine model
  or guest instruction was changed.

The remaining test needs an independently qualified, unchanged battery
report that reaches the native menu. It would separate real boot-time
inhibit factors, selection and screen output from the bounded paths here.
