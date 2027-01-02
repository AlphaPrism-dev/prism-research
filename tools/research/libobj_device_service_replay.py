"""Replay exports of the ILCE-6400 2.00 libObj.so that open and close the graphics registers and HDMI-CEC.

Python: a batch for the existing Unicorn harness in ``libobj_widget_replay``, with the process of
``libobj_sensor_service_replay``. The harness answers the few driver requests that these exports make. The
rule for each export is its list of steps. The export must make the same calls, no others, and leave the
same memory. What a called routine does inside is not a claim.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

if __package__ in (None, ""):
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tools.research import libobj_input_service_replay as inputs
from tools.research import libobj_sensor_service_replay as sensors
from tools.research import libobj_widget_replay as first
from tools.research.libobj_sensor_service_replay import BAD_HANDLE, after
from tools.research.libobj_widget_replay import Export, nothing
from tools.research.libobj_widget_steps_replay import DELETE, GOT, NEW, OBJ, Prepare, Recorder, Steps, signed

# graphics registers
DRIVER, MEMORY = "/dev/dmpgles2", "/dev/mem"
DRIVER_NAME, MEMORY_NAME, READ_WRITE = 0xFDDF58, 0xFDDF88, 2
DRIVER_FILE, MEMORY_FILE, CLOSED = 0x1382514, 0x1382510, 0xFFFFFFFF
IN_USE, REGISTERS, CLEARED = 0x13F084C, 0x13F0848, 0x13F0858
SPAN_OFFSET, SPAN_LENGTH, HAS_POOL = 0x13F0840, 0x13F0850, 0x13F0854  # the answers of the driver
SHARED, SHARED_BYTES = 0x13F0834, 0x20000
ASK_LENGTH, ASK_OFFSET, ASK_POOL = 0x80048206, 0xC0048202, 0x80048263
PRINT = 0x6AE4  # offset table entry of the pointer to the print routine
NO_DRIVER, NO_MEMORY, NO_LENGTH, NO_OFFSET = 0xFDDF68, 0xFDDF94, 0xFDDFB4, 0xFDDFD0
NO_ANSWER, POOL_LINE, WITHOUT_POOL, NO_REGISTERS = 0xFDDFF8, 0xFDE014, 0xFDDF4C, 0xFDE064
# CLEARED: a word that a failed start sets to 0. Its meaning was not established.
# helper thread of the graphics library
THREAD, THREAD_ENTRY, THREAD_DONE = 0x13F085C, 0x13F086C, 0x13F0864
THREAD_START, THREAD_ORDER, AT_EXIT, THREAD_CODE = 0x72F100, 0x730970, 0x7309C0, 0x72BCE1
EXIT_FLAG, EXIT_ROUTINE = 0x33A4, 0x29E4  # offset table entries
# HDMI-CEC
CEC, CEC_RUNNING, CEC_LOG = 0x1420C58, 0x1420C5C, 0x8322F2  # the object, a flag and the log routine
CEC_MODULE, CEC_FILE, CEC_NEW, CEC_END, CEC_SETUP = 0x838F34, 0x10003A3, 0x835AC8, 0x835E4A, 0x8337DC
CEC_START, CEC_STOP, CEC_LISTEN, CEC_IGNORE = 0x836BDC, 0x836A2A, 0x838E94, 0x838EBC


# --- steps -----------------------------------------------------------------------------------
def say(r: Recorder, text: int, *values: int) -> None:
    r.enter(r.machine.get(r.machine.get(GOT + PRINT)), OBJ + text, *values)


def open_registers() -> Steps:
    """0 if the registers are mapped or were already in use. A failure closes the files again.

    The path of a driver with a graphics memory pool is not part of the rule.
    """
    def steps(r: Recorder, _w: int) -> int:
        get, put = r.machine.get, r.machine.put
        if get(OBJ + IN_USE):
            return 0
        put(OBJ + IN_USE, 1)
        error = connect(r)
        if error:
            put(OBJ + CLEARED, 0)
            put(OBJ + IN_USE, 0)
        return error & 0xFFFFFFFF

    def connect(r: Recorder) -> int:
        get, put = r.machine.get, r.machine.put
        driver = r.call("open", OBJ + DRIVER_NAME, READ_WRITE)
        put(OBJ + DRIVER_FILE, driver)
        if signed(driver) < 0:
            say(r, NO_DRIVER)
            return -1
        memory = r.call("open", OBJ + MEMORY_NAME, READ_WRITE)
        put(OBJ + MEMORY_FILE, memory)
        if signed(memory) < 0:
            say(r, NO_MEMORY)
            error = -1
        else:
            error = map_registers(r, driver, memory)
            if not error:
                return 0
            r.call("close", memory)
            put(OBJ + MEMORY_FILE, CLOSED)
            put(OBJ + SPAN_OFFSET, 0)
        r.call("close", driver)
        put(OBJ + DRIVER_FILE, CLOSED)
        return error

    def map_registers(r: Recorder, driver: int, memory: int) -> int:
        get, put = r.machine.get, r.machine.put
        if r.call("ioctl", driver, ASK_LENGTH, OBJ + SPAN_LENGTH):
            say(r, NO_LENGTH)
            return -3
        put(OBJ + SPAN_OFFSET, 1)
        if r.call("ioctl", driver, ASK_OFFSET, OBJ + SPAN_OFFSET):
            say(r, NO_OFFSET)
            return -3
        place = r.call("mmap", 0, get(OBJ + SPAN_LENGTH), 3, 1, memory, get(OBJ + SPAN_OFFSET))
        put(OBJ + REGISTERS, place)
        if r.call("ioctl", driver, ASK_POOL, OBJ + HAS_POOL):
            say(r, NO_ANSWER)
            return -4
        say(r, POOL_LINE, OBJ + WITHOUT_POOL)
        if place == 0xFFFFFFFF:
            say(r, NO_REGISTERS)
            return -4
        return 0

    return steps


def close_registers() -> Steps:
    """Only if in use: undo both mappings and close both files. The export returns nothing."""
    def steps(r: Recorder, _w: int) -> None:
        get, put = r.machine.get, r.machine.put
        if get(OBJ + IN_USE) != 1:
            return
        put(OBJ + IN_USE, 0)
        if get(OBJ + SHARED):
            r.call("munmap", get(OBJ + SHARED), SHARED_BYTES)
            put(OBJ + SHARED, 0)
        if get(OBJ + REGISTERS) and get(OBJ + SPAN_LENGTH):
            r.call("munmap", get(OBJ + REGISTERS), get(OBJ + SPAN_LENGTH))
            put(OBJ + REGISTERS, 0)
            put(OBJ + SPAN_LENGTH, 0)
        for file in (DRIVER_FILE, MEMORY_FILE):
            if get(OBJ + file) != CLOSED:
                r.call("close", get(OBJ + file))
        put(OBJ + DRIVER_FILE, CLOSED)
        put(OBJ + MEMORY_FILE, CLOSED)

    return steps


def start_thread() -> Steps:
    """Start the helper thread. The routine for the end of the process is registered once."""
    def steps(r: Recorder, _w: int) -> int:
        get, put = r.machine.get, r.machine.put
        for offset, value in enumerate((OBJ + THREAD_CODE, 0, 0, 0)):
            put(OBJ + THREAD_ENTRY + 4 * offset, value)
        put(get(GOT + EXIT_FLAG), 0)
        r.call(THREAD_START, OBJ + THREAD, OBJ + THREAD_ENTRY)
        r.call(THREAD_ORDER, OBJ + THREAD)
        if not get(OBJ + THREAD_DONE):
            r.call(AT_EXIT, get(GOT + EXIT_ROUTINE))
            put(OBJ + THREAD_DONE, 1)
        return 0

    return steps


def cec_running(r: Recorder) -> int:
    return r.machine.uc.mem_read(OBJ + CEC_RUNNING, 1)[0]


def cec_start() -> Steps:
    """Load the driver and make a new object. Only a service that does not run is set up and started."""
    def steps(r: Recorder, _w: int) -> int:
        r.call(CEC_LOG, 3, OBJ + 0x1000392)
        if r.call(CEC_MODULE, OBJ + CEC_FILE):
            r.call(CEC_LOG, 1, OBJ + 0x10003B4)
        item = r.call(NEW, 8)
        r.machine.put(item, 0)
        r.machine.put(item + 4, 0)
        r.call(CEC_NEW, item)
        r.machine.put(OBJ + CEC, item)
        if not cec_running(r):
            r.call("memset", None, 0, 0x20)
            r.call(CEC_SETUP, 0x80000000, bytes(0x20), 0x20)
            r.call(CEC_START, item)
            r.call(CEC_LISTEN)
            r.machine.uc.mem_write(OBJ + CEC_RUNNING, b"\x01")
        return r.call(CEC_LOG, 3, OBJ + 0x10003CC)

    return steps


def cec_end() -> Steps:
    """Stop a running service, then delete the object. The pointer to it is not cleared."""
    def steps(r: Recorder, _w: int) -> int:
        r.call(CEC_LOG, 3, OBJ + 0x1000371)
        if cec_running(r):
            r.call(CEC_IGNORE)
            r.call(CEC_STOP, r.machine.get(OBJ + CEC))
            r.machine.uc.mem_write(OBJ + CEC_RUNNING, b"\x00")
        item = r.machine.get(OBJ + CEC)
        if item:
            r.call(CEC_END, item)
            r.call(DELETE, item)
        return r.call(CEC_LOG, 3, OBJ + 0x1000382)

    return steps


# --- cases -----------------------------------------------------------------------------------
def driver(*ran: str, **facts: Any) -> Prepare:
    """What the driver answers, and the exports that already ran."""
    def state(m: Any, w: dict[str, int]) -> None:
        m.offsets.update(facts)
        after(*ran)(m, w)

    return state


def shared(m: Any, w: dict[str, int]) -> None:
    """The registers are open, and the render queue has mapped its shared memory."""
    driver("rm_reg_init")(m, w)
    m.put(OBJ + SHARED, PLACES[1])


def marked(m: Any, w: dict[str, int]) -> None:
    """The driver file is absent, and the word that a failed start clears is set."""
    driver(absent=DRIVER)(m, w)
    m.put(OBJ + CLEARED, 1)


PLACES = 0x7A000000, 0x7B000000  # where the harness says a mapping is; nothing reads or writes there
OPEN, FILES, REFUSED = "rm_reg_init", {DRIVER: 78, MEMORY: 79}, -22
DEVICE_EXPORTS: tuple[Export, ...] = (
    inputs.export("rm_reg_init", 0x72AE20, 752, open_registers, ((),),
                  (nothing, driver(OPEN), driver(absent=DRIVER), driver(absent=MEMORY),
                   *(driver(refused_request=code) for code in (ASK_LENGTH, ASK_OFFSET, ASK_POOL)), driver(no_mapping=True), marked,
                   driver(OPEN, "rm_reg_exit")))._replace(not_run="a driver that reports a graphics memory pool"),
    inputs.export("rm_reg_exit", 0x72AD60, 188, close_registers, ((),),
                  (nothing, driver(OPEN), shared, driver(OPEN, "rm_reg_exit"), driver(OPEN, length=0))),
    inputs.export("rm_kick_thread_init", 0x72BDA0, 108, start_thread, ((),), (nothing, after("rm_kick_thread_init"))),
    inputs.export("CEC_init", 0x839050, 156, cec_start, ((),),
                  (nothing, after("CEC_init"), after("CEC_init", "CEC_exit"))),
    inputs.export("CEC_exit", 0x838FF0, 96, cec_end, ((),), (nothing, after("CEC_init"))),
)


class DeviceMachine(sensors.SensorMachine):
    """Adds the graphics driver's answers. ``offsets`` is part of each snapshot."""

    def serve(self, uc: Any, service: int, r: list[int]) -> int | None:
        if service == 5 and self._text(r[0]) in FILES:
            name = self._text(r[0])
            return inputs.MISSING if self.offsets.get("absent") == name else FILES[name]
        if r[0] in FILES.values() and service in (6, 54):
            return 0 if service == 6 else self.request(r[1], r[2])
        if service == 4 and r[0] == 2:
            return r[2]  # printed text goes nowhere
        if service == 54 and r[0] == CLOSED:
            return BAD_HANDLE  # a driver file that did not open
        if service == 192 and r[4] in FILES.values():
            return REFUSED if self.offsets.get("no_mapping") else PLACES[0]
        if service == 91 and r[0] in PLACES:
            return 0
        return super().serve(uc, service, r)

    def request(self, code: int, answer: int) -> int:
        if self.offsets.get("refused_request") == code:
            return REFUSED
        self.put(answer, {ASK_LENGTH: self.offsets.get("length", 0x10000), ASK_OFFSET: 0xF4000000,
                          ASK_POOL: 0}[code])
        return 0

    def answer_priorities(self) -> None:
        """No thread runs here, so the harness answers the question for a thread's priority: class 0, number 0."""
        def answer(uc: Any, *_: Any) -> None:
            self.put(uc.reg_read(self.a.UC_ARM_REG_R1), 0)
            self.put(uc.reg_read(self.a.UC_ARM_REG_R2), 0)
            self._give(0)

        entry = self.exports["pthread_getschedparam"] & ~1
        self.uc.hook_add(self.u.UC_HOOK_CODE, answer, begin=entry, end=entry)


def start_machine(fw_dev_dir: Path) -> tuple[Any, dict[str, int], Any]:
    machine, objects, _state = sensors.start_machine(fw_dev_dir)
    machine.__class__ = DeviceMachine
    machine.answer_priorities()
    return machine, objects, machine.snapshot()


BATCHES = (
    first.Batch("E2400028", "device-service-replay.json", DEVICE_EXPORTS, (), start_machine,
                stand_ins=(*sensors.BATCHES[0].stand_ins, "answers of the graphics driver",
                           "priority of a thread that never runs")),
)


def main(argv: list[str] | None = None) -> int:
    return first.main(argv, BATCHES, __doc__.splitlines()[0])


if __name__ == "__main__":
    raise SystemExit(main())
