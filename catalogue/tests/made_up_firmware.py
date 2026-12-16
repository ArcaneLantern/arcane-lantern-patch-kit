# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

"""A made-up camera for the tests, so that the parts of the tools that read a camera's own files can run without firmware.

`app_fw()` builds a small 64-bit ELF file in which the Big 6 recipe (features/big6/recipe.py) finds everything it checks: the
menu's class lookup, the custom-key items, the HOME leaf and the opener in its handler-table slot. `inputs()` names those places.
MadeUpCamera puts it in a copy of the catalogue as camera TEST-1, firmware 1.00, with the tools' own commands.

Nothing here is a camera's: no byte, place or number comes from a firmware file, and none of it may be copied into the
catalogue. When the recipe checks something new, this file has to give it that too.

Python 3.11 or newer, standard library only."""

import contextlib
import io
import shutil
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from support import C, CatalogueCopy, run, write  # noqa: E402

MODEL, FIRMWARE, EXTRACTED_AS = "TEST-1", "1.00", "test1_100"
CAMERA = "%s/%s" % (MODEL, FIRMWARE)


def camera_toml(family, **change):
    """The made-up camera's camera.toml: every key the catalogue asks of a body, with `change` over them."""
    top = {"model": MODEL, "id": "test1", "name": "Made-up camera", "full_name": "Made-up camera", "family": family, "line": "Alpha",
           "order": 1, "firmware": [FIRMWARE], "stage": "Made up for the tests"}
    top.update(change)
    return C.dump_toml({k: v for k, v in top.items() if v is not None}, C.header_tables() + [(["menus"], {"version": "MENU › Version"})])
VERSION_TXT = "00000_0.0000000000"
FEATURE = "big6"

SIZE = 0xA00
COLUMNS, COLUMN, FX2_COLUMN = 4, 3, 1                 # the table's columns, the made-up body's, and the one HOME is on in
ITEM_BYTES = (4 + 14 * COLUMNS + 3) & ~3
DYNAMIC, RELA = 0x100, 0x140
GETTER, COLUMN_SITE = 0x200, 0x240
VALUE_TABLE, BYTE_TABLE = 0x300, 0x340
BYTES = [0, 1, 3, 2]                                  # class value 1..4 -> column
VALUES = [1, 2, 3, 4, 9]                              # feature index -> class value (9: none of them, so the default column)
FEATURE_INDEX, DEFAULT_COLUMN = 2, 0                  # value 3 -> column 3
TABLE, TABS = 0x400, 3
GROUP, MENU_GROUP, COUNT, SLOT = 0x440, 7, 4, 2       # the group header, then COUNT items; HOME is item SLOT
ITEMS = GROUP + 12
MOVIE_ITEM, ITEM = ITEMS, ITEMS + SLOT * ITEM_BYTES
DATA_INDEX = 777
LEAF, EVENTS = 0x600, [0x5001, 0x5002]
OPENER_SLOT, OPENER, MODEL_ID = 0x700, 0x800, 0x1234


def adrp(rd, pc, target):
    imm = (target >> 12) - (pc >> 12)
    return 0x90000000 | (imm & 3) << 29 | ((imm >> 2) & 0x7FFFF) << 5 | rd


def add_imm(rd, rn, imm):
    return 0x91000000 | imm << 10 | rn << 5 | rd


def bl(pc, target):
    return 0x94000000 | ((target - pc) >> 2) & 0x3FFFFFF


def movz(rd, imm):
    return 0x52800000 | imm << 5 | rd


RET = 0xD65F03C0


def app_fw(mod, change=None):
    """The made-up appFw.so as bytes. mod: the Big 6 recipe (for its key-type offsets). change(buffer) may alter it."""
    b = bytearray(SIZE)

    def put(at, fmt, *values):
        struct.pack_into("<" + fmt, b, at, *values)

    def words(at, *ws):
        put(at, "%dI" % len(ws), *ws)

    def item(at, data_index, on):
        put(at, "I", data_index)
        for column, types in on.items():
            for t in types:
                b[at + 4 + column * 14 + mod.TYPE_OFF[t]] = 1

    put(0, "16sHHIQQQIHHHHHH", b"\x7fELF\x02\x01\x01", 3, 183, 1, 0, 0x40, 0, 0, 64, 56, 2, 0, 0, 0)
    put(0x40, "IIQQQQQQ", 1, 5, 0, 0, 0, SIZE, SIZE, 0x1000)                 # one loaded segment: file offset = address
    put(0x78, "IIQQQQQQ", 2, 6, DYNAMIC, DYNAMIC, DYNAMIC, 64, 64, 8)
    put(DYNAMIC, "qQqQqQqQ", 7, RELA, 8, 48, 9, 24, 0, 0)                     # the relocation table: where, how long
    put(RELA, "QQqQQq", OPENER_SLOT - 0x10, 0x403, 0x900, OPENER_SLOT, 0x403, OPENER)
    # the menu_item getter: value_table[feature index]
    words(GETTER, adrp(8, GETTER, GETTER), 0xB9801108, adrp(9, GETTER + 8, VALUE_TABLE), add_imm(9, 9, VALUE_TABLE & 0xFFF),
          0xB8687920, RET)
    # the column function: bl getter; sub w8, w0, #1; cmp w8, #N-1; mov w0, #default; b.hi; adrp; add; ldrb w0, [x9, w8, uxtw]
    words(COLUMN_SITE, bl(COLUMN_SITE, GETTER), 0x51000408, 0x7100001F | (len(BYTES) - 1) << 10 | 8 << 5, movz(0, DEFAULT_COLUMN),
          0x54000048, adrp(9, COLUMN_SITE + 20, BYTE_TABLE), add_imm(9, 9, BYTE_TABLE & 0xFFF), 0x38684920, RET)
    words(VALUE_TABLE, *VALUES)
    b[BYTE_TABLE:BYTE_TABLE + len(BYTES)] = bytes(BYTES)
    put(TABLE, "I", TABS)
    put(GROUP, "III", MENU_GROUP, 0x1111, COUNT)
    item(MOVIE_ITEM, 100, {COLUMN: mod.MOVIE_SHOOTING_TYPES, 0: [8, 9]})
    item(ITEMS + ITEM_BYTES, 101, {0: [8], COLUMN: [9]})
    item(ITEM, DATA_INDEX, {FX2_COLUMN: [0x13]})
    item(ITEMS + 3 * ITEM_BYTES, 102, {2: [0xE]})
    put(LEAF + 0x18, "II", *EVENTS)
    put(LEAF + 0x2C + 2 * COLUMN, "H", 1)
    words(OPENER, movz(1, MODEL_ID), movz(2, mod.SCREEN), RET)
    if change:
        change(b)
    return bytes(b)


def inputs(guards="neighbours"):
    return {
        "design": "big6_test1_v1", "design_build": "0" * 32, "ported_from": None, "guards": guards,
        "column": COLUMN, "columns": COLUMNS, "fx2_column": FX2_COLUMN,
        "menu_class": {"name": "TEST", "feature_index": FEATURE_INDEX, "getter": hex(GETTER), "column_site": hex(COLUMN_SITE)},
        "item": hex(ITEM), "data_index": DATA_INDEX, "movie_item": hex(MOVIE_ITEM),
        "group": {"slot": SLOT, "menu_group": MENU_GROUP, "count": COUNT},
        "table": {"addr": hex(TABLE), "tabs": TABS} if guards == "table" else None,
        "leaf": hex(LEAF), "events": [hex(e) for e in EVENTS],
        "opener": hex(OPENER), "opener_slot": hex(OPENER_SLOT), "model_id": hex(MODEL_ID),
        "note": "Made up for the tests. No camera has these places.",
    }


def recipe_build(mod, *argv):
    """The recipe's own command line (catalib.recipe_main), in this process. Returns (exit code, printed, printed as errors)."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = C.recipe_main(mod, [str(a) for a in argv])
    return rc, out.getvalue(), err.getvalue()


class MadeUpCamera(CatalogueCopy):
    """A copy of the catalogue that holds only the made-up camera, made with `catalogue.py firmware` and the recipe's `build`
    from an extracted update in a temporary folder (self.updates / EXTRACTED_AS)."""

    GUARDS = "neighbours"

    def setUp(self):
        super().setUp()
        family = sorted(p.stem for p in (self.root / "families").glob("*.toml"))[0]
        shutil.rmtree(self.root / "cameras")
        write(self.root / "cameras" / MODEL / "camera.toml", camera_toml(family))
        self.mod = C.load_recipe(FEATURE)
        self.data = app_fw(self.mod)
        self.updates = self.repo / "updates"
        self.update = self.updates / EXTRACTED_AS
        self.app_fw = self.update / "lib" / "appFw.so"
        self.app_fw.parent.mkdir(parents=True)
        self.app_fw.write_bytes(self.data)
        write(self.update / "dev" / "version.txt", VERSION_TXT + "\n")
        self.vd = "cameras/" + CAMERA
        self.firmware_toml = self.vd + "/firmware.toml"
        self.feature_file = "%s/%s.json" % (self.vd, FEATURE)
        self.inputs_file = self.repo / "inputs.json"
        write(self.inputs_file, C.dumps(inputs(self.GUARDS)))
        rc, out, err = run("firmware", CAMERA, "--firmware", self.update, "--extracted-as", EXTRACTED_AS, "--file", "appFw.so")
        self.assertEqual((rc, err), (0, ""), out)
        rc, out, err = recipe_build(self.mod, "build", CAMERA, "--firmware", self.update, "--inputs", self.inputs_file)
        self.assertEqual((rc, err, out), (0, "", "%s: written\n" % self.feature_file))

    def ops(self, kind):
        return [op for op in C.load_json(self.root / self.feature_file)["target"]["modules"][0]["ops"] if op["op"] == kind]
