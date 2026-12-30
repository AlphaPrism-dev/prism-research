//! Match the conditional update to the original parameter and its frame copy.
use super::*;

const FRAME_INPUT: u32 = 0x6435416c;

fn access(ram: &[Access], pc: u32, va: u32, write: bool) -> Result<&Access> {
    let mut it = ram.iter().filter(|a| a.pc == pc && a.va == va);
    let a = it
        .next()
        .ok_or_else(|| format!("no access at {pc:#x} to {va:#x}"))?;
    require!(
        it.next().is_none()
            && a.write == write
            && a.va == a.pa + 0x60000000
            && a.size == 4
            && a.repeat == 1
            && a.value <= u32::MAX as u64,
        "ambiguous update at {}",
        a.at
    );
    Ok(a)
}

pub(super) fn check(trace: &Trace, recording: &Recording) -> Result<Value> {
    let hits = &trace.hits;
    let mut accepted = 0;
    let mut decisions = BTreeMap::new();
    let mut addresses = BTreeSet::new();
    let mut samples = BTreeMap::new();
    let mut updates = BTreeMap::new();
    // The memory observer flushes separately by reported CPU label.
    // Count the producer stores independently of the worker's reads.
    let mut producer = [BTreeMap::new(), BTreeMap::new()];
    for a in trace
        .ram
        .iter()
        .filter(|x| x.at > recording.before_first && x.at <= recording.before_last)
    {
        let i = match (a.pc, a.va) {
            (0x639350c4, 0x64354280) => 0,
            (0x639350c0, 0x64354284) => 1,
            _ => continue,
        };
        require!(
            a.write && a.va == a.pa + 0x60000000 && a.size == 4 && a.value <= u32::MAX as u64,
            "different frame input write at {}",
            a.at
        );
        *producer[i].entry(a.value).or_insert(0_u64) += a.repeat;
    }
    require!(
        !producer[0].is_empty() && producer[1].contains_key(&16),
        "no observed frame-input producer"
    );
    for (i, h) in hits.iter().enumerate().filter(|(_, x)| {
        x.id == "fill" && x.at > recording.before_first && x.at <= recording.before_last
    }) {
        let p = h[0];
        let sp = h[SP].checked_sub(0x330).ok_or("short frame")?;
        let n = hits[i..]
            .iter()
            .position(|v| v.id == "leave" && v[4] == p && v[SP] == sp)
            .ok_or_else(|| format!("missing return for update on line {}", h.at))?;
        let s = &hits[i..=i + n];
        // Different workers may call the same helper with the same p.
        // Require the caller's stack and the BL continuation as well.
        let site = |id: &str, stack: u32| -> Result<&Hit> {
            let mut matching = s
                .iter()
                .filter(|v| v.id == id && v[4] == p && v[SP] == stack);
            let hit = matching
                .next()
                .ok_or_else(|| format!("missing {id} near {}", h.at))?;
            require!(matching.next().is_none(), "ambiguous {id} near {}", h.at);
            Ok(hit)
        };
        let frame = sp.checked_sub(8).ok_or("short helper stack")?;
        let gate = site("accept", sp)?;
        let cached = site("cached", frame)?;
        require!(
            (h[1], h[3], h[LR]) == (p, 0x63904bf9, 0x63d3c267)
                && cached[LR] == 0x63904c11
                && cached.at < gate.at
                && gate[0] <= 1,
            "unmatched parameter gate at {}",
            gate.at
        );
        let reason = if cached[3] != 0 {
            require!(gate[0] == 0, "set byte did not skip update");
            "set".to_owned()
        } else {
            let mask = site("mask", frame)?;
            let result = site("check", frame)?;
            require!(
                cached.at < mask.at
                    && mask.at < result.at
                    && result.at < gate.at
                    && mask[LR] == 0x63904c11
                    && result[0] == gate[0],
                "mask result changed"
            );
            format!("{:#x}", (mask[1] as u64) << 32 | mask[0] as u64)
        };
        *decisions
            .entry(format!("{reason}/{}", gate[0]))
            .or_insert(0_u32) += 1;
        if gate[0] == 0 {
            continue;
        }
        let base = site("base", sp)?;
        let a = site("getN", sp)?;
        let b = site("getD", sp)?;
        require!(
            gate.at < base.at
                && base.at < a.at
                && a.at < b.at
                && [base, a, b]
                    .iter()
                    .all(|v| v[5] == FRAME_INPUT && v[6] == PRIMARY),
            "different input pointer at {}",
            a.at
        );
        let lo = trace.ram.partition_point(|v| v.at < a.at);
        let hi = trace.ram.partition_point(|v| v.at < s[n].at);
        let mem = &trace.ram[lo..hi];
        let input_n = access(mem, 0x63904e3e, FRAME_INPUT + 0x114, false)?;
        let input_d = access(mem, 0x63904e56, FRAME_INPUT + 0x118, false)?;
        let num = access(mem, 0x63904e52, p + 0xd04, true)?;
        let den = access(mem, 0x63904e62, p + 0xd08, true)?;
        let mirror_n = access(mem, 0x639051c6, SUB + 0x694, true)?;
        let mirror_d = access(mem, 0x639051d2, SUB + 0x698, true)?;
        require!(
            (num.value, den.value) == (mirror_n.value, mirror_d.value)
                && (num.value, den.value) == (input_n.value, input_d.value)
                && b[3] as u64 == num.value,
            "different frame ratio near {}",
            h.at
        );
        addresses.insert(format!("{:#x}", base[5]));
        updates.insert([num.at, den.at], p);
        samples
            .entry(format!("{}/{}", num.value, den.value))
            .or_insert([
                h.at,
                gate.at,
                base.at,
                input_n.at,
                num.at,
                input_d.at,
                den.at,
                mirror_n.at,
                mirror_d.at,
                s[n].at,
            ]);
        accepted += 1;
    }
    require!(accepted > 0, "no measured parameter updates");
    // The full scheduler check has already classified the jobs. Join
    // their real loads, including copied slots, to these exact writes.
    let mut used = BTreeMap::new();
    let mut original = Vec::new();
    let mut admissions = 0;
    for (i, h) in hits.iter().enumerate().filter(|(_, h)| {
        h.id == "job" && h.at > recording.before_first && h.at <= recording.before_last
    }) {
        let end = hits[i..]
            .iter()
            .position(|v| v.id == "done")
            .ok_or("missing dispatch return")?
            + i;
        if hits[end][0] != 0 {
            continue;
        }
        let row = one(&hits[i..end], "stage")?;
        let src = origin::source(&trace.ram, h, row)?;
        match src.pcs {
            [0x63904e52, 0x63904e62] => {
                require!(
                    updates.get(&src.stores) == Some(&src.param),
                    "missing update of source parameter at {}",
                    row.at
                );
                *used.entry(src.stores).or_insert(0_u32) += 1;
            }
            [0x638f859a, 0x638f859e] if row[0] == 65535 && row[1] == 65535 => {
                original.push((h[9], src.stores, src.copies));
            }
            _ => return Err(format!("different original writer near {}", row.at)),
        }
        admissions += 1;
    }
    require!(
        !used.is_empty(),
        "no update could be followed to an admitted task"
    );
    let mut uses = BTreeMap::new();
    for &count in used.values() {
        *uses.entry(count).or_insert(0_u32) += 1;
    }
    Ok(
        json!({"updates":accepted,"mask_and_result":decisions,"input_bases":addresses,
             "producer_word_counts":producer,
            "admissions_between_presses":admissions,"distinct_updates_used":used.len(),
            "admissions_per_used_update":uses,
            "initializer_at_admission":original,
             "first_update_lines":samples}),
    )
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn both_copies_of_the_updated_ratio_must_agree() {
        let p = 0x643401e8;
        let sp = 0x60001000;
        let frame = &[(4, p), (5, FRAME_INPUT), (6, PRIMARY), (SP, sp), (3, 32)];
        let word = |at, pc, va, value, write| Access {
            at,
            pc,
            va,
            pa: va - 0x60000000,
            write,
            size: 4,
            value,
            repeat: 1,
        };
        let r = Recording {
            handles: vec![3],
            before_first: 1,
            before_last: 30,
        };
        let mut t = Trace {
            hits: vec![
                hit(
                    2,
                    "fill",
                    &[
                        (0, p),
                        (1, p),
                        (3, 0x63904bf9),
                        (LR, 0x63d3c267),
                        (SP, sp + 0x330),
                    ],
                ),
                hit(3, "cached", &[(4, p), (SP, sp - 8), (LR, 0x63904c11)]),
                hit(4, "mask", &[(4, p), (0, 4), (SP, sp - 8), (LR, 0x63904c11)]),
                hit(5, "check", &[(4, p), (0, 1), (SP, sp - 8)]),
                hit(6, "accept", &[(0, 1), (4, p), (SP, sp)]),
                hit(7, "base", frame),
                hit(8, "getN", frame),
                hit(11, "getD", frame),
                hit(14, "cached", &[(4, p), (SP, sp + 0x800), (LR, 0x63903a09)]),
                hit(17, "leave", frame),
                hit(18, "job", &[(4, p), (6, 0x6431d7dc)]),
                hit(21, "stage", &[(0, 32), (1, 16)]),
                hit(22, "done", &[]),
            ],
            ram: vec![
                word(2, 0x639350c0, FRAME_INPUT + 0x118, 16, true),
                word(3, 0x639350c4, FRAME_INPUT + 0x114, 32, true),
                word(9, 0x63904e3e, FRAME_INPUT + 0x114, 32, false),
                word(10, 0x63904e52, p + 0xd04, 32, true),
                word(12, 0x63904e56, FRAME_INPUT + 0x118, 16, false),
                word(13, 0x63904e62, p + 0xd08, 16, true),
                word(15, 0x639051c6, SUB + 0x694, 32, true),
                word(16, 0x639051d2, SUB + 0x698, 16, true),
                word(19, 0x63d3df76, p + 0xd04, 32, false),
                word(20, 0x63d3df7c, p + 0xd08, 16, false),
            ],
        };
        let report = check(&t, &r).unwrap();
        assert_eq!(report["updates"], 1);
        assert_eq!(report["admissions_per_used_update"]["1"], 1);
        t.ram[8].value = 16;
        assert!(check(&t, &r).is_err());
        t.ram[8].value = 32;
        t.ram[5].value = 65535;
        assert!(check(&t, &r).is_err());
        t.ram[5].value = 16;
        t.hits[1].regs[3] = 1;
        assert!(check(&t, &r).is_err());
    }
}
