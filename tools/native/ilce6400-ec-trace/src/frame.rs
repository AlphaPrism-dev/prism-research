//! One closed interval between successive original frame-handler entries.
use crate::{event::Event, require, Result};
use serde::Serialize;

const F: u32 = 0x64350f04;
const S: u32 = 0x643f07bc;
const AUX: u32 = F + 0x266c;
const STAGE: u32 = 0x643e7204;
const WORDS: [usize; 6] = [4, 0x10, 0x14, 0x18, 0x1c, 0x20];

pub type Words = [u32; 4];
pub type Counts = [u32; 6];

#[derive(Default, Serialize)]
pub struct Totals {
    pub frames: usize,
    pub transitions: Vec<Transition>,
    pub pairs: usize,
    pub changed_inputs: usize,
    pub changed_counts: usize,
    pub writer_pairs: usize,
    pub held_tags: usize,
    pub changed_tag_queries: usize,
    pub grid_calls: usize,
    pub register_reads: usize,
    pub direct_copies: usize,
    pub floor_paths: usize,
    pub selection_exceptions: usize,
    pub old_word_exceptions: usize,
    pub parity_ones: usize,
    pub secondary_calls: usize,
    pub concurrent_starts: usize,
    pub timer_setup_after_vd_pre: usize,
    pub three_subdivisions: usize,
    pub reloads: usize,
    pub countdown_holds: usize,
    pub mode_writes: usize,
    pub adjustments: Vec<[u32; 4]>,
    pub field_counterexamples: Vec<[u32; 4]>,
    pub distinct_source_exceptions: usize,
    pub distinct_clamp_exceptions: usize,
    pub early_starts_on_sender_cpu: usize,
    pub lag_comparisons: usize,
    pub lag_mismatches: [usize; 3],
}

#[derive(Debug, Copy, Clone, PartialEq, Eq)]
pub struct State {
    armed: u32,
    old: u32,
    active: u32,
    remaining: u32,
}

pub struct Frame {
    pub number: u32,
    pub slot: u32,
    pub entry: State,
    pub exit: State,
    pub displayed: [u32; 3],
    pub before: Words,
    pub inputs: Words,
    pub consumed: Counts,
    pub produced: Counts,
}

#[derive(Serialize)]
pub struct Transition {
    pub number: u32,
    pub inputs: Words,
    pub produced: Counts,
    pub same_frame: [u32; 3],
    pub next_frame: [u32; 3],
}

impl Totals {
    pub fn compare_lags(&mut self, a: &Frame, b: &Frame, c: &Frame) {
        self.lag_comparisons += 1;
        for (lag, window) in [a, b, c].into_iter().enumerate() {
            self.lag_mismatches[lag] += usize::from(a.produced != window.consumed);
        }
    }

    pub fn adjacent(&mut self, a: &Frame, b: &Frame) -> Result<()> {
        require(
            b.number == a.number.wrapping_add(1),
            "frame number discontinuity",
        )?;
        require(b.slot == (a.slot ^ 1), "slot did not alternate")?;
        require(
            a.exit == b.entry,
            "countdown or history changed between frames",
        )?;
        require(
            a.inputs == b.before,
            "next dispatch did not retain the last record pair",
        )?;
        require(
            a.produced == b.consumed,
            "next selector did not receive all six words",
        )?;
        self.pairs += 1;
        self.old_word_exceptions += usize::from(b.exit.old != a.displayed[0]);
        self.changed_inputs += usize::from(a.inputs != a.before);
        if a.produced != a.consumed {
            self.changed_counts += 1;
            if self.transitions.len() < 32 {
                self.transitions.push(Transition {
                    number: a.number,
                    inputs: a.inputs,
                    produced: a.produced,
                    same_frame: a.displayed,
                    next_frame: b.displayed,
                });
            }
        }
        Ok(())
    }
}

struct Cursor<'a>(&'a [&'a Event]);

impl<'a> Cursor<'a> {
    fn at(&self, name: &str) -> bool {
        self.0.first().is_some_and(|e| e.id == name)
    }

    fn take(&mut self, name: &str) -> Result<&'a Event> {
        let (e, tail) = self
            .0
            .split_first()
            .ok_or_else(|| format!("missing {name}"))?;
        if e.id != name {
            return Err(format!("expected {name}, saw {}", e.id).into());
        }
        self.0 = tail;
        Ok(e)
    }

    fn optional(&mut self, name: &str) -> bool {
        if !self.at(name) {
            return false;
        }
        self.0 = &self.0[1..];
        true
    }
}

pub fn words(e: &Event, i: usize) -> Counts {
    WORDS.map(|offset| e.word(i, offset))
}

/// Check the absolute object, in addition to the register-relative address
/// verified by the decoder. This applies even to the last open interval.
pub fn observation_base(e: &Event) -> Result<()> {
    let (register, address) = match e.id {
        "shutter" | "putC" | "modeA" | "modeB" | "previous" | "countIn" | "loaded" | "reload" => {
            (3, F)
        }
        "putA" | "countdown" | "gate" => (6, F),
        "dispatch" => (3, S),
        "doneA" | "doneB" => (4, S),
        "auxActive" | "auxFloor" | "converted" => (5, AUX),
        "tag" => (7, 0x643f0f38),
        "inputTag" => (4, 0x6449d481),
        "query" => (4, 0x643e89f4),
        "shared" => (0, 0x62e70600),
        "adcWords" => (3, 0x6441506c),
        "plane" => (0, 0x7679a390),
        "grid" => (7, 0x643ea174),
        "release" => (0, STAGE + 0xbc),
        "issue" => (0, 0x6434cc3c),
        "submit" => (0, 0x643e89d8),
        _ => return Ok(()),
    };
    require(
        e.r[register] == address,
        "unexpected absolute observation base",
    )
}

impl State {
    fn advance(self) -> State {
        let reload = self.armed == 1;
        let old = if reload { self.active } else { self.old };
        let remaining = if reload { old } else { self.remaining }.saturating_sub(1);
        State {
            armed: u32::from(remaining == 0),
            old,
            remaining,
            ..self
        }
    }

    fn start(c: &mut Cursor, total: &mut Totals) -> Result<Self> {
        let input = c.take("countIn")?;
        let state = State {
            armed: input.r[2],
            old: input.word(1, 0),
            active: input.word(2, 0),
            remaining: input.word(3, 0),
        };
        require(
            input.r[3] == F && state.armed < 2 && state.armed == u32::from(input.ram[0][0]),
            "countdown arm byte",
        )?;
        let count = if state.armed == 1 {
            let reload = c.take("reload")?;
            require(
                reload.r[3] == F
                    && reload.r[1] == state.active
                    && reload.word(0, 0) == state.active,
                "active count reload",
            )?;
            total.reloads += 1;
            state.active
        } else {
            total.countdown_holds += 1;
            state.remaining
        };
        let loaded = c.take("loaded")?;
        require(
            loaded.r[3] == F && count == loaded.r[2] && count == loaded.word(0, 0),
            "count before decrement",
        )?;
        Ok(state)
    }

    fn gate(&self, c: &mut Cursor) -> Result<()> {
        let read = c.take("countdown")?;
        let store = c.take("gate")?;
        require(
            read.r[6] == F
                && self.remaining == read.r[3]
                && self.remaining == read.word(0, 0)
                && self.old == read.word(1, 0),
            "countdown or previous word",
        )?;
        require(
            store.r[6] == F && store.r[2] == self.armed && store.r[3] == store.word(0, 0),
            "VD_Pre selector producer",
        )?;
        Ok(())
    }

    fn update_mode(&mut self, c: &mut Cursor, frame: u32, total: &mut Totals) -> Result<()> {
        while c.at("mode") {
            let call = c.take("mode")?;
            // Only admit the observed UpdateModeState caller branches.
            // 0x6392337c is a separate, unqualified writer.
            let new = match (call.r[2], call.r[14]) {
                (0xaee, 0x639289bb) if call.r[1] == 1 => self.remaining,
                (0xaba, 0x63928999) if call.r[1] == 0 && frame & 1 == 1 && self.remaining != 0 => 1,
                (0xac1, 0x63928999) if call.r[1] == 0 && frame & 1 == 0 => 0,
                _ => {
                    return Err(format!(
                        "unsupported UpdateModeState request {:#x} at LR {:#x}",
                        call.r[2], call.r[14]
                    )
                    .into())
                }
            };
            let store = c.take("modeB")?;
            require(
                call.r[0] == new
                    && store.r[4] == new
                    && store.r[3] == F
                    && store.word(0, 0) == self.remaining,
                "mode request, old count or store mismatch",
            )?;
            total.mode_writes += 1;
            if self.remaining != new {
                total
                    .adjustments
                    .push([frame, call.r[2], self.remaining, new]);
            }
            self.remaining = new;
            self.armed = u32::from(new == 0);
        }
        Ok(())
    }
}

fn display(c: &mut Cursor, total: &mut Totals) -> Result<([u32; 3], u32, Counts, u32)> {
    let a = c.take("putA")?;
    let b = c.take("putB")?;
    require(a.r[6] == F && b.r[8] == F, "wrong A or B destination")?;
    let mut third = a.r[0];
    let mut floor_path = None;
    if c.at("copy3") {
        let direct = c.take("copy3")?;
        require(
            direct.r[3] == F && direct.r[2] == third,
            "direct copy differs from A",
        )?;
        total.direct_copies += 1;
    } else {
        let current = c.optional("useCur");
        if !current {
            c.take("useOld")?;
        }
        let prev = c.take("previous")?;
        let source = if current { a.r[0] } else { prev.word(1, 0) };
        require(
            prev.r[3] == F && prev.ram[0][0] == u8::from(current) && prev.r[0] == source,
            "selected word or selector bit disagrees",
        )?;
        c.take("floorA")?;
        let floor = c.take("beforeFloor")?;
        require(floor.r[0] == source.min(2), "unexpected clamp")?;
        let count = floor.r[0].max(floor.r[3]);
        if count > 1 {
            let parity = c.take("parity")?;
            let rounded = count.checked_add(1).ok_or("count overflow")? & !1;
            require(parity.r[0] == rounded, "rounded count")?;
            let odd = parity.r[2].wrapping_add(parity.r[3]) & 1;
            third = if odd == 0 { rounded } else { 1 };
            total.parity_ones += odd as usize;
            floor_path = Some((current, prev, floor, Some(parity)));
        } else {
            third = count;
            floor_path = Some((current, prev, floor, None));
        }
        let store = c.take("putC")?;
        require(store.r[3] == F && third == store.r[0], "next count store")?;
        total.floor_paths += 1;
    }
    let s = c.take("shutter")?;
    let field = s.word(2, 12);
    let consumed = words(s, 3);
    let out = [a.r[0], b.r[0], third];
    require(
        s.r[3] == F && out == [s.word(0, 0), s.word(0, 12), s.word(1, 0)],
        "three count readbacks",
    )?;
    if let Some((current, prev, floor, parity)) = floor_path {
        require(
            prev.word(1, 0) == s.word(4, 0) && prev.ram[0] == s.ram[5] && floor.r[3] == consumed[2],
            "selector state changed before readback",
        )?;
        if let Some(p) = parity {
            require(p.r[2] == s.word(6, 0) && p.r[3] == field, "phase operands")?;
        }
        if current != (field == 0) {
            total.selection_exceptions += 1;
            let old = s.word(4, 0);
            total.distinct_source_exceptions += usize::from(old != a.r[0]);
            total.distinct_clamp_exceptions += usize::from(old.min(2) != a.r[0].min(2));
        }
    }
    Ok((out, field, consumed, s.word(4, 0)))
}

fn writer(c: &mut Cursor, first: bool) -> Result<[u32; 2]> {
    let (a, b, base, reg) = if first {
        ("first", "doneA", S + 0x200, 14)
    } else {
        ("second", "doneB", S + 0x280, 7)
    };
    let src = c.take(a)?;
    let dest = c.take(b)?;
    require(
        src.r[reg] == base && dest.r[4] == S && (0..4).all(|i| src.r[i] == dest.word(0, 4 * i)),
        "record store differs from readback",
    )?;
    Ok([dest.half(0, 4), dest.half(0, 12)])
}

fn job(
    c: &mut Cursor,
    total: &mut Totals,
    observed: Option<crate::grid::Prefix>,
) -> Result<(u32, Words, Words)> {
    c.take("shadow")?;
    let shared = c.take("shared")?;
    require(
        shared.r[0] == 0x62e70600 && shared.ram[0][0] == 0,
        "external status byte",
    )?;
    let adc = c.take("adcWords")?;
    require(
        adc.r[3] == 0x6441506c
            && [0, 4, 6, 8]
                .into_iter()
                .all(|i| adc.ram[0][i..i + 2] == [255, 3]),
        "ADC result outside this boot profile",
    )?;
    c.take("ecvd")?;
    if c.at("cam352") {
        require(
            c.take("cam352")?.r[0] == 0 && c.take("cam35b")?.r[0] == 0,
            "model status extraction",
        )?;
        total.register_reads += 1;
    }
    let issue = c.take("issue")?;
    let send = c.take("submit")?;
    let entry = c.take("job")?;
    require(
        issue.r[0] == 0x6434cc3c && issue.r[2] == 4 && issue.word(1, 0) == 0x63d26cb5,
        "completion descriptor",
    )?;
    require(
        send.r[0] == 0x643e89d8
            && send.word(0, 0) == 0x63cd60bb
            && send.word(0, 8) == 0x63b8c7e5
            && entry.r[3] == send.word(0, 8),
        "submitted job descriptor",
    )?;
    let w = c.take("wrapper")?;
    let start = c.take("work")?;
    require(
        w.r[0] == STAGE
            && w.r[2] < 2
            && w.r[1] == 0x643e72d8 + 0xb80 * w.r[2]
            && start.r[..2] == w.r[..2],
        "alternating job arguments",
    )?;
    let source = c.take("inputTag")?;
    let tag = c.take("tag")?;
    let hold = c.optional("hold");
    require(
        source.r[4] == 0x6449d481
            && tag.r[7] == 0x643f0f38
            && u32::from(source.ram[0][0]) == tag.r[3]
            && u32::from(tag.ram[1][0]) == tag.r[2]
            && hold == (tag.r[2] == tag.r[3]),
        "sequence tag comparison",
    )?;
    total.held_tags += usize::from(hold);
    let dispatch = c.take("dispatch")?;
    require(dispatch.r[3] == S, "unknown record directory")?;
    let before = [
        dispatch.half(0, 4),
        dispatch.half(0, 12),
        dispatch.half(1, 4),
        dispatch.half(1, 12),
    ];
    if c.at("plane") {
        let plane = c.take("plane")?;
        let grid = c.take("grid")?;
        // The v4 trace has no multiplier observation. Only a fully joined
        // supplemental loop can supply a calculated prefix for this interval.
        let expected = observed.map_or(0x07d107d1, |code| code.pair());
        require(
            !hold
                && plane.r[0] == 0x7679a390
                && plane.ram[0] == [0; 16]
                && grid.r[7] == 0x643ea174
                && (0..4)
                    .all(|i| grid.word(0, 4 * i) == 0x00050005 && grid.word(1, 4 * i) == expected),
            "grid prefix",
        )?;
        total.grid_calls += 1;
    } else {
        require(observed.is_none(), "grid outside job")?;
    }
    if c.at("query") {
        let query = c.take("query")?;
        let current = c.take("current")?;
        require(
            !hold
                && query.r[4] == 0x643e89f4
                && current.r[0] == 0x643e8b32
                && query.r[0] == (current.r[3] & 0xffff),
            "query writer",
        )?;
        total.changed_tag_queries += 1;
    } else {
        c.optional("current");
    }
    let inputs = if c.at("first") {
        let [a, b] = writer(c, true)?;
        let [d, e] = writer(c, false)?;
        total.writer_pairs += 1;
        [a, b, d, e]
    } else {
        before
    };
    require(c.take("toggle")?.r[3] == w.r[2], "wrong completed slot")?;
    let release = c.take("release")?;
    let cb = c.take("callback")?;
    require(
        release.r[0] == STAGE + 0xbc
            && release.r[1] == 4
            && release.ram[0] == issue.ram[1]
            && cb.r[0] == 4
            && cb.r[3] == 0x63d3cecd
            && cb.r[3] == release.word(0, 8),
        "callback or descriptor mismatch",
    )?;
    Ok((w.r[2], before, inputs))
}

/// Only the 60 Hz family column and one secondary code occur in this run.
/// Index 63 is the saturation result. Its threshold is never consulted.
pub fn table(image: &[u8]) -> Result<[u32; 63]> {
    const START: usize = 0x63e6ac30 - 0x635c6000;
    let data = image
        .get(START..START + 63 * 6)
        .ok_or("short EC threshold table")?;
    let levels = std::array::from_fn(|i| u16::from_le_bytes([data[6 * i], data[6 * i + 1]]) as u32);
    require(
        levels.windows(2).all(|p| p[0] > p[1]),
        "non-descending thresholds",
    )?;
    Ok(levels)
}

fn lookup(c: &mut Cursor, levels: &[u32; 63], code: u32, lr: u32) -> Result<(u32, u32)> {
    let entry = c.take("lookup")?;
    require(
        entry.r[..3] == [code, 0, 0] && entry.r[14] == lr,
        "EC call site, halfword or mode flags",
    )?;
    let result = match code {
        0..=0x16e7 => {
            let count = levels
                .iter()
                .position(|v| code >= *v)
                .map_or(64, |i| i as u32 + 1);
            let store = c.take("n")?;
            require(
                store.r[0] == count && store.r[5] == entry.r[3],
                "count or output pointer",
            )?;
            (count, 0)
        }
        0x19e8..=0x1a39 => (0, 4),
        _ => return Err(format!("unmeasured secondary input {code:#x}").into()),
    };
    require(c.take("flag")?.r[3] == result.1, "wrong secondary code")?;
    Ok(result)
}

fn convert(c: &mut Cursor, total: &mut Totals, levels: &[u32; 63], codes: Words) -> Result<Counts> {
    let (a, status) = lookup(c, levels, codes[0], 0x63db8d1f)?;
    let (minimum, floor_code) = lookup(c, levels, codes[2], 0x63db8dc9)?;
    let (other, other_code) = lookup(c, levels, codes[3], 0x63db8dc9)?;
    let active = c.take("auxActive")?;
    let floor = c.take("auxFloor")?;
    require(
        active.r[5] == AUX
            && active.r[11] == a
            && floor.r[5] == AUX
            && floor.r[3] == minimum.max(1),
        "active or minimum store",
    )?;
    let (pending, pending_code) = lookup(c, levels, codes[1], 0x63b9f347)?;
    let from_active = c.optional("held");
    let store = c.take("pending")?;
    let readback = c.take("converted")?;
    let selected = if from_active { a } else { pending };
    require(
        store.r[1] == selected && store.r[5] == AUX && readback.r[5] == AUX,
        "pending source or destination",
    )?;
    require(
        [status, floor_code, other_code, pending_code] == [0; 4]
            || [status, floor_code, other_code, pending_code] == [4, 4, 0, 0],
        "unsupported secondary combination",
    )?;
    total.secondary_calls += usize::from(status != 0) + usize::from(floor_code != 0);
    let actual = words(readback, 0);
    require(
        actual == [a, status, minimum.max(1), selected, 0, other.max(1)],
        "six EC outputs",
    )?;
    Ok(actual)
}

pub fn analyze(
    events: &[Event],
    totals: &mut Totals,
    levels: &[u32; 63],
    observed: Option<crate::grid::Prefix>,
) -> Result<Frame> {
    // The send return can follow the start of the other task. Also allow
    // subdivision notifications from the main task between job instructions.
    let main: Vec<_> = events
        .iter()
        .filter(|e| e.id == "main")
        .map(|e| e.r[0])
        .collect();
    require(
        main == [0, 1, 2, 3] || main == [0, 1, 2],
        "unexpected main task subdivisions",
    )?;
    let index = |k: &str| {
        events
            .iter()
            .position(|e| e.id == k)
            .ok_or_else(|| format!("missing {k}"))
    };
    // The IRQ publishes MAIN work before it reaches the EC arm site.
    // Other cores can enter VD_Pre before that site is observed.
    let setup = index("start")?;
    let arm = index("arm")?;
    let post = index("post")?;
    require(
        events.iter().filter(|e| e.id == "start").count() == 1
            && arm < index("loaded")?
            && index("loaded")? < setup
            && setup < post
            && events[arm].cpu == events[setup].cpu
            && events[arm].cpu == events[post].cpu,
        "timer setup on the interrupt CPU",
    )?;
    require(
        index("main")? < index("vdpre")?,
        "missing first MAIN callback",
    )?;
    totals.timer_setup_after_vd_pre += usize::from(setup > index("vdpre")?);
    totals.three_subdivisions += usize::from(main.len() == 3);
    let returned = index("submitted")?;
    require(
        events.iter().filter(|e| e.id == "submitted").count() == 1
            && events[returned].r[0] == 1
            && index("submit")? < returned
            && returned < index("post")?,
        "job submission return",
    )?;
    if index("job")? < returned {
        totals.concurrent_starts += 1;
        totals.early_starts_on_sender_cpu +=
            usize::from(events[index("job")?].cpu == events[index("submit")?].cpu);
    }
    let sequence: Vec<_> = events
        .iter()
        .filter(|e| !matches!(e.id, "main" | "submitted" | "start"))
        .collect();
    let mut c = Cursor(&sequence);
    let tick = c.take("arm")?.r[0];
    let entry = State::start(&mut c, totals)?;
    let vd = c.take("vdpre")?;
    let number = vd.r[0];
    let mut exit = entry.advance();
    exit.update_mode(&mut c, number, totals)?;
    exit.gate(&mut c)?;
    let (displayed, field, consumed, old) = display(&mut c, totals)?;
    let s = &events[index("shutter")?];
    exit.active = displayed[0];
    require(
        exit.old == old && exit.armed == u32::from(s.ram[5][0]),
        "selector readback",
    )?;
    if exit.armed != u32::from(field == 0)
        && totals.field_counterexamples.len() < 4
        && !events.iter().any(|e| e.id == "copy3")
    {
        totals
            .field_counterexamples
            .push([number, field, exit.remaining, exit.armed]);
    }
    require(
        vd.r[3] == 0x63927135
            && s.word(2, 0) == number
            && s.word(2, 8) == tick
            && field == number & 1,
        "VD_Pre frame, field or clock",
    )?;
    let (slot, before, inputs) = job(&mut c, totals, observed)?;
    let alarm = c.take("post")?;
    let down = c.take("down")?;
    require(
        alarm.r[3] == 0x6392542d
            && alarm.r[0] == tick.wrapping_add(12000)
            && down.r[0] == number
            && down.r[3] == 0x63921ad5,
        "EC timer or receiver",
    )?;
    let produced = convert(&mut c, totals, levels, inputs)?;
    require(c.0.is_empty(), "extra events after the EC publication")?;
    totals.frames += 1;
    Ok(Frame {
        number,
        slot,
        entry,
        exit,
        displayed,
        before,
        inputs,
        consumed,
        produced,
    })
}

#[cfg(test)]
mod tests;
