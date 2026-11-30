# Tracked `av-cam.bin` Mapping Shards

This directory holds the Git-tracked domain shards (`shards/S*.json`) and lightweight
`denominators.json` (IDs, counts, and metadata only—no proprietary firmware bytes)
for the ILCE-6400 `av-cam.bin` deep-analysis effort.

- **Validate locally:** `python -m tools.research.avcam_dashboard --check --out docs/avcam-map`
- **Do not commit regenerated SVGs in PRs:** `.github/workflows/update-discord-status.yml`
  automatically validates shards, publishes the live `avcam-status.svg` to the
  `status-assets` branch, and updates Discord after every merge to `main`. This avoids
  merge conflicts across parallel research PRs.

`camera-build-xrefs.jsonl` holds the Open Gate (camera build `dd8f8d0c`) addresses translated into
this map's build, with method, `usable` flag and citations (E1883). Regenerate it with
`python -m tools.research.avcam_camera_xrefs`.

`service-roots.tsv` lists the 107 named service thunks and the task, interrupt, alarm and callback
roots at map-build addresses, with the live camera state per task and IRQ (E1895). Regenerate the
underlying tables with `python -m tools.research.avcam_services apply`.

`mode-activity.tsv` gives per-mode (MSC, live view, recording) rates of every av-cam task and LIRO
interrupt with its map-build entry or handler (E1896).

[`zve10-function-names.tsv`](zve10-function-names.tsv) records curated research
names from the [ZV-E10 symbol map](https://github.com/qn06142/zv-e10-re/blob/9b5debdd5f33f18166fb347a5245ac0c3bdeb3d7/research/symbols/avcam.json)
at corresponding ILCE-6400 2.00 Thumb function entries. Both VA columns use
the ORIL base `0x635c6000` with the Thumb bit clear.

| Image | `av-cam.bin` SHA-256 |
| --- | --- |
| ILCE-6400 2.00 updater (map build) | `90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e` |
| ZV-E10 reference | `bc6cba98c1ce5ef9c7692b9701ed855c25958d285a646ef90dc3fdf398f5c4fa` |

Each prefix occurs once in each image and can be checked by subtracting the
ORIL base from the entry VA. The prefix may extend past the return of a
short function. The `exact` rows match through the return. For
`relocated-call`, the full body differs only at the direct call at offset
`0x38`. Following the call in both builds reaches the same GPIO bank
calculation and the `0xfc029020` register family. The names are static
annotations and carry no change to function maturity.

[ZV-E10 function workings](zve10-function-workings.md) documents the checked
register updates, trigger dispatch, and descriptor arithmetic alongside the
a6400 static matches and the runtime questions they leave open.

`leaf-functions.jsonl` is a per-address ledger of small leaf functions (no call, no indirect
branch, bounded paths) whose complete local contract was derived by exhaustive path enumeration
and replayed against the original bytes (E1966, a 200-function pilot; E2113 adds 254 more; E7000 adds 119 more). Each line has the fields of
`setting-functions.jsonl` plus the contract as one line, the direct call that shows the address
is an entry, and the hash of its replay receipt. Check it from the image with
`python -m tools.research.avcam_leaf_specs verify <av-cam.bin> <avcam_map.sqlite> docs/avcam-map/leaf-functions.jsonl`;
`... counts docs/avcam-map/leaf-functions.jsonl` prints the shard totals it stands for.

`dag-functions-*.jsonl` extends that exact symbolic-derivation + zero-stub Unicorn replay ledger across bounded, acyclic direct `BL` and ARM-interworking `BLX #imm` call chains, cross-row `B`/`B.W` continuations, `TBB`/`TBH` switch tables, `.rodata`/`.data` vtable/pointer-table slots, and verified pre-prologue Thumb-2 entries (`tools.research.thumb_dag_contract`, `tools.research.avcam_dag_specs`, E7001, E7003, E7005–E7015; 11,163 rows across `dag-functions-1..13.jsonl`), recording transitive `callees` and `max_call_depth` alongside the replay receipt hash while remaining strictly disjoint from `setting-functions.jsonl` and `leaf-functions.jsonl`. Verify with `python -m tools.research.avcam_dag_specs verify <av-cam.bin> <avcam_map.sqlite> docs/avcam-map/dag-functions-*.jsonl`.

`linked-functions-*.jsonl` records stateless 4-binary linked Unicorn contracts (`av-cam.bin` + `osal_uipc.ko` + `liro.ko` + `backup.ko` initialized against `CX62600_UC2.bin`, `.data` LMA restored, 630 `.init_array` constructors run) verified with non-executable data/scratch/MMIO mappings, `stub_hits == []` across all 209 ORIL service slots, 100% local instruction coverage, and both outcomes of every local conditional branch (`tools.research.avcam_linked_specs`, E7017–E7019; 4,579 rows across `linked-functions-1..3.jsonl`), strictly disjoint from all prior function ledgers. Verify with `python -m tools.research.avcam_linked_specs verify <firmware.tar_unpacked> <avcam_map.sqlite> docs/avcam-map/linked-functions-*.jsonl --prior docs/avcam-map/setting-functions.jsonl docs/avcam-map/leaf-functions.jsonl docs/avcam-map/dag-functions-*.jsonl`.

`linked-v2-functions-*.jsonl` extends that stateless harness into a 6-binary cross-linked Unicorn environment (`av-cam.bin` + `osal_uipc.ko` + `osal_utm.ko` + `liro.ko` + `backup.ko` + `dmm.ko`, real `.rodata`/`.data` C++ `vptr` dispatch, negative-offset-safe 3-level pointer chains, `TBB`/`TBH` switch coverage, and 1-hop callee/GOT scalar field hints; `tools.research.avcam_linked_v2_specs`, E7020–E7022; 6,832 `SPEC_READY` rows across `linked-v2-functions-1..3.jsonl`), while `linked-decompiled-functions-*.jsonl` records partial-branch functions decoded in full and cleanly executed across `>= 2` AAPCS-preserving runs with `stub_hits == []` (E7023–E7026; 8,960 `DECOMPILED` rows across `linked-decompiled-functions-1..4.jsonl`), strictly disjoint from all prior function ledgers. Verify each ledger against prior ledgers with `python -m tools.research.avcam_linked_v2_specs verify <firmware.tar_unpacked> <avcam_map.sqlite> <ledger.jsonl> --prior ...`.

`linked-v3-functions-*.jsonl` (`tools.research.avcam_linked_v3_specs`, E7027–E7029, E7031; 9,059 `SPEC_READY` rows across `linked-v3-functions-1..4.jsonl`) and `linked-v3-decompiled-functions-*.jsonl` (E7030, E7032; 2,661 `DECOMPILED` rows across `linked-v3-decompiled-functions-1..2.jsonl`) add `WitnessBookV3` (`avcam_indirect` `indirect_edge`/`pointer_table`, `service-roots.tsv`, external post-return `B`/`B.W` C++ constructor/destructor alias thunks outside literal pools, and shrink-wrapped pre-prologues `<= 160` bytes) plus per-profile `r12` and VFP `d0..d15` register resets. Verify after `avcam_indirect apply` with `python -m tools.research.avcam_linked_v3_specs verify <firmware.tar_unpacked> <avcam_map.sqlite> <ledger.jsonl> --prior ...`.

`s9r-tag-contracts.jsonl` (`tools.research.avcam_s9r_tag_specs`, E7033; 140 tag contracts across `1,981` string load sites and `590` consumer functions) records 6-binary linked Unicorn consumer replays and local Thumb-2 CFG/PIC-site decodes for Shard `9R` `[TAG]` items (`18` `SPEC_READY` promotions and `122` `LOCATED -> DECOMPILED` promotions). Verify with `python -m tools.research.avcam_s9r_tag_specs verify <firmware.tar_unpacked> <avcam_map.sqlite>`.

`linked-v4-*.jsonl` (`tools.research.avcam_linked_v4_specs`, E7034–E7035; `639` `UNMAPPED -> SPEC_READY` rows in `linked-v4-functions-1.jsonl`, `1,091` `DECOMPILED -> SPEC_READY` upgrades in `linked-v4-upgrades-1.jsonl`, and `6,809` `UNMAPPED -> DECOMPILED` rows in `linked-v4-decompiled-functions-1..4.jsonl`) adds `TPIDRURO`/`addr_limit` thread-context parity, relocated `.data` LMA-to-VMA C++ vtables, low pointer/index scratch chains, dirty-executable `.ko` JIT TB cache invalidation (`ctl_remove_cache`), dynamic `UC_HOOK_MEM_READ` probing, and stack-frame/field-access structural decode. Verify with `python -m tools.research.avcam_linked_v4_specs verify <firmware.tar_unpacked> <avcam_map.sqlite> docs/avcam-map/linked-v4-*.jsonl --prior ...`.

[`live-bss-pointers.tsv`](live-bss-pointers.tsv), [`live-mmio-msc.jsonl`](live-mmio-msc.jsonl), [`live-mmio-msc-vs-liveview.jsonl`](live-mmio-msc-vs-liveview.jsonl),
and [`live-runtime-answers.md`](live-runtime-answers.md) provide policy-verified, cross-build-translated
MSC and Live View ground truth from a physical `ILCE-6400` (`tools.research.avcam_live_oracle`, E2290, E2291).
