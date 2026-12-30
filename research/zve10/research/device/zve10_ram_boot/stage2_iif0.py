"""ZV-E10 2.03 IIF0 accessors. Keys are Thumb PCs relative to 0x63d00000."""
BASE = 0xf3120000

# Whole-word stores. The packers use addition, including carry between fields.
STORE = {
    0xf21c: (0x000, tuple(range(6))), 0xf23a: (0x004, tuple(range(6))),
    0xf258: (0x008, tuple(range(6))), 0xf276: (0x00c, tuple(range(6))),
    0xf2a0: (0x074, (0,1,8,9,16)), 0xf2b8: (0x100, (0,1)),
    0xf2c2: (0x110, (0,1,2,3)), 0xf2d6: (0x120, (0,1,2,3,4)),
    0xf348: (0x310, (0,8,16)), 0xf462: (0x410, (0,8,16)),
    0xf514: (0x478, (0,8)),
}
for pc, off in (
    (0xf294,0x028), (0xf2f0,0x200), (0xf304,0x20c), (0xf30a,0x210),
    (0xf31a,0x224), (0xf32a,0x238), (0xf330,0x244), (0xf336,0x258),
    (0xf33c,0x300), (0xf342,0x310), (0xf360,0x314), (0xf442,0x400),
    (0xf45c,0x410), (0xf508,0x470), (0xf50e,0x474), (0xf528,0x47c),
    (0xf538,0x48c),
):
    STORE[pc] = off, (0,)
for pc, off in (
    (0xf310,0x220), (0xf320,0x234), (0xf424,0x35c), (0xf42e,0x360),
    (0xf438,0x364), (0xf4d2,0x438), (0xf4fe,0x43c), (0xf52e,0x488),
):
    STORE[pc] = off, (0,16)

# Register, low bit, width.
READ = {
    0xf298:(0x074,1,1), 0xf356:(0x314,0,1), 0xf37a:(0x32c,0,14),
    0xf384:(0x32c,16,14), 0xf39c:(0x330,16,14), 0xf3b4:(0x334,16,14),
    0xf3cc:(0x338,0,1), 0xf406:(0x358,0,1), 0xf448:(0x410,0,1),
    0xf452:(0x410,16,1), 0xf484:(0x42c,16,14), 0xf51e:(0x47c,0,1),
}
UPDATE = {
    0xf2f6:(0x208,0,1), 0xf38e:(0x32c,16,14), 0xf3a6:(0x330,16,14),
    0xf3be:(0x334,16,14), 0xf3d6:(0x33c,0,14), 0xf3e4:(0x33c,16,14),
    0xf4a2:(0x438,0,14), 0xf4b0:(0x438,16,14), 0xf4dc:(0x43c,16,14),
}
PAIR = {0xf366:0x318, 0xf3f2:0x33c, 0xf410:0x35c, 0xf470:0x428,
        0xf48e:0x42c, 0xf4be:0x438, 0xf4ea:0x43c}

SGC2_STREAM = (0x320, 0x324, 0x328, 0x32c, 0x330, 0x334, 0x338, 0x33c,
               0x348, 0x34c, 0x354, 0x358, 0x35c, 0x308, 0x340)
SGC3_STREAM = (0x420, 0x428, 0x42c, 0x438, 0x43c, 0x440, 0x444, 0x450,
               0x460, 0x464, 0x468, 0x46c, 0x480, 0x484, 0x490, 0x494,
               0x498, 0x49c, 0x408)
PREVIEW_PROFILES = {"0": 0x63e67dd8, "1": 0x63e692d8}

# The native selector returns the containing mode record. The stream starts
# 0x108 bytes into that record. A zero result means no matching key pair.
STREAM_OFFSET = 0x108
MODE_RECORD = {
    (1, 0): 0x63e691d0, (3, 0): 0x63e66290, (4, 0): 0x63e691d0,
    (5, 0): 0x63e67cd0, (7, 0): 0x63e67cd0, (8, 0): 0x63e6a190,
    (10, 1): 0x63e652d0, (11, 1): 0x63e67250, (15, 0): 0x63e6ac10,
    (18, 0): 0x63e691d0, (19, 10): 0x63e65d50, (19, 26): 0x63e667d0,
    (31, 10): 0x63e67790, (31, 26): 0x63e68750, (47, 1): 0x63e69710,
    (55, 1): 0x63e67250, (68, 0): 0x63e66d10, (70, 10): 0x63e68c90,
    (70, 26): 0x63e69c50, (78, 1): 0x63e68210, (102, 1): 0x63e652d0,
    (104, 1): 0x63e68210, (137, 10): 0x63e67790, (137, 26): 0x63e68750,
    (178, 0): 0x63e67cd0, (179, 0): 0x63e67cd0, (180, 10): 0x63e6a6d0,
    (180, 26): 0x63e65810, (181, 10): 0x63e6a6d0, (181, 26): 0x63e65810,
}


def stream_writes(words):
    offsets = SGC2_STREAM + SGC3_STREAM
    return list(zip(offsets, words, strict=True))


def right_padding_source(last_active_group, first_output_group=1):
    """First column of the Bayer pair extended to the right in preview."""
    column = 4 * (last_active_group - first_output_group) + 2
    if not 0 <= column < 2016:
        raise ValueError("endpoint lies outside the measured preview output")
    return column


PREVIEW_TAIL_START = 2004
# Observed with right padding disabled, in 12-bit codes. These are empirical
# values for the measured route and window. Their generator is unknown.
PREVIEW_TAIL_CODES = (
    (1825, 3974, 374, 273, 2994, 3667, 1308, 2800, 549, 2238, 253, 1605),
    (2248, 3199, 3842, 3740, 1566, 545, 1723, 2209, 2198, 730, 3761, 3289),
)


def preview_tail(row, last_active_group=None):
    """Predict the observed last 12 samples without a live Bayer reference."""
    tail = PREVIEW_TAIL_CODES[row & 1]
    if last_active_group is not None:
        index = right_padding_source(last_active_group) - PREVIEW_TAIL_START
        if not 0 <= index < len(tail):
            raise ValueError("padding takes its source from the live scene")
        tail = tail[:index] + tail[index:index+2] * ((len(tail)-index)//2)
    return tuple(code << 2 for code in tail)


def preview_row(samples, y, last_active_group=501, end_group=504):
    """Preview W0 units at unity gain, given the 2004 input samples of one row."""
    if len(samples) != PREVIEW_TAIL_START:
        raise ValueError("expected 2004 input samples")
    row = tuple(samples) + preview_tail(y)
    if last_active_group is None:
        return row
    source = right_padding_source(last_active_group)
    if not last_active_group <= end_group <= len(row)//4:
        raise ValueError("invalid insertion span")
    # Insert whole four-pixel groups. The following data resumes at the
    # next input group, with the destination truncated to the preview stride.
    inserted = row[source:source+2] * (2 * (end_group-last_active_group))
    return (row[:source+2] + inserted + row[source+2:])[:len(row)]


def pair(word):
    """Return low and high fields in the order of the firmware output pointers."""
    return word & 0x3fff, (word >> 16) & 0x3fff


def start(mode90):
    value = 0x38 if mode90 else 6
    writes = [(8, value), (0, value)]
    if mode90:
        writes.append((0x200, 1))
    return writes + [(0x300, 1), (0x400, 1)]


def stop_request(active, mode90, flag_a4, byte_a6, old208):
    """Ordered writes only. The optional wait also depends on 074 bit 1."""
    if not active:
        return []
    writes = []
    if mode90:
        writes.append((0x208, (old208 & ~1) | int(bool(flag_a4))))
        if not flag_a4:
            writes.append((0x258, 0))
        writes.extend([(0x224, 9), (0x220, 9 << 16), (0x244, 0), (0x210, 1)])
    command = 1 | (byte_a6 & 255) << 8
    return writes + [(0x410, command), (0x310, command)]


def disable_prefix(mode90, byte_a6):
    writes = [(0x200, 0)] if mode90 else []
    if byte_a6:
        writes.extend([(0x310, 0), (0x410, 0)])
    return writes + [(0x300, 0), (0x400, 0)]


def parameter_mode(value, enabled):
    """Return ordered IIF0 writes and the firmware object's cached parameter."""
    if enabled and value <= 255:
        return [(0x470, 1), (0x474, value)], 0xA8, value
    return [(0x470, 0)], 0xAC, int(value > 63) + int(value > 127)


def mif_mode(mif, byte_c, byte_d, byte_e, halfword_10, halfword_12, old160):
    """Register effects of the native MIF2/MIF3 mode setter."""
    if mif not in (0, 1):
        raise ValueError("expected a MIF2 or MIF3 selector")
    mask = 1 | (0x3fff << 16)
    word160 = (old160 & ~mask) | (byte_e & 1) | ((halfword_10 & 0x3fff) << 16)
    return [(0x138, byte_c), (0x148, byte_d), (0x160, (old160 & ~1) | (byte_e & 1)),
            (0x160, word160), (0x144, halfword_12)]
