//! BIONZ XR eMMC tools: AES-XTS key derivation, EXBL `boot0` decryption, SDM2 partition table
//! and partition decryption.
//!
//! Port of `scripts/parse_emmc_boot0.py` and `scripts/parse_emmc_partitions.py` from
//! DavidBuchanan314/ILCE-7M4-RE (`38edb6da`, ILCE-7M4), extended with the ILCE-6700 key-index
//! source `crypt-emmc.ko`.
//!
//! Usage:
//!   a6700-emmc key   --mira ROM (--boot0 | --loader ESRAM | --crypt-emmc KO)
//!         derive the 64-byte XTS key; prints only SHA-256 fingerprints, never key bytes
//!   a6700-emmc boot0 --mira ROM --image BOOT0 --out FILE
//!         decrypt the eMMC loader out of an `EXBL` boot0 image like the mask ROM does;
//!         output = header (0x800 bytes) + decrypted loader, loadable at 0xFE040000
//!   a6700-emmc sdm2  IMAGE
//!         list the SDM2 partition table of a raw eMMC user-area image (plain sector 0)
//!   a6700-emmc parts --mira ROM (--loader ESRAM | --crypt-emmc KO) --image EMMC --out-dir DIR
//!                    [--only N]
//!         decrypt each valid SDM2 partition to DIR/nflashaN (existing files are refused)
//!   a6700-emmc xts   --mira ROM (--loader ESRAM | --crypt-emmc KO) --in FILE --out FILE
//!                    --sector N (--encrypt | --decrypt)
//!         en- or decrypt a sector-aligned file whose first sector is absolute sector N
//!
//! Build: `cargo build --release` (tests: `cargo test`).
//!
//! Inputs (none is tracked; all stay git-ignored):
//! * `--mira`: the 48 KiB AP mask ROM at 0xFFFF0000. The A7IV `CXD90057_Mira_0xFFFF0000.bin`
//!   is in `artifacts/upstream/ilce-7m4-re-38edb6da/bootrom/`. No a6700 AP ROM dump exists; using
//!   the A7IV ROM for a6700 data assumes the scramble pad is shared [A].
//! * `--crypt-emmc`: `artifacts/firmware/a6700-2.00/kmod/kmod/crypt-emmc.ko` (update 2.00).
//! * `--loader`: a decrypted eMMC loader (`boot0` output), e.g. upstream `esram_0xfe040000.bin`.
//!
//! Contracts and labels:
//! * [W A7IV] Key = 64 bytes gathered from the ROM scramble pad `0xFFFFB800..0xFFFFBBFF`
//!   (ROM file `0xB800..0xBBFF`) at 64 indices. `boot0`: the indices are the 64 u32 at ROM
//!   `0x6984`. Partitions: the indices are `u32 >> 16` of the 64 words at loader `0x239B0`.
//! * [O a6700] `crypt-emmc.ko` (`cryptEmmc_setKeyCovertly` + the helper at `.text+0`) reads the
//!   pad at `0xFFFFFFFFFFFFB800` through a two-entry pointer table at `.rodata+0`
//!   (relocations in `.rela.rodata`), one per 32-byte half; each table holds 32 entries
//!   `{u16 0, u16 index <= 0x3FF}`. On the 2.00 module the 64 indices equal the A7IV loader
//!   table [O, compared by this tool's `key` fingerprints].
//! * [W A7IV] XTS: AES-256-XTS, data key `key[..32]`, tweak key `key[32..]`, tweak = absolute
//!   sector number, 16 bytes little-endian, data unit 512 bytes.
//! * [W A7IV] SDM2 (`block/partitions/sdm2_partition_table.h`): magic `8246`, version `2.00`,
//!   count at +8, entries at `32 + 16 * i` = {start, count, type (4 ext2, 5 FAT, 6 WBI2),
//!   flags (bit 0 valid)}; device name `nflasha{i + 1}`.

mod aes;

use aes::{Xts, SECTOR};
use sha2::{Digest, Sha256};
use std::fs::{self, File, OpenOptions};
use std::io::{Read, Seek, SeekFrom, Write};
use std::path::{Path, PathBuf};
use std::process::ExitCode;

type Res<T> = Result<T, String>;

const ROM_SIZE: usize = 0xC000;
const PAD_OFF: usize = 0xB800;
const PAD_LEN: usize = 0x400;
const BOOT0_TABLE: usize = 0x6984;
const LOADER_TABLE: usize = 0x239B0;
const A7IV_MIRA_SHA256: &str = "f93eaef410a47ec65f3487cd1edf63e1982df77163f3461206118ba5d6ee3fc3";
const A6700_CRYPT_EMMC_200_SHA256: &str =
    "521589c8eac8b851f1cab29f95f449c7bbaf31639a01331d3bf0ca8866b488b8";

fn u16le(b: &[u8], o: usize) -> u16 {
    u16::from_le_bytes([b[o], b[o + 1]])
}
fn u32le(b: &[u8], o: usize) -> u32 {
    u32::from_le_bytes(b[o..o + 4].try_into().unwrap())
}
fn u64le(b: &[u8], o: usize) -> u64 {
    u64::from_le_bytes(b[o..o + 8].try_into().unwrap())
}
fn sha_hex(b: &[u8]) -> String {
    Sha256::digest(b).iter().map(|x| format!("{x:02x}")).collect()
}
fn read(p: &Path) -> Res<Vec<u8>> {
    fs::read(p).map_err(|e| format!("cannot read {}: {e}", p.display()))
}
fn create_new(p: &Path) -> Res<File> {
    OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(p)
        .map_err(|e| format!("cannot create {} (existing outputs are refused): {e}", p.display()))
}

/// Where the 64 pad indices come from.
enum KeySource {
    Boot0,
    Loader(Vec<u8>),
    CryptEmmc(Vec<u8>),
}

fn rom_pad(rom: &[u8]) -> Res<&[u8]> {
    if rom.len() != ROM_SIZE {
        return Err(format!("mask ROM must be {ROM_SIZE:#x} bytes, got {:#x}", rom.len()));
    }
    Ok(&rom[PAD_OFF..PAD_OFF + PAD_LEN])
}

fn indices(rom: &[u8], src: &KeySource) -> Res<Vec<usize>> {
    let idx: Vec<usize> = match src {
        KeySource::Boot0 => (0..64).map(|i| u32le(rom, BOOT0_TABLE + 4 * i) as usize).collect(),
        KeySource::Loader(l) => {
            if l.len() < LOADER_TABLE + 0x100 {
                return Err(format!("loader too short for the index table at {LOADER_TABLE:#x}"));
            }
            (0..64).map(|i| (u32le(l, LOADER_TABLE + 4 * i) >> 16) as usize).collect()
        }
        KeySource::CryptEmmc(ko) => crypt_emmc_indices(ko)?,
    };
    if let Some(bad) = idx.iter().find(|&&i| i >= PAD_LEN) {
        return Err(format!("pad index {bad:#x} out of range (max {:#x})", PAD_LEN - 1));
    }
    Ok(idx)
}

fn derive_key(rom: &[u8], src: &KeySource) -> Res<[u8; 64]> {
    let pad = rom_pad(rom)?;
    let idx = indices(rom, src)?;
    Ok(core::array::from_fn(|i| pad[idx[i]]))
}

struct Section {
    name: String,
    off: usize,
    size: usize,
}

/// Minimal ELF64 little-endian section reader.
fn elf_sections(elf: &[u8]) -> Res<Vec<Section>> {
    if elf.len() < 0x40 || &elf[..4] != b"\x7fELF" || elf[4] != 2 || elf[5] != 1 {
        return Err("not an ELF64 little-endian file".into());
    }
    let shoff = u64le(elf, 0x28) as usize;
    let shentsize = u16le(elf, 0x3A) as usize;
    let shnum = u16le(elf, 0x3C) as usize;
    let shstrndx = u16le(elf, 0x3E) as usize;
    if shentsize != 0x40 || shoff + shnum * shentsize > elf.len() || shstrndx >= shnum {
        return Err("bad ELF section header table".into());
    }
    let raw: Vec<(usize, usize, usize)> = (0..shnum)
        .map(|i| {
            let h = shoff + i * shentsize;
            (u32le(elf, h) as usize, u64le(elf, h + 0x18) as usize, u64le(elf, h + 0x20) as usize)
        })
        .collect();
    let (_, stroff, strsize) = raw[shstrndx];
    let mut out = Vec::new();
    for (name, off, size) in raw {
        let start = stroff + name;
        if start >= stroff + strsize || stroff + strsize > elf.len() {
            return Err("bad section name offset".into());
        }
        let end = elf[start..].iter().position(|&b| b == 0).map(|p| start + p).unwrap_or(start);
        out.push(Section { name: String::from_utf8_lossy(&elf[start..end]).into_owned(), off, size });
    }
    Ok(out)
}

/// The 64 pad indices of `cryptEmmc_setKeyCovertly`: `.rodata+0` and `.rodata+8` are relocated
/// pointers (section symbol `.rodata` + addend) to two tables of 32 `{u16 0, u16 index}`.
fn crypt_emmc_indices(ko: &[u8]) -> Res<Vec<usize>> {
    let secs = elf_sections(ko)?;
    let find = |n: &str| {
        secs.iter()
            .position(|s| s.name == n)
            .ok_or_else(|| format!("crypt-emmc.ko has no {n} section"))
    };
    let ro_i = find(".rodata")?;
    let rela = &secs[find(".rela.rodata")?];
    let symtab = &secs[find(".symtab")?];
    let ro = &secs[ro_i];
    if rela.off + rela.size > ko.len() || ro.off + ro.size > ko.len() {
        return Err("section outside the file".into());
    }
    let mut targets = [None, None];
    for k in 0..rela.size / 24 {
        let r = rela.off + 24 * k;
        let (r_off, r_info, addend) = (u64le(ko, r), u64le(ko, r + 8), u64le(ko, r + 16) as i64);
        if r_off > 8 || r_off % 8 != 0 {
            continue;
        }
        let sym = symtab.off + 24 * (r_info >> 32) as usize;
        if sym + 24 > symtab.off + symtab.size {
            return Err("relocation symbol outside .symtab".into());
        }
        let (shndx, value) = (u16le(ko, sym + 6) as usize, u64le(ko, sym + 8));
        if shndx != ro_i {
            return Err(format!(".rodata+{r_off:#x} does not point into .rodata"));
        }
        targets[(r_off / 8) as usize] = Some((value as i64 + addend) as usize);
    }
    let mut idx = Vec::with_capacity(64);
    for (half, t) in targets.iter().enumerate() {
        let t = t.ok_or_else(|| format!("no relocation for key-table pointer {half}"))?;
        if t + 32 * 4 > ro.size {
            return Err(format!("key table {half} at .rodata+{t:#x} overruns .rodata"));
        }
        for j in 0..32 {
            let e = ro.off + t + 4 * j;
            let (hi, off) = (u16le(ko, e), u16le(ko, e + 2) as usize);
            // The module's helper refuses the same shapes (hi != 0, off > 0x3FF).
            if hi != 0 || off >= PAD_LEN {
                return Err(format!("key table {half} entry {j} is not {{0, <=0x3FF}}"));
            }
            idx.push(off);
        }
    }
    Ok(idx)
}

fn fingerprint(key: &[u8; 64]) -> String {
    format!(
        "key sha256 {}  (half0 {}, half1 {})",
        &sha_hex(key)[..16],
        &sha_hex(&key[..32])[..16],
        &sha_hex(&key[32..])[..16]
    )
}

struct Args {
    v: Vec<String>,
}

impl Args {
    fn opt(&mut self, name: &str) -> Option<String> {
        let i = self.v.iter().position(|a| a == name)?;
        if i + 1 >= self.v.len() {
            return None;
        }
        let val = self.v.remove(i + 1);
        self.v.remove(i);
        Some(val)
    }
    fn req(&mut self, name: &str) -> Res<String> {
        self.opt(name).ok_or_else(|| format!("missing {name} VALUE"))
    }
    fn flag(&mut self, name: &str) -> bool {
        match self.v.iter().position(|a| a == name) {
            Some(i) => {
                self.v.remove(i);
                true
            }
            None => false,
        }
    }
    fn done(&self) -> Res<()> {
        if self.v.is_empty() {
            Ok(())
        } else {
            Err(format!("unknown arguments: {:?}", self.v))
        }
    }
}

fn load_rom(a: &mut Args) -> Res<Vec<u8>> {
    let rom = read(Path::new(&a.req("--mira")?))?;
    rom_pad(&rom)?;
    let sha = sha_hex(&rom);
    let id = if sha == A7IV_MIRA_SHA256 { "A7IV CXD90057 Mira [W]" } else { "unknown ROM" };
    eprintln!("mask ROM sha256 {sha} ({id})");
    Ok(rom)
}

fn key_source(a: &mut Args, allow_boot0: bool) -> Res<KeySource> {
    let mut srcs = Vec::new();
    if allow_boot0 && a.flag("--boot0") {
        srcs.push(KeySource::Boot0);
    }
    if let Some(p) = a.opt("--loader") {
        srcs.push(KeySource::Loader(read(Path::new(&p))?));
    }
    if let Some(p) = a.opt("--crypt-emmc") {
        let ko = read(Path::new(&p))?;
        let sha = sha_hex(&ko);
        let id = if sha == A6700_CRYPT_EMMC_200_SHA256 { "a6700 2.00" } else { "unknown version" };
        eprintln!("crypt-emmc.ko sha256 {sha} ({id})");
        srcs.push(KeySource::CryptEmmc(ko));
    }
    if srcs.len() != 1 {
        return Err("give exactly one key source (--boot0, --loader or --crypt-emmc)".into());
    }
    Ok(srcs.pop().unwrap())
}

fn cmd_key(mut a: Args) -> Res<()> {
    let rom = load_rom(&mut a)?;
    let src = key_source(&mut a, true)?;
    a.done()?;
    println!("{}", fingerprint(&derive_key(&rom, &src)?));
    Ok(())
}

/// Decrypt `boot0` like the mask ROM: header 0x800 bytes + `[0x74]` bytes from sector `[0x68]`.
fn decrypt_boot0(rom: &[u8], boot0: &[u8]) -> Res<Vec<u8>> {
    if boot0.len() < 0x800 || &boot0[..4] != b"EXBL" {
        return Err("boot0 image does not start with EXBL".into());
    }
    let start = u32le(boot0, 0x68) as usize;
    let load = u32le(boot0, 0x6C);
    let len = u32le(boot0, 0x74) as usize;
    println!(
        "start_sector {start:#x}  load {load:#x}  length {len:#x}  entry {:#x}",
        u32le(boot0, 0x78)
    );
    if load != 0xFE04_0800 {
        return Err(format!("load address {load:#x} is not 0xFE040800 (header+loader concat)"));
    }
    if len % SECTOR != 0 || start * SECTOR + len > boot0.len() {
        return Err("loader range is not whole sectors inside the image".into());
    }
    let xts = Xts::new(&derive_key(rom, &KeySource::Boot0)?);
    let mut out = boot0[..0x800].to_vec();
    let mut enc = boot0[start * SECTOR..start * SECTOR + len].to_vec();
    for (i, s) in enc.chunks_exact_mut(SECTOR).enumerate() {
        xts.sector((start + i) as u64, s, false);
    }
    out.extend_from_slice(&enc);
    Ok(out)
}

fn cmd_boot0(mut a: Args) -> Res<()> {
    let rom = load_rom(&mut a)?;
    let image = read(Path::new(&a.req("--image")?))?;
    let out = PathBuf::from(a.req("--out")?);
    a.done()?;
    let data = decrypt_boot0(&rom, &image)?;
    create_new(&out)?.write_all(&data).map_err(|e| e.to_string())?;
    println!("wrote {} ({:#x} bytes, sha256 {})", out.display(), data.len(), sha_hex(&data));
    Ok(())
}

#[derive(Debug, PartialEq)]
struct Part {
    index: usize,
    start: u64,
    count: u64,
    ptype: u32,
    flags: u32,
}

fn parse_sdm2(sec0: &[u8]) -> Res<Vec<Part>> {
    if sec0.len() < SECTOR || &sec0[..4] != b"8246" || &sec0[4..8] != b"2.00" {
        return Err("no SDM2 table (magic \"8246\", version \"2.00\") in sector 0".into());
    }
    let n = u32le(sec0, 8) as usize;
    if 32 + 16 * n > SECTOR {
        return Err(format!("SDM2 count {n} does not fit in sector 0"));
    }
    Ok((0..n)
        .map(|i| {
            let e = 32 + 16 * i;
            Part {
                index: i,
                start: u32le(sec0, e) as u64,
                count: u32le(sec0, e + 4) as u64,
                ptype: u32le(sec0, e + 8),
                flags: u32le(sec0, e + 12),
            }
        })
        .collect())
}

fn type_name(t: u32) -> &'static str {
    match t {
        4 => "ext2",
        5 => "FAT",
        6 => "WBI2",
        _ => "unknown",
    }
}

fn read_sector0(path: &Path) -> Res<Vec<u8>> {
    let mut f = File::open(path).map_err(|e| format!("cannot open {}: {e}", path.display()))?;
    let mut s = vec![0u8; SECTOR];
    f.read_exact(&mut s).map_err(|e| e.to_string())?;
    Ok(s)
}

fn cmd_sdm2(mut a: Args) -> Res<()> {
    if a.v.len() != 1 {
        return Err("usage: a6700-emmc sdm2 IMAGE".into());
    }
    let img = PathBuf::from(a.v.remove(0));
    for p in parse_sdm2(&read_sector0(&img)?)? {
        println!(
            "nflasha{:<3} start {:#010x}  count {:#010x}  type {} ({})  flags {:#x}{}",
            p.index + 1,
            p.start,
            p.count,
            p.ptype,
            type_name(p.ptype),
            p.flags,
            if p.flags & 1 == 0 { "  [not valid]" } else { "" }
        );
    }
    Ok(())
}

/// Stream `count` sectors from absolute sector `start` of `src` through XTS into `dst`.
fn xts_stream(xts: &Xts, src: &mut File, dst: &mut File, start: u64, count: u64, enc: bool) -> Res<()> {
    src.seek(SeekFrom::Start(start * SECTOR as u64)).map_err(|e| e.to_string())?;
    let mut buf = vec![0u8; SECTOR * 256];
    let mut done = 0u64;
    while done < count {
        let n = ((count - done) as usize).min(256);
        let chunk = &mut buf[..n * SECTOR];
        src.read_exact(chunk).map_err(|e| format!("short read at sector {}: {e}", start + done))?;
        for (i, s) in chunk.chunks_exact_mut(SECTOR).enumerate() {
            xts.sector(start + done + i as u64, s, enc);
        }
        dst.write_all(chunk).map_err(|e| e.to_string())?;
        done += n as u64;
    }
    Ok(())
}

fn cmd_parts(mut a: Args) -> Res<()> {
    let rom = load_rom(&mut a)?;
    let src = key_source(&mut a, false)?;
    let img = PathBuf::from(a.req("--image")?);
    let dir = PathBuf::from(a.req("--out-dir")?);
    let only = a.opt("--only").map(|s| s.parse::<usize>()).transpose().map_err(|e| e.to_string())?;
    a.done()?;
    let xts = Xts::new(&derive_key(&rom, &src)?);
    let parts = parse_sdm2(&read_sector0(&img)?)?;
    let mut f = File::open(&img).map_err(|e| e.to_string())?;
    for p in parts.iter().filter(|p| p.flags & 1 != 0) {
        if only.is_some_and(|n| n != p.index + 1) {
            continue;
        }
        let out = dir.join(format!("nflasha{}", p.index + 1));
        let mut o = create_new(&out)?;
        xts_stream(&xts, &mut f, &mut o, p.start, p.count, false)?;
        println!("{}: {} sectors from {:#x} ({})", out.display(), p.count, p.start, type_name(p.ptype));
    }
    Ok(())
}

fn cmd_xts(mut a: Args) -> Res<()> {
    let rom = load_rom(&mut a)?;
    let src = key_source(&mut a, false)?;
    let inp = PathBuf::from(a.req("--in")?);
    let out = PathBuf::from(a.req("--out")?);
    let start: u64 = a.req("--sector")?.parse().map_err(|e| format!("--sector: {e}"))?;
    let (enc, dec) = (a.flag("--encrypt"), a.flag("--decrypt"));
    a.done()?;
    if enc == dec {
        return Err("give exactly one of --encrypt / --decrypt".into());
    }
    let len = fs::metadata(&inp).map_err(|e| e.to_string())?.len();
    if len % SECTOR as u64 != 0 {
        return Err(format!("{} is not a whole number of 512-byte sectors", inp.display()));
    }
    let xts = Xts::new(&derive_key(&rom, &src)?);
    let mut i = File::open(&inp).map_err(|e| e.to_string())?;
    let mut o = create_new(&out)?;
    // xts_stream seeks to start*512 in the source; here the file holds only the range itself.
    let mut buf = vec![0u8; SECTOR];
    for s in 0..len / SECTOR as u64 {
        i.read_exact(&mut buf).map_err(|e| e.to_string())?;
        xts.sector(start + s, &mut buf, enc);
        o.write_all(&buf).map_err(|e| e.to_string())?;
    }
    println!("wrote {} ({} sectors from sector {start})", out.display(), len / SECTOR as u64);
    Ok(())
}

fn main() -> ExitCode {
    let mut v: Vec<String> = std::env::args().skip(1).collect();
    if v.is_empty() || v[0] == "-h" || v[0] == "--help" {
        eprintln!("usage: a6700-emmc key|boot0|sdm2|parts|xts ...  (see the crate docs in src/main.rs)");
        return ExitCode::from(2);
    }
    let cmd = v.remove(0);
    let a = Args { v };
    let r = match cmd.as_str() {
        "key" => cmd_key(a),
        "boot0" => cmd_boot0(a),
        "sdm2" => cmd_sdm2(a),
        "parts" => cmd_parts(a),
        "xts" => cmd_xts(a),
        _ => Err(format!("unknown command {cmd}")),
    };
    match r {
        Ok(()) => ExitCode::SUCCESS,
        Err(e) => {
            eprintln!("a6700-emmc: {e}");
            ExitCode::FAILURE
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Constructed ROM: pad byte i = i ^ 0x5A, boot0 table = identity 0..63.
    fn rom() -> Vec<u8> {
        let mut r = vec![0u8; ROM_SIZE];
        for i in 0..PAD_LEN {
            r[PAD_OFF + i] = (i as u8) ^ 0x5A;
        }
        for i in 0..64 {
            r[BOOT0_TABLE + 4 * i..BOOT0_TABLE + 4 * i + 4].copy_from_slice(&(i as u32).to_le_bytes());
        }
        r
    }

    /// Constructed relocatable ELF64 with `.rodata` = {ptr0, ptr1, table0 @0x10, table1 @0x90}.
    fn ko(idx: &[u16; 64], bad: bool) -> Vec<u8> {
        let mut ro = vec![0u8; 0x110];
        for (j, &x) in idx.iter().enumerate() {
            let e = if j < 32 { 0x10 + 4 * j } else { 0x90 + 4 * (j - 32) };
            ro[e + 2..e + 4].copy_from_slice(&x.to_le_bytes());
        }
        if bad {
            ro[0x10] = 1;
        }
        // symtab: null + section symbol for section 1 (.rodata)
        let mut sym = vec![0u8; 48];
        sym[24 + 4] = 3; // STT_SECTION
        sym[24 + 6..24 + 8].copy_from_slice(&1u16.to_le_bytes());
        let mut rela = Vec::new();
        for (off, add) in [(0u64, 0x10u64), (8, 0x90)] {
            rela.extend_from_slice(&off.to_le_bytes());
            rela.extend_from_slice(&((1u64 << 32) | 257).to_le_bytes());
            rela.extend_from_slice(&add.to_le_bytes());
        }
        let shstr = b"\0.rodata\0.rela.rodata\0.symtab\0.shstrtab\0".to_vec();
        let names = [0u32, 1, 9, 22, 30];
        let bodies = [Vec::new(), ro, rela, sym, shstr];
        let mut elf = vec![0u8; 0x40];
        elf[..6].copy_from_slice(b"\x7fELF\x02\x01");
        let mut offs = Vec::new();
        for b in &bodies {
            offs.push(elf.len());
            elf.extend_from_slice(b);
        }
        let shoff = elf.len();
        for i in 0..5 {
            let mut h = [0u8; 0x40];
            h[..4].copy_from_slice(&names[i].to_le_bytes());
            h[0x18..0x20].copy_from_slice(&(offs[i] as u64).to_le_bytes());
            h[0x20..0x28].copy_from_slice(&(bodies[i].len() as u64).to_le_bytes());
            elf.extend_from_slice(&h);
        }
        elf[0x28..0x30].copy_from_slice(&(shoff as u64).to_le_bytes());
        elf[0x3A..0x3C].copy_from_slice(&0x40u16.to_le_bytes());
        elf[0x3C..0x3E].copy_from_slice(&5u16.to_le_bytes());
        elf[0x3E..0x40].copy_from_slice(&4u16.to_le_bytes());
        elf
    }

    #[test]
    fn crypt_emmc_table_matches_loader_table() {
        let idx: [u16; 64] = core::array::from_fn(|i| ((i * 37 + 5) % 0x400) as u16);
        let from_ko = crypt_emmc_indices(&ko(&idx, false)).unwrap();
        assert_eq!(from_ko, idx.map(|x| x as usize).to_vec());
        let mut loader = vec![0u8; LOADER_TABLE + 0x100];
        for i in 0..64 {
            let w = (idx[i] as u32) << 16 | 0xBEEF;
            loader[LOADER_TABLE + 4 * i..LOADER_TABLE + 4 * i + 4].copy_from_slice(&w.to_le_bytes());
        }
        let r = rom();
        let k1 = derive_key(&r, &KeySource::CryptEmmc(ko(&idx, false))).unwrap();
        let k2 = derive_key(&r, &KeySource::Loader(loader)).unwrap();
        assert_eq!(k1, k2);
        assert_eq!(k1[1], (idx[1] as u8) ^ 0x5A);
    }

    #[test]
    fn crypt_emmc_refuses_bad_entry() {
        let idx = [0u16; 64];
        assert!(crypt_emmc_indices(&ko(&idx, true)).unwrap_err().contains("entry 0"));
    }

    #[test]
    fn boot0_roundtrip() {
        let r = rom();
        let key = derive_key(&r, &KeySource::Boot0).unwrap();
        let xts = Xts::new(&key);
        let mut img = vec![0u8; 8 * SECTOR];
        img[..4].copy_from_slice(b"EXBL");
        img[0x68..0x6C].copy_from_slice(&4u32.to_le_bytes());
        img[0x6C..0x70].copy_from_slice(&0xFE04_0800u32.to_le_bytes());
        img[0x74..0x78].copy_from_slice(&(2 * SECTOR as u32).to_le_bytes());
        let plain: Vec<u8> = (0..2 * SECTOR).map(|i| (i * 7) as u8).collect();
        let mut enc = plain.clone();
        for (i, s) in enc.chunks_exact_mut(SECTOR).enumerate() {
            xts.sector(4 + i as u64, s, true);
        }
        img[4 * SECTOR..6 * SECTOR].copy_from_slice(&enc);
        let out = decrypt_boot0(&r, &img).unwrap();
        assert_eq!(&out[..0x800], &img[..0x800]);
        assert_eq!(&out[0x800..], &plain[..]);
    }

    #[test]
    fn sdm2_table() {
        let mut s = vec![0u8; SECTOR];
        s[..8].copy_from_slice(b"82462.00");
        s[8..12].copy_from_slice(&2u32.to_le_bytes());
        for (i, w) in [[0x100u32, 0x20, 4, 1], [0x200, 0x40, 5, 0]].iter().enumerate() {
            for (k, x) in w.iter().enumerate() {
                s[32 + 16 * i + 4 * k..32 + 16 * i + 4 * k + 4].copy_from_slice(&x.to_le_bytes());
            }
        }
        let p = parse_sdm2(&s).unwrap();
        assert_eq!(p[0], Part { index: 0, start: 0x100, count: 0x20, ptype: 4, flags: 1 });
        assert_eq!(p[1].flags & 1, 0);
        s[0] = b'9';
        assert!(parse_sdm2(&s).is_err());
    }

    #[test]
    fn rom_size_and_index_range_checked() {
        assert!(rom_pad(&[0u8; 16]).is_err());
        let mut r = rom();
        r[BOOT0_TABLE..BOOT0_TABLE + 4].copy_from_slice(&0x400u32.to_le_bytes());
        assert!(derive_key(&r, &KeySource::Boot0).is_err());
    }
}
