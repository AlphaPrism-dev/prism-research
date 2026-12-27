"""E2300050. Python coordinates the existing MP4, SPS and independent FFmpeg checks."""
from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from struct import unpack_from
from xml.etree import ElementTree as XML

from tools.research.libmpr_record_attributes import RATES, SIZES, check
from tools.research.libmpr_stock_media_files import (
    Box,
    boxes,
    child,
    one,
    require,
    unpack,
)
from tools.research.libmpr_stock_media_timeline import sample_extents
from tools.research.qemu_opengate_runner import parse_h264_sps


@dataclass(frozen=True)
class Mode:
    quality: int
    selector: int
    definition: int
    rate: int
    nominal: int
    target: int
    clock: int
    tick: int

    @property
    def pair(self):
        return SIZES[self.definition]

    @property
    def level(self):
        return 42 if self.definition == 2 else 51

    @property
    def slices(self):
        return 4 if self.definition == 2 else 8

    @property
    def video(self):
        fps = RATES[self.rate][1]
        return (7, 16 if self.definition == 2 else 21, fps, 0, fps, 0, *self.pair, 1)


MODES = {
    "hd": Mode(14, 0x34, 2, 5, 50, 50, 60000, 2002),
    "4k24": Mode(10, 0x33, 3, 0, 60, 57, 48000, 5005),
    "4k24-100": Mode(12, 0x31, 3, 0, 100, 97, 48000, 5005),
    "4k30": Mode(12, 0x31, 3, 3, 100, 97, 90000, 4004),
}


def clip_time(clip, catalog, mode, count):
    root = XML.fromstring(clip)
    material = one(XML.fromstring(catalog).findall(".//{*}Material")).attrib
    target = one(root.findall("./{*}TargetMaterial")).attrib["umidRef"]
    check((len(target), material["umid"], material["uri"]), (64, target, "./CLIP/C0001.MP4"), "clip identity")
    duration = one(root.findall("./{*}Duration")).attrib["value"]
    check((int(duration), int(material["dur"])), (count, count), "XML frames")
    layout = one(root.findall("./{*}VideoFormat/{*}VideoLayout")).attrib
    frame = one(root.findall("./{*}VideoFormat/{*}VideoFrame")).attrib
    w, h = mode.pair
    check((int(layout["pixel"]), int(layout["numOfVerticalLine"])), (w, h), "XML dimensions")
    check((layout["aspectRatio"], material["aspectRatio"]), ("16:9", "16:9"), "XML aspect")
    codec = f"AVC_{w}_{h}_HP@L{mode.level}"
    check((frame["videoCodec"], material["videoType"]), (codec, codec), "XML AVC level")
    fps = f"{mode.video[2] / 100:.2f}p"
    check((frame["captureFps"], frame["formatFps"], material["fps"]), (fps,) * 3, "XML rate")
    updated = datetime.fromisoformat(root.attrib["lastUpdate"])
    require(updated.tzinfo is not None, "Missing clip time zone")
    return int((updated - datetime(1904, 1, 1, tzinfo=UTC)).total_seconds())


def parameter_sets(cfg, mode):
    """Match the observed one-SPS, one-PPS High profile layout, including extension bytes."""
    check(len(cfg), 84, "avcC payload")
    check(cfg[:8], bytes((1, 100, 0, mode.level, 255, 225, 0, 52)), "AVC header")
    check(cfg[60:63], b"\x01\x00\x11", "PPS count and size")
    check(cfg[80:], b"\xfd\xf8\xf8\x00", "High profile extension")
    sps, pps = cfg[8:60], cfg[63:80]
    check((sps[0] & 31, pps[0] & 31), (7, 8), "parameter types")
    info = parse_h264_sps(sps)
    w, h = mode.pair
    check((info["width"], info["height"], info["profile_idc"], info["level_idc"]),
          (w, h, 100, mode.level), "visible SPS")
    check((info["pic_width_in_mbs_minus1"] + 1, info["pic_height_in_map_units_minus1"] + 1,
           info["frame_mbs_only_flag"]), (w // 16, (h + 15) // 16, 1), "macroblock extent")
    crop = tuple(info["crop_" + edge] for edge in ("left", "right", "top", "bottom"))
    check(crop, (0, 0, 0, 4 if h == 1080 else 0), "SPS crop")
    return sps, pps


def annex_b(movie, mdat, extents, units, slices):
    """Remove all container-level geometry. Preserve coded order and each complete NAL."""
    start = b"\x00\x00\x00\x01"
    stream = bytearray(b"".join(start + value for value in units))
    previous = mdat.payload
    for pos, size in extents:
        end = pos + size
        require(previous <= pos < end <= mdat.end, "Overlapping or out-of-mdat sample")
        previous = end
        picture = []
        while pos < end:
            require(pos + 4 < end, "Truncated NAL length")
            n, = unpack_from(">I", movie, pos)
            pos += 4
            require(0 < n <= end - pos, "NAL size exceeds sample")
            kind = movie[pos] & 31
            require(movie[pos] < 128 and kind in (1, 5, 6, 12), "Unexpected in-band NAL")
            if kind in (1, 5):
                picture.append(kind)
            stream.extend(start)
            stream.extend(movie[pos:pos+n])
            pos += n
        check((len(picture), len(set(picture))), (slices, 1), "consistent VCL slices per sample")
    return stream


def frame_hashes(report, pair, count):
    w, h = pair
    lines = report.decode("ascii").splitlines()
    check(one(x for x in lines if x.startswith("#dimensions")), f"#dimensions 0: {w}x{h}", "decoded size")
    hashes = []
    for line in lines:
        if line.startswith("#"):
            continue
        stream, _dts, _pts, _duration, size, digest = (x.strip() for x in line.split(","))
        check((stream, int(size)), ("0", w*h*3//2), "decoded plane size")
        require(re.fullmatch("[0-9a-f]{64}", digest), "Invalid frame digest")
        hashes.append(bytes.fromhex(digest))
    check(len(hashes), count, "decoded picture count")
    return hashes


def decode(ffmpeg, path, stream, pair, count):
    def run(options, payload):
        cmd = [ffmpeg, "-nostdin", "-v", "error", "-xerror", "-threads", "2", *options,
               "-map", "0:v:0", "-fps_mode", "passthrough", "-pix_fmt", "yuv420p",
               "-f", "framehash", "-hash", "sha256", "pipe:1"]
        proc = subprocess.run(cmd, input=payload, capture_output=True, timeout=120, check=True)
        check(proc.stderr, b"", "decoder diagnostics")
        return frame_hashes(proc.stdout, pair, count)

    native = run(["-f", "h264", "-i", "pipe:0"], stream)
    container = run(["-ignore_editlist", "1", "-i", str(path.resolve())], None)
    check(native == container, True, "elementary and container frame hashes")
    return sha256(b"".join(native)).hexdigest()


def inspect(path: Path, movie, clip, mode, count, stamp, ffmpeg, observed=None):
    """Check all three tracks and compare two decodes with no host frame generation."""
    root = Box(b"file", 0, 0, len(movie))
    moov = child(movie, root, b"moov")
    mdat = child(movie, root, b"mdat")
    check(mdat.payload, 192, "media payload start")
    meta = child(movie, child(movie, root, b"meta"), b"xml ", 4)
    check(movie[meta.payload:meta.end], bytes(4) + clip + bytes(1), "embedded XML")
    scale = RATES[mode.rate][0] * 1000
    duration, remainder = divmod(mode.clock * count * 1001, scale)
    check(remainder, 0, "integral movie duration")
    check(unpack(movie, child(movie, moov, b"mvhd"), ">4I", 4),
          (stamp, stamp, mode.clock, duration), "movie clock")
    tracks = [z for z in boxes(movie, moov) if z.kind == b"trak"]
    headers = []
    descriptions = []
    for index, (track, handler) in enumerate(zip(tracks, (b"vide", b"soun", b"meta"), strict=True), 1):
        header = child(movie, track, b"tkhd")
        headers.append(movie[header.start:header.end])
        check(unpack(movie, header, ">3I4xI", 4), (stamp, stamp, index, duration), "track time")
        display = tuple(x << 16 for x in mode.pair) if index == 1 else (0, 0)
        check(unpack(movie, header, ">II", 76), display, "16.16 display")
        media = child(movie, track, b"mdia")
        check(unpack(movie, child(movie, media, b"hdlr"), ">4s", 8), (handler,), "handler")
        timebase, ticks = unpack(movie, child(movie, media, b"mdhd"), ">II", 12)
        check(timebase, 48000 if handler == b"soun" else scale, "track time scale")
        check(ticks * scale, timebase * count * 1001, "track duration")
        current = child(movie, child(movie, media, b"minf"), b"stbl")
        entry = child(movie, current, b"stsd")
        check(unpack(movie, entry, ">I", 4), (1,), "one description")
        descriptions.append(movie[entry.start:entry.end])
        if handler == b"soun":
            audio = child(movie, entry, b"twos", 8)
            check(unpack(movie, audio, ">HH4xI", 16), (2, 16, 48000 << 16), "LPCM rate and layout")
        elif handler == b"meta":
            child(movie, entry, b"rtmd", 8)
        else:
            table, desc = current, entry
    check(unpack(movie, child(movie, table, b"stts"), ">III", 4), (1, count, 1001), "sample timing")
    avc = child(movie, desc, b"avc1", 8)
    check(unpack(movie, avc, ">HH", 24), mode.pair, "visual entry")
    config = child(movie, avc, b"avcC", 78)
    sets = parameter_sets(movie[config.payload:config.end], mode)
    if observed is not None:
        check(sets[0], observed[0], "recorded SPS")
        check(sets[1], observed[1], "recorded PPS")
    stream = annex_b(movie, mdat, sample_extents(movie, table, count), sets, mode.slices)
    decoded = decode(ffmpeg, path, stream, mode.pair, count)
    return tuple(headers), tuple(descriptions), decoded
