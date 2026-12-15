//! The poll oracle: the repeating loop at the end of the trace, the exit conditions of its loop,
//! the values that leave it, and the context around the loop (preceding device writes, RAM writers
//! attributed to IRQ handlers through irq.bin, WFI enables, and a timeout bound).

use std::collections::{BTreeMap, BTreeSet};

use crate::a32;
use crate::a64;
use crate::cycle::{detect, exit_branches, Cycle, ExitBranch};
use crate::ir::*;
use crate::slice::{exit_condition, Cond, Sym, SymKind};
use crate::solve::{solve, witness, Solution};
use crate::t32;
use crate::trace::{IrqRow, Rec, Trace};

/// A store before the loop to a device page of the exit's symbols.
#[derive(Debug)]
pub struct Write {
    pub pc: u64,
    pub ic: u64,
    pub addr: u64,
    pub value: u64,
    pub size: u8,
}

#[derive(Debug)]
pub struct Exit {
    pub pc: u64,
    pub isa: &'static str,
    pub kind: &'static str,
    pub confidence: &'static str,
    /// "taken" when the exit is the taken side of the branch, "not taken" otherwise.
    pub exit_when: &'static str,
    pub addresses: Vec<u64>,
    pub device: Option<String>,
    pub expression: String,
    pub satisfying: Vec<String>,
    pub mask: Option<u64>,
    pub value: Option<u64>,
    pub observed: Vec<u64>,
    pub writes: Vec<Write>,
    pub bound: Option<String>,
    pub ram_writers: Vec<String>,
    pub multi_symbol: bool,
    /// Instructions in the backward slice of the exit condition.
    pub slice_len: usize,
    /// Classified sources: MMIO, RAM and timer reads, loop counters, literal constants.
    pub sources: Vec<String>,
    pub notes: Vec<String>,
}

#[derive(Debug)]
pub struct Explained {
    pub counts: [usize; 3],
    pub period: usize,
    pub iters: usize,
    pub pcs: Vec<u64>,
    pub isas: Vec<&'static str>,
    /// Lines from irq.bin for a WFI/WFE loop.
    pub wait: Vec<String>,
    pub exits: Vec<Exit>,
}

/// Decoded instruction of a record.
pub fn decode_rec(r: &Rec) -> Ins {
    match r.isa {
        Isa::A64 => a64::decode(r.opcode, r.pc),
        Isa::A32 => a32::decode(r.opcode, r.pc),
        Isa::T32 | Isa::M => t32::decode(r.opcode, r.size, r.pc),
    }
}

/// Address, value and size of a decoded store, from the record's registers before it.
fn store_of(t: &Trace, dec: &[Ins], i: usize) -> Option<(u64, u64, u8)> {
    let Op::Store { src, base, off, size } = dec[i].op else { return None };
    let rec = &t.recs[i];
    let val = |v: V| match v {
        V::R(r) => Some(rec.regs[r as usize]),
        V::K(k) => Some(k),
        V::Sh { .. } => None,
    };
    let addr = val(base)?.wrapping_add(off as u64);
    Some((addr, val(src)? & mask(size * 8), size))
}

/// An interrupt-handler window of irq.bin: opened by an entry, closed by the next end-of-interrupt
/// (of the same INTID when it is known). `intid` is None when the trace does not identify it.
struct Window {
    start: u64,
    end: Option<u64>,
    intid: Option<u32>,
    entry: u64,
}

/// INTID of the entry at index `i` (A-profile). window_trace.c writes entries with intid
/// UINT32_MAX, so it is taken from the next GIC acknowledge before the next entry. M-profile does
/// not use these windows (see `executor`).
fn entry_intid(t: &Trace, i: usize) -> Option<u32> {
    t.irqs[i + 1..].iter().take_while(|x| x.kind != 1).find(|x| x.kind == 2).map(|a| a.intid)
}

fn windows(t: &Trace) -> Vec<Window> {
    (0..t.irqs.len())
        .filter(|&i| t.irqs[i].kind == 1)
        .map(|i| {
            let e = &t.irqs[i];
            let intid = entry_intid(t, i);
            let end = t.irqs[i + 1..]
                .iter()
                .find(|x| x.kind == 3 && intid.is_none_or(|id| x.intid == id))
                .map(|x| x.ic);
            Window { start: e.ic, end, intid, entry: e.to_pc }
        })
        .collect()
}

/// The handler window containing icount `ic`, if any (the latest one opened).
fn credit(ws: &[Window], ic: u64) -> Option<&Window> {
    ws.iter().rev().find(|w| w.start <= ic && w.end.is_none_or(|c| ic <= c))
}

/// Name of an ARMv7-M system exception (xPSR exception number 1..=15).
fn system_name(n: u32) -> &'static str {
    match n {
        1 => "Reset",
        2 => "NMI",
        3 => "HardFault",
        4 => "MemManage",
        5 => "BusFault",
        6 => "UsageFault",
        11 => "SVCall",
        12 => "DebugMonitor",
        14 => "PendSV",
        15 => "SysTick",
        _ => "reserved",
    }
}

/// Who executes a store, as text. M-profile does not write GICC_EOIR, so its windows never close:
/// the storing record's own xPSR decides (IPSR bits 8:0; 0 = thread mode, 1..=15 = a system
/// exception, 16 and above = IRQ exception - 16). A-profile records use the irq.bin windows, and a
/// store is credited to an IRQ only when its INTID is known.
fn executor(rec: &Rec, ws: &[Window]) -> String {
    if rec.isa == Isa::M {
        return match rec.psr & 0x1FF {
            0 => "in thread mode (xPSR exception number 0)".to_string(),
            n @ 1..=15 => format!("in system exception {n} ({}) (xPSR)", system_name(n)),
            n => format!("inside the IRQ {} handler (xPSR exception {n})", n - 16),
        };
    }
    match credit(ws, rec.ic) {
        Some(w) => match w.intid {
            Some(id) => format!("inside the IRQ {id} handler (entered at {:#x}, irq.bin)", w.entry),
            None => format!("inside an interrupt handler (INTID unknown); entered at {:#x} (irq.bin)", w.entry),
        },
        None => "outside every interrupt window recorded in irq.bin".to_string(),
    }
}

fn sym_name(s: &Sym) -> String {
    match s.kind {
        SymKind::Mmio => format!("mmio[{:#x}]", s.addr),
        SymKind::Ram => format!("ram[{:#x}]", s.addr),
        SymKind::Timer => s.device.clone().unwrap_or_else(|| "timer".to_string()),
        SymKind::Carry => "counter".to_string(),
    }
}

fn rel_text(rel: Rel) -> &'static str {
    match rel {
        Rel::Eq => "==",
        Rel::Ne => "!=",
        Rel::Ult => "<u",
        Rel::Ule => "<=u",
        Rel::Ugt => ">u",
        Rel::Uge => ">=u",
        Rel::Slt => "<s",
        Rel::Sle => "<=s",
        Rel::Sgt => ">s",
        Rel::Sge => ">=s",
    }
}

pub fn expr_text(e: &Expr, syms: &[Sym]) -> String {
    match e {
        Expr::K(v) => format!("{v:#x}"),
        Expr::Sym(i) => sym_name(&syms[*i]),
        Expr::Bin(op, a, b) => {
            let o = match op {
                Bin::Add => "+",
                Bin::Sub => "-",
                Bin::And => "&",
                Bin::Or => "|",
                Bin::Xor => "^",
                Bin::Shl => "<<",
                Bin::Shr => ">>",
                Bin::Sar(_) => ">>s",
            };
            format!("({} {o} {})", expr_text(a, syms), expr_text(b, syms))
        }
        Expr::Sext(bits, e) => format!("sext{bits}({})", expr_text(e, syms)),
        Expr::Ite(p, t, f) => format!(
            "(if {} then {} else {})",
            pred_text(p, syms),
            expr_text(t, syms),
            expr_text(f, syms)
        ),
    }
}

pub fn pred_text(p: &Pred, syms: &[Sym]) -> String {
    format!("{} {} {}", expr_text(&p.a, syms), rel_text(p.rel), expr_text(&p.b, syms))
}

/// Text and fixed-bit mask/value of a masked solution on the symbol `name` of `bits` width.
fn describe_masked(name: &str, mask_: u64, value: u64, eq: bool, feasible: bool) -> (Vec<String>, Option<u64>, Option<u64>) {
    let rel = if eq { "==" } else { "!=" };
    if !feasible {
        let t = if eq { "never: the equality cannot hold" } else { "always: the equality cannot hold" };
        return (vec![t.to_string()], None, None);
    }
    if mask_ == 0 {
        let t = if eq { "always: no bit is constrained" } else { "never: no bit is constrained" };
        return (vec![t.to_string()], Some(0), Some(0));
    }
    let mut out = Vec::new();
    let lo = mask_.trailing_zeros();
    let width = mask_.count_ones();
    let run = mask_ >> lo;
    let contiguous = run & run.wrapping_add(1) == 0;
    if width == 1 {
        out.push(format!("bit {lo} of {name} {rel} {}", (value >> lo) & 1));
    } else if contiguous {
        let hi = lo + width - 1;
        out.push(format!("bits {hi}:{lo} of {name} {rel} {:#x}", value >> lo));
    }
    out.push(format!("{name} & {mask_:#x} {rel} {value:#x}"));
    if let Some(w) = witness(mask_, value, eq) {
        out.push(format!("simplest satisfying value: {w:#x}"));
    }
    (out, Some(mask_), Some(value))
}

fn describe_scan(name: &str, found: &[u64], complete: bool, space: u64) -> Vec<String> {
    let list = found.iter().map(|v| format!("{v:#x}")).collect::<Vec<_>>().join(", ");
    if found.is_empty() && complete {
        return vec![format!("no value of {name} satisfies it (full scan of {space:#x} values)")];
    }
    let scope = if complete { format!("full scan of {space:#x} values") } else { format!("scan from 0 over {space:#x} values, stopped after four") };
    vec![format!("satisfying values of {name} ({scope}): {list}")]
}

/// Stores before the loop to the pages of the symbols, the last eight.
fn writes_before(t: &Trace, dec: &[Ins], end: usize, pages: &BTreeSet<u64>) -> Vec<Write> {
    let mut out: Vec<Write> = (0..end)
        .filter_map(|i| {
            let (addr, value, size) = store_of(t, dec, i)?;
            pages.contains(&(addr >> 12)).then(|| Write { pc: t.recs[i].pc, ic: t.recs[i].ic, addr, value, size })
        })
        .collect();
    let n = out.len();
    out.drain(..n.saturating_sub(8));
    out
}

/// Stores anywhere in the window to `addr`, with the IRQ handler that contains them, if any.
fn ram_writers(t: &Trace, dec: &[Ins], ws: &[Window], addr: u64) -> Vec<String> {
    let mut out = Vec::new();
    for i in 0..t.recs.len() {
        let Some((a, _, size)) = store_of(t, dec, i) else { continue };
        if !(a..a + size as u64).contains(&addr) {
            continue;
        }
        let rec = &t.recs[i];
        out.push(format!("store at {:#x} (icount {}) {}", rec.pc, rec.ic, executor(rec, ws)));
    }
    let n = out.len();
    out.drain(..n.saturating_sub(8));
    out
}

/// Timeout bound: iterations until the counter or timer reaches its threshold at its step.
fn bound(t: &Trace, dec: &[Ins], cyc: &Cycle, e: &ExitBranch, cond: &Cond) -> Option<String> {
    if let Some(&(r, step)) = cond.counters.first() {
        let c2 = exit_condition(t, dec, cyc, e.rec, e.exit_when_taken, Some(r));
        let pred = c2.pred?;
        let cur = t.recs[cyc.start].regs[r as usize] & 0xFFFF_FFFF;
        return Some(match solve(&pred, 0, 4) {
            Solution::Masked { mask: 0xFFFF_FFFF, value, eq: true, feasible: true } if step != 0 => {
                let (delta, stride) = (value as i128 - cur as i128, step as i128);
                if delta != 0 && delta.signum() == stride.signum() && delta % stride == 0 {
                    format!("counter r{r} is {cur:#x}, step {step:+} per iteration, exit at {value:#x}: about {} more iterations", delta / stride)
                } else {
                    format!("counter r{r} is {cur:#x}, step {step:+} per iteration, exit at {value:#x}: not reached by this step")
                }
            }
            _ => format!("counter r{r} is {cur:#x}, step {step:+} per iteration: bound not computed"),
        });
    }
    let [s] = cond.syms.as_slice() else { return None };
    if s.kind != SymKind::Timer {
        return None;
    }
    let pred = cond.pred.as_ref()?;
    let threshold = match (&pred.a, &pred.b, pred.rel) {
        (Expr::Sym(0), Expr::K(k), Rel::Uge) => Some(*k),
        (Expr::Sym(0), Expr::K(k), Rel::Ugt) => Some(k.wrapping_add(1)),
        _ => None,
    };
    let cur = s.observed?;
    let step = cur.wrapping_sub(s.previous?) as i64;
    let name = sym_name(s);
    let threshold = threshold.or_else(|| match solve(pred, 0, s.size) {
        Solution::Masked { mask, value, eq: true, feasible: true } if mask == mask_of(s.size) => Some(value),
        _ => None,
    })?;
    let (ahead, stride) = (threshold as i128 - cur as i128, step as i128);
    Some(if step > 0 && ahead > 0 {
        format!("{name} is {cur:#x}, +{step} per iteration, threshold {threshold:#x}: about {} more iterations", (ahead + stride - 1) / stride)
    } else {
        format!("{name} is {cur:#x}, step {step:+} per iteration, threshold {threshold:#x}: not reached by this step")
    })
}

fn mask_of(size: u8) -> u64 {
    mask(size * 8)
}

pub fn explain(t: &Trace, stall: Option<u64>) -> Result<Explained, String> {
    let dec: Vec<Ins> = t.recs.iter().map(decode_rec).collect();
    let wins = windows(t);
    let Some(cyc) = detect(&t.recs, stall) else {
        return Err(match stall {
            Some(s) => format!("no repeating PC cycle containing {s:#x} at the end of the trace (need at least two iterations)"),
            None => "no repeating PC cycle at the end of the trace (need at least two iterations; record a longer window)".to_string(),
        });
    };
    let cycle_body = cyc.start..cyc.start + cyc.period;
    let wfi = cycle_body.clone().any(|i| matches!(dec[i].op, Op::Wait));
    let mut exits = Vec::new();
    for e in exit_branches(&cyc, &t.recs, &dec) {
        let cond = exit_condition(t, &dec, &cyc, e.rec, e.exit_when_taken, None);
        // Records of the slice (and the branch) whose register state the trace could not read.
        let state_unknown: Vec<String> = cond
            .slice
            .iter()
            .chain(std::iter::once(&e.rec))
            .filter(|&&i| !t.recs[i].ok)
            .map(|&i| format!("register read failed at {:#x}; state unknown, condition partial", t.recs[i].pc))
            .collect();
        let brrec = &t.recs[e.rec];
        let pages: BTreeSet<u64> = cond.syms.iter().filter(|s| s.kind == SymKind::Mmio || s.kind == SymKind::Timer).map(|s| s.addr >> 12).collect();
        let writes = writes_before(t, &dec, cyc.start, &pages);
        let used: BTreeSet<usize> = match &cond.pred {
            Some(p) => {
                let mut v = Vec::new();
                p.a.syms(&mut v);
                p.b.syms(&mut v);
                v.into_iter().collect()
            }
            None => BTreeSet::new(),
        };
        let multi_symbol = used.len() > 1;
        let syms: Vec<&Sym> = used.iter().map(|&i| &cond.syms[i]).collect();
        let kind_of = |s: &Sym| match s.kind {
            SymKind::Mmio => "mmio-poll",
            SymKind::Ram => "ram-flag",
            SymKind::Timer | SymKind::Carry => "timeout",
        };
        let base_kind: &'static str = match syms.as_slice() {
            _ if cond.pred.is_none() => "unknown",
            [] if !cond.counters.is_empty() => "timeout",
            [] => "concrete",
            [s] => kind_of(s),
            many => {
                if many.iter().any(|s| s.kind == SymKind::Mmio) {
                    "mmio-poll"
                } else if many.iter().any(|s| s.kind == SymKind::Ram) {
                    "ram-flag"
                } else {
                    "timeout"
                }
            }
        };
        let kind = if wfi { "wfi" } else { base_kind };
        let exit_when = if e.exit_when_taken { "taken" } else { "not taken" };
        let mut notes = cond.notes.clone();
        notes.extend(state_unknown.iter().cloned());
        // `solved`: the values were decided (concrete, closed form, or a scan that found values or covered the domain).
        let mut solved = true;
        let (expression, satisfying, mask_out, value_out) = match &cond.pred {
            None => {
                solved = false;
                ("unknown (slice contains an unsupported op)".to_string(), Vec::new(), None, None)
            }
            Some(p) => {
                let expr = pred_text(p, &cond.syms);
                match (syms.as_slice(), used.len()) {
                    ([], _) => {
                        let now = match p.konst_value() {
                            Some(true) => "true",
                            Some(false) => "false",
                            None => "not decided",
                        };
                        (expr, vec![format!("no symbol: the exit condition is {now} in the trace's concrete state")], None, None)
                    }
                    ([s], 1) => {
                        let name = sym_name(s);
                        let id = used.iter().next().copied().unwrap_or(0);
                        match solve(p, id, s.size) {
                            Solution::Masked { mask, value, eq, feasible } => {
                                // A never/always answer is not a poll value: report it as partial.
                                solved = feasible;
                                let (sat, m, v) = describe_masked(&name, mask, value, eq, feasible);
                                (expr, sat, m, v)
                            }
                            Solution::Scan { found, complete, space } => {
                                solved = complete || !found.is_empty();
                                (expr, describe_scan(&name, &found, complete, space), None, None)
                            }
                            Solution::Unsolved(why) => {
                                solved = false;
                                (expr, vec![why], None, None)
                            }
                        }
                    }
                    _ => {
                        solved = false;
                        (
                            expr,
                            vec!["multi-symbol condition: several reads decide the exit together; not collapsed".to_string()],
                            None,
                            None,
                        )
                    }
                }
            }
        };
        let confidence = if cond.partial() || !state_unknown.is_empty() || !solved || multi_symbol { "partial" } else { "exact" };
        let addresses: Vec<u64> = syms.iter().filter(|s| s.kind != SymKind::Carry).map(|s| s.addr).filter(|&a| a != 0).collect::<BTreeSet<u64>>().into_iter().collect();
        let device = syms.iter().find_map(|s| s.device.clone());
        let observed: Vec<u64> = match syms.as_slice() {
            [s] => s.previous.into_iter().chain(s.observed).collect(),
            _ => Vec::new(),
        };
        let ram = match syms.iter().find(|s| s.kind == SymKind::Ram) {
            Some(s) => ram_writers(t, &dec, &wins, s.addr),
            None => Vec::new(),
        };
        let bound_text = bound(t, &dec, &cyc, &e, &cond);
        let mut sources: Vec<String> = syms
            .iter()
            .map(|s| match s.kind {
                SymKind::Mmio => format!("mmio read {:#x} (device {})", s.addr, s.device.as_deref().unwrap_or("?")),
                SymKind::Ram => format!("ram read {:#x}", s.addr),
                SymKind::Timer => format!("timer read (device {})", s.device.as_deref().unwrap_or("?")),
                SymKind::Carry => "loop counter (symbolic bound)".to_string(),
            })
            .collect();
        sources.extend(cond.counters.iter().map(|(r, step)| format!("loop counter r{r} (step {step:+})")));
        let literals = cond
            .slice
            .iter()
            .filter(|&&i| matches!(dec[i].op, Op::Load { literal: true, .. }))
            .count();
        if literals > 0 {
            sources.push(format!("{literals} literal constant(s) from the code"));
        }
        if sources.is_empty() {
            sources.push("constants only (from the trace)".to_string());
        }
        exits.push(Exit {
            pc: brrec.pc,
            isa: brrec.isa.name(),
            kind,
            confidence,
            exit_when,
            addresses,
            device,
            expression,
            satisfying,
            mask: mask_out,
            value: value_out,
            observed,
            writes,
            bound: bound_text,
            ram_writers: ram,
            multi_symbol,
            slice_len: cond.slice.len(),
            sources,
            notes,
        });
    }
    let wait = if wfi { wait_lines(&t.irqs) } else { Vec::new() };
    Ok(Explained {
        counts: t.counts,
        period: cyc.period,
        iters: cyc.iters,
        pcs: cyc.pcs.clone(),
        isas: cycle_body.map(|i| t.recs[i].isa.name()).collect(),
        wait,
        exits,
    })
}

/// irq.bin lines of a WFI/WFE loop: enables, acknowledges and end-of-interrupts per INTID.
fn wait_lines(irqs: &[IrqRow]) -> Vec<String> {
    let mut per: BTreeMap<u32, (u64, u64, u64, u64)> = BTreeMap::new();
    for r in irqs {
        let e = per.entry(r.intid).or_insert((0, 0, 0, u64::MAX));
        match r.kind {
            4 => {
                e.0 += 1;
                e.3 = e.3.min(r.ic);
            }
            2 => e.1 += 1,
            3 => e.2 += 1,
            _ => {}
        }
    }
    per.iter()
        .map(|(id, (en, ack, eoi, first))| {
            let first = if *first == u64::MAX { "-".to_string() } else { first.to_string() };
            format!("IRQ {id}: enabled {en} time(s) (first at icount {first}), acknowledged {ack}, end of interrupt {eoi}")
        })
        .collect()
}
