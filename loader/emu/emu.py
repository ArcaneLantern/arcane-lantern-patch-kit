# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

"""emu.py: the loader's whole emulation on ONE BODY'S OWN FILES (loader/RULES.md section 5: a body gets the loader only after its build
passes this). NOTHING HERE TOUCHES A CAMERA.

    python -B loader/emu/emu.py <MODEL>/<FW> --firmware <the body's extracted update> [--initrd <its main initrd's root, in WSL>] [--record]
                                [--only starter,ram,switch]   (some parts alone, to look into them; such a run is never recorded)

What it does, in order:
  1. builds the body's loader (build.py, from the catalogue's facts; the body's files checked by SHA-256) and checks the kit: its files
     are its pins', no key in it (the starter's key field empty; set_key writes those 32 bytes and nothing else);
  2. makes the model of the camera application's memory from the body's own im.elf, appFw.so, libMWF.so and libsencore.so (model.py)
     and the cards (cards.py: the catalogue's modules for the body and five test modules, signed with the emulation's own key);
  3. runs the loader's own interpreter on the model (reference.py): what each card must do, page by page;
  4. builds the stand-in for the camera application (stand_in.c) in WSL and runs the cases (inner.py) as root in WSL inside
     `unshare`, on the body's own initrd (busybox, its C library) and Sony's fserr.sh, under qemu-aarch64;
  5. compares the memory the gates left with the reference's, byte for byte; writes out/emu/<MODEL>/<FW>/RESULT.txt.
With --record and every check passed: the result and the build's expected list (sizes and SHA-256 of its files) go into
loader/bodies/<MODEL>/<FW>/, which is what lets the app offer this build (catalogue.py: a loader is offered only with an expected list).

Now for the RAM-only route of a body whose coprocessor facts are not read (platform.json "coprocessor": null). The cases of a body
with coprocessor windows (the writer) are not ported here yet: it stops for such a body.
Needs: Python 3.11 or later, capstone and ziglang (requirements-build.txt); WSL with gcc, qemu-aarch64 under binfmt_misc, unshare,
and the body's main initrd unpacked (default: ~/a7iv/initrd_main_<extracted_as>/root of WSL's first user).
"""
import hashlib
import json
import shutil
import struct
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
LOADER = HERE.parent
for p in (HERE, LOADER, LOADER / "tools", LOADER / "tests"):
    sys.path.insert(0, str(p))
import alb  # noqa: E402
import build as B  # noqa: E402
import cards as K  # noqa: E402
import model as M  # noqa: E402
import reference as R  # noqa: E402

CODE_LEN, DATA_LEN = 0x10000, 0x100000
P0 = (0x6000000000, 0xF000, 0x6000200000, DATA_LEN - 0x1000)              # slots for the reference: any place outside the model
RAM_ROUTE = {"cpw.bin", "inject_stub.bin", "algate_ram", "libJit_alput1_ram.so", "libJit_alput2_ram.so", "libJit_alstart.so", "libJit_alprobe.so"}
lines = []


def ok(cond, text):
    lines.append(("PASS  " if cond else "FAIL  ") + text)
    print(lines[-1], flush=True)
    return bool(cond)


def wsl(p):
    p = str(Path(p).resolve()).replace("\\", "/")
    return "/mnt/%s%s" % (p[0].lower(), p[2:])


def pages_bin(pg):
    return b"".join(struct.pack("<Q", a) + bytes(b) for a, b in sorted(pg.items()))


def read_pages(b):
    return {struct.unpack_from("<Q", b, o)[0]: b[o + 8:o + 4104] for o in range(0, len(b) - 4103, 4104)}


def main(argv):
    t0 = time.time()
    if not argv or "/" not in argv[0] or "--firmware" not in argv:
        print(__doc__)
        return 2
    model, fw = argv[0].split("/", 1)
    firmware = Path(argv[argv.index("--firmware") + 1]).resolve()
    body = B.load_body(model, fw)
    out = LOADER / "out" / "emu" / model / fw
    result = out / "RESULT.txt"
    if body["coprocessor"]["known"]:
        print("STOP: %s %s has coprocessor facts; the writer's cases are not ported into loader/emu yet" % (model, fw))
        return 2
    if out.exists():
        shutil.rmtree(out)
    nbin, kit = out / "sys", out / "kit"
    nbin.mkdir(parents=True)
    lines.append("emu.py, %s, %s %s (%s), firmware files from %s" % (time.strftime("%Y-%m-%d %H:%M:%S"), model, fw, body["version_txt"], firmware.name))

    # ---- 1. the kit
    pins = B.build(body, kit, str(firmware))
    lines.append("NOTE  build %s %s %s; %s" % (pins["build"], pins["version"], pins["build_id"], pins["facts_checked"]))
    bad = [n for n, f in pins["files"].items() if hashlib.sha256((kit / n).read_bytes()).hexdigest() != f["sha256"]]
    ok(not bad, "the kit's files are the ones its pins name (SHA-256)%s" % ("" if not bad else ": NOT %s" % bad))
    gate = (kit / "algate_ram").read_bytes()
    ok(set(pins["files"]) == RAM_ROUTE and pins["installable"] is False and pins["coprocessor_known"] is False and b"/proc/514" not in gate,
       "the RAM-only route only (%d files: no installed gate, no hook, no install library); the gate names no process id" % len(pins["files"]))
    pub = K.public_key()
    starter = (kit / "libJit_alstart.so").read_bytes()
    marks = {n: (kit / n).read_bytes().count(alb.KEY_FIELD_MARK) for n in pins["files"] if n.endswith(".so")}
    keyed = alb.set_key(starter, pub)
    at = alb.key_field(starter)
    diff = [i for i in range(len(starter)) if starter[i] != keyed[i]]
    ok(marks["libJit_alstart.so"] == 1 and all(v == 0 for n, v in marks.items() if n != "libJit_alstart.so") and alb.get_key(starter) is None
       and alb.get_key(keyed) == pub and diff and min(diff) >= at and max(diff) < at + 32 and not (kit / "owner.pub").exists()
       and pub not in b"".join((kit / n).read_bytes() for n in pins["files"]),
       "the kit holds no key: the starter carries one EMPTY key field (no other file has one); set_key writes its 32 bytes (at %#x) and nothing else" % at)
    (nbin / "libJit_alstart_emukey.so").write_bytes(keyed)
    (nbin / "owner.pub").write_bytes(pub)

    # ---- 2. the model and the cards
    files = {}
    for n, f in body["files"].items():
        b = (firmware / f["update_path"]).read_bytes()
        if hashlib.sha256(b).hexdigest() != f["sha256"]:
            print("STOP: %s is not the file the body's facts name" % n)
            return 2
        files[n] = b
        (nbin / n).write_bytes(b)
    mem = M.build(body, files)
    cat_mods = K.catalogue_modules(model, fw)[0]
    maps = M.seed_maps(mem, cat_mods)                                    # the maps the card's TREE records name, as the start-up builds them
    states = M.seed_states(mem, cat_mods)                                # the state words its choices read: the first state's
    regions, own = M.layout(mem)
    (nbin / "layout.bin").write_bytes(regions)
    (nbin / "pages.bin").write_bytes(own)
    (nbin / "mwf_base").write_text("%x\n" % M.MWF)
    (nbin / "sen_base").write_text("%x\n" % M.SEN)
    inj, h = body["inject"], B.h
    fn = body["coprocessor"]["functions"]
    (nbin / "body.txt").write_text("fp_off %s\nstub %s\nstatus %s\nsen_alloc %s\nsen_free %s\nsen_xfer %s\ncp_lo 0\ncp_hi 0\npool_lo 0\npool_hi 0\ndmm_phys 0\n"
                                   % (inj["got_fp"]["value"][2:], inj["stub_at"][2:], inj["status_at"][2:], fn["dmm_alloc"]["offset"][2:],
                                      fn["dmm_free"]["offset"][2:], fn["sen_dma_transfer"]["offset"][2:]))
    (nbin / "body.json").write_text(json.dumps({"model": model, "firmware": fw, "version_txt": body["version_txt"], "fp": h(inj["got_fp"]["value"]),
                                                "arg": h(inj["got_arg"]["value"]), "status": h(inj["status_at"])}))
    stub = bytearray((kit / "inject_stub.bin").read_bytes())
    struct.pack_into("<Q", stub, len(stub) - 8, M.MWF + h(inj["got_fp"]["value"]))
    (nbin / "stub_expected.bin").write_bytes(bytes(stub))
    shutil.copy(kit / "cpw.bin", nbin / "cpw_expected.bin")
    # Sony's fserr.sh under a name of its own: the inner script is process 1 of the sandbox, and the gate waits while any process's
    # command line names fserr.sh or dosfsck (Sony's check of the partition), so no argument may hold those words
    shutil.copy(firmware / "0700_part_image/dev/nflasha15/bin/fserr.sh", nbin / "sony_check_script")
    import test_fatro
    (nbin / "blank_card.img").write_bytes(bytes(test_fatro.fmt_exfat(16 * 1024 * 1024)))
    cs, srcs, info = K.make(body, files["appFw.so"])
    if maps:
        lines.append("NOTE  the camera application's maps that the card's tree records name, as its start-up builds them (model.py): %s; only "
                     "those keys, each holding the value its record expects" % "; ".join("appFw.so %#x, %d keys" % (c, len(k)) for c, k in sorted(maps.items())))
    if states:
        lines.append("NOTE  the camera's state words that the card's choices read, which the start-up fills (model.py): this model is a camera "
                     "in the state of %s; the reference is run in the other states too" % ", ".join(sorted(states.values())))
    t = info["tail"]
    lines.append("NOTE  appFw.so's zero tail after its code: %s-%s, %d bytes; %s" % (t["from"], t["to"], t["bytes"], "it runs to the end of its page: the loader "
                 "lends it, and emu-code-v1 writes 16 bytes there" if t["lent"] else "the next segment's bytes start inside its page: the loader does not lend "
                 "it (core/appmem.c), so a module's code for this body goes in the code slot; emu-code-v1 writes no tail here"))
    plan = {}
    for n, b in cs.items():
        plan[n] = {"ALANTERN.BIN": "card_%s.bin" % n} if b is not None else {}
        if b is not None:
            (nbin / ("card_%s.bin" % n)).write_bytes(b)
    (nbin / "cards.json").write_text(json.dumps(plan))
    pol = K.policy(body)
    inv = {v: k for k, v in alb.E.items()}
    checks = {n: alb.check(b, pub, pol) for n, b in cs.items() if b is not None}
    ok(checks == {"main": 0, "try": 0, "wake": 0, "cp": alb.E["POLICY"], "other": alb.E["NO_TARGET"], "badsig": alb.E["SECTION_HASH"]}
       and alb.check(cs["try"], pub, K.policy(body, try_ok=False)) == alb.E["TRY"],
       "the cards (%s; the catalogue's features: %s) under the body's policy (alb.py): main, try and wake pass; cp POLICY, other NO_TARGET, badsig "
       "SECTION_HASH; an installed gate would refuse the try-out card (TRY)%s" % (", ".join(sorted(cs)), ", ".join(info["catalogue_features"]) or "none",
                                                                                  "".join("; left off (the card builder refuses it here): %s" % w
                                                                                          for f, w in info["catalogue_left"])))

    # ---- 3. the reference
    ref = R.Reference(model, fw, out / "ref")
    used, answers = set(), {}
    for n in ("main", "try", "wake"):
        lns, after, asked = ref.apply(mem.with_slots(P0[0], P0[2]), cs[n], pub, P0)
        answers[n] = R.answers(lns)
        used |= set(after) | set(asked)
    want = K.expected(srcs["main"]["targets"][0]["modules"], lambda a, n: mem.read(M.BASE + a, n))   # by the modules' WHEN records on the model
    ok(want[-1] == "SKIPPED" and answers["main"] == want and answers["try"] == want and answers["wake"] == want + ["APPLIED"],
       "the reference (the loader's interpreter, built for this PC with the body's header): main and try %s, as the modules' WHEN records read "
       "on the model (emu-state-b-v1 and any module of another state skipped); wake the same and emu-wake-v1 applied" % answers["main"])
    others = [(ch, n) for ch, recs in M.choice_places(cat_mods).items() if ch in states for n, _a, _b in recs if n != states[ch]]
    for ch, name in others:                                               # each other state of a seeded choice: that module, and no other of it
        alt = M.build(body, files)
        M.seed_maps(alt, cat_mods)
        M.seed_states(alt, cat_mods, {ch: name})
        got = R.answers(ref.apply(alt.with_slots(P0[0], P0[2]), cs["main"], pub, P0)[0])
        exp = K.expected(srcs["main"]["targets"][0]["modules"], lambda a, n: alt.read(M.BASE + a, n))
        mods = [m["name"] for m in srcs["main"]["targets"][0]["modules"]]
        ok(got == exp and exp[mods.index(name)] == "APPLIED" and exp[mods.index(states[ch])] == "SKIPPED",
           "the reference on the model in the state of %s (choice %s): %s applied, %s skipped; the card's other modules as in the first state %s"
           % (name, ch, name, states[ch], got))
    in_slots = lambda a: P0[0] <= a < P0[0] + CODE_LEN or P0[2] <= a < P0[2] + DATA_LEN     # noqa: E731
    watch = sorted(a for a in used if not in_slots(a))                    # every page of the camera application the reference read or wrote
    stub_pg, status_pg = h(inj["stub_at"]) & ~0xFFF, h(inj["status_at"]) & ~0xFFF
    extra = sorted({stub_pg, status_pg, (M.MWF + h(inj["got_fp"]["value"])) & ~0xFFF} - set(watch))
    (nbin / "dump_addrs.bin").write_bytes(struct.pack("<%dQ" % len(watch + extra), *(watch + extra)))
    cases = {"answers": answers, "modules": {"main": info["catalogue_modules"] + info["test_modules"]}, "state_choice": info["state_choice"],
             "check": {n: c for n, c in checks.items()}, "check_name": {n: inv[c] for n, c in checks.items()},
             "wake_site": [M.BASE + info["wake_site"][0], info["wake_site"][1], info["wake_site"][2]],
             "app_sites": [[M.BASE + int(o["addr"], 16), o["old"], o["new"]]                 # the places of the modules the reference applies
                           for m, w in zip(srcs["main"]["targets"][0]["modules"], want) if w == "APPLIED" for o in m["ops"]
                           if o["op"] == "write" and o.get("space") == "app" and o.get("file") == "appFw.so" and "reg" not in o]}
    (nbin / "cases.json").write_text(json.dumps(cases))
    if "--only" in argv:                                                   # one part, to look into it: never a result to record
        (nbin / "only.txt").write_text(argv[argv.index("--only") + 1].replace(",", " ") + "\n")

    # ---- 4. the stand-in and the cases, in WSL
    r = subprocess.run(["wsl.exe", "-e", "bash", "-c", "gcc -O1 -Wall -Wextra -Werror -static-pie -pthread '%s' -o '%s'" % (wsl(HERE / "stand_in.c"), wsl(nbin / "stand_in"))],
                       capture_output=True, text=True)
    if not ok(r.returncode == 0, "the stand-in (stand_in.c) builds in WSL" + ("" if r.returncode == 0 else ": " + r.stderr[-1500:])):
        return finish(t0, result)
    initrd = argv[argv.index("--initrd") + 1] if "--initrd" in argv else "/home/$(id -un 1000)/a7iv/initrd_main_%s/root" % body["extracted_as"]
    cmd = ("I=%s; test -x $I/lib/ld-linux-aarch64.so.1 || { echo 'inner: STOP: no initrd at '$I; exit 3; }; W=/home/$(id -un 1000)/a7iv/alemu_%s; mkdir -p $W; "
           "unshare -m -p --fork --propagation private python3 '%s' $W '%s' $I '%s' '%s'"
           % (initrd, body["extracted_as"], wsl(HERE / "inner.py"), wsl(kit), wsl(nbin / "sony_check_script"), wsl(nbin)))
    p = subprocess.Popen(["wsl.exe", "-u", "root", "-e", "bash", "-c", cmd], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf8", errors="replace")
    for raw in p.stdout:
        raw = raw.rstrip("\r\n")
        print(raw, flush=True)
        if raw.startswith(("PASS", "FAIL", "NOTE", "      ", "==", "inner:")):
            lines.append(raw)
    p.wait()

    # ---- 5. the memory, byte for byte
    print("== the memory the gates left (byte for byte)", flush=True)
    run = out / "run"
    stock = {a: bytes(mem.copy().page(a)) for a in watch + extra}
    for name, card in (("t4_main", "main"), ("t4_try", "try"), ("s_wake_0", "wake")):
        f = run / name / "dump.bin"
        if not f.is_file() and "--only" in argv:
            lines.append("NOTE  %s: not in the parts run" % name)
            continue
        got = read_pages(f.read_bytes()) if f.is_file() else {}
        if status_pg not in got:
            ok(False, "%s: no dump" % name)
            continue
        st, c, d, dl = struct.unpack_from("<IxxxxQQQ", got[status_pg], h(inj["status_at"]) & 0xFFF)
        refm = mem.with_slots(c, d, DATA_LEN)
        lns, after, _ = ref.apply(refm, cs[card], pub, (c, 0xF000, d, DATA_LEN - 0x1000))
        for a, pg in after.items():
            refm.pages[a] = bytearray(pg)
        span = watch + list(range(c, c + CODE_LEN, 4096)) + list(range(d, d + DATA_LEN, 4096))
        diff = [a for a in span if got.get(a) != bytes(refm.page(a))]
        want_stub = bytearray(stock[stub_pg])
        o = h(inj["stub_at"]) & 0xFFF
        want_stub[o:o + len(stub)] = stub
        want_status = bytearray(stock[status_pg])
        struct.pack_into("<IIQQQ", want_status, h(inj["status_at"]) & 0xFFF, 2, 0, c, d, DATA_LEN)
        n_app = len([a for a in watch if (mem.region(a) or [0] * 5)[4] == M.PATH["appFw.so"]])
        n_map = len([a for a in watch if M.HEAP <= a < M.HEAP + 0x10000000])
        ok(st == 2 and dl == DATA_LEN and not diff and len(got) >= len(span) and got[stub_pg] == bytes(want_stub) and got[status_pg] == bytes(want_status)
           and n_app >= 2, "%s: the camera application's pages the reference reads or writes (%d: %d of appFw.so, %d of its maps) and the two slots (%d pages) = "
           "the reference byte for byte (reference %s); im.elf: the stub in its zero tail and the status block (2, the slots), nothing else%s"
           % (name, len(watch), n_app, n_map, len(span) - len(watch), R.answers(lns), "" if not diff else "; first difference in page %#x" % diff[0]))
    for name in ("t4_cp", "t4_other", "t4_badsig", "t4_nocard", "t4_nofile"):
        f = run / name / "dump.bin"
        if not f.is_file() and "--only" in argv:
            lines.append("NOTE  %s: not in the parts run" % name)
            continue
        got = read_pages(f.read_bytes()) if f.is_file() else {}
        diff = [a for a in watch + extra if got.get(a) != stock[a]]
        ok(got and not diff, "%s: every watched page as the camera had it (%d pages): nothing written%s"
           % (name, len(watch + extra), "" if not diff else "; page %#x differs" % diff[0]))
    code = finish(t0, result)
    if "--record" in argv:
        if code or "--only" in argv:
            print("NOT recorded: the emulation did not pass")
        else:
            bdir = LOADER / "bodies" / model / fw
            bdir.mkdir(parents=True, exist_ok=True)
            tag = "%s_%s" % (pins["version"], pins["build_id"][:8])
            exp = {"$comment": "What loader/build.py must make for this body, byte for byte: sizes and SHA-256 of version %s. Written by loader/emu/emu.py "
                               "after the whole emulation passed on the body's own files (RESULT_emu_%s.txt beside it). No key is built in." % (pins["version"], tag),
                   "build": pins["build"], "version": pins["version"], "build_id": pins["build_id"], "core_api": pins["core_api"],
                   "files": {n: {"size": f["size"], "sha256": f["sha256"]} for n, f in sorted(pins["files"].items())}}
            B.write(bdir / ("expected_%s.json" % tag), json.dumps(exp, indent=1) + "\n")
            shutil.copy(result, bdir / ("RESULT_emu_%s.txt" % tag))
            print("recorded: %s and RESULT_emu_%s.txt in %s" % ("expected_%s.json" % tag, tag, bdir))
    return code


def finish(t0, result):
    n_pass, n_fail = sum(ln.startswith("PASS") for ln in lines), sum(ln.startswith("FAIL") for ln in lines)
    done = any(ln.startswith("inner: done") for ln in lines)
    tail = "ALL PASS (%d checks)" % n_pass if not n_fail and done else "FAILED: %d of %d%s" % (n_fail, n_pass + n_fail, "" if done else " (the inner run did not finish)")
    lines.append(tail)
    print(tail)
    result.parent.mkdir(parents=True, exist_ok=True)
    result.write_text("\n".join(lines) + "\n  %.0f s\n" % (time.time() - t0), encoding="utf8", newline="\n")
    return 0 if not n_fail and done else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
