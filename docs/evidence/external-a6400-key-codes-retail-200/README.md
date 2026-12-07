# External receipt: ILCE-6400 retail FW 2.00 (`8.2.5.7`) key, dial and touch event ids

Date: 2026-12-04 (camera runs on 2026-12-02 and 2026-12-04). Contributor: the author of the pull
request that adds this file, working with an AI assistant (Claude). Scope: the application event
ids that `EventManager::push` receives when the buttons, the two command dials and the touch panel
of one physical ILCE-6400 running the public-updater build (`8.2.5.7`) are used, and the firmware
tables that name those ids. This record is **not an upstream a6400 milestone**. It does not change
the a6400 status snapshot or its test count.

## In short

- On a real ILCE-6400 (`8.2.5.7`), a RAM-only logging mod loaded by Mod Loader v2 saw every
  `EventManager::push` call and wrote the event ids to a log, within its rate and size limits,
  while the contributor pressed 13 buttons, turned both command dials and touched the screen. The
  logger's source is not part of this pull request.
- Each of the 13 buttons gives a press id ending in `2` and a release id ending in `1`. Each id is
  the base that `viewUnified2.so` gives the button's `KEY_TACT_*` code in `libObj.so`, plus 2 or 1,
  so the camera log and the firmware tables agree for every button. For AEL the match is by name:
  E0573 shows the physical button taking another route inside the firmware.
- The top command dial pushes `0x1507003a` / `0x1507003b` and the rear control wheel
  `0x1507004a` / `0x1507004b` (one id per direction). A touch pushes `0x17005004` when the finger
  lands and `0x17005005` when it lifts.
- The ids of Fn, C1, C2, two of the three half-press ids and both dials, and the touch down/up
  mapping, were not found in the repository; the arrows, Centre, MENU, AEL, Playback and full press
  confirm QEMU records on a real body
  ([E9256](../9256-cp13-hub-live-power-off-ids-and-cc-out-pointers.md),
  [E0573](../0573-qemu-a6400-rear-panel-controls.md),
  [E9276](../9276-bm74-playback-ids-and-mode-dial-input-limit.md),
  [E0650](../0650-qemu-virtual-media-gates.md)).
- Hazard: remote key `0x1A00002E` is `KEY_REMOTE_FORMAT` in `libObj.so`, one code below the
  focus-step keys. Never send, map or post it.
- Not established: which dial direction is clockwise, how many notches one event carries, and the
  identity of the mode dial and lens zoom ring events (inferences below).

## Records cited

Several record numbers are shared by two or three files; these are the ones meant here.

| ID | File |
| --- | --- |
| E0001 | [0001-platform-and-loader.md](../0001-platform-and-loader.md) |
| E0084 | [0084-live-hardware-touch-subsystem-and-input-event-architecture.md](../0084-live-hardware-touch-subsystem-and-input-event-architecture.md) |
| E0094 | [0094-widget-system-singleton-and-layer-list.md](../0094-widget-system-singleton-and-layer-list.md) |
| E0128 | [0128-natural-touch-ui-thread-and-release-coordinate-trace.md](../0128-natural-touch-ui-thread-and-release-coordinate-trace.md) |
| E0572 | [0572-qemu-a6400-rear-lcd-layout-on-panel.md](../0572-qemu-a6400-rear-lcd-layout-on-panel.md) |
| E0573 | [0573-qemu-a6400-rear-panel-controls.md](../0573-qemu-a6400-rear-panel-controls.md) |
| E0592 | [0592-mod-loader-command-items-usb-streaming-entry.md](../0592-mod-loader-command-items-usb-streaming-entry.md) |
| E0612 | [0612-captured-usb-receive-and-ready-gate.md](../0612-captured-usb-receive-and-ready-gate.md) |
| E0650 | [0650-qemu-virtual-media-gates.md](../0650-qemu-virtual-media-gates.md) |
| E0802 | [0802-bm-blockers-phase-a-8257-profile-live-picker-hardening.md](../0802-bm-blockers-phase-a-8257-profile-live-picker-hardening.md) |
| E0820 | [0820-qemu-pc-remote-0x9207-controls-and-remote-keypad.md](../0820-qemu-pc-remote-0x9207-controls-and-remote-keypad.md) |
| E0825 | [0825-qemu-pc-remote-keypad-v3-wheel-dial-disp-c2-and-advertised-codes.md](../0825-qemu-pc-remote-keypad-v3-wheel-dial-disp-c2-and-advertised-codes.md) |
| E8512 | [8512-libobj-o1b-input-callbacks.md](../8512-libobj-o1b-input-callbacks.md) |
| E8540 | [8540-libobj-wgtsys-layer-mouse.md](../8540-libobj-wgtsys-layer-mouse.md) |
| E9256 | [9256-cp13-hub-live-power-off-ids-and-cc-out-pointers.md](../9256-cp13-hub-live-power-off-ids-and-cc-out-pointers.md) |
| E9276 | [9276-bm74-playback-ids-and-mode-dial-input-limit.md](../9276-bm74-playback-ids-and-mode-dial-input-limit.md) |

## Inputs

Firmware: Sony's public updater, the same image as the other `8.2.5.7` receipts.

| Input | Size (B) | SHA-256 |
| --- | ---: | --- |
| `Update_ILCE6400V200.exe` (Sony public updater) | `314,230,712` | `ea460cbec5f8b62119630f0a653eeca4f4ffad887670e60c0fd9c0345e6b30a6` |
| `nflasha15_unpacked/lib/libObj.so` (`8.2.5.7`) | `20,860,436` | `60ffd2b0f31f4bc139a7c13a4f62c25cdeb6a531ad5ef35df48471e6e36e88b1` |
| `nflasha15_unpacked/lib/viewUnified2.so` (`8.2.5.7`) | `11,530,552` | `1e2867b6bff2d4fd4d3b93bacf8c7da0b9a86f266b4ba1763230e33badb6e7f2` |
| `nflasha15_unpacked/lib/libInfraRemote.so` (`8.2.5.7`, scan only) | `100,908` | `5e4685fb86497a25eaa13e4427a81a1de6c2bd4c5c3088c33166db641ff1662b` |
| captured `libObj.so` (`8.2.6.0`, cross-check only) | `20,862,756` | `e88b7e0fc61b8c98ac06c1979e6ebdd3fa8a2a49384b3fd5ffc8d06da4174ef1` |
| captured `viewUnified2.so` (`8.2.6.0`, cross-check only) | `11,530,508` | `fa534aa2160fc3e9c93119a85bdd9f1988b5f9f64b62c43fad178fabe4fa823d` |

The two `8.2.5.7` libraries have the hashes used by E8512 and E0001. The two `8.2.6.0` files come
from the contributor's local cache; their hashes are the captured files that E0612 records, so
they are the same files. No binary is included here.

Camera: one ILCE-6400 whose `/version.txt` reads `38111_03.2019052701` (the `8.2.5.7` build string
of the [WiFiSync receipt](../external-wifisync-retail-200/README.md)). A zoom lens was mounted (model
not recorded). The logger wrote nothing to the SD card, Backup or flash; the camera itself probably
recorded photos during the full presses of run 1 (not checked).

Logger: a RAM-only logging mod loaded by Mod Loader v2, file in `/tmp_bt/mods/` (tmpfs). Its source
is not part of this pull request.

| Version | Size (B) | SHA-256 | Used in |
| --- | ---: | --- | --- |
| v1 (log header `# keylog on`) | `4,928` | `7408bf89bb986e14ab13cfd58bc0128514915dba32a92d255b552c2cccec493a` | run 1 (file read back after the copy) |
| v2 (log header `# keylog2 on`) | `5,668` | `8c65d470573c50b63ff783f292981f9cef01f9dadb1e9606e288df257c34b9e0` | run 2 (file read back after the copy) and run 3 (same session, no new copy); run 4 has the v2 header, but the file hash was not recorded for that run |

Logs (kept private, not published; they hold ids, pointers, thread ids, times, touch coordinates
and the firmware build string):

| Run | Date | Log SHA-256 | Lines | Span | Gestures |
| ---: | --- | --- | ---: | --- | --- |
| 1 | 2026-12-02 | `8399c22abfa7a101c7b76806d9195aba0708c5758060daa4aba9b7faaee783ab` | 3,901 | 82.8 s, then the 192 KiB cap | each button pressed in turn, about three times; the camera moved between live view, the Sony menu and the playback screen |
| 2 | 2026-12-02 | `894ec7153dba18e078a8f79c729ace3a350a7dbf1e76b004813a71a06b1e1871` | 3,988 | 55.6 s, then the cap | two windows meant for the dials, five taps, two swipes |
| 3 | 2026-12-02 | `8fe9ae22f9d69f913e799e2f127beb664165d71d6ca81a01f861424faf35e9a4` | 3,639 | 130.5 s | Fn presses as time markers, top dial both ways, lens zoom |
| 4 | 2026-12-04 | `fd4439fa712e53a2718c0e2a14b4c56688308b64f5bc3da1ebed812c3875600b` | 1,133 | 71.6 s | rear wheel one way, then the other |

All four headers name `libObj.so` at `0x05A53000` and `WidgetSystem::sys_getInstance` at
`0x06043DA9` (`0x05A53000 + 0x5F0DA8`, Thumb bit set).

## Method

1. **Logger.** The hook sits on `EventManager::push` (`libObj.so` file `0x842598`, Thumb entry
   `0x842599`, 12-byte prologue `2de9f04184b0044602af0846`), the site E0802 and E9256 record. It
   copies the event's first words (id at `+4`), calls the original function once, returns its
   result, and only then appends `<ms> E <id> ... <thread id>` to a tmpfs file. Every event is
   passed on unchanged; v1 and v2 differ only in what they write. On every event it also calls
   `ux::wgtsys::WidgetSystem::sys_getInstance` (`0x5F0DA8`, a 24-byte getter) and logs the
   pointer-0 record (`+0x4A8`, `+0x4AC`, `+0x4B0`) when it changes.
2. **Logging limits.**
   - Both versions stop at 192 KiB. Lines for ids already seen are limited to 100 per second;
     a first sighting is always written (run 1 wrote 247 event lines in the second before
     79.05 s).
   - v2 writes the 100 ms id `0x150700c0` once, and writes an id outside `0x1501`–`0x1506` at
     most 24 times (written or dropped), then only counts it.
   - v2 tracks 128 ids. Once that table is full, every occurrence of an id first seen afterwards
     counts as a first sighting and is written. The table filled at 12.3 s in run 2, 85.5 s in
     run 3 and 42.9 s in run 4 (after the wheel windows).
   - Counts below are written lines. Where the drop counter rose in a gesture's window, or a cap
     applied, the count is marked "at least".
3. **Gestures.** The contributor followed a written list, one control at a time, with pauses; in
   run 3, Fn presses separated the gestures. Each id was assigned to a control by its time window,
   then checked against the firmware tables (step 4). Run 4 was only the rear wheel.
4. **Firmware tables, read as data.**
   - `libObj.so` holds 620 `{u32 local code, u32 name}` pairs at file `0x13E18CC`–`0x13E2C2B`
     (for example `{0x00000002, "KEY_TACT_POWER"}` first, `{0x1A00002E, "KEY_REMOTE_FORMAT"}` at
     `0x13E2B8C`). Some codes carry two names (`0x1F1` is `KEY_TACT_LOCK` and `KEY_RELEASE_LOCK`).
   - `viewUnified2.so` holds the `{local code, event base, 0x7FFFFFFE}` key-list entries that E0612
     describes; 306 of them have a `0x15xxxxxx` base. Joining the two gives the codes and names
     behind each base.
   - Most bases are shared by several codes: the body button (`KEY_TACT_*`) and LANC, CEC,
     multi-terminal (`KEY_UM_CONNECTOR_*`), vertical-grip or Bluetooth remote codes. The tables
     below name the `KEY_TACT_*` member, the body button that was pressed.
   - The same scan of the captured `8.2.6.0` `viewUnified2.so` gives the same base for every code
     in the tables below.
5. **Code read.** `getMousePosInFramebuffer` (`0x5F1090`) was disassembled to check the record
   offsets on `8.2.5.7`. `InputService::callback_dial_signed_speed` and `callback_tp` are taken
   from E8512, not re-read.

## Observations

### 1. Buttons (physical, run 1)

Press = base + 2, release = base + 1 for every button. "Key-list entry" is the `viewUnified2.so`
file offset of the `{code, base, 0x7FFFFFFE}` entry for the `KEY_TACT_*` code; "Name" is the
`libObj.so` name of that code.

| Button | Press | Release | Presses logged | Base | Name (local code) | Key-list entry | Earlier record |
| --- | --- | --- | ---: | --- | --- | --- | --- |
| Up | `0x15010062` | `0x15010061` | 3 | `0x15010060` | `KEY_TACT_UP` (`0x003`) | `0x9527C4` | E9256 (QEMU) |
| Down | `0x15010072` | `0x15010071` | at least 2 | `0x15010070` | `KEY_TACT_DOWN` (`0x030`) | `0x9527D0` | E9256 (QEMU) |
| Left | `0x15010092` | `0x15010091` | 3 | `0x15010090` | `KEY_TACT_LEFT` (`0x015`) | `0x9527E8` | E9256 (QEMU) |
| Right | `0x15010082` | `0x15010081` | 3 | `0x15010080` | `KEY_TACT_RIGHT` (`0x1AF`) | `0x9527DC` | E9256 (QEMU) |
| Centre | `0x15010052` | `0x15010051` | at least 2 | `0x15010050` | `KEY_TACT_ENTER` (`0x1AC`) | `0x9529E8` | E9256 (QEMU) |
| MENU | `0x15010102` | `0x15010101` | 1 | `0x15010100` | `KEY_TACT_MENU` (`0x1AB`) | `0x952B44` | E9256 (QEMU), E0592 |
| Fn | `0x15010112` | `0x15010111` | 3 | `0x15010110` | `KEY_TACT_FN` (`0x7095`) | `0x9536D0` | none found |
| AEL button, lever at AEL | `0x15010132` | `0x15010131` | 3 | `0x15010130` | `KEY_TACT_AEL` / `KEY_RELEASE_AEL` (`0x7090`) | `0x952B5C`, `0x952B68` | E0573 (QEMU) |
| C1 | `0x150102b2` and `0x15010322` | `0x150102b1` and `0x15010321` | 3 | `0x150102b0`, `0x15010320` | `KEY_TACT_CUSTOM` (`0x066`) | `0x9532D0`, `0x9532DC` | none found |
| C2 (trash) | `0x150100f2` | `0x150100f1` | 3 | `0x150100f0` | `KEY_TACT_DELETE` (`0x1F8`) | `0x953324` | none found |
| Playback | `0x150100e2` | `0x150100e1` | at least 3 | `0x150100e0` | `KEY_TACT_PLAY` (`0x1F7`) | `0x9536C4` | E9276 (QEMU) |
| Shutter half press | `0x15010022`, `0x15010242`, `0x150102a2` | `0x15010021`, `0x15010241`, `0x150102a1` | at least 6 | `0x15010020`, `0x15010240`, `0x150102a0` | `KEY_TACT_LOCK` / `KEY_RELEASE_LOCK` (`0x1F1`) | `0x952B08`, `0x952B14`, `0x952B20` | Live Picker `KEY_S1_PRESS` (first id only) |
| Shutter full press | `0x15010032` | `0x15010031` | at least 3 | `0x15010030` | `KEY_TACT_CAP` / `KEY_RELEASE_CAP` (`0x0A7`) | `0x952AE4`, `0x952B2C` | E0650 (QEMU) |

- A button pushes one id per distinct base of its local code: two for C1, three for the half
  press, one for AEL and the full press (their two entries share one base). C1's two ids came
  within 3 ms of each other, the half press's three within 1 to 33 ms.
- The half-press row logged 6 presses and 5 releases before the log filled; the 3 full presses
  were made while a half press was held.
- "At least": the drop counter rose by 129 during the Down window (10.3–14.3 s), by 146 during the
  Centre window (18.5–20.5 s), by 189 and 343 around the Playback presses (71.7–75.7 s), and by 373
  then 58 during the half and full presses (78.1–82.1 s). Up, Left, Right, MENU, Fn, AEL, C1 and C2
  had no drop in their windows.
- AEL route: in E0573 (QEMU, captured `8.2.6.0`) the AF/MF-AEL button reaches the input service as
  `0x15010340` (the `viewUnified2.so` base of `KEY_OTHER_VER_GRIP_AEL_AFMF`, local code `0x70DC`),
  and a `viewUnified2.so` branch at `+0x2BD172` turns it into `0x15010122` or `0x15010132` by lever
  position. Run 1 logged only `0x15010132` / `0x15010131` at the push; the `KEY_TACT_AEL` row is a
  match by base and name, not the route the button takes.
- Across the four logs, no `0x1501xxxx` id ended in a digit other than `1` or `2`, except
  `0x150102d0` (section 5 and inference 3).
- "None found": `git grep -i` over the whole tree at `e1c78c3bb` finds none of `0x15010112`,
  `0x150102b2`, `0x15010322`, `0x15010242`, `0x150102a2`, `0x1507003a`, `0x1507003b`, `0x1507004a`,
  `0x1507004b` or the release ids of the five buttons. `0x150100f2` appears once, in
  `tools/native_camera/zve10/menu_touch_full.c`, which labels it Fn for the ZV-E10; on this
  ILCE-6400 it is C2.

### 2. Command dials (physical, runs 3 and 4)

| Control | Ids | Lines logged | Run | Notes |
| --- | --- | ---: | ---: | --- |
| Top command dial (right of the mode dial) | `0x1507003a`, then `0x1507003b` | 7, then 6 | 3 | `0x1507003a` between the Fn markers at 96.7 s and 107.9 s, `0x1507003b` after the 107.9 s marker. Direction of each not recorded. |
| Rear control wheel (ring around the four-way buttons) | `0x1507004a`, then `0x1507004b` | at least 22, then at least 24 | 4 | The contributor's account: turned "to the right" first. The drop counter (all ids) rose by 151 between 4.0 s and 6.0 s, inside the first window; the second id reached the 24-line cap. |

- Neither `0x150701ca` nor `0x150701cb` (from the `KEY_OTHER_WHEEL` base of the list at
  `0x95364C` below) and no `0x1504xxxa`/`b` id appears in the four logs; run 1 and run 2 contain no
  `0x15070030`–`0x1507004f` id.
- E8512 decodes `InputService::callback_dial_signed_speed` (`0x3D1CF4`): it pushes base + `0xa` for
  a positive delta and base + `0xb` for a negative one. So the bases are `0x15070030` (top dial)
  and `0x15070040` (rear wheel).
- `viewUnified2.so` has three alternative wheel lists (same offsets in `8.2.6.0`):

  | Key-list entries | `KEY_OTHER_WHEEL` (`0x10000016`) | `KEY_OTHER_WHEEL2` (`0x10000017`) | `KEY_OTHER_RING` (`0x10000013`) |
  | --- | --- | --- | --- |
  | `0x953574`, `0x953580` | `0x15070030` | `0x15070040` | not in this list |
  | `0x95364C`, `0x953658`, `0x953664` | `0x150701c0` | `0x15070030` | `0x15070040` |
  | `0x9536A0`, `0x9536AC` | `0x15070040` | `0x15070030` | not in this list |

- The vertical-grip wheels use the same two bases (`0x95247C`: `KEY_OTHER_VER_GRIP_WHEEL` →
  `0x15070030`; `0x952488`: `KEY_OTHER_VER_GRIP_WHEEL2` → `0x15070040`). The selector that picks
  one wheel list at run time was not re-derived here.

### 3. Touch panel (physical, run 2)

Each contact pushed `0x15070320` then `0x17005004` (same thread, within 2 ms) when the finger
landed, and `0x15070320` then `0x17005005` when it lifted.

| Gesture | Down ids at (ms) | First contact point | Last contact point | Up ids at (ms) | State word read 0 at (ms) |
| --- | --- | --- | --- | --- | --- |
| Tap 1 | 34318, 34319 | (60, 58) | (60, 58) | 34427, 34428 | 34477 |
| Tap 2 | 35818, 35818 | (571, 454) | (574, 441) | 35956, 35956 | 36096 |
| Tap 3 | 43712, 43714 | (313, 240) | (313, 240) | 43826, 43826 | 43828 |
| Tap 4 | 46919, 46919 | (62, 426) | (62, 426) | 47048, 47048 | 47053 |
| Tap 5 | 48329, 48329 | (569, 48) | (571, 46) | 48476, 48477 | 48637 |
| Swipe 1 | 53540, 53540 | (75, 242) | (601, 251) | 54933, 54933 | 54936 |
| Swipe 2 | 55257, 55257 | (85, 216) | (273, 238) when the log filled | not logged | not logged |

- `0x17005004` (7 lines) and `0x17005005` (6 lines) appear in no other window of the four logs.
  E8512 shows `callback_tp` choosing one of them by a class value; this run shows which one is the
  touch-down.
- One more `0x15070320` came during swipe 1 (54549 ms) without a `0x170050xx` id.
- Points are the halfword pair at `WidgetSystem + 0x4A8` / `+0x4AA` of pointer record 0. Over 40
  contact samples, x stayed in 60–601 and y in 46–454, consistent with the 640 × 480 OSD that E0572
  records and the 640 × 480 grid that E0825 uses for the AF point. The panel edges were not
  touched, so the full range is not measured. x grew during the left-to-right swipe; the
  contributor's account puts (60, 58) at the top left.
- Record order on `8.2.5.7`, read against the E8540 layout: at two of the seven touch-downs
  (35830 ms and 48342 ms) the logger saw the `+0x4AC` pair (the `postMouseMove` dedup position)
  hold the point before `+0x4A8` and bit 0 of `+0x4B0` did; at the other five all three changed
  between two events. At each of the six logged lifts, the `+0x4AC` pair went back to `32767`
  (`0x7FFF`) while the state was still 1, then the state word read 0, then the `+0x4A8` pair read
  `32767` at an event 1 to 13 ms later.
- The push ids came first: the first event at which the logger saw the state word set was 9 to 45
  ms after `0x17005004`, and the first at which it read 0 was 2 to 160 ms after `0x17005005`. A
  mod that reads the record inside the `0x17005004` push sees the old point.
- `getMousePosInFramebuffer` on `8.2.5.7` (`0x5F1090`) computes `instance + 0x14 * index` and
  loads `ldrh.w r1, [r0, #0x4a8]` and `ldrh.w r0, [r0, #0x4aa]`, the offsets E0094 read on the live
  body.

### 4. Ids that accompany an input (physical)

None of the 306 `viewUnified2.so` key-list entries with a `0x15` base uses `0x15070010`,
`0x15070190`, `0x15070230`, `0x15070300` or `0x15070320` as its base.

| Id | Seen with (same thread, within 2 ms) | Not seen with |
| --- | --- | --- |
| `0x15070320` | every logged press of Up, Down, Left, Right, Centre, Fn, AEL, C1, C2 (25 of 25, run 1, each also with `0x15070190`); every logged top-dial event (13 of 13, run 3); every logged rear-wheel `0x1507004a` (22 of 22, run 4); touch down and up | MENU, Playback, half and full press (run 1) |
| `0x15070010` with `0x15070190` | MENU press (1 of 1), Playback press (2 of 3), half press (3 of 6) in run 1 | the 25 presses in the row above |
| `0x15070230` | each full press (3 of 3, run 1) | |

- For `0x1507004b` (run 4) no companion line was logged. `0x15070190` and `0x15070320` had 22
  written lines each by then, the 24-line cap counts dropped lines too, and the logger's own
  counter of `0x15070190` rose from 27 to 60 between 10.3 s and 14.3 s while no line for it was
  written. So the cap probably hid them; not proven for `0x15070320`, which has no such counter.
- `0x15070300`, from another thread, followed many inputs; it was not analysed.
- E9276 calls `0x15070010`, `0x15070190`, `0x15070300` generic UI ids in QEMU Playback windows;
  run 1 shows the first two with MENU and Playback on a real body too.

### 5. Other names from the tables (offline)

| Base | Names sharing the base (local code) | Key-list entries | Use |
| --- | --- | --- | --- |
| `0x15010010` | `KEY_TACT_POWER` (`0x002`), `KEY_BLUETOOTH_LOWENERGY_POWER` (`0x1C000003`), `SLIKEY_SLI_POWER_OFF` (`0x1D2`) | `0x952AF0`, `0x952AFC`, `0x952C28` | E9256's power-lever id `0x15010012` is this base + 2; which of the three codes produces it is not established (`SLIKEY_SLI_POWER_OFF` would fit a lever with no release id) |
| `0x15010120` | `KEY_TACT_AF_MF` (`0x7091`), `KEY_OTHER_VER_GRIP_AF_MF` (`0x709C`) | `0x952B50`, `0x952D6C` | E0573's other lever position, `0x15010122` / `0x15010121` |
| `0x15010040` | `KEY_TACT_STARTSTOP` (`0x1F0`), `KEY_LANC_STARTSTOP`, `KEY_BLUETOOTH_LOWENERGY_STARTSTOP` | `0x952B38`, `0x953264`, `0x953480` | MOVIE; the [2026-11-19 firmware qualification](../mods/2026-11-19-firmware-qualification.md) saw `0x15010042` / `0x15010041` in QEMU |
| `0x15070050` | `KEY_POS_MODE_DIAL` (`0x7025`) | `0x953694` | see inference 2 |
| `0x150102d0` | `KEY_LENS_ZOOM_RING` (`0x12000005`) | `0x952A30` | see inference 3 |
| `0x15050050` | `KEY_LENS_OPE_PARTS_STATUS` (`0x70C0`) | `0x952C70` | see inference 3 |
| `0x150700c0` | `KEY_DIGITALLEVEL_ANGLE` (`0x18000001`) | `0x952880` | see inference 4 |

- A second arrow list (`0x9534D4`–`0x9534F8`) swaps the bases: Up → `0x15010070`, Down →
  `0x15010060`, Right → `0x15010090`, Left → `0x15010080`. Run 1 (live view) matches the first
  list (`0x9527C4`–`0x9527E8`). When the second list is registered is not known.
- Fn local code: in the `8.2.5.7` table, `0x7095` is `KEY_TACT_FN` and `0x7096` is
  `KEY_TACT_PREVIEW`. The captured `8.2.6.0` `libObj.so` gives the same pairs (at `0x13E266C` and
  `0x13E2674`), so this is not a build difference. E0084 (section 3.4) and
  `research/legacy/cxd90045_hle_emulator.py` name `0x7096` `KEY_TACT_FN`; E0573 and
  `research/zve10/docs/hardware/data/sony-key-names.json` (a ZV-E10 `libObj.so`) use `0x7095`.

### 6. Remote key `0x1A00002E` is `KEY_REMOTE_FORMAT` (offline)

- The `libObj.so` table pairs `0x1A00002E` with `KEY_REMOTE_FORMAT` (entry `0x13E2B8C`; `0x13E34CC`
  in the captured `8.2.6.0` file). Its neighbours are `0x1A00002D`
  `KEY_REMOTE_TRANSFER_CAPTURE_MODE`, `0x1A00002F` `KEY_REMOTE_STEP_FOCUS_NEAR` and `0x1A000030`
  `KEY_REMOTE_STEP_FOCUS_FAR`.
- It is the only 4-byte-aligned `0x1A00002E` word in `libObj.so`. `viewUnified2.so` has key-list
  entries for 32 `0x1A0000xx` codes, not for this one. `libInfraRemote.so` does not contain the
  word. Its consumer was not located.
- E0820 already keeps `KEY_REMOTE_FORMAT` (`0x2E`) out of the Remote Keypad table. The code was
  never sent in this work; its effect is unknown. By its name it could request a card format.

## Inferences

1. **Clockwise.** E0825 records, in QEMU, a positive delta (`+24`) for one clockwise notch of the
   control wheel (`0x10000016`), and E8512 maps a positive delta to base + `0xa`. If the camera
   behaves the same, `0x1507004a` is a clockwise notch of the rear wheel. That would agree with the
   contributor's account of turning it "to the right" first, if "right" meant clockwise; the word
   does not define a direction on a ring. The top dial would follow the same rule. Not observed.
2. **Mode dial.** In run 2 the contributor turned a dial in the two windows meant for the command
   dials, but later said he had not turned a rear wheel. Those windows (11.4–17.6 s and
   23.0–30.0 s) hold 9 written lines of `0x15070050`, each with `0x15070010`; the run's OFF
   histogram counts 10 for the whole run, including after the log filled. Run 3 holds 9 more at
   84.9–95.3 s, while the logger counted about 3,350 pushes between 83.2 s and 95.3 s against 21 in
   the two seconds before. `0x15070050` is the `KEY_POS_MODE_DIAL` base, and `callback_mode_dial`
   pushes the base unchanged (E8512), so these are probably mode-dial events. The mode dial was not
   identified at the time.
3. **Lens zoom ring.** Run 3 holds 84 events `0x150102d0` on one thread, in two streams
   (113.5–115.3 s and 116.0–121.1 s, about 12 per second), with six `0x15050052` / `0x15050051`
   pairs on another thread, where the contributor reports zooming in and then out with the lens.
   The bases are `KEY_LENS_ZOOM_RING` and `KEY_LENS_OPE_PARTS_STATUS`, so this is probably the zoom
   ring. The two directions carry the same id.
4. **The 100 ms id.** `0x150700c0` came at a median interval of 100 ms in run 1 (513 lines, 76 % of
   intervals in 90–110 ms) and is the `KEY_DIGITALLEVEL_ANGLE` base: probably the level sensor.
5. **Wheel list.** With the rear wheel as `KEY_OTHER_WHEEL` (as E0825 has it in QEMU) and the top
   dial as `KEY_OTHER_WHEEL2`, only the list at `0x9536A0` gives the observed bases.

## Relation to existing records

- Confirms on a physical body: E9256 (arrows, Centre, MENU in a QEMU media boot), E0573 (AEL lever
  position, QEMU), E9276 (Playback key pair, QEMU), E0650 (full press, QEMU).
- Confirms on a second physical body, running `8.2.5.7`: the pointer-record offsets of E0094,
  E0128 and E8540.
- Adds a base to E9256's raw lever id `0x15010012` (section 5) and shows which of E8512's
  `0x17005004` / `0x17005005` is touch down and which is lift.
- Disagrees with E0084 on the Fn local code (section 5).
- Ids are per body: `tools/native_camera/zve10/menu_touch_full.c` labels `0x15010042` Enter and
  `0x150100f2` Fn for the ZV-E10. On this ILCE-6400, `0x150100f2` is C2, and the `8.2.5.7` tables
  and the QEMU firmware qualification put `0x15010042` on MOVIE. This record does not test the
  ZV-E10.

## Not established

- Which physical direction gives `0x1507003a` and which gives `0x1507004a` (inference 1 only).
- How many notches one dial event carries: the logger did not read the event's parameters (E8512:
  key `0x1b` = absolute delta), and the notches turned were not counted.
- Exact event totals for the rear wheel and five buttons (lower bounds only) and the release of the
  last swipe.
- MENU held, the AF/MF lever position, MOVIE, the power lever, the mode dial and the zoom ring as
  physically identified gestures (section 5 and inferences 2–3).
- Any `8.2.6.0` or other-body physical observation; the `8.2.6.0` result is a table comparison
  only.
- The effect of `0x1A00002E`.

## Reproduce

Offline tables, from the repository root, with the updater unpacked as in the
[WiFiSync receipt](../external-wifisync-retail-200/README.md#reproduce):

```bash
LIB=firmware/extracted_a6400/firmware.tar_unpacked/0700_part_image/dev/nflasha15_unpacked/lib
python -m tools.research.elf_symbols $LIB/libObj.so \
  | grep -E 'EventManager4push|WidgetSystem15sys_getInstance|getMousePosInFramebuffer|callback_dial_signed_speed|callback_tp'
# expect ldrh.w ... #0x4a8 and ldrh.w ... #0x4aa
python -m tools.research.bl_disasm dis 0x005F1090 0x22 --file $LIB/libObj.so --base 0
python - "$LIB/" <<'EOF' > key-lists-8257.txt
import struct, sys
LIB = sys.argv[1]
obj = open(LIB + "libObj.so", "rb").read()
vu = open(LIB + "viewUnified2.so", "rb").read()
names = {}
for o in range(0x13E18CC, 0x13E2C2C, 8):                  # 620 {u32 code, u32 name} pairs
    code, ptr = struct.unpack_from("<II", obj, o)
    names.setdefault(code, []).append(obj[ptr:obj.index(b"\0", ptr)].decode().strip())
words = struct.unpack_from("<%dI" % (len(vu) // 4), vu)
for i in range(len(words) - 2):                            # {local code, event base, 0x7FFFFFFE}
    if words[i + 2] == 0x7FFFFFFE and words[i + 1] >> 24 == 0x15:
        name = "/".join(names.get(words[i], ["?"]))
        print(f"{4 * i:#09x} {words[i]:#010x} -> {words[i + 1]:#010x} {name}")
fmt = struct.pack("<I", 0x1A00002E)
hits, i = [], obj.find(fmt)
while i != -1:
    if i % 4 == 0:
        hits.append(hex(i))
    i = obj.find(fmt, i + 1)
print("0x1a00002e", names[0x1A00002E], hits)
EOF
wc -l key-lists-8257.txt                               # 307 (306 entries + the last line)
grep -E 'KEY_TACT_(FN|DELETE|CUSTOM|LOCK)|KEY_OTHER_WHEEL2?$|0x1a00002e' key-lists-8257.txt
grep -- '-> 0x15010010 ' key-lists-8257.txt            # the three codes sharing the power base
```

Expected lines include:

```text
0x09532d0 0x00000066 -> 0x150102b0 KEY_TACT_CUSTOM
0x09532dc 0x00000066 -> 0x15010320 KEY_TACT_CUSTOM
0x0953324 0x000001f8 -> 0x150100f0 KEY_TACT_DELETE
0x09536a0 0x10000017 -> 0x15070030 KEY_OTHER_WHEEL2
0x09536ac 0x10000016 -> 0x15070040 KEY_OTHER_WHEEL
0x09536d0 0x00007095 -> 0x15010110 KEY_TACT_FN
0x1a00002e ['KEY_REMOTE_FORMAT'] ['0x13e2b8c']
0x0952af0 0x00000002 -> 0x15010010 KEY_TACT_POWER
0x0952afc 0x1c000003 -> 0x15010010 KEY_BLUETOOTH_LOWENERGY_POWER
0x0952c28 0x000001d2 -> 0x15010010 SLIKEY_SLI_POWER_OFF
```

Physical part: any pass-through hook on `EventManager::push` (`libObj.so` `0x842598` on `8.2.5.7`)
that copies word `+4` of the event before calling the original, plus a read of pointer record 0 at
`sys_getInstance() + 0x4A8` on each event, is enough to repeat these runs. Press one control at a
time with pauses; for the dials, count notches and read parameter `0x1b` to close the open points
above.

## Boundaries

- One body, one firmware build (`8.2.5.7`). The camera was in live view, the Sony menu or (after
  the Playback presses of run 1) the playback screen.
- The logs are not published: they are private receipts of the contributor's camera. Counts,
  times and the short id lists above are taken from them.
- No proprietary binary, raw log or logger source is included.
