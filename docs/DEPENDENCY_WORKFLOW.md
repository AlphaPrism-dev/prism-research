# Targeted ARM module dependency analysis

Use this workflow before substantial new module call-chain analysis. It is static research; it does not execute firmware or supply a guest response.

## Inputs and setup

Run the tools from the project root with the packages in
[`requirements.txt`](../requirements.txt). The static graph needs only the local
extraction and its inventory. No Ghidra session is required.

For the standard ILCE-6400 extraction in `firmware/extracted_a6400`, run
`python -m tools.research.elf_inventory`. Include both `firmware.tar_unpacked` and
`updater.img_unpacked`. The default report in `artifacts/inventory/` uses the
original Windows path ordering and CRLF bytes on every host. The tool checks the
result against [the firmware.elf pin](map/inventories.toml) before writing either
file. Missing inputs, zero parsed ELFs and a different digest leave both files intact.

For another extraction directory or a partial tree, choose a new report directory
under `artifacts/`. This example uses the packaged ILCE-6400 2.00 Backup module.

```sh
python -m tools.research.elf_inventory --root firmware/extracted_ILCE6400V200 --report-dir artifacts/analysis/NEW_ELF
python -m tools.research.dependency_plan --inventory artifacts/analysis/NEW_ELF/elf-inventory.json --target firmware/extracted_ILCE6400V200/firmware.tar_unpacked/0700_part_image/dev/nflasha15_unpacked/kmod/backup.ko --function Backup_read --depth 1 --max-nodes 12 --report-dir artifacts/analysis/NEW_BACKUP_PLAN
```

Inspect the parse errors and input identities before using a separate inventory.
Its paths reflect that extraction. An absent provider in a partial tree is unknown.

## Start from a known boundary

From the project root in PowerShell, using a new report directory:

```powershell
.\venv\Scripts\python.exe -m tools.research.dependency_plan --target firmware/extracted_a6400/firmware.tar_unpacked/0700_part_image/dev/nflasha15_unpacked/kmod/dmm.ko --pc-offset 0x50e0 --depth 1 --max-nodes 12 --report-dir artifacts/analysis/NEW_DMM_PLAN
```

`--pc-offset` is a **.text-relative module offset**, not a process/kernel virtual address. Alternatively use `--function dmm_timer_GetSyscnt`; repeat `--function` for multiple roots. Do not pass a raw runtime PC without first identifying the mapped module and translating it.

The tool writes:

- `summary.md`: function counts, bounds and cache reuse.
- `plan.json`: original instruction evidence, direct-call edges, data literals/strings, unresolved calls, candidate provider modules, input hashes and retained REA references.
- `rea-commands.sh` (macOS and Linux) or `rea-commands.ps1` (Windows via WSL) lists
  optional legacy REA batches with at most 48 queries each. The planner only writes
  the commands. Review the targets, procedures and local provider configuration
  before using any batch.

Default traversal stays in the selected module. `--cross-module` follows a uniquely named candidate function definition across module files; it does **not** prove exports, module load state or successful linking. Ambiguous providers remain candidates. Depth is limited to 0–5; the graph allows 1–128 functions and reports truncation explicitly. Each decoded function is capped at 16 KiB.

Only ELF32 little-endian **ARM ET_REL** module functions are supported initially. Thumb, raw kernels, application ET_DYN/ET_EXEC and indirect/IPC dispatch remain explicit research boundaries. Data references are static literal/relocation observations, not validated runtime contents or complete pointer graphs.

## Two cache layers

Static function analysis lives under `artifacts/cache/dependency-planner/`. Its key includes input SHA-256, function identity, analyzer/helper source hashes and Capstone/pyelftools versions. Every run verifies original input bytes before accepting cached analysis. Cached payload checksums detect corruption; rejected entries are recomputed and counted. Analyzer changes invalidate their own namespace automatically. Do not edit firmware hashes to obtain a hit.

REA evidence is reused from successful retained batches under `artifacts/tools/rea/`. Reuse requires completed status, verified unchanged source, exact subject digest, operation, procedure, the selected Ghidra version and one unambiguous analysis profile. The current toolchain uses Ghidra 12.2; `rea_wsl_batch --toolchain legacy` selects 12.1.4 and its retained results. Versions are never silently interchanged. Changed evidence files, failed batches, subject/query mismatches, incompatible profiles and escaping references are rejected. Reused results keep their original evidence/profile and receive a `reused_evidence` provenance record in the new manifest. A cache hit is not a new decompilation. See [toolchain qualification and rollback](TOOLCHAIN.md).

The [legacy launcher](REA_WORKFLOW.md) runs natively on POSIX or inside WSL with
`--reuse-evidence`. Missing results share one MCP session per batch. With a full
cache hit the launcher starts no REA/Ghidra process. Each run creates a new report
directory and rechecks the target hash afterward.

## Verified example

`artifacts/analysis/dmm-plan-verified-warm/summary.md` records **2 static cache hits, zero misses, and 4/4 retained REA queries** for DMM's timer boundary. The corresponding earlier mixed batch reused one query and executed three missing queries. `artifacts/tools/rea/plan-a7894980dd6e3768-0/manifest.json` demonstrates a completed four-query all-cache run without `initialize.json` or `open.json`.

`artifacts/analysis/dmm-dependency-cross-module/plan.json` shows a bounded eight-function graph reaching `osal_uipc.ko`; `truncated: true` records the cap. Do not interpret a graph cap or unresolved edge as a missing firmware function.

This workflow reduces repeated disassembly/decompilation. It cannot recover unsupplied `/setting/ulogio.bin`, establish unknown register values or turn static candidates into authentic runtime state. Continue using original-instruction experiments and the evidence rules before implementing responses.

For Thumb-2 `ET_DYN`/`ET_EXEC` user-space libraries (`im.elf`, `libObj.so`, `viewUnified2.so`), instant symbol/callgraph lookups and persistent WSL2 Ghidra decompilation caching are indexed via `tools.research.symbol_index`; for dynamic verification on resumed snapshots, see [TCG_TRACE_WORKFLOW.md](TCG_TRACE_WORKFLOW.md).
