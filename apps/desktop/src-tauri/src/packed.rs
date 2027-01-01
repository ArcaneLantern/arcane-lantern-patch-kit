// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

//! The files the app sends to a camera, as they lie in the app: `<name>.packed`, 16 bytes of our own and then the file.
//!
//! They are programs for the camera's processor. A tool that makes an installer may take them for programs of the
//! computer: the one behind Linux's AppImage wrote its own search path into every library it found, and the app then
//! refused them all (0.3.1 and the 0.3.2 test builds). With these 16 bytes in front they are no program to anybody but
//! this app. `scripts/camera_files.py pack` puts them there, and reads `HEADER` from this file.
//!
//! This is no check of the file: who reads one compares its size and SHA-256 with the list of what was built.

use std::io::{Error, ErrorKind, Result};
use std::path::Path;

const HEADER: u128 = 0x669587fb1f06d988bec4dc5cbdbf8b3f;

/// The file `name` of `folder`, without the 16 bytes.
pub fn read(folder: &Path, name: &str) -> Result<Vec<u8>> {
    let bytes = std::fs::read(folder.join(format!("{name}.packed")))?;
    bytes
        .strip_prefix(&HEADER.to_be_bytes())
        .map(<[u8]>::to_vec)
        .ok_or_else(|| Error::new(ErrorKind::InvalidData, "it is not packed as this app packs"))
}

/// Puts a file there as `camera_files.py` does, for the tests.
#[cfg(test)]
pub fn write(folder: &Path, name: &str, bytes: &[u8]) {
    let all = [&HEADER.to_be_bytes(), bytes].concat();
    std::fs::write(folder.join(format!("{name}.packed")), all).unwrap();
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_packed_file_comes_back_whole_and_another_one_does_not() {
        let dir = std::env::temp_dir().join(format!("al-packed-test-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        for bytes in [&b"\x7fELF and more"[..], b"", &HEADER.to_be_bytes()] {
            write(&dir, "a.so", bytes);
            assert_eq!(read(&dir, "a.so").unwrap(), bytes);
        }
        // the file as it was built, a header cut short, and no file
        for bytes in [&b"\x7fELF, sixteen bytes and more"[..], &[0x66, 0x95], b""] {
            std::fs::write(dir.join("a.so.packed"), bytes).unwrap();
            assert_eq!(
                read(&dir, "a.so").unwrap_err().kind(),
                ErrorKind::InvalidData
            );
        }
        assert_eq!(read(&dir, "b.so").unwrap_err().kind(), ErrorKind::NotFound);
        std::fs::remove_dir_all(&dir).unwrap();
    }
}
