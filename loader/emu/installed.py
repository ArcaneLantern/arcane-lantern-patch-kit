# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
# Copyright (C) 2026 Maximapple (contributor; see NOTICE)

"""installed.py: the INSTALLED route's cases of the loader's emulation for one body, the WSL side. inner.py runs them after the
RAM-only cases; emu.py has made the kit, the cards and the emulation's keyed copies of the install and status libraries. Nothing here
touches a camera.

Loader 1.9: the installed gate holds no fact of the camera. The install library writes them from the camera itself, once, as
/etc/alboot/facts: the camera application's process id (from the person's own RAM-only try, put into the library's process-id field
by the app, and checked to be the camera application again at the install) and the card driver's character nodes of /dev, read at
the install. So these cases run on every body: the sandbox's /dev has the card driver's nodes every body's devno.ko names
(mmca-char, mmcb-char, mmcc-char; on an A7 IV they are there with or without a card), and the stand-in for the camera application
runs at the id a case chooses (514; 731 to show that the gate takes the id from the facts and from nothing else).

The cases (loader/RULES.md section 5):
  the install, by the real libraries: refused as the kit ships it (no key), with no process id, with an id that is not the camera
  application, with no camera application, with no card-driver node, a second time in one session; DONE: the gate, the key, the
  facts and the hook byte for byte, the load line last; the status library (the key compared, not compared, another key's);
  power-on starts: the card "main" (its memory compared byte for byte by emu.py), a try-out card (refused), a card without the file,
  the card "wake" (the gate stays; the power switch; the camera application gone inside the minute after a switch-on; the next start
  counts it), a RAM-only try while the installed gate is at work;
  the facts: the camera application at another id (731), taken from the facts; facts that name an id that is not the application;
  Rule A (two starts with no card; no marker; a marker 45 s late; a card node that reads nothing), Rule B (two starts that end
  inside the minute), Rule C (the counters, and the facts in each way they can be damaged), Rule D (the lock brought back; the
  broken claim), the claim brought back, /etc read-only, Sony's repair running, the power switch inside the minute, the storm, the
  hook still mapped at removal, fserr.sh the same with and without the loader; the uninstall;
  the trace: every create, write-open, delete, rename, folder, mount and program start of the hook and the installed gate, and of
  the kit steps sent meanwhile, against section 1;
  power cuts: every torn state of every write of the install (the facts included), the counters and the removal.
"""
import mmap
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time

I = sys.modules["__main__"]                 # inner.py, run as the main script: the stand-in, the gates, the kernel's signs of a sleep
E = I.E                                     # sandbox.py
import fat12  # noqa: E402

ok = E.ok
SYS, KIT, NBIN = E.SYS, E.KIT, I.NBIN
GATE = (KIT / "algate").read_bytes()
HOOK = (KIT / "alhook.so").read_bytes()
PUB, VER, CASES, CUR = I.PUB, I.VER, I.CASES, I.CUR
LIB = {n: str(NBIN / n) for n in ("libJit_alinst_emukey.so", "libJit_alinst_nopid.so", "libJit_alinst_pid731.so",
                                   "libJit_alstat_emukey.so", "libJit_alstat_otherkey.so")}    # absolute paths: kit_step takes them
PRELOAD_TEXT = b"/etc/alboot/alhook.so\n"
REPORT = "tmp_wbshd/al_report.txt"
DEVNO = ("mmca-char", "mmcb-char", "mmcc-char")


def facts(pid):
    return ("pid %d\n" % pid + "".join("marker %s\n" % m for m in DEVNO)).encode()


# ---------------------------------------------------------------------------------------------------------------- state
def report():
    return I.text(REPORT)


def ctr():
    d = SYS / "etc/alboot/ctr"
    return sorted(p.name for p in d.iterdir()) if d.is_dir() else None


def installed():
    return (SYS / "etc/ld.so.preload").is_file(), (SYS / "etc/alboot").is_dir()


def gates():
    """The installed gates running (a RAM-only gate is not one)."""
    E.reap()
    return [p for p in E.ns_pids() if (E.comm(p) == "al.gate" or "/tmp_wbshd/al.gate" in E.cmdline(p)) and E.state(p) not in ("Z", "X", "?")]


def ram_gates():
    E.reap()
    return [p for p in E.ns_pids() if (E.comm(p) == "al_ram.gate" or "al_ram.gate" in E.cmdline(p)) and E.state(p) not in ("Z", "X", "?")]


def gate_execs(tr):
    return sum(1 for _, _, ev, f in tr if ev == "exec" and f.get("path") == "/tmp_wbshd/al.gate")


def wait_gate(limit=340):
    end = time.time() + limit
    time.sleep(1.0)
    while time.time() < end:
        if not gates():
            return True
        time.sleep(1.0)
    return False


def stamp_of(rep, what):
    """The uptime stamp of the first report line holding `what`, or None."""
    for ln in rep.splitlines():
        if what in ln and ln.startswith("["):
            try:
                return float(ln[1:ln.index("]")])
            except ValueError:
                return None
    return None


# ---------------------------------------------------------------------------------------------------------------- gestures
def start(card="main", marker=True, crash_after_note=False, pre=None, during=None, programs=0, mark_late=None, pid=514, stays=False):
    """A battery-pull start: the camera application comes back (as a snapshot start brings it), then bootin's fserr.sh runs: the first
    programs, which load the hook. `stays`: the card has a module marked WAKE, so the gate does not end; wait for its finished report."""
    I.battery_pull()
    E.set_dev(card, marker and mark_late is None)
    if pre:
        pre()
    app = I.start_app(pid)
    if mark_late is not None:
        threading.Timer(mark_late, E.add_markers).start()
    th = None
    if during:
        th = threading.Thread(target=during, daemon=True)
        th.start()
    codes = E.bootin()
    for _ in range(programs):
        E.sh(["chroot", str(SYS), "/bin/busybox", "true"])
    if crash_after_note:
        end = time.time() + 200
        while time.time() < end and "try note taken" not in report():
            time.sleep(0.5)
        time.sleep(3)
        app.kill()
    if stays:
        I.wait_for(lambda: E.whole(report()) or not gates(), 400, 0.5)
    else:
        wait_gate()
    if th:
        th.join(timeout=200)
    return {"report": report(), "ctr": ctr(), "installed": installed(), "codes": codes, "trace": E.traces()}


def install(lib="libJit_alinst_emukey.so", pid=514, marker=True, app=True, put=True):
    """A cold start with the camera application up (the install library looks at it), the two put parts, then the install library."""
    I.battery_pull()
    E.set_dev(None, marker)
    if app:
        I.start_app(pid)
    p1 = E.kit_step("libJit_alput1.so", claim=False) if put else ""
    p2 = E.kit_step("libJit_alput2.so", claim=False) if put else ""
    return p1, p2, E.kit_step(LIB.get(lib, lib), claim=False)


def must_install(pid=514):
    lib = "libJit_alinst_emukey.so" if pid == 514 else "libJit_alinst_pid%d.so" % pid
    p1, p2, t = install(lib, pid=pid)
    if "\nDONE: " not in t:
        raise SystemExit("STOP: an install in the run did not say DONE (a state left by a case before): " + t[-600:])
    return p1, p2, t


def uninstall():
    return E.kit_step("libJit_aluninst.so")


def staged():
    return (SYS / "tmp_wbshd/alstage/algate").is_file()


# ---------------------------------------------------------------------------------------------------------------- the trace rules (section 1)
HOOK_PATHS = {"/tmp_wbshd/al.claim", "/tmp_wbshd/al.gate", "/tmp_wbshd/al.log", "/dev/null"}
GATE_WRITES = {"/tmp_wbshd/al.lock", "/tmp_wbshd/al_report.tmp", "/tmp_wbshd/al.pass", "/proc/514/mem", "/proc/731/mem"}
GATE_UNLINKS = {"/tmp_wbshd/al_report.tmp", "/tmp_wbshd/al.pass"}
REMOVAL = {"/etc/ld.so.preload", "/etc/alboot/ctr", "/etc/alboot/algate", "/etc/alboot/owner.pub", "/etc/alboot/facts", "/etc/alboot/alhook.so", "/etc/alboot"}
REMOVAL_DIRS = {"/etc/alboot/ctr", "/etc/alboot", "/etc/alboot/facts"}
KIT_WRITES = {"/tmp_wbshd/readcheck_result.txt", "/tmp_wbshd/alstage/algate", "/tmp_wbshd/alstage/algate.new", "/tmp_wbshd/alstage/algate.p1",
              "/tmp_wbshd/alstage/algate.p1.new", "/tmp_wbshd/al.claim"}             # (al.claim: the hook in that program tries its claim, and fails)
KIT_RENAMES = {("/tmp_wbshd/alstage/algate.p1.new", "/tmp_wbshd/alstage/algate.p1"), ("/tmp_wbshd/alstage/algate.new", "/tmp_wbshd/alstage/algate")}


def kit_pids(tr):
    """The processes a kit step was loaded into: those that made the kit's result file (and are not a gate)."""
    return {t[0] for t in tr if t[2] == "open" and t[3].get("path") == "/tmp_wbshd/readcheck_result.txt" and int(t[3].get("flags", "0"), 16) & 0x40
            and not t[1].endswith(("al.gate", "al_ram.gate"))}


def trace_problems(tr):
    """What the hook, the installed gate and the kit steps did, against section 1. A RAM-only gate's calls are inner.py's to judge."""
    bad, kits = [], kit_pids(tr)
    for pid, prog, ev, f in tr:
        path, dfd = f.get("path", ""), int(f.get("dfd", "-100"))
        relative = dfd >= 0 and not path.startswith("/")
        writing = ev == "open" and int(f.get("flags", "0"), 16) & (0x1 | 0x2 | 0x40 | 0x200)
        if prog.endswith("al_ram.gate"):
            continue
        if prog.endswith("al.gate"):
            if ev in ("exec", "mount", "mkdir"):
                bad.append("gate %s %s" % (ev, f))
            elif writing and not (path in GATE_WRITES or (relative and path in E.COUNTERS)):
                bad.append("gate writes %s" % path)
            elif ev == "unlink" and not (path in REMOVAL or path in GATE_UNLINKS or (relative and path in E.COUNTERS)):
                bad.append("gate deletes %s" % path)
            elif ev == "rmdir" and not (path in REMOVAL_DIRS or (relative and path in E.COUNTERS)):
                bad.append("gate removes the folder %s" % path)
            elif ev == "rename" and not (f.get("from") == "/tmp_wbshd/al_report.tmp" and f.get("to") == "/tmp_wbshd/al_report.txt"):
                bad.append("gate renames %s" % f)
            elif ev == "open" and path == "/dev/mem":
                bad.append("gate opens /dev/mem (this body's coprocessor facts are not read)")
        elif pid in kits:                                                  # a kit step: the RAM disk only
            if ((writing or ev == "unlink") and path not in KIT_WRITES) or (ev == "mkdir" and path != "/tmp_wbshd/alstage") or ev in ("mount", "rmdir") \
                    or (ev == "rename" and (f.get("from"), f.get("to")) not in KIT_RENAMES) or (ev == "exec" and f.get("path") != "/bin/busybox"):
                bad.append("kit step %s %s %s" % (prog, ev, f))
        else:                                                              # a Sony program with the hook in it
            if writing and path not in HOOK_PATHS:
                bad.append("%s writes %s" % (prog, path))
            elif ev == "unlink" and path not in HOOK_PATHS:
                bad.append("%s deletes %s" % (prog, path))
            elif ev in ("mount", "rename", "mkdir", "rmdir"):
                bad.append("%s %s %s" % (prog, ev, f))
            elif ev == "exec" and f["path"].startswith("/tmp_wbshd/") and f["path"] != "/tmp_wbshd/al.gate":
                bad.append("%s starts %s" % (prog, f["path"]))                # (the body's own programs: its fserr.sh's; the hook names none)
    return bad


# ---------------------------------------------------------------------------------------------------------------- 1. the install
def run_install():
    print("== installed: the put parts and the install library, the real libraries (the camera's facts from the camera)", flush=True)
    E.battery_pull()
    stock, stock_r = E.image_now()
    p1, p2, t = install("libJit_alinst.so")
    ok(E.whole(t) and "NOT DONE: this install library holds no card key" in t and installed() == (False, False) and not (SYS / "tmp_wbshd/al.claim").exists()
       and staged() and "DONE: part 1 of 2" in p1 and "DONE: the gate is on the RAM disk" in p2,
       "the install library as the kit ships it (key field empty): NOT DONE, nothing written on /etc, no claim made, the staged gate left")
    t = E.kit_step(LIB["libJit_alinst_nopid.so"], claim=False)
    ok(E.whole(t) and "card key: set (32 bytes, from the key field)" in t and "NOT DONE: this install library holds no process id of the camera application" in t
       and installed() == (False, False) and not (SYS / "tmp_wbshd/al.claim").exists() and staged(),
       "the key set but the process-id field empty (as the app would send it without a worked try): NOT DONE, nothing written, no claim")
    t = E.kit_step(LIB["libJit_alinst_pid731.so"], claim=False)
    ok(E.whole(t) and "the camera application's process id at your RAM-only try: 731" in t
       and "NOT DONE: process 731 is not the camera application now (named im.elf, child of process 1)" in t and installed() == (False, False)
       and not (SYS / "tmp_wbshd/al.claim").exists(),
       "a process id that is not the camera application's now (the try's id 731; the application is process 514): NOT DONE, nothing written")
    _, _, t = install(app=False)
    ok(E.whole(t) and "NOT DONE: process 514 is not the camera application now" in t and installed() == (False, False),
       "no camera application at all (nothing at process 514): NOT DONE, nothing written")
    _, _, t = install(marker=False)
    ok(E.whole(t) and "process 514 is the camera application now too (im.elf, parent 1): the same id at two starts" in t
       and "NOT DONE: /dev has no character node named mmc...-char" in t and installed() == (False, False),
       "no card-driver node in /dev (none named mmc...-char): NOT DONE, nothing written (the gate could not judge Rule A)")
    p1, p2, t = must_install()
    b, r = E.image_now()
    fl = r["files"]
    ok(E.whole(t) and "the staged gate on the RAM disk is this build's" in t and fl.get("/alboot/algate", (0, b""))[1] == GATE
       and fl.get("/alboot/alhook.so", (0, b""))[1] == HOOK and fl.get("/alboot/owner.pub", (0, b""))[1] == PUB
       and fl.get("/alboot/facts", (0, b""))[1] == facts(514) and fl.get("/ld.so.preload", (0, b""))[1] == PRELOAD_TEXT and ctr() == [],
       "put 1, put 2, install (key and process id from the library's fields): the gate (%d bytes), the key, the hook and the camera's facts on /etc "
       "byte for byte (\"pid 514\" and the three markers), the load line, an empty counter folder" % len(GATE))
    ok("card key: set (32 bytes, from the key field)" in t and "the camera application's process id at your RAM-only try: 514 (from the process-id field)" in t
       and "the card driver's nodes (Rule A waits for them): /dev/mmca-char /dev/mmcb-char /dev/mmcc-char" in t
       and "the key on flash is the key field's; the camera's facts read back" in t and "DONE: ArcaneLantern Boot %s (it applies ALANTERN.BIN) is installed" % VER in t,
       "the install library says what it took from the camera (the process id, checked; the card driver's nodes, read) and which loader it installed")
    ok(fat12.sound(r), "  the volume is sound after the install (no lost, cross-linked, short or long chains): %s" % {k: r[k] for k in ("lost", "cross", "short", "long")})
    ok(gate_execs(E.traces()) == 0, "  no gate was started in the install session (the install makes the claim first)")
    t2 = E.kit_step(LIB["libJit_alinst_emukey.so"], claim=False)
    ok("NOT DONE: /etc/ld.so.preload exists already" in t2, "a second install in the same session is refused, nothing written")
    codes = E.bootin(("/tmp",))
    ok(codes[0][0] == 0, "fserr.sh passes on /etc with the loader installed (it counts every cluster the loader's files hold)")
    st = E.kit_step(LIB["libJit_alstat_emukey.so"])
    st0 = E.kit_step("libJit_alstat.so")
    st2 = E.kit_step(LIB["libJit_alstat_otherkey.so"])
    ok(all(E.whole(x) and "DONE: status read; nothing is written" in x and x.count("= this build's") == 2 and "= this loader's" in x for x in (st, st0, st2))
       and "= the key in this library's key field" in st and "(not compared: this library's key field is empty)" in st0
       and "NOT the key in this library's key field" in st2 and "---- /etc/alboot/facts: %d bytes ----\n%s" % (len(facts(514)), facts(514).decode()) in st,
       "status: the load line, the gate and the hook are this build's; the key is the key field's (the person's key), not compared (as shipped), "
       "NOT the key field's (another key); the camera's facts shown")
    return stock, stock_r


# ---------------------------------------------------------------------------------------------------------------- 2. power-on starts
def run_starts(alltrace):
    print("== installed: power-on starts", flush=True)
    n_main, n_wake = CASES["answers"]["main"].count("APPLIED"), CASES["answers"]["wake"].count("APPLIED")
    s = start("main")
    rep = s["report"]
    alltrace += s["trace"]
    I.dump("inst_main")
    I.save("inst_main", report=rep)
    ok(E.whole(rep) and "the camera's facts (written at install, from this camera): process 514; card-driver markers /dev/mmca-char /dev/mmcb-char /dev/mmcc-char" in rep
       and "camera application: process 514, im.elf, parent 1, start time " in rep and "Sony's check is over" in rep
       and "a card's first sector reads already" in rep and "bundle check: 0 = " in rep and "INJECT done" in rep and I.applied(rep) == n_main
       and "try note taken: try.1" in rep and "try notes cleared" in rep and "END: applied: see the modules above; the loader stays installed" in rep
       and s["ctr"] == [] and s["installed"] == (True, True) and gate_execs(s["trace"]) == 1 and not gates(),
       "the card \"main\" at a power-on start: one gate; it reads the camera's facts after Sony's check, finds the application at the id they "
       "name, INJECT, %d modules applied, the try note cleared after the minute, the loader stays, the gate ends" % n_main)
    ok(re.search(r"processes now:\n(.*\n)*.*fserr\.sh", rep) is not None and rep.find("processes now:") < rep.find("Sony's check is over"),
       "  the report lists the processes at its start, before Sony's check is over (fserr.sh among them: which program started the gate)")
    s = start("try")
    alltrace += s["trace"]
    code = CASES["try_installed"]
    ok(("bundle check: %d = " % code) in s["report"] and "a TRY-OUT bundle (made for the RAM-only try over USB): the installed loader never applies one" in s["report"]
       and I.applied(s["report"]) == 0 and "INJECT" not in s["report"] and s["ctr"] == [] and s["installed"] == (True, True),
       "a try-out card: the installed gate's check gives %d (TRY) and applies nothing; nothing counted, the loader stays" % code)
    s = start("nofile")
    alltrace += s["trace"]
    ok("no ALANTERN.BIN on any card: nothing applied (the loader's normal answer to a card without the file)" in s["report"] and s["ctr"] == []
       and s["installed"] == (True, True), "a card without the file: nothing applied, nothing counted, the loader stays")

    print("== installed: the card \"wake\" (a module marked WAKE: the gate stays); the power switch", flush=True)
    s = start("wake", stays=True)
    rep = s["report"]
    app0 = I.app_hash("i_wake_0")
    ok(I.STAYS + "1 module(s)" in rep and E.whole(rep) and I.applied(rep) == n_wake and s["ctr"] == [] and len(gates()) == 1
       and not (SYS / "tmp_wbshd/al.pass").exists() and "try notes cleared" in rep,
       "the card \"wake\": %d modules applied, the note cleared after the minute, the marker given back; the gate stays" % n_wake)
    I.power_switch()
    I.wait_for(lambda: "try note taken: try.1" in I.after(report(), "switch-on 1:"), 60)
    ctr_during = ctr()
    I.wait_for(lambda: "switch-ons so far: 1" in report(), 60)
    rep = report()
    sw = I.after(rep, "switch-on 1:")
    ok(ctr_during == ["try.1"] and "put back 0, there already 1, of the 1 module(s) this gate puts back" in sw and I.app_hash("i_wake_1") == app0
       and not E.whole(rep), "switch-on 1: the try note is on flash (/etc/alboot/ctr/try.1) before the look; the module marked WAKE is there already "
       "(the application kept its memory): nothing written; the report unfinished while the minute runs")
    I.wait_for(lambda: E.whole(report()) and report().count("try notes cleared") == 2, 120)
    st = E.kit_step(LIB["libJit_alstat_emukey.so"])
    ok(ctr() == [] and installed() == (True, True) and "switch-ons so far: 1; modules put back in all: 0" in st and st.count("= this build's") == 2,
       "after the minute the note is gone from flash and the loader stays; the status library shows the gate's report with the switch-on")
    I.power_switch()
    I.wait_for(lambda: "switch-ons so far: 2" in report(), 90)
    os.kill(CUR["pid"], signal.SIGKILL)                                     # a crash inside the minute after a switch-on
    I.wait_for(lambda: not gates(), 30)
    rep = report()
    ok(("END: the camera application did not stay up 60 seconds: the try note stays (Rule B)" in rep or "END: the camera application is gone: the try note stays (Rule B)" in rep)
       and ctr() == ["try.1"] and installed() == (True, True),
       "the camera application gone inside the minute after switch-on 2: the gate ends, the try note STAYS on flash (Rule B)")
    alltrace += E.traces()
    s = start("wake", stays=True)
    rep = s["report"]
    ok("counters: try.1 1, try.2 0" in rep and "try note taken: try.2" in rep and I.applied(rep) == n_wake and "try notes cleared" in rep and s["ctr"] == []
       and s["installed"] == (True, True) and I.STAYS in rep,
       "the next start counts that note (try.1 there: it takes try.2), applies, and clears both after its own minute: one failure counted, no removal")
    I.power_switch()
    I.wait_for(lambda: "try note taken" in I.after(report(), "switch-on 1:"), 60)
    I.put_ram()                                                             # a RAM-only try started while the installed gate is at work
    g = I.start_ram_gate()
    I.wait_for(lambda: E.whole(I.text(I.RESULT)), 240, 0.5)
    try:
        g.wait(timeout=30)
    except subprocess.TimeoutExpired:
        pass
    rr, rep = I.text(I.RESULT), report()
    t_ram, t_inst = stamp_of(rr, "bundle check:"), None
    for ln in rep.splitlines():
        if "try notes cleared" in ln and ln.startswith("["):
            t_inst = float(ln[1:ln.index("]")])
    ok("the installed loader: there; its gate is at work: waiting (up to 240 s)" in rr and "its gate ran in this battery session and is not at work" in rr
       and t_ram is not None and t_inst is not None and t_ram >= t_inst and rr.count(": applied already: nothing to do") == n_wake and "INJECT:" not in rr
       and "END: applied" in rr and not ram_gates() and len(gates()) == 1,
       "a RAM-only try started while the installed gate is at work after a switch-on: it waits until that gate's note is cleared (%s s >= %s s), then "
       "finds every module there already, writes nothing and ends; the installed gate stays" % (t_ram, t_inst))
    alltrace += E.traces()
    os.kill(CUR["pid"], signal.SIGKILL)
    I.wait_for(lambda: not gates(), 60)


# ---------------------------------------------------------------------------------------------------------------- 3. the facts
DAMAGED_FACTS = (("absent", None), ("empty", b""), ("a process id only", b"pid 514\n"), ("a leading zero", b"pid 0514\n" + facts(514)[8:]),
                 ("a marker that is not the card driver's", b"pid 514\nmarker null\n"), ("a line cut short", facts(514)[:-1]),
                 ("something after the markers", facts(514) + b"x"), ("512 bytes", facts(514) + b"#" * (512 - len(facts(514)))),
                 ("process 1", b"pid 1\nmarker mmca-char\n"), ("a folder", "dir"))


def run_facts(alltrace):
    print("== installed: the camera's facts (the application's id from the facts; facts that are not sound: Rule C)", flush=True)
    E.battery_pull()
    uninstall()
    p1, p2, t = must_install(pid=731)
    ok("the camera application's process id at your RAM-only try: 731" in t and "process 731 is the camera application now too" in t
       and (SYS / "etc/alboot/facts").read_bytes() == facts(731), "a camera whose application is process 731: the install takes 731 and writes it in the facts")
    s = start("main", pid=731)
    rep = s["report"]
    alltrace += s["trace"]
    I.dump("inst_731")
    I.save("inst_731", report=rep)
    ok("the camera's facts (written at install, from this camera): process 731;" in rep and "camera application: process 731, im.elf, parent 1" in rep
       and "INJECT done" in rep and I.applied(rep) == CASES["answers"]["main"].count("APPLIED") and s["ctr"] == [] and E.whole(rep),
       "the application at process 731: the gate takes 731 from the facts and applies the card into that process (its memory compared by emu.py)")
    s = start("main", pid=514)
    rep = s["report"]
    alltrace += s["trace"]
    ok("process 731 is not named im.elf with parent 1" in rep and "END: the camera application is not the process expected: nothing done, nothing counted" in rep
       and "INJECT" not in rep and s["ctr"] == [] and s["installed"] == (True, True) and I.mem(I.FP, 8) == b"\0" * 8,
       "the facts name 731 but the application is process 514: the gate does nothing to any process, counts nothing, and the loader stays")
    E.battery_pull()
    uninstall()
    for label, bad in DAMAGED_FACTS:
        must_install()
        E.battery_pull()
        f = SYS / "etc/alboot/facts"
        f.unlink()
        if bad == "dir":
            f.mkdir()
        elif bad is not None:
            f.write_bytes(bad)
        s = start("main")
        alltrace += s["trace"]
        _, r = E.image_now()
        ok("REMOVAL: the camera's facts (/etc/alboot/facts) are not there or not sound (Rule C)" in s["report"] and "REMOVED" in s["report"]
           and s["installed"] == (False, False) and "INJECT" not in s["report"] and not r["lost"],
           "the facts %s: REMOVED (Rule C) before the card is read; no cluster lost" % label)


# ---------------------------------------------------------------------------------------------------------------- 4. the rules
def run_rules(alltrace, stock_r):
    print("== installed: the rules (power-on sequences A to D, the storm, the broken claim)", flush=True)

    def removed_clean():
        _, r = E.image_now()
        return installed() == (False, False) and "/ld.so.preload" not in r["files"] and not any(n.startswith("/alboot") for n in r["files"]) \
            and r["free"] == stock_r["free"] and not r["lost"]
    must_install()
    s = start(None)
    alltrace += s["trace"]
    ok("Rule A: the first start with no card" in s["report"] and "a card driver is up (5 s steady)" in s["report"] and s["ctr"] == ["nocard"]
       and s["installed"] == (True, True), "Rule A: no card (1st): the markers from the facts come up, nocard made, nothing else, the loader stays")
    s = start("nofile")
    alltrace += s["trace"]
    ok("Rule A: a card is there: the no-card count is none" in s["report"] and s["ctr"] == [] and s["installed"] == (True, True), "then a card: the no-card count is back to none")
    start(None)
    s = start(None)
    alltrace += s["trace"]
    pos = [ln for ln in s["report"].splitlines() if ln.strip().startswith(("1. ", "2. "))]
    ok("REMOVAL: the second start in a row with no card (Rule A)" in s["report"] and "REMOVED: the load line, then the loader's files" in s["report"]
       and removed_clean() and pos and pos[0].strip().startswith("1. /etc/ld.so.preload") and any("2. /etc/alboot/facts: 0" in ln for ln in pos),
       "no card twice: REMOVED (the load line first, the facts with the rest); the volume sound, its free space as before the install")
    s = start("main")
    ok(not s["report"] and gate_execs(s["trace"]) == 0, "the next start is a stock one: no gate")

    must_install()
    s = start(None, marker=False)
    alltrace += s["trace"]
    ok("no card-driver marker within 90 s (3 known): Rule A not judged, nothing counted" in s["report"] and s["ctr"] == [] and s["installed"] == (True, True),
       "no card-driver marker (battery in with the switch off, or charging): Rule A not judged, nothing counted")
    s = start(None, mark_late=45)
    ok("a card driver is up" in s["report"] and "Rule A: the first start with no card" in s["report"] and s["ctr"] == ["nocard"],
       "the markers come 45 s late: Rule A judged then, not before")
    s = start("unreadable")
    ok("REMOVAL: the second start in a row with no card (Rule A)" in s["report"] and s["installed"] == (False, False),
       "a card node with no readable card counts as no card: with nocard there from before, REMOVED (Rule A)")

    must_install()
    s1 = start("main", crash_after_note=True)
    s2 = start("main", crash_after_note=True)
    s3 = start("main")
    alltrace += s1["trace"] + s2["trace"] + s3["trace"]
    ok("try note taken: try.1" in s1["report"] and s1["ctr"] == ["try.1"] and "try note taken: try.2" in s2["report"] and s2["ctr"] == ["try.1", "try.2"]
       and "REMOVAL: two try notes" in s3["report"] and "INJECT" not in s3["report"] and removed_clean(),
       "Rule B: the camera application dies inside the minute after the note, twice: REMOVED at the third start, before the card is read")

    for label, damage in (("ctr missing", lambda: shutil.rmtree(SYS / "etc/alboot/ctr")),
                          ("ctr a file", lambda: (shutil.rmtree(SYS / "etc/alboot/ctr"), (SYS / "etc/alboot/ctr").write_bytes(b""))),
                          ("try.1 a folder", lambda: (SYS / "etc/alboot/ctr/try.1").mkdir()),
                          ("nocard a folder", lambda: (SYS / "etc/alboot/ctr/nocard").mkdir()),
                          ("try.1 not empty", lambda: (SYS / "etc/alboot/ctr/try.1").write_bytes(b"2")),
                          ("try.2 without try.1", lambda: (SYS / "etc/alboot/ctr/try.2").write_bytes(b"")),
                          ("unexpected file in ctr", lambda: (SYS / "etc/alboot/ctr/stray").write_bytes(b""))):
        must_install()
        E.battery_pull()
        damage()
        s = start("main")
        alltrace += s["trace"]
        ok("REMOVAL" in s["report"] and s["installed"] == (False, False), "Rule C: a damaged counter (%s): REMOVED" % label)
        E.battery_pull()
        uninstall()                                                         # a folder left in ctr is the uninstall's to take

    # Rule C (issue 24): clear try.2 before try.1 so a power cut between the two deletions leaves try.1 (1 failed start), never try.2 alone.
    must_install()
    E.battery_pull()
    (SYS / "etc/alboot/ctr/try.1").write_bytes(b"")
    s = start("main")
    alltrace += s["trace"]
    unlinks = [f.get("path", "") for _, prog, ev, f in s["trace"] if prog.endswith("al.gate") and ev == "unlink"]
    u2 = next((i for i, p in enumerate(unlinks) if p == "try.2"), None)
    u1 = next((i for i, p in enumerate(unlinks) if p == "try.1"), None)
    ok("try note taken: try.2" in s["report"] and "try notes cleared" in s["report"] and s["ctr"] == [] and s["installed"] == (True, True)
       and u2 is not None and u1 is not None and u2 < u1,
       "Rule C: good start with try.1 present clears try.2 before try.1 (order %s, %s); cut between leaves try.1 alone" % (u2, u1))

    # Rule C (issue 23): a try note that cannot be created at cold start removes the loader instead of applying without a note.
    must_install()
    E.battery_pull()

    def ro_before_note():
        end = time.time() + 180
        while time.time() < end and "Rule A: a card is there" not in report():
            time.sleep(0.05)
        E.umount_etc()
        E.mount_etc(ro=True)
    s = start("main", during=ro_before_note)
    alltrace += s["trace"]
    E.umount_etc()
    E.mount_etc(ro=False)
    ok("the try note could not be made (Rule C)" in s["report"] and "INJECT" not in s["report"],
       "Rule C: try note cannot be created at cold start: removal attempted, nothing applied")
    E.battery_pull()
    uninstall()

    # Rule C (issue 23): a try note that cannot be created at switch-on (wake) removes the loader instead of skipping putback silently.
    must_install()
    s = start("wake", stays=True)
    alltrace += s["trace"]
    E.umount_etc()
    E.mount_etc(ro=True)
    I.power_switch()
    I.wait_for(lambda: not gates() or "the try note could not be made (Rule C)" in report(), 120)
    rep = report()
    alltrace += E.traces()
    E.umount_etc()
    E.mount_etc(ro=False)
    ok("the try note could not be made (Rule C)" in rep,
       "Rule C: try note cannot be created at switch-on (wake): removal attempted, nothing put back")
    E.battery_pull()
    uninstall()

    must_install()

    def switch_in_minute():
        end = time.time() + 200
        while time.time() < end and "try note taken" not in report():
            time.sleep(0.5)
        I.power_switch(hold=4.0)
        E.sh(["chroot", str(SYS), "/bin/busybox", "true"])                  # programs start after a wake: the claim is there
    s = start("main", during=switch_in_minute)
    alltrace += s["trace"]
    ok("try notes cleared" in s["report"] and s["ctr"] == [] and gate_execs(s["trace"]) == 1 and s["installed"] == (True, True),
       "the power switch inside the minute (the gate held, then woken, then a program starts): one gate, the note cleared, nothing counted twice")

    E.battery_pull()
    (SYS / "etc/alboot/ctr/try.1").write_bytes(b"")
    (SYS / "etc/alboot/ctr/try.2").write_bytes(b"")
    s = start("main", pre=lambda: (E.umount_etc(), E.mount_etc(ro=True)))
    ok("/etc is not mounted read-write" in s["report"] and "REMOVED" not in s["report"] and s["installed"] == (True, True),
       "/etc read-only with two notes: nothing is attempted on it, the loader stays (the next start tries again): %s" % [x for x in s["report"].splitlines() if "END:" in x])
    s = start("main")
    ok("REMOVAL: two try notes" in s["report"] and s["installed"] == (False, False), "  read-write again at the next start: REMOVED")

    must_install()

    def repair():
        time.sleep(1)
        p = subprocess.Popen(["chroot", str(SYS), "/sbin/dosfsck", "-Y", "/dev/nflasha10"])
        time.sleep(0.5)
        for m in ("var", "etc"):
            E.sh(["umount", str(SYS / m)])
        time.sleep(8)
        E.must(["mount", "--bind", str(SYS / "tmp"), str(SYS / "etc")])
        E.must(["mount", "--bind", str(SYS / "tmp"), str(SYS / "var")])
        p.wait()
    E.battery_pull()
    (SYS / "etc/alboot/ctr/nocard").write_bytes(b"")
    s = start(None, during=repair)
    ok("Sony's check is over" in s["report"] and "REMOVED" in s["report"] and s["installed"] == (False, False),
       "Sony's repair running (a dosfsck process, /etc unmounted for 8 s): the gate waits for it, reads the facts after it, then acts (here: Rule A removal)")

    must_install()
    s = start("main", pre=lambda: (SYS / "tmp_wbshd/al.claim").write_bytes(b""))
    ok(not s["report"] and gate_execs(s["trace"]) == 0 and s["installed"] == (True, True) and s["ctr"] == [],
       "a start that brings back the claim (a snapshot taken with it): no gate, nothing counted, nothing broken (the loader is inert at that start)")
    s = start("main", pre=lambda: (SYS / "tmp_wbshd/al.lock").write_bytes(b""))
    ok("REMOVAL: a second gate" in s["report"] and s["installed"] == (False, False), "a start that brings back the gate's lock: REMOVED (Rule D: fails towards removal)")

    must_install()
    s = start("wake", programs=60, stays=True)
    rep = s["report"]
    for _ in range(20):                                                     # more programs while the gate stays: each loads the hook
        E.sh(["chroot", str(SYS), "/bin/busybox", "true"])
    tr = E.traces()                                                         # (the kernel's trace since this start's battery pull)
    alltrace += tr
    ok(gate_execs(tr) == 1 and len(gates()) == 1 and rep.count("INJECT done") == 1 and I.STAYS in rep and s["ctr"] == [],
       "the storm: fserr.sh and 80 more programs (20 of them while the gate stays): exactly ONE gate started (the kernel's exec events), the one that stays")
    E.battery_pull()
    (SYS / "etc/alboot/alhook.so").write_bytes((KIT / "alhook_broken.so").read_bytes())
    s = start("wake", programs=20)
    I.wait_for(lambda: not gates(), 240, 1.0)
    tr = E.traces()
    alltrace += tr
    n = gate_execs(tr)
    ok(installed()[0] is False and not gates() and n >= 2,
       "the broken claim (every program wins it): %d gates started; the load line is DELETED (Rule D) and NO gate is left: the one that applied does not "
       "stay once the loader is no longer installed" % n)
    E.battery_pull()
    uninstall()

    print("== installed: removal while a program maps the hook", flush=True)
    must_install()
    E.battery_pull()
    (SYS / "etc/alboot/ctr/nocard").write_bytes(b"")
    holder = []

    def hold():
        time.sleep(0.5)
        holder.append(subprocess.Popen(["chroot", str(SYS), "/bin/busybox", "sleep", "400"]))
    s = start(None, during=hold)
    _, r = E.image_now()
    ok("still mapped" in s["report"] and s["installed"] == (False, True) and "/alboot/alhook.so" in r["files"] and "/alboot/facts" not in r["files"] and not r["lost"],
       "a program still maps the hook: the load line is deleted, the facts and the rest go, the hook is LEFT (inert) and no cluster is lost")
    for p in holder:
        p.kill()
    E.kill_all()
    t = uninstall()
    ok("DONE" in t and installed() == (False, False), "  the USB uninstall then takes the rest")

    print("== installed: fserr.sh with and without the loader", flush=True)
    E.battery_pull()
    a = E.bootin(("/tmp",))[0]
    must_install()
    if not (SYS / "tmp_wbshd/al.claim").exists():
        (SYS / "tmp_wbshd/al.claim").write_bytes(b"")
    b_ = E.bootin(("/tmp",))[0]
    ok(a[0] == 0 and b_[0] == 0, "a sound partition: fserr.sh ends 0 without and with the loader")
    E.battery_pull()
    t = uninstall()
    _, r = E.image_now()
    ok(E.whole(t) and "DONE: the load line and /etc/alboot are gone" in t and installed() == (False, False) and not any(n.startswith("/alboot") for n in r["files"])
       and r["free"] == stock_r["free"], "uninstall: the load line, the gate, the key, the facts, the hook and the counters gone; the free space as before")


# ---------------------------------------------------------------------------------------------------------------- 5. power cuts
def torn_states(before, after, dirs, limit=4096):
    """Every state the volume can be left in when power goes while it changes from `before` to `after`: each changed 512-byte sector
    of the FAT and the folders on its own, the file data as one unit (all of it or none)."""
    g = fat12.geometry(after)
    meta, data = [], []
    for o in range(0, len(after), 512):
        if before[o:o + 512] != after[o:o + 512]:
            (meta if o < g["data"] or 2 + (o - g["data"]) // g["cs"] in dirs else data).append(o)
    units = [[o] for o in meta] + ([data] if data else [])
    n = len(units)
    out = []
    for mask in range(1 << n) if n <= 12 else [(1 << k) - 1 for k in range(n + 1)] + [((1 << n) - 1) ^ ((1 << k) - 1) for k in range(n + 1)]:
        b = bytearray(before)
        for k in range(n):
            if mask >> k & 1:
                for o in units[k]:
                    b[o:o + 512] = after[o:o + 512]
        out.append(bytes(b))
        if len(out) >= limit:
            break
    return out


def dir_clusters(img):
    g = fat12.geometry(img)
    cl = set()

    def walk(raw):
        for name, attr, first, _size in fat12._entries(raw):
            if attr & 0x10 and name not in (".", ".."):
                c, ch = first, []
                while 2 <= c < g["clusters"] + 2 and c not in ch:
                    ch.append(c)
                    v = fat12.fat_get(img, g, c)
                    if v >= 0xFF8 or v == 0:
                        break
                    c = v
                cl.update(ch)
                walk(b"".join(img[g["data"] + (x - 2) * g["cs"]:g["data"] + (x - 1) * g["cs"]] for x in ch))
    walk(img[g["root"]:g["data"]])
    return cl


def safe_state(img):
    """What a cut must never leave: a load line the camera's loader follows to a hook that is there but not whole; or a gate that would
    start with facts that are there but not whole (it would remove the loader by Rule C: the safe side, but not a state the install
    may leave with the load line written)."""
    r = fat12.check(img)
    files = r["files"]
    pre = files.get("/ld.so.preload")
    if pre is None or b"alhook.so" not in pre[1]:
        return True, r
    hook = files.get("/alboot/alhook.so")
    fx = files.get("/alboot/facts")
    hook_ok = hook is None or (hook[0] == len(HOOK) and hook[1] == HOOK and "/alboot/alhook.so" not in r["short"])
    facts_ok = fx is None or hook is None or fx[1] == facts(514)
    return hook_ok and facts_ok, r


def run_torn(stock):
    print("== installed: power cuts (torn writes)", flush=True)
    E.umount_etc()
    m = E.W / "tornmnt"
    m.mkdir(exist_ok=True)
    img = E.W / "torn.img"
    img.write_bytes(stock)
    E.must(["mount", "-t", "vfat", "-o", "loop,sync,shortname=mixed", str(img), str(m)])

    def snap():
        E.sh(["sync"])
        return img.read_bytes()

    def place(name, data):
        tmp = m / (name + ".new")
        tmp.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_bytes(data)
        os.rename(tmp, m / name)
    steps = [("mkdir alboot", lambda: (m / "alboot").mkdir()), ("mkdir ctr", lambda: (m / "alboot/ctr").mkdir()),
             ("place algate", lambda: place("alboot/algate", GATE)), ("place owner.pub", lambda: place("alboot/owner.pub", PUB)),
             ("place facts", lambda: place("alboot/facts", facts(514))), ("place alhook.so", lambda: place("alboot/alhook.so", HOOK)),
             ("place ld.so.preload", lambda: place("ld.so.preload", PRELOAD_TEXT)),
             ("make try.1", lambda: (m / "alboot/ctr/try.1").write_bytes(b"")), ("delete try.1", lambda: (m / "alboot/ctr/try.1").unlink()),
             ("make nocard", lambda: (m / "alboot/ctr/nocard").write_bytes(b"")),
             ("removal 1: ld.so.preload", lambda: (m / "ld.so.preload").unlink()), ("removal 2: nocard", lambda: (m / "alboot/ctr/nocard").unlink()),
             ("removal 2: ctr", lambda: (m / "alboot/ctr").rmdir()), ("removal 2: algate", lambda: (m / "alboot/algate").unlink()),
             ("removal 2: owner.pub", lambda: (m / "alboot/owner.pub").unlink()), ("removal 2: facts", lambda: (m / "alboot/facts").unlink()),
             ("removal 2: alhook.so", lambda: (m / "alboot/alhook.so").unlink()), ("removal 2: alboot", lambda: (m / "alboot").rmdir())]
    before = snap()
    unsafe, lost_ops, total = [], [], 0
    for label, fn in steps:
        fn()
        after = snap()
        states = torn_states(before, after, dir_clusters(after) | dir_clusters(before))
        lost_here = 0
        for st in states:
            total += 1
            good, r = safe_state(st)
            if not good:
                unsafe.append(label)
            if r["lost"]:
                lost_here += 1
        if lost_here:
            lost_ops.append("%s (%d of %d states)" % (label, lost_here, len(states)))
        before = after
    ok(not unsafe, "%d torn states over the %d writes of the install, the counters and the removal: in NONE does a load line lead to a hook that is "
       "there but not whole, or to facts that are there but not whole%s" % (total, len(steps), "" if not unsafe else "; NOT in: %s" % sorted(set(unsafe))))
    print("      torn states with a lost cluster (fserr.sh would end 1 and Sony's dosfsck -Y would free it at that start): %s"
          % ("; ".join(lost_ops) or "none"), flush=True)
    counter_ops = [x for x in lost_ops if ("try.1" in x or "nocard" in x) and "removal" not in x]
    ok(not counter_ops, "the counters (empty files) never leave a lost cluster, whatever the cut")
    place("alboot2/alhook.so", HOOK)                                        # the control: a hook deleted while it is mapped, and the cut then
    f = open(m / "alboot2/alhook.so", "rb")
    mm = mmap.mmap(f.fileno(), 0, prot=mmap.PROT_READ)
    (m / "alboot2/alhook.so").unlink()
    r = fat12.check(snap())
    mm.close()
    f.close()
    ok(len(r["lost"]) >= 1, "control: a hook deleted while a program maps it, the power cut then: %d lost cluster(s) (why removal waits until no "
       "program maps it)" % len(r["lost"]))
    E.sh(["umount", str(m)])
    E.mount_etc()


# ---------------------------------------------------------------------------------------------------------------- the run
def run(only=()):
    """The installed route's cases; the RAM-only gate's calls among them are returned for inner.py's trace check."""
    alltrace = []
    want = lambda part: not only or part in only                            # noqa: E731
    stock, stock_r = run_install()
    if want("installed"):
        run_starts(alltrace)
        run_facts(alltrace)
    if want("installed") or want("rules"):
        E.battery_pull()
        uninstall()
        run_rules(alltrace, stock_r)
    probs = trace_problems(alltrace)
    n = sum(1 for t in alltrace if t[1].endswith("al.gate"))
    ok(n and not probs, "the trace: every create, write-open, delete, rename, folder, mount and program start of the hook, the installed gate (%d calls) "
       "and the kit steps sent meanwhile (%d processes) is one section 1 permits; the installed gate never opened /dev/mem%s"
       % (n, len(kit_pids(alltrace)), "" if not probs else "; NOT: %s" % probs[:8]))
    marker = [t for t in alltrace if t[3].get("path") == "/tmp_wbshd/al.pass"]
    ok(marker and all(t[1].endswith(("al.gate", "al_ram.gate")) and t[2] in ("open", "unlink") for t in marker),
       "the marker al.pass is made and deleted by a gate, and by nothing else (%d calls)" % len(marker))
    if want("installed") or want("torn"):
        run_torn(stock)
    return [t for t in alltrace if t[1].endswith("al_ram.gate")]
