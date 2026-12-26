//! Construct both sides of the comparison locally, with no exporter dependency.
use std::fs;
use std::path::{Path, PathBuf};
use std::process::Command;

const META: &str = r#"{
    "width": 4, "height": 4, "bayer": "RGGB", "bit_depth": 12,
    "frames": 1, "dropped": 7, "container_bits": 16,
    "shift": 2, "black_level": 512, "fps": 23.976023976023978
}"#;
const CODES: [u16; 16] = [
    0, 0xfff, 0xabc, 0x123, 0x080, 0x081, 0x03f, 0xc01, 0x555, 0xaaa, 0x7ff, 0x800, 0x100, 0x00f,
    1, 0x345,
];
const STRIP12: [u8; 24] = [
    0, 0x0f, 0xff, 0xab, 0xc1, 0x23, 8, 0, 0x81, 3, 0xfc, 1, 0x55, 0x5a, 0xaa, 0x7f, 0xf8, 0, 0x10,
    0, 0x0f, 0, 0x13, 0x45,
];
const DNG: &str = "dng/frame_000000.dng";

struct Case(PathBuf);
impl Case {
    fn new(name: &str) -> Self {
        let root = Path::new(env!("CARGO_MANIFEST_DIR")).join("../../../artifacts/tests");
        fs::create_dir_all(&root).unwrap();
        let dir = root.join(format!("zve10-{name}-{}", std::process::id()));
        fs::create_dir(&dir).unwrap();
        fs::create_dir(dir.join("dng")).unwrap();
        Self(dir)
    }

    fn put(&self, file: &str, data: impl AsRef<[u8]>) {
        fs::write(self.0.join(file), data).unwrap();
    }

    fn run(&self, mode: &str, success: bool) -> String {
        let mut cmd = Command::new(env!("CARGO_BIN_EXE_zve10-dng-check"));
        cmd.arg(mode).current_dir(&self.0);
        if mode == "still" {
            cmd.args(["envelope.raw", "uhd_rggb.raw"]);
        } else {
            cmd.arg(".");
        }
        let out = cmd.output().unwrap();
        let text = String::from_utf8([out.stdout, out.stderr].concat()).unwrap();
        assert_eq!(out.status.code(), Some(i32::from(!success)), "{text}");
        text
    }
}
impl Drop for Case {
    fn drop(&mut self) {
        fs::remove_dir_all(&self.0).unwrap();
    }
}

fn words(shift: u32) -> Vec<u8> {
    CODES
        .into_iter()
        .flat_map(|code| (code << shift).to_le_bytes())
        .collect()
}

// The constant offsets below are a separate prediction. Identity color
// coefficients are placeholders, not measurements or inputs to the comparison.
fn header(width: u32, height: u32, bits: u32, shift: u32) -> Vec<u8> {
    let scale = if bits == 16 { 1 << shift } else { 1 };
    let fields: [(u16, u16, u32, u32); 27] = [
        (254, 4, 1, 0),
        (256, 4, 1, width),
        (257, 4, 1, height),
        (258, 3, 1, bits),
        (259, 3, 1, 1),
        (262, 3, 1, 32803),
        (271, 2, 5, 338),
        (272, 2, 7, 344),
        (273, 4, 1, 480),
        (274, 3, 1, 1),
        (277, 3, 1, 1),
        (278, 4, 1, height),
        (279, 4, 1, width * height * bits / 8),
        (284, 3, 1, 1),
        (33421, 3, 2, 0x00020002),
        (33422, 1, 4, 0x02010100),
        (50706, 1, 4, 0x0401),
        (50707, 1, 4, 0x0101),
        (50708, 2, 12, 352),
        (50710, 1, 3, 0x020100),
        (50711, 3, 1, 1),
        (50714, 4, 1, 128 * scale),
        (50717, 4, 1, 4095 * scale),
        (50721, 10, 9, 364),
        (50728, 5, 3, 436),
        (50778, 3, 1, 21),
        (51044, 10, 1, 460),
    ];
    let mut out = b"II*\0\x08\0\0\0\x1b\0".to_vec();
    for (tag, kind, count, value) in fields {
        out.extend(tag.to_le_bytes());
        out.extend(kind.to_le_bytes());
        out.extend(count.to_le_bytes());
        out.extend(value.to_le_bytes());
    }
    out.extend([0; 4]);
    out.extend(b"Sony\0\0ZV-E10\0\0Sony ZV-E10\0");
    for n in [1u32, 0, 0, 0, 1, 0, 0, 0, 1, 1, 1, 1] {
        out.extend(n.to_le_bytes());
        out.extend(1u32.to_le_bytes());
    }
    let (n, d) = if shift == 2 {
        (24000u32, 1001u32)
    } else {
        (30000, 1000)
    };
    out.extend(n.to_le_bytes());
    out.extend(d.to_le_bytes());
    assert_eq!(out.len(), 468);
    out.extend([0; 12]);
    out
}

fn image(bits: u32, shift: u32) -> Vec<u8> {
    let mut out = header(4, 4, bits, shift);
    if bits == 12 {
        out.extend(STRIP12);
    } else {
        out.extend(words(shift));
    }
    out
}

fn as_declared(d: &mut [u8], short: bool, unsigned: bool) {
    if short {
        d[230] = 11; // 50708 count
    }
    if unsigned {
        d[324] = 5; // 51044 type
    }
    d[460..464].copy_from_slice(&23976u32.to_le_bytes());
    d[464..468].copy_from_slice(&1000u32.to_le_bytes());
}

// Independent observations for E2000006. Keep the default suite Rust-only.
#[test]
#[ignore = "optional cross-check with the libtiff 4.7.2 command-line tools"]
fn libtiff_declarations() {
    let c = Case::new("libtiff");
    for predicted in [true, false] {
        let mut d = header(3840, 2160, 12, 2);
        d.resize(12_442_080, 0);
        if predicted {
            as_declared(&mut d, true, true);
        }
        c.put(DNG, d);
        let read = |tool: &str| {
            let result = Command::new(tool)
                .arg(c.0.join(DNG))
                .env("LC_ALL", "C")
                .output()
                .unwrap();
            assert!(result.status.success(), "{tool} failed");
            String::from_utf8([result.stdout, result.stderr].concat()).unwrap()
        };
        let dump = read("tiffdump");
        let info = read("tiffinfo");
        let model = if predicted {
            "ASCII (2) 11<Sony ZV-E10>"
        } else {
            r"ASCII (2) 12<Sony ZV-E10\0>"
        };
        let rate = if predicted {
            "RATIONAL (5)"
        } else {
            "SRATIONAL (10)"
        };
        assert!(dump.contains(&format!("50708 (0xc614) {model}")), "{dump}");
        assert!(
            dump.contains(&format!("51044 (0xc764) {rate} 1<")),
            "{dump}"
        );
        assert_eq!(
            info.lines()
                .any(|s| s.contains("UniqueCameraModel") && s.contains("null byte")),
            predicted,
            "{info}"
        );
    }
}

#[test]
fn uhd_ramp_and_last_sample() {
    let c = Case::new("uhd");
    c.put(
        "meta.json",
        META.replace("\"width\": 4", "\"width\": 3840")
            .replace("\"height\": 4", "\"height\": 2160"),
    );
    let raw: Vec<_> = (0..4096u16).flat_map(|x| (4 * x).to_le_bytes()).collect();
    c.put("frames.raw", raw.repeat(2025));
    let packed: Vec<_> = (0..4096u32)
        .step_by(2)
        .flat_map(|x| {
            let [_, a, b, c] = ((x << 12) + x + 1).to_be_bytes();
            [a, b, c]
        })
        .collect();
    let mut d = header(3840, 2160, 12, 2);
    d.extend(packed.repeat(2025));
    assert_eq!(d.len(), 12_442_080);
    c.put(DNG, &d);
    assert!(c.run("compare", true).contains("distinct=4096"));
    as_declared(&mut d, true, true);
    c.put(DNG, &d);
    assert!(c.run("compare", false).contains("all samples match"));
    *d.last_mut().unwrap() ^= 1;
    c.put(DNG, d);
    assert!(c.run("compare", false).contains("row 2159, column 3839"));
}

#[test]
fn both_word_positions_and_export_depths() {
    let c = Case::new("depth");
    for shift in [0, 2] {
        let meta = if shift == 2 {
            META.to_owned()
        } else {
            META.replace("23.976023976023978", "30.0")
                .replace("512", "128")
                .replace("\"shift\": 2", "\"shift\": 0")
        };
        c.put("meta.json", meta);
        c.put("frames.raw", words(shift));
        let raw = c.run("raw", true);
        assert!(raw.contains("reported_dropped=7") && raw.contains("distinct=16"));
        for bits in [12, 16] {
            c.put(DNG, image(bits, shift));
            assert!(c
                .run("compare", true)
                .contains(&format!("{bits}-bit strips: all samples match")));
        }
    }
}

#[test]
fn declared_model_length_and_rate_type_are_independent_of_sample_equality() {
    let c = Case::new("metadata");
    c.put("meta.json", META);
    c.put("frames.raw", words(2));
    for short in [false, true] {
        for unsigned in [false, true] {
            let mut d = image(12, 2);
            as_declared(&mut d, short, unsigned);
            c.put(DNG, d);
            let log = c.run("compare", !short && !unsigned);
            assert!(log.contains("all samples match, FrameRate=23976/1000 (rounded)"));
            assert_eq!(log.contains("UniqueCameraModel (50708)"), short);
            assert_eq!(log.contains("FrameRate (51044)"), unsigned);
        }
    }
}

#[test]
fn nominal_movie_header_diff_is_independent_of_strip_depth() {
    let c = Case::new("nominal");
    c.put("meta.json", META);
    c.put("frames.raw", words(2));
    for bits in [12, 16] {
        let nominal = image(bits, 2);
        let mut predicted = nominal.clone();
        as_declared(&mut predicted, true, true);
        let diff: Vec<_> = predicted
            .iter()
            .zip(&nominal)
            .enumerate()
            .filter_map(|(i, (&a, &b))| (a != b).then_some((i, a, b)))
            .collect();
        assert_eq!(
            diff,
            [
                (230, 11, 12),
                (324, 5, 10),
                (460, 0xa8, 0xc0),
                (464, 0xe8, 0xe9)
            ]
        );
        assert_eq!(predicted[363], 0);
        c.put(DNG, &predicted);
        assert!(c.run("compare", false).contains("all samples match"));
        c.put(DNG, &nominal);
        assert!(c.run("compare", true).contains("24000/1001 (nominal)"));
    }
}

#[test]
fn reject_tiff_and_payload_mutants() {
    let c = Case::new("mutations");
    c.put("meta.json", META);
    c.put("frames.raw", words(2));
    for (offset, expected) in [
        (0, "classic II"),
        (4, "classic II"),
        (8, "classic II"),
        (334, "classic II"),
        (30, "tag 256"),
        (42, "tag 257"),
        (54, "bits per sample"),
        (66, "tag 259"),
        (86, "tag 271"),
        (90, "offset for tag 271"),
        (114, "tag 273"),
        (162, "tag 279"),
        (188, "tag 33421"),
        (198, "tag 33422"),
        (226, "tag 50708"),
        (234, "offset for tag 50708"),
        (270, "tag 50714"),
        (282, "tag 50717"),
        (294, "offset for tag 50721"),
        (306, "offset for tag 50728"),
        (330, "offset for tag 51044"),
        (363, "tag 50708"),
        (368, "denominator"),
        (440, "denominator"),
        (460, "disagrees"),
        (467, "positive FrameRate"),
        (480, "row 0, column 0"),
        (503, "row 3, column 3"),
    ] {
        let mut d = image(12, 2);
        d[offset] ^= if offset == 467 { 128 } else { 1 };
        c.put(DNG, d);
        let text = c.run("compare", false);
        assert!(text.contains(expected), "byte {offset}: {text}");
    }
    for size in [0, 337, 479, 503, 505] {
        let mut d = image(12, 2);
        d.resize(size, 0);
        c.put(DNG, d);
        c.run("compare", false);
    }
    let mut d = image(16, 2);
    d[481] ^= 1;
    c.put(DNG, d);
    assert!(c.run("compare", false).contains("column 0"));
}

#[test]
fn raw_trailers_discarded_bits_and_sequence_integrity() {
    let c = Case::new("sequence");
    c.put("meta.json", META);
    c.put(DNG, image(12, 2));
    for size in [31, 33, 64] {
        let mut raw = words(2);
        raw.resize(size, 0);
        c.put("frames.raw", raw);
        assert!(c.run("compare", false).contains("trailing bytes"));
    }
    for word in [1u16, 0x4000] {
        let mut raw = words(2);
        raw[..2].copy_from_slice(&word.to_le_bytes());
        c.put("frames.raw", raw);
        assert!(c.run("compare", false).contains("outside 12 bits"));
    }
    c.put("frames.raw", words(2));
    c.put("dng/frame_000001.dng", image(12, 2));
    assert!(c.run("compare", false).contains("found 2 DNG"));
    // The second frame starts with code 0x123 instead of zero.
    let mut second = words(2);
    second[..2].copy_from_slice(&0x048cu16.to_le_bytes());
    c.put("frames.raw", [words(2), second].concat());
    c.put("meta.json", META.replace("\"frames\": 1", "\"frames\": 2"));
    assert!(c.run("compare", false).contains("frame 1 row 0, column 0"));
    let mut next = image(12, 2);
    next[480..482].copy_from_slice(&[0x12, 0x3f]);
    c.put("dng/frame_000001.dng", next);
    c.run("compare", true);
    c.put("dng/frame_000001.dng", image(16, 2));
    assert!(c.run("compare", false).contains("inconsistent export"));
    fs::rename(c.0.join(DNG), c.0.join("dng/frame_000002.dng")).unwrap();
    assert!(c.run("compare", false).contains("frame_000000.dng"));
}

#[test]
fn still_wrap_and_edges() {
    let c = Case::new("still");
    let mut src = vec![0; 6080 * 2162 * 2];
    let mut dst = vec![0; 3840 * 2160 * 2];
    // Source row 0 and the unselected gap must never become pixels.
    src[0] = 255;
    src[(6080 + 4159) * 2] = 255;
    for (y, x, sy, sx, value) in [
        (0, 0, 1, 4160, 4u8),
        (0, 1919, 1, 6079, 8),
        (0, 1920, 2, 0, 12),
        (1, 0, 2, 4160, 16),
        (2159, 3839, 2161, 1919, 20),
    ] {
        src[2 * (6080 * sy + sx)] = value;
        dst[2 * (3840 * y + x)] = value;
    }
    c.put("envelope.raw", src);
    c.put("uhd_rggb.raw", &dst);
    c.run("still", true);
    dst[1920 * 2] = 0;
    c.put("uhd_rggb.raw", &dst);
    assert!(c.run("still", false).contains("row 0, column 1920"));
    c.put("uhd_rggb.raw", &dst[2..]);
    assert!(c.run("still", false).contains("3840x2160 output"));
}
