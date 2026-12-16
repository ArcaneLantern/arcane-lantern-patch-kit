// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
/* appmem.h: the space APP (the camera application's memory, from another process). See appmem.c. */
#ifndef AL_APPMEM_H
#define AL_APPMEM_H
#include "al_types.h"
#include "alb_format.h"

#define APP_MAPS 2048u                   /* mappings of the application that are kept (the A7 IV's has under 1,000) */
#define APP_LOADS 4u
#define APP_NO_NAME 0xffffffffu
#define APP_R 1u
#define APP_W 2u
#define APP_X 4u
#define APP_P 8u
enum { APP_OK = 0, APP_E_MAPS = -1, APP_E_NAME = -2, APP_E_RANGE = -3, APP_E_PLACE = -4 };

struct app_map { u64 lo, hi, off; u32 perms, name; int anon, heap; };
struct app {
    /* the caller's: reading and writing the application's memory (0 = all n bytes done), and room for the list of mappings */
    int (*rd)(void *io, u64 at, u8 *buf, u32 n);
    int (*wr)(void *io, u64 at, const u8 *buf, u32 n);
    void *io;
    struct app_map *maps;                /* APP_MAPS of them */
    const u8 *names;                     /* the bundle's name table */
    u32 n_names;
    struct { u64 lo, len; } slot[2];     /* ".code" and ".data": memory lent inside the application; len 0 = none */
    /* per name, from what the core permits: the part of the file that is program code, as addresses of the file ([lo, hi), hi 0 =
     * not known). These cameras' files hold their constant tables in the same read+execute mapping as their code, so the mapping's
     * permissions cannot tell a table from code; this can. Not known: every place in an executable mapping counts as code. */
    u64 code_lo[ALB_MAX_NAMES], code_hi[ALB_MAX_NAMES];
    /* core API 4 (version 1.3): per name, from what the core permits: the zero tail of a loadable segment whose memory ends with the file's
     * bytes inside a page ([lo, hi): from the segment's end to that page's end; 0 = none). The file's mapping holds that page whole,
     * from the file (zeros in appFw.so 6.02: lcdcycle_v7's cave). A place there is the file's own and is CODE. */
    u64 tail_lo[ALB_MAX_NAMES], tail_hi[ALB_MAX_NAMES];
    /* filled by app_open */
    u32 n_maps;
    struct {
        int found;                       /* 0 not mapped, 1 placed, 2 mapped but not usable */
        u64 bias;
        u32 n_load;
        struct { u64 off, vaddr, filesz, memsz; u32 flags; } load[APP_LOADS];
    } img[ALB_MAX_NAMES];
};

int app_open(struct app *a, const char *maps, u64 n);
int app_base(const struct app *a, u32 name, u64 *base);
int app_where(const struct app *a, u32 name, u64 addr, u64 len, u64 *at, u32 *perms);
int app_heap(const struct app *a, u64 at, u64 len);

#endif
