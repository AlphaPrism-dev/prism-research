"""Renumber colliding evidence ids and repair claim headers."""
import json
import re
from pathlib import Path

RANK = {"UNMAPPED": 0, "LOCATED": 1, "DECOMPILED": 2, "SPEC_READY": 3}

renames = {
    "1884-avcam-gamma-table-interpolation-helpers.md": ("1887", "E1884", "E1887"),
    "1910-avcam-task-semaphore-flag-service-contract.md": ("1916", "E1910", "E1916"),
    "1911-avcam-pbl-dmac-runtime-driver-contract.md": ("1917", "E1911", "E1917"),
    "1912-avcam-entry-pre-call-contract.md": ("1918", "E1912", "E1918"),
}
root = Path("docs/evidence")
for name, (num, old, new) in renames.items():
    src = root / name
    text = src.read_text(encoding="utf-8").replace(old, new)
    dest_name = num + name[4:]
    (root / dest_name).write_text(text, encoding="utf-8")
    src.unlink()
    print("renamed", dest_name)

readme = Path("docs/evidence/README.md").read_text(encoding="utf-8")
for name, (num, old, new) in renames.items():
    readme = readme.replace(f"[{old}]({name})", f"[{new}]({num}{name[4:]})")
Path("docs/evidence/README.md").write_text(readme, encoding="utf-8")

replacements = [
    (
        Path("docs/map/sources/qemu-a6400.toml"),
        [
            ('  "E1886",\n  "E1885",\n  "E1884",', '  "E1886",\n  "E1885",\n  "E1887",'),
            ('  "E1909",\n  "E1912",', '  "E1909",\n  "E1918",'),
            ('evidence = ["E1912", "E1907", "E0765"]', 'evidence = ["E1918", "E1907", "E0765"]'),
            ('evidence = ["E1910", "E1906"]', 'evidence = ["E1916", "E1906"]'),
            ('evidence = ["E1911", "E1907"]', 'evidence = ["E1917", "E1907"]'),
            ('evidence = ["E1884"]', 'evidence = ["E1887"]'),
        ],
    ),
    (
        Path("docs/map/sources/imaging-pipeline.toml"),
        [
            ('  "E1885",\n  "E1884",', '  "E1885",\n  "E1887",'),
            ('evidence = ["E1884"]', 'evidence = ["E1887"]'),
        ],
    ),
]


def repair_claims(text):
    lines = text.splitlines()
    ids = []
    for line in lines:
        match = re.fullmatch(r'id = "C(\d+)"', line)
        if match:
            ids.append(int(match.group(1)))
    nxt = max(ids) + 1 if ids else 1
    seen = set()
    out = []
    for line in lines:
        match = re.fullmatch(r'id = "C(\d+)"', line)
        if match:
            prev = ""
            for earlier in reversed(out):
                if earlier.strip():
                    prev = earlier.strip()
                    break
            if not prev.startswith("[["):
                out.append("[[claim]]")
            number = int(match.group(1))
            if number in seen:
                while nxt in seen:
                    nxt += 1
                number = nxt
                nxt += 1
                line = 'id = "C%d"' % number
            seen.add(number)
        out.append(line)
    return "\n".join(out) + "\n"


for path, pairs in replacements:
    text = path.read_text(encoding="utf-8")
    for old, new in pairs:
        count = text.count(old)
        if count != 1:
            raise SystemExit("%s count %s for %s" % (path, count, old[:40]))
        text = text.replace(old, new, 1)
    path.write_text(repair_claims(text), encoding="utf-8")
    print("toml", path.name)

shard = Path("docs/avcam-map/shards/S9R_residue.json")
text = shard.read_text(encoding="utf-8")
start = text.index('  "functions": {')
end = text.index('  "notes":', start)
block = '''  "functions": {
    "total": 56782,
    "unmapped": 56179,
    "located": 86,
    "decompiled": 437,
    "spec_ready": 80,
    "entry_points": []
  },
'''
shard.write_text(text[:start] + block + text[end:], encoding="utf-8")
print("s9r")


def hook(pairs):
    out = {}
    states = [value for key, value in pairs if key == "state"]
    best = max(states, key=lambda item: RANK.get(item, -1)) if len(states) > 1 else None
    for key, value in pairs:
        if key == "state" and best is not None:
            out[key] = best
            continue
        if key in out and isinstance(out[key], str) and isinstance(value, str) and value not in out[key]:
            out[key] = out[key] + " " + value
        else:
            out[key] = value
    return out


for path in Path("docs/avcam-map/shards").glob("*.json"):
    raw = path.read_text(encoding="utf-8")
    if raw.count('"notes"') == raw.count("\n") and '"state"' not in raw:
        continue
    data = json.loads(raw, object_pairs_hook=hook)
    dumped = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    if dumped != raw:
        # Only rewrite shards that had duplicate keys. json.loads drops them,
        # so compare key counts.
        if raw.count('"unmapped"') > 1 or raw.count('"notes"') > json.loads(raw).get("items", {}).__repr__().count("notes"):
            pass
    # Detect duplicate keys by a second parse difference in raw count of "notes"
    # versus the hook result. Rewrite when the raw file has more notes keys
    # than the deduped document.
    def count_key(doc, key):
        return json.dumps(doc).count('"%s"' % key)

    if raw.count('"notes"') > count_key(data, "notes") or raw.count('"state"') > count_key(data, "state") or raw.count('"unmapped"') > 1:
        path.write_text(dumped, encoding="utf-8")
        print("deduped", path.name)
