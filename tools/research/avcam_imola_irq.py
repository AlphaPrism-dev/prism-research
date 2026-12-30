"""Verify ILCE-6400 IMOLA interrupt delivery in an archived P75 recording.

This is Python glue for the existing Unicorn ARM, QEMU/TCG and MP4 checks.
It reads private captures from a completed emulator run. There is no live
camera access, IRQ injection or simulated OS service in the verifier.
"""

from __future__ import annotations

import argparse
import itertools
import json
import re
import struct
from collections import Counter
from datetime import datetime
from pathlib import Path

import unicorn as uc

from project_paths import PROJECT_ROOT
from tools.research import _avcam_imola_capture as capture
from tools.research import _avcam_imola_media as media
from tools.research import _avcam_imola_results as results
from tools.research.avcam_imola_picture import (
    ALIAS,
    BASE,
    CAPACITY,
    ES,
    HEADER,
    LIMITS,
    Route,
    check,
    ensure_ready,
    pack,
    pinned,
    sha,
    word,
)

PROFILE = PROJECT_ROOT / "docs/evidence/manifests/1300033-imola-irq-probes.tsv"
NOTICE = re.compile(rb"result (notice|ack) core=([01]) last=(\d+)")
BOOT = re.compile(rb"boot_done IRQ58 \(status=0x([0-9a-f]{8}) mask=0x([0-9a-f]{8})\)")
GROUPS = {0: ("zero", 0x10), 1: ("one", 0x20), 255: ("boot", 0x100)}
IRQ_SITES = {
    "entry",
    "pending",
    "selected",
    "group",
    "boot_word",
    "boot_clear",
    "zero_word",
    "zero_clear",
    "one_word",
    "one_clear",
    "loaded",
    "boot_msg",
    "update",
    "compare",
    "next",
    "translate",
    "raw",
    "translated",
    "issue_result",
    "allocate",
    "allocated",
    "send",
    "sent",
    "resume",
    "acknowledgment",
    "zero_ack",
    "one_ack",
    "exit",
}


def fields(hit, *ids):
    return tuple(hit.reg(i) for i in ids)


def ordered(hits, labels):
    return sorted(
        ((item.line, name, item) for name in labels for item in hits.get(name, ())), key=lambda row: row[0]
    )


def command_stream(hits, route, n):
    """Check all command and return operands, including each release and both final slots."""
    stamps = ordered(hits, ("system_door", "doorbell", "system_value", "channel_value"))
    check(len(stamps) == 2 * (2 * n + 5), "Command and register counts")
    packets = []
    for (_, label, bell), (_, response, value) in zip(stamps[::2], stamps[1::2], strict=True):
        group = int(label == "doorbell")
        check(
            label in ("system_door", "doorbell")
            and response == ("channel_value" if group else "system_value"),
            "Operand order",
        )
        check(
            fields(bell, 0, 1, 2, 3) == (group, Route(group).command, 0x80000000, 0xF4004000),
            "Doorbell operands",
        )
        check(bell.data[0] == group and value.reg(3) == 0xF4004000, "Group and response base")
        check(
            value.reg(6) == (0x80000000 if bell.data[1] == 15 and not route.channel else 0x10000),
            "Command response",
        )
        packets.append(bell.data)
    check([p[1] for p in packets] == [13, 15, 30] + [31, 35] * n + [16, 17], "Observed command order")
    check([p[0] for p in packets] == [0, 0] + [route.channel] * (2 * n + 2) + [0], "Observed groups")
    for label, packet in zip(("init_packet", "create_packet", "start_packet"), packets[:3], strict=True):
        check([t.data for t in hits[label]] == [packet], label)
    check([h.data for h in hits["packet"]] == packets[3:-2:2], "Picture commands")
    check(
        [h.reg(0) for h in hits["create_ack"]] == [0x10000 if route.channel else 0x80000000],
        "CREATE decoder input",
    )
    check(
        [h.reg(4) for h in hits["chosen"]] == [route.channel]
        and [h.reg(0) for h in hits["create_return"]] == [route.channel],
        "CREATE selection",
    )
    retired = packets[4:-2:2] + packets[-2:]
    for i, (pic, end) in enumerate(zip(packets[3:-2:2], retired[:-2], strict=True)):
        check(struct.unpack_from("<H", pic, 6)[0] == i and pic[4] == route.channel, "Picture identity")
        check(end == pic[:1] + b"\x23" + pic[2:], "Release slot")
    check(retired[-2] == retired[-3][:1] + b"\x10" + retired[-3][2:], "Close slot")
    prior = packets[1] if route.channel else retired[-2]
    check(retired[-1] == prior[:1] + b"\x11" + prior[2:], "END slot")
    return packets, retired


def notification_groups(log, entries, boot, batch):
    """Rebuild the contiguous interval belonging to each logged endpoint."""
    current = None
    posted = consumed = 0
    groups = []
    booted = held = False
    for line in log.splitlines():
        if not line.startswith(results.LOG):
            continue
        value = line[len(results.LOG) :]
        if value.startswith(b"boot_done"):
            m = BOOT.fullmatch(value)
            check(
                not booted
                and m is not None
                and (int(m[1], 16), int(m[2], 16)) == (0x100 if boot else 0x10, 0x1F0),
                "Boot route",
            )
            booted = True
        elif value.startswith(b"res_done"):
            m = results.RESULT.fullmatch(value)
            check(booted and not held and m is not None and posted < len(entries), "Unexpected publication")
            check(current is not None or consumed == posted, "Missing first notification")
            check(
                (int(m[1]), int(m[2]), int(m[3], 16), int(m[4], 16)) == entries[posted], "Published address"
            )
            posted += 1
            if not batch:
                groups.append((posted - 1, posted))
                consumed = posted
        elif value.startswith(b"result "):
            m = NOTICE.fullmatch(value)
            check(batch and m is not None and booted and not held, "Unexpected notice")
            pair = int(m[2]), int(m[3])
            if m[1] == b"notice":
                check(current is None and 0 < posted - consumed < 256, "Overlapping or empty notice")
                check(
                    entries[posted - 1][:2] == pair
                    and all(e[0] == pair[0] for e in entries[consumed:posted]),
                    "Notification endpoint",
                )
                groups.append((consumed, posted))
                current = pair
            else:
                check(current == pair, "Mismatched or unannounced acknowledgement")
                consumed = groups[-1][1]
                current = None
        elif value == b"VCD held after END":
            check(not held and current is None and consumed == len(entries), "Undrained shutdown")
            held = True
    check(
        booted and held and current is None and consumed == posted == len(entries),
        "Missing boot, result or acknowledgement",
    )
    return groups


def check_osal(request, allocate, allocated, send, sent):
    """Follow the actual allocation return pointer and all 76 bytes to the OS send."""
    check(request.reg(0) == request.regs["sp"] + 4 and len(request.data) == 76, "Message address")
    check(
        fields(allocate, 0, 1, 2, 3, 4) == (0x6800F3, allocate.regs["sp"] + 4, 76, 1, request.reg(0)),
        "OS allocation operands",
    )
    check(allocated.reg(0) == 0 and allocated.regs["sp"] == allocate.regs["sp"], "OS allocation failed")
    address = word(allocated.data)
    check(address and not address % 4 and fields(send, 0, 1) == (0x6800F3, address), "OS send target")
    check(allocate.regs["sp"] + 24 == request.regs["sp"] == send.regs["sp"] + 24, "Allocation and send frame")
    check(request.data == allocate.data == send.data and sent.reg(0) == 0, "Message bytes or send return")
    return address


class Interrupts:
    """Consume only the interrupt probes while other CPUs continue to run."""

    def __init__(self, hits):
        self.rows = iter(ordered(hits, IRQ_SITES))
        self.cpu = None
        self.addresses = set()
        self.requests = []

    def take(self, name):
        _, label, hit = next(self.rows, (0, None, None))
        check(name == label, f"Expected IRQ {name}, got {label}")
        if name == "entry":
            self.cpu = hit.cpu
            check(fields(hit, 0, 1) == (58, 0x639BABF1), "Wrong interrupt handler")
        check(hit.cpu == self.cpu, "CPU changed inside an interrupt")
        return hit

    def message(self, name, expected):
        rows = [self.take(key) for key in (name, "allocate", "allocated", "send", "sent")]
        self.addresses.add(check_osal(*rows))
        check(rows[0].data == expected, "Unexpected OS message")
        self.requests.append(expected)

    def visit(self, group, value, entries, packets, translated):
        prefix, mask = GROUPS[group]
        self.take("entry")
        for selector in range(0, 20, 4):
            pending = self.take("pending")
            check(fields(pending, 5, 8) == (selector, mask), "Pending IRQ mask")
            if mask != 0x10 << (selector // 4):
                continue
            check(fields(self.take("selected"), 3, 5, 8) == (mask, selector, mask), "Interrupt selection")
            check(fields(self.take("group"), 4, 5, 8) == (group, selector, mask), "Group lookup")
            port = 0xF4004100 if group == 255 else 0xF4004000
            check(fields(self.take(prefix + "_word"), 0, 3) == (group, port), "Status load")
            check(fields(self.take(prefix + "_clear"), 2, 3, 4) == (0, port, value), "Word before clear")
            check(fields(self.take("loaded"), 0, 4) == (value, group), "Word returned to handler")
            if value & 0x80000000:
                self.message("boot_msg", struct.pack("<HHI4B64x", 0, 0x500, 76, 1, 0, 0, group))
                continue
            check(
                fields(self.take("update"), 4, 6) == (group, value) and self.take("compare").reg(0) == 1,
                "New cursor",
            )
            for (_, idx, kind, address), packet, body in zip(entries, packets, translated, strict=True):
                check(fields(self.take("next"), 4, 6) == (group, idx), "Read cursor")
                call = self.take("translate")
                raw = self.take("raw")
                out = self.take("translated")
                check(fields(call, 0, 1) == (group, idx) and call.reg(2) == out.reg(9), "Reader operands")
                check(
                    raw.reg(0) == address + ALIAS and raw.data == packet and packet[2] == kind, "Reader input"
                )
                check(out.reg(0) == 0 and out.data == body and body[:8] == packet[:8], "Translated record")
                self.message("issue_result", struct.pack("<HHI4B", 0, 0x500, 76, 0, 1, 0, group) + body)
                check(fields(self.take("resume"), 4, 6) == (group, idx), "Return from send")
            endpoint = entries[-1][1]
            check(fields(self.take("acknowledgment"), 0, 1) == (group, endpoint), "Consumed endpoint")
            check(fields(self.take(prefix + "_ack"), 1, 3) == (0x80000000 | endpoint, port), "ACK store")
        check(fields(self.take("exit"), 0, 3, 5, 8) == (0x1F0, 0xF4004204, 20, mask), "IRQ mask restoration")

    def verify(self, hits, entries, packets, groups, boot):
        self.visit(255 if boot else 0, 0x81221310 if boot else 0x80000000, (), (), ())
        translated = [h.data for h in hits["translated"]]
        check(len(translated) == len(entries), "Translated count")
        for begin, end in groups:
            group, last = entries[end - 1][:2]
            self.visit(
                group, 0x20000000 | last, entries[begin:end], packets[begin:end], translated[begin:end]
            )
        check(next(self.rows, None) is None, "Trailing interrupt")
        return {
            "messages": len(self.requests),
            "addresses": len(self.addresses),
            "messages_sha256": sha(b"".join(self.requests)),
            "decoded_sha256": sha(b"".join(translated)),
        }


def cursor_state(counts, booted):
    if not booted:
        check(not sum(counts), "Results before boot")
        return bytes(8), bytes(32)
    positions = bytes((count - 1) & 255 for count in counts)
    phases = pack(*(((count + 255) // 256) & 1 for count in counts))
    return positions * 2, phases * 2


def checkpoints(hits, doc, trace, log, entries, window):
    """Match both cursor arrays to the trace prefix and each published slot to two RAM cuts."""
    rows = doc["samples"]
    tags = ["c1before", "c1a", "c1record", "c1c", "c1after"]
    cuts = [row for row in rows if row["tag"] in tags]
    check([row["tag"] for row in cuts] == tags, "Capture cuts or order")
    split = {}
    for row in cuts:
        tag = row["tag"]
        for data, offset in ((log, row["model"]), (trace, row["trace"])):
            check(
                type(offset) is int and 0 < offset <= len(data) and data[offset - 1] == 10,
                "Unaligned capture prefix",
            )
        lines = trace.count(b"\n", 0, row["trace"])

        def seen(name, boundary=lines):
            return sum(h.line <= boundary for h in hits[name])

        n = log.count(results.LOG + b"res_done ", 0, row["model"])
        check(
            n == seen("raw") == seen("resume") and seen("entry") == seen("exit"), f"Mid-interrupt cut {tag}"
        )
        check(seen("sent") == n + seen("boot_msg"), f"Unsent message at {tag}")
        counts = Counter(entry[0] for entry in entries[:n])
        cursors = cursor_state([counts[i] for i in range(4)], seen("boot_msg"))
        check(
            (window(tag, 0x44951E7, 8), window(tag, 0x4370AE4, 32)) == cursors, f"Cursor positions at {tag}"
        )
        split[tag] = n
    check(split["c1before"] == 0 and split["c1c"] == split["c1after"] == len(entries), "Boot or shutdown cut")
    images = [window(t, BASE, 0xD000) for t in ("c1record", "c1after")]
    packets, overlap = results.select_slots(entries, split["c1record"], *images)
    check([h.data for h in hits["raw"]] == packets, "Trace and RAM disagree on the current generation")
    header = images[0][192:256]
    check(images[1][192:256] == header and word(header, 20) == 0x01004004 and header[56] == 1, "Result table")
    check(
        len(hits["header"]) == 2 * len(hits["packet"]) + 2
        and all(h.reg(0) == HEADER and h.data == header for h in hits["header"]),
        "Observed table",
    )
    return header, packets, overlap, split


def check_run(doc, cold, boot, batch):
    opts = doc["args"]
    check(
        doc["manifest"] == capture.PACKAGE
        and type(doc["exit"]) is int
        and doc["exit"] == 0
        and datetime.fromisoformat(doc["finished"]).utcoffset() is not None
        and doc["boot"]["sequencer"]["step"] == 42
        and re.fullmatch("[0-9a-f]{64}", doc["qemu"]),
        "Completed F01 boot and executable identity",
    )
    check(
        opts["profile"] == "p75"
        and opts["cold"] is True
        and type(opts["count"]) is int
        and opts["count"] == 1
        and opts["unimp"] is True
        and doc["cap"] == 95000,
        "P75 trace settings",
    )
    for option, property_name, expected in (
        ("cold", "cold_channel", cold),
        ("boot", "boot_mailbox", boot),
        ("batch", "result_batching", batch),
        ("ccnr", "ccnr_stripes", True),
        ("luma", "imola_static_luma", True),
    ):
        value = doc["requested_" + option]
        check(
            type(expected) is bool
            and type(value) is int
            and value == int(expected)
            and doc[property_name] is expected,
            f"Wrong {property_name} policy",
        )


def picture_reports(images, hits, route, commands, watched):
    """Match the IRQ output to the type-2 callback, pool return and ARM recorder report."""
    cpu = capture.Encoder(images, watched=watched, fill=0x5A if watched else 0xA5, route=route)
    if route.channel:
        cpu.cpu.mem_write(Route(0).command, commands[1])
    check(cpu.decode_create(hits["create_ack"][0].reg(0)) == route.channel, "CREATE response")
    reports = []
    prior = commands[2]
    stages = (
        "picnode",
        "param",
        "issue",
        "slot",
        "control",
        "packet",
        "ack",
        "returned",
        "response",
        "type",
        "nonvcl",
        "first_result",
        "vcl",
        "second_result",
        "finish",
        "quota_return",
        "result",
        "report",
    )
    for number, events in enumerate(zip(*(hits[k] for k in stages), strict=True)):
        check(all(a.line < b.line for a, b in itertools.pairwise(events)), "Picture sequence")
        h = dict(zip(stages, events, strict=True))
        param = h["param"].data
        check(h["slot"].data == prior and h["slot"].reg(0) == route.command, "Previous command")
        check(
            word(param) >> 16 == number and word(h["picnode"].data, 16) == word(param, 12), "Picture identity"
        )
        post = cpu.send(param[:524], prior, param[524:] if param[7] else b"")
        check(post.operands == h["issue"].data[:52] and post.command == h["packet"].data, "Submitted picture")
        check(post.first == h["control"].data[64:] and post.third == h["control"].data[:64], "Control blocks")
        check(h["ack"].reg(0) == 0x10000 and h["returned"].reg(0) == 0, "Immediate status")
        response = h["response"].data
        a, b = h["nonvcl"], h["vcl"]
        check(
            h["type"].data == response[32:96] and (a.reg(1), b.reg(1)) == post.blocks[7:9],
            "Callback operands",
        )
        check(
            h["first_result"].data[12:] == a.data and h["second_result"].data == b.data, "Descriptor copies"
        )
        report = cpu.accept(post, response[32:96], a.data, b.data, response[96:])
        check(report == h["report"].data and h["result"].reg(7) == 0, "Recorder report")
        reports.append(report)
        prior = cpu.retire(0x23, post.command, post.command[5])
        check(prior == commands[4 + 2 * number], "Returned command")
    close = cpu.retire(0x10, prior)
    end = cpu.retire(0x11, commands[1] if route.channel else close)
    check(commands[-2:] == [close, end], "Final commands")
    return reports, cpu.windows


def compare(images, manifest, expected, cold, boot, batch):
    doc = json.loads(pinned(manifest, expected, 1 << 20))
    check_run(doc, cold, boot, batch)
    root = manifest.parent
    route = Route(int(not cold))
    count, total = capture.series(root, doc, True, route)
    mode = doc["args"]["mode"]
    check(doc["phase"] in (("odd", "even") if mode.startswith("4k24") else ("off",)), "SYSV phase")
    width, height, period = capture.FORMATS[mode][:3]
    profile = capture.captured_file(root, doc, "profile.tsv", 8192)
    check(profile == PROFILE.read_bytes(), "P75 probe definitions")
    log = capture.captured_file(root, doc, "unimp.log", 128 << 20)
    trace = capture.captured_file(root, doc, "tcg.jsonl", 96 << 20)
    sites = capture.parse_sites(profile.decode("ascii").splitlines(), 64)
    hits = capture.read_events(trace, sites)
    check([fields(h, 0, 1, 2, 6) for h in hits["bases"]] == [(0x81000000, BASE, 0x68, 256)], "Base operands")
    check([fields(h, 3, 6) for h in hits["capacity"]] == [(0x64385694, 256)], "Stored capacity")

    def window(tag, pa, size):
        (row,) = [item for item in doc["samples"] if item["tag"] == tag]
        value = pinned(root / f"{tag}-{pa:x}.bin", row["hashes"][hex(pa)], size)
        check(len(value) == size, "Short guest window")
        return value

    check(
        window("c1record", 0x004D8CA0, 16) == pack(*LIMITS) and window("c1record", 0x004F77E8, 4) == bytes(4),
        "Kernel mapping",
    )
    check(window("c1record", 0x035C63B8, 40)[:12] == pack(0x6011F130, 0x6011F07C, 0x6011F410), "LIRO slots")
    commands, retired = command_stream(hits, route, count)
    entries, early = results.result_entries(log, hits, retired, route)
    groups = notification_groups(log, entries, boot, batch)
    header, packets, overlap, cuts = checkpoints(hits, doc, trace, log, entries, window)
    observed = Interrupts(hits).verify(hits, entries, packets, groups, boot)
    original = results.decode(images, hits, route, entries, packets, header, False)
    check(
        results.decode(images, hits, route, entries, packets, header, True) == original,
        "Observer disagreement",
    )
    check(
        observed["decoded_sha256"] == original["decoded_sha256"] and original["callbacks"] == count,
        "Independent ARM result and callback",
    )
    messages, windows = picture_reports(images, hits, route, commands, False)
    check(
        len(messages) == count
        and picture_reports(images, hits, route, commands, True) == (messages, windows),
        "Picture replay changed with observation",
    )
    check(type(total) is int and 0 < total <= CAPACITY - 128 * count - 4095, "Invalid ES size")
    ring = window("c1after", ES, (total + 128 * count + 4095) & ~4095)
    item = doc["export"]["CLIP/C0001.MP4"]
    path = root / "C0001.MP4"
    data = pinned(path, item["sha256"], 256 << 20)
    check(len(data) == item["size"], "Movie size")
    samples, config = media.video(data, count)
    report = media.spans(data, ring, messages, samples, config, period, total)
    planes = media.plane_bytes(window, width, height, "on")
    plane = window("c1record", 0x27000000, width * height)
    report["static_luma"] = media.verify_decode(path, plane, count)
    pinned(path, item["sha256"], len(data))
    return {
        "capture_sha256": expected,
        "qemu_sha256": doc["qemu"],
        "trace_sha256": doc["logs"]["tcg.jsonl"],
        "mode": mode,
        "channel": route.channel,
        "boot_mailbox": boot,
        "result_batching": batch,
        "commands": len(commands),
        "picture_windows": windows,
        "reports_sha256": sha(b"".join(messages)),
        "pictures": count,
        "results": len(packets),
        "notifications": len(groups),
        "interrupts": len(hits["entry"]),
        "events": sum(map(len, hits.values())),
        "grouped": [[entries[x][0], entries[x][1], entries[y - 1][1]] for x, y in groups if y - x > 1],
        "stop_before_release": early,
        "overlap": overlap,
        "cuts": cuts,
        "overwritten": len(entries) - len({item[3] for item in entries}),
        "raw_sha256": sha(b"".join(packets)),
        "packets_sha256": sha(b"".join(commands)),
        "messages": observed,
        "media": report,
        "planes": planes,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dev", required=True, type=Path, help="ILCE-6400 v2.00 updater dev directory")
    parser.add_argument("--capture", required=True, type=Path, help="Archived P75 capture.json")
    parser.add_argument("--capture-sha256", required=True, help="Independent SHA-256 recorded at acquisition")
    for option in ("cold-channel", "boot-mailbox", "result-batching"):
        parser.add_argument(
            "--" + option, choices=("on", "off"), required=True, help="Expected device policy"
        )
    args = parser.parse_args()
    try:
        images = ensure_ready(args.dev)
        out = compare(
            images,
            args.capture,
            args.capture_sha256,
            args.cold_channel == "on",
            args.boot_mailbox == "on",
            args.result_batching == "on",
        )
    except (OSError, ValueError, TypeError, KeyError, IndexError, struct.error, uc.UcError) as exc:
        parser.error(str(exc))
    print(json.dumps(out, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
