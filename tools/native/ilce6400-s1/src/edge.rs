//! Treat the S1 handler, two UIPC queues, sequencer and frame as distinct observations.
use super::{half, json, word, words, Check, Event, Trace, Value, BASE, ROUTE};

const SEQ: u32 = 0x64330600;
const RECEIVER: u32 = 0x6433079c;
pub const START: [u32; 13] = [
    0x102, 0x202, 0x302, 0x405, 0x502, 0x602, 0x702, 0, 0x920, 0xa00, 0xb10, 0xc02, 0xd00,
];
pub const ORDER: [usize; 12] = [0, 2, 1, 3, 4, 5, 6, 8, 9, 10, 11, 12];

pub fn is_control(id: &str) -> bool {
    matches!(
        id,
        "irq"
            | "irq2"
            | "pin"
            | "level"
            | "stable"
            | "send"
            | "key"
            | "keyCode"
            | "priority"
            | "kind"
            | "packet"
            | "postMsg"
            | "sent"
            | "deliver"
            | "action"
            | "trigger"
            | "reply"
            | "decide1"
            | "decide2"
            | "request"
            | "generation"
            | "equal"
            | "callback"
            | "mode"
            | "firstCheck"
            | "secondCheck"
            | "path"
            | "install"
            | "assign"
            | "wait"
            | "poll"
            | "matched"
            | "completion"
    )
}

fn positions(v: &[Event], id: &str) -> Vec<usize> {
    v.iter()
        .enumerate()
        .filter(|(_, e)| e.id == id)
        .map(|(i, _)| i)
        .collect()
}
fn one(v: &[Event], id: &str) -> Check<usize> {
    let p = positions(v, id);
    require!(p.len() == 1, "expected one {id}, found {}", p.len());
    Ok(p[0])
}
fn ordered(p: &[usize]) -> bool {
    p.windows(2).all(|s| s[0] < s[1])
}

fn transport(v: &[Event], down: bool) -> Check<()> {
    let level = u32::from(!down);
    let pressed = 1 - level;
    let [irq, pin, read, stable, key, code, kind] = [
        one(v, "irq")?,
        one(v, "pin")?,
        one(v, "level")?,
        one(v, "stable")?,
        one(v, "key")?,
        one(v, "keyCode")?,
        one(v, "kind")?,
    ];
    require!(positions(v, "irq2").is_empty(), "unexpected S2 interrupt");
    v[irq].expect(&[(0, 122), (1, 0x638a4a21)])?;
    v[pin].expect(&[(0, 0), (1, 1), (4, 0x6431d55c)])?;
    v[read].expect(&[(0, level), (3, 0xf2910000)])?;
    v[stable].expect(&[(0, level), (4, 500), (6, 0x6431d55c), (7, pressed)])?;
    require!(
        words::<4>(&v[pin].mem[0], 0) == [0, 1, 122, 0] && v[stable].mem == v[pin].mem,
        "changed GPIO tuple"
    );
    let send = |lr: u32| -> Check<usize> {
        let p: Vec<_> = positions(v, "send")
            .into_iter()
            .filter(|&i| v[i].r[14] == lr)
            .collect();
        require!(p.len() == 1, "expected one submission from LR {lr:#x}");
        Ok(p[0])
    };
    require!(
        positions(v, "send").len() == if down { 6 } else { 8 },
        "unexpected key queue traffic"
    );
    for lr in if down {
        &[0x638a2fb1][..]
    } else {
        &[0x638a2fb1, 0x638a2d35, 0x638a2d8f][..]
    } {
        v[send(*lr)?].expect(&[(0, 0x40193)])?;
    }
    let raw = send(if down { 0x638a497f } else { 0x638a48c9 })?;
    v[raw].expect(&[(0, 0x40193)])?;
    v[key].expect(&[(0, 0x6431d248), (1, v[raw].r[1]), (2, 0x40193), (3, 0xd00f)])?;
    let data = &v[key].mem[0];
    require!(
        data[0] == 5
            && half(data, 2) == 0xd00f
            && word(data, 4) == 0
            && data[8] == 0
            && u32::from(data[9]) == pressed,
        "wrong S1 key message"
    );
    v[code].expect(&[(0, 0x1f1), (1, pressed), (2, 1)])?;
    let notice = send(0x638a533b)?;
    v[notice].expect(&[(0, 0x7a0020)])?;
    let cmp = positions(v, "priority");
    require!(
        cmp.len() == 2
            && ordered(&[irq, pin, read, stable, raw, key, code, notice, cmp[0], kind, cmp[1]]),
        "S1 callback order"
    );
    for (i, old) in [(cmp[0], level), (cmp[1], pressed)] {
        v[i].expect(&[
            (0, 6 * old),
            (3, 0x638a3f61),
            (4, 0x6431d498),
            (5, pressed),
            (6, 6 * pressed),
        ])?;
        require!(word(&v[i].mem[0], 8) == old, "retained trigger");
    }
    v[kind].expect(&[(0, level), (4, 0x6431d498), (5, pressed), (6, 6 * pressed)])?;
    require!(v[kind].mem == v[cmp[0]].mem, "priority input changed");
    let token = v[kind].r[1];
    require!((token != 0) == down, "trigger token");

    let packets = positions(v, "packet");
    let posts = positions(v, "postMsg");
    let sent = positions(v, "sent");
    let deliveries = positions(v, "deliver");
    let handlers: Vec<_> = v
        .iter()
        .enumerate()
        .filter(|(_, e)| matches!(e.id, "action" | "reply"))
        .map(|(i, _)| i)
        .collect();
    require!(
        packets.len() == 3 && [posts.len(), sent.len(), deliveries.len(), handlers.len()] == [5; 4],
        "incomplete queue chain"
    );
    let inbound = if down {
        [
            (0x638a510f, 0x302b),
            (0x638a4f2d, 0x3013),
            (0x638a529f, 0x3038),
        ]
    } else {
        [
            (0x638a5159, 0x302c),
            (0x638a4f81, 0x3015),
            (0x638a52e9, 0x3039),
        ]
    };
    for (i, (lr, id)) in inbound.into_iter().enumerate() {
        let line = send(lr)?;
        let packet = &v[packets[i]];
        v[line].expect(&[(0, 0x30001)])?;
        packet.expect(&[(0, v[line].r[1]), (1, 0x40193)])?;
        let data = &packet.mem[0];
        let value = if i == 1 { 1 } else { pressed };
        require!(
            line < packets[i]
                && (i != 1 || line > kind)
                && data[0] == 0
                && half(data, 2) == id
                && words::<2>(data, 4) == [token, value],
            "0x30001 packet {i}"
        );
    }
    let ids = if down {
        [0x8301, 0x102, 0x8307, 0x310, 0x311]
    } else {
        [0x8302, 0x8201, 0x103, 0x8308, 0x321]
    };
    for (i, id) in ids.into_iter().enumerate() {
        let msg = &v[posts[i]];
        let dest = &v[deliveries[i]];
        let target = &v[handlers[i]];
        let reply = (0x300..0x400).contains(&id);
        let payload = if reply {
            [1, id, 0, 0, 0]
        } else {
            [0, id, token, 0x40193, pressed]
        };
        msg.expect(&[(0, 0x302d9), (5, 0x302d9), (6, 32)])?;
        v[sent[i]].expect(&[(0, 0)])?;
        let addr = msg.r[1].checked_add(4).ok_or("bad queue pointer")?;
        dest.expect(&[(1, addr), (5, msg.r[1])])?;
        target.expect(&[(1, addr)])?;
        require!(
            posts[i] < sent[i]
                && msg.cpu == v[sent[i]].cpu
                && ordered(&[posts[i], deliveries[i], handlers[i]])
                && words::<5>(&msg.mem[0], 0) == payload
                && msg.mem[0][20..] == [0; 12]
                && dest.mem[0] == msg.mem[0][4..]
                && target.mem[0] == dest.mem[0][..16],
            "0x302d9 message {id:#x}"
        );
        require!(
            msg.r[1] >= 0x60000000 && msg.r[1] < 0x70000000,
            "unexpected queue address"
        );
        if reply {
            dest.expect(&[(0, 0x643306d0), (3, 0x638ec4d5)])?;
            target.expect(&[(0, 0x643306d0)])?;
            require!(target.id == "reply", "wrong completion handler");
        } else {
            dest.expect(&[(0, 0x64330730), (3, 0x63d38921)])?;
            target.expect(&[(0, 0x64330774)])?;
            require!(target.id == "action", "wrong action handler");
            let input = if !down && i > 1 { i - 1 } else { i };
            require!(packets[input] < posts[i], "action before input");
        }
    }
    let requests = positions(v, "request");
    let complete: Vec<_> = positions(v, "completion")
        .into_iter()
        .filter(|&p| v[p].r[0] != 0)
        .collect();
    require!(
        requests.len() == 1 + down as usize && complete.len() == requests.len(),
        "request count"
    );
    if down {
        let trigger = one(v, "trigger")?;
        v[trigger].expect(&[(0, RECEIVER), (1, token), (2, 1), (5, v[handlers[1]].r[1])])?;
        let a = one(v, "decide1")?;
        let b = one(v, "decide2")?;
        v[a].expect(&[(0, 0)])?;
        v[b].expect(&[(0, 0)])?;
        require!(
            ordered(&[
                handlers[1],
                trigger,
                requests[0],
                complete[0],
                posts[3],
                handlers[3],
                a,
                b,
                requests[1],
                complete[1],
                posts[4]
            ]),
            "follow-up request did not follow 0x310"
        );
    } else {
        require!(
            ordered(&[handlers[2], requests[0], complete[0], posts[4]])
                && !v
                    .iter()
                    .any(|e| matches!(e.id, "trigger" | "decide1" | "decide2")),
            "release order"
        );
    }
    Ok(())
}

#[derive(Clone, Copy)]
struct Route {
    input: u32,
    from: u32,
    to: u32,
    lr: u32,
    path_row: u32,
    callback: u32,
    path: u32,
    row: u32,
    script: u32,
    size: u32,
    mask: u32,
}
const ROUTES: [Route; 3] = [
    Route {
        input: 0x3012,
        from: 2,
        to: 0x11,
        lr: 0x638ebbf9,
        path_row: 43,
        callback: 0x63be3bd9,
        path: 0x63e8200c,
        row: 25,
        script: 0x63e80c84,
        size: 12,
        mask: 0x8026,
    },
    Route {
        input: 0x3015,
        from: 0x11,
        to: 0x3b,
        lr: 0x638ecd0b,
        path_row: 99,
        callback: 0x63be3c11,
        path: 0x63e824ea,
        row: 34,
        script: 0x63e814b8,
        size: 13,
        mask: 0x8027,
    },
    Route {
        input: 0x3026,
        from: 0x3b,
        to: 2,
        lr: 0x638ebc77,
        path_row: 104,
        callback: 0x63be3c41,
        path: 0x63e823d8,
        row: 51,
        script: 0x63e7ee20,
        size: 13,
        mask: 0x800f,
    },
];

fn pending(data: &[u8], mask: u32) -> Option<usize> {
    (0..13).find(|i| mask & (1 << i) != 0 && half(data, 24 + 2 * i) != half(data, 50 + 2 * i))
}
fn check_seq(e: &Event, p: Route, slots: &[u32; 13]) -> Check<()> {
    let b = &e.mem[0];
    require!(
        words::<6>(b, 0) == [0x644086cc, 341, 1, p.script, p.size, p.size - 1]
            && (0..13).all(|n| half(b, 24 + 2 * n) == slots[n]),
        "{} script, cursor or requested module",
        e.id
    );
    Ok(())
}

struct Sequence {
    slots: [u32; 13],
    gen: u32,
    holds: Vec<usize>,
    widths: Vec<usize>,
    late_reads: usize,
    polling: Option<Vec<u8>>,
}
impl Sequence {
    fn step(&mut self, events: &[Event], image: &[u8], routes: &[Route]) -> Check<()> {
        let mut index = 0;
        let mut next = "request";
        let mut cursor = 0;
        let mut frame_gen = self.gen;
        let mut holds = 0;
        let mut late = 0;
        let mut count = 0;
        for e in events {
            if e.id == "row" {
                let b = &e.mem[0];
                require!(
                    ORDER
                        .iter()
                        .enumerate()
                        .all(|(i, &s)| half(b, i * 2) == self.slots[s])
                        && word(b, 24) == frame_gen,
                    "frame does not carry the selected script"
                );
                if self.slots[0] == 0x111 {
                    count += 1;
                    if next == "completion" {
                        late += 1;
                    }
                }
                if next == "row" {
                    next = "poll";
                }
                continue;
            }
            if e.id == "completion" {
                e.expect(&[(3, 0x643305d4)])?;
                require!(word(&e.mem[0], 0) == e.r[0], "completion value");
                if e.r[0] == 0 {
                    continue;
                }
            }
            if !matches!(
                e.id,
                "request"
                    | "generation"
                    | "equal"
                    | "callback"
                    | "mode"
                    | "firstCheck"
                    | "secondCheck"
                    | "path"
                    | "install"
                    | "assign"
                    | "wait"
                    | "poll"
                    | "matched"
                    | "completion"
            ) {
                continue;
            }
            let p = *routes
                .get(index)
                .ok_or_else(|| format!("unexpected {}", e.id))?;
            require!(
                next == e.id,
                "expected {next}, saw {} during {:#x}",
                e.id,
                p.input
            );
            let path_addr = 0x6457b5f0 + 16 * p.path_row;
            let script_off = p.script as usize - BASE;
            match e.id {
                "request" => {
                    e.expect(&[(0, RECEIVER), (1, p.input), (14, p.lr)])?;
                    let token = if p.input == 0x3026 {
                        0
                    } else {
                        2 * self.widths.len() as u32 + 1
                    };
                    require!(
                        words::<8>(&e.mem[0], 0) == [0x644fe0d8, token, 0, 0, 0, 0, 1, 0x10000],
                        "request token, method table or retained inputs"
                    );
                    next = "generation";
                }
                "generation" => {
                    self.gen += 1;
                    e.expect(&[(0, self.gen), (5, p.input), (6, 0x64407c40)])?;
                    next = "equal";
                }
                "equal" => {
                    e.expect(&[(0, 0x6434ca54), (1, self.gen), (2, self.gen)])?;
                    next = if holds == 0 { "callback" } else { "row" };
                }
                "callback" => {
                    e.expect(&[
                        (0, 0x6434ca54),
                        (1, p.from),
                        (2, p.callback),
                        (4, 0x643305e4),
                        (5, path_addr),
                    ])?;
                    require!(
                        words::<4>(&e.mem[0], 0) == [p.from, p.input, p.callback, p.input]
                            && e.mem[0]
                                == image[path_addr as usize - BASE..path_addr as usize - BASE + 16],
                        "callback row identity"
                    );
                    next = if p.input == 0x3012 { "mode" } else { "path" };
                }
                "mode" => {
                    e.expect(&[(0, 0x6434ca54), (3, 0)])?;
                    require!(
                        matches!(word(&e.mem[0], 0), 0x643e72d8 | 0x643e7e58),
                        "selector context"
                    );
                    next = "firstCheck";
                }
                "firstCheck" => {
                    e.expect(&[(0, 0)])?;
                    next = "secondCheck";
                }
                "secondCheck" => {
                    e.expect(&[(0, 0)])?;
                    next = "path";
                }
                "path" => {
                    e.expect(&[(0, p.path), (4, 0x643305e4), (5, path_addr)])?;
                    require!(
                        word(&e.mem[0], 0) == 1 + (p.to << 16)
                            && word(image, p.path as usize - BASE) == word(&e.mem[0], 0),
                        "one-hop path"
                    );
                    next = "install";
                }
                "install" => {
                    e.expect(&[
                        (0, p.row),
                        (2, p.script),
                        (3, 0x644086cc + p.row * 16),
                        (4, SEQ),
                    ])?;
                    require!(
                        words::<4>(&e.mem[0], 0) == [p.from, p.to, p.script, p.size]
                            && e.mem[0]
                                == image[0x64579548 - BASE + 16 * p.row as usize
                                    ..0x64579548 - BASE + 16 * p.row as usize + 16],
                        "installed transition differs from packaged directory"
                    );
                    cursor = 0;
                    next = "assign";
                }
                "assign" => {
                    let value = half(image, script_off + 2 * cursor);
                    cursor += 1;
                    let slot = (value >> 8) as usize;
                    require!((1..=13).contains(&slot), "module out of range");
                    e.expect(&[
                        (0, SEQ),
                        (1, p.script),
                        (2, cursor as u32),
                        (3, value),
                        (4, slot as u32 + 11),
                    ])?;
                    self.slots[slot - 1] = value;
                    if cursor == p.size as usize - 1 {
                        next = "wait";
                    }
                }
                "wait" => {
                    e.expect(&[(0, SEQ), (1, p.script), (2, p.size - 1), (3, p.mask)])?;
                    require!(
                        half(image, script_off + 2 * cursor) == p.mask,
                        "packaged marker"
                    );
                    check_seq(e, p, &self.slots)?;
                    frame_gen = self.gen;
                    next = "row";
                }
                "poll" => {
                    e.expect(&[(0, SEQ)])?;
                    check_seq(e, p, &self.slots)?;
                    self.polling = Some(e.mem[0].clone());
                    next = "matched";
                }
                "matched" => {
                    e.expect(&[(2, p.mask), (4, SEQ)])?;
                    check_seq(e, p, &self.slots)?;
                    require!(
                        self.polling.take().as_ref() == Some(&e.mem[0]),
                        "poll input changed before the decision"
                    );
                    match pending(&e.mem[0], p.mask) {
                        Some(slot) => {
                            require!(
                                p.input == 0x3026 && slot == 2 && half(&e.mem[0], 54) == 0x304,
                                "unexpected stale response in slot {slot}"
                            );
                            e.expect(&[(0, 0), (1, 0x304), (3, 2)])?;
                            holds += 1;
                            next = "equal";
                        }
                        None => {
                            e.expect(&[(0, 1), (3, 13)])?;
                            next = "completion";
                        }
                    }
                }
                "completion" => {
                    e.expect(&[(0, p.input)])?;
                    require!(
                        words::<11>(&e.mem[0], 0)
                            == [
                                p.input, self.gen, p.to, p.to, 0x6457b5f0, 392, p.path, 1, p.input,
                                p.to, 0
                            ],
                        "completion state"
                    );
                    if p.input == 0x3026 {
                        self.holds.push(holds);
                    }
                    index += 1;
                    next = "request";
                }
                _ => unreachable!(),
            }
        }
        require!(
            index == routes.len() && next == "request",
            "unfinished request"
        );
        if routes.len() == 2 {
            require!(count >= 1, "no 0x111 after press");
            self.widths.push(count);
            self.late_reads += late;
        }
        Ok(())
    }
}

pub fn inspect(t: &Trace, image: &[u8], press: bool) -> Check<Value> {
    let mut seq = Sequence {
        slots: START,
        gen: 1,
        holds: vec![],
        widths: vec![],
        late_reads: 0,
        polling: None,
    };
    for (i, token) in ROUTE.split_whitespace().enumerate().skip(1) {
        let v = &t.events[t.cuts[i - 1]..t.cuts[i]];
        let down = token.starts_with('p');
        let paths = if press && (down || token.starts_with('w')) {
            if t.profile != super::PROFILE {
                let irq = one(v, "irq")?;
                v[irq].expect(&[(0, 122), (1, 0x638a4a21)])?;
                require!(
                    positions(v, "irq2").is_empty()
                        && v.iter()
                            .position(|e| e.id == "request")
                            .is_some_and(|p| irq < p),
                    "wrong interrupt"
                );
            } else {
                transport(v, down).map_err(|s| format!("input {i}: {s}"))?;
            }
            if down {
                &ROUTES[..2]
            } else {
                &ROUTES[2..]
            }
        } else {
            require!(
                !v.iter().any(|e| is_control(e.id) && e.id != "completion"),
                "unexpected control at sample {i}"
            );
            &[]
        };
        seq.step(v, image, paths)
            .map_err(|s| format!("step {i}: {s}"))?;
    }
    Ok(json!({"last_generation":seq.gen,"widths_111":seq.widths,
        "release_polls_with_old_304":seq.holds,"extra_111_before_completion_read":seq.late_reads}))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn masks_keep_distinct_dependencies() {
        for (route, expected) in ROUTES.iter().zip([1024, 512, 512]) {
            let mut bytes = [0u8; 76];
            let mut count = 0;
            for subset in 0u32..8192 {
                for i in 0..13 {
                    bytes[50 + 2 * i] = ((subset >> i) & 1) as u8;
                }
                let pending = pending(&bytes, route.mask);
                let changed = subset & route.mask;
                assert_eq!(
                    pending,
                    (changed != 0).then_some(changed.trailing_zeros() as usize)
                );
                count += usize::from(pending.is_none());
            }
            assert_eq!(count, expected);
        }
    }

    #[test]
    fn release_is_sensitive_to_old_slot_two() {
        let mut state = [0; 76];
        state[28..30].copy_from_slice(&0x302u16.to_le_bytes());
        state[54..56].copy_from_slice(&0x304u16.to_le_bytes());
        assert_eq!(pending(&state, 0x800f), Some(2));
        state[54..56].copy_from_slice(&0x302u16.to_le_bytes());
        assert_eq!(pending(&state, 0x800f), None);
    }

    #[test]
    fn no_partial_switch_counts_as_an_edge() {
        assert!(transport(&[], true).is_err());
        let mut seq = Sequence {
            slots: START,
            gen: 1,
            holds: vec![],
            widths: vec![],
            late_reads: 0,
            polling: None,
        };
        assert!(seq.step(&[], &[], &ROUTES[..2]).is_err());
        assert!(seq.step(&[], &[], &[]).is_ok());
    }
}
