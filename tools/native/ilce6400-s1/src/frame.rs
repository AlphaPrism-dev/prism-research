//! Follow each complete arm-to-arm interval across the main, EC and timer contexts.
use super::{half, json, records, word, words, Check, Event, Trace, Value, BASE};

const F: u32 = 0x64350f04;
const A: u32 = F + 0x266c;
const S: u32 = F + 0x994;
const VECTOR: u32 = 0x6434ca54;
const WORK: u32 = 0x643f0f38;
const BUF: u32 = 0x643f07bc;
const CODES: u32 = 0x643ebb5c;
const SENSOR: u32 = 0x643ed99c;

pub fn aux(b: &[u8]) -> [u32; 6] {
    [4, 16, 20, 24, 28, 32].map(|off| word(b, off))
}
pub fn settings(b: &[u8], start: usize) -> [u32; 5] {
    [0xac, 0xbc, 0xc0, 0xc4, 0xc8].map(|p| word(b, p - start))
}
fn descriptor(index: u32) -> (u32, u32, u32) {
    match index {
        3 => (0x64565138, 0x63dbdc3d, 0x63bb3b81),
        4 => (0x645651bc, 0x63dbde77, 0x63dbdee3),
        5 => (0x645650a0, 0x63bb2531, 0x63bb25c1),
        _ => unreachable!("only the three measured EC states"),
    }
}

// Keep all four calls and stores, including repeated operand values.
fn order(alt: bool, rate: bool) -> Vec<&'static str> {
    let mut ids = vec!["arm", "begin", "fetch", "row", "cs"];
    if rate {
        ids.push("rate");
    }
    ids.extend([
        "hint",
        "source",
        if alt { "other" } else { "main" },
        "pick",
        "current",
        "pending",
        "lower",
        if alt { "otherBound" } else { "normalBound" },
        "floor",
        "phase",
        "result",
        "F",
        "transition",
        "override",
        "job",
        "writerA",
    ]);
    if !alt {
        ids.push("writerB");
    }
    ids.extend([
        "after",
        "post",
        "lookup",
        "resN",
        "lookup",
        "resN",
        "lookup",
        "resN",
        "cmpB",
        "lookup",
        "resN",
        "converted",
    ]);
    ids
}

fn threshold(image: &[u8], code: u32) -> u32 {
    (1..=63)
        .find(|n| half(image, 0x63e6ac30 - BASE + 6 * (*n - 1) as usize) <= code)
        .unwrap_or(64)
}

#[derive(Clone, Copy, Debug, PartialEq)]
struct Frame {
    stamp: u32,
    cs: u32,
    ec: u32,
    reply: u32,
    index: u32,
    gen: u32,
    eye: u32,
    rate: bool,
    field: u32,
    before: [u32; 6],
    after: [u32; 6],
    floor: u32,
    new: bool,
}
fn verify(
    v: &[&Event],
    image: &[u8],
    prev: Option<Frame>,
    partial: bool,
    head: bool,
    details: bool,
) -> Check<Frame> {
    let last = v.iter().find(|e| e.id == "F");
    require!(partial || last.is_some(), "missing F");
    let (cs, gen, eye, field, phase, tick, stamp) = if let Some(e) = last {
        let b = &e.mem;
        let menu = settings(&b[6], 0xac);
        require!(
            menu == [1, 0, 0, 0, 0] || menu == [1, 1, 0, 0, 1],
            "unexpected menu words"
        );
        require!(
            [word(&b[7], 0), word(&b[8], 0), word(&b[9], 0)] == [3, 1996, 800],
            "active profile changed"
        );
        let [stamp, echo, tick, field] = words(&b[2], 0);
        require!(
            stamp == echo && field < 2 && stamp > 0 && stamp < u32::MAX,
            "frame number or field"
        );
        (
            half(&b[0], 0),
            word(&b[0], 24),
            menu[4],
            field,
            word(&b[4], 32),
            tick,
            stamp,
        )
    } else {
        // Partial edges are always settled monitor preview in this route.
        (
            0x102,
            prev.map_or(1, |f| f.gen),
            0,
            0,
            0,
            0,
            prev.map_or(0, |f| f.stamp + 1),
        )
    };
    require!(
        !partial || (cs == 0x102 && eye == 0),
        "transition in incomplete edge"
    );
    let (ec, index) = match cs {
        0x102 => (0x302, 3),
        0x111 => (0x303, 4),
        0x103 => (0x304, 5),
        _ => return Err(format!("unseen CS {cs:#x}")),
    };
    let prior = prev.map_or(3, |f| f.index);
    let offset = 0x63e1f978 - BASE + (cs as usize & 255) * 12;
    let row = &image[offset..offset + 12];
    let alt = row[2] & 0x80 != 0;
    let rate = row[4] & 2 != 0 && eye == 0;
    let hint = 2 * u32::from(rate);
    let names = order(alt, rate);
    let names = if details {
        records::expand(names, alt)
    } else {
        names
    };
    require!(
        v.len() <= names.len() && (partial || v.len() == names.len()),
        "wrong number of frame sites"
    );
    let start = if head { names.len() - v.len() } else { 0 };
    let expected = &names[start..start + v.len()];
    require!(
        v.iter().map(|e| e.id).eq(expected.iter().copied()),
        "missing, repeated or reordered site in frame {stamp}"
    );
    let prior_reply = prev.map_or(0x302, |f| f.reply);
    let before = prev.map_or([4, 0, 4, 4, 0, 2], |f| f.after);
    let floor = before[if alt { 5 } else { 2 }];
    let (old, change, _) = descriptor(prior);
    let (now, _, job) = descriptor(index);
    let banks = records::Banks::new(index);
    let codes = banks.codes();
    let counts = codes.map(|c| threshold(image, c));
    let after = [counts[0], 0, counts[1], counts[3], 0, counts[2]];
    let mut calls = names[..start].iter().filter(|&&id| id == "lookup").count();
    let mut new = false;
    let mut reply = prior_reply;
    let mut picks = names[..start]
        .iter()
        .filter(|&&id| id == "selectEight")
        .count();
    let mut neighbor = records::Neighbor::default();
    for e in v {
        let b = &e.mem;
        match e.id {
            "arm" => {
                e.expect(&[(1, e.r[0]), (3, 0x63924a39)])?;
                require!(last.is_none() || e.r[0] == tick, "wrong callback tick");
            }
            "begin" | "post" => {
                let pc = if e.id == "begin" {
                    0x63927135
                } else {
                    0x63921ad5
                };
                e.expect(&[(1, e.r[0]), (3, pc)])?;
                require!(stamp == 0 || e.r[0] == stamp, "wrong {} number", e.id);
            }
            "fetch" => e.expect(&[(0, cs), (5, F)])?,
            "row" => {
                e.expect(&[(0, cs), (1, F + 0x1018), (6, F)])?;
                require!(
                    half(&b[0], 0) == cs && half(&b[0], 2) == ec && word(&b[0], 24) == gen,
                    "frame commands or generation"
                );
                require!(
                    last.is_none_or(|f| b[0] == f.mem[0]),
                    "frame changed after CS selection"
                );
            }
            "cs" => {
                e.expect(&[(6, F)])?;
                require!(b[0] == row && e.r[..3] == words::<3>(row, 0), "CS row copy");
            }
            "rate" => {
                e.expect(&[(3, F)])?;
                require!(word(&b[0], 0) == 0, "unexpected rate byte");
            }
            "hint" => e.expect(&[(2, hint), (3, F)])?,
            "source" => {
                e.expect(&[(0, VECTOR), (2, S), (3, A)])?;
                require!(
                    b[0] == row && half(&b[1], 0) == prior_reply && aux(&b[1]) == before,
                    "source row or previous EC publication"
                );
            }
            "other" | "main" => e.expect(&[(1, (row[2] & 128).into()), (2, S), (3, A)])?,
            "pick" => e.expect(&[(2, before[if alt { 3 } else { 0 }]), (3, 0)])?,
            "current" => e.expect(&[(0, 4), (5, 0x6434c3c8), (6, F)])?,
            "pending" => e.expect(&[(0, 4), (8, F)])?,
            "lower" => {
                e.expect(&[(0, 2), (2, VECTOR), (3, S)])?;
                require!(b[0] == row, "floor row changed");
            }
            "normalBound" | "otherBound" => {
                e.expect(&[(0, 2), (2, VECTOR), (3, A)])?;
                require!(
                    half(&b[0], 0) == prior_reply && aux(&b[0]) == before,
                    "wrong EC words at floor load"
                );
            }
            "floor" => e.expect(&[(0, 2), (3, floor)])?,
            "phase" => {
                e.expect(&[(0, floor), (1, F + 0x948)])?;
                require!(e.r[2].wrapping_add(e.r[3]) & 1 == 0, "odd override");
                if last.is_some() {
                    e.expect(&[(2, phase), (3, field)])?;
                }
            }
            "result" => e.expect(&[(0, floor), (3, F)])?,
            "F" => {
                e.expect(&[(3, F), (5, 0x6434c3c8)])?;
                require!(
                    b[1] == row
                        && half(&b[0], 2) == ec
                        && half(&b[5], 0) == prior_reply
                        && aux(&b[5]) == before,
                    "F row, EC command or lag"
                );
                require!(
                    word(&b[4], 0) == hint
                        && word(&b[3], 32) == 4
                        && word(&b[3], 44) == 4
                        && word(&b[4], 24) == floor,
                    "F store readback"
                );
                let rem = word(&b[4], 8);
                new = rem == 0;
                require!(
                    rem <= 3 && b[4][21] == u8::from(new) && word(&b[3], 0) == 4,
                    "countdown selector"
                );
            }
            "transition" => {
                e.expect(&[(0, old), (1, ec), (3, change), (4, WORK), (6, old)])?;
                require!(
                    words::<6>(&b[0], 0) == [prior, 0, 0, descriptor(prior).2, 0, change]
                        && half(&b[1], 0) == ec
                        && u32::from(b[1][8]) == prior,
                    "old EC descriptor or command"
                );
            }
            "override" => e.expect(&[(0, index), (3, 0x6449aa57), (4, WORK), (5, 0), (6, old)])?,
            "job" => {
                e.expect(&[(0, now), (1, WORK), (4, job)])?;
                require!(
                    words::<6>(&b[0], 0) == [index, 0, 0, job, 0, descriptor(index).1],
                    "wrong EC handler"
                );
            }
            "writerA" => e.expect(&[
                (0, 0x10001000),
                (1, 0x09000000 | banks.first[0]),
                (2, 0x10001000),
                (3, 0x09000000 | banks.first[1]),
                (4, BUF),
                (14, BUF + 0x200),
            ])?,
            "writerB" => e.expect(&[
                (0, 0x10001000),
                (1, 0x09000000 | banks.second[0]),
                (2, 0x10001000),
                (3, 0x09000000 | banks.second[1]),
                (4, BUF),
                (7, BUF + 0x280),
            ])?,
            "after" => {
                e.expect(&[(7, BUF)])?;
                banks.verify_writes(&b[0], &b[1])?;
            }
            "lookup" => {
                let lr = [0x63db8d1f, 0x63db8dc9, 0x63db8dc9, 0x63b9f347][calls];
                e.expect(&[(0, codes[calls]), (1, 0), (2, 0), (14, lr)])?;
                if calls < 3 {
                    e.expect(&[(3, CODES + [0x33c, 0x388, 0x38c][calls])])?;
                }
                calls += 1;
            }
            "resN" => {
                let n = counts[calls - 1];
                e.expect(&[
                    (0, n),
                    (1, codes[calls - 1]),
                    (2, 0x63e6ac30 + 6 * (n - 2)),
                    (3, 0),
                ])?;
            }
            "cmpB" => {
                e.expect(&[
                    (2, index.wrapping_sub(4) & 255),
                    (3, counts[2]),
                    (4, SENSOR),
                    (5, A),
                    (6, CODES),
                    (11, 1),
                ])?;
                reply = half(&b[1], 0);
                require!(
                    reply == ec || (ec == 0x302 && prior_reply == 0x304 && reply == 0x304),
                    "unexpected retained EC response"
                );
                require!(
                    words::<2>(&b[0], 0) == [counts[1], counts[2]] && word(&b[1], 20) == counts[1],
                    "EC floor comparison or first store"
                );
            }
            "converted" => {
                e.expect(&[(4, SENSOR), (5, A)])?;
                require!(
                    half(&b[0], 0) == reply && aux(&b[0]) == after,
                    "wrong EC publication"
                );
            }
            _ if details => banks.verify(e, &mut picks, &mut neighbor, counts[1])?,
            _ => return Err(format!("unrecognized frame site {}", e.id)),
        }
    }
    // The guest may migrate the EC worker. Check its actual stack shape and
    // both writes against the post-call readback instead of assuming a CPU.
    let mut sp = None;
    for event in v {
        let delta = match event.id {
            "transition" | "override" => 0x10,
            "job" => 0x48,
            "writerA" => match index {
                3 => 0x198,
                4 => 0x128,
                _ => 0x1f8,
            },
            "writerB" => {
                if index == 3 {
                    0xe8
                } else {
                    0x148
                }
            }
            "after" => 0,
            _ => continue,
        };
        let base = event.r[13].checked_add(delta).ok_or("stack wrapped")?;
        require!(
            base & 7 == 0 && sp.replace(base).is_none_or(|x| x == base),
            "EC stack discontinuity at {}",
            event.id
        );
    }
    for (first, end) in [("begin", "F"), ("post", "converted")] {
        if let (Some(a), Some(b)) = (
            v.iter().position(|e| e.id == first),
            v.iter().position(|e| e.id == end),
        ) {
            require!(
                v[a..=b].iter().all(|e| e.cpu == v[a].cpu),
                "CPU changed within {first}..{end}"
            );
        }
    }
    Ok(Frame {
        stamp,
        cs,
        ec,
        reply,
        index,
        gen,
        eye,
        rate,
        field,
        before,
        after,
        floor,
        new,
    })
}

fn lag(frames: &[Frame]) -> [usize; 3] {
    std::array::from_fn(|d| {
        frames
            .windows(3)
            .filter(|w| w[0].after != w[d].before)
            .count()
    })
}

pub fn inspect(t: &Trace, image: &[u8], press: bool) -> Check<Value> {
    let events = &t.events[t.cuts[0]..];
    fn select(s: &[Event]) -> Vec<&Event> {
        s.iter()
            .filter(|e| {
                !super::edge::is_control(e.id)
                    && !super::response::is_site(e.id)
                    && !super::compare::is_site(e.id)
            })
            .collect()
    }
    let starts: Vec<_> = events
        .iter()
        .enumerate()
        .filter(|(_, e)| e.id == "arm")
        .map(|(i, _)| i)
        .collect();
    require!(starts.len() >= 4, "no full post-boot series");
    let details = t.profile == super::RECORDS;
    let first = starts[0];
    let last = *starts.last().unwrap();
    verify(&select(&events[..first]), image, None, true, true, details)
        .map_err(|s| format!("leading partial: {s}"))?;
    let mut frames = Vec::new();
    let mut migrated = 0;
    for pair in starts.windows(2) {
        let f = verify(
            &select(&events[pair[0]..pair[1]]),
            image,
            frames.last().copied(),
            false,
            false,
            details,
        )
        .map_err(|s| format!("interval {}: {s}", frames.len()))?;
        if let Some(prev) = frames.last() {
            require!(f.stamp == prev.stamp + 1, "nonconsecutive frames");
        }
        let span = &events[pair[0]..pair[1]];
        let worker = span.iter().find(|e| e.id == "transition").unwrap();
        migrated += usize::from(
            span.iter()
                .any(|e| matches!(e.id, "writerA" | "writerB") && e.cpu != worker.cpu),
        );
        let conversion = span.iter().position(|e| e.id == "converted").unwrap();
        let polls: Vec<_> = span
            .iter()
            .enumerate()
            .filter(|(_, e)| e.id == "poll")
            .collect();
        require!(
            polls.len() <= 1
                && (f.reply == f.ec || polls.len() == 1)
                && polls
                    .iter()
                    .all(|(i, e)| *i > conversion && half(&e.mem[0], 54) == f.reply),
            "slot 2 did not match the EC response at frame {}",
            f.stamp
        );
        frames.push(f);
    }
    verify(
        &select(&events[last..]),
        image,
        frames.last().copied(),
        true,
        false,
        details,
    )
    .map_err(|s| format!("tail: {s}"))?;
    let mut runs = Vec::<(u32, u32, usize)>::new();
    for f in &frames {
        if let Some(entry) = runs.last_mut().filter(|k| k.1 == f.cs) {
            entry.2 += 1;
        } else {
            runs.push((f.stamp, f.cs, 1));
        }
    }
    let mut seq = vec![0x102];
    if press {
        seq.extend([0x111, 0x103, 0x102].repeat(4));
    }
    require!(runs.iter().map(|t| t.1).eq(seq), "unexpected CS run order");
    let count = |predicate: fn(&Frame) -> bool| frames.iter().filter(|x| predicate(x)).count();
    let alt = count(|f| f.cs == 0x111);
    let successor = count(|f| f.cs == 0x103 && f.floor == 2);
    require!(
        successor == if press { 4 } else { 0 } && count(|f| f.floor == 2) == alt + successor,
        "incorrect pulse width"
    );
    Ok(json!({
        "record_intervals": if details {frames.len()} else {0},
        "complete": frames.len(),
        "writer_cpu_differs": migrated,
        "excluded_events": [first,events.len()-last],
        "runs": runs,
        "rows": [count(|f| f.cs==0x102),alt,count(|f| f.cs==0x103)],
        "finder_rows": [count(|f| f.cs==0x102 && f.eye==1),
                        count(|f| f.cs==0x111 && f.eye==1),
                        count(|f| f.cs==0x103 && f.eye==1)],
        "finder": count(|f| f.eye==1),
        "rate_reads": count(|f| f.rate),
        "countdown_zero": count(|f| f.new),
        "triple_442": alt+successor,
        "first_103_at_two": successor,
        "always_14_errors": count(|f| f.floor!=f.before[2]),
        "always_20_errors": count(|f| f.floor!=f.before[5]),
        "lag_errors": lag(&frames),
        "adjacent_pairs": frames.len()-1,
        "delayed_304": count(|f| f.ec!=f.reply)
    }))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_four_scalar_lookups_are_not_interchangeable() {
        for (alt, rate) in [(false, true), (false, false), (true, false)] {
            let ids = order(alt, rate);
            assert_eq!(ids.iter().filter(|&&id| id == "lookup").count(), 4);
            assert_eq!(ids.iter().filter(|&&id| id == "resN").count(), 4);
            assert_eq!(ids.contains(&"otherBound"), alt);
            assert_eq!(ids.contains(&"writerB"), !alt);
            assert_eq!(ids.contains(&"rate"), rate);
            assert!(ids.ends_with(&["cmpB", "lookup", "resN", "converted"]));
        }
    }

    #[test]
    fn paired_lags_use_the_same_denominator() {
        let blank = Frame {
            stamp: 0,
            cs: 0,
            ec: 0,
            reply: 0,
            index: 0,
            gen: 0,
            eye: 0,
            rate: false,
            field: 0,
            before: [0; 6],
            after: [0; 6],
            floor: 0,
            new: false,
        };
        let frames: Vec<_> = (0..5)
            .map(|i| Frame {
                before: [i; 6],
                after: [i + 1; 6],
                ..blank
            })
            .collect();
        assert_eq!(lag(&frames), [3, 0, 3]);
        assert_eq!(lag(&[blank; 6]), [0; 3]);
    }

    #[test]
    fn threshold_is_inclusive_and_rows_are_six_bytes_apart() {
        let base = 0x63e6ac30 - BASE;
        let mut image = vec![0xff; base + 63 * 6];
        for (i, word) in [200u16, 150, 100].iter().enumerate() {
            image[base + 6 * i..base + 6 * i + 2].copy_from_slice(&word.to_le_bytes());
        }
        assert_eq!(
            [201, 200, 199, 150, 149, 100, 99].map(|v| threshold(&image, v)),
            [1, 1, 2, 2, 3, 3, 64]
        );
    }
}
