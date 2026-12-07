---
name: viewunified2-v2b
description: Run the BB research workflow for the ILCE-6400 2.00 ViewUnified2 Movie REC layout and ACT_HLG tag.
---

# ViewUnified2 V2B research

Use a Codex thread as the BB origin and integration owner. The named workflow
pins both OMP workers through `acp-omp`. Qwen Flash triages the local evidence
and GLM traces it. The origin model does not select the worker models.

Research two questions. Identify the Movie REC layout binding and check for a
path to the E9319 V2A selector or aspect flag. Locate the code consumers of
`ACT_HLG`. Leave audio and the other V2B tags for separate work.

## Launch

In a fresh checkout, run `bash research/viewunified2-v2b/install.sh` to register
the local project skill and workflow with BB.

1. Read `docs/VIEWUNIFIED2_RESEARCH_MAP.md` and the tracked
   `docs/viewunified2-map/shards/V2B_movie_rec_hlg_audio.json`. Check current
   upstream `main` and open PRs for those two questions. Work from a checkout
   with the merged E9319 evidence and the project skill. Read the evidence
   linked from the map before interpreting V2A.
2. Use the repository's Python environment and a local copy of the ILCE-6400
   2.00 updater library. Select the image path on the same host as the BB
   environment. The collector verifies it against the tracked map SHA-256
   and prints a receipt without modifying the map. The repository's Python
   dependencies are in `requirements.txt`.

   ```sh
   receipt=$(mktemp)
   python .bb/skills/viewunified2-v2b/scripts/collect.py "$image" > "$receipt"
   bb workflows validate --name viewunified2-v2b
   ```

   Stop before launch if either command fails. The workflow validates both ODU
   model selections against the current environment. Check that those models
   are permitted by the OMP configuration in the launch environment.

3. When the user asks to run the research, call `bb_workflow_run` with
   `name: "viewunified2-v2b"` and the parsed receipt as `args`, then emit its
   exact preview directive. The CLI equivalent is:

   ```sh
   bb workflows run --name viewunified2-v2b --args "$(cat "$receipt")"
   ```

   Check `bb workflows status <run-id>` and read bounded history pages in
   thread storage for each slice. Treat a worker failure and an unresolved
   claim as distinct results. Rerun against the same image and source commit
   to reuse prior successful calls when BB's resume rules allow it.

## Verify and integrate

Rerun the collector and the local byte checks relevant to each proposed
finding. Use `tools.research.bl_disasm` for instruction witnesses,
`tools/research/arm_plt.py` for ARM PLT entries and Thumb veneers, and
`readelf -Wr` for actual relocation types. Verify branch targets from
known entry points and distinguish ELF virtual addresses from file offsets.
A verified string reference can support `LOCATED`; require a complete
instruction trace for `DECOMPILED`. Keep unwitnessed bindings open. This
workflow covers static evidence.

The origin thread is the sole writer for integration. When the user requests
repository changes, update only proven rows in the V2B shard and cite their
evidence record. Keep firmware bytes and raw analysis outputs outside Git.
Regenerate affected indexes and status outputs using the repository tools.
Run the ViewUnified2 dashboard and SVG checks, the knowledge map check,
`tests.test_viewunified2_phase0`, and `tools.research.ci_check --summary`.
Before any authorized PR submission, check upstream again for duplicate
claims or an evidence ID collision and regenerate shared status files on
the final base.

Return the run ID, verified observations with rerun commands, unresolved
questions, and the status of any requested shard or PR changes.
