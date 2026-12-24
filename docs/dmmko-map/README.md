# `dmmko-map` Tracked Shards

Fail-closed Phase 0 shards for the **`dmm.ko` Kernel Module** mass-research project.

- Overview: [docs/DMMKO_RESEARCH_MAP.md](../DMMKO_RESEARCH_MAP.md)
- Denominators: [denominators.json](denominators.json)
- Progress report: [dmmko_progress.md](dmmko_progress.md) / [dmmko_progress.json](dmmko_progress.json)
- Contributor prompt: [PROMPT.txt](PROMPT.txt)
- Shards: `shards/K1A_module_config_abi.json` .. `shards/K9R_residue.json`

Validate with:

```powershell
py -3.15 -m tools.research.dmmko_dashboard --check --out docs/dmmko-map
py -3.15 -m tools.research.render_dmmko_status --check
```
