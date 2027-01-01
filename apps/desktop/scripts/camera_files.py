# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

"""The files the app sends to a camera: pack them for the installers, and check what the installers hold.

    python -B scripts/camera_files.py pack
        Puts 16 bytes in front of every built camera file in src-tauri/loader and src-tauri/camera and names it <name>.packed, so that
        no tool that makes an installer takes it for a program of the computer and changes it (the one behind Linux's AppImage did:
        src-tauri/src/packed.rs). Then the two folders must hold exactly the files that were built. `npm run loader` and
        `npm run camera` end with this.

    python -B scripts/camera_files.py check <folder with installers>
        Unpacks every installer in the folder and stops unless each holds all that src-tauri/loader, src-tauri/camera and
        src-tauri/third_party hold, byte for byte. Installs and starts nothing. desktop-build.yml runs this on each system before it
        makes the checksums. Needs 7-Zip for .exe, .msi, .deb and .rpm, Linux for an .AppImage and macOS for a .dmg.

Needs Python 3.11 or later and no packages. Nothing is sent to a camera.
"""

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

APP = Path(__file__).resolve().parent.parent
CORE = APP / "src-tauri"
LOADER, CAMERA = CORE / "loader", CORE / "camera"
SEVEN = shutil.which("7z") or shutil.which("7zz") or r"C:\Program Files\7-Zip\7z.exe"


def stop(text):
    raise SystemExit("camera_files: " + text)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def header():
    """The 16 bytes, from the one place that has them."""
    m = re.search(r"const HEADER: u128 = 0x([0-9a-f]{32});", (CORE / "src" / "packed.rs").read_text(encoding="utf-8"))
    return bytes.fromhex(m[1]) if m else stop("no HEADER in src-tauri/src/packed.rs")


def built():
    """{path of each built camera file: (size, SHA-256)}, from the lists the app holds them to."""
    pin = json.loads((APP / "camera" / "pin.json").read_text(encoding="utf-8"))["file"]
    out = {CAMERA / pin["name"]: (pin["size"], pin["sha256"])}
    index = LOADER / "loaders.json"
    if index.is_file():                                                     # `npm run camera` alone does not make the loader
        for b in json.loads(index.read_text(encoding="utf-8"))["bodies"]:
            for name, f in b["files"].items():
                out[LOADER / b["model"] / b["firmware"] / name] = (f["size"], f["sha256"])
    return out


def files(folder):
    return {p for p in folder.rglob("*") if p.is_file()}


def sound():
    """The two folders hold every built file, packed, and nothing that no list names."""
    head, want = header(), built()
    for path, (size, digest) in want.items():
        packed = path.with_name(path.name + ".packed")
        data = packed.read_bytes() if packed.is_file() else stop("%s is not there: run `npm run loader`" % packed.relative_to(CORE))
        if data[:16] != head or len(data) != 16 + size or sha(data[16:]) != digest:
            stop("%s is not the file that was built" % packed.relative_to(CORE))
    known = {p.with_name(p.name + ".packed") for p in want} | {p.with_name("pins.json") for p in want if p.parent != CAMERA}
    known |= {LOADER / "loaders.json", LOADER / "README.md", CAMERA / "README.md"}
    other = sorted(str(p.relative_to(CORE)) for p in (files(LOADER) | files(CAMERA)) - known)
    if other:
        stop("no list names these, so they may not be packed: " + ", ".join(other))
    return len(want)


def pack():
    head = header()
    for path in built():
        if path.is_file():
            path.with_name(path.name + ".packed").write_bytes(head + path.read_bytes())
            path.unlink()
    print("camera_files: %d camera files packed, each the one that was built" % sound())


# ---------------------------------------------------------------- what the installers hold

def run(*command, cwd=None, answer=""):
    r = subprocess.run([str(c) for c in command], cwd=cwd, input=answer, env=os.environ | {"PAGER": "cat"}, capture_output=True, text=True, errors="replace")
    if r.returncode:
        stop("%s ended with %d:\n%s" % (command[0], r.returncode, (r.stdout + r.stderr)[-2000:]))


def unpack(path, to):
    """The installer's files, somewhere under `to`."""
    name = path.name
    if name.endswith((".exe", ".msi", ".deb", ".rpm")):
        run(SEVEN, "x", "-y", "-o%s" % to, path)
        # A .deb holds data.tar.*, an .rpm a .cpio.*: archives in an archive, until none is left.
        while inner := [p for p in files(to) if re.search(r"(^data\.tar|\.cpio)(\.\w+)?$", p.name)]:
            for p in inner:
                with tempfile.TemporaryDirectory(dir=to.parent) as work:
                    there = Path(work) / p.name
                    p.replace(there)
                    run(SEVEN, "x", "-y", "-o%s" % to, there)
    elif name.endswith(".AppImage"):
        own = to / "its.AppImage"
        shutil.copyfile(path, own)
        own.chmod(0o755)
        run(own, "--appimage-extract", cwd=to)
        own.unlink()
    elif name.endswith(".dmg"):
        at = to / "volume"
        # The image shows our licence (tauri.conf.json, licenseFile) and asks for a yes before it opens.
        run("hdiutil", "attach", "-nobrowse", "-readonly", "-mountpoint", at, path, answer="y\n")
        try:
            for app in at.glob("*.app"):
                shutil.copytree(app, to / app.name, symlinks=True)
        finally:
            run("hdiutil", "detach", "-force", at)
    elif name.endswith(".app.tar.gz"):
        with tarfile.open(path) as t:
            t.extractall(to, filter="data")
    else:
        stop("%s: no way to look into this kind of installer" % name)


def look(path, want):
    """(the installer's name, the files it does not hold as they were built)."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as work:
        to = Path(work) / "files"
        to.mkdir()
        unpack(path, to)
        # By content: in an .msi the files lie under names of its own.
        have = {sha(p.read_bytes()) for p in files(to) if not p.is_symlink()}
    return path.name, [name for name, digest in want.items() if digest not in have]


def check(folder):
    count = sound()
    if count < 2:
        stop("the start-up loader was not built: run `npm run loader`")
    want = {str(p.relative_to(CORE)).replace(os.sep, "/"): sha(p.read_bytes()) for d in (LOADER, CAMERA, CORE / "third_party") for p in files(d)}
    installers = sorted(p for p in Path(folder).iterdir() if p.is_file() and not p.name.startswith("SHA256SUMS"))
    if not installers:
        stop("no installer in %s" % folder)
    bad = False
    with ThreadPoolExecutor(3) as pool:
        for name, lost in pool.map(lambda p: look(p, want), installers):
            print("%-60s %s" % (name, "holds all %d files as built" % len(want) if not lost else "%d of %d files changed or missing, such as %s" % (len(lost), len(want), ", ".join(lost[:3]))))
            bad |= bool(lost)
    if bad:
        stop("an installer does not hold the files that were built: the app in it would refuse them")


if __name__ == "__main__":
    if sys.argv[1:] == ["pack"]:
        pack()
    elif len(sys.argv) == 3 and sys.argv[1] == "check":
        check(sys.argv[2])
    else:
        print(__doc__)
        sys.exit(2)
