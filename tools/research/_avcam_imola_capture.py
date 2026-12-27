"""P62, P72 and P73 QEMU/TCG input glue for the E1300028 and E1300031 Unicorn harness.

Only fixed sibling names and explicitly enumerated recording windows are read.
Neither a trace address nor a captured string becomes a host path.
"""

from __future__ import annotations

import json
import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime

from project_paths import PROJECT_ROOT
from tools.research.avcam_imola_picture import (
    ALIAS,
    AUX,
    BASE,
    CAPACITY,
    COUNT,
    DEFAULT_ROUTE,
    DRIVER,
    ES,
    FIRST,
    HEADER,
    LIMITS,
    POOL,
    RETURN_ORDER,
    SCRATCH,
    SIZE,
    Encoder,
    Route,
    check,
    pack,
    pinned,
    sha,
    word,
)

PROFILE = PROJECT_ROOT / "docs/evidence/manifests/1300028-imola-probes.tsv"
CREATE_PROBES = PROFILE.with_name("1300031-imola-create-probes.tsv")
PACKAGE = "bd3f4e92010450e0c491a6f637e9750ebc886f97702186f53500dec6eaf9e148"
FORMATS = {
    # width, height, N, slice count, timing numerator, bit rate
    "hd": (1920, 1080, 30, 4, 2002, 50_000_000),
    "4k30": (3840, 2160, 15, 8, 4004, 97_000_000),
    "4k24": (3840, 2160, 12, 8, 5005, 57_000_000),
    "4k24-100": (3840, 2160, 12, 8, 5005, 97_000_000),
}


@dataclass(frozen=True)
class Hit:
    line: int
    regs: dict
    data: bytes
    cpu: int = 0

    def reg(self, i):
        return self.regs[f"r{i}"]


def number(value):
    check(isinstance(value, str) and re.fullmatch("0x[0-9a-f]{8}", value), "Expected a 32-bit trace word")
    return int(value, 16)


def probe_rows(cold=None):
    rows = PROFILE.read_text(encoding="ascii").splitlines()
    if cold is not None:
        check(cold in ("on", "off"), "Bad cold allocation policy")
        if cold == "on":
            # The system lock has a different call and a different return address.
            rows[rows.index("av\t639d2e0e\tlock")] = "av\t639d2dec\tlock"
            rows[rows.index("av\t639d2e12\trelock")] = "av\t639d2df0\trelock"
        rows.extend(CREATE_PROBES.read_text(encoding="ascii").splitlines())
    return rows


def definitions(cold=None):
    return parse_sites(probe_rows(cold), 57 if cold is None else 64)


def parse_sites(rows, expected):
    sites = {}
    for line in rows:
        provider, pc, label, *reads = line.split()
        check(provider == "av" and label not in sites, "Bad ARM probe entry")
        specs = []
        for term in reads:
            source, size = term.split(":")
            register, _, delta = source.partition("+")
            specs.append((register, int(delta or "0", 0), int(size)))
        sites[label] = int(pc, 16), specs
    check(len(sites) == len({pc for pc, _ in sites.values()}) == expected, "Unexpected probe count")
    return sites


def events(raw, cold=None):
    return read_events(raw, definitions(cold))


def read_events(raw, sites):
    """Check instruction VA, per-site counters, the VD sequence and exact bounded reads."""
    check(raw.endswith(b"\n"), "Incomplete trace")
    found = defaultdict(list)
    vd = None
    for i, line in enumerate(raw.splitlines(), 1):
        try:
            row = json.loads(line)
            name = row["id"]
            pc, specs = sites[name]
            regs = {k: number(v) for k, v in row["regs"].items()}
            check(set(regs) == {*(f"r{i}" for i in range(13)), "lr", "sp", "pc", "cpsr"}, "Registers")
            check(row["type"] == "probe_hit" and number(row["va"]) == pc and regs["cpsr"] & 32, "Location")
            check(type(row["cpu"]) is int and 0 <= row["cpu"] < 4, "Core")
            check(type(row["hit"]) is int and row["hit"] == 1 + len(found[name]), "Counter gap")
            if name == "vdpre":
                check(vd is None or regs["r0"] == vd + 1, "VD gap")
                vd = regs["r0"]
            check(i < 95_000, "Event cap")
            data = bytearray()
            for (reg, delta, size), saved in zip(specs, row.get("deref", []), strict=True):
                value = bytes.fromhex(saved["hex"])
                check((number(saved["addr"]), len(value)) == (regs[reg] + delta, size), "RAM read")
                data.extend(value)
            found[name].append(Hit(i, regs, bytes(data), row["cpu"]))
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            raise ValueError(f"Trace line {i}: {exc}") from exc
    check(vd is not None, "Missing VD events")
    return found


def captured_file(root, doc, name, limit):
    return pinned(root / name, doc["logs"][name], limit)


def series(root, doc, static_luma=False, route=DEFAULT_ROUTE):
    raw = captured_file(root, doc, "codec.jsonl", 1 << 20)
    create, start, stop = (json.loads(line) for line in raw.splitlines())
    check((create["ev"], start["ev"], stop["ev"]) == ("create_ch", "enc_start", "enc_stop"), "Codec order")
    check(
        type(create["ch"]) is int
        and (create["ch"], create["es_base"], create["es_size"]) == (route.channel, ES, CAPACITY),
        "ES identity",
    )
    mode = doc["args"]["mode"]
    gop = start.get("gop_fidelity", {})
    if static_luma:
        check(
            doc.get("imola_static_luma") is True
            and type(doc.get("requested_luma")) is int
            and doc["requested_luma"] == 1
            and gop.get("deblock_disabled") is True
            and gop.get("static_luma") is True
            and gop.get("chroma") == 128,
            "Unexpected static luma settings",
        )
    else:
        check(
            "requested_luma" not in doc and "imola_static_luma" not in doc and "static_luma" not in gop,
            "Specify --imola-static-luma for a static capture",
        )
    w, h, period, slices, numerator, rate = FORMATS[mode]
    check(
        (
            start["width"],
            start["height"],
            start["M"],
            start["N"],
            start["Nd"],
            start["slices"],
            start["num_units_in_tick"],
            start["time_scale"],
            start["target_bps"],
        )
        == (w, h, 3, period, 2 * period, slices, numerator, 240000, rate),
        "Encoder setup",
    )
    check(
        start["valid"] is True
        and stop["why"] == "final_picture"
        and stop["es_wraps"] == stop["au_dropped"] == 0,
        "Incomplete encoder session",
    )
    count = stop["frames"]
    check(type(count) is int and 0 < count <= 480, "Picture count")
    return count, stop["es_bytes"]


def grouping(hits, n, route=DEFAULT_ROUTE):
    singles = ["bases", "im_create", "init_packet", "create_packet", "im_start", "start_packet", "alternate"]
    each = [
        "picnode",
        "param",
        "quota",
        "auxiliary",
        "convert",
        "saved",
        "issue",
        "handler",
        "presel",
        "selector",
        "lock",
        "relock",
        "postlock",
        "slot",
        "control",
        "packet",
        "ack",
        "unlock",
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
        "reply",
        "count",
    ]
    for name in singles:
        check(len(hits[name]) == 1, f"Expected a single {name}")
    for name in each:
        check(len(hits[name]) == n, f"Expected {n} hits at {name}")
    extra = {
        "header": 2 * n + 2,
        "doorbell": (2 * n + 2) * route.channel,
        "initialize": 4,
        "read_base": 20 * n + 36,
        "block": 7 * n + 4,
        "opain": 7 * n + 4,
        "opanew": 4 * n,
        "system_door": 3 if route.channel else 2 * n + 5,
        "opacopy": 7 * n + 4,
        "aftercopy": 7 * n + 4,
        "reserve": 4 * n,
        "pop": 11 * n + 4,
        "push": 2048 + 11 * n + 4,
        "release": 11 * n + 4,
    }
    for name, length in extra.items():
        check(len(hits[name]) == length, f"Expected {length} hits at {name}")
    # The instruction before and after the OS lock are both observed. No service return is simulated.
    ordered = each[:-1]  # The independent count probe can precede the node.
    for i in range(n):
        positions = [hits[name][i].line for name in ordered]
        check(positions == sorted(positions), f"Picture event order {i}")
        check(hits["count"][i].line < hits["picnode"][i].line, "Node order")
        if i:
            check(hits["report"][i - 1].line < positions[0], "Overlapping pictures outside this replay")
    check([hits["bases"][0].reg(j) for j in range(3)] == [0x81000000, BASE, 0x68], "Boot operands")
    check(all(h.reg(0) == BASE and h.reg(3) == 0xF4000000 for h in hits["read_base"]), "Packet register")
    for h in hits["header"]:
        check(
            h.reg(0) == HEADER
            and word(h.data, 24 + route.channel * 8) == route.command - ALIAS
            and h.data[56] == 1,
            "Slot table",
        )
    for i, h in enumerate(hits["initialize"]):
        check(
            (h.reg(6), h.reg(9), h.reg(10))
            == (FIRST + (i - 1) * 0x80000, POOL + (i - 1) * 0x1014, FIRST + i * 0x80000),
            "Bank setup",
        )
    for i, h in enumerate(hits["push"][:2048]):
        bank, index = divmod(i, COUNT)
        pool = POOL + (bank - 1) * 0x1014
        first = FIRST + (bank - 1) * 0x80000
        check(
            h.reg(0) == pool and h.data == pack(index, index, 0, first + index * SIZE, SIZE),
            "Free-list initialization",
        )
    for i, h in enumerate(hits["release"][-4:]):
        check(h.data == pack(route.pool, route.first + i * SIZE, SIZE), "Start block release")


def verify_create(hits, route):
    """Match both MMIO instruction streams to the CREATE return and the allocated pool."""
    for name in ("create_ack", "chosen", "create_return"):
        check(len(hits[name]) == 1, f"Expected one {name}")
    channel = route.channel
    observed = 0x10000 if channel else 0x80000000
    packets = len(hits["packet"])
    callers = [0x639D260D, 0x639D26C5, 0x639D2D47]
    callers += [0x639D2F89, 0x639D30D3] * packets
    callers += [0x639D2743, 0x639D27CF]
    transactions = []
    for group, bell_name, prefix in ((0, "system_door", "system"), (1, "doorbell", "channel")):
        triples = zip(hits[bell_name], hits[prefix + "_read"], hits[prefix + "_value"], strict=True)
        for bell, load, value in triples:
            check(bell.line < load.line < value.line, "Missing ordered mailbox read")
            check(
                bell.reg(0) == group
                and bell.reg(1) == Route(group).command
                and bell.reg(2) == 0x80000000
                and bell.reg(3) == load.reg(3) == value.reg(3) == 0xF4004000,
                "Wrong doorbell or register base",
            )
            transactions.append((bell, value, group))
    transactions.sort(key=lambda triple: triple[0].line)
    prior = 0
    for i, ((bell, value, group), lr) in enumerate(zip(transactions, callers, strict=True)):
        expected = 0 if i in (0, 1, len(callers) - 1) else channel
        check(prior < bell.line and group == expected and bell.regs["lr"] == lr, "Wrong command route")
        check(value.reg(6) == (observed if i == 1 else 0x10000), "Unexpected register response")
        prior = value.line
    ack, choice, returned = (hits[key][0] for key in ("create_ack", "chosen", "create_return"))
    check(
        hits["create_packet"][0].line
        < transactions[1][0].line
        < transactions[1][1].line
        < ack.line
        < choice.line
        < returned.line
        < hits["start_packet"][0].line
        < transactions[2][0].line,
        "CREATE and START ordering",
    )
    check(
        ack.reg(0) == choice.reg(0) == observed and choice.reg(4) == returned.reg(0) == channel,
        "CREATE channel selection",
    )
    start = hits["start_packet"][0]
    check(
        start.reg(1) == route.command
        and start.data[0] == start.data[4] == channel
        and start.data[1] == 0x1E
        and start.data[12:20] == pack(route.first - ALIAS, route.first - ALIAS + SIZE),
        "Start channel or parameter pair",
    )
    if not channel:
        check(start.data[28:] == hits["create_packet"][0].data[28:], "Shared control slot tail")
    return {
        "readback": hex(observed),
        "index": channel,
        "lock": hex(route.lock),
        "command": hex(route.command - ALIAS),
        "pool": hex(route.pool),
        "first_block": hex(route.first - ALIAS),
        "system_reads": len(hits["system_read"]),
        "channel_one_reads": len(hits["channel_read"]),
    }


def picture(hits, index, enc):
    """Bridge the original firmware calls with sampled asynchronous inputs and compare all returned bytes."""

    def hit(label):
        return hits[label][index]

    def match(condition, where):
        check(condition, f"Picture {index} at {where}")

    param = hit("param")
    route = enc.route
    body, extra = param.data[:524], param.data[524:]
    auxiliary = extra if body[7] else b""
    match((param.reg(0), param.reg(5) + 0x808, word(body) >> 16) == (DRIVER, AUX, index), "caller")
    match(
        word(hit("picnode").data, 16) == word(body, 12)
        and hit("picnode").reg(2) == param.reg(9) == 0x641209D8 + (index % 32) * 48,
        "linked picture",
    )
    match(
        (hit("ack").reg(0), hit("result").reg(7), body[4])
        == (0x10000, 0, int(index + 1 == len(hits["param"]))),
        "observed completion",
    )
    match(hit("quota").data[:8] == pack(24, 0), "capacity")
    match(
        (hit("lock").reg(0), hit("lock").reg(1), hit("relock").reg(4), hit("postlock").reg(6))
        == (route.lock, 0xFFFFFFFF, route.channel, route.channel)
        and hit("unlock").reg(0) == route.lock
        and (hit("selector").reg(0), hit("selector").reg(4)) == (1, route.channel),
        "lock boundary",
    )
    prior = hit("slot")
    match(
        prior.reg(0) == route.command and prior.data[:2] == bytes((route.channel, 0x23 if index else 0x1E)),
        "prior slot",
    )
    post = enc.send(body, prior.data, auxiliary)
    match(post.parameter == body and hit("saved").data == body[:76], "retained picture")
    match(
        post.operands
        == hit("issue").data[:52]
        == hit("handler").data[:52]
        == hit("presel").data[80:132]
        == hit("postlock").data[80:132],
        "nine address arguments",
    )
    match(
        post.first == body[12:76] == hit("control").data[64:] and post.third == hit("control").data[:64],
        "first and third descriptors",
    )
    packet = hit("packet")
    match(
        packet.reg(1) == route.command
        and post.command == packet.data
        and word(packet.data, 16) == post.blocks[0] - ALIAS,
        "64-byte command",
    )
    bell = hits["doorbell"][2 * index + 1] if route.channel else hits["system_door"][2 * index + 3]
    match(
        (bell.regs["lr"], bell.reg(1), bell.reg(2), bell.reg(3))
        == (0x639D2F89, route.command, 0x80000000, 0xF4004000)
        and packet.line < bell.line < hit("ack").line,
        "doorbell",
    )
    bases = post.blocks
    slices = (body[12:76], body[76:332], body[332:396], auxiliary, body[396:460], b"", body[460:])
    for i, source in enumerate(slices):
        offset = 4 + 7 * index + i
        before, after = hits["opacopy"][offset], hits["aftercopy"][offset]
        match((before.reg(0), before.reg(2), after.reg(8)) == (bases[i], len(source), bases[i]), "copy range")
        match(
            hits["block"][offset].data[:8] == pack(bases[i], SIZE)
            and hits["opain"][offset].data == pack(route.pool),
            "OPA source bank",
        )
        match(after.data[: len(source)] == source[:64], "observed copy prefix")
        if i not in (2, 4):
            match(enc.data(bases[i], len(source)) == source, "copied bytes")
        else:
            # The nested descriptor's pointer changes after its plain copy.
            live = enc.data(bases[i], 64)
            match(live[:4] + live[8:] == source[:4] + source[8:], "nested descriptor payload")
    for i in range(4):
        match(hits["reserve"][4 * index + i].data[:8] == pack(bases[i + 7], SIZE), "result reservation")
    for i in range(11):
        pop = hits["pop"][4 + index * 11 + i]
        head = (4 + 11 * index + i) % COUNT
        match(
            pop.reg(0) == route.pool and pop.data == pack(508 - i, (11 * index) % COUNT, head), "pool removal"
        )
        release = hits["release"][index * 11 + i]
        match(release.data == pack(route.pool, bases[RETURN_ORDER[i]], SIZE), "return order")
        push = hits["push"][2048 + index * 11 + i]
        match(
            push.reg(0) == route.pool
            and push.data
            == pack(
                497 + i,
                (11 * index + i) % COUNT,
                (4 + 11 * (index + 1)) % COUNT,
                bases[RETURN_ORDER[i]],
                SIZE,
            ),
            "pool insertion",
        )
    result = hit("response").data
    nonvcl, vcl = hit("nonvcl"), hit("vcl")
    match(hit("type").data == result[32:96] and (nonvcl.reg(1), vcl.reg(1)) == bases[7:9], "feedback")
    output = enc.accept(post, result[32:96], nonvcl.data, vcl.data, result[96:])
    match(hit("finish").data == pack(1, index + 1, 1, ES, CAPACITY, 24, 1), "outstanding quota")
    match(
        hit("first_result").data[12:] == nonvcl.data and hit("second_result").data == vcl.data,
        "descriptor copies",
    )
    match(output == hit("report").data, "140-byte report")
    return output


def transport(hits, log, period):
    """Match the 48-byte QEMU command log and the two nested pointer representations."""
    packets = []
    for line in log.splitlines():
        if line.startswith(b"cxd90045.imola: cmd #") and b" op=0x1f " in line:
            header, words = line.split(b" pkt=[", 1)[1].split(b"] ", 1)
            fields = words.split()
            check([s.split(b"=")[0] for s in fields] == [f"w{i}".encode() for i in range(10)], "Bus words")
            packets.append(
                bytes.fromhex(header.decode("ascii")) + pack(*(int(s.split(b"=")[1], 0) for s in fields))
            )
    check(packets == [h.data[:48] for h in hits["packet"]], "ARM and QEMU command mismatch")
    nested = [i for i, h in enumerate(hits["packet"]) if word(h.data, 24)]
    check(nested == list(range(2, len(packets), period)), "Unexpected auxiliary schedule")
    for j, before, after in zip(nested, hits["nested"], hits["nested_done"], strict=True):
        base = hits["packet"][j].data
        aux = hits["opacopy"][4 + 7 * j + 3]
        check((aux.reg(1), aux.reg(2)) == (AUX, 22), "Nested payload source")
        check(
            before.reg(8) == after.reg(8) == word(base, 24) + ALIAS
            and before.data == pack(0, aux.reg(0), 0x10016) + bytes(52)
            and after.data == pack(0, aux.reg(0) - ALIAS, 0x10016) + bytes(52),
            "Nested conversion",
        )
    return len(nested)


def slot_at_cut(raw, boundary, hits, active, selected, route):
    """Predict the exact packet at a quota-free cut from the preceding event prefix."""
    check(
        type(boundary) is int and 0 < boundary < len(raw) and raw[boundary - 1 : boundary] == b"\n",
        "Trace cut is not on a record boundary",
    )
    line = raw.count(b"\n", 0, boundary)
    publication = hits["report"][active - 1].line
    next_packet = hits["packet"][active].line
    bell = hits["doorbell"][2 * active] if route.channel else hits["system_door"][2 * active + 2]
    check(
        publication <= line < next_packet and publication < bell.line < next_packet,
        "Report outside the recording cut",
    )
    # The extended RAM capture follows the event-count sample in a second pause.
    # Require the earlier prefix and the later bytes to identify the same phase.
    pending = line < bell.line
    expected = hits["packet"][active - 1] if pending else hits["slot"][active]
    check(
        selected == expected.data and selected[1] == (0x1F if pending else 0x23),
        "Unexpected mid-clip mailbox packet",
    )
    return {
        "trace_line": line,
        "report_line": publication,
        "release_line": bell.line,
        "opcode": hex(selected[1]),
    }


def replay(images, hits, count, window, watched, route=DEFAULT_ROUTE):
    cpu = Encoder(images, watched=watched, fill=0xA5 if watched else 0x5A, route=route)
    active_driver = window("c1record", 0x043778F4, 0x5100)
    if hits.get("create_ack"):
        if route.channel:
            cpu.cpu.mem_write(Route(0).command, hits["create_packet"][0].data)
        observed = hits["create_ack"][0].reg(0)
        check(cpu.decode_create(observed) == route.channel, "Original CREATE decoder")
        check(
            cpu.decode_create(0) is None and cpu.decode_create(observed | 1) == 255,
            "Retry and error controls",
        )
        check(
            word(active_driver, 8) == route.channel and word(active_driver, 0x14) == route.pool,
            "Driver channel binding",
        )
        check(
            active_driver[0x18:0x20] == pack(0xA1D91800, 0x3F480) and word(active_driver, 0x4BC4) == 2,
            "Workspace and resource tag",
        )
        other = Route(1 - route.channel)
        for tag in ("c1record", "c1c"):
            unused = window(tag, other.pool - 0x60000000, 0x1010)
            check(
                unused[:4108]
                == pack(512, 0, 0) + b"".join(pack(other.first + i * SIZE, SIZE) for i in range(COUNT)),
                "Other pool changed",
            )
    pool_pa = route.pool - 0x60000000
    active = word(active_driver, 0x4BAC)
    check(0 < active < count and word(active_driver, 0x4BC0) == 0, "Expected an idle mid-clip cut")
    reports = []
    retired = []
    for i in range(count):
        reports.append(picture(hits, i, cpu))
        if hits.get("create_ack"):
            bell = hits["doorbell"][2 * i + 2] if route.channel else hits["system_door"][2 * i + 4]
            check(
                bell.reg(5) == route.channel and bell.reg(7) == hits["packet"][i].data[5], "Release arguments"
            )
            packet = cpu.retire(0x23, hits["packet"][i].data, bell.reg(7))
            retired.append(packet)
            if i + 1 < count:
                check(packet == hits["slot"][i + 1].data, "Release slot before the next picture")
        if i + 1 == active:
            check(active_driver[0x4BC8:0x4DD4] == cpu.data(DRIVER + 0x4BC8, 524), "Mid-clip parameter")
            check(window("c1record", pool_pa, 0x1010)[:4108] == cpu.data(route.pool, 4108), "Mid-clip pool")
    # Replay just the four observed block returns from the separate end callback.
    cpu_scratch = SCRATCH + 0x800
    for release in hits["release"][-4:]:
        cpu.cpu.mem_write(cpu_scratch, release.data[4:])
        cpu.run(0x639BAB1C, r0=DRIVER, r1=cpu_scratch)
    check(window("c1c", pool_pa, 0x1010)[:4108] == cpu.data(route.pool, 4108), "Final pool")
    check(cpu.state() == (512, (4 + 11 * count) % 512, (4 + 11 * count) % 512), "Final occupancy")
    if retired:
        closed = cpu.retire(0x10, retired[-1])
        system = cpu.retire(0x11, hits["create_packet"][0].data if route.channel else closed)
        final = window("c1after", BASE, 0xD000)
        check(final[256:320] == system, "END slot")
        if route.channel:
            check(final[0x4140:0x4180] == closed, "Channel close slot")
        retired.extend((closed, system))
    return reports, cpu.windows, active, retired


def check_policy(doc, stripes, cold=None):
    """Keep the original P62 contract and the explicit CCNR measurements separate."""
    opts = doc["args"]
    if cold is not None:
        check(
            cold in ("on", "off")
            and type(doc["requested_cold"]) is int
            and doc["requested_cold"] == int(cold == "on")
            and doc["cold_channel"] is (cold == "on")
            and opts["profile"] == ("p73" if cold == "on" else "p72"),
            "Cold channel policy",
        )
    else:
        check("requested_cold" not in doc and "cold_channel" not in doc, "Specify --cold-channel")
    if stripes is None:
        check("requested_ccnr" not in doc and "ccnr_stripes" not in doc, "Specify --ccnr-movie-stripes")
    else:
        check(
            stripes in ("on", "off")
            and type(doc["requested_ccnr"]) is int
            and doc["requested_ccnr"] == int(stripes == "on")
            and doc["ccnr_stripes"] is (stripes == "on"),
            "CCNR property mismatch",
        )
    if opts["profile"] == "none":
        check(
            stripes is not None
            and opts["unimp"] is False
            and "cap" not in doc
            and not ({"tcg.jsonl", "unimp.log", "profile.tsv"} & doc["logs"].keys())
            and all(row["trace"] == 0 for row in doc["samples"]),
            "Expected a QMP-only control",
        )
        return False
    check(
        (cold is not None or opts["profile"] == "p62") and opts["unimp"] is True and doc["cap"] == 95_000,
        "Trace settings",
    )
    return True


def compare(images, manifest, expected, stripes=None, static_luma=False, cold=None):
    from tools.research import _avcam_imola_media as media

    doc = json.loads(pinned(manifest, expected, 1 << 20))
    opts = doc["args"]
    check(
        doc["manifest"] == PACKAGE
        and type(doc["exit"]) is int
        and doc["exit"] == 0
        and datetime.fromisoformat(doc["finished"]).utcoffset() is not None,
        "Finished F01 capture",
    )
    check(
        opts["cold"] is True
        and type(opts["count"]) is int
        and opts["count"] == 1
        and doc["boot"]["sequencer"]["step"] == 42,
        "Single cold recording",
    )
    check(re.fullmatch("[0-9a-f]{64}", doc["qemu"]), "Executable digest")
    traced = check_policy(doc, stripes, cold)
    root = manifest.parent
    check(not static_luma or (traced and stripes == "on"), "Static luma requires a P62 stripe run")
    check(cold is None or static_luma, "Cold channel requires the static scene")
    route = Route(0 if cold == "on" else 1)
    count, total = series(root, doc, static_luma, route)
    mode = opts["mode"]
    check(doc["phase"] in (("odd", "even") if mode.startswith("4k24") else ("off",)), "SYSV phase")
    width, height, period = FORMATS[mode][:3]

    def window(tag, pa, size):
        (row,) = [v for v in doc["samples"] if v["tag"] == tag]
        data = pinned(root / f"{tag}-{pa:x}.bin", row["hashes"][hex(pa)], size)
        check(len(data) == size, f"Short {tag} window {pa:#x}")
        return data

    item = doc["export"]["CLIP/C0001.MP4"]
    data = pinned(root / "C0001.MP4", item["sha256"], 256 << 20)
    check(len(data) == item["size"], "Movie size")
    samples, config = media.video(data, count)
    if not traced:
        return {
            "capture_sha256": expected,
            "mode": mode,
            "pictures": count,
            "observation": "QMP and MP4 only",
            "ccnr": media.plane_bytes(window, width, height, stripes),
            "media": {
                "mp4_sha256": item["sha256"],
                "sample_bytes": sum(n for _, n in samples),
                "sample_sha256": sha(b"".join(data[p : p + n] for p, n in samples)),
            },
        }

    profile = captured_file(root, doc, "profile.tsv", 8192)
    check(profile.split() == "\n".join(probe_rows(cold)).encode("ascii").split(), "Unexpected probes")
    trace = captured_file(root, doc, "tcg.jsonl", 96 << 20)
    hits = events(trace, cold)
    grouping(hits, count, route)
    bus_log = captured_file(root, doc, "unimp.log", 128 << 20)
    nested = transport(hits, bus_log, period)
    check(
        window("c1record", 0x004D8CA0, 16) == pack(*LIMITS) and window("c1record", 0x004F77E8, 4) == bytes(4),
        "Kernel mapping",
    )
    check(
        window("c1record", 0x035C63B8, 40)[:12] == pack(0x6011F130, 0x6011F07C, 0x6011F410), "ORIL bindings"
    )
    mail = window("c1record", BASE, 0xD000)
    check(
        mail[192:256] == hits["header"][0].data
        and (not route.channel or mail[256:320] == hits["create_packet"][0].data),
        "Command table or creation slot",
    )
    check(
        hits["init_packet"][0].data[:2] == b"\x00\x0d"
        and hits["create_packet"][0].data[:2] == b"\x00\x0f"
        and hits["create_packet"][0].data[40:48] == pack(ES, CAPACITY),
        "Initial commands",
    )
    check(hits["start_packet"][0].data == hits["slot"][0].data, "First picture did not inherit ENC_START")
    binding = verify_create(hits, route) if cold is not None else None
    plain = replay(images, hits, count, window, False, route)
    check(replay(images, hits, count, window, True, route) == plain, "Trace comparison changed with hooks")
    reports, windows, active, retired = plain
    if binding:
        offset = route.command - ALIAS - BASE
        (cut,) = (r["trace"] for r in doc["samples"] if r["tag"] == "c1record")
        binding["slot"] = slot_at_cut(trace, cut, hits, active, mail[offset : offset + 64], route)
        binding["retired_sha256"] = sha(b"".join(retired))
        from tools.research import _avcam_imola_results as results

        (model_cut,) = (r["model"] for r in doc["samples"] if r["tag"] == "c1record")
        binding["results"] = results.compare(images, hits, route, retired, bus_log, window, model_cut, active)
    check(type(total) is int and 0 < total <= CAPACITY - 128 * count - 4095, "Invalid elementary stream size")
    ring = window("c1after", ES, (total + 128 * count + 4095) & ~4095)
    result = media.spans(data, ring, reports, samples, config, period, total)
    planes = media.before_and_after(window, hits, width, height, stripes)
    if static_luma:
        plane = window("c1record", 0x27000000, width * height)
        check(sha(plane) == planes["plane_sha256"], "Input changed during replay")
        result["static_luma"] = media.verify_decode(root / "C0001.MP4", plane, count)
        pinned(root / "C0001.MP4", item["sha256"], len(data))
    return {
        "capture_sha256": expected,
        "trace_sha256": doc["logs"]["tcg.jsonl"],
        **({"create": binding} if binding else {}),
        "mode": mode,
        "events": sum(map(len, hits.values())),
        "pictures": count,
        "nested": nested,
        "windows": windows,
        "mid_clip_completed": active,
        "pool_wraps": (4 + 11 * count) // 512,
        "returned": 4 + 11 * count,
        "packet_sha256": sha(b"".join(v.data for v in hits["packet"])),
        "reports_sha256": sha(b"".join(reports)),
        "media": result,
        "ccnr": planes,
    }
