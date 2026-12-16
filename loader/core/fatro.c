// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
/*
 * fatro.c: find one file in the root folder of a FAT32 or exFAT volume and read it, straight from the volume's blocks. Read-only:
 * this file has no way to write. ArcaneLantern Boot, session AL2, 2026-12-06. No library, no system call, no allocation: every block
 * comes through the caller's read function.
 *
 * Why not a mount: the camera's own reader has the card open, the camera's kernel has no exFAT, and the loader rules prefer the card's
 * folder read straight from the block device, read-only.
 *
 * Everything is bounded and every number read from the card is checked before it is used: sector and cluster sizes, the FAT and heap
 * positions against the volume's size, every cluster number against the cluster count, chain lengths against the file's size. A card
 * that is damaged, or made to mislead, gives "not found" or an error; it cannot make this code read outside the volume or loop.
 * Not handled, by decision: FAT12/FAT16 (cards of 2 GB and less), files in folders, long names on FAT32 (the name asked for must be
 * an 8.3 name), exFAT names that are not plain ASCII.
 */
#include "fatro.h"

#define MAX_ROOT_ENTRIES 4096u          /* how far the root folder is searched */

static u32 rd16(const u8 *p) { return (u32)p[0] | ((u32)p[1] << 8); }
static u32 rd32(const u8 *p) { return (u32)p[0] | ((u32)p[1] << 8) | ((u32)p[2] << 16) | ((u32)p[3] << 24); }
static u64 rd64(const u8 *p) { return (u64)rd32(p) | ((u64)rd32(p + 4) << 32); }
static u8 upper(u8 c) { return (c >= 'a' && c <= 'z') ? (u8)(c - 32) : c; }

static int get(const struct fat_io *io, u64 off, u8 *buf, u32 n)
{
    if (off > io->size || n > io->size - off) return FAT_E_RANGE;
    return io->read(io->ctx, io->base + off, buf, n) ? FAT_E_IO : FAT_OK;
}

/* The volume's start on the device: 0 when sector 0 is itself a FAT32 or exFAT boot sector, else the first partition of an MBR or of a
 * GPT. `size` is the device's size in bytes. */
int fat_volume(int (*read)(void *ctx, u64 off, u8 *buf, u32 n), void *ctx, u64 size, u8 *sec, u64 *start, u64 *length)
{
    if (size < 512 || read(ctx, 0, sec, 512)) return FAT_E_IO;
    if (sec[510] != 0x55 || sec[511] != 0xaa) return FAT_E_FORMAT;
    if ((sec[3] == 'E' && sec[4] == 'X' && sec[5] == 'F' && sec[6] == 'A' && sec[7] == 'T')
        || ((sec[0] == 0xeb || sec[0] == 0xe9) && rd16(sec + 11) >= 512 && sec[13] && sec[16] >= 1 && sec[16] <= 2 && !rd16(sec + 17) && !rd16(sec + 22) && rd32(sec + 36))) {
        *start = 0;
        *length = size;
        return FAT_OK;
    }
    if (sec[450] == 0xee) {                               /* a protective MBR: the GPT header is in sector 1, the first entry where it says */
        u64 lba, first, last;
        if (size < 1024 || read(ctx, 512, sec, 512)) return FAT_E_IO;
        if (!(sec[0] == 'E' && sec[1] == 'F' && sec[2] == 'I' && sec[3] == ' ' && sec[4] == 'P' && sec[5] == 'A' && sec[6] == 'R' && sec[7] == 'T')) return FAT_E_FORMAT;
        lba = rd64(sec + 72);
        if (lba > size / 512 - 1 || read(ctx, lba * 512, sec, 512)) return FAT_E_FORMAT;
        first = rd64(sec + 32);
        last = rd64(sec + 40);
        if (first < 1 || last < first || last >= size / 512) return FAT_E_FORMAT;
        *start = first * 512;
        *length = (last - first + 1) * 512;
        return FAT_OK;
    }
    {
        u64 first = rd32(sec + 454), count = rd32(sec + 458);   /* the first primary partition */
        if (!sec[450] || first < 1 || count < 1 || first > size / 512 || count > size / 512 - first) return FAT_E_FORMAT;
        *start = first * 512;
        *length = count * 512;
        return FAT_OK;
    }
}

int fat_open(struct fat_io *io, u8 *sec)
{
    u32 bps;
    int e = get(io, 0, sec, 512);
    if (e) return e;
    if (sec[510] != 0x55 || sec[511] != 0xaa) return FAT_E_FORMAT;
    if (sec[3] == 'E' && sec[4] == 'X' && sec[5] == 'F' && sec[6] == 'A' && sec[7] == 'T' && sec[8] == ' ' && sec[9] == ' ' && sec[10] == ' ') {
        u32 ss = sec[108], cs = sec[109];
        if (ss < 9 || ss > 12 || cs > 25 - ss) return FAT_E_FORMAT;
        io->exfat = 1;
        io->sector = 1u << ss;
        io->cluster = 1u << (ss + cs);
        io->fat_off = (u64)rd32(sec + 80) << ss;
        io->fat_len = (u64)rd32(sec + 84) << ss;
        io->heap_off = (u64)rd32(sec + 88) << ss;
        io->clusters = rd32(sec + 92);
        io->root = rd32(sec + 96);
    } else {
        u32 spc = sec[13], reserved = rd16(sec + 14), fats = sec[16], fatsz = rd32(sec + 36);
        u64 total = rd16(sec + 19) ? rd16(sec + 19) : rd32(sec + 32), data;
        bps = rd16(sec + 11);
        if ((bps != 512 && bps != 1024 && bps != 2048 && bps != 4096) || !spc || (spc & (spc - 1)) || spc > 128) return FAT_E_FORMAT;
        if (rd16(sec + 17) || rd16(sec + 22) || !fatsz || !reserved || fats < 1 || fats > 2) return FAT_E_FORMAT;   /* FAT12/16 have these set */
        data = (u64)reserved + (u64)fats * fatsz;
        if (total <= data) return FAT_E_FORMAT;
        io->exfat = 0;
        io->sector = bps;
        io->cluster = bps * spc;
        io->fat_off = (u64)reserved * bps;
        io->fat_len = (u64)fatsz * bps;
        io->heap_off = data * bps;
        io->clusters = (u32)((total - data) / spc);
        io->root = rd32(sec + 44);
        if (io->clusters < 65525) return FAT_E_FORMAT;    /* by the rule of the FAT specification this would be FAT16 */
    }
    if (io->clusters < 1 || io->clusters > 0x0ffffff5u || io->root < 2 || io->root - 2 >= io->clusters) return FAT_E_FORMAT;
    if (io->fat_off < io->sector || io->fat_off > io->size || io->fat_len > io->size - io->fat_off) return FAT_E_FORMAT;
    if (io->fat_len / 4 < (u64)io->clusters + 2) return FAT_E_FORMAT;
    if (io->heap_off < io->fat_off + io->fat_len || io->heap_off > io->size || (u64)io->clusters * io->cluster > io->size - io->heap_off) return FAT_E_FORMAT;
    return FAT_OK;
}

static u64 cluster_off(const struct fat_io *io, u32 c) { return io->heap_off + (u64)(c - 2) * io->cluster; }

/* The cluster after c in its chain; 0 at the end of the chain; FAT_E_* (negative) on a number that cannot be. */
static i64 next_cluster(const struct fat_io *io, u32 c, u8 *sec)
{
    u32 v;
    int e = get(io, io->fat_off + ((u64)c * 4 / 512) * 512, sec, 512);
    if (e) return e;
    v = rd32(sec + (c * 4) % 512);
    if (!io->exfat) v &= 0x0fffffffu;
    if (v >= (io->exfat ? 0xfffffff8u : 0x0ffffff8u)) return 0;
    if (v < 2 || v - 2 >= io->clusters) return FAT_E_FORMAT;
    return (i64)v;
}

/* Find `name` (plain ASCII, upper case; for FAT32 an 8.3 name) in the root folder. */
int fat_find(const struct fat_io *io, const char *name, struct fat_file *f, u8 *sec)
{
    u32 c = io->root, seen = 0, n = 0, dot = 0, steps = 0, stage = 0, flags = 0, first = 0;
    u64 size = 0, valid = 0;
    u8 want[11];
    while (name[n]) n++;
    if (n < 1 || n > 12) return FAT_E_NAME;
    for (u32 i = 0; i < 11; i++) want[i] = ' ';
    for (u32 i = 0, k = 0; i < n; i++) {
        if (name[i] == '.') { if (dot || i < 1 || i > 8) return FAT_E_NAME; dot = 1; k = 8; continue; }
        if (k >= (dot ? 11u : 8u)) return FAT_E_NAME;
        want[k++] = (u8)name[i];
    }
    for (;;) {
        for (u32 o = 0; o < io->cluster; o += 512) {
            int e = get(io, cluster_off(io, c) + o, sec, 512);
            if (e) return e;
            for (u32 i = 0; i < 512; i += 32) {
                const u8 *d = sec + i;
                u32 same = 1;
                if (++seen > MAX_ROOT_ENTRIES) return FAT_E_NOT_FOUND;
                if (d[0] == 0) return FAT_E_NOT_FOUND;                  /* the end of the folder */
                if (!io->exfat) {
                    if (d[0] == 0xe5 || (d[11] & 0x18)) continue;       /* deleted; a long-name piece, a label or a folder */
                    for (u32 k = 0; k < 11; k++) same &= (u32)(d[k] == want[k]);
                    if (!same) continue;
                    f->first = (rd16(d + 20) << 16) | rd16(d + 26);
                    f->size = rd32(d + 28);
                    f->contiguous = 0;
                } else {
                    /* a file is three entries in a row here, which may lie across two sectors or two clusters: 0x85 (a file, with
                     * two entries after it), 0xC0 (where it is and how long), 0xC1 (its name: at most 12 characters asked for, so one) */
                    if (d[0] == 0x85) { stage = (d[1] == 2 && !(rd16(d + 4) & 0x10)) ? 1 : 0; continue; }
                    if (d[0] == 0xc0 && stage == 1) {
                        stage = d[3] == n ? 2 : 0;
                        flags = d[1];
                        valid = rd64(d + 8);
                        first = rd32(d + 20);
                        size = rd64(d + 24);
                        continue;
                    }
                    if (!(d[0] == 0xc1 && stage == 2)) { stage = 0; continue; }
                    stage = 0;
                    for (u32 k = 0; k < n; k++) same &= (u32)(upper(d[2 + 2 * k]) == (u8)name[k] && d[3 + 2 * k] == 0);
                    if (!same) continue;
                    if (valid != size) return FAT_E_FORMAT;             /* the valid length must be the whole length */
                    f->first = first;
                    f->size = size;
                    f->contiguous = (flags & 2) != 0;
                }
                if (f->size == 0) { f->first = 0; return FAT_OK; }
                if (f->first < 2 || f->first - 2 >= io->clusters) return FAT_E_FORMAT;
                if (f->contiguous && (f->size + io->cluster - 1) / io->cluster > io->clusters - (f->first - 2)) return FAT_E_FORMAT;
                return FAT_OK;
            }
        }
        {
            i64 nx = next_cluster(io, c, sec);
            if (nx < 0) return (int)nx;
            if (nx == 0 || ++steps > MAX_ROOT_ENTRIES) return FAT_E_NOT_FOUND;
            c = (u32)nx;
        }
    }
}

/* Read the whole file into buf (cap bytes of room). The number of bytes read, or FAT_E_* (negative). */
i64 fat_read(const struct fat_io *io, const struct fat_file *f, u8 *buf, u64 cap, u8 *sec)
{
    u64 done = 0;
    u32 c = f->first;
    if (f->size > cap) return FAT_E_BIG;
    while (done < f->size) {
        u64 want = f->size - done;
        int e;
        if (want > io->cluster) want = io->cluster;
        for (u64 o = 0; o < want; o += 512) {              /* whole 512-byte pieces: the device is read in blocks */
            u32 part = (u32)(want - o < 512 ? want - o : 512);
            if (part == 512) e = get(io, cluster_off(io, c) + o, buf + done + o, 512);
            else {
                e = get(io, cluster_off(io, c) + o, sec, 512);
                for (u32 k = 0; !e && k < part; k++) buf[done + o + k] = sec[k];
            }
            if (e) return e;
        }
        done += want;
        if (done >= f->size) break;
        if (f->contiguous) {
            c++;
            if (c - 2 >= io->clusters) return FAT_E_FORMAT;
        } else {
            i64 nx = next_cluster(io, c, sec);
            if (nx < 0) return nx;
            if (nx == 0) return FAT_E_FORMAT;              /* the chain ends before the file does */
            c = (u32)nx;
        }
    }
    return (i64)done;
}
