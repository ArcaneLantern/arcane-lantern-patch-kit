/* SPDX-License-Identifier: GPL-3.0-only
 * Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
 *
 * The code block behind the Noise Reduction menu: five new items at the end of Movie Settings (on the FX6 at the end of its own Noise
 * Suppression page). The first turns the camera's whole movie noise reduction off and on again; the four others are its parts, each with
 * On and Off:
 *   0 temporal    the filter that compares a picture with the ones before it
 *   1 luminance   the first pass's brightness noise
 *   2 color       the first pass's color noise
 *   3 high ISO    the second pass, which works at high ISO only
 * Built for one body by nrmenu.py, which writes pool.h from the body's places (bodies/ here for the noise reduction, the Open Gate menu's
 * for the menu) and from the camera's own files.
 *
 * WHAT A CHOICE WRITES. Each part is switched by ONE instruction of the coprocessor's program (cpapp-b.bin), in its RAM: with the change
 * Sony's own code takes the path it has for "off" itself (nrmenu.py names each). Nothing here is a saved setting: the camera keeps some
 * noise reduction tables in its own storage, writes them there at a normal switch-off and loads them again at each start, and a change
 * there would outlive a battery pull. Two exceptions, both towards the camera's own value only: an earlier step of the USB kits set such
 * a saved byte (temporal, color); where it is found the part reads Off, and choosing On puts the camera's value back (pool.h LEFT).
 *
 * WHEN. The items' values are read once per main menu Sony builds (nr_hook) and at each choice, never while Sony's menu asks for a value.
 * The power switch puts the main processor to sleep, and the coprocessor starts again with its own program. Sony's mode change routine
 * runs after every switch-on; its table word points at nr_run, which runs Sony's routine and then writes the chosen parts again. With
 * everything On it writes and reads nothing. After a battery pull the camera and this menu start with everything On.
 *
 * WHAT IS WHERE. The code page holds this code. The first data page is this block's own memory. The second (pool.h K_*) is written once by
 * the loader and only read here: the coprocessor's places with their bytes, the menu records of the five items as nrmenu.py made them from
 * Sony's own (install() copies them into the first page and fills in the pointers and the label numbers), and the lists install() works
 * through. Freestanding and position independent: no relocations, no data section.
 */
typedef unsigned long u64;
typedef unsigned int u32;
typedef unsigned short u16;
typedef unsigned char u8;

typedef void *(*dlsym_t)(void *handle, const char *name);
typedef u32 *(*mode_t_)(void);
typedef u64 (*alloc_t)(u32 size, u32 *handle);
typedef u64 (*free_t)(u32 handle);
typedef u32 (*xfer_t)(u32 dir, u64 src, u64 dst, u32 size);
typedef int (*mktext_t)(void *table, const char *text, void *record_ptr);
typedef void (*ins_t)(u64 container, const void *begin, const void *end);
typedef void (*run_t)(void *self);
typedef u32 (*vis_t)(void);

#define NPART 4u
#define NITEM (NPART + 1u)
#define NOPT (3u + 2u * NPART)
/* One place in the coprocessor's RAM, `n` bytes at `at` of the 64-byte line `line`: b[0] the camera's bytes, b[1] the changed ones. The first
 * NPART are the parts' instructions, part by part; the others are bytes an earlier step may have left, for the part named. */
struct place { u32 line; u8 at, n, part, pad; u8 b[2][10]; };
/* install()'s lists. fix: 8 bytes at `at` of the first data page: kind 0 the address of the page + v, 1 of this block + v; 2 the number of
 * label v (4 bytes). ins: n entries at `at` of the page into a container with Sony's own inserter for it; wide: 16-byte entries. */
struct fix { u16 at, kind; u32 v; };
struct ins { u32 fn, cont; u16 at, n, wide, pad; };
#include "pool.h"

struct hdr {
    u32 magic, version;
    u64 base;                  /* load base of appFw.so in this process (the loader's) */
    u64 data;                  /* address of the two data pages (the loader's) */
};
/* The first data page. label: the install state (0 not tried, 9 in progress, 1 listed; 2 text library not found or not the code expected, 3 no
 * text record made, 6 the page not as expected, 7 its next child slots are not free, 8 one of the numbers is taken, 10 a registration did
 * not read back, 11 /proc/self/mem not open, 12 the entries or the count did not read back). want: the parts to keep off, a bit each; now:
 * the parts found off last; mix: the last mixture chosen; staged: an item's browsed value + 1; err: the last choice's error, gerr the last
 * read's, rerr the last one's after a mode change; busy: 1 while one of them runs; runs, again: mode changes seen, and the parts written
 * again after one (a count << 8 | the last ones); wrote: places written since the start. */
struct data { u32 label, vis, want, now, mix, busy, err, gerr, rerr, commits, runs, again, wrote, undo_failed, staged[NITEM], pad; u64 rec[2 * NLABELS]; };
_Static_assert(sizeof(struct data) <= IMAGE_AT, "the block's own words end where the records begin");
__attribute__((section(".text.0hdr"), used, visibility("hidden"))) const volatile struct hdr H = { MAGIC, 1, 0, 0 };

/* the loader's two words, one instruction each */
__attribute__((const)) static inline u64 appfw(void) { u64 v; __asm__("ldr %0, H + 8" : "=r"(v)); return v; }
__attribute__((const)) static inline u64 page(void) { u64 v; __asm__("ldr %0, H + 16" : "=r"(v)); return v; }
#define FN(type, addr) ((type)(appfw() + (addr)))
#define DATA() ((volatile struct data *)page())
#define K(type, off) ((const type *)(page() + 0x1000 + (off)))
#define RD32(a) (*(const volatile u32 *)(a))
#define RD64(a) (*(const volatile u64 *)(a))
enum { E_OK, E_MODE, E_ALIAS, E_BUSY, E_SETUP, E_MEM, E_UNKNOWN, E_WRITE, E_UNDO };

/* a system call with one to six arguments: one routine under five names (the kernel does not look at the registers a call does not use) */
#define HID __attribute__((visibility("hidden")))
HID long sc1(long n, long a);
HID long sc2(long n, long a, long b);
HID long sc3(long n, long a, long b, long c);
HID long sc4(long n, long a, long b, long c, long d);
HID long sc6(long n, long a, long b, long c, long d, long e, long f);
__asm__(".section .text.sc,\"ax\",%progbits\n.p2align 2\n.hidden sc1\n.hidden sc2\n.hidden sc3\n.hidden sc4\n.hidden sc6\n"
        ".globl sc1\n.globl sc2\n.globl sc3\n.globl sc4\n.globl sc6\nsc1:\nsc2:\nsc3:\nsc4:\nsc6:\n"
        "mov x8, x0\nmov x0, x1\nmov x1, x2\nmov x2, x3\nmov x3, x4\nmov x4, x5\nmov x5, x6\nsvc #0\nret\n.text\n");
#define OPEN(path, flags) sc3(56, -100, (long)(path), (flags))
#define CLOSE(fd) sc1(57, (fd))
#define MAPPED(m) (((m) & 0xfff) == 0 && (unsigned long)(m) < 0xfffffffffffff000UL)
__attribute__((noinline)) static void *sym(u32 name) { return FN(dlsym_t, APPFW_DLSYM)(0, K(char, name)); }

/* ---- the coprocessor's memory: whole 64-byte lines through a 4 KB buffer of Sony's memory manager, as the Open Gate menu's block. */
struct io { xfer_t xfer; volatile u8 *buf; u64 phys; };

/* the line at `line` into the buffer; 0 on success: a buffer that still holds the filling was not transferred to, whatever the call says */
__attribute__((noinline)) static u32 line_in(struct io *io, u32 line)
{
    u32 k, same = 0;
    for (k = 0; k < 64; k++) io->buf[k] = 0xee;
    if (io->xfer(0, line, io->phys, 64)) return 1;
    for (k = 0; k < 64; k++) same += io->buf[k] == 0xee;
    return same == 64;
}
/* place k to its camera's bytes (v 0) or the changed ones (1): its line as just read with them in it, written, read back and compared */
__attribute__((noinline)) static u32 put(struct io *io, u32 k, u32 v)
{
    const struct place *q = &K(struct place, K_PLACES)[k];
    const u8 *b = q->b[v];
    volatile u8 *at = io->buf + q->at;
    u32 bad = line_in(io, q->line);
    if (bad) return bad;
    for (u32 i = q->n; i-- > 0;) at[i] = b[i];
    bad = io->xfer(1, io->phys, q->line, 64) || line_in(io, q->line);
    for (u32 i = q->n; i-- > 0;) bad |= at[i] ^ b[i];
    return bad;
}
/* Which places hold the changed bytes, a bit each. Every other byte of an instruction's line must be the camera's own file's: anything
 * else is E_UNKNOWN, and nothing is written then. */
__attribute__((noinline)) static u32 look(struct io *io, u32 *st)
{
    u32 r = 0;
    for (u32 k = 0; k < NPLACE; k++) {
        const struct place *q = &K(struct place, K_PLACES)[k];
        u32 no[2] = { 0, 0 };
        if (line_in(io, q->line)) return E_MEM;
        for (u32 i = 0; i < 64; i++) {
            u32 o = i - q->at, b = io->buf[i];
            if (o < q->n) { no[0] |= b ^ q->b[0][o]; no[1] |= b ^ q->b[1][o]; }
            else if (k < NPART && b != K(u8, K_LINES)[64 * k + i]) return E_UNKNOWN;
        }
        if (no[0] && no[1]) return E_UNKNOWN;
        if (no[0]) r |= 1u << k;
    }
    *st = r;
    return E_OK;
}
/* The parts in `off` off, the others on, from what look() found (st; `is`: the parts that are off): only what differs is written. A part that is
 * off already is left as it is. An earlier step's byte only ever gets the camera's own value, for some of them lie in areas the camera
 * saves. When a write fails, the instructions written here are put back as they were found, and those bytes are written once more. */
__attribute__((noinline)) static u32 go(struct io *io, u32 st, u32 is, u32 off)
{
    volatile struct data *d = DATA();
    u32 done = 0, bad = 0;
    for (u32 k = 0; k < NPLACE && !bad; k++) {
        u32 p = K(struct place, K_PLACES)[k].part, v = off >> p & 1;
        if (v ? k >= NPART || (is >> p & 1) : !(st >> k & 1)) continue;
        done |= 1u << k;
        d->wrote++;
        bad = put(io, k, v);
    }
    if (!bad) return E_OK;
    bad = 0;
    for (u32 k = NPLACE; k-- > 0;) if (done >> k & 1) bad |= put(io, k, k < NPART && (st >> k & 1));
    d->undo_failed |= bad;
    return bad ? E_UNDO : E_WRITE;
}
/* The parts off after row k of item i. Item 0 is the whole noise reduction: row 0 On, 1 Off, 2 Custom (a mixture; choosing it brings the
 * last one back). Item i is part i - 1: row 0 On, 1 Off. */
#define ALL ((1u << NPART) - 1u)
static u32 choose(u32 i, u32 k)
{
    volatile struct data *d = DATA();
    u32 m = d->now, b = 1u << i >> 1;
    if (i) return k ? m | b : m & ~b;
    return !k ? 0 : k == 1 ? ALL : d->mix ? d->mix : m;
}
/* What the camera holds, read (`now`); then with CHOICE row k of item i, with KEEP the parts chosen before that are on again (the
 * camera started its coprocessor anew). A part found off (an earlier step's) is kept as if chosen here. One at a time: Sony's menu and its
 * mode change run on threads of their own, and the one that comes second does nothing (E_BUSY). */
enum { READ, KEEP, CHOICE };
__attribute__((noinline)) static u32 work(u32 how, u32 i, u32 k)
{
    volatile struct data *d = DATA();
    alloc_t alloc = (alloc_t)sym(S_ALLOC);
    free_t dfree = (free_t)sym(S_FREE);
    struct io io;
    u32 handle = 0, r = E_SETUP, st;
    io.xfer = (xfer_t)sym(S_XFER);
    if (!alloc || !dfree || !io.xfer) return r;
    if (__atomic_exchange_n((u32 *)&d->busy, 1u, __ATOMIC_ACQUIRE)) return E_BUSY;
    io.phys = alloc(4096, &handle);
    long fd = OPEN(K(char, S_MEM), 2 | 0x101000), m = -1;                           /* O_RDWR | O_SYNC: a mapping the caches keep out of */
    if (fd >= 0 && !(io.phys & 0xfff) && io.phys >= BUF_PHYS_LO && io.phys < BUF_PHYS_HI) m = sc6(222, 0, 4096, 3, 1, fd, (long)io.phys);
    if (MAPPED(m)) {
        io.buf = (volatile u8 *)m;
        r = look(&io, &st);
        if (r == E_OK) {
            u32 is = 0;
            for (u32 q = 0; q < NPLACE; q++) if (st >> q & 1) is |= 1u << K(struct place, K_PLACES)[q].part;
            d->now = is;
            u32 off = how == CHOICE ? choose(i, k) : how == KEEP ? is | d->want : is;
            if (off != is) r = go(&io, st, is, off);
            if (r == E_OK) {
                d->now = off;
                if (how == CHOICE) { d->want = off; if (off && off != ALL) d->mix = off; }
                else { d->want |= off; if (off != is) d->again = ((d->again + 0x100u) & ~0xffu) | (off & ~is); }
            }
        }
        sc2(215, m, 4096);
    }
    if (fd >= 0) CLOSE(fd);
    if (handle) dfree(handle);
    __atomic_store_n((u32 *)&d->busy, 0u, __ATOMIC_RELEASE);
    return r;
}

/* ---- the camera's state: a choice waits off stills and movie, and in movie while Sony's own Rec Frame Rate item is greyed (while recording,
 * ...), as in the Open Gate menu */
__attribute__((noinline)) static u32 blocked(void)
{
#ifndef NO_SYSMODE                                      /* a body without stills (the FX6): always movie */
    u32 m = *FN(mode_t_, APPFW_SYSTEM_MODE)();
    if (m == 2) return 0;
    if (m != 3) return 1;
#endif
    u32 r = 0;
    const u32 *f = K(u32, K_RFR);
    for (u32 k = 0; k < NRFR; k++, f += 2)
        if (FN(vis_t, f[0])() & 0xff) r |= FN(vis_t, f[1])() & 0xff;
    return r;
}
#if HAVE_SUBPAGE
static void refresh(void);
#define REFRESH() refresh()
#else
#define REFRESH() ((void)0)
#endif

/* ---- the items' functions. A value is its row's number. Row j of all rows is item i's row k: 0-2 are item 0's, then two each. */
#define ITEM_OF(j) ((j) < 3 ? 0u : ((j) - 1u) >> 1)
#define ROW_OF(j) ((j) < 3 ? (j) : ((j) - 1u) & 1u)
u32 nr_one(void) { return 1; }                      /* an item and its rows are always listed */
u32 nr_zero(void) { return 0; }                     /* and never greyed: a choice that can not be taken now is refused (blocked) */
__attribute__((noinline)) static u32 get(u32 i)
{
    volatile struct data *d = DATA();
    u32 s = d->staged[i], m = d->now;
    if (s) return s - 1;
    return i ? m >> (i - 1) & 1 : m == ALL ? 1 : m ? 2 : 0;
}
static void unstage(void) { for (u32 i = 0; i < NITEM; i++) DATA()->staged[i] = 0; }
/* Sony's confirm: the row's option number. The choice starts from what the camera holds now, not from what the menu showed. */
u32 nr_commit(u32 alias)
{
    volatile struct data *d = DATA();
    u32 r = E_ALIAS, j = 0;
    unstage();
    d->commits++;
    while (j < NOPT && K(u32, K_OPTS)[j] != alias) j++;
    if (j < NOPT) r = blocked() ? E_MODE : work(CHOICE, ITEM_OF(j), ROW_OF(j));
    d->err = r;
    REFRESH();
    return r == E_OK;
}
#if HAVE_SUBPAGE                                        /* the FX6's branch: Sony's set is the confirmed row's value */
__attribute__((noinline)) static void set(u32 i, u32 v) { nr_commit(v < 3 ? K(u32, K_OPTS)[(i ? 2 * i + 1 : 0) + v] : 0); }
#else
__attribute__((noinline)) static void set(u32 i, u32 v) { if (v < 3) DATA()->staged[i] = v + 1; }
#endif
#define FNS(i) u32 nr_get##i(void) { return get(i); } void nr_set##i(u32 v) { set(i, v); }
FNS(0) FNS(1) FNS(2) FNS(3) FNS(4)

/* ---- the items in Sony's menu: the same records, containers and page as the Open Gate menu's item (its menu.c says what each is). */

/* The runtime text records, made with the camera's own text maker: the five titles, "Custom" (and "On" where the body file has no text of
 * Sony's for it). 1 when made. */
__attribute__((noinline)) static u32 labels(u32 id[NLABELS])
{
    u64 a = (u64)sym(S_INST), lb = a - LIBOBJ_INST;
#if HAVE_MKTEXT_SYM
    u64 mk = (u64)sym(S_MKTEXT);
    if (!mk || ((mk - LIBOBJ_MKTEXT) & 0xfff)) return 2;
#else
    u64 mk = lb + LIBOBJ_MKTEXT;
#endif
    if (!a || (lb & 0xfff)) return 2;
    for (u32 k = 0; k < 15; k++) if (RD32((k < 7 ? a : mk - 28) + 4UL * k) != K(u32, K_GTEXT)[k]) return 2;
    u64 impl = RD64(lb + LIBOBJ_IMPL), table = impl ? RD64(impl + 0x20) : 0;
    if (!table) return 3;
    const char *s = K(char, K_LABELS);
    for (u32 k = 0; k < NLABELS; k++) {
        id[k] = (u32)((mktext_t)mk)((void *)table, s, (void *)&DATA()->rec[2 * k]);
        if (id[k] >> 24 != 1) return 3;
        while (*s++) { }
    }
    return 1;
}
/* The records into the first data page, with their pointers and label numbers */
__attribute__((noinline)) static u32 records(void)
{
    u32 id[NLABELS], r = labels(id);
    if (r != 1) return r;
    const u64 *from = K(u64, K_IMAGE);
    volatile u64 *to = (volatile u64 *)(page() + IMAGE_AT);
    for (u32 i = 0; i < IMAGE_LEN / 8; i++) to[i] = from[i];
    const struct fix *f = K(struct fix, K_FIX);
    for (u32 i = 0; i < NFIX; i++, f++) {
        u64 at = page() + f->at;
        if (f->kind == 2) *(volatile u32 *)at = id[f->v];
        else *(volatile u64 *)at = (f->kind ? (u64)&H : page()) + f->v;
    }
    return r;
}
/* `n` bytes at `at` (in the read-only part of the data segment) through /proc/self/mem, read back; 0 on success */
__attribute__((noinline)) static u32 poke(long fd, u64 at, const void *src, u32 n)
{
    u32 bad = sc4(68, fd, (long)src, n, (long)at) != (long)n;
    for (u32 i = 0; i < n; i++) bad |= ((const volatile u8 *)at)[i] ^ ((const u8 *)src)[i];
    return bad;
}

#if HAVE_TAKEOVER
/* The FX3's branch: leaves and options are found by number in two plain arrays, full to their last number, so the items take over five
 * leaves the body never shows, as the Open Gate menu's item does: K_INS's lists are {place in appFw.so's data, the hidden leaf's own
 * pointer, ours} here, and {place in the leaf -> page table, its word, ours} (in the first segment, through /proc/self/mem). */
struct tk { u32 at, old; u32 ours, pad; };
static u32 enter(u32 how, long fd)                      /* how 0: all as in the file?  1: ours in  2: put back. 0 when so */
{
    const struct tk *t = K(struct tk, K_INS);
    u32 bad = 0;
    for (u32 i = 0; i < NINS; i++, t++) {
        volatile u64 *w = (volatile u64 *)(appfw() + t->at);
        if (i < NITEM) {
            u32 v = how == 1 ? t->ours : t->old;
            if (how) bad |= poke(fd, (u64)w, &v, 4);
            else bad |= *(volatile u32 *)w != v;
        } else {
            u64 v = how == 1 ? page() + t->ours : appfw() + t->old;
            if (how) *w = v;
            bad |= *w != v;
        }
    }
    return bad;
}
#else
/* The node of `key` in the std::map / multimap at `container` (root at +0x10, left +0x10, right +0x18, key +0x20), 0 when there is none. */
static u64 tfind(u64 container, int key)
{
    u64 n = RD64(container + 0x10);
    for (u32 guard = 0; n && guard < 100000; guard++) {
        int k = (int)RD32(n + 0x20);
        if (k == key) break;
        n = RD64(n + (key < k ? 0x10 : 0x18));
    }
    return n;
}
/* how 0: is none of the keys there yet?  1: the entries into their containers with Sony's own inserters, each read back. 0 when so. */
__attribute__((noinline)) static u32 enter(u32 how, long fd)
{
    const struct ins *t = K(struct ins, K_INS);
    u32 bad = 0;
    (void)fd;
    if (how > 1) return 0;                              /* an entry is not taken out again: nothing lists the item without the page's */
    for (u32 i = 0; i < NINS; i++, t++) {
        const u64 c = appfw() + t->cont, first = (how ? page() : page() + 0x1000 + K_IMAGE - IMAGE_AT) + t->at, size = t->wide ? 16 : 8;
        if (how) FN(ins_t, t->fn)(c, (const void *)first, (const void *)(first + size * t->n));
        for (u64 e = first; e < first + size * t->n; e += size) {
            u64 n = tfind(c, (int)RD32(e));
            bad |= !how ? n != 0 : !n || (t->wide ? RD64(n + 0x28) != RD64(e + 8) : RD32(n + 0x24) != RD32(e + 4));
        }
    }
    return bad;
}
#endif

#if HAVE_SUBPAGE
/* The FX6's caches of each leaf's and each option's flags and value (menu.c, HAVE_SUBPAGE): how 0: ours all zero?  1: as Sony's start-up
 * fill would write them. 0 when so. */
static volatile u32 *cache(u64 got, u32 no) { return (volatile u32 *)(RD64(appfw() + got) + 0x18UL * no); }
__attribute__((noinline)) static u32 caches(u32 how)
{
    u32 bad = RD64(appfw() + LC_GOT) != appfw() + LC_VA || RD64(appfw() + RC_GOT) != appfw() + RC_VA;
    for (u32 j = 0; j < NOPT + NITEM && !bad; j++) {
        volatile u32 *c = j < NOPT ? cache(RC_GOT, K(u32, K_OPTS)[j]) : cache(LC_GOT, LEAF_NO0 + j - NOPT);
        if (!how) { for (u32 i = 0; i < 6; i++) bad |= c[i]; continue; }
        if (j < NOPT) { c[0] = 0x010101; continue; }
        c[0] = 0x010001;                                /* +0 settable, +2 the predicate, +4 a getter, +0xc listed, +0x10 the first row's */
        c[1] = 1;
        c[3] = 1;
        *(volatile u64 *)(c + 4) = (u64)cache(RC_GOT, K(u32, K_OPTS)[j == NOPT ? 0 : 2 * (j - NOPT) + 1]);
    }
    return bad;
}
static void refresh(void) { if (DATA()->label == 1) for (u32 i = 0; i < NITEM; i++) cache(LC_GOT, LEAF_NO0 + i)[2] = get(i); }
#endif

/* Everything is checked first; the page's child count is written last, so the items are listed only when they are whole. The Open Gate menu
 * adds its own item to the same page (nr_hook lets it go first), so the page may hold PAGE_COUNT0 children or a few more. */
__attribute__((noinline)) static u32 install(void)
{
    const u64 pg = appfw() + PAGE_VA, ca = pg + PAGE_COUNT_OFF;
    u32 c = RD32(ca), n = c + NITEM, r;
    u64 old[2 * NITEM];
    if (c < PAGE_COUNT0 || c > PAGE_MAX - NITEM) return 6;
#if HAVE_SUBPAGE
    /* the page's child list is full: the block's copy of it, ours last (24-byte entries), takes its place */
    const u64 ka = pg + PAGE_KIDS_AT;
    const u32 klen = 8;
    if (caches(0)) return 8;
#else
    const u64 ka = pg + PAGE_KIDS_AT + 16UL * c;
    const u32 klen = 16 * NITEM;
#endif
    for (u32 j = 0; j < klen / 8; j++) {
        old[j] = RD64(ka + 8 * j);
#if !HAVE_SUBPAGE
        if (old[j]) return 7;
#endif
    }
    if (enter(0, 0)) return 8;
    r = records();
    if (r != 1) return r;
    long fd = OPEN(K(char, S_SELF), 2);
    if (fd < 0) return 11;
#if HAVE_SUBPAGE
    volatile u64 *k0 = (volatile u64 *)(page() + KIDS_AT);
    for (u32 j = 0; j < 3 * NITEM; j++) k0[3 * c + j] = k0[j];                  /* ours, from the front of the list to its end */
    for (u32 j = 0; j < 3 * c; j++) k0[j] = RD64(old[0] + 8 * j);
    u64 kp[1] = { (u64)k0 };
#else
    const void *kp = (const void *)(page() + KIDS_AT);
#endif
    if (enter(1, fd)) r = 10;
#if HAVE_SUBPAGE
    else if (caches(1)) r = 10;
#endif
    else if (poke(fd, ka, kp, klen) || poke(fd, ca, &n, 4)) r = 12;
    if (r != 1) {                                       /* not listed: the count, the list and the arrays as they were */
        if (r == 12) { poke(fd, ca, &c, 4); poke(fd, ka, old, klen); }
        enter(2, fd);
    }
    CLOSE(fd);
    return r;
}

/* THE HOOK: the visibility function of a record Sony asks just before Movie Settings each time it builds the main menu (the body file's
 * [hook]). The first call lets Movie Settings' own function run once (the Open Gate menu's first call adds its item, and wants the page as
 * Sony made it), then adds the five items. Every call reads what the camera holds; a part chosen before that is not off any more (the
 * camera started its coprocessor again and nr_run did not reach it) is written again.
 * On the FX6 it is the Back entry of the items' own page (Noise Suppression), which holds nothing of the Open Gate menu's. */
u32 nr_hook(void)
{
    volatile struct data *d = DATA();
    d->vis++;
    if (!d->label) {
        d->label = 9;
#if !HAVE_SUBPAGE
        ((vis_t)RD64(appfw() + PAGE_VIS_AT))();
#endif
        d->label = install();
    }
    unstage();
    if (d->label == 1) d->gerr = work(blocked() ? READ : KEEP, 0, 0);
    REFRESH();
    return 1;
}

/* AFTER A MODE CHANGE: Sony's routine first, as it is; then, when a part is to be off and the camera is on stills or in movie mode, what the
 * coprocessor holds is read and the parts that are on again are written. A body without stills (the FX6): after every change that ends in
 * the normal outer state. */
void nr_run(void *self)
{
    volatile struct data *d = DATA();
    FN(run_t, RUN_OLD)(self);
    d->runs++;
    if (!d->want) return;
#ifndef NO_SYSMODE
    if ((*FN(mode_t_, MODE_SUB)() & ~1u) != 2) return;                  /* 2 stills, 3 movie */
#endif
    if (!*FN(mode_t_, MODE_OUTER)()) d->rerr = work(KEEP, 0, 0);        /* 0 normal */
}
