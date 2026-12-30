"""Compare retained MP4 sample tables with the host demuxer's packet timeline.

The three-track check extends the existing Python CLI and drives FFprobe and FFmpeg.
"""

import argparse
import json
from pathlib import Path
import shutil
import struct
import subprocess

from project_paths import PROJECT_ROOT
from tools.research.libmpr_stock_media_files import Box, boxes, child, one, require, sha256, unpack


LEDGER = PROJECT_ROOT / "docs/libmpr-map/stock-media-timeline-audit.json"
# E2300044, cxd90045_audio.c. The ordered stereo sample alphabet and one complete
# oscillator period are model fingerprints, independent of any captured clip.
SAMPLE_PAIRS = {
    "b491825dfd84d73ff08f8d20b94df480d77df9ec39f5072e471e30ed46560d4d": "big",
    "17e55bd6c7c7c9efd4fbb8076b9af13ec16127e8d02d75e7362dc3144cec797d": "little",
}
PERIOD_HASH = "fae437b43cd3a6c6b36d598f0b0c3ea44324a720246d7583cba44852d8397a6a"


def probe(path: Path, fields: str, *options: str) -> dict:
    return json.loads(subprocess.check_output([
        "ffprobe", "-v", "error", "-protocol_whitelist", "file", "-select_streams", "v:0", *options,
        "-show_entries", fields, "-of", "json", str(path.resolve()),
    ], timeout=60))


def chunk_layout(data: bytes, table: Box, count: int) -> list[tuple[int, int]]:
    """Return each original chunk offset and sample count in decode order."""
    chunks = child(data, table, b"stsc")
    row_count, = unpack(data, chunks, ">I", 4)
    require(unpack(data, chunks, ">I", 0) == (0,) and 0 < row_count <= min(count, 3600)
            and chunks.end - chunks.payload == 8 + row_count * 12,
            "Invalid stsc length")
    runs = [unpack(data, chunks, ">III", 8 + row * 12) for row in range(row_count)]
    chunk_offsets = child(data, table, b"stco")
    offset_count, = unpack(data, chunk_offsets, ">I", 4)
    require(unpack(data, chunk_offsets, ">I", 0) == (0,) and row_count <= offset_count <= min(count, 3600)
            and chunk_offsets.end - chunk_offsets.payload == 8 + offset_count * 4,
            "Invalid stco length")
    offsets = unpack(data, chunk_offsets, f">{offset_count}I", 8)
    require(runs[0][0] == 1 and runs[-1][0] <= offset_count, "Invalid chunk map")
    next_starts = [first for first, _, _ in runs[1:]] + [offset_count + 1]
    layout = []
    for (first, per_chunk, description), stop in zip(runs, next_starts, strict=True):
        require(first < stop and per_chunk > 0 and description == 1, "Invalid chunk run")
        layout.extend((offset, per_chunk) for offset in offsets[first - 1:stop - 1])
    require(sum(n for _, n in layout) == count, "Chunk map differs from the declared sample count")
    return layout


def sample_extents(data: bytes, table: Box, count: int) -> list[tuple[int, int]]:
    sizes = child(data, table, b"stsz")
    require(unpack(data, sizes, ">II", 4) == (0, count), "Unexpected video sample-size layout")
    byte_counts = unpack(data, sizes, f">{count}I", 12)
    require(all(byte_counts), "Empty video sample")
    samples = []
    for offset, per_chunk in chunk_layout(data, table, count):
        first = len(samples)
        for size in byte_counts[first:first + per_chunk]:
            samples.append((offset, size))
            offset += size
    return samples


def stock_timeline(path: Path, *, extended=False) -> dict:
    data = path.read_bytes()
    container = Box(b"file", 0, 0, len(data))
    mdat = child(data, container, b"mdat")
    movie = child(data, container, b"moov")
    track, media = one(
        (track, media) for track in boxes(data, movie) if track.kind == b"trak"
        if unpack(data, child(data, media := child(data, track, b"mdia"), b"hdlr"), ">4s", 8) == (b"vide",)
    )
    media_time = child(data, media, b"mdhd")
    require(unpack(data, media_time, ">I", 0) == (0,), "Expected version-zero mdhd")
    timescale, media_duration = unpack(data, media_time, ">II", 12)
    movie_header = child(data, movie, b"mvhd")
    require(unpack(data, movie_header, ">I", 0) == (0,), "Expected version-zero mvhd")
    movie_timescale, = unpack(data, movie_header, ">I", 12)
    edit = child(data, child(data, track, b"edts"), b"elst")
    version_flags, edit_count, segment, start, rate = unpack(data, edit, ">IIIiI", 0)
    require((version_flags, edit_count, rate) == (0, 1, 0x10000), "Unexpected edit shape")

    table = child(data, child(data, media, b"minf"), b"stbl")
    require(all(box.kind != b"ctts" for box in boxes(data, table)), "Unexpected composition offsets")
    timing = child(data, table, b"stts")
    timing_rows, count, delta = unpack(data, timing, ">III", 4)
    require((timescale, movie_timescale, timing_rows, delta, start) == (60000, 60000, 1, 1001, 1001),
            "Unexpected stock clock or edit")
    counts = range(30, 3601, 30) if extended else (30, 60, 90)
    require(count in counts and segment == media_duration == count * delta, "Unexpected video duration")
    extents = sample_extents(data, table, count)
    require(all(mdat.payload <= offset and offset + size <= mdat.end for offset, size in extents),
            "Video samples extend outside mdat")

    packets = probe(path, "packet=pos,size,pts,dts,duration,flags", "-show_packets")["packets"]
    require(len(packets) == count, "Host packet count differs")
    for index, ((offset, size), packet) in enumerate(zip(extents, packets, strict=True)):
        pts = index * delta - start
        require((int(packet["pos"]), int(packet["size"]), packet["pts"], packet["dts"], packet["duration"])
                == (offset, size, pts, pts, delta), "Host packet position, size or timestamp differs")
    sync = child(data, table, b"stss")
    sync_count, = unpack(data, sync, ">I", 4)
    require(unpack(data, sync, ">I", 0) == (0,) and 0 < sync_count <= count
            and sync.end - sync.payload == 8 + sync_count * 4, "Invalid sync sample table")
    require(unpack(data, sync, f">{sync_count}I", 8)
            == tuple(index for index, packet in enumerate(packets, 1) if "K" in packet["flags"]),
            "Host sync-sample selection differs")
    require("D" in packets[0]["flags"] and all("D" not in packet["flags"] for packet in packets[1:]),
            "Host discard flags differ from the expected edit")
    info = one(probe(path, "stream=codec_name,width,height,r_frame_rate,nb_frames")["streams"])
    require(info == {"codec_name": "h264", "width": 1920, "height": 1080,
                     "r_frame_rate": "60000/1001", "nb_frames": str(count)}, "Host stream metadata differs")
    payload = b"".join(data[offset:offset + size] for offset, size in extents)
    return {"sha256": sha256(data), "video_payload_sha256": sha256(payload),
            "video_sample_count": count, "first_video_payload_offset": extents[0][0], "video_payload_bytes": len(payload),
            "edit_list_offset": edit.start, "first_packet_pts": packets[0]["pts"], "host_discard_packets": 1,
            "sync_sample_count": sync_count}


def legacy_seed(root: Path) -> dict:
    source = root / "legacy-ifo-file"
    fixture = source / "legacy-generated.mp4"
    data = fixture.read_bytes()
    digest = sha256(data)
    require(digest == "01c17b7bd417bf4cecba3a8b70085f992a0cd3b950daadd278eae9b88a8ef211",
            "Unexpected legacy fixture identity")
    copies = {}
    for lane in ("stock-legacy-control", "stock-legacy-trace"):
        artifact = source / lane / "export/MP_ROOT/100ANV01/MAH00001.MP4"
        require(artifact.read_bytes() == data, "Legacy seed and exported MP4 differ")
        receipt = (source / lane / "receipt.json").read_bytes()
        require(json.loads(receipt)["fixture_sha256"] == digest, "Legacy fixture digest differs in receipt")
        copies[lane] = sha256(receipt)
    info = one(probe(fixture, "stream=codec_name,width,height,sample_aspect_ratio,display_aspect_ratio,"
                             "nb_frames,r_frame_rate")["streams"])
    require(info == {"codec_name": "h264", "width": 1440, "height": 1080, "sample_aspect_ratio": "1:1",
                     "display_aspect_ratio": "4:3", "r_frame_rate": "30000/1001", "nb_frames": "60"},
            "Unexpected host-seeded media metadata")
    return {"fixture_sha256": digest, "byte_count": len(data), "equal_export_copies": copies, "video": info}


def pcm_diagnostics(pcm: bytes) -> dict:
    """Distinguish the two modeled byte orders, clock continuity and a silent final AU."""
    cycle = 8192 * 4
    zeros = 1440 if pcm.endswith(bytes(1440 * 4)) else 0
    active = pcm[:len(pcm) - zeros * 4]
    require(len(active) >= cycle and len(active) % 4 == 0, "Incomplete PCM period")
    alphabet = {pair for pair, in struct.iter_unpack("4s", active[:cycle])}
    order = SAMPLE_PAIRS.get(sha256(b"".join(sorted(alphabet))))
    require(order is not None, "Unrecognized oscillator sample pairs")
    periodic = active[cycle:] == active[:-cycle]
    phase = None
    if periodic:
        prefix = bytearray(active[:cycle])
        if order == "little":
            prefix[::2], prefix[1::2] = prefix[1::2], prefix[::2]
        # Find the single phase whose first frame is the model's (0, 8192)
        # and whose entire period matches, including the stereo phase offset.
        phase = one((-i // 4) % 8192 for i in range(0, cycle, 4)
                    if prefix[i:i + 4] == b"\x00\x00\x20\x00"
                    and sha256(prefix[i:] + prefix[:i]) == PERIOD_HASH)
    else:
        require(all(pair in alphabet for pair, in struct.iter_unpack("4s", active[cycle:])),
                "Unexpected stereo sample outside the first period")
    return dict(pcm_payload_sha256=sha256(pcm), pcm_byte_order=order, zero_tail_frames=zeros,
                oscillator_periodic=periodic, initial_phase_frames=phase)


def track_clocks(data: bytes, *, inspect_pcm=False) -> dict:
    """Check all three XAVC S tracks independently of FFmpeg's presentation policy."""
    root = Box(b"file", 0, 0, len(data))
    movie, mdat = child(data, root, b"moov"), child(data, root, b"mdat")
    version, _, _, scale, length = unpack(data, child(data, movie, b"mvhd"), ">5I", 0)
    require((version, scale) == (0, 60000), "Unexpected movie clock")
    contracts = {b"vide": (b"avc1", 60000, 1001, 0, 1001),
                 b"soun": (b"twos", 48000, 1, 4, 0),
                 b"meta": (b"rtmd", 60000, 1001, 1024, 0)}
    durations, chunks, spans, audio = {}, {}, [], []
    for track in (box for box in boxes(data, movie) if box.kind == b"trak"):
        media = child(data, track, b"mdia")
        handler = child(data, media, b"hdlr")
        require(unpack(data, handler, ">II", 0) == (0, 0), "Unsupported handler")
        kind, = unpack(data, handler, ">4s", 8)
        require(kind in contracts and kind not in durations, "Unexpected or duplicate track")
        codec, hz, step, unit, start = contracts[kind]
        header = child(data, track, b"tkhd")
        require(unpack(data, header, ">B", 0) == (0,), "Unsupported tkhd version")
        duration, = unpack(data, header, ">I", 20)
        mdhd = child(data, media, b"mdhd")
        require(unpack(data, mdhd, ">I", 0) == (0,), "Unsupported mdhd version")
        rate, ticks = unpack(data, mdhd, ">II", 12)
        require(rate == hz and duration * hz == ticks * scale, "Track and media durations differ")
        edit = child(data, child(data, track, b"edts"), b"elst")
        require(edit.end - edit.payload == 20 and unpack(data, edit, ">IIIiI", 0)
                == (0, 1, duration, start, 0x10000), "Unexpected media edit")
        table = child(data, child(data, media, b"minf"), b"stbl")
        require(not any(box.kind in (b"ctts", b"co64", b"stz2") for box in boxes(data, table)),
                "Unexpected composition offsets or alternate sample table")
        stsd = child(data, table, b"stsd")
        require(unpack(data, stsd, ">II", 0) == (0, 1), "Unexpected sample description count")
        entry = one(boxes(data, stsd, 8))
        require(entry.kind == codec and unpack(data, entry, ">Q", 0) == (1,), "Unexpected sample description")
        if kind == b"soun":
            require(unpack(data, entry, ">HHII", 16) == (2, 16, 0, 48000 << 16), "Unexpected PCM format")
        timing = child(data, table, b"stts")
        flags, rows, count, delta = unpack(data, timing, ">4I", 0)
        limit = 120 * hz if kind == b"soun" else 3600
        require(timing.end - timing.payload == 16 and (flags, rows, delta) == (0, 1, step)
                and 0 < count <= limit and ticks == count * step, "Unexpected sample timing")
        stsz = child(data, table, b"stsz")
        require(unpack(data, stsz, ">III", 0) == (0, unit, count)
                and stsz.end - stsz.payload == 12 + (0 if unit else 4 * count), "Unexpected sample sizes")
        layout = chunk_layout(data, table, count)
        chunks[kind] = [n for _, n in layout]
        durations[kind] = duration
        spans.extend([(offset, n * unit) for offset, n in layout] if unit else sample_extents(data, table, count))
        if kind == b"soun":
            audio = layout
    require(durations.keys() == contracts.keys() and length == max(durations.values()),
            "Missing track or bad movie length")
    end = mdat.payload
    for offset, size in sorted(spans):
        require(end <= offset < offset + size <= mdat.end, "Overlap or media outside mdat")
        end = offset + size
    picture = durations[b"vide"]
    require(chunks[b"vide"] == chunks[b"meta"] and durations[b"meta"] == picture,
            "Metadata and video chunk timing differ")
    diagnostics = pcm_diagnostics(b"".join(data[p:p + n * 4] for p, n in audio)) if inspect_pcm else {}
    return dict(movie_ticks=length, video_ticks=picture, sound_ticks=durations[b"soun"],
                excess_ticks=durations[b"soun"] - picture, video_chunks=chunks[b"vide"],
                pcm_chunks=chunks[b"soun"], metadata_chunks=chunks[b"meta"], **diagnostics)


def decoded_frames(text: str, expected: int) -> None:
    """Require one contiguous SHA-256 record per neutral 1920 × 1080 YUV420P picture."""
    require([line for line in text.splitlines() if line.startswith("#tb ")] == ["#tb 0: 1001/60000"],
            "Unexpected presentation time base")
    neutral = sha256(bytes([128]) * 3110400)
    rows = [line for line in text.splitlines() if not line.startswith("#")]
    require(len(rows) == expected, "Unexpected decoded frame count")
    for i, line in enumerate(rows):
        fields = [field.strip() for field in line.split(",")]
        require(fields == ["0", str(i), str(i), "1", "3110400", neutral],
                f"Unexpected presentation timestamp or decoded content at picture {i}")


def ensure_ready(path: Path, expected_digest: str) -> bytes:
    if path.is_symlink() or not path.is_file():
        raise FileNotFoundError(f"Missing regular MP4 file {path}. Export C0001.MP4 as described in E2300044.")
    require(0 < path.stat().st_size <= 32 << 20, "Expected a short QEMU XAVC S clip up to 32 MiB")
    data = path.read_bytes()
    require(sha256(data) == expected_digest, "MP4 SHA-256 differs")
    for tool in ("ffmpeg", "ffprobe"):
        if not shutil.which(tool):
            raise FileNotFoundError(f"Missing {tool} on PATH. Install FFmpeg with both command-line programs.")
    return data


def track_report(path: Path, expected_digest: str) -> dict:
    """Extend the E9890 Python CLI with paired FFmpeg decode controls."""
    data = ensure_ready(path, expected_digest)
    clocks = track_clocks(data, inspect_pcm=True)
    timeline = stock_timeline(path, extended=True)
    count = timeline["video_sample_count"]
    require(timeline["sha256"] == expected_digest and count == sum(clocks["video_chunks"]), "Video input changed")
    for ignore in (False, True):
        output = subprocess.run([
            "ffmpeg", "-v", "error", "-nostdin", "-xerror", "-err_detect", "explode",
            "-protocol_whitelist", "file", "-threads", "1", "-ignore_editlist", str(int(ignore)),
            "-i", str(path.resolve()), "-map", "0:v:0", "-fps_mode", "passthrough", "-threads", "1",
            "-pix_fmt", "yuv420p", "-hash", "sha256", "-f", "framehash", "-",
        ], check=True, capture_output=True, timeout=120, text=True)
        require(not output.stderr, "Decoder reported an error")
        decoded_frames(output.stdout, count if ignore else count - 1)
    require(sha256(path.read_bytes()) == expected_digest, "Clip changed during decoding")
    return dict(**timeline, **clocks, displayed=count - 1, unedited=count,
                yuv420p_sha256=sha256(bytes([128]) * 3110400))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, help="Retained libmpr-goal80 artifacts, or a single clip for --tracks")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--check", action="store_true", help="Verify only the published set of retained files")
    group.add_argument("--tracks", metavar="SHA256", help="Verify three tracks and decode a pinned E2300044 MP4 twice")
    args = parser.parse_args()
    root = args.root
    if args.tracks is not None:
        try:
            print(json.dumps(track_report(root, args.tracks), sort_keys=True, indent=2))
        except (ValueError, KeyError, OSError, struct.error, subprocess.SubprocessError) as error:
            parser.error(str(error))
        return
    expected = json.loads(LEDGER.read_bytes()) if args.check else None
    files = [root / path for path in expected["stock_xavc_s"]] if args.check else sorted(
        root.glob("*/*/export*/PRIVATE/M4ROOT/CLIP/C0001.MP4")
    )
    require(files, "No retained stock media sets found")
    result = {"legacy_host_seed": legacy_seed(root),
              "stock_xavc_s": {str(path.relative_to(root)): stock_timeline(path) for path in files}}
    if args.check:
        require(result == expected, "The published timeline audit differs")
        print(f"E9890: {len(files)} stock MP4 timelines and two identical legacy exports")
    else:
        print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
