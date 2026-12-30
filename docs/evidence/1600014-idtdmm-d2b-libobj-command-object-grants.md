# E1600014 — `#idtdmm` `D2B`: three units libObj requests through command objects

- **Date:** 2026-12-25
- **Status:** Verified offline (static code plus Unicorn replay). No camera, USB or QEMU run.
- **Test:** `tests/test_idtdmm_d2b_libobj_command_object_grants.py` (8 tests).
- **Inputs:** ILCE-6400 2.00 `libObj.so`, `libBizFw.so`, `av-cam.bin`, `dmm.ko`, `DmmConfig.bin`.
- **Follows:** E1600013, which listed four libObj leads without a request.

## Result

Three of the four leads are real requests. They were missed because libObj's sequences do not call DMM.
They ask a factory for a command object by selector number and call its virtual `Exec` with a message.

| Unit | Request | Selector | `Exec` | Grant (PA, size) |
| --- | --- | --- | --- | --- |
| `0x50b5f` | `0x168ae4` | 2 | `0x1950ac` | `0x1a000000`, 0x2bf4000 B |
| `0x50d73` | `0x17b7c6`, `0x140298` | 2 | `0x1950ac` | `0x17b80000`, 0x80000 B |
| `0x210b78` | `0x2223ae` | `0x2d` | `0x2543c0` | `0x16244f00`, 0x96000 B |

## The two paths

**Selector 2.** The sequence builds `ObjMsg(0x3900, 1)` with parameter `0x1001` = unit, `0x1002` = 0,
`0x1003` = -1 and `0x1004` = 1.

1. The factory is built by `0xe2ae84` and registered at `0xe2b856`. Its create function `0xe2ab48` sends selector 2 to `0x19b4d8`.
2. `0x19b4d8` builds the class whose constructor is `0x19531c`. Its vtable gives `Exec` = `0x1950ac`.
3. `0x1950ac` writes the message ID (1) at `+0` and the four parameters at `+4`, `+8`, `+0xc` and
   `+0x16`, then posts 0x18 bytes to queue `0x0061003c`.

**Selector `0x2d`.** The sequence builds the 0x18-byte block itself (unit at `+4`, -1 at `+0xc`, 1 at
`+0x16`) and sends it as parameter `0xe001`. It does this when its previous request, kept at `+0x70`,
was for `0xe0b00`.

1. The factory is built by `0x1e1fac` and registered at `0x1d4e9e`. Its create function `0x1e1bd0` sends selector `0x2d` to `0x257ec4`.
2. `0x257ec4` builds the class whose constructor is `0x2546a4`. Its vtable gives `Exec` = `0x2543c0`.
3. `0x2543c0` copies the block's fields and sets the opcode with `ConvertCmdMid(4, 0x401)`. The first row
   of libBizFw's Mmgr table maps `0x401` to 1. This is the opcode that E1600013 saw as 0.

## The replies match

After its request, libObj reads the handle at `+4` and the extent at `+0x10`/`+0x14` of the reply, and
stores them beside `0x50d73` (`0x17b9b0`). For `0x50b5f` a helper returns the same fields (`0x168d0e`).
These are the writes that E1600013 could only call labels.

## Replay

Each unit is sent from av-cam to the original `dmm.ko` with libObj's field values, on a fresh VM. The
sender may put an order number at `+0x14`, so each is replayed with it 0 and 1. The grant is the same.

## Not promoted

- **`0x1dd`.** `0x25573c` writes it beside a handle that it takes from an incoming message. No request
  for it was found in libObj. It stays `LOCATED`.

I also listed every place where libObj builds `ObjMsg(0x3900, 1)`, and every creation of selector `0x2d`
with an immediate. No other unproven unit appears there. Two sites (`0x1965ae`, `0x19861a`) load the
unit from an object, and three (`0x15ddf0`, `0x15e420`, `0x163426`) fill the message elsewhere. Those
units are not known. The listing used scratch scripts and is not part of the test.

158 of the 171 audited units still have no proven owner.

## Assumptions and limits

- **Which factory a sequence uses** is an inference. Sequences read it from `+8`; the test checks that
  each factory is registered with a `SequenceManager`, not the later copy into the sequence. The link
  rests on the matching message layouts and replies, and on the shared module log number (`0x35` for
  selector 2, `0x29` for `0x2d`).
- **Message-equivalent replay.** libObj's code is read, not executed.
- **Which paths run on a camera** is not shown.
- **Replay, not live QEMU.** E0886 asked for live QEMU rows for D2B, so promoting is a reviewer judgement.

## Shard change

`0x50b5f` and `0x50d73` go from `DECOMPILED`, and `0x210b78` from `LOCATED`, to `SPEC_READY`.
D2B: 402 `SPEC_READY`, 114 `DECOMPILED`, 76 `LOCATED`. E1600011's test lists the three with this record.
