# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

"""catalogue.py sites: the app's site map carries every guard and write of every feature file, labels each place from the
recipe's own inputs, measures it from the module's first write, and says what the matrix says.

    python -m unittest discover -s catalogue/tests
"""

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from support import C, K, CatalogueCopy, run  # noqa: E402


class InputPlaces(unittest.TestCase):
    def test_addresses_get_their_input_names(self):
        places = K.input_places({"design": "x_v1", "item": "0x10", "table": {"addr": "0x20", "tabs": 6}, "events": ["0x30", "0x31"],
                                 "count": 13, "note": "0x40 in a sentence"})
        self.assertEqual(places, {0x10: "item", 0x20: "table.addr", 0x30: "events[0]", 0x31: "events[1]"})

    def test_the_first_name_wins(self):
        self.assertEqual(K.input_places({"a": "0x10", "b": "0x10"}), {0x10: "a"})


class ModuleSites(unittest.TestCase):
    MODULE = {"name": "m_v1", "kind": "patchset", "ops": [
        {"op": "guard", "space": "app", "file": "appFw.so", "addr": "0x0", "bytes": "7f454c46"},
        {"op": "guard", "space": "app", "file": "appFw.so", "addr": "0x100", "bytes": "06000000"},
        {"op": "guard", "space": "app", "file": "appFw.so", "addr": "0x200", "bytes": "8a05"},
        {"op": "write", "space": "app", "file": "appFw.so", "addr": "0x214", "old": "00", "new": "01"},
        {"op": "write", "space": "app", "file": "appFw.so", "addr": "0x219", "old": "00", "new": "01"}]}

    def test_labels_offsets_and_bytes(self):
        m = K.module_sites(self.MODULE, {0x200: "item"})
        self.assertEqual(m["anchor"], "0x214")
        self.assertEqual([(o["label"], o["off"]) for o in m["ops"]],
                         [("file header", -0x214), ("guard 2", -0x114), ("item", -0x14), ("write 1", 0), ("write 2", 5)])
        self.assertEqual(m["ops"][1]["bytes"], "06000000")
        named = K.module_sites(self.MODULE, {0x200: "item"}, named=True)
        self.assertEqual([o["label"] for o in named["ops"]][:2], ["%s · file header" % self.MODULE["name"], "%s · guard 2" % self.MODULE["name"]])
        self.assertEqual((m["ops"][3]["old"], m["ops"][3]["new"]), ("00", "01"))
        self.assertNotIn("space", m["ops"][0])


class SitesFromTheCatalogue(CatalogueCopy):
    def sites(self):
        out = Path(tempfile.mkdtemp(dir=self.repo)) / "sites.json"
        rc, text, err = run("sites", "--out", out)
        self.assertEqual(rc, 0, err)
        return out, json.loads(out.read_text(encoding="utf-8"))

    def test_every_op_of_every_feature_file_is_there_in_order(self):
        _, data = self.sites()
        self.assertEqual(data["format"], "alsites/1")
        self.assertEqual(data["credit"], C.CREDIT)
        n = 0
        for cam in data["cameras"]:
            vd = self.root / "cameras" / cam["model"] / cam["firmware"]
            for name, f in cam["features"].items():
                doc = C.load_json(vd / ("%s.json" % name))
                # Every guard and write in the camera's own files, in order; records in the coprocessor's RAM, the av-cam image
                # or the loader's slots are no place in a file, and the map leaves them out.
                want = [(o["op"], o["file"], o["addr"]) for m in doc["target"]["modules"] for o in m["ops"]
                        if o["op"] in ("guard", "write") and o.get("file")]
                have = [(o["op"], o["file"], o["addr"]) for m in f["modules"] for o in m["ops"]]
                self.assertEqual(have, want, "%s %s %s" % (cam["model"], cam["firmware"], name))
                places = K.input_places({k: v for k, v in doc["inputs"].items() if k not in ("modules", "allocs")})
                for m in f["modules"]:
                    anchor = int(m["anchor"], 16)
                    for o in m["ops"]:
                        self.assertEqual(o["off"], int(o["addr"], 16) - anchor)
                        if int(o["addr"], 16) in places and not (o["op"] == "guard" and o["addr"] == "0x0") and len(f["modules"]) == 1:
                            self.assertEqual(o["label"], places[int(o["addr"], 16)])
                    # Every place of a feature has a label of its own, however many modules it has.
                    labels = [o["label"] for m in f["modules"] for o in m["ops"]]
                    self.assertEqual(len(labels), len(set(labels)), "%s %s %s" % (cam["model"], cam["firmware"], name))
                n += 1
        self.assertGreater(n, 0)

    def test_file_sizes_come_from_firmware_toml(self):
        _, data = self.sites()
        for cam in data["cameras"]:
            fw = C.load_toml(self.root / "cameras" / cam["model"] / cam["firmware"] / "firmware.toml")
            self.assertEqual(cam["files"], {k: v["size"] for k, v in fw["files"].items()})

    def test_the_result_text_is_the_matrixs(self):
        _, data = self.sites()
        rc, matrix, _ = run("matrix")
        self.assertEqual(rc, 0)
        for cam in data["cameras"]:
            for f in cam["features"].values():
                self.assertIn("| %s |" % f["result"], matrix)

    def test_same_bytes_every_time(self):
        first, _ = self.sites()
        second, _ = self.sites()
        self.assertEqual(first.read_bytes(), second.read_bytes())
        self.assertNotIn(b"\r", first.read_bytes())

    def test_refused_while_check_has_problems(self):
        _, feature_file, _ = self.sample()
        self.edit_json(feature_file, lambda d: d["target"]["modules"][0]["ops"][-1].__setitem__("new", "02"))
        out = self.repo / "sites.json"
        rc, _, err = run("sites", "--out", out)
        self.assertEqual(rc, 1)
        self.assertIn("check has problems", err)
        self.assertFalse(out.exists())


class Badge(unittest.TestCase):
    """The map's badge is the status itself (test_status.py holds the rules): one word for the same runs everywhere."""
    DOC = {"feature": "feat", "inputs": {"design": "feat_v2"}}
    ROUTES = ["card", "ram"]
    PROVEN = {"feat": [("MODEL-2", "2.00", "card")]}

    def rec(self, on, result, route=None, design="feat_v2"):
        return {"feature": "feat", "design": design, "on": on, "route": route, "result": result}

    def test_works_on_an_own_route_is_works(self):
        self.assertEqual(K.badge(self.DOC, [self.rec("camera", "works", "card")], self.ROUTES), "works")

    def test_works_over_the_usb_kit_is_works_only_for_a_proven_data_feature(self):
        runs = [self.rec("camera", "works", "usb-kit")]
        self.assertEqual(K.badge(self.DOC, runs, self.ROUTES), "test")
        self.assertEqual(K.badge(self.DOC, runs, self.ROUTES, "code", self.PROVEN), "test")
        self.assertEqual(K.badge(self.DOC, runs, self.ROUTES, "data", {}), "test")
        self.assertEqual(K.badge(self.DOC, runs, self.ROUTES, "data", self.PROVEN), "works")

    def test_an_old_designs_run_does_not_count(self):
        self.assertEqual(K.badge(self.DOC, [self.rec("camera", "works", "card", design="feat_v1")], self.ROUTES), "test")

    def test_emulator_only_is_emulated(self):
        self.assertEqual(K.badge(self.DOC, [self.rec("emulator", "passes")], self.ROUTES), "emulated")

    def test_ran_without_working_is_test(self):
        self.assertEqual(K.badge(self.DOC, [self.rec("emulator", "passes"), self.rec("camera", "fails", "card")], self.ROUTES), "test")

    def test_the_badge_and_the_extension_status_are_one_word(self):
        """In the made map too: a data feature and a code feature, proven or not."""
        for klass in ("data", "code"):
            for proven in ({}, self.PROVEN):
                for runs in ([], [self.rec("emulator", "passes")], [self.rec("camera", "works", "usb-kit")],
                             [self.rec("camera", "works", "ram")], [self.rec("camera", "partly", "card")]):
                    self.assertEqual(K.badge(self.DOC, runs, self.ROUTES, klass, proven),
                                     K.status(self.DOC, runs, self.ROUTES, klass, proven)[0])


if __name__ == "__main__":
    unittest.main()
