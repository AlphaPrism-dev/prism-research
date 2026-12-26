//! E6400002. Read-only ILCE-6400 EC trace and QMP control comparison.
mod event;
mod frame;

use event::{Decoder, Event, PROFILE};
use frame::{Frame, Totals};
use serde::Deserialize;
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::fs::File;
use std::io::{BufRead, BufReader, Read};
use std::path::Path;
use std::process::ExitCode;

type Result<T> = std::result::Result<T, Box<dyn std::error::Error>>;
const MAGIC: &str = "A6ECF004";
const PINS: &str = include_str!("../inputs.json");
const ROLES: [&str; 7] = [
    "booted", "preview", "previewB", "recA", "recB", "after", "settled",
];

fn require(test: bool, message: &str) -> Result<()> {
    if !test {
        return Err(message.into());
    }
    Ok(())
}

fn sha(data: &[u8]) -> String {
    format!("{:x}", Sha256::digest(data))
}

fn regular(path: &Path, limit: u64) -> Result<File> {
    let info = path.symlink_metadata().map_err(|e| {
        format!(
            "{}: {e}. Run python -m tools.research.qemu_ec_capture --help",
            path.display()
        )
    })?;
    require(
        info.is_file() && info.len() <= limit,
        "expected bounded regular file",
    )?;
    Ok(File::open(path)?)
}

fn checked(path: &Path, size: usize, expected: &str) -> Result<Vec<u8>> {
    let mut data = Vec::new();
    regular(path, size as u64)?
        .take(size as u64 + 1)
        .read_to_end(&mut data)?;
    if data.len() != size || sha(&data) != expected {
        return Err(format!("{}: length or SHA-256 mismatch", path.display()).into());
    }
    Ok(data)
}

#[derive(Deserialize)]
struct Capture {
    schema: String,
    pins: String,
    plugin: Option<String>,
    trace: Option<String>,
    samples: Vec<Sample>,
}

#[derive(Deserialize)]
struct Sample {
    role: String,
    trace_bytes: Option<usize>,
    frame: u32,
    field: u32,
    counts: [u32; 3],
    auxiliary: frame::Counts,
    records: [u32; 4],
    resources: [[u32; 2]; 2],
    plane: [u32; 3],
    shared_byte: u8,
    nonzero_grid_bytes: usize,
    sha256: [String; 3],
}

fn ensure_ready(root: &Path) -> Result<(Capture, Vec<u8>)> {
    let config: Value = serde_json::from_str(PINS)?;
    require(
        config["schema"] == MAGIC && config["probes"] == sha(PROFILE.as_bytes()),
        "unexpected inputs or profile",
    )?;
    let file = regular(&root.join("capture.json"), 65536)?;
    let receipt: Capture = serde_json::from_reader(file.take(65537))?;
    require(
        receipt.schema == MAGIC && receipt.pins == sha(PINS.as_bytes()),
        "unknown capture schema or inputs",
    )?;
    require(
        receipt.trace.is_some() == receipt.plugin.is_some(),
        "unpaired plugin and trace",
    )?;
    let plugin = root.join("trace.so");
    if let Some(expected) = &receipt.plugin {
        let mut bytes = Vec::new();
        regular(&plugin, 16 << 20)?
            .take((16 << 20) + 1)
            .read_to_end(&mut bytes)?;
        require(sha(&bytes) == *expected, "observer SHA-256 mismatch")?;
    } else {
        require(
            !plugin.try_exists()? && receipt.samples.iter().all(|s| s.trace_bytes.is_none()),
            "unexpected observer or trace offset in a control",
        )?;
    }
    let image = checked(
        &root.join("qemu-run/av-cam.bin"),
        16674456,
        config["boot"]["av-cam.bin"]
            .as_str()
            .ok_or("missing image pin")?,
    )?;
    Ok((receipt, image))
}

fn sample(root: &Path, role: &str, s: &Sample, image: &[u8]) -> Result<Value> {
    require(role == s.role, "unexpected sample order")?;
    let ram = checked(&root.join(format!("{role}.bin")), 24 << 20, &s.sha256[0])?;
    let ext = checked(&root.join(format!("{role}-ext.bin")), 0x5000, &s.sha256[1])?;
    let grid = checked(&root.join(format!("{role}-stats.bin")), 4096, &s.sha256[2])?;
    require(
        ram[4096..0x810000] == image[4096..0x810000],
        "different ORIL instructions",
    )?;
    let word = |a: usize| {
        let i = a - 0x635c6000;
        u32::from_le_bytes(ram[i..i + 4].try_into().unwrap())
    };
    let pair = |a| [word(a), word(a + 8)];
    require(
        s.frame == word(0x6435184c)
            && s.field == word(0x64351858)
            && s.counts == [word(0x64351948), word(0x64351954), word(0x64351dd4)]
            && s.auxiliary == [4, 16, 20, 24, 28, 32].map(|i| word(0x64353570 + i))
            && s.records
                == [0x643f09c0, 0x643f09c8, 0x643f0a40, 0x643f0a48].map(|a| word(a) & 65535)
            && s.resources == [pair(0x641e395c), pair(0x641e3a7c)],
        "QMP frame fields differ from RAM",
    )?;
    let size = word(0x643f505c);
    require(
        s.plane == [word(0x643f5054), size & 65535, size >> 16] && s.plane == [0x1679a390, 44, 30],
        "unexpected statistics buffer",
    )?;
    require(
        s.shared_byte == ext[0x610]
            && s.nonzero_grid_bytes == grid[0x390..0xde0].iter().filter(|&&b| b != 0).count(),
        "external observation differs from the capture",
    )?;
    Ok(
        json!({"role":role,"frame":s.frame,"resources":s.resources,"auxiliary":s.auxiliary,
        "counts":s.counts,"source":s.records,"nonzero_grid_bytes":s.nonzero_grid_bytes,"shared":s.shared_byte}),
    )
}

/// Latest direct observations only. Do not fill missing entries from QMP.
#[derive(Default)]
struct Snapshot {
    display: Option<(u32, u32, [u32; 3])>,
    first: Option<[u32; 2]>,
    second: Option<[u32; 2]>,
    auxiliary: Option<frame::Counts>,
}

impl Snapshot {
    fn update(&mut self, hit: &Event) {
        let pair = |i| [hit.half(i, 4), hit.half(i, 12)];
        match hit.id {
            "shutter" => {
                self.display = Some((
                    hit.word(2, 0),
                    hit.word(2, 12),
                    [hit.word(0, 0), hit.word(0, 12), hit.word(1, 0)],
                ));
                self.auxiliary = Some(frame::words(hit, 3));
            }
            "dispatch" => {
                self.first = Some(pair(0));
                self.second = Some(pair(1));
            }
            "doneA" => self.first = Some(pair(0)),
            "doneB" => self.second = Some(pair(0)),
            "converted" => self.auxiliary = Some(frame::words(hit, 0)),
            _ => (),
        }
    }

    fn verify(&self, sample: &Sample) -> Result<()> {
        let [a, b, c, d] = sample.records;
        require(
            self.display == Some((sample.frame, sample.field, sample.counts)),
            "frame or selected counts",
        )?;
        require(
            self.first == Some([a, b]) && self.second == Some([c, d]),
            "exposure records",
        )?;
        require(self.auxiliary == Some(sample.auxiliary), "auxiliary counts")
    }
}

fn reduce(
    mut input: impl BufRead,
    levels: &[u32; 63],
    expected: &str,
    samples: &[Sample],
) -> Result<Value> {
    let mut decoder = Decoder::new()?;
    let mut frame = Vec::<Event>::new();
    let mut prev: Option<Frame> = None;
    let mut totals = Totals::default();
    let mut first = None;
    let mut line = Vec::new();
    let mut hash = Sha256::new();
    let mut prefix = 0;
    let mut snap = Snapshot::default();
    let mut cuts = Vec::new();
    let mut bytes = 0usize;
    loop {
        line.clear();
        let size = input.by_ref().take(4097).read_until(b'\n', &mut line)?;
        if size == 0 {
            break;
        }
        require(
            size <= 4096 && line.ends_with(b"\n"),
            "truncated or oversized line",
        )?;
        hash.update(&line);
        let hit = decoder
            .decode(&line)
            .map_err(|e| format!("event {}: {e}", decoder.events + 1))?;
        snap.update(&hit);
        bytes += size;
        if let Some(sample) = samples.get(cuts.len()) {
            let end = sample.trace_bytes.ok_or("missing QMP trace byte count")?;
            require(bytes <= end, "QMP checkpoint outside a line boundary")?;
            if bytes == end {
                snap.verify(sample)
                    .map_err(|e| format!("{} at event {}: {e}", sample.role, decoder.events))?;
                cuts.push(json!({"role":sample.role,"event":decoder.events,"probe":hit.id}));
            }
        }
        if hit.id == "arm" && !frame.is_empty() {
            let row = frame::analyze(&frame, &mut totals, levels)
                .map_err(|e| format!("interval {}: {e}", totals.frames + 1))?;
            if let Some(ref a) = prev {
                totals
                    .adjacent(a, &row)
                    .map_err(|e| format!("frame {}: {e}", row.number))?;
            }
            first.get_or_insert(row.number);
            prev = Some(row);
            frame.clear();
        }
        if frame.is_empty() && hit.id != "arm" {
            require(
                prefix == 0 && hit.id == "shadow" && hit.r[14] == 0x639225cd,
                "unknown prelude",
            )?;
            prefix += 1;
        } else {
            require(frame.len() < 100, "unbounded interval")?;
            frame.push(hit);
        }
    }
    require(
        format!("{:x}", hash.finalize()) == expected,
        "trace SHA-256 mismatch",
    )?;
    require(
        cuts.len() == samples.len(),
        "trace ended before the last QMP checkpoint",
    )?;
    require(
        totals.pairs > 0 && totals.changed_counts > 0 && totals.changed_inputs > 0,
        "insufficient adjacent intervals with changing values",
    )?;
    Ok(
        json!({"trace":expected,"events":decoder.events,"register_pc_differs":decoder.different_pc,"cuts":cuts,
        "prelude":prefix,"excluded_final_events":frame.len(),"first":first,"last":prev.map(|r|r.number),"counts":totals}),
    )
}

fn run(root: &Path) -> Result<Value> {
    let (receipt, image) = ensure_ready(root)?;
    require(
        receipt.samples.len() == ROLES.len(),
        "incomplete sample series",
    )?;
    let mut samples = Vec::new();
    for (role, row) in ROLES.iter().zip(receipt.samples.iter()) {
        samples.push(sample(root, role, row, &image).map_err(|e| format!("{role}: {e}"))?);
    }
    let trace_path = root.join("tcg.jsonl");
    let result = if let Some(digest) = receipt.trace {
        let file = regular(&trace_path, 256 << 20)?;
        reduce(
            BufReader::new(file),
            &frame::table(&image)?,
            &digest,
            &receipt.samples,
        )?
    } else {
        require(!trace_path.try_exists()?, "unexpected log in a control")?;
        Value::Null
    };
    Ok(json!({"schema":"A6ECR004","samples":samples,"timing":result}))
}

fn main() -> ExitCode {
    let mut args = std::env::args_os().skip(1);
    let (Some(dir), None) = (args.next(), args.next()) else {
        eprintln!("usage: ilce6400-ec-trace CAPTURE_DIRECTORY");
        return ExitCode::from(2);
    };
    match run(Path::new(&dir)) {
        Ok(v) => {
            println!("{v}");
            ExitCode::SUCCESS
        }
        Err(e) => {
            eprintln!("EC trace: {e}");
            ExitCode::FAILURE
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn refuses_partial_oversized_and_empty_logs() {
        for input in [vec![], vec![b'x'; 8], vec![b'a'; 4098]] {
            let digest = sha(&input);
            assert!(reduce(input.as_slice(), &[0; 63], &digest, &[]).is_err());
        }
    }

    #[test]
    fn a_cut_needs_independent_observations_of_every_group() {
        let mut s = Sample {
            role: "test".into(),
            trace_bytes: Some(50),
            frame: 8,
            field: 0,
            counts: [4; 3],
            auxiliary: [4, 0, 4, 4, 0, 2],
            records: [10, 11, 12, 13],
            resources: [[0; 2]; 2],
            plane: [0; 3],
            shared_byte: 0,
            nonzero_grid_bytes: 0,
            sha256: Default::default(),
        };
        let mut reading = Snapshot {
            display: Some((8, 0, [4; 3])),
            first: Some([10, 11]),
            second: Some([12, 13]),
            auxiliary: None,
        };
        assert!(reading.verify(&s).is_err());
        reading.auxiliary = Some(s.auxiliary);
        reading.verify(&s).unwrap();
        s.auxiliary[5] = 3;
        assert!(reading.verify(&s).is_err());
        s.auxiliary[5] = 2;
        s.records.swap(1, 2);
        assert!(reading.verify(&s).is_err());
    }

    #[test]
    fn table_is_bounded_and_must_descend() {
        assert!(frame::table(&[]).is_err());
        let mut bytes = vec![0; 0x63e6ac30 - 0x635c6000 + 63 * 6];
        assert!(frame::table(&bytes).is_err());
        for (i, p) in bytes[0x63e6ac30 - 0x635c6000..]
            .as_chunks_mut::<6>()
            .0
            .iter_mut()
            .rev()
            .enumerate()
        {
            p[..2].copy_from_slice(&((i + 1) as u16).to_le_bytes());
        }
        let t = frame::table(&bytes).unwrap();
        assert_eq!((t[0], t[62]), (63, 1));
    }
}
