# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
"""Reference vectors for the Rust bundle crate, made by running the loader's own tool (loader/tools/alb.py) on the sources
and the damaged files of the loader's own format test (loader/tests/test_alb.py). That test sets alb.py against the
camera-side check (loader/core/alb.c); these vectors set the Rust crate against alb.py on the same cases and more.

Usage (from the repository's root): python -B crates/bundle/tests/vectors/make_vectors.py crates/bundle/tests/vectors/alb_1.json

What is in the file:
  numbers    every number and name of the format, as alb.py has them
  keys       two test seeds (made up, the loader test's own), their public halves and key ids
  ed25519    RFC 8032's test vectors, signatures alb.py made, and what its verify says of changed ones and of odd keys
  bundles    sources, each with the seed it is signed with, and the SHA-256 and length of what alb.py builds, and its inspect
  cases      a file and what alb.py's check says of it under a policy: a bundle as built, or one with a few bytes changed
             (given as the runs of bytes that differ from the bundle, so the file is small)
  key_field  a made-up library with a key field, with and without a key
Nothing here is a camera's: the seeds are test seeds, the addresses are the loader test's made-up ones.
"""
import hashlib
import json
import random
import struct
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
sys.dont_write_bytecode = True
sys.path.insert(0, str(REPO / "loader" / "tools"))
sys.path.insert(0, str(REPO / "loader" / "tests"))
import alb                      # noqa: E402
import test_alb as T            # noqa: E402

OUT = Path(sys.argv[1])
SEEDS = {"1": T.SEED1, "2": T.SEED2}
PUBS = {"1": T.PUB1, "2": T.PUB2}
POLICIES = {"api2": T.POLICY, "api3": T.POLICY3, "api3r": T.POLICY3R, "api4": dict(T.POLICY, core_api=4),
            "api4r": dict(T.POLICY, core_api=4, try_ok=1)}
V = {"made_from": "loader/tools/alb.py, on the sources and damaged files of loader/tests/test_alb.py"}

# ---------------------------------------------------------------- the numbers
V["numbers"] = {k: getattr(alb, k) for k in (
    "BLOCK", "MAJOR", "MINOR", "MAX_FILE", "MAX_INDEX", "MAX_TARGETS", "MAX_MODULES", "MAX_WS", "MAX_NAMES", "MAX_OPS", "MAX_SITE",
    "MAX_WAIT_MS", "MAX_STEPS", "REGS", "MAX_WHEN", "MAX_CHOICE", "MAX_CHECK", "H_USED", "I_HEAD", "T_SIZE", "T_USED", "M_SIZE", "M_USED",
    "W_SIZE", "N_SIZE", "S_HEAD", "S_USED", "O_HEAD", "NONE", "FLAG_DISABLED", "FLAG_TRY", "OPF_REL", "OPF_CHECK", "TREE_ROOT",
    "CLASSES", "KINDS", "WHEN", "SPACES", "OPS", "CHECKS", "REASONS")}
V["numbers"].update(MAGIC=alb.MAGIC.hex(), FORMAT_TAG=alb.FORMAT_TAG.hex(), KEY_FIELD_MARK=alb.KEY_FIELD_MARK.hex(),
                    TEXT_OK=bytes(sorted(alb.TEXT_OK)).decode("ascii"))

# ---------------------------------------------------------------- keys and signatures
V["keys"] = {n: {"seed": SEEDS[n].hex(), "public": PUBS[n].hex(), "key_id": alb.key_id(PUBS[n]).hex()} for n in SEEDS}
RFC = [("9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60", "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a", "",
        "e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e065224901555fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b"),
       ("4ccd089b28ff96da9db6c346ec114e0f5b8a319f35aba624da8cf6ed4fb8a6fb", "3d4017c3e843895a92b70aa74d1b7ebc9c982ccf2ec4968cc0cd55f12af4660c", "72",
        "92a009a9f0d4cab8720e820b5f642540a2b27b5416503f8fb3762223ebdb69da085ac1e43e15996e458f3613d0f11d8c387b2eaeb4302aeeb00d291612bb0c00"),
       ("c5aa8df43f9f837bedb7442f31dcb7b166d38535076f094b85ce3a2e0b4458f7", "fc51cd8e6218a1a38da47ed00230f0580816ed13ba3303ac5deb911548908025", "af82",
        "6291d657deec24024827e69c3abe01a30ce548a284743a445e3680d7db5ac3ac18ff9b538d16f290ae67f760984dc6594a7c15e9716ed28dc027beceea1ec40a")]
for s, p, m, g in RFC:
    assert alb.public_key(bytes.fromhex(s)).hex() == p and alb.sign(bytes.fromhex(s), bytes.fromhex(m)).hex() == g
rng = random.Random(25519)
signed = []
for i in range(24):
    seed = bytes(rng.randrange(256) for _ in range(32))
    msg = bytes(rng.randrange(256) for _ in range(rng.choice([0, 1, 31, 32, 33, 64, 100, 4096])))
    signed.append({"seed": seed.hex(), "public": alb.public_key(seed).hex(), "msg": msg.hex(), "sig": alb.sign(seed, msg).hex()})
seed = bytes.fromhex(signed[0]["seed"])
pub, msg = alb.public_key(seed), bytes(range(64))
sig = alb.sign(seed, msg)
flip = lambda b, i: bytes(x ^ (1 << (i % 8)) if j == i // 8 else x for j, x in enumerate(b))      # noqa: E731
odd = [("one bit of the signature (bit %d)" % i, pub, msg, flip(sig, i)) for i in range(0, 512, 7)]
odd += [("one bit of the key (bit %d)" % i, flip(pub, i), msg, sig) for i in range(0, 256, 3)]
odd += [("one bit of the message (bit %d)" % i, pub, flip(msg, i), sig) for i in range(0, 512, 11)]
high = sig[:32] + ((int.from_bytes(sig[32:], "little") + alb._q) % (1 << 256)).to_bytes(32, "little")
odd += [("the signature in its second form (s + the group order)", pub, msg, high), ("a byte added to the message", pub, msg + b"\0", sig),
        ("the message a byte short", pub, msg[:-1], sig), ("another key", bytes.fromhex(signed[1]["public"]), msg, sig),
        ("a 31-byte key", pub[:31], msg, sig), ("a 63-byte signature", pub, msg, sig[:63]), ("the sound one", pub, msg, sig)]
# Odd keys: the point (0, 1) in its proper spelling, and spellings that are no point's proper one.
ident = (1).to_bytes(32, "little")
zero_sig = ident + bytes(32)
odd += [("the key (0, 1) with the signature (0, 1), 0: the equation holds", ident, msg, zero_sig),
        ("the key (0, 1) with a real signature", ident, msg, sig),
        ("a key whose y is p + 1 (the same point as y = 1, spelt improperly)", (alb._p + 1).to_bytes(32, "little"), msg, zero_sig),
        ("a key with y = 1 and the sign bit set (x = 0 has no negative)", (1 | (1 << 255)).to_bytes(32, "little"), msg, zero_sig),
        ("a key that is no point (y = 2)", (2).to_bytes(32, "little"), msg, sig)]
V["ed25519"] = {"rfc8032": [{"seed": s, "public": p, "msg": m, "sig": g} for s, p, m, g in RFC], "signed": signed,
                "verify": [{"what": w, "public": p.hex(), "msg": m.hex(), "sig": g.hex(), "ok": alb.verify(p, m, g)} for w, p, m, g in odd]}

# ---------------------------------------------------------------- bundles
BUNDLES, BYTES = {}, {}


def bundle(name, source, seed="1"):
    data = alb.build(source, SEEDS[seed])
    assert alb.build(source, SEEDS[seed]) == data
    BUNDLES[name] = {"source": source, "seed": seed, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(), "inspect": alb.inspect(data)}
    BYTES[name] = data
    return data


s1, s2, small, og = T.sources()
b1, b2, b3 = bundle("b1", s1), bundle("b2", s2), bundle("b3", T.choice_source())
# Core API 4: the coprocessor's space with a compiled check, a guard in the av-cam image, a pointer that only checks, numbers
# given as plain JSON numbers, a bundle id of the source's own, the wake mark, an empty "when" list, and a second key.
api4 = {"sequence": 11, "made_utc": 1765600000, "bundle_id": "00112233445566778899aabbccddeeff", "targets": [
    {"model": T.A7IV[0], "firmware": T.A7IV[1], "core_api_min": 4, "modules": [
        {"name": "words", "version": 2, "when": ["session", "wake"], "ops": [
            {"op": "check", "space": "cp", "check": "dmm_units_free", "bytes": "0102030405060708"},
            {"op": "guard", "space": "avcam", "addr": 4096, "bytes": "deadbeef"},
            {"op": "guard", "space": "cp", "addr": "0x1500000", "bytes": "00"},
            {"op": "write", "space": "cp", "addr": 0x1500010, "old": "0000", "new": "0102"},
            {"op": "write", "space": "cp", "addr": "0x1500012", "old": "0000", "new": "0304"},
            {"op": "write", "space": "cp", "addr": "0x1500020", "old": "00", "new": "05"}]},
        {"name": "ptr-check", "class": "code", "kind": "app-code", "ops": [
            {"op": "ptr", "space": "app", "file": "appFw.so", "addr": "0x5a00000", "old": {"off": 0}, "new": {"file": "libmpr.so", "off": "0x20"}, "check": True},
            {"op": "tree", "space": "app", "file": "appFw.so", "addr": "0x7614208", "key": -1, "old": "0xffffffff", "new": 7},
            {"op": "wait", "ms": 1000}]}]}]}
b4 = bundle("api4", api4)
bundle("api4-key2", api4, "2")
VARIANTS = {}


def variant(name, change, base=None):
    s = json.loads(json.dumps(base if base is not None else {"sequence": 1, "made_utc": 1, "targets": [
        {"model": T.A7IV[0], "firmware": T.A7IV[1], "core_api_min": 1, "modules": [dict(small)]}]}))
    change(s)
    VARIANTS[name] = bundle(name, s)
    return VARIANTS[name]


def two_same(s):
    s["targets"].append(dict(s["targets"][0]))


def when_after(s):
    m = s["targets"][0]["modules"][0]
    m["ops"] = m["ops"][1:2] + m["ops"][0:1] + m["ops"][2:]


def short_second(s):
    w = s["targets"][0]["modules"][1]["ops"][0]
    w["bytes"] = w["bytes"][:16]


variant("two-same", two_same)
variant("other-body", lambda s: s["targets"][0].__setitem__("model", "ILCE-1"))
variant("need-newer", lambda s: s["targets"][0].__setitem__("core_api_min", 5))
variant("off-window", lambda s: s["targets"][0].__setitem__("modules", [{"name": "low", "ops": [{"op": "write", "space": "cp", "addr": "0x10", "old": "00", "new": "01"}]}]))
variant("other-file", lambda s: s["targets"][0].__setitem__("modules", [{"name": "im", "ops": [{"op": "write", "space": "app", "file": "im.elf", "addr": "0x10", "old": "00", "new": "01"}]}]))
variant("switched-off", lambda s: s.__setitem__("disabled", True))
variant("try", lambda s: s.__setitem__("try", True))
variant("try-off", lambda s: s.update({"try": True, "disabled": True}))
variant("api3", lambda s: s["targets"][0].__setitem__("core_api_min", 3))
variant("try-api3", lambda s: (s.__setitem__("try", True), s["targets"][0].__setitem__("core_api_min", 3)))
bundle("choice-same", T.choice_source(((1, 4898), (1, 4898))))
variant("choice-short", short_second, T.choice_source())
variant("when-after", when_after, T.choice_source())
variant("when-space", lambda s: s["targets"][0]["modules"][0]["ops"].__setitem__(0, {"op": "when", "space": "cp", "addr": "0x108000", "bytes": "01", "choice": 1}),
        T.choice_source())
bundle("when-second", T.choice_source(extra_when={"op": "when", "space": "app", "file": "appFw.so", "addr": "0x7face08", "bytes": "7c000000", "choice": 2}))
V["bundles"] = BUNDLES
V["policies"] = POLICIES

# ---------------------------------------------------------------- cases
CASES = []


def diff(base, final):
    """The runs of bytes in which `final` differs from `base` (runs less than 8 bytes apart are one), and its length."""
    runs, n = [], min(len(base), len(final))
    i = 0
    while i < n:
        if base[i] != final[i]:
            j, last = i, i
            while j < n and j - last < 8:
                if base[j] != final[j]:
                    last = j
                j += 1
            runs.append([i, final[i:last + 1].hex()])
            i = last + 1
        else:
            i += 1
    if len(final) > len(base):
        runs.append([len(base), final[len(base):].hex()])
    return runs


def case(what, base, final, pub="1", policy="api2", want=None):
    final = bytes(final)
    try:
        got = alb.check(final, PUBS[pub], POLICIES[policy])
    except Exception as exc:                                  # the tool's own check must answer every file
        raise SystemExit("alb.check raised on %r: %r" % (what, exc))
    if want is not None and got != alb.E[want]:
        raise SystemExit("%s: alb.py says %s, the loader's test says %s" % (what, alb.REASONS[got], want))
    CASES.append({"what": what, "base": base, "diff": diff(BYTES[base], final), "len": len(final), "pub": pub, "policy": policy,
                  "reason": got, "name": alb.REASONS[got], "sha256": hashlib.sha256(final).hexdigest()})


def dmg(base, edits, mend=True, seed=T.SEED1, sections=True):
    d = bytearray(BYTES[base])
    for off, val in edits:
        d[off:off + len(val)] = val
    return bytes(T.fix(d, seed, sections) if mend else d)


for name in BUNDLES:                                          # every bundle as built, under every policy and both keys
    for policy in POLICIES:
        case("%s as built" % name, name, BYTES[name], BUNDLES[name]["seed"], policy)
    case("%s as built, checked with the other key" % name, name, BYTES[name], "2" if BUNDLES[name]["seed"] == "1" else "1")

# The loader test's own case for every reason (its section E), with the reason it expects.
t1, t2, t3 = T.tables(b1), T.tables(b2), T.tables(b3)
sec1 = t1["mods"][0][1]
op2 = sec1 + alb.S_HEAD + alb.O_HEAD + 8
w1, w2 = t3["mods"][0][1] + alb.S_HEAD, t3["mods"][1][1] + alb.S_HEAD
tree1 = w1 + 48 + 40 + 48
ptr1 = tree1 + 48
sig1 = t1["sig"]
p = struct.pack
E = [
    ("SHORT", "cut to two blocks", "b1", b1[:8192], "1"),
    ("MAGIC", "one bit of the magic", "b1", dmg("b1", [(1, b"B")], mend=False), "1"),
    ("VERSION", "minor version 1, signed again", "b1", dmg("b1", [(10, b"\x01")]), "1"),
    ("HEADER", "the reserved header word set, signed again", "b1", dmg("b1", [(76, b"\x01")]), "1"),
    ("SIZE", "one block added at the end", "b1", b1 + bytes(4096), "1"),
    ("PADDING", "a byte in the header's zero part, signed again", "b1", dmg("b1", [(300, b"\x01")]), "1"),
    ("PADDING", "a byte after the signature", "b1", dmg("b1", [(sig1 + 100, b"\x01")], mend=False), "1"),
    ("KEY", "signed by another key, its own key id", "b1", dmg("b1", [(112, alb.key_id(T.PUB2))], seed=T.SEED2), "1"),
    ("SIGNATURE", "one bit of the signature", "b1", dmg("b1", [(sig1 + 5, bytes([b1[sig1 + 5] ^ 4]))], mend=False), "1"),
    ("SIGNATURE", "the sequence number changed, not signed again", "b1", dmg("b1", [(40, b"\x09")], mend=False), "1"),
    ("SIGNATURE", "signed by another key, with the first key's id", "b1", b1[:sig1] + alb.sign_header(T.SEED2, b1[:4096]) + b1[sig1 + 64:], "1"),
    ("SIGNATURE", "signed over the header alone, without the format tag", "b1", b1[:sig1] + alb.sign(T.SEED1, b1[:4096]) + b1[sig1 + 64:], "1"),
    ("SIGNATURE", "signed with another format tag", "b1", b1[:sig1] + alb.sign(T.SEED1, T.OTHER_TAG + b1[:4096]) + b1[sig1 + 64:], "1"),
    ("KEY", "the key named without the format tag, signed again", "b1", dmg("b1", [(112, alb.sha256(T.PUB1)[:8])]), "1"),
    ("INDEX_HASH", "one byte of the index, hashes left", "b1", dmg("b1", [(t1["t"] + 2, b"X")], mend=False), "1"),
    ("INDEX_LAYOUT", "a table offset moved, all made good", "b1", dmg("b1", [(t1["ix"] + 20, p("<I", 136))]), "1"),
    ("LIMIT", "17 bodies claimed", "b1", dmg("b1", [(t1["ix"], p("<I", 17))]), "1"),
    ("TEXT", "a '!' in the model name", "b1", dmg("b1", [(t1["t"], b"!")]), "1"),
    ("TARGET", "a body's module count past the table", "b1", dmg("b1", [(t1["t"] + 56, p("<I", 60))]), "1"),
    ("TARGET", "the same body twice", "two-same", VARIANTS["two-same"], "1"),
    ("MODULE", "module class 2", "b1", dmg("b1", [(t1["m"] + 28, b"\x02")]), "1"),
    ("MODULE", "a code kind in a data-only module", "b1", dmg("b1", [(t1["m"] + 29, b"\x02")]), "1"),
    ("WRITESET", "space 9 in a write-set record", "b1", dmg("b1", [(t1["w"], p("<I", 9))]), "1"),
    ("SECTION_PLACE", "a section one block further than it is", "b1", dmg("b1", [(t1["m"] + 40, p("<Q", sec1 + 4096))]), "1"),
    ("NO_TARGET", "a bundle for another body only", "other-body", VARIANTS["other-body"], "1"),
    ("CORE_API", "needs core interface 5", "need-newer", VARIANTS["need-newer"], "1"),
    ("DISABLED", "the switch-off flag", "switched-off", VARIANTS["switched-off"], "1"),
    ("SECTION_HASH", "one byte of a section, hashes left", "b1", dmg("b1", [(sec1 + 70, b"\x55")], mend=False), "1"),
    ("SECTION_HASH", "one byte of ANOTHER body's module, hashes left", "b2", dmg("b2", [(t2["mods"][0][1] + 11, b"U")], mend=False), "1"),
    ("SECTION", "section magic ALM2, all made good", "b1", dmg("b1", [(sec1 + 3, b"2")]), "1"),
    ("OP", "record kind 99", "b1", dmg("b1", [(sec1 + alb.S_HEAD, p("<H", 99))]), "1"),
    ("OP", "a write of 5000 bytes claimed", "b1", dmg("b1", [(op2 + 16, p("<I", 5000))]), "1"),
    ("OP_SPACE", "space 7 in a record", "b1", dmg("b1", [(sec1 + alb.S_HEAD + 2, p("<H", 7))]), "1"),
    ("OP_SPACE", "a register used with no RESOLVE before", "b1", dmg("b1", [(op2 + 4, p("<I", 1))]), "1"),
    ("OP_OUTSIDE", "a write moved out of its write-set", "b1", dmg("b1", [(op2 + 8, p("<Q", 0x1500000))]), "1"),
    ("POLICY", "a write below the coprocessor window", "off-window", VARIANTS["off-window"], "1"),
    ("POLICY", "a write in a file this core does not permit", "other-file", VARIANTS["other-file"], "1"),
    ("CHOICE", "two modules of one choice with the same WHEN bytes", "choice-same", BYTES["choice-same"], "1"),
    ("CHOICE", "two modules of one choice, WHEN at two places, all made good", "b3", dmg("b3", [(w2 + 8, p("<Q", 0x7face10))]), "1"),
    ("CHOICE", "two modules of one choice, WHEN of two lengths", "choice-short", VARIANTS["choice-short"], "1"),
    ("OP", "a WHEN after another record", "when-after", VARIANTS["when-after"], "1"),
    ("OP", "a WHEN in the coprocessor's space", "when-space", VARIANTS["when-space"], "1"),
    ("OP", "a second WHEN of a module naming a choice", "when-second", BYTES["when-second"], "1"),
    ("OP", "a WHEN of 65 bytes claimed, all made good", "b3", dmg("b3", [(w1 + 16, p("<I", 65))]), "1"),
    ("OP", "a WHEN with a flag, all made good", "b3", dmg("b3", [(w1 + 4, p("<I", 1))]), "1"),
    ("OP", "a WHEN naming choice 256, all made good", "b3", dmg("b3", [(w1 + 24, p("<I", 256))]), "1"),
    ("OP", "a TREE record of 5 bytes claimed, all made good", "b3", dmg("b3", [(tree1 + 16, p("<I", 5))]), "1"),
    ("OP", "a TREE record with a flag, all made good", "b3", dmg("b3", [(tree1 + 4, p("<I", 2))]), "1"),
    ("OP", "a PTR record of 4 bytes claimed, all made good", "b3", dmg("b3", [(ptr1 + 16, p("<I", 4))]), "1"),
    ("OP_SPACE", "a PTR value naming a file past the name table, all made good", "b3", dmg("b3", [(ptr1 + 32 + 16, p("<I", 9))]), "1"),
    ("OP_SPACE", "a PTR value's zero word set, all made good", "b3", dmg("b3", [(ptr1 + 32 + 4, p("<I", 1))]), "1"),
    ("OP_OUTSIDE", "a TREE container moved out of its write-set, all made good", "b3", dmg("b3", [(tree1 + 8, p("<Q", 0x7614200))]), "1"),
]
for want, what, base, final, pub in E:
    case(what, base, final, pub, "api2", want)
case("checked with another camera's key", "b1", b1, "2", "api2", "KEY")
# The try-out flag, for the three kinds of core (the loader test's section E3).
flag4, flag6 = dmg("b1", [(72, p("<I", 4))]), dmg("b1", [(72, p("<I", 6))])
for base, final, r2, r3, r3r, what in (("b1", b1, "OK", "OK", "OK", "a plain bundle"),
                                       ("try", VARIANTS["try"], "HEADER", "TRY", "OK", "a try-out bundle"),
                                       ("try-off", VARIANTS["try-off"], "HEADER", "DISABLED", "DISABLED", "a try-out bundle that is also switched off"),
                                       ("api3", VARIANTS["api3"], "CORE_API", "OK", "OK", "a plain bundle that needs core API 3"),
                                       ("try-api3", VARIANTS["try-api3"], "HEADER", "TRY", "OK", "a try-out bundle that needs core API 3"),
                                       ("b1", flag4, "HEADER", "HEADER", "HEADER", "an unknown flag (4), signed again"),
                                       ("b1", flag6, "HEADER", "HEADER", "HEADER", "TRY with an unknown flag (6), signed again")):
    for policy, want in (("api2", r2), ("api3", r3), ("api3r", r3r)):
        case("%s, for a core of %s" % (what, policy), base, final, "1", policy, want)
case("a compiled check, for a core of before core API 4 (made to need only 3)", "api4",
     dmg("api4", [(T.tables(b4)["t"] + 48, p("<I", 3))]), "1", "api3")

# Random damages, as the loader test's section F: one to three places, a byte or a small number; half of them with the hashes and
# the signature made good again, so the damage reaches the inner checks. What alb.py says of each is the vector.
rng = random.Random(20261214)
for base in ("b1", "b2", "b3", "api4"):
    data, t = BYTES[base], T.tables(BYTES[base])
    spots = [(0, 120), (4096, 4096 + t["index_bytes"]), (t["sig"], t["sig"] + 64)] + [(off, off + n) for _, off, n in t["mods"]]
    for k in range(260):
        d = bytearray(data)
        for _ in range(rng.choice([1, 1, 1, 2, 3])):
            a, b = rng.choice(spots) if rng.random() < 0.9 else (0, len(d))
            at = rng.randrange(a, b)
            kind = rng.random()
            if kind < 0.4:
                d[at] ^= 1 << rng.randrange(8)
            elif kind < 0.7:
                d[at] = rng.randrange(256)
            else:
                val = p("<I", rng.choice([0, 1, 2, 3, 4, 7, 8, 9, 16, 63, 64, 65, 255, 256, 4095, 4096, 4097, 0x7FFFFFFF, 0xFFFFFFFF]))
                d[at & ~3:(at & ~3) + 4] = val
        mend = rng.random() < 0.5
        if mend:
            try:
                d = T.fix(d, T.SEED1, rng.random() < 0.8)
            except Exception:                                 # a damage the test's own mending cannot follow: left as it is
                mend = False
        if len(d) > alb.MAX_FILE:
            continue
        case("%s, random damage %d%s" % (base, k, ", made good again" if mend else ""), base, d, "1", rng.choice(["api2", "api3", "api3r", "api4"]))
V["cases"] = CASES
seen = sorted({c["name"] for c in CASES})
missing = [r for r in alb.REASONS if r not in seen]
if missing:
    raise SystemExit("no case gives %s" % missing)

# ---------------------------------------------------------------- the key field
lib = bytes((i * 29 + 7) & 0xFF for i in range(300)) + alb.KEY_FIELD_MARK + bytes(32) + bytes((i * 3) & 0xFF for i in range(200))
keyed = alb.set_key(lib, T.PUB1)
assert alb.get_key(lib) is None and alb.get_key(keyed) == T.PUB1 and alb.key_field(lib) == 316
V["key_field"] = {"library": lib.hex(), "offset": alb.key_field(lib), "keyed_sha256": hashlib.sha256(keyed).hexdigest(),
                  "refused": [{"what": "no key field", "library": bytes(100).hex()},
                              {"what": "two key fields", "library": (lib + lib).hex()},
                              {"what": "a mark too close to the end", "library": (bytes(10) + alb.KEY_FIELD_MARK + bytes(31)).hex()}]}
for r in V["key_field"]["refused"]:
    try:
        alb.key_field(bytes.fromhex(r["library"]))
        raise SystemExit("alb.py takes: " + r["what"])
    except ValueError:
        pass

OUT.parent.mkdir(parents=True, exist_ok=True)
OUT.write_text(json.dumps(V, indent=1, sort_keys=False) + "\n", encoding="utf-8", newline="\n")
count = {}
for c in CASES:
    count[c["name"]] = count.get(c["name"], 0) + 1
print("wrote %s, %d bytes: %d bundles, %d cases (%s)" % (OUT, OUT.stat().st_size, len(BUNDLES), len(CASES),
                                                         ", ".join("%s %d" % (k, v) for k, v in sorted(count.items(), key=lambda x: -x[1]))))
