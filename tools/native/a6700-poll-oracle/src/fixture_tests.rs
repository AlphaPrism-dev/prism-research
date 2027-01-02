//! Fixture tests (PO.3): synthetic traces built from hand-written generic encodings. Each fixture
//! must yield the condition it describes. The MMIO addresses are the only real-looking values.

use crate::a32;
use crate::a64;
use crate::cycle::detect;
use crate::explain::{explain, Exit, Explained};
use crate::fixtures::{step, trace, Step};
use crate::ir::*;
use crate::solve::{solve, Solution};
use crate::t32;

const GPIO: u64 = 0xF105_B400;
const TIMER: u64 = 0xF104_200C;

fn ex(e: &Explained, pc: u64) -> &Exit {
    e.exits.iter().find(|x| x.pc == pc).unwrap_or_else(|| panic!("no exit at {pc:#x}: {:?}", e.exits.iter().map(|x| x.pc).collect::<Vec<_>>()))
}

fn explain_ok(t: &crate::trace::Trace) -> Explained {
    explain(t, None).expect("loop found")
}

// ---- A64 -------------------------------------------------------------------------------------

/// Bit-field compare poll after a start-bit write (A64).
/// Store `str w1, [x2, #0x10]` before the loop; loop: `ldr w3, [x2, #0x44]`,
/// `ubfx w4, w3, #26, #1`, `subs wzr, w4, #1`, `b.ne loop`. Stuck: bit 26 stays clear.
#[test]
fn a64_bit_field_compare_poll_with_preceding_start_bit_write() {
    let mut steps = vec![step(1, 0x0FF0, 0xB900_1041, 4, &[(1, 1), (2, GPIO)], 0)];
    for k in 0..3u64 {
        let ic = 2 + 4 * k;
        steps.push(step(ic, 0x1000, 0xB940_4443, 4, &[(2, GPIO), (3, 0)], 0)); // ldr w3, [x2, #0x44]
        steps.push(step(ic + 1, 0x1004, 0x531A_6864, 4, &[(3, 0)], 0)); // ubfx w4, w3, #26, #1
        steps.push(step(ic + 2, 0x1008, 0x7100_049F, 4, &[(4, 0)], 0)); // subs wzr, w4, #1
        steps.push(step(ic + 3, 0x100C, 0x54FF_FFA1, 4, &[(4, 0)], 0x8000_0000)); // b.ne 0x1000
    }
    let t = trace(Some(&steps), None, None, &[(0xF105_B444, 0)], &[]);
    let e = explain_ok(&t);
    assert_eq!(e.period, 4);
    assert_eq!(e.iters, 3);
    assert_eq!(e.exits.len(), 1);
    let x = ex(&e, 0x100C);
    assert_eq!(x.kind, "mmio-poll");
    assert_eq!(x.confidence, "exact");
    assert_eq!(x.exit_when, "not taken");
    assert_eq!(x.addresses, vec![0xF105_B444]);
    assert_eq!(x.device.as_deref(), Some("gpio"));
    assert!(x.satisfying.contains(&"bit 26 of mmio[0xf105b444] == 1".to_string()), "{:?}", x.satisfying);
    assert_eq!(x.mask, Some(1 << 26));
    assert_eq!(x.value, Some(1 << 26));
    assert_eq!(x.observed, vec![0, 0]);
    assert_eq!(x.writes.len(), 1);
    assert_eq!((x.writes[0].pc, x.writes[0].addr, x.writes[0].value), (0x0FF0, 0xF105_B410, 1));
}

/// Bit-test poll with a timer timeout (A64): `ldr w3, [x2]; tbnz w3, #0, exit` (flag exit),
/// `ldr w10, [x6]; subs xzr, x10, x7; b.lo loop` (timer below the deadline 0x2000).
#[test]
fn a64_bit_test_poll_with_timer_timeout() {
    let deadline = 0x2000u64;
    let mut steps = Vec::new();
    for k in 0..3u64 {
        let ic = 1 + 5 * k;
        let timer = 0x1000 + 0x10 * k;
        steps.push(step(ic, 0x1000, 0xB940_0043, 4, &[(2, GPIO), (3, 0)], 0)); // ldr w3, [x2]
        steps.push(step(ic + 1, 0x1004, 0x3700_0083, 4, &[(3, 0)], 0)); // tbnz w3, #0, 0x1014
        steps.push(step(ic + 2, 0x1008, 0xB940_00CA, 4, &[(6, TIMER), (10, 0)], 0)); // ldr w10, [x6]
        steps.push(step(ic + 3, 0x100C, 0xEB07_015F, 4, &[(7, deadline), (10, timer)], 0)); // subs xzr, x10, x7
        steps.push(step(ic + 4, 0x1010, 0x54FF_FF83, 4, &[], 0)); // b.lo 0x1000
    }
    let t = trace(Some(&steps), None, None, &[(GPIO, 0), (TIMER, 1)], &[]);
    let e = explain_ok(&t);
    assert_eq!(e.exits.len(), 2);

    let flag = ex(&e, 0x1004);
    assert_eq!(flag.kind, "mmio-poll");
    assert_eq!(flag.exit_when, "taken");
    assert_eq!(flag.confidence, "exact");
    assert!(flag.satisfying.contains(&"bit 0 of mmio[0xf105b400] != 0".to_string()), "{:?}", flag.satisfying);

    let timeout = ex(&e, 0x1010);
    assert_eq!(timeout.kind, "timeout");
    assert_eq!(timeout.exit_when, "not taken");
    assert_eq!(timeout.confidence, "exact");
    assert_eq!(timeout.device.as_deref(), Some("timer"));
    assert!(timeout.satisfying[0].starts_with("satisfying values of timer"), "{:?}", timeout.satisfying);
    assert!(timeout.satisfying[0].ends_with("0x2000, 0x2001, 0x2002, 0x2003"), "{:?}", timeout.satisfying);
    // Last timer value 0x1020, step 0x10 per iteration, threshold 0x2000: (0x2000 - 0x1020 + 15) / 16 = 254.
    assert_eq!(timeout.bound.as_deref(), Some("timer is 0x1020, +16 per iteration, threshold 0x2000: about 254 more iterations"));
}

/// Two reads decide the exit together: the condition is reported as multi-symbol, not collapsed.
#[test]
fn a64_two_mmio_reads_give_a_multi_symbol_condition() {
    let mut steps = Vec::new();
    for k in 0..2u64 {
        let ic = 1 + 6 * k;
        steps.push(step(ic, 0x1000, 0xB940_0043, 4, &[(2, GPIO), (3, 0)], 0)); // ldr w3, [x2]
        steps.push(step(ic + 1, 0x1004, 0xB940_00A4, 4, &[(5, GPIO + 0x80), (3, 0), (4, 0)], 0)); // ldr w4, [x5]
        steps.push(step(ic + 2, 0x1008, 0x2A04_0066, 4, &[(3, 0), (4, 2), (6, 0)], 0)); // orr w6, w3, w4
        steps.push(step(ic + 3, 0x100C, 0x7200_00DF, 4, &[(6, 2)], 0)); // ands wzr, w6, #1
        steps.push(step(ic + 4, 0x1010, 0x5400_00A1, 4, &[], 0)); // b.ne 0x1024
        steps.push(step(ic + 5, 0x1014, 0x17FF_FFFB, 4, &[], 0)); // b 0x1000
    }
    let t = trace(Some(&steps), None, None, &[(GPIO, 0), (GPIO + 0x80, 0)], &[]);
    let e = explain_ok(&t);
    let x = ex(&e, 0x1010);
    assert!(x.multi_symbol);
    assert_eq!(x.confidence, "partial");
    assert_eq!(x.kind, "mmio-poll");
    assert!(x.satisfying[0].starts_with("multi-symbol condition"), "{:?}", x.satisfying);
    assert_eq!(x.addresses, vec![GPIO, GPIO + 0x80]);
}

/// An unsupported op in the slice gives a partial condition, never a panic.
#[test]
fn unsupported_op_in_the_slice_gives_a_partial_condition() {
    let mut steps = Vec::new();
    for k in 0..2u64 {
        let ic = 1 + 3 * k;
        steps.push(step(ic, 0x1000, 0xF864_6843, 4, &[(2, GPIO), (3, 0), (4, 0)], 0)); // ldr x3, [x2, x4]
        steps.push(step(ic + 1, 0x1004, 0xB400_0063, 4, &[(3, 0)], 0)); // cbz x3, 0x1010
        steps.push(step(ic + 2, 0x1008, 0x17FF_FFFE, 4, &[], 0)); // b 0x1000
    }
    let t = trace(Some(&steps), None, None, &[(GPIO, 0)], &[]);
    let e = explain_ok(&t);
    let x = ex(&e, 0x1004);
    assert_eq!(x.confidence, "partial");
    assert_eq!(x.kind, "unknown");
    assert!(x.notes.iter().any(|n| n.starts_with("unsupported op at 0x1000")), "{:?}", x.notes);
    assert!(x.expression.starts_with("unknown"));
}

/// A counter loop without MMIO: the exit is a timeout; the bound comes from the counter step.
#[test]
fn counter_loop_is_a_timeout_with_a_bound() {
    let mut steps = Vec::new();
    for (k, cnt) in [5u64, 4, 3].into_iter().enumerate() {
        let ic = 1 + 2 * k as u64;
        steps.push(step(ic, 0x1000, 0xF100_0529, 4, &[(9, cnt)], 0)); // subs x9, x9, #1
        steps.push(step(ic + 1, 0x1004, 0x54FF_FFE1, 4, &[(9, cnt - 1)], 0x0000_0000)); // b.ne 0x1000
    }
    let t = trace(Some(&steps), None, None, &[], &[]);
    let e = explain_ok(&t);
    let x = ex(&e, 0x1004);
    assert_eq!(x.kind, "timeout");
    assert_eq!(x.exit_when, "not taken");
    assert_eq!(x.bound.as_deref(), Some("counter r9 is 0x3, step -1 per iteration, exit at 0x1: about 2 more iterations"));
}

// ---- A32 and T32 (insn.bin) -------------------------------------------------------------------

const T32_PSR: u32 = 0x20; // CPSR with the T bit

/// T32 masked-equal poll with an AND/OR transform (DGU-style): ((v & AND) | OR) == expected.
/// `ldr r1, [r0]; ands r1, r2; orr r1, r3; cmp r1, r4; bne loop` (AND 0xF0, OR 0x2, expected 0x12).
#[test]
fn t32_masked_equal_poll_with_and_or_transform() {
    let v = 0x20u64;
    let mut steps = Vec::new();
    for k in 0..3u64 {
        let ic = 1 + 5 * k;
        let regs = |r1: u64| vec![(0usize, GPIO + 0x40), (1, r1), (2, 0xF0), (3, 0x2), (4, 0x12)];
        let mut ld = step(ic, 0x1000, 0x6801, 2, &regs(0), T32_PSR); // ldr r1, [r0]
        ld.mems = vec![(GPIO + 0x40, v, false)];
        steps.push(ld);
        steps.push(step(ic + 1, 0x1002, 0x4011, 2, &regs(v), T32_PSR)); // ands r1, r2
        steps.push(step(ic + 2, 0x1004, 0x4319, 2, &regs(v & 0xF0), T32_PSR)); // orr r1, r3
        steps.push(step(ic + 3, 0x1006, 0x42A1, 2, &regs((v & 0xF0) | 2), T32_PSR)); // cmp r1, r4
        steps.push(step(ic + 4, 0x1008, 0xD1FA, 2, &regs((v & 0xF0) | 2), 0x2000_0020)); // bne 0x1000
    }
    let t = trace(None, Some(&steps), None, &[(GPIO + 0x40, 0)], &[]);
    let e = explain_ok(&t);
    assert_eq!(e.counts, [15, 0, 0]);
    let x = ex(&e, 0x1008);
    assert_eq!(x.isa, "t32");
    assert_eq!(x.kind, "mmio-poll");
    assert_eq!(x.exit_when, "not taken");
    assert_eq!(x.confidence, "exact");
    assert!(x.satisfying.contains(&"bits 7:4 of mmio[0xf105b440] == 0x1".to_string()), "{:?}", x.satisfying);
    assert!(x.satisfying.contains(&"simplest satisfying value: 0x10".to_string()), "{:?}", x.satisfying);
    assert_eq!((x.mask, x.value), (Some(0xF0), Some(0x10)));
    assert_eq!(x.observed, vec![v, v]);
}

/// A32 single-bit poll: `ldr r3, [r2]; tst r3, #1<<26; bne exit; b loop`.
fn a32_bit26_loop(first_ic: u64, addr: u64) -> Vec<Step> {
    let mut steps = Vec::new();
    for k in 0..3u64 {
        let ic = first_ic + 4 * k;
        let mut ld = step(ic, 0x1000, 0xE592_3000, 4, &[(2, addr), (3, 0)], 0x10); // ldr r3, [r2]
        ld.mems = vec![(addr, 0, false)];
        steps.push(ld);
        steps.push(step(ic + 1, 0x1004, 0xE313_0301, 4, &[(3, 0)], 0x10)); // tst r3, #0x04000000
        steps.push(step(ic + 2, 0x1008, 0x1A00_0000, 4, &[], 0x4000_0010)); // bne 0x1010
        steps.push(step(ic + 3, 0x100C, 0xEAFF_FFFB, 4, &[], 0x10)); // b 0x1000
    }
    steps
}

#[test]
fn a32_single_bit_poll() {
    let steps = a32_bit26_loop(1, 0xF105_B500);
    let t = trace(None, Some(&steps), None, &[(0xF105_B500, 0)], &[]);
    let e = explain_ok(&t);
    let x = ex(&e, 0x1008);
    assert_eq!(x.isa, "a32");
    assert_eq!(x.kind, "mmio-poll");
    assert_eq!(x.exit_when, "taken");
    assert_eq!(x.confidence, "exact");
    assert!(x.satisfying.contains(&"bit 26 of mmio[0xf105b500] != 0".to_string()), "{:?}", x.satisfying);
    assert!(x.satisfying.contains(&"simplest satisfying value: 0x4000000".to_string()), "{:?}", x.satisfying);
}

/// Mixed-state CP run: an A64 loader prefix (insn64.bin) then the A32 app loop (insn.bin),
/// merged by icount.
#[test]
fn mixed_state_run_merges_a64_records_and_the_a32_loop() {
    let prefix = vec![
        step(1, 0x0F00, 0xD503_201F, 4, &[], 0),
        step(2, 0x0F04, 0xD503_201F, 4, &[], 0),
    ];
    let steps = a32_bit26_loop(10, 0xF105_B500);
    let t = trace(Some(&prefix), Some(&steps), None, &[(0xF105_B500, 0)], &[]);
    assert_eq!(t.counts, [12, 2, 0]);
    assert_eq!(t.recs[0].isa, Isa::A64);
    assert_eq!(t.recs[2].isa, Isa::A32);
    let e = explain_ok(&t);
    assert_eq!((e.period, e.iters), (4, 3));
    assert_eq!(ex(&e, 0x1008).kind, "mmio-poll");
}

// ---- M-profile ----------------------------------------------------------------------------------

/// M-profile RAM-flag wait: `ldr r3, [r0]; cbnz r3, exit; b loop`. Before the loop, IRQ 21's
/// handler stores 1 to the flag, and the main code stores 0 after the end of interrupt.
#[test]
fn m_profile_ram_flag_wait_with_an_irq_handler_writer() {
    const FLAG: u64 = 0x2000_0100;
    const XPSR_T: u32 = 1 << 24;
    // xPSR exception number 37 = IRQ 21 (IRQ = exception - 16): the handler records carry it.
    const IN_IRQ21: u32 = XPSR_T | 37;
    let r0 = |v: u64| vec![(0usize, FLAG), (2usize, v), (3usize, 0)];
    let steps = vec![
        step(1, 0x1000, 0x6803, 2, &[(0, FLAG), (3, 0)], XPSR_T), // ldr r3, [r0]
        step(1, 0x1002, 0xB92B, 2, &[(3, 0)], XPSR_T),            // cbnz r3, 0x1010
        step(1, 0x1004, 0xE7FC, 2, &[], XPSR_T),                  // b 0x1000
        step(2, 0x2000, 0x2201, 2, &[(2, 0)], IN_IRQ21),          // handler: movs r2, #1
        step(2, 0x2002, 0x6002, 2, &r0(1), IN_IRQ21),             // handler: str r2, [r0]
        step(3, 0x0FF8, 0x6002, 2, &r0(0), XPSR_T),               // thread mode: str r2, [r0]
        step(4, 0x0FF4, 0x2200, 2, &[(2, 1)], XPSR_T),            // main: movs r2, #0
        step(4, 0x0FF6, 0x6002, 2, &r0(0), XPSR_T),              // main: str r2, [r0]
    ];
    let mut steps = steps;
    for k in 0..3u64 {
        let ic = 5 + k;
        steps.push(step(ic, 0x1000, 0x6803, 2, &[(0, FLAG), (3, 0)], XPSR_T));
        steps.push(step(ic, 0x1002, 0xB92B, 2, &[(3, 0)], XPSR_T));
        steps.push(step(ic, 0x1004, 0xE7FC, 2, &[], XPSR_T));
    }
    // The plugin writes the entry only (UINT32_MAX); M-profile writes no GICC_EOIR. Who executes a
    // store is decided by that store's own xPSR, not by a window.
    let irq = [(1u32, u32::MAX, 2u64, 0x2000u64)];
    let t = trace(None, None, Some(&steps), &[], &irq);
    let e = explain_ok(&t);
    let x = ex(&e, 0x1002);
    assert_eq!(x.kind, "ram-flag");
    assert_eq!(x.exit_when, "taken");
    assert_eq!(x.confidence, "exact");
    assert!(x.satisfying.contains(&"bits 31:0 of ram[0x20000100] != 0x0".to_string()), "{:?}", x.satisfying);
    assert!(x.satisfying.contains(&"simplest satisfying value: 0x1".to_string()), "{:?}", x.satisfying);
    assert_eq!(x.ram_writers.len(), 3, "{:?}", x.ram_writers);
    assert!(x.ram_writers[0].contains("inside the IRQ 21 handler (xPSR exception 37)"), "{:?}", x.ram_writers);
    // Thread-mode stores after the handler are not credited to the IRQ.
    for w in &x.ram_writers[1..] {
        assert!(w.contains("in thread mode (xPSR exception number 0)"), "{w}");
        assert!(!w.contains("IRQ"), "{w}");
    }
}

/// An M-profile store whose xPSR names a system exception (HardFault = 3) is named as such and is
/// not credited to an IRQ.
#[test]
fn m_profile_system_exception_store_is_named_and_not_credited_to_an_irq() {
    const FLAG: u64 = 0x2000_0100;
    const XPSR_T: u32 = 1 << 24;
    let steps = vec![
        step(1, 0x1000, 0x6803, 2, &[(0, FLAG), (3, 0)], XPSR_T),
        step(1, 0x1002, 0xB92B, 2, &[(3, 0)], XPSR_T),
        step(1, 0x1004, 0xE7FC, 2, &[], XPSR_T),
        step(2, 0x2000, 0x2201, 2, &[(2, 0)], XPSR_T | 3), // HardFault handler
        step(2, 0x2002, 0x6002, 2, &[(0, FLAG), (2, 1), (3, 0)], XPSR_T | 3),
        step(4, 0x1000, 0x6803, 2, &[(0, FLAG), (3, 0)], XPSR_T),
        step(4, 0x1002, 0xB92B, 2, &[(3, 0)], XPSR_T),
        step(4, 0x1004, 0xE7FC, 2, &[], XPSR_T),
        step(5, 0x1000, 0x6803, 2, &[(0, FLAG), (3, 0)], XPSR_T),
        step(5, 0x1002, 0xB92B, 2, &[(3, 0)], XPSR_T),
        step(5, 0x1004, 0xE7FC, 2, &[], XPSR_T),
    ];
    let irq = [(1u32, u32::MAX, 2u64, 0x2000u64)];
    let t = trace(None, None, Some(&steps), &[], &irq);
    let e = explain_ok(&t);
    let x = ex(&e, 0x1002);
    assert!(x.ram_writers[0].starts_with("store at 0x2002 (icount 2) in system exception 3 (HardFault) (xPSR)"), "{:?}", x.ram_writers);
    assert!(!x.ram_writers[0].contains("IRQ"), "{:?}", x.ram_writers);
}

/// A-profile INTID: the next GIC acknowledge after the entry names the interrupt (here 37).
#[test]
fn a64_handler_intid_comes_from_the_next_gic_acknowledge() {
    const FLAG: u64 = 0x2000_0100;
    let steps = vec![
        step(1, 0x1000, 0xB940_0003, 4, &[(0, FLAG), (3, 0)], 0), // ldr w3, [x0]
        step(1, 0x1004, 0x3500_0063, 4, &[(3, 0)], 0),            // cbnz w3, 0x1010
        step(1, 0x1008, 0x17FF_FFFE, 4, &[], 0),                  // b 0x1000
        step(2, 0x2000, 0x5280_0002, 4, &[(2, 1)], 0),            // handler: mov w2, #0
        step(2, 0x2004, 0xB900_0002, 4, &[(0, FLAG), (2, 0)], 0), // handler: str w2, [x0]
        step(2, 0x2008, 0x17FF_FBFE, 4, &[], 0),                  // handler: b 0x1000
        step(4, 0x1000, 0xB940_0003, 4, &[(0, FLAG), (3, 0)], 0),
        step(4, 0x1004, 0x3500_0063, 4, &[(3, 0)], 0),
        step(4, 0x1008, 0x17FF_FFFE, 4, &[], 0),
        step(5, 0x1000, 0xB940_0003, 4, &[(0, FLAG), (3, 0)], 0),
        step(5, 0x1004, 0x3500_0063, 4, &[(3, 0)], 0),
        step(5, 0x1008, 0x17FF_FFFE, 4, &[], 0),
    ];
    // Entry (intid UINT32_MAX), the GIC acknowledge of INTID 37, then the end of interrupt.
    let irq = [(1u32, u32::MAX, 2u64, 0x2000u64), (2, 37, 2, 0), (3, 37, 3, 0)];
    let t = trace(Some(&steps), None, None, &[], &irq);
    let e = explain_ok(&t);
    let x = ex(&e, 0x1004);
    assert_eq!(x.kind, "ram-flag");
    assert_eq!(x.ram_writers.len(), 1, "{:?}", x.ram_writers);
    assert!(x.ram_writers[0].starts_with("store at 0x2004 (icount 2) inside the IRQ 37 handler (entered at 0x2000"), "{:?}", x.ram_writers);
}

// ---- Errors and the detector -----------------------------------------------------------------

/// The text report names the exit, the condition and the limits line.
#[test]
fn text_report_names_the_condition_and_the_limits() {
    let mut steps = vec![step(1, 0x0FF0, 0xB900_1041, 4, &[(1, 1), (2, GPIO)], 0)];
    for k in 0..2u64 {
        let ic = 2 + 4 * k;
        steps.push(step(ic, 0x1000, 0xB940_4443, 4, &[(2, GPIO), (3, 0)], 0));
        steps.push(step(ic + 1, 0x1004, 0x531A_6864, 4, &[(3, 0)], 0));
        steps.push(step(ic + 2, 0x1008, 0x7100_049F, 4, &[(4, 0)], 0));
        steps.push(step(ic + 3, 0x100C, 0x54FF_FFA1, 4, &[(4, 0)], 0x8000_0000));
    }
    let t = trace(Some(&steps), None, None, &[(0xF105_B444, 0)], &[]);
    let e = explain_ok(&t);
    let text = crate::report::text("run", &e);
    assert!(text.contains("exit 1: pc 0x100c, isa a64, kind mmio-poll, confidence exact"), "{text}");
    assert!(text.contains("bit 26 of mmio[0xf105b444] == 1"), "{text}");
    assert!(text.contains("preceding device writes (before the loop):"), "{text}");
    assert!(text.contains("pc 0xff0: store 0x1 -> 0xf105b410 (4 bytes, icount 1)"), "{text}");
    assert!(text.contains("limits: Values are what the firmware accepts"), "{text}");
    let json = crate::report::json("run", &e);
    assert!(json.contains("\"derived_by\":\"poll-oracle\""), "{json}");
    assert!(json.contains("\"kind\":\"mmio-poll\""), "{json}");
}

#[test]
fn a_trace_without_a_loop_is_an_error_not_a_guess() {
    let steps = vec![
        step(1, 0x1000, 0xD503_201F, 4, &[], 0),
        step(2, 0x1004, 0xD503_201F, 4, &[], 0),
        step(3, 0x1008, 0xD503_201F, 4, &[], 0),
    ];
    let t = trace(Some(&steps), None, None, &[], &[]);
    let err = explain(&t, None).unwrap_err();
    assert!(err.starts_with("no repeating PC cycle at the end of the trace"), "{err}");
    assert!(detect(&t.recs, Some(0x1004)).is_none());
}

#[test]
fn missing_run_input_gives_one_exact_message() {
    // Inside the crate's target/ (workspace volume), never the system temp dir.
    let dir = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("target").join(format!("a6700-poll-oracle-missing-{}", std::process::id()));
    std::fs::create_dir_all(&dir).unwrap();
    std::fs::write(dir.join("meta.json"), crate::fixtures::META).unwrap();
    let err = crate::trace::Trace::load(&dir).unwrap_err();
    let want = format!(
        "missing input: {}/mmio.bin (a window_trace run directory needs it; see README.md, Inputs and setup)",
        dir.display()
    );
    let _ = std::fs::remove_dir_all(&dir);
    assert_eq!(err, want);
}

// ---- Decoders and solver ------------------------------------------------------------------------

#[test]
fn decoders_give_the_expected_ops() {
    // N=1: one 64-bit element with 16 ones; N=0 is a 32-bit element replicated twice.
    assert_eq!(a64::decode_bitmask(1, 0b001111, 0, 64), Some(0xFFFF));
    assert_eq!(a64::decode_bitmask(0, 0b001111, 0, 64), Some(0x0000_FFFF_0000_FFFF));
    assert_eq!(a64::decode_bitmask(0, 0, 0, 32), Some(1));
    assert_eq!(a64::decode(0xD53B_E045, 0).op, Op::Timer { rd: 5, virt: true });
    assert_eq!(a64::decode(0xD503_207F, 0).op, Op::Wait);
    assert!(matches!(a64::decode(0x0000_0000, 0).op, Op::Unsupported(_)));
    // UBFM w, w, #40, #26: immr past the 32-bit width is not decoded (no underflow in the evaluator).
    assert!(matches!(a64::decode(0x5328_0000 | (26 << 10) | (3 << 5) | 4, 0).op, Op::Unsupported(_)));
    let tst = a32::decode(0xE313_0301, 0x1000);
    assert!(matches!(tst.op, Op::Alu { rd: None, op: Alu::And, b: V::K(0x0400_0000), setf: Setf::Yes, .. }), "{tst:?}");
    let cbnz = t32::decode(0xB933, 2, 0x1002);
    assert_eq!(cbnz.op, Op::Cbr { rn: V::R(3), nz: true, target: 0x1012, w: 32 });
    let bne = t32::decode(0xD1FA, 2, 0x1008);
    assert_eq!(bne.op, Op::Br { target: 0x1000, link: false });
    assert_eq!(bne.cond, Some(1));
}

/// Every word of the three decoders is decoded without a panic (unknown words are Unsupported).
#[test]
fn decoders_never_panic_on_arbitrary_words() {
    let mut x: u64 = 0x9E37_79B9_7F4A_7C15;
    for _ in 0..200_000 {
        x = x.wrapping_mul(6364136223846793005).wrapping_add(1442695040888963407);
        let w = (x >> 32) as u32;
        let _ = a64::decode(w, 0x4000);
        let _ = a32::decode(w, 0x4000);
        let _ = t32::decode(w, 2, 0x4000);
        let _ = t32::decode(w, 4, 0x4000);
    }
}

#[test]
fn closed_form_masked_equality_and_infeasible_case() {
    let sym = |k: u64| Pred::new(Rel::Eq, 32, Expr::bin(Bin::Or, Expr::bin(Bin::And, Expr::Sym(0), Expr::K(0xF0)), Expr::K(2)), Expr::K(k));
    match solve(&sym(0x12), 0, 4) {
        Solution::Masked { mask, value, eq, feasible } => assert_eq!((mask, value, eq, feasible), (0xF0, 0x10, true, true)),
        other => panic!("{other:?}"),
    }
    match solve(&sym(0x13), 0, 4) {
        Solution::Masked { feasible, .. } => assert!(!feasible, "the OR bit 1 cannot give 0x13"),
        other => panic!("{other:?}"),
    }
}

#[test]
fn scan_finds_the_first_witnesses_of_a_small_domain() {
    let p = Pred::new(Rel::Ult, 8, Expr::Sym(0), Expr::K(3));
    match solve(&p, 0, 1) {
        Solution::Scan { found, complete, space } => assert_eq!((found, complete, space), (vec![0, 1, 2], true, 256)),
        other => panic!("{other:?}"),
    }
}

/// insn.bin flags: bit 1 = every register read succeeded (window_trace.c). A record with bit 1
/// clear has an unknown state, so the condition that uses it is partial.
#[test]
fn a32_record_with_flags_bit1_clear_makes_the_condition_partial() {
    let mut steps = a32_bit26_loop(1, 0xF105_B500);
    // The last iteration starts at index 8; its tst record (index 9) reads an unknown state.
    steps[9].ok = false;
    let t = trace(None, Some(&steps), None, &[(0xF105_B500, 0)], &[]);
    let e = explain_ok(&t);
    let x = ex(&e, 0x1008);
    assert_eq!(x.confidence, "partial");
    assert!(x.notes.iter().any(|n| n.starts_with("register read failed at 0x1004")), "{:?}", x.notes);
}

/// The load's value is read from its successor's registers, so a successor whose register reads
/// failed (ok clear) leaves the load unobserved: partial, never exact. Same loop as the
/// bit-field fixture; the successor (`ubfx` of the last iteration) is marked as failed.
#[test]
fn load_whose_successor_failed_register_reads_is_unobserved_and_partial() {
    let mut steps = vec![step(1, 0x0FF0, 0xB900_1041, 4, &[(1, 1), (2, GPIO)], 0)];
    for k in 0..3u64 {
        let ic = 2 + 4 * k;
        steps.push(step(ic, 0x1000, 0xB940_4443, 4, &[(2, GPIO), (3, 0)], 0));
        steps.push(step(ic + 1, 0x1004, 0x531A_6864, 4, &[(3, 0)], 0));
        steps.push(step(ic + 2, 0x1008, 0x7100_049F, 4, &[(4, 0)], 0));
        steps.push(step(ic + 3, 0x100C, 0x54FF_FFA1, 4, &[(4, 0)], 0x8000_0000));
    }
    // Last iteration starts at index 9: its load is at index 9, the successor (ubfx) at index 10.
    steps[10].ok = false;
    let t = trace(Some(&steps), None, None, &[(0xF105_B444, 0)], &[]);
    let e = explain_ok(&t);
    let x = ex(&e, 0x100C);
    assert_eq!(x.confidence, "partial");
    assert!(x.notes.iter().any(|n| n.starts_with("load at 0x1000: value not observed")), "{:?}", x.notes);
}

/// A load whose successor is an exception entry (irq.bin) has no observed value: the condition is
/// partial, never exact. Every iteration takes an interrupt between the load and the tbnz.
#[test]
fn a64_load_followed_by_an_exception_entry_is_partial() {
    let mut steps = Vec::new();
    let mut irq = Vec::new();
    for k in 0..3u64 {
        let a = 1 + 2 * k;
        steps.push(step(a, 0x1000, 0xB940_0043, 4, &[(2, GPIO), (3, 0)], 0)); // ldr w3, [x2]
        steps.push(step(a + 1, 0x2000, 0xD503_201F, 4, &[], 0)); // handler: nop (entered by an interrupt)
        steps.push(step(a + 1, 0x2004, 0x17FF_FC00, 4, &[], 0)); // handler: b 0x1004
        steps.push(step(a + 1, 0x1004, 0x3700_0083, 4, &[(3, 0)], 0)); // tbnz w3, #0, 0x1014
        steps.push(step(a + 1, 0x1008, 0x17FF_FFFE, 4, &[], 0)); // b 0x1000
        irq.push((1u32, u32::MAX, a + 1, 0x2000u64));
    }
    let t = trace(Some(&steps), None, None, &[(GPIO, 0)], &irq);
    let e = explain_ok(&t);
    let x = ex(&e, 0x1004);
    assert_eq!(x.kind, "mmio-poll");
    assert_eq!(x.confidence, "partial");
    assert!(x.observed.is_empty(), "{:?}", x.observed);
    assert!(x.notes.iter().any(|n| n.starts_with("load at 0x1000: value not observed")), "{:?}", x.notes);
}

/// `ldrb w0, [x1]; cmp w0, #0x100; b.eq exit`: a byte never equals 0x100, so the exit is
/// infeasible. The solver must report it as never (partial), not as a satisfiable exact value.
#[test]
fn ldrb_compare_above_the_byte_range_is_infeasible_and_partial() {
    let mut steps = Vec::new();
    for k in 0..3u64 {
        let a = 1 + 4 * k;
        steps.push(step(a, 0x1000, 0x3940_0020, 4, &[(1, GPIO), (0, 0)], 0)); // ldrb w0, [x1]
        steps.push(step(a + 1, 0x1004, 0x7104_001F, 4, &[(0, 0)], 0x8000_0000)); // cmp w0, #0x100
        steps.push(step(a + 2, 0x1008, 0x5400_0060, 4, &[], 0x8000_0000)); // b.eq 0x1014
        steps.push(step(a + 3, 0x100C, 0x17FF_FFFD, 4, &[], 0x8000_0000)); // b 0x1000
    }
    let t = trace(Some(&steps), None, None, &[(GPIO, 0)], &[]);
    let e = explain_ok(&t);
    let x = ex(&e, 0x1008);
    assert_eq!(x.exit_when, "taken");
    assert_eq!(x.confidence, "partial");
    assert!(x.satisfying[0].starts_with("never: the equality cannot hold"), "{:?}", x.satisfying);
    assert_eq!((x.mask, x.value), (None, None));
}

/// `--pc`: a stall PC inside the loop selects that loop; a PC that is not in the trace is an error.
#[test]
fn stall_pc_inside_the_loop_selects_it_and_an_absent_pc_is_an_error() {
    let mut steps = Vec::new();
    for k in 0..3u64 {
        let ic = 1 + 4 * k;
        steps.push(step(ic, 0x1000, 0xB940_4443, 4, &[(2, GPIO), (3, 0)], 0));
        steps.push(step(ic + 1, 0x1004, 0x531A_6864, 4, &[(3, 0)], 0));
        steps.push(step(ic + 2, 0x1008, 0x7100_049F, 4, &[(4, 0)], 0));
        steps.push(step(ic + 3, 0x100C, 0x54FF_FFA1, 4, &[(4, 0)], 0x8000_0000));
    }
    let t = trace(Some(&steps), None, None, &[(0xF105_B444, 0)], &[]);
    let e = explain(&t, Some(0x100C)).expect("stall pc in the loop");
    assert_eq!(e.exits.len(), 1);
    assert!(explain(&t, Some(0x9999)).is_err());
}

