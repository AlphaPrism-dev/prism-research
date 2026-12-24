//! Guest user-space reads: AArch64 4 KiB-granule walk of a process's `mm->pgd` (TTBR0 tables).
//! Absent entries are errors, never zeros. VA width is 39 (3 levels) or 48 (4 levels).
use crate::kmem::KMem;

pub const VA_BITS_DEFAULT: u32 = 39;

/// Translate one user VA through the tables at `pgd_pa`. Block descriptors are honoured at L1/L2.
pub fn translate(km: &mut KMem, pgd_pa: u64, va: u64, bits: u32) -> Result<u64, String> {
    if bits != 39 && bits != 48 { return Err(format!("unsupported user VA width {bits}")); }
    if va >> bits != 0 { return Err(format!("user VA 0x{va:X} is outside the {bits}-bit range")); }
    let shifts: &[u32] = if bits == 48 { &[39, 30, 21, 12] } else { &[30, 21, 12] };
    let mut table = pgd_pa;
    for &shift in shifts {
        let b = km.phys(table + ((va >> shift) & 0x1FF) * 8, 8)?;
        let ent = u64::from_le_bytes(b.try_into().unwrap());
        if ent & 1 == 0 { return Err(format!("user VA 0x{va:X}: not mapped (shift {shift})")); }
        let out = ent & 0x0000_FFFF_FFFF_F000;
        if shift == 12 {
            if ent & 2 == 0 { return Err(format!("user VA 0x{va:X}: reserved L3 descriptor")); }
            return Ok(out | (va & 0xFFF));
        }
        if ent & 2 == 0 {
            if shift == 39 { return Err(format!("user VA 0x{va:X}: block descriptor at L0")); }
            let m = (1u64 << shift) - 1;
            return Ok((out & !m) | (va & m));
        }
        table = out;
    }
    unreachable!()
}

/// Read `n` bytes at user VA `va`, page by page.
pub fn read(km: &mut KMem, pgd_pa: u64, bits: u32, va: u64, n: usize) -> Result<Vec<u8>, String> {
    let mut out = Vec::with_capacity(n);
    let mut cur = va;
    while out.len() < n {
        let take = (n - out.len()).min(0x1000 - (cur & 0xFFF) as usize);
        let pa = translate(km, pgd_pa, cur, bits)?;
        out.extend(km.phys(pa, take).map_err(|e| format!("user VA 0x{cur:X}: {e}"))?);
        cur += take as u64;
    }
    Ok(out)
}

pub fn hex(b: &[u8]) -> String { b.iter().map(|x| format!("{x:02x}")).collect() }

/// `xxd`-like dump, 16 bytes per line.
pub fn dump(va: u64, b: &[u8]) -> String {
    b.chunks(16).enumerate().map(|(i, c)| {
        let h: Vec<String> = c.iter().map(|x| format!("{x:02x}")).collect();
        let a: String = c.iter().map(|&x| if (0x20..0x7F).contains(&x) { x as char } else { '.' }).collect();
        format!("{:010x}: {:<47}  {a}", va + 16 * i as u64, h.join(" "))
    }).collect::<Vec<_>>().join("\n")
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::kmem::DEFAULT_TEXT_PA;
    use crate::mem::PageMap;

    const L1: u64 = 0x4_1000_0000; const L2: u64 = 0x4_1000_1000; const L3: u64 = 0x4_1000_2000;
    const DATA: u64 = 0x4_2000_0000; const BLOCK: u64 = 0x4_4000_0000;

    fn km() -> KMem {
        let mut m = PageMap::default();
        let w = |m: &mut PageMap, pa: u64, v: u64| m.write(pa, &v.to_le_bytes());
        w(&mut m, L1, L2 | 3);                          // L1[0] -> L2 (VA 0..1 GiB)
        w(&mut m, L2, L3 | 3);                          // L2[0] -> L3 (VA 0..2 MiB)
        w(&mut m, L3 + 8 * 5, DATA | 0x743);            // page 5: VA 0x5000
        w(&mut m, L2 + 8 * 1, BLOCK | 0x741);           // L2[1]: 2 MiB block at VA 0x200000
        m.write(DATA + 0x10, &[1, 2, 3, 4]);
        m.write(BLOCK + 0x1234, &[9, 8, 7, 6]);
        KMem::new(Box::new(m), DEFAULT_TEXT_PA)
    }

    #[test]
    fn walks_page_block_and_missing() {
        let mut k = km();
        assert_eq!(translate(&mut k, L1, 0x5010, 39).unwrap(), DATA + 0x10);
        assert_eq!(read(&mut k, L1, 39, 0x5010, 4).unwrap(), vec![1, 2, 3, 4]);
        assert_eq!(translate(&mut k, L1, 0x20_1234, 39).unwrap(), BLOCK + 0x1234);
        assert_eq!(read(&mut k, L1, 39, 0x20_1234, 4).unwrap(), vec![9, 8, 7, 6]);
        assert!(translate(&mut k, L1, 0x6000, 39).unwrap_err().contains("not mapped"));   // L3 entry empty
        assert!(translate(&mut k, L1, 0x4000_0000, 39).unwrap_err().contains("not mapped")); // L1 entry empty
        assert!(translate(&mut k, L1, 1 << 39, 39).is_err());
    }

    #[test]
    fn walks_four_levels() {
        let mut m = PageMap::default();
        m.write(0x4_1000_0000, &(0x4_1000_1000u64 | 3).to_le_bytes()); // L0[0] -> L1
        m.write(0x4_1000_1000, &(0x4_1000_2000u64 | 3).to_le_bytes()); // L1[0] -> L2
        m.write(0x4_1000_2000, &(0x4_1000_3000u64 | 3).to_le_bytes()); // L2[0] -> L3
        m.write(0x4_1000_3000 + 8, &(0x4_2000_0000u64 | 0x743).to_le_bytes());
        let mut k = KMem::new(Box::new(m), DEFAULT_TEXT_PA);
        assert_eq!(translate(&mut k, 0x4_1000_0000, 0x1008, 48).unwrap(), 0x4_2000_0008);
        assert!(translate(&mut k, 0x4_1000_0000, 1 << 39, 48).unwrap_err().contains("not mapped"));
    }

    #[test]
    fn dump_format() {
        assert_eq!(dump(0x1000, b"AB\x00"), format!("{:010x}: {:<47}  AB.", 0x1000, "41 42 00"));
    }
}
