import json
import subprocess

KEYS = ["unmapped", "located", "decompiled", "spec_ready"]


def counts(rev):
    raw = subprocess.check_output(
        ["git", "show", rev + ":docs/avcam-map/shards/S9R_residue.json"]
    )
    data = json.loads(raw)
    return data["functions"]


before = counts("4d91c08")
parent = counts("refs/review/pr282^")
tip = counts("refs/review/pr282")
print("before", {k: before[k] for k in KEYS}, sum(before[k] for k in KEYS))
print("parent", {k: parent[k] for k in KEYS})
print("tip", {k: tip[k] for k in KEYS})
delta = {k: tip[k] - parent[k] for k in KEYS}
print("delta", delta)
expected = {k: before[k] + delta[k] for k in KEYS}
print("expected", expected, sum(expected.values()))
