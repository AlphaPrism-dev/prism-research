"""E2300051. Match ILCE-6400 XAVC S 24p multiplex decisions to audio slots and file chunks.

Python joins the existing original-code Unicorn window, TCG observations and MP4 reader.
Only complete private single-clip virtual recordings enter this check.
"""
from __future__ import annotations

import argparse
import csv
import json
import subprocess
from collections import defaultdict
from dataclasses import dataclass
from hashlib import sha256
from itertools import pairwise
from pathlib import Path
from struct import error as StructError
from struct import pack, unpack_from

from project_paths import PROJECT_ROOT
from tools.research.libmpr_stock_media_files import Box, boxes, child, require, unpack

MANIFESTS = PROJECT_ROOT / "docs/evidence/manifests"
PROBES = MANIFESTS / "2300051-audio-probes.tsv"
LEDGER = MANIFESTS / "2300051-audio-carry.csv"
PROBE_SHA = "213856709d28bf5269248b648541276a185164f124baac65064a0bbd7f2bb2bd"
LEDGER_SHA = "b4547b411e429b2229582cac94ecf915fac66924cefa510a1017ea6d71744e21"
RATE, PERIOD, FRAMES_PER_UNIT = 48000, 2700, 1440
RING_BASE = 0x1D152000


def pinned(path, digest):
    data = path.read_bytes()
    if sha256(data).hexdigest() != digest:
        normalized = data.replace(b"\r\n", b"\n")
        require(sha256(normalized).hexdigest() == digest, f"Unexpected {path.name} SHA-256")
        return normalized
    return data


def word(data, offset=0):
    return unpack_from("<I", data, offset)[0]


def rows(path, digest, separator=","):
    return list(csv.DictReader(pinned(path, digest).decode("ascii").splitlines(), delimiter=separator))


def profile(name):
    sites = {}
    for row in rows(PROBES, PROBE_SHA, "\t"):
        if row[name] == "-":
            continue
        index, *reads = row[name].split()
        sites[int(index)] = (row["image"], row["va"], row["site"], *reads)
    require(sorted(sites) == list(range(1, 65)), "Incomplete probe order")
    return [sites[i] for i in sorted(sites)]


@dataclass(frozen=True)
class Hit:
    line: int
    regs: dict
    data: bytes

    def r(self, index):
        return self.regs[f"r{index}"]


def parse(raw, spec, bases):
    probes = {tag: (bases[image] + int(va, 16), refs) for image, va, tag, *refs in spec}
    hits = defaultdict(list)
    for line, text in enumerate(raw.splitlines(), 1):
        row = json.loads(text)
        tag = row["id"]
        address, reads = probes[tag]
        require(row["type"] == "probe_hit" and int(row["va"], 16) == address and
                row["hit"] == 1 + len(hits[tag]), f"Unexpected {tag} event at {line}")
        regs = {k: int(v, 16) for k, v in row["regs"].items()}
        payload = bytearray()
        for ref, observed in zip(reads, row.get("deref", []), strict=True):
            where, length = ref.split(":")
            register, _, delta = where.partition("+")
            value = bytes.fromhex(observed["hex"])
            require(len(value) == int(length) and int(observed["addr"], 16) == regs[register] + int(delta or "0", 0),
                    f"Unexpected {tag} dereference at {line}")
            payload.extend(value)
        hits[tag].append(Hit(line, regs, bytes(payload)))
    return hits


def chunk_sizes(data, table, count, stride):
    """Expand the actual chunk runs. Reject gaps, overlapping runs and reference changes."""
    sizes = child(data, table, b"stsz")
    require(unpack(data, sizes, ">II", 4) == (stride, count), "Track sample layout differs")
    positions = child(data, table, b"stco")
    total, = unpack(data, positions, ">I", 4)
    require(0 < total <= count, "Invalid chunk count")
    offsets = unpack(data, positions, f">{total}I", 8)
    mapping = child(data, table, b"stsc")
    n, = unpack(data, mapping, ">I", 4)
    require(1 <= n <= total, "Invalid chunk run count")
    runs = [unpack(data, mapping, ">III", 8 + 12*i) for i in range(n)]
    require(runs[0][0] == 1, "First chunk omitted")
    chunks = []
    for (first, size, ref), last in zip(runs, [r[0] for r in runs[1:]] + [total+1], strict=True):
        require(first < last <= total+1 and size and ref == 1, "Invalid chunk run")
        chunks.extend([size] * (last-first))
    require(sum(chunks) == count, "Chunk sizes disagree with stsz")
    return offsets, chunks


def movie_chunks(movie, count, ring):
    """Compare every stored stereo frame to its position in the independent SA3 cut."""
    parent = Box(b"file", 0, 0, len(movie))
    moov = child(movie, parent, b"moov")
    mdat = child(movie, parent, b"mdat")
    tracks = {}
    for track in boxes(movie, moov):
        if track.kind != b"trak":
            continue
        media = child(movie, track, b"mdia")
        kind, = unpack(movie, child(movie, media, b"hdlr"), ">4s", 8)
        require(kind not in tracks, "Repeated track")
        samples, width, scale, duration = {
            b"vide": (count, 0, 24000, count * 1001),
            b"soun": (count * 2002, 4, RATE, count * 2002),
            b"meta": (count, 1024, 24000, count * 1001),
        }[kind]
        header = child(movie, media, b"mdhd")
        require(unpack(movie, header, ">II", 12) == (scale, duration), "Media clock differs")
        table = child(movie, child(movie, media, b"minf"), b"stbl")
        offsets, chunks = chunk_sizes(movie, table, samples, width)
        tracks[kind] = chunks
        if kind == b"soun":
            cursor, prior = 0, mdat.payload
            for start, n in zip(offsets, chunks, strict=True):
                end = start + n*4
                require(prior <= start < end <= mdat.end, "Audio extent outside mdat or out of order")
                require(movie[start:end] == ring[cursor:cursor+n*4], "Stereo bytes disagree with the driver ring")
                cursor += n*4
                prior = end
    require(tracks[b"meta"] == tracks[b"vide"], "Metadata chunk boundaries differ")
    return tracks[b"vide"], tracks[b"soun"]


def transfer(rows, units, count):
    """Separate whole descriptors released from stereo frames already written."""
    from tools.research import libmpr_xavc_audio_window as window

    expected = count * 2002
    require(sum(units) == expected and 0 < len(units) < window.SLOTS-1, "Wrong PCM endpoint")
    require(units[:-1] == [FRAMES_PER_UNIT] * (len(units)-1) and 0 < units[-1] <= FRAMES_PER_UNIT,
            "Unexpected access unit lengths")
    consumed = written = carry = 0
    progress = []
    for index, (released, frames) in enumerate(rows):
        final = index == len(rows)-1
        require(0 < released <= len(units)-consumed and frames > 0, "Invalid transfer size")
        consumed += released
        written += frames
        carry = written - sum(units[:consumed])
        if final:
            require(consumed == len(units) and carry == 0, "Nonzero final residue")
        else:
            require(consumed < len(units) and 0 <= carry < units[consumed], "Carry outside next unit")
        progress.append(carry)
    require(written == expected, "PCM chunk sum differs from STOP")
    return progress


def prefix(records, writer):
    """Slot zero is the initial reader. Do not supply future offers to an earlier check."""
    from tools.research import libmpr_xavc_audio_window as window

    require(0 < writer <= len(records) < window.SLOTS, "Expected an unwrapped audio prefix")
    require(all(len(r) == window.STRIDE for r in records[:writer]), "Audio record length")
    data = b"".join(records[:writer])
    return bytes(window.STRIDE) + data + bytes((window.SLOTS-writer-1)*window.STRIDE)


def validate_reader(hits, name, count):
    stores, reads = hits[name + "_store"], hits[name + "_record"]
    require(len(stores) == len(reads) == count, f"Wrong {name} cursor count")
    for slot, (before, after) in enumerate(zip(stores, reads, strict=True), 1):
        require(before.line < after.line and word(before.data) == slot-1 and before.r(0) == slot
                and word(after.data) == slot, f"Wrong {name} reader advance")
    require(reads[-1].data[4] == 7 and all(e.data[4] != 7 for e in reads[:-1]), "Misplaced end marker")


def replay_terminal(w, records, before, last, branch):
    """Repeat the last-record test with the actual audio descriptors offered so far."""
    from tools.research import libmpr_xavc_audio_window as window

    stride, writer, reader, _list, live_writer, live_reader = unpack_from("<6I", before.data)
    require((stride, writer, reader) == (24, live_writer, live_reader) and 0 <= reader < writer, "List input")
    visible = min(writer-reader, window.LIMIT)
    slot = reader + visible
    require(last.r(1) == visible-1 and last.r(2) == before.r(2) + 24*slot and last.data[:24] == records[slot-1],
            "Unexpected last slot or bytes")
    require(last.data[24] == 1 and word(last.data, 28) == 1, "Expected video end and PCM")
    case = window.Case("measured", reader, writer)
    result = w.trial(case, records=prefix(records, writer))
    require((result.visible, result.tested_slot, result.tested_type) == (visible, slot, last.data[0]),
            "Replay tested a different record")
    require(result.branch == branch, "Replay branch differs")
    if branch == "next_check":
        require((result.conditional_count, result.conditional_reader) == (visible, writer), "Terminal advance")
    return slot


def quota(delta, previous, carried_ticks):
    """The measured 90 kHz subtraction and 48 kHz partial-unit projection."""
    time = delta - previous + carried_ticks
    require(0 <= time < 2**32, "Invalid elapsed time")
    whole, residual = divmod(time, PERIOD)
    return whole, residual, residual * RATE // 90000


def replay_quota(w, records, fill, start, division, decision, output, terminal):
    """Original arithmetic and list walk up to the test of r8, before other mux gates."""
    from tools.research import libmpr_xavc_audio_window as window

    m = w.m
    writer, reader = unpack_from("<II", fill.data, 4)
    slots = w._fill(window.Case("quota", reader, writer), prefix(records, writer))
    b = start.data
    require(start.r(11) == len(slots) and start.r(8) == 1 and word(b) == 1, "Invalid audio list inputs")
    require(word(b, 12) == RATE and word(b, 52) == PERIOD and word(b, 60) == start.r(10), "Wrong audio clocks")
    frames, ticks, partial = quota(word(b, 84), word(b, 60), word(b, 92))
    require((word(division.data, 24), word(division.data)) == (frames, ticks), "Unsigned division differs")
    m.uc.mem_write(w.mux, bytes(0x400))
    m.uc.mem_write(w.mux + 0xB8, b[:80])
    m.put(w.mux + 0x12C, int(terminal))
    m.put(w.mux + 0x370, w.info)
    m.uc.mem_write(w.frame, bytes(0x100))
    m.uc.mem_write(w.frame + 0x20, b[80:])
    pc = m.base + 0x59B8CE
    hook = m.uc.hook_add(m.unicorn.UC_HOOK_CODE, window._stop, m, begin=pc, end=pc)
    try:
        window._cut(m, 0x59B5E2, 0x59B8CE, r4=w.mux, r7=w.frame, r8=1, r10=start.r(10), r11=len(slots))
    finally:
        m.uc.hook_del(hook)
    for k in (8, 9, 10):
        require(m.uc.reg_read(m.arm.UC_ARM_REG_R0+k) == output.r(k), f"Quota register r{k}")
    require(m.read(w.frame + 0xC, 4) == decision.data[4:8] and
            m.read(w.frame + 0x20, 4) == decision.data[24:28] and
            m.read(w.frame + 0x34, 8) == decision.data[44:52], "Quota frame fields")
    require(m.word(w.mux + 0x104) == word(decision.data, 48) and
            m.word(w.mux + 0x108) == word(output.data, 8), "Quota output fields")
    if not terminal and output.r(8):
        require(word(decision.data, 44) == partial, "Wrong partial audio unit")
    return (reader, writer, frames, ticks, word(b, 96), word(decision.data, 44), word(output.data, 8))


def selections(hits, records, w):
    """Group each list fill with its own call result, including deferrals before video end."""
    fills, returns = hits["a_copy"], hits["after_check"]
    terminal_slots, quotas = [], []
    for i, fill in enumerate(fills):
        end = next(row for row in returns if row.line > fill.line)
        require(i+1 == len(fills) or end.line < fills[i+1].line, "Overlapping readiness calls")
        last = [h for h in hits["last_ptr"] if fill.line < h.line < end.line]
        if last:
            item, = last
            branch = "next_check" if item.data[0] == 7 else "defer"
            site = "grant" if branch == "next_check" else "defer"
            require(any(item.line < h.line < end.line for h in hits[site]), "Wrong terminal successor")
            require(word(end.data) == int(branch == "defer"), "Caller disagrees with marker decision")
            terminal_slots.append(replay_terminal(w, records, fill, item, branch))
        if hits["quota_in"]:
            start, division, decision, output = (hits[tag][i] for tag in
                                                 ("quota_in", "quota_out", "decision", "enable"))
            require(fill.line < start.line < division.line < decision.line < output.line < end.line,
                    "Quota checks cross readiness calls")
            detail = replay_quota(w, records, fill, start, division, decision, output, bool(last))
            quotas.append((*detail, word(end.data)))
    require(len(terminal_slots) == len(hits["last_ptr"]) == len(hits["v_end"]) and
            terminal_slots and terminal_slots[-1] == len(records), "Incomplete terminal sequence")
    require(len(quotas) == len(hits["quota_in"]), "Missing quota replay")
    return terminal_slots, quotas


def transfers(hits, video, audio, count):
    """Verify all descriptor steps, byte counts, ACK and follow-up command bytes."""
    records = [e.data for e in hits["write_info"]]
    require(records and records[-1] == pack("<B23x", 7), "Missing audio marker")
    validate_reader(hits, "a", len(records))
    validate_reader(hits, "v", 2*count+1)
    require([e.data[4:] for e in hits["a_record"]] == records, "Audio offer and reader payload differ")
    units = []
    for i, item in enumerate(records[:-1]):
        require(item[0] == 5 and word(item, 8) == 90000 + PERIOD*i and
                word(item, 16) == RING_BASE + i*5760 and word(item, 20) % 4 == 0, "Audio unit")
        units.append(word(item, 20)//4)
    require(sum(h.data[4] == 4 for h in hits["v_record"]) == count, "Video access units")
    rows = []
    groups = zip(video, audio, hits["positive"], hits["mux"], hits["v_publish"], hits["a_publish"], strict=True)
    for i, (pictures, frames, check, mux, vp, ap) in enumerate(groups):
        last = int(i+1 == len(audio))
        require(check.line < mux.line < vp.line < ap.line, "Multiplex call order")
        require(check.r(4) == mux.r(0) == vp.r(4) == ap.r(4), "Multiplexer identity")
        require(check.data[:12] == mux.data[:12], "Readiness result changed")
        v, released, amount = unpack_from("<3I", check.data)
        require((v, amount) == (2*pictures, 4*frames), "Readiness versus MP4 chunk")
        require((vp.r(1), ap.r(1)) == (v+last, released+last), "Incorrect marker increment")
        if hits["a_bytes"]:
            require(hits["a_bytes"][i].r(1) == amount, "Byte publication")
        rows.append((released, frames))
    carry = transfer(rows, units, count)
    if hits["commit"]:
        for i, entry in enumerate(hits["positive"]):
            before, after = unpack_from("<II", entry.data, 16)
            require((before, after) == (carry[i-1] if i else 0, carry[i]), "Committed carry disagrees")
    stop, = hits["stop_send"]
    require(word(stop.data) == 0x03052103 and unpack_from("<Q", stop.data, 16) == (count*2002,), "STOP sample")
    sequence = ["grant", "mux_end", "xavc_stop", "moov", "xavc_wait", "obj_send", "post_branch",
                "timing_final", "inact_send", "inact_rx"]
    require(all(len(hits[name]) == 1 for name in sequence), "Unexpected close path multiplicity")
    order = [hits[name][0].line for name in sequence]
    require(order == sorted(order), "Postprocessing precedes close")
    ack = hits["xavc_wait"][0]
    require(ack.r(0) == 0 and word(ack.data) == 0x4403, "Missing writer acknowledgment")
    msg = hits["obj_send"][0].data[:12]
    require(msg == pack("<III", 0x01092003, 0x1000C, 0) and
            any(order[5] < e.line < order[6] and e.data[:12] == msg for e in hits["enc_msg"]),
            "ENC_POSTPROC message")
    require(hits["inact_send"][0].data == hits["inact_rx"][0].data == pack("<4I", 0x3022103, 16, 0, 3),
            "INACTIVATE message")
    return records, rows, carry


def audio_extent(m, mux, frame, info, amount, previous, available):
    """Run the actual PCM byte-list caller through its conditional branch."""
    from tools.research import libmpr_xavc_audio_window as window

    m.put(mux + 0xB8, 1)
    m.put(mux + 0x368, info)
    m.put(frame + 0x0C, amount)
    m.put(frame + 0x30, previous)
    m.put(frame + 0x40, 0xFFFFFFFF)
    yes, no = 0x59C44E, 0x59BA7A
    hooks = []
    try:
        for pc in (yes, no):
            hooks.append(m.uc.hook_add(m.unicorn.UC_HOOK_CODE, window._stop, m,
                                       begin=m.base + pc, end=m.base + pc))
        edge = window._cut(m, 0x59BA30, yes, no, r4=mux, r7=frame)
    finally:
        for hook in hooks:
            m.uc.hook_del(hook)
    require(m.word(frame + 0x40) == available and m.trace.count(0x59971C) == 1, "Audio byte sum")
    require(edge == (yes if available >= amount + previous*4 else no), "Audio extent comparison")
    return int(edge == yes)


def replay_spans(hits, w, base, carry):
    """Check the byte-list comparison independently of the 80-entry descriptor list."""
    if not hits["need_audio"]:
        return []
    m = w.m
    # The helper only reads the address/length pairs through the last occupied
    # entry. The original guest payload addresses are opaque values in this cut.
    info, entries, out = m.reserve(20), m.reserve(1024), m.reserve(4)
    results = []
    granted = 0
    for kind in ("video", "audio"):
        for need, have in zip(hits["need_" + kind], hits["have_" + kind], strict=True):
            spans = [event for event in hits["span"] if need.line < event.line < have.line]
            vtable, _, capacity, begin, end = unpack_from("<5I", need.data)
            require(vtable == base+0xAAE5B8 and begin == 0 and 0 < end == len(spans) <= 128 and
                    end < capacity, "Unexpected span list")
            source = b"".join(event.data for event in spans)
            available = sum(word(event.data, 4) for event in spans)
            require(available == word(have.data) and have.r(0) == int(available >= need.r(2)), "Byte comparison")
            m.put(info, m.base+0xAAE5B8, entries, capacity, begin, end)
            m.uc.mem_write(entries, source)
            for target in (need.r(2), available, available+1):
                m.put(out, 0xFFFFFFFF)
                status = m.call(0x59971C, (w.mux, info, target, out))
                require((status, m.word(out)) == (int(available >= target), available) and
                        m.trace.count(0x599706) == len(spans), "Original byte threshold or visit count")
                require(m.read(entries, len(source)) == source, "Span comparison changed the input")
            if kind == "audio":
                owner, amount, previous = unpack_from("<III", need.data, 20)
                require(need.r(1) == owner and previous == (carry[granted-1] if granted else 0),
                        "Audio span owner or carry")
                require(amount+4*previous == need.r(2), "Wrong byte request for a partial first unit")
                require(audio_extent(m, w.mux, w.frame, info, amount, previous, available) == have.r(0),
                        "PCM caller and receiver disagree")
                if available == need.r(2):
                    require(not audio_extent(m, w.mux, w.frame, info, amount+4, previous, available),
                            "An extra stereo frame should exceed the final list")
                    require(not audio_extent(m, w.mux, w.frame, info, amount, previous+1, available),
                            "An extra carried frame should exceed the final list")
                edge = "sufficient" if have.r(0) else "short_audio"
                require(any(h.line == have.line+1 for h in hits[edge]), "Wrong audio successor")
                if have.r(0):
                    require(hits["a_bytes"][granted].r(1) == amount, "Wrong accepted amount")
                    granted += 1
                results.append((amount, previous, need.r(2), available, have.r(0)))
    require(granted == len(carry) and len(results) == len(hits["have_video"]), "Missing span checks")
    require(results[-1][2] == results[-1][3], "Expected exact audio consumption at the final threshold")
    return results


def validate_capture(directory, row, machines):
    def read(name, digest):
        return pinned(directory / name, digest)

    meta = json.loads(read("capture.json", row["capture_sha256"]))
    model = read("codec.jsonl", meta["logs"]["codec.jsonl"])
    create, start, stop = map(json.loads, model.splitlines())
    n = int(row["pictures"])
    require((meta["exit"], meta["args"]["mode"], meta["args"]["profile"], meta["label"]) ==
            (0, "4k24", row["profile"], row["run"]) and "incomplete" not in meta, "Wrong recording")
    require((create["ev"], create["ch"], start["ev"], start["target_bps"], start["time_scale"],
             start["num_units_in_tick"], stop["ev"], stop["why"], stop["frames"], stop["au_dropped"]) ==
            ("create_ch", 0, "enc_start", 57000000, 240000, 5005, "enc_stop", "final_picture", n, 0),
            "Wrong codec report")
    require((start["width"], start["height"]) == (3840, 2160) and start["valid"] is True,
            "Expected a valid UHD START")
    traced = row["profile"] != "none"
    flags = json.loads(read("launch.json", meta["logs"]["launch.json"]))["QEMU_EXTRA"].split()
    require(("-plugin" in flags) == traced and not {"-s", "-S", "-singlestep", "-gdb"}.intersection(flags),
            "Wrong observer policy")
    cuts = {sample["tag"]: sample for sample in meta["samples"]}
    expected = (2*n+1, (n*2002 + 1439)//1440+1)
    for name in ("c1after", "final"):
        cut = cuts[name]
        require((cut["input"], cut["state"], cut["enc"]) == (n, 0, 0), "Final state or input count differs")
        for pa in (0x1BAC0000, 0x1BAC1004):
            raw = read(f"{name}-{pa:x}.bin", cut["hashes"][hex(pa)])
            require(raw == pack("<II", *expected), "Final reader/writer pair differs")
    state = read("c1after-40d769c.bin", cuts["c1after"]["hashes"]["0x40d769c"])
    ring = read("c1after-1d152000.bin", cuts["c1after"]["hashes"]["0x1d152000"])
    require(len(ring) == 0x480000 and unpack_from("<IIQ", state, 0x30) == (0x43, 16, n*2002),
            "Wrong STOP target")
    require(unpack_from("<III", state, 0x1A0) == (RING_BASE, RING_BASE+n*2002*4, RING_BASE+len(ring)),
            "Wrong audio cursor")
    movie = read("C0001.MP4", row["mp4_sha256"])
    require(len(movie) == int(row["mp4_bytes"]) == meta["export"]["CLIP/C0001.MP4"]["size"],
            "Unexpected MP4 size")
    video, audio = movie_chunks(movie, n, ring)
    require(video == list(map(int, row["video"].split())) and audio == list(map(int, row["stereo"].split())),
            "File chunks differ from ledger")
    result = {"run": row["run"], "frames": n, "video": video, "stereo": audio,
              "pcm_sha256": sha256(ring[:n*2002*4]).hexdigest()}
    if not traced:
        require(not (directory / "tcg.jsonl").exists(), "Unexpected control trace")
        return result

    spec = profile(row["profile"])
    table = "".join("\t".join(line) + "\n" for line in spec).encode("ascii")
    require(read("profile.tsv", meta["logs"]["profile.tsv"]) == table, "Wrong probe profile")
    bases = {image: meta["map"][image][0] for image in ("mpr", "obj")}
    bases["av"] = 0
    hits = parse(read("tcg.jsonl", row["trace_sha256"]), spec, bases)
    records, batches, carry = transfers(hits, video, audio, n)
    require(len(records) == expected[1], "Driver and multiplexer slot counts differ")
    replays = []
    for machine in machines:
        slots, quotas = selections(hits, records, machine)
        spans = replay_spans(hits, machine, bases["mpr"], carry)
        replays.append((slots, quotas, spans))
    require(len(replays) == 2 and replays[0] == replays[1], "Relocation changed results")
    terminal, quota_checks, span_checks = replays[0]
    result.update(released=[c for c, _ in batches], carry=carry, terminal_slots=terminal,
                  quota_checks=quota_checks, audio_bytes=span_checks)
    return result


def verify(tree: Path, root: Path, reverse=False):
    from tools.research import libmpr_xavc_audio_window as window

    cases = rows(LEDGER, LEDGER_SHA)
    layouts = window.writers.BASES
    machines = [window._Window(window.ensure_ready(tree, base)) for base in (layouts[::-1] if reverse else layouts)]
    checks = [validate_capture(root / row["run"], row, machines) for row in (cases[::-1] if reverse else cases)]
    return sorted(checks, key=lambda x: x["run"])


# E2300052. These four profiles use the reordered IMOLA GOP and whole-GOP endpoints.
CHUNKS = MANIFESTS / "2300052-xavc-chunks.csv"
CHUNKS_SHA = "b5f13a9d85771b2e0caa4f8c7600bb872202778edbba9a277ce635e765416d74"
MODES = {"hd": (60000, 50), "4k30": (30000, 97), "4k24": (24000, 57), "4k24-100": (24000, 97)}


def chunk_projection(scale, pictures):
    """Predict all boundaries from the media time scale and picture count alone."""
    require(scale in (60000, 30000, 24000), "Unsupported video time scale")
    group = scale // 1000
    require(0 < pictures <= 65536 and pictures % (group//2) == 0, "Expected whole GOPs")
    step = (group-1) * 1001 * 90000 // scale
    video = [group] * (pictures//group)
    if pictures % group:
        video.append(pictures % group)
    ends = [0] + [i*step*RATE//90000 for i in range(1, len(video))]
    ends.append(pictures*1001*RATE//scale)
    return video, [b-a for a, b in pairwise(ends)]


def read_boundaries(movie):
    """Read the three tables without assuming any grouping or rounding rule."""
    root = Box(b"file", 0, 0, len(movie))
    moov = child(movie, root, b"moov")
    movie_header = child(movie, moov, b"mvhd")
    require(unpack(movie, movie_header, "B", 0) == (0,), "Expected version-zero mvhd")
    timescale, duration = unpack(movie, movie_header, ">II", 12)
    tracks = {}
    for track in boxes(movie, moov):
        if track.kind != b"trak":
            continue
        media = child(movie, track, b"mdia")
        name, = unpack(movie, child(movie, media, b"hdlr"), ">4s", 8)
        require(name not in tracks, "Repeated track")
        expected, delta = {b"vide": (0, 1001), b"meta": (1024, 1001), b"soun": (4, 1)}[name]
        media_header = child(movie, media, b"mdhd")
        track_header = child(movie, track, b"tkhd")
        for header in (media_header, track_header):
            require(unpack(movie, header, "B", 0) == (0,), "Expected version-zero track and media headers")
        scale, ticks = unpack(movie, media_header, ">II", 12)
        table = child(movie, child(movie, media, b"minf"), b"stbl")
        count, = unpack(movie, child(movie, table, b"stsz"), ">I", 8)
        require(0 < count <= 2**31 and scale and timescale and ticks == count*delta and
                duration*scale == ticks*timescale, "Track duration differs")
        require(unpack(movie, track_header, ">I", 20) == (duration,), "Track header differs")
        require(unpack(movie, child(movie, table, b"stts"), ">III", 4) == (1, count, delta), "Sample timing")
        _positions, sizes = chunk_sizes(movie, table, count, expected)
        tracks[name] = (scale, count, sizes)
    video, audio = tracks[b"vide"], tracks[b"soun"]
    require(video == tracks[b"meta"] and audio[0] == RATE, "Metadata or audio clock differs")
    return video[0], video[1], video[2], audio[2]


def compare_boundaries(scale, count, video, audio):
    """Count differing cumulative positions, excluding the separately determined endpoint."""
    expected = chunk_projection(scale, count)
    require(expected == (video, audio), "Observed video or stereo chunks differ from projection")
    group = scale // 1000
    interval = (group-1) * 1001
    step = interval*90000//scale
    bad = [0, 0, 0, 0]
    observed = 0
    for i, size in enumerate(audio[:-1], 1):
        observed += size
        alternatives = (i*(step*RATE//90000), i*interval*RATE//scale,
                        (i*interval*90000//scale)*RATE//90000, i*group*1001*RATE//scale)
        for k, candidate in enumerate(alternatives):
            bad[k] += int(candidate != observed)
    return bad


def archived_boundaries(root, row):
    folder = root / row["run"]
    meta = json.loads(pinned(folder / "capture.json", row["capture_sha256"]))
    key = "CLIP/" + row["file"]
    files = meta.get("files", meta.get("export"))
    source = files[key]
    identity = row["mp4_sha256"]
    if identity in {"empty", "absent"}:
        if identity == "absent":
            require(source is None, "Missing entry unexpectedly present")
        else:
            require(source is not None and source["size"] == 0, "Empty file entry differs")
        return
    require(source["sha256"] == identity and source["size"] == int(row["bytes"]), "Receipt differs")
    events = pinned(folder / "codec.jsonl", meta.get("codec") or meta["logs"]["codec.jsonl"])
    start = (int(row["file"][1:5])-1)*3
    create, opened, closed = map(json.loads, events.splitlines()[start:start+3])
    scale, target = MODES[row["mode"]]
    require((create["ev"], opened["ev"], closed["ev"]) == ("create_ch", "enc_start", "enc_stop") and
            opened["valid"] is True and opened["gop_fidelity"] and
            (opened["M"], opened["N"], opened["Nd"]) == (3, scale//2000, scale//1000) and
            (opened["time_scale"], opened["num_units_in_tick"]) == (240000, 120120000//scale) and
            opened["target_bps"] == target*1_000_000 and closed["why"] == "final_picture" and
            closed["au_dropped"] == 0 and closed["frames"] == int(row["pictures"]), "GOP receipt differs")
    movie = pinned(folder / row["file"], identity)
    require(len(movie) == source["size"] and read_boundaries(movie) == boundary_row(row),
            "Movie tables disagree with the ledger")


def boundary_row(row):
    return (MODES[row["mode"]][0], int(row["pictures"]), list(map(int, row["video_chunks"].split())),
            list(map(int, row["stereo_chunks"].split())))


def packet_chunks(packets):
    """Recover chunks solely from gaps between consecutive, uncompressed PCM packets."""
    end = -1
    frames = 0
    sizes = []
    for packet in packets:
        start, size = int(packet["pos"]), int(packet["size"])
        require(start >= end and size > 0 and size % 4 == 0, "Invalid PCM packet extent")
        require(int(packet["pts"]) == frames, "Discontinuous PCM packet timestamps")
        if start != end:
            sizes.append(0)
        sizes[-1] += size//4
        frames += size//4
        end = start + size
    require(bool(sizes), "No PCM packets")
    return sizes


def packet_audit(path, chunks):
    """Observe stream-level duration separately from actual packet timestamps and sizes."""
    values = []
    for ignore in ("0", "1"):
        cmd = ["ffprobe", "-v", "error", "-ignore_editlist", ignore, "-protocol_whitelist", "file",
               "-select_streams", "a", "-show_packets", "-show_entries",
               "packet=pos,size,pts:stream=codec_name,time_base,duration_ts,nb_frames",
               "-of", "json", str(path.resolve())]
        report = json.loads(subprocess.check_output(cmd, timeout=30))
        require(packet_chunks(report["packets"]) == chunks, "FFprobe packet grouping differs")
        stream, = report["streams"]
        require((stream["codec_name"], stream["time_base"], int(stream["nb_frames"])) ==
                ("pcm_s16be", "1/48000", sum(chunks)), "Unexpected audio stream")
        values.append(int(stream["duration_ts"])-sum(chunks))
    return tuple(values)


def boundaries(root=None, reverse=False, *, ffprobe=False):
    """Public table check, optionally tied back to each private capture and MP4."""
    ledger = rows(CHUNKS, CHUNKS_SHA)
    result = {key: {"movies": 0, "pictures": 0, "stereo": 0, "interior": 0,
                    "different": [0]*4, "affected_movies": [0]*4} for key in MODES}
    identities = set()
    require(root is not None or not ffprobe, "FFprobe needs private movies")
    for row in reversed(ledger) if reverse else ledger:
        if root is not None:
            archived_boundaries(root, row)
        digest = row["mp4_sha256"]
        if digest in {"empty", "absent"}:
            continue
        require(digest not in identities, "Repeated movie identity")
        identities.add(digest)
        scale, count, video, audio = boundary_row(row)
        errors = compare_boundaries(scale, count, video, audio)
        item = result[row["mode"]]
        item["movies"] += 1
        item["pictures"] += count
        item["stereo"] += sum(audio)
        item["interior"] += len(audio)-1
        if ffprobe:
            normal, ignored = packet_audit(root / row["run"] / row["file"], audio)
            label = f"{normal},{ignored}"
            counts = item.setdefault("duration_offsets_normal_ignored", {})
            counts[label] = counts.get(label, 0) + 1
        for i, n in enumerate(errors):
            item["different"][i] += n
            item["affected_movies"][i] += int(n > 0)
    return {"checked_private_files": root is not None, "modes": result,
            "alternative_order": ["repeat_first", "direct", "late_tick_floor", "full_group"]}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tree", type=Path, help="ILCE-6400 v2.00 extracted dev tree for the E2300051 replay")
    parser.add_argument("--root", type=Path, help="private capture root for the selected ledger")
    alternative = parser.add_mutually_exclusive_group()
    alternative.add_argument("--boundaries", action="store_true", help="check the public E2300052 table")
    alternative.add_argument("--movie", type=Path, help="test one local XAVC S MP4 against E2300052")
    parser.add_argument("--ffprobe", action="store_true", help="independent packet check with --boundaries --root")
    parser.add_argument("--reverse", action="store_true")
    args = parser.parse_args(argv)
    if args.ffprobe and not (args.boundaries and args.root):
        parser.error("--ffprobe requires --boundaries and --root")
    try:
        if args.movie:
            if args.tree or args.root or args.reverse:
                parser.error("--movie takes only a local MP4 path")
            scale, count, video, audio = read_boundaries(args.movie.read_bytes())
            expected_video, expected_audio = chunk_projection(scale, count)
            result = {"observed": [video, audio], "projected": [expected_video, expected_audio],
                      "matches": (video, audio) == (expected_video, expected_audio)}
        elif args.boundaries:
            if args.tree:
                parser.error("--boundaries uses a table and optional --root, without the firmware tree")
            result = boundaries(args.root, args.reverse, ffprobe=args.ffprobe)
        else:
            if not args.tree or not args.root:
                parser.error("E2300051 requires --tree DEV and --root CAPTURES")
            result = verify(args.tree, args.root, args.reverse)
        print(json.dumps(result, sort_keys=True, indent=2))
        if args.movie and not result["matches"]:
            parser.exit(1)
    except (OSError, KeyError, ValueError, StructError, subprocess.SubprocessError) as error:
        parser.error(f"XAVC audio check failed. {error}")


if __name__ == "__main__":
    main()
