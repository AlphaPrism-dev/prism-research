// Constructed events only. No firmware, saved RAM or plugin output.
use super::*;

fn e(id: &'static str, regs: &[(usize, u32)], reads: &[&[u32]]) -> Event {
    let mut r = [0; 17];
    for &(k, v) in regs {
        r[k] = v;
    }
    let ram = reads
        .iter()
        .map(|b| b.iter().flat_map(|x| x.to_le_bytes()).collect())
        .collect();
    Event { id, cpu: 0, r, ram }
}

fn index(f: &[Event], name: &str) -> usize {
    f.iter().position(|v| v.id == name).unwrap()
}

fn words_at(v: &[u32], offsets: &[usize]) -> Vec<u32> {
    let mut dest = vec![0; 9];
    for (x, i) in v.iter().zip(offsets) {
        dest[*i / 4] = *x;
    }
    dest
}

fn levels() -> [u32; 63] {
    std::array::from_fn(|i| {
        if i < 4 {
            [5608, 5352, 5200, 5096][i]
        } else {
            5000 - i as u32
        }
    })
}

// A first word of four and a new floor of two. This includes both writers,
// a hold, a submit return interleaved with the job, and an arm site on
// another CPU after the MAIN consumer has started.
fn interval() -> Vec<Event> {
    let before = words_at(&[4, 0, 4, 4, 0, 2], &WORDS);
    let after = words_at(&[4, 0, 2, 4, 0, 2], &WORDS);
    let a = [0, 5096, 0, 5096];
    let b = [0, 5352, 0, 5352];
    let cb = [0x63d26cb5, 0, 0x63d3cecd, 0, 0];
    let mut f = vec![
        e("arm", &[(0, 100)], &[]),
        e("countIn", &[(3, F), (2, 1)], &[&[1], &[4], &[1], &[0]]),
        e("reload", &[(3, F), (1, 1)], &[&[1]]),
        e("loaded", &[(3, F), (2, 1)], &[&[1]]),
        e("main", &[], &[]),
        e("vdpre", &[(0, 10), (3, 0x63927135)], &[]),
        e("start", &[], &[]),
        e("countdown", &[(6, F)], &[&[0], &[1]]),
        e("gate", &[(6, F), (2, 1)], &[&[0]]),
        e("putA", &[(6, F), (0, 4)], &[]),
        e("putB", &[(8, F), (0, 4)], &[]),
        e("useCur", &[], &[]),
        e("previous", &[(3, F), (0, 4)], &[&[1], &[1]]),
        e("floorA", &[], &[]),
        e("beforeFloor", &[(0, 2), (3, 4)], &[]),
        e("parity", &[(0, 4)], &[]),
        e("putC", &[(3, F), (0, 4)], &[]),
        e(
            "shutter",
            &[(3, F)],
            &[
                &[4, 0, 0, 4],
                &[4],
                &[10, 0, 100, 0],
                &before,
                &[1],
                &[1],
                &[0],
            ],
        ),
        e("shadow", &[], &[]),
        e("shared", &[(0, 0x62e70600)], &[&[0]]),
    ];
    let k = index(&f, "vdpre");
    f[k].cpu = 2;
    f.push(e(
        "adcWords",
        &[(3, 0x6441506c)],
        &[&[1023, 0x03ff03ff, 1023]],
    ));
    f.extend([
        e("ecvd", &[], &[]),
        e("issue", &[(0, 0x6434cc3c), (2, 4)], &[&[0], &cb]),
        e(
            "submit",
            &[(0, 0x643e89d8)],
            &[&[0x63cd60bb, 0, 0x63b8c7e5]],
        ),
        e("job", &[(3, 0x63b8c7e5)], &[]),
        e("submitted", &[(0, 1)], &[]),
        e("wrapper", &[(0, STAGE), (1, 0x643e72d8)], &[]),
        e("work", &[(0, STAGE), (1, 0x643e72d8)], &[]),
        e("inputTag", &[(4, 0x6449d481)], &[&[3]]),
        e("tag", &[(7, 0x643f0f38), (2, 3), (3, 3)], &[&[0], &[3]]),
        e("hold", &[], &[]),
        e("dispatch", &[(3, S)], &[&a, &a]),
        e("first", &[(14, S + 0x200), (1, 5096), (3, 5096)], &[]),
        e("doneA", &[(4, S)], &[&a]),
        e("second", &[(7, S + 0x280), (1, 5352), (3, 5352)], &[]),
        e("doneB", &[(4, S)], &[&b]),
        e("toggle", &[], &[]),
        e("release", &[(0, STAGE + 0xbc), (1, 4)], &[&cb]),
        e("callback", &[(0, 4), (3, 0x63d3cecd)], &[]),
        e("main", &[(0, 1)], &[]),
        e("post", &[(0, 12100), (3, 0x6392542d)], &[]),
        e("down", &[(0, 10), (3, 0x63921ad5)], &[]),
    ]);
    for (i, (code, lr, count)) in [
        (5096, 0x63db8d1f, 4),
        (5352, 0x63db8dc9, 2),
        (5352, 0x63db8dc9, 2),
        (5096, 0x63b9f347, 4),
    ]
    .into_iter()
    .enumerate()
    {
        if i == 3 {
            f.push(e("auxActive", &[(5, AUX), (11, 4)], &[]));
            f.push(e("auxFloor", &[(5, AUX), (3, 2)], &[]));
        }
        f.push(e("lookup", &[(0, code), (14, lr), (3, 0x64050000)], &[]));
        f.push(e("n", &[(0, count), (5, 0x64050000)], &[]));
        f.push(e("flag", &[], &[]));
    }
    f.push(e("pending", &[(1, 4), (5, AUX)], &[]));
    f.push(e("converted", &[(5, AUX)], &[&after]));
    f.push(e("main", &[(0, 2)], &[]));
    f.push(e("main", &[(0, 3)], &[]));
    f
}

#[test]
fn separated_publication_and_concurrent_completion() {
    let mut totals = Totals::default();
    let frame = analyze(&interval(), &mut totals, &levels(), None).unwrap();
    assert_eq!(frame.displayed, [4, 4, 4]);
    assert_eq!(frame.consumed, [4, 0, 4, 4, 0, 2]);
    assert_eq!(frame.produced, [4, 0, 2, 4, 0, 2]);
    assert_eq!(frame.exit.old, 1);
    assert_eq!(
        (totals.timer_setup_after_vd_pre, totals.concurrent_starts),
        (1, 1)
    );
}

#[test]
fn missing_required_sites_are_not_a_complete_frame() {
    for k in [
        "gate",
        "start",
        "vdpre",
        "submitted",
        "toggle",
        "first",
        "doneB",
        "callback",
        "converted",
    ] {
        let mut f = interval();
        f.remove(index(&f, k));
        assert!(
            analyze(&f, &mut Totals::default(), &levels(), None).is_err(),
            "{k}"
        );
    }
}

#[test]
fn rejects_an_inconsistent_event_even_with_matching_final_counts() {
    for (id, reg) in [
        ("countIn", 2),
        ("loaded", 2),
        ("submitted", 0),
        ("tag", 2),
        ("first", 1),
        ("putA", 0),
        ("parity", 2),
        ("post", 0),
        ("down", 0),
        ("n", 0),
        ("flag", 3),
        ("pending", 1),
    ] {
        let mut f = interval();
        let k = index(&f, id);
        f[k].r[reg] ^= 1;
        assert!(
            analyze(&f, &mut Totals::default(), &levels(), None).is_err(),
            "{id}"
        );
    }
}

#[test]
fn comparison_aligns_next_frame_and_resists_an_off_by_one() {
    let mut totals = Totals::default();
    let a = analyze(&interval(), &mut totals, &levels(), None).unwrap();
    let mut b = analyze(&interval(), &mut totals, &levels(), None).unwrap();
    b.entry = a.exit;
    b.slot = 1;
    b.number = 11;
    b.before = a.inputs;
    assert!(totals.adjacent(&a, &b).is_err());
    b.consumed = a.produced;
    totals.adjacent(&a, &b).unwrap();
    assert_eq!(totals.pairs, 1);
    b.number += 1;
    assert!(totals.adjacent(&a, &b).is_err());
    b.number -= 1;
    b.before[1] += 1;
    assert!(totals.adjacent(&a, &b).is_err());
    b.before = a.inputs;
    b.entry.old ^= 1;
    assert!(totals.adjacent(&a, &b).is_err());
}

#[test]
fn common_triples_distinguish_zero_one_and_two_interval_lags() {
    let mut totals = Totals::default();
    let a = analyze(&interval(), &mut totals, &levels(), None).unwrap();
    let mut b = analyze(&interval(), &mut totals, &levels(), None).unwrap();
    let c = analyze(&interval(), &mut totals, &levels(), None).unwrap();
    b.consumed = a.produced;
    totals.compare_lags(&a, &b, &c);
    assert_eq!(totals.lag_comparisons, 1);
    assert_eq!(totals.lag_mismatches, [1, 0, 1]);
}

#[test]
fn four_interval_reload_keeps_history_even_when_active_changes() {
    let mut s = State {
        armed: 1,
        remaining: 0,
        old: 1,
        active: 4,
    };
    for (armed, left) in [(0, 3), (0, 2), (0, 1), (1, 0)] {
        s = s.advance();
        assert_eq!((s.armed, s.remaining, s.old), (armed, left, 4));
        s.active = 2;
    }
    assert_eq!(
        s.advance(),
        State {
            armed: 0,
            remaining: 1,
            old: 2,
            active: 2
        }
    );
}

#[test]
fn secondary_branch_and_saturation_do_not_share_counts() {
    let special = [
        e("lookup", &[(0, 0x19e8), (14, 7)], &[]),
        e("flag", &[(3, 4)], &[]),
    ];
    assert_eq!(
        lookup(
            &mut Cursor(&[&special[0], &special[1]]),
            &levels(),
            0x19e8,
            7
        )
        .unwrap(),
        (0, 4)
    );
    let low = [
        e("lookup", &[(14, 8)], &[]),
        e("n", &[(0, 64)], &[]),
        e("flag", &[], &[]),
    ];
    assert_eq!(
        lookup(&mut Cursor(&[&low[0], &low[1], &low[2]]), &levels(), 0, 8).unwrap(),
        (64, 0)
    );
}

#[test]
fn mode_changes_have_a_second_writer_before_the_selector() {
    for (number, site, old, target) in [(117, 0xaba, 3, 1), (130, 0xac1, 2, 0)] {
        let call = e("mode", &[(0, target), (2, site), (14, 0x63928999)], &[]);
        let write = e("modeB", &[(3, F), (4, target)], &[&[old]]);
        let mut state = State {
            armed: 0,
            old: 4,
            active: 4,
            remaining: old,
        };
        let mut total = Totals::default();
        state
            .update_mode(&mut Cursor(&[&call, &write]), number, &mut total)
            .unwrap();
        assert_eq!(total.adjustments, [[number, site, old, target]]);
        assert_eq!(state.armed, u32::from(target == 0));
        assert_eq!(state.remaining, target);
        // Repeating the event against a different prior state or losing
        // the actual store is a hard mismatch.
        assert!(state
            .update_mode(&mut Cursor(&[&call, &write]), number, &mut total)
            .is_err());
        assert!(state
            .update_mode(&mut Cursor(&[&call]), number, &mut total)
            .is_err());
    }
}

#[test]
fn new_counter_value_alone_cannot_replace_the_writer() {
    let mut f = interval();
    let at = index(&f, "countdown");
    f[at].r[3] = 3;
    f[at].ram[0] = 3u32.to_le_bytes().to_vec();
    assert!(analyze(&f, &mut Totals::default(), &levels(), None).is_err());
}

#[test]
fn legacy_prefix_still_rejects_an_unobserved_multiplier() {
    let mut f = interval();
    let tag = index(&f, "tag");
    f[tag].r[2] = 2;
    f[tag].ram[1][0] = 2;
    f.remove(tag + 1); // The next tag is different.
    let first = index(&f, "first");
    f.insert(first, e("plane", &[(0, 0x7679a390)], &[&[0; 4]]));
    f.insert(
        first + 1,
        e(
            "grid",
            &[(7, 0x643ea174)],
            &[&[0x00050005; 4], &[0x07d107d1; 4]],
        ),
    );
    let mut totals = Totals::default();
    analyze(&f, &mut totals, &levels(), None).unwrap();
    assert_eq!(totals.grid_calls, 1);
    f[first + 1].ram[1] = 0x07de07deu32.to_le_bytes().repeat(4);
    let error = analyze(&f, &mut totals, &levels(), None).err().unwrap();
    assert_eq!(error.to_string(), "grid prefix");
}
