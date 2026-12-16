// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

// Sony-PMCA-RE: https://github.com/ma1co/Sony-PMCA-RE, MIT licence, Copyright (c) 2015 ma1co (the licence's text is in
// apps/desktop/src-tauri/THIRD_PARTY_LICENSES.txt).

//! Login keys read at run time from Sony-PMCA-RE's `pmca/usb/constants.py` (ma1co, MIT), which every Arcane Lantern
//! kit carries under `windows/tools/third_party/sony-pmca-re/`. No key is part of this crate: the user points to the
//! file, and only the two lists `senserKeysSha1` and `senserKeysSha256` are read from it.

use crate::auth::KeySource;
use crate::Error;
use std::path::Path;

#[derive(Clone)]
pub struct PmcaKeys {
    sha1: Vec<Vec<u8>>,
    sha256: Vec<Vec<u8>>,
}

impl std::fmt::Debug for PmcaKeys {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(
            f,
            "PmcaKeys({} + {} keys, values not shown)",
            self.sha1.len(),
            self.sha256.len()
        )
    }
}

/// The bytes of one Python bytes literal's body (between the quotes): `\xNN`, `\\`, `\'`, `\"`, `\n`, `\r`, `\t`,
/// `\0`, and plain ASCII. A backslash-newline (a continued line) adds nothing.
fn unescape(body: &str) -> Result<Vec<u8>, String> {
    let b = body.as_bytes();
    let mut out = Vec::with_capacity(b.len() / 4);
    let mut i = 0;
    while i < b.len() {
        if b[i] != b'\\' {
            out.push(b[i]);
            i += 1;
            continue;
        }
        let c = *b.get(i + 1).ok_or("a lone backslash at the end")?;
        i += 2;
        match c {
            b'x' => {
                let h = body.get(i..i + 2).ok_or("a short \\x escape")?;
                out.push(u8::from_str_radix(h, 16).map_err(|_| "a bad \\x escape")?);
                i += 2;
            }
            b'\\' | b'\'' | b'"' => out.push(c),
            b'n' => out.push(b'\n'),
            b'r' => out.push(b'\r'),
            b't' => out.push(b'\t'),
            b'0' => out.push(0),
            b'\n' => {}
            b'\r' if b.get(i) == Some(&b'\n') => i += 1,
            _ => {
                return Err(format!(
                    "an escape \\{} this reader does not take",
                    c as char
                ))
            }
        }
    }
    Ok(out)
}

/// The bytes literals of the list assigned to `name` (`name = [ b'...', b'...' ]`).
fn list(text: &str, name: &str) -> Result<Vec<Vec<u8>>, String> {
    let start = text
        .find(&format!("{name} = ["))
        .ok_or_else(|| format!("{name} is not in the file"))?;
    let rest = &text[start..];
    let open = rest.find('[').unwrap() + 1;
    let mut items = Vec::new();
    let mut s = &rest[open..];
    loop {
        s = s.trim_start_matches([' ', '\t', '\r', '\n', ',']);
        if s.starts_with(']') {
            break;
        }
        let quote = if s.starts_with("b'") {
            '\''
        } else if s.starts_with("b\"") {
            '"'
        } else {
            return Err(format!("{name}: an item that is not a bytes literal"));
        };
        let body_start = 2;
        let mut j = body_start;
        let bytes = s.as_bytes();
        while j < bytes.len() && bytes[j] as char != quote {
            j += if bytes[j] == b'\\' { 2 } else { 1 };
        }
        if j >= bytes.len() {
            return Err(format!("{name}: an unclosed bytes literal"));
        }
        items.push(unescape(&s[body_start..j]).map_err(|e| format!("{name}: {e}"))?);
        s = &s[j + 1..];
    }
    Ok(items)
}

impl PmcaKeys {
    /// Read the keys from the text of PMCA-RE's constants.py: three keys of each kind, each 512 bytes, or nothing.
    pub fn from_text(text: &str) -> Result<Self, Error> {
        let bad = |e: String| Error::Refused(format!("PMCA-RE constants.py: {e}"));
        let sha1 = list(text, "senserKeysSha1").map_err(bad)?;
        let sha256 = list(text, "senserKeysSha256").map_err(bad)?;
        for (name, l) in [("senserKeysSha1", &sha1), ("senserKeysSha256", &sha256)] {
            if l.len() != 3 || l.iter().any(|k| k.len() != 512) {
                return Err(Error::Refused(format!(
                    "PMCA-RE constants.py: {name} should be three keys of 512 bytes; it has {} ({:?} bytes)",
                    l.len(),
                    l.iter().map(Vec::len).collect::<Vec<_>>()
                )));
            }
        }
        Ok(PmcaKeys { sha1, sha256 })
    }

    pub fn from_file(path: &Path) -> Result<Self, Error> {
        let text = std::fs::read_to_string(path)
            .map_err(|e| Error::Refused(format!("{}: {e}", path.display())))?;
        Self::from_text(&text)
    }
}

impl KeySource for PmcaKeys {
    fn sha1_key(&self, round: usize) -> Option<&[u8]> {
        self.sha1.get(round).map(Vec::as_slice)
    }
    fn sha256_key(&self, round: usize) -> Option<&[u8]> {
        self.sha256.get(round).map(Vec::as_slice)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn literal(k: &[u8]) -> String {
        format!(
            "b'{}'",
            k.iter().map(|b| format!("\\x{b:02x}")).collect::<String>()
        )
    }

    fn made_up(n: u8) -> Vec<u8> {
        (0..512u32).map(|i| (i as u8).wrapping_mul(n)).collect()
    }

    #[test]
    fn reads_three_and_three_made_up_keys() {
        let text = format!(
            "senserKeysSha1 = [\n {},\n {},\n {},\n]\n\nsenserKeysSha256 = [\n {},\n {},\n {},\n]\n",
            literal(&made_up(1)),
            literal(&made_up(3)),
            literal(&made_up(5)),
            literal(&made_up(7)),
            literal(&made_up(9)),
            literal(&made_up(11))
        );
        let k = PmcaKeys::from_text(&text).unwrap();
        assert_eq!(k.sha1_key(1), Some(made_up(3).as_slice()));
        assert_eq!(k.sha256_key(2), Some(made_up(11).as_slice()));
        assert_eq!(k.sha1_key(3), None);
        assert!(
            !format!("{k:?}").contains("x0"),
            "Debug never shows key bytes"
        );
    }

    #[test]
    fn refuses_a_short_list_or_key() {
        let text = format!(
            "senserKeysSha1 = [ {} ]\nsenserKeysSha256 = [ b'\\x01' ]\n",
            literal(&made_up(1))
        );
        assert!(matches!(PmcaKeys::from_text(&text), Err(Error::Refused(_))));
        assert!(matches!(
            PmcaKeys::from_text("nothing here"),
            Err(Error::Refused(_))
        ));
    }

    #[test]
    fn unescapes_python_bytes() {
        assert_eq!(unescape(r"\x41B\\\'\n\0").unwrap(), b"AB\\'\n\0");
        assert!(unescape(r"\q").is_err());
    }
}
