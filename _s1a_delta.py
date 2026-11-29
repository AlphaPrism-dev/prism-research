import json
import subprocess

KEYS = ["unmapped", "located", "decompiled", "spec_ready"]


def counts(rev):
    raw = subprocess.check_output(
        ["git", "show", rev + ":docs/avcam-map/shards/S1A_oril_boot_rtos.json"]
    )
    return json.loads(raw)["functions"]


parent = counts("refs/review/pr280^")
tip = counts("refs/review/pr280")
print("parent", {k: parent[k] for k in KEYS}, "total", parent["total"])
print("tip", {k: tip[k] for k in KEYS}, "total", tip["total"])
print("delta", {k: tip[k] - parent[k] for k in KEYS})
