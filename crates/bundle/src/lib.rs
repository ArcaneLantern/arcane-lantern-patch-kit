// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

//! The card file `ALANTERN.BIN` (format ALB1) of the start-up loader: made, signed, read and checked.
//!
//! This is the loader's own tool, `loader/tools/alb.py`, again in Rust, so the app can make a card with no Python on
//! the computer. It is held to that tool byte for byte: `tests/vectors` is made by running it, and the tests here build
//! the same sources to the same bytes, read them to the same account and give the same answer to every damaged file.
//! The loader's own test sets that tool against the camera-side check (`loader/core/alb.c`), so the three agree.
//!
//! - [`format`]: the format's numbers (as `loader/core/alb_format.h`).
//! - [`key`]: the card key (Ed25519, RFC 8032), the key's 8-byte name, and the key field of the loader's libraries.
//! - [`mod@build`]: a source (JSON) and a secret seed to the file's bytes.
//! - [`mod@inspect`]: what a file holds, for looking at.
//! - [`mod@check`]: what a loader will say of a file, before anyone walks to the camera.
//!
//! Nothing here talks to a camera or to the network. A secret seed is handed in by the caller and is never written,
//! logged or kept by this crate.

pub mod build;
pub mod check;
pub mod format;
pub mod inspect;
pub mod key;

pub use build::build;
pub use check::{check, Policy};
pub use inspect::inspect;

use std::fmt;

/// The crate's version.
pub const VERSION: &str = env!("CARGO_PKG_VERSION");
/// This build of the crate.
pub const BUILD_ID: &str = "5140ca8c862b7ee09b9d47afe4c32904";

/// Why something could not be done. Nothing here is the camera's answer: that is [`check()`]'s number.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Error {
    /// The source does not describe a bundle.
    Source(String),
    /// A key, or a library's key field.
    Key(String),
    /// A file too short or too broken to read.
    Read(String),
}

impl Error {
    pub fn text(&self) -> &str {
        match self {
            Error::Source(t) | Error::Key(t) | Error::Read(t) => t,
        }
    }
}

impl fmt::Display for Error {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        let kind = match self {
            Error::Source(_) => "source",
            Error::Key(_) => "key",
            Error::Read(_) => "file",
        };
        write!(f, "{kind}: {}", self.text())
    }
}

impl std::error::Error for Error {}

impl Policy {
    /// A policy from the JSON `loader/tools/alb.py check --policy` reads:
    /// `{"model", "firmware", "core_api", "windows": [[space name, base, len], ...], "app_files": [...], "try_ok": 0 or 1}`.
    pub fn from_json(v: &serde_json::Value) -> Result<Policy, Error> {
        let bad = |t: &str| Error::Source(format!("policy: {t}"));
        let text = |key: &str| {
            v.get(key)
                .and_then(serde_json::Value::as_str)
                .map(str::to_string)
                .ok_or_else(|| bad(&format!("\"{key}\" must be text")))
        };
        let number = |x: &serde_json::Value, what: &str| -> Result<u64, Error> {
            let n = build::num(x)?;
            u64::try_from(n).map_err(|_| bad(&format!("{what} does not fit")))
        };
        let mut windows = Vec::new();
        for w in v
            .get("windows")
            .and_then(serde_json::Value::as_array)
            .ok_or_else(|| bad("\"windows\" must be a list"))?
        {
            let row = w
                .as_array()
                .filter(|r| r.len() == 3)
                .ok_or_else(|| bad("a window is [space, base, len]"))?;
            let space = row[0]
                .as_str()
                .and_then(|s| format::lookup(&format::SPACES, s))
                .ok_or_else(|| bad("a window's space is app, avcam, vcd or cp"))?;
            windows.push((
                space,
                number(&row[1], "a window's base")?,
                number(&row[2], "a window's length")?,
            ));
        }
        let mut app_files = Vec::new();
        for a in v
            .get("app_files")
            .and_then(serde_json::Value::as_array)
            .ok_or_else(|| bad("\"app_files\" must be a list"))?
        {
            app_files.push(
                a.as_str()
                    .ok_or_else(|| bad("a file name must be text"))?
                    .to_string(),
            );
        }
        let core_api = v.get("core_api").ok_or_else(|| bad("no \"core_api\""))?;
        let try_ok = match v.get("try_ok") {
            None | Some(serde_json::Value::Null) => false,
            Some(serde_json::Value::Bool(b)) => *b,
            Some(x) => number(x, "try_ok")? != 0,
        };
        Ok(Policy {
            model: text("model")?,
            firmware: text("firmware")?,
            core_api: u32::try_from(number(core_api, "core_api")?)
                .map_err(|_| bad("core_api does not fit"))?,
            windows,
            app_files,
            try_ok,
        })
    }
}
