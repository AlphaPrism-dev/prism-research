//! Reader of the window_trace tables of one run directory (format version 2). The record layouts
//! are copied from emulators/qemu-a6700/tools/window_trace.c (InsnRec, Insn64Rec, InsnMRec,
//! MmioRec, IrqRec) and from tools/native/a6700-trace; this crate does not depend on either.

use std::fs;
use std::path::Path;

use crate::ir::Isa;

const MAGIC: &[u8; 8] = b"A6700TR1";
const VERSION: u32 = 2;
const HEADER: usize = 32;
const INSN_REC: usize = 288;
const INSNM_REC: usize = 84;
const MMIO_REC: usize = 88;
const IRQ_REC: usize = 40;

/// One memory effect of an A32/T32 record (insn.bin only; A64 and M records carry none).
#[derive(Clone, Copy, Debug)]
pub struct Mem {
    pub addr: u64,
    pub value: u64,
    pub store: bool,
}

/// One executed instruction with the registers before it. `regs` index 31 is SP for A64; for
/// A32/T32/M, 13 is SP, 14 is LR and 15 is the PC (the instruction address).
#[derive(Clone, Debug)]
pub struct Rec {
    pub isa: Isa,
    pub ic: u64,
    pub pc: u64,
    pub opcode: u32,
    pub size: u8,
    /// False when a register read failed while recording (the state is unknown).
    pub ok: bool,
    pub regs: [u64; 32],
    /// NZCV in bits 31:28, ITSTATE and T bits as the CPU reports them (CPSR, PSTATE or xPSR).
    pub psr: u32,
    pub mems: Vec<Mem>,
}

/// One I/O address of mmio.bin (the device name comes from meta.json "devices").
#[derive(Clone, Debug)]
pub struct MmioRow {
    pub addr: u64,
    pub dev: String,
}

#[derive(Clone, Copy, Debug)]
pub struct IrqRow {
    /// 1 entry, 2 acknowledge, 3 end of interrupt, 4 enable, 5 disable (window_trace.c IRQ_*).
    pub kind: u32,
    pub intid: u32,
    pub ic: u64,
    /// Handler address of an entry record.
    pub to_pc: u64,
}

/// Raw table bytes of one run; used by the loader and by the in-crate fixtures.
#[derive(Default)]
pub struct Parts<'a> {
    pub insn: Option<&'a [u8]>,
    pub insn64: Option<&'a [u8]>,
    pub insnm: Option<&'a [u8]>,
    pub mmio: Option<&'a [u8]>,
    pub irq: Option<&'a [u8]>,
    pub meta: Option<&'a str>,
}

#[derive(Debug, Default)]
pub struct Trace {
    /// All instruction records, in execution order (stable by icount).
    pub recs: Vec<Rec>,
    pub mmio: Vec<MmioRow>,
    pub irqs: Vec<IrqRow>,
    /// Record counts of the three instruction streams: insn.bin, insn64.bin, insnm.bin.
    pub counts: [usize; 3],
}

fn u16_at(d: &[u8], o: usize) -> u16 {
    u16::from_le_bytes(d[o..o + 2].try_into().unwrap())
}
fn u32_at(d: &[u8], o: usize) -> u32 {
    u32::from_le_bytes(d[o..o + 4].try_into().unwrap())
}
fn u64_at(d: &[u8], o: usize) -> u64 {
    u64::from_le_bytes(d[o..o + 8].try_into().unwrap())
}

pub fn missing(path: &str) -> String {
    format!("missing input: {path} (a window_trace run directory needs it; see README.md, Inputs and setup)")
}

/// Checks the 32-byte table header and returns the records that are present.
fn records<'a>(data: &'a [u8], kind: &str, rec: usize, path: &str) -> Result<&'a [u8], String> {
    if data.len() < HEADER || &data[..8] != MAGIC {
        return Err(format!("{path}: not a window_trace table"));
    }
    let name_end = data[8..16].iter().position(|&b| b == 0).unwrap_or(8);
    let name = String::from_utf8_lossy(&data[8..8 + name_end]).into_owned();
    if name != kind {
        return Err(format!("{path}: table kind {name:?}, expected {kind:?}"));
    }
    let version = u32_at(data, 16);
    if version != VERSION {
        return Err(format!("{path}: format version {version} not supported (expected {VERSION})"));
    }
    let recsize = u32_at(data, 20) as usize;
    if recsize != rec {
        return Err(format!("{path}: record size {recsize} (expected {rec})"));
    }
    let count = u64_at(data, 24);
    let avail = (data.len() - HEADER) / rec;
    let n = if count == u64::MAX { avail } else { (count as usize).min(avail) };
    Ok(&data[HEADER..HEADER + n * rec])
}

fn insn_a32(body: &[u8]) -> Vec<Rec> {
    body.chunks_exact(INSN_REC)
        .map(|r| {
            let mut regs = [0u64; 32];
            for (i, reg) in regs.iter_mut().enumerate().take(16) {
                *reg = u32_at(r, 24 + 4 * i) as u64;
            }
            let psr = u32_at(r, 88);
            let nmem = (r[21] as usize).min(8);
            let mems = (0..nmem)
                .map(|k| {
                    let o = 96 + 24 * k;
                    let flags = u32_at(r, o + 16);
                    Mem { addr: u64_at(r, o), value: u64_at(r, o + 8), store: flags & 1 == 1 }
                })
                .collect();
            Rec {
                isa: if psr & (1 << 5) != 0 { Isa::T32 } else { Isa::A32 },
                ic: u64_at(r, 8),
                pc: u64_at(r, 0),
                opcode: u32_at(r, 16),
                size: r[20],
                // window_trace.c: flags = (ok ? 2 : 0) | T bit; bit 0 is the Thumb bit here.
                ok: u16_at(r, 22) & 2 == 2,
                regs,
                psr,
                mems,
            }
        })
        .collect()
}

fn insn_a64(body: &[u8]) -> Vec<Rec> {
    body.chunks_exact(INSN_REC)
        .map(|r| {
            let mut regs = [0u64; 32];
            for (i, reg) in regs.iter_mut().enumerate().take(31) {
                *reg = u64_at(r, 16 + 8 * i);
            }
            regs[31] = u64_at(r, 264);
            Rec {
                isa: Isa::A64,
                ic: u64_at(r, 0),
                pc: u64_at(r, 8),
                opcode: u32_at(r, 276),
                size: r[280],
                ok: u16_at(r, 282) & 1 == 1,
                regs,
                psr: u32_at(r, 272),
                mems: Vec::new(),
            }
        })
        .collect()
}

fn insn_m(body: &[u8]) -> Vec<Rec> {
    body.chunks_exact(INSNM_REC)
        .map(|r| {
            let mut regs = [0u64; 32];
            for (i, reg) in regs.iter_mut().enumerate().take(13) {
                *reg = u32_at(r, 8 + 4 * i) as u64;
            }
            regs[13] = u32_at(r, 60) as u64;
            regs[14] = u32_at(r, 64) as u64;
            regs[15] = u32_at(r, 68) as u64;
            Rec {
                isa: Isa::M,
                ic: u64_at(r, 0),
                pc: u32_at(r, 68) as u64,
                opcode: u32_at(r, 76),
                size: r[80],
                ok: u16_at(r, 82) & 1 == 1,
                regs,
                psr: u32_at(r, 72),
                mems: Vec::new(),
            }
        })
        .collect()
}

/// Device names of meta.json ("devices": ["...", ...]); the mmio `dev` field indexes this list.
pub fn parse_devices(meta: &str) -> Vec<String> {
    let Some(p) = meta.find("\"devices\"") else { return Vec::new() };
    let rest = &meta[p..];
    let Some(open) = rest.find('[') else { return Vec::new() };
    let mut out = Vec::new();
    let mut cur: Option<String> = None;
    let mut esc = false;
    for c in rest[open + 1..].chars() {
        if let Some(s) = cur.as_mut() {
            if esc {
                s.push(c);
                esc = false;
            } else if c == '\\' {
                esc = true;
            } else if c == '"' {
                out.extend(cur.take());
            } else {
                s.push(c);
            }
        } else if c == '"' {
            cur = Some(String::new());
        } else if c == ']' {
            break;
        }
    }
    out
}

impl Trace {
    /// Builds the trace from table bytes (checked headers, records merged by icount).
    pub fn from_parts(p: &Parts) -> Result<Trace, String> {
        let mut streams: Vec<Rec> = Vec::new();
        let mut counts = [0usize; 3];
        if let Some(d) = p.insn {
            let body = records(d, "insn", INSN_REC, "insn.bin")?;
            let v = insn_a32(body);
            counts[0] = v.len();
            streams.extend(v);
        }
        if let Some(d) = p.insn64 {
            let body = records(d, "insn64", INSN_REC, "insn64.bin")?;
            let v = insn_a64(body);
            counts[1] = v.len();
            streams.extend(v);
        }
        if let Some(d) = p.insnm {
            let body = records(d, "insnm", INSNM_REC, "insnm.bin")?;
            let v = insn_m(body);
            counts[2] = v.len();
            streams.extend(v);
        }
        // Concatenated in stream order, then stable by icount: each stream keeps its file order.
        streams.sort_by_key(|r| r.ic);
        let devices = p.meta.map(parse_devices).unwrap_or_default();
        let mut mmio = Vec::new();
        if let Some(d) = p.mmio {
            for r in records(d, "mmio", MMIO_REC, "mmio.bin")?.chunks_exact(MMIO_REC) {
                let dev = devices.get(u32_at(r, 80) as usize).cloned().unwrap_or_else(|| "?".to_string());
                mmio.push(MmioRow { addr: u64_at(r, 0), dev });
            }
        }
        let mut irqs = Vec::new();
        if let Some(d) = p.irq {
            for r in records(d, "irq", IRQ_REC, "irq.bin")?.chunks_exact(IRQ_REC) {
                irqs.push(IrqRow { kind: u32_at(r, 0), intid: u32_at(r, 4), ic: u64_at(r, 8), to_pc: u64_at(r, 24) });
            }
        }
        Ok(Trace { recs: streams, mmio, irqs, counts })
    }

    /// Loads a run directory. The required inputs are meta.json, mmio.bin, irq.bin and at least one
    /// instruction stream; the first missing one is reported.
    pub fn load(dir: &Path) -> Result<Trace, String> {
        let read = |name: &str| -> Result<Option<Vec<u8>>, String> {
            let path = dir.join(name);
            match fs::read(&path) {
                Ok(d) => Ok(Some(d)),
                Err(e) if e.kind() == std::io::ErrorKind::NotFound => Ok(None),
                Err(e) => Err(format!("{}: {e}", path.display())),
            }
        };
        let show = |name: &str| dir.join(name).display().to_string();
        let meta = read("meta.json")?.ok_or_else(|| missing(&show("meta.json")))?;
        let mmio = read("mmio.bin")?.ok_or_else(|| missing(&show("mmio.bin")))?;
        let irq = read("irq.bin")?.ok_or_else(|| missing(&show("irq.bin")))?;
        let insn = read("insn.bin")?;
        let insn64 = read("insn64.bin")?;
        let insnm = read("insnm.bin")?;
        if insn.is_none() && insn64.is_none() && insnm.is_none() {
            let list = format!("{0}/insn.bin, {0}/insn64.bin or {0}/insnm.bin", dir.display());
            return Err(missing(&list));
        }
        let meta = String::from_utf8_lossy(&meta).into_owned();
        Trace::from_parts(&Parts {
            insn: insn.as_deref(),
            insn64: insn64.as_deref(),
            insnm: insnm.as_deref(),
            mmio: Some(&mmio),
            irq: Some(&irq),
            meta: Some(&meta),
        })
    }

    /// The mmio row of an address: exact, or any row on the same 4 KiB page (a device range).
    pub fn mmio_at(&self, addr: u64) -> Option<&MmioRow> {
        self.mmio.iter().find(|m| m.addr == addr).or_else(|| self.mmio.iter().find(|m| m.addr >> 12 == addr >> 12))
    }
}

/// Device names that carry a counter or timer.
pub fn is_timer_name(dev: &str) -> bool {
    let d = dev.to_ascii_lowercase();
    ["timer", "counter", "cntr", "tmr"].iter().any(|k| d.contains(k))
}
