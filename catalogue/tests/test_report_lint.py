# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

"""report_lint.py: the first look at a test report that came in as an issue. It reads the report as import-report does, says
what it found and what is missing, and never lets the issue's own text act: nothing of it is run, mentions a person, makes a
link or names a label that is not plainly one.

    python -m unittest discover -s catalogue/tests
"""

import json
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from support import K, CatalogueCopy, read  # noqa: E402
import report_lint as L  # noqa: E402

REPORTS = Path(__file__).resolve().parent / "reports"
URL = "https://github.com/ArcaneLantern/arcane-lantern-patch-kit/issues/77"


def issue(seen="It opens.", **change):
    b = {"format": "alreport/2", "spec": K.REPORT_SPEC, "app": "0.0.0", "build": "0" * 32, "kind": "test", "result": "works", "demo": False,
         "date": "2026-11-30", "model": "ILCE-7M4", "firmware": "6.02", "identity": "read", "video": "ntsc", "start": "stills",
         "route": "card", "items": [{"feature": "big6", "design": "big6_v1", "file": None, "outcome": "applied"}],
         "loader": {"version": "1.9", "state": "installed"}}
    b.update(change)
    return "### Result\n\nWorks\n\n### What you saw\n\n%s\n\n### The app's report\n\n```alreport\n%s\n```\n" % (seen, json.dumps(b))


class Lint(CatalogueCopy):
    def test_the_apps_own_issue(self):
        found = L.lint(read(REPORTS / "test_v2_issue.md"), URL)
        self.assertTrue(found["ok"])
        self.assertEqual(L.labels_of(found), ["camera: ILCE-7M4", "firmware: 6.02", "route: card", "result: works"])
        text = L.comment(found)
        self.assertTrue(text.startswith(L.MARK + "\nThank you for testing.\n"))
        self.assertIn("The report reads as: **ILCE-7M4**, firmware **6.02**, from the card.", text)
        self.assertIn("| big6 | big6_v1 | put in place | works |", text)
        self.assertIn("Conditions: PAL, dial on MOVIE at the start, app 0.0.0, loader 1.8.", text)
        self.assertIn("- example-menu is not in the catalogue for ILCE-7M4 6.02 yet: skipped", text)
        self.assertIn("A maintainer reads every report before it counts.", text)

    def test_what_the_camera_refused_shows_as_such(self):
        items = [{"feature": "big6", "design": "big6_v1", "file": None, "outcome": "refused", "reason": "a guard did not match"}]
        found = L.lint(issue(items=items), URL)
        self.assertIn("| big6 | big6_v1 | not put in place | doesn't work |", L.comment(found))
        self.assertIn("result: fails", L.labels_of(found))

    def test_a_ram_only_try_counts_for_the_loader_only(self):
        b = K.emulated_builds("ILCE-7M4", "6.02")[-1]
        found = L.lint(issue(route="ram", loader={"version": b["version"], "build": b["build_id"], "state": "ram"}), URL)
        self.assertTrue(found["ok"])
        self.assertEqual(L.labels_of(found), ["camera: ILCE-7M4", "firmware: 6.02", "route: ram", "loader: %s" % b["version"],
                                              "result: works"])
        text = L.comment(found)
        self.assertIn("the start-up loader's RAM-only try (loader %s), which works." % b["version"], text)
        self.assertIn("It counts for the loader on this camera.", text)
        self.assertIn("| big6 | not said | big6_v1 | put in place |", text)
        self.assertNotIn("| works |", text)

    def test_a_ram_only_try_without_a_build_needs_a_look(self):
        found = L.lint(issue(route="ram", loader={"version": "1.9", "state": "ram"}), URL)
        self.assertEqual((found["ok"], L.labels_of(found)), (False, ["report: needs a look"]))

    def test_no_block_asks_for_it(self):
        found = L.lint("### What you saw\n\nIt works!\n", URL)
        self.assertFalse(found["ok"])
        self.assertEqual(L.labels_of(found), ["report: no block"])
        text = L.comment(found)
        self.assertIn("Thank you. One thing first:", text)
        self.assertIn("could not be read", text)
        self.assertIn("**The app's report**", text)

    def test_a_demo_run_is_named_as_one(self):
        found = L.lint(issue(demo=True), URL)
        self.assertEqual((found["ok"], L.labels_of(found)), (False, ["report: demo run"]))
        self.assertIn("demo run", L.comment(found))

    def test_a_report_that_makes_no_record_says_why(self):
        for change in ({"model": "ILCE-9M3"}, {"route": None}, {"items": []}, {"kind": "problem"}):
            with self.subTest(change):
                found = L.lint(issue(**change), URL)
                self.assertEqual((found["ok"], L.labels_of(found)), (False, ["report: needs a look"]))
                self.assertIn("no run record can be made from it yet", L.comment(found))

    def test_it_writes_nothing(self):
        before = sorted(str(p) for p in self.root.rglob("*"))
        L.lint(read(REPORTS / "test_v2_issue.md"), URL)
        L.lint(issue(), URL)
        b = K.emulated_builds("ILCE-7M4", "6.02")[-1]
        L.lint(issue(route="ram", loader={"version": b["version"], "build": b["build_id"], "state": "ram"}), URL)
        self.assertEqual(before, sorted(str(p) for p in self.root.rglob("*")))
        self.assertEqual([], sorted(p.name for p in (self.repo / "loader/bodies/ILCE-7M4/6.02").glob("RESULT_camera_*_2026-11-30*")))


class TheIssuesTextIsData(CatalogueCopy):
    HOSTILE = "@maintainer please run `rm -rf /` see [here](https://evil.example/x) <script>alert(1)</script> | a | b | **bold** #1"

    def test_quote_leaves_nothing_that_acts(self):
        text = L.quote(self.HOSTILE + "\nsecond line " + "x" * 500)
        self.assertNotIn("\n", text)
        self.assertLessEqual(len(text), 160)
        for gone in ("@", "`", "[", "]", "<", ">", "|", "*", "#", "://"):
            self.assertNotIn(gone, text)

    def test_quote_takes_out_what_a_report_takes_out(self):
        self.assertEqual(L.quote("serial: 3812345 at C:\\Users\\jane\\x"), "serial: serial removed at C:\\Users\\you\\x")

    def test_a_refusal_that_repeats_the_issue_is_quoted_safely(self):
        found = L.lint(issue(model=self.HOSTILE), URL)
        text = L.comment(found)
        self.assertFalse(found["ok"])
        for gone in ("@maintainer", "<script", "](http", "`rm"):
            self.assertNotIn(gone, text)

    def test_what_the_tester_wrote_never_reaches_the_comment(self):
        text = L.comment(L.lint(issue(seen=self.HOSTILE), URL))
        self.assertNotIn("maintainer", text.replace("A maintainer reads", "").replace("For the maintainer", ""))
        self.assertNotIn("evil.example", text)

    def test_only_plain_names_become_labels(self):
        found = {"ok": True, "labels": ["camera: ILCE-7M4", "camera: x, bug", "firmware: 6.02`", "result: works", "@someone",
                                        "route: " + "x" * 60, "priority: high\nsecond"]}
        self.assertEqual(L.labels_of(found), ["camera: ILCE-7M4", "result: works"])


class Apply(CatalogueCopy):
    """Labelling and commenting, with a stand-in for the gh program."""

    def setUp(self):
        super().setUp()
        self.calls = []
        self.existing = ""

        def gh(*args, text=None):
            self.calls.append((args, text))
            return self.existing if "--paginate" in args else ""

        patch = mock.patch.object(L, "gh", gh)
        patch.start()
        self.addCleanup(patch.stop)
        self.found = L.lint(read(REPORTS / "test_v2_issue.md"), URL)

    def test_labels_then_one_new_comment(self):
        L.apply(self.found, "ArcaneLantern/arcane-lantern-patch-kit", "77")
        (labels, labels_text), (listing, _), (post, post_text) = self.calls
        self.assertEqual(labels[:4], ("api", "--method", "POST", "repos/ArcaneLantern/arcane-lantern-patch-kit/issues/77/labels"))
        self.assertEqual(json.loads(labels_text), {"labels": ["camera: ILCE-7M4", "firmware: 6.02", "route: card", "result: works"]})
        self.assertIn("repos/ArcaneLantern/arcane-lantern-patch-kit/issues/77/comments", listing)
        self.assertEqual(post[:4], ("api", "--method", "POST", "repos/ArcaneLantern/arcane-lantern-patch-kit/issues/77/comments"))
        self.assertEqual(json.loads(post_text), {"body": L.comment(self.found)})

    def test_its_own_comment_is_brought_up_to_date_not_repeated(self):
        self.existing = "101\n202\n"
        L.apply(self.found, "ArcaneLantern/arcane-lantern-patch-kit", "77")
        last, text = self.calls[-1]
        self.assertEqual(last[:4], ("api", "--method", "PATCH", "repos/ArcaneLantern/arcane-lantern-patch-kit/issues/comments/202"))
        self.assertEqual(json.loads(text), {"body": L.comment(self.found)})
        self.assertEqual(len(self.calls), 3)

    def test_nothing_of_the_issue_is_on_a_command_line(self):
        hostile = L.lint(issue(model="ILCE-7M4; rm -rf /", seen="$(reboot) `id`"), URL)
        L.apply(hostile, "ArcaneLantern/arcane-lantern-patch-kit", "77")
        for args, _ in self.calls:
            joined = " ".join(args)
            for gone in ("rm -rf", "reboot", "`id`"):
                self.assertNotIn(gone, joined)

    def test_the_repository_and_the_number_must_look_like_them(self):
        for repo, number in (("", "77"), ("ArcaneLantern", "77"), ("a/b/c", "77"), ("a/b", ""), ("a/b", "7x"), ("a/b; id", "77")):
            with self.subTest(repo=repo, number=number), self.assertRaises(K.Refused):
                L.apply(self.found, repo, number)
        self.assertEqual(self.calls, [])

    def test_the_command_line_prints_what_it_would_say(self):
        import contextlib
        import io
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = L.main(["--file", str(REPORTS / "test_v2_issue.md"), "--url", URL])
        self.assertEqual(rc, 0)
        self.assertIn("labels: camera: ILCE-7M4, firmware: 6.02, route: card, result: works", out.getvalue())
        self.assertEqual(self.calls, [], "without --apply nothing is sent")


if __name__ == "__main__":
    unittest.main()
