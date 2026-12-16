// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
//
// The service protocol here follows Sony-PMCA-RE by ma1co (https://github.com/ma1co/Sony-PMCA-RE, MIT licence,
// Copyright (c) 2015 ma1co), as the Arcane Lantern kits use it, with the kits' own answer reader and guard.

//! The Patch Kit engine: talks to a camera in its USB service mode, the way the Arcane Lantern kits do.
//!
//! Every part works over [`Transport`], and [`sim::SimCamera`] stands in for a camera. Each part is checked against
//! vectors made by running the A7 IV kit's own Python code (`tests/vectors`), so the bytes this engine sends are the
//! kit's bytes.
//!
//! - [`wire`]: the 12-byte packet header and packets.
//! - [`answer`]: reading one answer, as the kit's reader does (not PMCA-RE's, which drifts on Windows).
//! - [`guard`]: the allow-list. Only listed packets leave, and the library only once, only onto its path.
//! - [`service`]: a service session: the five commands a step uses.
//! - [`auth`]: the login that opens service mode. The keys come from a [`auth::KeySource`]; none are built in.
//! - [`step`]: one helper library run the kits' way: checks, write and load, delete, result.
//! - [`plan`]: several steps in one session (the kits' one-session run), and the fetch of a report a worker left.
//! - [`keys`]: the login keys, read at run time from Sony-PMCA-RE's constants.py (none are built in).
//! - `usb` (feature `usb`, on by default): real USB, both through WinUSB / IOKit / usbfs and through a libusb-win32
//!   driver that Zadig installed, and on Windows the driver install that replaces Zadig.

pub mod answer;
pub mod auth;
pub mod error;
pub mod guard;
pub mod keys;
pub mod plan;
pub mod service;
pub mod sha1sony;
pub mod sim;
pub mod step;
pub mod transport;
#[cfg(feature = "usb")]
pub mod usb;
pub mod wire;

pub use error::Error;
pub use transport::Transport;

/// The engine's version.
pub const VERSION: &str = env!("CARGO_PKG_VERSION");
/// This build of the engine.
pub const BUILD_ID: &str = "82f365e39b7735134794b8a4d98a25d2";
