use crate::Result;
use std::collections::BTreeMap;

pub struct Clip {
    pub width: usize,
    pub height: usize,
    pub shift: u32,
    pub frames: u64,
    pub dropped: u64,
}

fn trim(s: &str) -> &str {
    s.trim_matches([' ', '\t', '\n', '\r'])
}

impl Clip {
    // Only the recorder's ten literal keys, unsigned integers, two nominal
    // rates and one CFA string. No arbitrary JSON strings, escapes or nesting.
    pub fn parse(text: &str) -> Result<Self> {
        let body = trim(text)
            .strip_prefix('{')
            .and_then(|s| s.strip_suffix('}'))
            .ok_or("expected a meta.json object")?;
        let mut fields = BTreeMap::new();
        for field in body.split(',') {
            let (key, value) = field.split_once(':').ok_or("invalid meta.json field")?;
            let key = trim(key)
                .strip_prefix('"')
                .and_then(|s| s.strip_suffix('"'))
                .ok_or("unquoted meta.json key")?;
            if fields.insert(key, trim(value)).is_some() {
                return Err("duplicate meta.json field".into());
            }
        }
        let get = |key: &str| {
            fields
                .get(key)
                .copied()
                .ok_or_else(|| format!("missing {key}"))
        };
        let integer = |key: &str| -> Result<u64> {
            let s = get(key)?;
            if s.is_empty()
                || !s.bytes().all(|c| c.is_ascii_digit())
                || (s.starts_with('0') && s.len() > 1)
            {
                return Err(format!("invalid unsigned integer for {key}").into());
            }
            s.parse().map_err(|_| format!("{key} exceeds u64").into())
        };
        if get("bayer")? != "\"RGGB\""
            || integer("bit_depth")? != 12
            || integer("container_bits")? != 16
        {
            return Err("expected RGGB and 12-bit samples in 16-bit words".into());
        }
        let shift = match (integer("shift")?, integer("black_level")?, get("fps")?) {
            (2, 512, "23.976023976023978") => 2,
            (0, 128, "30.0" | "30") => 0,
            _ => return Err("unsupported shift, black_level or nominal fps".into()),
        };
        let (w, h) = (integer("width")?, integer("height")?);
        if !(1..=3840).contains(&w) || !(1..=2160).contains(&h) || w % 2 != 0 || h % 2 != 0 {
            return Err("expected positive, even dimensions up to 3840x2160".into());
        }
        let (frames, dropped) = (integer("frames")?, integer("dropped")?);
        if frames == 0 {
            return Err("expected at least one saved frame".into());
        }
        if fields.len() != 10 {
            return Err("unknown meta.json field".into());
        }
        Ok(Self {
            width: w as usize,
            height: h as usize,
            frames,
            dropped,
            shift,
        })
    }

    pub fn check_length(&self, len: u64) -> Result<()> {
        let bytes = (self.width * self.height * 2) as u64;
        let (full, tail) = (len / bytes, len % bytes);
        if full != self.frames || tail != 0 {
            return Err(format!("frames.raw has {full} complete frames and {tail} trailing bytes, expected {} frames", self.frames).into());
        }
        Ok(())
    }
}
