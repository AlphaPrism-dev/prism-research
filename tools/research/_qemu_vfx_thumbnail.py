"""E6400005. Optional QMP and Pillow checks for qemu_gop_capture.

The Python menu collector owns the paused session and the closed-card export.
Only fixed, bounded virtual addresses are used for these additional reads.
"""

import struct
from io import BytesIO

from tools.research.libmpr_stock_media_files import require, sha256

DESCRIPTOR = "8b6c839736e040159ea1b1cd3f915cfb32e7f4161e70cd9c70666d6779d0b5b3"
WINDOWS = {
    "descriptor": (0x15EF8000, 384),
    "report": (0x15EF8500, 12),
    "small": (0x11E53C00, 320 * 120),
    "scan": (0x1BCBF200, 0x2800),
    "source": (0x1E800000, 3840 * 720),
}
RESOURCE = (0x041E395C, 0x12C)


def verify_policy(cmd, policy):
    """Check both engines. Identical menu choices can use different engines."""
    require(policy in ("point", "box8"), "Unknown reduction policy")
    owner = "/machine/unattached"
    seen = []
    for dev in cmd("qom-list", path=owner):
        if dev["type"] != "child<cxd90045-aif>":
            continue
        path = f"{owner}/{dev['name']}"
        base = cmd("qom-get", path=path, property="mmio-base")
        if base in (0xF30A1000, 0xF30B1000):
            require(
                cmd("qom-get", path=path, property="vfx-box8") is (policy == "box8"),
                "Wrong VFX policy",
            )
            seen.append(base)
    require(sorted(seen) == [0xF30A1000, 0xF30B1000], "Expected VFX0 and VFX1")


def sample(cmd, out, stage):
    require(stage in ("before", "record", "end"), "Unknown thumbnail stage")
    windows = {"resource": RESOURCE}
    if stage == "record":
        windows.update(WINDOWS)
    pins = {}
    cmd("stop")
    try:
        require(cmd("query-status")["running"] is False, "Unstable thumbnail cut")
        for name, (pa, size) in windows.items():
            path = out / f"thumb-{stage}-{name}.bin"
            require(
                not path.exists() and not path.is_symlink(), "Duplicate thumbnail cut"
            )
            cmd("pmemsave", val=pa, size=size, filename=str(path))
            require(path.stat().st_size == size, "Incomplete thumbnail cut")
            pins[name] = sha256(path.read_bytes())
            if name == "descriptor":
                require(
                    pins[name] == DESCRIPTOR,
                    "Missing 160x120 encode descriptor at record",
                )
        require(
            cmd("query-status")["running"] is False, "Thumbnail cut crossed a resume"
        )
    finally:
        cmd("cont")
    return pins


def pixels(source, small):
    """Predict point and area results from active bytes only, including chroma siting."""
    require(len(source) == 3840 * 720 and len(small) == 320 * 120, "Wrong plane size")
    band = b"\x80\x10" * (15 * 160)
    require(small[:4800] == small[-4800:] == band, "Unexpected letterbox")
    active = small[4800:-4800]
    point, area = bytearray(), bytearray()
    for y in range(0, 720, 8):
        for x in range(0, 2560, 32):
            pos = y * 3840 + x
            point.extend(source[pos : pos + 4])
            # Cb, Y0, Cr, Y1. Y0 and Y1 cover adjacent groups of eight pixels.
            for lane, stride in ((0, 4), (1, 2), (2, 4), (17, 2)):
                start = pos + lane
                total = sum(
                    sum(source[i : i + 8 * stride : stride])
                    for i in range(start, start + 8 * 3840, 3840)
                )
                area.append((total + 32) // 64)
    return {
        name: sum(a != b for a, b in zip(active, data, strict=True))
        for name, data in (("point", point), ("box8", area))
    }


def check_jpeg(jpeg, descriptor, scan, used):
    """The little-endian Exif IFD1 length includes padding after the small EOI."""
    from PIL import ExifTags, Image

    require(81 < used <= len(scan) == 0x2800, "Invalid reported JPEG size")
    require(
        jpeg.startswith(b"\xff\xd8\xff\xe1")
        and jpeg[6:16] == b"Exif\0\0II*\0"
        and jpeg.endswith(b"\xff\xd9"),
        "Unexpected outer JPEG",
    )
    with Image.open(BytesIO(jpeg), formats=("JPEG",)) as outer:
        require(outer.size == (1280, 720), "Wrong outer geometry")
        outer.load()
        tags = outer.getexif().get_ifd(ExifTags.IFD.IFD1)
    offset, size = tags.get(0x201), tags.get(0x202)
    require(
        tags.get(0x103) == 6
        and isinstance(offset, int)
        and isinstance(size, int)
        and offset >= 8
        and size >= used + 508
        and 12 + offset + size <= 4 + int.from_bytes(jpeg[4:6], "big") <= len(jpeg),
        "Invalid embedded JPEG extent",
    )
    tiny = jpeg[12 + offset : 12 + offset + 508 + used]
    require(
        tiny.startswith(b"\xff\xd8\xff\xdb\0\x84\0")
        and tiny[71] == 1
        and tiny[575:579] == b"\xff\xda\0\x0c",
        "Unexpected embedded header",
    )
    # Each descriptor word holds four zigzag entries in reverse byte order.
    tables = b"".join(descriptor[i : i + 4][::-1] for i in range(0x80, 0x100, 4))
    require(tiny[7:71] + tiny[72:136] == tables, "Quantization tables differ")
    require(
        tiny[508:] == scan[:used] and tiny.find(b"\xff\xd9", 589) == len(tiny) - 2,
        "Embedded JPEG differs from the guest scan",
    )
    with Image.open(BytesIO(tiny), formats=("JPEG",)) as inner:
        require(inner.size == (160, 120), "Wrong embedded geometry")
        inner.load()
    return {
        "embedded_sha256": sha256(tiny),
        "ecs_bytes": used - 81,
        "ecs_sha256": sha256(tiny[589:]),
        "ifd1_bytes": size,
    }


def resources(out, observation):
    states = []
    for stage in ("before", "record", "end"):
        path = out / f"thumb-{stage}-resource.bin"
        require(
            not path.is_symlink()
            and path.is_file()
            and path.stat().st_size == RESOURCE[1],
            "Incomplete resource pair",
        )
        buf = path.read_bytes()
        require(sha256(buf) == observation[stage]["resource"], "Changed resource pair")
        states.append(
            [list(struct.unpack_from("<III", buf, offset)) for offset in (0, 0x120)]
        )
    return states


def reacquired(mode, states):
    """24p can acquire and release the same resource several times in one clip."""
    before, record, end = states
    stopped = [0xFFFFFF, 0x39, 0xAF]
    drive = {"hd": 0x17, "4k30": 0, "4k24": 4, "4k24-100": 4}[mode]
    active, returned = record[1][0], end[0][0]
    return (
        before == [[2, 0x37, 0x1E], stopped]
        and record == [[0xFFFFFF, 0x37, 0xAF], [active, 0x39, drive]]
        and end == [[returned, 0x37, 0x1E], stopped]
        and 2 < active < returned < 0xFFFFFF
        and (mode.startswith("4k24") or (active, returned) == (3, 4))
    )


def report(out, observation, thumbnail):
    def read(stage, name, size):
        path = out / f"thumb-{stage}-{name}.bin"
        require(
            path.is_file() and not path.is_symlink() and path.stat().st_size == size,
            f"Expected {path} from E6400005",
        )
        data = path.read_bytes()
        require(sha256(data) == observation[stage][name], "Changed QMP cut")
        return data

    data = {k: read("record", k, n) for k, (_, n) in WINDOWS.items()}
    require(sha256(data["descriptor"]) == DESCRIPTOR, "Wrong descriptor")
    differences = pixels(data["source"], data["small"])
    require(differences[observation["policy"]] == 0, "Active pixels differ")
    status = struct.unpack("<III", data["report"])
    result = {
        "resources": resources(out, observation),
        "differences": differences,
        "sa_report": list(status),
        "embedded": None,
    }
    if thumbnail is not None:
        f = out / "C0001T01.JPG"
        require(
            f.is_file()
            and not f.is_symlink()
            and f.stat().st_size == thumbnail["size"]
            and 0 < thumbnail["size"] <= 4 << 20,
            "Wrong thumbnail file",
        )
        jpeg = f.read_bytes()
        require(
            sha256(jpeg) == thumbnail["sha256"] and status[:2] == (0, 1),
            "Unexpected JPEG or status",
        )
        result["embedded"] = check_jpeg(
            jpeg, data["descriptor"], data["scan"], status[2]
        )
    return result
