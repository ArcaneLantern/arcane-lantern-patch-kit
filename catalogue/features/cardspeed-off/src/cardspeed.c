/* SPDX-License-Identifier: GPL-3.0-only
 * Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
 *
 * SD card speed check off: the routine in the camera application that takes the check out of the recorder.
 *
 * THE CHECK. Before a movie, Sony's recorder (libmpr.so) asks one function of its own whether the card is fast enough for the settings
 * (RateCheck::GetMediaTransferRateInh). For a card below the class the settings need, the function stores one of five marks, with two instructions. A slot
 * with a mark does not record. Over USB, the step cardspeed for the FX30 puts a NOP in the place of both instructions, so no mark is ever made; Maximapple
 * brought it to the ZV-E1, and a ZV-E1 has recorded with it. A card of the start-up loader can change appFw.so only, not the recorder. So this routine, which
 * is in appFw.so, does it there.
 *
 * WHAT IT DOES, once, at the first event after the card's changes are in place:
 *   1. The function must be Sony's in every instruction (a sum over all of them). Then the two instructions go. Each is read back; if one cannot be written,
 *      both are as before and nothing else is done.
 *   2. The recorder keeps its last answer for each slot, and one for recording on both cards at once. A mark may be in them. The marks go, with Sony's two
 *      functions for changing what is kept: the first takes the recorder's lock, the second stores, gives the lock back, and leaves word for the
 *      application if something is different.
 *   3. The application keeps an answer too, from when the camera started, and refuses the REC button by it. Nothing asks again until a setting or the card
 *      changes. So Sony's own question is asked once more here. Sony's rules then open what the old answer had closed, before the event is dealt with.
 * There are moments when Sony's question is not answered (a movie that goes to HDMI or a stream only). While an old answer stays, it is asked again at the
 * 2nd, 4th, 8th, 16th ... event.
 *
 * WHAT STAYS. Everything else in the recorder's answer: no card, a full or locked card, settings that are not to be had, and "not while the card is still
 * being written to".
 *
 * THE WAY IN. Sony's function for an event begins with a call that runs the rules of all settings that have changed. That call leads here, and this routine
 * ends in it. Every event comes through there, one after the other, on one thread, and no lock is held.
 *
 * It lies in the relocation table of appFw.so, which the program is finished with once it has started. The names that begin with sony_ are places in
 * appFw.so: places.toml has them, build_cardspeed.py checks them against the camera's own file and gives them to the linker.
 */
typedef unsigned long u64;
typedef unsigned int u32;

#pragma GCC visibility push(hidden)
extern void *sony_dlsym(void *handle, const char *name);
extern void sony_rules(void);                                   /* run the rules of all settings that have changed */
extern void sony_model(void **settings);                        /* where the settings are, as sony_ask wants it */
extern void sony_ask(void **settings, int mode);                /* ask the recorder about both slots with the settings as they are, and keep its answer */
extern const volatile int sony_cause1, sony_cause2;             /* that answer: 0 records, 1 not with these settings, 2 to 6 the card is too slow */
#ifdef WITH_MODE                                                /* the FX3, FX3A and FX30: their sony_ask is told the exposure mode, the others look */
extern const volatile int sony_mode;
#else
#define sony_mode 0
#endif
extern volatile struct { u32 stage, asked; } our_state;         /* zero when the program starts */
#pragma GCC visibility pop

enum { NOT_YET = 0, LEFT_ALONE = 1, TAKEN_OUT = 0x32435343 };   /* our_state.stage; any other number: somebody else's, nothing is done */

#define STORE 0xb9000260u                                       /* str w0, [x19]: the mark goes where the recorder looks for it */
#define NOP 0xd503201fu
#define MARKS 0xf800u                                           /* 0x800, 0x1000, 0x2000, 0x4000, 0x8000 */

struct kept {                                                   /* mpr::getMovieRecStatusOutParam: what the recorder keeps */
    u32 more[17], both;                                         /* both: the inhibit words of the slots together, for recording on both cards at once */
    struct { u32 card, media, inhibit, writing; } slot[4];
};
_Static_assert(sizeof(struct kept) == 0x88 && __builtin_offsetof(struct kept, both) == 0x44 && __builtin_offsetof(struct kept, slot[0].inhibit) == 0x50,
               "the recorder's structure");
typedef int (*lock_and_read)(struct kept *);
typedef int (*store_and_unlock)(const struct kept *, int always_tell);

static inline long syscall4(long n, long a, long b, long c, long d)
{
    register long x8 __asm__("x8") = n, x0 __asm__("x0") = a, x1 __asm__("x1") = b, x2 __asm__("x2") = c, x3 __asm__("x3") = d;
    __asm__ volatile("svc #0" : "+r"(x0) : "r"(x8), "r"(x1), "r"(x2), "r"(x3) : "memory", "cc");
    return x0;
}

/* One instruction, through /proc/self/mem (pwrite64): the kernel writes a page that the program may only run, and keeps the instruction cache right. */
__attribute__((noinline)) static int put(long mem, volatile u32 *at, u32 word)
{
    return syscall4(68, mem, (long)&word, 4, (long)at) == 4 && *at == word;
}

/* Gives our_state.stage: what has become of the check. */
__attribute__((noinline)) static u32 take_out(void)
{
    static const char check[] = "_ZN9RateCheck23GetMediaTransferRateInhEcN3mpr13movieRecParamERbRNS0_6InhBitE", self[] = "/proc/self/mem",
                      read[] = "_ZN3mpr26GetMovieRecStatusForUpdateEPNS_25getMovieRecStatusOutParamE",
                      store[] = "_ZN3mpr17SetMovieRecStatusERKNS_25getMovieRecStatusOutParamEb";
    volatile u32 *f = sony_dlsym(0, check);
    lock_and_read lock = (lock_and_read)sony_dlsym(0, read);
    store_and_unlock unlock = (store_and_unlock)sony_dlsym(0, store);
    struct kept k;
    u64 sum = CHECK_SUM0;
    long mem;

    if (!f || !lock || !unlock) return NOT_YET;                                     /* the recorder is not loaded: again at the next event */
    u32 was1 = f[MARK1], was2 = f[MARK2];
    for (u32 i = 0; i < CHECK_WORDS; i++) {
        u32 w = f[i];
        if (w == NOP && (i == MARK1 || i == MARK2)) w = STORE;                      /* taken out already, by a USB kit */
        sum = (sum ^ w) * 0x100000001b3UL;                                          /* one wrong bit always gives another sum */
    }
    if (sum != CHECK_SUM) return LEFT_ALONE;
    if ((mem = syscall4(56, -100, (long)self, 2, 0)) < 0) return LEFT_ALONE;        /* openat, O_RDWR */
    int out = put(mem, f + MARK1, NOP) && put(mem, f + MARK2, NOP);
    if (!out) {
        put(mem, f + MARK2, was2);
        put(mem, f + MARK1, was1);
    }
    syscall4(57, mem, 0, 0, 0);                                                     /* close */
    if (!out) return LEFT_ALONE;
    lock(&k);                                                                       /* waits for an update that is still at work with the old check */
    k.both &= ~MARKS;
    for (u32 i = 0; i < 4; i++) k.slot[i].inhibit &= ~MARKS;
    unlock(&k, 0);
    return TAKEN_OUT;
}

static inline int too_slow(int cause) { return (u32)cause - 2 < 5; }

__attribute__((section(".text.0"))) void hook_rules(void)
{
    if (our_state.stage == NOT_YET) {
        our_state.stage = LEFT_ALONE;                                               /* an event that comes up inside this one does not begin again */
        our_state.stage = take_out();
    }
    if (our_state.stage == TAKEN_OUT) {
        u32 n = too_slow(sony_cause1) || too_slow(sony_cause2) ? our_state.asked + 1 : 0;
        our_state.asked = n;
        if (n && !(n & (n - 1))) {
            void *settings;
            sony_model(&settings);
            sony_ask(&settings, sony_mode);
        }
    }
    sony_rules();
}
