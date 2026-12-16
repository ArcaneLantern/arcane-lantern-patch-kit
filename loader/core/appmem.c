// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
/*
 * appmem.c: the space APP: the camera application's memory, seen from another process. ArcaneLantern Boot, session AL2, 2026-12-06.
 * No library, no system call: the caller supplies how to read and write (the gate: pread64 and pwrite64 on /proc/<pid>/mem; the PC
 * tests: a model of that memory) and the text of /proc/<pid>/maps.
 *
 * An address in a bundle is never a run-time address. It is a name of the bundle's name table and a number:
 *   - a mapped file (appFw.so ...): the number is the address the file gives it (the virtual address in its ELF program headers).
 *     Where the file is in memory is read from the list of mappings; where in the file the address lies is read from the ELF
 *     headers of the copy in memory. A place is used only if the mapping that holds it is this file's, at the file offset the
 *     program headers say (or, past the file's bytes, this file's own zero-filled memory).
 *   - a slot (".code", ".data"): memory lent to the loader inside the application; the number is an offset in it.
 * A node of one of the application's maps (a TREE record) has a run-time address that is found by walking the map; it is accepted
 * only in private, writable, non-executable memory that belongs to no file.
 */
#include "appmem.h"

static u32 rd32(const u8 *p) { return (u32)p[0] | ((u32)p[1] << 8) | ((u32)p[2] << 16) | ((u32)p[3] << 24); }
static u64 rd64(const u8 *p) { return (u64)rd32(p) | ((u64)rd32(p + 4) << 32); }
static u32 rd16(const u8 *p) { return (u32)p[0] | ((u32)p[1] << 8); }

static int hex(const char **p, const char *end, u64 *v)
{
    u64 r = 0;
    int n = 0;
    while (*p < end) {
        char c = **p;
        int d = c >= '0' && c <= '9' ? c - '0' : c >= 'a' && c <= 'f' ? c - 'a' + 10 : -1;
        if (d < 0 || n >= 16) break;
        r = r << 4 | (u64)d;
        n++;
        (*p)++;
    }
    *v = r;
    return n > 0;
}

/* The name-table entry whose text is the last part of this path; APP_NO_NAME when none. */
static u32 name_of(const struct app *a, const char *path, const char *end)
{
    const char *b = end;
    while (b > path && b[-1] != '/') b--;
    if (b == path || b == end) return APP_NO_NAME;                         /* not a path with a folder: "[heap]", "" */
    for (u32 i = 0; i < a->n_names; i++) {
        const u8 *n = a->names + i * ALB_N_SIZE;
        u32 k = 0;
        while (b + k < end && k < ALB_N_SIZE - 1 && n[k] && n[k] == (u8)b[k]) k++;
        if (b + k == end && n[k] == 0) return i;
    }
    return APP_NO_NAME;
}

/* One name's ELF program headers, from the copy in memory at its first mapping. */
static int read_loads(struct app *a, u32 name, u64 lo)
{
    u8 h[64], ph[56];
    u64 phoff;
    u32 phnum, n = 0;
    if (a->rd(a->io, lo, h, 64)) return 0;
    if (!(h[0] == 0x7f && h[1] == 'E' && h[2] == 'L' && h[3] == 'F' && h[4] == 2 && h[5] == 1) || rd16(h + 18) != 183) return 0;
    phoff = rd64(h + 32);
    phnum = rd16(h + 56);
    if (rd16(h + 54) != 56 || phnum < 1 || phnum > 32 || phoff > 0x10000) return 0;
    for (u32 i = 0; i < phnum; i++) {
        if (a->rd(a->io, lo + phoff + 56 * i, ph, 56)) return 0;
        if (rd32(ph) != 1) continue;                                       /* PT_LOAD */
        if (n >= APP_LOADS) return 0;
        a->img[name].load[n].flags = rd32(ph + 4);
        a->img[name].load[n].off = rd64(ph + 8);
        a->img[name].load[n].vaddr = rd64(ph + 16);
        a->img[name].load[n].filesz = rd64(ph + 32);
        a->img[name].load[n].memsz = rd64(ph + 40);
        if (a->img[name].load[n].filesz > a->img[name].load[n].memsz || a->img[name].load[n].vaddr + a->img[name].load[n].memsz < a->img[name].load[n].vaddr) return 0;
        n++;
    }
    if (n < 1 || a->img[name].load[0].off != 0) return 0;                  /* the first one starts the file: its mapping is the one with offset 0 */
    a->img[name].n_load = n;
    a->img[name].bias = lo - (a->img[name].load[0].vaddr & ~0xfffULL);
    return 1;
}

int app_open(struct app *a, const char *maps, u64 n)
{
    const char *p = maps, *end = maps + n;
    a->n_maps = 0;
    for (u32 i = 0; i < ALB_MAX_NAMES; i++) { a->img[i].n_load = 0; a->img[i].bias = 0; a->img[i].found = 0; }
    while (p < end) {
        const char *line = p, *eol = p, *q;
        struct app_map m;
        u64 dummy;
        while (eol < end && *eol != '\n') eol++;
        p = eol < end ? eol + 1 : end;
        q = line;
        if (!hex(&q, eol, &m.lo) || q >= eol || *q++ != '-' || !hex(&q, eol, &m.hi) || q + 5 > eol || *q++ != ' ') return APP_E_MAPS;
        m.perms = (q[0] == 'r' ? APP_R : 0) | (q[1] == 'w' ? APP_W : 0) | (q[2] == 'x' ? APP_X : 0) | (q[3] == 'p' ? APP_P : 0);
        q += 4;
        if (q >= eol || *q++ != ' ' || !hex(&q, eol, &m.off) || m.hi <= m.lo) return APP_E_MAPS;
        if (q >= eol || *q++ != ' ' || !hex(&q, eol, &dummy) || q >= eol || *q++ != ':' || !hex(&q, eol, &dummy) || q >= eol || *q++ != ' ') return APP_E_MAPS;
        while (q < eol && *q >= '0' && *q <= '9') q++;                     /* the inode */
        while (q < eol && *q == ' ') q++;
        m.anon = q == eol;
        m.heap = eol - q == 6 && q[0] == '[' && q[1] == 'h' && q[2] == 'e' && q[3] == 'a' && q[4] == 'p' && q[5] == ']';
        m.name = name_of(a, q, eol);
        if (a->n_maps >= APP_MAPS) return APP_E_MAPS;
        a->maps[a->n_maps++] = m;
        if (m.name != APP_NO_NAME && m.off == 0 && !a->img[m.name].found) {
            a->img[m.name].found = 1;
            if (!read_loads(a, m.name, m.lo)) a->img[m.name].found = 2;    /* mapped, but not an ELF file this code can place addresses in */
        } else if (m.name != APP_NO_NAME && m.off == 0) {
            a->img[m.name].found = 2;                                      /* mapped twice from its start: which one is meant cannot be said */
        }
    }
    return APP_OK;
}

static const struct app_map *map_of(const struct app *a, u64 at, u64 len)
{
    for (u32 i = 0; i < a->n_maps; i++)
        if (at >= a->maps[i].lo && at < a->maps[i].hi) return len <= a->maps[i].hi - at ? &a->maps[i] : 0;
    return 0;
}

static int slot_of(const struct app *a, u32 name)
{
    const u8 *n = a->names + name * ALB_N_SIZE;
    if (n[0] != '.') return -1;
    if (n[1] == 'c' && n[2] == 'o' && n[3] == 'd' && n[4] == 'e' && n[5] == 0) return 0;
    if (n[1] == 'd' && n[2] == 'a' && n[3] == 't' && n[4] == 'a' && n[5] == 0) return 1;
    return -1;
}

/* Where a name is: what a pointer "name + offset" adds the offset to. */
int app_base(const struct app *a, u32 name, u64 *base)
{
    int s;
    if (name >= a->n_names) return APP_E_NAME;
    s = slot_of(a, name);
    if (s >= 0) {
        if (!a->slot[s].len) return APP_E_NAME;
        *base = a->slot[s].lo;
        return APP_OK;
    }
    if (a->img[name].found != 1) return APP_E_NAME;
    *base = a->img[name].bias;
    return APP_OK;
}

/* The run-time address of `len` bytes at `addr` of `name`, and what the memory there is (APP_X when it can be executed). */
int app_where(const struct app *a, u32 name, u64 addr, u64 len, u64 *at, u32 *perms)
{
    const struct app_map *m;
    int s;
    if (name >= a->n_names || len < 1) return APP_E_NAME;
    s = slot_of(a, name);
    if (s >= 0) {
        if (!a->slot[s].len || addr > a->slot[s].len || len > a->slot[s].len - addr) return APP_E_RANGE;
        *at = a->slot[s].lo + addr;
        m = map_of(a, *at, len);
        /* a slot is private memory of no file: the code slot readable and executable and not writable, the data slot readable and
         * writable and not executable. Anything else is not the memory that was lent. */
        if (!m || !m->anon || !(m->perms & APP_P) || (m->perms & (APP_R | APP_W | APP_X)) != (s == 0 ? (APP_R | APP_X) : (APP_R | APP_W))) return APP_E_PLACE;
        *perms = m->perms;
        return APP_OK;
    }
    if (a->img[name].found != 1) return APP_E_NAME;
    for (u32 i = 0; i < a->img[name].n_load; i++) {
        u64 v = a->img[name].load[i].vaddr, fs = a->img[name].load[i].filesz, ms = a->img[name].load[i].memsz;
        if (addr < v || addr - v >= ms || len > ms - (addr - v)) continue;
        *at = a->img[name].bias + addr;
        m = map_of(a, *at, len);
        if (!m || !(m->perms & APP_R) || !(m->perms & APP_P)) return APP_E_PLACE;
        if (addr - v + len <= fs) {                                       /* the file's own bytes: this file's mapping, at that file offset */
            if (m->name != name || m->off + (*at - m->lo) != a->img[name].load[i].off + (addr - v)) return APP_E_PLACE;
        } else if (addr - v >= fs) {                                      /* past them: the file's zero-filled memory */
            if (!(m->name == name || m->anon) || !(m->perms & APP_W)) return APP_E_PLACE;
        } else {
            return APP_E_PLACE;                                            /* across the end of the file's bytes: not used */
        }
        *perms = m->perms & ~APP_X;
        if (a->code_hi[name] ? (addr < a->code_hi[name] && addr + len > a->code_lo[name]) : (m->perms & APP_X) != 0) *perms |= APP_X;
        return APP_OK;
    }
    /* core API 4: the zero tail the core names, past a segment that ends inside a page: still the file's mapping, at the file's offset */
    if (a->tail_hi[name] && addr >= a->tail_lo[name] && len <= a->tail_hi[name] - addr) {
        for (u32 i = 0; i < a->img[name].n_load; i++) {
            u64 v = a->img[name].load[i].vaddr, fs = a->img[name].load[i].filesz, ms = a->img[name].load[i].memsz;
            if (fs != ms || v + ms != a->tail_lo[name] || ((v + ms + 0xfff) & ~0xfffULL) != a->tail_hi[name]) continue;
            *at = a->img[name].bias + addr;
            m = map_of(a, *at, len);
            if (!m || m->name != name || m->anon || (m->perms & (APP_R | APP_P)) != (APP_R | APP_P)
                || m->off + (*at - m->lo) != a->img[name].load[i].off + (addr - v)) return APP_E_PLACE;
            *perms = m->perms | APP_X;                                     /* it lies in the code's mapping: code, whatever it holds */
            return APP_OK;
        }
        return APP_E_PLACE;
    }
    return APP_E_RANGE;
}

/* A run-time address found by walking one of the application's maps: private, readable and writable, not executable, of no file. */
int app_heap(const struct app *a, u64 at, u64 len)
{
    const struct app_map *m = map_of(a, at, len);
    if (!m || !(m->anon || m->heap) || (m->perms & (APP_R | APP_W | APP_X | APP_P)) != (APP_R | APP_W | APP_P)) return APP_E_PLACE;
    return APP_OK;
}
