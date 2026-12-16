# E1200001 — `ILCE-6700` `cpapp-b.bin` `ISP` & `PIPE` Offline Workpack

- **Date:** 2026-12-13
- **Status:** Fail-closed offline workpack (`cpapp-b.bin` and `a6700-cp.gpr` Ghidra project are absent on this host; `0` fabricated decodes).
- **Inputs:**
  - `docs/a6700-cp/cp-map/shards/ISP.json`
  - `docs/a6700-cp/cp-map/shards/PIPE.json`
  - `docs/a6700-cp/cp-map/cpmap_progress.json`
  - `docs/a6700-cp/cp-map/sim-priority.json`
  - Output artifact: `artifacts/analysis/a6700-cp/isp_pipe_workpack.json`

## 1. Current `ISP` & `PIPE` Denominators & State Breakdown

- **`ISP` (`ISP / imaging pipeline`, image `61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559`):**
  - Counts: `contracts=2`, `pages=24`, `registers=168`, `functions=55`, `intids=30`, `tasks=0`.
  - States: `{'contracts': {'LOCATED': 1, 'UNMAPPED': 1}, 'pages': {'LOCATED': 22, 'DECODED': 2}, 'registers': {'LOCATED': 129, 'DECODED': 39}, 'functions': {'DECODED': 17, 'LOCATED': 38}, 'intids': {'DECODED': 18, 'LOCATED': 12}, 'tasks': {}}`.
- **`PIPE` (`cp-pipe pipeline block`, image `61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559`):**
  - Counts: `contracts=1`, `pages=3`, `registers=485`, `functions=1122`, `intids=1`, `tasks=1`.
  - States: `{'contracts': {'LOCATED': 1}, 'pages': {'DECODED': 2, 'CONTRACT': 1}, 'registers': {'DECODED': 132, 'LOCATED': 353}, 'functions': {'LOCATED': 648, 'DECODED': 474}, 'intids': {'DECODED': 1}, 'tasks': {'LOCATED': 1}}`.

## 2. Next-Session Staging & Execution Commands (When `cpapp-b.bin` + Ghidra Are Available)

1. Run `python -m tools.research.a6700_preflight` and start Ghidra MCP (`python -m tools.research.ghidra_mcp start`).
2. Verify `cpapp-b.bin` SHA-256 matches `61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559`.
3. Query `LOCATED` / `UNMAPPED` functions and MMIO pages in `ISP` and `PIPE` via `tools.research.symbol_index` and Ghidra MCP, then promote verified contracts with Capstone/Unicorn or QEMU co-sim traces.
