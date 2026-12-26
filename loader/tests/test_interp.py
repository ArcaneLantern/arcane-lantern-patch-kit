# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
# Copyright (C) 2026 Maximapple (contributor; see NOTICE)

"""Tests of the loader's interpreter and its view of the camera application's memory (core/interp.c, core/appmem.c), and of the
converter that turns the kit's menu designs into bundle modules (tools/pb2mod.py). ArcaneLantern Boot, session AL2, 2026-12-06.
Nothing here touches a camera.

  C:\\Python313\\python.exe -B loader\\tests\\test_interp.py [design ...]

The reference is the kit itself. For each design:
  1. the kit's own emulation (helper/emu_pb.py) builds its model of the camera application's memory (the real appFw.so of firmware
     6.02 at the camera's addresses, the two maps Sony's start-up code builds) and runs the REAL level-37 step library on it, the
     file that is sent to cameras today;
  2. the same model, untouched, is handed to the loader's C code (bundle check, memory view, interpreter; built for this PC, and in
     WSL with the address and undefined-behaviour sanitizers), with a bundle made from the same design by pb2mod.py and alb.py, and
     with the two "slots" where the kit's library would have mapped its code block and data page;
  3. the two memories must then be the same, byte for byte, in every page either has touched.
Then the refusals and the putting back: a second run finds everything done; a spoilt site, a broken guard, a missing map key are
refused with nothing written; a write that fails anywhere in the middle is put back to the first byte.
The Open Gate menu and the Picture Profile row designs are tested when their files are there; their names appear in the result
file, their content does not.
Writes loader\\tests\\RESULT_test_interp.txt.
"""
import copy
import os
import hashlib
import struct
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
LOADER = HERE.parent
sys.path.insert(0, str(HERE))
import support  # noqa: E402
ROOT = support.map_root()             # the kit helper and the designs these cases are checked against
OUT = LOADER / "out"
HELPER = ROOT / "camera_tests" / "CT6_memory_read_check" / "helper"
sys.path.insert(0, str(LOADER / "tools"))
sys.path.insert(0, str(HELPER))
import alb  # noqa: E402
import pb2mod  # noqa: E402
import menu_bundle as MB  # noqa: E402
import emu_built as E  # noqa: E402
import emu_pb as EP  # noqa: E402

ZIG = support.ZIG
SOURCES = ["core/alb.c", "core/ed25519.c", "core/appmem.c", "core/interp.c", "tests/interp_main.c"]
A7IV = ("ILCE-7M4", "30181_18.2026041801")
SEED = hashlib.sha256(b"AL2 interpreter test key").digest()
PUB = alb.public_key(SEED)
ANSWER = ["APPLIED", "ALREADY", "GUARD", "OTHER", "UNREAD", "OUTSIDE", "CLASS", "UNSUPPORTED", "HOST", "FAILED_UNDONE", "UNDO_INCOMPLETE", "SKIPPED", "CHECK"]
results = []


def ok(cond, text):
    results.append((bool(cond), text))
    print(("PASS  " if cond else "FAIL  ") + text, flush=True)
    return bool(cond)


LINUX_NATIVE = sys.platform.startswith("linux") or "--linux-native" in sys.argv


def wsl_path(p, linux_native=None):
    if LINUX_NATIVE if linux_native is None else linux_native:
        return str(Path(p).resolve())
    p = str(Path(p).resolve())
    return "/mnt/" + p[0].lower() + p[2:].replace("\\", "/")


def bash_cmd(script, linux_native=None):
    if LINUX_NATIVE if linux_native is None else linux_native:
        return ["bash", "-c", script]
    return ["wsl.exe", "-e", "bash", "-c", script]


def code_range():
    """Where appFw.so's program code is, as addresses of the file: the sections marked executable (the rest of its first segment is
    constant tables)."""
    lib = EP.app_parts()["lib"]
    shoff, = struct.unpack_from("<Q", lib, 0x28)
    shentsize, shnum = struct.unpack_from("<HH", lib, 0x3A)
    lo, hi = None, 0
    for k in range(shnum):
        _, _, flags, addr, _, size = struct.unpack_from("<IIQQQQ", lib, shoff + k * shentsize)
        if flags & 4 and size:
            lo, hi = addr if lo is None else min(lo, addr), max(hi, addr + size)
    return lo, hi


def bundle(modules, core=1):
    return alb.build({"sequence": 1, "made_utc": 1, "targets": [{"model": A7IV[0], "firmware": A7IV[1], "core_api_min": core, "modules": modules}]}, SEED)


def apply(model, data, slots, files, fail=0, how="native", pages=None, core=(2, 0)):
    """Runs the loader's C on the model. Returns (lines, pages after, the page list used). `model` is not changed. `core`: the
    policy's core API and its try rule (2, 0: version 1.1; 3, 1: version 1.2's RAM-only gate; 3, 0: version 1.2 installed)."""
    pages = dict(pages or {})
    while True:
        snap = b"ALSNAP1\n"
        maps = model.maps_text()
        snap += struct.pack("<I", len(maps)) + maps + struct.pack("<QQQQ", *slots)
        snap += struct.pack("<I", len(files)) + b"".join(n.encode().ljust(32, b"\0") + struct.pack("<QQ", lo, hi) for n, lo, hi in files)
        snap += A7IV[0].encode().ljust(16, b"\0") + A7IV[1].encode().ljust(32, b"\0") + struct.pack("<I", fail) + PUB + struct.pack("<I", len(data)) + data
        snap += struct.pack("<I", len(pages)) + b"".join(struct.pack("<Q", a) + bytes(p) for a, p in sorted(pages.items()))
        (OUT / "snap.bin").write_bytes(snap)
        if how == "native":
            r = subprocess.run([str(OUT / "alapply.exe"), "snap.bin", "snap_out.bin"], capture_output=True, text=True, cwd=str(OUT),
                               env=dict(os.environ, ALAPPLY_CORE_API=str(core[0]), ALAPPLY_TRY_OK=str(core[1])))
        else:
            r = subprocess.run(bash_cmd("cd '%s' && ASAN_OPTIONS=detect_leaks=0 ALAPPLY_CORE_API=%d ALAPPLY_TRY_OK=%d ./alapply_san snap.bin snap_out.bin"
                                        % (wsl_path(OUT), core[0], core[1])), capture_output=True, text=True)
        if r.returncode:
            return ["CRASH %s %s" % (r.returncode, r.stderr[-800:])], {}, pages
        lines = r.stdout.splitlines()
        new = 0
        for ln in lines:
            if ln.startswith("MISSING "):
                a = int(ln.split()[1], 16)
                pg = copy.deepcopy(model).page(a)          # a copy: looking must not make pages in the model
                if pg is not None and a not in pages:
                    pages[a] = bytes(pg)
                    new += 1
        if not new:
            break
    out = (OUT / "snap_out.bin").read_bytes()
    after = {struct.unpack_from("<Q", out, o)[0]: out[o + 8:o + 8 + 4096] for o in range(0, len(out), 4104)}
    return [ln for ln in lines if not ln.startswith("MISSING ")], after, pages


def put(model, after):
    m = copy.deepcopy(model)
    for a, b in after.items():
        if m.page(a) is not None and bytes(m.page(a)) != b:
            m.pages[a] = bytearray(b)
    return m


def answers(lines):
    return [ANSWER[int(ln.split()[2])] for ln in lines if ln.startswith("module ")]


def slots_for(model, H):
    """The two mappings the kit's library would make for the design's block, made in the model the same way; their places."""
    if not H["block"]:
        return (0, 0, 0, 0)
    n = pb2mod.code_pages(H)
    c = model.mmap(n, 5)
    d = model.mmap(0x1000, 3)
    return (c, n, d, 0x1000)


def kit_run(design, mem):
    """The kit's own level-37 library on a copy of the model: (what it reported, the memory afterwards)."""
    lib = (HELPER / ("libJit_level37_%s.so" % design)).read_bytes()
    files = E.tree()
    files["/proc/self/mem"] = b""
    r = EP.PbRun(lib, 37, files, {"/tmp_wbshd", "/sys/module/liro/parameters", "/proc/driver/pcie"}, copy.deepcopy(mem)).go()
    return r, r.writes.get(E.RESULT, b"").decode("latin-1")


def main():
    t0 = time.time()
    OUT.mkdir(exist_ok=True)
    support.body_header()                 # core/interp.c takes the body's numbers from body.h
    warn = ["-std=gnu11", "-Wall", "-Wextra", "-Werror", "-I", "core", "-I", "tests", "-I", "out/tests/gen"]
    r = subprocess.run(ZIG + ["-O2"] + warn + SOURCES + ["-o", str(OUT / "alapply.exe")], cwd=str(LOADER), capture_output=True, text=True)
    ok(r.returncode == 0, "the check, the memory view and the interpreter build for this PC with every warning an error" + ("" if r.returncode == 0 else ":\n" + r.stderr[-3000:]))
    r = subprocess.run(bash_cmd("cd '%s' && gcc -O1 -g -fsanitize=address,undefined -fno-sanitize-recover=all -std=gnu11 -Wall -Wextra -Werror -I core -I tests -I out/tests/gen %s -o out/alapply_san"
                                % (wsl_path(LOADER), " ".join(SOURCES))), capture_output=True, text=True)
    where = "natively on Linux" if LINUX_NATIVE else "in WSL"
    ok(r.returncode == 0, "they build %s with the address and undefined-behaviour sanitizers" % where + ("" if r.returncode == 0 else ":\n" + r.stderr[-3000:]))
    stub = OUT / "interp_stub.c"
    stub.write_text('#include "interp.h"\nvoid _start(void) { volatile int e = al_apply_module(0, 0, 0, 0, 0, 0) + app_open(0, 0, 0); (void)e; for (;;) { } }\n', encoding="utf8", newline="\n")
    r = subprocess.run(ZIG + ["-target", "aarch64-linux-gnu", "-O1", "-nostdlib", "-ffreestanding", "-fno-builtin", "-fno-stack-protector", "-static", "-fno-pic", "-no-pie",
                              "-Wl,-e,_start", "-Wl,--no-undefined"] + warn + SOURCES[:4] + [str(stub), "-o", str(OUT / "interp_free_check")], cwd=str(LOADER), capture_output=True, text=True)
    ok(r.returncode == 0, "they link for the camera with no library at all" + ("" if r.returncode == 0 else ":\n" + r.stderr[-3000:]))
    if not all(g for g, _ in results):
        return finish()

    clo, chi = code_range()
    FILES = [("appFw.so", clo, chi), (".code", 0, 0), (".data", 0, 0)]
    wanted = sys.argv[1:] or ["big6_v1", "dsqmenu_v5", "dsqmenu_v7", "ogmenu_v5", "ogmenu_pal_v5", "ppitems_blk_v4", "ppitems_v4"]
    CLASS = {"big6_v1": "data"}
    kept = {}
    for design in wanted:
        if not (HELPER / ("expected_pb_%s.h" % design)).is_file() or not (HELPER / ("libJit_level37_%s.so" % design)).is_file():
            print("NOTE  %s: its files are not here; left out" % design)
            continue
        print("== %s" % design)
        H = EP.header(design)
        needs = None
        block = MB.through(design)
        if block:                                           # it goes through another design's block: start from the memory with that applied
            if block not in kept:
                print("NOTE  %s needs %s first; left out" % (design, block))
                continue
            stock_kit, stock_mine, slots = kept[block]
            needs = (EP.header(block)["ptr"][0]["va"], EP.header(block)["ptr"][0]["new"])
        else:
            stock_kit = EP.camera(design, tree=bool(H["trees"]))
            stock_mine = copy.deepcopy(stock_kit)
            slots = slots_for(stock_mine, H)
        mod = pb2mod.module(H, design.replace("_", "-"), CLASS.get(design, "code"), needs=needs)
        data = bundle([mod])
        kr, ktext = kit_run(design, stock_kit)
        ok(kr.bad is None and "\nDONE: " in ktext, "the kit's level-37 library, in the kit's emulation, reports DONE")
        lines, after, pages = apply(stock_mine, data, slots, FILES)
        mine = put(stock_mine, after)
        n_w = sum(1 for o in mod["ops"] if o["op"] in ("write", "ptr", "tree") and not o.get("check"))
        ok(lines[:2] == ["check 0", "maps 0"] and answers(lines) == ["APPLIED"],
           "the loader accepts the bundle made from the design (%d records, %d of them writes; %d bytes) and applies it: %s" % (len(mod["ops"]), n_w, len(data), lines[-1] if lines else ""))
        ok(EP.mem_equal(kr.mem, mine), "the memory afterwards is the kit's, byte for byte, in every page either touched (%d pages handed to the loader)" % len(pages))
        lines_s, after_s, _ = apply(stock_mine, data, slots, FILES, how="san", pages=pages)
        ok(lines_s == lines and after_s == after, "the same answers and the same memory under the sanitizers")
        lines2, after2, _ = apply(mine, data, slots, FILES)
        ok(answers(lines2) == ["ALREADY"] and EP.mem_equal(put(mine, after2), mine), "a second run: applied already, nothing written")
        kept[design] = (kr.mem, mine, slots)

        writes = [o for o in mod["ops"] if o["op"] == "write" and o["file"] == "appFw.so"]
        guards = [o for o in mod["ops"] if o["op"] == "guard"]
        base = EP.APP_BASE

        def spoil(addr, model=stock_mine):
            m = copy.deepcopy(model)
            pg = m.page((base + addr) & ~0xFFF)
            pg[(base + addr) & 0xFFF] ^= 0x5A
            return m
        if writes:
            m = spoil(int(writes[-1]["addr"], 16))
            l3, a3, _ = apply(m, data, slots, FILES, how="san")
            ok(answers(l3) == ["OTHER"] and EP.mem_equal(put(m, a3), m), "one site holding other bytes than its old or new ones: refused, nothing written")
        if guards:
            m = spoil(int(guards[-1]["addr"], 16))
            l3, a3, _ = apply(m, data, slots, FILES, how="san")
            ok(answers(l3) == ["GUARD"] and EP.mem_equal(put(m, a3), m), "one guard not holding: refused, nothing written")
        if H["trees"]:
            m = EP.camera(design, group_drop=(H["trees"][0]["key"],)) if H["trees"][0]["va"] == 0x7614208 else None
            if m is not None:
                s2 = slots_for(m, H)
                l3, a3, _ = apply(m, data, s2, FILES, how="san")
                ok(answers(l3) == ["UNREAD"] and EP.mem_equal(put(m, a3), m), "a key missing from the application's map: refused, nothing written")
        tried = sorted({1, 2, max(1, n_w // 3), max(1, n_w // 2), max(1, n_w - 1), n_w})
        undone = []
        for k in tried:
            l4, a4, _ = apply(stock_mine, data, slots, FILES, fail=k, how="san")
            undone.append(answers(l4) == ["FAILED_UNDONE"] and EP.mem_equal(put(stock_mine, a4), stock_mine))
        ok(all(undone), "a write that fails (having landed in part) at write %s of %d: every place written is put back; the memory is as before, to the byte" % (
            ", ".join(map(str, tried)), n_w))

    # ---- what a module may say of itself
    if "big6_v1" in kept and (HELPER / "expected_pb_ogmenu_v5.h").is_file():
        print("== class")
        H = EP.header("ogmenu_v5")
        stock = EP.camera("ogmenu_v5", tree=False)
        slots = slots_for(stock, H)
        liar = pb2mod.module(H, "liar", "data")
        liar["kind"] = "patchset"
        l5, a5, _ = apply(stock, bundle([liar]), slots, FILES, how="san")
        ok(answers(l5) == ["CLASS"] and EP.mem_equal(put(stock, a5), stock), "a module that says it only writes data, and would write program code: refused, nothing written")
        ok(CLASS["big6_v1"] == "data", "Big 6 was applied above as a data-only module: its three bytes are in a table of appFw.so, outside its program code (0x%x to 0x%x)" % (clo, chi))
    # ---- one bundle for a camera set to NTSC or to PAL: a choice of two Open Gate menus
    if all((HELPER / ("expected_pb_%s.h" % d)).is_file() and (HELPER / ("libJit_level37_%s.so" % d)).is_file() for d in ("ogmenu_v5", "ogmenu_pal_v5")):
        print("== choice: the Open Gate menu for NTSC or for PAL in one bundle")
        pair = (("ogmenu_v5", "NTSC"), ("ogmenu_pal_v5", "PAL"))
        mods = []
        for d, state in pair:
            m = pb2mod.module(EP.header(d), d.replace("_", "-"), "code")
            m["ops"].insert(0, MB.when_record(state, 1))
            mods.append(m)
        data = bundle(mods, core=2)
        ok(alb.check(data, PUB, {"model": A7IV[0], "firmware": A7IV[1], "core_api": 2, "windows": [], "app_files": ["appFw.so", ".code", ".data"]}) == 0,
           "the bundle with both (each starting with a WHEN on appFw.so 0x%x, choice 1) passes alb.py's check" % MB.NTSC_PAL_PLACE)
        place = EP.APP_BASE + MB.NTSC_PAL_PLACE

        def state_model(design, entry):
            m = EP.camera(design, tree=bool(EP.header(design)["trees"]))
            if entry is not None:
                assert m.write(place, entry) == len(entry)
            return m
        for (d, state), want in zip(pair, (["APPLIED", "SKIPPED"], ["SKIPPED", "APPLIED"])):
            stock = state_model(d, MB.STATES[state])
            kit_stock = copy.deepcopy(stock)
            slots = slots_for(stock, EP.header(d))
            kr, ktext = kit_run(d, kit_stock)
            lines, after, pages = apply(stock, data, slots, FILES)
            mine = put(stock, after)
            said = [ln for ln in lines if ln.startswith("say not for this camera's state")]
            ok(lines[:2] == ["check 0", "maps 0"] and answers(lines) == want and kr.bad is None and "\nDONE: " in ktext and len(said) == 1,
               "a camera set to %s (the entry reads 124, %d, %d): %s is applied, the other skipped: %s" % (state, *struct.unpack("<II", MB.STATES[state][4:]), d, answers(lines)))
            ok(EP.mem_equal(kr.mem, mine), "  and the memory afterwards is what the kit's own %s library leaves, byte for byte (%d pages)" % (d, len(pages)))
            l2, a2, _ = apply(stock, data, slots, FILES, how="san", pages=pages)
            ok(l2 == lines and a2 == after, "  the same under the sanitizers")
            l3, a3, _ = apply(mine, data, slots, FILES)
            ok(answers(l3) == [w.replace("APPLIED", "ALREADY") for w in want] and EP.mem_equal(put(mine, a3), mine), "  a second run: applied already and skipped, nothing written")
        for label, entry in (("the entry never set (zeros, as before the camera's rules first ran)", None),
                             ("the entry holding the value PRM_ALL (4900)", MB.STATES["NTSC"][:4] + struct.pack("<II", 4900, 4900)),
                             ("the model's value NTSC but the rules' value PAL", MB.STATES["NTSC"][:8] + MB.STATES["PAL"][8:]),
                             ("another parameter's number in the first word", struct.pack("<I", 125) + MB.STATES["NTSC"][4:])):
            stock = state_model("ogmenu_v5", entry)
            slots = slots_for(stock, EP.header("ogmenu_v5"))
            lines, after, _ = apply(stock, data, slots, FILES, how="san")
            ok(answers(lines) == ["SKIPPED", "SKIPPED"] and EP.mem_equal(put(stock, after), stock),
               "%s: both skipped, nothing written; the gate's report would show the place's bytes (%s)" % (label, said and [ln for ln in lines if ln.startswith("say not")][0].split(": ", 2)[-1]))
        both = [dict(m, ops=list(m["ops"])) for m in mods]
        both[1]["ops"][0] = dict(both[1]["ops"][0], bytes=MB.STATES["NTSC"].hex())
        ok(alb.check(bundle(both, core=2), PUB, {"model": A7IV[0], "firmware": A7IV[1], "core_api": 2, "windows": [], "app_files": ["appFw.so", ".code", ".data"]}) == alb.E["CHOICE"],
           "the same two with the same WHEN bytes: the check refuses the bundle (two modules of one choice could both be applied)")
    print("      %.0f s" % (time.time() - t0))
    return finish()


def finish():
    bad = [t for g, t in results if not g]
    tail = "ALL PASS (%d checks)" % len(results) if not bad else "FAILED: %d of %d" % (len(bad), len(results))
    print(tail)
    (HERE / "RESULT_test_interp.txt").write_text("test_interp.py, %s\n" % time.strftime("%Y-%m-%d %H:%M:%S") + "".join("%s  %s\n" % ("PASS" if g else "FAIL", t) for g, t in results)
                                                 + tail + "\n", encoding="utf8", newline="\n")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
