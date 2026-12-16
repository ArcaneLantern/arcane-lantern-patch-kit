# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

"""Code shared by catalogue.py and every feature's recipe.py: where things are, the catalogue file format and credit, reading
TOML, writing JSON and TOML the same way every time, finding a camera's firmware files on this computer, a small reader for the
camera's 64-bit ELF files, and the command line every recipe has (build). Python 3.11 or newer, standard library only."""

import argparse
import hashlib
import importlib.util
import json
import re
import struct
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent              # catalogue/
REPO = ROOT.parent
FORMAT = {"name": "alcat/1", "build": "376f944dc9aa76e2fe57eb9ad677fbb3"}
CREDIT = {"by": "Arcane Lantern", "url": "https://github.com/ArcaneLantern", "licence": "GPL-3.0-only",
          "terms": "NOTICE, section 7: keep this credit and link, mark your changes, never present this work as your own, "
                   "never use our names to promote a derivative"}
MODEL_RE = re.compile(r"^(?!\.+$)[A-Za-z0-9._-]{1,15}$")     # never only dots: "." and ".." are folders, not cameras
FIRMWARE_RE = re.compile(r"^[0-9]+\.[0-9]{2}$")
FEATURE_RE = re.compile(r"^[a-z][a-z0-9-]{0,31}$")


class Refused(Exception):
    """A check that did not hold. The message says what to do."""


# ---------------------------------------------------------------- reading and writing

def load_toml(path):
    with open(path, "rb") as f:
        return tomllib.load(f)


def load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def dumps(obj):
    """JSON as every catalogue file is written: one-space indent, keys in the order the code gives, UTF-8, LF, final newline."""
    return json.dumps(obj, indent=1, ensure_ascii=False) + "\n"


def _toml_value(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, str):
        return json.dumps(v, ensure_ascii=False)
    if isinstance(v, list):
        return "[" + ", ".join(_toml_value(x) for x in v) + "]"
    raise TypeError(type(v))


def _toml_key(k):
    return k if re.fullmatch(r"[A-Za-z0-9_-]+", k) else json.dumps(k)


def dump_toml(top, tables, comment=None):
    """top: {key: value}; tables: [(table name parts, {key: value})]. Values: str, int, bool, list of those."""
    out = ["# " + line for line in (comment or "").splitlines()]
    out += ["%s = %s" % (_toml_key(k), _toml_value(v)) for k, v in top.items()]
    for parts, body in tables:
        out += ["", "[%s]" % ".".join(_toml_key(p) for p in parts)]
        out += ["%s = %s" % (_toml_key(k), _toml_value(v)) for k, v in body.items()]
    return "\n".join(out) + "\n"


def write_text(path, text):
    """Write only if the text differs (LF line endings). True if the file changed."""
    path = Path(path)
    if path.is_file() and path.read_bytes() == text.encode("utf-8"):
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))
    return True


def require_header(obj, where):
    """Every catalogue file carries the format and the credit, exactly."""
    if obj.get("format") != FORMAT:
        raise Refused("%s: not a catalogue file of format %s (its format block is missing or different)" % (where, FORMAT["name"]))
    if obj.get("credit") != CREDIT:
        raise Refused("%s: the credit block is missing or changed; it must be exactly the one in catalogue/tools/catalib.py" % where)


def header_tables():
    return [(["format"], dict(FORMAT)), (["credit"], dict(CREDIT))]


# ---------------------------------------------------------------- the tree

def rel(path):
    return Path(path).resolve().relative_to(ROOT).as_posix()


def version_dir(spec):
    """'ILCE-7M4/6.02' -> catalogue/cameras/ILCE-7M4/6.02"""
    parts = spec.strip("/").split("/")
    if len(parts) != 2 or not MODEL_RE.match(parts[0]) or not FIRMWARE_RE.match(parts[1]):
        raise Refused("name a camera and firmware as MODEL/FIRMWARE, e.g. ILCE-7M4/6.02 (got %r)" % spec)
    return ROOT / "cameras" / parts[0] / parts[1]


def version_dirs():
    return sorted(p.parent for p in (ROOT / "cameras").glob("*/*/firmware.toml"))


def features():
    return sorted(p.parent.name for p in (ROOT / "features").glob("*/feature.toml"))


def load_recipe(feature):
    path = ROOT / "features" / feature / "recipe.py"
    if not path.is_file():
        raise Refused("feature %s has no recipe.py" % feature)
    spec = importlib.util.spec_from_file_location("recipe_" + feature.replace("-", "_"), path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    r = getattr(mod, "RECIPE", None)
    if not r or r.get("feature") != feature:
        raise Refused("%s: RECIPE is missing or names another feature" % rel(path))
    return mod


PLATFORM = "platform.json"                                  # one body's facts for the start-up loader (platform/recipe.py writes it)


CORE_SLOTS = "core_api.json"                                # what a loader of each core interface lends (platform/core_api.json)


def load_core_slots():
    """platform/core_api.json: the slots a loader of each core interface lends, [{core_api, code, data}] in bytes, oldest first."""
    path = ROOT / "platform" / CORE_SLOTS
    if not path.is_file():
        raise Refused("%s is missing: it says what each loader core interface lends" % rel(path))
    doc = load_json(path)
    require_header(doc, rel(path))
    rows = doc.get("slots")
    ok = (isinstance(rows, list) and rows and all(isinstance(r, dict) and set(r) == {"core_api", "code", "data"}
                                                    and all(type(v) is int and v > 0 for v in r.values()) for r in rows))
    if not ok or rows[0]["core_api"] != 1 or any(a["core_api"] >= b["core_api"] for a, b in zip(rows, rows[1:])):
        raise Refused("%s: slots is a list of { core_api, code, data }, whole numbers above 0, from core_api 1 upwards" % rel(path))
    return rows


def load_platform_recipe():
    path = ROOT / "platform" / "recipe.py"
    if not path.is_file():
        raise Refused("platform/recipe.py is missing")
    spec = importlib.util.spec_from_file_location("recipe_platform", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    if getattr(mod, "RECIPE", {}).get("name") != "platform" or getattr(mod, "NAME", None) != PLATFORM:
        raise Refused("%s: RECIPE is missing or names something else" % rel(path))
    return mod


# ---------------------------------------------------------------- firmware files on this computer

def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def firmware_dir(fw, firmware=None, firmware_root=None):
    if firmware:
        return Path(firmware)
    if firmware_root:
        return Path(firmware_root) / fw["extracted_as"]
    raise Refused("say where this firmware is on the computer: --firmware DIR or --firmware-root DIR")


def read_files(fw, names, where):
    """{name: bytes} of the camera's own files, each checked against firmware.toml (size and SHA-256)."""
    out = {}
    for name in names:
        entry = fw.get("files", {}).get(name)
        if not entry:
            raise Refused("firmware.toml has no entry for %s: run catalogue.py firmware for this camera with --file %s" % (name, name))
        path = Path(where) / entry["update_path"]
        if not path.is_file():
            raise Refused("%s not found at %s" % (name, path))
        data = path.read_bytes()
        if len(data) != entry["size"] or hashlib.sha256(data).hexdigest() != entry["sha256"]:
            raise Refused("%s at %s is not the file firmware.toml names (size or SHA-256 differs)" % (name, path))
        out[name] = data
    return out


# ---------------------------------------------------------------- the camera's ELF files (AArch64, little-endian)

class Elf:
    def __init__(self, data):
        if data[:5] != b"\x7fELF\x02" or data[5] != 1:
            raise Refused("not a 64-bit little-endian ELF file")
        self.d = data
        phoff, = struct.unpack_from("<Q", data, 0x20)
        phentsize, phnum = struct.unpack_from("<HH", data, 0x36)
        self.ph = [struct.unpack_from("<IIQQQQQQ", data, phoff + k * phentsize) for k in range(phnum)]
        self.loads = [p for p in self.ph if p[0] == 1]
        self.first_is_flat = self.loads[0][2] == 0 and self.loads[0][3] == 0     # first PT_LOAD: file offset 0 at address 0
        self.seg0_end = self.loads[0][5]

    def off(self, va):
        for p in self.loads:
            if p[3] <= va < p[3] + p[5]:
                return va - p[3] + p[2]
        raise Refused("address %#x is in no loaded segment" % va)

    def at(self, va, n):
        o = self.off(va)
        return self.d[o:o + n]

    def u16(self, va):
        return struct.unpack_from("<H", self.d, self.off(va))[0]

    def u32(self, va):
        return struct.unpack_from("<I", self.d, self.off(va))[0]

    def relative(self, slot):
        """The addend of the R_AARCH64_RELATIVE relocation at `slot` (handler tables hold their functions this way), or None."""
        dyn = next(p for p in self.ph if p[0] == 2)
        dt = {}
        for k in range(dyn[5] // 16):
            tag, val = struct.unpack_from("<qQ", self.d, dyn[2] + 16 * k)
            if tag == 0:
                break
            dt.setdefault(tag, val)
        base = self.off(dt[7])
        for k in range(dt[8] // 24):
            r_off, r_info, r_add = struct.unpack_from("<QQq", self.d, base + 24 * k)
            if r_off == slot and r_info == 0x403:
                return r_add
        return None


def _sext(v, bits):
    return v - (1 << bits) if v & (1 << (bits - 1)) else v


def a64_bl(word, pc):
    """BL target, or None."""
    return pc + (_sext(word & 0x3FFFFFF, 26) << 2) if word & 0xFC000000 == 0x94000000 else None


def a64_adrp(word, pc):
    """(register, page address) of an ADRP, or None."""
    if word & 0x9F000000 != 0x90000000:
        return None
    imm = (((word >> 5) & 0x7FFFF) << 2) | ((word >> 29) & 3)
    return word & 0x1F, (pc & ~0xFFF) + (_sext(imm, 21) << 12)


def a64_add_imm(word):
    """(destination, source, immediate) of a 64-bit ADD (immediate, no shift), or None."""
    return (word & 0x1F, (word >> 5) & 0x1F, (word >> 10) & 0xFFF) if word & 0xFFC00000 == 0x91000000 else None


# ---------------------------------------------------------------- a feature's file for one camera and firmware

def comment_for(feature, files):
    return ("Made by features/%s/recipe.py from `inputs` and the camera's own %s. Change only `inputs`, then run the recipe; "
            "catalogue.py check refuses any other hand edit." % (feature, " and ".join(files)))


def make_file(mod, model, firmware, fw, inputs, data=None, read=None):
    """The whole file for one feature on one camera and firmware.
    With `data` = {name: bytes} of the camera's files: the recipe checks every input against them first, then reads the stock
    bytes its records need from them. Without (catalogue.py check on a computer without the firmware): `read(name, va, n)` answers
    for the stock bytes instead, and nothing is checked against the camera's files."""
    R = mod.RECIPE
    if data is not None:
        mod.verify(inputs, data)
        if hasattr(mod, "reader"):                                          # a recipe that reads more than the files' own bytes
            read = mod.reader(data)
        else:
            elves = {name: Elf(blob) for name, blob in data.items()}
            read = lambda name, va, n: elves[name].at(va, n)               # noqa: E731
    return {
        "$comment": comment_for(R["feature"], mod.FILES),
        "format": FORMAT,
        "credit": CREDIT,
        "feature": R["feature"],
        "model": model,
        "firmware": firmware,
        "recipe": {"file": "features/%s/recipe.py" % R["feature"], "version": R["version"], "build": R["build"]},
        "inputs": inputs,
        "files": {name: fw["files"][name]["sha256"] for name in mod.FILES},
        "target": target_of(mod, model, firmware, fw, inputs, read),
    }


def target_of(mod, model, firmware, fw, inputs, read):
    """The alext/1 target of a feature file. A recipe that needs more of the target than its modules (the slot blocks its
    modules use, the loader's core interface they need) gives `target_extra(inputs)`: those keys go in front of the modules."""
    target = {"model": model, "firmware": firmware, "version_txt": fw["version_txt"]}
    extra = getattr(mod, "target_extra", None)
    if extra:
        target.update(extra(inputs))
    target["modules"] = mod.modules(inputs, read)
    return target


def recipe_main(mod, argv=None):
    """The command line of every recipe:
        recipe.py build MODEL/FIRMWARE (--firmware DIR | --firmware-root DIR) [--inputs FILE]
        recipe.py build --all --firmware-root DIR
    Writes catalogue/cameras/MODEL/FIRMWARE/<feature>.json. Without --inputs, the inputs already in that file are used."""
    feature = mod.RECIPE["feature"]
    ap = argparse.ArgumentParser(prog="recipe.py (%s)" % feature)
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build", help="check the inputs against the camera's own files and write the feature's file")
    b.add_argument("camera", nargs="?", help="MODEL/FIRMWARE, e.g. ILCE-7M4/6.02")
    b.add_argument("--all", action="store_true", help="every camera that already has this feature's file")
    b.add_argument("--firmware", help="the extracted firmware update of this camera")
    b.add_argument("--firmware-root", help="a folder holding extracted updates, each under its firmware.toml extracted_as name")
    b.add_argument("--inputs", help="a JSON file with the inputs (new camera, or changed inputs)")
    a = ap.parse_args(argv)
    if a.all == bool(a.camera) or (a.all and (a.inputs or a.firmware)):
        ap.error("name one camera, or --all with --firmware-root")
    targets = [version_dir(a.camera)] if a.camera else [d for d in version_dirs() if (d / (feature + ".json")).is_file()]
    rc = 0
    for vd in targets:
        model, firmware = vd.parent.name, vd.name
        try:
            fw = load_toml(vd / "firmware.toml")
            require_header(fw, rel(vd / "firmware.toml"))
            out = vd / (feature + ".json")
            if a.inputs:
                inputs = load_json(a.inputs)
            elif out.is_file():
                inputs = load_json(out)["inputs"]
            else:
                raise Refused("%s has no %s.json yet: give its inputs with --inputs FILE" % (rel(vd), feature))
            data = read_files(fw, mod.FILES, firmware_dir(fw, a.firmware, a.firmware_root))
            changed = write_text(out, dumps(make_file(mod, model, firmware, fw, inputs, data)))
            print("%s: %s" % (rel(out), "written" if changed else "unchanged"))
        except Refused as e:
            print("%s/%s: REFUSED: %s" % (model, firmware, e), file=sys.stderr)
            rc = 1
    return rc
