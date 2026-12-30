"""Offline 23.976 fps IMX284 movie setup and split Bayer crop verification.

Run with uv run research/device/zve10_ram_boot/movie_uhd.py.
The receiver profiles describe logical rectangles, not verified DMA strides.
"""
import json
import struct
from pathlib import Path

import numpy as np

import generate_bayer_init as g

WIDTH, HEIGHT = 3840, 2160


def geometry(mode):
    profiles = json.loads(g.NATIVE_PARAMS.with_name("receiver-profile-results.json").read_text())
    row = next(r for r in profiles["rows"] if r["sensor_mode"] == hex(mode))
    arc = next(a for a in row["arc_results"] if a["split"] and not a["status"])
    full = arc["geometry_words"]
    parts = sorted(row["profiles"], key=lambda p: int(p["selector"], 16))
    halves = [struct.unpack_from("<10H", bytes.fromhex(p["raw_hex"]), 20) for p in parts]
    assert len(halves) == 2 and sum(h[0] for h in halves) == full[0]
    assert all(h[1] == full[1] and h[7] == full[7] and h[9] == full[9] for h in halves)
    assert sum(h[8] for h in halves) == full[8]
    assert halves[0][6] == full[6] and halves[1][6] == 0
    x = full[6] + (full[8] - WIDTH) // 2
    y = full[7] + (full[9] - HEIGHT) // 2
    seam = halves[0][0]
    assert full[6] <= x < seam < x + WIDTH <= full[6] + full[8]
    assert full[7] <= y and y + HEIGHT <= full[7] + full[9]
    assert not ((x | y | seam) & 1)
    return dict(full=full, halves=halves, x=x, y=y, seam=seam, fps=row["inferred_fps"])


def crop_split(left, right, geo):
    """Crop two unpacked logical receiver planes. NumPy strides may include padding."""
    for plane, descriptor in zip((left, right), geo["halves"]):
        if plane.dtype != np.dtype("<u2") or plane.shape != (descriptor[1], descriptor[0]):
            raise ValueError("Expected unpacked 16-bit receiver planes at profile dimensions")
    x, y, seam = geo["x"], geo["y"], geo["seam"]
    return np.concatenate((left[y:y+HEIGHT, x:], right[y:y+HEIGHT, :x+WIDTH-seam]), axis=1)


def verify(geo):
    w, h = geo["full"][:2]
    y, x, s = geo["y"], geo["x"], geo["seam"]
    plane = np.arange(h * (w + 32), dtype="<u2").reshape(h, w + 32)[:, :w]
    crop = crop_split(plane[:, :s], plane[:, s:], geo)
    assert crop.nbytes == 16588800 and crop.flags.c_contiguous
    np.testing.assert_array_equal(crop, plane[y:y+HEIGHT, x:x+WIDTH])


def decoder_writes(blob, strategy, width, height, left, right):
    """Execute IifDec8::setup with a fixture descriptor, capturing only its 32-bit stores."""
    import verify_stage2_iif0 as v
    from hashlib import sha256
    if sha256(blob).hexdigest() != v.DIGEST:
        raise ValueError("Unsupported camera ROM")
    cpu = v.Uc(v.UC_ARCH_ARM, v.UC_MODE_THUMB)
    cpu.mem_map(v.BASE, (len(blob)+4095)&~4095)
    cpu.mem_write(v.BASE, blob)
    cpu.mem_map(v.OBJ, 0x4000)
    cpu.mem_map(v.m.BASE, 0x4000)
    cpu.mem_write(v.OBJ, struct.pack("<II", 0x645874e8, v.m.BASE))
    cpu.mem_write(v.OBJ+256, struct.pack("<5I", strategy,width,height,left,right))
    writes = []
    def record(uc, op, addr, size, val, data):
        if size != 4 or addr-v.m.BASE not in (0x2004,0x2400,0x2404,0x240c,0x2418,
                                              0x241c,0x2428,0x242c,0x2430,0x2434,0x2438):
            raise ValueError("Unexpected decoder register")
        writes.append((addr,val))
    cpu.hook_add(v.UC_HOOK_MEM_WRITE,record,begin=v.m.BASE,end=v.m.BASE+0x3fff)
    for reg,val in [(v.UC_ARM_REG_R0,v.OBJ),(v.UC_ARM_REG_R1,v.OBJ+256),
                    (v.UC_ARM_REG_SP,v.SP),(v.UC_ARM_REG_LR,v.STOP|1)]:
        cpu.reg_write(reg,val)
    cpu.emu_start(0x63776569,v.STOP,count=512)
    if cpu.reg_read(v.UC_ARM_REG_PC)!=v.STOP or len(writes)!=11:
        raise ValueError("Incomplete decoder setup")
    return writes


def recover(mode, drive, out, header=None):
    geo = geometry(mode)
    verify(geo)
    report = g.recover_imager(g.FIRMWARE, g.BACKUP, mode, profile_dir=None, from_mode=1)
    assert report["readout_result"] == 0
    uploads = [bytes.fromhex(u["bytes_hex"]) for u in report["uploads"] if u["phase"] == "readout"]
    assert list(map(len, uploads)) == [251, 45, 124]
    rows = json.loads(g.NATIVE_PARAMS.read_text())["rows"]
    params = next(r for r in rows if r["sensor_mode"] == hex(mode))
    if header:
        if not uploads[2].startswith(bytes.fromhex("810481083200") * 3):
            raise ValueError("Missing expected stream latch sequence")
        if (mode, drive, params["H"], params["V"]) not in ((0xb5, 0x94, 1050, 1430), (0xb4, 0x93, 840, 1430)):
            raise ValueError("Unexpected movie timing")
        header.write_text("#include <stdint.h>\n" + "\n".join(
            g.fmt_bytes(f"b5_spi_{i}", data) for i, data in enumerate(uploads)))
    w, h = geo["full"][-2:]
    # Emulator fixture only. Never replay this MMIO log on hardware.
    setup = g.extract_dfe(0x39, drive, bytes.fromhex(params["drv_param_hex"]),
                          ((w+63) & ~63, w, h), 0x20000000, 0x4000000)
    if header:
        # Only receiver windows, crossbar, ZPD timing and Mwrap parameters.
        # Never import physical addresses, interrupt control or start requests.
        windows = [(0x150,0x18c),(0x1220,0x12fc),(0x1304,0x130c),
                   (0x1320,0x13fc),(0x1404,0x1408),(0x1420,0x14fc),
                   (0x1c00,0x1efc),(0x7008,0x70ec),(0xd000,0xd0dc),
                   (0xd300,0xd314),(0xd620,0xd654)]
        regs = {addr-0xfc0a0000: value for addr,value in setup[0]+setup[1]
                if any(lo <= addr-0xfc0a0000 <= hi for lo,hi in windows)}
        if regs[0x7018] != 760*2828 or regs[0x701c] != 760:
            raise ValueError("Movie transfer geometry changed")
        with header.open("a") as f:
            f.write("\nstatic const uint32_t b5_windows[][2] = {\n")
            for off, val in regs.items():
                f.write(f"    {{0x{off:04x}U, 0x{val:08x}U}},\n")
            f.write("};\n")
            aif4 = [(a, v) for a, v in setup[0] if (a == 0xfc0a0000 and v in (0x80, 0x1000, 0x2000)) or a == 0xfc0ac000]
            f.write("#ifdef B5_STOCK_AIF4\nstatic const uint32_t b5_aif4_writes[][2] = {\n")
            for a, v in aif4:
                f.write(f"    {{0x{a:08x}U, 0x{v:08x}U}},\n")
            f.write("};\n#endif\n")
            zpd0 = [(a, v) for a, v in setup[0] if a in (0xfc098808, 0xfc098000, 0xfc099100, 0xfc098908, 0xfc098008)]
            zpd1 = [(a, v) for a, v in setup[1] if (0xfc099100 <= a <= 0xfc0991ff) or (0xfc098200 <= a <= 0xfc0982ff)]
            f.write("#ifdef B5_STOCK_ZPD\nstatic const uint32_t b5_zpd_writes[][2] = {\n")
            for a, v in zpd0 + zpd1:
                f.write(f"    {{0x{a:08x}U, 0x{v:08x}U}},\n")
            f.write("};\n#endif\n")
            lut = [(a, v) for a, v in setup[1] if a == 0xfc0a5004 or 0xfc0b0000 <= a < 0xfc0b8000]
            f.write("#ifdef B5_STOCK_LUT\nstatic const uint32_t b5_lut_writes[][2] = {\n")
            for a, v in lut:
                f.write(f"    {{0x{a:08x}U, 0x{v:08x}U}},\n")
            f.write("};\n#endif\n")
            import stage2_iif0 as iif
            import stage1_windows as isp
            rom = g.FIRMWARE.read_bytes()
            # 63776f2e..63776f76 maps compression 3 to Dec8 strategy 2,
            # zeros both margins, and selects the decoder on IIF0.
            _, height = struct.unpack_from("<HH", rom, iif.MODE_RECORD[mode, 10]-g.BASE)
            dec = [(0xf3120488,0),(0xf312048c,1)] + decoder_writes(
                rom,2,6080,height,0,0)
            f.write("static const uint32_t b5_dec[][2] = {\n")
            for addr,val in dec:
                f.write(f"    {{0x{addr:08x}U, 0x{val:08x}U}},\n")
            f.write("};\n")
            base = iif.MODE_RECORD[mode, 10] - g.BASE + iif.STREAM_OFFSET
            mif = iif.stream_writes(struct.unpack_from("<34I", rom, base))
            cam = zip(isp.LOAD_ORDER, struct.unpack_from("<21I", rom, base+0x88))
            f.write("static const uint32_t b5_pipe[][2] = {\n")
            for block, pairs in [(0xf3120000, mif), (0xf3000000, cam)]:
                for off, val in pairs:
                    f.write(f"    {{0x{block+off:08x}U, 0x{val:08x}U}},\n")
            f.write("};\n")
    out.mkdir(parents=True, exist_ok=True)
    (out / "imager.json").write_text(json.dumps(report, indent=2))
    (out / "receiver.json").write_text(json.dumps(dict(
        hardware_verified=False, geometry=geo, drive=drive, resource=0x39,
        emulated_acquire_setup_start=setup), indent=2))
    print(hex(mode), "logical profile crop", geo["x"], geo["y"], "split widths",
          geo["seam"]-geo["x"], geo["x"]+WIDTH-geo["seam"], "writes", list(map(len, setup)))


if __name__ == "__main__":
    for mode, drive in [(0xb5, 0x94), (0x1f, 4)]:
        recover(mode, drive, g.REPO / ".local/out/movie-uhd" / hex(mode))
