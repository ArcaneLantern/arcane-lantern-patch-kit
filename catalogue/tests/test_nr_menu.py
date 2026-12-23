# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

"""Unit tests for the Noise Reduction menu's builder and its camera files (standard library only; no firmware file is needed).

The camera files hold the block as it was built, so what a body file says can be looked for in them: the four switches with Sony's own
bytes beside ours, what an earlier step may have left, the labels, the hooks. The rules the builder checks a camera's own files by are
tried on made-up ones."""

import json
import struct
import sys
import unittest
from pathlib import Path

sys.dont_write_bytecode = True

CATALOGUE = Path(__file__).resolve().parents[1]
SRC = CATALOGUE / "features" / "nr-menu" / "src"
sys.path.insert(0, str(SRC))

import nrmenu as N  # noqa: E402

BODIES = sorted((SRC / "bodies").glob("*.toml"))


def cell_of(body, feature="nr-menu"):
    path = CATALOGUE / "cameras" / body["model"] / body["firmware"] / (feature + ".json")
    return json.loads(path.read_text(encoding="utf-8"))


def ops_of(cell):
    return [op for m in cell["target"]["modules"] for op in m["ops"]]


def place(address, old, new, part):
    """One of the block's places in the coprocessor's program, as nr.c reads it."""
    return struct.pack("<I4B10s10s", address & ~63, address & 63, len(new), part, 0, old, new)


def spans(ops):
    """The bytes of appFw.so a cell writes: {address: the bytes there}, for writes and pointers."""
    out = {}
    for op in ops:
        if op.get("file") == "appFw.so" and op["op"] in ("write", "ptr"):
            out[int(op["addr"], 16)] = 8 if op["op"] == "ptr" else len(op["new"]) // 2
    return out


class MadeUp:
    """A coprocessor's program and an application of our own, at the addresses the builder asks for."""

    def __init__(self, cp=None, app=None):
        self.cp, self.app = cp or {}, app or {}

    def cp_at(self, va, n):
        return self.cp[va][:n]

    def at(self, va, n):
        return self.app[va][:n]

    def u32(self, va):
        return struct.unpack("<I", self.app[va][:4])[0]


class CameraFiles(unittest.TestCase):
    def test_every_body_file_has_its_camera_file_and_the_other_way_round(self):
        named = {(b["model"], b["firmware"]) for b in map(N.load_body, BODIES)}
        cells = {(p.parts[-3], p.parts[-2]) for p in (CATALOGUE / "cameras").glob("*/*/nr-menu.json")}
        self.assertEqual(named, cells)
        self.assertEqual(len(named), 13)

    def test_designs_and_first_words_are_each_body_s_own(self):
        bodies = [N.load_body(p) for p in BODIES]
        self.assertEqual(len({b["design"] for b in bodies}), len(bodies))
        self.assertEqual(len({b["magic"] for b in bodies}), len(bodies))
        for b in bodies:
            self.assertEqual(cell_of(b)["inputs"]["design"], b["design"])

    def test_the_block_holds_the_switches_of_the_body_file_with_the_camera_s_own_bytes(self):
        for path in BODIES:
            with self.subTest(path.stem):
                b = N.load_body(path)
                konst = b"".join(bytes.fromhex(op["new"]) for op in ops_of(cell_of(b)) if op["op"] == "write" and op.get("alloc") == "data")
                want = b"".join(place(b["switch"][p]["at"], bytes.fromhex(b["switch"][p]["old"]), bytes.fromhex(b["switch"][p]["new"]), k)
                                for k, p in enumerate(N.PARTS))
                want += b"".join(place(at, bytes([stock]) * n, bytes([left]) * n, part) for at, n, part, stock, left in N.lefts(b))
                self.assertEqual(konst.count(want), 1)
                for title in N.TITLES + ("Custom",):
                    self.assertEqual(konst.count(b"\0" + title.encode("ascii") + b"\0"), 1, title)

    def test_no_byte_is_shared_with_the_open_gate_menu(self):
        for path in BODIES:
            with self.subTest(path.stem):
                b = N.load_body(path)
                ours, theirs = spans(ops_of(cell_of(b))), spans(ops_of(cell_of(b, "open-gate-menu")))
                self.assertGreaterEqual(len(ours), 2)
                for a, n in ours.items():
                    for x, m in theirs.items():
                        self.assertFalse(a < x + m and x < a + n, "%#x and %#x" % (a, x))

    def test_an_unknown_entry_never_reaches_the_dialog_s_assert(self):
        for path in BODIES:
            with self.subTest(path.stem):
                b = N.load_body(path)
                d = b["menu"]["appfw"].get("dialog")
                code = [op for op in ops_of(cell_of(b)) if op["op"] == "write" and op.get("file") == "appFw.so"]
                if d is None:                            # the FX6: no such dialog
                    self.assertEqual(code, [])
                    continue
                self.assertEqual([int(op["addr"], 16) for op in code], [d["target_old"]])
                word = int.from_bytes(bytes.fromhex(code[0]["new"]), "little")
                self.assertEqual(word >> 26, 0b000101)   # b, with its distance in instructions
                self.assertEqual(d["target_old"] + 4 * (word & 0x3FFFFFF), d["target_new"])

    def test_only_two_pointers_of_sony_s_are_changed(self):
        for path in BODIES:
            with self.subTest(path.stem):
                b = N.load_body(path)
                got = {int(op["addr"], 16): int(op["old"]["off"], 16) for op in ops_of(cell_of(b)) if op["op"] == "ptr" and op.get("file") == "appFw.so"}
                self.assertEqual(got, {b["hook"]["record"] + b["hook"]["at"]: b["hook"]["old"], b["mode_change"]["slot"]: b["mode_change"]["old"]})

    def test_the_block_is_one_page_where_the_code_slot_is_nearly_full(self):
        for path in BODIES:
            b = N.load_body(path)
            code = next(a for a in cell_of(b)["target"]["allocs"] if a["slot"] == "code")
            if b["model"] != "ILME-FX6":
                self.assertEqual(code["bytes"], 4096, path.stem)


class Rules(unittest.TestCase):
    def test_switches_accept_the_instructions_they_are_for_and_refuse_others(self):
        good = [("temporal", "032a", "0122", {0x1000 - 4: bytes.fromhex("92f8ad20")}), ("luminance", "0229", "0121", {}),
                ("color", "8a5c", "0022", {}), ("high_iso", "515a", "c9b2", {}), ("high_iso", "41f2a801515a", "40f28001c9b2", {})]
        for name, old, new, cp in good:
            N.check_switch(name, bytes.fromhex(old), bytes.fromhex(new), MadeUp(cp), 0x1000)
        for name, old, new, cp in (("temporal", "032a", "0122", {0x1000 - 4: bytes.fromhex("92f8ae20")}),     # another byte was loaded
                                   ("temporal", "042a", "0122", {0x1000 - 4: bytes.fromhex("92f8ad20")}),
                                   ("temporal", "032a", "0022", {0x1000 - 4: bytes.fromhex("92f8ad20")}),
                                   ("luminance", "0329", "0121", {}), ("luminance", "0229", "0221", {}), ("color", "8a5c", "0122", {}),
                                   ("high_iso", "515a", "c9b1", {}), ("high_iso", "41f2a801525a", "40f28001c9b2", {})):
            with self.subTest(name=name, old=old, new=new), self.assertRaises(N.Refused):
                N.check_switch(name, bytes.fromhex(old), bytes.fromhex(new), MadeUp(cp), 0x1000)

    def test_what_an_earlier_step_left_must_lie_in_one_line_and_differ_from_the_camera_s(self):
        entry = {"part": "color", "address": 0x12B4160, "count": 10, "stock": 1, "value": 0}
        self.assertEqual(N.lefts({"left": [entry]}), [(0x12B4160, 10, 2, 1, 0)])
        self.assertEqual(N.lefts({}), [])
        for bad in ({"address": 0x12B4138}, {"value": 1}, {"count": 11}, {"count": 0}, {"part": "chroma"}, {"stock": 256}):
            with self.subTest(bad), self.assertRaises(N.Refused):
                N.lefts({"left": [{**entry, **bad}]})
        with self.assertRaises(N.Refused):
            N.lefts({"left": [entry] * 9})

    def test_the_dialog_s_jump_is_refused_where_the_assert_is_not_what_the_body_file_says(self):
        site, assert_at, page = 0x2100, 0x2040, 0x2080
        d = {"appfw": {"dialog": {"site": site, "target_old": assert_at, "target_new": page}}}
        app = {site: N.ogmenu.b_cond(site, assert_at, 1), assert_at: struct.pack("<I", 0x90019002)}
        self.assertEqual(N.dialog_jump(d, MadeUp(app=app)), (assert_at, app[assert_at], struct.pack("<I", 0x14000010)))
        for bad in ({site: N.ogmenu.b_cond(site, page, 1)}, {assert_at: struct.pack("<I", 0xD503201F)}):
            with self.assertRaises(N.Refused):
                N.dialog_jump(d, MadeUp(app={**app, **bad}))
        self.assertIsNone(N.dialog_jump({"appfw": {}}, MadeUp()))


if __name__ == "__main__":
    unittest.main()
