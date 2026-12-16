// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
/*
 * alapply: a PC program around the bundle check, the space APP and the interpreter (core/alb.c, appmem.c, interp.c), for
 * tests/test_interp.py. Session AL2, 2026-12-06. A test program: it uses the C library, which no part of the loader does.
 *
 *   alapply <snapshot in> <pages out>
 * The snapshot is a model of the camera application's memory, as far as a bundle reaches it:
 *   "ALSNAP1\n"
 *   u32 n, the text of /proc/<pid>/maps
 *   u64 code slot start, length; u64 data slot start, length
 *   u32 n, then n times: char name[32], u64 code range lo, hi          (what this "core" permits in space APP, and where code is)
 *   char model[16], char firmware[32]
 *   u32 fail: 0, or the number of the write that fails (1 = the first), for the tests of putting back
 *   u8 public key[32]; u32 n, the bundle
 *   u32 n, then n times: u64 address, 4096 bytes                         (the pages of the model that are handed over)
 * and, for core API 4 (version 1.3, 2026-12-10), optionally:
 *   "ALCPAV1\n"; u32 fail: 0, or the number of the coprocessor write that fails;
 *   u32 n, then n times: u32 space, u64 base, u64 len                    (the core's windows: what alb_check permits outside APP)
 *   u32 n, then n times: char name[32], u64 tail lo, hi                  (zero tails the core permits)
 *   u32 n, then n times: u64 address, 4096 bytes                         (coprocessor RAM pages handed over)
 *   u32 n, then n times: u64 offset, 4096 bytes                          (av-cam image pages handed over)
 * With that section the host reaches the spaces CP (read and write) and AVCAM (read); without it, neither (as an older core).
 * "MISSINGCP <address>" / "MISSINGAV <offset>" are printed for pages asked for there. The section goes to <pages out> after the pages.
 * It prints "check <n>", then per module "module <k> <answer> <to do> <done> <other> <written> <record>", "say ..." lines, and
 * "MISSING <address>" for every page that was asked for and not handed over (the test adds it and runs again). The pages, as
 * they are afterwards, go to <pages out> in the same form.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "interp.h"

#define MAXP 8192
static u64 page_at[MAXP];
static u8 *page_mem[MAXP];
static u32 n_pages, fail_at, writes;
static u64 missing[64];
static u32 n_missing;

/* core API 4: coprocessor RAM and the av-cam image, as pages */
struct pages { u64 at[MAXP]; u8 *mem[MAXP]; u32 n; u64 missing[64]; u32 n_missing; };
static struct pages cpm, avm;
static u32 cp_fail_at, cp_writes;
static u8 *pg_of(struct pages *g, u64 a)
{
    for (u32 i = 0; i < g->n; i++) if (g->at[i] == (a & ~0xfffULL)) return g->mem[i];
    for (u32 i = 0; i < g->n_missing; i++) if (g->missing[i] == (a & ~0xfffULL)) return 0;
    if (g->n_missing < 64) g->missing[g->n_missing++] = a & ~0xfffULL;
    return 0;
}
static int g_rd(struct pages *g, u64 at, u8 *buf, u32 n)
{
    for (u32 i = 0; i < n; i++) { u8 *p = pg_of(g, at + i); if (!p) return 1; buf[i] = p[(at + i) & 0xfff]; }
    return 0;
}
static int cp_rd(void *ctx, u64 at, u8 *buf, u32 n) { (void)ctx; return g_rd(&cpm, at, buf, n); }
static int av_rd(void *ctx, u64 at, u8 *buf, u32 n) { (void)ctx; return g_rd(&avm, at, buf, n); }
static int cp_wr(void *ctx, u64 at, const u8 *buf, u32 n)
{
    (void)ctx;
    if (++cp_writes == cp_fail_at) { u8 *p = pg_of(&cpm, at); if (p && n > 1) p[at & 0xfff] = buf[0]; return 1; }
    for (u32 i = 0; i < n; i++) if (!pg_of(&cpm, at + i)) return 1;
    for (u32 i = 0; i < n; i++) pg_of(&cpm, at + i)[(at + i) & 0xfff] = buf[i];
    return 0;
}

static u8 *page(u64 a)
{
    for (u32 i = 0; i < n_pages; i++)
        if (page_at[i] == (a & ~0xfffULL)) return page_mem[i];
    for (u32 i = 0; i < n_missing; i++)
        if (missing[i] == (a & ~0xfffULL)) return 0;
    if (n_missing < 64) missing[n_missing++] = a & ~0xfffULL;
    return 0;
}

static int rd(void *io, u64 at, u8 *buf, u32 n)
{
    (void)io;
    for (u32 i = 0; i < n; i++) {
        u8 *p = page(at + i);
        if (!p) return 1;
        buf[i] = p[(at + i) & 0xfff];
    }
    return 0;
}

static int wr(void *io, u64 at, const u8 *buf, u32 n)
{
    (void)io;
    if (++writes == fail_at) {                         /* a write that lands in part and then reports failure */
        u8 *p = page(at);
        if (p && n > 1) p[at & 0xfff] = buf[0];
        return 1;
    }
    for (u32 i = 0; i < n; i++)
        if (!page(at + i)) return 1;
    for (u32 i = 0; i < n; i++) page(at + i)[(at + i) & 0xfff] = buf[i];
    return 0;
}

static void say(void *ctx, const char *text, u64 a, u64 b) { (void)ctx; printf("say %s: %llu, 0x%llx\n", text, a, b); }
static int before(void *ctx) { (void)ctx; printf("before the first write\n"); return 0; }

static struct app_map maps[APP_MAPS];
static struct app app;

static u32 g32(FILE *f) { u8 b[4]; if (fread(b, 1, 4, f) != 4) exit(2); return (u32)b[0] | (u32)b[1] << 8 | (u32)b[2] << 16 | (u32)b[3] << 24; }
static u64 g64(FILE *f) { u64 lo = g32(f); return lo | (u64)g32(f) << 32; }

int main(int argc, char **argv)
{
    static char names[ALB_MAX_NAMES][32], model[17], firmware[33];
    static const char *files[ALB_MAX_NAMES];
    static u64 code_lo[ALB_MAX_NAMES], code_hi[ALB_MAX_NAMES];
    struct alb_policy pol;
    struct alb_view v;
    struct al_host host = { before, 0, say, 0, 0, 0, 0 };
    static struct alb_window windows[64];
    static char tail_names[ALB_MAX_NAMES][32];
    static u64 tail_lo[ALB_MAX_NAMES], tail_hi[ALB_MAX_NAMES];
    u32 n_windows = 0, n_tails = 0, cpav = 0;
    char magic[8], *text;
    u8 pub[32], *bundle;
    u32 n_text, n_files, n_bundle;
    FILE *f, *out;
    int e;
    if (argc != 3 || !(f = fopen(argv[1], "rb"))) return 2;
    if (fread(magic, 1, 8, f) != 8 || memcmp(magic, "ALSNAP1\n", 8)) return 2;
    n_text = g32(f);
    text = malloc(n_text + 1);
    if (fread(text, 1, n_text, f) != n_text) return 2;
    memset(&app, 0, sizeof app);
    app.slot[0].lo = g64(f); app.slot[0].len = g64(f);
    app.slot[1].lo = g64(f); app.slot[1].len = g64(f);
    n_files = g32(f);
    for (u32 i = 0; i < n_files && i < ALB_MAX_NAMES; i++) {
        if (fread(names[i], 1, 32, f) != 32) return 2;
        files[i] = names[i];
        code_lo[i] = g64(f);
        code_hi[i] = g64(f);
    }
    if (fread(model, 1, 16, f) != 16 || fread(firmware, 1, 32, f) != 32) return 2;
    fail_at = g32(f);
    if (fread(pub, 1, 32, f) != 32) return 2;
    n_bundle = g32(f);
    bundle = malloc(n_bundle ? n_bundle : 1);
    if (fread(bundle, 1, n_bundle, f) != n_bundle) return 2;
    n_pages = g32(f);
    if (n_pages > MAXP) return 2;
    for (u32 i = 0; i < n_pages; i++) {
        page_at[i] = g64(f);
        page_mem[i] = malloc(4096);
        if (fread(page_mem[i], 1, 4096, f) != 4096) return 2;
    }
    if (fread(magic, 1, 8, f) == 8 && !memcmp(magic, "ALCPAV1\n", 8)) {
        cpav = 1;
        cp_fail_at = g32(f);
        n_windows = g32(f);
        if (n_windows > 64) return 2;
        for (u32 i = 0; i < n_windows; i++) { windows[i].space = g32(f); windows[i].base = g64(f); windows[i].len = g64(f); }
        n_tails = g32(f);
        if (n_tails > ALB_MAX_NAMES) return 2;
        for (u32 i = 0; i < n_tails; i++) { if (fread(tail_names[i], 1, 32, f) != 32) return 2; tail_lo[i] = g64(f); tail_hi[i] = g64(f); }
        for (struct pages *g = &cpm; g; g = g == &cpm ? &avm : 0) {
            g->n = g32(f);
            if (g->n > MAXP) return 2;
            for (u32 i = 0; i < g->n; i++) { g->at[i] = g64(f); g->mem[i] = malloc(4096); if (fread(g->mem[i], 1, 4096, f) != 4096) return 2; }
        }
        host.cp_rd = cp_rd;
        host.cp_wr = cp_wr;
        host.av_rd = av_rd;
    }
    fclose(f);

    memset(&pol, 0, sizeof pol);
    pol.model = model;
    pol.firmware = firmware;
    pol.core_api = getenv("ALAPPLY_CORE_API") ? (u32)atoi(getenv("ALAPPLY_CORE_API")) : 2;   /* 2: WHEN records (2026-12-06); 3: version 1.2 */
    pol.try_ok = getenv("ALAPPLY_TRY_OK") ? (u32)atoi(getenv("ALAPPLY_TRY_OK")) : 0;         /* 1: as the RAM-only gate of version 1.2 */
    pol.app_files = files;
    pol.n_app_files = n_files;
    pol.windows = windows;
    pol.n_windows = n_windows;
    memset(&v, 0, sizeof v);
    e = alb_check(bundle, n_bundle, pub, &pol, &v);
    printf("check %d\n", e);
    if (!e) {
        app.rd = rd;
        app.wr = wr;
        app.maps = maps;
        app.names = v.names;
        app.n_names = v.n_names;
        for (u32 i = 0; i < v.n_names; i++)                 /* the code range of each name the bundle uses, from the "core's" list */
            for (u32 k = 0; k < n_files; k++)
                if (!strncmp((const char *)v.names + i * ALB_N_SIZE, names[k], 32)) { app.code_lo[i] = code_lo[k]; app.code_hi[i] = code_hi[k]; }
        for (u32 i = 0; i < v.n_names; i++)                 /* core API 4: the zero tails the "core" permits */
            for (u32 k = 0; k < n_tails; k++)
                if (!strncmp((const char *)v.names + i * ALB_N_SIZE, tail_names[k], 32)) { app.tail_lo[i] = tail_lo[k]; app.tail_hi[i] = tail_hi[k]; }
        e = app_open(&app, text, n_text);
        printf("maps %d\n", e);
        for (u32 k = 0; !e && k < v.n_modules; k++) {
            struct al_result r;
            int a = al_apply_module(&v, bundle, k, &app, &host, &r);
            printf("module %u %d %u %u %u %u %u\n", k, a, r.to_do, r.done, r.other, r.written, r.record);
            if (a != AL_APPLIED && a != AL_ALREADY && a != AL_SKIPPED) break;   /* as the gate: the first module that is not applied ends the run; a skip goes on */
        }
    }
    for (u32 i = 0; i < n_missing; i++) printf("MISSING %llx\n", missing[i]);
    for (u32 i = 0; i < cpm.n_missing; i++) printf("MISSINGCP %llx\n", cpm.missing[i]);
    for (u32 i = 0; i < avm.n_missing; i++) printf("MISSINGAV %llx\n", avm.missing[i]);
    out = fopen(argv[2], "wb");
    if (!out) return 2;
    for (u32 i = 0; i < n_pages; i++) {
        fwrite(&page_at[i], 1, 8, out);
        fwrite(page_mem[i], 1, 4096, out);
    }
    if (cpav) {
        fwrite("ALCPAV1\n", 1, 8, out);
        for (struct pages *g = &cpm; g; g = g == &cpm ? &avm : 0) {
            fwrite(&g->n, 1, 4, out);
            for (u32 i = 0; i < g->n; i++) { fwrite(&g->at[i], 1, 8, out); fwrite(g->mem[i], 1, 4096, out); }
        }
    }
    fclose(out);
    return 0;
}
