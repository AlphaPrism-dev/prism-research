# E2187 — Color LUT parameter comparison and cache updates

E0505 identifies three `CC: LutMode Change` formats in the stock ILCE-6400 v2.00 color pipeline. The change comparator is an exact 744-byte index entry at `0x63ad0520`. Three direct calls from `0x63ad0fc8` pass the two record pointers in r0 and r1. E0505 describes the comparator statically, and E1788 uses its address as an upper bound for a different function. Neither study awarded it a function grade. The new replay starts at the original comparator and measures its return, cache writes and first-report arguments on prepared records.

## Selecting and updating a cache record

The input record at [r0] supplies the incoming values. A second descriptor at [r0+4] supplies a stream byte. In the tested domain the stream is 0 or 1. If input byte +1 equals one, the comparator reads the bank byte at input +0x108. Otherwise it selects bank zero. Let k = 2 × bank + stream, using bank 0 or 1. The cache base comes from [r1+0x10], and the current LUT mode is byte +4 of the record at [r1+0xc].

| Incoming byte | Cache offset | Behavior on a difference |
| --- | --- | --- |
| +0x28 | 0x5a + k | Save and mark changed. |
| +0x29 (level) | 0x56 + k | Always save. Mark changed if all three high bits of the current LUT mode are clear. |
| +0x37 | 0x5e + k | Save and mark changed. |
| +0x30 through +0x36 | 0x3a + 7k through 0x40 + 7k | Compare in order. A difference anywhere rewrites all seven bytes in ascending order and marks changed. |
| Current LUT mode | 0x36 + k | A different value other than 0xff selects a change. On the quiet path this writes the new value. |

A second comparison reads the byte at +0x504 of the record pointed to by input +0xfc. If it differs from cache +0x6bc, the comparator saves the new byte and copies the stream's bank-zero fields to its bank-one slots, including the seven adjustment bytes and the LUT mode. The replay verifies all eleven copied bytes in order. With input byte +1 equal to zero, a sync change to a nonzero value also marks the result changed.

The return is one when a qualifying change was observed, the stream equals one, input byte +1 is nonzero, or the linked flag byte at `0x643b63a4` is nonzero. Otherwise it is zero. The fixtures distinguish a level that was saved without affecting the decision, mode 0xff suppressing the mode change, an existing bank-one record overwritten by the bank-zero mirror, and a forced return with no cache writes.

## Optional report and grade

When input byte +3 is nonzero and the LUT mode changes to a value other than 0xff, the path chooses a format using the stream descriptor. Category 2 and stream 1 select SA. Category 2 and stream 0 select CAP. The other tested categories select MOV/MON. At the original formatter call r0 is the exact stock format address, r1 is the new mode and r2 is the old cached mode. Each report fixture stops immediately before that call. The quiet fixtures run through the stock sync accessor and the comparator's original return. Report output, later mode-report continuations, and enabled sync and role reports remain open. These results support a first DECOMPILED grade for the comparator.

## Reproduction

Use Python with Unicorn 2.1.4 and the Capstone 5.0.9 distribution. Both independent 16,674,456-byte ILCE-6400 v2.00 extractions have SHA-256 `90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e` and image base `0x635c6000`. Save the scripts under `PACKET` and supply the corrected 58,144-row SQLite index as `AVCAM_INDEX`.

```sh
python -B "$PACKET/verify.py" "$IMAGE_A" > receipt.json
python -B "$PACKET/verify.py" "$IMAGE_B" > receipt-repeat.json
cmp receipt.json receipt-repeat.json
PYTHONPATH=. python -B "$PACKET/membership.py" "$IMAGE_A" "$AVCAM_INDEX" 75337506 da108d66
PYTHONPATH=. python -B "$PACKET/membership.py" "$IMAGE_B" "$AVCAM_INDEX" 75337506 da108d66
```

Each extraction reproduces 984 full returns and 72 first-report stops (12 SA, 12 CAP and 48 MOV/MON), with 6,232 ordered cache byte writes and 1,176 original sync accessor calls across the fixtures. The write callback uses the E0657 correction for stale Unicorn ITSTATE. A second replay disables memory callbacks and independently verifies every final cache page, stop, getter call and return. The matching receipt SHA-256 is `77d34376473f77b3b858cf323714a6fdb24b86e0fb417dc2489e332a4c1652e1`.

### verify.py

```python
"""Replay the stock CC LUT comparison on private input and cache records."""
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
from struct import pack
import sys

import unicorn as u
from unicorn import arm_const as arm

BASE = 0x635c6000
ENTRY, END = 0x63ad0520, 0x63ad07e8
GET, LOG_CALL = 0x63d25fca, 0x63ad06b6
SLOT, FORCE = 0x645a4d08, 0x643b63a4
FORMATS = {
    "SA": (0x63f6b63a, "CC: LutMode Change SA %02X <- %02X"),
    "CAP": (0x63f6b65d, "CC: LutMode Change CAP %02X <- %02X"),
    "MOV/MON": (0x63f6b681, "CC: LutMode Change MOV/MON %02X <- %02X"),
}
ORIL = "90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e"
PAGE = 0x1000
LINK, SOURCE, MODE, TABLE, TUNE, CACHE, SYNC, STACK, RETURN = (
    0x26000000 + PAGE * i for i in range(9)
)
SP = STACK + 0x800
REG = [getattr(arm, f"UC_ARM_REG_R{i}") for i in range(13)]


def stock(path):
    data = Path(path).read_bytes()
    assert __debug__ and len(data) == 16_674_456 and sha256(data).hexdigest() == ORIL
    return data


def fixtures():
    # Each of the seven per-axis differences both alone and in combination.
    for bank, stream, mask in product((0, 1), (0, 1), range(128)):
        yield (1, bank, stream, 0, 0x20, mask, 0, 0, 0, 0)
    # Isolate and combine three scalar fields and the mode byte. Include 0xff.
    for field_mask, mode, stream, role in product(range(16), (2, 0x21, 0x62, 0xff), (0, 1), (0, 1)):
        yield (role, 1, stream, field_mask, mode, 0, 0, 0, 0, 0)
    # Sync stay/change, old/new zero/nonzero, force byte and capture metadata.
    for role, bank, stream, old_sync, new_sync, force in product(
        (0, 1, 2), (0, 1), (0, 1), (0, 1, 7), (0, 1, 7), (0, 3)
    ):
        yield (role, bank, stream, 0, 0x21, 0, old_sync, new_sync, force, 0)
    # Stop before the first optional formatter, exercising each of its formats.
    for role, stream, category, lut, axes in product((0, 1), (0, 1), (1, 2, 3), (2, 0x21, 0x62), (0, 127)):
        yield (role, 1, stream, 15, lut, axes, 0, 0, 0, category)


def verify(image, audit):
    vm = u.Uc(u.UC_ARCH_ARM, u.UC_MODE_THUMB)
    for va, perm in ((ENTRY, 5), (GET, 5), (SLOT, 1), (FORCE, 1)):
        page = va & -PAGE
        vm.mem_map(page, PAGE, perm)
        vm.mem_write(page, image[page-BASE:page-BASE+PAGE])
    for va in (LINK, SOURCE, MODE, TABLE, TUNE, SYNC):
        vm.mem_map(va, PAGE, u.UC_PROT_READ)
    for va in (CACHE, STACK):
        vm.mem_map(va, PAGE, u.UC_PROT_READ | u.UC_PROT_WRITE)
    vm.mem_map(RETURN, PAGE, u.UC_PROT_READ | u.UC_PROT_EXEC)
    vm.mem_write(LINK, pack("<II", SOURCE, MODE))
    vm.mem_write(TABLE+0xc, pack("<II", TUNE, CACHE))
    vm.mem_write(SOURCE+0xfc, pack("<I", SYNC))
    for address, label in FORMATS.values():
        assert image[address-BASE:address-BASE+len(label)+1] == label.encode() + b"\0"
    salt = bytes((17 * i + 51) % 256 for i in range(PAGE))
    saved = list(range(0x12340204, 0x1234020c))
    writes, calls, stops = [], [], []

    def instruction(cpu, address, size, user):
        if address in (RETURN, LOG_CALL):
            stops.append(address)
            cpu.emu_stop()
            return
        assert ENTRY <= address < END or GET <= address < GET+6, hex(address)
        if address == GET:
            assert cpu.reg_read(REG[0]) == SYNC
            calls.append(cpu.reg_read(arm.UC_ARM_REG_LR) & ~1)

    def watch_write(cpu, access, address, size, value, user):
        # E0657 documents stale ITSTATE in Unicorn 2.1.4 memory callbacks.
        state = cpu.reg_read(arm.UC_ARM_REG_CPSR)
        if state & 0x0600fc00:
            cpu.reg_write(arm.UC_ARM_REG_CPSR, state & ~0x0600fc00)
        if CACHE <= address < CACHE+PAGE:
            assert size == 1
            writes.append((address-CACHE, value))
        else:
            assert SP-0x40 <= address and address+size <= SP

    vm.hook_add(u.UC_HOOK_CODE, instruction)
    if audit:
        vm.hook_add(u.UC_HOOK_MEM_WRITE, watch_write)
    results = {"native_returns": 0, "formatter_stops": dict.fromkeys(FORMATS, 0),
               "cache_byte_stores": 0, "getter_calls": 0}
    transcript = sha256()
    for case in fixtures():
        role, bank, stream, fields, lut, axes, old_sync, new_sync, force, category = case
        lane = 2 * (bank if role == 1 else 0) + stream
        expected = bytearray(salt)
        source = bytes((13 * i + 37 + lane) % 256 for i in range(8))
        scalar_fields = ((0x5a, 0x28, 29), (0x56, 0x29, 7), (0x5e, 0x37, source[7]))
        for i, (offset, in_offset, new) in enumerate(scalar_fields):
            expected[offset+lane] = new ^ ((fields >> i) & 1)
            vm.mem_write(SOURCE+in_offset, bytes([new]))
        for i in range(7):
            expected[0x3a+7*lane+i] = source[i] ^ ((axes >> i) & 1)
        old_lut = lut ^ ((fields >> 3) & 1)
        expected[0x36+lane] = old_lut
        expected[0x6bc] = old_sync
        vm.mem_write(CACHE, bytes(expected))
        vm.mem_write(SOURCE+0x30, source)
        for address, byte in ((SOURCE+1,role), (SOURCE+3,int(bool(category))), (SOURCE+0x108,bank),
                              (MODE+3,category), (MODE+6,stream), (TUNE+4,lut),
                              (SYNC+0x504,new_sync), (FORCE,force)):
            vm.mem_write(address, bytes([byte]))
        ordered = []

        def store(offset, byte):
            expected[offset] = byte
            ordered.append((offset, byte))

        changed = False
        for i, (offset, _, new) in enumerate(scalar_fields):
            if expected[offset+lane] != new:
                store(offset+lane, new)
                changed |= (i != 1 or (lut & 0xe0) == 0)
        if axes:
            for i in range(7):
                store(0x3a+7*lane+i, source[i])
            changed = True
        report = category and lut != old_lut and lut != 0xff
        child_returns = []
        if not report:
            if lut != old_lut and lut != 0xff:
                store(0x36+lane, lut)
                changed = True
            child_returns.append(0x63ad06d6)
            if old_sync != new_sync:
                assert not category
                store(0x6bc, new_sync)
                child_returns.append(0x63ad0702)
                if role == 0:
                    child_returns.append(0x63ad0714)
                    changed |= bool(new_sync)
                for src in (0x5a, 0x56, 0x5e):
                    store(src+2+stream, expected[src+stream])
                for i in range(7):
                    store(0x48+7*stream+i, expected[0x3a+7*stream+i])
                store(0x38+stream, expected[0x36+stream])
        writes.clear()
        stops.clear()
        calls.clear()
        for reg, value in zip(REG[4:12], saved):
            vm.reg_write(reg, value)
        vm.reg_write(REG[0], LINK)
        vm.reg_write(REG[1], TABLE)
        vm.reg_write(arm.UC_ARM_REG_SP, SP)
        vm.reg_write(arm.UC_ARM_REG_LR, RETURN | 1)
        vm.emu_start(ENTRY | 1, 0, count=650)
        assert not audit or writes == ordered, case
        assert bytes(vm.mem_read(CACHE, PAGE)) == expected, case
        assert calls == child_returns, case
        results["cache_byte_stores"] += len(ordered)
        results["getter_calls"] += len(calls)
        if report:
            label = ("SA" if stream else "CAP") if category == 2 else "MOV/MON"
            assert stops == [LOG_CALL]
            observed = [vm.reg_read(r) for r in REG[:3]]
            assert observed == [FORMATS[label][0], lut, old_lut], case
            results["formatter_stops"][label] += 1
        else:
            observed = vm.reg_read(REG[0])
            assert stops == [RETURN] and observed == int(changed or stream == 1 or role != 0 or bool(force)), case
            assert vm.reg_read(arm.UC_ARM_REG_SP) == SP
            assert [vm.reg_read(r) for r in REG[4:12]] == saved
            results["native_returns"] += 1
        transcript.update(repr((case, ordered, calls, stops, observed)).encode())
        transcript.update(expected)
    return dict(results, image_sha256=ORIL, transcript_sha256=transcript.hexdigest())


if __name__ == "__main__":
    image = stock(sys.argv[1])
    audited = verify(image, True)
    assert verify(image, False) == audited
    print(json.dumps(audited, sort_keys=True, indent=2))
```

### membership.py

```python
"""Verify the original CC label loads, caller membership and credit history."""
import json
from pathlib import Path
import sqlite3
from struct import unpack_from
import subprocess
import sys

from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB
from tools.research import avcam_shards
from verify import BASE, ENTRY, FORMATS, GET, LOG_CALL, ORIL, SLOT, FORCE, stock

REFS = ("75337506", "da108d66")
MENTIONS = {
    "docs/evidence/0505-av-cam-cc-3dlut-and-ec-gamma-pipeline.md",
    "docs/evidence/1788-avcam-color-lut-and-gamma-inverse.md",
}
OWNER = 0x63ad0fc8


def verify(image, index, refs):
    dec = Cs(CS_ARCH_ARM, CS_MODE_THUMB)

    def op(pc):
        ins, = dec.disasm(image[pc-BASE:pc-BASE+4], pc, count=1)
        return ins.mnemonic, ins.op_str

    def word(pc):
        return unpack_from("<I", image, pc-BASE)[0]

    with sqlite3.connect(Path(index).resolve().as_uri()+"?mode=ro&immutable=1", uri=True) as db:
        signals = avcam_shards._signals(db)
        assert signals["meta"]["image_sha256"] == ORIL and len(signals["functions"]) == 58144
        assigned = avcam_shards._propagate(avcam_shards._own_domains(signals), signals)
        assert assigned.get(ENTRY, "9R") == "9R"
        assert db.execute("select size,region,origins from function where va=?", (ENTRY,)).fetchall() == [(744,"code","prologue")]
        assert not db.execute("select va from function where va=?", (GET,)).fetchall()
        sites = (0x63ad1090, 0x63ad1108, 0x63ad1132)
        assert db.execute("select site_va,caller_va,kind from call_edge where callee_va=? order by site_va",
                          (ENTRY,)).fetchall() == [(pc, OWNER, "bl") for pc in sites]
        for pc in sites:
            assert op(pc-4) == ("mov", "r0, r5") and op(pc-2) == ("mov", "r1, r4")
            assert op(pc) == ("bl", f"#{ENTRY:#x}")
    for (label, (va, name)), pc, literal in zip(FORMATS.items(), (0x63ad06a4,0x63ad06aa,0x63ad06b0),
                                                (0x63ad07ec,0x63ad07f0,0x63ad07f4)):
        offset = literal - ((pc+4) & ~3)
        assert op(pc) == ("ldr", f"r0, [pc, #{offset:#x}]") and op(pc+2) == ("add","r0, pc")
        assert (word(literal)+pc+6) & 0xffffffff == va, label
        assert image[va-BASE:va-BASE+len(name)+1] == name.encode()+b"\0"
    assert op(LOG_CALL) == ("bl", "#0x6393ff0c") and op(GET) == ("ldrb.w", "r0, [r0, #0x504]")
    assert op(GET+4) == ("bx", "lr")
    assert ((word(0x63ad07e8)+0x63ad0538+word(0x63ad0804)) & 0xffffffff) == SLOT
    assert word(SLOT)+0x44 == FORCE
    for ref in refs:
        for ledger in ("leaf-functions", "setting-functions"):
            blob = subprocess.check_output(["git","show",f"{ref}:docs/avcam-map/{ledger}.jsonl"], text=True)
            assert all(int(str(r["va"]), 0) != ENTRY for r in map(json.loads, blob.splitlines()))
        result = subprocess.run(["git","grep","-ilE","(^|[^0-9a-f])(0x)?63ad0520([^0-9a-f]|$)",ref,"--",
                                 "docs/evidence","docs/map/sources","docs/avcam-map/shards"], capture_output=True,text=True)
        assert result.returncode == 0 and not result.stderr
        assert {line.split(":", 1)[1] for line in result.stdout.splitlines()} == MENTIONS
    print(json.dumps(dict(image=ORIL, entry=hex(ENTRY), preceding_evidence=sorted(MENTIONS), refs=refs),sort_keys=True))


if __name__ == "__main__":
    verify(stock(sys.argv[1]), sys.argv[2], sys.argv[3:] or REFS)
```
