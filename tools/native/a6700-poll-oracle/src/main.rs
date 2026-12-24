//! a6700-poll-oracle: explains a hardware wait from a recorded window_trace loop.
//!
//! Usage:
//!   a6700-poll-oracle explain RUN_DIR [--pc STALL_PC] [--json OUT]
//!
//! RUN_DIR is a window_trace output directory (insn.bin, insn64.bin and/or insnm.bin, mmio.bin,
//! irq.bin, meta.json). The loop is the repeating PC sequence at the end of the merged trace; the
//! report gives its exits, the condition on each exit, the values that leave it and the context.
//! The output is an analysis aid: a labelled candidate condition, not hardware evidence.

mod a32;
mod a64;
mod cycle;
mod explain;
mod ir;
mod report;
mod slice;
mod solve;
mod t32;
mod trace;

#[cfg(test)]
mod fixtures;
#[cfg(test)]
mod fixture_tests;

use std::env;
use std::path::Path;
use std::process::ExitCode;

const USAGE: &str = "usage: a6700-poll-oracle explain RUN_DIR [--pc STALL_PC] [--json OUT]";

fn parse_addr(s: &str) -> Result<u64, String> {
    let t = s.trim();
    let v = match t.strip_prefix("0x").or_else(|| t.strip_prefix("0X")) {
        Some(h) => u64::from_str_radix(h, 16),
        None => t.parse(),
    };
    v.map_err(|_| format!("not an address: {s}"))
}

struct Args {
    run: String,
    stall: Option<u64>,
    json: Option<String>,
}

fn parse(args: &[String]) -> Result<Args, String> {
    if args.first().map(String::as_str) != Some("explain") {
        return Err(USAGE.to_string());
    }
    let mut run = None;
    let mut stall = None;
    let mut json = None;
    let mut it = args[1..].iter();
    while let Some(a) = it.next() {
        match a.as_str() {
            "--pc" => stall = Some(parse_addr(it.next().ok_or(USAGE)?)?),
            "--json" => json = Some(it.next().ok_or(USAGE)?.clone()),
            "-h" | "--help" => return Err(USAGE.to_string()),
            s if s.starts_with("--") => return Err(format!("unknown option {s}\n{USAGE}")),
            s if run.is_none() => run = Some(s.to_string()),
            _ => return Err(USAGE.to_string()),
        }
    }
    Ok(Args { run: run.ok_or(USAGE)?, stall, json })
}

fn run(args: &[String]) -> Result<String, String> {
    let a = parse(args)?;
    let t = trace::Trace::load(Path::new(&a.run))?;
    let e = explain::explain(&t, a.stall)?;
    if let Some(out) = &a.json {
        std::fs::write(out, report::json(&a.run, &e)).map_err(|err| format!("{out}: {err}"))?;
    }
    Ok(report::text(&a.run, &e))
}

fn main() -> ExitCode {
    let args: Vec<String> = env::args().skip(1).collect();
    match run(&args) {
        Ok(text) => {
            print!("{text}");
            ExitCode::SUCCESS
        }
        Err(e) => {
            eprintln!("a6700-poll-oracle: {e}");
            ExitCode::FAILURE
        }
    }
}
