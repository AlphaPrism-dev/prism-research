//! Synthetic window_trace tables for the tests. The instruction words are hand-written encodings
//! of generic sequences (no firmware bytes, no copied firmware sequences); only the MMIO and RAM
//! addresses are real-looking values. The tables are built as bytes and read back through the
//! reader, so the header and record checks are exercised too.

use crate::trace::{Parts, Trace};

/// One executed instruction: the registers and PSR before it.
#[derive(Clone)]
pub struct Step {
    pub ic: u64,
    pub pc: u64,
    pub opcode: u32,
    pub size: u8,
    pub regs: Vec<(usize, u64)>,
    pub psr: u32,
    /// insn.bin memory effects: (address, value, store).
    pub mems: Vec<(u64, u64, bool)>,
    /// Every register read succeeded (window_trace.c "ok").
    pub ok: bool,
}

pub fn step(ic: u64, pc: u64, opcode: u32, size: u8, regs: &[(usize, u64)], psr: u32) -> Step {
    Step { ic, pc, opcode, size, regs: regs.to_vec(), psr, mems: Vec::new(), ok: true }
}

fn header(kind: &str, recsize: u32, count: u64) -> Vec<u8> {
    let mut h = vec![0u8; 32];
    h[..8].copy_from_slice(b"A6700TR1");
    h[8..8 + kind.len()].copy_from_slice(kind.as_bytes());
    h[16..20].copy_from_slice(&2u32.to_le_bytes());
    h[20..24].copy_from_slice(&recsize.to_le_bytes());
    h[24..32].copy_from_slice(&count.to_le_bytes());
    h
}

fn table(kind: &str, recsize: usize, recs: Vec<Vec<u8>>) -> Vec<u8> {
    let mut out = header(kind, recsize as u32, recs.len() as u64);
    for r in recs {
        assert_eq!(r.len(), recsize);
        out.extend(r);
    }
    out
}

fn put(buf: &mut [u8], off: usize, v: u64, bytes: usize) {
    buf[off..off + bytes].copy_from_slice(&v.to_le_bytes()[..bytes]);
}

/// insn64.bin: AArch64 records (288 bytes). Register 31 is SP.
pub fn insn64_table(steps: &[Step]) -> Vec<u8> {
    let recs = steps
        .iter()
        .map(|s| {
            let mut r = vec![0u8; 288];
            put(&mut r, 0, s.ic, 8);
            put(&mut r, 8, s.pc, 8);
            for &(i, v) in &s.regs {
                let off = if i == 31 { 264 } else { 16 + 8 * i };
                put(&mut r, off, v, 8);
            }
            put(&mut r, 272, s.psr as u64, 4);
            put(&mut r, 276, s.opcode as u64, 4);
            r[280] = s.size;
            r[281] = ((s.psr >> 2) & 3) as u8;
            put(&mut r, 282, s.ok as u64, 2); // insn64.bin: bit 0 = ok
            r
        })
        .collect();
    table("insn64", 288, recs)
}

/// insn.bin: AArch32/T32 records (288 bytes). `psr` is the CPSR (T bit 5 selects T32).
pub fn insn_table(steps: &[Step]) -> Vec<u8> {
    let recs = steps
        .iter()
        .map(|s| {
            let mut r = vec![0u8; 288];
            put(&mut r, 0, s.pc, 8);
            put(&mut r, 8, s.ic, 8);
            put(&mut r, 16, s.opcode as u64, 4);
            r[20] = s.size;
            r[21] = s.mems.len() as u8;
            // window_trace.c: flags = (ok ? 2 : 0) | T bit (CPSR bit 5).
            put(&mut r, 22, ((s.ok as u64) << 1) | ((s.psr as u64 >> 5) & 1), 2);
            for &(i, v) in &s.regs {
                put(&mut r, 24 + 4 * i, v, 4);
            }
            put(&mut r, 88, s.psr as u64, 4);
            for (k, &(addr, value, store)) in s.mems.iter().enumerate() {
                put(&mut r, 96 + 24 * k, addr, 8);
                put(&mut r, 104 + 24 * k, value, 8);
                put(&mut r, 112 + 24 * k, store as u64, 4);
            }
            r
        })
        .collect();
    table("insn", 288, recs)
}

/// insnm.bin: M-profile records (84 bytes). Register 13 SP, 14 LR, 15 is the PC.
pub fn insnm_table(steps: &[Step]) -> Vec<u8> {
    let recs = steps
        .iter()
        .map(|s| {
            let mut r = vec![0u8; 84];
            put(&mut r, 0, s.ic, 8);
            for &(i, v) in &s.regs {
                let off = match i {
                    0..=12 => 8 + 4 * i,
                    13 => 60,
                    14 => 64,
                    _ => continue,
                };
                put(&mut r, off, v, 4);
            }
            put(&mut r, 68, s.pc, 4);
            put(&mut r, 72, s.psr as u64, 4);
            put(&mut r, 76, s.opcode as u64, 4);
            r[80] = s.size;
            put(&mut r, 82, s.ok as u64, 2); // insnm.bin: bit 0 = ok
            r
        })
        .collect();
    table("insnm", 84, recs)
}

/// mmio.bin rows: (address, device index into the meta devices list).
pub fn mmio_table(rows: &[(u64, u32)]) -> Vec<u8> {
    let recs = rows
        .iter()
        .map(|&(addr, dev)| {
            let mut r = vec![0u8; 88];
            put(&mut r, 0, addr, 8);
            put(&mut r, 80, dev as u64, 4);
            r
        })
        .collect();
    table("mmio", 88, recs)
}

/// irq.bin rows: (kind, intid, icount, handler address).
pub fn irq_table(rows: &[(u32, u32, u64, u64)]) -> Vec<u8> {
    let recs = rows
        .iter()
        .map(|&(kind, intid, ic, to_pc)| {
            let mut r = vec![0u8; 40];
            put(&mut r, 0, kind as u64, 4);
            put(&mut r, 4, intid as u64, 4);
            put(&mut r, 8, ic, 8);
            put(&mut r, 24, to_pc, 8);
            r
        })
        .collect();
    table("irq", 40, recs)
}

/// Device names of the synthetic run: index 0 "gpio", index 1 "timer".
pub const META: &str = r#"{"format": "a6700-trace", "devices": ["gpio", "timer"]}"#;

/// Trace from the given tables (insn64, insn, insnm, mmio rows, irq rows).
pub fn trace(insn64: Option<&Vec<Step>>, insn: Option<&Vec<Step>>, insnm: Option<&Vec<Step>>, mmio: &[(u64, u32)], irq: &[(u32, u32, u64, u64)]) -> Trace {
    let (a, b, c) = (
        insn64.map(|s| insn64_table(s)),
        insn.map(|s| insn_table(s)),
        insnm.map(|s| insnm_table(s)),
    );
    let (m, i) = (mmio_table(mmio), irq_table(irq));
    Trace::from_parts(&Parts {
        insn64: a.as_deref(),
        insn: b.as_deref(),
        insnm: c.as_deref(),
        mmio: Some(&m),
        irq: Some(&i),
        meta: Some(META),
    })
    .expect("synthetic tables parse")
}
