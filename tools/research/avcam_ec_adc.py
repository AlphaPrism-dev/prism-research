"""E1300019. Verify the ILCE-6400 2.00 EC client's synchronous ADC transaction.

Python harness glue reuses KernelLogger's guarded Unicorn CPU, module linker and pool.
Run as python -m tools.research.avcam_ec_adc [DEV [E8146_RUN60]].
"""
from __future__ import annotations

import argparse
from io import BytesIO
import json
from pathlib import Path
import struct

from elftools.elf.elffile import ELFFile
from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE, UC_MEM_READ, UC_PROT_READ
from unicorn import arm_const as arm

from project_paths import PROJECT_ROOT
from tools.research import libmpr_original_backup as preset
from tools.research import libmpr_original_logger_kernel as stock
from tools.research.avcam_linked_specs import AVCAM_SHA256, BASE, CALLEE_SAVED_REGS, LIRO_KO_SHA256
from tools.research.avcam_services import SERVICE_TABLE

DEV = PROJECT_ROOT / "firmware/extracted_Update_ILCE6400V200/firmware.tar_unpacked/0700_part_image/dev"
QUEUE, HANDLER, HANDLE = 0x00720018, 0x63A59708, 0x6439F180
UNIT, CHANNEL, CACHE = 0x642FF3B4, 0x642FF3A8, 0x64438964
SOURCE, STATE, INHIBIT = 0x6442FED6, 0x6433D800, 0x64496BCD
EC, GET_D, PUBLISH = 0x63864184, 0x63A59C44, 0x638F2184
GET_NAME = 0x63F5E542
NO_SERVICE = 0xFFFFFC04
SNAPSHOTS = {
    "preview60.bin": "5b3c6a95a666b90777d38906b4fc075f76c168cc2be6ace9bf13474cfc948ae6",
    "rec60a.bin": "98bf264b6a48e8031f6b972f5128dfe5c0592ab75acec42a149d664beeb4aad1",
    "rec60b.bin": "ce177351b45b61325c622578900af45454139788ffa0aba36d85fb84cf079c3d",
}
# liro.ko .init.data offsets and observed argument counts. Other services stay unbound.
SLOTS = {
    0x19C: ("osal_stat_sem", 1), 0x1B4: ("osal_snd_sync_msg", 2),
    0x1C4: ("osal_unreg_msg_queue_cb", 2), 0x1C8: ("osal_reg_sync_msg_queue_cb", 4),
    0x1CC: ("osal_valloc_msg_wait", 4), 0x1D0: ("osal_free_msg", 2), 0x2BC: ("Backup_read_4Byte", 1),
}
CODE = (
    (0x635D9DA0, 0x635DA04E), (0x635DD378, 0x635DD38C), (0x635DD404, 0x635DD418),
    (0x635DD474, 0x635DD4DC), (0x635DD754, 0x635DD768), (0x635DDB2E, 0x635DDB32),
    (EC, 0x638641C0), (0x6386422E, 0x63864246), (0x638F1E86, 0x638F1E96),
    (PUBLISH, 0x638F21E8), (0x6394141C, 0x63941476), (0x63A59450, 0x63A59482),
    (0x63A596A8, 0x63A596D0), (HANDLER, 0x63A5975A), (0x63A599D0, 0x63A59A1E),
    (0x63A59AEC, 0x63A59AFA), (GET_D, 0x63A59C84), (0x63AB662C, 0x63AB663C),
    (0x63AB8098, 0x63AB8180), (0x63AB877C, 0x63AB888C), (0x63ABB06C, 0x63ABB2D4),
    (0x63CD3B32, 0x63CD3B8A), (0x63D3A80C, 0x63D3A820),
)


def check(actual, expected, what):
    if actual != expected:
        raise ValueError(f"{what}: expected {expected!r}, observed {actual!r}")


def bind_slots(k, liro: bytes, ram: bytes | None):
    elf = ELFFile(BytesIO(liro))
    symbols = elf.get_section_by_name(".symtab")
    data = elf.get_section_by_name(".init.data").data()
    bound = set()
    for rel in elf.get_section_by_name(".rel.init.data").iter_relocations():
        off = rel["r_offset"]
        if off not in SLOTS:
            continue
        sym = symbols.get_symbol(rel["r_info_sym"])
        check((sym.name, sym["st_shndx"], rel["r_info_type"], data[off:off + 4], off in bound),
              (SLOTS[off][0], "SHN_UNDEF", 2, bytes(4), False), "LIRO import")
        addr = SERVICE_TABLE + off
        check(k.words(addr, 1), [0], "unloaded slot")
        target = k.symbols[sym.name]
        if ram is not None:
            base, saved = (preset.MODULE_BASE, 0x5F05E000) if off == 0x2BC else (stock.UIPC_BASE, 0x5F047000)
            check(struct.unpack_from("<I", ram, addr - BASE)[0], saved + target - base, sym.name)
        k.put(addr, target)
        bound.add(off)
    check(bound, SLOTS.keys(), "LIRO service bindings")


def ensure_ready(tree: Path, ram: bytes | None = None):
    """Use only the packaged in-memory preset, stopping before device registration."""
    image = stock.checked_input(tree / "nflasha3_unpacked/av-cam.bin", AVCAM_SHA256)
    command, help_text, target = struct.unpack_from("<3I", image, 0x64559474 - BASE)
    check((command, target), (GET_NAME, GET_D | 1), "get_d command table")
    check(image.startswith(b"ADC_GET_DATA ", help_text - BASE), True, "ADC command description")
    liro = stock.checked_input(tree / stock.KMOD_RVA / "liro.ko", LIRO_KO_SHA256)
    data = stock.checked_input(tree.parents[1] / preset.PRESET_REL, preset.DEFAULT_PRESET_SHA256)
    k = stock.KernelLogger(tree)
    locks = {s["name"]: s["address"] for s in stock.decode(k.image)["symbols"] if s["name"] in preset.LOCK_SYMBOLS}
    check(locks.keys(), preset.LOCK_SYMBOLS, "kernel lock symbols")
    k.symbols.update(locks)
    module = k.load_module("backup.ko", preset.MODULE_BASE, expected_sha256=preset.BACKUP_SHA256)
    k.cpu.mem_map(preset.PRESET, (len(data) + 4095) & ~4095, UC_PROT_READ)
    k.cpu.mem_write(preset.PRESET, data)
    init = module["backup_init"]
    r = k.execute(init, bracket=(init + 0x5C, "locks"), expected_stop="locks", budget=10_000)
    check([r["known_paths"].get(n) for n in ("__rt_mutex_init", "__rt_rwsem_init")], [256, 256], "locks")
    check(k.execute(module["Data_init"], preset.PRESET)["r0"], 0, "packaged preset")

    # Map the original executable windows, GOT, digit classification table and required data only.
    pages = {p: stock.RX for lo, hi in CODE for p in range(lo & ~4095, hi, 4096)}
    for addr in (BASE, 0x645A8AF8, 0x6455E590, 0x63E39710, GET_NAME, INHIBIT):
        pages[addr & ~4095] = UC_PROT_READ
    for addr in (UNIT, HANDLE, CACHE, SOURCE, STATE):
        pages[addr & ~4095] = stock.RW
    for addr, perm in pages.items():
        offset = addr - BASE
        page = image[offset:offset + 4096]
        if ram is not None and perm == stock.RX:
            check(ram[offset:offset + 4096] == page, True, f"saved code page {addr:#x}")
        k.cpu.mem_map(addr, 4096, perm)
        k.cpu.mem_write(addr, page)
    k.code_ranges.extend(CODE)
    bind_slots(k, liro, ram)
    return k


class Trace:
    """Observe guest instructions. Neither hook writes guest state or selects a callback."""

    def __init__(self, k):
        self.k = k
        self.sites = {k.symbols[name]: (name, count) for name, count in SLOTS.values()}
        self.callback_slot = None
        self.sites[k.uipc["__default_cb"]] = ("dispatch", 2)
        self.sites[HANDLER] = ("handler", 2)
        for label, pcs in (
            ("allocated", (0x63864192, 0x63A59C58, 0x6394142E)),
            ("sent", (0x638641B2, 0x63A59C78, 0x638F21C6)),
            ("freed", (0x638641BC, 0x63A59C80, 0x63CD3B74)),
        ):
            self.sites.update({pc: (label, 1) for pc in pcs})
        self.calls, self.memory = [], []
        k.cpu.hook_add(UC_HOOK_CODE, self._code)
        k.cpu.hook_add(UC_HOOK_MEM_WRITE, self._allocation, begin=stock.SP - 36, end=stock.SP - 1)
        for start, end in ((stock.POOL, stock.POOL + stock.POOL_SIZE - 1), (CHANNEL, INHIBIT)):
            k.cpu.hook_add(UC_HOOK_MEM_READ | UC_HOOK_MEM_WRITE, self._memory, begin=start, end=end)

    def _allocation(self, cpu, _access, addr, size, value, _):
        if cpu.reg_read(arm.UC_ARM_REG_PC) == stock.UIPC_BASE + 0x2A94:
            self.calls.append(("allocated_block", addr, size, value))

    def _code(self, cpu, pc, _size, _):
        if pc in self.sites:
            name, n = self.sites[pc]
            args = tuple(cpu.reg_read(reg) for reg in stock.ARG_REGS[:n])
            self.calls.append((name, *args))
            if name == "osal_snd_sync_msg" and stock.POOL <= args[1] <= stock.POOL + stock.POOL_SIZE - 8:
                self.before_send = int.from_bytes(self.k.read(args[1] + 6, 2), "little")

    def _memory(self, cpu, access, addr, size, value, _):
        read = access == UC_MEM_READ
        if read:
            value = int.from_bytes(self.k.read(addr, size), "little")
        self.memory.append((cpu.reg_read(arm.UC_ARM_REG_PC), "R" if read else "W",
                            addr, size, value & ((1 << (8 * size)) - 1)))

    def run(self, entry, *args, end=None, frame=0):
        self.calls.clear()
        self.memory.clear()
        self.before_send = None
        saved = [self.k.cpu.reg_read(reg) for reg in CALLEE_SAVED_REGS]
        limit = {} if end is None else dict(bracket=(end, "prefix"), expected_stop="prefix")
        result = self.k.execute(entry | 1, *args, budget=4_000, **limit)
        check(self.k.cpu.reg_read(arm.UC_ARM_REG_SP), stock.SP - frame, "stack")
        check(self.k.words(stock.STACK + 4, 1), [0], "preemption depth")
        if end is None:
            check([self.k.cpu.reg_read(reg) for reg in CALLEE_SAVED_REGS], saved, "callee-saved registers")
        return result

    def accesses(self, addr, size, *extra):
        ranges = ((addr, size), *extra)
        return [row for row in self.memory
                if any(row[2] < a + n and row[2] + row[3] > a for a, n in ranges)]

    def queue_link(self, *steps):
        """Track the same callback cell across lookup, installation and release."""
        if self.callback_slot is None:
            pc = stock.UIPC_BASE + steps[0][0]
            self.callback_slot, = [a for site, _, a, _, _ in self.memory if site == pc]
        slot = self.callback_slot
        check(self.accesses(slot, 4), [(stock.UIPC_BASE + off, op, slot, 4, value)
                                       for off, op, value in steps], "UIPC queue callback link")

    def transfer(self, entry, handle, *args):
        result = self.run(entry, *args)
        p, status = verify_transfer(self.calls, entry, handle)
        self.queue_link((0x33D0, "R", handle))
        if handle:
            check(self.accesses(handle + 20, 8), [
                (stock.UIPC_BASE + 0x2458, "R", handle + 20, 4, HANDLER | 1),
                (stock.UIPC_BASE + 0x2460, "R", handle + 24, 4, 0),
            ], "indirect callback loads")
        for name in ("vpool_alloc", "__osal_snd_sync_msg", "vpool_free"):
            check(result["known_paths"].get(name), 1, name)
        return p, result["r0"], status


def verify_transfer(calls, entry, handle):
    size, flag, stack = {EC: (8, 1, 12), GET_D: (8, 1, 20), PUBLISH: (32, 0, 36)}[entry]
    p, = [row[2] for row in calls if row[0] == "osal_snd_sync_msg"]
    check(stock.POOL + 12 <= p <= stock.POOL + stock.POOL_SIZE - size, True, "message extent")
    expected = [("osal_valloc_msg_wait", QUEUE, stock.SP - stack, size, flag),
                ("allocated_block", stock.SP - stack, 4, p), ("allocated", 0), ("osal_snd_sync_msg", QUEUE, p)]
    if handle:
        expected += [("dispatch", p - 12, handle), ("handler", p, 0)]
    expected += [("sent", 0 if handle else NO_SERVICE), ("osal_free_msg", QUEUE, p), ("freed", 0)]
    check(calls, expected, "allocation, dispatch, status and release")
    return p, calls[-3][1]


def verify_read(events, p, unit, channel, expected, registered, ec):
    """Distinguish a real cache hit, invalid selector and unchanged allocator residue."""
    cmd, u, c = (0x6386419C, 0x638641A4, 0x638641AC) if ec else (0x63A59C60, 0x63A59C66, 0x63A59C6E)
    wanted = [(cmd, "W", p, 4, 0xFFF0), (u, "W", p + 4, 1, unit), (c, "W", p + 5, 1, channel)]
    if registered:
        wanted += [(HANDLER, "R", p, 4, 0xFFF0), (0x63A596A8, "R", p + 4, 1, unit)]
        if unit < 2:
            wanted.append((0x63A596B0, "R", p + 5, 1, channel))
        if unit < 2 and channel < 12:
            cell = CACHE + 2 * (12 * unit + channel)
            wanted += [(0x63A596C8, "R", cell, 2, expected), (0x63A596CC, "W", p + 6, 2, expected)]
        else:
            wanted.append((0x63A596BA, "W", p + 6, 2, 0xFFFF))
    if ec:
        wanted.append((0x638641B2, "R", p + 6, 2, expected))
    check(events, wanted, "ordered message and ADC cache accesses")


def read(t, handle, expected, *, diagnostic=None):
    if diagnostic is None:
        unit, channel = 0, 2
        p, result, status = t.transfer(EC, handle)
        check(t.accesses(CHANNEL, 16), [(0x638641A2, "R", UNIT, 4, 0), (0x638641AA, "R", CHANNEL, 4, 2)],
              "EC selector loads")
        check(result, expected, "EC result")
    else:
        unit, channel = diagnostic
        argv = stock.FIXTURE + 0x4000
        t.k.put(argv, GET_NAME, argv + 16, argv + 24)
        for offset, value in ((16, unit), (24, channel)):
            t.k.cpu.mem_write(argv + offset, str(value).encode("ascii") + b"\0")
        p, result, status = t.transfer(GET_D, handle, 3, argv)
        check(result, 0, "get_d return")
    events = t.accesses(p, 8, (CACHE, 48))
    verify_read(events, p, unit, channel, expected, bool(handle), diagnostic is None)
    return {"before_send": hex(t.before_send), "send": hex(status), "halfword": hex(events[-1][-1]),
            "return": hex(result), "block": hex(p)}


def prime(k, byte):
    # A previous owner fills and releases an actual allocation before the EC client starts.
    out = stock.FIXTURE + 0x3000
    check(k.execute(k.uipc["osal_valloc_msg_wait"], QUEUE, out, 8, 1)["r0"], 0, "prior allocation")
    p, = k.words(out, 1)
    check(stock.POOL + 12 <= p <= stock.POOL + stock.POOL_SIZE - 8, True, "prior block")
    k.execute(k.original["memset"], p, byte, 8)
    check(k.execute(k.uipc["osal_free_msg"], QUEUE, p)["r0"], 0, "prior release")
    check(k.read(p + 6, 2), bytes([byte, byte]), "allocator residue")
    return hex(p)


def register(t):
    # Stop on return from this queue's registration, before the next, unrelated registration.
    result = t.run(0x635DDB2E, end=0x63A59A1E, frame=24)
    check(result["r0"], 0, "ADC registration")
    semaphores = (0x7201DE, 0x7204C4, 0x720205, 0x720206)
    check(t.calls, [("osal_stat_sem", n) for n in semaphores] +
          [("osal_reg_sync_msg_queue_cb", QUEUE, HANDLE, HANDLER | 1, 0)], "ADC setup")
    check(t.k.read(CACHE, 48), b"\xff" * 48, "original ADC initialization")
    handle, = t.k.words(HANDLE, 1)
    check(stock.POOL <= handle <= stock.POOL + stock.POOL_SIZE - 28, True, "ADC callback handle")
    t.queue_link((0x3038, "R", 0), (0x3054, "W", handle))
    check(t.k.words(handle + 8, 1), [t.k.uipc["__default_cb"]], "UIPC dispatch")
    check(t.k.words(handle + 20, 2), [HANDLER | 1, 0], "registered Thumb endpoint")
    return handle


def publish(t, handle, ram):
    k = t.k
    # r3 starts at zero as set at 0x638f1e66. Only the original source-fill loop runs.
    t.run(0x638F1E86, end=0x638F1E96)
    check(t.accesses(SOURCE, 24), [(0x638F1E8E, "W", SOURCE + i, 2, 0xFFFF) for i in range(0, 24, 2)],
          "unit zero source initialization")
    t.run(PUBLISH)
    check((t.calls, t.accesses(STATE, 4), t.accesses(CACHE, 48)), ([], [(0x638F218A, "R", STATE, 4, 0)], []),
          "inactive publisher")
    if ram is None:
        return 0
    # Only import the publisher state and unit one's cache. Unit zero stays guest-produced.
    for a, n in ((UNIT, 4), (CHANNEL, 4), (SOURCE, 24), (CACHE, 24), (INHIBIT, 1)):
        check(ram[a - BASE:a - BASE + n] == k.read(a, n), True, f"E8146 field {a:#x}")
    check(struct.unpack_from("<I", ram, STATE - BASE)[0], 2, "E8146 publisher state")
    check(struct.unpack_from("<12H", ram, CACHE + 24 - BASE), (0x3FF,) * 12, "E8146 unit one")
    check(struct.unpack_from("<2I4xI", ram, 0x6439F174 - BASE), (0x638F21FD, 0x63A598DD, 0x68882700),
          "E8146 scan callbacks and ADC handle")
    for a, n in ((STATE, 4), (CACHE + 24, 24)):
        k.cpu.mem_write(a, ram[a - BASE:a - BASE + n])
    p, _, _ = t.transfer(PUBLISH, handle)
    check(t.accesses(STATE, 4), [(0x638F218A, "R", STATE, 4, 2)], "publisher state")
    check(t.accesses(INHIBIT, 1), [(0x63A59738, "R", INHIBIT, 1, 0)], "publication gate")
    check(t.accesses(p, 5), [(0x638F21B4, "W", p, 4, 0xFFF2), (0x638F21B8, "W", p + 4, 1, 0),
                             (HANDLER, "R", p, 4, 0xFFF2), (0x63A5973C, "R", p + 4, 1, 0)], "publisher header")
    check([a + j for _, op, a, n, _ in t.accesses(SOURCE, 24) if op == "R" for j in range(n)],
          list(range(SOURCE, SOURCE + 24)), "publisher source")
    reads = [row for row in t.accesses(p + 6, 24) if row[1] == "R"]
    check(reads, [(0x63A5974E, "R", p + 6 + i, 2, 0xFFFF) for i in range(0, 24, 2)], "publisher payload")
    writes = t.accesses(CACHE, 48)
    check(writes, [(0x63A59750, "W", CACHE + i, 2, 0xFFFF) for i in range(0, 24, 2)], "unit zero publication")
    return len(writes)


def configured(tree, ram=None):
    t = Trace(ensure_ready(tree.resolve(), ram))
    t.run(0x6386422E, end=0x63864246)
    check(t.calls, [("Backup_read_4Byte", 0xF90235), ("Backup_read_4Byte", 0xF90234)], "preset selectors")
    check(t.accesses(CHANNEL, 16), [(0x63864238, "W", UNIT, 4, 0), (0x63864244, "W", CHANNEL, 4, 2)],
          "selector stores")
    return t


def replay(tree: Path, snapshot: Path | None = None):
    ram = None if snapshot is None else stock.checked_input(snapshot, SNAPSHOTS[snapshot.name])
    t = configured(tree, ram)
    block = prime(t.k, 0xA5)
    absent = read(t, 0, 0xA5A5)
    handle = register(t)
    published = publish(t, handle, ram)
    # The firmware's get_d command parses decimal arguments and builds its own 0xfff0 requests.
    diagnostics = {}
    for unit in (0, 1):
        for channel in range(12):
            expected = 0x3FF if unit and ram is not None else 0xFFFF
            diagnostics[unit, channel] = read(t, handle, expected, diagnostic=(unit, channel))["halfword"]
    for pair in ((2, 0), (0, 12)):
        diagnostics[pair] = read(t, handle, 0xFFFF, diagnostic=pair)["halfword"]
    check(prime(t.k, 0x5A), block, "second prior owner")
    active = read(t, handle, 0xFFFF)
    removal = t.run(0x63A59AEC, end=0x63A59AFA, frame=24)
    check((removal["r0"], removal["known_paths"].get("free_cb")), (0, 1), "ADC unregistration")
    check(t.calls, [("osal_unreg_msg_queue_cb", QUEUE, handle)], "released callback")
    t.queue_link((0x2F54, "R", handle), (0x2F80, "W", 0))
    stale = read(t, 0, 0xFFFF)
    check([(r["block"], r["before_send"]) for r in (absent, active, stale)],
          [(block, "0xa5a5"), (block, "0x5a5a"), (block, "0xffff")], "EC block reuse")
    report = {"before": absent, "registered": active, "after": stale, "published_halfwords": published,
              "get_d_ch2": [diagnostics[unit, 2] for unit in (0, 1)], "get_d_cases": len(diagnostics)}
    if ram is None:
        # A separate CPU rules out dependencies on earlier sends, markers or diagnostics.
        fresh = configured(tree)
        report["first"] = read(fresh, register(fresh), 0xFFFF)
        check(report["first"]["before_send"], "0x0", "first unprimed allocation")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dev", type=Path, nargs="?", default=DEV)
    parser.add_argument("run60", type=Path, nargs="?", help="also check all three local E8146 snapshots")
    args = parser.parse_args()
    try:
        results = {"updater": replay(args.dev)}
        if args.run60:
            for name in SNAPSHOTS:
                results[name] = replay(args.dev, args.run60 / name)
    except FileNotFoundError as e:
        if Path(e.filename).name in SNAPSHOTS:
            parser.error(f"Missing {e.filename}. Supply the E8146 run60 archive or omit run60 for updater-only replay.")
        parser.error(f"Missing {e.filename}. Run python -m tools.research.unpack_firmware firmware/Update_ILCE6400V200.exe")
    except (ValueError, stock.ReplayBoundary) as e:
        parser.error(str(e))
    print(json.dumps(results, sort_keys=True))


if __name__ == "__main__":
    main()
