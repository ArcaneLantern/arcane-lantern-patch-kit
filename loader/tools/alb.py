# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

"""alb.py: make, sign, read and check a bundle file ALANTERN.BIN (format ALB1) for ArcaneLantern Boot.

  python -B alb.py keygen  my_camera.key                       makes a key (the secret half; keep it) and prints the public half
  python -B alb.py pub     my_camera.key                       prints the public half (64 hex digits: what the loader is installed with)
  python -B alb.py build   bundle.json -k my_camera.key -o ALANTERN.BIN
  python -B alb.py inspect ALANTERN.BIN                        prints what is in it, as JSON (checks nothing)
  python -B alb.py check   ALANTERN.BIN -p <public hex> --policy policy.json     says what a core with that policy will say
  python -B alb.py build   bundle.json -k my_camera.key -o ALANTERN.BIN --try    a TRY-OUT bundle (core API 3): only the RAM-only
                                                       gate applies it, once, over USB; the installed loader answers "no file"
  python -B alb.py setkey  <library> (-p <public hex> | -k my_camera.key) -o <out.so>
                                                       the library with YOUR card key in its key field (the kit's comes empty): the
                                                       RAM-only starter libJit_alstart.so, the install library libJit_alinst.so, the
                                                       status library libJit_alstat.so
  python -B alb.py getkey  <library>                   which card key a library holds (its key id), or that it holds none
  python -B alb.py setpid  <install library> <id> -o <out.so>   the camera application's process id into its process-id field

The same input gives the same bytes. The layout is loader/core/alb_format.h; tests/test_alb.py proves this file and the camera-side C
(core/alb.c) agree on it, on sound files and on damaged ones. This file needs nothing beyond Python's own library: the Ed25519 here
is the reference arithmetic of RFC 8032 (slow, and good enough for one signature).

The source of a bundle (bundle.json):
  {"sequence": 1, "made_utc": 1765000000, "disabled": false, "try": false,
   "targets": [{"model": "ILCE-7M4", "firmware": "30181_18.2026041801", "core_api_min": 1,
     "modules": [{"name": "og-4k", "version": 1, "class": "data", "kind": "patchset", "when": ["session", "wake"],
       "ops": [{"op": "guard",   "space": "cp",  "addr": "0x108000", "bytes": "00112233"},
               {"op": "write",   "space": "app", "file": "libmpr.so", "addr": "0x1234", "old": "aa", "new": "bb"},
               {"op": "resolve", "space": "cp",  "addr": "0x14075f0", "reg": 0, "offsets": [0, 16]},
               {"op": "write",   "space": "cp",  "reg": 0, "addr": "0x4c", "old": "00", "new": "01"},
               {"op": "load",    "space": "vcd", "addr": "0x0", "blob": "00112233"},
               {"op": "wait",    "ms": 300}],
     (a module only for a camera in one state starts with  {"op": "when", "space": "app", "file": "appFw.so", "addr": "0x7face08",
      "bytes": "...", "choice": 1}: if those bytes are not there the module is skipped; core API 2)
       "write_set": [{"space": "cp", "base": "0x1400000", "len": "0x100000"}]}]}]}
A module's write-set is worked out from its writes with a fixed address; "write_set" adds to it (a write through a register needs it).
"try": true marks a try-out bundle (header flag TRY, core API 3): an installed gate answers TRY ("no file"); a gate of before core API 3 answers HEADER.
Core API 3 also means a data slot of 1 MiB (16 KiB before): a target that places more than 16 KiB in .data needs "core_api_min": 3.
Core API 4: the spaces "cp" (guard, write: the loader's own coprocessor writer, inside its compiled windows) and
"avcam" (guard only), and {"op": "check", "space": "cp", "check": "dmm_units_free", "bytes": "..."} (a check compiled into the loader,
given data only; it does not hold: the module is not applied). A target with any of them needs "core_api_min": 4.
"""
import hashlib
import json
import struct
import sys
from pathlib import Path

# ---------------------------------------------------------------- the format's numbers (as loader/core/alb_format.h)
BLOCK = 4096
MAJOR, MINOR = 1, 0
MAX_FILE, MAX_INDEX = 16 * 1024 * 1024, 256 * 1024
MAX_TARGETS, MAX_MODULES, MAX_WS, MAX_NAMES, MAX_OPS = 16, 64, 1024, 64, 65536
MAX_SITE, MAX_WAIT_MS, MAX_STEPS, REGS = 4096, 1000, 4, 8
MAX_WHEN, MAX_CHOICE = 64, 255
MAGIC = bytes([0x89, 0x41, 0x4C, 0x42, 0x0D, 0x0A, 0x1A, 0x0A])
# The format tag: part of everything a key signs or is named by in this format (domain separation). As ALB_FORMAT_TAG in alb_format.h.
# FORMAT_TAG_IS_DRAFT False: this is the format's tag, set once on 2026-12-13 (True marked the stand-in used until then).
FORMAT_TAG = bytes.fromhex("32d5e774a2d8cf093c64cc8cbac77c754e9f4f3a4d1975264f1934a41655b0b1")
FORMAT_TAG_IS_DRAFT = False
H_USED, I_HEAD, T_SIZE, T_USED, M_SIZE, M_USED, W_SIZE, N_SIZE, S_HEAD, S_USED, O_HEAD = 120, 32, 96, 60, 160, 96, 24, 32, 64, 20, 32
NONE = 0xFFFFFFFF
FLAG_DISABLED = 1
FLAG_TRY = 2                       # core API 3 (version 1.2, 2026-12-08)
CLASSES = {"data": 0, "code": 1}
KINDS = {"patchset": 0, "vcd-code": 1, "app-code": 2, "data": 3}
WHEN = {"session": 1, "wake": 2}
SPACES = {"app": 1, "avcam": 2, "vcd": 3, "cp": 4}
OPS = {"guard": 1, "resolve": 2, "write": 3, "load": 4, "wait": 5, "ptr": 6, "tree": 7, "when": 8, "check": 9}
CHECKS = {"dmm_units_free": 1}     # core API 4 (version 1.3, 2026-12-10): checks compiled into the loader (ALB_CHECK_* in alb_format.h)
MAX_CHECK = 256
OPF_REL = 1
OPF_CHECK = 2
TREE_ROOT = 0x18
REASONS = ["OK", "SHORT", "MAGIC", "VERSION", "HEADER", "SIZE", "PADDING", "KEY", "SIGNATURE", "INDEX_HASH", "INDEX_LAYOUT", "LIMIT", "TEXT",
           "TARGET", "MODULE", "WRITESET", "SECTION_PLACE", "NO_TARGET", "CORE_API", "DISABLED", "SECTION_HASH", "SECTION", "OP", "OP_SPACE",
           "OP_OUTSIDE", "POLICY", "CHOICE", "TRY"]
E = {n: i for i, n in enumerate(REASONS)}
TEXT_OK = set(b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789._-")


def up(v, a):
    return (v + a - 1) // a * a


def sha256(b):
    return hashlib.sha256(b).digest()


# ---------------------------------------------------------------- Ed25519, the reference arithmetic of RFC 8032 section 6
_p = 2 ** 255 - 19
_q = 2 ** 252 + 27742317777372353535851937790883648493
_d = -121665 * pow(121666, _p - 2, _p) % _p
_sqrt_m1 = pow(2, (_p - 1) // 4, _p)


def _recover_x(y, sign):
    if y >= _p:
        return None
    x2 = (y * y - 1) * pow(_d * y * y + 1, _p - 2, _p) % _p
    if x2 == 0:
        return None if sign else 0
    x = pow(x2, (_p + 3) // 8, _p)
    if (x * x - x2) % _p:
        x = x * _sqrt_m1 % _p
    if (x * x - x2) % _p:
        return None
    return _p - x if (x & 1) != sign else x


_gy = 4 * pow(5, _p - 2, _p) % _p
_gx = _recover_x(_gy, 0)
_G = (_gx, _gy, 1, _gx * _gy % _p)


def _add(P, Q):
    A, B = (P[1] - P[0]) * (Q[1] - Q[0]) % _p, (P[1] + P[0]) * (Q[1] + Q[0]) % _p
    C, D = 2 * P[3] * Q[3] * _d % _p, 2 * P[2] * Q[2] % _p
    e, f, g, h = B - A, D - C, D + C, B + A
    return (e * f % _p, g * h % _p, f * g % _p, e * h % _p)


def _mul(s, P):
    Q = (0, 1, 1, 0)
    while s > 0:
        if s & 1:
            Q = _add(Q, P)
        P = _add(P, P)
        s >>= 1
    return Q


def _compress(P):
    zi = pow(P[2], _p - 2, _p)
    x, y = P[0] * zi % _p, P[1] * zi % _p
    return (y | ((x & 1) << 255)).to_bytes(32, "little")


def _decompress(s):
    y = int.from_bytes(s, "little")
    sign, y = y >> 255, y & ((1 << 255) - 1)
    x = _recover_x(y, sign)
    return None if x is None else (x, y, 1, x * y % _p)


def _expand(seed):
    h = hashlib.sha512(seed).digest()
    a = int.from_bytes(h[:32], "little") & ((1 << 254) - 8) | (1 << 254)
    return a, h[32:]


def public_key(seed):
    """The public half (32 bytes) of a 32-byte secret seed."""
    assert len(seed) == 32
    return _compress(_mul(_expand(seed)[0], _G))


def sign(seed, msg):
    a, prefix = _expand(seed)
    A = _compress(_mul(a, _G))
    r = int.from_bytes(hashlib.sha512(prefix + msg).digest(), "little") % _q
    R = _compress(_mul(r, _G))
    h = int.from_bytes(hashlib.sha512(R + A + msg).digest(), "little") % _q
    return R + ((r + h * a) % _q).to_bytes(32, "little")


def verify(pub, msg, sig):
    """As the camera's check: the second half below the group order, and the first half equal, byte for byte, to the point worked out."""
    if len(pub) != 32 or len(sig) != 64:
        return False
    A = _decompress(pub)
    s = int.from_bytes(sig[32:], "little")
    if A is None or s >= _q:
        return False
    h = int.from_bytes(hashlib.sha512(sig[:32] + pub + msg).digest(), "little") % _q
    nA = (_p - A[0], A[1], A[2], _p - A[3])
    return _compress(_add(_mul(s, _G), _mul(h, nA))) == sig[:32]


def key_id(pub):
    """The 8 bytes a bundle's header names its signing key by."""
    return sha256(FORMAT_TAG + pub)[:8]


def sign_header(seed, header):
    """The signature of a bundle: Ed25519 of the format tag followed by the 4096 header bytes."""
    return sign(seed, FORMAT_TAG + header)


# ---------------------------------------------------------------- making a bundle
def _num(v):
    return int(v, 0) if isinstance(v, str) else int(v)


def _text(s, size, what):
    b = s.encode("ascii")
    if not (1 <= len(b) < size and set(b) <= TEXT_OK):
        raise ValueError("%s %r: 1 to %d characters of A-Z a-z 0-9 . _ -" % (what, s, size - 1))
    return b.ljust(size, b"\0")


def _pad8(b):
    return b + bytes(up(len(b), 8) - len(b))


def _section(mod, names):
    """One module's section and what the index says of it: (bytes, spaces mask, number of records, write-set rows)."""
    ops, blob, spaces, ws = b"", b"", 0, {}
    regs = {}
    for o in mod["ops"]:
        op = OPS[o["op"]]
        if op == OPS["wait"]:
            ops += struct.pack("<HHIQIIII", op, 0, 0, 0, 0, NONE, _num(o["ms"]), 0)
            continue
        space = SPACES[o["space"]]
        spaces |= 1 << space
        ref = names.index(o["file"]) if space == SPACES["app"] else NONE
        addr = _num(o.get("addr", 0))                                     # a check has none
        if op == OPS["ptr"]:                                              # a pointer: old and new as (file or None, offset)
            val = b"".join(struct.pack("<IIQ", names.index(v["file"]) if v.get("file") else NONE, 0, _num(v["off"])) for v in (o["old"], o["new"]))
            ops += struct.pack("<HHIQIIII", op, space, OPF_CHECK if o.get("check") else 0, addr, 8, ref, 0, 0) + val
            if not o.get("check"):
                ws.setdefault((space, ref), []).append((addr, 8))
            continue
        if op == OPS["tree"]:
            ops += struct.pack("<HHIQIIII", op, space, 0, addr, 4, ref, 0, 0) + _pad8(struct.pack("<III", _num(o["key"]) & 0xFFFFFFFF, _num(o["old"]) & 0xFFFFFFFF, _num(o["new"]) & 0xFFFFFFFF))
            ws.setdefault((space, ref), []).append((addr, TREE_ROOT))
            continue
        if op == OPS["resolve"]:
            regs[_num(o["reg"])] = space
            offs = [_num(x) for x in o["offsets"]]
            ops += struct.pack("<HHIQIIII", op, space, 0, addr, len(offs), ref, _num(o["reg"]), 0) + _pad8(b"".join(struct.pack("<I", x & 0xFFFFFFFF) for x in offs))
            continue
        rel = "reg" in o
        flags, aux = (OPF_REL, _num(o["reg"])) if rel else (0, 0)
        if op == OPS["guard"]:
            body = bytes.fromhex(o["bytes"])
            ops += struct.pack("<HHIQIIII", op, space, flags, addr, len(body), ref, aux, 0) + _pad8(body)
            continue
        if op == OPS["when"]:                                              # never through a register; the choice in aux
            body = bytes.fromhex(o["bytes"])
            ops += struct.pack("<HHIQIIII", op, space, 0, addr, len(body), ref, _num(o.get("choice", 0)), 0) + _pad8(body)
            continue
        if op == OPS["check"]:                                             # core API 4: which compiled check in aux, its data as bytes
            body = bytes.fromhex(o["bytes"])
            ops += struct.pack("<HHIQIIII", op, space, 0, 0, len(body), ref, CHECKS[o["check"]], 0) + _pad8(body)
            continue
        if op == OPS["write"]:
            old, new = bytes.fromhex(o["old"]), bytes.fromhex(o["new"])
            if len(old) != len(new):
                raise ValueError("module %s: old and new of a write differ in length" % mod["name"])
            ops += struct.pack("<HHIQIIII", op, space, flags, addr, len(old), ref, aux, 0) + _pad8(old + new)
            n = len(old)
        else:                                                              # load
            data = bytes.fromhex(o["blob"]) if "blob" in o else Path(o["blob_file"]).read_bytes()
            ops += struct.pack("<HHIQIIII", op, space, 0, addr, len(data), ref, len(blob), 0)
            blob += data
            n = len(data)
        if not rel:
            ws.setdefault((space, ref), []).append((addr, n))
    for w in mod.get("write_set", ()):
        space = SPACES[w["space"]]
        ws.setdefault((space, names.index(w["file"]) if space == SPACES["app"] else NONE), []).append((_num(w["base"]), _num(w["len"])))
    rows = []
    for (space, ref), ranges in sorted(ws.items()):                        # merged: touching and overlapping ranges become one
        merged = []
        for base, n in sorted(ranges):
            if merged and base <= merged[-1][0] + merged[-1][1]:
                merged[-1][1] = max(merged[-1][1], base + n - merged[-1][0])
            else:
                merged.append([base, n])
        rows += [(space, ref, base, n) for base, n in merged]
    n_ops = len(mod["ops"])
    head = b"ALM1" + struct.pack("<IIII", n_ops, len(ops), S_HEAD + len(ops), len(blob))
    return head.ljust(S_HEAD, b"\0") + ops + blob, spaces, n_ops, rows


def build(src, seed):
    """The bytes of the bundle that the source `src` (a dict, as bundle.json) describes, signed with the 32-byte secret `seed`."""
    names = sorted({o["file"] for t in src["targets"] for m in t["modules"] for o in list(m["ops"]) + list(m.get("write_set", ())) if "file" in o}
                   | {v["file"] for t in src["targets"] for m in t["modules"] for o in m["ops"] if o["op"] == "ptr" for v in (o["old"], o["new"]) if v.get("file")})
    targets, modules, ws_rows, sections = b"", [], [], []
    for t in src["targets"]:
        first = len(modules)
        for m in t["modules"]:
            sec, spaces, n_ops, rows = _section(m, names)
            when = 0
            for w in m.get("when", ["session"]):
                when |= WHEN[w]
            modules.append((m, sec, spaces, n_ops, len(ws_rows), len(rows), when))
            ws_rows += rows
        targets += (_text(t["model"], 16, "model") + _text(t["firmware"], 32, "firmware")
                    + struct.pack("<III", _num(t.get("core_api_min", 1)), first, len(modules) - first)).ljust(T_SIZE, b"\0")
    n_t, n_m, n_w, n_n = len(src["targets"]), len(modules), len(ws_rows), len(names)
    off_t = I_HEAD
    off_m = off_t + n_t * T_SIZE
    off_w = off_m + n_m * M_SIZE
    off_n = off_w + n_w * W_SIZE
    index_bytes = up(off_n + n_n * N_SIZE, 8)
    sig_off = BLOCK + up(index_bytes, BLOCK)
    pos = sig_off + BLOCK
    mod_table = b""
    for m, sec, spaces, n_ops, first_ws, cnt_ws, when in modules:
        mod_table += (_text(m["name"], 24, "module name")
                      + struct.pack("<IBBHIIQQ", _num(m.get("version", 1)), CLASSES[m.get("class", "data")], KINDS[m.get("kind", "patchset")], when, spaces, n_ops, pos, len(sec))
                      + sha256(sec) + struct.pack("<II", first_ws, cnt_ws)).ljust(M_SIZE, b"\0")
        sections.append((pos, sec))
        pos = up(pos + len(sec), BLOCK)
    index = (struct.pack("<IIIIIIII", n_t, n_m, n_w, n_n, off_t, off_m, off_w, off_n) + targets + mod_table
             + b"".join(struct.pack("<IIQQ", *r) for r in ws_rows) + b"".join(_text(n, N_SIZE, "file name") for n in names))
    index = index.ljust(index_bytes, b"\0")
    body = bytearray(pos)
    body[BLOCK:BLOCK + len(index)] = index
    for off, sec in sections:
        body[off:off + len(sec)] = sec
    pub = public_key(seed)
    bundle_id = bytes.fromhex(src["bundle_id"]) if "bundle_id" in src else sha256(index + b"".join(s for _, s in sections))[:16]
    head = (MAGIC + struct.pack("<HHIQ", MAJOR, MINOR, BLOCK, pos) + bundle_id + struct.pack("<QQIIIIII", _num(src.get("sequence", 0)), _num(src.get("made_utc", 0)),
            BLOCK, index_bytes, sig_off, 64, (FLAG_DISABLED if src.get("disabled") else 0) | (FLAG_TRY if src.get("try") else 0), 0)
            + sha256(index) + key_id(pub))
    assert len(head) == H_USED
    body[0:BLOCK] = head.ljust(BLOCK, b"\0")
    body[sig_off:sig_off + 64] = sign_header(seed, bytes(body[0:BLOCK]))
    return bytes(body)


# ---------------------------------------------------------------- reading one
def _str(b):
    return b.split(b"\0")[0].decode("ascii", "replace")


def inspect(data):
    """What a bundle holds, as a dict. Checks nothing: for looking, not for trusting."""
    u16 = lambda o: struct.unpack_from("<H", data, o)[0]
    u32 = lambda o: struct.unpack_from("<I", data, o)[0]
    u64 = lambda o: struct.unpack_from("<Q", data, o)[0]
    ix = BLOCK
    n_t, n_m, n_w, n_n, off_t, off_m, off_w, off_n = struct.unpack_from("<IIIIIIII", data, ix)
    names = [_str(data[ix + off_n + i * N_SIZE:ix + off_n + (i + 1) * N_SIZE]) for i in range(n_n)]
    inv_space = {v: k for k, v in SPACES.items()}
    out = {"format": "ALB%d.%d" % (u16(8), u16(10)), "file_bytes": u64(16), "bundle_id": data[24:40].hex(), "sequence": u64(40), "made_utc": u64(48),
           "disabled": bool(u32(72) & FLAG_DISABLED), "try": bool(u32(72) & FLAG_TRY), "key_id": data[112:120].hex(), "targets": []}
    for i in range(n_t):
        t = ix + off_t + i * T_SIZE
        core, first, cnt = struct.unpack_from("<III", data, t + 48)
        mods = []
        for j in range(first, first + cnt):
            m = ix + off_m + j * M_SIZE
            ver, cls, kind, when, spaces, n_ops, off, nbytes = struct.unpack_from("<IBBHIIQQ", data, m + 24)
            first_ws, cnt_ws = struct.unpack_from("<II", data, m + 88)
            ws = []
            for k in range(first_ws, first_ws + cnt_ws):
                space, ref, base, n = struct.unpack_from("<IIQQ", data, ix + off_w + k * W_SIZE)
                w = {"space": inv_space.get(space, space), "base": hex(base), "len": hex(n)}
                if ref != NONE:
                    w["file"] = names[ref] if ref < len(names) else ref
                ws.append(w)
            mods.append({"name": _str(data[m:m + 24]), "version": ver, "class": {0: "data", 1: "code"}.get(cls, cls),
                         "kind": {v: k for k, v in KINDS.items()}.get(kind, kind), "when": [k for k, v in WHEN.items() if when & v],
                         "spaces": [inv_space[s] for s in inv_space if spaces & (1 << s)], "records": n_ops, "offset": off, "bytes": nbytes,
                         "sha256": data[m + 56:m + 88].hex(), "write_set": ws})
        out["targets"].append({"model": _str(data[t:t + 16]), "firmware": _str(data[t + 16:t + 48]), "core_api_min": core, "modules": mods})
    return out


# ---------------------------------------------------------------- the camera's check, written a second time
def check(data, pub, policy):
    """What a core with `policy` says of the file: the number of alb_check() in core/alb.c (0 = sound and for this camera). Written
    apart from the C on purpose: tests/test_alb.py sets the two against each other on sound and on damaged files.
    policy: {"model", "firmware", "core_api", "windows": [[space name, base, len], ...], "app_files": [...], "try_ok": 0 or 1}
    (try_ok, core API 3: 1 = the RAM-only gate, which applies a try-out bundle; absent or 0 = an installed gate)"""
    n = len(data)
    u16 = lambda o: struct.unpack_from("<H", data, o)[0]
    u32 = lambda o: struct.unpack_from("<I", data, o)[0]
    u64 = lambda o: struct.unpack_from("<Q", data, o)[0]
    zero = lambda a, b: not any(data[a:b])

    def text(o, size):
        b = data[o:o + size]
        k = b.find(b"\0")
        return k >= 1 and set(b[:k]) <= TEXT_OK and not any(b[k:])

    def inside(base, ln, wbase, wlen):
        return ln >= 1 and base >= wbase and base + ln <= wbase + wlen

    if n < 3 * BLOCK:
        return E["SHORT"]
    if data[0:8] != MAGIC:
        return E["MAGIC"]
    if (u16(8), u16(10)) != (MAJOR, MINOR):
        return E["VERSION"]
    if n > MAX_FILE or n % BLOCK or u64(16) != n:
        return E["SIZE"]
    flags, index_bytes, sig_off = u32(72), u32(60), u32(64)
    known = FLAG_DISABLED | (FLAG_TRY if policy["core_api"] >= 3 else 0)
    if u32(12) != BLOCK or u32(56) != BLOCK or u32(68) != 64 or u32(76) or flags & ~known:
        return E["HEADER"]
    if index_bytes < I_HEAD or index_bytes > MAX_INDEX or index_bytes & 7:
        return E["HEADER"]
    if sig_off != BLOCK + up(index_bytes, BLOCK) or sig_off + BLOCK > n:
        return E["HEADER"]
    if not zero(H_USED, BLOCK):
        return E["PADDING"]
    if key_id(pub) != data[112:120]:
        return E["KEY"]
    if not verify(pub, FORMAT_TAG + data[0:BLOCK], data[sig_off:sig_off + 64]):
        return E["SIGNATURE"]
    if not zero(sig_off + 64, sig_off + BLOCK):
        return E["PADDING"]
    ix = BLOCK
    if sha256(data[ix:ix + index_bytes]) != data[80:112]:
        return E["INDEX_HASH"]
    if not zero(ix + index_bytes, sig_off):
        return E["PADDING"]
    n_t, n_m, n_w, n_n, off_t, off_m, off_w, off_n = struct.unpack_from("<IIIIIIII", data, ix)
    if not 1 <= n_t <= MAX_TARGETS or n_m > MAX_MODULES or n_w > MAX_WS or n_n > MAX_NAMES:
        return E["LIMIT"]
    if (off_t, off_m, off_w, off_n, index_bytes) != (I_HEAD, I_HEAD + n_t * T_SIZE, I_HEAD + n_t * T_SIZE + n_m * M_SIZE,
                                                     I_HEAD + n_t * T_SIZE + n_m * M_SIZE + n_w * W_SIZE,
                                                     up(I_HEAD + n_t * T_SIZE + n_m * M_SIZE + n_w * W_SIZE + n_n * N_SIZE, 8)):
        return E["INDEX_LAYOUT"]
    if not zero(ix + off_n + n_n * N_SIZE, ix + index_bytes):
        return E["PADDING"]
    for i in range(n_n):
        if not text(ix + off_n + i * N_SIZE, N_SIZE):
            return E["TEXT"]
    for i in range(n_w):
        space, ref, base, ln = struct.unpack_from("<IIQQ", data, ix + off_w + i * W_SIZE)
        if not 1 <= space <= 4 or (ref >= n_n if space == 1 else ref != NONE):
            return E["WRITESET"]
        if ln < 1 or base + ln >= 1 << 64:
            return E["WRITESET"]
    end = sig_off + BLOCK
    for i in range(n_m):
        m = ix + off_m + i * M_SIZE
        ver, cls, kind, when, spaces, n_ops, off, nbytes = struct.unpack_from("<IBBHIIQQ", data, m + 24)
        first_ws, cnt_ws = struct.unpack_from("<II", data, m + 88)
        if not text(m, 24):
            return E["TEXT"]
        if not zero(m + M_USED, m + M_SIZE):
            return E["PADDING"]
        if cls > 1 or kind > 3 or (kind in (1, 2) and cls != 1) or when not in (1, 3):
            return E["MODULE"]
        if spaces & ~0x1E or not 1 <= n_ops <= MAX_OPS or first_ws > n_w or cnt_ws > n_w - first_ws:
            return E["MODULE"]
        if off != end or nbytes < S_HEAD + O_HEAD or nbytes > n or off > n - nbytes:
            return E["SECTION_PLACE"]
        end = up(off + nbytes, BLOCK)
        if end > n:
            return E["SECTION_PLACE"]
        if not zero(off + nbytes, end):
            return E["PADDING"]
    if end != n:
        return E["SIZE"]
    target = None
    seen = set()
    for i in range(n_t):
        t = ix + off_t + i * T_SIZE
        core, first, cnt = struct.unpack_from("<III", data, t + 48)
        if not text(t, 16) or not text(t + 16, 32):
            return E["TEXT"]
        if not zero(t + T_USED, t + T_SIZE):
            return E["PADDING"]
        if first > n_m or cnt > n_m - first:
            return E["TARGET"]
        key = data[t:t + 48]
        if key in seen:
            return E["TARGET"]
        seen.add(key)
        if (_str(data[t:t + 16]), _str(data[t + 16:t + 48])) == (policy["model"], policy["firmware"]):
            target = (core, first, cnt)
    if target is None:
        return E["NO_TARGET"]
    if not 1 <= target[0] <= policy["core_api"]:
        return E["CORE_API"]
    if flags & FLAG_DISABLED:
        return E["DISABLED"]
    if flags & FLAG_TRY and not policy.get("try_ok"):
        return E["TRY"]
    for i in range(n_m):                                   # every section, also those of other bodies: any damage anywhere is "no file"
        m = ix + off_m + i * M_SIZE
        off, nbytes = struct.unpack_from("<QQ", data, m + 40)
        if sha256(data[off:off + nbytes]) != data[m + 56:m + 88]:
            return E["SECTION_HASH"]
    names = [_str(data[ix + off_n + i * N_SIZE:ix + off_n + (i + 1) * N_SIZE]) for i in range(n_n)]
    for j in range(target[1], target[1] + target[2]):
        m = ix + off_m + j * M_SIZE
        ver, cls, kind, when, m_spaces, m_ops, off, nbytes = struct.unpack_from("<IBBHIIQQ", data, m + 24)
        first_ws, cnt_ws = struct.unpack_from("<II", data, m + 88)
        ws = [struct.unpack_from("<IIQQ", data, ix + off_w + k * W_SIZE) for k in range(first_ws, first_ws + cnt_ws)]
        if data[off:off + 4] != b"ALM1":
            return E["SECTION"]
        n_ops, ops_bytes, blob_off, blob_bytes = struct.unpack_from("<IIII", data, off + 4)
        if n_ops != m_ops or blob_off != S_HEAD + ops_bytes or S_HEAD + ops_bytes + blob_bytes != nbytes or ops_bytes & 7:
            return E["SECTION"]
        if not zero(off + S_USED, off + S_HEAD):
            return E["PADDING"]
        pos, used, regs, others = 0, 0, {}, False
        for k_op in range(n_ops):
            if ops_bytes - pos < O_HEAD:
                return E["OP"]
            o = off + S_HEAD + pos
            op, space, oflags, addr, ln, ref, aux, rsv = struct.unpack_from("<HHIQIIII", data, o)
            if rsv:
                return E["OP"]
            rel = writes = False
            if op in (OPS["guard"], OPS["write"]):
                if oflags & ~OPF_REL:
                    return E["OP"]
                rel = bool(oflags & OPF_REL)
                if not 1 <= ln <= MAX_SITE or (aux >= REGS if rel else aux != 0):
                    return E["OP"]
                real = 2 * ln if op == OPS["write"] else ln
                writes = op == OPS["write"]
            elif op == OPS["resolve"]:
                if oflags or aux >= REGS or not 1 <= ln <= MAX_STEPS:
                    return E["OP"]
                real = 4 * ln
            elif op == OPS["load"]:
                if oflags or ln < 1 or ln > blob_bytes or aux > blob_bytes - ln:
                    return E["OP"]
                real, writes = 0, True
            elif op == OPS["wait"]:
                if oflags or space or addr or ln or ref != NONE or not 1 <= aux <= MAX_WAIT_MS:
                    return E["OP"]
                real = 0
            elif op == OPS["ptr"]:
                if oflags & ~OPF_CHECK or ln != 8 or aux or space != 1:
                    return E["OP"]
                real, writes = 32, not oflags & OPF_CHECK
            elif op == OPS["tree"]:
                if oflags or ln != 4 or aux or space != 1:
                    return E["OP"]
                real, writes = 12, True
            elif op == OPS["when"]:
                if oflags or not 1 <= ln <= MAX_WHEN or aux > MAX_CHOICE or space != 1 or others or (k_op > 0 and aux):
                    return E["OP"]
                real = ln
            elif op == OPS["check"]:
                if policy["core_api"] < 4 or oflags or addr or aux not in CHECKS.values() or space != SPACES["cp"] or not 4 <= ln <= MAX_CHECK or ln & 3:
                    return E["OP"]
                real = ln
            else:
                return E["OP"]
            if op != OPS["when"]:
                others = True
            if op != OPS["wait"]:
                if not 1 <= space <= 4 or (ref >= n_n if space == 1 else ref != NONE) or not m_spaces & (1 << space):
                    return E["OP_SPACE"]
                used |= 1 << space
            if op == OPS["resolve"]:
                regs[aux] = space
            if rel and regs.get(aux) != space:
                return E["OP_SPACE"]
            if space == 1 and (rel or op == OPS["resolve"]):
                return E["OP_SPACE"]
            if writes and not rel and not any(w[0] == space and w[1] == ref and inside(addr, TREE_ROOT if op == OPS["tree"] else ln, w[2], w[3]) for w in ws):
                return E["OP_OUTSIDE"]
            body = up(real, 8)
            if body > ops_bytes - pos - O_HEAD:
                return E["OP"]
            if not zero(o + O_HEAD + real, o + O_HEAD + body):
                return E["PADDING"]
            if op == OPS["ptr"]:
                for v in (0, 16):
                    name, zero_word = struct.unpack_from("<II", data, o + O_HEAD + v)
                    if (name != NONE and name >= n_n) or zero_word:
                        return E["OP_SPACE"]
            pos += O_HEAD + body
        if pos != ops_bytes or used != m_spaces:
            return E["SECTION"]
        for space, ref, base, ln in ws:
            if space == 1:
                ok = names[ref] in policy["app_files"]
            else:
                ok = any(SPACES[w[0]] == space and inside(base, ln, _num(w[1]), _num(w[2])) for w in policy["windows"])
            if not ok:
                return E["POLICY"]
    firsts = []                                            # choices: at most one module of each can be applied
    for j in range(target[1], target[1] + target[2]):
        off = u64(ix + off_m + j * M_SIZE + 40) + S_HEAD
        op, space, oflags, addr, ln, ref, aux, rsv = struct.unpack_from("<HHIQIIII", data, off)
        if op != OPS["when"] or not aux:
            continue
        for a2, r2, ad2, l2, b2 in firsts:
            if a2 == aux and ((r2, ad2, l2) != (ref, addr, ln) or b2 == data[off + O_HEAD:off + O_HEAD + ln]):
                return E["CHOICE"]
        firsts.append((aux, ref, addr, ln, data[off + O_HEAD:off + O_HEAD + ln]))
    return E["OK"]


# ---------------------------------------------------------------- the key field
# Three kit libraries take the user's own card key: the starter of a RAM-only try (libJit_alstart.so), the install library
# (libJit_alinst.so) and the status library (libJit_alstat.so). Each carries a field: these 16 bytes, then 32 bytes, all zero as
# built. The kit ships them so; the app (or this tool) writes the key there before the library goes to the camera. With no key the
# starter and the install library refuse; the status library reports the key on flash without comparing it.
KEY_FIELD_MARK = bytes.fromhex("9b8bda9c8e73b678b6a62dbdb6dd4d85")


def key_field(lib):
    """Where a library's key goes (the offset of its 32 bytes in the file). The mark must be there exactly once."""
    k = lib.find(KEY_FIELD_MARK)
    if k < 0 or lib.find(KEY_FIELD_MARK, k + 1) >= 0 or k + 48 > len(lib):
        raise ValueError("not a library with one key field (its mark is there %d times)" % lib.count(KEY_FIELD_MARK))
    return k + 16


def set_key(lib, pub):
    """The library's bytes with the public key `pub` in its key field; nothing else changes."""
    if len(pub) != 32 or not any(pub):
        raise ValueError("a card key is 32 bytes, not all zero")
    at = key_field(lib)
    return lib[:at] + pub + lib[at + 32:]


def get_key(lib):
    """The key in a library's key field, or None when it holds none (all zero, as the kit ships it)."""
    at = key_field(lib)
    pub = lib[at:at + 32]
    return pub if any(pub) else None


# THE PROCESS-ID FIELD (loader 1.9): the install library carries one, 16 bytes of mark then the camera application's process id (4
# bytes, little-endian) and 12 zero bytes, zero as built. The app writes the id of that camera's own RAM-only try that worked (its
# report names it); the library checks on the camera that the process of that id is the camera application then too.
PID_FIELD_MARK = bytes.fromhex("bf4d303bc8b2503de4470c8976b5223c")


def pid_field(lib):
    """Where an install library's process id goes (the offset of its 16 bytes in the file). The mark must be there exactly once."""
    k = lib.find(PID_FIELD_MARK)
    if k < 0 or lib.find(PID_FIELD_MARK, k + 1) >= 0 or k + 32 > len(lib):
        raise ValueError("not a library with one process-id field (its mark is there %d times)" % lib.count(PID_FIELD_MARK))
    return k + 16


def set_pid(lib, pid):
    """The install library's bytes with the process id `pid` (2 to 32767) in its process-id field; nothing else changes."""
    if not isinstance(pid, int) or not 2 <= pid <= 32767:
        raise ValueError("a process id from 2 to 32767")
    at = pid_field(lib)
    return lib[:at] + struct.pack("<I", pid) + bytes(12) + lib[at + 16:]


def get_pid(lib):
    """The process id in an install library's field, or None when it holds none (all zero, as the kit ships it)."""
    at = pid_field(lib)
    v = struct.unpack_from("<I", lib, at)[0]
    return v if v and not any(lib[at + 4:at + 16]) else None


# ---------------------------------------------------------------- command line
def main(argv):
    if len(argv) >= 2 and argv[0] == "keygen":
        import secrets
        p = Path(argv[1])
        if p.exists():
            raise SystemExit("STOP: %s exists; a key is not overwritten" % p)
        seed = secrets.token_bytes(32)
        p.write_text(seed.hex() + "\n", encoding="ascii")
        print("public key: " + public_key(seed).hex())
        return 0
    if len(argv) >= 2 and argv[0] == "pub":
        print(public_key(bytes.fromhex(Path(argv[1]).read_text().strip())).hex())
        return 0
    if len(argv) >= 6 and argv[0] == "build" and "-k" in argv and "-o" in argv:
        seed = bytes.fromhex(Path(argv[argv.index("-k") + 1]).read_text().strip())
        out = Path(argv[argv.index("-o") + 1])
        src = json.loads(Path(argv[1]).read_text(encoding="utf8"))
        if "--try" in argv:
            src["try"] = True
        data = build(src, seed)
        tmp = out.with_name(out.name + ".new")                           # whole or not at all
        tmp.write_bytes(data)
        if tmp.read_bytes() != data:
            raise SystemExit("STOP: %s did not read back as written" % tmp)
        tmp.replace(out)
        print("%s: %d bytes, bundle %s, signed by key %s%s" % (out, len(data), data[24:40].hex(), data[112:120].hex(),
                                                       ", a TRY-OUT bundle (the RAM-only gate applies it; the installed loader does not)"
                                                       if struct.unpack_from("<I", data, 72)[0] & FLAG_TRY else ""))
        if FORMAT_TAG_IS_DRAFT:
            print("NOTE: the format tag is still the DRAFT one. This bundle will not verify once the final tag is set: for tests only.")
        return 0
    if len(argv) >= 2 and argv[0] == "inspect":
        print(json.dumps(inspect(Path(argv[1]).read_bytes()), indent=1))
        return 0
    if len(argv) >= 6 and argv[0] == "check" and "-p" in argv and "--policy" in argv:
        policy = json.loads(Path(argv[argv.index("--policy") + 1]).read_text(encoding="utf8"))
        e = check(Path(argv[1]).read_bytes(), bytes.fromhex(argv[argv.index("-p") + 1]), policy)
        print("%d %s" % (e, REASONS[e]))
        return 0 if e == 0 else 1
    if len(argv) >= 5 and argv[0] == "setkey" and ("-p" in argv or "-k" in argv) and "-o" in argv:
        pub = bytes.fromhex(argv[argv.index("-p") + 1]) if "-p" in argv else public_key(bytes.fromhex(Path(argv[argv.index("-k") + 1]).read_text().strip()))
        try:
            lib = set_key(Path(argv[1]).read_bytes(), pub)
        except ValueError as e:
            raise SystemExit("STOP: %s: %s" % (argv[1], e))
        out = Path(argv[argv.index("-o") + 1])
        out.write_bytes(lib)
        if get_key(out.read_bytes()) != pub:
            raise SystemExit("STOP: %s did not read back with the key" % out)
        print("%s: the library with card key %s in its key field" % (out, key_id(pub).hex()))
        return 0
    if len(argv) >= 5 and argv[0] == "setpid" and "-o" in argv:
        try:
            lib = set_pid(Path(argv[1]).read_bytes(), int(argv[2]))
        except ValueError as e:
            raise SystemExit("STOP: %s: %s" % (argv[1], e))
        out = Path(argv[argv.index("-o") + 1])
        out.write_bytes(lib)
        if get_pid(out.read_bytes()) != int(argv[2]):
            raise SystemExit("STOP: %s did not read back with the process id" % out)
        print("%s: the install library with process id %s in its process-id field" % (out, argv[2]))
        return 0
    if len(argv) >= 2 and argv[0] == "getkey":
        try:
            pub = get_key(Path(argv[1]).read_bytes())
        except ValueError as e:
            raise SystemExit("STOP: %s: %s" % (argv[1], e))
        print("card key %s" % key_id(pub).hex() if pub else "no card key set (as the kit ships it)")
        return 0 if pub else 1
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
