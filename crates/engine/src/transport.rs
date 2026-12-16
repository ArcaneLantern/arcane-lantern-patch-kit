// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

use crate::Error;

/// The USB layer under the protocol: one bulk endpoint each way, and vendor requests.
///
/// A USB implementation claims the interface (and on Linux detaches the kernel's driver) when it opens; the
/// protocol never asks for that. The simulated camera ([`crate::sim::SimCamera`]) implements this too.
pub trait Transport {
    /// One bulk write.
    fn write(&mut self, data: &[u8]) -> Result<(), Error>;
    /// One bulk read of at most `max_len` bytes. An empty result is a zero-length packet, not an error.
    fn read(&mut self, max_len: usize) -> Result<Vec<u8>, Error>;
    /// A vendor request with no data stage, host to device.
    fn vendor_out(&mut self, request: u8, value: u16, index: u16) -> Result<(), Error>;
    /// The USB product id (the login differs between 0x0336 and 0x02A9).
    fn product_id(&self) -> u16;
}

/// The only two vendor requests the kits send: start and stop of the service login.
pub fn vendor_request_allowed(request: u8, value: u16, index: u16) -> bool {
    (request, value, index) == crate::auth::START || (request, value, index) == crate::auth::STOP
}
