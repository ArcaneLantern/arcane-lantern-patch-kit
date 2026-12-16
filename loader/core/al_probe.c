// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
/*
 * al_probe.c: a READ-ONLY kit library of ArcaneLantern Boot: it writes nothing but its own result file on the RAM disk. Loaded inside im.elf by the kit (/tmp/jiritsu/libJit.so), its constructor runs once
 * and returns.
 *
 * What it is for: the installed loader may judge "no card" (Rule A) only once the card driver is up. Which device nodes show that a
 * slot's driver is up while the slot is EMPTY must be read on each body (the RAM-only gate's report lists the nodes of one
 * run; this probe lists everything). Run once with only the CFexpress card in slot 1 and once
 * with only an SD card in slot 2, its two results show what an empty slot of each kind looks like. It also gives the free space of
 * /etc (the partition the loader would be installed on) as a baseline.
 *
 * It lists: /dev (and its sub-folders, one level) with each node's kind and major:minor; for every block node whose name starts
 * mmc or nvme, its size (lseek to the end) and whether its first 512 bytes can be read; /sys/class/block (with where each link
 * points), /sys/class/mmc_host, /sys/class/nvme, /sys/bus/platform/drivers; /proc/partitions, /proc/devices, /proc/mounts,
 * /proc/uptime; the files of /etc and /tmp_wbshd with their sizes; statfs of /etc.
 * System calls: openat (read-only, except its own result file), close, read, write, getdents64, newfstatat, readlinkat, lseek,
 * statfs, geteuid. No ioctl, no mount, no write to anything but /tmp_wbshd/readcheck_result.txt (created O_EXCL: if a result is
 * already there it does nothing at all).
 */
#include "al_sys.h"

#ifndef AL_BUILD_ID
#define AL_BUILD_ID "unset"
#endif
#ifndef AL_VERSION
#define AL_VERSION "unset"
#endif
#define RESULT "/tmp_wbshd/readcheck_result.txt"
#define NR_lseek 62
#define NR_readlinkat 78
#define NR_newfstatat 79
#define NR_statfs 43
#define NR_geteuid 175
#define S_IFMT 0170000
#define S_IFBLK 0060000
#define S_IFCHR 0020000
#define S_IFDIR 0040000
#define S_IFLNK 0120000
#define S_IFREG 0100000
#define AT_SYMLINK_NOFOLLOW 0x100
#define CAP (240u * 1024u)

static char out[CAP];
static u64 n;
static int full;

static void put(const char *s) { while (*s) { if (n < CAP - 128) out[n++] = *s; else full = 1; s++; } }
static void putb(const char *s, u64 len) { for (u64 i = 0; i < len; i++) { if (n < CAP - 128) out[n++] = s[i]; else full = 1; } }
static void putn(u64 v) { char t[24]; utoa(v, t); put(t); }
static void putd(i64 v) { if (v < 0) { put("-"); putn((u64)-v); } else putn((u64)v); }

/* The whole of a small file from /proc or /sys, as text. */
static void cat(const char *path)
{
    static char b[16384];
    i64 fd = sys_open(path, O_RDONLY, 0), r;
    u64 k = 0;
    put("== file "); put(path); put("\n");
    if (fd < 0) { put("(cannot be opened: "); putd(fd); put(")\n"); return; }
    while (k < sizeof b && (r = sys_read(fd, b + k, sizeof b - k)) > 0) k += (u64)r;
    sys_close(fd);
    putb(b, k);
    if (k && b[k - 1] != '\n') put("\n");
}

struct st { u64 dev, ino; u32 mode, nlink, uid, gid; u64 rdev, pad; i64 size; };   /* the start of struct stat on AArch64 */

static int stat_at(const char *path, struct st *s)
{
    static u8 raw[128];
    i64 r = sc(NR_newfstatat, AT_FDCWD, (i64)path, (i64)raw, AT_SYMLINK_NOFOLLOW, 0, 0);
    if (r < 0) return (int)r;
    s->dev = *(u64 *)(raw + 0); s->mode = *(u32 *)(raw + 16); s->rdev = *(u64 *)(raw + 32); s->size = *(i64 *)(raw + 48);
    return 0;
}

static void putdev(u64 rdev) { putn((rdev >> 8) & 0xfff); put(":"); putn((rdev & 0xff) | ((rdev >> 12) & 0xfff00)); }

/* One block node of a card: its size and whether its first sector reads. */
static void card_node(const char *path)
{
    static u8 sec[4096] __attribute__((aligned(4096)));
    i64 fd = sys_open(path, O_RDONLY, 0), end, r;
    put("    card node "); put(path);
    if (fd < 0) { put(": cannot be opened ("); putd(fd); put(")\n"); return; }
    end = sc(NR_lseek, fd, 0, 2, 0, 0, 0);
    sc(NR_lseek, fd, 0, 0, 0, 0, 0);
    r = sys_read(fd, sec, 512);
    sys_close(fd);
    put(": size "); putd(end); put(", first 512 bytes read: "); putd(r);
    if (r == 512) { put(", bytes 510-511: "); putn(sec[510]); put(" "); putn(sec[511]); }
    put("\n");
}

static void list(const char *dir, int depth, int with_sizes)
{
    static u8 ents[8][8192];
    char path[256];
    i64 fd, r;
    if (depth > 1) return;
    fd = sys_open(dir, O_RDONLY | O_DIRECTORY, 0);
    put("== dir "); put(dir); put("\n");
    if (fd < 0) { put("(cannot be listed: "); putd(fd); put(")\n"); return; }
    while ((r = sc(NR_getdents64, fd, (i64)ents[depth], sizeof ents[depth], 0, 0, 0)) > 0) {
        for (i64 o = 0; o < r;) {
            const u8 *d = ents[depth] + o;
            const char *nm = (const char *)d + 19;
            struct st s;
            o += (u32)d[16] | ((u32)d[17] << 8);
            if (nm[0] == '.' && (!nm[1] || (nm[1] == '.' && !nm[2]))) continue;
            if (!join(path, sizeof path, dir, "/") || !join(path, sizeof path, path, nm)) continue;
            put("  "); put(nm);
            if (stat_at(path, &s)) { put(" ?\n"); continue; }
            switch (s.mode & S_IFMT) {
            case S_IFBLK: put(" b "); putdev(s.rdev); break;
            case S_IFCHR: put(" c "); putdev(s.rdev); break;
            case S_IFDIR: put(" d"); break;
            case S_IFLNK: {
                static char t[256];
                i64 k = sc(NR_readlinkat, AT_FDCWD, (i64)path, (i64)t, sizeof t - 1, 0, 0);
                put(" -> ");
                if (k > 0) putb(t, (u64)k);
                break;
            }
            case S_IFREG: put(" f "); putd(s.size); break;
            default: put(" other");
            }
            put("\n");
            if ((s.mode & S_IFMT) == S_IFBLK && ((nm[0] == 'm' && nm[1] == 'm' && nm[2] == 'c') || (nm[0] == 'n' && nm[1] == 'v' && nm[2] == 'm' && nm[3] == 'e')))
                card_node(path);
            if ((s.mode & S_IFMT) == S_IFDIR && depth == 0 && with_sizes >= 0) list(path, depth + 1, with_sizes);
        }
    }
    sys_close(fd);
}

static void free_space(const char *path)
{
    static u64 f[16];
    i64 r = sc(NR_statfs, (i64)path, (i64)f, 0, 0, 0, 0);
    put("== statfs "); put(path);
    if (r < 0) { put(": "); putd(r); put("\n"); return; }
    put(": type 0x"); { static const char d[] = "0123456789abcdef"; char t[17]; int i = 16; u64 v = f[0]; t[i] = 0; do { t[--i] = d[v & 15]; v >>= 4; } while (v); put(t + i); }
    put(", block size "); putn(f[1]); put(", blocks "); putn(f[2]); put(", free "); putn(f[3]); put(", available "); putn(f[4]);
    put(", flags "); putn(f[10]); put("\n");
}

__attribute__((constructor)) static void al_probe(void)
{
    i64 fd = sys_open(RESULT, O_WRONLY | O_CREAT | O_EXCL, 0600), done_at;
    char t[24];
    if (fd < 0) return;
    put("readcheck 1 level 1\neuid "); putd(sc(NR_geteuid, 0, 0, 0, 0, 0, 0));
    put("\nalprobe " AL_VERSION " build " AL_BUILD_ID ": READ-ONLY probe of the card nodes and of /etc (ArcaneLantern Boot " AL_VERSION "); writes nothing but this file\n");
    cat("/proc/uptime");
    list("/dev", 0, 0);
    list("/sys/class/block", 0, -1);
    list("/sys/class/mmc_host", 0, -1);
    list("/sys/class/nvme", 0, -1);
    list("/sys/bus/platform/drivers", 0, -1);
    cat("/proc/partitions");
    cat("/proc/devices");
    cat("/proc/mounts");
    list("/etc", 0, 0);
    list("/tmp_wbshd", 0, 0);
    free_space("/etc");
    free_space("/tmp_wbshd");
    if (full) put("!! the result was cut at its limit\n");
    put("END: probe done\n");
    put("== done, bytes written before this line: ");
    done_at = (i64)n;                                  /* the runner's rule: where the number starts (bytes before the line + the lead) */
    utoa((u64)done_at, t);
    put(t); put("\n");
    sys_write(fd, out, n);
    sys_close(fd);
}
