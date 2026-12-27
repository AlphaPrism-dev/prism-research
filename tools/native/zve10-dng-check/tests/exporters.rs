//! Optional file-only comparison of both reviewed exporters on a complete 24-bit pair cycle.
//! Inputs and setup are in the crate README and E2000009. No camera or recorder is used.
use std::env;
use std::fs::{self, File};
use std::io::{BufWriter, Read, Write};
use std::path::{Path, PathBuf};
use std::process::{Command, Output, Stdio};

const W: usize = 3840;
const H: usize = 2160;
const FRAMES: usize = 5;
const PAIRS: usize = W * H / 2;
const STRIP: usize = 480;
const OLD: &str = "480ff3767be280c1c1beebeeadb3d62eace38ba1";
const NEW: &str = "00b7dd4cbb28c4f975edb90f7bf3a5de00956f53";
const LEDGER: &str =
    include_str!("../../../../docs/evidence/manifests/2000009-zve10-export-pairs.tsv");

fn input(key: &str) -> PathBuf {
    let path = env::var_os(key).map(PathBuf::from).unwrap_or_default();
    assert!(
        path.is_absolute() && path.is_file(),
        "set {key} to the absolute path specified in E2000009"
    );
    path
}

fn pipe(cmd: &mut Command, bytes: &[u8]) -> Output {
    let mut child = cmd
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .expect("could not launch the documented host tool");
    child.stdin.take().unwrap().write_all(bytes).unwrap();
    let result = child.wait_with_output().unwrap();
    assert!(
        result.status.success(),
        "{}",
        String::from_utf8_lossy(&result.stderr)
    );
    result
}

fn blob(bytes: &[u8]) -> String {
    let output = pipe(Command::new("git").args(["hash-object", "--stdin"]), bytes);
    String::from_utf8(output.stdout).unwrap().trim().to_owned()
}

fn ensure_ready(name: &str, expected: &str, size: usize) -> Vec<u8> {
    let path = input(name);
    assert!(
        path.symlink_metadata().unwrap().is_file(),
        "{name} must be a regular file"
    );
    let mut bytes = vec![];
    File::open(path)
        .unwrap()
        .take((size + 1) as u64)
        .read_to_end(&mut bytes)
        .unwrap();
    assert_eq!(bytes.len(), size, "unexpected {name} length");
    assert_eq!(blob(&bytes), expected, "wrong {name} revision");
    bytes
}

fn make_clip(path: &Path, shift: u32) {
    fs::create_dir(path).unwrap();
    let (black, fps) = if shift == 2 {
        (512, "23.976023976023978")
    } else {
        (128, "30.0")
    };
    let sidecar = format!(
        r#"{{"width":{W},"height":{H},"fps":{fps},"bayer":"RGGB","bit_depth":12,"container_bits":16,"shift":{shift},"black_level":{black},"frames":{FRAMES},"dropped":0}}"#
    );
    fs::write(path.join("meta.json"), sidecar).unwrap();
    let mut out = BufWriter::new(File::create_new(path.join("frames.raw")).unwrap());
    for pair in 0..FRAMES * PAIRS {
        for code in [pair >> 12, pair] {
            let word = ((code & 4095) as u16) << shift;
            out.write_all(&word.to_le_bytes()).unwrap();
        }
    }
    out.flush().unwrap();
}

fn export(python: &Path, source: &[u8], dir: &Path, bits: u32, kind: &str) -> PathBuf {
    let dest = dir.join(format!("{kind}-{bits}"));
    assert!(!dest.exists());
    let mut cmd = Command::new(python);
    cmd.current_dir(dir)
        .env_clear()
        .env("HOME", dir)
        .env("TMPDIR", dir);
    #[cfg(windows)]
    cmd.env("SystemRoot", env::var_os("SystemRoot").unwrap());
    // Send the verified bytes themselves so no subsequent path lookup can
    // select another revision. Neither recorder nor camera code is imported.
    pipe(
        cmd.args(["-I", "-B", "-", ".", "--out"])
            .arg(&dest)
            .arg("--bits")
            .arg(bits.to_string()),
        source,
    );
    dest
}

fn verify(clip: &Path, folder: &Path, bits: u32, shift: u32, corrected: bool) {
    let out = Command::new(env!("CARGO_BIN_EXE_zve10-dng-check"))
        .arg("compare")
        .arg(clip)
        .arg(folder)
        .output()
        .unwrap();
    let stdout = String::from_utf8(out.stdout).unwrap();
    let stderr = String::from_utf8(out.stderr).unwrap();
    assert_eq!(
        out.status.code(),
        Some(i32::from(!corrected)),
        "{stdout}{stderr}"
    );
    assert!(stdout.contains("codes=0..4095 distinct=4096 or_mask=0xfff"));
    let rate = match (shift, corrected) {
        (2, true) => "24000/1001 (nominal)",
        (2, false) => "23976/1000 (rounded)",
        _ => "30000/1000 (nominal)",
    };
    assert!(
        stdout.contains(&format!(
            "{bits}-bit strips: all samples match, FrameRate={rate}"
        )),
        "{stdout}"
    );
    if corrected {
        assert!(stderr.is_empty(), "{stderr}");
    } else {
        for key in [
            "UniqueCameraModel (50708)",
            "FrameRate (51044)",
            "DNG metadata mismatch",
        ] {
            assert!(stderr.contains(key), "{stderr}");
        }
    }
}

fn libtiff(path: &Path, corrected: bool) {
    let read = |name| {
        let out = Command::new(name)
            .arg(path)
            .env("LC_ALL", "C")
            .output()
            .unwrap();
        assert!(
            out.status.success(),
            "libtiff could not read {}",
            path.display()
        );
        String::from_utf8([out.stdout, out.stderr].concat()).unwrap()
    };
    let dump = read("tiffdump");
    let info = read("tiffinfo");
    let model = if corrected {
        r"ASCII (2) 12<Sony ZV-E10\0>"
    } else {
        "ASCII (2) 11<Sony ZV-E10>"
    };
    let rate = if corrected {
        "SRATIONAL (10)"
    } else {
        "RATIONAL (5)"
    };
    assert!(dump.contains(&format!("50708 (0xc614) {model}")), "{dump}");
    assert!(
        dump.contains(&format!("51044 (0xc764) {rate} 1<")),
        "{dump}"
    );
    let warned = info
        .lines()
        .any(|s| s.contains("UniqueCameraModel") && s.contains("null byte"));
    assert_eq!(warned, !corrected, "{info}");
}

fn compare_files(a: &Path, b: &Path, bits: u32, shift: u32) {
    for frame in 0..FRAMES {
        let name = format!("frame_{frame:06}.dng");
        libtiff(&a.join(&name), false);
        libtiff(&b.join(&name), true);
        let before = fs::read(a.join(&name)).unwrap();
        let after = fs::read(b.join(&name)).unwrap();
        assert_eq!(before.len(), STRIP + W * H * bits as usize / 8);
        assert_eq!(after.len(), before.len());
        let delta: Vec<_> = (0..STRIP)
            .filter(|&i| before[i] != after[i])
            .map(|i| (i, before[i], after[i]))
            .collect();
        let mut expected = vec![(230, 11, 12), (324, 5, 10)];
        if shift == 2 {
            expected.extend([(460, 168, 192), (464, 232, 233)]);
        }
        assert_eq!(delta, expected, "shift={shift} bits={bits} frame={frame}");
        assert!(before[STRIP..] == after[STRIP..], "strip changed in {name}");
        for (i, pair) in after[STRIP..]
            .chunks_exact(if bits == 12 { 3 } else { 4 })
            .enumerate()
        {
            let expected = (frame * PAIRS + i) & 0xFF_FFFF;
            let number = if bits == 12 {
                (usize::from(pair[0]) << 16) | (usize::from(pair[1]) << 8) | usize::from(pair[2])
            } else {
                let [a, b, c, d] = pair.try_into().unwrap();
                (usize::from(u16::from_le_bytes([a, b]) >> shift) << 12)
                    | usize::from(u16::from_le_bytes([c, d]) >> shift)
            };
            assert_eq!(number, expected, "{name} pair {i}");
        }
        let old = blob(&before);
        let new = blob(&after);
        let strip = blob(&after[STRIP..]);
        let expected = format!("{shift}\t{bits}\t{frame}\t{old}\t{new}\t{strip}");
        assert_eq!(
            LEDGER.lines().filter(|row| *row == expected).count(),
            1,
            "{expected}"
        );
        println!("shift={shift} bits={bits} frame={frame} old={old} new={new} strip={strip}");
    }
}

#[test]
#[ignore = "requires two pinned host scripts, Git, libtiff and an isolated Python with NumPy"]
fn complete_pair_cycle() {
    assert_eq!(LEDGER.lines().count(), 1 + 4 * FRAMES);
    let original = ensure_ready("ZVE10_DNG_OLD", OLD, 6908);
    let corrected = ensure_ready("ZVE10_DNG_NEW", NEW, 7063);
    let python = input("ZVE10_DNG_PYTHON");
    let root = Path::new(env!("CARGO_MANIFEST_DIR")).join("../../../artifacts/tests");
    fs::create_dir_all(&root).unwrap();
    let root = root
        .canonicalize()
        .unwrap()
        .join(format!("zve10-sequences-{}", std::process::id()));
    fs::create_dir(&root).unwrap();
    for shift in [2, 0] {
        let dir = root.join(format!("shift-{shift}"));
        make_clip(&dir, shift);
        for bits in [12, 16] {
            let before = export(&python, &original, &dir, bits, "original");
            let after = export(&python, &corrected, &dir, bits, "corrected");
            verify(&dir, &before, bits, shift, false);
            verify(&dir, &after, bits, shift, true);
            compare_files(&before, &after, bits, shift);
        }
    }
    for frame in 0..FRAMES {
        let compare = |bits| {
            let name = format!("corrected-{bits}/frame_{frame:06}.dng");
            let a = fs::read(root.join("shift-0").join(&name)).unwrap();
            let b = fs::read(root.join("shift-2").join(&name)).unwrap();
            a[STRIP..] == b[STRIP..]
        };
        assert!(compare(12), "pair stream depends on storage shift");
        assert!(!compare(16), "source word placement lost");
    }
    // The exported prefixes below are intentionally incomplete. Only the
    // read-only verifier can compare them with the saved frame count.
    let dir = root.join("shift-2");
    let input = dir.join("frames.raw");
    let length = fs::metadata(&input).unwrap().len();
    let raw = File::options().write(true).open(&input).unwrap();
    raw.set_len(length - 2).unwrap();
    drop(raw);
    let truncated = export(&python, &corrected, &dir, 12, "truncated");
    assert_eq!(fs::read_dir(&truncated).unwrap().count(), FRAMES - 1);
    for frame in 0..FRAMES - 1 {
        let name = format!("frame_{frame:06}.dng");
        assert!(
            fs::read(truncated.join(&name)).unwrap()
                == fs::read(dir.join("corrected-12").join(&name)).unwrap()
        );
    }
    let out = Command::new(env!("CARGO_BIN_EXE_zve10-dng-check"))
        .arg("compare")
        .arg(&dir)
        .arg(&truncated)
        .output()
        .unwrap();
    assert_eq!(out.status.code(), Some(1));
    let err = String::from_utf8(out.stderr).unwrap();
    assert!(
        err.contains("4 complete frames and 16588798 trailing bytes"),
        "{err}"
    );
    fs::remove_dir_all(&root).unwrap();
}
