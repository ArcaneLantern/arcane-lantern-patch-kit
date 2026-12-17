# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

"""Build and check the start-up loader's camera-side files for one camera body. NOTHING HERE IS SENT TO A CAMERA.

  python -B loader/build.py ILCE-7M4/6.02 [--out <folder>] [--firmware <the extracted update>] [--expect]

It makes, in the folder (default loader/out/<MODEL>/<FW>):
  algate                     the installed gate (static): reads ALANTERN.BIN at power-on and applies it
  algate_ram                 the RAM-only gate: the same core, for a try over USB; nothing of it is ever on flash
  alhook.so                  the start-up hook; alhook_broken.so is a test build for the emulation only
  libJit_alput1/2.so         send the installed gate in two parts (a kit library holds at most 65,520 bytes)
  libJit_alput1/2_ram.so     the same for the RAM-only gate
  libJit_alinst.so           install; libJit_aluninst.so uninstall; libJit_alstat.so status (read only)
  libJit_alstart.so          starts the RAM-only gate
  libJit_alprobe.so          a read-only probe of the card nodes and the free space of /etc
  pins.json                  the size, SHA-256, system calls and paths of every file

NO KEY IS BUILT IN. The starter, the install library and the status library each carry an EMPTY key field; the app (or
tools/alb.py setkey) writes the user's own public card key into it before the library is sent. So a build is the same bytes for
everyone.

NO CAMERA'S FACTS ARE BUILT INTO THE INSTALLED ROUTE (version 1.9). The install library carries an EMPTY process-id field, which
the app (or tools/alb.py setpid) fills with the camera application's process id from that camera's own RAM-only try; the library
reads the card driver's nodes from the camera's /dev, and writes both as /etc/alboot/facts, which the installed gate reads. So every
body gets the whole route, the installed gate and the hook included, whether or not a camera of it has been read.

Every check stops the build:
  - each file's system calls are read back from its built code, and must be exactly the list here;
  - each path a file holds must be in its list here;
  - the gates are plain static programs; the hook and the libraries need no library, import nothing, have one constructor;
    the hook fits one 16 KB cluster, a library the kit's 65,520 bytes;
  - /dev/mem is named once, in a gate, and by no library outside the gate half it carries; no file holds execve but the
    hook and the starter;
  - the coprocessor writer's windows are the policy's, whole 64-byte lines, and none meets an area the camera saves;
  - what the catalogue says each core interface lends a card's modules (catalogue/platform/core_api.json) is what core/policy.h
    lends;
  - the body's facts (catalogue/cameras/<MODEL>/<FW>/platform.json, made by catalogue/platform/recipe.py) are sound, and agree
    with the camera's own files when --firmware names the extracted update. The sources hold no body number: build.py writes them
    into gen/body.h, which every source that needs one includes.
--expect compares what was built with bodies/<MODEL>/<FW>/expected_<version>_<first 8 of the build id>.json: a build must give
the same bytes on every machine.

Needs: Python 3.11 or later with capstone; zig cc from the ziglang package (requirements-build.txt). When ziglang is in
another Python, name that Python in the environment variable AL_ZIG_PYTHON.
"""
import hashlib
import json
import os
import re
import struct
import subprocess
import sys
import tomllib
from pathlib import Path

import capstone

HERE = Path(__file__).resolve().parent
CORE = HERE / "core"
CATALOGUE = HERE.parent / "catalogue"
sys.path.insert(0, str(HERE / "tools"))
import alb  # noqa: E402

TOOL_BUILD = "ed07b5df24bdba46f9399d3d72281f4a"       # this build script's own id: pins.json names it
CORE_BUILD = json.loads((HERE / "core_build.json").read_text(encoding="utf8"))
BUILD, VERSION, BUILD_ID, CORE_API = CORE_BUILD["build"], CORE_BUILD["version"], CORE_BUILD["build_id"], CORE_BUILD["core_api"]
POLICY = "policy.h"                                    # generic: the body's numbers come from the generated body.h
LIB_MAX = 65520                                        # one kit library
CLUSTER = 16384                                        # /etc's cluster: the hook must fit one, so a cut write cannot leave a short file
MONEXEC_LEN = 64
ZIG = [os.environ.get("AL_ZIG_PYTHON", sys.executable), "-m", "ziglang", "cc"]

BASE = ["-target", "aarch64-linux-gnu", "-std=gnu11", "-O1", "-Wall", "-Wextra", "-Werror", "-nostdlib", "-ffreestanding",
        "-fno-stack-protector", "-fno-builtin", "-fno-asynchronous-unwind-tables", "-g0", "-s", "-Qn", "-Wl,-z,max-page-size=4096"]
IDS = ['-DAL_BUILD="%s"' % BUILD, '-DAL_VERSION="%s"' % VERSION, '-DAL_BUILD_ID="%s"' % BUILD_ID]
NO_O1 = [f for f in BASE if f != "-O1"]
GATE_FLAGS = NO_O1 + ["-Os", "-static", "-fno-pic", "-no-pie", "-Wl,-e,_start", "-Wl,--build-id=none", "-Wl,--gc-sections", "-ffunction-sections",
                      "-fdata-sections"] + IDS + ["-DAL_CORE_API=%d" % CORE_API]
LIB_FLAGS = NO_O1 + ["-Os", "-fPIC", "-shared", "-Wl,--no-undefined", "-Wl,-z,now", "-Wl,-soname,libJit.so", "-Wl,--build-id=none",
                     "-fvisibility=hidden"] + IDS
HOOK_FLAGS = BASE + IDS + ["-fPIC", "-shared", "-Wl,--no-undefined", "-Wl,-z,now", "-Wl,-soname,alhook.so"]
GATE_SRC = ["algate.c", "alb.c", "ed25519.c", "fatro.c", "appmem.c", "interp.c"]
SOURCES = GATE_SRC + ["cpw.S", "inject_stub.S", "alhook.c", "al_install.c", "al_start.c", "al_probe.c", POLICY, "al_sys.h", "alb.h",
                      "alb_format.h", "appmem.h", "interp.h", "fatro.h", "ed25519.h", "al_sha256.h", "al_types.h"]

NAMES = {24: "dup3", 34: "mkdirat", 35: "unlinkat", 38: "renameat", 43: "statfs", 46: "ftruncate", 48: "faccessat", 49: "chdir", 56: "openat",
         57: "close", 61: "getdents64", 62: "lseek", 63: "read", 64: "write", 67: "pread64", 68: "pwrite64", 78: "readlinkat", 79: "newfstatat",
         80: "fstat", 82: "fsync", 93: "exit", 94: "exit_group", 101: "nanosleep", 103: "setitimer", 113: "clock_gettime",
         119: "sched_setscheduler", 120: "sched_getscheduler", 134: "rt_sigaction", 135: "rt_sigprocmask", 157: "setsid", 172: "getpid",
         173: "getppid", 175: "geteuid", 215: "munmap", 220: "clone", 221: "execve", 222: "mmap", 260: "wait4"}

# ---------------------------------------------------------------- what each file may call and name
GATE_CALLS = {"openat", "close", "read", "write", "getdents64", "newfstatat", "fstat", "unlinkat", "renameat", "chdir", "lseek", "pread64",
              "pwrite64", "mmap", "munmap", "nanosleep", "setitimer", "clock_gettime", "setsid", "rt_sigaction", "rt_sigprocmask",
              "sched_getscheduler", "sched_setscheduler", "geteuid", "getpid", "getppid", "exit_group"}
GATE_PATHS = {"/tmp_wbshd/al.lock", "/tmp_wbshd/al.pass", "/proc/uptime", "/proc/mounts", "/proc", "/proc/", "/proc/udm/upm_bootmode", "/maps", "/cmdline", "/stat",
              "/version.txt", "/dev", "/dev/", "/proc/self/fd", "/libMWF.so", "/im.elf", "/etc", "/dev/mem", "/libsencore.so",
              "/sys/kernel/debug/suspend_stats", "/dev/kmsg"}        # the last two: the signs of a sleep (version 1.7), read only
APP_FILES = ("comm", "maps", "mem", "cmdline")         # what a gate opens of the camera application, under /proc/<its id>/
FLASH_PATHS = {"/tmp_wbshd/al_report.txt", "/tmp_wbshd/al_report.tmp", "/etc/alboot", "/etc/alboot/ctr", "/etc/alboot/algate", "/etc/alboot/owner.pub",
               "/etc/alboot/alhook.so", "/etc/ld.so.preload", "/etc/alboot/facts"}
RAM_PATHS = {"/tmp_wbshd/readcheck_result.txt", "/tmp_wbshd/al_result.tmp", "/tmp_wbshd/alboot", "/tmp_wbshd/alboot/ctr", "/tmp_wbshd/alboot/algate",
             "/tmp_wbshd/alboot/owner.pub", "/tmp_wbshd/alboot/alhook.so", "/etc/ld.so.preload", "/tmp_wbshd/al_ram.lock", "/etc/alboot/algate",
             "/tmp_wbshd/alboot/app.pid", "/etc/alboot", "/tmp_wbshd", "/tmp_wbshd/al_report.txt", "/tmp_wbshd/al_ram_report.txt",
             "/tmp_wbshd/al_ram_report.tmp"} | {"/" + n for n in APP_FILES}   # the application's id is handed over
HOOK = {"calls": {"openat", "close", "read", "write", "unlinkat", "dup3", "setsid", "sched_setscheduler", "clone", "execve", "wait4", "exit_group"},
        "paths": {"/tmp_wbshd/al.claim", "/tmp_wbshd/al.gate", "/tmp_wbshd/al.log", "/etc/alboot/algate", "/dev/null"}}
PROBE = {"calls": {"openat", "close", "read", "write", "getdents64", "newfstatat", "readlinkat", "lseek", "statfs", "geteuid"},
         "paths": {"/tmp_wbshd/readcheck_result.txt", "/proc/uptime", "/dev", "/sys/class/block", "/sys/class/mmc_host", "/sys/class/nvme",
                   "/sys/bus/platform/drivers", "/proc/partitions", "/proc/devices", "/proc/mounts", "/etc", "/tmp_wbshd"}}
INSTALL = {"calls": {"openat", "close", "read", "write", "mkdirat", "unlinkat", "renameat", "fsync", "faccessat", "statfs", "geteuid", "getdents64",
                     "newfstatat"},
           "paths": {"/tmp_wbshd/readcheck_result.txt", "/tmp_wbshd/al.claim", "/tmp_wbshd/al.lock", "/etc/alboot", "/etc/alboot/ctr",
                     "/etc/alboot/facts", "/etc/alboot/facts.new", "/proc/", "/comm", "/stat", "/dev", "/dev/",
                     "/etc/alboot/algate", "/etc/alboot/algate.new", "/etc/alboot/owner.pub", "/etc/alboot/owner.pub.new", "/etc/alboot/alhook.so",
                     "/etc/alboot/alhook.so.new", "/etc/ld.so.preload", "/etc/ld.so.preload.new", "/version.txt", "/etc",
                     "/tmp_wbshd/alstage", "/tmp_wbshd/alstage/algate", "/tmp_wbshd/al_ram.lock"}}
UNINSTALL = {"calls": {"openat", "close", "write", "unlinkat", "faccessat", "geteuid"},
             "paths": {"/tmp_wbshd/readcheck_result.txt", "/etc/alboot", "/etc/alboot/ctr", "/etc/alboot/ctr/try.1", "/etc/alboot/ctr/try.2",
                       "/etc/alboot/ctr/nocard", "/etc/alboot/algate", "/etc/alboot/algate.new", "/etc/alboot/owner.pub",
                       "/etc/alboot/owner.pub.new", "/etc/alboot/alhook.so", "/etc/alboot/alhook.so.new", "/etc/ld.so.preload",
                       "/etc/ld.so.preload.new", "/etc/alboot/facts", "/etc/alboot/facts.new"}}
STATUS = {"calls": {"openat", "close", "read", "write", "getdents64", "faccessat", "statfs", "geteuid"},
          "paths": {"/tmp_wbshd/readcheck_result.txt", "/tmp_wbshd/al.claim", "/tmp_wbshd/al.lock", "/tmp_wbshd/al_report.txt", "/tmp_wbshd/al.log",
                    "/etc/alboot", "/etc/alboot/ctr", "/etc/alboot/algate", "/etc/alboot/owner.pub", "/etc/alboot/alhook.so", "/etc/ld.so.preload",
                    "/etc", "/proc", "/proc/", "/maps", "/comm", "/tmp_wbshd/al_ram.lock", "/tmp_wbshd/al_ram_report.txt", "/etc/alboot/facts"}}
PUT = {"calls": {"openat", "close", "read", "write", "mkdirat", "renameat", "unlinkat", "geteuid"},
       "paths": {"/tmp_wbshd/readcheck_result.txt", "/tmp_wbshd/alstage", "/tmp_wbshd/alstage/algate", "/tmp_wbshd/alstage/algate.p1"}}
STARTER = {"calls": {"openat", "close", "read", "write", "mkdirat", "unlinkat", "lseek", "geteuid", "getpid", "clone", "execve", "exit"},
           "paths": {"/tmp_wbshd/readcheck_result.txt", "/tmp_wbshd/alboot", "/tmp_wbshd/alboot/ctr", "/tmp_wbshd/alboot/owner.pub",
                     "/tmp_wbshd/alboot/gate.pid", "/tmp_wbshd/alboot/app.pid", "/tmp_wbshd/al_ram.gate", "/tmp_wbshd/al_ram.lock",
                     "/proc/self/stat", "/proc/", "/comm", "/tmp_wbshd/alstage", "/tmp_wbshd/alstage/algate"}}


def stop(text):
    raise SystemExit("STOP: " + text)


def cc(args, out, cwd=CORE):
    r = subprocess.run(ZIG + args + ["-o", str(out)], capture_output=True, text=True, cwd=str(cwd))
    if r.returncode:
        stop("the compiler failed for %s:\n%s" % (out.name, r.stderr[-5000:]))
    return out.read_bytes()


def hexrows(b):
    return "\n".join("    " + ", ".join("0x%02x" % x for x in b[i:i + 24]) + "," for i in range(0, len(b), 24))


def c_bytes(b):
    return ", ".join("0x%02x" % x for x in b)


def write(path, text):
    path.write_text(text, encoding="utf8", newline="\n")


# ---------------------------------------------------------------- reading a built file back
def elf(b):
    """The few facts needed of an AArch64 little-endian ELF: type, program headers, dynamic entries."""
    assert b[:4] == b"\x7fELF" and b[4] == 2 and b[5] == 1, "not a 64-bit little-endian ELF"
    e_type, e_machine = struct.unpack_from("<HH", b, 16)
    assert e_machine == 183, "not AArch64"
    e_phoff, = struct.unpack_from("<Q", b, 32)
    e_phentsize, e_phnum = struct.unpack_from("<HH", b, 54)
    ph = []
    for i in range(e_phnum):
        p_type, p_flags, p_offset, p_vaddr, _, p_filesz, p_memsz, _ = struct.unpack_from("<IIQQQQQQ", b, e_phoff + i * e_phentsize)
        ph.append({"type": p_type, "flags": p_flags, "off": p_offset, "va": p_vaddr, "size": p_filesz, "mem": p_memsz})
    dyn = {}
    for p in ph:
        if p["type"] == 2:
            for o in range(p["off"], p["off"] + p["size"], 16):
                tag, val = struct.unpack_from("<QQ", b, o)
                if tag == 0:
                    break
                dyn.setdefault(tag, []).append(val)
    return {"type": e_type, "ph": ph, "dyn": dyn}


def undefined_symbols(b):
    """Names the file expects another file to supply: dynamic symbols that have a name and no section."""
    e_shoff, = struct.unpack_from("<Q", b, 40)
    e_shentsize, e_shnum = struct.unpack_from("<HH", b, 58)
    sections = [struct.unpack_from("<IIQQQQIIQQ", b, e_shoff + i * e_shentsize) for i in range(e_shnum)]
    out = []
    for _, sh_type, _, _, sh_offset, sh_size, sh_link, _, _, sh_entsize in sections:
        if sh_type != 11:
            continue
        assert sh_entsize == 24 and sh_link < e_shnum, "an odd dynamic symbol table"
        strtab = sections[sh_link][4]
        for o in range(sh_offset + 24, sh_offset + sh_size, 24):
            st_name, _, _, st_shndx = struct.unpack_from("<IBBH", b, o)
            if st_shndx == 0 and st_name:
                out.append(b[strtab + st_name:b.index(bytes(1), strtab + st_name)].decode())
    return out


def syscalls(b, e):
    """Every `svc` of the executable parts, with the number put in x8 before it. A number that cannot be read back is an error."""
    md = capstone.Cs(capstone.CS_ARCH_ARM64, capstone.CS_MODE_ARM)
    found, bad = set(), []
    for p in e["ph"]:
        if p["type"] != 1 or not p["flags"] & 1:
            continue
        code = b[p["off"]:p["off"] + p["size"]]
        ins = []
        for o in range(0, len(code) - 3, 4):
            got = list(md.disasm(code[o:o + 4], p["va"] + o))
            ins.append((p["va"] + o, got[0].mnemonic, got[0].op_str) if got else (p["va"] + o, "?", ""))
        for i, (a, m, _) in enumerate(ins):
            if m != "svc":
                continue
            n = None
            for _, m2, ops2 in reversed(ins[max(0, i - 40):i]):
                t = re.match(r"^[wx]8, (.*)$", ops2)
                if t and m2 in ("mov", "movz", "orr"):
                    v = re.match(r"^#(0x[0-9a-f]+|\d+)$", t.group(1))
                    n = int(v.group(1), 0) if v else None
                    break
                if t or m2 in ("svc", "ret", "?"):
                    break
            if n is None:
                bad.append("%#x" % a)
            else:
                found.add(n)
    return found, bad


def paths_anywhere(b):
    """The hook's rule: anything in the file that looks like a path."""
    return {s.decode() for s in re.findall(rb"/[A-Za-z0-9_./-]{2,}", b)}


def paths_in_texts(b):
    """Every path named in the file's texts: the runs of at least four printable characters that end in a zero byte."""
    out = set()
    for text in re.findall(rb"[ -~]{4,}(?=\x00)", b):
        out.update(m.decode() for m in re.findall(rb"/[A-Za-z0-9_][A-Za-z0-9_./-]+", text))
    return out


def calls_of(name, b, e, want):
    nums, bad = syscalls(b, e)
    assert not bad, "%s: the system-call number could not be read back at %s" % (name, ", ".join(bad))
    unknown = sorted(n for n in nums if n not in NAMES)
    assert not unknown, "%s: system calls with no name here: %s" % (name, unknown)
    calls = {NAMES[n] for n in nums}
    assert calls == want, "%s: system calls differ from the list: extra %s, missing %s" % (name, sorted(calls - want), sorted(want - calls))
    return calls


def check(name, b, kind, want, inside=b""):
    """A gate ("gate") or a kit library ("lib"). `inside`: a part checked on its own (a gate half), whose texts are not this file's."""
    e = elf(b)
    calls = calls_of(name, b, e, want["calls"])
    assert not inside or b.count(inside) == 1, "%s: the part it carries is not in it exactly once" % name
    found = paths_in_texts(b.replace(inside, b"") if inside else b)
    extra = found - want["paths"]
    assert not extra, "%s holds paths that are not in the list: %s" % (name, sorted(extra))
    types = {p["type"] for p in e["ph"]}
    if kind == "gate":
        assert e["type"] == 2 and 3 not in types and 2 not in types, "%s is not a plain static program" % name
    else:
        d = e["dyn"]
        und = undefined_symbols(b)
        assert e["type"] == 3 and 1 not in d and not und, "%s needs a library or imports %s" % (name, und)
        assert d.get(27, [0])[0] == 8 and 28 not in d and 26 not in d, "%s: not exactly one constructor" % name
        assert len(b) <= LIB_MAX, "%s is %d bytes: over the %d a kit library may be" % (name, len(b), LIB_MAX)
    return {"size": len(b), "sha256": hashlib.sha256(b).hexdigest(), "system_calls": sorted(calls), "paths": sorted(found)}


def check_hook(name, b):
    e = elf(b)
    calls = calls_of(name, b, e, HOOK["calls"])
    extra = paths_anywhere(b) - HOOK["paths"]
    assert not extra, "%s holds paths that are not in the list: %s" % (name, sorted(extra))
    d = e["dyn"]
    und = undefined_symbols(b)
    assert e["type"] == 3 and 1 not in d and not und, "%s needs a library or imports %s" % (name, und)
    assert d.get(27, [0])[0] == 8 and 28 not in d and 26 not in d, "%s: not exactly one constructor, or it has a destructor" % name
    assert len(b) <= CLUSTER, "%s is %d bytes: over one %d-byte cluster" % (name, len(b), CLUSTER)
    return {"size": len(b), "sha256": hashlib.sha256(b).hexdigest(), "system_calls": sorted(calls), "paths": sorted(paths_anywhere(b))}


def section(obj, name):
    shoff, = struct.unpack_from("<Q", obj, 0x28)
    shentsize, shnum, shstrndx = struct.unpack_from("<HHH", obj, 0x3A)
    sh = [struct.unpack_from("<IIQQQQIIQQ", obj, shoff + i * shentsize) for i in range(shnum)]
    strs = sh[shstrndx]
    names = {obj[strs[4] + s[0]:obj.index(b"\0", strs[4] + s[0])].decode(): s for s in sh}
    return names, (obj[names[name][4]:names[name][4] + names[name][5]] if name in names else None)


def assemble(src, out, gen):
    r = subprocess.run(ZIG + ["-target", "aarch64-linux-gnu", "-I", str(gen), "-c", str(CORE / src), "-o", str(out)], capture_output=True, text=True)
    if r.returncode:
        stop("%s does not assemble:\n%s" % (src, r.stderr[-3000:]))
    names, text = section(out.read_bytes(), ".text")
    assert ".rela.text" not in names, "%s carries a relocation: its bytes are not position-exact" % src
    return text


# ---------------------------------------------------------------- the body's facts
def h(v):
    return int(v, 16)


def load_body(model, fw):
    """One body's facts, from the catalogue: platform.json (the platform recipe's facts and the hand-kept inputs) and firmware.toml
    (where each of the camera's files is in the extracted update)."""
    vd = CATALOGUE / "cameras" / model / fw
    if not (vd / "platform.json").is_file():
        stop("no loader facts for %s %s (catalogue/cameras/%s/%s/platform.json): catalogue/platform/recipe.py makes them" % (model, fw, model, fw))
    plat = json.loads((vd / "platform.json").read_text(encoding="utf8"))
    with open(vd / "firmware.toml", "rb") as f:
        fwt = tomllib.load(f)
    assert (plat["model"], plat["firmware"], plat["platform"]) == (model, fw, "loader")
    inp, facts = plat["inputs"], plat["facts"]
    # Not read for this body (null): the writer gets no window and an empty read range, pool and av-cam window, so every look, check
    # and write of the coprocessor is refused before anything is asked of the camera's memory manager (core/algate.c cp_rd, cp_wr,
    # av_rd; the policy refuses a bundle with a coprocessor write). The card builder makes no coprocessor record for such a body.
    cp = dict(inp["coprocessor"]) if inp["coprocessor"] is not None else {
        "known": False, "read": ["0x0", "0x0"], "pool": ["0x0", "0x0"], "avcam": {"phys": "0x0", "read": ["0x0", "0x0"]}, "windows": [],
        "saved_areas": [], "dmm_object": {"key": "0x0", "size": "0x0", "parent": "0x0", "flag": "0x0"}}
    cp.setdefault("known", True)
    cp["functions"] = facts["coprocessor"]["functions"]
    cp["appfw_exec_tail"] = facts["appfw"]["exec_tail"]
    return {"model": model, "firmware": fw, "version_txt": plat["version_txt"], "extracted_as": fwt["extracted_as"],
            "files": {n: {"update_path": fwt["files"][n]["update_path"], "sha256": sha} for n, sha in plat["files"].items()},
            "inject": facts["inject"], "coprocessor": cp, "app": {"pid": inp.get("app", {}).get("pid")}, "appfw": {"code": facts["appfw"]["code"]},
            "card_driver_markers": inp.get("card_driver_markers", {}).get("paths", [])}


def body_windows(body):
    return [(h(w["lo"]), h(w["hi"])) for w in body["coprocessor"]["windows"]]


def body_header(body):
    """gen/body.h: every number of this body that the sources use. Plain #defines, so the two assembly files can include it too."""
    inj, cp = body["inject"], body["coprocessor"]
    wins = body_windows(body)
    n = lambda v: "AL_N(%s)" % v                                       # noqa: E731  (a number: ULL in C, bare in assembly)
    rows = [
        ("AL_BODY_MODEL", '"%s"' % body["model"], "the camera's model name, as a bundle's target names it"),
        ("AL_BODY_FIRMWARE", '"%s"' % body["version_txt"], "the text of /version.txt"),
        ("AL_BODY_FIRMWARE_LEN", "%d" % len(body["version_txt"]), ""),
        ("AL_BODY_FW", '"%s"' % body["firmware"], "the firmware as people say it"),
        ("AL_STUB_AT", n(inj["stub_at"]), "im.elf: the stub, in the zero bytes after its code"),
        ("AL_STUB_AT_S", '"%s"' % inj["stub_at"], ""),
        ("AL_STATUS_AT", n(inj["status_at"]), "im.elf: the status block, after the end of its data"),
        ("AL_MWF_MONEXEC", n(inj["monexec_at"]), "libMWF.so: the camera's own caller"),
        ("AL_MWF_FP", n(inj["got_fp"]["value"]), "libMWF.so: its function pointer"),
        ("AL_MWF_ARG", n(inj["got_arg"]["value"]), "and its argument"),
        ("AL_MWF_GOT_FP", n(inj["got_fp"]["word"]), "libMWF.so: the two address words the caller loads them through"),
        ("AL_MWF_GOT_ARG", n(inj["got_arg"]["word"]), ""),
        ("AL_SEN_ALLOC", n(cp["functions"]["dmm_alloc"]["offset"]), "libsencore.so: " + cp["functions"]["dmm_alloc"]["symbol"]),
        ("AL_SEN_FREE", n(cp["functions"]["dmm_free"]["offset"]), "libsencore.so: " + cp["functions"]["dmm_free"]["symbol"]),
        ("AL_SEN_XFER", n(cp["functions"]["sen_dma_transfer"]["offset"]), "libsencore.so: " + cp["functions"]["sen_dma_transfer"]["symbol"]),
        ("POLICY_APPFW_CODE_LO", n(body["appfw"]["code"][0]), "appFw.so: its program code, first byte"),
        ("POLICY_APPFW_CODE_HI", n(body["appfw"]["code"][1]), "and the end of it"),
        ("AL_APPFW_TAIL_LO", n(cp["appfw_exec_tail"]["from"]), "appFw.so: the zero bytes after its code"),
        ("AL_APPFW_TAIL_HI", n(cp["appfw_exec_tail"]["to"]), ""),
        ("AL_CP_READ_LO", n(cp["read"][0]), "coprocessor RAM that may be read"),
        ("AL_CP_READ_HI", n(cp["read"][1]), ""),
        ("AL_DMM_POOL_LO", n(cp["pool"][0]), "the memory manager's pool: the transfer buffer must lie in it"),
        ("AL_DMM_POOL_HI", n(cp["pool"][1]), ""),
        ("AL_AVCAM_PHYS", n(cp["avcam"]["phys"]), "the av-cam image, read only"),
        ("AL_AVCAM_READ_LO", n(cp["avcam"]["read"][0]), ""),
        ("AL_AVCAM_READ_HI", n(cp["avcam"]["read"][1]), ""),
        ("AL_DMM_OBJ_KEY", cp["dmm_object"]["key"], "one record of the memory manager's unit table"),
        ("AL_DMM_OBJ_SIZE", cp["dmm_object"]["size"], ""),
        ("AL_DMM_OBJ_PARENT", cp["dmm_object"]["parent"], ""),
        ("AL_DMM_OBJ_FLAG", "%d" % h(cp["dmm_object"]["flag"]), ""),
        ("AL_CPW_N_WINDOWS", "%d" % len(wins), "coprocessor RAM that may be written: [lo, hi) of whole 64-byte lines"),
        ("AL_CPW_WINDOWS_ASM", ", ".join("0x%x, 0x%x" % w for w in wins), ""),
        ("AL_CPW_WINDOW_TABLE", ", ".join("{ ALB_SPACE_CP, 0x%xULL, 0x%xULL }" % (lo, hi - lo) for lo, hi in wins), ""),
    ]
    text = ("/* GENERATED by build.py from the facts of %s %s (catalogue/cameras/%s/%s/platform.json). Every number of this body that the\n"
            " * loader's sources use; the sources themselves name no camera. Do not edit. */\n" % (body["model"], body["firmware"], body["model"], body["firmware"])
            + "#ifndef AL_BODY_H\n#define AL_BODY_H\n#ifdef __ASSEMBLER__\n#define AL_N(x) x\n#else\n#define AL_N(x) x##ULL\n#endif\n")
    if body["app"]["pid"] is not None:                                 # a fact read on a camera of this body; the installed gate needs it
        rows[4:4] = [("AL_APP_PID", "%d" % body["app"]["pid"], "the camera application (im.elf)"), ("AL_APP_PID_S", '"%d"' % body["app"]["pid"], "")]
    for name, value, note in rows:
        text += "#define %s %s%s\n" % (name, value, "    /* %s */" % note if note else "")
    for w in body["coprocessor"]["windows"]:
        text += "/* window %s-%s: %s */\n" % (w["lo"], w["hi"], w["for"])
    return text + "#endif\n"


def check_body(body, firmware):
    """The facts are sound; and, with the extracted update at hand, they are the camera's own files'."""
    inj, cp = body["inject"], body["coprocessor"]
    assert inj["im_elf_type"] == 2 and len(bytes.fromhex(inj["monexec_bytes"])) == MONEXEC_LEN
    assert h(inj["exec_tail_from"]) <= h(inj["stub_at"]) and h(inj["rw_tail_from"]) <= h(inj["status_at"]) and h(inj["status_at"]) + 32 <= h(inj["status_tail_to"])
    assert cp["appfw_exec_tail"]["all_zero"] and cp["appfw_exec_tail"]["memsz_equals_filesz"]
    assert body["app"]["pid"] is None or 1 < body["app"]["pid"] < 32768, "the camera application's process id"
    assert h(body["appfw"]["code"][0]) < h(body["appfw"]["code"][1]) <= h(cp["appfw_exec_tail"]["from"])
    if cp["known"]:
        assert h(cp["read"][0]) < h(cp["read"][1]) and h(cp["pool"][0]) < h(cp["pool"][1]) and h(cp["avcam"]["read"][0]) < h(cp["avcam"]["read"][1])
    else:
        assert not cp["windows"] and all(h(v) == 0 for v in cp["read"] + cp["pool"] + cp["avcam"]["read"] + [cp["avcam"]["phys"]]), \
            "a body whose coprocessor facts are not read has no window and empty ranges"
    assert len(cp["windows"]) <= 16, "the writer holds at most 16 windows"
    if not firmware:
        return "the body's facts for soundness only (no --firmware: the camera's own files were not re-read)"
    got = {}
    for name, f in body["files"].items():
        p = Path(firmware) / f["update_path"]
        if not p.is_file():
            stop("%s not found at %s" % (name, p))
        got[name] = p.read_bytes()
        assert hashlib.sha256(got[name]).hexdigest() == f["sha256"], "%s at %s is not the file the catalogue names" % (name, p)
    mwf, sen, app, im = got["libMWF.so"], got["libsencore.so"], got["appFw.so"], got["im.elf"]
    at = h(inj["monexec_at"])
    assert mwf[at:at + MONEXEC_LEN] == bytes.fromhex(inj["monexec_bytes"]), "libMWF.so: the caller's bytes are not the ones platform.json holds"
    for k, f in cp["functions"].items():
        assert sen[h(f["offset"]):h(f["offset"]) + 32] == bytes.fromhex(f["first32"]), "libsencore.so: %s does not start as platform.json says" % k
    # appFw.so: the range of its program code (sections marked executable) is the one the policy holds; its tail is zero
    shoff, = struct.unpack_from("<Q", app, 0x28)
    shentsize, shnum = struct.unpack_from("<HH", app, 0x3A)
    lo, hi = None, 0
    for k in range(shnum):
        _, _, flags, addr, _, size = struct.unpack_from("<IIQQQQ", app, shoff + k * shentsize)
        if flags & 4 and size:
            lo, hi = addr if lo is None else min(lo, addr), max(hi, addr + size)
    assert (lo, hi) == (h(body["appfw"]["code"][0]), h(body["appfw"]["code"][1])), "platform.json's code range of appFw.so is not the file's (0x%x to 0x%x)" % (lo, hi)
    t0, t1 = h(cp["appfw_exec_tail"]["from"]), h(cp["appfw_exec_tail"]["to"])
    assert not any(app[t0:t1]), "appFw.so: the tail after its code is not all zero"
    # im.elf: a fixed-address program. The stub goes in the zero bytes the file holds after its code; the status block goes after
    # the end of its data, in the rest of that page, which the kernel zeroes.
    e = elf(im)
    assert e["type"] == 2, "im.elf is not a fixed-address program"
    loads = [p for p in e["ph"] if p["type"] == 1]
    code = [p for p in loads if p["flags"] & 1]
    data = [p for p in loads if p["flags"] & 2]
    assert len(code) == 1 and len(data) == 1, "im.elf: not one code part and one data part"
    c, d = code[0], data[0]
    s0, s1 = h(inj["stub_at"]), h(inj["stub_tail_to"])
    assert c["va"] + c["size"] == h(inj["exec_tail_from"]) and c["va"] + c["size"] <= s0 < s1, "im.elf: its code does not end where platform.json says"
    off = c["off"] + (s0 - c["va"])
    assert not any(im[off:off + (s1 - s0)]), "im.elf: 0x%x to 0x%x is not zero in the file" % (s0, s1)
    t0 = h(inj["status_at"])
    assert d["va"] + d["mem"] == h(inj["rw_tail_from"]) and d["va"] + d["mem"] <= t0, "im.elf: its data does not end where platform.json says"
    assert t0 + 32 <= (d["va"] + d["mem"] + 0xFFF) // 0x1000 * 0x1000 == h(inj["status_tail_to"]), "im.elf: the status block is not in the page after its data"
    assert c["off"] + (s1 - c["va"]) == d["off"], "im.elf: the zero bytes after its code do not end where its data begins in the file"
    return "the body's facts against the camera's own files"


# ---------------------------------------------------------------- the two pieces of position-exact code
def build_writer(out, gen, body):
    cp = body["coprocessor"]
    n_win = len(cp["windows"])
    text = assemble("cpw.S", out / "cpw.o", gen)
    assert len(text) % 8 == 0 and len(text) <= 0x1000, "the writer is %d bytes: not 8-aligned or over 4 KiB" % len(text)
    lits = struct.unpack_from("<%dQ" % (2 * n_win + 8), text, len(text) - 8 * (2 * n_win + 8))
    wins = [(lits[2 * i], lits[2 * i + 1]) for i in range(n_win)]
    cp_lo, cp_hi, pool_lo, pool_hi = h(cp["read"][0]), h(cp["read"][1]), h(cp["pool"][0]), h(cp["pool"][1])
    assert lits[2 * n_win:] == (cp_lo, cp_hi, pool_lo, pool_hi, 0x32575043, 0x20000, 0, 0), "the writer's literals are not these"
    assert wins == body_windows(body), "the writer's windows %s are not the body's %s" % (wins, body_windows(body))
    for lo, hi in wins:
        assert lo % 64 == 0 and hi % 64 == 0 and lo < hi and cp_lo <= lo and hi <= cp_hi, "a window is not whole lines inside the readable range"
        for what, s, n in cp["saved_areas"]:
            assert hi <= h(s) or lo >= h(s) + h(n), "a window %#x-%#x meets an area the camera saves: %s" % (lo, hi, what)
    words = struct.unpack("<%dI" % (len(text) // 4), text)
    assert words.count(0xD63F0120) == 3, "the writer has not exactly three calls (alloc, free, transfer)"
    (out / "cpw.bin").write_bytes(text)
    heads = [bytes.fromhex(cp["functions"][k]["first32"]) for k in ("dmm_alloc", "dmm_free", "sen_dma_transfer")]
    write(gen / "cpw.h",
          "/* GENERATED by build.py. The loader's own coprocessor writer (core/cpw.S, assembled; its two literals 0, the gate fills\n"
          " * them) and the first 32 bytes of the three libsencore.so functions it calls (the body's platform.json). Do not edit. */\n"
          + "#define AL_CPW_LEN %du\n#define AL_CPW_LIT_JOB %du\n#define AL_CPW_LIT_FP %du\n" % (len(text), len(text) - 16, len(text) - 8)
          + "static const u8 al_cpw[AL_CPW_LEN] = {\n%s\n};\n" % hexrows(text)
          + "static const u8 al_sen_head[3][32] = {\n%s\n};\n" % ",\n".join("  { %s }" % c_bytes(x) for x in heads))
    return {"size": len(text), "sha256": hashlib.sha256(text).hexdigest(), "windows": [[hex(a), hex(b)] for a, b in wins]}


def build_stub(out, gen, body):
    inj = body["inject"]
    text = assemble("inject_stub.S", out / "inject_stub.o", gen)
    assert len(text) % 8 == 0 and struct.unpack_from("<Q", text, len(text) - 16)[0] == h(inj["status_at"]) \
        and struct.unpack_from("<Q", text, len(text) - 8)[0] == 0, "the stub's literals are not at its end (status block, then the function pointer)"
    assert len(text) <= h(inj["stub_tail_to"]) - h(inj["stub_at"]), "the stub does not fit the zero tail"
    words = struct.unpack("<%dI" % (len(text) // 4), text)
    assert words.count(0xD2A00021) == 1, "the stub's code slot is not 64 KiB"
    assert words.count(0xD2A00201) == 1 and words.count(0xD2A0020D) == 1, "the stub's data slot and its length word are not 1 MiB"
    (out / "inject_stub.bin").write_bytes(text)
    mon = bytes.fromhex(inj["monexec_bytes"])
    write(gen / "stub.h",
          "/* GENERATED by build.py. The INJECT stub (core/inject_stub.S, assembled; its function pointer 0) and the %d bytes of the\n"
          " * camera's own caller that the gate checks before it uses it (the body's platform.json). Do not edit. */\n" % MONEXEC_LEN
          + "#define AL_STUB_LEN %du\n#define AL_STUB_LIT_FP %du\n" % (len(text), len(text) - 8)
          + "static const u8 al_stub[AL_STUB_LEN] = {\n%s\n};\n" % hexrows(text)
          + "#define AL_MONEXEC_LEN %du\nstatic const u8 al_monexec[AL_MONEXEC_LEN] = {\n%s\n};\n" % (MONEXEC_LEN, hexrows(mon)))
    return {"size": len(text), "sha256": hashlib.sha256(text).hexdigest(), "monexec_sha256": hashlib.sha256(mon).hexdigest()}


# ---------------------------------------------------------------- the build
def check_core_slots():
    """catalogue/platform/core_api.json (what the tools and the app say a loader lends) against core/policy.h (what it lends)."""
    text = (CORE / POLICY).read_text(encoding="utf8")

    def one(name):
        found = re.findall(r"^#define %s (0x[0-9a-f]+)ULL" % name, text, re.M)
        if len(found) != 1:
            stop("core/%s: %s is not defined exactly once, as a 0x...ULL number" % (POLICY, name))
        return int(found[0], 16)

    two = re.findall(r"^#if AL_CORE_API >= 3\n#define AL_DATA_SLOT_LEN (0x[0-9a-f]+)ULL\n#else\n#define AL_DATA_SLOT_LEN (0x[0-9a-f]+)ULL\n#endif", text, re.M)
    if len(two) != 1:
        stop("core/%s: the data slot's two lengths (core API 3 and before) are not where build.py reads them" % POLICY)
    code, cpw_at, back = one("AL_CODE_SLOT_LEN"), one("AL_CPW_AT"), one("AL_CPW_JOB_BACK")
    data3, data1 = int(two[0][0], 16), int(two[0][1], 16)

    def lends(api):
        return (cpw_at, data3 - back) if api >= 4 else (code, data3) if api >= 3 else (code, data1)

    path = CATALOGUE / "platform" / "core_api.json"
    rows = json.loads(path.read_text(encoding="utf8"))["slots"]
    if rows[-1]["core_api"] > CORE_API:
        stop("%s has a row for core API %d; this core is %d" % (path.name, rows[-1]["core_api"], CORE_API))
    for api in range(1, CORE_API + 1):
        row = [r for r in rows if r["core_api"] <= api][-1]
        if (row["code"], row["data"]) != lends(api):
            stop("%s says a core of API %d lends code %d, data %d; core/%s says %d, %d" % ((path.name, api, row["code"], row["data"], POLICY) + lends(api)))


def pid_field_of(name, b):
    """The install library: its process-id field is there once, and empty. Returns the field's place in the file."""
    assert b.count(alb.PID_FIELD_MARK) == 1 and alb.get_pid(b) is None, "%s: its process-id field is not there once, empty" % name
    return alb.pid_field(b)


def key_field_of(name, b):
    """A library that takes the user's card key: its key field is there once, and empty. Returns the field's place in the file."""
    assert b.count(alb.KEY_FIELD_MARK) == 1 and alb.get_key(b) is None, "%s: its key field is not there once, empty" % name
    return alb.key_field(b)


def build(body, out, firmware):
    check_core_slots()
    out.mkdir(parents=True, exist_ok=True)
    gen = out / "gen"
    gen.mkdir(exist_ok=True)
    inc = ["-I", str(gen)]
    checked = check_body(body, firmware)
    write(gen / "body.h", body_header(body))
    markers, pid = body["card_driver_markers"], body["app"]["pid"]
    assert all(re.fullmatch(r"/dev/[a-z0-9-]+", m) for m in markers), "the card-driver markers"
    installable = True                                 # 1.9: the installed gate takes the camera's facts from /etc/alboot/facts (the install writes it)
    write(gen / "markers.h",
          "/* GENERATED by build.py from the body's platform.json: paths whose presence shows a card driver is up. Do not edit. */\n"
          + "#define AL_N_MARKERS %du\n#define AL_MARKERS %s\n" % (len(markers), ", ".join('"%s"' % m for m in markers)))
    files = {"cpw.bin": build_writer(out, gen, body), "inject_stub.bin": build_stub(out, gen, body)}

    def gate(name, ram):
        b = cc(GATE_FLAGS + (["-DAL_RAM_TEST"] if ram else []) + inc + GATE_SRC, out / name)
        if ram:                                        # the application's id is handed over: /proc/ and each file's name apart
            want = {"calls": GATE_CALLS - {"fstat"} | {"statfs"}, "paths": GATE_PATHS | RAM_PATHS | set(markers)}
            assert not re.search(rb"/proc/\d", b), "%s names a process id in a path" % name
            assert pid is None or b.count(b"process %d:" % pid) == 2, "%s: the body's id is not in its two lines of words only" % name
        else:                                          # the camera's facts from the file: no id, no marker in the gate
            want = {"calls": GATE_CALLS, "paths": GATE_PATHS | FLASH_PATHS | {"/" + n for n in APP_FILES}}
            assert not re.search(rb"/proc/\d", b), "%s names a process id in a path" % name
            assert not any(m.encode() + b"\0" in b for m in markers), "%s holds a card-driver marker of the body" % name
        r = check(name, b, "gate", want)
        assert b"execve" not in b, "%s holds execve" % name
        assert b"ALANTERN.BIN\0" in b and b"ALTRY.BIN" not in b, "%s: one card name only (ALANTERN.BIN)" % name
        assert b.count(b"/dev/mem\0") == 1, "%s: /dev/mem named once" % name
        return b, r

    gr, files["algate_ram"] = gate("algate_ram", True)
    g = hook = None
    steps = []
    if installable:
        g, files["algate"] = gate("algate", False)
        # the hook, built against the installed gate: it holds that gate's size and SHA-256
        hk = out / "gen_hook"
        hk.mkdir(exist_ok=True)
        write(hk / "al_gatefile.h", "/* GENERATED by build.py. The gate of build %s %s. Do not edit. */\n#define AL_GATE_SIZE %dUL\n" % (BUILD, VERSION, len(g))
              + "static const unsigned char al_gate_sha256[32] = { %s };\n" % c_bytes(hashlib.sha256(g).digest()))
        hook = cc(HOOK_FLAGS + ["-I", str(hk), "alhook.c"], out / "alhook.so")
        broken = cc(HOOK_FLAGS + ["-I", str(hk), "-DBROKEN_CLAIM", "alhook.c"], out / "alhook_broken.so")
        files["alhook.so"], files["alhook_broken.so"] = check_hook("alhook.so", hook), check_hook("alhook_broken.so", broken)
        # what the install step writes and the status step compares: the hook itself, the gate by size and SHA-256. No key.
        inst = gen / "blob.h"
        write(inst, "/* GENERATED by build.py (build %s %s). The hook, and the size and SHA-256 of the installed gate and of the hook. Do not edit. */\n" % (BUILD, VERSION)
              + "#define GATE_LEN %dUL\n" % len(g)
              + "static const u8 hook_img[] = {\n%s\n};\n#define HOOK_LEN %dUL\n" % (hexrows(hook), len(hook))
              + "static const u8 gate_sha[32] = { %s };\n" % c_bytes(hashlib.sha256(g).digest())
              + "static const u8 hook_sha[32] = { %s };\n" % c_bytes(hashlib.sha256(hook).digest()))
        steps = [(1, "libJit_alinst.so", INSTALL, inst, g), (2, "libJit_aluninst.so", UNINSTALL, inst, g), (3, "libJit_alstat.so", STATUS, inst, g)]
    for gimg, tag in ((g, ""), (gr, "_ram")):          # the put in two parts: a gate is larger than one kit library
        if gimg is None:
            continue
        cut = (len(gimg) + 1) // 2
        for part, lo, hi in ((1, 0, cut), (2, cut, len(gimg))):
            pb = gen / ("put%d%s.h" % (part, tag))
            write(pb, "/* GENERATED by build.py (build %s %s). Part %d of 2 of the %s gate, for the put step. Do not edit. */\n"
                  % (BUILD, VERSION, part, "RAM-only" if tag else "installed")
                  + "static const u8 part_img[] = {\n%s\n};\n#define PART_OFF %dUL\n#define PART_LEN %dUL\n#define GATE_LEN %dUL\n"
                  % (hexrows(gimg[lo:hi]), lo, hi - lo, len(gimg))
                  + "static const u8 gate_sha[32] = { %s };\n" % c_bytes(hashlib.sha256(gimg).digest()))
            steps.append((4, "libJit_alput%d%s.so" % (part, tag), part, pb, gimg[lo:hi]))
    for mode, name, base, bl, gimg in steps:
        extra = ["-DAL_PUT_PART=%d" % base] if mode == 4 else []
        b = cc(LIB_FLAGS + ["-DMODE=%d" % mode] + extra + inc + ['-DAL_BLOB_H="%s"' % str(bl).replace("\\", "/"), "al_install.c"], out / name)
        if mode == 4:
            want = PUT if base == 1 else {"calls": PUT["calls"] - {"mkdirat"}, "paths": PUT["paths"]}     # part 2 makes no folder
            assert b.count(gimg) == 1 and (hook is None or hook not in b), "%s must hold its half of the gate once and not the hook" % name
        elif mode == 1:
            assert b.count(hook) == 1 and g not in b, "the install library must hold the hook once and not the gate"
            assert b.count(b"/tmp_wbshd/al_ram.lock\0") == 1, "the install library must check the RAM-only gate's lock"
            want = {"calls": INSTALL["calls"], "paths": INSTALL["paths"] | set(files["alhook.so"]["paths"])}
        else:
            want = base
        files[name] = check(name, b, "lib", want, inside=gimg if mode == 4 else b"")
        if mode in (1, 3):                             # the user's card key goes into these two, and into the starter
            files[name]["key_field_offset"] = key_field_of(name, b)
        else:
            assert alb.KEY_FIELD_MARK not in b, "%s holds a key field" % name
        if mode == 1:                                  # the camera's process id goes into the install library alone
            files[name]["pid_field_offset"] = pid_field_of(name, b)
        else:
            assert alb.PID_FIELD_MARK not in b, "%s holds a process-id field" % name

    # the starter: the RAM-only gate's size and SHA-256 only, and an EMPTY key field
    sb = gen / "start_blob.h"
    write(sb, "/* GENERATED by build.py. The size and SHA-256 of the RAM-only gate of build %s %s, which the put step stages. Do not edit. */\n" % (BUILD, VERSION)
          + "#define GATE_LEN %dUL\nstatic const u8 gate_sha[32] = { %s };\n" % (len(gr), c_bytes(hashlib.sha256(gr).digest())))
    st = cc(LIB_FLAGS + ['-DAL_BLOB_H="%s"' % str(sb).replace("\\", "/"), "al_start.c"], out / "libJit_alstart.so")
    files["libJit_alstart.so"] = check("libJit_alstart.so", st, "lib", STARTER)
    assert gr not in st and b"/dev/mem" not in st, "the starter must not carry the gate"
    files["libJit_alstart.so"]["key_field_offset"] = key_field_of("libJit_alstart.so", st)
    assert alb.PID_FIELD_MARK not in st and alb.PID_FIELD_MARK not in gr and alb.PID_FIELD_MARK not in g, "a process-id field outside the install library"
    files["libJit_alprobe.so"] = check("libJit_alprobe.so", cc(LIB_FLAGS + ["al_probe.c"], out / "libJit_alprobe.so"), "lib", PROBE)

    halves = [x for gimg in (g, gr) if gimg is not None for x in (gimg[:(len(gimg) + 1) // 2], gimg[(len(gimg) + 1) // 2:])]
    for n in [k for k in files if k.startswith("libJit_")]:
        rest = (out / n).read_bytes()
        for x in halves:
            rest = rest.replace(x, b"")
        assert b"/dev/mem" not in rest, "%s names /dev/mem outside its gate half" % n
    pins = {"build": BUILD, "version": VERSION, "build_id": BUILD_ID, "core_api": CORE_API, "made_by": "loader/build.py " + TOOL_BUILD,
            "model": body["model"], "firmware": body["firmware"], "version_txt": body["version_txt"],
            "facts_checked": checked, "installable": installable, "app_pid": pid, "card_driver_markers": markers,
            "coprocessor_known": body["coprocessor"]["known"], "files": files,
            "sources": {n: hashlib.sha256((CORE / n).read_bytes()).hexdigest() for n in SOURCES}}
    write(out / "pins.json", json.dumps(pins, indent=1) + "\n")
    return pins


def expect(pins, ref):
    """Built against expected: every file the same size and SHA-256, and no file more or less."""
    bad = []
    for name, want in ref["files"].items():
        got = pins["files"].get(name)
        if not got or got["size"] != want["size"] or got["sha256"] != want["sha256"]:
            bad.append("%s: expected %d bytes %s, built %s" % (name, want["size"], want["sha256"][:16], "%d bytes %s" % (got["size"], got["sha256"][:16]) if got else "nothing"))
    extra = sorted(set(pins["files"]) - set(ref["files"]))
    return bad + ["%s: built but not in the expected list" % n for n in extra]


def main(argv):
    if not argv or "/" not in argv[0]:
        print(__doc__)
        return 2
    if "--pub" in argv:
        stop("no key is built in any more (--pub is gone): the app, or tools/alb.py setkey, writes the user's key into a library's key field")
    model, fw = argv[0].split("/", 1)
    bdir = HERE / "bodies" / model / fw
    body = load_body(model, fw)
    out = Path(argv[argv.index("--out") + 1]).resolve() if "--out" in argv else HERE / "out" / model / fw
    firmware = argv[argv.index("--firmware") + 1] if "--firmware" in argv else None
    assert not alb.FORMAT_TAG_IS_DRAFT, "the format tag is set (set_format_tag.py ran)"
    pins = build(body, out, firmware)
    for name, f in pins["files"].items():
        print("%-26s %6d bytes  %s" % (name, f["size"], f["sha256"]))
    for name in sorted(k for k in pins["files"] if k.startswith("libJit_alput") or k in ("libJit_alinst.so", "libJit_alstart.so")):
        print("%-26s %d bytes left under the kit's %d" % (name, LIB_MAX - pins["files"][name]["size"], LIB_MAX))
    print("checked: " + pins["facts_checked"])
    print("%s %s, build %s, for %s %s: built and checked, in %s" % (BUILD, VERSION, BUILD_ID, model, fw, out))
    if "--expect" in argv:
        ref_file = bdir / ("expected_%s_%s.json" % (VERSION, BUILD_ID[:8]))
        if not ref_file.is_file():
            stop("no expected list for this build (%s)" % ref_file.name)
        bad = expect(pins, json.loads(ref_file.read_text(encoding="utf8")))
        if bad:
            print("DIFFERS from %s:\n  %s" % (ref_file.name, "\n  ".join(bad)))
            return 1
        print("SAME as %s: %d files, byte for byte by size and SHA-256" % (ref_file.name, len(pins["files"])))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
