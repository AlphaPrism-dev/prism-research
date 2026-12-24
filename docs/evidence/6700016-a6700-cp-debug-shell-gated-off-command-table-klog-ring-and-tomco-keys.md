# E6700016 - CP debug facilities of the ILCE-6700: a TOPPERS/SOLID-style shell (prompt `TOPPERS>`) exists in cpapp-b.bin and its command table sits at 0x011C709C, but it never starts on the camera because `console_enable=N` (tomco.txt) leaves the boot gate at 0; output goes to the klog ring at 0x000E0000 that the AP reads as /proc/klog

**Date:** 2026-12-13 · **Round:** E6700016 · **Type:** static firmware decode and live RAM read (offline); no write to the camera, no UART access, no run.

Labels: [O] observed in a raw dump, firmware file or static decode (path given), [I] inferred, [U] unknown, [O-neg] searched and absent.

Source notes: `artifacts/a6700-boot/analysis/notes/wifi-shell-20261213/cp_cmd_channel.md` (sections 1 to 4, tomco.txt), `CP_FINDINGS.md` (sections 7 and 8), `AP_FINDINGS.md` (section 9 for /proc/klog), `CP_DOC_CONTRADICTIONS.md` (D2, shell gate).

## 1 Inputs

| Input | Path (relative to prism-research) | Identity |
|---|---|---|
| CP firmware | `artifacts/a6700-boot/cp-fw/cpapp-b.bin` | 17,892,024 B, sha256 61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559 |
| CP RAM by CP VA | `artifacts/dumps/a6700-ram-20261213/cp_ram_va0_1GiB.bin` | sha256 4ac3e3d37b66b2a993a46c2fc903ad479b099421c7446c9dac5de1e57e888a37 |
| Second-image snapshots | `artifacts/dumps/a6700-hwinv-20261213/cpsnap_s1_011d0000.bin` and the set in `DATA_INDEX.md` section 7 | |
| tomco.txt | `artifacts/dumps/a6700-ram-20261213/live_files/cp/` (copy); the same file also in `cp-fw/` | 35 lines, `[TOMCO]` section |
| AP library | `libGetLog.so` strings (`/proc/klog`, `/proc/tmonitor`) | read-only reference |

## 2 The shell

[O] Strings: `TOPPERS>` at 0x5F3A70, `shell_init` 0x5F3C1C, `shell_add_cmd_list_specified` 0x5F3D58, `register_shell_rx_hook` 0x5F4854, `Exception>` at 0x625988, `-- Help viewer` at 0x5F4008. No "peek", "poke", "md" or "mw" strings: the command names are below.

[O] Command nodes are 16 bytes `{name*, handler*, help*, 0}`. Command lists are arrays of pointers in RW data at **0x011C709C** (12 live slots), registered at runtime by `shell_add_cmd_list_specified` (0x5F39E4). The live table (RAM) holds:
- Base group (0x011C719C and 0x011C71EC): `help`; `d`, `db`, `dw`, `dl` (handler 0x6005CC); `w`, `wb`, `ww`, `wl` (handler 0x600698); `task`, `intr`, `mem`, `gpio`, `heap`, `tmon`, `tlog`, `ssdbg`, `ver`.
- Module groups: `pciedmac` (0x560C39), `uipc` (0xBCF451; dump, log, qlog, debug, help), `sndcmd.elf` (0x562AAD; send an OSAL message to a msgq), `pcieif` (0x55E86D), `utimer`, `bk`, `ulogio`, `input`, `udate`, and 12 `dmm_*` commands.
- A second, minimal copy (help and d/w) at 0x011C7758..0x011C77FC for the "Exception>" monitor (exception_task, polled UART read via 0x1521E4, started by the exception path 0x6258B0).

[O] The `d` handler 0x6005CC reads argv[1] as the address and argv[2] as the size (hex, strtoul). It calls 0x600324(addr, size, width), which copies 16 bytes at a time with memcpy (0x612240) and prints a hexdump with printf. [O] No address range check is seen. The `w*` handler at 0x600698 is the matching write.

[O] Execution chain: the shell task entry 0x5F4E74 (getc via callback [shell+0x487C], line editor 0x5FB118) -> the line callback 0x5F3B08 sets [0x019DBB6C] = 0x011C709C and calls the dispatcher 0x5F4940 -> executor 0x5F4034 (strcmp over the list, then `blx handler`).

[O] Callers: the only callers of the dispatcher 0x5F4940 are 0x5F3B2C and 0x625BF4 (the two shells). The only caller of the line feeder 0x5FB118 is 0x5F4EF0. [O-neg] No PTP, USB, OSAL or uipc path feeds this shell.

[O] Input source: getc callback 0x5F3A7C -> 0x15243C -> `rcv_dtq(5)` (0x5EE608). [I] A UART RX handler pushes bytes to data queue 5; the producer was not traced. UART driver: PL011 channel 0 at 0xF1000000 (stride 0x1000); init 0x151DF0 programs the baud from [0x011C7894] = 460800.

## 3 The boot gate: the shell never starts on this camera

[O] Gate: boot init chain 0x5F5880 calls 0x5F3B38 (at 0x5F5898). It reads [0x019DBB64], set by the `console_enable` tomco key (handler 0x5F39B0; value `Y` sets 1). If 0 it skips UART init, shell_init (0x5F39F8 and 0x5F3A00) and `act_tsk(0x117)` (the shell task).

[O] Live RAM: [0x019DBB64] = 0, [0x019DBB68] = 0 (shell not initialised), [0x019DBB6C] = 0, [0x019EA028] = 0 (UART not initialised), shell struct at 0x0263BF50 not populated. The baud literal 460800 is present, but the UART never starts.

[O] `sdb_console_enable` (string 0x5F975C) is only a key-compare helper (0x5F9734).

## 4 Output path and the klog ring

[O] printf at 0x5F9874 formats into an 0x80-byte stack buffer, appends to the klog ring (0x5F95C0, ring pointer [0x019DBC38]), then calls the UART puts 0x151FA8 (a no-op while the UART is off; the TX path returns immediately unless [0x019EA028] = 1).

[O] The klog ring is at CP 0x000E0000 (magic `GOLK`, size 0x20000, per tomco `klog_addr`). Live RAM at 0xE0000 holds kprint text: "Initialize kprint log @ 0x000E0000" and "FirmVer: 32001_06.2025052401", plus uipc thread messages. The AP reads this ring as /proc/klog (`libGetLog.so` strings, read-only).

[I] Even if the shell were started, a `d` result would be readable from the AP through klog; no UART is needed for read-out. [U] Whether a `d`/`w` command issued by any path reaches the shell on this camera: no such path was found (section 2).

## 5 tomco.txt keys

[O] Plain text, `[TOMCO]` section, 35 lines, identical in `cp-fw/`, `live_files/cp/` and three firmware unpack locations. Sits at CP 0x00100000 (RO mapping 0x00100000 + 0x8000). Keys (`cp_cmd_channel.md` section 4): `console_enable=N`, `uart_baudrate=460800`, `klog_addr=0x000E0000 klog_size=0x20000`, `tmon_addr=0x03400000` (2 MiB), `boottime_addr=0x000C0000`, `snapshotdbg_addr=0x09A21E00 size 0x03000000`, `wdt_on=1 wdt_tmo=7`, `tmon_cpu=0x0F`, and `memcfg=` windows. Read once at boot from CP NOR (nflasha8). Changing it needs a flash write, which the repository rules forbid.

## 6 Command path from the AP

[O] No AP binary has a CP console channel. `libGetLog.so` reads the klog and tmon areas (/proc/klog, /proc/tmonitor) and does not write. `sndcmd.elf` sends an arbitrary OSAL message to any CP queue id (`<osal_id> [size]:[data]`); it is the only AP-to-CP command path found, and it has no memory peek or poke semantics.

[U] No CP-side hook was found that accepts a `(dst, src, n)` or `(addr, size, width)` argument and is called periodically with pointers from RW data. The hwtimer callback at timer struct 0x019CA518 takes one argument, and the tmon hook (0x019E9824) runs in scheduler context and is rejected.

## 7 Emulator implication

[O] The emulator should keep `console_enable=N` as the default, because the real shell does not start. An emulator run that wants `d` or `w` output must set `console_enable=Y` and read klog, which the real camera does not do (CP_FINDINGS 53).

[O] `CP_DOC_CONTRADICTIONS` D2 lists the knowledge-map gap for the shell; the claim C6700016 in `docs/map/sources/qemu-a6700.toml` covers it.

## 8 Open items

- [U] The producer of data queue 5 (UART RX path) and the UART pad on the body.
- [U] TOPPERS shell activation on any CP version with `console_enable=Y`.
