# E1600020 — `#idtdmm` `D2B`: nine unit owners seen live in QEMU, and 107 older ones confirmed

- **Date:** 2026-12-29
- **Status:** Full-system QEMU run of the original firmware, plus offline replay. No camera or USB.
- **Test:** `tests/test_idtdmm_d2b_live_qemu_owners.py` (4 tests).
- **Receipt:** `docs/idtdmm-map/e1600020-live-dmm-grants.json` (139 units: size, first addresses, scenarios).
- **Inputs:** ILCE-6400 2.00 `av-cam.bin` (`90d515cf…`), `libObj.so`, `libmpr.so`, `dmm.ko`, `DmmConfig.bin`
  (`3e68b4f4…`), all from the updater.
- **Follows:** E1600019. Answers E0886's request for live QEMU rows in D2B.

## Result

| Unit | Who requests it | Seen in | Grant (first PA, size) |
| --- | --- | --- | --- |
| `0x1c2` | `av-cam.bin`, set at `0x63b21022` | all ten | `0x10b18280`, 0x3440 B |
| `0x297` | `av-cam.bin`, set at `0x638ee494` | dial, movie | `0x18b9c000`, 0x2cd400 B |
| `0x2ac` | `av-cam.bin`, constructor `0x6391f3b8` | dial, movie | `0xfe0f5e00`, 0x42900 B |
| `0x2ae` | `av-cam.bin`, constructor `0x63920d28` | dial, movie | `0x11e28c00`, 0x15800 B |
| `0x91531` | `av-cam.bin`, set at `0x63600218` | dial, movie | `0x3e842400`, 0x10e000 B |
| `0x17b` | `libObj.so`, thread `InfraMovieEncod` | movie | `0x09916000`, 0x100 B |
| `0x2ef` | `libObj.so`, thread `InfraStillEncod` | movie | `0x1e800000`, 0x3fc000 B |
| `0x1e7` | `libmpr.so`, thread `StillReader` | playback of a small JPEG | `0x14e90000`, 0x11000 B |
| `0x2f6` | `libmpr.so`, thread `StillReader` | playback of the camera's own stills | `0x14e90000`, 0x20000 B |

Replaying each request on a fresh VM gives the same size and the same first address, except for `0x2ef`. It
lands at `0x1b800000` on a fresh VM, because other units hold that range while the camera runs.

**Live check of older results.** The probe logged grants for 139 units in ten scenarios.

- 116 of them received memory. For all 116, the total size equals the offline `dmm.ko` replay. 107 were already
  `SPEC_READY`; the other nine are the ones above.
- The other 23 were requested only with mode 0, which returns a handle and no memory. All 23 were already
  `SPEC_READY`. For them the run confirms a request, not a size.

## Why the static searches missed them

- **`libObj.so`:** the builder at `0x510e30` gets the unit from a virtual call (`0x510e44`), so no constant
  sits near the request. The replay does not run that lookup; the link from thread to unit is the live log.
- **`libmpr.so`:** `0x8e79f4` picks the unit from the picture's size and stores it in an object. A later function
  requests it.
- **`av-cam.bin`:** constructors store the unit in an object, or pass it through three or more calls.

## How the run was made

- **Machine:** QEMU 11.1.3 with this repository's `emulators/qemu-a6400` overlay, machine `sony-a6400`, driven by
  `tools.research.qemu_wbi_media_flows` (its movie and playback flows, and its session class for the others).
- **Probe:** `tcg_trace` with `probe=New:0x5f0d1550,deref=New:r4+0x0:48,deref=New:r5+0x0:48,
  probe=Rdz:0x5f0d1188,deref=Rdz:r4+0x0:48,deref=Rdz:r5+0x0:48`. These are the exits of `dmm.ko`'s
  `AllocUnitNew` and `AllocUnitRendezvous` handlers, with the module at `0x5f0cb000`. `r4` is the request, `r5` the
  reply.
- **Requesters:** a local copy of the plugin also logged each sender's stack and thread name. Library
  offsets come from `/proc/<pid>/maps` in the same run, or, for the `libObj.so` rows, from the one page-aligned base
  that puts every return address after a call and the last one after the send to queue `0x0061003c`.

## Assumptions and limits

- **Machine options the flows switch on** (declared, opt-in) include `still-capture`, `movie-codec-hle`,
  `hdmi-plugged=off` and `emount-lens=none`. The sensor picture is a test pattern.
- **Mode dial:** the stock overlay drives the dial's two ADC ports only for the ILCE-7C. A local three-line change
  let the number keys drive them for the ILCE-6400 too, with the levels from the ILCE-6400's own key table (key
  `0x7025`, ADC unit 1, ports 4 and 5, ten values). It is not part of this change; it belongs in `emulators`.
  The ten positions then showed movie, memory recall, M, S, A, P, Auto, Scene, Panorama and S&Q.
- **The movie scenarios `still-then-movie` and `movie-2` were still recording when they ended**, because the emulated
  clock is slower than real time. The stock movie flow wrote a valid clip.
- **Emulator, not a camera.** Which units a real body requests, and when, may differ.

## Shard change

The nine go to `SPEC_READY`: six from `DECOMPILED`, three from `LOCATED`. D2B: 448 `SPEC_READY`, 84
`DECOMPILED`, 60 `LOCATED`. All nine are among E1600011's 171 units, and 116 of those are still not
`SPEC_READY`.

E1600015's test required `0x91531` to stay unproven. It now checks what it meant: that E1600015 is not cited for it.
