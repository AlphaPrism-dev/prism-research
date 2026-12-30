# E3700005 - viewUnified2.so V1A: six ViewBaseProduct highlight, wait and trigger exports replayed

Date: 2026-12-24

Offline Unicorn replay of packaged ILCE-6400 2.00 updater files. No camera, USB, network or live memory capture was
used. Six exports of viewUnified2.so move to `SPEC_READY`: 6 from `DECOMPILED`.

| Part | Before | After |
| --- | ---: | ---: |
| V1A | 95.22 % | 96.47 % |
| Exported C++ API | 97.69 % | 97.81 % |
| Overall viewUnified2.so | 97.61 % | 97.63 % |

## Inputs and command

The inputs are those of [E3700003](3700003-viewunified2-orientation-af-setters-and-resets-replay.md).

```
python -m tools.research.viewunified2_view_widget_replay --evidence E3700005 --write    # replay, ledger, shard
python -m tools.research.viewunified2_view_widget_replay --evidence E3700005 --replay   # replay, compare with ledger
python -m tools.research.viewunified2_view_widget_replay --evidence E3700005 --check    # no firmware needed
```

Ledger: [`view-highlight-replay.json`](../viewunified2-map/view-highlight-replay.json). It lists every address, the case count, and the bytes of each
export that no case executed.

## Observed

### Highlighted item of a view

A `ViewBaseProduct` keeps its surface number at `+0x120`. Three exports pass it to the
`HighlightManager` object, which has one 0x20-byte slot per surface at `[+0x18]` and a table of 150
items of 0x2C bytes at `[+8]`. The highlighted item is a pair of words at slot `+8` and `+0xC`.

- `GetHighlightPos(a, b)` copies the pair to the two pointers.
- `SetHighlightPos(a, b)` empties the item table and looks for the pair. If it is found, it becomes the
  slot's pair, its index goes to manager `+0x10`, and slot byte `+0x14` and word `+0x18` become 0.
  Otherwise the slot stays as it was.
- `UpdateHighlightInfo()` clears slot `+0x14` and `+0x18`, empties the table and looks for the slot's own
  pair. If it is missing, the slot gets the "no item" pair (`0x02E78155`, -1), and manager `+0x10` gets
  the index of the item whose centre is nearest to (0, 0), or -1 for an empty table.

Both rules hold for a slot without an open screen layout. With an open layout the table is filled from
it; that path was not replayed.

### Other view calls

- `WaitForComp(a, b, function, argument)` appends a 16-byte record of its four arguments to the list at
  `[+0x138]`, unless an equal record is there. A full list moves to one of twice the size.
- `ProductGetOpenAnimationTrigger` and `ProductGetCloseAnimationTrigger` pass all their arguments to
  `UserGetOpenAnimationTriggerParam` and `UserGetCloseAnimationTriggerParam`. In the base class these
  change nothing.

## Replay

- All widgets and objects come from their original constructors. No Sony function was replaced.
- 190 of 190 cases passed.
- For each case a rule in the tool predicts the return value and every byte that changes. The replay compares that with all
  writable library memory and the heap, so an unexpected write also fails. The stack is excluded.
- The five exports that hand a request on are also checked at the receiving function: it must be reached exactly once,
  with exactly the expected arguments.

## Assumptions and limits

- The stand-ins of [E2400005](2400005-libobj-sprite-replay.md) apply. Nothing was drawn, and how this looks on the camera was not established.
- The harness wrote the highlight tables, slots and surface number. The constructor of the highlight manager does not
  create its tables.
- An open screen layout and an animation class that overrides the two trigger functions were not run.
