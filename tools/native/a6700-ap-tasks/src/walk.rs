//! Offset derivation, task/thread/VMA walk and output. See README.md for how each offset is known.
use crate::kmem::{is_linear, KMem, Symbols, TEXT_VA};

const MAX_NODES: usize = 20000;
const INIT_SCAN: usize = 0x1400;
/// sizeof(struct pt_regs), Linux 4.9 arm64 (observed on a rung: pstate 0x60000000 at regs+0x108): regs[31], sp, pc, pstate (0x110), orig_x0, syscallno,
/// orig_addr_limit, unused (0x130), stackframe[2] (0x140). arch/arm64/include/asm/ptrace.h.
const PT_REGS_SIZE: u64 = 0x140;
const PT_SYSCALLNO: u64 = 0x118;
const PT_X8: u64 = 64;

#[derive(Debug, Clone)]
pub struct Offsets {
    // task_struct: located in the snapshot (config-dependent)
    pub state: i64, pub stack: i64, pub tasks: i64, pub pid: i64, pub tgid: i64,
    pub thread_group: i64, pub comm: i64, pub mm: i64, pub cpu_ctx_pc: i64,
    // 4.9 source, checked on walked data
    pub mm_mmap: i64, pub mm_pgd: i64, pub vm_start: i64, pub vm_end: i64, pub vm_next: i64, pub vm_mm: i64,
    pub vm_flags: i64, pub vm_file: i64, pub file_dentry: i64, pub d_parent: i64,
    pub d_name_name: i64, pub d_iname: i64,
    pub how: Vec<(String, String)>,
}
impl Default for Offsets {
    fn default() -> Self {
        Offsets { state: -1, stack: -1, tasks: -1, pid: -1, tgid: -1, thread_group: -1, comm: -1, mm: -1,
            cpu_ctx_pc: -1, mm_mmap: 0, mm_pgd: 64, vm_start: 0, vm_end: 8, vm_next: 16, vm_mm: 64, vm_flags: 80,
            vm_file: 160, file_dentry: 24, d_parent: 24, d_name_name: 40, d_iname: 56, how: vec![] }
    }
}
impl Offsets {
    fn slot(&mut self, name: &str) -> Option<&mut i64> {
        Some(match name {
            "state" => &mut self.state, "stack" => &mut self.stack, "tasks" => &mut self.tasks,
            "pid" => &mut self.pid, "tgid" => &mut self.tgid, "thread_group" => &mut self.thread_group,
            "comm" => &mut self.comm, "mm" => &mut self.mm, "cpu_ctx_pc" => &mut self.cpu_ctx_pc,
            "mm_mmap" => &mut self.mm_mmap, "mm_pgd" => &mut self.mm_pgd, "vm_start" => &mut self.vm_start, "vm_end" => &mut self.vm_end,
            "vm_next" => &mut self.vm_next, "vm_mm" => &mut self.vm_mm, "vm_flags" => &mut self.vm_flags,
            "vm_file" => &mut self.vm_file, "file_dentry" => &mut self.file_dentry, "d_parent" => &mut self.d_parent,
            "d_name_name" => &mut self.d_name_name, "d_iname" => &mut self.d_iname, _ => return None,
        })
    }
    pub fn pairs(&self) -> Vec<(&'static str, i64)> {
        vec![("state", self.state), ("stack", self.stack), ("tasks", self.tasks), ("pid", self.pid),
            ("tgid", self.tgid), ("thread_group", self.thread_group), ("comm", self.comm), ("mm", self.mm),
            ("cpu_ctx_pc", self.cpu_ctx_pc), ("mm_mmap", self.mm_mmap), ("mm_pgd", self.mm_pgd), ("vm_start", self.vm_start),
            ("vm_end", self.vm_end), ("vm_next", self.vm_next), ("vm_mm", self.vm_mm), ("vm_flags", self.vm_flags),
            ("vm_file", self.vm_file), ("file_dentry", self.file_dentry), ("d_parent", self.d_parent),
            ("d_name_name", self.d_name_name), ("d_iname", self.d_iname)]
    }
    fn note(&mut self, k: &str, v: String) { self.how.push((k.to_string(), v)); }
}

/// Override file: lines `name = number`, `#` comments. Last resort when a check fails.
pub fn parse_overrides(t: &str) -> Result<Vec<(String, i64)>, String> {
    let mut v = vec![];
    for l in t.lines().map(|l| l.split('#').next().unwrap().trim()).filter(|l| !l.is_empty()) {
        let (k, n) = l.split_once('=').ok_or(format!("override line {l:?}: expected name = number"))?;
        let n = n.trim();
        let n = if let Some(h) = n.strip_prefix("0x") { i64::from_str_radix(h, 16) } else { n.parse() }
            .map_err(|_| format!("override {k}: bad number {n}"))?;
        v.push((k.trim().to_string(), n));
    }
    Ok(v)
}

type R<T> = Result<T, String>;

fn printable(b: &[u8]) -> bool { !b.is_empty() && b.len() <= 15 && b.iter().all(|c| (0x20..0x7F).contains(c)) }

/// `--lenient N` state: a RAM image captured live is not atomic, so a task list can show a stale
/// back link or a half-written comm. With lenient on, up to `budget` anomalies become `[warn]`
/// lines instead of exit 2; past the budget the run still fails closed. `budget` counts hard
/// anomalies only (broken or unreadable list links); an unprintable comm warns and spends budget
/// when some remains but never fails the run.
pub struct Lenient { pub enabled: bool, pub budget: usize, pub warns: Vec<String> }
impl Lenient {
    pub fn new(enabled: bool, budget: usize) -> Self { Lenient { enabled, budget, warns: vec![] } }
    /// Record one tolerated anomaly; `false` when lenient is off or the budget is spent.
    fn hit(&mut self, msg: String) -> bool {
        if !self.enabled || self.budget == 0 { return false; }
        self.budget -= 1;
        self.warns.push(msg);
        true
    }
}

/// Walk a circular `list_head`. Strict: any broken back link, unreadable link or non-return is an
/// error. Lenient: up to `budget` broken/unreadable back links become warnings and the walk
/// continues along `next`; a revisited node or a spent budget stops it. A visited set plus the
/// node cap means no walk can loop forever.
pub fn walk_list(km: &mut KMem, head: u64, len: &mut Lenient) -> R<Vec<u64>> {
    let (mut out, mut prev, mut cur) = (vec![], head, km.u64(head)?);
    let mut seen: std::collections::HashSet<u64> = std::collections::HashSet::new();
    while cur != head {
        if out.len() >= MAX_NODES { return Err(format!("list at 0x{head:X} does not return to its head after {MAX_NODES} nodes")); }
        if len.enabled && !seen.insert(cur) {
            len.hit(format!("list at 0x{head:X}: node 0x{cur:X} visited twice; stopping at {} nodes", out.len()));
            break;
        }
        match km.u64(cur + 8) {
            Ok(p) if p == prev => {}
            Ok(p) => { if !len.hit(format!("list at 0x{head:X}: node 0x{cur:X} prev is 0x{p:X}, not 0x{prev:X}")) { return Err(format!("list at 0x{head:X}: node 0x{cur:X} prev is not 0x{prev:X}")); } }
            Err(e) => { if !len.hit(format!("list at 0x{head:X}: node 0x{cur:X} prev unreadable ({e})")) { return Err(format!("list at 0x{head:X}: node 0x{cur:X} prev unreadable: {e}")); } }
        }
        out.push(cur);
        prev = cur;
        match km.u64(cur) {
            Ok(n) => cur = n,
            Err(e) => { if !len.hit(format!("list at 0x{head:X}: node 0x{cur:X} next unreadable ({e}); stopping at {} nodes", out.len())) { return Err(format!("list at 0x{head:X}: node 0x{cur:X} next unreadable: {e}")); } break; }
        }
    }
    Ok(out)
}

fn w64(b: &[u8], o: usize) -> u64 { u64::from_le_bytes(b[o..o + 8].try_into().unwrap()) }

pub fn derive_offsets(km: &mut KMem, syms: &Symbols, ovr: &[(String, i64)], len: &mut Lenient) -> R<(Offsets, u64)> {
    let mut of = Offsets::default();
    let init = syms.need("init_task")?;
    km.image_end = syms.need("_end")?;
    if let Ok(pgd) = syms.need("swapper_pg_dir") { km.pgd_pa = Some(km.pa(pgd)?); }
    if let Ok(ms) = syms.need("memstart_addr") {
        // The linear-map arithmetic below assumes the kernel's DRAM base is the RAM base.
        let v = km.u64(ms)?;
        if v != crate::kmem::AP_RAM_BASE { return Err(format!("memstart_addr 0x{v:X} != RAM base 0x{:X}: the linear-map offset does not hold for this image", crate::kmem::AP_RAM_BASE)); }
        of.note("memstart_addr", format!("[O] memstart_addr 0x{v:X} equals the RAM base, so linear map VA = PA - 0x{:X} + 0xffffffc000000000", crate::kmem::AP_RAM_BASE));
    }
    if let Some(kv) = syms.by_name.get("kimage_voffset") {
        let v = km.u64(*kv)?;
        if v != km.image_voffset {
            return Err(format!("kimage_voffset 0x{v:X} != _text VA - text PA 0x{:X}; pass --text-pa", km.image_voffset));
        }
        of.note("image_voffset", "[O] kimage_voffset read from the kernel equals text_va - text_pa".into());
    }
    // A field supplied with --offsets is used as-is: its in-snapshot detection check is skipped
    // (a live, non-atomic image can fail a check that the supplied offset already answers).
    let supplied = |k: &str| ovr.iter().find(|(n, _)| n == k).map(|(_, v)| *v);
    let blob = km.read(init, INIT_SCAN)?;
    // comm: init_task.comm == "swapper/0" (4.9 names the boot idle task "swapper/0"; older "swapper")
    let hits: Vec<usize> = (0..INIT_SCAN - 16).step_by(8)
        .filter(|&o| &blob[o..o + 7] == b"swapper" && (blob[o + 7] == 0 || blob[o + 7] == b'/')).collect();
    match supplied("comm") {
        Some(v) => { of.comm = v; of.note("comm", "[A] supplied with --offsets".into()); }
        None => {
            if hits.len() != 1 {
                return Err(format!("init_task.comm check: 'swapper' found at {:?} (need exactly one)", hits.iter().map(|h| format!("0x{h:X}")).collect::<Vec<_>>()));
            }
            of.comm = hits[0] as i64;
            of.note("comm", format!("[O] 'swapper' at init_task+0x{:X}", of.comm));
        }
    }
    let comm = of.comm as u64;
    // tasks: the lowest list_head before comm whose cycle (>=1 node) has printable comm in all
    // members (back links checked). Lenient fallback: when no candidate passes strictly, accept
    // the candidate with the fewest anomalies (broken back links + unprintable comms), at most
    // the --lenient budget; each reported anomaly spends budget like a walk anomaly.
    let mut tasks_off = supplied("tasks").map(|v| { of.tasks = v; of.note("tasks", "[A] supplied with --offsets".into()); v as u64 });
    if tasks_off.is_none() {
        for o in (0..comm).step_by(8) {
            let (n, p) = (w64(&blob, o as usize), w64(&blob, o as usize + 8));
            if !(is_linear(n) && is_linear(p)) { continue; }
            let ok = (|| -> R<bool> {
                let nodes = walk_list(km, init + o, &mut Lenient::new(false, 0))?;
                if nodes.is_empty() { return Ok(false); }
                for nd in nodes { if !printable(&km.cstr(nd - o + comm, 16)?) { return Ok(false); } }
                Ok(true)
            })();
            if ok == Ok(true) { tasks_off = Some(o); of.tasks = o as i64; of.note("tasks", format!("[O] lowest list_head cycle with printable comm members: init_task+0x{o:X}")); break; }
        }
        if tasks_off.is_none() && len.enabled {
            let mut best: Option<(usize, u64, Vec<String>)> = None;
            for o in (0..comm).step_by(8) {
                let (n, p) = (w64(&blob, o as usize), w64(&blob, o as usize + 8));
                if !(is_linear(n) && is_linear(p)) { continue; }
                let mut probe = Lenient::new(true, usize::MAX);
                let nodes = match walk_list(km, init + o, &mut probe) { Ok(v) if !v.is_empty() => v, _ => continue };
                let mut warns = probe.warns.clone();
                for nd in nodes { if !printable(&km.cstr(nd - o + comm, 16).unwrap_or_default()) { warns.push(format!("tasks list at init_task+0x{o:X}: node 0x{nd:X} comm is not printable")); } }
                if warns.len() <= len.budget && best.as_ref().map_or(true, |(b, _, _)| warns.len() < *b) { best = Some((warns.len(), o, warns)); }
            }
            if let Some((bad, o, warns)) = best {
                tasks_off = Some(o);
                of.tasks = o as i64;
                of.note("tasks", format!("[L] lowest candidate list_head with {bad} anomaly(ies) within the --lenient budget: init_task+0x{o:X}"));
                for w in warns { if !len.hit(w) { break; } }
            }
        }
    }
    let t = tasks_off.ok_or("tasks check: no list_head in init_task yields a cycle of tasks with printable comm (pass --offsets or --lenient N)")?;
    let mut tasks = vec![init];
    for n in walk_list(km, init + t, len)? { tasks.push(n - t); }
    // stack: image VA in init_task, page-aligned linear/vmap VA in every other task. With
    // CONFIG_VMAP_STACK (this .config) the stack is a vmalloc address, so the walk needs swapper_pg_dir.
    if let Some(v) = supplied("stack") {
        of.stack = v;
        of.note("stack", "[A] supplied with --offsets".into());
    } else {
    let mut cand = vec![];
    for o in (8..t).step_by(8) {
        let iv = km.u64(init + o)?;
        if !(TEXT_VA..km.image_end).contains(&iv) { continue; }
        let mut ok = true;
        for &x in &tasks[1..] {
            let v = km.u64(x + o)?;
            if !(v >= 0xFFFF_FF80_0000_0000 && v % 0x1000 == 0) { ok = false; break; }
        }
        if ok { cand.push(o); }
    }
    if cand.is_empty() { return Err("stack check: no slot holds init_task's image-address stack and a page-aligned kernel stack in every other task".into()); }
    of.stack = cand[0] as i64;
    of.note("stack", format!("[O] first slot with image VA in init_task and page-aligned kernel VA elsewhere: +0x{:X} ({} candidate(s))", of.stack, cand.len()));
    }
    match supplied("state") {
        Some(v) => { of.state = v; of.note("state", "[A] supplied with --offsets".into()); }
        None => {
            of.state = of.stack - 8;
            of.note("state", "[I] 4.9 source: `state` is the member right before `stack` (checked per task: small value)".into());
        }
    }
    // mm: 0 in init_task; == active_mm (nonzero, linear) in user tasks
    if let Some(v) = supplied("mm") {
        of.mm = v;
        of.note("mm", "[A] supplied with --offsets".into());
    } else {
    let mut cand = vec![];
    'mm: for o in ((t + 16)..comm).step_by(8) {
        let mut any = false;
        for (i, &x) in tasks.iter().enumerate() {
            let (m, a) = (km.u64(x + o)?, km.u64(x + o + 8)?);
            if i == 0 { if m != 0 { continue 'mm; } continue; }
            if m != 0 && !is_linear(m) { continue 'mm; }
            if m != 0 && m != a { continue 'mm; }
            any |= m != 0 && m == a;
        }
        if any { cand.push(o); }
    }
    if cand.is_empty() { return Err("mm check: no slot is 0 in init_task and equals its active_mm neighbour in a user task".into()); }
    of.mm = cand[0] as i64;
    of.note("mm", format!("[O] first slot 0 in init_task and == active_mm in user tasks: +0x{:X} ({} candidate(s))", of.mm, cand.len()));
    }
    // pid / tgid
    match supplied("pid") {
        Some(v) => {
            of.pid = v;
            of.tgid = supplied("tgid").unwrap_or(v + 4);
            of.note("pid", "[A] supplied with --offsets".into());
            of.note("tgid", if supplied("tgid").is_some() { "[A] supplied with --offsets".into() } else { "[I] next word after pid (4.9 source)".into() });
        }
        None => {
    let mut cand = vec![];
    'pid: for o in ((t + 16)..comm).step_by(4) {
        let mut vals = vec![];
        for &x in &tasks {
            let (a, b) = (km.u32(x + o)?, km.u32(x + o + 4)?);
            if a != b || a >= 1 << 22 { continue 'pid; }
            vals.push(a);
        }
        let mut s = vals.clone(); s.sort(); s.dedup();
        if vals[0] != 0 || s.len() != vals.len() || (vals.len() > 1 && vals[1] != 1) { continue; }
        cand.push(o);
    }
    if cand.is_empty() { return Err("pid/tgid check: no (pid, tgid) pair that is unique per leader, 0 for init_task, 1 for the next task".into()); }
    of.pid = cand[0] as i64;
    of.tgid = of.pid + 4;
    of.note("pid", format!("[O] lowest 4-aligned pair unique per leader, 0 for init_task, 1 for task 2: +0x{:X} ({} candidate(s)); tgid is the next word (4.9 source)", of.pid, cand.len()));
        }
    }
    // thread_group: every leader's next is itself or a task with the same tgid; one non-self at least
    if let Some(v) = supplied("thread_group") {
        of.thread_group = v;
        of.note("thread_group", "[A] supplied with --offsets".into());
    } else {
    let (pid_o, tgid_o) = (of.pid as u64, of.tgid as u64);
    let mut tg = None;
    'tg: for o in ((pid_o + 8)..comm).step_by(8) {
        let mut nonself = 0;
        for &x in &tasks {
            let Ok(nxt) = km.u64(x + o) else { continue 'tg };
            if nxt == x + o { continue; }
            if !is_linear(nxt) { continue 'tg; }
            match (km.u32(nxt - o + tgid_o), km.u32(x + tgid_o)) { (Ok(a), Ok(b)) if a == b => nonself += 1, _ => continue 'tg }
        }
        if nonself > 0 { tg = Some(o); break; }
    }
    match tg {
        Some(o) => { of.thread_group = o as i64; of.note("thread_group", format!("[O] first list whose members share tgid: +0x{o:X}")); }
        None => of.note("thread_group", "[U] no multi-threaded leader in the snapshot: threads are not listed".into()),
    }
    }
    // saved cpu_context.pc: the offset at which most sleepers hold a pc inside the scheduler
    if let Some(v) = supplied("cpu_ctx_pc") {
        of.cpu_ctx_pc = v;
        of.note("cpu_ctx_pc", "[A] supplied with --offsets".into());
    } else {
    let sleepers = &tasks[1..];
    let mut best: Option<(u64, usize, String)> = None;
    for o in ((comm + 16)..(INIT_SCAN as u64 + 0x400)).step_by(8) {
        let mut names = vec![];
        let mut bad = false;
        for &x in sleepers {
            match km.u64(x + o) { Ok(v) => if (TEXT_VA..TEXT_VA + 0x200_0000).contains(&v) { if let Some((n, _)) = syms.near(v) { names.push(n); } } , Err(_) => { bad = true; break } }
        }
        if bad || names.is_empty() { continue; }
        for top in ["__switch_to", "__schedule", "schedule"] {
            let c = names.iter().filter(|n| *n == top).count();
            if c > 0 && c * 2 >= sleepers.len() && best.as_ref().map_or(true, |b| c > b.1) { best = Some((o, c, top.to_string())); }
        }
    }
    match best {
        Some((o, c, n)) => { of.cpu_ctx_pc = o as i64; of.note("cpu_ctx_pc", format!("[I] +0x{o:X}: {c}/{} tasks save a pc in {n} (cpu_context order x19..x28, fp, sp, pc)", sleepers.len())); }
        None => of.note("cpu_ctx_pc", "[U] no offset where most tasks save a pc in the scheduler".into()),
    }
    }
    for k in ["mm_mmap", "mm_pgd", "vm_start", "vm_end", "vm_next", "vm_mm", "vm_flags", "vm_file", "file_dentry", "d_parent", "d_name_name", "d_iname"] {
        of.note(k, "[I] Linux 4.9 source layout (64-bit), verified by the VMA/dentry checks on walked data".into());
    }
    let consumed = ["comm", "tasks", "stack", "state", "mm", "pid", "tgid", "thread_group", "cpu_ctx_pc"];
    for (k, v) in ovr {
        if consumed.contains(&k.as_str()) { continue; } // applied above, detection skipped
        *of.slot(k).ok_or(format!("unknown offset override {k}"))? = *v;
        of.note(k, "[A] supplied with --offsets".into());
    }
    Ok((of, init))
}

// ---- the walk ----------------------------------------------------------------------------

#[derive(Debug, Clone)]
pub struct TaskRec {
    pub pid: u32, pub tid: u32, pub comm: String, pub state: String, pub mm: u64,
    pub sc: Option<(u64, [u64; 3])>, pub kernel_pc: Option<u64>, pub kernel_sym: Option<String>, pub wait: Option<String>, pub syscall: Option<String>, pub stack_frames: Vec<String>,
}
#[derive(Debug, Clone)]
pub struct Vma { pub start: u64, pub end: u64, pub flags: u64, pub perm: String, pub file: Option<String> }
#[derive(Debug)]
pub struct Listing { pub tasks: Vec<TaskRec>, pub vmas: Option<Vec<Vma>>, pub uipc: Vec<String> }
pub struct Walker { pub init: u64, pub of: Offsets, pub thread_size: u64 }

fn state_text(v: u64) -> String {
    match v { 0 => "R".into(), 1 => "S".into(), 2 => "D".into(), 4 => "T".into(), 8 => "t".into(), 0x40 => "X".into(), 0x80 => "x".into(),
        _ => { let s: String = [(1, 'S'), (2, 'D'), (4, 'T'), (8, 't')].iter().filter(|(b, _)| v & b != 0).map(|(_, c)| *c).collect(); if s.is_empty() { format!("0x{v:X}") } else { s } } }
}
fn syscall_name(n: u64) -> String {
    match n { 98 => "futex", 101 => "nanosleep", 115 => "clock_nanosleep", 73 => "ppoll", 72 => "pselect6", 22 => "epoll_pwait",
        63 => "read", 64 => "write", 29 => "ioctl", 260 => "wait4", 202 => "accept", 207 => "recvfrom", 137 => "rt_sigtimedwait",
        93 => "exit", 94 => "exit_group", 220 => "clone", 222 => "mmap", 56 => "openat", 57 => "close", _ => return format!("nr{n}") }.to_string()
}

impl Walker {
    fn leaders(&self, km: &mut KMem, len: &mut Lenient) -> R<Vec<u64>> {
        let mut v = vec![self.init];
        for n in walk_list(km, self.init + self.of.tasks as u64, len)? { v.push(n - self.of.tasks as u64); }
        Ok(v)
    }
    fn threads_of(&self, km: &mut KMem, lead: u64, len: &mut Lenient) -> R<Vec<u64>> {
        if self.of.thread_group < 0 { return Ok(vec![lead]); }
        let o = self.of.thread_group as u64;
        let mut v = vec![lead];
        for n in walk_list(km, lead + o, len)? { v.push(n - o); }
        Ok(v)
    }
    fn task(&self, km: &mut KMem, syms: &Symbols, t: u64, len: &mut Lenient) -> R<TaskRec> {
        let of = &self.of;
        let st = km.u64(t + of.state as u64)?;
        if st > 0x1000 { return Err(format!("task 0x{t:X}: state 0x{st:X} is not a task state (offset check)")); }
        let cb = km.cstr(t + of.comm as u64, 16)?;
        let comm = String::from_utf8_lossy(&cb).into_owned();
        let mut r = TaskRec { pid: km.u32(t + of.tgid as u64)?, tid: km.u32(t + of.pid as u64)?, comm, state: state_text(st),
            mm: km.u64(t + of.mm as u64)?, sc: None, kernel_pc: None, kernel_sym: None, wait: None, syscall: None, stack_frames: vec![] };
        // A live image can catch a comm mid-rename: warn (spending budget when some remains),
        // never fail the run over comm alone.
        if len.enabled && !printable(&cb) {
            if len.budget > 0 { len.budget -= 1; }
            len.warns.push(format!("task 0x{t:X} (tgid {}): comm {:?} is not printable", r.pid, r.comm));
        }
        if of.cpu_ctx_pc >= 0 && t != self.init {
            let pc = km.u64(t + of.cpu_ctx_pc as u64)?;
            r.kernel_pc = Some(pc);
            r.kernel_sym = syms.near(pc).map(|(n, d)| format!("{n}+0x{d:X}"));
        }
        if of.cpu_ctx_pc >= 0 && t != self.init { r.stack_frames = self.unwind(km, syms, t); }
        if r.mm != 0 && st != 0 { if let Some((s, w)) = self.syscall_hint(km, t) { r.syscall = Some(s); r.wait = Some(w); r.sc = self.last_sc(km, t); } }
        Ok(r)
    }
    /// [I] frame-pointer chain from the saved cpu_context (fp at pc-16): return addresses, symbolized.
    fn unwind(&self, km: &mut KMem, syms: &Symbols, t: u64) -> Vec<String> {
        let base = self.of.cpu_ctx_pc as u64;
        let (Ok(mut fp), Ok(stack)) = (km.u64(t + base - 16), km.u64(t + self.of.stack as u64)) else { return vec![] };
        let mut out = vec![];
        while out.len() < 24 && fp >= stack && fp + 16 <= stack + self.thread_size && fp % 8 == 0 {
            let (Ok(next), Ok(lr)) = (km.u64(fp), km.u64(fp + 8)) else { break };
            match syms.near(lr) { Some((n, d)) => out.push(format!("{n}+0x{d:X}")), None => out.push(format!("0x{lr:X}")) }
            if next <= fp { break; }
            fp = next;
        }
        out
    }
    /// [I] pt_regs at the top of the kernel stack: syscall number and arguments of a sleeper.
    fn syscall_hint(&self, km: &mut KMem, t: u64) -> Option<(String, String)> {
        let stack = km.u64(t + self.of.stack as u64).ok()?;
        if stack % 0x1000 != 0 || stack < 0xFFFF_FF80_0000_0000 { return None; }
        let regs = stack + self.thread_size - PT_REGS_SIZE; // task_pt_regs(): processor.h, no -16
        let nr = km.u64(regs + PT_SYSCALLNO).ok()?;
        let x8 = km.u64(regs + PT_X8).ok()?;
        if nr != x8 || nr == 0 || nr >= 450 { return None; }
        let b = km.read(regs, 48).ok()?;
        let x: Vec<u64> = (0..3).map(|i| w64(&b, i * 8)).collect();
        let name = syscall_name(nr);
        let w = if nr == 98 { format!("futex uaddr=0x{:X} op=0x{:X} val=0x{:X}", x[0], x[1] & 0x7F, x[2]) }
            else { format!("{name}(0x{:X}, 0x{:X}, 0x{:X})", x[0], x[1], x[2]) };
        Some((name, w))
    }
    /// (syscall nr, x0..x2) from the saved pt_regs, same checks as `syscall_hint`.
    fn last_sc(&self, km: &mut KMem, t: u64) -> Option<(u64, [u64; 3])> {
        let stack = km.u64(t + self.of.stack as u64).ok()?;
        let regs = stack + self.thread_size - PT_REGS_SIZE;
        let nr = km.u64(regs + PT_SYSCALLNO).ok()?;
        let b = km.read(regs, 48).ok()?;
        Some((nr, [w64(&b, 0), w64(&b, 8), w64(&b, 16)]))
    }
    /// mm -> (pgd PA, VA bits). [I] `pgd` follows `task_size` in 4.9 `mm_struct` (+0x40 / +0x30);
    /// `task_size` must be a page-aligned power of two <= 1<<48 (checked), else stop.
    pub fn user_tables(&self, km: &mut KMem, mm: u64) -> R<(u64, u32)> {
        if mm == 0 { return Err("task has no mm (kernel thread)".into()); }
        let pgd = km.u64(mm + self.of.mm_pgd as u64)?;
        let ts = km.u64(mm + self.of.mm_pgd as u64 - 16)?;
        if !is_linear(pgd) || pgd % 0x1000 != 0 || ts == 0 || ts > 1 << 48 || ts & 0xFFF != 0 {
            return Err(format!("mm 0x{mm:X}: pgd 0x{pgd:X} / task_size 0x{ts:X} fail the mm_pgd offset check (override with --offsets)"));
        }
        Ok((km.pa(pgd)?, if ts > 1 << 39 { 48 } else { crate::usermem::VA_BITS_DEFAULT }))
    }
    fn leader_mm(&self, km: &mut KMem, pid: u32, len: &mut Lenient) -> R<u64> {
        for lead in self.leaders(km, len)? {
            if km.u32(lead + self.of.tgid as u64)? == pid { return Ok(km.u64(lead + self.of.mm as u64)?); }
        }
        Err(format!("no process with pid {pid}"))
    }
    /// Bytes at user VA of process `pid` (its leader's mm).
    pub fn read_user(&self, km: &mut KMem, pid: u32, va: u64, n: usize, len: &mut Lenient) -> R<Vec<u8>> {
        let mm = self.leader_mm(km, pid, len)?;
        let (pgd, bits) = self.user_tables(km, mm)?;
        crate::usermem::read(km, pgd, bits, va, n)
    }
    /// `tid comm|-|nr a0 a1 a2|q=0x........ 16 bytes` for ioctl(fd, 0xffffffff80000007 | 0x80000001, arg2); leader's mm.
    fn uipc_line(&self, km: &mut KMem, lead: u64, r: &TaskRec) -> R<Option<String>> {
        let Some((nr, a)) = r.sc else { return Ok(None) };
        if nr != 29 || (a[1] != 0xFFFF_FFFF_8000_0007 && a[1] != 0xFFFF_FFFF_8000_0001) { return Ok(None); }
        let mm = km.u64(lead + self.of.mm as u64)?;
        let head = format!("{} {}|-|{nr} 0x{:x} 0x{:x} 0x{:x}|", r.tid, r.comm, a[0], a[1], a[2]);
        let got = self.user_tables(km, mm).and_then(|(pgd, bits)| crate::usermem::read(km, pgd, bits, a[2], 16));
        Ok(Some(match got {
            Ok(b) => format!("{head}q=0x{:08x}|{}", u32::from_le_bytes(b[..4].try_into().unwrap()), crate::usermem::hex(&b)),
            Err(e) => format!("{head}unreadable: {e}"),
        }))
    }
    fn path_of(&self, km: &mut KMem, file: u64) -> R<String> {
        let of = &self.of;
        let mut d = km.u64(file + of.file_dentry as u64)?;
        let mut parts = vec![];
        for _ in 0..24 {
            let namep = km.u64(d + of.d_name_name as u64)?;
            let nm = km.cstr(namep, 128)?;
            if nm.is_empty() || nm.iter().any(|c| !(0x20..0x7F).contains(c)) { return Err(format!("dentry 0x{d:X}: unreadable name (dentry offsets check)")); }
            let parent = km.u64(d + of.d_parent as u64)?;
            if parent == d { break; }
            parts.push(String::from_utf8_lossy(&nm).into_owned());
            d = parent;
        }
        parts.reverse();
        Ok(format!("/{}", parts.join("/")))
    }
    fn vmas(&self, km: &mut KMem, task: u64) -> R<Vec<Vma>> {
        let of = &self.of;
        let mm = km.u64(task + of.mm as u64)?;
        if mm == 0 { return Ok(vec![]); }
        let (mut out, mut prev_end) = (vec![], 0u64);
        let mut cur = km.u64(mm + of.mm_mmap as u64)?;
        while cur != 0 {
            if out.len() > MAX_NODES { return Err("VMA list does not end".into()); }
            let (s, e) = (km.u64(cur + of.vm_start as u64)?, km.u64(cur + of.vm_end as u64)?);
            if s & 0xFFF != 0 || e & 0xFFF != 0 || s >= e || s < prev_end {
                return Err(format!("VMA 0x{cur:X}: start/end 0x{s:X}/0x{e:X} not page-aligned ascending (vm_area_struct offset check)"));
            }
            if km.u64(cur + of.vm_mm as u64)? != mm { return Err(format!("VMA 0x{cur:X}: vm_mm is not the task's mm (vm_area_struct offset check)")); }
            let fl = km.u64(cur + of.vm_flags as u64)?;
            let f = km.u64(cur + of.vm_file as u64)?;
            let perm: String = [(1u64, 'r'), (2, 'w'), (4, 'x')].iter().map(|(b, c)| if fl & b != 0 { *c } else { '-' }).collect::<String>()
                + if fl & 8 != 0 { "s" } else { "p" };
            let file = if f != 0 { Some(self.path_of(km, f)?) } else { None };
            out.push(Vma { start: s, end: e, flags: fl, perm, file });
            prev_end = e;
            cur = km.u64(cur + of.vm_next as u64)?;
        }
        Ok(out)
    }
}

pub fn listing(km: &mut KMem, syms: &Symbols, w: &Walker, pid: Option<u32>, threads: bool, uipc: bool, len: &mut Lenient) -> R<Listing> {
    let (mut rows, mut vmas, mut q) = (vec![], None, vec![]);
    for lead in w.leaders(km, len)? {
        let ts = if threads { w.threads_of(km, lead, len)? } else { vec![lead] };
        let before = rows.len();
        for t in ts {
            let r = w.task(km, syms, t, len)?;
            if !pid.map_or(true, |p| r.pid == p) { continue; }
            if uipc { if let Some(l) = w.uipc_line(km, lead, &r)? { q.push(l); } }
            rows.push(r);
        }
        if pid.is_some() && rows.len() > before && vmas.is_none() { vmas = Some(w.vmas(km, lead)?); }
    }
    if let Some(p) = pid { if rows.is_empty() { return Err(format!("no process with pid {p}")); } }
    Ok(Listing { tasks: rows, vmas, uipc: q })
}

pub fn to_text(l: &Listing, of: &Offsets, show: bool) -> String {
    let mut s = vec!["  PID   TID S  COMM             WAIT / KERNEL PC".to_string()];
    for r in &l.tasks {
        let wait = r.wait.clone().map(|w| format!("{w}  ")).unwrap_or_default();
        let chain: Vec<&str> = r.stack_frames.iter().map(|f| f.as_str()).filter(|f| !f.starts_with("__schedule") && !f.starts_with("schedule+")).take(3).collect();
        s.push(format!("{:5} {:5} {:<2} {:<16} {}{}{}", r.pid, r.tid, r.state, r.comm, wait, r.kernel_sym.clone().unwrap_or_default(),
            if chain.is_empty() { String::new() } else { format!("  < {}", chain.join(" < ")) }));
    }
    if !l.uipc.is_empty() {
        s.push(String::new());
        s.extend(l.uipc.iter().cloned());
    }
    if let Some(v) = &l.vmas {
        s.push(String::new());
        for m in v { s.push(format!("{:010x}-{:010x} {} 0x{:X} {}", m.start, m.end, m.perm, m.flags, m.file.clone().unwrap_or_default())); }
    }
    if show {
        s.push(String::new());
        for (k, v) in of.pairs() {
            let how = of.how.iter().rev().find(|(n, _)| n == k).map(|(_, h)| h.as_str()).unwrap_or("");
            s.push(format!("offset {k} = {}  {how}", if v < 0 { "unset".to_string() } else { format!("0x{v:X}") }));
        }
    }
    s.join("\n")
}

fn js(s: &str) -> String {
    let mut o = String::from("\"");
    for c in s.chars() { match c { '"' => o += "\\\"", '\\' => o += "\\\\", c if (c as u32) < 0x20 => o += &format!("\\u{:04x}", c as u32), c => o.push(c) } }
    o + "\""
}
fn jo<T: ToString>(o: &Option<T>, f: impl Fn(&T) -> String) -> String { o.as_ref().map(|v| f(v)).unwrap_or("null".into()) }

pub fn to_json(l: &Listing, of: &Offsets) -> String {
    let tasks: Vec<String> = l.tasks.iter().map(|r| format!(
        "{{\"pid\":{},\"tid\":{},\"comm\":{},\"state\":{},\"mm\":\"0x{:X}\",\"kernel_pc\":{},\"kernel_sym\":{},\"syscall\":{},\"wait\":{},\"stack\":[{}]}}",
        r.pid, r.tid, js(&r.comm), js(&r.state), r.mm, jo(&r.kernel_pc, |p| format!("\"0x{p:X}\"")),
        jo(&r.kernel_sym, |s| js(s)), jo(&r.syscall, |s| js(s)), jo(&r.wait, |s| js(s)), r.stack_frames.iter().map(|f| js(f)).collect::<Vec<_>>().join(","))).collect();
    let vmas = match &l.vmas {
        Some(v) => format!("[{}]", v.iter().map(|m| format!("{{\"start\":\"0x{:X}\",\"end\":\"0x{:X}\",\"flags\":{},\"perm\":{},\"file\":{}}}",
            m.start, m.end, m.flags, js(&m.perm), jo(&m.file, |s| js(s)))).collect::<Vec<_>>().join(",")),
        None => "null".into() };
    let offs: Vec<String> = of.pairs().iter().map(|(k, v)| format!("{}:{{\"value\":{},\"how\":{}}}", js(k), v,
        js(of.how.iter().rev().find(|(n, _)| n == k).map(|(_, h)| h.as_str()).unwrap_or("")))).collect();
    format!("{{\"tasks\":[{}],\"vmas\":{},\"offsets\":{{{}}}}}", tasks.join(","), vmas, offs.join(","))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::kmem::{AP_RAM_BASE, DEFAULT_TEXT_PA, PAGE_OFFSET};
    use crate::mem::PageMap;

    const INIT_VA: u64 = TEXT_VA + 0x10_0000;
    const SCHED_VA: u64 = TEXT_VA + 0x2000;
    // constructed layout (deliberately not the real kernel's): tasks 0x180, state 0x18, stack 0x20,
    // mm 0x1C0, pid 0x200, thread_group 0x240, comm 0x300, cpu_context pc 0x420
    const T_TASKS: u64 = 0x180; const T_STATE: u64 = 0x18; const T_STACK: u64 = 0x20; const T_MM: u64 = 0x1C0;
    const T_PID: u64 = 0x200; const T_TG: u64 = 0x240; const T_COMM: u64 = 0x300; const T_PC: u64 = 0x420;

    struct Fx { m: PageMap, next: u64 }
    impl Fx {
        fn pa(va: u64) -> u64 { if va >= PAGE_OFFSET { va - PAGE_OFFSET + AP_RAM_BASE } else { va - (TEXT_VA - DEFAULT_TEXT_PA) } }
        fn w64(&mut self, va: u64, v: u64) { self.m.write(Self::pa(va), &v.to_le_bytes()); }
        fn w32(&mut self, va: u64, v: u32) { self.m.write(Self::pa(va), &v.to_le_bytes()); }
        fn wb(&mut self, va: u64, b: &[u8]) { self.m.write(Self::pa(va), b); }
        fn alloc(&mut self, size: u64) -> u64 {
            let va = PAGE_OFFSET + 0x100_0000 + self.next; self.next += size.div_ceil(0x1000) * 0x1000;
            for p in 0..size.div_ceil(0x1000) { self.wb(va + p * 0x1000, &[0]); } va
        }
        fn task(&mut self, va: u64, pid: u32, tgid: u32, comm: &str, state: u64, mm: u64) {
            self.m.write(Self::pa(va), &[0u8; 0x2000]);
            let stack = self.alloc(0x4000);
            self.w64(va + T_STATE, state); self.w64(va + T_STACK, if va == INIT_VA { TEXT_VA + 0x4000 } else { stack });
            self.w32(va + T_PID, pid); self.w32(va + T_PID + 4, tgid);
            self.w64(va + T_MM, mm); self.w64(va + T_MM + 8, mm);
            self.wb(va + T_COMM, comm.as_bytes());
            self.w64(va + T_PC, SCHED_VA + 0x44);
            self.w64(va + T_TG, va + T_TG); self.w64(va + T_TG + 8, va + T_TG);
        }
    }
    fn syms() -> Symbols { Symbols::parse(&format!("{TEXT_VA:x} T _text\n{:x} B _end\n{INIT_VA:x} D init_task\n{SCHED_VA:x} t __schedule\n", TEXT_VA + 0x20_0000)) }

    fn build() -> (Fx, u64, u64, u64) {
        let mut fx = Fx { m: PageMap::default(), next: 0 };
        fx.task(INIT_VA, 0, 0, "swapper/0", 0, 0);
        let (t1, t2, th) = (fx.alloc(0x2000), fx.alloc(0x2000), fx.alloc(0x2000));
        let mm = fx.alloc(0x1000);
        let (vma1, vma2, f1, d1, d0, d00) = (fx.alloc(0x1000), fx.alloc(0x1000), fx.alloc(0x1000), fx.alloc(0x1000), fx.alloc(0x1000), fx.alloc(0x1000));
        fx.task(t1, 1, 1, "init", 1, mm); fx.task(t2, 100, 100, "app", 1, mm); fx.task(th, 101, 100, "app-w", 1, mm);
        // tasks list: init_task -> t1 -> t2 -> init_task
        let ring = [INIT_VA, t1, t2];
        for i in 0..3 { let (a, n, p) = (ring[i], ring[(i + 1) % 3], ring[(i + 2) % 3]); fx.w64(a + T_TASKS, n + T_TASKS); fx.w64(a + T_TASKS + 8, p + T_TASKS); }
        // thread group of t2: t2 <-> th
        fx.w64(t2 + T_TG, th + T_TG); fx.w64(t2 + T_TG + 8, th + T_TG); fx.w64(th + T_TG, t2 + T_TG); fx.w64(th + T_TG + 8, t2 + T_TG);
        // syscall frame of th: futex(0x7f001000, FUTEX_WAIT|PRIVATE, 5)
        let stack = fx.m_u64(th + T_STACK);
        let regs = stack + 0x4000 - PT_REGS_SIZE;
        fx.w64(regs, 0x7f00_1000); fx.w64(regs + 8, 0x80); fx.w64(regs + 16, 5); fx.w64(regs + PT_X8, 98); fx.w64(regs + PT_SYSCALLNO, 98);
        // mm -> vma1 -> vma2; vma2 has a file /bin/app (dentries: app -> bin -> root)
        fx.w64(mm, vma1);
        for (v, s, e, fl, nx, file) in [(vma1, 0x40_0000u64, 0x40_1000u64, 0x5u64, vma2, 0u64), (vma2, 0x7f00_0000, 0x7f00_2000, 0x3, 0, f1)] {
            fx.w64(v, s); fx.w64(v + 8, e); fx.w64(v + 16, nx); fx.w64(v + 64, mm); fx.w64(v + 80, fl); fx.w64(v + 160, file);
        }
        fx.w64(f1 + 24, d1);
        for (d, parent, name) in [(d1, d0, "app"), (d0, d00, "bin"), (d00, d00, "/")] { fx.w64(d + 24, parent); fx.w64(d + 40, d + 56); fx.wb(d + 56, name.as_bytes()); }
        (fx, t1, t2, th)
    }
    impl Fx { fn m_u64(&mut self, va: u64) -> u64 { use crate::mem::PhysMem; u64::from_le_bytes(self.m.read(Self::pa(va), 8).unwrap().try_into().unwrap()) } }

    fn km_of(fx: Fx) -> KMem { KMem::new(Box::new(fx.m), DEFAULT_TEXT_PA) }

    #[test]
    fn derives_offsets_and_lists_tasks_threads_and_vmas() {
        let (fx, ..) = build();
        let mut km = km_of(fx);
        let s = syms();
        let (of, init) = derive_offsets(&mut km, &s, &[], &mut Lenient::new(false, 0)).unwrap();
        assert_eq!((of.comm, of.tasks, of.stack, of.state, of.mm, of.pid, of.thread_group, of.cpu_ctx_pc),
                   (T_COMM as i64, T_TASKS as i64, T_STACK as i64, T_STATE as i64, T_MM as i64, T_PID as i64, T_TG as i64, T_PC as i64));
        let w = Walker { init, of, thread_size: 0x4000 };
        let l = listing(&mut km, &s, &w, None, true, false, &mut Lenient::new(false, 0)).unwrap();
        let names: Vec<_> = l.tasks.iter().map(|t| (t.pid, t.tid, t.comm.as_str())).collect();
        assert_eq!(names, vec![(0, 0, "swapper/0"), (1, 1, "init"), (100, 100, "app"), (100, 101, "app-w")]);
        let th = &l.tasks[3];
        assert_eq!(th.wait.as_deref(), Some("futex uaddr=0x7F001000 op=0x0 val=0x5"));
        assert_eq!(th.kernel_sym.as_deref(), Some("__schedule+0x44"));
        let l = listing(&mut km, &s, &w, Some(100), true, false, &mut Lenient::new(false, 0)).unwrap();
        assert_eq!(l.tasks.len(), 2);
        let v = l.vmas.unwrap();
        assert_eq!((v[0].start, v[0].perm.as_str(), v[0].file.clone()), (0x40_0000, "r-xp", None));
        assert_eq!((v[1].perm.as_str(), v[1].file.as_deref()), ("rw-p", Some("/bin/app")));
        assert!(to_json(&listing(&mut km, &s, &w, Some(100), true, false, &mut Lenient::new(false, 0)).unwrap(), &w.of).contains("\"file\":\"/bin/app\""));
    }

    #[test]
    fn fails_closed() {
        // wrong init comm
        let (mut fx, ..) = build();
        fx.wb(INIT_VA + T_COMM, b"idle\0");
        assert!(derive_offsets(&mut km_of(fx), &syms(), &[], &mut Lenient::new(false, 0)).unwrap_err().contains("init_task.comm"));
        // corrupt list back link
        let (mut fx, t1, ..) = build();
        fx.w64(t1 + T_TASKS + 8, 0x1234);
        assert!(derive_offsets(&mut km_of(fx), &syms(), &[], &mut Lenient::new(false, 0)).is_err());
        // absent page is an error, never zeros
        let (fx, ..) = build();
        let mut km = km_of(fx);
        assert!(km.u64(PAGE_OFFSET + 0x3000_0000).is_err());
        // wrong text PA breaks the image translation instead of guessing
        let (fx, ..) = build();
        let mut k = KMem::new(Box::new(fx.m), DEFAULT_TEXT_PA + 0x1000);
        assert!(derive_offsets(&mut k, &syms(), &[], &mut Lenient::new(false, 0)).is_err());
    }

    #[test]
    fn rejects_bad_vma_and_overrides() {
        let (mut fx, _, t2, _) = build();
        let mm = fx.m_u64(t2 + T_MM);
        let v1 = fx.m_u64(mm);
        fx.w64(v1 + 64, 0xdead); // vm_mm mismatch
        let mut km = km_of(fx);
        let s = syms();
        let (of, init) = derive_offsets(&mut km, &s, &[], &mut Lenient::new(false, 0)).unwrap();
        let w = Walker { init, of, thread_size: 0x4000 };
        assert!(listing(&mut km, &s, &w, Some(100), true, false, &mut Lenient::new(false, 0)).unwrap_err().contains("vm_mm"));
        assert_eq!(parse_overrides("# c\nmm = 0x1c0\n pid=512").unwrap(), vec![("mm".to_string(), 0x1c0), ("pid".to_string(), 512)]);
        let (fx, ..) = build();
        assert!(derive_offsets(&mut km_of(fx), &s, &[("nope".into(), 1)], &mut Lenient::new(false, 0)).unwrap_err().contains("unknown offset"));
    }

    #[test]
    fn supplied_offsets_skip_detection() {
        // A comm caught mid-rename makes strict detection fail; supplied offsets are used as-is,
        // without re-detecting or re-checking that field.
        let (mut fx, _, t2, _) = build();
        fx.wb(t2 + T_COMM, &[0x01, 0x02, 0x03]);
        let s = syms();
        assert!(derive_offsets(&mut km_of(fx), &s, &[], &mut Lenient::new(false, 0)).is_err());
        let (mut fx, ..) = build();
        fx.wb(t2 + T_COMM, &[0x01, 0x02, 0x03]);
        let mut km = km_of(fx);
        let ovr = vec![("comm".into(), T_COMM as i64), ("tasks".into(), T_TASKS as i64), ("stack".into(), T_STACK as i64),
            ("state".into(), T_STATE as i64), ("mm".into(), T_MM as i64), ("pid".into(), T_PID as i64),
            ("tgid".into(), T_PID as i64 + 4), ("thread_group".into(), T_TG as i64), ("cpu_ctx_pc".into(), T_PC as i64)];
        let (of, init) = derive_offsets(&mut km, &s, &ovr, &mut Lenient::new(false, 0)).unwrap();
        assert_eq!((of.comm, of.tasks, of.stack, of.state, of.mm, of.pid), (T_COMM as i64, T_TASKS as i64, T_STACK as i64, T_STATE as i64, T_MM as i64, T_PID as i64));
        let w = Walker { init, of, thread_size: 0x4000 };
        let l = listing(&mut km, &s, &w, None, true, false, &mut Lenient::new(false, 0)).unwrap();
        assert_eq!(l.tasks.len(), 4); // the task with the garbage comm is still listed
    }

    #[test]
    fn lenient_walk_tolerates_one_bad_prev_link() {
        // One stale back link: the strict walk fails, the lenient walk warns and returns the cycle.
        let (mut fx, t1, t2, _) = build();
        fx.w64(t1 + T_TASKS + 8, 0x1234);
        let mut km = km_of(fx);
        assert!(walk_list(&mut km, INIT_VA + T_TASKS, &mut Lenient::new(false, 0)).is_err());
        let (mut fx, t1, t2, _) = build();
        fx.w64(t1 + T_TASKS + 8, 0x1234);
        let mut km = km_of(fx);
        let mut len = Lenient::new(true, 1);
        let nodes = walk_list(&mut km, INIT_VA + T_TASKS, &mut len).unwrap();
        assert_eq!(nodes, vec![t1 + T_TASKS, t2 + T_TASKS]);
        assert_eq!(len.warns.len(), 1);
        assert_eq!(len.budget, 0);
        // A spent budget fails closed again.
        let (mut fx, t1, ..) = build();
        fx.w64(t1 + T_TASKS + 8, 0x1234);
        let mut km = km_of(fx);
        assert!(walk_list(&mut km, INIT_VA + T_TASKS, &mut Lenient::new(true, 0)).is_err());
    }

    #[test]
    fn lenient_walk_stops_on_a_cycle_that_never_returns() {
        // t2.next -> t1: the cycle never returns to the head; the visited set stops it with one
        // warning instead of looping to the node cap.
        let (mut fx, t1, t2, _) = build();
        fx.w64(t2 + T_TASKS, t1 + T_TASKS);
        let mut km = km_of(fx);
        let mut len = Lenient::new(true, 4);
        let nodes = walk_list(&mut km, INIT_VA + T_TASKS, &mut len).unwrap();
        assert_eq!(nodes, vec![t1 + T_TASKS, t2 + T_TASKS]);
        assert_eq!(len.warns.len(), 1);
    }

    #[test]
    fn lenient_detection_and_walk_over_broken_back_link() {
        // No --offsets, one stale back link: strict detection finds no candidate; with --lenient
        // the fallback picks the lowest candidate within budget and the walk reports the rest.
        let (mut fx, t1, ..) = build();
        fx.w64(t1 + T_TASKS + 8, 0x1234);
        assert!(derive_offsets(&mut km_of(fx), &syms(), &[], &mut Lenient::new(false, 0)).is_err());
        let (mut fx, ..) = build();
        fx.w64(t1 + T_TASKS + 8, 0x1234);
        let mut km = km_of(fx);
        let s = syms();
        let mut len = Lenient::new(true, 4);
        let (of, init) = derive_offsets(&mut km, &s, &[], &mut len).unwrap();
        assert_eq!(of.tasks, T_TASKS as i64);
        assert!(!len.warns.is_empty(), "detection anomalies are reported as warnings");
        let w = Walker { init, of, thread_size: 0x4000 };
        let l = listing(&mut km, &s, &w, None, true, false, &mut len).unwrap();
        assert_eq!(l.tasks.len(), 4);
        // Beyond the budget the run fails closed again.
        let (mut fx, ..) = build();
        fx.w64(t1 + T_TASKS + 8, 0x1234);
        let mut km = km_of(fx);
        assert!(derive_offsets(&mut km, &s, &[], &mut Lenient::new(true, 0)).is_err());
    }
}
