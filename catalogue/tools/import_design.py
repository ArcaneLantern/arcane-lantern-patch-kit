# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

"""import_design.py: a kit design's card records, as the inputs of a catalogue feature that uses the shared records recipe.

    python catalogue/tools/import_design.py ENTRY [ENTRY ...] --body ILCE-7M4/6.02 --firmware DIR --out inputs.json [--design NAME]

An ENTRY is a design of the kit (dsqmenu_v5), or a choice of designs by the camera's state (ogmenu_v7:NTSC,ogmenu_pal_v7:PAL).
Several entries make one feature whose modules go in that order (a block, then the rows that go through it).

The records are made by the loader's own converters (loader/tools/menu_bundle.py, pb2mod.py, words2mod.py), from the same
generated tables the kit's step libraries are built from. Those tables are not in this repository yet: AL_MAP names the working
tree that holds them, as for the loader's own tests. Then:
  - every place in appFw.so is checked against the camera's own file (--firmware, the extracted update): a guard's bytes and a
    write's old bytes must be the file's (in the rest of its first segment's last page, the file's own bytes there); a pointer's old value must be the file's
    relocation there. Nothing is written unless all of them hold. Those stock bytes are then left out of the inputs: the
    recipe reads them back from the file;
  - the slot files ".code" and ".data" become the feature's own blocks (allocs "code" and "data"), whole pages, so the card
    builder (catalogue.py card) places them and no slot offset is written in the catalogue;
  - records in the coprocessor's RAM and the av-cam image keep their stock bytes as the kit recorded them.
The module names are the design names. Any body the catalogue has (2026-12-15): the converters read a design's tables where the kit
keeps them (helper/, then helper_pp/ for the shared menu branch) and take the body's model, /version.txt and where its appFw.so's first
segment ends from the catalogue and the camera's own file; a choice by the video system is refused off the A7 IV 6.02, whose place alone
is known. Nothing here is sent anywhere.
"""

import argparse
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(REPO / "loader" / "tools"))
import catalib as C  # noqa: E402
import records  # noqa: E402
from catalib import Refused  # noqa: E402

PAGE = 4096
SLOT_ALLOC = {".code": "code", ".data": "data"}
# The only choice the loader's converters make is the camera's video system (menu_bundle.STATES): its modules' WHEN records name it.
CHOICE_NAME = "video"


def entries_of(args):
    """menu_bundle.source()'s entries from the command line."""
    out = []
    for a in args:
        if ":" in a:
            out.append(tuple(tuple(x.split(":", 1)) for x in a.split(",")))
        else:
            out.append(a)
    return out


def design_build(name):
    """The design's build id, from its record in the working tree, or None."""
    p = Path(os.environ.get("AL_MAP", "")) / "modding" / "designs" / (name + ".json")
    if p.is_file():
        b = json.loads(p.read_text(encoding="utf8")).get("build")
        if isinstance(b, str) and len(b) == 32:
            return b
    return None


def hexoff(v):
    return hex(int(v, 0) if isinstance(v, str) else int(v))


def convert(source, stock):
    """The modules of menu_bundle's source as records inputs, each appFw.so place checked against `stock` (records.Stock)."""
    code_end, data_end = 0, 0
    modules = []
    for m in source["targets"][0]["modules"]:
        ops = []
        for k, o in enumerate(m["ops"]):
            where = "%s record %d" % (m["name"], k + 1)
            r = {"op": o["op"], "space": o["space"]}
            f = o.get("file")
            if f in SLOT_ALLOC:
                r["alloc"] = SLOT_ALLOC[f]
            elif f is not None:
                if f != "appFw.so":
                    raise Refused("%s: a place in %s (only appFw.so and the slots are imported)" % (where, f))
                r["file"] = f
            if o["op"] == "check":
                r.update(check=o["check"], bytes=o["bytes"])
                ops.append(r)
                continue
            a = int(o["addr"], 16)
            r["addr"] = hex(a)
            if o["op"] == "guard":
                b = bytes.fromhex(o["bytes"])
                if f == "appFw.so":
                    if stock.at(a, len(b)) != b:
                        raise Refused("%s: the guard's bytes at %#x are not the camera's file's" % (where, a))
                    r["len"] = len(b)
                else:
                    r["bytes"] = o["bytes"]
            elif o["op"] == "write":
                old, new = bytes.fromhex(o["old"]), bytes.fromhex(o["new"])
                if f == "appFw.so":
                    if stock.at(a, len(old)) != old:
                        raise Refused("%s: the write's old bytes at %#x are not the camera's file's" % (where, a))
                elif f in SLOT_ALLOC:
                    if any(old):
                        raise Refused("%s: a write into a slot whose old bytes are not zeros" % where)
                    code_end = max(code_end, a + len(new)) if f == ".code" else code_end
                    data_end = max(data_end, a + len(new)) if f == ".data" else data_end
                else:
                    r["old"] = o["old"]
                r["new"] = o["new"]
            elif o["op"] == "ptr":
                vals = {}
                for key in ("old", "new"):
                    v = o[key]
                    out = {}
                    if v.get("file") in SLOT_ALLOC:
                        out["alloc"] = SLOT_ALLOC[v["file"]]
                        off = int(hexoff(v["off"]), 16)
                        if v["file"] == ".code":
                            code_end = max(code_end, off + 1)
                        else:
                            data_end = max(data_end, off + 1)
                    elif v.get("file"):
                        out["file"] = v["file"]
                    out["off"] = hexoff(v["off"])
                    vals[key] = out
                if f == "appFw.so" and "file" in vals["old"]:
                    got = stock.e.relative(a)
                    if got != int(vals["old"]["off"], 16):
                        raise Refused("%s: appFw.so's relocation at %#x is not the pointer's old value" % (where, a))
                r["old"], r["new"] = vals["old"], vals["new"]
                if o.get("check"):
                    r["check"] = True
            elif o["op"] == "tree":
                r.update(key=o["key"], old=o["old"], new=o["new"])
            elif o["op"] == "when":
                r.update(bytes=o["bytes"], choice=CHOICE_NAME)
            else:
                raise Refused("%s: a %s record (not imported)" % (where, o["op"]))
            if f in SLOT_ALLOC and o["op"] in ("guard", "write"):
                end = a + len(bytes.fromhex(o.get("bytes") or o["new"]))
                if f == ".code":
                    code_end = max(code_end, end)
                else:
                    data_end = max(data_end, end)
                if o["op"] == "write" and not any(bytes.fromhex(o["new"])):
                    continue                                          # zeros into a block that is zeros (the end of one just past a page): its room counts, but there is nothing to write
            ops.append(r)
        modules.append({"name": m["name"].replace("-", "_"), "kind": m.get("kind", "patchset"), "ops": ops})
    allocs = []
    if code_end:
        allocs.append({"name": "code", "slot": "code", "bytes": (code_end + PAGE - 1) // PAGE * PAGE, "align": PAGE})
    if data_end:
        allocs.append({"name": "data", "slot": "data", "bytes": (data_end + PAGE - 1) // PAGE * PAGE, "align": PAGE})
    return modules, allocs


def main(argv=None):
    ap = argparse.ArgumentParser(prog="import_design.py", description=__doc__.split("\n\n")[0])
    ap.add_argument("entries", nargs="+", help="designs, or a choice as design:STATE,design:STATE")
    ap.add_argument("--body", required=True, help="MODEL/FIRMWARE, e.g. ILCE-7M4/6.02")
    ap.add_argument("--firmware", required=True, help="the body's extracted update (the folder that holds 0700_part_image)")
    ap.add_argument("--out", required=True)
    ap.add_argument("--design", help="the feature's design name (default: the first entry's first design)")
    ap.add_argument("--note", default="", help="how the design was made and what is inferred")
    a = ap.parse_args(argv)
    if not os.environ.get("AL_MAP"):
        raise SystemExit("set AL_MAP to the working tree that holds the kit's helper tables (they are not in this repository yet)")
    import menu_bundle
    vd = C.version_dir(a.body)
    fw = C.load_toml(vd / "firmware.toml")
    data = C.read_files(fw, ["appFw.so"], a.firmware)
    stock = records.Stock(data["appFw.so"])
    entries = entries_of(a.entries)
    target = (vd.parent.name, fw["version_txt"])
    if target != menu_bundle.A7IV and any(not isinstance(e, str) for e in entries):
        raise Refused("a choice by the camera's video system: its place is known on the A7 IV 6.02 only (menu_bundle.NTSC_PAL_PLACE)")
    try:
        source = menu_bundle.source(entries, target=target, appfw_file_end=stock.e.seg0_end)
    except AssertionError as e:
        raise Refused("the loader's converters: %s" % e)
    modules, allocs = convert(source, stock)
    first = entries[0] if isinstance(entries[0], str) else entries[0][0][0]
    design = a.design or first
    names = [e if isinstance(e, str) else ",".join("%s (%s)" % d for d in e) for e in entries]
    inputs = {"design": design, "design_build": design_build(design),
              "from": "the kit's helper tables for %s, through loader/tools/menu_bundle.py" % "; ".join(names),
              "core_api_min": source["targets"][0]["core_api_min"], "allocs": allocs, "modules": modules, "note": a.note}
    records.check_inputs(inputs)
    records.verify(inputs, data)
    C.write_text(a.out, C.dumps(inputs))
    print("%s: %d module(s), %d record(s), blocks %s, core API %d" % (a.out, len(modules), sum(len(m["ops"]) for m in modules),
                                                                    ", ".join("%s %d" % (x["name"], x["bytes"]) for x in allocs) or "none",
                                                                    inputs["core_api_min"]))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Refused as e:
        print("REFUSED: %s" % e, file=sys.stderr)
        sys.exit(1)
