//! AArch64 decoder for the poll-oracle subset: loads and stores (unsigned offset, literal),
//! logical and add/sub (immediate and shifted register), moves, bitfields, csel/cset, ccmp/ccmn,
//! branches (b, bl, b.cond, cbz/cbnz, tbz/tbnz, br/blr/ret), adr/adrp, wfi/wfe, barriers, and the
//! generic-timer reads. Anything else is `Op::Unsupported`.

use crate::ir::*;

/// Zero register (31) reads as 0 in data operands.
fn zr(r: u32) -> V {
    if r == 31 { V::K(0) } else { V::R(r as u8) }
}

/// Destination: 31 discards the result (the zero register).
fn dst(r: u32) -> Option<u8> {
    if r == 31 { None } else { Some(r as u8) }
}

fn shifted(rm: u32, kind: u32, amt: u32, w: u8) -> Option<V> {
    if rm == 31 {
        return Some(V::K(0));
    }
    if amt == 0 {
        return Some(V::R(rm as u8));
    }
    if amt >= w as u32 {
        return None;
    }
    let kind = match kind {
        0 => Shift::Lsl,
        1 => Shift::Lsr,
        2 => Shift::Asr,
        _ => return None,
    };
    Some(V::Sh { r: rm as u8, kind, amt: amt as u8, w })
}

/// Rotate the low `e` bits of `x` right by `r`.
fn ror_e(x: u64, r: u32, e: u32) -> u64 {
    let m = mask(e as u8);
    if r == 0 {
        x & m
    } else {
        ((x >> r) | (x << (e - r))) & m
    }
}

/// DecodeBitMasks of the logical-immediate encoding, for a `dsz`-bit operation.
pub fn decode_bitmask(n: u32, imms: u32, immr: u32, dsz: u32) -> Option<u64> {
    let v = (n << 6) | (!imms & 0x3F);
    if v == 0 {
        return None;
    }
    let len = 31 - v.leading_zeros();
    if len < 1 {
        return None;
    }
    let esize = 1u32 << len;
    let levels = (1u32 << len) - 1;
    let (s, r) = (imms & levels, immr & levels);
    if s == levels {
        return None;
    }
    let mut x = ror_e(mask((s + 1) as u8), r, esize);
    let mut e = esize;
    while e < 64 {
        x |= x << e;
        e *= 2;
    }
    Some(x & mask(dsz as u8))
}

fn un(why: &'static str) -> Ins {
    Ins::new(Op::Unsupported(why))
}

pub fn decode(w: u32, pc: u64) -> Ins {
    match w {
        0xD503_207F | 0xD503_205F => return Ins::new(Op::Wait), // WFI, WFE
        0xD503_201F => return Ins::new(Op::Nop),               // NOP
        _ => {}
    }
    if w & 0xFFFF_F01F == 0xD503_301F && matches!(bits(w, 7, 5), 4..=6) {
        return Ins::new(Op::Nop); // DSB, DMB, ISB
    }
    if w & 0xFFF0_0000 == 0xD530_0000 {
        let rt = bits(w, 4, 0) as u8;
        return match w & !0x1F {
            0xD53B_E020 => Ins::new(Op::Timer { rd: rt, virt: false }), // CNTPCT_EL0
            0xD53B_E040 => Ins::new(Op::Timer { rd: rt, virt: true }),  // CNTVCT_EL0
            _ => un("mrs (not a timer counter)"),
        };
    }
    if w & 0xFFFF_FC1F == 0xD61F_0000 {
        return Ins::new(Op::BrReg { rn: V::R(bits(w, 9, 5) as u8), link: false }); // BR
    }
    if w & 0xFFFF_FC1F == 0xD63F_0000 {
        return Ins::new(Op::BrReg { rn: V::R(bits(w, 9, 5) as u8), link: true }); // BLR
    }
    if w & 0xFFFF_FC1F == 0xD65F_0000 {
        return Ins::new(Op::BrReg { rn: V::R(bits(w, 9, 5) as u8), link: false }); // RET
    }
    match bits(w, 31, 26) {
        0b000101 => return Ins::new(Op::Br { target: pc.wrapping_add(sext(bits(w, 25, 0) as u64, 26) << 2), link: false }),
        0b100101 => return Ins::new(Op::Br { target: pc.wrapping_add(sext(bits(w, 25, 0) as u64, 26) << 2), link: true }),
        _ => {}
    }
    if bits(w, 31, 24) == 0x54 && bits(w, 4, 4) == 0 {
        let cc = bits(w, 3, 0) as u8;
        let target = pc.wrapping_add(sext(bits(w, 23, 5) as u64, 19) << 2);
        let cond = if cc >= 14 { None } else { Some(cc) };
        return Ins { op: Op::Br { target, link: false }, cond };
    }
    if bits(w, 30, 25) == 0b011010 {
        let sf = bits(w, 31, 31) == 1;
        let target = pc.wrapping_add(sext(bits(w, 23, 5) as u64, 19) << 2);
        let op = Op::Cbr { rn: zr(bits(w, 4, 0)), nz: bits(w, 24, 24) == 1, target, w: if sf { 64 } else { 32 } };
        return Ins::new(op);
    }
    if bits(w, 30, 25) == 0b011011 {
        let bit = (bits(w, 31, 31) << 5 | bits(w, 23, 19)) as u8;
        let target = pc.wrapping_add(sext(bits(w, 18, 5) as u64, 14) << 2);
        let op = Op::Tbr { rn: zr(bits(w, 4, 0)), bit, nz: bits(w, 24, 24) == 1, target };
        return Ins::new(op);
    }
    match bits(w, 28, 23) {
        0b100000 | 0b100001 => return pc_rel(w, pc),
        0b100010 => return add_sub_imm(w),
        0b100100 => return logical_imm(w),
        0b100101 => return move_wide(w),
        0b100110 => return bitfield(w),
        _ => {}
    }
    match bits(w, 28, 24) {
        0b01010 => return logical_shifted(w),
        0b01011 if bits(w, 21, 21) == 0 => return add_sub_shifted(w),
        0b11010 => return cond_select_compare(w),
        _ => {}
    }
    if bits(w, 29, 27) == 0b111 && bits(w, 26, 26) == 0 && bits(w, 25, 24) == 0b01 {
        return load_store_uimm(w);
    }
    if bits(w, 29, 27) == 0b011 && bits(w, 26, 24) == 0 {
        return load_literal(w, pc);
    }
    un("a64 instruction outside the poll-oracle subset")
}

fn pc_rel(w: u32, pc: u64) -> Ins {
    let rd = bits(w, 4, 0);
    let imm = sext((bits(w, 23, 5) << 2 | bits(w, 30, 29)) as u64, 21);
    let val = if bits(w, 31, 31) == 0 {
        pc.wrapping_add(imm)
    } else {
        (pc & !0xFFF).wrapping_add(imm << 12)
    };
    if rd == 31 {
        return Ins::new(Op::Nop);
    }
    Ins::new(Op::Const { rd: rd as u8, val })
}

fn add_sub_imm(w: u32) -> Ins {
    let sf = bits(w, 31, 31) == 1;
    let (sub, s) = (bits(w, 30, 30) == 1, bits(w, 29, 29) == 1);
    let imm = (bits(w, 21, 10) as u64) << if bits(w, 22, 22) == 1 { 12 } else { 0 };
    let rd = bits(w, 4, 0);
    let rd_out = if rd == 31 && s { None } else { Some(rd as u8) };
    let op = if sub { Alu::Sub } else { Alu::Add };
    let setf = if s { Setf::Yes } else { Setf::No };
    let width = if sf { 64 } else { 32 };
    // Rn = 31 is SP for this form.
    Ins::new(Op::Alu { rd: rd_out, op, a: V::R(bits(w, 9, 5) as u8), b: V::K(imm), w: width, setf })
}

fn logical_imm(w: u32) -> Ins {
    let sf = bits(w, 31, 31);
    let opc = bits(w, 30, 29);
    let n = bits(w, 22, 22);
    if sf == 0 && n == 1 {
        return un("a64 logical immediate (invalid width)");
    }
    let dsz = if sf == 1 { 64 } else { 32 };
    let Some(imm) = decode_bitmask(n, bits(w, 15, 10), bits(w, 21, 16), dsz) else {
        return un("a64 logical immediate (reserved)");
    };
    let rd = bits(w, 4, 0);
    let (op, setf, rd_out) = match opc {
        0 => (Alu::And, Setf::No, Some(rd as u8)),
        1 => (Alu::Orr, Setf::No, Some(rd as u8)),
        2 => (Alu::Eor, Setf::No, Some(rd as u8)),
        _ => (Alu::And, Setf::Yes, dst(rd)),
    };
    Ins::new(Op::Alu { rd: rd_out, op, a: zr(bits(w, 9, 5)), b: V::K(imm), w: dsz as u8, setf })
}

fn move_wide(w: u32) -> Ins {
    let sf = bits(w, 31, 31) == 1;
    let opc = bits(w, 30, 29);
    let hw = bits(w, 22, 21);
    let rd = bits(w, 4, 0);
    if opc == 1 || (!sf && hw > 1) {
        return un("a64 move wide (invalid)");
    }
    let width = if sf { 64 } else { 32 };
    let imm = (bits(w, 20, 5) as u64) << (hw * 16);
    match opc {
        0 => {
            let val = !imm & mask(width);
            Ins::new(Op::Alu { rd: dst(rd), op: Alu::Orr, a: V::K(0), b: V::K(val), w: width, setf: Setf::No })
        }
        2 => Ins::new(Op::Alu { rd: dst(rd), op: Alu::Orr, a: V::K(0), b: V::K(imm), w: width, setf: Setf::No }),
        _ if rd == 31 => un("a64 movk on sp/zr"),
        _ => Ins::new(Op::Movk { rd: rd as u8, val: imm, mask: 0xFFFF << (hw * 16) }),
    }
}

fn bitfield(w: u32) -> Ins {
    let sf = bits(w, 31, 31);
    let opc = bits(w, 30, 29);
    let width: u32 = if sf == 1 { 64 } else { 32 };
    if opc == 3 || bits(w, 22, 22) != sf || bits(w, 21, 16) >= width || bits(w, 15, 10) >= width {
        return un("a64 bitfield (invalid)");
    }
    let width = width as u8;
    let kind = match opc {
        0 => Bf::Sbfm,
        1 => Bf::Bfm,
        _ => Bf::Ubfm,
    };
    let rd = bits(w, 4, 0);
    let dst_v = if kind == Bf::Bfm { zr(rd) } else { V::K(0) };
    Ins::new(Op::Bits {
        rd: dst(rd),
        src: zr(bits(w, 9, 5)),
        dst: dst_v,
        kind,
        immr: bits(w, 21, 16) as u8,
        imms: bits(w, 15, 10) as u8,
        w: width,
    })
}

fn logical_shifted(w: u32) -> Ins {
    let sf = bits(w, 31, 31) == 1;
    let width = if sf { 64 } else { 32 };
    let (opc, n) = (bits(w, 30, 29), bits(w, 21, 21));
    if n == 1 {
        return un("a64 logical shifted register with invert (bic/orn/eon)");
    }
    let Some(b) = shifted(bits(w, 20, 16), bits(w, 23, 22), bits(w, 15, 10), width) else {
        return un("a64 shifted register (rotate or out of range)");
    };
    let rd = bits(w, 4, 0);
    let (op, setf, rd_out) = match opc {
        0 => (Alu::And, Setf::No, dst(rd)),
        1 => (Alu::Orr, Setf::No, dst(rd)),
        2 => (Alu::Eor, Setf::No, dst(rd)),
        _ => (Alu::And, Setf::Yes, dst(rd)),
    };
    Ins::new(Op::Alu { rd: rd_out, op, a: zr(bits(w, 9, 5)), b, w: width, setf })
}

fn add_sub_shifted(w: u32) -> Ins {
    let sf = bits(w, 31, 31) == 1;
    let width = if sf { 64 } else { 32 };
    let Some(b) = shifted(bits(w, 20, 16), bits(w, 23, 22), bits(w, 15, 10), width) else {
        return un("a64 add/sub shifted register (rotate or out of range)");
    };
    let s = bits(w, 29, 29) == 1;
    let op = if bits(w, 30, 30) == 1 { Alu::Sub } else { Alu::Add };
    let setf = if s { Setf::Yes } else { Setf::No };
    Ins::new(Op::Alu { rd: dst(bits(w, 4, 0)), op, a: zr(bits(w, 9, 5)), b, w: width, setf })
}

fn cond_select_compare(w: u32) -> Ins {
    let sf = bits(w, 31, 31) == 1;
    let width = if sf { 64 } else { 32 };
    let s = bits(w, 29, 29);
    let cc = bits(w, 15, 12) as u8;
    if bits(w, 28, 21) == 0b1101_0100 && s == 0 {
        let op2 = bits(w, 11, 10);
        if bits(w, 30, 30) != 0 || op2 > 1 {
            return un("a64 conditional select (not csel/csinc)");
        }
        return Ins::new(Op::Csel {
            rd: dst(bits(w, 4, 0)),
            t: zr(bits(w, 9, 5)),
            f: zr(bits(w, 20, 16)),
            inc: op2 == 1,
            cc,
            w: width,
        });
    }
    if bits(w, 28, 21) == 0b1101_0010 && s == 1 && bits(w, 10, 10) == 0 && bits(w, 4, 4) == 0 {
        let b = if bits(w, 11, 11) == 1 { V::K(bits(w, 20, 16) as u64) } else { zr(bits(w, 20, 16)) };
        return Ins::new(Op::Ccmp {
            a: zr(bits(w, 9, 5)),
            b,
            cc,
            nzcv: bits(w, 3, 0) as u8,
            sub: bits(w, 30, 30) == 1,
            w: width,
        });
    }
    un("a64 conditional select or compare (other form)")
}

fn load_store_uimm(w: u32) -> Ins {
    let size = bits(w, 31, 30) as u8;
    let opc = bits(w, 23, 22);
    let rn = bits(w, 9, 5) as u8;
    let rt = bits(w, 4, 0);
    let off = (bits(w, 21, 10) as i64) << size;
    let base = V::R(rn);
    match (opc, size) {
        (0, _) => Ins::new(Op::Store {
            src: zr(rt),
            base,
            off,
            size: 1 << size,
        }),
        (1, _) if rt != 31 => Ins::new(Op::Load {
            rt: rt as u8,
            base,
            off,
            size: 1 << size,
            sext: false,
            literal: false,
        }),
        (2, 2) if rt != 31 => Ins::new(Op::Load { rt: rt as u8, base, off, size: 4, sext: true, literal: false }),
        _ => un("a64 load/store (not the unsigned-offset word/byte/half form)"),
    }
}

fn load_literal(w: u32, pc: u64) -> Ins {
    let rt = bits(w, 4, 0);
    let target = pc.wrapping_add(sext(bits(w, 23, 5) as u64, 19) << 2);
    let (size, sext_) = match bits(w, 31, 30) {
        0 => (4, false),
        1 => (8, false),
        2 => (4, true),
        _ => return un("a64 prefetch or reserved literal load"),
    };
    if rt == 31 {
        return un("a64 literal load into zr");
    }
    Ins::new(Op::Load {
        rt: rt as u8,
        base: V::K(target),
        off: 0,
        size,
        sext: sext_,
        literal: true,
    })
}
