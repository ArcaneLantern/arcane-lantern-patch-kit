# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

"""Reports that name the data (alreport/2), and the conditions a run record can hold.

The samples in catalogue/tests/reports are what the app really makes: apps/desktop/src/lib/report.test.ts builds them again
from a fixed run and fails when they differ. So import-report is tested here on the app's own text, and the app's cleaner and
this one are held to the same cases (cleaning.json).

An alreport/2 block names each item's own design and what the camera did with it. That closes three gaps alreport/1 had: a
report from an older app was credited to the catalogue's design of the import day; one result stood for every item on a
card; and NTSC or PAL and the dial at the start were lost.

    python -m unittest discover -s catalogue/tests
"""

import json
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from support import C, K, CatalogueCopy, read, run  # noqa: E402

REPORTS = Path(__file__).resolve().parent / "reports"
ISSUE = "https://github.com/ArcaneLantern/arcane-lantern-patch-kit/issues/77"
VD = "cameras/ILCE-7M4/6.02"


def item(feature="big6", design="big6_v1", outcome="applied", **more):
    return {"feature": feature, "design": design, "file": None, "outcome": outcome, **more}


def block(**change):
    b = {"format": "alreport/2", "spec": K.REPORT_SPEC, "app": "0.0.0", "build": "0" * 32, "engine": "0.5.0", "catalogue": None, "kind": "test",
         "result": "works", "demo": False, "date": "2026-11-30", "model": "ILCE-7M4", "firmware": "6.02", "identity": "read",
         "video": "ntsc", "start": "stills", "route": "card", "items": [item()], "choice": "My card", "steps": "1/1",
         "ended": "finished", "session": "1a2b3c4d", "loader": {"version": "1.8", "build": "0f" * 16, "state": "installed",
                                                               "core_api": 4}, "probe": None}
    b.update(change)
    return "```alreport\n%s\n```" % json.dumps(b)


def saved(seen="The key opens the Big 6 Home Screen.", **change):
    """A report as the app's Copy and Save give it."""
    return "# [Test] ILCE-7M4 6.02: My card, works\n\nResult: Works\n\nWhat I saw:\n%s\n\n%s\n" % (seen, block(**change))


class SharedCleaning(unittest.TestCase):
    def test_every_shared_case(self):
        cases = json.loads(read(REPORTS / "cleaning.json"))["cases"]
        self.assertGreaterEqual(len(cases), 10)
        for case in cases:
            with self.subTest(case["name"]):
                once = K.clean_text(case["in"])
                self.assertEqual(once, case["out"])
                self.assertEqual(K.clean_text(once), once, "cleaning what is clean changes nothing")

    def test_the_samples_hold_no_serial_and_only_lf(self):
        for name in ("test_v2_issue.md", "test_v2_saved.md"):
            text = read(REPORTS / name)
            self.assertNotIn("3812345", text)
            self.assertNotIn("\r", text)
            self.assertEqual(K.report_block(text)["format"], "alreport/2")


class TheAppsOwnReport(CatalogueCopy):
    """The two samples: an issue as GitHub shows the submitted form, and the same report as saved from the app."""

    def assert_the_sample(self, drafts, notes, who):
        self.assertEqual(len(drafts), 1)
        path, rec = drafts[0]
        self.assertRegex(self.rel(path), r"^%s/runs/2026-12-13_big6_camera(_\d+)?\.json$" % VD)
        self.assertEqual(list(rec), K.RUN_KEYS + K.RUN_OPTIONAL)
        self.assertEqual({k: rec[k] for k in ("feature", "design", "date", "on", "who", "route", "result", "ref")},
                         {"feature": "big6", "design": "big6_v1", "date": "2026-12-13", "on": "camera", "who": who,
                          "route": "card", "result": "works", "ref": ISSUE})
        self.assertEqual(rec["seen"], "The key opens the Big 6 Home Screen. My serial: [serial removed]")
        self.assertEqual({k: rec[k] for k in K.RUN_OPTIONAL},
                         {"video": "pal", "start": "movie", "applied": True, "app": "0.0.0", "loader": "1.8"})
        self.assertIn("example-menu is not in the catalogue for ILCE-7M4 6.02 yet: skipped", notes)
        self.assertIn("example-step is not in the catalogue for ILCE-7M4 6.02 yet: skipped", notes)
        self.assertTrue(any(n.startswith("the report was made with another catalogue (fedcba9876543210; this one is ") for n in notes), notes)
        self.assertTrue(any(n.startswith("big6: the same design name, but the tester's app held another camera file (0123456789abcdef; ")
                            for n in notes), notes)

    def test_the_issue(self):
        drafts, notes = K.draft_runs(read(REPORTS / "test_v2_issue.md"), ref=ISSUE)
        self.assert_the_sample(drafts, notes, "tester (issue 77)")

    def test_the_saved_report(self):
        drafts, notes = K.draft_runs(read(REPORTS / "test_v2_saved.md"), ref=ISSUE, who="tester (issue 77)")
        self.assert_the_sample(drafts, notes, "tester (issue 77)")

    def test_it_is_written_passes_check_and_the_evidence_names_the_conditions(self):
        self.no_runs(VD)
        rc, out, err = run("import-report", REPORTS / "test_v2_issue.md", "--ref", ISSUE)
        self.assertEqual(rc, 0, err)
        self.assertIn("wrote %s/runs/2026-12-13_big6_camera.json" % VD, out)
        self.assert_clean()
        rc, out, _ = run("extensions", "--out", self.repo / "out", "--id-prefix", "check")
        self.assertEqual(rc, 0)
        target = [t for t in C.load_json(self.repo / "out" / "check.big6" / "extension.json")["targets"] if t["model"] == "ILCE-7M4"][0]
        self.assertEqual(target["status"], "works")
        self.assertEqual(target["evidence"], "tester (issue 77), ILCE-7M4 6.02, 2026-12-13, from the card, PAL, dial on MOVIE at "
                                             "the start: The key opens the Big 6 Home Screen. My serial: [serial removed]")


class EachItemOnItsOwn(CatalogueCopy):
    def draft(self, **change):
        return K.draft_runs(saved(**change), ref=ISSUE)

    def test_a_report_for_an_older_design_keeps_that_design(self):
        """The gap alreport/1 had: the record took the catalogue's design of the import day."""
        drafts, notes = self.draft(items=[item(design="big6_v0")])
        self.assertEqual(drafts[0][1]["design"], "big6_v0")
        self.assertEqual(notes, ["big6: the report is for design big6_v0; the catalogue has big6_v1. The draft keeps big6_v0, "
                                 "which does not count for the status"])
        self.no_runs(VD)
        path = self.root / VD / "runs" / drafts[0][0].name
        path.parent.mkdir(exist_ok=True)
        C.write_text(path, C.dumps(drafts[0][1]))
        self.assert_clean()
        rc, out, _ = run("matrix")
        self.assertIn("| A7 IV | ILCE-7M4 | 6.02 | test (big6_v1; not run on a camera) |", out)

    def test_an_item_without_a_design_takes_the_catalogues_and_says_so(self):
        drafts, notes = self.draft(items=[item(design=None)])
        self.assertEqual(drafts[0][1]["design"], "big6_v1")
        self.assertEqual(notes, ["big6: the report names no design; the catalogue's big6_v1 is taken: check it"])

    def test_the_same_camera_file_needs_no_note(self):
        drafts, notes = self.draft(items=[item(file=K.file_id("ILCE-7M4", "6.02", "big6"))])
        self.assertEqual((len(drafts), notes), (1, []))
        _, notes = self.draft(items=[item(file="0" * 16)])
        self.assertEqual(len(notes), 1)
        self.assertIn("another camera file", notes[0])

    def test_what_the_camera_refused_is_a_fails_record_whatever_the_person_chose(self):
        for outcome in ("refused", "failed"):
            with self.subTest(outcome):
                drafts, notes = self.draft(items=[item(outcome=outcome, reason="a unit is in force.\nserial: 3812345")])
                rec = drafts[0][1]
                self.assertEqual((rec["result"], rec["applied"]), ("fails", False))
                self.assertEqual(rec["seen"], "Not put in place: %s (a unit is in force. serial: [serial removed])." % outcome)
                self.assertEqual(notes, ["big6 was %s by the camera: its draft says fails, not what the tester chose (works)" % outcome])
        drafts, _ = self.draft(items=[item(outcome="refused")])
        self.assertEqual(drafts[0][1]["seen"], "Not put in place: refused.")

    def test_what_never_ran_makes_no_record(self):
        for outcome in ("skipped", "not-run"):
            with self.subTest(outcome), self.assertRaises(K.Refused) as e:
                self.draft(items=[item(outcome=outcome)])
            self.assertIn("nothing in the report was put in place", str(e.exception))

    def test_a_long_reason_is_kept_short(self):
        drafts, _ = self.draft(items=[item(outcome="failed", reason="x" * 900)])
        self.assertLess(len(drafts[0][1]["seen"]), 240)

    def test_the_conditions_go_into_the_record_and_an_unknown_one_is_left_out(self):
        rec = self.draft()[0][0][1]
        self.assertEqual({k: rec[k] for k in K.RUN_OPTIONAL},
                         {"video": "ntsc", "start": "stills", "applied": True, "app": "0.0.0", "loader": "1.8"})
        rec = self.draft(video=None, start="sideways", app="not a version!", loader=None)[0][0][1]
        self.assertEqual(list(rec), K.RUN_KEYS + ["applied"])
        rec = self.draft(loader={"version": "1.8 beta"}, video="secam")[0][0][1]
        self.assertEqual(list(rec), K.RUN_KEYS + ["start", "applied", "app"])

    def test_the_reports_own_day_is_the_runs_day_unless_one_is_given(self):
        self.assertEqual(self.draft()[0][0][1]["date"], "2026-11-30")
        self.assertEqual(K.draft_runs(saved(), ref=ISSUE, date="2026-12-01")[0][0][1]["date"], "2026-12-01")
        today = self.draft(date="last week")[0][0][1]["date"]
        self.assertTrue(re.fullmatch(r"\d{4}-\d{2}-\d{2}", today))
        self.assertNotEqual(today, "2026-11-30")

    def test_a_picked_camera_and_the_bodys_facts_are_pointed_out(self):
        _, notes = self.draft(identity="picked", probe={"app_pid": 514, "card": "/dev/mmcblk0p1", "there": True, "etc": "serial: 3812345"})
        self.assertEqual(notes[0], "the model and firmware were picked in the app, not read from the camera: check them against the report")
        self.assertEqual(notes[1], "the report holds facts about this body for platform.json (written nowhere by this tool): "
                                   "app_pid = 514; card = /dev/mmcblk0p1; etc = serial: [serial removed]; there = true")

    def test_several_items_several_records(self):
        self.set_value("features/big6/feature.toml", None, "class", "data")       # the copy's one feature, twice in a report
        drafts, notes = self.draft(items=[item(), item(outcome="refused", reason="a guard did not match"), item("other", None)])
        self.assertEqual([(r["result"], r["applied"]) for _, r in drafts], [("works", True), ("fails", False)])
        self.assertEqual(len({p.name for p, _ in drafts}), 2)
        self.assertEqual(notes[0], "other is not in the catalogue for ILCE-7M4 6.02 yet: skipped")

    def test_refusals(self):
        cases = {
            "demo": {"demo": True},
            "problem": {"kind": "problem"},
            "no items": {"items": []},
            "items not a list": {"items": {"feature": "big6"}},
            "an item without a feature": {"items": [{"design": "big6_v1", "outcome": "applied"}]},
            "an unknown outcome": {"items": [item(outcome="maybe")]},
            "no outcome": {"items": [{"feature": "big6", "design": "big6_v1"}]},
            "only features the catalogue lacks": {"items": [item("other", None)]},
            "camera": {"model": "ILCE-9M3"},
            "route": {"route": None},
            "another format": {"format": "alreport/3"},
            "no format id": {"spec": None},
            "another format id": {"spec": "0" * 32},
        }
        for name, change in cases.items():
            with self.subTest(name), self.assertRaises(K.Refused):
                self.draft(**change)

    def test_an_alreport_1_block_still_imports(self):
        old = {"format": "alreport/1", "app": "0.1.9", "build": "0" * 32, "kind": "test", "result": "works", "demo": False,
               "model": "ILCE-7M4", "firmware": "6.02", "video": "ntsc", "route": "usb-kit", "features": ["big6"],
               "choice": "Big 6", "steps": "1/1"}
        text = "What I saw:\nIt opens.\n\n```alreport\n%s\n```\n" % json.dumps(old)
        drafts, notes = K.draft_runs(text, ref=ISSUE, date="2026-12-10")
        self.assertEqual((list(drafts[0][1]), drafts[0][1]["design"], notes), (K.RUN_KEYS, "big6_v1", []))


class RunRecordConditions(CatalogueCopy):
    """What check accepts after a run record's eleven keys."""

    def setUp(self):
        super().setUp()
        self.no_runs(VD)

    def record(self, **more):
        return self.run_record(VD, "big6", "camera", "works", "card", **more)

    def test_any_of_them_in_their_order(self):
        for more in ({}, {"video": "pal"}, {"applied": False}, {"start": "movie", "loader": "1.8"},
                     {"video": "ntsc", "start": "stills", "applied": True, "app": "0.2.0", "loader": "1.8"}):
            with self.subTest(more), self.changed():
                self.record(**more)
                self.assert_clean()

    def test_out_of_order_unknown_or_wrong_is_a_problem(self):
        cases = [
            ("out of order", {"start": "movie", "video": "pal"}, "keys must be exactly"),
            ("an unknown key", {"lens": "FE 35mm"}, "keys must be exactly"),
            ("a wrong video system", {"video": "secam"}, "video is ntsc or pal"),
            ("a wrong start", {"start": "playback"}, "start is stills or movie"),
            ("applied as a word", {"applied": "yes"}, "applied is true or false"),
            ("a version that is not one", {"app": "the newest one"}, "app and loader are versions"),
            ("a number for the loader", {"loader": 1.8}, "app and loader are versions"),
        ]
        for name, more, saying in cases:
            with self.subTest(name), self.changed():
                rel = self.record(**more)
                self.assert_problem(rel, saying)

    def test_only_a_camera_run_has_conditions(self):
        rel = self.run_record(VD, "big6", "emulator", "passes", video="pal")
        self.assert_problem(rel, "only a run on a camera has conditions")

    def test_the_evidence_line_names_them(self):
        doc = {"feature": "feat", "inputs": {"design": "feat_v1"}}
        base = {"feature": "feat", "design": "feat_v1", "date": "2026-02-03", "on": "camera", "who": "Kim", "route": "ram",
                "result": "works", "seen": "It opened.", "ref": "test"}
        line = lambda **more: K.evidence(doc, [{**base, **more}], ["ram"], "MODEL-1", "1.00")      # noqa: E731
        self.assertEqual(line(), "Kim, MODEL-1 1.00, 2026-02-03, from RAM: It opened.")
        self.assertEqual(line(video="ntsc"), "Kim, MODEL-1 1.00, 2026-02-03, from RAM, NTSC: It opened.")
        self.assertEqual(line(start="stills", applied=True, app="0.2.0", loader="1.8"),
                         "Kim, MODEL-1 1.00, 2026-02-03, from RAM, dial on STILLS at the start: It opened.")
        self.assertEqual(line(video="pal", start="movie"),
                         "Kim, MODEL-1 1.00, 2026-02-03, from RAM, PAL, dial on MOVIE at the start: It opened.")


class SitesNameTheData(CatalogueCopy):
    """The app's map carries what a report needs to name the data: each camera file's id and the map's own."""

    def sites(self):
        out = self.repo / "sites.json"
        rc, _, err = run("sites", "--out", out)
        self.assertEqual(rc, 0, err)
        return json.loads(read(out))

    def test_each_feature_file_and_the_map_have_an_id(self):
        data = self.sites()
        self.assertRegex(data["content"], r"^[0-9a-f]{16}$")
        self.assertEqual(data["content"], K.content_id(data))
        for cam in data["cameras"]:
            for name, f in cam["features"].items():
                self.assertEqual(f["file"], K.file_id(cam["model"], cam["firmware"], name))
                self.assertRegex(f["file"], r"^[0-9a-f]{16}$")

    def test_the_ids_follow_the_content(self):
        before = self.sites()
        self.run_record(VD, "big6", "camera", "works", "ram", date="2026-01-09")
        after = self.sites()
        self.assertNotEqual(before["content"], after["content"], "a new run record is new content")
        same = lambda d: {(c["model"], n): f["file"] for c in d["cameras"] for n, f in c["features"].items()}   # noqa: E731
        self.assertEqual(same(before), same(after), "a run record changes no feature file")


if __name__ == "__main__":
    unittest.main()
