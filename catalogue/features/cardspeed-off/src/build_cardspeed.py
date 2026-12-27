# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
"""Builds the routine that takes the card speed check out of the recorder, for one camera: cardspeed.c at the places in places.toml, as the inputs of the
feature's recipe.

    python -B build_cardspeed.py MODEL/FIRMWARE --firmware DIR [--build ID] [--out inputs.json]

It checks every place against the camera's own files, compiles and links the routine, reads every instruction of it back and holds it to what the routine may
do, and writes the card's records: guards, the routine, and last the one word of Sony's that leads to it.

An address says nothing about what is kept there. So the two answers the routine looks at, the numbers in them and the exposure mode are held to Sony's own
names, which the program has tables of (by_name(), with the Open Gate menu's steps.py).

The routine changes two instructions in the recorder (libmpr.so), which a card's records cannot name. They are found here in the camera's own file, by the
five marks that go through them, and the routine gets a sum over the whole check: in a camera whose check is not this one it leaves everything alone.

DIR is the folder with the body's extracted update. Needs zig (the ziglang package), capstone and pyelftools.
"""
import argparse
import bisect
import functools
import json
import re
import struct
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

from elftools.elf.elffile import ELFFile

HERE = Path(__file__).resolve().parent
FEATURES = HERE.parents[1]
sys.path[:0] = [str(FEATURES / "shutter-angle" / "src"), str(FEATURES / "open-gate-menu" / "src")]
import build_shutter as S  # noqa: E402  the reader of a program file: App, Calls
import steps  # noqa: E402  Sony's tables of the settings' names

PAGE, MD, Bad, need = S.PAGE, S.MD, S.Bad, S.need
STATE_BYTES = 8
STORE, NOP = 0xB9000260, 0xD503201F                                         # str w0, [x19]; as in cardspeed.c
SUM0 = 0x9E6C63D0676A9A99                                                   # the start of the sum over the check: any value does
MARKS = {0x800, 0x1000, 0x2000, 0x4000, 0x8000}
CHECK = "_ZN9RateCheck23GetMediaTransferRateInhEcN3mpr13movieRecParamERbRNS0_6InhBitE"
READ = "_ZN3mpr26GetMovieRecStatusForUpdateEPNS_25getMovieRecStatusOutParamE"
WRITE = "_ZN3mpr17SetMovieRecStatusERKNS_25getMovieRecStatusOutParamEb"
KEPT = "_ZN3mpr16s_movieRecStatusE"
CAUSE = "movie_recording_inhibit_cause_by_system_and_media_rate_slot%d"
# Sony's names of the numbers in the two answers: 2 to 6 are the ones the routine takes for "the card is too slow"
CAUSES = {0: "NOT_INHIBITED", 1: "INHIBITED_BY_UNAVAILABLE_SETTING", **{k: "INHIBITED_BY_NEED_OVER_%d_MBPS_MEDIA" % n for k, n in enumerate((80, 240, 480, 720, 1600), 2)}}
CFLAGS = ["-target", "aarch64-linux-gnu", "-Oz", "-ffreestanding", "-fno-builtin", "-fno-stack-protector", "-ffixed-x18", "-mgeneral-regs-only",
          "-fno-asynchronous-unwind-tables", "-ffunction-sections", "-Wall", "-Wextra", "-Werror"]
LINK = "SECTIONS { . = %#x; .text : { *(.text.0) *(.text*) code_end = .; *(.rodata*) } /DISCARD/ : { *(.comment) *(.note*) *(.eh_frame*) } }\nENTRY(hook_rules)\n"
SYSCALLS = {56, 57, 68}                                                     # openat, close, pwrite64
KINDS = {"adr", "adrp", "add", "sub", "subs", "neg", "mov", "movk", "movn", "cmp", "cmn", "tst", "ands", "ccmp", "eor", "orr", "and", "bic", "mul", "madd", "lsl", "lsr",
         "csel", "cset", "csinc", "cinc", "ldr", "ldur", "ldp", "str", "stur", "stp", "b", "bl", "blr", "cbz", "cbnz", "tbz", "tbnz", "ret", "svc"}


def places(body):
    every = tomllib.loads((HERE / "places.toml").read_text(encoding="utf-8"))
    need(body in every, "no places for %s; there are: %s" % (body, ", ".join(every)))
    return every[body]


class App(S.App):
    """The camera application's file by address, also in the words steps.py uses."""

    def __init__(self, folder):
        super().__init__(folder)
        need(len(self.load) == 2 and self.load[0][:2] == (0, 0), "appFw.so: not two segments, the first at 0")
        self.app, self.seg1_va = self.data, self.load[1][0]

    def at(self, a, n):
        va, off, size = next((x[:3] for x in self.load if x[0] <= a < x[0] + x[2]), (0, 0, 0))
        need(size, "%#x is not in the file" % a)
        return self.data[off + a - va:off + min(a - va + n, size)]

    def u32(self, a):
        return struct.unpack("<I", self.read(a, 4))[0]

    def end(self, a):
        """Behind the first ret from a on."""
        return next(i.address + 4 for i in MD.disasm(self.read(a, 4096), a) if i.mnemonic == "ret")

    @functools.cached_property
    def calls(self):
        """Who calls whom in the whole program."""
        return S.Calls(self)

    def past(self, f):
        """Where the next function begins: f may have a ret in the middle."""
        c = self.calls
        return next(a for a in (c.base + 4 * k for k in c.begins[bisect.bisect_right(c.begins, (f - c.base) // 4):]) if c.function(a) == a)

    def all_called(self, f):
        """The functions called in the whole function f, one after the other."""
        return [int(i.op_str[1:], 16) for i in MD.disasm(self.read(f, self.past(f) - f), f) if i.mnemonic == "bl"]


class Recorder(S.App):
    """The recorder's file, libmpr.so: the check, the two instructions in it that store a mark, and the functions for what the recorder keeps."""

    def __init__(self, folder):
        found = sorted(Path(folder).glob("**/lib/libmpr.so"))
        need(len(found) == 1, "%s: %d files lib/libmpr.so" % (folder, len(found)))
        self.path, self.data = found[0], found[0].read_bytes()
        with self.path.open("rb") as f:
            e = ELFFile(f)
            self.load = [(s["p_vaddr"], s["p_offset"], s["p_filesz"], s["p_memsz"], s["p_flags"]) for s in e.iter_segments() if s["p_type"] == "PT_LOAD"]
            dyn = {t.entry.d_tag: t.entry.d_val for t in next(s for s in e.iter_segments() if s["p_type"] == "PT_DYNAMIC").iter_tags()}
            self.names = {s.name: (s["st_value"], s["st_size"]) for s in e.get_section_by_name(".dynsym").iter_symbols() if s["st_shndx"] != "SHN_UNDEF"}
        self.jmprel, self.symtab, self.strtab = (dyn["DT_JMPREL"], dyn["DT_JMPREL"] + dyn["DT_PLTRELSZ"]), dyn["DT_SYMTAB"], dyn["DT_STRTAB"]
        for name in (CHECK, READ, WRITE, KEPT):
            need(name in self.names, "libmpr.so has no %s" % name)
        self._check()
        self._kept()

    def _check(self):
        """The marks: each of the five numbers is put into w0 at one place, and the next thing that happens is one of two stores."""
        at, size = self.names[CHECK]
        self.words = struct.unpack("<%dI" % (size // 4), self.read(at, size))
        code = {i.address: "%s %s" % (i.mnemonic, i.op_str) for i in MD.disasm(self.read(at, size), at)}
        need(size % 4 == 0 and len(code) == len(self.words), "the check has a word that is no instruction")
        goes = lambda t: int(t.split("#")[-1], 16) if re.match(r"(b|b\.\w+|cbn?z|tbn?z) ", t) else None
        marks, ways = {}, {}
        for a, t in code.items():
            m = re.fullmatch(r"mov w0, #(0x[0-9a-f]+)", t)
            if m and int(m[1], 16) in MARKS:
                to = a + 4
                if code[to].startswith("b #"):
                    to = goes(code[to])
                marks.setdefault(to, []).append(int(m[1], 16))
                ways.setdefault(to, set()).add(to - 4 if to == a + 4 else a + 4)
        need(len(marks) == 2 and sorted(sum(marks.values(), [])) == sorted(MARKS), "the marks go through %s" % {hex(a): v for a, v in marks.items()})
        self.marks = sorted((a - at) // 4 for a in marks)
        for a in marks:
            need(self.words[(a - at) // 4] == STORE, "%#x: %s" % (a, code[a]))
            come = {b for b, t in code.items() if goes(t) == a} | ({a - 4} if not re.match(r"(b|ret|br) ", code[a - 4] + " ") else set())
            need(come == ways[a], "%#x: something else than a mark gets there" % a)
        self.sum = SUM0
        for w in self.words:
            self.sum = (self.sum ^ w) * 0x100000001B3 & (1 << 64) - 1

    def _kept(self):
        """What the recorder keeps, 0x88 bytes: one function takes the lock and copies it, the other stores and gives the lock back."""
        read, write = ({self.import_name(a).decode() for a in S.App.whole(self, self.names[n][0])[0]} for n in (READ, WRITE))
        need(self.names[KEPT][1] == 0x88 and read == {"pthread_rwlock_wrlock", "memcpy"} and "mov x2, #0x88" in [self.ins(self.names[READ][0] + 4 * k) for k in range(16)],
             "%s: %s" % (READ, sorted(read)))
        need({"memcpy", "_ZN3mpr6thread6rwLock6unlockEv"} <= write, "%s: %s" % (WRITE, sorted(write)))


class Names(steps.Steps):
    """Sony's names of the settings, their numbers, values and places, as the Open Gate menu reads them. Not the steps, which only that feature needs."""

    def __init__(self, app, tables):
        self.f, self.s, self.words = app, tables, None
        self.rv = {at: to for at, info, to in struct.iter_unpack("<QQq", app.read(app.rela[0], app.rela[1] - app.rela[0])) if info == S.RELATIVE}
        self._names()


def names(body, app, p):
    """The tables' places are in the camera's Open Gate body file, or, for a camera without one, in places.toml."""
    f = FEATURES / "open-gate-menu" / "src" / "bodies" / (body.replace("/", "-") + ".toml")
    need(f.exists() != ("names" in p), "the tables of names belong in one place")
    return Names(app, tomllib.loads(f.read_text(encoding="utf-8"))["appfw"]["settings"] if f.exists() else p["names"])


def by_name(p, st):
    """The places are the ones of the settings the routine takes them for, and the numbers mean what it takes them to mean."""
    for k in (1, 2):
        need(st.word(CAUSE % k) == p["cause%d" % k][1], "cause%d: %#x is not the place of %s" % (k, p["cause%d" % k][1], CAUSE % k))
        need(st.values(CAUSE % k) == {v: "MOVIE_RECORDING_INHIBIT_CAUSE_" + n for v, n in CAUSES.items()}, "the numbers of %s" % (CAUSE % k))
    need("mode" not in p or st.word("exposure_mode") == p["mode"][1], "mode is not the place of exposure_mode")


def check(app, p):
    lo, hi = p["room"]
    need(app.load[0][4] & 5 == 5 and app.rela[0] <= lo < hi <= app.rela[1] <= app.load[0][2] and lo % PAGE == 0, "the room is not inside the relocation table")
    for r in range(app.rela[0] + (lo - app.rela[0]) // 24 * 24, hi, 24):
        need(struct.unpack("<Q", app.read(r + 8, 8))[0] & 0xFFFFFFFF in (S.ABS64, S.RELATIVE), "an entry of another kind at %#x" % r)
    va, _, size, memory, flags = app.load[1]
    need(flags & 2 and memory > size and va + memory <= p["state"] and p["state"] % 8 == 0 and p["state"] + STATE_BYTES <= (va + memory + PAGE - 1) & -PAGE,
         "the state is not in the zero rest of the last page")
    for n in ("cause1", "cause2", "mode"):
        if n in p:
            need(app.leaf(p[n][0]) == p[n][1] and va + size <= p[n][1] < va + memory, "%s: %#x gives %s" % (n, p[n][0], app.leaf(p[n][0])))
    need(app.import_name(p["dlsym"]) == b"dlsym", "dlsym is another function")
    # the question: one function looks at both old answers and gets to the recorder's new one, by one more in between. Many call it; only one does so with
    # nothing around it but the lock and Sony's trace lines
    calls = app.calls
    recorder = {f for g in calls.callers(calls.function(p["before"][1])) for f in calls.callers(g)}
    work = calls.callers(p["cause1"][0]) & calls.callers(p["cause2"][0]) & recorder
    like = [f for w in work for f in calls.callers(w) if w in app.called(f) and len(app.called(f)) == 8]
    need(len(work) == 1 and like == [p["ask"]], "ask: the question is %s" % [hex(f) for f in like])
    # is it told something besides the settings?
    ask, rules = app.called(p["ask"]), app.called(p["rules"])
    first = next(t for t in (app.ins(p["ask"] + 4 * k) for k in range(64)) if re.search(r"\b[wx]1\b", t))
    need((first.startswith("st") or not re.match(r"\w+ [wx]1\b", first)) == ("mode" in p), "ask: %s" % first)
    need(re.fullmatch(r"adrp x1, #0x\w+; add x1, x1, #0x\w+; str x1, \[x0\]; ret ", "; ".join(app.ins(p["model"] + 4 * k) for k in range(4))), "model: another function")
    # the rules: the same lock, one function, the lock given back; called from one place, which every event comes through first
    need(len(rules) == 3 and {rules[0], rules[2]} <= set(ask) and rules[1] not in ask, "rules: another function")
    callers = calls.callers(p["rules"])
    need(callers == {p["event"]} and calls.reached(p["event"]), "rules: called from %s" % sorted(map(hex, callers)))
    before = [app.ins(a) for a in range(p["event"], p["call"], 4)]
    need(app.ins(p["call"]) == "bl #%#x" % p["rules"], "call: %s" % app.ins(p["call"]))
    need(0 < len(before) < 32 and not [t for t in before if re.match(r"(b|br|blr|ret|cbn?z|tbn?z|b\.\w+) ", t)] and sum(t.startswith("bl ") for t in before) == 1,
         "event: something may lead past the call")


def link(p, r):
    """The routine at its place: (bytes, where the text strings begin in them, {name: address})."""
    flags = ["-DCHECK_WORDS=%d" % len(r.words), "-DMARK1=%d" % r.marks[0], "-DMARK2=%d" % r.marks[1], "-DCHECK_SUM0=%#xUL" % SUM0, "-DCHECK_SUM=%#xUL" % r.sum]
    at = {"sony_dlsym": p["dlsym"], "sony_rules": p["rules"], "sony_model": p["model"], "sony_ask": p["ask"], "sony_cause1": p["cause1"][1], "sony_cause2": p["cause2"][1],
          "our_state": p["state"]}
    if "mode" in p:
        flags, at["sony_mode"] = flags + ["-DWITH_MODE"], p["mode"][1]
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        (td / "link.ld").write_text("".join("%s = %#x;\n" % x for x in at.items()) + LINK % p["room"][0], encoding="ascii")
        for cmd in (["cc"] + CFLAGS + flags + ["-c", str(HERE / "cardspeed.c"), "-o", str(td / "c.o")],
                    ["ld.lld", "-m", "aarch64linux", "-static", "--no-relax", "-T", str(td / "link.ld"), str(td / "c.o"), "-o", str(td / "c.elf")]):
            done = subprocess.run(S.zig() + cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
            need(done.returncode == 0, "zig %s:\n%s" % (cmd[0], done.stderr[-3000:]))
        with open(td / "c.elf", "rb") as f:
            e = ELFFile(f)
            text = e.get_section_by_name(".text")
            need([s.name for s in e.iter_sections() if s["sh_flags"] & 2] == [".text"] and text["sh_addr"] == p["room"][0], "the routine is more than code at its place")
            sym = {x.name: x["st_value"] for x in e.get_section_by_name(".symtab").iter_symbols() if x.name}
            text = text.data()
    need(sym["hook_rules"] == p["room"][0] and len(text) <= p["room"][1] - p["room"][0], "the routine needs %d bytes" % len(text))
    return text + bytes(-len(text) % 4), sym["code_end"] - p["room"][0], sym


def hold(p, text, code_end, sym):
    """Every instruction does only what the routine is for. (Where it writes is held in the emulation: emu_cardspeed.py.)"""
    base = p["room"][0]
    code = list(MD.disasm(text[:code_end], base))
    need(code_end % 4 == 0 and len(code) * 4 == code_end, "a word that is no instruction")
    ours, sonys = {v for n, v in sym.items() if n in ("hook_rules", "take_out", "put")}, {p[n] for n in ("dlsym", "rules", "model", "ask")}
    pages = {x & -PAGE for x in (base, base + len(text) - 1, p["state"], p["cause1"][1], p["cause2"][1], p.get("mode", (0, base))[1])}
    called, asked, eight = [], [], None                                     # functions called; what the system is asked for; the last number put into x8
    for i in code:
        t = "%s %s" % (i.mnemonic, i.op_str)
        need((i.mnemonic in KINDS or i.mnemonic.startswith("b.")) and not re.search(r"\b[wx]18\b", t), "%s is not allowed" % t)
        m = re.search(r"#(0x[0-9a-f]+|\d+)$", i.op_str)
        if i.mnemonic == "bl" or i.mnemonic == "b" and not base <= int(m[1], 0) < base + code_end:
            called.append(int(m[1], 0))
        elif i.mnemonic[0] == "b" and i.mnemonic not in ("blr", "bic") or i.mnemonic in ("cbz", "cbnz", "tbz", "tbnz"):
            need(base <= int(m[1], 0) < base + code_end, "%s leads out" % t)
        elif i.mnemonic == "adrp":
            need(int(m[1], 0) in pages, "%s: not a page of the routine's" % t)
        elif re.match(r"\w+ [wx]8, ", t) and i.mnemonic[:2] != "st":
            eight = int(m[1], 0) if i.mnemonic == "mov" and m else None
        elif i.mnemonic == "svc":
            asked.append(eight)
    need(set(called) <= ours | sonys and sonys <= set(called) and called.count(p["rules"]) == called.count(p["ask"]) == 1, "it calls %s" % sorted(map(hex, set(called))))
    need(sum(i.mnemonic == "blr" for i in code) == 2 and set(asked) == SYSCALLS, "it asks the system for %s" % asked)


def records(p, app, text, build):
    """The recipe's inputs. The word that leads to the routine comes after the routine itself, so that nothing ever runs into an unfinished one."""
    app_at = lambda op, a, **k: dict({"op": op, "space": "app", "file": "appFw.so", "addr": "%#x" % a}, **k)
    whole = [p["event"], *(p[n] for n in ("rules", "model", "ask")), *(p[n][0] for n in ("cause1", "cause2", "mode") if n in p)]
    ops = [app_at("guard", 0, len=16), app_at("guard", p["dlsym"], len=16)]
    ops += [app_at("guard", a, len=(p["call"] if a == p["event"] else app.end(a)) - a) for a in sorted(whole)]
    ops += [app_at("write", p["room"][0] + k, new=text[k:k + PAGE].hex()) for k in range(0, len(text), PAGE)]
    ops.append(app_at("write", p["call"], new=S.branch(p["call"], p["room"][0], True).hex()))
    return {
        "design": p["design"], "design_build": build,
        "from": "catalogue/features/cardspeed-off/src (build_cardspeed.py: cardspeed.c at the places in places.toml)",
        "core_api_min": 1, "allocs": [],
        "modules": [{"name": p["design"], "kind": "app-code", "ops": ops}],
        "note": NOTE,
    }


NOTE = ("The routine takes the card speed check out of the recorder (libmpr.so), as the step cardspeed does over USB on the FX30 and, brought there by "
        "Maximapple, on the ZV-E1: two instructions, once, and only if every instruction of the check is Sony's. It lies in the relocation table of appFw.so, "
        "which the program is finished with once it has started. One instruction of Sony's leads to it, and is written last. Its state is 8 bytes in the zero "
        "rest of the last page of the program's data. src/emu_cardspeed.py runs it with Sony's own code from both files.")


def build(body, folder):
    """(the places, appFw.so, libmpr.so, the routine, where its code ends, its names)"""
    p, app, r = places(body), App(folder), Recorder(folder)
    check(app, p)
    by_name(p, names(body, app, p))
    text, code_end, sym = link(p, r)
    hold(p, text, code_end, sym)
    return p, app, r, text, code_end, sym


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("body")
    ap.add_argument("--firmware", required=True)
    ap.add_argument("--build")
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    p, app, r, text, code_end, _ = build(a.body, a.firmware)
    at = r.names[CHECK][0]
    print("%s: %s, %d bytes of %d at %#x (%d of them code), state at %#x; the recorder's check: %#x, %d instructions, marks stored at %#x and %#x" % (
        a.body, p["design"], len(text), p["room"][1] - p["room"][0], p["room"][0], code_end, p["state"], at, len(r.words), at + 4 * r.marks[0], at + 4 * r.marks[1]))
    if a.out:
        Path(a.out).write_text(json.dumps(records(p, app, text, a.build), indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (Bad, steps.Wrong) as e:
        sys.exit("build_cardspeed.py: %s" % e)
