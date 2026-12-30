//! Inspect the recorder's specific little-endian, one-IFD export layout.
//! Unknown layouts fail before any offset is used to locate pixels.
use crate::{clip::Clip, Result};
use std::io::Read;

const BYTE: u16 = 1;
const ASCII: u16 = 2;
const SHORT: u16 = 3;
const LONG: u16 = 4;
const RATIONAL: u16 = 5;
const SRATIONAL: u16 = 10;
const ENTRIES: usize = 27;
const AFTER_IFD: usize = 8 + 2 + ENTRIES * 12 + 4;
pub const STRIP: usize = 480;

#[derive(Debug, PartialEq, Eq)]
pub struct Frame {
    pub bits: usize,
    pub rate: (u32, u32),
    pub rounded: bool,
    pub short_model: bool,
    pub unsigned_rate: bool,
}

fn short(b: &[u8]) -> u16 {
    u16::from_le_bytes([b[0], b[1]])
}

fn long(b: &[u8]) -> u32 {
    u32::from_le_bytes([b[0], b[1], b[2], b[3]])
}

// Each entry has a statically bounded size. Follow the file's order and
// require every external value to start immediately after the previous
// value's word padding. No pointers into the IFD, aliases or strip overlap.
struct Directory<'a> {
    head: &'a [u8; STRIP],
    entries: &'a [[u8; 12]],
    extra: usize,
}

impl<'a> Directory<'a> {
    fn peek(&self) -> Result<&'a [u8; 12]> {
        self.entries
            .first()
            .ok_or_else(|| "missing IFD entry".into())
    }

    fn field(&mut self, tag: u16, kind: u16, count: u32) -> Result<&'a [u8]> {
        let entry = self.peek()?;
        self.entries = &self.entries[1..];
        let actual = (short(entry), short(&entry[2..]), long(&entry[4..]));
        if actual != (tag, kind, count) {
            return Err(format!(
                "expected tag {tag} type {kind} count {count}, found tag {} type {} count {}",
                actual.0, actual.1, actual.2
            )
            .into());
        }
        let size = count as usize
            * match kind {
                BYTE | ASCII => 1,
                SHORT => 2,
                LONG => 4,
                RATIONAL | SRATIONAL => 8,
                _ => return Err("unsupported TIFF type".into()),
            };
        if size <= 4 {
            return Ok(&entry[8..8 + size]);
        }
        if long(&entry[8..]) != self.extra as u32 || self.extra + size > STRIP {
            return Err(format!("wrong offset for tag {tag}, expected {}", self.extra).into());
        }
        let start = self.extra;
        self.extra += size.next_multiple_of(2);
        Ok(&self.head[start..start + size])
    }

    fn scalar(&mut self, tag: u16, kind: u16, expected: usize) -> Result<()> {
        let b = self.field(tag, kind, 1)?;
        let value = if kind == SHORT {
            short(b) as usize
        } else {
            long(b) as usize
        };
        if value != expected {
            return Err(format!("tag {tag} is {value}, expected {expected}").into());
        }
        Ok(())
    }

    fn bytes(&mut self, tag: u16, kind: u16, expected: &[u8]) -> Result<()> {
        let n = if kind == SHORT {
            expected.len() / 2
        } else {
            expected.len()
        };
        if self.field(tag, kind, n as u32)? != expected {
            return Err(format!("unexpected value for tag {tag}").into());
        }
        Ok(())
    }
}

pub fn inspect(file: &mut impl Read, clip: &Clip) -> Result<Frame> {
    let mut head = [0; STRIP];
    file.read_exact(&mut head)?;
    if &head[..8] != b"II*\0\x08\0\0\0"
        || short(&head[8..]) != ENTRIES as u16
        || long(&head[AFTER_IFD - 4..]) != 0
    {
        return Err("expected classic II TIFF with one 27-entry IFD at 8".into());
    }
    let mut d = Directory {
        head: &head,
        entries: head[10..AFTER_IFD - 4].as_chunks::<12>().0,
        extra: AFTER_IFD,
    };
    d.scalar(254, LONG, 0)?;
    d.scalar(256, LONG, clip.width)?;
    d.scalar(257, LONG, clip.height)?;
    let bits = short(d.field(258, SHORT, 1)?) as usize;
    if !matches!(bits, 12 | 16) {
        return Err("expected 12 or 16 bits per sample".into());
    }
    d.scalar(259, SHORT, 1)?;
    d.scalar(262, SHORT, 32803)?;
    d.bytes(271, ASCII, b"Sony\0")?;
    d.bytes(272, ASCII, b"ZV-E10\0")?;
    d.scalar(273, LONG, STRIP)?;
    d.scalar(274, SHORT, 1)?;
    d.scalar(277, SHORT, 1)?;
    d.scalar(278, LONG, clip.height)?;
    d.scalar(279, LONG, clip.width * clip.height * bits / 8)?;
    d.scalar(284, SHORT, 1)?;
    d.bytes(33421, SHORT, &[2, 0, 2, 0])?;
    d.bytes(33422, BYTE, &[0, 1, 1, 2])?;
    d.bytes(50706, BYTE, &[1, 4, 0, 0])?;
    d.bytes(50707, BYTE, &[1, 1, 0, 0])?;

    // Both observed field defects preserve the size of the padded storage.
    // Report them separately so they cannot conceal a corrupted pixel.
    let short_model = long(&d.peek()?[4..]) == 11;
    let model = b"Sony ZV-E10\0";
    d.bytes(
        50708,
        ASCII,
        &model[..model.len() - usize::from(short_model)],
    )?;
    d.bytes(50710, BYTE, &[0, 1, 2])?;
    d.scalar(50711, SHORT, 1)?;
    let shift = if bits == 16 { clip.shift } else { 0 };
    d.scalar(50714, LONG, 128 << shift)?;
    d.scalar(50717, LONG, 4095 << shift)?;
    for (tag, kind, n) in [(50721, SRATIONAL, 9), (50728, RATIONAL, 3)] {
        if d.field(tag, kind, n)?
            .as_chunks::<8>()
            .0
            .iter()
            .any(|p| long(&p[4..]) == 0)
        {
            return Err(format!("zero denominator in tag {tag}").into());
        }
    }
    d.scalar(50778, SHORT, 21)?;
    let kind = short(&d.peek()?[2..]);
    if !matches!(kind, RATIONAL | SRATIONAL) {
        return Err("unexpected FrameRate type".into());
    }
    let fps = d.field(51044, kind, 1)?;
    let (n, den) = (long(fps), long(&fps[4..]));
    if n as i32 <= 0 || den as i32 <= 0 {
        return Err("expected a positive FrameRate ratio".into());
    }
    let (a, b) = (u64::from(n), u64::from(den));
    let rounded = clip.shift == 2 && a * 1000 == 23976 * b;
    let exact = if clip.shift == 2 {
        a * 1001 == 24000 * b
    } else {
        a == 30 * b
    };
    if !exact && !rounded {
        return Err(format!("FrameRate {n}/{den} disagrees with meta.json").into());
    }
    Ok(Frame {
        bits,
        rate: (n, den),
        rounded,
        short_model,
        unsigned_rate: kind == RATIONAL,
    })
}
