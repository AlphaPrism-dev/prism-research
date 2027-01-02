//! Human-readable report and JSON of `explain`. Both carry the same fields.

use crate::explain::{Exit, Explained, Write};

pub const LIMITS: &str = "Values are what the firmware accepts under this loop, not what the hardware does. \
A condition over several device or RAM reads is a multi-symbol condition and is not collapsed. \
Only the decoder subset is modelled; an unsupported op in the slice makes the condition partial. \
Writes and IRQ attribution come from this window only.";

fn hex(v: u64) -> String {
    format!("{v:#x}")
}

fn write_line(w: &Write) -> String {
    format!("pc {}: store {} -> {} ({} bytes, icount {})", hex(w.pc), hex(w.value), hex(w.addr), w.size, w.ic)
}

pub fn text(run: &str, e: &Explained) -> String {
    let mut o = String::new();
    o.push_str(&format!("a6700-poll-oracle explain: {run}\n"));
    o.push_str(&format!(
        "records: insn.bin {} (A32/T32), insn64.bin {} (A64), insnm.bin {} (M-profile)\n",
        e.counts[0], e.counts[1], e.counts[2]
    ));
    o.push_str(&format!(
        "loop: {} instructions repeat {} times at the end of the trace\n",
        e.period, e.iters
    ));
    let pcs: Vec<String> = e.pcs.iter().zip(&e.isas).map(|(p, i)| format!("{} ({i})", hex(*p))).collect();
    o.push_str(&format!("  pcs: {}\n", pcs.join(", ")));
    if e.exits.is_empty() {
        o.push_str("exits: none (no conditional branch leaves the cycle)\n");
    }
    for (n, x) in e.exits.iter().enumerate() {
        exit_text(&mut o, n + 1, x);
    }
    if !e.wait.is_empty() {
        o.push_str("wait (irq.bin, only what was recorded):\n");
        for l in &e.wait {
            o.push_str(&format!("  {l}\n"));
        }
    }
    o.push_str(&format!("limits: {LIMITS}\n"));
    o
}

fn exit_text(o: &mut String, n: usize, x: &Exit) {
    o.push_str(&format!(
        "exit {n}: pc {}, isa {}, kind {}, confidence {}\n",
        hex(x.pc),
        x.isa,
        x.kind,
        x.confidence
    ));
    o.push_str(&format!("  leaves the loop when the branch is {}; instructions in the backward slice: {}\n", x.exit_when, x.slice_len));
    if !x.addresses.is_empty() {
        let a: Vec<String> = x.addresses.iter().map(|a| hex(*a)).collect();
        let dev = x.device.as_deref().map(|d| format!(", device {d}")).unwrap_or_default();
        o.push_str(&format!("  addresses: {}{dev}\n", a.join(", ")));
    }
    o.push_str(&format!("  expression: {}\n", x.expression));
    o.push_str(&format!("  sources: {}\n", x.sources.join("; ")));
    for s in &x.satisfying {
        o.push_str(&format!("  {s}\n"));
    }
    if !x.observed.is_empty() {
        let v: Vec<String> = x.observed.iter().map(|a| hex(*a)).collect();
        o.push_str(&format!("  observed (previous, last iteration): {}\n", v.join(", ")));
    }
    if !x.writes.is_empty() {
        o.push_str("  preceding device writes (before the loop):\n");
        for w in &x.writes {
            o.push_str(&format!("    {}\n", write_line(w)));
        }
    }
    if let Some(b) = &x.bound {
        o.push_str(&format!("  timeout bound: {b}\n"));
    }
    for r in &x.ram_writers {
        o.push_str(&format!("  RAM writer: {r}\n"));
    }
    for n in &x.notes {
        o.push_str(&format!("  note: {n}\n"));
    }
    if x.multi_symbol {
        o.push_str("  multi-symbol: yes\n");
    }
}

/// JSON string literal.
fn js(s: &str) -> String {
    let mut o = String::from("\"");
    for c in s.chars() {
        match c {
            '"' => o.push_str("\\\""),
            '\\' => o.push_str("\\\\"),
            '\n' => o.push_str("\\n"),
            c if (c as u32) < 0x20 => o.push_str(&format!("\\u{:04x}", c as u32)),
            c => o.push(c),
        }
    }
    o.push('"');
    o
}

fn jopt(s: Option<&str>) -> String {
    s.map_or("null".to_string(), js)
}

fn jarr<T>(items: &[T], f: impl Fn(&T) -> String) -> String {
    format!("[{}]", items.iter().map(f).collect::<Vec<_>>().join(","))
}

fn exit_json(x: &Exit) -> String {
    let writes = jarr(&x.writes, |w| {
        format!(
            "{{\"pc\":{},\"ic\":{},\"addr\":{},\"value\":{},\"size\":{}}}",
            js(&hex(w.pc)),
            w.ic,
            js(&hex(w.addr)),
            js(&hex(w.value)),
            w.size
        )
    });
    format!(
        "{{\"pc\":{},\"isa\":{},\"kind\":{},\"confidence\":{},\"exit_when\":{},\"addresses\":{},\"device\":{},\"expression\":{},\"sources\":{},\"satisfying\":{},\"mask\":{},\"value\":{},\"observed\":{},\"preceding_device_writes\":{},\"bound\":{},\"ram_writers\":{},\"multi_symbol\":{},\"slice_len\":{},\"derived_by\":\"poll-oracle\",\"notes\":{}}}",
        js(&hex(x.pc)),
        js(x.isa),
        js(x.kind),
        js(x.confidence),
        js(x.exit_when),
        jarr(&x.addresses, |a| js(&hex(*a))),
        jopt(x.device.as_deref()),
        js(&x.expression),
        jarr(&x.sources, |s| js(s)),
        jarr(&x.satisfying, |s| js(s)),
        x.mask.map_or("null".to_string(), |m| js(&hex(m))),
        x.value.map_or("null".to_string(), |m| js(&hex(m))),
        jarr(&x.observed, |a| js(&hex(*a))),
        writes,
        jopt(x.bound.as_deref()),
        jarr(&x.ram_writers, |s| js(s)),
        x.multi_symbol,
        x.slice_len,
        jarr(&x.notes, |s| js(s)),
    )
}

pub fn json(run: &str, e: &Explained) -> String {
    let pcs = jarr(&e.pcs, |p| js(&hex(*p)));
    let isas = jarr(&e.isas, |i| js(i));
    format!(
        "{{\"run\":{},\"records\":{{\"insn\":{},\"insn64\":{},\"insnm\":{}}},\"loop\":{{\"period\":{},\"iterations\":{},\"pcs\":{pcs},\"isas\":{isas}}},\"wait\":{},\"exits\":{},\"limits\":{}}}\n",
        js(run),
        e.counts[0],
        e.counts[1],
        e.counts[2],
        e.period,
        e.iters,
        jarr(&e.wait, |s| js(s)),
        jarr(&e.exits, exit_json),
        js(LIMITS),
    )
}
