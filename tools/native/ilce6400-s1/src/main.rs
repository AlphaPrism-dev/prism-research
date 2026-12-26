//! Read a single private A6S1Q001 capture. No device or emulator access.
use serde::Deserialize;
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::collections::BTreeMap;
use std::path::Path;
use std::process::ExitCode;

type Check<T> = Result<T, String>;
macro_rules! require {
    ($condition:expr, $($arg:tt)*) => {
        if !$condition {return Err(format!($($arg)*));}
    };
}
mod compare;
mod edge;
mod frame;
mod probe;
mod records;
mod response;
use probe::{Event, Trace};

const BASE: usize = 0x635c6000;
const ROUTE: &str = "0 4 p1 6 w2 5 p4 4 w6 e5 p1 6 w5 e5 p7 w6 4";
const IMAGE: &str = "90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e";
const PRESET: &str = "241c8521035bc9ff1edbe66cf3d42d81879a4bef8ff9e21cbfb84530a1446154";
const LOGGER: &str = "a7b1aa1919c3f3273baa1e4a9ece71c620e0d755b9d9c197e49be74c4a790a44";
const MANIFEST: &str = "bd3f4e92010450e0c491a6f637e9750ebc886f97702186f53500dec6eaf9e148";
const MODEL: &str = "cd15d363617f113bed3aff9a896ee71a5e32611df2b6ce9b6659271bf0642700";
const SOURCES: &str = "edd59dfaba760226b960a8fad1e3bc05720dffe0fd89fd48895b72e5ec0d8d52";
const RESPONSE: &str = "f75083199869340bf31c5adfea436434771a74a311350d60719dc951e02c3560";
const COMPARE: &str = "c827977326c0baae962ca6b92650fc0b008f93934ddd5e2fcbf845667d33b404";
const RECORDS: &str = "66bbf4be987f373fdfed1a6df4993bb3c97be7a647d9930133d99806e6052c01";
const PROFILE: &str = "b38cfc70c6048c624d7ec76847b0357ac63581a7833526594efcc8feee9279a1";

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Capture {
    magic: String,
    role: String,
    exit: i32,
    version: String,
    qemu: String,
    manifest: String,
    profile: String,
    sources: BTreeMap<String, String>,
    model: BTreeMap<String, String>,
    #[serde(deserialize_with = "Option::deserialize")]
    plugin: Option<String>,
    #[serde(deserialize_with = "Option::deserialize")]
    trace: Option<String>,
    samples: Vec<Sample>,
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Sample {
    token: String,
    keys: Vec<String>,
    offset: usize,
    ppm: String,
    ram: String,
}
fn sha(data: &[u8]) -> String {
    format!("{:x}", Sha256::digest(data))
}

fn read(dir: &Path, file: &str, limit: u64) -> Check<Vec<u8>> {
    let path = dir.join(file);
    let meta = std::fs::symlink_metadata(&path).map_err(|e| format!("{}: {e}", path.display()))?;
    require!(
        meta.is_file() && (1..=limit).contains(&meta.len()),
        "invalid file or length for {file}"
    );
    let bytes = std::fs::read(path).map_err(|e| format!("{file}: {e}"))?;
    require!(
        bytes.len() as u64 == meta.len(),
        "{file} changed while reading"
    );
    Ok(bytes)
}

fn pinned(dir: &Path, file: &str, size: u64, hash: &str) -> Check<Vec<u8>> {
    let data = read(dir, file, size)?;
    require!(sha(&data) == hash, "SHA-256 mismatch for {file}");
    Ok(data)
}

// All offsets below refer to fixed-size reads validated at the file or probe boundary.
fn word(bytes: &[u8], off: usize) -> u32 {
    u32::from_le_bytes(bytes[off..off + 4].try_into().unwrap())
}
fn half(bytes: &[u8], off: usize) -> u32 {
    u16::from_le_bytes(bytes[off..off + 2].try_into().unwrap()).into()
}
fn words<const N: usize>(bytes: &[u8], off: usize) -> [u32; N] {
    std::array::from_fn(|i| word(bytes, off + 4 * i))
}

fn keys(token: &str, press: bool) -> Vec<&'static str> {
    match (token.as_bytes()[0], press) {
        (b'p', true) => vec!["s+"],
        (b'w', true) => vec!["s-"],
        (b'e', _) => vec!["e+", "e-"],
        _ => vec![],
    }
}

fn checkpoint(
    dir: &Path,
    i: usize,
    s: &Sample,
    image: &[u8],
    gen: u32,
    traced: &[Event],
    following: &[Event],
) -> Check<u32> {
    if i == 0 || i == 16 {
        let code = read(dir, &format!("{i:02}-35c7000.bin"), 0x80f000)?;
        require!(
            code == image[4096..0x810000],
            "guest code after the vector page"
        );
    }
    let mut ram = Vec::new();
    for (address, len) in [
        (0x43305d0, 124),
        (0x448f9f6, 3),
        (0x4350f04, 0x2700),
        (0x4407cec, 4),
        (0x4407cfc, 16),
    ] {
        let data = read(dir, &format!("{i:02}-{address:x}.bin"), len)?;
        require!(
            data.len() as u64 == len,
            "short paused RAM read at {address:#x}"
        );
        ram.extend(data);
    }
    require!(sha(&ram) == s.ram, "paused RAM hash");
    let ppm = pinned(dir, &format!("{i:02}.ppm"), 921615, &s.ppm)?;
    require!(
        ppm.len() == 921615
            && ppm.starts_with(b"P6\n640 480\n255\n")
            && ppm[15..]
                .as_chunks::<3>()
                .0
                .iter()
                .filter(|p| **p != [0, 0, 0])
                .take(1000)
                .count()
                == 1000,
        "image extent or blank head 0"
    );
    let frame = &ram[127..127 + 0x2700];
    let (state, path, command, script, len, cs) = if gen == 1 {
        (2, 0x63e826a4, 0x3003, 0x63e80f18, 43, 0x102)
    } else if gen.is_multiple_of(3) {
        (0x3b, 0x63e824ea, 0x3015, 0x63e814b8, 13, 0x103)
    } else {
        (2, 0x63e823d8, 0x3026, 0x63e7ee20, 13, 0x102)
    };
    require!(
        words(&ram, 0)
            == [
                state,
                0,
                gen,
                state,
                state,
                0x6457b5f0,
                392,
                path,
                1,
                command,
                state,
                0,
                0x644086cc,
                341,
                1,
                script,
                len,
                len - 1
            ]
            && ram[124..127] == [0; 3],
        "unsettled selector or wrong generation"
    );
    require!(
        ram[72..98] == ram[98..124]
            && half(&ram, 72) == cs
            && half(frame, 0) == cs
            && word(frame, 24) == gen,
        "paused targets, replies and frame disagree"
    );
    // Cross-check every retained slot, not just the two leading commands.
    let mut targets = edge::START;
    if cs == 0x103 {
        for j in 0..len as usize - 1 {
            let value = half(image, script as usize - BASE + 2 * j);
            targets[(value as usize >> 8) - 1] = value;
        }
    }
    let off = 0x63e1f978 - BASE + 12 * (cs as usize & 255);
    require!(
        (0..13).all(|n| half(&ram, 72 + 2 * n) == targets[n])
            && edge::ORDER
                .iter()
                .enumerate()
                .all(|(i, &slot)| half(frame, 2 * i) == targets[slot])
            && frame[0x1018..0x1024] == image[off..off + 12],
        "paused CS record or slot order"
    );
    let eye = u32::from((9..13).contains(&i));
    let menu = [1, eye, 0, 0, eye];
    require!(
        words(&ram, 127 + 0x2700) == menu && frame::settings(frame, 0) == menu,
        "unexpected menu or EVF state"
    );
    require!(
        word(frame, 0xeb8) == 2 * (1 - eye)
            && word(frame, 0xa64) == 3
            && word(frame, 0xb50) == 1996
            && word(frame, 0xb70) == 800
            && frame::aux(&frame[0x266c..]) == [4, 0, 4, 4, 0, 2],
        "paused imager, hint or EC inputs"
    );
    require!(
        [word(frame, 0xa44), word(frame, 0xa50), word(frame, 0xed0)] == [4; 3],
        "unsettled counts"
    );
    if !traced.is_empty() {
        let last = |name: &str| {
            traced
                .iter()
                .rev()
                .find(|e| e.id == name)
                .ok_or_else(|| format!("no {name} before cut"))
        };
        let seen = last("F")?;
        let timing = if word(frame, 0x948) == word(&seen.mem[2], 0) {
            seen
        } else {
            // A cut can fall after the IRQ updates the tick, before MAIN reaches F.
            let arm = traced
                .iter()
                .rev()
                .take_while(|e| e.id != "F")
                .find(|e| e.id == "arm")
                .ok_or("changed timing without a newer IRQ")?;
            let next = following
                .iter()
                .take_while(|e| e.id != "arm")
                .find(|e| e.id == "F")
                .ok_or("no subsequent MAIN witness for timing at cut")?;
            require!(
                word(&seen.mem[2], 0).checked_add(1) == Some(word(frame, 0x948))
                    && arm.r[0] == word(frame, 0x950)
                    && frame[0x948..0x958] == next.mem[2],
                "inconsistent next IRQ timing"
            );
            next
        };
        for (n, off) in [
            0, 0x1018, 0x948, 0xa24, 0xeb8, 0x266c, 0xac, 0xa64, 0xb50, 0xb70,
        ]
        .iter()
        .enumerate()
        {
            let block = if n == 2 { &timing.mem[n] } else { &seen.mem[n] };
            // Use stable fields only. Other tasks can update the rest after F.
            let keep: &[usize] = match n {
                2 => &[0, 8, 12],
                3 => &[0, 32, 44],
                4 => &[0, 24],
                5 => &[4, 16, 20, 24, 28, 32],
                _ => &[],
            };
            if keep.is_empty() {
                require!(
                    &frame[*off..*off + block.len()] == block,
                    "RAM differs from F at +{off:#x}"
                );
            } else {
                for j in keep {
                    require!(
                        word(frame, *off + j) == word(block, *j),
                        "RAM differs from F at +{:#x}",
                        *off + j
                    );
                }
            }
        }
        // The second stamp can advance after conversion and before the next MAIN.
        let stamp = word(frame, 0x948);
        let echo = word(frame, 0x94c);
        require!(
            word(&timing.mem[2], 4) == stamp
                && (echo == stamp
                    || (stamp.checked_add(1) == Some(echo)
                        && traced
                            .iter()
                            .rev()
                            .take_while(|e| e.id != "F")
                            .any(|e| e.id == "converted"))),
            "unexplained second stamp at +0x94c"
        );
        require!(
            frame::aux(&last("converted")?.mem[0]) == frame::aux(&frame[0x266c..]),
            "paused EC output"
        );
    }
    Ok(word(frame, 0x948))
}

fn run(dir: &Path) -> Check<Value> {
    let raw = read(dir, "capture.json", 64 * 1024)?;
    let c: Capture = serde_json::from_slice(&raw).map_err(|e| format!("capture.json: {e}"))?;
    let press = match c.role.as_str() {
        "press" => true,
        "idle" => false,
        _ => return Err("unknown role".into()),
    };
    require!(
        c.magic == "A6S1Q001"
            && c.exit == 0
            && c.manifest == MANIFEST
            && matches!(c.profile.as_str(), PROFILE | RESPONSE | RECORDS | COMPARE),
        "capture version, exit, boot manifest or probe profile"
    );
    require!(
        c.version.split_whitespace().nth(3) == Some("11.1.3")
            && c.qemu.len() == 64
            && c.qemu.bytes().all(|b| b.is_ascii_hexdigit())
            && c.qemu != "0".repeat(64),
        "missing QEMU build identity"
    );
    require!(
        sha(&serde_json::to_vec(&c.model).unwrap()) == MODEL
            && sha(&serde_json::to_vec(&c.sources).unwrap()) == SOURCES,
        "changed F01 model or sources"
    );
    let image = pinned(dir, "qemu-run/av-cam.bin", 16_674_456, IMAGE)?;
    pinned(dir, "qemu-run/Backup.bin", 1_148_036, PRESET)?;
    pinned(dir, "ulogio.bin", 3772, LOGGER)?;
    let t = match (&c.trace, &c.plugin) {
        (Some(hash), Some(plugin)) => {
            pinned(dir, "trace.so", 4 << 20, plugin)?;
            let bytes = pinned(dir, "tcg.jsonl", 128 << 20, hash)?;
            Some(Trace::parse(&bytes, &c.samples, &c.profile)?)
        }
        (None, None)
            if c.profile == PROFILE
                && !dir.join("tcg.jsonl").exists()
                && !dir.join("trace.so").exists()
                && c.samples.iter().all(|s| s.offset == 0) =>
        {
            None
        }
        _ => return Err("inconsistent observation mode".into()),
    };
    require!(
        c.samples.len() == ROUTE.split_whitespace().count(),
        "incomplete input route"
    );
    let mut gen = 1;
    let mut stamps = Vec::new();
    for (i, (s, token)) in c.samples.iter().zip(ROUTE.split_whitespace()).enumerate() {
        require!(
            s.token == token && s.keys == keys(token, press),
            "wrong key sequence at sample {i}"
        );
        gen += match s.keys.first().map(String::as_str) {
            Some("s+") => 2,
            Some("s-") => 1,
            _ => 0,
        };
        let before = t
            .as_ref()
            .map_or(&[][..], |trace| &trace.events[..trace.cuts[i]]);
        let after = t
            .as_ref()
            .map_or(&[][..], |trace| &trace.events[trace.cuts[i]..]);
        stamps.push(
            checkpoint(dir, i, s, &image, gen, before, after)
                .map_err(|e| format!("sample {i}: {e}"))?,
        );
    }
    require!(
        stamps.windows(2).all(|p| p[0] < p[1]),
        "repeated or reversed sample frame"
    );
    let mut report = json!({"magic":"A6S1R001","capture":sha(&raw),"role":c.role,"qemu":c.qemu,
        "trace":c.trace,"checkpoints":stamps,"observer":t.is_some()});
    if let Some(t) = t {
        report["events"] = json!(t.events.len());
        report["block_pc_differences"] = json!(t.differences);
        report["frames"] = frame::inspect(&t, &image, press)?;
        report["sequence"] = edge::inspect(&t, &image, press)?;
        report["latch"] = compare::latch(&t, press)?;
        if t.profile == COMPARE {
            report["comparison"] = compare::inspect(&t)?;
        }
        if t.profile == RESPONSE {
            report["response"] = response::inspect(&t, press)?;
        }
    }
    Ok(report)
}

fn main() -> ExitCode {
    let args: Vec<_> = std::env::args_os().skip(1).collect();
    if args.len() == 1 && (args[0] == "--help" || args[0] == "-h") {
        println!("Usage: ilce6400-s1 CAPTURE_DIRECTORY\nVerify a private A6S1Q001 capture. See python -m tools.research.qemu_s1_capture --help for collection.");
        return ExitCode::SUCCESS;
    }
    if args.len() != 1 {
        eprintln!("Usage: ilce6400-s1 CAPTURE_DIRECTORY\nCollect with python -m tools.research.qemu_s1_capture --help");
        return ExitCode::FAILURE;
    }
    match run(Path::new(&args[0])) {
        Ok(v) => {
            println!("{}", serde_json::to_string_pretty(&v).unwrap());
            ExitCode::SUCCESS
        }
        Err(e) => {
            eprintln!("S1 verification failed: {e}");
            ExitCode::FAILURE
        }
    }
}
