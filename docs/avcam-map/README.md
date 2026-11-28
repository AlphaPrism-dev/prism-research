# Tracked `av-cam.bin` Mapping Shards

This directory holds the Git-tracked domain shards (`shards/S*.json`) and lightweight
`denominators.json` (IDs, counts, and metadata only—no proprietary firmware bytes)
for the ILCE-6400 `av-cam.bin` deep-analysis effort.

- **Validate locally:** `python -m tools.research.avcam_dashboard --check --out docs/avcam-map`
- **Do not commit regenerated SVGs in PRs:** `.github/workflows/update-discord-status.yml`
  automatically validates shards, publishes the live `avcam-status.svg` to the
  `status-assets` branch, and updates Discord after every merge to `main`. This avoids
  merge conflicts across parallel research PRs.
