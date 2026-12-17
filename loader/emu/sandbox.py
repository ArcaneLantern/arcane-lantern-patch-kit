# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

"""sandbox.py: the emulation's sandbox, the WSL side (loader/emu/emu.py runs inner.py, which uses this). Nothing here touches a camera.

Run as ROOT in WSL inside `unshare -m -p --fork` (its own mounts, its own process numbers: the script is process 1). What is real: the
body's own dynamic loader, C library, busybox and du (from its main initrd) and Sony's fserr.sh, run under qemu-aarch64; the built
files of the loader for that body, byte for byte; /etc as a FAT12 volume laid out as the camera's (16 KiB clusters, one FAT), mounted
by the kernel (WSL's, not the camera's) with /etc and /var bound to it, sync; the RAM disk as a tmpfs; a card as a loop device.
Stood in for: the camera application (stand_in.c, process 514); bootin.elf (this script runs fserr.sh as bootin would).
The trace is taken by the KERNEL, from outside the programs: kprobes on the calls that create, open for writing, delete, rename, make
folders and mount, and the exec and fork tracepoints, in a trace instance of its own that follows this script's process tree.

    python3 inner.py <work folder> <kit folder> <initrd root> <fserr.sh> <sys folder>
"""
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

W, KIT, INITRD, FSERR, NBIN = (Path(a) for a in sys.argv[1:6])
SYS = W / "root"
IMG, LOGIMG = W / "etc.img", W / "log.img"
sys.path.insert(0, str(Path(__file__).resolve().parent))
import fat12  # noqa: E402

PINS = json.loads((KIT / "pins.json").read_text())
BODY = json.loads((NBIN / "body.json").read_text())
# The card driver's character nodes: every body's devno.ko names these three (an A7 IV shows them with or without a card); the
# installed gate takes them from the camera's facts, which the install library reads from /dev.
MARKERS = ["/dev/mmca-char", "/dev/mmcb-char", "/dev/mmcc-char"]
TAG = re.sub(r"[^a-z0-9_]", "_", W.name.lower())                         # this run's own names (trace instance, probes, binfmt): bodies may run at once
BINFMT = "/proc/sys/fs/binfmt_misc/al_emu_%s" % TAG
CARDS = {}
results = []


# ---------------------------------------------------------------------------------------------------------------- the sandbox
def build_sysroot():
    """The body's main initrd as the sandbox's root, with Sony's fserr.sh, the stand-in and the body's own files."""
    if SYS.exists():
        for m in ("dev", "proc", "sys", "tmp_wbshd", "etc", "var", "tmp", "log"):
            sh(["umount", "-l", str(SYS / m)])
        shutil.rmtree(SYS)
    shutil.copytree(INITRD, SYS, symlinks=True)
    for d in ("bin", "lib"):
        for p in (SYS / d).iterdir():
            if p.is_file() and not p.is_symlink():
                os.chmod(p, 0o755)
    for d in ("usr/bin", "usr/lib", "sbin", "jiritsu", "tmp_wbshd", "dev", "proc", "sys", "etc", "var", "tmp", "log", "emu/real"):
        (SYS / d).mkdir(parents=True, exist_ok=True)
    shutil.copy(FSERR, SYS / "usr/bin/fserr.sh")
    os.chmod(SYS / "usr/bin/fserr.sh", 0o755)
    (SYS / "version.txt").write_text(BODY["version_txt"] + "\n")
    (SYS / "sbin/dosfsck").write_text("#!/bin/sh\nsleep 12\n")         # a stand-in for Sony's repair: a process whose command line names dosfsck
    os.chmod(SYS / "sbin/dosfsck", 0o755)
    for n in ("stand_in", "layout.bin", "mwf_base", "sen_base", "body.txt", "stub_expected.bin", "cpw_expected.bin"):
        shutil.copy(NBIN / n, SYS / "emu" / n)
    os.chmod(SYS / "emu/stand_in", 0o755)
    shutil.copy(NBIN / "im.elf", SYS / "emu/real/im.elf")
    for n in ("appFw.so", "libMWF.so", "libsencore.so"):
        shutil.copy(NBIN / n, SYS / "usr/lib" / n)


def battery_pull():
    """Everything stops; the RAM disk is empty; /etc is mounted again (sync: what was written is on it)."""
    kill_all()
    sh(["umount", str(SYS / "tmp_wbshd")])
    must(["mount", "-t", "tmpfs", "-o", "mode=0777", "none", str(SYS / "tmp_wbshd")])
    umount_etc()
    mount_etc()
    trace_clear()


def set_dev(card=None, marker=True):
    """/dev of the sandbox: null; the card's node (a loop device) when there is a card; the card-driver markers when the driver is up;
    /dev/mem as the emulation's physical memory (a file) and /dev/kmsg as the kernel's log (a file, absent when this kernel has none)."""
    sh(["umount", str(SYS / "dev")])
    must(["mount", "-t", "tmpfs", "-o", "mode=0755", "none", str(SYS / "dev")])
    must(["mknod", "-m", "666", str(SYS / "dev/null"), "c", "1", "3"])
    if card == "unreadable":
        # A node with nothing readable behind it: block major 240 (set aside for local use) has no driver, so its open fails. Not a
        # loop number: once one is opened the kernel makes that loop device, and a run on another body (losetup -f) may attach a card to it.
        must(["mknod", "-m", "600", str(SYS / "dev/mmca"), "b", "240", "0"])
    elif card:
        loop = CARDS[card]
        st = os.stat(loop)
        must(["mknod", "-m", "600", str(SYS / "dev/mmca"), "b", str(os.major(st.st_rdev)), str(os.minor(st.st_rdev))])
    if marker:
        add_markers()
    os.symlink("/emu/devmem", SYS / "dev/mem")
    os.symlink("/emu/kmsg", SYS / "dev/kmsg")


def make_cards():
    """One card image per entry of cards.json ({name: {file on the card: file in the sys folder}}): exFAT, 16 MiB, on a loop device."""
    plan = json.loads((NBIN / "cards.json").read_text())
    for name, content in plan.items():
        img = W / ("card_%s.img" % name)
        with open(img, "wb") as f:
            f.truncate(16 * 1024 * 1024)
        if shutil.which("mkfs.exfat"):
            must(["mkfs.exfat", str(img)])
        else:
            img.write_bytes((NBIN / "blank_card.img").read_bytes())
        loop = must(["losetup", "-f", "--show", str(img)]).stdout.strip()
        CARDS[name] = loop
        if content:
            m = W / "cardmnt"
            m.mkdir(exist_ok=True)
            must(["mount", loop, str(m)])
            for fname, src in content.items():
                shutil.copy(NBIN / src, m / fname)
            sh(["sync"])
            must(["umount", str(m)])


def main(run_all):
    t0 = time.time()
    build_sysroot()
    must(["mount", "-t", "proc", "proc", str(SYS / "proc")])
    must(["mount", "-t", "tmpfs", "-o", "mode=0777", "none", str(SYS / "tmp_wbshd")])
    IMG.write_bytes(fat12.make())
    LOGIMG.write_bytes(fat12.make(size=2 * 1024 * 1024))
    mount_etc()
    for name, body in (("passwd", b"root:x:0:0:root:/root:/bin/sh\n"), ("hosts", b"127.0.0.1 localhost\n")):
        (SYS / "etc" / name).write_bytes(body)                              # a few of Sony's own files, as on the camera
    binfmt(True)
    tracer(True)
    make_cards()
    set_dev(None, True)
    print("inner: sandbox ready for %s %s; markers %s; %.0f s" % (BODY["model"], BODY["firmware"], MARKERS, time.time() - t0), flush=True)
    try:
        run_all()
    finally:
        kill_all()
        tracer(False)
        binfmt(False)
        umount_etc()
        for loop in CARDS.values():
            sh(["losetup", "-d", loop])
    print("inner: done (%d checks, %d failed) in %.0f s" % (len(results), results.count(False), time.time() - t0), flush=True)


TR = Path("/sys/kernel/tracing")
GROUP = "alemu_" + TAG
INST = TR / "instances" / GROUP
PROBES = [p.replace("alemu/", GROUP + "/") for p in (
          "p:alemu/aopen do_sys_openat2 dfd=%di:s32 path=+0(%si):ustring flags=+0(%dx):x64",
          "p:alemu/aunlink do_unlinkat dfd=%di:s32 path=+0(+0(%si)):string",
          "p:alemu/armdir do_rmdir dfd=%di:s32 path=+0(+0(%si)):string",
          "p:alemu/amkdir do_mkdirat dfd=%di:s32 path=+0(+0(%si)):string",
          "p:alemu/arename do_renameat2 from=+0(+0(%si)):string to=+0(+0(%cx)):string",
          "p:alemu/amount path_mount dev=+0(%di):string type=+0(%dx):string")]


GUEST = ("/bin/", "/sbin/", "/usr/bin/fserr.sh", "/usr/bin/im.elf", "/tmp_wbshd/")
HOST = ("/usr/sbin/", "/usr/bin/", "/usr/local/", "/snap/")


def ok(cond, text):
    results.append(bool(cond))
    print(("PASS  " if cond else "FAIL  ") + text, flush=True)
    return bool(cond)


def sh(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, **kw)


def must(cmd):
    r = sh(cmd)
    if r.returncode:
        raise SystemExit("STOP: %s: %s" % (" ".join(map(str, cmd)), (r.stderr or r.stdout).strip()))
    return r


def binfmt(on):
    if os.path.exists(BINFMT):
        Path(BINFMT).write_text("-1")
    if on:
        magic = b"\\x7fELF\\x02\\x01\\x01\\x00\\x00\\x00\\x00\\x00\\x00\\x00\\x00\\x00\\x02\\x00\\xb7\\x00"
        mask = b"\\xff\\xff\\xff\\xff\\xff\\xff\\xff\\x00\\xff\\xff\\xff\\xff\\xff\\xff\\xff\\xff\\xfe\\xff\\xff\\xff"
        with open("/proc/sys/fs/binfmt_misc/register", "wb") as f:
            f.write(b":al_emu_" + TAG.encode() + b":M::" + magic + b":" + mask + b":/usr/bin/qemu-aarch64:FP")


def tracer(on):
    if INST.exists():
        for ev in (GROUP, "sched/sched_process_exec", "sched/sched_process_fork"):
            try:
                (INST / "events" / ev / "enable").write_text("0")
            except OSError:
                pass
        os.rmdir(INST)
    for d in PROBES:                                                       # one write per line, unbuffered: a line for an event that is not there fails alone
        try:
            fd = os.open(TR / "kprobe_events", os.O_WRONLY | os.O_APPEND)
            os.write(fd, ("-:" + d.split()[0][2:] + chr(10)).encode())
        except OSError:
            pass
        finally:
            os.close(fd)
    if not on:
        return
    for d in PROBES:
        fd = os.open(TR / "kprobe_events", os.O_WRONLY | os.O_APPEND)
        try:
            os.write(fd, (d + chr(10)).encode())
        finally:
            os.close(fd)
    os.mkdir(INST)
    (INST / "buffer_size_kb").write_text("16384")
    (INST / "options/event-fork").write_text("1")
    for ev in (GROUP, "sched/sched_process_exec", "sched/sched_process_fork"):
        (INST / "events" / ev / "enable").write_text("1")
    (INST / "tracing_on").write_text("1")
    # The trace's filter takes the KERNEL's process numbers; WSL runs in a process namespace of its own, so this script's number as it
    # sees it is not the kernel's. Find the kernel's from one marked event, then filter on it (event-fork adds every child).
    mark = "/tmp/alemu_whoami_%d_%d" % (os.getpid(), int(time.time() * 1000))
    open(mark, "w").close()
    os.unlink(mark)
    gpid = None
    for ln in (INST / "trace").read_text(errors="replace").splitlines():
        if mark in ln:
            m = re.match(r"^\s*.+?-(\d+)\s+\[", ln)
            gpid = m.group(1) if m else None
            break
    if not gpid:
        raise SystemExit("STOP: the kernel trace did not show this script's own marked event")
    (INST / "set_event_pid").write_text(gpid)
    trace_clear()
    print("inner: kernel trace on, filtered on process %s (the kernel's number) and its children" % gpid, flush=True)


def trace_clear():
    with open(INST / "trace", "w"):
        pass


def guest_path(f):
    return f.startswith(GUEST) and not f.startswith(HOST)


def trace_events():
    """[(pid, program, event, fields)] of every program of the sandbox since the last clear. A process's program is the last file it
    executed (a forked child keeps its parent's until it executes one); the host's own tools and this script are left out."""
    prog, out = {}, []
    text = (INST / "trace").read_text(encoding="latin-1", errors="replace")
    for ln in text.splitlines():
        m = re.match(r"^\s*(.+?)-(\d+)\s+\[\d+\]\s+\S+\s+[\d.]+:\s+(\w+):\s+(.*)$", ln)
        if not m:
            continue
        pid, ev, rest = int(m.group(2)), m.group(3), m.group(4)
        if ev == "sched_process_fork":
            f = re.search(r"child_pid=(\d+)", rest)
            if f:
                prog[int(f.group(1))] = prog.get(pid, "host")
            continue
        if ev == "sched_process_exec":
            f = re.search(r"filename=(\S+)", rest)
            new = f.group(1) if f else "?"
            if guest_path(new) and prog.get(pid, "host") != "host" and guest_path(prog.get(pid, "")):
                out.append((pid, prog[pid], "exec", {"path": new}))
            prog[pid] = new if guest_path(new) else ("host" if not guest_path(prog.get(pid, "")) else new)
            continue
        p = prog.get(pid, "host")
        if not guest_path(p):
            continue
        fields = dict(re.findall(r'(\w+)=("[^"]*"|\S+)', rest))
        fields = {k: v.strip('"') for k, v in fields.items()}
        out.append((pid, p, ev[1:], fields))
    return out


def mount_etc(ro=False):
    opt = "sync,noatime,shortname=mixed,errors=remount-ro" + (",ro" if ro else "")
    must(["mount", "-t", "vfat", "-o", "loop," + opt, str(IMG), str(SYS / "tmp")])
    must(["mount", "--bind", str(SYS / "tmp"), str(SYS / "etc")])
    must(["mount", "--bind", str(SYS / "tmp"), str(SYS / "var")])
    must(["mount", "-t", "vfat", "-o", "loop,sync", str(LOGIMG), str(SYS / "log")])


def umount_etc():
    for m in ("log", "var", "etc", "tmp"):
        for _ in range(20):
            if sh(["umount", str(SYS / m)]).returncode == 0 or not os.path.ismount(SYS / m):
                break
            time.sleep(0.3)


def ns_pids():
    return [int(p) for p in os.listdir(SYS / "proc") if p.isdigit() and int(p) != 1]


def comm(pid):
    try:
        return (SYS / "proc" / str(pid) / "comm").read_text().strip()
    except OSError:
        return ""


def cmdline(pid):
    try:
        return (SYS / "proc" / str(pid) / "cmdline").read_bytes().replace(b"\0", b" ").decode("latin-1")
    except OSError:
        return ""


def kill_all():
    for _ in range(20):
        ps = ns_pids()
        if not ps:
            return
        for p in ps:
            try:
                os.kill(p, signal.SIGKILL)
            except OSError:
                pass
        try:
            while os.waitpid(-1, os.WNOHANG)[0] > 0:
                pass
        except ChildProcessError:
            pass
        time.sleep(0.2)


def add_markers():
    for m in MARKERS:
        p = SYS / m.lstrip("/")
        p.parent.mkdir(parents=True, exist_ok=True)
        if m.startswith("/dev/"):
            if not p.exists():
                must(["mknod", str(p), "c", "1", "3"])
        else:
            p.mkdir(exist_ok=True)


def bootin(dirs=("/tmp", "/log")):
    """fserr.sh for /tmp and then /log, as bootin.elf runs it at a snapshot start: with the partition's statvfs as arguments."""
    codes = []
    for d in dirs:
        st = os.statvfs(SYS / d.lstrip("/"))
        r = sh(["chroot", str(SYS), "/bin/sh", "/usr/bin/fserr.sh", d, str(st.f_bsize), str(st.f_blocks), str(st.f_bfree)], timeout=120)
        codes.append((r.returncode, r.stdout))
    return codes


def reap():
    """This script is process 1 of the sandbox: orphans (the gate is one, by design) are its to collect."""
    try:
        while os.waitpid(-1, os.WNOHANG)[0] > 0:
            pass
    except ChildProcessError:
        pass


def state(pid):
    try:
        return (SYS / "proc" / str(pid) / "stat").read_text().rsplit(")", 1)[1].split()[0]
    except (OSError, IndexError):
        return "?"


def kit_step(lib, claim=True):
    """A kit library as the camera loads it, here into busybox (the camera loads it into im.elf). A claim is made first unless told
    not to: on a camera the hook has run at boot, so a kit step never starts a gate."""
    if claim and not (SYS / "tmp_wbshd/al.claim").exists():
        (SYS / "tmp_wbshd/al.claim").write_bytes(b"")
    shutil.copy(KIT / lib, SYS / "jiritsu/libJit.so")
    res = SYS / "tmp_wbshd/readcheck_result.txt"
    if res.exists():
        res.unlink()
    sh(["chroot", str(SYS), "/bin/busybox", "env", "LD_PRELOAD=/jiritsu/libJit.so", "/bin/busybox", "true"], timeout=120)
    text = res.read_text(encoding="latin-1") if res.exists() else ""
    if res.exists():
        res.unlink()
    return text


def whole(t):
    last = t.rstrip("\n").split("\n")[-1] if t else ""
    lead = "== done, bytes written before this line: "
    return t.startswith("readcheck 1 level 1\neuid ") and last.startswith(lead) and int(last[len(lead):]) == len(t) - len(last) - 1 + len(lead)


def image_now():
    """The volume's bytes as they are on it now (the mount is sync), and their check."""
    sh(["sync"])
    b = IMG.read_bytes()
    return b, fat12.check(b)


COUNTERS = {"try.1", "try.2", "nocard"}                                    # the gate's counter files (relative to its counter folder)


def traces():
    return trace_events()
