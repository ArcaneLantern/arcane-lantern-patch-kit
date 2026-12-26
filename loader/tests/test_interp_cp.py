# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
# Copyright (C) 2026 Maximapple (contributor; see NOTICE)

"""Tests of core API 4 (ArcaneLantern Boot 1.3, 2026-12-10): the interpreter's spaces CP and AVCAM, the compiled check dmm_units_free,
appFw.so's zero tail, and tools/words2mod.py, which turns the kit's coprocessor and appFw step designs into bundle modules.
Nothing here touches a camera.

  C:\\Python313\\python.exe -B loader\\tests\\test_interp_cp.py

The reference is the kit itself (camera_tests/CT6_memory_read_check/helper/emu_built.py), whose models the kit's own step libraries were
emulated on:
  nrsoff_v1, lcdfill_v2   words_model() with the design set: every page a site or a guard lies in, the design's stock bytes in place;
  dmmwb4688_v1            dmm_state_pages(): the firmware's OWN memory-manager code (build/emu_dmm_server.py) after it has parsed
                          the camera's DmmCfg.bin and served opens and frees; dmm_allocator_after() runs that code again on the
                          records the loader left, so the effect is the firmware's, not a comparison of bytes alone;
  lcdcycle_v7             the kit's appFw.so model (emu_pb.camera: the real 6.02 file at the camera's addresses) and the real 6.02
                          av-cam.bin; the result against the design file's own 91 patches.
The loader's C (bundle check, memory view, interpreter) is the one tests/test_interp.py builds (out/alapply.exe, with its
sanitizer twin); the snapshot gets the ALCPAV1 section (tests/interp_main.c). Writes loader\\tests\\RESULT_test_interp_cp.txt.
"""
import copy
import json
import os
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
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(LOADER / "tools"))
sys.path.insert(0, str(HELPER))
import test_interp as TI  # noqa: E402
import alb  # noqa: E402
import words2mod  # noqa: E402
import emu_built as E  # noqa: E402
import emu_pb as EP  # noqa: E402

AVCAM = ROOT / "work/extracted/a7iv_602/0700_part_image/dev/nflasha3/av-cam.bin"
WINDOWS = [(4, 0xD7B580, 0x140), (4, 0x1A39180, 0x40), (4, 0x1E4BC0, 0x40), (4, 0x1F78680, 0x40), (4, 0x1F78700, 0x40)]
TAILS = [("appFw.so", 0x50BBA57, 0x50BC000)]
POLICY = {"model": TI.A7IV[0], "firmware": TI.A7IV[1], "core_api": 4, "windows": [["cp", hex(b), hex(n)] for _, b, n in WINDOWS],
          "app_files": ["appFw.so", ".code", ".data"]}
results = TI.results
ok = TI.ok
MAGIC = b"ALCPAV1\n"


def apply(model, data, cp, av, fail_cp=0, how="native", pages=None, core=4, windows=WINDOWS, tails=TAILS, slots=(0, 0, 0, 0), seen=None):
    """Runs the loader's C with the CP and AVCAM spaces. Returns (lines, app pages after, cp pages after). Neither model changes.
    `seen`, a set, gets the addresses of the application pages the C asked for (the whole-loader emulation dumps them)."""
    pages = dict(pages or {})
    cp_given, av_given = {}, {}
    clo, chi = TI.code_range()
    files = [("appFw.so", clo, chi), (".code", 0, 0), (".data", 0, 0)]
    while True:
        snap = b"ALSNAP1\n"
        maps = model.maps_text()
        snap += struct.pack("<I", len(maps)) + maps + struct.pack("<QQQQ", *slots)
        snap += struct.pack("<I", len(files)) + b"".join(n.encode().ljust(32, b"\0") + struct.pack("<QQ", lo, hi) for n, lo, hi in files)
        snap += TI.A7IV[0].encode().ljust(16, b"\0") + TI.A7IV[1].encode().ljust(32, b"\0") + struct.pack("<I", 0) + TI.PUB + struct.pack("<I", len(data)) + data
        snap += struct.pack("<I", len(pages)) + b"".join(struct.pack("<Q", a) + bytes(p) for a, p in sorted(pages.items()))
        snap += MAGIC + struct.pack("<I", fail_cp)
        snap += struct.pack("<I", len(windows)) + b"".join(struct.pack("<IQQ", s, b, n) for s, b, n in windows)
        snap += struct.pack("<I", len(tails)) + b"".join(n.encode().ljust(32, b"\0") + struct.pack("<QQ", lo, hi) for n, lo, hi in tails)
        for g in (cp_given, av_given):
            snap += struct.pack("<I", len(g)) + b"".join(struct.pack("<Q", a) + bytes(p) for a, p in sorted(g.items()))
        (OUT / "snapcp.bin").write_bytes(snap)
        env = dict(os.environ, ALAPPLY_CORE_API=str(core), ALAPPLY_TRY_OK="0")
        if how == "native":
            r = subprocess.run([str(OUT / "alapply.exe"), "snapcp.bin", "snapcp_out.bin"], capture_output=True, text=True, cwd=str(OUT), env=env)
        else:
            r = subprocess.run(TI.bash_cmd("cd '%s' && ASAN_OPTIONS=detect_leaks=0 ALAPPLY_CORE_API=%d ALAPPLY_TRY_OK=0 ./alapply_san snapcp.bin snapcp_out.bin"
                                           % (TI.wsl_path(OUT), core)), capture_output=True, text=True)
        if r.returncode:
            return ["CRASH %s %s" % (r.returncode, r.stderr[-800:])], {}, {}
        lines, new = r.stdout.splitlines(), 0
        for ln in lines:
            w = ln.split()
            if not w or w[0] not in ("MISSING", "MISSINGCP", "MISSINGAV"):
                continue
            a = int(w[1], 16)
            if w[0] == "MISSING":
                pg = copy.deepcopy(model).page(a)
                if pg is not None and a not in pages:
                    pages[a], new = bytes(pg), new + 1
            elif w[0] == "MISSINGCP" and a in cp and a not in cp_given:
                cp_given[a], new = bytes(cp[a]), new + 1
            elif w[0] == "MISSINGAV" and a in av and a not in av_given:
                av_given[a], new = bytes(av[a]), new + 1
        if not new:
            break
    if seen is not None:
        seen.update(pages)
    out = (OUT / "snapcp_out.bin").read_bytes()
    after, o = {}, 0
    while o < len(out) and out[o:o + 8] != MAGIC:
        after[struct.unpack_from("<Q", out, o)[0]] = out[o + 8:o + 8 + 4096]
        o += 4104
    cp_after = {}
    if out[o:o + 8] == MAGIC:
        o += 8
        for g in (cp_after, {}):
            n, = struct.unpack_from("<I", out, o)
            o += 4
            for _ in range(n):
                g[struct.unpack_from("<Q", out, o)[0]] = out[o + 8:o + 8 + 4096]
                o += 4104
    return [ln for ln in lines if not ln.split()[0].startswith("MISSING")], after, cp_after


def merged(cp, after):
    m = {a: bytes(v) for a, v in cp.items()}
    m.update(after)
    return m


def poked(pg, a, data):
    out = {k: bytearray(v) for k, v in pg.items()}
    out[a & ~0xFFF][(a & 0xFFF):(a & 0xFFF) + len(data)] = data
    return {k: bytes(v) for k, v in out.items()}


def word_pages(design):
    E.DESIGN = design
    pg = E.words_model()
    pg.pop(0x143C000, None) if not any(a & ~0xFFF == 0x143C000 for a, _, _ in words2mod.words(design)[0]) else None
    return pg


def main():
    t0 = time.time()
    if not (OUT / "alapply.exe").is_file():
        raise SystemExit("run tests/test_interp.py first (it builds out/alapply.exe)")
    # ---------------------------------------------------------------- the converter against the kit's tables and design files
    mods = {d: f(d, d.replace("_", "-")) for f, d in ((words2mod.words_module, "nrsoff_v1"), (words2mod.dmm_module, "dmmwb4688_v1"),
                                                      (words2mod.words_module, "lcdfill_v2"), (words2mod.mp_module, "lcdcycle_v7"))}
    for d in ("nrsoff_v1", "lcdfill_v2"):
        design = json.loads((ROOT / "modding/designs" / (d + ".json")).read_text(encoding="utf8"))
        got = [(int(o["addr"], 16), o["old"], o["new"]) for o in mods[d]["ops"] if o["op"] == "write"]
        want = [(int(s["ram_address"], 16), s["old"], s["new"]) for s in design["sites"]]
        ok(got == want and not any("mask" in s for s in design["sites"]), "%s: the module writes the design file's %d words, in its order, whole" % (d, len(want)))
    E.DESIGN = "dmmwb4688_v1"
    got = [(int(o["addr"], 16), bytes.fromhex(o["old"]), bytes.fromhex(o["new"])) for o in mods["dmmwb4688_v1"]["ops"] if o["op"] == "write"]
    ok(got == E.dmm_sites(), "dmmwb4688_v1: the module writes the design file's four words, in its order")
    design = json.loads((ROOT / "modding/designs/lcdcycle_v7.json").read_text(encoding="utf8"))
    want = bytearray(), bytearray()
    cave = sorted((int(p["file_off"], 16), bytes.fromhex(p["old"]), bytes.fromhex(p["new"])) for p in design["patches"] if p["kind"] == "cave")
    hook = [(int(p["file_off"], 16), bytes.fromhex(p["old"]), bytes.fromhex(p["new"])) for p in design["patches"] if p["kind"] != "cave"]
    got = [(int(o["addr"], 16), bytes.fromhex(o["old"]), bytes.fromhex(o["new"])) for o in mods["lcdcycle_v7"]["ops"] if o["op"] == "write"]
    ok(len(design["patches"]) == 91 and got == [(cave[0][0], b"".join(c[1] for c in cave), b"".join(c[2] for c in cave))] + hook
       and cave[0][0] + sum(len(c[1]) for c in cave) == 0x50BC000 and all(p["binary"] == "appFw.so" for p in design["patches"]),
       "lcdcycle_v7: the module writes the design file's 91 patches: the cave whole (0x50bba60-0x50bc000) first, then the hook")
    ok([(o["space"], int(o["addr"], 16)) for o in mods["lcdcycle_v7"]["ops"] if o["op"] == "guard" and o["space"] == "avcam"] == [("avcam", 0x381B40), ("avcam", 0x3838BC)],
       "lcdcycle_v7: the two av-cam guards, read only")

    # ---------------------------------------------------------------- the bundle check (core API 4)
    allm = [mods[d] for d in ("nrsoff_v1", "dmmwb4688_v1", "lcdfill_v2", "lcdcycle_v7")]
    data = TI.bundle(allm, core=4)
    ok(alb.check(data, TI.PUB, POLICY) == 0, "the bundle of the four modules (core API 4) passes the check with the version 1.3 policy")
    ok(alb.check(data, TI.PUB, dict(POLICY, core_api=3, windows=[])) == alb.E["NO_TARGET"] or alb.check(data, TI.PUB, dict(POLICY, core_api=3, windows=[])) == alb.E["CORE_API"],
       "a version 1.2 core (API 3) does not apply it (%s)" % alb.REASONS[alb.check(data, TI.PUB, dict(POLICY, core_api=3, windows=[]))])
    for label, w in (("a window one line narrower", [WINDOWS[0][:2] + (0x100,)] + WINDOWS[1:]), ("no window at all", [])):
        pol = dict(POLICY, windows=[["cp", hex(b), hex(n)] for _, b, n in w])
        ok(alb.check(data, TI.PUB, pol) == alb.E["POLICY"], "with %s the check refuses it (POLICY)" % label)
    for space, addr in (("cp", 0x10FE5D0), ("cp", 0x1232FB8), ("avcam", 0x381B40)):
        bad = {"name": "x", "version": 1, "class": "data", "kind": "patchset", "ops": [{"op": "write", "space": space, "addr": hex(addr), "old": "00000000", "new": "01000000"}]}
        ok(alb.check(TI.bundle([bad], core=4), TI.PUB, POLICY) == alb.E["POLICY"], "a write to %s 0x%x (no window: %s) is refused (POLICY)"
           % (space, addr, "a saved area" if space == "cp" else "the av-cam image is read only"))
    chk = {"name": "c", "version": 1, "class": "data", "kind": "patchset", "ops": [mods["dmmwb4688_v1"]["ops"][0]]}
    ok(alb.check(TI.bundle([chk], core=4), TI.PUB, dict(POLICY, core_api=3)) != 0, "a CHECK record on a core of API 3: refused by the check")

    # ---------------------------------------------------------------- the coprocessor modules on the kit's models
    E.DESIGN = "dmmwb4688_v1"
    stock_dmm = E.dmm_state_pages()
    busy = E.dmm_state_pages(opens=(0x43E, 0x43E, 0x4B8), frees=(0, 1))
    merged_back = E.dmm_state_pages(opens=(0x43E, 0x43E, 0x4B8), frees=(0, 1, 2))
    words = {}
    for d in ("nrsoff_v1", "lcdfill_v2"):
        words.update(word_pages(d))
    assert not set(words) & set(stock_dmm)

    def cp_model(dmm):
        m = dict(dmm)
        m.update(words)
        return m
    sites = [(int(o["addr"], 16), bytes.fromhex(o["old"]), bytes.fromhex(o["new"])) for d in ("nrsoff_v1", "dmmwb4688_v1", "lcdfill_v2") for o in mods[d]["ops"] if o["op"] == "write"]
    stock = cp_model(stock_dmm)
    applied = stock
    for a, old, new in sites:
        assert applied[a & ~0xFFF][a & 0xFFF:(a & 0xFFF) + 4] == old
        applied = poked(applied, a, new)
    cpmods = [mods[d] for d in ("nrsoff_v1", "dmmwb4688_v1", "lcdfill_v2")]
    data3 = TI.bundle(cpmods, core=4)
    app0 = EP.camera("big6_v1", tree=False)
    av_img = AVCAM.read_bytes()
    av = {a: av_img[a:a + 4096] for a in range(0x381000, 0x384000, 0x1000)}

    lines, after, cpa = apply(app0, data3, stock, av)
    m = merged(stock, cpa)
    ok(TI.answers(lines) == ["APPLIED"] * 3, "on a camera cold-booted with the dial on stills the three are applied: %s" % TI.answers(lines))
    ok(m == applied, "coprocessor memory afterwards: as before with exactly the %d words of the three designs changed" % len(sites))
    ok(EP.mem_equal(TI.put(app0, after), app0), "nothing of the camera application is written")
    got = E.dmm_allocator_after(m, (0x43E, 0x43E, 0x4B7, 0x4B8))
    E.DESIGN = "dmmwb4688_v1"
    new_size = int.from_bytes(E.dmm_sites()[0][2], "little")
    ok(got == [(0x43E, True, new_size), (0x43E, True, new_size), (0x4B7, True, 3317760), (0x4B8, True, 13271040)],
       "then the firmware's own allocator on the records the loader left: opens of 0x43e return %d bytes (the kit's own check)" % new_size)
    lines_s, _, cpa_s = apply(app0, data3, stock, av, how="san")
    ok(lines_s == lines and cpa_s == cpa, "the same answers and the same memory under the sanitizers")
    lines2, _, cpa2 = apply(app0, data3, applied, av)
    ok(TI.answers(lines2) == ["ALREADY"] * 3 and merged(applied, cpa2) == applied, "a second run: applied already, nothing written")
    applied_busy = cp_model(busy)
    for a, old, new in sites:
        applied_busy = poked(applied_busy, a, new)
    lines2, _, cpa2 = apply(app0, data3, applied_busy, av)
    ok(TI.answers(lines2) == ["ALREADY"] * 3, "applied, then the dial on movie (units of the new division in use): still applied already, the check not asked")

    lines, _, cpa = apply(app0, data3, cp_model(busy), av)
    ok(TI.answers(lines) == ["APPLIED", "CHECK"] and merged(cp_model(busy), cpa) == poked(cp_model(busy), *sites[0][::2]),
       "a block still divided as the present records say (one unit in use: the dial on movie since the cold boot): nrsoff applied, "
       "dmmwb4688 refused by the compiled check with nothing written, lcdfill not tried: %s" % TI.answers(lines))
    ok(any("a unit of a listed key exists" in ln for ln in lines), "and the loader says why")
    lines, _, cpa = apply(app0, data3, cp_model(merged_back), av)
    ok(TI.answers(lines) == ["APPLIED"] * 3, "objects left over from a division merged back do not stop it (the kit's own case): %s" % TI.answers(lines))

    E.DESIGN = "dmmwb4688_v1"
    S = E.dmm_sites()
    for label, a, d, want in (
            ("a site's record differs from the file beside the site (its attributes)", S[0][0] + 4, b"\x0e", "GUARD"),
            ("the parent's record differs from the file (its size)", 0x1F76244 + 12, b"\x00\x00\x50\x04", "GUARD"),
            ("a site holds neither its file bytes nor its new bytes", S[1][0], b"\x00\x00\x00\x02", "OTHER"),
            ("the workspace pointer is null", 0x1472ABC, bytes(4), "UNREAD"),
            ("the unit-object pointer does not belong to the workspace", 0x1472610, (0x2810000).to_bytes(4, "little"), "UNREAD")):
        odd = poked(stock, a, d)
        lines, _, cpa = apply(app0, data3, odd, av)
        ok(TI.answers(lines) == ["APPLIED", want] and merged(odd, cpa) == poked(odd, *sites[0][::2]),
           "%s: dmmwb4688 %s, nothing of it written, lcdfill not tried" % (label, want))
    lines, _, cpa = apply(app0, data3, poked(stock, 0x1E4BB8, b"\x00"), av)
    ok(TI.answers(lines) == ["APPLIED", "APPLIED", "GUARD"], "an lcdfill guard not as in the file: lcdfill refused, nothing of it written")

    n_lcd = sum(1 for o in mods["lcdfill_v2"]["ops"] if o["op"] == "write")
    for k in range(1, n_lcd + 1):                          # each write of lcdfill's that fails (it is the 3rd module: 1 + 4 writes before it)
        lines, _, cpa = apply(app0, data3, stock, av, fail_cp=1 + 4 + k)
        want_mem = stock
        for a, old, new in sites[:5]:
            want_mem = poked(want_mem, a, new)
        if not ok(TI.answers(lines) == ["APPLIED", "APPLIED", "FAILED_UNDONE"] and merged(stock, cpa) == want_mem,
                  "lcdfill's write %d of %d fails (half landed): every word of it put back; the two modules before it stay applied" % (k, n_lcd)):
            break
    lines, _, cpa = apply(app0, data3, stock, av, fail_cp=2)
    ok(TI.answers(lines) == ["APPLIED", "FAILED_UNDONE"] and merged(stock, cpa) == poked(stock, *sites[0][::2]), "dmmwb4688's first write fails: put back")
    lines, _, cpa = apply(app0, TI.bundle(cpmods, core=4), stock, av, core=4, windows=[], tails=[])
    ok(TI.answers(lines) == [] and lines and lines[0].startswith("check ") and lines[0] != "check 0", "a core whose policy has no window: the check refuses the bundle (%s)" % (lines[:1],))

    # ---------------------------------------------------------------- lcdcycle_v7: appFw.so's zero tail and the av-cam guards
    data_l = TI.bundle([mods["lcdcycle_v7"]], core=4)
    base = EP.APP_BASE
    lines, after, _ = apply(app0, data_l, stock, av)
    mine = TI.put(app0, after)
    ok(TI.answers(lines) == ["APPLIED"], "lcdcycle_v7: applied (%s)" % (lines[-1] if lines else ""))
    want_app = copy.deepcopy(app0)
    for p in design["patches"]:
        want_app.write(base + int(p["file_off"], 16), bytes.fromhex(p["new"]))
    ok(EP.mem_equal(mine, want_app), "the application's memory afterwards: the stock file's with the design's 91 patches in place, byte for byte")
    lines_s, after_s, _ = apply(app0, data_l, stock, av, how="san")
    ok(lines_s == lines and after_s == after, "the same under the sanitizers")
    lines2, after2, _ = apply(mine, data_l, stock, av)
    ok(TI.answers(lines2) == ["ALREADY"], "a second run: applied already")
    lines, after, _ = apply(app0, data_l, stock, av, tails=[])
    ok(TI.answers(lines) == ["UNREAD"] and EP.mem_equal(TI.put(app0, after), app0), "a core that does not permit the tail: not applied, nothing written (%s)" % TI.answers(lines))
    odd = dict(av)
    odd[0x381000] = odd[0x381000][:0xB40] + b"\x02" + odd[0x381000][0xB41:]
    lines, after, _ = apply(app0, data_l, stock, odd)
    ok(TI.answers(lines) == ["GUARD"] and EP.mem_equal(TI.put(app0, after), app0), "an av-cam guard not as in the file: refused, nothing written (%s)" % TI.answers(lines))
    spoilt = copy.deepcopy(app0)
    spoilt.write(base + 0x50BBF00, b"\x01")
    lines, after, _ = apply(spoilt, data_l, stock, av)
    ok(TI.answers(lines) == ["OTHER"] and EP.mem_equal(TI.put(spoilt, after), spoilt), "a byte of the tail not zero (something else uses it): refused, nothing written (%s)" % TI.answers(lines))
    lines, after, _ = apply(app0, data_l, stock, {})
    ok(TI.answers(lines) == ["UNREAD"] and EP.mem_equal(TI.put(app0, after), app0), "the av-cam image cannot be read: refused, nothing written (%s)" % TI.answers(lines))

    TI.results[:] = results
    print("      %d s" % (time.time() - t0))
    lines = ["%s  %s" % ("PASS" if g else "FAIL", t) for g, t in results]
    n_fail = sum(1 for g, _ in results if not g)
    lines.append("ALL PASS (%d checks)" % len(results) if not n_fail else "FAILED: %d of %d" % (n_fail, len(results)))
    (HERE / "RESULT_test_interp_cp.txt").write_bytes(("\n".join(lines) + "\n").encode("utf8"))
    print(lines[-1])
    return 1 if n_fail else 0


if __name__ == "__main__":
    sys.exit(main())
