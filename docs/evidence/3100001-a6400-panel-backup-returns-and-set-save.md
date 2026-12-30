# E3100001 — ILCE-6400 display setting reads and the SetSave size table

2026-12-26. Verified offline on the packaged ILCE-6400 2.00 updater. A one-byte
`Backup_read` returns **1** to its caller. The application wrapper then converts
that count to **0**. Treating the two return values as interchangeable changes
which reads reach the legacy display override in [E2600013](2600013-a6400-display-quality-and-still-ee.md).

## Inputs and setup

Run [the panel verifier](../../tools/research/lcd_replay.py) from the project root
with Python 3.15.2, Unicorn 2.1.4, pyelftools 0.33, Capstone 5.0.9 and the extracted
update. The [runtime](../../tools/research/lcd_runtime.py) checks the original
[E9858](9858-libmpr-original-backup-read-ipc.md) Backup inputs and
[E9809](9809-libmpr-original-logger-contract.md) kernel dependencies. The input paths below
are relative to `firmware.tar_unpacked`.

| Input | Bytes | SHA-256 |
| --- | ---: | --- |
| `0110_backup/SYSASTRA-DSLR/DX2/CX62600_UC2.bin` | 1,148,036 | `241c8521035bc9ff1edbe66cf3d42d81879a4bef8ff9e21cbfb84530a1446154` |
| `0700_part_image/dev/nflasha3_unpacked/vmlinux.bin` | 4,085,888 | `12eeec829407595e28265f7d0db3b88c56f63a9f0fdd725c9c53c66a49643707` |
| `nflasha15_unpacked/kmod/backup.ko` under that dev directory | 73,860 | `63c69e991a8da77e301a7090c8ba6e4dcced43921e88415e3591cf0e96dbb2c6` |
| `nflasha15_unpacked/lib/libbackup.so` | 9,384 | `ab3ad7b492a1654bfa3f1468106785f933539fffcbe709f808af8dc2c59bbc15` |

[E2600013](2600013-a6400-display-quality-and-still-ee.md) lists the linked user
images, scope and repeat runs. Both records use the same command.

```sh
DEV=firmware/extracted_ILCE6400V200/firmware.tar_unpacked/0700_part_image/dev
python -m tools.research.lcd_replay "$DEV"
```

For the static cross-check, the four depth-one seeds in `dependency_plan` were
`Backup_read`, `Backup_get_datasize`, `Backup_read_setting_attr` and
`Backup_write_setting_attr`. The 14-node graph left three direct calls unresolved.
The calls at module offsets `0xf04` and `0x101c` target `0x92c`, and the one
at `0xd4c` targets `0x224`. The original guest executions
below establish the returns independently of symbol resolution.

## Two return conventions

The caller is `libObj.so+0x418318` (`BackupManager::Bkup_Read`). Its call at
`+0x418326` reaches `libbackup.so+0x1204`. The harness checks the allocation,
synchronous request and release on queue `0x003e014d` against the E9858 ABI.
The original kernel dispatch, callback, `Backup_read` and pool free must all run.
The full eight-word reply must match, including its key and destination.
The user buffer and its eight-byte guards on each side must match both after
the synchronous ioctl and on return from the application wrapper. Earlier
checks missed a changed key in the reply and a late change to a neighboring
byte. Both fault controls now fail before the caller can use the result.

| Request | Original library return at `+0x41832a` | After `+0x417cc8` at `+0x41832e` | Output |
| --- | ---: | ---: | --- |
| Display selector `0x01070c8a`, keys `0x01071479..7e` and `0x01071485..8a` | 1 | 0 | Exactly one byte per key |
| Absent control `0x0107ffff` | −1 | 1 | Preloaded byte and both guards intact |

The offsets in the last table are in `libObj.so`. The normalization helper adds
four and uses an unsigned range test. Inputs −4 through −1 take its table path.
The one-byte count takes the zero-return path. Only the two rows above are
claimed from execution. The physical unit's active settings were never read.

## Cold and warm SetSave initialization

The first call to `CmnViewBigModelUtil::getInstance` at `viewUnified2.so+0x415d70`
runs `CmnViewMgrSetSave` at `+0x2e554c`. Its guard calls the original initializer
`+0x2e3d1c`. At `+0x2e5480..+0x2e54ae` the guest reads 760 keys starting at
`+0xb2b5d4`. Each goes through `libObj.so+0x417c9e` to
`libbackup.so+0x1174`, opcode 0, one argument. That wrapper preserves the raw
size. All 760 original replies agreed with independent preset lookups.

| Raw size | Slots | Stored width at `+0xb2cee0 + index` |
| ---: | ---: | ---: |
| −1 | 298 | 0 |
| 1 | 1 | 0 |
| 4 | 434 | 1 |
| 8 | 17 | 2 |
| 16 | 10 | 4 |

There are 461 distinct keys, including zero. Every negative reply corresponds
to a zero key. Slot 718 holds a real one-byte key, `0x01071b77`. Its width is
also zero. A zero width alone cannot identify a missing property. The code
divides by four toward zero, sign-extends the low byte, clamps negative values
to zero, then sums the widths. It writes 508 plus 760, or **1,268**, at
`+0xb2b5d0`. A second constructor on a separate canary-filled object took
4,576 user instructions, initialized only the checked receiver spans and
made no syscall.

| Ordered projection | SHA-256 |
| --- | --- |
| 760 little-endian 32-bit keys | `330099d10c353097967fa65caa27591d6849f0e0d83118656d9bcb49520a6632` |
| 760 little-endian key and reply pairs | `ed577fcdaf7ecccf3d22e12a164bbf64eefdcac5e795bed5647f46b411784f43` |
| 760 width bytes | `a9db68f5c480001bc8c86d7bd239e4e3d51f88bd81a957b32d13d68586f2e85d` |

## Write boundary and failures

The first read-only replay stopped before the BigModelUtil constructor's
`Backup_write_setting_attr` call. The original view call at `+0x415d46` passes
index 0, key `0x01070394` and a zero byte. The verifier keeps the E9858 preset
mapping read-only and runs `Data_init` again on a separate guest RAM copy at
`0x62800000`. It allows only this single zero store at copy offset `0xb8dc4`,
with subsystem `0x107`, opcode 28 and exactly four arguments. The helper is
`libbackup.so+0x13b8`. Original kernel symbols `rt_down_write` (`0x603c6984`),
`rt_up_write` (`0x60160994`) and `__aeabi_uidivmod` (`0x60258ac0`) come from
the pinned kernel. The reply is 1. The entire copy remains byte-identical.
The cold path made 2,283 ioctls, three per size request plus the three for
that store. Unsupported messages and undeclared stores fail the run.

This is a guest RAM observation. No device, persistent Backup file, SD card or
firmware input was changed. The origin of the live settings, nonzero persistent
updates and other firmware builds remain outside this result.
