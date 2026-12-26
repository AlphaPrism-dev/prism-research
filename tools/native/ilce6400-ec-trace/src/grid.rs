//! E6400003. The second observer follows the coefficient writer and every
//! grid BL. Join four common instruction sites to the unchanged EC observer.
use crate::event::{Decoder, Event, Log};
use crate::{regular, require, sha, Capture, Result, Sample};
use serde::Serialize;
use serde_json::{json, Value};
use std::fs::File;
use std::io::{BufRead, BufReader};
use std::path::Path;

const MAGIC: &str = "A6ECF005";
const PINS: &str = include_str!("../grid.json");
const PROFILE: &str = include_str!("../grid.tsv");
const ORIL: usize = 0x635c6000;
const LUT: usize = 0x63f7ab7b - ORIL;
const GOT: u32 = 0x645a21e4;
const BANK: u32 = 0x64333ef8;
const STATE: u32 = 0x643f0f38;
const INPUT: u32 = 0x6449d481;
const PLANE: u32 = 0x7679a390;
const OUTPUT: u32 = 0x643ea174;

pub fn profile(c: &Capture, enabled: bool) -> Result<()> {
    let (schema, pins) = if enabled {
        let config: Value = serde_json::from_str(PINS)?;
        require(
            config["schema"] == MAGIC
                && config["base"] == sha(crate::PINS.as_bytes())
                && config["probes"] == sha(PROFILE.as_bytes()),
            "unexpected supplemental profile",
        )?;
        require(c.trace.is_some(), "grid requires the EC trace")?;
        (MAGIC, PINS)
    } else {
        (crate::MAGIC, crate::PINS)
    };
    require(
        c.schema == schema
            && c.pins == sha(pins.as_bytes())
            && enabled == c.grid_plugin.is_some()
            && enabled == c.grid_trace.is_some()
            && c.samples.iter().all(|s| enabled == s.grid_bytes.is_some()),
        "wrong profile or missing observer data (use --grid only with --trace-grid)",
    )
}

// Only the joined observations below can construct a v5 replacement for the
// fixed v4 prefix. The EC check still compares all eight lanes itself.
#[derive(Clone, Copy)]
pub struct Prefix(u32);

impl Prefix {
    pub fn pair(self) -> u32 {
        self.0 | (self.0 << 16)
    }
}

// Thumb 0x63b4cfa0, zero selector. Bits 30..23 follow normalization.
fn log_code(table: &[u8; 256], product: u32) -> u32 {
    let x = product.max(1);
    let shift = x.leading_zeros();
    let index = ((x << shift) >> 23) & 255;
    ((31 - shift) << 8) + u32::from(table[index as usize])
}

#[derive(Clone, Copy, PartialEq, Eq, Serialize)]
struct Control {
    mode: u32,
    selector: u8,
}

#[derive(Clone, Copy, PartialEq, Eq, Serialize)]
struct Sources {
    bank: u8,
    base: u8,
    alternate: u8,
}

impl Sources {
    fn choose(self, c: Control) -> Result<u8> {
        match (c.mode, c.selector) {
            (1, 0 | 10) => Ok(self.bank),
            (0, 0) => Ok(self.base),
            (0, 10) if self.alternate != 0 => Ok(self.alternate),
            _ => Err("unobserved coefficient path".into()),
        }
    }
}

#[derive(Clone, Copy, Serialize)]
struct Write {
    frame: u32,
    control: Control,
    gain: u8,
}

#[derive(Clone, Copy, Serialize)]
struct Loop {
    frame: u32,
    writer: Write,
    width: u32,
    height: u32,
    product: u32,
    code: u32,
    #[serde(skip)]
    sp: u32,
}

impl Loop {
    fn start(e: &Event, frame: u32, writer: Write, table: &[u8; 256]) -> Result<Self> {
        let scale = e.ram[2][0];
        let width = e.word(1, 8) & 65535;
        let height = e.word(1, 8) >> 16;
        // Two observed geometries. The descriptor, the original register
        // product, the copy on exit and the iteration count must all agree.
        require(
            writer.frame.checked_add(1) == Some(frame)
                && scale == writer.gain
                && matches!(
                    (writer.control.mode, writer.control.selector, width, height),
                    (0, 0, 44, 30) | (0, 10, 48, 26)
                ),
            "grid does not follow its writer",
        )?;
        require(
            e.r[0] == PLANE
                && e.r[2] == height
                && e.r[3] == OUTPUT + 0x1680
                && e.r[4] == 0x643f5054
                && e.r[5] == GOT
                && e.r[6] == 5
                && e.r[7] == OUTPUT
                && e.r[8] == INPUT
                && e.r[9] == OUTPUT
                && e.r[10] == width * height
                && e.ram[0] == [0; 16]
                && e.word(1, 0) == 0x1679a390
                && e.word(1, 4) == e.word(1, 8)
                && e.ram[3] == [0]
                && e.word(4, 0) == 0x6441ca68
                && e.word(5, 0) == 0x64425ca8
                && e.ram[6] == 5u16.to_le_bytes(),
            "grid plane, floor or table selector",
        )?;
        let product = (e.r[6] >> 1) * u32::from(scale);
        let code = log_code(table, product);
        Ok(Self {
            frame,
            writer,
            width,
            height,
            product,
            code,
            sp: e.r[13],
        })
    }

    fn cursor(&self, e: &Event, n: u32, ahead: u32) -> Result<()> {
        require(
            e.r[4] == n
                && e.r[5] == GOT
                && e.r[6] == 5
                && e.r[7] == OUTPUT
                && e.r[8] == INPUT
                && e.r[9] == OUTPUT + 2 * (n + ahead)
                && e.r[10] == self.width * self.height
                && e.r[11] == PLANE
                && e.r[13] == self.sp,
            "grid iteration or absolute address",
        )
    }

    fn cell(&self, e: &Event, n: u32) -> Result<()> {
        self.cursor(e, n, 0)?;
        require(
            e.r[0] == self.product
                && e.r[3] == u32::from(self.writer.gain)
                && if n == 1 {
                    e.r[2] == self.height
                } else {
                    e.r[1] == 0x25b4 && e.r[2] == self.code & 0xff00 && e.r[14] == 0x63babe31
                },
            "wrong grid BL input or preceding return",
        )
    }

    fn end(&self, e: &Event) -> Result<Prefix> {
        self.cursor(e, self.width * self.height, 1)?;
        let dims = self.width | self.height << 16;
        let prefix = Prefix(self.code);
        require(
            e.r[0] == self.code
                && e.r[1] == 0x25b4
                && e.r[2] == self.code & 0xff00
                && e.r[3] == self.code
                && e.r[14] == 0x63babe31
                && e.word(2, 0) == dims
                && e.word(2, 4) == dims
                && e.ram[3] == [self.writer.gain]
                && e.ram[4] == [0]
                && (0..4)
                    .all(|i| e.word(0, 4 * i) == 0x00050005 && e.word(1, 4 * i) == prefix.pair()),
            "grid exit, copies or prefix",
        )?;
        Ok(prefix)
    }
}

// These are two measured F01 trajectories. Bind the optional mixed state to
// the return between the actual QMP samples, never to a QEMU revision, frame
// number or a delay from the mode change.
fn phases(changes: &[Write], samples: &[Sample], alternate: &[&Loop]) -> Result<()> {
    let [_, preview, preview_b, rec_a, rec_b, after, settled] = samples else {
        return Err("missing grid checkpoints".into());
    };
    let sequence: Vec<_> = changes
        .iter()
        .map(|w| (w.control.mode, w.control.selector))
        .collect();
    let returned = match sequence.as_slice() {
        [(0, 0), (1, 0), (1, 10)] => false,
        [(0, 0), (1, 0), (1, 10), (0, 10), (0, 0)] => true,
        _ => return Err("unobserved grid control sequence".into()),
    };
    let inactive = [0xffffff, 0xaf];
    let preview_like = |s: &Sample, handle| {
        s.resources == [[handle, 0x1e], inactive]
            && s.counts == [4; 3]
            && s.records == [0x13e8, 0x13e8, 0x13e8, 0x14e8]
    };
    let movie = |s: &Sample| {
        s.resources == [inactive, [3, 0x17]] && s.counts == [2; 3] && s.records == [0x14e8; 4]
    };
    require(
        preview_like(preview, 2)
            && preview_like(preview_b, 2)
            && movie(rec_a)
            && movie(rec_b)
            && changes[1].frame > preview_b.frame
            && changes[2].frame <= rec_a.frame,
        "grid control outside the first Movie window",
    )?;
    if returned {
        require(
            preview_like(after, 4)
                && preview_like(settled, 4)
                && changes[3].frame > rec_b.frame
                && changes[4].frame <= after.frame
                && matches!(alternate, [g] if g.writer.frame >= changes[3].frame && g.frame <= changes[4].frame),
            "alternate grid outside the observed return",
        )?;
    } else {
        require(
            movie(after) && movie(settled) && alternate.is_empty(),
            "unexpected grid return",
        )?;
    }
    Ok(())
}

pub struct Observer<R = BufReader<File>> {
    log: Log<R>,
    digest: String,
    table: [u8; 256],
    sources: Option<Sources>,
    samples: Vec<Control>,
    cuts: Vec<Value>,
    frame: Option<u32>,
    tag: Option<Control>,
    last: Option<Write>,
    active: Option<Loop>,
    changes: Vec<Write>,
    loops: Vec<Loop>,
    linked: usize,
    writes: usize,
    overrides: usize,
}

impl Observer {
    pub fn open(root: &Path, digest: String, image: &[u8]) -> Result<Self> {
        let file = regular(&root.join("grid.jsonl"), 256 << 20)?;
        let table = image
            .get(LUT..LUT + 256)
            .ok_or("short log table")?
            .try_into()?;
        Self::new(BufReader::new(file), digest, table)
    }
}

impl<R: BufRead> Observer<R> {
    fn new(input: R, digest: String, table: [u8; 256]) -> Result<Self> {
        Ok(Self {
            log: Log::new(input, Decoder::for_profile(PROFILE, MAGIC)?),
            digest,
            table,
            sources: None,
            samples: vec![],
            cuts: vec![],
            frame: None,
            tag: None,
            last: None,
            active: None,
            changes: vec![],
            loops: vec![],
            linked: 0,
            writes: 0,
            overrides: 0,
        })
    }

    pub fn sample(&mut self, ram: &[u8], image: &[u8], s: &Sample) -> Result<()> {
        // Already size- and hash-checked. The preset bank is runtime data,
        // outside the compared executable range, as is the ROM lookup table.
        let byte = |va: usize| ram[va - ORIL];
        let word =
            |va: usize| u32::from_le_bytes(ram[va - ORIL..va - ORIL + 4].try_into().unwrap());
        let src = Sources {
            bank: byte(0x64333f2a),
            base: byte(0x64333f2e),
            alternate: byte(0x6433404e),
        };
        require(
            src == *self.sources.get_or_insert(src)
                && src.bank > 0
                && src.bank < src.base
                && src.alternate > src.base
                && log_code(&self.table, 2 * u32::from(src.base)) == 2001
                && ram[LUT..LUT + 256] == image[LUT..LUT + 256]
                && word(0x645a2554) == BANK
                && word(0x645a5bfc) == STATE
                && word(0x645a9608) == INPUT
                && word(0x645ac434) == 0x6416e348
                && word(0x645a4798) == 0x6441ca68
                && byte(0x6441ca68) == 0
                && word(0x645a676c) == 0x64425ca8
                && word(0x645a77bc) == 0x6449ab56
                && word(0x64425cf2) & 65535 == 5,
            "grid calibration differs across pauses, pointers or table",
        )?;
        let control = Control {
            mode: word(0x643f1210),
            selector: byte(0x643f1ad4),
        };
        let gain = src.choose(control)?;
        require(
            byte(0x6449df78) == gain
                && byte(0x6449df79) == src.base
                && word(0x6416ff02) & 65535 == u32::from(gain)
                && s.nonzero_grid_bytes == 0,
            "paused grid inputs or mirror",
        )?;
        self.samples.push(control);
        Ok(())
    }

    fn take(&mut self, name: &str) -> Result<Event> {
        let e = self.log.next()?.ok_or_else(|| format!("missing {name}"))?;
        if e.id != name {
            return Err(format!(
                "expected {name}, saw {} at {}",
                e.id, self.log.decoder.events
            )
            .into());
        }
        Ok(e)
    }

    fn join(&mut self, main: &Event) -> Result<Event> {
        let e = self.take(main.id)?;
        require(
            e.cpu == main.cpu && e.r == main.r && e.ram.starts_with(&main.ram),
            "observers disagree at shared instruction",
        )?;
        self.linked += 1;
        Ok(e)
    }

    fn writer_site(&mut self, name: &str, sp: u32) -> Result<Event> {
        let e = self.take(name)?;
        require(
            e.r[4] == INPUT && e.r[5] == STATE && e.r[8] == GOT && e.r[10] == BANK && e.r[13] == sp,
            "wrong coefficient writer object or stack",
        )?;
        Ok(e)
    }

    fn publish(&mut self) -> Result<()> {
        let frame = self.frame.ok_or("writer without VD_Pre")?;
        let control = self.tag.take().ok_or("writer without tag")?;
        let src = self.sources.ok_or("missing QMP calibration")?;
        let gain = src.choose(control)?;
        let e = self.take("select")?;
        let sp = e.r[13];
        require(
            e.r[2] == BANK
                && e.r[3] == u32::from(src.base)
                && e.r[4] == INPUT
                && e.r[5] == STATE
                && e.r[8] == GOT
                && e.r[10] == BANK
                && e.word(0, 0) == control.mode
                && e.ram[1] == [control.selector]
                && e.ram[2][0] == src.bank
                && e.ram[2][4] == src.base
                && e.ram[3] == [src.alternate]
                && e.word(4, 0) == BANK
                && e.ram[5] == [self.last.map_or(0, |w| w.gain), src.base],
            "coefficient control, bank or prior byte",
        )?;
        if control.mode == 1 {
            let bank = self.writer_site("bank", sp)?;
            require(
                bank.r[1] == 0 && bank.r[2] == BANK && bank.r[3] == u32::from(src.bank),
                "bank store",
            )?;
        } else {
            let base = self.writer_site("base", sp)?;
            require(
                base.r[1] == u32::MAX && base.r[2] == BANK && base.r[3] == u32::from(src.base),
                "base store",
            )?;
            // v7 reports the conditional STRB even when IT suppresses it.
            // Check CMP's operands, Z and both RAM observations independently.
            let store = self.writer_site("override", sp)?;
            let taken = control.selector == 10;
            require(
                store.r[2] == u32::from(control.selector)
                    && store.r[3] == u32::from(src.alternate)
                    && ((store.r[16] >> 30) & 1) == u32::from(taken)
                    && store.ram[0] == [src.base],
                "conditional STRB predicate or old byte",
            )?;
            self.overrides += usize::from(taken);
        }
        let picked = self.writer_site("picked", sp)?;
        let publish = self.writer_site("publish", sp)?;
        require(
            picked.ram[0] == [gain, src.base]
                && picked.ram[1] == [1]
                && picked.ram[2] == [0]
                && publish.r[1] == u32::from(gain)
                && publish.r[2] == 0x6416fec8
                && publish.r[3] == 0x6416e348
                && publish.r[14] == 0x63bae739
                && publish.ram[0] == picked.ram[0],
            "coefficient readback, guard or publication",
        )?;
        let write = Write {
            frame,
            control,
            gain,
        };
        if self.last.is_none_or(|w| w.control != control) {
            self.changes.push(write);
        }
        self.last = Some(write);
        self.writes += 1;
        Ok(())
    }

    pub fn observe(&mut self, main: &Event) -> Result<Option<Prefix>> {
        match main.id {
            "vdpre" => {
                let v = self.join(main)?;
                require(
                    self.tag.is_none()
                        && self.active.is_none()
                        && self.frame.is_none_or(|f| {
                            f.checked_add(1) == Some(v.r[0])
                                && self.last.is_some_and(|w| w.frame == f)
                        }),
                    "grid frame boundary",
                )?;
                self.frame = Some(v.r[0]);
            }
            "tag" => {
                let e = self.join(main)?;
                let control = Control {
                    mode: e.word(0, 0),
                    selector: e.ram[2][0],
                };
                self.sources
                    .ok_or("missing QMP calibration")?
                    .choose(control)?;
                require(
                    e.r[4] == INPUT
                        && e.r[5] == GOT
                        && e.r[7] == STATE
                        && self.frame.is_some()
                        && self.tag.replace(control).is_none(),
                    "coefficient tag",
                )?;
            }
            "plane" => {
                let e = self.join(main)?;
                require(
                    self.tag.is_some_and(|c| c.mode == 0) && self.active.is_none(),
                    "grid phase",
                )?;
                self.active = Some(Loop::start(
                    &e,
                    self.frame.ok_or("plane without VD_Pre")?,
                    self.last.ok_or("plane without prior writer")?,
                    &self.table,
                )?);
            }
            "grid" => {
                let run = self.active.take().ok_or("grid without plane")?;
                for n in 1..=run.width * run.height {
                    run.cell(&self.take("cell")?, n)
                        .map_err(|e| format!("cell {n}: {e}"))?;
                }
                let code = run.end(&self.join(main)?)?;
                self.loops.push(run);
                return Ok(Some(code));
            }
            "toggle" => {
                require(self.active.is_none(), "unclosed grid")?;
                self.publish()?;
            }
            _ => (),
        }
        Ok(None)
    }

    pub fn checkpoint(&mut self, s: &Sample) -> Result<()> {
        let control = *self
            .samples
            .get(self.cuts.len())
            .ok_or("missing grid RAM")?;
        let last = self.last.ok_or("cut before first writer")?;
        require(
            s.grid_bytes == Some(self.log.bytes)
                && self.frame == Some(s.frame)
                && last.control == control
                && self.tag.is_none_or(|t| t == control)
                && self.active.is_none(),
            "grid cut outside matched phase or RAM",
        )?;
        self.cuts
            .push(json!({"event":self.log.decoder.events,"frame":s.frame,
            "writer_frame":last.frame,"gain":last.gain}));
        Ok(())
    }

    pub fn finish(self, samples: &[Sample], closed: usize, tail: bool) -> Result<Value> {
        let decoder = self.log.finish(&self.digest)?;
        require(
            self.cuts.len() == crate::ROLES.len()
                && self.active.is_none()
                && self
                    .tag
                    .is_none_or(|t| self.last.is_some_and(|w| w.control == t))
                && self.loops.len() == closed + usize::from(tail)
                && closed > 0,
            "missing grid coverage",
        )?;
        let cells: u32 = self.loops.iter().map(|g| g.width * g.height).sum();
        let other: Vec<_> = self
            .loops
            .iter()
            .filter(|g| g.writer.control.selector == 10)
            .collect();
        phases(&self.changes, samples, &other)?;
        Ok(
            json!({"trace":self.digest,"events":decoder.events,"joined":self.linked,"cuts":self.cuts,
            "sources":self.sources,"writes":self.writes,"changes":self.changes,
            "conditional_writes":self.overrides,"observed_loops":self.loops.len(),
            "observed_cells":cells,"loop_in_open_tail":tail,"alternate_loops":other}),
        )
    }
}

#[cfg(test)]
mod tests;
