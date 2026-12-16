# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

"""records.py: the shared recipe of a feature that is a design's card records, imported from a kit (import_design.py).

Most features are not found by a recipe of their own: a kit's design already says where every place is, and the card module is
made from it. Such a feature's inputs (one camera and firmware) are that module's records, with what can be read from the camera's
own file left out of them: this recipe reads it back and refuses anything the file does not confirm.

The inputs:
  design         the design's name (a card module's name is it with "_" as "-")
  design_build   the design's build id (32 hex digits), or null
  from           where the records came from (the kit's helper table, by name)
  core_api_min   the loader's core interface the records need (4 for anything in the coprocessor's space)
  allocs         the blocks the modules need in the loader's slots: [{name, slot: code | data, bytes, align}]; the card builder
                 places them (catalogue.py card), so no slot offset is written here
  modules        the modules, in order (a choice: several, each starting with its WHEN record, all with one choice name); each
                 {name, kind, ops}, as an alext/1 target's modules (the feature's class and when are its feature.toml's)
  note           how the design was made and what is inferred

A record in the camera application's own file (space "app", file appFw.so):
  guard  {addr, len}            the guard's bytes are read from the file
  write  {addr, new}            its old bytes are read from the file
  ptr    {addr, old, new}       old {file, off} must be the file's relocation at that place; new may name an alloc
  tree, when                    as the kit has them (a container's entry, the camera's state): the loader checks them on the camera
A record in a block ("alloc" instead of "file"): guard {addr, bytes}, write {addr, new} (old: zeros).
A place in a loaded segment's file bytes has those bytes as its stock; a place in a segment's zero-filled part (past its file
bytes, up to its size in memory) has zeros. The rest of the first segment's last page (its tail) is mapped from the file's page,
so it holds the file's bytes there: zeros where the next segment's file bytes begin on a later page (the A7 IV), that segment's
first bytes where they begin inside that page (the A1, the A7S III).
Records in the coprocessor's RAM (space "cp") and the av-cam image ("avcam") hold their stock bytes as the kit recorded them:
neither is in the files a camera's firmware.toml names, so this recipe cannot confirm them; the card builder checks that every
coprocessor write lies inside the body's coprocessor windows (platform.json), as the loader itself does.
"""

import re

from catalib import Elf, Refused

PAGE = 4096
HEX = re.compile(r"^0x[0-9a-f]+$")
HEXBYTES = re.compile(r"^(?:[0-9a-f]{2})+$")
INPUTS = ["design", "design_build", "from", "core_api_min", "allocs", "modules", "note"]
KINDS = {"patchset", "data", "app-code", "vcd-code"}
CHOICE = re.compile(r"^[a-z][a-z0-9-]{0,31}$")
SPACES = {"app", "avcam", "vcd", "cp"}


def need(ok, msg):
    if not ok:
        raise Refused(msg)


def addr_of(o, where):
    need(isinstance(o.get("addr"), str) and HEX.match(o["addr"]), "%s: addr must be a 0x... address in lower case" % where)
    return int(o["addr"], 16)


def hexbytes(v, where, what):
    need(isinstance(v, str) and HEXBYTES.match(v), "%s: %s must be bytes as lower-case hex" % (where, what))
    return bytes.fromhex(v)


def check_inputs(i):
    """The inputs' shape. Returns {alloc name: (slot, bytes)}."""
    need(isinstance(i, dict) and list(i) == INPUTS, "inputs: keys must be exactly %s, in that order" % ", ".join(INPUTS))
    need(isinstance(i["design"], str) and re.fullmatch(r"[a-z0-9_]{1,23}", i["design"]), "inputs.design: 1 to 23 of a-z 0-9 _")
    need(i["design_build"] is None or (isinstance(i["design_build"], str) and re.fullmatch(r"[0-9a-f]{32}", i["design_build"])),
         "inputs.design_build: 32 hex digits, or null")
    need(isinstance(i["from"], str) and i["from"] and isinstance(i["note"], str), "inputs.from and inputs.note are text")
    need(i["core_api_min"] in (1, 2, 3, 4), "inputs.core_api_min: 1 to 4")
    allocs = {}
    need(isinstance(i["allocs"], list), "inputs.allocs: a list")
    for a in i["allocs"]:
        need(isinstance(a, dict) and list(a) == ["name", "slot", "bytes", "align"] and isinstance(a["name"], str)
             and re.fullmatch(r"[a-z][a-z0-9-]{0,15}", a["name"]) and a["name"] not in allocs and a["slot"] in ("code", "data")
             and isinstance(a["bytes"], int) and 0 < a["bytes"] <= 0x100000 and a["align"] in (16, 64, 256, 1024, PAGE),
             "inputs.allocs: each {name, slot: code | data, bytes, align (16 to 4096)}, names unique")
        allocs[a["name"]] = (a["slot"], a["bytes"])
    need(isinstance(i["modules"], list) and i["modules"], "inputs.modules: at least one")
    names = set()
    for m in i["modules"]:
        need(isinstance(m, dict) and list(m) == ["name", "kind", "ops"], "a module: {name, kind, ops}")
        need(isinstance(m["name"], str) and re.fullmatch(r"[a-z0-9_]{1,23}", m["name"]) and m["name"] not in names,
             "a module's name: 1 to 23 of a-z 0-9 _, unique")
        names.add(m["name"])
        need(m["kind"] in KINDS, "module %s: kind %s" % (m["name"], " | ".join(sorted(KINDS))))
        need(isinstance(m["ops"], list) and m["ops"], "module %s: no records" % m["name"])
        for k, o in enumerate(m["ops"]):
            check_op(o, "module %s record %d" % (m["name"], k + 1), allocs)
    if any(o["space"] in ("cp", "avcam") for m in i["modules"] for o in m["ops"]):
        need(i["core_api_min"] == 4, "inputs.core_api_min must be 4: the coprocessor's and the av-cam image's spaces need core API 4")
    return allocs


def check_op(o, where, allocs):
    need(isinstance(o, dict) and o.get("op") in ("guard", "write", "ptr", "tree", "when", "check") and o.get("space") in SPACES,
         "%s: an op of guard, write, ptr, tree, when or check, in app, avcam, vcd or cp" % where)
    op, space = o["op"], o["space"]
    in_file = "file" in o
    in_alloc = "alloc" in o
    if space == "app":
        need(in_file != in_alloc, "%s: a place in the application names a file or an alloc" % where)
        if in_file:
            need(o["file"] == "appFw.so", "%s: only appFw.so" % where)
        else:
            need(o["alloc"] in allocs, "%s: no alloc %r" % (where, o["alloc"]))
    else:
        need(not in_file and not in_alloc, "%s: only a place in the application names a file or an alloc" % where)
    if op == "check":
        need(list(o) == ["op", "space", "check", "bytes"] and space == "cp", "%s: a check is {op, space: cp, check, bytes}" % where)
        hexbytes(o["bytes"], where, "bytes")
        return
    a = addr_of(o, where)
    from_file = space == "app" and in_file
    keys = {"guard": ["len"] if from_file else ["bytes"], "write": ["new"] if from_file or in_alloc else ["old", "new"],
            "ptr": ["old", "new"] + (["check"] if "check" in o else []), "tree": ["key", "old", "new"], "when": ["bytes", "choice"]}[op]
    place = ["op", "space", "file" if in_file else "alloc"] if space == "app" else ["op", "space"]
    need(list(o) == place + ["addr"] + keys, "%s: keys must be exactly %s" % (where, ", ".join(place + ["addr"] + keys)))
    if op == "guard":
        n = o["len"] if from_file else len(hexbytes(o["bytes"], where, "bytes"))
        need(isinstance(n, int) and 1 <= n <= 4096, "%s: a guard is 1 to 4096 bytes" % where)
    elif op == "write":
        new = hexbytes(o["new"], where, "new")
        need(1 <= len(new) <= 4096, "%s: a write is 1 to 4096 bytes" % where)
        if "old" in o:
            need(len(hexbytes(o["old"], where, "old")) == len(new), "%s: old and new differ in length" % where)
        n = len(new)
    elif op == "ptr":
        need(space == "app", "%s: a pointer is in the application" % where)
        for v in (o["old"], o["new"]):
            need(isinstance(v, dict) and set(v) <= {"file", "alloc", "off"} and "off" in v and not ("file" in v and "alloc" in v)
                 and isinstance(v["off"], str) and HEX.match(v["off"]), "%s: a pointer's value is {off}, with a file or an alloc" % where)
            need(v.get("file", "appFw.so") == "appFw.so", "%s: a pointer's value names appFw.so" % where)
            need("alloc" not in v or v["alloc"] in allocs, "%s: a pointer's value names no alloc %r" % (where, v.get("alloc")))
        need(o.get("check", True) is True, "%s: check is true when given" % where)
        n = 8
    elif op == "tree":
        need(space == "app" and in_file and all(isinstance(o[k], int) for k in ("key", "old", "new")), "%s: a tree entry in appFw.so" % where)
        n = 4
    else:                                                       # when
        need(space == "app" and in_file and isinstance(o["choice"], str) and CHOICE.match(o["choice"]),
             "%s: a WHEN in appFw.so, its choice a name (lower-case letters, digits, -)" % where)
        n = len(hexbytes(o["bytes"], where, "bytes"))
    if in_alloc:
        slot, size = allocs[o["alloc"]]
        need(a + n <= size, "%s: past the end of its alloc %s (%d bytes)" % (where, o["alloc"], size))


class Stock:
    """appFw.so's stock bytes at a place: a loaded segment's file bytes, zeros in a segment's zero-filled part, and the file's own
    bytes in the rest of the first segment's last page (mapped from the file's page)."""

    def __init__(self, data):
        self.e = Elf(data)
        need(self.e.first_is_flat, "appFw.so: its first loaded segment is not at file offset 0, address 0")
        self.tail = (self.e.seg0_end + PAGE - 1) // PAGE * PAGE

    def at(self, va, n):
        for k, (_t, _f, off, vaddr, _p, filesz, memsz, _a) in enumerate(self.e.loads):
            if vaddr <= va and va + n <= vaddr + filesz:
                return self.e.d[off + va - vaddr:off + va - vaddr + n]
            if k == 0 and vaddr + filesz <= va and va + n <= self.tail:     # the first segment is flat: file offset = address
                return self.e.d[va:va + n].ljust(n, b"\0")
            if vaddr + filesz <= va and va + n <= vaddr + memsz:
                return bytes(n)
        raise Refused("%#x + %d is in no loaded segment of appFw.so (or crosses the end of its file bytes)" % (va, n))


def verify(i, data):
    """Every record in appFw.so against the camera's own file; refuses on the first that does not hold."""
    check_inputs(i)
    s = Stock(data["appFw.so"])
    for m in i["modules"]:
        for k, o in enumerate(m["ops"]):
            where = "module %s record %d" % (m["name"], k + 1)
            if o["space"] != "app" or "file" not in o:
                continue
            a = int(o["addr"], 16)
            if o["op"] == "guard":
                s.at(a, o["len"])
            elif o["op"] == "write":
                old = s.at(a, len(bytes.fromhex(o["new"])))
                need(old != bytes.fromhex(o["new"]), "%s: the file already holds the new bytes at %#x" % (where, a))
            elif o["op"] == "ptr" and "file" in o["old"]:
                want = int(o["old"]["off"], 16)
                got = s.e.relative(a)
                need(got == want, "%s: appFw.so's relocation at %#x is %s, not %#x" % (where, a, "none" if got is None else hex(got), want))
            elif o["op"] == "tree":
                s.at(a, 0x18)                                    # the container's root, in a loaded segment (its data, often zero-filled)
            elif o["op"] == "when":
                s.at(a, len(bytes.fromhex(o["bytes"])))          # the camera's state, in a loaded segment


def reader(data):
    """How catalib.make_file reads stock bytes for this recipe: appFw.so's own bytes, or zeros in a zero-filled part (Stock)."""
    s = Stock(data["appFw.so"])
    return lambda name, va, n: s.at(va, n)


def modules(i, read):
    """The card records (alext/1 target modules): the inputs with the stock bytes read back in."""
    check_inputs(i)
    out = []
    for m in i["modules"]:
        ops = []
        for o in m["ops"]:
            r = dict(o)
            if o["space"] == "app" and "file" in o and o["op"] == "guard":
                n = r.pop("len")
                r["bytes"] = read("appFw.so", int(o["addr"], 16), n).hex()
            elif o["space"] == "app" and o["op"] == "write" and "old" not in o:
                new = bytes.fromhex(o["new"])
                old = bytes(len(new)) if "alloc" in o else read("appFw.so", int(o["addr"], 16), len(new))
                r = {**{k: v for k, v in o.items() if k != "new"}, "old": old.hex(), "new": o["new"]}
            ops.append(r)
        out.append({"name": m["name"], "kind": m["kind"], "ops": ops})
    return out


def target_extra(i):
    return {"core_api_min": i["core_api_min"], "allocs": [dict(a) for a in i["allocs"]]}
