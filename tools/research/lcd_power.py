"""Python Unicorn harness glue for the linked LCD replay's power and inhibit inputs."""
from __future__ import annotations

from ctypes import addressof, create_string_buffer
from hashlib import sha256

import unicorn as uc
from unicorn import arm_const as arm

from tools.research import lcd_models as models
from tools.research import libmpr_legacy_mp4_factories as legacy
from tools.research.lcd_runtime import (
    CAUTION as C, OBJ as O, SCRATCH, VIEW as V, PanelRuntime, kernel, require,
)

MODEL_CONFIG = 'nflasha15_unpacked/lib/ModelCautionConfig.so'
MODEL_SHA = 'ea0e734d4ae7de82c3f55752c3bfee24be90ac5b0b4a6aa60a310b7094894e3d'
MC = 0x07000000
SUBTYPE, PROFILE, TABLE = 0x01070000, 0x0107146D, 0x00880000
UI_SUBTYPE = C + 0xB8AA04
FEATURE = V + 0xB2F431
INHIBIT, FACTOR = 0x64B, 0x1CA
INH_MGR, STATUS, INITIAL = SCRATCH + 0x6000, SCRATCH + 0x6100, SCRATCH + 0x6200
POWER_EVENT = 0x16040001
POWER_KEYS = frozenset(range(0x1071473, 0x1071479)) | frozenset(range(0x107147F, 0x1071485))


class QualityRuntime(PanelRuntime):
    """Only this experiment needs the additional read destinations, sizes and log types."""

    extra_modules = ((MODEL_CONFIG, MODEL_SHA, MC),)
    global_reads = frozenset({(SUBTYPE, UI_SUBTYPE)})
    read_keys = PanelRuntime.read_keys | POWER_KEYS | {SUBTYPE, PROFILE, TABLE}
    read_widths = {TABLE: 1024}
    log_shapes = PanelRuntime.log_shapes | {(8, 21), (10, 28)}

    def __init__(self, tree, base, tls):
        super().__init__(tree, base, tls)
        # InhInfo allocates 2,190 * 640 bytes. Extend the unused E9864 heap
        # fixture downwards before the first allocation, away from TLS.
        arena = self.libc + 0xF7230
        require(self.words(arena + 0x30, 1) == [legacy.HEAP]
                and self.words(legacy.HEAP, 2) == [0, legacy.HEAP_SIZE | 1]
                and self.words(arena + 0x444, 2) == [legacy.HEAP_SIZE] * 2, 'allocator already in use')
        # A 1.5 MiB arena holds this bounded run without a brk service, including
        # repeated notifications. Use the linked libc's own page-size query.
        size = 0x180000
        heap = legacy.HEAP + legacy.HEAP_SIZE - size
        page = self.execute(self.libc + 0x9B580, services=0)
        require(page == 4096 and self.words(arena + 0x47C, 1) == [0], 'libc page size')
        self.user.mem_map(heap, size - legacy.HEAP_SIZE, kernel.RW)
        self.put(arena + 0x30, heap)
        self.put(arena + 0x444, size, size)
        self.put(arena + 0x47C, page)
        self.put(heap, 0, size | 1)
        self.mwf = self.image.by_name['libMWF.so'].base
        self.definition = self.image.by_name['libSysDef.so'].base
        for kind, width in self.log_shapes:
            require(self.image.word(O + 0x1002E38 + 4 * kind) == width, 'setBlogData width')

    def _map_original_elf(self):
        super()._map_original_elf()
        # The CautionConfig constructor uses a global output instead of the usual
        # user stack. Back just this writable page with the same bytes on both CPUs.
        page = UI_SUBTYPE & ~4095
        require(self.image.word(C + 0xB22230) == UI_SUBTYPE
                and any(lo <= page and hi >= page + 4095 and prot == kernel.RW
                        for lo, hi, prot in self.user.mem_regions()), 'UI subtype mapping')
        data = bytes(self.user.mem_read(page, 4096))
        self.subtype_page = create_string_buffer(data, len(data))
        self.user.mem_unmap(page, 4096)
        for cpu in (self.user, self.kernel.cpu):
            cpu.mem_map_ptr(page, 4096, kernel.RW, addressof(self.subtype_page))
            require(cpu.mem_read(page, 4096) == data, 'initial CautionConfig data')

        def write(_cpu, _access, address, width, value, _user):
            require(self.operation == 3 and self.key == SUBTYPE and self.output == UI_SUBTYPE
                    and (address, width, value) == (UI_SUBTYPE, 1, 3), 'CautionConfig user copy')

        self.kernel.cpu.hook_add(uc.UC_HOOK_MEM_WRITE, write, begin=page, end=page + 4095)

    def fragment(self, start, end, *args, seed=None, services=0, instructions=90_000):
        # A previous translation may straddle a newly selected end PC.
        self.user.ctl_flush_tb()
        return self.execute(start, *args, until=end, seed=seed, instructions=instructions, services=services)

    def _manager_result(self, status, *_):
        require(not self.overrides, 'no read substitution in the quality experiment')
        super()._manager_result(status)

    def check_path(self, base, *sites):
        for pc in sites:
            require(self.trace[base + pc], f'missing instruction at {self.image.where(base + pc)}')


def init_view(m, queue):
    """Bind the two original ViewManager fields and the UtilityManager used by SvcCaution."""
    config, = m.words(models.APP + 0x14, 1)
    before = len(m.reads)
    m.execute(V + 0x3E96A0, services=15)
    view = m.execute(V + 0x3B4A90, services=0)
    require(m.words(view, 1) == [V + 0x8FC730] and m.reads[before:] == [(SUBTYPE, 1, 0, 3, 3)] * 5,
            'ViewConfig constructor')
    m.put(config + 4, view)
    m.fragment(O + 0x3FDA90, O + 0x3FDAAE, seed={4: config})
    utility, = m.words(config + 0x10, 1)
    m.fragment(O + 0x843D8C, O + 0x845D04, seed={4: models.APP}, instructions=600_000, services=3)
    manager = m.user.reg_read(arm.UC_ARM_REG_R5)
    require(m.words(manager + 0x10, 3)[::2] == [queue, models.MODELS]
            and m.reads[before + 5:] == [(0x3E000B, 1, 0, 1, 1)], 'ViewManager prefix')
    m.fragment(O + 0x843DA2, O + 0x843DBE, seed={4: models.APP, 5: manager})
    m.execute(O + 0x3F29D4, utility, services=0)
    require(m.words(utility + 4, 5) == [queue, models.MODELS, manager, config, models.APP]
            and m.words(O + 0x13EF0C0, 1) == [manager], 'view manager bindings')
    return config


def init_caution(m, config):
    """Run the two actual linked config providers in separate constructor fragments."""
    saved = {}

    def enter(*_):
        for i in (4, 5, 6, 8):
            saved[i] = m.user.reg_read(arm.UC_ARM_REG_R0 + i)

    m.probes[O + 0x3F40F8] = enter
    m.fragment(O + 0x3FD914, O + 0x3F41A4, seed={4: config})
    del m.probes[O + 0x3F40F8]
    core = m.user.reg_read(arm.UC_ARM_REG_R4)
    require((saved[4] + 12, saved[5], saved[6], saved[8]) ==
            (core, O + 0x136A320, 39, core - 8), 'SvcCaution constructor inputs')
    # Dynamic loading is outside this replay. Pass the original exported
    # entry points, never an invented loader handle or library return.
    for name, start, end in (('CautionConfig', 0x3F41CE, 0x3F422A),
                             ('ModelCautionConfig', 0x3F424E, 0x3F429A)):
        lib = m.image.by_name[name + '.so']
        m.fragment(O + start, O + end, seed={4: core, 5: lib.base + lib.defined['get' + name].value,
                                             6: lib.base + lib.defined['initialize' + name].value}, services=3)
    require(m.words(core + 8, 8) == [C + 0xAA7D14, C + 0xAA62B0, MC + 0x107C, C + 0xAB9304,
                                    0x115F, 0x699, 0x185, 0x19]
            and m.user.mem_read(UI_SUBTYPE, 1) == b'\x03', 'CautionConfig table providers')
    obj = m.fragment(O + 0x3FF470, O + 0x3FF4D2, seed=saved)
    require(obj == saved[4] and m.words(obj, 1) == [O + 0x133E6E0] and m.trace[O + 0x404B16] == 1,
            'SvcCaution object and registration')
    m.execute(O + 0x3FF024, obj, services=0)
    require(m.words(O + 0x13EF1E0, 1) == [obj], 'SvcCaution singleton')


def init_features(m):
    """Resolve the panel feature byte from the preset and the updater's default table."""
    require(m.execute(V + 0x2AAFE0, services=0) == 0, 'expected cold feature table')
    before = len(m.reads)
    copies = []
    m.probes[V + 0x3EF6EE] = lambda dest, src, *_: copies.append((dest, src))
    m.execute(V + 0x3F42D8, services=6)
    del m.probes[V + 0x3EF6EE]
    data = bytes(m.user.mem_read(FEATURE, 504))
    require(copies == [(FEATURE, V + 0x7A0509)] and data == m.image.read(V + 0x7A0509, 504)
            and m.reads[before:] == [(PROFILE, 1, 0, 52, 52), (TABLE, 1024, 0, 255, 255)]
            and m.guarded_read[8:-8] == b'\xff' * 1024 and m.trace[V + 0x3F42FE] == 504
            and not m.trace[V + 0x3F4310], 'feature table selection or overrides')
    require(data[0xC1] == m.execute(V + 0x2AAFE0, services=0) == 2, 'display feature')
    return sha256(data).hexdigest()


def init_inhibit(m):
    """Construct the original MWF inhibit tables, monitors and one factor manager."""
    record, _ = models.register_model(m, 0x96, 'InhWrapper', 0x5C084C)
    m.execute(m.mwf + 0x1D97C, services=0)
    m.execute(m.mwf + 0x1DBF4, instructions=500_000, services=0)
    m.check_path(m.mwf, 0x1DC16, 0x1DC2E, 0x1DC9A)
    require([m.execute(m.definition + pc, services=0) for pc in (0xD50, 0xD5A, 0xD62)]
            == [5120, 160, 2190], 'DefInh dimensions')
    live, = m.words(m.mwf + 0x41D30, 1)
    require(live and not any(m.words(live, 160)), 'inhibit data after Initialize')
    row = m.execute(m.mwf + 0x1DBD4, INHIBIT, services=0)
    mask = m.words(row, 160)
    require(row == m.definition + 0x208B8 + INHIBIT * 640
            and [(i, word) for i, word in enumerate(mask) if word] == [(14, 0x400)], 'inhibit reference row')
    require(m.execute(m.mwf + 0x1EC6C, INH_MGR, services=0) == INH_MGR, 'InhMgr constructor')
    return record, live


def init_power(m):
    record, model = models.register_model(m, 7, 'Power', 0x671908)
    require(m.words(model, 1) == [O + 0x134E160], 'ModelPower vptr')
    m.put(INITIAL, 0xDEADBEEF)
    m.execute(O + 0x670E68, model, INITIAL, services=3)
    require(m.trace[O + 0x3CB84C] == 6 and m.words(INITIAL, 1) == [0]
            and m.user.mem_read(model + 0xB0, 1) == b'\0', 'ModelPower subscriptions')
    # Check the factory's unready path up to the diagnostic call, without answering it.
    reset = m.snapshot()
    m.execute(O + 0x8420BA, STATUS, 0, services=0)
    m.fragment(O + 0x670EF4, O + 0x670F1E, model, 5, STATUS, 0)
    require(m._registers()[:3] == [1, 2, 0] and not m.trace[O + 0x6716A6], 'unready power diagnostic')
    reset()
    # Declared model inputs. No application startup, asynchronous UPM or task scheduler.
    m.put(model + 4, m.words(INITIAL, 1)[0])
    m.user.mem_write(model + 0xB0, b'\x01')
    m.put(record + 8, 0x30000)
    return record, model


def notify(m, queue, model, report):
    """Construct a notification from data, then schedule its original priority-one delivery."""
    power, jack, usb, supply = report
    caution, = m.words(O + 0x13EF1E0, 1)
    pending = m.user.mem_read(caution + 0x1848, 1)[0]
    words = [0, power, jack, 0, usb, supply, 0, 0]
    m.put(STATUS, *words)
    m.fragment(O + 0x35D33C, O + 0x35D3B4, STATUS, services=6)
    blob = m.user.reg_read(arm.UC_ARM_REG_R6)
    payload, length = m.words(blob + 0x10, 2)
    require(m.trace[O + 0x350AB8] == 2 and length == 32 and payload != STATUS and m.words(payload, 8) == words
            and m._registers()[:2] == [0x924126, STATUS] and [h[1] for h in m.logs] == [8, 8],
            'power callback before OSAL release')
    pushed = []

    def push(owner, event, flag, _):
        require((owner, flag) == (queue, 1), 'power event queue')
        pushed.append(event)

    # The scratch status is not a pool allocation. Independently enter the
    # event-building block with the copied parameter and stop before pipe I/O.
    m.probes[O + 0x842598] = push
    m.fragment(O + 0x35D3B8, O + 0x843848, seed={6: blob})
    event, = pushed
    require(m.words(event + 4, 1) == [POWER_EVENT] and m.user.mem_read(event + 8, 2) == b'\x02\x01'
            and m.words(blob + 8, 1) == [POWER_EVENT]
            and m.execute(O + 0x84264C, queue, 1, services=0) == 1
            and m.execute(O + 0x842574, queue, 1, services=0) == event, 'power event priority or identity')
    pushed.clear()
    m.execute(O + 0x843A84, models.APP, event, services=15)
    del m.probes[O + 0x842598]
    m.check_path(O, 0x84A830, 0x6719F0, 0x671A2A, 0x672B36, 0x671CC4, 0x3FF2D4, 0x671D96, 0x671EEA)
    require(m.words(model + 0x88, 3) == [power, jack, supply] and m.words(model + 0x10, 1) == [4]
            and [h[1] for h in m.logs[2:]] == [4, 10, 10, 10, 10], 'ModelPower status update')
    ids = [m.words(p + 4, 1)[0] for p in pushed]
    changed = jack == 2 and not pending
    require(ids == ([0x17001001] if changed else []) + [0x12007001]
            and m.trace[O + 0x3FF2BE] == int(changed)
            and m.user.mem_read(caution + 0x1848, 1)[0] == int(pending or changed)
            and m.execute(O + 0x3FF1D0, 0xBF, services=0) == int(jack == 2), 'jack factor or pending events')
    return pushed


def capture_factor(m, live):
    """Observe the registered capture callbacks at their first external boundaries."""
    owner, link, sequence = SCRATCH + 0x9000, SCRATCH + 0x9200, SCRATCH + 0x9400
    m.put(sequence + 0x20, owner)
    m.put(owner + 0x58, link)
    m.put(link + 0x18, INH_MGR)
    got = O + 0x136A320
    m.fragment(O + 0xA49A1E, O + 0xA49A28, seed={4: got, 5: sequence})
    vptr, = m.words(sequence, 1)
    name = b'N7CamUser25SequenceStillCaptureStartE\0'
    require(vptr == O + 0x135D370 and m.image.read(m.image.word(m.image.word(vptr - 4) + 4), len(name)) == name,
            'capture sequence RTTI')
    m.fragment(O + 0xA498A6, O + 0xA498B8, seed={5: got})
    require(m.words(m.user.reg_read(arm.UC_ARM_REG_R8), 2) == [O + 0xA47BC1, 0],
            'capture sequence method')
    m.fragment(O + 0xA33348, O + 0xA3340E, seed={4: owner, 5: got})
    handles = m.words(owner + 0x88, 7)
    require(len(set(handles)) == 7 and m.words(handles[0] + 0x24, 3) == [O + 0xA321BF, O + 0xA32281, owner]
            and m.words(handles[5] + 0x24, 1) == [O + 0xA3264D], 'capture callback registration')
    reset = m.snapshot()
    changes = []
    m.probes[m.mwf + 0x1ECF8] = lambda mgr, key, value, _: changes.append((mgr, key, value))
    m.fragment(O + 0xA476C6, O + 0xA325F6, seed={4: sequence})
    m.check_path(O, 0xAB17BC, 0xA32182, 0xA01CEC, 0xA321BE, 0xA3219E, 0xA321A8, 0xA3264C)
    m.check_path(m.mwf, 0x1ECF8, 0x1EDAC, 0x1DE90)
    require(changes == [(INH_MGR, FACTOR, 1)] and m.words(live + 56, 1) == [0x400]
            and m._registers()[::2] == [0x920572, 16] and m._registers()[3] == 1 and not m.calls,
            'capture factor or UPM allocation boundary')
    # A separate call to the paired callback with the factor already published.
    # No continuation of the interrupted UPM allocation.
    reset()
    m.execute(m.mwf + 0x1ECF8, INH_MGR, FACTOR, 1, services=0)
    m.execute(m.mwf + 0x1EDAC, INH_MGR, services=0)
    require(m.words(live + 56, 1) == [0x400], 'capture control initial factor')
    messages = []
    m.probes[m.mwf + 0x1ECF8] = lambda mgr, key, value, _: changes.append((mgr, key, value))
    m.probes[O + 0xFFF98] = lambda _ptr, category, msg, _: messages.append((category, msg))
    m.fragment(m.words(handles[0] + 0x28, 1)[0] & ~1, O + 0xA32202, owner)
    require(changes == [(INH_MGR, FACTOR, 1), (INH_MGR, FACTOR, 0)] and m.words(live + 56, 1) == [0]
            and messages == [(0x3130, 0xA020)] and not m.calls, 'capture end callback')
    label = b'MID_NOTIFY_CAP_END\0'
    address = m.execute(O + 0xA0BBCC, messages[0][1], instructions=256, services=0)
    require(m.image.read(address, len(label)) == label, 'capture message identity')
    return {'factor': FACTOR, 'changes': [entry[2] for entry in changes], 'message': messages[0]}
