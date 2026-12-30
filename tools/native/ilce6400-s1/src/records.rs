//! Two banks change differently. Check their contents separately from the
//! four conversion arguments, even when the scalar values happen to agree.
use super::{half, Check, Event};
const B: u32 = 0x643f07bc;
const G: u32 = 0x643ec174;
const C: u32 = 0x643ebb5c;
const STAGE: u32 = 0x643eb840;
const LOW: u32 = 0x13e8;
const HIGH: u32 = 0x14e8;

pub fn expand(ids: Vec<&'static str>, alt: bool) -> Vec<&'static str> {
    let mut result = Vec::new();
    let mut i = 0;
    for id in ids {
        match id {
            "lookup" => {
                match i {
                    0 => {
                        result.extend(["copy", "src", "copied"]);
                        if alt {
                            result.push("adjustA");
                        }
                        result.extend([
                            "inB",
                            "selectEight",
                            "staged",
                            "stageB",
                            "fetchCode",
                            "firstCode",
                        ]);
                    }
                    1 => result.extend([
                        "ready",
                        "selectCode",
                        "selectEight",
                        "readCode",
                        "selectEight",
                        "floorA",
                    ]),
                    2 => result.push("floorB"),
                    _ => result.push("fourth"),
                }
                i += 1;
            }
            "cmpB" => result.push("publishA"),
            _ => {}
        }
        result.push(id);
    }
    result
}

fn bytes(codes: &[u32]) -> Vec<u8> {
    codes
        .iter()
        .flat_map(|&code| {
            [0x10001000u32, 0x09000000 | code]
                .into_iter()
                .flat_map(u32::to_le_bytes)
        })
        .collect()
}

#[derive(Default)]
pub struct Neighbor {
    offset: Option<usize>,
    selected: Option<Vec<u8>>,
}

pub struct Banks {
    pub first: [u32; 4],
    pub second: [u32; 4],
    index: usize,
}
impl Banks {
    pub fn new(index: u32) -> Self {
        Self {
            first: [if index == 4 { HIGH } else { LOW }, LOW, LOW, LOW],
            second: [LOW, HIGH, LOW, LOW],
            index: index as usize,
        }
    }

    pub fn codes(&self) -> [u32; 4] {
        let (active, pending) = match self.index {
            3 => (0, 1),
            4 => (2, 2),
            5 => (2, 1),
            _ => unreachable!("outside the measured states"),
        };
        [
            self.first[active],
            self.second[self.index - 3],
            self.second[1],
            self.first[pending],
        ]
    }

    pub fn verify_writes(&self, first: &[u8], second: &[u8]) -> Check<()> {
        require!(
            first == bytes(&self.first[..2]) && second == bytes(&self.second[..2]),
            "EC writer readbacks"
        );
        Ok(())
    }

    pub fn verify(
        &self,
        e: &Event,
        picks: &mut usize,
        neighbor: &mut Neighbor,
        normal: u32,
    ) -> Check<()> {
        let b = &e.mem;
        let second = bytes(&self.second);
        let offset = (self.index - 3) * 8;
        let selected = &second[offset..offset + 8];
        match e.id {
            "copy" => {
                e.expect(&[(0, 0x643ed99c), (1, 0x643f0f38), (2, 0xc16)])?;
                require!(b[0][0] <= 1, "invalid EC response bit");
            }
            "src" | "copied" | "staged" => {
                match e.id {
                    "src" => e.expect(&[
                        (0, G + 0x13e),
                        (1, B + 0x280),
                        (2, 32),
                        (3, 1),
                        (6, B),
                        (7, G),
                    ])?,
                    "copied" => e.expect(&[(6, B), (7, G)])?,
                    _ => e.expect(&[(8, G)])?,
                }
                require!(
                    b[0] == bytes(&self.first) && b[1] == second,
                    "record banks at {}",
                    e.id
                );
            }
            "adjustA" => {
                e.expect(&[(0, G + 0x188), (1, G + 0x190), (2, 8)])?;
                require!(
                    b[0] == bytes(&self.first[2..3])
                        && b[1][0] == 4
                        && b[2][0] == 0
                        && b[3][0] != 1,
                    "adjustment source"
                );
            }
            "inB" | "stageB" | "ready" | "selectCode" => {
                match e.id {
                    "inB" => e.expect(&[(0, G + 0x1cc), (1, G + 0x13e), (2, 32)])?,
                    "stageB" => e.expect(&[(0, STAGE + 0x23c), (1, G + 0x1cc), (2, 32)])?,
                    "ready" => e.expect(&[(4, C), (5, STAGE)])?,
                    _ => {
                        e.expect(&[
                            (0, C + 0x440),
                            (1, self.index as u32),
                            (2, C + 0x460),
                            (5, STAGE),
                        ])?;
                        require!(usize::from(b[1][0]) == self.index, "wrong EC index at load");
                        neighbor.offset = Some(match b[2][0] {
                            4 => 8,
                            5 | 6 | 12 => 16,
                            _ => 0,
                        });
                    }
                }
                require!(b[0] == second, "record group changed at {}", e.id);
            }
            "selectEight" => {
                match *picks {
                    0 | 1 => {
                        let base = if *picks == 0 { G + 0x1cc } else { C + 0x440 };
                        e.expect(&[(0, base + 32), (1, base + offset as u32), (2, 8), (3, base)])?;
                        require!(b[0] == selected, "wrong selected record");
                    }
                    2 => {
                        // A different array and index feed a neighboring calculation.
                        // Preserve the actual 8 bytes for comparison at the next read.
                        e.expect(&[(0, C + 0x488), (2, 8), (3, C + 0x468)])?;
                        require!(
                            [C + 0x468, C + 0x470, C + 0x478].contains(&e.r[1]),
                            "unrelated lane out of range"
                        );
                        let offset = (e.r[1] - C - 0x468) as usize;
                        require!(
                            neighbor.offset.is_none_or(|value| value == offset),
                            "wrong neighboring index"
                        );
                        neighbor.offset = Some(offset);
                        neighbor.selected = Some(b[0].clone());
                    }
                    _ => return Err("unexpected extra selection".into()),
                }
                *picks += 1;
            }
            "fetchCode" => {
                e.expect(&[(0, STAGE), (1, C)])?;
                require!(
                    half(&b[0], 0) == LOW && half(&b[1], 0) == LOW,
                    "earlier code inputs"
                );
            }
            "firstCode" => e.expect(&[
                (0, 0),
                (3, C + 0x33c),
                (4, C),
                (5, STAGE),
                (6, self.codes()[0]),
            ])?,
            "readCode" => {
                e.expect(&[(4, C), (5, STAGE)])?;
                require!(b[0] == selected, "wrong record after selection");
            }
            "floorA" => {
                e.expect(&[(0, 0), (1, 0), (2, self.codes()[1]), (3, C + 0x388)])?;
                require!(
                    b[0][..32] == second && &b[0][32..40] == selected,
                    "selector readback or floor source"
                );
                if let (Some(offset), Some(other)) = (neighbor.offset, &neighbor.selected) {
                    require!(
                        &b[0][40 + offset..48 + offset] == other.as_slice()
                            && &b[0][72..80] == other.as_slice(),
                        "neighboring record changed"
                    );
                }
            }
            "floorB" => e.expect(&[(0, 0), (1, 0), (2, self.codes()[2]), (3, C + 0x38c)])?,
            "publishA" => e.expect(&[(3, normal), (5, 0x64353570), (6, C)])?,
            "fourth" => {
                e.expect(&[(4, 0x643ed99c), (5, 0x64353570), (6, C)])?;
                require!(half(&b[0], 0) == self.codes()[3], "fourth conversion input");
            }
            _ => return Err(format!("unknown record probe {}", e.id)),
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn change_each_source_once() {
        for (index, active, normal, pending) in [(3, 0, 4, 1), (4, 2, 5, 2), (5, 2, 6, 1)] {
            let b = Banks::new(index);
            for j in 0..8 {
                let mut changed = Banks::new(index);
                if j < 4 {
                    changed.first[j] = 0x15e8;
                } else {
                    changed.second[j - 4] = 0x15e8;
                }
                let mut expected = b.codes();
                for (n, from) in [active, normal, 5, pending].into_iter().enumerate() {
                    if j == from {
                        expected[n] = 0x15e8;
                    }
                }
                assert_eq!(changed.codes(), expected);
            }
        }
    }
    #[test]
    fn the_correlated_first_lane_is_not_the_floor_source() {
        let mut b = Banks::new(4);
        b.first[0] = LOW;
        assert_eq!(b.codes(), [LOW, HIGH, HIGH, LOW]);
        b.second[1] = LOW;
        assert_eq!(b.codes(), [LOW; 4]);
        let mut first = bytes(&b.first[..2]);
        let second = bytes(&b.second[..2]);
        b.verify_writes(&first, &second).unwrap();
        first[14] ^= 1;
        assert!(b.verify_writes(&first, &second).is_err());
    }
    #[test]
    fn neighboring_copy_uses_its_own_index_and_destination() {
        let banks = Banks::new(4);
        let mut picks = 2;
        let mut neighbor = Neighbor {
            offset: Some(16),
            selected: None,
        };
        let separate = bytes(&[LOW]);
        let mut copy = Event {
            id: "selectEight",
            cpu: 0,
            r: [0; 17],
            mem: vec![separate.clone()],
        };
        copy.r[..4].copy_from_slice(&[C + 0x488, C + 0x478, 8, C + 0x468]);
        banks.verify(&copy, &mut picks, &mut neighbor, 2).unwrap();
        let data = [
            bytes(&banks.second),
            bytes(&[HIGH]),
            bytes(&[HIGH, LOW, LOW, HIGH]),
            separate,
        ]
        .concat();
        let mut load = Event {
            id: "floorA",
            cpu: 0,
            r: [0; 17],
            mem: vec![data],
        };
        load.r[..4].copy_from_slice(&[0, 0, HIGH, C + 0x388]);
        banks.verify(&load, &mut picks, &mut neighbor, 2).unwrap();
        // Copying from the head of the neighboring group would silently
        // change its result while leaving the actual floor intact.
        load.mem[0][77] = 0x14;
        assert!(banks.verify(&load, &mut picks, &mut neighbor, 2).is_err());
    }
}
