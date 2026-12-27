# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
"""The camera application and the recorder, appFw.so and libmpr.so, in one emulated process. For emu_cardspeed.py.

Both files lie at a place of their own and are linked as in the camera: every relocation in both, and a function one file takes from the other is the other's
own. What comes from neither (the C and C++ library, the camera's system library) has a stand-in here, in Python, that does what the real one does as far as
these two files can tell. A function without a stand-in ends the run, so nothing is left out in silence.

Memory is given out at the lowest free place and taken back, so the same work leaves the same memory behind. Locks are counted: one that is taken twice, given
back twice, or still held when the work is done ends the run.

Needs unicorn, capstone and pyelftools.
"""
import bisect
import heapq
import math
import struct
import zlib
from fractions import Fraction

import unicorn as U
import unicorn.arm64_const as A
from elftools.elf.elffile import ELFFile

PAGE = 0x1000
MASK = (1 << 64) - 1
APP, LIB, TRAP, ZERO, STACK, HEAP, BENCH, STOP = 0x5500000000, 0x5600000000, 0x6000000000, 0x6100000000, 0x7000000000, 0x7100000000, 0x7180000000, 0x7200000000
SIZE = {TRAP: 0x40000, ZERO: 0x40000, STACK: 0x200000, HEAP: 0x1000000, BENCH: 0x100000, STOP: PAGE}
RX, RW = U.UC_PROT_READ | U.UC_PROT_EXEC, U.UC_PROT_READ | U.UC_PROT_WRITE
X = [A.UC_ARM64_REG_X0 + k for k in range(29)] + [A.UC_ARM64_REG_X29, A.UC_ARM64_REG_X30]
SP, PC, Q0, Q1, D0, S0 = (getattr(A, "UC_ARM64_REG_" + n) for n in ("SP", "PC", "Q0", "Q1", "D0", "S0"))
JUMP_SLOT, GLOB_DAT, COPY = 1026, 1025, 1024
STRING, CSTRING = "_ZNSt7__cxx1112basic_stringIcSt11char_traitsIcESaIcEE", "_ZNKSt7__cxx1112basic_stringIcSt11char_traitsIcESaIcEE"


class Wrong(Exception):
    """Something that must not be."""


def need(ok, *what):
    if not ok:
        raise Wrong(" ".join(str(x) for x in what))


class Image:
    """One file as it lies in memory: the part that runs, and the data, filled up with zeros to the end of its last page."""

    def __init__(self, f, base):
        self.f, self.base = f, base
        need(len(f.load) == 2 and f.load[0][:2] == (0, 0), "not two segments, the first at 0")
        va, _, size, memory, _ = f.load[1]
        self.text, self.data_at = f.read(0, f.load[0][2]), va & -PAGE
        self.data = bytearray(((va + memory + PAGE - 1) & -PAGE) - self.data_at)
        self.data[va - self.data_at:va - self.data_at + size] = f.read(va, size)
        with f.path.open("rb") as h:
            dyn = {t.entry.d_tag: t.entry.d_val for t in next(s for s in ELFFile(h).iter_segments() if s["p_type"] == "PT_DYNAMIC").iter_tags()}
        self.relocations = [(dyn[at], dyn[at] + dyn[size]) for at, size in (("DT_RELA", "DT_RELASZ"), ("DT_JMPREL", "DT_PLTRELSZ"))]
        self.starters = (dyn["DT_INIT_ARRAY"], dyn["DT_INIT_ARRAYSZ"] // 8)          # the functions the program's loader runs first


class Process:
    def __init__(self, app, lib):
        self.app, self.lib = app, lib
        self.images = (Image(app, APP), Image(lib, LIB))
        self.numbers, self.outside = {}, []
        for image in self.images:
            self._link(image)
        mu = self.mu = U.Uc(U.UC_ARCH_ARM64, U.UC_MODE_ARM)
        self.tracked = []                                                   # (first, end) of the memory that is put back between two cases
        for i in self.images:
            mu.mem_map(i.base, (len(i.text) + PAGE - 1) & -PAGE, RX)
            mu.mem_write(i.base, i.text)
            mu.mem_map(i.base + i.data_at, len(i.data), RW)
            mu.mem_write(i.base + i.data_at, bytes(i.data))
            self.tracked.append((i.base + i.data_at, i.base + i.data_at + len(i.data)))
        for at, size in SIZE.items():
            mu.mem_map(at, size, RX if at in (TRAP, STOP) else RW)
        self.tracked += [(at, at + SIZE[at]) for at in (ZERO, HEAP, BENCH)]
        for name, number in self.numbers.items():
            if name.startswith("_ZTI"):                                     # what the C++ library keeps about a type: its name is the second word
                at = ZERO + 64 * number
                mu.mem_write(at + 8, struct.pack("<Q", at + 16) + name[4:].encode()[:47])
        mu.mem_write(TRAP, struct.pack("<I", 0xD65F03C0) * (SIZE[TRAP] // 4))
        mu.reg_write(A.UC_ARM64_REG_CPACR_EL1, 3 << 20)
        mu.reg_write(A.UC_ARM64_REG_TPIDR_EL0, ZERO + SIZE[ZERO] - PAGE)
        mu.hook_add(U.UC_HOOK_CODE, self._outside, begin=TRAP, end=TRAP + SIZE[TRAP])
        self.touched = set()
        for first, end in self.tracked:
            mu.hook_add(U.UC_HOOK_MEM_WRITE, self._written, begin=first, end=end - 1)
        self.free, self.sizes, self.top, self.bench = {}, {}, HEAP, BENCH
        self.locks, self.recursive = {}, set()
        self.own = library(self)
        self.states, self.changed_code, self.given = [], {}, []             # what back() leads to, and what has changed since then: code, and memory given out
        self.most = 20_000_000                                              # instructions in one call: more than that has no end

    def _link(self, image):
        f, put = image.f, struct.Struct("<Q").pack_into
        for lo, hi in image.relocations:
            for at, info, add in struct.iter_unpack("<QQq", f.read(lo, hi - lo)):
                kind, number = info & 0xFFFFFFFF, info >> 32
                if kind == 1027:                                            # RELATIVE
                    put(image.data, at - image.data_at, image.base + add)
                    continue
                if kind in (1030, 1031):                                    # a thread's own memory; the few functions that use it get a zeroed place
                    put(image.data, at - image.data_at, 0)
                    continue
                need(kind in (257, GLOB_DAT, JUMP_SLOT), "a relocation of kind %d" % kind)
                name, what, _, section, value, _ = struct.unpack("<IBBHQQ", f.read(f.symtab + 24 * number, 24))
                name = f.read(f.strtab + name, 512).split(b"\0")[0].decode()
                if section:
                    to = image.base + value
                elif name in self.lib.names:
                    to = LIB + self.lib.names[name][0]
                else:
                    to = self._elsewhere(name, what & 15)
                put(image.data, at - image.data_at, to + add)

    def _elsewhere(self, name, what):
        """The place that stands for a name in neither file: data (kind 1) leads to zeros, anything else to a word that runs the stand-in."""
        if name not in self.numbers:
            self.numbers[name] = len(self.outside)
            self.outside.append(name)
        return ZERO + 64 * self.numbers[name] if what == 1 else TRAP + 16 * self.numbers[name]

    # -------------------------------------------------------- registers and memory
    def r(self, k):
        return self.mu.reg_read(X[k])

    def w(self, k, v):
        self.mu.reg_write(X[k], v & MASK)

    def read(self, at, n):
        return bytes(self.mu.mem_read(at, n))

    def u32(self, at):
        return struct.unpack("<I", self.read(at, 4))[0]

    def u64(self, at):
        return struct.unpack("<Q", self.read(at, 8))[0]

    def text(self, at):
        out = b""
        while b"\0" not in out:
            out += self.read(at + len(out), 64 - (at + len(out)) % 64)
        return out.split(b"\0")[0].decode("latin1")

    def write(self, at, data):
        if data:
            if not STACK <= at < STACK + SIZE[STACK]:                       # the stack is not put back between two cases
                need(any(first <= at and at + len(data) <= end for first, end in self.tracked), "%s is written to" % self.where(at))
                self.touched.update(range(at // PAGE, (at + len(data) - 1) // PAGE + 1))
            self.mu.mem_write(at, bytes(data))

    def w32(self, at, *v):
        self.write(at, struct.pack("<%dI" % len(v), *(x & 0xFFFFFFFF for x in v)))

    def w64(self, at, *v):
        self.write(at, struct.pack("<%dQ" % len(v), *(x & MASK for x in v)))

    def _written(self, mu, kind, at, size, value, _):
        self.touched.add(at // PAGE)
        self.touched.add((at + size - 1) // PAGE)

    def code(self, at, data):
        """Changes what runs. The first content is noted, and put back by back()."""
        for k in range(0, len(data), 4):
            self.changed_code.setdefault(at + k, self.read(at + k, 4))
        self.mu.mem_write(at, bytes(data))
        self.mu.ctl_remove_cache(at, at + len(data))

    # -------------------------------------------------------- memory that is given out
    def new(self, n):
        size = max(n + 31 & -32, 32)
        free = self.free.setdefault(size, [])
        if free:
            at = heapq.heappop(free)
        else:
            at, self.top = self.top, self.top + size
            need(self.top <= HEAP + SIZE[HEAP], "%d bytes: no memory left" % n)
        self.given.append((at, 0))
        self.sizes[at] = size
        self.write(at, bytes(size))
        return at

    def gone(self, at):
        if at:
            need(at in self.sizes, "%#x is given back, but it was not given out" % at)
            size = self.sizes.pop(at)
            self.given.append((at, size))
            heapq.heappush(self.free[size], at)
            self.write(at, bytes(size))                                     # what was in it is nobody's any more

    def lend(self, n, data=b""):
        """Memory for a case's own use: what a call is given."""
        at, self.bench = self.bench, self.bench + (n + 63 & -64)
        need(self.bench <= BENCH + SIZE[BENCH], "the bench is full")
        self.write(at, data.ljust(n, b"\0"))
        return at

    # -------------------------------------------------------- one state for every case
    def keep(self):
        """From here on, back() leads to this state, until forget()."""
        self.states.append(([(a, self.read(a, b - a)) for a, b in self.tracked], {k: list(v) for k, v in self.free.items()}, self.top, self.bench, dict(self.locks),
                            set(self.recursive), (self.touched, self.changed_code, self.given)))
        self.touched, self.changed_code, self.given = set(), {}, []

    def forget(self):
        """back() leads to the state kept before the last one again."""
        touched, code, given = self.states.pop()[-1]
        self.touched, self.changed_code, self.given = self.touched | touched, {**self.changed_code, **code}, given + self.given

    def page(self, n):
        """The page as it was at keep()."""
        at = n * PAGE
        first, data = next(x for x in self.states[-1][0] if x[0] <= at < x[0] + len(x[1]))
        return data[at - first:at - first + PAGE]

    def memory(self):
        """What has changed since keep(): {page: content}, without the bench and without pages that are as before."""
        now = {n: self.read(n * PAGE, PAGE) for n in self.touched if not BENCH <= n * PAGE < BENCH + SIZE[BENCH]}
        return {n: data for n, data in now.items() if data != self.page(n)}

    def back(self):
        for n in self.touched:
            self.mu.mem_write(n * PAGE, self.page(n))
        for at, data in self.changed_code.items():
            self.mu.mem_write(at, data)
            self.mu.ctl_remove_cache(at, at + 4)
        for at, size in reversed(self.given):
            if size:
                self.sizes[at] = size
            else:
                del self.sizes[at]
        _, free, self.top, self.bench, locks, recursive, _ = self.states[-1]
        self.free, self.locks, self.recursive = {k: list(v) for k, v in free.items()}, dict(locks), set(recursive)
        self.touched.clear()
        self.changed_code.clear()
        self.given.clear()

    # -------------------------------------------------------- running
    def _outside(self, mu, at, size, _):
        name = self.outside[(at - TRAP) // 16]
        need(name in self.own, "%s has no stand-in (called from %s)" % (name, self.where(self.r(30))))
        v = self.own[name]()
        if v is not None:
            self.w(0, int(v))

    def where(self, at):
        return "appFw.so %#x" % (at - APP) if APP <= at < LIB else "libmpr.so %#x" % (at - LIB) if LIB <= at < TRAP else "%#x" % at

    def instead(self, at, f):
        """f() in the place of the function at this address."""
        def run(mu, *_):
            v = f()
            if v is not None:
                self.w(0, int(v))
            mu.reg_write(PC, self.r(30))
        return self.mu.hook_add(U.UC_HOOK_CODE, run, begin=at, end=at)

    def seen(self, at, f):
        """f() whenever the function at this address begins; it runs all the same."""
        return self.mu.hook_add(U.UC_HOOK_CODE, lambda *_: f(), begin=at, end=at)

    def call(self, at, *arguments, until=STOP):
        """Runs from `at` until it comes back (or to `until`). Gives x0. The registers a function must keep are looked at, and that no lock is left."""
        top = STACK + SIZE[STACK] - 0x10000
        for k in range(31):
            self.w(k, 0x0BAD000000000000 + k * 0x101)
        for k, v in enumerate(arguments):
            self.w(k, v)
        self.w(30, STOP)
        self.mu.reg_write(SP, top)
        held = dict(self.locks)
        try:
            self.mu.emu_start(at, until, count=self.most)
        except U.UcError as e:
            raise Wrong("%s at %s, called from %s; x0 to x3: %s" % (e, self.where(self.mu.reg_read(PC)), self.where(self.r(30)), [hex(self.r(k)) for k in range(4)])) from None
        need(self.mu.reg_read(PC) == until, "%s has no end" % self.where(at))
        if until == STOP:
            need(self.mu.reg_read(SP) == top and all(self.r(k) == 0x0BAD000000000000 + k * 0x101 for k in range(19, 30)), "%s: a register is not kept" % self.where(at))
        need(self.locks == held, "%s: a lock is left behind" % self.where(at))
        return self.r(0)


# ------------------------------------------------------------ the libraries outside

def primes(n=1 << 18):
    sieve = bytearray([1]) * n
    sieve[:2] = b"\0\0"
    for k in range(2, math.isqrt(n) + 1):
        if sieve[k]:
            sieve[k * k::k] = bytes(len(range(k * k, n, k)))
    return [k for k in range(n) if sieve[k]]


PRIMES = primes()


def to_quad(x):
    """A number as a 128-bit float."""
    x = Fraction(x)
    if not x:
        return 0
    sign, x = x < 0, abs(x)
    e = x.numerator.bit_length() - x.denominator.bit_length()
    e -= Fraction(2) ** e > x
    return int(sign) << 127 | (e + 16383) << 112 | int((x / Fraction(2) ** e - 1) * (1 << 112))


def from_quad(q):
    e = q >> 112 & 0x7FFF
    return (-1 if q >> 127 else 1) * (1 + Fraction(q & (1 << 112) - 1, 1 << 112)) * Fraction(2) ** (e - 16383) if e else Fraction(0)


def library(P):
    """{name: stand-in}. A stand-in reads its arguments from the registers and gives x0, or None to leave it."""
    r, w, read, write, u32, u64, w32, w64, new, gone = P.r, P.w, P.read, P.write, P.u32, P.u64, P.w32, P.w64, P.new, P.gone
    own = {}

    def stands_for(*names):
        def add(f):
            own.update(dict.fromkeys(names, f))
            return f
        return add

    # memory
    @stands_for("memcpy", "memmove")
    def memcpy():
        write(r(0), read(r(1), r(2)) if r(2) else b"")

    @stands_for("memset")
    def memset():
        write(r(0), bytes([r(1) & 255]) * r(2))

    @stands_for("memcmp")
    def memcmp():
        a, b = (read(r(k), r(2)) if r(2) else b"" for k in (0, 1))
        return (a > b) - (a < b)

    own.update(dict.fromkeys(("malloc", "_Znwm", "_Znam"), lambda: new(r(0))), calloc=lambda: new(r(0) * r(1)))
    own.update(dict.fromkeys(("free", "_ZdlPv", "_ZdaPv", "_ZdlPvm", "_ZdaPvm"), lambda: gone(r(0))))

    # text
    own["strlen"] = lambda: len(P.text(r(0)))

    @stands_for("strcmp")
    def strcmp():
        a, b = P.text(r(0)), P.text(r(1))
        return (a > b) - (a < b)

    @stands_for("strncpy")
    def strncpy():
        write(r(0), P.text(r(1)).encode("latin1")[:r(2)].ljust(r(2), b"\0"))

    # std::string: {where the text is, its length, 16 bytes that hold a short text or the room of a long one}
    content = lambda s: read(u64(s), u64(s + 8)) if u64(s + 8) else b""

    def begin(s):
        w64(s, s + 16, 0)

    def dispose(s):
        if u64(s) != s + 16:
            gone(u64(s))

    def put(s, text):
        old = u64(s)
        room = 15 if old == s + 16 else u64(s + 16)
        if len(text) > room:
            at = new(max(len(text), 2 * room) + 1)
            dispose(s)
            w64(s, at)
            w64(s + 16, max(len(text), 2 * room))
        write(u64(s), text + b"\0")
        w64(s + 8, len(text))

    @stands_for(STRING + "9_M_createERmm")
    def create():
        wanted, old = u64(r(1)), r(2)
        if old < wanted < 2 * old:
            wanted = 2 * old
            w64(r(1), wanted)
        return new(wanted + 1)

    @stands_for(STRING + "13_S_copy_charsEPcPKcS7_", STRING + "13_S_copy_charsEPcS5_S5_")
    def copy_chars():
        write(r(0), read(r(1), r(2) - r(1)) if r(2) > r(1) else b"")

    own[STRING + "10_M_disposeEv"] = lambda: dispose(r(0))
    own[STRING + "9_M_appendEPKcm"] = lambda: put(r(0), content(r(0)) + (read(r(1), r(2)) if r(2) else b""))
    own[STRING + "9_M_assignERKS4_"] = lambda: put(r(0), content(r(1)))
    own[STRING + "aSEPKc"] = lambda: put(r(0), P.text(r(1)).encode("latin1"))
    own[STRING + "aSEc"] = lambda: put(r(0), bytes([r(1) & 255]))
    own[STRING + "pLEPKc"] = lambda: put(r(0), content(r(0)) + P.text(r(1)).encode("latin1"))

    @stands_for(STRING + "10_M_replaceEmmPKcm")
    def replace():
        t = content(r(0))
        put(r(0), t[:r(1)] + (read(r(3), r(4)) if r(4) else b"") + t[r(1) + r(2):])

    @stands_for(STRING + "C1ERKS4_", STRING + "C2ERKS4_")
    def copied():
        s, text = r(0), content(r(1))
        begin(s)
        put(s, text)

    @stands_for(CSTRING + "6substrEmm")
    def substr():
        s, text = r(8), content(r(0))[r(1):]
        begin(s)
        put(s, text[:r(2)])

    @stands_for(CSTRING + "7compareEPKc")
    def compare():
        a, b = content(r(0)), P.text(r(1)).encode("latin1")
        return (a > b) - (a < b)

    # std::unordered_map
    def buckets(policy, n):
        p = PRIMES[bisect.bisect_left(PRIMES, max(n, 2))]
        w64(policy + 8, int(p * struct.unpack("<f", read(policy, 4))[0]))
        return p

    own["_ZNKSt8__detail20_Prime_rehash_policy11_M_next_bktEm"] = lambda: buckets(r(0), r(1))

    @stands_for("_ZNKSt8__detail20_Prime_rehash_policy14_M_need_rehashEmmm")
    def need_rehash():
        policy, now, have, more = (r(k) for k in range(4))
        load, enough = struct.unpack("<f", read(policy, 4))[0], u64(policy + 8)
        if have + more <= enough:
            w(1, 0)
            return 0
        least = max(have + more, 0 if enough else 11) / load
        if least >= now:
            w(1, buckets(policy, max(int(least) + 1, 2 * now)))
            return 1
        w64(policy + 8, int(now * load))
        w(1, 0)
        return 0

    own["_ZSt11_Hash_bytesPKvmm"] = lambda: zlib.crc32(read(r(0), r(1)) if r(1) else b"", r(2) & 0xFFFFFFFF) * 0x9E3779B97F4A7C15 & MASK

    # numbers with 128 bits, which the maps' sizes are worked out in
    reg, set_reg = P.mu.reg_read, P.mu.reg_write
    own["__floatunditf"] = lambda: set_reg(Q0, to_quad(r(0)))
    own["__extendsftf2"] = lambda: set_reg(Q0, to_quad(struct.unpack("<f", struct.pack("<I", reg(S0)))[0]))
    own["__divtf3"] = lambda: set_reg(Q0, to_quad(from_quad(reg(Q0)) / from_quad(reg(Q1))))
    own["__trunctfdf2"] = lambda: set_reg(D0, struct.unpack("<Q", struct.pack("<d", float(from_quad(reg(Q0)))))[0])

    # std::map: a node is {black, parent, left, right}
    PARENT, LEFT, RIGHT = 8, 16, 24

    def rotate(x, root, down, up):
        y = u64(x + up)
        t = u64(y + down)
        w64(x + up, t)
        if t:
            w64(t + PARENT, x)
        above = u64(x + PARENT)
        w64(y + PARENT, above)
        w64(root if x == u64(root) else above + (down if x == u64(above + down) else up), y)
        w64(y + down, x)
        w64(x + PARENT, y)

    @stands_for("_ZSt29_Rb_tree_insert_and_rebalancebPSt18_Rb_tree_node_baseS0_RS_")
    def insert():
        left, x, p, header = r(0) & 1, r(1), r(2), r(3)
        root = header + PARENT
        w32(x, 0)
        w64(x + PARENT, p, 0, 0)
        w64(p + (LEFT if left else RIGHT), x)
        if left and p == header:
            w64(root, x)
            w64(header + RIGHT, x)
        elif p == u64(header + (LEFT if left else RIGHT)):
            w64(header + (LEFT if left else RIGHT), x)
        while x != u64(root) and not u32(u64(x + PARENT)):
            up = u64(x + PARENT)
            top = u64(up + PARENT)
            a, b = (LEFT, RIGHT) if up == u64(top + LEFT) else (RIGHT, LEFT)
            uncle = u64(top + b)
            if uncle and not u32(uncle):
                w32(up, 1)
                w32(uncle, 1)
                w32(top, 0)
                x = top
                continue
            if x == u64(up + b):
                x = up
                rotate(x, root, a, b)
                up = u64(x + PARENT)
            w32(up, 1)
            w32(top, 0)
            rotate(top, root, b, a)
        w32(u64(root), 1)

    def neighbour(a, b):
        def step():
            x = r(0)
            if a == LEFT and not u32(x) and u64(u64(x + PARENT) + PARENT) == x:                    # one back from the end
                return u64(x + RIGHT)
            if u64(x + a):
                x = u64(x + a)
                while u64(x + b):
                    x = u64(x + b)
                return x
            y = u64(x + PARENT)
            while x == u64(y + a):
                x, y = y, u64(y + PARENT)
            return y if a == LEFT or u64(x + a) != y else x
        return step

    for const in ("P", "PK"):
        own["_ZSt18_Rb_tree_increment%sSt18_Rb_tree_node_base" % const] = neighbour(RIGHT, LEFT)
        own["_ZSt18_Rb_tree_decrement%sSt18_Rb_tree_node_base" % const] = neighbour(LEFT, RIGHT)

    # what a function makes once, at its first call
    own["__cxa_guard_acquire"] = lambda: read(r(0), 1) == b"\0"
    own["__cxa_guard_release"] = lambda: write(r(0), b"\1")

    # locks: {where: how often it is held}, a reader's as well as a writer's
    def take():
        at = r(0)
        need(not P.locks.get(at) or at in P.recursive, "the lock at %s is taken twice, by %s" % (P.where(at), P.where(r(30))))
        P.locks[at] = P.locks.get(at, 0) + 1
        return 0

    def take_to_write():
        """The C library sees that this thread has the lock already, and does not wait for it: EDEADLK. Sony's function for the still pictures does this."""
        return 35 if P.locks.get(r(0)) else take()

    def give():
        at = r(0)
        need(P.locks.get(at), "the lock at %s is given back, but nobody has it" % P.where(at))
        P.locks[at] -= 1
        if not P.locks[at]:
            del P.locks[at]
        return 0

    own.update(dict.fromkeys(("pthread_rwlock_rdlock", "pthread_mutex_lock"), take), pthread_rwlock_wrlock=take_to_write)
    own.update(dict.fromkeys(("pthread_rwlock_unlock", "pthread_mutex_unlock"), give))
    kinds = {}

    @stands_for("pthread_mutexattr_settype")
    def kind():
        kinds[r(0)] = r(1)
        return 0

    @stands_for("pthread_mutex_init")
    def mutex():
        if r(1) and kinds.get(r(1)) == 1:                                   # PTHREAD_MUTEX_RECURSIVE
            P.recursive.add(r(0))
        return 0

    # Sony's messages from one thread to another: the memory is free again as if the other thread had read them
    @stands_for("osal_valloc_msg_wait")
    def message():
        w64(r(1), new(r(2)))
        return 0

    own.update(dict.fromkeys(("osal_snd_msg", "osal_snd_sync_msg"), lambda: gone(r(1)) or 0), osal_free_msg=lambda: gone(r(0)) or 0)
    own["osal_thread_id"] = lambda: 1

    # nothing to do here: what is made once and needs no filling, what tidies up when the program ends, a wish to wake somebody, a line for the log, and the
    # request for a place to put trace lines, which gets none
    own.update(dict.fromkeys(("pthread_mutexattr_init", "pthread_mutexattr_destroy", "pthread_rwlock_init", "pthread_cond_init", "pthread_condattr_init",
                              "pthread_condattr_setclock", "pthread_cond_signal", "pthread_cond_broadcast", "_ZNSt18condition_variableC1Ev", "_ZNSt8ios_base4InitC1Ev",
                              "__cxa_atexit", "osal_set_msg_src", "osal_snd_sync_direct", "printf", "putchar", "puts", "vsnprintf"), lambda: 0))
    return own
