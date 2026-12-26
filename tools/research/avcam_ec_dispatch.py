"""E1300014–16. Replay a bounded ILCE-6400 frame, EC alarm and two native receivers.

Python connects the existing Unicorn kernel to the managed updater and
three archived E8146 data captures. The caller deliberately supplies the
frame registers, pending interrupt status and order of worker execution.
This harness performs no device operations.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import gc
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
from struct import pack

from tools.research import _avcam_ec_events as events
from tools.research import _avcam_ec_selection as selection
from tools.research._avcam_ec_kernel import (
    AUX, CAPTURES, GOT, ORIL_BASE, SOURCE, TIMER, TIMING, WRITABLE,
    Inputs, Machine, check, ensure_ready, stock,
)
from tools.research._avcam_ec_ports import Pins
from tools.research.avcam_ec_counts import Thresholds

FAST = 0x15E8
TAIL_MARKER = 0xA5A5
BASELINES = {"preview60": (0x13E8, 0x13E8, 0x13E8, 0x14E8),
             "rec60a": (0x14E8,) * 4, "rec60b": (0x14E8,) * 4}


@dataclass(frozen=True)
class Trial:
    label: str
    sample: str
    words: tuple[int, int, int, int]
    quality: int = 1
    rate: int = 1
    pins: Pins = Pins()
    tail: int = TAIL_MARKER
    replace_outputs: bool = False
    registered: bool = True
    timing_code: int = 0
    rate_byte: int = 0

    def request(self):
        return selection.Request(self.sample != "preview60", self.quality, self.rate,
                                 self.pins.field_bits & 1, bool(self.pins.pending & 1),
                                 2 if self.timing_code == 3 else self.rate_byte)


def cases() -> dict[str, Trial]:
    out = {}

    def add(trial):
        key = f"{trial.sample}/{trial.label}"
        if key in out:
            raise ValueError(f"Duplicate trial {key}")
        out[key] = trial

    for name in CAPTURES:
        saved = BASELINES[name]
        fast = (FAST, saved[1], FAST, saved[3])
        for (label, words), quality, rate, field in product((("saved", saved), ("both", fast)), (0, 1), (0, 1), (0, 1)):
            add(Trial(f"{label}/q{quality}-r{rate}-f{field}", name, words, quality, rate, Pins(field_bits=field)))
        for i, offset in enumerate(selection.RECORDS):
            words = list(saved)
            words[i] = FAST
            add(Trial(f"only-{offset:x}", name, tuple(words)))
        for pending, field in product((0, 0x400), (0, 1)):
            add(Trial(f"miss-{pending:x}-f{field}", name, fast, pins=Pins(pending=pending, field_bits=field)))
        add(Trial("stale-a5", name, saved, registered=False))
        add(Trial("stale-5a", name, saved, registered=False, tail=0x5A5A))
        add(Trial("registered-5a", name, saved, tail=0x5A5A))
        add(Trial("old-outputs", name, saved, replace_outputs=True))
        add(Trial("register-inputs", name, saved,
                  pins=Pins(line=0x6E, status=0, adc=0x81, gpio_direction=0x10,
                            gpio_level=0x22, seed=0xA511AEF0, timer=0x123456, delta=-317)))
    for code in (0xFE8, 0x10E8, 0x10E9, 0x10EA, 0x10EB, 0x11E8, 0x11E9, 0x11EA, 0x11EB,
                 0x1453, 0x15E7, 0x15E8):
        add(Trial(f"threshold-{code:x}", "preview60", (code, code, code, 0x14E8)))
    for mode, byte in ((0, 1), (0, 2), (3, 0), (3, 1)):
        for code in (0x12C8, 0x12C9, 0x12CA, 0x12CB, 0x1596, 0x15A5):
            add(Trial(f"column-{mode}-{byte}/{code:x}", "preview60", (code, code, code, 0x14E8),
                      timing_code=mode, rate_byte=byte))
    return out


def digest(obj) -> str:
    return sha256(json.dumps(obj, separators=(",", ":"), sort_keys=True).encode()).hexdigest()


def protected_image(g: Machine, inputs: Inputs):
    """The actual service slots are outside the executable range. No GOT bytes may change."""
    end = (GOT | 4095) + 1
    check(g.kernel.read(GOT, end - GOT), inputs.image[GOT - ORIL_BASE:end - ORIL_BASE], "shared GOT page")


def overlay(g: Machine, trial: Trial):
    current = tuple(g.word(SOURCE + off, 2) for off in selection.RECORDS)
    check(current, BASELINES[trial.sample], "recorded EC input halfwords")
    check((g.word(0x6433F504), g.word(0x644935B3, 1)), (0, 0), "initial timing inputs")
    if trial.timing_code:
        g.vm.mem_write(0x6433F504, pack("<I", trial.timing_code))
    if trial.rate_byte:
        g.vm.mem_write(0x644935B3, bytes([trial.rate_byte]))
    for off, old, word in zip(selection.RECORDS, current, trial.words, strict=True):
        if word != old:
            g.vm.mem_write(SOURCE + off, pack("<H", word))
    if trial.replace_outputs:
        for off, value in ((4, 6), (0x14, 8), (0x18, 7)):
            g.vm.mem_write(AUX + off, pack("<I", value))


def run_case(inputs: Inputs, table: Thresholds, trial: Trial, observed: bool) -> dict:
    g = Machine(inputs, trial.sample, trial.pins, observed=observed, packaged=True, tail=trial.tail)
    try:
        request = trial.request()
        events.register(g)
        if trial.registered:
            events.register_adc(g)
        overlay(g, trial)
        schedule = events.arm(g, trial.sample, trial.pins, request.column)
        check(g.word(TIMING + 0x18), request.column, "timing selector")
        if observed:
            check((0x638F53F4, TIMING + 0x18, 4, request.column) in g.accesses, True,
                  "original timing selector store")
        events.dispatch(g, schedule, trial.sample, trial.pins.pending)
        slot = tuple(g.kernel.words(TIMER, 7))
        if request.delivered:
            events.post(g, trial.pins, trial.tail, trial.registered)
            aux = selection.auxiliary(table, request.recording, trial.words, request.column)
            selection.check_producer(g, request, trial.words, aux)
        else:
            # There is no EC packet. Do not call a receiver with an empty buffer.
            aux = selection.auxiliary(table, request.recording, BASELINES[trial.sample])
            check(tuple(g.word(AUX + d) for d in selection.AUX_FIELDS), aux, "retained fields")
            check(g.word(events.FLAG26), schedule.original_flags & ~0x6000, "missing event")
        result = selection.consume(g, request, aux)
        protected_image(g, inputs)
        state = sha256()
        for number in WRITABLE:
            state.update(g.kernel.read(number << 12, 4096))
        return dict(result, source=trial.words, column=request.column, aux=aux, alarm=slot[1], destination=hex(slot[4]),
                    worker=request.delivered, frame=g.frame, flags=g.word(events.FLAG26),
                    windows=len(g.windows), instructions=sum(n for _, n in g.windows),
                    frame_registers_sha256=digest(g.ports.all_events()), data_sha256=state.hexdigest(),
                    reply=(0xFFFF if trial.registered else trial.tail) if request.delivered else None)
    finally:
        g.close()


def boundaries(inputs: Inputs, name: str, observed: bool):
    result = {}
    for label, fault in (
        ("no_frame_ports", (0x63D66A38, 0xF3402098, 4)),
        ("captured_main_waiter", (0x606A4B3C, 0x60B67F20, 4)),
        ("captured_ec_waiter", (0x606A4B3C, 0x68401F20, 4)),
    ):
        no_ports = label == "no_frame_ports"
        g = Machine(inputs, name, Pins(), observed=observed, packaged=no_ports,
                    tail=TAIL_MARKER, peripherals=not no_ports)
        try:
            if label == "captured_ec_waiter":
                # Restore just the MAIN startup object. Leave EC's recorded waiter intact.
                base = 0x645050B0
                offset = base - ORIL_BASE
                g.vm.mem_write(base, inputs.image[offset:offset + 72])
                check(g.word(0x64505AB0), 0x68401F0C, "saved EC task link")
            elif label == "captured_main_waiter":
                check(g.word(0x645050D8), 0x60B67F0C, "saved MAIN task link")
            events.register(g)
            g.run(0x63925D46, end=0x63925D94, limit=64)
            check(g.kernel.hits[0x63D3CF3C], 1, "inline route check")
            check(g.kernel.hits[0x63DBA2CC] + g.kernel.hits[0x63DBA350], 0, "inline EC skipped")
            if label == "captured_ec_waiter":
                before = g.kernel.read(0x64505A88, 72)
                events.arm(g, name, Pins(), captured_ec=True)
                check(g.kernel.read(0x64505A88, 72), before, "captured EC record before send")
                result[label] = g.run(0x637635BC, limit=4000, expected_fault=fault)
            else:
                result[label] = g.run(0x63924A38, g.tick, limit=30000, expected_fault=fault)
            protected_image(g, inputs)
        finally:
            g.close()
    return result


def compare(rows: dict):
    """Demand cross-trial controls in addition to the per-window predictions."""
    for name in CAPTURES:
        baseline = rows[f"{name}/saved/q1-r1-f0"]
        for label in ("old-outputs", "registered-5a", "stale-a5", "stale-5a", "register-inputs"):
            control = rows[f"{name}/{label}"]
            for field in ("key", "height", "hint", "counts", "aux", "delay", "alarm", "destination"):
                check(control[field], baseline[field], f"{name}/{label} {field}")
        check(rows[f"{name}/stale-a5"]["data_sha256"] != rows[f"{name}/stale-5a"]["data_sha256"], True,
              "canary affected other RAM")
        check(rows[f"{name}/registered-5a"]["data_sha256"], baseline["data_sha256"], "reply replaced canary")
        for quality, field in product((0, 1), repeat=2):
            for source in ("saved", "both"):
                pair = [rows[f"{name}/{source}/q{quality}-r{rate}-f{field}"]["counts"][-1]
                        for rate in (0, 1)]
                if source == "saved":
                    expected = [4, 4] if name == "preview60" else [2, 2]
                elif field:
                    expected = [2, 2]
                else:
                    expected = [2, 1] if name == "preview60" else [1, 1]
                check(pair, expected, f"{name}/{source} AUTO/MAX")
    for code, expected in ((0x10E8, 34), (0x10EB, 32), (0x11E8, 18), (0x11EB, 16)):
        check(rows[f"preview60/threshold-{code:x}"]["counts"][-1], expected, "threshold effect")
    for mode, byte in ((0, 2), (3, 0), (3, 1)):
        results = [rows[f"preview60/column-{mode}-{byte}/{code:x}"] for code in range(0x12C8, 0x12CC)]
        check([r["aux"][0] for r in results], [8, 8, 8, 7], "third column transition")
        check([r["counts"][-1] for r in results], [8] * 4, "rounding masks the third column transition")


def verify(dev: Path, run60: Path, *, reverse=False):
    inputs = ensure_ready(dev, run60)
    table = Thresholds.from_image(inputs.image)
    matrix = cases()
    rows, faults = {}, {}
    for observed in (True, False):
        for name in CAPTURES:
            receipt = boundaries(inputs, name, observed)
            if not observed:
                check(receipt, faults[name], "boundary repeat")
            faults[name] = receipt
            gc.collect()
        for label in sorted(matrix, reverse=reverse):
            try:
                result = run_case(inputs, table, matrix[label], observed)
                if not observed:
                    check(result.keys(), rows[label].keys(), "repeat fields")
                    for field, value in result.items():
                        check(value, rows[label][field], f"{field} without extra observers")
                rows[label] = result
            except (stock.ReplayBoundary, ValueError) as error:
                raise ValueError(f"{label} observed={observed}: {error}") from error
            gc.collect()
    compare(rows)
    check(ensure_ready(dev, run60) == inputs, True, "post-run inputs")
    return dict(image_sha256=sha256(inputs.image).hexdigest(), captures=CAPTURES, trials=len(rows),
                boundaries=faults, windows_per_profile=sum(r["windows"] for r in rows.values()),
                rows_sha256=digest(rows), rows=rows)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dev", type=Path, help="ILCE-6400 updater's extracted 0700_part_image/dev directory")
    parser.add_argument("run60", type=Path, help="E8146 run60, a v4 next-frame capture, or a startup capture")
    parser.add_argument("--reverse", action="store_true", help="reverse trial order")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--next-frame", action="store_true", help="compare six subsequent frames in a v4 QMP run")
    group.add_argument("--startup", action="store_true", help="compare both pauses in each of 26 A6ECU001 frames")
    parser.add_argument("--capture-sha256", help="independently verified capture.json digest for a new QMP run")
    args = parser.parse_args(argv)
    if args.capture_sha256 is not None and not (args.next_frame or args.startup):
        parser.error("--capture-sha256 requires --next-frame or --startup")
    try:
        if args.startup:
            from tools.research import _avcam_ec_startup
            receipt = _avcam_ec_startup.verify(args.dev, args.run60, explicit_pin=args.capture_sha256,
                                               reverse=args.reverse)
        elif args.next_frame:
            from tools.research import _avcam_ec_next_frame
            receipt = _avcam_ec_next_frame.verify(args.dev, args.run60, explicit_pin=args.capture_sha256,
                                                   reverse=args.reverse)
        else:
            receipt = verify(args.dev, args.run60, reverse=args.reverse)
    except (OSError, ValueError, stock.ReplayBoundary) as error:
        parser.error(str(error))
    print(json.dumps(receipt, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
