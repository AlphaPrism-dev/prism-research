//! AES-256 (FIPS-197) block cipher and AES-XTS (IEEE 1619) over whole 512-byte sectors.
//!
//! Written in-crate because the offline cargo cache has no `aes`/`xts-mode` crates. Byte-wise,
//! table-light and slow (a few MB/s); good enough for boot images and single partitions.

const SBOX: [u8; 256] = {
    let mut s = [0u8; 256];
    // Build the S-box from the multiplicative inverse and the affine map (const evaluation).
    let mut p: u8 = 1;
    let mut q: u8 = 1;
    loop {
        // p *= 3
        p = p ^ (p << 1) ^ (if p & 0x80 != 0 { 0x1B } else { 0 });
        // q /= 3
        q ^= q << 1;
        q ^= q << 2;
        q ^= q << 4;
        if q & 0x80 != 0 {
            q ^= 0x09;
        }
        let x = q ^ q.rotate_left(1) ^ q.rotate_left(2) ^ q.rotate_left(3) ^ q.rotate_left(4);
        s[p as usize] = x ^ 0x63;
        if p == 1 {
            break;
        }
    }
    s[0] = 0x63;
    s
};

const INV_SBOX: [u8; 256] = {
    let mut inv = [0u8; 256];
    let mut i = 0;
    while i < 256 {
        inv[SBOX[i] as usize] = i as u8;
        i += 1;
    }
    inv
};

fn xtime(b: u8) -> u8 {
    (b << 1) ^ if b & 0x80 != 0 { 0x1B } else { 0 }
}

fn mul(mut a: u8, mut b: u8) -> u8 {
    let mut r = 0;
    while b != 0 {
        if b & 1 != 0 {
            r ^= a;
        }
        a = xtime(a);
        b >>= 1;
    }
    r
}

/// AES-256 with an expanded key schedule (15 round keys).
pub struct Aes256 {
    rk: [[u8; 16]; 15],
}

impl Aes256 {
    pub fn new(key: &[u8; 32]) -> Self {
        let mut w = [[0u8; 4]; 60];
        for i in 0..8 {
            w[i].copy_from_slice(&key[4 * i..4 * i + 4]);
        }
        let mut rcon: u8 = 1;
        for i in 8..60 {
            let mut t = w[i - 1];
            if i % 8 == 0 {
                t = [SBOX[t[1] as usize] ^ rcon, SBOX[t[2] as usize], SBOX[t[3] as usize], SBOX[t[0] as usize]];
                rcon = xtime(rcon);
            } else if i % 8 == 4 {
                t = t.map(|b| SBOX[b as usize]);
            }
            for j in 0..4 {
                w[i][j] = w[i - 8][j] ^ t[j];
            }
        }
        let mut rk = [[0u8; 16]; 15];
        for r in 0..15 {
            for c in 0..4 {
                rk[r][4 * c..4 * c + 4].copy_from_slice(&w[4 * r + c]);
            }
        }
        Aes256 { rk }
    }

    fn add(s: &mut [u8; 16], k: &[u8; 16]) {
        for i in 0..16 {
            s[i] ^= k[i];
        }
    }

    // State is column-major: byte index = 4 * column + row.
    fn shift_rows(s: &mut [u8; 16], inv: bool) {
        let o = *s;
        for c in 0..4 {
            for r in 0..4 {
                let src = if inv { (c + 4 - r) % 4 } else { (c + r) % 4 };
                s[4 * c + r] = o[4 * src + r];
            }
        }
    }

    fn mix(s: &mut [u8; 16], m: [u8; 4]) {
        for c in 0..4 {
            let a = [s[4 * c], s[4 * c + 1], s[4 * c + 2], s[4 * c + 3]];
            for r in 0..4 {
                s[4 * c + r] = mul(a[0], m[(4 - r) % 4])
                    ^ mul(a[1], m[(5 - r) % 4])
                    ^ mul(a[2], m[(6 - r) % 4])
                    ^ mul(a[3], m[(7 - r) % 4]);
            }
        }
    }

    pub fn encrypt(&self, b: &mut [u8; 16]) {
        Self::add(b, &self.rk[0]);
        for r in 1..15 {
            for x in b.iter_mut() {
                *x = SBOX[*x as usize];
            }
            Self::shift_rows(b, false);
            if r != 14 {
                Self::mix(b, [2, 3, 1, 1]);
            }
            Self::add(b, &self.rk[r]);
        }
    }

    pub fn decrypt(&self, b: &mut [u8; 16]) {
        Self::add(b, &self.rk[14]);
        for r in (0..14).rev() {
            Self::shift_rows(b, true);
            for x in b.iter_mut() {
                *x = INV_SBOX[*x as usize];
            }
            Self::add(b, &self.rk[r]);
            if r != 0 {
                Self::mix(b, [14, 11, 13, 9]);
            }
        }
    }
}

/// AES-256-XTS with a 64-byte key: `key[..32]` data key, `key[32..]` tweak key. The tweak is the
/// 16-byte little-endian sector number (as in the upstream scripts).
pub struct Xts {
    data: Aes256,
    tweak: Aes256,
}

pub const SECTOR: usize = 512;

impl Xts {
    pub fn new(key: &[u8; 64]) -> Self {
        let (k1, k2) = key.split_at(32);
        Xts { data: Aes256::new(k1.try_into().unwrap()), tweak: Aes256::new(k2.try_into().unwrap()) }
    }

    /// En- or decrypt one data unit in place; `buf.len()` must be a multiple of 16.
    pub fn sector(&self, sector: u64, buf: &mut [u8], encrypt: bool) {
        assert!(buf.len() % 16 == 0, "XTS data unit must be a multiple of 16 bytes");
        let mut t = [0u8; 16];
        t[..8].copy_from_slice(&sector.to_le_bytes());
        self.tweak.encrypt(&mut t);
        for blk in buf.chunks_exact_mut(16) {
            let b: &mut [u8; 16] = blk.try_into().unwrap();
            for i in 0..16 {
                b[i] ^= t[i];
            }
            if encrypt {
                self.data.encrypt(b);
            } else {
                self.data.decrypt(b);
            }
            for i in 0..16 {
                b[i] ^= t[i];
            }
            // t *= alpha in GF(2^128), little-endian byte order
            let carry = t[15] >> 7;
            for i in (1..16).rev() {
                t[i] = (t[i] << 1) | (t[i - 1] >> 7);
            }
            t[0] = (t[0] << 1) ^ if carry != 0 { 0x87 } else { 0 };
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use sha2::{Digest, Sha256};

    fn hex(b: &[u8]) -> String {
        b.iter().map(|x| format!("{x:02x}")).collect()
    }

    #[test]
    fn fips197_aes256() {
        let key: [u8; 32] = core::array::from_fn(|i| i as u8);
        let mut b: [u8; 16] = core::array::from_fn(|i| (i as u8) * 0x11);
        let a = Aes256::new(&key);
        a.encrypt(&mut b);
        assert_eq!(hex(&b), "8ea2b7ca516745bfeafc49904b496089");
        a.decrypt(&mut b);
        assert_eq!(b, core::array::from_fn(|i| (i as u8) * 0x11));
    }

    /// Reference computed with OpenSSL 3 `aes-256-ecb` composed into XTS (key 00..3f,
    /// sector 5, plaintext i & 0xff over 512 bytes).
    #[test]
    fn xts_openssl_reference() {
        let key: [u8; 64] = core::array::from_fn(|i| i as u8);
        let x = Xts::new(&key);
        let mut buf: Vec<u8> = (0..SECTOR).map(|i| i as u8).collect();
        x.sector(5, &mut buf, true);
        assert_eq!(hex(&buf[..16]), "f87ca2f29b117c1b024a6ec8e8c5994e");
        assert_eq!(
            hex(&Sha256::digest(&buf)),
            "e42dfc0cdfba4b2167b76646959738ed3a9ed53847269fd15a7c578c7ca222cb"
        );
        x.sector(5, &mut buf, false);
        assert!(buf.iter().enumerate().all(|(i, &b)| b == i as u8));
    }
}
