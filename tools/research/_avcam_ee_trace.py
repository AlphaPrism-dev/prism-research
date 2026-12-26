"""E1300018. Bind the existing Python replay's predictions to captured QEMU inputs."""
from __future__ import annotations

from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from statistics import median

from tools.research._avcam_ee_finder import Finder, phase_count, retained_pair
from tools.research._avcam_ee_timing import REMAINING, ACTIVE, PENDING, SECONDARY, TIMING, deadline
from tools.research._avcam_still_ee_vm import FRAME, check

# Privately retained v7 logs. The offset is sampled under
# QMP stop after live view, before the first key. It can cut through a job.
TRACES = {
    "670035def03cff0e4dd14c5b06f87570fe9bba2cc99821c99cd71f4d5a2ff037":
        ("High", 36558103, 3292318, 1394, "finder"),
    "3b586f6771faa1e7e44f93e6fd047929619a31f2e1a896ecb0cf1dac7f45e99a":
        ("Standard", 42749898, 2403953, 1702, "finder"),
    "154a819506c5d3e0210c44a0fbf9843f4cdd449159bc6b1ab5dee612a7ebf0a4":
        ("Applied timing", 38071926, 3082375, 1445, "timing"),
    "66bac52e7a00b2cd9d816008ec8236404a004252aa0f403b4e6209880848d0b4":
        ("Deadline", 36829594, 3372872, 1448, "stamp"),
}
PROFILES = {
    "finder": ("A6VIEW01", 64, 39, "1d5095e00c8ebce15642e036daf1876999eee9dea6e38e3496b527f6c384d8d7"),
    "timing": ("A6TIME01", 59, 47, "d0ba2b0be7a663a4c9bdd68a82cfd164a22f2959157b93f1cd6fe776c7c0c034"),
    "stamp": ("A6STAMP1", 62, 54, "2572d094c63baf4c3fa52972e32f855b27ded469fb20d01e39ac4c20d8e6f04d"),
}
AUX = FRAME + 0x266C
RETAINED = 0x643ED99C
WORKING = 0x643F0F38
OBJECT = 0x64191EF0
JOB_TIMING = 0x6435592C
ROW_02_PREFIX = "3630398fade39d3ccc16f19453bafec5871ec9a24ccad89c75f14822650807d7"


def profile(kind="finder"):
    magic, count, refs, pin = PROFILES[kind]
    raw = Path(__file__).with_name(f"avcam_ee_{kind}_probes.json").read_bytes()
    check(sha256(raw).hexdigest(), pin, "E1300018 probe profile")
    spec = json.loads(raw)
    check(spec["profile"], magic, "finder profile version")
    sites = {key: pc for key, pc in (v.split(":") for v in spec["probes"])}
    check((len(sites), len(spec["derefs"])), (count, refs), "probe and reference counts")
    return sites


def reg(event: dict, index: int):
    return int(event["regs"][f"r{index}"], 16)


def block(event: dict, index: int, address: int, size: int) -> bytes:
    item = event["deref"][index]
    data = bytes.fromhex(item["hex"])
    check((int(item["addr"], 16), len(data)), (address, size), f"{event['id']} RAM observation")
    return data


def word(buf: bytes, p=0):
    if p < 0 or p + 4 > len(buf):
        raise ValueError("Incomplete word in finder capture")
    return int.from_bytes(buf[p:p + 4], "little")


def counts(buf: bytes):
    return tuple(word(buf, p) for p in (4, 16, 20, 24, 28, 32))


def check_order(names, expected):
    check([k for k in names if k in expected], expected, "frame and EC order")


def check_menu_path(names, evf: int, fast: int):
    expected = ["evf0", "evf0Test"]
    if evf:
        expected += ["high", "highTest"]
    if evf and fast:
        expected += ["gateArg", "gateResult", "fastHint"]
    else:
        expected += ["evf", "evfTest"]
        if not evf:
            expected += ["rate", "rateTest", "auto2"]
    expected.append("hint")
    check(names, expected, "branch before the rate hint")


def check_interval(events: list[dict], previous, totals):
    """Match one natural MAIN callback to its later EC conversion, preserving the one-frame lag."""
    names = [e["id"] for e in events]
    by_name = {e["id"]: e for e in events}
    freq = Counter(names)
    ordered = ["arm", "begin", "hint", "pick", "gate", "current", "pending", "floor", "phase",
               "result", "F", "post", "choose", "postChoice", "outN", "outFlag", "converted"]
    check_order(names, ordered)

    def get(name, i):
        return reg(by_name[name], i)

    def series(name, i):
        return tuple(reg(e, i) for e in events if e["id"] == name)

    snap = by_name["F"]
    timing = block(snap, 10, FRAME + 0x948, 16)
    number, field = word(timing), word(timing, 12)
    check((get("F", 3), get("begin", 0), get("post", 0), get("arm", 0), field),
          (FRAME, number, number, word(timing, 8), number & 1), "frame and tick")
    check((get("begin", 3), get("post", 3), get("gate", 6), get("pick", 0), get("pick", 1)),
          (0x63927135, 0x63921AD5, FRAME, 0x6434CA54, 0x64350EA0), "callbacks and selector")
    inputs = counts(block(snap, 9, AUX, 36))
    if previous is not None:
        check((number, inputs), (previous[0] + 1, previous[1]), "next frame consumes the published words")

    settings = block(snap, 3, FRAME + 0xAC, 32)
    quality, rate, high, hdmi, evf = (word(settings, p) for p in (0, 16, 20, 24, 28))
    check((rate, hdmi), (evf, 0), "paired EVF and rate settings")
    check_menu_path(names[names.index("begin") + 1:names.index("hint") + 1], evf, high)
    check((word(block(by_name["evf0"], 0, FRAME + 0xC8, 4)), get("evf0Test", 2)), (evf, evf), "EVF read")
    if evf:
        check((word(block(by_name["high"], 0, FRAME + 0xC0, 4)), get("highTest", 3)),
              (high, high), "high-speed read")
        if high:
            check((get("gateArg", 0), get("gateResult", 0)), (7, 0), "DFS call")
    else:
        check((word(block(by_name["rate"], 0, FRAME + 0xBC, 4)), get("rateTest", 3)), (0, 0), "rate read")
    # The measured DFS result for argument 7 is zero whenever the path
    # runs. This does not distinguish an absent mask from a zero status.
    read, hint = Finder(evf, high, 2, 0, inputs[1]).request(rate)
    check((get("hint", 2), word(block(snap, 8, FRAME + 0xEB8, 4)),
           word(block(snap, 14, FRAME + 0x9B0, 8))), (hint, hint, 4 if hint == 4 else 0), "mode and hint")
    totals["hints"][hint] += 1
    totals["mode_frames"].append((hint == 4, reg(by_name["ctlB"], 2)))
    totals["rate_reads"] += int(read)
    key = word(block(snap, 4, FRAME + 0xA64, 4))
    check((quality in (0, 1), key in (1, 3)), (True, True), "known resolution and key")
    geometry = block(snap, 5, FRAME + 0xB20, 20)
    check((word(geometry), word(geometry, 8), word(geometry, 12),
           word(block(snap, 6, FRAME + 0xB50, 4)), word(block(snap, 7, FRAME + 0xB70, 4))),
          (key, 619, 1940, 1996, {1: 570, 3: 800}[key]), "active geometry")
    totals["geometry"][key] += 1
    totals["old_key"] += int(key != 1 + 2 * quality)

    active, status, lower, pending, _, _ = inputs
    check((word(block(by_name["active"], 0, AUX + 4, 4)), get("activeTest", 3), freq["hintRead"]),
          (active, active, int(active <= 1)), "hint read gate")
    override = active <= 1 and hint == 2
    chosen = 2 if override else active
    check((get("pick", 2), get("pick", 3)), (chosen, 0 if override else status), "selected pair")
    state = block(by_name["gate"], 0, FRAME + 0xEC0, 32)
    parity = (word(state) + field) & 1
    clamps = (phase_count(chosen, parity), phase_count(pending, parity))
    check((series("clampIn", 1), series("clampIn", 3), series("clampOut", 0), freq["force1"]),
          ((chosen, pending), (parity, parity), clamps, 2 * parity), "clamp arguments and results")
    check((get("phase", 2), get("phase", 3), get("floor", 3)), (word(state, 24), field, lower),
          "final parity operands and floor")
    last = phase_count(max(get("floor", 0), lower), (word(state, 24) + field) & 1)
    triple = (*clamps, last)
    check((get("current", 0), get("pending", 0), get("result", 0)), triple, "three count stores")
    check(tuple(word(block(snap, i, FRAME + p, 4)) for i, p in enumerate((0xA44, 0xA50, 0xED0))),
          triple, "three count readbacks")
    totals["counts"]["/".join(map(str, triple))] += 1

    check((series("lookup", 0), series("lookup", 1), series("lookup", 2)),
          ((0x13E8, 0x13E8, 0x14E8, 0x13E8), (0,) * 4, (0,) * 4), "four scalar calls")
    check((series("resN", 0), series("resFlag", 3)), ((4, 4, 2, 4), (0,) * 4), "EC table results")
    choose = by_name["choose"]
    retained = block(choose, 0, RETAINED + 0xB0, 12)
    mask = (block(choose, 1, RETAINED + 0x3B5, 1)[0], retained[8],
            block(choose, 2, RETAINED + 0x246, 1)[0])
    mode = word(block(choose, 3, RETAINED + 0x258, 4))
    check((reg(choose, 4), reg(choose, 6), reg(choose, 11), reg(choose, 3), word(retained)),
          (RETAINED, 0x643EBB5C, 4, 0, 0), "original inputs")
    check((get("call", 0), get("call", 1), get("call", 2), get("call", 3)),
          (0x6434CA54, 0x643EC2F4, 0x643EBB5C, 0x643EFC30), "EC arguments")
    check((get("outN", 5), get("outFlag", 5), get("converted", 5)), (AUX,) * 3, "EC result object")
    check((get("ctlA", 2), get("ctlB", 2)), mask[:2], "retained flags")
    check((freq["ctlC"], freq["ctlD"]), (int(not mask[1]), mask[1]), "control route")
    check(get("ctlD", 2) if mask[1] else get("ctlC", 2), mode if mask[1] else mask[2], "selector operand")
    check(block(choose, 4, 0x643EBE98, 8), (4).to_bytes(8, "little"), "conversion pair")
    check(block(by_name["postChoice"], 0, RETAINED + 0xB0, 12), retained, "stable retained pair")
    pair = retained_pair(mask, mode, word(retained, 4))
    if pair[0] == 0:
        totals["alternative"].append(number)
        check(block(by_name["fallback"], 0, RETAINED + 0xB0, 12), retained, "alternate load")
        check((get("redirect", 11), get("redirect", 3)), pair, "alternate return")
    check((freq["fallback"], freq["redirect"]), (int(not pair[0]),) * 2, "alternative path")
    check((get("postChoice", 11), get("postChoice", 3)), pair, "post-choice pair")
    check((get("outN", 11), get("outFlag", 3)), pair, "published pair")
    check(counts(block(by_name["outN"], 0, AUX, 36)), inputs, "prior words before publication")
    check(word(block(by_name["outFlag"], 0, AUX, 36), 4), pair[0], "first store readback")
    produced = counts(block(by_name["converted"], 0, AUX, 36))
    check(produced, (*pair, 4, 4, 0, 2), "six published words")
    return number, produced


def check_deadline_path(events):
    """The deadline task may run before MAIN or interleave with a worker."""
    interest = ["queued", "driver", "early", "first", "source", "calc", "delta", "before",
                "publish", "save", "dest", "finish"]
    check_order([e["id"] for e in events], ["arm", "tick", *interest, "delayEntry"])
    cpus = {e["cpu"] for e in events if e["id"] in interest}
    check((len(cpus), cpus <= set(range(4))), (1, True), "deadline task CPU")


def check_deadline(events, row, number, before, requested):
    check_deadline_path(events)
    work = 0x64191F54
    for k in ("queued", "driver", "early", "first"):
        check(tuple(reg(row[k], i) for i in range(4)), (work, number, 0, 0), f"{k} arguments")
    check(tuple(reg(row["calc"], i) for i in range(4)), (work, number, 0, before), "deadline call")
    top = int(row["calc"]["regs"]["sp"], 16)
    check(word(block(row["calc"], 0, top, 4)), 0, "deadline stack argument")
    target = deadline(number, 0, before, 0)
    check((reg(row["delta"], 2), reg(row["before"], 2), reg(row["publish"], 0)), (1, 2, target),
          "deadline arithmetic")
    check((reg(row["save"], 0), reg(row["dest"], 4), reg(row["dest"], 1)),
          (OBJECT, OBJECT, target), "deadline publication")
    initial = block(row["source"], 0, OBJECT, 32)
    check(block(row["save"], 0, OBJECT, 32), initial, "deadline state before publication")
    final = block(row["finish"], 0, OBJECT, 32)
    for buf, state, flag, value in ((initial, 2, 1, 0xFFFF0000), (final, 3, 0, target)):
        check(tuple(word(buf, p) for p in (4, 8, 12, 24, 28)), (state, before, requested, flag, value),
              "deadline state")
    return target


def check_clock(events, prior, totals, kind):
    names = [e["id"] for e in events]
    row = {e["id"]: e for e in events}
    snap = row["F"]
    n = reg(row["begin"], 0)
    main = block(snap, 10, TIMING, 16)
    check((word(main), word(main, 8), reg(row["post"], 0)), (n, reg(row["arm"], 0), n), "timing identity")
    inputs = counts(block(snap, 9, AUX, 36))
    if prior is not None:
        check((n, inputs), (prior[0] + 1, prior[1]), "next clock interval")
    previous = prior[2] if prior else 0
    hint = reg(row["hint"], 2)
    requested = 4 if hint == 4 else 0
    check((hint in (0, 2, 4), word(block(snap, 14, FRAME + 0x9B0, 8))), (True, requested), "clock mode")
    totals["hints"][hint] += 1
    if requested != previous:
        if totals["changes"] and n - totals["changes"][-1] < 5:
            raise ValueError("Overlapping transitions")
        totals["changes"].append(n)
    age = n - totals["changes"][-1] if totals["changes"] else 5
    active = (4 - requested) if age < 4 else requested
    before = 4 - requested if age <= 4 else requested
    # At age zero the request has not reached the delay task. On the next
    # tick the previous -1 is still present. Then ticks see 3, 2, 1, 0.
    waiting = (0, 0xFFFFFFFF, 3, 2, 1, 0)[min(age, 5)]
    left = waiting - 1 if 0 < waiting < 0xFFFFFFFF else waiting
    after = 0xFFFFFFFF if age == 0 else max(0, 4 - age)
    order = ["arm", "tick"] + ([] if left else ["applied"])
    order += ["copied", "begin", "hint", "current", "pending", "result", "F", "job", "ecSource",
              "select", "flagVal", "slotEnable", "slotReturn", "post", "choose", "outN", "converted",
              "delayEntry", "dual", "dualReady", "delayEnd"]
    check_order(names, order)
    tick = block(row["tick"], 0, REMAINING, 20)
    check((word(tick), word(tick, 12), word(tick, 16)), (waiting, before, previous), "prior timing state")
    check((names.count("applied"), reg(row["copied"], 3), reg(row["copied"], 0)),
          (int(not left), left, active), "apply at zero only")
    check((reg(row["ecSource"], 3), reg(row["ecSource"], 4)), (JOB_TIMING, WORKING), "EC timing objects")
    source = block(row["ecSource"], 0, JOB_TIMING, 32)
    shadow = block(row["ecSource"], 1, JOB_TIMING + 0x38, 16)
    check((word(source), word(source, 20), word(shadow, 12)), (n, active, left), "applied mode in EC copy")
    if kind == "timing":
        check((reg(row["ecBefore"], 3), reg(row["ecAfter"], 0)), (hint, active), "two distinct mode inputs")
        check(block(row["nextWord"], 0, TIMING, 32)[:24], source[:24], "EC input from timing row")
    select = row["select"]
    check((block(select, 0, WORKING + 0x204, 1)[0], word(block(select, 1, WORKING + 0x224, 4)),
           block(select, 2, WORKING + 0x246, 1)[0], word(block(select, 3, WORKING + 0x258, 4)),
           block(select, 4, WORKING + 0x3B5, 1)[0]), (0, active, 0, hint, 0), "worker mode and flags")
    flag = int(active == 4)
    retained = block(row["slotReturn"], 0, WORKING + 0xB0, 12)
    check((reg(row["flagVal"], 2), reg(row["slotEnable"], 2), retained[8]), (flag,) * 3, "new enable")
    check(block(row["choose"], 0, RETAINED + 0xB0, 12), retained, "published control")
    check((word(block(row["choose"], 3, RETAINED + 0x258, 4)),
           word(block(row["choose"], 5, RETAINED + 0x224, 4))), (hint, active), "published modes")
    pair = retained_pair((0, flag, 0), hint, word(retained, 4))
    if pair[0] == 0:
        totals["alternative"].append(n)
        check(pair, (0, 1), "retained override")
    produced = counts(block(row["converted"], 0, AUX, 36))
    check((reg(row["outN"], 11), produced), (pair[0], (*pair, 4, 4, 0, 2)), "timed publication")
    triple = tuple(reg(row[k], 0) for k in ("current", "pending", "result"))
    check(tuple(word(block(snap, i, FRAME + p, 4)) for i, p in enumerate((0xA44, 0xA50, 0xED0))),
          triple, "three count readbacks")
    totals["counts"]["/".join(map(str, triple))] += 1
    check(tuple(reg(row["delayEntry"], i) for i in range(3)), (1, requested, 0), "request")
    check((reg(row["dual"], 0), word(block(row["dualReady"], 0, PENDING, 4)),
           block(row["dualReady"], 1, SECONDARY, 1)[0]), (requested, requested, 0), "decoded pending mode")
    path = ["stamp", "defer"] if age < 4 else ["immediate"]
    if age == 0:
        path = ["delayArm", "cmd", "flagBad"]
    check([k for k in names if k in ("delayArm", "cmd", "flagBad", "flagBad2", "stamp", "defer", "immediate")],
          path, "delay route")
    if age == 0:
        check((reg(row["cmd"], 0), reg(row["cmd"], 1), reg(row["flagBad"], 0)),
              (3, requested, after), "requested transition")
    elif age < 4:
        check((reg(row["stamp"], 0), reg(row["stamp"], 3), reg(row["defer"], 0)),
              (n + after, n, after), "deadline difference")
    if kind == "stamp":
        check((names.count("calc"), names.count("drift")), (int(age == 1), int(age < 4)), "deadline calls")
        if age == 1:
            check(check_deadline(events, row, n, before, requested), n + after, "published target")
        if age < 4:
            stack = int(row["drift"]["regs"]["sp"], 16)
            delta = block(row["drift"], 0, stack + 12, 20)
            check((word(delta), word(delta, 12), word(delta, 16)),
                  (n + after if age else 0xFFFF0000, requested, active), "deadline at consumer")
    check(reg(row["delayEnd"], 0), after, "next delay")
    return n, produced, requested


def verify_trace(path: Path):
    if not path.is_file() or path.stat().st_size not in {row[1] for row in TRACES.values()}:
        raise ValueError(f"Expected a pinned E1300018 v7 trace at {path}. Omit --finder-log for the replay alone.")
    raw = path.read_bytes()
    digest = sha256(raw).hexdigest()
    if digest not in TRACES:
        raise ValueError("Unknown E1300018 trace digest")
    role, size, offset, expected, kind = TRACES[digest]
    check(len(raw), size, "trace length")
    totals = inspect_intervals(raw, kind, offset, role)
    check(totals["frames"], expected, "closed intervals")
    return totals


def inspect_intervals(raw: bytes, kind: str, offset: int, role: str):
    """Apply the same checks to a new QMP run. Only verify_trace authenticates a saved log."""
    if kind not in PROFILES or not 0 < offset < len(raw) <= 128 << 20 or raw[offset - 1] != 10:
        raise ValueError("Invalid probe profile, QMP cutoff or trace size")
    if role not in {"finder": ("High", "Standard"), "timing": ("Applied timing",), "stamp": ("Deadline",)}[kind]:
        raise ValueError("Wrong profile for this finder route")
    sites = profile(kind)
    totals = dict(profile=role, sha256=sha256(raw).hexdigest(), hints=Counter(), counts=Counter(), alternative=[])
    if kind == "finder":
        totals.update(mode_frames=[], geometry=Counter(), rate_reads=0, old_key=0)
    else:
        totals.update(changes=[])
    hits = Counter()
    ticks = []
    group, previous, seen = [], None, 0
    for line in raw[offset:].splitlines():
        event = json.loads(line)
        check((event["type"], event["va"]), ("probe_hit", sites[event["id"]]), "TCG site")
        name = event["id"]
        if hits[name]:
            check(event["hit"], hits[name] + 1, "consecutive probe hits")
        hits[name] = event["hit"]
        if event["id"] == "arm":
            if group:
                previous = (check_interval(group, previous, totals) if kind == "finder" else
                            check_clock(group, previous, totals, kind))
                snap = next(e for e in group if e["id"] == "F")
                check(word(block(snap, 13, FRAME, 4)) & 0xFFFF, 0x102, "preview command")
                check(sha256(block(snap, 12, FRAME + 0x1018, 8)).hexdigest(), ROW_02_PREFIX,
                      "first eight bytes of CS row 2")
                ticks.append(reg(group[0], 0))
                seen += 1
            group = []
        if group or event["id"] == "arm":
            group.append(event)
    if seen < 10:
        raise ValueError("Too few complete frames to compare lags 0 to 9")
    gaps = [(b - a) & 0xFFFFFFFF for a, b in zip(ticks, ticks[1:])]
    totals["stamp_differences"] = dict(min=min(gaps), median=median(gaps), max=max(gaps))
    if kind == "finder":
        modes = totals.pop("mode_frames")
        changes = sum(a[0] != b[0] for a, b in zip(modes, modes[1:]))
        check(changes, 7 if role == "High" else 0, "observed mode changes")
        check(set(totals["hints"]), {0, 2, 4} if role == "High" else {0, 2}, "observed hints")
        totals["mismatches_by_lag"] = [sum(x[1] != modes[i - lag][0] for i, x in enumerate(modes) if i >= 9)
                                       for lag in range(10)]
        check(totals["mismatches_by_lag"][4], 0, "four-frame lag")
    else:
        check(len(totals["changes"]), 7, "observed transitions")
    check(len(totals["alternative"]), 0 if role == "Standard" else 12, "four overrides per exit")
    totals.update(frames=seen, pairs=seen - 1, open_tail=len(group))
    return totals
