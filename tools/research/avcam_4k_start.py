"""Replay the ILCE-6400 v2.00 SYSV field check and movie start timing (E1300024).

Python connects the existing avcam_leaf_specs image gate and Unicorn ARM hooks.
The experiments are independent. None delivers a device event.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import struct
from typing import NamedTuple

import unicorn as uc
from unicorn import arm_const as arm

from project_paths import PROJECT_ROOT
from tools.research import avcam_leaf_specs as stock

DEFAULT_IMAGE = (PROJECT_ROOT / "firmware/extracted_Update_ILCE6400V200/firmware.tar_unpacked"
                 / "0700_part_image/dev/nflasha3_unpacked/av-cam.bin")
SYSV, SHADOW = 0xF3402000, 0x641B08F4
RAM, STACK, RETURN = 0x20000000, 0x2002F000, 0x21000000
FIELD, SERVICE = RAM + 0x100, RAM + 0x200
NOTIFIER, FACTORY = SERVICE + 0x470, SERVICE + 0x49C
TIMING, CODEC, PROCESSOR, OWNER = RAM + 0x1000, RAM + 0x2000, RAM + 0x3000, RAM + 0x4000
INPUT, TCUB = RAM + 0x5000, RAM + 0x8000
YC, AUDIO = INPUT + 8, INPUT + 0x1838
VIDEO_SM, AUDIO_SM = RAM + 0x9000, RAM + 0xA000
RUN_LOG, MEDIATOR_LOG, ATTR = RAM + 0xB000, RAM + 0xB100, RAM + 0xB200
REJECTOR, MODE, REJECT_FLAG, PAYLOAD = RAM + 0xB300, RAM + 0xB400, RAM + 0xB500, RAM + 0xB600
COMMIT_CALL, COMMIT_RETURN, AFTER_CLEAR = 0x63C85162, 0x63C85164, 0x636E4268


class Profile(NamedTuple):
    movie: int
    current: int
    raw_pin: int
    add1: int
    add2: int
    transport: int

    @property
    def pin(self):
        return self.raw_pin - 1 + self.add1 + self.add2


# Incoming values at 0x63c5763c and after the SYSV clock read. See the run table.
PROFILES = {
    "d24": Profile(24, 0x238, 0x235, 2, 0, 0x239),
    "e24": Profile(24, 0x31C, 0x315, 4, 0, 0x31B),
    "d30": Profile(30, 0x2F4, 0x2ED, 2, 2, 0x2F3),
}


def ensure_ready(image: Path = DEFAULT_IMAGE) -> bytes:
    if not image.is_file():
        raise FileNotFoundError(
            f"Missing ILCE-6400 v2.00 av-cam.bin at {image}. Run "
            f"'python -m tools.research.unpack_firmware firmware/Update_ILCE6400V200.exe' and use {DEFAULT_IMAGE}."
        )
    if image.stat().st_size != stock.IMAGE_SIZE:
        raise ValueError(f"{image} must contain exactly {stock.IMAGE_SIZE} bytes")
    if uc.__version__ != "2.1.4":
        raise RuntimeError("Install Unicorn 2.1.4 with 'python -m pip install -r requirements.txt'.")
    try:
        return stock.load_image(image)
    except SystemExit as exc:
        raise ValueError(str(exc)) from exc


def check(actual, expected, what):
    if actual != expected:
        raise ValueError(f"{what}: got {actual}, expected {expected}")


class Replay:
    """Read-only code, writable shadow page, private callers and a passive SYSV page."""

    def __init__(self, image: Path):
        data = ensure_ready(image)
        vm = self.vm = uc.Uc(uc.UC_ARCH_ARM, uc.UC_MODE_ARM)
        vm.ctl_set_cpu_model(arm.UC_CPU_ARM_CORTEX_A9)
        vm.mem_map(stock.BASE, (len(data) + 4095) & ~4095, uc.UC_PROT_READ)
        vm.mem_write(stock.BASE, data)
        vm.mem_protect(stock.BASE, 0x63DD6000 - stock.BASE, uc.UC_PROT_READ | uc.UC_PROT_EXEC)
        vm.mem_protect(SHADOW & ~4095, 4096, uc.UC_PROT_READ | uc.UC_PROT_WRITE)
        vm.mem_map(SYSV, 4096, uc.UC_PROT_READ)
        vm.mem_map(RAM, 0x30000, uc.UC_PROT_READ | uc.UC_PROT_WRITE)
        self.put(0x64386FAC, 1)  # Initialized logger with quiet levels (E2350).
        self.initial = vm.context_save()
        self.reads = []
        vm.hook_add(uc.UC_HOOK_MEM_READ, self.observe, begin=SYSV, end=SYSV + 4095)
        self.commit_calls = 0
        for pc in (COMMIT_CALL, AFTER_CLEAR):
            vm.hook_add(uc.UC_HOOK_CODE, self.observe_commit, begin=pc, end=pc)

    def observe(self, _vm, _access, address, size, _value, _user):
        self.reads.append((address - SYSV, size))

    def observe_commit(self, vm, pc, _size, _user):
        if pc == COMMIT_CALL:
            self.commit_calls += 1
        else:
            vm.emu_stop()  # Pending byte cleared, before publication to another object.

    def put(self, address, value, size=4):
        self.vm.mem_write(address, value.to_bytes(size, "little"))

    def word(self, address, size=4):
        return int.from_bytes(self.vm.mem_read(address, size), "little")

    def reg(self, index):
        return self.vm.reg_read(arm.UC_ARM_REG_R0 + index)

    def call(self, pc, *registers, end=RETURN, sp=STACK):
        vm = self.vm
        vm.context_restore(self.initial)
        vm.reg_write(arm.UC_ARM_REG_SP, sp)
        vm.reg_write(arm.UC_ARM_REG_LR, RETURN | 1)
        for i, value in enumerate(registers):
            vm.reg_write(arm.UC_ARM_REG_R0 + i, value)
        vm.emu_start(pc | 1, end, count=12_000)
        actual = vm.reg_read(arm.UC_ARM_REG_PC)
        if end == COMMIT_RETURN and actual == AFTER_CLEAR:
            return self.reg(0)
        check(actual, end, f"exit from {pc:#x}")
        if end == RETURN:
            check(vm.reg_read(arm.UC_ARM_REG_SP), sp, f"stack after {pc:#x}")
        return self.reg(0)

    def field(self, status: int, rate: int):
        """Stop after the first pending-byte clear or at the proxy epilogue."""
        self.vm.mem_write(RAM, bytes(0x30000))
        self.put(SYSV + 0x28, status)
        self.put(SYSV + 0x98, 0x238)
        self.put(SHADOW + 8, 0xCAFE, 2)
        self.reads.clear()
        self.call(0x63D6749A, STACK + 4)
        # Separate store/load windows between the original lock and unlock calls.
        self.call(0x636D8954, end=0x636D896E)
        self.call(0x636D8A2C, end=0x636D8A4A)
        self.call(0x636D8A4E, 0, 0, 0, 0, STACK + 6, FIELD + 0x24, FIELD + 0x28,
                  FIELD + 0x2C, end=0x636D8A62)
        first = self.call(0x636EA2E6, end=0x636EA2F0)
        self.call(0x63C83744, FIELD, first)
        delay = self.call(0x63C8C436)
        self.call(0x63C83710, FIELD, delay)
        tb = self.call(0x63C83706, FIELD)
        vfc = self.call(0x63C7FEF2, self.word(FIELD + 0x28), delay)
        self.call(0x63C8C6AC, FIELD, vfc, 0xFFFFFFFF, tb)
        # F01 starts at 30 Hz. Decode the message selector and let the
        # notifier set the pending byte. The original factory picks the proxy.
        self.put(NOTIFIER + 4, 0x644EE714)
        self.put(NOTIFIER + 0x10, 30)
        self.put(FACTORY + 0x0C, 0x644EE830)
        self.put(FACTORY + 0x24, 0x644EE890)
        decoded = self.call(0x636ED0B8, {24: 2, 30: 0}[rate])
        self.call(0x63C88334, NOTIFIER, decoded)
        pending = self.word(NOTIFIER + 0x14, 1)
        proxy = self.call(0x63C960D6, SERVICE)
        check((self.word(NOTIFIER + 0x10), pending), (rate, int(rate != 30)), "rate request")
        check(self.word(self.word(proxy)), 0x63C8514D, "proxy entry")
        self.commit_calls = 0
        self.call(0x63C8514C, proxy, FIELD, end=COMMIT_RETURN)
        remaining = self.word(NOTIFIER + 0x14, 1)
        bit = self.word(SHADOW + 8, 2)
        check(self.reads, [(v, 4) for v in (0x98, 0x94, 0x98, 0x28, 0x10)], "SYSV loads")
        check((bit, first, delay, self.word(FIELD), self.word(FIELD + 4), self.commit_calls, remaining),
              ((status >> 1) & 1, 1 - bit, 2, 0x23A, 1 - bit, bit, pending * (1 - bit)), "field path")
        return dict(status=hex(status), rate=rate, bit1=bit, tb=tb,
                    commit_call=bool(self.commit_calls), pending_before=pending, pending_after=remaining)

    def mediator(self, reject: int):
        """A separate possible consumer of the rate. The live reject byte is unknown."""
        self.vm.mem_write(RAM, bytes(0x30000))
        # TCRunModeChangeRejector, PresetTCRecRunMode (one mode-2 fixture),
        # TCRunModeChangeMediatorImpl and TCRunAttribute, respectively.
        for addr, value in (
            (REJECTOR, 0x644EE388), (REJECTOR + 8, MODE), (REJECTOR + 12, REJECT_FLAG),
            (REJECT_FLAG, reject), (MODE, 0x644ED6A8), (MODE + 4, 2),
            (SERVICE + 16, 0x644ED218), (SERVICE + 24, ATTR),
            (ATTR, 0x644EE6D8), (ATTR + 16, 30),
        ):
            self.put(addr, value)
        self.call(0x636E2FFC, RUN_LOG, REJECTOR)
        self.call(0x636E3D54, MEDIATOR_LOG, SERVICE + 16)
        check(self.call(0x63C87976, REJECTOR), 2, "mode query")
        self.put(PAYLOAD, self.call(0x636ED0B8, 2))
        # From the call site after diagnostics to the rejected return or
        # the first store's continuation, before any follow-up mode work.
        self.call(0x63C870DE, 0, 0, 0, 0, PAYLOAD, RUN_LOG, MEDIATOR_LOG,
                  end=0x63C870EA if reject else 0x63C87BDA)
        attribute = self.call(0x63C80280, SERVICE)
        rate = self.call(0x63C7F8E2, attribute)
        check((attribute, rate), (ATTR, 30 if reject else 24), "applied rate")
        return dict(reject=reject, initial=30, requested=self.word(PAYLOAD), applied=rate)

    def timing(self, profile: Profile, rate: int, tc: int, top: int):
        """The FIFO rate and post-clock operands are fixtures, independent of field()."""
        vm = self.vm
        vm.mem_write(RAM, bytes(0x30000))
        vm.mem_write(STACK - 0x5000, b"\xA7" * 0x5800)
        # Caller after filling the timecode. Carry the resulting 92 bytes through
        # the original payload copy into the YC cache at +0xd4.
        self.put(TCUB + 0x14 + 8, tc, 1)
        self.put(STACK + 0x30, rate)
        self.put(TCUB + 0x14 + 0x3C, 0xDEADBEEF)
        self.call(0x63C91C14, 0, 0, 0, 0, TCUB + 0x14, end=0x63C91C26)
        self.call(0x63D86B16, TCUB, YC + 0xD4)
        phase = self.word(YC + 0x110)

        # Both inputs have received a pin. No work is queued. The two state
        # machines use their own original transition tables.
        for obj, offset, sm in ((YC, 0x10, VIDEO_SM), (AUDIO, 0xC, AUDIO_SM)):
            self.put(obj, OWNER)
            self.put(obj + offset, sm)
            self.put(sm, sm + 0x100)
            self.put(sm + 0x100, obj)
            self.put(sm + 0x104, 2)
        for addr, value in (
            (TIMING + 4, OWNER), (TIMING + 12, CODEC), (TIMING + 16, INPUT),
            (TIMING + 0x248, PROCESSOR), (PROCESSOR + 4, OWNER),
            (PROCESSOR, {24: 0x644E67D8, 30: 0x644E6800}[profile.movie]),
            (OWNER, OWNER + 0x100), (INPUT + 4, OWNER), (YC + 0x70, 1),
            (YC + 0xB0, 1), (YC + 0xD0, 1), (YC + 0xB4, profile.raw_pin),
            (YC + 0xBC, profile.transport), (YC + 0x24, 0xDEADBEEF),
            (YC + 0x28, 0xDEADBEEF), (AUDIO + 0x10, 0xDEADBEEF),
        ):
            self.put(addr, value)
        self.put(YC + 0x84, profile.add1, 1)
        self.put(YC + 0x85, profile.add2, 1)
        self.put(YC + 0xA6, 2, 1)
        self.call(0x6369FCB8, TIMING, end=0x63C5763C)
        params, result, handler = (self.reg(i) for i in (1, 2, 3))
        check((self.word(params + 0x74), self.word(params + 12)), (phase, 1), "timing inputs")

        # The SYSV accessor uses OS locking. Exercise the arithmetic from
        # the first instruction after the read on a separate private stack.
        sp = STACK - 0x1000
        if handler == 0x6369BFA1:
            self.call(0x63D5B198, sp + 0x20, profile.current, top, 0)
            self.call(0x6369BFB6, 0, 0, 0, 0, PROCESSOR, params, 0, 0, result, sp=sp, end=0x6369C0F4)
        else:
            check(handler, 0x6369C555, "30p timing handler")
            self.call(0x63D5B198, sp + 0x18, profile.current, top, 0)
            self.call(0x6369C568, 0, 0, 0, 0, PROCESSOR, params, result, sp=sp, end=0x6369C5D2)
        words = struct.unpack("<III", vm.mem_read(result, 12))
        check(words[1], 0, "subframe")
        check(vm.mem_read(PROCESSOR + 8, 12), vm.mem_read(result, 12), "timing copy")
        self.call(0x6369FC0C, TIMING, result, sp=STACK - 0x2000, end=0x63678DBC)
        target = self.word(YC + 0x24)
        check((target, self.word(YC + 0x28), self.word(AUDIO + 0x10)),
              (words[0], 0, words[0]), "YC and audio targets")
        check((self.word(VIDEO_SM + 0x104), self.word(AUDIO_SM + 0x104)), (3, 3), "STARTING")
        matches = []
        for i in range(1, 13):
            incoming = profile.pin + 2 * i
            if self.call(0x63C3D2D0, YC, incoming, 0):
                matches.append(i)
        check(matches, [i for i in range(1, 13) if profile.pin + 2 * i == target], "judge_start")
        check(self.word(YC + 0x24), 0xFFFFFFFF if matches else target, "retained target")
        check(phase, ((tc + ((tc & 0x30) >> 3)) & 3) if rate == 24 else 4, "ABCD phase")
        return dict(rate=rate, tc=hex(tc), top=top, phase=phase, start=hex(words[2]),
                    target=hex(target), match=matches[0] if matches else None)


def replay(image: Path):
    guest = Replay(image)
    # Check the converter separately, including the timecode tens bits.
    # These four rate codes are the branches in the filler factory at 0x63c91b64.
    for rate in (24, 25, 30, 0xE0):
        for tc in range(256):
            phase = guest.call(0x636F2148, TCUB, tc, rate)
            decimal = 10 * ((tc >> 4) & 3) + (tc & 15)
            check(phase, decimal % 4 if rate == 24 else 4, "timecode byte")
    fields = [guest.field(word, rate) for rate in (24, 30)
              for word in (*range(8), 0x70002, 0x70007)]
    mediator = [guest.mediator(reject) for reject in (0, 1)]
    timings = {name: [guest.timing(profile, rate, tc, top) for top in (0, 1)
                      for rate in (30, 24) for tc in range(0x40, 0x44)]
               for name, profile in PROFILES.items()}
    for name, expected in (("d24", ("0xffffff", "0x0", None)), ("e24", ("0xffffff", "0x0", None)),
                           ("d30", ("0x2f9", "0x2fa", 5))):
        observed = timings[name][0]
        check((observed["start"], observed["target"], observed["match"]), expected, name)
    return dict(image=stock.IMAGE_SHA256, fields=fields, mediator=mediator, timings=timings)


# E1300025. The final three columns are the start, the common YC/audio
# target and the one-based matching input in the uninterrupted trace.
FIELD_RUNS = {
    "f2-even": (Profile(24, 0x244, 0x241, 2, 0, 0x245), 24, 0, 1, 0x24A, 0x24A, 4),
    "f3-odd": (Profile(24, 0x254, 0x251, 2, 0, 0x255), 24, 0, 0, 0x259, 0x25A, 4),
    "f6-even100": (Profile(24, 0x332, 0x32F, 2, 0, 0x333), 24, 0, 1, 0x338, 0x338, 4),
    "f9b-final-even": (Profile(24, 0x2C7, 0x2C3, 2, 0, 0x2C7), 24, 0, 0, 0x2CC, 0x2CC, 4),
    "f10-odd": (Profile(24, 0x375, 0x36D, 4, 2, 0x375), 24, 0, 1, 0x381, 0x382, 8),
    "f11-off": (Profile(24, 0x2C5, 0x2C1, 2, 0, 0x2C5), 30, 0x40, 0, 0x2D0, 0x2D0, 7),
    "f12-off-rep": (Profile(24, 0x2BF, 0x2BB, 2, 0, 0x2BF), 30, 0x40, 0, 0x2C8, 0x2C8, 6),
}


def field_trials(image: Path):
    """Keep the original E1300024 output stable. Change one operand per control."""
    guest = Replay(image)
    trials = {}
    for label, (profile, rate, tc, top, start, target, match) in FIELD_RUNS.items():
        actual = guest.timing(profile, rate, tc, top)
        check((actual["start"], actual["target"], actual["match"]),
              (hex(start), hex(target), match), label)
        flip = guest.timing(profile, rate, tc, 1 - top)
        prior = guest.timing(profile._replace(current=profile.current - 1), rate, tc, top)
        if rate == 30:
            for other in (flip, prior):
                check((other["start"], other["target"], other["match"]),
                      ("0xffffff", "0x0", None), label + " parity control")
        trials[label] = dict(observed=actual, flip_top=flip, prior_counter=prior)
    return dict(image=stock.IMAGE_SHA256, trials=trials)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", nargs="?", type=Path, default=DEFAULT_IMAGE)
    parser.add_argument("--field-trials", action="store_true",
                        help="replay the seven E1300025 starts and their separate parity controls")
    args = parser.parse_args(argv)
    try:
        run = field_trials if args.field_trials else replay
        print(json.dumps(run(args.image), indent=2, sort_keys=True))
    except (ValueError, OSError, RuntimeError, uc.UcError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
