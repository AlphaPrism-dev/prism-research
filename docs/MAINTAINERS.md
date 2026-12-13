# Maintainer Guide (`AlphaPrism-dev/prism-research`)

This document covers maintainer-only workflows for `AlphaPrism-dev/prism-research`. For general contribution rules and multi-repo routing, see [CONTRIBUTING.md](../CONTRIBUTING.md).

## Standard batch PR integration workflow

Because branch protection requires heads to be up to date with `main` and `CI Summary` to pass, integrating multiple concurrent PRs one by one causes repeated rebase/conflict cycles across shared shards and generated status files. Integrate open PRs into `main` using this standard workflow:

1. **Snapshot and fetch into an isolated worktree:** List all open PRs (`gh pr list --state open --limit 500`), fetch their head refs (`refs/pull/<n>/head:refs/remotes/pr/<n>`), and create a clean worktree (`git worktree add -b integrate/<batch> <wt> origin/main`).
2. **Merge with `--no-ff` (preserve commit ancestry):** Merge each PR using `git merge --no-ff` (never squash or rebase, so GitHub automatically marks every integrated PR as `Merged` when the integration PR lands on `main`). Resolve overlapping files by role:
   - `docs/avcam-map/shards/*.json`: merge entries by key (`tag`, `page`, `va`, `name`) with a 2-way fallback when a criss-cross merge base is non-JSON, keeping the higher state rank (`UNMAPPED < LOCATED < DECOMPILED < SPEC_READY < MAPPED < VERIFIED`) and preserving updated `functions` counts.
   - `docs/map/sources/*.toml`, `docs/evidence/README.md`, `docs/CURRENT_STATE.md`: combine both sides, verify every `[[claim]]` header is present, and disambiguate colliding evidence IDs with `:fragment` qualifiers.
   - Generated files (`docs/map/*.md`, `docs/map/index.json`, `docs/images/research-status.svg`, `docs/images/avcam-status.svg`, `README.md` status/cache-buster): regenerate deterministically after all merges via `python -m tools.research.knowledge_map build`, `python -m tools.research.render_research_status --write`, and `python -m tools.research.render_avcam_status --write`.
3. **Run local + CI verification before merging to `main`:** Run `knowledge_map check`, `ci_check --summary`, `claim_coverage --check`, `render_research_status --check`, `render_avcam_status --check`, and `tests.test_repository_layout` / `tests.test_research_status_sync`. Push `integrate/<batch>`, open a PR to `main`, and wait for `CI Summary` (including `Guardrails & Layout` and `Emulator Suite` across all platforms) to pass before running `gh pr merge <pr> --merge`.
4. **Clean up branches:** Fast-forward local `main` (`git pull --ff-only origin main`), remove the temporary worktree, delete the integration branch locally and on `origin`, prune `refs/remotes/pr/*`, and confirm `main` is the only local branch.

## Split-boundary guard override (`allow-legacy-split-path`)

The `.github/workflows/split-boundary-guard.yml` workflow blocks PRs that modify frozen pre-split paths (`mods/`, `apps/`, `emulators/`, `installer/`) and posts a routing comment directing contributors to the owning repository (`prism-mods`, `look-lab`, `prism-manager`, or `emulators`).

When a maintainer intentionally updates a frozen path (for example, adding a deprecation banner or migrating/removing legacy test fixtures during Phase 2 cleanup), apply the **`allow-legacy-split-path`** label to the PR and re-run the check.

## Cross-repo contract changes

Per [`AlphaPrism-dev/.github/GOVERNANCE.md`](https://github.com/AlphaPrism-dev/.github/blob/main/GOVERNANCE.md), changes to cross-repo contracts (device identity schema, loader ABI, mod manifest schema, safety contracts) require a decision record and approval from `@ivica00`, merged in dependency order:

`devices` → `prism-loader` → `prism-mods` → `prism-manager` / `look-lab` / `website`
