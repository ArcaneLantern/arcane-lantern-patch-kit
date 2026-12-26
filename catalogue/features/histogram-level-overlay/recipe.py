# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Maximapple
"""Enable Sony's dual-axis electronic level on EVF and LCD Histogram DISP screens in appFw.so."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import catalib
from catalib import Elf, Refused

RECIPE = {
    "feature": "histogram-level-overlay",
    "version": 1,
    "build": "cc39e1a0fc904cee55c83d6d6675e879",
}

FILES = ["appFw.so"]

LEVEL_COL = 3


def _hex(i, key):
    val = i.get(key)
    if not isinstance(val, str) or not val.startswith("0x"):
        raise Refused("inputs.%s must be a 0x... hex string" % key)
    try:
        return int(val, 16)
    except ValueError as e:
        raise Refused("inputs.%s is not valid hex: %s" % (key, e))


def _check_inputs(i):
    want = {"design", "evf_row", "evf_cols", "lcd_row", "lcd_cols"}
    if not isinstance(i, dict) or set(i) != want:
        raise Refused("inputs keys must be exactly %s" % ", ".join(sorted(want)))
    if not isinstance(i["design"], str) or not i["design"]:
        raise Refused("inputs.design must be a non-empty string")
    if i["evf_cols"] not in (4, 5) or isinstance(i["evf_cols"], bool):
        raise Refused("inputs.evf_cols must be 4 or 5")
    if i["lcd_cols"] not in (4, 8) or isinstance(i["lcd_cols"], bool):
        raise Refused("inputs.lcd_cols must be 4 or 8")
    if (i["evf_cols"], i["lcd_cols"]) not in ((4, 4), (5, 8)):
        raise Refused("unsupported (evf_cols, lcd_cols) pair: %r" % ((i["evf_cols"], i["lcd_cols"]),))


def _non_overlapping(spans):
    ordered = sorted(spans, key=lambda s: s[0])
    for (s0, n0, k0), (s1, n1, k1) in zip(ordered, ordered[1:]):
        if s0 + n0 > s1:
            raise Refused("%s (%#x+%d) overlaps %s (%#x)" % (k0, s0, n0, k1, s1))


def _expected_row(cols):
    return b"\x00\x00\x01\x00" + b"\x01" * (cols - 4)


def verify(i, data):
    _check_inputs(i)
    elf = Elf(data["appFw.so"])
    if not elf.first_is_flat:
        raise Refused("first PT_LOAD does not map the file header at 0")

    spans = [(0, 16, "elf_header")]
    for label, row_key, cols_key in (
        ("evf", "evf_row", "evf_cols"),
        ("lcd", "lcd_row", "lcd_cols"),
    ):
        row = _hex(i, row_key)
        cols = i[cols_key]
        if row < 16 + cols or row + 2 * cols > elf.seg0_end:
            raise Refused("%s_row (%#x) is outside the first load segment" % (label, row))
        got = elf.at(row, cols)
        exp = _expected_row(cols)
        if got != exp:
            raise Refused("%s_row (%#x) reads %s, expected %s" % (label, row, got.hex(), exp.hex()))
        prev_row = elf.at(row - cols, cols)
        next_row = elf.at(row + cols, cols)
        ones = b"\x01" * cols
        if prev_row != ones or next_row != ones:
            raise Refused("%s_row (%#x) neighbouring rows are not all 0x01" % (label, row))
        spans.append((row - cols, 3 * cols, label))

    _non_overlapping(spans)


def _guard(read, va, n):
    return {
        "op": "guard",
        "space": "app",
        "file": "appFw.so",
        "addr": hex(va),
        "bytes": read("appFw.so", va, n).hex(),
    }


def _write_byte(read, va):
    old = read("appFw.so", va, 1)
    if old != b"\x00":
        raise Refused("expected stock byte 00 at %#x, got %s" % (va, old.hex()))
    return {
        "op": "write",
        "space": "app",
        "file": "appFw.so",
        "addr": hex(va),
        "old": old.hex(),
        "new": "01",
    }


def modules(i, read):
    _check_inputs(i)
    evf_row = _hex(i, "evf_row")
    evf_cols = i["evf_cols"]
    lcd_row = _hex(i, "lcd_row")
    lcd_cols = i["lcd_cols"]

    ops = [_guard(read, 0, 16)]
    for row, cols in ((evf_row, evf_cols), (lcd_row, lcd_cols)):
        ops.append(_guard(read, row, LEVEL_COL))
        if cols > LEVEL_COL + 1:
            ops.append(_guard(read, row + LEVEL_COL + 1, cols - LEVEL_COL - 1))
    ops.append(_write_byte(read, evf_row + LEVEL_COL))
    ops.append(_write_byte(read, lcd_row + LEVEL_COL))
    return [{"name": i["design"], "kind": "patchset", "ops": ops}]


if __name__ == "__main__":
    raise SystemExit(catalib.recipe_main(sys.modules[__name__]))
