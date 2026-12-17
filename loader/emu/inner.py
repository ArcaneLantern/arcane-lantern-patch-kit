# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

"""inner.py: the cases of the loader's emulation for one body, the WSL side (emu.py runs it). Nothing here touches a camera.

Run as ROOT in WSL inside `unshare -m -p --fork`, in the sandbox of sandbox.py (the body's own initrd, Sony's fserr.sh, the stand-in
for the camera application with the body's own files mapped, a trace taken by the kernel):
    python3 inner.py <work folder> <kit folder> <initrd root> <fserr.sh> <sys folder>
The cases are those of the RAM-only route here, then the installed route's (installed.py), for a body whose coprocessor facts are
not read (so no coprocessor case). The RAM-only route's:
  the starter and the two put parts, the real libraries: no key, the key from its field, the process id handed over, a gate that is
  not this build's, a second try in one battery session;
  the RAM-only gate with each card of cards.py: what it applies (its memory then compared byte for byte by emu.py), a second gate in
  the same session, a try-out bundle, bundles the check refuses (a coprocessor write, another body, a changed byte), no card, a
  card without the file;
  the process id: not handed over, not a number, process 1, a process that is not the application, no application;
  the gate killed while it writes;
  the power switch with a module marked WAKE: the signs of a sleep (the kernel's count, its log's clock, each alone, none), a module
  found there already, a module whose place the camera changed back (not put back), a kernel with neither file;
  the trace: what the RAM-only gate wrote, deleted and renamed, and that it never opened /dev/mem.
"""
import hashlib
import json
import os
import re
import shutil
import signal
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sandbox as E  # noqa: E402

NBIN = E.NBIN
RUN = NBIN.parent / "run"
BODY = E.BODY
MWF = int((NBIN / "mwf_base").read_text().strip(), 16)
FP, ARG = MWF + BODY["fp"], MWF + BODY["arg"]
STATUS = BODY["status"]
RESULT = "tmp_wbshd/readcheck_result.txt"
LATER = "tmp_wbshd/al_ram_report.txt"
RAM_WRITES = {"/tmp_wbshd/al_ram.lock", "/tmp_wbshd/al_result.tmp", "/proc/514/mem", "/tmp_wbshd/al.pass", "/tmp_wbshd/al_ram_report.tmp"}
RAM_UNLINKS = {"/tmp_wbshd/al_result.tmp", "/tmp_wbshd/al.pass", "/tmp_wbshd/al_ram_report.tmp"}
RAM_RENAMES = {("/tmp_wbshd/al_result.tmp", "/tmp_wbshd/readcheck_result.txt"), ("/tmp_wbshd/al_ram_report.tmp", "/tmp_wbshd/al_ram_report.txt")}
PUB = (NBIN / "owner.pub").read_bytes()
EMUKEY = str(NBIN / "libJit_alstart_emukey.so")                        # the starter with the emulation's key (an absolute path: kit_step takes it)
RAM_GATE = (E.KIT / "algate_ram").read_bytes()
VER = E.PINS["version"]
CASES = json.loads((NBIN / "cases.json").read_text())
STAYS = "This gate stays for the battery session: after each switch-on it puts back the "
BOTH = ("count", "klog")
CUR = {"flags": {}, "signs": BOTH, "pid": 514}                          # pid: the stand-in's process id (514 unless a case moves it)
ok = E.ok


# ---------------------------------------------------------------------------------------------------------------- the kernel's signs of a sleep
# As the A7 IV's kernel shows a power-switch sleep (its log read on a camera, 2026-12-13): the count of sleeps it came back from
# (/sys/kernel/debug/suspend_stats, "success: N") and its log (/dev/kmsg), whose clock starts again when the camera wakes.
STATS = ("success: %d\nfail: 0\nfailed_freeze: 0\nfailed_prepare: 0\nfailed_suspend: 0\nfailed_suspend_late: 0\nfailed_suspend_noirq: 0\n"
         "failed_resume: 0\nfailed_resume_early: 0\nfailed_resume_noirq: 0\nfailures:\n  last_failed_dev:\t\n\t\t\t\n  last_failed_errno:\t0\n")
KERNEL = {"seq": 0, "t0": 0.0, "count": 0}


def klog_add(lines, us0=None):
    """Records as /dev/kmsg gives them ("priority,sequence,microseconds,-;text"); their times run on from the kernel's clock, or from us0."""
    us = int((time.monotonic() - KERNEL["t0"]) * 1e6) if us0 is None else us0
    out = ""
    for ln in lines:
        out += "6,%d,%d,-;%s\n" % (KERNEL["seq"], us, ln)
        KERNEL["seq"] += 1
        us += 137
    with open(E.SYS / "emu/kmsg", "a") as f:
        f.write(out)
    return us


def kernel_new():
    """A cold boot's kernel: no sleep yet, a log that starts. CUR["signs"] says which of the two files this kernel offers."""
    d = E.SYS / "sys/kernel/debug"
    d.mkdir(parents=True, exist_ok=True)
    for p in (d / "suspend_stats", E.SYS / "emu/kmsg"):
        if p.exists():
            p.unlink()
    KERNEL.update(seq=0, t0=time.monotonic() - 2.288274, count=0)
    if "count" in CUR["signs"]:
        (d / "suspend_stats").write_text(STATS % 0)
    if "klog" in CUR["signs"]:
        klog_add(["WARMBOOT", "PM: noirq resume of devices complete after 0.245 msecs", "UDIF: resume start: unified drivers", "Restarting tasks ... done."])


def battery_pull():
    E.battery_pull()
    kernel_new()


def power_switch(hold=2.0, signs=None, lag=0.6):
    """The power switch, off and on, as the A7 IV's kernel does it: every process is held while the camera sleeps (here the gates:
    SIGSTOP; no clock a process reads tells of it), the kernel counts one more sleep and its log's clock starts again (`signs`: which of
    the two this sleep shows; default: those this kernel offers), the camera wakes (SIGCONT); the count comes `lag` s after."""
    signs = CUR["signs"] if signs is None else signs
    pids = gate_running()
    for p in pids:
        os.kill(p, signal.SIGSTOP)
    if "klog" in signs:
        klog_add(["PM: Syncing filesystems ... done.", "Freezing user space processes ... (elapsed 0.002 seconds) done.", "CPU3: shutdown"])
    time.sleep(hold)
    if "klog" in signs:
        KERNEL["t0"] = time.monotonic() - 0.122087                        # the kernel's clock starts again
        klog_add(["Enabling non-boot CPUs ...", "CPU1 is up", "Restarting tasks ... done."])
    for p in pids:
        os.kill(p, signal.SIGCONT)
    if "count" in signs:
        time.sleep(lag)
        KERNEL["count"] += 1
        tmp = E.SYS / "sys/kernel/debug/suspend_stats.new"
        tmp.write_text(STATS % KERNEL["count"])
        os.replace(tmp, E.SYS / "sys/kernel/debug/suspend_stats")
    return pids


# ---------------------------------------------------------------------------------------------------------------- the stand-in and the gate
def start_app(pid=514):
    """The stand-in for the camera application, at process `pid` of the sandbox (the next process number after pid - 1)."""
    CUR["pid"] = pid
    shutil.copy(NBIN / "pages.bin", E.SYS / "emu/pages.bin")
    (E.SYS / "emu/cp_pages.bin").write_bytes(b"")                       # no coprocessor model: its facts are not read for this body
    for n in ("cp_now.bin", "cpw_jobs", "cpw_writes", "fake_im.txt", "cpw_log", "cpw_off", "monitor_off"):
        p = E.SYS / "emu" / n
        if p.exists():
            p.unlink()
    for n, v in CUR["flags"].items():
        (E.SYS / "emu" / n).write_text("%s\n" % v)
    log = E.SYS / "emu/fake_im.txt"
    (E.SYS / "proc/sys/kernel/ns_last_pid").write_text("%d" % (pid - 1))
    app = subprocess.Popen(["chroot", str(E.SYS), "/emu/stand_in"])
    end = time.time() + 20
    while time.time() < end and not (log.exists() and "ready:" in log.read_text()):
        time.sleep(0.2)
    return app


def gate_running():
    """The gates running: the RAM-only gate and the installed one (the power switch holds both)."""
    E.reap()
    return [p for p in E.ns_pids() if (E.comm(p) in ("al_ram.gate", "al.gate") or any(g in E.cmdline(p) for g in ("/tmp_wbshd/al_ram.gate", "/tmp_wbshd/al.gate")))
            and E.state(p) not in ("Z", "X", "?")]


def wait_for(cond, limit, step=0.25):
    end = time.time() + limit
    while time.time() < end:
        if cond():
            return True
        time.sleep(step)
    return bool(cond())


def mem(addr, n):
    with open(E.SYS / "proc" / str(CUR["pid"]) / "mem", "rb", 0) as f:
        f.seek(addr)
        return f.read(n)


def num(rel):
    try:
        return int((E.SYS / rel).read_text().strip())
    except (OSError, ValueError):
        return 0


def text(rel):
    p = E.SYS / rel
    return p.read_text(encoding="latin-1") if p.is_file() else ""


def dump(name):
    """The pages the reference read or wrote, and the slots (from the status block): for emu.py's comparison."""
    d = RUN / name
    d.mkdir(parents=True, exist_ok=True)
    raw = (NBIN / "dump_addrs.bin").read_bytes()
    addrs = list(struct.unpack("<%dQ" % (len(raw) // 8), raw))
    st, c, dd, dl = struct.unpack("<IxxxxQQQ", mem(STATUS, 32))
    if st == 2:
        addrs += list(range(c, c + 0x10000, 4096)) + list(range(dd, dd + (dl or 0x4000), 4096))
    with open(d / "dump.bin", "wb") as o:
        for a in addrs:
            try:
                b = mem(a, 4096)
            except OSError:
                b = b""
            if len(b) == 4096:
                o.write(struct.pack("<Q", a) + b)
    return st, c, dd, dl


def save(name, **texts):
    d = RUN / name
    d.mkdir(parents=True, exist_ok=True)
    for k, v in texts.items():
        (d / (k + ".txt")).write_text(v, encoding="latin-1")
    (d / "stand_in.txt").write_text(text("emu/fake_im.txt"))


def app_hash(name):
    """The camera application's watched pages and slots now."""
    dump(name)
    return hashlib.sha256((RUN / name / "dump.bin").read_bytes()).hexdigest()


def staged():
    p = E.SYS / "tmp_wbshd/alstage/algate"
    return p.read_bytes() if p.is_file() else b""


def put_ram():
    return E.kit_step("libJit_alput1_ram.so", claim=False), E.kit_step("libJit_alput2_ram.so", claim=False)


def start_ram_gate(app_pid=b"514\n"):
    """What the starter does once its own checks pass (its own run is the starter's case): the key, the folders, the camera
    application's process id (app.pid; None: not written), the STAGED gate written as al_ram.gate and started, then removed."""
    g = staged()
    if g != RAM_GATE:
        raise SystemExit("STOP: the staged gate is not the kit's RAM-only gate (%d bytes)" % len(g))
    (E.SYS / "tmp_wbshd/alboot/ctr").mkdir(parents=True, exist_ok=True)
    os.chmod(E.SYS / "tmp_wbshd/alboot", 0o700)
    (E.SYS / "tmp_wbshd/alboot/owner.pub").write_bytes(PUB)
    if app_pid is not None:
        (E.SYS / "tmp_wbshd/alboot/app.pid").write_bytes(app_pid)
    x = E.SYS / "tmp_wbshd/al_ram.gate"
    x.write_bytes(g)
    os.chmod(x, 0o700)
    p = subprocess.Popen(["chroot", str(E.SYS), "/tmp_wbshd/al_ram.gate"])
    time.sleep(1.5)
    x.unlink()
    (E.SYS / "tmp_wbshd/alstage/algate").unlink()
    (E.SYS / "tmp_wbshd/alstage").rmdir()
    return p


def ram_trace_problems(tr):
    bad = []
    for _pid, prog, ev, f in tr:
        if not prog.endswith("al_ram.gate"):
            continue
        path, dfd = f.get("path", ""), int(f.get("dfd", "-100"))
        relative = dfd >= 0 and not path.startswith("/")
        writing = ev == "open" and int(f.get("flags", "0"), 16) & (0x1 | 0x2 | 0x40 | 0x200)
        if ev in ("exec", "mount", "mkdir", "rmdir"):
            bad.append("RAM gate %s %s" % (ev, f))
        elif writing and not (path in RAM_WRITES or (relative and path in E.COUNTERS)):
            bad.append("RAM gate writes %s" % path)
        elif ev == "unlink" and not (path in RAM_UNLINKS or (relative and path in E.COUNTERS)):
            bad.append("RAM gate deletes %s" % path)
        elif ev == "rename" and (f.get("from"), f.get("to")) not in RAM_RENAMES:
            bad.append("RAM gate renames %s" % f)
        elif ev == "open" and path == "/dev/mem":
            bad.append("RAM gate opens /dev/mem (this body's coprocessor facts are not read)")
    return bad


def applied(rep):
    return rep.count(": applied (")


# ---------------------------------------------------------------------------------------------------------------- the starter (real)
def run_starter():
    print("== the RAM-only starter itself and the two put parts (the real libraries, under qemu in busybox)", flush=True)
    battery_pull()
    E.set_dev(None, True)
    t = E.kit_step("libJit_alput2_ram.so", claim=False)
    ok("NOT DONE: part 1 is not on the RAM disk" in t and not staged(), "part 2 without part 1: NOT DONE, nothing staged")
    t1, t2 = put_ram()
    left = sorted(str(p.relative_to(E.SYS / "tmp_wbshd")) for p in (E.SYS / "tmp_wbshd").rglob("*"))
    ok(E.whole(t1) and E.whole(t2) and "DONE: part 1 of 2 is on the RAM disk" in t1 and "DONE: the gate is on the RAM disk" in t2 and staged() == RAM_GATE
       and "algate.p1" not in " ".join(left),
       "part 1 then part 2: the RAM-only gate staged on the RAM disk byte for byte (%d bytes, its SHA-256 checked by part 2), part 1 removed" % len(RAM_GATE))
    t = E.kit_step("libJit_alstart.so")
    ok(E.whole(t) and "al_start %s build " % VER in t and "im_ppid 1\n" in t and "start NO_KEY" in t and not (E.SYS / "tmp_wbshd/alboot/owner.pub").exists()
       and not (E.SYS / "tmp_wbshd/alboot/app.pid").exists() and staged() == RAM_GATE,
       "as the kit ships it (key field empty): NO_KEY; no key and no process id written, the staged gate left")
    t = E.kit_step(EMUKEY)
    key = (E.SYS / "tmp_wbshd/alboot/owner.pub").read_bytes() if (E.SYS / "tmp_wbshd/alboot/owner.pub").is_file() else b""
    handed = (E.SYS / "tmp_wbshd/alboot/app.pid").read_bytes() if (E.SYS / "tmp_wbshd/alboot/app.pid").is_file() else b""
    own = [ln.split()[1] for ln in t.splitlines() if ln.startswith("im_pid ")]
    ok(len(own) == 1 and handed == own[0].encode() + b"\n" and "the camera application's process id is handed to the gate (app.pid)" in t,
       "the starter hands over its own process id (the program it is loaded into: %s here, the camera application on a camera): app.pid holds "
       "that number and a line end" % (own[0] if own else "?"))
    ok(E.whole(t) and "card key: set (32 bytes, from the key field)" in t and key == PUB and "staged_gate_bytes %d\n" % len(RAM_GATE) in t
       and "the staged gate is this build's RAM-only gate (size and SHA-256)" in t and ("start SPAWNED" in t or "start CLONE_FAILED" in t)
       and not (E.SYS / "tmp_wbshd/al_ram.gate").exists() and not (E.SYS / "tmp_wbshd/alstage").exists(),
       "with the emulation key: the key written byte for byte, the staged gate checked (size, SHA-256), written as al_ram.gate and removed with "
       "the staged gate and its folder (%s)" % ("SPAWNED" if "start SPAWNED" in t else "CLONE_FAILED: qemu has no CLONE_PARENT"))
    E.reap()
    battery_pull()
    E.set_dev(None, True)
    t = E.kit_step(EMUKEY)
    ok(E.whole(t) and "start BAD_IMAGE (no staged gate" in t and not (E.SYS / "tmp_wbshd/al_ram.gate").exists(), "no put step first: BAD_IMAGE, no gate written")
    put_ram()
    p = E.SYS / "tmp_wbshd/alstage/algate"
    b = bytearray(p.read_bytes())
    b[1000] ^= 1
    p.write_bytes(bytes(b))
    t = E.kit_step(EMUKEY)
    ok(E.whole(t) and "start BAD_IMAGE (the staged gate is not this build's" in t and not (E.SYS / "tmp_wbshd/al_ram.gate").exists(),
       "a staged gate with one bit changed: BAD_IMAGE (SHA-256), not started")
    battery_pull()
    E.set_dev(None, True)
    put_ram()
    (E.SYS / "tmp_wbshd/al_ram.lock").write_bytes(b"")
    t = E.kit_step(EMUKEY)
    ok(E.whole(t) and "start REFUSED_TRIED" in t and not (E.SYS / "tmp_wbshd/alboot/owner.pub").exists(),
       "a RAM try already ran in this battery session (its lock there): REFUSED_TRIED, nothing written")
    E.reap()


# ---------------------------------------------------------------------------------------------------------------- one RAM-only try
def t4(name, card, flags=None, during=None, stays=False):
    CUR["flags"] = dict(flags or {})
    battery_pull()
    E.set_dev(card, True)
    app = start_app()
    E.bootin()
    put_ram()
    g = start_ram_gate()
    th = None
    if during:
        th = threading.Thread(target=during, args=(g,), daemon=True)
        th.start()
    wait_for(lambda: E.whole(text(RESULT)) or not gate_running(), 400, 0.5)   # its finished report (a gate that stays does not end), or its end
    if th:
        th.join(timeout=60)
    if not stays:
        wait_for(lambda: not gate_running(), 30, 0.25)
    time.sleep(0.5)
    rep = text(RESULT)
    st = dump(name)
    save(name, report=rep)
    CUR["flags"] = {}
    return {"report": rep, "status": st, "fp": struct.unpack("<Q", mem(FP, 8))[0], "arg": struct.unpack("<I", mem(ARG, 4))[0], "app_alive": app.poll() is None,
            "trace": E.traces(), "stand_in": text("emu/fake_im.txt"), "jobs": num("emu/cpw_jobs"), "gates": gate_running()}


def early(name, app_pid, app=True):
    """A RAM-only try that must end before it does anything: its report, its trace, and whether anything of the camera changed."""
    CUR["flags"] = {}
    battery_pull()
    E.set_dev("main", True)
    a = start_app() if app else None
    E.bootin()
    put_ram()
    g = start_ram_gate(app_pid=app_pid)
    try:
        g.wait(timeout=120)
    except subprocess.TimeoutExpired:
        pass
    wait_for(lambda: not gate_running(), 30)
    rep = text(RESULT)
    save(name, report=rep)
    untouched = True
    if a:
        untouched = a.poll() is None and struct.unpack("<I", mem(STATUS, 4))[0] == 0 and struct.unpack("<Q", mem(FP, 8))[0] == 0
    return rep, E.traces(), untouched


def run_ram():
    alltrace = []
    model, fw = BODY["model"], BODY["firmware"]
    n_main = CASES["answers"]["main"].count("APPLIED")
    print("== the RAM-only try: the card \"main\" (%s; %d modules applied by the reference)" % (", ".join(CASES["modules"]["main"]), n_main), flush=True)
    r = t4("t4_main", "main")
    rep = r["report"]
    alltrace += r["trace"]
    ok(E.whole(rep) and "RAM-ONLY" in rep and "the installed loader: not there" in rep and "ALANTERN.BIN there" in rep and "INJECT done" in rep
       and "+ 0x100000" in rep and r["status"][0] == 2 and r["status"][3] == 0x100000,
       "the RAM-only gate (put in two parts, started from the stage) reads the card; INJECT makes the two slots (64 KiB + 1 MiB)")
    ok("a card's first sector reads already: the card driver is up (no marker wait)" in rep,
       "the card reads at the first look: no marker wait (this build knows no card-driver marker of the body)")
    ok("camera application: process 514, handed over by the starter (it runs inside the application); this build holds no fact of this body's "
       "to compare it with" in rep and "camera application: process 514, im.elf, parent 1, start time " in rep,
       "the camera application's process id comes from the starter (app.pid); this build has no fact of it to compare; the process is im.elf with parent 1")
    facts = rep[rep.find("probe facts"):rep.find("processes now:")] if "probe facts" in rep and "processes now:" in rep else ""
    ok(("this build is for %s %s" % (model, fw)) in facts and ('/version.txt: "%s"' % BODY["version_txt"]) in facts and " /etc vfat rw" in facts
       and "/etc: filesystem type 0x4d44, cluster 16384 bytes, clusters " in facts and "/etc/ld.so.preload: absent; /etc/alboot: absent" in facts
       and "    mmca b " in facts and " bytes, its first sector reads" in facts and "  boot mode (/proc/udm/upm_bootmode): " in facts
       and "  im.elf's command line: " in facts,
       "the probe facts are in the report (what a port of the loader to this body needs): the build's body, /version.txt, how /etc is mounted and its "
       "cluster size, no load line and no loader folder, the card node, the boot mode, the command line (%d lines)" % facts.count("\n"))
    ok("the coprocessor: the loader's own writer" not in rep and "WRITER" not in r["stand_in"] and r["jobs"] == 0 and "!!" not in rep,
       "no module touches the coprocessor: the writer is never placed or called; no '!!' in the report")
    ok(applied(rep) == n_main and "choice %d: emu-state-a-v1 is the one for this camera" % CASES["state_choice"] in rep and r["fp"] == 0 and r["arg"] == 0 and r["app_alive"]
       and STAYS not in rep and not r["gates"],
       "%d modules applied, as the reference (emu-state-b-v1 skipped: the other state of choice %d); the pointer back to 0; the camera "
       "application up; no module marked WAKE, so the gate ends" % (n_main, CASES["state_choice"]))
    t0 = time.time()
    put_ram()
    g = start_ram_gate()
    g.wait(timeout=60)
    rep2 = text(RESULT)
    save("t4_twice", report=rep2)
    alltrace += E.traces()
    ok("a RAM try already ran in this battery session" in rep2 and "INJECT" not in rep2 and time.time() - t0 < 40,
       "a second RAM-only gate in the same battery session ends at its own lock: nothing done")

    r = t4("t4_try", "try")
    alltrace += r["trace"]
    ok(E.whole(r["report"]) and applied(r["report"]) == n_main and r["app_alive"] and r["fp"] == 0 and "!!" not in r["report"],
       "a try-out bundle (the card \"try\"): the RAM-only gate applies it (%d modules)" % n_main)

    for name, card, what in (("t4_cp", "cp", "a module that writes the coprocessor, which this body's gate has no window for"),
                             ("t4_other", "other", "a bundle only for another body"),
                             ("t4_badsig", "badsig", "one byte the bundle signs changed")):
        r = t4(name, card)
        rep = r["report"]
        alltrace += r["trace"]
        code = CASES["check"][card]
        ok(E.whole(rep) and ("bundle check: %d = " % code) in rep and "no file: nothing applied" in rep and applied(rep) == 0 and "INJECT" not in rep
           and r["status"][0] == 0 and r["fp"] == 0 and r["app_alive"] and r["jobs"] == 0,
           "%s (%s): the gate's bundle check gives %d (%s), as alb.py's; nothing applied, no slots made, the camera application untouched"
           % (name, what, code, CASES["check_name"][card]))

    for name, card, want in (("t4_nocard", None, "no card's first sector reads, and this build knows no card-driver marker of this body: Rule A not judged"),
                             ("t4_nofile", "nofile", "a card's first sector reads already")):
        r = t4(name, card)
        rep = r["report"]
        alltrace += r["trace"]
        ok(E.whole(rep) and want in rep and "no ALANTERN.BIN on any card: nothing applied" in rep and "INJECT" not in rep and r["app_alive"]
           and r["status"][0] == 0, "%s: %s; nothing applied" % (name, "no card at all: Rule A not judged, nothing counted" if card is None else "a card without the file"))

    print("== the RAM-only try: the process id the starter hands over", flush=True)
    for name, pid, app, want, what in (
            ("t4_nopid", None, True, ("the camera application's process id was not handed over", "END: no process id of the camera application to use"),
             "no app.pid (a gate started by anything but its starter)"),
            ("t4_badpid", b"51x\n", True, ("the camera application's process id was not handed over", "END: no process id of the camera application to use"),
             "app.pid is not a number and a line end"),
            ("t4_wrongpid", b"1\n", True, ("the camera application's process id was not handed over", "END: no process id of the camera application to use"),
             "app.pid names process 1"),
            ("t4_otherpid", b"600\n", True, ("process 600 is not named im.elf with parent 1", "END: the camera application is not the process expected"),
             "app.pid names a process that is not there"),
            ("t4_notapp", b"514\n", False, ("process 514 is not named im.elf with parent 1", "END: the camera application is not the process expected"),
             "app.pid names the application's number with no application there")):
        rep, tr, untouched = early(name, pid, app)
        alltrace += tr
        ok(E.whole(rep) and all(w in rep for w in want) and "INJECT" not in rep and "try note taken" not in rep and untouched,
           "%s: the gate ends before it reads a card or writes anything (%s); the camera application untouched" % (what, want[1][5:]))

    box = {}

    first = CASES["app_sites"][0]                                         # the first place the card writes (the writes go in the modules' order)
    first_new = bytes.fromhex(first[2])

    def killer(g):
        end = time.time() + 300
        while time.time() < end and mem(first[0], len(first_new)) != first_new:
            pass
        pids = gate_running()
        for p in pids:
            try:
                os.kill(p, signal.SIGKILL)
            except OSError:
                pass
        box["killed"] = bool(pids)
    r = t4("t4_killed", "main", during=killer)
    alltrace += r["trace"]
    torn = []
    for a, old, new in CASES["app_sites"]:
        now = mem(a, len(old) // 2)
        if now not in (bytes.fromhex(old), bytes.fromhex(new)):
            torn.append(hex(a))
    n_new = sum(mem(a, len(o) // 2) == bytes.fromhex(n) for a, o, n in CASES["app_sites"])
    ok(box.get("killed") and r["app_alive"] and r["fp"] == 0 and not torn and n_new >= 1,
       "the RAM-only gate killed as soon as the card's first place holds its new bytes: the camera application up, the pointer 0, every place "
       "of appFw.so the card writes holds its old or its new bytes (no torn place: %d places, %d new when it was killed)" % (len(CASES["app_sites"]), n_new))
    return alltrace


# ---------------------------------------------------------------------------------------------------------------- the power switch
def after(rep, mark):
    return rep[rep.rfind(mark):] if mark in rep else ""


def run_switch():
    print("== the RAM-only try with a module marked WAKE (card \"wake\"): the gate stays; the power switch", flush=True)
    n_wake = CASES["answers"]["wake"].count("APPLIED")
    site, old, new = CASES["wake_site"][0], bytes.fromhex(CASES["wake_site"][1]), bytes.fromhex(CASES["wake_site"][2])
    r = t4("s_wake", "wake", stays=True)
    rep = r["report"]
    tr = list(r["trace"])
    app0 = app_hash("s_wake_0")
    m = re.search(r"signs of a sleep this gate watches \(reads only\): the kernel's count of sleeps: (\d+); the kernel log's clock: at (\d+)\.(\d{3}) s; "
                  r"the kernel's count of time asleep: (-?\d+) ms", rep)
    ok(m and m.group(1) == "0" and STAYS + "1 module(s)" in rep and applied(rep) == n_wake and mem(site, len(new)) == new and len(r["gates"]) == 1
       and "!!" not in rep, "the card \"wake\": %d applied, one of them marked WAKE: the gate stays; it names the signs of a sleep it watches "
       "(count 0, the log's clock at %s s)" % (n_wake, (m.group(2) + "." + m.group(3)) if m else "?"))
    power_switch(hold=4.0, signs=())
    time.sleep(12)
    ok(not (E.SYS / LATER).exists() and len(gate_running()) == 1 and app_hash("s_wake_none") == app0 and sorted(os.listdir(E.SYS / "tmp_wbshd/alboot/ctr")) == [],
       "a sleep that none of the signs shows: not noticed; no report, no note, nothing written; the gate stays")
    power_switch()
    wait_for(lambda: "switch-ons so far: 1" in text(LATER), 120)
    sw = after(text(LATER), "switch-on 1:")
    ok("try note taken: try.1" in sw and "put back 0, there already 1, of the 1 module(s) this gate puts back" in sw and app_hash("s_wake_1") == app0
       and "!!" not in sw, "switch-on 1 (both signs): the module marked WAKE is found there already (the application kept its memory): nothing written")
    power_switch(signs=("count",))
    wait_for(lambda: "switch-ons so far: 2" in text(LATER), 90)
    sw = after(text(LATER), "switch-on 2:")
    ok("the kernel's count of sleeps grew" in sw and "the kernel log's clock went back" not in sw and "there already 1, of the 1 module(s)" in sw
       and app_hash("s_wake_2") == app0, "switch-on 2, the kernel's count of sleeps alone: noticed; nothing to write")
    power_switch(signs=("klog",))
    wait_for(lambda: "switch-ons so far: 3" in text(LATER), 90)
    sw = after(text(LATER), "switch-on 3:")
    ok("the kernel log's clock went back" in sw and "the kernel's count of sleeps grew" not in sw and "there already 1, of the 1 module(s)" in sw
       and app_hash("s_wake_3") == app0, "switch-on 3, the kernel log's clock alone: noticed; nothing to write")
    with open(E.SYS / "proc/514/mem", "r+b", 0) as f:                        # the camera puts its own bytes back in the place the module wrote
        f.seek(site)
        f.write(old)
    app1 = app_hash("s_wake_3b")
    power_switch()
    wait_for(lambda: "switch-ons so far: 4" in text(LATER), 120)
    sw = after(text(LATER), "switch-on 4:")
    ok("emu-wake-v1: not put back: a place of the camera application it writes no longer holds its bytes" in sw and mem(site, len(old)) == old
       and app_hash("s_wake_4") == app1 and "put back 0, there already 0" in sw,
       "switch-on 4, the module's place holding the camera's bytes again: the gate does NOT write the camera application (a pass after a switch-on "
       "never does); that module is not put back")
    os.kill(514, signal.SIGKILL)
    ok(wait_for(lambda: not gate_running(), 60), "the camera application gone: the gate that stayed ends")
    tr += E.traces()
    CUR["signs"] = ()
    try:
        r = t4("s_nosigns", "wake", stays=True)
    finally:
        CUR["signs"] = BOTH
    rep = r["report"]
    tr += r["trace"]
    ok("the kernel's count of sleeps: not to be read (/sys/kernel/debug/suspend_stats); the kernel log's clock: not to be read (/dev/kmsg)" in rep
       and applied(rep) == n_wake and STAYS + "1 module(s)" in rep and E.whole(rep),
       "a kernel that offers neither file: the report says so for each; the first pass is as ever (%d applied) and the gate stays" % n_wake)
    os.kill(514, signal.SIGKILL)
    wait_for(lambda: not gate_running(), 60)
    return tr + E.traces()


def run_all():
    only = (NBIN / "only.txt").read_text().split() if (NBIN / "only.txt").is_file() else []   # a part alone, to look into it; never for a result
    if only:
        print("NOTE  only %s (a file only.txt asks for it): NOT a full run" % only, flush=True)
    tr = []
    if not only or "starter" in only:
        run_starter()
    if not only or "ram" in only:
        tr += run_ram()
    if not only or "switch" in only:
        tr += run_switch()
    if not only or any(x in only for x in ("installed", "rules", "torn")):
        import installed                                                    # the installed route's cases (they use this script's helpers)
        tr += installed.run(only)
    probs = ram_trace_problems(tr)
    n = sum(1 for t in tr if t[1].endswith("al_ram.gate"))
    ok(n and not probs, "the trace: the RAM-only gate wrote the RAM disk and the camera application's memory only (%d calls; no exec, no mount, "
       "no folder, nothing on /etc, never /dev/mem)%s" % (n, "" if not probs else "; NOT: %s" % probs[:6]))


if __name__ == "__main__":
    E.main(run_all)
