# a6700 address map

One canonical table for translating between ELF virtual addresses, file offsets
and Ghidra addresses on the ILCE-6700 (`sony-a6700`) artifacts. It replaces the
per-record restatements of slides in `A6700_SESSION_SETUP.md` section 2.3; when a
slide changes, change it here and update the test.

Source: `tools/research/a6700_address_map.py`.
Tests: `tests/test_a6700_address_map.py`.

## 1. Table

`[O]` means measured from the ELF headers, the loader record, or the live Ghidra
server; `[A]` means assumed from the project import convention. The Ghidra base
is the base reported by `get_metadata` / `list_open_programs` on 2026-11-30.

| Program | Kind | Ghidra project:port | Ghidra image base | ELF VA -> Ghidra | File offset -> Ghidra | Source |
| --- | --- | --- | --- | --- | --- | --- |
| `appFw.so` | elf64 | `a6700-appfw-full:8090` | `0x100000` | `+0x100000` | `+0x100000` (first LOAD) | [O] |
| `libObj.so` | elf64 | `a6700-headless:8089` | `0x100000` | `+0x100000` | `+0x100000` (first LOAD) | [O] |
| `.ko` modules, e.g. `dmm.ko` | elf64 ET_REL | `a6700-headless:8089` | `0x100000` | `+0x100028` for `.text`-relative offsets | `+0xFFFC0` | [O] |
| `im.elf` | elf64 | `a6700-headless:8089` | `0x400000` | `+0` | `+0x400000` | [O] |
| `cpapp-b.bin` | flat ARM32 | `a6700-headless:8089` | `0x108000` | identity (runtime VA) | `+0x108000` | [O] |
| `loader_spi.bin`, `mini_ldr.bin`, `DGU.bin_` | flat | `a6700-cp-loader:8092` | `0x0` | identity | `+0` | [O] |
| `vmlinux.bin` | raw kernel | `a6700-headless:8089` | `0x0` | raw offset | `+0` | [A] |
| `vmlinux-kallsyms.elf` | elf64 | `a6700-headless:8089` | `0xffffff8008080000` | `+0` | `+0xffffff800807fe40` | [O] |
| `av-cam-a6700-v2.elf` | elf64 ET_EXEC (run layout) | `a6700-headless:8089` | `0xffffffc001000000` | `+0` | `+0xffffffc000fff000` (PT_LOAD at file `0x1000`; flat `f` = `base + f`) | [O] |
| `av-cam-a6700.elf` | elf64 ET_EXEC (alternate) | `a6700-headless:8089` | `0xffffffc001000000` | `+0` | `+0xffffffc001000000` (PT_LOAD at file `0`; flat `f` = `base + 0x78 + f`) | [O] |

### How the slides were derived

- `.so` (`ET_DYN`): the read-only `PT_LOAD` has `p_offset = p_vaddr = 0`, and
  Ghidra imports the program at `0x100000`; the ELF-VA slide is therefore
  `0x100000`. `appFw.so`'s second (`RW`) `PT_LOAD` has
  `p_offset 0x4489aa0` / `p_vaddr 0x4499aa0` (a `0x10000` gap), so file offsets
  in that segment need `+0x110000`. The tool keeps both segments instead of
  applying one slide to the whole file.
- `.ko` (`ET_REL`): every section has `sh_addr = 0` and there is no `PT_LOAD`.
  Ghidra packs the `SHF_ALLOC` sections from the image base in section-header
  order: `.note.gnu.build-id` (file `0x40`, size `0x24`) is placed at
  `0x100000`, then 8-byte alignment puts `.text` (file `0x68`) at `0x100028`.
  So the slide for section-relative `.text` offsets is `0x100028`, and the
  file-offset slide is `0xFFFC0` (`0x100028 - 0x68`). This was checked against
  the Ghidra segment lists of `dmm.ko`, `icdt.ko`, `upm.ko`, `utimer.ko` and
  `backup.ko`.
- `im.elf` (`ET_EXEC`): linked at `0x400000`; Ghidra imports it at its linked
  base, so the ELF-VA slide is `0`. The first `PT_LOAD` maps file offset `0` to
  VA `0x400000`.
- `cpapp-b.bin`: flat image loaded at `0x108000`; file offset `0x66C4BC`
  becomes Ghidra/runtime `0x7744BC`.
- `vmlinux.bin`: raw decompressed kernel image imported at Ghidra base `0`, so
  Ghidra addresses are raw file offsets. The kernel VA is the raw offset plus
  `0x60108000` [A] (PA `0x00108000`, `PAGE_OFFSET 0x60000000`).
- `vmlinux-kallsyms.elf`: the only `PT_LOAD` starts at file offset `0x1c0` /
  VMA `0xffffff8008080000`; Ghidra imports it at that VMA, so the ELF-VA slide
  is `0` and the file-offset slide is `0xffffff800807fe40`. The shared headless
  server reported base `ffffff8008080000` for it on 2026-11-30, matching the ELF.
- `av-cam-a6700*.elf` (AArch64 ET_EXEC, `0xffffffc001000000` base): both wrap the
  flat run input `artifacts/a6700-boot/av-cam.bin` byte for byte (the runner loads
  the flat file at PA `0x401000000`, which is not the ELF link VA). `-v2` puts the
  flat image at PT_LOAD file offset `0x1000`, so flat `f` is Ghidra `base + f`;
  its entry `base + 0xa8` is the flat `0xa8` prologue. `-a6700` puts the 0x78-byte
  ELF header in the PT_LOAD, so flat `f` is `base + 0x78 + f`, its entry lands on
  a literal word, and the last 0x78 flat bytes are not mapped. Measured with live
  Ghidra reads on 2026-11-30 at flat `0x8` (`ORIL`) and `0x30c380`. Use the
  flat helpers (`ghidra_from_flat_offset`, `flat_offset_from_ghidra`) for the run
  input; `-v2` is the layout to use.

## 2. Tool usage

```sh
P=~/qemu-a6700-build/venv/bin/python

$P -m tools.research.a6700_address_map list
$P -m tools.research.a6700_address_map convert --program appFw.so \
    --from elf-va --value 0x176d090
# appFw.so: elf-va 0x176d090 -> ghidra 0x186d090

$P -m tools.research.a6700_address_map convert --program cpapp-b.bin \
    --from file-offset --value 0x66C4BC
# cpapp-b.bin: file-offset 0x66c4bc -> ghidra 0x7744bc

$P -m tools.research.a6700_address_map check
$P -m unittest tests.test_a6700_address_map -q
```

`check` re-derives every ELF slide (and every `PT_LOAD` tuple) from the files and
exits 1 on drift. A missing artifact is reported as `SKIP`, never as a pass. A
flat row cannot be re-derived from the file, so `check` verifies its size and
leaves the load base to the Ghidra memory block and loader evidence. The
CP-loader server currently listens on 8092; `run-headless-cp.sh` defaults to
8091, so confirm the port with `get_metadata` before scripting it.

In Python, `resolve(name)` accepts the table names plus any `.so`/`.ko` basename
found under `usr_full/lib` or `usr_full/kmod`; the four conversion helpers accept
either a `Program` or a name:

```python
from tools.research.a6700_address_map import ghidra_from_elf_va
ghidra_from_elf_va("appFw.so", 0x176D090)  # 0x186D090
```

## 3. Rule for records

State the convention in every record that quotes an address: `ELF VA`, `file
offset`, or `Ghidra`. For a `.ko`, also state that the number is a
section-relative `.text` offset (the `llvm-objdump`/`llvm-nm` convention), not a
link-time VA. Convert with the tool before comparing across `objdump`, Ghidra,
gdb or guest `/proc/<pid>/maps`; never infer the convention from the magnitude
of the number.

## 4. Known pitfalls

1. **Ghidra image base is not a slide.** For `ET_EXEC` the linked base is
   already in the VA (`im.elf` `0x402490` stays `0x402490`). For `ET_DYN` the
   base is the slide (`appFw.so` `0x176d090` becomes `0x186d090`).
2. **`appFw.so` does not use `+0x100028`.** Its `.text` slide is `+0x100000`.
   The `+0x100028` that appears in some notes is the `ET_REL` `.ko` rule
   (`icdt.ko` `.text` `0xf18` -> `0x100f40`), where the build-id note pushes
   `.text` to `base + 0x28`; it does not apply to a linked `.so`.
3. **`appFw.so` file offsets are not always ELF VAs.** The RW `PT_LOAD` has a
   `0x10000` gap: `.data` VA `0x4f20950` is file offset `0x4f10950`, which is
   Ghidra `0x5020950`.
4. **`cpapp-b.bin` is flat at `0x108000`, not `0`.** File offset `0x66C4BC`
   is Ghidra `0x7744BC`; `--base 0` scans and disassemblies will not match the
   shared program.
5. **`vmlinux.bin` raw offsets are not kernel VAs.** Raw Ghidra addresses are
   file offsets; kernel VA = raw + `0x60108000`. Compare `/proc/kallsyms` with
   `vmlinux-kallsyms.elf` (base `0xffffff8008080000`), not with the raw image.
6. **`ET_REL` ELF VAs are all zero.** A `.ko` "ELF VA" is only meaningful as a
   `.text`-relative offset; the tool refuses addresses outside `.text` rather
   than silently mapping `.rodata` through the `.text` slide.
7. **CP DRAM over PCIe uses the CP address, not CP + `0x108000` (2026-12-13, SOURCE ONLY).** The
   `+0x108000` offset is the `cpapp-b.bin` file-to-VA mapping (item 4). It is not a PCIe offset.
   Live reads of CP DRAM through the endpoint iATU window at PCIe address X return the same bytes as
   the 1 GiB RAM dump at CP address X: the 64 MiB fetches matched page for page. The helper scripts
   `artifacts/a6700-wifi-shell/cpfetch.sh` and `cpread.py` still add the offset and are wrong. Sources:
   `artifacts/a6700-boot/analysis/notes/wifi-shell-20261213/CP_DOC_CONTRADICTIONS.md` (A4) and
   `CP_FINDINGS.md` (items 27-28); record [E6700013](evidence/6700013-a6700-ap-pcie-root-complex-and-cp-endpoint-iatu-link-caps-bar2.md).
