//! Trace the gated HS calculation through the loaded and computed SVD values.
//! The field called shut(now) by the logger can differ from both active counts.
use super::{half, json, word, words, Check, Event, Trace, Value};
const F: u32 = 0x64350f04;
const S: u32 = F + 0x994;
const VECTOR: u32 = 0x6434c998;
const FLAG: u32 = 0x6435000c;
const TABLE: u32 = 0x64354470;

const OPEN: [&str; 14] = [
    "drv",
    "enabled",
    "armed",
    "nextLoad",
    "notify",
    "latched",
    "gate",
    "zmode",
    "factor",
    "product",
    "decrement",
    "old",
    "compare",
    "finish",
];

pub fn is_site(id: &str) -> bool {
    OPEN.contains(&id) || matches!(id, "logger" | "divide" | "negative")
}

#[derive(Default)]
struct Comparison {
    gated: usize,
    at_two: usize,
    at_two_rows: [usize; 3],
    distinguish: usize,
    wrong_now: usize,
    wrong_active: usize,
}

impl Comparison {
    fn verify(&mut self, span: &[Event]) -> Check<()> {
        let f = span.iter().find(|e| e.id == "F").ok_or("no frame")?;
        let data = &f.mem;
        let current = word(&data[3], 24);
        let next = word(&data[4], 24);
        let gate = data[4][36];
        require!(
            gate <= 1 && matches!(current, 2 | 4) && matches!(next, 2 | 4),
            "unseen HS inputs"
        );
        let filtered: Vec<_> = span
            .iter()
            .filter(|e| is_site(e.id) || e.id == "converted")
            .collect();
        let wanted = if gate == 0 { &OPEN[..2] } else { &OPEN[..] };
        require!(
            filtered
                .iter()
                .map(|e| e.id)
                .eq(std::iter::once("converted").chain(wanted.iter().copied())),
            "HS, compare or diagnostic order"
        );
        let e = &filtered[1..];
        e[0].expect(&[(4, VECTOR)])?;
        let vector = &e[0].mem[0];
        require!(
            word(vector, 0) == F
                && word(vector, 8) == S
                && word(vector, 12) == F + 0x266c
                && word(vector, 36) == FLAG
                && word(vector, 40) == TABLE,
            "secondary vector pointers"
        );
        e[1].expect(&[(2, 1), (3, S), (4, VECTOR)])?;
        let b = &e[1].mem;
        require!(
            word(&b[0], 0) == current && b[1][0] == 1 && word(&b[2], 0) == next && b[3][0] == gate,
            "HS inputs differ from MAIN"
        );
        if gate == 0 {
            return Ok(());
        }

        let [_, _, armed, load, notify, latched, class, mode, factor, mul, sub, old, cmp, done] = e
        else {
            return Err("missing HS sites".into());
        };
        // R2 already holds the byte loaded from [vector+0x24]+8. R3
        // still points at S. The read at S+8 is a separate context check.
        armed.expect(&[(2, 1), (3, S), (4, VECTOR)])?;
        require!(armed.mem[0][0] == 12, "changed HS context byte");
        load.expect(&[(2, word(&data[4], 8)), (3, S), (4, VECTOR)])?;
        require!(
            word(&load.mem[0], 0) == next && word(&load.mem[1], 0) == word(&data[3], 0),
            "HS next or base read"
        );
        let args = load.r[13].checked_add(0x9c).ok_or("bad HS stack")?;
        let result = load.r[13].checked_add(0x11c).ok_or("bad HS result")?;
        notify.expect(&[(0, args), (1, result), (4, VECTOR)])?;
        require!(
            words::<3>(&notify.mem[0], 0) == [word(&data[3], 0), word(&data[4], 8), next],
            "service arguments"
        );
        latched.expect(&[(0, 0x64430300), (1, TABLE + 32), (2, 8), (4, VECTOR)])?;
        class.expect(&[(0, 1), (4, VECTOR)])?;
        mode.expect(&[(2, 1), (3, S), (4, VECTOR)])?;
        require!(
            word(&mode.mem[0], 0) == current && word(&mode.mem[1], 0) == next,
            "changed shutter fields"
        );
        factor.expect(&[(0, next), (4, VECTOR), (8, 1), (9, S), (10, next)])?;
        require!(
            half(&factor.mem[0], 0) == 1
                && factor.mem[1][0] == 1
                && word(&factor.mem[2], 0) == next,
            "unexpected VD or multiplier"
        );
        mul.expect(&[(0, 1), (8, 1), (9, S), (10, next)])?;
        sub.expect(&[(0, next), (8, 1), (9, S), (10, next)])?;
        let computed = next - 1;
        old.expect(&[(0, computed), (3, TABLE), (8, computed)])?;
        let prior = half(&old.mem[0], 0);
        require!(half(&latched.mem[0], 0) == prior, "SVD changed after copy");
        cmp.expect(&[(0, computed), (3, prior), (8, computed), (10, next)])?;
        done.expect(&[(3, prior), (8, computed), (10, next)])?;
        require!(prior == computed, "unexplained SVD result");
        self.gated += 1;
        self.distinguish += usize::from(current != next);
        self.wrong_now += usize::from(prior != current - 1);
        self.wrong_active += usize::from(prior != word(&data[3], 32) - 1);
        if next == 2 {
            self.at_two += 1;
            let row = match half(&data[0], 0) {
                0x102 => 0,
                0x111 => 1,
                0x103 => 2,
                _ => return Err("unknown CS".into()),
            };
            self.at_two_rows[row] += 1;
        }
        Ok(())
    }
}

pub fn inspect(t: &Trace) -> Check<Value> {
    let events = &t.events[t.cuts[0]..];
    let starts: Vec<_> = events
        .iter()
        .enumerate()
        .filter(|(_, e)| e.id == "arm")
        .map(|(i, _)| i)
        .collect();
    let mut c = Comparison::default();
    for (i, pair) in starts.windows(2).enumerate() {
        c.verify(&events[pair[0]..pair[1]])
            .map_err(|s| format!("HS interval {i}: {s}"))?;
    }
    require!(
        c.gated != 0 && c.gated < starts.len() - 1,
        "missing comparison control"
    );
    Ok(
        json!({"compared":c.gated,"skipped":starts.len()-1-c.gated,"one":c.at_two,
        "rows_at_one":c.at_two_rows,"now_differs":c.distinguish,"predict_now_errors":c.wrong_now,
        "predict_active_errors":c.wrong_active}),
    )
}

// The same F snapshots are present in every profile. Test adjacent samples
// separately from the downstream instruction observations.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
struct Latch {
    now: u32,
    phase: u32,
    copied: u8,
    prior_count: u8,
    count: u8,
}
impl Latch {
    fn next(self, value: u32) -> Self {
        let copy = self.phase == 0;
        let now = if copy { value } else { self.now };
        let phase = if copy { value } else { self.phase } - 1;
        Self {
            now,
            phase,
            copied: u8::from(copy),
            prior_count: if copy { self.count } else { self.prior_count },
            count: self.count.wrapping_add(u8::from(phase == 0)),
        }
    }
}

pub fn latch(t: &Trace, press: bool) -> Check<Value> {
    let events = &t.events[t.cuts[0]..];
    let begin = events
        .iter()
        .position(|e| e.id == "arm")
        .ok_or("no first tick")?;
    let end = events
        .iter()
        .rposition(|e| e.id == "arm")
        .ok_or("no last tick")?;
    let mut previous: Option<(Latch, u32)> = None;
    let (mut copies, mut held, mut wrong, mut changes, mut interval, mut low) = (0, 0, 0, 0, 0, 0);
    let mut accepted = Vec::<usize>::new();
    let mut active = false;
    let mut phases = Vec::new();
    let mut wrong_gate = 0usize;
    for frame in events[begin..end].iter().filter(|e| e.id == "F") {
        let b = &frame.mem;
        let value = word(&b[4], 24);
        let x = Latch {
            now: word(&b[3], 24),
            phase: word(&b[4], 32),
            copied: b[3][29],
            prior_count: b[3][28],
            count: b[4][28],
        };
        let gate = x.phase == 0;
        require!(
            x.phase <= 3
                && matches!(x.now, 2 | 4)
                && matches!(value, 2 | 4)
                && b[4][36] == u8::from(gate),
            "unseen countdown or gate"
        );
        if let Some((old, next)) = previous {
            require!(
                old.next(next) == x,
                "failed HS latch prediction at {}",
                word(&b[2], 0)
            );
            wrong += usize::from(next != x.now);
            changes += usize::from(x.now != old.now);
        }
        previous = Some((x, value));
        copies += usize::from(gate);
        wrong_gate += usize::from(gate != (word(&b[4], 8) == 0));
        held += usize::from(x.now == 2);
        interval += 1;
        if value == 2 {
            if !active {
                accepted.push(0);
                phases.push(x.phase);
            }
            *accepted.last_mut().unwrap() += usize::from(gate);
            low += usize::from(gate);
        }
        active = value == 2;
    }
    require!(
        accepted.len() == if press { 4 } else { 0 },
        "unexpected count of short pulses"
    );
    Ok(json!({
        "complete": interval,
        "latch_open": copies,
        "next_two_open": low,
        "open_per_pulse": accepted,
        "start_phases": phases,
        "countdown_gate_errors": wrong_gate,
        "now_two": held,
        "now_changes": changes,
        "unconditional_copy_errors": wrong
    }))
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn only_a_zero_phase_copies_the_pulse() {
        let x = Latch {
            now: 4,
            phase: 2,
            copied: 0,
            prior_count: 254,
            count: 254,
        };
        let first = x.next(2);
        let second = first.next(2);
        assert_eq!((second.now, second.phase, second.count), (4, 0, 255));
        assert_eq!(second.next(4).now, 4);
        let picked = second.next(2);
        assert_eq!(
            (picked.now, picked.phase, picked.copied, picked.prior_count),
            (2, 1, 1, 255)
        );
        let next = picked.next(4);
        assert_eq!((next.now, next.phase, next.count), (2, 0, 0));
        assert_eq!(next.next(4).now, 4);
    }
    fn event(id: &'static str, registers: &[(usize, u32)], mem: Vec<Vec<u8>>) -> Event {
        let mut r = [0; 17];
        for &(i, v) in registers {
            r[i] = v;
        }
        Event { id, cpu: 0, r, mem }
    }

    fn hs_window() -> Vec<Event> {
        fn data(words: &[u32]) -> Vec<u8> {
            words.iter().flat_map(|x| x.to_le_bytes()).collect()
        }
        let mut f = vec![vec![]; 5];
        f[0] = data(&[0x111]);
        f[3] = data(&[4, 0, 0, 0, 0, 0, 4, 0, 4]);
        f[4] = data(&[0, 0, 0, 0, 0, 0, 2, 0, 0, 1]);
        let vector = data(&[F, 0, S, F + 0x266c, 0, 0, 0, 0, 0, FLAG, TABLE]);
        vec![
            event("F", &[], f),
            event("converted", &[], vec![]),
            event("drv", &[(4, VECTOR)], vec![vector]),
            event(
                "enabled",
                &[(2, 1), (3, S), (4, VECTOR)],
                vec![data(&[4]), vec![1], data(&[2]), vec![1]],
            ),
            event("armed", &[(2, 1), (3, S), (4, VECTOR)], vec![vec![12]]),
            event(
                "nextLoad",
                &[(3, S), (4, VECTOR)],
                vec![data(&[2]), data(&[4])],
            ),
            event(
                "notify",
                &[(0, 0x9c), (1, 0x11c), (4, VECTOR)],
                vec![data(&[4, 0, 2])],
            ),
            event(
                "latched",
                &[(0, 0x64430300), (1, TABLE + 32), (2, 8), (4, VECTOR)],
                vec![data(&[1, 0])],
            ),
            event("gate", &[(0, 1), (4, VECTOR)], vec![]),
            event(
                "zmode",
                &[(2, 1), (3, S), (4, VECTOR)],
                vec![data(&[4]), data(&[2])],
            ),
            event(
                "factor",
                &[(0, 2), (4, VECTOR), (8, 1), (9, S), (10, 2)],
                vec![vec![1, 0], vec![1], data(&[2])],
            ),
            event("product", &[(0, 1), (8, 1), (9, S), (10, 2)], vec![]),
            event("decrement", &[(0, 2), (8, 1), (9, S), (10, 2)], vec![]),
            event("old", &[(0, 1), (3, TABLE), (8, 1)], vec![vec![1, 0]]),
            event("compare", &[(0, 1), (3, 1), (8, 1), (10, 2)], vec![]),
            event("finish", &[(3, 1), (8, 1), (10, 2)], vec![]),
        ]
    }

    #[test]
    fn a_known_difference_between_now_and_next_identifies_the_operand() {
        let mut inputs = hs_window();
        let mut result = Comparison::default();
        result.verify(&inputs).unwrap();
        assert_eq!(
            (result.gated, result.wrong_now, result.wrong_active),
            (1, 1, 1)
        );
        assert_eq!(result.at_two_rows, [0, 1, 0]);
        inputs[14].r[8] = 3;
        assert!(result.verify(&inputs).is_err());
        inputs[14].r[8] = 1;
        inputs[13].mem[0][0] = 3;
        assert!(result.verify(&inputs).is_err());
    }

    #[test]
    fn diagnostic_or_inconsistent_gate_rejects_the_span() {
        let mut inputs = hs_window();
        inputs.insert(15, event("logger", &[], vec![]));
        let mut result = Comparison::default();
        assert!(result.verify(&inputs).is_err());
        inputs.truncate(4);
        assert!(result.verify(&inputs).is_err());
        inputs[0].mem[4][36] = 0;
        assert!(result.verify(&inputs).is_err());
        inputs[3].mem[3][0] = 0;
        result.verify(&inputs).unwrap();
        assert_eq!(result.gated, 0);
    }
}
