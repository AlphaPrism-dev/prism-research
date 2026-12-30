"""E1300011. Python glue for the E9858 read-only kernel provider and ORIL mode code."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from struct import pack, unpack_from

from elftools.elf.elffile import ELFFile
import unicorn as uc
from unicorn import arm_const as arm

from project_paths import PROJECT_ROOT
from src.a6400.execution.backup_service import BK4PresetState, DEFAULT_PRESET_SHA256
from tools.research import avcam_linked_v2_specs as linked
from tools.research import libmpr_original_backup as backup
from tools.research import libmpr_original_logger_kernel as stock
from tools.research.avcam_image import ORIL_BASE, parse_header

DEFAULT_DEV = PROJECT_ROOT / "firmware/extracted_Update_ILCE6400V200/firmware.tar_unpacked/0700_part_image/dev"
CODE_END, GOT = 0x63DD6000, 0x645A21E4
FRAME, VECTOR, SETTINGS = 0x64350F04, 0x6434CA54, 0x64407C40
STATE, SELECTOR, SEQUENCE, FLAGS = 0x643305D0, 0x643305E4, 0x64330600, 0x6448F9F6
PATHS, TABLE = 0x6457B5F0, 0x644086CC
PATH_COUNT, TABLE_COUNT = 392, 341
PATH_SHA = "b6b3065d5b40976bf86740f98bc974167c20550819b4b8f7bef3693f452308fc"
TABLE_SHA = "32c31b2eb64835de20c9abc8d7ba5bfd3ae97f7788a1961a13e73ef1a616c649"
PRESETS_SHA = "77a845c8f02a05f7d5bfb3590f185d70aa5f0435d442863e54ee1778cae3262a"
KEYS = (0x300A5, 0x300A6, 0x300A7, 0x300A8, 0x30101, 0x3015E)
VALUES = (5, 0, 0, 4, 1, 0)
SERVICES = {
    0x1B0: "osal_snd_msg", 0x1B8: "osal_snd_sync_direct", 0x1CC: "osal_valloc_msg_wait",
    0x274: "Backup_read",
}
INPUTS = {
    "nflasha3_unpacked/av-cam.bin": (16_674_456, linked.AVCAM_SHA256),
    "nflasha3_unpacked/vmlinux.bin": (4_085_888, stock.PINS["vmlinux.bin"]),
    "nflasha15_unpacked/kmod/backup.ko": (73_860, backup.BACKUP_SHA256),
    "nflasha15_unpacked/kmod/liro.ko": (65_276, linked.LIRO_KO_SHA256),
    "nflasha15_unpacked/kmod/osal_uipc.ko": (38_940, stock.PINS["osal_uipc.ko"]),
    "nflasha15_unpacked/kmod/osal_ulogio.ko": (39_080, stock.PINS["osal_ulogio.ko"]),
}


def check(got, expected, what: str):
    if got != expected:
        if isinstance(got, bytes):
            raise ValueError(f"{what} differs ({len(got)} bytes)")
        raise ValueError(f"{what} got {str(got)[:160]}, expected {str(expected)[:160]}")


def pinned(path: Path, size: int, digest: str) -> bytes:
    if not path.is_file():
        raise ValueError(f"Missing updater input at {path}. Run python -m tools.research.unpack_firmware "
                         "firmware/Update_ILCE6400V200.exe and select its 0700_part_image/dev with --dev")
    check(path.stat().st_size, size, path.name + " length")
    return stock.checked_input(path, digest)


def check_imports(data: bytes, *, additional: dict[int, str] | None = None):
    """The ORIL header uses a base 36 bytes before LIRO's relocatable service array."""
    if additional and SERVICES.keys() & additional.keys():
        raise ValueError("An optional service cannot replace a required provider")
    expected = SERVICES | (additional or {})
    elf = ELFFile(BytesIO(data))
    table = elf.get_section_by_name(".init.data")
    relocs = elf.get_section_by_name(".rel.init.data")
    check(relocs["sh_info"], elf.get_section_index(".init.data"), "relocation target")
    check(table["sh_size"], 209 * 4, "LIRO service array")
    symbols = elf.get_section(relocs["sh_link"])
    found = []
    for rel in relocs.iter_relocations():
        pos = rel["r_offset"]
        if pos in expected:
            found.append((pos, rel["r_info_type"], symbols.get_symbol(rel["r_info_sym"]).name,
                          unpack_from("<I", table.data(), pos)[0]))
    check(sorted(found), [(p, 2, name, 0) for p, name in sorted(expected.items())], "LIRO ABS32 entries")


@dataclass(frozen=True)
class Inputs:
    dev: Path
    image: bytes
    presets: dict[str, bytes]


def ensure_ready(dev: Path = DEFAULT_DEV) -> Inputs:
    dev = dev.resolve()
    images = {name: pinned(dev / name, size, digest) for name, (size, digest) in INPUTS.items()}
    image = images["nflasha3_unpacked/av-cam.bin"]
    check(parse_header(image).base, ORIL_BASE, "ORIL base")
    check_imports(images["nflasha15_unpacked/kmod/liro.ko"])
    if len(dev.parents) < 2:
        raise ValueError("Expected the extracted 0700_part_image/dev directory")
    default = dev.parents[1] / backup.PRESET_REL
    pinned(default, 1_148_036, DEFAULT_PRESET_SHA256)
    files = sorted(default.parent.glob("CX6260*.bin"))
    if len(files) != 11 or any(p.stat().st_size != 1_148_036 for p in files):
        raise ValueError(f"Expected all eleven DX2 presets in {default.parent}. Run "
                         "python -m tools.research.unpack_firmware firmware/Update_ILCE6400V200.exe")
    presets = {path.name: path.read_bytes() for path in files}
    digests = {name: sha256(data).hexdigest() for name, data in presets.items()}
    check(sha256(json.dumps(digests, sort_keys=True).encode()).hexdigest(), PRESETS_SHA, "DX2 input set")
    for name, data in presets.items():
        state = BK4PresetState(data, digests[name])
        check(tuple(state.read_unit(k) for k in KEYS), tuple(pack("<I", n) for n in VALUES), name)
    return Inputs(dev, image, presets)


class Machine:
    """One bounded kernel guest. Only data slots for verified original providers are linked."""

    def __init__(self, inputs: Inputs, preset: str = backup.PRESET_REL.name):
        self.kernel = k = stock.KernelLogger(inputs.dev)
        self.vm = vm = k.cpu
        self.preset = inputs.presets[preset]
        backup.BackupBridge.initialize_kernel_backup(k, self.preset)
        vm.mem_map(ORIL_BASE, (len(inputs.image) + 4095) & ~4095, uc.UC_PROT_READ)
        vm.mem_write(ORIL_BASE, inputs.image)
        vm.mem_protect(ORIL_BASE, CODE_END - ORIL_BASE, stock.RX)
        k.code_ranges.append((ORIL_BASE + 4096, CODE_END))
        for page in (0x641E4000, 0x64330000, 0x6434C000, 0x64350000, 0x64351000, 0x64407000,
                     0x64408000, 0x64409000, 0x6448F000, 0x64582000):
            vm.mem_protect(page, 4096, stock.RW)
        check((self.word(ORIL_BASE + 20), self.word(GOT + 0x6914)), (0x635C60B4, ORIL_BASE), "veneer base")
        for offset, symbol in SERVICES.items():
            dest = 0x635C60D8 + offset
            check(self.word(dest), 0, "unlinked vector cell")
            target = k.symbols[symbol]
            check(k.executable(target), True, symbol)
            k.put(dest, target)
        check(self.word(self.word(ORIL_BASE + 20) + 0x298), k.symbols["Backup_read"], "Backup slot")
        self.windows = 0
        self.calls = []
        self.hooks = []

    def word(self, address: int, size=4) -> int:
        return int.from_bytes(self.kernel.read(address, size), "little")

    def read(self, address: int, size: int) -> bytes:
        return self.kernel.read(address, size)

    def visit(self, vm, pc, _width, _data):
        self.calls.append((pc, tuple(vm.reg_read(reg) for reg in stock.ARG_REGS)))

    def watch(self, *addresses: int):
        for pc in addresses:
            self.hooks.append(self.vm.hook_add(uc.UC_HOOK_CODE, self.visit, begin=pc, end=pc))

    def stop_observing(self):
        for hook in self.hooks:
            self.vm.hook_del(hook)
        self.hooks.clear()

    def at(self, address: int):
        return [args for pc, args in self.calls if pc == address]

    def run(self, pc: int, *args: int, regs=None, end=None, budget=9000) -> int:
        if not 0 < budget <= 30000 or pc & 1:
            raise ValueError(f"Invalid Thumb window {pc:#x}")
        self.windows += 1
        context = {arm.UC_ARM_REG_R0 + r: value for r, value in (regs or {}).items()}
        options = {}
        if end is not None:
            options = {"bracket": (end, "before selected instruction"),
                       "expected_stop": "before selected instruction"}
        result = self.kernel.execute(pc | 1, *args, registers=context, budget=budget, **options)
        return result["r0"]

    def initialize(self):
        """One uninterrupted ARM/Thumb call, from slot defaults through table installation."""
        stores = Counter()
        reader = self.kernel.symbols["Backup_read"]
        self.watch(reader, 0x635DD5BA, 0x63BE2702)

        def writes(vm, _op, address, width, _value, _data):
            if TABLE <= address < TABLE + TABLE_COUNT * 16:
                stores[(vm.reg_read(arm.UC_ARM_REG_PC), width)] += 1

        self.hooks.append(self.vm.hook_add(uc.UC_HOOK_MEM_WRITE, writes, begin=TABLE,
                                           end=TABLE + TABLE_COUNT * 16 - 1))
        try:
            check(self.run(0x638E7EEC, budget=15000), SEQUENCE, "initializer return")
        finally:
            self.stop_observing()
        frames = self.at(reader)
        check([(args[0], args[1]) for args in frames],
              [(key, stock.SP - 0x40 + 4*i) for i, key in enumerate(KEYS)], "native Backup destinations")
        check([args[0] for args in self.at(0x635DD5BA)], [4] * 6, "six four-byte returns")
        check(tuple(self.word(args[1]) for args in frames), VALUES, "readback before stack reuse")
        for symbol in ("Backup_read", "rt_down_read", "rt_up_read", "memcpy", "Data_SearchId",
                       "Data_GetDataPt", "Data_GetSize"):
            check(self.kernel.hits[self.kernel.symbols[symbol]], 6, symbol)
        check(len(self.at(0x63BE2702)), 66, "dynamic row builders")
        check(stores, Counter({(0x63BE26E2, 4): 1100, (0x63BE2712, 4): 264}), "mode-table stores")
        check((self.word(SELECTOR), self.word(SELECTOR + 4)), (PATHS, PATH_COUNT), "path selector")
        check((self.word(SEQUENCE), self.word(SEQUENCE + 4)), (TABLE, TABLE_COUNT), "mode directory")
        check(self.read(TABLE, 275*16), self.read(0x64579548, 275*16), "static directory prefix")
        check(sha256(self.read(TABLE, TABLE_COUNT * 16)).hexdigest(), TABLE_SHA, "mode rows")
        check(sha256(self.read(PATHS, PATH_COUNT * 16)).hexdigest(), PATH_SHA, "path rows")
        self.calls.clear()

    def check_preset(self):
        check(self.read(backup.PRESET, len(self.preset)), self.preset, "read-only preset")
