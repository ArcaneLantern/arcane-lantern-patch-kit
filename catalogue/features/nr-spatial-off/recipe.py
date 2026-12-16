# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

"""Spatial noise reduction off recipe: the spatial noise reduction word.

The design's card records, imported from the kit (catalogue/tools/import_design.py), through the shared records recipe
(catalogue/tools/records.py): every place in appFw.so is checked against the camera's own file, its stock bytes read back from
it; records in the coprocessor's RAM and the av-cam image keep the bytes the kit recorded.

    python catalogue/features/nr-spatial-off/recipe.py build MODEL/FIRMWARE --firmware DIR [--inputs inputs.json]
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import catalib  # noqa: E402
from records import modules, reader, target_extra, verify  # noqa: E402,F401

RECIPE = {"feature": "nr-spatial-off", "version": 1, "build": "491e61249e151e88be37b3ddbf993eb4"}
FILES = ["appFw.so"]

if __name__ == "__main__":
    sys.exit(catalib.recipe_main(sys.modules[__name__]))
