"""Python Unicorn harness glue for the E9858 Backup bridge and linked panel callers."""
from __future__ import annotations

from collections import Counter
from hashlib import sha256
from pathlib import Path
from struct import pack

import unicorn as uc
from unicorn import arm_const as arm

from tools.research import elf_linked_specs as linked
from tools.research import libmpr_legacy_mp4_factories as legacy
from tools.research import libmpr_object_family_contracts as thread
from tools.research import libmpr_original_backup as backup
from tools.research import libmpr_original_logger as orig
from tools.research import libmpr_original_logger_kernel as kernel
from tools.research import viewunified2_process_scope as view

OBJ, VIEW, CAUTION = linked.RUN_BASE, 0x04000000, 0x06000000
CAUTION_SHA = 'bfd1bd7bad0ab3478b894da5dbb51c15464b1bedc4201240ccb61cd743150ef7'
SCRATCH, COPY = 0x56000000, 0x62800000
QUALITY, ABSENT, ATTR = 0x01070C8A, 0x0107FFFF, 0x01070394
PANEL_KEYS = frozenset(range(0x1071479, 0x107147F)) | frozenset(range(0x1071485, 0x107148B))
READ_KEYS = PANEL_KEYS | {QUALITY, ABSENT, 0x3E000B, 0x10708BF, 0x1070087}
SIZE_TABLE, SIZE_RESULT = VIEW + 0xB2B5D4, VIEW + 0xB2CEE0
TABLE_SHA = '330099d10c353097967fa65caa27591d6849f0e0d83118656d9bcb49520a6632'
EXTRA_KERNEL = {'rt_up_write': 0x60160994, 'rt_down_write': 0x603C6984, '__aeabi_uidivmod': 0x60258AC0}
MISSING = 0xFFFFFFFF
TICK = 660000


def require(ok, message):
    if not ok:
        raise ValueError(message)


def check_read_reply(reply, key, output, status):
    require(reply == [3, status, 2, backup.QUEUE, 0, 0, key, output],
            f'Backup read response words for {key:#x}')


def check_size_table(rows, widths, total):
    """Check all slot identities, including repeated keys and empty slots."""
    require(len(rows) == 760 and len(widths) == 760, 'SetSave table length')
    require(sha256(b''.join(pack('<I', key) for key, _ in rows)).hexdigest() == TABLE_SHA,
            'SetSave key order')
    require(Counter(size for _, size in rows) == {MISSING: 298, 4: 434, 8: 17, 16: 10, 1: 1},
            'SetSave size distribution')
    require(all((key == 0) == (size == MISSING) for key, size in rows), 'unexpected missing preset key')
    require(rows[718] == (0x1071B77, 1), 'one-byte key')
    expected = bytes(0 if size == MISSING else size // 4 for _, size in rows)
    require(widths == expected and total == 760 + sum(expected) == 1268, 'SetSave sizing arithmetic')
    return {'slots': len(rows), 'distinct_keys': len(set(k for k, _ in rows)), 'total': total,
            'keys_sha256': TABLE_SHA, 'widths_sha256': sha256(widths).hexdigest(),
            'replies_sha256': sha256(b''.join(pack('<II', *item) for item in rows)).hexdigest()}


def link_view(image, tree, additional=()):
    """Append the E2755 view group behind the already verified E2749 providers."""
    extra = []
    for path, digest, base in ((view.VU2[0], view.VU2[1], VIEW),
                               ('nflasha15_unpacked/lib/CautionConfig.so', CAUTION_SHA, CAUTION),
                               *additional):
        module = linked.parse_module(tree / path)
        require(module.sha256 == digest and module.soname == Path(path).name, f'{path} identity')
        require(module.soname not in image.by_name, 'duplicate view module')
        module.base = base
        for va, off, size, extent, flags in module.loads:
            low = base + va
            require(all(low + extent <= r.low or low >= r.high for r in image.regions),
                    'overlapping view load')
            image.regions.append(linked.Region(low, low + extent, flags, module.soname))
            image._write(low, module.data[off:off + size] + bytes(extent - size))
        image.modules.append(module)
        image.by_name[module.soname] = module
        extra.append(module)
    image.regions.sort(key=lambda r: r.low)
    image._lows = [r.low for r in image.regions]
    for module in extra:
        require(set(module.needed) <= image.by_name.keys(), 'incomplete view dependency set')
        image._relocate(module)
        image._plt_entries(module)
    image.set_sha256 = sha256(''.join(f'{m.soname}={m.sha256}@{m.base:#010x}\n'
                                     for m in image.modules).encode()).hexdigest()


class PanelRuntime(backup.BackupBridge):
    """Use original guest code for every serviced syscall. No host files or USB in the guest."""

    read_keys = READ_KEYS
    log_shapes = frozenset({(3, 12), (4, 18)})
    extra_modules = ()
    global_reads = frozenset()
    read_widths = {}

    def __init__(self, tree: Path, base: int, tls: dict):
        self.tree = tree
        self.tls_places = {}
        self.overrides = {}
        self.reads, self.sizes, self.logs, self.copy_writes = [], [], [], []
        self.operation = None
        self.calls = Counter()
        self.probes = {}
        super().__init__(tree, tree.parents[1] / backup.PRESET_REL, provider_base=base)
        self.kernel.register_timer()
        self.kernel.set_counter(TICK)
        legacy.FactoryBridge.initialize_allocator(self, tree, tls)
        self.user.mem_map(legacy.TLS - 0x1000, 0x1000, kernel.RW)
        self.put(legacy.TLS - 0x4C0 + 0x68, 143, 143)  # single-thread NPTL fixture
        self.user.mem_map(SCRATCH, 0x10000, kernel.RW)
        # E9812/E9873: libObj imports the libc wrappers. Make them reach libpthread.
        self.pthread = self.image.by_name['libpthread.so.0'].base
        table = self.pthread + thread.NPTL_TABLE
        callbacks = self.image.read(table, thread.NPTL_TABLE_BYTES)
        self.call(self.libc + 0xAAC69, self.pthread + 0x1A1EC, self.pthread + 0x46F1, table, svc_limit=0)
        require(self.user.mem_read(self.libc + thread.PTHREAD_CALLBACKS, len(callbacks)) == callbacks
                and self.words(self.libc + thread.PTHREAD_ACTIVE, 1) == [1], 'original NPTL table')
        self.probes.update({self.backup + 0x1174: self._size, self.backup + 0x1204: self._read,
                            self.backup + 0x13B8: self._attr, OBJ + 0x41832A: self._read_result,
                            OBJ + 0x41838A: self._manager_result, OBJ + 0x418158: self._attr_result,
                            VIEW + 0x2E5488: self._size_result})

    def _map_original_elf(self):
        link_view(self.image, self.tree, self.extra_modules)
        super()._map_original_elf()

    def initialize_backup(self, data):
        symbols = {s['name']: s['address'] for s in kernel.decode(self.kernel.image)['symbols']
                   if s['name'] in EXTRA_KERNEL}
        require(symbols == EXTRA_KERNEL, 'Backup overlay kernel symbols')
        self.kernel.symbols.update(symbols)
        result = super().initialize_backup(data)
        # Keep E9858's preset read-only. A distinct guest copy permits the stock
        # BigModelUtil constructor's one idempotent byte store and nothing else.
        offset = self.preset.search_id(ATTR).data_offset
        require(offset == 0xB8DC4 and self.preset.read_unit(ATTR) == bytes(4), 'constructor slot')
        cpu = self.kernel.cpu
        page, size = offset & ~4095, (len(data) + 4095) & ~4095
        cpu.mem_map(COPY, page, uc.UC_PROT_READ)
        cpu.mem_map(COPY + page, 4096, kernel.RW)
        cpu.mem_map(COPY + page + 4096, size - page - 4096, uc.UC_PROT_READ)
        cpu.mem_write(COPY, data)

        def watch(_cpu, _kind, address, width, value, _user):
            require(self.operation == 28 and not self.copy_writes
                    and (address, width, value) == (COPY + offset, 1, 0), 'unexpected guest preset store')
            self.copy_writes.append((offset, width, value))

        cpu.hook_add(uc.UC_HOOK_MEM_WRITE, watch, begin=COPY, end=COPY + size - 1)
        init = self.kernel.execute(self.kernel.symbols['Data_init'], COPY, budget=1000)
        require(init['r0'] == 0, 'original Backup parser rejected the guest copy')
        return result

    def _on_unapplied(self, cpu, access, address, size, value, user):
        if size == 4 and address in self.tls_places:
            require(self.words(address, 1) == [self.tls_places[address]], 'changed TLS slot')
            return
        super()._on_unapplied(cpu, access, address, size, value, user)

    def _on_code(self, cpu, pc, width, user):
        if 0xFFFF0FA0 <= pc < 0xFFFF0FE0 and width == 4 and pc % 4 == 0:  # E9864 kuser
            self.trace[pc] += 1
            return
        super()._on_code(cpu, pc, width, user)
        if pc in self.probes:
            self.probes[pc](*self._registers())

    def _begin(self, opcode, key, output=None):
        require(self.message is None and self.operation is None, 'nested Backup operation')
        self.syscalls.clear()
        self.operation, self.key, self.output = opcode, key, output

    def _size(self, key, *_):
        index = len(self.sizes)
        require(index < 760 and self.user.reg_read(arm.UC_ARM_REG_LR) == VIEW + 0x2E5489,
                'unexpected size caller')
        if not index:
            raw = bytes(self.user.mem_read(SIZE_TABLE, 760 * 4))
            require(sha256(raw).hexdigest() == TABLE_SHA, 'unrecognized size table')
        require(self.words(SIZE_TABLE + index * 4, 1) == [key], 'out-of-order size request')
        self._begin(0, key)

    def _read(self, key, output, *_):
        require(key in self.read_keys and self.user.reg_read(arm.UC_ARM_REG_LR) == OBJ + 0x41832B,
                f'unexpected Backup read {key:#x}')
        width = self.read_widths.get(key, 1)
        require(orig.in_range(output - 8, width + 16, orig.USER_STACK, orig.USER_STACK_SIZE)
                or (width == 1 and (output == backup.OUTPUT or (key, output) in self.global_reads)),
                'unexpected Backup output')
        before = bytes(self.user.mem_read(output - 8, width + 16))
        value = before[8:9] if key == ABSENT else self.preset.read_unit(key)
        require(len(value) == width, 'unexpected Backup property width')
        self.guarded_read = before[:8] + value + before[-8:]
        self._begin(3, key, output)

    def _attr(self, index, subsystem, key, source):
        require((index, subsystem, key) == (0, 0x107, ATTR)
                and self.user.reg_read(arm.UC_ARM_REG_LR) == OBJ + 0x418159
                and orig.in_range(source, 1, orig.USER_STACK, orig.USER_STACK_SIZE)
                and self.user.mem_read(source, 1) == b'\0' and not self.copy_writes,
                'unexpected setting attribute transaction')
        self._begin(28, key, source)

    def _finish_transport(self, opcode, raw, expected, routine):
        require(self.operation == opcode and self.message is None and len(self.syscalls) == 3,
                'incomplete Backup lifecycle')
        alloc, sync, free = self.syscalls
        for event, path in ((alloc, 'vpool_alloc'), (sync, 'func_cb_sync'),
                            (sync, 'backup_osal_call_func'), (sync, routine), (free, 'vpool_free')):
            require(event['kernel']['known_paths'].get(path) == 1, f'original {path} traversal')
        require(raw == sync['reply_words'][1] == expected, f'{routine} status for {self.key:#x}')
        self.operation = None

    def _size_result(self, raw, *_):
        slot = self.preset.search_id(self.key)
        self._finish_transport(0, raw, MISSING if slot is None else slot.size, 'Backup_get_datasize')
        self.sizes.append((self.key, raw))

    def _attr_result(self, raw, *_):
        self._finish_transport(28, raw, 1, 'Backup_write_setting_attr')
        require(len(self.copy_writes) == 1, 'missing constructor store')

    def _read_result(self, raw, *_):
        count = MISSING if self.key == ABSENT else len(self.guarded_read) - 16
        self._finish_transport(3, raw, count, 'Backup_read')
        check_read_reply(self.syscalls[1]['reply_words'], self.key, self.output, raw)
        self.raw_status = raw

    def _manager_result(self, status, *_):
        require(status == int(self.key == ABSENT), 'BackupManager status')
        require(self.user.mem_read(self.output - 8, len(self.guarded_read)) == self.guarded_read,
                'BackupManager output guard')
        observed = self.guarded_read[8]
        if self.key in self.overrides:
            require(len(self.guarded_read) == 17, 'only byte inputs can vary')
            self.user.mem_write(self.output, bytes([self.overrides[self.key]]))
        self.reads.append((self.key, self.raw_status, status, observed,
                           self.user.mem_read(self.output, 1)[0]))

    def _service_ioctl(self, event):
        fd, cmd, arg, _ = event['r0_r3']
        require((event['interrupt'], event['syscall'], event['svc_pc'], event['cpsr'] & 0x3F, fd) ==
                (2, orig.IOCTL_SYSCALL, self.libc + orig.SVC_RVA, 0x10, orig.USER_FD)
                and self.user.mem_read(event['svc_pc'], 4) == pack('<I', 0xEF000000)
                and orig.in_range(arg, 8, orig.USER_STACK, orig.USER_STACK_SIZE), 'unexpected panel syscall')
        queue, content = self.words(arg, 2)
        self.calls[queue, cmd] += 1
        if queue in (kernel.QUEUE, kernel.TIMER_QUEUE):
            return self._log_ioctl(event, cmd)
        require(self.operation is not None and queue == backup.QUEUE, 'unexpected panel queue')
        if cmd != backup.SYNC_MSG:
            return super()._service_ioctl(event)
        if self.operation == 3:
            result = super()._service_ioctl(event)
            require(self.user.mem_read(self.output - 8, len(self.guarded_read)) == self.guarded_read,
                    'Backup user copy or neighboring bytes')
            return result
        require(len(self.syscalls) == 1 and self.message is not None
                and orig.in_range(content, 12, orig.USER_STACK, orig.USER_STACK_SIZE)
                and self.words(content, 3) == [self.message, 0, 0], 'unexpected synchronous arguments')
        args = [self.key] if self.operation == 0 else [0, 0x107, ATTR, self.output]
        request = [self.operation, 0, len(args), queue, 0, 0, *args]
        require(self.words(self.message, len(request)) == request, 'unexpected Backup argument words')
        run = self.kernel.ioctl(cmd, arg)
        response = self.words(self.message, len(request))
        require(run['r0'] == 0 and response[:1] + response[2:] == request[:1] + request[2:],
                'unexpected synchronous response')
        self.syscalls.append(event | {'kernel': run, 'reply_words': response})
        return run['r0']

    def _check_request(self, event):
        if event['queue'] == kernel.QUEUE and event['command'] == kernel.ALLOC:
            address = event['content']
            require(orig.in_range(address, 12, orig.USER_STACK, orig.USER_STACK_SIZE), 'log allocation extent')
            destination, size, flags = self.words(address, 3)
            if size != orig.REQUEST_SIZE and any(size == 32 + length for _, length in self.log_shapes):
                require(flags == 0 and self.active_message is None and self.queued_message is None
                        and orig.in_range(destination, 4, orig.USER_STACK, orig.USER_STACK_SIZE),
                        'event trace allocation')
                return destination
        return super()._check_request(event)

    def _log_ioctl(self, event, cmd):
        require(self.operation is None, 'log inside a Backup operation')
        if cmd == kernel.ALLOC:
            self.syscalls.clear()
        elif cmd == kernel.SEND:
            require(self.active_message is not None, 'missing event log allocation')
            header = self.words(self.active_message, 9)
            require(header[0] == 0x830002 and tuple(header[1:3]) in self.log_shapes
                    and header[2] + 32 == self.log_size, 'unexpected event log header')
        result = orig.LoggerBridge._service_ioctl(self, event)
        require(result == 0, 'original log ioctl result')
        if cmd == kernel.ALLOC:
            self.log_size = self.words(self.syscalls[-1]['content'], 3)[1]
            require(orig.in_range(self.active_message - 12, self.log_size + 12,
                                  kernel.USER_POOL, kernel.POOL_SIZE), 'log block outside pool')
        elif cmd == kernel.SEND:
            require(header == self.words(self.queued_message, 9), 'event log changed during send')
            self.logs.append(header)
            self.kernel.consume()  # E9809 listener, one original dequeue and free
            self.queued_message = None
        return result

    def execute(self, entry, *args, until=orig.USER_RETURN, seed=None, instructions=90_000, services=16):
        """One bounded Thumb call or explicitly bracketed original fragment."""
        require(0 < instructions <= 6_000_000 and 0 <= services <= 2400, 'panel execution limits')
        require(not entry & 1 and self.image.executable(entry) and len(args) <= 4, 'panel entry or arguments')
        require(until == orig.USER_RETURN or self.image.executable(until), 'panel boundary')
        require(self.operation is None and self.message is None and self.active_message is None
                and self.queued_message is None, 'outstanding guest message at entry')
        self.trace.clear()
        self.syscalls.clear()
        self.site_events.clear()
        self.trace_sites = frozenset()
        for index, reg in enumerate(orig.REGS):
            self.user.reg_write(reg, args[index] if index < len(args) else 0)
        self.user.reg_write(arm.UC_ARM_REG_CPSR, 0x10)
        self.user.reg_write(arm.UC_ARM_REG_SP, self.stack_top)
        self.user.reg_write(arm.UC_ARM_REG_LR, orig.USER_RETURN)
        for index, value in (seed or {}).items():
            require(4 <= index <= 11 and until != orig.USER_RETURN, 'unexpected entry register')
            self.user.reg_write(orig.REGS[index], value)
        pc = entry | 1
        try:
            for step in range(services + 1):
                self.pending = None
                remaining = instructions - self.trace.total()
                require(remaining > 0, 'instruction budget')
                self.user.emu_start(pc, until, count=remaining)
                if self.pending is None:
                    require(self.user.reg_read(arm.UC_ARM_REG_PC) == until, 'wrong stop or instruction budget')
                    require(self.operation is None and self.message is None and self.active_message is None
                            and self.queued_message is None, 'outstanding guest message at boundary')
                    if until == orig.USER_RETURN:
                        return self._finish_call(entry)['r0']
                    return self._registers()[0]
                if 'reason' in self.pending:
                    raise kernel.ReplayBoundary(self.pending)
                require(step < services, 'service budget')
                event = self.pending
                context = self.user.context_save()
                result = self._service_ioctl(event)
                self.user.context_restore(context)
                self.user.reg_write(arm.UC_ARM_REG_R0, result)
                pc = event['return_pc']
        except (ValueError, uc.UcError, kernel.ReplayBoundary) as error:
            pc = self.image.where(self.user.reg_read(arm.UC_ARM_REG_PC))
            raise ValueError(f'panel PC={pc}, r0-r3={self._registers()}: {error}') from error

    def snapshot(self):
        """Restore both guest CPUs and all their writable memory between independent cases."""
        state = [(cpu, cpu.context_save(),
                  [(lo, bytes(cpu.mem_read(lo, hi - lo + 1))) for lo, hi, prot in cpu.mem_regions()
                   if prot & uc.UC_PROT_WRITE]) for cpu in (self.user, self.kernel.cpu)]
        stores = self.copy_writes.copy()

        def restore():
            for cpu, context, regions in state:
                cpu.context_restore(context)
                for address, data in regions:
                    cpu.mem_write(address, data)
            self.copy_writes[:] = stores
            self.reads.clear()
            self.logs.clear()
            self.calls.clear()
            self.overrides.clear()
            self.probes = probes.copy()

        probes = self.probes.copy()
        return restore
