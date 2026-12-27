"""ILCE-6400 AIP and Zoom NR position windows (E1300032).

This extension shares the Python Unicorn binding and stock DSP interpreter
with avcam_sa_handoff. No QEMU launch or live device is needed for replay.
"""

from __future__ import annotations

import hashlib
import json
import struct
from collections import Counter

import unicorn as uc
from unicorn import arm_const as arm

from tools.research import _avcam_sa_trace as trace
from tools.research import vcdcodec_sa_zoom as dsp
from tools.research.avcam_sa_handoff import ARENA, DRIVER, END, SHARE
from tools.research.vcdcodec_sa_zoom import check, pinned, word

AIP = 0x6438AE34
TIMING = 0x641B08F4
RING = dsp.RING_PA
SIZE = dsp.CAPACITY
PORT = 0xF3421000
POSITIONS = (0x1D8, 0x1DC, 0x1F0, 0x1F4)
SOURCES = ("wp0", "wp1", "wp2", "status1", "status2", "ready0", "ready1", "ready2")
OFFSETS = (0x14, 0x414, 0x814, 0x43C, 0x83C, 0x1C, 0x41C, 0x81C)
LOG_BASE, LOG_INDEX = 0x644952AF, 0x2C8
PENDING, INACTIVE = 0x1003, 0x1004


def pack(*values):
    return struct.pack(f"<{len(values)}I", *values)


def inputs(c):
    """Run both singleton constructors, ending before destructor registration."""
    cpu = c.cpu
    for page in (0x6438A000, 0x6438B000, 0x6438C000):
        cpu.mem_protect(page, 4096, uc.UC_PROT_READ | uc.UC_PROT_WRITE)
    cpu.mem_map(PORT, 4096, uc.UC_PROT_READ)
    c.run(0x639EB368, 0x639EB392)
    c.run(0x639ED280, 0x639ED2AA)
    check("AIP", (c.get(AIP - 8), c.get(AIP), c.get(c.get(AIP) + 0x24)), (1, 0x644FF268, 0x63D65017))
    check("diagnostic singleton", (c.get(0x6438C608), c.get(0x6438C60C)), (0x644FF2F8, 1))
    c.put(DRIVER + 0xFC, dsp.SHARE_PA)
    c.put(0x643893E8, LOG_BASE)
    c.put(0x64389404, LOG_INDEX)
    # The observed level 4 requires a zero selector byte. Level 3
    # would enter the unmodeled diagnostic allocator.
    cpu.mem_write(LOG_BASE + LOG_INDEX, b"\0")


def resume(c, start, end):
    """Keep the caller frame across a bounded window without supplying an OS return."""
    cpu = c.cpu
    cpu.ctl_flush_tb()
    cpu.emu_start(start | 1, end, count=4096, timeout=1_000_000)
    check(f"exit from {start:#x}", cpu.reg_read(arm.UC_ARM_REG_PC), end)
    c.windows += 1


def observe(c, fields, ring, driver, share, values, clock):
    """Query original operation 0x12c and reach the original per-bank store."""
    cpu = c.cpu
    check("input lengths", tuple(map(len, (fields, ring, driver, share, clock))), (88, 8, 28, 56, 16))
    check("bank", word(share, 4) in (0, 1), True)
    cpu.mem_write(AIP + 0x58, fields)
    cpu.mem_write(AIP + 0x610, ring)
    cpu.mem_write(DRIVER + 0x24, driver)
    cpu.mem_write(SHARE + 0x1C8, share)
    cpu.mem_write(TIMING, clock)
    mode = word(fields, 0)
    active = mode == 2 and fields[0x51] != 1
    check("device input count", len(values), len(OFFSETS) if active else 0)
    for offset, value in zip(OFFSETS if active else (), values, strict=True):
        c.put(PORT + offset, value)
    if mode != 2:
        endpoint = END
    elif active and values[5] & 255 != 1:
        endpoint = 0x639EF254
    else:
        endpoint = 0x636D8A28
    c.run(0x639EF20C, endpoint, r0=DRIVER, r1=SHARE)
    if endpoint == 0x636D8A28:
        # The two services protect a 16-byte timing read. The instruction
        # after each service does not consume its return value.
        check("timing acquire", c.reg(0), 13)
        resume(c, 0x636D8A2C, 0x636D8A4A)
        check("timing release", c.reg(0), 13)
        resume(c, 0x636D8A4E, END)
    status = c.reg(0) if endpoint != 0x639EF254 else None
    if c.watched:
        expected = [(0x639E4682, PORT + off, 4) for off in OFFSETS] if active else []
        check("AIP device loads", [e for e in c.reads if PORT <= e[1] < PORT + 4096], expected)
        check("driver dispatch", c.visits[0x63D6440C], 1)
        if active:
            check("diagnostic level bypass", (c.visits[0x639E90BE], c.visits[0x635DD4AC]), (1, 0))
        stores = []
        if endpoint == 0x636D8A28:
            stores = [
                (0x639EF242 if active else 0x639EF286, DRIVER + 0x34, 4),
                (0x639EF24E if active else 0x639EF290, SHARE + 0x1E0 + 4 * word(share, 4), 4),
            ]
        check("producer stores", [e[:3] for e in c.writes], stores)
    return status, bytes(cpu.mem_read(DRIVER + 0x24, 28)), bytes(cpu.mem_read(SHARE + 0x1C8, 56))


def start(c, driver, share):
    """Preserve the device cursor while the original start publishes four identical positions."""
    check("start sizes", (len(driver), len(share)), (28, 56))
    cpu = c.cpu
    cpu.mem_write(DRIVER + 0x24, driver)
    cpu.mem_write(SHARE + 0x1C8, share)
    c.run(0x639EED6C, 0x639EEDE6, r0=DRIVER)
    copied = bytes(cpu.mem_read(SHARE + 0x1C8, 56))
    origin = word(driver, 16)
    check("four positions", [word(copied, k - 0x1C8) for k in POSITIONS], [origin] * 4)
    if c.watched:
        check(
            "cursor writers",
            [s[0] for s in c.writes if s[1] - SHARE in POSITIONS],
            [0x639EEDD6, 0x639EEDDA, 0x639EEDDE, 0x639EEDE2],
        )
    resume(c, 0x639EEDE6, 0x639EEE10)
    final = bytes(cpu.mem_read(SHARE + 0x1C8, 56))
    check("ring operands", [(word(final, k), word(final, k + 4)) for k in (8, 32)], [(RING, SIZE)] * 2)
    check("active start", (word(final, 0), word(final, 48), c.reg(1)), (1, 0, 3))
    return copied, final


def controls(c):
    """Use constructed operands, independent of the full-system observations."""
    ring = pack(RING, SIZE)
    state = pack(3, 2, 1, 9, 0, 2, 0)
    clock = pack(1, 600, 0, 0)
    out = {}
    for mode, flag, ready, offset in (
        (0, 0, 0, 0),
        (2, 1, 0, 0),
        (2, 0, 0, 4),
        (2, 0, 1, 4),
        (2, 0, 1, 6408),
        (2, 0, 1, SIZE - 4),
        (2, 0, 1, SIZE),
    ):
        fields = bytearray(88)
        struct.pack_into("<I", fields, 0, mode)
        struct.pack_into("<I", fields, 0x24, 1)
        fields[0x51] = flag
        values = (RING + offset - 4, 0, 0, 0, 0, ready, 1, 0) if mode == 2 and not flag else ()
        status, driver, tail = observe(c, bytes(fields), ring, state, bytes(56), values, clock)
        expected = INACTIVE if mode != 2 else PENDING if flag else 0 if ready else None
        check("case status", status, expected)
        key = f"{mode}/{flag}/{ready}/{offset}"
        if status in (None, INACTIVE):
            check("no writes", (driver, tail), (state, bytes(56)))
            out[key] = {"status": status}
            continue
        origin = word(driver, 16)
        check("unwrapped origin", origin, RING + offset)
        producer = word(tail, 24)
        check("producer", producer, RING + ((offset + 3200) % SIZE if not flag else 2600))
        _, final = start(c, driver, tail)
        check("two producers", (word(final, 24), word(final, 28)), (producer, producer))
        out[key] = {"status": status, "origin": hex(origin), "producer": hex(producer)}
    return out


def request_path(status):
    prefix = "signal request get_ap check_mode "
    reply = "service returned observed "
    step = "program bounds step_factor channels lanes step_bytes step_out "
    if status == INACTIVE:
        path = reply
    elif status == PENDING:
        path = (
            "check_ready " + reply + "program bounds channels lanes " + step + "saved_base alternate_write "
        )
    elif status == 0:
        path = (
            "check_ready wp0 wp1 wp2 status1 status2 log_select log_level ready0 ready1 ready2 pointers "
            + reply
            + "saved_wp "
            + step
            + "cursor_write "
        )
    else:
        raise dsp.Mismatch("Unmeasured AIP status")
    return (prefix + path + "reply configured").split()


def source_words(hits):
    """Use only the original guest's register reads from this query."""
    args = []
    for name, offset in zip(SOURCES, OFFSETS, strict=True):
        event = trace.one(hits, name)
        addr = PORT + offset
        check("read operand", (event.regs["r3"], event.regs["r1"]), (addr & ~0x3FF, addr & 0x3FF))
        args.append(event.regs["r0"])
    index = trace.one(hits, "log_select")
    check(
        "diagnostic input",
        (index.regs["r4"], index.regs["r0"], trace.one(hits, "log_level").regs["r0"]),
        (LOG_BASE, LOG_INDEX, 4),
    )
    check("diagnostic sample", index.data[0], pack(0xFF00FF21, *args[:5]))
    expected = pack(*args[:3]) + bytes(v & 255 for v in args[5:])
    check("last word and ready inputs", trace.one(hits, "pointers").data[0], expected)
    check("live DMA pointer", RING <= args[0] < RING + SIZE and args[0] % 4 == 0 and args[5] & 255 == 1, True)
    return args


def query(c, group, template):
    def one(name):
        return trace.one(group, name)

    code = one("service").regs["r0"]
    check("AIP path", [h.name for h in group], request_path(code))
    entry = one("request")
    check("driver and share", (entry.regs["r0"], entry.regs["r1"]), (DRIVER, SHARE))
    before, shared = entry.data
    source = one("get_ap")
    fields, ring, request = source.data
    check("operation", request, pack(0x12C, 0, 0, 0))
    check("virtual dispatch", (source.regs["r0"], source.regs["r3"]), (AIP, 0x63D65017))
    check("same AIP input", fields, one("check_mode").data[0])
    check("mode", (word(fields, 0), word(fields, 0x24)), (0 if code == INACTIVE else 2, 1))
    response = one("service").data[0][:8]
    check("service result", one("returned").data[0][:12], pack(0x12C) + response)
    check("caller result", one("observed").data[1], response[4:] + response[:4])
    check("caller status", (one("returned").regs["r0"], one("observed").regs["r0"]), (code, code))
    values = source_words(group) if code == 0 else ()
    clock = template
    if code == INACTIVE:
        check("inactive response", response, bytes(8))
    else:
        check("first-use flag", fields[0x51], int(code == PENDING))
        check("AIP bounds", ring, pack(RING, SIZE))
        for h in trace.selected(group, "program"):
            check("programmed bounds", h.data[0], ring)
        for h in trace.selected(group, "bounds"):
            check("bounds response", h.data[0][:12], pack(0x11E, RING, SIZE))
        for h in trace.selected(group, "channels"):
            check("channel count input", h.data[0], pack(1))
        for h in trace.selected(group, "lanes"):
            check("channel count", h.data[0][:8], pack(0x111, 1))
        factor = one("step_factor")
        check("rate at step", word(factor.data[0], 16), 0)
        check("sampled VD count", word(factor.data[0], 12) - factor.frame in (0, 1), True)
        check("step inputs", factor.data[0][:12], pack(SIZE, RING, 0))
        check("step result", one("step_bytes").data[0], pack(SIZE, RING, 3200) + factor.data[0][12:])
        clock = factor.data[0][12:16] + template[4:12] + factor.data[0][16:]
        if code == PENDING:
            check("initial 150 units", response, pack(0, 150))
            check("initial correction", one("saved_base").regs["r3"], 600)
        else:
            check("last byte", response, pack(values[0] + 3, 150))
            check("exclusive input", one("saved_wp").regs["r1"], values[0] + 4)
    status, driver, tail = observe(c, fields, ring, before, shared, values, clock)
    check("return status", status, code)
    check("entire driver and share tails", (driver, tail), one("reply").data)
    if code != INACTIVE:
        origin = word(driver, 16)
        step = RING + (origin - RING + 3200) % SIZE
        check("stepped pointer", one("step_out").regs["r0"], step)
        store = one("cursor_write" if code == 0 else "alternate_write")
        check("producer selector", store.regs["r3" if code == 0 else "r2"], 0x78 + word(shared, 4))
        check("producer before store", store.data[0], shared)
        check("producer result", word(tail, 24 + 4 * word(tail, 4)), step - (600 if code else 0))
    return code, driver, tail


def startup(c, group, last):
    begin, origin, copied, live = (
        trace.one(group, n) for n in ("begin_nr", "read_origin", "all_positions", "live_op")
    )
    check("start relation", (begin.regs["r4"], begin.regs["r5"]), (SHARE, DRIVER))
    check("entry position", begin.data[1], origin.data[1])
    check("retained position", word(origin.data[1], 16), word(last, 16))
    check("positions enter start", word(last, 16), RING)
    initial = bytearray(begin.data[0])
    bank = word(initial, 4)
    check("start bank", bank in (0, 1), True)
    struct.pack_into("<I", initial, 24 + 4 * (bank ^ 1), word(initial, 24 + 4 * bank))
    check("other producer before copy", origin.data[0], bytes(initial))
    partial, final = start(c, begin.data[1], begin.data[0])
    check("four CPU stores", partial, copied.data[0])
    check("full control tail", final, live.data[0])
    check("initial producer pair", final[24:32], pack(RING + 2600, RING + 2600))
    return final


def before_capture(c, read):
    instance = read(0x0438AE2C, 0x648)
    check("AIP instance", (word(instance, 0), word(instance, 8)), (1, c.get(AIP)))
    check("command dispatcher", read(0x0438C608, 8), pack(0x644FF2F8, 1))
    settings = read(0x043893E4, 0x24)
    check("log operands", (word(settings, 4), word(settings, 32)), (LOG_BASE, LOG_INDEX))
    timing = read(0x041B08F4, 16)
    check("timing fields", timing[4:], pack(600, 0, 0))
    check("kernel dispatch table", read(0x035C63B8, 12), pack(0x6011F130, 0x6011F07C, 0x6011F410))
    check("shared pool", read(dsp.TABLE, 128)[:64], c.table)
    check("preset", trace.digest(read(dsp.PARAM_PA, 16384)), trace.PRESET_PIN)
    for pa, name in dsp.HD_FILES.items():
        size, digest = dsp.PINS[name]
        check(name, trace.digest(read(pa, size)), digest)
    return timing


def shifted_start(c, prior, next_query, timing):
    """Separate input-order control. No guest notifications or service completions are inserted."""
    # Use the measured pre-start driver and the first subsequent live
    # device sample. Only the query/start order differs from the trace.
    entry = trace.one(prior, "begin_nr")
    service = trace.one(next_query, "get_ap")
    args = source_words(next_query)
    c.cpu.mem_write(AIP + 0x58, service.data[0])
    c.put(ARENA, 2)
    c.run(0x63D64F62, 0x63D64F6C, r4=ARENA, r5=AIP)
    check("mode commit arms first-use", (c.get(AIP + 0x58), c.cpu.mem_read(AIP + 0xA9, 1)), (2, b"\1"))
    check("update handler", c.get(c.get(AIP) + 0x1C), 0x63D64FDB)
    c.run(0x63D64FDA, 0x63D64FEC, r0=AIP)
    inputs = bytes(c.cpu.mem_read(AIP + 0x58, 88))
    check("update clears only the first-use flag", inputs, service.data[0])
    vd = trace.one(next_query, "step_factor").data[0][12:16]
    status, driver, tail = observe(
        c, inputs, service.data[1], entry.data[1], entry.data[0], args, vd + timing[4:]
    )
    check("separate source query", status, 0)
    _, final = start(c, driver, tail)
    position = args[0] + 4
    check("controlled start origins", [word(final, k - 0x1C8) for k in POSITIONS], [position] * 4)
    retained = RING + (position - RING + 3200) % SIZE
    check("controlled start pair", final[24:32], pack(retained, retained))
    return final


def compare(c, manifest, digest):
    """Validate each request independently, in the observed event order."""
    doc = json.loads(pinned(manifest, None, digest))
    check("position acquisition", trace.check_header(doc, positions=True), True)
    check("P74 modes", doc["args"]["mode"] in ("hd", "4k30"), True)
    check("recording count", doc["args"]["count"], 3)
    check(
        "selected policies",
        (
            doc["ccnr_stripes"] is True,
            doc["imola_static_luma"] is True,
            doc["cold_channel"] is (doc["args"]["mode"] == "4k30"),
        ),
        (True, True, True),
    )
    root = manifest.parent
    profile = pinned(root / "profile.tsv", None, doc["logs"]["profile.tsv"])
    check("profile", profile.split() == trace.POSITIONS.read_bytes().split(), True)
    tracefile = root / "tcg.jsonl"
    check("trace size", 0 < tracefile.stat().st_size <= 96 * 1024**2, True)
    hits = list(trace.events(pinned(tracefile, None, doc["logs"]["tcg.jsonl"]), positions=True))
    for index in range(1, 4):
        tag = f"c{index}record"
        (entry,) = (e for e in doc["samples"] if e["tag"] == tag)

        def window(pa, size, prefix=tag, hashes=entry["hashes"]):
            return pinned(root / f"{prefix}-{pa:x}.bin", size, hashes[hex(pa)])

        sample = before_capture(c, window)
        if index == 1:
            timing = sample
        else:
            check("timing policy", sample[4:], timing[4:])
    counts = Counter()
    offset, count = 0, 0
    events = [h for h in hits if h.name != "vdpre"]
    check("VD coverage", len(events) < len(hits), True)
    starts = 0
    seen = hashlib.sha256()
    first_offsets = []
    shifted = hashlib.sha256()
    prior = None
    control_windows = 0
    waiting = False
    begin = c.windows
    while offset < len(events):
        name = events[offset].name
        if name == "signal":
            finish = next(
                (k for k in range(offset, min(len(events), offset + 42)) if events[k].name == "configured"),
                None,
            )
            if finish is None:
                raise dsp.Mismatch("Incomplete query")
            code, driver, tail = query(c, events[offset : finish + 1], timing)
            counts[code] += 1
            seen.update(pack(code) + driver + tail)
            if code == PENDING:
                check("previous start sampled", waiting, False)
                count += 1
                last = driver
                waiting = True
            elif code == 0 and waiting:
                first_offsets.append(word(driver, 16) - RING)
                check("observed start before next live input", prior is not None, True)
                before = c.windows
                shifted.update(shifted_start(c, prior, events[offset : finish + 1], timing))
                control_windows += c.windows - before
                prior = None
                waiting = False
            offset = finish + 1
        elif name == "begin_nr":
            check("start follows an initial position", count, starts + 1)
            part = events[offset : offset + 7]
            check(
                "start sequence",
                [v.name for v in part],
                ["begin_nr", "read_origin", "all_positions", "program", "bounds", "write_flag", "live_op"],
            )
            seen.update(startup(c, part, last))
            prior = part
            starts += 1
            offset += len(part)
        else:
            check(
                "separate release event",
                name
                in {
                    "read_flag",
                    "write_flag",
                    "stop_path",
                    "progress4",
                    "progress5",
                    "terminate_ok",
                    "shortcut",
                    "close_result",
                },
                True,
            )
            offset += 1
    check("two starts per recording", (count, starts, len(first_offsets)), (6, 6, 6))
    check("closing operations", len(trace.selected(hits, "terminate_ok")), 3)
    return {
        "capture_sha256": digest,
        "trace_sha256": doc["logs"]["tcg.jsonl"],
        "mode": doc["args"]["mode"],
        "events": len(hits),
        "windows": c.windows - begin - control_windows,
        "control_windows": control_windows,
        "shifted_control_sha256": shifted.hexdigest(),
        "requests": sum(counts.values()),
        "starts": starts,
        "inactive": counts[INACTIVE],
        "initial": counts[PENDING],
        "ordinary": counts[0],
        "first_advances": first_offsets,
        "position_sha256": seen.hexdigest(),
    }


def validate_interior(share):
    """The failed paired observation has the original base, a common position and a retained peer."""
    check("control area", len(share), 512)
    check("preset and mode", share[:8], pack(9, dsp.PARAM_PA))
    check("SYSV value", word(share, 0x194), 5)
    check("unused control words", any(word(share, off) for off in range(8, 0x1C4, 4) if off != 0x194), False)
    check("armed controller", share[0x1C4:0x1D0], pack(9, 1, 0))
    check("command and error", share[0x1F8:], pack(2, 0))
    check("both regions", (share[0x1D0:0x1D8], share[0x1E8:0x1F0]), (pack(RING, SIZE),) * 2)
    origin = word(share, POSITIONS[0])
    check("initial position", RING < origin < RING + SIZE and origin % 4 == 0, True)
    check("same initial position", [word(share, k) for k in POSITIONS], [origin] * 4)
    check("retained peer", word(share, 0x1E4), RING + (origin - RING + 3200) % SIZE)
    position = word(share, 0x1E0)
    check("current producer", RING <= position < RING + SIZE and position % 4 == 0, True)
    return origin


def terminal_trial(c, source):
    """Original scalar pair on the supplied 512 bytes, with no mapped PCM window."""
    controller, worker = dsp.pair(c.images, source, fill=0xA5 if c.watched else 0x3C)
    dsp.boot(controller, worker)
    result = dsp.tick(controller, worker)
    check("terminal commands", result["commands"], [1, 3, 2])
    check(
        "terminal writes",
        result["share_stores"],
        [
            ("0x5de00bf2", "0x1cc", 0, 1, 0),
            ("0x5de00c22", "0x1c8", 1, 0, 0),
            ("0x5de00c6a", "0x1f8", 2, 3, 3),
        ],
    )
    check(
        "no PCM or preset publication",
        (result["ring_reads"], result["ring_writes"], result["parameter_writes"], result["error"]),
        (0, 0, 0, 0),
    )
    return trace.digest(controller.read_bytes(dsp.SHARE, 512))


def terminal(c, manifest, digest, cycle):
    """Revisit a rejected capture without changing its original verdict."""
    check("cycle", type(cycle) is int and 1 <= cycle <= 5, True)
    doc = json.loads(pinned(manifest, None, digest))
    check(
        "completed collector", doc["finished"] is True and type(doc["exit"]) is int and doc["exit"] == 0, True
    )
    check("release requested", doc["policy"], "on")
    check("failed release", doc["cycles"][cycle - 1]["released"] is False, True)
    pairs = []
    for suffix in ("record", "c"):
        tag = f"c{cycle}{suffix}"
        (row,) = (r for r in doc["samples"] if r["tag"] == tag)

        def read(pa, size, t=tag, hashes=row["hashes"]):
            return pinned(manifest.parent / f"{t}-{pa:x}.bin", size, hashes[hex(pa)])

        for address, filename in dsp.HD_FILES.items():
            size, expected = dsp.PINS[filename]
            check(filename, trace.digest(read(address, size)), expected)
        check("image", read(dsp.BOOT, 2692) == c.images.startup, True)
        source = dsp.Inputs(read(dsp.TABLE, 128), read(dsp.SHARE_PA, 512), read(dsp.PARAM_PA, 16384))
        check("program table", source.table[:64] == c.table, True)
        check("preset", trace.digest(source.params), trace.PRESET_PIN)
        validate_interior(source.share)
        pairs.append(source)
    first, second = pairs
    check("changed live position", word(first.share, 0x1E0) != word(second.share, 0x1E0), True)
    check(
        "only the selected producer moves",
        first.change(0x1E0, word(second.share, 0x1E0)).share == second.share,
        True,
    )
    origin = validate_interior(first.share)
    # This is an inverse input control, not a contemporaneous device read.
    fields = bytearray(88)
    struct.pack_into("<I", fields, 0, 2)
    struct.pack_into("<I", fields, 0x24, 1)
    args = (origin - 4, 0, 0, 0, 0, 1, 0, 0)
    status, driver, raw = observe(
        c, bytes(fields), pack(RING, SIZE), pack(3, 2, 1, 9, 0, 2, 0), bytes(56), args, pack(1, 600, 0, 0)
    )
    check("constructed active status", status, 0)
    _, started = start(c, driver, raw)
    check(
        "observed position pairs",
        started[8:24] + started[28:48],
        first.share[0x1D0:0x1E0] + first.share[0x1E4:0x1F8],
    )
    actual = [terminal_trial(c, source) for source in pairs]
    changes, linked = {}, {}
    for offset in (0, 4, 8, 6408, 0x5000, SIZE // 2, SIZE - 6400, SIZE - 4):
        candidate = second
        for slot in POSITIONS:
            candidate = candidate.change(slot, RING + offset)
        changes[offset] = terminal_trial(c, candidate)
        if offset:
            paired = candidate.change(0x1E4, RING + (offset + 3200) % SIZE)
            check("peer fixture", validate_interior(paired.share), RING + offset)
            linked[offset] = terminal_trial(c, paired)
    rejects = []
    for offset in (-4, SIZE, SIZE + 4):
        candidate = second
        for slot in POSITIONS:
            candidate = candidate.change(slot, RING + offset)
        controller, worker = dsp.pair(c.images, candidate)
        dsp.boot(controller, worker)
        check(
            "bounded setup",
            controller.run(controller.pc, stop_pc=dsp.CTRL + 0x19CA, max_steps=5000),
            "stop_pc",
        )
        check("out-of-range setup", controller.regs[0], 0x200000)
        rejects.append(offset)
    return {
        "capture_sha256": digest,
        "cycle": cycle,
        "position": hex(origin),
        "offset": origin - RING,
        "retained": hex(word(first.share, 0x1E4)),
        "hypothetical_last_word": hex(origin - 4),
        "inputs": [trace.digest(source.share) for source in pairs],
        "terminal": actual,
        "originally_released": False,
        "controls": changes,
        "paired": linked,
        "setup_rejects": rejects,
    }
