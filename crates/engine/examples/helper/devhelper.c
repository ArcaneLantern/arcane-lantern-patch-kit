/* SPDX-License-Identifier: GPL-3.0-only. Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern> */
/*
 * devhelper: the smallest helper library alpk-dev can run. A starting point for your own.
 *
 * How it runs: the camera's service file-write command loads /tmp/jiritsu/libJit.so with dlopen right after writing
 * it, so the constructor below runs once, inside the camera's service process; then the camera unloads it.
 *
 * What it does: reads /proc/version and writes a report to /tmp_wbshd/readcheck_result.txt, ending with the line
 * "== done, bytes written before this line: N" (N = the byte offset of N itself), which alpk-dev checks.
 * It changes nothing on the camera.
 *
 * It is freestanding, like the kits' helpers: no C library, system calls made directly (AArch64 Linux). Build it with
 * build.sh. Keep your own code small and quick: it runs inside the camera's process, and a crash there is the
 * camera's crash (cold boot to get back). Never write the camera's flash or saved settings.
 */

typedef unsigned long size_t;
typedef long ssize_t;

#define AT_FDCWD   (-100)
#define O_RDONLY   0
#define O_WRONLY   01
#define O_CREAT    0100
#define O_TRUNC    01000
#define SYS_openat 56
#define SYS_close  57
#define SYS_read   63
#define SYS_write  64

#define RESULT_PATH "/tmp_wbshd/readcheck_result.txt"

static long sys4(long n, long a, long b, long c, long d) {
    register long x8 __asm__("x8") = n;
    register long x0 __asm__("x0") = a;
    register long x1 __asm__("x1") = b;
    register long x2 __asm__("x2") = c;
    register long x3 __asm__("x3") = d;
    __asm__ volatile("svc #0" : "+r"(x0) : "r"(x8), "r"(x1), "r"(x2), "r"(x3) : "memory");
    return x0;
}

static size_t len(const char *s) {
    size_t n = 0;
    while (s[n]) n++;
    return n;
}

/* The report is built in memory, then written once. */
static char report[4096];
static size_t used;

static void add(const char *s, size_t n) {
    for (size_t i = 0; i < n && used < sizeof report; i++) report[used++] = s[i];
}

static void add_str(const char *s) { add(s, len(s)); }

static void add_num(size_t v) {
    char d[24];
    int i = 0;
    do { d[i++] = (char)('0' + v % 10); v /= 10; } while (v && i < 24);
    while (i) add(&d[--i], 1);
}

static void run(void) {
    used = 0;
    add_str("devhelper 1\n");

    /* Your work goes here. This one only reads a file. */
    char buf[256];
    long fd = sys4(SYS_openat, AT_FDCWD, (long)"/proc/version", O_RDONLY, 0);
    if (fd >= 0) {
        long n = sys4(SYS_read, fd, (long)buf, sizeof buf, 0);
        sys4(SYS_close, fd, 0, 0, 0);
        add_str("== file /proc/version\n");
        if (n > 0) add(buf, (size_t)n);
        if (n <= 0 || buf[n - 1] != '\n') add_str("\n");
    } else {
        add_str("!! /proc/version could not be opened\n");
    }

    /* The last line: its number is the byte offset where the number starts. */
    const char *mark = "== done, bytes written before this line: ";
    add_str(mark);
    add_num(used);
    add_str("\n");

    long out = sys4(SYS_openat, AT_FDCWD, (long)RESULT_PATH, O_WRONLY | O_CREAT | O_TRUNC, 0644);
    if (out >= 0) {
        sys4(SYS_write, out, (long)report, (long)used, 0);
        sys4(SYS_close, out, 0, 0, 0);
    }
}

__attribute__((constructor)) static void devhelper_ctor(void) { run(); }
