//! Where the later selector's table results go after the tap submission.
use super::movie::{calls, named, ratios};
use super::*;

const TABLE: u32 = 0x6441f928;

fn formats(hits: &[Hit], recording: &Recording, wide: bool) -> Result<Value> {
    let frame = 0x64350f04;
    let fmt = if wide { 4 } else { 0 };
    let pre = hits
        .iter()
        .rfind(|h| h.id == "latch" && h.at <= recording.before_first)
        .ok_or("no format latch before MOVIE")?;
    let events: Vec<_> = hits
        .iter()
        .filter(|h| {
            h.at > recording.before_first
                && h.at <= recording.before_last
                && matches!(
                    h.id.as_str(),
                    "fmtstore" | "latch" | "armed" | "mode" | "file"
                )
        })
        .collect();
    let source = events
        .iter()
        .find(|h| h.id == "fmtstore")
        .ok_or("no frame format store")?;
    let first = events
        .iter()
        .find(|h| h.id == "mode")
        .ok_or("no file format staging")?;
    require!(
        (pre[1], pre[3], pre[5]) == (frame, fmt, SUB)
            && (source[1], source[2], source[3]) == (fmt, frame, frame)
            && source.at < first.at,
        "different frame format before the first request"
    );
    let mut latch = Vec::new();
    let mut gates = Vec::new();
    for (i, h) in events.iter().enumerate() {
        match h.id.as_str() {
            "latch" => {
                require!(
                    (h[1], h[3], h[5]) == (frame, fmt, SUB),
                    "different latched format at {}",
                    h.at
                );
                latch.push(h.at);
            }
            "armed" => {
                require!(
                    h[1] == 0x6435184c && h[2] == SUB,
                    "wrong format gate at {}",
                    h.at
                );
                if h[5] == 1 {
                    require!(
                        events.get(i + 1).is_some_and(|x| x.id == "latch"),
                        "lost format latch at {}",
                        h.at
                    );
                }
                if gates.len() < 12 {
                    gates.push(h[5]);
                }
            }
            "mode" => {
                require!(
                    h[7] == frame
                        && h[3] == fmt
                        && events
                            .get(i + 1)
                            .is_some_and(|x| x.id == "file" && x[3] == fmt),
                    "wrong file format on line {}",
                    h.at
                );
            }
            _ => (),
        }
    }
    Ok(
        json!({"pre_movie_latch_line":pre.at,"first_store_and_stage":[source.at,first.at],
              "gate_prefix":gates,"latches_between_presses":latch.len()}),
    )
}

fn block(s: &[Hit], core: u32, dst: u32, wide: bool, step: u32) -> Result<[u32; 32]> {
    let pick = one(s, "group")?;
    let row = u32::from(wide);
    let a = one(s, if step == 0 { "tableA0" } else { "tableA1" })?;
    let b = one(s, if step == 0 { "tableB0" } else { "tableB1" })?;
    let src = TABLE + 3 * row + 0x4e6 + step * 0x2a0;
    require!(
        (pick[4], pick[5], pick[8], pick[9], a[1], b[1])
            == (row, TABLE, step, dst, src, src + 0x30)
            && pick.at < a.at
            && a.at < b.at,
        "unexpected table or destination at {}",
        pick.at
    );
    let writes = named(s, "block");
    require!(
        writes.len() == 32
            && writes.iter().enumerate().all(|(i, h)| {
                let word = i as u32;
                (h[0], h[1], h[2], h[3]) == (0x80 + word, core, dst + 4 * word + 4, word + 1)
            }),
        "wrong transfer of configuration words near {}",
        pick.at
    );
    // Each store below contributes one little-endian halfword to the block.
    // The guest computes the destination on its own stack. Only registers
    // are sampled here. No pointer from an event is followed.
    for (offset, reg) in [
        (0x24, 9),
        (0x26, 9),
        (0x28, 9),
        (0x2c, 10),
        (0x2e, 10),
        (0x64, 10),
        (0x66, 10),
        (0x68, 10),
        (0x6c, 8),
        (0x6e, 8),
    ] {
        let label = if offset == 0x6e {
            "word6e".to_string()
        } else {
            format!("word{offset:02x}{step}")
        };
        let saved = one(s, &label)?;
        let word = writes[offset / 4];
        require!(
            saved[reg] == dst
                && saved.at < word.at
                && saved[0] as u16 == (word[6] >> (8 * (offset % 4))) as u16,
            "different parameter +{offset:#x} in core store at {}",
            word.at
        );
    }
    Ok(std::array::from_fn(|i| writes[i][6]))
}

pub(super) fn check(hits: &[Hit], recording: &Recording, wide: bool, sweep: bool) -> Result<Value> {
    let mut skipped = 0;
    let mut steps = [0; 2];
    let mut mode_words = BTreeMap::new();
    let mut settings: BTreeMap<u32, BTreeSet<[u32; 3]>> = BTreeMap::new();
    let mut by_row: BTreeMap<[u32; 5], usize> = BTreeMap::new();
    let mut inputs: BTreeMap<String, [usize; 2]> = BTreeMap::new();
    let mut samples: [BTreeSet<u32>; 32] = Default::default();
    let mut crossings = Vec::new();
    let mut up = false;
    let mut down = false;
    let mut units = [0; 2];
    let mut last_key = None;
    for (begin, end) in calls(hits, wide)? {
        let s = &hits[begin..=end];
        let m = &s[0];
        let hw = m[1] >> 28;
        let core = 0xf3810000 + 0x100000 * hw;
        let read = one(s, "read")?;
        let key = named(s, "key");
        let later = one(s, "branch")?[8] == 0;
        let values = ratios(s, wide, later)?;
        for (i, (num, den, _)) in values.iter().enumerate() {
            inputs.entry(format!("{num}/{den}")).or_default()[i] += 1;
        }
        let (n, d, choice) = values[0];
        let address = PAIR[2 * choice as usize];
        let pair = one(s, "pair")?;
        let low = one(s, "mode38")?;
        let submit = one(s, "submit")?;
        let mut tap = s
            .iter()
            .filter(|h| h.id == "write" && h[5] == core + 0x1300);
        let write = tap.next().ok_or("missing tap start")?;
        require!(tap.next().is_none(), "repeated tap address store");
        let result = one(s, "result")?;
        let leg = one(s, if later { "secondcall" } else { "skip" })?;
        let run = one(s, "run")?;
        let gate = one(s, "loadgate")?;
        let kick = one(s, "kick")?;
        require!(
            hw == u32::from(wide && units[0] > units[1])
                && m[2] == PRIMARY
                && read[3] == SUB
                && read[SP] + 0x250 == m[SP]
                && key.len() == 2
                && key[0][1] == key[1][1]
                && (hw == 1) == (last_key == Some(key[0][1]))
                && (pair[2], pair[3], low[1], low[4] & 1) == (address, 88000, core, choice)
                && (submit[0], submit[6], write[5], write[2], result[0])
                    == (0x34 + 3 * hw, address, core + 0x1300, address, 0)
                && (run[1], gate[5], gate[3]) == (read[SP] + 12, run[1], u32::from(later))
                && (kick[3], kick[2], one(s, "runret")?[0], hits[end][0]) == (core, 1, 0, 0)
                && [
                    m,
                    read,
                    key[0],
                    one(s, "first")?,
                    one(s, "load")?,
                    pair,
                    low,
                    submit,
                    write,
                    result,
                    key[1],
                    leg,
                    run,
                    gate,
                    kick,
                    &hits[end]
                ]
                .windows(2)
                .all(|p| p[0].at < p[1].at),
            "unmatched addressing or call order at {}",
            m.at
        );
        units[hw as usize] += 1;
        last_key = Some(key[0][1]);
        *mode_words.entry(format!("{:#x}", low[4])).or_insert(0) += 1;
        if !later {
            for (id, offset, reg, value) in [
                ("bypassA", 0x204, 2, 1),
                ("bypassB", 0x244, 2, 1),
                ("bypassC", 0x208, 2, 0),
                ("bypassD", 0x248, 2, 0),
            ] {
                let w = one(s, id)?;
                require!(
                    w[reg] == core && w[3] == value && gate.at < w.at && w.at < kick.at,
                    "wrong initial store at core+{offset:#x}"
                );
            }
            skipped += 1;
            continue;
        }
        let (prev, div, step) = values[1];
        let second = one(s, "second")?;
        let group = one(s, "group")?;
        require!(
            leg.at < second.at
                && second.at < group.at
                && group.at < run.at
                && leg[0] == read[SP] + 0x19c
                && second[6] == leg[0]
                && leg[9] == second[9]
                && second[7] == selector(prev, div, wide)?.0,
            "unexpected second selector on line {}",
            second.at
        );
        let flag = one(s, "laterFlag")?;
        let a = one(s, "curveA")?;
        let b = one(s, "curveB")?;
        let curve = TABLE + 0x1206 + 6 * u32::from(wide) + 0xc0 * step;
        require!(
            flag[3] == 1
                && (a[1], b[1], a[8], b[8]) == (curve, curve + 0x60, step, step)
                && second.at < flag.at
                && flag.at < a.at
                && a.at < b.at
                && b.at < group.at,
            "wrong retained-ratio tables near {}",
            second.at
        );
        let packed = block(s, core, run[1] + 0x74, wide, step)?;
        *by_row
            .entry([second[7], leg[9], step, packed[2], packed[18]])
            .or_default() += 1;
        for (seen, value) in samples.iter_mut().zip(packed) {
            seen.insert(value);
        }
        settings
            .entry(second[7])
            .or_default()
            .insert([step, packed[2], packed[18]]);
        steps[step as usize] += 1;
        if d == 16 && div == 16 && (n > 24) != (prev > 24) {
            require!(
                m.at > recording.before_first && hits[end].at <= recording.before_last,
                "crossing outside MOVIE interval"
            );
            up |= n > 24;
            down |= n <= 24;
            crossings.push(json!([
                key[0][1], hw, n, prev, choice, step, address, low[4], packed[2], packed[18]
            ]));
        }
    }
    require!(
        skipped > 0
            && steps[0] + steps[1] > 0
            && (!sweep || (up && down))
            && units[1] == if wide { units[0] } else { 0 },
        "missing initial or later branch control"
    );
    let changing: Vec<_> = samples
        .iter()
        .enumerate()
        .filter(|(_, vals)| vals.len() > 1)
        .map(|(i, _)| format!("{:#x}", 0x200 + 4 * i))
        .collect();
    Ok(
        json!({"channels_34_37":units,"bypassed":skipped,"later_indices":steps,
              "register_38":mode_words,"crossings":crossings,"formats":formats(hits,recording,wide)?,
              "ratios_by_call":inputs,
              "varying_block_offsets":changing,"index_208_248_by_retained_q":settings,
              "retained_q_halfword_index_208_248":by_row.into_iter().collect::<Vec<_>>()}),
    )
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_four_in_the_formatter_does_not_substitute_for_the_latch() {
        let frame = 0x64350f04;
        let record = Recording {
            handles: vec![3],
            before_first: 1,
            before_last: 7,
        };
        let mut s = vec![
            hit(1, "latch", &[(1, frame), (3, 4), (5, SUB)]),
            hit(2, "fmtstore", &[(1, 4), (2, frame), (3, frame)]),
            hit(3, "armed", &[(1, 0x6435184c), (2, SUB), (5, 1)]),
            hit(4, "latch", &[(1, frame), (3, 4), (5, SUB)]),
            hit(5, "mode", &[(7, frame), (3, 4)]),
            hit(6, "file", &[(3, 4)]),
        ];
        formats(&s, &record, true).unwrap();
        s[3].regs[3] = 1;
        assert!(formats(&s, &record, true).is_err());
        s.remove(3);
        assert!(formats(&s, &record, true).is_err());
    }

    #[test]
    fn address_and_both_little_endian_halfwords_must_match_the_guest_loop() {
        let dst = 0x60004000;
        let core = 0xf3810000;
        let src = TABLE + 0x786;
        let mut s = vec![
            hit(1, "group", &[(4, 0), (5, TABLE), (8, 1), (9, dst)]),
            hit(2, "tableA1", &[(1, src)]),
            hit(3, "tableB1", &[(1, src + 0x30)]),
        ];
        for (i, (label, reg, value)) in [
            ("word241", 9, 0x1234),
            ("word261", 9, 0xabcd),
            ("word281", 9, 0),
            ("word2c1", 10, 0),
            ("word2e1", 10, 0),
            ("word641", 10, 0),
            ("word661", 10, 0),
            ("word681", 10, 0),
            ("word6c1", 8, 0),
            ("word6e", 8, 0),
        ]
        .into_iter()
        .enumerate()
        {
            s.push(hit(i + 4, label, &[(reg, dst), (0, value)]));
        }
        let start = s.len();
        for word in 0..32 {
            s.push(hit(
                word as usize + 20,
                "block",
                &[
                    (0, 0x80 + word),
                    (1, core),
                    (2, dst + 4 * word + 4),
                    (3, word + 1),
                    (6, if word == 9 { 0xabcd1234 } else { 0 }),
                ],
            ));
        }
        assert_eq!(block(&s, core, dst, false, 1).unwrap()[9], 0xabcd1234);
        assert!(block(&s, core, dst, false, 0).is_err());
        assert!(block(&s, core, dst + 4, false, 1).is_err());
        s[start + 9].regs[6] = 0x1234abcd;
        assert!(block(&s, core, dst, false, 1).is_err());
        s[start + 9].regs[6] = 0xabcd1234;
        s.pop();
        assert!(block(&s, core, dst, false, 1).is_err());
    }
}
