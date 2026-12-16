# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

"""Tests of the loader's coprocessor writer (loader/core/cpw.S) under SONY'S OWN CALLER. PC only.

  python -B loader/tests/test_cpw.py [--image <the writer's bytes as the gate wrote them, file>]

Unicorn runs the real bytes of libMWF.so (A7 IV 6.02), with its two GOT words relocated as the dynamic loader does, and calls
MonExecUserFunc (0x405bc) as the monitor thread's MainInput does (128 calls in a row before each 300 ms sleep). The writer is the one
loader/build.py assembles (cpw.bin), its two literals filled as the gate fills them, or, with --image, the exact bytes
the gate wrote in the emulation. libsencore.so's three functions are stand-ins at the pinned offsets: each checks its arguments,
models the camera (coprocessor RAM; the buffer, 4 KiB to 128 KiB, in the memory manager's pool) and spoils every caller-saved register.
Checks: ALLOC of 4 KiB and of 128 KiB (the length kept in the block), refused for any other length or with company; READ batches of 64
entries over the whole 128 KiB (a whole look in one call); WRITE + READ back; a batch with one bad entry refused whole (nothing called);
every bound (length, alignment, CP_LO/CP_HI, the buffer's length, the buffer wholly in the pool, a length in the block over 128 KiB,
the window edges, n, op, every area the camera saves to its backup); a failing transfer stops where it fails; one job per arming; a
block not ready or not its magic: nothing; a literal naming another word: left alone; callee-saved registers and sp as before.
Writes loader/tests/RESULT_test_cpw.txt.
"""
import struct
import sys
import time
from pathlib import Path

from unicorn import Uc, UC_ARCH_ARM64, UC_MODE_ARM, UC_HOOK_CODE, UC_HOOK_INTR, UC_PROT_ALL, UC_PROT_READ, UC_PROT_EXEC
from unicorn import arm64_const as R

HERE = Path(__file__).resolve().parent
LOADER = HERE.parent
sys.path.insert(0, str(HERE))
import support  # noqa: E402
import cpw_shim as W  # noqa: E402

MWF_BASE = 0x7FA81BD000
MON_EXEC, FP, ARG, MODE, GOT_FP, GOT_ARG = 0x405BC, 0x6AE10, 0x6AE18, 0x6AE1C, 0x63F10, 0x63CD0
CODE, DATA = 0x7FA2190000, 0x7FA2000000
CPW = CODE + 0xF000
JOB = DATA + 0x100000 - 0x1000
SEN = 0x7FA3000000
ALLOC, FREE, XFER = SEN + 0xEDA0, SEN + 0xEFA4, SEN + 0x13D90
STACK, RET = 0x7FFF0000, 0x10000
PHYS = 0x47E67B080                        # a buffer the camera has handed out (kit run, handle 1125)
HANDLE = 1125
BUF = 0x20000                             # the buffer version 1.4 asks for: 128 KiB
ENT = 128                                 # the entries' place in the job block
CPMEM = 0x3000000                         # coprocessor RAM modelled up to 48 MiB (the pool lies at 0x28107e8)
results = []


def ok(cond, text):
    results.append((bool(cond), text))
    print(("PASS  " if cond else "FAIL  ") + text, flush=True)
    return bool(cond)


def image():
    if "--image" in sys.argv:
        return Path(sys.argv[sys.argv.index("--image") + 1]).read_bytes()
    t, info = W.assemble()
    b = bytearray(t)
    struct.pack_into("<Q", b, info["lit_job"], JOB)
    struct.pack_into("<Q", b, info["lit_fp"], MWF_BASE + FP)
    return bytes(b)


class Rig:
    def __init__(self, img, phys=PHYS, alloc_gives=None, fail_at=None):
        self.uc = uc = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
        mwf = support.firmware_file("libMWF.so")
        phoff, = struct.unpack_from("<Q", mwf, 0x20)
        phentsize, phnum = struct.unpack_from("<HH", mwf, 0x36)
        loads = [struct.unpack_from("<IIQQQQQQ", mwf, phoff + k * phentsize) for k in range(phnum)]
        top = max((va + msz + 0xFFF) & ~0xFFF for typ, _, _, va, _, _, msz, _ in loads if typ == 1)
        uc.mem_map(MWF_BASE, top, UC_PROT_ALL)
        for typ, _, off, va, _, fsz, _, _ in loads:
            if typ == 1:
                uc.mem_write(MWF_BASE + va, mwf[off:off + fsz])
        uc.mem_write(MWF_BASE + GOT_FP, struct.pack("<Q", MWF_BASE + FP))
        uc.mem_write(MWF_BASE + GOT_ARG, struct.pack("<Q", MWF_BASE + ARG))
        uc.mem_write(MWF_BASE + MODE, struct.pack("<I", 0x55AA1234))
        uc.mem_map(CODE, 0x10000, UC_PROT_READ | UC_PROT_EXEC)
        uc.mem_write(CPW, img)
        uc.mem_map(DATA, 0x100000, UC_PROT_ALL)
        uc.mem_map(SEN, 0x20000, UC_PROT_READ | UC_PROT_EXEC)
        for a in (ALLOC, FREE, XFER):
            uc.mem_write(a, struct.pack("<I", 0xD65F03C0))                  # ret: the hook answers before it runs
        uc.mem_map(STACK - 0x10000, 0x20000, UC_PROT_ALL)
        uc.mem_map(RET, 0x1000, UC_PROT_ALL)
        self.cp = bytearray(CPMEM)
        for i in range(0, CPMEM, 4):
            struct.pack_into("<I", self.cp, i, (i * 2654435761) & 0xFFFFFFFF)
        self.buf = bytearray(b"\xee" * BUF)
        self.phys, self.alloc_gives, self.fail_at = phys, (phys if alloc_gives is None else alloc_gives), fail_at
        self.calls, self.bad, self.xfers = [], [], 0
        uc.hook_add(UC_HOOK_INTR, lambda uc, i, _: (self.bad.append("svc"), uc.emu_stop()))
        uc.hook_add(UC_HOOK_CODE, self.on_fn, begin=SEN, end=SEN + 0x20000)
        self.job_init()

    def x(self, n):
        return self.uc.reg_read(getattr(R, "UC_ARM64_REG_X%d" % n))

    def on_fn(self, uc, addr, size, _):
        a = [self.x(n) for n in range(4)]
        if addr == ALLOC:
            self.calls.append(("alloc", a[0] & 0xFFFFFFFF, a[1]))
            if a[0] & 0xFFFFFFFF not in (4096, BUF) or a[1] != JOB + 16:
                self.bad.append("alloc arguments %r" % a[:2])
            uc.mem_write(a[1], struct.pack("<I", HANDLE))
            r = self.alloc_gives
        elif addr == FREE:
            self.calls.append(("free", a[0] & 0xFFFFFFFF))
            r = 0
        elif addr == XFER:
            d, src, dst, n = a[0] & 0xFFFFFFFF, a[1], a[2], a[3] & 0xFFFFFFFF
            self.calls.append(("xfer", d, src, dst, n))
            self.xfers += 1
            if self.fail_at is not None and self.xfers == self.fail_at:
                r = 5                                                        # the driver: the transfer failed
            elif d == 0 and self.phys <= dst and dst + n <= self.phys + BUF and src + n <= CPMEM:
                self.buf[dst - self.phys:dst - self.phys + n] = self.cp[src:src + n]
                r = 0
            elif d == 1 and self.phys <= src and src + n <= self.phys + BUF and dst + n <= CPMEM:
                self.cp[dst:dst + n] = self.buf[src - self.phys:src - self.phys + n]
                r = 0
            else:
                self.bad.append("transfer outside the model %r" % ((d, hex(src), hex(dst), n),))
                r = 22
        else:
            self.bad.append("a call into libsencore at %#x" % addr)
            uc.emu_stop()
            return
        for n in list(range(1, 19)):                                         # a real call may change every caller-saved register
            uc.reg_write(getattr(R, "UC_ARM64_REG_X%d" % n), 0xBAD0000000000000 + n)
        uc.reg_write(R.UC_ARM64_REG_X0, r)

    def job_init(self, magic=W.MAGIC, phys=0, buflen=0):
        hdr = struct.pack("<IIIIII", 0, 0, 0, 0, 0, magic) + struct.pack("<QQQQQ", phys, ALLOC, FREE, XFER, 0) + struct.pack("<I", buflen)
        self.uc.mem_write(JOB, hdr + bytes(ENT + 1024 - len(hdr)))

    def arm(self, entries, phys=None, state=1, n=None, buflen=None):
        uc = self.uc
        if phys is not None:
            uc.mem_write(JOB + 24, struct.pack("<Q", phys))
        if buflen is not None:
            uc.mem_write(JOB + 64, struct.pack("<I", buflen))
        body = b"".join(struct.pack("<IIII", *e) for e in entries)
        uc.mem_write(JOB + ENT, body + bytes(1024 - len(body)))
        uc.mem_write(JOB + 4, struct.pack("<II", len(entries) if n is None else n, 0))
        uc.mem_write(JOB, struct.pack("<I", state))
        uc.mem_write(MWF_BASE + FP, struct.pack("<Q", CPW))

    def u32(self, a):
        return struct.unpack("<I", self.uc.mem_read(a, 4))[0]

    def u64(self, a):
        return struct.unpack("<Q", self.uc.mem_read(a, 8))[0]

    def call(self, times=1):
        uc = self.uc
        good = True
        for _ in range(times):
            saved = {}
            for n in range(19, 30):
                uc.reg_write(getattr(R, "UC_ARM64_REG_X%d" % n), 0x1111000000000000 + n)
                saved[n] = 0x1111000000000000 + n
            uc.reg_write(R.UC_ARM64_REG_SP, STACK)
            uc.reg_write(R.UC_ARM64_REG_X30, RET)
            uc.emu_start(MWF_BASE + MON_EXEC, RET, count=100000)
            after = {n: self.x(n) for n in range(19, 30)}
            good &= saved == after and uc.reg_read(R.UC_ARM64_REG_SP) == STACK and uc.reg_read(R.UC_ARM64_REG_PC) == RET
        return good

    def state(self):
        return self.u32(JOB), self.u32(JOB + 8)


def main():
    t0 = time.time()
    img = image()
    ok(len(img) <= 0x1000 and len(img) % 8 == 0, "the writer is %d bytes: it fits the code slot's last 4 KiB" % len(img))

    # 1. ALLOC of 128 KiB (version 1.4's buffer), as the gate asks: dmm_alloc(0x20000, &handle); the length kept at +64
    rig = Rig(img)
    rig.arm([(1, BUF, 0, 0)])
    regs = rig.call(128)
    ok(rig.calls == [("alloc", BUF, JOB + 16)] and not rig.bad, "ALLOC 128 KiB: 128 calls of Sony's MonExecUserFunc, the writer ran the job once: dmm_alloc(0x20000, &handle)")
    ok(rig.state() == (3, 1) and rig.u64(JOB + 24) == PHYS and rig.u32(JOB + 16) == HANDLE and rig.u32(JOB + 64) == BUF,
       "  state 3 (done), 1 entry done, the buffer's physical address, handle and length (0x20000) in the block")
    ok(rig.u64(MWF_BASE + FP) == 0 and rig.u32(MWF_BASE + ARG) == 0 and rig.u32(MWF_BASE + MODE) == 0x55AA1234,
       "  fpUserFunc back to 0 (by the writer), argUserFunc 0, cmdLineMode untouched")
    ok(regs, "  every callee-saved register (x19-x29) and sp as before, every call, though each libsencore call spoils x1-x18")
    ok(rig.u32(JOB + 12) == 1, "  'calls' counts the one call that found the block (the pointer was 0 after it)")

    # 2. a whole look in ONE call: 28 pages of the pool + the pointer page + lines = 64 entries over the 128 KiB
    rig.calls.clear()
    ents = [(3, 4096, 0x2810000 + 0x1000 * k, 0x1000 * k) for k in range(28)] + [(3, 4096, 0x1472000, 0x1C000)]
    ents += [(3, 64, 0x1E4BC0 + 0, 0x1D000 + 64 * k) for k in range(35)]
    ok(len(ents) == 64, "  (64 entries)")
    rig.arm(ents)
    rig.call(128)
    ok(rig.state() == (3, 64) and len(rig.calls) == 64 and all(c[0] == "xfer" and c[1] == 0 for c in rig.calls)
       and rig.calls[0] == ("xfer", 0, 0x2810000, PHYS, 4096) and rig.calls[28] == ("xfer", 0, 0x1472000, PHYS + 0x1C000, 4096),
       "READ batch of 64 (28 pool pages, the pointer page, 35 lines): 64 transfers in ONE call, in order; state 3, 64 done")
    ok(rig.buf[0:0x1C000] == rig.cp[0x2810000:0x282C000] and rig.buf[0x1C000:0x1D000] == rig.cp[0x1472000:0x1473000]
       and rig.buf[0x1D000 + 34 * 64:0x1D000 + 35 * 64] == rig.cp[0x1E4BC0:0x1E4C00], "  the buffer holds every page and line asked for")
    ok(rig.u32(JOB + 12) == 2, "  'calls' 2: one call per job, the other 127 calls of the burst found the pointer 0")
    # a run of modules written in ONE call: per line READ before, WRITE, READ after
    rig.buf[0x100:0x140] = bytes(64)
    rig.buf[0x200:0x240] = b"\x11" * 64
    rig.calls.clear()
    seq = [(3, 64, 0x1A39180, 0x0), (4, 64, 0x1A39180, 0x100), (3, 64, 0x1A39180, 0x180),
           (3, 64, 0x1F78680, 0x40), (4, 64, 0x1F78680, 0x200), (3, 64, 0x1F78680, 0x280),
           (3, 128, 0xD7B580, 0x300), (4, 128, 0xD7B580, 0x1FF00), (3, 128, 0xD7B580, 0x400)]
    rig.buf[0x1FF00:0x20000] = b"\x22" * 256
    rig.arm(seq)
    rig.call(1)
    ok(rig.state() == (3, 9) and [c[1] for c in rig.calls] == [0, 1, 0, 0, 1, 0, 0, 1, 0] and rig.cp[0x1A39180:0x1A391C0] == bytes(64)
       and rig.cp[0x1F78680:0x1F786C0] == b"\x11" * 64 and rig.cp[0xD7B580:0xD7B600] == b"\x22" * 128 and rig.buf[0x180:0x1C0] == bytes(64)
       and rig.buf[0x400:0x480] == b"\x22" * 128,
       "a run of three modules' lines in ONE call (before / write / after for each, one ending at the buffer's last byte): every line landed and read back")

    # 3. every bound: a batch with one bad entry is refused whole, nothing called
    bad = [("length 0", (3, 0, 0x1E4BC0, 0)), ("length not whole lines", (3, 60, 0x1E4BC0, 0)), ("length over 4 KiB", (3, 4160, 0x1E4BC0, 0)),
           ("cp not 64-aligned", (3, 64, 0x1E4BC4, 0)), ("offset not 64-aligned", (3, 64, 0x1E4BC0, 32)),
           ("offset + length past the buffer's length", (3, 128, 0x1E4BC0, BUF - 64)), ("offset past the buffer", (3, 64, 0x1E4BC0, BUF)),
           ("cp below 0x108000", (3, 64, 0x107FC0, 0)), ("cp past 0x10000000", (3, 128, 0xFFFFFC0, 0)),
           ("op 0", (0, 64, 0x1E4BC0, 0)), ("op 5", (5, 64, 0x1E4BC0, 0)), ("ALLOC with company", (1, 4096, 0, 0)), ("FREE with company", (2, 0, 0, 0)),
           ("WRITE outside every window", (4, 64, 0x1E4B80, 0)), ("WRITE one line past a window", (4, 64, 0x1E4C00, 0)),
           ("WRITE across a window's end", (4, 128, 0x1E4BC0, 0)), ("WRITE spanning two windows", (4, 0x100, 0x1F78680, 0)),
           ("WRITE into the line before a window", (4, 64, 0xD7B540, 0))]
    for what, e in bad:
        rig.calls.clear()
        rig.arm([(3, 64, 0x1E4BC0, 0), e])
        rig.call(2)
        ok(rig.state() == (4, 0) and not rig.calls and rig.u64(MWF_BASE + FP) == 0, "refused whole, nothing called: a good READ, then " + what)
    for what, s, n in W.SAVED:
        lo = s & ~63
        rig.calls.clear()
        rig.arm([(4, 64, lo, 0)])
        rig.call(1)
        r1 = rig.state() == (4, 0) and not rig.calls
        rig.arm([(4, 64, (s + n - 1) & ~63, 0)])
        rig.call(1)
        ok(r1 and rig.state() == (4, 0) and not rig.calls, "a WRITE into a saved area is refused (first and last line): %s %#x+%#x" % (what, s, n))
    for lo, hi in W.policy_windows():
        rig.calls.clear()
        rig.arm([(4, hi - lo, lo, 0)])
        rig.call(1)
        ok(rig.state() == (3, 1) and len(rig.calls) == 1, "a WRITE of a whole window is done: %#x-%#x" % (lo, hi))
    for n in (0, 65):
        rig.calls.clear()
        rig.arm([(3, 64, 0x1E4BC0, 0)], n=n)
        rig.call(1)
        ok(rig.state() == (4, 0) and not rig.calls, "n = %d entries: refused" % n)
    for ph, what in ((0x4303FFFC0, "below the pool (0x430400000)"), (0x500000000 - BUF + 64, "its last 64 bytes past the pool's end"),
                     (0x401000000, "the av-cam image"), (PHYS + 8, "not 64-aligned"), (0, "no buffer yet")):
        rig.calls.clear()
        rig.arm([(3, 64, 0x1E4BC0, 0)], phys=ph)
        rig.call(1)
        ok(rig.state() == (4, 0) and not rig.calls, "a buffer %s (%#x): READ refused" % (what, ph))
    rig.uc.mem_write(JOB + 24, struct.pack("<Q", PHYS))
    for bl, what in ((BUF + 0x1000, "a length in the block over 128 KiB (the gate's word changed)"), (0, "length 0 (no ALLOC)")):
        rig.calls.clear()
        rig.arm([(3, 64, 0x1E4BC0, 0)], buflen=bl)
        rig.call(1)
        ok(rig.state() == (4, 0) and not rig.calls, "%s: READ refused" % what)
    rig.arm([(3, 64, 0x1E4BC0, 0)], buflen=BUF)
    rig.call(1)
    ok(rig.state() == (3, 1), "the length put back: the READ is done")
    for ln in (0, 2048, 4097, 6144, BUF + 4096, 0x40000):
        r = Rig(img)
        r.arm([(1, ln, 0, 0)])
        r.call(1)
        ok(r.state() == (4, 0) and not r.calls and r.u32(JOB + 64) == 0, "ALLOC of %d bytes: refused (4 KiB to 128 KiB, whole pages)" % ln)

    # 4. a failing transfer stops the batch where it fails; ALLOC refused by the manager; the 4 KiB fall-back
    rig = Rig(img, fail_at=2)
    rig.uc.mem_write(JOB + 24, struct.pack("<Q", PHYS))
    rig.uc.mem_write(JOB + 64, struct.pack("<I", BUF))
    rig.arm([(3, 64, 0x1E4BC0, 0), (3, 64, 0xD7B580, 64), (3, 64, 0xD7B600, 128)])
    rig.call(1)
    ok(rig.state() == (3, 1) and len(rig.calls) == 2 and rig.u64(JOB + 56) == 5, "the 2nd transfer fails (5): it stops there: state 3, 1 done, result 5, the 3rd not tried")
    rig = Rig(img, alloc_gives=0)
    rig.arm([(1, BUF, 0, 0)])
    rig.call(1)
    ok(rig.state() == (3, 0) and rig.u64(JOB + 24) == 0 and rig.u32(JOB + 64) == 0, "dmm_alloc gives 0 for 128 KiB: state 3, 0 done, no buffer, length 0")
    rig.alloc_gives = PHYS
    rig.calls.clear()
    rig.arm([(1, 4096, 0, 0)])
    rig.call(1)
    ok(rig.state() == (3, 1) and rig.calls == [("alloc", 4096, JOB + 16)] and rig.u32(JOB + 64) == 4096, "the gate's fall-back: ALLOC 4 KiB, its length 4096 kept")
    rig.calls.clear()
    rig.arm([(3, 4096, 0x2810000, 0), (3, 64, 0x1E4BC0, 4096)])
    rig.call(1)
    ok(rig.state() == (4, 0) and not rig.calls, "  with a 4 KiB buffer, an entry past its first page is refused whole")

    # 5. FREE
    rig = Rig(img)
    rig.arm([(1, BUF, 0, 0)])
    rig.call(1)
    rig.calls.clear()
    rig.arm([(2, 0, 0, 0)])
    rig.call(1)
    ok(rig.state() == (3, 1) and rig.calls == [("free", HANDLE)], "FREE: dmm_free(handle) with the handle ALLOC wrote")

    # 6. not a ready job, or not its block: nothing
    for st in (0, 2, 3, 4, 9):
        rig.calls.clear()
        rig.arm([(3, 64, 0x1E4BC0, 0)], state=st)
        c0 = rig.u32(JOB + 12)
        rig.call(3)
        ok(rig.u32(JOB) == st and not rig.calls and rig.u64(MWF_BASE + FP) == 0 and rig.u32(JOB + 12) == c0 + 1,
           "state %d (not 'ready'): nothing called, the state left as it is, the pointer cleared, the call counted" % st)
    for mg, what in ((0x12345678, "another magic"), (0x31575043, "version 1.3's magic 'CPW1'")):
        rig.job_init(magic=mg, phys=PHYS, buflen=BUF)
        rig.calls.clear()
        rig.arm([(3, 64, 0x1E4BC0, 0)])
        rig.call(1)
        ok(rig.u32(JOB) == 1 and not rig.calls and rig.u32(JOB + 12) == 0, "a block with %s: nothing at all (the gate clears the pointer)" % what)
    rig = Rig(img)
    rig.arm([(1, BUF, 0, 0)])
    rig.call(1)
    rig.arm([(3, 64, 0x1E4BC0, 0)])
    rig.uc.mem_write(MWF_BASE + FP, struct.pack("<Q", 0))
    rig.uc.reg_write(R.UC_ARM64_REG_SP, STACK)
    rig.uc.reg_write(R.UC_ARM64_REG_X30, RET)
    rig.uc.emu_start(CPW, RET, count=100000)
    ok(rig.state() == (3, 1) and rig.u64(MWF_BASE + FP) == 0, "the pointer cleared between Sony's load and its call: the job still runs once, the pointer left 0")

    # 7. a literal naming another word: that word left alone
    b = bytearray(img)
    struct.pack_into("<Q", b, len(b) - 8, DATA + 0x40)
    rig = Rig(bytes(b))
    rig.uc.mem_write(DATA + 0x40, struct.pack("<Q", 0xDEADBEEF))
    rig.arm([(1, BUF, 0, 0)])
    rig.call(1)
    ok(rig.u64(DATA + 0x40) == 0xDEADBEEF, "a literal naming another word: the writer leaves that word alone (it clears only a pointer to itself)")
    ok(not rig.bad, "no system call, no call outside the three functions, every argument as the gate gives it")
    print("      %.1f s" % (time.time() - t0))
    bad_ = [t for g, t in results if not g]
    tail = "ALL PASS (%d checks)" % len(results) if not bad_ else "FAILED: %d of %d" % (len(bad_), len(results))
    print(tail)
    (HERE / "RESULT_test_cpw.txt").write_text("test_cpw.py, %s\n" % time.strftime("%Y-%m-%d %H:%M:%S") + "".join(
        "%s  %s\n" % ("PASS" if g else "FAIL", t) for g, t in results) + tail + "\n", encoding="utf8", newline="\n")
    return 1 if bad_ else 0


if __name__ == "__main__":
    sys.exit(main())
