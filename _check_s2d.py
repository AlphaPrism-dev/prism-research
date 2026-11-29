import json
from pathlib import Path

path = Path("docs/avcam-map/shards/S2D_codecs_raw_aif.json")
text = path.read_text(encoding="utf-8")
json.loads(text)
# Duplicate keys inside one object survive json.loads; flag repeated keys at the same indent run.
print("bytes", len(text))
print("state count", text.count('"state"'))
