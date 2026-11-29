# E2085 — Native preview and appearance preference diagnostics

E0771 identifies these three single-format S9R diagnostics.
The original writers, quiet checker paths and complete first
formatted handoffs are verified here. All three rows remain
`DECOMPILED` on `14eada64` and `49d459e9`.

| Tag | Writer | Checker | Saved field | Format | Checker label address |
| --- | ---: | ---: | --- | ---: | ---: |
| `disp_resolution` | `0x63bde580` | `0x63bd70a4` | u32 at `0x64407cec` | `0x63f7dda5` | `0x63f85ae4` |
| `uc_FaderStatus` | `0x63bddae0` | `0x63bd7c28` | u8 at `0x6440843c` | `0x63f7ecfe` | `0x63f86374` |
| `lv_reflect` | `0x63bdcd84` | `0x63bd8aac` | u32 at `0x64407ec8` | `0x63f80225` | `0x63f864e7` |

Membership checks the primary records at `0x645775d8`,
`0x64577888`, and `0x64577c08`. Their `+8` flag words are
1, 0, and 0 respectively. Their separate six-byte policy records
contain each ID followed by `00 00 01 00`. The marker 1 value
is supplied directly to each original checker as a fixture.

Each writer stores the unsigned input byte at record `+8`.
Fader writes one byte. Display Resolution and Live View each
zero-extend to a word. The Live View writer also zero-extends
the independent `+9` byte into `0x64407ecc`. The native writers
read bit 0 of the shared stock flag byte at `0x6433351a`. With
the stock bit clear they return 1. Their optional trace-enabled
paths are outside this replay. Every case runs all three writers
in alternating order on one private record and verifies the exact
stores, the flag reads and all other bytes.

Full marker 1 enables the typed comparison against the unsigned
request at `+8`. For Live View the replay deliberately changes
the second input between writer and checker. Neither the saved
companion word nor the second request byte is read by the checker.
Equality and alternate markers return the original saved-record
base quietly. Each mismatch restores the checker frame and tail-
branches to `0x6393ff0c` with caller LR intact. The verifier checks
the exact native format and label, both numeric operands, and
the complete NUL-terminated output and length at the first
consumer `0x6393f794`, before it executes. Both Fader operands
render as nonnegative decimal. For the word-backed tags, the
saved word renders as signed decimal and the request as
nonnegative decimal. Fixtures cover all 256 byte encodings
in matching, complementary and adjacent pairs, representative
alternate markers, and seven staged wider words for each
word-backed checker. The grades concern the local reports and
storage. UI labels, effect presentation and downstream display
behavior remain outside the verification.

The original compound gamma checker has report calls at
`0x63bda3d2` and `0x63bda3e8` with continuations. Its two
boolean-named diagnostics and pointer field stay held.
The sharpness checker can report before `ColorGradingSW`
(`0x63bda494`) and the STF Mode reporter precedes the STF Level
comparison (`0x63bda922`). E2020 already documents a terminal
`picture_effect` selector-mismatch handoff and the conditional
option paths on selector equality. The toy shade route can
follow an earlier report call. Those selector and shade rows
retain their grades. `sakuhinka` is the frame-count telemetry
format previously documented by E1800. No external table address
is dereferenced by this verifier.

Both original ILCE-6400 v2.00 extractions have 16,674,456 bytes
at base `0x635c6000`, SHA-256
`90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e`.
Each matching receipt records 7,320 native writer returns,
2,440 checker cases, 1,550 formatted stops and 890 quiet returns.
Receipt SHA-256
`2c4346a3e4b438c497ff7c531b16fb3541234c85e5cb9abd617a8b8d59cd936d`.

Use Capstone 5.0.7 and Unicorn 2.1.4 from the repository root.
Set `PACKET` to the scripts' directory, `IMAGE_A` and `IMAGE_B`
to independent stock extractions and `INDEX_DIR` to a fresh output.

```sh
python -m tools.research.avcam_indexer build "$IMAGE_A" --out "$INDEX_DIR"
python "$PACKET/membership.py" "$IMAGE_A" "$INDEX_DIR/avcam_map.sqlite" 14eada64 49d459e9
python "$PACKET/verify.py" "$IMAGE_A" > "$PACKET/receipt.json"
python "$PACKET/verify.py" "$IMAGE_B" > "$PACKET/receipt-repeat.json"
cmp "$PACKET/receipt.json" "$PACKET/receipt-repeat.json"
shasum -a 256 "$PACKET/receipt.json"
```

### verify.py

```python
"""Replay three local preview and appearance preference diagnostics on the identity-checked stock image."""
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
import sys

import unicorn as u
from unicorn import arm_const as arm

BASE = 0x635c6000
SHA = "90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e"
SAVED, SAVED_END = 0x64407cec, 0x6440843d
LOGGER, FORMATTED, CONSUMER = 0x6393ff0c, 0x6393ff30, 0x6393f794
LOCALE, INIT = 0x643aa2c0, 0x6455e6d4
CODE = (0x63bde000, 0x63bdd000, 0x63bdc000, 0x63bd7000, 0x63bd8000, 0x63be0000, 0x6393f000,
        0x63ab7000, 0x63ab8000, 0x63ab9000, 0x63abb000, 0x63abc000,
        0x63abd000, 0x63abe000, 0x63abf000, 0x63ac2000, 0x63ac4000, 0x635d9000)
DATA = (0x63e39000, 0x63e3a000, 0x63ed8000, 0x63f7d000, 0x63f7e000, 0x63f80000, 0x63f85000, 0x63f86000,
        0x643aa000, 0x6455e000, 0x64407000, 0x64408000, 0x645a6000, 0x64333000)
STACK, INPUT, END = 0x13000000, 0x13002000, 0x13003000
SP = STACK + 0x1f00
REGS = (arm.UC_ARM_REG_R0, arm.UC_ARM_REG_R1, arm.UC_ARM_REG_R2, arm.UC_ARM_REG_R3)


@dataclass(frozen=True)
class Setting:
    command_id: int
    tag: str
    label: str
    label_va: int
    format_va: int
    writer: int
    checker: int
    compare: int
    saved: int
    width: int


SETTINGS = (
    Setting(0x4033, "disp_resolution", "CheckSetDispResolution",
            0x63f85ae4, 0x63f7dda5, 0x63bde580, 0x63bd70a4, 0x63bd70b8, 0x64407cec, 4),
    Setting(0x4059, "uc_FaderStatus", "CheckSetFaderStatus",
            0x63f86374, 0x63f7ecfe, 0x63bddae0, 0x63bd7c28, 0x63bd7c3c, 0x6440843c, 1),
    Setting(0x4098, "lv_reflect", "CheckSetLiveviewDisplay",
            0x63f864e7, 0x63f80225, 0x63bdcd84, 0x63bd8aac, 0x63bd8ac0, 0x64407ec8, 4),
)


def signed(value, bits):
    return value - (1 << bits) if value & (1 << (bits-1)) else value


class Replay:
    def __init__(self, image):
        assert __debug__ and len(image) == 16674456 and sha256(image).hexdigest() == SHA
        self.image = image
        self.vm = vm = u.Uc(u.UC_ARCH_ARM, u.UC_MODE_THUMB)
        for page in CODE + DATA:
            perms = u.UC_PROT_READ
            if page in CODE:
                perms |= u.UC_PROT_EXEC
            if page in (LOCALE & ~4095, INIT & ~4095, SAVED & ~4095, (SAVED_END-1) & ~4095):
                perms |= u.UC_PROT_WRITE
            vm.mem_map(page, 4096, perms)
            vm.mem_write(page, self.original(page, 4096))
        vm.mem_map(STACK, 8192, u.UC_PROT_READ | u.UC_PROT_WRITE)
        vm.mem_map(INPUT, 4096, u.UC_PROT_READ)
        vm.mem_map(END, 4096, u.UC_PROT_READ | u.UC_PROT_EXEC)
        vm.hook_add(u.UC_HOOK_MEM_WRITE, self.write)
        vm.hook_add(u.UC_HOOK_MEM_READ, self.read, begin=SAVED, end=SAVED_END-1)
        vm.hook_add(u.UC_HOOK_MEM_READ, self.input_read, begin=INPUT+8, end=INPUT+9)
        vm.hook_add(u.UC_HOOK_MEM_READ, self.gate_read, begin=0x6433351a, end=0x6433351a)
        for addr in (LOGGER, FORMATTED, CONSUMER):
            vm.hook_add(u.UC_HOOK_CODE, self.stop, begin=addr, end=addr)
        assert int.from_bytes(self.original(0x645a6be0, 4), "little") == 0x643334e8
        assert self.original(0x6433351a, 1)[0] & 1 == 0
        for field in SETTINGS:
            for addr, text in ((field.label_va, field.label),
                               (field.format_va, f"FW: LiroSeq ParamCheckErr@%s[{field.tag}] cur:%d req:%d")):
                raw = text.encode("ascii") + b"\0"
                assert self.original(addr, len(raw)) == raw

    def original(self, address, length):
        return self.image[address-BASE:address-BASE+length]

    def write(self, vm, kind, addr, size, value, _):
        if SAVED <= addr < addr+size <= SAVED_END:
            self.stores.append((addr, size, value))
        else:
            assert any(a <= addr < addr+size <= b for a, b in (
                (STACK, SP), (LOCALE, LOCALE+54), (INIT, INIT+8)))

    def read(self, vm, kind, addr, size, value, _):
        self.reads.append((addr, size))

    def input_read(self, vm, kind, addr, size, value, _):
        self.input_reads.append((addr, size))

    def gate_read(self, vm, kind, addr, size, value, _):
        self.gate_reads.append((addr, size))

    def stop(self, vm, pc, size, _):
        if pc == LOGGER:
            self.calls.append(tuple(vm.reg_read(r) for r in REGS))
            assert vm.reg_read(arm.UC_ARM_REG_LR) == END|1
        elif pc == FORMATTED:
            self.length = vm.reg_read(REGS[0])
            self.buffer = vm.reg_read(arm.UC_ARM_REG_SP)
            self.text = bytes(vm.mem_read(self.buffer, 129))
        else:
            assert pc == CONSUMER and vm.reg_read(arm.UC_ARM_REG_SP) == self.buffer
            assert tuple(vm.reg_read(r) for r in REGS[:3]) == (1, self.buffer, min(128, self.length))
            assert vm.mem_read(self.buffer, 129) == self.text
            vm.emu_stop()

    def run(self, field, old, new, marker, staged=None):
        vm = self.vm
        for addr, size in ((LOCALE, 54), (INIT, 8)):
            vm.mem_write(addr, self.original(addr, size))
        vm.mem_write(STACK, b"\xa5"*8192)
        start = SAVED-4
        record = bytearray((0x47 + i*13) & 255 for i in range(SAVED_END-start+4))
        vm.mem_write(start, bytes(record))
        self.reads, self.stores, self.calls, self.gate_reads, self.input_reads = [], [], [], [], []
        self.text = self.buffer = self.length = None
        stores = []
        gate_count = 0
        offset = field.saved-start
        order = SETTINGS if old % 2 == 0 else tuple(reversed(SETTINGS))
        for index, setting in enumerate(order):
            value = old if setting == field else (old+(index+1)*37)&255
            companion = value ^ 0x95
            vm.mem_write(INPUT+8, bytes([value, companion]))
            vm.reg_write(REGS[0], INPUT)
            vm.reg_write(arm.UC_ARM_REG_SP, SP)
            vm.reg_write(arm.UC_ARM_REG_LR, END|1)
            vm.emu_start(setting.writer|1, END, count=64)
            assert vm.reg_read(arm.UC_ARM_REG_PC) == END and vm.reg_read(REGS[0]) == 1
            assert vm.reg_read(arm.UC_ARM_REG_SP) == SP and not self.calls and not self.reads
            stores.append((setting.saved, setting.width, value))
            if setting.tag == "lv_reflect":
                address = setting.saved+4
                stores.append((address, 4, companion))
                at = address-start
                record[at:at+4] = companion.to_bytes(4, "little")
            assert self.stores == stores
            gate_count += 1
            assert self.gate_reads == [(0x6433351a, 1)] * gate_count
            at = setting.saved-start
            record[at:at+setting.width] = value.to_bytes(setting.width, "little")
            assert vm.mem_read(start, len(record)) == record
        if staged is not None:
            assert field.width == 4 and new == staged & 255
            record[offset:offset+4] = staged.to_bytes(4, "little")
            vm.mem_write(field.saved, staged.to_bytes(4, "little"))
        # A deliberately different +9 request leaves the comparison oracle unchanged.
        vm.mem_write(INPUT+8, bytes([new, (old ^ 0x95) ^ 0xff]))
        vm.reg_write(REGS[0], INPUT)
        vm.reg_write(REGS[1], marker)
        vm.reg_write(arm.UC_ARM_REG_LR, END|1)
        self.input_reads.clear()
        vm.emu_start(field.checker|1, END, count=48000)
        assert self.input_reads == ([(INPUT+8, 1)] if marker == 1 else [])
        assert vm.mem_read(start, len(record)) == record
        assert self.stores == stores
        assert self.gate_reads == [(0x6433351a, 1)] * gate_count
        assert self.reads == ([(field.saved, field.width)] if marker == 1 else [])
        assert all(vm.mem_read(addr, 32) == b"\xa5"*32 for addr in (STACK, SP))
        lhs = old if staged is None else staged
        if marker != 1 or lhs == new:
            assert vm.reg_read(arm.UC_ARM_REG_PC) == END and vm.reg_read(REGS[0]) == 0x64407c40
            assert vm.reg_read(arm.UC_ARM_REG_SP) == SP and not self.calls and self.text is None
            return ""
        lhs = signed(lhs, 4*8)
        rhs = new
        assert self.calls == [(field.format_va, field.label_va, lhs&0xffffffff, rhs&0xffffffff)]
        expected = f"FW: LiroSeq ParamCheckErr@{field.label}[{field.tag}] cur:{lhs} req:{rhs}"
        assert vm.reg_read(arm.UC_ARM_REG_PC) == CONSUMER
        assert self.length == len(expected) and self.text == expected.encode().ljust(129, b"\0")
        return expected


def verify(image):
    replay = Replay(image)
    counts = {}
    digest = sha256()
    for field in SETTINGS:
        results = []
        for value in range(256):
            results.append(replay.run(field, value, value, 1))
            results.append(replay.run(field, value, value^255, 1))
            results.append(replay.run(field, value, (value+1)%256, 1))
        for marker in (0,2,255,0x101,0x10001,0xffffffff):
            for value in (0,1,127,128,254,255):
                results.append(replay.run(field, value, value^255, marker))
        if field.width == 4:
            for wide in (0x100,0x1ff,0x10000,0x7fffffff,0x80000000,0xffffff00,0xffffffff):
                for marker in (1,0x101):
                    results.append(replay.run(field, wide&255, wide&255, marker, staged=wide))
        digest.update(json.dumps(results).encode())
        counts[field.tag] = [len(results), sum(map(bool,results)), results.count("")]
    return {"image_sha256":SHA, "counts":counts, "cases":sum(v[0] for v in counts.values()),
            "formatted":sum(v[1] for v in counts.values()), "quiet_returns":sum(v[2] for v in counts.values()),
            "result_sha256":digest.hexdigest()}


if __name__ == "__main__":
    print(json.dumps(verify(Path(sys.argv[1]).read_bytes()), indent=2))
```

### membership.py

```python
"""Check canonical tags, original command entries, typed accesses and format ownership."""
from pathlib import Path
from hashlib import sha256
import json
import sqlite3
from struct import unpack_from, pack
import subprocess
import sys
from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB
from verify import BASE, LOGGER, SAVED, SETTINGS, SHA


def verify(image_path, index, refs):
    image = Path(image_path).read_bytes()
    assert __debug__ and sha256(image).hexdigest() == SHA and len(image) == 16674456
    decoder = Cs(CS_ARCH_ARM, CS_MODE_THUMB)

    def insn(address):
        op = next(decoder.disasm(image[address-BASE:address-BASE+4], address))
        return op.mnemonic, op.op_str

    def literal(load, register):
        op, args = insn(load)
        assert op == "ldr" and args.startswith(f"{register}, [pc, #")
        immediate = int(args.split("#")[1][:-1], 0)
        off = ((load+4)&~3) + immediate - BASE
        return int.from_bytes(image[off:off+4], "little")

    def pointer(load, add, register):
        assert insn(add) == ("add", f"{register}, pc")
        return (literal(load, register)+add+4) & 0xffffffff

    with sqlite3.connect(Path(index).resolve().as_uri()+"?mode=ro&immutable=1", uri=True) as db:
        assert db.execute("SELECT value FROM meta WHERE key='image_sha256'").fetchone() == (SHA,)
        assert pointer(0x63be0c7c, 0x63be0c7e, "r0") == 0x64407c40
        assert insn(0x63be0c80) == ("bx", "lr")
        for field in SETTINGS:
            assert db.execute("SELECT handler,checker FROM command WHERE command_id=?", (field.command_id,)).fetchone() == (field.writer|1, field.checker|1)
            assert db.execute("SELECT string_va FROM string_tag WHERE tag=?", (field.tag,)).fetchall() == [(field.format_va,)]
            site, writer = field.compare, field.writer
            delta = field.saved-0x64407c40
            if field.tag == "lv_reflect":
                assert pointer(writer+4, writer+12, "r4") == 0x64407c40
                assert pointer(writer+2, writer+8, "r3") + literal(writer+14, "r0") == 0x645a6be0
                assert insn(writer+6) == ("ldrb", "r1, [r0, #8]")
                assert insn(writer+10) == ("ldrb", "r2, [r0, #9]")
                assert insn(writer+16) == ("str.w", "r1, [r4, #0x288]")
                assert insn(writer+20) == ("str.w", "r2, [r4, #0x28c]")
                assert insn(writer+34) == ("beq", f"#{writer+44:#x}")
                assert insn(writer+44) == ("movs", "r0, #1")
                assert insn(writer+46) == ("pop", "{r4, pc}")
            else:
                assert pointer(writer+8, writer+14, "r3") + literal(writer+16, "r2") == 0x645a6be0
                assert pointer(writer, writer+4, "r2") == 0x64407c40
                assert insn(writer+6) == ("ldrb", "r1, [r0, #8]")
                assert insn(writer+10) == ("str.w" if field.width == 4 else "strb.w", f"r1, [r2, #{delta:#x}]")
                assert insn(writer+20) == ("ldrb.w", "r3, [r3, #0x32]")
                assert insn(writer+24) == ("tst.w", "r3, #1")
                assert insn(writer+28) == ("beq", f"#{writer+38:#x}")
                assert insn(writer+38) == ("movs", "r0, #1")
                assert insn(writer+40) == ("pop", "{r3, pc}")
            assert insn(field.checker+6) == ("bl", "#0x63be0c7c")
            assert insn(field.checker+10) == ("cmp", "r5, #1")
            assert insn(site-6) == ("ldr.w" if field.width == 4 else "ldrb.w", f"r2, [r0, #{delta:#x}]")
            assert insn(site-8) == ("bne", f"#{site+20:#x}")
            assert insn(site-2) == ("ldrb", "r3, [r4, #8]")
            assert insn(site) == ("cmp", "r2, r3")
            assert insn(site+2) == ("beq", f"#{site+20:#x}")
            assert pointer(site+4, site+8, "r0") == field.format_va
            assert pointer(site+6, site+10, "r1") == field.label_va
            assert insn(site+16) == ("b.w", f"#{LOGGER:#x}")
            refs_in_index = db.execute("SELECT function_va,site_va FROM string_ref WHERE string_va=?", (field.format_va,)).fetchall()
            assert refs_in_index == [(field.checker,site+8)]
    rows = (
        (0x4033, 0x645775d8, 0x63bde581, 1, 0x63bd70a5),
        (0x4059, 0x64577888, 0x63bddae1, 0, 0x63bd7c29),
        (0x4098, 0x64577c08, 0x63bdcd85, 0, 0x63bd8aad),
    )
    for cid, address, writer, flag, checker in rows:
        assert unpack_from("<4I", image, address-BASE) == (cid, writer, flag, checker)
        offset = 0x63f8683e + 6*(cid-0x4000)-BASE
        assert image[offset:offset+6] == pack("<HBBBB", cid, 0, 0, 1, 0)
    for pc in (0x63bda3d2,0x63bda3e8,0x63bda494,0x63bda922):
        assert insn(pc) == ("bl", f"#{LOGGER:#x}")
    for ref in refs:
        path = "docs/avcam-map/shards/S9R_residue.json"
        rows = json.loads(subprocess.check_output(["git","show",f"{ref}:{path}"]))["items"]["tags"]
        selected = [(r["tag"], r["state"], r["strings"]) for r in rows if r["tag"] in {f.tag for f in SETTINGS}]
        assert sorted(selected) == sorted((f.tag, "DECOMPILED", 1) for f in SETTINGS)
    return {"prior_revisions":refs, "tags":[f.tag for f in SETTINGS]}


if __name__ == "__main__":
    print(json.dumps(verify(sys.argv[1], sys.argv[2], sys.argv[3:] or ["14eada64", "49d459e9"]), indent=2))
```
