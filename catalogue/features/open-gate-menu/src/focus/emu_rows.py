# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
"""Runs the camera's own program (cpapp-b.bin, Unicorn) to see which focus rows it believes to get, and holds that against the rows the sensor sends.

    python -B emu_rows.py [MODEL ...] --firmware DIR --tables FOLDER [FOLDER ...]

One function of the program hands on where on the sensor the lines for the phase detection come from: the first row and how many. The focus system cuts
every chosen area to that and counts from its first row. The function picks a record for the read-out mode and copies the numbers out of it. (It hands on
two such areas; in many of Sony's records the second one is empty.) It is run here for every mode, with every value of the two switches it gets:

    Sony    in the untouched program: what it hands on is what the sensor's tables say, in every mode. So that is what is right
    before  with a 3:2 size's steps for the sensor alone: the sensor sends other rows and the program goes on naming the old ones. That was the fault
    after   with the size's steps for the records (focus_rows.py) on top: right again in the size's modes and as before in all others, but for OFF_THERE

Then the size's records are read back: each of them, the picture's too, follows the rule of focus_rows.py for the row the sensor step sets, and that row has
as many lines before the focus rows as Sony's own modes that begin with the same one. And the record picked for each kind of lines is the one records.json names. On five bodies HD has its record in common with 4K; there Sony's own function
that chooses the read-out mode is run for every picture size, to show that a 4K picture never gets HD's modes. Emulated only: this says what the program
does with the words, not what a camera does.
"""
import argparse
import struct
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE.parent / "hotpixel")]
import focus_rows as F  # noqa: E402
import ogmenu as O  # noqa: E402
from emu_focus import LR, PC, R, SP, call_of  # noqa: E402
from focus_rows import BASE, Bad, need  # noqa: E402
from unicorn import UC_ARCH_ARM, UC_HOOK_CODE, UC_MODE_THUMB, Uc  # noqa: E402

STACK, STOP, OUT = 0x3080000, 0x30F0000, 0x3000000
# Sony has one record for several modes. While a size is in place, these modes would get the size's numbers with Sony's own rows. A size is never in place in
# them: the item looks at the frame rate, at RAW output and at the File Format, and is Off before Sony's own step for the mode runs
HD = (0xB20, 0xBC0)
OFF_THERE = {0x820: "another frame rate", 0x880: "another frame rate", 0x8C0: "another frame rate", 0x2820: "RAW output", 0x28C0: "RAW output", **{m: "HD" for m in HD}}
# where HD has its record in common with 4K: Sony's two functions that choose the read-out mode, for 24p and for 25p and 30p
CHOOSE = {"ZV-E1": (0x4B3A14, 0x4B3B70), "ILCE-7SM3": (0x412174, 0x412290), "ILME-FX3": (0x407B2C, 0x407C48), "ILME-FX3A": (0x407B2C, 0x407C48), "ILME-FX6": (0x40E518, 0x40E644)}


def hand_over(d):
    """(the function that hands the two areas on, the one that picks the record): found by its own instructions, add r1, <record>, #0x2a and the same with
    #0x46, each before a call; there is one such place."""
    at = []
    for r in range(4, 12):
        one, two = struct.pack("<HBB", 0xF100 | r, 0x2A, 1), struct.pack("<HBB", 0xF100 | r, 0x46, 1)
        k = d.find(one)
        while k >= 0:
            if k % 2 == 0 and two in d[k:k + 16]:
                at.append(BASE + k)
            k = d.find(one, k + 1)
    need(len(at) == 1, "%d places hand the areas on" % len(at))
    picks = [call_of(d, a) for a in range(at[0] - 16, at[0], 2) if call_of(d, a)]
    start = next(a for a in range(at[0], at[0] - 64, -2) if d[a - BASE:a - BASE + 2] == b"\xb0\xb5")       # push {r4, r5, r7, lr}
    need(len(picks) == 1, "the call that picks the record")
    return start, picks[0]


class Camera:
    def __init__(self, d, functions):
        self.u, (self.hand, self.pick) = Uc(UC_ARCH_ARM, UC_MODE_THUMB), functions
        self.u.mem_map(0, 0x3100000)
        self.u.mem_write(BASE, bytes(d))

    def call(self, at, args, stack=()):
        u = self.u
        for r in R:
            u.reg_write(r, 0)
        for r, v in zip(R, args):
            u.reg_write(r, v)
        u.reg_write(SP, STACK)
        u.reg_write(LR, STOP | 1)
        u.mem_write(STACK, struct.pack("<%dI" % len(stack), *stack))
        u.emu_start(at | 1, STOP, count=20000)
        need(u.reg_read(PC) == STOP and u.reg_read(SP) == STACK, "the function does not come back")
        return u.reg_read(R[0])

    def areas(self, mode, a, b):
        """What the function hands on: [(first row, rows)] of both areas ((0, 0): an empty one), or None when it says that there is no record."""
        self.u.mem_write(OUT, b"\xee" * 80)
        r = self.call(self.hand, (mode, 0, a, b), (OUT, OUT + 40))
        if r:
            return None
        return [(w[3], w[5]) for w in (struct.unpack("<10H", bytes(self.u.mem_read(OUT + x, 20))) for x in (0, 40))]

    def record(self, mode, kind, a, b):
        self.u.mem_write(OUT, struct.pack("<II4B", mode, 0, a, b, kind, 0))
        return self.call(self.pick, (OUT,))

    def chosen(self, d, at, ids):
        """{picture size: the modes that Sony's function at `at` chooses for it}, over every value of its other arguments. The sizes are Sony's numbers: 2 and 3
        are 4K (4096 and 3840 wide), 4 and up HD and smaller. Before each choice it calls two others: one that prepares, and one that says whether the camera
        has the mode, which is answered here from the camera's own list."""
        calls = [f for f, n in Counter(call_of(d, a) for a in range(at, at + 0x118, 2)).items() if f and n > 2]
        need(len(calls) == 2, "the function that chooses calls %d others again and again" % len(calls))

        def answer(u, a, _size, _x):
            u.reg_write(R[0], int(a == calls[1] and u.reg_read(R[1]) in ids))
            u.reg_write(PC, u.reg_read(LR) | 1)
        hooks = [self.u.hook_add(UC_HOOK_CODE, answer, begin=a, end=a + 1) for a in calls]
        out = {size: {self.call(at, (x, size, y, z)) for x in (0, 1) for y in (0, 1, 2) for z in (0, 1, 2)} for size in range(2, 9)}
        for h in hooks:
            self.u.hook_del(h)
        return out


def look(p, cam, sent, sony):
    """Every mode with every value of the two switches: [(mode, what is handed on, what the sensor sends)] where they differ, and how many were looked at.
    `sent`: {mode: (first row, rows)}; the second area is empty where it is empty in Sony's own program."""
    off, n = [], 0
    for m in p.focus:
        for a in (0, 1):
            for b in (0, 1):
                got = cam.areas(m, a, b)
                if got is None:                              # this mode has no record with these switches
                    continue
                n += 1
                second = sony.areas(m, a, b)[1] != (0, 0)
                if m in sent and got != [sent[m], sent[m] if second else (0, 0)]:
                    off.append((m, got, sent[m]))
    need(n >= len(p.focus), "a mode without a record")
    return off, n


def one(model, firmware, tables):
    p, b, T = F.Program(model, firmware), F.BODIES[model], O.Tables(tables)
    functions, other = hand_over(p.d), F.OTHER_KIND.get(model, ())
    sony, own = Camera(p.d, functions), {}
    for i, m in enumerate(p.ids):
        if m in p.focus and m not in other:
            own[m] = (p.first(i), p.stream(i)[2])
    off, n = look(p, sony, own, sony)
    need(not off, "Sony's own program: %s" % off[:3])
    for m, recs in p.focus.items():
        kinds = {k: {sony.record(m, k, a, c) for a in (0, 1) for c in (0, 1)} - {0} for k in (0, 1)}
        need(kinds[0] == {recs[0]} and kinds[1] <= {recs[-1]}, "mode %#x: the records picked are %s" % (m, kinds))
    said = ["Sony: %d modes, %d calls, right" % (len(own), n)]
    shared = any(set(p.focus.get(h, ())) & set(p.focus[m]) for h in HD for m in (0x820, 0x880, 0x8C0) if m in p.focus)
    need(shared == (model in CHOOSE), "HD's record")
    for at in CHOOSE.get(model, ()):
        for size, modes in sony.chosen(p.d, at, p.ids).items():
            need(all((m & 0xFFF0 in HD) == (size > 3) for m in modes), "Sony chooses %s for size %d" % (sorted(map(hex, modes)), size))
    body = O.load_body(next((HERE.parent / "bodies").glob("%s-%s.toml" % (model, b["fw"]))))
    for fam, f in body["families"].items():
        for s in f["states"]:
            if "l5" not in s or s.get("shape") == "16:9":
                continue
            d = bytearray(p.d)

            def put(sites, d=d):
                for a, old, new in sites:
                    if a < BASE + len(d):
                        need(bytes(d[a - BASE:a - BASE + len(old)]) in (old, new), "%#x is not what the step expects" % a)
                        d[a - BASE:a - BASE + len(new)] = new
            for step in [s["l5"]] if isinstance(s["l5"], str) else s["l5"]:
                put(T.sites5(step, fam)[0])
            sent, moved = {}, []
            for i, m in enumerate(p.ids):
                if m in own and m not in p.b.get("raw", ()):
                    sent[m] = (p.first_from_line(i, d), p.stream(i, d)[2])
                    moved += [m] * (sent[m] != own[m])
            new = {z for m in moved for z in p.focus[m]}
            before = {m for m, _got, _want in look(p, Camera(d, functions), sent, sony)[0]}
            # (the A7R V's 60p step for the sensor writes some words of its record itself, which RAW output's modes share)
            need(set(moved) <= before and all(m in OFF_THERE and set(p.focus[m]) & new for m in before - set(moved)), "before: %s, the sensor's rows are others in %s" % (sorted(before), moved))
            for step in s["l16"]:
                if step.startswith("zafrec"):
                    put(T.words16(step)[0])
            off, n = look(p, Camera(d, functions), sent, sony)
            left = sorted({m for m, _got, _want in off})
            need(not set(left) & set(moved) and all(m in OFF_THERE and set(p.focus[m]) & new for m in left), "%s %s, after: %s" % (fam, s["name"], off[:3]))
            need(moved, "%s %s: the sensor sends the rows it always sent" % (fam, s["name"]))
            for i, m in enumerate(p.ids):
                if m in moved:
                    need(not p.broken(i, d), "%s %s, mode %#x, a record against the rule: %s" % (fam, s["name"], m, p.broken(i, d)[:3]))
                    need({p.stream(i, d)[1]} == p.before(*sent[m]), "%s %s, mode %#x: %d lines before the focus rows, in Sony's own modes %s" % (fam, s["name"], m, p.stream(i, d)[1], sorted(p.before(*sent[m]))))
            said.append("%s %s: %s%s" % (fam, s["name"], ", ".join("%#x %d+%d (was %d+%d)" % (m, *sent[m], *own[m]) for m in moved),
                                         "; with it, Off there: " + ", ".join("%#x %s" % (m, OFF_THERE[m]) for m in left) if left else ""))
    return said


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("model", nargs="*", help=" ".join(F.BODIES))
    ap.add_argument("--firmware", required=True)
    ap.add_argument("--tables", nargs="+", required=True)
    a, bad = ap.parse_args(), False
    for model in a.model or F.BODIES:
        try:
            print("PASS  %-10s %s" % (model, "; ".join(one(model, a.firmware, a.tables))), flush=True)
        except Bad as ex:
            bad = True
            print("FAIL  %-10s %s" % (model, ex), flush=True)
    sys.exit(bad)
