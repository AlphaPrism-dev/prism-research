"""E1300016. Additional memory and peripheral contracts for the Python Unicorn harness."""
from __future__ import annotations

from pathlib import Path
from struct import unpack_from

import unicorn as uc
from unicorn import arm_const as arm

from tools.research import _avcam_ec_events as events
from tools.research._avcam_ec_kernel import (
    DATA, FLAGS, GOT, NEXT_SERVICES, ORIL_BASE, SEM, SERVICES, TIMING, Inputs, Machine, check, kernel_inputs, stock,
)
from tools.research._avcam_ec_ports import ADC, ALARM, CLOCK, STATUS, Pins, Ports
from tools.research._avcam_ec_witness import PLANE, QUEUE_JOB, Cut

RECEIVE, EXIT = 0x6394002C, 0x63940076
SHARED = 0x62E70610
SHADOW = 0x64331B00
KEMCO = "5f9573148e6dc71d9ddf8f64de1311e6241a411eaba110288ae83f5cc02d50ca"
RESERVATIONS = ((0x14000000, 704), (0x80000000, 14), (0x80E00000, 242))
EXTRA_PAGES = (
    0x640A8, 0x640D2, 0x641E2, 0x641EB, 0x641F3, 0x64294, 0x64295, 0x64296, 0x6429E,
    0x642DF, 0x642E4, 0x642F3, 0x64309, 0x64331, 0x64332, 0x64334, 0x6433E, 0x64355,
    0x64356, 0x64357, 0x64358, 0x64363, 0x643B2, 0x643B4, 0x643D0, 0x643D3, 0x643D7,
    0x643E0, 0x643E1, 0x643E3, 0x643E5, 0x643E8, 0x643E9, 0x643EA, 0x643F0, 0x643F1,
    0x643F5, 0x643F6, 0x64409, 0x64410, 0x64414, 0x6442D, 0x64441, 0x64443, 0x64446,
    0x64447, 0x64448, 0x64455, 0x64483, 0x64486, 0x64491, 0x6449B, 0x6449D, 0x64531,
    0x64532, 0x64563,
)

# The 32 DFE getters are not at a fixed instruction stride. Four use
# two ADDs instead of the usual indexed load. These are the load PCs.
DFE = (
    0x637888CA, 0x637888D6, 0x637888EA, 0x637888F6, 0x6378890A, 0x63788916, 0x63CDBFC8, 0x6378892A,
    0x6378893E, 0x6378894A, 0x6378895E, 0x6378896A, 0x6378897E, 0x6378898A, 0x63CDBFD4, 0x6378899E,
    0x637889B2, 0x637889BE, 0x637889D2, 0x637889DE, 0x637889F2, 0x637889FE, 0x63CDBFE0, 0x63788A12,
    0x63788A26, 0x63788A32, 0x63788A46, 0x63788A52, 0x63788A66, 0x63788A72, 0x63CDBFEC, 0x63788A86,
)
ZERO_WORDS = {
    **{pc: 0xFC0A3A48 + 4 * i for i, pc in enumerate(DFE)},
    **{0x63CC8328 + 12 * i: 0xF3003538 + 4 * i for i in range(3)},
    **{0x63CC834C + 12 * i: 0xF3003544 + 4 * (i // 2) for i in range(12)},
    0x63CBF6CC: 0xF3003300, 0x63779302: 0xF30310B8,
    0x63CC6736: 0xF3015B80, 0x63CC6746: 0xF3015B84, 0x63CC6766: 0xF3015B8C,
    0x63CC6776: 0xF3015B90, 0x63CC6786: 0xF3015B94, 0x63CC6792: 0xF3015B98,
    0x63CC67A2: 0xF3015B9C, 0x63CC67B2: 0xF3015BA0, 0x63CC67BE: 0xF3015BA4,
}
STORES = {
    (0x63763474, ALARM + 8): (0,),
    (0x637776FA, 0xF302154C): (0x2000001,),
    (0x6377771E, 0xF3021550): (0x2000200,),
    (0x6377772A, 0xF3021554): (0x200,),
    (0x63778E0A, 0xF3031098): (0x1679E100, 0x1679E180),
    (0x63778E0A, 0xF303109C): (0x1679E280,),
}


class NextPorts(Ports):
    """Local observations only. A matching write records CPU intent without running DMA."""

    def install(self, vm):
        super().install(vm)
        for page in (0xF3003000, 0xF3015000, 0xF3021000, 0xF3031000, 0xFC0A3000):
            vm.mmio_map(page, 4096, self.read, page, self.write, page)

    def transfer(self, pc, address, size, value):
        if value is None:
            if pc == 0x63A590AA and size == 2 and address - ADC in (0x14, 0x18, 0x1C, 0x20):
                result = 0x3FF
            elif size == 4 and ZERO_WORDS.get(pc) == address:
                result = 0
            else:
                return super().transfer(pc, address, size, value)
            self.events.append((pc, "R", address, size, result))
            return result
        if size == 4 and value in STORES.get((pc, address), ()):
            self.events.append((pc, "W", address, size, value))
            return
        return super().transfer(pc, address, size, value)


def firmware(dev: Path):
    image = kernel_inputs(dev, next_frame=True)
    path = dev.parents[1] / "0800_appli/setting/kemco.txt"
    if not path.is_file():
        raise FileNotFoundError(f"Missing {path}. Run python -m tools.research.unpack_firmware "
                                "firmware/Update_ILCE6400V200.exe and pass its 0700_part_image/dev")
    raw = stock.checked_input(path, KEMCO)
    for start, size in RESERVATIONS:
        check(f"memrsv={size}M@{start:#x}:uc".encode() in raw, True, "noncached reservation")
    return image


def boot_objects(data: bytes, image: bytes):
    """Install the packaged SEM and FLG definitions before their original CRE_* calls."""
    check(len(data), GOT - DATA, "snapshot extent")
    buf = bytearray(data)
    for address, size in ((SEM, 50 * 36), (FLAGS, 36 * 32)):
        off = address - ORIL_BASE
        buf[address - DATA:address - DATA + size] = image[off:off + size]
    check(len(buf), len(data), "object definition extent")
    return bytes(buf)


def external_access(pc, address, size, next_sample):
    if (pc, address, size) == (0x63860BC0, SHARED, 1):
        return "shared"
    if (0 <= next_sample < 1320 and
            (pc, address, size) == (0x63BABE12, PLANE + 2 * next_sample, 2)):
        return "sample"
    raise ValueError(f"Unexpected external load at {pc:#x}, {address:#x}/{size}, index {next_sample}")


class NextMachine(Machine):
    """Only this trial adds the worker receiver, the external data guards and timer 1."""

    port_type = NextPorts

    def __init__(self, dev: Path, image: bytes, cut: Cut, *, original_objects=False):
        buf = cut.data if original_objects else boot_objects(cut.data, image)
        inputs = Inputs(dev, dev, image, {cut.role: buf})
        pins = Pins(field_bits=unpack_from("<I", buf, TIMING + 12 - DATA)[0], adc=0)
        super().__init__(inputs, cut.role, pins, observed=False, packaged=not original_objects,
                         tail=0xA5A5, peripherals=False)
        self.ports = self.port_type(pins, self.frame, self.limit)
        self.ports.install(self.vm)
        self.shared_reads = 0
        self.samples = 0
        check(len(cut.grid), 44 * 30 * 2, "statistics extent")
        for address, payload in ((SHARED, bytes([cut.shared])), (PLANE, cut.grid)):
            page = address & ~4095
            self.vm.mem_map(page, 4096, uc.UC_PROT_READ)
            self.vm.mem_write(page, b"\xA7" * 4096)
            self.vm.mem_write(address, payload)
            self.hook(uc.UC_HOOK_MEM_READ, self._external, page, page + 4095)
        for number in EXTRA_PAGES:
            self.vm.mem_protect(number << 12, 4096, stock.RW)

    def _external(self, vm, op, address, size, value, data):
        try:
            tag = external_access(vm.reg_read(arm.UC_ARM_REG_PC), address, size, self.samples)
            if tag == "sample":
                self.samples += 1
            else:
                self.shared_reads += 1
        except ValueError as exc:
            self.failure = str(exc)
            vm.emu_stop()

    def max_instructions(self, entry, args, end):
        if (entry, args, end) in ((RECEIVE, (QUEUE_JOB,), EXIT), (0x63B8C7E4, (), None)):
            return 650000
        return super().max_instructions(entry, args, end)

    def start(self):
        k = self.kernel
        exports = {item["name"]: item["address"] for item in stock.decode(k.image)["symbols"]}
        for offset, name in NEXT_SERVICES.items():
            target = k.symbols.get(name, exports.get(name))
            check(self.word(SERVICES + offset), 0, f"unbound {name}")
            if not target or not k.executable(target):
                raise ValueError(f"Missing original service {name}")
            k.put(SERVICES + offset, target)
        events.register(self)
        events.register_adc(self)
        self.run(0x638F1474, end=0x638F1492)
        check(self.word(SHADOW), 0x36000, "new CamShadow semaphore")
        # parse_memrsv_hook updates four words in the original kernel.
        self.vm.mem_protect(0x604D8000, 4096, stock.RW)
        try:
            for start, size in RESERVATIONS:
                k.execute(0x60495530, start, size << 20, 0, budget=128)
        finally:
            self.vm.mem_protect(0x604D8000, 4096, uc.UC_PROT_READ)
        check(k.words(0x604D8CA0, 4), [0x14000000, 0x80000000, 0x74000000, 0xA0000000],
              "physical to noncached address conversion")

    def at(self, delta, *, pending=None):
        self.ports.values[CLOCK + 0xE0] = (self.tick + delta) & 0xFFFFFFFF
        if pending is not None:
            if pending not in (1, 2):
                raise ValueError("This schedule admits a single slot 0 or slot 1 interrupt")
            self.ports.values[STATUS] = pending

    def finish_cut_submission(self):
        """One interior producer window. Make room for its SP+0x3b4 descriptor."""
        self.ports.begin_window()
        start = stock.SP - 0x800
        out = self.kernel.execute(0x639295B9, registers={arm.UC_ARM_REG_SP: start},
                                  bracket=(0x63929604, "after submit"), expected_stop="after submit",
                                  budget=40000)
        if self.failure or self.ports.failure:
            raise ValueError(str(self.failure or self.ports.failure))
        check(self.vm.reg_read(arm.UC_ARM_REG_SP), start, "interior submit SP")
        self.windows.append((0x639295B8, out["instructions"]))
