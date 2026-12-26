// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
// Copyright (C) 2026 Maximapple (contributor; see NOTICE)
/*
 * algate.c: the gate of ArcaneLantern Boot. One source, built twice:
 *   the INSTALLED gate (/etc/alboot/algate: the hook copies it to the RAM disk and runs it, once per battery session), and
 *   the RAM-ONLY gate (-DAL_RAM_TEST: started over USB by the starter library for one try; nothing of it is ever on flash).
 * A plain static program: no library, nothing exec'd, no thread. It reads one file, ALANTERN.BIN, from a memory card and applies
 * the modules in it that are for this camera, into RAM only. The design: DESIGN.md. The rules it keeps: RULES.md.
 *
 * ORDER OF WORK (both gates unless marked):
 *   0.  stand apart (own session, the ordinary scheduling class, every inherited descriptor closed); a hard end by timer;
 *   1.  the RAM lock: one gate per battery session (Rule D). The RAM-only gate has its own lock (al_ram.lock) and never touches
 *       the installed loader's;
 *   2.  the camera application: the process must be named im.elf and be a child of process 1, and stay the same process to the
 *       end. The RAM-only gate is handed the id by its starter, which runs inside the application (/tmp_wbshd/alboot/app.pid); on
 *       a body with the fact the two must agree. RAM-only: the facts a port of the loader needs go into the report here (PROBE
 *       FACTS below). The installed gate does this after step 3 (3b), from THE CAMERA'S FACTS below;
 *   2b. RAM-only: the installed loader's gate first. Its own start of this battery session must be over (or never come), so the
 *       two never write the camera application at once and a try never lands in the installed loader's 60 s;
 *   3.  Sony's check of the settings partition must be over and /etc mounted read-write, 5 s steady;
 *   3b. the installed gate: the camera's facts (/etc/alboot/facts) read and checked: a file that is not there or not sound is a
 *       doubt, and ends in removal (Rule C); then step 2 with the process id they name;
 *   4.  Rules B and C: the counters. A charging start ends here, nothing counted;
 *   5.  Rule A, once a card driver is up: a card whose first sector reads shows that at once; else the card-driver markers, 5 s
 *       steady (the installed gate: the camera's facts; the RAM-only gate: the body's, when its build has them);
 *   6.  the firmware: /version.txt must be this build's body's;
 *   7.  the bundle: ALANTERN.BIN in the root folder of a card (FAT32 or exFAT, read only, through the block node), checked whole
 *       (the format, the signature by the key beside the gate, this camera's target, the core API, the policy). A try-out bundle
 *       is for the RAM-only gate; the installed gate answers "no file";
 *   8.  Rule B's try note before the first write. INJECT when a module needs the slots: the stub into im.elf's unused executable
 *       tail, libMWF.so's unused MonLib::fpUserFunc pointed at it, Sony's monitor thread calls it once, the two mappings reported
 *       in im.elf's unused writable tail. The RAM-only gate uses slots made earlier in the battery session as they are.
 *       THE LOOK, THEN THE WRITES. Every module is first applied to a picture of the camera (the dry run): the interpreter
 *       (interp.c) runs with its reads coming from the application's memory with the writes of the modules before it laid over
 *       them, and from the coprocessor lines the look has read; its writes go into a list. A dry run that meets coprocessor lines
 *       not yet read notes them, and one job of the writer reads them all (a round); the look is run again until it meets none,
 *       then once more with its words said: that run's answers and list are the ones used. Then the list is written in the
 *       modules' order: the application's memory at once (each place must still hold what the look saw), the coprocessor lines
 *       of consecutive modules that write only there in ONE job (each line read, written, read again in the same call; the gate
 *       compares). A place or line that changed since the look, or a write that fails: that module (and any written in the same
 *       call after it) is put back; the modules before it stay; nothing after it is written;
 *   9.  60 awake seconds of the same im.elf, then the try notes go (Rule B). A gate that applied no module marked WAKE ends
 *       here. Otherwise it stays (AFTER THE POWER SWITCH).
 *
 * AFTER THE POWER SWITCH. The power switch puts the camera to sleep: the camera application keeps its memory, and so everything
 * written into it, but the coprocessor starts again with its own memory when the camera wakes. A bundle marks the modules that
 * must be applied again then (a module's `when`: session, or session and WAKE). A gate that applied a module marked WAKE stays for
 * the battery session, asleep but for a look at two clocks four times a second, and after each switch-on puts those modules back:
 *   - it notices the sleep by any one of three signs it reads four times a second (see woke()): the kernel's own count of
 *     the sleeps it came back from grew; the kernel log's clock went back; the kernel's count of time asleep grew. The first
 *     two are what the camera's kernel shows (version 1.7: on the A7 IV no clock a process can read tells of the sleep, so
 *     version 1.6, which had the clocks only, never noticed a switch-on). One sleep is answered once, though its signs come
 *     at different moments (version 1.8). A false alarm costs one look;
 *   - the camera application must still be the same process; one gate at a time (the marker al.pass);
 *   - Sony's check over and /etc read-write for 5 s again, then THE TRY NOTE (Rule B), before anything is written, as at a start;
 *   - the bundle it kept is checked again (its signature too), then the same look and the same writes, for the marked modules
 *     its first pass applied, in their order, with every guard and check: a module whose check does not hold (the dial on MOVIE
 *     at the switch-on, for the raw write buffer) is not put back, and none after it;
 *   - IT NEVER WRITES THE CAMERA APPLICATION THEN, and makes no slots: the application has kept what was written into it. A
 *     marked module whose look asks for a write to the application (a place of it changed since) is not put back, nor any after it;
 *   - up to three looks, 5 s apart, until one writes (the coprocessor may not be up at the first);
 *   - 60 awake seconds of the same im.elf after the last write, then the note goes.
 * It ends when the camera application is gone, when the writer may not be used again, by Rule C, or (the installed gate) when the
 * loader is no longer installed: it asks before it stays and at every switch-on whether the load line still names its hook. It
 * holds no file of /etc open while it waits.
 *
 * THE COPROCESSOR (space CP), through the loader's own writer (cpw.S, compiled into this gate, never code from the card). When a
 * module names the space CP the gate, once: guards libsencore.so's three functions (their first 32 bytes) and Sony's caller as
 * INJECT does; places the writer in the code slot's last 4 KiB and its job block in the data slot's last 4 KiB (a bundle sees the
 * slots less those); has it allocate ONE transfer buffer from the camera's memory manager (128 KiB, or 4 KiB when that is not
 * given; 64-byte aligned, inside the manager's pool, else given back unused); maps that buffer alone through /dev/mem; and at the
 * end unmaps it and has the writer give it back. Every job: the entries into the job block, then fpUserFunc pointed at the
 * writer; the writer clears the pointer itself (one call per job); 15 s without an answer: the pointer cleared, the job
 * cancelled, the writer not used again. The writer checks every entry itself: whole 64-byte lines, reads inside the body's
 * readable range, writes inside the body's compiled windows (none meets an area the camera saves), the buffer inside the pool.
 * THE AV-CAM IMAGE (space AVCAM) is read only: its pages are mapped read-only through /dev/mem on first use.
 *
 * THE RAM-ONLY GATE: the counters on the RAM disk, the report as the kit's result file (not before 10 s), no removal (it says
 * where the installed loader would remove itself). The installed gate applies nothing while a RAM-only gate runs.
 *
 * THE CAMERA'S FACTS (installed gate; version 1.9). Two things about a camera can only be read on that camera: the camera
 * application's process id and the card driver's nodes that are there with or without a card (the markers Rule A waits for). Until
 * 1.8 the installed gate had both compiled in, read on one camera of the body, so no installed gate could be built for a body that
 * no camera had shown them. In 1.9 the install library writes them once, as /etc/alboot/facts, from THIS camera: the process id
 * of this camera's own RAM-only try that worked (the app writes it into the install library's process-id field), which must be
 * the camera application at the install too (two starts, the same id), and the character nodes of /dev named mmc...-char,
 * read at the install. The file is "pid <id>" and 1 to 8 lines "marker <name>"; the gate reads it whole, and anything else is a
 * doubt. The gate itself holds no process id and no marker.
 *
 * PROBE FACTS (RAM-only gate). A try's report carries what a port of the loader to this body needs, read only: the camera
 * application's process id, the text of /version.txt, how /etc and the RAM disk are mounted, the free space of /etc, whether a
 * load line or a loader folder is there already, the block nodes and the card-driver nodes of /dev with their kind and numbers
 * (a card node's size, and whether its first sector reads), the boot mode. So the first report from a body completes that
 * body's facts (catalogue/cameras/<MODEL>/<FW>/platform.json). No serial number, no file of the user's and no setting is read.
 */
#include "al_sys.h"
#include "alb.h"
#include "fatro.h"
#include "appmem.h"
#include "interp.h"
#include "policy.h"                      /* with body.h, GENERATED by build.py: this body's numbers */
#include "markers.h"                     /* GENERATED by build.py: the body's card-driver markers */
#include "stub.h"                        /* GENERATED by build.py: the stub's bytes, its literal's place, Sony's caller's bytes */
#include "cpw.h"                         /* GENERATED by build.py: the writer's bytes and literals, libsencore.so's three functions' first bytes */
#define AL_MODS 64u
#define AL_MOD_NO_SLOT 100
#define AL_MOD_PUT_BACK 101

#ifndef AL_BUILD_ID
#define AL_BUILD_ID "unset"
#endif
#ifndef AL_VERSION
#define AL_VERSION "unset"
#endif
#define RUN "/tmp_wbshd"
#ifdef AL_RAM_TEST
#define REPORT RUN "/readcheck_result.txt"
#define REPORT_TMP RUN "/al_result.tmp"
#define FLASH RUN "/alboot"
#else
#define REPORT RUN "/al_report.txt"
#define REPORT_TMP RUN "/al_report.tmp"
#define FLASH "/etc/alboot"
#endif
#ifdef AL_RAM_TEST
#define LOCK RUN "/al_ram.lock"          /* the RAM-only gate's own lock: one RAM try per battery session */
#define APP_PIDF FLASH "/app.pid"        /* the camera application's process id, as its starter wrote it */
#define INSTALLED_LOCK RUN "/al.lock"    /* the installed loader's: there = its gate started in this battery session */
#define INSTALLED_GATE "/etc/alboot/algate"
#define AL_HARD_END_S 600                /* it may wait up to 240 s for the installed loader's gate first */
#else
#define LOCK RUN "/al.lock"
#define AL_HARD_END_S 300
#define FACTS FLASH "/facts"             /* the camera's facts, written once by the install library (version 1.9) */
#endif
#define GATE_PROG "al.gate"              /* the installed loader's gate, as its hook runs it (/tmp_wbshd/al.gate) */
#define RAM_GATE_PROG "al_ram.gate"      /* the RAM-only gate, as its starter runs it (/tmp_wbshd/al_ram.gate) */
#ifndef AL_UDM_BOOTMODE
#define AL_UDM_BOOTMODE "/proc/udm/upm_bootmode"  /* an emulation-only build may name another file (a PC kernel has no /proc/udm) */
#endif
#define CTR FLASH "/ctr"
#define PRELOAD "/etc/ld.so.preload"
#define HOOK_PATH FLASH "/alhook.so"
#define NAME "ALANTERN.BIN"
#define PASS RUN "/al.pass"              /* one gate at work at a time: made (it must not exist) before a gate's work, deleted after it */
#define INSTALLED_REPORT RUN "/al_report.txt"
#ifdef AL_RAM_TEST
#define LATER_REPORT RUN "/al_ram_report.txt"      /* the RAM-only gate's report after its first: the kit's result file is written once */
#define LATER_REPORT_TMP RUN "/al_ram_report.tmp"
#endif
#define AL_MOD_NOT_BACK 102              /* a pass after a switch-on: not a module it puts back */
#define AL_MOD_APP 103                   /* a pass after a switch-on: the module would write the camera application; not put back */
#define CLOCK_BOOTTIME_ID 7

#define NR_chdir 49
#define NR_lseek 62
#define NR_pread64 67
#define NR_pwrite64 68
#define NR_statfs 43
#define NR_newfstatat 79
#define NR_fstat 80
#define NR_nanosleep 101
#define NR_setitimer 103
#define NR_clock_gettime 113
#define NR_sched_setscheduler 119
#define NR_sched_getscheduler 120
#define NR_rt_sigaction 134
#define NR_rt_sigprocmask 135
#define NR_geteuid 175
#define NR_mmap 222
#define NR_munmap 215
#define F_SYNC 0x101000                  /* O_SYNC on AArch64: the uncached mapping the kit uses for these buffers */
#define O_DIRECT 0x10000                 /* AArch64 */
#define O_CLOEXEC 02000000
#define AT_SYMLINK_NOFOLLOW 0x100
#define S_IFMT 0170000
#define S_IFREG 0100000
#define S_IFBLK 0060000
#define S_IFCHR 0020000
#define DT_BLK 6
#define ENOENT 2
#define ENOTDIR 20
#define EISDIR 21
#define EINVAL 22
#define EPERM 1

/* ---------------------------------------------------------------- the report */
static char logbuf[64 * 1024];
static u64 logn;

static void put(const char *s) { while (*s && logn < sizeof logbuf - 256) logbuf[logn++] = *s++; }
static void putb(const char *s, u64 n) { for (u64 i = 0; i < n && logn < sizeof logbuf - 256; i++) logbuf[logn++] = s[i]; }
static void putn(u64 v) { char t[24]; utoa(v, t); put(t); }
static void putd(i64 v) { if (v < 0) { put("-"); putn((u64)-v); } else putn((u64)v); }
static void putx(u64 v) { static const char d[] = "0123456789abcdef"; char t[19]; int i = 18; t[i] = 0; do { t[--i] = d[v & 15]; v >>= 4; } while (v); t[--i] = 'x'; t[--i] = '0'; put(t + i); }
static void line(const char *a) { put(a); put("\n"); }

static i64 slurp(const char *path, u8 *buf, u64 cap)
{
    i64 fd = sys_open(path, O_RDONLY, 0), r;
    u64 n = 0;
    if (fd < 0) return fd;
    while (n < cap && (r = sys_read(fd, buf + n, cap - n)) > 0) n += (u64)r;
    sys_close(fd);
    return (i64)n;
}

/* "[uptime] " at the head of a line: the seconds since the camera started, as /proc/uptime gives them. */
static void stamp(void)
{
    static u8 b[64];
    i64 n = slurp("/proc/uptime", b, sizeof b - 1), k = 0;
    put("[");
    while (k < n && b[k] != ' ' && b[k] != '\n') k++;
    putb((const char *)b, n > 0 ? (u64)k : 0);
    put("] ");
}

static i64 t0;
static i64 now_s(void)
{
    i64 ts[2] = { 0, 0 };
    sc(NR_clock_gettime, 1, (i64)ts, 0, 0, 0, 0);
    return ts[0];
}

static void nap(u64 ms);
static void pass_give(void);
#ifdef AL_RAM_TEST
static int later;                        /* 1 once the kit's result file holds this gate's finished first report */
#endif
static u64 log_keep;                     /* the report's length when this gate began to stay: a switch-on's lines are written after it */

static void flush(int final)
{
    const char *file = REPORT, *tmp = REPORT_TMP;
    i64 fd;
    u64 n = logn;
#ifdef AL_RAM_TEST
    if (later) { file = LATER_REPORT; tmp = LATER_REPORT_TMP; }
    else {
        i64 el = now_s() - t0;
        if (el < 10) { if (!final) return; nap((u64)(10 - el) * 1000); }
    }
#endif
    if (final) {
        char t[24];
        static const char lead[] = "== done, bytes written before this line: ";
        for (u64 i = 0; lead[i]; i++) logbuf[n++] = lead[i];
        utoa(n, t);                                                        /* the runner's rule: where the number starts */
        for (u64 i = 0; t[i]; i++) logbuf[n++] = t[i];
        logbuf[n++] = '\n';
    }
    fd = sys_open(tmp, O_WRONLY | O_CREAT | O_TRUNC, 0600);
    if (fd < 0) return;
    if (sys_write(fd, logbuf, n) == (i64)n) { sys_close(fd); sc(NR_renameat, AT_FDCWD, (i64)tmp, AT_FDCWD, (i64)file, 0, 0); }
    else { sys_close(fd); sys_unlink(tmp); }
}

static void end(const char *verdict) __attribute__((noreturn));
static void end(const char *verdict)
{
    stamp(); put("END: "); line(verdict);
    flush(1);
    pass_give();
    sc(NR_exit_group, 0, 0, 0, 0, 0, 0);
    for (;;) { }
}

static void nap(u64 ms)
{
    i64 ts[2] = { (i64)(ms / 1000), (i64)(ms % 1000) * 1000000 };
    sc(NR_nanosleep, (i64)ts, 0, 0, 0, 0, 0);                              /* CLOCK_MONOTONIC: it stands still while the camera sleeps */
}

static void *room(u64 n)
{
    i64 r = sc(NR_mmap, 0, (i64)n, 3, 0x22, -1, 0);
    return r < 0 && r > -4096 ? 0 : (void *)r;
}

/* ---------------------------------------------------------------- standing apart (as it has run on a camera) */
static u32 inherited;
static i64 own_session, was_class;

static void stand_apart(void)
{
    static u8 ents[4096];
    u64 ign[4] = { 1, 0, 0, 0 }, none = 0;
    i64 prio[1] = { 0 }, fd, n;
    own_session = sc(NR_setsid, 0, 0, 0, 0, 0, 0);
    sc(NR_rt_sigaction, 1, (i64)ign, 0, 8, 0, 0);
    sc(NR_rt_sigaction, 13, (i64)ign, 0, 8, 0, 0);
    sc(NR_rt_sigprocmask, 2, (i64)&none, 0, 8, 0, 0);
    was_class = sc(NR_sched_getscheduler, 0, 0, 0, 0, 0, 0);
    if (was_class != 0) sc(NR_sched_setscheduler, 0, 0, (i64)prio, 0, 0, 0);
    for (fd = 0; fd < 1024; fd++)
        if (sys_close(fd) == 0) inherited++;
    for (int pass = 0; pass < 4; pass++) {
        u32 more = 0;
        fd = sys_open("/proc/self/fd", O_RDONLY | O_DIRECTORY, 0);
        if (fd < 0) break;
        while ((n = sc(NR_getdents64, fd, (i64)ents, sizeof ents, 0, 0, 0)) > 0)
            for (i64 o = 0; o < n;) {
                const u8 *d = ents + o;
                const u8 *nm = d + 19;
                i64 v = 0;
                int num = *nm != 0;
                for (; *nm; nm++) { if (*nm < '0' || *nm > '9' || v > 100000000) { num = 0; break; } v = v * 10 + (*nm - '0'); }
                if (num && v != fd && sys_close(v) == 0) { inherited++; more++; }
                o += (u32)d[16] | ((u32)d[17] << 8);
            }
        sys_close(fd);
        if (!more) break;
    }
}

/* ---------------------------------------------------------------- processes */
/* Field k (1 = pid) of /proc/<pid>/stat, counted after the name in parentheses. */
static i64 stat_field(const char *pid, int k)
{
    static u8 b[1024];
    char path[48];
    i64 n, r, v = 0;
    int f = 3;
    join(path, sizeof path, "/proc/", pid);
    join(path, sizeof path, path, "/stat");
    n = slurp(path, b, sizeof b - 1);
    if (n <= 0) return -1;
    for (r = n; r > 0 && b[r - 1] != ')'; r--) { }
    if (r <= 0 || r >= n) return -1;
    r++;                                                                   /* past the space after ')': field 3 (the state) starts here */
    while (r < n && f < k) { if (b[r] == ' ') f++; r++; }                  /* r: the first byte of field k */
    if (f != k || r >= n) return -1;
    if (k == 3) return b[r];
    for (; r < n && b[r] >= '0' && b[r] <= '9'; r++) v = v * 10 + (b[r] - '0');
    return v;
}

/* How many processes other than this one run the program `prog` (field 2 of /proc/<pid>/stat, between its parentheses). */
static u32 count_prog(const char *prog)
{
    static u8 ents[4096], b[128];
    char path[48], me[24];
    u32 count = 0;
    u64 m = slen(prog);
    i64 fd = sys_open("/proc", O_RDONLY | O_DIRECTORY, 0), n;
    if (fd < 0) return 0;
    utoa((u64)sc(NR_getpid, 0, 0, 0, 0, 0, 0), me);
    while ((n = sc(NR_getdents64, fd, (i64)ents, sizeof ents, 0, 0, 0)) > 0)
        for (i64 o = 0; o < n;) {
            const u8 *d = ents + o;
            const char *nm = (const char *)d + 19;
            i64 k, i = 0;
            o += (u32)d[16] | ((u32)d[17] << 8);
            if (nm[0] < '1' || nm[0] > '9' || streq(nm, me)) continue;
            join(path, sizeof path, "/proc/", nm);
            join(path, sizeof path, path, "/stat");
            k = slurp(path, b, sizeof b);
            while (i < k && b[i] != '(') i++;
            if (i + 1 + (i64)m < k && same(b + i + 1, (const u8 *)prog, m) && b[i + 1 + m] == ')') {
                for (i64 j = i + 2 + (i64)m; j + 1 < k; j++)              /* a zombie (state Z) has ended */
                    if (b[j] == ' ') { if (b[j + 1] != 'Z' && b[j + 1] != 'X') count++; break; }
            }
        }
    sys_close(fd);
    return count;
}

static i64 app_start;                                                      /* im.elf's start time (field 22) */

/* The camera application's process id. The RAM-only gate: the id its starter handed it (the starter runs inside the application,
 * so it is that process's own id); on a body with the fact the two must agree. The installed gate: the camera's facts (version
 * 1.9). Either way the paths under /proc are put together here, and app_is_ours() must hold before anything is done. */
static char app_pid[8], app_comm[24], app_maps[24], app_mem[24], app_cmdline[28];

static int app_paths(void)
{
    return join(app_comm, sizeof app_comm, "/proc/", app_pid) && join(app_comm, sizeof app_comm, app_comm, "/comm")
        && join(app_maps, sizeof app_maps, "/proc/", app_pid) && join(app_maps, sizeof app_maps, app_maps, "/maps")
        && join(app_mem, sizeof app_mem, "/proc/", app_pid) && join(app_mem, sizeof app_mem, app_mem, "/mem")
        && join(app_cmdline, sizeof app_cmdline, "/proc/", app_pid) && join(app_cmdline, sizeof app_cmdline, app_cmdline, "/cmdline");
}

/* A process id as text: 1 to 5 digits, no leading zero, 2 to 32767, then a line end at b[k]. Copied into app_pid; its length, or 0. */
static u64 pid_text(const u8 *b, i64 n)
{
    u64 k = 0, v = 0;
    while (k < 5 && (i64)k < n && b[k] >= '0' && b[k] <= '9') { v = v * 10 + (u64)(b[k] - '0'); app_pid[k] = (char)b[k]; k++; }
    app_pid[k] = 0;
    if (!k || (i64)k >= n || b[k] != '\n' || b[0] == '0' || v < 2 || v > 32767) { app_pid[0] = 0; return 0; }
    return k;
}

/* ---------------------------------------------------------------- the card-driver markers */
#define MK_MAX 8u
#define MK_NAME 32u
static char mk[MK_MAX][5 + MK_NAME + 1];                                   /* "/dev/<name>" */
static u32 n_mk;

/* One marker by its name in /dev: mmc...-char (the card driver's character nodes: every body's devno.ko names mmca-char, mmcb-char,
 * mmcc-char), a-z, 0-9 and '-', at most 32 of them, at most 8 markers. 1 = taken. */
__attribute__((unused)) static int mk_add(const u8 *nm, u64 len)
{
    if (len < 9 || len > MK_NAME || n_mk >= MK_MAX || !same(nm, (const u8 *)"mmc", 3) || !same(nm + len - 5, (const u8 *)"-char", 5)) return 0;
    for (u64 i = 0; i < len; i++)
        if (!((nm[i] >= 'a' && nm[i] <= 'z') || (nm[i] >= '0' && nm[i] <= '9') || nm[i] == '-')) return 0;
    join(mk[n_mk], sizeof mk[0], "/dev/", "");
    for (u64 i = 0; i < len; i++) mk[n_mk][5 + i] = (char)nm[i];
    mk[n_mk][5 + len] = 0;
    n_mk++;
    return 1;
}

static int markers_up(void)
{
    static u8 st[128];
    for (u32 i = 0; i < n_mk; i++)
        if (sc(NR_newfstatat, AT_FDCWD, (i64)mk[i], (i64)st, 0, 0, 0) == 0) return 1;
    return 0;
}

#ifdef AL_RAM_TEST

/* 1 = an id to use; 0 = none (the reason in the report). */
static int take_app_pid(void)
{
    static u8 b[16];
    i64 n = slurp(APP_PIDF, b, sizeof b);
    u64 k = pid_text(b, n);
    if (!k || n != (i64)k + 1) {
        app_pid[0] = 0;
        stamp(); line("the camera application's process id was not handed over (" APP_PIDF ": a number and a line end, written by the starter)");
        return 0;
    }
    stamp(); put("camera application: process "); put(app_pid); put(", handed over by the starter (it runs inside the application)");
#ifdef AL_APP_PID_S
    if (!streq(app_pid, AL_APP_PID_S)) { line("; this body's fact is process " AL_APP_PID_S ": NOT the same"); return 0; }
    line("; this body's fact is process " AL_APP_PID_S ": the same");
#else
    line("; this build holds no fact of this body's to compare it with");
#endif
    return app_paths();
}

/* The body's card-driver markers, when its build has them (read on a camera of the body); a body without them has none. */
static void body_markers(void)
{
#if AL_N_MARKERS > 0
    static const char *const m[] = { AL_MARKERS };
    for (u32 i = 0; i < AL_N_MARKERS; i++) mk_add((const u8 *)m[i] + 5, slen(m[i]) - 5);
#endif
}
#else
/* The camera's facts (version 1.9): the whole file, or nothing. 1 = sound, and the process id and the markers are taken. */
static int take_facts(void)
{
    static u8 b[512];
    i64 n = slurp(FACTS, b, sizeof b), i;
    u64 k;
    n_mk = 0;
    if (n < 8 || n >= (i64)sizeof b || !same(b, (const u8 *)"pid ", 4) || !(k = pid_text(b + 4, n - 4))) return 0;
    for (i = 4 + (i64)k + 1; i < n;) {
        i64 s;
        if (n - i < 9 || !same(b + i, (const u8 *)"marker ", 7)) return 0;
        s = i += 7;
        while (i < n && b[i] != '\n') i++;
        if (i >= n || !mk_add(b + s, (u64)(i - s))) return 0;
        i++;
    }
    return n_mk > 0 && app_paths();
}
#endif

static int app_is_ours(void)
{
    static u8 b[16];
    i64 n = slurp(app_comm, b, sizeof b);
    if (n != 7 || !same(b, (const u8 *)"im.elf\n", 7)) return 0;
    if (stat_field(app_pid, 4) != 1) return 0;
    return app_start == 0 || stat_field(app_pid, 22) == app_start;
}

/* Calls fn(pid, text, length) for every process, with its command line (NULs as spaces) or, when it has none, its maps when `maps`. */
static u32 each_process(void (*fn)(const char *pid, const char *text, u64 n, void *ctx), void *ctx, int maps)
{
    static u8 ents[4096];
    static char text[16384];
    char path[64];
    u32 count = 0;
    i64 fd = sys_open("/proc", O_RDONLY | O_DIRECTORY, 0), n;
    if (fd < 0) return 0;
    while ((n = sc(NR_getdents64, fd, (i64)ents, sizeof ents, 0, 0, 0)) > 0)
        for (i64 o = 0; o < n;) {
            const u8 *d = ents + o;
            const char *nm = (const char *)d + 19;
            o += (u32)d[16] | ((u32)d[17] << 8);
            if (nm[0] < '1' || nm[0] > '9') continue;
            join(path, sizeof path, "/proc/", nm);
            join(path, sizeof path, path, maps ? "/maps" : "/cmdline");
            if (maps) {
                i64 mfd = sys_open(path, O_RDONLY, 0), r;
                if (mfd < 0) continue;
                while ((r = sys_read(mfd, text, sizeof text)) > 0) fn(nm, text, (u64)r, ctx);
                sys_close(mfd);
            } else {
                i64 k = slurp(path, (u8 *)text, sizeof text - 1);
                if (k < 0) continue;
                for (i64 i = 0; i < k; i++) if (!text[i]) text[i] = ' ';
                fn(nm, text, (u64)k, ctx);
            }
            count++;
        }
    sys_close(fd);
    return count;
}

static int has(const char *t, u64 n, const char *w)
{
    u64 m = slen(w);
    for (u64 i = 0; i + m <= n; i++) if (same((const u8 *)t + i, (const u8 *)w, m)) return 1;
    return 0;
}

static void log_process(const char *pid, const char *t, u64 n, void *ctx)
{
    (void)ctx;
    if (!n) return;
    put("  "); put(pid); put(" ");
    putb(t, n > 100 ? 100 : n);
    put("\n");
}

static void count_check(const char *pid, const char *t, u64 n, void *ctx)
{
    (void)pid;
    if (has(t, n, "fserr.sh") || has(t, n, "dosfsck")) (*(u32 *)ctx)++;
}

static void count_maps(const char *pid, const char *t, u64 n, void *ctx)
{
    (void)pid;
    if (has(t, n, HOOK_PATH)) (*(u32 *)ctx)++;                              /* (a line cut between two reads is missed: the wait repeats) */
}

/* Is /etc mounted read-write as a FAT volume? */
static int etc_rw(void)
{
    static u8 m[16384];
    i64 n = slurp("/proc/mounts", m, sizeof m - 1);
    for (i64 i = 0; i < n; i++)
        if (i == 0 || m[i - 1] == '\n') {
            i64 j = i;
            while (j < n && m[j] != ' ' && m[j] != '\n') j++;
            if (j + 13 <= n && same(m + j, (const u8 *)" /etc vfat rw", 13)) return 1;
        }
    return 0;
}

/* Sony's check of the partition is over and /etc is mounted read-write, 5 s in a row (up to 120 s). Once true, it stays true for
 * this gate: nothing it does after that may meet the partition while Sony unmounts or repairs it. */
static int etc_ready;

static int wait_etc(void)
{
    if (etc_ready) return 1;
    for (int i = 0, steady = 0; i < 240; i++) {
        u32 busy = 0;
        each_process(count_check, &busy, 0);
        steady = !busy && etc_rw() ? steady + 1 : 0;
        if (steady >= 10) return etc_ready = 1;
        nap(500);
    }
    return 0;
}

/* ---------------------------------------------------------------- the counters, through one handle on /etc/alboot/ctr */
static i64 ctr = -1;

/* 0 absent, 1 an empty file, -1 anything else (a doubt) */
static int counter(const char *name)
{
    static u8 st[128];
    i64 r = sc(NR_newfstatat, ctr, (i64)name, (i64)st, AT_SYMLINK_NOFOLLOW, 0, 0);
    if (r == -ENOENT) return 0;
    if (r < 0) return -1;
    return ((*(u32 *)(st + 16)) & S_IFMT) == S_IFREG && *(i64 *)(st + 48) == 0 ? 1 : -1;
}

static int make_counter(const char *name)
{
    i64 fd = sc(NR_openat, ctr, (i64)name, O_WRONLY | O_CREAT | O_EXCL, 0600, 0, 0);
    if (fd < 0) return 0;
    sys_close(fd);
    return 1;
}

static int drop_counter(const char *name)
{
    i64 r = sc(NR_unlinkat, ctr, (i64)name, 0, 0, 0, 0);
    return r == 0 || r == -ENOENT;
}

/* Rule C: scan /etc/alboot/ctr via NR_getdents64 (61 on AArch64); only ".", "..", "try.1", "try.2", and "nocard" may exist. */
static int ctr_names_ok(void)
{
    static u8 ents[4096];
    i64 dfd = sc(NR_openat, ctr, (i64)".", O_RDONLY | O_DIRECTORY, 0, 0, 0), n;
    int ok = 1;
    if (dfd < 0) return 0;
    while ((n = sc(NR_getdents64, dfd, (i64)ents, sizeof ents, 0, 0, 0)) > 0) {
        for (i64 o = 0; o < n;) {
            u32 reclen;
            const char *nm;
            if (o + 20 > n) { ok = 0; break; }
            reclen = (u32)ents[o + 16] | ((u32)ents[o + 17] << 8);
            if (reclen < 20 || o + (i64)reclen > n) { ok = 0; break; }
            nm = (const char *)ents + o + 19;
            {
                u32 max_len = reclen - 19, k = 0;
                while (k < max_len && nm[k]) k++;
                if (k == max_len) { ok = 0; break; }
            }
            if (!streq(nm, ".") && !streq(nm, "..") && !streq(nm, "try.1") && !streq(nm, "try.2") && !streq(nm, "nocard")) {
                ok = 0;
                break;
            }
            o += (i64)reclen;
        }
        if (!ok) break;
    }
    sys_close(dfd);
    return ok && n == 0;
}

/* Rule B's try note, once, before the first write (try.2 if try.1 is there from a start before). 0 = taken. */
static int n1_at_start, noted;
static int take_note(void *ctx)
{
    (void)ctx;
    if (noted) return 0;
    if (!make_counter(n1_at_start ? "try.2" : "try.1")) return 1;
    noted = 1;
    stamp(); put("try note taken: "); line(n1_at_start ? "try.2" : "try.1");
    flush(0);
    return 0;
}

/* ---------------------------------------------------------------- removal */
static void removal(const char *why) __attribute__((noreturn));
static void removal(const char *why)
{
    static const char *const counters[] = { "try.1", "try.2", "nocard" };
    i64 r;
    stamp(); put("REMOVAL: "); line(why);
#ifdef AL_RAM_TEST
    end("RAM-only test: nothing is installed, so nothing is removed; the installed loader removes itself here");
#endif
    flush(0);
    if (!wait_etc()) end("REMOVAL NOT DONE: Sony's check of the partition did not end, or /etc is not read-write, within 120 s (the next start tries again)");
    r = sys_unlink(PRELOAD);
    put("  1. "); put(PRELOAD); put(": "); putd(r); line(r == 0 ? " deleted" : r == -ENOENT ? " (already absent)" : "");
    if (r != 0 && r != -ENOENT) {
        flush(0);
        end("REMOVAL STOPPED: the load line could not be deleted, so nothing else is (the loader stays able to try again at the next start)");
    }
    flush(0);
    for (u32 i = 0; i < 3; i++) {                                         /* a counter that is a folder (a damage, Rule C) goes too */
        r = ctr >= 0 ? sc(NR_unlinkat, ctr, (i64)counters[i], 0, 0, 0, 0) : -9;
        if (r == -EISDIR || r == -EPERM) r = sc(NR_unlinkat, ctr, (i64)counters[i], AT_REMOVEDIR, 0, 0, 0);
        if (r != -ENOENT) { put("  2. ctr/"); put(counters[i]); put(": "); putd(r); line(""); }
    }
    if (ctr >= 0) { sys_close(ctr); ctr = -1; }
    r = sys_rmdir(CTR);
    if (r == -ENOTDIR) r = sys_unlink(CTR);                                 /* ctr made a file (a damage, Rule C) */
    put("  2. " CTR ": "); putd(r); line("");
    r = sys_unlink(FLASH "/algate"); put("  2. " FLASH "/algate: "); putd(r); line("");
    r = sys_unlink(FLASH "/owner.pub"); put("  2. " FLASH "/owner.pub: "); putd(r); line("");
#ifndef AL_RAM_TEST
    r = sys_unlink(FACTS);
    if (r == -EISDIR || r == -EPERM) r = sys_rmdir(FACTS);                  /* the facts made a folder (a damage, Rule C) */
    put("  2. " FACTS ": "); putd(r); line("");
#endif
    flush(0);
    for (int i = 0; i < 120; i++) {                                         /* the hook last, once no program has it mapped */
        u32 mapped = 0;
        each_process(count_maps, &mapped, 1);
        if (!mapped) {
            r = sys_unlink(HOOK_PATH); put("  2. " HOOK_PATH ": "); putd(r); line("");
            r = sys_rmdir(FLASH);      put("  2. " FLASH ": "); putd(r); line("");
            end("REMOVED: the load line, then the loader's files; the next start is a stock one");
        }
        if (i == 0) { stamp(); put("  the hook is still mapped by "); putn(mapped); line(" program(s): waiting (up to 120 s)"); flush(0); }
        nap(1000);
    }
    end("REMOVED (the load line, the gate, the key, the facts, the counters); the hook file is left because a program still maps it: it is inert now, the USB uninstall removes it");
}

/* ---------------------------------------------------------------- the card */
static u8 blk[4096] __attribute__((aligned(4096)));
static u64 blk_at = ~0ULL;
static i64 card_fd;

static int card_read(void *ctx, u64 off, u8 *buf, u32 n)
{
    (void)ctx;
    for (u32 i = 0; i < n; i++) {
        u64 a = (off + i) & ~4095ULL;
        if (a != blk_at) {
            i64 r = sc(NR_pread64, card_fd, (i64)blk, 4096, (i64)a, 0, 0);
            if (r < 0) { blk_at = ~0ULL; return 1; }
            for (i64 k = r; k < 4096; k++) blk[k] = 0;
            blk_at = a;
        }
        buf[i] = blk[(off + i) & 4095];
    }
    return 0;
}

static char nodes[16][24];
static u32 n_nodes;

static void list_nodes(void)
{
    static u8 ents[8192];
    i64 fd = sys_open("/dev", O_RDONLY | O_DIRECTORY, 0), n;
    n_nodes = 0;
    if (fd < 0) return;
    while ((n = sc(NR_getdents64, fd, (i64)ents, sizeof ents, 0, 0, 0)) > 0)
        for (i64 o = 0; o < n;) {
            const u8 *d = ents + o;
            const char *nm = (const char *)d + 19;
            o += (u32)d[16] | ((u32)d[17] << 8);
            if (d[18] == DT_BLK && ((nm[0] == 'm' && nm[1] == 'm' && nm[2] == 'c') || (nm[0] == 'n' && nm[1] == 'v' && nm[2] == 'm' && nm[3] == 'e'))
                && slen(nm) < sizeof nodes[0] && n_nodes < 16)
                join(nodes[n_nodes++], sizeof nodes[0], nm, "");
        }
    sys_close(fd);
    for (u32 i = 0; i < n_nodes; i++)                                      /* a partition before its disk ("mmca1" before "mmca") */
        for (u32 j = i + 1; j < n_nodes; j++) {
            u32 k = 0;
            while (nodes[i][k] && nodes[i][k] == nodes[j][k]) k++;
            if ((u8)nodes[i][k] < (u8)nodes[j][k]) { char t[24]; join(t, sizeof t, nodes[i], ""); join(nodes[i], sizeof nodes[i], nodes[j], ""); join(nodes[j], sizeof nodes[j], t, ""); }
        }
}

/* A card: a node that is not empty and whose first sector reads. */
static int card_present(void)
{
    static u8 sec[4096] __attribute__((aligned(4096)));
    char path[48];
    list_nodes();
    for (u32 i = 0; i < n_nodes; i++) {
        i64 fd, size, r;
        join(path, sizeof path, "/dev/", nodes[i]);
        fd = sys_open(path, O_RDONLY | O_CLOEXEC, 0);
        if (fd < 0) continue;
        size = sc(NR_lseek, fd, 0, 2, 0, 0, 0);
        r = size > 0 ? sc(NR_pread64, fd, (i64)sec, 512, 0, 0, 0) : -1;
        sys_close(fd);
        if (r == 512) { put("card: "); put(nodes[i]); put(", "); putd(size); line(" bytes, its first sector reads"); return 1; }
    }
    return 0;
}

static u8 *bundle;
static u64 bundle_len;

static int try_card(const char *name, const char *file)
{
    static u8 sec[512];
    char path[64];
    struct fat_io io;
    struct fat_file f;
    i64 size, n;
    int e;
    join(path, sizeof path, "/dev/", name);
    card_fd = sys_open(path, O_RDONLY | O_DIRECT | O_CLOEXEC, 0);
    if (card_fd == -EINVAL) card_fd = sys_open(path, O_RDONLY | O_CLOEXEC, 0);
    put("  card "); put(name); put(": ");
    if (card_fd < 0) { put("cannot be opened for reading ("); putd(card_fd); line(")"); return 0; }
    blk_at = ~0ULL;
    size = sc(NR_lseek, card_fd, 0, 2, 0, 0, 0);
    e = size <= 0 ? FAT_E_IO : FAT_OK;
    io.read = card_read;
    io.ctx = 0;
    if (!e) e = fat_volume(card_read, 0, (u64)size, sec, &io.base, &io.size);
    if (!e) e = fat_open(&io, sec);
    if (!e) { put(io.exfat ? "exFAT, " : "FAT32, "); e = fat_find(&io, file, &f, sec); }
    if (e) {
        if (e == FAT_E_NOT_FOUND) { put("no "); put(file); put(" in its root folder"); }
        else put(e == FAT_E_FORMAT ? "not a FAT32 or exFAT volume" : "could not be read");
        put(" ("); putd(e); line(")");
        sys_close(card_fd);
        return 0;
    }
    put(file); put(" there, "); putn(f.size); put(" bytes");
    if (f.size < 3 * ALB_BLOCK || f.size > ALB_MAX_FILE) { line(": not the size of a bundle"); sys_close(card_fd); return 0; }
    bundle = room((f.size + 4095) & ~4095ULL);
    n = bundle ? fat_read(&io, &f, bundle, f.size, sec) : FAT_E_IO;
    sys_close(card_fd);
    if (n != (i64)f.size) { put(": could not be read ("); putd(n); line(")"); return 0; }
    bundle_len = f.size;
    line(": read");
    return 1;
}

/* ---------------------------------------------------------------- the camera application's memory */
static i64 mem_fd = -1;
static int mem_rd(void *io, u64 at, u8 *buf, u32 n) { (void)io; return sc(NR_pread64, mem_fd, (i64)buf, n, (i64)at, 0, 0) != (i64)n; }
static int mem_wr(void *io, u64 at, const u8 *buf, u32 n) { (void)io; return sc(NR_pwrite64, mem_fd, (i64)buf, n, (i64)at, 0, 0) != (i64)n; }

static struct app_map maps[APP_MAPS];
static struct app app;
static char *maps_text;
static i64 maps_len;

static int read_maps(void)
{
    if (!maps_text) maps_text = room(1024 * 1024);
    maps_len = maps_text ? slurp(app_maps, (u8 *)maps_text, 1024 * 1024) : -1;
    return maps_len > 0 && maps_len < 1024 * 1024;
}

/* The mapping of the camera application that holds addr (from its list of mappings): its first address, its end, its permissions, whether it is anonymous, and whether its
 * path ends with `tail` (tail 0: not asked). 0 = not found. */
static int map_of(u64 addr, u64 *lo, u64 *hi, char perms[5], int *anon, const char *tail, int *tail_ok)
{
    const char *p = maps_text, *end = maps_text + maps_len;
    while (p < end) {
        const char *eol = p;
        u64 a = 0, b = 0;
        while (eol < end && *eol != '\n') eol++;
        while (p < eol && *p != '-') { a = a << 4 | (u64)(*p >= 'a' ? *p - 'a' + 10 : *p - '0'); p++; }
        p++;
        while (p < eol && *p != ' ') { b = b << 4 | (u64)(*p >= 'a' ? *p - 'a' + 10 : *p - '0'); p++; }
        p++;
        if (addr >= a && addr < b && eol - p >= 4) {
            const char *q = p;
            int fields = 0;
            for (int i = 0; i < 4; i++) perms[i] = p[i];
            perms[4] = 0;
            while (q < eol && fields < 4) { if (*q == ' ') { fields++; while (q < eol && *q == ' ') q++; } else q++; }   /* past perms, off, dev, inode: q at the path, or eol */
            *lo = a; *hi = b;
            *anon = q >= eol;
            if (tail) {
                u64 tl = slen(tail);
                *tail_ok = (u64)(eol - q) >= tl && same((const u8 *)eol - tl, (const u8 *)tail, tl);
            }
            return 1;
        }
        p = eol + 1;
    }
    return 0;
}

/* Where a mapped file whose path ends with `tail` starts (its mapping at file offset 0). */
static u64 base_of(const char *tail)
{
    const char *p = maps_text, *end = maps_text + maps_len;
    u64 tl = slen(tail);
    while (p < end) {
        const char *eol = p, *q;
        u64 a = 0;
        int fields = 0;
        while (eol < end && *eol != '\n') eol++;
        for (q = p; q < eol && *q != '-'; q++) a = a << 4 | (u64)(*q >= 'a' ? *q - 'a' + 10 : *q - '0');
        for (q = p; q < eol && fields < 2; q++) if (*q == ' ') fields++;             /* q: the file offset */
        if (eol - q >= 8 && same((const u8 *)q, (const u8 *)"00000000", 8) && (u64)(eol - p) >= tl && same((const u8 *)eol - tl, (const u8 *)tail, tl)) return a;
        p = eol + 1;
    }
    return 0;
}

static int rd(u64 at, void *buf, u32 n) { return !mem_rd(0, at, buf, n); }
static int wr_check(u64 at, const void *buf, u32 n)
{
    static u8 back[1024];
    return n <= sizeof back && !mem_wr(0, at, buf, n) && !mem_rd(0, at, back, n) && same(back, buf, n);
}

static u64 slot_code, slot_data, slot_data_len;

/* The two slots, once their places (and the data slot's length) are known: anonymous mappings of the right kind and size. 1 = sound. */
static int slots_sound(void)
{
    u64 lo, hi;
    char perms[5];
    int anon, x;
    if (!read_maps()) { line("  !! the list of mappings cannot be read"); return 0; }
    if (!map_of(slot_code, &lo, &hi, perms, &anon, 0, &x) || !anon || !same((const u8 *)perms, (const u8 *)"r-xp", 4) || slot_code + AL_CODE_SLOT_LEN > hi) { line("  !! the code slot is not an anonymous r-x mapping of 64 KiB"); return 0; }
    if (!map_of(slot_data, &lo, &hi, perms, &anon, 0, &x) || !anon || !same((const u8 *)perms, (const u8 *)"rw-p", 4) || slot_data + slot_data_len > hi) { line("  !! the data slot is not an anonymous rw- mapping of its length"); return 0; }
    return 1;
}

/* INJECT. 1 = the two slots are made and checked; 0 = refused (the reason in the report). */
static int inject(void)
{
    static u8 cur[256], image[AL_STUB_LEN];
    u8 block[32];
    u64 mwf, got_fp = 0, got_arg = 0, fp = 1, lo, hi, zero8 = 0, ptr;
    u32 arg = 1, status = 9;
    char perms[5];
    int anon, im_ok;
    stamp(); line("INJECT: making the two slots inside the camera application");
    if (!read_maps()) { line("  !! the list of mappings cannot be read"); return 0; }
    mwf = base_of("/libMWF.so");
    if (!mwf) { line("  !! libMWF.so is not mapped"); return 0; }
    put("  libMWF.so at "); putx(mwf); line("");
    if (!map_of(AL_STUB_AT, &lo, &hi, perms, &anon, "/im.elf", &im_ok) || !same((const u8 *)perms, (const u8 *)"r-xp", 4) || !im_ok) { line("  !! the stub's place is not in im.elf's code mapping"); return 0; }
    if (!map_of(AL_STATUS_AT, &lo, &hi, perms, &anon, "/im.elf", &im_ok) || !same((const u8 *)perms, (const u8 *)"rw-p", 4) || !im_ok) { line("  !! the status block's place is not in im.elf's data mapping"); return 0; }
    /* the guards */
    if (!rd(mwf + AL_MWF_MONEXEC, cur, AL_MONEXEC_LEN) || !same(cur, al_monexec, AL_MONEXEC_LEN)) { line("  !! Sony's caller (MonExecUserFunc) is not the " AL_BODY_FW " bytes: nothing written"); return 0; }
    if (!rd(mwf + AL_MWF_GOT_FP, &got_fp, 8) || !rd(mwf + AL_MWF_GOT_ARG, &got_arg, 8) || got_fp != mwf + AL_MWF_FP || got_arg != mwf + AL_MWF_ARG) { line("  !! the caller's two GOT words do not lead to fpUserFunc / argUserFunc: nothing written"); return 0; }
    if (!rd(mwf + AL_MWF_FP, &fp, 8) || !rd(mwf + AL_MWF_ARG, &arg, 4) || fp || arg) { line("  !! fpUserFunc or argUserFunc is not 0 (in use?): nothing written"); return 0; }
    if (!rd(AL_STATUS_AT, block, 32)) { line("  !! the status block cannot be read"); return 0; }
    for (u32 i = 0; i < 32; i++) if (block[i]) { line("  !! the status block is not zero (INJECT already ran in this battery session?): nothing written"); return 0; }
    for (u32 i = 0; i < AL_STUB_LEN; i++) image[i] = al_stub[i];
    for (u32 i = 0; i < 8; i++) image[AL_STUB_LIT_FP + i] = (u8)((mwf + AL_MWF_FP) >> (8 * i));
    if (!rd(AL_STUB_AT, cur, AL_STUB_LEN)) { line("  !! the stub's place cannot be read"); return 0; }
    for (u32 i = 0; i < AL_STUB_LEN; i++)
        if (cur[i]) {
            if (!same(cur, image, AL_STUB_LEN)) { line("  !! the stub's place is neither zero nor this build's stub: nothing written"); return 0; }
            break;
        }
    stamp(); line("  guards hold: Sony's caller, its GOT words, the pointer and argument 0, the places free");
    /* the writes: the stub, then the pointer */
    if (!wr_check(AL_STUB_AT, image, AL_STUB_LEN)) { line("  !! the stub could not be written and read back (the pointer is not set)"); return 0; }
    ptr = AL_STUB_AT;
    if (!wr_check(mwf + AL_MWF_FP, &ptr, 8)) { wr_check(mwf + AL_MWF_FP, &zero8, 8); line("  !! the pointer could not be set (put back to 0)"); return 0; }
    stamp(); line("  stub written at " AL_STUB_AT_S ", fpUserFunc set: waiting for Sony's monitor thread");
    for (int i = 0; i < 100 && (status = 0, rd(AL_STATUS_AT, &status, 4)) && status != 2 && status != 3; i++) nap(100);
    wr_check(mwf + AL_MWF_FP, &zero8, 8);                                  /* always: the pointer back to 0 */
    if (status != 2 && status != 3) {
        u32 taken = 1;
        nap(1000);                                                          /* no call can start now: a call under way ends */
        status = 0;
        rd(AL_STATUS_AT, &status, 4);
        if (status == 0) { wr_check(AL_STATUS_AT, &taken, 4); stamp(); line("  !! the monitor thread did not call the stub in 10 s: pointer cleared, status taken; INJECT refused"); return 0; }
        for (int i = 0; i < 50 && status == 1; i++) { nap(100); rd(AL_STATUS_AT, &status, 4); }
    }
    if (status != 2) { stamp(); put("  !! the stub reports status "); putn(status); line(" (3: mmap failed): INJECT refused"); return 0; }
    if (!rd(AL_STATUS_AT + 8, &slot_code, 8) || !rd(AL_STATUS_AT + 16, &slot_data, 8) || !rd(AL_STATUS_AT + 24, &slot_data_len, 8)) { line("  !! the slots cannot be read"); return 0; }
    if (slot_data_len != AL_DATA_SLOT_LEN) { put("  !! the stub reports a data slot of "); putx(slot_data_len); line(" bytes, not this build's: the slots are not used"); return 0; }
    if (!slots_sound()) return 0;
    stamp(); put("  INJECT done: code slot "); putx(slot_code); put(" + "); putx(AL_CODE_SLOT_LEN); put(", data slot "); putx(slot_data); put(" + "); putx(slot_data_len);
    line(" (the pointer is 0 again)");
    return 1;
}

#ifdef AL_RAM_TEST
/* The RAM-only gate: slots made earlier in this battery session (the installed loader's INJECT) are used as they are; none yet:
 * INJECT, as the installed gate does. 1 = slots to use. */
static int take_slots(void)
{
    u32 status = 9;
    u64 len = 0;
    if (!rd(AL_STATUS_AT, &status, 4)) { line("  !! the status block cannot be read: no slots"); return 0; }
    if (status == 0) return inject();
    stamp(); put("slots: the status block says "); putn(status);
    if (status != 2) { line(": INJECT was tried earlier in this battery session and made no slots; the modules that need them are not applied"); return 0; }
    line(" (made earlier in this battery session, by the installed loader's INJECT): using them as they are");
    if (!rd(AL_STATUS_AT + 8, &slot_code, 8) || !rd(AL_STATUS_AT + 16, &slot_data, 8) || !rd(AL_STATUS_AT + 24, &len, 8)) { line("  !! the slots cannot be read"); return 0; }
    slot_data_len = len == AL_DATA_SLOT_LEN ? AL_DATA_SLOT_LEN : len == 0 ? AL_DATA_SLOT_LEN_BEFORE_API3 : 0;
    if (!slot_data_len) { put("  !! the data slot's length word is "); putx(len); line(", not one this build knows: the slots are not used"); return 0; }
    if (!slots_sound()) return 0;
    stamp(); put("  slots of this battery session: code slot "); putx(slot_code); put(" + "); putx(AL_CODE_SLOT_LEN); put(", data slot "); putx(slot_data);
    put(" + "); putx(slot_data_len); line(len ? "" : " (a stub of before core API 3 made them: 16 KiB)");
    return 1;
}
#endif

/* Does module k need the slots: does it name them (".code" / ".data") in any record, or the space CP (the writer lives in them)? */
static int uses_slots(const struct alb_view *v, u32 k, u32 c_name, u32 d_name)
{
    const u8 *m = v->modules + (u64)(v->first_module + k) * ALB_M_SIZE;
    u64 off = 0;
    const u8 *o;
    u32 n_ops;
    for (int i = 0; i < 8; i++) off |= (u64)m[ALB_M_OFF + i] << (8 * i);
    o = bundle + off + ALB_S_HEAD;
    n_ops = (u32)bundle[off + ALB_S_N_OPS] | (u32)bundle[off + ALB_S_N_OPS + 1] << 8 | (u32)bundle[off + ALB_S_N_OPS + 2] << 16;
    for (u32 i = 0; i < n_ops; i++) {
        u32 op = (u32)o[ALB_O_OP] | (u32)o[ALB_O_OP + 1] << 8, len = (u32)o[ALB_O_LEN] | (u32)o[ALB_O_LEN + 1] << 8 | (u32)o[ALB_O_LEN + 2] << 16;
        u32 ref = (u32)o[ALB_O_REF] | (u32)o[ALB_O_REF + 1] << 8 | (u32)o[ALB_O_REF + 2] << 16 | (u32)o[ALB_O_REF + 3] << 24;
        u64 body;
        if (op != ALB_OP_WAIT && (ref == c_name || ref == d_name)) return 1;
        if (op != ALB_OP_WAIT && ((u32)o[ALB_O_SPACE] | (u32)o[ALB_O_SPACE + 1] << 8) == ALB_SPACE_CP) return 1;
        if (op == ALB_OP_PTR)
            for (u32 j = 0; j < 2; j++) {
                const u8 *x = o + ALB_O_HEAD + 16 * j;
                u32 nm = (u32)x[0] | (u32)x[1] << 8 | (u32)x[2] << 16 | (u32)x[3] << 24;
                if (nm == c_name || nm == d_name) return 1;
            }
        body = op == ALB_OP_WRITE ? 2 * (u64)len : (op == ALB_OP_GUARD || op == ALB_OP_WHEN || op == ALB_OP_CHECK) ? len : op == ALB_OP_RESOLVE ? 4 * (u64)len : op == ALB_OP_PTR ? 32 : op == ALB_OP_TREE ? 12 : 0;
        o += ALB_O_HEAD + (body + 7) / 8 * 8;
    }
    return 0;
}

/* Does module k name the space CP in any record (the writer is started before the look then)? */
static int uses_cp(const struct alb_view *v, u32 k)
{
    const u8 *m = v->modules + (u64)(v->first_module + k) * ALB_M_SIZE;
    u64 off = 0;
    const u8 *o;
    u32 n_ops;
    for (int i = 0; i < 8; i++) off |= (u64)m[ALB_M_OFF + i] << (8 * i);
    o = bundle + off + ALB_S_HEAD;
    n_ops = (u32)bundle[off + ALB_S_N_OPS] | (u32)bundle[off + ALB_S_N_OPS + 1] << 8 | (u32)bundle[off + ALB_S_N_OPS + 2] << 16;
    for (u32 i = 0; i < n_ops; i++) {
        u32 op = (u32)o[ALB_O_OP] | (u32)o[ALB_O_OP + 1] << 8, len = (u32)o[ALB_O_LEN] | (u32)o[ALB_O_LEN + 1] << 8 | (u32)o[ALB_O_LEN + 2] << 16;
        u64 body;
        if (op != ALB_OP_WAIT && (((u32)o[ALB_O_SPACE] | (u32)o[ALB_O_SPACE + 1] << 8) == ALB_SPACE_CP || op == ALB_OP_CHECK)) return 1;
        body = op == ALB_OP_WRITE ? 2 * (u64)len : (op == ALB_OP_GUARD || op == ALB_OP_WHEN || op == ALB_OP_CHECK) ? len : op == ALB_OP_RESOLVE ? 4 * (u64)len : op == ALB_OP_PTR ? 32 : op == ALB_OP_TREE ? 12 : 0;
        o += ALB_O_HEAD + (body + 7) / 8 * 8;
    }
    return 0;
}

static int take_note(void *ctx);
static void waits(void *ctx, u32 ms) { (void)ctx; nap(ms); }
static void says(void *ctx, const char *text, u64 a, u64 b) { (void)ctx; put("  "); put(text); put(": "); putn(a); put(", "); putx(b); line(""); }

/* ---------------------------------------------------------------- the coprocessor (CP) and the av-cam image (AVCAM); the batches */
#define CPW_ENT_AT 128u                                                    /* the entries' place in the job block (cpw.S) */
#define CPW_MAX_ENT 64u
#define CPW_BUF_BIG 0x20000u                                               /* the buffer asked for first: 128 KiB (rules s2, owner 2026-12-11) */
static u64 cpw_code, cpw_job, cpw_fp;                                    /* the writer's place, its job block, fpUserFunc */
static int cp_state;                                                       /* 0 not started, 1 ready, -1 not to be used */
static u8 *cpbuf;                                                          /* the transfer buffer, as this gate maps it */
static i64 cpmap;
static u64 cpmap_len, cp_phys;
static u32 cp_buflen;
static u32 cp_jobs, cp_reads, cp_writes;
static int cpw_unknown, cpw_quiet;                                         /* a job that never ended (what it did is unknown); a try that may fail quietly */
static int cp_dead, cp_ended;                                              /* the writer may not be used again by this gate; this pass has given its buffer back */

static int put32(u64 at, u32 v) { return wr_check(at, &v, 4); }

/* One job: n entries of (op, length, coprocessor address, buffer offset), at most 64. 0 = every entry done. *done_out: how many were. */
static int cpw_run(const u32 *ent, u32 n, u32 *done_out)
{
    static u8 e[16 * CPW_MAX_ENT];
    u32 state = 9, done = 0;
    u64 fp = 1, zero8 = 0;
    int i;
    if (done_out) *done_out = 0;
    if (cp_state < 0 || n < 1 || n > CPW_MAX_ENT) return 1;
    for (u32 k = 0; k < 16 * n; k++) e[k] = (u8)(ent[k / 4] >> (8 * (k & 3)));
    if (!rd(cpw_job, &state, 4) || (state != 0 && state != 3 && state != 4 && state != 9)) { put("  !! the writer's job block is in state "); putn(state); line(": no job"); cp_state = -1; cp_dead = 1; return 1; }
    if (!rd(cpw_fp, &fp, 8) || fp) { line("  !! fpUserFunc is not 0 before a job (in use?): the writer is not used"); cp_state = -1; cp_dead = 1; return 1; }
    if (!wr_check(cpw_job + CPW_ENT_AT, e, 16 * n) || !put32(cpw_job + 4, n) || !put32(cpw_job + 8, 0) || !put32(cpw_job, 1)) { line("  !! the job could not be written"); cp_state = -1; cp_dead = 1; return 1; }
    if (!wr_check(cpw_fp, &cpw_code, 8)) { wr_check(cpw_fp, &zero8, 8); put32(cpw_job, 9); line("  !! the pointer could not be set (put back to 0)"); cp_state = -1; cp_dead = 1; return 1; }
    cp_jobs++;
    for (i = 0; i < 3000; i++) {                                           /* 15 s */
        nap(5);
        if (rd(cpw_job, &state, 4) && (state == 3 || state == 4)) break;
    }
    if (state != 3 && state != 4) {
        wr_check(cpw_fp, &zero8, 8);                                       /* no call can start now; a call under way ends */
        nap(1000);
        state = 9;
        rd(cpw_job, &state, 4);
        if (state == 1) { put32(cpw_job, 9); stamp(); line("  !! the monitor thread did not call the writer in 15 s: pointer cleared, job cancelled; the writer is not used again"); }
        for (i = 0; i < 100 && state == 2; i++) { nap(100); rd(cpw_job, &state, 4); }
        if (state != 3 && state != 4) { stamp(); put("  !! the writer's job did not end (state "); putn(state); line("): the writer is not used again"); cp_state = -1; cp_dead = 1; if (state == 2) cpw_unknown = 1; return 1; }
    }
    if (state == 4) { line("  !! the writer refused the job (an entry outside its own limits): nothing of it done"); return 1; }
    if (!rd(cpw_job + 8, &done, 4)) done = 0;
    if (done_out) *done_out = done;
    if (done != n) { if (!cpw_quiet) { put("  !! the writer stopped at entry "); putn(done); put(" of "); putn(n); line(" (a transfer failed)"); } return 1; }
    return 0;
}

/* The writer, once: 1 = ready (placed, its buffer given and mapped). */
static int cp_start(void)
{
    static u8 img[AL_CPW_LEN], cur[AL_CPW_LEN], page[4096];
    static const u64 fn_off[3] = { AL_SEN_ALLOC, AL_SEN_FREE, AL_SEN_XFER };
    static const char *const fn_name[3] = { "dmm_alloc", "dmm_free", "sen_dma_transfer" };
    u8 h[72], cur32[32];
    u64 sen, mwf, lo, hi, fns[3], got_fp = 0, got_arg = 0, fp = 1, lead;
    u32 arg = 1, handle = 0, blank = 1;
    char perms[5];
    int anon, ok_name;
    i64 fd;
    if (cp_state) return cp_state > 0;
    cp_state = -1;
    stamp(); line("the coprocessor: the loader's own writer (rules sections 1, 2 and 4; its buffer up to 128 KiB, owner 2026-12-11)");
    if (!slot_code || !slot_data || slot_data_len < 2 * AL_CPW_JOB_BACK) { line("  !! no slots: the writer has no place"); return 0; }
    if (!read_maps()) { line("  !! the list of mappings cannot be read"); return 0; }
    sen = base_of("/libsencore.so");
    mwf = base_of("/libMWF.so");
    if (!sen || !mwf) { line("  !! libsencore.so or libMWF.so is not mapped"); return 0; }
    for (u32 k = 0; k < 3; k++) {
        fns[k] = sen + fn_off[k];
        if (!map_of(fns[k], &lo, &hi, perms, &anon, "/libsencore.so", &ok_name) || !ok_name || !same((const u8 *)perms, (const u8 *)"r-xp", 4) || fns[k] + 32 > hi
            || !rd(fns[k], cur32, 32) || !same(cur32, al_sen_head[k], 32)) { put("  !! libsencore.so's "); put(fn_name[k]); line(" is not the " AL_BODY_FW " bytes: nothing written"); return 0; }
    }
    if (!rd(mwf + AL_MWF_MONEXEC, page, AL_MONEXEC_LEN) || !same(page, al_monexec, AL_MONEXEC_LEN)) { line("  !! Sony's caller (MonExecUserFunc) is not the " AL_BODY_FW " bytes: nothing written"); return 0; }
    if (!rd(mwf + AL_MWF_GOT_FP, &got_fp, 8) || !rd(mwf + AL_MWF_GOT_ARG, &got_arg, 8) || got_fp != mwf + AL_MWF_FP || got_arg != mwf + AL_MWF_ARG) { line("  !! the caller's two GOT words do not lead to fpUserFunc / argUserFunc: nothing written"); return 0; }
    if (!rd(mwf + AL_MWF_FP, &fp, 8) || !rd(mwf + AL_MWF_ARG, &arg, 4) || fp || arg) { line("  !! fpUserFunc or argUserFunc is not 0 (in use?): nothing written"); return 0; }
    cpw_code = slot_code + AL_CPW_AT;
    cpw_job = slot_data + slot_data_len - AL_CPW_JOB_BACK;
    cpw_fp = mwf + AL_MWF_FP;
    for (u32 i = 0; i < AL_CPW_LEN; i++) img[i] = al_cpw[i];
    for (u32 i = 0; i < 8; i++) { img[AL_CPW_LIT_JOB + i] = (u8)(cpw_job >> (8 * i)); img[AL_CPW_LIT_FP + i] = (u8)(cpw_fp >> (8 * i)); }
    if (!rd(cpw_code, cur, AL_CPW_LEN)) { line("  !! the writer's place cannot be read"); return 0; }
    for (u32 i = 0; i < AL_CPW_LEN; i++) if (cur[i]) blank = 0;
    if (!blank && !same(cur, img, AL_CPW_LEN)) { line("  !! the writer's place (code slot + 0xf000) is neither zero nor this build's writer: nothing written"); return 0; }
    if (!rd(cpw_job, page, 4096)) { line("  !! the job block cannot be read"); return 0; }
    {
        u32 any = 0, magic = (u32)page[20] | (u32)page[21] << 8 | (u32)page[22] << 16 | (u32)page[23] << 24, st = page[0];
        for (u32 i = 0; i < 4096; i++) any |= page[i];
        if (any && !(magic == 0x32575043 && (st == 0 || st == 3 || st == 4 || st == 9) && !page[1] && !page[2] && !page[3])) { line("  !! the job block (data slot's last 4 KiB) is neither zero nor an ended job: nothing written"); return 0; }
    }
    if (!blank) line("  the writer is there already (an earlier gate of this battery session placed it)");
    else if (!wr_check(cpw_code, img, AL_CPW_LEN)) { line("  !! the writer could not be written and read back"); return 0; }
    for (u32 i = 0; i < sizeof h; i++) h[i] = 0;
    h[20] = 0x43; h[21] = 0x50; h[22] = 0x57; h[23] = 0x32;              /* "CPW2" */
    for (u32 k = 0; k < 3; k++) for (u32 i = 0; i < 8; i++) h[32 + 8 * k + i] = (u8)(fns[k] >> (8 * i));
    if (!wr_check(cpw_job, h, sizeof h)) { line("  !! the job block could not be written"); return 0; }
    stamp(); put("  writer at "); putx(cpw_code); put(" ("); putn(AL_CPW_LEN); put(" bytes), job block at "); putx(cpw_job); put(", libsencore.so at "); putx(sen); line(": guards hold");
    cp_state = 1;
    {
        u32 ent[4] = { 1, CPW_BUF_BIG, 0, 0 };
        int r;
        cpw_quiet = 1;
        r = cpw_run(ent, 1, 0);
        cpw_quiet = 0;
        if (r) {
            u32 small4[4] = { 1, 4096, 0, 0 };
            if (cp_state < 0) { line("  !! the writer did not answer: not used"); return 0; }
            line("  the memory manager did not give 128 KiB: asking for 4 KiB (the look then reads page by page)");
            if (cpw_run(small4, 1, 0)) { line("  !! the buffer could not be allocated (dmm_alloc)"); cp_state = -1; return 0; }
        }
    }
    rd(cpw_job + 24, &cp_phys, 8);
    rd(cpw_job + 16, &handle, 4);
    rd(cpw_job + 64, &cp_buflen, 4);
    stamp(); put("  buffer: physical "); putx(cp_phys); put(", handle "); putx(handle); put(", "); putn(cp_buflen); line(" bytes");
    if (!cp_phys || (cp_phys & 63) || (cp_buflen != CPW_BUF_BIG && cp_buflen != 4096) || cp_phys < AL_DMM_POOL_LO || cp_phys + cp_buflen > AL_DMM_POOL_HI) {
        u32 ent[4] = { 2, 0, 0, 0 };
        line("  !! the buffer is not 64-byte aligned wholly inside the memory manager's pool: given back, not used");
        if (cp_phys) cpw_run(ent, 1, 0);
        cp_state = -1;
        return 0;
    }
    lead = cp_phys & 0xfff;
    cpmap_len = (lead + cp_buflen + 0xfff) & ~0xfffULL;
    fd = sys_open("/dev/mem", O_RDWR | F_SYNC, 0);
    cpmap = fd < 0 ? fd : sc(NR_mmap, 0, (i64)cpmap_len, 3, 1, fd, (i64)(cp_phys - lead));
    if (fd >= 0) sys_close(fd);
    if (cpmap < 0 && cpmap > -4096) {
        u32 ent[4] = { 2, 0, 0, 0 };
        put("  !! the buffer could not be mapped ("); putd(cpmap); line("): given back");
        cpmap = 0;
        cpw_run(ent, 1, 0);
        cp_state = -1;
        return 0;
    }
    cpbuf = (u8 *)cpmap + lead;
    line("  the buffer alone is mapped (O_RDWR | O_SYNC); the writer is ready");
    flush(0);
    return 1;
}

/* The end: the buffer unmapped and given back. */
static void cp_end(void)
{
    if (cp_ended) return;
    cp_ended = 1;
    if (cpmap) { sc(NR_munmap, cpmap, (i64)cpmap_len, 0, 0, 0, 0); cpmap = 0; cpbuf = 0; }
    if (cp_state > 0) {
        u32 ent[4] = { 2, 0, 0, 0 };
        int r = cpw_run(ent, 1, 0);
        stamp(); put("the coprocessor: "); putn(cp_jobs); put(" jobs ("); putn(cp_reads); put(" reads of lines, "); putn(cp_writes); put(" lines written); the buffer ");
        line(r ? "could NOT be given back (it stays taken in the memory manager's pool until the battery comes out)" : "unmapped and given back (dmm_free)");
    } else if (cp_jobs) { stamp(); put("the coprocessor: "); putn(cp_jobs); line(" jobs; the writer was stopped (see above)"); }
    cp_state = -1;
}

/* ---- what the look has read of the coprocessor (extents of whole lines), and what it has not (misses) */
#define CPX_MAX 128u
#define CACHE_LEN 0x40000u
struct cpx { u64 at; u32 len, off; };
static struct cpx cpx[CPX_MAX];
static u32 cpx_n, cache_used;
static u8 *cache;
static struct { u64 lo, hi; } miss[CPX_MAX];
static u32 miss_n;
static int missed, miss_over;

static void add_miss(u64 lo, u64 hi)
{
    lo &= ~63ULL;
    hi = (hi + 63) & ~63ULL;
    missed = 1;
    for (u32 i = 0; i < miss_n; i++)
        if (lo <= miss[i].hi && hi >= miss[i].lo) { if (lo < miss[i].lo) miss[i].lo = lo; if (hi > miss[i].hi) miss[i].hi = hi; return; }
    if (miss_n == CPX_MAX) { miss_over = 1; return; }
    miss[miss_n].lo = lo; miss[miss_n].hi = hi; miss_n++;
}

/* [at, at + n) as the look read it. A part never read: zeros, noted as a miss (the next round reads it). */
static void cp_cached(u64 at, u8 *buf, u32 n)
{
    for (u32 i = 0; i < n;) {
        u64 x = at + i, next = at + n;
        u32 k;
        for (k = 0; k < cpx_n; k++) if (x >= cpx[k].at && x < cpx[k].at + cpx[k].len) break;
        if (k < cpx_n) {
            u32 m = (u32)(cpx[k].at + cpx[k].len - x);
            if (m > n - i) m = n - i;
            for (u32 j = 0; j < m; j++) buf[i + j] = cache[cpx[k].off + (x - cpx[k].at) + j];
            i += m;
            continue;
        }
        for (u32 j = 0; j < cpx_n; j++) if (cpx[j].at > x && cpx[j].at < next) next = cpx[j].at;
        add_miss(x, next);
        for (; at + i < next; i++) buf[i] = 0;
    }
}

/* One round: every miss read, in as few jobs as the buffer allows (one with the 128 KiB buffer), into the cache. 0 = done. */
static int cp_fill(void)
{
    static u32 ent[4 * CPW_MAX_ENT];
    static struct { u64 at; u32 len, boff; } part[CPW_MAX_ENT];
    u32 i = 0;
    u64 at = miss_n ? miss[0].lo : 0;
    if (miss_over) { line("  !! the look asks for more coprocessor ranges than the gate keeps: nothing applied"); return 1; }
    while (i < miss_n) {
        u32 np = 0, used = 0;
        while (i < miss_n && np < CPW_MAX_ENT) {
            u64 left = miss[i].hi - at;
            u32 len = left > 4096 ? 4096 : (u32)left;
            if (used + len > cp_buflen) break;
            if (cache_used + len > CACHE_LEN || cpx_n == CPX_MAX) { line("  !! the look reads more of the coprocessor than the gate keeps: nothing applied"); return 1; }
            part[np].at = at; part[np].len = len; part[np].boff = used;
            ent[4 * np] = 3; ent[4 * np + 1] = len; ent[4 * np + 2] = (u32)at; ent[4 * np + 3] = used;
            np++;
            used += len;
            at += len;
            if (at >= miss[i].hi) { i++; if (i < miss_n) at = miss[i].lo; }
        }
        if (!np) return 1;
        for (u32 k = 0; k < used; k++) cpbuf[k] = 0xee;                   /* a transfer that moves nothing cannot pass for a read */
        if (cpw_run(ent, np, 0)) return 1;
        for (u32 k = 0; k < np; k++) {
            for (u32 j = 0; j < part[k].len; j++) cache[cache_used + j] = cpbuf[part[k].boff + j];
            cpx[cpx_n].at = part[k].at; cpx[cpx_n].len = part[k].len; cpx[cpx_n].off = cache_used;
            cpx_n++;
            cache_used += part[k].len;
            cp_reads++;
        }
    }
    miss_n = 0;
    return 0;
}

/* ---- the dry run. Every module is applied first to a picture of the camera (its memory as read now, the coprocessor as the
 * look read it), so a module sees the modules before it as written, exactly as when they are written one after another. The
 * writes the interpreter makes go into a list; nothing of the camera is written. Then the list is written (commit_*). */
#define SP_APP 1u
#define SP_CP 2u
#define SP_WAIT 3u
struct ovl { u64 at; u32 len, space, module; u64 old_off, new_off; };
static struct ovl *ovl;
static u32 ovl_n, ovl_cap, cur_module;
static u8 *ovd;
static u64 ovd_used, ovd_cap;
static int ovl_over;

static int base_rd(u32 space, u64 at, u8 *buf, u32 n)
{
    if (space == SP_APP) return mem_rd(0, at, buf, n);
    cp_cached(at, buf, n);
    return 0;
}

/* [at, at + n) of the space with the list's first `upto` writes over it. */
static int ov_rd(u32 space, u64 at, u8 *buf, u32 n, u32 upto)
{
    if (base_rd(space, at, buf, n)) return 1;
    for (u32 i = 0; i < upto; i++) {
        const struct ovl *e = &ovl[i];
        if (e->space != space || e->at >= at + n || e->at + e->len <= at) continue;
        for (u32 j = 0; j < e->len; j++)
            if (e->at + j >= at && e->at + j < at + n) buf[e->at + j - at] = ovd[e->new_off + j];
    }
    return 0;
}

static int ov_wr(u32 space, u64 at, const u8 *buf, u32 n)
{
    struct ovl *e;
    if (ovl_n == ovl_cap || ovd_used + 2 * (u64)n > ovd_cap) { ovl_over = 1; return 1; }
    e = &ovl[ovl_n];
    e->at = at; e->len = n; e->space = space; e->module = cur_module;
    e->old_off = ovd_used; e->new_off = ovd_used + n;
    if (space != SP_WAIT && ov_rd(space, at, ovd + e->old_off, n, ovl_n)) return 1;
    for (u32 j = 0; j < n; j++) ovd[e->new_off + j] = buf ? buf[j] : 0;
    ovd_used += 2 * (u64)n;
    ovl_n++;
    return 0;
}

static int v_app_rd(void *io, u64 at, u8 *buf, u32 n) { (void)io; return ov_rd(SP_APP, at, buf, n, ovl_n); }
static int v_app_wr(void *io, u64 at, const u8 *buf, u32 n) { (void)io; return ov_wr(SP_APP, at, buf, n); }
static int v_cp_rd(void *ctx, u64 at, u8 *buf, u32 n)
{
    (void)ctx;
    if (at < AL_CP_READ_LO || at >= AL_CP_READ_HI || n > AL_CP_READ_HI - at || cp_state <= 0) return 1;
    return ov_rd(SP_CP, at, buf, n, ovl_n);
}
static int v_cp_wr(void *ctx, u64 at, const u8 *buf, u32 n)
{
    u64 l = at & ~63ULL, e = (at + n + 63) & ~63ULL;
    (void)ctx;
    if (!n || e - l > 1024 || at < AL_CP_READ_LO || e > AL_CP_READ_HI || cp_state <= 0) return 1;
    return ov_wr(SP_CP, at, buf, n);
}
static void v_wait(void *ctx, u32 ms) { (void)ctx; ov_wr(SP_WAIT, ms, 0, 0); }

/* ---- the writes, in the dry run's order */
static u8 cur_site[ALB_MAX_SITE];

/* One write of the application's memory: it must still hold its old bytes (or the new: done already); written and read back. */
static int commit_app(const struct ovl *e)
{
    if (mem_rd(0, e->at, cur_site, e->len)) return 1;
    if (same(cur_site, ovd + e->new_off, e->len)) return 0;
    if (!same(cur_site, ovd + e->old_off, e->len)) { says(0, "a place changed between the look and the write: address, length", e->at, e->len); return 1; }
    return mem_wr(0, e->at, ovd + e->new_off, e->len) || mem_rd(0, e->at, cur_site, e->len) || !same(cur_site, ovd + e->new_off, e->len);
}

/* Undo one write of the application's memory: back to its old bytes, unless it never landed. 0 = done. */
static int undo_app(const struct ovl *e)
{
    if (!mem_rd(0, e->at, cur_site, e->len) && same(cur_site, ovd + e->old_off, e->len)) return 0;
    return mem_wr(0, e->at, ovd + e->old_off, e->len) || mem_rd(0, e->at, cur_site, e->len) || !same(cur_site, ovd + e->old_off, e->len);
}

/* The lines of coprocessor RAM a run of the list writes (entries [i0, i1), CP only): per module, per run of lines, its image before
 * the module's first write there and after its last, all in ONE job when the buffer allows: for each run the line read (before),
 * written (new), read again (after). */
#define RUNS_MAX 64u
static struct run { u64 l; u32 ll, module, i_first, i_last, slot; int wrote, before_read; } runs[RUNS_MAX];
static u8 run_old[RUNS_MAX][1024], run_new[RUNS_MAX][1024];

/* 1 = the runs fit one job: 3 entries each, 3 images each in the buffer. */
static int runs_fit(u32 n_runs)
{
    u32 bytes = 0;
    if (n_runs * 3 > CPW_MAX_ENT) return 0;
    for (u32 k = 0; k < n_runs; k++) bytes += 3 * runs[k].ll;
    return bytes <= cp_buflen;
}

/* 0 = every run written and read back as expected. Else the index (+1) of the first run that is not; *bad_module: its module (the
 * first whose runs are to be put back). */
static u32 cp_runs_write(u32 n_runs, u32 *bad_module)
{
    static u32 ent[4 * CPW_MAX_ENT];
    u32 first_bad = 0, done = 0, ne = 0, slot = 0;
    int r;
    *bad_module = ~0u;
    for (u32 k = 0; k < n_runs; k++) { runs[k].wrote = 0; runs[k].before_read = 0; }
    if (!n_runs) return 0;
    if (!runs_fit(n_runs)) return 1;
    for (u32 k = 0; k < n_runs; k++) {
        u32 ll = runs[k].ll;
        runs[k].slot = slot;
        for (u32 j = 0; j < ll; j++) { cpbuf[slot + j] = 0xee; cpbuf[slot + ll + j] = run_new[k][j]; cpbuf[slot + 2 * ll + j] = 0xee; }
        ent[4 * ne] = 3; ent[4 * ne + 1] = ll; ent[4 * ne + 2] = (u32)runs[k].l; ent[4 * ne + 3] = slot; ne++;
        ent[4 * ne] = 4; ent[4 * ne + 1] = ll; ent[4 * ne + 2] = (u32)runs[k].l; ent[4 * ne + 3] = slot + ll; ne++;
        ent[4 * ne] = 3; ent[4 * ne + 1] = ll; ent[4 * ne + 2] = (u32)runs[k].l; ent[4 * ne + 3] = slot + 2 * ll; ne++;
        slot += 3 * ll;
    }
    r = cpw_run(ent, ne, &done);
    for (u32 k = 0; k < n_runs; k++) {
        u32 ll = runs[k].ll, rb = 3 * k, w = 3 * k + 1, ra = 3 * k + 2;
        runs[k].before_read = done > rb;
        runs[k].wrote = done > w || (r && done == w && cp_state > 0) || cpw_unknown;   /* the transfer that failed may have half landed */
        if (runs[k].wrote) cp_writes++;
        if (first_bad) continue;
        if (!(done > ra) || !same(cpbuf + runs[k].slot, run_old[k], ll) || !same(cpbuf + runs[k].slot + 2 * ll, run_new[k], ll)) {
            first_bad = k + 1;
            *bad_module = runs[k].module;
            if (done > rb && !same(cpbuf + runs[k].slot, run_old[k], ll)) says(0, "a coprocessor line changed between the look and the write: line, run", runs[k].l, k);
        }
    }
    return first_bad;
}

/* Put back every run of modules >= m that may have landed: the line as the same call found it before the write (the camera's own
 * bytes, if it changed the line in between), else its old image. One job. 0 = every one put back and read back. */
static int cp_runs_undo(u32 n_runs, u32 m)
{
    static u32 ent[4 * CPW_MAX_ENT];
    static u8 want[RUNS_MAX][1024];
    u32 ne = 0, slot = 0, done = 0, nb = 0;
    for (u32 k = 0; k < n_runs; k++) {
        u32 ll = runs[k].ll;
        if (runs[k].module < m || !runs[k].wrote) continue;
        for (u32 j = 0; j < ll; j++) want[k][j] = runs[k].before_read ? cpbuf[runs[k].slot + j] : run_old[k][j];
        nb++;
    }
    if (!nb) return 0;
    for (u32 k = 0; k < n_runs; k++) {                                     /* the same call's "before" bytes are copied out first */
        u32 ll = runs[k].ll;
        if (runs[k].module < m || !runs[k].wrote) continue;
        runs[k].slot = slot;
        slot += 2 * ll;
    }
    if (slot > cp_buflen) return 1;
    for (u32 k = 0; k < n_runs; k++) {
        u32 ll = runs[k].ll;
        if (runs[k].module < m || !runs[k].wrote) continue;
        for (u32 j = 0; j < ll; j++) { cpbuf[runs[k].slot + j] = want[k][j]; cpbuf[runs[k].slot + ll + j] = 0xee; }
        ent[4 * ne] = 4; ent[4 * ne + 1] = ll; ent[4 * ne + 2] = (u32)runs[k].l; ent[4 * ne + 3] = runs[k].slot; ne++;
        ent[4 * ne] = 3; ent[4 * ne + 1] = ll; ent[4 * ne + 2] = (u32)runs[k].l; ent[4 * ne + 3] = runs[k].slot + ll; ne++;
    }
    if (cpw_run(ent, ne, &done)) return 1;
    for (u32 k = 0; k < n_runs; k++)
        if (runs[k].module >= m && runs[k].wrote && !same(cpbuf + runs[k].slot + runs[k].ll, want[k], runs[k].ll)) return 1;
    return 0;
}

/* The runs of entries [i0, i1) of the list (CP only). 0 = made. */
static int cp_runs_of(u32 i0, u32 i1, u32 *n_runs)
{
    *n_runs = 0;
    for (u32 i = i0; i < i1; i++) {
        const struct ovl *e = &ovl[i];
        u64 l = e->at & ~63ULL, h = (e->at + e->len + 63) & ~63ULL;
        u32 k;
        for (k = 0; k < *n_runs; k++)                                       /* a module's writes into the same lines: one run */
            if (runs[k].module == e->module && l < runs[k].l + runs[k].ll && h > runs[k].l) break;
        if (k < *n_runs) {
            u64 nl = l < runs[k].l ? l : runs[k].l, nh = h > runs[k].l + runs[k].ll ? h : runs[k].l + runs[k].ll;
            if (nh - nl > 1024) return 1;
            runs[k].l = nl; runs[k].ll = (u32)(nh - nl); runs[k].i_last = i;
            continue;
        }
        if (*n_runs == RUNS_MAX || h - l > 1024) return 1;
        runs[k].l = l; runs[k].ll = (u32)(h - l); runs[k].module = e->module; runs[k].i_first = i; runs[k].i_last = i;
        (*n_runs)++;
    }
    for (u32 k = 0; k < *n_runs; k++) {                                     /* the images: the list up to the module's first and last write */
        if (ov_rd(SP_CP, runs[k].l, run_old[k], runs[k].ll, runs[k].i_first) || ov_rd(SP_CP, runs[k].l, run_new[k], runs[k].ll, runs[k].i_last + 1)) return 1;
    }
    return 0;
}

/* The av-cam image, read only. */
static i64 avmap;
static int av_tried;
static int av_rd(void *ctx, u64 at, u8 *buf, u32 n)
{
    (void)ctx;
    if (at < AL_AVCAM_READ_LO || at >= AL_AVCAM_READ_HI || n > AL_AVCAM_READ_HI - at) return 1;
    if (!av_tried) {
        i64 fd = sys_open("/dev/mem", O_RDONLY | F_SYNC, 0), m;
        av_tried = 1;
        m = fd < 0 ? fd : sc(NR_mmap, 0, (i64)(AL_AVCAM_READ_HI - AL_AVCAM_READ_LO), 1, 1, fd, (i64)(AL_AVCAM_PHYS + AL_AVCAM_READ_LO));
        if (fd >= 0) sys_close(fd);
        stamp(); put("the av-cam image: pages "); putx(AL_AVCAM_PHYS + AL_AVCAM_READ_LO); put(" + "); putx(AL_AVCAM_READ_HI - AL_AVCAM_READ_LO);
        if (m < 0 && m > -4096) { put(" could not be mapped read-only ("); putd(m); line(")"); return 1; }
        line(" mapped read-only");
        avmap = m;
    }
    if (!avmap) return 1;
    for (u32 i = 0; i < n; i++) buf[i] = ((const volatile u8 *)avmap)[at - AL_AVCAM_READ_LO + i];
    return 0;
}
static void av_end(void) { if (avmap) sc(NR_munmap, avmap, (i64)(AL_AVCAM_READ_HI - AL_AVCAM_READ_LO), 0, 0, 0, 0); avmap = 0; }

#ifdef AL_RAM_TEST
/* ---------------------------------------------------------------- the probe facts (RAM-only gate; reads only) */
static void putclean(const u8 *b, u64 n) { char t[2] = { 0, 0 }; for (u64 i = 0; i < n; i++) { t[0] = b[i] >= 32 && b[i] < 127 ? (char)b[i] : '.'; put(t); } }
static void putdev(u64 rdev) { putn((rdev >> 8) & 0xfff); put(":"); putn((rdev & 0xff) | ((rdev >> 12) & 0xfff00)); }

/* The lines of /proc/mounts whose mount point is `where`. */
static void mount_lines(const u8 *m, i64 n, const char *where)
{
    u64 w = slen(where);
    int found = 0;
    for (i64 i = 0; i < n;) {
        i64 e = i, j = i;
        while (e < n && m[e] != '\n') e++;
        while (j < e && m[j] != ' ') j++;
        if (j + 1 + (i64)w < e && same(m + j + 1, (const u8 *)where, w) && m[j + 1 + w] == ' ') { put("  mounted: "); putclean(m + i, (u64)(e - i)); line(""); found = 1; }
        i = e + 1;
    }
    if (!found) { put("  mounted: no line of /proc/mounts for "); line(where); }
}

/* What a port of the loader to this body needs, into the report. It opens nothing for writing; of /dev it opens only the card
 * nodes (names that start mmc or nvme), as the gate does anyway to find the card. */
static void probe_facts(void)
{
    static u8 b[16384], ents[8192], st[128], sec[4096] __attribute__((aligned(4096)));
    static u64 f[16];
    char path[64];
    i64 n, fd;
    stamp(); line("probe facts (read only; what a port of the loader to this body needs):");
    put("  this build is for "); put(policy.model); line(" " AL_BODY_FW);
    n = slurp("/version.txt", b, 64);
    while (n > 0 && (b[n - 1] == '\n' || b[n - 1] == '\r' || b[n - 1] == ' ')) n--;
    put("  /version.txt: "); if (n < 0) { putd(n); line(" (cannot be read)"); } else { put("\""); putclean(b, (u64)n); line("\""); }
    n = slurp("/proc/mounts", b, sizeof b);
    if (n < 0) line("  /proc/mounts cannot be read");
    else { mount_lines(b, n, "/etc"); mount_lines(b, n, RUN); }
    n = sc(NR_statfs, (i64)"/etc", (i64)f, 0, 0, 0, 0);
    put("  /etc: ");
    if (n < 0) { putd(n); line(" (its free space cannot be read)"); }
    else { put("filesystem type "); putx(f[0]); put(", cluster "); putn(f[1]); put(" bytes, clusters "); putn(f[2]); put(", free "); putn(f[3]); put(", available "); putn(f[4]); put(", flags "); putx(f[10]); line(""); }
    put("  " PRELOAD ": "); put(sc(NR_newfstatat, AT_FDCWD, (i64)PRELOAD, (i64)st, AT_SYMLINK_NOFOLLOW, 0, 0) == 0 ? "there" : "absent");
    put("; /etc/alboot: "); line(sc(NR_newfstatat, AT_FDCWD, (i64)"/etc/alboot", (i64)st, AT_SYMLINK_NOFOLLOW, 0, 0) == 0 ? "there" : "absent");
    line("  /dev, its block nodes and its card-driver nodes (name, kind, major:minor):");
    fd = sys_open("/dev", O_RDONLY | O_DIRECTORY, 0);
    if (fd < 0) { put("    cannot be listed ("); putd(fd); line(")"); }
    else {
        u32 shown = 0;
        while ((n = sc(NR_getdents64, fd, (i64)ents, sizeof ents, 0, 0, 0)) > 0)
            for (i64 o = 0; o < n;) {
                const u8 *d = ents + o;
                const char *nm = (const char *)d + 19;
                int card = (nm[0] == 'm' && nm[1] == 'm' && nm[2] == 'c') || (nm[0] == 'n' && nm[1] == 'v' && nm[2] == 'm' && nm[3] == 'e');
                u32 kind;
                o += (u32)d[16] | ((u32)d[17] << 8);
                if (!join(path, sizeof path, "/dev/", nm) || sc(NR_newfstatat, AT_FDCWD, (i64)path, (i64)st, AT_SYMLINK_NOFOLLOW, 0, 0) < 0) continue;
                kind = *(u32 *)(st + 16) & S_IFMT;
                if (kind != S_IFBLK && !(kind == S_IFCHR && card)) continue;
                if (++shown > 160) continue;
                put("    "); put(nm); put(kind == S_IFBLK ? " b " : " c "); putdev(*(u64 *)(st + 32));
                if (kind == S_IFBLK && card) {
                    i64 c = sys_open(path, O_RDONLY | O_CLOEXEC, 0), size, r;
                    if (c < 0) { put(", cannot be opened ("); putd(c); put(")"); }
                    else {
                        size = sc(NR_lseek, c, 0, 2, 0, 0, 0);
                        r = size > 0 ? sc(NR_pread64, c, (i64)sec, 512, 0, 0, 0) : -1;
                        sys_close(c);
                        put(", "); putd(size); put(r == 512 ? " bytes, its first sector reads" : " bytes, its first sector does not read");
                    }
                }
                line("");
            }
        sys_close(fd);
        if (shown > 160) { put("    (and "); putn(shown - 160); line(" more, not listed)"); }
    }
    n = slurp(AL_UDM_BOOTMODE, b, 63);
    put("  boot mode (/proc/udm/upm_bootmode): "); if (n < 0) { putd(n); line(" (cannot be read)"); } else { while (n > 0 && b[n - 1] == '\n') n--; putclean(b, (u64)n); line(""); }
    n = slurp(app_cmdline, b, 511);
    put("  im.elf's command line: "); putclean(b, n > 0 ? (u64)n : 0); line("");
    flush(0);
}
#endif

/* ---------------------------------------------------------------- one gate at work at a time */
static int pass_held;

/* The marker: made (it must not exist) before a gate's work. `tries` 250 ms apart. 1 = this gate holds it. */
static int pass_take(u32 tries)
{
    for (u32 i = 0; i < tries; i++) {
        i64 fd = sys_open(PASS, O_WRONLY | O_CREAT | O_EXCL, 0600);
        if (fd >= 0) { sys_close(fd); pass_held = 1; return 1; }
        if (fd != -EEXIST) return 0;
        if (i + 1 < tries) nap(250);
    }
    return 0;
}

static void pass_give(void)
{
    if (pass_held) { sys_unlink(PASS); pass_held = 0; }
}

#ifdef AL_RAM_TEST
/* Is the installed loader's gate at work? It runs, and its report is not a finished one (a gate that stays for the battery session
 * has a finished report while it waits, and an unfinished one from a switch-on's first line to its try note's end). */
static int installed_busy(void)
{
    static u8 t[96];
    i64 fd, size, n;
    if (!count_prog(GATE_PROG)) return 0;
    fd = sys_open(INSTALLED_REPORT, O_RDONLY, 0);
    if (fd < 0) return 1;
    size = sc(NR_lseek, fd, 0, 2, 0, 0, 0);
    n = size > (i64)sizeof t ? (i64)sizeof t : size;
    sc(NR_lseek, fd, size - n, 0, 0, 0, 0);
    n = n > 0 ? sys_read(fd, t, (u64)n) : 0;
    sys_close(fd);
    return !has((const char *)t, n > 0 ? (u64)n : 0, "== done, bytes written before this line: ");
}
#endif

/* ---------------------------------------------------------------- staying for the battery session: the power switch */
static void hard_end(i64 seconds)                                          /* SIGALRM, whose default action ends this process; 0: none */
{
    i64 it[4] = { 0, 0, seconds, 0 };
    sc(NR_setitimer, 0, (i64)it, 0, 0, 0, 0);
}

static i64 clock_ms(i64 id)
{
    i64 ts[2] = { 0, 0 };
    return sc(NR_clock_gettime, id, (i64)ts, 0, 0, 0, 0) < 0 ? -1 : ts[0] * 1000 + ts[1] / 1000000;
}

/* Has the camera slept since the last call? Three signs, any one is enough. All three are reads.
 *   1. THE KERNEL'S COUNT OF SLEEPS grew: the first line of /sys/kernel/debug/suspend_stats, "success: N", the sleeps the kernel
 *      came back from.
 *   2. THE KERNEL LOG'S CLOCK WENT BACK: a record of /dev/kmsg whose time is more than a second before the time of the record
 *      before it. The camera's kernel starts its own clock again when the camera wakes.
 *   3. THE KERNEL'S COUNT OF TIME ASLEEP grew (CLOCK_BOOTTIME runs on while a camera sleeps, CLOCK_MONOTONIC stands still), on a
 *      kernel that keeps one.
 * Why three (2026-12-13, version 1.6 on an A7 IV, which had sign 3 and "more than 2 s between two looks"): the power switch is a
 * sleep of the kernel itself; every process is held, then let go at the switch-on, and that kernel adds no time asleep to any
 * clock a process can read. A held process sees no time pass. Neither sign of 1.6 showed, and nothing was put back. The kernel's
 * log of that camera shows the sleep and the clock starting again at each switch-on: signs 1 and 2. The "2 s between two looks"
 * is gone: no kernel shows it that does not show sign 3.
 * A "yes" that is wrong costs one look that writes nothing. The first call only takes the values (and reads the kernel log up to
 * its newest record).
 * ONE SLEEP, ONE "YES" (version 1.8; 1.7 on that camera answered one sleep twice). The kernel lets the processes go before it
 * adds the sleep to its count, so a gate that looks at once sees sign 2 first and sign 1 a moment later. After a "yes" without
 * sign 1, one more in the count inside the next SLEEPS_LAG_MS of awake time is that same sleep and no new "yes". The caller also
 * asks again right before each look it makes (signs that came before a look are answered by that look). */
#define SLEEPS "/sys/kernel/debug/suspend_stats"
#define KLOG "/dev/kmsg"
#define O_NONBLOCK 04000                                                   /* AArch64 */
#define WOKE_SLEEPS 1
#define WOKE_KLOG 2
#define WOKE_CLOCKS 4
#define SLEEPS_LAG_MS 10000                                                /* awake time in which a sleep seen by another sign is still counted */
static i64 asleep_was, woke_asleep, sleeps_was = -1, sleeps_to = -1, sleeps_lag = -1, klog_fd = -1, klog_us = -1, klog_from = -1, klog_to = -1;
static int woke_primed, woke_by;

static i64 sleeps_now(void)                                                /* the number after "success: "; -1: not to be had */
{
    static const char lead[] = "success: ";
    char t[64];
    i64 fd = sys_open(SLEEPS, O_RDONLY, 0), n, v = 0;
    u64 i = 0;
    if (fd < 0) return -1;
    n = sys_read(fd, t, sizeof t);
    sys_close(fd);
    for (; i < sizeof lead - 1; i++) if ((i64)i >= n || t[i] != lead[i]) return -1;
    if ((i64)i >= n || t[i] < '0' || t[i] > '9') return -1;
    for (; (i64)i < n && t[i] >= '0' && t[i] <= '9' && v < 1000000000; i++) v = v * 10 + (t[i] - '0');
    return v;
}

/* The kernel log's records since the last call, `most` reads at the most: 1 when a record's time is more than a second before the
 * time of the record before it. A record starts "priority,sequence,microseconds," (the device gives one record a read; its other
 * lines start with a blank). */
static int klog_back(int most)
{
    static char b[8192];
    int back = 0;
    if (klog_fd < 0) return 0;
    for (int k = 0; k < most; k++) {
        i64 n = sys_read(klog_fd, b, sizeof b);
        if (n == -32) continue;                                            /* EPIPE: records were lost before they were read; the next read goes on */
        if (n <= 0) break;                                                 /* nothing new, or not to be read */
        for (i64 at = 0; at < n;) {
            i64 e = at, i = at, commas = 0, us = 0, digits = 0;
            while (e < n && b[e] != '\n') e++;
            if (b[at] >= '0' && b[at] <= '9') {
                for (; i < e && commas < 2; i++) if (b[i] == ',') commas++;
                for (; i < e && b[i] >= '0' && b[i] <= '9' && digits < 18; i++) { us = us * 10 + (b[i] - '0'); digits++; }
                if (commas == 2 && digits && i < e && (b[i] == ',' || b[i] == ';')) {
                    if (klog_us >= 0 && us + 1000000 < klog_us) { back = 1; klog_from = klog_us; klog_to = us; }
                    klog_us = us;
                }
            }
            at = e + 1;
        }
    }
    return back;
}

static int woke(void)
{
    i64 wall = clock_ms(CLOCK_BOOTTIME_ID), mono = clock_ms(1), asleep, sleeps;
    int by = 0;
    if (wall < 0) wall = clock_ms(0);                                      /* a kernel without CLOCK_BOOTTIME: the wall clock */
    asleep = wall - mono;
    sleeps = sleeps_now();
    if (!woke_primed) {
        klog_fd = sys_open(KLOG, O_RDONLY | O_NONBLOCK | O_CLOEXEC, 0);
        klog_back(100000);                                                 /* up to the newest record: its time is the one to compare with */
    } else {
        int counted = 0;                                                   /* the count's one more for a sleep already answered */
        woke_asleep = asleep - asleep_was;
        if (sleeps >= 0 && sleeps_was >= 0 && sleeps > sleeps_was) {
            if (sleeps_lag >= 0 && mono >= 0 && mono < sleeps_lag && sleeps == sleeps_was + 1) counted = 1;
            else by |= WOKE_SLEEPS;
        }
        if (klog_back(256)) by |= WOKE_KLOG;
        if (woke_asleep > 200) by |= WOKE_CLOCKS;
        if (by & WOKE_SLEEPS) sleeps_lag = -1;                             /* this sleep is in the count */
        else if (by) sleeps_lag = sleeps >= 0 && mono >= 0 ? mono + SLEEPS_LAG_MS : -1;   /* it is still to be counted */
        else if (counted) sleeps_lag = -1;
        if (by) { woke_by = by; sleeps_to = sleeps; }
    }
    asleep_was = asleep;
    if (sleeps >= 0) sleeps_was = sleeps;
    woke_primed = 1;
    return by;
}

static void put_s3(i64 us) { putn((u64)us / 1000000); put("."); { u64 ms = (u64)us / 1000 % 1000; if (ms < 100) put("0"); if (ms < 10) put("0"); putn(ms); } }

/* What the signs read now: in the first report, so that a try shows what this camera's kernel offers before any switch-off. */
static void woke_signs(void)
{
    stamp(); put("signs of a sleep this gate watches (reads only): the kernel's count of sleeps: ");
    if (sleeps_was >= 0) putn((u64)sleeps_was); else put("not to be read (" SLEEPS ")");
    put("; the kernel log's clock: ");
    if (klog_fd < 0) put("not to be read (" KLOG ")");
    else if (klog_us < 0) put("no record yet");
    else { put("at "); put_s3(klog_us); put(" s"); }
    put("; the kernel's count of time asleep: "); putd(asleep_was); line(" ms");
}

#ifndef AL_RAM_TEST
/* Is the loader still installed: does the load line still name its hook? An installed gate that stays asks before it stays and at
 * every switch-on: after a removal (Rules A to D, by another gate of a broken claim) or an uninstall over USB it ends. */
static int loader_installed(void)
{
    static u8 b[64];
    static const char want[] = HOOK_PATH "\n";
    i64 n = slurp(PRELOAD, b, sizeof b);
    return n == (i64)(sizeof want - 1) && same(b, (const u8 *)want, sizeof want - 1);
}
#endif

/* Does the bundle mark module k to be applied again after every wake (its `when`: session and WAKE)? */
static int marked_wake(const struct alb_view *v, u32 k)
{
    const u8 *m = v->modules + (u64)(v->first_module + k) * ALB_M_SIZE;
    return (((u32)m[ALB_M_WHEN] | (u32)m[ALB_M_WHEN + 1] << 8) & ALB_WHEN_WAKE) != 0;
}

/* Before a pass after a switch-on writes anything: Sony's check over again and /etc read-write for 5 s, the counter folder, and THE
 * TRY NOTE (Rule B), as at a start. 0 = the note is taken. 1 = not now (the reason is in the report): nothing is put back at this
 * switch-on. A doubt about a counter ends in removal (Rule C), as always. */
static int counters_again(void)
{
    int n1, n2, nc;
    etc_ready = 0;
    if (!wait_etc()) { stamp(); line("  Sony's check of the partition did not end, or /etc is not mounted read-write, within 120 s: nothing put back at this switch-on"); return 1; }
    stamp(); line("  Sony's check is over and /etc is mounted read-write (5 s steady), as at a start");
    if (ctr < 0) ctr = sys_open(CTR, O_RDONLY | O_DIRECTORY, 0);
    if (ctr < 0) removal("the counter folder " CTR " cannot be opened (Rule C)");
#ifndef AL_RAM_TEST
    {
        static u8 st_etc[128], st_ctr[128];
        if (sc(NR_newfstatat, AT_FDCWD, (i64)"/etc", (i64)st_etc, 0, 0, 0) < 0 || sc(NR_fstat, ctr, (i64)st_ctr, 0, 0, 0, 0) < 0 || *(u64 *)st_etc != *(u64 *)st_ctr) {
            sys_close(ctr);
            ctr = -1;
            stamp(); line("  the counter folder is not on the filesystem mounted at /etc: nothing put back at this switch-on");
            return 1;
        }
    }
#endif
    if (!ctr_names_ok()) removal("unexpected entry in counter folder (Rule C)");
    n1 = counter("try.1");
    n2 = counter("try.2");
    nc = counter("nocard");
    if (n1 < 0 || n2 < 0 || nc < 0) removal("a counter is neither absent nor an empty file (Rule C)");
    if (n1 || n2) removal("a try note is there that this gate did not leave (Rule C)");
    if (take_note(0)) removal("the try note could not be made (Rule C)");
    return 0;
}

/* ---------------------------------------------------------------- a pass: Rule B's note before the first write; INJECT when a module
 * names the slots; then the modules. `again` 0: the first pass of this gate (a failure ends the gate, as it always did). 1: a pass
 * after a switch-on: only the modules marked in back[] (those the first pass applied that the bundle marks WAKE), no INJECT, no write
 * to the camera application, the note taken by the caller; a failure ends the pass, not the gate. Returns how many modules it
 * wrote, or -1. */
static u8 back[AL_MODS];
static u32 n_back;
static void pass_close(void)
{
    cp_end();
    av_end();
    if (mem_fd >= 0) { sys_close(mem_fd); mem_fd = -1; }
}

#define BAIL(text) do { if (!again) end(text); stamp(); line(text); goto out; } while (0)
static int pass(const struct alb_view *vp, int again)
{
    static u8 chosen[ALB_MAX_CHOICE + 1], named[ALB_MAX_CHOICE + 1];
    static const struct al_host quiet = { take_note, waits, 0, 0, 0, 0, 0 };
    const struct alb_view v = *vp;
    u32 c_name = ALB_NONE, d_name = ALB_NONE, applied = 0, already = 0, skipped = 0, no_slot = 0;
    int need = 0, have_slots = 0, need_cp = 0, e, result = -1;
    for (u32 c = 0; c <= ALB_MAX_CHOICE; c++) chosen[c] = named[c] = 0;
    cp_state = cp_dead ? -1 : 0;                                      /* a pass starts the writer anew, unless it may not be used again */
    cp_ended = 0;
    cp_jobs = cp_reads = cp_writes = 0;
    cpx_n = 0; cache_used = 0; miss_n = 0; av_tried = 0;
    for (u32 i = 0; i < v.n_names; i++) {
        if (streq((const char *)v.names + i * ALB_N_SIZE, ".code")) c_name = i;
        if (streq((const char *)v.names + i * ALB_N_SIZE, ".data")) d_name = i;
    }
    for (u32 k = 0; k < v.n_modules; k++) { need |= uses_slots(&v, k, c_name, d_name); need_cp |= uses_cp(&v, k); }
    mem_fd = sys_open(app_mem, O_RDWR | O_CLOEXEC, 0);
    if (mem_fd < 0) BAIL("!! the camera application's memory cannot be opened: nothing applied");
    if (!again) {
        if (take_note(0)) { pass_close(); removal("the try note could not be made (Rule C)"); }
#ifdef AL_RAM_TEST
        if (need) have_slots = take_slots();                          /* the slots of this battery session, or INJECT */
#else
        if (need) have_slots = inject();
#endif
    } else have_slots = slot_code && slot_data && slots_sound();      /* after a switch-on: the first pass's slots, checked again; none are made */
    if (!read_maps()) BAIL("!! the camera application's list of mappings cannot be read: nothing more applied");
    app.rd = mem_rd;
    app.wr = mem_wr;
    app.maps = maps;
    app.names = v.names;
    app.n_names = v.n_names;
    if (have_slots) {                                                 /* the writer's last 4 KiB of each are not the bundle's */
        app.slot[0].lo = slot_code; app.slot[0].len = AL_CPW_AT;
        app.slot[1].lo = slot_data; app.slot[1].len = slot_data_len - AL_CPW_JOB_BACK;
    }
    for (u32 i = 0; i < v.n_names; i++)
        if (streq((const char *)v.names + i * ALB_N_SIZE, policy_app_files[0])) {
            app.code_lo[i] = POLICY_APPFW_CODE_LO; app.code_hi[i] = POLICY_APPFW_CODE_HI;
            app.tail_lo[i] = AL_APPFW_TAIL_LO; app.tail_hi[i] = AL_APPFW_TAIL_HI;       /* appFw.so's zero tail */
        }
    e = app_open(&app, maps_text, (u64)maps_len);
    put("mappings read: "); putn(app.n_maps); put(" ("); putd(e); line(")");
    if (e) BAIL("!! the list of mappings could not be understood: nothing more applied");
    /* The look, then the writes. Every module is first applied to a picture of the camera (the dry run: al_apply_module, its
     * writes kept in a list); the coprocessor lines the look needs are read in rounds of one job each (the first
     * dry runs say which; a dry run that met a line not yet read is only a look, never used). Then the list is written in the
     * modules' order: the application's memory at once, the coprocessor lines of consecutive modules in ONE job of the writer.
     * A place that changed since the look, or a write that fails: that module is put back, the modules before it stay, nothing
     * after it is written. */
    {
        static int verd[AL_MODS], when_ok[AL_MODS], fin[AL_MODS];
        static struct al_result vres[AL_MODS];
        static u32 ib[AL_MODS], ie[AL_MODS];
        static const struct al_host dry = { 0, v_wait, 0, 0, v_cp_rd, v_cp_wr, av_rd }, dry_say = { 0, v_wait, says, 0, v_cp_rd, v_cp_wr, av_rd };
        struct app vapp = app;
        u32 n_tried = 0, rounds = 0, pass, commit_stop = ~0u, batch_bad_end = 0;
        int clean = 0, say_pass;
        vapp.rd = v_app_rd;
        vapp.wr = v_app_wr;
        if (v.n_modules > AL_MODS) BAIL("!! more modules for this camera than this gate keeps: nothing applied");
        if (!ovl) {                                                    /* the room for the look: taken once, used by every pass */
            ovl_cap = (u32)(bundle_len / ALB_O_HEAD) + 64;
            ovd_cap = 2 * bundle_len + 65536;
            ovl = room(((u64)ovl_cap * sizeof *ovl + 4095) & ~4095ULL);
            ovd = room((ovd_cap + 4095) & ~4095ULL);
            cache = room(CACHE_LEN);
        }
        if (!ovl || !ovd || !cache) BAIL("!! no room for the dry run: nothing applied");
        if (need_cp && have_slots) cp_start();                        /* the writer and its buffer first (one round) */
        for (pass = 0, say_pass = 0; pass < 8 && !clean; pass++) {
            ovl_n = 0; ovd_used = 0; ovl_over = 0; missed = 0; miss_n = 0; miss_over = 0; n_tried = 0;
            for (u32 k = 0; k < v.n_modules; k++) {
                int a;
                struct al_result r;
                n_tried = k + 1;
                ib[k] = ovl_n;
                if (again && !back[k]) { verd[k] = AL_MOD_NOT_BACK; ie[k] = ovl_n; continue; }   /* after a switch-on: only what is put back */
                if (!have_slots && uses_slots(&v, k, c_name, d_name) && (a = al_when_module(&v, bundle, k, &app, &quiet, &r)) != AL_SKIPPED) {
                    verd[k] = AL_MOD_NO_SLOT;
                    when_ok[k] = a == 0;
                    vres[k] = r;
                    ie[k] = ovl_n;
                    continue;
                }
                cur_module = k;
                a = al_apply_module(&v, bundle, k, &vapp, say_pass ? &dry_say : &dry, &vres[k]);
                verd[k] = a;
                ie[k] = ovl_n;
                if (a != AL_APPLIED && a != AL_ALREADY && a != AL_SKIPPED && !missed) break;   /* a pass that met an unread line looks on */
            }
            if (ovl_over) BAIL("!! the dry run's list is full: nothing applied");
            if (missed) {                                              /* the lines it met unread: one round, then look again */
                if (cp_state <= 0 || cp_fill()) BAIL("!! the coprocessor lines the look needs could not be read: nothing applied");
                rounds++;
                say_pass = 0;
                continue;
            }
            if (say_pass) clean = 1;                                   /* a clean pass, run once more with its words said: the one used */
            say_pass = 1;
        }
        if (!clean) BAIL("!! the look did not settle (the coprocessor lines it needs kept changing): nothing applied");
        stamp(); put("looked: every module applied to a picture of the camera first; coprocessor rounds of the look: "); putn(rounds); line("");
        if (again)                                                     /* after a switch-on the camera application is never written */
            for (u32 k = 0; k < n_tried; k++) {
                int app_write = 0;
                if (verd[k] != AL_APPLIED) continue;
                for (u32 i = ib[k]; i < ie[k]; i++) if (ovl[i].space == SP_APP) app_write = 1;
                if (app_write) { verd[k] = AL_MOD_APP; n_tried = k + 1; break; }   /* this one is not put back, nor any after it */
            }
        flush(0);

        /* the writes */
        for (u32 k = 0; k < n_tried; k++) fin[k] = verd[k];
        for (u32 k = 0; k < n_tried && commit_stop == ~0u; k++) {
            int all_cp = 1, fail = 0;
            if (verd[k] != AL_APPLIED) continue;
            for (u32 i = ib[k]; i < ie[k]; i++) if (ovl[i].space != SP_CP) all_cp = 0;
            if (all_cp) {                                              /* this module and the CP-only ones right after it: one job */
                u32 j = k, n_runs = 0, bad_m = ~0u, bad;
                while (j + 1 < n_tried) {
                    int ok_next = verd[j + 1] != AL_APPLIED;
                    if (!ok_next) { ok_next = 1; for (u32 i = ib[j + 1]; i < ie[j + 1]; i++) if (ovl[i].space != SP_CP) ok_next = 0; }
                    if (!ok_next) break;
                    j++;
                }
                while (j > k && verd[j] != AL_APPLIED) j--;
                if (cp_runs_of(ib[k], ie[j], &n_runs) || !runs_fit(n_runs)) {   /* too many lines for one job (or the 4 KiB buffer): one module */
                    j = k;
                    if (cp_runs_of(ib[k], ie[k], &n_runs) || !runs_fit(n_runs)) goto by_entry;   /* still too many: its writes one by one */
                }
                bad = cp_runs_write(n_runs, &bad_m);
                if (!bad) { k = j; continue; }
                fail = cp_runs_undo(n_runs, bad_m) ? 2 : 1;
                if (bad_m == ~0u || bad_m < k) bad_m = k;
                fin[bad_m] = fail == 2 ? AL_UNDO_INCOMPLETE : AL_FAILED_UNDONE;
                for (u32 m = bad_m + 1; m <= j; m++) if (verd[m] == AL_APPLIED) fin[m] = AL_MOD_PUT_BACK;
                commit_stop = bad_m;
                batch_bad_end = j;
                break;
            }
        by_entry:
            for (u32 i = ib[k]; i < ie[k] && !fail; i++) {             /* any other module: its list in order */
                const struct ovl *e = &ovl[i];
                if (e->space == SP_WAIT) { nap(e->at); continue; }
                if (e->space == SP_APP) { if (commit_app(e)) { fail = 1; if (undo_app(e)) fail = 2; } }
                else {
                    u32 n_runs = 0, bad_m = ~0u;
                    if (cp_runs_of(i, i + 1, &n_runs)) fail = 1;
                    else if (cp_runs_write(n_runs, &bad_m)) fail = cp_runs_undo(n_runs, 0) ? 2 : 1;
                }
                if (fail) {                                            /* the module's earlier writes put back, last first */
                    says(0, "a write failed; putting back: module, place", k + 1, e->at);
                    for (u32 q = i; q-- > ib[k];) {
                        const struct ovl *b = &ovl[q];
                        if (b->space == SP_APP) { if (undo_app(b)) fail = 2; }
                        else if (b->space == SP_CP) {
                            u32 n_runs = 0, bad_m = ~0u;
                            if (cp_runs_of(q, q + 1, &n_runs)) { fail = 2; continue; }
                            for (u32 r = 0; r < n_runs; r++) for (u32 x = 0; x < runs[r].ll; x++) { u8 t = run_old[r][x]; run_old[r][x] = run_new[r][x]; run_new[r][x] = t; }
                            if (cp_runs_write(n_runs, &bad_m)) fail = 2;
                        }
                    }
                }
            }
            if (fail) { fin[k] = fail == 2 ? AL_UNDO_INCOMPLETE : AL_FAILED_UNDONE; commit_stop = k; }
        }
        stamp(); line(commit_stop == ~0u ? "landed: every module's writes, in the modules' order (the coprocessor lines of a run of modules in one call)"
                                         : "the writes stopped (see below)");

        /* the report, per module */
        for (u32 k = 0; k < n_tried; k++) {
            const u8 *m = v.modules + (u64)(v.first_module + k) * ALB_M_SIZE;
            u32 choice;
            int a = fin[k];
            if (a == AL_MOD_NOT_BACK) continue;
            if (a == AL_MOD_APP) {
                put("module "); putn(k + 1); put(" "); put((const char *)m);
                line(": not put back: a place of the camera application it writes no longer holds its bytes, and a pass after a switch-on never writes the application; the modules after it are not tried");
                continue;
            }
            {
                u64 off = 0;
                const u8 *first;
                for (int i = 0; i < 8; i++) off |= (u64)m[ALB_M_OFF + i] << (8 * i);
                first = bundle + off + ALB_S_HEAD;
                choice = first[ALB_O_OP] == ALB_OP_WHEN && first[ALB_O_OP + 1] == 0 ? first[ALB_O_AUX] : 0;
                if (choice) named[choice] = 1;
            }
            if (commit_stop != ~0u && k > commit_stop && !(k <= batch_bad_end && a == AL_MOD_PUT_BACK)) {
                put("module "); putn(k + 1); put(" "); put((const char *)m); line(": not written (a module before it failed while writing)");
                continue;
            }
            if (a == AL_MOD_NO_SLOT) {
                put("module "); putn(k + 1); put(" "); put((const char *)m); line(": not applied: it needs the slots, and there are none to use");
                if (choice && when_ok[k]) chosen[choice] = (u8)(k + 1);
                no_slot++;
                continue;
            }
            if (a == AL_MOD_PUT_BACK) {
                put("module "); putn(k + 1); put(" "); put((const char *)m); line(": written in the same call as the module that failed, and put back");
                continue;
            }
            put("module "); putn(k + 1); put(" "); put((const char *)m); put(": "); put(al_answer(a));
            put(" (to write "); putn(vres[k].to_do); put(", there already "); putn(vres[k].done); put(", other "); putn(vres[k].other);
            put(", written "); putn(a == AL_APPLIED ? vres[k].written : 0); line(")");
            if (choice && (a == AL_APPLIED || a == AL_ALREADY)) chosen[choice] = (u8)(k + 1);
            if (a == AL_APPLIED) {
                applied++;
                if (!again && marked_wake(&v, k) && !back[k]) { back[k] = 1; n_back++; }   /* the bundle marks it WAKE: put back after a switch-on */
            }
            else if (a == AL_ALREADY) already++;
            else if (a == AL_SKIPPED) skipped++;
            else {
                if (a == AL_UNDO_INCOMPLETE) line("!! a module was half written and could not be put back: TAKE THE BATTERY OUT");
                else if (a == AL_FAILED_UNDONE) line("!! a write failed; that module was put back");
                put(a == verd[k] ? "the modules after it are not tried. Applied before it: " : "the modules after it are not written. Applied before it: "); putn(applied); line("");
                if (commit_stop == ~0u) break;
            }
        }
    }
    pass_close();                                                      /* after the writes (off the way of every module) */
    if (again) { stamp(); put("put back "); putn(applied); put(", there already "); putn(already); put(", of the "); putn(n_back); line(" module(s) this gate puts back (marked WAKE in the bundle)"); }
    else {
        stamp(); put("applied "); putn(applied); put(", there already "); putn(already); put(", skipped (for another state of the camera) "); putn(skipped);
        put(", not applied for want of the slots "); putn(no_slot); put(", of "); putn(v.n_modules); line("");
    }
    for (u32 c = 1; !again && c <= ALB_MAX_CHOICE; c++) {
        if (!named[c]) continue;
        put("choice "); putn(c);
        if (chosen[c]) { const u8 *m = v.modules + (u64)(v.first_module + chosen[c] - 1) * ALB_M_SIZE; put(": "); put((const char *)m); line(" is the one for this camera"); }
        else line(": NO module of it is for this camera's state (see the bytes above): that part of the bundle is not applied");
    }
    flush(0);
    result = (int)applied;
out:
    pass_close();
    return result;
}
#undef BAIL

static struct alb_view view;                                              /* the bundle's index, as its check left it */

/* What runs now, into the report once (which program started this gate). */
static void list_processes(void)
{
    stamp(); line("processes now:");
    each_process(log_process, 0, 0);
    flush(0);
}

/* Step 2: the camera application must be the process expected; its start time is kept. */
static void app_found(void)
{
    if (!app_is_ours()) { stamp(); put("process "); put(app_pid); line(" is not named im.elf with parent 1"); end("the camera application is not the process expected: nothing done, nothing counted"); }
    app_start = stat_field(app_pid, 22);
    stamp(); put("camera application: process "); put(app_pid); put(", im.elf, parent 1, start time "); putd(app_start); line("");
#ifdef AL_RAM_TEST
    probe_facts();
#endif
}

/* ---------------------------------------------------------------- the work */
void _start(void)
{
    static u8 small[256], pub[32], st_etc[128], st_ctr[128];
    i64 fd, n, t;
    int e, n1, n2, nc;

    hard_end(AL_HARD_END_S);              /* the hard end: after 300 s (the RAM-only gate 600); none while a gate that stays waits */
    stand_apart();
    sc(NR_chdir, (i64)"/", 0, 0, 0, 0, 0);
    t0 = now_s();
    put("readcheck 1 level 1\neuid "); putn((u64)sc(NR_geteuid, 0, 0, 0, 0, 0, 0)); line("");
#ifdef AL_RAM_TEST
    line("algate " AL_VERSION " build " AL_BUILD_ID ": the gate of ArcaneLantern Boot " AL_VERSION ", RAM-ONLY (started over USB; nothing installed, nothing on flash written): "
         "it applies " NAME " (a try-out bundle or a card bundle), once");
#else
    line("algate " AL_VERSION " build " AL_BUILD_ID ": the gate of ArcaneLantern Boot " AL_VERSION ", installed on flash: it applies ALANTERN.BIN (never a try-out bundle)");
#endif
    stamp(); put("gate pid "); putn((u64)sc(NR_getpid, 0, 0, 0, 0, 0, 0)); put(", parent "); putn((u64)sc(NR_getppid, 0, 0, 0, 0, 0, 0));
    put(", own session "); putd(own_session); put(", scheduling class was "); putd(was_class); put(", inherited descriptors closed "); putn(inherited); line("");

    /* 1. one gate per battery session */
    fd = sys_open(LOCK, O_WRONLY | O_CREAT | O_EXCL, 0600);
#ifdef AL_RAM_TEST
    if (fd == -EEXIST) end("a RAM try already ran in this battery session (its lock is there): take the battery out for 10 s, then try again; nothing done");
#else
    if (fd == -EEXIST) removal("a second gate in one battery session (the lock is there): the claim is broken (Rule D)");
#endif
    if (fd < 0) end("the RAM lock could not be made: nothing done, nothing counted");
    sys_close(fd);
#ifndef AL_RAM_TEST
    if (!pass_take(1)) end("another gate is at work (its marker is there): nothing done, nothing counted");
#endif

    /* 2. the camera application; and what runs, once (which program started this gate). The installed gate: at 3b */
#ifdef AL_RAM_TEST
    if (!take_app_pid()) end("no process id of the camera application to use (see the line above): nothing done, nothing counted");
    app_found();
    body_markers();
#endif
    list_processes();

#ifdef AL_RAM_TEST
    /* 2b. the installed loader's gate first. Its work of this battery session must be over (or never come) before this gate reads a
     * card or writes anything: the two never write the camera application at once, and a try never lands in its 60 s. Its gate is
     * at work while it runs and its report is not a finished one; and one gate at a time holds the marker. */
    {
        static u8 st[128];
        int installed = sc(NR_newfstatat, AT_FDCWD, (i64)INSTALLED_GATE, (i64)st, 0, 0, 0) == 0, ran = 0, said = 0, busy = 0;
        int i;
        for (i = 0; i < 240; i++) {
            busy = installed_busy();
            ran = sc(NR_newfstatat, AT_FDCWD, (i64)INSTALLED_LOCK, (i64)st, 0, 0, 0) == 0;
            if (!busy && (ran || !installed || i >= 60) && pass_take(1)) break;
            if (!said) {
                stamp(); put("the installed loader: "); put(installed ? "there" : "not there");
                put(busy ? "; its gate is at work" : ran || !installed || i >= 60 ? "; another gate is at work" : "; its gate has not started yet");
                line(": waiting (up to 240 s)");
                flush(0);
                said = 1;
            }
            nap(1000);
        }
        stamp(); put("the installed loader: "); put(installed ? "there" : "not there");
        if (!pass_held) {
            line(busy ? "; its gate is still at work after 240 s" : "; another gate's marker is still there after 240 s");
            end("the installed loader's gate was still at work after 240 s: nothing applied, nothing counted");
        }
        line(ran ? "; its gate ran in this battery session and is not at work" : installed ? "; its gate did not start in this battery session (60 s waited)" : "");
        flush(0);
    }
#endif

    /* 3. Sony's check of the partition must be over */
    if (!wait_etc()) end("Sony's check of the partition did not end, or /etc is not mounted read-write, within 120 s: nothing done, nothing counted");
    stamp(); line("Sony's check is over and /etc is mounted read-write (5 s steady)");
    ctr = sys_open(CTR, O_RDONLY | O_DIRECTORY, 0);
    if (ctr < 0) removal("the counter folder " CTR " cannot be opened (Rule C)");
#ifndef AL_RAM_TEST
    if (sc(NR_newfstatat, AT_FDCWD, (i64)"/etc", (i64)st_etc, 0, 0, 0) < 0 || sc(NR_fstat, ctr, (i64)st_ctr, 0, 0, 0, 0) < 0
        || *(u64 *)st_etc != *(u64 *)st_ctr) {
        sys_close(ctr);
        ctr = -1;
        end("the counter folder is not on the filesystem mounted at /etc: nothing done, nothing counted");
    }
    /* 3b. the camera's facts, then the camera application (step 2) with the process id they name */
    if (!take_facts()) removal("the camera's facts (" FACTS ") are not there or not sound (Rule C)");
    stamp(); put("the camera's facts (written at install, from this camera): process "); put(app_pid); put("; card-driver markers");
    for (u32 i = 0; i < n_mk; i++) { put(" "); put(mk[i]); }
    line("");
    app_found();
#else
    (void)st_etc; (void)st_ctr;                                            /* RAM-only: the counters are on the RAM disk */
#endif

    /* 4. Rule B */
    if (!ctr_names_ok()) removal("unexpected entry in counter folder (Rule C)");
    n1 = counter("try.1");
    n2 = counter("try.2");
    nc = counter("nocard");
    n1_at_start = n1;
    stamp(); put("counters: try.1 "); putd(n1); put(", try.2 "); putd(n2); put(", nocard "); putd(nc); line(" (0 absent, 1 there, -1 a doubt)");
    if (n1 < 0 || n2 < 0 || nc < 0) removal("a counter is neither absent nor an empty file (Rule C)");
    if (!n1 && n2) removal("try.2 without try.1 (Rule C)");
    if (n1 && n2) removal("two try notes: two starts in a row did not end well (Rule B)");
    flush(0);

    /* 4b. a charging start? (owner's decision 2026-12-07: /proc/udm/upm_bootmode may be read; nothing under /proc/udm is written) */
    {
        static u8 bm[64], cl[512];
        i64 nb = slurp(AL_UDM_BOOTMODE, bm, sizeof bm - 1), nl = slurp(app_cmdline, cl, sizeof cl - 1);
        int usbj = 0;
        stamp(); put("boot mode (/proc/udm/upm_bootmode): ");
        if (nb < 0) { putd(nb); line(" (cannot be read: taken as a normal start)"); }
        else { putb((const char *)bm, (u64)nb); if (!nb || bm[nb - 1] != '\n') line(""); }
        for (i64 i = 0; i < nl; i++) if (!cl[i]) cl[i] = ' ';
        for (i64 i = 0; i + 4 <= nl; i++)
            if (same(cl + i, (const u8 *)"usbj", 4) && (i == 0 || cl[i - 1] == ' ') && (i + 4 == nl || cl[i + 4] == ' ')) usbj = 1;
        put("im.elf's command line: "); putb((const char *)cl, nl > 0 ? (u64)nl : 0); line("");
        if ((nb == 11 && same(bm, (const u8 *)"USB_CHARGE\n", 11)) || usbj)
            end("a CHARGING start (USB_CHARGE / usbj): nothing counted, nothing applied");
    }

    /* 5. Rule A, once a card driver is up */
    t = -1;
    if (card_present()) { t = 2; stamp(); line("a card's first sector reads already: the card driver is up (no marker wait)"); }
    else if (n_mk)
        for (int i = 0, steady = 0, seen = 0; i < 180; i++) {
            if (!seen) { list_nodes(); if (n_nodes) { seen = 1; stamp(); put("first card node seen: "); line(nodes[0]); } }
            steady = markers_up() ? steady + 1 : 0;
            if (steady >= 10) { t = 1; break; }
            nap(500);
        }
    if (t < 0 && n_mk) { stamp(); put("no card-driver marker within 90 s ("); putn(n_mk); line(" known): Rule A not judged, nothing counted"); }
    else if (t < 0) { stamp(); line("no card's first sector reads, and this build knows no card-driver marker of this body: Rule A not judged, nothing counted"); }
    else {
        int card = t == 2;
        if (!card) { stamp(); line("a card driver is up (5 s steady)"); }
        for (int i = 0; i < 20 && !card && !(card = card_present()); i++) nap(500);
        if (card) {
            if (!drop_counter("nocard")) removal("nocard could not be deleted (Rule C)");
            stamp(); line("Rule A: a card is there: the no-card count is none");
        } else if (nc) {
            removal("the second start in a row with no card (Rule A)");
        } else {
            if (!make_counter("nocard")) removal("nocard could not be made (Rule C)");
            end("Rule A: the first start with no card: noted, nothing else done (a second in a row removes the loader)");
        }
    }
    flush(0);

    /* 6. the firmware */
    n = slurp("/version.txt", small, sizeof small - 1);
    while (n > 0 && (small[n - 1] == '\n' || small[n - 1] == '\r' || small[n - 1] == ' ')) n--;
    if (n != (i64)slen(policy.firmware) || !same(small, (const u8 *)policy.firmware, (u64)n)) end("/version.txt is not the firmware this build is for: nothing more done");

#ifndef AL_RAM_TEST
    /* 6b. never beside a RAM-only try (its gate waits for this one; this one does not wait for it) */
    if (count_prog(RAM_GATE_PROG)) end("a RAM-only try (al_ram.gate) is running: nothing applied at this start");
#endif

    /* 7. the card's bundle */
#ifdef AL_RAM_TEST
    if (slurp(FLASH "/owner.pub", pub, 33) != 32) end("the card key is not there (32 bytes; the starter writes it from its key field): nothing applied");
#else
    if (slurp(FLASH "/owner.pub", pub, 33) != 32) end("the owner's key is not there (32 bytes): nothing applied");
#endif
    list_nodes();
    {
        int found = 0;
        stamp(); put("card nodes: "); putn(n_nodes); line("");
        for (u32 i = 0; i < n_nodes && !found; i++) found = try_card(nodes[i], NAME);    /* both gates: ALANTERN.BIN only (rules s4) */
#ifdef AL_RAM_TEST
        if (!found) end("no ALANTERN.BIN on any card: nothing applied");
#else
        if (!found) end("no ALANTERN.BIN on any card: nothing applied (the loader's normal answer to a card without the file)");
#endif
    }
    e = alb_check(bundle, bundle_len, pub, &policy, &view);
    stamp(); put("bundle check: "); putd(e); put(" = "); line(alb_reason(e));
    put("signed by key "); for (u32 i = 0; i < 8; i++) { static const char d[] = "0123456789abcdef"; char t[3] = { d[bundle[ALB_H_KEY_ID + i] >> 4], d[bundle[ALB_H_KEY_ID + i] & 15], 0 }; put(t); }
    line(e == ALB_E_KEY ? " (as the bundle says; not the key this gate holds)" : "");
    if (e == ALB_E_TRY) end("a TRY-OUT bundle (made for the RAM-only try over USB): the installed loader never applies one; nothing applied");
    if (e) end("no file: nothing applied");
    put("bundle sequence "); putn(view.sequence); put(", modules for this camera: "); putn(view.n_modules); line(view.flags & ALB_FLAG_TRY ? ", a TRY-OUT bundle" : "");

    /* 8. the first pass */
    woke();                                                                /* from here on a sleep of the camera is noticed */
    woke_signs();
    pass(&view, 0);

    /* 9. 60 awake seconds of the same im.elf after the last write, then the notes go (Rule B). A gate that applied a module the
     * bundle marks WAKE then stays for the battery session and puts those modules back after each switch-on (see the head of this
     * file). */
    {
        u32 quiet = 0, tick = 0, switch_ons = 0, put_back = 0;
        int staying = 0, again_due = woke();
        for (;;) {
            int w = again_due;
            again_due = 0;
            if (!w) {
                nap(250);
                tick++;
                w = woke();
            }
            if ((w || tick % 20 == 0) && !app_is_ours())
                end(noted ? "the camera application did not stay up 60 seconds: the try note stays (Rule B)" : "the camera application is gone: this gate ends");
            if (!w && noted && ++quiet >= 240) {                           /* 60 awake seconds since the last write */
                if (!app_is_ours()) end("the camera application did not stay up 60 seconds: the try note stays (Rule B)");
                if (!drop_counter("try.2") || !drop_counter("try.1")) removal("a try note could not be deleted (Rule C)");
                noted = 0;
                n1_at_start = 0;
                quiet = 0;
                stamp(); line("the camera application stayed up 60 seconds: try notes cleared");
                if (!n_back || (cp_dead && !staying)) {
#ifdef AL_RAM_TEST
                    end("applied: see the modules above; RAM only: a battery pull puts the camera back to stock");
#else
                    end("applied: see the modules above; the loader stays installed");
#endif
                }
                if (cp_dead) end("the coprocessor writer may not be used again in this battery session (see above): this gate ends; nothing more is put back");
                if (!staying) {
#ifndef AL_RAM_TEST
                    if (!loader_installed()) end("applied: see the modules above; the loader is no longer installed (its load line is gone): this gate does not stay");
#endif
                    staying = 1;
                    stamp(); put("applied: see the modules above; ");
#ifdef AL_RAM_TEST
                    put("RAM only: a battery pull puts the camera back to stock. ");
#else
                    put("the loader stays installed. ");
#endif
                    put("This gate stays for the battery session: after each switch-on it puts back the "); putn(n_back);
                    line(" module(s) its bundle marks WAKE (the coprocessor starts again with its own memory when the camera wakes)");
                    log_keep = logn;
                }
                if (ctr >= 0) { sys_close(ctr); ctr = -1; }                 /* nothing of /etc is held while it waits */
                pass_give();
                hard_end(0);
                flush(1);
#ifdef AL_RAM_TEST
                later = 1;                                                 /* the kit's result file is written; later reports have their own file */
#endif
            }
            if (!w) continue;

            /* a switch-on */
            switch_ons++;
            if (staying) logn = log_keep;                                  /* the report keeps the first pass and the latest switch-on */
            stamp(); put("switch-on "); putn(switch_ons); put(": the camera slept (");
            if (woke_by & WOKE_SLEEPS) put("the kernel's count of sleeps grew; ");
            if (woke_by & WOKE_KLOG) { put("the kernel log's clock went back from "); put_s3(klog_from); put(" s to "); put_s3(klog_to); put(" s; "); }
            if (woke_by & WOKE_CLOCKS) put("the kernel's clocks count time asleep; ");
            put("the kernel's count of sleeps is now ");
            if (sleeps_to >= 0) putn((u64)sleeps_to); else put("not to be read");
            put(", time asleep by its clocks "); putd(woke_asleep); line(" ms)");
            if (!n_back || cp_dead) { line("  nothing of this gate's to put back"); flush(noted ? 0 : 1); again_due = woke(); continue; }
#ifndef AL_RAM_TEST
            if (!loader_installed()) end("the loader is no longer installed (its load line is gone): nothing is put back; this gate ends");
#endif
            hard_end(AL_HARD_END_S);
            flush(0);
            if (!pass_held && !pass_take(240)) { stamp(); line("  another gate is at work (its marker stayed for 60 s): nothing put back at this switch-on"); }
            else if (noted || !counters_again()) {
                for (int attempt = 0; attempt < 3 && !cp_dead; attempt++) {
                    int n_put;
                    if (attempt) for (int i = 0; i < 20; i++) nap(250);
                    if (!app_is_ours()) end("the camera application is gone: the try note stays (Rule B)");
                    e = alb_check(bundle, bundle_len, pub, &policy, &view);
                    if (e) { stamp(); put("  the bundle kept from the first pass does not pass its check any more ("); putd(e); line(")"); end("the kept bundle is damaged: nothing put back; this gate ends"); }
                    stamp(); put("  look "); putn((u64)attempt + 1); line(" of at most 3 (the bundle kept from the first pass passes its check again):");
                    if (woke()) line("  a sign of another sleep came before this look: this look answers for it too");
                    n_put = pass(&view, 1);
                    if (n_put > 0) { put_back += (u32)n_put; break; }
                }
                quiet = 0;
            }
            if (staying) pass_give();
            stamp(); put("switch-ons so far: "); putn(switch_ons); put("; modules put back in all: "); putn(put_back); line("");
            hard_end(noted ? AL_HARD_END_S : 0);
            flush(noted ? 0 : 1);
            again_due = woke();                                            /* a sleep during this work is not missed */
        }
    }
}
