"""Private Python Unicorn harness for the still EE experiments with a single optional delay latch."""
from __future__ import annotations

from collections import defaultdict
from hashlib import sha256
from pathlib import Path
from struct import pack, unpack_from

import unicorn as uc
from unicorn import arm_const as arm

from project_paths import PROJECT_ROOT
from tools.research.avcam_image import ORIL_BASE, parse_header
from tools.research.spica_indexer import IMAGE_SHA256, IMAGE_SIZE

DEFAULT_IMAGE = (PROJECT_ROOT / "firmware/extracted_Update_ILCE6400V200/firmware.tar_unpacked"
                 / "0700_part_image/dev/nflasha3_unpacked/av-cam.bin")
CODE_END, TABLE = 0x63DD6000, 0x645773C8
GOT, FLAGS, MANAGER = 0x645A21E4, 0x643334E8, 0x64330A94
CTRL, SENSOR, IMAGER = 0x641E42A4, 0x641E4664, 0x641E46D4
SETTINGS, FRAME, COPY = 0x64407C40, 0x64350F04, 0x6434CDA4
PRIMARY, SECONDARY = 0x6434CA54, 0x6434C998
CANDIDATE, ACTIVE, DELAY = 0x64350EA0, 0x6434CB50, 0xF340203C
LOGGER, RETURN = 0x6393FF0C, 0x2FFF0000
PC, SP, LR = arm.UC_ARM_REG_PC, arm.UC_ARM_REG_SP, arm.UC_ARM_REG_LR

# Only these pages receive guest stores. Flags, inputs and remaining tables
# retain read-only guest permissions even when an experiment supplies a field.
WRITABLE = (
    0x641E4000, 0x641E5000, 0x641F3000, 0x6431D000, 0x64330000,
    0x6434B000, 0x6434C000, 0x6434D000, 0x6434E000, 0x6434F000,
    0x64350000, 0x64351000, 0x64353000, 0x64354000, 0x64359000,
    0x6438D000, 0x64407000, 0x64412000, 0x64413000, 0x64487000,
    0x6448F000, 0x64493000, 0x644D1000, 0x6453D000, 0x64542000, 0x64591000,
)
COMMAND_RAM = (0x641F5000, 0x6440A000, 0x64439000, 0x64582000)
# Table index, command, entry, flag, checker and destination offset in g_set.
COMMANDS = (
    (33, 0x4033, 0x63BDE580, 1, 0x63BD70A4, 0xAC),
    (198, 0x40E1, 0x63BDC3F0, 0, 0x63BD9E04, 0xBC),
    (201, 0x40EC, 0x63BDC33C, 0, 0x63BD9EA0, 0xC8),
    (199, 0x410D, 0x63BDC3B4, 0, 0x63BD9E38, 0xC0),
)
# No opaque services are supplied. These are passive observers in one profile.
WATCH = (
    0x6378F4C4, 0x63CDDB74, 0x63D3D11E, 0x63BE0710, 0x63927BBA, 0x63927C7C,
    0x639286D0, 0x638FAC84, 0x638F6B30, 0x638F61A4, 0x638F6216, 0x63CDDBB4,
    0x63CDE04C, 0x63CDDE38, 0x639233C2, 0x638A6954, 0x6378D524, 0x638A81E4,
    0x637897C8, 0x63CE7290, 0x6392C2FC, 0x63D3D9A6, 0x63928B32, 0x63928B56, 0x638FB4E0,
    0x63D3C1FE, 0x63928C62, 0x63D3D7BE, 0x63923F36, 0x63923F82, 0x63923F96,
    0x63923FA4, 0x63923FEC, LOGGER,
)
COMMAND_WATCH = (0x638E82DC, 0x638E82EA, 0x638E8410, 0x63D380E2, 0x638F54A4, 0x63AC49CC, 0x63D89D4E,
                 0x638FADD2, 0x63928BD8, 0x63928C30, 0x63928C32, 0x63928C3E)
FINDER_WATCH = (0x63927B70, 0x63927B78, 0x63927B86, 0x63927BB4, 0x63929ADC,
                0x638FADD8, 0x638FB668, 0x63B9DC72, 0x63BA15BA, 0x63B9DCBC, 0x63B9DCCC,
                0x63B98EAE, 0x638F53BC, 0x638F526C, 0x63C12F16)


def check(got, expected, label: str):
    if got != expected:
        # Keep image and RAM bytes out of diagnostics.
        if isinstance(got, bytes):
            raise ValueError(f"{label} byte mismatch ({len(got)} bytes)")
        raise ValueError(f"{label} got {got!r}, expected {expected!r}")


def ensure_ready(path: Path = DEFAULT_IMAGE) -> bytes:
    if not path.is_file():
        raise ValueError(f"Missing ILCE-6400 v2.00 av-cam.bin at {path}. Run "
                         "python -m tools.research.unpack_firmware firmware/Update_ILCE6400V200.exe "
                         "and supply the extracted nflasha3_unpacked/av-cam.bin")
    check(path.stat().st_size, IMAGE_SIZE, "updater size")
    image = path.read_bytes()
    check(sha256(image).hexdigest(), IMAGE_SHA256, "updater SHA-256")
    check(parse_header(image).base, ORIL_BASE, "ORIL base")
    for index, key, handler, flag, checker, _ in COMMANDS:
        check(unpack_from("<4I", image, TABLE + index * 16 - ORIL_BASE),
              (key, handler | 1, flag, checker | 1), f"command {key:#x}")
    check(unpack_from("<I", image, 0x63DCA700 + 245 * 4 - ORIL_BASE), (0x6378D7F1,), "initializer 245")
    check(unpack_from("<I", image, 0x63DCA700 + 244 * 4 - ORIL_BASE), (0x637898C5,), "initializer 244")
    if not image.startswith(b"FW: Imager svd_zaf error. shut(now):%d, shut(next):%d, svd:%d -> %d",
                            0x63F17D14 - ORIL_BASE):
        raise ValueError("Unexpected ZAF diagnostic fields")
    return image


class DelayLatch:
    """Optional one-store, one-read memory fixture for SystemDelay.cpp."""

    def __init__(self, vm):
        self.events = []
        self.failure = None
        vm.mmio_map(DELAY & ~4095, 4096, self.read, None, self.write, None)

    def accept(self, vm, offset, width, pc, count):
        actual = (offset, width, vm.reg_read(PC), len(self.events))
        if actual != (DELAY & 4095, 4, pc, count):
            self.failure = f"unexpected delay access {actual!r}"
            vm.emu_stop()
            return False
        return True

    def write(self, vm, offset, width, value, _):
        if self.accept(vm, offset, width, 0x639F04C6, 0):
            self.events.append(value)

    def read(self, vm, offset, width, _):
        if not self.accept(vm, offset, width, 0x639F04CC, 1):
            return 0xDEADBEEF  # callback ABI requires an integer even after emu_stop
        self.events.append(self.events[0])
        return self.events[0]


class Guest:
    """Single case, pinned image, new stack for every independent window."""

    def __init__(self, image: bytes, scratch: int, observed: bool, latch: bool, *, commands=False,
                 finder=False, timing=False):
        self.base = scratch
        self.sp = scratch + 0x10000
        self.poison = 0xA7 if scratch == 0x18000000 else 0x5C
        self.observed = observed
        self.visits = defaultdict(list)
        self.effects = []
        self.hooks = []
        self.windows = 0
        self.vm = vm = uc.Uc(uc.UC_ARCH_ARM, uc.UC_MODE_ARM)
        vm.ctl_set_cpu_model(arm.UC_CPU_ARM_CORTEX_A9)
        vm.reg_write(arm.UC_ARM_REG_C1_C0_2, 0xF00000)
        vm.reg_write(arm.UC_ARM_REG_FPEXC, 0x40000000)
        r, w, x = uc.UC_PROT_READ, uc.UC_PROT_WRITE, uc.UC_PROT_EXEC
        vm.mem_map(ORIL_BASE, (len(image) + 4095) & ~4095, r)
        vm.mem_write(ORIL_BASE, image)
        vm.mem_protect(ORIL_BASE, CODE_END - ORIL_BASE, r | x)
        for page in WRITABLE + (COMMAND_RAM if commands else ()):
            vm.mem_protect(page, 4096, r | w)
        if timing:
            # Only the isolated countdown windows need the timing globals.
            vm.mem_protect(0x6433F000, 4096, r | w)
        vm.mem_map(scratch, 0x5000, r | w)
        vm.mem_map(self.sp - 0x2000, 0x3000, r | w)
        self.latch = DelayLatch(vm) if latch else None
        if observed:
            for pc in WATCH + (COMMAND_WATCH if commands else ()) + (FINDER_WATCH if finder else ()):
                self.hooks.append(vm.hook_add(uc.UC_HOOK_CODE, self._visit, begin=pc, end=pc))
            for lo, hi in ((SETTINGS + 0xAC, SETTINGS + 0xCC), (FRAME + 0xAC, FRAME + 0xCC),
                           (FRAME + 0xA44, FRAME + 0xA68), (FRAME + 0xEB8, FRAME + 0xED4),
                           (FRAME + 0xB20, FRAME + 0xB74), (ACTIVE, ACTIVE + 4),
                           (CANDIDATE, CANDIDATE + 4), (COPY + 0xED0, COPY + 0xED4)):
                self.hooks.append(vm.hook_add(uc.UC_HOOK_MEM_WRITE | uc.UC_HOOK_MEM_READ,
                                               self._effect, begin=lo, end=hi - 1))
            if commands:
                self.hooks.append(vm.hook_add(uc.UC_HOOK_MEM_WRITE, self._effect,
                                               begin=FRAME + 0x1018, end=FRAME + 0x1023))
                self.hooks.append(vm.hook_add(uc.UC_HOOK_MEM_READ, self._effect,
                                               begin=FRAME + 0x2670, end=FRAME + 0x2687))

    def close(self):
        for hook in self.hooks:
            self.vm.hook_del(hook)
        if self.latch:
            self.vm.mem_unmap(DELAY & ~4095, 4096)

    def _visit(self, vm, pc, size, data):
        self.visits[pc].append(self.args())

    def _effect(self, vm, op, address, width, value, data):
        self.effects.append((vm.reg_read(PC), address, width, value if op == uc.UC_MEM_WRITE else None))

    def reg(self, n: int) -> int:
        return self.vm.reg_read(arm.UC_ARM_REG_R0 + n)

    def args(self) -> tuple[int, ...]:
        return tuple(self.reg(n) for n in range(4))

    def get(self, address: int, width: int = 4) -> int:
        return int.from_bytes(self.vm.mem_read(address, width), "little")

    def read(self, address: int, size: int) -> bytes:
        return bytes(self.vm.mem_read(address, size))

    def put(self, address: int, value: int, width: int = 4):
        # The host API bypasses guest permissions. Fixtures must not touch
        # executable regions, service tables, the GOT or MMIO.
        if not (0x64046000 <= address and address + width <= 0x644C6000
                or (address, width) in ((0x64590B22, 2), (0x644D135B, 1))):
            raise ValueError(f"Outside the fixture namespace at {address:#x}")
        self.vm.mem_write(address, value.to_bytes(width, "little"))

    def run(self, start: int, end: int, regs=None, *, budget=8000, resume=False, stack=None):
        """Stop before the designated instruction. No hook adjusts guest execution."""
        if start & 1 or end & 1 or start == end or not 1 <= budget <= 80000:
            raise ValueError("Invalid execution window")
        self.windows += 1
        self.visits.clear()
        self.effects.clear()
        vm = self.vm
        if not resume:
            vm.reg_write(arm.UC_ARM_REG_CPSR, 0x10)
            vm.reg_write(LR, RETURN | 1)
            vm.reg_write(SP, self.sp)
            vm.mem_write(self.sp - 0x2000, bytes([self.poison]) * 0x3000)
            for i in range(13):
                vm.reg_write(arm.UC_ARM_REG_R0 + i, (regs or {}).get(i, (self.poison << 24) + i))
            for offset, value in (stack or {}).items():
                if not 0 <= offset <= 0xFFC or offset % 4:
                    raise ValueError(f"Invalid argument offset {offset:#x}")
                vm.mem_write(self.sp + offset, pack("<I", value))
        elif regs or stack:
            raise ValueError("A continuation preserves the complete frame")
        try:
            vm.emu_start(start | 1, end, timeout=5_000_000, count=budget)
        except uc.UcError as error:
            raise ValueError(f"{start:#x} faulted at {vm.reg_read(PC):#x}, "
                             f"r0..3={self.args()!r}, lr={vm.reg_read(LR):#x}, {error}") from error
        if self.latch and self.latch.failure:
            raise ValueError(self.latch.failure)
        if vm.reg_read(PC) != end:
            raise ValueError(f"{start:#x} hit a limit at {vm.reg_read(PC):#x}, "
                             f"r0..3={self.args()!r}, expected {end:#x}")
        if end == RETURN:
            check(vm.reg_read(SP), self.sp, f"{start:#x} SP")
        if self.visits.get(LOGGER):
            raise ValueError(f"{start:#x} ran through a diagnostic")
        return self.reg(0)
