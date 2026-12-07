# E0826 — ILCE-7M3 4.04: which of this repository's mods port to the A7III `av-cam`, and why

Date: 2026-12-01.

**Provenance.** An assessment of this repository's `mods/` against the public ILCE-7M3 `4.04`
`av-cam.bin`, SHA-256 `e1b0f84e8323005a34b43de6dd0083fca712d2c654f0d9716512e0a54631bbe7` (this
repository's [`avcam-map-a7m3`](../avcam-map-a7m3/avcam_progress.md) image), by the external fork
[`slicey64/a7iii`](https://github.com/slicey64/a7iii) (`GPL-3.0`). The two "done" rows were
confirmed on the owner's own camera through the fork's own `/dev/mem` transport, which is outside
this repository's camera authorization (see
[E0822](0822-ilce-7m3-hd-comp0-422-1080p-port-three-missing-imola-patches.md) §Provenance). Facts
and classification only; no `GPL-3.0` prose copied.

## 0. The rule that decides a port

The fork's RAM toolkit patches `av-cam.bin` (data tables and some code). On BIONZ X, the
**encoder / format / curve tables in `av-cam` are shared across bodies** — that is why `hd_comp0`
and the bitrate raise port. Mods that patch **other binaries** (`libObj.so`, `libmpr.so`,
`viewUnified2.so`, `libbackup.so`, `libSysDef.so`) or depend on the **IMX284 sensor silicon** do
**not** port to the A7III's full-frame IMX410.

## 1. Already ported (external fork, owner's camera)

| upstream mod | A7III result | evidence |
| --- | --- | --- |
| `hd_comp0` | 1080p uncompressed 4:2:2 (clip `C0169`) | [E0822](0822-ilce-7m3-hd-comp0-422-1080p-port-three-missing-imola-patches.md) |
| `bitrate_boost` (4K) | 4K 100M → ~200M (clip `C0171`) | [E0823](0823-ilce-7m3-config-start-param-avc-bitrate-table-full-map.md) |
| `open_gate` | assessed emulation-only + sensor-specific; out of scope | [E0825](0825-ilce-7m3-open-gate-path-a-vtotal-generator-fun-63b74f28.md) |

## 2. Likely quick ports (shared `av-cam` data table, video) — not yet run

1. **`slog3_ext`** — the stock S-Log3 tone curve clips highlights (code 803 above half input); the
   mod writes the real S-Log3 highlight roll-off. It is an `av-cam` tone-curve table (EC record;
   a6400 VA `0x63E3C9D8`). The A7III has S-Log3, so the table should exist here too. Port = locate
   the A7III S-Log3 curve table and apply the same extension. Caveat: it only helps if the sensor /
   ISP feeds EC input above the clip point; confirm on A7III footage.
2. **HD bitrate 50M → 100M** — a trivial extension of the 4K raise: the same
   `config_start_param_avc` table ([E0823](0823-ilce-7m3-config-start-param-avc-bitrate-table-full-map.md))
   holds the 1080p-50M rows (bases listed in E0823 §5). Lowest-effort of all; the table is already
   mapped.
3. **`movie_nr`** — tunes the two movie YC noise-reduction blocks (CAMNRMOV / CAMNRSTL). `av-cam`
   code plus a RAM working copy filled from a Backup property. Port = locate the A7III NR calc
   functions and the working-copy offsets. Medium effort; a genuine video lever.

## 3. More work or a different mechanism

- **`arri_isp` / `film_sims`** — colour (gamma / matrix / LUT). `arri_isp` writes ISP colour
  tables; `film_sims` is a host/app LUT system (no `.c`). Not a clean `av-cam` port.
- **`dcv_soft`** — halves movie sharpening kernels, but by bind-mounting replaced `/usr/sabin`
  files, not a pure `av-cam` RAM patch; the fork's toolkit does not bind-mount.

## 4. Worth a look, high risk

- **`rcraw_enable_test` / `rcraw_w2_probe`** — a ">8-bit RCRAW path": an enable word in `av-cam`
  LIRO RAM (a6400 PA `0x043D1810`) plus AIF0/1 W2 DMA channels and an RCRAW compressor at MMIO
  `0xF30xxxxx`. It is the only thing that gestures at >8-bit, but RCRAW is a RAW DMA/compressor path
  (likely card RAW, not the H.264 video pipeline), it is explicitly experimental, and its DMA/MMIO
  and enable gating are sensor/ISP-specific. Riskiest and least likely to "just port"; it does not
  contradict the 8-bit video verdict in
  [E0824](0824-ilce-7m3-10bit-internal-video-is-architectural-8bit-yc-sizer.md), which concerns the
  encoder YC path.

## 5. Will not port (other binary, sensor silicon, or not video)

`photon_bin_6mp` (IMX284 analog regs + `libObj.so` ARW hooks), `rear_lcd_60fps`
(`viewUnified2.so` + `libbackup.so` + BK4), `silent_shutter_unlock` / `silent_flash_unlock`
(`libObj.so` / `libSysDef.so` ExcMgr), `perf_fix` (UI widget code), `focus_bracket_*`
(`libObj.so` stills), `usb_streaming_test` (UVC), `codec10` (host/QEMU benchmark), the other-body
profiles, and the UI/app features (`menu_touch_full`, `mods_tab_look`, `wifisync`,
`bionz_look_lab`).

## 6. Observation, inference and limits

- **Observed:** the two ported rows on the owner's camera; the table/binary classification above
  from the mod sources and the A7III image.
- **Inference:** that §2 ports because the tables are shared — not yet confirmed on A7III; each
  needs its own A7III table/offset located and a run.
- **Not done:** §2–§4 are unbuilt and unrun; sensor/other-binary mods in §5 were not attempted.

## 7. Dependent implementation

Documentation only. A planning note for A7III `av-cam` work; no `README.md` label is claimed for
the unrun candidates.

## 8. Next boundary

In the order the fork suggests: HD bitrate 50→100M (table already mapped), then `slog3_ext` (one
curve table), then `movie_nr`.
