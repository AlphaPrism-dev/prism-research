// Constructed RAM, register sets and v7 records. No firmware or private data.
use super::*;

const SOURCES: Sources = Sources {
    bank: 61,
    base: 113,
    alternate: 117,
};
const ALT: Control = Control {
    mode: 0,
    selector: 10,
};
const BASE: Control = Control {
    mode: 0,
    selector: 0,
};

fn table() -> [u8; 256] {
    // Deliberately different from the firmware at the alternate index.
    let mut t = [0; 256];
    t[196] = 209;
    t[212] = 37;
    t
}

fn blank(id: &'static str) -> Event {
    Event {
        id,
        cpu: 1,
        r: [0; 17],
        ram: vec![],
    }
}

fn word(value: u32) -> Vec<u8> {
    value.to_le_bytes().to_vec()
}

fn write(frame: u32, control: Control) -> Write {
    Write {
        frame,
        control,
        gain: SOURCES.choose(control).unwrap(),
    }
}

fn plane() -> Event {
    let mut p = blank("plane");
    p.r[..11].copy_from_slice(&[
        PLANE,
        0,
        26,
        OUTPUT + 0x1680,
        0x643f5054,
        GOT,
        5,
        OUTPUT,
        INPUT,
        OUTPUT,
        1248,
    ]);
    p.r[13] = 0x10000;
    let dims = word(26 << 16 | 48);
    p.ram = vec![
        vec![0; 16],
        [word(0x1679a390), dims.clone(), dims].concat(),
        vec![117],
        vec![0],
        word(0x6441ca68),
        word(0x64425ca8),
        vec![5, 0],
    ];
    p
}

fn start() -> Loop {
    Loop::start(&plane(), 51, write(50, ALT), &table()).unwrap()
}

fn cell(n: u32) -> Event {
    let mut e = blank("cell");
    e.r[..12].copy_from_slice(&[
        234,
        0x25b4,
        if n == 1 { 26 } else { 0x700 },
        117,
        n,
        GOT,
        5,
        OUTPUT,
        INPUT,
        OUTPUT + 2 * n,
        1248,
        PLANE,
    ]);
    e.r[13] = 0x10000;
    e.r[14] = 0x63babe31;
    e
}

fn exit() -> Event {
    let mut e = cell(1248);
    e.id = "grid";
    e.r[0] = 0x725;
    e.r[3] = 0x725;
    e.r[9] += 2;
    e.ram = vec![
        word(0x00050005).repeat(4),
        word(0x07250725).repeat(4),
        word(26 << 16 | 48).repeat(2),
        vec![117],
        vec![0],
    ];
    e
}

#[test]
fn normalization_and_unsigned_table_index() {
    let t = table();
    for x in [0, 1, 128, 226, 234, 468, 0x80000000, u32::MAX] {
        let v = x.max(1);
        let k = v.ilog2();
        let mantissa = (u64::from(v) * 256 / (1u64 << k)) - 256;
        assert_eq!(log_code(&t, x), 256 * k + u32::from(t[mantissa as usize]));
    }
    assert_eq!(start().end(&exit()).unwrap().pair(), 0x07250725);
    for known in [0x07d107d1, 0x07de07de] {
        let mut bad = exit();
        bad.ram[1] = word(known).repeat(4);
        assert!(start().end(&bad).is_err());
    }
}

#[test]
fn grid_needs_previous_writer_floor_geometry_and_absolute_addresses() {
    for w in [write(49, ALT), write(51, ALT), write(50, BASE)] {
        assert!(Loop::start(&plane(), 51, w, &table()).is_err());
    }
    for i in [0, 2, 3, 4, 5, 6, 7, 8, 9, 10] {
        let mut p = plane();
        p.r[i] += 1;
        assert!(Loop::start(&p, 51, write(50, ALT), &table()).is_err());
    }
    for i in 0..7 {
        let mut p = plane();
        p.ram[i][0] ^= 1;
        assert!(Loop::start(&p, 51, write(50, ALT), &table()).is_err());
    }
}

#[test]
fn every_cell_checks_scale_argument_and_cursor_even_when_outputs_agree() {
    let g = start();
    for n in 1..=1248 {
        g.cell(&cell(n), n).unwrap();
    }
    for i in [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 13, 14] {
        let mut e = cell(900);
        e.r[i] ^= 1;
        assert!(g.cell(&e, 900).is_err());
    }
    for i in 0..5 {
        let mut end = exit();
        *end.ram[i].last_mut().unwrap() ^= 1;
        assert!(g.end(&end).is_err());
    }
}

// Build the real wire layout so the writer tests also exercise site, address,
// length and hit-counter checks. Each of these sites appears once.
fn wire(id: &str, regs: &[(usize, u32)], reads: &[(u32, Vec<u8>)]) -> Value {
    let mut r = [0; 17];
    r[4] = INPUT;
    r[5] = STATE;
    r[8] = GOT;
    r[10] = BANK;
    r[13] = 0x10000;
    for &(k, v) in regs {
        r[k] = v;
    }
    let mut registers = json!({});
    for (i, v) in r.iter().enumerate() {
        let key = if i < 13 {
            format!("r{i}")
        } else {
            ["sp", "lr", "pc", "cpsr"][i - 13].into()
        };
        registers[key] = json!(format!("0x{v:08x}"));
    }
    let deref: Vec<_> = reads
        .iter()
        .map(|(a, b)| {
            let hex: String = b.iter().map(|v| format!("{v:02x}")).collect();
            json!({"addr":format!("0x{a:08x}"),"hex":hex})
        })
        .collect();
    let va = PROFILE
        .lines()
        .find(|line| line.split('\t').next() == Some(id))
        .unwrap()
        .split('\t')
        .nth(1)
        .unwrap();
    json!({"id":id,"type":"probe_hit","regs":registers,"va":va,"cpu":3,"hit":1,"deref":deref})
}

fn writer(c: Control) -> Vec<Value> {
    let gain = SOURCES.choose(c).unwrap();
    let mut rows = vec![wire(
        "select",
        &[(2, BANK), (3, 113)],
        &[
            (STATE + 0x2d8, word(c.mode)),
            (STATE + 0xb9c, vec![c.selector]),
            (BANK + 0x32, vec![61, 0, 0, 0, 113]),
            (BANK + 0x156, vec![117]),
            (GOT + 0x370, word(BANK)),
            (INPUT + 0xaf7, vec![113, 113]),
        ],
    )];
    if c.mode == 1 {
        rows.push(wire("bank", &[(2, BANK), (3, 61)], &[]));
    } else {
        rows.push(wire("base", &[(1, u32::MAX), (2, BANK), (3, 113)], &[]));
        rows.push(wire(
            "override",
            &[
                (2, u32::from(c.selector)),
                (3, 117),
                (16, u32::from(c.selector == 10) << 30),
            ],
            &[(INPUT + 0xaf7, vec![113])],
        ));
    }
    rows.push(wire(
        "picked",
        &[],
        &[
            (INPUT + 0xaf7, vec![gain, 113]),
            (0x64425d31, vec![1]),
            (0x6449ab56, vec![0]),
        ],
    ));
    rows.push(wire(
        "publish",
        &[
            (1, u32::from(gain)),
            (2, 0x6416fec8),
            (3, 0x6416e348),
            (14, 0x63bae739),
        ],
        &[(INPUT + 0xaf7, vec![gain, 113])],
    ));
    rows
}

fn run_writer(c: Control, rows: Vec<Value>) -> Result<Write> {
    let data: String = rows.iter().map(|v| format!("{v}\n")).collect();
    let mut g = Observer::new(data.as_bytes(), sha(data.as_bytes()), table())?;
    g.sources = Some(SOURCES);
    g.tag = Some(c);
    g.frame = Some(50);
    g.last = Some(write(49, BASE));
    g.publish()?;
    g.log.finish(&g.digest)?;
    Ok(g.last.unwrap())
}

#[test]
fn a_predicated_probe_does_not_prove_a_store() {
    for c in [
        BASE,
        ALT,
        Control {
            mode: 1,
            selector: 10,
        },
        Control {
            mode: 1,
            selector: 0,
        },
    ] {
        assert_eq!(
            run_writer(c, writer(c)).unwrap().gain,
            SOURCES.choose(c).unwrap()
        );
    }
    for (i, path, value) in [
        (0, "/regs/r5", "0x643f0f3c"),
        (0, "/deref/3/hex", "74"),
        (0, "/deref/5/hex", "0071"),
        (1, "/regs/r3", "0x00000075"),
        (2, "/regs/cpsr", "0x00000000"),
        (2, "/deref/0/hex", "75"),
        (3, "/deref/2/hex", "01"),
        (3, "/deref/0/hex", "7171"),
        (4, "/regs/r1", "0x00000071"),
        (4, "/regs/sp", "0x00010004"),
        (4, "/va", "0x63bae74e"),
    ] {
        let mut rows = writer(ALT);
        *rows[i].pointer_mut(path).unwrap() = json!(value);
        assert!(run_writer(ALT, rows).is_err(), "{i} {path}");
    }
    let mut missing = writer(ALT);
    missing.remove(2);
    assert!(run_writer(ALT, missing).is_err());
    assert!(run_writer(ALT, writer(BASE)).is_err());
}

#[test]
fn observers_must_agree_on_the_same_hit_and_reach_eof() {
    let row = wire("vdpre", &[(0, 51)], &[]);
    let mut main = Decoder::new()
        .unwrap()
        .decode(row.to_string().as_bytes())
        .unwrap();
    let data = format!("{row}\n");
    let stream = || Observer::new(data.as_bytes(), sha(data.as_bytes()), table()).unwrap();
    let mut g = stream();
    g.observe(&main).unwrap();
    g.log.finish(&g.digest).unwrap();
    assert!(stream().log.finish(&sha(data.as_bytes())).is_err());
    main.r[0] += 1;
    assert!(stream().observe(&main).is_err());
    main.r[0] -= 1;
    main.cpu = 2;
    assert!(stream().observe(&main).is_err());
}

fn samples() -> Vec<Sample> {
    crate::ROLES
        .iter()
        .enumerate()
        .map(|(i, role)| {
            let rec = matches!(i, 3 | 4);
            let empty = [0xffffff, 0xaf];
            Sample {
                role: role.to_string(),
                trace_bytes: Some(i * 100),
                grid_bytes: Some(i * 50),
                frame: [1, 10, 20, 30, 40, 60, 70][i],
                field: 0,
                counts: if rec { [2; 3] } else { [4; 3] },
                auxiliary: [0; 6],
                records: if rec {
                    [0x14e8; 4]
                } else {
                    [0x13e8, 0x13e8, 0x13e8, 0x14e8]
                },
                resources: if rec {
                    [empty, [3, 0x17]]
                } else {
                    [[if i < 3 { 2 } else { 4 }, 0x1e], empty]
                },
                plane: [0; 3],
                shared_byte: 0,
                nonzero_grid_bytes: 0,
                sha256: Default::default(),
            }
        })
        .collect()
}

#[test]
fn a_mixed_control_is_admitted_only_between_the_late_cuts() {
    let mut changes = [
        write(1, BASE),
        write(
            22,
            Control {
                mode: 1,
                selector: 0,
            },
        ),
        write(
            24,
            Control {
                mode: 1,
                selector: 10,
            },
        ),
        write(49, ALT),
        write(51, BASE),
    ];
    let g = start();
    let mut qmp = samples();
    phases(&changes, &qmp, &[&g]).unwrap();
    let mut earlier = g;
    earlier.frame -= 1;
    earlier.writer.frame -= 1;
    phases(&changes, &qmp, &[&earlier]).unwrap();
    assert!(phases(&changes, &qmp, &[&g, &g]).is_err());
    assert!(phases(&changes, &qmp, &[]).is_err());
    changes[3].frame = 40;
    assert!(phases(&changes, &qmp, &[&g]).is_err());
    changes[3].frame = 49;
    qmp[6].resources[0][0] = 2;
    assert!(phases(&changes, &qmp, &[&g]).is_err());
    for i in [5, 6] {
        qmp[i].counts = qmp[4].counts;
        qmp[i].records = qmp[4].records;
        qmp[i].resources = qmp[4].resources;
    }
    phases(&changes[..3], &qmp, &[]).unwrap();
    assert!(phases(&changes[..3], &qmp, &[&g]).is_err());
}

#[test]
fn a_pause_can_precede_the_current_write_but_needs_an_exact_cut() {
    let mut g = Observer::new(&[][..], String::new(), table()).unwrap();
    g.frame = Some(10);
    g.last = Some(write(9, BASE));
    g.samples.push(BASE);
    let qmp = samples();
    let sample = &qmp[1];
    g.log.bytes = 49;
    assert!(g.checkpoint(sample).is_err());
    g.log.bytes = 50;
    g.tag = Some(ALT);
    assert!(g.checkpoint(sample).is_err());
    g.tag = Some(BASE);
    g.checkpoint(sample).unwrap();
    assert_eq!(g.cuts[0]["writer_frame"], 9);
}

#[test]
fn no_profile_downgrade_or_partial_supplement() {
    let mut c = Capture {
        schema: MAGIC.into(),
        pins: sha(PINS.as_bytes()),
        plugin: Some("main".into()),
        trace: Some("log".into()),
        grid_plugin: Some("extra".into()),
        grid_trace: Some("other".into()),
        samples: samples(),
        qemu: String::new(),
        executables: Default::default(),
        boot: crate::Boot {
            boot_wall_s: 25,
            nonblack: 2000,
            sequencer: crate::Sequencer {
                obj_pa: 0,
                index_pa: 0,
                table_va: 0,
                count: 43,
                step: 42,
                active: 1,
            },
        },
        repair: crate::Repair {
            poll: 11,
            nonblack: 300000,
        },
    };
    profile(&c, true).unwrap();
    assert!(profile(&c, false).is_err());
    c.samples[6].grid_bytes = None;
    assert!(profile(&c, true).is_err());
    c.samples[6].grid_bytes = Some(300);
    c.grid_trace = None;
    assert!(profile(&c, true).is_err());
    c.grid_trace = Some("other".into());
    c.pins = sha(crate::PINS.as_bytes());
    assert!(profile(&c, true).is_err());
    c.schema = crate::MAGIC.into();
    assert!(profile(&c, false).is_err());
}

#[test]
fn the_join_uses_the_previous_gain_before_the_current_writer_runs() {
    // At frame 51 the tag's selector has cleared. The loop must still use
    // frame 50's value, then the job selects the new base coefficient.
    fn encoded(e: &Event, bases: &[u32]) -> Value {
        let regs: Vec<_> = e.r.iter().copied().enumerate().collect();
        let reads: Vec<_> = bases.iter().copied().zip(e.ram.clone()).collect();
        let mut row = wire(e.id, &regs, &reads);
        row["cpu"] = json!(e.cpu);
        row
    }
    let mut vd = blank("vdpre");
    vd.r[0] = 51;
    let mut tag = blank("tag");
    tag.r[3] = 1;
    tag.r[4] = INPUT;
    tag.r[5] = GOT;
    tag.r[7] = STATE;
    tag.ram = vec![word(0), vec![0], vec![0]];
    let mut p = plane();
    let mut end = exit();
    let mut data = format!(
        "{}\n{}\n{}\n",
        encoded(&vd, &[]),
        encoded(&tag, &[STATE + 0x2d8, STATE + 0x7f8, STATE + 0xb9c]),
        encoded(
            &p,
            &[
                PLANE,
                0x643f5054,
                INPUT + 0xaf7,
                0x6441ca68,
                0x645a4798,
                0x645a676c,
                0x64425cf2
            ]
        )
    );
    for n in 1..=1248 {
        let mut row = encoded(&cell(n), &[]);
        row["hit"] = json!(n);
        data.push_str(&format!("{row}\n"));
    }
    data.push_str(&format!(
        "{}\n",
        encoded(
            &end,
            &[
                OUTPUT,
                OUTPUT + 0xb40,
                OUTPUT + 0x1680,
                INPUT + 0xaf7,
                0x6441ca68
            ]
        )
    ));
    let mut rows = writer(BASE);
    rows[0]["deref"][5]["hex"] = json!("7571");
    for row in rows {
        data.push_str(&format!("{row}\n"));
    }
    tag.ram.truncate(2);
    p.ram.truncate(1);
    end.ram.truncate(2);
    let mut obs = Observer::new(data.as_bytes(), sha(data.as_bytes()), table()).unwrap();
    obs.sources = Some(SOURCES);
    obs.last = Some(write(50, ALT));
    obs.frame = Some(50);
    for e in [&vd, &tag, &p] {
        assert!(obs.observe(e).unwrap().is_none());
    }
    assert_eq!(obs.observe(&end).unwrap().unwrap().pair(), 0x07250725);
    obs.observe(&blank("toggle")).unwrap();
    assert_eq!(obs.last.unwrap().gain, 113);
    assert_eq!(obs.loops[0].writer.frame, 50);
    assert_eq!(obs.linked, 4);
    obs.log.finish(&obs.digest).unwrap();
}
