# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

"""Rear screen 3:2 recipe: the rear screen's frame rectangles and fill word, for the 3:2 picture.

The design's card records, imported from the kit (catalogue/tools/import_design.py), through the shared records recipe
(catalogue/tools/records.py): every place in appFw.so is checked against the camera's own file, its stock bytes read back from
it; records in the coprocessor's RAM and the av-cam image keep the bytes the kit recorded.

    python catalogue/features/rear-screen-fill/recipe.py build MODEL/FIRMWARE --firmware DIR [--inputs inputs.json]
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import catalib  # noqa: E402
from records import modules, reader, target_extra, verify  # noqa: E402,F401

RECIPE = {"feature": "rear-screen-fill", "version": 1, "build": "5eaf0adc4ea13219004bc80b868bf4c9"}
FILES = ["appFw.so"]

if __name__ == "__main__":
    sys.exit(catalib.recipe_main(sys.modules[__name__]))
