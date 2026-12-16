# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

"""What the loader's tests share: the compiler, the body's facts, the camera's own files, and the files loader/build.py made.

Environment:
  AL_ZIG_PYTHON  a Python that has the ziglang package, when this one does not
  AL_FIRMWARE    the extracted update of the body under test (the folder that holds 0700_part_image); needed by the tests that
                 run the camera's own code
  AL_MAP         the firmware-map working tree: the kit's helper and the designs test_interp*.py compare the interpreter with.
                 Until those designs are catalogue data, only the maintainers can run these two.
"""
import hashlib
import os
import sys
from pathlib import Path

LOADER = Path(__file__).resolve().parent.parent
MODEL, FW = "ILCE-7M4", "6.02"
_body = None


def body():
    """The body's facts, as loader/build.py reads them from the catalogue."""
    global _body
    if _body is None:
        sys.path.insert(0, str(LOADER))
        import build
        _body = build.load_body(MODEL, FW)
    return _body

ZIG = [os.environ.get("AL_ZIG_PYTHON", sys.executable), "-m", "ziglang", "cc"]


def firmware_file(name):
    """One of the camera's own files, checked against the catalogue's record of it."""
    root = os.environ.get("AL_FIRMWARE")
    if not root:
        raise SystemExit("set AL_FIRMWARE to the extracted update (the folder that holds 0700_part_image): this test runs the camera's own code")
    p = Path(root) / body()["files"][name]["update_path"]
    data = p.read_bytes()
    if hashlib.sha256(data).hexdigest() != body()["files"][name]["sha256"]:
        raise SystemExit("%s at %s is not the file the catalogue names" % (name, p))
    return data


def built(name):
    """A file loader/build.py made for this body."""
    p = LOADER / "out" / MODEL / FW / name
    if not p.is_file():
        raise SystemExit("%s is not built: run loader/build.py %s/%s first" % (name, MODEL, FW))
    return p.read_bytes()


def map_root():
    root = os.environ.get("AL_MAP")
    if not root or not (Path(root) / "camera_tests").is_dir():
        raise SystemExit("set AL_MAP to the firmware-map working tree: this test compares the interpreter with the kit's own emulation there")
    return Path(root)


def body_header():
    """The folder that holds body.h for the body under test, written now from its facts (as loader/build.py writes it)."""
    sys.path.insert(0, str(LOADER))
    import build
    gen = LOADER / "out" / "tests" / "gen"
    gen.mkdir(parents=True, exist_ok=True)
    build.write(gen / "body.h", build.body_header(body()))
    return gen
