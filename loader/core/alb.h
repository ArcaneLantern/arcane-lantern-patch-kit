// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
/* alb.h: the camera-side check of a bundle file. See alb.c and alb_format.h. No library, no system call, no allocation. */
#ifndef ALB_H
#define ALB_H
#include "al_types.h"
#include "alb_format.h"

/* What one core permits. Compiled into the core for its camera body and firmware; a bundle can ask for less, never for more. */
struct alb_window { u32 space; u64 base, len; };
struct alb_policy {
    const char *model;                   /* as the bundle's target entry must give it */
    const char *firmware;                /* the camera's /version.txt */
    u32 core_api;                        /* the interface number of this core */
    const struct alb_window *windows;    /* spaces AVCAM, VCD, CP: where a module may write at all */
    u32 n_windows;
    const char *const *app_files;        /* space APP: the mapped files a module may write in */
    u32 n_app_files;
    u32 try_ok;                          /* core API 3: 1 = a try-out bundle (ALB_FLAG_TRY) may be applied (the RAM-only gate);
                                          * 0 = it is ALB_E_TRY (an installed gate). A core of API 2 or less refuses the flag. */
};

/* What the check found, for the part that applies it. Pointers are into the file's bytes. Filled once the entry for this camera is
 * found (so also when the answer is ALB_E_DISABLED or a later one). */
struct alb_view {
    u32 flags;
    u64 sequence;
    const u8 *bundle_id;                 /* 16 bytes */
    const u8 *index, *modules, *ws, *names;
    u32 first_module, n_modules, n_names;
};

/* 0 (ALB_OK) when the n bytes at file are a sound bundle signed by the key pub, with an entry for this camera, asking for nothing this
 * core does not permit. Any other answer means "no file": nothing is applied. */
int alb_check(const u8 *file, u64 n, const u8 pub[32], const struct alb_policy *pol, struct alb_view *view);

/* The answer in words. */
const char *alb_reason(int e);

#endif
