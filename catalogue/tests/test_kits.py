# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

"""catalogue.py kits and tools/kits.py: the public kits' design files beside the catalogue (read only). Each shape of design file
gives the places it names; a guard is not a write; a card can carry a design only within the loader's reach on that body (appFw.so
and the slots; coprocessor writes inside that body's windows for the design; av-cam guards only; no other library); the
catalogue's module of the same name is compared byte for byte; a design made for another firmware is left out. The kits here are
made up in a temporary folder; the catalogue is a copy.

    python -m unittest discover -s catalogue/tests
"""

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from support import C, CatalogueCopy, run, write  # noqa: E402
import kits as KT  # noqa: E402


def patch(binary, va, old, new):
    return {"binary": binary, "kind": "S", "file_off": hex(va), "va": hex(va), "old": old, "new": new, "code": False, "note": ""}


class Shapes(unittest.TestCase):
    def test_each_shape_gives_its_places(self):
        d = {"patches": [patch("appFw.so", 0x10, "00", "01"), patch("libmpr.so", 0x20, "0000", "0100"), patch("av-cam.bin", 0x30, "aa", "aa")]}
        self.assertEqual(KT.places(d), [("app", 0x10, "00", "01"), ("libmpr.so", 0x20, "0000", "0100"), ("avcam", 0x30, "aa", "aa")])
        # `where: file` is the coprocessor's program, named by the artifact or not
        self.assertEqual(KT.places({"artifact": "cpapp-b.bin", "patches": [{"addr": "0x40", "old": "01", "new": "02", "where": "file"}]})[0][0], "cpapp")
        self.assertEqual(KT.places({"patches": [{"addr": "0x40", "old": "01", "new": "02", "where": "file"}]})[0][0], "cpapp")
        # coprocessor RAM words, and places in a named library
        self.assertEqual(KT.places({"sites": [{"ram_address": "0x2582324", "old": "00000000", "new": "01000000"}]}),
                         [("cp", 0x2582324, "00000000", "01000000")])
        self.assertEqual(KT.places({"library": "appFw.so", "sites": [{"va": "0x100", "stock": "1f", "new": "2f"}]}),
                         [("app", 0x100, "1f", "2f")])
        # a design that names its one file only by SHA-256
        self.assertEqual(KT.places({"artifact_sha256": {"libmpr.so": "x"}, "sites": [{"off": "0x67000", "old": "01", "new": "fd"}]}),
                         [("libmpr.so", 0x67000, "01", "fd")])
        # other shapes: the av-cam image, the coprocessor's program, and files named by their SHA-256
        self.assertEqual({p[0] for p in KT.places({"avcam_phys": "0x1", "code_sites": [{}], "data_sites": [{}]})}, {"avcam"})
        self.assertEqual(KT.places({"cpapp_base": "0x108000"}), [("cpapp", None, None, None)])
        self.assertEqual(KT.places({"library": "appFw.so", "artifact_sha256": {"appFw.so": "x", "libObj.so": "y"}, "shoe_sites": [{}]}),
                         [("libObj.so", None, None, None)])
        self.assertEqual(KT.places({"library": "appFw.so", "artifact_sha256": {"appFw.so": "x"},
                                    "lm_sites": [{"file_off": "0x10", "old": "01", "new": "00"}]}), [("app", 0x10, "01", "00")])
        self.assertEqual(KT.places({"title": "nothing to read"}), [("unknown", None, None, None)])

    def test_a_guard_is_not_a_write(self):
        pl = [("app", 0x10, "00", "01"), ("avcam", 0x30, "aa", "AA"), ("cp", None, None, None)]
        self.assertEqual(KT.writes(pl), [("app", 0x10, "00", "01"), ("cp", None, None, None)])
        self.assertEqual(KT.describe(pl), "appFw.so 1, coprocessor RAM 1")
        self.assertEqual(KT.describe([("avcam", 0x30, "aa", "aa")]), "guards only")


class Card(unittest.TestCase):
    def test_what_a_card_can_carry(self):
        ok = lambda pl, w=(): KT.card_answer("d_v1", pl, list(w))[0]  # noqa: E731
        self.assertTrue(ok([("app", 0x10, "00", "01"), ("avcam", 0x30, "aa", "aa")]))
        self.assertFalse(ok([("libmpr.so", 0x20, "00", "01")]))
        self.assertFalse(ok([("libObj.so", 0x20, "00", "00")]), "a guard in another library is out of a card's reach too")
        self.assertFalse(ok([("avcam", 0x30, "aa", "ab")]))
        self.assertFalse(ok([("cpapp", 0x30, "aa", "ab")]))
        self.assertFalse(ok([("unknown", None, None, None)]))
        word = [("cp", 0x1000, "00000000", "01000000")]
        self.assertFalse(ok(word), "no window read for the body")
        self.assertFalse(ok(word, [{"lo": "0x1000", "hi": "0x1040", "for": "other_v1: a word"}]), "a window for another design")
        self.assertTrue(ok(word, [{"lo": "0x1000", "hi": "0x1040", "for": "d_v1: the word"}]))
        self.assertFalse(ok(word, [{"lo": "0x1040", "hi": "0x1080", "for": "d_v1: the word"}]), "outside the design's window")
        self.assertEqual(KT.card_answer("d_v1", [("app", 1, "00", "00")], [])[1], "guards only")

    def test_compare_bytes(self):
        mine = {"app": {0x10: 1, 0x11: 2}, "cp": {}}
        same = {"patches": [patch("appFw.so", 0x10, "0000", "0102")]}
        self.assertEqual(KT.compare(same, mine), "same (appFw.so 2 B)")
        self.assertEqual(KT.compare({"patches": [patch("appFw.so", 0x10, "0000", "0103")]}, mine), "DIFFERS: appFw.so: 1 byte(s) differ")
        self.assertEqual(KT.compare({"patches": [patch("appFw.so", 0x10, "00", "01")]}, mine), "DIFFERS: appFw.so: 1 only in the catalogue")
        cp = {"sites": [{"ram_address": "0x40", "old": "00000000", "new": "01000000"}]}
        self.assertEqual(KT.compare(cp, {"app": {}, "cp": {0x40: 1, 0x41: 0, 0x42: 0, 0x43: 0}}), "same (coprocessor RAM 4 B)")
        self.assertTrue(KT.compare(cp, {"app": {}, "cp": {}}).startswith("DIFFERS: coprocessor RAM: 4 only in the kit"))

    def test_which_firmware(self):
        fw = {"extracted_as": "x_101", "files": {"appFw.so": {"sha256": "aa"}}}
        self.assertTrue(KT.for_firmware({"artifact_sha256": {"appFw.so": "aa"}, "build": "other"}, fw))
        self.assertFalse(KT.for_firmware({"artifact_sha256": {"appFw.so": "bb"}}, fw))
        self.assertTrue(KT.for_firmware({"build": "x_101"}, fw))
        self.assertFalse(KT.for_firmware({"build": "x_202"}, fw))
        self.assertIsNone(KT.for_firmware({"design": "d_v1"}, fw))


class Report(CatalogueCopy):
    def body(self):
        """A body with a feature file and a kit (model, firmware, kit name, the first module's appFw.so writes)."""
        for vd in C.version_dirs():
            for f in sorted(vd.glob("*.json")):
                if f.name == C.PLATFORM:
                    continue
                mod = C.load_json(f)["target"]["modules"][0]
                w = [o for o in mod["ops"] if o["op"] == "write" and o.get("file") == "appFw.so"]
                kit = C.load_toml(vd.parent / "camera.toml").get("kit")
                if w and kit:
                    return vd, kit, mod["name"], w
        self.skipTest("no feature file with appFw.so writes")

    def kits(self, kit, designs):
        root = Path(tempfile.mkdtemp(dir=self.repo))
        for name, d in designs.items():
            write(root / kit / KT.DESIGNS / (name + ".json"), d if isinstance(d, str) else json.dumps(d))
        return root

    def report(self, root, model):
        rc, text, err = run("kits", "--kits-root", root, "--camera", model)
        self.assertEqual(rc, 0, err)
        return text

    def test_the_report(self):
        vd, kit, name, w = self.body()
        fw = C.load_toml(vd / "firmware.toml")
        same = {"design": name, "build": fw["extracted_as"],
                "patches": [patch("appFw.so", int(o["addr"], 16), bytes(x ^ 0xFF for x in bytes.fromhex(o["new"])).hex(), o["new"]) for o in w]}
        changed = json.loads(json.dumps(same))
        changed["design"] = name
        changed["patches"][0]["new"] = "%02x" % (int(changed["patches"][0]["new"][:2], 16) ^ 1) + changed["patches"][0]["new"][2:]
        other = {"design": "elsewhere_v1", "build": "not_" + fw["extracted_as"], "patches": [patch("appFw.so", 0x10, "00", "01")]}
        mpr = {"design": "rec_v1", "build": fw["extracted_as"], "patches": [patch("libmpr.so", 0x10, "00", "01")]}
        text = self.report(self.kits(kit, {name: same, "rec_v1": mpr, "elsewhere_v1": other, "broken": "{"}), vd.parent.name)
        row = lambda d: next(ln for ln in text.splitlines() if ln.startswith("| %s " % d))  # noqa: E731
        self.assertIn(": same (appFw.so", row(name))
        self.assertIn("yes: appFw.so only", row(name))
        self.assertIn("no: writes libmpr.so", row("rec_v1"))
        self.assertIn("not in it", row("rec_v1"))
        self.assertIn("does not read as JSON", row("broken"))
        self.assertNotIn("elsewhere_v1", text, "a design made for another firmware is left out")
        self.assertIn("2 design(s): 1 in the catalogue (1 with the same bytes); of the others, 0 a card could carry here and 1 it cannot.", text)
        text = self.report(self.kits(kit, {name: changed}), vd.parent.name)
        self.assertIn("DIFFERS: appFw.so: 1 byte(s) differ", row(name))
        # the same report every time; nothing written without --out
        self.assertEqual(text, self.report(self.kits(kit, {name: changed}), vd.parent.name))

    def test_a_missing_kit_and_a_kit_without_designs(self):
        vd, kit, _, _ = self.body()
        root = Path(tempfile.mkdtemp(dir=self.repo))
        self.assertIn("The kit is not under the kits folder given.", self.report(root, vd.parent.name))
        (root / kit).mkdir()
        self.assertIn("The kit has no designs folder.", self.report(root, vd.parent.name))

    def test_refusals(self):
        rc, _, err = run("kits", "--kits-root", self.repo / "no such folder")
        self.assertEqual(rc, 1)
        self.assertIn("is not a folder", err)
        rc, _, err = run("kits", "--kits-root", self.repo, "--camera", "ILCE-0000")
        self.assertEqual(rc, 1)
        self.assertIn("no such camera", err)


if __name__ == "__main__":
    unittest.main()
