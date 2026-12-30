//! Fixed RAM witnesses distinguish a file copy from the later CPU descriptor accesses.
use super::*;

const SPANS: [(u32, u32); 4] = [
    (0x11e28c00, 48000),
    (0x11e34780, 40000),
    (0x11e3e400, 48000),
    (0x11e49f80, 40000),
];

fn edges(trace: &Trace, base: u32, bytes: u32, out: &mut Vec<u8>) -> Result<u32> {
    let mut start = None;
    for (delta, pc) in [
        (0, 0x602571f4),
        (4, 0x602571f8),
        (bytes - 8, 0x6025720c),
        (bytes - 4, 0x60257210),
    ] {
        let mut writes = trace
            .ram
            .iter()
            .filter(|v| v.pc == pc && v.pa == base + delta && v.write);
        let a = writes
            .next()
            .ok_or_else(|| format!("missing kernel copy to {:#x}", base + delta))?;
        require!(
            writes.next().is_none() && a.size == 4 && a.repeat == 1 && a.value <= u32::MAX as u64,
            "ambiguous kernel store at {}",
            a.at
        );
        let first = *start.get_or_insert(a.va);
        require!(
            first.checked_add(delta) == Some(a.va),
            "discontinuous user address at line {}",
            a.at
        );
        out.extend_from_slice(&(a.value as u32).to_le_bytes());
    }
    let va = start.unwrap();
    require!(
        trace.ram.iter().any(|a| a.pc == 0x6017bdb0
            && a.pa == base
            && a.va == va
            && a.write
            && a.size == 1
            && a.value == 0),
        "missing file_read_actor control for {base:#x}"
    );
    Ok(va)
}

fn returned_read(hits: &[Hit], dst: u32, bytes: u32) -> Result<(usize, usize)> {
    let mut matched = None;
    for (i, h) in hits.iter().enumerate() {
        if h.id != "vfs" || h[1] != dst || h[2] != bytes {
            continue;
        }
        let ret = hits[i + 1..]
            .iter()
            .find(|r| matches!(r.id.as_str(), "returned" | "vfs") && r[SP] == h[SP])
            .ok_or("missing vfs_read return")?;
        require!(
            ret.id == "returned"
                && h[0] == h[4]
                && h[5] == dst
                && h[8] == bytes
                && ret[0] == bytes
                && ret[4] == h[4]
                && ret[5] == dst
                && ret[8] == bytes,
            "different file or short read on line {}",
            ret.at
        );
        require!(
            matched.is_none(),
            "repeated read of {bytes} bytes to {dst:#x}"
        );
        matched = Some((h.at, ret.at));
    }
    matched.ok_or_else(|| format!("no read of {bytes} bytes to {dst:#x}"))
}

// Follow the first job after publication in this same execution. The flow
// profile separately observes the individual register stores and readbacks.
fn first_job(hits: &[Hit], wide: bool) -> Result<Vec<usize>> {
    let mut next = hits.iter().filter(|h| {
        matches!(
            h.id.as_str(),
            "movie" | "read" | "first" | "pair" | "submit" | "result" | "kick" | "runret"
        )
    });
    let mut calls = Vec::new();
    for unit in 0..=u32::from(wide) {
        let part: Vec<_> = next.by_ref().take(8).collect();
        let [m, read, first, pair, submit, result, kick, end] = part.as_slice() else {
            return Err("missing initial movie path".into());
        };
        require!(
            part.iter()
                .map(|h| h.id.as_str())
                .eq(["movie", "read", "first", "pair", "submit", "result", "kick", "runret"])
                && (m[0], m[1] >> 28, m[2], m[LR], m[SP])
                    == (
                        hits[0][0],
                        unit,
                        PRIMARY,
                        if wide { 0x63919439 } else { 0x63915c73 },
                        hits[0][SP]
                    )
                && (read[3], read[5], read[6], read[7]) == (SUB, PRIMARY, m[0], m[1])
                && first[0] <= u32::from(!wide)
                && (pair[2], pair[3], pair[4])
                    == (PAIR[2 * first[0] as usize], 88000, 0x64393a20 + 0xb4 * unit)
                && (submit[0], submit[6], submit[5], result[0])
                    == (0x34 + 3 * unit, pair[2], pair[3], 0)
                && (kick[3], kick[2], end[0]) == (0xf3810000 + 0x100000 * unit, 1, 0),
            "wrong initial tap submission on line {}",
            m.at
        );
        calls.push(submit.at);
    }
    Ok(calls)
}

pub(super) fn check(trace: &Trace, wide: bool) -> Result<Value> {
    let mut data = Vec::new();
    let mut reads = Vec::new();
    for (base, bytes) in SPANS {
        let va = edges(trace, base, bytes, &mut data)?;
        let (begin, end) = returned_read(&trace.hits, va, bytes)?;
        require!(
            trace
                .ram
                .iter()
                .filter(|a| (base..base + bytes).contains(&a.pa)
                    && (0x602571f4..=0x60257210).contains(&a.pc)
                    && a.write)
                .all(|a| a.at > begin && a.at < end),
            "copy outside read of {bytes} bytes to {va:#x}"
        );
        reads.push((begin, end));
    }
    let expected = if wide {
        "b781b8cf76c6c78d619f89450a3a477a06512fa426429a00f5fe856260170ed4"
    } else {
        "34b310c2f42b8f4be8a7d46e10cc9f4b985b8121781c57d1c79c88817253c401"
    };
    require!(
        sha(&data) == expected,
        "the 16 copied words do not match the extracted files"
    );
    for (slot, owner) in [(0x0434c424, PAIR[0]), (0x0434c45c, PAIR[2])] {
        for (pc, write) in [(0x63940c32, true), (0x63d3cb34, false)] {
            require!(
                trace.ram.iter().any(|a| a.pa == slot
                    && a.pc == pc
                    && a.write == write
                    && a.size == 4
                    && a.value == owner as u64),
                "missing owner access at {slot:#x}"
            );
        }
    }
    let hits = &trace.hits;
    let start = hits
        .iter()
        .position(|h| h.id == "file")
        .ok_or("no path builder")?;
    let end = hits
        .iter()
        .position(|h| h.id == "movie")
        .ok_or("no scheduled movie")?;
    require!(start < end, "no pre-movie file selection");
    let prefix = &hits[start..end];
    let first = prefix
        .iter()
        .position(|h| h.id == "vd")
        .ok_or("no initial publication")?;
    let ready = prefix
        .iter()
        .position(|h| h.id == "ready" && h[0] == 1)
        .ok_or("no ready manager response")?;
    require!(
        first < ready
            && prefix[first].regs[..4] == [0; 4]
            && one(&prefix[..first], "ready")?[0] == 0,
        "unexpected initial tap state"
    );
    let warm = prefix[..ready]
        .iter()
        .rposition(|h| h.id == "file")
        .ok_or("missing warm request")?;
    let output = prefix[ready..]
        .iter()
        .find(|h| h.id == "vd")
        .ok_or("missing first complete publication")?;
    require!(
        prefix[0].at < reads[0].0
            && reads.windows(2).all(|r| r[0].1 < r[1].0)
            && reads[3].1 < output.at,
        "unexpected file read order"
    );
    require!(
        output.regs[..4] == PAIR && output[7] == 0x64351e44,
        "wrong published pair"
    );
    for (frame, action) in [(&prefix[..first], 1), (&prefix[warm..ready], 0)] {
        let p = one(frame, "paths")?;
        require!(
            frame[0][3] == if wide { 4 } else { 0 }
                && one(frame, "manager")?[1] == 0x6434c400
                && [p[3], p[9], p[10], p[11]] == [48000, 40000, 48000, 40000],
            "wrong four-file request"
        );
        let actions: Vec<_> = frame
            .iter()
            .filter(|h| h.id == "action" && h[4] == 0x6434c400)
            .collect();
        require!(
            actions.len() == 4
                && actions.iter().enumerate().all(|(i, h)| (h[0], h[6], h[11])
                    == (action, i as u32, 0x6434c488 + 0xf8 * i as u32)),
            "unexpected manager actions"
        );
    }
    for (i, (addr, len)) in SPANS.into_iter().enumerate() {
        let entry = 0x6434c488 + 0xf8 * i as u32;
        let row: Vec<_> = prefix[warm..ready]
            .iter()
            .filter(|x| x[4] == entry && matches!(x.id.as_str(), "add" | "address" | "size"))
            .collect();
        let [add, address, size] = row.as_slice() else {
            return Err("missing row computation".into());
        };
        require!(
            add.id == "add"
                && address.id == "address"
                && size.id == "size"
                && add[6] == 0x6434c41c + 0x38 * (i as u32 / 2)
                && add[0] == 48000 * (i as u32 % 2)
                && address[3] == addr
                && size[0] == len
                && size[5] == address[5],
            "wrong manager row {i}"
        );
    }
    Ok(
        json!({"kernel_boundary_sha256":expected,"read_lines":reads,"initial_actions":[1,1,1,1],
              "ready_actions":[0,0,0,0],"first_publication_line":output.at,
              "first_submit_lines":first_job(&hits[end..],wide)?}),
    )
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn vfs_return_needs_the_requested_buffer_file_and_length() {
        let start = 0x100000;
        let size = 48000;
        let mut s = vec![
            hit(
                1,
                "vfs",
                &[
                    (0, 1),
                    (1, start),
                    (2, size),
                    (4, 1),
                    (5, start),
                    (8, size),
                    (SP, 0x6000),
                ],
            ),
            hit(2, "returned", &[(0, 42), (SP, 0x8000)]),
            hit(
                3,
                "returned",
                &[(0, size), (4, 1), (5, start), (8, size), (SP, 0x6000)],
            ),
        ];
        returned_read(&s, start, size).unwrap();
        for (reg, value) in [(0, size - 1), (4, 2), (5, start + 4), (SP, 0x7000)] {
            let original = s[2][reg];
            s[2].regs[reg] = value;
            assert!(returned_read(&s, start, size).is_err());
            s[2].regs[reg] = original;
        }
    }

    #[test]
    fn the_single_byte_touch_is_not_the_file_payload() {
        let base = SPANS[0].0;
        let mut trace = Trace::default();
        for (i, (off, pc)) in [
            (0, 0x6017bdb0),
            (0, 0x602571f4),
            (4, 0x602571f8),
            (47992, 0x6025720c),
            (47996, 0x60257210),
        ]
        .into_iter()
        .enumerate()
        {
            trace.ram.push(Access {
                at: i + 1,
                pc,
                va: 0x100000 + off,
                pa: base + off,
                write: true,
                size: if i == 0 { 1 } else { 4 },
                value: i as u64,
                repeat: 1,
            });
        }
        let mut bytes = vec![];
        assert_eq!(edges(&trace, base, 48000, &mut bytes).unwrap(), 0x100000);
        assert_eq!(bytes.len(), 16);
        trace.ram[4].va += 4;
        assert!(edges(&trace, base, 48000, &mut Vec::new()).is_err());
        trace.ram.truncate(1);
        assert!(edges(&trace, base, 48000, &mut Vec::new()).is_err());
    }
}
