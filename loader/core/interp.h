// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
/* interp.h: applying one module of a checked bundle. See interp.c. */
#ifndef AL_INTERP_H
#define AL_INTERP_H
#include "alb.h"
#include "appmem.h"

enum { AL_APPLIED = 0, AL_ALREADY, AL_GUARD, AL_OTHER, AL_UNREAD, AL_OUTSIDE, AL_CLASS, AL_UNSUPPORTED, AL_HOST, AL_FAILED_UNDONE, AL_UNDO_INCOMPLETE,
       AL_SKIPPED,                       /* its WHEN records do not hold: not for this camera's state; nothing looked at, nothing written */
       AL_CHECK,                         /* core API 4: a check compiled into the loader does not hold; nothing written */
       AL_OK = 0 };

struct al_host {
    int (*before_write)(void *ctx);      /* called once a module is about to write for the first time; not 0 = do not write */
    void (*wait)(void *ctx, u32 ms);
    void (*say)(void *ctx, const char *text, u64 a, u64 b);
    void *ctx;
    /* core API 4 (version 1.3, 2026-12-10): the spaces CP (coprocessor RAM, through the loader's own writer) and AVCAM (the av-cam image, read
     * only). 0 = this core has none: a module that names the space is UNSUPPORTED. Each answers 0 when all n bytes are done. cp_wr is
     * given the new bytes of one place; the host writes the whole lines they lie in, as the kit does, and reads them back. */
    int (*cp_rd)(void *ctx, u64 at, u8 *buf, u32 n);
    int (*cp_wr)(void *ctx, u64 at, const u8 *buf, u32 n);
    int (*av_rd)(void *ctx, u64 at, u8 *buf, u32 n);
};
struct al_result { u32 to_do, done, other, written, record; };

/* Module k of this camera's entry (0 = the first). `file` is the bundle's bytes, `v` what alb_check() found in it. */
int al_apply_module(const struct alb_view *v, const u8 *file, u32 k, const struct app *a, const struct al_host *h, struct al_result *res);
int al_when_module(const struct alb_view *v, const u8 *file, u32 k, const struct app *a, const struct al_host *h, struct al_result *res);   /* step 0 alone: 0, AL_SKIPPED or AL_UNREAD */
const char *al_answer(int e);

#endif
