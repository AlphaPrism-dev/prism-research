import json
import subprocess

KEYS = ["unmapped", "located", "decompiled", "spec_ready"]


def counts(rev):
    raw = subprocess.check_output(["git", "show", rev + ":docs/avcam-map/shards/S9R_residue.json"])
    return json.loads(raw)["functions"]


base = counts("origin/main")
print("main", {k: base[k] for k in KEYS})
expected = {k: base[k] for k in KEYS}
for rev in (
    "refs/review/pr297",
    "refs/review/pr299",
    "refs/review/pr306",
    "refs/review/pr307",
):
    tip = counts(rev)
    if rev == "refs/review/pr297":
        parent = base
    else:
        parent = counts(rev + "^")
    delta = {k: tip[k] - parent[k] for k in KEYS}
    print(rev, "tip", {k: tip[k] for k in KEYS}, "delta", delta)
    for k in KEYS:
        expected[k] += delta[k]
print("expected", expected, sum(expected.values()))
