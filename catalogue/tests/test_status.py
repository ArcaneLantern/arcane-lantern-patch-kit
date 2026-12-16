# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

"""The status rules: what makes a target `works`, `emulated` or `test`, and that every result is tied to the route it was seen
on. First the rules on made-up run records, then the matrix and the exported extension from a copy of the catalogue.

Two kinds of feature (feature.toml class). A `code` feature is `works` on a camera only through a run on one of its own
routes there. A `data` feature (guarded byte writes only) is also `works` where it works on any route, once the feature has
worked from an own route on some camera. The rule functions take the class and the proof; without them they give the `code`
rule, which is the stricter one.

    python -m unittest discover -s catalogue/tests
"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from support import C, K, CatalogueCopy, read, run  # noqa: E402

CARD_AND_RAM = ["card", "ram"]
DOC = {"feature": "feat", "inputs": {"design": "feat_v2"}}
PROVEN = {"feat": [("MODEL-2", "2.00", "card")]}                 # the feature has worked from the card on another camera


def rec(on, result, route=None, date="2026-01-01", design="feat_v2", feature="feat", who="A tester", seen="The thing happened."):
    return {"feature": feature, "design": design, "date": date, "on": on, "who": who, "route": route, "result": result,
            "seen": seen, "ref": "test"}


def camera(result, route, **more):
    return rec("camera", result, route, **more)


def emulator(result, **more):
    return rec("emulator", result, **more)


class StatusRules(unittest.TestCase):
    def status(self, runs, routes=CARD_AND_RAM):
        return K.status(DOC, runs, routes)[0]

    def test_nothing_has_run(self):
        self.assertEqual(K.status(DOC, [], CARD_AND_RAM), ("test", []))

    def test_emulator_pass_alone_is_emulated(self):
        self.assertEqual(K.status(DOC, [emulator("passes")], CARD_AND_RAM), ("emulated", []))

    def test_emulator_fail_alone_is_test(self):
        self.assertEqual(self.status([emulator("fails")]), "test")

    def test_camera_run_that_works_on_an_own_route_is_works(self):
        for route in CARD_AND_RAM:
            with self.subTest(route=route):
                run_ = camera("works", route)
                self.assertEqual(K.status(DOC, [emulator("passes"), run_], CARD_AND_RAM), ("works", [run_]))

    def test_camera_run_that_works_over_the_usb_kit_is_test(self):
        """The gap this rule closes: a run over the USB kit says nothing about the card or RAM route."""
        self.assertEqual(K.status(DOC, [camera("works", "usb-kit"), camera("works", "usb-kit", date="2026-01-02")], CARD_AND_RAM),
                         ("test", []))

    def test_usb_kit_run_beside_an_emulator_pass_is_test_not_emulated(self):
        """It ran on a camera, so `emulated` no longer describes it."""
        self.assertEqual(self.status([emulator("passes"), camera("works", "usb-kit")]), "test")

    def test_only_the_features_own_routes_count(self):
        self.assertEqual(self.status([camera("works", "ram")], routes=["card"]), "test")
        self.assertEqual(self.status([camera("works", "ram")], routes=["ram"]), "works")
        self.assertEqual(self.status([camera("works", "card")], routes=["ram"]), "test")

    def test_camera_run_that_does_not_work_is_never_more_than_test(self):
        for result in ("partly", "fails"):
            for route in ("usb-kit", "card", "ram"):
                with self.subTest(result=result, route=route):
                    self.assertEqual(K.status(DOC, [emulator("passes"), camera(result, route)], CARD_AND_RAM), ("test", []))

    def test_works_list_holds_only_runs_on_own_routes(self):
        card = camera("works", "card", date="2026-01-02")
        runs = [camera("works", "usb-kit"), card, camera("fails", "ram", date="2026-01-03"), camera("works", "usb-kit", date="2026-01-04")]
        self.assertEqual(K.status(DOC, runs, CARD_AND_RAM), ("works", [card]))

    def test_runs_of_another_design_or_feature_do_not_count(self):
        self.assertEqual(self.status([camera("works", "card", design="feat_v1")]), "test")
        self.assertEqual(self.status([camera("works", "card", feature="other")]), "test")
        self.assertEqual(self.status([camera("works", "card", design="feat_v1"), emulator("passes")]), "emulated")
        self.assertEqual(self.status([camera("fails", "card", design="feat_v1"), emulator("passes")]), "emulated")

    def test_a_proven_data_feature_is_works_where_it_works_on_any_route(self):
        usb = camera("works", "usb-kit")
        later = camera("works", "usb-kit", date="2026-01-02")
        self.assertEqual(K.status(DOC, [emulator("passes"), usb, later], CARD_AND_RAM, "data", PROVEN), ("works", [usb, later]))

    def test_a_data_feature_nobody_has_proven_stays_test(self):
        runs = [camera("works", "usb-kit")]
        self.assertEqual(K.status(DOC, runs, CARD_AND_RAM, "data", {}), ("test", []))
        self.assertEqual(K.status(DOC, runs, CARD_AND_RAM, "data", None), ("test", []))
        self.assertEqual(K.status(DOC, runs, CARD_AND_RAM, "data", {"other": [("MODEL-2", "2.00", "card")]}), ("test", []))

    def test_a_code_feature_is_never_works_through_another_cameras_proof(self):
        self.assertEqual(K.status(DOC, [camera("works", "usb-kit")], CARD_AND_RAM, "code", PROVEN), ("test", []))

    def test_the_proof_does_not_stand_in_for_a_run_here(self):
        """Proven elsewhere, but nothing works on this camera: emulated, test, or a run that fails stays what it is."""
        self.assertEqual(K.status(DOC, [], CARD_AND_RAM, "data", PROVEN), ("test", []))
        self.assertEqual(K.status(DOC, [emulator("passes")], CARD_AND_RAM, "data", PROVEN), ("emulated", []))
        self.assertEqual(K.status(DOC, [camera("fails", "usb-kit")], CARD_AND_RAM, "data", PROVEN), ("test", []))
        self.assertEqual(K.status(DOC, [camera("works", "usb-kit", design="feat_v1")], CARD_AND_RAM, "data", PROVEN), ("test", []))

    def test_an_own_route_run_here_wins_over_the_proof(self):
        card = camera("works", "card", date="2026-01-02")
        self.assertEqual(K.status(DOC, [camera("works", "usb-kit"), card], CARD_AND_RAM, "data", PROVEN), ("works", [card]))

    def test_proven_features_holds_own_route_runs_that_work_in_the_current_design(self):
        doc_a = {"feature": "feat", "inputs": {"design": "feat_a_v1"}}
        doc_b = {"feature": "feat", "inputs": {"design": "feat_b_v1"}}
        other = {"feature": "other", "inputs": {"design": "other_v1"}}
        rows = [("MODEL-1", "1.00", {"feat": doc_a}, [camera("works", "usb-kit", design="feat_a_v1"),
                                                      camera("fails", "card", design="feat_a_v1"),
                                                      camera("works", "ram", design="feat_a_v0")]),
                ("MODEL-2", "2.00", {"feat": doc_b, "other": other},
                 [camera("works", "card", design="feat_b_v1"), camera("works", "card", design="feat_b_v1", date="2026-01-02"),
                  camera("works", "ram", design="feat_b_v1"), camera("works", "usb-kit", design="other_v1", feature="other"),
                  emulator("passes", design="other_v1", feature="other")])]
        routes = {"feat": CARD_AND_RAM, "other": CARD_AND_RAM}
        self.assertEqual(K.proven_features(rows, routes), {"feat": [("MODEL-2", "2.00", "card"), ("MODEL-2", "2.00", "ram")]})
        self.assertEqual(K.proven_features(rows, {"feat": ["ram"], "other": ["card"]}), {"feat": [("MODEL-2", "2.00", "ram")]})

    def test_every_camera_route_has_its_words(self):
        """A new route in ROUTES needs its wording too, or the matrix could not name it."""
        self.assertEqual(set(K.ROUTE_ORDER), K.ROUTES["camera"])
        self.assertEqual(len(K.ROUTE_ORDER), len(set(K.ROUTE_ORDER)))
        self.assertEqual(set(K.ROUTE_SEEN), K.ROUTES["camera"])
        self.assertEqual(set(K.ROUTE_NAME), K.ROUTES["camera"])
        self.assertEqual(set(K.RESULT_SEEN), K.RESULTS["camera"])


class MatrixCell(unittest.TestCase):
    def cell(self, runs, routes=CARD_AND_RAM):
        return K.cell(DOC, runs, routes)

    def test_not_run_on_a_camera(self):
        self.assertEqual(self.cell([]), "test (feat_v2; not run on a camera)")
        self.assertEqual(self.cell([emulator("passes")]), "emulated (feat_v2; not run on a camera)")
        self.assertEqual(self.cell([camera("works", "card", design="feat_v1")]), "test (feat_v2; not run on a camera)")

    def test_usb_kit_only(self):
        runs = [emulator("passes"), camera("works", "usb-kit"), camera("works", "usb-kit", date="2026-01-02")]
        self.assertEqual(self.cell(runs), "works over the USB kit (feat_v2; 2 camera runs); card and RAM: not run")

    def test_one_own_route_run(self):
        self.assertEqual(self.cell([camera("works", "card")]), "works from the card (feat_v2; 1 camera run); RAM: not run")
        self.assertEqual(self.cell([camera("works", "ram")]), "works from RAM (feat_v2; 1 camera run); card: not run")

    def test_every_route_named_in_a_fixed_order(self):
        runs = [camera("works", "ram"), camera("works", "card", date="2026-01-02"), camera("works", "usb-kit", date="2026-01-03")]
        self.assertEqual(self.cell(runs), "works over the USB kit (feat_v2; 1 camera run); works from the card (1 camera run); "
                                          "works from RAM (1 camera run)")

    def test_results_that_are_not_works(self):
        self.assertEqual(self.cell([camera("fails", "card")]), "fails from the card (feat_v2; 1 camera run); RAM: not run")
        self.assertEqual(self.cell([camera("works", "usb-kit"), camera("partly", "ram", date="2026-01-02"),
                                    camera("fails", "ram", date="2026-01-03")]),
                         "works over the USB kit (feat_v2; 1 camera run); fails from RAM (latest of 2 camera runs); card: not run")
        self.assertEqual(self.cell([camera("partly", "usb-kit")]),
                         "partly works over the USB kit (feat_v2; 1 camera run); card and RAM: not run")

    def test_works_counts_only_the_runs_that_work(self):
        runs = [camera("fails", "card"), camera("works", "card", date="2026-01-02")]
        self.assertEqual(self.cell(runs), "works from the card (feat_v2; 1 camera run); RAM: not run")

    def test_only_own_routes_are_listed_as_not_run(self):
        self.assertEqual(self.cell([camera("works", "usb-kit")], routes=["card"]),
                         "works over the USB kit (feat_v2; 1 camera run); card: not run")
        self.assertEqual(self.cell([camera("works", "card")], routes=["card"]), "works from the card (feat_v2; 1 camera run)")

    def test_a_proven_data_feature_says_where_the_proof_is(self):
        runs = [camera("works", "usb-kit"), camera("works", "usb-kit", date="2026-01-02")]
        self.assertEqual(K.cell(DOC, runs, CARD_AND_RAM, "data", PROVEN),
                         "works over the USB kit (feat_v2; 2 camera runs); card and RAM: not run here; "
                         "works from the card on MODEL-2 2.00")
        self.assertEqual(K.cell(DOC, runs + [camera("fails", "ram", date="2026-01-03")], CARD_AND_RAM, "data", PROVEN),
                         "works over the USB kit (feat_v2; 2 camera runs); fails from RAM (1 camera run); card: not run here; "
                         "works from the card on MODEL-2 2.00")

    def test_the_proof_is_not_named_where_it_does_not_make_the_status(self):
        usb = [camera("works", "usb-kit")]
        self.assertEqual(K.cell(DOC, usb, CARD_AND_RAM, "code", PROVEN), self.cell(usb))
        self.assertEqual(K.cell(DOC, usb, CARD_AND_RAM, "data", {}), self.cell(usb))
        own = usb + [camera("works", "card", date="2026-01-02")]
        self.assertEqual(K.cell(DOC, own, CARD_AND_RAM, "data", PROVEN), self.cell(own))
        self.assertEqual(K.cell(DOC, [], CARD_AND_RAM, "data", PROVEN), "test (feat_v2; not run on a camera)")
        self.assertEqual(K.cell(DOC, [camera("fails", "usb-kit")], CARD_AND_RAM, "data", PROVEN), self.cell([camera("fails", "usb-kit")]))


class Evidence(unittest.TestCase):
    def evidence(self, runs, routes=CARD_AND_RAM):
        return K.evidence(DOC, runs, routes, "MODEL-1", "1.00")

    def test_none_without_a_camera_run_that_works(self):
        for runs in ([], [emulator("passes")], [camera("fails", "card")], [camera("works", "card", design="feat_v1")]):
            self.assertIsNone(self.evidence(runs))

    def test_names_who_camera_firmware_date_route_and_what_was_seen(self):
        self.assertEqual(self.evidence([camera("works", "card", date="2026-02-03", who="Kim", seen="The key opened the screen.")]),
                         "Kim, MODEL-1 1.00, 2026-02-03, from the card: The key opened the screen.")

    def test_latest_run_on_an_own_route_wins_over_a_later_usb_kit_run(self):
        runs = [camera("works", "ram", date="2026-02-01", seen="First."), camera("works", "ram", date="2026-02-02", seen="Second."),
                camera("works", "usb-kit", date="2026-02-03", seen="Third.")]
        self.assertEqual(self.evidence(runs), "A tester, MODEL-1 1.00, 2026-02-02, from RAM: Second.")

    def test_usb_kit_run_says_where_the_own_routes_stand(self):
        runs = [camera("works", "usb-kit", date="2026-02-01", seen="First."), camera("works", "usb-kit", date="2026-02-02", seen="Second.")]
        self.assertEqual(self.evidence(runs), "A tester, MODEL-1 1.00, 2026-02-02, over the USB kit: Second. Card and RAM: not run.")
        self.assertEqual(self.evidence(runs + [camera("fails", "card", date="2026-02-03")]),
                         "A tester, MODEL-1 1.00, 2026-02-02, over the USB kit: Second. Card: latest camera run fails. RAM: not run.")
        self.assertEqual(self.evidence(runs, routes=["ram"]),
                         "A tester, MODEL-1 1.00, 2026-02-02, over the USB kit: Second. RAM: not run.")

    def test_a_seen_text_without_a_full_stop_still_ends_its_sentence(self):
        self.assertEqual(self.evidence([camera("works", "usb-kit", seen="It opened")]),
                         "A tester, MODEL-1 1.00, 2026-01-01, over the USB kit: It opened. Card and RAM: not run.")

    def test_a_proven_data_feature_ends_with_where_the_proof_is(self):
        runs = [camera("works", "usb-kit", date="2026-02-02", seen="Second.")]
        self.assertEqual(K.evidence(DOC, runs, CARD_AND_RAM, "MODEL-1", "1.00", "data", PROVEN),
                         "A tester, MODEL-1 1.00, 2026-02-02, over the USB kit: Second. Card and RAM: not run here. "
                         "The same change works from the card on MODEL-2 2.00.")
        self.assertEqual(K.evidence(DOC, runs + [camera("fails", "card", date="2026-02-03")], CARD_AND_RAM, "MODEL-1", "1.00",
                                    "data", PROVEN),
                         "A tester, MODEL-1 1.00, 2026-02-02, over the USB kit: Second. Card: latest camera run fails. "
                         "RAM: not run here. The same change works from the card on MODEL-2 2.00.")

    def test_the_proof_is_left_out_for_a_code_feature_and_beside_an_own_route_run(self):
        usb = [camera("works", "usb-kit", date="2026-02-02", seen="Second.")]
        self.assertEqual(K.evidence(DOC, usb, CARD_AND_RAM, "MODEL-1", "1.00", "code", PROVEN), self.evidence(usb))
        own = usb + [camera("works", "ram", date="2026-02-03", seen="Third.")]
        self.assertEqual(K.evidence(DOC, own, CARD_AND_RAM, "MODEL-1", "1.00", "data", PROVEN),
                         "A tester, MODEL-1 1.00, 2026-02-03, from RAM: Third.")


class OnACopy(CatalogueCopy):
    """The matrix and the exported extension, from a copy of the catalogue whose run records the test writes itself."""

    def setUp(self):
        super().setUp()
        self.vd, feature_file, _ = self.sample()
        self.feature = Path(feature_file).stem
        self.model, self.firmware = self.vd.split("/")[1:]
        self.design = C.load_json(self.root / feature_file)["inputs"]["design"]
        self.routes = C.load_toml(self.root / "features" / self.feature / "feature.toml")["routes"]
        self.assertEqual(C.load_toml(self.root / "features" / self.feature / "feature.toml")["class"], "data")
        for vd in C.version_dirs():                                  # no run anywhere: each test writes the ones it is about
            self.no_runs(self.rel(vd))
        self.other = next(self.rel(vd) for vd in C.version_dirs()
                          if self.rel(vd) != self.vd and (vd / (self.feature + ".json")).is_file())

    def own_words(self):
        return " and ".join(K.ROUTE_NAME[r] for r in K.ROUTE_ORDER if r in self.routes)

    def row(self):
        rc, out, err = run("matrix")
        self.assertEqual((rc, err), (0, ""))
        rows = [line for line in out.splitlines() if line.startswith("| ") and "| %s | %s |" % (self.model, self.firmware) in line]
        self.assertEqual(len(rows), 1, out)
        return rows[0]

    def target(self):
        """The camera's entry in the exported extension's manifest, after checking every entry against what alext accepts."""
        out_dir = self.repo / "out"
        rc, out, err = run("extensions", "--out", out_dir, "--id-prefix", "check")
        self.assertEqual((rc, err), (0, ""))
        manifest = C.load_json(out_dir / ("check." + self.feature) / "extension.json")
        self.assertEqual(manifest["routes"], self.routes)
        for t in manifest["targets"]:
            self.assertLessEqual(set(t), {"model", "firmware", "file", "status", "evidence"})
            self.assertIn(t["status"], ("test", "emulated", "works"))
            if t["status"] == "works":                                   # alext: E_STATUS without 20 to 1000 characters of evidence
                self.assertTrue(20 <= len(t["evidence"]) <= 1000)
            self.assertTrue((out_dir / ("check." + self.feature) / t["file"]).is_file())
        mine = [t for t in manifest["targets"] if (t["model"], t["firmware"]) == (self.model, self.firmware)]
        self.assertEqual(len(mine), 1)
        return mine[0]

    def test_nothing_run(self):
        self.assert_clean()
        self.assertIn("| test (%s; not run on a camera) |" % self.design, self.row())
        self.assertEqual(self.target(), {"model": self.model, "firmware": self.firmware,
                                         "file": "targets/%s_%s.json" % (self.model, self.firmware), "status": "test"})

    def test_emulator_only(self):
        self.run_record(self.vd, self.feature, "emulator", "passes")
        self.assert_clean()
        self.assertIn("| emulated (%s; not run on a camera) |" % self.design, self.row())
        t = self.target()
        self.assertEqual(t["status"], "emulated")
        self.assertNotIn("evidence", t)

    def usb_kit_runs_here(self):
        self.run_record(self.vd, self.feature, "emulator", "passes")
        self.run_record(self.vd, self.feature, "camera", "works", "usb-kit", date="2026-01-03")
        self.run_record(self.vd, self.feature, "camera", "works", "usb-kit", date="2026-01-04")

    def test_usb_kit_runs_do_not_make_the_extension_works_while_no_camera_has_shown_an_own_route(self):
        self.usb_kit_runs_here()
        self.run_record(self.other, self.feature, "camera", "works", "usb-kit", date="2026-01-05")
        self.assert_clean()
        self.assertIn("| works over the USB kit (%s; 2 camera runs); %s: not run |" % (self.design, self.own_words()), self.row())
        t = self.target()
        self.assertEqual(t["status"], "test")
        self.assertIn(", 2026-01-04, over the USB kit: ", t["evidence"])
        self.assertTrue(t["evidence"].endswith(": not run."), t["evidence"])

    def test_a_data_feature_proven_on_another_camera_is_works_where_it_works_over_the_usb_kit(self):
        self.usb_kit_runs_here()
        route = self.routes[0]
        self.run_record(self.other, self.feature, "camera", "works", route, date="2026-01-05")
        self.assert_clean()
        model, firmware = self.other.split("/")[1:]
        proved = "works %s on %s %s" % (K.ROUTE_SEEN[route], model, firmware)
        self.assertIn("| works over the USB kit (%s; 2 camera runs); %s: not run here; %s |" % (self.design, self.own_words(), proved),
                      self.row())
        t = self.target()
        self.assertEqual(t["status"], "works")
        self.assertIn(", 2026-01-04, over the USB kit: ", t["evidence"])
        self.assertTrue(t["evidence"].endswith(": not run here. The same change %s." % proved), t["evidence"])

    def test_a_code_feature_proven_on_another_camera_stays_test_here(self):
        self.usb_kit_runs_here()
        self.run_record(self.other, self.feature, "camera", "works", self.routes[0], date="2026-01-05")
        self.set_value("features/%s/feature.toml" % self.feature, None, "class", "code")
        self.assert_clean()
        self.assertIn("| works over the USB kit (%s; 2 camera runs); %s: not run |" % (self.design, self.own_words()), self.row())
        t = self.target()
        self.assertEqual(t["status"], "test")
        self.assertTrue(t["evidence"].endswith(": not run."), t["evidence"])

    def test_a_proof_of_an_older_design_proves_nothing(self):
        self.usb_kit_runs_here()
        older = C.load_json(self.root / self.other / (self.feature + ".json"))["inputs"]["design"] + "_older"
        self.run_record(self.other, self.feature, "camera", "works", self.routes[0], date="2026-01-05", design=older)
        self.assert_clean()
        self.assertEqual(self.target()["status"], "test")

    def test_a_run_on_an_own_route_makes_it_works(self):
        route = self.routes[0]
        self.run_record(self.vd, self.feature, "camera", "works", "usb-kit", date="2026-01-03")
        self.run_record(self.vd, self.feature, "camera", "works", route, date="2026-01-04", who="Kim (own camera)")
        self.run_record(self.vd, self.feature, "camera", "works", "usb-kit", date="2026-01-05")
        self.assert_clean()
        self.assertIn("works %s (1 camera run)" % K.ROUTE_SEEN[route], self.row())
        t = self.target()
        self.assertEqual(t["status"], "works")
        self.assertTrue(t["evidence"].startswith("Kim (own camera), %s %s, 2026-01-04, %s: " % (self.model, self.firmware,
                                                                                                  K.ROUTE_SEEN[route])), t["evidence"])

    def test_a_run_of_an_older_design_does_not_count(self):
        self.run_record(self.vd, self.feature, "camera", "works", self.routes[0], design=self.design + "_older")
        self.assert_clean()
        self.assertEqual(self.target()["status"], "test")

    def test_matrix_has_a_row_for_every_firmware_folder_and_is_written_with_lf(self):
        rc, out, _ = run("matrix", "--out", self.repo / "matrix.md")
        self.assertEqual(rc, 0)
        text = read(self.repo / "matrix.md")
        self.assertNotIn("\r", text)
        self.assertTrue(text.endswith("\n"))
        table = [line for line in text.splitlines() if line.startswith("| ")]
        self.assertEqual(len(table), 1 + len(C.version_dirs()))
        self.assertIn("A camera result is for the route it names", text)

    def test_matrix_and_extensions_refuse_a_catalogue_with_problems(self):
        self.set_value(self.vd + "/firmware.toml", "credit", "by", "Someone else")
        for cmd in (["matrix"], ["extensions", "--out", self.repo / "out"]):
            rc, out, err = run(*cmd)
            self.assertEqual((rc, out), (1, ""))
            self.assertIn("catalogue check has problems", err)
        self.assertFalse((self.repo / "out").exists())


if __name__ == "__main__":
    unittest.main()
