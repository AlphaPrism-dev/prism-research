"""Read the bounded av-cam timing buffer from a completed burst."""
import argparse
from pathlib import Path
from statistics import median
from struct import Struct

from build_rtos_recorder_timing import TRACE_SIZE


RECORD = Struct('<4I')


def decode(blob):
    if len(blob) != TRACE_SIZE:
        raise ValueError('Expected the full RTOS trace buffer')
    count = int.from_bytes(blob[:4], 'little')
    if count > 1024:
        raise ValueError('Invalid RTOS trace count')
    records = list(RECORD.iter_unpack(blob[4:4+RECORD.size*count]))
    if any(event < 1 or event > 6 for _, _, _, event in records):
        raise ValueError('Uncommitted or unknown RTOS event in the buffer')
    return records, count == 1024


def ms(start, end):
    return ((end - start) & 0xffffffff) / 2000


def summarize(records):
    pending = {}
    intervals = {1: [], 5: []}
    published = []
    failures = 0
    for ticks, arg0, arg1, event in records:
        if event in (1, 5):
            key = event, arg0
            if key in pending:
                raise ValueError('Repeated interval entry with the same stack key')
            pending[key] = ticks
        elif event in (2, 6):
            start = pending.pop((event - 1, arg0), None)
            if start is not None:
                intervals[event - 1].append((ms(start, ticks), arg1))
        elif event == 3:
            published.append((ticks, arg0, arg1))
        else:
            failures += 1
    return intervals, published, failures, len(pending)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('buffer', type=Path)
    args = parser.parse_args()
    records, full = decode(args.buffer.read_bytes())
    intervals, published, failures, incomplete = summarize(records)
    print(f'{len(records)} records, {len(published)} successful StillInfo sends, '
          f'{failures} failed sends, {incomplete} incomplete intervals'
          + (' (trace buffer full)' if full else ''))
    for event, label in ((5, 'Interval gate'), (1, 'Blocking semaphore call')):
        durations = [duration for duration, result in intervals[event] if result == 0]
        failures = len(intervals[event]) - len(durations)
        if durations:
            print(f'{label}: {len(durations)} successful calls, median {median(durations):.3f} ms, '
                  f'max {max(durations):.3f} ms, {failures} errors')
        else:
            print(f'{label}: no successful calls, {failures} errors')
    for i, (ticks, word4, word12) in enumerate(published):
        cadence = f'{ms(published[i-1][0], ticks):.3f} ms' if i else 'first send'
        print(f'StillInfo ticks={ticks:08x} packet[4]={word4:08x} packet[12]={word12:08x}  {cadence}')


if __name__ == '__main__':
    main()
