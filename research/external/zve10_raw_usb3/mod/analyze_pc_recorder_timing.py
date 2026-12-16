"""Summarize successful Linux recorder phases from a PC RAW Recorder Timing log."""
import argparse
from pathlib import Path
from statistics import median


FIELDS = (
    'pc_dispatch_ms', 'pc_prewrite_ms', 'remote_enter_ms', 'pc_shot_id',
    'pc_usb_complete_ms', 'remote_usb_ms', 'remote_usb_result',
    'pc_dmm_released_ms', 'pc_transfer_cmp_ms', 'pc_prewrite_leave_ms',
)


def read_window(lines):
    completed = []
    start = None
    active = False
    for line in lines:
        fields = line.split()
        if len(fields) != 2:
            continue
        key, hex_value = fields
        if key not in FIELDS and key not in ('pc_recorder_timing', 'remote_enabled'):
            continue
        value = int(hex_value, 16)
        if key == 'pc_recorder_timing':
            active, start = value == 1, None
            completed.clear()
        elif key == 'remote_enabled' and value == 0:
            active, start = False, None
        elif active and key == FIELDS[0]:
            if completed and start is completed[-1][0]:
                completed[-1] = (start, value)
            start = {key: value}
        elif active and start and key in FIELDS:
            # Reject interleaved, failed, and incomplete calls instead of pairing
            # one shot's USB completion with a different call's dispatch.
            if len(start) < len(FIELDS) and key == FIELDS[len(start)]:
                start[key] = value
                if key == FIELDS[-1] and start['remote_usb_result'] == 0:
                    completed.append((start, None))
            else:
                start = None
    return completed


def elapsed(start, end):
    return (end - start) & 0xffffffff


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('log', type=Path)
    args = parser.parse_args()
    with args.log.open(encoding='utf-8', errors='replace') as log:
        rows = read_window(log)
    if not rows:
        parser.exit(1, 'No complete successful shots from PC RAW Recorder Timing.\n')
    print(f'{len(rows)} successful shots, IDs ' + ', '.join(str(row['pc_shot_id']) for row, _ in rows))
    print('Stage                                       Median     Min     Max   Samples')
    stages = (
        ('Dispatch to PreWriteStill', 'pc_dispatch_ms', 'pc_prewrite_ms'),
        ('PreWriteStill to RAW converter', 'pc_prewrite_ms', 'remote_enter_ms'),
        ('USB submit and wait', None, 'remote_usb_ms'),
        ('USB completion to DMM release', 'pc_usb_complete_ms', 'pc_dmm_released_ms'),
        ('DMM release to RequestFileTransferCmp', 'pc_dmm_released_ms', 'pc_transfer_cmp_ms'),
        ('RequestFileTransferCmp to PreWriteStill exit', 'pc_transfer_cmp_ms', 'pc_prewrite_leave_ms'),
        ('PreWriteStill exit to next dispatch', 'pc_prewrite_leave_ms', None),
    )
    for label, start, end in stages:
        values = [row[end] if start is None else elapsed(row[start], row[end] if end else next_ms)
                  for row, next_ms in rows if end or next_ms is not None]
        if values:
            print(f'{label:43} {median(values):6.1f} {min(values):7} {max(values):7} {len(values):9}')


if __name__ == '__main__':
    main()
