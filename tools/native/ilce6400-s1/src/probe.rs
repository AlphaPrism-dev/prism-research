//! The translated instruction VA is authoritative. The register PC can lag in a TB.
use super::{sha, Check, Sample, COMPARE, PROFILE, RECORDS, RESPONSE};
use serde::Deserialize;
use std::collections::BTreeMap;

const REGISTERS: [&str; 17] = [
    "r0", "r1", "r2", "r3", "r4", "r5", "r6", "r7", "r8", "r9", "r10", "r11", "r12", "sp", "lr",
    "pc", "cpsr",
];

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Raw<'a> {
    #[serde(rename = "type")]
    kind: &'a str,
    id: &'a str,
    va: &'a str,
    cpu: u8,
    hit: u32,
    regs: BTreeMap<&'a str, &'a str>,
    #[serde(default, borrow)]
    deref: Vec<Memory<'a>>,
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Memory<'a> {
    addr: &'a str,
    hex: &'a str,
}

#[derive(Debug)]
pub struct Event {
    pub id: &'static str,
    pub cpu: u8,
    pub r: [u32; 17],
    pub mem: Vec<Vec<u8>>,
}

impl Event {
    pub fn expect(&self, pairs: &[(usize, u32)]) -> Check<()> {
        for &(i, v) in pairs {
            require!(
                self.r[i] == v,
                "{} {}={:#x}, expected {v:#x}",
                self.id,
                REGISTERS[i],
                self.r[i]
            );
        }
        Ok(())
    }
}

struct Site {
    va: &'static str,
    hits: u32,
    reads: Vec<(usize, u32, usize)>,
}
fn profile(hash: &str) -> Check<BTreeMap<&'static str, Site>> {
    let spec = include_str!("../probes.tsv").replace("\r\n", "\n");
    require!(sha(spec.as_bytes()) == PROFILE, "source profile hash");
    let mut sites = BTreeMap::new();
    let lines: Vec<_> = include_str!("../probes.tsv").lines().collect();
    let profile = if hash != PROFILE {
        let mut p = lines[..2].to_vec();
        let replacement = match hash {
            COMPARE => include_str!("../compare.tsv"),
            RESPONSE => include_str!("../response.tsv"),
            RECORDS => include_str!("../records.tsv"),
            _ => return Err("unknown probe profile".into()),
        };
        p.extend(replacement.lines());
        p.extend(&lines[19..]);
        require!(
            sha((p.join("\n") + "\n").as_bytes()) == hash,
            "supplemental profile hash"
        );
        p
    } else {
        lines
    };
    for line in profile {
        let mut cols = line.split_ascii_whitespace();
        let name = cols.next().unwrap();
        let va = cols.next().unwrap();
        let mut reads = Vec::new();
        for s in cols {
            let (reg, rest) = s.split_once('+').unwrap();
            let (off, len) = rest.split_once(':').unwrap();
            let idx = REGISTERS.iter().position(|&s| s == reg).unwrap();
            reads.push((
                idx,
                u32::from_str_radix(off.trim_start_matches("0x"), 16).unwrap(),
                len.parse().unwrap(),
            ));
        }
        require!(
            sites.insert(name, Site { va, hits: 0, reads }).is_none(),
            "duplicate site {name}"
        );
    }
    Ok(sites)
}
fn hex(s: &str) -> Check<u32> {
    require!(
        s.len() == 10 && s.starts_with("0x"),
        "expected a 32-bit hex register"
    );
    u32::from_str_radix(&s[2..], 16).map_err(|_| "bad register".into())
}

fn decode(line: &[u8], sites: &mut BTreeMap<&'static str, Site>) -> Check<Event> {
    let raw: Raw = serde_json::from_slice(line).map_err(|e| e.to_string())?;
    let id = *sites
        .get_key_value(raw.id)
        .ok_or_else(|| format!("unknown probe {}", raw.id))?
        .0;
    let site = sites.get_mut(id).unwrap();
    site.hits += 1;
    require!(
        raw.kind == "probe_hit" && raw.cpu < 4 && raw.hit == site.hits && raw.va == site.va,
        "{id} type, CPU, hit counter or instruction VA"
    );
    require!(
        raw.regs.len() == 17 && raw.deref.len() == site.reads.len(),
        "{id} missing register or read"
    );
    let mut r = [0; 17];
    for (i, key) in REGISTERS.iter().enumerate() {
        r[i] = hex(raw
            .regs
            .get(key)
            .ok_or_else(|| format!("{id} missing {key}"))?)?;
    }
    require!(r[16] & 0x20 != 0, "{id} not in Thumb state");
    let mut mem = Vec::new();
    for (read, &(reg, off, n)) in raw.deref.iter().zip(&site.reads) {
        require!(
            r[reg].checked_add(off) == Some(hex(read.addr)?)
                && read.hex.len() == 2 * n
                && read.hex.bytes().all(|b| b.is_ascii_hexdigit()),
            "{id} bad dereference"
        );
        mem.push(
            (0..n)
                .map(|i| u8::from_str_radix(&read.hex[2 * i..2 * i + 2], 16).unwrap())
                .collect(),
        );
    }
    Ok(Event {
        id,
        cpu: raw.cpu,
        r,
        mem,
    })
}

pub struct Trace {
    pub events: Vec<Event>,
    pub profile: String,
    pub cuts: Vec<usize>,
    pub differences: usize,
}
impl Trace {
    pub fn parse(bytes: &[u8], samples: &[Sample], hash: &str) -> Check<Self> {
        require!(
            bytes.last() == Some(&b'\n') && samples.last().is_some_and(|s| s.offset == bytes.len()),
            "truncated trace or unobserved bytes after the last cut"
        );
        let mut sites = profile(hash)?;
        let mut events = Vec::new();
        let mut cuts = Vec::new();
        let mut differences = 0;
        let mut offset = 0;
        for line in bytes.split_inclusive(|&b| b == b'\n') {
            require!(
                line.len() <= 8192 && events.len() < 189999,
                "oversize event or trace reached observer cap"
            );
            let e =
                decode(line, &mut sites).map_err(|x| format!("event {}: {x}", events.len() + 1))?;
            differences += usize::from(e.r[15] != hex(sites[e.id].va)?);
            events.push(e);
            offset += line.len();
            if samples.get(cuts.len()).is_some_and(|s| s.offset == offset) {
                cuts.push(events.len());
            }
        }
        require!(
            cuts.len() == samples.len(),
            "trace cuts must be increasing complete-line boundaries"
        );
        Ok(Self {
            events,
            cuts,
            differences,
            profile: hash.to_owned(),
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::{json, Value};

    fn hit() -> Value {
        let mut regs: BTreeMap<_, _> = REGISTERS.iter().map(|&name| (name, "0x00000000")).collect();
        regs.insert("r4", "0x6431d55c");
        regs.insert("cpsr", "0x00000033");
        json!({"type":"probe_hit","id":"pin","cpu":2,"va":"0x638a4a32","hit":1,
            "regs":regs,"deref":[{"addr":"0x6431d55c","hex":"00000000010000007a00000000000000"}]})
    }

    fn sample(offset: usize) -> Sample {
        Sample {
            token: "".into(),
            keys: vec![],
            offset,
            ppm: "".into(),
            ram: "".into(),
        }
    }

    #[test]
    fn all_profiles_pin_every_address_and_read() {
        for (secondary, reads) in [
            (PROFILE, 45usize),
            (RESPONSE, 52),
            (RECORDS, 58),
            (COMPARE, 51),
        ] {
            let sites = profile(secondary).unwrap();
            assert_eq!(sites.len(), 64);
            assert_eq!(sites.values().map(|s| s.reads.len()).sum::<usize>(), reads);
            assert!(sites
                .values()
                .all(|s| s.reads.iter().all(|(_, _, n)| (1..=256).contains(n))));
            assert_eq!(sites["irq"].va, "0x638a4a20");
            assert_eq!(sites.contains_key("pin"), secondary == PROFILE);
            assert_eq!(sites.contains_key("hsRead"), secondary == RESPONSE);
        }
    }

    #[test]
    fn block_pc_does_not_replace_instruction_identity() {
        let line = format!("{}\n", hit());
        let t = Trace::parse(line.as_bytes(), &[sample(line.len())], PROFILE).unwrap();
        assert_eq!(t.differences, 1);
        assert!(Trace::parse(line.as_bytes(), &[sample(line.len())], RESPONSE).is_err());
    }

    #[test]
    fn exact_record_shape_and_thumb_state() {
        let mut manifest = profile(PROFILE).unwrap();
        let data = hit().to_string();
        decode(data.as_bytes(), &mut manifest).unwrap();
        assert!(decode(data.as_bytes(), &mut manifest).is_err());
        for (path, value) in [
            ("/va", json!("0x638a4a34")),
            ("/cpu", json!(4)),
            ("/hit", json!(2)),
            ("/regs/cpsr", json!("0x00000013")),
            ("/deref/0/addr", json!("0x6431d560")),
            ("/deref/0/hex", json!("00")),
            ("/deref", json!([])),
            ("/id", json!("other_site")),
        ] {
            let mut item = hit();
            *item.pointer_mut(path).unwrap() = value;
            assert!(
                decode(item.to_string().as_bytes(), &mut profile(PROFILE).unwrap()).is_err(),
                "{path}"
            );
        }
    }

    #[test]
    fn cut_inside_record_and_incomplete_tail_fail() {
        let a = hit();
        let mut b = hit();
        b["hit"] = json!(2);
        let x = format!("{a}\n");
        let all = format!("{x}{b}\n");
        let n = all.len();
        assert!(Trace::parse(all.as_bytes(), &[sample(x.len()), sample(n)], PROFILE).is_ok());
        for cuts in [
            vec![sample(x.len() - 1), sample(n)],
            vec![sample(x.len())],
            vec![sample(n), sample(n)],
        ] {
            assert!(Trace::parse(all.as_bytes(), &cuts, PROFILE).is_err());
        }
        assert!(Trace::parse(&all.as_bytes()[..n - 1], &[sample(n - 1)], PROFILE).is_err());
    }
}
