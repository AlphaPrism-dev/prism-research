"""Replay the ILCE-6400 VPH format handoff in original Thumb code (E1300026).

Python connects the existing avcam image gate, Unicorn hooks and optional QEMU qtest socket.
The default run supplies explicit register inputs. QEMU mode routes the same CPU's bus
accesses to the board and advances virtual time separately. No camera or device files.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import struct
import subprocess
from contextlib import contextmanager
from pathlib import Path

import unicorn as uc
from unicorn import arm_const as arm

from project_paths import PROJECT_ROOT
from tools.research import avcam_leaf_specs as stock
from tools.research import qemu_runtime
from tools.research.inventory import digest
from tools.research.qemu_dwc3_composite_check import QTest

IMAGE = (PROJECT_ROOT / "firmware/extracted_ILCE6400V200/firmware.tar_unpacked"
         / "0700_part_image/dev/nflasha3_unpacked/av-cam.bin")
QUEUE, SERVICE, PUBLISH = 0x63A32D4C, 0x63A33C10, 0x63A32D6C
CONTROL, MANAGER = 0x6439CE00, 0x64496000
SIDE_FLAG = 0x6439D064
PORT = 0xF3440000
STATUS_PCS = (0x63A27E0E, 0x63A27E1E, 0x63A27E2E, 0x63A27E3E, 0x63A27E4E)
FORMAT = (0x108, 0x100, 0x1E4, 0x15C, 0x19C, 0x1EC)
OFFSETS = {*FORMAT, 0x40, 0x48, 0xC0, 0xC8, 0x118, 0x11C, 0x1E0}
MOVIE = (0x10, 0x21010000, 0x10002, 0x01090000, 0x01090000, 0x01090000)
PREVIEW = (0x10, 0x21000000, 2, 0, 0, 0)
RAM, STACK, END = 0x21000000, 0x2100FFF0, 0x22000000
REQUEST = RAM + 0xFF0
TICK_NS = 1_000_000_000 // 60
# The six control addresses observed in m16-24 (E6400008), in bus order.
M16_WRITES = "4feb44a22331e921d7fdaecafcd9cacd2f1c87318211a6b41c93d9e3b66268db"
# The later m25b-60 window also covers +0xc0, +0xc8 and +0x1e0.
FIRST_WRITES = "00418ee59442841978d88859f15860dbed80c668100d0a220ffb03127c861092"


def check(got, expected, label):
    if got != expected:
        raise ValueError(f"{label}: got {got!r}, expected {expected!r}")


def ensure_ready(image: Path = IMAGE) -> bytes:
    if not image.is_file():
        raise ValueError(f"Missing {image}. Run python -m tools.research.unpack_firmware "
                         "firmware/ILCE6400V200.exe and pass --image PATH/TO/av-cam.bin")
    try:
        return stock.load_image(image)
    except SystemExit as exc:
        raise ValueError(str(exc)) from exc


def board_binary(root: Path | None, pin: str | None) -> Path | None:
    if root is None and pin is None:
        return None
    if root is None or pin is None or not re.fullmatch(r"[a-f0-9]{64}", pin):
        raise ValueError("Supply both --qemu-dir and --system-sha256 (64 lowercase hex digits)")
    binary = qemu_runtime.qemu_binary(root.resolve())
    if not binary.is_file():
        raise ValueError(f"Missing {binary}. Build the ILCE-6400 board as in E1300026 "
                         "with ninja -C build qemu-system-arm")
    check(digest(binary), pin, "QEMU SHA-256")
    return binary


def fields(words):
    """Five different reads supply five fields, in instruction order."""
    if len(words) != 5 or any(not 0 <= w <= 0xFFFFFFFF for w in words):
        raise ValueError("Expected five 32-bit VPH status samples")
    return (words[0] >> 24 & 15, words[1] >> 16 & 15, words[2] >> 8 & 15,
            words[3] >> 4 & 1, words[4] & 7)


def verify_reads(reads):
    check(tuple(pc for pc, _ in reads), STATUS_PCS, "status read order")
    return fields([word for _, word in reads])


def write_digest(writes):
    """Ordered little-endian u32 tuples of instruction PC, VA, access size and value."""
    return hashlib.sha256(b"".join(struct.pack("<4I", *row) for row in writes)).hexdigest()


def cadence(tick):
    """Prediction for the opt-in board model, never fed to the board."""
    return (tick % 10 << 8) | (tick % 8)


class Replay:
    """Run the request writer and one display service invocation per step."""

    def __init__(self, image: bytes, board=None):
        self.board = board
        cpu = self.cpu = uc.Uc(uc.UC_ARCH_ARM, uc.UC_MODE_ARM)
        cpu.ctl_set_cpu_model(arm.UC_CPU_ARM_CORTEX_A9)
        cpu.mem_map(stock.BASE, (len(image) + 4095) & ~4095, uc.UC_PROT_READ)
        cpu.mem_write(stock.BASE, image)
        cpu.mem_protect(stock.BASE, 0x63DD6000 - stock.BASE, uc.UC_PROT_READ | uc.UC_PROT_EXEC)
        rw = uc.UC_PROT_READ | uc.UC_PROT_WRITE
        self.original = {}
        for page in (0x6439C000, 0x6439D000, 0x6439E000, MANAGER):
            self.original[page] = image[page - stock.BASE:page - stock.BASE + 4096]
            cpu.mem_protect(page, 4096, rw)
        cpu.mem_map(PORT, 4096, rw)
        cpu.mem_map(RAM, 65536, rw)
        cpu.mem_map(END, 4096, uc.UC_PROT_READ | uc.UC_PROT_EXEC)
        cpu.reg_write(arm.UC_ARM_REG_SP, STACK)
        cpu.reg_write(arm.UC_ARM_REG_LR, END | 1)
        self.initial = cpu.context_save()
        cpu.hook_add(uc.UC_HOOK_CODE, self._code)
        cpu.hook_add(uc.UC_HOOK_MEM_READ | uc.UC_HOOK_MEM_WRITE, self._bus,
                     begin=PORT, end=PORT + 4095)
        self.reset()

    def _put(self, address, value, size=4):
        self.cpu.mem_write(address, value.to_bytes(size, "little"))

    def _get(self, address, size=4):
        return int.from_bytes(self.cpu.mem_read(address, size), "little")

    def reset(self, *, side_flag=1):
        for page, data in self.original.items():
            self.cpu.mem_write(page, data)
        self.cpu.mem_write(RAM, bytes(65536))
        self.cpu.mem_write(PORT, bytes(4096))
        # Selected preview fields from the x1-24 / x4-none cuts, not a RAM snapshot.
        for off, value in ((0x80, 1), (0x88, 4), (0x90, 0), (0x98, 1), (0x9C, 4),
                           (0xCC, 4), (0xD4, 0), (0xD8, 4), (0xDC, 0)):
            self._put(CONTROL + off, value)
        for off, value in ((0x25, 0), (0x26, 0), (0x44, 2), (0x45, 2)):
            self._put(MANAGER + off, value, 1)
        # The load at 0x63a34dd0 returned one to 0x63a334d2 in m26-60.
        self._put(SIDE_FLAG, side_flag)
        for off, value in ((0x40, 0x70077), (0x48, 0x10010B77), (0x100, 0x21000000), (0x108, 0x10)):
            self._put(PORT + off, value)
            if self.board:
                self.board.writel(PORT + off, value)

    def _code(self, _cpu, pc, _size, _):
        if not stock.BASE + 0x1000 <= pc < 0x63DD6000:
            raise ValueError(f"Execution outside the pinned text at {pc:#x}")
        self.pcs.append(pc)

    def _bus(self, cpu, op, address, size, value, _):
        off = address - PORT
        pc = cpu.reg_read(arm.UC_ARM_REG_PC)
        if off not in OFFSETS or size != 4:
            raise ValueError(f"Unexpected VPH access at {pc:#x}: {address:#x}/{size}")
        if op == uc.UC_MEM_WRITE:
            if off in (0x118, 0x11C):
                raise ValueError(f"Unexpected status write at {pc:#x}")
            self.writes.append((pc, address, size, value))
            if self.board:
                self.board.writel(address, value)
            return
        if self.board:
            if off == 0x11C and self.reads and self.advance_between:
                tick_board(self.board)
            word = self.board.readl(address)
            self._put(address, word)
        elif off == 0x11C:
            if len(self.reads) >= len(self.samples):
                raise ValueError("Unexpected status read")
            word = self.samples[len(self.reads)]
            self._put(address, word)
        if off == 0x11C:
            self.reads.append((pc, self._get(address)))

    def _invoke(self, entry):
        cpu = self.cpu
        cpu.context_restore(self.initial)
        cpu.reg_write(arm.UC_ARM_REG_R0, REQUEST if entry == QUEUE else 1)
        cpu.emu_start(entry | 1, END, count=12000, timeout=1_000_000)
        check((cpu.reg_read(arm.UC_ARM_REG_PC), cpu.reg_read(arm.UC_ARM_REG_SP)),
              (END, STACK), f"return from {entry:#x}")

    def step(self, request=None, *, samples=(), advance_between=False):
        if request not in (None, 4, 6):
            raise ValueError("Expected a preview or movie request")
        if samples:
            fields(samples)
            if self.board:
                raise ValueError("A board run reads its own status")
        if advance_between and not self.board:
            raise ValueError("Only a board run has a virtual clock")
        self.pcs, self.reads, self.writes = [], [], []
        self.samples, self.advance_between = samples, advance_between
        if request is not None:
            self._put(REQUEST, request)
            self._invoke(QUEUE)
            check(self.pending(), (1, request), "queued request")
        self._invoke(SERVICE)
        if samples:
            check(tuple(w for _, w in self.reads), tuple(samples), "sample consumption")
        return self._get(CONTROL + 0x88)

    def pending(self):
        return self._get(CONTROL + 0xD4, 1), self._get(CONTROL + 0xD8)

    def state(self):
        return (self._get(CONTROL + 0x88), self._get(CONTROL + 0x9C),
                self._get(CONTROL + 0xCC), self._get(MANAGER + 0x25, 2),
                self._get(MANAGER + 0x44, 1), self._get(MANAGER + 0x45, 1))

    def control_words(self):
        read = self.board.readl if self.board else self._get
        return tuple(read(PORT + off) for off in FORMAT)

    def start(self, *, first=True):
        check(self.step(6), 6, "movie output")
        check(self.state(), (6, 6, 6, 0, 0, 8), "movie state")
        check(self.pending(), (0, 6), "request consumed")
        check(self.control_words(), MOVIE, "movie controls")
        check((len(self.writes), len(self.reads)), (44, 0), "movie accesses")
        check(self.pcs.count(0x63A334D8), 0, "side branch")
        selected = [row for row in self.writes if row[1] - PORT in FORMAT]
        check(len(selected), 41, "selected writes")
        if first:
            check(write_digest(selected), M16_WRITES, "m16-24 write sequence")
            check(write_digest(self.writes), FIRST_WRITES, "m25b-60 write sequence")
        return write_digest(self.writes)

    def check_return(self, passed):
        snapshot = verify_reads(self.reads)
        check(tuple(self.cpu.mem_read(MANAGER + 0x2D, 5)), snapshot, "sample bytes")
        check(self.pcs.count(0x63A33066), 1, "low comparison")
        check(self.pcs.count(0x63A3306A), int(snapshot[4] == 7), "high comparison")
        check(self.pcs.count(PUBLISH), int(passed), "format handoff")
        check(self.state(), (4 if passed else 6, 4, 4, 0 if passed else 0x101, 0, 23),
              "return state")
        check(self.control_words(), PREVIEW if passed else MOVIE, "return controls")
        check(len(self.writes), 42 if passed else 0, "return writes")
        return snapshot


def replay(image: bytes, *, reverse=False):
    """Run each steady value from the same preview state, then exercise transitions."""
    cpu = Replay(image)
    check(cpu.step(4), 4, "unchanged request")
    check((cpu.reads, cpu.writes, cpu.state()), ([], [], (4, 4, 4, 0, 2, 2)), "unchanged")
    first = cpu.start()
    # An uninitialized word produced two extra writes in the first experiment.
    # Value 2 distinguishes a compare with 1 from a test for any nonzero value.
    for flag in (0, 2):
        cpu.reset(side_flag=flag)
        check(cpu.step(6), 6, "side flag control")
        check(cpu.pcs.count(0x63A334D8), 1, "side helper")
        check(write_digest(cpu.writes[:-2]), first, "common writes")
        check(cpu.writes[-2:], [(0x63A25F5E, PORT + 0x40, 4, 0x10000),
                                (0x63A25F76, PORT + 0x48, 4, 0x100)], "two extra writes")
    results = []
    for case in range(255, -1, -1) if reverse else range(256):
        cpu.reset()
        cpu.start()
        word = ((case >> 3 & 15) << 8) | (case & 7)
        if case & 128:
            word |= 0xFFFFF0F8  # All bits outside the two comparisons.
        passed = word & 0xF07 == 0x907
        output = cpu.step(4, samples=[word] * 5)
        cpu.check_return(passed)
        results.append((word, output, len(cpu.writes)))
    accepted = sorted(w for w, result, _ in results if result == 4)
    check(accepted, [0x907, 0xFFFFF9FF], "passing samples")

    # The control with the correct pair on four of the five reads fails.
    # A sequence with the pair on none of them succeeds.
    split = []
    for words, passed in (([0x0F000000, 0x10000, 0x900, 0x10, 7], True),
                          ([0x907, 0x907, 7, 0x907, 0x907], False)):
        cpu.reset()
        cpu.start()
        split.append(cpu.step(4, samples=words))
        cpu.check_return(passed)

    cpu.reset()
    cpu.start()
    outputs = []
    for request, word, pending in ((4, 0, (0, 4)), (6, 7, (1, 6)), (None, 0x907, (1, 6))):
        outputs.append(cpu.step(request, samples=[word] * 5))
        cpu.check_return(word == 0x907)
        check(cpu.pending(), pending, "pending command behind branch 23")
    back = write_digest(cpu.writes)
    again = cpu.start(first=False)
    outputs.append(cpu.state()[0])
    check(outputs, [6, 6, 4, 6], "pending request promoted on following call")

    # Bit 28 of +0x118 gates the forward transition independently.
    cpu.reset()
    cpu._put(PORT + 0x118, 1 << 28)
    check(cpu.step(6), 4, "forward busy")
    check((cpu.state(), cpu.writes), ((4, 6, 6, 0x101, 0, 8), []), "busy state")
    cpu._put(PORT + 0x118, 0)
    check(cpu.step(), 6, "forward retry")
    check(write_digest(cpu.writes), first, "retried program")
    cpu._put(PORT + 0x118, 1 << 28)
    cpu.step(4, samples=[0x907] * 5)
    cpu.check_return(True)
    return {
        "steady": {"trials": len(results), "passed_gate": len(accepted), "accepted": accepted},
        "split": {"output_modes": split},
        "pending": {"outputs": outputs},
        "writes": {"m16_selected": M16_WRITES, "first": first, "return": back, "again": again},
        "forward_busy": {"outputs": [4, 6, 4]},
        "side_flag": {"writes_by_value": [46, 44, 46]},
    }


def tick_board(board):
    answer = board.cmd(f"clock_step {TICK_NS}")
    if not re.fullmatch(r"OK \d+", answer):
        raise ValueError(f"Unexpected virtual clock response {answer!r}")


@contextmanager
def board_session(binary, enabled):
    """Start an empty machine, without disks, network, guest images or a running CPU."""
    with qemu_runtime.socket_tempdir("vph") as tmp:
        endpoint = tmp / "qtest"
        args = [str(binary), "-M", "sony-a6400,movie-codec-hle=on,audio-io=on,movie-60p-clock=on",
                "-accel", "qtest", "-display", "none", "-serial", "none", "-monitor", "none",
                "-net", "none", "-qtest", f"unix:{endpoint},server=on,wait=off", "-qtest-log", "none"]
        if enabled:
            args.extend(["-global", "cxd90014-vph.movie-24p-cadence=on"])
        with subprocess.Popen(args, cwd=tmp, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL) as proc:
            try:
                board = QTest(endpoint)
                try:
                    yield board
                finally:
                    board.close()
            finally:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()


def _cycle(cpu, *, enabled, first, skip_first_pulse=False):
    program = cpu.start(first=first)
    for tick in range(81):
        if tick:
            tick_board(cpu.board)
        if skip_first_pulse and tick == 39:
            continue
        expected = cadence(tick) if enabled else 0
        output = cpu.step(4 if tick == 0 else None)
        check([word for _, word in cpu.reads], [expected] * 5, "virtual status")
        cpu.check_return(expected == 0x907)
        if output == 4:
            check(cpu.board.readl(PORT + 0x11C), 0, "inactive cadence")
            return tick, program, write_digest(cpu.writes)
    return None, program, None


def board_trials(image, binary):
    with board_session(binary, False) as board:
        off, default_program, _ = _cycle(Replay(image, board), enabled=False, first=True)
        check(off, None, "default at ticks 0 through 80")
    with board_session(binary, True) as board:
        cpu = Replay(image, board)
        first, start, back = _cycle(cpu, enabled=True, first=True)
        later, again, later_back = _cycle(cpu, enabled=True, first=False, skip_first_pulse=True)
        check((first, later), (39, 79), "accepted ticks")
        check(default_program, start, "default and opt-in programs")
        check(later_back, back, "return programs")

        # Deliberately advance one tick between consecutive reads of +0x11c.
        # This is a timing counterexample, not an observed interrupt schedule.
        cpu.start(first=False)
        for _ in range(27):
            tick_board(board)
        check(cpu.step(4, advance_between=True), 4, "five-tick read")
        words = [word for _, word in cpu.reads]
        check(words, list(map(cadence, range(27, 32))), "ticks 27 to 31")
        cpu.check_return(True)
    return {
        "default": {"last_tick": 80, "return_tick": off},
        "opt_in": {"return_ticks": [first, later], "split_words": words},
        "programs": {"first": start, "return": back, "again": again},
    }


def trace_inputs(events, cycles):
    """Align the service and publication probes with one original MMIO sequence per request."""
    if not 1 <= cycles <= 32:
        raise ValueError("Expected 1 to 32 recorded cycles")
    sites = {"write_cmd": QUEUE, "manager": SERVICE, "publish": PUBLISH,
             "return23": 0x63A33038, "sampled": 0x63A33052, "flag_cmp": 0x63A334D2}
    hits = dict.fromkeys(sites, 0)
    expected = [0, 4] + [6, 4] * cycles
    groups = []
    current = reads = None
    for event in events:
        if event["type"] == "mem":
            if current is None or len(groups) < 2:
                continue
            address = int(event["pa"], 16)
            if address - PORT not in OFFSETS:
                continue
            pc, word = int(event["pc"], 16), int(event["val"], 16)
            if event["rw"] == "W":
                check((int(event["va"], 16), event["size"], event["repeat"]),
                      (address, 4, 1), "VPH store")
                current["writes"].append((pc, address, 4, word))
            elif reads is not None and address == PORT + 0x11C:
                check((int(event["va"], 16), event["size"], event["repeat"], event["rw"]),
                      (address, 4, 1, "R"), "VPH load")
                reads.append((pc, word))
            continue
        check(event["type"], "probe_hit", "trace event")
        name = event["id"]
        if name not in sites:
            continue
        hits[name] += 1
        check((int(event["va"], 16), event["hit"]), (sites[name], hits[name]), name)
        if name == "write_cmd":
            if current is not None or len(groups) == len(expected):
                raise ValueError("Unexpected or overlapping request")
            arg, = event["deref"]
            check(int(arg["addr"], 16), int(event["regs"]["r0"], 16), "queue argument")
            mode = expected[len(groups)]
            check(bytes.fromhex(arg["hex"]), mode.to_bytes(4, "little"), "request order")
            current = {"mode": mode, "writes": [], "samples": [], "calls": 0, "flags": []}
        elif current is None:
            raise ValueError(f"{name} outside a request")
        elif name == "manager":
            current["calls"] += 1
        elif name == "flag_cmp":
            current["flags"].append(int(event["regs"]["r0"], 16))
        elif name == "return23":
            if reads is not None or current["mode"] != 4:
                raise ValueError("Unexpected branch 23 entry")
            reads = []
        elif name == "sampled":
            if reads is None:
                raise ValueError("Status snapshot without branch entry")
            arg, = event["deref"]
            check(int(arg["addr"], 16), MANAGER + 0x2D, "snapshot address")
            check(bytes.fromhex(arg["hex"]), bytes(verify_reads(reads)), "snapshot fields")
            current["samples"].append([word for _, word in reads])
            reads = None
        elif name == "publish":
            if reads is not None:
                raise ValueError("Incomplete status sample")
            check(current["flags"], [1] if current["mode"] == 6 else [], "observed flag")
            calls = len(current["samples"]) if len(groups) >= 2 and current["mode"] == 4 else 1
            if not calls:
                raise ValueError("Missing return samples")
            check(current["calls"], calls, "observed service calls")
            groups.append(current)
            current = None
    check(len(groups), len(expected), "published requests")
    return groups[2:]


def trace_replay(image, path, pin, cycles):
    """Use only the five observed inputs per return call, never its store values."""
    check(digest(path), pin, "TCG SHA-256")
    with path.open("rb") as stream:
        groups = trace_inputs((json.loads(line) for line in stream), cycles)
    cpu = Replay(image)
    result = []
    for i, group in enumerate(groups):
        if group["mode"] == 6:
            cpu.start(first=i == 0)
        else:
            for index, words in enumerate(group["samples"]):
                cpu.step(4 if index == 0 else None, samples=words)
                cpu.check_return(index == group["calls"] - 1)
        check(cpu.writes, group["writes"], "ordered writes through publication")
        result.append({"mode": group["mode"], "calls": group["calls"],
                       "writes": len(cpu.writes), "sha256": write_digest(cpu.writes)})
    check(digest(path), pin, "TCG SHA-256 after run")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", type=Path, default=IMAGE, help="stock ILCE-6400 v2.00 av-cam.bin")
    parser.add_argument("--reverse", action="store_true", help="reverse the steady trials")
    parser.add_argument("--qemu-dir", type=Path, help="also drive a local qtest board via original bus accesses")
    parser.add_argument("--system-sha256", help="expected local build/qemu-system-arm SHA-256")
    parser.add_argument("--tcg-log", type=Path, help="also replay an E1300026 full-system trace")
    parser.add_argument("--tcg-sha256", help="expected SHA-256 of the entire JSONL file")
    parser.add_argument("--cycles", type=int, help="complete 4 to 6 to 4 cycles expected in the trace")
    args = parser.parse_args(argv)
    if any(v is not None for v in (args.tcg_log, args.tcg_sha256, args.cycles)):
        if not (args.tcg_log and args.tcg_sha256 and args.cycles):
            parser.error("Supply --tcg-log, --tcg-sha256 and --cycles together")
        if not args.tcg_log.is_file():
            parser.error(f"Missing {args.tcg_log}. Capture the E1300026 VPH probes in QEMU first.")
    try:
        binary = board_binary(args.qemu_dir, args.system_sha256)
        image = ensure_ready(args.image)
        result = replay(image, reverse=args.reverse)
        result.update(image=stock.IMAGE_SHA256, unicorn=uc.__version__)
        if args.tcg_log:
            result["tcg"] = trace_replay(image, args.tcg_log, args.tcg_sha256, args.cycles)
            result["tcg_sha256"] = args.tcg_sha256
        if binary:
            result["board"] = board_trials(image, binary)
            check(digest(binary), args.system_sha256, "QEMU SHA-256 after run")
            result["board"]["system_sha256"] = args.system_sha256
            for name, value in result["board"]["programs"].items():
                check(value, result["writes"][name], f"{name} program on both buses")
    except (OSError, RuntimeError, ValueError, KeyError, TypeError, uc.UcError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
