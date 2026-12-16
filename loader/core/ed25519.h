// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
/* ed25519.h: see ed25519.c. No library, no system call. */
#ifndef AL_ED25519_H
#define AL_ED25519_H
#include "al_types.h"

/* 1 when sig is the Ed25519 signature (RFC 8032) of the n bytes at m under the public key pub; 0 otherwise. */
int al_ed25519_verify(const u8 pub[32], const u8 *m, u64 n, const u8 sig[64]);

/* The same for a message in two pieces: the pre_n bytes at pre, then the n bytes at m. */
int al_ed25519_verify_pre(const u8 pub[32], const u8 *pre, u64 pre_n, const u8 *m, u64 n, const u8 sig[64]);

/* SHA-512 of n bytes. Used by the check above; visible so that a test can compare it with another implementation. */
void al_sha512(const u8 *m, u64 n, u8 out[64]);

#endif
