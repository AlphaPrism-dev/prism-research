// E3000004. A single job owns both split calls, including the APL work
// after SPICA returns. Unrelated AIF users share the same store PCs.
use super::{movie, one, Hit, Recording, Result, LR, PRIMARY, SP};
use serde_json::{json, Value};
use std::collections::BTreeSet;

fn sequence<'a, const N: usize>(s: &'a [Hit], ids: [&str; N]) -> Result<[&'a Hit; N]> {
    let events: Vec<_> = s.iter().filter(|h| ids.contains(&h.id.as_str())).collect();
    require!(
        events.iter().map(|h| h.id.as_str()).eq(ids),
        "expected {ids:?} near line {}",
        s.first().map_or(0, |h| h.at)
    );
    events.try_into().map_err(|_| "wrong event count".into())
}

struct Job {
    param: u32,
    sp: u32,
    key: u32,
    wide: bool,
    ids: [u32; 3],
    bases: [u32; 3],
}

// Link each share call to the two stores in its wrapper. The key repeats
// across three different owners. The task parameter can be reused later.
fn owners(s: &[Hit], wide: bool) -> Result<Job> {
    let first = s.first().ok_or("missing share interval")?;
    let (param, sp, key) = (first[4], first[SP], first[2]);
    require!(
        (0x64000000..0x64500000).contains(&param)
            && (0x60001000..0x70000000).contains(&sp)
            && key == first[9].wrapping_add(1) << 8,
        "bad job pointers or key at {}",
        first.at
    );
    let specs = if wide {
        [
            (0x10c, 0x2d8, 0x63918dd7),
            (0x94, 0x20221c, 0x63918e75),
            (0x1c, 0x2d9, 0x63918f4f),
        ]
    } else {
        [
            (0x10c, 0x293, 0x6391513f),
            (0x94, 0x20221c, 0x639151db),
            (0x1c, 0x295, 0x6391585f),
        ]
    };
    let mut job = Job {
        param,
        sp,
        key,
        wide,
        ids: [0; 3],
        bases: [0; 3],
    };
    let mut rows = s.iter().filter(|h| match h.id.as_str() {
        "share" => h[SP] == sp,
        "owner" | "address" => h[SP] == sp - 0x88,
        _ => false,
    });
    let mut last = 0;
    for (i, (off, unit, lr)) in specs.into_iter().enumerate() {
        let call = rows.next().ok_or("missing share")?;
        let owner = rows.next().ok_or("missing handle store")?;
        let base = rows.next().ok_or("missing address store")?;
        require!(
            call.id == "share"
                && owner.id == "owner"
                && base.id == "address"
                && (call[0], call[1], call[2], call[3], call[4], call[6], call[LR])
                    == (param + off, unit, key, 1, param, first[6], lr)
                && (owner[0], owner[1], owner[4], owner[5]) == (0, 1, param + off, unit)
                && owner[3] < 0xffff
                && (base[0], base[1], base[3], base[4]) == (1, 1, param + off, param + off)
                && (1..0x40000000).contains(&base[5]),
            "share mismatch on line {}",
            call.at
        );
        job.ids[i] = owner[3];
        job.bases[i] = base[5];
        last = base.at;
    }
    let ret = one(s, if wide { "main4" } else { "mainHd" })?;
    require!(
        rows.next().is_none() && last < ret.at && ret[SP] == sp && ret[4] == param && ret[0] == 0,
        "wrong final share return at {}",
        ret.at
    );
    if wide {
        let [before, after] = sequence(s, ["splitBefore", "splitAfter"])?;
        require!(
            ret.at < before.at
                && [before, after].iter().all(|h| h[SP] == sp && h[4] == param)
                && (before[8], before[0], before[2], before[3]) == (3840, 1920, 2, 1920)
                && (after[2], after[0], after[3]) == (1984, 1856, 1984),
            "wrong split operands on line {}",
            after.at
        );
    }
    Ok(job)
}

fn channel(s: &[Hit], core: u32, output: bool, tag: u32, bytes: u32) -> Result<()> {
    let (begin, end, offset, number) = if output {
        ("dest", "destret", 0x1280, 0x35)
    } else {
        ("src", "srcret", 0x1200, 0x33)
    };
    let submit = one(s, begin)?;
    let ret = one(s, end)?;
    let base = 0xf3810000 + (core << 20) + offset;
    let writes: Vec<_> = s
        .iter()
        .filter(|h| h[5] == base && matches!(h.id.as_str(), "length" | "write" | "control"))
        .collect();
    require!(
        tag < 16
            && submit[0] == number + 3 * core
            && ret[0] == 0
            && submit[SP] == ret[SP]
            && writes.iter().all(|h| submit.at < h.at
                && h.at < ret.at
                && h[SP].checked_add(0x30) == Some(submit[SP]))
            && writes.iter().map(|h| (h.id.as_str(), h[2])).eq([
                ("length", bytes),
                ("write", 0xff000000),
                ("control", 0x802 | (tag << 16))
            ])
            && writes[0][1] == submit[1],
        "image channel at {base:#x} on line {}",
        submit.at
    );
    Ok(())
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum RcWidths {
    Nonzero(u32, u32),
    ZeroMultiplier(u32),
}

// At 0x638fcaf6 the taken arm of 0x638fc90c would have overwritten r11
// with the high half of u16 * u16 (zero). Only the other arm keeps 2.
fn rc_widths(hand: &Hit, param: u32) -> Result<RcWidths> {
    require!(
        (hand[7], hand[10], hand[11]) == (param + 0x14a, 0, 2)
            && (1..=0xffff).contains(&hand[9])
            && hand[9] != 1000,
        "unresolved RC width source at {}",
        hand.at
    );
    // P+0xcdc is a multiplier. Zero takes the step-repair branch, which
    // is distinct from a missing divisor or the 1000-dimension fallback.
    if hand[8] == 0 {
        require!(
            (hand[2], hand[6], hand[LR]) == (0x6434bd9c, 0x6434bd9c, 0x638fca7f),
            "unresolved zero multiplier on line {}",
            hand.at
        );
        return Ok(RcWidths::ZeroMultiplier(hand[9]));
    }
    require!(hand[8] <= 0xffff, "invalid multiplier on line {}", hand.at);
    Ok(RcWidths::Nonzero(hand[8], hand[9]))
}

struct RcOperands {
    widths: RcWidths,
    fields: [u32; 3],
    height: u32,
}

fn rc_operands(s: &[Hit], job: &Job, side: u32) -> Result<RcOperands> {
    let (n, h) = if job.wide { (1984, 2160) } else { (1920, 1080) };
    let x = 1856 * side;
    let (param, sp) = (job.param, job.sp);
    let [rc, pick, ix, iw, ox, ow, hand, post, _] = sequence(
        s,
        [
            "rc",
            "rcPick",
            "rcInX",
            "rcInW",
            "rcOutX",
            "rcOutW",
            "rcHandoff",
            if job.wide { "rctwo" } else { "rcone" },
            "movie",
        ],
    )?;
    require!(
        (rc[0], rc[SP], rc[LR], post[SP], post[4])
            == (
                param,
                sp,
                if job.wide { 0x6391941d } else { 0x63915c4f },
                sp,
                param
            )
            && pick[9] == if job.wide { sp + 0x55c } else { 0 }
            && [pick, ix, iw, ox, ow, hand]
                .iter()
                .all(|p| p[SP] == sp - 0x90)
            && [ix, iw, ox, ow].iter().all(|p| p[3] == 0x6434bfcc
                && p[4] == param + 0x838
                && p[5] == param + 0x14e
                && p[7] == param + 0x14a)
            && (ix[0], iw[0], ox[1], ow[0], ox[0]) == (x, n, x, n, h)
            && (ix[8], ix[11]) == (n, if job.wide { 60 } else { 56 })
            && (hand[0], hand[1]) == (rc[1], 0x6434bfcc),
        "wrong RC fields near line {}",
        rc.at
    );
    // r1 survives the +0x36 store. At +0x38, r1/r2 already
    // contain the halfwords for the next +0x3e/+0x42 stores.
    let fields = [ix[1], iw[1], iw[2]];
    require!(
        fields.iter().all(|n| *n <= 0xffff) && (1..=0xffff).contains(&ix[2]),
        "invalid RC halfword at {}",
        iw.at
    );
    Ok(RcOperands {
        widths: rc_widths(hand, job.param)?,
        fields,
        height: ix[2],
    })
}

fn spica(s: &[Hit], job: &Job, side: u32) -> Result<(u32, u32)> {
    let (n, h) = if job.wide { (1984, 2160) } else { (1920, 1080) };
    let (param, sp) = (job.param, job.sp);
    let [m, g, side_arg, out, send_out, _, input, send_in, _, kick, ret] = sequence(
        s,
        [
            "movie",
            "geometry",
            "side",
            "type3",
            "dest",
            "destret",
            "type3",
            "src",
            "srcret",
            "kick",
            if job.wide { "splitpost" } else { "singlepost" },
        ],
    )?;
    require!(
        (m[0], m[1] >> 28, m[2], m[SP], m[LR])
            == (
                param,
                side,
                PRIMARY,
                sp,
                if job.wide { 0x63919439 } else { 0x63915c73 }
            )
            && (g[2], g[3], g[4], g[6], g[7], g[SP]) == (h, m[3], n, param, m[1], sp - 0x250)
            && (side_arg[2], side_arg[SP]) == (side, g[SP])
            && (kick[2], kick[3]) == (1, 0xf3810000 + (side << 20))
            && (ret[0], ret[4], ret[SP]) == (0, param, sp),
        "wrong movie operands on line {}",
        m.at
    );
    for (packet, submit, link, lr, dest) in [
        (out, send_out, g[1], 0x63a1b3a3, true),
        (input, send_in, g[3], 0x63a1b33f, false),
    ] {
        require!(
            (packet[1], packet[2], packet[3], packet[6], packet[SP], packet[LR])
                == (link, 2 * n * h, submit[1], 2, sp - 0x2d0, lr)
                && packet[5] == sp - if dest { 0x214 } else { 0x244 }
                && packet[3] == sp - 0x2c4
                && submit[SP] == packet[SP],
            "wrong AIF descriptor on line {}",
            packet.at
        );
        channel(s, side, dest, link, 2 * n * h)?;
    }
    Ok((m[3], g[1]))
}

fn apl_addresses(
    s: &[Hit],
    job: &Job,
    side: u32,
    prior: u32,
    after: usize,
    before: usize,
) -> Result<()> {
    let sp = job.sp;
    // The left call queries DMM. The second call reads the saved words
    // and adds the result of the same half-width helper twice.
    let addr = job.bases[0] + 1920 * side;
    if side == 0 {
        require!(
            !s.iter()
                .any(|h| matches!(h.id.as_str(), "half" | "rightMe" | "rightMbl" | "copySub")),
            "right address operation on first side at {}",
            after
        );
        let [d, r, b, saved] = sequence(s, ["dmmRequest", "dmmReturned", "dmmAddress", "aplBase"])?;
        require!(
            after < d.at
                && saved.at < before
                && [d, r, b, saved]
                    .iter()
                    .all(|p| p[SP] == sp - 0x340 && p[5] == sp - 0x74 && p[4] == 0)
                && (d[0], d[1], d[2], d[3], r[0], b[0], saved[6])
                    == (
                        if job.wide { 0x2d8 } else { 0x293 },
                        job.ids[0],
                        1,
                        sp - 0x2c8,
                        0,
                        addr,
                        addr
                    ),
            "wrong ME address response on line {}",
            d.at
        );
    } else {
        require!(
            !s.iter().any(|h| matches!(
                h.id.as_str(),
                "dmmRequest" | "dmmReturned" | "dmmAddress" | "aplBase"
            )),
            "unexpected second ME request at {}",
            after
        );
        let [first, add_me, second, add_mbl, sub] =
            sequence(s, ["half", "rightMe", "half", "rightMbl", "copySub"])?;
        require!(
            after < first.at
                && sub.at < before
                && [first, add_me, second, add_mbl, sub]
                    .iter()
                    .all(|p| p[4] == 1 && p[5] == sp - 0x74 && p[SP] == sp - 0x340)
                && [first, second].iter().all(|p| p.regs[..3] == [19, 1, 4])
                && (first[LR], second[LR]) == (0x63754637, 0x63754877)
                && (add_me[0], add_me[3], add_mbl[0], add_mbl[3], sub[2])
                    == (1920, job.bases[0], 1920, job.bases[2], addr),
            "wrong right address arithmetic on line {}",
            add_me.at
        );
    }
    if side == 1 && prior != 0 {
        let [_, sub, _] = sequence(s, ["rightMe", "refSub", "rightMbl"])?;
        require!(
            (sub[2], sub[4], sub[5], sub[SP]) == (prior + 1920, side, sp - 0x74, sp - 0x340),
            "wrong previous ME operand on line {}",
            sub.at
        );
    } else {
        require!(
            !s.iter().any(|p| p.id == "refSub"),
            "unexpected reference subtraction"
        );
    }
    Ok(())
}

fn apl(s: &[Hit], job: &Job, side: u32, output: u32, previous: Option<u32>) -> Result<()> {
    let (w, h, n, small) = if job.wide {
        (3840, 2160, 1984, 540)
    } else {
        (1920, 1080, 1920, 648)
    };
    let (param, sp) = (job.param, job.sp);
    let (index, row, selector) = if job.wide {
        (side, side * 19, side + 2)
    } else {
        (4, 3, 1)
    };
    let bank = 0xf3850000 + (side << 20);
    let [a, lookup, id, link, unit, image_id, image_base, ret] = sequence(
        s,
        [
            "apl",
            "lookup",
            "aplId",
            "aplLink",
            "dmmOut",
            "imageId",
            "imageBase",
            "aplRet",
        ],
    )?;
    let [_, dw, dh, target, me, copy, reference, mbl, shift, sw, sh, fw, fh, dims] = sequence(
        s,
        [
            "aplRet", "descW", "descH", "target", "me", "copy", "ref", "mbl", "shift", "sizeW",
            "sizeH", "sizeW", "sizeH", "returned",
        ],
    )?;
    require!(
        (a[0], a[1] >> 31, a[2], a[3], a[SP], a[LR])
            == (
                param,
                side,
                PRIMARY,
                sp + if job.wide { 0x170 } else { 0x4c },
                sp,
                if job.wide { 0x63919515 } else { 0x63915d19 }
            )
            && (lookup[1], lookup[2], lookup[3], lookup[6], lookup[7])
                == (side, index, w, row, selector)
            && [id, link, unit, image_id, image_base, ret, dims]
                .iter()
                .all(|p| p[4] == param && p[SP] == sp - 0x198 && p[6] == a[1])
            && (
                id[2],
                link[3],
                unit[2],
                unit[3],
                image_id[2],
                image_base[2],
                ret[0]
            ) == (
                job.ids[0],
                output,
                if job.wide { 0x2d8 } else { 0x293 },
                job.bases[1],
                job.ids[2],
                job.bases[2],
                0
            ),
        "wrong APL inputs on line {}",
        a.at
    );
    let prior = previous.unwrap_or(0);
    apl_addresses(s, job, side, prior, image_base.at, ret.at)?;
    let addr = job.bases[0] + 1920 * side;
    require!(
        [dw, dh, target, me, copy, reference, mbl, shift, sw, sh, fw, fh]
            .iter()
            .all(|p| p[SP] == sp - 0x1c0 && p[4] == side)
            && [dw, dh].iter().all(|p| p[3] == bank && p[1] == side)
            && [target, me, copy, reference, mbl, shift]
                .iter()
                .all(|p| p[3] == bank + 0x400 && p[1] == side)
            && (
                dw[0],
                dh[0],
                target[0],
                me[0],
                copy[0],
                reference[0],
                mbl[0],
                shift[0]
            ) == (
                n,
                h,
                0xff000000 | output << 16,
                addr,
                addr - 128 * side,
                if prior == 0 { 0 } else { prior + 1792 * side },
                job.bases[2] + 1920 * side,
                64 << side
            ),
        "wrong APL register stores on line {}",
        target.at
    );
    require!(
        (sw[2], sh[2], fw[2], fh[2])
            == (bank + 0x2000, bank + 0x2000, bank + 0x3000, bank + 0x3000)
            && (sw[0], sh[0], fw[0], fh[0]) == (1920, small, 1920, h)
            && (dims[0], dims[2], dims[3]) == (0, w, small),
        "wrong APL size banks or returned dimensions on line {}",
        dims.at
    );
    Ok(())
}

pub(super) fn check(hits: &[Hit], rec: &Recording, wide: bool) -> Result<Value> {
    let calls = movie::calls(hits, wide)?;
    let per_job = if wide { 2 } else { 1 };
    let starts: Vec<_> = hits
        .iter()
        .enumerate()
        .filter(|(_, h)| h.id == "share" && h[LR] == if wide { 0x63918dd7 } else { 0x6391513f })
        .map(|(i, _)| i)
        .collect();
    let ends: Vec<_> = hits
        .iter()
        .enumerate()
        .filter(|(_, h)| h.id == if wide { "end4" } else { "endHd" })
        .map(|(i, _)| i)
        .collect();
    require!(
        starts.len() >= 2 && starts.len() == ends.len() && calls.len() == per_job * starts.len(),
        "incomplete DMM to APL jobs"
    );
    let mut keys = BTreeSet::new();
    let mut me = BTreeSet::new();
    let mut mbl = BTreeSet::new();
    let mut links = BTreeSet::new();
    let mut widths = BTreeSet::new();
    let mut zero_multiplier_jobs = vec![];
    let mut rc_fields = BTreeSet::new();
    let mut previous = None;
    let mut example = None;
    let mut operands = vec![];
    for (i, (&start, &end)) in starts.iter().zip(&ends).enumerate() {
        let group = &calls[i * per_job..(i + 1) * per_job];
        require!(
            start < group[0].0
                && group[per_job - 1].1 < end
                && (i == 0 || start > ends[i - 1])
                && hits[start].at > rec.before_first,
            "wrong stripe group on line {}",
            hits[start].at
        );
        let s = &hits[start..=end];
        let rcs: Vec<_> = s
            .iter()
            .enumerate()
            .filter(|(_, h)| h.id == "rc")
            .map(|(j, _)| j)
            .collect();
        require!(rcs.len() == per_job, "RC count on line {}", s[0].at);
        let job = owners(&s[..rcs[0]], wide)?;
        require!(
            keys.insert(job.key) && hits[end][SP] == job.sp && hits[end][4] == job.param,
            "repeated key or wrong end on line {}",
            hits[end].at
        );
        let mut job_widths = None;
        let mut zero_lines = vec![];
        for (u, &pos) in rcs.iter().enumerate() {
            let stripe = &s[pos..rcs.get(u + 1).copied().unwrap_or(s.len())];
            let side = u as u32;
            let rc = rc_operands(stripe, &job, side)?;
            let (src, dst) = spica(stripe, &job, side)?;
            require!(
                job_widths.is_none_or(|first| first == rc.widths),
                "RC source changed between sides at {}",
                stripe[0].at
            );
            job_widths = Some(rc.widths);
            match rc.widths {
                RcWidths::Nonzero(mul, div) => {
                    widths.insert((mul, div));
                }
                RcWidths::ZeroMultiplier(_) => zero_lines.push(one(stripe, "rcHandoff")?.at),
            }
            rc_fields.insert(rc.fields);
            require!(
                one(stripe, "movie")?.at == hits[group[u].0].at
                    && hits[group[u].1].at < one(stripe, "apl")?.at,
                "wrong APL continuation near line {}",
                stripe[0].at
            );
            apl(stripe, &job, side, dst, previous)?;
            links.insert((side, src, dst, rc.height));
            if i == 0 {
                let sizes: Vec<_> = stripe
                    .iter()
                    .filter(|h| matches!(h.id.as_str(), "sizeW" | "sizeH"))
                    .map(|h| h[0])
                    .collect();
                operands.push(json!({
                    "rc_x_width":[one(stripe,"rcOutX")?[1], one(stripe,"rcOutW")?[0]],
                    "movie_line":hits[group[u].0].at, "links":[src,dst],
                    "apl_id":one(stripe,"lookup")?[6], "x_shift":one(stripe,"shift")?[0],
                    "target":one(stripe,"target")?[0], "me":one(stripe,"me")?[0],
                    "copy":one(stripe,"copy")?[0], "mbl":one(stripe,"mbl")?[0],
                    "sizes":sizes
                }));
            }
        }
        if let Some(RcWidths::ZeroMultiplier(div)) = job_widths {
            zero_multiplier_jobs.push(json!({"key":job.key, "param":job.param,
                "operands":[0,div], "handoff_lines":zero_lines}));
        }
        if wide {
            let pub_record = one(s, "publish")?;
            require!(
                (
                    pub_record[0],
                    pub_record[1],
                    pub_record[2],
                    pub_record[3],
                    pub_record[4],
                    pub_record[SP]
                ) == (
                    job.sp + 0x68,
                    job.param + 0x10c,
                    3840,
                    540,
                    job.param,
                    job.sp
                ) && pub_record.at > one(&s[rcs[1]..], "returned")?.at,
                "wrong second descriptor on line {}",
                pub_record.at
            );
        }
        previous = Some(job.bases[0]);
        me.insert(job.bases[0]);
        mbl.insert(job.bases[2]);
        if i == 0 {
            example = Some(
                json!({"lines":[hits[start].at,hits[end].at],"param":job.param,
                                "key":job.key,"owners":job.ids,"bases":job.bases}),
            );
        }
    }
    require!(!widths.is_empty(), "no job with a nonzero RC multiplier");
    Ok(
        json!({"jobs":keys.len(),"calls":calls.len(),"me_bases":me,"mbl_bases":mbl,
              "side_input_output_rc_height":links,"rc_widths_cdc_14a":widths,"rc_36_3e_42":rc_fields,
              "zero_multiplier_jobs":zero_multiplier_jobs,
              "first_job":example,"first_stripes":operands}),
    )
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::hit;

    #[test]
    fn plausible_widths_require_the_direct_rc_path() {
        let param = 0x64100000;
        let mut hand = hit(
            1,
            "rcHandoff",
            &[(7, param + 0x14a), (8, 6000), (9, 1996), (11, 2)],
        );
        assert_eq!(
            rc_widths(&hand, param).unwrap(),
            RcWidths::Nonzero(6000, 1996)
        );
        hand.regs[11] = 0;
        assert!(rc_widths(&hand, param).is_err());
        hand.regs[11] = 2;
        hand.regs[9] = 1000;
        assert!(rc_widths(&hand, param).is_err());
    }

    #[test]
    fn zero_multiplier_needs_an_intact_handoff_and_is_not_a_positive_width() {
        let p = 0x64100000;
        let mut hand = hit(1, "rcHandoff", &[(7, p + 0x14a), (9, 3912), (11, 2)]);
        assert!(rc_widths(&hand, p).is_err());
        hand.regs[2] = 0x6434bd9c;
        hand.regs[6] = 0x6434bd9c;
        hand.regs[LR] = 0x638fca7f;
        assert_eq!(rc_widths(&hand, p).unwrap(), RcWidths::ZeroMultiplier(3912));
        hand.regs[9] = 0;
        assert!(rc_widths(&hand, p).is_err());
        hand.regs[9] = 3912;
        hand.regs[11] = 0;
        assert!(rc_widths(&hand, p).is_err());
    }

    #[test]
    fn type_three_requires_link_control_and_the_same_stack() {
        let base = 0xf3911280;
        let mut events = [
            hit(1, "dest", &[(0, 0x38), (1, 0x500c), (SP, 0x5000)]),
            hit(
                2,
                "length",
                &[(1, 0x500c), (2, 0x82c800), (5, base), (SP, 0x4fd0)],
            ),
            hit(3, "write", &[(2, 0xff000000), (5, base), (SP, 0x4fd0)]),
            hit(4, "control", &[(2, 0x60802), (5, base), (SP, 0x4fd0)]),
            hit(5, "destret", &[(SP, 0x5000)]),
        ];
        let check = |s: &[Hit]| channel(s, 1, true, 6, 0x82c800);
        check(&events).unwrap();
        for (i, reg) in [(0, 0), (1, 1), (1, 2), (2, 2), (3, 2), (3, SP), (4, 0)] {
            events[i].regs[reg] ^= 1;
            assert!(check(&events).is_err());
            events[i].regs[reg] ^= 1;
        }
        assert!(channel(&events, 1, true, 5, 0x82c800).is_err());
        assert!(channel(&events, 0, true, 6, 0x82c800).is_err());
        assert!(check(&events[..4]).is_err());
    }

    #[test]
    fn dmm_key_unit_and_record_must_agree() {
        let p = 0x64100000;
        let sp = 0x60200000;
        let mut events = vec![];
        for (i, (off, unit, lr)) in [
            (0x10c, 0x293, 0x6391513f),
            (0x94, 0x20221c, 0x639151db),
            (0x1c, 0x295, 0x6391585f),
        ]
        .into_iter()
        .enumerate()
        {
            let at = i * 3 + 1;
            events.push(hit(
                at,
                "share",
                &[
                    (0, p + off),
                    (1, unit),
                    (2, 0x600),
                    (3, 1),
                    (4, p),
                    (9, 5),
                    (SP, sp),
                    (LR, lr),
                ],
            ));
            events.push(hit(
                at + 1,
                "owner",
                &[
                    (1, 1),
                    (3, i as u32 + 10),
                    (4, p + off),
                    (5, unit),
                    (SP, sp - 0x88),
                ],
            ));
            events.push(hit(
                at + 2,
                "address",
                &[
                    (0, 1),
                    (1, 1),
                    (3, p + off),
                    (4, p + off),
                    (5, 0x20000000 + off),
                    (SP, sp - 0x88),
                ],
            ));
        }
        events.push(hit(10, "mainHd", &[(4, p), (SP, sp)]));
        let job = owners(&events, false).unwrap();
        assert_eq!(job.ids, [10, 11, 12]);
        assert_eq!(job.bases[2], 0x2000001c);
        for (i, reg) in [(1, 4), (3, 2), (5, 3), (6, 1), (7, SP), (9, 0)] {
            events[i].regs[reg] ^= 0x100;
            assert!(owners(&events, false).is_err());
            events[i].regs[reg] ^= 0x100;
        }
        assert!(owners(&events, true).is_err());
    }
    #[test]
    fn right_apl_keeps_current_previous_and_full_size_separate() {
        let p = 0x64100000;
        let sp = 0x60200000;
        let bank = 0xf3950000;
        let handle = 0x80000001;
        let job = Job {
            param: p,
            sp,
            key: 0x200,
            wide: true,
            ids: [11, 12, 13],
            bases: [0x21000000, 0x22000000, 0x23000000],
        };
        let mut events = vec![];
        let mut push = |name, regs: &[(usize, u32)]| events.push(hit(events.len() + 1, name, regs));
        push(
            "apl",
            &[
                (0, p),
                (1, handle),
                (2, PRIMARY),
                (3, sp + 0x170),
                (SP, sp),
                (LR, 0x63919515),
            ],
        );
        push("lookup", &[(1, 1), (2, 1), (3, 3840), (6, 19), (7, 3)]);
        for (name, r2, r3) in [
            ("aplId", 11, 0),
            ("aplLink", 0, 6),
            ("dmmOut", 0x2d8, 0x22000000),
            ("imageId", 13, 0),
            ("imageBase", 0x23000000, 0),
        ] {
            push(
                name,
                &[(2, r2), (3, r3), (4, p), (6, handle), (SP, sp - 0x198)],
            );
        }
        for (name, r0, r1, r2, r3, lr) in [
            ("half", 19, 1, 4, 0, 0x63754637),
            ("rightMe", 1920, 0, 0, 0x21000000, 0),
            ("refSub", 0, 0, 0x20000780, 0, 0),
            ("half", 19, 1, 4, 0, 0x63754877),
            ("rightMbl", 1920, 0, 0, 0x23000000, 0),
            ("copySub", 0, 0, 0x21000780, 0, 0),
        ] {
            push(
                name,
                &[
                    (0, r0),
                    (1, r1),
                    (2, r2),
                    (3, r3),
                    (4, 1),
                    (5, sp - 0x74),
                    (SP, sp - 0x340),
                    (LR, lr),
                ],
            );
        }
        push("aplRet", &[(4, p), (6, handle), (SP, sp - 0x198)]);
        for (name, word, page) in [
            ("descW", 1984, 0),
            ("descH", 2160, 0),
            ("target", 0xff060000, 0x400),
            ("me", 0x21000780, 0x400),
            ("copy", 0x21000700, 0x400),
            ("ref", 0x20000700, 0x400),
            ("mbl", 0x23000780, 0x400),
            ("shift", 128, 0x400),
        ] {
            push(
                name,
                &[
                    (0, word),
                    (1, 1),
                    (3, bank + page),
                    (4, 1),
                    (SP, sp - 0x1c0),
                ],
            );
        }
        for (page, h) in [(0x2000, 540), (0x3000, 2160)] {
            for (name, word) in [("sizeW", 1920), ("sizeH", h)] {
                push(
                    name,
                    &[(0, word), (2, bank + page), (4, 1), (SP, sp - 0x1c0)],
                );
            }
        }
        push(
            "returned",
            &[(2, 3840), (3, 540), (4, p), (6, handle), (SP, sp - 0x198)],
        );
        let check = |s: &[Hit]| apl(s, &job, 1, 6, Some(0x20000000));
        check(&events).unwrap();
        for (id, reg) in [
            ("lookup", 6),
            ("imageBase", 2),
            ("rightMbl", 3),
            ("refSub", 2),
            ("me", 0),
            ("copy", 0),
            ("ref", 0),
            ("shift", 0),
            ("sizeW", 2),
            ("sizeH", 0),
            ("returned", 3),
        ] {
            let i = events.iter().position(|p| p.id == id).unwrap();
            events[i].regs[reg] ^= 0x80;
            assert!(check(&events).is_err(), "{id}");
            events[i].regs[reg] ^= 0x80;
        }
        assert!(apl(&events, &job, 1, 6, None).is_err());
    }
}
