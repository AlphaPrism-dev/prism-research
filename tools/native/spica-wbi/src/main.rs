//! Read E3000003 or E3000004 captures. No guest, plugin, firmware or disk image is opened.
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::collections::{BTreeMap, BTreeSet};
use std::path::Path;
use std::{env, fs, process};

type Result<T> = std::result::Result<T, String>;
const SITES: &str = include_str!("../sites.tsv");
const FILE_SITES: &str = include_str!("../files.tsv");
const LATE_SITES: &str = include_str!("../late.tsv");
const ORIGIN_SITES: &str = include_str!("../origin.tsv");
const REFRESH_SITES: &str = include_str!("../refresh.tsv");
const STRIPE_SITES: &str = include_str!("../stripe.tsv");
const PAIR: [u32; 4] = [0x11e28c00, 88000, 0x11e3e400, 88000];
const PRIMARY: u32 = 0x6434ca54;
const SUB: u32 = 0x64351898;
const SP: usize = 13;
const LR: usize = 14;

macro_rules! require {
    ($ok:expr, $($arg:tt)+) => {
        if !($ok) { return Err(format!($($arg)+)); }
    };
}

mod files;
mod late;
mod movie;
mod origin;
mod refresh;
mod stripe;
mod tasks;

#[derive(Debug, Default)]
struct Hit {
    at: usize,
    id: String,
    regs: [u32; 15],
}

impl std::ops::Index<usize> for Hit {
    type Output = u32;
    fn index(&self, n: usize) -> &u32 {
        &self.regs[n]
    }
}

struct Access {
    at: usize,
    pc: u32,
    va: u32,
    pa: u32,
    write: bool,
    size: u32,
    value: u64,
    repeat: u64,
}

#[derive(Default)]
struct Trace {
    hits: Vec<Hit>,
    ram: Vec<Access>,
}

fn hex(s: &Value) -> Result<u32> {
    let n = s.as_str().and_then(|v| v.strip_prefix("0x")).unwrap_or("");
    u32::from_str_radix(n, 16).map_err(|_| format!("invalid word {s}"))
}

fn sha(b: &[u8]) -> String {
    format!("{:x}", Sha256::digest(b))
}

fn selector(n: u32, d: u32, wide: bool) -> Result<(u32, u32)> {
    require!(d != 0, "unexpected zero ratio denominator");
    let zoom = (n.wrapping_shl(6) / d) & 0xffff;
    Ok((zoom, u32::from(!wide && zoom > 96)))
}

fn read(dir: &Path, name: &str, max: u64) -> Result<Vec<u8>> {
    let path = dir.join(name);
    let meta = path
        .symlink_metadata()
        .map_err(|e| format!("missing {name} ({e}). Run the E3000003 QMP capture first"))?;
    require!(
        meta.is_file() && meta.len() <= max,
        "invalid or oversized {name}"
    );
    fs::read(path).map_err(|e| e.to_string())
}

fn sites(profile: &str) -> Result<(&'static str, char)> {
    match profile {
        "flow" => Ok((SITES, 'f')),
        "tasks" => Ok((SITES, 't')),
        "ram" => Ok((SITES, 'm')),
        "plain" => Ok((SITES, '-')),
        "files" => Ok((FILE_SITES, 'l')),
        "late" => Ok((LATE_SITES, 'r')),
        "origin" => Ok((ORIGIN_SITES, 'o')),
        "refresh" => Ok((REFRESH_SITES, 'g')),
        "stripe" => Ok((STRIPE_SITES, 's')),
        _ => Err("unknown profile".into()),
    }
}

fn parse_trace(bytes: &[u8], profile: &str, count: u64) -> Result<Trace> {
    let (table, flag) = sites(profile)?;
    let mut specs = BTreeMap::new();
    for row in table.lines().skip(1) {
        let fields: Vec<_> = row.split('\t').collect();
        require!(fields.len() == 3, "bad probe table");
        if fields[2].contains(flag) {
            specs.insert(fields[0], (fields[1], 0u64));
        }
    }
    let mut trace = Trace::default();
    let mut lines = 0;
    for (i, line) in std::str::from_utf8(bytes)
        .map_err(|e| e.to_string())?
        .lines()
        .enumerate()
    {
        let at = i + 1;
        let v: Value = serde_json::from_str(line).map_err(|e| format!("line {at} {e}"))?;
        require!(
            v["cpu"].as_u64().is_some_and(|x| x < 4),
            "bad vCPU on line {at}"
        );
        if v["type"] == "probe_hit" {
            let id = v["id"].as_str().ok_or("missing id")?;
            let (va, hit) = specs
                .get_mut(id)
                .ok_or_else(|| format!("unknown site {id}"))?;
            *hit += 1;
            // va is the matched instruction. regs.pc need not advance inside the block.
            require!(
                v["va"] == *va && v["hit"].as_u64() == Some(*hit),
                "wrong VA or hit sequence on line {at}"
            );
            let mut regs = [0u32; 15];
            for (j, r) in regs.iter_mut().enumerate() {
                let key = match j {
                    SP => "sp".into(),
                    LR => "lr".into(),
                    _ => format!("r{j}"),
                };
                *r = hex(&v["regs"][key])?;
            }
            trace.hits.push(Hit {
                at,
                id: id.into(),
                regs,
            });
        } else {
            require!(
                matches!(profile, "ram" | "files" | "origin" | "refresh")
                    && v["type"] == "mem"
                    && v["dev"] == "RAM",
                "unexpected event on line {at}"
            );
            let pa = hex(&v["pa"])?;
            let size = v["size"].as_u64().ok_or("bad size")?;
            let repeat = v["repeat"].as_u64().ok_or("bad repeat")?;
            require!(
                matches!(size, 1 | 2 | 4 | 8 | 16)
                    && (1..=u32::MAX as u64).contains(&repeat)
                    && pa < 0x40000000
                    && (v["rw"] == "W" || v["rw"] == "R"),
                "invalid memory event on line {at}"
            );
            let val = v["val"]
                .as_str()
                .and_then(|s| s.strip_prefix("0x"))
                .ok_or("missing value")?;
            trace.ram.push(Access {
                at,
                pc: hex(&v["pc"])?,
                va: hex(&v["va"])?,
                pa,
                write: v["rw"] == "W",
                size: size as u32,
                value: u64::from_str_radix(val, 16).map_err(|e| e.to_string())?,
                repeat,
            });
        }
        lines += 1;
    }
    require!(
        lines == count && (1..85000).contains(&count),
        "empty, truncated or capped trace"
    );
    Ok(trace)
}

fn one<'a>(hits: &'a [Hit], id: &str) -> Result<&'a Hit> {
    let mut it = hits.iter().filter(|h| h.id == id);
    let at = hits.first().map_or(0, |h| h.at);
    let first = it
        .next()
        .ok_or_else(|| format!("missing {id} near line {at}"))?;
    require!(it.next().is_none(), "ambiguous {id} near line {at}");
    Ok(first)
}

fn checkpoints(r: &Value, mode: &str) -> Result<()> {
    let (active, drive, menu) = match mode {
        "hd" => (
            5,
            0x17,
            "73bab2ded8d9243b106c34550b38785be423d735893594e69c83b16e6eb044ed",
        ),
        "4k24" => (
            31,
            4,
            "9024ffbb8775aea84a42fe3a5ba88503dbc8c13052357a577d9ce93eb3a16f9b",
        ),
        "4k30" => (
            19,
            0,
            "9ec9527c506a17175bd79e0ebd9f85c1a6ff6f8fabd6240a3797478a0f80bd12",
        ),
        _ => return Err("unknown mode".into()),
    };
    let wide = mode != "hd";
    let (w, h, fmt, split, callback, kind, hashes) = if wide {
        (
            3840,
            2160,
            4,
            2,
            0x63917085,
            "mov_4k",
            [
                "307d37f0178f1b56310957d688a7296baac15c2bad57cca5f845556ab0ff1d92",
                "be7909bb63512f3d84b97a2401a0c27d56a24b124c717dd0bc20e87ea846acb7",
            ],
        )
    } else {
        (
            1920,
            1080,
            0,
            0,
            0x63913405,
            "mov",
            [
                "b820638d61e87e92e290a83739b5e61e2023be71f8cacf5f8e0b00e5fe6ecdaa",
                "79807e4402daadfebe3d29cc8ff7fc6262e82a7a6c6b7d3b5795159d2621ba32",
            ],
        )
    };
    let s = r["samples"].as_array().ok_or("missing samples")?;
    let selected = if mode == "4k30" { 10 } else { 6 };
    let zoom = r["zoom"].as_str().ok_or("missing Zoom control")?;
    let preview = selected
        + match zoom {
            "off" => 1,
            "2x" => 7,
            "sweep" => 14,
            _ => return Err("unsupported Zoom control".into()),
        };
    require!(
        s.len() == preview + if zoom == "sweep" { 7 } else { 5 }
            && s[5]["ppm"] == "310647aff3eaf543acdbf18ffed339d930913179b5ee9cdc4c12f978b7bddce6"
            && s[5]["fmt"][0] == 0
            && s[5]["fmt"][1] == 0
            && s[selected]["ppm"] == menu
            && s[6]["fmt"][0] == fmt
            && s[6]["fmt"][1] == fmt
            && s[preview]["geometry"] == json!([1024, 684])
            && s[preview]["primary"] == json!([0, 0, 0, 0])
            && s[preview]["active"][0] == 3
            && s[preview]["active"][1] == 0
            && s[preview]["resources"][0][0]
                .as_u64()
                .is_some_and(|id| (1..0xffffff).contains(&id))
            && s[preview]["resources"][0][1] == 0x37
            && s[preview]["resources"][0][2] == 0x1e
            && s[preview]["resources"][1] == json!([0xffffff, 0x39, 0xaf])
            && s[preview]["fmt"][0] == fmt
            && s[preview]["fmt"][1] == fmt,
        "missing menu or preview control"
    );
    let edges = r["edges"].as_array().ok_or("missing QMP edges")?;
    let mut keys = vec![
        "m",
        "up",
        "right",
        "down",
        "down",
        "down",
        "ret",
        "up",
        if wide { "ret" } else { "m" },
    ];
    if mode == "4k30" {
        keys.extend(["down", "ret", "up", "up", "up", "ret"]);
    }
    if zoom != "off" {
        require!(
            s[selected + 1]["ppm"]
                == "3c93cc12f97d12ca7034dde053083f022507e2858e0d04a10ff919ada2c96da2"
                && s[selected + 4]["ppm"]
                    == "6d3afa8a5d9f18dd3f77f4c2da9463780aa682a438e7a7c436cf6f558802b1bc",
            "Zoom page or applied Digital Zoom setting differs"
        );
        keys.extend([
            "right", "right", "right", "right", "down", "ret", "down", "down", "ret",
        ]);
    }
    if zoom == "sweep" {
        let inward = &s[preview + 3]["ratios"][1];
        let outward = &s[preview + 4]["ratios"][1];
        require!(
            inward[0].as_u64().is_some_and(|n| n >= 26)
                && inward[1] == 16
                && outward[0].as_u64().is_some_and(|n| (16..=22).contains(&n))
                && outward[1] == 16,
            "zoom did not cross and return at the paused checkpoints"
        );
        keys.extend(["right", "right", "right", "ret", "right", "ret"]);
        keys.extend(["left"; 13]);
        keys.extend(["ret", "m", "m", "r", "ret", "right", "left", "ret", "r"]);
        require!(
            s[selected + 12]["ppm"]
                == "aba11fa52a06da6601e6e7b4549b8f3ed552648446fffaf771ba60f3cda9ac16",
            "Center key assignment did not match Zoom"
        );
    } else {
        if zoom == "2x" {
            keys.extend(["up", "ret", "up", "up", "ret"]);
        } else {
            keys.push("m");
        }
        keys.extend(["r", "r"]);
    }
    require!(
        edges.len() == keys.len() * 2
            && edges.windows(2).all(|p| {
                let (Some(a), Some(b), Some(t), Some(u)) = (
                    p[0][3].as_u64(),
                    p[1][3].as_u64(),
                    p[0][4].as_f64(),
                    p[1][4].as_f64(),
                ) else {
                    return false;
                };
                a <= b && t < u
            })
            && edges
                .as_chunks::<2>()
                .0
                .iter()
                .zip(keys)
                .all(|(pair, key)| pair[0][1] == key
                    && pair[0][2] == true
                    && pair[1][1] == key
                    && pair[1][2] == false),
        "unexpected QMP key sequence"
    );
    let samples = &s[preview + 1..s.len() - 1];
    require!(
        s.iter()
            .all(|sample| sample["sizes"] == json!([0, 0, 0, 0])),
        "size mirror changed, inspect the new observation"
    );
    if zoom == "2x" {
        require!(
            matches!(
                s[selected + 6]["ppm"].as_str(),
                Some(
                    "e30136fea26740cc468fdf56b623a89bb02f9d6a240be4ed45f1bbe89e81db95"
                        | "eda80cbd41e2fff4b8f18db4ed546496446e8d4e08c5d9800964ea5b89910ec9"
                )
            ) && samples.iter().any(|x| x["ratios"][1] == json!([32, 16])),
            "missing 2x screen or ratio in RAM"
        );
    }
    require!(
        samples.iter().any(|x| x["resources"][1][0]
            .as_u64()
            .is_some_and(|n| (1..0xffffff).contains(&n))
            && x["resources"][1][1] == 0x39
            && x["resources"][1][2] == drive),
        "missing active resource"
    );
    require!(
        r["tables"][kind] == json!(hashes),
        "unexpected extracted file digests"
    );
    let recorded = samples.iter().find(|x| {
        x["geometry"] == json!([w, h])
            && x["active"] == json!([active, split, 4, callback, 0x638f79fd])
            && x["resources"][0] == json!([0xffffff, 0x37, 0xaf])
            && x["resources"][1][1] == 0x39
            && x["resources"][1][2] == drive
            && x["fmt"][0] == fmt
            && x["fmt"][1] == fmt
            && x["owners"] == json!([PAIR[0], PAIR[2]])
            && x["payloads"] == json!(hashes)
            && x["primary"] == json!(PAIR)
            && x["controls"][0] == json!(PAIR)
            && (!wide || x["controls"][1] == json!(PAIR))
            && x["threshold"] == 96
    });
    let recorded = recorded.ok_or("no matching movie descriptor, geometry and both Y+C buffers")?;
    for i in 0..4 {
        let entry = 0x6434c488 + 0xf8 * i;
        let owner = 0x6434c418 + 0x38 * (i / 2);
        let plane = if i % 2 == 0 { "y" } else { "c" };
        let name = format!(
            "/usr/sabin/spica_musashi_{kind}_{plane}_tap_step{}.bin",
            1 + i / 2
        );
        require!(
            recorded["entries"][i]
                == json!([
                    name,
                    entry + 16,
                    48000 * (i % 2),
                    48000 - 8000 * (i % 2),
                    owner,
                    owner + 4
                ]),
            "unexpected cache entry {i}"
        );
    }
    Ok(())
}

struct Recording {
    handles: Vec<u32>,
    before_first: usize,
    before_last: usize,
}

fn acquisitions(hits: &[Hit], bytes: &[u8], r: &Value) -> Result<Recording> {
    let edges = r["edges"].as_array().ok_or("missing edges")?;
    let mut marks = vec![];
    for e in edges.iter().filter(|e| e[1] == "r" && e[2] == true) {
        let n = e[3].as_u64().ok_or("missing MOVIE boundary")? as usize;
        require!(n <= bytes.len(), "out-of-range MOVIE boundary");
        marks.push(bytes[..n].iter().filter(|&&b| b == b'\n').count());
    }
    require!(
        marks.len() == 2 && marks[0] < marks[1],
        "missing MOVIE interval"
    );
    let seq: Vec<_> = hits
        .iter()
        .filter(|h| matches!(h.id.as_str(), "acq" | "acqret" | "bound"))
        .collect();
    let mut handles = vec![];
    let mut first = None;
    for group in seq.chunks(3) {
        let [a, b, c] = group else {
            return Err("incomplete acquisition".into());
        };
        require!(
            a.id == "acq"
                && b.id == "acqret"
                && c.id == "bound"
                && a[SP] == b[SP]
                && b[SP] == c[SP]
                && a[1] == c[4]
                && b[0] == 0,
            "inconsistent acquisition on line {}",
            a.at
        );
        if a[0] == 0x39 {
            require!(
                a.at > marks[0] && b[1] == 0x641e3a7c && a[1] == 0x6433dc84,
                "wrong recording acquisition on line {}",
                a.at
            );
            first.get_or_insert(c.at);
            handles.push(c[1]);
        }
    }
    let first = first.ok_or("missing recording acquisition")?;
    require!(
        hits.iter()
            .any(|h| h.id == "movie" && h.at > first && h.at <= marks[1]),
        "no movie call after acquisition between button presses"
    );
    require!(
        r["samples"]
            .as_array()
            .unwrap()
            .iter()
            .any(|s| s["resources"][1][1] == 0x39
                && handles
                    .iter()
                    .any(|&id| id > 0 && s["resources"][1][0] == id)),
        "no DFE handle matched paused RAM"
    );
    Ok(Recording {
        handles,
        before_first: marks[0],
        before_last: marks[1],
    })
}

fn ensure_ready(dir: &Path) -> Result<Value> {
    let r: Value =
        serde_json::from_slice(&read(dir, "capture.json", 1 << 20)?).map_err(|e| e.to_string())?;
    let (table, _) = sites(r["profile"].as_str().ok_or("missing profile")?)?;
    require!(
        r["schema"] == "A6SPW003"
            && r["sites"] == sha(table.as_bytes())
            && r["manifest"] == "bd3f4e92010450e0c491a6f637e9750ebc886f97702186f53500dec6eaf9e148"
            && r["oril"] == "90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e"
            && r["sd"] == "8f3436af3c8e8b61270096f4efe4129a27ced2d44f07b3f98fab0e01bab6d0b2",
        "wrong schema, probes or boot input"
    );
    Ok(r)
}

fn inspect(dir: &Path) -> Result<Value> {
    let r = ensure_ready(dir)?;
    let mode = r["mode"].as_str().ok_or("missing mode")?;
    let profile = r["profile"].as_str().ok_or("missing profile")?;
    checkpoints(&r, mode)?;
    if profile == "plain" {
        require!(
            !dir.join("trace.jsonl").exists() && r.get("plugin").is_none(),
            "unexpected trace in control"
        );
        return Ok(
            json!({"mode":mode,"profile":profile,"zoom":r["zoom"],"observed":"menu and paused RAM"}),
        );
    }
    let bytes = read(dir, "trace.jsonl", 40 << 20)?;
    require!(r["trace_sha256"] == sha(&bytes), "trace digest mismatch");
    let trace = parse_trace(
        &bytes,
        profile,
        r["events"].as_u64().ok_or("missing event count")?,
    )?;
    let recording = acquisitions(&trace.hits, &bytes, &r)?;
    let acquisition_lines: Vec<_> = trace
        .hits
        .iter()
        .filter(|h| h.id == "acq" && h[0] == 0x39)
        .map(|h| h.at)
        .collect();
    let result = if matches!(profile, "tasks" | "origin" | "refresh") {
        let mut report = tasks::check(&trace, mode, profile == "origin")?;
        if profile == "refresh" {
            report["refresh"] = refresh::check(&trace, &recording)?;
        }
        report
    } else if profile == "files" {
        files::check(&trace, mode != "hd")?
    } else if profile == "late" {
        late::check(&trace.hits, &recording, mode != "hd", r["zoom"] == "sweep")?
    } else if profile == "stripe" {
        stripe::check(&trace.hits, &recording, mode != "hd")?
    } else {
        movie::check(
            &trace,
            &recording,
            profile,
            mode != "hd",
            r["zoom"].as_str().ok_or("missing Zoom control")?,
        )?
    };
    Ok(
        json!({"mode":mode,"profile":profile,"zoom":r["zoom"],"events":r["events"],"trace_sha256":r["trace_sha256"],
              "resource_39_handles":recording.handles,
              "resource_39_call_lines":acquisition_lines,
              "lines_before_movie_presses":[recording.before_first,recording.before_last],"observed":result}),
    )
}

fn main() {
    let mut args = env::args_os().skip(1).peekable();
    if args.peek().is_none() {
        eprintln!("Usage: spica-wbi RUN_DIR ... (see E3000003 for the capture command)");
        process::exit(2);
    }
    for dir in args {
        match inspect(Path::new(&dir)) {
            Ok(report) => println!("{report}"),
            Err(msg) => {
                eprintln!("{}: {msg}", Path::new(&dir).display());
                process::exit(1);
            }
        }
    }
}

#[cfg(test)]
fn hit(at: usize, id: &str, regs: &[(usize, u32)]) -> Hit {
    let mut h = Hit {
        at,
        id: id.to_owned(),
        ..Default::default()
    };
    for &(k, v) in regs {
        h.regs[k] = v;
    }
    h
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn exact_profile_and_event_accounting() {
        let mut regs = json!({"sp":"0x60000000","lr":"0x63919439","pc":"0x6392d790"});
        for n in 0..=12 {
            regs[format!("r{n}")] = json!("0x0");
        }
        let mut event =
            json!({"type":"probe_hit","id":"movie","va":"0x6392d794","cpu":2,"hit":1,"regs":regs});
        let line = event.to_string();
        let trace = parse_trace(line.as_bytes(), "flow", 1).unwrap();
        assert_eq!(trace.hits[0][LR], 0x63919439);
        assert!(parse_trace(line.as_bytes(), "flow", 85000).is_err());
        assert!(parse_trace(format!("{line}\n{line}").as_bytes(), "flow", 2).is_err());
        event["va"] = json!("0x6392d796");
        assert!(parse_trace(event.to_string().as_bytes(), "flow", 1).is_err());
        event["va"] = json!("0x6392d794");
        event["regs"]["r3"] = Value::Null;
        assert!(parse_trace(event.to_string().as_bytes(), "flow", 1).is_err());
    }

    #[test]
    fn resource_id_without_a_returned_handle_or_movie_is_insufficient() {
        let mut h = vec![
            hit(2, "acq", &[(0, 0x39), (1, 0x6433dc84)]),
            hit(3, "acqret", &[(1, 0x641e3a7c)]),
            hit(4, "bound", &[(1, 3), (4, 0x6433dc84)]),
            hit(5, "movie", &[]),
        ];
        let s =
            json!({"edges":[[1,"r",true,1],[2,"r",true,5]],"samples":[{"resources":[[],[3,57]]}]});
        let bytes = b"\n\n\n\n\n";
        let recording = acquisitions(&h, bytes, &s).unwrap();
        assert_eq!(recording.handles, [3]);
        assert_eq!((recording.before_first, recording.before_last), (1, 5));
        assert!(acquisitions(&h[..3], bytes, &s).is_err());
        h[1].regs[0] = 1;
        assert!(acquisitions(&h, bytes, &s).is_err());
        h[1].regs[0] = 0;
        h[2].regs[1] = 4;
        assert!(acquisitions(&h, bytes, &s).is_err());
    }
}
