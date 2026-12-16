// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
/*
 * The start through /etc/ld.so.preload was first shown on a camera (an FX2, 2026-11-27) by zayday2255; this hook builds on that.
 *
 * alhook: the part of ArcaneLantern Boot that the camera's dynamic loader puts into every program it starts (the one line of
 * /etc/ld.so.preload names this file). Design: loader/DESIGN.md section 3.
 *
 * In every program its constructor does one thing: it tries to create /tmp_wbshd/al.claim, a file that must not exist yet. The RAM disk
 * is empty after a battery pull or a restart and keeps its files across the power switch, so exactly one program per battery session
 * can make it. Every other program gets "exists" and returns: one system call, no file on flash touched. No clock, no count.
 *
 * The one program that made the file starts a child and waits the instant that child needs to start a second one and end; the program
 * then goes on as if nothing had happened. The second child belongs to nobody. It closes every descriptor it inherited, takes its own
 * session and the ordinary scheduling class, copies /etc/alboot/algate to the RAM disk, checking size and SHA-256 against the values
 * compiled in while it copies, and runs the copy. The gate is a static program: the loader that reads ld.so.preload has no part in
 * starting it, so this file is never loaded into the gate, and the gate starts no program. A start cannot cause another start.
 *
 * Anything not as expected: one line in /tmp_wbshd/al.log and it ends. It writes RAM only. No library is used and nothing is imported
 * (build.py checks, and reads back every system-call number from the built file).
 */
#include "al_sys.h"
#include "al_gatefile.h"                 /* GENERATED: AL_BUILD, AL_GATE_SIZE, al_gate_sha256[32] */

#ifndef FLASH_DIR
#define FLASH_DIR "/etc/alboot"
#endif
#ifndef RUN_DIR
#define RUN_DIR "/tmp_wbshd"
#endif
#define CLAIM RUN_DIR "/al.claim"
#define COPY RUN_DIR "/al.gate"
#define LOG RUN_DIR "/al.log"
#define GATE FLASH_DIR "/algate"
#define GATE_MAX (1024 * 1024)

static void say(const char *a)
{
    i64 fd = sys_open(LOG, O_WRONLY | O_CREAT | O_APPEND, 0600);
    if (fd < 0) return;
    sys_write(fd, "hook: ", 6);
    sys_write(fd, a, slen(a));
    sys_write(fd, "\n", 1);
    sys_close(fd);
}

static void end(void) __attribute__((noreturn));
static void end(void)
{
    sc(NR_exit_group, 0, 0, 0, 0, 0, 0);
    for (;;) { }
}

/* Copy the gate to the RAM disk, hashing what is written. 1 when the copy is complete and is this build's gate. */
static int copy_gate(void)
{
    static u8 blk[4096];
    struct sha s;
    u8 got[32];
    u64 total = 0;
    i64 in = sys_open(GATE, O_RDONLY, 0);
    if (in < 0) { say("the gate is not on flash; nothing started"); return 0; }
    i64 out = sys_open(COPY, O_WRONLY | O_CREAT | O_EXCL, 0700);
    if (out < 0) {
        /* A copy is there already: this is a second start in one battery session, which the claim should have made impossible. The
         * gate is started all the same, if the copy is this build's: it finds its lock taken and removes the loader (Rule D). */
        sys_close(in);
        if (sha_file(COPY, GATE_MAX, got) == (i64)AL_GATE_SIZE && same(got, al_gate_sha256, 32)) return 1;
        say("a copy of the gate is on the RAM disk and is not this build's (or is still being written); nothing started");
        return 0;
    }
    sha_init(&s);
    for (;;) {
        i64 r = sys_read(in, blk, sizeof blk);
        if (r < 0) { total = GATE_MAX + 1; break; }
        if (r == 0) break;
        total += (u64)r;
        if (total > GATE_MAX) break;
        sha_add(&s, blk, (u64)r);
        if (sys_write(out, blk, (u64)r) != r) { total = GATE_MAX + 1; break; }
    }
    sys_close(in);
    sys_close(out);
    sha_end(&s, got);
    if (total != AL_GATE_SIZE || !same(got, al_gate_sha256, 32)) {
        sys_unlink(COPY);
        say("the gate on flash is not this build's; nothing started");
        return 0;
    }
    return 1;
}

static void starter(void) __attribute__((noreturn));
static void starter(void)
{
    struct { int prio; } param = { 0 };
    for (int fd = 0; fd < 1024; fd++) sys_close(fd);                 /* nothing of the program that started us stays open */
    if (sys_open("/dev/null", O_RDWR, 0) == 0) { sc(NR_dup3, 0, 1, 0, 0, 0, 0); sc(NR_dup3, 0, 2, 0, 0, 0, 0); }
    sc(NR_setsid, 0, 0, 0, 0, 0, 0);
    sc(NR_sched_setscheduler, 0, SCHED_OTHER, (i64)&param, 0, 0, 0);  /* not the class of the program we were loaded into */
    if (copy_gate()) {
        const char *argv[] = { "algate", AL_BUILD, 0 };
        const char *envp[] = { 0 };
        sc(NR_execve, (i64)COPY, (i64)argv, (i64)envp, 0, 0, 0);
        say("the gate could not be started");
    }
    end();
}

__attribute__((constructor)) static void alhook(void)
{
#ifndef BROKEN_CLAIM                     /* test build only: every program believes it is the first (rules, section 5.3) */
    i64 fd = sys_open(CLAIM, O_WRONLY | O_CREAT | O_EXCL, 0600);
    if (fd < 0) return;                  /* another program has this battery session, or there is no RAM disk yet */
    sys_close(fd);
#endif
    i64 pid = sc(NR_clone, SIGCHLD, 0, 0, 0, 0, 0);
    if (pid == 0) {
        if (sc(NR_clone, SIGCHLD, 0, 0, 0, 0, 0) == 0) starter();
        end();
    }
    if (pid > 0) sc(NR_wait4, pid, 0, 0, 0, 0, 0);
}
