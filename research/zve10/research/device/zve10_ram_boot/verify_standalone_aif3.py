"""Audit independent AIF3 ring captures and their two hardware counters."""
from pathlib import Path
import json
import re
import struct
import sys

import numpy as np

SIZE = 4032 * 574


def verify(folder):
    report = json.loads((folder / "report.json").read_text())
    mode, = set(report["runs"]) & {"sa-live", "sa-tpg"}
    log = report["runs"][mode]
    if report.get("standalone_exit") != 0 or "CLEANED_IDLE" not in log or not re.search(
        r"DMM free rc=00000000 cmd=00008004 status=00000000", log
    ):
        raise ValueError("incomplete cleanup")
    rows = np.array([list(map(int, line.split()[1:])) for line in log.splitlines()
                     if line.startswith("SA_EOF ")], dtype=np.int64)
    n = len(rows)
    if not n or n % 4 or not re.search(
        rf"SA frames={n} irq={n} peak=\d+ active=00000007 errors=00000000 stop=1", log
    ):
        raise ValueError("frame or IRQ count mismatch")
    idx, ticks, ends, rx, drive = rows.T
    residual = (idx % 4 + 1)*SIZE - ends
    if (idx != np.arange(n)).any() or (residual < 0).any() or (residual > 128).any():
        raise ValueError("incorrect DMA slot or cursor")
    frames = []
    for i in range(4):
        data = (folder / f"frame{i}.raw").read_bytes()
        if len(data) != SIZE:
            raise ValueError("incomplete slot")
        a = np.frombuffer(data, dtype="<u2").reshape(574, 2016)
        if np.any(a & 0xc003) or np.any(np.ptp(a, axis=1) == 0):
            raise ValueError("invalid sample packing or constant row")
        frames.append(a)
    changed = [int(np.count_nonzero(a != b)) for a,b in zip(frames, frames[1:])]
    if mode == "sa-tpg":
        tile = struct.pack("<HH",8192,4096)*1008 + struct.pack("<HH",4096,2048)*1008
        if any(a.tobytes() != tile*287 for a in frames):
            raise ValueError("unexpected test pattern")
    elif not all(changed):
        raise ValueError("identical consecutive live frames")
    samples = [line.split()[1:] for line in log.splitlines() if line.startswith("SA_SAMPLE ")]
    if len(samples) != n or n <= 4:
        raise ValueError("missing per-frame sample records")
    for i, (seq, maximum, digest) in enumerate(samples):
        if int(seq) != i or (i >= 4 and int(maximum) <= 4):
            raise ValueError(f"blank or misordered frame {i}")
        if i >= n-4:
            pairs = frames[i % 4].view("<u4")[::19,24::127]
            h = 2166136261
            for value in pairs.flat:
                h = ((h ^ int(value)) * 16777619) & 0xffffffff
            if h != int(digest, 16):
                raise ValueError("download does not match DMA slot")
    if mode == "sa-live" and len({s[2] for s in samples[4:]}) != n-4:
        raise ValueError("repeated live sample grid")
    steps = np.diff(drive[4:]) % 256
    delta = np.diff(ticks[4:])
    print(folder.name, n-4, "frames", "sensor steps", np.unique(steps, return_counts=True),
          "fps", round(2e6 / delta.mean(), 4), "changed samples", changed)
    if np.any(np.diff(rx[4:]) % 256 != 1) or np.any(steps != 2):
        raise ValueError("irregular sensor or IFMT sequence")
    return n-4


if __name__ == "__main__":
    for arg in sys.argv[1:]:
        verify(Path(arg))
