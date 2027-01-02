# Code Structure Index

Orientation map for agents working in `bionz-x-research`: where code, tools, tests and
the mass of research documentation live, and which entry point to use for each kind of
question. It is a map, not a source of truth - every claim in the repository itself is
backed by a dated evidence record.

All paths below are relative to the `bionz-x-research` repository root. Tracked at
`docs/CODE_STRUCTURE.md` (so subagents, `/swarm` workers, isolated worktrees, and fresh
clones always receive it). Indexed 2026-12-08, refreshed against upstream/main during the 2026-12-12 PR; counts include local/generated files and
drift - treat them as scale indicators, and check live Git state with
`git status -sb` / `git log --oneline -n 5`.

---

## 1. Repository at a glance

`bionz-x-research` is an evidence-backed, multi-device Sony BIONZ X (`CXD90045`) and
BIONZ XR (`CXD90057`) reverse-engineering, emulation, and runtime-modding platform.
Every code path, emulator contract, and mod build traces back to dated evidence under
`docs/evidence/` and the subject knowledge map under `docs/map/`.

---

## 2. Read-first orientation (in order)

| Order | File | Why |
| --- | --- | --- |
| 1 | `AGENTS.md` | Agent rules: scope, hardware safety authorizations, evidence invariants, required workflows. |
| 2 | `docs/INDEX.md` | Canonical human documentation index, grouped by topic. |
| 3 | `docs/CURRENT_STATE.md` | Current checkpoint per workstream with the latest E-IDs. |
| 4 | `docs/map/README.md` | How the subject knowledge map works. Query it before reading evidence. |
| 5 | `docs/REPOSITORY.md` | Official layout, module launch paths, structural CI checks. |
| 6 | `docs/DEVELOPERS.md` | Quick start, the two emulators, what does not work yet. |
| 7 | `docs/TESTING_STANDARD.md` | Six-tier offline verification & fail-closed contract standard required for new features/mods. |

Domain hubs (jump straight here when the question is specific):
`docs/a6700-cp/FINDINGS.md` (ILCE-6700), `emulators/qemu-a6400/STATUS.md` (a6400 QEMU),
`docs/UVC_PTP_STATUS.md` (USB), `docs/AVCAM_RESEARCH_MAP.md` (av-cam.bin),
`docs/PLATFORM_MODEL.md` (multi-body CXD90045 facts),
`docs/OPEN_GATE_RESEARCH_HANDOFF.md` (Open Gate / sensor / DFE),
`docs/MOD_LOADER_V2_DESIGN.md` & `docs/MOD_MANAGER_GUI.md` (Mod Loader v2 & Mod Manager),
`docs/ISP_TRANSFORM_CATALOG.md` & `docs/BIONZ_LOOK_LAB.md` (ISP color / Look Lab).

---

## 3. Top-level layout

```text
apps/        Programs people run: Look Lab, LUT converter, Android clients, camera daemon
docs/        Guides, knowledge map, research maps, dated evidence records
emulators/   QEMU machines (sony-a6400 family, a6700, a7c, a7rm3a, a6000)
mods/        Camera mods and Mod Loader v2 payloads, per mod and per body
research/    Preserved prototypes, probes, reference assets, vendor subtrees
scripts/     Launchers and build scripts (.bat/.ps1 with .sh twins)
src/a6400/   Python package: Unicorn engine, target profiles, devices, Mod Manager
tests/       Offline test suite (contracts; no camera required)
tools/       Research tools, native helpers, kits, firmware profiles, Mod Manager UI
installer/   Inno Setup + signing scripts for the Windows Mod Manager
containers/  Dockerfile for a pinned Linux RE toolchain (Ghidra 12.2, gdb, unblob...)
.github/     CI, releases, issue templates, agent skills
.agents/     Untracked local-only skill copy (tracked canonical doc: docs/ILCE7C_FAST_DEV.md)
```

Local/generated trees - never treat as source, never grep blindly:

| Path | Contents |
| --- | --- |
| `artifacts/` | Run outputs, reports, build products. Garbage-collected by `tools.research.artifacts_gc` (dry run by default). |
| `firmware/`, `target/`, `backups/`, `scratch/` | Local preserved inputs/outputs; empty or absent per checkout. |
| `.cache/` | Local upstream checkouts (e.g. `Sony-PMCA-RE`) used by tooling. |
| `apps/isp-studio/target/` | Rust build output (~9.4k files in the primary checkout). Never index or edit. |
| `venv/`, `__pycache__/`, `.mcp.json`, `artifacts/.host-state/` | Device-local environment; excluded from Syncthing. |

Cross-machine notes: Git carries tracked files and `.git`; Syncthing carries only
Git-ignored data per the `.stignore` whitelist. See `docs/HOST_SWITCHING.md`.

---

## 4. Documentation system (the mass research corpus)

`docs/` alone holds 3,148 Markdown files, 2,900 of them under `docs/evidence/` (live count at PR refresh).
Because older evidence records are **never rewritten in place** when later disproven,
always follow this **mandatory lookup sequence** before acting on any research claim:

1. **Query the knowledge map FIRST** (`python -m tools.research.knowledge_map query <term>`
   + `docs/map/<area>.md`) - tells you which records exist, lists active `hazards`, and
   flags any earlier claim that is now `refuted` or `retracted` (`superseded_by`).
2. **Check the refutation ledger SECOND** (`.github/skills/reverify-claims/SKILL.md`) when
   proposing struct fields, register semantics, or byte hypotheses so disproven ideas are
   never re-implemented.
3. **Read the *latest* cited evidence record THIRD** (`docs/evidence/`) - **primary
   authoritative receipt** (outranks summaries; treat superseded earlier records as history).
4. **Consult per-image research maps & feature handoff docs** (§4.3-§4.5), then
   **consolidated status snapshots** (`README.md`, `docs/CURRENT_STATE.md`,
   `docs/UVC_PTP_STATUS.md`), which can lag the newest evidence.

Never act on a claim the map marks `retracted` or `refuted`.

### 4.1 `docs/evidence/` - one record per claim

Measured at PR refresh: **2,900 Markdown files** (**2,867 numbered records** at the top
level plus 33 files in subdirectories). Numeric IDs run `0001`-`9890`; there are **2,722
distinct IDs**, **133 IDs shared by 2-4 records**.

- Naming: `<ID>-<kebab-case-slug>.md`, e.g.
  `0657-unicorn-l3-allocator-gles-init-and-sugilite-gpu.md`.
- **IDs are not globally unique.** Numbers are allocated in parallel on separate
  branches (always check the next free E number at merge time and renumber on your branch
  if needed), and independent series reuse numbers. Always
  qualify a reference with a filename fragment when two records share a number:
  `E0386:runb16`, `E0678:dcv-psf`, `E0866:a7m3`, `E0867:a7m3`, `E9566:a6700`.
- Records are dated and **not rewritten** when superseded; the newer record states what
  changed, and old conclusions are marked superseded/retracted.
- Dominant subject per ID band (not exclusive; from filename prefixes):

  | Band | Records | Dominant topics |
  | --- | ---: | --- |
  | `0000-0999` | 962 | Platform/userspace bring-up, QEMU, kernel, USB, menu, mods, Tier-1 consolidations (`0861`-`0887`) |
  | `1000-1999` | 217 | av-cam.bin analysis |
  | `2000-2999` | 809 | av-cam.bin deep function contracts; libmpr/libObj/IDT/DMM slices (`2756`-`2880`) |
  | `3000-3999` | 29 | av-cam shard batches |
  | `4000-4999` | 57 | av-cam shard batches |
  | `5000-5999` | 21 | av-cam shard batches |
  | `6000-6999` | 30 | av-cam replay batches |
  | `7000-7999` | 57 | av-cam call-DAG / linked-function batches (`7055`-`7058`) |
  | `8000-8999` | 131 | DFE output path (`81xx`), libObj shards (`85xx`) |
  | `9000-9999` | 554 | ILCE-6100 (`91xx`), ILCE-6700 AP/CP (`92xx-98xx`), Tier-1/libmpr (`9566`+) |

- Subdirectories:
  - `0904-filmsim-hardware/` - FilmSimulations hardware-run receipts.
  - `cross_model/` - cross-body tables: `platform.tsv`, `command-delta.tsv`,
    `prediction-scores.tsv`, `ipc-edges-a6400-e0663.tsv`, `aes-key-blocks.tsv`,
    `uvc-modules.tsv`, `patch-notes.json`, ScalarWebAPI transcripts/session.
  - `manifests/` - input/identity manifests, e.g. the DFE driver-sequence CSV and the
    E8155 60p/boot/additional-mode writer manifests.
  - `mods/` - firmware qualification matrix and the RX100M7 Phase B receipt.
  - `notes/` - unnumbered dated notes (motion sensor, L3 OSD progress, a6100 Picture
    Profiles, a6400 menu inventory, ILCE-7C telemetry/USB ground truth, ILCE-7RM3A
    QEMU, macOS patch notes...).
  - `external-*/` - contributor receipts (ZV-E10 menu, ILCE-6000 emulator/mods/3D
    LUT/ISP persistence/silent shutter, retail FW 2.00 mods, WiFiSync, ILCE-7C USB IDs, SMAPH-S30 driver map...). External
    receipts are not upstream milestones.
- Format guidance: `docs/evidence/README.md`. A material record carries input/tool
  identity, exact command/policy, original-code behavior, serviced operations,
  observation/stop, assumptions, failures, repeatability and the next boundary.

### 4.2 `docs/map/` - the subject knowledge map

Answers "what do we know about `<address|symbol|device|E-ID|term>`?" and "is E0xxx
still valid?".

```powershell
.\venv\Scripts\python.exe -m tools.research.knowledge_map query 0x602b253c
.\venv\Scripts\python.exe -m tools.research.knowledge_map query E0379
.\venv\Scripts\python.exe -m tools.research.knowledge_map query ep0state
```

- `sources/<area>.toml` is the hand-curated source of truth - one per area
  (**31 TOMLs** at indexing time, covering 21 platform/emulator/workstream areas plus 10
  per-binary / subsystem RE areas).
- `<area>.md`, `OVERVIEW.md` and `index.json` are **generated** - never edit by hand.
- TOML tables: `meta` (scope, review date, `records` ranges/singles/globs/exclusions),
  `entity`, `claim`, `frontier`, `hazard`, `drift`. Entity kinds include problem, device,
  function, field, module, source, usb-identity, host, process, address, tool.
- Claim statuses: `verified-physical`, `verified-offline`, `inference`, `open`,
  `refuted`, `retracted`.
- `inventories.toml` grades kernel functions, DWC3 functions, modules, ELF files, device
  nodes and flash partitions against claims (`verified` / `boundary` / `decoded`).
- `coverage.toml` & `CLAIM_DISCIPLINE.md`: delivery ledger for Tier-1 backlog outcomes
  (`U-01`..`U-14`), validated by `python -m tools.research.claim_coverage --check` (`"mapped"`
  is not `"delivered"`).
- Commands include `query`, `build`, `check` (CI guardrail), `todo` (deep-curation
  progress) and `next-ids --area AREA`. Repeat `--also-ref REF` to include unmerged
  work in the [same lane](map/README.md#choosing-ids-across-open-branches).
  See `tests/test_knowledge_map.py` and `tests/test_record_ids.py`.
- Generated pages reflect the last `build`. If counts look stale against `sources/` or
  the evidence log, trust the TOMLs and run `check`/`build`.
- **Maintenance rule:** when new evidence changes a mapped area, update the area TOML
  and run `build` in the same change.

`OVERVIEW.md` is a generated one-line-per-area summary; open `<area>.md` for claims and
the full record index. The **31** area pages at indexing time:

| Area | Covers |
| --- | --- |
| `l3-userspace` | Original `im.elf` user-space under `InterpreterProbe` |
| `l2-kernel-boot` | Full-system kernel boot in `UnicornMachine` |
| `qemu-a6400` | QEMU `sony-a6400` machine family |
| `qemu-a6700` | QEMU `sony-a6700` machine (`CXD90057`, ILCE-6700) |
| `qemu-a7c` | QEMU `sony-a7c` machine (ILCE-7C) |
| `a6000-emulator` | ILCE-6000 (`CXD90014`) `sony-a6000` emulator |
| `usb-composite` | UVC/PTP composite on the physical camera before EP0 |
| `usb-ep0` | USB / DWC3 EP0 control path (Track B) |
| `usb-emulated` | USB stack inside the emulators |
| `native-debugger` | Native USB debugger, monitor and diagnostic storage |
| `hardware-live` | Live hardware observations and peripheral contracts |
| `storage-sd-backup` | Storage, SD card and backup service |
| `menu-touch-ui` | Menu model and touch UI |
| `mods` | Mod Loader and firmware mods |
| `imaging-pipeline` | Color, RAW, RCRAW and recording paths plus [ILCE-7RM2 SIO4 and still capture](evidence/2000010-ilce-7rm2-sio-capture.md) |
| `wifi-and-remote` | Wi-Fi and remote control |
| `platform-multidevice` | `CXD90045` multi-device platform plus [ILCE-7RM2 updater-only boot](evidence/2800002-ilce-7rm2-updater-boot.md) (CXD90014) |
| `a6400a-acquisition` | ILCE-6400A qualification and firmware acquisition |
| `firmware-dumps` | Captured dump sets and cross-body partition identity |
| `bionz-xr` | BIONZ XR (`CXD90057`) ILCE-6700 offline firmware |
| `ghidra-a6700` | Shared Ghidra projects and the a6700 program manifest |
| `avcam` | `av-cam.bin` (`ILCE-6400` 2.00 & `ILCE-7M3` 4.04 ORIL RTOS maps) plus [ILCE-7RM2 IMX251 and Beaune](evidence/1300037-ilce-7rm2-imx251-beaune.md) |
| `dfeout` | DFE output path (`Ofmt` / `Mwrap` / `RdcW0` / `IIF` / `MIF`) |
| `vcdcodec` | `vcd_firmware.bin` IMOLA MIPS32LE VCD codec CPU firmware (`#vcdcodec`) and [ILCE-7RM2 Beaune recording, playback and Zoom NR](evidence/3600036-ilce-7rm2-beaune-recording.md) |
| `spica` | `SPICA` & `CCNR` imaging/display blocks at `0xF3810000`/`0xF3850000` (`#spica`) |
| `dmm-idt` | `DMM` pools and `IDT_CAM`/`DMM` coupling (`#dmm-ko` + `#idtdmm`) |
| `libmpr` | `libmpr.so` (`ILCE-6400` 2.00) media-processing library (`#libmpr`) |
| `libobj` | `libObj.so` (`ILCE-6400` 2.00) controller/UI/encoder bridge (`#libobj`) |
| `uxcscn` | `.uxc`/`.uxd` UI scene & resource containers (`#uxcscn`) |
| `viewunified2` | `viewUnified2.so` (`ILCE-6400` 2.00) unified view/aspect/playback library (`#viewunified2`) |
| `a6700-cp` | `cpapp-b.bin` (`ILCE-6700` CP) static census |

Measured across those 31 sources at PR refresh: **2,998 record specs, 399 entities,
3,729 claims, 90 frontiers, 87 hazards, 1 drift entry**. Claims concentrate in
`qemu-a6400` (1,091), `qemu-a6700` (751), `imaging-pipeline` (750), `libmpr` (204),
`l3-userspace` (170), `mods` (89), `dmm-idt` (79), `usb-ep0` (70), `hardware-live` (68),
`l2-kernel-boot` (57) and `vcdcodec` (41). The committed `OVERVIEW.md` reflects
an older 15-area snapshot while `index.json` and `sources/` carry all 31 areas.

### 4.3 Per-image research maps (large static-analysis programs)

Each is a hub Markdown doc plus a tracked data directory of shards, denominators,
progress dashboards and JSONL ledgers. The generated SQLite databases live under
`artifacts/analysis/` and are git-ignored.

| Subject | Hub doc | Data / ledgers | Tool prefix | Test prefix |
| --- | --- | --- | --- | --- |
| `av-cam.bin` (ILCE-6400) | `docs/AVCAM_RESEARCH_MAP.md` | `docs/avcam-map/` (10 shards, 208 JSONL) | `avcam_` | `test_avcam_` |
| ILCE-6400 IMOLA pictures | [E1300028](evidence/1300028-avcam-imola-picture.md) | [P62 receipts](evidence/manifests/1300028-imola-runs.tsv) | `avcam_imola_picture`, `_avcam_imola_capture`, `_avcam_imola_media` | `test_avcam_imola_picture` |
| ILCE-6400 CCNR movie planes | [E1300029](evidence/1300029-avcam-ccnr-movie-stripes.md) | [Register and plane checks](evidence/manifests/1300029-ccnr-runs.tsv) | `avcam_imola_picture --ccnr-movie-stripes` | `test_avcam_imola_picture` |
| ILCE-6400 decoded movie luma | [E1300030](evidence/1300030-avcam-imola-static-luma.md) | [P62 and decoder receipts](evidence/manifests/1300030-static-luma-runs.tsv) | `avcam_imola_picture --imola-static-luma` | `test_avcam_imola_picture` |
| ILCE-6400 cold channel and result handling | [E1300031](evidence/1300031-avcam-imola-cold-channel.md) | [Register probes](evidence/manifests/1300031-imola-create-probes.tsv) and [six runs](evidence/manifests/1300031-imola-create-runs.tsv) | `avcam_imola_picture --cold-channel`, `_avcam_imola_results` | `test_avcam_imola_picture` |
| ILCE-6400 IRQ 58 and OS result messages | [E1300033](evidence/1300033-avcam-imola-irq.md) | [P75 probes](evidence/manifests/1300033-imola-irq-probes.tsv) and [nine runs](evidence/manifests/1300033-imola-irq-runs.tsv) | `avcam_imola_irq` | `test_avcam_imola_irq` |
| `av-cam.bin` (ILCE-7M3 4.04) | - (progress files in dir) | `docs/avcam-map-a7m3/` (10 shards, 3 JSONL) | `avcam_a7m3_` | `test_avcam_a7m3_` |
| DFE output path | `docs/DFEOUT_RESEARCH_MAP.md` | `docs/dfeout-map/` (9 shards, 1 JSONL) | `dfeout_` | `test_dfeout_` |
| `vcd_firmware.bin` (`#vcdcodec`) | `docs/VCDCODEC_RESEARCH_MAP.md` | `docs/vcdcodec-map/` (9 shards, 1 JSONL) | `vcdcodec_` | `test_vcdcodec_` |
| `SPICA` / `CCNR` (`#spica`) | [SPICA research map](SPICA_RESEARCH_MAP.md), [movie tap replay](evidence/3000001-spica-movie-tap-aif.md), [VD_Pre frame selection](evidence/3000002-spica-vd-pre-frame-selection.md), [scheduled HD and 4K calls](evidence/3000003-spica-scheduled-movie-taps.md), [RC overlap and APL outputs](evidence/3000004-spica-stripe-geometry.md), [movie REC ownership and callbacks](evidence/3000005-spica-movie-yc-handoff.md), [DMM image binding and metadata reuse](evidence/3000006-spica-movie-yc-binding.md) and [APL output widths and paired starts](evidence/3000007-spica-apl-output.md) | `docs/spica-map/` (7 shards) | `spica_` | `test_spica_` |
| `vcd_firmware.bin` (`#vcdcodec`) | [Research map](VCDCODEC_RESEARCH_MAP.md), [ARM/VCD inputs](evidence/3600025-vcdcodec-input-format.md), [AVC geometry](evidence/3600024-vcdcodec-avc-geometry.md) and [MBP lengths and header notifications](evidence/3600027-vcdcodec-mbp-lengths.md) | `docs/vcdcodec-map/` (9 shards and replay ledgers) | `vcdcodec_` including `vcdcodec_avc_geometry` and `vcdcodec_input_path` | `test_vcdcodec_` |
| IMOLA PICTURE receipt | [E3600030](evidence/3600030-vcdcodec-picture-opa.md) | `C1C_imola_mailbox_ipc.json`, `C2B_vbb_input_format.json` | `vcdcodec_picture_opa` | `test_vcdcodec_picture_opa` |
| IMOLA INIT and channel binding | [E3600031](evidence/3600031-vcdcodec-activation.md) | `C1B_exception_isr_tasks.json`, `C1C_imola_mailbox_ipc.json` | `vcdcodec_activation` | `test_vcdcodec_activation` |
| IMOLA command responses | [E3600033](evidence/3600033-vcdcodec-command-results.md) | [Two-channel ledger](evidence/manifests/3600033-vcdcodec-command-results.tsv) | `vcdcodec_picture_opa --channel-comparison` | `test_vcdcodec_picture_opa` |
| IMOLA result ring | [E3600034](evidence/3600034-vcdcodec-result-ring.md) | [Two schedules](evidence/manifests/3600034-vcdcodec-result-ring.tsv) | `vcdcodec_result_ring` | `test_vcdcodec_result_ring` |
| IMOLA observed publication order | [E3600035](evidence/3600035-vcdcodec-observed-ring.md) | [Return and cursor ledger](evidence/manifests/3600035-vcdcodec-observed-ring.tsv) | `vcdcodec_observed_ring` | `test_vcdcodec_observed_ring` |
| SA1 Zoom NR | [E3600028](evidence/3600028-vcdcodec-sa-zoom.md) | `C9R_residue.json` | `vcdcodec_sa_zoom` | `test_vcdcodec_sa_zoom` |
| ARM and SA1 exchange | [E1300027](evidence/1300027-avcam-sa1-handoff.md) | [P55 records](evidence/manifests/1300027-sa-zoom-runs.tsv) | `avcam_sa_handoff`, `_avcam_sa_trace` | `test_avcam_sa_handoff` |
| AIP position and terminal pair | [E1300032](evidence/1300032-avcam-aip-positions.md) and [E3600032](evidence/3600032-sa-interior-start.md) | [P74 probes](evidence/manifests/1300032-aip-position-probes.tsv) and [runs](evidence/manifests/1300032-aip-position-runs.tsv) | `avcam_sa_handoff --positions`, `_avcam_sa_position` | `test_avcam_sa_handoff` |
| SA1 PCM | [E3600029](evidence/3600029-vcdcodec-sa-pcm.md) | `C9R_residue.json` | `vcdcodec_sa_pcm` | `test_vcdcodec_sa_pcm` |
| `SPICA` / `CCNR` (`#spica`) | `docs/SPICA_RESEARCH_MAP.md` | `docs/spica-map/` (7 shards) | `spica_` | `test_spica_` |
| `IDT_CAM` & `DMM` (`#dmm-ko`/`#idtdmm`) | `docs/IDTDMM_RESEARCH_MAP.md` | `docs/idtdmm-map/` (7 shards) | `idtdmm_`, `dmm_`, `idt_` | `test_idtdmm_`, `test_dmm_`, `test_idt_` |
| `dmm.ko` kernel module (`#dmm-ko`) | `docs/DMMKO_RESEARCH_MAP.md` | `docs/dmmko-map/` (8 shards, 1 JSONL ledger) | `dmmko_` | `test_dmmko_` |
| `IDT_CAM` & `DMM` (`#dmm-ko`/`#idtdmm`) | `docs/IDTDMM_RESEARCH_MAP.md`, [sum-map banks](evidence/1600030-idtdmm-sum-map.md), [row commands and metering](evidence/1600029-idtdmm-sum-dispatch-and-meter.md) and [the next shutter count](evidence/1600031-idtdmm-next-shutter.md) | `docs/idtdmm-map/` (7 shards) | `idtdmm_`, `dmm_`, `idt_` | `test_idtdmm_`, `test_dmm_`, `test_idt_` |
| `.uxc`/`.uxd` scenes (`#uxcscn`) | `docs/UXCSCN_RESEARCH_MAP.md` | `docs/uxcscn-map/` (7 shards) | `uxcscn_` | `test_uxcscn_` |
| `libmpr.so` (`#libmpr`) | `docs/LIBMPR_RESEARCH_MAP.md` ([Trace XAVC, MCF and DCF chapter position handling](evidence/2300022-chapter-position-width-and-status.md)) | `docs/libmpr-map/` (10 shards, 75 JSONL) | `libmpr_` | `test_libmpr_` |
| `libObj.so` (`#libobj`) | `docs/LIBOBJ_RESEARCH_MAP.md` | `docs/libobj-map/` (10 shards, 70 JSONL) | `libobj_` | `test_libobj_` |
| Movie start readiness | [E2400027](evidence/2400027-movie-start-readiness.md) | [TCG profile](evidence/manifests/2400027-movie-start-probes.tsv) | `movie_start_readiness`, `_movie_readiness_trace` | `test_movie_start_readiness` |
| `viewUnified2.so` (`#viewunified2`) | `docs/VIEWUNIFIED2_RESEARCH_MAP.md` | `docs/viewunified2-map/` (10 shards, 1 JSONL) | `viewunified2_` | `test_viewunified2_` |
| ILCE-6700 CP (`cpapp-b.bin`) | `docs/A6700_CP_RESEARCH_MAP.md` | `docs/a6700-cp/cp-map/` (13 domain shards, contracts) | `cpmap_`, `a6700_` | `test_cpmap_`, `test_a6700_` |

The [Wave 4b codec audit](evidence/3600026-vcdcodec-diagnostic-replay.md)
uses `vcdcodec_e9900_promote --replay-strings` in read-only mode.
`_vcdcodec_string_replay.py` runs the two MIPS engines and
`_vcdcodec_wave4b_controls.py` checks the object and semaphore inputs.

Cross-track planning, strict-bar calibration, and delivery ledgers: `docs/mass_research_backlog.md`
(12-row binary maturity & Tier 1-4 breakdown), `docs/remaining_opens.md` (open items mapped to
`QEMU-NONE` / `QEMU-READY` / `QEMU-MODEL-GAP` / `HW-ONLY`), `docs/map/coverage.toml` &
`docs/map/CLAIM_DISCIPLINE.md` (`tools.research.claim_coverage --check`), and strict-bar audit
`docs/evidence/0886-tier1-strict-bar-grade-recalibration.md`.

Inside each data dir: `shards/` (one editable JSON per analysis shard),
`denominators.json`, `*_progress.json` + `*_progress.md` (fail-closed dashboards),
and per-topic `*.jsonl` ledgers (function specs, site ledgers, consumers, MIPS/Unicorn replays).
Across the 11 map dirs there are **359 JSONL ledgers** (concentrated in `docs/avcam-map/` `208`,
`docs/libmpr-map/` `75`, `docs/libobj-map/` `70`, `docs/avcam-map-a7m3/` `3`, and 1 each in
`dfeout-map`, `vcdcodec-map`, `viewunified2-map`). The `denominators.json` +
`*_progress.json` pair is the dashboard input; the JSONL files are the auditable detail.
Shard prefixes encode the subject: `S*` (`av-cam`), `O*` (`DFE` & `libObj`), `C*` (`vcdcodec`),
`P*` (`spica`), `D*` (`dmm-idt`), `X*` (`uxcscn`), `M*` (`libmpr`), `V*` (`viewUnified2`).

Maturity ladder (weighted): `UNMAPPED` 0.0, `LOCATED` 0.25, `DECOMPILED` 0.60,
`SPEC_READY` 1.0. `SPEC_READY` requires an original-code replay or symbolic proof, never
heuristic naming alone (`E0886`). The CP map renames the top states: `DECODED` (0.60, code read),
`CONTRACT` (0.80, written register contract - still inference, never `SPEC_READY` without runtime
confirmation), `RESIDUE` (1.0, explicitly not a research target with a reason).

Each hub doc carries the current dashboard percentage, the five or six weighted
metrics, reproduce/check commands, and a "what this map does not claim" section. Read
that last section before treating a percentage as understanding: a high maturity is
coverage of the census, not proof of the hardware, and verifier marks
(`PASS`/`FAIL`/`unverified`) outrank a worker's own state label. Status SVG publishers live
under `.github/workflows/update-*-discord-status.yml` (`render_tier1_svg`, `render_*_status`).

#### 4.3.1 Consuming mass research when implementing features

When turning mass-research shards, JSONL ledgers, or evidence records into emulator
models, tools, or camera mods, enforce four translation rules:

1. **Query structured indices before manual decompilation:** query `knowledge_map`,
   `symbol_index`, `a6700_strmap`, `tools/fw_profiles/profiles/*.json`, and the per-map
   CLI modules (`avcam_*`, `avcam_a7m3_*`, `dfeout_*`, `vcdcodec_*`, `spica_*`,
   `idtdmm_*`/`dmm_*`/`idt_*`, `uxcscn_*`, `libmpr_*`, `libobj_*`, `viewunified2_*`,
   `cpmap_*`) before reversing a function from scratch.
2. **Gate implementation on item maturity:** `LOCATED`, `DECOMPILED`, `DECODED`, and
   `CONTRACT` are **static inference** - use them to design opt-in probes or guarded
   emulator contracts, never unguarded camera writes or claims of hardware equivalence.
   Behavioral contracts require `SPEC_READY` + independent verifier `PASS` (or an
   original-code Unicorn/QEMU replay).
3. **Never hardcode `ILCE-6400` virtual addresses across bodies or builds:** translate
   functions/constants across firmware builds with `tools.research.signature_scanner`
   (fail-closed 13-body scanner), `tools/fw_profiles/`, and `a6700_address_map`, and
   apply live runtime ASLR biases (`ref_view_base` / `ref_testcmd_base` in
   `TARGET_MLV2_LAYOUTS` and `ML2Q` v2 relocations).
4. **Check upstream prior art before re-deriving Sony protocols:** read
   `docs/RELATED_REPOSITORIES.md` for PMCA/Senser/ScalarWebAPI/firmware-unpacking prior
   art; pin leads to exact commits and verify against local identity-matched binaries.

### 4.4 ILCE-6700 (BIONZ XR, `sony-a6700`) hub

`docs/a6700-cp/` is self-contained (144 Markdown files, 180 files total, 96 of them under `models/`):

| File | Purpose |
| --- | --- |
| `FINDINGS.md` | **Start here.** Platform facts, opt-ins, stop points M0..M9, corrections, tooling rules, E-ID index. |
| `INVENTORY.md` | Index of hardware and module blocks per side (AP, CP "Cetus", Adam, aux MCU, memory, shared links): status, audit state, model file. |
| `models/` | One Markdown file per index row (`<id>-<slug>.md`): identity, status and options, sources audited, function coverage, code, open items, records. Checked by `tests/test_a6700_model_inventory.py`. |
| `MILESTONES.md` | Dated, evidence-cited achievements with rendered images. |
| `NEXT_SESSION.md` | Handoff (short): current state, regression heads, open items, next steps; history in `docs/archives/next-session-history-2026-12.md`. |
| `PUBLIC_SOURCES_SURVEY.md` | Public chips, datasheets, GPL releases, SDKs, PCB findings. |
| `research/R1..R5-*.md` | SoC/CP/Adam identity; memory/flash; aux controllers; AP module inventory; LDEC contract. |
| `cp-map/` | Static CP census: shards, contracts, denominators, P0 overrides, reach ranking, sim priority. |
| `F12_STATIC_SEQUENCE.md`, `images/`, `README.md` | Display sequence, images, CP report index. |

Supporting docs: `docs/A6700_ADDRESS_MAP.md` (VA / file offset / Ghidra address
conversion), `docs/A6700_DUMPING_GUIDE.md`, `docs/A6700_SESSION_SETUP.md`,
`docs/A6700_TOOLS.md`, `docs/map/qemu-a6700.md`, `emulators/qemu-a6700/AGENTS.md`.

### 4.5 Other documentation groups

| Path | Contents |
| --- | --- |
| `docs/architecture/` | L2 kernel boot/MMU, L3 userspace/IPC, multi-device abstraction, hardware/partitions, Sugilite parity. |
| `docs/plans/` | Research/feature plans incl. `open-gate/`; plans are **not** evidence. |
| `docs/experiments/` | Historical experiment write-ups (11 files, numbered). |
| `docs/framework/` | Universal SD-boot mod loading framework spec (`0_sd_layout`, `1_sd_elf_loader`, `2_sd_layout_mods`). |
| `docs/decisions/` | Architectural decision records (currently `README.md`). |
| `docs/porting/` | Porting notes and `PORT_NOTES_TEMPLATE.md`. |
| `docs/archives/` | Verbatim historical notes and older README status; path text is history, not instruction. |
| `docs/site/` | Static contributor portal (`index.html` landing, `lab.html` research lab), built by `tools.research.build_pages_site` from status data, the knowledge map, the binary shard dashboards and `src/a6400/targets/`; deployed by `.github/workflows/deploy-pages.yml`. |
| `docs/images/` | Status SVGs/PNGs rendered from research progress. |
| `docs/a6000/` | ILCE-6000 ISP/look research (CXD90014 - not a CXD90045 claim). |

Feature & domain synthesis handoffs (read before implementing in these areas):

| Domain | Key docs |
| --- | --- |
| Open Gate & sensor / DFE | `docs/OPEN_GATE_RESEARCH_HANDOFF.md`, `docs/QEMU_OPENGATE_WORKFLOW.md`, `docs/DFEOUT_CALL_CONTEXT.md`, `docs/plans/open-gate/README.md` |
| ISP color, Look Lab & codecs | `docs/ISP_TRANSFORM_CATALOG.md`, `docs/BIONZ_LOOK_LAB.md`, `docs/fuji_official_luts.md`, `docs/CODEC_DESIGN.md`, `docs/A6400_VIDEO_QUALITY_GOALS.md` |
| ILCE-6400 EC gamma | [E2000003](evidence/2000003-ilce6400-ec-gamma-routing.md) and the [Unicorn replay](../tools/research/avcam_gamma_replay.py), [integer reference](../tools/research/_avcam_gamma_oracle.py), [VM bounds](../tools/research/_avcam_gamma_vm.py) and [fixture tests](../tests/test_avcam_gamma_replay.py). |
| ILCE-6400 EC gamma history | [E2000005](evidence/2000005-ilce6400-ec-gamma-history.md), [optional replay](../tools/research/avcam_gamma_history.py), [E8146 inputs and bounds](../tools/research/_avcam_gamma_qemu.py) and [fixture tests](../tests/test_avcam_gamma_history.py). |
| ILCE-6400 EC gamma timing | [E2000007](evidence/2000007-ilce6400-ec-gamma-publication.md) adds `--transition` to the history replay and `--tcg` for the two complete v7 memory traces. |
| Mod Loader v2, GUI & porting | `docs/MOD_LOADER_V2_DESIGN.md`, `docs/MOD_MANAGER_GUI.md`, `docs/MOD_OPPORTUNITIES_CXD90045.md`, `docs/FIRMWARE_BATCH_MAP.md`, `docs/ILCE7C_FAST_DEV.md`, `docs/MAIN_MENU_TOUCH_PROTOTYPE.md` |
| WiFiSync & remote transfer | `docs/WIFISYNC_MOD.md`, `docs/WIFISYNC_PORTING.md`, `docs/CINEMAHUD_STOCK_PTP.md` |
| Emulator, UVC/PTP & container RE | `docs/EMULATOR_ENHANCEMENT_GUIDE.md`, `docs/UVC_A5KU_DEV_GUIDE.md`, `docs/UVC_HANDOVER_PLAN.md`, `docs/F8_REPEAT_PROBE_RUNBOOK.md`, `docs/CONTAINER_WORKFLOW.md` |

### 4.6 Skills that run the research workflows

Repository-authored skills (also usable as agent instructions) encode the standard
procedures for the mass-research programs:

| Skill | Path | What it does |
| --- | --- | --- |
| `avcam-slice-run` | `.github/skills/avcam-slice-run/SKILL.md` | Unpack the updater, build the av-cam map, reverse one small unmapped shard slice, update only that shard, verify, ship a PR. |
| `cpmap-slice-run` | `.github/skills/cpmap-slice-run/SKILL.md` | One ILCE-6700 CP census slice: query, `cpmap_indexer slice/merge`, independent verifier, dashboard + map checks, PR. |
| `ghidra-dataflow` | `.github/skills/ghidra-dataflow/SKILL.md` | Typed data-flow, C++ structure and state-machine work through the workspace Ghidra MCP; identity-checked cross-binary comparisons. |
| `pyghidra-analysis` | `.github/skills/pyghidra-analysis/SKILL.md` | Persistent Ghidra projects through the pyghidra MCP for repeated decompilation, symbols, xrefs and call graphs. |
| `reverify-claims` | `.github/skills/reverify-claims/SKILL.md` | Hash-keyed ledger of byte/structure hypotheses and refutations, so disproven ideas are not re-proposed. |
| `ilce7c-fast-dev` | `docs/ILCE7C_FAST_DEV.md` (tracked; local skill copy `.agents/skills/ilce7c-fast-dev/SKILL.md`) | Fast build/flash/hot-reload loop for Mod Loader v2 mods on a physical ILCE-7C FW 2.03, minimizing Senser transfers and power cycles. |

---

## 5. Source code: `src/a6400/`

The Python package that tools and tests import. Package responsibilities
(`docs/ARCHITECTURE.md`):

| Path | Contract |
| --- | --- |
| `targets/` | Per-body `TargetProfile` (`bodies/`: `dsc_zv1`, `ilce_6000`, `ilce_6100`, `ilce_6400`, `ilce_6400a`, `ilce_6600`, `ilce_7c`, `ilce_7m3`, `ilce_7rm4a`, `zv_e10`), fail-closed `EvidenceRef` validation, catalog/registry, `process_input_manifests/`. |
| `machine/` | `CXD90045` SoC memory/MMIO layout, `UpdaterBootContract`, ATAGS/`kemco`, `EXBL`, `MachineDescriptor`. |
| `devices/` | Guest-visible hardware and kernel contracts (PL011 UART0, GICv1, CXD Timer, CRCDC, OSAL/UIPC, DWC3/USB, GPES/GRM, VFAT/eMMC). |
| `execution/` | L2 full-system kernel runner (`unicorn_machine.py`) and L3 user-space runner (`interpreter_probe.py`), checkpointing, and the opt-in guest contracts (`guest_*.py`), plus `mwf_objmsg.py`, `dmp_p3d.py`, `dmp_rasterizer.py`, `sugilite_gpu.py`, `backup_service.py`, `lz77.py`, A5KU DWC3 host-bridge modules. Every contract fails closed at its evidence boundary. |
| `images/` | Hash-checked input inventory, ELF process mapping, partition layouts, isolated patched overlays. |
| `trace/` | Structured execution events, deterministic ordering, explicit boundary reports. |
| `frontend/` | OSD A/B presentation (640x480 RGBA4444) and physical-input delivery without host-invented UI. |
| `visualization/` | Treemap and research-status SVG rendering. |
| `debug/`, `sensor/`, `avcam/` | ARM hook / gadgetcore-EP0 debug models; sensor/DFE tables (IMX284 P2S, SGC0 syncseq, sabin); Open Gate patch specs and sensor-mode state (`og_*`). |
| `mod_manager/` | Mod Manager logic (GUI in `tools/`). |
| `testing/` | Standard-library-only helpers for the six-tier BIONZ Verification & Test Standard (`docs/TESTING_STANDARD.md`). |

Root modules: `usb_debug_descriptors.py`, `usb_debug_ring.py`, `winusb_transport.py`.
`project_paths.py` at the repo root is the single path-resolution and per-host config
module imported by 100+ modules; keep it there.

---

## 6. Tools: `tools/`

Run first-party tools as modules from the repository root:
`python -m tools.research.<tool>`.

### 6.1 `tools/research/` (742 Python modules / 762 entries)

One-purpose research, analysis, probe and replay modules. Family prefixes:

| Prefix | Domain |
| --- | --- |
| [`avcam_mode_sequencer`](../tools/research/avcam_mode_sequencer.py) | Original ORIL and kernel calls for the mode directory and module replies. [E1300011](evidence/1300011-avcam-mode-directory-and-replies.md) gives inputs and [E1300012](evidence/1300012-avcam-mode-history.md) covers the optional history comparison. |
| [`qemu_s1_capture`](../tools/research/qemu_s1_capture.py) and [`ilce6400-s1`](../tools/native/ilce6400-s1/README.md) | QMP collection and independent Rust verification of S1, CS, EC and HS. The [`--s1` mode replay](../tools/research/_avcam_mode_s1.py) and [frame controls](../tools/research/_avcam_mode_s1_frame.py) run the original ARM windows in [E1300020](evidence/1300020-avcam-s1-half-press.md). |
| `a6400a_` | ILCE-6400A acquisition, Jiritsu/Senser, MSC/read-only transports. |
| `a6700_` | ILCE-6700 AP/CP: env, run, snapshots, state compare, disassembly, link harness, address map, strmap, verdict, preflight. |
| `cp_`, `cpmap_` | CP image/volume parsing and static census (indexer, domains, shards, dashboard, query, fieldscan, reach). |
| [`avcam_ee_history`](../tools/research/avcam_ee_history.py) | Replay three pinned QEMU states using updater code. [E1300010](evidence/1300010-avcam-preview-shutter-floor.md) traces the shutter floor. [E1300018](evidence/1300018-avcam-finder-transition.md) checks independent finder settings and reads three QEMU probe profiles. |
| [`avcam_ee_commands`](../tools/research/avcam_ee_commands.py) | All 96 packaged CS command rows and the frame fields they select. [E1300009](evidence/1300009-avcam-cs-command-rows.md) distinguishes reads from completed updates. |
| [`avcam_still_ee`](../tools/research/avcam_still_ee.py) | ILCE-6400 frame selection in bounded Unicorn windows. [E1300008](evidence/1300008-avcam-still-ee-profile-and-shutter-count.md) lists command handlers, fixtures and service boundaries. |
| `avcam_` | av-cam.bin indexing, shards, domains, xrefs, spec engines (`linked_v12..v15`, `concolic_v16`), dashboard, Ghidra import, cross-build translation. |
| [`avcam_cc_replay`](../tools/research/avcam_cc_replay.py) | ILCE-6400 2.00 updater color replay in Unicorn. The [integer oracle](../tools/research/_avcam_cc_oracle.py) checks [eight chroma outputs](evidence/2000001-ilce6400-dynamic-chroma-publication.md) and [405 grid words](evidence/2000002-ilce6400-grid-conversion-and-submission.md) through CPU submission. Optional second and third arguments select the [E8146 QEMU comparison](evidence/2000004-ilce6400-qemu-color-selection.md) and [full-system RAM and CPU trace checks](evidence/2000008-ilce6400-qemu-grid-stores.md). |
| [`avcam_ec_adc`](../tools/research/avcam_ec_adc.py) | Original ILCE-6400 EC client, ADC cache and UIPC registration lifecycle. [Inputs and setup](evidence/1300019-avcam-ec-adc-sync.md#inputs-and-setup). |
| `avcam_ec_counts`, `avcam_ec_dispatch` | [EC conversion](evidence/1300013-avcam-ec-count-table.md), [frame replay](evidence/1300014-avcam-ec-timer-and-queues.md) and [comparison with the next observed frame](evidence/1300016-avcam-next-ec-frame.md). The private `_avcam_ec_` modules separate the guest, event schedule and QMP evidence. |
| `_avcam_ec_startup*` | [Two pauses per startup frame](evidence/1300021-avcam-ec-startup.md) with separate trace validation, original CPU execution and cross-frame comparison. |
| [`avcam_audio_stop`](../tools/research/avcam_audio_stop.py) | [E1300022](evidence/1300022-avcam-audio-stop-request.md) replays the ILCE-6400 timing target, YC events and SA audio stop command from the stock updater image. |
| [`avcam_audio_report`](../tools/research/avcam_audio_report.py) | [E1300023](evidence/1300023-avcam-audio-stop-delivery.md) checks which SA report word the original ILCE-6400 reader uses and follows its status record into the codec. |
| [`libmpr_xavc_audio_window`](../tools/research/libmpr_xavc_audio_window.py) | [E2300047](evidence/2300047-xavc-audio-window.md) replays the AP audio list, terminal marker test and conditional reader updates on the ILCE-6400 updater. |
| [`libmpr_xavc_audio_carry`](../tools/research/libmpr_xavc_audio_carry.py) | [E2300051](evidence/2300051-xavc-audio-carry.md) verifies partial PCM units and byte-list decisions. [E2300052](evidence/2300052-xavc-audio-boundaries.md) adds an HD and UHD table check with no third-party imports, a single-movie comparison and an optional FFprobe pass. [Tests](../tests/test_libmpr_xavc_audio_carry.py). |
| [`avcam_4k_capture`](../tools/research/avcam_4k_capture.py), [`avcam_4k_start`](../tools/research/avcam_4k_start.py) | [E1300024](evidence/1300024-avcam-4k-start-timing.md) follows SYSV, the timecode rate and the first YC input in stock ILCE-6400 QEMU boots and isolated Unicorn replays. See [the field and parity controls](evidence/1300025-sysv-field-and-parity.md). |
| `avcam_vph_transition` | [E1300026](evidence/1300026-avcam-vph-register-sequence.md) runs the original Thumb request writer and service against declared samples, a qtest board or a recorded VPH sequence. Tests live in `tests/test_avcam_vph_transition.py`. |
| `dfeout_` | DFE output-path indexing, shards, domains, scans, dashboard. |
| `dfeout_` | DFE output-path indexing, shards, scans and dashboard. [E1500001](evidence/1500001-dfeout-ofsgc-diagnostics.md) uses `dfeout_ofsgc` and the cold `dfeout_replay` guest to check formatter callers, counter diagnostics and selector inputs. |
| `dmm_`, `idt_`, `idtdmm_` | `idt_cam.bin` container decode, `DmmConfig` multi-body budgets (`dmm_bodies`), DMM unit consumer scans, dashboard. |
| `spica_`, `uxcscn_`, `uxc_`, `vcdcodec_` | SPICA/CCNR, `.uxc`/`.uxd` scene containers (`uxc_scene_scan`, `uxc_scene_decode` incl. `--expand` LayoutMaster trees, name table from the Rust crate `tools/native/uxc-class-names`), and MIPS32LE VCD codec indexers, Unicorn replays (`vcdcodec_mips_replay`), dashboards. |
| `spica_`, `uxcscn_`, `vcdcodec_` | SPICA/CCNR, `.uxc`/`.uxd` scene containers, and MIPS32LE VCD codec indexers, Unicorn replays ([`spica_tap_replay`](../tools/research/spica_tap_replay.py), [`spica_frame_replay`](../tools/research/spica_frame_replay.py), [`spica_stripe_replay`](../tools/research/spica_stripe_replay.py), [`spica_yc_replay`](../tools/research/spica_yc_replay.py), [`spica_yc_binding`](../tools/research/spica_yc_binding.py), [`spica_apl_output`](../tools/research/spica_apl_output.py), `vcdcodec_mips_replay`), dashboards. [`spica_qemu_capture`](../tools/research/spica_qemu_capture.py) drives the WBI session. [`spica-wbi`](../tools/native/spica-wbi/README.md) checks its traces. |
| `libmpr_`, `libobj_`, `viewunified2_` | Per-library image indexing, process scope, shards, Unicorn object replay (`libmpr_object_replay`), tail witnesses, dashboard. |
| `lcd_` | [ILCE-6400 panel replay](evidence/2600013-a6400-display-quality-and-still-ee.md) across original Backup IPC, view events, model state and av-cam dispatch. [Native menu replay](evidence/3100002-a6400-native-finder-and-still-preview.md) uses `qemu_wbi_media_flows` and `qemu_tcg_trace`. [Display Quality](evidence/3700026-a6400-display-quality-power-predicate.md) follows the power report to the gray row and Center warning. [Linked UI replay](evidence/3700027-a6400-display-quality-battery-and-inhibit.md) uses `lcd_quality` and `lcd_power` for the battery and capture checks, setting nodes and display requests. |
| [`libmpr_recording_handoff`](../tools/research/libmpr_recording_handoff.py) | [E2300050](evidence/2300050-libmpr-recording-handoff.md) joins the [guest trace](../tools/research/_libmpr_recording_trace.py), [Unicorn recorder](../tools/research/_libmpr_recording_replay.py) and [track and decoder checks](../tools/research/_libmpr_recording_media.py). [Synthetic tests](../tests/test_libmpr_recording_handoff.py). |
| [`libmpr_record_attributes`](../tools/research/libmpr_record_attributes.py) | Bounded ILCE-6400 XAVC request, recorder, MP4 and clip metadata checks. [E2300043](evidence/2300043-libmpr-xavc-record-attributes.md) gives inputs and limits. [Hermetic tests](../tests/test_libmpr_record_attributes.py) use constructed bytes. |
| `libmpr_stock_media_timeline` | [MP4 clocks and frame checks](evidence/2300044-ilce6400-movie-track-clocks.md) using the existing box reader, FFprobe and paired FFmpeg decodes. |
| `elf_` | Generic ELF inventory, `[TAG]` tables, entry-witness locator, ABI tables, symbols, DAG/leaf/linked specs. |
| `render_` | Tier-1, per-track, and knowledge-map status SVG / Markdown renderers (`render_tier1_svg.py`, `render_idtdmm_status.py`, `render_spica_status.py`, `render_uxcscn_status.py`, `render_vcdcodec_status.py`, `render_research_status.py`). |
| `wbi_` | WBI memory/pagewalk/GRM/GLES/log clients & `ILCE-7M3` WBI mapper (`wbi_map_ilce7m3.py`). |
| [`qemu_ec_capture`](../tools/research/qemu_ec_capture.py) | ILCE-6400 WBI and QMP capture with optional TCG events. The [native reader](../tools/native/ilce6400-ec-trace/README.md) checks the EC frame sequence and can join a [second observer](evidence/6400003-qemu-ec-grid-return.md) for the grid coefficient and every lookup argument. |
| [ILCE-6400 Movie fill experiment](evidence/6400004-qemu-movie-fill-predicate.md) | Private QEMU relink recipe, paired controls, separate SA1 and firmware observations, and checks on the closed virtual card. The fill diagnostics use a different second observer from the grid verifier. |
| `qemu_` | QEMU runners, snapshots, TCG trace, [packaged FAT inputs](evidence/6400001-qemu-packaged-fat-locale.md), device checks, USB/DWC3/EP0 helpers. |
| `qemu_` | QEMU runners, snapshots, TCG trace, boot inputs, device checks, USB/DWC3/EP0 helpers. |
| `qemu_gop_capture --thumbnail`, `--second`, `--recordings` | [UYVY and Exif byte checks](evidence/6400005-vfx-thumbnail.md), [IMOLA reopen](evidence/6400006-imola-restart.md) and [multi-clip validation](evidence/6400007-movie-channel-sequence.md). [4K24](evidence/2300049-imola-24p.md) has its own field and audio timing. |
| [`_qemu_vph_cadence`](../tools/research/_qemu_vph_cadence.py), `qemu_gop_capture --vph-cadence` | Paused guest resource, mode and clock observations across the [VDF handoff](evidence/6400008-vph-return-to-preview.md) in [24p recording series](evidence/6400009-vph-24p-series.md). |
| [`_qemu_sa_zoom_release`](../tools/research/_qemu_sa_zoom_release.py), `qemu_gop_capture --zoom-nr-release` | Match the loaded programs, producer cursors and audio driver across [four five-clip series and two HD controls](evidence/6400010-sa1-movie-series.md). |
| `qemu_gop_capture --imola-static-luma --wait-encoder`, `qemu_codec_report --timeline --luma-cut` | [Capture a fixed luma input and compare every decoded frame](evidence/6400011-static-luma-series.md) with the recorded plane and the HD or UHD byte budget. |
| `qemu_gop_capture --cold-channel on\|off` | [Six complete recording series](evidence/6400012-cold-channel-series.md), explicit allocation checks and thirty independent timeline receipts. |
| `qemu_gop_capture --zoom-nr-interior-start` | [Verify SA1 origins and bank transitions](evidence/6400013-sa1-position-checks.md) on the paired recording and end cuts. |
| `qemu_gop_capture --boot-mailbox`, `--result-batching` | [Check the terminal IMOLA rings](evidence/6400014-imola-result-cuts.md) using `_qemu_imola_cut` and `qemu_codec_report --timeline --result-cut`. |
| `qemu_gop_capture`, `qemu_codec_report --timeline` | [Stock XAVC S acquisition and packet checks](evidence/2300045-imola-gop-menu.md). For [HD60](evidence/2300046-imola-gop-audio-origin.md) and [4K30](evidence/2300048-imola-4k-clock.md), compare the paused guest's PCM ring and the file. |
| `probe_uvc_ptp_`, `build_uvc_`, `run_uvc_` | Track B UVC/PTP lifecycle, endpoints, queues, worker, host runs. |
| `usb_`, `dwc3_`, `ep0_` | USB stack, debugger, descriptors, event and DMA tracing. |
| `sd_` | SD/SDHCI/DMA/transfer profiling and bounds. |
| `qemu_wbi_media_flows.export_sd_tree` | Export a closed FAT image using the names listed by `mdir` and binary streams from `mtype`. The WBI tests cover distinct `DCIM` and `DCIM_` paths. |
| `menu_`, `native_` | Menu model, touch, widget and native snapshot probes. |
| `disasm_`, `find_`, `inspect_`, `analyze_` | Focused disassembly / discovery helpers. |

Subdirectories: `ghidra/` (Java scripts `AvcamOrilImport`, `BoundedThumbProcedures`,
`PersistentSymbolDaemon`), `qemu_plugins/` (C TCG plugins such as `cp_store_trace.c`).

Cross-cutting tools worth knowing (all under `tools/research/`): `knowledge_map.py`,
`claim_coverage.py`, `symbol_index.py`, `signature_scanner.py`, `qemu_snapshot.py`,
`qemu_tcg_trace.py`, `ghidra_mcp.py`, `a6700_preflight.py`, `a6700_state_compare.py`,
`render_tier1_svg.py`, `artifacts_gc.py`, `ci_check.py`, `devmem_policy.py` (mandatory for
any `/dev/mem` access).

For the ILCE-6400 EC exposure records, [avcam_ec_writers.py](../tools/research/avcam_ec_writers.py)
uses the [E8146 data adapter](../tools/research/_avcam_ec_state.py) and updater instructions.
[E1300017](evidence/1300017-ilce6400-ec-record-writers.md) lists the inputs, controls and first faults.

### 6.2 Other tool directories

| Path | Contents |
| --- | --- |
| `tools/native_camera/` | C/ARM helpers pushed to the camera (`ro_page.c`, debugger patches, `mlv2/`, `hook/`, `emunand/`, `zve10/`), WSL build scripts. |
| `tools/native/a6700-poll-oracle/` | Rust poll oracle: explains a hardware wait from a recorded window_trace loop (exits, slices, solved values, preceding device writes); analysis aid, see its README. |
| `tools/kits/` | Installable diagnostic kits (`camera_lab.py`, `opengate_a6400.py`). |
| `tools/fw_profiles/` | Firmware profile ingest/resolve/report plus `profiles/*.json` per body/build (e.g. `ilce6400-fw200-8257.json`). |
| `tools/codec10/` | High-bit-depth Cortex-A5 codec work (E0758). |
| [`tools/native/zve10-dng-check/`](../tools/native/zve10-dng-check/README.md) | Offline Rust comparison of saved Bayer words with a still extraction or single-strip 12/16-bit DNGs ([E2000006](evidence/2000006-zve10-bayer-files-and-cinemadng.md)). |
| [ZV-E10 host export comparison](../tools/native/zve10-dng-check/tests/exporters.rs) | [E2000009](evidence/2000009-zve10-cinemadng-export-comparison.md) checks two pinned host scripts against [the file pair ledger](evidence/manifests/2000009-zve10-export-pairs.tsv). |
| `tools/mod_manager_ui/` | Web UI (HTML/JS/CSS) for the Mod Manager. |
| `tools/mod_manager_gui.py` | Desktop GUI entry point (logic in `src/a6400/mod_manager/`). |
| `tools/camera_debugger.py`, `camera_link.py`, `camera_shell.py`, `usb_*.py` | Camera connection, native USB/TCP debugger (`info`, `ps`, `read`, `exec`, `mem`, `push`, `dmesg`, `dump-ring`, `usb-state`, `recover`), and terminal entry points. |
| `tools/research/install_mlv2.py`, `reload_mod.py`, `package_mlv2_sd.py`, `upgrade_usb_debugger.py` | RAM-only Mod Loader v2 install, hot-reload, SD-boot `MLV2.TAR` packager, and zero-Senser v1->v2 debugger upgrade. |
| `tools/toolchain.json` | Qualified local toolchain pins. |

---

## 7. Emulators: `emulators/`

Only the machine overlay and host tooling are tracked; upstream QEMU trees live in local
caches/build dirs. Every machine follows the same pattern: an out-of-tree
`qemu-overlay/` (machine and device code) plus `patches/` against a pinned upstream QEMU,
a `run.sh`/launcher, host-side `tools/`, and per-body recipes (`RECIPE=<body>` or
`MACHINE_NAME=`).

| Machine | Notes |
| --- | --- |
| `qemu-a6400/` | `sony-a6400` family (`CXD90045`), 8 modeled bodies. `qemu-overlay/` (machine/device code), `patches/`, `tools/` (watchpoints, trace plugins, probe scripts), `guest/`, `tests/`; see `STATUS.md`, `MOD_DEVELOPMENT.md`. |
| `qemu-a6700/` | `sony-a6700` (BIONZ XR `CXD90057`, ILCE-6700). Own `AGENTS.md`; `hw/`, `tools/`, many host `patch_*.py` files; set up with `build_qemu.sh` / `install_machine.sh`. |
| `qemu-a7c/` | `sony-a7c` (ILCE-7C) machine: `cxd90045_lens.c` (FE 90mm F2.8 Macro G OSS lens / CPU2 `CRCDC` fixes), hostwin shared-RAM mod loader, and `tools/` debuggers/GUIs (`a7c_panel.py`, `a7c_bughunter.py`, `a7c_debug.html`, `a7c_gdbpeek.py`). |
| `qemu-a7rm3a/` | `sony-a7rm3a` (ILCE-7RM3A), derived from the a7c CXD900X0 machine. |
| `a6000/` | `sony-a6000` (CXD90014) run/provision scripts, patches, web UI. |

The fast Unicorn engine is not here: it is `src/a6400/execution/`. Two emulators,
complementary: QEMU boots the full virtual camera; Unicorn runs fast isolated kernel
(`L2`) and app (`L3`) slices for contracts and CI.

---

## 8. Mods: `mods/`

Runtime camera mods (RAM-only; no firmware flashing). Two organizing axes:

- **Per mod:** `mods/<mod_name>/` - source, build scripts, README, packaged `.mod`:
  `film_sims/`, `menu_touch_full/`, `arri_isp/arrivederci/`, `open_gate/`, `cine422/`,
  `pp_unlock/`, `photon_bin_6mp/`, `silent_shutter_unlock/`, `silent_flash_unlock/`,
  `wifisync/`, `bitrate_boost/`, `movie_nr/`, `dcv_soft/`, `slog3_ext/`, `mods_tab_look/`,
  `mods_ui/`, `remote_keypad/`, `liveview_quality/`, `rear_lcd_60fps/`, `hd_comp0/`,
  `iso_min_ss/`, `perf_fix/`, `focus_bracket_a6100/`, `focus_bracket_a7c/`, ...
  (`mlv2.h`/`core.c` support `EXC1` mutual exclusion; `Cine422`/`BitrateBoost`/`DcvSoft` are
  composable).
- **Per body:** `mods/<body>/` - packages/targets for one camera build:
  `ilce_6400_8257/`, `ilce_6400a/`, `ilce_6100/` (11-mod FW 1.00 parity + REA Unicorn suites),
  `ilce_7m3/` (incl. `color/` `FilmSims3D`/`RecipeLab`/`banner` & `pack_v4/` Color-folder
  exclusivity/`OFF`-`ON` labels/ERR 22 recovery, `E0867`), `ilce_7c_203/`, `ilce_7rm4a/`,
  `zv_e10_202/`, `a6000/`.

Key docs: `mods/README.md` (catalog + install), `docs/MOD_LOADER_V2_DESIGN.md`,
`docs/MOD_MANAGER_GUI.md`, `docs/STATUS_LABELS.md`, `docs/porting/`.
Status labels are exact claims: **Verified on camera**, **Emulator only**,
**Not run on a camera yet** - one label per camera/build, downgraded never stretched.
Each camera/firmware build needs its own loader and mods; never mix `.mod` files
across bodies.

End-to-end wiring checklist when building or porting a Mod Loader v2 / SMOD v2 mod:

1. **Loader/guard/core C sources & build:** `tools/native_camera/mlv2/` (`build_wsl.sh`).
2. **Per-body ASLR hook layout:** `TARGET_MLV2_LAYOUTS` (`ref_view_base`,
   `ref_testcmd_base`, hook sites) in `src/a6400/mod_manager/camera_service.py`.
3. **Catalog & binary validation:** `src/a6400/mod_manager/catalog.py` and `smod.py`.
4. **Per-body USB bootstrap contract:** `USB_DEBUGGER_TARGETS` in
   `src/a6400/targets/usb_debugger_compat.py` (`senser_ff01` vs `sd_boot_only` vs
   `jiritsu_ram_only`).
5. **Three physical deployment paths (never cross-apply without qualification):**
   - *Persistent native USB debugger (`feature 0x23` over stock `USBSTOR`, e.g.
     `ILCE-6400` 2.00, `ZV-E10`):* `tools.research.install_mlv2` + `reload_mod` + GUI
     `debugger_ready` / `msc_verified`.
   - *Volatile Senser/Jiritsu RAM launch (`WinUSB` or Android USB-OTG, zero flash writes,
     e.g. `ILCE-7C` 2.03, `ILCE-7M3` 4.04):* `package_mlv2_sd` +
     `tools/native_camera/mlv2/ram_launch_ilce7m3_usb.sh` (plus `flash_a7c_fast.py` for
     `a7c_203`, `probe_wbi_resume_ilce7m3.sh` for WBI resume checks, and
     `apps/android/a7m3_ram_loader/` for phone OTG).
   - *Persistent SD-boot (`MLV2.TAR` on SD + `/setting/mlv2_sd_boot*`):*
     `package_mlv2_sd` + GUI `msc_sd_boot`.
6. **Mandatory offline proof before hardware:** Unicorn hook/relocation replay + six-tier
   contract tests (`docs/TESTING_STANDARD.md`).

---

## 9. Apps: `apps/`

| Folder | What it is |
| --- | --- |
| `isp-studio/` | **BIONZ Look Lab**, Rust/`wgpu` desktop studio. Crates: `bionz-app`, `bionz-cli`, `bionz-compare`, `bionz-core`, `bionz-fit`, `bionz-gpu`, `bionz-preset`, `bionz-py`, `bionz-raw`, `bionz-target`; docs `PRESET_FORMAT.md`. `target/` is build output - ignore. |
| `lut-converter/` | Python LUT fitting: `lut_core`, `lut_cli`, `lut_gui`, `lut_profiles`, tests, exported golden tables. |
| `android/` | Four Gradle apps: `a7m3_ram_loader` (ILCE-7M3 FW 4.04 USB-OTG Senser/Jiritsu RAM pack loader, `E0867`), `bionz_look_lab` (with `SonySenser.kt`), `cinemahud`, `raw-usb-ref`. |
| `camera-daemon/` | On-camera ARM daemon (`a6400-lived`) with include/module/src/test/tools. |

---

## 10. Research material: `research/`

Preserved prototypes and probes; nothing here is needed to install mods.

| Folder | What it is |
| --- | --- |
| `legacy/` | Early high-level emulator prototypes, run as `python -m research.legacy.<name>`; not fidelity tests. |
| `probes/` | Freestanding ARMv7 read-only probes and build/receipt harness. |
| `reference/` | Local reference assets for the legacy renderer. |
| `reports/` | Hardware telemetry captures cited by code and evidence. |
| `a6100_b3/` | ILCE-6100 libmpr B3 offline Unicorn proofs and receipts; bring your own `libmpr.so`. |
| `zve10/` | Large vendor/device subtree with its own `docs/`, `emulator/`, `pmca/`, `research/`, `retool/`, `tests/`, `scripts/`, `updatershell/`. Start at `research/zve10/docs/COLLABORATION_HANDOFF.md`. |
| `viewunified2-v2b/` | viewUnified2 V2B working material. |

---

## 11. Tests: `tests/`

- Flat `tests/test_*.py` (`740` top-level `test_*.py` files / `749` directory entries,
  `772` `TestCase` modules discovered across subdirectories via `ci_check`
  `test_discovery_guard`) mirroring tool/module names:
  `tools/research/avcam_image.py` -> `tests/test_avcam_image.py` (incl. `test_vcdcodec_*`,
  `test_spica_*`, `test_idtdmm_*`, `test_dmm_*`, `test_idt_*`, `test_uxcscn_*`,
  `test_libmpr_object_replay`, `test_claim_coverage`, `test_mods_ilce6100_ports`,
  `test_rea_ilce6100_*`, `test_mlv2_excl_and_composable`, `test_wbi_map_ilce7m3`,
  `test_a6700_state_compare`).
- Subdirectories: `emulator/`, `qemu_integration/`, `scenarios/` (camera comparison
  cases; `TEMPLATE.md`; hardware runs are opt-in).
- Primary check: `python -m unittest discover -s tests -q`. Skips never count as passes.
- [The PMIC qtest](../tests/test_qemu_clkrst_pmic_uhs_hdmi.py) checks guest
  RESET and SHUTDOWN events. Its [machine fixture](../tests/test_qemu_media.py)
  starts the virtual clock by default. Use `start=False` for prelaunch
  register checks and issue QMP `cont` before using timed peripherals.
- Tests are bounded contracts, not camera equivalence; no test may touch USB or a camera.
- New tests follow the six-tier standard in `docs/TESTING_STANDARD.md` (invariants, state
  matrix/putback, cross-body fail-closed, simulated transport guard, emulation contract,
  frozen predictions/redaction) using stdlib-only helpers in `src/a6400/testing/`.

---

## 12. Naming conventions cheat sheet

| Pattern | Meaning |
| --- | --- |
| `E####` (E0001-E9890) | Evidence record ID. Not globally unique (`133` shared IDs) - qualify with a filename fragment. |
| `C###` | Claim ID across all 31 knowledge-map TOML areas (e.g. `[platform-multidevice] C16`, `[qemu-a6400] C935`) and ILCE-6700 evidence. |
| `U-01`..`U-14` | Tier-1 backlog outcome rows in `docs/map/coverage.toml` (`delivered` / `partial` / `untouched` / `blocked`). |
| `S*`/`O*`/`C*`/`P*`/`D*`/`X*`/`M*`/`V*` | Per-image research-map shard prefixes (`av-cam`, `DFE`/`libObj`, `vcdcodec`, `spica`, `dmm-idt`, `uxcscn`, `libmpr`, `viewUnified2`). |
| `runb25`, `cp-run-047`, `zs11-r1`, `run-cp-link-5` | Run receipt IDs cited by evidence. |
| `UNMAPPED` -> `LOCATED` -> `DECOMPILED`/`DECODED` -> `SPEC_READY`/`CONTRACT` | Item maturity in the research maps. |
| `verified-physical`, `verified-offline`, `inference`, `open`, `refuted`, `retracted` | Knowledge-map claim statuses. |
| `--qemu-peripherals`, `cp-mtg-recv-tick`, `ap-keys`, `pcie-link-gen3`, `dfe-sensor=on` | Opt-in emulator features (default off unless documented). |
| `054C:0322`, `054C:0CAA` | Sony USB vendor/product IDs discussed in USB work. |
| `.md` | Instruction/contributor files are lowercase on disk: `AGENTS.md`, `CONTRIBUTING.md`. |

---

## 13. Search recipes

```powershell
# Subject lookup across every evidence record (address, symbol, E-ID, term)
.\venv\Scripts\python.exe -m tools.research.knowledge_map query <term>

# Which map area covers a record, then read only what it cites
rg -n "E9553" docs/map/sources

# Locate a tool by topic, then its test
rg -l "MTG_RECV" tools/research
rg --files tests | rg "mtg|a6700"

# Shard / ledger lookups in a research map
rg --files docs/avcam-map | rg "S2C"
rg -n "0x63cd9988" docs/dfeout-map

# Symbol resolution
.\venv\Scripts\python.exe -m tools.research.symbol_index --help

# ARM/Thumb analysis: Ghidra MCP (start/status)
.\venv\Scripts\python.exe -m tools.research.ghidra_mcp status --all
```

Rules that save time here:

1. **Map first, evidence second, code third.** The map cites the exact records; the
   records cite the exact tools, runs and artifacts.
2. `rg` is the primary navigation tool; most files are one-purpose and small.
3. Never grep blindly through `artifacts/`, `apps/isp-studio/target/`, `.cache/` or
   `__pycache__/`.
4. When a fact changes, update the knowledge-map TOML and rebuild - do not rewrite old
   evidence.
5. For substantial ARM work prefer Ghidra MCP + strmaps + `symbol_index` over ad-hoc
   disassembly (`docs/DEPENDENCY_WORKFLOW.md`).
6. Ready-made agent workflows live in `.github/skills/` (`avcam-slice-run`,
   `cpmap-slice-run`, `ghidra-dataflow`, `pyghidra-analysis`, `reverify-claims`) and
   `docs/ILCE7C_FAST_DEV.md`.

### Standard RE workflows

| Task | Doc | Main tools |
| --- | --- | --- |
| Resume a boot instead of cold-booting; trace MMIO/PC on a snapshot | `docs/TCG_TRACE_WORKFLOW.md` §1, §3 | `qemu_snapshot`, `emulators/qemu-a6400/tools/warm.py`, rear-panel Save/Restore, `qemu_tcg_trace` + `tcg_trace.c` |
| Find a symbol, its callers, or decompile on demand | `docs/TCG_TRACE_WORKFLOW.md` §2 | `symbol_index` (SQLite index + `PersistentSymbolDaemon`) |
| Port a hook or constant across bodies | `docs/TCG_TRACE_WORKFLOW.md` §4 | `signature_scanner` (13 bodies + ILCE-6400A) |
| Prove a stop without perturbing the guest | `docs/TCG_TRACE_WORKFLOW.md` §5 | `a6700_run` observer-free (E9211 rule) |
| Read or compress huge run logs | `docs/TCG_TRACE_WORKFLOW.md` §6 | `log_store` (`compress`, `verify`, `open_log`) |
| Inventory extracted ELF files and plan an ARM module call chain | [Dependency workflow](DEPENDENCY_WORKFLOW.md#inputs-and-setup) | `elf_inventory --report-dir`, `dependency_plan --inventory`, `artifacts/cache/dependency-planner/` |
| Compare an emulator run against a camera; define a valid run | `docs/VALIDATION.md` | run definition, seven observation dimensions, required negative cases |
| Do live read-only camera work and execute original code in the emulator | `docs/LIVE_CAMERA_EMULATOR_WORKFLOW.md` | `camera_debugger.py`, `devmem_policy`, menu snapshot probes |

---

## 14. Where to start for common tasks

| Task | Start at |
| --- | --- |
| What is known about an address/symbol/E-ID? | `docs/map/README.md`, `knowledge_map query`. |
| Current project state | `docs/CURRENT_STATE.md`, `README.md`. |
| Add support for a new camera body | `docs/ADDING_A_BIONZX_CAMERA.md`, `src/a6400/targets/bodies/`. |
| ILCE-6700 AP/CP work | `docs/a6700-cp/FINDINGS.md` -> `INVENTORY.md` -> `models/<id>-*.md` -> `NEXT_SESSION.md`; `docs/map/qemu-a6700.md`; `emulators/qemu-a6700/AGENTS.md`. |
| av-cam / DFE / vcdcodec / SPICA / DMM / libmpr / libObj / `#uxcscn` / viewUnified2 / CP analysis | Section 4.3 table; `docs/INDEX.md`, `docs/mass_research_backlog.md`, `docs/remaining_opens.md`. |
| QEMU a6400 machine | `emulators/qemu-a6400/README.md`, `STATUS.md`, `docs/map/qemu-a6400.md`. |
| USB / UVC / PTP | `docs/UVC_PTP_STATUS.md`, `docs/CONTRIBUTING_UVC_PTP.md`, `docs/map/usb-*.md`. |
| Mod development or install | `mods/README.md`, `docs/MOD_LOADER_V2_DESIGN.md`, `docs/MOD_MANAGER_GUI.md`. |
| Flasher / Mod Manager install path | `tools/camera_debugger.py`, `tools/research/install_mlv2.py`, `tools/research/reload_mod.py`, `tools/research/package_mlv2_sd.py`, `src/a6400/mod_manager/`, `docs/MOD_MANAGER_GUI.md`. |
| Open Gate / sensor / DFE feature work | `docs/OPEN_GATE_RESEARCH_HANDOFF.md`, `docs/QEMU_OPENGATE_WORKFLOW.md`, `docs/DFEOUT_RESEARCH_MAP.md`, `src/a6400/avcam/`, `tools/kits/opengate_a6400.py`. |
| ISP color / Film Sims / Look Lab | `docs/ISP_TRANSFORM_CATALOG.md`, `docs/BIONZ_LOOK_LAB.md`, `docs/fuji_official_luts.md`, `apps/isp-studio/`, `mods/film_sims/`. |
| Test standards | `tests/README.md`, `docs/TESTING_STANDARD.md`, `docs/VALIDATION.md`. |
| Related upstream work | `docs/RELATED_REPOSITORIES.md`. |
| Host setup / cross-machine | `docs/HOST_SWITCHING.md`, `scripts/bootstrap.ps1`/`.sh`, `project_paths.py`. |
| Safe camera access | `AGENTS.md` §2, `tools/devmem_policy.py`, `docs/NATIVE_USB_DEBUGGER.md`. |

---

## 15. Agentic implementation checklist, hardware red lines & host traps

### 15.1 Hardware safety red lines (never violate)

- **Never read `/dev/stream`:** triggers an immediate camera reboot (`E0297`). Capture
  OSD A/B frames only through `im.elf` process memory (`OP_MEM`, `E0298`,
  `camera_debugger.py snapshot --osd-png`).
- **Never read `/proc/klog` in `OP_EXEC`:** `/proc/klog` is a blocking, destructive stream
  with no EOF. Use protocol-v2 `OP_DMESG` (`camera_debugger.py dmesg`) or
  `busybox dmesg`.
- **Never bulk-scan or `read()` `/dev/mem`:** unmapped/device physical pages trigger
  external aborts that Sony's exception monitor turns into a warm reboot (`E0314`,
  `E0647`). Every `/dev/mem` read must pass `tools/devmem_policy.py` and use single-page
  `SIGBUS`-guarded `tools/native_camera/ro_page.c`.
- **Keep camera writes RAM-only (`/tmp_bt`) unless explicitly authorized:** internal flash
  (`nflasha*`, `/setting`, `/etc`), SD writes (`A:/dev/mmca`), USB mode switches, and
  driver swaps require explicit per-task user go-ahead. Clean up owned `/tmp_bt` helpers
  and verify monotonic `/proc/uptime` + `ping`.
- **Never deploy `SubmenuTest.mod` or cross-body `.mod` / `mlv2.req` files:**
  `SubmenuTest.mod` triggers a known NULL-deref crash (`E0846`).
- **Observer-free stop control (`E9211`):** never record a claim that guest execution
  stops or hangs from a `gdbstub` or single-stepping run without an observer-free control
  run (`tools.research.a6700_run`).

### 15.2 Windows / WSL / Git-worktree execution traps

- **Secondary Git worktrees lack `venv/`:** `venv/` is checkout-local. Check
  `.\venv\Scripts\python.exe` first; if absent in a secondary worktree, use system
  `python`.
- **Windows PowerShell 5.1 shell rules:** do not chain commands with `&&` or `||` (use
  `;` and check `$LASTEXITCODE`), pipe multi-line Python scripts over stdin
  (`@' ... '@ | python -`) so quotes/escapes are not stripped, and fall back to
  `Select-String` / `Get-ChildItem` if `rg` is not on `PATH`.
- **WSL default distro:** on Windows hosts with Docker Desktop, `wsl.exe` can default to
  `docker-desktop-data` (which lacks `arm-linux-gnueabi-gcc`). Pass `-d Ubuntu-24.04` (or
  check `wsl.exe -l -v` / `tools.research.a6700_env`) for cross-compilation and Linux RE.

### 15.3 Pre-PR Definition of Done (`ci_check` guardrails)

Before committing or opening a PR, every agentic change must satisfy:

1. **Syntax & focused tests:** `python -W error -m py_compile` on all touched Python
   files, plus focused unit/contract tests (`docs/TESTING_STANDARD.md`). Offline tests
   must never touch USB.
2. **Test discovery guard:** every `tests/**/test_*.py` module **must** define at least
   one `unittest.TestCase` subclass (no bare top-level `test_*` functions).
3. **Binary & size guard:** every tracked file must be `<= 2 MiB`, with **zero** firmware
   dumps, ELF executables, `.so`, or `.ko` binaries tracked in Git.
4. **Fidelity & language invariants:** strictly **English-only** across code, comments,
   docs, UI strings, and commits; **fail-closed opt-in contracts** (no silent
   zero/success replies, no host-invented UI, no weakened safety guards).
5. **Knowledge-map sync:** if new evidence changes any mapped area, update
   `docs/map/sources/<area>.toml` and run `python -m tools.research.knowledge_map build`
   and `check` in the same change.
6. **Full CI guardrail pass:** `python -m tools.research.ci_check --summary` must report
   **6/6 PASS** (`py_compile`, `test_discovery_guard`, `binary_and_size_guard`,
   `markdown_links`, `status_svg_sync`, `guardrail_tests`).
