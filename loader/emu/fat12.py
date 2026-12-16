# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

"""fat12.py: the camera's /etc partition as an image, and a checker of it (ArcaneLantern Boot, milestone M3, 2026-12-07).

nflasha10 on the A7 IV (and the FX2): 12 MiB, FAT12, 512-byte sectors, 32 sectors (16 KiB) per cluster, ONE FAT (uc_mkfs.elf runs
`mkdosfs -f 1 -s ...`). make() lays down such an empty volume; check() walks it as dosfsck would and says what is wrong:
  lost       clusters marked in use in the FAT that no file or folder reaches (what makes the camera's fserr.sh end 1: Sony's
             im.elf then unmounts the partition and runs dosfsck -Y, which frees them)
  cross      clusters reached by two files
  bad_chain  a chain that runs into a free cluster, out of range, or round in a loop
  short      a file whose chain is shorter than its size needs (what a hook "cut short" is)
  long       a file whose chain is longer than its size needs (its tail clusters are counted as lost by fserr.sh)
and gives every file's path, size and bytes (to compare a file with what it should hold).
Python's own library only. Written for the loader's emulation (sandbox.py); tested by its self-check at the bottom.
"""
import struct

SECTOR, SPC, SIZE, ROOT_ENTRIES = 512, 32, 12 * 1024 * 1024, 512
CLUSTER = SECTOR * SPC


def make(size=SIZE, spc=SPC, label=b"WORK       "):
    """An empty FAT12 volume: boot sector, one FAT, the root folder, the data area."""
    total = size // SECTOR
    reserved, nfats = 1, 1
    root_secs = ROOT_ENTRIES * 32 // SECTOR
    clusters = (total - reserved - root_secs) // spc            # first guess, the FAT's own size taken off below
    fat_secs = ((clusters + 2) * 3 // 2 + SECTOR - 1) // SECTOR
    clusters = (total - reserved - nfats * fat_secs - root_secs) // spc
    assert clusters < 4085, "too many clusters for FAT12"
    b = bytearray(size)
    bs = bytearray(SECTOR)
    bs[0:3] = b"\xeb\x3c\x90"
    bs[3:11] = b"mkdosfs "
    struct.pack_into("<HBHBHHBHHHII", bs, 11, SECTOR, spc, reserved, nfats, ROOT_ENTRIES, total if total < 65536 else 0, 0xF8, fat_secs, 32, 64, 0,
                     total if total >= 65536 else 0)
    bs[36] = 0x80
    bs[38] = 0x29
    struct.pack_into("<I", bs, 39, 0x12345678)
    bs[43:54] = label
    bs[54:62] = b"FAT12   "
    bs[510:512] = b"\x55\xaa"
    b[0:SECTOR] = bs
    fat = reserved * SECTOR
    b[fat:fat + 3] = b"\xf8\xff\xff"
    return bytes(b)


def geometry(img):
    bps, spc, reserved, nfats, root_entries, total16, _, fat_secs = struct.unpack_from("<HBHBHHBH", img, 11)
    total = total16 or struct.unpack_from("<I", img, 32)[0]
    root = (reserved + nfats * fat_secs) * bps
    data = root + root_entries * 32
    clusters = (total * bps - data) // (bps * spc)
    return {"bps": bps, "spc": spc, "cs": bps * spc, "fat": reserved * bps, "fat_bytes": fat_secs * bps, "root": root, "root_entries": root_entries,
            "data": data, "clusters": clusters}


def fat_get(img, g, n):
    o = g["fat"] + n * 3 // 2
    v = img[o] | img[o + 1] << 8
    return v >> 4 if n & 1 else v & 0xFFF


def _entries(raw):
    lfn = []
    for k in range(0, len(raw), 32):
        e = raw[k:k + 32]
        if e[0] == 0:
            return
        if e[0] == 0xE5:
            lfn = []
            continue
        if e[11] == 0x0F:
            lfn.insert(0, e)
            continue
        name = e[0:8].rstrip(b" ").decode("latin-1")
        ext = e[8:11].rstrip(b" ").decode("latin-1")
        short = name + ("." + ext if ext else "")
        if e[12] & 0x08:
            short = short.lower() if not ext else name.lower() + ("." + ext.lower() if e[12] & 0x10 else "." + ext)
        if lfn:
            chars = b"".join(x[1:11] + x[14:26] + x[28:32] for x in lfn)
            long_name = chars.decode("utf-16-le", "replace").split("\x00")[0].rstrip("\uffff")
        else:
            long_name = short
        lfn = []
        yield long_name, e[11], struct.unpack_from("<H", e, 26)[0], struct.unpack_from("<I", e, 28)[0]


def check(img):
    g = geometry(img)
    cs, n = g["cs"], g["clusters"]
    owner, out = {}, {"lost": [], "cross": [], "bad_chain": [], "short": [], "long": [], "files": {}, "dirs": []}

    def chain(first, who):
        got, c, seen = [], first, set()
        while 2 <= c < n + 2:
            if c in seen:
                out["bad_chain"].append(who)
                break
            seen.add(c)
            if c in owner:
                out["cross"].append((who, owner[c]))
            owner[c] = who
            got.append(c)
            v = fat_get(img, g, c)
            if v >= 0xFF8:
                return got
            if v == 0 or v == 0xFF7:
                out["bad_chain"].append(who)
                return got
            c = v
        if c not in (0,) and not got:
            out["bad_chain"].append(who)
        elif got and not (2 <= c < n + 2):
            out["bad_chain"].append(who)
        return got

    def data_of(clusters, size):
        b = b"".join(img[g["data"] + (c - 2) * cs:g["data"] + (c - 1) * cs] for c in clusters)
        return b[:size]

    def walk(raw, path):
        for name, attr, first, size in _entries(raw):
            if attr & 0x08 or name in (".", ".."):
                continue
            p = path + "/" + name
            if attr & 0x10:
                out["dirs"].append(p)
                cl = chain(first, p)
                walk(data_of(cl, len(cl) * cs), p)
            else:
                cl = chain(first, p) if first else []
                need = (size + cs - 1) // cs
                if len(cl) < need:
                    out["short"].append(p)
                elif len(cl) > need:
                    out["long"].append(p)
                out["files"][p] = (size, data_of(cl, size))
    walk(img[g["root"]:g["data"]], "")
    for c in range(2, n + 2):
        if fat_get(img, g, c) not in (0, 0xFF7) and c not in owner:
            out["lost"].append(c)
    out["free"] = sum(1 for c in range(2, n + 2) if fat_get(img, g, c) == 0)
    out["clusters"] = n
    return out


def sound(r):
    return not (r["lost"] or r["cross"] or r["bad_chain"] or r["short"] or r["long"])


if __name__ == "__main__":
    img = make()
    g = geometry(img)
    r = check(img)
    assert g["cs"] == 16384 and 700 < g["clusters"] < 768 and sound(r) and r["free"] == g["clusters"], (g, r)
    print("fat12 self-check: an empty 12 MiB FAT12 volume, %d clusters of %d bytes, sound" % (g["clusters"], g["cs"]))
