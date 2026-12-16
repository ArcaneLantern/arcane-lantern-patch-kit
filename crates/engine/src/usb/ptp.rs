// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

//! The model and firmware in PC Remote (PTP) mode: the standard GetDeviceInfo request (ISO 15740, operation 0x1001).
//! It asks; it changes nothing. It needs no session, so none is opened.
//!
//! On the A7 IV this answered model "ILCE-7M4" and device version "6.02" (the map's camera test CT1, 2026-11-13).
//!
//! The device info ends with the camera's serial number. It is not read: parsing stops after the device version.
//! On Windows the camera in this mode belongs to Windows' own camera driver; [`super::wpd`] asks Windows instead.

use crate::{Error, Transport};

pub const OP_GET_DEVICE_INFO: u16 = 0x1001;
pub const RC_OK: u16 = 0x2001;
pub const CONTAINER_COMMAND: u16 = 1;
pub const CONTAINER_DATA: u16 = 2;
pub const CONTAINER_RESPONSE: u16 = 3;
/// The container header: length (u32), type (u16), code (u16), transaction id (u32).
pub const HEADER: usize = 12;
/// The largest device info accepted (the A7 IV's is about 2 KB).
pub const MAX_INFO: usize = 0x10000;

/// The one request this module sends: GetDeviceInfo, transaction 0, no parameters.
pub fn command() -> Vec<u8> {
    let mut c = Vec::with_capacity(HEADER);
    c.extend_from_slice(&(HEADER as u32).to_le_bytes());
    c.extend_from_slice(&CONTAINER_COMMAND.to_le_bytes());
    c.extend_from_slice(&OP_GET_DEVICE_INFO.to_le_bytes());
    c.extend_from_slice(&0u32.to_le_bytes());
    c
}

/// What the camera says about itself. No serial number.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct DeviceInfo {
    pub manufacturer: String,
    pub model: String,
    /// The firmware version, for example "6.02".
    pub version: String,
    pub vendor_extension_id: u32,
    pub vendor_extension: String,
}

struct Reader<'a> {
    d: &'a [u8],
    at: usize,
}

impl Reader<'_> {
    fn take(&mut self, n: usize, what: &str) -> Result<&[u8], Error> {
        let end = self
            .at
            .checked_add(n)
            .filter(|e| *e <= self.d.len())
            .ok_or_else(|| Error::Stopped(format!("the device info is too short for {what}")))?;
        let s = &self.d[self.at..end];
        self.at = end;
        Ok(s)
    }
    fn u16(&mut self, what: &str) -> Result<u16, Error> {
        let b = self.take(2, what)?;
        Ok(u16::from_le_bytes([b[0], b[1]]))
    }
    fn u32(&mut self, what: &str) -> Result<u32, Error> {
        let b = self.take(4, what)?;
        Ok(u32::from_le_bytes([b[0], b[1], b[2], b[3]]))
    }
    /// A PTP string: the number of UTF-16 units with the closing zero (0 = empty), then the units.
    fn string(&mut self, what: &str) -> Result<String, Error> {
        let n = self.take(1, what)?[0] as usize;
        let b = self.take(n * 2, what)?;
        let units: Vec<u16> = b
            .chunks_exact(2)
            .map(|c| u16::from_le_bytes([c[0], c[1]]))
            .take_while(|u| *u != 0)
            .collect();
        Ok(String::from_utf16_lossy(&units))
    }
    fn skip_array(&mut self, what: &str) -> Result<(), Error> {
        let n = self.u32(what)? as usize;
        self.take(
            n.checked_mul(2)
                .ok_or_else(|| Error::Stopped(format!("{what}: too long")))?,
            what,
        )?;
        Ok(())
    }
}

/// The device info dataset, up to the device version.
pub fn parse_device_info(d: &[u8]) -> Result<DeviceInfo, Error> {
    let mut r = Reader { d, at: 0 };
    r.u16("the standard version")?;
    let vendor_extension_id = r.u32("the vendor extension id")?;
    r.u16("the vendor extension version")?;
    let vendor_extension = r.string("the vendor extension")?;
    r.u16("the functional mode")?;
    for what in [
        "the operations",
        "the events",
        "the properties",
        "the capture formats",
        "the image formats",
    ] {
        r.skip_array(what)?;
    }
    let manufacturer = r.string("the manufacturer")?;
    let model = r.string("the model")?;
    let version = r.string("the device version")?;
    if model.is_empty() {
        return Err(Error::Stopped("the camera gave an empty model name".into()));
    }
    Ok(DeviceInfo {
        manufacturer,
        model,
        version,
        vendor_extension_id,
        vendor_extension,
    })
}

fn header(b: &[u8]) -> Result<(usize, u16, u16), Error> {
    if b.len() < HEADER {
        return Err(Error::Stopped(format!("a {}-byte PTP container", b.len())));
    }
    Ok((
        u32::from_le_bytes([b[0], b[1], b[2], b[3]]) as usize,
        u16::from_le_bytes([b[4], b[5]]),
        u16::from_le_bytes([b[6], b[7]]),
    ))
}

/// GetDeviceInfo on a camera in PC Remote mode: the request, the data (read until its length is complete), the
/// response. Returns what it found and a log.
pub fn device_info(t: &mut dyn Transport) -> Result<(DeviceInfo, Vec<String>), Error> {
    let mut log = Vec::new();
    t.write(&command())?;
    log.push("GetDeviceInfo sent (PTP 0x1001)".into());
    let mut data = t.read(MAX_INFO)?;
    let (len, kind, code) = header(&data)?;
    if kind == CONTAINER_RESPONSE {
        return Err(Error::Camera(format!(
            "the camera answered GetDeviceInfo with 0x{code:04x} and no data"
        )));
    }
    if kind != CONTAINER_DATA || code != OP_GET_DEVICE_INFO || !(HEADER..=MAX_INFO).contains(&len) {
        return Err(Error::Stopped(format!(
            "an unexpected PTP container (type {kind}, code 0x{code:04x}, {len} bytes)"
        )));
    }
    while data.len() < len {
        let more = t.read(MAX_INFO)?;
        if more.is_empty() {
            return Err(Error::Stopped(format!(
                "the device info stopped at {} of {len} bytes",
                data.len()
            )));
        }
        data.extend_from_slice(&more);
    }
    if data.len() > len {
        return Err(Error::Stopped(format!(
            "the device info is {} bytes, the camera said {len}",
            data.len()
        )));
    }
    let info = parse_device_info(&data[HEADER..])?;
    // The response; a zero-length packet may come first when the data filled its last USB packet.
    let mut resp = t.read(HEADER)?;
    if resp.is_empty() {
        resp = t.read(HEADER)?;
    }
    let (_, kind, code) = header(&resp)?;
    if kind != CONTAINER_RESPONSE || code != RC_OK {
        return Err(Error::Camera(format!(
            "the camera ended GetDeviceInfo with type {kind}, code 0x{code:04x}"
        )));
    }
    log.push(format!(
        "Device info: {} {}, version {} (vendor extension 0x{:x} {})",
        info.manufacturer,
        info.model,
        info.version,
        info.vendor_extension_id,
        info.vendor_extension
    ));
    Ok((info, log))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_request_is_twelve_bytes_with_no_session() {
        assert_eq!(command(), [12, 0, 0, 0, 1, 0, 0x01, 0x10, 0, 0, 0, 0]);
    }
}
