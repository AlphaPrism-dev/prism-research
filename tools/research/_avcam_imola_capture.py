"""P62 QEMU/TCG input glue for the E1300028 Unicorn harness.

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
    COMMAND,
    COUNT,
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
    check,
    pack,
    pinned,
    sha,
    word,
)

PROFILE = PROJECT_ROOT / "docs/evidence/manifests/1300028-imola-probes.tsv"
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

    def reg(self, i):
        return self.regs[f"r{i}"]


def number(value):
    check(isinstance(value, str) and re.fullmatch("0x[0-9a-f]{8}", value), "Expected a 32-bit trace word")
    return int(value, 16)


def definitions():
    sites = {}
    for line in PROFILE.read_text(encoding="ascii").splitlines():
        provider, pc, label, *reads = line.split()
        check(provider == "av" and label not in sites, "Bad P62 entry")
        specs = []
        for term in reads:
            source, size = term.split(":")
            register, _, delta = source.partition("+")
            specs.append((register, int(delta or "0", 0), int(size)))
        sites[label] = int(pc, 16), specs
    check(len(sites) == len({pc for pc, _ in sites.values()}) == 57, "P62 profile mismatch")
    return sites


def events(raw):
    """Check instruction VA, per-site counters, the VD sequence and exact bounded reads."""
    check(raw.endswith(b"\n"), "Incomplete trace")
    sites = definitions()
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
            found[name].append(Hit(i, regs, bytes(data)))
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            raise ValueError(f"Trace line {i}: {exc}") from exc
    check(vd is not None, "Missing VD events")
    return found


def captured_file(root, doc, name, limit):
    return pinned(root / name, doc["logs"][name], limit)


def series(root, doc, static_luma=False):
    raw = captured_file(root, doc, "codec.jsonl", 1 << 20)
    create, start, stop = (json.loads(line) for line in raw.splitlines())
    check((create["ev"], start["ev"], stop["ev"]) == ("create_ch", "enc_start", "enc_stop"), "Codec order")
    check((create["ch"], create["es_base"], create["es_size"]) == (1, ES, CAPACITY), "ES identity")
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


def grouping(hits, n):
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
        "doorbell": 2 * n + 2,
        "initialize": 4,
        "read_base": 20 * n + 36,
        "block": 7 * n + 4,
        "opain": 7 * n + 4,
        "opanew": 4 * n,
        "system_door": 3,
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
        check(h.reg(0) == HEADER and word(h.data, 32) == COMMAND - ALIAS and h.data[56] == 1, "Slot table")
    for i, h in enumerate(hits["initialize"]):
        check(
            (h.reg(6), h.reg(9), h.reg(10))
            == (FIRST + (i - 1) * 0x80000, POOL + (i - 1) * 0x1014, FIRST + i * 0x80000),
            "Bank setup",
        )
    for i, h in enumerate(hits["push"][512:1024]):
        check(
            h.reg(0) == POOL and h.data == pack(i, i, 0, FIRST + i * SIZE, SIZE), "Channel-one initialization"
        )
    for i, h in enumerate(hits["release"][-4:]):
        check(h.data == pack(POOL, FIRST + i * SIZE, SIZE), "Start block release")


def picture(hits, index, enc):
    """Bridge the original firmware calls with sampled asynchronous inputs and compare all returned bytes."""

    def hit(label):
        return hits[label][index]

    def match(condition, where):
        check(condition, f"Picture {index} at {where}")

    param = hit("param")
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
        == (0x6805E8, 0xFFFFFFFF, 1, 1),
        "lock boundary",
    )
    prior = hit("slot")
    match(prior.reg(0) == COMMAND and prior.data[:2] == (b"\x01\x23" if index else b"\x01\x1e"), "prior slot")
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
        packet.reg(1) == COMMAND
        and post.command == packet.data
        and word(packet.data, 16) == post.blocks[0] - ALIAS,
        "64-byte command",
    )
    bell = hits["doorbell"][2 * index + 1]
    match(
        (bell.regs["lr"], bell.reg(1), bell.reg(2), bell.reg(3))
        == (0x639D2F89, COMMAND, 0x80000000, 0xF4004000)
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
            and hits["opain"][offset].data == pack(POOL),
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
        match(pop.reg(0) == POOL and pop.data == pack(508 - i, (11 * index) % COUNT, head), "pool removal")
        release = hits["release"][index * 11 + i]
        match(release.data == pack(POOL, bases[RETURN_ORDER[i]], SIZE), "return order")
        push = hits["push"][2048 + index * 11 + i]
        match(
            push.reg(0) == POOL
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


def replay(images, hits, count, window, watched):
    cpu = Encoder(images, watched=watched, fill=0xA5 if watched else 0x5A)
    active_driver = window("c1record", 0x043778F4, 0x5100)
    active = word(active_driver, 0x4BAC)
    check(0 < active < count and word(active_driver, 0x4BC0) == 0, "Expected an idle mid-clip cut")
    reports = []
    for i in range(count):
        reports.append(picture(hits, i, cpu))
        if i + 1 == active:
            check(active_driver[0x4BC8:0x4DD4] == cpu.data(DRIVER + 0x4BC8, 524), "Mid-clip parameter")
            check(window("c1record", 0x04371B28, 0x1010)[:4108] == cpu.data(POOL, 4108), "Mid-clip pool")
    # Replay just the four observed block returns from the separate end callback.
    cpu_scratch = SCRATCH + 0x800
    for release in hits["release"][-4:]:
        cpu.cpu.mem_write(cpu_scratch, release.data[4:])
        cpu.run(0x639BAB1C, r0=DRIVER, r1=cpu_scratch)
    check(window("c1c", 0x04371B28, 0x1010)[:4108] == cpu.data(POOL, 4108), "Final pool")
    check(cpu.state() == (512, (4 + 11 * count) % 512, (4 + 11 * count) % 512), "Final occupancy")
    return reports, cpu.windows, active


def check_policy(doc, stripes):
    """Keep the original P62 contract and the explicit CCNR measurements separate."""
    opts = doc["args"]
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
    check(opts["profile"] == "p62" and opts["unimp"] is True and doc["cap"] == 95_000, "P62 settings")
    return True


def compare(images, manifest, expected, stripes=None, static_luma=False):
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
    traced = check_policy(doc, stripes)
    root = manifest.parent
    check(not static_luma or (traced and stripes == "on"), "Static luma requires a P62 stripe run")
    count, total = series(root, doc, static_luma)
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
    check(profile.split() == PROFILE.read_bytes().split(), "Unexpected probes")
    hits = events(captured_file(root, doc, "tcg.jsonl", 96 << 20))
    grouping(hits, count)
    nested = transport(hits, captured_file(root, doc, "unimp.log", 128 << 20), period)
    check(
        window("c1record", 0x004D8CA0, 16) == pack(*LIMITS) and window("c1record", 0x004F77E8, 4) == bytes(4),
        "Kernel mapping",
    )
    check(
        window("c1record", 0x035C63B8, 40)[:12] == pack(0x6011F130, 0x6011F07C, 0x6011F410), "ORIL bindings"
    )
    mail = window("c1record", BASE, 0xD000)
    check(
        mail[192:256] == hits["header"][0].data and mail[256:320] == hits["create_packet"][0].data,
        "Command table or creation slot",
    )
    check(
        hits["init_packet"][0].data[:2] == b"\x00\x0d"
        and mail[256:258] == b"\x00\x0f"
        and mail[296:304] == pack(ES, CAPACITY),
        "Initial commands",
    )
    check(hits["start_packet"][0].data == hits["slot"][0].data, "First picture did not inherit ENC_START")
    plain = replay(images, hits, count, window, False)
    check(replay(images, hits, count, window, True) == plain, "Trace comparison changed with hooks")
    reports, windows, active = plain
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
