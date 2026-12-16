# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
"""Reference vectors for the Rust engine, made by running the A7 IV kit's own Python code (kit 2.4): ct1_common.py,
ct6_level1_run.py, one_session.py and the vendored Sony-PMCA-RE. Nothing is sent to any device. Output: one JSON file.

Usage: python -I -B make_vectors.py <kit root> <out.json>
"""
import hashlib
import json
import struct
import sys
import types
from pathlib import Path

KIT = Path(sys.argv[1])
OUT = Path(sys.argv[2])
TOOLS = KIT / "windows" / "tools"
sys.path.insert(0, str(TOOLS / "camera_tests" / "CT1_usb_first_contact"))
sys.path.insert(0, str(TOOLS / "camera_tests" / "CT6_memory_read_check"))
sys.path.insert(0, str(TOOLS / "third_party" / "sony-pmca-re"))

# PMCA-RE imports SHA256 from pycryptodome; a machine may have none. hashlib gives the same digest.
crypto_mod = types.ModuleType("Crypto")
hash_mod = types.ModuleType("Crypto.Hash")
sha_mod = types.ModuleType("Crypto.Hash.SHA256")
sha_mod.new = lambda data=b"": hashlib.sha256(data)
crypto_mod.Hash = hash_mod
hash_mod.SHA256 = sha_mod
sys.modules.update({"Crypto": crypto_mod, "Crypto.Hash": hash_mod, "Crypto.Hash.SHA256": sha_mod})

import ct1_common as c                       # noqa: E402
import ct6_level1_run as R                   # noqa: E402
from pmca.usb import constants, crypto       # noqa: E402
from pmca.usb.sony import SonySenserAuthDevice  # noqa: E402

V = {"made_from": "A7 IV kit 2.4: ct1_common.py, ct6_level1_run.py, Sony-PMCA-RE (vendored)", "sections": {}}
S = V["sections"]

# A made-up library (no camera code): 300 bytes of a pattern. The guard pins it by SHA-256.
LIB = bytes((i * 7 + 3) & 0xFF for i in range(300))
R.LIB_SHA256 = c.sha256(LIB)
S["library"] = {"hex": LIB.hex(), "sha256": R.LIB_SHA256}

# 1. The 12-byte header.
S["header"] = [{"size": s, "pfunc": p, "sequence": q, "response": r,
                "hex": struct.pack(c.SENSER_HEADER, s, p, q, 0, 0, 0, r).hex()}
               for s, p, q, r in [(0, 0x40, 1, 0), (4, 0x40, 2, 0), (0x12345678, 0xFF01, 0xFFFF, 1), (303 + 4, 0x40, 7, 0)]]

# 2. The paths and commands the step runner uses.
S["constants"] = {"known_path": R.KNOWN_PATH.decode(), "lib_path": R.LIB_PATH.decode(), "result_path": R.RESULT_PATH.decode(),
                  "busy_path": R.BUSY_PATH.decode(), "set_file_path": R.SET_FILE_PATH, "get_file2": R.GET_FILE2,
                  "set_file2": R.SET_FILE2, "file_delete2": R.FILE_DELETE2, "jiritsu_mount": R.JIRITSU_MOUNT,
                  "category": 0x1001, "pfunc_adjust": c.PFUNC_ADJUST}

# 3. The allow-list: every rule the step runner uses, and every refusal its own self-test lists.
rules = R.rules(LIB)
cases = [("select the known file", R.SET_FILE_PATH, b"\x00" + R.KNOWN_PATH),
         ("select the library path", R.SET_FILE_PATH, b"\x00" + R.LIB_PATH),
         ("select the result path", R.SET_FILE_PATH, b"\x00" + R.RESULT_PATH),
         ("select the busy path", R.SET_FILE_PATH, b"\x00" + R.BUSY_PATH),
         ("read the selected file", R.GET_FILE2, b"\x00\xff\x00"),
         ("write the pinned library", R.SET_FILE2, b"\x00\xff\x00" + LIB),
         ("delete the selected file", R.FILE_DELETE2, b"\x00\xff"),
         ("mount", R.JIRITSU_MOUNT, b"\x00\x00"),
         ("unmount", R.JIRITSU_MOUNT, b"\x00\x01")]
classify = []
for name, code, payload in cases:
    body = struct.pack("<HH", 0x1001, code) + payload
    classify.append({"what": name, "pfunc": c.PFUNC_ADJUST, "body": body.hex(), "allowed": c.classify_service_packet(c.PFUNC_ADJUST, body, rules)})
other = bytearray(LIB)
other[len(other) // 2] ^= 1
for name, pfunc, cat, code, payload in (
        ("the library with one bit changed", c.PFUNC_ADJUST, 0x1001, R.SET_FILE2, b"\x00\xff\x00" + bytes(other)),
        ("any other file content", c.PFUNC_ADJUST, 0x1001, R.SET_FILE2, b"\x00\xff\x00hello"),
        ("a write with the code in its short form", c.PFUNC_ADJUST, 0x1001, 0x0010, b"\x00\xff\x00" + LIB),
        ("a write to the memory card", c.PFUNC_ADJUST, 0x1001, R.SET_FILE2, b"\x01\xff\x00" + LIB),
        ("a path off the list", c.PFUNC_ADJUST, 0x1001, R.SET_FILE_PATH, b"\x00../../etc/passwd"),
        ("delete with another selector", c.PFUNC_ADJUST, 0x1001, R.FILE_DELETE2, b"\x00\x04"),
        ("the older delete command", c.PFUNC_ADJUST, 0x1001, 0x4009, b"\x00\x02"),
        ("JIRITSU_MOUNT on the memory card", c.PFUNC_ADJUST, 0x1001, R.JIRITSU_MOUNT, b"\x01\x00"),
        ("JIRITSU_MOUNT with an empty payload", c.PFUNC_ADJUST, 0x1001, R.JIRITSU_MOUNT, b""),
        ("JIRITSU_MOUNT with a 1-byte payload", c.PFUNC_ADJUST, 0x1001, R.JIRITSU_MOUNT, b"\x00"),
        ("JIRITSU_MOUNT with a 3-byte payload", c.PFUNC_ADJUST, 0x1001, R.JIRITSU_MOUNT, b"\x00\x00\x00"),
        ("format of the service partition", c.PFUNC_ADJUST, 0x1001, 0x4003, b"\x00"),
        ("the mode command", c.PFUNC_ADJUST, 0x1001, 0x4001, b"\x01\x01"),
        ("the start command", c.PFUNC_ADJUST, 0x1001, 0x4004, b"\x00"),
        ("firmware through the service route", c.PFUNC_ADJUST, 0x1001, 0x4006, b"\x00"),
        ("backup write", c.PFUNC_ADJUST, 0x0603, 2, b"\xf2\x1b\xcf\x02\x02"),
        ("coprocessor flash write", c.PFUNC_ADJUST, 0x060B, 2, b"\x00" * 8),
        ("coprocessor debug write", c.PFUNC_ADJUST, 0x060B, 0x82, b"\x00" * 8),
        ("firmware update", 0x20, 0, 0, b""),
        ("a body shorter than four bytes", c.PFUNC_ADJUST, None, None, b"\x01\x10")):
    body = payload if cat is None else struct.pack("<HH", cat, code) + payload
    try:
        c.classify_service_packet(pfunc, body, rules)
        raise SystemExit("the kit allows: " + name)
    except c.GuardRefusal:
        classify.append({"what": name, "pfunc": pfunc, "body": body.hex(), "allowed": None})
S["classify"] = classify


# 4. The answer reader: what it asks the driver for, and what it returns.
class Feed:
    def __init__(self, transfers):
        self.transfers = list(transfers)
        self.asked = []

    def read(self, n):
        self.asked.append(n)
        if not self.transfers:
            return b""
        t = self.transfers.pop(0)
        if len(t) > n:
            raise SystemExit("vector bug: a transfer longer than the read")
        return t


def hdr(size, seq, response=0, pfunc=0x40):
    return struct.pack(c.SENSER_HEADER, size, pfunc, seq, 0, 0, 0, response)


big = bytes((i * 13) & 0xFF for i in range(0x8000 + 700))
huge = bytes((i * 31 + 5) & 0xFF for i in range(0x100000 + 1000))
answers = [
    ("a status only", 3, [hdr(4, 3), b"\x00\x00\x00\x00"]),
    ("a status and data in one run", 5, [hdr(4 + 600, 5), b"\x00\x00\x00\x00" + bytes(range(256)) * 2 + bytes(88)]),
    ("an empty answer with response 1", 9, [hdr(0, 9, 1)]),
    ("zero-length packets before the header", 2, [b"", b"", hdr(4, 2), b"\x06\x00\x00\x10"]),
    ("data longer than one 32 KB read", 4, [hdr(len(big), 4), big[:0x8000], big[0x8000:]]),
    ("data over one megabyte, in two parts", 6, [hdr(len(huge), 6)] + [huge[i:i + 0x8000] for i in range(0, 0x100000, 0x8000)]
     + [hdr(len(huge), 6), huge[0x100000:]]),
    ("the wrong sequence", 8, [hdr(4, 7), b"\x00\x00\x00\x00"]),
    ("a short header", 1, [b"\x04\x00\x00"]),
    ("a stall", 1, [hdr(10, 1), b"\x00\x00\x00\x00", b"", b"", b"", b"", b""]),
    ("a part that overruns", 1, [hdr(4, 1), b"\x00" * 8]),
]
PATTERNS = {"a": big, "b": huge}


def spec(t):
    """A transfer as hex, or, when long, as (pattern, start, length) into one of the two patterns."""
    if len(t) <= 4096:
        return t.hex()
    for key, pat in PATTERNS.items():
        i = pat.find(t)
        if i >= 0 and pat[i:i + len(t)] == t:
            return {"pattern": key, "start": i, "len": len(t)}
    raise SystemExit("vector bug: a long transfer from no pattern")


out = []
S["answer_patterns"] = {"a": "byte i = (i * 13) & 0xff, %d bytes" % len(big), "b": "byte i = (i * 31 + 5) & 0xff, %d bytes" % len(huge)}
for name, seq, transfers in answers:
    f = Feed(transfers)
    try:
        resp, data = c.read_service_answer(f, seq)
        out.append({"what": name, "sequence": seq, "transfers": [spec(t) for t in transfers], "asked": f.asked,
                    "response": resp, "data_sha256": hashlib.sha256(data).hexdigest(), "data_len": len(data), "error": None})
    except c.StopTest as e:
        out.append({"what": name, "sequence": seq, "transfers": [spec(t) for t in transfers], "asked": f.asked, "error": str(e)})
# a part can't overrun on a real reader (we never ask for more than owed); the Feed refuses that vector, so drop it if absent
S["answers"] = out


# 5. The guard in a session: a script of commands, the bytes written, and which are refused.
class Wire:
    """A driver that answers every service packet with a status, as the camera does."""

    def __init__(self, statuses):
        self.statuses = list(statuses)
        self.written = []
        self.pending = []

    def getId(self):
        return (0x054C, 0x0336)

    def write(self, data, ep=None):
        self.written.append(bytes(data))
        size, pfunc, seq = struct.unpack_from("<IHH", data, 0)
        status = self.statuses.pop(0)
        self.pending = [hdr(4, seq), struct.pack("<I", status)]

    def read(self, n, ep=None, timeout=None):
        return self.pending.pop(0) if self.pending else b""


class Log:
    def log(self, *a, **k):
        pass

    def say(self, *a, **k):
        pass

    results = {}


class Dev:
    def __init__(self, driver):
        self.driver = driver
        self._sequence = 1

    def sendSenserPacket(self, pFunc, data, oData=None):
        raise SystemExit("not wrapped")


SCRIPTS = [
    ("a normal step", [("select", R.LIB_PATH), ("write", LIB), ("select", R.RESULT_PATH), ("read", None),
                       ("select", R.LIB_PATH), ("delete", None)]),
    ("lazy mount, then unmount", [("select", R.KNOWN_PATH), ("mount", None), ("select", R.KNOWN_PATH), ("read", None), ("unmount", None)]),
    ("a second write", [("select", R.LIB_PATH), ("write", LIB), ("select", R.LIB_PATH), ("write", LIB)]),
    ("a write without selecting the library path", [("select", R.RESULT_PATH), ("write", LIB)]),
    ("a delete after selecting the known file", [("select", R.KNOWN_PATH), ("delete", None)]),
    ("unmount without a mount", [("unmount", None)]),
    ("two mounts", [("mount", None), ("mount", None)]),
    ("a read with no path selected", [("read", None)]),
    ("a read right after a refused packet", [("select", R.KNOWN_PATH), ("write", LIB), ("read", None)]),
]
CODES = {"select": R.SET_FILE_PATH, "read": R.GET_FILE2, "write": R.SET_FILE2, "delete": R.FILE_DELETE2, "mount": R.JIRITSU_MOUNT,
         "unmount": R.JIRITSU_MOUNT}


def payload(op, arg):
    return {"select": lambda: b"\x00" + arg, "read": lambda: b"\x00\xff\x00", "write": lambda: b"\x00\xff\x00" + arg,
            "delete": lambda: b"\x00\xff", "mount": lambda: R.MOUNT_FORM, "unmount": lambda: R.UNMOUNT_FORM}[op]()


scripts = []
for name, script in SCRIPTS:
    wire = Wire([0] * 32)
    dev = Dev(wire)
    guard = R.Guard(dev, Log(), rules, LIB)
    steps = []
    for op, arg in script:
        body = struct.pack("<HH", 0x1001, CODES[op]) + payload(op, arg)
        before = len(wire.written)
        try:
            resp, data = guard.send(c.PFUNC_ADJUST, body)
            steps.append({"op": op, "arg": None if arg is None or op == "write" else arg.decode(), "sent": wire.written[before].hex(),
                          "refused": None})
        except c.GuardRefusal as e:
            steps.append({"op": op, "arg": None if arg is None or op == "write" else arg.decode(), "sent": None, "refused": str(e)})
    scripts.append({"what": name, "steps": steps})
S["guard_scripts"] = scripts

# 6. The login: packet format, the SHA-1 variant, and a whole exchange with made-up keys.
S["auth_packets"] = [{"cmd": cmd, "data": d.hex(), "hex": SonySenserAuthDevice.AuthPacket.pack(cmd=~cmd & 0xffff, salt=0, data=d).hex()}
                     for cmd, d in [(1, b""), (3, b"\x01" + bytes(20)), (5, b"")]]
S["sha1_sony"] = [{"message": m.hex(), "digest": crypto.sha1_faulty(m).hex()}
                  for m in [b"", b"abc", bytes(31), bytes(32), bytes(33), bytes(range(64)), bytes(range(200)), bytes(0x200 + 16)]]

FAKE_SHA1 = [bytes([0x11 * (i + 1)]) * 16 for i in range(3)]
FAKE_SHA256 = [bytes([0x21 * (i + 1)]) * 32 for i in range(3)]
constants.senserKeysSha1, constants.senserKeysSha256 = FAKE_SHA1, FAKE_SHA256


class AuthWire:
    def __init__(self, pid, kind):
        self.pid, self.kind = pid, kind
        self.written, self.vendor = [], []
        self.n = 0

    def getId(self):
        return (0x054C, self.pid)

    def reset(self):
        self.vendor.append(["reset"])

    def vendorRequestOut(self, req, value, index, data=b""):
        self.vendor.append([req, value, index])

    def write(self, data, ep=None):
        self.written.append(bytes(data))

    def read(self, n, ep=None, timeout=None):
        cmd = struct.unpack(">H", self.written[-1][:2])[0]
        cmd = ~cmd & 0xFFFF
        reply = {1: self.kind, 3: 4, 5: 6}[cmd]
        salt = 3
        challenge = bytes((self.n * 17 + i) & 0xFF for i in range(0x200))
        self.n += 1
        data = b"\x01" + bytes(0x1FF) if cmd == 5 else challenge
        return struct.pack(">HH", ~(reply + salt) & 0xFFFF, salt) + data


auth = []
for pid in (0x0336, 0x02A9):
    for kind, label in ((2, "sha1"), (8, "sha256")):
        w = AuthWire(pid, kind)
        a = SonySenserAuthDevice(w)
        a.start()
        a.authenticate()
        a.stop()
        auth.append({"pid": pid, "kind": label, "vendor": w.vendor, "written": [x.hex() for x in w.written]})
S["auth_exchanges"] = {"fake_keys_sha1": [k.hex() for k in FAKE_SHA1], "fake_keys_sha256": [k.hex() for k in FAKE_SHA256],
                       "challenge": "byte i of the n-th reply's data = (n * 17 + i) & 0xff; salt 3; last reply data = 01 then zeros",
                       "runs": auth}

# 7. One session, several libraries: the kit's one_session.py keeps the session's one guard and points it at each step's
#    library in turn (point_at). What may be written then, and what is refused, with the bytes written.
import one_session as osn                    # noqa: E402

PLAN_LIBS = {"a": LIB,
             "b": bytes((i * 11 + 5) & 0xFF for i in range(420)),
             "c": bytes((i * 5 + 9) & 0xFF for i in range(64)),
             "d": bytes((i * 3 + 1) & 0xFF for i in range(5000))}       # over 0x1000: the guard's size rule follows the library
S["plan_libraries"] = {k: {"hex": v.hex(), "sha256": c.sha256(v)} for k, v in PLAN_LIBS.items()}
STEP = lambda k: [("point", k), ("select", R.LIB_PATH), ("write", k), ("select", R.LIB_PATH), ("delete", None)]   # noqa: E731
PLAN_SCRIPTS = [
    ("three libraries, each once, in its turn", STEP("a") + STEP("b") + STEP("c")),
    ("a library over 4096 bytes after a small one", STEP("a") + STEP("d")),
    ("the library of the step before is refused", [("point", "a"), ("select", R.LIB_PATH), ("write", "a"), ("point", "b"),
                                                   ("select", R.LIB_PATH), ("write", "a")]),
    ("the library of a later step is refused", [("point", "a"), ("select", R.LIB_PATH), ("write", "b")]),
    ("a second write of the step's library", [("point", "b"), ("select", R.LIB_PATH), ("write", "b"), ("select", R.LIB_PATH), ("write", "b")]),
    ("pointing again lets the library go once more", [("point", "a"), ("select", R.LIB_PATH), ("write", "a"), ("point", "a"),
                                                      ("select", R.LIB_PATH), ("write", "a")]),
    ("the mount is the session's, not the step's", [("mount", None), ("point", "b"), ("mount", None)]),
    ("unmount after pointing at another library", [("mount", None), ("point", "b"), ("unmount", None), ("unmount", None)]),
    ("a path selected before pointing stays selected", [("select", R.LIB_PATH), ("point", "b"), ("write", "b")]),
    ("a write needs the library path after pointing too", [("point", "b"), ("select", R.RESULT_PATH), ("write", "b")]),
]
plans = []
for name, script in PLAN_SCRIPTS:
    wire = Wire([0] * 64)
    dev = Dev(wire)
    R.LIB_SHA256 = c.sha256(PLAN_LIBS["a"])
    guard = R.Guard(dev, Log(), R.rules(PLAN_LIBS["a"]), PLAN_LIBS["a"])       # a session starts pointed at its first library
    steps = []
    for op, arg in script:
        if op == "point":
            R.LIB_SHA256 = c.sha256(PLAN_LIBS[arg])            # what the kit's adapter does for a step (prepare), then point_at
            osn.point_at(R, PLAN_LIBS[arg])
            steps.append({"op": op, "arg": arg, "sent": None, "refused": None})
            continue
        data = PLAN_LIBS[arg] if op == "write" else arg
        body = struct.pack("<HH", 0x1001, CODES[op]) + payload(op, data)
        before = len(wire.written)
        shown = arg if op == "write" else None if arg is None else arg.decode()
        try:
            guard.send(c.PFUNC_ADJUST, body)
            steps.append({"op": op, "arg": shown, "sent": wire.written[before].hex(), "refused": None})
        except c.GuardRefusal as e:
            steps.append({"op": op, "arg": shown, "sent": None, "refused": str(e)})
    plans.append({"what": name, "steps": steps})
S["plan_scripts"] = plans
R.LIB_SHA256 = c.sha256(LIB)

OUT.parent.mkdir(parents=True, exist_ok=True)
OUT.write_text(json.dumps(V, indent=1) + "\n", encoding="utf-8", newline="\n")
print("wrote", OUT, OUT.stat().st_size, "bytes;", {k: len(v) if isinstance(v, list) else "-" for k, v in S.items()})
