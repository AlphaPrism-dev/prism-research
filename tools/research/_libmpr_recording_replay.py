"""E2300050. Python reuses the linked Unicorn recorder and original libc allocation harness."""
from __future__ import annotations

from struct import pack, pack_into, unpack_from

from tools.research import libmpr_object_replay as ob
from tools.research import libmpr_record_attributes as ra
from tools.research import libmpr_recorder_avc_stbl as mux
from tools.research.libmpr_record_attributes import check


def variations(attr):
    """Change one field in the captured record. Keep the rate, quality and time fields."""
    w, h = unpack_from("<HH", attr, 12)
    for offset, value in ((12, 3 * h // 2), (14, 2 * w // 3), (16, 0), (16, 3)):
        changed = bytearray(attr)
        pack_into("<H" if offset < 16 else "<I", changed, offset, value)
        yield offset, bytes(changed)


def setter_controls(lib, base, observe, attr, video):
    """The E2300043 stops at nonzero reporters and unserved imports still apply."""
    m = ra.Replay(lib, base, observe=observe)
    m.initialize()
    check(ra.route(m, attr), True, "XAVC route")
    check(ra.assign(m, attr), 0, "observed assignment")
    pair = unpack_from("<HH", attr, 12)
    for offset, changed in variations(attr):
        if offset < 16:
            check(ra.assign(m, changed, reset=False), 0x1A0, "3:2 pair diagnostic")
            ra.read_attributes(m, attr)
            continue
        check(ra.assign(m, changed), 0, "aspect assignment")
        ra.track(m, pair, 0)
        ra.sample(m, pair, unpack_from("<I", changed, 16)[0], 0)
        ra.read_profile(m, changed)
        check(ra.close_metadata(m), video, "profile after aspect change")
        ra.xml_inputs(m, video)


def prepare(m):
    """Initialize a fresh owner with no file, tracks, sample description or timing."""
    log, owner, rec = (m.reserve(n) for n in (0x100, 0x500, 0x2500))
    m.uc.mem_write(log + 32, b"fixture\0")
    check(m.call(0x7CB0A4, (log, log + 32, 0)), log, "diagnostic object")
    for cell in (0xCED798, 0xCED790, 0xCEDAA4, 0xCF7998, 0xCF79A0, 0xCF79A4, 0xCEF000):
        m.put(m.base + cell, log)
    m.put(owner + 4, owner + 32)
    m.put(owner + 12, ra.XAVC)
    m.put(owner + 0x4C8, log)
    m.uc.mem_write(rec, b"\xa7" * 0x2500)
    check(m.call(0x7D851C, (rec, owner)), rec, "recorder constructor")
    check(m.read(rec + 0x1C, 20), bytes(20), "initial handle and tracks")
    check(m.read(rec + 0x58, 56), bytes(56), "initial attributes")
    check(m.read(rec + 0x24CC, 52), b"\xa7" * 52, "constructor guard")
    return rec


def insert_pps(m, rec):
    """Independent close-time cut after successful metadata work, before date handling."""
    frame = m.reserve(0x140)
    cpu, arm = m.uc, m.arm
    cpu.reg_write(arm.UC_ARM_REG_CPSR, m.cpsr0)
    cpu.reg_write(arm.UC_ARM_REG_SP, ob.STACK_INIT)
    cpu.reg_write(arm.UC_ARM_REG_R4, rec)
    cpu.reg_write(arm.UC_ARM_REG_R5, 0)
    cpu.reg_write(arm.UC_ARM_REG_R7, frame)
    m.trace.clear()
    m.stop_reason = None
    cpu.emu_start((m.base + 0x7DC790) | 1, m.base + 0x7DC886, count=20_000)
    check(m.stop_reason, None, "PPS close cut")
    check(cpu.reg_read(arm.UC_ARM_REG_PC), m.base + 0x7DC886, "end of PPS loop")
    check(cpu.reg_read(arm.UC_ARM_REG_SP), ob.STACK_INIT, "PPS loop stack")
    check(cpu.reg_read(arm.UC_ARM_REG_R5), 0, "PPS result")
    for site in (0x7DC7CC, 0x7EAE24, 0x7F6542):
        check(m.trace.count(site), 1, "one PPS insertion")
    check(m.read(frame + 0xD0, 8), pack("<II", rec + 0x232, 17), "PPS list item")


def emit(m, io, selector, entry, desc, length):
    """Run the original buffered writer. Observe the cursor, counters and both guards."""
    written, total = m.reserve(8), m.reserve(8)
    prefix = 9 if m.base == ra.BASES[0] else 31
    m.put(m.stream + 8, 2)
    m.put(m.stream + 0x20, prefix)
    m.put(written, 0xAAAAAAAA, 0xAAAAAAAA)
    m.put(total, 23, 1)
    m.uc.mem_write(m.buffer, b"\xa7" * 4096)
    result = m.call(entry, (io, selector, m.stream, 0), (prefix, 0, desc, written, total))
    check(result, 0, "memory writer")
    check(m.word(m.stream + 0x20), prefix + length, "stream cursor")
    check(m.read(written, 8), pack("<Q", length), "written bytes")
    check(m.read(total, 8), pack("<II", 23 + length, 1), "accumulated bytes")
    check(m.read(m.buffer, prefix), b"\xa7" * prefix, "prefix guard")
    end = prefix + length
    check(m.read(m.buffer + end, 4096 - end), b"\xa7" * (4096 - end), "suffix guard")
    return m.read(m.buffer + prefix, length)


def assemble(tree, base, attr, sps, pps, stamp, count):
    """Build the boxes from the request and parameter sets without reading the MP4."""
    m = mux.Machine(tree, base)
    rec = prepare(m)
    arg, output = m.reserve(128), m.reserve(16)
    m.uc.mem_write(arg, attr)
    check(m.call(0x7D86EC, (rec, arg)), 0, "SetRecAttribute")
    check(m.read(rec + 0x58, 56), attr, "native attribute stores")
    m.uc.mem_write(output, b"\xb3" * 16)
    check(m.call(0x7D8F58, (rec, 0, 0x400000, 0), (output,)), 0, "track creation")
    for site in (0x7D985A, 0x7F481C, 0x7D9DAE, 0x7D9E9E):
        check(m.trace.count(site), 1, f"track site {site:#x}")
    check(m.read(output, 16), pack("<Q", 192) + b"\xb3" * 8, "payload offset output")
    check(m.read(rec + 0x48, 8), pack("<Q", 192), "saved offset")
    check(m.read(rec + 0x20, 12), pack("<III", 1, 2, 3), "new track IDs")
    file = m.word(m.word(rec + 0x1C) + 8)
    movie = m.word(file + 0x38)
    video = m.word(movie + 0x60)
    profile = m.read(rec + 0xB8, 40)
    track_args = m.read(rec + 0x2310, 88)

    m.uc.mem_write(arg, sps)
    check(m.call(0x7DAD3C, (rec, 0, len(sps), arg)), 0, "first SPS")
    for site in (0x7DA608, 0x7DA708, 0x7F52D4, 0x7F6412, 0x7F647E):
        check(m.trace.count(site), 1, f"SPS site {site:#x}")
    check(m.read(rec + 0x100, 16), pack("<4I", 1, 1, 1, 1), "SPS counts")
    m.uc.mem_write(arg, pps)
    check(m.call(0x7DB108, (rec, 0, len(pps), arg)), 0, "first PPS")
    check(m.trace.count(0x7DAF2C), 1, "PPS store")
    check(m.read(rec + 0x100, 16), pack("<II4H", 1, 1, 1, 1, 1, 1), "PPS counts")
    check(m.read(rec + 0x232, len(pps)), pps, "saved PPS")
    m.uc.mem_write(arg, b"\x6b" * 128)
    insert_pps(m, rec)
    check(m.read(rec + 0x58, 56), attr, "attributes after both parameter sets")

    io, selector, desc = m.reserve(0x38), m.reserve(16), m.reserve(104)
    check(m.call(0x7E8B6C, (io,)), 0, "buffered I/O initialization")
    m.put(selector, 1)

    # Time is supplied separately. No version, flags, matrix, volume, ID or
    # dimension is copied from a tkhd observation or the guest's output file.
    clock = m.word(movie + 0x18)
    duration, remainder = divmod(clock * count * 1001, m.word(video + 0x88))
    check(remainder, 0, "integral duration")
    track = video
    headers = []
    descriptions = []
    for index, (kind, size) in enumerate(((b"vide", 194), (b"soun", 52), (b"meta", 32)), 1):
        check(m.word(track + 0xA0), int.from_bytes(kind, "big"), "track handler")
        check(m.word(track + 0x18), index, "track number")
        # Use the caller that takes the media time scale from the native track.
        table = m.reserve(0x90)
        check(m.call(0x824642, (io, selector, track, table)), 0, "sample table preparation")
        for site in (0x8246B2, 0x82E884, 0x82E7D4):
            check(m.trace.count(site), 1, f"sample table site {site:#x}")
        check(m.word(table + 8), size, "stsd size")
        description = emit(m, io, selector, 0x82E7D4, table + 8, size)
        descriptions.append(description)
        if kind == b"soun":
            check(m.word(track + 0x88), 48000, "native audio time scale")
            blank = m.reserve(0x18)
            check(m.call(0x82E884, (io, selector, 0, track + 0xCC), (blank,)), 0, "zero scale control")
            alternate = emit(m, io, selector, 0x82E7D4, blank, size)
            check(description[48:], pack(">I", 48000 << 16), "audio description rate")
            check(alternate, description[:48] + bytes(4), "zero scale affected another field")
        record = bytearray(bytes(8) + m.read(track, 96))
        pack_into("<QQ", record, 16, stamp, stamp)
        pack_into("<Q", record, 40, duration)
        m.uc.mem_write(desc, bytes(record))
        headers.append(emit(m, io, selector, 0x837238, desc, 92))
        track = m.word(track + 0x16C)
    check(track, 0, "end of native track list")
    return track_args, profile, clock, duration, tuple(headers), tuple(descriptions)
