"""Offline av-cam 2.03 TrsSGC dispatch audit. No camera access."""
import json
import generate_bayer_init as g


def trace(h, operation, token, table, writes):
    objects = {}
    for index in range(27):
        obj = h.word(table + index * 4)
        if obj:
            objects[h.word(obj + 4)] = obj
    assert operation == objects[0x39]
    print("TrsSGC channels by resource")
    for resource, obj in objects.items():
        channels = [c for c in (0, 1) if h.run(0x63D22C70, obj, c)]
        if channels or resource == 0x39:
            print(hex(resource), channels)

    # Simulate handle resolution only. 0x3b is a synthetic positive control.
    for resource, software in ((0x39, 1), (0x3b, 0), (0x3b, 1)):
        h.callbacks[0x6379BE60] = lambda _, obj=objects[resource]: h.ret(obj)
        assert h.word(0x6426AFFC + 4) == 0xFC000000
        h.u.mem_write(0x6426AFFC + 9, bytes([1]))
        h.put(0xFC0A1508, software)
        h.put(0xFC0A1510, 0)
        h.u.mem_write(g.MEM + 0x4000, bytes(0x240))
        writes.clear()
        status = h.run(0x6379C680, token, g.MEM + 0x4000, g.MEM + 0x4200, 0)
        print(hex(resource), "software", software, "status", status,
              [(hex(a), hex(v)) for a, v in writes])
        assert status == 0
        assert bool(writes) == (resource == 0x3b)
        assert ((0xFC0A1510, 1) in writes) == (resource == 0x3b and software == 1)


if __name__ == "__main__":
    rows = json.loads(g.NATIVE_PARAMS.read_text())["rows"]
    row = next(r for r in rows if r["sensor_mode"] == "0xb5")
    setup = g.extract_dfe(0x39, 0x94, bytes.fromhex(row["drv_param_hex"]),
                          (4928, 4896, 2760), 0x20000000, 0x4000000, after_start=trace)
    assert not any(0xFC0A1500 <= a < 0xFC0A1600 for phase in setup for a, _ in phase)
    timing = dict(setup[0])[0xFC0A1120]
    assert timing == ((row["H"] - 1) << 16) | (row["V"] * row["vd_num"] - 1)
    print("B5 SGC0 timing", hex(timing))
