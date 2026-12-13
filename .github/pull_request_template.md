## Repository Scope

- [ ] This PR belongs in **`prism-research`** (reverse engineering, evidence records, knowledge/binary maps, research tools, or Unicorn contracts) — not in `prism-mods`, `prism-loader`, `emulators`, `prism-manager`, `look-lab`, `devices`, or `website` (see [`CONTRIBUTING.md`](CONTRIBUTING.md))
- [ ] This PR does not modify frozen pre-split copies under `mods/`, `apps/`, `emulators/`, or `installer/` (or has maintainer approval via `allow-legacy-split-path`)

## Summary

<!-- Describe what changed and why. Link any relevant E0xxx evidence record or issue. -->
<!-- For camera work, link the model's tracking issue. Credit anyone whose research or code this PR incorporates and link the original work or evidence. -->

## Verification

- [ ] `python -m tools.research.ci_check --summary` passed locally
- [ ] `python -m unittest discover -s tests -q` passed (or note hardware/firmware-gated skips)
- [ ] If status or evidence changed, ran `python -m tools.research.render_research_status --write`, reviewed the diff and reran with `--check`

## Safety & Fidelity Guardrails

- [ ] No proprietary firmware, raw dumps, `.bin`/`.elf`/`.ko`/`.so`/`.img` files, or secrets included
- [ ] Observations, inferences, fixtures, and physical verification remain clearly separated
- [ ] Any new hardware/emulator contracts are opt-in and preserve default boundaries
