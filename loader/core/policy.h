// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
/*
 * policy.h: what this core permits on the body it is built for. Nothing here names a camera: every body number comes from body.h,
 * which loader/build.py writes from that body's facts. A bundle can ask for less, never for more: a write-set outside this is
 * "no file".
 *
 * The space APP, in one mapped file and the two slots:
 *   appFw.so   the camera application's main library (its own data and code places; and, core API 4, its zero tail as code)
 *   .code      the code slot inside the application (read + execute)
 *   .data      the data slot inside the application (read + write)
 * Core API 4: the space CP inside the body's compiled windows (AL_CPW_WINDOW_TABLE; the same windows are compiled into the writer,
 * and the build checks that none meets an area the camera saves to its settings backup). The av-cam image is read only. There is
 * no window for codec memory.
 *
 * The slots INJECT makes (the stub's two mmap calls) are the core's own, the same on every body: 64 KiB of code, and of data
 * 1 MiB from core API 3 (16 KiB before; the stub then also writes the length into the status block, +24). The writer takes the
 * code slot's last 4 KiB and its job block the data slot's last 4 KiB, so a bundle sees the slots less those.
 */
#ifndef AL_POLICY_H
#define AL_POLICY_H
#include "alb.h"
#include "body.h"

static const char *const policy_app_files[] = { "appFw.so", ".code", ".data" };
#ifndef AL_CORE_API
#define AL_CORE_API 2                    /* core API 2: WHEN records. 3: try-out bundles, the 1 MiB data slot. 4: CP, AVCAM, CHECK */
#endif
#if AL_CORE_API >= 3 && defined(AL_RAM_TEST)
#define POLICY_TRY_OK 1                  /* the RAM-only gate applies a try-out bundle */
#else
#define POLICY_TRY_OK 0                  /* an installed gate never does (ALB_E_TRY) */
#endif

#define AL_CODE_SLOT_LEN 0x10000ULL
#if AL_CORE_API >= 3
#define AL_DATA_SLOT_LEN 0x100000ULL
#else
#define AL_DATA_SLOT_LEN 0x4000ULL
#endif
#define AL_DATA_SLOT_LEN_BEFORE_API3 0x4000ULL   /* slots a loader of before core API 3 made (their length word is 0) */

#if AL_CORE_API >= 4
#define AL_CPW_AT 0xf000ULL              /* the writer: the code slot's last 4 KiB (a bundle sees a code slot of 0xf000) */
#define AL_CPW_JOB_BACK 0x1000ULL        /* its job block: the data slot's last 4 KiB (a bundle sees the slot less that) */
#if AL_CPW_N_WINDOWS > 0
static const struct alb_window policy_windows[] = { AL_CPW_WINDOW_TABLE };
static const struct alb_policy policy = { AL_BODY_MODEL, AL_BODY_FIRMWARE, AL_CORE_API, policy_windows, AL_CPW_N_WINDOWS, policy_app_files, 3, POLICY_TRY_OK };
#else                                    /* a body with no window yet: no bundle may write its coprocessor */
static const struct alb_policy policy = { AL_BODY_MODEL, AL_BODY_FIRMWARE, AL_CORE_API, 0, 0, policy_app_files, 3, POLICY_TRY_OK };
#endif
#else
static const struct alb_policy policy = { AL_BODY_MODEL, AL_BODY_FIRMWARE, AL_CORE_API, 0, 0, policy_app_files, 3, POLICY_TRY_OK };
#endif

#endif
