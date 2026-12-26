"""Build and test IMX284 Bayer RAW readout over USB Senser."""
import argparse
from array import array
from io import BytesIO
import json
from pathlib import Path
import re
import subprocess
import sys
import time

from elftools.elf.elffile import ELFFile

REPO = Path(__file__).resolve().parents[3]
sys.path[:0] = [
    str(REPO),
    str(REPO / "research/common"),
    str(REPO / "research/device/zve10_hardware_map"),
]

import senser_fix  # noqa: F401
from capture_display_state import TerminalSession, TerminalTimeout
from pmca.commands.usb import senserShellCommand
from pmca.platform.backend.senser import SenserPlatformBackend
from zve10_dumpall import _preflight

GCC = Path("C:/msys64/ucrt64/bin/arm-none-eabi-gcc.exe")
RUNNER_SRC = Path(__file__).resolve().parent / "senser_bayer_runner.c"
RUNNER_BIN = REPO / ".local/out/senser_bayer_runner/bayer_test"

BAYER_WIDTH = 1996
BAYER_HEIGHT = 570
BAYER_STRIDE_PIXELS = 2016
STANDALONE = ("sa-tpg", "sa-live")
ZVOS_TESTS = ("zvos-sim", "zvos-i40")
MODE1_CAPTURE_MODES = ("full", "full-rdcw0", "full-rdcw0-packed", "full-sgc3",
                       "full-frame-sync", "full-phase-delay")
IFMT_PROBE_MODES = {
    "ifmt-compare": "full-ifmt-probe",
    "ifmt-probe": "full-ifmt-probe",
    "ifmt-frame": "full-ifmt-frame",
    "ifmt-iif": "full-ifmt-iif",
}
MODE5_GEOMETRY = (BAYER_WIDTH, BAYER_HEIGHT, BAYER_STRIDE_PIXELS)
MODE37_GEOMETRY = (6048, 4024, 6048)
MODE37_FALLBACK = "MODE5 PIX nonzero=0 -> trying MODE37 ISP0_AIF3"


def build_runner(*, hs3=False, owned_dma=False, movie_link=False, strip_rows=15, frame_w=3840, frame_h=2160, cadence=False, b4=False, bounded=False, zpdctl=False, v1430=False, h525=False, dfe_toggle=False, syncseq_stock=False, irq_ack=False, iif0_toggle=False, dec2404=False, iif0_start6=False, iif0_start38=False, pipe_iif0=False, pipe_isp0=False, tickscan=False, mifscan=False, rxcontrol=False, iif0_reg=None, short_v=None, short_dfe=None, stock_dfe=False, stock_lut=False, slv_swap=False, isp_crop=False) -> bytes:
    """Build a Linux ARM runner, linking the native DMM client for Mode 1."""
    RUNNER_BIN.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        str(GCC),
        "-mcpu=cortex-a5",
        "-marm",
        "-O2",
        "-Wall",
        "-Wextra",
        "-nostdlib",
        "-ffreestanding",
        "-Wl,-e,_start",
        "-Wl,-Ttext=0x00010000",
        "-Wl,--build-id=none",
        str(RUNNER_SRC),
        "-o",
        str(RUNNER_BIN),
    ]
    if owned_dma:
        sysroot_lib = REPO / ".local/build_sysroot/lib"
        cmd[1:1] = ["-DSENSER_DMM", "-mfloat-abi=soft", "-fno-pie"]
        cmd.extend([
            str(REPO / "research/firmware/yuy2_transport_v2/arm_linux_start.S"),
            "-Wl,--dynamic-linker=/lib/ld-linux.so.3,--hash-style=sysv",
            f"-L{sysroot_lib}", f"-Wl,-rpath-link,{sysroot_lib}",
            "-l:libc.so.6", "-l:libdl.so.2",
        ])
    else:
        cmd.insert(1, "-static")
    if movie_link:
        import movie_uhd as uhd
        profile = RUNNER_BIN.parent / "b5_link.h"
        mode, drive = (0xb4, 0x93) if b4 else (0xb5, 0x94)
        uhd.recover(mode, drive, REPO / f".local/out/movie-uhd/{mode:#x}", profile)
        if b4:
            cmd[1:1] = ["-DB4_MOVIE"]
        if bounded:
            cmd[1:1] = ["-DB5_BOUNDED"]
        if hs3:
            cmd.insert(1, "-DB5_HS3")
            if hs3 == "stagger":
                cmd.insert(1, "-DB5_HS3_STAGGER")
            elif hs3 == "reissue":
                cmd.insert(1, "-DB5_HS3_REISSUE")
            elif hs3 == "postfall":
                cmd.insert(1, "-DB5_HS3_POSTFALL")
            elif hs3 == "resetsgc":
                cmd.insert(1, "-DB5_HS3_RESETSGC")
            elif hs3 == "resetiif":
                cmd.insert(1, "-DB5_HS3_RESETIIF")
            elif hs3 == "resetmwrap":
                cmd.insert(1, "-DB5_HS3_RESETMWRAP")
            elif hs3 == "probe":
                cmd.insert(1, "-DB5_HS3_PROBE")
        if short_v is not None:
            cmd[1:1] = [f"-DB5_SHORT_V={int(short_v)}U"]
        if short_dfe is not None:
            cmd[1:1] = [f"-DB5_SHORT_DFE={int(short_dfe)}U"]
        if cadence:
            cmd[1:1] = ["-DB5_CADENCE"]
        if zpdctl or stock_dfe:
            cmd[1:1] = ["-DB5_ZPDCTL_TRIG"]
        if stock_dfe:
            cmd[1:1] = ["-DB5_STOCK_AIF4", "-DB5_STOCK_ZPD", "-DB5_STOCK_LUT"]
        elif stock_lut:
            cmd[1:1] = ["-DB5_STOCK_LUT"]
        if slv_swap:
            cmd[1:1] = ["-DB5_SLV_SWAP"]
        if isp_crop:
            cmd[1:1] = ["-DB5_ISP_CROP"]
        if v1430:
            cmd[1:1] = ["-DB5_V1430"]
        if h525:
            cmd[1:1] = ["-DB5_H525"]
        if dfe_toggle:
            cmd[1:1] = ["-DB5_DFE_TOGGLE"]
        if syncseq_stock:
            cmd[1:1] = ["-DB5_SYNCSEQ_STOCK"]
        if irq_ack:
            cmd[1:1] = ["-DB5_IRQ_ACK"]
        if iif0_toggle:
            cmd[1:1] = ["-DB5_IIF0_TOGGLE"]
        if dec2404:
            cmd[1:1] = ["-DB5_DEC2404_1"]
        if iif0_start6:
            cmd[1:1] = ["-DB5_IIF0_START6"]
        if iif0_start38:
            cmd[1:1] = ["-DB5_IIF0_START38"]
        if pipe_iif0:
            cmd[1:1] = ["-DB5_PIPE_IIF0"]
        if pipe_isp0:
            cmd[1:1] = ["-DB5_PIPE_ISP0"]
        if rxcontrol:
            cmd[1:1] = ["-DB5_RXCONTROL"]
        if mifscan:
            cmd[1:1] = ["-DB5_MIFSCAN"]
        if tickscan or mifscan:
            cmd[1:1] = ["-DB5_TICKSCAN"]
        if iif0_reg:
            regs = iif0_reg if isinstance(iif0_reg, list) else [iif0_reg]
            for i, (addr, val) in enumerate(regs):
                cmd[1:1] = [f"-DB5_IIF0_REG{i}_ADDR={addr}U", f"-DB5_IIF0_REG{i}_VAL={val}U"]
        if strip_rows not in (7, 12, 14, 15, 24, 120, 240, 2160):
            raise ValueError("Unsupported B5 strip height")
        if (frame_w <= 0 or frame_h <= 0 or frame_w > 3840 or frame_h > 2160
                or frame_w % 2 or frame_h % 2 or ((3840 - frame_w) // 2) % 2 or ((2160 - frame_h) // 2) % 2):
            raise ValueError(f"Unsupported B5 crop {frame_w}x{frame_h}")
        cmd[1:1] = ["-DMOVIE_LINK", f"-DB5_ROWS={strip_rows}U", f"-DB5_W={frame_w}U", f"-DB5_H={frame_h}U", "-I", str(profile.parent)]
    subprocess.run(cmd, check=True)
    with RUNNER_BIN.open("rb") as stream:
        elf = ELFFile(stream)
        assert elf.header["e_type"] == "ET_EXEC", elf.header["e_type"]
        assert elf.header["e_machine"] == "EM_ARM", elf.header["e_machine"]
        segs = [seg["p_type"] for seg in elf.iter_segments()]
        assert ("PT_INTERP" in segs) == owned_dma, segs
    data = RUNNER_BIN.read_bytes()
    print(f"Built {RUNNER_BIN} ({len(data)} bytes)", flush=True)
    return data


def save_bayer_preview(raw_bytes: bytes, out_dir: Path, stem: str, *,
                       geometry=MODE5_GEOMETRY, green_only=False) -> Path:
    """Render one pixel per Bayer cell using the supplied row geometry."""
    width, height, stride = geometry
    if len(raw_bytes) != stride * height * 2:
        raise ValueError(f"Unexpected RAW length for {width}x{height}, stride {stride}")
    out_w, out_h = width // 2, height // 2
    words = array("H")
    words.frombytes(raw_bytes)
    if sys.byteorder != "little":
        words.byteswap()
    if green_only:
        max_val = max(
            (words[y * stride + x + 1] + words[(y + 1) * stride + x]) >> 1
            for y in range(0, height, 4)
            for x in range(0, width, 4)
        )
    else:
        max_val = max(words[y * stride + x] for y in range(0, height, 4) for x in range(0, width, 4))
    white = max(max_val, 1)
    rgb = bytearray(out_w * out_h * 3)
    idx = 0
    for dy in range(out_h):
        r0 = (dy * 2) * stride
        r1 = r0 + stride
        for dx in range(out_w):
            sx = dx * 2
            p_g = (words[r0 + sx + 1] + words[r1 + sx]) >> 1
            p_r = p_g if green_only else words[r0 + sx]
            p_b = p_g if green_only else words[r1 + sx + 1]
            rgb[idx] = min(255, p_r * 255 // white)
            rgb[idx + 1] = min(255, p_g * 255 // white)
            rgb[idx + 2] = min(255, p_b * 255 // white)
            idx += 3

    try:
        from PIL import Image  # type: ignore

        png_path = out_dir / f"{stem}.png"
        Image.frombytes("RGB", (out_w, out_h), bytes(rgb)).save(png_path)
        return png_path
    except ImportError:
        ppm_path = out_dir / f"{stem}.ppm"
        header = f"P6\n{out_w} {out_h}\n255\n".encode("ascii")
        ppm_path.write_bytes(header + bytes(rgb))
        return ppm_path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stop-preview", action="store_true", help="stop an existing native preview before standalone capture")
    parser.add_argument("--hs3", nargs="?", const="paired", choices=("paired", "stagger", "reissue", "postfall", "resetsgc", "resetiif", "resetmwrap", "probe"), help="Capture-only dual-slot phase test with b5-burst")
    parser.add_argument("--short-v", type=int, default=None, help="Shrink IIF0/Dec8/ISP0 vertical total to test blanking margin")
    parser.add_argument("--short-dfe", type=int, default=None, help="Shrink DFE vertical totals to test blanking margin")
    parser.add_argument("--stock-dfe", action="store_true", help="Apply omitted stock DFE AIF4, ZPD/aux-timer, and Ifmt/Img0 LUT setup writes")
    parser.add_argument("--slv-swap", action="store_true", help="Swap SLVS-EC port aux config 0xfc0f00c4/01c4 (B5_SLV_SWAP)")
    parser.add_argument("--stock-lut", action="store_true", help="Apply only stock Ifmt/Img0 LUT writes (B5_STOCK_LUT)")
    parser.add_argument("--isp-crop", action="store_true", help="Crop ISP0 output horizontally to 3840 px (B5_ISP_CROP)")
    parser.add_argument("--dec2404", action="store_true", help="Set 0xf3122404=1 in b5_single")
    parser.add_argument("--reg", action="append", default=[], metavar="ADDR=VAL",
                        help="Override/restore MMIO register in b5_single (repeatable, up to 5)")
    parser.add_argument("--out", type=Path, help="required except for live b5-preview")
    parser.add_argument("--iif0-preview", choices=("0", "1"), default="1",
                        help="native preview route observed by iif0-monitor")
    parser.add_argument("--iif0-latch", action="store_true",
                        help="also sample the IIF0 raster position latches")
    parser.add_argument("--mode", choices=("b5-preview", "b5-link", "b5-burst", "b5-frame", *ZVOS_TESTS, *STANDALONE, *MODE1_CAPTURE_MODES, *IFMT_PROBE_MODES,
                                           "rdcw0", "rdcw0-live", "rdcw0-live-packed", "iif0-monitor",
                                           "isp0-live", "stage0-aif3", "stage1-camhead", "stage1-pic",
                                           "stage1-stream", "stage1-bits", "stage1-clean", "stage1-iso",
                                           "stage1-eof", "stage1-camout", "stage1-remap", "stage1-r2-cont", "stage1-lines", "stage1-tpg", "stage1-tpg-cont", "stage1-diff", "stage1-w0-drain", "stage1-inspect", "stage1-probe", "mifbuf", "fopd-tap", "stage2-30fps", "still", "check", "lease", "lease-multi"), default="full")
    parser.add_argument("--tpg-vector", choices=("tags", "inverse", "edges", "no4", "no5", "no6", "no7", "alt",
                                                *(f"bit{i}" for i in range(7)),
                                                *(f"gain{i}" for i in "0123456789ABCDEF")),
                        help="stage1-tpg only: measure CamHead constant fields on one frame")
    parser.add_argument("--cam-first", action="store_true",
                        help="stage1-tpg-cont only: start CamHead before MIF")
    parser.add_argument("--clear-mif47c", action="store_true",
                        help="stage1-diff only: acknowledge MIF 047c once after F0")
    parser.add_argument("--wait-mif310", action="store_true",
                        help="delay the acknowledgement until MIF 0310 bit 16 falls")
    parser.add_argument("--tpg-profile", type=int, choices=range(10),
                        help="stage1-tpg only: capture a tagged CamHead mode as raw samples")
    parser.add_argument("--tpg-step", choices=("levels", "mask"),
                        help="change the tagged levels or phase mask halfway through one profile capture")
    parser.add_argument("--tpg-ordered", action="store_true",
                        help="use the firmware write order and original low fields on a zeroed bank")
    parser.add_argument("--tpg-levels", choices=("white", "offset", "native"),
                        help="direct profile writes with maximum, offset-tagged or firmware levels")
    parser.add_argument("--tpg-window", choices=("430", "438", "440", "448", "458", "x438"),
                        help="shift a profile 2 window up two rows or x438 left one group, preserving size")
    parser.add_argument("--tpg-geometry", action="store_true",
                        help="use an alternate preset for spatial field identification")
    parser.add_argument("--tpg-span", action="store_true",
                        help="second alternate geometry for profiles 1, 5, 7 or 9")
    parser.add_argument("--tpg-sweep", type=int, choices=range(7),
                        help="profile 1 gain ramp segment (6 adds leading zeros)")
    parser.add_argument("--tpg-quarter", action="store_true",
                        help="resolve 3418 offsets with a quarter-gain profile 1 ramp")
    parser.add_argument("--phase-delay", type=int, choices=(0, 1, 2), default=0,
                        help="extra preview edges before the quarter-gain phase probe")
    parser.add_argument("--tpg-high", action="store_true",
                        help="probe 3418 with a profile 1 ramp starting at 2016")
    live_cases = ("zero", "green", "rb", "spare", "dither", "unity", "3010", "3000", "3024")
    front_cases = ("offsets", "scales", "combined", "3020", "limits", "null",
                   "fractional", "caps", "pedestal", "negative")
    bypass_cases = ("chain", "bypass", "bit3", "bit8", "bit9", "bit10", "bit12", "chain-dither")
    shift_cases = ("x430", "x438", "x440", "x448", "x458")
    joint_cases = ("double", "double-caps", "floor", "y458", "y438")
    iif_cases = ("iif-x", "iif-y", "iif-46c", "iif-484", "iif-edge-plus", "iif-edge-minus",
                 "iif-off", "iif-bh", "iif-tail", "iif-mid", "iif-wide",
                 "iif-tag", "iif-tagx", "iif-tagy", "iif-tagoff",
                 "iif-bars", "iif-barsx", "iif-barsy", "iif-barsmid",
                 "iif-black", "iif-white", "iif-short", "iif-barsoff",
                 "iif-half", "iif-rows", "iif-rowsy",
                 "iif-insert", "iif-small", "iif-check",
                 "iif-grid", "iif-grid4", "iif-grid2", "iif-grid8", "iif-grid16",
                 *(f"iif-{kind}{k}" for kind in ("pg", "cg") for k in range(6)))
    parser.add_argument("--live-gain", choices=live_cases + front_cases + bypass_cases + shift_cases + joint_cases + iif_cases,
                        help="use the stage1-tpg single-frame harness with the generator disabled")
    parser.add_argument("--tpg-probe", choices=("3010", "3400", "01c0", "3000", "3024", "3418"),
                        help="temporarily vary one CamHead processing word during a tagged capture")
    args = parser.parse_args()
    if args.mode == "b5-preview":
        import preview_rawusb
        return preview_rawusb.main(["--uhd"])
    if args.out is None:
        parser.error("--out is required except for --mode b5-preview")
    if args.iif0_latch and args.mode != "iif0-monitor":
        parser.error("--iif0-latch requires --mode iif0-monitor")
    if args.phase_delay and not args.tpg_quarter:
        parser.error("--phase-delay requires --tpg-quarter")
    if args.live_gain and (args.mode != "stage1-tpg" or args.tpg_profile is not None or
                           args.tpg_vector or args.tpg_probe or args.tpg_step or args.tpg_ordered):
        parser.error("--live-gain requires stage1-tpg without TPG settings")
    if args.tpg_quarter and (args.tpg_probe != "3418" or args.tpg_profile != 1):
        parser.error("--tpg-quarter requires --tpg-profile 1 --tpg-probe 3418")
    if args.tpg_high and (args.tpg_probe != "3418" or args.tpg_profile != 1 or args.tpg_quarter):
        parser.error("--tpg-high requires profile 1 with 3418 and no --tpg-quarter")
    if args.tpg_span and (args.tpg_profile not in (1, 5, 7, 9) or not args.tpg_geometry):
        parser.error("--tpg-span requires --tpg-geometry with profile 1, 5, 7 or 9")
    if args.tpg_sweep is not None and (args.tpg_profile != 1 or args.tpg_geometry or
            args.tpg_step or args.tpg_probe or args.tpg_ordered or args.tpg_levels or args.tpg_window):
        parser.error("--tpg-sweep requires profile 1 alone")
    if args.tpg_step and args.tpg_profile is None:
        parser.error("--tpg-step requires --tpg-profile")
    if args.tpg_ordered and (args.tpg_profile is None or args.tpg_step or args.tpg_probe):
        parser.error("--tpg-ordered requires an unmodified --tpg-profile")
    if args.tpg_levels and (args.tpg_profile is None or args.tpg_step or args.tpg_probe or args.tpg_ordered):
        parser.error("--tpg-levels requires an unmodified --tpg-profile")
    phase_window = (args.tpg_window in ("438", "x438") and
                    args.tpg_profile == 0 and args.tpg_probe == "3418")
    if args.tpg_window and not phase_window and (args.tpg_profile != 2 or args.tpg_step or
            args.tpg_probe or args.tpg_ordered or args.tpg_levels):
        parser.error("use profile 2 alone or profile 0 with probe 3418 and window 438 or x438")
    if args.tpg_geometry and (args.tpg_profile not in (0, 1, 2, 3, 5, 6, 7, 9) or
                              args.tpg_step or args.tpg_probe or args.tpg_ordered or
                              args.tpg_levels or args.tpg_window):
        parser.error("--tpg-geometry requires profile 0, 1, 2, 3, 5, 6, 7 or 9 alone")
    if args.tpg_probe and (args.tpg_step or (args.tpg_profile != 0 and
            (args.tpg_profile != 1 or args.tpg_probe != "3418"))):
        parser.error("--tpg-probe requires profile 0 or profile 1 with 3418, without --tpg-step")
    if args.tpg_profile is not None and (args.mode != "stage1-tpg" or args.tpg_vector):
        parser.error("--tpg-profile requires stage1-tpg without --tpg-vector")
    if args.tpg_vector and args.mode != "stage1-tpg":
        parser.error("--tpg-vector requires --mode stage1-tpg")
    if args.cam_first and args.mode != "stage1-tpg-cont":
        parser.error("--cam-first requires --mode stage1-tpg-cont")
    if args.wait_mif310 and not args.clear_mif47c:
        parser.error("--wait-mif310 requires --clear-mif47c")
    if args.clear_mif47c and args.mode != "stage1-diff":
        parser.error("--clear-mif47c requires --mode stage1-diff")

    out = args.out
    out.mkdir(parents=True, exist_ok=False)
    owned_dma = args.mode in (*ZVOS_TESTS, *STANDALONE, *MODE1_CAPTURE_MODES, "lease", "lease-multi", "still", "iif0-monitor", "mifbuf",
                              "rdcw0-live", "rdcw0-live-packed", "isp0-live",
                              "stage0-aif3", "stage1-camhead", "stage1-pic", "stage1-stream",
                              "stage1-bits", "stage1-clean", "stage1-iso", "stage1-eof",
                              "stage1-camout", "stage1-remap", "stage1-r2-cont", "stage1-lines", "stage1-tpg", "stage1-tpg-cont", "stage1-diff", "stage1-w0-drain", "stage1-inspect", "stage1-probe", "fopd-tap", "stage2-30fps")
    movie = args.mode in ("b5-link", "b5-burst", "b5-frame")
    owned_dma |= movie
    if args.hs3 and args.mode != "b5-burst":
        parser.error("--hs3 requires b5-burst")
    if len(args.reg) > 5:
        parser.error("--reg supports at most 5 overrides")
    iif0_regs = []
    for item in args.reg:
        addr_s, val_s = item.split("=", 1)
        iif0_regs.append((hex(int(addr_s, 0)), hex(int(val_s, 0))))
    runner_bytes = build_runner(owned_dma=owned_dma, movie_link=movie, hs3=args.hs3, short_v=args.short_v,
                                short_dfe=args.short_dfe, stock_dfe=args.stock_dfe,
                                stock_lut=args.stock_lut,
                                slv_swap=args.slv_swap,
                                isp_crop=args.isp_crop,
                                dec2404=args.dec2404, iif0_reg=iif0_regs or None)

    log_lines: list[str] = []
    report: dict = {"runner_bytes": len(runner_bytes), "runs": {}, "previews": {}}
    if args.mode == "stage1-diff":
        report["clear_mif47c"] = args.clear_mif47c
        report["wait_mif310"] = args.wait_mif310

    def session_worker(device):
        SenserPlatformBackend(device).start()
        device.setTerminalEnable(False)
        device.setTerminalEnable(True)
        commands: set[str] = set()
        terminal = TerminalSession(device.dev, commands)

        def drain():
            while device.dev.readTerminal():
                pass

        def run(cmd: str, *, allow_failure: bool = False, timeout: int = 30) -> tuple[int, str]:
            if len(cmd + ";echo C999=$?") > 68:
                raise ValueError(f"Command exceeds 68-byte terminal limit: {cmd!r}")
            commands.add(cmd)
            try:
                rc, body = terminal.run(cmd, timeout=timeout)
            except TerminalTimeout as error:
                log_lines.append(f"$ {cmd}  # timed out\n{error.output}\n")
                print(f"$ {cmd} -> timed out\n{error.output}", flush=True)
                raise
            log_lines.append(f"$ {cmd}  # rc={rc}\n{body}\n")
            print(f"$ {cmd} -> rc={rc}\n{body}", flush=True)
            if rc != 0 and not allow_failure:
                raise RuntimeError(f"Command failed (rc={rc}): {cmd}")
            return rc, body

        def read_remote(remote_path: str) -> bytes:
            buf = BytesIO()
            device.readFile(remote_path, buf)
            drain()
            return buf.getvalue()

        def maybe_fetch_raw(remote_path, tag, capture_log, *, geometry=MODE5_GEOMETRY, green_only=False):
            marker = re.search(rf"(?m)^SAVED {re.escape(remote_path)} bytes=(\d+)\s*$", capture_log)
            if not marker:
                if re.search(r"(?m)^PIX nonzero=[1-9]\d*", capture_log):
                    raise RuntimeError(f"{tag} reported pixels without a complete {remote_path} dump")
                return
            width, height, stride = geometry
            expected_bytes = stride * height * 2
            if int(marker.group(1)) != expected_bytes:
                raise ValueError(f"{tag} dump reported {marker.group(1)} bytes, expected {expected_bytes}")
            raw = read_remote(remote_path)
            if len(raw) != expected_bytes:
                raise ValueError(f"{tag} readback was {len(raw)} bytes, expected {expected_bytes}")
            raw_out = out / Path(remote_path).name
            raw_out.write_bytes(raw)
            preview = save_bayer_preview(raw, out, f"preview_{tag}", geometry=geometry, green_only=green_only)
            report["previews"][tag] = {
                "raw": str(raw_out), "bytes": len(raw), "preview": str(preview),
                "width": width, "height": height, "stride_pixels": stride,
                "green_only": green_only,
            }
            print(f"Downloaded {raw_out} ({len(raw)} bytes) -> {preview}", flush=True)
            run(f"rm -f {remote_path}", allow_failure=True)

        preview_started = False
        try:
            rc_bb, _ = run("test -x /tmp/busybox", allow_failure=True)
            if rc_bb != 0:
                run("ln -s /log/yuy2_640_v27snap/busybox /tmp/busybox")
            run("cd /usr/bin")
            run('sc(){ /tmp/busybox timeout 28 ./scenario.elf "$@"; }')

            rc_bt, _ = run("test -f /tmp/bayer_test", allow_failure=True)
            existing = read_remote("/tmp/bayer_test") if rc_bt == 0 else None
            if existing != runner_bytes:
                run("rm -f /tmp/bayer_test", allow_failure=True)
                device.writeFile("/tmp/bayer_test", runner_bytes)
                drain()
                if read_remote("/tmp/bayer_test") != runner_bytes:
                    raise RuntimeError("/tmp/bayer_test upload readback mismatch")
            run("chmod 755 /tmp/bayer_test")
            _, cmdline_out = run("busybox cat /proc/cmdline", allow_failure=True)
            report["cmdline"] = cmdline_out.strip()

            if not owned_dma and args.mode not in IFMT_PROBE_MODES and args.mode != "fopd-tap":
                _, check_out = run("/tmp/bayer_test check")
                report["runs"]["check"] = check_out
            if owned_dma and args.mode not in ("mifbuf", "rdcw0-live", "rdcw0-live-packed", "isp0-live"):
                run("export LD_LIBRARY_PATH=/usr/lib:/lib")
                lease_mode = "lease-still" if args.mode in (*STANDALONE, "still", *ZVOS_TESTS) else "lease"
                if args.mode == "lease-multi":
                    lease_mode = "lease-multi"
                code, lease = run(f"/tmp/busybox timeout 12 /tmp/bayer_test {lease_mode}",
                                  allow_failure=True, timeout=18)
                report["runs"]["lease"] = lease
                if code:
                    raise RuntimeError(f"DMM lease check exited with status {code}")

            if args.mode in ("b5-link","b5-burst"):
                code, body = run(f"/tmp/bayer_test {args.mode}", timeout=40, allow_failure=True)
                report["runs"][args.mode] = body
                if code or "CLEANED_IDLE" not in body or "B5 LINK OK" not in body:
                    raise RuntimeError("B5 link test failed. See log.txt")
            elif args.mode in ZVOS_TESTS:
                code, body = run(f"/tmp/bayer_test {args.mode}", timeout=40, allow_failure=True)
                report["runs"][args.mode] = body
                report["sim_exit"] = code
                stats = {k: int(v) for k, v in re.findall(
                    r"\b(frames|done|arms|copy_ticks|span_ticks|total_ticks|copy_errors)=(\d+)", body)}
                report["sim_stats"] = stats
                if stats.get("span_ticks") and stats.get("frames", 0) > 1:
                    stats["fps"] = (stats["frames"] - 1) * 2_000_000 / stats["span_ticks"]
                report["sim_diff"] = re.findall(r"ZDIFF (\w+) (\w+) (\w+)", body)
                if (code or "CLEANED_IDLE" not in body or "ZSIM result=OK frames=32" not in body
                        or not 36 <= stats.get("done", 0) <= 40 or stats.get("copy_errors") != 0):
                    raise RuntimeError(f"ZVOS simulation failed, status {code}. See log.txt")
            elif args.mode in STANDALONE or movie:
                if args.stop_preview:
                    _, stopped = run("sc CAMERA_SCN_EE_START_STOP b:16 b:0", timeout=36)
                    if not re.search(r"(?m)^0x01\s*$", stopped):
                        raise RuntimeError("Stock preview stop was not acknowledged")
                    run("sleep 1")
                run("rm -f /tmp_bt/c.bin /tmp_bt/rdy /tmp_bt/p.log")
                run(f"/tmp/bayer_test {args.mode} >/tmp_bt/p.log 2>&1& p=$!")
                size = 2016 * 574 * 2
                total = (3840 if args.isp_crop else 6080)*2162*2 if movie else 4*size
                raw = bytearray()
                try:
                    while len(raw) < total:
                        for i in range(400):
                            if not run("test -f /tmp_bt/rdy", allow_failure=True)[0]:
                                break
                            if i % 10 == 9 and run('kill -0 "$p"', allow_failure=True)[0]:
                                raise RuntimeError("Standalone runner exited before transfer")
                            time.sleep(.05)
                        else:
                            raise TimeoutError("Standalone transfer timeout")
                        chunk = read_remote("/tmp_bt/c.bin")
                        if len(chunk) != min(524288, total-len(raw)):
                            raise ValueError("Standalone short chunk")
                        raw.extend(chunk)
                        if movie:
                            with (out / "b5.partial").open("ab") as stream:
                                stream.write(chunk)
                        run("rm -f /tmp_bt/rdy")
                finally:
                    code, _ = run('wait "$p"', timeout=35, allow_failure=True)
                    log_bytes = read_remote("/tmp_bt/p.log")
                    log = ("Unexpected binary response reading runner log" if b"\0" in log_bytes
                           else log_bytes.decode("utf-8", errors="replace"))
                    print(log, flush=True)
                    log_lines.append(log)
                    report["runs"][args.mode] = log
                    report["standalone_exit"] = code
                    run("rm -f /tmp_bt/c.bin /tmp_bt/rdy /tmp_bt/p.log", allow_failure=True)
                if code or "CLEANED_IDLE" not in log:
                    raise RuntimeError("Standalone cleanup failed")
                if movie:
                    (out / "b5.partial").rename(out / "b5.raw")
                    return
                for slot in range(4):
                    (out / f"frame{slot}.raw").write_bytes(raw[slot*size:(slot+1)*size])
            elif args.mode in (*MODE1_CAPTURE_MODES, "still"):
                code, full_out = run(f"/tmp/bayer_test {args.mode}", timeout=40, allow_failure=True)
                report["runs"]["full"] = full_out
                report["full_exit_code"] = code
                if args.mode == "still" or MODE37_FALLBACK in full_out:
                    report["full_capture_mode"] = "0x37"
                    dma = re.search(
                        r"(?m)^M37 DMA busy_seen=([01]) idle_after_busy=([01]) "
                        r"peak_offset=(\d+) errors=([0-9a-fA-F]{8})", full_out,
                    )
                    if dma:
                        busy, idle, peak, errors = dma.groups()
                        report["mode37_dma"] = {
                            "busy_seen": busy == "1", "idle_after_busy": idle == "1",
                            "peak_offset": int(peak), "error_register_or": int(errors, 16),
                        }
                    maybe_fetch_raw("/tmp/bayer_m37.raw", "mode37", full_out,
                                    geometry=MODE37_GEOMETRY, green_only=True)
                else:
                    report["full_capture_mode"] = "0x01"
                    ifmt = re.search(
                        r"(?m)^MODE1 IFMT receive_active_seen=([01]) link_active_seen=([01])",
                        full_out,
                    )
                    if ifmt:
                        report["mode1_ifmt"] = {
                            "receive_active_seen": ifmt[1] == "1",
                            "link_active_seen": ifmt[2] == "1",
                        }
                    dma = re.search(
                        r"(?m)^MODE1 DMA busy=([01]) completed=([01]) "
                        r"peak=(\d+) fifo_errors=([0-9a-fA-F]{8})", full_out,
                    )
                    if dma:
                        busy, completed, peak, errors = dma.groups()
                        report["mode1_dma"] = {
                            "busy_seen": busy == "1",
                            "idle_after_busy": completed == "1",
                            "peak_offset": int(peak),
                            "fifo_errors": int(errors, 16),
                        }
                    route = re.findall(r"(?m)^MODE1_ROUTE (\w+) (.+)$", full_out)
                    if route:
                        report["mode1_route"] = {
                            phase: {f"0x{addr}": f"0x{value}" for addr, value in
                                    re.findall(r"([0-9a-f]{8})=([0-9a-f]{8})", words)}
                            for phase, words in route
                        }
                    if args.mode == "full-rdcw0-packed" and code == 0:
                        remote = "/tmp/bayer_packed.bin"
                        line_bytes = BAYER_STRIDE_PIXELS // 16 * 24
                        expected_bytes = line_bytes * BAYER_HEIGHT
                        marker = re.search(rf"(?m)^SAVED {re.escape(remote)} bytes=(\d+)\s*$", full_out)
                        if not marker or int(marker[1]) != expected_bytes:
                            raise RuntimeError("Packed capture did not report a complete dump")
                        packed = read_remote(remote)
                        if len(packed) != expected_bytes or not any(packed):
                            raise RuntimeError("Packed capture readback was incomplete or all zero")
                        packed_out = out / Path(remote).name
                        packed_out.write_bytes(packed)
                        report["packed_capture"] = {"raw": str(packed_out), "bytes": len(packed),
                                                    "line_bytes": line_bytes, "height": BAYER_HEIGHT}
                        print(f"Downloaded {packed_out} ({len(packed)} bytes)", flush=True)
                        run(f"rm -f {remote}", allow_failure=True)
                    elif args.mode != "full-rdcw0-packed":
                        maybe_fetch_raw("/tmp/bayer_full.raw", "full", full_out)

                m_nz = re.search(r"(?m)^PIX nonzero=(\d+)", full_out)
                report["full_nonzero"] = int(m_nz.group(1)) if m_nz else 0
                if code:
                    raise RuntimeError(f"Bayer capture exited with status {code}")

            if args.mode in ("iif0-monitor", "mifbuf"):
                try:
                    _, started = run(f"sc CAMERA_SCN_EE_START_STOP b:{args.iif0_preview} b:0", timeout=36)
                    if not re.search(r"(?m)^0x01\s*$", started):
                        raise RuntimeError("Stock preview did not start")
                    run("sleep 1")
                    report["iif0_preview"] = args.iif0_preview
                    command = "iif0-latch" if args.iif0_latch else args.mode
                    _, report["runs"][args.mode] = run(f"/tmp/bayer_test {command}")
                    if args.mode == "mifbuf" and not re.search(r"MIFBUF samples=[1-9]", report["runs"][args.mode]):
                        raise RuntimeError("No passive MIF samples received")
                finally:
                    stop_status, stopped = run("sc CAMERA_SCN_EE_START_STOP b:16 b:0",
                                               timeout=36, allow_failure=True)
                    if stop_status or not re.search(r"(?m)^0x01\s*$", stopped):
                        raise RuntimeError("Stock preview stop was not acknowledged")
            if args.mode in ("rdcw0", "rdcw0-live", "rdcw0-live-packed", "isp0-live", "stage0-aif3", "stage1-camhead", "stage1-pic", "stage1-stream", "stage1-bits", "stage1-clean", "stage1-iso", "stage1-eof", "stage1-camout", "stage1-remap", "stage1-r2-cont", "stage1-lines", "stage1-tpg", "stage1-tpg-cont", "stage1-diff", "stage1-w0-drain", "stage1-inspect", "stage1-probe", "fopd-tap", "stage2-30fps", "ifmt-compare"):
                try:
                    preview_started = True
                    ee_arg = "b:0 b:0" if args.mode in ("rdcw0-live", "rdcw0-live-packed", "isp0-live", "stage0-aif3", "stage1-camhead", "stage1-pic", "stage1-stream", "stage1-bits", "stage1-clean", "stage1-iso", "stage1-eof", "stage1-camout", "stage1-remap", "stage1-r2-cont", "stage1-lines", "stage1-tpg", "stage1-tpg-cont", "stage1-diff", "stage1-w0-drain", "stage1-inspect", "stage1-probe", "fopd-tap", "stage2-30fps") else "b:1 b:0"
                    count_preview = args.tpg_probe == "3418" or args.live_gain in ("dither", "chain-dither")
                    if count_preview:
                        run("/tmp/bayer_test s1-count >/tmp_bt/e.log 2>&1& ep=$!")
                    _, start_output = run(f"sc CAMERA_SCN_EE_START_STOP {ee_arg}", timeout=36)
                    if args.mode == "ifmt-compare":
                        if not re.search(r"(?m)^0x01\s*$", start_output):
                            raise RuntimeError("Stock preview did not start")
                        _, report["runs"]["ifmt-stock"] = run("/tmp/bayer_test ifmt-monitor")
                    elif args.mode in ("rdcw0-live", "rdcw0-live-packed", "isp0-live", "stage0-aif3", "stage1-camhead", "stage1-pic", "stage1-stream", "stage1-bits", "stage1-clean", "stage1-iso", "stage1-eof", "stage1-camout", "stage1-remap", "stage1-r2-cont", "stage1-lines", "stage1-tpg", "stage1-tpg-cont", "stage1-diff", "stage1-w0-drain", "stage1-inspect", "stage1-probe", "fopd-tap", "stage2-30fps"):
                        run("rm -f /tmp/bayer*.raw /tmp/bayer*.bin", allow_failure=True)
                        run("export LD_LIBRARY_PATH=/usr/lib:/lib")
                        if args.mode in ("stage1-pic", "stage1-stream") or args.tpg_profile is not None or args.live_gain:
                            runner_subcmd = "s1-stream" if args.mode == "stage1-stream" else "stage1-pic"
                            width, height = (2016, 1122) if args.mode == "stage1-stream" else (1996, 1122)
                            if args.tpg_profile is not None:
                                runner_subcmd = f"s1-map-{args.tpg_profile}"
                                report["tpg_profile"] = args.tpg_profile
                                if args.tpg_ordered:
                                    runner_subcmd = f"s1-o{args.tpg_profile}"
                                    report["tpg_ordered"] = True
                                if args.tpg_levels:
                                    prefix = {"white": "w", "offset": "f", "native": "n"}[args.tpg_levels]
                                    runner_subcmd = f"s1-{prefix}{args.tpg_profile}"
                                    report["tpg_levels"] = args.tpg_levels
                                if args.tpg_window:
                                    runner_subcmd = "s1-x438" if args.tpg_window == "x438" else "s1-y" + args.tpg_window
                                    report["tpg_window"] = args.tpg_window
                                if args.tpg_geometry:
                                    prefix = "p" if args.tpg_span else "g"
                                    runner_subcmd = f"s1-{prefix}{args.tpg_profile}"
                                    report["tpg_geometry"] = True
                                    report["tpg_span"] = args.tpg_span
                                if args.tpg_sweep is not None:
                                    runner_subcmd = f"s1-r{args.tpg_sweep}"
                                    report["tpg_sweep"] = args.tpg_sweep
                                if args.tpg_step:
                                    runner_subcmd = f"s1-{args.tpg_step[0]}{args.tpg_profile}"
                                    report["tpg_step"] = args.tpg_step
                                if args.tpg_probe:
                                    runner_subcmd = "s1-d1" if args.tpg_profile == 1 else "s1-" + args.tpg_probe
                                    if phase_window:
                                        runner_subcmd = "s1-dx" if args.tpg_window == "x438" else "s1-dy"
                                    if args.tpg_quarter:
                                        runner_subcmd = f"s1-q{1 + args.phase_delay}"
                                        report["phase_delay"] = args.phase_delay
                                        report["tpg_quarter"] = True
                                    elif args.tpg_high:
                                        runner_subcmd = "s1-h1"
                                        report["tpg_high"] = True
                                    report["tpg_probe"] = args.tpg_probe
                                width = 2016
                            if args.live_gain:
                                width = 2016
                                if args.live_gain in iif_cases:
                                    runner_subcmd = args.live_gain.replace("iif-", "s2-")
                                for letter, cases in (("v", live_cases), ("a", front_cases),
                                                      ("b", bypass_cases), ("u", shift_cases), ("j", joint_cases)):
                                    if args.live_gain in cases:
                                        runner_subcmd = f"s1-{letter}{cases.index(args.live_gain)}"
                                        break
                                report["live_gain"] = args.live_gain
                            expected_bytes = width * height * 2
                            num_chunks = (expected_bytes + 524287) // 524288
                            raw_name = "bayer_2016x1122.raw" if args.mode == "stage1-stream" else "bayer_isp0.raw"
                            preview_stem = "preview_2016x1122" if args.mode == "stage1-stream" else "preview_isp0_2k"
                            if args.tpg_profile is not None:
                                raw_name, preview_stem = "tpg.raw", "tpg"
                            if args.live_gain:
                                raw_name, preview_stem = "live_gain.raw", "live_gain"
                            run("rm -f /tmp_bt/c.bin /tmp_bt/rdy /tmp_bt/p.log", allow_failure=True)
                            run(f"/tmp/bayer_test {runner_subcmd} >/tmp_bt/p.log 2>&1& p=$!")
                            chunks = []
                            try:
                                for _chunk_idx in range(num_chunks):
                                    ready = False
                                    for _poll_i in range(200):
                                        rc_rdy, _ = run("test -f /tmp_bt/rdy", allow_failure=True)
                                        if rc_rdy == 0:
                                            ready = True
                                            break
                                        if _poll_i % 20 == 19:
                                            rc_alive, _ = run('kill -0 "$p"', allow_failure=True)
                                            if rc_alive != 0:
                                                break
                                        time.sleep(0.05)
                                    if not ready:
                                        raise RuntimeError(f"Chunk {_chunk_idx} timed out waiting for /tmp_bt/rdy")
                                    chunk = read_remote("/tmp_bt/c.bin")
                                    required = min(524288, expected_bytes - _chunk_idx * 524288)
                                    if len(chunk) != required:
                                        raise ValueError(f"Chunk {_chunk_idx}: {len(chunk)} bytes, expected {required}")
                                    chunks.append(chunk)
                                    run("rm -f /tmp_bt/rdy")
                            finally:
                                # The producer can still be in its 15 s consume loop after a USB read error.
                                code, _ = run('wait "$p"', timeout=35, allow_failure=True)
                                log_data = read_remote("/tmp_bt/p.log")
                                if len(log_data) >= 329600 and b"\x00" in log_data:
                                    pic_log = f"Invalid binary response for p.log ({len(log_data)} bytes)"
                                    code = code or 4
                                else:
                                    pic_log = log_data.decode("utf-8", errors="replace")
                                if count_preview:
                                    edge_rc, edges = run('wait "$ep" && cat /tmp_bt/e.log', allow_failure=True)
                                    if not edge_rc:
                                        pic_log += "\n" + edges.strip() + "\n"
                                    else:
                                        pic_log += "\nS1T_TIMING_MISSING\n"
                                    run("rm -f /tmp_bt/e.log", allow_failure=True)
                                print(pic_log, flush=True)
                                log_lines.append(pic_log)
                                report["runs"][args.mode] = pic_log
                                report["rdcw0_live_exit"] = code
                                run("rm -f /tmp_bt/c.bin /tmp_bt/rdy /tmp_bt/p.log", allow_failure=True)
                            raw = b"".join(chunks)
                            if len(raw) != expected_bytes:
                                raise ValueError(f"{args.mode} assembled {len(raw)} bytes, expected {expected_bytes}")
                            raw_out = out / raw_name
                            raw_out.write_bytes(raw)
                            preview = save_bayer_preview(raw, out, preview_stem, geometry=(width, height, width))
                            report["previews"][args.mode] = {
                                "raw": str(raw_out), "bytes": len(raw), "preview": str(preview),
                                "width": width, "height": height, "stride_pixels": width,
                            }
                            print(f"Downloaded {raw_out} ({len(raw)} bytes) -> {preview}", flush=True)
                            m_rnz = re.search(r"(?m)^PIX nonzero=(\d+)", pic_log)
                            if args.tpg_profile is not None:
                                report["tpg_nonzero_pixels"] = width * height - array("H", raw).count(0)
                            elif args.live_gain:
                                report["rdcw0_nonzero"] = width * height - array("H", raw).count(0)
                            else:
                                report["rdcw0_nonzero"] = int(m_rnz.group(1)) if m_rnz else 0
                            if code:
                                raise RuntimeError(f"{args.mode} exited with status {code}")
                        elif args.mode == "fopd-tap":
                            run("mkdir -p /tmp/f", allow_failure=True)
                            run("mount -t tmpfs -o size=2m t /tmp/f", allow_failure=True)
                            code, tap_out = run("/tmp/bayer_test fopd-tap", timeout=30, allow_failure=True)
                            report["runs"][args.mode] = tap_out
                            report["rdcw0_live_exit"] = code
                            for m_f in re.finditer(r"(?m)^SAVED (/tmp/f/\S+\.bin) bytes=(\d+)\s*$", tap_out):
                                data_f = read_remote(m_f.group(1))
                                (out / Path(m_f.group(1)).name).write_bytes(data_f)
                                print(f"Downloaded {Path(m_f.group(1)).name} ({len(data_f)} bytes)", flush=True)
                            run("umount /tmp/f", allow_failure=True)
                            if code:
                                raise RuntimeError(f"fopd-tap exited with status {code}")
                        else:
                            subcmd = {"stage1-bits": "s1-bits", "stage1-clean": "s1-clean", "stage1-iso": "s1-iso", "stage1-eof": "s1-eof", "stage1-camout": "s1-camout", "stage1-remap": "s1-remap", "stage1-r2-cont": "s1-r2-cont", "stage1-lines": "s1-lines", "stage1-tpg": "s1-tpg", "stage1-tpg-cont": "s1-tpg-cont", "stage1-diff": "s1-diff", "stage1-w0-drain": "s1-w0-drain", "stage1-inspect": "s1-inspect", "stage1-probe": "s1-probe", "stage2-30fps": "s2-30fps"}.get(args.mode, args.mode)
                            if args.tpg_vector:
                                subcmd = "s1-tpg-" + args.tpg_vector
                                report["tpg_vector"] = args.tpg_vector
                            if args.cam_first:
                                subcmd = "s1-tpg-first"
                                report["cam_first"] = True
                            if args.clear_mif47c:
                                subcmd = "s1-diff-late" if args.wait_mif310 else "s1-diff-clear"
                            code, rdcw0_out = run(f"/tmp/bayer_test {subcmd}", timeout=30 if args.mode in ("stage1-remap", "stage1-r2-cont", "stage1-lines", "stage1-tpg", "stage1-tpg-cont", "stage1-diff", "stage1-w0-drain", "stage1-inspect", "stage1-probe") else (25 if args.mode in ("stage1-clean", "stage1-iso", "stage1-eof", "stage1-camout", "stage2-30fps") else 35), allow_failure=True)
                            report["runs"][args.mode] = rdcw0_out
                            report["rdcw0_live_exit"] = code
                            if args.mode in ("stage0-aif3", "stage1-camhead", "stage1-bits", "stage1-clean", "stage1-iso", "stage1-eof", "stage1-camout", "stage1-remap", "stage1-r2-cont", "stage1-lines", "stage1-tpg", "stage1-tpg-cont", "stage1-diff", "stage1-w0-drain", "stage1-inspect", "stage1-probe", "fopd-tap", "stage2-30fps"):
                                if code:
                                    raise RuntimeError(f"{args.mode} exited with status {code}")
                            elif args.mode in ("rdcw0-live", "isp0-live"):
                                raw_name = "/tmp/bayer_isp0.raw" if args.mode == "isp0-live" else "/tmp/bayer_rdcw0.raw"
                                tag_name = "isp0" if args.mode == "isp0-live" else "rdcw0"
                                maybe_fetch_raw(raw_name, tag_name, rdcw0_out,
                                                geometry=(BAYER_WIDTH, 1122, BAYER_STRIDE_PIXELS))
                            else:
                                marker = re.search(r"(?m)^SAVED (/tmp/bayer_packed\.bin) bytes=(\d+)\s*$", rdcw0_out)
                                if marker:
                                    packed = read_remote(marker.group(1))
                                    raw_out = out / "bayer_packed.bin"
                                    raw_out.write_bytes(packed)
                                    report["previews"]["rdcw0_packed"] = {
                                        "raw": str(raw_out), "bytes": len(packed),
                                        "nonzero": any(packed),
                                    }
                            m_rnz = re.search(r"(?m)^PIX nonzero=(\d+)", rdcw0_out)
                            report["rdcw0_nonzero"] = int(m_rnz.group(1)) if m_rnz else 0
                    else:
                        _, rdcw0_out = run("/tmp/bayer_test rdcw0", timeout=30)
                        report["runs"]["rdcw0"] = rdcw0_out
                        maybe_fetch_raw("/tmp/bayer_rdcw0.raw", "rdcw0", rdcw0_out)
                        m_rnz = re.search(r"(?m)^PIX nonzero=(\d+)", rdcw0_out)
                        report["rdcw0_nonzero"] = int(m_rnz.group(1)) if m_rnz else 0
                finally:
                    if preview_started:
                        stop_code, stop_output = run("sc CAMERA_SCN_EE_START_STOP b:16 b:0",
                                                     timeout=36, allow_failure=True)
                        preview_started = False
                if args.mode == "ifmt-compare" and (stop_code or not re.search(r"(?m)^0x01\s*$", stop_output)):
                    raise RuntimeError("Stock preview stop was not acknowledged")
            if args.mode in IFMT_PROBE_MODES:
                runner_mode = IFMT_PROBE_MODES[args.mode]
                code, probe_output = run(f"/tmp/bayer_test {runner_mode}", allow_failure=True)
                report["runs"][args.mode] = probe_output
                if code:
                    raise RuntimeError(f"Standalone formatter probe exited with status {code}")
        finally:
            failed = sys.exc_info()[0] is not None
            try:
                device.setTerminalEnable(False)
            except Exception as error:
                if not failed:
                    raise
                report["terminal_cleanup_error"] = str(error)

    try:
        _preflight()
        expected_key = "full" if args.mode in (*MODE1_CAPTURE_MODES, "still") else args.mode
        for _attempt in range(3):
            senserShellCommand(complete=session_worker)
            if expected_key in report["runs"]:
                break
            time.sleep(2.5)
        if expected_key not in report["runs"]:
            raise RuntimeError("No Senser test session completed")
    except Exception as error:
        report["error"] = str(error)
        raise
    finally:
        (out / "log.txt").write_text("\n".join(log_lines), encoding="utf-8")
        (out / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
