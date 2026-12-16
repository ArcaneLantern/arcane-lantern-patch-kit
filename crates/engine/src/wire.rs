// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
//
// The header layout is Sony-PMCA-RE's SenserPacketHeader (ma1co, MIT).
// Sony-PMCA-RE: https://github.com/ma1co/Sony-PMCA-RE, MIT licence, Copyright (c) 2015 ma1co (the licence's text is in
// apps/desktop/src-tauri/THIRD_PARTY_LICENSES.txt).

//! The service packet: a 12-byte little-endian header, then the body.

pub const HEADER_SIZE: usize = 12;
/// An answer comes in parts of at most this many bytes, each with its own header.
pub const PART_MAX: usize = 0x10_0000;
/// The most one read asks for.
pub const READ_MAX: usize = 0x8000;
/// Reads ask for whole USB packets.
pub const USB_PACKET: usize = 512;

pub const PFUNC_PRODUCT_INFO: u16 = 0x10;
pub const PFUNC_ADJUST: u16 = 0x40;

/// The name the kit gives each packet type.
pub fn pfunc_name(pfunc: u16) -> &'static str {
    match pfunc {
        0x10 => "product info",
        0x20 => "firmware update",
        0x30 => "microcontroller access",
        0x40 => "adjust",
        0xFF00 => "test mode",
        0xFF01 => "file control",
        0xFF02 => "sonar",
        0xFF03 => "memory dump",
        _ => "unknown",
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Header {
    pub size: u32,
    pub pfunc: u16,
    pub sequence: u16,
    pub version: u8,
    pub micon: u8,
    pub offset: u8,
    pub response: u8,
}

impl Header {
    /// The header of an outgoing packet, as the kits build it: version, micon type, offset type and response 0.
    pub fn request(size: u32, pfunc: u16, sequence: u16) -> Self {
        Header {
            size,
            pfunc,
            sequence,
            version: 0,
            micon: 0,
            offset: 0,
            response: 0,
        }
    }

    pub fn to_bytes(&self) -> [u8; HEADER_SIZE] {
        let mut b = [0u8; HEADER_SIZE];
        b[0..4].copy_from_slice(&self.size.to_le_bytes());
        b[4..6].copy_from_slice(&self.pfunc.to_le_bytes());
        b[6..8].copy_from_slice(&self.sequence.to_le_bytes());
        b[8] = self.version;
        b[9] = self.micon;
        b[10] = self.offset;
        b[11] = self.response;
        b
    }

    /// Exactly 12 bytes, or nothing.
    pub fn parse(b: &[u8]) -> Option<Self> {
        if b.len() != HEADER_SIZE {
            return None;
        }
        Some(Header {
            size: u32::from_le_bytes([b[0], b[1], b[2], b[3]]),
            pfunc: u16::from_le_bytes([b[4], b[5]]),
            sequence: u16::from_le_bytes([b[6], b[7]]),
            version: b[8],
            micon: b[9],
            offset: b[10],
            response: b[11],
        })
    }
}

/// Header and body in one buffer: the kits send a packet as one write.
pub fn packet(sequence: u16, pfunc: u16, body: &[u8]) -> Vec<u8> {
    let mut p = Vec::with_capacity(HEADER_SIZE + body.len());
    p.extend_from_slice(&Header::request(body.len() as u32, pfunc, sequence).to_bytes());
    p.extend_from_slice(body);
    p
}

/// An adjust-control body: category and command, little-endian, then the payload.
pub fn adjust_body(category: u16, code: u16, payload: &[u8]) -> Vec<u8> {
    let mut b = Vec::with_capacity(4 + payload.len());
    b.extend_from_slice(&category.to_le_bytes());
    b.extend_from_slice(&code.to_le_bytes());
    b.extend_from_slice(payload);
    b
}
