"""Read the QMP ES window and join original ARM reports to the existing MP4 sample reader."""

from __future__ import annotations

import hashlib
import struct

from tools.research.avcam_imola_picture import CAPACITY, ES, check, sha, word
from tools.research.libmpr_stock_media_files import Box, boxes, child, unpack
from tools.research.libmpr_stock_media_timeline import sample_extents


def configuration(data):
    """Build the two length-prefixed non-VCL units from the file's single SPS/PPS pair."""
    check(len(data) >= 12 and data[0] == 1 and data[4:6] == b"\xff\xe1", "Unexpected avcC header")
    size = int.from_bytes(data[6:8], "big")
    next_at = 8 + size
    check(0 < size and next_at + 3 <= len(data) and data[next_at] == 1, "Expected one SPS and PPS")
    length = int.from_bytes(data[next_at + 1 : next_at + 3], "big")
    check(length > 0 and next_at + 3 + length <= len(data), "PPS size")
    sps, pps = data[8:next_at], data[next_at + 3 : next_at + 3 + length]
    check(sps[0] & 31 == 7 and pps[0] & 31 == 8 and sps[1:4] == data[1:4], "SPS/PPS type or profile")
    return struct.pack(">I", size) + sps + struct.pack(">I", length) + pps


def video(data, count):
    root = Box(b"file", 0, 0, len(data))
    movie, body = child(data, root, b"moov"), child(data, root, b"mdat")
    media = [child(data, t, b"mdia") for t in boxes(data, movie) if t.kind == b"trak"]
    (video_track,) = [m for m in media if unpack(data, child(data, m, b"hdlr"), ">4s", 8) == (b"vide",)]
    table = child(data, child(data, video_track, b"minf"), b"stbl")
    entry = child(data, child(data, table, b"stsd"), b"avc1", skip=8)
    config = child(data, entry, b"avcC", skip=78)
    samples = sample_extents(data, table, count)
    previous = body.payload
    for start, length in samples:
        check(previous <= start < start + length <= body.end, "Out-of-order or out-of-range video sample")
        previous = start + length
    return samples, configuration(data[config.payload : config.end])


def spans(data, ring, reports, samples, config, period, total):
    """Keep the two physical spans, alignment gaps and file offsets independent."""
    digest = hashlib.sha256()
    previous = 0
    payload = prefix = pairs = 0
    for i, (report, (offset, length)) in enumerate(zip(reports, samples, strict=True)):
        check(len(report) == 140 and struct.unpack_from("<H", report, 6)[0] == i, "Report ordinal")
        a, n = struct.unpack_from("<II", report, 12)
        b, m = struct.unpack_from("<II", report, 76)
        a -= ES
        b -= ES
        check(
            a == previous
            and b == (a + n + 63) & ~63
            and 0 <= a < a + n <= b < b + m <= len(ring) <= CAPACITY,
            f"ES spans at picture {i}",
        )
        first = ring[a : a + n]
        if i % (2 * period) == 0:
            check(first == config, f"avcC parameter sets at picture {i}")
            pairs += 1
        else:
            check(
                n == 6 and first[:5] == b"\x00\x00\x00\x02\x09" and first[5] in (16, 48, 80),
                f"Access unit delimiter at picture {i}",
            )
        check(
            m == length
            and 0 <= offset < offset + m <= len(data)
            and ring[b : b + m] == data[offset : offset + m],
            f"ES and MP4 bytes differ at picture {i}",
        )
        digest.update(ring[b : b + m])
        payload += m
        prefix += n
        previous = (b + m + 63) & ~63
    check(payload > 0 and payload + prefix == total, "Byte total differs from encoder report")
    return {
        "sample_bytes": payload,
        "sample_sha256": digest.hexdigest(),
        "outside_samples": prefix,
        "sps_pps_pairs": pairs,
        "delimiters": len(samples) - pairs,
        "es_sha256": sha(ring),
        "mp4_sha256": sha(data),
    }


def luma(width, height):
    """Independent byte prediction for QEMU's bars input, including both lower bands."""
    upper = bytes((235, 210, 170, 145, 106, 81, 41, 16)[8 * x // width] for x in range(width))
    ramp = bytes(255 * x // (width - 1) for x in range(width))
    grid = bytes(16 if (16 * x // width) & 1 else 235 for x in range(width))
    return (
        upper * (3 * height // 4)
        + ramp * (7 * height // 8 - 3 * height // 4)
        + grid * (height - 7 * height // 8)
    )


def before_and_after(window, hits, width, height):
    """Compare every byte of the observed fixed QEMU extents. Never follow a guest address."""
    hd = width == 1920
    count, size = (10 if hd else 6), width * height
    bases = [0x27000000 + i * size for i in range(count)]
    writes = [h for h in hits["mbl"] if h.reg(3) == 0xF3850400]
    left = [h.reg(0) for h in writes]
    right = [h.reg(0) for h in hits["mbl"] if h.reg(3) == 0xF3950400]
    check(len(hits["mbl"]) == len(left) + len(right) and len(left) >= count, "MBL banks")
    check(all(a in bases for a in left), "MBL left extent")
    # Preview can keep producing after the last encoder result. Check that
    # separate interval as well and preserve any discontinuities explicitly.
    closed = hits["release"][-1].line
    changes = []
    for i, hit in enumerate(writes):
        expected = 0 if i == 0 else (bases.index(left[i - 1]) + 1) % count
        if hit.reg(0) != bases[expected]:
            check(hit.line > closed, "MBL left cycle during recording")
            changes.append([hit.line, expected, bases.index(hit.reg(0))])
    check(right == ([] if hd else [x + 1920 for x in left]), "MBL right split")
    if not hd:
        check(
            all(h.reg(3) == (0xF3950400 if i % 2 else 0xF3850400) for i, h in enumerate(hits["mbl"])),
            "Unexpected order of the two MBL writes",
        )
    pictures = [word(h.data, 12) for h in hits["param"]]
    check(pictures[0] in bases, "Unknown first picture base")
    start = bases.index(pictures[0])
    check(pictures == [bases[(start + i) % count] for i in range(len(pictures))], "Picture address cycle")
    # Existing HLE uses each local width as its pitch. The second program overlaps the first.
    local = luma(1920 if hd else 1984, height)
    written = local if hd else local[:1920] + local
    expected = written.ljust(size, b"\0")
    for base in bases:
        check(window("c1before", base, size) == bytes(size), "Nonempty initial image extent")
        check(window("c1record", base, size) == expected, "Unexpected CCNR recording bytes")
    return {
        "left": len(left),
        "right": len(right),
        "planes": count,
        "first_index": start,
        "last_return_line": closed,
        "post_close_changes": changes,
        "bytes_per_plane": size,
        "unwritten_tail": size - len(written),
        "plane_sha256": sha(expected),
    }
