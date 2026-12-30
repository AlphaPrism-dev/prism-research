//! E6400002 / E6400003. Read-only ILCE-6400 EC trace and QMP control comparison.
mod event;
mod frame;
mod grid;

use event::{Decoder, Event, PROFILE};
use frame::{Frame, Totals};
use serde::Deserialize;
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::collections::BTreeMap;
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

// Supplemental fields must be absent in v4 and present with values in v5.
// An explicit null is neither.
fn supplied<'de, D, T>(d: D) -> std::result::Result<Option<T>, D::Error>
where
    D: serde::Deserializer<'de>,
    T: Deserialize<'de>,
{
    T::deserialize(d).map(Some)
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Capture {
    schema: String,
    pins: String,
    plugin: Option<String>,
    trace: Option<String>,
    #[serde(default, deserialize_with = "supplied")]
    grid_plugin: Option<String>,
    #[serde(default, deserialize_with = "supplied")]
    grid_trace: Option<String>,
    samples: Vec<Sample>,
    qemu: String,
    executables: BTreeMap<String, String>,
    boot: Boot,
    repair: Repair,
}

#[derive(Deserialize)]
struct Boot {
    boot_wall_s: u32,
    nonblack: u32,
    sequencer: Sequencer,
}

#[derive(Deserialize)]
struct Sequencer {
    obj_pa: u32,
    index_pa: u32,
    table_va: u32,
    count: u32,
    step: u32,
    active: u32,
}

#[derive(Deserialize)]
struct Repair {
    poll: u32,
    nonblack: u32,
}

impl Capture {
    fn validate(&self) -> Result<()> {
        require(
            self.qemu.split_whitespace().nth(3) == Some("11.1.3")
                && self.executables.len() == 3
                && ["qemu-system-arm", "qemu-img", "qemu-io"]
                    .iter()
                    .all(|&id| {
                        self.executables.get(id).is_some_and(|s| {
                            s.len() == 64 && s.bytes().all(|b| b.is_ascii_hexdigit())
                        })
                    }),
            "missing emulator identity or incompatible version",
        )?;
        let b = &self.boot;
        let q = &b.sequencer;
        require(
            (25..=190).contains(&b.boot_wall_s)
                && (1000..=307200).contains(&b.nonblack)
                && (q.obj_pa, q.index_pa, q.table_va, q.count, q.step, q.active)
                    == (0x04330600, 0x04330614, 0x63e80f18, 43, 42, 1),
            "missing step-42 live view observation",
        )?;
        require(
            (1..=50).contains(&self.repair.poll)
                && (200000..=307200).contains(&self.repair.nonblack),
            "missing return to the bright display after card insertion",
        )?;
        require(
            self.samples.len() == ROLES.len()
                && self
                    .samples
                    .iter()
                    .zip(ROLES)
                    .all(|(s, name)| s.role == name)
                && self.samples.windows(2).all(|w| w[0].frame < w[1].frame),
            "unordered or repeated sample series",
        )?;
        for s in &self.samples {
            require(
                s.field == s.frame & 1 && s.trace_bytes.is_some() == self.trace.is_some(),
                "sample phase or trace mode",
            )?;
            if matches!(s.role.as_str(), "preview" | "previewB") {
                require(
                    s.resources == [[2, 0x1e], [0xffffff, 0xaf]],
                    "missing preview resource",
                )?;
            }
            if matches!(s.role.as_str(), "recA" | "recB") {
                require(
                    s.resources == [[0xffffff, 0xaf], [3, 0x17]],
                    "missing post-Movie resource",
                )?;
            }
        }
        Ok(())
    }
}

#[derive(Deserialize)]
struct Sample {
    role: String,
    trace_bytes: Option<usize>,
    #[serde(default, deserialize_with = "supplied")]
    grid_bytes: Option<usize>,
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

fn observer_binary(path: &Path, expected: &str) -> Result<()> {
    let mut bytes = Vec::new();
    regular(path, 16 << 20)?
        .take((16 << 20) + 1)
        .read_to_end(&mut bytes)?;
    require(sha(&bytes) == expected, "observer SHA-256 mismatch")
}

fn ensure_ready(root: &Path, with_grid: bool) -> Result<(Capture, Vec<u8>)> {
    let config: Value = serde_json::from_str(PINS)?;
    require(
        config["schema"] == MAGIC && config["probes"] == sha(PROFILE.as_bytes()),
        "unexpected inputs or profile",
    )?;
    let file = regular(&root.join("capture.json"), 65536)?;
    let receipt: Capture = serde_json::from_reader(file.take(65537))?;
    receipt.validate()?;
    grid::profile(&receipt, with_grid)?;
    if let Some(expected) = &receipt.grid_plugin {
        observer_binary(&root.join("grid.so"), expected)?;
    } else {
        require(
            !root.join("grid.so").try_exists()? && !root.join("grid.jsonl").try_exists()?,
            "unexpected supplemental observer",
        )?;
    }
    require(
        receipt.trace.is_some() == receipt.plugin.is_some(),
        "unpaired plugin and trace",
    )?;
    let plugin = root.join("trace.so");
    if let Some(expected) = &receipt.plugin {
        observer_binary(&plugin, expected)?;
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

fn sample(
    root: &Path,
    role: &str,
    s: &Sample,
    image: &[u8],
    observer: Option<&mut grid::Observer>,
) -> Result<Value> {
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
    if let Some(observer) = observer {
        observer.sample(&ram, image, s)?;
    }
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
    before_store: Option<Vec<Vec<u8>>>,
    matched_stores: usize,
}

impl Snapshot {
    fn update(&mut self, hit: &Event) -> Result<()> {
        frame::observation_base(hit)?;
        let pair = |i| [hit.half(i, 4), hit.half(i, 12)];
        match hit.id {
            "arm" => require(self.before_store.is_none(), "unpaired third-count store")?,
            "putC" => {
                require(self.before_store.is_none(), "duplicate third-count store")?;
                self.before_store = Some(hit.ram.clone());
            }
            "shutter" => {
                if let Some(prior) = self.before_store.take() {
                    require(
                        prior == hit.ram[2..4],
                        "timing or auxiliary data changed across third-count store",
                    )?;
                    self.matched_stores += 1;
                }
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
        Ok(())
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
    input: impl BufRead,
    levels: &[u32; 63],
    expected: &str,
    samples: &[Sample],
    mut observer: Option<grid::Observer>,
) -> Result<Value> {
    let mut log = event::Log::new(input, Decoder::new()?);
    let mut prefix_code = None;
    let mut frame = Vec::<Event>::new();
    let mut prev: Option<Frame> = None;
    let mut previous_two = None;
    let mut totals = Totals::default();
    let mut first = None;
    let mut prefix = 0;
    let mut snap = Snapshot::default();
    let mut cuts = Vec::new();
    while let Some(hit) = log.next()? {
        let decoder = &log.decoder;
        snap.update(&hit)
            .map_err(|e| format!("event {} ({}): {e}", decoder.events, hit.id))?;
        if let Some(g) = &mut observer {
            if let Some(code) = g
                .observe(&hit)
                .map_err(|e| format!("grid at EC event {} ({}): {e}", decoder.events, hit.id))?
            {
                require(
                    prefix_code.replace(code).is_none(),
                    "multiple grids in one interval",
                )?;
            }
        }
        if let Some(sample) = samples.get(cuts.len()) {
            let end = sample.trace_bytes.ok_or("missing QMP trace byte count")?;
            require(log.bytes <= end, "QMP checkpoint outside a line boundary")?;
            if log.bytes == end {
                snap.verify(sample)
                    .map_err(|e| format!("{} at event {}: {e}", sample.role, decoder.events))?;
                if let Some(g) = &mut observer {
                    g.checkpoint(sample)
                        .map_err(|e| format!("{} grid: {e}", sample.role))?;
                }
                cuts.push(json!({"role":sample.role,"event":decoder.events,"probe":hit.id}));
            }
        }
        if hit.id == "arm" && !frame.is_empty() {
            let row = frame::analyze(&frame, &mut totals, levels, prefix_code.take())
                .map_err(|e| format!("interval {}: {e}", totals.frames + 1))?;
            if let Some(ref a) = prev {
                totals
                    .adjacent(a, &row)
                    .map_err(|e| format!("frame {}: {e}", row.number))?;
                if let Some(ref earlier) = previous_two {
                    totals.compare_lags(earlier, a, &row);
                }
            }
            first.get_or_insert(row.number);
            previous_two = prev.replace(row);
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
    let decoder = log.finish(expected)?;
    require(
        cuts.len() == samples.len(),
        "trace ended before the last QMP checkpoint",
    )?;
    require(
        totals.pairs > 0 && totals.changed_counts > 0 && totals.changed_inputs > 0,
        "insufficient adjacent intervals with changing values",
    )?;
    let mut timing = json!({"trace":expected,"events":decoder.events,"register_pc_differs":decoder.different_pc,"cuts":cuts,
        "matched_store_readbacks":snap.matched_stores,"prelude":prefix,"excluded_final_events":frame.len(),
        "first":first,"last":prev.map(|r|r.number),"counts":totals});
    if let Some(g) = observer {
        timing["grid"] = g.finish(samples, totals.grid_calls, prefix_code.is_some())?;
    }
    Ok(timing)
}

fn run(root: &Path, with_grid: bool) -> Result<Value> {
    let (receipt, image) = ensure_ready(root, with_grid)?;
    let mut observer = receipt
        .grid_trace
        .map(|digest| grid::Observer::open(root, digest, &image))
        .transpose()?;
    let mut samples = Vec::new();
    for (role, row) in ROLES.iter().zip(receipt.samples.iter()) {
        samples.push(
            sample(root, role, row, &image, observer.as_mut())
                .map_err(|e| format!("{role}: {e}"))?,
        );
    }
    let trace_path = root.join("tcg.jsonl");
    let result = if let Some(digest) = receipt.trace {
        let file = regular(&trace_path, 256 << 20)?;
        reduce(
            BufReader::new(file),
            &frame::table(&image)?,
            &digest,
            &receipt.samples,
            observer,
        )?
    } else {
        require(!trace_path.try_exists()?, "unexpected log in a control")?;
        Value::Null
    };
    if with_grid {
        Ok(
            json!({"schema":"A6ECR006","samples":samples,"timing":result,
                  "pins":receipt.pins,"executables":receipt.executables}),
        )
    } else {
        Ok(json!({"schema":"A6ECR005","samples":samples,"timing":result}))
    }
}

fn main() -> ExitCode {
    let args: Vec<_> = std::env::args_os().skip(1).collect();
    let (dir, grid) = match args.as_slice() {
        [dir] if dir != "--grid" => (dir, false),
        [opt, dir] if opt == "--grid" => (dir, true),
        _ => {
            eprintln!("usage: ilce6400-ec-trace [--grid] CAPTURE_DIRECTORY");
            return ExitCode::from(2);
        }
    };
    match run(Path::new(dir), grid) {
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
            assert!(reduce(input.as_slice(), &[0; 63], &digest, &[], None).is_err());
        }
    }

    #[test]
    fn a_cut_needs_independent_observations_of_every_group() {
        let mut s = Sample {
            role: "test".into(),
            trace_bytes: Some(50),
            grid_bytes: None,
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
            ..Snapshot::default()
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
    fn terminal_checkpoint_still_requires_the_absolute_guest_object() {
        let mut read = Event {
            id: "shutter",
            cpu: 2,
            r: [0; 17],
            ram: vec![vec![0; 16], vec![0; 4], vec![0; 16], vec![0; 36]],
        };
        let mut snap = Snapshot::default();
        read.r[3] = 0x64351f04;
        assert!(snap.update(&read).is_err());
        assert!(snap.display.is_none());
        read.r[3] = 0x64350f04;
        snap.update(&read).unwrap();
        assert!(snap.display.is_some());
    }

    #[test]
    fn check_both_blocks_across_the_final_store() {
        for block in [None, Some((0, 0)), Some((1, 20))] {
            let mut snap = Snapshot::default();
            let mut put = Event {
                id: "putC",
                cpu: 2,
                r: [0; 17],
                ram: vec![vec![0; 16], vec![0; 36]],
            };
            put.r[3] = 0x64350f04;
            let mut read = Event {
                id: "shutter",
                cpu: 2,
                r: put.r,
                ram: vec![vec![0; 16], vec![0; 4]],
            };
            read.ram.extend(put.ram.clone());
            if let Some((i, j)) = block {
                put.ram[i][j] = 1;
            }
            snap.update(&put).unwrap();
            assert_eq!(snap.update(&read).is_err(), block.is_some());
        }
    }

    #[test]
    fn control_needs_launch_provenance_and_ordered_distinct_roles() {
        let mut input = json!({
            "schema": MAGIC, "pins":sha(PINS.as_bytes()), "plugin":null, "trace":null,
            "qemu":"QEMU emulator version 11.1.3",
            "executables":{"qemu-system-arm":"a".repeat(64),"qemu-img":"b".repeat(64),"qemu-io":"c".repeat(64)},
            "boot":{"boot_wall_s":25,"nonblack":2000,"sequencer":{
                "obj_pa":0x04330600,"index_pa":0x04330614,"table_va":0x63e80f18,"count":43,"step":42,"active":1}},
            "repair":{"poll":11,"nonblack":300000},
            "samples":[]
        });
        for (i, key) in ROLES.iter().enumerate() {
            let mut resources = [[2, 0x1e], [0xffffff, 0xaf]];
            if i >= 3 {
                resources = [[0xffffff, 0xaf], [3, 0x17]];
            }
            input["samples"].as_array_mut().unwrap().push(json!({
                "role":key,"trace_bytes":null,"frame":i,"field":i&1,
                "counts":[4,4,4],"records":[1,2,3,4],"auxiliary":[4,0,4,4,0,2],
                "resources":resources,"plane":[0,0,0],"shared_byte":0,"nonzero_grid_bytes":0,
                "sha256":["","",""]
            }));
        }
        let baseline = serde_json::from_value::<Capture>(input.clone()).unwrap();
        baseline.validate().unwrap();
        grid::profile(&baseline, false).unwrap();
        assert!(grid::profile(&baseline, true).is_err());
        let mut mixed = input.clone();
        mixed["grid_trace"] = Value::Null;
        assert!(serde_json::from_value::<Capture>(mixed).is_err());
        for key in ["qemu", "executables", "boot", "repair"] {
            let mut m = input.clone();
            m.as_object_mut().unwrap().remove(key);
            assert!(serde_json::from_value::<Capture>(m).is_err());
        }
        let mut repeated = serde_json::from_value::<Capture>(input.clone()).unwrap();
        repeated.samples[2].frame = 1;
        assert!(repeated.validate().is_err());
        let mut unchanged = serde_json::from_value::<Capture>(input).unwrap();
        unchanged.samples[3].resources = unchanged.samples[0].resources;
        assert!(unchanged.validate().is_err());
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
