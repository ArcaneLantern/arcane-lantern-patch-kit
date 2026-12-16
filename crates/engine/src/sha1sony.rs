// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
//
// The quirk is Sony-PMCA-RE's `sha1_faulty` (ma1co, MIT), which replicates the camera's own implementation.
// Sony-PMCA-RE: https://github.com/ma1co/Sony-PMCA-RE, MIT licence, Copyright (c) 2015 ma1co (the licence's text is in
// apps/desktop/src-tauri/THIRD_PARTY_LICENSES.txt).

//! SHA-1 as the camera's login computes it: standard SHA-1, except that the length in the padding is only the
//! message length's low five bits.

fn rotl(n: u32, b: u32) -> u32 {
    n.rotate_left(b)
}

/// SHA-1 of `message`, with `length` (in bytes) written into the padding in place of the real length.
pub fn sha1_with_length(message: &[u8], length: u64) -> [u8; 20] {
    let mut h: [u32; 5] = [
        0x6745_2301,
        0xEFCD_AB89,
        0x98BA_DCFE,
        0x1032_5476,
        0xC3D2_E1F0,
    ];
    let mut m = message.to_vec();
    m.push(0x80);
    while m.len() % 64 != 56 {
        m.push(0);
    }
    m.extend_from_slice(&(length.wrapping_mul(8)).to_be_bytes());
    for block in m.chunks(64) {
        let mut w = [0u32; 80];
        for j in 0..16 {
            w[j] = u32::from_be_bytes([
                block[j * 4],
                block[j * 4 + 1],
                block[j * 4 + 2],
                block[j * 4 + 3],
            ]);
        }
        for j in 16..80 {
            w[j] = rotl(w[j - 3] ^ w[j - 8] ^ w[j - 14] ^ w[j - 16], 1);
        }
        let (mut a, mut b, mut c, mut d, mut e) = (h[0], h[1], h[2], h[3], h[4]);
        for (i, wi) in w.iter().enumerate() {
            let (f, k) = match i {
                0..=19 => (d ^ (b & (c ^ d)), 0x5A82_7999),
                20..=39 => (b ^ c ^ d, 0x6ED9_EBA1),
                40..=59 => ((b & c) | (b & d) | (c & d), 0x8F1B_BCDC),
                _ => (b ^ c ^ d, 0xCA62_C1D6),
            };
            let t = rotl(a, 5)
                .wrapping_add(f)
                .wrapping_add(e)
                .wrapping_add(k)
                .wrapping_add(*wi);
            e = d;
            d = c;
            c = rotl(b, 30);
            b = a;
            a = t;
        }
        h[0] = h[0].wrapping_add(a);
        h[1] = h[1].wrapping_add(b);
        h[2] = h[2].wrapping_add(c);
        h[3] = h[3].wrapping_add(d);
        h[4] = h[4].wrapping_add(e);
    }
    let mut out = [0u8; 20];
    for (i, v) in h.iter().enumerate() {
        out[i * 4..i * 4 + 4].copy_from_slice(&v.to_be_bytes());
    }
    out
}

/// The camera's SHA-1.
pub fn sha1_sony(message: &[u8]) -> [u8; 20] {
    sha1_with_length(message, (message.len() & 0x1F) as u64)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn plain_sha1_when_the_length_is_true() {
        // FIPS 180 test vector "abc".
        let d = sha1_with_length(b"abc", 3);
        let hex: String = d.iter().map(|b| format!("{b:02x}")).collect();
        assert_eq!(hex, "a9993e364706816aba3e25717850c26c9cd0d89d");
    }
}
