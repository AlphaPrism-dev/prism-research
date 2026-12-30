"""Time B5 strip submissions on camera and frame deliveries on Windows."""
import argparse
from contextlib import closing
from statistics import median
from time import perf_counter
from zlib import crc32

import numpy as np

from preview_rawusb import _usb_frames, parse_crop


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--overlap", action="store_true")
    parser.add_argument("--rows", type=int, choices=(7, 12, 14, 15, 24, 120, 240, 2160), default=15)
    parser.add_argument("--crop", default="3840x2160", help="Active Bayer WxH crop centered in 3840x2160")
    parser.add_argument("--cadence", action="store_true", help="full DMA with one diagnostic strip per frame")
    parser.add_argument("--b4", action="store_true")
    parser.add_argument("--zpdctl", action="store_true", help="replay stock ZPDCTL aux-trigger start tail per frame")
    parser.add_argument("--v1430", action="store_true", help="undo native V doubling in SGC0/SGC1 timing (VDNum experiment)")
    parser.add_argument("--h525", action="store_true", help="halve H in SGC0/SGC1 timing and IIF0 +0x360 (receiver tick 20.85 ms)")
    parser.add_argument("--dfe-toggle", action="store_true", help="clear DFE upstream requests at EOF in cadence mode (edge vs level probe)")
    parser.add_argument("--syncseq-stock", action="store_true", help="use stock SyncSeq ext-trig timer 0x2dd266 instead of runner value")
    parser.add_argument("--irq-ack", action="store_true", help="acknowledge ISP0/IIF0 IRQ status banks at EOF (cadence)")
    parser.add_argument("--iif0-toggle", action="store_true", help="clear IIF0 SGC2/SGC3 requests at EOF (isolated toggle probe)")
    parser.add_argument("--dec2404", action="store_true", help="set decoder +2404=1 after setup (vtable slot 8 mode!=2,5)")
    parser.add_argument("--iif0-start6", action="store_true", help="replay IIF0 object start writes with value 6 (mode90=0)")
    parser.add_argument("--iif0-start38", action="store_true", help="replay IIF0 object start writes with value 0x38 and +200=1 (mode90=1)")
    parser.add_argument("--pipe-iif0", action="store_true", help="drop IIF0 b5_window overrides, use stock pipe values")
    parser.add_argument("--pipe-isp0", action="store_true", help="drop ISP0 b5_window overrides, use stock pipe values")
    parser.add_argument("--rxcontrol", action="store_true", help="insert receiver-only cycles before downstream requests")
    parser.add_argument("--mifscan", action="store_true", help="compare passive MIF register samples across receiver cycles")
    parser.add_argument("--tickscan", action="store_true", help="pack per-tick decoder +2420 samples (prev/cur) into cadence header")
    parser.add_argument("--iif0-reg", choices=("338", "358", "33c", "34c", "35c"),
                        help="restore one IIF0 field to its stock pipe value")
    IIF0_REGS = {"338": (0xf3120338, 1), "358": (0xf3120358, 1), "33c": (0xf312033c, 0x008f0008),
                 "34c": (0xf312034c, 0x90), "35c": (0xf312035c, 0x05670368)}
    parser.add_argument("--bounded", action="store_true", help="Stop at 101 frames and reboot the camera after capture")
    args = parser.parse_args()
    if (args.b4 or args.bounded) and not args.overlap:
        parser.error("Use --overlap with --bounded or --b4")
    if args.rxcontrol and (not args.cadence or args.b4 or args.tickscan or args.mifscan):
        parser.error("--rxcontrol requires B5 --cadence alone")
    if args.mifscan and args.tickscan:
        parser.error("Choose one diagnostic scan")
    if (args.tickscan or args.mifscan) and (not args.cadence or args.v1430 or args.h525):
        parser.error("Timing scans need --cadence with native timing")
    if args.cadence:
        if args.rows != 15:
            parser.error("Cadence probe requires 15 rows")
        timing = []
        with closing(_usb_frames(False, True, timing, overlap=True, cadence=True, b4=args.b4, zpdctl=args.zpdctl, v1430=args.v1430, h525=args.h525, dfe_toggle=args.dfe_toggle, syncseq_stock=args.syncseq_stock, irq_ack=args.irq_ack, iif0_toggle=args.iif0_toggle, dec2404=args.dec2404, iif0_start6=args.iif0_start6, iif0_start38=args.iif0_start38, pipe_iif0=args.pipe_iif0, pipe_isp0=args.pipe_isp0, tickscan=args.tickscan, mifscan=args.mifscan, rxcontrol=args.rxcontrol, iif0_reg=IIF0_REGS.get(args.iif0_reg) if args.iif0_reg else None)) as stream:
            for i, strip in enumerate(stream):
                if not i:
                    print("First strip received", flush=True)
                    continue
                if i % 10 == 1:
                    hashes = set()
                    intervals = []
                    single = 0
                hashes.add(crc32(strip))
                state = timing[-1][2]
                intervals.append((timing[-1][0]-timing[-2][0])/1e6)
                flags, prev = timing[-1][3], timing[-2][3]
                sync = ((flags >> 8) - (prev >> 8)) & 255
                single += int(sync == 1)
                receiver = ((flags >> 1) - (prev >> 1)) & 127
                if args.rxcontrol:
                    info = f"receiver-only={state>>16} DMA interval={(state&65535)*0.008:.3f} ms"
                elif args.mifscan:
                    offsets = (0x2134,0x3134,0x2164,0x3164,0x2004,0x3004,0x2410,0x2420)
                    idx=(i-1)%16
                    info = f"offset={offsets[idx//2]:04x} tick={1+idx%2} value={state:08x}"
                elif args.tickscan:
                    def sample(v):
                        if not v & 0x4000:
                            return "missing"
                        return f"{'active' if v & 0x8000 else 'idle'}@{v&0x3fff:04x}"
                    info = f"phase={i%8} first={sample(state)} second={sample(state>>16)}"
                else:
                    info = f"rearm={state>>16} us, DMA interval={(state&65535)*0.008:.3f} ms"
                print(f"{i}: sync +{sync}, receiver +{receiver}, {info}, strip interval {intervals[-1]:.3f} ms", flush=True)
                if i % 10 == 0:
                    rate = 10e9/(timing[i][0]-timing[i-10][0])
                    print(f"Diagnostic only, {rate:.3f} DMA frames/s, "
                          f"{single}/10 consecutive periods, "
                          f"median interval {median(intervals):.3f} ms, "
                          f"{len(hashes)}/10 distinct strips", flush=True)
                if i == 100:
                    break
        return
    try:
        frame_w, frame_h = parse_crop(args.crop)
    except ValueError as exc:
        parser.error(str(exc))
    timing, arrivals, hashes = [], [], set()
    previous = None
    stale = invalid = 0
    with closing(_usb_frames(False, True, timing, overlap=args.overlap, strip_rows=args.rows, frame_w=frame_w, frame_h=frame_h, b4=args.b4, bounded=args.bounded, zpdctl=args.zpdctl, v1430=args.v1430, h525=args.h525, dfe_toggle=args.dfe_toggle, syncseq_stock=args.syncseq_stock, irq_ack=args.irq_ack, iif0_toggle=args.iif0_toggle, dec2404=args.dec2404, iif0_start6=args.iif0_start6, iif0_start38=args.iif0_start38, pipe_iif0=args.pipe_iif0, pipe_isp0=args.pipe_isp0, tickscan=args.tickscan, mifscan=args.mifscan, rxcontrol=args.rxcontrol, iif0_reg=IIF0_REGS.get(args.iif0_reg) if args.iif0_reg else None)) as stream:
        for i, frame in enumerate(stream):
            arrivals.append(perf_counter())
            if i in (0,50,100):
                raw = np.frombuffer(frame, "<u2").reshape(frame_h, frame_w)
                missing = ((raw[1::2,1::2]==0).mean(axis=1)>.5).sum()
                print(f"Frame {i} missing blue rows {missing}, max {raw.max()}",flush=True)
                if raw.max() == 65535:
                    ys, xs = np.where(raw == 65535)
                    print(f"  65535 count={len(ys)} y=[{ys.min()}..{ys.max()}] x=[{xs.min()}..{xs.max()}]", flush=True)
            hashes.add(crc32(frame))
            sample = np.frombuffer(frame, "<u2")[:(frame_h // args.rows) * args.rows * frame_w].reshape(-1, args.rows * frame_w)[:, ::127].copy()
            invalid += int(np.any(sample == 65535, axis=1).sum())
            if previous is not None:
                stale += int(np.all(sample == previous, axis=1).sum())
            previous = sample
            if i in (2, 5, 10) or (i and i % 20 == 0):
                spans = [(end-start)/1e6 for start, end, _ in timing[1:]]
                gaps = [(b[0]-a[1])/1e6 for a, b in zip(timing, timing[1:])]
                wait = median(x >> 16 for _, _, x in timing[1:]) / 500
                busy = median(x & 65535 for _, _, x in timing[1:]) / 500
                print(f"trigger to busy {wait:.2f} ms, DMA busy {busy:.2f} ms, {i+1} frames, {len(hashes)} unique CRCs, "
                      f"{i/(arrivals[-1]-arrivals[0]):.3f} fps, "
                      f"median first-to-last strip submission {median(spans):.2f} ms, "
                      f"last-to-next {median(gaps):.2f} ms, repeated strips {stale}, sentinel strips {invalid}", flush=True)
            if i == 100:
                periods = [(b[0]-a[0])/1e6 for a,b in zip(timing,timing[1:])]
                print("Camera intervals, ms (median, p95, max)", np.percentile(periods,[50,95,100]))
                for j,dt in enumerate(periods):
                    if dt>95:
                        print(f"long gap after {j}: {dt:.2f} ms, submission span {spans[j-1] if j else 0:.2f}, next wait {(timing[j+1][2]>>16)/500:.2f} ms")
                break


if __name__ == "__main__":
    main()
