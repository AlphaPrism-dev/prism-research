# Upstream mods vs the a6000 (survey, 2026-11-30)

Every mod in this repository's `mods/` was checked against the ILCE-6000 3.21 firmware.
One agent read each mod's source and evidence and searched the a6000 Linux userland and
av-cam.bin for the equivalent code. A second agent then tried to refute every "feasible" claim
by redoing the byte searches and disassembly. The table gives the result after that second
check. "Camera" = tested on a real camera upstream.

| Upstream mod | Camera | a6000 result |
| :--- | :---: | :--- |
| perf_fix | | Ported and run in the emulator only (not in this tree): its hooks work, but the a6000 UI barely animates, so there is no visible effect. The Mods menu's PerfFix row is a test row. |
| arri_isp / Arrivederci | yes | **Ported** as Look > LogC3 (ISP gamma + matrix from the a6000 look kit); verified on a real ILCE-6000 3.21. |
| film_sims / classic_chrome | | **Ported** as Look > Classic Chrome (same S-curve and matrix math, applied to the a6000 ISP). |
| a6000/look presets | yes (gamma, matrix) | **Ported** as Look > S-Log2 and Look > Black & White. |
| film_sims (other 11 recipes) | | Not ported: they compile to the 3D LUT. The a6000 3D-LUT write path has since been verified on a real ILCE-6000 3.21 ([external-a6000-lut](../evidence/external-a6000-lut/README.md)); the recipes themselves are not ported. |
| menu_touch_full | yes | Impossible: the a6000 has no touch panel. |
| silent_shutter_unlock | yes | Does not port: the a6000 has no Silent Shooting setting to unlock. A silent shutter by another route is verified on a real ILCE-6000 3.21 ([external-a6000-silent-shutter](../evidence/external-a6000-silent-shutter/README.md)). |
| silent_flash_unlock | yes | Impossible: depends on Silent Shooting. |
| photon_bin_6mp (Option 1, RAW 2x2 binning) | yes (a6100) | **Ported** ([`mods/a6000/photon_bin_6mp`](../../mods/a6000/photon_bin_6mp/README.md), Mods menu row "PhotonBin 6MP"): hook on libmpr `dcf_Lib::WriteRawFile`, 6048x4024 cRAW -> 3008x2008 14-bit, gain +0 EV because the a6000 has no WhiteLevel tag; verified on a real ILCE-6000 3.21. Option 3 (IMX284 sensor registers) does not apply. |
| wifisync | yes | Medium for the capture hook (ConPutWriteStill, reproduced byte for byte). The 5 GHz access-point bring-up is unverified and cannot be tested in the emulator. |
| bitrate_boost | | Low. The a6000 encoder is a different stack (Mojito; XAVC S rows at av-cam VA 0x43BCD290 / 0x43BCC824, stock 50M). The table is found, but whether XAVC S runs CBR (which ignores the table) is unknown. The emulator does not encode. |
| movie_nr | | Low. The NR code is found, but the a6000 has no CAMNRMOV/CAMNRSTL blocks. |
| dcv_soft | | Low. The a6000 ships the dcv/psf tables, but no code was found that loads the movie table from disk. |
| focus_bracket (a6100, a7c) | | Low. The focus-step message path is found (libObj ActionExeFocusDrive), but there is no verified shutter trigger, and step direction/units need a real lens. |
| rear_lcd_60fps | | None: no equivalent backup setting on the a6000. |
| slog3_ext, usb_streaming_test | | None: no S-Log3 / no UVC path on the a6000. |
| open_gate family, rcraw_* | | Low: sensor/readout work for other sensors; nothing testable in the emulator. |
| codec10, mods_tab_look | yes | Low: CPU video codec research / a6400 tab artwork. Not useful as a6000 rows. |

The per-mod findings were checked by a second, adversarial pass that redid the byte searches and disassembly. Only results that survived it are listed. Physical results for the ported mods: [external-a6000-mods](../evidence/external-a6000-mods/README.md).
