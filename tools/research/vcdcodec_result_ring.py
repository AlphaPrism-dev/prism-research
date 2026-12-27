"""Verify ILCE-6400 v2.00 late encoder diagnostics through the two result consumers.

Python joins the existing Unicorn IMG1, IMG2 and ARM harnesses. Each interface
receives only values produced by the preceding original code. Interrupt routing,
the post-startup result initializer and post-OS-call continuations are separate
CPU windows. There is no OS return, ready bit, physical device or video output.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import struct
from dataclasses import dataclass
from pathlib import Path

import unicorn as uc
from unicorn import arm_const as arm

from project_paths import PROJECT_ROOT
from tools.research import cxd_mips32_isa as cxd
from tools.research import vcdcodec_activation as va
from tools.research import vcdcodec_input_path as ip
from tools.research import vcdcodec_picture_opa as opa
from tools.research.vcdcodec_input_path import Mismatch, check, word
from tools.research.vcdcodec_picture_opa import require

ARM_MAIL = 0xF4004000
MIPS_MAIL = 0xBF044000
BOOT = 0x81221310
READY_RECORD = 1 << 29
CAPACITY = 256
SLOT = 64
ALLOCATE = 0x639BAB82
AFTER_ACK = 0x639BAD5E


def ensure_ready(dev: Path, captures: Path):
    av, kernel, vcd = va.pinned_images(dev)
    clips = opa.load_pairs(captures)
    for name, clip in clips.items():
        opa.channel_metrics(clip, name)
    return av, kernel, vcd, clips


def group_id(value):
    require(type(value) is int and value in (0, 1), "expected captured group 0 or 1")
    return value


def descriptor(origin, produced, consumed):
    """The last two pointers select the next write and the next unread record."""
    require(0 <= consumed <= produced and produced - consumed < CAPACITY, "unread interval")
    return (
        origin,
        SLOT * CAPACITY,
        origin + SLOT * CAPACITY,
        origin + SLOT * (produced % CAPACITY),
        origin + SLOT * (consumed % CAPACITY),
    )


def notice_io(group, ordinal):
    return 0x800E17CC, MIPS_MAIL + 48 + 4 * group_id(group), True, READY_RECORD | (ordinal % CAPACITY)


@dataclass(frozen=True)
class Diagnostic:
    ordinal: int
    packet: bytes
    record: bytes

    def verify(self, group):
        require(len(self.packet) == SLOT and len(self.record) == SLOT, "complete slot")
        op = self.packet[1]
        require(op in (0x1E, 0x1F), "unexpected diagnostic command")
        check("request channel", (self.packet[0], self.packet[4]), (group_id(group), group))
        kind = op - 0x1E
        picture = struct.unpack_from("<H", self.packet, 6)[0] if kind else 0
        check(
            "late diagnostic",
            self.record,
            struct.pack(
                "<4BHHBxH52x", group, group, kind, 1, 0x2000, self.ordinal & 0xFFFF, self.packet[5], picture
            ),
        )
        return self.record[:8] + struct.pack("<H54x", picture)


class ResultWriter(va.Receiver):
    """Follow rejected commands beyond the earlier reporter cut in E3600033."""

    in_report_trial = False

    def boundary(self, pc):
        if self.in_report_trial and pc == ip.REPORT:
            return False
        return super().boundary(pc)

    def _hook_code(self, cpu, pc, size, data):
        if pc == 0x800DF42C:
            self.relay = self.u32(self.reg(4) + 8), self.reg(5) & 0xFFFF
        if pc == ip.REPORT:
            self.report_args = self.reg(6), self.reg(7), self.reg(31)
        if pc == 0x800E2030:
            self.count_address = self.reg(4) + 4
        super()._hook_code(cpu, pc, size, data)

    def notify(self, packet):
        if packet[1] == 0x0D:
            # E3600031 stops before the load of 0xbf048000. This is the
            # independent callee at 0x800df474, using the observed relay.
            for ring in (17, 18, 20):
                self.call(0x800F7000, ring)
            self.bank = self.call(0x800E0BD0)
            check("startup receiver and tag", self.relay, (self.bank, 0x4C0))
            check("uninitialized result cursors", self.read(self.bank + 28, 80), bytes(80))
            self.call(
                0x800E0DB8,
                *self.relay,
                via=(0x800E196C, 0x800E0F38),
                expected_io=[(0x800E0F38, MIPS_MAIL + 0x104, True, BOOT)],
            )
            self.version = self.u32(MIPS_MAIL + 0x104)
            self.starts = tuple(self.local(word(self.clip.header, 28 + 8 * n)) for n in range(4))
            self.rings(0, 0, 0)
        super().notify(packet)

    def rings(self, group, produced, consumed):
        for lane, start in enumerate(self.starts):
            pair = (produced, consumed) if lane == group else (0, 0)
            check(
                "writer and reader",
                struct.unpack("<5I", self.read(self.bank + 28 + 20 * lane, 20)),
                descriptor(start, *pair),
            )

    def pending(self, group, state):
        check(
            "pending notification states",
            struct.unpack("<4I", self.read(self.bank, 16)),
            tuple(state if lane == group else 0 for lane in range(4)),
        )
        check(
            "pending INIT",
            (self.u32(self.manager), self.count(3), self.count(6), self.count(7), self.count(21)),
            (1, 0, 0, 1, 1),
        )

    def begin(self, clip, startup, origin, mask):
        self.relay = None
        self.startup_notice(clip, startup)
        self.prepare(clip, origin, mask)
        check("mailbox service", (self.u32(self.manager + 8), self.u32(self.bank + 16)), (self.bank, 1))
        self.rings(0, 0, 0)
        self.pending(clip.start[0], 0)
        return self.version

    def submit(self, packet, picture, produced, consumed):
        group = group_id(packet[0])
        if picture:
            self.stage_picture(picture)
        self.notify(packet)
        first = produced == consumed
        expected = [(0x800DC834, ip.ACK + 4 * group, True, opa.DOOR)]
        if first:
            expected.append(notice_io(group, produced))
        self.in_report_trial = True
        self.report_args = self.count_address = None
        try:
            self.call(
                0x800DAB90,
                self.manager - 4,
                end=opa.RELEASED,
                expected_io=expected,
                via=(
                    ip.DISPATCH,
                    0x800DC834,
                    ip.REPORT,
                    0x800E2030,
                    0x800E0F44,
                    0x800E0FEC,
                    0x800E1018,
                    0x800E1038,
                    0x800DE8E0,
                    0x8011B9E4,
                ),
            )
        finally:
            self.in_report_trial = False
        check("dispatcher input", self.received, (self.manager, packet))
        check("one late error", (self.path.count(ip.REPORT), self.report_args), (1, (1, 0x2000, 0x800DE8E0)))
        check(
            "channel counter",
            struct.unpack("<H", self.read(self.count_address, 2))[0],
            (produced + 1) & 0xFFFF,
        )
        self.rings(group, produced + 1, consumed)
        self.pending(group, 1 if first else 2)
        address = self.starts[group] + SLOT * (produced % CAPACITY)
        result = Diagnostic(produced, packet, self.read(address, SLOT))
        result.verify(group)
        return result

    def last_notice(self, group, ordinal):
        _, port, _, expected = notice_io(group, ordinal)
        value = self.u32(port)
        check("notification readback", value, expected)
        return value

    def consume(self, group, ack, last, produced):
        check("ARM acknowledgement", ack, opa.DOOR | (last % CAPACITY))
        self.mailbox_irq(4 + group, ack)
        more = last + 1 < produced
        self.call(
            0x800DAB90,
            self.manager - 4,
            end=opa.RELEASED,
            via=(0x800DB540, 0x800E12D8, 0x800E1404 if more else 0x800E1414, 0x8011B9E4),
            expected_io=[notice_io(group, produced - 1)] if more else [],
        )
        self.pending(group, int(more))
        self.rings(group, produced, last + 1)


def cursor(total):
    """Both firmware cursors start at 255 with phase zero."""
    require(type(total) is int and total >= 0, "result count")
    return (total - 1) % CAPACITY, ((total + CAPACITY - 1) // CAPACITY) & 1


class ResultReader(va.ArmMailbox):
    """Observe the original interrupt-side loop up to the OS allocation call."""

    def __init__(self, av, kernel, clip, *, watched):
        super().__init__(av, kernel, clip, watched=watched)
        self.group = group_id(clip.start[0])
        self.ports = []
        self.fill = b"\xa5" if watched else b"\x5a"
        self.cpu.mem_protect(va.BASE, 0xD000, uc.UC_PROT_READ)
        for page in (0x64495000, ARM_MAIL):
            self.cpu.mem_protect(page, 4096, uc.UC_PROT_READ | uc.UC_PROT_WRITE)
        capacity = word(clip.header, 20) >> 16
        self.run(0x639D2872, 0x639D2878, r6=capacity)
        check("ARM slot capacity", self.get(0x64385694), CAPACITY)
        if watched:
            self.cpu.hook_add(
                uc.UC_HOOK_MEM_READ | uc.UC_HOOK_MEM_WRITE, self.port, begin=0xF4000000, end=0xFFFFFFFF
            )

    def port(self, cpu, access, address, size, value, data):
        writing = access == uc.UC_MEM_WRITE
        self.ports.append(
            (
                cpu.reg_read(arm.UC_ARM_REG_PC),
                address,
                size,
                writing,
                value & 0xFFFFFFFF if writing else self.get(address),
            )
        )

    def check_ports(self, expected):
        if self.watched:
            check("ARM port sequence", self.ports, expected)
            self.ports.clear()

    def positions(self, announced, read):
        for lane in range(4):
            for address, phase, count in (
                (0x644951E7, 0x64370AF4, announced),
                (0x644951EB, 0x64370AE4, read),
            ):
                check(
                    "result cursor and phase",
                    (self.read(address + lane, 1)[0], self.get(phase + 4 * lane)),
                    cursor(count if lane == self.group else 0),
                )

    def request(self, group):
        sp = self.cpu.reg_read(arm.UC_ARM_REG_SP)
        check(
            "OS allocation operands",
            tuple(self.cpu.reg_read(i) for i in va.REG[:4]),
            (0x6800F3, sp + 4, 76, 1),
        )
        check(
            "original interrupt frame",
            (sp, self.get(sp), self.get(sp + 12), self.get(sp + 20)),
            (va.STACK - 24, va.STACK + 4, group, 0x639BAC95 if group == 255 else 0x639BAD47),
        )
        return self.read(va.STACK + 4, 76)

    def interrupt(self, selector, port, value):
        self.cpu.mem_write(port, va.pack(value))
        self.cpu.mem_write(va.STACK, self.fill * 160)
        # Enter at one iteration of the mask test. The status word is an
        # explicit input to the branch, never an assertion of IRQ delivery.
        bit = self.get(0x63E23E9C + selector)
        check("IRQ table bit", bit, 0x10 << (selector // 4))
        self.run(0x639BAC08, AFTER_ACK, r5=selector, r8=0x10 if selector == 16 else 0x100)
        self.check_ports([])
        check("unselected word stays pending", self.get(port), value)
        self.run(0x639BAC08, ALLOCATE, r5=selector, r8=bit)
        check("guest cleared word", self.get(port), 0)

    def boot(self, value):
        check("IMG1 startup store", value, BOOT)
        self.interrupt(16, ARM_MAIL + 0x104, value)
        self.check_ports(
            [(0x639D38F2, ARM_MAIL + 0x104, 4, False, value), (0x639D3946, ARM_MAIL + 0x104, 4, True, 0)]
        )
        msg = self.request(255)
        check("boot request", msg, struct.pack("<HHI4B64x", 0, 0x500, 76, 1, 0, 0, 255))
        self.positions(0, 0)
        return msg

    def stage(self, result):
        address = word(self.clip.header, 28 + 8 * self.group) + opa.ALIAS + SLOT * (result.ordinal % CAPACITY)
        self.cpu.mem_write(address, result.record)

    def drain(self, notice, records):
        group = self.group
        require(0 < len(records) < CAPACITY, "bounded result batch")
        first, last = records[0].ordinal, records[-1].ordinal
        check("one generation", [x.ordinal for x in records], list(range(first, last + 1)))
        check("announced slot", notice, READY_RECORD | (last % CAPACITY))
        self.positions(first, first)
        port = ARM_MAIL + 48 + group * 4
        self.interrupt(group * 4, port, notice)
        accesses = [
            (0x639D38CA + 10 * group, port, 4, False, notice),
            (0x639D391E + 10 * group, port, 4, True, 0),
        ]
        messages = []
        for item in records:
            accesses.extend([(0x639D367A, 0xF4000090, 4, False, va.BASE - opa.ALIAS)] * 4)
            self.check_ports(accesses)
            accesses = []
            msg = self.request(group)
            check(
                "ARM allocation body",
                msg,
                struct.pack("<HHI4B", 0, 0x500, 76, 0, 1, 0, group) + item.verify(group),
            )
            check("ARM translated record", self.read(va.STACK + 0x50, SLOT), msg[12:])
            messages.append(msg)
            self.positions(last + 1, item.ordinal + 1)
            index = self.cpu.reg_read(va.REG[6])
            check("result index", index, item.ordinal % CAPACITY)
            # Independent continuation from the saved group and index.
            # No OS call is executed and no service return is provided.
            frame = self.cpu.reg_read(arm.UC_ARM_REG_SP)
            entry_group = self.get(frame + 12)
            self.run(0x639BAD46, AFTER_ACK if item.ordinal == last else ALLOCATE, r4=entry_group, r6=index)
        ack_port = ARM_MAIL + 16 + 4 * group
        ack = self.get(ack_port)
        self.check_ports([(0x639D3974 + 14 * group, ack_port, 4, True, opa.DOOR | (last % CAPACITY))])
        check("ARM consumed index", ack, opa.DOOR | (last % CAPACITY))
        self.positions(last + 1, last + 1)
        return messages, ack


def digest(blocks):
    return hashlib.sha256(b"".join(blocks)).hexdigest()


def batch_lengths(count, defer):
    require(type(count) is int and 0 < count < CAPACITY, "one capture per batch")
    return [1, count - 1] if defer and count > 1 else [1] * count


def replay(writer, reader, clip, startup, *, origin, defer, rounds):
    """Feed the measured command order even after CREATE fails. No successful channel is implied."""
    group = group_id(clip.start[0])
    mask = 0x5A5A8000 if origin == clip.base else 0xA5A54000
    version = writer.begin(clip, startup, origin, mask)
    boot = reader.boot(version)
    records, requests, notices = [], [], []
    consumed = 0
    count = 1 + len(clip.pictures)

    def transfer(length):
        nonlocal consumed
        current = records[consumed : consumed + length]
        last = consumed + length - 1
        check("requested interval", len(current), length)
        notice = writer.last_notice(group, last)
        messages, ack = reader.drain(notice, current)
        requests.extend(messages)
        writer.consume(group, ack, last, len(records))
        consumed += length
        notices.append(va.pack(notice, ack))

    for repetition in range(rounds):
        commands = iter(opa.transactions(clip))
        check("original INIT", next(commands), (clip.init, None))
        for packet, pic in commands:
            if packet[1] in (0x1E, 0x1F):
                result = writer.submit(packet, pic, len(records), consumed)
                records.append(result)
                reader.stage(result)
                if not defer:
                    transfer(1)
            else:
                writer.receive(packet, 0 if packet[1] == 15 else 0x2000)
        if defer:
            for length in batch_lengths(count, True):
                transfer(length)
        check("batch consumed", (len(records), len(requests), consumed), ((repetition + 1) * count,) * 3)
    writer.pending(group, 0)
    require(writer.read(cxd.IMAGE_BASE, 0x19DD00) == writer.raw[:0x19DD00], "IMG1 code and tables")
    return {
        "group": group,
        "rounds": rounds,
        "messages": consumed,
        "notifications": len(notices),
        "ack_sha256": digest(notices),
        "boot_sha256": digest([boot]),
        "ring_sha256": digest(x.record for x in records),
        "requests_sha256": digest(requests),
        "last_slot": cursor(consumed)[0],
        "phase": cursor(consumed)[1],
    }


def compare(av, kernel, writer, clip, startup, rounds):
    """Compare immediate and deferred service at both origins, including hook-free ARM."""
    receipts = {}
    for origin in (clip.base, cxd.IMAGE_BASE):
        for defer in (False, True):
            reader = ResultReader(av, kernel, clip, watched=origin == clip.base)
            result = replay(writer, reader, clip, startup, origin=origin, defer=defer, rounds=rounds)
            key = "deferred" if defer else "immediate"
            if key in receipts:
                check("second origin and hook-free reader", result, receipts[key])
            receipts[key] = result
    signals = {}
    for key, report in receipts.items():
        signals[key] = {name: report.pop(name) for name in ("notifications", "ack_sha256")}
    check("same records and ARM requests", receipts["immediate"], receipts["deferred"])
    counts = tuple(signals[k]["notifications"] for k in ("immediate", "deferred"))
    check("schedule totals", counts, (rounds * (1 + len(clip.pictures)), rounds * 2))
    return receipts["immediate"] | signals


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dev", type=Path, default=ip.DEFAULT_DEV, help="stock ILCE-6400 v2.00 dev tree")
    parser.add_argument(
        "--captures",
        type=Path,
        default=PROJECT_ROOT / "artifacts/analysis/vcdcodec-picture",
        help="private archive containing all six pinned P72 and P73 sessions",
    )
    parser.add_argument("--reverse", action="store_true", help="verify the same sessions in reverse order")
    args = parser.parse_args()
    try:
        av, kernel, raw, clips = ensure_ready(args.dev, args.captures)
        va.unmapped_load(raw, 0x800E72D4, 0xBF048000)
        writer = ResultWriter(raw)
        startup = va.Mbp(raw).startup()
        results = {}
        order = reversed(clips) if args.reverse else clips
        for name in order:
            clip = clips[name]
            results[name] = compare(av, kernel, writer, clip, startup, 1)
        # Reuse the longest measured group-1 input to cross a ring boundary.
        # This is a separate scheduling control, never a seventh recording.
        rollover = compare(av, kernel, writer, clips["m73-hd-off"], startup, 2)
    except (
        Mismatch,
        OSError,
        KeyError,
        IndexError,
        TypeError,
        ValueError,
        struct.error,
        uc.UcError,
    ) as error:
        parser.error(str(error))
    print(
        json.dumps(
            {
                "captures": results,
                "repeat_m73_hd_off": rollover,
                "boot_word": hex(BOOT),
                "scope": "Independent startup, interrupt and OS boundaries. Pending INIT. No encoded output.",
            },
            sort_keys=True,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
