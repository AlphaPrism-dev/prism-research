"""Extract the measured 6080 x 2162 B5 AIF3 envelope without resampling."""
import argparse
from pathlib import Path

import cv2
import numpy as np

SHAPE = (2162, 6080)


def extract(words):
    if words.shape != SHAPE or words.dtype != np.dtype("<u2"):
        raise ValueError("Expected 6080 x 2162 little-endian Bayer transport")
    # The left side arrives at the end of the preceding transport line.
    # Start at an odd transport row to retain RGGB phase.
    return np.concatenate((words[1:2161, -1920:], words[2:2162, :1920]), axis=1)


def display_copy(raw):
    work = raw.copy()
    blue = work[1::2, 1::2]
    missing = (blue == 0).mean(axis=1) > .5
    good = np.flatnonzero(~missing)
    if not len(good):
        raise ValueError("No usable blue rows")
    for j in np.flatnonzero(missing):
        i = good.searchsorted(j)
        lo, hi = good[max(i-1,0)], good[min(i,len(good)-1)]
        mask = blue[j] == 0
        if lo == hi:
            blue[j,mask] = blue[lo,mask]
        else:
            blue[j,mask] = np.rint(((hi-j)*blue[lo,mask].astype(float) +
                                   (j-lo)*blue[hi,mask].astype(float))/(hi-lo))
    return work, missing


def preview(raw):
    rgb = cv2.demosaicing(raw, cv2.COLOR_BayerRGGB2BGR).astype(np.float32)
    rgb -= 512
    rgb *= np.array([2.13, 1., 2.66], np.float32)
    return (255 * np.clip(rgb / 1200, 0, 1)**.45).astype(np.uint8)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    args = parser.parse_args()
    words = np.fromfile(args.path, "<u2").reshape(SHAPE)
    frame = extract(words)
    out = args.path.parent
    frame.tofile(out / "uhd_rggb.raw")
    view, missing = display_copy(frame)
    print("Blue rows affected:", missing.sum(), "samples interpolated:", (view!=frame).sum())
    for name, data in [("uncorrected",frame),("preview",view)]:
        if not cv2.imwrite(str(out / (name+".png")),preview(data)):
            raise IOError(name)
