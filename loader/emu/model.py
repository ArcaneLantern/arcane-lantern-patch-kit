# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

"""model.py: the camera application's memory, made from one body's own files, for the loader's emulation (emu.py). Nothing here
touches a camera.

The body's facts come from the catalogue (`catalogue/cameras/<MODEL>/<FW>/platform.json`, its files by SHA-256 through
`firmware.toml`), the files from its extracted update. The model maps, as the camera's dynamic loader does:
  im.elf         at the addresses its program headers give (it is not position-independent); the bytes after each segment's file
                 part zero, as the loader leaves them (the stub and the status block go there);
  appFw.so       each loadable segment at BASE, from the file, its permissions from the headers; its relative relocations
                 (R_AARCH64_RELATIVE, in the table its dynamic section names) applied: the word at each place is BASE + the
                 relocation's addend, as the dynamic loader leaves it (a card's pointer records name such words). Relocations that
                 name a symbol are not modelled: their words keep the file's bytes;
  libMWF.so      at MWF, its two GOT words that MonExecUserFunc loads (fpUserFunc, argUserFunc) relocated as the dynamic loader does;
  libsencore.so  its code at SEN (the gate finds it in the maps and checks its three functions).
  maps           the camera application's own maps (std::map<int, int>, libstdc++'s red-black tree) that the card's TREE records name,
                 as its start-up builds them: in an anonymous region at HEAP, one node per key the records name, holding the value the
                 record expects there (its old value), and the map's root in its container in appFw.so's data (seed_maps). Only those
                 keys: the rest of each map, and the tree's colours, are not modelled, and the loader reads neither.
  states         the camera's state words that the card's choice records read (a WHEN record of a choice: the NTSC/PAL Selector's word for
                 the A7 IV's NTSC and PAL menus), where the file leaves them zero for the start-up to fill: they hold the first module's
                 bytes of that choice, as a camera set to that state holds them (seed_states); emu.py tries the other states on the reference.
The same layout goes to the stand-in (stand_in.c: layout.bin, pages.bin) and to the reference interpreter (reference.py: the maps text
and the pages it asks for), so the two see one memory. Python's own library only.
"""

import struct

PAGE = 0x1000
BASE = 0x7F783A5000                       # appFw.so (any free place: the gate finds every file in the maps)
MWF = 0x7FA81BD000                        # libMWF.so
SEN = 0x7FA6000000                        # libsencore.so
HEAP = 0x7F90000000                       # the maps' nodes (anonymous, as the application's heap is to the loader)
NODE = 0x28                               # a node of std::map<int, int>: colour, parent, left, right (8 bytes each), key, value
KIND = {"appFw.so": 1, "im.elf": 2, "libMWF.so": 3, "libsencore.so": 4}
PATH = {"appFw.so": "/usr/lib/appFw.so", "im.elf": "/emu/real/im.elf", "libMWF.so": "/usr/lib/libMWF.so", "libsencore.so": "/usr/lib/libsencore.so"}


def h(v):
    return int(v, 16)


def phdrs(b):
    """(type, flags, offset, vaddr, filesz, memsz) of each program header of a 64-bit little-endian ELF."""
    assert b[:4] == b"\x7fELF" and b[4] == 2 and b[5] == 1, "not a 64-bit little-endian ELF"
    phoff, phentsize, phnum = struct.unpack_from("<Q", b, 0x20)[0], struct.unpack_from("<H", b, 0x36)[0], struct.unpack_from("<H", b, 0x38)[0]
    out = []
    for i in range(phnum):
        t, fl, off, va, _pa, fsz, msz, _al = struct.unpack_from("<IIQQQQQQ", b, phoff + i * phentsize)
        out.append((t, fl, off, va, fsz, msz))
    return out


def perms(flags):
    return ("r" if flags & 4 else "-") + ("w" if flags & 2 else "-") + ("x" if flags & 1 else "-") + "p"


def prot(p):
    return (1 if p[0] == "r" else 0) | (2 if p[1] == "w" else 0) | (4 if p[2] == "x" else 0)


class Mem:
    """The camera application's memory as far as a bundle reaches it: regions (for /proc/<pid>/maps) and pages made on first touch."""

    def __init__(self):
        self.regions = []                    # [lo, hi, perms, file offset, path, kind, source bytes or None]
        self.pages = {}

    def add(self, lo, hi, p, foff, path, kind, src=None):
        assert lo % PAGE == 0 and hi % PAGE == 0 and lo < hi
        assert not any(lo < r[1] and r[0] < hi for r in self.regions), "regions overlap at %#x" % lo
        self.regions.append([lo, hi, p, foff, path, kind, src])

    def region(self, a):
        return next((r for r in self.regions if r[0] <= a < r[1]), None)

    def page(self, a):
        a &= ~(PAGE - 1)
        if a in self.pages:
            return self.pages[a]
        r = self.region(a)
        if r is None:
            return None
        src = r[6]
        if src is None:
            b = bytearray(PAGE)
        else:
            o = r[3] + (a - r[0])
            b = bytearray(src[o:o + PAGE].ljust(PAGE, b"\0"))
        self.pages[a] = b
        return b

    def write(self, a, data):
        for k, v in enumerate(data):
            self.page(a + k)[(a + k) & (PAGE - 1)] = v

    def read(self, a, n):
        return bytes(self.page(a + k)[(a + k) & (PAGE - 1)] for k in range(n))

    def maps_text(self):
        lines = []
        for lo, hi, p, foff, path, _k, _s in sorted(self.regions):
            dev = "fc:8f" if path else "00:00"
            lines.append(("%010x-%010x %s %08x %s %-10d" % (lo, hi, p, foff, dev, 0) + ("                          " + path if path else "")).rstrip() + "\n")
        return "".join(lines).encode()

    def copy(self):
        m = Mem()
        m.regions = [list(r) for r in self.regions]
        m.pages = {a: bytearray(b) for a, b in self.pages.items()}
        return m

    def with_slots(self, code, data, data_len=0x100000):
        """The model with the two slots the loader's stub maps (anonymous: a code slot of 64 KiB, a data slot of `data_len`)."""
        m = self.copy()
        m.add(code, code + 0x10000, "r-xp", 0, "", 0)
        m.add(data, data + data_len, "rw-p", 0, "", 0)
        return m


def _segments(mem, name, b, base):
    """Each loadable segment of the file `b` at `base` + its address, as the dynamic loader maps it: the file's pages; where the segment
    holds more memory than file (its bss), the rest of its last file page zero and any further pages anonymous; the part the
    relocation-read-only header names (PT_GNU_RELRO) read only."""
    ph = phdrs(b)
    relro = [(base + (va & ~(PAGE - 1)), base + ((va + msz) & ~(PAGE - 1))) for t, _f, _o, va, _fs, msz in ph if t == 0x6474E552]
    for t, fl, off, va, fsz, msz in ph:
        if t != 1:
            continue
        lo = base + (va & ~(PAGE - 1))
        fend = base + ((va + fsz + PAGE - 1) & ~(PAGE - 1))
        mend = base + ((va + msz + PAGE - 1) & ~(PAGE - 1))
        foff = off & ~(PAGE - 1)
        cuts = sorted({lo, fend} | {x for r in relro for x in r if lo < x < fend})
        for a, z in zip(cuts, cuts[1:]):
            p = perms(fl)
            if any(r0 <= a and z <= r1 for r0, r1 in relro):
                p = p[0] + "-" + p[2:]
            mem.add(a, z, p, foff + (a - lo), PATH[name], KIND[name], b)
        if msz > fsz:
            end = base + va + fsz
            if end % PAGE:
                pg = mem.page(end)
                for x in range(end, (end + PAGE) & ~(PAGE - 1)):
                    pg[x & (PAGE - 1)] = 0
            if mend > fend:
                mem.add(fend, mend, perms(fl), 0, "", 0)


def build(body, files):
    """The model of one body. `body`: its facts as loader/build.py's load_body gives them; `files`: {name: bytes} of im.elf,
    appFw.so, libMWF.so, libsencore.so. Returns the model."""
    inj = body["inject"]
    mem = Mem()
    _segments(mem, "im.elf", files["im.elf"], 0)
    _segments(mem, "appFw.so", files["appFw.so"], BASE)
    _relocate(mem, files["appFw.so"], BASE)
    _segments(mem, "libMWF.so", files["libMWF.so"], MWF)
    for key in ("got_fp", "got_arg"):                                     # the two GOT words, relocated
        mem.write(MWF + h(inj[key]["word"]), struct.pack("<Q", MWF + h(inj[key]["value"])))
    sen = files["libsencore.so"]
    t, fl, off, va, fsz, msz = next(p for p in phdrs(sen) if p[0] == 1)
    mem.add(SEN + (va & ~(PAGE - 1)), SEN + ((va + fsz + PAGE - 1) & ~(PAGE - 1)), perms(fl), off & ~(PAGE - 1), PATH["libsencore.so"], KIND["libsencore.so"], sen)
    # what the gate's facts say must be there: the stub's place in an executable page of im.elf, the status block in a writable one
    s, st = mem.region(h(inj["stub_at"])), mem.region(h(inj["status_at"]))
    assert s and s[4] == PATH["im.elf"] and s[2][2] == "x", "the stub's place is not in im.elf's code"
    assert st and st[4] == PATH["im.elf"] and st[2][1] == "w", "the status block is not in im.elf's writable data"
    assert mem.read(h(inj["stub_at"]), h(inj["stub_tail_to"]) - h(inj["stub_at"])) == bytes(h(inj["stub_tail_to"]) - h(inj["stub_at"])), "the stub's place is not zero"
    return mem


def _relocate(mem, b, base):
    """The file's relative relocations (R_AARCH64_RELATIVE) at `base`, as the dynamic loader applies them: the table from the
    dynamic section (DT_RELA, DT_RELASZ, DT_RELAENT), each place's word set to base + its addend. Returns how many."""
    ph = phdrs(b)
    loads = [(va, va + fsz, off) for t, _f, off, va, fsz, _m in ph if t == 1]
    foff = lambda v: next(off + v - lo for lo, hi, off in loads if lo <= v < hi)  # noqa: E731
    dyn = next(((off, fsz) for t, _f, off, _va, fsz, _m in ph if t == 2), None)
    if dyn is None:
        return 0
    tags = {}
    for tag, val in struct.iter_unpack("<qQ", b[dyn[0]:dyn[0] + dyn[1] - dyn[1] % 16]):
        if tag == 0:
            break
        tags.setdefault(tag, val)
    if 7 not in tags:
        return 0
    assert tags.get(9, 24) == 24, "a RELA entry that is not 24 bytes"
    start = foff(tags[7])
    n = 0
    for r_off, r_info, r_add in struct.iter_unpack("<QQq", b[start:start + tags[8]]):
        if r_info & 0xFFFFFFFF != 1027:                                     # R_AARCH64_RELATIVE only
            continue
        a = base + r_off
        word = struct.pack("<Q", (base + r_add) & 0xFFFFFFFFFFFFFFFF)
        if a & (PAGE - 1) <= PAGE - 8:
            mem.page(a)[a & (PAGE - 1):(a & (PAGE - 1)) + 8] = word
        else:
            mem.write(a, word)
        n += 1
    return n


def seed_maps(mem, modules):
    """Put in the model the maps the modules' TREE records name (see the header). Returns {container address in appFw.so: [keys]}."""
    maps = {}
    for m in modules:
        for o in m["ops"]:
            if o["op"] == "tree" and o.get("space") == "app" and o.get("file") == "appFw.so":
                keys = maps.setdefault(h(o["addr"]) if isinstance(o["addr"], str) else o["addr"], {})
                keys.setdefault(int(o["key"]), int(o["old"]) & 0xFFFFFFFF)
    if not maps:
        return {}
    need = sum(len(k) for k in maps.values()) * NODE
    mem.add(HEAP, HEAP + ((need + PAGE - 1) // PAGE) * PAGE, "rw-p", 0, "", 0)
    at = [HEAP]

    def node(keys, parent):                                               # a balanced tree of the sorted keys; returns the root's address
        if not keys:
            return 0
        mid = len(keys) // 2
        n = at[0]
        at[0] += NODE
        left, right = node(keys[:mid], n), node(keys[mid + 1:], n)
        k, v = keys[mid]
        mem.write(n, struct.pack("<IIQQQiI", 1, 0, parent, left, right, k, v))
        return n

    for container, keys in sorted(maps.items()):
        header = BASE + container + 8                                     # the header node inside the container (colour, root, leftmost, rightmost)
        order = sorted((k if k < 0x80000000 else k - 0x100000000, v) for k, v in keys.items())
        root = node(order, header)
        lo, hi = root, root
        while struct.unpack("<Q", mem.read(lo + 0x10, 8))[0]:
            lo = struct.unpack("<Q", mem.read(lo + 0x10, 8))[0]
        while struct.unpack("<Q", mem.read(hi + 0x18, 8))[0]:
            hi = struct.unpack("<Q", mem.read(hi + 0x18, 8))[0]
        mem.write(header, struct.pack("<IIQQQQ", 0, 0, root, lo, hi, len(order)))
    return {c: sorted(k) for c, k in maps.items()}


def choice_places(modules):
    """{choice: [(module name, appFw.so vaddr, bytes)]} of the modules' WHEN records that name a choice, in card order."""
    out = {}
    for m in modules:
        for o in m["ops"]:
            if o["op"] == "when" and o.get("choice") and o.get("space") == "app" and o.get("file") == "appFw.so":
                out.setdefault(o["choice"], []).append((m["name"], h(o["addr"]) if isinstance(o["addr"], str) else o["addr"], bytes.fromhex(o["bytes"])))
    return out


def seed_states(mem, modules, pick=None):
    """Put in the model the state words of the modules' choices that the file leaves for the start-up (see the header): a choice whose
    places all lie in zero-filled memory (not the file's bytes) and hold none of its modules' bytes gets the bytes of the module `pick`
    names for it ({choice: module name}), else its first module's. Returns {choice: the module name seeded}."""
    seeded = {}
    for ch, recs in choice_places(modules).items():
        places = {(a, len(b)) for _n, a, b in recs}
        if not all(mem.region(BASE + a) is not None and mem.region(BASE + a)[6] is None for a, _n in places):
            continue                                                      # the file's own bytes: as the camera has them
        if any(mem.read(BASE + a, len(b)) == b for _n, a, b in recs):
            continue
        name = (pick or {}).get(ch, recs[0][0])
        for n, a, b in recs:
            if n == name:
                mem.write(BASE + a, b)
        seeded[ch] = name
    return seeded


def layout(mem):
    """layout.bin for the stand-in: (address, length, file offset, protection, kind) per region; and pages.bin: every page the model
    holds that is not the file's own bytes (the zeroed tails, the relocated GOT words)."""
    regions = b"".join(struct.pack("<QQQII", lo, hi - lo, foff, prot(p), k) for lo, hi, p, foff, _path, k, _s in sorted(mem.regions))
    pages = b""
    for a in sorted(mem.pages):
        r = mem.region(a)
        src = r[6]
        own = src[r[3] + a - r[0]:r[3] + a - r[0] + PAGE].ljust(PAGE, b"\0") if src is not None else bytes(PAGE)
        if bytes(mem.pages[a]) != own:
            pages += struct.pack("<Q", a) + bytes(mem.pages[a])
    return regions, pages
