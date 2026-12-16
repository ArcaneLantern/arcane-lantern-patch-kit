# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

"""Platform recipe: one camera body's facts for the start-up loader (loader/), as cameras/<MODEL>/<FIRMWARE>/platform.json.

The loader's sources name no camera. Everything they need to know about one body and firmware is in this file, and loader/build.py
builds that body's loader from it. The file has two parts.

`facts` are read by this recipe out of the camera's own files, and read again at every build and every check that has the files:
  im.elf         a fixed-address program. The loader's stub goes into the zero bytes the file holds between the end of its code
                 and the start of its data (first 8-byte boundary); the status block goes after the end of its data, in the rest of
                 that page, which the kernel zeroes (second 16-byte boundary: one spare word row before it).
  libMWF.so      the camera's own "call a user function" routine: the two symbols it calls through (a function pointer and its
                 argument), the two address words it loads them through, and where the routine is. The routine is found by what it
                 does (it loads the function pointer through its address word, tests it, and calls it), and must be the only one.
                 Its first 64 bytes are kept: the loader compares them on the camera before it uses the routine.
  libsencore.so  the three functions the loader's coprocessor writer calls (allocate, free, transfer), by symbol, and the first
                 32 bytes of each, which the loader compares on the camera.
  appFw.so       the range of its program code (its sections marked executable), and the zero bytes after its code, up to the end
                 of that page or to where the file's next part begins, whichever comes first. A bundle may use them for code;
                 how many there are differs from body to body.

`inputs` are the facts no file of the update holds, kept by hand. Each says where it was seen:
  app             the camera application's process id (read on a camera: it is the same at every start, because the application
                  is restored from the start-up snapshot). null until it is read: the body then has the RAM-only route only
                  (the starter hands the id to the RAM-only gate), and the report of one RAM-only try gives it
  card_driver_markers   device nodes whose presence shows a card driver is up (read on a camera, with each slot empty in turn).
                  An empty list until they are read: the RAM-only route only
  coprocessor     the RAM range that may be read; the memory manager's pool; the av-cam image's read-only pages; the write
                  windows (each naming the design it is for; none until a design has run on the body: no bundle may then write
                  its coprocessor); every area the camera saves to its settings backup; the field offsets of the memory
                  manager's unit record. null while they are not read for this body: its loader's writer then has no window
                  and an empty read range, so it reads and writes nothing of the coprocessor, and no card for the body may
                  hold a coprocessor or av-cam record
The recipe refuses inputs that cannot be right: a window that is not whole 64-byte lines, lies outside the readable range or meets
a saved area; a pool or range that is empty; a process id that is no process id. It cannot confirm from the files that an input is
what the camera has: that is what the run named in each `seen` is for. Never write an input you have not read on a camera or in
its files.

    python catalogue/platform/recipe.py build ILCE-7M4/6.02 --firmware <extracted update> [--inputs inputs.json]
    python catalogue/platform/recipe.py build --all --firmware-root <folder of extracted updates>
"""

import argparse
import re
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import catalib  # noqa: E402
from catalib import Elf, Refused  # noqa: E402

RECIPE = {"name": "platform", "version": 1, "build": "327e6437c871d13060424215e180e58c"}
FILES = ["appFw.so", "im.elf", "libMWF.so", "libsencore.so"]
NAME = "platform.json"

FP_SYMBOL, ARG_SYMBOL = "_ZN6MonLib10fpUserFuncE", "_ZN6MonLib11argUserFuncE"
SEN_SYMBOLS = {"dmm_alloc": "_Z9dmm_allocjPj", "dmm_free": "_Z8dmm_freej", "sen_dma_transfer": "sen_dma_transfer"}
CALLER_BYTES = 64                 # of the camera's own routine, compared on the camera
HEAD_BYTES = 32                   # of each libsencore.so function
STUB_ROOM = 256                   # the least room the stub's place must have
STATUS_BYTES = 32
PAGE = 0x1000
HEX = re.compile(r"^0x[0-9a-f]+$")


def x(v):
    return "0x%x" % v


def num(v, what):
    if not isinstance(v, str) or not HEX.match(v):
        raise Refused("%s must be a hexadecimal number written like 0x1a2b (got %r)" % (what, v))
    return int(v, 16)


# ---------------------------------------------------------------- reading the camera's files

def sections(d):
    shoff, = struct.unpack_from("<Q", d, 0x28)
    shentsize, shnum = struct.unpack_from("<HH", d, 0x3A)
    if not shoff or not shnum:
        raise Refused("the file has no section table")
    keys = ("name", "type", "flags", "addr", "off", "size", "link", "info", "align", "entsize")
    return [dict(zip(keys, struct.unpack_from("<IIQQQQIIQQ", d, shoff + k * shentsize))) for k in range(shnum)]


def dynamic_symbols(d, secs):
    """[(name, value, section index)] of the dynamic symbol table."""
    tabs = [s for s in secs if s["type"] == 11]
    if len(tabs) != 1 or tabs[0]["entsize"] != 24:
        raise Refused("the file has not exactly one dynamic symbol table")
    t, strtab = tabs[0], secs[tabs[0]["link"]]["off"]
    out = []
    for o in range(t["off"], t["off"] + t["size"], 24):
        st_name, _, _, st_shndx, st_value, _ = struct.unpack_from("<IBBHQQ", d, o)
        out.append((d[strtab + st_name:d.index(b"\0", strtab + st_name)].decode("ascii", "replace"), st_value, st_shndx))
    return out


def symbol(syms, name, what):
    hits = [s for s in syms if s[0] == name and s[2] != 0]
    if len(hits) != 1:
        raise Refused("%s: the symbol %s is defined %d times, not once" % (what, name, len(hits)))
    return hits[0][1]


def address_word(d, secs, syms, name, what):
    """The word the dynamic loader fills with the address of `name` (R_AARCH64_GLOB_DAT): where code loads that address from."""
    index = [i for i, s in enumerate(syms) if s[0] == name]
    words = []
    for s in secs:
        if s["type"] != 4:
            continue
        for o in range(s["off"], s["off"] + s["size"], 24):
            r_off, r_info, r_add = struct.unpack_from("<QQq", d, o)
            if r_info & 0xFFFFFFFF == 0x401 and (r_info >> 32) in index and r_add == 0:
                words.append(r_off)
    if len(words) != 1:
        raise Refused("%s: %d address words for %s, not one" % (what, len(words), name))
    return words[0]


def caller(elf, got_fp, got_arg):
    """The routine that calls through the function pointer: it starts by loading the pointer's address word (ADRP x0 / LDR x0), reads
    the pointer (LDR x1, [x0]) and leaves if it is 0 (CBZ x1); further on it loads the argument's address word and calls (BLR x1)."""
    hits = []
    for p in elf.loads:
        if not p[1] & 1:
            continue
        code = elf.d[p[2]:p[2] + p[5]]
        for o in range(0, len(code) - CALLER_BYTES, 4):
            w0, w1, w2, w3 = struct.unpack_from("<4I", code, o)
            if w2 != 0xF9400001 or w3 & 0xFF00001F != 0xB4000001 or w1 & 0xFFC003FF != 0xF9400000:
                continue                                                    # LDR x1,[x0] ; CBZ x1 ; LDR x0,[x0,#imm]
            a = catalib.a64_adrp(w0, p[3] + o)
            if not a or a[0] != 0 or a[1] + ((w1 >> 10) & 0xFFF) * 8 != got_fp:
                continue
            rest = struct.unpack_from("<%dI" % (CALLER_BYTES // 4 - 4), code, o + 16)
            arg_loaded = False
            for k in range(len(rest) - 1):
                b = catalib.a64_adrp(rest[k], p[3] + o + 16 + 4 * k)
                if b and rest[k + 1] & 0xFFC00000 == 0xF9400000 and (rest[k + 1] >> 5) & 0x1F == b[0] \
                        and b[1] + ((rest[k + 1] >> 10) & 0xFFF) * 8 == got_arg:
                    arg_loaded = True
            if arg_loaded and 0xD63F0020 in rest:                          # BLR x1
                hits.append(p[3] + o)
    if len(hits) != 1:
        raise Refused("libMWF.so: %d routines call through the function pointer the way the loader expects, not one" % len(hits))
    return hits[0]


def read_facts(data):
    """Everything the loader needs that the camera's files hold. Raises Refused when a file is not as the loader needs it."""
    # im.elf
    im = Elf(data["im.elf"])
    if struct.unpack_from("<H", im.d, 16)[0] != 2:
        raise Refused("im.elf is not a fixed-address program")
    code = [p for p in im.loads if p[1] & 1]
    rw = [p for p in im.loads if p[1] & 2]
    if len(code) != 1 or len(rw) != 1 or code[0][5] != code[0][6]:
        raise Refused("im.elf: not one code part (as long in memory as in the file) and one data part")
    c, d = code[0], rw[0]
    exec_tail_from = c[3] + c[5]
    stub_at = (exec_tail_from + 7) & ~7
    stub_tail_to = c[3] + (d[2] - c[2])                                     # the address at which the data part's file bytes begin
    if not (stub_at + STUB_ROOM <= stub_tail_to <= (exec_tail_from + PAGE - 1) // PAGE * PAGE):
        raise Refused("im.elf: fewer than %d zero bytes after its code within its last page" % STUB_ROOM)
    if any(im.d[c[2] + (exec_tail_from - c[3]):d[2]]):
        raise Refused("im.elf: the bytes between its code and its data are not all zero")
    rw_tail_from = d[3] + d[6]
    status_at = ((rw_tail_from + 15) & ~15) + 16
    status_tail_to = (rw_tail_from + PAGE - 1) // PAGE * PAGE
    if status_at + STATUS_BYTES > status_tail_to:
        raise Refused("im.elf: no room for the status block after its data")
    # libMWF.so
    mwf = Elf(data["libMWF.so"])
    if not mwf.first_is_flat:
        raise Refused("libMWF.so: its first part is not at address 0")
    secs = sections(mwf.d)
    syms = dynamic_symbols(mwf.d, secs)
    fp, arg = symbol(syms, FP_SYMBOL, "libMWF.so"), symbol(syms, ARG_SYMBOL, "libMWF.so")
    zero = [p for p in mwf.loads if p[1] & 2 and p[3] + p[5] <= fp and arg + 4 <= p[3] + p[6]]
    if not zero:
        raise Refused("libMWF.so: the function pointer and its argument are not in its zero-filled data")
    got_fp, got_arg = address_word(mwf.d, secs, syms, FP_SYMBOL, "libMWF.so"), address_word(mwf.d, secs, syms, ARG_SYMBOL, "libMWF.so")
    at = caller(mwf, got_fp, got_arg)
    # libsencore.so
    sen = Elf(data["libsencore.so"])
    if not sen.first_is_flat:
        raise Refused("libsencore.so: its first part is not at address 0")
    ssyms = dynamic_symbols(sen.d, sections(sen.d))
    functions = {}
    for key, name in SEN_SYMBOLS.items():
        off = symbol(ssyms, name, "libsencore.so")
        functions[key] = {"symbol": name, "offset": x(off), "first32": sen.at(off, HEAD_BYTES).hex()}
    # appFw.so
    app = Elf(data["appFw.so"])
    lo, hi = None, 0
    for s in sections(app.d):
        if s["flags"] & 4 and s["size"]:
            lo, hi = s["addr"] if lo is None else min(lo, s["addr"]), max(hi, s["addr"] + s["size"])
    acode = [p for p in app.loads if p[1] & 1]
    if lo is None or len(acode) != 1 or acode[0][5] != acode[0][6]:
        raise Refused("appFw.so: not one code part, as long in memory as in the file")
    t0 = acode[0][3] + acode[0][5]
    o0 = acode[0][2] + acode[0][5]
    later = [p[2] for p in app.loads if p[2] >= o0]
    # the tail: from the end of the code to the end of that page, or to where the file's next part begins if that comes first (the
    # page is mapped from the file, so what follows the code in the file is what the camera has there)
    t1 = min((t0 + PAGE - 1) // PAGE * PAGE, t0 + (min(later) - o0) if later else t0 + PAGE)
    if hi > t0 or any(app.d[o0:o0 + (t1 - t0)]):
        raise Refused("appFw.so: the bytes after its code, up to the file's next part, are not zero in the file")
    return {
        "inject": {
            "im_elf_type": 2,
            "exec_tail_from": x(exec_tail_from), "stub_at": x(stub_at), "stub_tail_to": x(stub_tail_to),
            "rw_tail_from": x(rw_tail_from), "status_at": x(status_at), "status_tail_to": x(status_tail_to),
            "monexec_at": x(at), "monexec_bytes": mwf.at(at, CALLER_BYTES).hex(),
            "got_fp": {"symbol": FP_SYMBOL, "word": x(got_fp), "value": x(fp)},
            "got_arg": {"symbol": ARG_SYMBOL, "word": x(got_arg), "value": x(arg)},
        },
        "coprocessor": {"functions": functions},
        "appfw": {"code": [x(lo), x(hi)],
                  "exec_tail": {"from": x(t0), "to": x(t1), "memsz_equals_filesz": True, "file_bytes_after": t1 - t0, "all_zero": True}},
    }


# ---------------------------------------------------------------- the inputs

def check_inputs(inputs):
    if not isinstance(inputs, dict) or sorted(inputs) != ["app", "card_driver_markers", "coprocessor"]:
        raise Refused("inputs must hold exactly: app, card_driver_markers, coprocessor")
    app, mk, cp = inputs["app"], inputs["card_driver_markers"], inputs["coprocessor"]
    for what, part in (("app", app), ("card_driver_markers", mk), ("coprocessor", cp)):
        if what == "coprocessor" and part is None:
            continue                                   # not read yet: the writer reads and writes nothing (see the top)
        if not isinstance(part, dict) or not isinstance(part.get("seen"), str) or len(part["seen"]) < 10:
            raise Refused("inputs.%s must say where it was seen (seen: a run on a camera, or the file it was read in)" % what)
    if sorted(app) != ["pid", "seen"] or (app["pid"] is not None and (not isinstance(app["pid"], int) or isinstance(app["pid"], bool) or not 1 < app["pid"] < 32768)):
        raise Refused("inputs.app.pid must be the camera application's process id, or null while it is not read on a camera")
    if sorted(mk) != ["paths", "seen"] or not isinstance(mk["paths"], list) or not all(isinstance(m, str) and re.fullmatch(r"/dev/[a-z0-9-]{1,24}", m) for m in mk["paths"]):
        raise Refused("inputs.card_driver_markers.paths must be device nodes under /dev (an empty list while they are not read on a camera)")
    if cp is None:
        return
    if sorted(cp) != ["avcam", "dmm_object", "pool", "read", "saved_areas", "seen", "windows"]:
        raise Refused("inputs.coprocessor must hold exactly: read, pool, avcam, windows, saved_areas, dmm_object, seen")
    rd = [num(v, "inputs.coprocessor.read") for v in cp["read"]]
    pool = [num(v, "inputs.coprocessor.pool") for v in cp["pool"]]
    av = [num(cp["avcam"]["phys"], "inputs.coprocessor.avcam.phys")] + [num(v, "inputs.coprocessor.avcam.read") for v in cp["avcam"]["read"]]
    if len(rd) != 2 or len(pool) != 2 or len(av) != 3 or not (rd[0] < rd[1] and pool[0] < pool[1] and av[1] < av[2]) or any(v % 64 for v in rd):
        raise Refused("inputs.coprocessor: read, pool and avcam.read are [from, to) with from below to")
    if av[1] % PAGE or av[2] % PAGE or pool[0] % PAGE or pool[1] % PAGE:
        raise Refused("inputs.coprocessor: the pool and the av-cam pages are whole pages")
    saved = []
    for row in cp["saved_areas"]:
        if not isinstance(row, list) or len(row) != 3 or not isinstance(row[0], str) or not row[0]:
            raise Refused("inputs.coprocessor.saved_areas: each is [what, address, length]")
        saved.append((row[0], num(row[1], "a saved area's address"), num(row[2], "a saved area's length")))
    if not saved:
        raise Refused("inputs.coprocessor.saved_areas is empty: the areas the camera saves to its settings backup must be known before "
                      "any window is allowed")
    if not isinstance(cp["windows"], list) or len(cp["windows"]) > 16:
        raise Refused("inputs.coprocessor.windows: at most 16 windows")
    seen = []
    for w in cp["windows"]:
        if not isinstance(w, dict) or sorted(w) != ["for", "hi", "lo"] or not isinstance(w["for"], str) or len(w["for"]) < 4:
            raise Refused("inputs.coprocessor.windows: each is {lo, hi, for}, and `for` names the design it is for")
        lo, hi = num(w["lo"], "a window's lo"), num(w["hi"], "a window's hi")
        if lo % 64 or hi % 64 or not rd[0] <= lo < hi <= rd[1]:
            raise Refused("window %s-%s: not whole 64-byte lines inside the readable range" % (w["lo"], w["hi"]))
        if any(lo < b and a < hi for a, b in seen):
            raise Refused("window %s-%s overlaps another window" % (w["lo"], w["hi"]))
        seen.append((lo, hi))
        for what, at, n in saved:
            if lo < at + n and at < hi:
                raise Refused("window %s-%s meets an area the camera saves to its settings backup (%s): a write there would stay "
                              "after a cold boot" % (w["lo"], w["hi"], what))
    ob = cp["dmm_object"]
    if not isinstance(ob, dict) or sorted(ob) != ["flag", "key", "parent", "size"] or not all(num(ob[k], "dmm_object." + k) < 0x100 for k in ob):
        raise Refused("inputs.coprocessor.dmm_object must hold exactly: key, size, parent, flag (small offsets)")


def check_facts(facts):
    """The shape of recorded facts, for a check on a computer without the firmware (nothing is confirmed against the files)."""
    try:
        inj, cp, app = facts["inject"], facts["coprocessor"], facts["appfw"]
        ok = (inj["im_elf_type"] == 2 and len(bytes.fromhex(inj["monexec_bytes"])) == CALLER_BYTES
              and num(inj["exec_tail_from"], "") <= num(inj["stub_at"], "") < num(inj["stub_tail_to"], "")
              and num(inj["rw_tail_from"], "") <= num(inj["status_at"], "") < num(inj["status_tail_to"], "")
              and sorted(cp["functions"]) == sorted(SEN_SYMBOLS)
              and all(len(bytes.fromhex(f["first32"])) == HEAD_BYTES and num(f["offset"], "") for f in cp["functions"].values())
              and num(app["code"][0], "") < num(app["code"][1], "") <= num(app["exec_tail"]["from"], "") < num(app["exec_tail"]["to"], "")
              and all(num(inj[k][j], "") for k in ("got_fp", "got_arg") for j in ("word", "value")) and num(inj["monexec_at"], ""))
    except (KeyError, TypeError, ValueError, Refused):
        ok = False
    if not ok:
        raise Refused("the facts block is not one this recipe makes")


# ---------------------------------------------------------------- the file

def make_file(model, firmware, fw, inputs, data=None, recorded=None):
    """The whole platform.json. With `data` = {name: bytes} of the camera's files the facts are read from them; without, `recorded`
    (the facts already in the file) stand in, and only their shape is checked."""
    check_inputs(inputs)
    if data is not None:
        facts = read_facts(data)
    else:
        check_facts(recorded)
        facts = recorded
    return {
        "$comment": "Made by platform/recipe.py from `inputs` and the camera's own %s. Change only `inputs`, then run the recipe; "
                    "catalogue.py check refuses any other hand edit." % ", ".join(FILES),
        "format": catalib.FORMAT,
        "credit": catalib.CREDIT,
        "platform": "loader",
        "model": model,
        "firmware": firmware,
        "version_txt": fw["version_txt"],
        "recipe": {"file": "platform/recipe.py", "version": RECIPE["version"], "build": RECIPE["build"]},
        "inputs": inputs,
        "files": {name: fw["files"][name]["sha256"] for name in FILES},
        "facts": facts,
    }


def main(argv=None):
    ap = argparse.ArgumentParser(prog="recipe.py (platform)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build", help="read the facts out of the camera's own files, check the inputs, and write platform.json")
    b.add_argument("camera", nargs="?", help="MODEL/FIRMWARE, e.g. ILCE-7M4/6.02")
    b.add_argument("--all", action="store_true", help="every camera that already has a platform.json")
    b.add_argument("--firmware", help="the extracted firmware update of this camera")
    b.add_argument("--firmware-root", help="a folder holding extracted updates, each under its firmware.toml extracted_as name")
    b.add_argument("--inputs", help="a JSON file with the inputs (new camera, or changed inputs)")
    a = ap.parse_args(argv)
    if a.all == bool(a.camera) or (a.all and (a.inputs or a.firmware)):
        ap.error("name one camera, or --all with --firmware-root")
    targets = [catalib.version_dir(a.camera)] if a.camera else [d for d in catalib.version_dirs() if (d / NAME).is_file()]
    rc = 0
    for vd in targets:
        model, firmware = vd.parent.name, vd.name
        try:
            fw = catalib.load_toml(vd / "firmware.toml")
            catalib.require_header(fw, catalib.rel(vd / "firmware.toml"))
            out = vd / NAME
            if a.inputs:
                inputs = catalib.load_json(a.inputs)
            elif out.is_file():
                inputs = catalib.load_json(out)["inputs"]
            else:
                raise Refused("%s has no %s yet: give its inputs with --inputs FILE" % (catalib.rel(vd), NAME))
            data = catalib.read_files(fw, FILES, catalib.firmware_dir(fw, a.firmware, a.firmware_root))
            changed = catalib.write_text(out, catalib.dumps(make_file(model, firmware, fw, inputs, data)))
            print("%s: %s" % (catalib.rel(out), "written" if changed else "unchanged"))
        except Refused as e:
            print("%s/%s: REFUSED: %s" % (model, firmware, e), file=sys.stderr)
            rc = 1
    return rc


if __name__ == "__main__":
    sys.exit(main())
