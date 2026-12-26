//! Optional replacement for the transport probes. Check the source of HS slot two.
use super::{half, json, word, Check, Event, Trace, Value};
const WORK: u32 = 0x643f0f38;
const SENSOR: u32 = 0x643ed99c;
const A: u32 = 0x64353570;
const AGE: u32 = 0x6449e19a;

pub fn is_site(id: &str) -> bool {
    matches!(
        id,
        "tag"
            | "counter"
            | "reset"
            | "limit"
            | "timeout"
            | "publish"
            | "pack"
            | "start"
            | "permit"
            | "accept"
            | "debug"
            | "state"
            | "report"
            | "hsFlags"
            | "hsOverride"
            | "hsRead"
            | "hsSlot"
    )
}

fn ready(age: u32, changed: bool) -> bool {
    age > 30 || (age > 12 && changed)
}

#[derive(Default)]
struct History {
    previous: Option<(u32, u32, u32, u32)>, // command, response, tag, age
    releases: Vec<(u32, u32)>,
    changed: usize,
    resets: usize,
    timeout: usize,
}

impl History {
    fn verify(&mut self, span: &[Event]) -> Check<()> {
        let get = |id: &str| {
            span.iter()
                .find(|e| e.id == id)
                .ok_or_else(|| format!("missing {id}"))
        };
        let f = get("F")?;
        let stamp = word(&f.mem[2], 0);
        let ec = half(&f.mem[0], 2);
        let tag = get("tag")?;
        let byte = tag.r[3];
        let changed = tag.r[2] != byte;
        tag.expect(&[
            (2, tag.mem[1][0].into()),
            (3, tag.mem[0][0].into()),
            (4, 0x6449d481),
            (7, WORK),
            (10, 1),
        ])?;
        require!(
            tag.mem[0][1] == 1 && changed == (word(&f.mem[4], 8) == 1),
            "tag or countdown mismatch"
        );
        let ctr = get("counter")?;
        ctr.expect(&[(0, WORK)])?;
        let m = &ctr.mem;
        let old = half(&m[0], 2);
        require!(
            m[0][..8] == get("transition")?.mem[1][..8],
            "EC command changed after transition"
        );
        let retained = half(&m[0], 6);
        require!(
            half(&m[0], 0) == ec
                && m[0][11] == u8::from(changed)
                && word(&m[1], 4) == 4
                && m[1][0] == 0
                && word(&m[2], 0) == 2
                && m[3][0] == 0
                && word(&m[4], 0) == 0,
            "unexpected response inputs"
        );
        require!(
            retained == half(&f.mem[5], 0),
            "retained response differs from the frame"
        );
        let ticks = get("limit")?;
        let age = ticks.r[4];
        ticks.expect(&[
            (0, 12),
            (1, AGE),
            (2, ec),
            (3, WORK),
            (4, ticks.mem[0][0].into()),
        ])?;
        if let Some((cmd, reply, prev_tag, count)) = self.previous {
            require!(
                (cmd, reply, prev_tag) == (old, retained, tag.r[2]),
                "broken EC tag or reply history"
            );
            require!(
                age == if old != ec { 1 } else { (count + 1).min(255) },
                "wrong age increment"
            );
        }
        let allow = u32::from(ready(age, changed));
        let result = if ec == 0x302 && allow == 0 {
            retained
        } else {
            ec
        };
        let mut expected = vec!["tag", "transition", "job", "after", "counter"];
        if old != ec {
            expected.push("reset");
            get("reset")?.expect(&[(0, 0), (1, AGE), (2, ec), (3, WORK)])?;
            self.resets += 1;
        }
        expected.extend(["limit", "timeout", "publish", "post", "pack", "start"]);
        get("timeout")?.expect(&[
            (0, u32::from(age > 12 && changed)),
            (1, 30),
            (2, ec),
            (3, WORK),
            (4, age),
        ])?;
        get("publish")?.expect(&[(0, allow), (4, WORK)])?;
        let start = get("start")?;
        let x = start.r[0];
        let y = start.r[1];
        require!(x.checked_add(0xbc) == Some(y), "wrong EC stack records");
        let pack = get("pack")?;
        pack.expect(&[(0, SENSOR), (3, allow), (4, x), (8, y)])?;
        require!(
            u32::from(pack.mem[0][0]) == allow,
            "published +0x720 missing at readback"
        );
        start.expect(&[(2, SENSOR)])?;
        require!(
            half(&start.mem[0], 0) == ec
                && half(&start.mem[0], 12) == old
                && u32::from(start.mem[0][15]) == allow
                && half(&start.mem[1], 0) == retained
                && start.mem[2][0] == if old == 0x302 { 5 } else { 0 },
            "reply selector inputs"
        );
        if ec == 0x302 {
            expected.push("permit");
            get("permit")?.expect(&[(3, allow), (4, x), (5, y), (6, 5), (8, SENSOR)])?;
            if allow == 1 {
                expected.push("accept");
                get("accept")?.expect(&[(0, 0x302), (4, x), (5, y), (6, 5)])?;
                if retained == 0x304 {
                    self.releases.push((stamp, age));
                }
            }
        }
        expected.extend([
            "debug",
            "state",
            "report",
            "converted",
            "hsFlags",
            "hsRead",
            "hsSlot",
        ]);
        let names = span.iter().map(|e| e.id).filter(|id| {
            is_site(id) || matches!(*id, "transition" | "job" | "after" | "post" | "converted")
        });
        require!(names.eq(expected), "reordered or duplicate response sites");
        get("debug")?.expect(&[(3, 0), (4, x), (5, y)])?;
        let state = get("state")?;
        state.expect(&[
            (4, x),
            (5, y),
            (6, if ec == 0x302 { 5 } else { 0 }),
            (8, SENSOR),
        ])?;
        let report = get("report")?;
        report.expect(&[(0, y), (1, SENSOR), (2, A), (3, result)])?;
        require!(
            state.mem[0] == report.mem[0]
                && half(&report.mem[0], 0) == result
                && half(&report.mem[1], 0) == retained,
            "EC output or previous A word"
        );
        let flags = get("hsFlags")?;
        flags.expect(&[(7, 0x643334e8)])?;
        require!(half(&flags.mem[0], 0) & 4 == 0, "HS source override");
        let read = get("hsRead")?;
        read.expect(&[(3, A)])?;
        require!(
            read.mem == get("converted")?.mem && half(&read.mem[0], 0) == result,
            "HS reply source"
        );
        get("hsSlot")?.expect(&[(0, 2), (1, result), (3, A)])?;
        self.previous = Some((ec, result, byte, age));
        self.changed += usize::from(changed);
        self.timeout += usize::from(age > 30 && !changed);
        Ok(())
    }
}

pub fn inspect(t: &Trace, press: bool) -> Check<Value> {
    let events = &t.events[t.cuts[0]..];
    let mut history = History::default();
    let mut prior = None;
    for (i, e) in events.iter().enumerate().filter(|(_, e)| e.id == "arm") {
        if let Some(start) = prior {
            history
                .verify(&events[start..i])
                .map_err(|s| format!("before tick {:#x}: {s}", e.r[0]))?;
        }
        prior = Some(i);
    }
    require!(
        history.releases.len() == if press { 4 } else { 0 },
        "missing return to 0x302"
    );
    Ok(
        json!({"release_frame_and_age":history.releases,"tag_changes":history.changed,
            "resets":history.resets,"unchanged_tag_past_timeout":history.timeout}),
    )
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn age_equality_does_not_pass() {
        assert!(!ready(12, true));
        assert!(ready(13, true));
        assert!(!ready(30, false));
        assert!(ready(30, true));
        assert!(ready(31, false));
    }
    #[test]
    fn four_tag_phases_preserve_twelve_to_fifteen_rejections() {
        for phase in 0..4 {
            let admitted = (1..=31).find(|n| ready(*n, (n - 1) % 4 == phase));
            assert_eq!(admitted, Some(13 + phase));
        }
    }
}
