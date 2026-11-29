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
and replayed against the original bytes (E1966, a 200-function pilot; E2113 adds 254 more). Each line has the fields of
`setting-functions.jsonl` plus the contract as one line, the direct call that shows the address
is an entry, and the hash of its replay receipt. Check it from the image with
`python -m tools.research.avcam_leaf_specs verify <av-cam.bin> <avcam_map.sqlite> docs/avcam-map/leaf-functions.jsonl`;
`... counts docs/avcam-map/leaf-functions.jsonl` prints the shard totals it stands for.

[`live-bss-pointers.tsv`](live-bss-pointers.tsv), [`live-mmio-msc.jsonl`](live-mmio-msc.jsonl), [`live-mmio-msc-vs-liveview.jsonl`](live-mmio-msc-vs-liveview.jsonl),
and [`live-runtime-answers.md`](live-runtime-answers.md) provide policy-verified, cross-build-translated
MSC and Live View ground truth from a physical `ILCE-6400` (`tools.research.avcam_live_oracle`, E2290, E2291).
