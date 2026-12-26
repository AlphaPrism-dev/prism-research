"""Orchestrate the original UI and model dispatch in the linked Python Unicorn harness."""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from struct import pack

import unicorn as uc
from unicorn import arm_const as arm

from tools.research import lcd_avcam as av
from tools.research import libmpr_original_backup as backup
from tools.research import libmpr_original_logger as orig
from tools.research.lcd_runtime import (
    ABSENT, COPY, MISSING, OBJ, PANEL_KEYS, QUALITY, SCRATCH, SIZE_RESULT, SIZE_TABLE, VIEW,
    PanelRuntime, check_size_table, require,
)

APP = orig.USER_DATA + 0x440
VIEW_MANAGER = APP + 0x100
MODELS, INPUT, CAMERA, SEQUENCES, COUNTER = (SCRATCH + off for off in (0, 0x2000, 0x3000, 0x4000, 0x5000))
PANEL, OTHER_PANEL, REAPPLY = 0x2BFD0C, 0x2BFFCC, 0x4029A0
SEND = OBJ + 0xAE096C
SEQUENCE_NUMBER = 0x80000001
OPAQUE_ENDPOINT = 0x514F0000
LEGACY_SHA = '7767a887ffed98217d99fe7a6b7701a7e33bca2c299e7b2109c312700d3eb2af'


@dataclass(frozen=True)
class Route:
    name: str
    model_id: int
    factory: int
    action: int
    key: int
    ready_state: int
    selector: int
    command: int
    parameter: int
    values: dict[int, tuple[int, int]]
    message_ready: int
    constructor: int
    sequence: int
    converter: int
    native_path: tuple[int, ...]

    @property
    def event(self):
        return 0x12000000 + (self.model_id << 12) + self.action


DISPLAY = Route('Camera', 11, 0x4D32E0, 30, 0x172, 2, 0x19, 0x7578, 0x960A,
                {1: (0x154, 0), 2: (0x155, 1)}, 0x4BDF20, 0xAB706C, 0xAB6ED0, 0xA83AE8,
                (0x4A52EC, 0x4E6224, 0x4E56FC, 0x4BDEA4, 0x48D3B8, 0x46AF40))
STILL = Route('StillRec', 15, 0x6F79EC, 90, 0x28E, 4, 0x2A, 0x768C, 0x9980,
              {0: (0x44E, 1), 1: (0x44D, 0)}, 0x6D7E80, 0xA61780, 0xA61604, 0xA7E9AC,
              (0x6EE770, 0x6F6984, 0x6D98F0, 0x6D7EEC, 0x6D7E10, 0x6ED88C))


def check_command(route, value, object_value, packet):
    command, _ = av.checked_packet(packet)
    expected = av.RESOLUTION if route == DISPLAY else av.RATE
    require(command == expected and value in route.values, 'unexpected route or enum')
    require(route.values[value] == (object_value, packet[8]), 'object or wire value')
    require(packet[4:8] == pack('<I', SEQUENCE_NUMBER), 'sequence identifier')


def check_labels(m):
    """Resolve all three enum domains using the updater's own name lookups."""
    for entry, labels in (
        (0xA0BBCC, {0x7578: 'MSGID_SET_DISP_RESOLUTION_CMD', 0x768C: 'MSGID_SET_STILL_EE_FRAME_RATE_MODE_CMD'}),
        (0xA0BC24, {0x960A: 'PARAMID_DISP_RESOLUTION', 0x9980: 'PARAMID_STILL_EE_FRAME_RATE_MODE'}),
        (0xA0BC50, {0x154: 'VALUEID_DISP_RESOLUTION_STD', 0x155: 'VALUEID_DISP_RESOLUTION_HIGH',
                    0x44D: 'VALUEID_STILL_EE_FRATE_AUTO', 0x44E: 'VALUEID_STILL_EE_FRATE_MAX'}),
    ):
        for value, name in labels.items():
            address = m.execute(OBJ + entry, value, instructions=64, services=0)
            require(m.image.module_of(address) is m.image.target
                    and m.user.mem_read(address, len(name) + 1) == name.encode() + b'\0',
                    f'unexpected firmware name for {value:#x}')


def check_inputs(m: PanelRuntime):
    """Observe successful byte counts and the distinct manager return convention."""
    for key in [QUALITY, *sorted(PANEL_KEYS), ABSENT]:
        m.user.mem_write(backup.OUTPUT - 8, b'\xD3' * 17)
        result = m.execute(OBJ + 0x418318, key, backup.OUTPUT, services=3)
        old = 0xD3 if key == ABSENT else m.preset.read_unit(key)[0]
        require(m.user.mem_read(backup.OUTPUT - 8, 17) == b'\xD3' * 8 + bytes([old]) + b'\xD3' * 8
                and result == int(key == ABSENT) and m.reads[-1] ==
                (key, MISSING if key == ABSENT else 1, result, old, old), 'read and wrapper result')
    return m.reads.copy()


def legacy_control(image, reads):
    """Compare the archived E0740 consumer on raw and normalized returns, without installation."""
    require(sha256(image).hexdigest() == LEGACY_SHA, 'unexpected E0740 archive')
    key, raw, normalized, value, _ = next(row for row in reads if row[0] == 0x1071489)
    require((raw, normalized, value) == (1, 0, 2), 'unexpected E0740 control input')
    rows = []
    for status in (raw, normalized, MISSING):
        cpu = uc.Uc(uc.UC_ARCH_ARM, uc.UC_MODE_THUMB)
        # End the 568-byte text at a page boundary. Only state and the stack are writable.
        data, end = 0x10001000, 0x30000000
        code = data - 568
        cpu.mem_map(data - 4096, 4096, uc.UC_PROT_READ | uc.UC_PROT_EXEC)
        cpu.mem_map(data, 4096, uc.UC_PROT_READ | uc.UC_PROT_WRITE)
        cpu.mem_write(code, image[108:108 + 568])
        cpu.mem_write(data, pack('<I', 1))
        cpu.mem_write(data + 64, bytes([0xD3, value, 0xD3]))
        for reg, word in ((arm.UC_ARM_REG_SP, data + 4096), (arm.UC_ARM_REG_LR, end | 1),
                          (arm.UC_ARM_REG_R0, key), (arm.UC_ARM_REG_R1, data + 65)):
            cpu.reg_write(reg, word)
        cpu.emu_start(code + 0x119, code + 0x1A8, count=8)
        require(cpu.reg_read(arm.UC_ARM_REG_PC) == code + 0x1A8
                and cpu.reg_read(arm.UC_ARM_REG_LR) == code + 0x123, 'legacy call boundary')
        # Deliberate external return fixture. No Backup code runs in this separate guest.
        cpu.reg_write(arm.UC_ARM_REG_R0, status)
        cpu.emu_start(code + 0x123, end, count=32)
        changed = int(status == 0)
        require(cpu.reg_read(arm.UC_ARM_REG_PC) == end and cpu.reg_read(arm.UC_ARM_REG_R0) == status
                and cpu.reg_read(arm.UC_ARM_REG_SP) == data + 4096
                and cpu.mem_read(data, 12) == pack('<III', 1, changed, changed)
                and cpu.mem_read(data + 64, 3) == bytes([0xD3, 1 if changed else value, 0xD3]),
                'legacy return, counters or output guard')
        rows.append((status, cpu.mem_read(data + 65, 1)[0], changed))
    return rows


def init_save_table(m):
    """Run the cold constructor and check its warm guard on another receiver."""
    before = len(m.reads)
    m.calls.clear()
    m.execute(VIEW + 0x415D70, instructions=400_000, services=2283)
    require(before == len(m.reads) and m.copy_writes == [(0xB8DC4, 1, 0)]
            and m.kernel.read(COPY, len(m.preset.raw)) == bytes(m.preset.raw), 'preset copy drift')
    require(m.calls == {(backup.QUEUE, cmd): 761 for cmd in backup.COMMANDS}, 'cold SetSave IPC')
    table = check_size_table(m.sizes, bytes(m.user.mem_read(SIZE_RESULT, 760)), m.words(SIZE_TABLE - 4, 1)[0])
    table['cold_instructions'] = m.trace.total()
    m.user.mem_write(INPUT - 8, b'\xA7' * (0xD34 + 16))
    require(m.execute(VIEW + 0x2E554C, INPUT, services=0) == INPUT, 'warm constructor return')
    expected = b'\xA7' * 8 + bytes(8) + b'\xA7' * (0x14C - 8) + bytes(0xD34 - 0x14C) + b'\xA7' * 8
    require(m.user.mem_read(INPUT - 8, len(expected)) == expected, 'warm constructor stores')
    table['warm_instructions'] = m.trace.total()
    return table


def init_managers(m):
    """Create the queue and model registry without running dlopen, the pipe or the GUI."""
    m.execute(OBJ + 0x843C68, APP, OBJ + 0x10027D7, until=OBJ + 0x3FD6A0, services=0)
    config = m.user.reg_read(arm.UC_ARM_REG_R4)
    require(m.words(config, 1) == [OBJ + 0x133E3E8], 'AppConfig vptr')
    m.put(APP + 0x14, config)
    m.execute(OBJ + 0x843D3E, 0x28, seed={4: APP, 5: OBJ + 0x136A320, 7: m.stack_top + 8},
              until=OBJ + 0x843D5C, services=0)
    queue, = m.words(APP + 0x10, 1)
    require(queue and m.words(OBJ + 0x1424D70, 1) == [queue] and m.trace[OBJ + 0x840BF4] == 4,
            'EventManager constructor')
    # Only the queue pointer slot of ViewManager (original store +0x845cfe).
    m.put(OBJ + 0x13EF0C0, VIEW_MANAGER)
    m.put(VIEW_MANAGER + 0x10, queue)
    require(m.execute(OBJ + 0x84264C, queue, 0, services=0) == 0, 'nonempty initial queue')
    for slot, init, get in ((8, 0x38E608, 0x38E63C), (12, 0x39CC98, 0x39CCCC)):
        m.execute(OBJ + init, services=0)
        m.put(config + slot, m.execute(OBJ + get, services=0))
    m.put(APP + 4, MODELS)
    m.execute(OBJ + 0x84986A, MODELS, queue, config, instructions=6_000_000, services=3)
    require(m.words(MODELS + 0xA4, 1) == [0x30000], 'ModelManager initial mode')
    m.execute(OBJ + 0x38E64C, instructions=1_000_000, services=0)
    m.execute(VIEW + 0x34DC84, instructions=1_500_000, services=0)
    return queue


def register_model(m, model_id, model_name, factory):
    """Let the original registry resolve the factory, with a staged loaded record."""
    m.put(INPUT, 0, 0, model_id, 0)
    m.execute(OBJ + 0x849D88, MODELS, INPUT, services=0)
    record = m.execute(OBJ + 0x84903E, MODELS, model_id, services=0)
    require(record and m.words(record + 8, 1) == [0x10000], 'unexpected initial model record')
    library, symbol = m.words(record + 0x10, 2)
    name = f'Model{model_name}ToInstance'
    for address, label in ((library, 'libObj.so'), (symbol, name)):
        require(m.user.mem_read(address, len(label) + 1) == label.encode() + b'\0', 'model factory name')
    target = m.image.target.defined[name].value
    require(target == factory | 1, 'model factory entry')
    model = m.execute(OBJ + (target & ~1), 0, MODELS, services=0)
    require(model and m.words(model + 0x20, 1) == [MODELS], 'model factory output')
    m.execute(OBJ + 0x3FDCE8, model, model_id, services=0)
    # Same per-model mask as ModelBase+0x3fdcc8, without the full startup transition.
    m.execute(OBJ + 0x3CB828, model + 0x24, 0x12000000 | (model_id << 12), services=0)
    m.put(record + 0x1C, model)
    return record, model


def init_model(m, route):
    record, model = register_model(m, route.model_id, route.name, route.factory)
    if route == DISPLAY:
        # The two original DISP_QUALITY construction fragments in ModelCamera.
        m.execute(OBJ + 0x4D4940, until=OBJ + 0x4D495A, seed={6: model + 0x1E80}, services=0)
        fp = m.stack_top + 8
        m.put(fp + 0x38, model + 0x2800)
        m.execute(OBJ + 0x4D9E70, 12, until=OBJ + 0x4D9E88,
                  seed={4: model, 6: model + 0x1E80, 7: fp}, services=0)
        slot, = m.words(model + 0x1E9C, 1)
        link, = m.words(model + 0x2830, 1)
        require(m.words(slot + 0x10, 1) == [0x1070008] and m.words(link, 3) == [model, slot, 0x22],
                'display setting link')
    return record, model


def read_param(m, params, key):
    ptr = m.execute(OBJ + 0x841EA4, params, key, 1, services=0)
    if not ptr:
        return None
    require(m.words(ptr + 4, 2) == [1, key], 'ParamList type or key')
    return m.words(ptr + 0x10, 1)[0]


def issue(m, queue, entry, panel, overrides):
    """Run the panel function to return. Retain the actual Event pointers for the pop check."""
    require(entry in (PANEL, OTHER_PANEL, REAPPLY) and panel in (0, 1, 2), 'panel selector')
    require(set(overrides) <= PANEL_KEYS | {QUALITY}, 'non-panel overrides')
    m.overrides = overrides.copy()
    args = (panel,) if entry == REAPPLY else (0, 0, panel)
    return capture_requests(m, queue, lambda: m.execute(VIEW + entry, *args, instructions=180_000, services=48))


def capture_requests(m, queue, run, pending=()):
    """Observe requests and verify any already queued events by original pop and pointer identity."""
    require(m.execute(OBJ + 0x84264C, queue, 0, services=0) == len(pending), 'initial queue depth')
    posts, requests = [], []

    def pushed(owner, event, flag, _):
        require((owner, flag) == (queue, 1), 'foreign event manager')
        posts.append(event)

    def request(_manager, model_id, event_id, params):
        requests.append((model_id, event_id, params))

    m.probes[OBJ + 0x842598] = pushed
    m.probes[OBJ + 0x8430AC] = request
    try:
        run()
    finally:
        del m.probes[OBJ + 0x842598], m.probes[OBJ + 0x8430AC]
    count = m.execute(OBJ + 0x84264C, queue, 0, services=0)
    require(count - len(pending) == len(posts) == len(requests) <= 2, 'queue or request count')
    for event in pending:
        require(event and m.execute(OBJ + 0x842574, queue, 0, services=0) == event, 'prior event order')
    require(not set(pending).intersection(posts) and len(set(pending)) == len(pending),
            'reused pending event')
    result = []
    for event, (model_id, event_id, params) in zip(posts, requests):
        require(m.words(event + 4, 1) == [0x11004003] and m.words(event + 12, 1) == [params]
                and m.user.mem_read(event + 8, 2) == b'\x02\x00', 'model execute envelope')
        require([read_param(m, params, key) for key in (6, 7, 8)] == [0, model_id, event_id],
                'model event identifiers')
        result.append((event, model_id, event_id, read_param(m, params, DISPLAY.key),
                       read_param(m, params, STILL.key)))
    return result


def deliver(m, event, route, model):
    """Run the stock priority-zero pop through both dispatch switches, to the built ObjMsg."""
    seen, messages = [], []
    m.probes[OBJ + 0x843A84] = lambda _app, pointer, *_: seen.append(pointer)
    m.probes[OBJ + 0xFFF98] = lambda ptr, category, msgid, _: messages.append((ptr, category, msgid))
    m.execute(OBJ + 0x84409A, seed={4: APP, 6: 0}, until=OBJ + route.message_ready, services=6)
    require(seen == [event] and m.words(APP + 0x48, 1) == [event], 'original pop order')
    require(all(m.trace[OBJ + pc] for pc in
                (0x842574, 0x84A830, 0x8411A4, 0x843014, 0x3FE78C, *route.native_path)),
            'missing original event or model path')
    require(m.words(model + 0x10, 1) == [route.selector], 'state machine action selector')
    require(len(messages) == 1 and messages[0][1:] == (0x3100, route.command), 'ObjMsg creation')
    require([row[1] for row in m.logs] == [3, 4] and m.logs[0][6:9] == [9, route.model_id, route.event],
            'model delivery log')
    return messages[0][0]


def check_send_frame(m):
    """The fifth argument is the extra prefix length used at +0xae097a."""
    endpoint, pointer, size, mode = m._registers()
    sp = m.user.reg_read(arm.UC_ARM_REG_SP)
    require((endpoint, size, mode) == (OPAQUE_ENDPOINT, 9, 0)
            and orig.in_range(pointer, size, orig.USER_STACK, orig.USER_STACK_SIZE)
            and sp % 8 == 0 and orig.in_range(sp, 4, orig.USER_STACK, orig.USER_STACK_SIZE)
            and m.words(sp, 1) == [0], 'send ABI')
    return bytes(m.user.mem_read(pointer, size))


def send(m, frame, route, value):
    """Stage the unmodified ObjMsg at CamMgr, which chooses and runs the sequence itself."""
    m.put(CAMERA + 0x20, OPAQUE_ENDPOINT)
    m.put(CAMERA + 0x60, SEQUENCES)
    m.put(CAMERA + 0x84, COUNTER)
    m.put(COUNTER, MISSING)
    before = bytes(m.user.mem_read(frame, 8))
    # Keep the sending model's frame intact. CamMgr starts lower in the stack.
    top = m.stack_top
    m.stack_top -= 0x2000
    values, keys = [], []
    m.probes[OBJ + (0xA83B20 if route == DISPLAY else 0xA7E9E4)] = lambda v, *_: values.append(v)
    m.probes[OBJ + 0x1028B8] = lambda _obj, key, *_: keys.append(key)
    try:
        mutex = m.image.word(m.image.plt_slots[OBJ + 0x104828])
        require(mutex == m.libc + 0xAA789, 'mutex provider')
        for lock in (COUNTER + 8, SEQUENCES + 8, SEQUENCES + 0x30):
            require(m.execute(mutex & ~1, lock, 0, services=0) == 0
                    and m.trace[m.pthread + 0x665C] == 1, 'mutex initialization')
        m.execute(OBJ + 0xA2B9C0, CAMERA, frame, until=SEND, services=0)
        packet = check_send_frame(m)
        require(all(m.trace[OBJ + pc] for pc in (0xD60C10, route.constructor, 0xAB4900,
                                                  0xAB18D2, route.sequence, 0xA9BE80, route.converter)),
                'sequence dispatch path')
        require(len(values) == 1 and keys == [route.parameter] and m.user.mem_read(frame, 8) == before,
                'message lookup or sender frame drift')
        check_command(route, value, values[0], packet)
        return packet
    finally:
        m.stack_top = top
