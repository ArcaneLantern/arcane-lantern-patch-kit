// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
/*
 * fatcheck: a PC program around the card reader (core/fatro.c), for tests/test_fatro.py. Session AL2, 2026-12-06. A test program: it
 * uses the C library, which no part of the loader does.
 *
 *   fatcheck <image file> <NAME.EXT> [more images...]
 * For each image one line: "<image> OK <bytes> <sha256>" or "<image> <error number>". The image is a whole device: a bare volume, or
 * an MBR or GPT with the volume as its first partition. On Linux the buffers lie against pages that may not be touched.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#ifndef _WIN32
#include <sys/mman.h>
#include <unistd.h>
#endif
#include "al_sha256.h"
#include "fatro.h"

#define MAX_FILE (16u * 1024 * 1024)

static u8 *guarded(u64 n)                 /* n bytes whose end is the end of readable memory (Linux); plain memory elsewhere */
{
#ifdef _WIN32
    return malloc(n ? n : 1);
#else
    u64 page = (u64)sysconf(_SC_PAGESIZE), room = (n + page - 1) / page * page;
    u8 *m = mmap(0, room + page, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    if (m == MAP_FAILED || mprotect(m + room, page, PROT_NONE)) return 0;
    return m + room - n;
#endif
}

/* damage laid over what is read, for the tests that hand the reader a spoilt card: up to 16 (offset, byte) pairs */
static u64 dmg_off[16];
static u8 dmg_val[16];
static int dmg_n;

static int rd_plain(void *ctx, u64 off, u8 *buf, u32 n);
static int rd(void *ctx, u64 off, u8 *buf, u32 n)
{
    int e = rd_plain(ctx, off, buf, n);
    for (int i = 0; !e && i < dmg_n; i++)
        if (dmg_off[i] >= off && dmg_off[i] - off < n) buf[dmg_off[i] - off] = dmg_val[i];
    return e;
}

static int rd_plain(void *ctx, u64 off, u8 *buf, u32 n)
{
    FILE *f = ctx;
#ifdef _WIN32
    if (_fseeki64(f, (long long)off, SEEK_SET)) return 1;
#else
    if (fseeko(f, (off_t)off, SEEK_SET)) return 1;
#endif
    return fread(buf, 1, n, f) != n;
}

int main(int argc, char **argv)
{
    u8 *sec = guarded(512), *buf = guarded(MAX_FILE);
    if (argc < 3 || !sec || !buf) { fprintf(stderr, "fatcheck <image> <NAME.EXT> [more images]\n"); return 2; }
    if (argc == 5 && !strcmp(argv[1], "--damage")) {       /* fatcheck --damage <image> <NAME.EXT> <cases>: one answer per case */
        FILE *f = fopen(argv[2], "rb"), *c = fopen(argv[4], "rb");
        u64 size;
        u8 head[4], rec[9];
        if (!f || !c) return 2;
#ifdef _WIN32
        _fseeki64(f, 0, SEEK_END);
        size = (u64)_ftelli64(f);
#else
        fseeko(f, 0, SEEK_END);
        size = (u64)ftello(f);
#endif
        while (fread(head, 1, 4, c) == 4) {
            struct fat_io io;
            struct fat_file file;
            i64 n = 0;
            int e;
            dmg_n = head[0] > 16 ? 16 : head[0];
            for (int i = 0; i < dmg_n; i++) {
                if (fread(rec, 1, 9, c) != 9) return 2;
                dmg_off[i] = 0;
                for (int k = 7; k >= 0; k--) dmg_off[i] = (dmg_off[i] << 8) | rec[k];
                dmg_val[i] = rec[8];
            }
            memset(&io, 0, sizeof io);
            io.read = rd;
            io.ctx = f;
            e = fat_volume(rd, f, size, sec, &io.base, &io.size);
            if (!e) e = fat_open(&io, sec);
            if (!e) e = fat_find(&io, argv[3], &file, sec);
            if (!e) n = fat_read(&io, &file, buf + MAX_FILE - (file.size <= MAX_FILE ? file.size : 0), MAX_FILE, sec);
            if (e || n < 0) printf("%d\n", e ? e : (int)n);
            else printf("OK %lld\n", n);
        }
        return 0;
    }
    for (int a = 1; a < argc; a++) {
        FILE *f;
        struct fat_io io;
        struct fat_file file;
        u64 size;
        i64 n;
        int e;
        if (a == 2) continue;
        f = fopen(argv[a], "rb");
        if (!f) { printf("%s cannot open\n", argv[a]); continue; }
#ifdef _WIN32
        _fseeki64(f, 0, SEEK_END);
        size = (u64)_ftelli64(f);
#else
        fseeko(f, 0, SEEK_END);
        size = (u64)ftello(f);
#endif
        memset(&io, 0, sizeof io);
        io.read = rd;
        io.ctx = f;
        e = fat_volume(rd, f, size, sec, &io.base, &io.size);
        if (!e) e = fat_open(&io, sec);
        if (!e) e = fat_find(&io, argv[2], &file, sec);
        if (e) { printf("%s %d\n", argv[a], e); fclose(f); continue; }
        n = fat_read(&io, &file, buf + MAX_FILE - (file.size <= MAX_FILE ? file.size : 0), MAX_FILE, sec);
        if (n < 0) printf("%s %d\n", argv[a], (int)n);
        else {
            struct sha s;
            u8 h[32];
            sha_init(&s);
            sha_add(&s, buf + MAX_FILE - n, (u64)n);
            sha_end(&s, h);
            printf("%s OK %lld ", argv[a], n);
            for (int i = 0; i < 32; i++) printf("%02x", h[i]);
            printf(" %s\n", io.exfat ? "exfat" : "fat32");
        }
        fclose(f);
    }
    return 0;
}
