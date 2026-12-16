// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

//! A service session: every packet goes through the guard, then out as one write, then its answer is read.

use crate::answer::read_answer;
use crate::guard::{self, status_text, Command, Guard};
use crate::wire::{adjust_body, packet, PFUNC_ADJUST};
use crate::{Error, Transport};

/// One packet that left, for the session's log.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Sent {
    pub command: &'static str,
    pub sequence: u16,
    pub bytes: usize,
    pub response: u8,
}

pub struct Service<'t> {
    t: &'t mut dyn Transport,
    sequence: u16,
    guard: Guard,
    log: Vec<Sent>,
}

impl<'t> Service<'t> {
    /// After a successful login ([`crate::auth::authenticate`]). Sequences start at 1.
    pub fn new(t: &'t mut dyn Transport, guard: Guard) -> Self {
        Service {
            t,
            sequence: 1,
            guard,
            log: Vec::new(),
        }
    }

    pub fn guard(&self) -> &Guard {
        &self.guard
    }

    pub fn guard_mut(&mut self) -> &mut Guard {
        &mut self.guard
    }

    pub fn sequence(&self) -> u16 {
        self.sequence
    }

    pub fn log(&self) -> &[Sent] {
        &self.log
    }

    /// One packet: the guard first (it raises before any write), one write, its answer.
    pub fn send(&mut self, pfunc: u16, body: &[u8]) -> Result<(u8, Vec<u8>), Error> {
        let cmd = self.guard.before(pfunc, body)?;
        self.t.write(&packet(self.sequence, pfunc, body))?;
        let (response, data) = read_answer(self.t, self.sequence)?;
        self.log.push(Sent {
            command: cmd.name(),
            sequence: self.sequence,
            bytes: body.len(),
            response,
        });
        self.sequence = self
            .sequence
            .checked_add(1)
            .ok_or_else(|| Error::Stopped("the session ran out of sequence numbers".into()))?;
        self.guard.after(cmd, body, response, &data);
        Ok((response, data))
    }

    /// One adjust command in group 0x1001: (status, data after the status). No status when the answer is shorter
    /// than four bytes.
    pub fn command(&mut self, code: u16, payload: &[u8]) -> Result<(Option<u32>, Vec<u8>), Error> {
        let (response, data) =
            self.send(PFUNC_ADJUST, &adjust_body(guard::CATEGORY, code, payload))?;
        if response != 0 {
            return Err(Error::Camera(format!(
                "Senser adjust control error {response}"
            )));
        }
        if data.len() < 4 {
            return Ok((None, Vec::new()));
        }
        Ok((
            Some(u32::from_le_bytes([data[0], data[1], data[2], data[3]])),
            data[4..].to_vec(),
        ))
    }

    /// Select a path for the next command. A status other than ok stops.
    pub fn select(&mut self, path: &[u8]) -> Result<(), Error> {
        let mut p = vec![0u8];
        p.extend_from_slice(path);
        let (status, _) = self.command(Command::SetFilePath.code(), &p)?;
        if !matches!(status, None | Some(guard::ST_OK)) {
            return Err(Error::Stopped(format!(
                "selecting {}: status {}",
                String::from_utf8_lossy(path),
                status_text(status)
            )));
        }
        Ok(())
    }

    /// Read the selected file: (status, content).
    pub fn read_selected(&mut self) -> Result<(Option<u32>, Vec<u8>), Error> {
        self.command(guard::GET_FILE2, &guard::FILE_FORM)
    }

    /// Write the pinned library onto the selected path (the guard insists it is the library path).
    pub fn write_library(&mut self) -> Result<Option<u32>, Error> {
        let mut p = guard::FILE_FORM.to_vec();
        p.extend_from_slice(self.guard.library().bytes());
        Ok(self.command(guard::SET_FILE2, &p)?.0)
    }

    /// Delete the selected file.
    pub fn delete_selected(&mut self) -> Result<Option<u32>, Error> {
        Ok(self.command(guard::FILE_DELETE2, &guard::DELETE_FORM)?.0)
    }

    pub fn mount(&mut self) -> Result<Option<u32>, Error> {
        Ok(self.command(guard::JIRITSU_MOUNT, &guard::MOUNT_FORM)?.0)
    }

    pub fn unmount(&mut self) -> Result<Option<u32>, Error> {
        Ok(self.command(guard::JIRITSU_MOUNT, &guard::UNMOUNT_FORM)?.0)
    }

    /// Select and read a file; if the service partition is not mounted (0x10000004), mount once and read again,
    /// as the kit does for the first read of a session.
    pub fn read_file_mounting(&mut self, path: &[u8]) -> Result<Option<Vec<u8>>, Error> {
        self.select(path)?;
        let (status, data) = self.read_selected()?;
        match status {
            Some(guard::ST_NO_MOUNT) => {
                let st = self.mount()?;
                if st != Some(guard::ST_OK) {
                    return Err(Error::Stopped(format!(
                        "JIRITSU_MOUNT (mount): status {}; nothing else is sent",
                        status_text(st)
                    )));
                }
                self.read_file(path)
            }
            Some(guard::ST_OK) => Ok(Some(data)),
            Some(guard::ST_NO_FILE) => Ok(None),
            _ => Err(Error::Stopped(format!(
                "reading {}: status {}",
                String::from_utf8_lossy(path),
                status_text(status)
            ))),
        }
    }

    /// Select and read a file: its content, or nothing if the camera says it is not there.
    pub fn read_file(&mut self, path: &[u8]) -> Result<Option<Vec<u8>>, Error> {
        self.select(path)?;
        let (status, data) = self.read_selected()?;
        match status {
            Some(guard::ST_OK) => Ok(Some(data)),
            Some(guard::ST_NO_FILE) => Ok(None),
            _ => Err(Error::Stopped(format!(
                "reading {}: status {}",
                String::from_utf8_lossy(path),
                status_text(status)
            ))),
        }
    }

    /// Unmount what this session mounted. Never fails: the session's own result is what matters.
    pub fn release(&mut self) -> Option<Result<Option<u32>, Error>> {
        if !self.guard.mounted() {
            return None;
        }
        Some(self.unmount())
    }
}
