"""Verify E1300027 P55 QEMU logs with the Python Unicorn and ZIMA harnesses."""

from __future__ import annotations

import hashlib
import json
import re
import struct
from collections import Counter
from dataclasses import dataclass
from datetime import datetime

from project_paths import PROJECT_ROOT
from tools.research import vcdcodec_sa_zoom as dsp
from tools.research.vcdcodec_sa_zoom import check, pinned, word

PROFILE = PROJECT_ROOT / "docs/evidence/manifests/1300027-sa-zoom-probes.tsv"
POSITIONS = PROJECT_ROOT / "docs/evidence/manifests/1300032-aip-position-probes.tsv"
PRESET_PIN = "7c0863a9acb35523c9574763096e140d8f1ecea3180cf9ce02ba81c3c79de913"
PACKAGE = "bd3f4e92010450e0c491a6f637e9750ebc886f97702186f53500dec6eaf9e148"
DRIVER, ALIAS = 0x6438D314, 0x9E978400
CLOSE = 0x639EEF71
EARLY = 0x639EECAD


@dataclass(frozen=True)
class Hit:
    name: str
    frame: int
    regs: dict[str, int]
    data: tuple[bytes, ...]


def digest(data):
    return hashlib.sha256(data).hexdigest()


def number(text):
    if not isinstance(text, str) or not re.fullmatch("0x[0-9a-f]{8}", text):
        raise dsp.Mismatch("Expected a 32-bit trace value")
    return int(text, 16)


def definitions(*, positions=False):
    entries = {}
    source = POSITIONS if positions else PROFILE
    for line in source.read_text(encoding="ascii").splitlines():
        provider, offset, name, *reads = line.split()
        check("probe image", provider, "av")
        specs = []
        for term in reads:
            source, length = term.split(":")
            register, _, delta = source.partition("+")
            specs.append((register, int(delta or "0", 0), int(length)))
        entries[name] = int(offset, 16), specs
    count = 45 if positions else 64
    check("probe count", (len(entries), len({site for site, _ in entries.values()})), (count, count))
    return entries


def events(raw, *, positions=False):
    """Match translation-time instruction VAs independently of sampled block PCs."""
    check("complete trace", raw.endswith(b"\n"), True)
    sites = definitions(positions=positions)
    counts = Counter()
    frame = None
    for i, line in enumerate(raw.splitlines(), 1):
        try:
            item = json.loads(line)
            name = item["id"]
            pc, specs = sites[name]
            counts[name] += 1
            r = {k: number(value) for k, value in item["regs"].items()}
            check("registers", set(r) == ({f"r{i}" for i in range(13)} | {"sp", "lr", "pc", "cpsr"}), True)
            check("probe record", item["type"], "probe_hit")
            check("counter", (type(item["hit"]), item["hit"]), (int, counts[name]))
            check("location", (number(item["va"]), r["cpsr"] & 32), (pc, 32))
            check("core", type(item["cpu"]) is int and 0 <= item["cpu"] < 4, True)
            if name == "vdpre":
                if frame is not None:
                    check("continuous VD", r["r0"], frame + 1)
                frame = r["r0"]
            check("first VD and event cap", frame is not None and i < 95_000, True)
            data = []
            for (reg, delta, size), saved in zip(specs, item.get("deref", []), strict=True):
                value = bytes.fromhex(saved["hex"])
                check("bounded read", (number(saved["addr"]), len(value)), (r[reg] + delta, size))
                data.append(value)
            yield Hit(name, frame, r, tuple(data))
        except (ValueError, KeyError, TypeError, AttributeError) as e:
            raise dsp.Mismatch(f"Trace line {i}: {e}") from e


def selected(hits, name):
    return [event for event in hits if event.name == name]


def one(hits, name):
    found = selected(hits, name)
    check(f"{name} count", len(found), 1)
    return found[0]


def check_boot(receiver, group, read):
    """Tie both service addresses and all registered program images to a live cut."""
    check("ORIL header", word(read(0x035C6014, 4), 0), 0x635C60B4)
    check("kernel dispatch table", struct.unpack("<3I", read(0x035C63B8, 12)),
          (0x6011F130, 0x6011F07C, 0x6011F410))
    check("uncached settings", struct.unpack("<4I", read(0x004D8CA0, 16)),
          (0x14000000, 0x80000000, 0x74000000, 0xA0000000))
    check("uncached mode", word(read(0x004F77E8, 4), 0), 0)
    check("loader enabled", read(0x04497FB5, 1), b"\1")
    check("table VA", word(read(0x043A5C1C, 4), 0), 0x83FE8180)
    slots = struct.unpack("<13I", read(0x043A378C, 52))
    check("registered rows", (slots[4], slots[0], slots[12]), (0xFE000000, 0xFE2CB680, 0x83FEA000))
    for pa, name in dsp.HD_FILES.items():
        size, expected = dsp.PINS[name]
        program = read(pa, size)
        check(name, digest(program), expected)
        va = pa if pa >= 0xFE000000 else pa + 0x60000000
        headers = [h.data[0] for h in selected(group, "record") if h.regs["r0"] == va]
        check("captured header", headers == [program[:128]], True)
    check("loader table bytes", read(dsp.TABLE, 128)[:64] == receiver.table, True)
    check("observed table", one(group, "table_pa").data[0] == receiver.table, True)
    for slot, selector, address in ((0, 0xEF, 0xFE000200), (1, 0xDE, 0xFE2CB880)):
        pick = one(group, f"pick{slot}").regs
        check("slot request", (pick["r0"], pick["r1"]), (3, selector))
        check("slot result", one(group, f"save{slot}").regs["r0"], address)
    buses = [(h.name, h.regs["r2"]) for h in group
             if (h.name == "post_tbl" and h.regs["r0"] == 0xF35C0100 and h.regs["r1"] == 20)
             or (h.name == "post_share" and h.regs["r0"] == 0xF35C0100 and h.regs["r1"] == 4)
             or (h.name == "post_entry" and h.regs["r0"] == 0xF35C0000)]
    check("SA1 bus operands", buses, [("post_tbl", dsp.TABLE), ("post_share", dsp.SHARE_PA),
                                     ("post_entry", dsp.BOOT)])
    params = read(dsp.PARAM_PA, 16384)
    check("mode-9 preset", digest(params), PRESET_PIN)
    return params


def update_cursor(receiver, share, hits, alternate):
    """Run the same ARM window that selects and stores the producer."""
    if alternate:
        first, last = one(hits, "alternate_args"), one(hits, "alternate_write")
        offset = one(hits, "alternate_index")
        check("alternate selection", offset.data[0] == first.data[0], True)
        check("alternate stride", offset.regs["r3"],
              (word(first.data[1], 0) * word(first.data[1], 12) * 2) & 0xFFFFFFFF)
        check("alternate stack", first.data[1], last.data[1])
        index, value = last.regs["r2"], last.regs["r3"]
        args = first.data[1]
    else:
        first, last = one(hits, "active_index"), one(hits, "cursor_write")
        index, value = last.regs["r3"], last.regs["r0"]
        args = None
    for h in (first, last):
        check("cursor address", h.regs["r6"], ALIAS)
        check("cursor inputs", h.data[0] == share[0x1C8:], True)
    data, actual, pointer = receiver.cursor(share, first.regs["r0"], arguments=args)
    check("producer store", (actual, pointer), (index, value))
    return data


def complete(controller, worker, data):
    """Retain internal DSP state. Only the four caller input words may change on re-arm."""
    prior = controller.read_bytes(dsp.SHARE, 512)
    for i in range(0, 512, 4):
        if prior[i:i + 4] != data[i:i + 4]:
            check("re-arm operand", i in (0x1C8, 0x1E0, 0x1E4, 0x1F8), True)
            controller.write_bytes(dsp.SHARE + i, data[i:i + 4])
    result = dsp.tick(controller, worker)
    check("commands", result["commands"], [1, 3, 2])
    check("no PCM accesses", (result["ring_reads"], result["ring_writes"]), (0, 0))
    bank = word(data, 0x1CC)
    check("bank", bank in (0, 1), True)
    check("producer", result["producer"], [hex(0x1E0 + bank * 4)])
    check("DSP write order", result["share_stores"], [
        ("0x5de00bf2", "0x1cc", bank, bank ^ 1, 0),
        ("0x5de00c22", "0x1c8", 1, 0, 0),
        ("0x5de00c6a", "0x1f8", 2, 3, 3),
    ])
    check("terminal state", (result["active"], result["error"], result["changed_bytes"]), (0, 0, 3))
    return controller.read_bytes(dsp.SHARE, 512)

def replay_session(receiver, group, read, enabled):
    params = check_boot(receiver, group, read)
    check("one encoder start", len(selected(group, "im_start")), 1)
    check("share address", (group[0].regs["r1"], group[0].regs["r2"]), (dsp.SHARE_PA, ALIAS))
    control = one(group, "stop_state")
    token = control.data[0][0x30]
    check("driver token", 0 < token <= 255, True)
    stops = [i for i, h in enumerate(group) if h.name == "post_flag" and h.regs["r1"] == 2]
    check("one start per stop", [h.regs["r1"] for h in selected(group, "post_flag")],
          [0, 2] * len(stops))
    check("nonempty session", bool(stops), True)
    check("setter coverage", [e.regs["r5"] for e in selected(group, "stored")], [0, 2] * len(stops))
    controller = worker = None
    transactions = []
    packet = None
    transitions = [1, 2, 3]
    for index, stop in enumerate(stops):
        limit = stops[index + 1] if index + 1 < len(stops) else len(group)
        seq = group[stop:limit]
        request, prior, store, change = seq[:4]
        check("request sequence", [e.name for e in seq[:4]], ["post_flag", "write_flag", "stored", "sa_change"])
        check("ARM caller", request.regs["lr"] in (CLOSE, EARLY), True)
        closing = request.regs["lr"] == CLOSE
        check("close last", not closing or limit == len(group), True)
        check("state and token", (word(change.data[0], 0x24), word(change.data[0], 0x28),
                                  change.data[0][0x30], change.regs["r1"]), (4 if closing else 3, 3, token, 4))
        check("branch input", one(seq, "request_state").regs["r0"], 4 if closing else 3)
        check("share physical", word(request.data[0], 0), dsp.SHARE_PA)
        for hit in (prior, store):
            check("setter", (hit.regs["r0"], hit.regs["r4"], hit.regs["r5"]), (ALIAS, DRIVER, 2))
        posted = b"".join(store.data)
        check("unchanged prefix", posted[:32], prior.data[1])
        check("signal before store", word(prior.data[0], 0x30), 0)
        before = posted[:0x1C8] + prior.data[0]
        check("ARM publication", receiver.request(before, closing=closing) == posted, True)
        check("mode, start", struct.unpack_from("<II", posted, 0x1C4), (9, 1))
        first = next((i for i, h in enumerate(seq) if h.name == "read_flag"), None)
        if first is None or first + 1 >= len(seq):
            raise dsp.Mismatch("Missing receiver read or return")
        poll = seq[first]
        check("getter caller", word(poll.data[4], 4), 0x639EEFED if closing else 0x639EEDA3)
        check("getter alias", poll.regs["r0"], ALIAS)
        observed = b"".join(poll.data[:4])
        check("getter return", (seq[first + 1].name, seq[first + 1].regs["r0"]),
              ("poll_return", word(observed, 0x1F8)))
        between = seq[4:first]
        cursor = [h.name for h in between if h.name in (
            "active_index", "cursor_write", "alternate_args", "alternate_index", "alternate_write")]
        check("intervening ARM stores", cursor, [] if closing else [
            "active_index", "cursor_write", "alternate_args", "alternate_index", "alternate_write"])
        data = posted if closing else update_cursor(receiver, posted, between, False)
        if controller is None:
            controller, worker = dsp.pair(receiver.images, dsp.Inputs(receiver.table, data, params))
            dsp.boot(controller, worker)
        # One original terminal iteration per request. With the device off,
        # its computed output is a separate counterfactual and is never fed
        # to the ARM replay of the actual control.
        output = complete(controller, worker, data)
        state = output if enabled else data
        if not closing:
            state = update_cursor(receiver, state, between, True)
        check("all 512 bytes at first ARM load", state == observed, True)
        result = receiver.receive(observed, token, closing=closing)
        if closing:
            transitions.extend([4, 5])
            if enabled:
                check("prepared close packet", isinstance(result, bytes), True)
                check("successful poll", one(seq, "progress5").regs["r0"], 3)
                packet = result
            else:
                check("unchanged close word", result, "pending")
                waits = selected(seq, "progress5")
                check("all close polls", bool(waits) and all(h.regs["r0"] == 2 for h in waits), True)
                check("retained bytes", all(b"".join(h.data[:4]) == observed
                                             for h in selected(seq, "read_flag")), True)
        else:
            transitions.extend([4, 2])
            check("restart branch", result, "begin" if enabled else "diagnostic")
            if enabled:
                transitions.append(3)
                check("restart value", one(seq, "begin_nr").regs["r0"], 3)
            else:
                check("no restart", selected(seq, "begin_nr"), [])
        transactions.append({"post": store.frame, "read": poll.frame, "close": closing,
                             "bank": word(posted, 0x1CC), "cursor_stores": 0 if closing else 2,
                             "input": digest(posted), "dsp": digest(output), "observed": digest(observed)})
    if control.regs["r0"] == 2:
        # A previous early stop can leave the driver in the direct-close branch.
        check("immediate route", (enabled, len(selected(group, "shortcut"))), (False, 1))
        transitions.append(5)
        packet = receiver.direct(token)
    else:
        check("terminal route", control.regs["r0"], 3)
    if packet is not None:
        check("20-byte send", one(group, "close_send").data[0] == packet, True)
        callback = one(group, "sa_close")
        check("callback", (callback.regs["r0"], callback.data[1][1], callback.data[1][4]),
              (DRIVER, 0x13, token))
        check("close callback registration", callback.data[0][0x30], token)
        transitions.append(0)
    else:
        check("no close delivery", selected(group, "close_send") + selected(group, "sa_close"), [])
    check("driver progression", [e.regs["r1"] for e in selected(group, "sa_change")], transitions)
    check("open and close callbacks", [h.regs["r0"] for h in selected(group, "z_callback")],
          [0, 0] if packet is not None else [0])
    return {"token": token, "phases": transitions, "polls": len(selected(group, "progress5")),
            "packet": digest(packet) if packet is not None else None, "pairs": transactions}


def check_header(doc, *, positions=False):
    """Validate acquisition metadata before opening any measured windows."""
    opts = doc["args"]
    check("finished run", (type(doc["exit"]), doc["exit"], opts["profile"],
                           doc["boot"]["sequencer"]["step"]), (int, 0, "p74" if positions else "p55", 42))
    check("zoned timestamp", datetime.fromisoformat(doc["finished"]).utcoffset() is not None, True)
    check("capture setup", (doc["manifest"], opts["cold"] is True, doc["cap"]), (PACKAGE, True, 95_000))
    check("executable digest", re.fullmatch("[0-9a-f]{64}", doc["qemu"]) is not None, True)
    check("attempt count", type(opts["count"]) is int and 1 <= opts["count"] <= 5, True)
    check("movie mode", opts["mode"] in ("hd", "4k30", "4k24", "4k24-100"), True)
    allowed = ("even", "odd") if opts["mode"].startswith("4k24") else ("off",)
    check("clock selection", doc["phase"] in allowed, True)
    check("request", type(doc["arm"]) is int and doc["arm"] in (0, 1), True)
    enabled = bool(doc["arm"])
    props = doc["sa_properties"]["3"]
    check("SA1 device options", len(props) == 3 and props[0] is enabled and props[1] is True
          and props[2] == 0xF35C0000, True)
    return enabled


def compare(receiver, manifest, sha):
    """Check P55 captured data. No names or addresses are taken from the input as paths."""
    doc = json.loads(pinned(manifest, None, sha))
    enabled = check_header(doc)
    root = manifest.parent
    profile = pinned(root / "profile.tsv", None, doc["logs"]["profile.tsv"])
    check("profile", profile.split() == PROFILE.read_bytes().split(), True)
    log = root / "tcg.jsonl"
    check("trace size", log.stat().st_size <= 96 * 1024**2, True)
    trace = list(events(pinned(log, None, doc["logs"]["tcg.jsonl"])))
    starts = [i for i, h in enumerate(trace) if h.name == "share"]
    check("sessions", 1 <= len(starts) <= doc["args"]["count"], True)
    check("loader count", len(selected(trace, "pref3")), len(starts))
    check("recording count", len(selected(trace, "im_start")), len(starts))
    check("no orphan events", selected(trace[:starts[0]], "post_flag"), [])
    sessions = []
    for i, (start, end) in enumerate(zip(starts, starts[1:] + [len(trace)], strict=True), 1):
        tag = f"c{i}record"
        entry, = [s for s in doc["samples"] if s["tag"] == tag]

        def window(pa, length, prefix=tag, hashes=entry["hashes"]):
            return pinned(root / f"{prefix}-{pa:x}.bin", length, hashes[hex(pa)])

        sessions.append(replay_session(receiver, trace[start:end], window, enabled))
    check("distinct sessions", len({s["token"] for s in sessions}), len(starts))
    return {"enabled": enabled, "manifest": sha, "trace": doc["logs"]["tcg.jsonl"],
            "events": len(trace), "mode": doc["args"]["mode"], "sessions": sessions}
