# E1600016 — `#idtdmm` `D2B`: eight units av-cam requests through tail calls and object fields

- **Date:** 2026-12-29
- **Status:** Verified offline (Unicorn replay of the original code). No camera, USB or QEMU run.
- **Test:** `tests/test_idtdmm_d2b_avcam_size_checked_owner_grants.py` (7 tests).
- **Inputs:** ILCE-6400 2.00 `av-cam.bin` (`90d515cf…`), `dmm.ko`, `DmmConfig.bin` (`3e68b4f4…`).
- **Follows:** E1600015, which left 149 of the audited units with no proven owner.

## Why they were missed

The earlier scans used the local function index and followed units into direct calls. These units leave
that path in two ways: small functions absent from the index that end in a tail call (`b.w`), and units
kept in an object or global field and requested later.

I swept the whole code region again without the index, including tail calls, and listed unproven units
that are returned, stored, or loaded close to their own grant size. The sweep used scratch scripts and
is not part of the test.

## Result

| Unit | Where the unit comes from | Request | Grant (PA, size) |
| --- | --- | --- | --- |
| `0x36d` | `0x639bb050` | `0x639bae00`, mode 1 | `0x96000000`, 0x3c00000 B |
| `0x36e` | `0x639bb0b8` | `0x639bae00`, mode 1 | `0x99c00000`, 0xc800000 B |
| `0x372` | `0x639be7be` | `0x639bae00`, mode 1 | `0xa8900000`, 0x9600000 B |
| `0x36a` | `0x639c48a2` | `0x639c1f50`, mode 0x11 | `0x1a000000`, 0x1fa400 B |
| `0x3f3` | `AedDrv` constructor `0x6376a67c` | `0x63772124` | `0x19937800`, 0x7d000 B |
| `0x3f4` | `AedDrv` constructor `0x6376a67c` | `0x63772124` | `0xfe4ce000`, 0x80 B |
| `0x3d8` | `DrtDrv` constructor `0x6376ce50` | `0x6377225c` | `0x23bb0800`, 0x80000 B |
| `0x3d7` | `DrtDrv` constructor `0x6376ce50` | `0x6377225c` | `0xfe52fa80`, 0x66400 B |

**An independent check for five of them.** av-cam's code holds the size next to the unit, and it equals
the size `dmm.ko` grants: `0x36a`, `0x3f3`, `0x3f4`, `0x3d8` and `0x3d7`.

## The paths

**`0x639bae00(unit, reply queue, out)`** calls `0x63d5ac9c`, which builds AllocUnitNew: opcode 1, the
unit at `+4`, `0x1111` at `+0x14` and the mode at `+0x16`. `0x639d3a14` sends it to `dmm.ko`'s queue
`0x0061003c` synchronously. On success the wrapper stores the address, size and handle at `out`.

- `0x639bb050` and `0x639bb0b8` are called from `0x639bd7b0` and `0x639bd7fe`. They pass `out` as `+0x6dc4` and
  `+0x6dd0` of their object.
- `0x639be78c` picks `0x36f` when a byte of its input (`+4`) is 0, and `0x372` when it is 1.

**`0x36a`.** `0x639c47a8` works out a frame size and stores a unit at `+0x45c00` of its object:

| Frame size (B) | Unit |
| --- | --- |
| up to 0x1fa400 (1920 × 1080) | `0x36a` |
| up to 0x4f1a00 (2880 × 1800) | `0x3d0` |
| up to 0x7e9000 (3840 × 2160) | `0x369` |
| larger | none (error path) |

`0x639c1f50` reads that field with `0x63d55884` and requests the unit through `0x639c1af8`.

**`AedDrv` and `DrtDrv`** (names from the firmware's own type information). Their constructors store
(unit, size) pairs at `+4` and `+0xc`. The allocate method, slot 7 of each vtable, passes each pair to a
`WorkbufferManager`, which requests the unit with AllocUnitNew and keeps the address and size.

## Replay

All of it is the original av-cam code on the seven-binary VM. The original `dmm.ko` answers
synchronously, so there is **no replay contract**. The harness writes no reply, address or size.

- **`0x36d`, `0x36e`:** the two functions are called as they are.
- **`0x372`:** the wrapper is called with the unit. The choice in `0x639be78c` is checked in the code, not run.
- **`0x36a`:** the size comparison runs from `0x639c4886` for four frame sizes. `0x639c1f50` then runs with that unit in the field.
- **`AedDrv`, `DrtDrv`:** the constructor runs, then the allocate method. The test finds the method through the object's own vtable.

After the first `0x639bae00` reply, other av-cam code requests `0x3a1` three times. That unit is already
mapped, and the test lists these requests.

There are no ORIL slot stub hits.

## Assumptions and limits

- **Which paths run on a camera** is not shown.
- **The object of `0x639bb050` and `0x639bb0b8`** is zeroed test memory. The functions only take the `out` address from it.
- **For `0x36a`,** the frame width and height are set by the test. Their source is not traced.
- **Addresses are first placements** on a fresh VM.
- **`DrtDrv` has a second class** (`0x6376d4e4`) that stores the same two pairs. It was not run.
- **Replay, not live QEMU.** E0886 asked for live QEMU rows for D2B, so promoting is a reviewer judgement.

## Shard change

`0x36a`, `0x36d`, `0x36e`, `0x372` and `0x3f3` go from `LOCATED`, and `0x3d7`, `0x3d8` and `0x3f4` from
`DECOMPILED`, to `SPEC_READY`. D2B: 419 `SPEC_READY`, 106 `DECOMPILED`, 67 `LOCATED`. 141 of the 171
audited units still have no proven owner. E1600011's test lists the eight with this record.
