# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
"""The focus controller's records for the 3:2 read-outs, as word tables (expected_words_<step>.h, the form src/ogmenu.py reads): the steps zafrec*.

The sensor of these cameras sends the lines for the phase detection in a stream of their own beside the picture: some blank lines, a few lines before,
then the focus rows. A second controller of the coprocessor takes them in. It works from a table of records, one or two for each read-out mode (Sony's
own messages call it ZafSgcTable). A record says how many focus rows come, which row of the sensor the first one is, and at which line of the stream they
begin; and it holds the receiver's 17 line numbers once more, which the picture's controller writes from a record of its own.

A 3:2 read-out sends more focus rows and begins with an earlier one. With Sony's 16:9 numbers left in the record the camera took the first row that came
for a row further down: everything the focus measured belonged to another place, the same distance beside the chosen one all over the picture. Maximapple
found that in the FX30's and the A6700's program (Patch Kit issue 58) and which numbers of a record follow the first row and the count; a tester's FX30
shows it. Before that Himpq had found that the 17 line numbers must follow, too (a6700-open-gate-test pull request 32).

What is here is worked out again from the camera's own files. In every one of Sony's modes the whole record follows from two things: the sensor's own row of
numbers for that stream, and the number of the first focus row. rule() is that, and --rule holds it against every mode of every body. The steps for a 3:2
size are the same rule with the row our sensor step sets. The picture's controller has ten numbers of the focus stream in its record, too: in_picture().

So the row itself must be right. The 61 megapixel sensor sends 65 lines when its whole height is read, and only the 57 in the middle are focus rows. Sony's own
full-height modes skip the first four. Our sensor steps did not, and everything the focus measured belonged to a place four rows higher up. The row must have
as many lines before the focus rows as Sony's own modes that begin with the same one: before() and the check in records().

The stacked sensors of the ILCE-1 and the ILCE-1M2 send each focus row as two lines, as four in the modes for 120p, and the rows before the first one in the
same way. Their row of numbers counts lines. stacked() is the rule for them, and how many lines make a row is read from Sony's own record: a_row().

    python -B focus_rows.py MODEL --firmware DIR --tables FOLDER [FOLDER ...] [--out tab]
    python -B focus_rows.py --rule --firmware DIR

DIR holds the extracted updates, one folder per body; the FOLDERs the tables of the body's sensor steps, as for src/ogmenu.py. records.json says which records
each mode uses: found by running Sony's own function that picks one, for every mode. Emulated only.
"""
import argparse
import json
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE.parent / "hotpixel")]
from build_hotpixel import BASE, Bad, need, words  # noqa: E402

from build_focus import sections  # noqa: E402

RECORDS = json.loads((HERE / "records.json").read_text(encoding="utf-8"))["bodies"]
PICTURE, FOCUS = 0x274, 0x88                    # where the receiver's 17 words stand in a picture record and in a focus record
LEAD, LINES, AUX = 7, 11, 16                    # of them: all lines of the focus stream, all lines, and in its low half the line at which the focus rows begin
STREAM, STREAM_END = 0x1D8, 0x2B8               # between these stands all that a picture record says about the focus stream (in_picture)
# raw: a mode of RAW output whose sensor rows our step sets like those of its twin, but not its picture's record: a size is Off for RAW output.
# modes: the list of the mode numbers and how many; for each of them a row of 10 halfwords (crop: the window; the last one is the first focus row, plus
# `plus`), of 7 (line: the last one is the sensor line of the first focus row) and of 19 (row: the focus stream). steps: each step's modes. stacked: the
# sensor sends a focus row as several lines (stacked())
BODIES = {
    "ILCE-7M4": dict(fw="6.02", build="a7iv_602", modes=(0xC98330, 30), crop=0xC983A8, line=0xD96394, row=0xD95F20, steps={"zafrec880_v2": (0x880,), "zafrec8c0_v2": (0x8C0,)}),
    "ILCE-7CM2": dict(fw="2.01", build="a7c2_201", modes=(0xDE99D4, 30), crop=0xDE9A4C, line=0xEE0ABE, row=0xEE064A, steps={"zafrec_c2_v2": (0x880, 0x8C0)}),
    "ILME-FX2": dict(fw="1.01", build="fx2_101", modes=(0xE944B0, 32), crop=0xE94530, line=0xF998A4, row=0xF993E4, steps={"zafrec_fx2_v2": (0x880, 0x8C0)}),
    "ZV-E1": dict(fw="2.02", build="zve1_202", modes=(0xDCC524, 39), crop=0xDCC5C0, line=0xEB6E26, row=0xEB685C, steps={"zafrec_zv_v3": (0x820, 0x8C0)}, raw=(0x2820,)),
    "ILCE-7SM3": dict(fw="5.01", build="a7s3_501", modes=(0xC70624, 40), crop=0xC706C4, line=0xD687E0, row=0xD681F0, steps={"zafrec_s3_v3": (0x820, 0x8C0)}),
    "ILME-FX3": dict(fw="7.02", build="fx3_702", modes=(0xC53790, 40), crop=0xC53830, line=0xD47B8C, row=0xD4759C, steps={"zafrec_fx3_v3": (0x820, 0x8C0)}),
    "ILME-FX3A": dict(fw="2.02", build="fx3a_202", modes=(0xC53790, 40), crop=0xC53830, line=0xD47B8C, row=0xD4759C, steps={"zafrec_fx3a_v3": (0x820, 0x8C0)}),
    "ILCE-7RM5": dict(fw="4.00", build="a7r5_400", modes=(0xDB36DC, 37), crop=0xDB3770, line=0xEA51C2, row=0xEA4C44, plus=4, steps={"zafrec_a7r5_v3": (0x880, 0x8C0), "zafrec60_a7r5_v2": (0x820,)}),
    "ILCE-7CR": dict(fw="2.01", build="a7cr_201", modes=(0xDEBFA4, 33), crop=0xDEC028, line=0xEDF9AE, row=0xEDF4C8, plus=4, steps={"zafrec_a7cr_v3": (0x880, 0x8C0)}),
    "ILCE-6700": dict(fw="2.00", build="a6700_200", modes=(0xDC7B5C, 31), crop=0xDC7BD8, line=0xEB55F6, row=0xEB515C,
                      steps={"zafrec_a6700_v3": (0x820, 0x880, 0x890, 0x8C0, 0x8D0), "zafrec50_a6700_v2": (0x830,)}),
    "ILME-FX30": dict(fw="6.01", build="fx30_601", modes=(0xD10D68, 31), crop=0xD10DE4, line=0xE030BE, row=0xE02C24,
                      steps={"zafrec_fx30_v2": (0x820, 0x880, 0x890, 0x8C0, 0x8D0), "zafrec50_fx30_v2": (0x830,)}),
    "ZV-E10M2": dict(fw="1.02", build="zve10m2_102", modes=(0xD5BB48, 31), crop=0xD5BBC4, line=0xE554C2, row=0xE55028, steps={"zafrec_zve10m2_v2": (0x830, 0x880, 0x890, 0x8C0, 0x8D0)}),
    "ILME-FX6": dict(fw="6.02", build="fx6_602", modes=(0xE009FC, 40), crop=0xE00A9C, line=0xE9BDE2, row=0xE9B7F2, steps={"zafrec_fx6_v3": (0x8C0,)}),
    "ILCE-1": dict(fw="4.00", build="a1_400", stacked=True, modes=(0xCA6B8C, 44), crop=0xCA6C3C, line=0xDA6A88, row=0xDA6368, steps={"zafrec_a1_v1": (0x820, 0x2820, 0x8C0, 0x28C0)}),
    "ILCE-1M2": dict(fw="4.00", build="a1m2_400", stacked=True, modes=(0xE9EB40, 44), crop=0xE9EBF0, line=0xFA10EA, row=0xFA09CA, steps={"zafrec_a1m2_v1": (0x820, 0x2820, 0x8C0, 0x28C0)}),
}
# Sony's modes whose focus rows are several lines each (the APS-C sensor's) or that have no picture of their own: the rule is not about them, and no size uses them
OTHER_KIND = {"ILCE-6700": (0x7E0, 0x7E2, 0xE010, 0x5002), "ILME-FX30": (0x7E0, 0x7E2, 0xE010, 0x5002), "ZV-E10M2": (0x7E0, 0x7E2, 0xE010, 0x5002)}
SIZE = 0x270                                    # of a record, or a little less than it is (the FX2's and the ZV-E10 II's are longer); what we change ends at 0x1e8


def rule(kind, blank, lead, rows, tail, first):
    """{place in the record: halfword}, everything that follows from the focus stream. kind 0: the lines as the sensor sends them; 1: the two halves of
    each row one after the other, without the blank and leading lines."""
    n, begin, top = (rows, blank + lead, lead) if kind == 0 else (2 * rows, 0, 0)
    r = {0x06: n + top, 0x0E: n, 0x16: n, 0x34: first, 0x38: rows, 0x3C: first, 0x40: rows, 0xA4: begin + n + (tail if kind == 0 else 0), 0x114: n + begin, 0x1DC: n + top + 1}
    r.update({o: n + begin - 1 for o in (0x120, 0x130, 0x142, 0x168)})
    r.update({o: n + top - 1 for o in (0x170, 0x180, 0x188, 0x18C, 0x1C2, 0x1CE, 0x1E4)})
    if kind == 0:
        r.update({0x0A: top, 0x12: top, 0x178: top - 1, 0x17C: top, 0x1C0: top, 0x1CC: top, 0xC8: begin, 0x124: blank, 0x128: begin - 1, 0x12C: begin})
    else:
        r.update({0x50: first, 0x54: rows, 0x58: first, 0x5C: rows, 0x1D6: n - 1})
    return r


def stacked(kind, blank, lead, rows, tail, first, lines):
    """The same where the sensor sends each row as several lines: `lines` is what all rows take, the `lead` ones before the first focus row too. kind 1 is
    the ILCE-1M2's second record, for the two halves of each row; the ILCE-1 has one record for both."""
    n, own = (lead + rows, rows) if kind == 0 else (2 * rows, 2 * rows)
    r = {0x06: n, 0x0E: own, 0x16: own, 0x34: first, 0x38: rows, 0x3C: first, 0x40: rows, 0xA4: blank + lines + tail, 0xC8: blank, 0x114: blank + lines, 0x12C: blank, 0x1DC: n + 1}
    r.update({o: blank + lines - 1 for o in (0x120, 0x130, 0x142, 0x168)})
    r.update({o: lines - 1 for o in (0x170, 0x180, 0x188, 0x18C)})
    r.update({o: n - 1 for o in (0x1C2, 0x1CE, 0x1E4)})
    r.update({0x0A: lead, 0x12: lead, 0x1C0: lead, 0x1CC: lead} if kind == 0 else {0x50: first, 0x54: rows, 0x58: first, 0x5C: rows, 0x1D6: n - 1})
    return r


def in_picture(blank, lead, rows, tail, lines=None):
    """The same for a picture record. Its block at 0x1d8 has the layout of a focus record's first words. `lines`: as for stacked()."""
    begin = blank + lead if lines is None else blank
    return {0x1DE: lead + rows, 0x1E2: lead, 0x1E6: rows, 0x1EA: lead, 0x1EE: rows, 0x208: rows, 0x210: rows, 0x218: rows, PICTURE + 4 * LEAD: begin + (rows if lines is None else lines) + tail, PICTURE + 4 * AUX: begin}


class Program:
    """A body's program (cpapp-b.bin): Sony's tables for the read-out modes, in the file or in an image with our sensor steps."""

    def __init__(self, model, firmware):
        self.b, self.other = BODIES[model], OTHER_KIND.get(model, ())
        files = sorted((Path(firmware) / self.b["build"]).rglob("cpapp-b.bin"))
        need(files, "no cpapp-b.bin in %s" % self.b["build"])
        self.d = files[0].read_bytes()
        at, n = self.b["modes"]
        self.ids = struct.unpack_from("<%dI" % n, self.d, at - BASE)
        self.focus = {int(m, 16): [int(x, 16) for x in v] for m, v in RECORDS[model]["focus"].items()}          # one record for both kinds, or one for each
        self.picture = {int(m, 16): [int(x, 16) for x in v] for m, v in RECORDS[model]["picture"].items()}
        need(set(self.focus) <= set(self.ids), "%s: a mode that is not in Sony's list" % model)
        lo, hi = sections(self.d)[1]                        # all of them are constants of the program: nothing in it ever changes one
        need(all(lo <= z and z + 3000 <= hi for v in (*self.focus.values(), *self.picture.values()) for z in v), "%s: a record that is no constant" % model)

    def half(self, name, i, n, d=None):
        return struct.unpack_from("<%dH" % n, d or self.d, self.b[name] + 2 * n * i - BASE)

    def a_row(self, i):
        """How many lines of its stream the sensor sends for one focus row in the i-th mode: 1, or 2 or 4 on a stacked one. By the rows that Sony's own record says."""
        w, z = self.half("row", i, 19), self.focus.get(self.ids[i])
        rows = struct.unpack_from("<H", self.d, z[0] + 6 - BASE)[0] if z else 0
        return max(1, (w[10] + w[11] + w[13]) // rows) if rows and self.b.get("stacked") else 1

    def lines(self, i, d=None):
        """All the lines that the focus rows of the i-th mode take, those before the first one too; None where a row is one line."""
        return self.half("row", i, 19, d)[13] if self.a_row(i) > 1 else None

    def stream(self, i, d=None):
        """(blank lines, lines before the rows, focus rows, lines after them) of the i-th mode; where a row is several lines, the second is in rows."""
        w, each = self.half("row", i, 19, d), self.a_row(i)
        if each == 1:
            return w[9], w[10] + w[11], w[13], w[15]
        need(not w[10] + w[11] and w[13] % each == 0, "mode %#x: %d lines, %d a row" % (self.ids[i], w[13], each))
        rows, line = w[13] // each, self.half("line", i, 7, d)[6]
        # how many of them come before the first focus row does not stand in the sensor's numbers: in Sony's own modes that read as many rows from the same line on it is the same
        lead = {self.in_record(j) for j in range(len(self.ids)) if self.a_row(j) > 1 and self.half("line", j, 7)[6] == line and self.half("row", j, 19)[13] // self.a_row(j) == rows}
        need(len(lead) == 1, "mode %#x: %d rows from line %d: the rows before the focus rows are %s in Sony's modes" % (self.ids[i], rows, line, sorted(lead)))
        return w[9], next(iter(lead)), rows - next(iter(lead)), w[15]

    def in_record(self, i):
        """The rows before the first focus row by Sony's own record."""
        z = self.focus[self.ids[i]][0]
        return struct.unpack_from("<H", self.d, z + 0x06 - BASE)[0] - struct.unpack_from("<H", self.d, z + 0x38 - BASE)[0]

    def rules(self, i, d, first):
        """(what a focus record of each kind must say in the i-th mode, what a picture record must)."""
        row, lines = self.stream(i, d), self.lines(i, d)
        if lines is None:
            return [rule(k, *row, first) for k in (0, 1)], in_picture(*row)
        return [stacked(k, *row, first, lines) for k in (0, 1)], in_picture(*row, lines)

    def first(self, i):
        """Sony's own number of the first focus row."""
        return self.half("crop", i, 10)[9] - self.b.get("plus", 0)

    def first_from_line(self, i, d):
        """The first focus row's number from the sensor line our step reads it at: as in Sony's own mode with that line and as many rows; where there is
        none, by the even distance Sony's own lines have (48 lines a row on the 26 megapixel sensor)."""
        line, rows = self.half("line", i, 7, d)[6], self.stream(i, d)[2]
        own = {}
        for j in range(len(self.ids)):
            if self.stream(j)[2]:
                own.setdefault((self.half("line", j, 7)[6], self.stream(j)[2]), set()).add(self.first(j))
        if len(own.get((line, rows), ())) == 1:
            return next(iter(own[(line, rows)]))
        law = sorted((next(iter(v)), k[0]) for k, v in own.items() if len(v) == 1)
        step = (law[-1][1] - law[0][1]) / (law[-1][0] - law[0][0])
        need(all(y == law[0][1] + step * (x - law[0][0]) for x, y in law), "Sony's lines are not evenly spaced, and none of its modes begins at line %d with %d rows" % (line, rows))
        k = law[0][0] + (line - law[0][1]) / step
        need(k == int(k) and k >= 0, "line %d is no focus row's" % line)
        return int(k)

    def before(self, first, rows):
        """How many lines come before the focus rows in Sony's own modes that begin with this row and have as many of them: a set. On the 61 megapixel sensor
        that is 8 at full height and 4 in every window. Where none of Sony's modes begins with it, those of all."""
        own = [((self.first(i), self.stream(i)[2]), self.stream(i)[1]) for i, m in enumerate(self.ids) if m in self.focus and m not in self.other and self.stream(i)[2]]
        return {n for k, n in own if k == (first, rows)} or {n for _k, n in own}

    def words17(self, a, d=None):
        return list(struct.unpack_from("<17I", d or self.d, a - BASE))

    def broken(self, i, d=None):
        """What of the records for the i-th mode does not follow the rule, in Sony's own program or in an image: [(record, place, value, by the rule)]."""
        m, first = self.ids[i], self.first_from_line(i, d) if d else self.first(i)
        focus, picture = self.rules(i, d, first)
        recs = [(z, focus[kind]) for kind, z in enumerate(self.focus[m])] + [(z, picture) for z in self.picture.get(m, ())]
        return [(z, o, h, v & 0xFFFF) for z, r in recs for o, v in r.items() for h in struct.unpack_from("<H", d or self.d, z + o - BASE) if h != v & 0xFFFF]


def records(p, sizes):
    """The words of the size whose sensor steps changed `sizes` (an image of the program): {address: (what the sensor steps left, new)} by mode, whole words."""
    out = {}
    for i, mode in enumerate(p.ids):
        if mode not in p.focus or p.stream(i, sizes) == p.stream(i):
            continue                                        # the size does not use the mode: its focus stream is Sony's
        if mode in p.b.get("raw", ()):
            need(all(sizes[z - BASE:z - BASE + 0x2B8] == p.d[z - BASE:z - BASE + 0x2B8] for z in p.picture[mode]) and any(p.focus[mode] == p.focus[m] for m in out), "mode %#x is not as BODIES says" % mode)
            continue
        need(not p.broken(i), "mode %#x: Sony's own record does not follow the rule" % mode)
        blank, lead, rows, tail = p.stream(i, sizes)
        first, lines = p.first_from_line(i, sizes), p.lines(i, sizes)
        by_rule, in_it = p.rules(i, sizes, first)
        need(p.first_from_line(i, p.d) == p.first(i), "mode %#x: Sony's first row and its line" % mode)
        need(p.before(first, rows) == {lead}, "mode %#x: the sensor step has %d lines before the focus rows, Sony's own modes that begin with row %d have %s" % (mode, lead, first, sorted(p.before(first, rows))))
        new = bytearray(sizes)

        def put(a, v, new=new):
            struct.pack_into("<H", new, a - BASE, v & 0xFFFF)
        # the picture's record: the sensor steps for the 12 megapixel bodies left the line at which the focus rows begin at Sony's number, in three places, and
        # they begin one line earlier now
        for z in p.picture[mode]:
            w = p.words17(z + PICTURE, sizes)
            sent = blank + (lead + rows if lines is None else lines) + tail
            need(w[LEAD] == sent, "mode %#x: the picture's record says %d lines, the sensor sends %d" % (mode, w[LEAD], sent))
            for o, v in in_it.items():
                put(z + o, v)
        now = p.words17(p.picture[mode][0] + PICTURE, new)
        need(all(p.words17(z + PICTURE, new) == now for z in p.picture[mode]), "mode %#x: two picture records with different lines" % mode)
        for kind, z in enumerate(p.focus[mode]):
            w = list(now)
            if kind and lines is None:                      # both halves of each row one after the other: the picture's lines come after 2 * rows of them
                w[LEAD] = 2 * rows
                w[LINES] += 2 * rows - now[LEAD]
                w[AUX] = (now[AUX] >> 16) + 2 * rows - now[LEAD] << 16
            for j, v in enumerate(w):
                put(z + FOCUS + 4 * j, v)
                put(z + FOCUS + 4 * j + 2, v >> 16)
            for o, v in by_rule[kind].items():
                put(z + o, v)
        # a focus record is written from its first changed word to its last, one piece: a transfer to the coprocessor is what takes time, not its length.
        # Not so where a sensor step writes words of it itself, and in the picture's records, which the sensor steps write whole: there only what changes
        at = set()
        for z, n, whole in [(z, SIZE, sizes[z - BASE:z - BASE + SIZE] == p.d[z - BASE:z - BASE + SIZE]) for z in p.focus[mode]] + [(z + STREAM, STREAM_END - STREAM, False) for z in p.picture[mode]]:
            mine = [a for a in range(z, z + n, 4) if new[a - BASE:a - BASE + 4] != sizes[a - BASE:a - BASE + 4]]
            at |= set(range(mine[0], mine[-1] + 4, 4)) if whole else set(mine)
        out[mode] = {a: (bytes(sizes[a - BASE:a - BASE + 4]), bytes(new[a - BASE:a - BASE + 4])) for a in sorted(at)}
    return out


def guards(p, mode, sites, sizes):
    """Beside the words: 16 bytes of each record behind what is changed, and its last 16."""
    out = []
    for z in p.focus[mode]:
        for a in (z + 0x1E8, z + SIZE - 16):
            need(not any(y in sites for y in range(a, a + 16, 4)) and sizes[a - BASE:a - BASE + 16] == p.d[a - BASE:a - BASE + 16], "a guard on changed bytes")
            out.append((a, p.d[a - BASE:a - BASE + 16]))
    return out


def build(model, firmware, tables, out=None):
    """{step: its table}, from every 3:2 size of the body file; the same step must come out the same from each."""
    import ogmenu as O
    p, b = Program(model, firmware), BODIES[model]
    body = O.load_body(next((HERE.parent / "bodies").glob("%s-%s.toml" % (model, b["fw"]))))
    T, made, said = O.Tables(tables), {}, []
    for fam, f in body["families"].items():
        for s in f["states"]:
            if "l5" not in s or s.get("shape") == "16:9":
                continue
            d = bytearray(p.d)
            for step in [s["l5"]] if isinstance(s["l5"], str) else s["l5"]:
                for a, old, new in T.sites5(step, fam)[0]:
                    if a < BASE + len(d):
                        need(bytes(d[a - BASE:a - BASE + len(old)]) in (old, new), "%s: %#x is not what the step expects" % (step, a))
                        d[a - BASE:a - BASE + len(new)] = new
            got = records(p, d)
            need(got, "%s %s: no read-out with other focus rows" % (fam, s["name"]))
            used = []
            for step, modes in b["steps"].items():
                sites, beside = {}, []
                for m in modes:
                    for a, v in got.get(m, {}).items():
                        need(sites.setdefault(a, v) == v, "%s: two modes want different words at %#x" % (step, a))
                    beside += [g for g in guards(p, m, got.get(m, {}), d) if g not in beside] if m in got else []
                if sites:
                    used.append(step)
                    what = "the focus controller's records for mode%s %s of the 3:2 read-outs, on top of the sensor's step (its words are what that one leaves)." % ("s" * (len(modes) > 1), ", ".join("%#x" % m for m in modes))
                    t = words(step, dict(b, model=model), what, [(a, *v) for a, v in sorted(sites.items())], beside, by="focus_rows.py")
                    need(made.setdefault(step, t) == t, "%s: %s %s gives another form of it" % (step, fam, s["name"]))
            need(set().union(*(b["steps"][x] for x in used)) >= set(got), "%s %s: a mode without a step" % (fam, s["name"]))
            named = [x for x in s["l16"] if x.startswith("zafrec")]
            said.append((fam, s["name"], used, named))
    need(set(made) == set(b["steps"]), "a step no size uses: %s" % (set(b["steps"]) - set(made)))
    if out:
        Path(out).mkdir(parents=True, exist_ok=True)
        for step, t in made.items():
            (Path(out) / ("expected_words_%s.h" % step)).write_text(t, encoding="ascii", newline="\n")
    return made, said


def check_rule(firmware):
    ok = True
    for model in BODIES:
        p, n, wrong = Program(model, firmware), 0, []
        for i, m in enumerate(p.ids):
            if m in p.focus and m not in p.other:
                n += 1
                wrong += [(m, *x) for x in p.broken(i)]
        ok &= not wrong
        many = [len({z for m, v in x.items() if m not in p.other for z in v}) for x in (p.focus, p.picture)]
        print("%-10s %d of Sony's %d modes, %d records for the focus and %d for the picture: %s" % (model, n, len(p.ids), *many, "every one follows the rule" if not wrong else "NOT %s" % wrong[:4]))
    return ok


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("model", nargs="?", choices=list(BODIES))
    ap.add_argument("--firmware", required=True)
    ap.add_argument("--tables", nargs="+")
    ap.add_argument("--out", default=str(HERE / "tab"))
    ap.add_argument("--rule", action="store_true")
    a = ap.parse_args()
    try:
        if a.rule:
            sys.exit(not check_rule(a.firmware))
        need(a.model and a.tables, "a model and its tables' folders")
        for fam, size, used, named in build(a.model, a.firmware, a.tables, a.out)[1]:
            print("%-10s %-4s %-15s %s%s" % (a.model, fam, size, " ".join(used), "" if used == named else " (the body file names: %s)" % " ".join(named)))
    except Bad as ex:
        sys.exit("REFUSED: %s" % ex)
