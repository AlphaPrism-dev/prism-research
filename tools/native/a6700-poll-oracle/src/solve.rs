//! Solving a predicate over one symbol, without an SMT solver.
//!
//! Closed form: `E == k` / `E != k` where E is built from the symbol by AND, OR, XOR and logical
//! right shift with constants (bit tests, field compares, masked equality, DGU-style
//! `(v & AND) | OR == k`). Anything else: an exhaustive scan of the symbol's domain from 0,
//! stopped after four witnesses (a full scan is only run when the predicate has no witness).

use crate::ir::*;

/// Symbol expression as `(((x >> s) & a) | o) ^ x`, with `x` the XOR constant (the field name
/// `x` is kept distinct from the symbol itself).
#[derive(Clone, Copy, Debug)]
struct Form {
    s: u32,
    a: u64,
    o: u64,
    x: u64,
}

fn form(e: &Expr, sym: usize, w: u64) -> Option<Form> {
    match e {
        Expr::Sym(i) if *i == sym => Some(Form { s: 0, a: w, o: 0, x: 0 }),
        Expr::Bin(op, l, r) => match (op, &**l, &**r) {
            (Bin::And, f, Expr::K(c)) | (Bin::And, Expr::K(c), f) => {
                let g = form(f, sym, w)?;
                Some(Form { a: g.a & *c, o: g.o & *c, x: g.x & *c, ..g })
            }
            (Bin::Or, f, Expr::K(c)) | (Bin::Or, Expr::K(c), f) => {
                let g = form(f, sym, w)?;
                if g.x != 0 {
                    return None;
                }
                Some(Form { o: g.o | *c, ..g })
            }
            (Bin::Xor, f, Expr::K(c)) | (Bin::Xor, Expr::K(c), f) => {
                let g = form(f, sym, w)?;
                Some(Form { x: g.x ^ *c, ..g })
            }
            (Bin::Shr, f, Expr::K(t)) => {
                let g = form(f, sym, w)?;
                if *t >= 64 || g.s as u64 + *t >= 64 {
                    return None;
                }
                let t = *t as u32;
                Some(Form { s: g.s + t, a: g.a >> t, o: g.o >> t, x: g.x >> t })
            }
            _ => None,
        },
        _ => None,
    }
}

#[derive(Debug)]
pub enum Solution {
    /// `(x & mask) == value` when `eq`, `!=` otherwise. `feasible` false: the equality never holds.
    Masked { mask: u64, value: u64, eq: bool, feasible: bool },
    /// Witnesses from a scan of the domain from 0; `complete` when the scan covered all of it.
    Scan { found: Vec<u64>, complete: bool, space: u64 },
    /// No closed form and no scan (wide symbol).
    Unsolved(String),
}

fn shl(x: u64, s: u32) -> u64 {
    if s >= 64 { 0 } else { x << s }
}

/// Solves `pred` for the symbol `sym` of `size` bytes (the domain is the loaded value).
pub fn solve(pred: &Pred, sym: usize, size: u8) -> Solution {
    let dom = mask(size * 8);
    let side = match (&pred.a, &pred.b) {
        (e, Expr::K(k)) => Some((e, *k)),
        (Expr::K(k), e) => Some((e, *k)),
        _ => None,
    };
    if let (Some((e, k)), Rel::Eq | Rel::Ne) = (side, pred.rel) {
        if let Some(f) = form(e, sym, dom) {
            // The compare is `width`-bit: the expression's value is ((y & a) | o) ^ x, so its reachable
            // bits are (a | o). A target bit outside them can never be produced, and every bit of the OR
            // term must be set in the target. Both are checked at the compare width, not the domain.
            let width = mask(pred.w);
            let kp = (k & width) ^ f.x;
            let reach = (f.a | f.o) & width;
            let feasible = (kp & width & !reach) == 0 && (f.o & width & !kp) == 0;
            let my = f.a & !f.o & dom;
            return Solution::Masked {
                mask: shl(my, f.s) & dom,
                value: shl(kp & my, f.s) & dom,
                eq: pred.rel == Rel::Eq,
                feasible,
            };
        }
    }
    if size > 4 {
        return Solution::Unsolved("wide symbol: no closed form for this predicate".to_string());
    }
    let space = dom + 1;
    let mut env = vec![0u64; sym + 1];
    let mut found = Vec::new();
    for x in 0..space {
        env[sym] = x;
        if pred.eval(&env) {
            found.push(x);
            if found.len() == 4 {
                return Solution::Scan { found, complete: false, space };
            }
        }
    }
    Solution::Scan { found, complete: true, space }
}

/// Smallest-looking witness of a masked solution: the fixed bits with the free bits zero.
pub fn witness(mask: u64, value: u64, eq: bool) -> Option<u64> {
    if eq {
        Some(value)
    } else if mask == 0 {
        None
    } else {
        Some(value ^ (1u64 << mask.trailing_zeros()))
    }
}
