import json
import subprocess
from collections import Counter
from pathlib import Path

KEYS = ["unmapped", "located", "decompiled", "spec_ready"]
REVS = [
    "refs/review/pr248",
    "refs/review/pr249",
    "4e6cfdeca76b7d9c608ef7deff698c9467f87aee",
    "refs/review/pr254",
    "refs/review/pr256",
    "refs/review/pr257",
    "refs/review/pr265",
    "refs/review/pr267",
    "refs/review/pr276",
    "refs/review/pr282",
]


def counts(rev):
    raw = subprocess.check_output(["git", "show", rev + ":docs/avcam-map/shards/S9R_residue.json"])
    return json.loads(raw)["functions"]


base = counts("origin/main")
expected = {k: base[k] for k in KEYS}
for rev in REVS:
    try:
        current = counts(rev)
    except subprocess.CalledProcessError:
        print("skip", rev)
        continue
    delta = {k: current[k] - base[k] for k in KEYS}
    if any(delta.values()):
        print(rev[:16], delta)
        for key in KEYS:
            expected[key] += delta[key]
print("expected", expected, "sum", sum(expected.values()), "total", base["total"])

path = Path("docs/avcam-map/shards/S9R_residue.json")
text = path.read_text(encoding="utf-8")
start = text.index('  "functions": {')
end = text.index('  "notes":', start)
block = """  "functions": {
    "total": %d,
    "unmapped": %d,
    "located": %d,
    "decompiled": %d,
    "spec_ready": %d,
    "entry_points": []
  },
""" % (base["total"], expected["unmapped"], expected["located"], expected["decompiled"], expected["spec_ready"])
path.write_text(text[:start] + block + text[end:], encoding="utf-8", newline="\n")

for name in ["docs/map/sources/qemu-a6400.toml", "docs/map/sources/imaging-pipeline.toml", "docs/map/sources/qemu-a6700.toml"]:
    ids = [ln.split('"')[1] for ln in Path(name).read_text(encoding="utf-8").splitlines() if ln.startswith('id = "C')]
    dup = [k for k, v in Counter(ids).items() if v > 1]
    print(name, "dupes", dup, "max", max(int(i[1:]) for i in ids) if ids else None)

readme = Path("docs/evidence/README.md").read_text(encoding="utf-8")
for eid in ["E1838", "E1846", "E1850", "E1855", "E1858", "E1860", "E9212"]:
    print(eid, readme.count("[" + eid + "]"))
print("markers", "<<<<<<<" in readme)
