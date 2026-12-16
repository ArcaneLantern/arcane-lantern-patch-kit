# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

"""Tests of the INJECT stub (loader/core/inject_stub.S) under SONY'S OWN CALLER. PC only.

  python -B loader/tests/test_stub.py [--image <stub bytes as the gate wrote them, file>]

The stub makes a code slot of 64 KiB and a data slot of 1 MiB, and puts the data slot's length into the status block at +24 before
the status word says done.

Unicorn runs the real bytes of libMWF.so (A7 IV 6.02) at a load address, with its two GOT words relocated as the dynamic loader does
(MonLib::fpUserFunc, MonLib::argUserFunc), and calls MonExecUserFunc (0x405bc) 128 times in a row, as the monitor thread's MainInput
does before each 300 ms sleep. im.elf's two pages around the stub's places are mapped at their addresses (0x408000 r-x, 0x419000
rw-), with Sony's bytes of the file around the tails. The stub is the one build.py assembles (inject_stub.bin) with its
literal filled for this libMWF address, or, with --image, the exact bytes the gate wrote in the emulation. Every `svc` is caught:
its number and arguments are checked, and it answers with an address (or an error).
Checks: status 2 and both addresses stored; fpUserFunc back to 0 and argUserFunc 0; cmdLineMode untouched; every callee-saved
register and sp as before each call; one pair of mappings in 128 calls; a second round does nothing; the disarm race (status taken,
or the pointer cleared between the load and the call) returns at once and writes nothing; mmap failing gives status 3.
Writes loader/tests/RESULT_test_stub.txt.
"""
import struct
import sys
import time
from pathlib import Path

from unicorn import Uc, UC_ARCH_ARM64, UC_MODE_ARM, UC_HOOK_INTR, UC_PROT_ALL, UC_PROT_READ, UC_PROT_EXEC
from unicorn import arm64_const as R

HERE = Path(__file__).resolve().parent
LOADER = HERE.parent
sys.path.insert(0, str(HERE))
import support  # noqa: E402

MWF_BASE = 0x7FA81BD000                   # where the snapshot holds libMWF.so (evidence/wbi2/walk_a7iv_602.json)
MON_EXEC, FP, ARG, MODE, GOT_FP, GOT_ARG = 0x405BC, 0x6AE10, 0x6AE18, 0x6AE1C, 0x63F10, 0x63CD0
STUB_AT, STATUS_AT = 0x408950, 0x4197A0
STACK, RET = 0x7FFF0000, 0x10000
DATA_LEN = 0x100000
BLOCK = 32                                # the status block: status, code slot, data slot, the data slot's length
results = []


def ok(cond, text):
    results.append((bool(cond), text))
    print(("PASS  " if cond else "FAIL  ") + text, flush=True)
    return bool(cond)


def stub_image(mwf_base):
    """The stub as the gate writes it: build.py's assembled bytes, the literal lit_fp (the last 8 bytes) = fpUserFunc's address."""
    b = bytearray(support.built("inject_stub.bin"))
    assert struct.unpack_from("<Q", b, len(b) - 16)[0] == STATUS_AT and struct.unpack_from("<Q", b, len(b) - 8)[0] == 0
    struct.pack_into("<Q", b, len(b) - 8, mwf_base + FP)
    return bytes(b)


class Rig:
    def __init__(self, stub, mmap_answers=None):
        self.uc = uc = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
        mwf = support.firmware_file("libMWF.so")
        im = support.firmware_file("im.elf")
        phoff, = struct.unpack_from("<Q", mwf, 0x20)
        phentsize, phnum = struct.unpack_from("<HH", mwf, 0x36)
        top = 0
        for k in range(phnum):
            typ, flags, off, va, _, fsz, msz, _ = struct.unpack_from("<IIQQQQQQ", mwf, phoff + k * phentsize)
            if typ == 1:
                top = max(top, (va + msz + 0xFFF) & ~0xFFF)
        uc.mem_map(MWF_BASE, top, UC_PROT_ALL)
        for k in range(phnum):
            typ, flags, off, va, _, fsz, msz, _ = struct.unpack_from("<IIQQQQQQ", mwf, phoff + k * phentsize)
            if typ == 1:
                uc.mem_write(MWF_BASE + va, mwf[off:off + fsz])
        uc.mem_write(MWF_BASE + GOT_FP, struct.pack("<Q", MWF_BASE + FP))      # GLOB_DAT, as the dynamic loader leaves them
        uc.mem_write(MWF_BASE + GOT_ARG, struct.pack("<Q", MWF_BASE + ARG))
        uc.mem_write(MWF_BASE + MODE, struct.pack("<I", 0x55AA1234))          # cmdLineMode: a value that must survive
        uc.mem_map(0x408000, 0x1000, UC_PROT_READ | UC_PROT_EXEC)             # im.elf's last code page, as the file maps it
        uc.mem_write(0x408000, im[0x8000:0x9000])
        uc.mem_map(0x419000, 0x1000, UC_PROT_ALL)                             # im.elf's data page: the file's bytes, then zero
        data = im[0x8C50:0x8C50 + (0x419788 - 0x418C50)]
        uc.mem_write(0x418C50 + 0, b"") if False else None
        uc.mem_write(0x419000, data[0x419000 - 0x418C50:])
        uc.mem_write(STUB_AT, stub)
        uc.mem_map(STACK - 0x10000, 0x20000, UC_PROT_ALL)
        uc.mem_map(RET, 0x1000, UC_PROT_ALL)
        uc.mem_write(RET, b"\x00\x00\x00\xd4")                                 # svc #0 never reached: the run stops at RET
        self.mmaps, self.answers = [], list(mmap_answers or [0x7F00000000, 0x7F00100000] * 4)
        self.svc_bad = []
        uc.hook_add(UC_HOOK_INTR, self.on_svc)

    def on_svc(self, uc, intno, _):
        x = lambda n: uc.reg_read(getattr(R, "UC_ARM64_REG_X%d" % n))
        if x(8) != 222:
            self.svc_bad.append(("not mmap", x(8)))
            uc.emu_stop()
            return
        self.mmaps.append(tuple(x(n) for n in range(6)))
        uc.reg_write(R.UC_ARM64_REG_X0, self.answers.pop(0) & 0xFFFFFFFFFFFFFFFF)

    def set_pointer(self, value):
        self.uc.mem_write(MWF_BASE + FP, struct.pack("<Q", value))

    def u64(self, a):
        return struct.unpack("<Q", self.uc.mem_read(a, 8))[0]

    def u32(self, a):
        return struct.unpack("<I", self.uc.mem_read(a, 4))[0]

    def call(self):
        """One call of MonExecUserFunc, as MainInput makes it; returns (callee-saved before, after)."""
        uc = self.uc
        saved = {}
        for n in list(range(19, 30)):
            reg = getattr(R, "UC_ARM64_REG_X%d" % n)
            uc.reg_write(reg, 0x1111000000000000 + n)
            saved[n] = 0x1111000000000000 + n
        uc.reg_write(R.UC_ARM64_REG_SP, STACK)
        uc.reg_write(R.UC_ARM64_REG_X30, RET)
        uc.emu_start(MWF_BASE + MON_EXEC, RET, count=10000)
        after = {n: uc.reg_read(getattr(R, "UC_ARM64_REG_X%d" % n)) for n in range(19, 30)}
        return saved == after and uc.reg_read(R.UC_ARM64_REG_SP) == STACK and uc.reg_read(R.UC_ARM64_REG_PC) == RET


def main():
    t0 = time.time()
    image = Path(sys.argv[sys.argv.index("--image") + 1]).read_bytes() if "--image" in sys.argv else stub_image(MWF_BASE)
    ok(len(image) % 4 == 0 and len(image) <= 0x408C50 - STUB_AT, "the stub is %d bytes and fits the zero tail at %#x (up to 0x408c50)" % (len(image), STUB_AT))

    # 1. the normal run: 128 calls in a row, the pointer set to the stub
    rig = Rig(image)
    rig.set_pointer(STUB_AT)
    regs_ok = all(rig.call() for _ in range(128))
    ok(not rig.svc_bad and len(rig.mmaps) == 2, "128 calls of Sony's MonExecUserFunc: the stub ran once and made exactly two system calls, both mmap")
    m1, m2 = rig.mmaps
    ok(m1 == (0, 0x10000, 5, 0x22, 0xFFFFFFFFFFFFFFFF, 0) and m2 == (0, DATA_LEN, 3, 0x22, 0xFFFFFFFFFFFFFFFF, 0),
       "  their arguments: 64 KiB read+execute and %s read+write, private anonymous, no file" % "1 MiB")
    ok(rig.u32(STATUS_AT) == 2 and rig.u64(STATUS_AT + 8) == 0x7F00000000 and rig.u64(STATUS_AT + 16) == 0x7F00100000,
       "  status 2 ('done') and both addresses in the status block")
    ok(rig.u64(STATUS_AT + 24) == DATA_LEN, "  the data slot's length (1 MiB) at +24 of the status block, for a later gate of the same battery session")
    ok(rig.u64(MWF_BASE + FP) == 0 and rig.u32(MWF_BASE + ARG) == 0 and rig.u32(MWF_BASE + MODE) == 0x55AA1234,
       "  fpUserFunc back to 0 (by the stub itself), argUserFunc 0 (the stub returns 0), cmdLineMode untouched")
    ok(regs_ok, "  every callee-saved register (x19-x29) and sp as before, every call")
    before = bytes(rig.uc.mem_read(STATUS_AT, BLOCK))
    rig.set_pointer(STUB_AT)                                              # as if the pointer were set again
    for _ in range(4):
        rig.call()
    ok(len(rig.mmaps) == 2 and bytes(rig.uc.mem_read(STATUS_AT, BLOCK)) == before and rig.u32(MWF_BASE + ARG) == 0,
       "a second round with the pointer set again: the stub sees its status taken and does nothing")

    # 2. the disarm race: the gate has taken the status (1) before the stub ran
    rig = Rig(image)
    rig.uc.mem_write(STATUS_AT, struct.pack("<I", 1))
    rig.set_pointer(STUB_AT)
    rig.call()
    ok(not rig.mmaps and rig.u32(STATUS_AT) == 1 and rig.u64(STATUS_AT + 8) == 0 and rig.u64(MWF_BASE + FP) == STUB_AT,
       "the disarm race, status already 'taken': no system call, nothing written (the gate clears the pointer)")
    # the pointer cleared between Sony's load and its call: the stub still runs once, finds the pointer not its own, leaves it
    rig = Rig(image)
    rig.set_pointer(0)
    rig.uc.reg_write(R.UC_ARM64_REG_X30, RET)
    rig.uc.reg_write(R.UC_ARM64_REG_SP, STACK)
    rig.uc.reg_write(R.UC_ARM64_REG_X0, 0)
    rig.uc.emu_start(STUB_AT, RET, count=10000)                           # entered directly: the pointer is 0 by then
    ok(len(rig.mmaps) == 2 and rig.u32(STATUS_AT) == 2 and rig.u64(MWF_BASE + FP) == 0,
       "the pointer cleared just before the call: the stub runs once, reports 'done', and leaves the pointer as it is (0)")

    # 3. mmap fails
    rig = Rig(image, mmap_answers=[(-12) & 0xFFFFFFFFFFFFFFFF, 0x7F00100000])
    rig.set_pointer(STUB_AT)
    rig.call()
    ok(rig.u32(STATUS_AT) == 3 and rig.u64(MWF_BASE + FP) == 0, "mmap failing (ENOMEM): status 3, the pointer cleared; the gate then refuses INJECT")
    rig = Rig(image, mmap_answers=[0x7F00000000, (-12) & 0xFFFFFFFFFFFFFFFF])
    rig.set_pointer(STUB_AT)
    rig.call()
    ok(rig.u32(STATUS_AT) == 3, "  the second mmap failing: status 3 as well")

    # 4. the pointer pointing elsewhere (a wrong literal): the stub must not clear a word that is not the pointer to itself
    bad = bytearray(image)
    struct.pack_into("<Q", bad, len(bad) - 8, 0x4197C0)                    # lit_fp naming some other word
    rig = Rig(bytes(bad))
    rig.uc.mem_write(0x4197C0, struct.pack("<Q", 0xDEADBEEF))
    rig.set_pointer(STUB_AT)
    rig.call()
    ok(rig.u64(0x4197C0) == 0xDEADBEEF, "a literal naming another word: the stub leaves that word alone (it clears only a pointer to itself)")
    print("      %.1f s" % (time.time() - t0))
    bad_ = [t for g, t in results if not g]
    tail = "ALL PASS (%d checks)" % len(results) if not bad_ else "FAILED: %d of %d" % (len(bad_), len(results))
    print(tail)
    (HERE / "RESULT_test_stub.txt").write_text("test_stub.py, %s\n" % time.strftime("%Y-%m-%d %H:%M:%S") + "".join(
        "%s  %s\n" % ("PASS" if g else "FAIL", t) for g, t in results) + tail + "\n", encoding="utf8", newline="\n")
    return 1 if bad_ else 0


if __name__ == "__main__":
    sys.exit(main())
