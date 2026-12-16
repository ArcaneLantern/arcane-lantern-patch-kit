# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

"""Log and gamut rows recipe: four new rows in Picture Profile: Log R and Log A4 (Gamma), Wide Gamut R and Wide Gamut A4 (Color Mode).

The card records come from src/pp.py, which builds the rows' block from src/menu.c with each body's own file in src/bodies/
and that body's own tables (`pp.py build`). They go through the shared records recipe (catalogue/tools/records.py): every
place in appFw.so is checked against the camera's own file, its stock bytes read back from it. The block's writes to the
coprocessor happen at run time, guarded; no card record touches the coprocessor.

    python catalogue/features/log-gamut-rows/src/pp.py build src/bodies/MODEL-FIRMWARE.toml --firmware DIR --out inputs.json
    python catalogue/features/log-gamut-rows/recipe.py build MODEL/FIRMWARE --firmware DIR --inputs inputs.json
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import catalib  # noqa: E402
from records import modules, reader, target_extra, verify  # noqa: E402,F401

RECIPE = {"feature": "log-gamut-rows", "version": 1, "build": "f7cc5c8dde7c3d61484d598a1065ff03"}
FILES = ["appFw.so"]

if __name__ == "__main__":
    sys.exit(catalib.recipe_main(sys.modules[__name__]))
