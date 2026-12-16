// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

//! Making a card file from its source, byte for byte as `loader/tools/alb.py build` makes it.
//!
//! The source is the same JSON the loader's tool reads (its head comment has the whole grammar):
//!
//! ```json
//! {"sequence": 1, "made_utc": 1765000000, "disabled": false, "try": false,
//!  "targets": [{"model": "ILCE-7M4", "firmware": "30181_18.2026041801", "core_api_min": 1,
//!    "modules": [{"name": "og-4k", "version": 1, "class": "data", "kind": "patchset", "when": ["session", "wake"],
//!      "ops": [{"op": "guard", "space": "cp", "addr": "0x108000", "bytes": "00112233"},
//!              {"op": "write", "space": "app", "file": "libmpr.so", "addr": "0x1234", "old": "aa", "new": "bb"}],
//!      "write_set": [{"space": "cp", "base": "0x1400000", "len": "0x100000"}]}]}]}
//! ```
//!
//! A number is a JSON number, or a string as Python reads one (`"0x1234"`, `"0o17"`, `"0b101"`, `"42"`).
//! The same source and seed always give the same bytes.

use crate::format::*;
use crate::key::{key_id, public_key, sha256, sign_header};
use crate::Error;
use serde_json::Value;
use std::collections::{BTreeMap, BTreeSet};

fn bad(text: impl Into<String>) -> Error {
    Error::Source(text.into())
}

/// A number as the loader's tool reads one: a JSON integer, or a string in Python's `int(text, 0)` forms.
pub(crate) fn num(v: &Value) -> Result<i128, Error> {
    match v {
        Value::Number(n) => n
            .as_i64()
            .map(i128::from)
            .or_else(|| n.as_u64().map(i128::from))
            .ok_or_else(|| bad(format!("{n} is not a whole number"))),
        Value::Bool(b) => Ok(i128::from(*b)),
        Value::String(s) => {
            let t = s.trim();
            let (neg, t) = match t.strip_prefix('-') {
                Some(rest) => (true, rest),
                None => (false, t.strip_prefix('+').unwrap_or(t)),
            };
            let lower = t.to_ascii_lowercase();
            let (radix, digits) = if let Some(d) = lower.strip_prefix("0x") {
                (16, d)
            } else if let Some(d) = lower.strip_prefix("0o") {
                (8, d)
            } else if let Some(d) = lower.strip_prefix("0b") {
                (2, d)
            } else {
                (10, lower.as_str())
            };
            let digits = digits.replace('_', "");
            // Python refuses a decimal with a leading zero ("012"); so does this.
            if digits.is_empty() || (radix == 10 && digits.len() > 1 && digits.starts_with('0')) {
                return Err(bad(format!("{s:?} is not a number")));
            }
            let n = i128::from_str_radix(&digits, radix)
                .map_err(|_| bad(format!("{s:?} is not a number")))?;
            Ok(if neg { -n } else { n })
        }
        other => Err(bad(format!("{other} is not a number"))),
    }
}

fn fits(n: i128, max: u128, what: &str) -> Result<u128, Error> {
    if n < 0 || n as u128 > max {
        return Err(bad(format!("{what} {n} does not fit its field")));
    }
    Ok(n as u128)
}

fn u16_of(n: i128, what: &str) -> Result<u16, Error> {
    Ok(fits(n, u128::from(u16::MAX), what)? as u16)
}

fn u32_of(n: i128, what: &str) -> Result<u32, Error> {
    Ok(fits(n, u128::from(u32::MAX), what)? as u32)
}

fn u64_of(n: i128, what: &str) -> Result<u64, Error> {
    Ok(fits(n, u128::from(u64::MAX), what)? as u64)
}

fn unhex(v: &Value, what: &str) -> Result<Vec<u8>, Error> {
    let s = v
        .as_str()
        .ok_or_else(|| bad(format!("{what} must be hex digits in a string")))?;
    let t: String = s.chars().filter(|c| !c.is_ascii_whitespace()).collect();
    if t.len() % 2 != 0 || !t.bytes().all(|b| b.is_ascii_hexdigit()) {
        return Err(bad(format!("{what} is not hex: {s:?}")));
    }
    Ok((0..t.len())
        .step_by(2)
        .map(|i| u8::from_str_radix(&t[i..i + 2], 16).unwrap())
        .collect())
}

/// Python's truth of a value that may be absent (`o.get("check")`).
fn truthy(v: Option<&Value>) -> bool {
    match v {
        None | Some(Value::Null) => false,
        Some(Value::Bool(b)) => *b,
        Some(Value::Number(n)) => n.as_f64() != Some(0.0),
        Some(Value::String(s)) => !s.is_empty(),
        Some(Value::Array(a)) => !a.is_empty(),
        Some(Value::Object(o)) => !o.is_empty(),
    }
}

fn field<'a>(o: &'a Value, key: &str, what: &str) -> Result<&'a Value, Error> {
    o.get(key)
        .ok_or_else(|| bad(format!("{what} has no \"{key}\"")))
}

fn text_of<'a>(o: &'a Value, key: &str, what: &str) -> Result<&'a str, Error> {
    field(o, key, what)?
        .as_str()
        .ok_or_else(|| bad(format!("{what}: \"{key}\" must be text")))
}

fn list<'a>(o: &'a Value, key: &str, what: &str) -> Result<&'a Vec<Value>, Error> {
    field(o, key, what)?
        .as_array()
        .ok_or_else(|| bad(format!("{what}: \"{key}\" must be a list")))
}

/// A name in its fixed field: 1 to size-1 characters of A-Z a-z 0-9 . _ -, then zeros.
fn text(s: &str, size: usize, what: &str) -> Result<Vec<u8>, Error> {
    let b = s.as_bytes();
    if b.is_empty() || b.len() >= size || !b.iter().all(|c| text_ok(*c)) {
        return Err(bad(format!(
            "{what} {s:?}: 1 to {} characters of A-Z a-z 0-9 . _ -",
            size - 1
        )));
    }
    let mut out = b.to_vec();
    out.resize(size, 0);
    Ok(out)
}

fn pad8(mut b: Vec<u8>) -> Vec<u8> {
    b.resize(up(b.len(), 8), 0);
    b
}

/// A record's 32-byte head: kind, space, flags, address, length, file name's number, aux, zero.
fn head(
    op: u16,
    space: u32,
    flags: u32,
    addr: u64,
    len: usize,
    name: u32,
    aux: u32,
) -> Result<Vec<u8>, Error> {
    let mut b = Vec::with_capacity(O_HEAD);
    b.extend_from_slice(&op.to_le_bytes());
    b.extend_from_slice(&u16_of(i128::from(space), "space")?.to_le_bytes());
    b.extend_from_slice(&flags.to_le_bytes());
    b.extend_from_slice(&addr.to_le_bytes());
    b.extend_from_slice(&u32_of(len as i128, "a record's length")?.to_le_bytes());
    b.extend_from_slice(&name.to_le_bytes());
    b.extend_from_slice(&aux.to_le_bytes());
    b.extend_from_slice(&0u32.to_le_bytes());
    Ok(b)
}

fn name_index(names: &[String], file: &str) -> Result<u32, Error> {
    names
        .iter()
        .position(|n| n == file)
        .map(|i| i as u32)
        .ok_or_else(|| {
            bad(format!(
                "file {file:?} is not among the bundle's file names"
            ))
        })
}

fn space_of(o: &Value, what: &str) -> Result<u32, Error> {
    let s = text_of(o, "space", what)?;
    lookup(&SPACES, s).ok_or_else(|| bad(format!("{what}: no space {s:?}")))
}

/// The file name's number of a record or a write-set row: a place in the application names one, any other space none.
fn name_ref(o: &Value, space: u32, names: &[String], what: &str) -> Result<u32, Error> {
    if space == SPACE_APP {
        name_index(names, text_of(o, "file", what)?)
    } else {
        Ok(NONE)
    }
}

struct Section {
    bytes: Vec<u8>,
    spaces: u32,
    records: u32,
    /// (space, file name's number, base, length), merged and in order.
    write_set: Vec<(u32, u32, u64, u64)>,
}

/// One module's section and what the index says of it.
fn section(module: &Value, names: &[String]) -> Result<Section, Error> {
    let mname = text_of(module, "name", "a module")?;
    let what = format!("module {mname}");
    let mut ops: Vec<u8> = Vec::new();
    let mut blob: Vec<u8> = Vec::new();
    let mut spaces = 0u32;
    let mut ws: BTreeMap<(u32, u32), Vec<(u64, u64)>> = BTreeMap::new();
    let records = list(module, "ops", &what)?;
    for o in records {
        let kind = text_of(o, "op", &what)?;
        let op =
            lookup(&OPS, kind).ok_or_else(|| bad(format!("{what}: no record kind {kind:?}")))?;
        if op == OP_WAIT {
            let ms = u32_of(num(field(o, "ms", &what)?)?, "a wait")?;
            ops.extend(head(op, 0, 0, 0, 0, NONE, ms)?);
            continue;
        }
        let space = space_of(o, &what)?;
        spaces |= 1 << space;
        let name = name_ref(o, space, names, &what)?;
        let addr = match o.get("addr") {
            Some(a) => u64_of(num(a)?, "an address")?,
            None => 0, // a check has none
        };
        if op == OP_PTR {
            // A pointer: old and new, each as (file or none, offset).
            let mut val = Vec::with_capacity(32);
            for key in ["old", "new"] {
                let v = field(o, key, &what)?;
                let file = match v.get("file") {
                    Some(f) if truthy(Some(f)) => name_index(
                        names,
                        f.as_str()
                            .ok_or_else(|| bad(format!("{what}: a pointer's file must be text")))?,
                    )?,
                    _ => NONE,
                };
                val.extend_from_slice(&file.to_le_bytes());
                val.extend_from_slice(&0u32.to_le_bytes());
                val.extend_from_slice(
                    &u64_of(num(field(v, "off", &what)?)?, "a pointer's offset")?.to_le_bytes(),
                );
            }
            let check = truthy(o.get("check"));
            ops.extend(head(
                op,
                space,
                if check { OPF_CHECK } else { 0 },
                addr,
                8,
                name,
                0,
            )?);
            ops.extend(val);
            if !check {
                ws.entry((space, name)).or_default().push((addr, 8));
            }
            continue;
        }
        if op == OP_TREE {
            let mut val = Vec::with_capacity(12);
            for key in ["key", "old", "new"] {
                // As the tool: the low 32 bits of whatever number is given.
                val.extend_from_slice(
                    &((num(field(o, key, &what)?)? & 0xFFFF_FFFF) as u32).to_le_bytes(),
                );
            }
            ops.extend(head(op, space, 0, addr, 4, name, 0)?);
            ops.extend(pad8(val));
            ws.entry((space, name)).or_default().push((addr, TREE_ROOT));
            continue;
        }
        if op == OP_RESOLVE {
            let reg = u32_of(num(field(o, "reg", &what)?)?, "a register")?;
            let offsets = list(o, "offsets", &what)?;
            let mut val = Vec::with_capacity(4 * offsets.len());
            for x in offsets {
                val.extend_from_slice(&((num(x)? & 0xFFFF_FFFF) as u32).to_le_bytes());
            }
            ops.extend(head(op, space, 0, addr, offsets.len(), name, reg)?);
            ops.extend(pad8(val));
            continue;
        }
        let rel = o.get("reg").is_some();
        let (flags, aux) = if rel {
            (OPF_REL, u32_of(num(&o["reg"])?, "a register")?)
        } else {
            (0, 0)
        };
        let n: u64;
        match op {
            OP_GUARD => {
                let body = unhex(field(o, "bytes", &what)?, "a guard's bytes")?;
                ops.extend(head(op, space, flags, addr, body.len(), name, aux)?);
                ops.extend(pad8(body));
                continue;
            }
            OP_WHEN => {
                // Never through a register; the choice in aux.
                let body = unhex(field(o, "bytes", &what)?, "a when's bytes")?;
                let choice = match o.get("choice") {
                    Some(c) => u32_of(num(c)?, "a choice")?,
                    None => 0,
                };
                ops.extend(head(op, space, 0, addr, body.len(), name, choice)?);
                ops.extend(pad8(body));
                continue;
            }
            OP_CHECK => {
                // Core API 4: which compiled check in aux, its data as bytes; no address.
                let body = unhex(field(o, "bytes", &what)?, "a check's bytes")?;
                let which = text_of(o, "check", &what)?;
                let aux = lookup(&CHECKS, which)
                    .ok_or_else(|| bad(format!("{what}: no check {which:?}")))?;
                ops.extend(head(op, space, 0, 0, body.len(), name, aux)?);
                ops.extend(pad8(body));
                continue;
            }
            OP_WRITE => {
                let old = unhex(field(o, "old", &what)?, "a write's old bytes")?;
                let new = unhex(field(o, "new", &what)?, "a write's new bytes")?;
                if old.len() != new.len() {
                    return Err(bad(format!(
                        "{what}: old and new of a write differ in length"
                    )));
                }
                ops.extend(head(op, space, flags, addr, old.len(), name, aux)?);
                n = old.len() as u64;
                let mut both = old;
                both.extend(new);
                ops.extend(pad8(both));
            }
            _ => {
                // load
                let data = match o.get("blob") {
                    Some(b) => unhex(b, "a load's blob")?,
                    None => {
                        let path = text_of(o, "blob_file", &what)?;
                        std::fs::read(path).map_err(|e| bad(format!("{what}: {path}: {e}")))?
                    }
                };
                let at = u32_of(blob.len() as i128, "a blob's place")?;
                ops.extend(head(op, space, 0, addr, data.len(), name, at)?);
                n = data.len() as u64;
                blob.extend(data);
            }
        }
        if !rel {
            ws.entry((space, name)).or_default().push((addr, n));
        }
    }
    if let Some(extra) = module.get("write_set") {
        for w in extra
            .as_array()
            .ok_or_else(|| bad(format!("{what}: \"write_set\" must be a list")))?
        {
            let space = space_of(w, &what)?;
            let name = name_ref(w, space, names, &what)?;
            let base = u64_of(num(field(w, "base", &what)?)?, "a write-set base")?;
            let len = u64_of(num(field(w, "len", &what)?)?, "a write-set length")?;
            ws.entry((space, name)).or_default().push((base, len));
        }
    }
    // Merged: touching and overlapping ranges become one.
    let mut rows = Vec::new();
    for ((space, name), mut ranges) in ws {
        ranges.sort_unstable();
        let mut merged: Vec<(u64, u128)> = Vec::new();
        for (base, n) in ranges {
            match merged.last_mut() {
                Some(last) if u128::from(base) <= u128::from(last.0) + last.1 => {
                    last.1 = last
                        .1
                        .max(u128::from(base) + u128::from(n) - u128::from(last.0));
                }
                _ => merged.push((base, u128::from(n))),
            }
        }
        for (base, n) in merged {
            rows.push((space, name, base, u64_of(n as i128, "a write-set length")?));
        }
    }
    let count = u32_of(records.len() as i128, "a module's record count")?;
    let mut bytes = b"ALM1".to_vec();
    bytes.extend_from_slice(&count.to_le_bytes());
    bytes.extend_from_slice(&u32_of(ops.len() as i128, "a section's records")?.to_le_bytes());
    bytes.extend_from_slice(
        &u32_of((S_HEAD + ops.len()) as i128, "a section's blob place")?.to_le_bytes(),
    );
    bytes.extend_from_slice(&u32_of(blob.len() as i128, "a section's blob")?.to_le_bytes());
    bytes.resize(S_HEAD, 0);
    bytes.extend(ops);
    bytes.extend(blob);
    Ok(Section {
        bytes,
        spaces,
        records: count,
        write_set: rows,
    })
}

/// Every file name the source uses, in order: the files of records and write-set rows, and of pointers' values.
fn file_names(src: &Value) -> Result<Vec<String>, Error> {
    let mut names = BTreeSet::new();
    for t in list(src, "targets", "the source")? {
        for m in list(t, "modules", "a target")? {
            let ops = list(m, "ops", "a module")?;
            let extra = m.get("write_set").and_then(Value::as_array);
            for o in ops.iter().chain(extra.into_iter().flatten()) {
                if let Some(f) = o.get("file") {
                    names.insert(
                        f.as_str()
                            .ok_or_else(|| bad("a file name must be text"))?
                            .to_string(),
                    );
                }
            }
            for o in ops {
                if o.get("op").and_then(Value::as_str) == Some("ptr") {
                    for key in ["old", "new"] {
                        if let Some(f) = o.get(key).and_then(|v| v.get("file")) {
                            if truthy(Some(f)) {
                                names.insert(
                                    f.as_str()
                                        .ok_or_else(|| bad("a pointer's file must be text"))?
                                        .to_string(),
                                );
                            }
                        }
                    }
                }
            }
        }
    }
    Ok(names.into_iter().collect())
}

struct Module<'a> {
    source: &'a Value,
    section: Section,
    first_ws: u32,
    when: u16,
}

/// The bytes of the card file that `src` describes, signed with the 32-byte secret `seed`.
pub fn build(src: &Value, seed: &[u8; 32]) -> Result<Vec<u8>, Error> {
    let names = file_names(src)?;
    let mut targets: Vec<u8> = Vec::new();
    let mut modules: Vec<Module> = Vec::new();
    let mut ws_rows: Vec<(u32, u32, u64, u64)> = Vec::new();
    let target_list = list(src, "targets", "the source")?;
    for t in target_list {
        let first = modules.len();
        for m in list(t, "modules", "a target")? {
            let section = section(m, &names)?;
            let mut when = 0u16;
            match m.get("when") {
                Some(w) => {
                    for x in w
                        .as_array()
                        .ok_or_else(|| bad("a module's \"when\" must be a list"))?
                    {
                        let word = x.as_str().unwrap_or_default();
                        when |=
                            lookup(&WHEN, word).ok_or_else(|| bad(format!("no when {word:?}")))?;
                    }
                }
                None => when = 1, // session
            }
            let first_ws = u32_of(ws_rows.len() as i128, "the write-set's size")?;
            ws_rows.extend(section.write_set.iter().copied());
            modules.push(Module {
                source: m,
                section,
                first_ws,
                when,
            });
        }
        let mut row = text(text_of(t, "model", "a target")?, 16, "model")?;
        row.extend(text(text_of(t, "firmware", "a target")?, 32, "firmware")?);
        let core = match t.get("core_api_min") {
            Some(c) => u32_of(num(c)?, "core_api_min")?,
            None => 1,
        };
        row.extend_from_slice(&core.to_le_bytes());
        row.extend_from_slice(&(first as u32).to_le_bytes());
        row.extend_from_slice(&((modules.len() - first) as u32).to_le_bytes());
        row.resize(T_SIZE, 0);
        targets.extend(row);
    }
    let (n_t, n_m, n_w, n_n) = (target_list.len(), modules.len(), ws_rows.len(), names.len());
    let off_t = I_HEAD;
    let off_m = off_t + n_t * T_SIZE;
    let off_w = off_m + n_m * M_SIZE;
    let off_n = off_w + n_w * W_SIZE;
    let index_bytes = up(off_n + n_n * N_SIZE, 8);
    let sig_off = BLOCK + up(index_bytes, BLOCK);
    let mut pos = sig_off + BLOCK;
    let mut mod_table: Vec<u8> = Vec::new();
    let mut places: Vec<usize> = Vec::new();
    for m in &modules {
        let s = m.source;
        let mut row = text(text_of(s, "name", "a module")?, 24, "module name")?;
        let version = match s.get("version") {
            Some(v) => u32_of(num(v)?, "a module's version")?,
            None => 1,
        };
        let class = match s.get("class") {
            Some(c) => {
                let c = c.as_str().unwrap_or_default();
                lookup(&CLASSES, c).ok_or_else(|| bad(format!("no class {c:?}")))?
            }
            None => CLASS_DATA,
        };
        let kind = match s.get("kind") {
            Some(k) => {
                let k = k.as_str().unwrap_or_default();
                lookup(&KINDS, k).ok_or_else(|| bad(format!("no kind {k:?}")))?
            }
            None => 0,
        };
        row.extend_from_slice(&version.to_le_bytes());
        row.push(class);
        row.push(kind);
        row.extend_from_slice(&m.when.to_le_bytes());
        row.extend_from_slice(&m.section.spaces.to_le_bytes());
        row.extend_from_slice(&m.section.records.to_le_bytes());
        row.extend_from_slice(&(pos as u64).to_le_bytes());
        row.extend_from_slice(&(m.section.bytes.len() as u64).to_le_bytes());
        row.extend_from_slice(&sha256(&m.section.bytes));
        row.extend_from_slice(&m.first_ws.to_le_bytes());
        row.extend_from_slice(&(m.section.write_set.len() as u32).to_le_bytes());
        row.resize(M_SIZE, 0);
        mod_table.extend(row);
        places.push(pos);
        pos = up(pos + m.section.bytes.len(), BLOCK);
    }
    let mut index: Vec<u8> = Vec::with_capacity(index_bytes);
    for v in [n_t, n_m, n_w, n_n, off_t, off_m, off_w, off_n] {
        index.extend_from_slice(&u32_of(v as i128, "the index")?.to_le_bytes());
    }
    index.extend(targets);
    index.extend(mod_table);
    for (space, name, base, len) in &ws_rows {
        index.extend_from_slice(&space.to_le_bytes());
        index.extend_from_slice(&name.to_le_bytes());
        index.extend_from_slice(&base.to_le_bytes());
        index.extend_from_slice(&len.to_le_bytes());
    }
    for n in &names {
        index.extend(text(n, N_SIZE, "file name")?);
    }
    index.resize(index_bytes, 0);

    let mut body = vec![0u8; pos];
    body[BLOCK..BLOCK + index.len()].copy_from_slice(&index);
    for (m, at) in modules.iter().zip(&places) {
        body[*at..*at + m.section.bytes.len()].copy_from_slice(&m.section.bytes);
    }
    let public = public_key(seed);
    let bundle_id: Vec<u8> = match src.get("bundle_id") {
        Some(id) => {
            let id = unhex(id, "bundle_id")?;
            if id.len() != 16 {
                return Err(bad("bundle_id must be 16 bytes"));
            }
            id
        }
        None => {
            let mut all = index.clone();
            for m in &modules {
                all.extend_from_slice(&m.section.bytes);
            }
            sha256(&all)[..16].to_vec()
        }
    };
    let number = |key: &str| -> Result<u64, Error> {
        match src.get(key) {
            Some(v) => u64_of(num(v)?, key),
            None => Ok(0),
        }
    };
    let flags = if truthy(src.get("disabled")) {
        FLAG_DISABLED
    } else {
        0
    } | if truthy(src.get("try")) { FLAG_TRY } else { 0 };
    let mut h: Vec<u8> = Vec::with_capacity(H_USED);
    h.extend_from_slice(&MAGIC);
    h.extend_from_slice(&MAJOR.to_le_bytes());
    h.extend_from_slice(&MINOR.to_le_bytes());
    h.extend_from_slice(&(BLOCK as u32).to_le_bytes());
    h.extend_from_slice(&(pos as u64).to_le_bytes());
    h.extend_from_slice(&bundle_id);
    h.extend_from_slice(&number("sequence")?.to_le_bytes());
    h.extend_from_slice(&number("made_utc")?.to_le_bytes());
    h.extend_from_slice(&(BLOCK as u32).to_le_bytes());
    h.extend_from_slice(&u32_of(index_bytes as i128, "the index")?.to_le_bytes());
    h.extend_from_slice(&u32_of(sig_off as i128, "the signature's place")?.to_le_bytes());
    h.extend_from_slice(&64u32.to_le_bytes());
    h.extend_from_slice(&flags.to_le_bytes());
    h.extend_from_slice(&0u32.to_le_bytes());
    h.extend_from_slice(&sha256(&index));
    h.extend_from_slice(&key_id(&public));
    debug_assert_eq!(h.len(), H_USED);
    body[..h.len()].copy_from_slice(&h);
    let sig = sign_header(seed, &body[..BLOCK]);
    body[sig_off..sig_off + 64].copy_from_slice(&sig);
    Ok(body)
}
