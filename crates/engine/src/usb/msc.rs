// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
//
// Bulk-only mass storage and the Sony-camera check follow Sony-PMCA-RE's MscDevice (ma1co, MIT).
// Sony-PMCA-RE: https://github.com/ma1co/Sony-PMCA-RE, MIT licence, Copyright (c) 2015 ma1co (the licence's text is in
// apps/desktop/src-tauri/THIRD_PARTY_LICENSES.txt).

//! The two SCSI commands the kits send in Mass Storage mode, over bulk-only transport: TEST UNIT READY and INQUIRY.

use crate::{Error, Transport};

pub const CBW_SIZE: usize = 31;
pub const CSW_SIZE: usize = 13;

/// A command block wrapper: 'USBC', tag 0, length, direction, LUN 0, command length, command padded to 16 bytes.
pub fn cbw(command: &[u8], data_len: u32, read: bool) -> Vec<u8> {
    let mut b = Vec::with_capacity(CBW_SIZE);
    b.extend_from_slice(b"USBC");
    b.extend_from_slice(&0u32.to_le_bytes());
    b.extend_from_slice(&data_len.to_le_bytes());
    b.push(if read { 0x80 } else { 0 });
    b.push(0);
    b.push(command.len() as u8);
    b.extend_from_slice(command);
    b.resize(CBW_SIZE, 0);
    b
}

fn status(t: &mut dyn Transport) -> Result<(), Error> {
    let csw = t.read(CSW_SIZE)?;
    if csw.len() != CSW_SIZE || &csw[..4] != b"USBS" {
        return Err(Error::Stopped(
            "mass storage: wrong status signature".into(),
        ));
    }
    if csw[12] != 0 {
        return Err(Error::Stopped(format!(
            "mass storage: command status {}",
            csw[12]
        )));
    }
    Ok(())
}

/// The status after a command, as PMCA-RE's driver returns it: nothing when it passed, else the sense (key, ASC,
/// ASCQ) that REQUEST SENSE gives.
pub(crate) fn status_or_sense(t: &mut dyn Transport) -> Result<Option<(u8, u8, u8)>, Error> {
    let csw = t.read(CSW_SIZE)?;
    if csw.len() != CSW_SIZE || &csw[..4] != b"USBS" {
        return Err(Error::Stopped(
            "mass storage: wrong status signature".into(),
        ));
    }
    if csw[12] == 0 {
        return Ok(None);
    }
    let sense = read_command(t, &[0x03, 0, 0, 0, 18, 0], 18)?;
    if sense.len() < 14 {
        return Err(Error::Stopped(format!(
            "mass storage: REQUEST SENSE answered {} bytes",
            sense.len()
        )));
    }
    Ok(Some((sense[2] & 0x0F, sense[12], sense[13])))
}

fn read_command(t: &mut dyn Transport, command: &[u8], size: usize) -> Result<Vec<u8>, Error> {
    t.write(&cbw(command, size as u32, true))?;
    let data = t.read(size)?;
    status(t)?;
    Ok(data)
}

fn inquiry(t: &mut dyn Transport, size: u8) -> Result<Vec<u8>, Error> {
    read_command(t, &[0x12, 0, 0, 0, size, 0], size as usize)
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Inquiry {
    pub vendor: String,
    pub product: String,
}

impl Inquiry {
    /// PMCA-RE's test: manufacturer "Sony", model "DSC" or "Camcorder".
    pub fn is_sony_camera(&self) -> bool {
        self.vendor == "Sony" && (self.product == "DSC" || self.product == "Camcorder")
    }
}

fn text(b: &[u8]) -> String {
    String::from_utf8_lossy(b)
        .trim_end_matches([' ', '\0'])
        .to_string()
}

/// TEST UNIT READY, then INQUIRY (5 bytes for the length, then the whole answer). A unit that is not ready (no card,
/// say) is not an error: as PMCA-RE does, its sense is read with REQUEST SENSE and the check goes on.
pub fn identify(t: &mut dyn Transport) -> Result<Inquiry, Error> {
    t.write(&cbw(&[0; 6], 0, false))?;
    if status(t).is_err() {
        let _ = read_command(t, &[0x03, 0, 0, 0, 18, 0], 18);
    }
    let head = inquiry(t, 5)?;
    let len = 5u8.saturating_add(
        *head
            .get(4)
            .ok_or_else(|| Error::Stopped("mass storage: short INQUIRY answer".into()))?,
    );
    let data = inquiry(t, len)?;
    if data.len() < 32 {
        return Err(Error::Stopped(format!(
            "mass storage: INQUIRY answer is {} bytes",
            data.len()
        )));
    }
    Ok(Inquiry {
        vendor: text(&data[8..16]),
        product: text(&data[16..32]),
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_command_block_is_31_bytes_as_pmca_re_packs_it() {
        let b = cbw(&[0x12, 0, 0, 0, 5, 0], 5, true);
        assert_eq!(b.len(), CBW_SIZE);
        assert_eq!(&b[..4], b"USBC");
        assert_eq!(&b[8..12], &5u32.to_le_bytes());
        assert_eq!(b[12], 0x80);
        assert_eq!(b[14], 6);
        assert_eq!(&b[15..21], &[0x12, 0, 0, 0, 5, 0]);
        assert!(b[21..].iter().all(|x| *x == 0));
    }

    #[test]
    fn only_a_sony_dsc_or_camcorder_is_a_camera() {
        let c = |v: &str, p: &str| {
            Inquiry {
                vendor: v.into(),
                product: p.into(),
            }
            .is_sony_camera()
        };
        assert!(c("Sony", "DSC") && c("Sony", "Camcorder"));
        assert!(!c("Sony", "Card Reader") && !c("Generic", "DSC"));
    }
}
