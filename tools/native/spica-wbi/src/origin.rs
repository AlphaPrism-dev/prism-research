//! Follow the actual stage-2 operands back through copies to their initial assignment.
use super::*;

#[derive(Default)]
pub(super) struct Inputs {
    counts: BTreeMap<String, [usize; 3]>,
    bases: BTreeSet<String>,
    indices: BTreeSet<u32>,
    examples: BTreeMap<String, Value>,
}

fn task_for(param: u32) -> Result<u32> {
    let offset = param
        .checked_sub(0x643401e8)
        .ok_or("invalid parameter pointer")?;
    require!(
        offset % 0xea8 == 0 && offset / 0xea8 < 6,
        "unexpected parameter {param:#x}"
    );
    Ok(0x6431d7dc + 0x40 * (offset / 0xea8))
}

fn valid(a: &Access) -> bool {
    a.pa + 0x60000000 == a.va && a.repeat == 1 && a.size == 4 && a.value <= u32::MAX as u64
}

pub(super) struct Source {
    pub(super) param: u32,
    before: usize,
    pub(super) copies: Vec<usize>,
    pub(super) stores: [usize; 2],
    pub(super) pcs: [u32; 2],
}

// A later store to the old slot must not be attributed to an earlier
// copy. At every hop move the time boundary back to the CPU source load.
pub(super) fn source(ram: &[Access], stage: &Hit, row: &Hit) -> Result<Source> {
    let mut param = stage[4];
    require!(
        task_for(param)? == stage[6],
        "task and parameter do not match"
    );
    let begin = ram.partition_point(|a| a.at <= stage.at);
    let end = ram.partition_point(|a| a.at < row.at);
    let mut loads = ram[begin..end]
        .iter()
        .filter(|a| matches!(a.pc, 0x63d3df76 | 0x63d3df7c));
    let n = loads.next().ok_or("missing numerator load")?;
    let d = loads.next().ok_or("missing denominator load")?;
    require!(
        loads.next().is_none()
            && valid(n)
            && valid(d)
            && !n.write
            && !d.write
            && (n.pc, d.pc, n.va, d.va, n.value, d.value)
                == (
                    0x63d3df76,
                    0x63d3df7c,
                    param + 0xd04,
                    param + 0xd08,
                    row[0] as u64,
                    row[1] as u64
                ),
        "unexpected stage-2 RAM loads at {}",
        row.at
    );
    let mut before = n.at;
    let mut copies = Vec::new();
    loop {
        let prior = &ram[..ram.partition_point(|x| x.at < before)];
        let i = prior
            .iter()
            .rposition(|x| x.write && x.va == param + 0xd04)
            .ok_or("missing numerator writer")?;
        let j = prior
            .iter()
            .rposition(|x| x.write && x.va == param + 0xd08)
            .ok_or("missing denominator writer")?;
        let (w, z) = (&prior[i], &prior[j]);
        require!(
            i < j && valid(w) && valid(z) && (w.value, z.value) == (n.value, d.value),
            "different last stores for the parameter at {}",
            row.at
        );
        if w.pc != 0x63d3b9fc {
            return Ok(Source {
                param,
                before,
                copies,
                stores: [w.at, z.at],
                pcs: [w.pc, z.pc],
            });
        }
        require!(
            i > 0 && j == i + 2 && z.pc == 0x63d3ba04,
            "incomplete copy at {}",
            w.at
        );
        let (x, y) = (&prior[i - 1], &prior[j - 1]);
        require!(
            valid(x)
                && valid(y)
                && !x.write
                && !y.write
                && (x.pc, y.pc, y.va, x.value, y.value)
                    == (0x63d3b9f8, 0x63d3ba00, x.va + 4, w.value, z.value),
            "wrong source of parameter copy at {}",
            w.at
        );
        copies.push(w.at);
        before = x.at;
        param = x.va.checked_sub(0xd04).ok_or("bad copy source")?;
        task_for(param)?;
    }
}

fn operands(
    ram: &[Access],
    flag: &Hit,
    src: &Source,
    row: &Hit,
    init: [u32; 2],
    indexed: bool,
) -> Result<usize> {
    let va = src.param + 0xd04;
    let first = ram.partition_point(|a| a.at < flag.at);
    let end = ram.partition_point(|a| a.at < src.before);
    let mut stores = Vec::new();
    for a in ram[first..end]
        .iter()
        .filter(|a| a.va == va || a.va == va + 4)
    {
        require!(valid(a), "wrong operand access on line {}", a.at);
        let word = (a.pc, a.va, a.value as u32);
        if a.write {
            stores.push(word);
        }
    }
    let (a, b) = if indexed {
        (0x638f852a, 0x638f8538)
    } else {
        (0x638f859a, 0x638f859e)
    };
    require!(
        stores.starts_with(&[(a, va, init[0]), (b, va + 4, init[1])]),
        "initial stores missing near line {}",
        row.at
    );
    let (updates, tail) = stores[2..].as_chunks::<2>();
    require!(
        tail.is_empty()
            && updates
                .iter()
                .all(|[n, d]| (n.0, n.1, d.0, d.1) == (0x63904e52, va, 0x63904e62, va + 4)),
        "different intervening writer near {}",
        row.at
    );
    let last = &stores[stores.len() - 2..];
    require!(
        (last[0].2, last[1].2) == (row[0], row[1]),
        "last write does not match staging at {}",
        row.at
    );
    Ok(updates.len())
}

impl Inputs {
    pub(super) fn report(&self) -> Value {
        json!({"stores_by_field_and_return":self.counts,"row_bases":self.bases,
               "indices":self.indices,"first_admitted_lines":self.examples})
    }

    // Resolve the most recent fill and task assignment for the dispatched
    // parameter. Reuse of the same slot must not join different lifetimes.
    pub(super) fn record(
        &mut self,
        pre: &[Hit],
        stage: &Hit,
        row: &Hit,
        done: &Hit,
        ram: &[Access],
    ) -> Result<()> {
        let src = source(ram, stage, row)?;
        let param = src.param;
        let task = task_for(param)?;
        let pre = &pre[..pre.partition_point(|h| h.at < src.before)];
        let slot = pre
            .iter()
            .rfind(|h| h.id == "taskParam" && h[0] == task)
            .ok_or("no assignment of the dispatched task")?;
        let start = pre
            .iter()
            .rposition(|h| h.id == "inputByte" && h[4] == param)
            .ok_or("no parameter fill")?;
        let window = &pre[start..];
        let flag = &window[0];
        let end = window.partition_point(|h| h.at < slot.at);
        let setup = &window[..end];
        let select = one(setup, "inputField")?;
        let field = (flag[3] >> 2) & 31;
        require!(
            slot[5] == param
                && slot[4] == task
                && flag[5] == PRIMARY
                && flag[3] <= 255
                && select[3] == field
                && select[4] == param
                && select[SP] == flag[SP],
            "wrong parameter or source field at {}",
            flag.at
        );
        let indexed = field <= 15 && (1 << field) & 0xc400 != 0;
        let (n, d, kind) = if indexed {
            let index = one(setup, "rowIndex")?;
            let a = one(setup, "rowN")?;
            let n = one(setup, "fromN")?;
            let b = one(setup, "rowD")?;
            let d = one(setup, "fromD")?;
            let off = index[7].checked_mul(44).ok_or("row offset overflow")?;
            let base = a[3].checked_sub(off).ok_or("bad indexed address")?;
            require!(
                [select, index, a, n, b, d]
                    .windows(2)
                    .all(|p| p[0].at < p[1].at)
                    && [index, a, b]
                        .iter()
                        .all(|h| h[0] == 0x6434ba0c && h[4] == param)
                    && a[7] == off
                    && b[7] == off
                    && a[3] == b[3],
                "different indexed row for task on line {}",
                stage.at
            );
            self.bases.insert(format!("{base:#x}"));
            self.indices.insert(index[7]);
            (n, d, "indexed")
        } else {
            let n = one(setup, "defaultN")?;
            let d = one(setup, "defaultD")?;
            require!(
                n[3] == 0xffff && d[3] == 0xffff,
                "unexpected immediate pair"
            );
            (n, d, "literal")
        };
        require!(
            select.at < n.at
                && n.at < d.at
                && d.at < slot.at
                && slot.at < stage.at
                && n[4] == param
                && d[4] == param
                && n[SP] == flag[SP]
                && d[SP] == flag[SP],
            "wrong parameter setup at {}",
            row.at
        );
        let updates = operands(ram, flag, &src, row, [n[3], d[3]], indexed)?;
        let outcome = match done[0] {
            0 => 0,
            1 => 1,
            5 => 2,
            _ => return Err("unexpected task result".into()),
        };
        let key = format!(
            "{:#04x}/{field}/{kind}/{updates}/{}/{}:{}",
            flag[3],
            src.copies.len(),
            row[0],
            row[1]
        );
        self.counts.entry(key).or_default()[outcome] += 1;
        if outcome == 0 {
            self.examples
                .entry(format!("{kind}/{updates}/{}", src.copies.len()))
                .or_insert_with(|| {
                    json!({"setup":[flag.at,n.at,d.at,slot.at],
                    "copies_backwards":src.copies,"staged":row.at})
                });
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn a_late_write_to_the_original_parameter_does_not_change_the_copy() {
        let p = 0x643401e8;
        let q = p + 0xea8;
        let make = |at, pc, va, write, value| Access {
            at,
            pc,
            va,
            pa: va - 0x60000000,
            write,
            size: 4,
            value,
            repeat: 1,
        };
        let mut ram = vec![
            make(1, 0x638f859a, p + 0xd04, true, 65535),
            make(2, 0x638f859e, p + 0xd08, true, 65535),
            make(3, 0x63d3b9f8, p + 0xd04, false, 65535),
            make(4, 0x63d3b9fc, q + 0xd04, true, 65535),
            make(5, 0x63d3ba00, p + 0xd08, false, 65535),
            make(6, 0x63d3ba04, q + 0xd08, true, 65535),
            make(7, 0x63904e52, p + 0xd04, true, 32),
            make(8, 0x63904e62, p + 0xd08, true, 16),
            make(10, 0x63d3df76, q + 0xd04, false, 65535),
            make(11, 0x63d3df7c, q + 0xd08, false, 65535),
        ];
        let stage = hit(9, "stage4", &[(4, q), (6, 0x6431d81c)]);
        let row = hit(12, "stage", &[(0, 65535), (1, 65535)]);
        let src = source(&ram, &stage, &row).unwrap();
        assert_eq!((src.param, src.before), (p, 3));
        assert_eq!(src.copies, [4]);
        let flag = hit(0, "inputByte", &[]);
        assert_eq!(
            operands(&ram, &flag, &src, &row, [65535, 65535], false).unwrap(),
            0
        );
        ram[4].va += 4;
        ram[4].pa += 4;
        assert!(source(&ram, &stage, &row).is_err());
    }

    #[test]
    fn identical_operands_need_the_actual_parameter_writer() {
        let p = 0x643401e8;
        let t = 0x6431d7dc;
        let stage = hit(12, "stage4", &[(4, p), (6, t)]);
        let row = hit(20, "stage", &[(0, 65535), (1, 65535)]);
        let done = hit(21, "done", &[]);
        let access = |at, pc, off, write| Access {
            at,
            pc,
            va: p + off,
            pa: p + off - 0x60000000,
            write,
            size: 4,
            value: 65535,
            repeat: 1,
        };
        let mut ram = vec![
            access(6, 0x638f859a, 0xd04, true),
            access(8, 0x638f859e, 0xd08, true),
            access(13, 0x63d3df76, 0xd04, false),
            access(14, 0x63d3df7c, 0xd08, false),
        ];
        let mut src = Inputs::default();
        let slot = || hit(10, "taskParam", &[(0, t), (4, t), (5, p)]);
        let fallback = vec![
            hit(1, "inputByte", &[(4, p), (5, PRIMARY)]),
            hit(2, "inputField", &[(4, p)]),
            hit(3, "defaultN", &[(3, 65535), (4, p)]),
            hit(4, "defaultD", &[(3, 65535), (4, p)]),
            slot(),
        ];
        src.record(&fallback, &stage, &row, &done, &ram).unwrap();
        let mut indexed = vec![
            hit(1, "inputByte", &[(3, 14 << 2), (4, p), (5, PRIMARY)]),
            hit(2, "inputField", &[(3, 14), (4, p)]),
            hit(3, "rowIndex", &[(0, 0x6434ba0c), (4, p), (7, 2)]),
            hit(4, "rowN", &[(0, 0x6434ba0c), (3, 0x30058), (4, p), (7, 88)]),
            hit(5, "fromN", &[(3, 65535), (4, p)]),
            hit(6, "rowD", &[(0, 0x6434ba0c), (3, 0x30058), (4, p), (7, 88)]),
            hit(7, "fromD", &[(3, 65535), (4, p)]),
            slot(),
        ];
        assert!(src.record(&indexed, &stage, &row, &done, &ram).is_err());
        ram[0].pc = 0x638f852a;
        ram[1].pc = 0x638f8538;
        src.record(&indexed, &stage, &row, &done, &ram).unwrap();
        assert_eq!(src.counts.len(), 2);
        assert!(src.bases.contains("0x30000"));
        indexed[5].regs[3] += 44;
        assert!(src.record(&indexed, &stage, &row, &done, &ram).is_err());
        indexed[5].regs[3] -= 44;
        indexed.push(hit(11, "taskParam", &[(0, t), (4, t), (5, p + 4)]));
        assert!(src.record(&indexed, &stage, &row, &done, &ram).is_err());
    }
}
