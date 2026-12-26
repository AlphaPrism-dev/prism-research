//! Decode v7 probe events without trusting a guest-supplied pointer or an ID alone.
use crate::{require, Result, MAGIC};
use serde::Deserialize;
use sha2::{Digest, Sha256};
use std::collections::BTreeMap;
use std::io::{BufRead, Read as _};

pub const PROFILE: &str = include_str!("../probes.tsv");
pub const LIMIT: u32 = 220_000;

struct Read {
    reg: usize,
    offset: u32,
    len: usize,
}

struct Probe {
    name: &'static str,
    pc: u32,
    reads: Vec<Read>,
    hits: u32,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Ram {
    addr: String,
    hex: String,
}

// A typed struct makes duplicate registers an error even when every key exists.
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Registers<'a> {
    r0: &'a str,
    r1: &'a str,
    r2: &'a str,
    r3: &'a str,
    r4: &'a str,
    r5: &'a str,
    r6: &'a str,
    r7: &'a str,
    r8: &'a str,
    r9: &'a str,
    r10: &'a str,
    r11: &'a str,
    r12: &'a str,
    sp: &'a str,
    lr: &'a str,
    pc: &'a str,
    cpsr: &'a str,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Wire<'a> {
    #[serde(rename = "type")]
    kind: &'a str,
    id: &'a str,
    cpu: u32,
    va: &'a str,
    hit: u32,
    #[serde(borrow)]
    regs: Registers<'a>,
    #[serde(default)]
    deref: Vec<Ram>,
}

pub struct Event {
    pub id: &'static str,
    pub cpu: u32,
    pub r: [u32; 17],
    pub ram: Vec<Vec<u8>>,
}

impl Event {
    // All ranges come from the compiled, pinned probes.tsv. The decoder
    // verifies every requested byte count before an event reaches a frame.
    pub fn word(&self, block: usize, offset: usize) -> u32 {
        u32::from_le_bytes(self.ram[block][offset..offset + 4].try_into().unwrap())
    }

    pub fn half(&self, block: usize, offset: usize) -> u32 {
        self.word(block, offset) & 0xffff
    }
}

fn hex(s: &str) -> Result<u32> {
    let digits = s.strip_prefix("0x").ok_or("missing hex prefix")?;
    require(
        digits.len() == 8 && digits.bytes().all(|b| b.is_ascii_hexdigit()),
        "expected ARM word",
    )?;
    Ok(u32::from_str_radix(digits, 16)?)
}

pub struct Decoder {
    probes: BTreeMap<&'static str, Probe>,
    pub events: u32,
    pub different_pc: u32,
}

impl Decoder {
    pub fn new() -> Result<Self> {
        Self::for_profile(PROFILE, MAGIC)
    }

    pub fn for_profile(profile: &'static str, magic: &str) -> Result<Self> {
        let mut lines = profile.lines();
        require(lines.next() == Some(magic), "unknown probe schema")?;
        let mut probes = BTreeMap::new();
        for row in lines {
            let mut fields = row.split('\t');
            let name = fields.next().ok_or("missing probe ID")?;
            let pc = hex(fields.next().ok_or("missing probe site")?)?;
            let mut reads = Vec::new();
            for s in fields {
                let (expr, width) = s.split_once(':').ok_or("missing width")?;
                let (register, value) = expr.split_once('+').ok_or("missing offset")?;
                let reg: usize = register
                    .strip_prefix('r')
                    .ok_or("invalid register")?
                    .parse()?;
                let offset = if value == "0" {
                    0
                } else {
                    u32::from_str_radix(value.strip_prefix("0x").ok_or("bad offset")?, 16)?
                };
                let len = width.parse()?;
                require(
                    reg < 13 && (1..=256).contains(&len),
                    "probe outside profile",
                )?;
                reads.push(Read { reg, offset, len });
            }
            let probe = Probe {
                name,
                pc,
                reads,
                hits: 0,
            };
            require(probes.insert(name, probe).is_none(), "duplicate probe")?;
        }
        Ok(Self {
            probes,
            events: 0,
            different_pc: 0,
        })
    }

    pub fn decode(&mut self, line: &[u8]) -> Result<Event> {
        let raw: Wire = serde_json::from_slice(line)?;
        let p = self.probes.get_mut(raw.id).ok_or("unknown probe")?;
        require(
            raw.kind == "probe_hit" && raw.cpu < 4 && hex(raw.va)? == p.pc,
            "invalid probe site",
        )?;
        require(raw.hit == p.hits + 1, "discontinuous per-site hit number")?;
        let mut r = [0; 17];
        let g = raw.regs;
        for (reg, value) in r.iter_mut().zip([
            g.r0, g.r1, g.r2, g.r3, g.r4, g.r5, g.r6, g.r7, g.r8, g.r9, g.r10, g.r11, g.r12, g.sp,
            g.lr, g.pc, g.cpsr,
        ]) {
            *reg = hex(value)?;
        }
        // The plugin binds 'va' to the translated instruction. The PC
        // sampled as a register is often an earlier address in the block.
        self.different_pc += u32::from(r[15] != p.pc);
        require(
            raw.deref.len() == p.reads.len(),
            "missing or extra RAM samples",
        )?;
        let mut ram = Vec::new();
        for (sample, read) in raw.deref.iter().zip(&p.reads) {
            require(
                r[read.reg].checked_add(read.offset) == Some(hex(&sample.addr)?),
                "wrong RAM address",
            )?;
            require(
                sample.hex.len() == read.len * 2
                    && sample.hex.bytes().all(|b| b.is_ascii_hexdigit()),
                "wrong RAM encoding or length",
            )?;
            let bytes = (0..read.len)
                .map(|i| u8::from_str_radix(&sample.hex[2 * i..2 * i + 2], 16))
                .collect::<std::result::Result<Vec<_>, _>>()?;
            ram.push(bytes);
        }
        self.events += 1;
        p.hits += 1;
        require(self.events < LIMIT, "TCG event cap reached")?;
        Ok(Event {
            id: p.name,
            cpu: raw.cpu,
            r,
            ram,
        })
    }
}

/// Each observer has its own counters, record boundaries, digest and event cap.
pub struct Log<R> {
    input: R,
    line: Vec<u8>,
    hash: Sha256,
    pub decoder: Decoder,
    pub bytes: usize,
}

impl<R: BufRead> Log<R> {
    pub fn new(input: R, decoder: Decoder) -> Self {
        Self {
            input,
            line: Vec::new(),
            hash: Sha256::new(),
            decoder,
            bytes: 0,
        }
    }

    pub fn next(&mut self) -> Result<Option<Event>> {
        self.line.clear();
        let size = self
            .input
            .by_ref()
            .take(4097)
            .read_until(b'\n', &mut self.line)?;
        if size == 0 {
            return Ok(None);
        }
        require(
            size <= 4096 && self.line.ends_with(b"\n"),
            "truncated or oversized line",
        )?;
        self.hash.update(&self.line);
        self.bytes += size;
        self.decoder
            .decode(&self.line)
            .map(Some)
            .map_err(|e| format!("event {}: {e}", self.decoder.events + 1).into())
    }

    pub fn finish(mut self, expected: &str) -> Result<Decoder> {
        require(self.next()?.is_none(), "extra trace events")?;
        require(
            format!("{:x}", self.hash.finalize()) == expected,
            "trace SHA-256 mismatch",
        )?;
        Ok(self.decoder)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::{json, Value};

    fn hit() -> Value {
        let mut regs =
            json!({"sp":"0x00001000","lr":"0x00002000","pc":"0x63860b98","cpsr":"0x00000033"});
        for i in 0..=12 {
            regs[format!("r{i}")] = json!("0x00000000");
        }
        regs["r0"] = json!("0x62e70600");
        json!({"type":"probe_hit","id":"shared","cpu":2,"va":"0x63860bc0","hit":1,
               "regs":regs,"deref":[{"addr":"0x62e70610","hex":"00"}]})
    }

    #[test]
    fn register_pc_is_distinct_from_the_probe_site() {
        let mut d = Decoder::new().unwrap();
        let data = hit().to_string();
        let seen = d.decode(data.as_bytes()).unwrap();
        assert_eq!(seen.cpu, 2);
        assert_eq!(seen.r[15], 0x63860b98);
        assert_eq!(d.different_pc, 1);
        assert_eq!(seen.ram[0], [0]);
        assert!(d.decode(data.as_bytes()).is_err());
    }

    #[test]
    fn refuses_wrong_metadata_and_missing_bytes() {
        for (field, wrong) in [
            ("/va", json!("0x63860b98")),
            ("/hit", json!(2)),
            ("/cpu", json!(4)),
            ("/id", json!("unknown")),
            ("/regs/r0", json!("0x62e70601")),
            ("/regs/r0", json!("0xffffffff")),
            ("/deref/0/addr", json!("0x62e70611")),
            ("/deref/0/hex", json!("0z")),
            ("/deref/0/hex", json!("0000")),
            ("/deref", json!([])),
        ] {
            let mut item = hit();
            *item.pointer_mut(field).unwrap() = wrong;
            assert!(
                Decoder::new()
                    .unwrap()
                    .decode(item.to_string().as_bytes())
                    .is_err(),
                "{field}"
            );
        }
    }

    #[test]
    fn rejects_duplicate_registers_and_capped_files() {
        let data = hit().to_string();
        let bad = data.replace("\"r0\":", "\"r0\":\"0x62e70600\",\"r0\":");
        assert!(Decoder::new().unwrap().decode(bad.as_bytes()).is_err());
        let mut d = Decoder::new().unwrap();
        d.events = LIMIT - 1;
        assert!(d.decode(data.as_bytes()).is_err());
    }
}
