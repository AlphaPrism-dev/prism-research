# E9648 — `#spica` F01, F03, and F04 Offline Contracts (`av-cam.bin`)

- **Status:** Verified offline via Capstone (`ARM Thumb-2`) and Unicorn 2.1.4 (`UC_MODE_THUMB`).
- **Input:** `ILCE-6400 2.00` (`8.2.6.0`) `av-cam.bin` (`16,674,456` B, SHA-256 `90d515cf...`, load base `0x635c6000`).

## 1. F01 — Downstream Consumers of `[r4+0x5ac]`

- Static Thumb-2 scan of `0x63d3c000..0x63d42000` identified `8` `[rX+0x5ac]` loads, including `5` distinct consumer sites:
  - `0x63d3c322`: loads `[r4+0x5ac..0x5b4]` into `[sp+0x14c..0x154]` alongside `0x8c` bytes from `r4+0x518` via `0x63ab8098`.
  - `0x63d3dbe0`: loads `[r0+0x5ac..0x5b4]` into `[sp+0x8..0x10]` and calls `0x63beac24`.
  - `0x63d3dc0a`: when `[r4+0x5a4]` passes `0x63cba652` / `0x63cbd998`, forwards `[r4+0x5a8..0x5b4]` to `0x63beaccc` and `0x63bead58`.
  - `0x63d3dc88`: loads `[r0+0x5a8]` and `[r0+0x5ac]` onto `[sp]` and `[sp+4]` and calls `0x63dc6f52`.
- **Unicorn Thumb-2 replay (`0x63d3dc88`, `r0=0x70001000`, `[r0+0x5a8]=0xcafe0001`, `[r0+0x5ac]=0xbeef0002`):** `PASS` — at `bl 0x63dc6f52` (`0x63d3dc9c`), `[sp] = 0xcafe0001` and `[sp+4] = 0xbeef0002`.

## 2. F04 — CCNR 3-Bank Writers (`0x6374f9cc..0x63750600`)

- Static Thumb-2 scan of `0x6374f9cc..0x63750600` identified `75` uniform 3-bank register writers (`cmp r1, #1` -> `str`/`str.w r0, [r3, #off]`).
- **Unicorn Thumb-2 replay (`r1 = 0, 1, 2`):** `PASS` — verified exact 3-bank MMIO/shadow base addresses:
  - `0x6374f9cc`: Bank 0 `0xf3850000 + 0x24`, Bank 1 `0xf3950000 + 0x24`, Bank 2 `0xf3a50000 + 0x24` (`0x6374f9cc..0x6374ffec` cover `+0x24..+0xf8`).
  - `0x63750018`: Bank 0 `0xf3850500 + 0x0`, Bank 1 `0xf3950500 + 0x0`, Bank 2 `0xf3a50500 + 0x0` (`0x63750018..0x637500e0` cover `+0x00..+0x14`).
  - `0x63750108`: Bank 0 `0xf3850400 + 0x0`, Bank 1 `0xf3950400 + 0x0`, Bank 2 `0xf3a50400 + 0x0` (`0x63750108..0x637505fc` cover `+0x00..+0xd0`).

## 3. F03 — `ENC_WAIT_ENCODE` & `ApiYcPin` Boundary

- Confirmed `ENC_WAIT_ENCODE` (`0x63eb581f`), `ApiYcPin` (`0x63ec849b`), and `CCNR` (`0x63eca189`) string locations in `av-cam.bin`; `0x64351e44` is zero-padding (`movs r0, r0`).
- **Remaining gap:** Live `ENC_WAIT_ENCODE` release-trigger runtime trace and physical sharpening/CCNR image-quality verification remain open.
