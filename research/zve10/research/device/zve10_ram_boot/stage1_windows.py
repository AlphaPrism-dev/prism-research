"""ZV-E10 2.03 CamHead ordered register writes. All offsets are bytes."""
from struct import unpack_from

# av-cam 645ba5a0, consumed by 6377c724 from config + 88h.
LOAD_ORDER = (
    0x420, 0x428, 0x42c, 0x430, 0x434, 0x438, 0x43c, 0x440,
    0x444, 0x448, 0x44c, 0x450, 0x454, 0x490, 0x458, 0x45c,
    0x488, 0x48c, 0x408, 0x40c, 0x3c80,
)

# 63d0c78e, in call order. These are software defaults.
DEFAULTS = (
    *((0x3000 + 4*i, v) for i, v in enumerate(
        [0]*4 + [0x400]*4 + [0] + [0x3ff]*3)),
    (0x3480, 0), (0x3180, 0), (0x3380, 0), (0x3384, 0),
    (0x3c28, 0xff), (0x3e00, 0), (0x3904, 0),
    *((0x3400 + 4*i, 0x100) for i in range(6)),
    (0x3418, 0), (0x3500, 0), (0x3c80, 1),
    *((0x3c84 + 4*i, 0) for i in range(4)),
)


def signed(v):
    return ((v + 0x80000000) & 0xffffffff) - 0x80000000


def translate(first, last, delta, lower, upper):
    """Signed ARM comparisons, lower edge takes priority for oversize spans."""
    if signed(first + delta) < lower:
        delta = lower - first
    elif signed(last + delta) > upper:
        delta = upper - last
    return first + delta, last + delta


def window_writes(obj, config, sensor, status):
    """Predict 63d0c938 MMIO from three little-endian buffers and stable 0410."""
    def word(buf, off):
        return unpack_from("<I", buf, off)[0]

    def state(off):
        return word(obj, off)

    def cfg(off):
        return word(config, off)

    regs = {off: cfg(0x88 + 4*i) for i, off in enumerate(LOAD_ORDER)}
    writes = list(regs.items())

    def field(off, shift):
        return (regs[off] >> shift) & 0x3fff

    def update(off, shift, value):
        mask = 0x3fff << shift
        regs[off] = (regs[off] & ~mask) | ((value << shift) & mask)
        writes.append((off, regs[off]))

    # Keep unmasked intermediate values for the 0438/043c whole-word stores.
    x, y = field(0x438, 16), field(0x438, 0)
    end_x, end_y = field(0x43c, 16), field(0x43c, 0)
    if cfg(0x640):
        reverse = word(sensor, 0x44) ^ bool(sensor[0x48])
        if reverse:
            remaining = cfg(0x588) - cfg(0x590) - cfg(0x598) - cfg(0x608)
            trim = ((remaining & 0xffffffff) >> 2) & ~7
        else:
            trim = field(0x458, 16) & ~7
        if not obj[0x15d]:
            off = 0x434 if reverse else 0x430
            update(off, 16, field(off, 16) + (-trim if reverse else trim))
        if not obj[0x15c]:
            if reverse:
                end_x -= trim
                update(0x43c, 16, end_x)
            else:
                x += trim
                update(0x438, 16, x)

    if state(0x164):
        update(0x430, 0, max(0, field(0x430, 0) - state(0x164)))
    if state(0x160):
        y = max(0, y - state(0x160))
        update(0x438, 0, y)

    def move(off, dx, dy):
        if off == 0x438:
            left, top, right, bottom = x, y, end_x, end_y
        else:
            left, top = field(off, 16), field(off, 0)
            right, bottom = field(off + 4, 16), field(off + 4, 0)
        left, right = translate(left, right, dx, field(0x428, 16), field(0x42c, 16))
        top, bottom = translate(top, bottom, dy, field(0x428, 0), field(0x42c, 0))
        writes.append((off, ((left << 16) + top) & 0xffffffff))
        writes.append((off + 4, ((right << 16) + bottom) & 0xffffffff))

    dx, dy = state(0x148), state(0x14c)
    if obj[0x150]:
        end_x = x + (state(0xdc) >> 2) - 1
        end_y = y + state(0xe0) - 1
        offset = signed(state(0xd4))
        move(0x438, (offset + (3 if offset < 0 else 0)) >> 2, state(0xd8))
    elif dx or dy:
        move(0x438, dx, dy)
    if dx or dy:
        move(0x440, dx, dy)
        move(0x448, dx, dy)
    if state(0x154) or state(0x158):
        move(0x458, state(0x154), state(0x158))
    if status == 0:
        enabled = int(state(0x16c) != 0xff)
        writes.extend([(0x100, 0x1d4 | enabled), (0x104, enabled ^ 1)])
    return writes
