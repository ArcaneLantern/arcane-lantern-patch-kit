# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Maximapple
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

"""The card speed feature's camera files and its page (standard library only, no firmware file).

The card's records: guards, one routine, and last the one call of Sony's that leads to it. The page: its caution, and its table of places, held to the camera
files. What the routine does is another matter: src/emu_cardspeed.py runs it with Sony's own code from both files."""

import json
import re
import struct
import tomllib
import unittest
from pathlib import Path

CATALOGUE = Path(__file__).resolve().parents[1]
FEATURE = CATALOGUE / "features" / "cardspeed-off"
PLACES = tomllib.loads((FEATURE / "src" / "places.toml").read_text(encoding="utf-8"))
PAGE = (FEATURE / "README.md").read_text(encoding="utf-8")
TEXTS = ("_ZN9RateCheck23GetMediaTransferRateInhEcN3mpr13movieRecParamERbRNS0_6InhBitE",             # the three functions it looks up in the recorder
         "_ZN3mpr26GetMovieRecStatusForUpdateEPNS_25getMovieRecStatusOutParamE", "_ZN3mpr17SetMovieRecStatusERKNS_25getMovieRecStatusOutParamEb",
         "/proc/self/mem")                                                                          # and the way it writes there
STATE_BYTES = 8


def target(name):
    return json.loads((CATALOGUE / "cameras" / name / "cardspeed-off.json").read_text(encoding="utf-8"))["target"]


def call(at, to):
    """The instruction at `at` that calls `to`."""
    return struct.pack("<I", 0x94000000 | (to - at) // 4 & 0x3FFFFFF)


def span(op):
    """The bytes a record looks at or changes."""
    at = int(op["addr"], 16)
    return at, at + (len(op.get("new", op.get("bytes", ""))) // 2 if op["op"] in ("write", "guard") else 8)


class CardSpeedOff(unittest.TestCase):
    def cards(self):
        """-> the camera, its places, the guards, the pieces of the routine, the word of Sony's"""
        for name, places in PLACES.items():
            t = target(name)
            self.assertEqual((t["allocs"], [(m["name"], m["kind"]) for m in t["modules"]]), ([], [(places["design"], "app-code")]), name)
            ops = t["modules"][0]["ops"]
            first = [op["op"] for op in ops].index("write")
            self.assertEqual({op["op"] for op in ops[:first]}, {"guard"}, name)
            self.assertEqual({op["op"] for op in ops[first:]}, {"write"}, "%s: a guard after a write" % name)
            self.assertTrue(all((op["space"], op["file"]) == ("app", "appFw.so") for op in ops), name)
            yield name, places, ops[:first], ops[first:-1], ops[-1]

    def routine(self, name, pieces):
        at = start = int(pieces[0]["addr"], 16)
        for op in pieces:
            self.assertEqual(int(op["addr"], 16), at, "%s: a hole in the routine" % name)
            at = span(op)[1]
        return start, b"".join(bytes.fromhex(op["new"]) for op in pieces)

    def test_the_cameras(self):
        have = {p.parent.parent.name + "/" + p.parent.name for p in (CATALOGUE / "cameras").glob("*/*/cardspeed-off.json")}
        self.assertEqual(have, set(PLACES))

    def test_the_word_that_leads_to_the_routine_is_a_call_and_comes_last(self):
        for name, places, _, _, last in self.cards():
            at = int(last["addr"], 16)
            self.assertEqual(at, places["call"], name)
            self.assertEqual(bytes.fromhex(last["old"]), call(at, places["rules"]), name)
            self.assertEqual(bytes.fromhex(last["new"]), call(at, places["room"][0]), name)

    def test_the_routine_stays_in_its_room(self):
        for name, places, _, pieces, _ in self.cards():
            start, code = self.routine(name, pieces)
            self.assertEqual(start, places["room"][0], name)
            self.assertLessEqual(start + len(code), places["room"][1], name)
            for text in TEXTS:
                self.assertEqual(code.count(text.encode() + b"\0"), 1, "%s: %s" % (name, text))

    def test_every_function_of_sonys_it_uses_is_guarded(self):
        for name, places, guards, _, _ in self.cards():
            guarded = dict(map(span, guards))
            uses = [places[k] for k in ("event", "rules", "model", "ask", "dlsym")] + [places[k][0] for k in ("cause1", "cause2", "mode") if k in places]
            self.assertEqual(set(guarded), {0, *uses}, name)
            self.assertEqual(guarded[places["event"]], places["call"], "%s: the way to the changed word" % name)

    def test_nothing_else_on_the_card_uses_its_room_or_its_state(self):
        for name, places, guards, pieces, last in self.cards():
            state = places["state"], places["state"] + STATE_BYTES
            for op in (*guards, *pieces, last):                                             # the loader looks at every record again later: none may be on what the routine changes
                self.assertTrue(span(op)[1] <= state[0] or span(op)[0] >= state[1], "%s: a record on the state" % name)
            for path in (CATALOGUE / "cameras" / name).glob("*.json"):
                if path.name == "cardspeed-off.json":
                    continue
                for module in json.loads(path.read_text(encoding="utf-8")).get("target", {}).get("modules", ()):
                    for op in module["ops"]:
                        if op.get("space") == "app" and op.get("file") == "appFw.so":
                            for lo, hi in (places["room"], state):
                                self.assertTrue(span(op)[1] <= lo or span(op)[0] >= hi, "%s: %s uses %s" % (name, path.name, op["addr"]))

    def test_the_caution_comes_first(self):
        summary = tomllib.loads((FEATURE / "feature.toml").read_text(encoding="utf-8"))["summary"]
        for words in ("At your own risk", "too slow", "pictures can be lost", "recording stops"):
            self.assertIn(words, summary)
        first = next(line for line in PAGE.splitlines() if line and not line.startswith(("#", "Copyright")))
        self.assertTrue(first.startswith("**%s**" % summary), first)

    def test_the_page_names_the_right_places(self):
        rows = re.findall(r"(?m)^\| [^|]+ \| `(0x[0-9a-f]+)`, (\d+) bytes \| `(0x[0-9a-f]+)` \| `(0x[0-9a-f]+)` \| `0x[0-9a-f]+`, `0x[0-9a-f]+` \|$", PAGE)
        have = []
        for name, places, _, pieces, _ in self.cards():
            start, code = self.routine(name, pieces)
            have.append((start, len(code), places["state"], places["call"]))
        self.assertEqual(sorted((int(a, 16), int(n), int(s, 16), int(c, 16)) for a, n, s, c in rows), sorted(have))


if __name__ == "__main__":
    unittest.main()
