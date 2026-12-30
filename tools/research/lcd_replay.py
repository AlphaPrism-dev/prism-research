"""Verify ILCE-6400 panel requests with the original Python Unicorn and UIPC harnesses.

Run from the project root: python -m tools.research.lcd_replay [DEV [ARCHIVE]]
DEV is the extracted firmware.tar_unpacked/0700_part_image/dev directory.
ARCHIVE is the optional, hash-pinned E0740 control file.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path

from project_paths import PROJECT_ROOT
from src.a6400.execution.backup_service import BK4PresetState, DEFAULT_PRESET_SHA256
from tools.research import lcd_avcam as av
from tools.research import lcd_models as models
from tools.research import libmpr_original_backup as backup
from tools.research import libmpr_original_loader_tls as loader
from tools.research import libmpr_original_logger as orig
from tools.research import libmpr_process_scope as scope
from tools.research.lcd_models import DISPLAY, STILL, PANEL, OTHER_PANEL, REAPPLY
from tools.research.lcd_runtime import COPY, OBJ, QUALITY, PanelRuntime, require

IMAGE = Path('nflasha3_unpacked/av-cam.bin')
PRESETS_SHA = '77a845c8f02a05f7d5bfb3590f185d70aa5f0435d442863e54ee1778cae3262a'
# Device and quality select one pair. First the resolution, then the still-EE request.
PAIRS = {
    (0, 0): (0x1071485, 0x1071479), (0, 1): (0x1071486, 0x107147A),
    (1, 0): (0x1071489, 0x107147D), (1, 1): (0x107148A, 0x107147E),
    (2, 0): (0x1071487, 0x107147B), (2, 1): (0x1071488, 0x107147C),
}


def ensure_ready(tree: Path) -> Path:
    tree = (PROJECT_ROOT / tree).resolve()
    root = (PROJECT_ROOT / 'firmware').resolve()
    require(tree.is_relative_to(root) and tree.parts[-2:] == ('0700_part_image', 'dev'),
            'Supply a project firmware extraction ending in 0700_part_image/dev')
    for path in (tree / IMAGE, tree.parent.parent / backup.PRESET_REL, tree / 'nflasha3_unpacked/vmlinux.bin',
                 tree / 'nflasha7_unpacked/lib', tree / 'nflasha15_unpacked/lib', tree / 'nflasha15_unpacked/kmod'):
        require(path.resolve().is_relative_to(root) and path.exists(),
                f'Missing input {path}. Run python -m tools.research.unpack_firmware '
                'firmware/Update_ILCE6400V200.exe and supply the resulting dev directory.')
    return tree


def inspect_presets(tree):
    files = sorted((tree.parent.parent / backup.PRESET_REL).parent.glob('CX6260*.bin'))
    digests = {path.name: sha256(path.read_bytes()).hexdigest() for path in files}
    require(len(digests) == 11 and sha256(json.dumps(digests, sort_keys=True).encode()).hexdigest() == PRESETS_SHA,
            'DX2 preset set differs')
    keys = [QUALITY, *PAIRS[1, 0], *PAIRS[1, 1], *PAIRS[2, 0], *PAIRS[2, 1]]
    for path in files:
        state = BK4PresetState(path.read_bytes(), digests[path.name])
        require([state.read_unit(key) for key in keys] == [bytes([v]) for v in (1, 2, 1, 1, 1, 2, 0, 1, 0)],
                f'DX2 key values differ in {path.name}')
    return digests


@dataclass(frozen=True)
class Case:
    label: str
    entry: int
    device: int
    quality: int
    changes: tuple[tuple[int, int], ...] = ()


def cases():
    for entry in (PANEL, OTHER_PANEL, REAPPLY):
        for quality in (0, 1):
            res, rate = PAIRS[1, quality]
            for mask in range(4):
                edits = []
                if mask & 1:
                    edits.append((res, 1 if quality == 0 else 2))
                if mask & 2:
                    edits.append((rate, 0))
                yield Case(f'{entry:x}-lcd-q{quality}-mask{mask}', entry, 1, quality, tuple(edits))
            for device in (0, 2):
                yield Case(f'{entry:x}-dev{device}-q{quality}', entry, device, quality,
                           ((res, 1 if quality == 0 else 2), (rate, 0)))
        yield Case(f'{entry:x}-unknown', entry, 1, 0xFF)


def expected_reads(case, preset):
    keys = (QUALITY, *PAIRS.get((case.device, case.quality), ()))
    changes = {QUALITY: case.quality, **dict(case.changes)}
    return [(key, 1, 0, original, changes.get(key, original))
            for key in keys for original in (preset.read_unit(key)[0],)]


def check_posts(case, reads, events):
    expected = []
    if case.quality in (0, 1):
        expected.append((DISPLAY.model_id, DISPLAY.event, reads[1][-1], None))
        if case.entry != REAPPLY:
            expected.append((STILL.model_id, STILL.event, None, reads[2][-1]))
    require([event[1:] for event in events] == expected, f'{case.label}: unexpected event payload')
    require(len({event[0] for event in events}) == len(events), 'reused live Event pointer')


def verify_states(m, route, record, model):
    """Route the actual queued request through the decision in each staged state."""
    restore = m.snapshot()
    accepted = []
    last = 6 if route == DISPLAY else 14
    for state in (-10, *range(last + 2)):
        restore()
        m.user.ctl_flush_tb()
        m.put(record + 8, 0x30000)
        m.put(model + 4, state & 0xFFFFFFFF)
        m.execute(OBJ + 0x84409A, seed={4: models.APP, 6: 0}, until=OBJ + 0x3FE7AE, services=3)
        next_state, action, event = m.words(model + 12, 3)
        require(m.trace[OBJ + route.native_path[0]] == 1 and m.words(event + 4, 1) == [route.event],
                'queue delivered a different model event')
        require(next_state == 0xFFFFFFF6 and action in (0xFFFFFFFF, route.selector), 'unexpected transition')
        if action == route.selector:
            accepted.append(state)
    restore()
    m.user.ctl_flush_tb()
    require(accepted == ([2, 5] if route == DISPLAY else list(range(4, 14))), 'state domain drift')
    return accepted


def verify_refusal(m, queue, event, route):
    """A freshly registered, unready model should post a failure event instead of an ObjMsg."""
    m.execute(OBJ + 0x84409A, seed={4: models.APP, 6: 0}, until=OBJ + 0x8440B2, services=3)
    require(m.trace[OBJ + 0x84A9FE] == 1 and not m.trace[OBJ + 0x8411A4] and not m.trace[OBJ + 0xFFF98]
            and len(m.logs) == 1 and m.logs[0][6:9] == [0x16, route.model_id, route.event],
            'unready model escaped the failure path')
    depth = m.execute(OBJ + 0x84264C, queue, 0, services=0)
    require(depth == (2 if route == DISPLAY else 1), 'failure queue depth')
    for _ in range(depth):
        reply = m.execute(OBJ + 0x842574, queue, 0, services=0)
    require(reply and reply != event and m.words(reply + 4, 1) == [0x11004004]
            and m.user.mem_read(reply + 8, 2) == b'\x04\x00', 'model failure event')
    params = m.words(reply + 12, 1)[0]
    require(models.read_param(m, params, 8) == route.event, 'failure lost the request id')


def scenario(m, receiver, queue, actors, case, states):
    changes = dict(case.changes)
    if case.quality != 1:
        changes[QUALITY] = case.quality
    events = models.issue(m, queue, case.entry, case.device, changes)
    reads = expected_reads(case, m.preset)
    require(m.reads[:len(reads)] == reads and all(r[0] in (0x10708BF, 0x1070087)
                                                 for r in m.reads[len(reads):]), 'native key selection')
    check_posts(case, reads, events)
    summary = {'case': case.label, 'panel_reads': reads, 'requests': []}
    study = states if case.label == f'{PANEL:x}-lcd-q0-mask0' else None
    dispatch_requests(m, receiver, queue, actors, events, summary, study)
    return summary


def dispatch_requests(m, receiver, queue, actors, events, summary, states=None):
    """Deliver each original posted event independently, including the mismatch control."""
    if not events:
        return
    rewind = m.snapshot()

    def select(index):
        rewind()
        if index:
            require(m.execute(OBJ + 0x842574, queue, 0, services=0) == events[0][0], 'sibling pop')

    for i, (event, route) in enumerate(zip(events, (DISPLAY, STILL))):
        record, model = actors[route.model_id]
        if states is not None:
            select(i)
            states[route.name] = verify_states(m, route, record, model)
            for kind in (0x10000, 0x10001, 0x6FFFF, 0x70000):
                select(i)
                m.user.ctl_flush_tb()
                m.put(record + 8, kind)
                m.put(model + 4, route.ready_state)
                if kind in (0x10000, 0x70000):
                    verify_refusal(m, queue, event[0], route)
                else:
                    models.deliver(m, event[0], route, model)
            m.user.ctl_flush_tb()
            summary.setdefault('refusals', []).append(route.event)
        select(i)
        m.put(record + 8, 0x30000)
        m.put(model + 4, route.ready_state)
        frame = models.deliver(m, event[0], route, model)
        packet = models.send(m, frame, route, event[3 + i])
        summary['requests'].append({'event': route.event, 'param': route.key, 'message': route.command,
                                    'packet': packet.hex(), 'dispatch': receiver.run(packet),
                                    'mismatch_stop': receiver.run(packet, mismatch=True)['stop']})


def replay_layout(tree, base, tls, receiver, reverse):
    m = PanelRuntime(tree, base, tls)
    models.check_labels(m)
    status = models.check_inputs(m)
    queue = models.init_managers(m)
    actors = {route.model_id: models.init_model(m, route) for route in (DISPLAY, STILL)}
    sizes = models.init_save_table(m)
    restore = m.snapshot()
    states = {}
    runs = []
    for case in sorted(cases(), key=lambda c: c.label, reverse=reverse):
        restore()
        try:
            runs.append(scenario(m, receiver, queue, actors, case, states))
        except (ValueError, KeyError) as error:
            raise ValueError(f'{case.label}, provider layout {base:#x}: {error}') from error
    require(m.kernel.read(COPY, len(m.preset.raw)) == bytes(m.preset.raw), 'guest preset changed')
    return m.image.set_sha256, {'backup': status, 'set_save': sizes, 'accepted_states': states,
                                'runs': sorted(runs, key=lambda row: row['case'])}


def verify(tree: Path):
    tree = ensure_ready(tree)
    stock = inspect_presets(tree)
    receiver = av.PanelDispatcher((tree / IMAGE).read_bytes())
    tls = loader.replay_layout(tree)
    results, layouts = [], {}
    for index, base in enumerate(sorted(orig.LINKED_SETS_BY_PROVIDER_BASE)):
        identity, result = replay_layout(tree, base, tls, receiver, reverse=bool(index))
        layouts[hex(base)] = identity
        results.append(result)
    require(results[0] == results[1], 'panel observations changed with address layout or case order')
    return {'schema': 'ilce6400-panel-requests-v1', 'avcam_sha256': av.SHA, 'preset_sha256': DEFAULT_PRESET_SHA256,
            'layout_sha256': layouts, 'dx2': stock, **results[0]}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('dev', nargs='?', type=Path, default=scope.DEV)
    parser.add_argument('archive', nargs='?', type=Path)
    args = parser.parse_args(argv)
    result = verify(args.dev)
    if args.archive is not None:
        result['legacy_control'] = models.legacy_control(args.archive.read_bytes(), result['backup'])
    print(json.dumps(result, sort_keys=True, indent=2))


if __name__ == '__main__':
    main()
