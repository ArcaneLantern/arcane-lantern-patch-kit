# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
"""Builds the steps "the focus system knows that the picture is 3:2" for the 15 bodies, as word tables (expected_words_<step>.h, the form src/ogmenu.py
reads):

    focus32_<body>_cave_v1    the routine (focus.S) in a free place of the coprocessor's program (cpapp-b.bin)
    focus32_<body>_commit_v1  two or three words of Sony's code that lead to it

    python -B build_focus.py [BODY ...] --firmware DIR [--out tab]

DIR holds the extracted updates, one folder per body. Every address is held to the camera's own file: Sony's instructions at the three places, Sony's
function that writes the 0 in Movie and the word it asks, and that the place is one the program leaves empty (free_place). Every instruction of
the assembled routine is read back and held to what it may do. Needs zig (the ziglang package), capstone and pyelftools.
"""
import argparse
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "hotpixel"))
from build_hotpixel import BASE, MD, Bad, branch, cut, hold, link, need, words  # noqa: E402

# ask: Sony's function that gives the number; rows: the function that loads it into r1; area: where it is loaded into r2, None on the bodies without that
# place; holder, number: Sony's way to it (holder + 0xc leads to the record, number: its place there); writes: Sony's function that writes the 0 in Movie;
# movie: the word that one asks (emu_focus.py finds it again by running Sony's code); at: the free place (free_place)
BODIES = {
    "a7iv": dict(model="ILCE-7M4", fw="6.02", build="a7iv_602", ask=0x8AA9EA, rows=0x8AA8E2, area=0x8AA9CA, holder=0x1100DE8, number=0x724, writes=0x7ADDA8, movie=0x1A10288, at=0xB10EC0),
    "c2": dict(model="ILCE-7CM2", fw="2.01", build="a7c2_201", ask=0x99C99C, rows=0x99C894, area=0x99C97C, holder=0x165CFB0, number=0x6CC, writes=0x8A520A, movie=0x2013160, at=0xC2FC00),
    "fx2": dict(model="ILME-FX2", fw="1.01", build="fx2_101", ask=0xA215AE, rows=0xA2143C, area=0xA2158E, holder=0x14C2A30, number=0xA04, writes=0x90D30E, movie=0x1F15048, at=0xCCCE00),
    "a7r5": dict(model="ILCE-7RM5", fw="4.00", build="a7r5_400", ask=0x96F8E6, rows=0x96F7DE, area=0x96F8C6, holder=0x157D308, number=0x744, writes=0x8622E2, movie=0x1F0AF20, at=0xBEFC00),
    "a7cr": dict(model="ILCE-7CR", fw="2.01", build="a7cr_201", ask=0x99CA1A, rows=0x99C912, area=0x99C9FA, holder=0x165BFB0, number=0x6CC, writes=0x8A5422, movie=0x2012F40, at=0xC2FC00),
    "s3": dict(model="ILCE-7SM3", fw="5.01", build="a7s3_501", ask=0x87E588, rows=0x87E50A, area=None, holder=0x10D1060, number=0x10, writes=0x781400, movie=0x1A195DC, at=0xAE2FC0),
    "zv": dict(model="ZV-E1", fw="2.02", build="zve1_202", ask=0x97EEEC, rows=0x97EDE4, area=0x97EECC, holder=0x15B8690, number=0x6CC, writes=0x8875AC, movie=0x2011CB8, at=0xC0FE00),
    "fx3": dict(model="ILME-FX3", fw="7.02", build="fx3_702", ask=0x8692B2, rows=0x868648, area=None, holder=0x10AB788, number=0x10, writes=0x76BFD6, movie=0x1A16FFC, at=0xACAE00),
    "fx3a": dict(model="ILME-FX3A", fw="2.02", build="fx3a_202", ask=0x8692B2, rows=0x868648, area=None, holder=0x10AB788, number=0x10, writes=0x76BFD6, movie=0x1A16FFC, at=0xACAE00),
    "fx30": dict(model="ILME-FX30", fw="6.01", build="fx30_601", ask=0x8F7FAC, rows=0x8F7EA2, area=0x8F7F86, holder=0x11F9830, number=0x74C, writes=0x7EB55C, movie=0x1B0EF98, at=0xB79C00),
    "a6700": dict(model="ILCE-6700", fw="2.00", build="a6700_200", ask=0x98156A, rows=0x981462, area=0x98154A, holder=0x15C1B98, number=0x6CC, writes=0x889CF4, movie=0x2011CE0, at=0xC12EF4, tight=True),
    "zve10m2": dict(model="ZV-E10M2", fw="1.02", build="zve10m2_102", ask=0x931F6A, rows=0x931DF8, area=0x931F4A, holder=0x1224668, number=0x9DC, writes=0x823618, movie=0x1C138B0, at=0xBC3C00),
    "fx6": dict(model="ILME-FX6", fw="6.02", build="fx6_602", ask=0x86F1EC, rows=0x86E54C, area=None, holder=0x12C28B8, number=0x978, writes=0x774D44, movie=0x1C08ABC, at=0xAD8E00),
    "a1": dict(model="ILCE-1", fw="4.00", build="a1_400", ask=0x8AA134, rows=0x8AA0B4, area=None, holder=0x1181048, number=0x714, writes=0x7AA7B2, movie=0x1B18720, at=0xB11F00),
    "a1m2": dict(model="ILCE-1M2", fw="4.00", build="a1m2_400", ask=0xA202A6, rows=0xA20134, area=0xA20286, holder=0x1506738, number=0x9DC, writes=0x90E0CE, movie=0x1F15138, at=0xCC8F00),
}


SECTIONS = 0x128128                             # the start-up code's own list of the program's sections: {bytes, first byte, bytes up to the page's end} of the code, then of the constants
STUB, LONG = bytes.fromhex("7847c046"), bytes.fromhex("04f01fe5")       # a linker's stub for a call from Thumb code to ARM code: bx pc, nop, then a branch, or a load of pc and the address


def sections(d):
    """((first, end, end of its last page) of the code, (first, end) of the constants)."""
    size, start, room, csize, cstart = struct.unpack_from("<5I", d, SECTIONS - BASE)
    need(start == SECTIONS - 0x128 and start + room == cstart and size <= room < size + 0x1000, "the list of the program's sections")
    return (start, start + size, start + room), (cstart, cstart + csize)


def free_place(d):
    """(first, end) of the empty bytes behind the program's code. The code's section ends with the linker's stubs. It had kept 16 bytes for each long one, which
    takes 12: so four zero bytes for each stand between the last stub and the section's end. Nothing is behind that end, up to the end of its page."""
    (_start, end, page), _c = sections(d)
    k = d.rfind(STUB, 0, end - BASE)
    long = lambda q: d[q:q + 4] == STUB and d[q + 4:q + 8] == LONG            # noqa: E731
    first, n = BASE + k + (12 if long(k) else 8), 0
    while d[k:k + 4] == STUB:
        n += long(k)
        k -= 12 if long(k - 12) else 8
    need(n > 40 and end - first == 4 * n and not any(d[first - BASE:page - BASE]), "the empty bytes behind the code: %d long stubs, %#x to %#x" % (n, first, end))
    return first, page


def program(b, firmware):
    files = sorted((Path(firmware) / b["build"]).rglob("cpapp-b.bin"))
    need(files, "no cpapp-b.bin in %s" % b["build"])
    return files[0].read_bytes()


def listing(d, a, n):
    """n instructions from a: [(address, mnemonic without .w, operands)]."""
    return [(i.address, i.mnemonic.replace(".w", ""), i.op_str) for i in list(MD.disasm(d[a - BASE:a - BASE + 4 * n + 4], a))[:n]]


def places(b, d):
    """The words that lead to the routine, held to Sony's instructions: ask, rows, area (the word's address) and where the routine goes on in Sony's code
    (rows_on, area_on). A word is one aligned instruction, or two that stand in one: the camera never sees half of it."""
    lo, hi, n = "#%#x" % (b["holder"] & 0xFFFF), "#%#x" % (b["holder"] >> 16), "#%#x" % b["number"]
    out = {}
    x = listing(d, b["ask"], 5)
    need([y[1:] for y in x] == [("movw", "r0, " + lo), ("movt", "r0, " + hi), ("ldr", "r0, [r0, #0xc]"), ("ldr", "r0, [r0, %s]" % n), ("bx", "lr")], "the function that gives the number: %s" % x)
    out["ask"] = x[0][0] if x[0][0] % 4 == 0 else x[3][0]
    x = listing(d, b["rows"], 9)
    need([y[1:] for y in x[:5]] == [("movw", "r1, " + lo), ("movt", "r1, " + hi), ("ldr", "r1, [r1, #0xc]"), ("ldr", "r1, [r1, %s]" % n), ("cmp", "r1, #6")]
         and x[5][1] == "beq" and x[6][1:] == ("cmp", "r1, #2") and x[7][1] == "beq" and x[8][1] == "cbnz", "the function that makes a height into a row: %s" % x)
    out["rows"], out["rows_on"] = x[0][0] if x[0][0] % 4 == 0 else x[3][0], x[5][0]
    if b["area"]:
        x = listing(d, b["area"], 6)
        need([y[1:] for y in x] == [("ldr", "r2, [r2, %s]" % n), ("strb", "r0, [sp]"), ("mov", "r0, sp"), ("strd", "r2, r1, [sp, #4]"), ("mov", "r1, r5"), ("mov", "r2, r4")], "where the number goes on with an area: %s" % x)
        out["area"], out["area_form"] = (x[0][0], 1) if x[0][0] % 4 == 0 else (x[3][0], 2)
        out["area_on"] = out["area"] + 4
    need(all(out[k] % 4 == 0 for k in ("ask", "rows", "area") if k in out), "a word that is not aligned: %s" % out)
    # Sony's function that writes the number: in Movie (the word, minus 1, is below 2) a 0, else the photo's
    x = [(m, o) for _a, m, o in listing(d, b["writes"], 16)]
    k = next(i for i, (m, o) in enumerate(x) if m == "ldr" and i + 3 < len(x) and any(y == ("subs", "%s, #1" % o.split(",")[0]) for y in x[i + 1:i + 4]))
    word, rec = x[k][1].split(",")[0], x[k][1].split("[")[1].split(",")[0]
    off = int(x[k][1].split("#")[1].rstrip("]"), 16)
    tail = x[k + 1:]
    need(("cmp", "%s, #2" % word) in tail and ("it", "lo") in tail and tail[tail.index(("it", "lo")) + 1][0] == "movlo" and tail[tail.index(("it", "lo")) + 1][1].endswith("#0")
         and any(m == "str" and o.endswith("[%s, #%#x]" % (rec, off + 12)) for m, o in tail), "the function that writes the number: %s" % x)
    out["movie_off"], out["number_off"] = off, off + 12
    return out


def build(name, firmware, out=None):
    """The body's two steps, [(step, sites, guards)], and what the emulator needs: the routine's bytes, its symbols, the places."""
    b = BODIES[name]
    d = program(b, firmware)
    at = lambda a, n: d[a - BASE:a - BASE + n]              # noqa: E731
    p = places(b, d)
    defs = ["NUMBER=%#x" % b["number"], *(["AREA=%d" % p["area_form"]] if b["area"] else [])]
    syms = {"movie": b["movie"], "holder": b["holder"], "rows_on": p["rows_on"], **({"area_on": p["area_on"]} if b["area"] else {})}
    text, sym = link([HERE / "focus.S"], defs, b["at"], syms, "number")
    need(not hold(text, b["at"], {(p["rows_on"], False), (p.get("area_on"), False)}, "focus") or p.get("area_form") == 2, "a store")
    # its place, and 16 of the empty bytes before it as a guard (not on the A6700, where it stands right between the routines of two other steps)
    end, gap, free = b["at"] + len(text), 0 if b.get("tight") else 16, free_place(d)
    need(b["at"] % 4 == 0 and free[0] + 64 <= b["at"] and end <= free[1], "the free place")
    sites = [(p[k], at(p[k], 4), branch(p[k], sym[s], False)) for k, s in (("ask", "number"), ("rows", "rows"), ("area", "area")) if k in p]
    # beside each word: 8 bytes of Sony's code before it and behind it
    beside = [g for a, _o, _n in sites for g in ((a - 8, at(a - 8, 8)), (a + 4, at(a + 4, 8)))]
    steps = [("focus32_%s_cave_v1" % name, "the routine that answers for the picture's shape, in a free place.", cut(text, b["at"]), [(b["at"] - 16, bytes(16))] * (gap > 0) + [(b["ask"] - 8, at(b["ask"] - 8, 8)), (b["writes"], at(b["writes"], 16))]),
             ("focus32_%s_commit_v1" % name, "the words that lead to it.", sites, beside)]
    if out:
        o = Path(out)
        o.mkdir(parents=True, exist_ok=True)
        for step, what, s, g in steps:
            (o / ("expected_words_%s.h" % step)).write_text(words(step, b, what, s, g, by="build_focus.py"), encoding="ascii", newline="\n")
        print("%-8s %d bytes at %#x (%s); leads to it: %s" % (name, len(text), b["at"], ", ".join("%s %#x" % (k, sym[k]) for k in ("number", "rows", "area") if k in sym), ", ".join("%#x" % a for a, _o, _n in sites)))
    return dict(body=b, program=d, places=p, text=text, sym=sym, sites=sites, steps=steps)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("body", nargs="*", help=" ".join(BODIES))
    ap.add_argument("--firmware", required=True)
    ap.add_argument("--out", default=str(HERE / "tab"))
    a = ap.parse_args()
    try:
        for n in a.body or BODIES:
            build(n, a.firmware, a.out)
    except Bad as ex:
        sys.exit("REFUSED: %s" % ex)
