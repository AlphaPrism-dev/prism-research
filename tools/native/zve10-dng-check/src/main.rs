//! Read-only checks for saved Bayer data. See README.md and E2000006.
mod clip;
mod dng;
#[cfg(test)]
mod tests;

use clip::Clip;
use std::fs::{self, File};
use std::io::{Read, Seek, SeekFrom};
use std::path::Path;
use std::process::ExitCode;

type Result<T> = std::result::Result<T, Box<dyn std::error::Error>>;

const USAGE: &str = "usage: zve10-dng-check raw CLIP
       zve10-dng-check compare CLIP [DNG_DIR]
       zve10-dng-check still ENVELOPE UHD_RAW";

fn ensure_ready(path: &Path) -> Result<File> {
    let open = || -> std::io::Result<File> {
        if !path.symlink_metadata()?.is_file() {
            return Err(std::io::Error::other("expected a regular file"));
        }
        File::open(path)
    };
    open().map_err(|e| format!("{}: {e}", path.display()).into())
}

fn le_word(line: &[u8], x: usize) -> u16 {
    u16::from_le_bytes([line[2 * x], line[2 * x + 1]])
}

// A pair is a 24-bit MSB-first stream. The two overlapping 16-bit
// windows start at byte 0 and byte 1, independent of TIFF byte order.
fn packed12(line: &[u8], x: usize) -> u16 {
    let i = 3 * x / 2;
    let window = u16::from_be_bytes([line[i], line[i + 1]]);
    if x.is_multiple_of(2) {
        window >> 4
    } else {
        window & 4095
    }
}

struct Samples {
    seen: [bool; 4096],
    mask: u16,
}

impl Samples {
    fn new() -> Self {
        Self {
            seen: [false; 4096],
            mask: 0,
        }
    }

    fn row(&mut self, words: &[u8], shift: u32, other: &[u8]) -> Result<()> {
        if !other.is_empty() && other.len() != words.len() && 4 * other.len() != 3 * words.len() {
            return Err("comparison row has the wrong length".into());
        }
        for x in 0..words.len() / 2 {
            let word = le_word(words, x);
            if word & !(4095u16 << shift) != 0 {
                return Err(format!(
                    "column {x}: word {word:#06x} outside 12 bits at shift {shift}"
                )
                .into());
            }
            let code = word >> shift;
            self.seen[code as usize] = true;
            self.mask |= code;
            if !other.is_empty() {
                let restored = if other.len() == words.len() {
                    le_word(other, x)
                } else {
                    packed12(other, x) << shift
                };
                if restored != word {
                    return Err(format!(
                        "column {x}: source {word:#06x}, reconstructed {restored:#06x}"
                    )
                    .into());
                }
            }
        }
        Ok(())
    }

    fn report(&self) {
        let codes = self
            .seen
            .iter()
            .enumerate()
            .filter_map(|(i, &s)| s.then_some(i));
        println!(
            "codes={}..{} distinct={} or_mask={:#05x}",
            codes.clone().next().unwrap(),
            codes.clone().next_back().unwrap(),
            codes.count(),
            self.mask
        );
    }
}

fn still(envelope: &Path, uhd: &Path) -> Result<()> {
    let mut src = ensure_ready(envelope)?;
    let mut dst = ensure_ready(uhd)?;
    if src.metadata()?.len() != 6080 * 2162 * 2 || dst.metadata()?.len() != 3840 * 2160 * 2 {
        return Err("expected 6080x2162 input and 3840x2160 output in little-endian words".into());
    }
    let mut samples = Samples::new();
    let mut row = [0; 3840 * 2];
    let mut saved = [0; 3840 * 2];
    for y in 0..2160 {
        // The last 1920 words of row y+1 and the first 1920 of y+2 are contiguous.
        src.seek(SeekFrom::Start(((y + 1) * 6080 + 4160) * 2))?;
        src.read_exact(&mut row)?;
        dst.read_exact(&mut saved)?;
        samples
            .row(&row, 2, &saved)
            .map_err(|e| format!("row {y}, {e}"))?;
    }
    println!("still 3840x2160 all selected words match");
    samples.report();
    Ok(())
}

fn clip(dir: &Path, dng_dir: Option<&Path>) -> Result<()> {
    let meta = ensure_ready(&dir.join("meta.json"))?;
    let mut text = String::new();
    meta.take(4097).read_to_string(&mut text)?;
    if text.len() > 4096 {
        return Err("meta.json exceeds 4096 bytes".into());
    }
    let clip = Clip::parse(&text)?;
    let mut raw = ensure_ready(&dir.join("frames.raw"))?;
    clip.check_length(raw.metadata()?.len())?;
    if let Some(folder) = dng_dir {
        let mut count = 0u64;
        for entry in fs::read_dir(folder).map_err(|e| format!("{}: {e}", folder.display()))? {
            if entry?
                .path()
                .extension()
                .is_some_and(|s| s.eq_ignore_ascii_case("dng"))
            {
                count += 1;
            }
        }
        if count != clip.frames {
            return Err(format!("found {count} DNG files, expected {}", clip.frames).into());
        }
    }

    let mut samples = Samples::new();
    let mut row = vec![0; clip.width * 2];
    let mut other = Vec::new();
    let mut profile = None;
    for i in 0..clip.frames {
        let mut image = if let Some(folder) = dng_dir {
            let mut file = ensure_ready(&folder.join(format!("frame_{i:06}.dng")))?;
            let frame = dng::inspect(&mut file, &clip).map_err(|e| format!("frame {i}: {e}"))?;
            other.resize(clip.width * frame.bits / 8, 0);
            if file.metadata()?.len() != (dng::STRIP + other.len() * clip.height) as u64 {
                return Err(format!("frame {i}: DNG length disagrees with strip end").into());
            }
            if profile.as_ref().is_some_and(|p| *p != frame) {
                return Err(format!("frame {i}: inconsistent export profile").into());
            }
            profile = Some(frame);
            Some(file)
        } else {
            None
        };
        for y in 0..clip.height {
            raw.read_exact(&mut row)?;
            if let Some(file) = &mut image {
                file.read_exact(&mut other)?;
            }
            samples
                .row(&row, clip.shift, &other)
                .map_err(|e| format!("frame {i} row {y}, {e}"))?;
        }
    }
    println!(
        "{}x{} frames={} shift={} reported_dropped={}",
        clip.width, clip.height, clip.frames, clip.shift, clip.dropped
    );
    samples.report();
    if let Some(p) = profile {
        println!(
            "{}-bit strips: all samples match, FrameRate={}/{} ({})",
            p.bits,
            p.rate.0,
            p.rate.1,
            if p.rounded { "rounded" } else { "nominal" }
        );
        if p.short_model {
            eprintln!("UniqueCameraModel (50708): no NUL in the 11 declared bytes, expected 12");
        }
        if p.unsigned_rate {
            eprintln!("FrameRate (51044): type 5 (RATIONAL), expected 10 (SRATIONAL)");
        }
        if p.short_model || p.unsigned_rate {
            return Err("DNG metadata mismatch".into());
        }
    }
    Ok(())
}

fn main() -> ExitCode {
    let args: Vec<_> = std::env::args_os().skip(1).collect();
    let result = match args.as_slice() {
        [cmd, dir] if cmd == "raw" => clip(Path::new(dir), None),
        [cmd, dir] if cmd == "compare" => clip(Path::new(dir), Some(&Path::new(dir).join("dng"))),
        [cmd, dir, dng] if cmd == "compare" => clip(Path::new(dir), Some(Path::new(dng))),
        [cmd, src, dst] if cmd == "still" => still(Path::new(src), Path::new(dst)),
        _ => {
            eprintln!("{USAGE}");
            return ExitCode::from(2);
        }
    };
    match result {
        Ok(()) => ExitCode::SUCCESS,
        Err(e) => {
            eprintln!("zve10-dng-check: {e}");
            ExitCode::FAILURE
        }
    }
}
