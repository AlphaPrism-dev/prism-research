# E3800001 - ILCE-6400 8.2.6.0 warm-boot image coverage, the boot loader's file table, and what a battery pull reloads

Date: 2026-12-14. Static analysis of one owner's ILCE-6400 2.00 (build 8.2.6.0) flash dump. No camera contact and no emulator run. The dump is not in this repository.

This record answers, for the ILCE-6400 8.2.6.0, which memory a warm-boot image (WBI) restore brings back and which images the boot loader loads again from flash. It extends [E0895](0895-ilce-6400-8260-power-switch-off-is-suspend-to-ram-with-ddr-self-refresh.md) (a battery pull unloaded WiFiSync; a power-switch OFF did not), [E0866](0866-ilce-7m3-404-slot2-card-reader-and-preload-loader-not-reached-after-resume.md) section 6 (ILCE-7M3 4.04: the body resumes Sony's factory snapshot), [E1908](1908-avcam-oril-resume-entry-and-boot-handshake.md) (liro.ko resume path on the 2.00 updater; its "Not established" list includes the `liro_suspend` save path), [E0043](0043-wbi-memory-and-recovered-logging-input.md) (WBI1 decoder), [E0413](0413-cxd90045-updater-mode-offline-analysis.md) section 3.3 (loader boot modes) and [E0415](0415-nflasha-boot-decode-and-full-emulation-roadmap.md) (EXBL loader in `nflashaB0`, load base `0xFE040000`). It was prompted by issue #1259 (RAM mod persistence on a ZV-1); nothing here was read from a ZV-1 file.

Labels: [C] confirmed by decompilation, disassembly or a byte read in the owner's files; [I] inference.

## Inputs

| Input                                             |       Size | SHA-256                                                            |
| ------------------------------------------------- | ---------: | ------------------------------------------------------------------ |
| `nflasha5` (WBI1 image)                           | 62,914,560 | `a4724f7d7b7691d6a8cabc61ae18de247c2a24dea8dffdbf134c553a952fbbe5` |
| `nflasha2` (`/setting`, FAT12)                    | 20,971,520 | `0fda0776355d4208d275c9ecbfdbe7f2a920d05259ac795c18fce9441013e84b` |
| `/setting/Backup.bin` (BK4, from that `nflasha2`) |  1,171,036 | `971ec5f215f213d17c07148220788ab1f8b831519990f4d8f29c23f201ef24e2` |
| `nflashaB0` (EXBL first-stage loader)             |  4,194,304 | `57165d99dfeb21973ca1fc69d3917af8d702812a1e92aa40f278acf5f466447c` |
| `/usr/kmod/liro.ko` (`nflasha15`)                 |     65,212 | `ca5fa9ecc990c2ceda755887563dcd2291fb49f56a4260d895818e7f6782f535` |

This `liro.ko` is the 8.2.6.0 file; E1908 read the 2.00 updater's (65,276 B, `72cb5700...`).

Tools: `tools.research.wbi_memory.parse_sections` for the WBI section table; `src/a6400/execution/backup_service.py` (`BK4PresetState.search_id`) for backup items; REA with the Ghidra 12.1.4 provider for `liro.ko` (ELF) and `nflashaB0` (raw ARM, file offset 0 at `0xFE040000`, the E0415 base); `mtools` to copy `Backup.bin` out of `nflasha2`. The 0x90-byte file records were first found with a byte search for the name `\av-cam.bin`; REA was then used to find and decompile their consumer.

## Short answer

1. [C] The WBI holds 623 (`0x26F`) sections, 145,256,448 (`0x8A87000`) expanded bytes, resume vector `0x00124B9C`. 550 sections (78.48 MiB) lie in Linux low memory (physical below `0x14000000`, the first `memrsv`), and 73 sections (60.04 MiB) lie at physical `0x20021000..0x24000000`, inside the `memrsv=704M@0x14000000` area and covering the `wbimem=0x3916000@0x20200000` window. No section lies in the second bank (`mem=256M@0x80000000`) or in `memrsv=242M@0x80e00000`.
2. [C] The av-cam RTOS image is not in the WBI. No section covers physical `0x035C6000..0x048C6000`, where the image lives (VA `0x635C6000`, E1908). The largest hole in the low-memory sections is VA `0x62E58000..0x648C6000` (26.43 MiB). Inside it only the logging root at physical `0x03085000..0x03585000` is saved, through a second mapping (VA `0xB5B80000..`, the E0043 logging root). The kernel text is saved (3.85 of 3.90 MiB of `vmlinux.bin` at `0x60108000`).
3. [C] The boot loader reads its file table from backup item `0x00FA0080` (9,216 B) in `/setting/Backup.bin`. `nflashaB0` function `0xFE04A9FE` reads item `0xFA0006 + 0x7A` (literal `0x00FA0006` at `0xFE04AD6C`), warns `CFG_W:RAMCFG size overflow` above `0x2400` bytes, and walks 0x90-byte records `{P, A, E, C, path[...]}`, the field names of its own log line `CFG:Parse file [P=0x%X:A=0x%X:E=0x%X:C=0x%X:%s]` (here: partition, start, end, flags). P is 3 for six records and 2 for `kemco.txt`. [I, high] P is the partition number: `nflasha3` holds `av-cam.bin`, `bonobo.bin`, `initrd.img`, `vmlinux.bin`, `sabin\idt_cam.bin` and `sabin\sa_dfdet.bin` [C], and `kemco.txt` is `/setting/kemco.txt` on `nflasha2` (E0413). The owner's table has seven records:

   | Path                  | Physical range           | Flags        |       In the WBI |
   | --------------------- | ------------------------ | ------------ | ---------------: |
   | `\sabin\idt_cam.bin`  | `0x20152000..0x20191FFF` | `0x05000000` |              0 B |
   | `\sabin\sa_dfdet.bin` | `0x20200000..0x2022FFFF` | `0x01000000` |              all |
   | `\bonobo.bin`         | `0x20114000..0x20144FFF` | `0x05000000` |              0 B |
   | `\av-cam.bin`         | `0x035C6000..0x048C5FFF` | `0x05000000` |              0 B |
   | `\kemco.txt`          | `0x00103000..0x00103FFF` | `0x01000000` |              all |
   | `\initrd.img`         | `0x00700000..0x00EFFFFF` | `0x01000000` |    5.65 of 8 MiB |
   | `\vmlinux.bin`        | `0x00108000..0x006FFFFF` | `0x81000000` | 4.83 of 5.97 MiB |

4. [C] A record is loaded when `(flags & mask & 0x0F000000) != 0`, its `0x00F00000` phase bits equal the mask's, and `0xFE048DF4()` returns 0; otherwise the loader logs `CFG:skip`. A record with bit 31 set also wakes CPU `(flags >> 28) & 7` at its start address (`CFG:Wake cpu`). The caller `0xFE047C08` passes mask `0x02000000` for loader boot mode 2 (`LDR_BOOT_MODE_HOT`), `0x04000000` for modes 10 (`WARM`), 11 (`SS`) and 12 (`BIS`, only when `0xFE049BFC` finds the WBI header string `prof`), and `0x01000000` for every other mode. Before that it runs `LDR:Load Image` (the WBI load) in mode 11 when `0xFE048DB2` returns 0 and in mode 12 when the `prof` check holds; otherwise, and always in mode 10, it logs `LDR:Skip Load Image`.
5. [C] So the three `0x05` records (av-cam, idt_cam, bonobo) are the only files loaded under mask `0x04000000`, and they are exactly the table's files that the WBI does not hold. Under mask `0x01000000` all seven load, including `vmlinux.bin`, `initrd.img` and `kemco.txt`: a cold boot.
6. [C] `liro.ko` 8.2.6.0 `liro_suspend` saves state only for a snapshot suspend. It calls the image's suspend vector (header `+0x18`) with `pm_get_state() == 4`. When the state is 4 it allocates two `vmalloc` buffers and copies the 0x344-byte service table at header `+0x14` `+0x24` and the `get_cp_start()` / `get_cp_size()` range into them (`[LIRO]: liro suspend (WBI)`). `liro_resume` copies both back only when `pm_get_state() == 4` and `pm_is_mem_alive() == 0` (`[LIRO]: liro resume (WBI)`), then frees both. It passes a flag (1 after that restore, else 0) to the image's resume vector (header `+0x1C`) through `thread_resume`. This closes the "`liro_suspend` save path" item that E1908 left open, for this build.
7. [I, high] Putting 1 to 6 together, a battery pull on this body restores three things. Linux and its processes come back from Sony's factory WBI. The three flag-`0x05` images (av-cam, idt_cam, bonobo) come back fresh from `nflasha3`. av-cam's data range and service table come back from the copies `liro_suspend` made when the factory image was taken (its `vmalloc` buffers are Linux memory, which the WBI holds). A patch made after boot to av-cam code or data is therefore lost, and so is any kernel module, process or tmpfs file added after boot (E0895: `/tmp_bt/mods` was gone after a 60 s battery pull). A power-switch OFF is a `mem` suspend with DRAM in self-refresh (E0895). `liro_suspend` saves nothing then, and `liro_resume` restores nothing, so av-cam memory is left as it was.

## Answers to the questions in issue #1259, for the ILCE-6400 8.2.6.0

- **Does a RAM modification survive suspend/resume and WBI restoration?** A normal power-switch OFF/ON, yes (E0895, physical). A WBI restoration, no (short answers 2, 5, 6 and 7).
- **Which memory regions are saved and restored together?** Short answer 1. Linux low memory is saved with gaps; the largest gap is the av-cam image. A 60 MiB block of reserved memory at `0x20021000..0x24000000` is also saved. The second DRAM bank is not saved.
- **Is there a way to detect AV image reloading?** On the RTOS side, av-cam's resume vector receives the flag from short answer 6. In Linux, `liro.ko` prints `[LIRO]: liro resume (WBI)` and the kernel prints `WARMBOOT` (E0866 section 6.1). A user-space mod sees a new `/proc/sys/kernel/random/boot_id` (E0794). The strongest check is the plainest: a mod that finds itself loaded was not through a WBI restore. A mod that needs to be back after one must be loaded again by something that runs after the resume.
- **A RAM-only workflow without stale references across power transitions.** [I] A hook into av-cam code made after boot is reverted by a WBI restore together with av-cam's data, so the hook and the state it relies on go away together. The risk is a hook whose other half lives outside av-cam memory and outside the WBI. For example, a branch into a buffer in the second DRAM bank would point at memory that the restore left stale or that another owner has reused. Not tested.

## Not established

- Which loader boot mode a battery pull, a power-switch ON after a `mem` suspend, and a crash restart each produce. E0866 saw a WBI resume after a battery pull on an ILCE-7M3; on this body the mode word comes from backup item `0x0051000F` (2, `HOT`, in the saved `Backup.bin`) and the loader's own `Pwr bootmode` code (`0xFE04E66A`), which was not decompiled.
- Whether mode 10 (`WARM`), with mask `0x04000000`, follows a `mem` suspend. If it does, the loader would load `av-cam.bin`, `idt_cam.bin` and `bonobo.bin` again after a power-switch OFF unless `0xFE048DF4` skips them. `0xFE048DF4` returns 1 (skip) when the RAM word behind backup item `0x00FA0033` (pointer `0x20021048` in the saved file) is 1 or 2, a loader global is not 6, and a flag at a loader structure `+0x24` is set. None of those values were traced, and no physical test with an av-cam patch across a power-switch OFF was run.
- The P field as a partition number is inferred from the file locations, not from the loader's read routine `0xFE04A924`, which was not decompiled. The meaning of flag bit 26 beyond the mask test is not established.
- The kernel's `pm_get_state` and `pm_is_mem_alive`: what sets state 4, and how DRAM loss is detected.
- Other bodies and builds. The ZV-1 2.01 in issue #1259 was not examined.

## Reproduction

```python
# Run from the repository root with the owner's partition images in A2, A5 and B0.
import struct, subprocess, sys
from tools.research.wbi_memory import parse_sections
from src.a6400.execution.backup_service import BK4PresetState

h, s = parse_sections(open(A5, 'rb').read())
def covered(a, b):
    return sum(max(0, min(b, x['physical'] + x['size']) - max(a, x['physical'])) for x in s)
subprocess.run(['mcopy', '-n', '-i', A2, '::/Backup.bin', 'Backup.bin'], check=True)
st = BK4PresetState(open('Backup.bin', 'rb').read())
table = st.read_unit(0x00FA0080)
for off in range(0, len(table) - 0x10, 0x90):
    part, start, end, flags = struct.unpack_from('<4I', table, off)
    if not (part or start or end or flags):
        break
    path = table[off + 16:off + 0x90].split(b'\0')[0].decode()
    print(path, hex(start), hex(end), hex(flags), covered(start, end + 1))
```

REA (Ghidra provider): open `liro.ko` and decompile `liro_suspend`, `liro_resume` and `thread_resume`. Open `nflashaB0` as `raw-binary`, `arm`, entry `0xFE040000`. Then decompile `0xFE047C08`, `0xFE04A9FE`, `0xFE048DF4`, `0xFE048DB2`, `0xFE049BFC` and `0xFE048D82`, and read the words at `0xFE04AD6C` (`0x00FA0006`), `0xFE048F6C` (`0x00FA0033`) and `0xFE049FD4` (`prof`).
