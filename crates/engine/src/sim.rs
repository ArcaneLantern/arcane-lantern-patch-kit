// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

//! A simulated camera in service mode, for tests and for the app's demo runs. It checks the login with its own
//! copy of the keys, answers the five service commands the guard allows, keeps files by path, and sends answers
//! the way the camera does: the header as its own short transfer, then the data. Nothing here touches USB.

use crate::auth::{self, KeySource};
use crate::guard::{self, Command};
use crate::sha1sony::sha1_sony;
use crate::wire::{Header, HEADER_SIZE, PFUNC_ADJUST};
use crate::{Error, Transport};
use sha2::{Digest, Sha256};
use std::collections::{BTreeMap, VecDeque};

/// Made-up login keys for tests. They are not a camera's.
#[derive(Debug, Clone)]
pub struct TestKeys {
    pub sha1: Vec<Vec<u8>>,
    pub sha256: Vec<Vec<u8>>,
}

impl TestKeys {
    pub fn made_up() -> Self {
        TestKeys {
            sha1: (0..3u8).map(|i| vec![0x11 * (i + 1); 16]).collect(),
            sha256: (0..3u8).map(|i| vec![0x21 * (i + 1); 32]).collect(),
        }
    }
}

impl KeySource for TestKeys {
    fn sha1_key(&self, round: usize) -> Option<&[u8]> {
        self.sha1.get(round).map(|k| k.as_slice())
    }
    fn sha256_key(&self, round: usize) -> Option<&[u8]> {
        self.sha256.get(round).map(|k| k.as_slice())
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum HashKind {
    Sha1,
    Sha256,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Phase {
    Login,
    Service,
}

pub struct SimCamera {
    pub product_id: u16,
    pub hash: HashKind,
    keys: TestKeys,
    phase: Phase,
    round: usize,
    challenge: Vec<u8>,
    challenges: u32,
    /// Vendor requests received, as (request, value, index).
    pub vendor: Vec<(u8, u16, u16)>,
    /// Service commands received, by name, in order.
    pub received: Vec<&'static str>,
    /// Files on the camera, by path as sent.
    pub files: BTreeMap<Vec<u8>, Vec<u8>>,
    pub mounted: bool,
    selected: Option<Vec<u8>>,
    /// What a loaded library leaves in the result file.
    pub result_text: Vec<u8>,
    /// What one library leaves there instead, by the SHA-256 of that library (a plan's steps each have their own).
    pub results: BTreeMap<String, Vec<u8>>,
    /// How many times a library was written and loaded.
    pub loads: u32,
    /// Stop answering after this many service commands (a pulled cable).
    pub die_after: Option<usize>,
    /// The library is written but does not load: status 0x10000000, and no result file.
    pub load_fails: bool,
    /// The same, from this many loads on (0 = from the first): a later library of a plan that does not load.
    pub load_fails_from: Option<u32>,
    out: VecDeque<Vec<u8>>,
    expect_sequence: u16,
}

impl SimCamera {
    pub fn new(product_id: u16, hash: HashKind) -> Self {
        let mut files = BTreeMap::new();
        files.insert(
            guard::KNOWN_PATH.to_vec(),
            b"<DeviceInfo>simulated</DeviceInfo>".to_vec(),
        );
        SimCamera {
            product_id,
            hash,
            keys: TestKeys::made_up(),
            phase: Phase::Login,
            round: 0,
            challenge: Vec::new(),
            challenges: 0,
            vendor: Vec::new(),
            received: Vec::new(),
            files,
            mounted: false,
            selected: None,
            result_text: b"done\n".to_vec(),
            results: BTreeMap::new(),
            loads: 0,
            die_after: None,
            load_fails: false,
            load_fails_from: None,
            out: VecDeque::new(),
            expect_sequence: 1,
        }
    }

    pub fn in_service(&self) -> bool {
        self.phase == Phase::Service
    }

    fn reply(&mut self, code: u16, data: &[u8]) {
        let salt: u16 = 3;
        let mut r = (!(code.wrapping_add(salt))).to_be_bytes().to_vec();
        r.extend_from_slice(&salt.to_be_bytes());
        r.extend_from_slice(data);
        r.resize(auth::PACKET_SIZE, 0);
        self.out.push_back(r);
    }

    fn expected_hash(&self, round: usize) -> Vec<u8> {
        let mut m = self.challenge.clone();
        if self.product_id == auth::PID_KEYED {
            match self.hash {
                HashKind::Sha1 => m.extend_from_slice(&self.keys.sha1[round]),
                HashKind::Sha256 => m.extend_from_slice(&self.keys.sha256[round]),
            }
        } else {
            m.truncate(4);
        }
        match self.hash {
            HashKind::Sha1 => sha1_sony(&m).to_vec(),
            HashKind::Sha256 => Sha256::digest(&m).to_vec(),
        }
    }

    fn login(&mut self, data: &[u8]) -> Result<(), Error> {
        let (cmd, body) = auth::parse_reply(data)?; // same layout both ways; salt 0 from the host
        match cmd {
            1 => {
                self.challenge = (0..auth::DATA_SIZE)
                    .map(|i| (self.challenges as usize * 17 + i) as u8)
                    .collect();
                self.challenges += 1;
                let kind = if self.hash == HashKind::Sha1 { 2 } else { 8 };
                let ch = self.challenge.clone();
                self.reply(kind, &ch);
            }
            3 => {
                let want = self.expected_hash(self.round);
                let ok = body[0] == 1 && body[1..1 + want.len()] == want[..];
                self.round += 1;
                self.reply(if ok { 4 } else { 0 }, &[]);
            }
            5 => {
                let ok = self.round == 3;
                self.reply(6, &[u8::from(ok)]);
                if ok {
                    self.phase = Phase::Service;
                }
            }
            _ => self.reply(0, &[]),
        }
        Ok(())
    }

    fn answer(&mut self, sequence: u16, status: u32, data: &[u8]) {
        let mut body = status.to_le_bytes().to_vec();
        body.extend_from_slice(data);
        let h = Header {
            size: body.len() as u32,
            pfunc: PFUNC_ADJUST,
            sequence,
            version: 0,
            micon: 0,
            offset: 0,
            response: 0,
        };
        self.out.push_back(h.to_bytes().to_vec());
        self.out.push_back(body);
    }

    fn service(&mut self, data: &[u8]) -> Result<(), Error> {
        let h = Header::parse(&data[..HEADER_SIZE.min(data.len())])
            .ok_or_else(|| Error::Transport("short packet".into()))?;
        let body = &data[HEADER_SIZE..];
        if h.sequence != self.expect_sequence || body.len() != h.size as usize {
            return Err(Error::Transport(
                "the simulated camera got a malformed packet".into(),
            ));
        }
        self.expect_sequence += 1;
        if let Some(n) = self.die_after {
            if self.received.len() >= n {
                return Err(Error::Transport("the simulated camera is gone".into()));
            }
        }
        let code = u16::from_le_bytes([body[2], body[3]]);
        let p = &body[4..];
        let cmd = [
            Command::SetFilePath,
            Command::GetFile2,
            Command::SetFile2,
            Command::FileDelete2,
            Command::JiritsuMount,
        ]
        .into_iter()
        .find(|c| c.code() == code)
        .ok_or_else(|| {
            Error::Transport(format!("the simulated camera does not know 0x{code:x}"))
        })?;
        self.received.push(cmd.name());
        let seq = h.sequence;
        match cmd {
            Command::SetFilePath => {
                self.selected = Some(p[1..].to_vec());
                self.answer(seq, guard::ST_OK, &[]);
            }
            Command::GetFile2 => {
                if !self.mounted {
                    self.answer(seq, guard::ST_NO_MOUNT, &[]);
                } else {
                    let f = self
                        .selected
                        .as_ref()
                        .and_then(|s| self.files.get(s))
                        .cloned();
                    match f {
                        Some(content) => self.answer(seq, guard::ST_OK, &content),
                        None => self.answer(seq, guard::ST_NO_FILE, &[]),
                    }
                }
            }
            Command::SetFile2 => {
                let path = self.selected.clone().unwrap_or_default();
                self.files.insert(path.clone(), p[3..].to_vec());
                let fails =
                    self.load_fails || self.load_fails_from.is_some_and(|n| self.loads >= n);
                if path == guard::LIB_PATH && fails {
                    self.answer(seq, guard::ST_LOAD_FAILED, &[]);
                    return Ok(());
                }
                if path == guard::LIB_PATH {
                    self.loads += 1;
                    let own = self.results.get(&guard::sha256_hex(&p[3..])).cloned();
                    self.files.insert(
                        guard::RESULT_PATH.to_vec(),
                        own.unwrap_or_else(|| self.result_text.clone()),
                    );
                }
                self.answer(seq, guard::ST_OK, &[]);
            }
            Command::FileDelete2 => {
                let gone = self
                    .selected
                    .as_ref()
                    .and_then(|s| self.files.remove(s))
                    .is_some();
                self.answer(
                    seq,
                    if gone {
                        guard::ST_OK
                    } else {
                        guard::ST_NO_FILE
                    },
                    &[],
                );
            }
            Command::JiritsuMount => {
                self.mounted = p == guard::MOUNT_FORM;
                self.answer(seq, guard::ST_OK, &[]);
            }
        }
        Ok(())
    }
}

impl Transport for SimCamera {
    fn write(&mut self, data: &[u8]) -> Result<(), Error> {
        match self.phase {
            Phase::Login => self.login(data),
            Phase::Service => self.service(data),
        }
    }

    fn read(&mut self, max_len: usize) -> Result<Vec<u8>, Error> {
        let Some(t) = self.out.pop_front() else {
            return Ok(Vec::new());
        };
        if t.len() > max_len {
            return Err(Error::Transport(format!(
                "a {}-byte transfer into a {max_len}-byte read",
                t.len()
            )));
        }
        Ok(t)
    }

    fn vendor_out(&mut self, request: u8, value: u16, index: u16) -> Result<(), Error> {
        if !crate::transport::vendor_request_allowed(request, value, index) {
            return Err(Error::Refused(format!("vendor request {request} 0x{value:04x} 0x{index:04x} is not one of the two the kits send")));
        }
        self.vendor.push((request, value, index));
        Ok(())
    }

    fn product_id(&self) -> u16 {
        self.product_id
    }
}
