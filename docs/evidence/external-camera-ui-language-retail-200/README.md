# External receipt: camera UI language on ILCE-6400 FW 2.00 (`8.2.5.7`, `8.2.6.0`) and ILCE-6400A 1.01 (`8.2.7.6`)

Date: 2026-12-05. Contributor: the author of the pull request that adds this file, working with an
AI assistant (Claude). Scope: where the camera keeps its menu language, how Sony's own code changes
it, and how a RAM-only mod can read it without side effects, on three builds. This record is **not
an upstream a6400 milestone**. It does not change the a6400 status snapshot or its test count.

**Offline only. Nothing here was read on a camera.** No camera, USB device, debugger or emulator was
used, and no value below has been observed on a running body. Extracted libraries and resource files
were parsed and disassembled as data; none was executed. No `Backup.bin` or other settings file was
read.

## In short

- The menu language is one byte in backup id `0x01070076`. When the UI starts, `viewUnified2.so`
  reads that byte and creates a `libObj.so` object (C++ class `LkmLanguage`) that keeps the value in
  RAM; a pointer in `libObj.so`'s `.bss` points to that object.
- `LkmLanguageIF::GetMode()`, exported by `libObj.so`, takes no argument and returns the value. It
  does two loads (the pointer, then the object's word at `+0xC`), returns `-1` while the object does
  not exist, and writes nothing.
- The value is Sony's language number, `0` to `35`: `0` English, `1` Japanese, `2` French,
  `32` French (Canada), `35` Hindi; `33` and `34` are unused. The full table below is tied to Sony's
  own tables and strings in three independent ways.
- A mod, for example WiFiSync (and the phone app through it), can read the value by calling
  `GetMode` or by two aligned word reads, after checking a 32-byte pin of `GetMode` (and 8 bytes of
  the getter) for its build. A mod must never call `SetMode`, `Create` or the object's other
  methods, and never write backup id `0x01070076`.
- The contract is the same on `8.2.5.7`, `8.2.6.0` and the ILCE-6400A `8.2.7.6`; only the offsets
  differ.

## Read contract for a mod

| Build | `GetMode` (`libObj.so`) | FNV-1a 32 of its 32 bytes | Object pointer (`.bss`) | Getter `80b500afc06880bd` |
| --- | --- | --- | --- | --- |
| `8.2.5.7` | `+0x40F55C` | `0x07FE6ACC` | `+0x13EF2AC` | `+0x3E6BA0` |
| `8.2.6.0` | `+0x40F4E4` | `0x5DE2295D` | `+0x13EFBEC` | `+0x3E6B28` |
| ILCE-6400A `8.2.7.6` | `+0x14F6C8` | `0x8CC0FDB7` | `+0x13CDBFC` | `+0x125F28` |

Steps 1 to 5 use only what the observations below show; the safety argument after them is an
inference.

1. Find the load base of `libObj.so`: the first `/proc/self/maps` line whose path ends in
   `libObj.so` and whose file offset is 0. WiFiSync's `find_lib_base()` in
   [`wifisync_mod.c`](../../../mods/wifisync/wifisync_mod.c) does this for its own libraries.
2. For each row, check that `base + GetMode` .. `+32` is mapped readable (WiFiSync's
   `maps_covers()`) and that its 32 bytes (or their FNV-1a, WiFiSync's `fnv_mem()`) match that row;
   then check that the 8 bytes at `base + getter` are `80 b5 00 af c0 68 80 bd` (`push {r7,lr}`,
   `add r7,sp,#0`, `ldr r0,[r0,#0xC]`, `pop {r7,pc}`). The 32-byte pin fixes the pointer offset and
   the branch to the getter, not the getter's own bytes; the second check pins the `+0xC` that the
   direct read relies on. If no row matches both, the language is unknown: stop; do not try other
   offsets.
3. Either call `GetMode` at `(base + offset) | 1` (Thumb, no argument, `int` in `r0`), or read the
   pointer `p` at `base + pointer offset`. The pointer is in `.bss`, which is not file-backed, so its
   page may appear in `/proc/self/maps` without the library name: compute its address from the base
   and check it with `maps_covers()`, not by name.
4. If `p` is 0, or `GetMode` returned `-1`, the object does not exist yet: unknown. Otherwise check
   that `p + 0xC` is mapped readable and read the 32-bit word there.
5. Accept `0`..`32` and `35`. Treat `33`, `34`, negative values and values above `35` as unknown, and
   fall back to the mod's default language.

Why this is safe (inference): both reads are aligned 32-bit loads, and every path found that changes
the value stores `+0xC` with the same single 32-bit store (`strne r1,[r0,#0xC]` in the shared body at
`+0x3E6B54`), so a reader sees the old or the new value, never a mix. The paths found are
`LkmLanguageIF::SetMode`, the unnamed `+0x40F59C` (no caller found) and the virtual method at vtable
`+0x14` (`+0x3E6B6C`); the object is also registered by `LkmBase`'s constructor with a manager whose
dispatch was not traced (section 3). `Create` stores the pointer after the constructor has filled
the object, in program order and without a barrier, so only a reader racing `Create` itself could
see the pointer before the fields. No code clears the pointer; the object's vtable holds a deleting
destructor with no direct caller found, so the read relies on the object never being deleted. A mod
that reads the value once at start should read it again when it needs the current value.

What not to do:

- Do not call `LkmLanguageIF::SetMode`, `LkmLanguageIF::Create`, the object's virtual methods, the
  unnamed `+0x40F59C` and `+0x4122AC`, the menu-element functions or the unnamed writers in
  section 3. Sony's set path pairs `SetMode` with `Bkup_Write`; a lone `SetMode` would make RAM and
  the stored setting disagree (inference). `Create` clears a flag byte on every call.
- Do not call `BackupManager::Bkup_Write` (or any reset) on `0x01070076`: it is the stored setting,
  and Sony's own code writes it from the paths listed in section 3.
- Do not write the object.
- Reading backup id `0x01070076` through `BackupManager` is not needed: `GetMode` returns the RAM
  copy that the Language menu itself reads.

## Inputs

| Input | Build | Size (B) | SHA-256 |
| --- | --- | ---: | --- |
| `Update_ILCE6400V200.exe` (Sony public updater) | `8.2.5.7` | `314,230,712` | `ea460cbec5f8b62119630f0a653eeca4f4ffad887670e60c0fd9c0345e6b30a6` |
| `nflasha15_unpacked/lib/libObj.so` | `8.2.5.7` | `20,860,436` | `60ffd2b0f31f4bc139a7c13a4f62c25cdeb6a531ad5ef35df48471e6e36e88b1` |
| `nflasha15_unpacked/lib/viewUnified2.so` | `8.2.5.7` | `11,530,552` | `1e2867b6bff2d4fd4d3b93bacf8c7da0b9a86f266b4ba1763230e33badb6e7f2` |
| `nflasha15_unpacked/lib/CautionConfig.so` | `8.2.5.7` | `12,070,800` | `bfd1bd7bad0ab3478b894da5dbb51c15464b1bedc4201240ccb61cd743150ef7` |
| `nflasha15_unpacked/lib/viewUnified6.so` | `8.2.5.7` | `543,216` | `6f4115c7b2d61c720557b3d9746b016da689a9d25576451394f50d2b801cb5fb` |
| `nflasha15_unpacked/share/app/string_english.uxc` | `8.2.5.7` | `375,160` | `b62c58521eca7b0443c5e570aaf8554ae5b05d94f46940dce7d9bc01a94b2921` |
| `nflasha15_unpacked/share/app/global.xdb` | `8.2.5.7` | `10,092` | `1bebb77dfaf1ee2cb0b1a3c2acd9429875f512b563dd528b849612af518bfa43` |
| `libObj.so` | `8.2.6.0` | `20,862,756` | `e88b7e0fc61b8c98ac06c1979e6ebdd3fa8a2a49384b3fd5ffc8d06da4174ef1` |
| `viewUnified2.so` | `8.2.6.0` | `11,530,508` | `fa534aa2160fc3e9c93119a85bdd9f1988b5f9f64b62c43fad178fabe4fa823d` |
| `CautionConfig.so` | `8.2.6.0` | `12,070,732` | `4f92869835f84bae03f5c7bee98ba45e1a2994237b4caf6b7f2d6c8b4c151fee` |
| `libObj.so` | ILCE-6400A `8.2.7.6` | `20,732,776` | `bf8dd162cdd50ffb0cf0cf9e66eacfd75aa3149e5f15176352231f6721666887` |
| `viewUnified2.so` | ILCE-6400A `8.2.7.6` | `11,534,720` | `a51e120f7ff6334902e2aa49e78bfadbcbcf000a6e31f947b1bdb8380edcf168` |
| `CautionConfig.so` | ILCE-6400A `8.2.7.6` | `12,070,832` | `5ff622c8a30595fe88195d3e492643ceeb5ad2da68e556076eed593851a4d3e9` |

Provenance:

- `8.2.5.7`: unpacked from Sony's public updater (not run). The three libraries have the hashes of
  [E0001](../0001-platform-and-loader.md) and [E0511](../0511-viewsettingmenu-uxc-and-node-architecture.md);
  `string_english.uxc` has the hash of [E0513](../0513-uxc-container-and-string-resource-resolution.md).
- `8.2.6.0`: `/usr` of a flash dump set (`nflasha15.bin`) in the contributor's collection; who made
  that dump is not recorded here. All three full SHA-256 values are pinned by
  [`ilce6400-fw200-8260.json`](../../../tools/fw_profiles/profiles/ilce6400-fw200-8260.json).
  [E0612](../0612-captured-usb-receive-and-ready-gate.md) gives the full values of the captured
  `libObj.so` and `viewUnified2.so`; [E2768](../2768-ilce-7rm3a-mod-loader-v2-port.md) names the
  same `libObj.so` and `CautionConfig.so` by their first 8 hex digits only.
- ILCE-6400A `8.2.7.6`: `/usr` of a 1.01 flash dump set (`nflasha15.bin`) in the contributor's
  collection. All three full values are pinned by
  [`ilce6400a-fw101-8276.json`](../../../tools/fw_profiles/profiles/ilce6400a-fw101-8276.json). The
  [firmware qualification record](../mods/2026-11-19-firmware-qualification.md) ("Packaged 1.01")
  gives the full `libObj.so` and `viewUnified2.so` values;
  [E0812](../0812-zve10-plugin-cxd90045-cross-body-contract-verification.md) gives the full
  `libObj.so` and `CautionConfig.so` values;
  [E2764](../2764-ilce-6400a-e0679-identity-table-and-menu-touch-port-sites.md) names `libObj.so` and
  `viewUnified2.so` by their first 8 hex digits.
- `viewUnified6.so`, `string_english.uxc` and `global.xdb` were read for `8.2.5.7` only.

Tools: repository `main` at `7349170d3`; Python 3.15.2 run as `python -I`; pyelftools 0.33;
Capstone 5.0.7 (Thumb mode). The analysis scripts read the files above and wrote nothing next to
them.

## Method

1. Symbols from `.dynsym`; PLT entries resolved to symbols through `.rel.plt`; Thumb disassembly
   of the three `LkmLanguageIF` exports, their tail targets, the `LkmLanguage` constructor and every
   function that loads the word `0x01070076`.
2. Searches:
   - (a) the 32-bit word `0x01070076` in every file of the `8.2.5.7` `nflasha3`, `nflasha7` and
     `nflasha15` trees (948 files; compressed content would not be seen), and in the three
     libraries of each other build;
   - (b) every Thumb `BL`, `BLX` and `B.W` in the `.text` of `libObj.so` and `viewUnified2.so` whose
     target is an `LkmLanguageIF` function or its PLT entry;
   - (c) every `LDR rX,[pc,#imm]` followed by `ADD rX, pc` in the `.text` of `libObj.so` that
     resolves to the object pointer, and every aligned word in the file equal to its address;
   - (d) callers of one function: at every halfword of `.text`, every Thumb `BL`, `BLX`, `B.W`,
     `B<c>.W`, `B.N` and `B<c>.N` whose target is the function, every aligned word in the file equal
     to its address with or without the Thumb bit, and every `LDR rX,[pc,#imm]` + `ADD rX, pc` pair
     that resolves to it. As a check it finds the known callers of `+0x40F6D8` (`BL` at
     `+0x40F77E`), the constructor `+0x412350` (`BL` at `+0x40F4EA`) and `+0x4122AC` (`B.W` at
     `+0x40F5B6`), and the three vtable words that hold `+0x3E6B6C`. It does not see calls through
     a pointer computed at run time.
   A byte search for the name `LkmLanguageIF` over the `8.2.5.7` `nflasha7` and `nflasha15` trees
   finds it only in `libObj.so` and `viewUnified2.so`.
3. Tables: the two `tbb` jump tables of `viewUnified2.so` were followed case by case; the
   `CautionConfig.so` property lists were parsed as 12-byte `{prop_id, type, value}` entries
   ([E0512](../0512-cmnviewsettingproperties-and-setting-node-layout.md)); menu labels were found in
   `string_english.uxc` by their 4-byte record id ([E0513](../0513-uxc-container-and-string-resource-resolution.md));
   `global.xdb` was parsed with the `uxc` header rules of E0513 (`uxa` magic, 32-bit offset table).
4. Pins use FNV-1a 32 (offset basis `0x811C9DC5`, prime `0x01000193`), the hash WiFiSync's
   `fnv_mem()` computes.

All offsets below are link-time addresses of the library named, that is offsets from its load
base. In every file used the first `PT_LOAD` has `p_offset = p_vaddr = 0`, so code and `.rodata`
offsets are also file offsets; `.data` and `.bss` are not. Unless a build is named, offsets are
`8.2.5.7`.

## Observations

### 1. Where Sony keeps the language

- `viewUnified2.so +0x31B1B6`: `BackupManager::Bkup_Read(0x01070076, &b)` into a byte `b` set to 0
  first; at `+0x31B1DC`, `LkmLanguageIF::Create(b, ModeToData, LangToData)`. This is the only call to
  `Create` in `viewUnified2.so` (search b). Two `ModeToData` tables exist (`+0x8D7324`, `+0x8D741C`);
  the code picks the second when byte `+0x1DF` of `FeatureManager::TARGET_SETS_val` is 1. They differ
  only in entry 0. `LangToData` is `+0x8D74C4` in both cases.
- `LkmLanguageIF::Create` (`libObj.so +0x40F4C4`, 88 B): when the pointer at `libObj.so +0x13EF2AC`
  (`.bss`) is zero, it allocates `0x30` bytes, runs the constructor (`+0x412350`) and stores the new
  object there. On every call it also clears one byte reached through the GOT.
- The constructor installs the vtable at `+0x1340338` (typeinfo name `11LkmLanguage`), stores the
  language number at `+0xC` and `+0x10`, `ModeToData` at `+0x14`, `LangToData` at `+0x18`, and at
  `+0x1C` the two words (`{pairs, count}`) that `ModeToData[language]` points to. It indexes
  `ModeToData` with the language number without a bound check.
- Through the `LkmBaseMode` constructor (`+0x3E6B28`) it calls `LkmBase::LkmBase(char*)`
  (`+0x3E4F48`) with the name `language`. That constructor stores the name at `+0x4`, the value
  returned by `+0x418FC8` (a manager singleton read through the GOT) at `+0x8`, and registers the
  object with `+0x4196BE`. The object is therefore reachable through that manager as well as
  through the pointer; how the manager dispatches calls was not traced.
- Only `Create` writes the pointer. Search (c) finds eight PC-relative references to it per build,
  all in `+0x40F4C4`..`+0x40F5D8` on `8.2.5.7`; seven are loads and the only store is `Create`'s
  (`+0x40F4F2`; `+0x40F47A` on `8.2.6.0`, `+0x14F65E` on the ILCE-6400A). No aligned word in the
  file equals the pointer's address and no symbol names it. No code clears the pointer. The
  vtable holds a deleting destructor (`+0x412298`, word at `+0x1340344`) that does not touch the
  pointer; search (d) finds no direct caller of it.

### 2. `LkmLanguageIF::GetMode()`

- Exported as `_ZN13LkmLanguageIF7GetModeEv`, 32 bytes, Thumb (`+0x40F55C`, symbol value
  `0x0040F55D`).
- Behaviour: `ldr r0,[pc,#0x18]` / `add r0,pc` / `ldr r0,[r0]` loads the
  pointer from `+0x13EF2AC`; `cbz` returns `-1` (`mov.w r0,#-1`) when it is zero; otherwise
  `b.w +0x3E6BA0`, whose body is `ldr r0,[r0,#0xC]`. It takes no argument, calls nothing, stores
  nothing and uses at most two stacked words.
- The 32 bytes include the literal word (`+0x1C`) that places the pointer, so they pin both the code
  and the pointer's offset. The first 16 bytes are the same in the three builds (FNV-1a `0xA89B1E07`);
  bytes 28 to 31 (the literal) differ in each build, and bytes 16 to 19 (the `b.w`) differ on the
  ILCE-6400A only.
- Sony reads it the same way: the only call in `viewUnified2.so` (search b) is `+0x45188A`, in the
  get-value function (`+0x451884`) of the Language menu element. Its vtable is at `+0x907F70`
  (typeinfo name `44CmnViewProcessDataElementCustomSetupLanguage`); the word at `+0x907F8C` points
  to the wrapper `+0x45194C`, which calls `+0x451884`.
- `libObj.so` itself does not call `LkmLanguageIF::GetMode` or `LkmLanguageIF::SetMode` (search b).

### 3. How Sony changes it (never to be called by a mod)

- Menu set path: the word at `+0x907FC8` of the same vtable points to `+0x451A68`, which branches to
  `+0x451A2C`. That function converts the menu value to a language number (`tbb` at `+0x451972`),
  calls `LkmLanguageIF::SetMode` when the result is at most `0x23` (35), then
  `BackupManager::Bkup_Write(0x01070076, &value)` (`+0x451A50`).
- Reload path: `+0x3B4B3C` calls `Bkup_Read(0x01070076, &b)` (`+0x3B4B54`), then `SetMode(b)`
  (`+0x3B4B5A`), with no bound check.
- `+0x20606C` tail-calls `BackupManager::CheckUpdateInfo(params, 0x01070076)` when the same
  `TARGET_SETS_val` byte is 1.
- `LkmLanguageIF::SetMode` (`libObj.so +0x40F540`, 28 B) does nothing when the pointer is zero;
  otherwise it branches to `+0x3E6B54`, which, when the new value differs, stores the old value at
  `+0x10` and the new one at `+0xC` (two single 32-bit stores, `strne r1,[r0,#0xC]` for the new
  value), then branches to `+0x3E4F74` (not followed). The only `LkmLanguageIF::SetMode` calls are
  the two above (search b).
- The body at `+0x3E6B54` is shared by several `Lkm` classes. Search (d) finds five branches into
  it:
  - `+0x40F552`: `LkmLanguageIF::SetMode`;
  - `+0x4122BA`, the end of `+0x4122AC(object, a, b, c)`, which stores `b` at `+0x14` and `c` at
    `+0x18` (the `ModeToData` and `LangToData` slots), then enters the body with `a`. Its only caller
    is the unnamed `+0x40F59C(a, b, c)` (`B.W` at `+0x40F5B6`), which loads the language pointer (one
    of the seven loads above) and, when it is non-zero, passes it on. Search (d) finds
    no caller of `+0x40F59C`. Same pattern: `8.2.6.0` `+0x40F524` to `+0x412234`, ILCE-6400A
    `+0x14F708` to `+0x152418`;
  - `+0x3E6B9A`, the end of `+0x3E6B6C`, a virtual method at vtable offset `+0x14` of
    `LkmBaseMode`, `LkmSkin` and `LkmLanguage` (words at `+0x133C3C4`, `+0x133E0F4`, `+0x134034C`).
    It derives a value from its argument (calls to `+0x3490EE` and `+0x3490E6`, not followed) and
    enters the body. No direct caller (search d); it can be reached through the vtable, for example
    by the manager above;
  - `+0x40B32E` (`LkmSkinIF::SetMode`) and `+0x3FB646` (in `+0x3FB63C`, reached from `+0x40B38E`).
    Neither references the language pointer (search c).
  Every path found that can reach the language object stores `+0xC` with the body's single 32-bit
  store.
- `libObj.so` has two more writers of `0x01070076`, unnamed and with no caller found by search (d)
  (nor for the matching functions of the other builds: `8.2.6.0` `+0x40F594` and `+0x40F6D0`,
  ILCE-6400A `+0x14F778` and `+0x14F8B4`):
  - `+0x40F60C` reads backup id `0x0107092F` and, when the read succeeds, writes that byte (or 0
    when a flag byte reached through the GOT is set) to `0x01070076` (`Bkup_Write` at `+0x40F636`);
  - `+0x40F748` calls `Create` (`+0x40F7B6`). Before that, when its fourth argument is non-zero,
    the check at `+0x40F6D8` returns non-zero, backup id `0x01070148` holds 1, backup id
    `0x0107092F` holds 7 or 8 and the requested language is 7 or 8, it writes 0 to `0x01070076`
    (`+0x40F7AC`) and creates the object with language 0.
- `viewUnified6.so +0x3AE80` (`8.2.5.7`) reads backup id `0x0107092F` and, when the read succeeds,
  writes that byte to `0x01070076`. Its only caller (search d) is a `BL` at `+0x3B47E`, which lies
  after `ViewSettingResetToInstance` in the file; that this is the Setting Reset flow is an
  inference. `viewUnified6.so` also imports `BackupManager::Bkup_Reset` and `Bkup_ResetId`, which
  could change the setting without the word `0x01070076` appearing (not traced).
- Search (a) on `8.2.5.7`: the word `0x01070076` occurs only in `viewUnified2.so` (5 times),
  `libObj.so` (2) and `viewUnified6.so` (1). The four `viewUnified2.so` `.text` occurrences are the
  literal-pool uses above. The fifth is a `.data` word at `+0xB009F0`, followed by a word with an
  `R_ARM_RELATIVE` relocation to `+0xB33C2C` (`.bss`); it looks like a binding of the backup item to
  a variable (inference) and was not followed.

### 4. Language numbers

Each row is tied to Sony data in three ways, all of which agree for all 34 languages:

- **Menu.** `GetMode` feeds a `tbb` table (`+0x451892`) that turns the language number into the
  menu value; the reverse table (`+0x451972`) is its exact inverse. The menu value is
  `prop_id 16` (and `15`) of a `cmnViewSettingPropertyListSetupLanguage<Name>` list in
  `CautionConfig.so` (34 lists; `<Name>` is Sony's symbol). Each list's `prop_id 0` label was found
  exactly once in `string_english.uxc`. The `Root` list has `prop_id 14` (process id) `0xC3`.
- **Resources.** `LangToData[n]` starts with the resource id that the matching list holds as
  `prop_id 22` (`0x02066005` English, `0x0206600E` French, and so on).
- **String files (`8.2.5.7` only).** `ModeToData[n]` points to a list of three `(kind, index)`
  pairs, for example `(0x3B, i)`, `(0x27, k)`, `(0x43, x)`; `global.xdb` record (type 9, id `0x27`)
  lists 34 `string_*.uxc` files, and file `k` is the one named in the table.

A fourth, partial check: `WrapperSettingUtil::isSetLangEnglish()` (`+0x414A74`) asks the
`CmnViewProcessDataMgr` singleton for process `0xC3` and returns whether the value is 1, the menu value
of the English list.

| No. | Menu value | Sony list | Menu label | String file | Suggested tag (not from firmware) |
| ---: | ---: | --- | --- | --- | --- |
| 0 | 1 | `English` | English | `string_english.uxc` | `en` |
| 1 | 0 | `Japanese` | 日本語 | `string_japanese.uxc` | `ja` |
| 2 | 2 | `French` | Français | `string_french.uxc` | `fr` |
| 3 | 7 | `German` | Deutsch | `string_german.uxc` | `de` |
| 4 | 3 | `Spanish` | Español | `string_spanish.uxc` | `es` |
| 5 | 4 | `Italian` | Italiano | `string_italian.uxc` | `it` |
| 6 | 8 | `Portuguese` | Português | `string_portuguese.uxc` | `pt` |
| 7 | 5 | `Chinese_Simplified` | 简体中文 | `string_simplifiedchinese.uxc` | `zh-Hans` |
| 8 | 6 | `Chinese_Traditional` | 繁體中文 | `string_traditionalchinese.uxc` | `zh-Hant` |
| 9 | 19 | `Arabic` | العربية | `string_arabic.uxc` | `ar` |
| 10 | 18 | `Korean` | 한국어 | `string_korean.uxc` | `ko` |
| 11 | 9 | `Dutch` | Nederlands | `string_dutch.uxc` | `nl` |
| 12 | 10 | `Russian` | Русский | `string_russian.uxc` | `ru` |
| 13 | 21 | `Thai` | ภาษาไทย | `string_thai.uxc` | `th` |
| 14 | 20 | `Persian` | فارسی | `string_persian.uxc` | `fa` |
| 15 | 17 | `Hungarian` | Magyar | `string_hungarian.uxc` | `hu` |
| 16 | 16 | `Czech` | Česky | `string_czech.uxc` | `cs` |
| 17 | 15 | `Polish` | Polski | `string_polish.uxc` | `pl` |
| 18 | 11 | `Swedish` | Svenska | `string_swedish.uxc` | `sv` |
| 19 | 13 | `Norwegian` | Norsk | `string_norwegian.uxc` | `nb` (or `no`) |
| 20 | 23 | `Turkish` | Türkçe | `string_turkish.uxc` | `tr` |
| 21 | 22 | `Greek` | Ελληνικά | `string_greek.uxc` | `el` |
| 22 | 26 | `Romanian` | Română | `string_romanian.uxc` | `ro` |
| 23 | 24 | `Malay` | Bahasa Melayu | `string_malay.uxc` | `ms` |
| 24 | 27 | `Indonesian` | Indonesia | `string_indonesia.uxc` | `id` |
| 25 | 14 | `Finnish` | Suomi | `string_finnish.uxc` | `fi` |
| 26 | 28 | `Croatian` | hrvatski | `string_croatian.uxc` | `hr` |
| 27 | 12 | `Danish` | Dansk | `string_danish.uxc` | `da` |
| 28 | 29 | `Bulgarian` | Български | `string_bulgarian.uxc` | `bg` |
| 29 | 30 | `Vietnamese` | Tiếng Việt | `string_vietnamese.uxc` | `vi` |
| 30 | 31 | `Ukranian` (Sony's spelling) | Українська | `string_ukrainian.uxc` | `uk` |
| 31 | 32 | `BrazilianPortuguese` | Português (Brasil) | `string_brazilianportuguese.uxc` | `pt-BR` |
| 32 | 33 | `CanadianFrench` | Français (Canada) | `string_canadianfrench.uxc` | `fr-CA` |
| 33 | none | none | none | `string_english.uxc` | unused |
| 34 | none | none | none | `string_english.uxc` | unused |
| 35 | 25 | `Hindi` | हिंदी | `string_hindi.uxc` | `hi` |

- `33` and `34`: the forward table has no menu value for them (the conversion returns failure);
  `LangToData` gives them English's resource id and `ModeToData` English's string file. The menu
  set path cannot produce them: the reverse table never returns 33 or 34.
- Menu order: `cmnViewSettingNodesSetupLanguageDefault` (34 nodes: English, Japanese, French,
  German, Italian, Spanish, Portuguese, Dutch, Swedish, Danish, Norwegian, Finnish, Russian,
  Ukrainian, Polish, Czech, Hungarian, Romanian, Bulgarian, Croatian, Greek, Turkish, Persian, Arabic,
  Chinese Traditional, Chinese Simplified, Indonesian, Vietnamese, Korean, Thai, Malay, Hindi,
  Brazilian Portuguese, French (Canada)) and `cmnViewSettingNodesSetupLanguageType1` (the same 33
  without French (Canada)). Which array a body uses was not traced.
- `viewUnified2.so` `.rodata` (`+0x7B4448`) holds 34 triples `{menu value, backup id, 0x201}`. For 33
  of them the backup id is `0x010D008F` + the language number; Hindi's row names `0x010D0189`. What
  reads this table was not traced.
- The suggested tags are the contributor's mapping to common language tags, for apps; they are not
  in the firmware.

### 5. Per build

| | `8.2.5.7` | `8.2.6.0` | ILCE-6400A `8.2.7.6` |
| --- | --- | --- | --- |
| `GetMode` (`libObj.so`) | `+0x40F55C` | `+0x40F4E4` | `+0x14F6C8` |
| FNV-1a 32 of its 32 bytes | `0x07FE6ACC` | `0x5DE2295D` | `0x8CC0FDB7` |
| Object pointer (`.bss`) | `+0x13EF2AC` | `+0x13EFBEC` | `+0x13CDBFC` |
| Getter it branches to (`ldr r0,[r0,#0xC]`) | `+0x3E6BA0` | `+0x3E6B28` | `+0x125F28` |
| `SetMode` / its body | `+0x40F540` / `+0x3E6B54` | `+0x40F4C8` / `+0x3E6ADC` | `+0x14F6AC` / `+0x125EDC` |
| `Create` | `+0x40F4C4` | `+0x40F44C` | `+0x14F630` |
| `libObj.so` writes of `0x01070076` | `+0x40F636`, `+0x40F7AC` | `+0x40F5BE`, `+0x40F734` | `+0x14F7A2`, `+0x14F918` |
| `viewUnified2.so` `Create` call | `+0x31B1DC` | `+0x31B1DC` | `+0x31F114` |
| `viewUnified2.so` `GetMode` call / `tbb` | `+0x45188A` / `+0x451892` | `+0x45188A` / `+0x451892` | `+0x455962` / `+0x45596A` |
| `viewUnified2.so` `SetMode` calls | `+0x3B4B5A`, `+0x451A48` | `+0x3B4B5A`, `+0x451A48` | `+0x3B8AA2`, `+0x455B20` |
| `viewUnified2.so` menu-to-language function | `+0x45196A` | `+0x45196A` | `+0x455A42` |

The 32 bytes of `GetMode`:

```text
8.2.5.7  064880b57844006800af18b1bde88040d7f718bb4ff0ff3080bd00bf48fdfd00
8.2.6.0  064880b57844006800af18b1bde88040d7f718bb4ff0ff3080bd00bf0007fe00
8.2.7.6  064880b57844006800af18b1bde88040d6f726bc4ff0ff3080bd00bf2ce52701
```

In each build `Create` stores to the pointer that `GetMode` reads. Across the three builds the 35
`SetupLanguage` property lists, `LangToData`, the contents behind both `ModeToData` tables, both
`tbb` tables, both node arrays and the 34 backup-id triples are identical.

## Not established

- **No camera read.** The first read on a body should log the raw number (pointer, value and
  build row) and compare it with the language shown in Setup > Language on that body; a second read
  after changing the language in the menu would confirm that the value follows it.
- When `Create` runs relative to a mod's ON (expected long before; not measured).
- What `TARGET_SETS_val` byte `+0x1DF` means, what entry 0 of the second `ModeToData` table changes,
  which node array (34 or 33 languages) a body shows, and what reads the `0x010D008F` table.
- What backup id `0x0107092F` holds, who calls `libObj.so +0x40F60C`, `+0x40F748` and `+0x40F59C`,
  what `+0x40F6D8` checks, and what `+0x3E4F74` does after `SetMode`.
- How the `Lkm` manager (`+0x418FC8`, `+0x4196BE`) dispatches calls to registered objects: whether
  it calls the virtual method at vtable `+0x14` (`+0x3E6B6C`) or the deleting destructor on the
  language object, and what `+0x3490EE`/`+0x3490E6` read from the argument.
- Whether `BackupManager::Bkup_Reset`/`Bkup_ResetId` (imported by `viewUnified6.so`) touch
  `0x01070076`, and what the `.data` word at `viewUnified2.so +0xB009F0` binds.
- `viewUnified6.so`, `string_english.uxc` and `global.xdb` were read for `8.2.5.7` only.
- Other bodies (ILCE-6100, ILCE-6600, ILCE-7C, ILCE-7M3, ILCE-7RM3A, ZV-E10) were not examined.

## Relation to existing records

- [`O9R_residue.json`](../../libobj-map/shards/O9R_residue.json) and
  [`linked-functions.jsonl`](../../libobj-map/linked-functions.jsonl) list `Create` as `LOCATED` and
  `SetMode`/`GetMode` as `DECOMPILED` with
  [E2749](../2749-libmpr-libobj-linked-export-replay.md). Their rows agree with this record (tail
  targets `0x003E6B54` and `0x003E6BA0`, first zero read at `0x013EF2AC`); E2749 gives no meaning.
  This record reads `Create` in full; a shard update could cite it (not done here).
- [`V1B_ux_widgets_pas.json`](../../viewunified2-map/shards/V1B_ux_widgets_pas.json) lists the three
  imports as `SPEC_READY` ([E2755](../2755-viewunified2-im-elf-process-scope-import-providers.md),
  [E9401](../9401-viewunified2-batch-export-disassembly.md));
  [`V1C_menus_fn_settings.json`](../../viewunified2-map/shards/V1C_menus_fn_settings.json) lists
  `isSetLangEnglish` as `DECOMPILED` (E9401). Neither describes the language value.
- [E0109](../0109-original-activation-thread-context-and-resource-boundary.md) names
  `isSetLangEnglish` on the original menu activation path: `0x159FAA74`, at the load base
  `0x155E6000` that [E0523](../0523-mod-loader-ok-routing-diagnostics.md) records for the `8.2.6.0`
  `viewUnified2.so` (`fa534aa2…`), is `+0x414A74`, the same offset in `8.2.5.7` and `8.2.6.0`.
  [E0514](../0514-viewsettingmenu-node-tree-reconstruction.md) lists `SetupLanguage` in the Setup tab.
- [E0512](../0512-cmnviewsettingproperties-and-setting-node-layout.md)'s property table does not
  list `prop_id` 22 and 23; the 34 language lists carry them as resource ids (type 0).
- [E0084](../0084-live-hardware-touch-subsystem-and-input-event-architecture.md) records backup ids
  `0x010D008F..0x010D00B1` as "language" slots ("35 / 35 languages active"). In the triple table of
  section 4, the ids of languages 0 to 32 are `0x010D008F` + language number, inside that range;
  `0x010D00B0` and `0x010D00B1` (numbers 33 and 34) have no row; Hindi (35) names `0x010D0189`,
  outside it.
- [E0793](../0793-ilce-7m3-first-boot-language-menu-and-rear-keys.md) shows the first-boot Language
  screen of an ILCE-7M3 in QEMU; not examined on the ILCE-6400 here.
- The ZV-E10 key scan [`prop_table.tsv`](../../../research/zve10/research/firmware/prop_table.tsv)
  lists `01070076` with a heuristic size of 4 and the flag `INCONSISTENT`. In `8.2.5.7`, both
  `Bkup_Read` calls on `0x01070076` read into a one-byte variable. Different body and a heuristic
  scan, so not a contradiction; noted.
- At `7349170d3`, `git grep` for `0x01070076`, `1070076`, `LkmLanguage`, `language`, `Bkup_Read` and
  `BackupManager` finds no record of the backup id's meaning or of the language numbers.

## Reproduce

From the repository root, with the reader's own unpacked `/usr/lib` of each build (for `8.2.5.7`,
`firmware/extracted_a6400/firmware.tar_unpacked/0700_part_image/dev/nflasha15_unpacked/lib` from
the public updater, as in the
[WiFiSync receipt](../external-wifisync-retail-200/README.md#reproduce)). Each directory needs
`libObj.so`, `viewUnified2.so` and `CautionConfig.so`. The script only reads them.

```bash
python -I - <dir-8.2.5.7> <dir-8.2.6.0> <dir-6400A-1.01> <<'EOF'
import hashlib, struct, sys
from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB
from elftools.elf.elffile import ELFFile
md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)

def load(path):
    data = open(path, "rb").read()
    with open(path, "rb") as f:
        elf = ELFFile(f)
        syms = {s.name: (s["st_value"], s["st_size"]) for s in elf.get_section_by_name(".dynsym").iter_symbols()}
        b = elf.get_section_by_name(".bss")
    return data, syms, (b["sh_addr"], b["sh_addr"] + b["sh_size"])

def fnv1a(b):
    h = 0x811C9DC5
    for x in b:
        h = ((h ^ x) * 0x01000193) & 0xFFFFFFFF
    return h

for d in sys.argv[1:]:
    print("==", d)
    for n in ("libObj.so", "viewUnified2.so", "CautionConfig.so"):
        print(f"  {n} sha256 {hashlib.sha256(open(f'{d}/{n}', 'rb').read()).hexdigest()}")
    obj, syms, bss = load(f"{d}/libObj.so")            # text: file offset == address
    gm = syms["_ZN13LkmLanguageIF7GetModeEv"][0] & ~1
    win = obj[gm:gm + 32]
    glob = gm + 8 + struct.unpack_from("<I", win, 28)[0]  # ldr r0,[pc,#0x18]; add r0,pc
    t = int([i for i in md.disasm(win[:28], gm) if i.mnemonic == "b.w"][0].op_str[1:], 16)
    body = "; ".join(f"{i.mnemonic} {i.op_str}" for i in md.disasm(obj[t:t + 8], t))
    print(f"  GetMode +{gm:#x} fnv1a32 {fnv1a(win):#010x} bytes {win.hex()}")
    print(f"  global +{glob:#x} in .bss: {bss[0] <= glob < bss[1]}; tail +{t:#x}: {body}")
    cr = syms["_ZN13LkmLanguageIF6CreateEiPKPKNS_10ModeToDataEPKPKNS_10LangToDataE"][0] & ~1
    lits, refs = {}, []
    for i in md.disasm(obj[cr:cr + 0x50], cr):
        if i.mnemonic == "ldr" and "[pc, #" in i.op_str:
            lits[i.op_str[:2]] = struct.unpack_from("<I", obj, ((i.address + 4) & ~3) + int(i.op_str.split("#")[1][:-1], 16))[0]
        if i.mnemonic == "add" and i.op_str.endswith(", pc"):
            refs.append(i.address + 4 + lits[i.op_str[:2]])
    print(f"  Create +{cr:#x} pc-relative targets {[hex(r) for r in refs]}")
    vu = open(f"{d}/viewUnified2.so", "rb").read()      # cmp r0,#0x23; bhi; tbb [pc, r0]
    hits = [k for k in range(0, len(vu) - 8, 2) if vu[k:k + 2] == b"\x23\x28" and vu[k + 3] == 0xD8 and vu[k + 4:k + 8] == bytes.fromhex("dfe800f0")]
    k = hits[0]
    fail = k + 6 + vu[k + 2] * 2
    print(f"  viewUnified2 'cmp r0,#0x23; bhi; tbb' sites {[hex(h) for h in hits]}; call before: {[f'{i.mnemonic} {i.op_str}' for i in md.disasm(vu[k - 4:k], k - 4)]}")
    menu = {}
    for lang in range(36):
        tgt = k + 8 + 2 * vu[k + 8 + lang]
        menu[lang] = None if tgt == fail else int(next(md.disasm(vu[tgt:tgt + 2], tgt)).op_str.split("#")[1], 0)
    cc, csyms, _ = load(f"{d}/CautionConfig.so")
    lists = {}
    for name, (va, size) in csyms.items():
        if name.startswith("cmnViewSettingPropertyListSetupLanguage") and not name.endswith("Root"):
            props = {p: v for p, _, v in (struct.unpack_from("<iiI", cc, va + 12 * j) for j in range(size // 12))}
            lists[props[16]] = name[39:]
    print(f"  {len(lists)} language lists; language -> menu value -> list:")
    print("   " + ", ".join(f"{n}:{menu[n]}:{lists.get(menu[n]) if menu[n] is not None else '-'}" for n in range(36)))
EOF
```

Expected output (directory lines omitted; the hashes are those of the inputs table):

```text
  GetMode +0x40f55c fnv1a32 0x07fe6acc bytes 064880b57844006800af18b1bde88040d7f718bb4ff0ff3080bd00bf48fdfd00
  global +0x13ef2ac in .bss: True; tail +0x3e6ba0: push {r7, lr}; add r7, sp, #0; ldr r0, [r0, #0xc]; pop {r7, pc}
  Create +0x40f4c4 pc-relative targets ['0x13ef2ac', '0x136a320', '0x13ef2ac']
  viewUnified2 'cmp r0,#0x23; bhi; tbb' sites ['0x45188e']; call before: ['blx #0x154278']
  34 language lists; language -> menu value -> list:
   0:1:English, 1:0:Japanese, 2:2:French, 3:7:German, 4:3:Spanish, 5:4:Italian, 6:8:Portuguese, 7:5:Chinese_Simplified, 8:6:Chinese_Traditional, 9:19:Arabic, 10:18:Korean, 11:9:Dutch, 12:10:Russian, 13:21:Thai, 14:20:Persian, 15:17:Hungarian, 16:16:Czech, 17:15:Polish, 18:11:Swedish, 19:13:Norwegian, 20:23:Turkish, 21:22:Greek, 22:26:Romanian, 23:24:Malay, 24:27:Indonesian, 25:14:Finnish, 26:28:Croatian, 27:12:Danish, 28:29:Bulgarian, 29:30:Vietnamese, 30:31:Ukranian, 31:32:BrazilianPortuguese, 32:33:CanadianFrench, 33:None:-, 34:None:-, 35:25:Hindi
  GetMode +0x40f4e4 fnv1a32 0x5de2295d bytes 064880b57844006800af18b1bde88040d7f718bb4ff0ff3080bd00bf0007fe00
  global +0x13efbec in .bss: True; tail +0x3e6b28: push {r7, lr}; add r7, sp, #0; ldr r0, [r0, #0xc]; pop {r7, pc}
  Create +0x40f44c pc-relative targets ['0x13efbec', '0x136ac60', '0x13efbec']
  viewUnified2 'cmp r0,#0x23; bhi; tbb' sites ['0x45188e']; call before: ['blx #0x154278']
  34 language lists; language -> menu value -> list:
   (the same line as for 8.2.5.7)
  GetMode +0x14f6c8 fnv1a32 0x8cc0fdb7 bytes 064880b57844006800af18b1bde88040d6f726bc4ff0ff3080bd00bf2ce52701
  global +0x13cdbfc in .bss: True; tail +0x125f28: push {r7, lr}; add r7, sp, #0; ldr r0, [r0, #0xc]; pop {r7, pc}
  Create +0x14f630 pc-relative targets ['0x13cdbfc', '0x1350bb0', '0x13cdbfc']
  viewUnified2 'cmp r0,#0x23; bhi; tbb' sites ['0x455966']; call before: ['blx #0x1544a0']
  34 language lists; language -> menu value -> list:
   (the same line as for 8.2.5.7)
```

The middle `Create` target is the GOT base, used for the flag byte. The `blx` before the `tbb` goes to
the PLT entry of `_ZN13LkmLanguageIF7GetModeEv` (`.rel.plt`). The `LangToData`, `global.xdb` and
caller searches of the Method section are not in this script.
