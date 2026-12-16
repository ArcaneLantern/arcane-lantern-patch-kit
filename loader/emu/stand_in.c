// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

/*
 * stand_in.c: the STAND-IN for the camera application in the loader's emulation (loader/emu/emu.py). Nothing here touches a camera.
 * A program of this PC (static, built by gcc in WSL), so that its mappings show their real permissions in /proc/<pid>/maps. It runs as
 * process 514 of the emulation's own process space, named im.elf.
 *
 * It maps the body's own files where the emulation's layout (/emu/layout.bin) puts them: im.elf at the addresses its headers give,
 * appFw.so, libMWF.so (its two GOT words relocated as the dynamic loader does) and libsencore.so's code; then its pages (/emu/pages.bin)
 * over them. Everything about the body is read from /emu/body.txt (one "key value" a line, numbers in hexadecimal): fp_off (libMWF.so's
 * fpUserFunc), stub and status (where the loader's stub and status block go in im.elf), sen_alloc, sen_free, sen_xfer (libsencore.so's
 * three functions), cp_lo, cp_hi, pool_lo, pool_hi (the coprocessor's readable range and the memory manager's pool: all zero for a body
 * whose coprocessor facts are not read), dmm_phys, and one "win lo hi" line per coprocessor write window.
 *
 * Its monitor thread does what the camera's does: 128 calls of MonExecUserFunc in a row, then 300 ms of sleep. When fpUserFunc points
 * at the stub's place it checks the exact bytes there (/emu/stub_expected.bin) and does what the stub does (a 64 KiB code slot and a
 * 1 MiB data slot, their places in the status block, status 2). When it points at the code slot + 0xf000 it checks the loader's own
 * coprocessor writer byte for byte (/emu/cpw_expected.bin with its two literals) and does what the writer does: the magic "CPW2", up to
 * 64 entries, every entry checked first (lengths, lines, the readable range, a write inside a window, the buffer inside the pool) else
 * state 4; ALLOC (a buffer at dmm_phys; /emu/alloc_big_fail: no more than 4 KiB; /emu/alloc_fail: nothing), FREE, READ and WRITE
 * through a model of the coprocessor's memory (/emu/cp_pages.bin in, /emu/cp_now.bin out after every job), stopping at the first
 * transfer that fails (/emu/cp_fail_write N: the Nth transfer into the coprocessor fails). A pointer anywhere else, or other bytes:
 * it writes why and ends (the camera would fault). /emu/cpw_off: the writer is never called; /emu/monitor_off: the thread does nothing;
 * /emu/cp_sleep (a file naming pages): the coprocessor starts again with its own memory, as when the camera wakes.
 * Run under the name al_ram.gate it only sleeps 45 s: a stand-in for a RAM-only gate already running.
 */

#define _GNU_SOURCE
#include <fcntl.h>
#include <pthread.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/prctl.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>

struct region { uint64_t addr, len, off; uint32_t prot, kind; };       /* kind 0 anonymous, 1 appFw.so, 2 im.elf, 3 libMWF.so, 4 libsencore.so */
static const char *const files[] = { 0, "/usr/lib/appFw.so", "/emu/real/im.elf", "/usr/lib/libMWF.so", "/usr/lib/libsencore.so" };
static uint64_t mwf, sen;
static unsigned char expected[512], cpw_img[4096];
static uint32_t job_writes;
static size_t expected_len, cpw_len;

/* the coprocessor model */
#define MAXP 512
static uint64_t cp_at[MAXP];
static unsigned char *cp_mem[MAXP];
static unsigned n_cp, transfers, writes, jobs;
static uint64_t win[16][2];
static unsigned n_win;
static uint64_t fp_at, stub_at, status_at, sen_off[3], cp_lo, cp_hi, pool_lo, pool_hi;
static uint64_t dmm_phys = 0x47e67b080ULL;
static uint32_t dmm_handle = 0x5a1;
static int devmem = -1;

static void say(const char *fmt, unsigned long long a, unsigned long long b)
{
    FILE *f = fopen("/emu/fake_im.txt", "a");
    if (f) { fprintf(f, fmt, a, b); fputc('\n', f); fclose(f); }
}

static void die(const char *what, uint64_t a)
{
    FILE *f = fopen("/emu/fake_im.txt", "a");
    if (f) { fprintf(f, "FAILED: %s %#llx\n", what, (unsigned long long)a); fclose(f); }
    _exit(3);
}

static unsigned char *cp_page(uint64_t a)
{
    for (unsigned i = 0; i < n_cp; i++) if (cp_at[i] == (a & ~0xfffULL)) return cp_mem[i];
    return 0;
}

static void cp_save(void)
{
    FILE *f = fopen("/emu/cp_now.tmp", "wb");
    if (!f) return;
    for (unsigned i = 0; i < n_cp; i++) { fwrite(&cp_at[i], 8, 1, f); fwrite(cp_mem[i], 1, 4096, f); }
    fclose(f);
    rename("/emu/cp_now.tmp", "/emu/cp_now.bin");
    f = fopen("/emu/cpw_jobs", "w");
    if (f) { fprintf(f, "%u\n", jobs); fclose(f); }
    f = fopen("/emu/cpw_writes", "w");
    if (f) { fprintf(f, "%u\n", writes); fclose(f); }
}

/* The coprocessor's memory as it is when the coprocessor has just started: from a file of (address, 4,096 bytes). */
static void cp_load(const char *path)
{
    FILE *f = fopen(path, "rb");
    for (unsigned i = 0; i < n_cp; i++) free(cp_mem[i]);
    n_cp = 0;
    if (!f) return;
    while (n_cp < MAXP && fread(&cp_at[n_cp], 8, 1, f) == 1) {
        cp_mem[n_cp] = malloc(4096);
        if (!cp_mem[n_cp] || fread(cp_mem[n_cp], 1, 4096, f) != 4096) die("a short coprocessor page", cp_at[n_cp]);
        n_cp++;
    }
    fclose(f);
}

static long num_file(const char *path, long dflt)
{
    long v = dflt;
    FILE *f = fopen(path, "r");
    if (f) { if (fscanf(f, "%li", &v) != 1) v = dflt; fclose(f); }
    return v;
}

/* One transfer of the writer: dir 0 coprocessor -> buffer, 1 buffer -> coprocessor. 0 = done (sen_dma_transfer's answer). */
static int xfer(int dir, uint64_t cp, uint64_t phys, uint32_t len)
{
    static unsigned char b[4096];
    if (len > 4096) return 1;
    long fail_at = num_file("/emu/cp_fail_write", 0);
    transfers++;
    if (dir == 1 && fail_at && (long)++writes == fail_at) { say("WRITER: write %llu (transfer %llu) fails, as asked", writes, transfers); return 1; }
    if (dir == 1 && !fail_at) writes++;
    if (dir == 1) job_writes++;
    for (uint32_t i = 0; i < len; i++) if (!cp_page(cp + i)) { say("WRITER: the model has no coprocessor page at %#llx (transfer %llu fails)", cp + i, transfers); return 1; }
    if (dir == 0) {
        for (uint32_t i = 0; i < len; i++) b[i] = cp_page(cp + i)[(cp + i) & 0xfff];
        if (pwrite(devmem, b, len, (off_t)phys) != (ssize_t)len) return 1;
    } else {
        if (pread(devmem, b, len, (off_t)phys) != (ssize_t)len) return 1;
        for (uint32_t i = 0; i < len; i++) cp_page(cp + i)[(cp + i) & 0xfff] = b[i];
    }
    return 0;
}

static uint64_t ms_now(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return (uint64_t)t.tv_sec * 1000 + (uint64_t)t.tv_nsec / 1000000; }

/* The body's facts (see the top): /emu/body.txt. */
static void read_body(void)
{
    char key[32];
    unsigned long long v, w;
    uint64_t fp_off = 0;
    FILE *f = fopen("/emu/body.txt", "r");
    if (!f) die("no body.txt", 0);
    while (fscanf(f, "%31s %llx", key, &v) == 2) {
        if (!strcmp(key, "fp_off")) fp_off = v;
        else if (!strcmp(key, "stub")) stub_at = v;
        else if (!strcmp(key, "status")) status_at = v;
        else if (!strcmp(key, "sen_alloc")) sen_off[0] = v;
        else if (!strcmp(key, "sen_free")) sen_off[1] = v;
        else if (!strcmp(key, "sen_xfer")) sen_off[2] = v;
        else if (!strcmp(key, "cp_lo")) cp_lo = v;
        else if (!strcmp(key, "cp_hi")) cp_hi = v;
        else if (!strcmp(key, "pool_lo")) pool_lo = v;
        else if (!strcmp(key, "pool_hi")) pool_hi = v;
        else if (!strcmp(key, "dmm_phys")) dmm_phys = v;
        else if (!strcmp(key, "win")) {
            if (fscanf(f, "%llx", &w) != 1 || n_win >= 16) die("a bad window line", v);
            win[n_win][0] = v;
            win[n_win][1] = w;
            n_win++;
        } else die("an unknown key in body.txt", 0);
    }
    fclose(f);
    if (!fp_off || !stub_at || !status_at || !sen_off[0] || !sen_off[1] || !sen_off[2]) die("body.txt lacks a fact", 0);
    fp_at = mwf + fp_off;
}

/* The loader's own coprocessor writer, as core/cpw.S does it. */
static void writer(uint64_t self, uint64_t job)
{
    volatile uint32_t *j32 = (volatile uint32_t *)(uintptr_t)job;
    volatile uint64_t *j64 = (volatile uint64_t *)(uintptr_t)job;
    volatile uint64_t *fp = (volatile uint64_t *)(uintptr_t)fp_at;
    uint32_t n;
    if (j32[5] != 0x32575043) return;                                     /* magic "CPW2" */
    if (*fp == self) *fp = 0;
    j32[3] += 1;
    __sync_synchronize();
    if (j32[0] != 1) return;
    j32[0] = 2;
    j32[2] = 0;
    __sync_synchronize();
    n = j32[1];
    if (j64[4] != sen + sen_off[0] || j64[5] != sen + sen_off[1] || j64[6] != sen + sen_off[2]) {
        say("WRITER: the job block's function addresses are not libsencore.so's (%#llx): the camera would fault here %llu", (unsigned long long)j64[4], 0);
        kill(getpid(), SIGKILL);
    }
    if (n < 1 || n > 64) { j32[0] = 4; return; }
    job_writes = 0;
    for (uint32_t i = 0; i < n; i++) {                                     /* every entry checked first */
        volatile uint32_t *e = j32 + 32 + 4 * i;
        uint32_t op = e[0], len = e[1], cp = e[2], off = e[3], bl = j32[16];
        int good;
        if (op == 1) good = n == 1 && len >= 4096 && len <= 0x20000 && !(len & 4095);
        else if (op == 2) good = n == 1;
        else if (op == 3 || op == 4) {
            uint64_t ph = j64[3];
            good = len >= 64 && len <= 4096 && !(len & 63) && !(cp & 63) && cp >= cp_lo && (uint64_t)cp + len <= cp_hi && !(off & 63)
                   && bl <= 0x20000 && (uint64_t)off + len <= bl && !(ph & 63) && ph >= pool_lo && ph + bl <= pool_hi;
            if (good && op == 4) {
                good = 0;
                for (unsigned w = 0; w < n_win; w++) if (cp >= win[w][0] && (uint64_t)cp + len <= win[w][1]) good = 1;
            }
        } else good = 0;
        if (!good) { say("WRITER: entry %llu refused (op %llu): state 4", i, op); j32[0] = 4; return; }
    }
    for (uint32_t i = 0; i < n; i++) {
        volatile uint32_t *e = j32 + 32 + 4 * i;
        uint32_t op = e[0], len = e[1], cp = e[2], off = e[3];
        uint64_t r = 0;
        if (op == 1) {
            j32[16] = 0;
            if (access("/emu/alloc_fail", F_OK) == 0 || (len > 4096 && access("/emu/alloc_big_fail", F_OK) == 0)) r = 0;
            else { r = dmm_phys; j32[4] = dmm_handle; j64[3] = dmm_phys; }
            j64[7] = r;
            j64[3] = r;
            if (!r) { say("WRITER: dmm_alloc(%llu) gives nothing%.0llu", len, 0); break; }
            j32[16] = len;
            say("WRITER: dmm_alloc: buffer %#llx, handle %#llx", dmm_phys, dmm_handle);
        } else if (op == 2) {
            say("WRITER: dmm_free: handle %#llx%.0llu", j32[4], 0);
            j64[7] = 0;
        } else {
            r = (uint64_t)xfer(op == 4, cp, j64[3] + off, len);
            j64[7] = r;
            if (r) break;
        }
        j32[2] = i + 1;
    }
    __sync_synchronize();
    j32[0] = 3;
    jobs++;
    {
        FILE *lg = fopen("/emu/cpw_log", "a");
        if (lg) { fprintf(lg, "job %u t %llu entries %u done %u writes %u\n", jobs, (unsigned long long)ms_now(), n, j32[2], job_writes); fclose(lg); }
        if ((long)jobs == num_file("/emu/cp_poke_after_job", 0)) {
            unsigned long pa = 0, pv = 0;
            FILE *pk = fopen("/emu/cp_poke", "r");
            if (pk && fscanf(pk, "%li %li", (long *)&pa, (long *)&pv) == 2 && cp_page(pa)) {
                uint32_t v32 = (uint32_t)pv;
                memcpy(cp_page(pa) + (pa & 0xfff), &v32, 4);
                say("WRITER: after this job the camera changes the coprocessor word %#llx to %#llx", pa, pv);
            }
            if (pk) fclose(pk);
        }
    }
    cp_save();
}

static void *monitor(void *arg)
{
    volatile uint64_t *fp = (volatile uint64_t *)(uintptr_t)fp_at;
    volatile uint32_t *status = (volatile uint32_t *)(uintptr_t)status_at;
    long delay = 0;
    int first = 1;
    FILE *f = fopen("/emu/monitor_delay_ms", "r");
    (void)arg;
    if (f) { if (fscanf(f, "%ld", &delay) != 1) delay = 0; fclose(f); }
    for (;;) {
        usleep(300000);
        if (access("/emu/cp_sleep", F_OK) == 0) {                         /* the power switch: the coprocessor starts again with its own memory */
            char path[256] = "/emu/cp_pages.bin";
            FILE *sf = fopen("/emu/cp_sleep", "r");
            if (sf) { if (fscanf(sf, "%255s", path) != 1) strcpy(path, "/emu/cp_pages.bin"); fclose(sf); }
            cp_load(path);
            cp_save();
            unlink("/emu/cp_sleep");
            say("SLEEP: the coprocessor started again with its own memory (%llu pages; transfers so far %llu)", n_cp, transfers);
        }
        if (access("/emu/monitor_off", F_OK) == 0) continue;
        for (int i = 0; i < 128; i++) {
            uint64_t p = *fp, code = *(volatile uint64_t *)(uintptr_t)(status_at + 8), data = *(volatile uint64_t *)(uintptr_t)(status_at + 16);
            uint64_t dlen = *(volatile uint64_t *)(uintptr_t)(status_at + 24);
            if (!p) continue;
            if (first && delay > 0) { usleep((useconds_t)delay * 1000); first = 0; p = *fp; if (!p) continue; }
            first = 0;
            if (p == stub_at) {
                if (memcmp((const void *)(uintptr_t)stub_at, expected, expected_len) != 0) {
                    say("MONITOR: the bytes at the stub's place are not the stub the gate must write (%llu bytes compared): the camera would fault here %llu", expected_len, 0);
                    kill(getpid(), SIGKILL);
                }
                if (*status == 0) {                                   /* what the stub does */
                    void *c, *d;
                    *status = 1;
                    c = mmap(0, 0x10000, PROT_READ | PROT_EXEC, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
                    d = mmap(0, 0x100000, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
                    *(volatile uint64_t *)(uintptr_t)(status_at + 8) = (uint64_t)(uintptr_t)c;
                    *(volatile uint64_t *)(uintptr_t)(status_at + 16) = (uint64_t)(uintptr_t)d;
                    *(volatile uint64_t *)(uintptr_t)(status_at + 24) = 0x100000;
                    __sync_synchronize();
                    *status = (c == MAP_FAILED || d == MAP_FAILED) ? 3 : 2;
                    say("MONITOR: the stub ran: code slot %#llx, data slot %#llx", (unsigned long long)(uintptr_t)c, (unsigned long long)(uintptr_t)d);
                }
                if (*fp == stub_at) *fp = 0;
                continue;
            }
            if (*status == 2 && p == code + 0xf000) {                     /* the loader's own writer */
                uint64_t job = data + (dlen ? dlen : 0x4000) - 0x1000;
                unsigned char want[4096];
                if (access("/emu/cpw_off", F_OK) == 0) continue;
                memcpy(want, cpw_img, cpw_len);
                memcpy(want + cpw_len - 16, &job, 8);
                { uint64_t fpa = fp_at; memcpy(want + cpw_len - 8, &fpa, 8); }
                if (memcmp((const void *)(uintptr_t)p, want, cpw_len) != 0) {
                    say("MONITOR: the bytes at %#llx are not the loader's writer with its literals (%llu bytes compared): the camera would fault here", p, cpw_len);
                    kill(getpid(), SIGKILL);
                }
                writer(p, job);
                continue;
            }
            say("MONITOR: fpUserFunc points at %#llx, neither the stub nor the writer: the camera would fault here %llu", (unsigned long long)p, 0);
            kill(getpid(), SIGKILL);
        }
    }
    return 0;
}

int main(int argc, char **argv)
{
    FILE *f = fopen("/emu/layout.bin", "rb");
    struct region r;
    uint64_t addr;
    static unsigned char page[4096];
    int fd[5] = { -1, -1, -1, -1, -1 };
    pthread_t th;
    const char *me = argc > 0 && argv[0] ? strrchr(argv[0], '/') : 0;
    if (me && !strcmp(me + 1, "al_ram.gate")) { sleep(45); return 0; }   /* a stand-in for a running RAM-only gate */
    for (int k = 1; k < 5; k++) if ((fd[k] = open(files[k], O_RDONLY)) < 0) die(files[k], 0);
    if (!f) die("no layout", 0);
    while (fread(&r, sizeof r, 1, f) == 1) {
        void *want = (void *)(uintptr_t)r.addr;
        void *got = mmap(want, r.len, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_FIXED_NOREPLACE | (r.kind ? 0 : MAP_ANONYMOUS), r.kind ? fd[r.kind] : -1, (off_t)r.off);
        if (got != want) die("a region did not go where the layout wants it", r.addr);
    }
    fclose(f);
    if (!(f = fopen("/emu/pages.bin", "rb"))) die("no pages", 0);
    while (fread(&addr, 8, 1, f) == 1) {
        if (fread(page, 1, 4096, f) != 4096) die("a short page", addr);
        memcpy((void *)(uintptr_t)addr, page, 4096);
    }
    fclose(f);
    f = fopen("/emu/layout.bin", "rb");
    while (fread(&r, sizeof r, 1, f) == 1)
        if (mprotect((void *)(uintptr_t)r.addr, r.len, (int)r.prot)) die("mprotect", r.addr);
    fclose(f);
    for (int k = 1; k < 5; k++) close(fd[k]);
    if (!(f = fopen("/emu/mwf_base", "r")) || fscanf(f, "%lx", (unsigned long *)&mwf) != 1) die("no libMWF base", 0);
    fclose(f);
    if (!(f = fopen("/emu/sen_base", "r")) || fscanf(f, "%lx", (unsigned long *)&sen) != 1) die("no libsencore base", 0);
    fclose(f);
    read_body();
    if (!(f = fopen("/emu/stub_expected.bin", "rb"))) die("no expected stub", 0);
    expected_len = fread(expected, 1, sizeof expected, f);
    fclose(f);
    if (!(f = fopen("/emu/cpw_expected.bin", "rb"))) die("no expected writer", 0);
    cpw_len = fread(cpw_img, 1, sizeof cpw_img, f);
    fclose(f);
    if (cpw_len < 64) die("a short writer", cpw_len);
    cp_load("/emu/cp_pages.bin");
    if (n_win && (devmem = open("/dev/mem", O_RDWR)) < 0) die("no /dev/mem file", 0);   /* a body whose coprocessor facts are not read has no window: no buffer */
    cp_save();
    prctl(PR_SET_NAME, "im.elf");
    if (pthread_create(&th, 0, monitor, 0)) die("no monitor thread", 0);
    say("ready: pid %llu, the stand-in with im.elf, appFw.so, libMWF.so and libsencore.so mapped, libMWF at %#llx", (unsigned long long)getpid(), (unsigned long long)mwf);
    for (;;) pause();
}
