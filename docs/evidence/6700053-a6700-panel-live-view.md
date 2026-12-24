# E6700053 - ILCE-6700 simulator: the panel shows the camera's shooting screen over a moving colour test pattern

**Date:** 2026-12-24 · **Type:** hardware models (CP display path, sensor stand-in scene).

Labels: [O] observed in a run, dump or source; [I] inferred; [A] assumed; [U] unknown; [W] upstream lead.
Run ids name directories under `artifacts/a6700-runs/` (git-ignored).

Emulators commits include `525ae05`, `863591e`, `0c68efa`, `8cfc105`, `edda2e6`, `56a2c5a`, `1955982`, `85d9e7f`, `53892d1`,
`36cc116`, `3fcf58b`, `3ef5fe6`, `d68c3d1`.

## 1 Picture path [O unless marked]

- CP draws the OSD with its mixer (`cp-vfxmix`) and GPE command ring (fill and blit with blend). The panel model (`cp-panel`)
  shows the buffer the CP latched; `cp-panel-video` adds the video plane read port R4 (0xF42A1400) under the OSD.
- Live view writer: one resize job per display frame on the DSTLV units (CP resize engine 0x53B55C), two 512-byte strips of
  1024 x 682 into the frame buffer that R4 reads. The jobs end on status and INTID 0x42/0x44 (which of each pair is [A]).
- The capture ports end with a sensor frame and write the frame of the sensor model. The CP then answers the AP's capture
  request 0x3003 (runs `cap-2`, `cap-3`).
- Capture stopped after a few frames because the camera V field bit (0xF5410800 bit 14) never toggled; it now toggles at each
  camera V [O firmware read, I field signal, A phase].
- Live view stopped again because the display V time stamp of the VPH_PNL input was 0, so VDF scheduled frames about 2 s
  ahead and never released them. With the capture latch in the shared status path, pictures run to the end of the run
  (run `dc-10`: 151 pictures in 12 s).

## 2 Picture content

- [O] The camera's live view buffer is one YC 4:2:2 plane compressed by hardware to 8 bits per pixel. The codec is not
  decoded [U].
- [A] The model writes its own stand-in layout at the firmware's addresses, size and pitch (4 bits per component, BT.709).
  RAM bytes differ from the camera's.
- [A] The scene is a test pattern: colour bars, grey ramp, white frame, corner mark and a moving square (owner decision
  2026-12-23: test pattern, not a dark frame). No sensor data exists in the repository.
- Result (runs `dg-1`, `dc-14`): colour live view with the moving square under the shooting screen.

## 3 Open

- Codec, VPH colour matrix, range and blend order [U].
- Focus detection ports AIF167/168/170 end with the frame and write no data; content [U].
- AIF46/47 log error -3 for about 0.3 s before live view starts; cause [U].
- The first NTSC notice is closed with ENTER by the key script.
