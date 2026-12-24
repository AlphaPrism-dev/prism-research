//! Backward slice of an exit branch over the last iteration of the loop, and forward symbolic
//! evaluation of the slice. Loads that read MMIO, RAM or a timer are symbols; every other value
//! is the constant the trace recorded (registers before each instruction).

use std::collections::HashMap;

use crate::cycle::{cond_of, in_it, Cycle};
use crate::ir::*;
use crate::trace::{is_timer_name, Rec, Trace};

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum SymKind {
    Mmio,
    Ram,
    Timer,
    /// A loop-carried register made symbolic for the counter bound (not a hardware source).
    Carry,
}

#[derive(Clone, Debug)]
pub struct Sym {
    pub kind: SymKind,
    pub addr: u64,
    pub size: u8,
    pub device: Option<String>,
    /// Value the read returned in the last iteration (None: not recorded).
    pub observed: Option<u64>,
    /// Value in the previous iteration.
    pub previous: Option<u64>,
}

/// Result of the slice of one exit branch.
pub struct Cond {
    /// Predicate for leaving the loop; None when the slice contains an unsupported op.
    pub pred: Option<Pred>,
    /// Symbols; `Expr::Sym(i)` refers to `syms[i]`.
    pub syms: Vec<Sym>,
    /// Carried registers that the loop writes with a constant step: (register, step per iteration).
    pub counters: Vec<(u8, i64)>,
    /// Reasons the condition is partial (unsupported ops, loop-carried values).
    pub notes: Vec<String>,
    /// Record indexes of the included instructions.
    pub slice: Vec<usize>,
}

impl Cond {
    pub fn partial(&self) -> bool {
        !self.notes.is_empty()
    }
}

/// Instruction stream of a record: insn.bin (A32/T32), insn64.bin or insnm.bin.
fn stream(isa: Isa) -> u8 {
    match isa {
        Isa::A32 | Isa::T32 => 0,
        Isa::A64 => 1,
        Isa::M => 2,
    }
}

/// Value of a load of `size` bytes at `addr`, as the trace recorded it: the memory effect of an
/// A32/T32 record, else the destination register of the next record (A64 and M records carry no
/// memory effects, and registers before the next instruction are the registers after this one).
/// The next record is used only when it is the load's successor in the same stream and no
/// interrupt entry lies between the two icounts; otherwise the value is unobserved (None).
pub fn observe(t: &Trace, ti: usize, rt: u8, addr: u64, size: u8) -> Option<u64> {
    let rec = t.recs.get(ti)?;
    let m = mask(size * 8);
    if let Some(e) = rec.mems.iter().find(|e| !e.store && e.addr == addr) {
        return Some(e.value & m);
    }
    let next = t.recs.get(ti + 1)?;
    // The successor's registers are the value's only evidence, so its register reads must have succeeded.
    let successor = stream(next.isa) == stream(rec.isa)
        && next.pc == rec.pc.wrapping_add(rec.size as u64)
        && next.ok;
    let interrupted = t.irqs.iter().any(|e| e.kind == 1 && e.ic >= rec.ic && e.ic <= next.ic);
    if !successor || interrupted {
        return None;
    }
    Some(next.regs[rt as usize] & m)
}

fn shift_expr(x: Expr, kind: Shift, amt: u8, w: u8) -> Expr {
    match kind {
        Shift::Lsl => Expr::bin(Bin::Shl, x, Expr::K(amt as u64)).masked(w),
        Shift::Lsr => Expr::bin(Bin::Shr, x, Expr::K(amt as u64)),
        Shift::Asr => Expr::bin(Bin::Sar(w), x, Expr::K(amt as u64)).masked(w),
    }
}

fn alu_expr(op: Alu, a: Expr, b: Expr, w: u8) -> Expr {
    let e = match op {
        Alu::Add => Expr::bin(Bin::Add, a, b),
        Alu::Sub => Expr::bin(Bin::Sub, a, b),
        Alu::And => Expr::bin(Bin::And, a, b),
        Alu::Orr => Expr::bin(Bin::Or, a, b),
        Alu::Eor => Expr::bin(Bin::Xor, a, b),
        Alu::Lsl => Expr::bin(Bin::Shl, a, b),
        Alu::Lsr => Expr::bin(Bin::Shr, a, b),
        Alu::Asr => Expr::bin(Bin::Sar(w), a, b),
    };
    e.masked(w)
}

/// BFM, SBFM and UBFM (the same field move as the architecture pseudocode).
fn bitfield_expr(src: Expr, dst: Expr, kind: Bf, immr: u8, imms: u8, dsz: u8) -> Expr {
    let (immr, imms) = (immr as u32, imms as u32);
    let (field, pos) = if imms >= immr {
        let width = (imms - immr + 1) as u8;
        (Expr::bin(Bin::And, Expr::bin(Bin::Shr, src, Expr::K(immr as u64)), Expr::K(mask(width))), 0u32)
    } else {
        let width = (imms + 1) as u8;
        (Expr::bin(Bin::And, src, Expr::K(mask(width))), dsz as u32 - immr)
    };
    let width = if imms >= immr { (imms - immr + 1) as u8 } else { (imms + 1) as u8 };
    let field = if kind == Bf::Sbfm { Expr::sext(width, field).masked(dsz) } else { field };
    let placed = Expr::bin(Bin::Shl, field, Expr::K(pos as u64)).masked(dsz);
    match kind {
        Bf::Bfm => {
            let m = (mask(width) << pos) & mask(dsz);
            let kept = Expr::bin(Bin::And, dst, Expr::K(!m));
            Expr::bin(Bin::Or, kept, placed).masked(dsz)
        }
        _ => placed,
    }
}

struct State {
    regs: HashMap<u8, Expr>,
    flags: Flags,
    syms: Vec<Sym>,
    notes: Vec<String>,
    /// Set when the value cannot be computed at all (unsupported op, symbolic address).
    hard: bool,
}

impl State {
    fn reg(&self, r: u8, rec: &Rec) -> Expr {
        self.regs.get(&r).cloned().unwrap_or(Expr::K(rec.regs[r as usize]))
    }

    fn val(&self, v: V, rec: &Rec) -> Expr {
        match v {
            V::R(r) => self.reg(r, rec),
            V::K(k) => Expr::K(k),
            V::Sh { r, kind, amt, w } => shift_expr(self.reg(r, rec), kind, amt, w),
        }
    }

    /// Writes `rd`; under a symbolic guard the old value is kept when the guard is false.
    fn write(&mut self, rd: u8, val: Expr, guard: &Option<Pred>, rec: &Rec) {
        let v = match guard {
            None => val,
            Some(p) => Expr::ite(p.clone(), val, self.reg(rd, rec)),
        };
        self.regs.insert(rd, v);
    }

    fn sym(&mut self, s: Sym) -> Expr {
        self.syms.push(s);
        Expr::Sym(self.syms.len() - 1)
    }
}

/// Execution guard of an instruction: `Ok(None)` = never executes, `Ok(Some(None))` = always,
/// `Ok(Some(Some(p)))` = executes when the symbolic predicate `p` holds. `Err` when the flags
/// do not determine the condition.
fn guard_of(st: &State, rec: &Rec, ins: &Ins) -> Result<Option<Option<Pred>>, ()> {
    let Some(cc) = cond_of(rec, ins) else { return Ok(Some(None)) };
    let p = cc_pred(cc, &st.flags, rec.psr).ok_or(())?;
    Ok(match p.konst_value() {
        Some(false) => None,
        Some(true) => Some(None),
        None => Some(Some(p)),
    })
}

/// Predicate for leaving the loop through `exit_when_taken` of the branch at trace index `br`.
/// `carry`: make that register a 32-bit symbol (used to bound a loop counter).
pub fn exit_condition(t: &Trace, dec: &[Ins], cyc: &Cycle, br: usize, exit_when_taken: bool, carry: Option<u8>) -> Cond {
    let base = cyc.start;
    let j = br - base;
    let recs = &t.recs;
    let period = cyc.period;
    let mut notes = Vec::new();

    // Backward slice within the last iteration: the ops that write a needed register or flag.
    let brins = dec[br];
    let (mut need_r, mut need_f) = (0u64, false);
    let (rr, rf) = reads(&brins.op);
    need_r |= rr;
    need_f |= rf || cond_of(&recs[br], &brins).is_some();
    let mut incl = Vec::new();
    for k in (0..j).rev() {
        let ti = base + k;
        let (ins, rec) = (dec[ti], &recs[ti]);
        if let Op::Unsupported(why) = ins.op {
            incl.push(k);
            notes.push(format!("unsupported op at {:#x} ({why}); condition partial", rec.pc));
            continue;
        }
        let conditional = cond_of(rec, &ins).is_some();
        let (wr, wf) = written(&ins.op, rec.isa, in_it(rec));
        if wr & need_r == 0 && !(wf && need_f) {
            continue;
        }
        incl.push(k);
        if !conditional {
            need_r &= !wr;
            if wf {
                need_f = false;
            }
        }
        let (rr, rf) = reads(&ins.op);
        need_r |= rr;
        if rf || conditional {
            need_f = true;
        }
    }
    incl.reverse();

    let carried: Vec<u8> = (0..64u8).filter(|r| need_r & reg_bit(*r) != 0).collect();
    let mut counters = Vec::new();
    for &r in &carried {
        let written_here = (0..period).any(|k| {
            let (ins, rec) = (&dec[base + k], &recs[base + k]);
            written(&ins.op, rec.isa, in_it(rec)).0 & reg_bit(r) != 0
        });
        if !written_here || base < period {
            continue;
        }
        let step = recs[base].regs[r as usize].wrapping_sub(recs[base - period].regs[r as usize]) as i64;
        if step != 0 {
            counters.push((r, step));
        } else {
            notes.push(format!("loop-carried r{r} taken from the trace"));
        }
    }
    if need_f {
        notes.push("flags carried into the last iteration taken from the trace".to_string());
    }

    // Forward evaluation.
    let mut st = State { regs: HashMap::new(), flags: Flags::Trace, syms: Vec::new(), notes: Vec::new(), hard: false };
    if let Some(r) = carry {
        let prev = (base >= period).then(|| recs[base - period].regs[r as usize]);
        let s = Sym {
            kind: SymKind::Carry,
            addr: 0,
            size: 4,
            device: None,
            observed: Some(recs[base].regs[r as usize]),
            previous: prev,
        };
        let e = st.sym(s);
        st.regs.insert(r, e);
    }
    for &k in &incl {
        let ti = base + k;
        let (ins, rec) = (dec[ti], &recs[ti]);
        if let Op::Unsupported(_) = ins.op {
            st.hard = true;
            continue;
        }
        let guard = match guard_of(&st, rec, &ins) {
            Ok(None) => continue,
            Ok(Some(g)) => g,
            Err(()) => {
                st.hard = true;
                st.notes.push(format!("flags condition at {:#x} not decided by the slice", rec.pc));
                continue;
            }
        };
        eval_op(&mut st, t, &ins, ti, period, &guard);
    }

    // The exit predicate from the branch's own condition or operand.
    let brrec = &recs[br];
    let taken = match brins.op {
        Op::Br { .. } => cond_of(brrec, &brins).and_then(|cc| cc_pred(cc, &st.flags, brrec.psr)),
        Op::Cbr { rn, nz, w, .. } => Some(Pred::new(
            if nz { Rel::Ne } else { Rel::Eq },
            w,
            st.val(rn, brrec),
            Expr::K(0),
        )),
        Op::Tbr { rn, bit, nz, .. } => {
            let v = st.val(rn, brrec);
            let e = Expr::bin(Bin::And, Expr::bin(Bin::Shr, v, Expr::K(bit as u64)), Expr::K(1));
            Some(Pred::new(if nz { Rel::Ne } else { Rel::Eq }, 64, e, Expr::K(0)))
        }
        _ => None,
    };
    let pred = taken.map(|p| if exit_when_taken { p } else { p.negate() });
    notes.extend(st.notes);
    Cond {
        pred: if st.hard { None } else { pred },
        syms: st.syms,
        counters,
        notes,
        slice: incl.iter().map(|k| base + k).collect(),
    }
}

/// Applies one included op to the symbolic state.
fn eval_op(st: &mut State, t: &Trace, ins: &Ins, ti: usize, period: usize, guard: &Option<Pred>) {
    let rec = &t.recs[ti];
    let it = in_it(rec);
    match ins.op {
        Op::Nop | Op::Wait | Op::Unsupported(_) => {}
        Op::Alu { rd, op, a, b, w, setf } => {
            let (va, vb) = (st.val(a, rec), st.val(b, rec));
            let res = alu_expr(op, va.clone(), vb.clone(), w);
            if let Some(rd) = rd {
                st.write(rd, res.clone(), guard, rec);
            }
            let sets = match setf {
                Setf::No => false,
                Setf::Yes => true,
                Setf::OutsideIt => !it,
            };
            if sets {
                let flags = match op {
                    Alu::Sub => Some(Flags::Cmp { kind: CmpKind::Sub, w, a: va, b: vb }),
                    Alu::Add => Some(Flags::Cmp { kind: CmpKind::Add, w, a: res, b: Expr::K(0) }),
                    Alu::And | Alu::Orr | Alu::Eor => Some(Flags::Cmp { kind: CmpKind::Logic, w, a: res, b: Expr::K(0) }),
                    _ => None,
                };
                set_flags(st, flags, guard, rec);
            }
        }
        Op::Bits { rd, src, dst, kind, immr, imms, w } => {
            let (sv, dv) = (st.val(src, rec), st.val(dst, rec));
            if let Some(rd) = rd {
                let res = bitfield_expr(sv, dv, kind, immr, imms, w);
                st.write(rd, res, guard, rec);
            }
        }
        Op::Movk { rd, val, mask: m } => {
            let dv = st.reg(rd, rec);
            let res = Expr::bin(Bin::Or, Expr::bin(Bin::And, dv, Expr::K(!m)), Expr::K(val));
            st.write(rd, res, guard, rec);
        }
        Op::Csel { rd, t: tv, f, inc, cc, w } => {
            let Some(p) = cc_pred(cc, &st.flags, rec.psr) else {
                st.hard = true;
                return;
            };
            let vt = st.val(tv, rec);
            let mut vf = st.val(f, rec);
            if inc {
                vf = Expr::bin(Bin::Add, vf, Expr::K(1)).masked(w);
            }
            if let Some(rd) = rd {
                let res = Expr::ite(p, vt, vf);
                st.write(rd, res, guard, rec);
            }
        }
        Op::Ccmp { a, b, cc, nzcv, sub, w } => {
            let Some(p) = cc_pred(cc, &st.flags, rec.psr) else {
                st.hard = true;
                return;
            };
            match p.konst_value() {
                Some(true) => {
                    let (va, vb) = (st.val(a, rec), st.val(b, rec));
                    st.flags = if sub {
                        Flags::Cmp { kind: CmpKind::Sub, w, a: va, b: vb }
                    } else {
                        let sum = alu_expr(Alu::Add, va, vb, w);
                        Flags::Cmp { kind: CmpKind::Add, w, a: sum, b: Expr::K(0) }
                    };
                }
                Some(false) => st.flags = Flags::Fixed(nzcv),
                None => {
                    st.hard = true;
                    st.notes.push(format!("ccmp at {:#x} with a symbolic condition", rec.pc));
                }
            }
        }
        Op::Load { rt, base, off, size, sext, literal } => {
            let addr = match st.val(base, rec) {
                Expr::K(v) => v.wrapping_add(off as u64),
                _ => {
                    st.hard = true;
                    st.notes.push(format!("load at {:#x} with a symbolic address", rec.pc));
                    return;
                }
            };
            let value = if literal {
                match observe(t, ti, rt, addr, size) {
                    Some(v) => {
                        let k = Expr::K(v);
                        if sext { Expr::sext(size * 8, k) } else { k }
                    }
                    None => {
                        st.notes.push(unobserved(rec.pc, "literal load"));
                        Expr::K(0)
                    }
                }
            } else {
                let (kind, device) = match t.mmio_at(addr) {
                    Some(m) if is_timer_name(&m.dev) => (SymKind::Timer, Some(m.dev.clone())),
                    Some(m) => (SymKind::Mmio, Some(m.dev.clone())),
                    None => (SymKind::Ram, None),
                };
                let observed = observe(t, ti, rt, addr, size);
                if observed.is_none() {
                    st.notes.push(unobserved(rec.pc, "load"));
                }
                let s = Sym {
                    kind,
                    addr,
                    size,
                    device,
                    observed,
                    previous: ti.checked_sub(period).and_then(|p| observe(t, p, rt, addr, size)),
                };
                let e = st.sym(s);
                if sext { Expr::sext(size * 8, e) } else { e }
            };
            st.write(rt, value, guard, rec);
        }
        Op::Store { .. } | Op::Cbr { .. } | Op::Tbr { .. } | Op::BrReg { link: false, .. } | Op::Br { link: false, .. } => {}
        Op::Const { rd, val } => st.write(rd, Expr::K(val), guard, rec),
        Op::Timer { rd, virt } => {
            let observed = observe(t, ti, rd, 0, 8);
            if observed.is_none() {
                st.notes.push(unobserved(rec.pc, "timer read"));
            }
            let s = Sym {
                kind: SymKind::Timer,
                addr: 0,
                size: 8,
                device: Some(if virt { "CNTVCT_EL0" } else { "CNTPCT_EL0" }.to_string()),
                observed,
                previous: ti.checked_sub(period).and_then(|p| observe(t, p, rd, 0, 8)),
            };
            let e = st.sym(s);
            st.write(rd, e, guard, rec);
        }
        Op::Br { link: true, .. } | Op::BrReg { link: true, .. } => {
            let thumb = matches!(rec.isa, Isa::T32 | Isa::M) as u64;
            let lr = rec.pc.wrapping_add(rec.size as u64) | thumb;
            st.write(rec.isa.lr(), Expr::K(lr), guard, rec);
        }
    }
}

/// Note for a read whose value the trace does not show (see `observe`).
fn unobserved(pc: u64, what: &str) -> String {
    format!(
        "{what} at {pc:#x}: value not observed (its successor is not the next instruction in the trace, or an interrupt entry intervened); condition partial"
    )
}

fn set_flags(st: &mut State, flags: Option<Flags>, guard: &Option<Pred>, rec: &Rec) {
    match (flags, guard) {
        (None, _) => {
            st.hard = true;
            st.notes.push(format!("flag-setting op at {:#x} not modelled", rec.pc));
        }
        (Some(_), Some(_)) => {
            st.hard = true;
            st.notes.push(format!("flag update at {:#x} under a symbolic condition", rec.pc));
        }
        (Some(f), None) => st.flags = f,
    }
}
