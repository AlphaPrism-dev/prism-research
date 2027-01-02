//! Build and parse the BIONZ XR `EXBL` boot images of the ILCE-6700 CP.
//!
//! Usage:
//!   a6700-cp-exbl nor   --firmware-tar TAR --fw DIR --out FILE [--ldrbkup FILE]
//!         64 MiB OctalSPI NOR image for the Cetus-class mask ROM (`cp-ospi-flash-image`)
//!   a6700-cp-exbl stage --fw DIR --out FILE [--ldrbkup FILE] [--skip-ddr-training]
//!         eSRAM stage image for `--preload 0xFE040000` (loader_spi.bin, ROM bypassed)
//!   a6700-cp-exbl show  FILE
//!         print the header, the information section and the six records
//!
//! Build: `cargo build --release` (tests: `cargo test`). Inputs:
//! * `--firmware-tar`: the update package `artifacts/firmware/a6700-2.00/firmware.tar`; its
//!   member `0750_nor_loader/loader_nor.tar` holds `pformat_config.txt` and `loader_nor.bin`.
//! * `--fw`: the CP firmware folder `artifacts/a6700-boot/cp-fw` (`DGU.bin_`, `MIS.bin`,
//!   `pcie_phy_fw.bin`, `cpapp-b.bin`, `loader_spi.bin`).
//! Every input is checked against the pinned SHA-256 values below; a mismatch is refused.
//!
//! Layout and labels:
//! * [O] `pformat_config.txt` (a6700 update 2.00) declares the NOR layout: `load_param`
//!   (awake region: start sector 4, `0x21800` bytes to `0xFE040800`, entry `0xFE049000`) and one
//!   `file_param` per member (start sector, sector count, load address, `ldrinfo` record slot).
//!   `nor` places every member at `start * 512` over 0xFF fill.
//! * [W] The header shape is the A7IV eMMC `boot0` header (DavidBuchanan314/ILCE-7M4-RE
//!   `38edb6da`): magic `EXBL`, information section `0x68` source / `0x6C` load address /
//!   `0x74` length / `0x78` entry, and six `0x40`-byte records at `0x40 * i` (i = 1..6;
//!   `+0x0` start sector, `+0x4` sector count, `+0x10` load address, `+0x20` file name). The A7IV
//!   records 2/3/4/6 are DGU/MIS/LdrBkup/PCIe PHY, which is pformat `ldrinfo` 0/1/2/4, so record
//!   `i = ldrinfo + 2` [I]; the a6700 `loader_nor.bin` reads `0xFE040040 + (i-1)*0x40` +0/+4/+0x10
//!   for i = 1..6 and `0xFE040110` (functions at file `0xDB58..0xDBDC`) [O].
//! * [O, Cetus ROM 0xFFFF3F64..0xFFFF40D0] the ROM reads the 0x800-byte header from NOR offset 0
//!   to `0xFE040000`, refuses an all-0 or all-FF header, then reads `[0x74]` bytes from NOR
//!   offset `[0x68]` to `[0x6C]`. `[0x68]` goes unchanged into the OSPI indirect-read start
//!   address register (`0xFFFF0754`), so it is a byte offset: `awake_start * 512`.
//! * [O, Cetus ROM 0xFFFF4048..0xFFFF40C4] header bytes `0x240..0x245` select the read mode;
//!   all zero is the plain single read that the header itself is read with.
//! * [O, Cetus ROM 0xFFFF40F8..0xFFFF4144] header words `0x280..0x28C` equal to `PLAIN_MARKER`
//!   skip decryption. The camera's NOR holds `enc = 1` members encrypted; this image is
//!   plaintext with the marker [A: constructed input].
//! * [A] `LdrBkup.bin` (backup-value bank, `LdrBkupList.txt` lists its ids) is in no input:
//!   without `--ldrbkup` its slot holds the empty bank `{"BKSB", 0}` (magic [W]).
//! * [W] Header words without an a6700 source (`0x10`, `0x20..0x28`, `0x30`, `0x54`, `0x64`)
//!   keep the A7IV values. [A] 64 MiB image: the RDID the CP model answers (C2 80 3A,
//!   MX25UM51245G, 512 Mbit) [W, upstream payload flash table].

use sha2::{Digest, Sha256};
use std::collections::BTreeMap;
use std::env;
use std::fs;
use std::process::ExitCode;

pub const BASE: u32 = 0xFE04_0000;
pub const HDR: usize = 0x800;
pub const SECTOR: usize = 512;
pub const ENTRY: u32 = 0xFE04_9000;
pub const NOR_SIZE: usize = 64 << 20;
pub const PLAIN_MARKER: [u32; 4] = [0x8CB1_02DC, 0x0CF2_9719, 0x2CF2_5621, 0x7931_7729];

pub const NOR_TAR_MEMBER: &str = "0750_nor_loader/loader_nor.tar";
pub const NOR_TAR_SHA256: &str = "1edaab7c63196e84a941f5f2ad9595705e20d3e934735d9bcb20279b57f86d8a";
pub const PFORMAT_SHA256: &str = "21cd5b29dd165c322f5b00bb057802c377ff94af15f95881e150a32130302ece";
pub const LOADER_NOR_SHA256: &str = "5887ce4e6ca5fe1acdf6b675457f70e9798c61686f1d62c95190158855c96b22";
/// pformat path -> (cp-fw file name, SHA-256); the files are the nflasha8 FAT12 copies (E9356).
pub const CP_FW_SOURCES: [(&str, &str, &str); 4] = [
    ("DGU.bin", "DGU.bin_", "39eeb6d572a060149194463507800ed66b866a20dceb8ed49b01a04eb6fb2ba7"),
    ("MIS.bin", "MIS.bin", "4cd3e9bc3a0a4aec4793bff77e7ca4dccdba8637212cd632cdc5ecbe550daf98"),
    ("pcie_phy_fw.bin", "pcie_phy_fw.bin", "963669fdc92d57141fa41095ecd7c5a1b972162d2e699a702ebfc8b6c1ef64dc"),
    ("cpapp-b.bin", "cpapp-b.bin", "61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559"),
];
pub const LDRBKUP: &str = "LdrBkup.bin";
pub const EMPTY_BKSB: &[u8] = b"BKSB\0\0\0\0";

fn put(b: &mut [u8], off: usize, v: u32) {
    b[off..off + 4].copy_from_slice(&v.to_le_bytes());
}

fn get(b: &[u8], off: usize) -> u32 {
    u32::from_le_bytes(b[off..off + 4].try_into().unwrap())
}

pub fn rec_off(i: usize) -> usize {
    0x40 * i
}

pub fn sha256_hex(data: &[u8]) -> String {
    Sha256::digest(data).iter().map(|b| format!("{b:02x}")).collect()
}

fn pinned(name: &str, data: &[u8], want: &str) -> Result<(), String> {
    let got = sha256_hex(data);
    if got != want {
        return Err(format!("{name}: sha256 {got} is not the pinned {want}"));
    }
    Ok(())
}

// ---------------------------------------------------------------- tar (ustar, read-only)

/// Regular-file members of an uncompressed (ustar or v7) tar, name -> bytes.
pub fn tar_members(tar: &[u8]) -> Result<BTreeMap<String, Vec<u8>>, String> {
    let mut out = BTreeMap::new();
    let mut off = 0;
    while off + 512 <= tar.len() {
        let h = &tar[off..off + 512];
        if h.iter().all(|&c| c == 0) {
            break;
        }
        let field = |a: usize, b: usize| -> String {
            h[a..b].iter().take_while(|&&c| c != 0).map(|&c| c as char).collect()
        };
        let size_txt = field(124, 136);
        let size = usize::from_str_radix(size_txt.trim(), 8).map_err(|_| format!("tar: bad size {size_txt:?} at {off:#x}"))?;
        let mut name = field(0, 100);
        if &h[257..262] == b"ustar" {
            let prefix = field(345, 500);
            if !prefix.is_empty() {
                name = format!("{prefix}/{name}");
            }
        }
        let typ = h[156];
        let start = off + 512;
        if start + size > tar.len() {
            return Err(format!("tar: member {name} runs past the end"));
        }
        if typ == b'0' || typ == 0 {
            out.insert(name, tar[start..start + size].to_vec());
        }
        off = start + size.div_ceil(512) * 512;
    }
    Ok(out)
}

// ---------------------------------------------------------------- pformat_config.txt

#[derive(Debug, Clone, PartialEq)]
pub struct LoadParam {
    pub awake_start: u32,
    pub awake_memaddr: u32,
    pub awake_entry: u32,
    pub awake_loadsize: u32,
    pub bp_entry: u32,
    pub bp_loadsize: u32,
}

#[derive(Debug, Clone, PartialEq)]
pub struct FileParam {
    pub path: String,
    pub load: u32,
    pub start: u32,
    pub size: u32,
    pub ldrinfo: Option<u32>,
    pub enc: u32,
    pub ddr: u32,
}

fn num(s: &str) -> Result<u32, String> {
    let t = s.trim();
    let r = if let Some(h) = t.strip_prefix("0x").or_else(|| t.strip_prefix("0X")) {
        u32::from_str_radix(h, 16)
    } else {
        t.parse()
    };
    r.map_err(|_| format!("pformat: bad number {t:?}"))
}

/// `(block name, key/value pairs)` for every `name { key = value ... }` block.
fn blocks(text: &str) -> Result<Vec<(String, BTreeMap<String, String>)>, String> {
    let clean: String = text.lines().map(|l| l.split('#').next().unwrap()).collect::<Vec<_>>().join("\n");
    let mut out = Vec::new();
    let mut rest = clean.as_str();
    while let Some(open) = rest.find('{') {
        let name = rest[..open].split_whitespace().last().unwrap_or("").to_string();
        let close = rest[open..].find('}').ok_or("pformat: unclosed block")? + open;
        let mut kv = BTreeMap::new();
        for line in rest[open + 1..close].lines() {
            if let Some((k, v)) = line.split_once('=') {
                kv.insert(k.trim().to_string(), v.trim().trim_matches('"').to_string());
            }
        }
        out.push((name, kv));
        rest = &rest[close + 1..];
    }
    Ok(out)
}

pub fn parse_pformat(text: &str) -> Result<(LoadParam, Vec<FileParam>), String> {
    let mut lp = None;
    let mut files = Vec::new();
    for (name, kv) in blocks(text)? {
        let req = |k: &str| kv.get(k).ok_or(format!("pformat {name}: missing {k}")).and_then(|v| num(v));
        let opt = |k: &str| kv.get(k).map(|v| num(v)).transpose();
        match name.as_str() {
            "load_param" => {
                lp = Some(LoadParam {
                    awake_start: req("awake_start")?,
                    awake_memaddr: req("awake_memaddr")?,
                    awake_entry: req("awake_entry")?,
                    awake_loadsize: req("awake_loadsize")?,
                    bp_entry: req("bp_entry")?,
                    bp_loadsize: req("bp_loadsize")?,
                })
            }
            "file_param" => files.push(FileParam {
                path: kv.get("path").ok_or("pformat file_param: missing path")?.clone(),
                load: req("load")?,
                start: req("start")?,
                size: opt("size")?.unwrap_or(0),
                ldrinfo: opt("ldrinfo")?,
                enc: opt("enc")?.unwrap_or(0),
                ddr: opt("ddr")?.unwrap_or(0),
            }),
            other => return Err(format!("pformat: unknown block {other:?}")),
        }
    }
    Ok((lp.ok_or("pformat: no load_param block")?, files))
}

// ---------------------------------------------------------------- images

fn header_common(img: &mut [u8], memaddr: u32, loadsize: u32) {
    img[..HDR].fill(0xFF);
    img[..0x200].fill(0);
    img[0..4].copy_from_slice(b"EXBL");
    put(img, 0x10, 4); // [W]
    for off in [0x20usize, 0x40] {
        put(img, off, 0x200); // [W]
        put(img, off + 4, memaddr);
        put(img, off + 8, loadsize);
    }
    put(img, 0x30, 4); // [W]
    put(img, 0x50, memaddr);
    put(img, 0x54, 0xFE06_7000); // [W] A7IV value, meaning [U]
    put(img, 0x64, 1); // [W]
    img[0x240..0x248].fill(0); // [O] ROM read mode: plain
    for (i, w) in PLAIN_MARKER.iter().enumerate() {
        put(img, 0x280 + 4 * i, *w);
    }
}

fn put_record(img: &mut [u8], i: usize, sector: u32, count: u32, load: u32, name: &str) -> Result<(), String> {
    if !(1..=6).contains(&i) || name.len() > 0x1F {
        return Err(format!("record {i} ({name}) does not fit the six-record table"));
    }
    let r = rec_off(i);
    if get(img, r) != 0 || get(img, r + 0x10) != 0 {
        return Err(format!("record {i} is assigned twice ({name})"));
    }
    put(img, r, sector);
    put(img, r + 4, count);
    put(img, r + 0x10, load);
    img[r + 0x20..r + 0x20 + name.len()].copy_from_slice(name.as_bytes());
    Ok(())
}

/// NOR image from the pformat layout. `data` maps the pformat path to its bytes; every member
/// must be present. Overlaps, oversized members and an inconsistent awake region are refused.
pub fn build_nor(lp: &LoadParam, files: &[FileParam], data: &BTreeMap<String, Vec<u8>>, size: usize) -> Result<Vec<u8>, String> {
    let mut img = vec![0xFFu8; size];
    header_common(&mut img, lp.awake_memaddr, lp.awake_loadsize);
    let src = lp.awake_start as usize * SECTOR;
    if lp.awake_memaddr != BASE + src as u32 {
        return Err(format!("awake_memaddr {:#x} != {BASE:#x} + awake_start*512", lp.awake_memaddr));
    }
    if !(lp.awake_memaddr..lp.awake_memaddr + lp.awake_loadsize).contains(&lp.awake_entry) {
        return Err("awake_entry lies outside the awake region".into());
    }
    put(&mut img, 0x68, src as u32);
    put(&mut img, 0x6C, lp.awake_memaddr);
    put(&mut img, 0x70, lp.bp_entry);
    put(&mut img, 0x74, lp.awake_loadsize);
    put(&mut img, 0x78, lp.awake_entry);
    put(&mut img, 0x7C, lp.bp_loadsize);
    let mut spans: Vec<(usize, usize, &str)> = vec![(0, HDR, "header")];
    for f in files {
        let blob = data.get(&f.path).ok_or(format!("{}: no bytes supplied", f.path))?;
        let off = f.start as usize * SECTOR;
        let count = if f.size == 0 { blob.len().div_ceil(SECTOR) as u32 } else { f.size };
        if blob.len() > count as usize * SECTOR {
            return Err(format!("{}: {} bytes exceed its {count:#x} sectors", f.path, blob.len()));
        }
        let end = off + blob.len();
        if end > size {
            return Err(format!("{}: ends at {end:#x}, past the {size:#x}-byte image", f.path));
        }
        if let Some(s) = spans.iter().find(|s| off < s.1 && s.0 < end) {
            return Err(format!("{} overlaps {}", f.path, s.2));
        }
        if (BASE..BASE + 0x0010_0000).contains(&f.load) && f.load != BASE + off as u32 {
            return Err(format!("{}: load {:#x} != {BASE:#x} + start*512", f.path, f.load));
        }
        spans.push((off, end, &f.path));
        img[off..end].copy_from_slice(blob);
        if let Some(k) = f.ldrinfo {
            put_record(&mut img, k as usize + 2, f.start, count, f.load, &f.path)?;
        }
    }
    let (lo, hi) = (src, src + lp.awake_loadsize as usize);
    let entry_off = (lp.awake_entry - BASE) as usize;
    if !spans.iter().any(|s| s.0 == entry_off && s.0 >= lo && s.1 <= hi) {
        return Err(format!("no member starts at the awake entry {:#x} inside the awake region", lp.awake_entry));
    }
    Ok(img)
}

/// eSRAM stage image (`loader_spi.bin` preload, the ROM is bypassed). Record values are the
/// A7IV header's, which equal the a6700 pformat start sectors for DGU/MIS/LdrBkup/PHY [O].
pub const STAGE_RECORDS: [(usize, u32, u32, &str); 4] = [
    (2, 0x004, 0x040, "DGU.bin"),
    (3, 0x200, 0x100, "MIS.bin"),
    (4, 0x044, 0x004, "LdrBkup.bin"),
    (6, 0x300, 0x020, "pcie_phy_fw.bin"),
];

pub fn build_stage(dgu: &[u8], mis: &[u8], ldrbkup: &[u8], phy: &[u8], loader: &[u8]) -> Result<Vec<u8>, String> {
    let end = STAGE_RECORDS.iter().map(|r| (r.1 + r.2) as usize * SECTOR).max().unwrap();
    let mut img = vec![0u8; end];
    let load_addr = BASE + HDR as u32;
    let load_len = (end - HDR) as u32;
    header_common(&mut img, load_addr, load_len);
    put(&mut img, 0x68, HDR as u32);
    put(&mut img, 0x6C, load_addr);
    put(&mut img, 0x70, ENTRY);
    put(&mut img, 0x74, load_len);
    put(&mut img, 0x78, ENTRY);
    put(&mut img, 0x7C, load_len);
    for &(i, sector, count, name) in STAGE_RECORDS.iter() {
        let data = match name {
            "DGU.bin" => dgu,
            "MIS.bin" => mis,
            "LdrBkup.bin" => ldrbkup,
            _ => phy,
        };
        let off = sector as usize * SECTOR;
        if data.len() > count as usize * SECTOR {
            return Err(format!("{name}: {} bytes exceed its {count:#x}-sector slot", data.len()));
        }
        put_record(&mut img, i, sector, count, BASE + off as u32, name)?;
        img[off..off + data.len()].copy_from_slice(data);
    }
    let lo = (ENTRY - BASE) as usize;
    if lo + loader.len() > 0x200 * SECTOR {
        return Err("loader_spi.bin overlaps the MIS slot".into());
    }
    img[lo..lo + loader.len()].copy_from_slice(loader);
    Ok(img)
}

/// `--skip-ddr-training` (stage only): point rec2 (the DGU entry the loader calls once per MIS
/// file) at the loader's own `mov w0,#0; ret` (file 0x3F20, E9244). DGU is the DDR training
/// engine ("DGU:Jump DGU[TRNG]"; MIS files are training scripts for the DDR controller at
/// 0xF105E000, E6700002); the emulator's DRAM is ready from reset, so training is skipped as a
/// declared [A] step. DGU itself stays in the image at 0xFE040800.
pub const SKIP_STUB_OFF: usize = 0x3F20;
pub const SKIP_STUB_BYTES: [u8; 8] = [0xE0, 0x03, 0x1F, 0x2A, 0xC0, 0x03, 0x5F, 0xD6];

pub fn skip_ddr_training(img: &mut [u8], loader: &[u8]) -> Result<(), String> {
    if loader.get(SKIP_STUB_OFF..SKIP_STUB_OFF + 8) != Some(&SKIP_STUB_BYTES[..]) {
        return Err("loader_spi.bin 0x3F20 is not `mov w0,#0; ret`; refusing the training skip".into());
    }
    put(img, rec_off(2) + 0x10, ENTRY + SKIP_STUB_OFF as u32);
    Ok(())
}

pub fn show(b: &[u8]) -> Result<String, String> {
    if b.len() < HDR || &b[0..4] != b"EXBL" {
        return Err("not an EXBL image (magic at offset 0)".into());
    }
    let mut s = format!(
        "info: src={:#x} load_addr={:#x} load_len={:#x} entry={:#x} (0x70={:#x} 0x7C={:#x})\nread mode 0x240..0x245: {:02x?}\nplaintext marker: {}\n",
        get(b, 0x68), get(b, 0x6C), get(b, 0x74), get(b, 0x78), get(b, 0x70), get(b, 0x7C),
        &b[0x240..0x246],
        (0..4).all(|i| get(b, 0x280 + 4 * i) == PLAIN_MARKER[i])
    );
    for i in 1..=6 {
        let r = rec_off(i);
        let name: String = b[r + 0x20..r + 0x40].iter().take_while(|&&c| c != 0 && c != 0xFF).map(|&c| c as char).collect();
        s += &format!("rec{i} @{r:#05x}: sector={:#x} count={:#x} addr={:#x} name={name:?}\n",
                      get(b, r), get(b, r + 4), get(b, r + 0x10));
    }
    Ok(s)
}

// ---------------------------------------------------------------- CLI

fn read(path: &str) -> Result<Vec<u8>, String> {
    fs::read(path).map_err(|e| format!("cannot read {path}: {e}"))
}

struct Args {
    fw: Option<String>,
    out: Option<String>,
    tar: Option<String>,
    ldrbkup: Option<String>,
    skip: bool,
}

fn parse_args(args: &[String], usage: &str) -> Result<Args, String> {
    let mut a = Args { fw: None, out: None, tar: None, ldrbkup: None, skip: false };
    let mut it = args.iter();
    while let Some(k) = it.next() {
        if k == "--skip-ddr-training" {
            a.skip = true;
            continue;
        }
        let v = it.next().ok_or(usage)?.clone();
        match k.as_str() {
            "--fw" => a.fw = Some(v),
            "--out" => a.out = Some(v),
            "--firmware-tar" => a.tar = Some(v),
            "--ldrbkup" => a.ldrbkup = Some(v),
            _ => return Err(usage.into()),
        }
    }
    Ok(a)
}

fn nor_inputs(tar_path: &str, fw: &str, ldrbkup: Vec<u8>) -> Result<(LoadParam, Vec<FileParam>, BTreeMap<String, Vec<u8>>), String> {
    let outer = tar_members(&read(tar_path)?)?;
    let nor_tar = outer.get(NOR_TAR_MEMBER).ok_or(format!("{tar_path}: no member {NOR_TAR_MEMBER}"))?;
    pinned(NOR_TAR_MEMBER, nor_tar, NOR_TAR_SHA256)?;
    let inner = tar_members(nor_tar)?;
    let pformat = inner.get("pformat_config.txt").ok_or("loader_nor.tar: no pformat_config.txt")?;
    pinned("pformat_config.txt", pformat, PFORMAT_SHA256)?;
    let loader = inner.get("loader_nor.bin").ok_or("loader_nor.tar: no loader_nor.bin")?;
    pinned("loader_nor.bin", loader, LOADER_NOR_SHA256)?;
    let (lp, files) = parse_pformat(&String::from_utf8_lossy(pformat))?;
    let mut data = BTreeMap::new();
    data.insert("loader_nor.bin".to_string(), loader.clone());
    data.insert(LDRBKUP.to_string(), ldrbkup);
    for (path, file, sha) in CP_FW_SOURCES {
        let blob = read(&format!("{fw}/{file}"))?;
        pinned(file, &blob, sha)?;
        data.insert(path.to_string(), blob);
    }
    Ok((lp, files, data))
}

fn run(args: &[String]) -> Result<(), String> {
    let usage = "usage: a6700-cp-exbl nor --firmware-tar TAR --fw DIR --out FILE [--ldrbkup FILE]\n       a6700-cp-exbl stage --fw DIR --out FILE [--ldrbkup FILE] [--skip-ddr-training]\n       a6700-cp-exbl show FILE";
    let cmd = args.first().ok_or(usage)?;
    if cmd == "show" {
        print!("{}", show(&read(args.get(1).ok_or(usage)?)?)?);
        return Ok(());
    }
    let a = parse_args(&args[1..], usage)?;
    let fw = a.fw.ok_or(usage)?;
    let out = a.out.ok_or(usage)?;
    let ldrbkup = match &a.ldrbkup {
        Some(p) => read(p)?,
        None => EMPTY_BKSB.to_vec(),
    };
    let img = match cmd.as_str() {
        "nor" => {
            if a.skip {
                return Err("--skip-ddr-training applies to `stage` only".into());
            }
            let (lp, files, data) = nor_inputs(&a.tar.ok_or(usage)?, &fw, ldrbkup)?;
            build_nor(&lp, &files, &data, NOR_SIZE)?
        }
        "stage" => {
            let f = |n: &str| read(&format!("{fw}/{n}"));
            let loader = f("loader_spi.bin")?;
            let mut img = build_stage(&f("DGU.bin_")?, &f("MIS.bin")?, &ldrbkup, &f("pcie_phy_fw.bin")?, &loader)?;
            if a.skip {
                skip_ddr_training(&mut img, &loader)?;
            }
            img
        }
        _ => return Err(usage.into()),
    };
    fs::write(&out, &img).map_err(|e| format!("cannot write {out}: {e}"))?;
    print!("{}", show(&img)?);
    println!("wrote {out}: {:#x} bytes, sha256 {}", img.len(), sha256_hex(&img));
    Ok(())
}

fn main() -> ExitCode {
    let args: Vec<String> = env::args().skip(1).collect();
    match run(&args) {
        Ok(()) => ExitCode::SUCCESS,
        Err(e) => {
            eprintln!("a6700-cp-exbl: {e}");
            ExitCode::from(2)
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const PFORMAT: &str = "load_param {\n awake_start = 4\n awake_memaddr = 0xFE040800 # c\n awake_entry = 0xFE049000\n awake_loadsize = 0x00021800\n bp_entry = 0xFE049000\n bp_loadsize = 0x00021800\n}\n\
        file_param{\n path = \"loader_nor.bin\"\n load = 0xFE049000\n start = 72\n size = 200\n enc = 1\n}\n\
        file_param{\n path = \"LdrBkup.bin\"\n load = 0xFE048800\n start = 68\n size = 4\n ldrinfo = 2\n}\n\
        file_param{\n path = \"DGU.bin\"\n load = 0xFE040800\n start = 4\n size = 64\n ldrinfo = 0\n}\n\
        file_param{\n path = \"MIS.bin\"\n load = 0xFE080000\n start = 512\n size = 256\n ldrinfo = 1\n ddr = 1\n}\n\
        file_param{\n path = \"cpapp-b.bin\"\n load = 0x00108000\n start = 4096\n size = 0\n ldrinfo = 3\n}\n\
        file_param{\n path = \"pcie_phy_fw.bin\"\n load = 0xFE0A0000\n start = 768\n size = 0\n ldrinfo = 4\n}\n";

    fn nor() -> Vec<u8> {
        let (lp, files) = parse_pformat(PFORMAT).unwrap();
        let mut d = BTreeMap::new();
        d.insert("loader_nor.bin".to_string(), vec![0x44; 0x16FE0]);
        d.insert("LdrBkup.bin".to_string(), EMPTY_BKSB.to_vec());
        d.insert("DGU.bin".to_string(), vec![0x11; 0x5F10]);
        d.insert("MIS.bin".to_string(), vec![0x22; 0x1D200]);
        d.insert("cpapp-b.bin".to_string(), vec![0x55; 0x1001]);
        d.insert("pcie_phy_fw.bin".to_string(), vec![0x33; 0x4000]);
        build_nor(&lp, &files, &d, 0x40_0000).unwrap()
    }

    #[test]
    fn pformat_parses_load_and_file_params() {
        let (lp, files) = parse_pformat(PFORMAT).unwrap();
        assert_eq!(lp.awake_memaddr, 0xFE04_0800);
        assert_eq!(lp.awake_loadsize, 0x21800);
        assert_eq!(files.len(), 6);
        assert_eq!(files[0].ldrinfo, None);
        assert_eq!(files[0].enc, 1);
        assert_eq!(files[4].start, 4096);
        assert_eq!(files[3].ddr, 1);
    }

    #[test]
    fn nor_header_matches_the_rom_and_loader_reads() {
        let b = nor();
        assert_eq!(get(&b, 0x68), 0x800); // byte offset into INDRDSTADDR
        assert_eq!(get(&b, 0x6C), 0xFE04_0800);
        assert_eq!(get(&b, 0x74), 0x21800);
        assert_eq!(get(&b, 0x78), ENTRY);
        assert!(b[0x240..0x246].iter().all(|&c| c == 0));
        // loader_nor reads u32[0xFE040040 + (i-1)*0x40 + {0,4,0x10}]
        let rec = |i: usize| (get(&b, rec_off(i)), get(&b, rec_off(i) + 4), get(&b, rec_off(i) + 0x10));
        assert_eq!(rec(2), (4, 64, 0xFE04_0800));
        assert_eq!(rec(3), (512, 256, 0xFE08_0000));
        assert_eq!(rec(4), (68, 4, 0xFE04_8800));
        assert_eq!(rec(5), (4096, 9, 0x0010_8000)); // size 0 -> ceil(0x1001 / 512)
        assert_eq!(rec(6), (768, 32, 0xFE0A_0000));
        assert!(show(&b).unwrap().contains("plaintext marker: true"));
    }

    #[test]
    fn nor_members_land_at_their_sectors() {
        let b = nor();
        assert_eq!(b[0x800], 0x11);
        assert_eq!(&b[0x8800..0x8804], b"BKSB");
        assert_eq!(b[0x9000], 0x44);
        assert_eq!(b[0x40000], 0x22);
        assert_eq!(b[0x60000], 0x33);
        assert_eq!(b[0x200000], 0x55);
        assert_eq!(b[0x200000 + 0x1001], 0xFF);
    }

    #[test]
    fn nor_refuses_overlap_and_missing_members() {
        let (lp, mut files) = parse_pformat(PFORMAT).unwrap();
        let mut d = BTreeMap::new();
        for f in &files {
            d.insert(f.path.clone(), vec![0u8; 16]);
        }
        assert!(build_nor(&lp, &files, &d, 0x40_0000).is_ok());
        files[5].start = 4; // PHY onto DGU
        assert!(build_nor(&lp, &files, &d, 0x40_0000).unwrap_err().contains("overlaps"));
        d.remove("MIS.bin");
        files[5].start = 768;
        assert!(build_nor(&lp, &files, &d, 0x40_0000).unwrap_err().contains("MIS.bin"));
    }

    #[test]
    fn tar_reader_returns_regular_files() {
        let mut t = vec![0u8; 512];
        t[..5].copy_from_slice(b"a.txt");
        t[124..135].copy_from_slice(b"00000000005");
        t[156] = b'0';
        t.extend_from_slice(b"hello");
        t.resize(1024 + 1024, 0);
        let m = tar_members(&t).unwrap();
        assert_eq!(m["a.txt"], b"hello");
        assert_eq!(sha256_hex(b"abc"), "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad");
    }

    fn stage() -> Vec<u8> {
        build_stage(&[0x11; 0x100], &[0x22; 0x100], EMPTY_BKSB, &[0x33; 0x4000], &[0x44; 0x9910]).unwrap()
    }

    #[test]
    fn stage_record_addresses_match_the_loader_reads() {
        let b = stage();
        let rd = |pa: u32| get(&b, (pa - BASE) as usize);
        assert_eq!(rd(0xFE04_0050), 0xFE04_0800);
        assert_eq!(rd(0xFE04_0090), 0xFE04_0800);
        assert_eq!(rd(0xFE04_00D0), 0xFE08_0000);
        assert_eq!(rd(0xFE04_0110), 0xFE04_8800);
        assert_eq!(rd(0xFE04_0150), 0);
        assert_eq!(rd(0xFE04_0190), 0xFE0A_0000);
        assert_eq!(b.len(), 0x64000);
        assert_eq!(b[0x9000], 0x44);
    }

    #[test]
    fn training_skip_points_rec2_at_the_verified_stub() {
        let mut loader = vec![0u8; 0x9910];
        let mut b = stage();
        assert!(skip_ddr_training(&mut b, &loader).is_err());
        loader[SKIP_STUB_OFF..SKIP_STUB_OFF + 8].copy_from_slice(&SKIP_STUB_BYTES);
        skip_ddr_training(&mut b, &loader).unwrap();
        assert_eq!(get(&b, 0x90), 0xFE04_CF20);
        assert_eq!(b[0x800], 0x11);
    }
}
