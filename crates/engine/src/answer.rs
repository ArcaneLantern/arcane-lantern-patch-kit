// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

//! Reading one service answer, as the kits' own reader does.
//!
//! PMCA-RE's reader reads 512 bytes after every 32 KB and throws them away. On Windows this camera sends no padding
//! there, so that reader drops real data and fails after the first megabyte. What the camera sends: a 12-byte header
//! as its own short transfer, then that part's data, at most 1 MB per part, then the next header. Every read here asks
//! for whole USB packets and never for more than the part still owes, so a read cannot swallow the next header.

use crate::wire::{Header, HEADER_SIZE, PART_MAX, READ_MAX, USB_PACKET};
use crate::{Error, Transport};

fn read_header(t: &mut dyn Transport) -> Result<Header, Error> {
    let mut raw = Vec::new();
    for _ in 0..4 {
        raw = t.read(HEADER_SIZE)?; // tolerate empty reads (zero-length packets)
        if !raw.is_empty() {
            break;
        }
    }
    Header::parse(&raw).ok_or_else(|| {
        Error::Stopped(format!(
            "service answer header is {} bytes, expected {}",
            raw.len(),
            HEADER_SIZE
        ))
    })
}

/// One answer: (response code of its last header, data).
pub fn read_answer(t: &mut dyn Transport, sequence: u16) -> Result<(u8, Vec<u8>), Error> {
    let mut out: Vec<u8> = Vec::new();
    let mut total: Option<usize> = None;
    loop {
        let h = read_header(t)?;
        if h.sequence != sequence {
            return Err(Error::Stopped(format!(
                "service answer has sequence {}, expected {}",
                h.sequence, sequence
            )));
        }
        let total = *total.get_or_insert(h.size as usize);
        let part = (total - out.len()).min(PART_MAX);
        let mut got = 0usize;
        let mut empty = 0u32;
        while got < part {
            let want = (part - got).min(READ_MAX);
            let chunk = t.read(want.div_ceil(USB_PACKET) * USB_PACKET)?;
            if chunk.is_empty() {
                empty += 1;
                if empty > 4 {
                    return Err(Error::Stopped(format!(
                        "service answer stalled at {} of {} bytes",
                        out.len() + got,
                        total
                    )));
                }
                continue;
            }
            if chunk.len() > want {
                return Err(Error::Stopped(format!(
                    "service answer overran its part by {} bytes",
                    chunk.len() - want
                )));
            }
            empty = 0;
            out.extend_from_slice(&chunk);
            got += chunk.len();
        }
        if out.len() >= total {
            return Ok((h.response, out));
        }
    }
}
