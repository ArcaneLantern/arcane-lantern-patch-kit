# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

"""kits.py: the public kits' designs beside the catalogue, for `catalogue.py kits` (read only).

Each body's public kit (camera.toml `kit`) keeps its designs as JSON files in windows/tools/modding/designs/. The kits are kept
by hand beside the catalogue, so this says, body by body, what each design writes, whether a card of the start-up loader could
carry it on that body, and whether the catalogue has it, with the same bytes.

What a card can carry is the loader's own rule (loader/core/policy.h, docs/extensions/FORMAT.md): in the camera application only
appFw.so and the loader's two slots; in the coprocessor only writes inside the windows the body's platform.json names for that
design; in the av-cam image guards only. Every other library (libmpr.so, libObj.so, ...) is out of a card's reach, guards too.

A design file names its places in one of a few shapes (the kits grew over time):
  patches[]      {binary, file_off, va, old, new}: a place in a file (appFw.so, libmpr.so, av-cam.bin)
                 {addr, old, new, where: "file"}: a place in the coprocessor's program (cpapp-b.bin; the design's `artifact`
                 names it where it says)
  sites[]        {ram_address, old, new}: a word in the coprocessor's RAM
                 {va or address or off, stock or old, new}: a place in the design's `library` or `artifact`
  others         the av-cam image (avcam_phys), the coprocessor's program (cpapp_base, stored or picture records), or places
                 in the files its artifact_sha256 names
A place whose old and new bytes are the same is a guard, not a write. Nothing here is sent anywhere or written to the catalogue.
"""

import json
import re
from pathlib import Path

DESIGNS = Path("windows") / "tools" / "modding" / "designs"
APP_FILES = {"appFw.so"}                                   # the only file of the camera application a card may name
HEX = re.compile(r"^[0-9a-fA-F]+$")
# Where a place is: "app" (appFw.so), "cp" (a word in the coprocessor's RAM), "cpapp" (the coprocessor's program, by its offset in
# cpapp-b.bin), "avcam" (the av-cam image), "unknown", or the name of another library.
WHERE_NAME = {"app": "appFw.so", "cp": "coprocessor RAM", "cpapp": "coprocessor program", "avcam": "av-cam image"}
COPROCESSOR = ("cp", "cpapp")


def _hex(v):
    return isinstance(v, str) and len(v) % 2 == 0 and bool(HEX.match(v))


def _num(v):
    if isinstance(v, int):
        return v
    if isinstance(v, str):
        try:
            return int(v, 16)                              # the kits write every address in hexadecimal, with or without 0x
        except ValueError:
            return None
    return None


def _target_of_name(text):
    """Where a design's `artifact` or `library` text says its places are."""
    t = (text or "").lower()
    if "cpapp" in t:
        return "cpapp"
    if "dmmcfg" in t or "coprocessor" in t:
        return "cp"
    if "av-cam" in t or "avcam" in t:
        return "avcam"
    m = re.match(r"^\s*([A-Za-z0-9_.+-]+\.(?:so|bin))", text or "")
    if m:
        return "app" if m.group(1) in APP_FILES else m.group(1)
    return "unknown"


def places(design):
    """[(where, address or None, old hex or None, new hex or None)] of one design file (WHERE_NAME says what `where` is)."""
    out = []
    base = design.get("artifact") or design.get("library")
    if isinstance(design.get("patches"), list):
        for x in design["patches"]:
            if not isinstance(x, dict):
                continue
            if x.get("binary"):
                b = x["binary"]
                where = "app" if b in APP_FILES else "avcam" if b == "av-cam.bin" else b
            elif x.get("where") == "file":
                # the kits use `where: file` for the coprocessor's program only (its artifact says cpapp-b.bin where it is named)
                where = _target_of_name(base) if base else "cpapp"
            else:
                where = "unknown"
            out.append((where, _num(x.get("va", x.get("addr", x.get("file_off")))), x.get("old"), x.get("new")))
        return out
    if isinstance(design.get("sites"), list):
        for x in design["sites"]:
            if not isinstance(x, dict):
                continue
            if "ram_address" in x:
                out.append(("cp", _num(x["ram_address"]), x.get("old"), x.get("new")))
            else:
                lib = design.get("library") or base
                arts = design.get("artifact_sha256")
                if not lib and isinstance(arts, dict) and len(arts) == 1:   # the one file the design names by its SHA-256
                    lib = next(iter(arts))
                where = _target_of_name(lib)
                addr = _num(x.get("va", x.get("address", x.get("off", x.get("file_off")))))
                out.append((where, addr, x.get("old", x.get("stock")), x.get("new")))
        return out
    if "avcam_phys" in design:
        return [("avcam", None, None, None) for key in ("code_sites", "data_sites") for _ in design.get(key) or []] or [("avcam", None, None, None)]
    if "cpapp_base" in design or "picture_records" in design or "stored_record" in design:
        return [("cpapp", None, None, None)]
    files = sorted((design.get("artifact_sha256") or {}).keys()) if isinstance(design.get("artifact_sha256"), dict) else []
    others = [f for f in files if f not in APP_FILES]
    if others:                                             # places in more files than appFw.so: say which, count none
        return [(f, None, None, None) for f in others]
    where = _target_of_name(design.get("library") or design.get("artifact")) if (design.get("library") or design.get("artifact")) else "unknown"
    for key, v in design.items():
        if key.endswith("sites") and isinstance(v, list):
            out.extend((where, _num(x.get("va", x.get("file_off"))) if isinstance(x, dict) else None,
                        x.get("old") if isinstance(x, dict) else None, x.get("new") if isinstance(x, dict) else None) for x in v)
    return out or [(where, None, None, None)]


def writes(pl):
    """The places that change something (a place whose old and new bytes are the same is a guard)."""
    return [p for p in pl if not (_hex(p[2]) and _hex(p[3]) and p[2].lower() == p[3].lower())]


def byte_map(entries):
    """{address: byte} of (address, new hex) pairs; None when one of them can't be read as bytes."""
    out = {}
    for addr, new in entries:
        if addr is None or not _hex(new):
            return None
        for i, b in enumerate(bytes.fromhex(new)):
            out[addr + i] = b
    return out


def _windows_for(design_name, windows):
    """[(lo, hi)] of the body's coprocessor windows whose `for` names this design ("<design>: what it holds")."""
    out = []
    for w in windows or []:
        if str(w.get("for", "")).split(":", 1)[0].strip() == design_name:
            out.append((int(w["lo"], 16), int(w["hi"], 16)))
    return out


def card_answer(design_name, pl, windows):
    """(True or False, why): could a card of the loader carry this design on this body? `windows` are the body's coprocessor
    windows from platform.json (each {lo, hi, for}), or [] when they are not read."""
    kinds = sorted({p[0] for p in pl})
    libs = [k for k in kinds if k not in ("app", "cp", "cpapp", "avcam", "unknown")]
    w = writes(pl)
    wkinds = sorted({p[0] for p in w})
    if "unknown" in kinds:
        return False, "the design's places could not be read"
    if libs:
        return False, "%s %s (a card names appFw.so only)" % ("writes" if any(p[0] in libs for p in w) else "guards", ", ".join(libs))
    if "avcam" in wkinds:
        return False, "writes the av-cam image (a card only guards it)"
    if "cpapp" in wkinds:
        return False, "writes the coprocessor's program by its place in the file (a card writes RAM words in windows)"
    if "cp" in wkinds:
        mine = _windows_for(design_name, windows)
        if not mine:
            return False, "writes the coprocessor: no window of this body's loader is for it (read on a camera first)"
        for where, addr, old, new in w:
            if where == "cp" and (addr is None or not _hex(new) or
                                  not any(lo <= addr and addr + len(new) // 2 <= hi for lo, hi in mine)):
                return False, "writes the coprocessor outside this body's windows for it"
        return True, "appFw.so and its coprocessor windows" if "app" in wkinds else "its coprocessor windows"
    if not wkinds:
        return True, "guards only"
    return True, "appFw.so only"


def describe(pl):
    """'appFw.so 3, coprocessor RAM 4' (places written) for the report."""
    count = {}
    for where, addr, old, new in writes(pl):
        count[where] = count.get(where, 0) + 1
    if not count:
        return "guards only"
    return ", ".join("%s %d" % (WHERE_NAME.get(k, k), n) for k, n in sorted(count.items(), key=lambda kv: (kv[0] != "app", kv[0])))


def for_firmware(design, fw):
    """True, False, or None (the design names no firmware): is the design made for this firmware.toml?"""
    sha = design.get("artifact_sha256")
    if isinstance(sha, dict) and "appFw.so" in sha and "appFw.so" in fw.get("files", {}):
        return sha["appFw.so"] == fw["files"]["appFw.so"]["sha256"]
    build = design.get("build")
    if isinstance(build, str) and build:
        return build == fw.get("extracted_as")
    return None


def load_designs(kit_dir):
    """{design name: (file name, the design's dict or None when it does not read)} of one kit, or None without a designs folder."""
    d = Path(kit_dir) / DESIGNS
    if not d.is_dir():
        return None
    out = {}
    for p in sorted(d.glob("*.json")):
        try:
            obj = json.loads(p.read_text(encoding="utf-8"))
        except (ValueError, UnicodeDecodeError):
            out[p.stem] = (p.name, None)
            continue
        name = obj.get("design") if isinstance(obj, dict) and isinstance(obj.get("design"), str) else p.stem
        out[name] = (p.name, obj if isinstance(obj, dict) else None)
    return out


def catalogue_modules(docs):
    """{module name: (feature, {"app": {address: byte}, "cp": {address: byte}})}: the bytes each catalogue module writes in
    appFw.so and in the coprocessor's RAM, for one camera firmware's feature files."""
    out = {}
    for feature, doc in sorted(docs.items()):
        for m in (doc.get("target") or {}).get("modules") or []:
            ops = [o for o in m.get("ops") or [] if o.get("op") == "write"]
            app = [(int(o["addr"], 16), o["new"]) for o in ops if o.get("space") == "app" and o.get("file") == "appFw.so"]
            cp = [(int(o["addr"], 16), o["new"]) for o in ops if o.get("space") == "cp"]
            out[m["name"].replace("-", "_")] = (feature, {"app": byte_map(app) or {}, "cp": byte_map(cp) or {}})
    return out


def _diff(kit, mine, what):
    if kit == mine:
        return None
    only_kit = sum(1 for a in kit if a not in mine)
    only_cat = sum(1 for a in mine if a not in kit)
    other = sum(1 for a in kit if a in mine and kit[a] != mine[a])
    parts = (["%d byte(s) differ" % other] if other else []) + (["%d only in the kit" % only_kit] if only_kit else []) + \
            (["%d only in the catalogue" % only_cat] if only_cat else [])
    return "%s: %s" % (what, ", ".join(parts))


def compare(design, mine):
    """'same (...)', or what differs, between a design's writes and the catalogue module's: appFw.so bytes and coprocessor words."""
    w = writes(places(design))
    kit = {}
    for space in ("app", "cp"):
        kit[space] = byte_map([(a, n) for where, a, o, n in w if where == space])
        if kit[space] is None:
            return "not compared (the kit's %s places are not all bytes)" % WHERE_NAME[space]
    diffs = [d for d in (_diff(kit["app"], mine["app"], "appFw.so"), _diff(kit["cp"], mine["cp"], "coprocessor RAM")) if d]
    if diffs:
        return "DIFFERS: " + "; ".join(diffs)
    sizes = ["%s %d B" % (WHERE_NAME[s], len(kit[s])) for s in ("app", "cp") if kit[s]]
    return "same (%s)" % (", ".join(sizes) or "no bytes written")
