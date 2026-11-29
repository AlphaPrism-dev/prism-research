import json
from pathlib import Path

dups = []


def hook(pairs):
    seen = {}
    for key, value in pairs:
        if key in seen:
            dups.append(key)
        seen[key] = value
    return seen


for name in (
    "docs/avcam-map/shards/S9R_residue.json",
    "docs/avcam-map/shards/S1A_oril_boot_rtos.json",
    "docs/avcam-map/shards/S2B_sensor_readout.json",
    "docs/avcam-map/shards/S2D_codecs_raw_aif.json",
):
    dups.clear()
    json.loads(Path(name).read_text(encoding="utf-8"), object_pairs_hook=hook)
    print(name, dups[:12], "count", len(dups))
