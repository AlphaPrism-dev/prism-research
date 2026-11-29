import json
import subprocess

KEYS = ["unmapped", "located", "decompiled", "spec_ready"]
BASE = "05bf08c20812e4c5e7139cf67e6494966f7e93e0"


def counts(rev, shard):
    raw = subprocess.check_output(["git", "show", rev + ":" + shard])
    return json.loads(raw)["functions"]


base = counts(BASE, "docs/avcam-map/shards/S9R_residue.json")
expected = {k: base[k] for k in KEYS}
for rev in ("refs/review/pr283", "refs/review/pr284"):
    parent = counts(rev + "^", "docs/avcam-map/shards/S9R_residue.json")
    tip = counts(rev, "docs/avcam-map/shards/S9R_residue.json")
    delta = {k: tip[k] - parent[k] for k in KEYS}
    print(rev, delta)
    for k in KEYS:
        expected[k] += delta[k]
print("s9r", expected, sum(expected.values()), "base total", base["total"])

s1 = counts(BASE, "docs/avcam-map/shards/S1A_oril_boot_rtos.json")
parent = counts("refs/review/pr285^", "docs/avcam-map/shards/S1A_oril_boot_rtos.json")
tip = counts("refs/review/pr285", "docs/avcam-map/shards/S1A_oril_boot_rtos.json")
delta = {k: tip[k] - parent[k] for k in KEYS}
print("s1a base", {k: s1[k] for k in KEYS}, "delta", delta)
print("s1a expected", {k: s1[k] + delta[k] for k in KEYS})
