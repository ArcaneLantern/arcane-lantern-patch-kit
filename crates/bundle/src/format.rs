// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

//! The format's numbers, as `loader/core/alb_format.h` and `loader/tools/alb.py` have them. A test reads the header and
//! the Python tool and compares every one (tests/reference.rs).

pub const BLOCK: usize = 4096;
pub const MAJOR: u16 = 1;
pub const MINOR: u16 = 0;
pub const MAX_FILE: usize = 16 * 1024 * 1024;
pub const MAX_INDEX: u32 = 256 * 1024;
pub const MAX_TARGETS: u32 = 16;
pub const MAX_MODULES: u32 = 64;
pub const MAX_WS: u32 = 1024;
pub const MAX_NAMES: u32 = 64;
pub const MAX_OPS: u32 = 65536;
pub const MAX_SITE: u32 = 4096;
pub const MAX_WAIT_MS: u32 = 1000;
pub const MAX_STEPS: u32 = 4;
pub const REGS: u32 = 8;
pub const MAX_WHEN: u32 = 64;
pub const MAX_CHOICE: u32 = 255;
pub const MAX_CHECK: u32 = 256;

pub const MAGIC: [u8; 8] = [0x89, 0x41, 0x4C, 0x42, 0x0D, 0x0A, 0x1A, 0x0A];

/// The format tag: part of everything a key signs or is named by in this format (domain separation). The same 32 bytes
/// as `ALB_FORMAT_TAG` in alb_format.h and `FORMAT_TAG` in alb.py. A bundle signed over another tag is not this format's.
pub const FORMAT_TAG: [u8; 32] = [
    0x32, 0xd5, 0xe7, 0x74, 0xa2, 0xd8, 0xcf, 0x09, 0x3c, 0x64, 0xcc, 0x8c, 0xba, 0xc7, 0x7c, 0x75,
    0x4e, 0x9f, 0x4f, 0x3a, 0x4d, 0x19, 0x75, 0x26, 0x4f, 0x19, 0x34, 0xa4, 0x16, 0x55, 0xb0, 0xb1,
];

// Sizes of the parts: the header's used bytes, the index head, a target row and its used bytes, a module row and its
// used bytes, a write-set row, a file name, a section's head and its used bytes, a record's head.
pub const H_USED: usize = 120;
pub const I_HEAD: usize = 32;
pub const T_SIZE: usize = 96;
pub const T_USED: usize = 60;
pub const M_SIZE: usize = 160;
pub const M_USED: usize = 96;
pub const W_SIZE: usize = 24;
pub const N_SIZE: usize = 32;
pub const S_HEAD: usize = 64;
pub const S_USED: usize = 20;
pub const O_HEAD: usize = 32;

pub const NONE: u32 = 0xFFFF_FFFF;
pub const FLAG_DISABLED: u32 = 1;
/// A try-out bundle (core API 3): only the RAM-only gate applies it; an installed gate answers TRY.
pub const FLAG_TRY: u32 = 2;

pub const CLASS_DATA: u8 = 0;
pub const CLASS_CODE: u8 = 1;
pub const CLASSES: [(&str, u8); 2] = [("data", CLASS_DATA), ("code", CLASS_CODE)];
pub const KINDS: [(&str, u8); 4] = [
    ("patchset", 0),
    ("vcd-code", 1),
    ("app-code", 2),
    ("data", 3),
];
pub const WHEN: [(&str, u16); 2] = [("session", 1), ("wake", 2)];

pub const SPACE_APP: u32 = 1;
pub const SPACE_AVCAM: u32 = 2;
pub const SPACE_VCD: u32 = 3;
pub const SPACE_CP: u32 = 4;
pub const SPACES: [(&str, u32); 4] = [
    ("app", SPACE_APP),
    ("avcam", SPACE_AVCAM),
    ("vcd", SPACE_VCD),
    ("cp", SPACE_CP),
];

pub const OP_GUARD: u16 = 1;
pub const OP_RESOLVE: u16 = 2;
pub const OP_WRITE: u16 = 3;
pub const OP_LOAD: u16 = 4;
pub const OP_WAIT: u16 = 5;
pub const OP_PTR: u16 = 6;
pub const OP_TREE: u16 = 7;
pub const OP_WHEN: u16 = 8;
pub const OP_CHECK: u16 = 9;
pub const OPS: [(&str, u16); 9] = [
    ("guard", OP_GUARD),
    ("resolve", OP_RESOLVE),
    ("write", OP_WRITE),
    ("load", OP_LOAD),
    ("wait", OP_WAIT),
    ("ptr", OP_PTR),
    ("tree", OP_TREE),
    ("when", OP_WHEN),
    ("check", OP_CHECK),
];
/// Checks compiled into the loader (core API 4): a `check` record names one and gives it data only.
pub const CHECKS: [(&str, u32); 1] = [("dmm_units_free", 1)];

pub const OPF_REL: u32 = 1;
pub const OPF_CHECK: u32 = 2;
/// A `tree` record's write covers this many bytes at its address (the container's root).
pub const TREE_ROOT: u64 = 0x18;

/// What the check can say, by number: 0 is "sound, and for this camera"; every other one is "no file" to the loader.
pub const REASONS: [&str; 28] = [
    "OK",
    "SHORT",
    "MAGIC",
    "VERSION",
    "HEADER",
    "SIZE",
    "PADDING",
    "KEY",
    "SIGNATURE",
    "INDEX_HASH",
    "INDEX_LAYOUT",
    "LIMIT",
    "TEXT",
    "TARGET",
    "MODULE",
    "WRITESET",
    "SECTION_PLACE",
    "NO_TARGET",
    "CORE_API",
    "DISABLED",
    "SECTION_HASH",
    "SECTION",
    "OP",
    "OP_SPACE",
    "OP_OUTSIDE",
    "POLICY",
    "CHOICE",
    "TRY",
];

/// The characters a model, a firmware, a module name and a file name may hold.
pub fn text_ok(b: u8) -> bool {
    b.is_ascii_alphanumeric() || matches!(b, b'.' | b'_' | b'-')
}

pub fn up(v: usize, a: usize) -> usize {
    v.div_ceil(a) * a
}

pub(crate) fn lookup<T: Copy>(table: &[(&str, T)], name: &str) -> Option<T> {
    table.iter().find(|(n, _)| *n == name).map(|(_, v)| *v)
}

pub(crate) fn name_of<T: Copy + PartialEq>(
    table: &[(&'static str, T)],
    value: T,
) -> Option<&'static str> {
    table.iter().find(|(_, v)| *v == value).map(|(n, _)| *n)
}
