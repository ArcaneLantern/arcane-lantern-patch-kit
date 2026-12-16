// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
/* fatro.h: one file out of the root folder of a FAT32 or exFAT volume, read-only, straight from the blocks. See fatro.c. */
#ifndef AL_FATRO_H
#define AL_FATRO_H
#include "al_types.h"

enum { FAT_OK = 0, FAT_E_IO = -1, FAT_E_FORMAT = -2, FAT_E_RANGE = -3, FAT_E_NOT_FOUND = -4, FAT_E_NAME = -5, FAT_E_BIG = -6 };

/* The caller's part: read n bytes at byte offset off of the device (always whole 512-byte pieces at offsets that are multiples of 512).
 * 0 when all n bytes were read. */
struct fat_io {
    int (*read)(void *ctx, u64 off, u8 *buf, u32 n);
    void *ctx;
    u64 base, size;                      /* the volume: where it starts on the device, and its length in bytes (fat_volume gives both) */
    /* filled by fat_open */
    int exfat;
    u32 sector, cluster, clusters, root;
    u64 fat_off, fat_len, heap_off;
};
struct fat_file { u32 first; u64 size; int contiguous; };

/* `sec` is 512 bytes of working room, the caller's. */
int fat_volume(int (*read)(void *ctx, u64 off, u8 *buf, u32 n), void *ctx, u64 size, u8 *sec, u64 *start, u64 *length);
int fat_open(struct fat_io *io, u8 *sec);
int fat_find(const struct fat_io *io, const char *name, struct fat_file *f, u8 *sec);
i64 fat_read(const struct fat_io *io, const struct fat_file *f, u8 *buf, u64 cap, u8 *sec);

#endif
