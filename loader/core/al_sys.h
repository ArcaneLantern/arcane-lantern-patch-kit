// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
/* al_sys.h: the system-call layer of ArcaneLantern Boot. Taken 2026-12-05 from helper_fx2/sdboot/fx2boot_sys.h (build fx2boot_v2), with two
 * changes: sc() is always inlined, and the numbers below the marker are added. No library, no allocation. */
/* FX2 1.01 start-up loader ("sdboot"), shared by its freestanding parts (2026-11-28). No library is used: every call into the kernel is one
 * of the numbered system calls below (AArch64 Linux). Nothing here allocates memory. */
#ifndef AL_SYS_H
#define AL_SYS_H

#include "al_types.h"

#define NR_dup3 24
#define NR_unlinkat 35
#define NR_renameat 38
#define NR_mkdirat 34
#define NR_faccessat 48
#define NR_openat 56
#define NR_close 57
#define NR_getdents64 61
#define NR_read 63
#define NR_write 64
#define NR_fsync 82
#define NR_exit_group 94
#define NR_setsid 157
#define NR_clone 220
#define NR_execve 221
#define NR_wait4 260
/* ---- added for ArcaneLantern Boot ---- */
#define NR_ftruncate 46
#define NR_sched_setscheduler 119
#define NR_getpid 172
#define NR_getppid 173
#define SCHED_OTHER 0
#define AT_FDCWD (-100)
#define AT_REMOVEDIR 0x200
#define O_RDONLY 0
#define O_WRONLY 1
#define O_RDWR 2
#define O_CREAT 0100
#define O_EXCL 0200
#define O_TRUNC 01000
#define O_APPEND 02000
#define O_DIRECTORY 040000          /* AArch64 */
#define SIGCHLD 17
#define EEXIST 17

/* Always inline: every call site then holds its own constant system-call number, which build.py reads back from the built file. */
__attribute__((unused, always_inline)) static inline i64 sc(i64 n, i64 a, i64 b, i64 c, i64 d, i64 e, i64 f)
{
    register i64 x8 __asm__("x8") = n;
    register i64 x0 __asm__("x0") = a;
    register i64 x1 __asm__("x1") = b;
    register i64 x2 __asm__("x2") = c;
    register i64 x3 __asm__("x3") = d;
    register i64 x4 __asm__("x4") = e;
    register i64 x5 __asm__("x5") = f;
    __asm__ volatile("svc 0" : "+r"(x0) : "r"(x8), "r"(x1), "r"(x2), "r"(x3), "r"(x4), "r"(x5) : "memory", "cc");
    return x0;
}

#define sys_open(p, fl, mode) sc(NR_openat, AT_FDCWD, (i64)(p), (fl), (mode), 0, 0)
#define sys_close(fd) sc(NR_close, (fd), 0, 0, 0, 0, 0)
#define sys_read(fd, b, n) sc(NR_read, (fd), (i64)(b), (i64)(n), 0, 0, 0)
#define sys_write(fd, b, n) sc(NR_write, (fd), (i64)(b), (i64)(n), 0, 0, 0)
#define sys_unlink(p) sc(NR_unlinkat, AT_FDCWD, (i64)(p), 0, 0, 0, 0)
#define sys_rmdir(p) sc(NR_unlinkat, AT_FDCWD, (i64)(p), AT_REMOVEDIR, 0, 0, 0)
#define sys_mkdir(p, mode) sc(NR_mkdirat, AT_FDCWD, (i64)(p), (mode), 0, 0, 0)
#define sys_exists(p) (sc(NR_faccessat, AT_FDCWD, (i64)(p), 0, 0, 0, 0) == 0)

__attribute__((unused)) static u64 slen(const char *s) { u64 n = 0; while (s[n]) n++; return n; }
__attribute__((unused)) static int same(const u8 *a, const u8 *b, u64 n) { for (u64 i = 0; i < n; i++) if (a[i] != b[i]) return 0; return 1; }
__attribute__((unused)) static int streq(const char *a, const char *b) { u64 i = 0; for (; a[i] && b[i]; i++) if (a[i] != b[i]) return 0; return a[i] == b[i]; }

/* dst := a followed by b; returns 0 when it does not fit (dst then holds an empty string). */
__attribute__((unused)) static int join(char *dst, u64 cap, const char *a, const char *b)
{
    u64 n = slen(a), m = slen(b);
    if (n + m + 1 > cap) { dst[0] = 0; return 0; }
    for (u64 i = 0; i < n; i++) dst[i] = a[i];
    for (u64 i = 0; i <= m; i++) dst[n + i] = b[i];
    return 1;
}

/* Decimal text of v into buf (at least 21 bytes); returns its length. */
__attribute__((unused)) static u64 utoa(u64 v, char *buf)
{
    char t[20]; u64 n = 0, k = 0;
    do { t[n++] = (char)('0' + v % 10); v /= 10; } while (v);
    while (n) buf[k++] = t[--n];
    buf[k] = 0;
    return k;
}

#include "al_sha256.h"

/* SHA-256 of a whole file, at most `cap` bytes. Returns the size, or -1 (cannot be read, or longer than cap). */
__attribute__((unused)) static i64 sha_file(const char *path, u64 cap, u8 out[32])
{
    static u8 blk[4096];
    struct sha s;
    i64 fd = sys_open(path, O_RDONLY, 0), r;
    if (fd < 0) return -1;
    sha_init(&s);
    while ((r = sys_read(fd, blk, sizeof blk)) > 0) {
        if (s.total + (u64)r > cap) { sys_close(fd); return -1; }
        sha_add(&s, blk, (u64)r);
    }
    sys_close(fd);
    if (r < 0) return -1;
    i64 size = (i64)s.total;
    sha_end(&s, out);
    return size;
}

#endif
