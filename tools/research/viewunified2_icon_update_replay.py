"""Replay icon update exports of the ILCE-6400 2.00 viewUnified2.so.

Python: a batch for the existing Unicorn harness in ``libobj_widget_replay``. These exports set a flag or
a mode, call one of the icon's own routines and may clear the flag again. The rule for each is that list
of steps. The harness runs the steps one by one from the same state, with the original routines, and
the export must make the same calls and leave the same memory. What a routine does inside is not a
claim of these records. Icons load real images: the original resource manager reads the updater's files.
"""

from __future__ import annotations

import hashlib
import struct
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

if __package__ in (None, ""):
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tools.research import libobj_widget_replay as first
from tools.research.libobj_widget_replay import Case, Export, ReplayError, Shadow, UiMachine, base

MAP_DIR = first.MAP_DIR.parent / "viewunified2-map"
SHARDS = {"V2E": "V2E_playback_index_rating.json", "V9R": "V9R_residue.json"}
OBJ, VU = base.OBJ_BASE, base.VU_BASE
Widgets = dict[str, int]
Info = dict[int, dict[int, "int | bool | bytes"]]

DATA_DIR = "nflasha15_unpacked/share/app"
DATA_FILES = {
    "fontlist.dat": "8bbce5ce2949bcaf48d2fd954cf9df5da8ee923a1bd87686f5948c6b499ffa9c",
    "global.xdb": "1bebb77dfaf1ee2cb0b1a3c2acd9429875f512b563dd528b849612af518bfa43",
    "image_EVF.uxc": "76e1df60cf627a29926fb4d162643df7227686fba796ab8ceae953f7a32ca4b9",
    "image_cmn_169.uxc": "1a8f14c7b30ed0878aca2b50047dc5106e8712844c6e2fc3402a7fb50302972c",
    "string_english.uxc": "b62c58521eca7b0443c5e570aaf8554ae5b05d94f46940dce7d9bc01a94b2921",
}
FILE_AREA = 0x68000000

# libObj.so
RESOURCE_CREATE, RESOURCE_POINTER = 0x5E9F48, 0x13EF660
LOG_MASK = 0x1389EAC
NUMBER_PARAM, BLOB_PARAM = 0x345604, 0x350AB8
OVERRIDE_REMOVE = 0x41C768
SET_DATABASE = "_ZN2ux6resmgr15ResourceManager11setDatabaseEPKc"
IMAGE_SIZE = "_ZN2ux6resmgr15ResourceManager12getImageSizeEjRtS2_"
SHOW = "_ZN20LayoutableWidgetBase12setDispStateEb"
# viewUnified2.so
FLAG_PARAM = 0x15810C
SET_IMAGE = 0x575C40
STILL_MODEL = ("_ZN17CmnModelAndTreeId11getInstanceEv", "_ZN17CmnModelAndTreeId25getCurrentStillRecModelIdEv")
# Model names, by the address of the string that the exports pass.
PLAYBACK, OTHER, PANORAMA_A, PANORAMA_B = 0x666E9B, 0x7BA552, 0x7BBF1D, 0x7BBF23
PLAY_STATE, DISPLAY = 0x666ED0, 0x667129

Steps = Callable[["Recorder", int], "int | None"]


class IconMachine(UiMachine):
    """The widget process plus the updater's resource files, served read-only."""

    data_files = DATA_FILES

    def __init__(self, fw_dev_dir: Path) -> None:
        self.data_dir = fw_dev_dir / DATA_DIR
        self.files: dict[int, tuple[str, bytes]] = {}
        self.offsets: dict[int, int] = {}
        self.free_area = FILE_AREA
        self.expected: tuple[int, int, list[tuple[Any, ...]]] | None = None
        super().__init__(fw_dev_dir)

    def snapshot(self) -> Any:
        """The state with the open files, so that a file first opened in a case is opened again in the next run."""
        return super().snapshot(), (dict(self.files), dict(self.offsets), self.free_area)

    def restore(self, state: Any) -> None:
        inner, (files, offsets, area) = state
        super().restore(inner)
        if self.free_area > area:
            self.uc.mem_unmap(area, self.free_area - area)
        self.files, self.offsets, self.free_area = dict(files), dict(offsets), area

    # --- operating system services ---
    def _on_interrupt(self, uc: Any, number: int, data: Any) -> None:
        a = self.a
        service = uc.reg_read(a.UC_ARM_REG_R7)
        r = [uc.reg_read(a.UC_ARM_REG_R0 + i) for i in range(6)]
        result = self.serve(uc, service, r) if number == 2 else None
        if result is None:
            super()._on_interrupt(uc, number, data)
        else:
            uc.reg_write(a.UC_ARM_REG_R0, result & 0xFFFFFFFF)

    def serve(self, uc: Any, service: int, r: list[int]) -> int | None:
        if service == 5 and not r[1] & 3:  # open for reading
            name = bytes(uc.mem_read(r[0], 128)).split(b"\0")[0].decode("ascii").rsplit("/", 1)[-1]
            if not (self.data_dir / name).is_file():
                return -2  # the updater has no such file
            if name not in self.data_files:
                return None
            raw = (self.data_dir / name).read_bytes()
            if hashlib.sha256(raw).hexdigest() != self.data_files[name]:
                raise ReplayError(f"{name}: SHA-256 does not match the pinned updater file")
            handle = 20 + len(self.files)
            self.files[handle], self.offsets[handle] = (name, raw), 0
            return handle
        if service == 192:  # mmap2, anonymous or of an open file
            size = (r[1] + 0xFFF) & ~0xFFF
            address, self.free_area = self.free_area, self.free_area + size
            uc.mem_map(address, size)
            if r[4] in self.files:
                uc.mem_write(address, self.files[r[4]][1][r[5] * 4096:r[5] * 4096 + r[1]])
            return address
        if service in (159, 160):  # Linux priority range: 1 to 99 for the two real-time classes, else 0
            return {159: 99, 160: 1}[service] if r[0] in (1, 2) else 0
        if service == 91 and FILE_AREA <= r[0] < self.free_area:  # munmap: the area is not used again
            return 0
        if r[0] not in self.files:
            return None
        raw, at = self.files[r[0]][1], self.offsets[r[0]]
        if service == 3:  # read
            part = raw[at:at + r[2]]
            uc.mem_write(r[1], part)
            self.offsets[r[0]] += len(part)
            return len(part)
        if service == 197:  # fstat64
            status = bytearray(104)
            struct.pack_into("<I", status, 16, 0o100444)
            struct.pack_into("<Q", status, 48, len(raw))
            struct.pack_into("<I", status, 56, 4096)
            uc.mem_write(r[1], bytes(status))
            return 0
        return 0 if service == 6 else None  # close

    # --- set-up ---
    def bring_up_thread_data(self, fw_dev_dir: Path) -> None:
        """Do what the program loader does for libc's per-thread data. Number parsing needs it."""
        from elftools.elf.elffile import ELFFile

        name, part, load, _digest = next(row for row in base.LIBS if row[0].startswith("libc-"))
        with (fw_dev_dir / f"{part}_unpacked" / "lib" / name).open("rb") as handle:
            elf = ELFFile(handle)
            image = next(s for s in elf.iter_segments() if s["p_type"] == "PT_TLS")
            block = bytes(self.uc.mem_read(load + image["p_vaddr"], image["p_filesz"]))  # already relocated
            block += bytes(image["p_memsz"] - image["p_filesz"])
            symbols = elf.get_section_by_name(".dynsym")
            offsets = [(r["r_offset"], symbols.get_symbol(r["r_info_sym"])["st_value"] if r["r_info_sym"] else 0)
                       for r in elf.get_section_by_name(".rel.dyn").iter_relocations() if r["r_info_type"] == 19]
        self.uc.mem_write(base.TLS_POINTER + 8, block)
        for slot, value in offsets:
            self.put(load + slot, self.get(load + slot) + value + 8)

    def bring_up_resources(self) -> None:
        self.put(OBJ + LOG_MASK, 0)  # Sony's own switch for its log messages: all off
        self.uc.hook_add(self.u.UC_HOOK_CODE, self._no_thread, begin=self.exports["pthread_create"] & ~1,
                         end=self.exports["pthread_create"] & ~1)
        self.must(OBJ + RESOURCE_CREATE | 1, 0)
        if self.run(SET_DATABASE, self.text(b"global.xdb")) != 1 or not self.get(OBJ + RESOURCE_POINTER):
            raise ReplayError("the resource database did not open")
        size = self.alloc(4)
        for image in (0x205C06A, 0x20E8080):  # opens both image files before any case runs
            if self.run(IMAGE_SIZE, image, size, size + 2) != 1:
                raise ReplayError(f"image 0x{image:x} has no size")
        manager, models = self.get(first.requests.VIEW_MANAGER_POINTER), self.alloc(0x200)
        self.put(manager + 0x18, models)  # an empty table: the application registered no model
        self.put(models + 0x94, models + 0x8C)
        self.put(models + 0x98, models + 0x8C)
        self.put(self.exports["pViewManager"], manager)

    def _no_thread(self, uc: Any, _address: int, _size: int, _data: Any) -> None:
        """Report success without a second thread. The two loader threads have no work here."""
        uc.reg_write(self.a.UC_ARM_REG_R0, 0)
        uc.reg_write(self.a.UC_ARM_REG_PC, uc.reg_read(self.a.UC_ARM_REG_LR))

    def text(self, value: bytes) -> int:
        address = self.alloc(len(value) + 1)
        self.uc.mem_write(address, value)
        return address

    def forget(self, name: int, info: Info) -> None:
        """Remove stored answers again, so that the question reaches the empty model table."""
        for number in info:
            self.must(OBJ + OVERRIDE_REMOVE | 1, self.run("_ZN11IdGenerator3GetEPKc", name), number, 0)

    def store(self, name: int, info: Info) -> None:
        """Store what a model would answer, through libObj.so's own override table."""
        model = self.run("_ZN11IdGenerator3GetEPKc", name)
        for number, params in info.items():
            plist = self.alloc(0x40)
            self.run("_ZN9ParamListC1Ej", plist, 0)
            for param, value in params.items():
                entry = self.alloc(0x20)
                if isinstance(value, bytes):
                    data = self.alloc(len(value))
                    self.uc.mem_write(data, value)
                    self.must(OBJ + BLOB_PARAM | 1, entry, data, len(value))
                elif isinstance(value, bool):
                    self.must(VU + FLAG_PARAM | 1, entry, value)
                else:
                    self.must(OBJ + NUMBER_PARAM | 1, entry, value)
                self.run("_ZN9ParamList3addEmP9ParamBase", plist, param, entry)
            if self.must(OBJ + base.MODEL_INFO_OVERRIDE | 1, model, number, plist, 0) != 1:
                raise ReplayError("model-info override setter refused the ParamList")

    # --- the check of the calls ---
    def call(self, entry: int, *args: int) -> tuple[str, int]:
        if self.expected is None:
            return super().call(entry, *args)
        (watch, size, wanted), self.expected = self.expected, None
        seen: list[tuple[Any, ...]] = []
        begin = entry & ~1

        def arrived(uc: Any, address: int, _size: int, _data: Any) -> None:
            back = uc.reg_read(self.a.UC_ARM_REG_LR) & ~1
            if begin <= back <= begin + size or back == base.SENTINEL:
                due = wanted[len(seen):len(seen) + 1]  # the call that comes next; else any call of this routine
                shape = next(row[2:] for row in (*due, *wanted) if row[0] == address)
                given: list[Any] = [uc.reg_read(self.a.UC_ARM_REG_R0 + i) for i in range(4)]
                given += self.words(uc.reg_read(self.a.UC_ARM_REG_SP), max(len(shape) - 4, 0))
                del given[len(shape):]
                for i, value in enumerate(shape):
                    if value is None:  # room for an answer
                        given[i] = None
                    if isinstance(value, bytes):  # an argument passed by address: compare what it points to
                        given[i] = bytes(uc.mem_read(given[i], len(value)))
                seen.append((address, int.from_bytes(uc.mem_read(watch, 4), "little"), *given))

        hooks = [self.uc.hook_add(self.u.UC_HOOK_CODE, arrived, begin=target, end=target)
                 for target in {row[0] for row in wanted}]
        outcome, result = super().call(entry, *args)
        for hook in hooks:
            self.uc.hook_del(hook)
        if seen != wanted:
            raise ReplayError(f"{self.where(entry)} called {seen}, expected {wanted}")
        return outcome, result


class Recorder:
    """Runs the steps of one rule and keeps (function, watched word, arguments) for each call."""

    def __init__(self, machine: IconMachine, icon: int, watch: int) -> None:
        self.machine, self.icon, self.watch = machine, icon, icon + watch
        self.calls: list[tuple[Any, ...]] = []
        self.results: list[int] = []

    def byte(self, offset: int, value: int) -> None:
        self.machine.uc.mem_write(self.icon + offset, bytes((value & 0xFF,)))

    def word(self, offset: int, value: int) -> None:
        self.machine.put(self.icon + offset, value)

    def call(self, target: int | str, *args: int | bytes | None) -> int:
        return self.enter(self.machine.exports[target] if isinstance(target, str) else VU + target | 1, *args)

    def slot(self, item: int, offset: int, *args: int | bytes | None) -> int:
        """Call a virtual function of an object through its own table."""
        return self.enter(self.machine.get(self.machine.get(item) + offset), item, *args)

    def out(self, item: int, offset: int, *args: int, start: int = 0) -> tuple[int, int]:
        """Call a virtual function whose last argument is a pointer to a result word."""
        answer = self.slot(item, offset, *args, struct.pack("<I", start))
        return answer, self.machine.get(base.STACK + 0x100 * (len(args) + 2))

    def room(self, index: int) -> int:
        """Where the bytes of argument ``index`` are: unused stack."""
        return base.STACK + 0x100 * (index + 1)

    def enter(self, entry: int, *args: int | bytes | None) -> int:
        """Call a function. Bytes are passed by address. None gives the address of room for an answer."""
        wanted = [value if value is None or isinstance(value, bytes) else value & 0xFFFFFFFF for value in args]
        self.calls.append((entry & ~1, self.machine.get(self.watch), *wanted))
        given = []
        for i, value in enumerate(wanted):
            if value is None or isinstance(value, bytes):
                self.machine.uc.mem_write(self.room(i), value or bytes(0x10))
                value = self.room(i)
            given.append(value)
        self.results.append(self.machine.must(entry, *given))
        return self.results[-1]


def by_steps(m: Shadow, icon: int, size: int, watch: int, steps: Callable[["Recorder", int], int | None],
             shown: list[bool] | None, recorder_type: type[Recorder] = Recorder) -> int | None:
    """Predict the memory by running the steps, then undo them and expect the same calls."""
    machine = m.machine
    before = machine.snapshot()
    recorder = recorder_type(machine, icon, watch)
    answer = steps(recorder, icon)
    if shown is not None and [bool(value) for value in recorder.results] != shown:
        raise ReplayError(f"the routine answered {recorder.results}, expected {shown}")
    mark, spans = before[0][0]
    m.heap = machine.heap
    for start, old in (*spans, (mark, bytes(machine.heap - mark))):
        new = bytes(machine.uc.mem_read(start, len(old))) if old and start != base.STACK else b""
        if new and new != old:
            m.changes.update((start + i, byte) for i, byte in enumerate(new) if byte != old[i])
    machine.restore(before)
    machine.expected = icon + watch, size, recorder.calls
    return answer


# --- steps -----------------------------------------------------------------------------------
def update_sync(flag: int, routine: int, names: tuple[int, ...]) -> Steps:
    """Raise the flag, ask for each model in turn until one shows the icon, clear the flag."""
    def steps(r: Recorder, icon: int) -> None:
        r.byte(flag, 1)
        any(r.call(routine, icon, VU + name) for name in names)
        r.byte(flag, 0)

    return steps


def exposure_steps(value: int) -> Steps:
    """Property 1 selects the one image set, any other value the other."""
    small, large = ((0x20E8080, (0x20E820E, 0x20E820F)) if value == 1 else (0x20E807F, (0x20E8081, 0x20E8082)))

    def steps(r: Recorder, icon: int) -> None:
        for offset in (0x15EC, 0x19F0, 0x1DF4, 0x21F8, 0x25FC):
            r.call(SET_IMAGE, icon + offset, small)
        for offset, image in zip((0xDE4, 0x11E8), large):
            r.call(SET_IMAGE, icon + offset, image)
        r.call(0x4F3F70, icon)

    return steps


def meter_steps(kind: int, value: int) -> Steps:
    def steps(r: Recorder, icon: int) -> None:
        meter = icon + 0x1D8
        style = 3, 0, 0
        if r.call(0x4D6C84, icon) != 2 and r.call(0x4D6C84, icon) == 3:
            style = (2, 1, r.call(0x4D6E18, icon)) if r.call(0x4D6EE6, icon) else (2, 0, 0)
        r.call(0x59C6C8, meter, *style)
        r.call(SHOW, meter, 1)
        if kind != 0:
            return
        if 0 <= value <= 3:
            r.call(0x59BB04, meter, value)
            r.word(0x1B90, value)
            r.call(0x4D736C, icon)
        else:
            r.word(0x1B90, 4)

    return steps


# --- cases -----------------------------------------------------------------------------------
def record(**words: int) -> bytes:
    """A 0xC0-byte answer record. Keyword ``w4c`` sets the 32-bit value at 0x4C."""
    data = bytearray(0xC0)
    for key, value in words.items():
        struct.pack_into("<I", data, int(key[1:], 16), value)
    return bytes(data)


def sync_cases(icon: str, size: int, flag: int, routine: int, names: tuple[int, ...], answer: Info,
               play_state: bool = False) -> Callable[[], Iterator[Case]]:
    """Each model alone, none and all, for an icon that is hidden or already shown."""
    steps = update_sync(flag, routine, names)
    choices = [(), names, *((name,) for name in names if len(names) > 1)]

    def cases() -> Iterator[Case]:
        for answering in choices:
            asked = next((i + 1 for i, name in enumerate(names) if name in answering), len(names))
            shown = [name in answering for name in names[:asked]]
            for visible in (False, True):
                for old in (0, 1, 0xFF):
                    def prepare(m: Any, w: Widgets, a: tuple[int, ...] = answering, v: bool = visible,
                                old: int = old) -> None:
                        if play_state:
                            m.store(VU + PLAY_STATE, {0x40: {0x40: True}})
                        if v:
                            for name in names:
                                m.store(VU + name, answer)
                            m.uc.mem_write(w[icon] + flag, b"\x01")
                            m.must(VU + routine | 1, w[icon], VU + names[0])
                        for name in names:
                            (m.store if name in a else m.forget)(VU + name, answer)
                        m.uc.mem_write(w[icon] + flag, bytes((old,)))

                    yield Case(prepare, lambda m, w: (w[icon],),
                               lambda m, w, s=shown: by_steps(m, w[icon], size, flag, steps, s))

    return cases


def field_cases(icon: str, size: int, watch: int, values: tuple[int, ...],
                steps: Callable[[int], Steps]) -> Callable[[], Iterator[Case]]:
    """Exports that store their argument and hand over to one routine."""
    def cases() -> Iterator[Case]:
        for before in values:
            for value in values:
                yield Case(lambda m, w, b=before: steps(b)(Recorder(m, w[icon], watch), w[icon]),
                           lambda m, w, v=value: (w[icon], v),
                           lambda m, w, v=value: by_steps(m, w[icon], size, watch, steps(v), None))

    return cases


def put_and_call(kind: str, offset: int, routine: int) -> Callable[[int], Steps]:
    def steps(value: int) -> Steps:
        def run(r: Recorder, icon: int) -> None:
            if kind:
                getattr(r, kind)(offset, value)
            r.call(routine, icon)

        return run

    return steps


def meter_cases() -> Iterator[Case]:
    """Meter kinds 0, 2 and 3. For kind 3 the two switches of the lens and the exposure mode vary."""
    icon = "ACT_MeterIrisSS"
    for meter in (None, 0, 2, 3):
        for mode, lens in ((0, 0), (2, 0), (0, 1)) if meter == 3 else ((0, 0),):
            for limit in ((None, 0, 9) if meter == 3 else (None,)):
                def prepare(m: Any, w: Widgets, a: tuple[Any, ...] = (meter, mode, lens, limit)) -> None:
                    meter, mode, lens, limit = a
                    still = m.run(STILL_MODEL[1], m.run(STILL_MODEL[0]))
                    m.store(still, {0x28: {0x1AA: mode}, 0x49: {0x22A: 1}, 0x29: {0x1AB: lens}})
                    if meter is not None:
                        m.store(VU + DISPLAY, {0x51: {0x287: meter}})
                    if limit is not None:
                        m.store(VU + DISPLAY, {0x35: {0x1BB: limit}})

                for kind in (0, 1):
                    for value in (0, 1, 2, 3, 4, 0xFFFFFFFF):
                        signed = value - (value >> 31 << 32)
                        yield Case(prepare, lambda m, w, a=(kind, value): (w[icon], *a),
                                   lambda m, w, a=(kind, signed): by_steps(m, w[icon], 180, 0x1B90, meter_steps(*a), None))


SYNC = "16WidgetUpdateSyncEv"
FRAME, SHOOT, FILE_KIND = 0xD0C, 0xD0A, 0xD01
KIND = 0x11FFFE25
RECORD_A, RECORD_B, FRAME_RECORD = 0x11FFFE38, 0x11FFFE36, 0x11FFFE3A
ONE, TWO, THREE = (PLAYBACK,), (PLAYBACK, OTHER), (PLAYBACK, PANORAMA_A, PANORAMA_B)

# shard, class, address, size, constructor, flag, routine, models, answer of a model that shows the icon
SYNC_ICONS: tuple[tuple[str, str, int, int, int, int, int, tuple[int, ...], Info], ...] = (
    ("V2E", "ACT_IconCreativeStylePb", 0x4D0A30, 32, 0x4D5678, 0x1D8, 0x4D0888, ONE, {SHOOT: {RECORD_A: record(w38=1, w3c=2)}}),
    ("V2E", "ACT_FlashCompensationPb", 0x4E53E0, 32, 0x4EB5BC, 0x1D8, 0x4E4FEC, ONE,
     {SHOOT: {RECORD_A: record(w2c=1, w30=7, w34=10), RECORD_B: record(w40=0x10001)}}),
    ("V2E", "ACT_IconLPFilterPb", 0x51EBAC, 32, 0x4C9190, 0x1D8, 0x51EA14, ONE, {SHOOT: {RECORD_A: record(w84=1, w88=0)}}),
    ("V2E", "ACT_FrameRatePb", 0x5239C8, 48, 0x4F19D0, 0x1D8, 0x523720, TWO,
     {FILE_KIND: {KIND: 2}, FRAME: {FRAME_RECORD: record(w24=1, w28=25, w2c=1)}}),
    ("V2E", "ACT_IconRating", 0x530908, 32, 0x53EB3C, 0xDF4, 0x530564, ONE, {FILE_KIND: {KIND: 5}}),
    ("V9R", "ACT_IconPrintDpof", 0x4A3CC8, 32, 0x4DA5A0, 0x5E0, 0x4A3B78, ONE, {0xD09: {0x11FFFE32: 1}}),
    ("V9R", "ACT_GPSinfo", 0x4AD6E4, 48, 0x50D38C, 0x10C1, 0x4AD424, TWO,
     {0xD0B: {0x11FFFE39: record(w4=1, w8=1, wc=0x10023, w10=0x10029, w14=0x1000A,
                                 w18=1, w1c=1, w20=0x10087, w24=0x1002A, w28=0x1000B)}}),
    ("V9R", "ACT_IconPanorama", 0x4C68CC, 64, 0x54F984, 0x5E0, 0x4C671C, THREE,
     {FILE_KIND: {KIND: 9}, FRAME: {FRAME_RECORD: record()}}),
    ("V9R", "ACT_IconPanoramaSizePlay", 0x553EE8, 64, 0x529318, 0x5DC, 0x553C5C, THREE,
     {FILE_KIND: {KIND: 9}, FRAME: {FRAME_RECORD: record(wc=0x2000, w10=0x740)}}),
    ("V9R", "ACT_AutoHDRPlay", 0x4DB5FC, 32, 0x514980, 0x1D8, 0x4DB14C, ONE,
     {SHOOT: {RECORD_A: record(w40=1, w48=1, w4c=0x10014)}}),
    ("V9R", "ACT_DROPlay", 0x51E960, 32, 0x5560CC, 0x1D8, 0x51E594, ONE, {SHOOT: {RECORD_A: record(w40=1, w44=3, w48=24)}}),
    ("V9R", "ACT_ExpCompensationPlay", 0x52366C, 32, 0x522FE8, 0x1D8, 0x5232A0, ONE,
     {SHOOT: {RECORD_B: record(w1c=1, w20=7, w24=10)}}),
    ("V9R", "ACT_AutoHDRErrorPlay", 0x52C638, 32, 0x519648, 0x1D8, 0x52C504, ONE, {SHOOT: {RECORD_A: record(w48=1, w4c=0x20000)}}),
)
METERS = {"ACT_IconBattery": 0x515DB0, "ACT_IconZoomBarAssist": 0x516DA8, "ACT_MeterIrisSS": 0x52FAB8,
          "ACT_ExposureCompensation_Evf": 0x531DB0}
CONSTRUCTORS = {name: constructor for _shard, name, _va, _size, constructor, *_ in SYNC_ICONS} | METERS
OBJECT_BYTES = 0x8000  # more than any of these icons uses


def symbol(name: str, method: str) -> str:
    return f"_ZN{len(name)}{name}{method}"


def field(shard: str, name: str, method: str, va: int, size: int, watch: int, values: tuple[int, ...],
          steps: Callable[[int], Steps]) -> Export:
    return Export(shard, symbol(name, method), va, size, field_cases(name, size, watch, values, steps))


def sync_exports(wanted: str) -> tuple[Export, ...]:
    return tuple(Export(shard, symbol(name, SYNC), va, size,
                        sync_cases(name, size, flag, routine, names, answer, name in ("ACT_IconRating", "ACT_IconPrintDpof")))
                 for shard, name, va, size, _constructor, flag, routine, names, answer in SYNC_ICONS if shard == wanted)


def sync_icons(wanted: str) -> tuple[str, ...]:
    return tuple(name for shard, name, *_ in SYNC_ICONS if shard == wanted)


SWITCH = (0, 1)
PLAYBACK_EXPORTS: tuple[Export, ...] = (
    *sync_exports("V2E"),
    field("V2E", "ACT_IconRating", "19setRatingScreenTypeE20WGT_RatingScreenType", 0x5307E0, 16, 0xDF0, (0, 1, 2, 7),
          put_and_call("word", 0xDF0, 0x5307CC)),
)
SYNC_EXPORTS = sync_exports("V9R")
METER_EXPORTS: tuple[Export, ...] = (
    field("V9R", "ACT_IconBattery", SYNC, 0x4EF7A4, 12, 0, SWITCH, put_and_call("", 0, 0x4EF41C)),
    field("V9R", "ACT_IconZoomBarAssist", "13checkViewTypeENS_11WGT_setViewE", 0x51AA08, 18, 0x1318, (0, 1, 2, 3, 9),
          put_and_call("word", 0x1318, 0x51A39C)),
    field("V9R", "ACT_IconZoomBarAssist", "15UserSetPropertyEb", 0x51AA1A, 20, 0x12E8, SWITCH,
          put_and_call("byte", 0x12E8, 0x51A39C)),
    field("V9R", "ACT_ExposureCompensation_Evf", "15UserSetPropertyEi", 0x4F41E0, 208, 0, (0, 1, 2, 0xFFFFFFFF),
          exposure_steps),
    Export("V9R", symbol("ACT_MeterIrisSS", "15UserSetPropertyEii"), 0x4D771C, 180, meter_cases),
)


def start_machine(fw_dev_dir: Path) -> tuple[UiMachine, Widgets, Any]:
    machine = IconMachine(fw_dev_dir)
    machine.bring_up_ui()
    machine.bring_up_thread_data(fw_dev_dir)
    machine.bring_up_resources()
    objects = {}
    for name, address in CONSTRUCTORS.items():
        objects[name] = machine.alloc(OBJECT_BYTES)
        machine.must(VU + address | 1, objects[name], 0)
    return machine, objects, machine.snapshot()


STAND_INS = ("display driver size 640x480", "clock_gettime", "read-only resource files of the updater",
             "two resource loader threads not started", "log messages off", "empty table of registered models")
BATCHES = (
    first.Batch("E3700007", "playback-icon-replay.json", PLAYBACK_EXPORTS, sync_icons("V2E"), start_machine, MAP_DIR, SHARDS,
                "viewunified2-widget-replay-v1", STAND_INS),
    first.Batch("E3700008", "sync-icon-replay.json", SYNC_EXPORTS, sync_icons("V9R"), start_machine, MAP_DIR, SHARDS,
                "viewunified2-widget-replay-v1", STAND_INS),
    first.Batch("E3700009", "meter-icon-replay.json", METER_EXPORTS, tuple(METERS), start_machine, MAP_DIR, SHARDS,
                "viewunified2-widget-replay-v1", STAND_INS),
)


def main(argv: list[str] | None = None) -> int:
    return first.main(argv, BATCHES, __doc__.splitlines()[0])


if __name__ == "__main__":
    raise SystemExit(main())
