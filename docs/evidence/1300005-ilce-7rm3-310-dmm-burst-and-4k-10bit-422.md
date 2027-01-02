# E1300005: ILCE-7RM3 3.10 — DMM 4 GB layout, 72-slot cRAW burst buffer, and 4K 10-bit 4:2:2 `ImolaCreateCh`

- **Date:** 2026-12-27
- **Status:** [S] static binary analysis (`DmmConfig.bin`, `av-cam.bin`, `libObj.so`) + [D] physical hardware verification (`ILCE-7RM3`, FW 3.10, `build 37113_08.2019110603`, `for ilc8g42m-astra 2019/01/15 09:42:49`).
- **Related upstream work:** Extends BIONZ X `ImolaCreateCh` / `Cine422` findings (previously verified on `ILCE-6400` 2.00) with cross-body physical verification of `EbcMode=(4,6)` for **4K 10-bit 4:2:2 Long-GOP** on `ILCE-7RM3` v3.10, and adds the `ILCE-7RM3` v3.10 `DmmConfig.bin` physical memory map.

Tags: [S] static, [D] dynamic, physical camera (`ILCE-7RM3`, FW 3.10), `DmmConfig.bin`, `ImolaCreateCh`, `4K 10-bit 4:2:2`.

## 1. Physical memory & DMM root pools (`DmmConfig.bin`) [S]

`DmmConfig.bin` (`76,040 B`, tag `for ilc8g42m-astra 2019/01/15 09:42:49`) defines ~4 GB DRAM plus 6.6 MB SRAM across root extents `0x0050..0x0244`:

| Bank (`w4`) | Root extent(s) | Physical range | Size | Role |
| :--- | :--- | :--- | ---: | :--- |
| `0x00001` | `ext 0x0001..0x0015` | `0x09916000..0x40000000` | `869.34 MB` | Main LSI DDR0 (low ~153 MB Linux / `av-cam`) |
| `0x00002` | `ext 0x0016` (`Table 0x0012`) | `0x80000000..0xc0000000` | `1024.00 MB` | Main LSI DDR1 (`CodecDDR` in `dmm.ko`) |
| `0x20000` | `ext 0x0019` (`Table 0x045a`) | `0x00000000..0x80000000` | `2048.00 MB` | Front-End LSI DFE DDR3 (`DFE DDR3 Init`, `av-cam.bin @ 0x0926aeb`) |
| `0x10000` | `ext 0x0017..0x0018` | `0xfe000000..` | `6.60 MB` | SRAM (`6.00 MB + 0.60 MB`) |

## 2. 72-slot compressed RAW burst buffer [S]

- **DFE DDR3 (`2048 MB`, `bank=0x20000`):** `Table 0x045a` (`0x0fc6c`) allocates `24 x 84.35 MB (0x05459400)` = `2024.37 MB`. Under sub-table `0x045b`:
  - `seq=0x15f` Uncompressed FF RAW: `24 x 84.35 MB` (**24 slots**)
  - `seq=0x160` Compressed FF RAW: `24 x 2 x 42.17 MB (0x02a2ca00)` (**48 slots**, unit type `0x31e`)
  - `seq=0x161` Compressed APS-C RAW: `24 x 4 x 21.09 MB (0x01516500)` (**96 slots**)
- **Main DDR1 (`1024 MB`, `bank=0x00002`):** `Table 0x0012` reserves `12 x 84.00 MB (0x05400000)` (`tid=0x0034 x2` + `tid=0x0038 x10` = `1008 MB`). Under `seq=344/348`:
  - `w2=0x00ec` Compressed RAW: `12 x 2 x 42.00 MB (0x02a00000)` (**24 slots**, unit type `0x50505`)
- **Total Compressed FF RAW pool:** `48 + 24 = 72` slots (`~3032 MB`).

### 2.1 Asynchronous continuous burst write timing (`libObj.so`) [S]

In `ObjStillRecorder` (`0x993740..0x993848`):

- Card writes run asynchronously **during** continuous shooting: each captured frame triggers `ExecFunc_WriteStillCall -> MprIf::WriteStill` (`0x993010`) when the writer is idle, or queues via `AddWriteStillCallMsg`. Completion (`MSGID_WRITE_STILL_CMP`) pops the next queued frame; `FlushWriteStill` runs after shutter release.
- The top-left HUD counter reflects `m_StillNotWrittenToMedia` (`MSGID_UNWRITTEN_STILL_IMAGE_COUNT_EVT`): `+1` per frame captured into RAM, `-1` per `WriteStillCmp`.
- Holding the shutter until full stalls when all **72** RAM slots are occupied (earlier frames drain while shooting), so on release the counter decrements from **72**.

## 3. `ImolaCreateCh` contract & 4K 8-bit / 10-bit 4:2:2 on `ILCE-7RM3` v3.10 [S][D]

`av-cam.bin` base is `0x635c6000`.

### 3.1 Encoder buffer (`FrmBuf`) & IPC contract [S]

- `ImolaCreateCh` caller (`0x639d8364`) queries DMM unit type `0x371` (`0x639d4950(0x371, ...)`).
- In `DmmConfig.bin`, unit `0x371` maps to `w2=0x04b3` (`0x06400000` = **100.00 MB** in DDR1 `tid=0x24 seq=339`, `x2` instances).
- `ImolaCreateCh` (`0x639cc1bc`, caller `0x639d8550`, tail IPC `0x639cc568 -> 0x639ec15c`) takes a parameter struct `r1`:
  - `+0x02`: `uint16 width`
  - `+0x04`: `uint16 height`
  - `+0x06`: `uint8 bit_depth` (`0` = 8-bit, `1` = 10-bit)
  - `+0x07`: `uint8 chroma_format` (`1` = 4:2:0, `2` = 4:2:2)
  - `+0x08`: `uint8 codec_type` (`1` = H.264, `2` = HEVC)
  - `+0x0a`: `uint8 ebc_mode_ld`
  - `+0x0b`: `uint8 ebc_mode_cd`
  - `+0x0c`: `uint8 dpb_size`
  - `+0x18`: `uint32 frm_buf_size`
- IPC returns `0xff` on DSP failure (`[CMNHANDLER]ImolaCreateCh Error`).
- Note: a separate size-lookup switch at `0x63714438` (`3840x1080 = 0x003f4800`) is **not** the cause of 4K 8-bit 4:2:2 row-1080 chroma wrap.

### 3.2 Selected stock `ImolaCreateCh` table rows (`0x63e2986c`, stride `0x28`) [S]

| Table address | Geometry | `bit_depth` | `chroma` | `codec` | `pred` | `EbcMode (LD, CD)` | `dpb` | `scan` | Stock label |
| :--- | :--- | ---: | ---: | ---: | ---: | :--- | ---: | ---: | :--- |
| `0x63e2986c` | `3840x2160` | `0` | `1` | `1` | `3` | `(5, 7)` | `0` | `1` | 4K H.264 8-bit 4:2:0 |
| `0x63e2a6f4` | `3840x2160` | `0` | `1` | `2` | `3` | `(5, 7)` | `0` | `1` | 4K HEVC 8-bit 4:2:0 |
| `0x63e29f24` | `1920x1080` | `1` | `2` | `1` | `3` | `(4, 4)` | `0` | `1` | 1080p H.264 10-bit 4:2:2 |
| `0x63e2a1f4` | `1920x1080` | `1` | `2` | `1` | `3` | `(4, 6)` | `0` | `1` | 1080p H.264 10-bit 4:2:2 (alt EBC) |

### 3.3 Physical camera recording results [D]

| Mode | `ImolaCreateCh` override | `start_param` override | Recorded clip result |
| :--- | :--- | :--- | :--- |
| **4K 8-bit 4:2:2** | `chroma=2`, stock `EbcMode` | `prof=0x7a`, `chroma=2`, `bd=0` | `C0160.MP4`: clean full-frame `3840x2160` H.264 High 4:2:2 (`yuv422p`, `97.7 Mbps`), zero row-1080 chroma wrap. |
| **4K 10-bit 4:2:2** (`EbcMode=(4,4)`) | `bd=1`, `chroma=2`, `EbcMode=(4,4)` | `bd=1`, `chroma=2` | Recording timer stalled — `EbcModeCD=4` exceeded the `100 MB` `FrmBuf` budget at 4K 10-bit 4:2:2. |
| **4K 10-bit 4:2:2** (`EbcMode=(4,6)`) | `bd=1`, `chroma=2`, `EbcMode=(4,6)` (`ret=01`) | `bd=1`, `chroma=2` | `C0162.MP4`: clean full-frame `3840x2160` H.264 High 4:2:2 (`yuv422p10le`, 10-bit, `98.3 Mbps`), zero row-1080/1440 wrap. |

Because `ImolaCreateCh` only runs on mode or resolution transitions, toggling 4:2:2 requires a mode or resolution switch to rebuild the channel.

## 4. Scope / non-claims

- Verified on a single `ILCE-7RM3` v3.10 body. Long-duration thermal/buffer endurance and bitrates above ~100 Mbps were not tested in this record.
- No proprietary binaries, disassembly dumps, or firmware payloads are included in this record.
