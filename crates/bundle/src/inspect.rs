// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

//! What a card file holds, for looking at: the same account `loader/tools/alb.py inspect` gives. It checks nothing and
//! trusts nothing; a file that is too short or whose tables point outside it is an error, not a guess.

use crate::format::*;
use crate::Error;
use serde_json::{json, Value};

fn hex(b: &[u8]) -> String {
    b.iter().map(|x| format!("{x:02x}")).collect()
}

struct File<'a> {
    d: &'a [u8],
}

impl File<'_> {
    fn bytes(&self, o: usize, n: usize) -> Result<&[u8], Error> {
        o.checked_add(n)
            .and_then(|end| self.d.get(o..end))
            .ok_or_else(|| Error::Read(format!("the file ends before byte {o} + {n}")))
    }
    fn u16(&self, o: usize) -> Result<u16, Error> {
        Ok(u16::from_le_bytes(self.bytes(o, 2)?.try_into().unwrap()))
    }
    fn u32(&self, o: usize) -> Result<u32, Error> {
        Ok(u32::from_le_bytes(self.bytes(o, 4)?.try_into().unwrap()))
    }
    fn u64(&self, o: usize) -> Result<u64, Error> {
        Ok(u64::from_le_bytes(self.bytes(o, 8)?.try_into().unwrap()))
    }
    fn str(&self, o: usize, size: usize) -> Result<String, Error> {
        let b = self.bytes(o, size)?;
        let end = b.iter().position(|x| *x == 0).unwrap_or(size);
        Ok(String::from_utf8_lossy(&b[..end]).into_owned())
    }
}

/// A row's place in a table: base + i * size, refused when it does not fit a machine word.
fn row(base: usize, i: usize, size: usize) -> Result<usize, Error> {
    i.checked_mul(size)
        .and_then(|x| x.checked_add(base))
        .ok_or_else(|| Error::Read("a table's place is past any file".into()))
}

/// What a bundle holds. Checks nothing: for looking, not for trusting.
pub fn inspect(data: &[u8]) -> Result<Value, Error> {
    let f = File { d: data };
    let ix = BLOCK;
    let n_t = f.u32(ix)? as usize;
    let n_w = f.u32(ix + 8)? as usize;
    let n_n = f.u32(ix + 12)? as usize;
    let off_t = ix + f.u32(ix + 16)? as usize;
    let off_m = ix + f.u32(ix + 20)? as usize;
    let off_w = ix + f.u32(ix + 24)? as usize;
    let off_n = ix + f.u32(ix + 28)? as usize;
    let _ = n_w;
    // A file that claims more names or bodies than any bundle may hold is not walked.
    if n_n > MAX_NAMES as usize * 16 || n_t > MAX_TARGETS as usize * 16 {
        return Err(Error::Read(
            "the index claims more rows than a bundle can hold".into(),
        ));
    }
    let mut names = Vec::with_capacity(n_n);
    for i in 0..n_n {
        names.push(f.str(row(off_n, i, N_SIZE)?, N_SIZE)?);
    }
    let space_name = |s: u32| match name_of(&SPACES, s) {
        Some(n) => json!(n),
        None => json!(s),
    };
    let flags = f.u32(72)?;
    let mut targets = Vec::with_capacity(n_t);
    for i in 0..n_t {
        let t = row(off_t, i, T_SIZE)?;
        let (core, first, cnt) = (
            f.u32(t + 48)?,
            f.u32(t + 52)? as usize,
            f.u32(t + 56)? as usize,
        );
        if cnt > MAX_MODULES as usize * 16 {
            return Err(Error::Read(
                "a body claims more modules than a bundle can hold".into(),
            ));
        }
        let mut mods = Vec::with_capacity(cnt);
        for j in first..first.saturating_add(cnt) {
            let m = row(off_m, j, M_SIZE)?;
            let (version, class, kind, when) = (
                f.u32(m + 24)?,
                f.bytes(m + 28, 1)?[0],
                f.bytes(m + 29, 1)?[0],
                f.u16(m + 30)?,
            );
            let (spaces, records, offset, nbytes) = (
                f.u32(m + 32)?,
                f.u32(m + 36)?,
                f.u64(m + 40)?,
                f.u64(m + 48)?,
            );
            let (first_ws, cnt_ws) = (f.u32(m + 88)? as usize, f.u32(m + 92)? as usize);
            if cnt_ws > MAX_WS as usize * 16 {
                return Err(Error::Read(
                    "a module claims more write-set rows than a bundle can hold".into(),
                ));
            }
            let mut ws = Vec::with_capacity(cnt_ws);
            for k in first_ws..first_ws.saturating_add(cnt_ws) {
                let o = row(off_w, k, W_SIZE)?;
                let (space, name, base, len) =
                    (f.u32(o)?, f.u32(o + 4)?, f.u64(o + 8)?, f.u64(o + 16)?);
                let mut w = json!({"space": space_name(space), "base": format!("{base:#x}"), "len": format!("{len:#x}")});
                if name != NONE {
                    w["file"] = match names.get(name as usize) {
                        Some(n) => json!(n),
                        None => json!(name),
                    };
                }
                ws.push(w);
            }
            mods.push(json!({
                "name": f.str(m, 24)?,
                "version": version,
                "class": match name_of(&CLASSES, class) { Some(n) => json!(n), None => json!(class) },
                "kind": match name_of(&KINDS, kind) { Some(n) => json!(n), None => json!(kind) },
                "when": WHEN.iter().filter(|(_, bit)| when & bit != 0).map(|(n, _)| *n).collect::<Vec<_>>(),
                "spaces": SPACES.iter().filter(|(_, s)| *s < 32 && spaces & (1 << s) != 0).map(|(n, _)| *n).collect::<Vec<_>>(),
                "records": records,
                "offset": offset,
                "bytes": nbytes,
                "sha256": hex(f.bytes(m + 56, 32)?),
                "write_set": ws,
            }));
        }
        targets.push(json!({
            "model": f.str(t, 16)?,
            "firmware": f.str(t + 16, 32)?,
            "core_api_min": core,
            "modules": mods,
        }));
    }
    Ok(json!({
        "format": format!("ALB{}.{}", f.u16(8)?, f.u16(10)?),
        "file_bytes": f.u64(16)?,
        "bundle_id": hex(f.bytes(24, 16)?),
        "sequence": f.u64(40)?,
        "made_utc": f.u64(48)?,
        "disabled": flags & FLAG_DISABLED != 0,
        "try": flags & FLAG_TRY != 0,
        "key_id": hex(f.bytes(112, 8)?),
        "targets": targets,
    }))
}
