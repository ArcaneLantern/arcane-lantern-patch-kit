// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

use std::fmt;

/// Why something stopped. The text is the kit's own wording where the kit has one.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Error {
    /// The USB layer failed (cable, camera gone, timeout).
    Transport(String),
    /// The guard refused a packet before anything was written.
    Refused(String),
    /// The camera's answer was not what the protocol allows; the session stops.
    Stopped(String),
    /// The camera answered with an error code.
    Camera(String),
}

impl Error {
    pub fn text(&self) -> &str {
        match self {
            Error::Transport(t) | Error::Refused(t) | Error::Stopped(t) | Error::Camera(t) => t,
        }
    }
}

impl fmt::Display for Error {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        let kind = match self {
            Error::Transport(_) => "USB",
            Error::Refused(_) => "refused",
            Error::Stopped(_) => "stopped",
            Error::Camera(_) => "camera",
        };
        write!(f, "{kind}: {}", self.text())
    }
}

impl std::error::Error for Error {}
