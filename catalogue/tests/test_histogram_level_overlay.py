# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Maximapple

"""Unit tests for the histogram-level-overlay recipe (standard library only, synthetic ELFs)."""

import importlib.util
import struct
import sys
import unittest
from pathlib import Path

sys.dont_write_bytecode = True

CATALOGUE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CATALOGUE / "tools"))

import catalib  # noqa: E402


def _load_recipe():
    path = CATALOGUE / "features" / "histogram-level-overlay" / "recipe.py"
    spec = importlib.util.spec_from_file_location("recipe_histogram_level_overlay", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _make_elf(size=0x4000):
    buf = bytearray(size)
    buf[0:16] = bytes.fromhex("7f454c46020101030000000000000000")
    struct.pack_into("<HHIQQQIHHHHHH", buf, 16, 3, 183, 1, 0, 0x40, 0, 0, 64, 56, 1, 0, 0, 0)
    struct.pack_into("<IIQQQQQQ", buf, 0x40, 1, 5, 0, 0, 0, size, size, 0x1000)
    return buf


def _elf_reader(buf):
    elf = catalib.Elf(bytes(buf))
    return lambda name, va, n: elf.at(va, n)


def _recorded_reader(ops):
    known = {}
    for op in ops:
        addr = int(op["addr"], 16)
        raw = bytes.fromhex(op["bytes"] if op["op"] == "guard" else op["old"])
        known[(op["file"], addr, len(raw))] = raw
    return lambda name, va, n: known[(name, va, n)]


class TestHistogramLevelOverlayRecipe(unittest.TestCase):
    def setUp(self):
        self.mod = _load_recipe()

    def _build_fixture(self, evf_cols, lcd_cols):
        buf = _make_elf(0x4000)
        evf_row, lcd_row = 0x1000, 0x2000
        for row, cols in ((evf_row, evf_cols), (lcd_row, lcd_cols)):
            buf[row - cols : row] = b"\x01" * cols
            buf[row : row + cols] = b"\x00\x00\x01\x00" + b"\x01" * (cols - 4)
            buf[row + cols : row + 2 * cols] = b"\x01" * cols
        inp = {
            "design": "histlevel_test_v1",
            "evf_row": hex(evf_row),
            "evf_cols": evf_cols,
            "lcd_row": hex(lcd_row),
            "lcd_cols": lcd_cols,
        }
        return buf, inp

    def test_both_layouts_roundtrip_and_non_overlapping(self):
        for evf_cols, lcd_cols in ((4, 4), (5, 8)):
            buf, inp = self._build_fixture(evf_cols, lcd_cols)
            self.mod.verify(inp, {"appFw.so": bytes(buf)})
            mods = self.mod.modules(inp, _elf_reader(buf))
            self.assertEqual(len(mods), 1)
            ops = mods[0]["ops"]
            self.assertEqual(mods, self.mod.modules(inp, _recorded_reader(ops)))
            spans = sorted(
                (int(op["addr"], 16), len(bytes.fromhex(op["bytes"] if op["op"] == "guard" else op["new"])))
                for op in ops
            )
            for (a, na), (b, _) in zip(spans, spans[1:]):
                self.assertLessEqual(a + na, b)
            writes = [op for op in ops if op["op"] == "write"]
            self.assertEqual(len(writes), 2)
            self.assertEqual([w["addr"] for w in writes], [hex(0x1003), hex(0x2003)])
            self.assertTrue(all(w["old"] == "00" and w["new"] == "01" for w in writes))

    def test_refuses_bad_row_neighbours_overlap_and_layout(self):
        buf, inp = self._build_fixture(5, 8)
        bad_row = bytearray(buf)
        bad_row[0x1000] = 0x01
        with self.assertRaises(catalib.Refused):
            self.mod.verify(inp, {"appFw.so": bytes(bad_row)})

        bad_nb = bytearray(buf)
        bad_nb[0x2000 + 8] = 0x00
        with self.assertRaises(catalib.Refused):
            self.mod.verify(inp, {"appFw.so": bytes(bad_nb)})

        with self.assertRaises(catalib.Refused):
            self.mod.verify(dict(inp, lcd_row=hex(0x1000)), {"appFw.so": bytes(buf)})

        with self.assertRaises(catalib.Refused):
            self.mod.verify(dict(inp, lcd_cols=4), {"appFw.so": bytes(buf)})


if __name__ == "__main__":
    unittest.main()
