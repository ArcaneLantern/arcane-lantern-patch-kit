// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
/*
 * albcheck: a PC program around the camera-side bundle check (core/alb.c, core/ed25519.c), for tests/test_alb.py. Session AL1, 2026-12-05.
 * It is a test program: it uses the C library, which no part of the loader does. The policy compiled in is a TEST policy
 * (tests/policy_test.h, written by test_alb.py), not a camera's.
 *
 *   albcheck check <file> <public key, 64 hex digits>     prints the answer in a line, and what was found
 *   albcheck stream                                       reads records from standard input, prints one answer per record:
 *        u32 1, u32 n, key[32], file[n]            -> the number alb_check() gives
 *        u32 2, u32 n, bytes[n]                    -> SHA-512 in hex
 *        u32 3, u32 n, key[32], sig[64], bytes[n]  -> 1 or 0: the Ed25519 check
 *        u32 4 / 5, u32 n, key[32], file[n]        -> as 1, with the core API 3 policies (version 1.2): 4 installed (no try), 5 RAM-only
 * On Linux each file is placed so that its last byte is the last byte before a page that may not be touched: a read past the end of
 * the file stops the program at once.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#ifdef _WIN32
#include <fcntl.h>
#include <io.h>
#else
#include <sys/mman.h>
#include <unistd.h>
#endif
#include "alb.h"
#include "ed25519.h"
#include "policy_test.h"

static u8 *place(u64 n, void **base, u64 *size)
{
#ifdef _WIN32
    *size = n ? n : 1;
    *base = malloc(*size);
    return *base;
#else
    u64 page = (u64)sysconf(_SC_PAGESIZE), room = (n + page - 1) / page * page;
    u8 *m = mmap(0, room + page, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    if (m == MAP_FAILED) return 0;
    if (mprotect(m + room, page, PROT_NONE)) return 0;
    *base = m;
    *size = room + page;
    return m + room - n;
#endif
}

static void unplace(void *base, u64 size)
{
#ifdef _WIN32
    (void)size;
    free(base);
#else
    munmap(base, size);
#endif
}

static int get(void *p, u64 n) { return n == 0 || fread(p, 1, n, stdin) == n; }

static int stream(void)
{
    u8 head[8], key[32], sig[64], out[64];
    while (fread(head, 1, 8, stdin) == 8) {
        u32 kind = (u32)head[0] | ((u32)head[1] << 8), n = (u32)head[4] | ((u32)head[5] << 8) | ((u32)head[6] << 16) | ((u32)head[7] << 24);
        void *base;
        u64 size;
        u8 *m;
        if (kind == 1 || kind == 3 || kind == 4 || kind == 5) { if (!get(key, 32)) return 2; }
        if (kind == 3) { if (!get(sig, 64)) return 2; }
        m = place(n, &base, &size);
        if (!m || !get(m, n)) return 2;
        if (kind == 1 || kind == 4 || kind == 5) {
            printf("%d\n", alb_check(m, n, key, kind == 1 ? &policy_test : kind == 4 ? &policy_test3 : &policy_test3r, 0));
        } else if (kind == 2) {
            al_sha512(m, n, out);
            for (int i = 0; i < 64; i++) printf("%02x", out[i]);
            printf("\n");
        } else if (kind == 3) {
            printf("%d\n", al_ed25519_verify(key, m, n, sig));
        } else {
            return 2;
        }
        unplace(base, size);
    }
    return 0;
}

int main(int argc, char **argv)
{
#ifdef _WIN32
    _setmode(_fileno(stdin), _O_BINARY);
#endif
    if (argc == 2 && !strcmp(argv[1], "stream")) return stream();
    if (argc == 4 && !strcmp(argv[1], "check") && strlen(argv[3]) == 64) {
        u8 key[32];
        struct alb_view v;
        FILE *f = fopen(argv[2], "rb");
        long n;
        u8 *m;
        void *base;
        u64 size;
        int e;
        for (int i = 0; i < 32; i++) { unsigned x; if (sscanf(argv[3] + 2 * i, "%2x", &x) != 1) return 2; key[i] = (u8)x; }
        if (!f) { printf("cannot open %s\n", argv[2]); return 2; }
        fseek(f, 0, SEEK_END);
        n = ftell(f);
        fseek(f, 0, SEEK_SET);
        m = place((u64)n, &base, &size);
        if (!m || fread(m, 1, (size_t)n, f) != (size_t)n) return 2;
        fclose(f);
        memset(&v, 0, sizeof v);
        e = alb_check(m, (u64)n, key, &policy_test, &v);
        printf("%d: %s\n", e, alb_reason(e));
        if (v.bundle_id) {
            printf("bundle ");
            for (int i = 0; i < 16; i++) printf("%02x", v.bundle_id[i]);
            printf(", sequence %llu, %u module(s) for %s %s\n", v.sequence, v.n_modules, policy_test.model, policy_test.firmware);
        }
        return e ? 1 : 0;
    }
    fprintf(stderr, "albcheck check <file> <public key hex> | albcheck stream\n");
    return 2;
}
