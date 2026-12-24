//! Instruction IR shared by the decoders, the slicer and the solver.
//!
//! Operands are register reads of the record (the value before the instruction), constants or
//! shifted registers. A symbolic `Expr` appears only where an MMIO, RAM or timer read is a symbol;
//! everything else folds to a constant from the trace.

use std::rc::Rc;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Isa {
    A64,
    A32,
    T32,
    M,
}

impl Isa {
    pub fn name(self) -> &'static str {
        match self {
            Isa::A64 => "a64",
            Isa::A32 => "a32",
            Isa::T32 => "t32",
            Isa::M => "m",
        }
    }
    /// Link register index in the record's register file.
    pub fn lr(self) -> u8 {
        if self == Isa::A64 { 30 } else { 14 }
    }
}

/// Bits `hi..=lo` of `w`.
pub fn bits(w: u32, hi: u32, lo: u32) -> u32 {
    (w >> lo) & ((1u32 << (hi - lo + 1)) - 1)
}

/// Sign-extends the low `from` bits of `v`.
pub fn sext(v: u64, from: u32) -> u64 {
    let s = 64 - from;
    (((v << s) as i64) >> s) as u64
}

/// Low `w` bits set.
pub fn mask(w: u8) -> u64 {
    if w >= 64 { u64::MAX } else { (1u64 << w) - 1 }
}

pub fn reg_bit(r: u8) -> u64 {
    1u64 << r
}

/// ARM condition `cc` (0..=14) on the NZCV nibble of `psr` (bits 31:28).
pub fn cc_holds(cc: u8, psr: u32) -> bool {
    let n = (psr >> 31) & 1 == 1;
    let z = (psr >> 30) & 1 == 1;
    let c = (psr >> 29) & 1 == 1;
    let v = (psr >> 28) & 1 == 1;
    match cc {
        0 => z,
        1 => !z,
        2 => c,
        3 => !c,
        4 => n,
        5 => !n,
        6 => v,
        7 => !v,
        8 => c && !z,
        9 => !c || z,
        10 => n == v,
        11 => n != v,
        12 => !z && n == v,
        13 => z || n != v,
        _ => true,
    }
}

/// Operand.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum V {
    /// Register of the record (index 31 of A64 is SP).
    R(u8),
    K(u64),
    /// Register shifted by a constant amount, `w` = operand width in bits.
    Sh { r: u8, kind: Shift, amt: u8, w: u8 },
}

impl V {
    pub fn reg_mask(self) -> u64 {
        match self {
            V::R(r) | V::Sh { r, .. } => reg_bit(r),
            V::K(_) => 0,
        }
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Shift {
    Lsl,
    Lsr,
    Asr,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Alu {
    Add,
    Sub,
    And,
    Orr,
    Eor,
    Lsl,
    Lsr,
    Asr,
}

/// Whether an ALU op sets NZCV. `OutsideIt`: the 16-bit T32 forms, which do not set flags in an IT block.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Setf {
    No,
    Yes,
    OutsideIt,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Bf {
    Ubfm,
    Sbfm,
    Bfm,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Op {
    Nop,
    /// WFI or WFE.
    Wait,
    Alu { rd: Option<u8>, op: Alu, a: V, b: V, w: u8, setf: Setf },
    /// Bitfield move (UBFM, SBFM, BFM). `dst` is read by BFM only.
    Bits { rd: Option<u8>, src: V, dst: V, kind: Bf, immr: u8, imms: u8, w: u8 },
    /// Keeps `rd` outside `mask` and writes `val` inside it (MOVK, MOVT).
    Movk { rd: u8, val: u64, mask: u64 },
    /// rd = cond(cc) ? t : f (+1 on f when `inc`).
    Csel { rd: Option<u8>, t: V, f: V, inc: bool, cc: u8, w: u8 },
    /// CCMP (`sub`) or CCMN: flags = cc ? cmp(a, b) : nzcv.
    Ccmp { a: V, b: V, cc: u8, nzcv: u8, sub: bool, w: u8 },
    Load { rt: u8, base: V, off: i64, size: u8, sext: bool, literal: bool },
    Store { src: V, base: V, off: i64, size: u8 },
    Const { rd: u8, val: u64 },
    /// CNTPCT_EL0 (virt false) or CNTVCT_EL0 (virt true) read.
    Timer { rd: u8, virt: bool },
    /// Direct branch; the condition, if any, is `Ins::cond` (or the IT state on T32).
    Br { target: u64, link: bool },
    Cbr { rn: V, nz: bool, target: u64, w: u8 },
    Tbr { rn: V, bit: u8, nz: bool, target: u64 },
    BrReg { rn: V, link: bool },
    Unsupported(&'static str),
}

/// One decoded instruction. `cond` is the ARM condition of A32 and A64 `B.cond`; None when the
/// instruction is not conditional by encoding (T32 IT-block conditions come from the trace).
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Ins {
    pub op: Op,
    pub cond: Option<u8>,
}

impl Ins {
    pub fn new(op: Op) -> Ins {
        Ins { op, cond: None }
    }
}

/// Symbolic value: a constant, a symbol (index into the symbol table), or an operation on them.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Bin {
    Add,
    Sub,
    And,
    Or,
    Xor,
    Shl,
    Shr,
    /// Arithmetic shift right of a `w`-bit value.
    Sar(u8),
}

#[derive(Clone, Debug, PartialEq)]
pub enum Expr {
    K(u64),
    Sym(usize),
    Bin(Bin, Rc<Expr>, Rc<Expr>),
    Sext(u8, Rc<Expr>),
    Ite(Rc<Pred>, Rc<Expr>, Rc<Expr>),
}

pub fn bin_apply(op: Bin, x: u64, y: u64) -> u64 {
    match op {
        Bin::Add => x.wrapping_add(y),
        Bin::Sub => x.wrapping_sub(y),
        Bin::And => x & y,
        Bin::Or => x | y,
        Bin::Xor => x ^ y,
        Bin::Shl => if y >= 64 { 0 } else { x << y },
        Bin::Shr => if y >= 64 { 0 } else { x >> y },
        Bin::Sar(w) => ((sext(x, w as u32) as i64) >> y.min(63)) as u64,
    }
}

impl Expr {
    pub fn bin(op: Bin, a: Expr, b: Expr) -> Expr {
        if let (Expr::K(x), Expr::K(y)) = (&a, &b) {
            return Expr::K(bin_apply(op, *x, *y));
        }
        // Identity operands drop out, so the shape the solver recognises is kept.
        let identity = matches!(
            (op, &b),
            (Bin::Shl | Bin::Shr | Bin::Add | Bin::Sub | Bin::Or | Bin::Xor, Expr::K(0))
        );
        if identity {
            return a;
        }
        Expr::Bin(op, Rc::new(a), Rc::new(b))
    }

    pub fn sext(bits: u8, e: Expr) -> Expr {
        match e {
            Expr::K(x) => Expr::K(sext(x, bits as u32)),
            e => Expr::Sext(bits, Rc::new(e)),
        }
    }

    pub fn ite(p: Pred, t: Expr, f: Expr) -> Expr {
        match p.konst_value() {
            Some(true) => t,
            Some(false) => f,
            None if t == f => t,
            None => Expr::Ite(Rc::new(p), Rc::new(t), Rc::new(f)),
        }
    }

    pub fn masked(self, w: u8) -> Expr {
        Expr::bin(Bin::And, self, Expr::K(mask(w)))
    }

    pub fn eval(&self, env: &[u64]) -> u64 {
        match self {
            Expr::K(v) => *v,
            Expr::Sym(i) => env[*i],
            Expr::Bin(op, a, b) => bin_apply(*op, a.eval(env), b.eval(env)),
            Expr::Sext(bits, e) => sext(e.eval(env), *bits as u32),
            Expr::Ite(p, t, f) => {
                if p.eval(env) { t.eval(env) } else { f.eval(env) }
            }
        }
    }

    /// Symbol indexes used in the expression (may repeat).
    pub fn syms(&self, out: &mut Vec<usize>) {
        match self {
            Expr::K(_) => {}
            Expr::Sym(i) => out.push(*i),
            Expr::Bin(_, a, b) => {
                a.syms(out);
                b.syms(out);
            }
            Expr::Sext(_, e) => e.syms(out),
            Expr::Ite(p, t, f) => {
                p.a.syms(out);
                p.b.syms(out);
                t.syms(out);
                f.syms(out);
            }
        }
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Rel {
    Eq,
    Ne,
    Ult,
    Ule,
    Ugt,
    Uge,
    Slt,
    Sle,
    Sgt,
    Sge,
}

impl Rel {
    pub fn negate(self) -> Rel {
        match self {
            Rel::Eq => Rel::Ne,
            Rel::Ne => Rel::Eq,
            Rel::Ult => Rel::Uge,
            Rel::Uge => Rel::Ult,
            Rel::Ule => Rel::Ugt,
            Rel::Ugt => Rel::Ule,
            Rel::Slt => Rel::Sge,
            Rel::Sge => Rel::Slt,
            Rel::Sle => Rel::Sgt,
            Rel::Sgt => Rel::Sle,
        }
    }
}

/// `a rel b` at width `w` bits.
#[derive(Clone, Debug, PartialEq)]
pub struct Pred {
    pub rel: Rel,
    pub w: u8,
    pub a: Expr,
    pub b: Expr,
}

pub fn rel_holds(rel: Rel, w: u8, x: u64, y: u64) -> bool {
    let m = mask(w);
    let (ux, uy) = (x & m, y & m);
    let (sx, sy) = (sext(ux, w as u32) as i64, sext(uy, w as u32) as i64);
    match rel {
        Rel::Eq => ux == uy,
        Rel::Ne => ux != uy,
        Rel::Ult => ux < uy,
        Rel::Ule => ux <= uy,
        Rel::Ugt => ux > uy,
        Rel::Uge => ux >= uy,
        Rel::Slt => sx < sy,
        Rel::Sle => sx <= sy,
        Rel::Sgt => sx > sy,
        Rel::Sge => sx >= sy,
    }
}

impl Pred {
    pub fn new(rel: Rel, w: u8, a: Expr, b: Expr) -> Pred {
        Pred { rel, w, a, b }
    }

    pub fn konst(v: bool) -> Pred {
        Pred::new(Rel::Eq, 64, Expr::K(v as u64), Expr::K(1))
    }

    pub fn konst_value(&self) -> Option<bool> {
        match (&self.a, &self.b) {
            (Expr::K(x), Expr::K(y)) => Some(rel_holds(self.rel, self.w, *x, *y)),
            _ => None,
        }
    }

    pub fn negate(self) -> Pred {
        Pred { rel: self.rel.negate(), ..self }
    }

    pub fn eval(&self, env: &[u64]) -> bool {
        rel_holds(self.rel, self.w, self.a.eval(env), self.b.eval(env))
    }
}

/// How the NZCV flags were produced: from the trace, a constant nibble, or a symbolic compare.
#[derive(Clone, Debug, PartialEq)]
pub enum Flags {
    Trace,
    Fixed(u8),
    /// Sub: a - b (cmp). Add: `a` is the sum. Logic: `a` is the result, V and C are zero.
    Cmp { kind: CmpKind, w: u8, a: Expr, b: Expr },
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum CmpKind {
    Sub,
    Add,
    Logic,
}

/// Predicate of condition `cc` over the flags, or None when the flags do not determine it.
pub fn cc_pred(cc: u8, f: &Flags, psr: u32) -> Option<Pred> {
    match f {
        Flags::Trace => Some(Pred::konst(cc_holds(cc, psr))),
        Flags::Fixed(nzcv) => Some(Pred::konst(cc_holds(cc, (*nzcv as u32) << 28))),
        Flags::Cmp { kind, w, a, b } => {
            let zero = || Expr::K(0);
            let (rel_of, ok) = match kind {
                CmpKind::Sub => {
                    let r = match cc {
                        0 => Rel::Eq,
                        1 => Rel::Ne,
                        2 => Rel::Uge,
                        3 => Rel::Ult,
                        8 => Rel::Ugt,
                        9 => Rel::Ule,
                        10 => Rel::Sge,
                        11 => Rel::Slt,
                        12 => Rel::Sgt,
                        13 => Rel::Sle,
                        14 => return Some(Pred::konst(true)),
                        _ => return None,
                    };
                    (r, true)
                }
                CmpKind::Add => match cc {
                    0 => (Rel::Eq, true),
                    1 => (Rel::Ne, true),
                    4 => (Rel::Slt, true),
                    5 => (Rel::Sge, true),
                    14 => return Some(Pred::konst(true)),
                    _ => return None,
                },
                CmpKind::Logic => match cc {
                    0 => (Rel::Eq, true),
                    1 => (Rel::Ne, true),
                    4 | 11 => (Rel::Slt, true),
                    5 | 10 => (Rel::Sge, true),
                    12 => (Rel::Sgt, true),
                    13 => (Rel::Sle, true),
                    14 => return Some(Pred::konst(true)),
                    _ => return None,
                },
            };
            if !ok {
                return None;
            }
            Some(match kind {
                CmpKind::Sub => Pred::new(rel_of, *w, a.clone(), b.clone()),
                _ => Pred::new(rel_of, *w, a.clone(), zero()),
            })
        }
    }
}

/// Registers an op writes (bit mask) and whether it writes the flags, given whether it sits in an
/// IT block (16-bit flag setters do not set flags there).
pub fn written(op: &Op, isa: Isa, in_it: bool) -> (u64, bool) {
    match *op {
        Op::Alu { rd, setf, .. } => {
            let f = match setf {
                Setf::No => false,
                Setf::Yes => true,
                Setf::OutsideIt => !in_it,
            };
            (rd.map_or(0, reg_bit), f)
        }
        Op::Bits { rd, .. } => (rd.map_or(0, reg_bit), false),
        Op::Movk { rd, .. } | Op::Const { rd, .. } | Op::Timer { rd, .. } => (reg_bit(rd), false),
        Op::Csel { rd, .. } => (rd.map_or(0, reg_bit), false),
        Op::Ccmp { .. } => (0, true),
        Op::Load { rt, .. } => (reg_bit(rt), false),
        Op::Br { link: true, .. } | Op::BrReg { link: true, .. } => (reg_bit(isa.lr()), false),
        _ => (0, false),
    }
}

/// Registers an op reads (bit mask) and whether it reads the flags by itself (CSEL, CCMP).
pub fn reads(op: &Op) -> (u64, bool) {
    match *op {
        Op::Alu { a, b, .. } => (a.reg_mask() | b.reg_mask(), false),
        Op::Bits { src, dst, .. } => (src.reg_mask() | dst.reg_mask(), false),
        Op::Movk { rd, .. } => (reg_bit(rd), false),
        Op::Csel { t, f, .. } => (t.reg_mask() | f.reg_mask(), true),
        Op::Ccmp { a, b, .. } => (a.reg_mask() | b.reg_mask(), true),
        Op::Load { base, .. } => (base.reg_mask(), false),
        Op::Store { src, base, .. } => (src.reg_mask() | base.reg_mask(), false),
        Op::Cbr { rn, .. } | Op::Tbr { rn, .. } | Op::BrReg { rn, .. } => (rn.reg_mask(), false),
        _ => (0, false),
    }
}
