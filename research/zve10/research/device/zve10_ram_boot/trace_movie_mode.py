"""Trace av-cam 2.03 ModeControl using synthetic movie settings and a native IMX284 provider."""
import json

import generate_bayer_init as g


def trace():
    h = g.Harness()
    h.u.reg_write(g.UC_ARM_REG_C1_C0_2, 0xf00000)
    h.u.reg_write(g.UC_ARM_REG_FPEXC, 0x40000000)
    for fn in (0x63ae1ba4, 0x6396f8c4):
        h.callbacks[fn] = lambda _: h.ret(0)
    driver = g.MEM
    h.run(0x637abbe4, driver, 0)
    h.run(0x63d2b564, h.word(driver + 0x284), 0, driver + 0x134)
    h.put(0x6426b7b8, driver)
    assert h.word(h.word(driver) + 0xec) == 0x63d2ae05
    ctx = g.MEM + 0x10000
    out = ctx + 0x9000
    for off in (0, 12, 16, 52, 92):
        h.put(ctx + off, ctx + 0x1000 + off * 256)
    cfg = h.word(ctx + 12)
    h.put(cfg + 0x6a6, 7 << 2)
    h.put(cfg + 0x1c, 3)
    h.put(cfg + 0x28, 4)
    mapping = json.loads((g.NATIVE_PARAMS.parent / "sensor-mode-results.json").read_text())
    modes = {int(row["sensor_mode"], 16): row for row in mapping["rows"]}
    for flag, disable, force in [(0,0,0), (1,0,0), (1,1,0), (1,0,1)]:
        h.u.mem_write(out, bytes(0x100))
        h.u.mem_write(h.word(ctx + 52) + 0xb5, bytes([flag]))
        h.u.mem_write(h.word(ctx + 92) + 0x5d, bytes([disable]))
        h.u.mem_write(0x644b7306 + 0x21, bytes([force]))
        h.run(0x63923d1c, ctx, 0, 0, 0, 0, 0, 0, 0, out)
        mode, split, callback = h.word(out), h.word(out+12), h.word(out+36)
        assert mode == (0xb5 if flag and not force else 0x1f)
        assert (split, callback) == ((0, 0x63940965) if disable else (2, 0x639445d1))
        row = modes[mode]
        print(flag, disable, force, hex(mode), split, hex(callback), row["drive_mode"], row["resource"])


if __name__ == "__main__":
    trace()
