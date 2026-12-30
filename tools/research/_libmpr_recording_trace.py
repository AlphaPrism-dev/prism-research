"""E2300050. Python binds the existing QEMU probe format to the Unicorn recorder inputs."""
from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import dataclass
from struct import pack, unpack_from

from project_paths import PROJECT_ROOT
from tools.research.libmpr_record_attributes import RATES, check
from tools.research.libmpr_stock_media_files import require

PROBES = PROJECT_ROOT / "docs/evidence/manifests/2300050-recorder-probes.tsv"
BLOCK = 0x1CC


@dataclass(frozen=True)
class Hit:
    position: int
    regs: dict
    data: bytes

    def reg(self, i):
        return self.regs[f"r{i}"]


def load_trace(raw, base, count):
    """The plugin's va is the probe address. A translated block's saved pc can differ."""
    require(0 < base < 0xFF000000 and base % 4096 == 0, "Invalid libmpr bias")
    profile = {}
    for line in PROBES.read_text(encoding="ascii").splitlines():
        image, offset, name, *reads = line.split()
        profile[name] = ({"mpr": base, "av": 0}[image] + int(offset, 16), reads)
    check(len(profile), 64, "probe definitions")
    hits = defaultdict(list)
    for position, line in enumerate(raw.splitlines()):
        row = json.loads(line)
        name = row["id"]
        address, reads = profile[name]
        check((row["type"], int(row["va"], 16), row["hit"]),
              ("probe_hit", address, len(hits[name]) + 1), f"{name} address/ordinal")
        regs = {k: int(v, 16) for k, v in row["regs"].items()}
        data = bytearray()
        for read, observed in zip(reads, row.get("deref", []), strict=True):
            expression, length = read.split(":")
            register, _, delta = expression.partition("+")
            payload = bytes.fromhex(observed["hex"])
            check((int(observed["addr"], 16), len(payload)),
                  (regs[register] + int(delta or "0", 0), int(length)), f"{name} register read")
            data.extend(payload)
        hits[name].append(Hit(position, regs, bytes(data)))

    repeats = {"multi_in": 4, "multi_out": 4, "bni_in": 4, "bni_out": 4,
               "arm_picture": count, "arm_report": count, "tkhd": 9, "stsd": 18, "visual": 8, "avcc": 8}
    check(set(hits), set(profile), "recording coverage")
    for name in profile:
        if name != "recorder_init":
            check(len(hits[name]), repeats.get(name, 1), f"{name} count")
    return hits


def ordered(hits, names):
    last = -1
    for name in names.split():
        require(hits[name][0].position > last, f"Out of order at {name}")
        last = hits[name][-1].position


def copy_group(hits, prefix, src, dest, first):
    """Require consecutive source and target ranges as well as equality of every byte."""
    previous = -1
    for index, (before, after) in enumerate(zip(hits[prefix + "_in"], hits[prefix + "_out"], strict=True)):
        require(previous < before.position < after.position, f"{prefix} copy order")
        previous = after.position
        target = dest + index * BLOCK
        check((before.reg(0), before.reg(1), before.reg(2), after.reg(0)),
              (target, src + index * BLOCK, BLOCK, target), f"{prefix} copy {index}")
        check(before.data, first if index == 0 else bytes(BLOCK), f"{prefix} source {index}")
        check(after.data, before.data, f"{prefix} destination {index}")


def request(hits, base, mode):
    at = {k: v[0] for k, v in hits.items()}
    ordered(hits, "rec_start convert def_switch converted multi_entry multi_in")
    ordered(hits, "multi_out bni_call bni_entry bni_in")
    ordered(hits, "bni_out line_request line_in line_out line manager widen set_writer writer copy copied pack_b")
    for name, ret in (("convert", 0x3DECB3), ("multi_entry", 0x3DE507), ("bni_entry", 0x407CBD),
                      ("line_request", 0x3EF05D), ("manager", 0x3F6647), ("writer", 0x3E88FF)):
        check(at[name].regs["lr"], base + ret, f"{name} return")
    start, converter = at["rec_start"], at["convert"]
    check(converter.reg(2), start.reg(2), "RecStart request pointer")
    check(converter.data, start.data, "RecStart request")
    check(unpack_from("<I4xIII", start.data, 8), (mode.quality, 2, 1, mode.definition), "quality and definition")
    check((at["def_switch"].reg(0), at["def_switch"].reg(3)), (mode.selector, mode.definition), "selector")
    src = converter.reg(0) + 0x44EC
    for key, reg in (("convert", 1), ("converted", 4), ("multi_entry", 1)):
        check(at[key].reg(reg), src, "converted record")
    record = at["multi_in"].data
    check(at["converted"].data, record[:32], "converted prefix")
    check(unpack_from("<IIIIHH", record, 12), (mode.selector, 1, 2, 1, *mode.pair), "line geometry")
    check(unpack_from("<II", record, 0x74), (mode.rate, 1), "line rate")
    multi = at["multi_entry"].reg(0)
    bni = at["bni_entry"].reg(0)
    line = at["line_request"].reg(0)
    copy_group(hits, "multi", src, multi + 0x39B0, record)
    call = at["bni_call"]
    check((call.reg(4), call.reg(0), call.reg(1), call.reg(3)),
          (multi, bni, multi + 0x39B0, base + 0x3E8F15), "BNI virtual call")
    check(call.data, pack("<I", base + 0x9DB9E0) + record[:32], "BNI vtable and input")
    check(at["bni_entry"].reg(1), multi + 0x39B0, "BNI input")
    copy_group(hits, "bni", multi + 0x39B0, bni + 0x8D8, record)
    check(at["line_request"].reg(1), bni + 0x8D8, "selected BNI record")
    copy_group(hits, "line", bni + 0x8D8, line + 0x60, record)
    check(at["line"].reg(6), base + 0x3E87C9, "line dispatch")
    check(at["line"].reg(0), at["manager"].reg(0), "manager receiver")
    for name in ("line", "manager"):
        check((at[name].reg(1), at[name].reg(2), at[name].reg(4)), (0, line + 0x60, line), "line zero")
        check(at[name].data, record[:128], "manager prefix")
    writer, cp = at["writer"], at["copy"]
    check(at["widen"].reg(4), line + 0x60, "manager input to widening")
    check(at["widen"].reg(5), at["manager"].reg(0), "manager identity")
    check((writer.reg(0), writer.reg(1)), (at["set_writer"].reg(0), at["set_writer"].reg(1)), "writer call")
    check((cp.reg(0), cp.reg(1), cp.reg(2)), (writer.reg(0) + 0x250, writer.reg(1), 88), "writer copy")
    check(cp.data, writer.data, "writer source")
    check(at["copied"].data, writer.data, "writer destination")
    check(at["pack_b"].reg(4), writer.reg(0), "filter identity")
    check(unpack_from("<8I", writer.data), (mode.selector, 3, 1, 1, *mode.pair, 1, 2), "wide attributes")
    # Two source bytes at +0x2a are not part of the 16-bit field at +0x28.
    check(unpack_from("<3I", writer.data, 48), (mode.rate, RATES[mode.rate][0], 1), "filter rate")
    attr = at["pack_b"].data
    check(attr[28:40], writer.data[32:42] + bytes(2), "filter timing fields")
    check(unpack_from("<IIIHHIII", attr), (mode.selector, 1, 3, *mode.pair, 1, 1, 2), "packed request")
    check(unpack_from("<4I", attr, 40), (mode.rate, 1, RATES[mode.rate][0], 0), "packed rate")
    return attr


def recorder(hits, base, mode, attr):
    at = {k: v[0] for k, v in hits.items()}
    ordered(hits, "pack_b sequence sequence_route set_attr attr_method attr_call setter gate store_pair "
                  "store_aspect accepted track geometry coded display track_call track_return profile_record media_offset")
    ordered(hits, "media_offset start_blocks arm_start sps_call sps_recorder sample sample_add sample_return "
                  "sample_config sps_list pps_input close_meta xml video close pps_list file")
    for name, ret in (("sequence", 0x61ED87), ("setter", 0x7E35A5), ("track", 0x7E378B),
                      ("sps_recorder", 0x7E3A7F), ("sample", 0x7DAE5F), ("pps_input", 0x7E3B47),
                      ("close", 0x7E387B), ("file", 0x7EA923)):
        check(at[name].regs["lr"], base + ret, f"{name} caller")
    arg = at["pack_b"].reg(2)
    for name in ("sequence", "sequence_route", "set_attr", "attr_method"):
        check((at[name].reg(1), at[name].reg(2)), (0, arg), f"{name} stream and pointer")
    for name in ("sequence", "attr_method"):
        check(at[name].data, attr, f"{name} source")
    for name in ("attr_call", "setter"):
        check(at[name].reg(1), arg, f"{name} argument")
    check(at["setter"].data[56:], attr, "setter input")
    rec = at["setter"].reg(0)
    # This address can be used by more than one construction before the request.
    init = hits["recorder_init"][-1]
    require(init.position < at["setter"].position, "Recorder initialization order")
    check((init.reg(0), init.regs["lr"]), (rec, base + 0x7E2555), "last constructor")
    for reg, names in ((0, "track sps_recorder sample pps_input close"),
                       (4, "geometry coded display track_call profile_record sample_add pps_list"), (5, "gate")):
        for name in names.split():
            check(at[name].reg(reg), rec, f"{name} recorder")
    check((at["store_pair"].reg(5), at["store_pair"].reg(3)),
          (rec + 0x58, int.from_bytes(attr[12:16], "little")), "pair store")
    check((at["store_aspect"].reg(5), at["store_aspect"].reg(0)), (rec + 0x68, 1), "aspect store")
    for name in ("accepted", "track_return", "sample_return"):
        check(at[name].reg(0), 0, f"{name} status")
    for name in ("track", "sps_recorder", "sample", "close_meta", "close"):
        check(at[name].data[:56], attr, f"{name} attributes")
    check(tuple(at["track"].reg(i) for i in (1, 2, 3)), (0, 0x400000, 0), "track arguments")
    check(tuple(at["media_offset"].reg(i) for i in (1, 2, 3)),
          (*unpack_from("<I", at["track"].data, 56), 192, 0), "payload offset output")
    w, h = mode.pair
    for name, r in (("coded", 1), ("display", 0)):
        check((at[name].reg(2), at[name].reg(r)), (w, h), f"{name} dimensions")
    call = at["track_call"]
    check((call.reg(1), call.reg(2)), (rec + 0x2310, rec + 0x20), "track descriptor")
    check(unpack_from("<4H", call.data, 68), (w, 0, h, 0), "display halves")
    check(unpack_from("<II", at["profile_record"].data, 16), (mode.nominal * 1000,) * 2, "nominal rates")
    for name in ("sample_add", "sample_config", "sps_list", "pps_list"):
        check((at[name].reg(0), at[name].reg(1)), (call.reg(0), 1), f"{name} track")
    check(at["file"].reg(6), call.reg(0), "MP4 handle at output")
    owner = at["attr_method"].reg(0)
    for name in ("attr_call", "sps_call", "close_meta", "xml"):
        check(at[name].reg(4), owner, "XAVC owner")
    sps, pps = at["sps_call"], at["pps_input"]
    check((sps.reg(1), sps.reg(2), pps.reg(1), pps.reg(2), pps.reg(3)), (0, 52, 0, 17, sps.reg(3) + 52),
          "adjacent parameter sets")
    check(tuple(at["sps_recorder"].reg(i) for i in (1, 2, 3)), (0, 52, sps.reg(3)), "SPS arguments")
    check(at["sps_recorder"].data[56:], sps.data, "SPS bytes")
    check(sps.data[52:], pps.data[:12], "PPS prefix")
    check(at["sps_list"].data, pack("<II", sps.reg(3), 52), "SPS list")
    check(at["pps_list"].data[:25], pack("<II", rec + 0x232, 17) + pps.data[:17], "saved PPS")
    check(at["sample_add"].data[:20], pack("<IIHHII", 2, 1, w, h, 72, 72), "sample template")
    check(at["sample_add"].data[20:36], at["sample_config"].data, "template configuration")
    check(at["sample_add"].reg(2) + 20, at["sample_config"].reg(3), "configuration input pointer")
    check(at["sample_config"].data[:5], bytes((1, 100, 0, mode.level, 3)), "AVC configuration")
    check(at["close_meta"].data[60:68], attr[12:20], "close profile")
    check(tuple(at["xml"].reg(i) for i in (0, 1, 3)), (w, h, mode.video[2]), "XML inputs")
    check(unpack_from("<IIIB3xIB3xHHI", at["video"].data), mode.video, "NRT video")
    check(at["video"].reg(2), 32, "NRT copy size")
    return sps.data[:52], pps.data[:17]


def encoder(hits, mode, count, model):
    at = {k: v[0] for k, v in hits.items()}
    ordered(hits, "arm_create start_blocks arm_start arm_picture close")
    ordered(hits, "arm_start arm_report close")
    create, start, blocks = (at[k] for k in ("arm_create", "arm_start", "start_blocks"))
    check(create.data[:2], b"\0\x0f", "CREATE opcode")
    check(unpack_from("<HH", create.data, 8), (3840, 2160), "CREATE bounds")
    check(start.data[:2], b"\0\x1e", "START opcode")
    check(start.data[28:], create.data[28:], "reused CREATE tail")
    check((start.reg(1), blocks.reg(5)), (create.reg(1),) * 2, "shared slot")
    check(tuple(blocks.reg(r) for r in (9, 8)), (0xA1E8EA00, 0xA1E8EE00), "channel zero START")
    bus = tuple(blocks.reg(r) - 0x20000000 for r in (9, 8))
    check(unpack_from("<II", start.data, 12), bus, "published START addresses")
    check(unpack_from("<3I", blocks.data, 12), (*mode.pair, mode.pair[0]), "START width, height, pitch")
    coding = blocks.data[64:128]
    check(coding, bytes.fromhex(model["w2_hex"]), "published coding block")
    check(unpack_from("<HI", coding, 0x36), (mode.tick, 240000), "START timing")
    check((coding[0x15], coding[0x17], coding[0x18]), (mode.slices, 100, mode.level), "START AVC settings")
    rate, = unpack_from("<I", coding, 0x24)
    check(((rate >> 8) + 1) << (6 + (rate & 255)), mode.target * 1_000_000, "START target rate")
    for i, picture in enumerate(hits["arm_picture"]):
        check((picture.reg(0), picture.reg(1), picture.data[1]), (0, start.reg(1), 0x1F), "PICTURE slot")
        check(unpack_from("<HB", picture.data, 6), (i, int(i == count - 1)), "picture sequence and final flag")


def writers(hits, mode, stamp, duration, offset):
    stream = hits["file"][0].reg(1)
    require(stream != 0, "Missing output stream")
    for name, reg, outputs in (("tkhd", 8, 3), ("stsd", 2, 3), ("visual", 8, 1), ("avcc", 2, 1)):
        rows = hits[name]
        check([x.reg(reg) for x in rows], [0] * (len(rows) - outputs) + [stream] * outputs, f"{name} passes")
        require(rows[0].position > hits["file"][0].position, f"{name} before output")
    check(hits["file"][0].reg(2), offset, "movie box position")
    for j, hit in enumerate(hits["tkhd"]):
        track = j % 3
        check(hit.data, hits["tkhd"][track].data, "stable track header")
        check(unpack_from("<QQI4xQ", hit.data, 16), (stamp, stamp, track + 1, duration), "track clocks")
        pair = mode.pair if track == 0 else (0, 0)
        check(unpack_from("<II", hit.data, 92), tuple(x << 16 for x in pair), "writer display")
    check(unpack_from("<HH", hits["visual"][-1].data, 18), mode.pair, "visual writer")
    check(hits["avcc"][-1].data[8:13], hits["sample_config"][0].data[:5], "configuration writer")
