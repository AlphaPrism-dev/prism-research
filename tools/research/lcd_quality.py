"""Replay Display Quality using the project's Python Unicorn and original Backup IPC harnesses.

Run python -m tools.research.lcd_quality DEV from the project root.
DEV is the ILCE-6400 2.00 updater's firmware.tar_unpacked/0700_part_image/dev.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path

from unicorn import arm_const as arm

from tools.research import lcd_models as models
from tools.research import lcd_power as power
from tools.research import lcd_replay as panel
from tools.research.lcd_runtime import (
    ABSENT, CAUTION as C, COPY, MISSING, OBJ as O, QUALITY, SCRATCH, VIEW as V, backup, orig, require,
)

ROOT, HIGH, STANDARD = C + 0xC59628, C + 0xC36108, C + 0xB91E48
ROW, MANAGER, FRAME = SCRATCH + 0x8000, SCRATCH + 0x8200, SCRATCH + 0x8400
OUTPUT, PARAMS = SCRATCH + 0x8600, SCRATCH + 0x8800
POWER_NAME, PROCESS = V + 0x6688CC, 0xE6
# Status words at +4, +8, +0x10, +0x14 in that order. No sub-micro frame is supplied.
ALONE, WITH_USB, UNUSED = (2, 2, 0, 1), (2, 2, 1, 2), (1, 1, 0, 3)
ADAPTER_PAIRS = ((0x107147F, 0x1071473), (0x1071483, 0x1071477), (0x1071481, 0x1071475))
EXTRA_READS = (0x10708BF, 0x10708BF, 0x1070087, 0x10708BF, 0x10708BF) * 2
LINKED = {
    0x10000000: '0148eb7560caaaa3d7c27aea73e65d9d99bec643152870c6ee093b8821e78540',
    0x14000000: '50f8e55ab99df439e1021b8da307f4db0b7e053a137e209704b8621fa4e9a4b3',
}


@dataclass(frozen=True)
class Case:
    name: str
    report: tuple[int, int, int, int]
    device: int = 1
    factor: int | None = None
    unavailable: str = ''
    other_caller: bool = False
    null_context: bool = False
    cold: bool = False


def cases():
    for label, status in (('alone', ALONE), ('with-usb', WITH_USB), ('unused', UNUSED)):
        for device in range(3):
            yield Case(f'{label}-{device}', status, device)
        yield Case(f'{label}-second', status, 0, other_caller=True)
    for factor in (0x1C9, 0x1CA, 0x1CB):
        yield Case(f'factor-{factor:x}', ALONE, factor=factor)
    yield Case('two-inhibitors', UNUSED, factor=power.FACTOR)
    yield Case('inhibit-unavailable', ALONE, unavailable='inhibit')
    yield Case('power-unavailable', UNUSED, unavailable='power')
    yield Case('power-null-model', UNUSED, unavailable='instance')
    yield Case('null-context', ALONE, null_context=True)
    yield Case('null-second-context', UNUSED, 0, other_caller=True, null_context=True)
    yield Case('cold-feature-table', UNUSED, cold=True)
    # Counterfactual notifications isolate the three power fields from the supply enum.
    yield Case('type-acv-supply-alone', (1, 1, 0, 1))
    yield Case('type-battery-supply-unused', (2, 2, 0, 3))
    yield Case('unknown-supply', (2, 2, 0, 0))
    yield Case('unclear-supply', (2, 2, 0, 4))


def ensure_ready(tree: Path):
    tree = panel.ensure_ready(tree)
    config = tree / power.MODEL_CONFIG
    require(config.is_file() and config.resolve().is_relative_to(tree),
            f'Missing {config}. Run python -m tools.research.unpack_firmware firmware/Update_ILCE6400V200.exe')
    require(sha256(config.read_bytes()).hexdigest() == power.MODEL_SHA, 'ModelCautionConfig.so identity')
    digests = panel.inspect_presets(tree)
    for name, digest in digests.items():
        path = (tree.parents[1] / backup.PRESET_REL).with_name(name)
        preset = panel.BK4PresetState(path.read_bytes(), digest)
        keys = (power.SUBTYPE, power.PROFILE, QUALITY, *range(0x1071473, 0x107148B))
        expected = (3, 52, 1, 1, 1, 0, 0, 1, 1, 1, 1, 0, 0, 1, 1, 1, 1, 2, 2, 2, 2, 1, 1, 2, 1, 2, 1)
        require([preset.read_unit(k) for k in keys] == [bytes([v]) for v in expected]
                and preset.read_unit(power.TABLE) == b'\xff' * 1024, f'display preset differs in {name}')
    return tree


def init_nodes(m):
    """Run the actual root, child and property constructors. No other menu trees."""
    got = C + 0xB0C1C8
    m.execute(V + 0x43905C, MANAGER, services=0)
    require(m.words(MANAGER, 1) == [V + 0x905930], 'process manager vptr')
    m.put(ROW + 0x16C, MANAGER)
    m.fragment(C + 0x939C00, C + 0x939C52, seed={4: got})
    standard_properties = m.user.reg_read(arm.UC_ARM_REG_R10)
    m.fragment(C + 0x939C5C, C + 0x939C70, seed={4: got, 10: standard_properties})
    m.fragment(C + 0x93D9FC, C + 0x93DA1E, seed={4: got})
    children, count = m.words(ROOT + 4, 2)
    require(count == 2 and m.words(children, 2) == [HIGH, STANDARD] and m.words(C + 0xB8A6D4, 1) == [ROOT]
            and m.execute(V + 0x2078C8, ROW, ROOT, services=0) == PROCESS, 'LCD Quality tree')
    for address, name in ((HIGH, 'High'), (STANDARD, 'Standard')):
        symbol = m.image.by_name['CautionConfig.so'].defined['cmnViewSettingNodeLCDQuality' + name]
        require(address == C + symbol.value, 'child identity')
    reset = m.snapshot()
    require(m.execute(V + 0x207930, ROW, ROOT, services=3) == MISSING
            and m.trace[V + 0x492B3C] == 1 and not m.trace[V + 0x207AB4],
            'uninitialized children produced a menu selection')
    reset()
    require(m.execute(C + 0x7C6AEA, ROOT, children, count, services=0) == 1
            and m.words(ROOT + 0x18, 1) == [1] and m.words(HIGH + 0x24, 1) == [2]
            and m.words(STANDARD + 0x24, 1) == [1], 'initSettingNode initial selection')
    m.put(FRAME + 8, ROOT)


def inhibit(m, record, live, case):
    if case.unavailable != 'inhibit' and m.words(record + 8, 1) == [0x10000]:
        m.put(record + 8, 0x30000)
    if case.factor is not None:
        require(m.execute(m.mwf + 0x1ECF8, power.INH_MGR, case.factor, 1, services=0) == 0
                and m.execute(m.mwf + 0x1EDAC, power.INH_MGR, services=0) == 0,
                'inhibit manager update')
        require(m.words(live, 1) == [1] and m.words(live + 56, 1) == [1 << (case.factor % 32)],
                'inhibit change did not reach the live table')
    values, features = [], []
    m.probes[V + 0x4125F8] = lambda number, *_: values.append(number)
    m.probes[m.mwf + 0x1E32C] = lambda feature, _, mode, _r3: features.append((feature, mode))
    m.fragment(V + 0x2111BC, V + 0x2111E2, ROW, 1, 1)
    del m.probes[V + 0x4125F8], m.probes[m.mwf + 0x1E32C]
    gate = m.user.reg_read(arm.UC_ARM_REG_R9)
    m.check_path(V, 0x412584, 0x4125E2, 0x2111E0)
    if case.unavailable == 'inhibit':
        require(not features and not values and gate == 1 and m.trace[V + 0x412604] and not m.trace[O + 0x5C199C],
                'isInhOn failure default')
        return gate, None
    m.check_path(O, 0x5C199C, 0x5C0A7C, 0x5C0ACA)
    m.check_path(m.mwf, 0x1E32C, 0x1E16C, 0x1E1CC, 0x1E1E4)
    require(features == [(power.INHIBIT, 0)] and m.trace[m.mwf + 0x1E1B2] == 159
            and gate == int(case.factor == power.FACTOR)
            and values == [200 if gate else 100], 'inhibit reduction or value')
    return gate, values[0]


def check_row(supply, gate, row_state, value, serial, child):
    """Keep row-state enums, zero-based values and one-based child serials distinct."""
    unused = supply == 3
    require(row_state == (3 if gate or unused else 1), 'row gray state')
    require((value, serial, child) == ((0, 1, HIGH) if unused else (1, 2, STANDARD)), 'menu child or value')


def row(m, gate, supply):
    values, selected, status = [], [], []
    m.probes[V + 0x492B3C] = lambda *regs: values.append(regs[3])
    m.probes[V + 0x207BD8] = lambda serial, *_: selected.append(serial)
    m.probes[V + 0x454AA0] = lambda number, *_: status.append(number)
    # Use the gate returned by the prologue and the actual LCD node as the
    # current loop element. The traversal of the other Setup rows is out of scope.
    m.fragment(V + 0x211260, V + 0x2112B0, seed={4: ROW, 7: FRAME, 9: gate}, services=6)
    for pc in (0x492B3C, 0x207BD8, 0x454AA0):
        del m.probes[V + pc]
    m.check_path(V, 0x211266, 0x2112D6, 0x4391D4, 0x492AEC, 0x207BAE, 0x207930, 0x43931C,
                 0x492B00, 0x454A70, 0x207AB4)
    m.check_path(C, 0x7C715C, 0x7C70FC)
    unused = supply == 3
    independent = gate and not unused
    require(bool(m.trace[V + 0x21129C]) == independent and bool(m.trace[V + 0x2112DE]) != independent,
            'row inhibitor branch')
    count = 2 + int(unused) + int(bool(gate) and unused)
    require(m.trace[V + 0x454A70] == count and m.trace[O + 0x8448F4] == count
            and m.trace[O + 0x6716A6] == len(status)
            and status == ([] if supply is None else [supply] * count)
            and m.trace[V + 0x454AAC] == (count if supply is None else 0), 'power request outcome')
    require(values == ([0, 0] if unused else [1]) and len(selected) == 1
            and m.trace[V + 0x492B30] == int(not unused)
            and m.trace[V + 0x207C1E] == (0 if gate or unused else 2), 'row getter path')
    expected = [(0x10708BF, 1, 0, 2, 2)] + ([] if unused else [(QUALITY, 1, 0, 1, 1)])
    require(m.reads == expected, 'row Backup calls')
    state, = m.words(ROOT + 0x24, 1)
    require(m.execute(C + 0x7C6BD2, ROOT, OUTPUT, services=0) == 1, 'getSelectedItem')
    child, = m.words(OUTPUT, 1)
    check_row(supply, gate, state, values[-1], selected[0], child)
    require(m.words(ROOT + 0x18, 1) == selected and m.words(child + 0x24, 1) == [2], 'stored menu selection')
    # Only the cached grayout check, ending before any widget access.
    end = V + (0x20C944 if state == 3 else 0x20C958)
    m.fragment(V + 0x20C926, end, ROOT)
    require(m.trace[C + 0x7C6F8C] == 1 and not m.trace[V + 0x454A70], 'cached Center decision')
    return {'state': state, 'value': values[-1], 'serial': selected[0], 'child': child - C,
            'power_queries': count, 'center_exit': end - V, 'reads': [r[:4] for r in m.reads]}


def panel_call(m, queue, case, supply, pending):
    before = len(m.reads)
    checks = []

    def run():
        m.probes[V + 0x322D24] = lambda value, *_: checks.append(value)
        m.probes[V + 0x322D30] = lambda *_: checks.append(None)
        if case.other_caller:
            m.fragment(V + 0x22EDD0, V + 0x22EDDC, seed={5: 0 if case.null_context else ROW},
                       instructions=180_000, services=48)
        elif case.null_context:
            pattern = m.execute(V + 0x2BF758, services=0)
            m.execute(V + 0x2BFE4C, pattern, 0, case.device, services=0)
        else:
            m.fragment(V + 0x40ACD6, V + 0x40ACE2, seed={4: case.device}, instructions=180_000, services=48)
        del m.probes[V + 0x322D24], m.probes[V + 0x322D30]
        m.check_path(V, 0x2C010C if case.other_caller else 0x2BFE4C)
        queries = 0 if case.null_context else 1 + int(supply == 3 and not case.cold)
        require(m.trace[V + 0x322CF4] == queries and m.trace[O + 0x8448F4] == queries
                and checks == [supply] * queries, 'panel power queries')
        if case.unavailable == 'instance':
            m.check_path(O, 0x8411CA)
        if case.unavailable == 'power':
            m.check_path(O, 0x8495C0)
        if not case.null_context:
            entry = (0x2BFE80 if case.other_caller else 0x2BFBB0) if supply == 3 else (
                models.OTHER_PANEL if case.other_caller else models.PANEL)
            m.check_path(V, entry, 0x2F11E4)
            primary_ac = supply == 3 and not case.other_caller
            require(m.trace[V + 0x2AAFE0] == int(primary_ac)
                    and m.trace[V + 0x2BFBD8] == int(primary_ac and not case.cold)
                    and m.trace[V + 0x2BFCC4] == int(case.cold), 'feature or local selector branch')

    events = models.capture_requests(m, queue, run, pending)
    reads = m.reads[before:]
    if case.null_context:
        require(not events and not reads, 'null panel context')
    else:
        local_high = supply == 3 and not case.cold
        pair = ADAPTER_PAIRS[case.device] if local_high else panel.PAIRS[case.device, 1]
        if case.cold:
            pair = (0x1071484, 0x1071478)
        keys = (() if local_high else (QUALITY,)) + pair + EXTRA_READS
        require(reads == [(k, 1, 0, v, v) for k in keys for v in (m.preset.read_unit(k)[0],)],
                'panel request keys')
        check_pair(events, reads[:2] if local_high else reads[1:3])
    return events, [r[:4] for r in reads[:-len(EXTRA_READS)]], checks


def check_pair(events, pair):
    require(len(pair) == 2 and len(events) == 2 and all(e[0] for e in events)
            and events[0][0] != events[1][0], 'expected two live events')
    require([event[1:] for event in events] == [
        (11, 0x1200B01E, pair[0][-1], None), (15, 0x1200F05A, None, pair[1][-1]),
    ], 'resolution or still EE payload')


def check_preserved_output(m):
    """Separate post-read byte inputs from the genuine failed read of the absent control."""
    canary = 0xD3D3D3D3
    target = backup.OUTPUT
    m.user.mem_write(target - 8, b'\xFF' * 17)
    status = m.execute(O + 0x418318, ABSENT, target, services=3)
    require(status == 1 and m.reads == [(ABSENT, MISSING, 1, 255, 255)], 'absent control reply')
    m.put(OUTPUT, canary)
    result = m.fragment(V + 0x492B34, V + 0x492B40, status, seed={4: OUTPUT, 7: target - 7})
    require(result == 1 and m.words(OUTPUT, 1) == [canary] and not m.trace[V + 0x492B3C],
            'missing control changed the result')
    for value in range(256):
        m.put(OUTPUT, canary, canary, canary)
        m.user.mem_write(FRAME + 7, bytes([value]))
        result = m.execute(V + 0x492B34, seed={4: OUTPUT + 4, 7: FRAME}, until=V + 0x492B40, services=0)
        require(result == 1 and m.trace[V + 0x492B3C] == int(value < 2)
                and m.words(OUTPUT, 3) == [canary, value if value < 2 else canary, canary],
                'getter output or return changed')
    return {'absent_status': status, 'getter_status': result, 'post_read_bytes': 256}


def check_nonempty_list(m, record):
    """Reuse an actual output list. Check both replacement and rejection after a previous result."""
    m.execute(O + 0x8420BA, PARAMS, 0, services=0)
    cases = ((5, (None, None, 3)), (0, (1, 1, None)), (5, (None, None, 3)), (5, (None, None, None)))
    seen = []
    for index, (request, values) in enumerate(cases):
        if index == 3:
            m.put(record + 8, 0x10000)
        result = m.execute(V + 0x2F1212, POWER_NAME, request, PARAMS, 0, services=0)
        require(result == int(index != 3) and m.trace[O + 0x84135C], 'power list replacement')
        observed = tuple(models.read_param(m, PARAMS, key) for key in (0x100, 0x101, 0x110))
        require(observed == values, 'stale power parameter')
        seen.append((request, result, *observed))
        if request == 0:
            # Request 0 succeeds with type and jack only. Observe the lookup
            # block on that list without pretending it came from request 5.
            m.fragment(V + 0x454A8E, V + 0x454AAE, seed={7: PARAMS - 4})
            require(m.user.reg_read(arm.UC_ARM_REG_R4) == 0 and not m.trace[V + 0x454AA0],
                    'nonempty list missing supply')
    m.execute(O + 0x84145C, PARAMS, services=0)
    return seen


def display_refusal(m, queue, model, registered):
    """No ObjDisplay responder. Let the original absent or unready model reject the setter."""
    pending = power.notify(m, queue, model, ALONE)
    if registered:
        record, _ = models.register_model(m, 6, 'Display', 0x53191C)
        m.put(record + 8, 0x30000)
    calls = []
    m.probes[O + 0x8448F4] = lambda _mgr, ident, request, _: calls.append((ident, request))
    result = m.execute(V + 0x43914C, MANAGER, PROCESS, 1, services=3)
    m.check_path(V, 0x492EB4, 0x492B4C, 0x492C96)
    require(result == 0 and calls == [(7, 5), (6, 32)] and m.trace[O + 0x53069A] == int(registered)
            and not m.reads and not m.trace[O + 0x418274] and not m.trace[O + 0x842598]
            and m.execute(O + 0x84264C, queue, 0, services=0) == len(pending), 'Display request refusal')
    return result


def selection_input(m, queue, actors, receiver, device, value):
    """Isolate an output-device word and a proposed choice. Stop before Bkup_Write."""
    params = m.stack_top - 0x5000
    m.execute(O + 0x8420BA, params, 0, services=0)
    if device is not None:
        m.put(FRAME + 0x18, device)
        m.fragment(O + 0x5311CA, O + 0x531578, seed={7: FRAME, 6: params})
        require(models.read_param(m, params, 0x1200600B) == device, 'display parameter packaging')
    valid = device is not None and value in (0, 1)

    def consume():
        end = V + (0x492C8E if valid else 0x492C9C)
        m.fragment(V + 0x492B70, end, seed={4: value, 7: params}, instructions=180_000, services=48)
        require(not m.trace[O + 0x418274], 'unexpected Backup write')
        if valid:
            require(m._registers()[:2] == [QUALITY, params + 0x17]
                    and m.user.mem_read(params + 0x17, 1) == bytes([value])
                    and m.image.word(m.image.plt_slots[V + 0x1509F0]) == O + 0x418275, 'pending selector')
        else:
            require(m.user.reg_read(arm.UC_ARM_REG_R4) == 0 and not m.trace[V + 0x492C88],
                    'invalid selection did not fail')

    events = models.capture_requests(m, queue, consume)
    summary = {'device': device, 'input': value, 'requests': [], 'write_boundary': 0x492C8E if valid else None}
    if valid:
        keys = panel.PAIRS[device, value] + EXTRA_READS
        require(m.reads == [(k, 1, 0, v, v) for k in keys for v in (m.preset.read_unit(k)[0],)],
                'proposed value consulted the wrong preset keys')
        check_pair(events, m.reads[:2])
        panel.dispatch_requests(m, receiver, queue, actors, events, summary)
    else:
        require(not m.reads and not events, 'invalid input issued requests')
    return summary


def transitions(m, queue, model, inh_record, live):
    """Keep the original model and menu objects across notifications without restoring the guest."""
    updates = []
    for report in (UNUSED, ALONE, WITH_USB, UNUSED, ALONE):
        m.logs.clear()
        m.reads.clear()
        pending = power.notify(m, queue, model, report)
        gate, _ = inhibit(m, inh_record, live, Case('transition', report))
        menu = row(m, gate, report[3])
        ids = [m.words(ptr + 4, 1)[0] for ptr in pending]
        for event in pending:
            require(m.execute(O + 0x842574, queue, 0, services=0) == event, 'transition pop order')
        require(m.execute(O + 0x84264C, queue, 0, services=0) == 0, 'unaccounted transition event')
        updates.append((report[3], menu['state'], menu['value'], ids))
    return updates


def controls(m, queue, records, actors, receiver, restore):
    record, model, inh_record, live = records
    restore()
    outputs = check_preserved_output(m)
    restore()
    power.notify(m, queue, model, UNUSED)
    replacements = check_nonempty_list(m, record)
    restore()
    callbacks = power.capture_factor(m, live)
    restore()
    updates = transitions(m, queue, model, inh_record, live)
    refused, choices = [], []
    for registered in (False, True):
        restore()
        refused.append(display_refusal(m, queue, model, registered))
    for device, value in ((1, 0), (1, 1), (2, 0), (2, 1), (None, 1), (1, 2), (1, 255)):
        restore()
        choices.append(selection_input(m, queue, actors, receiver, device, value))
    return {'outputs': outputs, 'capture': callbacks, 'display_refusals': refused,
            'choices': choices, 'transitions': updates, 'nonempty_list': replacements}


def scenario(m, queue, actors, receiver, records, case):
    model_record, model, inh_record, live = records
    pending = power.notify(m, queue, model, case.report)
    prefix = [m.words(event + 4, 1)[0] for event in pending]
    gate, result = inhibit(m, inh_record, live, case)
    supply = case.report[3]
    if case.unavailable == 'power':
        m.put(model_record + 8, 0x10000)
        supply = None
    if case.unavailable == 'instance':
        m.put(model_record + 0x1C, 0)
        supply = None
    menu = row(m, gate, supply)
    events, reads, queries = panel_call(m, queue, case, supply, pending)
    summary = {'case': case.name, 'report': case.report, 'factor': case.factor, 'inhibit_value': result,
               'gate': gate, 'menu': menu, 'pending': prefix, 'device': case.device,
               'panel_checks': queries, 'panel_reads': reads, 'requests': []}
    panel.dispatch_requests(m, receiver, queue, actors, events, summary)
    return summary


def layout(tree, tls, receiver, base, reverse):
    m = power.QualityRuntime(tree, base, tls)
    require(m.image.set_sha256 == LINKED[base], 'combined image identity')
    models.check_labels(m)
    queue = models.init_managers(m)
    actors = {r.model_id: models.init_model(m, r) for r in (models.DISPLAY, models.STILL)}
    models.init_save_table(m)
    power.init_caution(m, power.init_view(m, queue))
    model_record, model = power.init_power(m)
    inh_record, live = power.init_inhibit(m)
    records = model_record, model, inh_record, live
    init_nodes(m)
    cold = m.snapshot()
    table = power.init_features(m)
    restore = m.snapshot()
    runs = []
    for case in sorted(cases(), key=lambda c: c.name, reverse=reverse):
        (cold if case.cold else restore)()
        try:
            runs.append(scenario(m, queue, actors, receiver, records, case))
        except (ValueError, KeyError) as error:
            raise ValueError(f'{case.name}, provider layout {base:#x}: {error}') from error
    known = controls(m, queue, records, actors, receiver, restore)
    require(not m.overrides and m.copy_writes == [(0xB8DC4, 1, 0)]
            and m.kernel.read(COPY, len(m.preset.raw)) == bytes(m.preset.raw), 'preset or read drift')
    return m.image.set_sha256, {'table_sha256': table, 'controls': known,
                                 'cases': sorted(runs, key=lambda x: x['case'])}


def verify(tree):
    tree = ensure_ready(tree)
    tls = panel.loader.replay_layout(tree)
    receiver = panel.av.PanelDispatcher((tree / panel.IMAGE).read_bytes())
    layouts, results = {}, []
    for idx, base in enumerate(sorted(orig.LINKED_SETS_BY_PROVIDER_BASE)):
        digest, result = layout(tree, tls, receiver, base, bool(idx))
        layouts[hex(base)] = digest
        results.append(result)
    require(len(results) == 2 and results[0] == results[1], 'quality observations differ by layout or order')
    return {'schema': 'ilce6400-display-quality-v1', 'layouts': layouts, 'presets': panel.PRESETS_SHA,
            'avcam': panel.av.SHA, **results[0]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('dev', type=Path)
    print(json.dumps(verify(parser.parse_args().dev), indent=2, sort_keys=True))


if __name__ == '__main__':
    main()
