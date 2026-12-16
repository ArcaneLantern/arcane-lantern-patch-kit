# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

"""catalogue.py import-report: a test report the app made (as a GitHub issue shows it, or as saved) becomes draft run records
that pass check, one per catalogue feature it names; a demo run, a problem report or an unknown camera is refused; what the
tester wrote is cleaned; nothing is written on a dry run or when check would fail.

    python -m unittest discover -s catalogue/tests
"""

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from support import C, K, CatalogueCopy, run  # noqa: E402

ISSUE = "https://github.com/ArcaneLantern/arcane-lantern-patch-kit/issues/42"


def block(**change):
    b = {"format": "alreport/1", "app": "0.0.0", "build": "0" * 32, "kind": "test", "result": "works", "demo": False,
         "model": "ILCE-7M4", "firmware": "6.02", "video": "ntsc", "route": "usb-kit", "features": ["open-gate", "big6"],
         "choice": "4K open gate with Big 6", "steps": "3/3"}
    b.update(change)
    return "```alreport\n%s\n```" % json.dumps(b)


def issue(result="Works", seen="The key opens the Big 6 Home Screen.", **change):
    """An issue as GitHub shows a filled-in test-report form."""
    return "\n".join([
        "### Camera", "", "Alpha 7 IV (ILCE-7M4)", "",
        "### Firmware", "", "6.02", "",
        "### What you applied", "", "4K open gate with Big 6", "",
        "### Result", "", result, "",
        "### What you saw", "", seen, "",
        "### The app's report", "",
        "Arcane Lantern Patch Kit 0.0.0 (build x) on windows", "Camera: Alpha 7 IV (ILCE-7M4), firmware 6.02, NTSC", "",
        block(**change), "",
        "Log (last 1 line):", "```text", "Step 1 of 3 ... ok", "```", ""])


class Reading(unittest.TestCase):
    def test_sections_of_an_issue(self):
        s = K.issue_sections(issue())
        self.assertEqual(s["result"], "Works")
        self.assertEqual(s["what you saw"], "The key opens the Big 6 Home Screen.")
        self.assertEqual(K.issue_sections("### Notes\n\n_No response_\n")["notes"], "")

    def test_the_block_must_be_there_and_alreport(self):
        with self.assertRaises(K.Refused):
            K.report_block("no block here")
        with self.assertRaises(K.Refused):
            K.report_block('```alreport\n{"format": "other/1"}\n```')
        with self.assertRaises(K.Refused):
            K.report_block("```alreport\nnot json\n```")
        self.assertEqual(K.report_block("````alreport\n" + json.dumps({"format": "alreport/1"}) + "\n````")["format"], "alreport/1")
        with self.assertRaises(K.Refused):                                           # alreport/2 carries its format's own id
            K.report_block("```alreport\n" + json.dumps({"format": "alreport/2"}) + "\n```")
        ok = {"format": "alreport/2", "spec": K.REPORT_SPEC}
        self.assertEqual(K.report_block("```alreport\n" + json.dumps(ok) + "\n```"), ok)

    def test_cleaning_matches_the_app(self):
        text = K.clean_text("serial: 3812345 at C:\\Users\\jane\\x and /home/sam/y, wifi 00:1A:2B:3C:4D:5E " + "a5" * 100)
        for gone in ("3812345", "jane", "sam", "00:1A", "a5a5a5"):
            self.assertNotIn(gone, text)
        self.assertEqual(K.clean_text(text), text, "cleaning twice changes nothing more")


class Drafts(CatalogueCopy):
    def test_an_issue_becomes_a_draft_per_catalogue_feature(self):
        drafts, notes = K.draft_runs(issue(result="Partly works", seen="Opens Big 6.\nThe key shows blank. serial: 3812345"),
                                     ref=ISSUE, date="2026-12-10")
        self.assertEqual(notes, ["open-gate is not in the catalogue for ILCE-7M4 6.02 yet: skipped"])
        self.assertEqual(len(drafts), 1)
        path, rec = drafts[0]
        self.assertEqual(self.rel(path), "cameras/ILCE-7M4/6.02/runs/2026-12-10_big6_camera.json")
        self.assertEqual(list(rec), K.RUN_KEYS)
        self.assertEqual((rec["feature"], rec["design"], rec["on"], rec["route"], rec["result"]),
                         ("big6", "big6_v1", "camera", "usb-kit", "partly"))
        self.assertEqual(rec["who"], "tester (issue 42)")
        self.assertEqual(rec["ref"], ISSUE)
        self.assertEqual(rec["seen"], "Opens Big 6. The key shows blank. serial: [serial removed]")
        self.assertFalse(path.exists(), "a draft is not written until asked")

    def test_writes_drafts_that_pass_check_and_never_overwrites(self):
        src = Path(self.repo) / "issue.md"
        src.write_text(issue(), encoding="utf-8")
        rc, out, err = run("import-report", src, "--ref", ISSUE, "--date", "2026-12-10")
        self.assertEqual(rc, 0, err)
        first = self.root / "cameras/ILCE-7M4/6.02/runs/2026-12-10_big6_camera.json"
        self.assertTrue(first.is_file())
        self.assertIn("a draft", out)
        rc, out, err = run("import-report", src, "--ref", ISSUE, "--date", "2026-12-10")
        self.assertEqual(rc, 0, err)
        self.assertTrue((first.parent / "2026-12-10_big6_camera_2.json").is_file())
        rc, out, _ = run("check")
        self.assertEqual(rc, 0, out)
        self.assertEqual(C.load_json(first)["result"], "works")

    def test_a_dry_run_writes_nothing(self):
        src = Path(self.repo) / "issue.md"
        src.write_text(issue(), encoding="utf-8")
        before = sorted(p.name for p in (self.root / "cameras/ILCE-7M4/6.02/runs").iterdir())
        rc, out, err = run("import-report", src, "--ref", ISSUE, "--date", "2026-12-10", "--dry-run")
        self.assertEqual(rc, 0, err)
        self.assertIn("would write cameras/ILCE-7M4/6.02/runs/2026-12-10_big6_camera.json", out)
        self.assertEqual(before, sorted(p.name for p in (self.root / "cameras/ILCE-7M4/6.02/runs").iterdir()))

    def test_a_saved_report_without_issue_sections_uses_the_block_and_the_options(self):
        text = "# [Test] ILCE-7M4 6.02\n\nResult: Works\n\n" + block(result="fails")
        with self.assertRaises(K.Refused):                      # no What you saw: must be given
            K.draft_runs(text, ref=ISSUE)
        drafts, _ = K.draft_runs(text, ref="a saved report from the tester", who="tester (email)", seen="It froze.")
        self.assertEqual((drafts[0][1]["result"], drafts[0][1]["who"], drafts[0][1]["seen"]), ("fails", "tester (email)", "It froze."))

    def test_a_report_saved_from_the_app_gives_what_was_seen(self):
        saved = "# [Test] ILCE-7M4 6.02: Big 6, works\n\nResult: Works\n\nWhat I saw:\nThe key opens Big 6.\nIt stays after a cold boot.\n\n" + block()
        drafts, _ = K.draft_runs(saved, ref=ISSUE)
        self.assertEqual(drafts[0][1]["seen"], "The key opens Big 6. It stays after a cold boot.")
        with self.assertRaises(K.Refused):                      # the app's placeholder is not something seen
            K.draft_runs(saved.replace("The key opens Big 6.\nIt stays after a cold boot.", "(nothing written)"), ref=ISSUE)

    def test_text_outside_the_block_does_not_choose_the_camera(self):
        drafts, _ = K.draft_runs(issue().replace("Alpha 7 IV (ILCE-7M4)", "ILCE-9M3"), ref=ISSUE)
        self.assertIn("ILCE-7M4", drafts[0][0].as_posix())

    def test_refusals(self):
        cases = {
            "demo": (issue(demo=True), {}),
            "problem": (issue(kind="problem"), {}),
            "camera": (issue(model="ILCE-9M3"), {}),
            "firmware": (issue(firmware="9.99"), {}),
            "features": (issue(features=["open-gate"]), {}),
            "route": (issue(route=None), {}),
            "result": (issue(result="Maybe"), {}),
            "ref": (issue(), {"ref": None}),
            "who": (issue(), {"ref": "somewhere"}),
            "date": (issue(), {"date": "10/12/2026"}),
        }
        for name, (text, opts) in cases.items():
            with self.subTest(name), self.assertRaises(K.Refused):
                K.draft_runs(text, **{"ref": ISSUE, **opts})
        before = sorted(p.name for p in (self.root / "cameras/ILCE-7M4/6.02/runs").iterdir())
        src = Path(self.repo) / "demo.md"
        src.write_text(issue(demo=True), encoding="utf-8")
        rc, _, err = run("import-report", src, "--ref", ISSUE)
        self.assertEqual(rc, 1)
        self.assertIn("demo run", err)
        self.assertEqual(before, sorted(p.name for p in (self.root / "cameras/ILCE-7M4/6.02/runs").iterdir()))

    def test_options_override_the_report(self):
        drafts, _ = K.draft_runs(issue(), ref=ISSUE, route="ram", result="fails", seen="No key.", who="someone")
        rec = drafts[0][1]
        self.assertEqual((rec["route"], rec["result"], rec["seen"], rec["who"]), ("ram", "fails", "No key.", "someone"))


if __name__ == "__main__":
    unittest.main()
