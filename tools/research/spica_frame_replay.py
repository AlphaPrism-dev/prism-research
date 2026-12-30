"""Separate the ILCE-6400 VD_Pre worker inputs from the movie tap path.

Python harness glue reuses spica_tap_replay's Cortex-A9 Unicorn windows.
Inputs are a v2.00 updater's extracted dev/ and the three private E8146
run60 RAM samples. No guest services or physical transfers are emulated.
"""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import platform
import struct

import unicorn as uc

from tools.research import spica_tap_replay as tap
from tools.research.spica_tap_replay import (
    COPY, DIAGNOSTICS, FACTORY, FLAGS, FRAME, GOT, MANAGER, ORIL_BASE, PRIMARY,
    PUBLISHED, SECONDARY, SNAPSHOT, SP, TRACE, Mismatch, check, sha256,
)

RUN60 = {
    "preview60": "5b3c6a95a666b90777d38906b4fc075f76c168cc2be6ace9bf13474cfc948ae6",
    "rec60a": "98bf264b6a48e8031f6b972f5128dfe5c0592ab75acec42a149d664beeb4aad1",
    "rec60b": "ce177351b45b61325c622578900af45454139788ffa0aba36d85fb84cf079c3d",
}
PSF_SHA256 = "1e7f6bb2842bc828143473ae4f9e39e3ceaa407bb1e003215d237014b82d2004"
PSF, MOVED = 0xFE0F5E00, 0xFE1F5E00
PAIR = (0x11E28C00, 88000, 0x11E3E400, 88000)
DECOY = (0x25100000, 88008, 0x25300000, 88016)
SUB = SNAPSHOT + 0x994
BANK, BANK_FLAG, DCV_INPUT = 0x64361390, 0x64494A78, 0x64361344
MODE, QUEUE = 0x6434CB50, 0x6434B9D4
CURRENT, PREVIOUS, FRAME_KEY = MANAGER+0x480, MANAGER+0x498, MANAGER+0x4B0

# In E3000001 publisher order: owner, queue, Thumb entry, exclusive end,
# reads in the first 0x700 bytes of the published subobject (preview, REC).
WORKERS = (
    (0x643E89D8, 0x26, 0x63B8C7E4, 0x635DCED0, 72, 72),
    (0x642E53C0, 0x27, 0x637B462C, 0x6376319E, 8, 9),
    (0x644076A8, 0x2A, 0x63BCC114, 0x63BCC65C, 32, 32),
    (0x643B4BE0, 0x28, 0x63ACE524, 0x635DCED0, 18, 18),
    (0x643630F8, 0x31, 0x639A2AF0, 0x635DCF5C, 83, 86),
    (0x64410300, 0x29, 0x63BF95C0, 0x635DCF5C, 14, 14),
    (0x64409C1C, 0x32, 0x63BE40C8, 0x63A590AA, 1, 1),
)


def pinned(path: Path, size: int, digest: str) -> bytes:
    if not path.is_file():
        source = ("restore the private E8146 run60 sample" if path.stem in RUN60 else
                  "run python -m tools.research.unpack_firmware firmware/Update_ILCE6400V200.exe")
        raise Mismatch(f"Missing {path}. To reproduce E3000002, {source}.")
    check(path.stat().st_size, size, f"{path.name} size")
    data = path.read_bytes()
    check(sha256(data), digest, f"{path.name} SHA-256")
    return data


def ensure_ready(dev: Path, run60: Path):
    image = tap.ensure_ready(dev / "nflasha3_unpacked/av-cam.bin")
    table = pinned(dev / "nflasha15_unpacked/sabin/dcv_psf_table_movie.bin", 0x29E8, PSF_SHA256)
    states = {tag: pinned(run60 / f"{tag}.bin", 24 << 20, digest)
              for tag, digest in RUN60.items()}
    return image, table, states


def overlaps(events, address, length):
    """Include accesses starting before the watched slot but crossing into it."""
    return [e for e in events if e[1] < address+length and e[1]+e[2] > address]


class Saved(tap.Machine):
    watched_pcs = tap.WATCH | {
        0x6393FF78, 0x63CD60BE, 0x6395C9B8, 0x6395C9BC, 0x638F7A26, 0x638F707C,
        0x638F3EBC, 0x638F4CF4, 0x6391462E, 0x63913404, 0x63914422,
        0x6392D7F8, 0x63920FC8, 0x6398E818, 0x6398EF3A, 0x6398F0F4,
    }

    def __init__(self, image, ram, observed, starts, stack_byte=0xA5):
        super().__init__(image, tap.Case(), observed, starts)
        self.stack_byte = stack_byte
        self.put(SP-0x2000, bytes([stack_byte])*0x3000, fmt="12288s")
        # Preserve the updater's code, service slots and GOT. The last
        # mutable page also holds the start of the GOT, checked below.
        self.vm.mem_write(0x64040000, ram[0x64040000-ORIL_BASE:GOT-ORIL_BASE])
        rw = uc.UC_PROT_READ | uc.UC_PROT_WRITE
        self.vm.mem_protect(0x64046000, 0x644C6000-0x64046000, rw)
        for page in (0x644D0, 0x644D1, 0x6452E, 0x64532, 0x64535, 0x64542,
                     0x64563, 0x64582, 0x64590, 0x64591, 0x645A2):
            self.vm.mem_protect(page << 12, 4096, rw)
        # Return the four snapshot words separately so a decoy can be
        # compared against every other mutable byte and boundary register.
        self.ram = [(0x64046000, SUB+0x5AC-0x64046000),
                    (SUB+0x5BC, 0x645A3000-(SUB+0x5BC)), *self.scratch]
        self.got = image[GOT-ORIL_BASE:0x645A3000-ORIL_BASE]
        self.tracked += (FRAME+0xF3C, SUB+0x5A8, DCV_INPUT, BANK_FLAG,
                         PRIMARY+0xB0, FRAME+0xA44, FRAME+0x948, 0x6434C2A0)
        self.subreads = 0
        self.published_bytes = set()
        self.destination = None

    def _access(self, vm, op, address, size, value, data):
        if op == uc.UC_MEM_WRITE and address < 0x645A3000 and address+size > GOT:
            raise Mismatch(f"write into GOT at {address:#x}")
        if op == uc.UC_MEM_READ and SUB <= address < SUB+0x700:
            self.subreads += 1
        if self.destination and op == uc.UC_MEM_WRITE:
            offset = address-self.destination
            if 0 <= offset < 188:
                self.published_bytes.update(range(offset, offset+size))
        super()._access(vm, op, address, size, value, data)

    def digest(self):
        check(bytes(self.vm.mem_read(GOT, len(self.got))), self.got, "shared page GOT")
        return super().digest()

    def byte(self, address):
        return self.vm.mem_read(address, 1)[0]


def produce(m, record, pointer):
    # Separate windows on either side of Vcur_cpu tracing, tmonitor_write
    # and the event calls. The stock diagnostic settings stay in place.
    m.run(0x63929432, 0x6392944E, {5: TRACE, 6: FLAGS})
    name = b"/usr/sabin/dcv_psf_table_movie.bin\0"
    check(bytes(m.vm.mem_read(m.word(FRAME+0x3058), len(name))), name, "frame PSF filename")
    if pointer:
        check(bytes(m.vm.mem_read(m.word(0x6434C2D0), len(name))), name, "cached PSF filename")
    m.run(0x63929452, 0x639295B4, m.preserved())
    m.run(0x639295B8, 0x639295EA, m.preserved())
    check(m.reg(7), PUBLISHED, "published vector")
    check(m.word(PUBLISHED+8), SUB, "published subobject")
    for frame in (FRAME, SNAPSHOT):
        check(m.words(frame+0xF3C, 5), (pointer, *record), "adjacent DCV and SPICA fields")
    if m.observed:
        check(overlaps(m.accesses, 0x6434C2A0, 4),
              [(0x63D3CB34, 0x6434C2A0, 4, None)] if pointer else [], "DCV owner read")
        check(overlaps(m.accesses, FRAME+0xF3C, 4),
              [(0x639294AE, FRAME+0xF3C, 4, pointer), (0x63D3D5CC, FRAME+0xF3C, 4, None)],
              "DCV writer and copy")
        check(overlaps(m.accesses, SUB+0x5A8, 4), [(0x63D3D5D0, SUB+0x5A8, 4, pointer)],
              "DCV snapshot")
        expected = list(tap.descriptor_events(tap.Case(route="primary"), record, record))[:12]
        check([e for e in m.accesses if any(e[1] < f+0xF50 and e[1]+e[2] > f+0xF40
                                           for f in (FRAME, COPY, SNAPSHOT))], expected, "tap copy")


def dispatch(m, number):
    start, _, dest = tap.PUBLISHERS[number]
    owner, queue, callback, end, _, _ = WORKERS[number]
    m.destination = dest
    if queue == 0x27:
        m.run(start, 0x637B4C8E)
        # Independent send suffix. Keep captured +0xd6, never answer ref_flg.
        m.run(0x637B4C9A, 0x63D404C4, m.preserved())
    else:
        m.run(start, 0x63D404C4, {7: m.reg(7)} if number == 0 else None)
    if dest == 0x64407684:
        check(m.word(dest), PUBLISHED, "publisher retains pointer")
    else:
        check(m.words(dest, 47), m.words(PUBLISHED, 47), "complete vector copy")
    if m.observed:
        width = 4 if dest == 0x64407684 else 188
        check(m.published_bytes & set(range(width)), set(range(width)), "publication writes")
    m.destination = None
    packet = m.words(m.reg(1), 7)
    check(packet, (0x63CD60BB, 0, callback | 1, 0, 0, 0, 0), "worker packet")
    check((m.reg(0), m.reg(2), m.reg(3)), (queue, 28, 0), "send arguments")
    check(m.words(owner, 5), (0x63CD6A97, 0, 0x6394002D, 0, owner), "worker binding")
    m.run(0x63CD6A96, 0x63D209F0, {0: owner, 13: SP-0x1000})
    check((m.reg(0), m.reg(2), m.reg(4), m.reg(5)), (queue, 0xFFFFFFFF, GOT, owner),
          "receive arguments and worker")
    # Explicit packet fixture in the worker's own buffer. No queue response.
    receive = m.reg(1)
    m.put(receive, *packet)
    m.run(0x6394004A, end, {4: GOT, 5: owner, 13: receive-12}, limit=100000)
    if m.observed:
        check([r[0] for r in m.visits[0x6393FF78]], [owner], "actual publisher owner")
        check([r[3] for r in m.visits[0x63CD60BE]], [callback | 1], "indirect callback")
    if end == 0x635DCF5C:
        check((m.reg(0), m.reg(1)), (0x11, 0xFFFFFFBF if queue == 0x31 else 0xFFFFFFDF),
              "clear-event arguments")
    elif end == 0x635DCED0:
        check((m.reg(0), m.reg(1)), (0x28, 4) if queue == 0x26 else (0x16, 9), "wait arguments")
    elif end == 0x6376319E:
        check(m.reg(3)+0xE0, 0xF3C300E0, "pending register read")
    elif end == 0x63A590AA:
        check(m.reg(3)+4, 0xF2406018, "pending register read")


def check_file_reads(events, pointer):
    reads = [e for e in events if e[1] >= 0xF0000000]
    check(len(reads), 104 if pointer else 0, "DCV input accesses")
    covered = set()
    for _, address, size, value in reads:
        check(value, None, "DCV input is read-only")
        covered.update(range(address-pointer, address-pointer+size))
    check(covered, set(range(0x90)) if pointer else set(), "exact header coverage")


def worker(m, rec, table, number, variant):
    _, queue, _, end, preview_reads, rec_reads = WORKERS[number]
    moved = variant in ("relocated", "held", "snapshot_psf")
    pointer = (MOVED if moved else PSF) if rec else 0
    if variant in ("relocated", "held"):
        m.put(0x6434C2A0, pointer)  # DCV owner only
    if queue == 0x31 and pointer and variant != "no_post":
        start = pointer & ~4095
        m.vm.mem_map(start, 0x4000, uc.UC_PROT_READ)
        m.vm.mem_write(start, b"\xA5" * 0x4000)
        m.vm.mem_write(pointer, table)
    produce(m, PAIR if rec else tap.EMPTY, PSF if variant == "snapshot_psf" else pointer)
    if variant == "snapshot_psf":
        m.put(SUB+0x5A8, pointer)  # only this post-copy word changes
    if variant == "decoy":
        m.put(SUB+0x5AC, *DECOY)
    if queue == 0x31:
        m.run(0x639296A0, 0x639296B6)
        check((m.reg(0), m.reg(1)), (0x11, 0x40), "YC set-event arguments")
    if variant == "no_post":
        # This produces the same event-clear arguments without a worker.
        m.put(SUB+0xA3, 1, fmt="B")
        m.put(SNAPSHOT+0x954, 1)
        m.destination = 0x64363114
        m.run(0x639296BA, end)
        check((m.reg(0), m.reg(1), m.byte(BANK_FLAG)), (0x11, 0xFFFFFFBF, 1), "direct clear")
        if m.observed:
            check((m.published_bytes, m.visits[0x6393FF78]), (set(), []), "unexpected post")
        return {"queue": queue, "end": hex(end), "posted": False}
    m.subreads = 0
    cut = len(m.accesses)
    dispatch(m, number)
    if m.observed:
        check(m.subreads, rec_reads if rec else preview_reads, "snapshot subobject reads")
        check(overlaps(m.accesses[cut:], SUB+0x5AC, 16), [], "unexpected VD_Pre tap access")
    if queue != 0x31:
        return {"queue": queue, "end": hex(end)}

    check(m.word(DCV_INPUT), pointer, "YC input")
    check(m.byte(BANK_FLAG), 0, "YC bank after callback")
    expected = ((pointer+0x90, pointer+len(table), pointer+len(table))*2 if pointer else (0,)*6)
    check(m.words(BANK+0x534, 6), expected, "DCV table spans")
    check(m.word(BANK+0x528), 0x2958 if pointer else 0, "DCV extent")
    if m.observed:
        events = m.accesses[cut:]
        check(overlaps(events, SUB+0x5A8, 4), [(0x639699F6, SUB+0x5A8, 4, None)], "DCV source")
        check(overlaps(events, DCV_INPUT, 4),
              [(0x639699FA, DCV_INPUT, 4, pointer), (0x6395C422, DCV_INPUT, 4, None)],
              "YC store and parser load")
        check([r[3] for r in m.visits[0x6395C9B8]], [pointer] if pointer else [], "DCV parser r3")
        check([r[0] for r in m.visits[0x6395C9BC]], [0] if pointer else [], "DCV return")
        check_file_reads(events, pointer)

    # Independent VD_Post binding and a subsequent VD_Pre import. No
    # completion, flag service or frame transition is inferred between them.
    old = m.word(PRIMARY+0xB0)
    if variant == "held":
        m.put(FRAME+0x1014, m.word(FRAME+0x1014) | 0x40)
    m.run(0x63925BF0, 0x63925C3A)
    active = old if variant == "held" else BANK+0x44
    check(m.word(PRIMARY+0xB0), active, "VD_Post binding")
    m.run(0x63929432, 0x6392944E)
    imported = m.words(FRAME+0x305C, 6)
    if m.observed:
        check(overlaps(m.accesses[cut:], SUB+0x5AC, 16), [], "tap access through VD_Post")
        check([pc for pc, a, n, v in m.accesses[cut:] if a == PRIMARY+0xB0 and v is not None],
              [] if variant == "held" else [0x63D3D104], "VD_Post pointer store")
    if active != BANK+0x44:
        expected = (PSF+0x90, PSF+len(table), PSF+len(table))*2
    check(imported, expected, "VD_Pre DCV import")
    return {"queue": queue, "end": hex(end), "input": hex(pointer), "active": hex(active),
            "imported": list(map(hex, imported))}


def descriptor(saved, mode, split, target, fill):
    """Predict all 92 bytes, including three untouched stack bytes."""
    expected = bytearray(saved)
    for offset, word in ((0, mode), (12, split), (0x24, target)):
        struct.pack_into("<I", expected, offset, word)
    for offset in (6, 7, 0x1B):
        expected[offset] = fill
    return expected


def binding(m, rec, variant):
    """Distinguish calculation of a candidate from binding it to a new task."""
    saved = m.vm.mem_read(MODE, 92)
    update = variant in ("apply4", "split", "override")
    if variant in ("candidate4", "apply4"):
        m.put(FRAME+0x9BC, 4)
    if update:
        m.put(FRAME+0xA61, 1, fmt="B")
    if variant in ("split", "override"):
        m.put(FLAGS+0x10, 2, fmt="B")
    if variant == "override":
        m.put(m.word(PRIMARY+0x54)+0x5D, 1, fmt="B")

    changed = variant in ("apply4", "split")
    m.run(0x639286A0, 0x639233FC if changed else 0x639289C0,
          {4: GOT, 5: FRAME, 7: PRIMARY, 10: FLAGS})
    check(m.word(SP+0x430), 2 if rec else 4, "selector input")
    if variant == "alias":
        m.put(MODE, 8)  # only the current mode word, after the update check
    candidate = SP+0x2B8
    if m.observed:
        m.tracked += tuple(range(candidate, candidate+92, 16))
    cut = len(m.accesses)
    m.run(0x63928A38, 0x63928B7C, {4: GOT, 10: FLAGS})
    selector = int(variant == "alias")
    selected_count = 0 if selector else (2 if rec else 4)
    check(m.word(FRAME+0xA44), selected_count, "VD_Pre selector")
    split = 2 if variant in ("candidate4", "apply4") else int(variant == "split")
    handler = 0x63913405 if rec else 0x638FD141
    mode = 19 if split == 2 else (5 if rec else 3)
    expected = descriptor(saved, mode, split, 0x63917085 if split else handler, m.stack_byte)
    check(m.vm.mem_read(candidate, 92), expected, "computed descriptor")
    active = 0x63917085 if changed else handler
    check((m.word(MODE+0x24), m.word(MODE+0x3C)), (active, 0x638F79FD), "active callbacks")

    # VD_Sequence to ImageParam_Sync and Image::Create. Use the saved
    # free-list heads. Exclude both spin-lock pairs and stop before enqueue.
    param, task = m.word(0x643401DC), m.word(0x6431D7D0)
    m.run(0x63923984, 0x63D3BCAC, {4: GOT})
    check((m.reg(4), m.reg(5)), (0x643401DC, MODE+0x34), "parameter pool and callback")
    for start, stop in ((0x63D3BCB0, 0x63D3BCC0), (0x63D3BCC4, 0x63D2039E),
                        (0x63D203A2, 0x63D203B2), (0x63D203B6, 0x63D208B6)):
        m.run(start, stop, m.preserved())
    check((m.reg(0), m.reg(1), m.reg(5), m.word(m.reg(4))),
          (0x1B, 0xFFFFFFFF, QUEUE, task), "enqueue boundary")
    check(m.words(task, 5), (param, QUEUE, 0x63D26151, 0, active), "new task")
    check((m.byte(task+0x23), m.byte(param+0xE94), m.word(param+0xE58), m.word(param+0x14E)),
          (0, selector, 4 if rec else 0, 0x04380780 if rec else 0x02AC0400), "new parameter")
    vector = SECONDARY if selector else PRIMARY
    check(m.word(vector+8), FRAME+0x994, "captured vector alias")
    if m.observed:
        selection = overlaps(m.accesses[cut:], FRAME+0xA44, 4)
        check([e for e in selection if e[3] is not None or e[0] == 0x638F7A0E],
              [(0x63928AE8, FRAME+0xA44, 4, selected_count),
               (0x638F7A0E, FRAME+0xA44, 4, None)], "VD_Pre to ImageParam_Sync")
        writes = overlaps(m.accesses[cut:], candidate, 92)
        check({i-candidate for _, a, n, v in writes if v is not None for i in range(a, a+n)},
              set(range(92)) - {6, 7, 0x1B}, "candidate write footprint")
        check([r[0] for r in m.visits[0x638F7A26]], [vector], "sync vector")
        if rec:
            check([r[:2] for r in m.visits[0x638F707C]],
                  [(split, 0x1944 if split else 0xFF0)] * (1+update), "handler GOT selection")
        check(overlaps(m.accesses, SUB+0x5AC, 16), [], "tap access during binding")
    return {"task": hex(task), "param": hex(param), "vector": hex(vector),
            "candidate": hex(m.word(candidate+0x24)), "active": hex(active)}


def queue_members(m):
    """Follow the intrusive list, excluding stale payloads in the free pool."""
    head = QUEUE+4
    first, last, size, pool = m.words(head, 4)
    if size > 16 or m.word(pool+4) != 16:
        raise Mismatch("invalid queue capacity")
    node, previous, tasks = first, head, []
    for _ in range(size):
        if node == head or not pool+12 <= node < pool+12+16*12 or (node-pool) % 12:
            raise Mismatch("invalid queue node")
        after, before, task = m.words(node, 3)
        check(before, previous, "queue backlink")
        if task in tasks or m.word(task+4) != QUEUE or m.byte(task+0x22) != 1:
            raise Mismatch("invalid queued task")
        tasks.append(task)
        previous, node = node, after
    check((node, previous), (head, last), "queue sentinel")
    return tasks


def check_history(events, requested, prior, current, repeated, tap_address):
    """Verify which 24-byte row was retained before the new row arrived."""
    first_words = [e for e in events if e[1] in (FRAME_KEY, CURRENT, PREVIOUS, 0xF3811320)]
    key = [(0x63D3CD98, FRAME_KEY, 4, None), (0x63D3CD9A, FRAME_KEY, 4, requested)]
    shift = [(0x63D3CDD8, CURRENT, 4, None), (0x63D3CDDA, PREVIOUS, 4, prior[0])]
    check(first_words, key + ([] if repeated else shift) + [
        (0x63D3CDEA, CURRENT, 4, current[0]), (0x6392D7FA, CURRENT, 4, None),
        (0x639AFA88, 0xF3811320, 4, tap_address),
        *key, (0x63920FD0, PREVIOUS, 4, None)], "row rotation and selection")


def movie(m, index, variant):
    """Probe each already queued stage-2 task independently of the new task."""
    record = PAIR
    if variant == "owner":
        record = (DECOY[0], *PAIR[1:])
        m.put(MANAGER+0x24, record[0])
    if variant in ("reloaded", "owner", "decoy"):
        produce(m, record, PSF)
    if variant == "decoy":
        m.put(SUB+0x5AC, *DECOY)
    cut = len(m.accesses)
    counter = m.word(FRAME+0x948)
    check(m.words(0x6433DE38+0x14, 2), ((counter+1) << 8, (counter+2) << 8), "resource interval")
    advance = variant not in ("saved", "same")
    requested = counter+int(advance)
    if variant != "saved":
        # Explicit passive counter fixture. All other clock words are zero.
        m.put(0xF3402098, requested)
        m.run(0x63924B7A, 0x63924BAC, {5: m.word(FRAME+0x950), 7: FRAME})
        check(m.word(FRAME+0x948), requested, "frame counter")

    before = queue_members(m)
    m.run(0x638F9208, 0x638A8A3E)
    m.run(0x638A8A42, 0x638A8A60, m.preserved())
    ordered = queue_members(m)
    check([m.byte(t+0x23) for t in before], [1, 2, 4, 2, 3], "saved stages")
    check(ordered, [before[i] for i in (0, 1, 3, 4, 2)], "native sort")
    task = ordered[index]
    check(task, (0x6431D81C, 0x6431D7DC)[index-1], "stage-2 task")
    param = m.word(task)
    check(m.words(task+8, 3), (0x63D26151, 0, 0x63913405), "recording callback")
    check((m.byte(param+0xE94), m.word(param+0xE58), m.word(param+0xE08)), (0, 4, index-1),
          "saved selector, job and handle")
    check((m.word(FRAME_KEY), m.words(CURRENT, 2), m.words(PREVIOUS, 2)),
          (counter, (16, 16), (16, 16)), "saved ratio history")
    if variant == "current":
        m.put(param+0xD04, 97, 64)
    if variant in ("prior", "repeat_key"):
        m.put(CURRENT, 97, 64)
    if variant == "repeat_key":
        m.put(FRAME_KEY, requested)
    current, prior = m.words(param+0xD04, 2), m.words(CURRENT, 2)
    m.tracked += (CURRENT, PREVIOUS, FRAME_KEY)
    # r7 is the selected member. No simulated removals or preceding jobs.
    stop = 0x63D2044E if not advance else (0x635DD780 if variant == "dmm" else 0x6391513A)
    m.run(0x638A8A88, stop, {7: task})
    if m.observed:
        check([r[0] for r in m.visits[0x63913404]], [task], "indirect movie dispatch")
        check([r[4:6] for r in m.visits[0x63914422]], [(param, PRIMARY)], "staging inputs")
        check([r[0] for r in m.visits[0x6391462E]], [int(advance)], "SyncGet result")
        resources = [11, 33, 16, 36, 20] if advance else [11]
        check([r[:3] for r in m.visits[0x638F3EBC]],
              [(i, requested << 8, (requested+1) << 8) for i in resources],
              "resource requests")

    if not advance:
        check(m.reg(0), 5, "unchanged counter callback result")
    elif variant == "dmm":
        check((m.reg(3), m.words(m.reg(0)+4, 3)), (0, (12, 0x293, (counter+2) << 8)),
              "unresolved DMM share")
    else:
        sp = m.reg(13)
        check((m.reg(4), m.reg(5), m.word(param+0xE08), m.word(sp+0x4B0), m.word(sp+0x4BC)),
              (param, PRIMARY, 1, 3, 4), "resource outputs")
        if m.observed:
            check([(r[1], r[3]) for r in m.visits[0x638F4CF4]][1:4],
                  [(sp+0x4B0, 3), (param+0xE08, 1), (sp+0x4BC, 4)], "resource output stores")
        # Independent late dispatch and post-RC windows, retaining the
        # original stack operands. No DMM or RC result is supplied.
        live = {4: param, 5: PRIMARY, 13: sp}
        m.run(0x63915AD2, 0x63915C4A, live)
        check((m.reg(4), m.reg(5), m.reg(13)), (param, PRIMARY, sp), "pre-RC registers")
        if variant != "log":
            m.put(DIAGNOSTICS, 0)
        stop = 0x635DD4BC if variant == "log" else 0x635DD200
        m.run(0x63915C4E, stop, live)
        if variant == "log":
            check((m.reg(0), m.reg(4)), (0x8F013A, 0), "unresolved diagnostic")
        else:
            check((m.reg(3), m.reg(4), m.reg(14)), (0, 0x35, 0x639B1225), "next get_tid")
            check(m.words(FACTORY+0xA4, 4), record, "retained pairs")
            check(m.words(0xF38112A0, 2), (0xFF000000, 2*1920*1080), "separate image setup")

    programmed = stop == 0x635DD200
    index_now = int(variant == "current")
    pair = record[index_now*2:index_now*2+2] if programmed else (0, 0)
    check(m.words(0xF3811320, 2), pair, "tap address and size")
    if programmed:
        retained = prior if variant != "repeat_key" else (16, 16)
        check((m.words(CURRENT, 2), m.words(PREVIOUS, 2), m.word(FRAME_KEY)),
              (current, retained, requested), "current and previous ratios")
        check(m.word(0xF3810038), 0x101*index_now, "core selector bits")
    if m.observed:
        events = m.accesses[cut:]
        check(overlaps(events, FRAME+0x948, 4)[:2],
              ([] if variant == "saved" else [(0x638F5392, FRAME+0x948, 4, requested)])
              + [(0x6391349C, FRAME+0x948, 4, None)], "frame count handoff")
        called = stop in (0x635DD4BC, 0x635DD200)
        check([r[:4] for r in m.visits[0x6392D794]], [(param, 1, PRIMARY, 3)] if called else [],
              "movie operands")
        reads = list(tap.descriptor_events(tap.Case(route="primary"), record, record))[-4:]
        check(overlaps(events, FRAME+0xF40, 16), reads if called else [], "primary tap reads")
        for other in (COPY, SNAPSHOT):
            check(overlaps(events, other+0xF40, 16), [], "unexpected copy access")
        control = FACTORY+0xA4
        access = [(0x63A19E94+4*i, control+4*i, 4, value) for i, value in enumerate(record)]
        selected = control + 8*index_now
        access.extend([(0x63A1A154, selected, 4, None), (0x63A1A158, selected+4, 4, None)])
        check(overlaps(events, control, 16), access if programmed else [], "pair stores and reload")
        for pc in (0x6392D7E2, 0x63A1B2FE):
            check([r[0] for r in m.visits[pc]], [0] if programmed else [], "setter and AIF status")
        check([r[2:4] for r in m.visits[0x63D709C4]], [pair] if programmed else [], "chosen pair")
        if programmed:
            check_history(events, requested, prior, current, variant == "repeat_key", pair[0])
            check([r[:2] for r in m.visits[0x6398E818]], [current, retained], "both ratio inputs")
            for pc, value in ((0x6392D7F8, CURRENT), (0x63920FC8, PREVIOUS),
                              (0x6398EF3A, index_now), (0x6398F0F4, int(variant == "prior"))):
                check([r[0] for r in m.visits[pc]], [value], f"selection at {pc:#x}")
        writes = [(pc, a-0xF3811300, n, v) for pc, a, n, v in overlaps(events, 0xF3811300, 128)
                  if v is not None]
        tap.check_channel(writes, *pair, not programmed)
    return {"task": hex(task), "param": hex(param), "counter": requested,
            "end": hex(stop), "programmed": programmed, "pair": pair if programmed else None,
            "ratios": [current, retained] if programmed else None}


def trials(rec):
    for i in range(len(WORKERS)):
        yield "worker", i, "saved"
        yield "worker", i, "decoy"
    yield "binding", None, "saved"
    if rec:
        for variant in ("relocated", "snapshot_psf", "held", "no_post"):
            yield "worker", 4, variant
        for variant in ("alias", "candidate4", "apply4", "split", "override"):
            yield "binding", None, variant
        for index in (1, 2):
            for variant in ("saved", "same", "dmm", "log", "advanced", "reloaded", "owner", "decoy",
                            "current", "prior", "repeat_key"):
                yield "movie", index, variant


def run_trial(m, table, tag, trial):
    kind, number, variant = trial
    rec = tag != "preview60"
    record = PAIR if rec else tap.EMPTY
    for slot in (FRAME+0xF40, COPY+0xF40, SUB+0x5AC, FACTORY+0xA4):
        check(m.words(slot, 4), record, f"saved record at {slot:#x}")
    check((m.word(PRIMARY+8), m.word(SECONDARY+8), m.word(PUBLISHED+8)),
          (FRAME+0x994, FRAME+0x994, SUB), "saved vectors")
    check((m.word(DIAGNOSTICS), m.byte(BANK_FLAG), m.word(PRIMARY+0xB0)),
          (3, 1, BANK+0x44+0xEB4*(tag == "rec60a")), "saved diagnostic and bank")
    if rec:
        check((m.word(0x6434C2A0), m.word(MANAGER+0x24), m.word(MANAGER+0x5C)),
              (PSF, PAIR[0], PAIR[2]), "saved backing addresses")
        for i in range(4):
            entry = m.word(MANAGER+4+i*4)
            plane = "yc"[i % 2]
            name = f"/usr/sabin/spica_musashi_mov_{plane}_tap_step{i//2+1}.bin".encode()+b"\0"
            check(bytes(m.vm.mem_read(m.word(entry+4), len(name))), name, "saved tap filename")
            check(m.words(entry+8, 2), ((0, 48000), (48000, 40000))[i % 2], "saved tap spans")
    if kind == "worker":
        result = worker(m, rec, table, number, variant)
    elif kind == "binding":
        result = binding(m, rec, variant)
    else:
        result = movie(m, number, variant)
    slot = m.words(SUB+0x5AC, 4)
    check(slot, DECOY if variant == "decoy" else
          ((DECOY[0], *PAIR[1:]) if variant == "owner" else record), "final snapshot")
    return {"result": result, "windows": len(m.windows), "other_state_sha256": m.digest(), "slot": slot}


def verify(dev: Path, run60: Path, *, stack_byte=0xA5):
    image, table, states = ensure_ready(dev, run60)
    results, starts = [], {}
    for tag, data in states.items():
        seen, baseline = {}, {}
        for trial in trials(tag != "preview60"):
            kind, number, variant = trial
            try:
                row = run_trial(Saved(image, data, True, seen, stack_byte), table, tag, trial)
                control = run_trial(Saved(image, data, False, None, stack_byte), table, tag, trial)
                check(row, control, "observer-free comparison")
                if variant in ("saved", "reloaded"):
                    baseline[kind, number] = row["other_state_sha256"]
                elif variant == "decoy":
                    check(row["other_state_sha256"], baseline[kind, number], "decoy changed other state")
            except Mismatch as exc:
                raise Mismatch(f"{tag} {trial}: {exc}") from exc
            results.append({"sample": tag, "trial": trial, **row})
        for pc, mode_width in seen.items():
            pos, width = pc-ORIL_BASE, mode_width[1]
            check(image[pos:pos+width], data[pos:pos+width], f"{tag} executed bytes at {pc:#x}")
            check(starts.setdefault(pc, mode_width), mode_width, "instruction mode and width")
    ensure_ready(dev, run60)
    return {"image_sha256": tap.IMAGE_SHA256, "psf_sha256": PSF_SHA256, "run60": RUN60,
            "python": platform.python_version(), "unicorn": uc.__version__, "stack_byte": stack_byte,
            "trials_per_profile": len(results), "windows_per_profile": sum(r["windows"] for r in results),
            "observed_starts": len(starts), "starts_sha256": sha256(json.dumps(sorted(starts.items())).encode()),
            "stops": dict(Counter(r["result"].get("end", "binding") for r in results)),
            "trials_sha256": sha256(json.dumps(results, sort_keys=True).encode()), "trials": results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dev", type=Path, help="extracted 0700_part_image/dev")
    parser.add_argument("run60", type=Path, help="private E8146 sample directory")
    args = parser.parse_args()
    try:
        report = verify(args.dev, args.run60)
    except (OSError, Mismatch) as exc:
        parser.error(str(exc))
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
