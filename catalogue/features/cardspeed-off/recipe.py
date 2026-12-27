# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Maximapple
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

"""SD card speed check off: a routine in the camera application takes the check out of the recorder.

The two instructions it takes out are the ones of the step cardspeed in the FX30's USB kit, which Maximapple brought to the ZV-E1 (zve1-open-gate-test,
pull request 32). src/build_cardspeed.py checks the places in the camera's own files, compiles the routine (src/cardspeed.c) and writes the inputs; the
shared records recipe (catalogue/tools/records.py) reads every guard's bytes and every write's stock bytes back from the camera's appFw.so.

    python -B catalogue/features/cardspeed-off/src/build_cardspeed.py MODEL/FIRMWARE --firmware DIR --build ID --out inputs.json
    python -B catalogue/features/cardspeed-off/recipe.py build MODEL/FIRMWARE --firmware DIR [--inputs inputs.json]

Version 1, by Maximapple, changed how the camera application reads the recorder's answer. It opened the menu, and the recorder still refused to record.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import catalib  # noqa: E402
from records import modules, reader, target_extra, verify  # noqa: E402,F401

RECIPE = {"feature": "cardspeed-off", "version": 2, "build": "3bff48eed4e44b3de58411454773b49a"}
FILES = ["appFw.so"]

if __name__ == "__main__":
    sys.exit(catalib.recipe_main(sys.modules[__name__]))
