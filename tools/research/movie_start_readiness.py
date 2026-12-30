"""Replay the ILCE-6400 manual movie start decision in bounded ARM windows (E2400027).

Python drives Unicorn and reuses the E2749 Python ELF linker. Each window
executes original instructions up to a named boundary or its own return.
No service is patched and no call is skipped inside a window.
"""

from __future__ import annotations

import argparse
import hashlib
import itertools
import json
import struct
from collections import Counter
from pathlib import Path

from project_paths import PROJECT_ROOT
from tools.research import elf_linked_specs as linked
from tools.research.viewunified2_process_scope import VU2

DEV = (
    PROJECT_ROOT
    / "firmware/extracted_ILCE6400V200/firmware.tar_unpacked/0700_part_image/dev"
)
SETUP = (
    "Run python -m tools.research.unpack_firmware firmware/ILCE6400V200.exe "
    "and pass --dev PATH/TO/firmware.tar_unpacked/0700_part_image/dev"
)
TARGET = "libObj.so"
MWF = "libMWF.so"
RAM, STACK, END = 0x61000000, 0x6101FF00, 0x70000000
MODEL, MANAGER, STATUS = RAM + 0x2000, RAM + 0x4000, RAM + 0x5000
PARAM, BODY, SLOTS, ITEMS, MESSAGE = (RAM + i * 0x100 for i in range(0x60, 0x65))
REPLY, RESULT, CHOICE = RAM + 0x7000, RAM + 0x8000, RAM + 0x9000
U32 = 0xFFFFFFFF


def check(actual, expected, what: str) -> None:
    if actual != expected:
        raise ValueError(f"{what}: got {actual!r}, expected {expected!r}")


def ensure_ready(dev: Path, *, relocated: bool = False):
    """Build the original dependency closure in memory, rejecting missing or changed inputs."""
    for name in (VU2[0], "nflasha15_unpacked/lib/libObj.so"):
        if not (dev / name).is_file():
            raise ValueError(f"Missing {dev / name}. {SETUP}")
    try:
        view = linked.parse_module(dev / VU2[0])
        check(view.sha256, VU2[1], VU2[0])
        image = linked.LinkedImage(
            dev,
            TARGET,
            target_base=0x06000000 if relocated else 0x02000000,
            provider_base=0x18000000 if relocated else linked.PROVIDER_BASE,
        )
        check(len(image.modules), 42, "E2749 linked module count")
    except (OSError, ValueError, SystemExit, struct.error, IndexError, KeyError) as exc:
        raise ValueError(
            f"ILCE-6400 2.00 inputs at {dev} rejected ({exc}). {SETUP}"
        ) from exc
    return image, view


class Windows:
    """One read-only code image and an isolated writable arena for each trial."""

    def __init__(self, image, view, *, observed: bool) -> None:
        try:
            import unicorn as uc
            from unicorn import arm_const as arm
        except ImportError as exc:
            raise ValueError(
                "Install Unicorn with python -m pip install -r requirements.txt"
            ) from exc
        self.o = image.target.base
        self.m = image.by_name[MWF].base
        self.v = 0x40000000 if self.o == 0x02000000 else 0x48000000
        self.arm = arm
        self.regs = tuple(getattr(arm, f"UC_ARM_REG_R{i}") for i in range(13))
        cpu = self.cpu = uc.Uc(uc.UC_ARCH_ARM, uc.UC_MODE_THUMB)
        cpu.ctl_set_cpu_model(arm.UC_CPU_ARM_CORTEX_A9)
        for seg in image.regions:
            if seg.module not in (TARGET, MWF, "libc.so.6"):
                continue
            lo, hi = seg.low & ~4095, (seg.high + 4095) & ~4095
            cpu.mem_map(
                lo, hi - lo, uc.UC_PROT_READ | (uc.UC_PROT_EXEC if seg.flags & 1 else 0)
            )
            for page in range(lo >> 12, hi >> 12):
                if page in image.mem:
                    cpu.mem_write(page << 12, bytes(image.mem[page]))
        # The view windows stay within the file-backed executable segment.
        for va, off, size, memsz, flags in view.loads:
            if flags & 1:
                check(va % 4096, 0, "view mapping alignment")
                cpu.mem_map(
                    self.v + va,
                    (memsz + 4095) & ~4095,
                    uc.UC_PROT_READ | uc.UC_PROT_EXEC,
                )
                cpu.mem_write(self.v + va, view.data[off : off + size])
        cpu.mem_map(RAM, 0x20000, uc.UC_PROT_READ | uc.UC_PROT_WRITE)
        cpu.mem_map(END, 4096, uc.UC_PROT_READ | uc.UC_PROT_EXEC)
        cpu.reg_write(arm.UC_ARM_REG_SP, STACK)
        cpu.reg_write(arm.UC_ARM_REG_LR, END | 1)
        self.initial = cpu.context_save()
        self.windows = 0
        self.observed = observed
        self.reads: list[int] = []
        self.visits: Counter[int] = Counter()
        if observed:
            cpu.hook_add(uc.UC_HOOK_CODE, self._step)
            cpu.hook_add(
                uc.UC_HOOK_MEM_READ, self._read, begin=MODEL, end=MODEL + 0x3FF
            )

    def _step(self, cpu, pc, size, data):
        self.visits[pc] += 1

    def _read(self, cpu, op, address, size, value, data):
        self.reads.append(address - MODEL)

    def reg(self, i: int) -> int:
        return self.cpu.reg_read(self.regs[i])

    def get(self, p: int, n: int = 4) -> int:
        return int.from_bytes(self.cpu.mem_read(p, n), "little")

    def put(self, p: int, value: int) -> None:
        self.cpu.mem_write(p, struct.pack("<I", value))

    def clear(self) -> None:
        self.cpu.mem_write(RAM, bytes(0x20000))
        self.put(MODEL + 0x18, 0xD4)
        self.put(MODEL + 0x20, MANAGER)
        self.put(MODEL + 0x94, 1)
        self.put(MANAGER + 0x14, STATUS)

    def run(self, start: int, stop: int = END, **regs: int) -> int:
        """A single expected PC. No branch or return is supplied on failure."""
        import unicorn as uc

        cpu = self.cpu
        cpu.context_restore(self.initial)
        # A previous window may have translated straight through this
        # window's exit. Rebuild translation blocks for the current stop PC.
        cpu.ctl_flush_tb()
        cpu.mem_write(STACK - 0x400, bytes(0x500))
        for name, value in regs.items():
            cpu.reg_write(self.regs[int(name.removeprefix("r"))], value)
        self.visits.clear()
        self.reads.clear()
        try:
            cpu.emu_start(start | 1, stop, count=2048, timeout=1_000_000)
        except uc.UcError as exc:
            pc = cpu.reg_read(self.arm.UC_ARM_REG_PC)
            raise ValueError(
                f"ARM window {start:#x} faulted at {pc:#x}: {exc}"
            ) from exc
        check(cpu.reg_read(self.arm.UC_ARM_REG_PC), stop, f"{start:#x} boundary")
        self.windows += 1
        return self.reg(0)


def message(w: Windows, key: int, value: int, *, boolean: bool = False) -> int:
    """Use one five-slot allocation fixture and the guest's create, insert and copy code."""
    w.run(w.m + 0x229C8, r0=BODY + 12)
    w.put(BODY + 0x10, 5)
    w.put(BODY + 0x14, SLOTS)
    for i in range(5):
        w.put(SLOTS + 8 * i + 4, ITEMS + 8 * i)
    w.put(MESSAGE, BODY)
    w.run(w.m + (0x22DA8 if boolean else 0x23464), r0=PARAM, r1=value)
    add = w.m + 0x202E6
    check(w.run(add, r0=BODY, r1=key, r2=PARAM), 0, "ObjMsgBody::AddParam")
    check(w.run(add, r0=BODY, r1=key, r2=PARAM), 0xFFFF, "duplicate key")
    check(
        (w.get(BODY + 12), w.get(SLOTS), w.get(SLOTS + 4)), (1, key, ITEMS), "one slot"
    )
    check(
        bytes(w.cpu.mem_read(ITEMS, 8)), bytes(w.cpu.mem_read(PARAM, 8)), "typed copy"
    )
    return ITEMS


def completion(w: Windows, key: int, value: int, boolean: bool) -> str:
    """Stop at both mutex boundaries. The typed lookup runs without an OS result."""
    w.clear()
    item = message(w, key, value, boolean=boolean)
    w.run(w.o + 0x622A44, w.m + 0x1F14A, r0=MODEL, r1=MESSAGE)
    args = w.reg(4), w.reg(5), w.reg(6)
    check(args, (BODY, 8, 0x2001), "audio result request")
    w.run(w.m + 0x205FC, w.m + 0x2060A, r4=args[0], r5=args[1], r6=args[2])
    ptr = w.reg(5)
    valid = key == 0x2001 and not boolean
    check(ptr, item if valid else 0, "typed result address")
    if not valid:
        stop, label = 0x3FE464, "missing"
    elif value in (0, 4):
        stop, label = 0x622B72, "audio-ready"
    else:
        stop, label = 0x622B3E, "report"
    w.run(w.o + 0x622A5C, w.o + stop, r0=ptr, r4=MODEL, r6=MESSAGE)
    if valid:
        check(w.reg(0), value, "original unsigned getter")
        if w.observed:
            check(w.visits[w.m + 0x2349C], 1 if value == 0 else 2, "audio result reads")
    return label


def update(w: Windows, op: int) -> str:
    """Enter the observed caller for operations 4, 6 and 7. Others enter the common writer."""
    callers = {4: 0x62289E, 6: 0x622898, 7: 0x622B86}
    flags = bytearray(w.cpu.mem_read(MODEL + 0x318, 6))
    if op == 2:
        flags[1], flags[4], flags[5] = 1, 0, 0
    elif op in (4, 6):
        flags[4] = 1
    elif op in (7, 8, 26):
        flags[5] = int(op == 7)
    else:
        check(op, 28, "out-of-table control")
    end = 0x620514 if op in (2, 28) else 0x3FE7E4
    if op in callers:
        w.run(w.o + callers[op], w.o + end, r4=MODEL)
    else:
        w.run(w.o + 0x620078, w.o + end, r0=MODEL, r1=op)
    check(w.reg(6), op, "writer operation")
    check(w.cpu.mem_read(MODEL + 0x318, 6), flags, f"operation {op} flags")
    return flags.hex()


def manual_model(w: Windows) -> int:
    """Resolve the actual compact ID in the view and model through the linked strncmp."""
    w.clear()
    ids = []
    for address in (w.o + 0xF04707, w.v + 0x6688F0, w.o + 0xF25153):
        ids.append(w.run(w.o + 0x402DB4, r0=address))
    check(ids, [0xD4, 0xD4, 0xFFFFFFFE], "two @M0D4 strings and the @MFFE exception")
    for mode in (0, 1, 2):
        w.put(MODEL + 0x94, mode)
        end = 0x402DB4 if mode == 1 else 0x63339E
        w.run(w.o + 0x63135C, w.o + end, r4=MODEL, r6=0x25)
        if mode == 1:
            check(w.reg(0), w.o + 0xFA8292, "first named lookup")
    # The string table service itself is outside these windows.
    w.run(w.o + 0x6318B6, w.o + 0x6318BA, r9=ids[1], r0=ids[0] + 1)
    return ids[0]


def gate(w: Windows, flags: bytes, raw: int, model_id: int) -> str:
    """Begin with the observed manual-family numeric comparison."""
    w.clear()
    check(len(flags), 4, "four adjacent bytes")
    w.cpu.mem_write(MODEL + 0x31A, flags)
    w.put(STATUS + 4 * 0x4B, raw)
    if not flags[0]:
        why, end = "inactive", 0x63199C
    elif raw:
        why, end = "raw-log", 0x3FE464
    elif not all(flags):
        why, end = f"missing-{0x31A + flags.index(0):x}", 0x633442
    else:
        why, end = "check-4eb", 0x626598
    w.run(w.o + 0x6318B6, w.o + end, r0=model_id, r4=MODEL, r6=0x25, r9=model_id)
    if w.observed:
        seq = [0x31A]
        if flags[0]:
            seq.append(0x20)
            if not raw:
                for i, v in enumerate(flags[1:]):
                    seq.append(0x31B + i)
                    if not v:
                        break
        check(w.reads, seq, "ordered readiness loads")
    if why == "inactive":
        check(w.reg(6), U32, "inactive request")
    elif why == "check-4eb":
        check(w.reg(1), 0x4EB, "first external query")
    elif end == 0x633442:
        w.run(w.o + end, w.o + 0x626598, r4=MODEL)
        check(
            (w.reg(1), w.reg(9), w.reg(6)), (0x4EB, flags[2], flags[3]), "report inputs"
        )
    return why


def exclusion(w: Windows, value: int) -> int:
    """Construct a Boolean in isolation. No 0x4eb service is installed in the emulator."""
    w.clear()
    w.cpu.mem_write(MODEL + 0x31A, bytes([1] * 4))
    item = message(w, 0x1000, value, boolean=True)
    w.run(w.m + 0x205D0, w.m + 0x205DE, r4=BODY, r5=0x1000)
    check(w.reg(5), item, "Boolean lookup")
    given = w.run(w.o + 0x6265C0, w.o + 0x6265C6, r0=item)
    check(given, value, "original Boolean getter")
    # A new decision window starts with this explicit input. The first
    # diagnostic also queries 0x4eb, even when the branch is already decided.
    end = 0x633442 if given else 0x626598
    w.run(w.o + 0x63194C, w.o + end, r0=given, r4=MODEL, r6=w.o + 0xFA96ED)
    if end == 0x626598:
        check(w.reg(1), 0x4EB, "second external query")
    # Boundaries after each diagnostic query. Vary its input independently.
    for diagnostic in (0, 1):
        site = 0x633462 if given else 0x631972
        w.run(
            w.o + site, w.o + 0x3FE394, r0=diagnostic, r4=MODEL, r6=1, r8=0, r9=1, r10=1
        )
        check(
            (w.reg(2), w.reg(6)),
            (0x3B4, 0) if given else (0x3AD, 1),
            "result before log",
        )
    return w.reg(6)


def action(w: Windows, value: int) -> int | None:
    """Pass the original integer object between independent model and view windows."""
    w.clear()
    o, v = w.o, w.v
    w.run(v + 0x62D5E8, v + 0x1549F4, r4=v + 0x6688F0, r7=REPLY)
    check((w.reg(0), w.reg(1), w.reg(2)), (v + 0x6688F0, 0x25, REPLY + 4), "view query")
    w.run(v + 0x62D5F6, v + 0x1561CC, r7=REPLY)
    check((w.reg(1), w.reg(2)), (0x108, 1), "key and value type")
    w.run(o + 0x6319A6, o + 0x6319B6, r0=RESULT, r5=REPLY + 4, r6=value)
    check((w.reg(0), w.reg(1), w.reg(2)), (REPLY + 4, 0x108, RESULT), "reply insertion")
    check(
        (w.get(RESULT), w.get(RESULT + 4), w.get(RESULT + 16)),
        (o + 0xF05648, 1, value),
        "typed integer",
    )
    w.run(v + 0x62D600, v + 0x62D60A, r0=RESULT)
    check(w.reg(4), value, "view integer load")
    w.run(v + 0x602412, v + 0x60244C, r0=w.reg(4))
    yes = w.reg(4)
    check(yes, int(value == 1), "view equality")
    w.put(CHOICE, U32)
    w.run(v + 0x62290A, v + (0x622910 if yes else 0x622914), r0=yes, r6=CHOICE)
    check(w.get(CHOICE), 9 if yes else U32, "action output")
    if yes:
        w.run(v + 0x62801C, v + 0x612D34, r0=MODEL, r1=w.get(CHOICE))
        return 9
    return None


def matrix(w: Windows, reverse: bool) -> dict:
    def ordered(seq):
        values = list(seq)
        return values[::-1] if reverse else values

    identity = manual_model(w)
    result = {}
    for value in ordered((0, 1, 2, 3, 4, 5, 0x100, U32)):
        result[str(value)] = completion(w, 0x2001, value, False)
    result["wrong-key"] = completion(w, 0x2000, 0, False)
    result["wrong-type"] = completion(w, 0x2001, 0, True)
    writers = {}
    for before, op in ordered(itertools.product(range(4), (2, 4, 6, 7, 8, 26, 28))):
        w.clear()
        w.cpu.mem_write(MODEL + 0x318, bytes((1, 0, 1, 1, before >> 1, before & 1)))
        writers[f"{before}/{op}"] = update(w, op)
    guards = {}
    for a, b, c, d, raw in ordered(itertools.product((0, 1), repeat=5)):
        flags = bytes((a, b, c, d))
        guards[f"{flags.hex()}/{raw}"] = gate(w, flags, raw, identity)
    for i in range(4):
        flags = bytearray([1] * 4)
        flags[i] = 0xFF
        guards[f"{flags.hex()}/0"] = gate(w, bytes(flags), 0, identity)
    decisions = {str(x): exclusion(w, x) for x in ordered((0, 1))}
    view = {str(v): action(w, v) for v in ordered((0, 1, 2, 4, 255, 0x10001, U32))}
    return {
        "id": identity,
        "completion": result,
        "writers": writers,
        "flags": guards,
        "constructed_4eb": decisions,
        "actions": view,
        "windows": w.windows,
    }


def replay(dev: Path, *, reverse: bool = False) -> dict:
    image, view = ensure_ready(dev, relocated=reverse)
    first = matrix(Windows(image, view, observed=False), reverse)
    check(
        matrix(Windows(image, view, observed=True), not reverse),
        first,
        "observed versus unobserved",
    )
    names = sorted(f"{m.soname}={m.sha256}" for m in image.modules)
    return {
        "evidence": "E2400027",
        "view": view.sha256,
        "closure": hashlib.sha256("\n".join(names).encode()).hexdigest(),
        **first,
    }


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument(
        "--dev", type=Path, default=DEV, help="stock ILCE-6400 v2.00 dev tree"
    )
    p.add_argument(
        "--reverse",
        action="store_true",
        help="exchange traversal orders and relocate the images",
    )
    p.add_argument(
        "--tcg-log",
        type=Path,
        help="optional P43 probe JSONL from the same emulated process",
    )
    p.add_argument("--tcg-sha256", help="expected SHA-256 of the entire log")
    p.add_argument("--maps", type=Path, help="matching saved im.elf process maps")
    p.add_argument(
        "--attempts", type=int, help="expected number of movie recording attempts"
    )
    args = p.parse_args(argv)
    options = (args.tcg_log, args.tcg_sha256, args.maps, args.attempts)
    if any(v is not None for v in options) and any(v is None for v in options):
        p.error("pass --tcg-log, --tcg-sha256, --maps and --attempts together")
    try:
        result = replay(args.dev, reverse=args.reverse)
        if args.tcg_log is not None:
            from tools.research._movie_readiness_trace import validate

            result["trace"] = validate(*options, result)
    except (ValueError, OSError) as exc:
        p.error(str(exc))
    print(json.dumps(result, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
