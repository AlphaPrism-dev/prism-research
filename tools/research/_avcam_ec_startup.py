"""Original-code startup comparison and omission controls for the Python Unicorn harness."""
from __future__ import annotations

from collections import Counter
import gc
from hashlib import sha256

import unicorn as uc
from unicorn import arm_const as arm

from tools.research import _avcam_ec_next_frame as nxt, _avcam_ec_witness as w
from tools.research import _avcam_ec_startup_log as logs
from tools.research._avcam_ec_kernel import DATA, FRAME, GOT, ORIL_BASE, SOURCE, check, stock
from tools.research._avcam_ec_startup_machine import SYNC_BASE, SYNC_END, Startup

OMISSIONS = {"b091": "rotate", "b095": "report", "b096": "slot4", "b098": "af", "b110": "sync"}


class Observation:
    """Observe the original status stores, response reports and conditional bypass."""

    def __init__(self, g):
        self.g = g
        self.earlier = []
        self.later = []
        self.by_pc = {logs.SITES[name]: name for name in (
            "reply3", "match", "assign", "source", "syncFlag", "firstResult", "secondFlag", "publish",
            "flags", "before", "gateB",
        )}
        for pc in self.by_pc:
            g.hook(uc.UC_HOOK_CODE, self.observe, pc, pc)

    def observe(self, vm, pc, _width, _data):
        name = self.by_pc[pc]
        read = self.g.kernel.read

        def r(index):
            return vm.reg_read(arm.UC_ARM_REG_R0 + index)

        if name == "source":
            self.earlier.append((name, r(2), r(3), read(r(3) + 0x150, 28)))
        elif name == "syncFlag":
            self.earlier.append((name, r(3), r(6), read(r(6), 16), read(r(6) + 80, 4)))
        elif name == "secondFlag":
            self.earlier.append((name, r(3), r(5), read(r(3) + 0x84C, 24)))
        elif name in ("firstResult", "publish"):
            self.earlier.append((name, r(2)))
        elif name == "reply3":
            self.earlier.append((name, r(1), r(3)))
        elif name == "match":
            self.earlier.append((name, read(logs.SEQ, 76)))
        elif name == "assign":
            self.earlier.append((name, r(1), r(2), r(3), r(4)))
        elif name == "flags":
            self.later.append((name, read(0x6449DEF3, 35)))
        elif name == "before":
            self.later.append((name, read(logs.JOB + 0x200, 8), read(logs.JOB + 0x238, 8)))
        elif name == "gateB":
            self.later.append((name, r(3)))

    def compare(self, proof):
        # Keep private data out of mismatch reports.
        check(tuple(self.earlier) == proof.earlier, True, "IDT publications, twelve responses and assignments")
        check(tuple(self.later) == proof.later, True, "status words and worker entry")


def execute(dev, image, cut, delivery, *, traced, omit=None):
    """The guest has access to the pause and at most one intervening AF input."""
    g = Startup(dev, image, cut)
    try:
        g.start()
        services = nxt.Statuses(g) if traced else None
        inputs = Observation(g) if traced else None
        prior, status = g.prepare(delivery, omit=omit)
        run = nxt.advance(g, prior, traced=traced, startup=True)
        result, buffers, _, _ = run
        result.update(status, phase=cut.phase, delivered=delivery is not None and omit != "af",
                      records_sha256=sha256(b"".join(buffers)).hexdigest(),
                      sync_sha256=sha256(g.kernel.read(SYNC_BASE, SYNC_END - SYNC_BASE)).hexdigest() if prior[2] else None)
        check(g.kernel.read(GOT, 4096 - (GOT & 4095)) == image[GOT - ORIL_BASE:(GOT | 4095) + 1 - ORIL_BASE],
              True, "GOT integrity")
        if services:
            result["services"] = services.report(prior)
        return run, inputs
    finally:
        g.close()


def verify_result(run, observed, proof):
    nxt.compare(*run, proof.next_frame)
    check(run[0]["suppressed"], proof.suppressed, "worker execution")
    if observed:
        observed.compare(proof)
    return run[0]


def contrast(label: str, other: dict, base: dict) -> dict:
    """Require the predicted failure signature even when the final fields agree."""
    check(other["counts"], base["counts"], f"{label} unchanged shutter triple")
    if label == "rotate":
        check((other["slot3"], base["slot3"]), (0x480, 0), "unpublished response")
    elif label == "slot4":
        check((other["slot4"], base["slot4"]), (0x580, 0x502), "stale slot 4")
    elif label == "report":
        check((other["cursor"], base["cursor"]), ((32, 32), (32, 42)), "script progress")
        check((other["slot2"], base["slot2"]), (0x32E, 0x302), "missing mode transition")
    elif label == "sync":
        check((other["suppressed"], base["suppressed"]), (True, False), "unreleased exposure job")
    elif label == "af":
        check((other["af"], base["af"]), (4, 0), "undelivered AF mode")
        check((other["outputs"][3], base["outputs"][3]), (2, 4), "effect on later auxiliary word")
    else:
        raise ValueError(f"Unknown startup control {label}")
    check(other["records_sha256"] != base["records_sha256"], label in ("report", "sync", "af"),
          f"{label} effect on exposure records")
    check(other["outputs"] != base["outputs"], label == "af", f"{label} auxiliary change")
    keys = ("rotated", "cursor", "slot2", "slot3", "slot4", "af", "suppressed", "outputs", "records", "records_sha256")
    return {name: other[name] for name in keys if other[name] != base[name]}


def check_differences(label, other, reference):
    """Compare every byte, including the two copies outside the converter inputs."""
    check(tuple(map(len, other)), (32, 32), "two omission records")
    check(tuple(map(len, reference)), (32, 32), "two comparison records")
    changes = [(i, j, x, y) for i in range(2) for j, (x, y) in enumerate(zip(other[i], reference[i]))
               if x != y]
    required = {
        "report": [(bank, offset, 0x12, 0xE6) for bank in (0, 1) for offset in (6, 30)],
        "af": [(0, 13, 0x14, 0x13)],
        "sync": [(bank, offset, 0xDB, 0x68) for bank in (0, 1) for offset in (4, 28)],
        "rotate": [], "slot4": [],
    }
    check(changes, required[label], f"{label} changed bytes")


def pause_fields(cut):
    """Keep the original QMP values separate from the reconstructed guest."""
    def word(address, size=4):
        offset = address - DATA
        return int.from_bytes(cut.data[offset:offset + size], "little")

    records = b"".join(cut.data[SOURCE - DATA + d:SOURCE - DATA + d + 32] for d in (0x200, 0x280))
    return dict(counts=tuple(word(FRAME + d) for d in w.OUTPUTS),
                gate=(word(FRAME + 0xEC0), word(FRAME + 0xECD, 1), word(FRAME + 0xED8)),
                slot=word(nxt.SLOT, 1), tag=word(nxt.TAG, 1), frame=cut.frame,
                auxiliary=tuple(word(w.AUX + d) for d in w.AUX_FIELDS),
                records_sha256=sha256(records).hexdigest())


def link_frames(result, successor, early, late):
    """The release precedes EC post. Both cuts have the job's records but different word sources."""
    for fields, sample in ((early, "inputs"), (late, "outputs")):
        for key in ("counts", "gate", "slot", "frame", "records_sha256"):
            check(fields[key], result[key], f"{result['frame']} QMP {sample} {key}")
        check(fields["tag"], result["pair"][1], "completed job tag")
        check(fields["auxiliary"], result[sample], f"pause vs {sample}")
    check(successor["inputs"], result["outputs"], "adjacent EC delivery")


def paired_results(rows, pauses):
    """The two independent starting points must reach the same next EC result."""
    totals = Counter()
    for frame in range(90, 116):
        a, b = rows[f"b{frame:03}"], rows[f"l{frame:03}"]
        for key in ("counts", "gate", "inputs", "pair", "slot", "records_sha256", "outputs",
                    "suppressed", "samples", "frame"):
            check(a[key], b[key], f"{frame} paired {key}")
        totals["paired_frames"] += 1
        totals["retained"] += int(a["suppressed"])
        totals["changed_records"] += int(a["changed_bytes"] > 0)
        totals["changed_outputs"] += int(a["inputs"] != a["outputs"])
        totals["changed_counts"] += int(a["previous"] != a["counts"])
        if frame < 115:
            next_early, next_late = (f"{p}{frame + 1:03}" for p in "bl")
            link_frames(a, rows[next_early], pauses[next_early], pauses[next_late])
            totals["adjacent"] += 1
    return dict(totals)


def verify(dev, root, *, explicit_pin=None, reverse=False):
    image = nxt.firmware(dev)
    try:
        pin, trace, cuts = logs.load(root, explicit_pin)
    except (AttributeError, IndexError, KeyError, TypeError) as exc:
        raise ValueError(f"Invalid startup capture manifest or event: {exc}") from exc
    reference = logs.REFERENCES.get(pin, "user-pinned local run")
    rows, pauses, negative = {}, {}, {}
    for role in reversed(logs.ROLES) if reverse else logs.ROLES:
        sample, phase, command, proof = cuts[role]
        stage = "input"
        try:
            cut = w.snapshot(root, sample, role, phase, image, startup=True)
            pauses[role] = pause_fields(cut)
            for traced in (False, True):
                stage = "additional observations" if traced else "base"
                result = verify_result(*execute(dev, image, cut, command, traced=traced), proof)
                result["previous"] = pauses[role]["counts"]
                if traced:
                    check({k: v for k, v in result.items() if k != "services"}, rows[role],
                          "observer changed replay")
                rows[role] = result
                gc.collect()
            if reference == "B1" and role in OMISSIONS:
                stage = OMISSIONS[role]
                alternate, _ = execute(dev, image, cut, command, traced=False, omit=stage)
                check_differences(stage, alternate[1], proof.next_frame.records)
                negative[role] = {"omitted": stage, "changed": contrast(stage, alternate[0], result)}
                del alternate
                gc.collect()
        except (ValueError, stock.ReplayBoundary, AttributeError, IndexError, TypeError, KeyError) as exc:
            raise ValueError(f"{role} ({phase}, {stage}): {exc}") from exc
    check(image == nxt.firmware(dev), True, "updater identity after replay")
    return dict(capture=pin, trace=trace, reference=reference, passes=2, image_sha256=sha256(image).hexdigest(),
                rows_sha256=nxt.digest(rows), summary=paired_results(rows, pauses), negative=negative, rows=rows)
