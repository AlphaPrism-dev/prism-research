use super::*;

pub(super) fn named<'a>(s: &'a [Hit], id: &str) -> Vec<&'a Hit> {
    s.iter().filter(|x| x.id == id).collect()
}

// Bind a selector observation to this task's stage-2 input, share request and
// RC continuation. A split task stages one ratio and calls RC once per stripe.
fn staged_input(hits: &[Hit], movie: &[Hit], wide: bool) -> Result<()> {
    let m = &movie[0];
    let (dispatch, share, shared, after_rc, unit) = if wide {
        ("stage4", "share4", "shared4", "rctwo", 0x2d8)
    } else {
        ("stageHD", "share", "shared", "rcone", 0x293)
    };
    let pos = hits
        .iter()
        .rposition(|h| h.id == dispatch)
        .ok_or("no stage before movie")?;
    let before = &hits[pos..];
    let task = &before[0];
    let job = one(before, "job")?;
    let row = one(before, "stage")?;
    let req = one(before, share)?;
    let ret = one(before, shared)?;
    let rc = before.iter().rfind(|h| h.id == "rc").ok_or("missing RC")?;
    let post = before
        .iter()
        .rfind(|h| h.id == after_rc)
        .ok_or("missing RC continuation")?;
    let fresh = one(movie, "fresh")?;
    let key = movie.iter().find(|h| h.id == "key").ok_or("missing key")?;
    let (param, f, sp) = (task[4], task[9], task[SP]);
    require!(
        [task, job, row, req, ret, rc, post, m]
            .windows(2)
            .all(|p| p[0].at < p[1].at)
            && (task[0], job[0], job[3], job[6], job[SP]) == (2, param, 4, task[6], sp)
            && (row[4], row[5], row[9], row[SP] + 0x50) == (0x6434c400, 0x6434c868, f, sp)
            && (req[0], req[1], req[2], req[6], req[SP], ret[0], ret[SP])
                == (param + 0x10c, unit, (f + 1) << 8, task[6], sp, 0, sp)
            && (rc[0], rc[SP], post[SP], m[0], m[SP]) == (param, sp, sp, param, sp)
            && (key[1], key[2]) == (f, row[5])
            && fresh.regs[..4] == row.regs[..4],
        "staged row or task changed before movie at {}",
        m.at
    );
    Ok(())
}

fn reads_snapshot(a: &Access) -> bool {
    !a.write && a.pa < 0x04355f34 && a.pa + a.size > 0x04355f24
}

// The AIF functions also serve unrelated image traffic. Match the tap base,
// descriptor pointer and stack, including the guest's own load after each control store.
fn programming(s: &[Hit], unit: u32, submit: &Hit, result: &Hit) -> Result<()> {
    let channel = 0x34 + 3 * unit;
    let base = 0xf3811300 + 0x100000 * unit;
    let sp = s[0][SP];
    let mut observed = Vec::new();
    for h in s {
        match h.id.as_str() {
            "length" | "write" | "control" | "ctlread" if h[5] == base => {
                require!(
                    h[SP] + 0x300 == sp && submit.at < h.at && h.at < result.at,
                    "AIF store outside the submission on line {}",
                    h.at
                );
                if h.id == "length" {
                    require!(h[1] == submit[1], "descriptor mismatch on line {}", h.at);
                }
                observed.push((h.id.as_str(), h[2]));
            }
            "enable" if h[2] == base => {
                require!(
                    h[0] == channel && h[SP] + 0x2a8 == sp && result.at < h.at,
                    "wrong enable on line {}",
                    h.at
                );
                observed.push(("enable", h[1]));
            }
            "enread" if h[5] == channel && h[SP] + 0x2a8 == sp => observed.push(("enread", h[2])),
            "kick" => observed.push(("kick", h[2])),
            _ => (),
        }
    }
    require!(
        observed
            == [
                ("length", PAIR[1]),
                ("write", submit[6]),
                ("control", 2),
                ("ctlread", 2),
                ("enable", 3),
                ("enread", 3),
                ("kick", 1)
            ],
        "unexpected tap stores or readback after line {}: {observed:x?}",
        s[0].at
    );
    Ok(())
}

// Compare the adjacent image channels in the same call. The length at
// +0x24 agrees with the image geometry only for these two channels.
fn image_channels(s: &[Hit], unit: u32, width: u32, height: u32) -> Result<()> {
    let core = 0xf3810000 + 0x100000 * unit;
    for (offset, channel) in [(0x1200, 0x33 + 3 * unit), (0x1280, 0x35 + 3 * unit)] {
        let base = core + offset;
        let writes = s.iter().filter_map(|h| match h.id.as_str() {
            "length" | "write" if h[5] == base => Some((h.id.as_str(), h[2])),
            "enable" if h[2] == base => Some(("enable", h[0])),
            _ => None,
        });
        require!(
            writes.eq([
                ("length", width * height * 2),
                ("write", 0xff000000),
                ("enable", channel)
            ]),
            "different image channel at {base:#x} near {}",
            s[0].at
        );
    }
    Ok(())
}

fn memory(ram: &[Access], s: &[Hit], slot: u32, index: u32) -> Result<()> {
    let mut expected = Vec::new();
    for (i, pc) in [0x6392d7b2, 0x6392d7bc, 0x6392d7c2, 0x6392d7c6]
        .into_iter()
        .enumerate()
    {
        expected.push((pc, 0x04351e44 + i as u32 * 4, false, PAIR[i] as u64));
    }
    for (i, word) in PAIR.iter().enumerate() {
        let off = 4 * i as u32;
        expected.push((0x63a19e94 + off, slot + off, true, *word as u64));
    }
    expected.push((
        0x63a1a154,
        slot + 8 * index,
        false,
        PAIR[2 * index as usize] as u64,
    ));
    expected.push((0x63a1a158, slot + 8 * index + 4, false, PAIR[1] as u64));
    let lo = ram.partition_point(|a| a.at < s[0].at);
    let hi = ram.partition_point(|a| a.at < s.last().unwrap().at);
    let mut observed = vec![];
    for a in ram[lo..hi]
        .iter()
        .filter(|a| (0x6392d7b2..=0x6392d7c6).contains(&a.pc) || (slot..slot + 16).contains(&a.pa))
    {
        require!(
            a.va == a.pa + 0x60000000 && a.size == 4 && a.repeat == 1,
            "wrong tap alias, width or repeat count on line {}",
            a.at
        );
        observed.push((a.pc, a.pa, a.write, a.value));
    }
    require!(
        observed == expected,
        "unexpected movie RAM access after line {}",
        s[0].at
    );
    Ok(())
}

pub(super) fn ratios(s: &[Hit], wide: bool, late: bool) -> Result<Vec<(u32, u32, u32)>> {
    let ratios = named(s, "ratio");
    let decisions = named(s, "choose");
    let gates = named(s, if wide { "isfour" } else { "threshold" });
    let n = 1 + usize::from(late);
    require!(
        ratios.len() == n && decisions.len() == n && gates.len() == n,
        "selector multiplicity at line {}",
        s[0].at
    );
    let mut inputs = vec![];
    for i in 0..n {
        let r = ratios[i];
        let d = decisions[i];
        let g = gates[i];
        let ret = one(s, if i == 0 { "first" } else { "second" })?;
        let (div_lr, sel_lr) = if i == 0 {
            (0x6398eeff, 0x6398ef3b)
        } else {
            (0x6398f0eb, 0x6398f0f5)
        };
        let (zoom, index) = selector(r[0], r[1], wide)?;
        require!(
            r.at < d.at
                && d.at < g.at
                && g.at < ret.at
                && r[LR] == div_lr
                && d[LR] == sel_lr
                && d[0] == zoom
                && d[1] == SUB
                && d[2] == if wide { 4 } else { 0 }
                && (wide || g[3] == 96)
                && ret[0] == index,
            "unexpected selector operands or result on line {}",
            d.at
        );
        inputs.push((r[0], r[1], index));
    }
    Ok(inputs)
}

#[derive(Default)]
struct Counts {
    keys: BTreeSet<u32>,
    units: [usize; 2],
    late: usize,
    skipped: Vec<(u32, u32)>,
    inputs: BTreeMap<String, [usize; 2]>,
    choices: [usize; 2],
    different: Vec<(u32, u32, u32)>,
    crossings: Vec<(u32, u32, u32, u32, u32, u32)>,
    remembered: Option<u32>,
    last_key: Option<u32>,
    current: Option<(u32, u32)>,
    previous: Option<(u32, u32)>,
}

// Independently check the two manager rows and the frame key in the RAM
// profile. The second stripe is allowed to replace the current row, but
// the saved row moves only on a new key.
fn history(
    ram: &[Access],
    s: &[Hit],
    c: &mut Counts,
    key: &Hit,
    ratios: &[(u32, u32, u32)],
) -> Result<()> {
    let (now, saved, stamp) = (0x0434c880, 0x0434c898, 0x0434c8b0);
    let (n, d, _) = ratios[0];
    let (old, f) = (key[3], key[1]);
    let mut expected = vec![
        (0x63d3cd98, stamp, false, old),
        (0x63d3cd9a, stamp, true, f),
    ];
    if old != f {
        let last = c.current.unwrap_or((0, 0));
        expected.extend([
            (0x63d3cdd8, now, false, last.0),
            (0x63d3cdd8, now + 4, false, last.1),
            (0x63d3cdda, saved, true, last.0),
            (0x63d3cdda, saved + 4, true, last.1),
        ]);
        c.previous = Some(last);
    }
    let prev = c.previous.ok_or("no previous row")?;
    expected.extend([
        (0x63d3cdea, now, true, n),
        (0x63d3cdea, now + 4, true, d),
        (0x6392d7fa, now, false, n),
        (0x6392d7fe, now + 4, false, d),
        (0x63d3cd98, stamp, false, f),
        (0x63d3cd9a, stamp, true, f),
        (0x63920fd0, saved, false, prev.0),
        (0x63920fd0, saved + 4, false, prev.1),
    ]);
    let lo = ram.partition_point(|a| a.at < s[0].at);
    let hi = ram.partition_point(|a| a.at < s.last().unwrap().at);
    let rows = ram[lo..hi].iter().filter(|a| (now..=stamp).contains(&a.pa));
    require!(
        rows.clone().all(|a| a.va == a.pa + 0x60000000
            && a.size == 4
            && a.repeat == 1
            && a.value <= u32::MAX as u64),
        "unexpected row access width or count near line {}",
        s[0].at
    );
    let words = rows.map(|a| (a.pc, a.pa, a.write, a.value as u32));
    require!(
        words.eq(expected) && ratios.get(1).is_none_or(|r| (r.0, r.1) == prev),
        "wrong retained row on line {}",
        s[0].at
    );
    c.current = Some((n, d));
    Ok(())
}

fn check_movie(s: &[Hit], trace: &Trace, flow: bool, wide: bool, c: &mut Counts) -> Result<()> {
    let m = &s[0];
    let last = s.last().unwrap();
    let unit = m[1] >> 28;
    require!(
        unit == u32::from(wide && c.units[0] > c.units[1])
            && m[2] == PRIMARY
            && m[LR] == if wide { 0x63919439 } else { 0x63915c73 }
            && last[SP] == m[SP]
            && last[0] == 0,
        "wrong call site or return on line {}",
        m.at
    );
    let read = one(s, "read")?;
    let ctl = 0x64393a20 + 0xb4 * unit;
    let (width, height) = if wide { (1984, 2160) } else { (1920, 1080) };
    let geom = one(s, "geometry")?;
    require!(
        (
            read[3],
            read[4],
            read[5],
            read[6],
            read[7],
            read[SP] + 0x250
        ) == (SUB, width, PRIMARY, m[0], m[1], m[SP])
            && (geom[4], geom[2]) == (width, height),
        "wrong vector, parameter or stripe on line {}",
        read.at
    );
    let keys = named(s, "key");
    require!(keys.len() == 2, "missing key check on line {}", m.at);
    let frame = keys[0][1];
    let changed = keys[0][3] != frame;
    require!(
        keys[0][0] == 0x6434c880
            && keys[0][LR] == 0x63d3cdd1
            && keys[1][0] == keys[0][0]
            && keys[1][1] == frame
            && keys[1][3] == frame
            && keys[1][LR] == 0x63d3cdad
            && changed == (unit == 0)
            && c.last_key.is_none_or(|k| k == keys[0][3]),
        "unexpected current/previous key on line {}",
        keys[0].at
    );
    if changed {
        require!(c.keys.insert(frame), "reused frame key on line {}", m.at);
    }
    c.last_key = Some(frame);
    let tag = one(s, "tag")?;
    let gate = one(s, "gate")?;
    let branch = one(s, "branch")?;
    let late = gate[0] == 0;
    let leg = one(s, if late { "secondcall" } else { "skip" })?;
    require!(
        tag[1] == 0x6434c400
            && tag[3] == frame
            && gate[0] <= 1
            && branch[8] == gate[0]
            && tag.at < keys[1].at
            && keys[1].at < gate.at
            && gate.at < branch.at
            && branch.at < leg.at
            && named(s, "second").len() == usize::from(late)
            && named(s, if late { "skip" } else { "secondcall" }).is_empty(),
        "wrong retained-row branch on line {}",
        branch.at
    );
    let inputs = ratios(s, wide, late)?;
    if late {
        require!(
            leg.at < one(s, "second")?.at && one(s, "second")?.at < geom.at,
            "late selector out of order"
        );
        c.late += 1;
    } else {
        c.skipped.push((frame, tag[2]));
    }
    for (i, (n, d, _)) in inputs.iter().enumerate() {
        c.inputs.entry(format!("{n}/{d}")).or_default()[i] += 1;
    }
    let index = inputs[0].2;
    c.choices[index as usize] += 1;
    if late && inputs[1].2 != index {
        c.different.push((frame, index, inputs[1].2));
    }
    let address = PAIR[2 * index as usize];
    if late && inputs[0].1 == 16 && inputs[1].1 == 16 && (inputs[0].0 > 24) != (inputs[1].0 > 24) {
        c.crossings
            .push((frame, inputs[0].0, inputs[1].0, index, inputs[1].2, address));
    }
    let setter = one(s, "setret")?;
    let load = one(s, "load")?;
    let pair = one(s, "pair")?;
    let submit = one(s, "submit")?;
    let result = one(s, "result")?;
    let kick = one(s, "kick")?;
    let expand = one(s, "expand")?;
    let run = one(s, "runret")?;
    let order = [
        read,
        setter,
        keys[0],
        one(s, "first")?,
        load,
        pair,
        submit,
        result,
        expand,
        tag,
        leg,
        geom,
        kick,
        run,
        last,
    ];
    require!(
        order.windows(2).all(|p| p[0].at < p[1].at)
            && (load[4], load[2], load[3], pair[2], pair[3], pair[LR])
                == (
                    ctl,
                    19 + index,
                    ctl + 0x98 + 8 * index,
                    address,
                    PAIR[1],
                    0x63a1a15f
                )
            && (submit[0], submit[6], submit[5], result[SP])
                == (0x34 + unit * 3, address, PAIR[1], submit[SP])
            && [setter, result, expand, run].iter().all(|h| h[0] == 0)
            && (kick[3], kick[2]) == (0xf3810000 + 0x100000 * unit, 1),
        "not an accepted pair on line {}",
        m.at
    );
    if flow {
        let save = one(s, "save")?;
        let fresh = one(s, "fresh")?;
        let prev = one(s, "prev")?;
        if changed {
            let shift = one(s, "rotate")?;
            require!(
                shift[5] == 0x6434c898
                    && shift.at < fresh.at
                    && c.current.is_none_or(|old| old == (shift[0], shift[1])),
                "rotation does not preserve the current ratio at {}",
                shift.at
            );
            c.previous = Some((shift[0], shift[1]));
        }
        c.current = Some((fresh[0], fresh[1]));
        require!(
            save[0] == ctl
                && [save[6], save[5], save[2], save[3]] == PAIR
                && named(s, "rotate").len() == usize::from(changed)
                && c.previous == Some((prev[0], prev[1]))
                && one(s, "history")?[LR] == 0x6434c898
                && (fresh[0], fresh[1]) == (inputs[0].0, inputs[0].1)
                && (!late
                    || (prev[0], prev[1], prev[2] & 0xffff) == (inputs[1].0, inputs[1].1, leg[9])),
            "wrong tap or history row on line {}",
            m.at
        );
        let state = one(s, "wait")?;
        require!(
            state[4] == 0x6434c8b4 && state[6] == tag[2],
            "wrong tag helper input"
        );
        if state[5] == 1 {
            let store = one(s, "remember")?;
            require!(
                store[4] == state[4] && store[6] == tag[2],
                "wrong first tag"
            );
            c.remembered = Some(tag[2]);
        } else {
            let cmp = one(s, "seen")?;
            require!(
                state[5] == 0 && Some(cmp[3]) == c.remembered && cmp[6] == tag[2],
                "wrong retained tag"
            );
        }
        require!(
            late == (Some(tag[2]) != c.remembered),
            "tag predicate contradicted on line {}",
            gate.at
        );
        programming(s, unit, submit, result)?;
        image_channels(s, unit, width, height)?;
    } else {
        memory(&trace.ram, s, ctl + 0x98 - 0x60000000, index)?;
        history(&trace.ram, s, c, keys[0], &inputs)?;
    }
    c.units[unit as usize] += 1;
    Ok(())
}

fn binding(trace: &Trace, wide: bool) -> Result<Value> {
    let cb = if wide { 0x63917085 } else { 0x63913405 };
    let (split, got) = if wide { (2, 0x1944) } else { (0, 0xff0) };
    let end = trace
        .hits
        .iter()
        .position(|h| h.id == "movie")
        .ok_or("missing consumer")?;
    let pre = &trace.hits[..end];
    let mut at = 0;
    let mut caller = None;
    for (i, h) in pre.iter().enumerate() {
        if h.id == "update" {
            at = i;
        }
        if h.id != "setJob" || h[3] != 4 {
            continue;
        }
        let s = &pre[at..=i];
        let Some(chosen) = s
            .iter()
            .find(|x| x.id == "callback" && x[7] == 0x64350ea0 && x[1] == cb)
        else {
            continue;
        };
        let slot = one(s, "got")?;
        let build = one(s, "build")?;
        let update = one(s, "updateCall")?;
        let install = one(s, "install")?;
        require!(
            s[0].id == "update"
                && s[0][3] == 1
                && s[0][5] == 0x64350f04
                && build[1] == 0x64350ea0
                && (slot[0], slot[1], slot[6]) == (split, got, 0x645a21e4)
                && (install[0], install[1], install[2]) == (0x6434cb50, 0x64350ea0, 92)
                && [build, slot, chosen, update, install, h]
                    .windows(2)
                    .all(|p| p[0].at < p[1].at),
            "bad descriptor installation near line {}",
            h.at
        );
        caller = Some(update[LR]);
        break;
    }
    let lr = caller.ok_or("no installed movie callback before the first consumer")?;
    let limit = trace.hits[end].at;
    // The observer buffers an access per reported CPU label. Match the
    // instructions and values without assuming a global flush order.
    for (pc, pa, write) in [
        (0x638b2bc2, 0x04350ec4, true),
        (0x63ab80c8, 0x04350ec4, false),
        (0x63ab80cc, 0x0434cb74, true),
        (0x639233fc, 0x0434cb74, false),
        (0x638a8902, 0x0434cb74, false),
    ] {
        require!(
            trace.ram.iter().any(|a| a.at < limit
                && a.pc == pc
                && a.pa == pa
                && a.va == pa + 0x60000000
                && a.write == write
                && a.size == 4
                && a.value == cb as u64),
            "missing descriptor word at {pc:#x}"
        );
    }
    let param = trace.hits[end][0];
    let i = pre
        .iter()
        .rposition(|h| h.id == "countRead" && h[4] == param)
        .ok_or("missing vector input")?;
    let seq = &pre[i..];
    let count = pre[..i]
        .iter()
        .rfind(|h| h.id == "count" && h[6] == 0x64350f04)
        .ok_or("no frame count store before vector setup")?;
    let mut frequency = BTreeMap::new();
    for row in trace
        .hits
        .iter()
        .filter(|h| h.id == "count" && h[6] == count[6] && h[1] == count[1])
    {
        *frequency.entry(row[0]).or_insert(0_u32) += 1;
    }
    let store = seq
        .iter()
        .find(|h| h.id == "selector" && h[4] == param)
        .ok_or("missing selector")?;
    let vector = seq
        .iter()
        .find(|h| h.id == "vector" && h[4] == param)
        .ok_or("missing vector")?;
    require!(
        seq[0][0] == PRIMARY
            && seq[0][3] > 0
            && count[0] == seq[0][3]
            && store[3] == 0
            && vector[0] == PRIMARY
            && store.at < vector.at,
        "unexpected vector routing"
    );
    let dispatch = pre
        .iter()
        .rposition(|h| h.id == "dispatch")
        .ok_or("missing dispatch")?;
    let task = pre[dispatch][7];
    let run = &pre[dispatch..];
    let entry = one(run, if wide { "split" } else { "single" })?;
    let stage = one(run, if wide { "stage4" } else { "stageHD" })?;
    let call = one(run, "call")?;
    let table = one(run, "trampoline")?;
    require!(
        (table[3], call[0], call[3], entry[0], entry[LR], stage[0], stage[4], stage[6])
            == (0x63d26151, task, cb, task, 0x63d26159, 2, param, task),
        "missing first stage-2 callback"
    );
    let assignment = pre[..dispatch]
        .iter()
        .rposition(|h| h.id == "assign" && h[5] == task + 8)
        .ok_or("no setup of the selected task")?;
    let a = &pre[assignment];
    require!(
        vector.at < a.at
            && (a[0], a[2], a[4], a[7]) == (0x63d26151, cb, task, 0x6434cb7c)
            && pre[assignment..dispatch]
                .iter()
                .any(|h| h.id == "enqueue" && h[0] == 0x6434b9d4 && h[1] == task),
        "wrong task callback or queue"
    );
    // A task address can be recycled. Only follow the assignment that
    // immediately precedes the first submitting dispatch for this slot.
    let mut stages = Vec::new();
    let mut queued = false;
    for h in &pre[assignment..] {
        if h.id == "enqueue" && h[0] == 0x6434b9d4 && h[1] == task {
            queued = true;
        }
        if h.id == stage.id && h[6] == task {
            require!(
                queued && h[4] == param,
                "unmatched task generation at {}",
                h.at
            );
            stages.push(h[0]);
            queued = false;
        }
    }
    require!(
        stages.first() == Some(&0) && stages.contains(&1) && stages.last() == Some(&2),
        "incomplete task history before first submission"
    );
    for (pc, write) in [(0x638a8904, true), (0x63d26152, false)] {
        require!(
            trace.ram.iter().any(|v| v.at > a.at
                && v.at < limit
                && v.pc == pc
                && v.pa + 0x60000000 == task + 0x10
                && v.write == write
                && v.size == 4
                && v.value == cb as u64),
            "missing task slot access at {pc:#x}"
        );
    }
    Ok(
        json!({"update_lr":format!("{lr:#x}"),"first_count":seq[0][3],"stages":stages,
               "frame_tag":count[1],"count_stores_for_tag":frequency,
               "first_parameter":format!("{param:#x}"),"first_task":format!("{task:#x}")}),
    )
}

pub(super) fn calls(hits: &[Hit], wide: bool) -> Result<Vec<(usize, usize)>> {
    let mut calls = Vec::new();
    let mut start = None;
    for (i, h) in hits.iter().enumerate() {
        if h.id == "movie" {
            require!(
                start.replace(i).is_none(),
                "unmatched call at line {}",
                h.at
            );
        }
        if h.id == "singlepost" || h.id == "splitpost" {
            let begin = start.take().ok_or("orphaned return")?;
            require!(
                wide == (h.id == "splitpost"),
                "wrong return site on line {}",
                h.at
            );
            calls.push((begin, i));
        }
    }
    require!(
        start.is_none() && !calls.is_empty(),
        "incomplete or missing movie"
    );
    Ok(calls)
}

pub(super) fn check(
    trace: &Trace,
    recording: &Recording,
    profile: &str,
    wide: bool,
    zoom: &str,
) -> Result<Value> {
    let flow = profile == "flow";
    let hits = &trace.hits;
    let mut c = Counts::default();
    for (begin, i) in calls(hits, wide)? {
        let before = c.crossings.len();
        if flow {
            staged_input(&hits[..begin], &hits[begin..=i], wide)?;
        }
        check_movie(&hits[begin..=i], trace, flow, wide, &mut c)?;
        if zoom == "sweep" && c.crossings.len() > before {
            require!(
                hits[begin].at > recording.before_first && hits[i].at <= recording.before_last,
                "threshold crossing outside the two MOVIE presses"
            );
        }
    }
    require!(
        c.late > 0
            && !c.skipped.is_empty()
            && c.units == [c.keys.len(), if wide { c.keys.len() } else { 0 }],
        "incomplete movie or missing branch control"
    );
    if zoom == "sweep" {
        require!(
            c.crossings.iter().any(|x| x.1 > 24) && c.crossings.iter().any(|x| x.1 <= 24),
            "no paired threshold crossing in both directions"
        );
    } else {
        let expected = if zoom == "2x" { "32/16" } else { "16/16" };
        require!(
            c.inputs.get(expected).is_some_and(|n| n[0] > 0 && n[1] > 0),
            "missing expected ratio in one of the two calls"
        );
    }
    let mut report = json!({"keys":c.keys.len(),"channels_34_37":c.units,"second_calls":c.late,
        "bypassed_frame_and_tag":c.skipped,"ratios_by_call":c.inputs,
        "selected_pairs":c.choices,"different_selectors":c.different,"crossings":c.crossings});
    if flow {
        let mut files = 0;
        let mut loaded = 0;
        let mut initial = 0;
        let mut armed = false;
        for (i, h) in hits.iter().enumerate().filter(|(_, x)| x.id == "file") {
            let n = hits[i..]
                .iter()
                .position(|x| x.id == "vd")
                .ok_or("incomplete VD_Pre")?;
            let s = &hits[i..=i + n];
            let paths = one(s, "paths")?;
            let ready = one(s, "ready")?;
            require!(
                h[3] == if wide { 4 } else { 0 }
                    && h[LR] == 0x63929503
                    && paths[1] == 0x6434c400
                    && [paths[3], paths[9], paths[10], paths[11]] == [48000, 40000, 48000, 40000]
                    && one(s, "flags")?[2] & 0x10 == 0
                    && one(s, "flags2")?[3] != 13,
                "unexpected file request or size gate at {}",
                h.at
            );
            let vd = &hits[i + n];
            require!(
                ready[0] <= 1
                    && vd[7] == 0x64351e44
                    && vd.regs[..4] == if ready[0] == 0 { [0; 4] } else { PAIR },
                "wrong VD_Pre pair"
            );
            if !armed || ready[0] == 0 {
                let mark = one(s, "mark")?;
                require!(
                    mark[0] == 0x6434c8b4
                        && mark[2] == 1
                        && mark[LR]
                            == if ready[0] == 0 {
                                0x63920ecf
                            } else {
                                0x63920ec3
                            },
                    "missing tag reset near {}",
                    ready.at
                );
            }
            armed = ready[0] != 0;
            if ready[0] != 0 {
                loaded += 1;
            } else if loaded == 0 {
                initial += 1;
            }
            files += 1;
        }
        require!(loaded > 0, "no nonzero movie publication");
        report["requests_ready_initially_empty"] = json!([files, loaded, initial]);
    } else {
        report["binding"] = binding(trace, wide)?;
        let mut stores = [0; 4];
        let mut populated = [0; 4];
        let mut dcv = 0;
        let mut nonzero = 0;
        let mut readers = BTreeSet::new();
        for a in &trace.ram {
            if a.pc == 0x63d3d5dc && (0x04355f24..0x04355f34).contains(&a.pa) && a.write {
                let i = ((a.pa - 0x04355f24) / 4) as usize;
                require!(
                    a.pa % 4 == 0
                        && a.va == a.pa + 0x60000000
                        && a.size == 4
                        && (a.value == 0 || a.value == PAIR[i] as u64),
                    "unexpected snapshot word at {}",
                    a.at
                );
                stores[i] += a.repeat;
                if a.value != 0 {
                    populated[i] += a.repeat;
                }
            }
            if a.pc == 0x639699f6 && a.pa == 0x04355f20 && !a.write {
                require!(
                    a.va == 0x64355f20 && a.size == 4 && matches!(a.value, 0 | 0xfe0f5e00),
                    "different DCV load at {}",
                    a.at
                );
                dcv += a.repeat;
                if a.value != 0 {
                    nonzero += a.repeat;
                }
            }
            if reads_snapshot(a) {
                readers.insert(format!("{:#x}", a.pc));
            }
        }
        require!(
            stores == [stores[0]; 4]
                && populated == [populated[0]; 4]
                && stores[0] > populated[0]
                && populated[0] > 0
                && nonzero > 0,
            "incomplete snapshot controls"
        );
        report["snapshot_first_word_writes"] = json!(stores[0]);
        report["snapshot_nonzero_writes_per_word"] = json!(populated[0]);
        report["dcv_reads"] = json!(dcv);
        report["dcv_nonzero_reads"] = json!(nonzero);
        report["overlapping_reader_pcs"] = json!(readers);
    }
    Ok(report)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_flow_must_keep_the_staged_task_row() {
        let mut events = vec![
            hit(
                1,
                "stage4",
                &[(0, 2), (4, 0x64000000), (6, 7), (9, 18), (SP, 0x8000)],
            ),
            hit(2, "job", &[(0, 0x64000000), (3, 4), (6, 7), (SP, 0x8000)]),
            hit(
                3,
                "stage",
                &[
                    (0, 25),
                    (1, 16),
                    (4, 0x6434c400),
                    (5, 0x6434c868),
                    (9, 18),
                    (SP, 0x7fb0),
                ],
            ),
            hit(
                4,
                "share4",
                &[
                    (0, 0x6400010c),
                    (1, 0x2d8),
                    (2, 19 << 8),
                    (6, 7),
                    (SP, 0x8000),
                ],
            ),
            hit(5, "shared4", &[(SP, 0x8000)]),
            hit(6, "rc", &[(0, 0x64000000), (SP, 0x8000)]),
            hit(7, "rctwo", &[(SP, 0x8000)]),
        ];
        let movie = vec![
            hit(8, "movie", &[(0, 0x64000000), (SP, 0x8000)]),
            hit(9, "key", &[(1, 18), (2, 0x6434c868)]),
            hit(10, "fresh", &[(0, 25), (1, 16)]),
        ];
        staged_input(&events, &movie, true).unwrap();
        events[2].regs[0] = 24;
        assert!(staged_input(&events, &movie, true).is_err());
        events[2].regs[0] = 25;
        events[5].regs[0] += 4;
        assert!(staged_input(&events, &movie, true).is_err());
    }

    fn access(pc: u32, pa: u32, write: bool, value: u32) -> Access {
        Access {
            at: 2,
            pc,
            va: pa + 0x60000000,
            pa,
            write,
            size: 4,
            value: value.into(),
            repeat: 1,
        }
    }

    #[test]
    fn adjacent_dcv_is_a_control_but_a_straddling_read_counts() {
        let mut a = access(0x639699f6, 0x04355f20, false, 0);
        assert!(!reads_snapshot(&a));
        a.size = 8;
        assert!(reads_snapshot(&a));
        a.pa = 0x04355f33;
        assert!(reads_snapshot(&a));
        a.pa += 1;
        assert!(!reads_snapshot(&a));
        assert!(!reads_snapshot(&access(
            0x63d3d5dc, 0x04355f24, true, PAIR[0]
        )));
    }

    #[test]
    fn identical_copies_do_not_identify_the_load_address() {
        let slot = 0x04393ab8;
        let s = [hit(1, "movie", &[]), hit(3, "singlepost", &[])];
        let mut ram: Vec<_> = [0x6392d7b2, 0x6392d7bc, 0x6392d7c2, 0x6392d7c6]
            .into_iter()
            .enumerate()
            .map(|(i, pc)| access(pc, 0x04351e44 + i as u32 * 4, false, PAIR[i]))
            .collect();
        for (i, w) in PAIR.iter().enumerate() {
            ram.push(access(
                0x63a19e94 + 4 * i as u32,
                slot + 4 * i as u32,
                true,
                *w,
            ));
        }
        ram.push(access(0x63a1a154, slot + 8, false, PAIR[2]));
        ram.push(access(0x63a1a158, slot + 12, false, PAIR[3]));
        memory(&ram, &s, slot, 1).unwrap();
        assert!(memory(&ram, &s, slot, 0).is_err());
        ram[0].pa = 0x04355f24;
        assert!(memory(&ram, &s, slot, 1).is_err());
    }

    #[test]
    fn image_channel_kick_and_zero_expansion_cannot_replace_the_tap() {
        let base = 0xf3911300;
        let mut s = vec![
            hit(1, "movie", &[(SP, 0x1000)]),
            hit(2, "submit", &[(1, 0xcc4), (6, PAIR[0])]),
            hit(
                3,
                "length",
                &[(SP, 0xd00), (5, base), (1, 0xcc4), (2, 88000)],
            ),
            hit(4, "write", &[(SP, 0xd00), (5, base), (2, PAIR[0])]),
            hit(5, "control", &[(SP, 0xd00), (5, base), (2, 2)]),
            hit(6, "ctlread", &[(SP, 0xd00), (5, base), (2, 2)]),
            hit(7, "result", &[]),
            hit(8, "expand", &[]),
            hit(9, "enable", &[(SP, 0xd58), (0, 0x37), (1, 3), (2, base)]),
            hit(10, "enread", &[(SP, 0xd58), (5, 0x37), (2, 3)]),
            hit(11, "kick", &[(2, 1)]),
        ];
        programming(&s, 1, &s[1], &s[6]).unwrap();
        for (i, k, v) in [
            (3, 5, base - 0x80),
            (3, 2, PAIR[2]),
            (9, 2, 2),
            (2, 1, 0xdd4),
        ] {
            let old = s[i][k];
            s[i].regs[k] = v;
            assert!(programming(&s, 1, &s[1], &s[6]).is_err());
            s[i].regs[k] = old;
        }
        let mut broken = s;
        broken.remove(3);
        assert!(programming(&broken, 1, &broken[1], &broken[5]).is_err());
    }

    #[test]
    fn old_row_and_current_row_are_distinct_calls() {
        let mut s = vec![
            hit(1, "ratio", &[(0, 16), (1, 16), (LR, 0x6398eeff)]),
            hit(2, "choose", &[(0, 64), (1, SUB), (2, 4), (LR, 0x6398ef3b)]),
            hit(3, "isfour", &[]),
            hit(4, "first", &[]),
            hit(5, "ratio", &[(0, 65535), (1, 65535), (LR, 0x6398f0eb)]),
            hit(6, "choose", &[(0, 64), (1, SUB), (2, 4), (LR, 0x6398f0f5)]),
            hit(7, "isfour", &[]),
            hit(8, "second", &[]),
        ];
        assert_eq!(
            ratios(&s, true, true).unwrap(),
            [(16, 16, 0), (65535, 65535, 0)]
        );
        assert!(ratios(&s, true, false).is_err());
        assert!(ratios(&s, false, true).is_err());
        s[5].regs[LR] = 0x6398ef3b;
        assert!(ratios(&s, true, true).is_err());
    }

    #[test]
    fn hd_above_threshold_changes_only_the_current_pair_in_this_fixture() {
        let mut s = vec![
            hit(1, "ratio", &[(0, 97), (1, 64), (LR, 0x6398eeff)]),
            hit(2, "choose", &[(0, 97), (1, SUB), (LR, 0x6398ef3b)]),
            hit(3, "threshold", &[(3, 96)]),
            hit(4, "first", &[(0, 1)]),
            hit(5, "ratio", &[(0, 96), (1, 64), (LR, 0x6398f0eb)]),
            hit(6, "choose", &[(0, 96), (1, SUB), (LR, 0x6398f0f5)]),
            hit(7, "threshold", &[(3, 96)]),
            hit(8, "second", &[]),
        ];
        assert_eq!(ratios(&s, false, true).unwrap(), [(97, 64, 1), (96, 64, 0)]);
        s[3].regs[0] = 0;
        assert!(ratios(&s, false, true).is_err());
    }
}
