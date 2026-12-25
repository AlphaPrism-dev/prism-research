# E2400016 - libObj.so O1B: eight open and switch exports of WidgetLayouter replayed

Date: 2026-12-24

Offline Unicorn replay of packaged ILCE-6400 2.00 updater files. No camera, USB, network or live memory capture was
used. Eight exports of libObj.so move to `SPEC_READY`: 8 from `DECOMPILED`.

| Part | Before | After |
| --- | ---: | ---: |
| O1B | 96.75 % | 97.52 % |
| Exported C++ API | 96.50 % | 96.67 % |
| Overall libObj.so | 97.05 % | 97.08 % |

## Inputs and command

The inputs are those of [E3700010](3700010-viewunified2-pas-widget-replay.md).

This record adds three screen files of the updater, from `0700_part_image/dev/nflasha15_unpacked/share/app`:

| File | SHA-256 |
| --- | --- |
| `viewGlobalMenu.uxc` | `3e711d9051b499475b2faa1f82b1a27a5c333a29b8dd43ec1b89d66f08857ae6` |
| `LayoutMaster_Menu.uxc` | `2979f6a373bd63757ce587fef1e2e7c35406874cd76539d6712b426cb9efe484` |
| `viewmovierecpatch.uxc` | `49e3f8c94ae13efc2c0787a5a029149de3f188fd103fe61d4e2749009ac516b3` |

```
python -m tools.research.libobj_layout_replay --evidence E2400016 --write    # replay, ledger, shard
python -m tools.research.libobj_layout_replay --evidence E2400016 --replay   # replay, compare with ledger
python -m tools.research.libobj_layout_replay --evidence E2400016 --check    # no firmware needed
```

Ledger: [`layout-open-replay.json`](../libobj-map/layout-open-replay.json). It lists every address, the case count, and the bytes of each
export that no case executed.

## Observed

### Original screens open without a camera

The original start-up routines run first: `libObj+0x5CB701` for the layout system, `viewUnified2+0x39AE81`, `0x39B169` and
`0x3A66D5` for the widget and animation classes, and the constructors of the utility manager (`libObj+0x3FDA39`), the backup
manager (`0x41871D`) and the look manager. After that `openFirst` builds complete screens of the camera from the updater's
own files. A search over all group functions in the offset table of viewUnified2.so opened 58 layouts with up to 77 widgets.
The cases use three layouts of the menu group `0xB5938F55` and one of the movie group `0xE69EF748`.

### The exports

All eight are entry points for two routines. They name a place in the order of the open layouts of a layer.

| Export | Place | Routine | Reported lines |
| --- | ---: | ---: | --- |
| `openFirst(layer, group, layout, trigger, parts)` | 0 | `0x5C753C` | 0xA8 |
| `openLast(...)` | 1 | `0x5C753C` | 0xAF |
| `openAfter(layer, group, layout, other group, other layout, trigger, parts)` | 2 | `0x5C753C` | 0xBD |
| `openBefore(...)` | 3 | `0x5C753C` | 0xB6 |
| `switchFirst(layer, group, layout, old group, old layout, trigger, parts, old trigger, old parts)` | 0 | `0x5C73A8` | 0xE7, 0xE8 |
| `switchLast(...)` | 1 | `0x5C73A8` | 0xEF, 0xF0 |
| `switchAfter(...)` | 2 | `0x5C73A8` | 0xFF, 0x100 |
| `switchBefore(...)` | 3 | `0x5C73A8` | 0xF7, 0xF8 |

Each gets the layouter from `0x5CA2A0`, calls the routine, hands the result to the error report `0x5C7D10` and returns it. A
switch reports twice, for the new and for the old layout.

Result 11 does not mean that the layout stayed closed. It is open, but it has no opening animation with the given trigger.
Result 3 means that the group has no layout with this number.

## Replay

- All widgets and objects come from their original constructors. No Sony function was replaced.
- 220 of 220 cases passed.
- The harness runs the listed steps one by one from the same state with the original routines, undoes them, and runs the
  export. The export must make the same calls in the same order with the same arguments. All writable library memory and
  the heap must match byte for byte, without the stack.
- The cases open known and unknown layouts on both original layers, with none or two menus open before, next to an open, a
  closed and an unknown layout, and with two triggers. Every byte of the eight exports was executed.
- As in E3700013, a call that the rule does not list fails the case.
- Three rules were made wrong on purpose (wrong place, wrong line, second report left out). All were rejected.

## Assumptions and limits

- The rules cover how the exports use other routines, not what these routines do inside.
- The stand-ins of [E3700007](3700007-viewunified2-playback-icon-replay.md) apply. Nothing was drawn, and how this looks on the camera was not established.
- New stand-ins: the request to be told about backup messages is accepted, but none arrive; the log service of the camera
  does not run, so its message queue does not exist. The harness also links the error variable of libpthread.so to that of
  libc, as the program loader does.
- A layer number that does not exist was not tested further, because the original code reads address 0x18 there.
- None of the cases played an animation.
