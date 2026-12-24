//! Thumb-2 (T32) decoder for the poll-oracle subset, shared by AArch32 Thumb state and the
//! M-profile (Darwin) stream. Conditions of IT-block instructions are not decoded here: the
//! slicer reads them from the ITSTATE bits of the record's xPSR/CPSR.
//!
//! `opcode` holds the instruction in memory order: the first halfword in bits 15:0.

use crate::ir::*;

fn un(why: &'static str) -> Ins {
    Ins::new(Op::Unsupported(why))
}

/// Value of a source register: r15 reads as the instruction address plus 4 (Thumb).
fn reg(r: u32, pc: u64) -> V {
    if r == 15 { V::K(pc.wrapping_add(4) & 0xFFFF_FFFF) } else { V::R(r as u8) }
}

/// Word-aligned PC value used by PC-relative loads and ADR.
fn align_pc(pc: u64) -> u64 {
    pc.wrapping_add(4) & !3
}

/// ThumbExpandImm of the 12-bit i:imm3:imm8 field.
fn expand_imm(imm12: u32) -> u64 {
    let b = imm12 & 0xFF;
    let v = match imm12 >> 8 {
        0 => b,
        1 => b << 16 | b,
        2 => b << 24 | b << 8,
        3 => b << 24 | b << 16 | b << 8 | b,
        _ => {
            let unrot = 0x80 | (imm12 & 0x7F);
            unrot.rotate_right(imm12 >> 7)
        }
    };
    v as u64
}

pub fn decode(opcode: u32, size: u8, pc: u64) -> Ins {
    let h1 = opcode & 0xFFFF;
    let h2 = opcode >> 16;
    if h1 >> 11 >= 0b11101 {
        if size != 4 {
            return un("t32 32-bit encoding recorded as 16-bit");
        }
        return Ins::new(wide(h1, h2, pc));
    }
    t16(h1, pc)
}

fn bit(h: u32, n: u32) -> bool {
    (h >> n) & 1 == 1
}

fn t16(h: u32, pc: u64) -> Ins {
    let op = match bits(h, 15, 13) {
        0b000 => {
            if bits(h, 12, 11) == 0b11 {
                add_sub_3(h)
            } else {
                shift_imm(h)
            }
        }
        0b001 => imm8_op(h),
        0b010 => {
            if bits(h, 15, 11) == 0b01001 {
                let target = align_pc(pc).wrapping_add((bits(h, 7, 0) as u64) << 2);
                Op::Load { rt: bits(h, 10, 8) as u8, base: V::K(target), off: 0, size: 4, sext: false, literal: true }
            } else if bits(h, 15, 10) == 0b010000 {
                dp_reg(h)
            } else if bits(h, 15, 10) == 0b010001 {
                special(h, pc)
            } else {
                Op::Unsupported("t32 register-offset load/store")
            }
        }
        0b011 => {
            let imm = (bits(h, 10, 6) as u64) << 2;
            let (size, load) = match bits(h, 15, 11) {
                0b01100 => (4, false),
                0b01101 => (4, true),
                0b01110 => (1, false),
                _ => (1, true),
            };
            let imm = if size == 1 { imm >> 2 } else { imm };
            ls_imm(bits(h, 2, 0) as u8, bits(h, 5, 3) as u8, imm, size, load)
        }
        0b100 => {
            let (size, load, imm) = match bits(h, 15, 11) {
                0b10000 => (2, false, (bits(h, 10, 6) as u64) << 1),
                0b10001 => (2, true, (bits(h, 10, 6) as u64) << 1),
                0b10010 => (4, false, (bits(h, 7, 0) as u64) << 2),
                _ => (4, true, (bits(h, 7, 0) as u64) << 2),
            };
            let (rt, base) = if bits(h, 15, 11) >= 0b10010 {
                (bits(h, 10, 8) as u8, 13)
            } else {
                (bits(h, 2, 0) as u8, bits(h, 5, 3) as u8)
            };
            ls_imm(rt, base, imm, size, load)
        }
        0b101 => {
            if bits(h, 15, 12) == 0b1010 {
                if bits(h, 11, 11) == 0 {
                    let val = align_pc(pc).wrapping_add((bits(h, 7, 0) as u64) << 2);
                    Op::Const { rd: bits(h, 10, 8) as u8, val }
                } else {
                    Op::Alu {
                        rd: Some(bits(h, 10, 8) as u8),
                        op: Alu::Add,
                        a: V::R(13),
                        b: V::K((bits(h, 7, 0) as u64) << 2),
                        w: 32,
                        setf: Setf::No,
                    }
                }
            } else {
                misc(h, pc)
            }
        }
        0b110 => {
            if bits(h, 15, 12) == 0b1101 && bits(h, 11, 8) < 14 {
                return cond_branch(h, pc);
            }
            Op::Unsupported("t32 ldm/stm, udf or svc")
        }
        _ => {
            if bits(h, 15, 11) == 0b11100 {
                let off = sext(bits(h, 10, 0) as u64, 11) << 1;
                Op::Br { target: pc.wrapping_add(4).wrapping_add(off), link: false }
            } else {
                Op::Unsupported("t32 instruction outside the subset")
            }
        }
    };
    Ins::new(op)
}

fn ls_imm(rt: u8, base: u8, off: u64, size: u8, load: bool) -> Op {
    let (base, off) = (V::R(base), off as i64);
    if load {
        Op::Load { rt, base, off, size, sext: false, literal: false }
    } else {
        Op::Store { src: V::R(rt), base, off, size }
    }
}

fn cond_branch(h: u32, pc: u64) -> Ins {
    let target = pc.wrapping_add(4).wrapping_add(sext(bits(h, 7, 0) as u64, 8) << 1);
    Ins { op: Op::Br { target, link: false }, cond: Some(bits(h, 11, 8) as u8) }
}

fn add_sub_3(h: u32) -> Op {
    let rd = Some(bits(h, 2, 0) as u8);
    let imm_form = bit(h, 10);
    let b = if imm_form { V::K(bits(h, 8, 6) as u64) } else { V::R(bits(h, 8, 6) as u8) };
    let op = if bit(h, 9) { Alu::Sub } else { Alu::Add };
    Op::Alu { rd, op, a: V::R(bits(h, 5, 3) as u8), b, w: 32, setf: Setf::OutsideIt }
}

fn shift_imm(h: u32) -> Op {
    let rd = Some(bits(h, 2, 0) as u8);
    let rm = bits(h, 5, 3) as u8;
    let amt5 = bits(h, 10, 6);
    let (kind, amt) = match bits(h, 12, 11) {
        0 if amt5 == 0 => return Op::Alu { rd, op: Alu::Orr, a: V::K(0), b: V::R(rm), w: 32, setf: Setf::OutsideIt },
        0 => (Shift::Lsl, amt5),
        1 => (Shift::Lsr, if amt5 == 0 { 32 } else { amt5 }),
        _ => (Shift::Asr, if amt5 == 0 { 32 } else { amt5 }),
    };
    let b = V::Sh { r: rm, kind, amt: amt as u8, w: 32 };
    Op::Alu { rd, op: Alu::Orr, a: V::K(0), b, w: 32, setf: Setf::OutsideIt }
}

fn imm8_op(h: u32) -> Op {
    let rd = bits(h, 10, 8) as u8;
    let k = V::K(bits(h, 7, 0) as u64);
    match bits(h, 12, 11) {
        0 => Op::Alu { rd: Some(rd), op: Alu::Orr, a: V::K(0), b: k, w: 32, setf: Setf::OutsideIt },
        1 => Op::Alu { rd: None, op: Alu::Sub, a: V::R(rd), b: k, w: 32, setf: Setf::Yes },
        2 => Op::Alu { rd: Some(rd), op: Alu::Add, a: V::R(rd), b: k, w: 32, setf: Setf::OutsideIt },
        _ => Op::Alu { rd: Some(rd), op: Alu::Sub, a: V::R(rd), b: k, w: 32, setf: Setf::OutsideIt },
    }
}

fn dp_reg(h: u32) -> Op {
    let rdn = Some(bits(h, 2, 0) as u8);
    let (a, b) = (V::R(bits(h, 2, 0) as u8), V::R(bits(h, 5, 3) as u8));
    let alu = |rd: Option<u8>, op: Alu, a: V, b: V, setf: Setf| Op::Alu { rd, op, a, b, w: 32, setf };
    match bits(h, 9, 6) {
        0x0 => alu(rdn, Alu::And, a, b, Setf::OutsideIt),
        0x1 => alu(rdn, Alu::Eor, a, b, Setf::OutsideIt),
        0x2 => alu(rdn, Alu::Lsl, a, b, Setf::OutsideIt),
        0x3 => alu(rdn, Alu::Lsr, a, b, Setf::OutsideIt),
        0x4 => alu(rdn, Alu::Asr, a, b, Setf::OutsideIt),
        0x8 => alu(None, Alu::And, a, b, Setf::Yes),
        0x9 => alu(rdn, Alu::Sub, V::K(0), b, Setf::OutsideIt),
        0xA => alu(None, Alu::Sub, a, b, Setf::Yes),
        0xB => alu(None, Alu::Add, a, b, Setf::Yes),
        0xC => alu(rdn, Alu::Orr, a, b, Setf::OutsideIt),
        _ => Op::Unsupported("t32 16-bit data processing (adc, sbc, ror, mul, bic, mvn)"),
    }
}

fn special(h: u32, pc: u64) -> Op {
    let dn = bit(h, 7) as u32 * 8 + bits(h, 2, 0);
    let rm = bits(h, 6, 3);
    let rd = dn as u8;
    match bits(h, 9, 8) {
        0 if dn != 15 => Op::Alu { rd: Some(rd), op: Alu::Add, a: V::R(rd), b: reg(rm, pc), w: 32, setf: Setf::No },
        1 => Op::Alu { rd: None, op: Alu::Sub, a: V::R(rd), b: reg(rm, pc), w: 32, setf: Setf::Yes },
        2 if dn != 15 => Op::Alu { rd: Some(rd), op: Alu::Orr, a: V::K(0), b: reg(rm, pc), w: 32, setf: Setf::No },
        3 if rm != 15 => Op::BrReg { rn: V::R(rm as u8), link: bit(h, 7) },
        _ => Op::Unsupported("t32 high-register form writing pc or branching to pc"),
    }
}

fn misc(h: u32, pc: u64) -> Op {
    if h & 0xF500 == 0xB100 {
        let imm = (bit(h, 9) as u64) << 6 | (bits(h, 7, 3) as u64) << 1;
        return Op::Cbr {
            rn: V::R(bits(h, 2, 0) as u8),
            nz: bit(h, 11),
            target: pc.wrapping_add(4).wrapping_add(imm),
            w: 32,
        };
    }
    if h & 0xFF00 == 0xBF00 && h & 0xF != 0 {
        return Op::Nop; // IT (the conditions come from the trace)
    }
    if h & 0xFF0F == 0xBF00 {
        return match bits(h, 7, 4) {
            2 | 3 => Op::Wait, // WFE, WFI
            _ => Op::Nop,      // NOP, YIELD, SEV
        };
    }
    Op::Unsupported("t32 push, pop or miscellaneous")
}

fn wide(h1: u32, h2: u32, pc: u64) -> Op {
    match h1 {
        0xF3AF if h2 & 0xFF00 == 0x8000 => {
            return match h2 & 0xFF {
                2 | 3 => Op::Wait,
                _ => Op::Nop,
            }
        }
        0xF3BF if h2 & 0xFF00 == 0x8F00 => return Op::Nop, // DSB, DMB, ISB
        _ => {}
    }
    // PC-relative LDR (literal) forms: rn = 15 with U in bit 7.
    if h1 & 0xFF7F == 0xF85F {
        let rt = bits(h2, 15, 12) as u8;
        let imm = (h2 & 0xFFF) as u64;
        let addr = if bit(h1, 7) { align_pc(pc).wrapping_add(imm) } else { align_pc(pc).wrapping_sub(imm) };
        if rt == 15 {
            return Op::Unsupported("t32 literal load into pc");
        }
        return Op::Load { rt, base: V::K(addr), off: 0, size: 4, sext: false, literal: true };
    }
    match h1 & 0xFFF0 {
        0xF8D0 | 0xF8B0 | 0xF890 | 0xF8C0 | 0xF8A0 | 0xF880 => {
            let rn = h1 & 0xF;
            let rt = bits(h2, 15, 12) as u8;
            if rn == 15 || rt == 15 {
                return Op::Unsupported("t32 load/store (pc base or pc register)");
            }
            let (base, off) = (V::R(rn as u8), (h2 & 0xFFF) as i64);
            return match h1 & 0xFFF0 {
                0xF8D0 => Op::Load { rt, base, off, size: 4, sext: false, literal: false },
                0xF8B0 => Op::Load { rt, base, off, size: 2, sext: false, literal: false },
                0xF890 => Op::Load { rt, base, off, size: 1, sext: false, literal: false },
                0xF8C0 => Op::Store { src: V::R(rt), base, off, size: 4 },
                0xF8A0 => Op::Store { src: V::R(rt), base, off, size: 2 },
                _ => Op::Store { src: V::R(rt), base, off, size: 1 },
            };
        }
        _ => {}
    }
    if h1 & 0xFA00 == 0xF000 && h2 & 0x8000 == 0 {
        return dp_mod_imm(h1, h2, pc);
    }
    if h1 & 0xFBF0 == 0xF240 || h1 & 0xFBF0 == 0xF2C0 {
        let imm16 = bits(h1, 3, 0) << 12 | bits(h1, 10, 10) << 11 | bits(h2, 14, 12) << 8 | bits(h2, 7, 0);
        let rd = bits(h2, 11, 8) as u8;
        return if h1 & 0xFBF0 == 0xF240 {
            Op::Alu { rd: Some(rd), op: Alu::Orr, a: V::K(0), b: V::K(imm16 as u64), w: 32, setf: Setf::No }
        } else {
            Op::Movk { rd, val: (imm16 as u64) << 16, mask: 0xFFFF_0000 }
        };
    }
    if h1 & 0xFE00 == 0xEA00 && h2 & 0x8000 == 0 {
        return dp_shifted(h1, h2, pc);
    }
    if matches!(h1 & 0xFFF0, 0xF340 | 0xF3C0 | 0xF360) {
        return bitfield(h1, h2);
    }
    if h1 & 0xF800 == 0xF000 && h2 & 0x8000 == 0x8000 {
        return wide_branch(h1, h2, pc);
    }
    Op::Unsupported("t32 32-bit instruction outside the subset")
}

fn dp_mod_imm(h1: u32, h2: u32, pc: u64) -> Op {
    let op = bits(h1, 8, 5);
    let s = bit(h1, 4);
    let rn = bits(h1, 3, 0);
    let rd = bits(h2, 11, 8);
    let k = expand_imm(bits(h1, 10, 10) << 11 | bits(h2, 14, 12) << 8 | bits(h2, 7, 0));
    let a = reg(rn, pc);
    let rd_opt = |compare: bool| if compare { None } else { Some(rd as u8) };
    let alu = |rd: Option<u8>, op: Alu, a: V, b: V, setf: Setf| Op::Alu { rd, op, a, b, w: 32, setf };
    let setf = if s { Setf::Yes } else { Setf::No };
    match op {
        0x0 if rd == 15 && s => alu(None, Alu::And, a, V::K(k), Setf::Yes),
        0x0 => alu(rd_opt(false), Alu::And, a, V::K(k), setf),
        0x1 => alu(rd_opt(false), Alu::And, a, V::K(!k & 0xFFFF_FFFF), setf),
        0x2 if rn == 15 => alu(rd_opt(false), Alu::Orr, V::K(0), V::K(k), setf),
        0x2 => alu(rd_opt(false), Alu::Orr, a, V::K(k), setf),
        0x3 if rn == 15 => alu(rd_opt(false), Alu::Orr, V::K(0), V::K(!k & 0xFFFF_FFFF), setf),
        0x3 => alu(rd_opt(false), Alu::Orr, a, V::K(!k & 0xFFFF_FFFF), setf),
        0x4 if rd == 15 && s => alu(None, Alu::Eor, a, V::K(k), Setf::Yes),
        0x4 => alu(rd_opt(false), Alu::Eor, a, V::K(k), setf),
        0x8 if rd == 15 && s => alu(None, Alu::Add, a, V::K(k), Setf::Yes),
        0x8 => alu(rd_opt(false), Alu::Add, a, V::K(k), setf),
        0xD if rd == 15 && s => alu(None, Alu::Sub, a, V::K(k), Setf::Yes),
        0xD => alu(rd_opt(false), Alu::Sub, a, V::K(k), setf),
        0xE => alu(rd_opt(false), Alu::Sub, V::K(k), a, setf),
        _ => Op::Unsupported("t32 modified-immediate adc, sbc or other form"),
    }
}

fn dp_shifted(h1: u32, h2: u32, pc: u64) -> Op {
    let op = bits(h1, 8, 5);
    let s = bit(h1, 4);
    let rn = bits(h1, 3, 0);
    let rd = bits(h2, 11, 8);
    let rm = bits(h2, 3, 0);
    if rm == 15 {
        return Op::Unsupported("t32 shifted register r15");
    }
    let imm5 = bits(h2, 14, 12) << 2 | bits(h2, 7, 6);
    let b = match (bits(h2, 5, 4), imm5) {
        (0, 0) => V::R(rm as u8),
        (0, a) => V::Sh { r: rm as u8, kind: Shift::Lsl, amt: a as u8, w: 32 },
        (1, a) => V::Sh { r: rm as u8, kind: Shift::Lsr, amt: if a == 0 { 32 } else { a as u8 }, w: 32 },
        (2, a) => V::Sh { r: rm as u8, kind: Shift::Asr, amt: if a == 0 { 32 } else { a as u8 }, w: 32 },
        _ => return Op::Unsupported("t32 rotate or rrx operand"),
    };
    let a = reg(rn, pc);
    let setf = if s { Setf::Yes } else { Setf::No };
    let alu = |rd: Option<u8>, op: Alu, a: V, b: V, setf: Setf| Op::Alu { rd, op, a, b, w: 32, setf };
    match op {
        0x0 if rd == 15 && s => alu(None, Alu::And, a, b, Setf::Yes),
        0x0 => alu(Some(rd as u8), Alu::And, a, b, setf),
        0x2 if rn == 15 => alu(Some(rd as u8), Alu::Orr, V::K(0), b, setf),
        0x2 => alu(Some(rd as u8), Alu::Orr, a, b, setf),
        0x4 if rd == 15 && s => alu(None, Alu::Eor, a, b, Setf::Yes),
        0x4 => alu(Some(rd as u8), Alu::Eor, a, b, setf),
        0x8 if rd == 15 && s => alu(None, Alu::Add, a, b, Setf::Yes),
        0x8 => alu(Some(rd as u8), Alu::Add, a, b, setf),
        0xD if rd == 15 && s => alu(None, Alu::Sub, a, b, Setf::Yes),
        0xD => alu(Some(rd as u8), Alu::Sub, a, b, setf),
        0xE => alu(Some(rd as u8), Alu::Sub, b, a, setf),
        _ => Op::Unsupported("t32 shifted register bic, orn, adc or sbc"),
    }
}

/// SBFX, UBFX, BFI and BFC.
fn bitfield(h1: u32, h2: u32) -> Op {
    let rn = h1 & 0xF;
    let rd = bits(h2, 11, 8);
    let lsb = bits(h2, 14, 12) << 2 | bits(h2, 7, 6);
    let low5 = bits(h2, 4, 0);
    if rd == 15 {
        return Op::Unsupported("t32 bitfield writing pc");
    }
    let rd = rd as u8;
    match h1 & 0xFFF0 {
        0xF340 | 0xF3C0 if lsb + low5 > 31 => Op::Unsupported("t32 bit extract past bit 31"),
        0xF340 => Op::Bits {
            rd: Some(rd),
            src: V::R(rn as u8),
            dst: V::K(0),
            kind: Bf::Sbfm,
            immr: lsb as u8,
            imms: (lsb + low5) as u8,
            w: 32,
        },
        0xF3C0 => Op::Bits {
            rd: Some(rd),
            src: V::R(rn as u8),
            dst: V::K(0),
            kind: Bf::Ubfm,
            immr: lsb as u8,
            imms: (lsb + low5) as u8,
            w: 32,
        },
        _ => {
            // BFI (rn != 15) and BFC (rn == 15): msb in the low five bits of the second halfword.
            if low5 < lsb {
                return Op::Unsupported("t32 bfi with msb below lsb");
            }
            let src = if rn == 15 { V::K(0) } else { V::R(rn as u8) };
            Op::Bits {
                rd: Some(rd),
                src,
                dst: V::R(rd),
                kind: Bf::Bfm,
                immr: ((32 - lsb) & 31) as u8,
                imms: (low5 - lsb) as u8,
                w: 32,
            }
        }
    }
}

/// B<c>.W (T3), B.W (T4) and BL (T1).
fn wide_branch(h1: u32, h2: u32, pc: u64) -> Op {
    let s = bit(h1, 10) as u64;
    let (j1, j2) = (bit(h2, 13) as u64, bit(h2, 11) as u64);
    let base = pc.wrapping_add(4);
    match (bit(h2, 12), bit(h2, 14)) {
        (false, false) => {
            let cc = bits(h1, 9, 6);
            if cc >= 14 {
                return Op::Unsupported("t32 conditional branch with cc 14 or 15");
            }
            let imm = s << 20 | j2 << 19 | j1 << 18 | (bits(h1, 5, 0) as u64) << 12 | (bits(h2, 10, 0) as u64) << 1;
            Op::Br { target: base.wrapping_add(sext(imm, 21)), link: false }
        }
        (true, link14) => {
            let (i1, i2) = (1 ^ (j1 ^ s), 1 ^ (j2 ^ s));
            let imm = s << 24 | i1 << 23 | i2 << 22 | (bits(h1, 9, 0) as u64) << 12 | (bits(h2, 10, 0) as u64) << 1;
            Op::Br { target: base.wrapping_add(sext(imm, 25)), link: link14 }
        }
        _ => Op::Unsupported("t32 undefined branch encoding"),
    }
}
