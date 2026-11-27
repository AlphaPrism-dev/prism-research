# Loop brief (set up 2026-11-17, re-certified on the WSL filesystem 2026-11-18)

Read with the `loop-orchestrate` skill. Facts below are oracle-measured; everything else in `docs/` is a lead, not a fact.

## Where the loop lives

`/home/alex/Bionz-x-research-QEMU`: a clone of the Windows checkout at c97419b, on the Linux filesystem for speed.
The Windows checkout (`C:/Users/alex/Desktop/GitHub/Bionz-x-research-QEMU`) belongs to someone else's work. Never
read or touch it. `origin` is upstream (`ivica00/bionz-x-research`); never push.

## Baseline (loop/oracle/BASELINE.json)

Refreshed by the loop session 2026-11-26 from `BASELINE.json` (lead `sync-merged-r4-promote`, upstream sync da24881, 2026-11-26). BASELINE.json is authoritative:
re-read it, do not copy numbers from here into a request.

- Build `loop/builds/sync-merged` (qemu-system-arm sha256 `f235a4a4…`; never delete it), QEMU v11.1.3 + this
  repo's overlay; inputs `artifacts/qemu-a6400/inputs-a` (camera-captured; av-cam `dd8f8d0c…`, NOT the `90d515cf…`
  build most docs/evidence records used, so their addresses differ). Opt-ins:
  `EVSEL_LATE_US=500 CAMPIG_ENABLE_READBACK=1 SGC1_EVENT_A=1 GATE_FORCE_PROBE=1 LIVEVIEW_SOURCE=bars
  ENTRY_FORCE_PROBE=1 WORK_DMA=1 IDT_CAM=loop/scratch/idt-sidecar/idt_cam.bin`, profile `default`.
- Mode sequencer object at PA `0x0434CDA8` (VA `0x6434CDA8`), table `0x63E97B7C`, 43 steps.
- Frontier: **index 42 of 43 (last step), step `0x897F`, zero mismatched modules**; Q1 is exhausted, open
  axes are coverage (Q4), a firmware frame (Q3: NTSC banner; PAL route waits on the human) and speed (QS).
- Coverage: **0 distinct unmodelled pairs** after the upstream sync (partly upstream ZERO windows, not all real
  knowledge). Coverage leads have nothing left to count.
- Speed: final state at **51.66 s / 51.84 s** wall. The oracle samples every 5 s (~10% granularity): never
  call a two-run delta under one grid step a regression or a win.
  2026-11-27 (F-0179): the rise from 42 s is the new host, not source. ~5.4 s of each t_reach is input hashing
  before QEMU starts (`t_qmp_s`); no lead can change it.
- VPH: 3.1% of the centre non-black (OSD only, no image).
- Picture: `SRAM_STANDIN=1` (default off, declared stand-in, E0731) shows test bars after the rear-centre press; the
  baseline build predates it.
- Accepted stack: copy BASELINE.json's TOP-LEVEL `accepted` list (41 entries, latest `sync-merged-r4`), never
  `request.accepted`.

## Speed: known levers, in order

1. Done: moving to the Linux filesystem took the run from 196 s to 43 s.
2. `speed_profiles` (`nosleep`, `icount-auto`, `mttcg`): tested; `nosleep` not faster (L0092), `icount-auto` and
   `mttcg` non-deterministic, mttcg/time-dilation closed by the human (L0141). Do not re-propose without a new mechanism.
3. Host profiling for QEMU hot spots (see below).
4. The 45 s stall hold and 5 s sampling are oracle settings (human-owned), not a lead target.

2026-11-26: `perf` is unpacked at `loop/tools/bin/perf` but the container blocks `perf_event_open`. `gdb` works:
L0161 found no host function >= 10% (translated guest code dominates).

Runtime probes: use `loop/tools/watch/` (read-only TCG watch plugin, see its README) before writing a new plugin.

## Environment hazards

- Another Claude session on this machine runs its own QEMU experiments in WSL and has killed `qemu-system-arm`
  processes mid-run (SIGTERM from an outside bash, 2026-11-17 23:4x). The oracle reports that as "QEMU ended
  before the oracle stopped it". Rerun once; if it repeats, stop and tell the human.
- 16 cores / 15 GB in WSL. One oracle run at a time (it locks); at most 3 lead slots.

## Starting from a snapshot (2026-11-20, E0646; standing rule from 2026-11-21)

**2026-11-27 (sync df3e1c8, db637b6): the eMMC OCR fix is on `main`; `loop/builds/sync-df3e1c8` restores (index 42,
0 faults). Use it for new bundles.**

**2026-11-27 (X-0004, L0176 / F-0178): snapshots work again ONLY on `loop/builds/L0176`** (eMMC OCR fix, branch
`lead/L0176`, not on `main` yet). Restore on `loop/builds/sync-merged` corrupts block I/O: never snapshot that build.
Tool: `loop/tools/snap/snap.py create|resume` (see its README). Ready final-state bundle:
`loop/scratch/X-0005/b-final`. It judges a restore by sequencer index and fault strings. Final-state restore: index 42 after ~7 s. `REAR_CONTROLS=1` untested. `snaprun.py` and
`loop/snapshots/snap-bf1` below do not exist in this checkout.

**Default for late-boot leads:** if the hypothesis is about behaviour at or after the stall (watchpoints, traces, gdb,
repeated sampling of the index-42 state) and the lead does not change the emulator, the lead should take one snapshot
instead of paying the ~40–55 s boot per run. A snapshot skips the boot for experiments; it is valid ONLY for the exact
build sha256 + machine options + env + input hashes that made it. Record the build sha256, overlay sha256, tag and env
in the lead result. Never use one for speed (restore time is not boot time), for the whole boot trajectory, or for
oracle scoring/`promote` (always full boots). A lead that edits a device model or the board takes its own snapshot.
- Existing: `loop/snapshots/snap-bf1/emmc-overlay.qcow2` holds tags `pre-28` (sequencer index 28, ~15 s before the
  stall state) and `pre-32` (index 32, ~1 s before). Its build is `loop/builds/snap` (sha `b40ed23c`) with the
  then-baseline env (`GATE_FORCE_PROBE=1 LIVEVIEW_SOURCE=bars ENTRY_FORCE_PROBE=1`), i.e. BEFORE the sync-2b19112
  baseline: it has no `IDT_CAM` and no `WORK_DMA=1`. Reuse it only for that stack; for the certified baseline take a
  fresh snapshot.
- Restore: `python3 loop/scratch/snap/snaprun.py load --qemu-dir <build> --out loop/scratch/<lead>/snap-run
  --overlay <qcow2> --tag pre-32` (or `run.sh` with `SNAP_OVERLAY=<qcow2> SNAP_LOADVM=<tag>` plus the same env).
  It copies the overlay, so the snapshot file is never modified.
- New snapshot: `snaprun.py full --qemu-dir <build> --out <dir> --save-at-index 28,32 --tag pre` (tags `pre-28`,
  `pre-32`); the snapshot lives in `<dir>/qemu/emmc-overlay.qcow2`. Or HMP `stop`, `savevm <tag>`, `cont` by hand.
- `REAR_CONTROLS=1`, `LIVEVIEW_SOURCE=pgm:...` and a connected DWC3 chardev make `savevm` fail on purpose.
- Watchpoints armed after `-loadvm` miss everything that happened before the save; arm at start, then the snapshot is
  already past the early hits: choose the tag accordingly. `-d unimp` counts only post-restore accesses.
- Use `run.sh` from branch `snapshot-vmstate` (worktree `.claude/worktrees/snap`) until it is on `main`.
Details and limits: `docs/evidence/0646-qemu-sony-a6400-savevm-loadvm-snapshots.md`.
