# av-cam shards

One JSON file per domain. `tools.research.avcam_indexer build` writes the
initial skeleton; a worker edits only the shard it owns, and
`tools.research.avcam_dashboard` merges them.

Rules:

1. Do not add or remove items. The index database is the denominator; a shard
   that disagrees with it makes the dashboard fail closed.
2. Promote an item only with evidence: `LOCATED` (functions/strings/MMIO found
   and attributed), `DECOMPILED` (control flow, parameters and structures
   written down), `SPEC_READY` (ABI + state machine + test vectors written for a
   clean-room reimplementation).
3. The `auto` block records why the item landed in this shard. Overrule it by
   setting the item's `notes` and moving it in a reviewed change (not by editing
   the generator output of another worker's shard).
4. `functions` is an aggregate: counts of functions by maturity, plus up to 12
   entry points to start from. Per-function names live in the architecture
   reference, not here.
