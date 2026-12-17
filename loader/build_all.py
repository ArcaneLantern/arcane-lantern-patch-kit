# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

"""build_all.py: build the start-up loader for every body that may have it, and check each build against its expected list.

    python -B loader/build_all.py --out DIR

A body may have this version of the loader only when `bodies/<MODEL>/<FW>/expected_<version>_<first 8 of the build id>.json`
is in the repository. That list is added when the body's build has passed the whole emulation on its exact files
(RULES.md section 5, items 1 to 5): no list, no loader for that body, whatever else is there.

For each such body this runs `build.py MODEL/FW --out DIR/MODEL/FW --expect`; any build that does not give its list's bytes
stops everything. The files built for the emulation's tests only (TEST_ONLY: the hook with Rule D broken on purpose) are then
taken out, so they can never be shipped. Then it writes DIR/loaders.json: for each body, the version, the build id, whether the build
has the installed route (from 1.9 every body's has: the install writes the camera's facts) or the RAM-only try only, and each file's
size and SHA-256 (from the build's own pins.json). The app ships DIR
as it is and checks every file against loaders.json before it sends one to a camera.

The repository holds no built file: CI makes them (`.github/workflows/check.yml` checks, `desktop-build.yml` packs them).
Needs what build.py needs (requirements-build.txt). Nothing is sent anywhere.
"""

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
FORMAT = "alloaders/1"
# Built for the emulation's tests only, never shipped: the hook with Rule D broken on purpose (every program wins the claim), whose
# test must end in removal (RULES.md section 5, item 3). It is built and compared like every other file, then taken out.
TEST_ONLY = {"alhook_broken.so"}


def bodies(version, build_id):
    """(model, firmware) of every body with an expected list for this build, in order."""
    name = "expected_%s_%s.json" % (version, build_id[:8])
    return sorted((p.parent.parent.name, p.parent.name) for p in (HERE / "bodies").glob("*/*/" + name))


def main(argv):
    if "--out" not in argv:
        print(__doc__)
        return 2
    out = Path(argv[argv.index("--out") + 1]).resolve()
    core = json.loads((HERE / "core_build.json").read_text(encoding="utf8"))
    version, build_id = core["version"], core["build_id"]
    found = bodies(version, build_id)
    if not found:
        print("no body has an expected list for %s %s: nothing to build" % (version, build_id), file=sys.stderr)
        return 1
    index = {"format": FORMAT, "made_by": "loader/build_all.py", "loader": core["build"], "version": version, "build_id": build_id,
             "core_api": core["core_api"], "bodies": []}
    for model, firmware in found:
        print("== %s %s" % (model, firmware), flush=True)
        with tempfile.TemporaryDirectory() as work:
            r = subprocess.run([sys.executable, "-B", str(HERE / "build.py"), "%s/%s" % (model, firmware), "--out", work, "--expect"])
            if r.returncode != 0:
                print("STOP: the build for %s %s does not give its expected bytes" % (model, firmware), file=sys.stderr)
                return 1
            pins = json.loads((Path(work) / "pins.json").read_text(encoding="utf8"))
            files = {name: {"size": f["size"], "sha256": f["sha256"]} for name, f in sorted(pins["files"].items()) if name not in TEST_ONLY}
            # Only the built files the list names go out (no objects or generated headers), and the build's pins with them.
            dest = out / model / firmware
            if dest.exists():
                shutil.rmtree(dest)
            dest.mkdir(parents=True)
            for name in list(files) + ["pins.json"]:
                shutil.copyfile(Path(work) / name, dest / name)
        index["bodies"].append({"model": model, "firmware": firmware, "installable": bool(pins.get("installable")), "files": files})
    out.mkdir(parents=True, exist_ok=True)
    (out / "loaders.json").write_text(json.dumps(index, indent=1) + "\n", encoding="utf8", newline="\n")
    print("%d bod%s built and checked; index in %s" % (len(found), "y" if len(found) == 1 else "ies", out / "loaders.json"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
