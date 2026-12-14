# Contributing to AlphaPrism (`prism-research`)

Thank you for contributing to AlphaPrism! Before opening an issue or pull request, check the repository map below to make sure your contribution lands in the right repository.

## Where does my contribution belong?

The `AlphaPrism-dev` organization is split into focused repositories. **Please open issues and PRs directly in the owning repository:**

| What you want to work on | Repository | Maintainer |
| :--- | :--- | :--- |
| Reverse engineering, evidence records (`docs/evidence/`), knowledge & binary maps (`docs/map/`, `docs/*-map/`), research tools (`tools/research/`), Unicorn contracts (`src/a6400/`) | [`AlphaPrism-dev/prism-research`](https://github.com/AlphaPrism-dev/prism-research) *(this repo)* | `@ivica00` |
| Official & community camera mods, mod manifests, release index | [`AlphaPrism-dev/prism-mods`](https://github.com/AlphaPrism-dev/prism-mods) | `@ivica00` |
| SD ELF Loader, platform payloads, target hook tables, Mod Loader v2 SDK | [`AlphaPrism-dev/prism-loader`](https://github.com/AlphaPrism-dev/prism-loader) | `@doughn0` |
| QEMU machines, C peripheral models, overlays, TCG plugins (`qemu-a6400`, `qemu-a6700`, etc.) | [`AlphaPrism-dev/emulators`](https://github.com/AlphaPrism-dev/emulators) | `@ivica00` |
| Cross-platform Mod Manager desktop client, installer, shared core | [`AlphaPrism-dev/prism-manager`](https://github.com/AlphaPrism-dev/prism-manager) | `@alexscemo` |
| BIONZ Look Lab desktop/Android apps and LUT converter | [`AlphaPrism-dev/look-lab`](https://github.com/AlphaPrism-dev/look-lab) | `@FokC352` |
| Content-addressed Sony camera firmware identity database & capabilities | [`AlphaPrism-dev/devices`](https://github.com/AlphaPrism-dev/devices) | `@ivica00` |
| User guides, per-body support pages, mod catalogue website | [`AlphaPrism-dev/website`](https://github.com/AlphaPrism-dev/website) | `@Knallli` |
| Multi-repo bootstrap, `repos.lock`, shared dev/agent workspace | [`AlphaPrism-dev/workspace`](https://github.com/AlphaPrism-dev/workspace) | `@ivica00` |

> [!WARNING]
> **Frozen pre-split paths in `prism-research`:** Directories `mods/`, `apps/`, `emulators/`, and `installer/` are retained temporarily for legacy test compatibility only. PRs touching those paths are blocked by CI unless explicitly approved by a maintainer (`allow-legacy-split-path`). Send mod, app, and emulator changes to their dedicated repositories above.

## Multi-repo development (`AlphaPrism-dev/workspace`)

If your work spans two or more repositories (for example, adding a firmware identity, loader hooks, and a mod):

1. Clone [`AlphaPrism-dev/workspace`](https://github.com/AlphaPrism-dev/workspace) and run `bootstrap.ps1` (Windows) or `bootstrap.sh` (macOS/Linux). It clones all sibling repositories side by side (no Git submodules) and links a shared Python virtual environment.
2. Open linked pull requests in each affected repository and merge them in dependency order:
   `devices` → `prism-loader` → `prism-mods` → `prism-manager` / `look-lab` / `website`
3. Keep raw research evidence, decompiled analysis notes, and firmware maps exclusively in `prism-research`.

## Coordinating research in `prism-research`

- Check [the `prism-research` issue tracker](https://github.com/AlphaPrism-dev/prism-research/issues) before starting substantial research. Use one tracking issue per camera model or workstream, recording firmware revisions, verified evidence links, and remaining boundaries.
- Open a draft pull request as soon as you have a verified partial finding.
- Preserve author attribution and link upstream evidence when incorporating community findings. All contributions follow the [MIT License](LICENSE).

### Multi-device BIONZ X & BIONZ XR support

- **Canonical firmware identities & capability records** belong in [`AlphaPrism-dev/devices`](https://github.com/AlphaPrism-dev/devices).
- **Read-only probes, evidence receipts, and `Unicorn` target profiles** live in `prism-research`. Start with [docs/ADDING_A_BIONZX_CAMERA.md](docs/ADDING_A_BIONZX_CAMERA.md). A partial, honest profile with a receipt is a valid contribution; a complete guess is not.

### UVC / PTP workstreams

Start with [docs/CONTRIBUTING_UVC_PTP.md](docs/CONTRIBUTING_UVC_PTP.md) for scoped tasks, acceptance criteria, and labels (`uvc`, `ptp`, `good first issue`, `boundary`).

## Research & code quality rules

- Read [AGENTS.md](AGENTS.md), the relevant evidence, and the [research workflow](docs/LIVE_CAMERA_EMULATOR_WORKFLOW.md).
- Preserve original inputs and default policy baselines. Stop explicitly at unsupported behavior; never replace unknown services with silent success values or host-written camera decisions.
- Keep physical observations, original-code execution, fixture results, and inferences clearly separated. Record firmware/input hashes, exact commands, results, failures, and remaining boundaries in `docs/evidence/` for material findings.
- **No proprietary binaries or dumps:** Never commit firmware, extracted binaries (`.bin`, `.elf`, `.ko`, `.so`, `.img`), backups, raw RAM captures, credentials, or generated payloads. Use constructed fixtures.
- **No raw decompiled code or bulk disassembly dumps:** Do not commit full Ghidra/IDA decompiled C functions or bulk disassembly dumps. Document addresses, symbol names, register maps, struct layouts, and plain-English behavioral contracts instead.
- **Ids of new records and claims:** Take them from `python -m tools.research.knowledge_map next-ids --area <map area>` (for example `E2300001`, file `docs/evidence/2300001-<slug>.md`, claim `C2300001`). Do not pick the next four-digit number by hand (`knowledge_map check` refuses new four-digit ids; `knowledge_map renumber` converts one). Details: [`docs/map/README.md`](docs/map/README.md#ids).
- **English-only policy:** Use English exclusively for all documentation, evidence records, code comments, docstrings, UI strings, pull requests, and commit messages.

## Validate locally

No camera is needed for ordinary checks. Use Python 3.11+ (see [docs/TOOLCHAIN.md](docs/TOOLCHAIN.md) and optional [requirements-tools.txt](requirements-tools.txt)) and run from the repository root:

```bash
# Install pinned offline dependencies
python -m pip install -r requirements.txt

# Fast stdlib guardrails (matches the CI "Guardrails & Layout" job)
python -m tools.research.ci_check --summary
python -m tools.research.knowledge_map check
python -m tools.research.claim_coverage --check

# Full offline test suite
python -m unittest discover -s tests -q
```

- Run focused checks during development and the full suite after substantive code changes.
- A suite reported as `OK (skipped=N)` has **not** validated the skipped checks. Before pushing, note which checks passed on which platform and why any were skipped; never relax hash or assertion guards.
- Local captured-boot tests read `emulators/qemu-a6400/inputs.local.json` (git-ignored; never commit workstation paths or firmware).
- To opt into unpacked-library integration tests locally, set `A6400_UNPACKED_ROOT` to your local unpacked firmware directory:

```powershell
$env:A6400_UNPACKED_ROOT = (Resolve-Path .\firmware).Path
python -m unittest tests.test_callgraph tests.test_capability_path tests.test_cmd_search tests.test_cross_model_platform tests.test_elf_symbols tests.test_fb0_absence tests.test_ipc_edges tests.test_update_chain -v
```

### Pylance MCP

If `pylanceRunCodeSnippet` reports `workspaceRoot is required`, call `pylanceWorkspaceRoots` and pass the returned repository URI as `workspaceRoot`. `workingDirectory` controls where the snippet runs, not which workspace Pylance uses.

## Documentation & status sync

`README.md` and `docs/images/research-status.svg` are checked against `STATUS_SNAPSHOT` in `tools/research/a6400_status_data.py`. When a milestone updates the latest evidence ID or recorded suite count, update that data module, regenerate the SVG with `python -m tools.research.render_research_status --write`, and verify with `--check`.

## Physical experiments

Device operations require explicit scope and a reviewed plan. Preserve receipts before cleanup and verify restoration rather than inferring it from a host timer. Emulator SD access stays read-only. Never format, flash, replace drivers, or activate experimental UVC in routine tests. The owner-only authorizations in [AGENTS.md](AGENTS.md) are **not** blanket permission for contributors to write to a camera.

## Pull requests

Explain the problem, resulting behavior, evidence, and validation. Link the relevant issue/evidence, state which paths are simulated vs. physically verified, and list remaining limits. Keep unrelated changes in separate PRs.

For maintainers integrating concurrent PRs or using the `allow-legacy-split-path` override, see [docs/MAINTAINERS.md](docs/MAINTAINERS.md).
