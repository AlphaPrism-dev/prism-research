//! Inputs for the ILCE-6700 AP ROM-boot mode of the `sony-a6700` machine (E6700004).
//!
//! Usage:
//!   a6700-ap-boot show FILE
//!         print the EXBL header of a boot0 image (source sector, load address, length, entry,
//!         plaintext marker present or not); prints no key material
//!   a6700-ap-boot plain-exbl --boot0 BOOT0 --esram ESRAM --out FILE
//!         boot0 fixture the mask ROM loads without its SPAcc decrypt: BOOT0 with the plaintext
//!         marker in header words 0x280..0x28C and the decrypted loader (ESRAM bytes 0x800..)
//!         in place of the encrypted one; ESRAM must start with BOOT0's 0x800-byte header
//!   a6700-ap-boot compose --boot0 FILE [--boot1 FILE] --user FILE --out-dir DIR
//!         eMMC drive for `emmc-boot-size`: DIR/emmc.vmdk, a monolithicFlat VMDK descriptor whose
//!         three FLAT extents are boot0 | boot1 | user (QEMU's eMMC layout); no data is copied.
//!         Without --boot1 an all-zero DIR/boot1-zero.bin of boot0's size is written. Prints the
//!         machine option and the per-run overlay command (the inputs are never written).
//!
//! Build: `cargo build --release` (tests: `cargo test`). Run it from anywhere; every path is an
//! argument, outputs that exist are refused.
//!
//! Inputs and setup (none is tracked; all stay git-ignored):
//! * `--boot0`: an `EXBL` eMMC boot0 image. The a6700 one is the live read-only capture
//!   `artifacts/dumps/a6700-live-2026-12-13-boot/nflashaB0.bin` [O] (boot1: `nflashaB1.bin`, all
//!   zero). The A7IV dump `artifacts/upstream/ilce-7m4-re-38edb6da/emmc_boot/emmc_boot0.bin` is a
//!   [W] comparison fixture. Both are identified by SHA-256 ([`KNOWN`]).
//! * `--esram`: the decrypted eSRAM image of the same boot0 (`a6700-emmc boot0 --mira ROM --image
//!   BOOT0 --out FILE`, or upstream `esram_0xfe040000.bin` for the A7IV boot0).
//! * `--user`: a raw user-area image (QEMU: a size above 2 GiB must be a multiple of 512, at or
//!   below 2 GiB a power of two).
//!
//! Contracts and labels:
//! * [W] EXBL header (upstream `scripts/parse_emmc_boot0.py`): magic `EXBL`; `0x68` start sector,
//!   `0x6C` load address (`0xFE040800`), `0x74` length, `0x78` entry; the first 0x800 bytes go to
//!   `0xFE040000`.
//! * [O A7IV Mira ROM static decode, 0xFFFF36A0..0xFFFF36C4 and 0xFFFF3864..0xFFFF38B8] the ROM
//!   reads `[0x74]` bytes from sector `[0x68]` to `[0x6C]` and skips its SPAcc decrypt when the
//!   header words `0x280..0x28C` equal [`PLAIN_MARKER`] (the same words as the Cetus ROM,
//!   `a6700-cp-exbl`). In the A7IV boot0 these 16 bytes are 0xFF fill [O]; the fixture refuses
//!   any other content there. The fixture is a constructed input [A], not a camera image.
//! * [O QEMU 11.1.4 hw/sd/sd.c] with `boot-partition-size` = S the drive holds boot0 at 0, boot1
//!   at S and the user area at 2 S; S must be a multiple of 128 KiB and at most 32640 KiB.

use sha2::{Digest, Sha256};
use std::fs::{self, File, OpenOptions};
use std::io::Write;
use std::path::{Path, PathBuf};
use std::process::ExitCode;

type Res<T> = Result<T, String>;

pub const HDR: usize = 0x800;
pub const SECTOR: usize = 512;
pub const LOAD: u32 = 0xFE04_0800;
pub const MARKER_OFF: usize = 0x280;
pub const PLAIN_MARKER: [u32; 4] = [0x8CB1_02DC, 0x0CF2_9719, 0x2CF2_5621, 0x7931_7729];
pub const BOOT_ALIGN: u64 = 128 * 1024;
pub const BOOT_MAX: u64 = 255 * 128 * 1024;
pub const SDSC_MAX: u64 = 2 << 30;

/// Known inputs: SHA-256 -> label.
pub const KNOWN: [(&str, &str); 4] = [
    ("bc3f8b82071930a161750d5c85f88ba9da45f8ecedbff373d5657f093cfd735d",
     "a6700 nflashaB0 (boot0), live read 2026-12-13, artifacts/dumps/a6700-live-2026-12-13-boot [O]"),
    ("bb9f8df61474d25e71fa00722318cd387396ca1736605e1248821cc0de3d3af8",
     "a6700 nflashaB1 (boot1, all zero), live read 2026-12-13 [O]"),
    ("1a7a5c3cc40910f9365f023703f72a175fddb8d163dedb515f8e942d49452846",
     "A7IV ILCE-7M4 boot0, upstream emmc_boot/emmc_boot0.bin (fw 2.00) [W fixture, not a6700]"),
    ("2e37d90bc8f489db13a0319a3e7f8f1e746921c380484147b922957af3e95d74",
     "A7IV decrypted loader, upstream emmc_boot/esram_0xfe040000.bin [W fixture, not a6700]"),
];

fn u32le(b: &[u8], o: usize) -> u32 {
    u32::from_le_bytes(b[o..o + 4].try_into().unwrap())
}

pub fn sha_hex(b: &[u8]) -> String {
    Sha256::digest(b).iter().map(|x| format!("{x:02x}")).collect()
}

pub fn identify(sha: &str) -> &'static str {
    KNOWN.iter().find(|(h, _)| *h == sha).map(|(_, l)| *l).unwrap_or("unidentified input")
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

#[derive(Debug, PartialEq)]
pub struct Exbl {
    pub start: u32,
    pub load: u32,
    pub len: u32,
    pub entry: u32,
    pub marker: bool,
}

pub fn parse_exbl(img: &[u8]) -> Res<Exbl> {
    if img.len() < HDR || &img[..4] != b"EXBL" {
        return Err("image does not start with an EXBL header".into());
    }
    Ok(Exbl {
        start: u32le(img, 0x68),
        load: u32le(img, 0x6C),
        len: u32le(img, 0x74),
        entry: u32le(img, 0x78),
        marker: (0..4).all(|i| u32le(img, MARKER_OFF + 4 * i) == PLAIN_MARKER[i]),
    })
}

/// The plaintext-marker fixture (see the module header).
pub fn plain_exbl(boot0: &[u8], esram: &[u8]) -> Res<Vec<u8>> {
    let h = parse_exbl(boot0)?;
    if h.load != LOAD {
        return Err(format!("load address {:#x} is not {LOAD:#x}", h.load));
    }
    let (start, len) = (h.start as usize * SECTOR, h.len as usize);
    if len == 0 || len % SECTOR != 0 || start < HDR || start + len > boot0.len() {
        return Err("loader range is not whole sectors after the header inside boot0".into());
    }
    if esram.len() < HDR + len {
        return Err(format!("esram is {:#x} bytes, needs {:#x}", esram.len(), HDR + len));
    }
    if esram[..HDR] != boot0[..HDR] {
        return Err("esram does not start with this boot0's 0x800-byte header".into());
    }
    if h.marker {
        return Err("boot0 already carries the plaintext marker".into());
    }
    if boot0[MARKER_OFF..MARKER_OFF + 16].iter().any(|&b| b != 0xFF) {
        return Err("header bytes 0x280..0x28F are not 0xFF fill; refusing to overwrite them".into());
    }
    let mut out = boot0.to_vec();
    for (i, w) in PLAIN_MARKER.iter().enumerate() {
        out[MARKER_OFF + 4 * i..MARKER_OFF + 4 * i + 4].copy_from_slice(&w.to_le_bytes());
    }
    out[start..start + len].copy_from_slice(&esram[HDR..HDR + len]);
    Ok(out)
}

pub fn check_boot_size(n: u64) -> Res<()> {
    if n == 0 || n % BOOT_ALIGN != 0 || n > BOOT_MAX {
        return Err(format!("boot partition size {n:#x} is not a non-zero multiple of 128 KiB \
                            up to 32640 KiB (QEMU eMMC)"));
    }
    Ok(())
}

pub fn check_user_size(n: u64) -> Res<()> {
    if n == 0 || n % SECTOR as u64 != 0 {
        return Err(format!("user area size {n:#x} is not a non-zero multiple of 512"));
    }
    if n <= SDSC_MAX && !n.is_power_of_two() {
        return Err(format!("user area size {n:#x} is at most 2 GiB and not a power of two \
                            (QEMU refuses it)"));
    }
    Ok(())
}

/// VMDK descriptor with one FLAT extent per (path, bytes).
pub fn vmdk_descriptor(extents: &[(PathBuf, u64)]) -> Res<String> {
    let mut s = String::from("# Disk DescriptorFile\n# a6700-ap-boot compose (E6700004): boot0 | boot1 | user\n\
                              version=1\nCID=fffffffe\nparentCID=ffffffff\ncreateType=\"monolithicFlat\"\n\n\
                              # Extent description\n");
    for (p, n) in extents {
        let name = p.to_str().ok_or_else(|| format!("path {} is not UTF-8", p.display()))?;
        if name.contains('"') || name.contains('\n') {
            return Err(format!("path {name:?} cannot be quoted in a VMDK descriptor"));
        }
        s.push_str(&format!("RW {} FLAT \"{name}\" 0\n", n / SECTOR as u64));
    }
    s.push_str("\n# The Disk Data Base\n#DDB\n\nddb.virtualHWVersion = \"4\"\nddb.adapterType = \"ide\"\n");
    Ok(s)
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
    fn done(&self) -> Res<()> {
        if self.v.is_empty() {
            Ok(())
        } else {
            Err(format!("unknown arguments: {:?}", self.v))
        }
    }
}

fn report(name: &str, data: &[u8]) {
    let sha = sha_hex(data);
    println!("{name}: {:#x} bytes, sha256 {sha} ({})", data.len(), identify(&sha));
}

fn cmd_show(mut a: Args) -> Res<()> {
    let p = a.v.pop().ok_or("missing FILE")?;
    a.done()?;
    let img = read(Path::new(&p))?;
    report("image", &img);
    let h = parse_exbl(&img)?;
    println!("start_sector {:#x}  load {:#x}  length {:#x}  entry {:#x}  plaintext marker {}",
             h.start, h.load, h.len, h.entry, if h.marker { "present" } else { "absent" });
    Ok(())
}

fn cmd_plain(mut a: Args) -> Res<()> {
    let boot0 = read(Path::new(&a.req("--boot0")?))?;
    let esram = read(Path::new(&a.req("--esram")?))?;
    let out = PathBuf::from(a.req("--out")?);
    a.done()?;
    report("boot0", &boot0);
    report("esram", &esram);
    let data = plain_exbl(&boot0, &esram)?;
    create_new(&out)?.write_all(&data).map_err(|e| e.to_string())?;
    println!("wrote {} ({:#x} bytes, sha256 {}): constructed fixture [A]: plaintext marker at \
              0x280, decrypted loader at its source sector", out.display(), data.len(), sha_hex(&data));
    Ok(())
}

fn abs(p: &Path) -> Res<PathBuf> {
    fs::canonicalize(p).map_err(|e| format!("cannot resolve {}: {e}", p.display()))
}

fn file_len(p: &Path) -> Res<u64> {
    Ok(fs::metadata(p).map_err(|e| format!("cannot stat {}: {e}", p.display()))?.len())
}

fn cmd_compose(mut a: Args) -> Res<()> {
    let boot0 = abs(Path::new(&a.req("--boot0")?))?;
    let boot1 = a.opt("--boot1");
    let user = abs(Path::new(&a.req("--user")?))?;
    let dir = PathBuf::from(a.req("--out-dir")?);
    a.done()?;
    let b0 = read(&boot0)?;
    let size = b0.len() as u64;
    check_boot_size(size)?;
    report("boot0", &b0);
    let ulen = file_len(&user)?;
    check_user_size(ulen)?;
    println!("user: {ulen:#x} bytes (not hashed), {}", user.display());
    fs::create_dir_all(&dir).map_err(|e| format!("cannot create {}: {e}", dir.display()))?;
    let dir = abs(&dir)?;
    let b1 = match boot1 {
        Some(p) => {
            let p = abs(Path::new(&p))?;
            let d = read(&p)?;
            if d.len() as u64 != size {
                return Err(format!("boot1 is {:#x} bytes, boot0 {size:#x}: they must be equal", d.len()));
            }
            report("boot1", &d);
            p
        }
        None => {
            let p = dir.join("boot1-zero.bin");
            create_new(&p)?.write_all(&vec![0u8; size as usize]).map_err(|e| e.to_string())?;
            println!("boot1: wrote all-zero {} ({size:#x} bytes) [A; upstream reports the A7IV \
                      boot1 all zero, W]", p.display());
            p
        }
    };
    let desc = vmdk_descriptor(&[(boot0, size), (b1, size), (user, ulen)])?;
    let vmdk = dir.join("emmc.vmdk");
    create_new(&vmdk)?.write_all(desc.as_bytes()).map_err(|e| e.to_string())?;
    println!("wrote {}", vmdk.display());
    println!("machine option: emmc-boot-size={size}");
    println!("per-run overlay (never boot the descriptor itself): qemu-img create -f qcow2 -b {} \
              -F vmdk RUN/emmc.qcow2", vmdk.display());
    Ok(())
}

fn main() -> ExitCode {
    let mut v: Vec<String> = std::env::args().skip(1).collect();
    if v.is_empty() {
        eprintln!("usage: a6700-ap-boot show|plain-exbl|compose ... (see the crate docs)");
        return ExitCode::from(2);
    }
    let cmd = v.remove(0);
    let a = Args { v };
    let r = match cmd.as_str() {
        "show" => cmd_show(a),
        "plain-exbl" => cmd_plain(a),
        "compose" => cmd_compose(a),
        _ => Err(format!("unknown command {cmd}")),
    };
    match r {
        Ok(()) => ExitCode::SUCCESS,
        Err(e) => {
            eprintln!("a6700-ap-boot: {e}");
            ExitCode::from(1)
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Synthetic boot0: header with loader at sector 4, 0x400 bytes, 0xFF at 0x200..0x800.
    fn boot0() -> Vec<u8> {
        let mut b = vec![0u8; 0x2000];
        b[..4].copy_from_slice(b"EXBL");
        b[0x200..HDR].fill(0xFF);
        b[0x68..0x6C].copy_from_slice(&4u32.to_le_bytes());
        b[0x6C..0x70].copy_from_slice(&LOAD.to_le_bytes());
        b[0x74..0x78].copy_from_slice(&0x400u32.to_le_bytes());
        b[0x78..0x7C].copy_from_slice(&0xFE04_9000u32.to_le_bytes());
        b[0x800..0xC00].fill(0xEE); // "encrypted" loader
        b
    }

    fn esram(b0: &[u8]) -> Vec<u8> {
        let mut e = b0[..HDR].to_vec();
        e.extend((0..0x400).map(|i| (i % 251) as u8));
        e
    }

    #[test]
    fn plain_fixture_sets_marker_and_loader() {
        let b0 = boot0();
        let out = plain_exbl(&b0, &esram(&b0)).unwrap();
        let h = parse_exbl(&out).unwrap();
        assert!(h.marker);
        assert_eq!((h.start, h.load, h.len, h.entry), (4, LOAD, 0x400, 0xFE04_9000));
        assert_eq!(&out[0x800..0xC00], &esram(&b0)[HDR..]);
        assert_eq!(&out[0xC00..], &b0[0xC00..]);
        assert_eq!(&out[..MARKER_OFF], &b0[..MARKER_OFF]);
        assert_eq!(&out[MARKER_OFF + 16..HDR], &b0[MARKER_OFF + 16..HDR]);
        assert!(plain_exbl(&out, &esram(&b0)).is_err(), "header differs from esram's now");
    }

    #[test]
    fn plain_fixture_refuses_foreign_shapes() {
        let b0 = boot0();
        let mut other = esram(&b0);
        other[0x10] ^= 1;
        assert!(plain_exbl(&b0, &other).is_err());
        let mut used = b0.clone();
        used[MARKER_OFF + 3] = 0;
        assert!(plain_exbl(&used, &esram(&used)).is_err());
        let mut load = b0.clone();
        load[0x6D] = 0;
        assert!(plain_exbl(&load, &esram(&load)).is_err());
        assert!(plain_exbl(&b0, &esram(&b0)[..0xA00]).is_err());
        assert!(parse_exbl(b"EXBX").is_err());
    }

    #[test]
    fn sizes_follow_qemu_emmc_rules() {
        assert!(check_boot_size(4 << 20).is_ok());
        assert!(check_boot_size(0).is_err());
        assert!(check_boot_size(100 * 1024).is_err());
        assert!(check_boot_size(BOOT_MAX + BOOT_ALIGN).is_err());
        assert!(check_user_size(64 << 20).is_ok());
        assert!(check_user_size(96 << 20).is_err());
        assert!(check_user_size((3u64 << 30) + 512).is_ok());
        assert!(check_user_size(513).is_err());
    }

    #[test]
    fn descriptor_lists_extents_in_sectors() {
        let d = vmdk_descriptor(&[(PathBuf::from("/a/b0"), 4 << 20), (PathBuf::from("/a/b1"), 4 << 20),
                                  (PathBuf::from("/a/u"), 64 << 20)]).unwrap();
        assert!(d.contains("createType=\"monolithicFlat\""));
        assert!(d.contains("RW 8192 FLAT \"/a/b0\" 0\nRW 8192 FLAT \"/a/b1\" 0\nRW 131072 FLAT \"/a/u\" 0\n"));
        assert!(vmdk_descriptor(&[(PathBuf::from("/a\"b"), 512)]).is_err());
    }

    #[test]
    fn known_inputs_are_labelled_w() {
        assert!(identify(KNOWN[0].0).contains("[O]"));
        assert!(identify(KNOWN[2].0).contains("[W"));
        assert_eq!(identify("00"), "unidentified input");
    }
}
