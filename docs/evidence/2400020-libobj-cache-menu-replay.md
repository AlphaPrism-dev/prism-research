# E2400020 - libObj.so O1C: five cached image, menu loading and destructor exports replayed

Date: 2026-12-24

Offline Unicorn replay of packaged ILCE-6400 2.00 updater files. No camera, USB, network or live memory capture was
used. Five exports of libObj.so move to `SPEC_READY`: 1 from `LOCATED` and 4 from `DECOMPILED`.

| Part | Before | After |
| --- | ---: | ---: |
| O1C | 99.22 % | 99.69 % |
| Exported C++ API | 97.13 % | 97.26 % |
| Overall libObj.so | 97.18 % | 97.21 % |

## Inputs and command

The inputs are those of [E3700010](3700010-viewunified2-pas-widget-replay.md).

```
python -m tools.research.libobj_cache_menu_replay --evidence E2400020 --write    # replay, ledger, shard
python -m tools.research.libobj_cache_menu_replay --evidence E2400020 --replay   # replay, compare with ledger
python -m tools.research.libobj_cache_menu_replay --evidence E2400020 --check    # no firmware needed
```

Ledger: [`cache-menu-replay.json`](../libobj-map/cache-menu-replay.json). It lists every address, the case count, and the bytes of each
export that no case executed.

## Observed

- `GEN_CacheInsImg::setCacheIns(message)` replaces the stored message at `+0x1FC` by a copy and lets the widget read the copy
  through virtual functions `0x158`, `0x154` and `0x150`. The last answer goes to `0x403C96`, which keeps a second copy at `+0x200`
  for messages of category 0x6010 with number 0x3001. Without a message it does nothing.
- `GEN_CacheInsImg::setImage()` asks virtual function `0x14C` for the image of the stored message and shows it with `0x4043EC`.
- `CmnViewMenuData::initMenuData(table, exclusive)` stores the table at `+0x04`, drops what an earlier menu left at `+0x14` and `+0x2C`,
  prepares the items (`0x40D734`) and links them (`0x40CBC8`). Without a table the result is 0.
- `GEN_Calendar::~GEN_Calendar()` puts the table of its own class back, gives up the array at `+0x734` and the objects at `+0x754`,
  `+0x758`, `+0x75C` and `+0x760`, and then takes its list, the icon at `+0x514`, the grid at `+0x160` and the class below apart.
- `GEN_CacheInsBase::~GEN_CacheInsBase()` does the same for `+0x16C`, `+0x170`, `+0x174`, the block at `+0x17C` and `+0x178`.

## Replay

- All widgets and objects come from their original constructors. No Sony function was replaced.
- 33 of 33 cases passed.
- The harness runs the listed steps one by one from the same state with the original routines, undoes them, and runs the
  export. The export must make the same calls in the same order with the same arguments. All writable library memory and
  the heap must match byte for byte, without the stack.
- The menu cases load each of the three tables of E3700018 fresh and after each other one. The destructors ran on empty widgets
  and on widgets that own objects.
- As in E3700013, a call that the rule does not list fails the case. The release of the array at `+0x734` may be left out.
- Four rules were made wrong on purpose (other order, field not cleared, second copy left out, old menu not dropped). All
  were rejected where the change makes a difference.

## Assumptions and limits

- The rules cover how the exports use other routines, not what these routines do inside.
- The stand-ins of [E3700007](3700007-viewunified2-playback-icon-replay.md) apply. Nothing was drawn, and how this looks on the camera was not established.
- The messages and the owned objects were made by the harness with original constructors. No cached image was shown, because
  the messages carry none.
- Not run: the clean-up after a C++ exception.
