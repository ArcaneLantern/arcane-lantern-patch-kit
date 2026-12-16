# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

"""words2mod.py: turn the kit's coprocessor-word designs and its appFw step design into bundle modules (ArcaneLantern Boot 1.3, 2026-12-10).

The kit applies these over USB with step libraries built from generated tables (camera_tests/CT6_memory_read_check/helper/):
  expected_words_<design>.h   level 16 (lcdfill_v2, nrsoff_v1): coprocessor words (address, stock, changed) and guards beside them
  expected_dmm_<design>.h     level 13 (dmmwb4688_v1): the memory manager's four words, the records they lie in, the parent's records,
                              the keys whose units must not exist yet, and how many units of the new size must fit the parent
  expected_mp_<design>.h      levels 18-20 (lcdcycle_v7): appFw.so sites (kind 1, in apply order: the cave, then the hook) and guards
                              (kind 0) in appFw.so and in the av-cam image
This turns the same tables into the records of the bundle format, for the loader's interpreter (core API 4), in the kit's own order:
  words:  guards; the words, in the table's order                                          (space cp)
  dmm:    the compiled check dmm_units_free (the kit's precheck, with the keys and the pointers of readcheck.c's level 13); every byte of
          the four records but the sites' four, and the parent's four records, as guards; the four words, in the table's order
  mp:     the av-cam guards (space avcam); the appFw.so guards; the sites, contiguous ones as one write (the cave is 1,440 bytes)
Nothing here is new knowledge: every byte comes from the kit's tables, which come from the designs and the 6.02 files.
"""
import os
import re
import struct
from pathlib import Path

HERE = Path(__file__).resolve().parent
# The kit's helper files are not in this repository yet: AL_MAP names the working tree that holds them.
HELPER = Path(os.environ.get("AL_MAP", HERE.parent.parent)) / "camera_tests" / "CT6_memory_read_check" / "helper"
APPFW_FILE_END = 0x50BBA57                   # appFw.so 6.02: its first segment's bytes end here (memsz = filesz); its page at 0x50bc000


def _bytes(s):
    return bytes(int(x, 16) for x in re.findall(r"0x([0-9a-fA-F]{2})", s))


def words(design):
    """(sites [(address, stock, changed)], guards [(address, bytes)]) of expected_words_<design>.h."""
    t = (HELPER / ("expected_words_%s.h" % design)).read_text(encoding="utf8")
    assert '#define WORDS_DESIGN "%s"' % design in t
    w = t[t.index("ram_words[] = {"):t.index("};", t.index("ram_words[] = {"))]
    sites = [(int(a, 16), _bytes(s), _bytes(c)) for a, s, c in re.findall(r"\{ (0x[0-9a-f]+), \{([^}]*)\}, \{([^}]*)\} \}", w)]
    g = t[t.index("ram_guards[] = {"):t.index("};", t.index("ram_guards[] = {"))]
    guards = [(int(a, 16), _bytes(b)[:int(n)]) for a, n, b in re.findall(r"\{ (0x[0-9a-f]+), (\d+), \{([^}]*)\} \}", g)]
    assert sites and all(len(s) == 4 and len(c) == 4 for _, s, c in sites) and all(len(b) >= 1 for _, b in guards)
    assert "mask" not in t, "a masked word: not converted (the loader writes whole places)"
    return sites, guards


# A module of coprocessor words is applied at the start of a battery session AND AGAIN AFTER EVERY WAKE: the power switch puts the
# camera to sleep, and when it wakes the coprocessor has started again with its own memory (the loader's gate stays to put such a
# module back, from version 1.6). A module that writes the camera application is "session" only: the application keeps its memory.
WHEN_CP = ["session", "wake"]

def words_module(design, name, version=1):
    sites, guards = words(design)
    ops = [{"op": "guard", "space": "cp", "addr": hex(a), "bytes": b.hex()} for a, b in guards]
    ops += [{"op": "write", "space": "cp", "addr": hex(a), "old": s.hex(), "new": c.hex()} for a, s, c in sites]
    return {"name": name, "version": version, "class": "data", "kind": "patchset", "when": WHEN_CP, "ops": ops}


def dmm_constants():
    """The level-13 constants of readcheck.c: the page of pointers, the workspace and unit pointers, the pool's shape."""
    t = (HELPER / "readcheck.c").read_text(encoding="utf8")
    i = t.index("#define DMM_GLOBALS")
    blk = t[i:i + 1500]
    v = {k: int(re.search(r"#define %s (0x[0-9a-fA-F]+)U" % k, blk).group(1), 16) for k in ("DMM_GLOBALS", "G_WORKSPACE", "G_UNITS", "WS_UNITS_AT", "N_OBJ", "OBJ")}
    assert v == {"DMM_GLOBALS": 0x1472000, "G_WORKSPACE": 0xABC, "G_UNITS": 0x610, "WS_UNITS_AT": 0x107E0, "N_OBJ": 0x580, "OBJ": 0x50}, v
    return v


def dmm(design):
    t = (HELPER / ("expected_dmm_%s.h" % design)).read_text(encoding="utf8")
    assert '#define DMM_DESIGN "%s"' % design in t
    sec = lambda name: t[t.index(name):t.index("};", t.index(name))]
    fit = [int(x.rstrip("U")) for x in re.findall(r"(\d+)U", sec("dmm_fit[2] = {"))]
    sites = [(int(a, 16), _bytes(s), _bytes(c)) for a, s, c in re.findall(r"\{ (0x[0-9a-f]+), \{([^}]*)\}, \{([^}]*)\} \}", sec("dmm_sites[] = {"))]
    rec = lambda name: [(int(a, 16), int(o, 0), _bytes(f)) for a, o, f in re.findall(r"\{ (0x[0-9a-f]+), (0x[0-9a-f]+|\d+), \{([^}]*)\} \}", sec(name))]
    recs, parents = rec("dmm_recs[] = {"), rec("dmm_parents[] = {")
    keys = [int(x, 16) for x in re.findall(r"0x([0-9a-f]+)", sec("dmm_busy_keys[] = {"))]
    assert len(fit) == 2 and len(sites) == 4 and len(recs) == 4 and len(parents) >= 1 and 1 <= len(keys) <= 16
    for (a, o, f), (sa, s, c) in zip(recs, sites):                        # each record holds its site, the file's bytes there the stock
        assert a + o == sa and f[o:o + 4] == s, "a record does not hold its site as the file has it"
    for a, o, f in parents:                                               # the parent's size (+12) holds `fit[1]` units of the new size
        assert struct.unpack_from("<I", f, 12)[0] >= fit[0] * fit[1], "two units of the new size do not fit the parent (as in the file)"
    return {"fit": fit, "sites": sites, "recs": recs, "parents": parents, "keys": keys}


def dmm_module(design, name, version=1):
    D, K = dmm(design), dmm_constants()
    body = struct.pack("<IIIIII", K["DMM_GLOBALS"] + K["G_WORKSPACE"], K["DMM_GLOBALS"] + K["G_UNITS"], K["WS_UNITS_AT"], K["N_OBJ"], K["OBJ"], len(D["keys"]))
    body += b"".join(struct.pack("<I", k) for k in D["keys"])
    ops = [{"op": "check", "space": "cp", "check": "dmm_units_free", "bytes": body.hex()}]
    for a, o, f in D["recs"]:                                              # every byte of the record but the site's four
        if o:
            ops.append({"op": "guard", "space": "cp", "addr": hex(a), "bytes": f[:o].hex()})
        if o + 4 < len(f):
            ops.append({"op": "guard", "space": "cp", "addr": hex(a + o + 4), "bytes": f[o + 4:].hex()})
    for a, o, f in D["parents"]:
        ops.append({"op": "guard", "space": "cp", "addr": hex(a), "bytes": f.hex()})
    ops += [{"op": "write", "space": "cp", "addr": hex(a), "old": s.hex(), "new": c.hex()} for a, s, c in D["sites"]]
    return {"name": name, "version": version, "class": "data", "kind": "patchset", "when": WHEN_CP, "ops": ops}


def mp(design):
    t = (HELPER / ("expected_mp_%s.h" % design)).read_text(encoding="utf8")
    assert '#define MP_DESIGN "%s"' % design in t and '#define MP_LIB "appFw.so"' in t and "#define MP_LM_ORDERED 1" in t
    rows = lambda name: [(int(o, 16), int(n), int(k), _bytes(s)[:int(n)], _bytes(c)[:int(n)])
                         for o, n, k, s, c in re.findall(r"\{ (0x[0-9a-f]+), (\d+), (\d), \{([^}]*)\}, \{([^}]*)\} \}",
                                                         t[t.index(name):t.index("};", t.index(name))])]
    av, lm = rows("mp_av[] = {"), rows("mp_lm[] = {")
    first, nbytes = int(re.search(r"#define MP_AV_FIRST (0x[0-9a-fA-F]+)UL", t).group(1), 16), int(re.search(r"#define MP_AV_BYTES (0x[0-9a-fA-F]+)UL", t).group(1), 16)
    assert all(k == 0 for _, _, k, _, _ in av) and all(first <= o and o + n <= first + nbytes for o, n, _, _, _ in av), "the av-cam image is guarded only"
    return av, lm


def mp_module(design, name, version=1, appfw_file_end=APPFW_FILE_END):
    """appfw_file_end: where the bytes of appFw.so's first segment end (its file size there); the A7 IV 6.02's by default."""
    end = appfw_file_end
    av, lm = mp(design)
    ops = [{"op": "guard", "space": "avcam", "addr": hex(o), "bytes": s.hex()} for o, n, k, s, c in av]
    for o, n, k, s, c in lm:
        if k:
            continue
        if o < end < o + n:                                     # across the end of the file's bytes: the two parts apart
            cut = end - o
            ops.append({"op": "guard", "space": "app", "file": "appFw.so", "addr": hex(o), "bytes": s[:cut].hex()})
            ops.append({"op": "guard", "space": "app", "file": "appFw.so", "addr": hex(end), "bytes": s[cut:].hex()})
        else:
            ops.append({"op": "guard", "space": "app", "file": "appFw.so", "addr": hex(o), "bytes": s.hex()})
    run = None
    for o, n, k, s, c in lm + [(None, 0, 1, b"", b"")]:                   # the sites in the table's order, contiguous ones as one write
        if k != 1:
            continue
        if run and o is not None and run[0] + len(run[1]) == o:
            run = (run[0], run[1] + s, run[2] + c)
            continue
        if run:
            ops.append({"op": "write", "space": "app", "file": "appFw.so", "addr": hex(run[0]), "old": run[1].hex(), "new": run[2].hex()})
        run = (o, s, c) if o is not None else None
    return {"name": name, "version": version, "class": "code", "kind": "app-code", "when": ["session"], "ops": ops}


if __name__ == "__main__":
    import json
    for f, d, n in ((words_module, "nrsoff_v1", "nrsoff-v1"), (dmm_module, "dmmwb4688_v1", "dmmwb4688-v1"), (words_module, "lcdfill_v2", "lcdfill-v2"),
                    (mp_module, "lcdcycle_v7", "lcdcycle-v7")):
        m = f(d, n)
        print("%-14s %-5s %3d records: %s" % (n, m["class"], len(m["ops"]), json.dumps([(o["op"], o["space"], o.get("addr"), len(o.get("old", o.get("bytes", ""))) // 2) for o in m["ops"]])[:300]))
