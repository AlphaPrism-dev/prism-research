//! Loop detection at the end of the merged trace, and the exit branches of the repeating PC cycle.

use crate::ir::{Ins, Isa, Op};
use crate::trace::Rec;

/// Longest loop body (in instructions) looked for at the end of the trace.
pub const MAX_PERIOD: usize = 512;
/// Records considered at the end of the trace.
const TAIL: usize = 16384;

pub struct Cycle {
    /// Record index of the first instruction of the last iteration.
    pub start: usize,
    /// Instructions per iteration.
    pub period: usize,
    /// Iterations at the end of the trace that repeat the same PC sequence.
    pub iters: usize,
    /// PCs of one iteration, in order.
    pub pcs: Vec<u64>,
}

/// ITSTATE as the CPU reports it: IT[7:2] in psr bits 15:10, IT[1:0] in bits 26:25.
pub fn it_state(psr: u32) -> u32 {
    ((psr >> 10) & 0x3F) << 2 | ((psr >> 25) & 3)
}

/// True inside an IT block (T32 and M-profile records only).
pub fn in_it(rec: &Rec) -> bool {
    matches!(rec.isa, Isa::T32 | Isa::M) && it_state(rec.psr) & 0xF != 0
}

/// Execution condition of an instruction: its encoded condition, else the IT-block condition.
pub fn cond_of(rec: &Rec, ins: &Ins) -> Option<u8> {
    if let Some(c) = ins.cond {
        return Some(c);
    }
    if in_it(rec) { Some(((it_state(rec.psr) >> 4) & 0xF) as u8) } else { None }
}

/// The repeating PC sequence at the end of the trace: the smallest period that repeats at least
/// twice. With `stall`, the trace is cut after its last record at that PC and the cycle must
/// contain it.
pub fn detect(recs: &[Rec], stall: Option<u64>) -> Option<Cycle> {
    let end = match stall {
        Some(s) => recs.iter().rposition(|r| r.pc == s)? + 1,
        None => recs.len(),
    };
    let lo = end.saturating_sub(TAIL);
    let pcs: Vec<u64> = recs[lo..end].iter().map(|r| r.pc).collect();
    let n = pcs.len();
    for p in 1..=MAX_PERIOD.min(n / 2) {
        if pcs[n - p..] != pcs[n - 2 * p..n - p] {
            continue;
        }
        let mut k = 2;
        while n >= (k + 1) * p && pcs[n - (k + 1) * p..n - k * p] == pcs[n - p..] {
            k += 1;
        }
        let body = pcs[n - p..].to_vec();
        if stall.is_some_and(|s| !body.contains(&s)) {
            continue;
        }
        return Some(Cycle { start: lo + n - p, period: p, iters: k, pcs: body });
    }
    None
}

/// A conditional branch of the cycle with one side inside the cycle and the other outside.
pub struct ExitBranch {
    /// Record index of the branch (last iteration).
    pub rec: usize,
    /// True when the loop is left on the taken side, false when it is left on the fall-through.
    pub exit_when_taken: bool,
}

pub fn exit_branches(cyc: &Cycle, recs: &[Rec], dec: &[Ins]) -> Vec<ExitBranch> {
    let mut out = Vec::new();
    for j in 0..cyc.period {
        let ti = cyc.start + j;
        let (rec, ins) = (&recs[ti], &dec[ti]);
        let (target, conditional) = match ins.op {
            Op::Cbr { target, .. } | Op::Tbr { target, .. } => (target, true),
            Op::Br { target, link: false } => (target, crate::cycle::cond_of(rec, ins).is_some()),
            _ => continue,
        };
        if !conditional {
            continue;
        }
        let fallthrough = rec.pc.wrapping_add(rec.size as u64);
        let next = cyc.pcs[(j + 1) % cyc.period];
        let in_cycle = |pc: u64| cyc.pcs.contains(&pc);
        if target == fallthrough {
            continue;
        }
        let exit_when_taken = if next == target && !in_cycle(fallthrough) {
            false
        } else if next == fallthrough && !in_cycle(target) {
            true
        } else {
            continue;
        };
        out.push(ExitBranch { rec: ti, exit_when_taken });
    }
    out
}
