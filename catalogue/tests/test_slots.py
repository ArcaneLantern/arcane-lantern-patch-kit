# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

"""catalogue.py slots: what the start-up loader lends a card's modules, for the app. The sizes are the rows of
platform/core_api.json, the bodies are the ones with a sound platform.json, and a damaged table is a problem of `check`
that stops the file from being made.

    python -m unittest discover -s catalogue/tests
"""

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from support import C, CatalogueCopy, run  # noqa: E402

TABLE = "platform/core_api.json"


class Slots(CatalogueCopy):
    def slots(self):
        out = Path(tempfile.mkdtemp(dir=self.repo)) / "slots.json"
        rc, text, err = run("slots", "--out", out)
        return rc, out, text, err

    def test_the_cores_and_the_bodies_with_a_loader(self):
        rc, out, _, err = self.slots()
        self.assertEqual(rc, 0, err)
        data = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual((data["format"], data["credit"]), ("alslots/1", C.CREDIT))
        self.assertEqual(data["cores"], C.load_json(self.root / TABLE)["slots"])
        self.assertEqual(data["cores"][0]["core_api"], 1)
        # A body has a loader with a platform.json and a build whose whole emulation passed on its files (an expected list in
        # loader/bodies, RULES.md section 5), as in the compiled file.
        emulated = lambda vd: any((self.repo / "loader" / "bodies" / vd.parent.name / vd.name).glob("expected_*.json"))  # noqa: E731
        have = [vd for vd in C.version_dirs() if (vd / C.PLATFORM).is_file() and emulated(vd)]
        self.assertTrue(have, "the catalogue has no emulated loader build: this test needs one")
        self.assertEqual([(b["model"], b["firmware"], b["version_txt"]) for b in data["bodies"]],
                         [(vd.parent.name, vd.name, C.load_toml(vd / "firmware.toml")["version_txt"]) for vd in have])

    def test_a_body_whose_expected_lists_are_gone_has_no_loader(self):
        shutil.rmtree(self.repo / "loader" / "bodies")
        rc, out, _, err = self.slots()
        self.assertEqual(rc, 0, err)
        self.assertEqual(json.loads(out.read_text(encoding="utf-8"))["bodies"], [])

    def test_the_same_catalogue_gives_the_same_file(self):
        out = self.repo / "slots.json"
        self.assertEqual(run("slots", "--out", out)[0], 0)
        first = out.read_bytes()
        rc, text, _ = run("slots", "--out", out)
        self.assertEqual((rc, out.read_bytes()), (0, first))
        self.assertIn("unchanged", text)

    def test_a_body_whose_platform_file_is_gone_has_no_loader(self):
        for vd in C.version_dirs():
            (vd / C.PLATFORM).unlink(missing_ok=True)
        rc, out, _, err = self.slots()
        self.assertEqual(rc, 0, err)
        self.assertEqual(json.loads(out.read_text(encoding="utf-8"))["bodies"], [])

    def test_a_damaged_table_is_a_problem_and_no_file_is_made(self):
        cases = [
            ("a row without its data size", lambda d: d["slots"][0].pop("data")),
            ("a row with a field too many", lambda d: d["slots"][0].__setitem__("note", "x")),
            ("a size of nothing", lambda d: d["slots"][1].__setitem__("code", 0)),
            ("a size as text", lambda d: d["slots"][1].__setitem__("code", "0x10000")),
            ("not from core API 1", lambda d: d["slots"][0].__setitem__("core_api", 2)),
            ("rows out of order", lambda d: d["slots"].reverse()),
            ("no rows", lambda d: d.__setitem__("slots", [])),
            ("the credit changed", lambda d: d["credit"].__setitem__("by", "Someone else")),
        ]
        for what, change in cases:
            with self.subTest(what), self.changed():
                self.edit_json(TABLE, change)
                self.assert_problem(TABLE, "")
                rc, out, _, err = self.slots()
                self.assertEqual(rc, 1)
                self.assertIn("catalogue check has problems", err)
                self.assertFalse(out.exists(), "a file was made from a damaged table")
        with self.changed():
            (self.root / TABLE).unlink()
            self.assert_problem(TABLE, "is missing")
        self.assert_clean()


if __name__ == "__main__":
    unittest.main()
