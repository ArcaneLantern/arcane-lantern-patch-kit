// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

//! What a loader will say of a card file: the camera's check (`alb_check` in `loader/core/alb.c`), written again here.
//!
//! It follows `check` in `loader/tools/alb.py` step for step, in the same order, so the three agree on sound files and
//! on damaged ones: the loader's own test sets the Python against the C, and this crate's test sets this against the
//! Python on the same cases. The answer is a number ([`crate::format::REASONS`] names it): 0 is "sound, and for this
//! camera"; anything else is "no file" to the loader, and nothing of the bundle is applied.
//!
//! This is for telling a person, before they walk to the camera, what the camera will say. It is not the camera's
//! protection: that is the check in the loader itself.

use crate::format::*;
use crate::key::{key_id, sha256, verify_header};

/// What one loader accepts: the body it runs on, its core interface, the windows it may write outside the camera
/// application, the application's files it may write, and whether it is the RAM-only gate (which takes a try-out).
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Policy {
    pub model: String,
    /// The firmware as the camera's `/version.txt` has it (for example `30181_18.2026041801`), not the menu's number.
    pub firmware: String,
    pub core_api: u32,
    /// (space, base, length).
    pub windows: Vec<(u32, u64, u64)>,
    pub app_files: Vec<String>,
    pub try_ok: bool,
}

struct File<'a> {
    d: &'a [u8],
}

impl File<'_> {
    fn u16(&self, o: usize) -> u16 {
        u16::from_le_bytes([self.d[o], self.d[o + 1]])
    }
    fn u32(&self, o: usize) -> u32 {
        u32::from_le_bytes(self.d[o..o + 4].try_into().unwrap())
    }
    fn u64(&self, o: usize) -> u64 {
        u64::from_le_bytes(self.d[o..o + 8].try_into().unwrap())
    }
    /// Every byte from a up to b is zero. As Python's slices: what lies past the end is not there.
    fn zero(&self, a: usize, b: usize) -> bool {
        let b = b.min(self.d.len());
        a >= b || self.d[a..b].iter().all(|x| *x == 0)
    }
    /// A name in its fixed field: at least one allowed character, then zeros to the field's end.
    fn text(&self, o: usize, size: usize) -> bool {
        let b = &self.d[o..o + size];
        match b.iter().position(|x| *x == 0) {
            Some(k) if k >= 1 => {
                b[..k].iter().all(|c| text_ok(*c)) && b[k..].iter().all(|x| *x == 0)
            }
            _ => false,
        }
    }
    fn str(&self, o: usize, size: usize) -> &[u8] {
        let b = &self.d[o..o + size];
        &b[..b.iter().position(|x| *x == 0).unwrap_or(size)]
    }
}

fn inside(base: u64, len: u64, wbase: u64, wlen: u64) -> bool {
    len >= 1
        && base >= wbase
        && u128::from(base) + u128::from(len) <= u128::from(wbase) + u128::from(wlen)
}

fn reason(name: &str) -> u32 {
    REASONS
        .iter()
        .position(|r| *r == name)
        .expect("a reason of the format") as u32
}

/// One record's head.
struct Rec {
    op: u16,
    space: u32,
    flags: u32,
    addr: u64,
    len: u32,
    name: u32,
    aux: u32,
    reserved: u32,
}

fn record(f: &File, o: usize) -> Rec {
    Rec {
        op: f.u16(o),
        space: u32::from(f.u16(o + 2)),
        flags: f.u32(o + 4),
        addr: f.u64(o + 8),
        len: f.u32(o + 16),
        name: f.u32(o + 20),
        aux: f.u32(o + 24),
        reserved: f.u32(o + 28),
    }
}

/// What a loader with `policy`, installed with the public key `public`, says of the file: the number of `alb_check`.
pub fn check(data: &[u8], public: &[u8; 32], policy: &Policy) -> u32 {
    let n = data.len();
    let f = File { d: data };
    let e = reason;

    if n < 3 * BLOCK {
        return e("SHORT");
    }
    if data[0..8] != MAGIC {
        return e("MAGIC");
    }
    if (f.u16(8), f.u16(10)) != (MAJOR, MINOR) {
        return e("VERSION");
    }
    if n > MAX_FILE || n % BLOCK != 0 || f.u64(16) != n as u64 {
        return e("SIZE");
    }
    let (flags, index_bytes, sig_off) = (f.u32(72), f.u32(60), f.u32(64) as usize);
    let known = FLAG_DISABLED | if policy.core_api >= 3 { FLAG_TRY } else { 0 };
    if f.u32(12) != BLOCK as u32
        || f.u32(56) != BLOCK as u32
        || f.u32(68) != 64
        || f.u32(76) != 0
        || flags & !known != 0
    {
        return e("HEADER");
    }
    if (index_bytes as usize) < I_HEAD || index_bytes > MAX_INDEX || index_bytes & 7 != 0 {
        return e("HEADER");
    }
    let index_bytes = index_bytes as usize;
    if sig_off != BLOCK + up(index_bytes, BLOCK) || sig_off + BLOCK > n {
        return e("HEADER");
    }
    if !f.zero(H_USED, BLOCK) {
        return e("PADDING");
    }
    if key_id(public) != data[112..120] {
        return e("KEY");
    }
    if !verify_header(public, &data[0..BLOCK], &data[sig_off..sig_off + 64]) {
        return e("SIGNATURE");
    }
    if !f.zero(sig_off + 64, sig_off + BLOCK) {
        return e("PADDING");
    }
    let ix = BLOCK;
    if sha256(&data[ix..ix + index_bytes]) != data[80..112] {
        return e("INDEX_HASH");
    }
    if !f.zero(ix + index_bytes, sig_off) {
        return e("PADDING");
    }
    let (n_t, n_m, n_w, n_n) = (f.u32(ix), f.u32(ix + 4), f.u32(ix + 8), f.u32(ix + 12));
    let (off_t, off_m, off_w, off_n) = (
        f.u32(ix + 16) as usize,
        f.u32(ix + 20) as usize,
        f.u32(ix + 24) as usize,
        f.u32(ix + 28) as usize,
    );
    if !(1..=MAX_TARGETS).contains(&n_t) || n_m > MAX_MODULES || n_w > MAX_WS || n_n > MAX_NAMES {
        return e("LIMIT");
    }
    let (n_t, n_m, n_w, n_n) = (n_t as usize, n_m as usize, n_w as usize, n_n as usize);
    let want_m = I_HEAD + n_t * T_SIZE;
    let want_w = want_m + n_m * M_SIZE;
    let want_n = want_w + n_w * W_SIZE;
    if (off_t, off_m, off_w, off_n, index_bytes)
        != (I_HEAD, want_m, want_w, want_n, up(want_n + n_n * N_SIZE, 8))
    {
        return e("INDEX_LAYOUT");
    }
    if !f.zero(ix + off_n + n_n * N_SIZE, ix + index_bytes) {
        return e("PADDING");
    }
    for i in 0..n_n {
        if !f.text(ix + off_n + i * N_SIZE, N_SIZE) {
            return e("TEXT");
        }
    }
    let ws_row = |k: usize| -> (u32, u32, u64, u64) {
        let o = ix + off_w + k * W_SIZE;
        (f.u32(o), f.u32(o + 4), f.u64(o + 8), f.u64(o + 16))
    };
    // A place in the application names one of the bundle's files; any other space names none.
    let name_ok = |space: u32, name: u32| {
        if space == SPACE_APP {
            (name as usize) < n_n
        } else {
            name == NONE
        }
    };
    for i in 0..n_w {
        let (space, name, base, len) = ws_row(i);
        if !(1..=4).contains(&space) || !name_ok(space, name) {
            return e("WRITESET");
        }
        if len < 1 || u128::from(base) + u128::from(len) >= 1u128 << 64 {
            return e("WRITESET");
        }
    }
    let mut end = sig_off + BLOCK;
    for i in 0..n_m {
        let m = ix + off_m + i * M_SIZE;
        let (class, kind, when) = (data[m + 28], data[m + 29], f.u16(m + 30));
        let (spaces, n_ops, off, nbytes) =
            (f.u32(m + 32), f.u32(m + 36), f.u64(m + 40), f.u64(m + 48));
        let (first_ws, cnt_ws) = (f.u32(m + 88) as usize, f.u32(m + 92) as usize);
        if !f.text(m, 24) {
            return e("TEXT");
        }
        if !f.zero(m + M_USED, m + M_SIZE) {
            return e("PADDING");
        }
        if class > 1
            || kind > 3
            || ((kind == 1 || kind == 2) && class != 1)
            || !(when == 1 || when == 3)
        {
            return e("MODULE");
        }
        if spaces & !0x1E != 0
            || !(1..=MAX_OPS).contains(&n_ops)
            || first_ws > n_w
            || cnt_ws > n_w - first_ws
        {
            return e("MODULE");
        }
        if off != end as u64
            || nbytes < (S_HEAD + O_HEAD) as u64
            || nbytes > n as u64
            || off > n as u64 - nbytes
        {
            return e("SECTION_PLACE");
        }
        end = up((off + nbytes) as usize, BLOCK);
        if end > n {
            return e("SECTION_PLACE");
        }
        if !f.zero((off + nbytes) as usize, end) {
            return e("PADDING");
        }
    }
    if end != n {
        return e("SIZE");
    }
    let mut target: Option<(u32, usize, usize)> = None;
    let mut seen: Vec<&[u8]> = Vec::new();
    for i in 0..n_t {
        let t = ix + off_t + i * T_SIZE;
        let (core, first, cnt) = (
            f.u32(t + 48),
            f.u32(t + 52) as usize,
            f.u32(t + 56) as usize,
        );
        if !f.text(t, 16) || !f.text(t + 16, 32) {
            return e("TEXT");
        }
        if !f.zero(t + T_USED, t + T_SIZE) {
            return e("PADDING");
        }
        if first > n_m || cnt > n_m - first {
            return e("TARGET");
        }
        let key = &data[t..t + 48];
        if seen.contains(&key) {
            return e("TARGET");
        }
        seen.push(key);
        if f.str(t, 16) == policy.model.as_bytes()
            && f.str(t + 16, 32) == policy.firmware.as_bytes()
        {
            target = Some((core, first, cnt));
        }
    }
    let Some((core, first, cnt)) = target else {
        return e("NO_TARGET");
    };
    if !(1..=policy.core_api).contains(&core) {
        return e("CORE_API");
    }
    if flags & FLAG_DISABLED != 0 {
        return e("DISABLED");
    }
    if flags & FLAG_TRY != 0 && !policy.try_ok {
        return e("TRY");
    }
    // Every section, also those of other bodies: any damage anywhere is "no file".
    for i in 0..n_m {
        let m = ix + off_m + i * M_SIZE;
        let (off, nbytes) = (f.u64(m + 40) as usize, f.u64(m + 48) as usize);
        if sha256(&data[off..off + nbytes]) != data[m + 56..m + 88] {
            return e("SECTION_HASH");
        }
    }
    let file_name = |i: usize| f.str(ix + off_n + i * N_SIZE, N_SIZE);
    for j in first..first + cnt {
        let m = ix + off_m + j * M_SIZE;
        let (m_spaces, m_ops, off, nbytes) = (
            f.u32(m + 32),
            f.u32(m + 36),
            f.u64(m + 40) as usize,
            f.u64(m + 48) as usize,
        );
        let (first_ws, cnt_ws) = (f.u32(m + 88) as usize, f.u32(m + 92) as usize);
        let ws: Vec<(u32, u32, u64, u64)> = (first_ws..first_ws + cnt_ws).map(ws_row).collect();
        if data[off..off + 4] != *b"ALM1" {
            return e("SECTION");
        }
        let (n_ops, ops_bytes, blob_off, blob_bytes) = (
            f.u32(off + 4),
            f.u32(off + 8) as usize,
            f.u32(off + 12) as usize,
            f.u32(off + 16) as usize,
        );
        if n_ops != m_ops
            || blob_off != S_HEAD + ops_bytes
            || S_HEAD + ops_bytes + blob_bytes != nbytes
            || ops_bytes & 7 != 0
        {
            return e("SECTION");
        }
        if !f.zero(off + S_USED, off + S_HEAD) {
            return e("PADDING");
        }
        let (mut pos, mut used) = (0usize, 0u32);
        let mut regs: [Option<u32>; REGS as usize] = [None; REGS as usize];
        let mut others = false;
        for k_op in 0..n_ops {
            if ops_bytes - pos < O_HEAD {
                return e("OP");
            }
            let o = off + S_HEAD + pos;
            let r = record(&f, o);
            if r.reserved != 0 {
                return e("OP");
            }
            let (mut rel, mut writes) = (false, false);
            let real: usize;
            match r.op {
                OP_GUARD | OP_WRITE => {
                    if r.flags & !OPF_REL != 0 {
                        return e("OP");
                    }
                    rel = r.flags & OPF_REL != 0;
                    if !(1..=MAX_SITE).contains(&r.len)
                        || if rel { r.aux >= REGS } else { r.aux != 0 }
                    {
                        return e("OP");
                    }
                    real = if r.op == OP_WRITE {
                        2 * r.len as usize
                    } else {
                        r.len as usize
                    };
                    writes = r.op == OP_WRITE;
                }
                OP_RESOLVE => {
                    if r.flags != 0 || r.aux >= REGS || !(1..=MAX_STEPS).contains(&r.len) {
                        return e("OP");
                    }
                    real = 4 * r.len as usize;
                }
                OP_LOAD => {
                    if r.flags != 0
                        || r.len < 1
                        || r.len as usize > blob_bytes
                        || r.aux as usize > blob_bytes - r.len as usize
                    {
                        return e("OP");
                    }
                    real = 0;
                    writes = true;
                }
                OP_WAIT => {
                    if r.flags != 0
                        || r.space != 0
                        || r.addr != 0
                        || r.len != 0
                        || r.name != NONE
                        || !(1..=MAX_WAIT_MS).contains(&r.aux)
                    {
                        return e("OP");
                    }
                    real = 0;
                }
                OP_PTR => {
                    if r.flags & !OPF_CHECK != 0 || r.len != 8 || r.aux != 0 || r.space != SPACE_APP
                    {
                        return e("OP");
                    }
                    real = 32;
                    writes = r.flags & OPF_CHECK == 0;
                }
                OP_TREE => {
                    if r.flags != 0 || r.len != 4 || r.aux != 0 || r.space != SPACE_APP {
                        return e("OP");
                    }
                    real = 12;
                    writes = true;
                }
                OP_WHEN => {
                    if r.flags != 0
                        || !(1..=MAX_WHEN).contains(&r.len)
                        || r.aux > MAX_CHOICE
                        || r.space != SPACE_APP
                        || others
                        || (k_op > 0 && r.aux != 0)
                    {
                        return e("OP");
                    }
                    real = r.len as usize;
                }
                OP_CHECK => {
                    if policy.core_api < 4
                        || r.flags != 0
                        || r.addr != 0
                        || !CHECKS.iter().any(|(_, v)| *v == r.aux)
                        || r.space != SPACE_CP
                        || !(4..=MAX_CHECK).contains(&r.len)
                        || r.len & 3 != 0
                    {
                        return e("OP");
                    }
                    real = r.len as usize;
                }
                _ => return e("OP"),
            }
            if r.op != OP_WHEN {
                others = true;
            }
            if r.op != OP_WAIT {
                if !(1..=4).contains(&r.space)
                    || !name_ok(r.space, r.name)
                    || m_spaces & (1 << r.space) == 0
                {
                    return e("OP_SPACE");
                }
                used |= 1 << r.space;
            }
            if r.op == OP_RESOLVE {
                regs[r.aux as usize] = Some(r.space);
            }
            if rel && regs[r.aux as usize] != Some(r.space) {
                return e("OP_SPACE");
            }
            if r.space == SPACE_APP && (rel || r.op == OP_RESOLVE) {
                return e("OP_SPACE");
            }
            if writes && !rel {
                let len = if r.op == OP_TREE {
                    TREE_ROOT
                } else {
                    u64::from(r.len)
                };
                if !ws
                    .iter()
                    .any(|w| w.0 == r.space && w.1 == r.name && inside(r.addr, len, w.2, w.3))
                {
                    return e("OP_OUTSIDE");
                }
            }
            let body = up(real, 8);
            if body > ops_bytes - pos - O_HEAD {
                return e("OP");
            }
            if !f.zero(o + O_HEAD + real, o + O_HEAD + body) {
                return e("PADDING");
            }
            if r.op == OP_PTR {
                for v in [0usize, 16] {
                    let (name, zero_word) = (f.u32(o + O_HEAD + v), f.u32(o + O_HEAD + v + 4));
                    if (name != NONE && name as usize >= n_n) || zero_word != 0 {
                        return e("OP_SPACE");
                    }
                }
            }
            pos += O_HEAD + body;
        }
        if pos != ops_bytes || used != m_spaces {
            return e("SECTION");
        }
        for (space, name, base, len) in &ws {
            let ok = if *space == SPACE_APP {
                policy
                    .app_files
                    .iter()
                    .any(|a| a.as_bytes() == file_name(*name as usize))
            } else {
                policy
                    .windows
                    .iter()
                    .any(|w| w.0 == *space && inside(*base, *len, w.1, w.2))
            };
            if !ok {
                return e("POLICY");
            }
        }
    }
    // Choices: at most one module of each can be applied.
    let mut firsts: Vec<(u32, u32, u64, u32, &[u8])> = Vec::new();
    for j in first..first + cnt {
        let off = f.u64(ix + off_m + j * M_SIZE + 40) as usize + S_HEAD;
        let r = record(&f, off);
        if r.op != OP_WHEN || r.aux == 0 {
            continue;
        }
        let from = (off + O_HEAD).min(n);
        let bytes = &data[from..(off + O_HEAD + r.len as usize).min(n)];
        for (aux, name, addr, len, b) in &firsts {
            if *aux == r.aux && ((*name, *addr, *len) != (r.name, r.addr, r.len) || *b == bytes) {
                return e("CHOICE");
            }
        }
        firsts.push((r.aux, r.name, r.addr, r.len, bytes));
    }
    e("OK")
}
