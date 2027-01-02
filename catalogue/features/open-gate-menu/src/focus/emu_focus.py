# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
"""Runs the steps focus32_<body>_* in the camera's own program (cpapp-b.bin, Unicorn) and holds every answer against Sony's own program.

    python -B emu_focus.py [BODY ...] --firmware DIR [--broken] [--jobs N]

What is right is taken from Sony: the untouched program with the number of a 3:2 photo in its record, whenever the camera is in Movie, and with the
number that stands there in every other mode.

    1  the word that says Movie: Sony's own function runs and hands the record on in which its other function writes the number; the word lies there. And
       Sony's writer runs with every mode and every photo shape: it writes 0 in the modes 1 and 2 and the photo's number in all others
    2  the three places, each run as Sony's code runs it (the function that gives the number; the one that makes a height into a row, for every height; the
       part that hands a chosen area on), in every mode and for every number: the same result, the same registers and the same stack as Sony's own
       program with the right number, and nothing else in memory written
    3  only some of the words in place, every mixture: each place answers either as before or rightly, and nothing else changes. That is what the camera
       runs for the moments in which the item writes them
    --broken   every instruction of the routine is left out once, and every word that leads to it: the checks above must notice

BODY: a7iv c2 fx2 a7r5 a7cr s3 zv fx3 fx3a fx30 a6700 zve10m2 fx6 a1 a1m2. Emulated only: this says what the program does with the words, not what a camera does.
"""
import argparse
import struct
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from itertools import product
from pathlib import Path

from unicorn import UC_ARCH_ARM, UC_HOOK_CODE, UC_HOOK_MEM_WRITE, UC_MODE_THUMB, Uc, UcError
from unicorn import arm_const as A

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_focus import BASE, BODIES, MD, Bad, build, need  # noqa: E402

R = [getattr(A, "UC_ARM_REG_R%d" % i) for i in range(13)]
SP, LR, PC = A.UC_ARM_REG_SP, A.UC_ARM_REG_LR, A.UC_ARM_REG_PC
RECORD, PHOTO, STACK, STOP = 0x3000000, 0x3010000, 0x3080000, 0x30F0000
MODES = (0, 1, 2, 3, 4, 5, 9, 0x80000001, 0xFFFFFFFF)
NUMBERS = range(8)
# where Sony's code hands its records on: (a function that fills them, its call, the function called, that one's call of the writer)
HANDS = {"a7iv": (0x7A2870, 0x7A2920, 0x2E0DA4, 0x2E2752), "c2": (0x8C736A, 0x8C7438, 0x32870C, 0x329F0E), "fx2": (0x934C0A, 0x934CD8, 0x34D4AC, 0x34EE00), "a7r5": (0x884D6E, 0x884E36, 0x313C4C, 0x3153B2),
         "a7cr": (0x8C7582, 0x8C7650, 0x32886C, 0x32A06E), "s3": (0x776752, 0x776802, 0x2CEEE8, 0x2D07E8), "zv": (0x8A9610, 0x8A96DE, 0x31CEF4, 0x31E680), "fx3": (0x76132E, 0x7613DE, 0x2C9FAC, 0x2CB8AC),
         "fx3a": (0x76132E, 0x7613DE, 0x2C9FAC, 0x2CB8AC), "fx30": (0x80DFC2, 0x80E08A, 0x2E48D0, 0x2E6034), "a6700": (0x8ABE52, 0x8ABF20, 0x31D590, 0x31ED92), "zve10m2": (0x849430, 0x8494FE, 0x2D88D4, 0x2DA15E),
         "fx6": (0x76B642, 0x76B6F2, 0x2DA650, 0x2DBE74), "a1": (0x7A11C0, 0x7A1270, 0x2E0324, 0x2E1C78), "a1m2": (0x934F02, 0x934FD0, 0x350274, 0x351B48)}


def call_of(d, a):
    """Where a bl at a goes, or None."""
    h, g = struct.unpack_from("<HH", d, a - BASE)
    if h & 0xF800 != 0xF000 or g & 0xD000 != 0xD000:
        return None
    s = h >> 10 & 1
    off = -s * (1 << 24) + ((1 ^ (g >> 13 & 1) ^ s) << 23) + ((1 ^ (g >> 11 & 1) ^ s) << 22) + ((h & 0x3FF) << 12) + ((g & 0x7FF) << 1)
    return a + 4 + off


class Camera:
    """One body's program, with some of the steps' words in place; the routine's bytes may be given."""

    def __init__(self, k, places=(), text=None):
        self.k, d = k, bytearray(k["program"])
        for a, old, new in k["sites"]:
            if a in places:
                need(d[a - BASE:a - BASE + 4] == old, "%#x is not what the step expects" % a)
                d[a - BASE:a - BASE + 4] = new
        if places:
            at, text = k["body"]["at"], text or k["text"]
            d[at - BASE:at - BASE + len(text)] = text
        self.d, self.u = d, Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        self.u.ctl_set_cpu_model(A.UC_CPU_ARM_CORTEX_A15)
        self.u.mem_map(0, 0x3100000)
        self.u.mem_write(BASE, bytes(d))
        self.w32(k["body"]["holder"] + 0xC, RECORD)
        self.writes, self.stops = [], set()
        self.u.hook_add(UC_HOOK_MEM_WRITE, lambda u, t, a, n, v, _: self.writes.append((a, n)))
        self.u.hook_add(UC_HOOK_CODE, lambda u, a, n, _: a in self.stops and u.emu_stop())

    def w32(self, a, v):
        self.u.mem_write(a, struct.pack("<I", v & 0xFFFFFFFF))

    def r32(self, a):
        return struct.unpack("<I", bytes(self.u.mem_read(a, 4)))[0]

    def state(self, movie, number):
        self.w32(self.k["body"]["movie"], movie)
        self.w32(RECORD + self.k["body"]["number"], number)

    def run(self, at, stop=STOP, **regs):
        """From `at` until `stop`: every register, the 64 bytes of stack from sp on, and what was written outside the stack below it."""
        u = self.u
        for i, r in enumerate(R):
            u.reg_write(r, 0x5A000000 + 0x11111 * i)
        u.reg_write(SP, STACK)
        u.reg_write(LR, STOP | 1)
        u.mem_write(STACK - 0x100, b"\xC3" * 0x200)
        for n, v in regs.items():
            u.reg_write(R[int(n[1:])], v)
        self.writes, self.stops = [], {stop}
        try:
            u.emu_start(at | 1, STOP, count=3000)
        except UcError as e:
            return "%s at %#x" % (e, u.reg_read(PC))
        if u.reg_read(PC) != stop:
            return "stands at %#x" % u.reg_read(PC)
        return tuple(u.reg_read(r) for r in R) + (u.reg_read(SP), u.reg_read(LR)), bytes(u.mem_read(STACK, 64)), tuple(a for a, _n in self.writes if not STACK - 0x100 <= a < STACK + 64)


def movie_word(name, k):
    """1: Sony's own function hands the record on; its writer, in every mode and for every photo shape."""
    d, (f, at, g, writer), p, b = k["program"], HANDS[name], k["places"], k["body"]
    cam = Camera(k)
    u = cam.u

    def code(_u, a, n, _):
        t = call_of(d, a) if n == 4 else None
        if t is None or a == at:
            return
        x = [i.mnemonic for i in list(MD.disasm(bytes(d[t - BASE:t - BASE + 12]), t))[:3]]
        if x != ["movw", "movt", "bx"]:                      # one of Sony's functions that only give an address is run, every other is not
            u.reg_write(R[0], 0)
            u.reg_write(PC, a + 4 | 1)
    u.hook_add(UC_HOOK_CODE, code)
    cam.stops = {at}
    u.reg_write(SP, STACK)
    u.reg_write(LR, STOP | 1)
    for r in R[:4]:
        u.reg_write(r, PHOTO)
    u.emu_start(f | 1, STOP, count=4000)
    need(u.reg_read(PC) == at and call_of(d, at) == g, "Sony's function did not come to its call")
    record = cam.r32(u.reg_read(SP) + 8)                    # the seventh argument
    need(record + p["movie_off"] == b["movie"], "the word that says Movie: %#x, the table says %#x" % (record + p["movie_off"], b["movie"]))
    # the function called gives that argument to the writer as the second one: from a register whose last value before the call is the argument, which is
    # written nowhere
    body, a, ins = bytes(d[g - BASE:writer - BASE]), g, []
    while a < writer:
        got = list(MD.disasm(body[a - g:], a))
        ins += got
        a = got[-1].address + got[-1].size if got else a + 2
    second = [i.op_str.split(", ")[1] for i in ins[-3:] if i.mnemonic == "mov" and i.op_str.startswith("r1, ")]
    need(call_of(d, writer) == b["writes"] and len(second) == 1, "the writer's second argument")
    last = [i for i in ins if not i.mnemonic.startswith(("str", "cmp", "cmn", "tst", "push", "cb", "b", "it")) and i.op_str.split(",")[0].strip("{ ") == second[0]][-1]
    need(last.mnemonic.startswith("ldr") and last.op_str == second[0] + ", [r7, #0x10]", "the register holds something else: %#x %s %s" % (last.address, last.mnemonic, last.op_str))
    need(not any(i.mnemonic.startswith("str") and "[r7, #0x10]" in i.op_str for i in ins), "the argument itself is written")
    n = 0
    cam = Camera(k)
    for mode, number in product(MODES, NUMBERS):
        cam.u.mem_write(PHOTO, struct.pack("<I", PHOTO + 0x100) + bytes(0xFC) + struct.pack("<I", number) * 0x400)
        cam.w32(b["movie"], mode)
        cam.w32(record + p["number_off"], 0x55)
        got = cam.run(b["writes"], r0=PHOTO, r1=record)
        need(type(got) is tuple and cam.r32(record + p["number_off"]) == (0 if mode in (1, 2) else number), "Sony's writer in mode %#x for number %d: %s" % (mode, number, got))
        n += 1
    return n


def spots(k):
    """(name, the word that leads away, where it is run from, where it ends, the registers it gets) of each place."""
    b, p = k["body"], k["places"]
    out = [("the number", p["ask"], b["ask"], STOP, [{}])]
    out.append(("a height as a row", p["rows"], b["rows"], STOP, [{"r0": y} for y in range(481)]))
    if b["area"]:
        load, end = b["area"], b["area"]
        while call_of(k["program"], end) is None:
            end += 2
        out.append(("an area handed on", p["area"], load, end, [{"r0": 0x5A, "r1": 1, "r2": RECORD, "r4": 0x3020000, "r5": 0x3021000, "r6": 0}]))
    return out


def places(k, cam, sony, words):
    """2 and 3: every place, in every mode and for every number; `words`: the words that are in place."""
    n = 0
    for name, word, at, stop, inputs in spots(k):
        for mode, number in product(MODES, NUMBERS):
            right = 2 if mode in (1, 2) and word in words else number
            cam.state(mode, number)
            sony.state(mode, right)
            few = inputs if (mode, number) in ((1, 0), (2, 0), (0, 2)) else inputs[::37]
            for regs in few:
                got, want = cam.run(at, stop, **regs), sony.run(at, stop, **regs)
                need(type(want) is tuple, "Sony's own program: %s" % (want,))
                need(got == want, "%s, mode %#x, number %d, %s: %s, right is %s" % (name, mode, number, regs, got, want))
                n += 1
    return n


def broken(k, sony):
    """Every instruction of the routine once as nothing (nop), and each word that leads to it left out once: noticed every time."""
    at, text, n = k["body"]["at"], k["text"], 0
    all_words = tuple(a for a, _o, _n in k["sites"])
    for w in all_words:
        try:
            places(k, Camera(k, tuple(x for x in all_words if x != w)), sony, all_words)
        except Bad:
            continue
        raise Bad("without the word at %#x nothing is noticed" % w)
    for i in MD.disasm(text, at):
        if i.mnemonic == "nop" or not any(i.bytes):          # what fills up to a multiple of 4
            continue
        t = bytearray(text)
        t[i.address - at:i.address - at + i.size] = b"\x00\xbf" * (i.size // 2)
        try:
            places(k, Camera(k, all_words, bytes(t)), sony, all_words)
        except Bad:
            n += 1
            continue
        raise Bad("without %#x %s %s nothing is noticed" % (i.address, i.mnemonic, i.op_str))
    return n


def one(name, firmware, wreck):
    t0 = time.time()
    try:
        k = build(name, firmware)
        words, sony, said = tuple(a for a, _o, _n in k["sites"]), Camera(k), []
        said.append("the word that says Movie %#x, Sony's writer %d cases" % (k["body"]["movie"], movie_word(name, k)))
        said.append("all words in place %d cases" % places(k, Camera(k, words), sony, words))
        some = [w for bits in range(1, 2 ** len(words) - 1) for w in [tuple(x for i, x in enumerate(words) if bits >> i & 1)]]
        said.append("%d mixtures %d cases" % (len(some), sum(places(k, Camera(k, w), sony, w) for w in some)))
        if wreck:
            said.append("%d instructions and %d words left out once each, all noticed" % (broken(k, sony), len(words)))
        return "PASS  %-8s %s (%.0f s)" % (name, "; ".join(said), time.time() - t0)
    except Bad as ex:
        return "FAIL  %-8s %s" % (name, ex)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("body", nargs="*", help=" ".join(BODIES))
    ap.add_argument("--firmware", required=True)
    ap.add_argument("--broken", action="store_true")
    ap.add_argument("--jobs", type=int, default=1)
    a = ap.parse_args()
    bodies = a.body or list(BODIES)
    with ProcessPoolExecutor(a.jobs) as pool:
        lines = list(pool.map(one, bodies, [a.firmware] * len(bodies), [a.broken] * len(bodies)))
    print("\n".join(lines))
    sys.exit(any(x.startswith("FAIL") for x in lines))
