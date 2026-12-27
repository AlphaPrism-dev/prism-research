"""Replay original ARM mailbox reads from two paused guest snapshots (E1300031).

The caller authenticates the two 0xd000-byte files and the QEMU log. Only
the live generation of an observed 64-byte slot can supply a response.
The dispatcher stops before the message send. The final acknowledgement
routine runs independently and writes to local Unicorn memory only.
"""

from __future__ import annotations

import re
from collections import Counter

import unicorn as uc

from tools.research.avcam_imola_picture import (
    ALIAS,
    BASE,
    HEADER,
    OUTPUT,
    STACK,
    Encoder,
    Route,
    check,
    pack,
    sha,
    word,
)

CAPACITY = 256
SLOT_BYTES = 64
LOG = b"cxd90045.imola: "
RESULT = re.compile(rb"res_done core=([01]) idx=(\d+) type=0x([0-9a-f]{2}) slot=0x([0-9a-f]{8})")


def command_line(number, packet):
    """QEMU logs the first 48 bytes of each 64-byte command."""
    head = f"cmd #{number} core={packet[0]} op=0x{packet[1]:02x} pkt=[{packet[:8].hex(' ')}]"
    tail = "".join(f" w{i}=0x{word(packet, 8 + 4 * i):08x}" for i in range(10))
    return (head + tail).encode("ascii")


def result_entries(log, hits, retired, route):
    """Cross-check the commands, receive order, wrap and optional final event interleaving."""
    group = route.channel
    packets = [hits[k][0].data for k in ("init_packet", "create_packet", "start_packet")]
    n = len(hits["packet"])
    for picture, release in zip(hits["packet"], retired[:-2], strict=True):
        packets.extend((picture.data, release))
    packets.extend(retired[-2:])
    calls, entries, positions = [], [], []
    counters = Counter()
    held = False
    for line in log.splitlines():
        if not line.startswith(LOG):
            continue
        value = line[len(LOG) :]
        if value.startswith(b"cmd #"):
            check(not held and len(calls) < len(packets), "Extra command")
            packet = packets[len(calls)]
            check(value == command_line(len(calls) + 1, packet), f"Command log mismatch at {len(calls) + 1}")
            calls.append(len(entries))
        elif value.startswith(b"res_done"):
            match = RESULT.fullmatch(value)
            check(match is not None and not held, "Unexpected IMOLA result log")
            core, index = int(match[1]), int(match[2])
            kind, address = int(match[3], 16), int(match[4], 16)
            base = Route(core).command - ALIAS + SLOT_BYTES
            count = counters[core]
            check(index == count % CAPACITY and address == base + index * SLOT_BYTES, "Result slot and lap")
            entries.append((core, index, kind, address))
            positions.append(len(calls))
            counters[core] += 1
        elif value == b"VCD held after END":
            check(not held and len(calls) == len(packets), "Premature or duplicate shutdown")
            held = True
    check(held and len(calls) == 2 * n + 5, "Incomplete encoder shutdown")
    expected = [(0, 0x0E), (group, 0)] + [(group, k) for _ in range(n) for k in (1, 2)] + [(group, 3)]
    check([(g, k) for g, _, k, _ in entries] == expected, "Result types or channels")
    check(positions[:2] == [1, 3] and positions[-1] in (2 * n + 2, 2 * n + 3), "Initialization or stop order")
    for i in range(n):
        check(positions[2 + 2 * i : 4 + 2 * i] == [4 + 2 * i] * 2, f"Results outside picture {i}")
    return entries, positions[-1] == 2 * n + 2


def select_slots(entries, split, before, after):
    """Keep the original generation at each position. An uncovered lap fails the comparison."""
    check(0 < split < len(entries), "Bad result cut")
    seen = {}
    overlap = 0
    for end, image in ((split, before), (len(entries), after)):
        last = {addr: i for i, (_, _, _, addr) in enumerate(entries[:end])}
        for address, i in last.items():
            offset = address - BASE
            check(0 <= offset <= len(image) - SLOT_BYTES, "Mailbox extent")
            packet = image[offset : offset + SLOT_BYTES]
            group, _, kind, _ = entries[i]
            check((packet[0], packet[2]) == (group, kind), "Result slot header")
            if i in seen:
                check(seen[i] == packet, "Mismatched overlap in result ring")
                overlap += 1
            else:
                seen[i] = packet
    check(len(seen) == len(entries), "Unobserved result overwritten by a later lap")
    return [seen[i] for i in range(len(entries))], overlap


def decode(images, hits, route, entries, packets, header, watched):
    """Use the original index guard, two pointer conversions and interrupt-side copy."""
    cpu = Encoder(images, watched=watched, fill=0xA5 if watched else 0x5A, route=route)
    begin = cpu.windows
    start = BASE + ALIAS
    cpu.cpu.mem_protect(0x64385000, 4096, uc.UC_PROT_READ | uc.UC_PROT_WRITE)
    capacity = hits["bases"][0].reg(6)
    cpu.run(0x639D2872, 0x639D2878, r6=capacity)
    check(
        cpu.get(0x64385694) == capacity == CAPACITY and word(header, 20) == 0x01004004,
        "Response table dimensions",
    )
    for page in range(start, start + 0x9000, 4096):
        if page in (start, route.command & ~4095):
            cpu.cpu.mem_protect(page, 4096, uc.UC_PROT_READ)
        else:
            cpu.cpu.mem_map(page, 4096, uc.UC_PROT_READ)
    for i in (0, 1):
        check(word(header, 28 + i * 8) == Route(i).command - ALIAS + SLOT_BYTES, "Result table base")
    cpu.cpu.mem_write(HEADER, header)
    cpu.cpu.mem_write(OUTPUT, b"\xa5" * SLOT_BYTES)
    for i, args in enumerate(((4, 0, OUTPUT), (0, 256, OUTPUT), (0, 0, 0)), 1):
        code = cpu.run(0x639D2908, r0=args[0], r1=args[1], r2=args[2])
        check(
            code == 0x10003000 + i * 0x100 and cpu.data(OUTPUT, SLOT_BYTES) == b"\xa5" * SLOT_BYTES,
            "Invalid group, index or destination changed output",
        )
    results = []
    acknowledgements = []
    callbacks = 0
    for (group, index, kind, address), packet in zip(entries, packets, strict=True):
        cpu.cpu.mem_write(address + ALIAS, packet)
        cpu.cpu.mem_write(STACK, bytes([0xA5 if watched else 0x5A]) * 0xA0)
        outgoing = cpu.run(0x639BAD0A, 0x639BAD42, r4=group, r6=index)
        body = cpu.data(STACK + 16, SLOT_BYTES)
        check(outgoing == STACK + 4 and cpu.data(STACK + 0x50, SLOT_BYTES) == body, "Interrupt-side copy")
        check(body[:8] == packet[:8] and cpu.data(address + ALIAS, SLOT_BYTES) == packet, "Result header")
        if kind == 2:
            check(
                body == hits["type"][callbacks].data and word(body, 8) == callbacks,
                f"ARM result did not reach callback {callbacks} intact",
            )
            callbacks += 1
        results.append(body)
        port = 0xF4004010 + 4 * group
        cpu.put(0xF4004010, 0xA5A5A5A5, 0xA5A5A5A5)
        code = cpu.run(0x639D2C04, r0=group, r1=index)
        ack = cpu.get(port)
        check(
            code == 0 and ack == 0x80000000 | index and cpu.get(port ^ 4) == 0xA5A5A5A5,
            "Independent acknowledgement operand",
        )
        acknowledgements.append(pack(port, ack))
    check(callbacks == len(hits["type"]), "Missing bitstream response")
    return {
        "windows": cpu.windows - begin,
        "decoded_sha256": sha(b"".join(results)),
        "ack_operands_sha256": sha(b"".join(acknowledgements)),
        "callbacks": callbacks,
    }


def compare(images, hits, route, retired, log, window, boundary, active):
    entries, early = result_entries(log, hits, retired, route)
    check(
        type(boundary) is int and 0 < boundary < len(log) and log[boundary - 1 : boundary] == b"\n",
        "Result cut offset",
    )
    split = log.count(LOG + b"res_done ", 0, boundary)
    check(split == 2 + 2 * active, "Unexpected number of published results at the cut")
    pair = [window(tag, BASE, 0xD000) for tag in ("c1record", "c1after")]
    packets, overlap = select_slots(entries, split, *pair)
    header = hits["header"][0].data
    check(all(image[192:256] == header for image in pair), "Changed result directory")
    result = decode(images, hits, route, entries, packets, header, False)
    check(
        decode(images, hits, route, entries, packets, header, True) == result,
        "Result comparison changed under observation",
    )
    return {
        "responses": len(entries),
        "captured_before_stop": split,
        "overlap": overlap,
        "overwritten": len(entries) - len({addr for _, _, _, addr in entries}),
        "stop_before_release": early,
        "ring_sha256": sha(b"".join(packets)),
        **result,
    }
