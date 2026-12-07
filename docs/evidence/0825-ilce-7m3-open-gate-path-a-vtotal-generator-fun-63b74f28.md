# E0825 — ILCE-7M3 4.04: open-gate Path A — the VTOTAL generator `FUN_63b74f28` and why capture-side patches freeze

Date: 2026-12-01.

**Provenance.** Decoded by static disassembly of the public ILCE-7M3 `4.04` `av-cam.bin`, SHA-256
`e1b0f84e8323005a34b43de6dd0083fca712d2c654f0d9716512e0a54631bbe7` (this repository's
[`avcam-map-a7m3`](../avcam-map-a7m3/avcam_progress.md) image), cross-read with the camera-log
symptoms observed by the external fork [`slicey64/a7iii`](https://github.com/slicey64/a7iii)
(`GPL-3.0`, built on `ArcaneLantern/a7iii-open-gate-test`) on the owner's own camera. No ROM patch
was built or run. Facts only; no `GPL-3.0` prose copied. This complements the a6400 open-gate work
in [docs/OPEN_GATE_RESEARCH_HANDOFF.md](../OPEN_GATE_RESEARCH_HANDOFF.md); the A7III uses the
full-frame **IMX410**, so none of the IMX284 addresses transfer and every value here is per-body.

## 0. What changes, in one paragraph

On the A7III the taller 3:2 frame arrives whole, but the receiver's `VTOTAL` is **invariant** at
`3734` across stock, the fork's `test14`, and a `size_rows` raise to `3468` — so frame 1 never
completes before the next frame starts, and the camera logs `misfire?:Resource61`,
`imgSGC/ZpdPreSGC: Last frame is not started`, and `DrvSgc0Start … H455,V3300`. The runtime
`VTOTAL` tables (`rt_t18` `0x641fece8`, `rt_t40` `0x641ff674`) are zero at rest in the image and
are generated at Movie-mode init by **`FUN_63b74f28`**. Because that function is ROM code
(`0x63b7xxxx`), patching its base constant or `VTOTAL` derivation would persist across mode-init —
which the earlier capture-side data patches could not. This is a decompilation lead, not run.

## 1. Path A — the VTOTAL generator `FUN_63b74f28`

- `rt_t18` (`0x641fece8`) and `rt_t40` (`0x641ff674`) are zero at rest in `av-cam.bin` and populated
  in RAM at Movie-mode init by `FUN_63b74f28`.
- In 24p / NTSC, `FUN_63b74f28` selects base constant **`0x1296` (`4758`)** — literals at
  `0x63b7536c`, `0x63b7539c`, `0x63b75414` — and computes `VTOTAL = 4758 − 0x400 = 3734` (the
  sibling value `3478 = 4758 − 0x500`).
- Because `FUN_63b74f28` is ROM code (`0x63b7xxxx`), a patch to the base constant or the `VTOTAL`
  derivation persists across mode-init, unlike a write to the zero-at-rest runtime tables.
- **Next step (not done):** decompile `FUN_63b74f28` to C level to pin the exact `VTOTAL` field
  write, then build and test a ROM patch under the authorized harness.

## 2. Why capture-side patches freeze

The receiver's `VTOTAL` stays `3734` whether the sensor window is raised or not, so a taller frame
overruns the fixed frame period. The symptom set (`misfire?:Resource61`,
`Last frame is not started`, `DrvSgc0Start … H455,V3300`) is the frame-start predicate firing before
the previous frame finishes. Raising `size_rows` alone (to `3468`) does not move `VTOTAL`, so it
does not help.

## 3. Path B — receiver-side tolerance (parallel option, not run)

Instead of raising the generated `VTOTAL`, relax the receiver:

| site | VA | role |
| --- | --- | --- |
| `imgSGC` / `ZpdPreSGC` frame-start & predicate | `0x637a8948` / `0x637a8928`, `0x637abd88` / `0x637abd68` | frame-start predicate |
| `SetZpdPreOutParams` resource-busy check | `0x637a1e26` | resource-busy gate |

This is complementary to the upstream kit's sensor-row trimming (`ArcaneLantern`
`test16`/`test17`).

## 4. Working fallback (observed by the fork)

A 4-byte sensor-window patch at `0x646f0320` (`+0x10aa / +0x10c2 / +0x10da / +0x10f2`) cleanly
shifts the 4K frame roughly 9% vertically. This does not open the gate; it only moves the existing
crop window.

## 5. Observation, inference and limits

- **Observed (offline):** `rt_t18`/`rt_t40` are zero at rest; the `0x1296` literals at the three
  addresses; the `4758 − 0x400 = 3734` arithmetic; the Path B predicate/gate sites.
- **Observed (external fork, camera logs):** `VTOTAL` invariant at `3734` across stock / `test14` /
  `size_rows=3468`; the misfire log lines; the 4-byte window shifts the frame ~9%.
- **Inference, not attested:** that patching the `FUN_63b74f28` base constant or derivation opens
  the gate without a downstream stall. Nothing was built or run; the real wall may move downstream
  (SGC/receiver) once `VTOTAL` grows.
- **Not done:** no C-level decompile of `FUN_63b74f28`; no ROM patch; no QEMU replay; no camera run
  of Path A or Path B. A7III open-gate is historically reported to revert; coverage is not
  capability.

## 6. Dependent implementation

Documentation only. A future A7III open-gate shard could anchor on `FUN_63b74f28` and the Path B
predicate sites with this record as the source. No `README.md` label.

## 7. Next boundary

- A C-level decompile of `FUN_63b74f28` to pin the exact `VTOTAL` field write.
- A QEMU replay of a Path A base-constant edit and a Path B predicate relaxation, inside the
  authorized harness, before any camera test.
