// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

//! The guard: only listed packets leave. It is the kits' step-runner guard, rule for rule, with the same order of
//! checks and the same wording, so a packet the kit refuses is refused here too (tests/reference.rs).
//!
//! What it allows, in the adjust group 0x1001 only:
//! - select a file path, from a fixed list of four;
//! - read the selected file;
//! - write the pinned library (checked by SHA-256), once per session, only onto the library path just selected;
//! - delete the selected file, only the library (or, once, the result file when the caller asks for that);
//! - mount the service partition once, and unmount only what this session mounted.
//!
//! A session of several steps (the kits' one-session run) keeps this one guard and points it at each step's library in
//! turn ([`Guard::point_at`]): then that library, and no other, may be written, once.
//!
//! Everything else (formats, firmware, settings backup, the coprocessor, other paths, the memory card) is refused
//! before a byte is written.

use crate::wire::{pfunc_name, PFUNC_ADJUST};
use crate::Error;
use sha2::{Digest, Sha256};

pub const CATEGORY: u16 = 0x1001;

pub const KNOWN_PATH: &[u8] = b"../../usr/share/pmbp/DeviceInfo.xml";
/// Must reach the camera as exactly this string, or it does not load the library.
pub const LIB_PATH: &[u8] = b"/tmp/jiritsu/libJit.so";
pub const RESULT_PATH: &[u8] = b"../../tmp_wbshd/readcheck_result.txt";
pub const BUSY_PATH: &[u8] = b"../../tmp/jbusy";
pub const PATHS: [&[u8]; 4] = [KNOWN_PATH, LIB_PATH, RESULT_PATH, BUSY_PATH];

pub const SET_FILE_PATH: u16 = 0x400F;
pub const SET_FILE2: u16 = 0x4010;
pub const GET_FILE2: u16 = 0x4011;
pub const FILE_DELETE2: u16 = 0x4012;
pub const JIRITSU_MOUNT: u16 = 0x4002;

pub const MOUNT_FORM: [u8; 2] = [0, 0];
pub const UNMOUNT_FORM: [u8; 2] = [0, 1];
pub const FILE_FORM: [u8; 3] = [0, 0xFF, 0];
pub const DELETE_FORM: [u8; 2] = [0, 0xFF];

pub const ST_OK: u32 = 0;
pub const ST_LOAD_FAILED: u32 = 0x1000_0000;
pub const ST_NO_MOUNT: u32 = 0x1000_0004;
pub const ST_NO_FILE: u32 = 0x1000_0006;
pub const ST_REMOVE_FAILED: u32 = 0x1000_000B;
pub const ST_BUSY: u32 = 0x1000_0011;

/// The largest library one upload packet carries.
pub const LIB_MAX: usize = 65_520;
/// Bodies larger than this are refused unless they are the pinned library's write.
pub const SMALL_MAX: usize = 0x1000;

/// What a status word means, in the kit's words.
pub fn status_text(status: Option<u32>) -> String {
    let Some(s) = status else {
        return "no status".into();
    };
    let t = match s {
        ST_OK => "ok",
        ST_NO_FILE => "no such file",
        ST_LOAD_FAILED => "written, but the camera could not load it",
        ST_BUSY => "refused: /tmp/jbusy exists",
        ST_REMOVE_FAILED => "remove failed",
        0x1000_000F => "refused: service partition full",
        ST_NO_MOUNT => "service partition did not mount",
        0x1000_0005 => "service partition did not unmount",
        0x1000_0008 => "open for writing failed",
        0x1000_0009 => "short write",
        0x1000_000D => "mount folder create failed",
        0x1000_000E => "mount folder remove failed",
        0x1000_0015 => "no transfer buffer",
        0x1000_001C => "folder create failed",
        0x1000_0201 => "request refused as malformed",
        _ => "not a status this script knows",
    };
    format!("0x{s:08x} ({t})")
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Command {
    SetFilePath,
    GetFile2,
    SetFile2,
    FileDelete2,
    JiritsuMount,
}

impl Command {
    pub fn name(self) -> &'static str {
        match self {
            Command::SetFilePath => "SET_FILE_PATH",
            Command::GetFile2 => "GET_FILE2",
            Command::SetFile2 => "SET_FILE2",
            Command::FileDelete2 => "FILE_DELETE2",
            Command::JiritsuMount => "JIRITSU_MOUNT",
        }
    }

    pub fn code(self) -> u16 {
        match self {
            Command::SetFilePath => SET_FILE_PATH,
            Command::GetFile2 => GET_FILE2,
            Command::SetFile2 => SET_FILE2,
            Command::FileDelete2 => FILE_DELETE2,
            Command::JiritsuMount => JIRITSU_MOUNT,
        }
    }
}

pub fn sha256_hex(data: &[u8]) -> String {
    Sha256::digest(data)
        .iter()
        .map(|b| format!("{b:02x}"))
        .collect()
}

/// A step's library: its bytes, checked against the SHA-256 the kit pins.
#[derive(Debug, Clone)]
pub struct Library {
    bytes: Vec<u8>,
    sha256: String,
}

impl Library {
    pub fn pinned(name: &str, bytes: Vec<u8>, sha256: &str) -> Result<Self, Error> {
        let have = sha256_hex(&bytes);
        if have != sha256.to_ascii_lowercase() || bytes.is_empty() || bytes.len() > LIB_MAX {
            return Err(Error::Refused(format!(
                "{name} is not the pinned build (SHA-256 {have}, {} bytes). Nothing was sent.",
                bytes.len()
            )));
        }
        Ok(Library {
            bytes,
            sha256: have,
        })
    }

    pub fn bytes(&self) -> &[u8] {
        &self.bytes
    }

    pub fn sha256(&self) -> &str {
        &self.sha256
    }
}

/// Name an allowed packet, or refuse it. Pure: nothing is sent here.
pub fn classify(pfunc: u16, body: &[u8], lib: &Library) -> Result<Command, Error> {
    let kind = pfunc_name(pfunc);
    if body.len() < 4 {
        return Err(Error::Refused(format!(
            "service packet type 0x{pfunc:x} ({kind}) with a {}-byte body",
            body.len()
        )));
    }
    let category = u16::from_le_bytes([body[0], body[1]]);
    let code = u16::from_le_bytes([body[2], body[3]]);
    let p = &body[4..];
    let cmd = if pfunc == PFUNC_ADJUST && category == CATEGORY {
        match code {
            SET_FILE_PATH => Some(Command::SetFilePath),
            GET_FILE2 => Some(Command::GetFile2),
            SET_FILE2 => Some(Command::SetFile2),
            FILE_DELETE2 => Some(Command::FileDelete2),
            JIRITSU_MOUNT => Some(Command::JiritsuMount),
            _ => None,
        }
    } else {
        None
    };
    let Some(cmd) = cmd else {
        let extra = if pfunc == PFUNC_ADJUST && category == 0x060B {
            " This is the coprocessor debug group (NOR read/write); it is never sent."
        } else {
            ""
        };
        return Err(Error::Refused(format!(
            "service packet type 0x{pfunc:x} ({kind}), category 0x{category:x}, code 0x{code:x} is not on this test's list.{extra}"
        )));
    };
    let ok = match cmd {
        Command::SetFilePath => p.first() == Some(&0) && PATHS.contains(&&p[1..]),
        Command::GetFile2 => p == FILE_FORM,
        Command::SetFile2 => {
            p.len() == 3 + lib.bytes.len()
                && p[..3] == FILE_FORM
                && &p[3..] == lib.bytes()
                && sha256_hex(&p[3..]) == lib.sha256
        }
        Command::FileDelete2 => p == DELETE_FORM,
        Command::JiritsuMount => p == MOUNT_FORM || p == UNMOUNT_FORM,
    };
    if !ok {
        let head: String = p.iter().take(64).map(|b| format!("{b:02x}")).collect();
        return Err(Error::Refused(format!(
            "{} with a payload this test does not use: {head}",
            cmd.name()
        )));
    }
    Ok(cmd)
}

/// The session's guard. Call [`Guard::before`] for every packet before it is written and [`Guard::after`] once its
/// answer is read; [`crate::service::Service`] does both.
#[derive(Debug)]
pub struct Guard {
    lib: Library,
    path_set: Option<Vec<u8>>,
    writes: u32,
    mounted: bool,
    allow_result_delete: bool,
}

impl Guard {
    pub fn new(lib: Library) -> Self {
        Guard {
            lib,
            path_set: None,
            writes: 0,
            mounted: false,
            allow_result_delete: false,
        }
    }

    pub fn library(&self) -> &Library {
        &self.lib
    }

    /// True once this session's mount succeeded and it has not been unmounted.
    pub fn mounted(&self) -> bool {
        self.mounted
    }

    /// One delete of the result file, after its content was checked.
    pub fn allow_result_delete_once(&mut self) {
        self.allow_result_delete = true;
    }

    /// The kits' one-session rule (`one_session.py`, `point_at`): the session's one guard is pointed at the next
    /// step's library. From here on only that library is the pinned one; its write may happen once; a result delete
    /// that was allowed and not used is allowed no longer. What this session mounted stays mounted, and a path
    /// selected by the packet before stays selected, as in the kit.
    pub fn point_at(&mut self, lib: Library) {
        self.lib = lib;
        self.writes = 0;
        self.allow_result_delete = false;
    }

    /// The checks of the kit's Guard.send, in its order, up to the write. Changes state as the kit does at that point.
    pub fn before(&mut self, pfunc: u16, body: &[u8]) -> Result<Command, Error> {
        let cmd = classify(pfunc, body, &self.lib)?;
        match cmd {
            Command::JiritsuMount => {
                let form = &body[4..];
                if form == MOUNT_FORM && self.mounted {
                    return Err(Error::Refused(
                        "a second JIRITSU_MOUNT in one session".into(),
                    ));
                }
                if form == UNMOUNT_FORM && !self.mounted {
                    return Err(Error::Refused("JIRITSU_MOUNT unmount form when this session did not mount the service partition".into()));
                }
                if form == UNMOUNT_FORM {
                    self.mounted = false; // one unmount attempt, ok or not: never repeated
                }
            }
            Command::FileDelete2
                if self.path_set.as_deref() == Some(RESULT_PATH) && self.allow_result_delete =>
            {
                self.allow_result_delete = false;
            }
            Command::SetFile2 | Command::FileDelete2 => {
                if self.path_set.as_deref() != Some(LIB_PATH) {
                    return Err(Error::Refused(format!(
                        "{} when the path selected just before is not {}",
                        cmd.name(),
                        String::from_utf8_lossy(LIB_PATH)
                    )));
                }
                if cmd == Command::SetFile2 {
                    if self.writes > 0 {
                        return Err(Error::Refused("a second file write in one session".into()));
                    }
                    self.writes += 1;
                }
            }
            _ => {}
        }
        if cmd == Command::GetFile2 && self.path_set.is_none() {
            return Err(Error::Refused(
                "GET_FILE2 without a SET_FILE_PATH from this session just before it".into(),
            ));
        }
        if body.len() > SMALL_MAX && body.len() != self.lib.bytes.len() + 7 {
            return Err(Error::Refused(format!(
                "a {}-byte service packet that is not the pinned library",
                body.len()
            )));
        }
        Ok(cmd)
    }

    /// After the answer: the selected path holds only until the next packet, and a mount counts once it answered ok.
    pub fn after(&mut self, cmd: Command, body: &[u8], response: u8, answer: &[u8]) {
        self.path_set = if cmd == Command::SetFilePath && response == 0 {
            Some(body[5..].to_vec())
        } else {
            None
        };
        if cmd == Command::JiritsuMount && body[4..] == MOUNT_FORM && response == 0 {
            let status = answer
                .get(..4)
                .map(|s| u32::from_le_bytes([s[0], s[1], s[2], s[3]]));
            if status == Some(ST_OK) {
                self.mounted = true;
            }
        }
    }
}
