//! uxc-class-names: name table for `.uxc` scene IDs (E3500009).
//!
//! Usage: uxc-class-names --lib-dir <nflasha15_unpacked/lib> --out <names.json>
//!
//! Build: `cargo build --release --manifest-path tools/native/uxc-class-names/Cargo.toml`
//! Test:  `cargo test --manifest-path tools/native/uxc-class-names/Cargo.toml`
//!
//! Reads `libObj.so` and `viewUnified2.so` from an unpacked firmware `lib/` directory (static
//! only; nothing is executed) and writes the table that
//! `python -m tools.research.uxc_scene_decode --expand ... --names <json>` consumes:
//!
//! * **classes**: every `WidgetClassInfo(class_hash)` / `AnimationClassInfo(class_hash)` call is
//!   followed by `set*ConverterFactoryMethod(factory)`; the factory stores the converter vtable,
//!   whose typeinfo names the converter (`21ACT_IconIrisConverter` -> `ACT_IconIris`);
//! * **properties**: converter vtable slot 4 registers one `ux::wgtlay::Value` subclass per
//!   property; the ID is the `r1` literal of the call or a literal inside the value constructor;
//! * **layouts**: each `LG_<group>::Layout<NAME>` returns its group ID, layout ID and scene
//!   (`0x02xxxxxx`, resource `0x7e000000 | low 24 bits`) from vtable slots 2, 3 and 9.
//!
//! The Thumb-2 decoder covers only the encodings these reads need (literal loads, `add rd, pc`,
//! `ldr rt, [rn, rm]`, `bl`/`blx`/`b.w`, `pop {.., pc}`, `movs`/`movw` to r0); every other
//! halfword or word is skipped by its length. Exit 0: table written, 2: usage or input error.

use std::collections::{BTreeMap, BTreeSet, HashMap, HashSet};
use std::env;
use std::fs;
use std::path::{Path, PathBuf};
use std::process::ExitCode;

const R_ARM_RELATIVE: u32 = 23;
const SHT_REL: u32 = 9;
const PT_LOAD: u32 = 1;

fn rd16(d: &[u8], o: usize) -> Option<u16> {
    d.get(o..o + 2).map(|b| u16::from_le_bytes([b[0], b[1]]))
}
fn rd32(d: &[u8], o: usize) -> Option<u32> {
    d.get(o..o + 4).map(|b| u32::from_le_bytes([b[0], b[1], b[2], b[3]]))
}

// ----------------------------------------------------------------------------------------------
// ELF32 little-endian reader
// ----------------------------------------------------------------------------------------------

#[derive(Clone, Debug)]
enum Rel {
    /// R_ARM_RELATIVE: the addend word stored at the relocated address
    Relative(Option<u32>),
    /// symbol relocation: symbol name and value
    Sym(String, u32),
}

struct Section {
    name: String,
    kind: u32,
    addr: u32,
    offset: u32,
    size: u32,
    link: u32,
}

struct Image {
    data: Vec<u8>,
    segs: Vec<(u32, u32, u32)>,
    rel: HashMap<u32, Rel>,
    inv: HashMap<u32, Vec<u32>>,
    plt: HashMap<u32, String>,
    text: (u32, u32),
}

fn cstr_at(d: &[u8], o: usize) -> String {
    let end = d[o.min(d.len())..].iter().position(|&b| b == 0).map(|p| o + p).unwrap_or(d.len());
    String::from_utf8_lossy(&d[o.min(d.len())..end]).into_owned()
}

impl Image {
    fn load(path: &Path) -> Result<Image, String> {
        let data = fs::read(path).map_err(|e| format!("cannot read {}: {e}", path.display()))?;
        Image::parse(data).map_err(|e| format!("{}: {e}", path.display()))
    }

    fn parse(data: Vec<u8>) -> Result<Image, String> {
        if data.len() < 0x34 || &data[..4] != b"\x7fELF" || data[4] != 1 || data[5] != 1 {
            return Err("not a 32-bit little-endian ELF".into());
        }
        let h32 = |o| rd32(&data, o).unwrap_or(0) as usize;
        let h16 = |o| rd16(&data, o).unwrap_or(0) as usize;
        let (phoff, shoff) = (h32(0x1c), h32(0x20));
        let (phentsize, phnum, shentsize, shnum, shstrndx) = (h16(0x2a), h16(0x2c), h16(0x2e), h16(0x30), h16(0x32));
        let mut segs = Vec::new();
        for i in 0..phnum {
            let p = phoff + i * phentsize;
            if rd32(&data, p) == Some(PT_LOAD) {
                segs.push((rd32(&data, p + 8).unwrap_or(0), rd32(&data, p + 4).unwrap_or(0), rd32(&data, p + 16).unwrap_or(0)));
            }
        }
        let mut raw = Vec::new();
        for i in 0..shnum {
            let s = shoff + i * shentsize;
            let g = |o| rd32(&data, s + o).unwrap_or(0);
            raw.push((g(0), g(4), g(0xc), g(0x10), g(0x14), g(0x18)));
        }
        let strtab_off = raw.get(shstrndx).map(|r| r.3 as usize).unwrap_or(0);
        let sections: Vec<Section> = raw
            .iter()
            .map(|&(n, kind, addr, offset, size, link)| Section {
                name: cstr_at(&data, strtab_off + n as usize),
                kind,
                addr,
                offset,
                size,
                link,
            })
            .collect();
        let mut img = Image { data, segs, rel: HashMap::new(), inv: HashMap::new(), plt: HashMap::new(), text: (0, 0) };
        let sym = |img: &Image, symtab: &Section, idx: u32| -> (String, u32) {
            let s = symtab.offset as usize + idx as usize * 16;
            let strtab = &sections[symtab.link as usize];
            let name = cstr_at(&img.data, strtab.offset as usize + rd32(&img.data, s).unwrap_or(0) as usize);
            (name, rd32(&img.data, s + 4).unwrap_or(0))
        };
        // relocations, in section order then entry order (the inverse map keeps that order)
        let mut order: Vec<u32> = Vec::new();
        let mut plt_names: HashMap<u32, String> = HashMap::new();
        for sec in &sections {
            if sec.kind != SHT_REL {
                continue;
            }
            let symtab = &sections[sec.link as usize];
            for e in 0..(sec.size / 8) {
                let o = (sec.offset + e * 8) as usize;
                let (off, info) = (rd32(&img.data, o).unwrap_or(0), rd32(&img.data, o + 4).unwrap_or(0));
                let (kind, si) = (info & 0xff, info >> 8);
                let r = if kind == R_ARM_RELATIVE {
                    Some(Rel::Relative(img.word(off)))
                } else if si != 0 {
                    let (n, v) = sym(&img, symtab, si);
                    if sec.name == ".rel.plt" {
                        plt_names.insert(off, n.clone());
                    }
                    Some(Rel::Sym(n, v))
                } else {
                    None
                };
                if let Some(r) = r {
                    if img.rel.insert(off, r).is_none() {
                        order.push(off);
                    }
                }
            }
        }
        for off in order {
            if let Some(Rel::Relative(Some(v))) = img.rel.get(&off) {
                img.inv.entry(*v).or_default().push(off);
            }
        }
        if let Some(plt) = sections.iter().find(|s| s.name == ".plt") {
            let d = img.data.get(plt.offset as usize..(plt.offset + plt.size) as usize).unwrap_or(&[]).to_vec();
            img.plt = resolve_plt(&d, plt.addr, &plt_names);
        }
        if let Some(t) = sections.iter().find(|s| s.name == ".text") {
            img.text = (t.addr, t.size);
        }
        Ok(img)
    }

    fn v2o(&self, va: u32) -> Option<usize> {
        self.segs
            .iter()
            .find(|&&(v, _, sz)| v <= va && va < v.wrapping_add(sz))
            .map(|&(v, o, _)| (va - v + o) as usize)
    }
    fn word(&self, va: u32) -> Option<u32> {
        self.v2o(va).and_then(|o| rd32(&self.data, o))
    }
    fn cstr(&self, va: u32) -> Option<String> {
        self.v2o(va).map(|o| cstr_at(&self.data, o))
    }
    /// Relocated pointer value at `va` (RELATIVE addend or symbol value), if any.
    fn target(&self, va: u32) -> Option<u32> {
        match self.rel.get(&va)? {
            Rel::Relative(v) => *v,
            Rel::Sym(_, v) => (*v != 0).then_some(*v),
        }
    }
    fn typeinfo_name(&self, ti: u32) -> Option<String> {
        match self.rel.get(&ti) {
            Some(Rel::Sym(n, _)) if n.contains("class_type_info") => match self.rel.get(&ti.wrapping_add(4)) {
                Some(Rel::Relative(Some(p))) => self.cstr(*p),
                _ => None,
            },
            _ => None,
        }
    }
    /// Address point of the primary vtable whose typeinfo names `name`.
    fn vtable_of(&self, name: &str) -> Option<u32> {
        let mut pat = vec![0u8];
        pat.extend_from_slice(name.as_bytes());
        pat.push(0);
        let o = find(&self.data, &pat)?;
        let sva = (o + 1) as u32; // string offsets equal VAs in the first load segment
        for &tloc in self.inv.get(&sva)? {
            if let Some(v) = self.inv.get(&tloc.wrapping_sub(4)).and_then(|l| l.first()) {
                return Some(v + 4);
            }
        }
        None
    }
    /// Decode from `va` (Thumb) over `limit` bytes; stop after `pop {.., pc}` when asked.
    fn insns(&self, va: u32, limit: usize, stop_at_return: bool) -> Vec<Insn> {
        let a = va & !1;
        let Some(o) = self.v2o(a) else { return Vec::new() };
        let end = (o + limit).min(self.data.len());
        let mut out = Vec::new();
        for ins in Decoder::new(&self.data[o..end], a) {
            let ret = matches!(ins.op, Op::PopPc);
            out.push(ins);
            if stop_at_return && ret {
                break;
            }
        }
        out
    }
    fn literal(&self, ins: &Insn) -> Option<(u8, Option<u32>)> {
        match ins.op {
            Op::LdrLit { rt, imm } => Some((rt, self.word(((ins.addr + 4) & !3) + imm))),
            _ => None,
        }
    }
    /// PLT stub addresses (and the neighbouring words) whose symbol satisfies `pred`.
    fn plt_near(&self, pred: impl Fn(&str) -> bool) -> HashSet<u32> {
        let mut s = HashSet::new();
        for (&a, n) in &self.plt {
            if pred(n) {
                s.extend([a.wrapping_sub(4), a, a + 4]);
            }
        }
        s
    }
}

fn find(hay: &[u8], pat: &[u8]) -> Option<usize> {
    hay.windows(pat.len()).position(|w| w == pat)
}

fn arm_imm(word: u32) -> u32 {
    let (v, rot) = (word & 255, ((word >> 8) & 15) * 2);
    v.rotate_right(rot)
}

/// Sony ARM PLT stubs (`add ip, pc, #..; add ip, ip, #..; ldr pc, [ip, #..]!`) mapped to the
/// `.rel.plt` symbol of their GOT slot; a `bx pc; nop` Thumb veneer before a stub maps too
/// (same rules as tools/research/arm_plt.py).
fn resolve_plt(d: &[u8], base: u32, names: &HashMap<u32, String>) -> HashMap<u32, String> {
    let mut out = HashMap::new();
    let mut off = 0usize;
    while off + 12 <= d.len() {
        let (a, b, c) = (rd32(d, off).unwrap(), rd32(d, off + 4).unwrap(), rd32(d, off + 8).unwrap());
        if (a & 0xfffff000, b & 0xfffff000, c & 0xfffff000) == (0xe28fc000, 0xe28cc000, 0xe5bcf000) {
            let addr = base + off as u32;
            let got = addr.wrapping_add(8).wrapping_add(arm_imm(a)).wrapping_add(arm_imm(b)).wrapping_add(c & 4095);
            if let Some(n) = names.get(&got) {
                out.insert(addr, n.clone());
                if off >= 4 && &d[off - 4..off] == b"\x78\x47\xc0\x46" {
                    out.insert(addr - 4, n.clone());
                }
            }
        }
        off += 4;
    }
    out
}

// ----------------------------------------------------------------------------------------------
// Minimal Thumb-2 decoder
// ----------------------------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, PartialEq)]
enum Op {
    /// `ldr rt, [pc, #imm]` (16-bit, or 32-bit with U=1); rt limited to r0..r8
    LdrLit { rt: u8, imm: u32 },
    /// `add rd, pc` (16-bit ADD register)
    AddPc { rd: u8 },
    /// `ldr rt, [rn, rm]` (16-bit)
    LdrReg { rt: u8, rn: u8, rm: u8 },
    /// `bl` (link=true) or `blx` (link=false) to an immediate target
    Call { bl: bool, target: u32 },
    /// unconditional `b.w`
    BranchW { target: u32 },
    /// `pop {.., pc}` / `pop.w {.., pc}`
    PopPc,
    /// `movs rd, #imm8` or `movw rd, #imm16`
    MovImm { rd: u8, imm: u32 },
    Other,
}

#[derive(Clone, Copy, Debug)]
struct Insn {
    addr: u32,
    op: Op,
}

struct Decoder<'a> {
    d: &'a [u8],
    base: u32,
    pos: usize,
}

impl<'a> Decoder<'a> {
    fn new(d: &'a [u8], base: u32) -> Self {
        Decoder { d, base, pos: 0 }
    }
}

fn sext(v: u32, bits: u32) -> u32 {
    let s = 32 - bits;
    (((v << s) as i32) >> s) as u32
}

fn branch_offset(hw1: u16, hw2: u16) -> u32 {
    let s = ((hw1 >> 10) & 1) as u32;
    let j1 = ((hw2 >> 13) & 1) as u32;
    let j2 = ((hw2 >> 11) & 1) as u32;
    let i1 = (!(j1 ^ s)) & 1;
    let i2 = (!(j2 ^ s)) & 1;
    let imm = (s << 24) | (i1 << 23) | (i2 << 22) | (((hw1 & 0x3ff) as u32) << 12) | (((hw2 & 0x7ff) as u32) << 1);
    sext(imm, 25)
}

/// Decode one instruction at `addr`: (op, length in bytes).
fn decode(hw1: u16, hw2: Option<u16>, addr: u32) -> (Op, usize) {
    let wide = matches!(hw1 >> 11, 0x1d | 0x1e | 0x1f);
    if !wide {
        let op = if hw1 & 0xf800 == 0x4800 && ((hw1 >> 8) & 7) <= 8 {
            Op::LdrLit { rt: ((hw1 >> 8) & 7) as u8, imm: ((hw1 & 0xff) as u32) * 4 }
        } else if hw1 & 0xff00 == 0x4400 && (hw1 >> 3) & 0xf == 15 {
            Op::AddPc { rd: ((((hw1 >> 7) & 1) << 3) | (hw1 & 7)) as u8 }
        } else if hw1 >> 9 == 0x2c {
            Op::LdrReg { rt: (hw1 & 7) as u8, rn: ((hw1 >> 3) & 7) as u8, rm: ((hw1 >> 6) & 7) as u8 }
        } else if hw1 & 0xfe00 == 0xbc00 && hw1 & 0x100 != 0 {
            Op::PopPc
        } else if hw1 & 0xf800 == 0x2000 {
            Op::MovImm { rd: ((hw1 >> 8) & 7) as u8, imm: (hw1 & 0xff) as u32 }
        } else {
            Op::Other
        };
        return (op, 2);
    }
    let Some(hw2) = hw2 else { return (Op::Other, 2) };
    let op = if hw1 == 0xf8df && (hw2 >> 12) <= 8 {
        Op::LdrLit { rt: (hw2 >> 12) as u8, imm: (hw2 & 0xfff) as u32 }
    } else if hw1 >> 11 == 0x1e && hw2 & 0xd000 == 0xd000 {
        Op::Call { bl: true, target: addr.wrapping_add(4).wrapping_add(branch_offset(hw1, hw2)) }
    } else if hw1 >> 11 == 0x1e && hw2 & 0xd001 == 0xc000 {
        Op::Call { bl: false, target: ((addr + 4) & !3).wrapping_add(branch_offset(hw1, hw2 & !1)) }
    } else if hw1 >> 11 == 0x1e && hw2 & 0xd000 == 0x9000 {
        Op::BranchW { target: addr.wrapping_add(4).wrapping_add(branch_offset(hw1, hw2)) }
    } else if hw1 == 0xe8bd && hw2 & 0x8000 != 0 {
        Op::PopPc
    } else if hw1 & 0xfbf0 == 0xf240 && hw2 & 0x8000 == 0 {
        let imm = (((hw1 & 0xf) as u32) << 12) | ((((hw1 >> 10) & 1) as u32) << 11) | ((((hw2 >> 12) & 7) as u32) << 8) | (hw2 & 0xff) as u32;
        Op::MovImm { rd: ((hw2 >> 8) & 0xf) as u8, imm }
    } else {
        Op::Other
    };
    (op, 4)
}

impl<'a> Iterator for Decoder<'a> {
    type Item = Insn;
    fn next(&mut self) -> Option<Insn> {
        let hw1 = rd16(self.d, self.pos)?;
        let addr = self.base + self.pos as u32;
        let (op, len) = decode(hw1, rd16(self.d, self.pos + 2), addr);
        self.pos += len;
        Some(Insn { addr, op })
    }
}

// ----------------------------------------------------------------------------------------------
// Readers
// ----------------------------------------------------------------------------------------------

/// Typeinfo names of vtables a constructor/factory stores (follows local `bl` and `b.w`).
fn vtable_names(img: &Image, f: u32, depth: u32, seen: &mut HashSet<u32>) -> Vec<String> {
    if seen.contains(&f) || depth > 2 {
        return Vec::new();
    }
    seen.insert(f);
    let mut found = Vec::new();
    let mut regs: HashMap<u8, u32> = HashMap::new();
    for ins in img.insns(f, 200, true) {
        if let Some((r, v)) = img.literal(&ins) {
            match v {
                Some(v) => regs.insert(r, v),
                None => regs.remove(&r),
            };
        }
        match ins.op {
            Op::AddPc { rd } => {
                if let Some(v) = regs.get_mut(&rd) {
                    *v = v.wrapping_add(ins.addr + 4);
                }
            }
            Op::LdrReg { rn, rm, .. } => {
                if let (Some(&a), Some(&b)) = (regs.get(&rn), regs.get(&rm)) {
                    let vt = img.target(a.wrapping_add(b));
                    let ti = vt.and_then(|v| img.target(v.wrapping_add(4)));
                    if let Some(n) = ti.and_then(|t| img.typeinfo_name(t)) {
                        found.push(n);
                    }
                }
            }
            Op::Call { bl: true, target } => found.extend(vtable_names(img, target | 1, depth + 1, seen)),
            Op::BranchW { target } => {
                found.extend(vtable_names(img, target | 1, depth + 1, seen));
                break;
            }
            _ => {}
        }
    }
    found
}

#[derive(Debug)]
struct Registration {
    animation: bool,
    class_hash: Option<u32>,
    converter: Option<String>,
}

fn call_target(ins: &Insn) -> Option<u32> {
    match ins.op {
        Op::Call { target, .. } => Some(target),
        _ => None,
    }
}

fn class_registrations(img: &Image) -> Vec<Registration> {
    let ctors = img.plt_near(|n| n.contains("ClassInfoC1Ej") || n.contains("ClassInfoC2Ej"));
    let anim = img.plt_near(|n| n.contains("AnimationClassInfoC"));
    let setf = img.plt_near(|n| n.contains("ConverterFactoryMethod"));
    let (start, size) = img.text;
    let Some(o) = img.v2o(start) else { return Vec::new() };
    let end = (o + size as usize).min(img.data.len());
    let insns: Vec<Insn> = Decoder::new(&img.data[o..end], start).collect();
    let mut out = Vec::new();
    for (i, ins) in insns.iter().enumerate() {
        let Some(tgt) = call_target(ins) else { continue };
        if !ctors.contains(&tgt) {
            continue;
        }
        let mut cls = None;
        // the r1 literal among the five instructions before the call
        for j in (i.saturating_sub(6) + 1..i).rev() {
            if let Some((1, v)) = img.literal(&insns[j]) {
                cls = v;
                break;
            }
        }
        let mut regs: HashMap<u8, u32> = HashMap::new();
        let mut factory = None;
        for p in &insns[i.saturating_sub(8)..(i + 10).min(insns.len())] {
            if let Some((r, v)) = img.literal(p) {
                match v {
                    Some(v) => regs.insert(r, v),
                    None => regs.remove(&r),
                };
            }
            match p.op {
                Op::AddPc { rd } => {
                    if let Some(v) = regs.get_mut(&rd) {
                        *v = v.wrapping_add(p.addr + 4);
                    }
                }
                Op::LdrReg { rt: 1, rn, rm } => {
                    if let (Some(&a), Some(&b)) = (regs.get(&rn), regs.get(&rm)) {
                        factory = img.target(a.wrapping_add(b));
                    }
                }
                _ => {}
            }
            if call_target(p).is_some_and(|t| setf.contains(&t)) {
                break;
            }
        }
        let converter = factory.and_then(|f| vtable_names(img, f, 0, &mut HashSet::new()).into_iter().next());
        out.push(Registration { animation: anim.contains(&tgt), class_hash: cls, converter });
    }
    out
}

/// `21ACT_IconIrisConverter` -> `ACT_IconIris`, `N9ux_wgtlay21LayoutMasterConverterE` -> `LayoutMaster`.
fn converter_to_class(conv: &str) -> String {
    let b = conv.as_bytes();
    let mut i = usize::from(b.first() == Some(&b'N'));
    let d0 = i;
    while i < b.len() && b[i].is_ascii_digit() {
        i += 1;
    }
    let mut s = if i > d0 { &conv[i..] } else { conv };
    if i > d0 {
        if let Some(rest) = s.strip_prefix("ux_wgtlay") {
            let n = rest.bytes().take_while(u8::is_ascii_digit).count();
            if n > 0 {
                s = &rest[n..];
            }
        }
    }
    s.strip_suffix("ConverterE").or_else(|| s.strip_suffix("Converter")).unwrap_or(s).to_string()
}

/// Properties registered by converter vtable slot 4, in registration order.
fn converter_properties(img: &Image, converter: &str) -> Vec<(Option<u32>, Option<String>)> {
    let Some(slot4) = img.vtable_of(converter).and_then(|vt| img.target(vt + 16)) else { return Vec::new() };
    let mut props = Vec::new();
    let mut seen: HashSet<(Option<u32>, Option<String>)> = HashSet::new();
    let mut r1: Option<u32> = None;
    for ins in img.insns(slot4, 1600, true) {
        if let Some((1, v)) = img.literal(&ins) {
            r1 = v;
        }
        let Op::Call { bl: true, target } = ins.op else { continue };
        let mut pid = r1;
        if pid.is_none() {
            // fixed-ID value classes keep the ID in their constructor
            pid = img.insns(target, 120, true).iter().find_map(|c| match img.literal(c) {
                Some((_, Some(v))) if v > 0xffff => Some(v),
                _ => None,
            });
        }
        let name = vtable_names(img, target | 1, 0, &mut HashSet::new()).into_iter().next();
        let key = (pid, name);
        if seen.contains(&key) {
            break; // linear decoding ran into the next body
        }
        seen.insert(key.clone());
        props.push(key);
        r1 = None;
    }
    props
}

fn const_return(img: &Image, f: Option<u32>) -> Option<u32> {
    for ins in img.insns(f?, 12, false).iter().take(4) {
        if let Some((0, v)) = img.literal(ins) {
            return v;
        }
        if let Op::MovImm { rd: 0, imm } = ins.op {
            return Some(imm);
        }
    }
    None
}

/// Parse an Itanium nested name `N<len>LG_<group><len>Layout<name>E` at `o` (the `N`).
fn parse_layout_name(d: &[u8], o: usize) -> Option<(String, String, usize)> {
    let word = |p: usize| -> Option<(String, usize)> {
        let n = d[p..].iter().take_while(|b| b.is_ascii_digit()).count();
        if n == 0 {
            return None;
        }
        let len: usize = std::str::from_utf8(&d[p..p + n]).ok()?.parse().ok()?;
        let s = d.get(p + n..p + n + len)?;
        if !s.iter().all(|b| b.is_ascii_alphanumeric() || *b == b'_') {
            return None;
        }
        Some((String::from_utf8_lossy(s).into_owned(), p + n + len))
    };
    if d.get(o) != Some(&b'N') {
        return None;
    }
    let (g, p) = word(o + 1)?;
    let (l, p) = word(p)?;
    if !g.starts_with("LG_") || g.len() == 3 || !l.starts_with("Layout") || l.len() == 6 || d.get(p..p + 2) != Some(b"E\0") {
        return None;
    }
    Some((g, l, p + 2))
}

#[derive(Debug)]
struct Layout {
    group: String,
    layout: String,
    group_id: Option<u32>,
    layout_id: Option<u32>,
    scene: Option<u32>,
}

fn layouts(img: &Image) -> Vec<Layout> {
    let mut out = Vec::new();
    let d = &img.data;
    let mut o = 0usize;
    while let Some(p) = find(&d[o..], b"LG_").map(|p| p + o) {
        o = p + 3;
        // walk back over the length digits to the 'N'
        let mut s = p;
        while s > 0 && d[s - 1].is_ascii_digit() {
            s -= 1;
        }
        if s == 0 || s == p || d[s - 1] != b'N' {
            continue;
        }
        let Some((group, lay, _)) = parse_layout_name(d, s - 1) else { continue };
        if lay.contains("Converter") {
            continue;
        }
        let sva = (s - 1) as u32;
        for &tloc in img.inv.get(&sva).map(Vec::as_slice).unwrap_or(&[]) {
            for &vloc in img.inv.get(&tloc.wrapping_sub(4)).map(Vec::as_slice).unwrap_or(&[]) {
                let vt = vloc + 4;
                let slot = |i: u32| img.target(vt + 4 * i);
                let scene = const_return(img, slot(9));
                out.push(Layout {
                    group: group.clone(),
                    layout: lay["Layout".len()..].to_string(),
                    group_id: const_return(img, slot(2)),
                    layout_id: const_return(img, slot(3)),
                    scene: scene.map(|s| 0x7e00_0000 | (s & 0x00ff_ffff)),
                });
            }
        }
    }
    out
}

// ----------------------------------------------------------------------------------------------
// Table and JSON
// ----------------------------------------------------------------------------------------------

fn jstr(s: &str) -> String {
    let mut o = String::from("\"");
    for c in s.chars() {
        match c {
            '"' => o.push_str("\\\""),
            '\\' => o.push_str("\\\\"),
            c if (c as u32) < 0x20 => o.push_str(&format!("\\u{:04x}", c as u32)),
            c => o.push(c),
        }
    }
    o.push('"');
    o
}
fn jhex(v: Option<u32>) -> String {
    v.map(|v| format!("\"0x{v:08x}\"")).unwrap_or_else(|| "null".into())
}

fn build(lib_dir: &Path) -> Result<String, String> {
    let mut classes: BTreeMap<u32, String> = BTreeMap::new();
    let mut properties: BTreeMap<u32, BTreeSet<String>> = BTreeMap::new();
    let mut registrations = 0usize;
    let mut lay = Vec::new();
    for lib in ["libObj.so", "viewUnified2.so"] {
        let img = Image::load(&lib_dir.join(lib))?;
        for reg in class_registrations(&img) {
            registrations += 1;
            let Some(conv) = reg.converter else { continue };
            if let Some(h) = reg.class_hash {
                classes.insert(h, converter_to_class(&conv));
            }
            if !reg.animation {
                for (pid, value) in converter_properties(&img, &conv) {
                    if let (Some(pid), Some(v)) = (pid, value) {
                        let v = v.strip_prefix("N2ux6wgtlay").unwrap_or(&v).to_string();
                        properties.entry(pid).or_default().insert(v);
                    }
                }
            }
        }
        if lib == "viewUnified2.so" {
            lay = layouts(&img);
        }
    }
    let mut j = String::new();
    j.push_str("{\n \"schema_version\": 1,\n");
    j.push_str(&format!(" \"lib_dir\": {},\n", jstr(&lib_dir.display().to_string())));
    j.push_str(&format!(
        " \"summary\": {{\"registrations\": {registrations}, \"classes\": {}, \"properties\": {}, \"layouts\": {}}},\n",
        classes.len(),
        properties.len(),
        lay.len()
    ));
    let cls: Vec<String> = classes.iter().map(|(k, v)| format!("  \"0x{k:08x}\": {}", jstr(v))).collect();
    j.push_str(&format!(" \"classes\": {{\n{}\n }},\n", cls.join(",\n")));
    let pr: Vec<String> = properties
        .iter()
        .map(|(k, v)| format!("  \"0x{k:08x}\": [{}]", v.iter().map(|s| jstr(s)).collect::<Vec<_>>().join(", ")))
        .collect();
    j.push_str(&format!(" \"properties\": {{\n{}\n }},\n", pr.join(",\n")));
    let ly: Vec<String> = lay
        .iter()
        .map(|x| {
            format!(
                "  {{\"group\": {}, \"layout\": {}, \"group_id\": {}, \"layout_id\": {}, \"scene\": {}}}",
                jstr(&x.group),
                jstr(&x.layout),
                jhex(x.group_id),
                jhex(x.layout_id),
                jhex(x.scene)
            )
        })
        .collect();
    j.push_str(&format!(" \"layouts\": [\n{}\n ]\n}}\n", ly.join(",\n")));
    eprintln!(
        "{{\"registrations\": {registrations}, \"classes\": {}, \"properties\": {}, \"layouts\": {}}}",
        classes.len(),
        properties.len(),
        lay.len()
    );
    Ok(j)
}

fn main() -> ExitCode {
    let args: Vec<String> = env::args().collect();
    let mut lib_dir: Option<PathBuf> = None;
    let mut out: Option<PathBuf> = None;
    let mut i = 1;
    while i < args.len() {
        match args[i].as_str() {
            "--lib-dir" if i + 1 < args.len() => {
                lib_dir = Some(PathBuf::from(&args[i + 1]));
                i += 1;
            }
            "--out" if i + 1 < args.len() => {
                out = Some(PathBuf::from(&args[i + 1]));
                i += 1;
            }
            "-h" | "--help" => {
                println!("usage: uxc-class-names --lib-dir <nflasha15_unpacked/lib> --out <names.json>");
                println!("build: cargo build --release --manifest-path tools/native/uxc-class-names/Cargo.toml");
                println!("test:  cargo test --manifest-path tools/native/uxc-class-names/Cargo.toml");
                return ExitCode::SUCCESS;
            }
            a => {
                eprintln!("unknown argument {a}; usage: uxc-class-names --lib-dir <dir> --out <json>");
                return ExitCode::from(2);
            }
        }
        i += 1;
    }
    let (Some(lib_dir), Some(out)) = (lib_dir, out) else {
        eprintln!("usage: uxc-class-names --lib-dir <nflasha15_unpacked/lib> --out <names.json>");
        return ExitCode::from(2);
    };
    for lib in ["libObj.so", "viewUnified2.so"] {
        if !lib_dir.join(lib).is_file() {
            eprintln!(
                "missing input {}: pass the unpacked firmware nflasha15_unpacked/lib directory",
                lib_dir.join(lib).display()
            );
            return ExitCode::from(2);
        }
    }
    match build(&lib_dir) {
        Ok(j) => {
            if let Some(p) = out.parent() {
                let _ = fs::create_dir_all(p);
            }
            if let Err(e) = fs::write(&out, j) {
                eprintln!("cannot write {}: {e}", out.display());
                return ExitCode::from(2);
            }
            ExitCode::SUCCESS
        }
        Err(e) => {
            eprintln!("{e}");
            ExitCode::from(2)
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn hw(v: &[u16]) -> Vec<u8> {
        v.iter().flat_map(|h| h.to_le_bytes()).collect()
    }

    #[test]
    fn converter_names() {
        assert_eq!(converter_to_class("21ACT_IconIrisConverter"), "ACT_IconIris");
        assert_eq!(converter_to_class("N9ux_wgtlay21LayoutMasterConverterE"), "LayoutMaster");
        assert_eq!(converter_to_class("N9ux_wgtlay22AnimationNodeConverterE"), "AnimationNode");
        assert_eq!(converter_to_class("PlainName"), "PlainName");
    }

    #[test]
    fn thumb_literal_addpc_ldrreg_pop() {
        // ldr r1, [pc, #8]; add r4, pc; ldr r1, [r4, r3]; movs r0, #0x14; pop {r4, r5, r7, pc}
        let code = hw(&[0x4902, 0x447c, 0x58e1, 0x2014, 0xbdb0]);
        let ops: Vec<Op> = Decoder::new(&code, 0x1000).map(|i| i.op).collect();
        assert_eq!(ops[0], Op::LdrLit { rt: 1, imm: 8 });
        assert_eq!(ops[1], Op::AddPc { rd: 4 });
        assert_eq!(ops[2], Op::LdrReg { rt: 1, rn: 4, rm: 3 });
        assert_eq!(ops[3], Op::MovImm { rd: 0, imm: 0x14 });
        assert_eq!(ops[4], Op::PopPc);
    }

    #[test]
    fn thumb_branches() {
        // bl from 0x3afab0 to 0x3afa7c: offset -0x38
        let (op, len) = decode(0xf7ff, Some(0xffe4), 0x3afab0);
        assert_eq!((op, len), (Op::Call { bl: true, target: 0x3afa7c }, 4));
        // blx from 0x3afaa6 to 0x17700c (ARM PLT stub), as capstone prints it
        let off = 0x17700cu32.wrapping_sub((0x3afaa6 + 4) & !3);
        let imm = off as i32;
        let s = ((imm >> 24) & 1) as u16;
        let i1 = ((imm >> 23) & 1) as u16;
        let i2 = ((imm >> 22) & 1) as u16;
        let j1 = (!(i1 ^ s)) & 1;
        let j2 = (!(i2 ^ s)) & 1;
        let hw1 = 0xf000 | (s << 10) | (((imm >> 12) & 0x3ff) as u16);
        let hw2 = 0xc000 | (j1 << 13) | (j2 << 11) | (((imm >> 1) & 0x7fe) as u16);
        assert_eq!(decode(hw1, Some(hw2), 0x3afaa6).0, Op::Call { bl: false, target: 0x17700c });
        // b.w forward 0x100
        assert_eq!(decode(0xf000, Some(0xb87e), 0x1000).0, Op::BranchW { target: 0x1100 });
        // pop.w {r4-r8, pc}; movw r0, #0x1234; ldr.w r2, [pc, #0x24]
        assert_eq!(decode(0xe8bd, Some(0x81f0), 0).0, Op::PopPc);
        assert_eq!(decode(0xf241, Some(0x2034), 0).0, Op::MovImm { rd: 0, imm: 0x1234 });
        assert_eq!(decode(0xf8df, Some(0x2024), 0).0, Op::LdrLit { rt: 2, imm: 0x24 });
    }

    #[test]
    fn plt_stub_and_veneer() {
        // stub at 0x100: add ip, pc, #0; add ip, ip, #0x1000; ldr pc, [ip, #0x8]!  -> got 0x1110
        let mut d = vec![0x78, 0x47, 0xc0, 0x46];
        for w in [0xe28fc600u32 & 0xfffff000, 0xe28cca01, 0xe5bcf008] {
            d.extend_from_slice(&w.to_le_bytes());
        }
        let names = HashMap::from([(0x0fc + 4 + 8 + 0x1000 + 8, "_ZN8GEN_IconC1Ev".to_string())]);
        let r = resolve_plt(&d, 0x0fc, &names);
        assert_eq!(r.get(&0x100).map(String::as_str), Some("_ZN8GEN_IconC1Ev"));
        assert_eq!(r.get(&0x0fc).map(String::as_str), Some("_ZN8GEN_IconC1Ev"));
    }

    #[test]
    fn layout_names() {
        let d = b"xxN13LG_viewstlrec28LayoutST_NORMAL_WITH_INFO_LRE\0";
        let (g, l, _) = parse_layout_name(d, 2).unwrap();
        assert_eq!((g.as_str(), l.as_str()), ("LG_viewstlrec", "LayoutST_NORMAL_WITH_INFO_LR"));
        assert!(parse_layout_name(b"N13LG_viewstlrec22MyLayoutGroupConverterE\0", 0).is_none());
    }

    /// A hand-built ELF: one load segment, a layout typeinfo name, its typeinfo, a vtable whose
    /// slots 2, 3 and 9 point at Thumb functions returning constants, and the relocations.
    fn fixture_elf() -> Vec<u8> {
        let mut d = vec![0u8; 0x800];
        let put = |d: &mut Vec<u8>, o: usize, b: &[u8]| d[o..o + b.len()].copy_from_slice(b);
        let w32 = |d: &mut Vec<u8>, o: usize, v: u32| d[o..o + 4].copy_from_slice(&v.to_le_bytes());
        let w16 = |d: &mut Vec<u8>, o: usize, v: u16| d[o..o + 2].copy_from_slice(&v.to_le_bytes());
        put(&mut d, 0, b"\x7fELF\x01\x01\x01");
        w32(&mut d, 0x1c, 0x34); // e_phoff
        w32(&mut d, 0x20, 0x700); // e_shoff
        for (o, v) in [(0x2a, 32), (0x2c, 1), (0x2e, 40), (0x30, 5), (0x32, 4)] {
            w16(&mut d, o, v);
        }
        // PT_LOAD: offset 0, vaddr 0, filesz 0x800
        for (o, v) in [(0x34, PT_LOAD), (0x38, 0), (0x3c, 0), (0x44, 0x800)] {
            w32(&mut d, o, v);
        }
        put(&mut d, 0x100, b"\0N13LG_viewstlrec7LayoutXE\0");
        w32(&mut d, 0x204, 0x101); // typeinfo name pointer (RELATIVE addend)
        w32(&mut d, 0x304, 0x200); // vtable typeinfo pointer (RELATIVE addend)
        for (slot, f) in [(2u32, 0x400u32), (3, 0x410), (9, 0x420)] {
            w32(&mut d, 0x308 + 4 * slot as usize, f | 1);
        }
        // ldr r0, [pc, #0]; bx lr; .word value
        for (f, v) in [(0x400, 0xcd53a632u32), (0x410, 0xf84c57e5), (0x420, 0x0200_8026)] {
            w16(&mut d, f, 0x4800);
            w16(&mut d, f + 2, 0x4770);
            w32(&mut d, f + 4, v);
        }
        put(&mut d, 0x500, b"\0_ZTVN10__cxxabiv117__class_type_infoE\0");
        w32(&mut d, 0x550, 1); // dynsym[1].st_name
        let rels: [(u32, u32); 6] = [(0x200, (1 << 8) | 2), (0x204, 23), (0x304, 23), (0x310, 23), (0x314, 23), (0x32c, 23)];
        for (i, (off, info)) in rels.iter().enumerate() {
            w32(&mut d, 0x580 + 8 * i, *off);
            w32(&mut d, 0x584 + 8 * i, *info);
        }
        put(&mut d, 0x600, b"\0.dynstr\0.dynsym\0.rel.dyn\0.shstrtab\0");
        // section headers: null, .dynstr, .dynsym (link 1), .rel.dyn (link 2), .shstrtab
        let shdrs: [(u32, u32, u32, u32, u32); 4] =
            [(1, 3, 0x500, 0x40, 0), (9, 11, 0x540, 0x20, 1), (17, 9, 0x580, 0x30, 2), (26, 3, 0x600, 0x30, 0)];
        for (i, (name, kind, off, size, link)) in shdrs.iter().enumerate() {
            let h = 0x700 + 40 * (i + 1);
            for (o, v) in [(0, *name), (4, *kind), (0xc, *off), (0x10, *off), (0x14, *size), (0x18, *link)] {
                w32(&mut d, h + o, v);
            }
        }
        d
    }

    #[test]
    fn elf_fixture_typeinfo_vtable_and_layout() {
        let img = Image::parse(fixture_elf()).unwrap();
        assert_eq!(img.typeinfo_name(0x200).as_deref(), Some("N13LG_viewstlrec7LayoutXE"));
        assert_eq!(img.vtable_of("N13LG_viewstlrec7LayoutXE"), Some(0x308));
        let l = layouts(&img);
        assert_eq!(l.len(), 1);
        assert_eq!((l[0].group.as_str(), l[0].layout.as_str()), ("LG_viewstlrec", "X"));
        assert_eq!((l[0].group_id, l[0].layout_id, l[0].scene), (Some(0xcd53a632), Some(0xf84c57e5), Some(0x7e008026)));
        assert!(Image::parse(b"\x7fELF\x02".to_vec()).is_err());
    }

    #[test]
    fn json_escaping() {
        assert_eq!(jstr("a\"b\\c"), "\"a\\\"b\\\\c\"");
        assert_eq!(jhex(Some(0x7e008026)), "\"0x7e008026\"");
        assert_eq!(jhex(None), "null");
    }
}
