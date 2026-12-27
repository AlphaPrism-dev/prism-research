"""Check complete F01 IMOLA reports against the guest's XAVC S sample tables.

Python extends qemu_codec_report using the project's MP4/SPS readers and FFmpeg.
This is deliberately scoped to the fixed, neutral HD60 and 4K30 codec models.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import struct
import subprocess
from dataclasses import dataclass
from pathlib import Path

from tools.research.libmpr_stock_media_files import (
    Box,
    boxes,
    child,
    one,
    require,
    sha256,
    unpack,
)
from tools.research.libmpr_stock_media_timeline import sample_extents
from tools.research.qemu_opengate_runner import (
    _BitReader,
    _rbsp_from_nal,
    parse_h264_sps,
)


@dataclass(frozen=True)
class Format:
    width: int
    height: int
    rate: int
    n: int
    slices: int
    level: int
    target: int

    @property
    def idr_period(self):
        return 2 * self.n

    @property
    def au_bytes(self):
        # Model rounds each access unit separately to the nearest byte.
        return (self.target * 1001 + 4 * self.rate) // (8 * self.rate)


HD = Format(1920, 1080, 60000, 30, 4, 42, 50000000)
UHD = Format(3840, 2160, 30000, 15, 8, 51, 97000000)
UHD24 = Format(3840, 2160, 24000, 12, 8, 51, 57000000)
UHD24_HIGH = Format(3840, 2160, 24000, 12, 8, 51, 97000000)


def _pinned(path, digest, cap):
    if path.is_symlink() or not path.is_file():
        raise FileNotFoundError(
            f"Missing regular file {path}. Export the QEMU inputs as in E2300045."
        )
    require(0 < path.stat().st_size <= cap, f"Empty or oversized input: {path}")
    raw = path.read_bytes()
    require(sha256(raw) == digest, f"Input SHA-256 differs: {path}")
    return raw


def ensure_ready(report, clip, report_sha, clip_sha):
    """Pin both existing files before calling either host program."""
    data = _pinned(report, report_sha, 1 << 20), _pinned(clip, clip_sha, 128 << 20)
    for tool in ("ffprobe", "ffmpeg"):
        if not shutil.which(tool):
            raise FileNotFoundError(
                f"Missing {tool} on PATH. Install FFmpeg with both command-line programs."
            )
    return data


def recording(raw, *, static_luma=False):
    events = [json.loads(line) for line in raw.splitlines()]
    require(
        len(events) == 3
        and all(isinstance(e, dict) for e in events)
        and [e.get("ev") for e in events] == ["create_ch", "enc_start", "enc_stop"],
        "Expected one complete create, start and stop sequence",
    )
    create, start, stop = events
    fmt = {2002: HD, 4004: UHD}.get(start["num_units_in_tick"])
    if start["num_units_in_tick"] == 5005:
        fmt = {57000000: UHD24, 97000000: UHD24_HIGH}.get(start["target_bps"])
    require(
        fmt is not None and start["time_scale"] == 240000 and start["valid"] is True,
        "Unsupported or invalid encoder timing",
    )
    fields = (
        "width",
        "height",
        "M",
        "N",
        "Nd",
        "slices",
        "profile_idc",
        "level_idc",
        "chroma",
        "depth",
        "target_bps",
        "au_bytes",
    )
    expected = (
        fmt.width,
        fmt.height,
        3,
        fmt.n,
        fmt.idr_period,
        fmt.slices,
        100,
        fmt.level,
        1,
        0,
        fmt.target,
        fmt.au_bytes,
    )
    require(
        tuple(start[key] for key in fields) == expected,
        "Unexpected stock HD60, 4K30 or 4K24 configuration",
    )
    require(
        create["es_base"] == start["es_base"]
        and create["es_size"] == start["es_size"]
        and create["max_w"] >= fmt.width
        and create["max_h"] >= fmt.height,
        "Channel and encoder start disagree",
    )
    count = stop["frames"]
    require(
        type(count) is int and 0 < count <= 300 and count % fmt.n == 0,
        "Incomplete GOP or frame bound",
    )
    reordered = "gop_fidelity" in start
    require(not reordered or isinstance(start["gop_fidelity"], dict), "Bad GOP report")
    if static_luma:
        require(
            reordered
            and start["gop_fidelity"]
            == {"deblock_disabled": True, "static_luma": True, "chroma": 128}
            and all(
                type(start["gop_fidelity"][k]) is bool
                for k in ("deblock_disabled", "static_luma")
            ),
            "Missing static luma encoder settings",
        )
    else:
        require(
            not reordered or "static_luma" not in start["gop_fidelity"],
            "This recording requires --luma-cut",
        )
    period = fmt.idr_period if reordered else fmt.n
    require(
        stop["why"] == "final_picture"
        and stop["au_dropped"] == stop["es_wraps"] == 0
        and stop["idr"] == (count + period - 1) // period
        and stop["target_bps"] == fmt.target
        and type(stop["au_max"]) is int
        and fmt.au_bytes
        <= stop["au_max"]
        <= ((1 << 20) if static_luma else fmt.au_bytes)
        and stop["es_bytes"] == count * fmt.au_bytes,
        "Encoder stop totals disagree",
    )
    return fmt, count, reordered


def config(data, entry, fmt, reordered):
    """Read the actual parameter sets and the two slice-header field widths."""
    require(
        unpack(data, entry, ">HH", 24) == (fmt.width, fmt.height),
        "avc1 dimensions disagree",
    )
    avcc = child(data, entry, b"avcC", 78)
    require(
        unpack(data, avcc, ">6B", 0) == (1, 100, 0, fmt.level, 255, 225),
        "Expected 4-byte NAL lengths and one High-profile SPS",
    )
    (sn,) = unpack(data, avcc, ">H", 6)
    np, pn = unpack(data, avcc, ">BH", 8 + sn)
    require(
        np == 1 and sn > 0 and pn > 0 and avcc.end - avcc.payload == 15 + sn + pn,
        "Invalid parameter-set extents",
    )
    (sps,) = unpack(data, avcc, f">{sn}s", 8)
    (pps,) = unpack(data, avcc, f">{pn}s", 11 + sn)
    require(
        unpack(data, avcc, ">4B", 11 + sn + pn) == (253, 248, 248, 0),
        "Unexpected avcC extension",
    )
    shape = parse_h264_sps(sps)
    require(
        (
            shape["width"],
            shape["height"],
            shape["profile_idc"],
            shape["level_idc"],
            shape["frame_mbs_only_flag"],
            pps[0] & 31,
        )
        == (fmt.width, fmt.height, 100, fmt.level, 1, 8),
        "SPS or PPS differs from the progressive movie profile",
    )
    pps_reader = _BitReader(_rbsp_from_nal(pps[1:]))
    require(
        (pps_reader.read_ue(), pps_reader.read_ue(), pps_reader.read_bits(1))
        == (0, 0, 0),
        "Expected the model's CAVLC PPS 0 referencing SPS 0",
    )
    br = _BitReader(_rbsp_from_nal(sps[1:]))
    br.read_bits(24)
    require(
        [br.read_ue() for _ in range(4)] == [0, 1, 0, 0] and br.read_bits(2) == 0,
        "Unexpected SPS prefix",
    )
    frame_width, poc_type = 4 + br.read_ue(), br.read_ue()
    poc_width = 4 + br.read_ue() if poc_type == 0 else 0
    expected_poc = (fmt.idr_period + 1).bit_length() if reordered else 0
    expected_frame = max(4, (fmt.idr_period // 3).bit_length()) if reordered else 4
    require(
        (frame_width, poc_type, poc_width)
        == (expected_frame, 0 if reordered else 2, expected_poc),
        "Unexpected frame_num or POC field width",
    )
    return frame_width, poc_width, sn + pn + 8


def offsets(data, table, count, reordered):
    """Build the composition offsets, rejecting extra rows and hidden tails."""
    tables = [t for t in boxes(data, table) if t.kind == b"ctts"]
    require(len(tables) == int(reordered), "Missing or unexpected ctts")
    if not tables:
        return [0] * count
    (box,) = tables
    flags, rows = unpack(data, box, ">II", 0)
    require(
        flags == 0 and rows * 3 == count * 2 and box.end - box.payload == 8 + 8 * rows,
        "Unexpected composition table shape",
    )
    result = []
    for i in range(rows):
        size, value = unpack(data, box, ">II", 8 + 8 * i)
        require(
            (size, value) == ((1, 3003) if i % 2 == 0 else (2, 0)),
            f"Unexpected ctts row {i}",
        )
        result.extend([value] * size)
    return result


def picture(data, i, fmt, widths, reordered, *, budget=None):
    """Check all slices in coding order. The return value describes their common type."""
    frame_bits, poc_bits, config_bytes = widths
    position = i % (fmt.idr_period if reordered else fmt.n)
    idr = position == 0
    ref = not reordered or position % 3 == 0
    kind = "I" if position % fmt.n == 0 else ("P" if ref else "B")
    count = fmt.slices if reordered else 1
    actual = len(data) + (config_bytes if idr else 6)
    if budget is None:
        require(actual == fmt.au_bytes, f"Unexpected stored size at picture {i}")
    else:
        require(
            reordered and 0 <= budget <= fmt.au_bytes and actual <= 1 << 20,
            f"Static luma size bound at picture {i}",
        )
    expected = ([6] if idr else []) + [5 if idr else 1] * count + [12]
    mbs = (fmt.height + 15) // 16
    stride = (mbs + count - 1) // count
    n = 0
    at = 0
    for unit in expected:
        if unit == 12 and budget is not None and at == len(data):
            # A literal intra picture can exhaust the current filler budget.
            require(actual + 6 >= budget, f"Missing required filler at picture {i}")
            break
        require(at + 5 <= len(data), f"Missing NAL unit at picture {i}")
        size = int.from_bytes(data[at : at + 4], "big")
        at += 4
        end = at + size
        require(
            size > 1 and end <= len(data) and data[at] & 0x9F == unit,
            f"Invalid NAL at picture {i}",
        )
        if unit == 12:
            if budget is not None:
                require(
                    actual == budget and size > 2,
                    f"Unexpected filler budget at picture {i}",
                )
            require(
                data[end - 1] == 0x80
                and data.count(b"\xff", at + 1, end - 1) == size - 2,
                f"Malformed filler at picture {i}",
            )
        if unit in (1, 5):
            bits = _BitReader(_rbsp_from_nal(data[at + 1 : min(end, at + 24)]))
            first, slice_type, pps = bits.read_ue(), bits.read_ue(), bits.read_ue()
            row = 0 if n == 0 else mbs - (count - n) * stride
            require(
                (first, slice_type, pps, bool(data[at] & 0x60))
                == (row * (fmt.width // 16), {"I": 7, "P": 5, "B": 6}[kind], 0, ref),
                f"Slice {n} start, type or reference differs at picture {i}",
            )
            number = (position + 2) // 3 if reordered else position & 15
            require(
                bits.read_bits(frame_bits) == number,
                f"frame_num differs at picture {i}",
            )
            if idr:
                bits.read_ue()  # idr_pic_id
            if reordered:
                poc = position if ref else position - 3
                require(
                    bits.read_bits(poc_bits) == poc % (1 << poc_bits),
                    f"POC differs at picture {i}",
                )
            n += 1
        at = end
    require(at == len(data), f"Trailing bytes at picture {i}")
    return kind, idr


def _chunks(data, table, count):
    """Resolve stsc runs over the 32-bit chunk directory for a fixed-size track."""
    co, sc = child(data, table, b"stco"), child(data, table, b"stsc")
    flags, chunks = unpack(data, co, ">II", 0)
    require(
        not flags and 0 < chunks <= 300 and co.end - co.payload == 8 + chunks * 4,
        "Bad stco",
    )
    starts = unpack(data, co, f">{chunks}I", 8)
    flags, rows = unpack(data, sc, ">II", 0)
    require(
        not flags and 0 < rows <= chunks and sc.end - sc.payload == 8 + rows * 12,
        "Bad stsc",
    )
    runs = [unpack(data, sc, ">III", 8 + i * 12) for i in range(rows)]
    require(runs[0][0] == 1, "First chunk is missing")
    ends = [r[0] for r in runs[1:]] + [chunks + 1]
    extents = []
    for (first, size, index), limit in zip(runs, ends, strict=True):
        require(
            first < limit <= chunks + 1 and size and index == 1, "Unexpected chunk run"
        )
        extents.extend((address, size) for address in starts[first - 1 : limit - 1])
    require(sum(size for _, size in extents) == count, "Chunk sample count differs")
    return extents


def compare_audio(state, ring, count, pcm, *, fmt=HD):
    """Compare the complete PCM payload with one bounded, unwrapped SA3 ring."""
    require(
        len(state) == 0x220 and len(ring) == 0x480000,
        "Wrong driver or ring capture size",
    )
    require(struct.unpack_from("<II", state, 0x1C) == (0, 0), "Pending local command")
    base, cursor, end = struct.unpack_from("<III", state, 0x1A0)
    require(
        (base, end) == (0x1D152000, 0x1D5D2000) and base <= cursor < end,
        "Unknown audio ES ring",
    )
    cmd, size, requested = struct.unpack_from("<IIQ", state, 0x30)
    # E1300022 bounds the HD60 conversion. E2300048 and E2300049 compare
    # both UHD predictions with actual STOP residues at whole GOPs.
    require(
        fmt in (HD, UHD, UHD24, UHD24_HIGH) and 0 < count <= 300 and count % fmt.n == 0,
        "Audio cut requires an observed progressive movie shape",
    )
    expected = ((count * 90000 * 1001) // fmt.rate) * 48000 // 90000
    require(
        (cmd, size, requested) == (0x43, 16, expected),
        "No matching exclusive STOP residue",
    )
    require(cursor - base == requested * 4, "ES position differs from STOP")
    require(
        0 < len(pcm) <= cursor - base and len(pcm) % 4 == 0, "Invalid stored PCM span"
    )
    prefix = ring[: cursor - base]
    removed = len(prefix) - len(pcm)
    require(prefix[removed:] == pcm, "Movie PCM differs from the aligned ES suffix")
    return {
        "stop": requested,
        "absent_prefix_frames": removed // 4,
        "es_pcm_sha256": sha256(prefix),
        "state_sha256": sha256(state),
        "ring_sha256": sha256(ring),
    }


def tables(data, fmt, count, reordered, *, audio_cut=None, luma_peak=None):
    root = Box(b"file", 0, 0, len(data))
    movie, mdat = child(data, root, b"moov"), child(data, root, b"mdat")
    flags, _, _, scale, length = unpack(data, child(data, movie, b"mvhd"), ">5I", 0)
    require(
        flags == 0
        and scale == {HD: 60000, UHD: 90000, UHD24: 48000, UHD24_HIGH: 48000}[fmt],
        "Unsupported movie clock",
    )
    contracts = {
        b"vide": (b"avc1", fmt.rate, 1001, 0, 1001),
        b"meta": (b"rtmd", fmt.rate, 1001, 1024, 0),
        b"soun": (b"twos", 48000, 1, 4, 0),
    }
    stored, spans, audio, video = {}, [], [], []
    for track in (box for box in boxes(data, movie) if box.kind == b"trak"):
        media = child(data, track, b"mdia")
        (kind,) = unpack(data, child(data, media, b"hdlr"), ">4s", 8)
        require(
            kind in contracts and kind not in stored, "Unexpected or duplicate track"
        )
        codec, hz, step, unit, start = contracts[kind]
        tkhd, mdhd = child(data, track, b"tkhd"), child(data, media, b"mdhd")
        require(
            unpack(data, tkhd, ">B", 0) == (0,) and unpack(data, mdhd, ">I", 0) == (0,),
            "Unsupported header version",
        )
        (duration,) = unpack(data, tkhd, ">I", 20)
        rate, media_ticks = unpack(data, mdhd, ">II", 12)
        require(
            rate == hz and duration == media_ticks * scale // hz,
            "Inconsistent track duration",
        )
        edit = child(data, child(data, track, b"edts"), b"elst")
        require(
            edit.end - edit.payload == 20
            and unpack(data, edit, ">IIIiI", 0) == (0, 1, duration, start, 0x10000),
            "Unexpected edit",
        )
        table = child(data, child(data, media, b"minf"), b"stbl")
        require(
            not any(box.kind in (b"stz2", b"co64") for box in boxes(data, table)),
            "Alternate sample table",
        )
        stsd = child(data, table, b"stsd")
        require(unpack(data, stsd, ">II", 0) == (0, 1), "Unexpected description count")
        entry = one(boxes(data, stsd, 8))
        require(
            entry.kind == codec and unpack(data, entry, ">Q", 0) == (1,),
            "Unexpected codec",
        )
        stts, stsz = child(data, table, b"stts"), child(data, table, b"stsz")
        vf, runs, samples, delta = unpack(data, stts, ">4I", 0)
        require(
            (vf, runs, delta) == (0, 1, step)
            and stts.end - stts.payload == 16
            and samples
            and samples * step == media_ticks,
            "Inconsistent stts",
        )
        require(
            unpack(data, stsz, ">III", 0) == (0, unit, samples)
            and stsz.end - stsz.payload == 12 + (0 if unit else 4 * samples),
            "Inconsistent stsz",
        )
        stored[kind] = duration
        layout = _chunks(data, table, samples)
        if kind != b"soun":
            require(samples == count, "Encoder, video and metadata counts differ")
        if kind == b"vide":
            require(
                unpack(data, tkhd, ">II", tkhd.end - tkhd.payload - 8)
                == (fmt.width << 16, fmt.height << 16),
                "Unexpected display dimensions",
            )
            widths = config(data, entry, fmt, reordered)
            composition = offsets(data, table, count, reordered)
            sync = child(data, table, b"stss")
            expected = tuple(
                range(1, count + 1, fmt.idr_period if reordered else fmt.n)
            )
            require(
                unpack(data, sync, ">II", 0) == (0, len(expected))
                and sync.end - sync.payload == 8 + 4 * len(expected)
                and unpack(data, sync, f">{len(expected)}I", 8) == expected,
                "Sync samples differ",
            )
            video = sample_extents(data, table, count)
            spans.extend(video)
        else:
            require(
                not any(t.kind == b"ctts" for t in boxes(data, table)),
                "Nonvideo composition offsets",
            )
            spans.extend((pos, size * unit) for pos, size in layout)
            if kind == b"soun":
                require(
                    unpack(data, entry, ">HHII", 16) == (2, 16, 0, 48000 << 16),
                    "Unexpected PCM",
                )
                audio = layout
    require(
        stored.keys() == contracts.keys() and length == max(stored.values()),
        "Missing track or bad mvhd",
    )
    last = mdat.payload
    for pos, size in sorted(spans):
        require(last <= pos < pos + size <= mdat.end, "Overlap or media outside mdat")
        last = pos + size
    video_hash = hashlib.sha256()
    pictures = []
    sent = peak = 0
    for i, (pos, size) in enumerate(video):
        au = data[pos : pos + size]
        budget = None
        if luma_peak is not None:
            excess = max(0, sent - i * fmt.au_bytes)
            budget = max(0, fmt.au_bytes - excess)
        kind, key = picture(au, i, fmt, widths, reordered, budget=budget)
        effective = size + (widths[2] if key else 6)
        peak = max(peak, effective)
        sent += effective
        video_hash.update(au)
        pictures.append((pos, size, i * 1001, composition[i], kind, key))
    if luma_peak is not None:
        require(
            peak == luma_peak and sent == count * fmt.au_bytes,
            "Static luma peak or accumulated byte count differs",
        )
    pcm = sum(size for _, size in audio)
    payload = b"".join(data[pos : pos + frames * 4] for pos, frames in audio)
    summary = {
        "movie_scale": scale,
        "movie_ticks": length,
        "video_ticks": stored[b"vide"],
        "sound_ticks": stored[b"soun"],
        "metadata_ticks": stored[b"meta"],
        "pcm_frames": pcm,
        "pcm_sha256": sha256(payload),
        "pcm_tick_remainder": (pcm * scale) % 48000,
        "video_sha256": video_hash.hexdigest(),
        "video_bytes": sum(size for _, size in video),
        "idr_config_bytes": widths[2],
        "slices": fmt.slices if reordered else 1,
        "coding_types": "".join(p[4] for p in pictures),
        "sync_samples": list(expected),
        "ctts_rows": count * 2 // 3 if reordered else 0,
    }
    if audio_cut is not None:
        summary["audio_cut"] = compare_audio(*audio_cut, count, payload, fmt=fmt)
    return pictures, summary


def _run(*cmd):
    result = subprocess.run(cmd, check=True, capture_output=True, timeout=90, text=True)
    require(not result.stderr, f"{cmd[0]} reported an error")
    return result.stdout


def check_host(path, fmt, pictures, ignore, *, luma=None):
    """Compare every stored packet and decoded picture in the requested edit policy."""
    opts = [
        "-v",
        "error",
        "-protocol_whitelist",
        "file",
        "-threads",
        "1",
        "-ignore_editlist",
        str(int(ignore)),
        "-i",
        str(path.resolve()),
    ]
    query = ["ffprobe", *opts, "-select_streams", "v:0", "-of", "json", "-show_entries"]
    packets = json.loads(_run(*query, "packet=pos,size,dts,pts,duration,flags"))[
        "packets"
    ]
    require(len(packets) == len(pictures), "Host packet count differs")
    display = []
    for (pos, size, ticks, offset, kind, key), packet in zip(
        pictures, packets, strict=True
    ):
        dts = ticks - (0 if ignore else 1001)
        pts = dts + offset
        require(
            (
                int(packet["pos"]),
                int(packet["size"]),
                packet["dts"],
                packet["pts"],
                packet["duration"],
            )
            == (pos, size, dts, pts, 1001),
            "Host packet position or time differs",
        )
        require(
            ("D" in packet["flags"]) == (pts < 0) and ("K" in packet["flags"]) == key,
            "Host discard or key flag differs",
        )
        if pts >= 0:
            display.append((pts, pos, kind, int(key)))
    display.sort()
    require(
        all(p[0] - display[0][0] == i * 1001 for i, p in enumerate(display)),
        "Presentation gap",
    )
    frames = json.loads(_run(*query, "frame=pkt_pos,pts,pict_type,key_frame"))["frames"]
    require(
        [(r["pts"], int(r["pkt_pos"]), r["pict_type"], r["key_frame"]) for r in frames]
        == display,
        "Decoded order differs from ctts, stss or slice types",
    )
    text = _run(
        "ffmpeg",
        "-nostdin",
        "-xerror",
        "-err_detect",
        "explode",
        *opts,
        "-map",
        "0:v:0",
        "-fps_mode",
        "passthrough",
        "-threads",
        "1",
        "-pix_fmt",
        "yuv420p",
        "-hash",
        "sha256",
        "-f",
        "framehash",
        "-",
    )
    size = fmt.width * fmt.height * 3 // 2
    if luma is None:
        expected_frame = sha256(bytes([128]) * size)
    else:
        require(len(luma) == fmt.width * fmt.height, "Wrong luma plane size")
        expected_frame = sha256(luma + bytes([128]) * (len(luma) // 2))
    require(
        [r for r in text.splitlines() if r.startswith("#tb ")]
        == [f"#tb 0: 1001/{fmt.rate}"],
        "Unexpected decoded time base",
    )
    rows = [r for r in text.splitlines() if not r.startswith("#")]
    require(
        len(rows) == len(display), "Decoded count differs from the composition timeline"
    )
    for i, row in enumerate(rows):
        # Ignoring the edit retains the +1001 presentation origin on the
        # reordered stream. It does not renumber the first output to zero.
        index = str(display[i][0] // 1001)
        require(
            [v.strip() for v in row.split(",")]
            == ["0", index, index, "1", str(size), expected_frame],
            f"Decoded model content or output timestamp differs at {i}",
        )
    return {
        "count": len(rows),
        "first_pts": display[0][0],
        "last_pts": display[-1][0],
        "types": "".join(r[2] for r in display),
        "yuv420p_sha256": expected_frame,
    }


def inspect(
    report: Path,
    clip: Path,
    report_sha: str,
    clip_sha: str,
    *,
    audio_cut=None,
    luma_cut=None,
    result_cut=None,
):
    raw, data = ensure_ready(report, clip, report_sha, clip_sha)
    fmt, count, reordered = recording(raw, static_luma=luma_cut is not None)
    if result_cut is not None:
        from tools.research import _qemu_imola_cut

        folder, cut_sha = result_cut
        channel = json.loads(raw.splitlines()[0])["ch"]
        result_cut = _qemu_imola_cut.decode(folder, cut_sha, channel, count)
    luma = peak = None
    if luma_cut is not None:
        file, file_sha = luma_cut
        luma = _pinned(Path(file), file_sha, fmt.width * fmt.height)
        require(len(luma) == fmt.width * fmt.height, "Truncated luma plane")
        peak = json.loads(raw.splitlines()[-1])["au_max"]
    if audio_cut is not None:
        state, state_sha, ring, ring_sha = audio_cut
        audio_cut = (
            _pinned(Path(state), state_sha, 0x220),
            _pinned(Path(ring), ring_sha, 0x480000),
        )
    pictures, out = tables(
        data, fmt, count, reordered, audio_cut=audio_cut, luma_peak=peak
    )
    out.update(
        report_sha256=report_sha,
        mp4_sha256=clip_sha,
        gop_fidelity=reordered,
        rate=fmt.rate,
        width=fmt.width,
        height=fmt.height,
        coded=count,
        encoder_bytes=count * fmt.au_bytes,
    )
    if luma is not None:
        out["luma_sha256"] = sha256(luma)
        out["peak_access_unit_bytes"] = peak
    if result_cut is not None:
        out["result_cut"] = result_cut
    out["edited"] = check_host(clip, fmt, pictures, False, luma=luma)
    out["unedited"] = check_host(clip, fmt, pictures, True, luma=luma)
    require(
        sha256(clip.read_bytes()) == clip_sha
        and sha256(report.read_bytes()) == report_sha,
        "Inputs changed during decoding",
    )
    return out
