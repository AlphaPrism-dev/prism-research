# E2400014 - libObj.so O1C: ten label, panel, icon loop, balloon and image exports replayed

Date: 2026-12-24

Offline Unicorn replay of packaged ILCE-6400 2.00 updater files. No camera, USB, network or live memory capture was
used. Ten exports of libObj.so move to `SPEC_READY`: 7 from `LOCATED` and 3 from `DECOMPILED`.

| Part | Before | After |
| --- | ---: | ---: |
| O1C | 97.90 % | 99.22 % |
| Exported C++ API | 96.03 % | 96.38 % |
| Overall libObj.so | 96.95 % | 97.02 % |

## Inputs and command

The inputs are those of [E3700010](3700010-viewunified2-pas-widget-replay.md).

```
python -m tools.research.libobj_widget_steps_replay --evidence E2400014 --write    # replay, ledger, shard
python -m tools.research.libobj_widget_steps_replay --evidence E2400014 --replay   # replay, compare with ledger
python -m tools.research.libobj_widget_steps_replay --evidence E2400014 --check    # no firmware needed
```

Ledger: [`label-panel-balloon-replay.json`](../libobj-map/label-panel-balloon-replay.json). It lists every address, the case count, and the bytes of each
export that no case executed.

## Observed

- `GEN_Label`: `stopBlink` removes the timer at `+0x160`, asks for full opacity and clears the halfword `+0x15C`.
  `setSize` stores the size at `+0x164`, sizes the text and reads backup item `0x1070CC7`. `setAutoHScroll` does
  nothing for an unchanged switch (`+0x370`).
- `GEN_Panel`: `setColor` colours rectangle 0 of the sprite at `+0x15C`, `setEdgeColor` rectangles 1 to 4 until one is
  refused.
- `GEN_IconLoop::setImage` gives both icons the image, takes the image's size and returns to shift 0.
- `GEN_Balloon` and `GEN_IconBalloon::setBalloonPointWorldPos` store the point. A visible balloon with a size is then
  placed so that its tail points there.
- `GEN_CacheInsImg::setReadingImageCenter` and `setErrorImageCenter` both call virtual function `0x128`.

## Replay

- All widgets and objects come from their original constructors. No Sony function was replaced.
- 208 of 208 cases passed.
- The harness runs the listed steps one by one from the same state with the original routines, undoes them, and runs the
  export. The export must make the same calls in the same order with the same arguments. All writable library memory and
  the heap must match byte for byte, without the stack.
- One rule made wrong on purpose, `stopBlink` without clearing `+0x15C`, passed at first, because the field was already 0 in
  every start state. A state with another value was added and the rule was then rejected.

## Assumptions and limits

- The rules cover how the exports use other routines, not what these routines do inside.
- The stand-ins of [E3700007](3700007-viewunified2-playback-icon-replay.md) apply. Nothing was drawn, and how this looks on the camera was not established.
- The harness wrote the blink and scroll fields of the label and the size and mode of the balloons.
- Not run: the backup flag branch of `GEN_Label::setSize`.
