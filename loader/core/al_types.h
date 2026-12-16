// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
/* al_types.h: the fixed-width types of ArcaneLantern Boot. `long long` is 64 bits on the camera (AArch64 Linux) and on every PC compiler,
 * so the parts that are also built for the PC (the bundle check, Ed25519, SHA-256) mean the same thing there. */
#ifndef AL_TYPES_H
#define AL_TYPES_H
typedef unsigned char u8;
typedef unsigned short u16;
typedef unsigned int u32;
typedef unsigned long long u64;
typedef long long i64;
#endif
