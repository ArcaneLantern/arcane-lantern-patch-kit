// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
//
// The login follows Sony-PMCA-RE's SonySenserAuthDevice (ma1co, MIT).
// Sony-PMCA-RE: https://github.com/ma1co/Sony-PMCA-RE, MIT licence, Copyright (c) 2015 ma1co (the licence's text is in
// apps/desktop/src-tauri/THIRD_PARTY_LICENSES.txt).

//! The login that opens the camera's service mode.
//!
//! Start (a vendor request), three rounds of challenge and answer, a final check, and stop (a vendor request) when
//! the session ends. Packets are 516 bytes, big-endian: the command inverted, a salt, then 512 bytes of data.
//!
//! No keys are built into this crate. A [`KeySource`] supplies them.

use crate::sha1sony::sha1_sony;
use crate::{Error, Transport};
use sha2::{Digest, Sha256};

/// (request, value, index) of the start and stop vendor requests.
pub const START: (u8, u16, u16) = (1, 0x37FF, 0xD7AA);
pub const STOP: (u8, u16, u16) = (1, 0xC800, 0x2855);

pub const DATA_SIZE: usize = 0x200;
pub const PACKET_SIZE: usize = 4 + DATA_SIZE;

/// The service-mode product id whose login mixes in the keys.
pub const PID_KEYED: u16 = 0x0336;

/// The login keys, three of each kind.
pub trait KeySource {
    fn sha1_key(&self, round: usize) -> Option<&[u8]>;
    fn sha256_key(&self, round: usize) -> Option<&[u8]>;
}

/// A login packet: !cmd and salt 0, big-endian, then the data padded with zeros (or cut) to 512 bytes.
pub fn packet(cmd: u16, data: &[u8]) -> Vec<u8> {
    let mut p = Vec::with_capacity(PACKET_SIZE);
    p.extend_from_slice(&(!cmd).to_be_bytes());
    p.extend_from_slice(&0u16.to_be_bytes());
    let n = data.len().min(DATA_SIZE);
    p.extend_from_slice(&data[..n]);
    p.resize(PACKET_SIZE, 0);
    p
}

/// A login reply: (code, data). The code is the inverted command less the salt.
pub fn parse_reply(raw: &[u8]) -> Result<(i32, Vec<u8>), Error> {
    if raw.len() != PACKET_SIZE {
        return Err(Error::Stopped(format!(
            "login answer is {} bytes, expected {}",
            raw.len(),
            PACKET_SIZE
        )));
    }
    let cmd = !u16::from_be_bytes([raw[0], raw[1]]);
    let salt = u16::from_be_bytes([raw[2], raw[3]]);
    Ok((cmd as i32 - salt as i32, raw[4..].to_vec()))
}

fn exchange(t: &mut dyn Transport, cmd: u16, data: &[u8]) -> Result<(i32, Vec<u8>), Error> {
    t.write(&packet(cmd, data))?;
    parse_reply(&t.read(PACKET_SIZE)?)
}

/// The start request. Its failure is ignored, as in the kits: a camera already in service mode may refuse it.
pub fn start(t: &mut dyn Transport) {
    let _ = t.vendor_out(START.0, START.1, START.2);
}

/// The stop request, always sent at the end of a session. Its failure is ignored.
pub fn stop(t: &mut dyn Transport) {
    let _ = t.vendor_out(STOP.0, STOP.1, STOP.2);
}

/// Three rounds of challenge and answer, then the check.
pub fn authenticate(t: &mut dyn Transport, keys: &dyn KeySource) -> Result<(), Error> {
    let keyed = t.product_id() == PID_KEYED;
    for round in 0..3 {
        let (ret, data) = exchange(t, 1, &[])?;
        if ret != 2 && ret != 8 {
            return Err(Error::Camera(format!("Invalid response: {ret}")));
        }
        let message = if keyed {
            let key = if ret == 2 {
                keys.sha1_key(round)
            } else {
                keys.sha256_key(round)
            };
            let key =
                key.ok_or_else(|| Error::Stopped(format!("no login key for round {round}")))?;
            let mut m = data;
            m.extend_from_slice(key);
            m
        } else {
            data[..4].to_vec()
        };
        let hash: Vec<u8> = if ret == 2 {
            sha1_sony(&message).to_vec()
        } else {
            Sha256::digest(&message).to_vec()
        };
        let mut answer = vec![1u8];
        answer.extend_from_slice(&hash);
        let (ret, _) = exchange(t, 3, &answer)?;
        if ret != 4 {
            return Err(Error::Camera(format!("Invalid response: {ret}")));
        }
    }
    let (ret, data) = exchange(t, 5, &[])?;
    if ret != 6 {
        return Err(Error::Camera(format!("Invalid response: {ret}")));
    }
    if data[0] != 1 {
        return Err(Error::Camera(format!("Senser error {}", data[0])));
    }
    Ok(())
}
