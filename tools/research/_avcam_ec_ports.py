"""Private ILCE-6400 EC register fixtures for the E1300014 Unicorn harness.

Each transfer is tied to an instruction, width and direction. The caller
must explicitly request the frame experiment to install these fixtures.
"""
from __future__ import annotations

from dataclasses import dataclass

from unicorn import arm_const as arm

ADC, GPIO, PAIR, SYSV, EC, WINDOW, CLOCK = (
    0xF2406000, 0xF2910100, 0xF3020B80, 0xF3402000,
    0xF3C04100, 0xF3C08280, 0xF3C30000,
)
LATCH = SYSV + 0x3C
ALARM = CLOCK + 0x110
STATUS = CLOCK + 0xF4
DISABLED = 0x604F8D94
READS = {
    # pc -> allowed (address, width) pairs
    0x63D66A38: {(SYSV + off, 4) for off in (0x98, 0x94, 0x28, 0x10)},
    0x63A59092: {(ADC + 0x10, 2)}, 0x63A59024: {(ADC, 2)},
    0x63A5ADC0: {(GPIO, 4)}, 0x63D7A114: {(GPIO + 0x10, 4)}, 0x63D7A128: {(GPIO + 0x40, 4)},
    0x637634EA: {(STATUS, 4)}, 0x6376319E: {(CLOCK + 0xE0, 4)},
    0x63AFAC8A: {(EC, 4)}, 0x63AFAC9A: {(EC, 4)},
    0x63AFACCA: {(EC + 4, 4)}, 0x63AFACDA: {(EC + 4, 4)},
    0x63AFACFC: {(EC + 8, 4)}, 0x63AFAD10: {(EC + 8, 4)},
    0x639F04CC: {(LATCH, 4)}, 0x60123670: {(DISABLED, 4)},
}
WRITES = {
    0x63A5901E: (ADC, 2),
    0x6383B344: (WINDOW, 4), 0x6383B34A: (WINDOW + 4, 4),
    0x6383B350: (WINDOW + 12, 4), 0x6383B356: (WINDOW + 8, 4),
    0x6376346A: (ALARM, 4), 0x637634F6: (CLOCK + 0xFC, 4),
    0x63AFAC90: (EC, 4), 0x63AFACA0: (EC, 4),
    0x63AFACD0: (EC + 4, 4), 0x63AFACE0: (EC + 4, 4),
    0x63AFAD02: (EC + 8, 4), 0x63AFAD16: (EC + 8, 4),
    0x63775DFA: (PAIR + 4, 4), 0x63775E22: (PAIR + 8, 4),
    0x639F04C6: (LATCH, 4),
}
for _slot in (0, 1, 2, 3, 5):
    WRITES[0x637633DA + 12 * _slot] = (ALARM + 8 * _slot + 4, 4)
    WRITES[0x637633DE + 12 * _slot] = (ALARM + 8 * _slot, 4)


@dataclass(frozen=True)
class Pins:
    """Declared CPU inputs. None of these is a live peripheral or an event scheduler."""

    field_bits: int = 0
    line: int = 0x9B
    status: int = 1
    adc: int = 0x80
    gpio_direction: int = 0
    gpio_level: int = 0x32
    pending: int = 1
    seed: int = 0x5AD04003
    timer: int = 0x456789
    delta: int = 0


class Ports:
    def __init__(self, pins: Pins, frame: int, limit: int):
        self.events = []
        self.history = []
        self.failure = None
        self.values = {
            SYSV + 0x98: frame, SYSV + 0x94: pins.line, SYSV + 0x28: pins.field_bits,
            SYSV + 0x10: pins.status, ADC + 0x10: pins.adc, GPIO: pins.gpio_direction,
            GPIO + 0x10: pins.gpio_level, GPIO + 0x40: pins.gpio_level, STATUS: pins.pending,
            CLOCK + 0xE0: (limit + pins.delta) & 0xFFFFFFFF, DISABLED: 0,
            **{EC + off: pins.seed + off // 4 for off in (0, 4, 8)},
        }
        if any(not 0 <= v <= 0xFFFFFFFF for v in self.values.values()) or pins.adc > 0xFFFF:
            raise ValueError("Invalid EC register input")

    def install(self, vm):
        for page in {va & ~4095 for va in (ADC, GPIO, PAIR, SYSV, EC, WINDOW, CLOCK, DISABLED)}:
            vm.mmio_map(page, 4096, self.read, page, self.write, page)

    def begin_window(self):
        """Retain the previous window even when a single worker has multiple entries."""
        self.history.extend(self.events)
        self.events.clear()

    def all_events(self):
        return self.history + self.events

    def transfer(self, pc: int, address: int, size: int, value: int | None):
        if value is None:
            if (address, size) not in READS.get(pc, ()) or address not in self.values:
                raise ValueError(f"Undeclared read {address:#x}/{size} at {pc:#x}")
            result = self.values[address]
            self.events.append((pc, "R", address, size, result))
            return result
        if WRITES.get(pc) != (address, size) or not 0 <= value < 1 << (size * 8):
            raise ValueError(f"Undeclared write {address:#x}/{size} = {value:#x} at {pc:#x}")
        if address in (ADC, LATCH, EC, EC + 4, EC + 8):
            self.values[address] = value
        self.events.append((pc, "W", address, size, value))

    def read(self, vm, offset, width, page):
        try:
            return self.transfer(vm.reg_read(arm.UC_ARM_REG_PC), page + offset, width, None)
        except ValueError as error:
            self.failure = error
            vm.emu_stop()
            return 0xDEADBEEF  # Required callback result after the stop. The caller rejects the run.

    def write(self, vm, offset, width, value, page):
        try:
            self.transfer(vm.reg_read(arm.UC_ARM_REG_PC), page + offset, width, value)
        except ValueError as error:
            self.failure = error
            vm.emu_stop()
