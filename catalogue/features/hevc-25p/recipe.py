# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

"""HEVC at 25p recipe: XAVC S 4K 4:2:2 10-bit records as HEVC (VideoParamComb 2 -> 7, two instructions of appFw.so).

The design's card records, imported from the kit (catalogue/tools/import_design.py, or for the FX2 from its two steps' places and
guards), through the shared records recipe (catalogue/tools/records.py): every place in appFw.so is checked against the camera's
own file, its stock bytes read back from it; records in the av-cam image keep the bytes the kit recorded.

    python catalogue/features/hevc-25p/recipe.py build MODEL/FIRMWARE --firmware DIR [--inputs inputs.json]
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import catalib  # noqa: E402
from records import modules, reader, target_extra, verify  # noqa: E402,F401

RECIPE = {"feature": "hevc-25p", "version": 1, "build": "91de54f47c5c362b57294b35f44f23f6"}
FILES = ["appFw.so"]

if __name__ == "__main__":
    sys.exit(catalib.recipe_main(sys.modules[__name__]))
