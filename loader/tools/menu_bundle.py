# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

"""menu_bundle.py: the source of a bundle that holds the kit's menu designs as modules (ArcaneLantern Boot, session AL2, 2026-12-06).

  source(designs)  ->  the dict that alb.build() takes

`designs` is a list in the order the modules are to be applied (the kit's own order: De-Squeeze menu, Open Gate menu, the Picture
Profile block and then its rows, Big 6 last). An entry is a design name, or a CHOICE: a tuple of (design, state) pairs, of which the
camera applies the one whose state it is in, e.g. (("ogmenu_v5", "NTSC"), ("ogmenu_pal_v5", "PAL")). Each module of a choice starts
with a WHEN record on the place that tells the state (STATES below); the camera's check proves no two of one choice can both apply.
Each design with a code block gets the next whole pages of the ".code" slot and the next page of the ".data" slot; the designs of one
choice share the same pages, since only one of them is ever written. A design that goes through another design's block (the kit names
that block <name>_blk_v<n> beside <name>_v<n>; through() below) is told so. The tables come from the kit's own headers through helper/emu_pb.header(), the parser the kit's
emulation uses.
version 1.3 (core API 4, 2026-12-10): an entry may also name one of the kit's coprocessor or appFw step designs (KIT_STEPS below), turned into
a module by tools/words2mod.py from the same generated tables the kit's step libraries are built from. A bundle with any of them needs
core API 4, and its blocks must fit the slots as a version 1.3 gate shows them: the code slot less its last 4 KiB (the loader's writer), the
1 MiB data slot less its last 4 KiB (the writer's job block).
2026-12-15 (catalogue, package K): another body's designs. `target` names the body (model, /version.txt) and `appfw_file_end` where its
appFw.so's first segment ends in the file; a design's tables are looked for in helper/ and then helper_pp/ (the kit's shared menu branch:
A7C II, FX2, ZV-E10 II); a kit step of another body is an appFw step (expected_mp_<design>.h) or coprocessor words
(expected_words_<design>.h); the memory step (dmm) and the NTSC/PAL choice are known on the A7 IV only. With the defaults every A7 IV
source is what it was.
"""
import os
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
# The kit's helper files are not in this repository yet: AL_MAP names the working tree that holds them.
HELPER = Path(os.environ.get("AL_MAP", HERE.parents[1])) / "camera_tests" / "CT6_memory_read_check" / "helper"
TABLE_DIRS = (HELPER, HELPER.parent / "helper_pp")       # where a menu design's table may be (the shared menu branch's in helper_pp)
# AL_TABLES: more folders (separated as PATH is) for a design whose tables are only in its kit, such as a contributed port's
# (<kit>/windows/tools/camera_tests/CT6_memory_read_check/helper). Only the tables are read there; the converters stay AL_MAP's.
TABLE_DIRS += tuple(Path(d) for d in os.environ.get("AL_TABLES", "").split(os.pathsep) if d)
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HELPER))
import pb2mod  # noqa: E402
import words2mod  # noqa: E402

A7IV = ("ILCE-7M4", "30181_18.2026041801")
DATA_ONLY = {"big6_v1"}                                  # three bytes of a table; every other design brings or changes code


def table_dir(design, kind="pb"):
    """The folder that holds the design's generated table expected_<kind>_<design>.h, or None."""
    for d in TABLE_DIRS:
        if (d / ("expected_%s_%s.h" % (kind, design))).exists():
            return d
    return None


def header(design):
    """helper/emu_pb.header(design), read from the folder that holds its table."""
    import emu_pb as EP
    d = table_dir(design)
    assert d, "no table expected_pb_%s.h in %s" % (design, ", ".join(str(x) for x in TABLE_DIRS))
    keep = EP.HERE
    EP.HERE = d
    try:
        return EP.header(design)
    finally:
        EP.HERE = keep


def through(design):
    """The block design whose code this design goes through, or None: the kit names it <name>_blk_v<n> beside <name>_v<n>, and its
    generated table sits beside the design's own."""
    stem, sep, ver = design.rpartition("_v")
    if not sep or not ver.isdigit() or stem.endswith("_blk"):
        return None
    block = "%s_blk_v%s" % (stem, ver)
    return block if table_dir(block) else None

CODE_SLOT, DATA_SLOT = 0x10000, 0x4000                   # what the starter lends (al_start.c)
CODE_SLOT_API4, DATA_SLOT_API4 = 0xF000, 0x100000 - 0x1000  # what a gate of core API 4 lets a bundle use
KIT_STEPS = {"nrsoff_v1": words2mod.words_module, "lcdfill_v2": words2mod.words_module, "dmmwb4688_v1": words2mod.dmm_module,
             "lcdcycle_v7": words2mod.mp_module}

# The camera's NTSC/PAL Selector, as the camera application holds it (A7 IV 6.02): the entry of parameter 124
# (PRM_setting_ntsc_pal_selector) in the exclusion manager's state table, appFw.so 0x7fac268 + 24 * 124 = 0x7face08, in its zero-filled
# data. Its first three words: the parameter's number, the value the model gave it, the value the rules left: 4898 NTSC, 4899 PAL.
# Found by build/find_ntsc_pal_a7iv.py (evidence/menu/ntsc_pal_selector_a7iv_602.json): the names from the manager's own tables, the
# words from the firmware's own code run in Unicorn. NOT YET READ ON A CAMERA: the gate's report shows the bytes when a module skips.
NTSC_PAL_PLACE = 0x7FACE08
STATES = {"NTSC": struct.pack("<III", 124, 4898, 4898), "PAL": struct.pack("<III", 124, 4899, 4899)}


def when_record(state, choice):
    return {"op": "when", "space": "app", "file": pb2mod.FILE, "addr": hex(NTSC_PAL_PLACE), "bytes": STATES[state].hex(), "choice": choice}


def kit_step(entry, target, appfw_file_end):
    """The module of a kit step design (core API 4), or None when `entry` is not one."""
    if target == A7IV and entry in KIT_STEPS:
        return KIT_STEPS[entry](entry, entry.replace("_", "-"))
    if (HELPER / ("expected_mp_%s.h" % entry)).exists():                 # any other appFw step with a table, on any body
        if target == A7IV:
            return words2mod.mp_module(entry, entry.replace("_", "-"))
        assert appfw_file_end, "an appFw step of another body needs where its appFw.so's first segment ends"
        return words2mod.mp_module(entry, entry.replace("_", "-"), appfw_file_end=appfw_file_end)
    if (HELPER / ("expected_words_%s.h" % entry)).exists():
        return words2mod.words_module(entry, entry.replace("_", "-"))
    return None


def source(designs, sequence=1, made_utc=0, target=A7IV, appfw_file_end=None):
    """target: (model, /version.txt) of the body; appfw_file_end: where its appFw.so's first segment ends (another body's kit steps)."""
    mods, code, data, placed, choices, core4 = [], 0, 0, {}, 0, False
    for entry in designs:
        step = kit_step(entry, target, appfw_file_end) if isinstance(entry, str) else None
        if step:                                                           # core API 4: a coprocessor / appFw step design of the kit
            mods.append(step)
            core4 = True
            continue
        alts = entry if isinstance(entry, tuple) else ((entry, None),)
        if len(alts) > 1 or alts[0][1]:
            assert target == A7IV, "the NTSC/PAL place is known on the A7 IV 6.02 only (NTSC_PAL_PLACE)"
            choices += 1
        top_code, top_data = code, data
        for d, state in alts:
            H = header(d)
            needs = None
            block = through(d)
            if block:
                base = header(block)
                assert block in placed, "%s needs %s before it" % (d, block)
                needs = (base["ptr"][0]["va"], placed[block] + base["ptr"][0]["new"])
            mod = pb2mod.module(H, d.replace("_", "-"), "data" if d in DATA_ONLY else "code", code_off=code, data_off=data, needs=needs)
            if state:
                mod["ops"].insert(0, when_record(state, choices))
            mods.append(mod)
            if H["block"]:
                placed[d] = code
                top_code = max(top_code, code + pb2mod.code_pages(H))
                top_data = max(top_data, data + 0x1000)
        code, data = top_code, top_data
    cs, ds = (CODE_SLOT_API4, DATA_SLOT_API4) if core4 else (CODE_SLOT, DATA_SLOT)
    assert code <= cs and data <= ds, "the blocks need %#x + %#x; the slots are %#x + %#x" % (code, data, cs, ds)
    return {"sequence": sequence, "made_utc": made_utc,
            "targets": [{"model": target[0], "firmware": target[1], "core_api_min": 4 if core4 else 2 if choices else 1, "modules": mods}]}
