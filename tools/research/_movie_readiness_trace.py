"""Cross-check E2400027 against a private QEMU TCG log in the Python ARM harness."""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from project_paths import PROJECT_ROOT
from tools.research.qemu_tcg_trace import parse_proc_maps

PROFILE = PROJECT_ROOT / "docs/evidence/manifests/2400027-movie-start-probes.tsv"
LIBS = {
    "obj": "libObj.so",
    "view": "viewUnified2.so",
    "biz": "libBizFw2.so",
    "mwf": "libMWF.so",
}
REGISTERS = {*[f"r{i}" for i in range(13)], "lr", "sp", "pc", "cpsr"}
# The plugin matches the instruction VA at translation time. The separately
# sampled R15 can still refer to the beginning of that translation block.
# Reject any other displacement in this profile. Neither is used as a clock.
BLOCK_OFFSETS = {
    "add108": 8,
    "adf_send": 12,
    "async_rec": 4,
    "audio_send": 4,
    "ee_get": 20,
    "guarded": 4,
    "im_create": 2,
    "mic_build": 12,
    "mic_deliver": 8,
    "query_id": 8,
    "read108": 6,
    "second_gate": 4,
    "set_c": 4,
    "third_gate": 4,
    "view_send": 8,
    "write_d": 2,
}
FRONT = [
    "query_id",
    "get_ready",
    "check_family",
    "model_manual",
    "manual_family",
    "first_gate",
    "second_gate",
]
BACK = [
    "readiness",
    "add108",
    "query_ok",
    "read108",
    "read_value",
    "predicate",
    "guard2b",
]
ACCEPT = ["last_gate", "all_gates", "report_ready"]
REJECT = ["rejected", "report_false"]
GO = ["guarded", "go", "view_send"]
QUERIES = {
    *FRONT,
    *BACK,
    *ACCEPT,
    *REJECT,
    *GO,
    "third_gate",
    "guard3e",
    "no_request",
    "other_family",
}


def require(condition: bool, label: str) -> None:
    if not condition:
        raise ValueError(f"Unexpected movie trace at {label}")


def word(value: str) -> int:
    require(
        isinstance(value, str) and bool(re.fullmatch("0x[0-9a-f]{8}", value)),
        "register encoding",
    )
    return int(value, 16)


@dataclass(frozen=True)
class Hit:
    name: str
    frame: int
    regs: dict[str, int]
    data: tuple[bytes, ...]


def routes(maps: str) -> dict[str, int]:
    """Accept the saved process map, with one offset-zero executable image per provider."""
    regions = parse_proc_maps(
        "\n".join(
            line for line in maps.splitlines() if re.search(r"\s[r-].x.\s+0+\s", line)
        )
    )
    bases = {"av": 0}
    for key, name in LIBS.items():
        matches = [r for r in regions if r.binary == name]
        require(
            len(matches) == 1
            and 0 < matches[0].start < matches[0].end <= 2**32
            and matches[0].start % 4096 == 0,
            name,
        )
        bases[key] = matches[0].start
    return bases


def decode(raw: bytes, bases: dict[str, int]) -> list[Hit]:
    require(bool(raw) and raw.endswith(b"\n"), "complete JSONL lines")
    probes = {}
    for line in PROFILE.read_text(encoding="ascii").splitlines():
        provider, offset, name, *reads = line.split()
        specs = []
        for term in reads:
            expr, size = term.split(":")
            reg, _, delta = expr.partition("+")
            specs.append((reg, int(delta or "0", 0), int(size)))
        probes[name] = bases[provider] + int(offset, 16), specs
    require(len(probes) == 64, "probe definitions")
    events: list[Hit] = []
    counts: Counter[str] = Counter()
    frame = None
    for line_no, line in enumerate(raw.splitlines(), 1):
        try:
            event = json.loads(line)
            name = event["id"]
            pc, specs = probes[name]
            counts[name] += 1
            r = {k: word(v) for k, v in event["regs"].items()}
            require(
                event["type"] == "probe_hit"
                and type(event["hit"]) is int
                and event["hit"] == counts[name]
                and type(event["cpu"]) is int
                and 0 <= event["cpu"] < 4,
                name,
            )
            require(
                r.keys() == REGISTERS
                and word(event["va"]) == pc
                and pc - r["pc"] in (0, BLOCK_OFFSETS.get(name, 0))
                and bool(r["cpsr"] & 32),
                f"{name} PC or Thumb state",
            )
            buffers = []
            for item, (reg, delta, size) in zip(
                event.get("deref", []), specs, strict=True
            ):
                require(word(item["addr"]) == r[reg] + delta, f"{name} address")
                data = bytes.fromhex(item["hex"])
                require(len(data) == size, f"{name} read length")
                buffers.append(data)
            if name == "vdpre":
                require(frame is None or r["r0"] == frame + 1, "VD sequence")
                frame = r["r0"]
            require(frame is not None and line_no < 95_000, "initial VD or event limit")
            events.append(Hit(name, int(frame), r, tuple(buffers)))
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            raise ValueError(f"TCG line {line_no}: {exc}") from exc
    return events


def decision(group: list[Hit], replay: dict, bases: dict[str, int]) -> dict:
    by_name = {e.name: e for e in group}
    regs = {k: e.regs for k, e in by_name.items()}
    ask = by_name["query_id"]
    flags = by_name["manual_family"].data[0][2:6]
    require(ask.data[0][:6] == b"@M0D4\0" and ask.regs["r1"] == 0x25, "view request")
    require(
        regs["get_ready"]["r5"] == ask.regs["r2"]
        and regs["get_ready"]["r6"] == 0x25
        and regs["check_family"]["r0"] == 1
        and regs["model_manual"]["r0"] == regs["model_manual"]["r9"] == replay["id"],
        "manual query",
    )
    require(
        flags[:2] == b"\x01\x01"
        and regs["first_gate"]["r0"] == 1
        and regs["second_gate"]["r3"] == flags[2],
        "request and video state",
    )
    reason = replay["flags"][f"{flags.hex()}/0"]
    names = FRONT.copy()
    if flags[2]:
        names.append("third_gate")
        require(regs["third_gate"]["r3"] == flags[3], "audio state")
    if reason == "check-4eb":
        expected = replay["constructed_4eb"][str(regs["last_gate"]["r0"])]
        if not expected:
            names.append("last_gate")
            reason = "excluded-4eb"
    else:
        expected = 0
    names += ACCEPT if expected else REJECT
    names.extend(BACK)
    names += GO if expected else ["guard3e"]
    require([e.name for e in group] == names, "query control flow")
    obj = regs["get_ready"]["r4"]
    require(
        all(regs[k]["r4"] == obj for k in ("manual_family", "readiness")),
        "model pointer",
    )
    if not expected:
        require(
            (regs["report_false"]["r9"], regs["report_false"]["r6"])
            == (flags[2], flags[3]),
            "report flags",
        )
    report = regs["report_ready" if expected else "report_false"]["r0"]
    require(report in (0, 1), "diagnostic query")
    reply = by_name["add108"]
    data = reply.data[0]
    require(
        ask.regs["r2"] == reply.regs["r0"] == regs["read108"]["r0"]
        and reply.regs["r1"] == regs["read108"]["r1"] == 0x108
        and reply.regs["r2"] == regs["read_value"]["r4"]
        and regs["query_ok"]["r0"] == 1,
        "reply identity",
    )
    require(
        int.from_bytes(data[:4], "little") == bases["obj"] + 0xF05648
        and int.from_bytes(data[4:8], "little") == 1
        and int.from_bytes(data[16:20], "little") == expected == regs["readiness"]["r6"]
        and all(
            regs[k]["r0"] == expected for k in ("read_value", "predicate", "guard2b")
        ),
        "reply type, value and guard",
    )
    if expected:
        action = replay["actions"][str(expected)]
        require(
            int.from_bytes(by_name["guarded"].data[0], "little")
            == regs["go"]["r1"]
            == action
            and by_name["view_send"].data[0][:6] == b"@M0D4\0"
            and regs["view_send"]["r1"] == 3,
            "view action and model execute",
        )
    return {
        "frame": ask.frame,
        "flags": flags.hex(),
        "branch": reason,
        "diagnostic": report,
        "value": expected,
    }


def attempt(events: list[Hit], replay: dict, bases: dict[str, int]) -> dict:
    subset = [e for e in events if e.name in QUERIES]
    groups: list[list[Hit]] = []
    for hit in subset:
        if hit.name == "query_id":
            groups.append([])
        require(bool(groups), "query start")
        groups[-1].append(hit)
    queries = [decision(g, replay, bases) for g in groups]
    require(bool(queries), "no decisions")
    sequence = [
        e.name
        for e in events
        if e.name
        in {
            "audio_send",
            "audio_return",
            "im_create",
            "go",
            "view_send",
            "action_start",
            "async_rec",
            "issue_id",
            "im_start",
            "im_close",
        }
    ]
    started = any(q["value"] for q in queries)
    require(
        sum(q["value"] for q in queries) == queries[-1]["value"],
        "positive decision must end the attempt's query series",
    )
    model = events[0].regs["r6"]
    require(all(g[1].regs["r4"] == model for g in groups), "attempt model")
    video = [e for e in events if e.name == "set_c" and e.regs["r4"] == model]
    require(
        video
        and video[0].regs["r3"] == 1
        and events.index(video[0]) < events.index(groups[-1][0]),
        "video completion",
    )
    suffix = [
        "go",
        "view_send",
        "action_start",
        "async_rec",
        "issue_id",
        "im_start",
        "issue_id",
        "im_close",
    ]
    require(
        sequence
        == ["audio_send", "audio_return", "im_create"] + (suffix if started else []),
        "movie request sequence",
    )
    require(
        [e.regs["r0"] for e in events if e.name == "issue_id"]
        == ([0x2001, 0x2005] if started else []),
        "recorder commands",
    )
    require(
        [e.regs["r0"] for e in events if e.name == "audio_return"] == [0],
        "audio submission",
    )
    callbacks = [
        e
        for e in events
        if e.name
        in {
            "ee_audio_cmp",
            "ee_get",
            "ee_param",
            "ee_value",
            "ee_pass",
            "ee_op",
            "ee_again",
        }
    ]
    complete = ["ee_audio_cmp", "ee_get", "ee_param", "ee_value", "ee_pass", "ee_op"]
    require(
        [e.name for e in callbacks] == (complete if started else []), "audio completion"
    )
    writes = [e for e in events if e.name == "write_d" and e.regs["r3"] == 1]
    calls = [e for e in events if e.name == "write_call" and e.regs["r1"] == 7]
    require(len(writes) == len(calls) == int(started), "audio readiness stores")
    if started:
        first, lookup, param, value, _, _ = callbacks
        require(
            first.regs["r3"] == 0x3430200C
            and first.regs["r1"] == lookup.regs["r0"]
            and (lookup.regs["r1"], lookup.regs["r2"]) == (0x2001, 8)
            and value.regs["r0"] == int.from_bytes(param.data[0][:4], "little") == 0
            and int.from_bytes(param.data[0][4:8], "little") == bases["mwf"] + 0x40688
            and replay["completion"]["0"] == "audio-ready",
            "typed completion",
        )
        require(
            calls[0].regs["r0"] == model
            and calls[0].regs["lr"] == bases["obj"] + 0x622B8F
            and writes[0].regs["r6"] == 7
            and writes[0].regs["r4"] == first.regs["r0"]
            and first.regs["r0"] == groups[-1][1].regs["r4"]
            and events.index(callbacks[-1])
            < events.index(calls[0])
            < events.index(writes[0])
            < events.index(groups[-1][0]),
            "completion to query ordering",
        )
    else:
        require(
            queries[-1]["branch"] == "missing-31d" and queries[-1]["diagnostic"] == 0,
            "terminal audio-only case",
        )
    return {"audio_request": events[0].frame, "started": started, "queries": queries}


def validate(log: Path, sha: str, maps: Path, attempts: int, replay: dict) -> dict:
    """Check a complete P43 manual HD series with an optional last audio-only miss."""
    require(
        1 <= attempts <= 12 and bool(re.fullmatch("[a-f0-9]{64}", sha)), "input bounds"
    )
    require(log.stat().st_size <= 64 * 1024**2, "log length")
    raw = log.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == sha, "log SHA-256")
    mapping = maps.read_bytes()
    bases = routes(mapping.decode())
    hits = decode(raw, bases)
    starts = [i for i, hit in enumerate(hits) if hit.name == "audio_send"]
    require(len(starts) == attempts, "requested attempt count")
    require(
        not any(
            e.name in QUERIES or e.name in {"im_create", "im_start", "ee_audio_cmp"}
            for e in hits[: starts[0]]
        ),
        "events before request",
    )
    try:
        cases = [
            attempt(hits[i:j], replay, bases)
            for i, j in zip(starts, starts[1:] + [len(hits)], strict=True)
        ]
    except (KeyError, IndexError) as exc:
        raise ValueError(f"Incomplete decision at {exc}") from exc
    require(all(c["started"] for c in cases[:-1]), "early incomplete attempt")
    return {
        "sha256": sha,
        "maps_sha256": hashlib.sha256(mapping).hexdigest(),
        "hits": len(hits),
        "attempts": cases,
    }
