"""E1300014. Python glue for the existing Unicorn kernel and original ORIL services."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from struct import unpack_from

from elftools.elf.elffile import ELFFile
import unicorn as uc
from unicorn import arm_const as arm

from tools.research import avcam_ec_counts as counts
from tools.research.avcam_linked_v2_specs import LIRO_KO_SHA256
from tools.research import libmpr_original_logger_kernel as stock
from tools.research._avcam_ec_ports import Pins, Ports
from tools.research.avcam_ec_counts import GOT, ORIL_BASE, check

CODE_END, DATA = 0x63DD6000, 0x64046000
FRAME, VECTOR, SETTINGS = 0x64350F04, 0x6434CA54, 0x64407C40
TIMING, AUX, SOURCE = FRAME + 0x948, FRAME + 0x266C, 0x643F07BC
TIMER, CLOCK_SPAN = 0x641DCDD4, 0x6434CB4C
SEM, FLAGS, MAIL = 0x64505CC8, 0x645067D8, 0x64504768
SERVICES = 0x635C60D8
LIRO_BASE = 0x606A0000
QUEUE_MAIN, QUEUE_EC = 0x6434CB10, 0x6434CD38
# In this private UIPC pool, the allocated 8-byte block starts at 0x6201a00c.
# Place a canary in its last halfword before any EC call, never at the send or return.
TAIL = 0x6201A012
ADC_QUEUE, ADC_HANDLE, ADC_CACHE = 0x720018, 0x6439F180, 0x64438964
CAPTURES = {
    "preview60": "5b3c6a95a666b90777d38906b4fc075f76c168cc2be6ace9bf13474cfc948ae6",
    "rec60a": "98bf264b6a48e8031f6b972f5128dfe5c0592ab75acec42a149d664beeb4aad1",
    "rec60b": "ce177351b45b61325c622578900af45454139788ffa0aba36d85fb84cf079c3d",
}
SYMBOLS = {
    0x04C: "CRE_SEM", 0x05C: "sig_sem", 0x060: "twai_sem", 0x068: "CRE_FLG",
    0x078: "set_flg", 0x07C: "clr_flg", 0x080: "twai_flg", 0x084: "ref_flg",
    0x0A4: "CRE_MBF", 0x0B4: "tsnd_mbf", 0x0B8: "trcv_mbf", 0x148: "sns_ctx",
    0x164: "Vspin_lock", 0x16C: "Vspin_unlock", 0x19C: "osal_stat_sem", 0x1A0: "osal_wai_sem_tmo",
    0x1A4: "osal_sig_sem", 0x1B0: "osal_snd_msg", 0x1B4: "osal_snd_sync_msg",
    0x1B8: "osal_snd_sync_direct", 0x1BC: "liro_osal_rcv_msg_tmo",
    0x1C8: "osal_reg_sync_msg_queue_cb", 0x1CC: "osal_valloc_msg_wait",
    0x1D0: "osal_free_msg", 0x2C4: "tmonitor_write",
    0x2D0: "Vcur_cpu",
}
NEXT_SERVICES = {
    0x1A8: "osal_stat_msgq", 0x1DC: "osal_dynamic_id",
    0x2E0: "arch_phys_to_noncache", 0x2E8: "arch_va_to_phys",
}
# Page numbers in the ORIL data interval. The final page also contains the GOT.
WRITABLE = (
    0x6416E, 0x6416F, 0x64170, 0x64171, 0x64177, 0x641DC, 0x641E4, 0x642E5, 0x642FC,
    0x642FD, 0x642FE, 0x642FF, 0x6431D, 0x64330, 0x6433D, 0x6433F, 0x6434B, 0x6434C,
    0x64350, 0x64351, 0x64353, 0x64354, 0x64359, 0x6435B, 0x6435C, 0x64367, 0x6438D,
    0x6439F, 0x643E2, 0x643E4, 0x643E6, 0x643E7, 0x643EB, 0x643EC, 0x643ED, 0x643EE,
    0x643EF, 0x643F2, 0x643F3, 0x643F4, 0x64407, 0x6440A, 0x6440B, 0x64411, 0x64413,
    0x64415, 0x6441A, 0x6442F, 0x64430, 0x64438, 0x64439, 0x6443E, 0x6443F, 0x6444F, 0x64451,
    0x64452, 0x64453, 0x64457, 0x64458, 0x64487, 0x64488, 0x6448B, 0x6448C, 0x6448D,
    0x6448F, 0x64493, 0x6449A, 0x6449C, 0x6449E, 0x6449F, 0x644A0, 0x644D1, 0x64505,
    0x64506, 0x6453D, 0x64542, 0x64545, 0x64546, 0x64564, 0x64582, 0x6458F, 0x64590,
    0x64591, 0x645A2,
)
SERVICE_RETURNS = (
    0x635DCE7C, 0x635DCF0A, 0x635DCFEE, 0x635DCEB6, 0x635DCED2, 0x635DCF42,
    0x635DCF5E, 0x635DCF7E, 0x635DCF9A, 0x635DCFB6, 0x635DCFD2, 0x635DD026,
    0x635DD042, 0x635DD38A, 0x635DD3A6, 0x635DD3C2, 0x635DD3FA, 0x635DD416, 0x635DD432, 0x635DD4A2,
    0x635DD44E, 0x635DD4BE, 0x635DD4DA, 0x635DD7D6,
)
WATCH = (
    *SERVICE_RETURNS, 0x63763500, 0x6392542C, 0x6393FF78, 0x6393FF0C, 0x635DD014,
    0x635DD030, 0x63921AD4, 0x63927134, 0x635DD404, 0x63DB5676, 0x63B9DC38,
    0x63928C62, 0x63927BBA, 0x638FAC84, 0x638FB4E0, 0x635DD490, 0x63A59708,
)


@dataclass(frozen=True)
class Inputs:
    dev: Path
    run60: Path
    image: bytes
    frames: dict[str, bytes]


def check_services(liro: bytes, *, next_frame=False) -> None:
    elf = ELFFile(BytesIO(liro))
    table = elf.get_section_by_name(".init.data")
    rels = elf.get_section_by_name(".rel.init.data")
    check(table["sh_size"], 209 * 4, "LIRO service table")
    check(rels["sh_info"], elf.get_section_index(".init.data"), "LIRO relocation target")
    symbols = elf.get_section(rels["sh_link"])
    required = SYMBOLS | NEXT_SERVICES if next_frame else SYMBOLS
    found = [(rel["r_offset"], rel["r_info_type"], symbols.get_symbol(rel["r_info_sym"]).name,
              unpack_from("<I", table.data(), rel["r_offset"])[0])
             for rel in rels.iter_relocations() if rel["r_offset"] in required]
    check(sorted(found), [(slot, 2, name, 0) for slot, name in sorted(required.items())], "service bindings")


def kernel_inputs(dev: Path, *, next_frame=False) -> bytes:
    image = counts.ensure_ready(dev)
    for path in (stock.KERNEL_RVA, *(stock.KMOD_RVA / name for name in
                  ("osal_uipc.ko", "osal_ulogio.ko", "liro.ko", "utimer.ko"))):
        full = dev / path
        if not full.is_file():
            raise FileNotFoundError(f"Missing {full}. Run python -m tools.research.unpack_firmware "
                                    "firmware/Update_ILCE6400V200.exe and pass its 0700_part_image/dev")
        if path.name == "liro.ko":
            check_services(stock.checked_input(full, LIRO_KO_SHA256), next_frame=next_frame)
        else:
            stock.checked_input(full)
    return image


def ensure_ready(dev: Path, run60: Path) -> Inputs:
    image = kernel_inputs(dev)
    frames = {}
    for name, digest in CAPTURES.items():
        path = run60 / (name + ".bin")
        if not path.is_file():
            raise FileNotFoundError(f"Missing {path}. Supply the archived E8146 run60 directory "
                                    "or run python -m tools.research.avcam_ec_counts on the updater alone")
        check(path.stat().st_size, 24 << 20, f"{name} size")
        data = path.read_bytes()
        check(sha256(data).hexdigest(), digest, f"{name} digest")
        end = CODE_END - ORIL_BASE
        check(data[4096:end] == image[4096:end], True, f"{name} executable identity")
        frames[name] = data[DATA - ORIL_BASE:GOT - ORIL_BASE]
    return Inputs(dev, run60, image, frames)


class Machine:
    """One private original kernel, driver set, ORIL image and restored data slice."""

    def __init__(self, inputs: Inputs, name: str, pins: Pins, *, observed: bool, packaged: bool,
                 tail: int, peripherals: bool = True):
        self.observed = observed
        self.calls = defaultdict(list)
        self.accesses = []
        self.windows = []
        self.failure = None
        self.handles = []
        self.kernel = k = stock.KernelLogger(inputs.dev)
        self.vm = vm = k.cpu
        k.load_module("liro.ko", LIRO_BASE, expected_sha256=LIRO_KO_SHA256)
        vm.mem_map(ORIL_BASE, (len(inputs.image) + 4095) & ~4095, uc.UC_PROT_READ)
        vm.mem_write(ORIL_BASE, inputs.image)
        vm.mem_protect(ORIL_BASE, CODE_END - ORIL_BASE, stock.RX)
        k.code_ranges.append((ORIL_BASE + 4096, CODE_END))
        vm.mem_write(DATA, inputs.frames[name])
        for number in WRITABLE:
            vm.mem_protect(number << 12, 4096, stock.RW)
        self.hook(uc.UC_HOOK_MEM_WRITE, self._edge, GOT & ~4095, GOT | 4095)
        vm.reg_write(arm.UC_ARM_REG_C1_C0_2, 0xF00000)
        vm.reg_write(arm.UC_ARM_REG_FPEXC, 0x40000000)
        self._link()
        k.register_timer()
        k.set_counter(pins.timer)
        check(k.words(VECTOR, 4), [FRAME, TIMING, FRAME + 0x994, AUX], "original frame vector")
        check((self.word(GOT + 0x7688), self.word(counts.MODE, 1)), (SOURCE, 0), "input object and mode")
        self.frame = self.word(TIMING)
        self.tick = self.word(TIMING + 8)
        self.limit = (self.tick + self.word(CLOCK_SPAN)) & 0xFFFFFFFF
        self.ports = Ports(pins, self.frame, self.limit)
        if peripherals:
            self.ports.install(vm)
        if packaged:
            # The captured wait lists refer to live kernel tasks outside the dump.
            # Register the original empty MBF records in a separate startup control.
            off = MAIL - ORIL_BASE
            vm.mem_write(MAIL, inputs.image[off:off + 76 * 72])
        self._prime(tail)
        if observed:
            for pc in WATCH:
                self.hook(uc.UC_HOOK_CODE, self._observe, pc, pc)
            # A write hook on the first conditional store to AUX+0x20
            # perturbs the following Thumb block on Unicorn 2.1.4. Check
            # both writer PCs, the later loads and both copies instead.
            self.hook(uc.UC_HOOK_MEM_READ, self._record, AUX + 0x20, AUX + 0x23)
            for low, high in ((SOURCE + 0x200, SOURCE + 0x2A0), (0x643EBB5C, 0x643EBEF0),
                              (AUX, AUX + 0x20), (FRAME + 0xA20, FRAME + 0xEDC),
                              (0x64505FA8, 0x64505FAC), (0x64506978, 0x64506AD8),
                              (TAIL - 6, TAIL + 2), (TIMER, TIMER + 28), (ADC_CACHE, ADC_CACHE + 48),
                              (0x644155B2, 0x644155D4), (0x642FDF5A, 0x642FDF5C),
                              (0x6433F500, 0x6433F508), (0x644935B3, 0x644935B5),
                              (TIMING + 0x14, TIMING + 0x1C)):
                self.hook(uc.UC_HOOK_MEM_READ | uc.UC_HOOK_MEM_WRITE, self._record, low, high - 1)

    def _prime(self, marker: int):
        """A previous owner fills and releases an actual UIPC allocation before the experiment."""
        check(marker in (0xA5A5, 0x5A5A), True, "allocator marker")
        k = self.kernel
        out = stock.FIXTURE + 0x3000
        check(k.execute(k.uipc["osal_valloc_msg_wait"], ADC_QUEUE, out, 8, 1)["r0"], 0, "UIPC allocation")
        payload = self.word(out)
        check(payload, TAIL - 6, "pool block address")
        k.execute(k.original["memset"], payload, marker & 255, 8)
        check(k.execute(k.uipc["osal_free_msg"], ADC_QUEUE, payload)["r0"], 0, "UIPC release")
        check(self.word(TAIL, 2), marker, "previous owner")

    def _link(self):
        k = self.kernel
        check((self.word(ORIL_BASE + 20), self.word(GOT + 0x6914)), (SERVICES - 36, ORIL_BASE), "veneer")
        # Validate the kernel export and its name before linking the monitor.
        check(k.words(0x604776C8, 2), [0x60123644, 0x6047B244], "tmonitor export")
        check(k.read(0x6047B244, 15), b"tmonitor_write\0", "tmonitor name")
        check(self.word(0x60123748), 0x604F8D8C, "monitor configuration base")
        for slot, symbol in SYMBOLS.items():
            dest = SERVICES + slot
            check(self.word(dest), 0, "unbound service")
            target = 0x60123644 if symbol == "tmonitor_write" else k.symbols[symbol]
            check(k.executable(target), True, symbol)
            k.put(dest, target)

    def hook(self, kind, callback, low, high):
        self.handles.append(self.vm.hook_add(kind, callback, begin=low, end=high))

    def close(self):
        for handle in self.handles:
            self.vm.hook_del(handle)
        self.handles.clear()

    def word(self, address: int, width: int = 4) -> int:
        return int.from_bytes(self.vm.mem_read(address, width), "little")

    def _edge(self, vm, _, address, size, value, data):
        pc = vm.reg_read(arm.UC_ARM_REG_PC)
        if (address, size, pc, value) not in ((0x645A20F1, 1, 0x63BA087E, 1), (0x645A20F1, 1, 0x63BA08C2, 0)):
            self.failure = f"Unexpected write {address:#x}/{size} at {pc:#x} on the shared GOT page"
            vm.emu_stop()

    def _observe(self, vm, pc, size, data):
        self.calls[pc].append(tuple(vm.reg_read(reg) for reg in stock.ARG_REGS) +
                              (vm.reg_read(arm.UC_ARM_REG_LR),))

    def _record(self, vm, kind, address, size, value, data):
        self.accesses.append((vm.reg_read(arm.UC_ARM_REG_PC), address, size,
                              value if kind == uc.UC_MEM_WRITE else None))

    def visit(self, pc: int) -> list:
        return [args[0] for args in self.calls.get(pc, ())]

    def max_instructions(self, entry: int, args: tuple, end: int | None):
        return 200000

    def run(self, entry: int, *args, end: int | None = None, limit: int = 100000,
            expected_fault: tuple[int, int, int] | None = None) -> dict:
        if (entry & 1 or not ORIL_BASE + 4096 <= entry < CODE_END or
                not 1 <= limit <= self.max_instructions(entry, args, end)):
            raise ValueError(f"Invalid ORIL window at {entry:#x}")
        self.accesses.clear()
        self.calls.clear()
        self.ports.begin_window()
        self.kernel.clock_reads.clear()
        opts = {} if end is None else dict(bracket=(end, "before instruction"),
                                           expected_stop="before instruction")
        try:
            outcome = self.kernel.execute(entry | 1, *args, budget=limit, **opts)
        except stock.ReplayBoundary as error:
            if self.failure or self.ports.failure:
                raise ValueError(f"{entry:#x} args {args}: {self.failure or self.ports.failure}") from error
            if expected_fault is None:
                raise
            record = error.receipt
            check((record["pc"], record.get("address"), record.get("size")), expected_fault, "boundary")
            check(record["access"], uc.UC_MEM_READ_UNMAPPED, "boundary access")
            return record
        if self.failure or self.ports.failure:
            raise ValueError(f"{entry:#x} args {args}: {self.failure or self.ports.failure}")
        if expected_fault is not None:
            raise ValueError(f"Expected a fault from {entry:#x}, reached the regular endpoint")
        self.windows.append((entry, outcome["instructions"]))
        return outcome
