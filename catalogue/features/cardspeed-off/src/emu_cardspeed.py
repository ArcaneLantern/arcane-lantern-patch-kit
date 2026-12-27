# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
"""emu_cardspeed.py: the card speed feature, run on the computer inside the camera's own application and its own recorder.

    python -B emu_cardspeed.py MODEL/FIRMWARE --firmware DIR [--inputs inputs.json] [--only GROUP ...] [--leave-out K/N | OFFSET,...]

What runs is appFw.so and libmpr.so as the camera loads them, linked to each other (emu_process.py), with the feature's records on appFw.so: those of the
camera's file in the catalogue, or --inputs. They must be what the source gives. Sony's own are:
in the recorder, the registration of a card, the update of what is kept about the cards, the speed check, the question from the application, and the start of
a recording up to the point where a slot has been found; in the application, the question whether the cards will do for the settings, with every setting by
Sony's name for it, and where the answer is kept. Not the camera's own: the card itself (its speed, file system, room, and how many files still fit), what
comes after the slot is found, messages to other threads, trace lines, and what the program does about a setting that has changed: which ones, is noted.

Three programs get the same cards and settings: the camera as it is; version 1 of this feature, which changed only how the application reads the recorder's
answer; and this version. What they leave behind is compared word for word, in the memory of both files and in what they have been given. The measure is always
the camera as it is: with this version, a card that is too slow must leave exactly what a fast one leaves there. How fast is fast enough is Sony's own limit,
found here by asking the check.

The groups:
  records   an event between any two of the records: nothing of ours runs yet
  settings  every movie and S&Q setting the camera has, with and without a proxy, just too slow and just fast enough: the camera as it is refuses, version 1
            finds no slot at the start of a recording, this version finds one; right after a switch-on, and when the card comes later
  cards     no card, full, locked, no free names, FAT32, taken out, one or two cards, both at once, one after the other: as in the camera as it is
  guards    another check, one bit in any word of it; a name that is missing; a write that fails or does nothing: all is as before
  later     the events after the first; moments when Sony's question is not answered; an event inside the first; another program's number in our word
  kit       the check is taken out already, by a USB kit

--leave-out K/N leaves out one instruction of the routine at a time (every N-th, beginning with K; or those at these offsets, in hex) and lists the ones no
check has noticed.
Needs zig (the ziglang package), unicorn, capstone and pyelftools. All groups take about a minute for a camera.
"""
import argparse
import bisect
import functools
import itertools
import json
import re
import struct
import sys
import time
from pathlib import Path
from typing import NamedTuple

import unicorn as U

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build_cardspeed as B  # noqa: E402
from emu_process import APP, LIB, MASK, PAGE, PC, SP, STACK, STOP, X, ZERO, Process, Wrong, need  # noqa: E402

LOAD, LOADED, UNLOAD = "_ZN3mpr5_LoadEPv", "_ZN3mpr23SetMovieRecStatusInLoadEjbb", "_ZN3mpr7_UnloadEPv"
REGISTER, CARDS = "_ZN3mpr8msidconv3SetEjcPKcS2_", "_ZN3mpr10g_msidconvE"
BEGIN = "_ZN3mpr15IntegStatusInitEPKj", "_ZN3mpr17InitMovieRecParamEv", "_ZN3mpr16GetMovieRecParamEPNS_13movieRecParamE"
ASKED = "_ZN3mpr17GetMovieRecStatusENS_24getMovieRecStatusInParamEPNS_25getMovieRecStatusOutParamE"
SETTINGS, BOARD = "_ZN3mpr16SetMovieRecParamERKNS_13movieRecParamE", "_ZN3mpr13gp_paramBoardE"
TELL = "_ZN3mpr13SetIssueEventENS_5EVTIDEPvm"
OTHER_CARD = "_ZN3mpr36EnqueueExecEventMovieRecMediaChangedERNS_12MovieRecInfoEjjj"
RECORD, RECORDING = "_ZN3mpr8RecStartERKNS_15recStartInParamE", "_ZN3mpr14s_movieRecInfoE"
SLOT_FOUND = "_ZN3mpr22GetFilePathAndClipUmidERNS_13movieRecParamEPjjhPNS_15RecSequenceInfoEbb"
FILES_LEFT, NAMES_LEFT = "_ZN4sidb9GetRemainEjNS_11ContentTypeEPjb", "_ZN10XavcsNamer9GetRemainEPKcbPtN3mpr10NamingModeE"
CAUSE = "movie_recording_inhibit_cause_by_system_and_media_rate_slot1"
WRITING = "movie_recording_during_media_writing_inhibit_by_system_and_media_rate_slot1"
SOUND = "_ZN11MovieRemain15GetAudioBitrateEN3mpr14AudioParamCombEN9DefStruct12AudioChannelE"

KEPT = 0x88                                                                 # what the recorder keeps about the cards
INHIBIT = 17, 20, 24, 28, 32                                                # the words of it that say why not: for both cards together, and for each slot
MARKS = 0xF800
EXFAT, FAT32 = 4, 3
NOT_YET, LEFT_ALONE, TAKEN_OUT = 0, 1, 0x32435343                           # as in cardspeed.c
MEDIA = (0x11, 0x12)                                                        # the cards' numbers
FAST = 1 << 20
CHANGED = 0x1004                                                            # the recorder's word to the application for "something is different"
RULED = 0x5255                                                              # what our stand-in for Sony's rules gives back
NOP = struct.pack("<I", B.NOP)


class Refused(Exception):
    """Sony's program would stop here: the camera has no such setting."""


class Files(Exception):
    """The recorder begins to look at the files on a card."""


class Card(NamedTuple):
    speed: int
    system: int = EXFAT
    clusters: int = 0x1000000
    files: int = 500
    names: int = 9000
    locked: bool = False
    other: bool = False                                                     # the third thing the recorder is told when a card comes


class Movie(NamedTuple):
    name: str
    words: tuple                                                            # ((Sony's name of the setting, number), ...)
    param: bytes                                                            # the recorder's settings
    slowest: int                                                            # the application's answer with the slowest card there is
    fastest: int                                                            # and with the fastest: 0, or 1 for settings the camera does not record with
    limit: int                                                              # the lowest speed that is fast enough


class Left(NamedTuple):
    """What a day leaves behind."""
    kept: tuple
    answers: tuple
    memory: dict
    told: list                                                              # what the recorder has told the application: [(number, data), ...]
    changed: list                                                           # the settings the application has written, by their numbers
    start: tuple
    after: dict


def leads_to(app, f):
    """The functions f calls, or ends in."""
    end = app.past(f)
    to = {int(i.op_str[1:], 16) for i in B.MD.disasm(app.read(f, end - f), f) if i.mnemonic in ("b", "bl")}
    return {x for x in to if not f <= x < end}


def with_words(param, words):
    """The recorder's settings with other words in them: {offset: number}."""
    param = bytearray(param)
    for at, v in words.items():
        struct.pack_into("<I", param, at, v)
    return bytes(param)


def named(app, f):
    """The outside function that this entry of the program leads to."""
    try:
        return app.import_name(f).decode()
    except B.Bad:
        return None


def getter(app, f):
    try:
        return app.leaf(f)
    except (B.Bad, LookupError, ValueError):
        return None


class Camera(Process):
    def __init__(self, body, folder, inputs=None):
        self.p, app, lib, text, code_end, _ = B.build(body, folder)
        super().__init__(app, lib)
        self.body, room, r = body, self.p["room"][0], self.lib
        file = B.FEATURES.parent / "cameras" / body / "cardspeed-off.json"
        ops = (inputs or json.loads(file.read_text(encoding="utf-8"))["inputs"])["modules"][0]["ops"]
        need(ops == B.records(self.p, app, text, None)["modules"][0]["ops"], "the records are not what the source gives here: build them again")
        self.version2 = [(APP + int(o["addr"], 16), bytes.fromhex(o["new"])) for o in ops if o["op"] == "write"]
        answer, slots = self.p["before"]                                    # version 1: "mov w0, #0; ret", and three NOPs for each slot
        self.version1 = [(APP + answer, bytes.fromhex("00008052c0035fd6")), (APP + slots, NOP * 3), (APP + slots + 0x28, NOP * 3)]
        need(app.read(answer, 8).hex() == "c100805220017837" and all(app.read(slots + k, 12).hex() == "a03240391f000071e013861a" for k in (0, 0x28)),
             "before: not the places of version 1")
        self.marks = [LIB + r.names[B.CHECK][0] + 4 * k for k in r.marks]
        self.state, self.room = APP + self.p["state"], (APP + room, APP + room + code_end)
        self.cards, self.names = {}, B.names(body, app, self.p)
        self.few, self.left_out = False, None                               # for --leave-out: the short form, and the instruction that is missing
        for look in ("values", "word"):                                     # they read Sony's tables, which stay as they are
            setattr(self.names, look, functools.cache(getattr(self.names, look)))
        self._read_routine(text[:code_end])
        self._outside_the_two()
        self._sonys()
        self._start_up()
        self.keep()
        self._reset()

    # -------------------------------------------------------- the camera's program without the camera
    def L(self, name):
        return LIB + self.lib.names[name][0]

    def _outside_the_two(self):
        """The card, and the few functions whose work begins where this script ends."""
        # two things differ between the cameras, and the check shows both: how long the recorder's settings for a movie are (it makes itself a copy), and where the
        # speed and the file system lie in what the camera's system library tells about a card
        code = B.MD.disasm(struct.pack("<%dI" % len(self.lib.words), *self.lib.words), self.lib.names[B.CHECK][0])
        reads = [(i.mnemonic, *map(str.strip, i.op_str.strip("]").split("#", 1))) for i in code if "#" in i.op_str]
        self.size = next(int(by, 16) for what, on, by in reads if what == "mov" and on == "x2,")
        info = next(int(by, 16) for what, on, by in reads if what == "add" and on == "x1, x29,")
        speed, system = ({int(by, 16) - info for what, on, by in reads if what == kind and on.endswith("[x29,") and int(by, 16) >= info} for kind in ("ldr", "ldrh"))
        need(len(speed) == len(system) == 1, "the check reads the speed at %s and the file system at %s" % (speed, system))
        speed, system = *speed, *system

        def drive():
            card = self.cards.get("CD".find(chr(self.r(0))))
            if not card:
                return 1
            info = bytearray(max(speed, system) + 4)
            struct.pack_into("<HH", info, 0, 0, 0x8400)                     # an SD card
            struct.pack_into("<I", info, speed, card.speed)
            struct.pack_into("<H", info, system, card.system)
            self.write(self.r(1), info)
            return 0

        def room():
            card = self.cards.get("CD".find(chr(self.r(0))))
            if not card:
                return 1
            self.w32(self.r(1), 0, card.clusters, card.clusters, card.clusters, 0, 0, 0x200, 0x40)       # all of them in allocation units that are free
            return 0

        def files():
            card = self.cards.get(MEDIA.index(self.r(0)))
            self.w32(self.r(2), card.files if card else 0)
            return 0

        def names():
            letters = self.read(self.r(0), 4)
            self.write(self.r(2), struct.pack("<4H", *(self.cards["CD".index(chr(x))].names if x else 0 for x in letters)))
            return 0

        def found():
            """A slot is found: this is where the file gets its name."""
            slots, n = self.r(1), self.r(2) & 0xFFFFFFFF
            self.found.append([self.u32(slots + 4 * k) for k in range(n)])
            return 2                                                        # an error, so that the recorder puts away what it has begun

        def symbol():
            name = self.text(self.r(1))
            self.looked += 1
            need(self.r(0) == 0 and self.r(30) - 4 in self.calls_out, "dlsym is asked for %s by somebody else" % name)
            need(self.stage() == LEFT_ALONE, "an event inside this one would begin again")
            return 0 if name in self.missing else self.L(name)

        def look():
            raise Files

        def tell():
            """The recorder tells the application something, through a list that another thread reads."""
            self.told.append((self.r(0) & 0xFFFFFFFF, self.read(self.r(1), self.r(2))))
            return 0

        def other_card():
            """The recorder begins on the second card and leaves word of it for another thread."""
            self.told.append(("another card", (self.r(1), self.r(2))))
            return 0

        self.own.update(Fsys_GetDriveInfo=drive, Fsys_GetFreeSpace=room, Fsys_FindFirst=look, dlsym=symbol)
        for name, f in ((FILES_LEFT, files), (NAMES_LEFT, names), (SLOT_FOUND, found), (TELL, tell), (OTHER_CARD, other_card)):
            self.instead(self.L(name), f)

        def check():
            if self.r(30) - LIB in range(self.lib.names[ASKED][0], sum(self.lib.names[ASKED])):
                self.params.append(self.read(self.r(1), self.size))
        self.seen(self.L(B.CHECK), check)
        self.seen(self.L(ASKED), lambda: self.passed.append(struct.unpack("<15I", self.read(self.r(0), 0x3C))))

    def _sonys(self):
        """The application's functions this script needs besides the routine's, all found from the question itself."""
        app, p = self.app, self.p
        trace, lock, clock, question, clock_end, trace_end, done, unlock = app.called(p["ask"])
        first = [int(i.op_str[1:], 16) for i in B.MD.disasm(app.read(p["event"], p["call"] - p["event"]), p["event"]) if i.mnemonic == "bl"]
        calls = app.all_called(question)
        copy = next(k for k, f in enumerate(calls) if named(app, f) == "memcpy")
        self.slots = app.leaf(calls[copy - 1])                              # what the application knows about the card slots
        work = [f for f in calls if getter(app, f) is None and f not in (lock, unlock) and named(app, f) is None]
        # in this order: ask the recorder; begin; for each slot, twice, store the answer and tell that it is another one; end
        need(len(work) >= 11 and work[2:6] == work[6:10] and work[2] != work[4], "the question ends in another way: %s" % [hex(f) for f in work])
        tell = {work[3]} if work[3] == work[5] else leads_to(app, work[3]) & leads_to(app, work[5]) - {lock, unlock}
        need(len(tell) == 1, "%d functions take the news of a changed setting" % len(tell))
        self.model_lock = 0

        def take():
            self.model_lock += 1

        def give():
            self.model_lock -= 1
            need(self.model_lock >= 0, "the lock of the settings is given back, but nobody has it")

        def news():
            need(self.model_lock, "a setting changes without the lock")
            self.changed.append(self.r(0) & 0xFFFFFFFF)

        def line():
            """A line for the program's log. Sony's assertions write one too, and then stop the program."""
            for k in range(3):
                if self.app.load[0][0] <= self.r(k) - APP < self.app.load[0][2]:
                    if "assert" in self.text(self.r(k)):
                        raise Refused(self.text(self.r(k)))
            return 0

        self.instead(APP + lock, take)
        self.instead(APP + unlock, give)
        self.instead(APP + tell.pop(), news)
        tracers = app.calls.callers(app.called(trace_end)[-1])
        need({trace, trace_end, first[0]} <= tracers and lock not in tracers and question not in tracers, "the program's log is written in another way")
        for f in tracers:
            self.instead(APP + f, line)
        for f in (clock, clock_end, done):
            self.instead(APP + f, lambda: 0)
        self.instead(APP + p["rules"], self._rules)
        self.seen(APP + p["ask"], self._ask)
        self.questions = (question, {lock, unlock, clock, clock_end, done, *tracers})

    def _start_up(self):
        """What the program's loader and the camera's start leave behind: the start-up functions of the recorder, those of the application that fill something the
        question looks at, and in the recorder its board, its two slots without a card, and the first settings."""
        for image, wanted in ((self.images[1], None), (self.images[0], self._fillers())):
            at, n = image.starters
            for k in range(n):
                f = self.u64(image.base + at + 8 * k)
                if f not in (0, MASK) and (wanted is None or f - APP in wanted):
                    self.call(f)
        self.w64(self.L(BOARD), self.new(0xFC))
        self.w32(self.L(RECORDING), len(MEDIA), *range(len(MEDIA)))
        for slot in range(len(MEDIA)):
            self.register(slot, "\0", b"", b"")
        self.call(self.L(BEGIN[0]), self.lend(16, struct.pack("<4I", *MEDIA, 0xFFFF, 0xFFFF)))
        self.call(self.L(BEGIN[1]))
        at = self.lend(self.size)
        self.call(self.L(BEGIN[2]), at)
        words = struct.unpack("<%dI" % (self.size // 4), self.read(at, self.size))
        # the kind of movie, and the same for the small copy of it: at first both are "none", with these numbers
        self.kinds = [4 * k for k in range(len(words)) if words[k + 1:k + 7] == (0xFF, 12, 6, 0xFFFF, 5, 0xFF)]
        need(len(self.kinds) == 2, "the kind of movie is at %s in the recorder's settings" % self.kinds)
        at = self.lend(16)
        self.call(APP + self.p["model"], at)
        self.model = self.u64(at)

    def _fillers(self):
        """The application has some 300 start-up functions. Those that the question needs mention a place in the zeroed memory that it, or a function it calls,
        mentions too. (One that is left out by mistake cannot go unnoticed: its table is empty then, and Sony's program stops.)"""
        app, (question, not_these) = self.app, self.questions
        lo, hi = app.load[1][0] + app.load[1][2], app.load[1][0] + app.load[1][3]
        pointers = {}
        for first, end in self.images[0].relocations:
            pointers.update({at: to for at, info, to in struct.iter_unpack("<QQq", app.read(first, end - first)) if info == B.S.RELATIVE})

        def mentions(f):
            """The places in the zeroed memory that f puts together or takes from a table, and the functions it goes to."""
            end, page, places, to = app.past(f), {}, set(), set()
            for k, w in enumerate(struct.unpack("<%dI" % ((end - f) // 4), app.read(f, end - f))):
                a = f + 4 * k
                if w & 0x9F000000 == 0x90000000:                            # adrp
                    page[w & 31] = (a & -PAGE) + (((w >> 5 & 0x7FFFF) << 2 | w >> 29 & 3) ^ 0x100000) * PAGE - 0x100000 * PAGE
                elif w & 0xFFC00000 == 0x91000000 and w >> 5 & 31 in page:  # add
                    places.add(page[w >> 5 & 31] + (w >> 10 & 0xFFF))
                elif w & 0xFFC00000 == 0xF9400000 and w >> 5 & 31 in page:  # ldr
                    places.add(pointers.get(page[w >> 5 & 31] + (w >> 10 & 0xFFF) * 8, 0))
                elif w & 0x7C000000 == 0x14000000:                          # b, bl
                    target = a + (((w & 0x3FFFFFF) ^ 0x2000000) - 0x2000000) * 4
                    if not f <= target < end:
                        to.add(target)
            return {x for x in places if lo <= x < hi}, to

        near, seen, needed = {question}, set(), set()
        for _ in range(5):
            seen |= near
            found = [mentions(f) for f in near]
            needed.update(*(places for places, _ in found))
            near = set().union(*(to for _, to in found)) - seen - not_these
        at, n = self.images[0].starters
        starters = {pointers[at + 8 * k] for k in range(n) if at + 8 * k in pointers}
        jump = lambda f: struct.unpack("<I", app.read(f, 4))[0] >> 26 == 5  # nothing but a jump to where the work is done
        return {f for f in starters if set().union(*(mentions(x)[0] for x in (mentions(f)[1] if jump(f) else (f,)))) & needed}

    # -------------------------------------------------------- the routine, held step by step
    def _read_routine(self, code):
        """Where the routine calls something, stores something and asks the system for something."""
        first = self.room[0]
        self.calls_out, self.stores, self.after = {}, {}, set()
        for i in B.MD.disasm(code, first):
            if i.mnemonic in ("bl", "blr"):
                self.calls_out[i.address] = None if i.mnemonic == "blr" else int(i.op_str[1:], 16)
                self.after.add(i.address + 4)
            elif i.mnemonic[:2] == "st":
                self.stores[i.address] = re.fullmatch(r"(?P<what>[wx].*), \[(?P<base>sp|x\d+)(?:, #(?P<by>-?\w+)|, x(?P<more>\d+)(?:, lsl #(?P<up>\d))?)?\](?:!|, #-?\w+)?", i.op_str)
                need(self.stores[i.address], "a store of another kind: %s %s" % (i.mnemonic, i.op_str))
        self.mu.hook_add(U.UC_HOOK_CODE, self._step, begin=self.room[0], end=self.room[1] - 1)
        self.mu.hook_add(U.UC_HOOK_INTR, self._system)
        self.seen(APP + self.p["call"], self._before)

    def _kept_by_a_function(self):
        return [self.r(k) for k in range(19, 30)] + [self.mu.reg_read(SP)]

    def _before(self):
        self.at_call = self._kept_by_a_function()

    def _step(self, mu, at, size, _):
        if at == self.room[0]:
            self.ours += 1
            for k in range(18):                                             # it is given nothing, and its part of the stack holds anything
                self.w(k, 0x5B01170000000000 + k)
            mu.mem_write(mu.reg_read(SP) - 0x200, b"\x5B" * 0x200)
        if at in self.after and at - 4 != self.left_out:                    # what was called may leave anything in these
            to = self.calls_out[at - 4]
            keeps = to is not None and (self.room[0] <= to < self.room[1] or to - APP in (self.p["dlsym"], self.p["rules"]))
            for k in range(1 if keeps else 0, 18):
                self.w(k, 0x5B01170000000000 + at * 32 + k)
        if at in self.stores and at != self.left_out:
            m = self.stores[at]
            sp = mu.reg_read(SP)
            base = sp if m["base"] == "sp" else self.r(int(m["base"][1:]))
            to = base + int(m["by"] or "0", 0) + (self.r(int(m["more"])) << int(m["up"] or 0) if m["more"] else 0) & MASK
            size = (8 if m["what"][0] == "x" else 4) * m["what"].count(",") + (8 if m["what"][0] == "x" else 4)
            need(min(sp, to) <= to < to + size <= self.at_call[-1] and self.at_call[-1] - to <= 0x200 or self.state <= to < to + size <= self.state + B.STATE_BYTES,
                 "the routine writes to %s" % self.where(to))
        self.now_at = at

    def _system(self, mu, number, _):
        """The camera's system: /proc/self/mem is opened, written to at the two instructions, and closed."""
        what, (a, b, c, d) = self.r(8), (self.r(k) for k in range(4))
        need(self.room[0] <= self.now_at < self.room[1], "somebody else asks the system for something")
        if what == 56:
            need(a == MASK - 99 and self.text(b) == "/proc/self/mem" and c == 2 and self.file is None, "openat(%#x, %r, %#x)" % (a, self.text(b), c))
            v = self.fails.get("openat", 5)
            self.file = v if v >= 0 else None
        elif what == 68:
            need(a == self.file == 5 and c == 4 and d in self.marks, "pwrite64(%#x, .., %#x, %s)" % (a, c, self.where(d)))
            how = self.fails.get(len(self.wrote), "well")
            word = self.read(b, 4)
            need(word in (NOP, struct.pack("<I", B.STORE)), "%s would be written" % word.hex())
            if how in ("well", "unsaid"):
                self.code(d, word)
            self.wrote.append((d, word if how in ("well", "unsaid") else None))
            v = {"well": 4, "nothing": 4, "unsaid": -5}.get(how, how)       # nothing: it says it was written; unsaid: it was, but it says it was not
        elif what == 57:
            need(a == self.file, "close(%#x)" % a)
            self.file, v = None, 0
        else:
            raise Wrong("the system is asked for %d" % what)
        self.w(0, v)

    def _rules(self):
        """Sony's rules for the settings that have changed: the routine's work is over when they begin, and it leaves what they give as it is."""
        need(not self.locks and not self.model_lock and self.file is None, "a lock or a file is left behind")
        self.ruled += 1
        return RULED

    def _ask(self):
        need(self.u64(self.r(0)) == self.model, "the question is asked with other settings")
        need("mode" not in self.p or self.r(1) == self.u32(APP + self.p["mode"][1]), "the question is asked with another exposure mode")
        self.asked.append(self.now_at)

    def stage(self):
        return self.u32(self.state)

    # -------------------------------------------------------- what happens to the camera
    def _reset(self):
        self.looked, self.missing, self.fails, self.file, self.wrote = 0, set(), {}, None, []
        self.found, self.params, self.passed, self.told, self.changed, self.asked, self.model_lock = [], [], [], [], [], [], 0
        self.ours, self.ruled, self.now_at, self.cards = 0, 0, 0, {}

    def back(self):
        super().back()
        self._reset()

    def put_on(self, program):
        """The records of a program, as the card's loader writes them."""
        for at, data in program:
            runs = any(i.base <= at < i.base + len(i.text) for i in self.images)
            (self.code if runs else self.write)(at, data)

    def register(self, slot, letter, path, device):
        at = self.call(self.L(REGISTER), self.L(CARDS), MEDIA[slot], ord(letter), self.lend(64, path), self.lend(64, device))
        need(at == slot, "the card is registered as number %d" % at)

    def put_in(self, slot, card):
        """A card comes: the recorder registers it, notes what it is, looks through its files (not here) and works its answer out, and the application knows of it."""
        self.cards[slot] = card
        self.register(slot, "CD"[slot], b"/mnt/card", b"mmc")
        try:
            self.call(self.L(LOAD), self.lend(0x1600, struct.pack("<I", slot)))
            raise Wrong("the recorder has not looked at the card's files")
        except Files:
            pass
        need(self.call(self.L(LOADED), slot, card.locked, card.other) == 0, "the recorder does not take the card")
        self.w32(APP + self.slots + 0x70 * slot, MEDIA[slot])
        self.w32(APP + self.slots + 0x70 * slot + 0x28, 1)

    def take_out(self, slot):
        del self.cards[slot]
        self.call(self.L(UNLOAD), self.lend(0x1600, struct.pack("<I", slot)))
        self.w32(APP + self.slots + 0x70 * slot, 0)
        self.w32(APP + self.slots + 0x70 * slot + 0x28, 0)

    def make(self, words):
        """Settings, by Sony's names."""
        for name, value in words:
            self.w32(APP + self.names.word(name), value if isinstance(value, int) else self.names.value(name, value))

    def question(self):
        """The application asks the recorder about the cards, as it does when a setting or a card has changed. False: the camera has no such setting."""
        bench, settings = self.bench, self.lend(16)
        self.call(APP + self.p["model"], settings)
        try:
            self.call(APP + self.p["ask"], settings, self.u32(APP + self.p["mode"][1]) if "mode" in self.p else 0)
        except Refused:
            return False
        self.bench = bench
        need(not self.model_lock, "the lock of the settings is left behind")
        return True

    def tell(self, param):
        """The application gives the recorder the settings for the next movie; the recorder works its answer out again."""
        need(self.call(self.L(SETTINGS), self.lend(self.size, param)) == 0, "the recorder does not take the settings")

    def event(self):
        """An event comes, up to where Sony's rules have run: once, and Sony's function finds its registers as it would without the routine."""
        ruled = self.ruled
        gives = self.call(APP + self.p["event"], *(self.lend(0x100) for _ in range(4)), until=APP + self.p["call"] + 4)
        need(self.ruled == ruled + 1, "Sony's rules have run %d times" % (self.ruled - ruled))
        need(self._kept_by_a_function() == self.at_call and gives == RULED, "the routine has not kept a register")

    def kept(self):
        """What the recorder keeps: 34 words. From word 18 on, four for each slot: the time left, its card, why it does not record, and not while it writes."""
        return struct.unpack("<34I", self.read(self.L(B.KEPT), KEPT))

    def answers(self):
        """What the application keeps: 0 records, 1 not with these settings, 2 to 6 the card is too slow."""
        return tuple(self.u32(APP + self.p[n][1]) for n in ("cause1", "cause2"))

    def record(self, *slots):
        """Record is pressed: the slots the recorder has found for it. None: no recording."""
        self.found.clear()
        media = [MEDIA[s] for s in slots]
        answer = self.call(self.L(RECORD), self.lend(0x38, struct.pack("<7I", 0, 0, len(media), *(media + [0] * 4)[:4])))
        need(answer == 2 and len(self.found) < 2 and self.found != [[]], "the start of a recording gives %d, with the slots %s" % (answer, self.found))
        return tuple(self.found[0]) if self.found else ()

    def day(self, program, cards, movie, later=False, to=(0,), param=None, before=None, then=None, missing=(), fails=None):
        """A day in the camera's life. The cards are in, the settings are made, both sides have their answer; then the program's records come, and an event.
        later: the records and an event come first, the cards after them, and another event. Then Record is pressed, for the slots in `to`.
        before, then: what else happens before the records come and after the event; missing, fails: what goes wrong in the routine."""
        self.back()
        self.missing, self.fails = set(missing), fails or {}
        if later:
            self.put_on(program)
            self.event()
        for slot, card in cards.items():
            self.put_in(slot, card)
        self.make(movie.words)
        need(self.question(), "%s: refused" % movie.name)
        self.tell(param or movie.param)
        if before:
            before()
        if not later:
            self.put_on(program)
        self.event()
        if then:
            then()
        left = self.kept(), self.answers(), self.memory(), list(self.told), list(self.changed)
        start = self.record(*to)
        return Left(*left, start, self.memory())

    def alike(self, what, one, other, but=()):
        """The same is left behind, word for word, but for the routine's own words, the recorder's note of how fast each card is, and `but`."""
        board = self.u64(self.L(BOARD))
        own = {self.state, self.state + 4, *(board + 0x6C + 0x2C * slot for slot in range(len(MEDIA))), *but}
        for a, b, when in ((one.memory, other.memory, ""), (one.after, other.after, " after the start of a recording")):
            for n in sorted(a.keys() | b.keys()):
                x, y = (m[n] if n in m else self.page(n) for m in (a, b))
                if x != y:
                    different = [n * PAGE + k for k in range(0, PAGE, 4) if x[k:k + 4] != y[k:k + 4] and n * PAGE + k not in own]
                    need(not different, "%s: other memory%s, first at %s: %s and %s" % (what, when, self.where((different or [0])[0]), *(
                        m[(different or [0])[0] % PAGE:][:4].hex() for m in (x, y))))
        need(one.start == other.start, "%s: a recording starts with %s and %s" % (what, one.start, other.start))

    def both_words(self, name, got, right):
        """Recording to both cards at once has a word of its own, 0x44 into what is kept. An update tries fewer slots if it is not 0, so it is worked out in another
        way; the routine only takes the marks out of it, and the next update makes it anew. Only the recorder's own log reads it."""
        a, b = got.kept[17], right.kept[17]
        need(not a & MARKS and (a == b or "to both" in name), "%s: %#x and %#x for both cards at once" % (name, a, b))
        return {self.L(B.KEPT) + 0x44}

    def unanswered(self, m):
        """Settings with which Sony's question is not answered."""
        for words in ((("setting_movie_network_streaming_streaming", "_ON"), ("setting_movie_network_streaming_movie_rec_dur_distribution", "_DISABLE")),
                      (("usb_streaming_mode", "_ON"), ("setting_recording_to_media", "_INVALID")), (("setting_rec_media_during_hdmi_output", "_OFF"),)):
            if all(name in self.names.prm for name, _ in words):
                self.back()
                self.put_in(0, Card(0))
                self.make(m.words)
                self.make(words)
                asked = len(self.passed)
                if self.question() and len(self.passed) == asked:
                    yield words

    # -------------------------------------------------------- the settings
    def every_movie(self):
        """Every movie and S&Q setting there are names for: (name, settings). Many are not to be had on a camera; Sony's own program says which."""
        N = self.names
        still = [("setting_movie_network_streaming_streaming", "_OFF")] if "setting_movie_network_streaming_streaming" in N.prm else []
        formats = {re.split("FILE_FO[RM]+AT_", n)[1].lower().replace("xavc_si", "xavc_s_i"): v for v, n in N.values("setting_file_format").items()}
        # with Proxy Recording on, Sony asks for a faster card for some settings
        for (kind, mode), (proxy, turn) in itertools.product((("movie", "_MOVIE_P"), ("sq", "_SQ_P")), (("", "_OFF"), (" with a proxy", "_ON"))):
            base = still + [("setting_sq_proxy_recording", turn)]
            for row, number in formats.items():
                rates = "setting_%s_rec_frame_rate_%s" % (kind, row)
                if rates not in N.prm:
                    continue
                # how fast the pictures are taken: XAVC S-I DCI 4K has a setting of its own for it beside the usual one, which Sony's question looks at all the same
                shots = [n for n in ("setting_sq_frame_rate", "setting_sq_frame_rate_" + row) if kind == "sq" and n in N.prm]
                for rate, name in N.values(rates).items():
                    rate_name = name.split("FRAME_RATE_")[1].lower()
                    head = "setting_%s_record_setting_%s_" % (kind, row)
                    fits = [n for n in N.prm if n.startswith(head) and (n[len(head):] == rate_name or rate_name in n[len(head):].split("_"))]
                    if len(fits) != 1:
                        continue
                    words = base + [("exposure_mode", mode), ("setting_file_format", number), (rates, rate)]
                    words += [("general_shooting_mode", "_MOVIE")] if "general_shooting_mode" in N.prm else []
                    for quality, quality_name in N.values(fits[0]).items():
                        name = "%s %s %s%s" % (row, rate_name, quality_name.split("RECORD_SETTING_")[-1], proxy)
                        if quality_name.endswith("INVALID"):
                            continue
                        if not shots:
                            yield name, words + [(fits[0], quality)]
                        for shot in shots:
                            for speed, speed_name in N.values(shot).items():
                                if not speed_name.endswith("INVALID"):
                                    yield "S&Q %s %s" % (name, speed_name.split("_")[-1]), words + [(fits[0], quality), (shots[0], "_30FPS"), (shot, speed)]

    def sound(self):
        """Two numbers for the sound that the recorder has a data rate for: it works out no time left without them."""
        return next((a, c) for a in range(8) for c in range(8) if self.call(self.L(SOUND), a, c))

    def mark(self, param, card):
        """The recorder's check itself: the mark it makes for this card, or None if it knows no such movie."""
        had, bench, self.cards[0] = self.cards.get(0), self.bench, card
        out = self.lend(16)
        answer = self.call(self.L(B.CHECK), ord("C"), self.lend(self.size, param), out, out + 8)
        self.cards[0], self.bench = had, bench
        need(answer in (0, 3), "the check gives %d" % answer)
        return None if answer else self.u32(out + 8) & MARKS

    def limit(self, param):
        """The lowest speed that is fast enough for these settings: those found before are tried first."""
        slow = lambda v: bool(self.mark(param, Card(v)))
        for v in self.limits:
            if not slow(v) and (v == 0 or slow(v - 1)):
                return v
        v = bisect.bisect_left(range(1 << 16), True, key=lambda v: not slow(v))
        need(v < 1 << 16 and not slow(v) and (v == 0 or slow(v - 1)), "no speed is fast enough")
        self.limits.append(v)
        return v

    def find_movies(self, enough=None):
        """Every setting the camera has, one for each kind of movie the recorder is told about."""
        self.back()
        sound, self.tried, self.limits, seen, self.movies = self.sound(), 0, [0], set(), []
        for slot, card in enumerate((Card(0), Card(FAST))):
            self.put_in(slot, card)
        self.keep()                                                         # settings the camera has not stop Sony's program in the middle: then back to here
        for name, words in self.every_movie():
            self.tried += 1
            was = [(n, self.u32(APP + self.names.word(n))) for n, _ in words]
            self.make(words)
            if not self.question():
                super().back()
                self.model_lock = 0
                continue
            self.make(was)                                                  # nothing of these settings stays for the next
            need(self.passed[-1][2:5] == (2, *MEDIA), "%s: the recorder is asked about %s" % (name, self.passed[-1][2:5]))
            param = self.params[-1]
            if param in seen or self.mark(param, Card(0)) is None:
                continue
            if len(self.movies) == enough:
                break
            seen.add(param)
            limit, (slowest, fastest) = self.limit(param), self.answers()
            need(fastest in (0, 1) and (slowest > 1 if limit and not fastest else slowest == fastest), "%s: limit %d, answers %d and %d" % (name, limit, slowest, fastest))
            # what the application adds when it gives the recorder its settings: the sound, and the small copy of the movie, if there is one: here of the same kind
            movie, small = self.kinds
            more = {at + by: v for at in self.kinds for by, v in zip((0x14, 0x18), sound)}
            more.update({small + by: struct.unpack_from("<I", param, movie + by)[0] for by in (0, 4, 8, *range(0x20, small - movie - 4, 4))})
            self.movies.append(Movie(name, tuple(words), with_words(param, more), slowest, fastest, limit))
        self.forget()
        self.back()

    def samples(self, slow=False):
        """One movie for each limit, S&Q or not; slow: only those a slow card is refused for."""
        few = {}
        for m in self.movies:
            if not m.fastest and (m.limit or not slow):
                few.setdefault((m.limit, m.name.startswith("S&Q")), m)
        return list(few.values())


# ------------------------------------------------------------ the groups

def group_records(c):
    """The records come one after the other. Until the last one is there, an event is as in the camera as it is."""
    n = 0
    for m in c.samples(slow=True):
        stock = c.day([], {0: Card(m.limit - 1)}, m)
        for k in range(len(c.version2)):
            c.alike("after %d records" % k, c.day(c.version2[:k], {0: Card(m.limit - 1)}, m), stock)
            need(not c.ours and not c.wrote and not c.looked and c.stage() == NOT_YET, "after %d of %d records something of ours runs" % (k, len(c.version2)))
            n += 1
    need(c.version2[-1][0] == APP + c.p["call"], "the word that leads to the routine is not the last one")
    return n


def slow_day(c, m, later, right, **k):
    """A card that is just too slow, with this version: what is left is what a fast one leaves in the camera as it is."""
    two = c.day(c.version2, {0: Card(m.limit - 1)}, m, later, **k)
    need(c.stage() == TAKEN_OUT and c.wrote == [(at, NOP) for at in c.marks], "%s: the check is still there" % m.name)
    need(two.start == (0,), "%s: this version finds no slot" % m.name)
    c.alike("%s, slow card%s" % (m.name, " after the records" if later else ""), two, right)
    # with the records there first, everything is as with a fast card; if they come later, the recorder tells the application that its answer is another one, and
    # the application has asked once more
    told = [n for n, _ in two.told]
    need(two.told == right.told if later else told == [n for n, _ in right.told] + [CHANGED], "%s: the recorder tells the application %s" % (m.name, told))
    need(right.changed == [c.names.number(CAUSE), c.names.number(WRITING)] and two.changed == right.changed * (1 if later else 2), "%s: the application writes %s" % (
        m.name, two.changed))
    return two


def group_settings(c):
    n = 0
    # the application's question, for every setting there is: with the check taken out, any card is answered as the fastest is
    c.back()
    for slot in (0, 1):
        c.put_in(slot, Card(0))
    c.put_on(c.version2)
    c.event()
    need(c.stage() == TAKEN_OUT, "stage %#x" % c.stage())
    for m in c.movies:
        c.make(m.words)
        need(c.question() and c.answers() == (m.fastest, m.fastest), "%s: the answers are %s" % (m.name, c.answers()))
        n += 1
    # and the whole day
    days = {}
    for m in c.movies:
        sq = m.name.startswith("S&Q")
        if m.limit and not m.fastest:
            days.setdefault((m.name.split()[1], m.limit) if sq else m.name, m)
    for m in days.values():
        right = c.day([], {0: Card(m.limit)}, m)
        need(right.start == (0,) and right.answers[0] == 0, "%s: the camera as it is does not record on a fast card" % m.name)
        stock = c.day([], {0: Card(m.limit - 1)}, m)
        need(stock.answers[0] == m.slowest > 1 and stock.start == () and stock.kept[20] & MARKS, "%s: the camera as it is records on a slow card" % m.name)
        one = c.day(c.version1, {0: Card(m.limit - 1)}, m, later=True)
        need(one.start == () and one.kept == stock.kept and one.answers[0] == 0, "%s: version 1 is not as it was seen on a camera" % m.name)
        for later in (False, True):
            slow_day(c, m, later, right)
        n += 5
    return n


def group_cards(c):
    n = 0
    troubles = {"": {}, "full": {"clusters": 50000}, "locked": {"locked": True}, "refused for another reason": {"other": True}, "with no room in the list of files": {"files": 0},
                "with no free names": {"names": 0}, "full and locked": {"clusters": 0, "locked": True}}
    for k, m in enumerate(c.samples(slow=True)):
        fast = lambda card: card._replace(speed=max(card.speed, m.limit))
        cards = {("%s %s" % (word, trouble)).strip(): Card(speed, **k) for word, speed in (("fast", m.limit), ("slow", m.limit - 1)) for trouble, k in troubles.items()}
        days = [("no card", {}, {})] + [(name, {0: card}, {}) for name, card in cards.items()] + [(name + ", in slot 2", {1: cards[name]}, {"to": (1,)}) for name in ("fast", "slow")]
        both = {"param": with_words(m.param, {0x0C: 1, 0x28: 2, 0x2C: MEDIA[0], 0x30: MEDIA[1]}), "to": (0, 1)}
        relay = {"param": with_words(m.param, {0x00: 1, 0x04: MEDIA[0], 0x08: MEDIA[1]})}
        pairs = ("fast", "slow", "fast full", "fast locked") if k == 0 else ("slow",)
        for a in pairs:
            for b in pairs:
                name, two = "%s in slot 1, %s in slot 2" % (a, b), {0: cards[a], 1: cards[b]}
                days += [(name, two, {}), (name + ", recording to slot 2", two, {"to": (1,)}), (name + ", one after the other", two, relay), (name + ", to both", two, both)]
        for a in ("fast", "slow"):
            days.append((a + ", taken out", {0: cards[a]}, {"then": lambda: (c.take_out(0), c.question())}))
            for b in ("fast", "slow"):
                days.append(("%s, taken out, then %s" % (a, b), {0: cards[a]}, {"then": lambda b=b: (c.take_out(0), c.put_in(0, c.swap(cards[b])), c.question())}))
        for name, now, k in days:
            c.swap = fast
            right = c.day([], {slot: fast(card) for slot, card in now.items()}, m, **k)
            c.swap = lambda card: card
            for later in (False, True):
                got = c.day(c.version2, now, m, later, **k)
                c.alike("%s, %s" % (m.name, name), got, right, but=c.both_words(name, got, right))
                n += 1
        # FAT32: for two of the classes Sony lets no such card do, however fast it is; that is part of the check, so it goes too
        fat, right = (c.day([], {0: Card(m.limit, system)}, m) for system in (FAT32, EXFAT))
        without = tuple(w & ~MARKS if k in INHIBIT else w for k, w in enumerate(fat.kept))
        for speed in (m.limit - 1, m.limit):
            for later in (False, True):
                got = c.day(c.version2, {0: Card(speed, FAT32)}, m, later)
                need((got.kept, got.answers, got.start) == (without, right.answers, right.start), "%s: another answer for FAT32" % m.name)
                n += 1
    return n


def group_guards(c):
    n = 0
    for m in c.samples(slow=True)[-1:]:
        cards = {0: Card(m.limit - 1)}
        stock = c.day([], cards, m)

        def as_before(what, stage):
            check = c.read(c.L(B.CHECK), 4 * len(c.lib.words))
            need(c.stage() == stage and not c.asked[1:], "%s: stage %#x, %d questions" % (what, c.stage(), len(c.asked)))
            return check
        sonys = struct.pack("<%dI" % len(c.lib.words), *c.lib.words)
        for k, w in enumerate(c.lib.words):
            if c.few and k not in (0, 1, *c.lib.marks, len(c.lib.words) - 1):
                continue
            other = struct.pack("<I", w ^ 1 << k * 7 % 32)
            got = c.day(c.version2 + [(c.L(B.CHECK) + 4 * k, other)], cards, m)
            check = as_before("word %d" % k, LEFT_ALONE)
            need(not c.wrote and check == sonys[:4 * k] + other + sonys[4 * k + 4:], "another check, word %d: something is written" % k)
            c.alike("another check, word %d" % k, got, stock)
            n += 1
        for name in (B.CHECK, B.READ, B.WRITE):
            got = c.day(c.version2, cards, m, missing=(name,))
            need(as_before(name, NOT_YET) == sonys and not c.wrote, "no %s: something is written" % name)
            c.alike("no %s" % name, got, stock)
            n += 1
        for fails in [{"openat": -13}] + [{k: how} for k in (0, 1) for how in (-5, 0, 2, "nothing", "unsaid")]:
            got = c.day(c.version2, cards, m, fails=fails)
            need(as_before(fails, LEFT_ALONE) == sonys, "%s: the check is not as before" % fails)
            c.alike(fails, got, stock)
            n += 1
        for stage in (LEFT_ALONE, 2, 0x12345678, TAKEN_OUT ^ 1 << 31):
            got = c.day(c.version2 + [(c.state, struct.pack("<I", stage))], cards, m)
            need(as_before("stage %#x" % stage, stage) == sonys and not c.wrote and not c.looked, "stage %#x: the routine begins" % stage)
            c.alike("stage %#x" % stage, got, stock)
            n += 1
    return n


def group_later(c):
    n = 0
    for m in c.samples(slow=True):
        cards = {0: Card(m.limit - 1)}
        right = c.day([], {0: Card(m.limit)}, m)

        def events(k):
            for _ in range(k):
                c.event()
        for later in (False, True):                                         # nothing more happens after the first event
            slow_day(c, m, later, right, then=lambda: events(20))
            need(len(c.asked) == 1 + (not later) and c.looked == 3, "%d questions" % len(c.asked))
            n += 1

        def loaded():                                                       # the recorder is there only at the fourth event
            events(2)
            need(c.stage() == NOT_YET and not c.wrote, "the recorder is not there, but stage %#x" % c.stage())
            c.missing.clear()
            events(1)
        slow_day(c, m, False, right, then=loaded, missing=(B.CHECK,))
        n += 1
        for words in c.unanswered(m):                                       # Sony's question is not answered for a while
            was = []

            def begin():
                was[:] = [(name, c.u32(APP + c.names.word(name))) for name, _ in words]
                c.make(words)
                c.question()
            right2 = c.day([], {0: Card(m.limit)}, m, before=begin, then=lambda: (c.make(was), c.question()))

            def end():
                need(c.stage() == TAKEN_OUT and c.answers()[0] == m.slowest and len(c.asked) == 3, "the question is answered")
                for k in range(2, 23):
                    c.event()
                    need(len(c.asked) == 2 + k.bit_length(), "%d questions after %d events" % (len(c.asked) - 2, k))
                c.make(was)
                events(9)
                need(c.answers()[0] == m.slowest and len(c.asked) == 7, "asked before its time")
                events(1)
                need(c.answers()[0] == 0 and len(c.asked) == 8, "not asked at the 32nd event")
                events(40)
                need(len(c.asked) == 8 and not c.u32(c.state + 4), "asked again")
            got = c.day(c.version2, cards, m, before=begin, then=end)
            need(got.start == (0,), "no slot")
            c.alike("the question is not answered for a while", got, right2)
            n += 30
    return n


def group_kit(c):
    n = 0
    for m in c.samples(slow=True):
        right = c.day([], {0: Card(m.limit)}, m)
        for gone in ([0], [1], [0, 1]):
            for later in (False, True):
                c.kit = [(c.marks[k], NOP) for k in gone]
                program, c.version2 = c.version2, c.kit + c.version2
                try:
                    slow_day(c, m, later, right)
                finally:
                    c.version2 = program
                n += 1
    return n


GROUPS = {"records": group_records, "settings": group_settings, "cards": group_cards, "guards": group_guards, "later": group_later, "kit": group_kit}


def leave_out(c, pick):
    """One instruction of the routine at a time becomes one that does nothing; the checks, with one movie, must notice."""
    c.movies, c.few, c.most = c.samples(slow=True)[:1], True, 400_000
    program, seen, missed = c.version2, 0, []
    k, n = (int(x) for x in pick.split("/")) if "/" in pick else (0, 1)
    for at in range(*c.room, 4)[k::n] if "/" in pick else [c.room[0] + int(x, 16) for x in pick.split(",")]:
        j = next(j for j, (first, data) in enumerate(program) if first <= at < first + len(data))
        first, data = program[j]
        c.left_out, c.version2 = at, program[:j] + [(first, data[:at - first] + NOP + data[at - first + 4:])] + program[j + 1:]
        try:
            for name in ("settings", "kit", "later", "guards", "cards"):
                GROUPS[name](c)
            i = next(B.MD.disasm(data[at - first:][:4], at - APP))
            missed.append("%#x %s %s" % (i.address, i.mnemonic, i.op_str))
        except (Wrong, Refused, U.UcError, LookupError, ValueError, struct.error):                 # or an answer the checks can do nothing with
            seen += 1
    print("%s: %d left out one at a time, %d noticed" % (c.body, seen + len(missed), seen))
    for m in missed:
        print("   not noticed:", m)
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("body")
    ap.add_argument("--firmware", required=True)
    ap.add_argument("--inputs")
    ap.add_argument("--only", nargs="+", choices=list(GROUPS))
    ap.add_argument("--leave-out")
    a = ap.parse_args(argv)
    begin = time.time()
    c = Camera(a.body, a.firmware, json.loads(Path(a.inputs).read_text(encoding="utf-8")) if a.inputs else None)
    ready = time.time()
    c.find_movies(20 if a.leave_out else None)
    print("%s: ready in %.0f s; %d settings tried in %.0f s, %d kinds of movie, limits %s" % (
        a.body, ready - begin, c.tried, time.time() - ready, len(c.movies), sorted({m.limit for m in c.movies})), flush=True)
    if a.leave_out:
        return leave_out(c, a.leave_out)
    for name in a.only or GROUPS:
        t = time.time()
        n = GROUPS[name](c)
        print("PASS %-9s %5d checks, %.0f s" % (name, n, time.time() - t), flush=True)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (Wrong, B.Bad, B.steps.Wrong) as e:
        sys.exit("FAIL %s" % e)
