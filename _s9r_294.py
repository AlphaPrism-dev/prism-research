import json
import subprocess

KEYS = ["unmapped", "located", "decompiled", "spec_ready"]


def counts(rev):
    raw = subprocess.check_output(
        ["git", "show", rev + ":docs/avcam-map/shards/S9R_residue.json"]
    )
    return json.loads(raw)["functions"]


base = counts("3a16cc48588d4de66342a569232c72da72f2c895")
parent = counts("refs/review/pr294^")
tip = counts("refs/review/pr294")
delta = {k: tip[k] - parent[k] for k in KEYS}
expected = {k: base[k] + delta[k] for k in KEYS}
print("base", {k: base[k] for k in KEYS})
print("delta", delta)
print("expected", expected, sum(expected.values()))
