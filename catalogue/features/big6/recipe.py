# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

"""Big 6 recipe: Sony's HOME custom-key function on a camera's movie custom keys.

Sony's custom-key table has a HOME item (it opens the Big 6 Home Screen, screen 6). Its key-type bytes are on only in the FX2's
product column, so other bodies never offer HOME in their custom-key lists. The change sets the body's own column bytes for the
movie key types 0xe, 0xf and 0x13 (item + 4 + column * 14 + 6 / 7 / 11), 0 -> 1. Nothing else.

The inputs (one camera and firmware, in its big6.json) name the places in that camera's appFw.so. Before writing anything this
recipe re-reads every one of them in the camera's own file and refuses if one is not as the inputs say:
  - the body's column, through the menu's own class lookup: the menu_item getter returns value_table[feature index] (its ADRP / ADD
    give the table); the column function calls it, then takes byte_table[value - 1] for values 1..N, else its default column (its
    SUB / CMP / MOV / B.HI / ADRP / ADD / LDRB give N, the default and the table). The column so found must be inputs.column, and
    the table's widest column must match inputs.columns. The class's name and feature index are the scan's answer (the camera sets
    the index at start-up from its model): the recipe cannot confirm from appFw.so which class the camera is, only that the
    column follows from that class. The custom-key table alone cannot tell: most columns pass every other check below;
  - the item is in the first loaded segment (address = file offset), its data index is HOME's leaf number, and the items before and
    after it are custom-key items (data index < 10000, column bytes 0 / 1 / 2);
  - HOME's key types: on in the FX2's column only, type 0x13 only; the body's own column all zero (the three bytes are 0);
  - the body's Movie Shooting item has exactly the key types 8, 9, 0xd, 0xe, 0xf, 0x13 on in the body's column (the movie key
    types the three bytes are for);
  - the HOME leaf: press / release events at +0x18 / +0x1c, and it is shown in the body's column;
  - Sony's Home opener is in its handler-table slot (R_AARCH64_RELATIVE) and builds screen 6 and the Home-state model id;
  - where the inputs name them: the group header (menu group, count) and the table's tab count.
Records: guards first (stock bytes that must be there, in address order), then the three writes, as the kit's own libraries apply
them. Guards: `neighbours` = the file's first 16 bytes, the data indexes of HOME's item and the items on each side, and the group
header if given; `table` (the A7 IV's first design) = the file's first 16 bytes, the table's tab count, the group header and HOME's
data index.

    python catalogue/features/big6/recipe.py build ILCE-7M4/6.02 --firmware <extracted update> [--inputs inputs.json]
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import catalib  # noqa: E402
from catalib import Elf, Refused  # noqa: E402

RECIPE = {"feature": "big6", "version": 1, "build": "ab422ada156d8e62d9ae363bc94c2f43"}
FILES = ["appFw.so"]

TYPE_OFF = {8: 0, 9: 1, 0xA: 2, 0xC: 3, 0xB: 4, 0xD: 5, 0xE: 6, 0xF: 7, 0x10: 8, 0x12: 9, 0x11: 10, 0x13: 11, 0x14: 12, 0x15: 13}
MOVIE_TYPES = (0xE, 0xF, 0x13)
MOVIE_SHOOTING_TYPES = [8, 9, 0xD, 0xE, 0xF, 0x13]
SCREEN = 6
OPENER_BYTES = 400

INPUTS = {                                   # key: (type, meaning)
    "design": (str, "the design's name; the card module's name"),
    "design_build": (str, "the design's build id (32 hex digits); the kit's libraries print it"),
    "ported_from": ((str, type(None)), "the design this one was ported from, or null"),
    "guards": (str, "'neighbours' or 'table' (see the recipe)"),
    "column": (int, "the body's product column in the custom-key table"),
    "columns": (int, "columns in the table (item = align4(4 + 14 * columns) bytes)"),
    "fx2_column": (int, "the column in which HOME is on in stock firmware (the FX2's)"),
    "menu_class": (dict, "{name, feature_index, getter, column_site}: the body's menu class, its feature index, the menu_item "
                         "getter and the call to it in the column function"),
    "item": (str, "HOME's custom-key item"),
    "data_index": (int, "HOME's leaf number = the item's data index"),
    "movie_item": (str, "the Movie Shooting custom-key item"),
    "group": ((dict, type(None)), "{slot, menu_group, count}: HOME's slot in its group and the group header's words, or null"),
    "table": ((dict, type(None)), "{addr, tabs}: the custom-key table and its tab count ('table' guards only), or null"),
    "leaf": (str, "the HOME leaf record"),
    "events": (list, "the leaf's press and release events"),
    "opener": (str, "Sony's Home opener function"),
    "opener_slot": (str, "its slot in the handler table"),
    "model_id": (str, "the Home Screen state's model id the opener builds"),
    "note": (str, "how the places were found and what is inferred"),
}


def need(ok, msg):
    if not ok:
        raise Refused(msg)


def hx(s, what):
    need(isinstance(s, str) and s.startswith("0x"), "%s must be a 0x... address" % what)
    return int(s, 16)


def check_inputs(i):
    need(isinstance(i, dict), "inputs must be an object")
    need(set(i) == set(INPUTS), "inputs: keys must be exactly %s (missing %s, unknown %s)"
         % (", ".join(INPUTS), sorted(set(INPUTS) - set(i)), sorted(set(i) - set(INPUTS))))
    for k, (t, _) in INPUTS.items():
        need(isinstance(i[k], t) and not isinstance(i[k], bool), "inputs.%s has the wrong type" % k)
    need(i["guards"] in ("neighbours", "table"), "inputs.guards must be 'neighbours' or 'table'")
    need(i["guards"] != "table" or (i["table"] and i["group"]), "'table' guards need inputs.table and inputs.group")
    need(i["guards"] != "neighbours" or i["table"] is None, "'neighbours' guards take no inputs.table")
    need(len(i["design_build"]) == 32 and all(c in "0123456789abcdef" for c in i["design_build"]), "inputs.design_build: 32 hex digits")
    need(len(i["events"]) == 2, "inputs.events: press and release")
    need(0 <= i["column"] < i["columns"] and 0 <= i["fx2_column"] < i["columns"] and i["column"] != i["fx2_column"], "inputs: columns")
    mc = i["menu_class"]
    need(set(mc) == {"name", "feature_index", "getter", "column_site"} and isinstance(mc["name"], str) and mc["name"]
         and isinstance(mc["feature_index"], int) and mc["feature_index"] >= 0, "inputs.menu_class: {name, feature_index, getter, column_site}")
    if i["group"]:
        need(set(i["group"]) == {"slot", "menu_group", "count"}, "inputs.group: {slot, menu_group, count}")
    if i["table"]:
        need(set(i["table"]) == {"addr", "tabs"}, "inputs.table: {addr, tabs}")


def item_bytes(i):
    return (4 + 14 * i["columns"] + 3) & ~3


def group_header(i):
    return hx(i["item"], "item") - i["group"]["slot"] * item_bytes(i) - 0xC if i["group"] else None


def sites(i):
    item = hx(i["item"], "inputs.item")
    return [item + 4 + i["column"] * 14 + TYPE_OFF[t] for t in MOVIE_TYPES]


def guard_places(i):
    """[(address, length)] in address order."""
    item, size, hdr = hx(i["item"], "inputs.item"), item_bytes(i), group_header(i)
    if i["guards"] == "neighbours":
        g = [(0, 16), (item - size, 4), (item, 4), (item + size, 4)] + ([(hdr, 12)] if hdr is not None else [])
    else:
        g = [(0, 16), (hx(i["table"]["addr"], "inputs.table.addr"), 4), (hdr, 12), (item, 4)]
    return sorted(g)


def class_column(i, e):
    """The column the menu's class lookup gives for inputs.menu_class, read from appFw.so's own code and tables."""
    mc = i["menu_class"]
    getter, site = hx(mc["getter"], "inputs.menu_class.getter"), hx(mc["column_site"], "inputs.menu_class.column_site")
    g = [e.u32(getter + 4 * k) for k in range(6)]
    page, add = catalib.a64_adrp(g[2], getter + 8), catalib.a64_add_imm(g[3])
    need(catalib.a64_adrp(g[0], getter) and page and add and add[1] == page[0] and g[5] == 0xD65F03C0,
         "%#x is not the menu_item getter (adrp, ldrsw, adrp, add, ldr, ret)" % getter)
    value_table = page[1] + add[2]
    need(catalib.a64_bl(e.u32(site), site) == getter, "%#x is not a call to the getter %#x" % (site, getter))
    x = [e.u32(site + 4 + 4 * k) for k in range(7)]
    page, add = catalib.a64_adrp(x[4], site + 20), catalib.a64_add_imm(x[5])
    idx = x[0] & 0x1F                                                     # sub wN, w0, #1 / cmp wN, #N-1 / ... ldrb [table, wN]
    need(x[0] & 0xFFFFFFE0 == 0x51000400 and x[1] & 0xFFC0001F == 0x7100001F and (x[1] >> 5) & 0x1F == idx
         and x[2] & 0xFFE00000 == 0x52800000 and x[3] & 0xFF00001F == 0x54000008 and page and add and add[1] == page[0]
         and x[6] & 0xFFE00C00 == 0x38600800 and (x[6] >> 16) & 0x1F == idx and (x[6] >> 5) & 0x1F == add[0],
         "the code after %#x is not the column lookup (sub, cmp, mov, b.hi, adrp, add, ldrb)" % site)
    values, default, byte_table = ((x[1] >> 10) & 0xFFF) + 1, (x[2] >> 5) & 0xFFFF, page[1] + add[2]
    table = list(e.at(byte_table, values))
    value = e.u32(value_table + 4 * mc["feature_index"])
    return (table[value - 1] if 1 <= value <= values else default), max(max(table), default) + 1


def verify(i, data):
    check_inputs(i)
    e = Elf(data["appFw.so"])
    d = e.d
    need(e.first_is_flat, "appFw.so: its first loaded segment is not at file offset 0, address 0")
    col, ncols, size = i["column"], i["columns"], item_bytes(i)
    found, widest = class_column(i, e)
    need(found == col, "the menu's class lookup gives column %d for class %s, not %d" % (found, i["menu_class"]["name"], col))
    need(widest == ncols, "the class lookup's widest column says %d columns, not %d" % (widest, ncols))
    item = hx(i["item"], "inputs.item")
    cols_of = lambda va: {c: [t for t in TYPE_OFF if d[e.off(va) + 4 + c * 14 + TYPE_OFF[t]]] for c in range(ncols)}  # noqa: E731
    need(item + size <= e.seg0_end, "HOME's item is not in the first segment")
    need(e.u32(item) == i["data_index"], "the item's data index is %d, not HOME's leaf number %d" % (e.u32(item), i["data_index"]))
    for nb in (item - size, item + size):
        o = e.off(nb)
        need(e.u32(nb) < 10000 and max(d[o + 4:o + 4 + 14 * ncols]) <= 2, "item %#x next to HOME is not a custom-key item" % nb)
    on = {c: v for c, v in cols_of(item).items() if v}
    need(on == {i["fx2_column"]: [0x13]}, "HOME's key types are not 'column %d only, type 0x13 only': %r" % (i["fx2_column"], on))
    mv = hx(i["movie_item"], "inputs.movie_item")
    ref = sorted(cols_of(mv)[col])
    need(e.u32(mv) < 10000 and ref == sorted(MOVIE_SHOOTING_TYPES), "Movie Shooting's key types in column %d are %r" % (col, ref))
    hdr = group_header(i)
    if hdr is not None:
        mg, _title, cnt = (e.u32(hdr), e.u32(hdr + 4), e.u32(hdr + 8))
        need((mg, cnt) == (i["group"]["menu_group"], i["group"]["count"]), "the group header at %#x reads %r" % (hdr, (mg, cnt)))
    if i["table"]:
        t = hx(i["table"]["addr"], "inputs.table.addr")
        need(e.u32(t) == i["table"]["tabs"], "the custom-key table at %#x has %d tabs, not %d" % (t, e.u32(t), i["table"]["tabs"]))
        need(t < item, "the table is after HOME's item")
    lf = hx(i["leaf"], "inputs.leaf")
    ev = [hx(x, "inputs.events") for x in i["events"]]
    need([e.u32(lf + 0x18), e.u32(lf + 0x1C)] == ev, "the leaf's press / release events are not %s" % i["events"])
    need(e.u16(lf + 0x2C + 2 * col) == 1, "the HOME leaf is not shown in column %d" % col)
    opener, slot, model = hx(i["opener"], "inputs.opener"), hx(i["opener_slot"], "inputs.opener_slot"), hx(i["model_id"], "inputs.model_id")
    need(e.relative(slot) == opener, "Sony's Home opener %#x is not in handler-table slot %#x" % (opener, slot))
    body = e.at(opener, OPENER_BYTES)
    movz = lambda v: [(0x52800000 | (v << 5) | r).to_bytes(4, "little") for r in range(32)]  # noqa: E731
    need(any(m in body for m in movz(model)) and any(m in body for m in movz(SCREEN)), "the opener does not build %#x and 6" % model)
    for va in sites(i):
        need(e.off(va) == va and d[va] == 0, "the byte at %#x is not a stock 0 in the first segment" % va)
    places = sorted([(va, 1) for va in sites(i)] + guard_places(i))
    need(all(a + n <= b for (a, n), (b, _) in zip(places, places[1:])), "guards and sites overlap")


def modules(i, read):
    """The card records (alext/1 target modules). read(file, address, length) gives the stock bytes."""
    check_inputs(i)
    place = lambda va: {"space": "app", "file": "appFw.so", "addr": hex(va)}  # noqa: E731
    ops = [{"op": "guard", **place(va), "bytes": read("appFw.so", va, n).hex()} for va, n in guard_places(i)]
    ops += [{"op": "write", **place(va), "old": "00", "new": "01"} for va in sites(i)]
    return [{"name": i["design"], "kind": "patchset", "ops": ops}]


if __name__ == "__main__":
    sys.exit(catalib.recipe_main(sys.modules[__name__]))
