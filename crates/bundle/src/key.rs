// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

//! The card key: an Ed25519 key (RFC 8032) the person makes themself. Its secret half (32 bytes, the seed) signs their
//! card files and never leaves their computer; its public half is what a loader is installed with, and what the
//! starter of a RAM-only try, the install library and the status library carry in their key field.
//!
//! Everything a key signs or is named by in this format begins with the format tag ([`FORMAT_TAG`]), so a signature
//! made here is good for a card file and for nothing else.

use crate::format::FORMAT_TAG;
use crate::Error;
use ed25519_dalek::{Signature, Signer, SigningKey, Verifier, VerifyingKey};
use sha2::{Digest, Sha256};

pub fn sha256(data: &[u8]) -> [u8; 32] {
    Sha256::digest(data).into()
}

/// A new secret seed, from the operating system's random numbers.
pub fn new_seed() -> Result<[u8; 32], Error> {
    let mut seed = [0u8; 32];
    getrandom::fill(&mut seed)
        .map_err(|e| Error::Key(format!("the system gave no random numbers: {e}")))?;
    Ok(seed)
}

/// The public half (32 bytes) of a secret seed.
pub fn public_key(seed: &[u8; 32]) -> [u8; 32] {
    SigningKey::from_bytes(seed).verifying_key().to_bytes()
}

/// The signature (64 bytes) of a message. The same seed and message always give the same signature.
pub fn sign(seed: &[u8; 32], msg: &[u8]) -> [u8; 64] {
    SigningKey::from_bytes(seed).sign(msg).to_bytes()
}

/// As the camera's check: the public key is a point in its one proper spelling, the signature's second half is below
/// the group order, and its first half equals, byte for byte, the point worked out.
pub fn verify(public: &[u8], msg: &[u8], sig: &[u8]) -> bool {
    let (Ok(public), Ok(sig)) = (<[u8; 32]>::try_from(public), <[u8; 64]>::try_from(sig)) else {
        return false;
    };
    let Ok(key) = VerifyingKey::from_bytes(&public) else {
        return false;
    };
    // Only the one proper spelling of a point is a key (a y of p or more, or a sign bit on x = 0, is refused).
    if key.to_edwards().compress().to_bytes() != public {
        return false;
    }
    key.verify(msg, &Signature::from_bytes(&sig)).is_ok()
}

/// The 8 bytes a card file's header names its signing key by.
pub fn key_id(public: &[u8; 32]) -> [u8; 8] {
    let mut m = FORMAT_TAG.to_vec();
    m.extend_from_slice(public);
    let mut id = [0u8; 8];
    id.copy_from_slice(&sha256(&m)[..8]);
    id
}

/// The signature of a card file: Ed25519 of the format tag followed by the 4096 header bytes.
pub fn sign_header(seed: &[u8; 32], header: &[u8]) -> [u8; 64] {
    let mut m = FORMAT_TAG.to_vec();
    m.extend_from_slice(header);
    sign(seed, &m)
}

pub fn verify_header(public: &[u8; 32], header: &[u8], sig: &[u8]) -> bool {
    let mut m = FORMAT_TAG.to_vec();
    m.extend_from_slice(header);
    verify(public, &m, sig)
}

// ---------------------------------------------------------------- the key field
//
// Three of the loader's libraries take the person's own card key: the starter of a RAM-only try, the install library and
// the status library. Each carries a field: these 16 bytes, then 32 bytes, all zero as built. A build is the same for
// everyone; the key is written there before the library goes to the camera. With no key the starter and the install
// library refuse; the status library reports the key on the camera without comparing it.

/// The 16 bytes that come before a library's key field.
pub const KEY_FIELD_MARK: [u8; 16] = [
    0x9b, 0x8b, 0xda, 0x9c, 0x8e, 0x73, 0xb6, 0x78, 0xb6, 0xa6, 0x2d, 0xbd, 0xb6, 0xdd, 0x4d, 0x85,
];

fn marks(lib: &[u8]) -> Vec<usize> {
    lib.windows(KEY_FIELD_MARK.len())
        .enumerate()
        .filter(|(_, w)| *w == KEY_FIELD_MARK)
        .map(|(i, _)| i)
        .collect()
}

/// Where a library's key goes (the offset of its 32 bytes in the file). The mark must be there exactly once.
pub fn key_field(lib: &[u8]) -> Result<usize, Error> {
    let at = marks(lib);
    match at.as_slice() {
        [k] if k + 48 <= lib.len() => Ok(k + 16),
        _ => Err(Error::Key(format!(
            "not a library with one key field (its mark is there {} times)",
            at.len()
        ))),
    }
}

/// The library's bytes with the public key in its key field; nothing else changes.
pub fn set_key(lib: &[u8], public: &[u8; 32]) -> Result<Vec<u8>, Error> {
    if public.iter().all(|b| *b == 0) {
        return Err(Error::Key("a card key is 32 bytes, not all zero".into()));
    }
    let at = key_field(lib)?;
    let mut out = lib.to_vec();
    out[at..at + 32].copy_from_slice(public);
    Ok(out)
}

/// The key in a library's key field, or None when it holds none (all zero, as a build leaves it).
pub fn get_key(lib: &[u8]) -> Result<Option<[u8; 32]>, Error> {
    let at = key_field(lib)?;
    let mut public = [0u8; 32];
    public.copy_from_slice(&lib[at..at + 32]);
    Ok(if public.iter().any(|b| *b != 0) {
        Some(public)
    } else {
        None
    })
}

// ---------------------------------------------------------------- the process-id field (loader 1.9)
//
// The loader's install library also carries a process-id field: these 16 bytes, then the camera application's process id
// (4 bytes, little-endian) and 12 zero bytes, all zero as built. The app writes the id of that camera's own RAM-only try
// that worked (its report names it); the library checks on the camera that the process of that id is the camera
// application then too, and writes it with the card driver's nodes as the camera's facts the installed gate reads.

/// The 16 bytes that come before the install library's process-id field.
pub const PID_FIELD_MARK: [u8; 16] = [
    0xbf, 0x4d, 0x30, 0x3b, 0xc8, 0xb2, 0x50, 0x3d, 0xe4, 0x47, 0x0c, 0x89, 0x76, 0xb5, 0x22, 0x3c,
];

/// Where an install library's process id goes (the offset of its 16 bytes in the file). The mark must be there exactly once.
pub fn pid_field(lib: &[u8]) -> Result<usize, Error> {
    let at: Vec<usize> = lib
        .windows(PID_FIELD_MARK.len())
        .enumerate()
        .filter(|(_, w)| *w == PID_FIELD_MARK)
        .map(|(i, _)| i)
        .collect();
    match at.as_slice() {
        [k] if k + 32 <= lib.len() => Ok(k + 16),
        _ => Err(Error::Key(format!(
            "not an install library with one process-id field (its mark is there {} times)",
            at.len()
        ))),
    }
}

/// The install library's bytes with the process id (2 to 32767) in its process-id field; nothing else changes.
pub fn set_pid(lib: &[u8], pid: u32) -> Result<Vec<u8>, Error> {
    if !(2..=32767).contains(&pid) {
        return Err(Error::Key(format!(
            "a process id from 2 to 32767, not {pid}"
        )));
    }
    let at = pid_field(lib)?;
    let mut out = lib.to_vec();
    out[at..at + 4].copy_from_slice(&pid.to_le_bytes());
    out[at + 4..at + 16].fill(0);
    Ok(out)
}

/// The process id in an install library's field, or None when it holds none (all zero, as a build leaves it).
pub fn get_pid(lib: &[u8]) -> Result<Option<u32>, Error> {
    let at = pid_field(lib)?;
    let v = u32::from_le_bytes([lib[at], lib[at + 1], lib[at + 2], lib[at + 3]]);
    Ok(if v != 0 && lib[at + 4..at + 16].iter().all(|b| *b == 0) {
        Some(v)
    } else {
        None
    })
}
