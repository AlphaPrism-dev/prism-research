//! AArch32 (A32) decoder for the poll-oracle subset: data processing (immediate, and register with
//! a constant shift), movw/movt, word/byte and halfword loads and stores (immediate offset), b/bl,
//! bx/blx, wfi/wfe and barriers. The condition code is kept in `Ins::cond`. Anything else is
//! `Op::Unsupported`.

use crate::ir::*;

fn un(why: &'static str) -> Op {
    Op::Unsupported(why)
}

/// Value of a source register: r15 reads as the instruction address plus 8.
fn reg(r: u32, pc: u64) -> V {
    if r == 15 { V::K(pc.wrapping_add(8) & 0xFFFF_FFFF) } else { V::R(r as u8) }
}

fn dst(r: u32) -> Option<u8> {
    Some(r as u8)
}

pub fn decode(w: u32, pc: u64) -> Ins {
    // Barriers live in the unconditional space.
    if w & 0xFFFF_FF00 == 0xF57F_F000 && matches!(bits(w, 7, 4), 4..=6) {
        return Ins::new(Op::Nop);
    }
    let cond = bits(w, 31, 28);
    if cond == 15 {
        return Ins::new(un("a32 unconditional instruction"));
    }
    let op = body(w, pc);
    let cond = if cond == 14 { None } else { Some(cond as u8) };
    Ins { op, cond }
}

fn body(w: u32, pc: u64) -> Op {
    if w & 0x0FFF_FFFF == 0x0320_F003 {
        return Op::Wait; // WFI
    }
    if w & 0x0FFF_FFFF == 0x0320_F002 {
        return Op::Wait; // WFE
    }
    if w & 0x0FFF_FFF0 == 0x012F_FF10 {
        return Op::BrReg { rn: V::R(bits(w, 3, 0) as u8), link: false }; // BX
    }
    if w & 0x0FFF_FFF0 == 0x012F_FF30 {
        return Op::BrReg { rn: V::R(bits(w, 3, 0) as u8), link: true }; // BLX (register)
    }
    match bits(w, 27, 25) {
        0b000 | 0b001 => {
            if bits(w, 27, 20) == 0x30 || bits(w, 27, 20) == 0x34 {
                let imm16 = bits(w, 19, 16) << 12 | bits(w, 11, 0);
                let rd = bits(w, 15, 12) as u8;
                return if bits(w, 27, 20) == 0x30 {
                    Op::Alu { rd: Some(rd), op: Alu::Orr, a: V::K(0), b: V::K(imm16 as u64), w: 32, setf: Setf::No }
                } else {
                    Op::Movk { rd, val: (imm16 as u64) << 16, mask: 0xFFFF_0000 }
                };
            }
            if bits(w, 27, 25) == 0 && bit(w, 7) && bit(w, 4) {
                return if bits(w, 6, 5) == 0 { un("a32 multiply or extra instruction") } else { halfword(w) };
            }
            if bits(w, 27, 25) == 0 && bit(w, 4) {
                return un("a32 register-shifted register");
            }
            data_processing(w, pc)
        }
        0b010 => load_store(w, pc),
        0b101 => {
            let off = sext(bits(w, 23, 0) as u64, 24) << 2;
            Op::Br { target: pc.wrapping_add(8).wrapping_add(off), link: bit(w, 24) }
        }
        0b011 => un("a32 register-offset load/store or media instruction"),
        0b100 => un("a32 block transfer (ldm/stm/push/pop)"),
        _ => un("a32 coprocessor or svc"),
    }
}

fn bit(w: u32, n: u32) -> bool {
    (w >> n) & 1 == 1
}

/// ARM ExpandImm: imm8 rotated right by twice the 4-bit rotation field.
fn expand_imm(w: u32) -> u64 {
    let rot = bits(w, 11, 8) * 2;
    let imm8 = bits(w, 7, 0);
    ((imm8.rotate_right(rot)) as u64) & 0xFFFF_FFFF
}

fn data_processing(w: u32, pc: u64) -> Op {
    let opcode = bits(w, 24, 21);
    let s = bit(w, 20);
    let rn = bits(w, 19, 16);
    let rd = bits(w, 15, 12);
    let imm_form = bits(w, 25, 25) == 1;
    let op2 = if imm_form {
        V::K(expand_imm(w))
    } else {
        let rm = bits(w, 3, 0);
        if rm == 15 {
            return un("a32 register operand r15");
        }
        let amt = bits(w, 11, 7);
        let kind = bits(w, 6, 5);
        match (kind, amt) {
            (0, 0) => V::R(rm as u8),
            (0, a) => V::Sh { r: rm as u8, kind: Shift::Lsl, amt: a as u8, w: 32 },
            (1, a) => V::Sh { r: rm as u8, kind: Shift::Lsr, amt: if a == 0 { 32 } else { a as u8 }, w: 32 },
            (2, a) => V::Sh { r: rm as u8, kind: Shift::Asr, amt: if a == 0 { 32 } else { a as u8 }, w: 32 },
            _ => return un("a32 rotate or rrx operand"),
        }
    };
    let a = reg(rn, pc);
    let setf = if s { Setf::Yes } else { Setf::No };
    let alu = |rd: Option<u8>, op: Alu, a: V, b: V, setf: Setf| Op::Alu { rd, op, a, b, w: 32, setf };
    let compare = (0x8..=0xB).contains(&opcode);
    if rd == 15 && !compare {
        return un("a32 data processing writing pc");
    }
    let writes = if compare { None } else { dst(rd) };
    match opcode {
        0x0 => alu(writes, Alu::And, a, op2, setf),
        0x1 => alu(writes, Alu::Eor, a, op2, setf),
        0x2 => alu(writes, Alu::Sub, a, op2, setf),
        0x3 => alu(writes, Alu::Sub, op2, a, setf),
        0x4 => alu(writes, Alu::Add, a, op2, setf),
        0x8..=0xB if !s => un("a32 miscellaneous (mrs, msr, hints)"),
        0x8 => alu(None, Alu::And, a, op2, Setf::Yes),
        0x9 => alu(None, Alu::Eor, a, op2, Setf::Yes),
        0xA => alu(None, Alu::Sub, a, op2, Setf::Yes),
        0xB => alu(None, Alu::Add, a, op2, Setf::Yes),
        0xC => alu(writes, Alu::Orr, a, op2, setf),
        0xD => alu(writes, Alu::Orr, V::K(0), op2, setf),
        0xE | 0xF => match op2 {
            V::K(k) => {
                let k = !k & 0xFFFF_FFFF;
                if opcode == 0xE {
                    alu(writes, Alu::And, a, V::K(k), setf)
                } else {
                    alu(writes, Alu::Orr, V::K(0), V::K(k), setf)
                }
            }
            _ => un("a32 bic or mvn with a register operand"),
        },
        _ => un("a32 add/sub with carry (adc, sbc, rsc)"),
    }
}

fn load_store(w: u32, pc: u64) -> Op {
    if bits(w, 24, 24) != 1 || bits(w, 21, 21) != 0 {
        return un("a32 load/store post-indexed or writeback form");
    }
    let rt = bits(w, 15, 12);
    if rt == 15 {
        return un("a32 load/store into pc");
    }
    let rn = bits(w, 19, 16);
    let imm = bits(w, 11, 0) as i64;
    let off = if bit(w, 23) { imm } else { -imm };
    let size = if bit(w, 22) { 1 } else { 4 };
    let (base, off) = if rn == 15 {
        let anchor = (pc.wrapping_add(8)) & !3;
        (V::K(anchor.wrapping_add_signed(off)), 0)
    } else {
        (V::R(rn as u8), off)
    };
    let literal = rn == 15;
    if bit(w, 20) {
        Op::Load { rt: rt as u8, base, off, size, sext: false, literal }
    } else {
        Op::Store { src: V::R(rt as u8), base, off, size }
    }
}

/// LDRH, LDRSH, LDRSB, STRH with an immediate offset.
fn halfword(w: u32) -> Op {
    if !bit(w, 24) || bit(w, 21) || !bit(w, 22) {
        return un("a32 halfword form (register offset or post-indexed)");
    }
    let rn = bits(w, 19, 16);
    if rn == 15 {
        return un("a32 halfword literal");
    }
    let rt = bits(w, 15, 12) as u8;
    let imm = (bits(w, 11, 8) << 4 | bits(w, 3, 0)) as i64;
    let off = if bit(w, 23) { imm } else { -imm };
    let base = V::R(rn as u8);
    match (bits(w, 6, 5), bit(w, 20)) {
        (1, true) => Op::Load { rt, base, off, size: 2, sext: false, literal: false },
        (2, true) => Op::Load { rt, base, off, size: 1, sext: true, literal: false },
        (3, true) => Op::Load { rt, base, off, size: 2, sext: true, literal: false },
        (1, false) => Op::Store { src: V::R(rt), base, off, size: 2 },
        _ => un("a32 halfword form (ldrd, strd or invalid)"),
    }
}
