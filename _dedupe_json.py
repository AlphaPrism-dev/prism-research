"""Collapse duplicate JSON object keys by joining string values."""
import json
from pathlib import Path


def hook(pairs):
    out = {}
    for key, value in pairs:
        if key in out and isinstance(out[key], str) and isinstance(value, str):
            if value not in out[key]:
                out[key] = out[key] + " " + value
        else:
            out[key] = value
    return out


path = Path("docs/avcam-map/shards/S2D_codecs_raw_aif.json")
data = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=hook)
path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
print("notes keys", path.read_text(encoding="utf-8").count('"notes"'))
