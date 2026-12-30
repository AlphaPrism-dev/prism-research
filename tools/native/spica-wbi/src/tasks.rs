use super::*;

// Resource IDs are indices into the 0x38-byte records at 0x6433dbd0.
// Match the actual destination of each handle store with the later caller.
fn scheduled(s: &[Hit], stage: &Hit, wide: bool) -> Result<[usize; 2]> {
    let (param, task, f, sp) = (stage[4], stage[6], stage[9], stage[SP]);
    let (bl, after, unit) = if wide {
        ("share4", "shared4", 0x2d8)
    } else {
        ("share", "shared", 0x293)
    };
    let a = one(s, bl)?;
    let z = one(s, after)?;
    let key = (f + 1) << 8;
    require!(
        (a[0], a[1], a[2], a[4], a[6], a[9], a[SP], z[0])
            == (param + 0x10c, unit, key, param, task, f, sp, 0),
        "wrong DMM share request or result on line {}",
        a.at
    );
    let lo = s.partition_point(|h| h.at <= a.at);
    let hi = s.partition_point(|h| h.at < z.at);
    require!(lo < hi && sp > 0x120, "invalid share interval");
    let q = &s[lo..hi];
    let req = one(q, "req")?;
    let op = one(q, "op")?;
    let put = one(q, "put")?;
    let svc = one(q, "svc")?;
    let bx = q
        .iter()
        .find(|h| h.id == "bx" && h[LR] == 0x6394048d && h[0] == svc[0])
        .ok_or("missing DMM service call")?;
    let ret = q
        .iter()
        .find(|h| h.id == "ret" && h.at > bx.at && h[SP] == bx[SP])
        .ok_or("missing DMM service return")?;
    let post = one(q, "post")?;
    // This service can be interleaved with other calls through the same BLX.
    // Key on the request, service stack and continuation, not a global hit count.
    require!(
        [req, op, put, svc, bx, ret, post]
            .windows(2)
            .all(|p| p[0].at < p[1].at)
            && (req[0], req[1], op[3], put[5], put[7], svc[0], bx[5], ret[0], post[0])
                == (unit, key, 12, unit, key, sp - 0x120, unit, 0, 0),
        "inconsistent DMM packet on line {}",
        a.at
    );
    let stores: Vec<_> = s[..lo].iter().filter(|h| h.id == "resource").collect();
    let ids: &[u32] = if wide {
        &[11, 14, 33, 34, 16, 17, 36, 37, 20, 21]
    } else {
        &[11, 33, 16, 36, 20]
    };
    require!(
        stores.len() == ids.len()
            && stores
                .iter()
                .zip(ids)
                .all(|(h, id)| h[6] == 0x6433dbd0 + id * 56),
        "different resource order near line {}",
        stage.at
    );
    let get = |id| stores[ids.iter().position(|v| *v == id).unwrap()];
    let mut rc_returns = [0; 2];
    let mut start = hi;
    for u in 0..=u32::from(wide) {
        let end = if wide { "splitpost" } else { "singlepost" };
        let pos = s[start..]
            .iter()
            .position(|h| h.id == end)
            .ok_or("missing return to movie task")?
            + start;
        let part = &s[start..=pos];
        let rc = one(part, "rc")?;
        let r = one(part, if wide { "rctwo" } else { "rcone" })?;
        let m = one(part, "movie")?;
        let pair = one(part, "pair")?;
        let submit = one(part, "submit")?;
        let result = one(part, "result")?;
        let selected = one(part, "first")?[0];
        let load = one(part, "load")?;
        require!(
            selected <= u32::from(!wide)
                && load[3] == 0x64393ab8 + 0xb4 * u + 8 * selected
                && submit[6] == pair[2]
                && submit[5] == pair[3],
            "wrong first selector at {}",
            m.at
        );
        let drive = get(if u == 0 { 11 } else { 14 });
        let handle = get(16 + u);
        let src = get(33 + u);
        let dst = get(36 + u);
        require!(
            (drive[1], drive[3], handle[1], handle[3], src[1], src[3], dst[1])
                == (
                    param + 0xcfc + 4 * u,
                    rc[1],
                    param + 0xe08 + 4 * u,
                    m[1],
                    sp + if wide { 0x594 + 4 * u } else { 0x4b0 },
                    m[3],
                    sp + if wide { 0x57c + 4 * u } else { 0x4bc }
                ),
            "resource handoff mismatch at {}",
            m.at
        );
        require!(
            (rc[0], rc[SP], rc[LR], r[SP])
                == (param, sp, if wide { 0x6391941d } else { 0x63915c4f }, sp)
                && (m[0], m[1] >> 28, m[2], m[SP], m[LR])
                    == (
                        param,
                        u,
                        PRIMARY,
                        sp,
                        if wide { 0x63919439 } else { 0x63915c73 }
                    )
                && [
                    rc,
                    r,
                    m,
                    pair,
                    submit,
                    result,
                    one(part, "runret")?,
                    &s[pos]
                ]
                .windows(2)
                .all(|p| p[0].at < p[1].at)
                && (
                    pair[2],
                    pair[3],
                    submit[0],
                    result[0],
                    one(part, "runret")?[0],
                    s[pos][0]
                ) == (PAIR[2 * selected as usize], PAIR[1], 0x34 + u * 3, 0, 0, 0),
            "broken RC to SPICA chain near {}",
            m.at
        );
        require!(r[0] <= 1, "unexpected RC return register");
        rc_returns[r[0] as usize] += 1;
        start = pos + 1;
    }
    require!(
        s.iter().filter(|h| h.id == "movie").count() == if wide { 2 } else { 1 },
        "unexpected stripe count"
    );
    Ok(rc_returns)
}

#[derive(Default)]
struct Admission {
    last: Option<u32>,
    rejected: Option<(u32, u32)>,
    early: usize,
    next_other: usize,
    compared: usize,
}

impl Admission {
    fn admit(&mut self, s: &[Hit], stage: &Hit, done: &Hit, wide: bool) -> Result<bool> {
        let (f, task) = (stage[9], stage[6]);
        let request = one(s, if wide { "req4" } else { "request" })?;
        let sync = one(s, if wide { "ret4" } else { "sync" })?;
        require!(
            request[if wide { 2 } else { 3 }] == f && request[6] == task && request.at < sync.at,
            "wrong clock operand"
        );
        let bounds: Vec<_> = s
            .iter()
            .filter(|v| {
                v.at > request.at
                    && v.at < sync.at
                    && matches!(v[6], 0x6433de38 | 0x6433dee0)
                    && matches!(v.id.as_str(), "start" | "end")
            })
            .collect();
        if sync[0] == 0 {
            let [b] = bounds.as_slice() else {
                return Err("wrong number of refusal comparisons".into());
            };
            require!(
                b.id == "start"
                    && (b[6], b[5], b[3], done[0]) == (0x6433de38, f << 8, (f + 1) << 8, 5)
                    && self.last == Some(f),
                "different refusal at {}",
                sync.at
            );
            self.rejected = Some((f, task));
            self.early += 1;
            return Ok(false);
        }
        require!(sync[0] == 1, "unexpected SyncGet result");
        if !bounds.is_empty() {
            let entries: &[u32] = if wide {
                &[0x6433de38, 0x6433dee0]
            } else {
                &[0x6433de38]
            };
            require!(
                bounds.len() == entries.len() * 2,
                "incomplete resource interval"
            );
            for ([b, end], &entry) in bounds.as_chunks::<2>().0.iter().zip(entries) {
                require!(
                    b.id == "start"
                        && end.id == "end"
                        && b[6] == entry
                        && end[6] == entry
                        && (b[5], b[3], end[0], end[7])
                            == (
                                f << 8,
                                f.wrapping_sub(u32::from(wide)) << 8,
                                (f + 1) << 8,
                                (f + 1) << 8
                            ),
                    "different resource interval on line {}",
                    b.at
                );
            }
            self.compared += 1;
        }
        if let Some((prev, id)) = self.rejected.take() {
            if f == prev + 1 + u32::from(wide) && task != id {
                self.next_other += 1;
            }
        }
        self.last = Some(f);
        Ok(true)
    }
}

pub(super) fn check(trace: &Trace, mode: &str, origin: bool) -> Result<Value> {
    let hits = &trace.hits;
    let wide = mode != "hd";
    let mut accepted = 0;
    let mut earlier = [0; 2];
    let mut returns = [0; 2];
    let mut admission = Admission::default();
    let mut published = None;
    let mut previous: Option<&Hit> = None;
    let mut declined: Option<(&Hit, u32)> = None;
    let mut intervening = [0; 2];
    let mut contrary = Vec::new();
    let mut crossings = Vec::new();
    let mut inputs: BTreeMap<String, [u32; 3]> = BTreeMap::new();
    let mut source = origin::Inputs::default();
    let mut begin = None;
    let mut jobs = 0;
    for (i, h) in hits.iter().enumerate() {
        if h.id == "counter" && h[4] == 0x6435184c {
            published = Some(h[2]);
        }
        if h.id == "dispatch" {
            begin = Some(i);
        }
        if h.id != "job" {
            continue;
        }
        jobs += 1;
        let first = begin.take().ok_or("missing dispatch")?;
        let end = hits[i..]
            .iter()
            .position(|x| x.id == "done")
            .ok_or("incomplete final dispatch")?
            + i;
        let s = &hits[first..=end];
        let trampoline = one(s, "trampoline")?;
        let call = one(s, "call")?;
        let entry = one(s, if wide { "split" } else { "single" })?;
        let route = one(s, if wide { "route4" } else { "routeHD" })?;
        let f = one(s, if wide { "counter4" } else { "counterHD" })?;
        let stage = one(s, if wide { "stage4" } else { "stageHD" })?;
        let tag = one(s, "stage")?;
        let n = one(s, "ratioN")?;
        let d = one(s, "ratioD")?;
        let done = &hits[end];
        if origin {
            source.record(&hits[..first], stage, tag, done, &trace.ram)?;
        }
        let task = stage[6];
        let outcomes = inputs.entry(format!("{}/{}", n[3], d[3])).or_default();
        require!(
            [&s[0], trampoline, call, entry, route, f, stage, h, n, d, tag, done]
                .windows(2)
                .all(|p| p[0].at < p[1].at)
                && (
                    s[0][7],
                    trampoline[3],
                    call[0],
                    call[3],
                    entry[0],
                    entry[LR],
                    done[4]
                ) == (
                    task,
                    0x63d26151,
                    task,
                    if wide { 0x63917085 } else { 0x63913405 },
                    task,
                    0x63d26159,
                    task
                )
                && (route[0], route[4], f[3], f[9], stage[0], stage[5], h[0], h[3])
                    == (0, stage[4], 0x6435184c, stage[9], 2, PRIMARY, stage[4], 4)
                && published == Some(stage[9])
                && (n[4], d[4], n[SP], d[SP], tag[7])
                    == (stage[4], stage[4], h[SP] - 0x20, h[SP] - 0x20, h[SP] - 0x10)
                && (tag[5], tag[0], tag[1]) == (0x6434c868, n[3], d[3]),
            "unmatched dispatch on line {}",
            h.at
        );
        if wide {
            let kind = one(s, "param160")?[3];
            let gate = one(s, "paramd3c")?[3];
            require!(
                kind == if mode == "4k24" { 3 } else { 2 } && gate <= 1,
                "different split admission fields"
            );
            if gate == 0 {
                require!(done[0] == 1, "wrong early split return");
                earlier[0] += 1;
                outcomes[1] += 1;
                declined = Some((tag, done[0]));
                continue;
            }
        }
        if !admission.admit(s, stage, done, wide)? {
            earlier[1] += 1;
            outcomes[2] += 1;
            declined = Some((tag, done[0]));
            continue;
        }
        if wide {
            require!(one(s, "wide")?[3] == 3840, "different source width");
        }
        let rc = scheduled(s, stage, wide)?;
        // Only a call reaching the movie path replaces the current row.
        // Earlier stage-2 attempts also reach the staging store.
        let (zoom, choice) = selector(n[3], d[3], wide)?;
        require!(
            s.iter()
                .filter(|x| x.id == "first")
                .all(|x| (x[9], x[0]) == (zoom, choice)),
            "staged ratio disagrees with first selector on line {}",
            n.at
        );
        if let Some(old) = previous {
            let (last, index) = selector(old[0], old[1], wide)?;
            let mut later = s.iter().filter(|x| x.id == "second").peekable();
            if later.peek().is_some() {
                if (zoom > 96) != (last > 96) {
                    crossings.push((stage[9], zoom, last, choice, index));
                }
                // A declined task may stage another ratio after the last
                // accepted one, even with the same frame key.
                if let Some((miss, code)) = declined {
                    let (other, _) = selector(miss[0], miss[1], wide)?;
                    if other != last {
                        intervening[usize::from(code == 5)] += 1;
                    }
                    if (other > 96) != (last > 96) {
                        contrary.push((old.at, miss.at, tag.at, last, other, zoom, code));
                    }
                }
            }
            require!(
                later.all(|x| (x[7], x[0], x[9]) == (last, index, old[2] & 0xffff)),
                "retained ratio disagrees with second selector on line {}",
                n.at
            );
        }
        declined = None;
        previous = Some(tag);
        outcomes[0] += 1;
        returns[0] += rc[0];
        returns[1] += rc[1];
        require!(
            done[0] == 0,
            "task failed after submission on line {}",
            done.at
        );
        accepted += 1;
    }
    require!(
        accepted > 0
            && hits.iter().filter(|h| h.id == "movie").count()
                == accepted * if wide { 2 } else { 1 },
        "no scheduled path or unattributed movie call"
    );
    let mut report = json!({"job4":jobs,"through_dmm_rc":accepted,"rc_r0_zero_one":returns});
    if origin {
        report["origin"] = source.report();
    }
    report["compared_admissions"] = json!(admission.compared);
    report["parameter_crossings"] = json!(crossings);
    report["parameter_counts_by_return_0_1_5"] = json!(inputs);
    report["different_intervening_one_five"] = json!(intervening);
    report["opposite_intervening_rows"] = json!(contrary);
    report["refusal_then_different_slot_at_next_key"] = json!(admission.next_other);
    if wide {
        report["split_early_one_five"] = json!(earlier);
    } else {
        report["hd_early_five"] = json!(admission.early);
    }
    Ok(report)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn both_split_resources_cover_the_request_before_the_next_even_step() {
        let mut admission = Admission {
            rejected: Some((8, 2)),
            ..Default::default()
        };
        let stage = hit(0, "stage4", &[(9, 10), (6, 3)]);
        let done = hit(7, "done", &[]);
        let mut events = vec![hit(1, "req4", &[(2, 10), (6, 3)])];
        for (i, record) in [0x6433de38, 0x6433dee0].into_iter().enumerate() {
            events.push(hit(
                2 + i * 2,
                "start",
                &[(6, record), (5, 10 << 8), (3, 9 << 8)],
            ));
            events.push(hit(
                3 + i * 2,
                "end",
                &[(6, record), (0, 11 << 8), (7, 11 << 8)],
            ));
        }
        events.push(hit(6, "ret4", &[(0, 1)]));
        events[3].regs[3] = 10 << 8;
        assert!(admission.admit(&events, &stage, &done, true).is_err());
        events[3].regs[3] = 9 << 8;
        assert!(admission.admit(&events, &stage, &done, true).unwrap());
        assert_eq!((admission.compared, admission.next_other), (1, 1));
    }

    #[test]
    fn a_rejected_attempt_does_not_identify_the_next_task() {
        let mut hd = Admission {
            last: Some(9),
            ..Default::default()
        };
        let mut s = vec![
            hit(1, "request", &[(3, 9), (6, 2)]),
            hit(2, "start", &[(6, 0x6433de38), (5, 9 << 8), (3, 10 << 8)]),
            hit(3, "sync", &[(0, 0)]),
        ];
        let done = hit(4, "done", &[(0, 5)]);
        let mut stage = hit(0, "stageHD", &[(6, 2), (9, 9)]);
        assert!(!hd.admit(&s, &stage, &done, false).unwrap());
        s[0].regs[3] = 10;
        s[0].regs[6] = 3;
        stage.regs[9] = 10;
        stage.regs[6] = 3;
        s[1].regs[5] = 10 << 8;
        s[2].regs[0] = 1;
        s[2].at = 4;
        assert!(hd.admit(&s, &stage, &done, false).is_err());
        s.insert(
            2,
            hit(3, "end", &[(0, 11 << 8), (6, 0x6433de38), (7, 11 << 8)]),
        );
        assert!(hd.admit(&s, &stage, &done, false).unwrap());
        assert_eq!((hd.early, hd.compared, hd.next_other), (1, 1, 1));
    }
}
