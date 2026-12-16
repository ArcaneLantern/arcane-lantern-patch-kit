# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

"""reference.py: what the loader's own interpreter does with a bundle on the model of one body (model.py), for the emulation
(emu.py). Nothing here touches a camera.

The reference is the loader's C itself (core/alb.c, ed25519.c, appmem.c, interp.c), built for this PC with zig and the body's
header (build.py's body.h), around tests/interp_main.c (`alapply`): it checks the bundle under the policy the RAM-only gate has (this
body's model and /version.txt, core API 4, try-out bundles allowed, the coprocessor windows of the body, appFw.so's code range and zero
tail) and applies it to a snapshot of the model, asking for every page it reads. The emulation then holds the gate's memory, as the
stand-in has it after a run, against this byte for byte.
"""

import os
import struct
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
LOADER = HERE.parent
sys.path.insert(0, str(LOADER))
import build as B  # noqa: E402

ANSWER = ["APPLIED", "ALREADY", "GUARD", "OTHER", "UNREAD", "OUTSIDE", "CLASS", "UNSUPPORTED", "HOST", "FAILED_UNDONE", "UNDO_INCOMPLETE", "SKIPPED", "CHECK"]
SOURCES = ["core/alb.c", "core/ed25519.c", "core/appmem.c", "core/interp.c", "tests/interp_main.c"]
MAGIC = b"ALCPAV1\n"


class Reference:
    def __init__(self, model, firmware, out):
        self.body = B.load_body(model, firmware)
        self.out = Path(out)
        self.gen = self.out / "gen"
        self.gen.mkdir(parents=True, exist_ok=True)
        B.write(self.gen / "body.h", B.body_header(self.body))
        self.exe = self.out / ("alapply.exe" if os.name == "nt" else "alapply")
        warn = ["-std=gnu11", "-Wall", "-Wextra", "-Werror", "-I", "core", "-I", "tests", "-I", str(self.gen)]
        r = subprocess.run(B.ZIG + ["-O2"] + warn + SOURCES + ["-o", str(self.exe)], cwd=str(LOADER), capture_output=True, text=True)
        if r.returncode:
            raise SystemExit("STOP: the reference interpreter does not build:\n" + r.stderr[-3000:])
        h = B.h
        self.files = [("appFw.so", h(self.body["appfw"]["code"][0]), h(self.body["appfw"]["code"][1])), (".code", 0, 0), (".data", 0, 0)]
        self.tails = [("appFw.so", h(self.body["coprocessor"]["appfw_exec_tail"]["from"]), h(self.body["coprocessor"]["appfw_exec_tail"]["to"]))]
        self.windows = [(4, lo, hi - lo) for lo, hi in B.body_windows(self.body)]

    def apply(self, mem, bundle, pub, slots, core=4, try_ok=1, fail=0):
        """Runs the loader's C on the model `mem` (not changed). `slots`: (code start, length, data start, length) as the gate lends
        them to a bundle; `fail`: 0, or the number of the write that lands in part and then fails (tests/test_records.py). Returns (lines, {address: page after}, {address: page asked for})."""
        pages = {}
        while True:
            maps = mem.maps_text()
            snap = b"ALSNAP1\n" + struct.pack("<I", len(maps)) + maps + struct.pack("<QQQQ", *slots)
            snap += struct.pack("<I", len(self.files)) + b"".join(n.encode().ljust(32, b"\0") + struct.pack("<QQ", lo, hi) for n, lo, hi in self.files)
            snap += self.body["model"].encode().ljust(16, b"\0") + self.body["version_txt"].encode().ljust(32, b"\0") + struct.pack("<I", fail)
            snap += pub + struct.pack("<I", len(bundle)) + bundle
            snap += struct.pack("<I", len(pages)) + b"".join(struct.pack("<Q", a) + bytes(p) for a, p in sorted(pages.items()))
            snap += MAGIC + struct.pack("<I", 0)
            snap += struct.pack("<I", len(self.windows)) + b"".join(struct.pack("<IQQ", s, b, n) for s, b, n in self.windows)
            snap += struct.pack("<I", len(self.tails)) + b"".join(n.encode().ljust(32, b"\0") + struct.pack("<QQ", lo, hi) for n, lo, hi in self.tails)
            snap += struct.pack("<I", 0) + struct.pack("<I", 0)              # no coprocessor and no av-cam pages handed over
            (self.out / "snap.bin").write_bytes(snap)
            r = subprocess.run([str(self.exe), "snap.bin", "snap_out.bin"], capture_output=True, text=True, cwd=str(self.out),
                               env=dict(os.environ, ALAPPLY_CORE_API=str(core), ALAPPLY_TRY_OK=str(try_ok)))
            if r.returncode:
                return ["CRASH %s %s" % (r.returncode, r.stderr[-800:])], {}, pages
            lines, new = r.stdout.splitlines(), 0
            for ln in lines:
                w = ln.split()
                if w and w[0] == "MISSING":
                    a = int(w[1], 16)
                    pg = mem.copy().page(a)                      # a copy: looking must not make pages in the model
                    if pg is not None and a not in pages:
                        pages[a], new = bytes(pg), new + 1
            if not new:
                break
        out = (self.out / "snap_out.bin").read_bytes()
        after = {}
        o = 0
        while o + 4104 <= len(out) and out[o:o + 8] != MAGIC:
            after[struct.unpack_from("<Q", out, o)[0]] = out[o + 8:o + 4104]
            o += 4104
        return [ln for ln in lines if not ln.startswith("MISSING")], after, pages


def answers(lines):
    return [ANSWER[int(ln.split()[2])] for ln in lines if ln.startswith("module ")]


def check_code(lines):
    """The bundle check's answer (0: accepted)."""
    return next((int(ln.split()[1]) for ln in lines if ln.startswith("check ")), None)
