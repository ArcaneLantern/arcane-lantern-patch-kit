// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
/*
 * alb.c: the camera-side check of a bundle file (format ALB1, alb_format.h). ArcaneLantern Boot, session AL1, 2026-12-05.
 * No library, no system call, no allocation: it is handed the file's bytes and answers 0 (sound, for this camera) or the reason it is
 * "no file". Built for the camera and for the PC from this one file, so the PC tool can say what the camera will say.
 *
 * Order of the check. Nothing of the index or of a module is looked at before the signature has been checked:
 *   1. the header's own shape (magic, version, sizes, zero padding);
 *   2. the key id and the Ed25519 signature, by the owner's key, of the format tag followed by the header;
 *   3. the index: its SHA-256 (held by the signed header), its one permitted layout, every record of every table;
 *   4. the entry for this camera body and firmware, and the core interface it asks for;
 *   5. the SHA-256 of every module's section (held by the index), those of other bodies too; then, for each module of this camera's
 *      entry: every operation record, that every write with a fixed address lies inside the module's write-set, and that the
 *      write-set lies inside what this core permits.
 * A write whose address comes from a register (RESOLVE) cannot be judged here; the interpreter judges it at the moment it is made.
 */
#include "alb.h"
#include "al_sha256.h"
#include "ed25519.h"

static u32 rd16(const u8 *p) { return (u32)p[0] | ((u32)p[1] << 8); }
static u32 rd32(const u8 *p) { return (u32)p[0] | ((u32)p[1] << 8) | ((u32)p[2] << 16) | ((u32)p[3] << 24); }
static u64 rd64(const u8 *p) { return (u64)rd32(p) | ((u64)rd32(p + 4) << 32); }
static u64 up(u64 v, u64 a) { return (v + a - 1) / a * a; }

static int zero(const u8 *p, u64 n)
{
    u8 d = 0;
    for (u64 i = 0; i < n; i++) d |= p[i];
    return d == 0;
}

static int equal(const u8 *a, const u8 *b, u64 n)
{
    u8 d = 0;
    for (u64 i = 0; i < n; i++) d |= (u8)(a[i] ^ b[i]);
    return d == 0;
}

static void sha256(const u8 *p, u64 n, u8 out[32])
{
    struct sha s;
    sha_init(&s);
    sha_add(&s, p, n);
    sha_end(&s, out);
}

/* A text field: one or more of A-Z a-z 0-9 . _ - and then zero bytes to the end of the field, at least one. */
static int text(const u8 *p, u32 size)
{
    u32 n = 0;
    while (n < size && p[n]) {
        u8 c = p[n];
        if (!((c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '.' || c == '_' || c == '-')) return 0;
        n++;
    }
    return n >= 1 && n < size && zero(p + n, size - n);
}

/* The field holds exactly this string. */
static int text_is(const u8 *p, u32 size, const char *s)
{
    u32 n = 0;
    while (s[n]) {
        if (n >= size || p[n] != (u8)s[n]) return 0;
        n++;
    }
    return n < size && p[n] == 0;
}

/* [base, base + len) lies inside [wbase, wbase + wlen); no sum may wrap. */
static int inside(u64 base, u64 len, u64 wbase, u64 wlen)
{
    return len >= 1 && base >= wbase && len <= wlen && base - wbase <= wlen - len;
}

static const u8 magic[8] = { 0x89, 'A', 'L', 'B', 0x0d, 0x0a, 0x1a, 0x0a };
static const u8 format_tag[ALB_TAG_BYTES] = ALB_FORMAT_TAG;

/* One module's section: its records. `m` is the module's record in the index. */
static int check_section(const u8 *file, const u8 *index, const u8 *m, u32 n_names, const u8 *ws_table, const struct alb_policy *pol, u32 names_off)
{
    u64 off = rd64(m + ALB_M_OFF), bytes = rd64(m + ALB_M_BYTES);
    const u8 *s = file + off;
    u32 n_ops = rd32(s + ALB_S_N_OPS), ops_bytes = rd32(s + ALB_S_OPS_BYTES), blob_bytes = rd32(s + ALB_S_BLOB_BYTES);
    u32 first_ws = rd32(m + ALB_M_FIRST_WS), n_ws = rd32(m + ALB_M_N_WS);
    u32 used = 0, pos = 0, reg_space[ALB_REGS], others = 0;

    if (!(s[0] == 'A' && s[1] == 'L' && s[2] == 'M' && s[3] == '1')) return ALB_E_SECTION;
    if (n_ops != rd32(m + ALB_M_N_OPS) || rd32(s + ALB_S_BLOB_OFF) != ALB_S_HEAD + (u64)ops_bytes) return ALB_E_SECTION;
    if ((u64)ALB_S_HEAD + ops_bytes + blob_bytes != bytes || (ops_bytes & 7)) return ALB_E_SECTION;
    if (!zero(s + ALB_S_USED, ALB_S_HEAD - ALB_S_USED)) return ALB_E_PADDING;
    for (u32 r = 0; r < ALB_REGS; r++) reg_space[r] = 0;

    for (u32 k = 0; k < n_ops; k++) {
        if (ops_bytes - pos < ALB_O_HEAD) return ALB_E_OP;
        const u8 *o = s + ALB_S_HEAD + pos;
        u32 op = rd16(o + ALB_O_OP), space = rd16(o + ALB_O_SPACE), flags = rd32(o + ALB_O_FLAGS);
        u64 addr = rd64(o + ALB_O_ADDR);
        u32 len = rd32(o + ALB_O_LEN), ref = rd32(o + ALB_O_REF), aux = rd32(o + ALB_O_AUX);
        u64 body = 0;
        int rel = 0, writes = 0;
        if (rd32(o + ALB_O_RESERVED)) return ALB_E_OP;
        switch (op) {
        case ALB_OP_GUARD:
        case ALB_OP_WRITE:
            if (flags & ~ALB_OPF_REL) return ALB_E_OP;
            rel = (flags & ALB_OPF_REL) != 0;
            if (len < 1 || len > ALB_MAX_SITE) return ALB_E_OP;
            if (rel ? aux >= ALB_REGS : aux != 0) return ALB_E_OP;
            body = op == ALB_OP_WRITE ? 2 * (u64)len : len;
            writes = op == ALB_OP_WRITE;
            break;
        case ALB_OP_RESOLVE:
            if (flags || aux >= ALB_REGS || len < 1 || len > ALB_MAX_STEPS) return ALB_E_OP;
            body = 4 * (u64)len;
            break;
        case ALB_OP_LOAD:
            if (flags || len < 1 || len > blob_bytes || aux > blob_bytes - len) return ALB_E_OP;
            writes = 1;
            break;
        case ALB_OP_WAIT:
            if (flags || space || addr || len || ref != ALB_NONE || aux < 1 || aux > ALB_MAX_WAIT_MS) return ALB_E_OP;
            break;
        case ALB_OP_PTR:
            if ((flags & ~ALB_OPF_CHECK) || len != 8 || aux || space != ALB_SPACE_APP) return ALB_E_OP;
            body = 32;
            writes = !(flags & ALB_OPF_CHECK);
            break;
        case ALB_OP_TREE:
            if (flags || len != 4 || aux || space != ALB_SPACE_APP) return ALB_E_OP;
            body = 12;
            writes = 1;
            break;
        case ALB_OP_CHECK:                                                 /* core API 4: a check compiled into the loader, data only */
            if (pol->core_api < 4 || flags || addr || aux != ALB_CHECK_DMM_UNITS_FREE || space != ALB_SPACE_CP || len < 4 || len > ALB_MAX_CHECK || (len & 3)) return ALB_E_OP;
            body = len;
            break;
        case ALB_OP_WHEN:                                                  /* only before every other record of the module */
            if (flags || len < 1 || len > ALB_MAX_WHEN || aux > ALB_MAX_CHOICE || space != ALB_SPACE_APP || others) return ALB_E_OP;
            if (k > 0 && aux) return ALB_E_OP;                             /* the choice is named by the first record only */
            body = len;
            break;
        default:
            return ALB_E_OP;
        }
        if (op != ALB_OP_WHEN) others = 1;
        if (op != ALB_OP_WAIT) {
            if (space < 1 || space > ALB_SPACE_MAX) return ALB_E_OP_SPACE;
            if (space == ALB_SPACE_APP ? ref >= n_names : ref != ALB_NONE) return ALB_E_OP_SPACE;
            if (!(rd32(m + ALB_M_SPACES) & (1u << space))) return ALB_E_OP_SPACE;
            used |= 1u << space;
        }
        if (op == ALB_OP_RESOLVE) reg_space[aux] = space;
        if (rel && reg_space[aux] != space) return ALB_E_OP_SPACE;          /* no RESOLVE before it, or one of another space */
        if (rel && space == ALB_SPACE_APP) return ALB_E_OP_SPACE;           /* addresses in the application are file offsets, never pointers */
        if (op == ALB_OP_RESOLVE && space == ALB_SPACE_APP) return ALB_E_OP_SPACE;
        if (writes && !rel) {
            int found = 0;
            for (u32 w = 0; w < n_ws && !found; w++) {
                const u8 *r = ws_table + (u64)(first_ws + w) * ALB_W_SIZE;
                found = rd32(r + ALB_W_SPACE) == space && rd32(r + ALB_W_NAME) == ref
                        && inside(addr, op == ALB_OP_TREE ? ALB_TREE_ROOT : len, rd64(r + ALB_W_BASE), rd64(r + ALB_W_LEN));
            }
            if (!found) return ALB_E_OP_OUTSIDE;
        }
        {
            u64 real = body;
            body = up(body, 8);
            if (body > ops_bytes - pos - ALB_O_HEAD) return ALB_E_OP;
            if (!zero(o + ALB_O_HEAD + real, body - real)) return ALB_E_PADDING;
            if (op == ALB_OP_PTR)                                           /* the two values: a name of the table or none, and a zero word */
                for (u32 v = 0; v < 2; v++) {
                    u32 name = rd32(o + ALB_O_HEAD + 16 * v);
                    if ((name != ALB_NONE && name >= n_names) || rd32(o + ALB_O_HEAD + 16 * v + 4)) return ALB_E_OP_SPACE;
                }
        }
        pos += ALB_O_HEAD + (u32)body;
    }
    if (pos != ops_bytes || used != rd32(m + ALB_M_SPACES)) return ALB_E_SECTION;

    /* what this core permits: every place the module may write must be inside it */
    for (u32 w = 0; w < n_ws; w++) {
        const u8 *r = ws_table + (u64)(first_ws + w) * ALB_W_SIZE;
        u32 space = rd32(r + ALB_W_SPACE);
        int found = 0;
        if (space == ALB_SPACE_APP) {
            const u8 *name = index + names_off + (u64)rd32(r + ALB_W_NAME) * ALB_N_SIZE;
            for (u32 i = 0; i < pol->n_app_files && !found; i++) found = text_is(name, ALB_N_SIZE, pol->app_files[i]);
        } else {
            for (u32 i = 0; i < pol->n_windows && !found; i++)
                found = pol->windows[i].space == space && inside(rd64(r + ALB_W_BASE), rd64(r + ALB_W_LEN), pol->windows[i].base, pol->windows[i].len);
        }
        if (!found) return ALB_E_POLICY;
    }
    return ALB_OK;
}

int alb_check(const u8 *file, u64 n, const u8 pub[32], const struct alb_policy *pol, struct alb_view *view)
{
    u8 got[32];
    u32 index_bytes, sig_off, n_targets, n_modules, n_ws, n_names, off_t, off_m, off_w, off_n, flags;
    const u32 known = pol->core_api >= 3 ? ALB_FLAG_DISABLED | ALB_FLAG_TRY : ALB_FLAG_DISABLED;     /* the flags this core knows */
    const u8 *index, *target = 0;
    u64 end;

    /* 1. the header's own shape */
    if (n < 3 * (u64)ALB_BLOCK) return ALB_E_SHORT;
    if (!equal(file + ALB_H_MAGIC, magic, 8)) return ALB_E_MAGIC;
    if (rd16(file + ALB_H_MAJOR) != ALB_MAJOR || rd16(file + ALB_H_MINOR) != ALB_MINOR) return ALB_E_VERSION;
    if (n > ALB_MAX_FILE || (n % ALB_BLOCK) || rd64(file + ALB_H_FILE_BYTES) != n) return ALB_E_SIZE;
    flags = rd32(file + ALB_H_FLAGS);
    index_bytes = rd32(file + ALB_H_INDEX_BYTES);
    sig_off = rd32(file + ALB_H_SIG_OFF);
    if (rd32(file + ALB_H_HDR_BYTES) != ALB_BLOCK || rd32(file + ALB_H_INDEX_OFF) != ALB_BLOCK || rd32(file + ALB_H_SIG_BYTES) != 64
        || rd32(file + ALB_H_RESERVED) || (flags & ~known)) return ALB_E_HEADER;
    if (index_bytes < ALB_I_HEAD || index_bytes > ALB_MAX_INDEX || (index_bytes & 7)) return ALB_E_HEADER;
    if (sig_off != ALB_BLOCK + up(index_bytes, ALB_BLOCK) || (u64)sig_off + ALB_BLOCK > n) return ALB_E_HEADER;
    if (!zero(file + ALB_H_USED, ALB_BLOCK - ALB_H_USED)) return ALB_E_PADDING;

    /* 2. whose it is */
    {
        struct sha s;
        sha_init(&s);
        sha_add(&s, format_tag, ALB_TAG_BYTES);
        sha_add(&s, pub, 32);
        sha_end(&s, got);
    }
    if (!equal(got, file + ALB_H_KEY_ID, 8)) return ALB_E_KEY;
    if (!al_ed25519_verify_pre(pub, format_tag, ALB_TAG_BYTES, file, ALB_BLOCK, file + sig_off)) return ALB_E_SIGNATURE;
    if (!zero(file + sig_off + 64, ALB_BLOCK - 64)) return ALB_E_PADDING;

    /* 3. the index */
    index = file + ALB_BLOCK;
    sha256(index, index_bytes, got);
    if (!equal(got, file + ALB_H_INDEX_SHA, 32)) return ALB_E_INDEX_HASH;
    if (!zero(index + index_bytes, sig_off - ALB_BLOCK - index_bytes)) return ALB_E_PADDING;
    n_targets = rd32(index + ALB_I_N_TARGETS);
    n_modules = rd32(index + ALB_I_N_MODULES);
    n_ws = rd32(index + ALB_I_N_WS);
    n_names = rd32(index + ALB_I_N_NAMES);
    if (n_targets < 1 || n_targets > ALB_MAX_TARGETS || n_modules > ALB_MAX_MODULES || n_ws > ALB_MAX_WS || n_names > ALB_MAX_NAMES) return ALB_E_LIMIT;
    off_t = rd32(index + ALB_I_OFF_TARGETS);
    off_m = rd32(index + ALB_I_OFF_MODULES);
    off_w = rd32(index + ALB_I_OFF_WS);
    off_n = rd32(index + ALB_I_OFF_NAMES);
    if (off_t != ALB_I_HEAD || off_m != off_t + n_targets * ALB_T_SIZE || off_w != off_m + n_modules * ALB_M_SIZE
        || off_n != off_w + n_ws * ALB_W_SIZE || index_bytes != up((u64)off_n + n_names * ALB_N_SIZE, 8)) return ALB_E_INDEX_LAYOUT;
    if (!zero(index + off_n + n_names * ALB_N_SIZE, index_bytes - (off_n + n_names * ALB_N_SIZE))) return ALB_E_PADDING;

    for (u32 i = 0; i < n_names; i++)
        if (!text(index + off_n + i * ALB_N_SIZE, ALB_N_SIZE)) return ALB_E_TEXT;
    for (u32 i = 0; i < n_ws; i++) {
        const u8 *r = index + off_w + i * ALB_W_SIZE;
        u32 space = rd32(r + ALB_W_SPACE), name = rd32(r + ALB_W_NAME);
        u64 base = rd64(r + ALB_W_BASE), len = rd64(r + ALB_W_LEN);
        if (space < 1 || space > ALB_SPACE_MAX || (space == ALB_SPACE_APP ? name >= n_names : name != ALB_NONE)) return ALB_E_WRITESET;
        if (len < 1 || base + len < base) return ALB_E_WRITESET;
    }
    end = (u64)sig_off + ALB_BLOCK;
    for (u32 i = 0; i < n_modules; i++) {
        const u8 *m = index + off_m + i * ALB_M_SIZE;
        u64 off = rd64(m + ALB_M_OFF), bytes = rd64(m + ALB_M_BYTES);
        u32 cls = m[ALB_M_CLASS], kind = m[ALB_M_KIND], when = rd16(m + ALB_M_WHEN), spaces = rd32(m + ALB_M_SPACES), ops = rd32(m + ALB_M_N_OPS);
        u32 first_ws = rd32(m + ALB_M_FIRST_WS), cnt_ws = rd32(m + ALB_M_N_WS);
        if (!text(m + ALB_M_NAME, 24)) return ALB_E_TEXT;
        if (!zero(m + ALB_M_USED, ALB_M_SIZE - ALB_M_USED)) return ALB_E_PADDING;
        if (cls > ALB_CLASS_CODE || kind > ALB_KIND_DATA) return ALB_E_MODULE;
        if ((kind == ALB_KIND_VCD_CODE || kind == ALB_KIND_APP_CODE) && cls != ALB_CLASS_CODE) return ALB_E_MODULE;
        if (when != ALB_WHEN_SESSION && when != (ALB_WHEN_SESSION | ALB_WHEN_WAKE)) return ALB_E_MODULE;
        if ((spaces & ~0x1eu) || ops < 1 || ops > ALB_MAX_OPS) return ALB_E_MODULE;
        if (first_ws > n_ws || cnt_ws > n_ws - first_ws) return ALB_E_MODULE;
        if (off != end || bytes < ALB_S_HEAD + ALB_O_HEAD || bytes > n || off > n - bytes) return ALB_E_SECTION_PLACE;
        end = up(off + bytes, ALB_BLOCK);
        if (end > n) return ALB_E_SECTION_PLACE;
        if (!zero(file + off + bytes, end - (off + bytes))) return ALB_E_PADDING;
    }
    if (end != n) return ALB_E_SIZE;
    for (u32 i = 0; i < n_targets; i++) {
        const u8 *t = index + off_t + i * ALB_T_SIZE;
        u32 first = rd32(t + ALB_T_FIRST_MODULE), cnt = rd32(t + ALB_T_N_MODULES);
        if (!text(t + ALB_T_MODEL, 16) || !text(t + ALB_T_FIRMWARE, 32)) return ALB_E_TEXT;
        if (!zero(t + ALB_T_USED, ALB_T_SIZE - ALB_T_USED)) return ALB_E_PADDING;
        if (first > n_modules || cnt > n_modules - first) return ALB_E_TARGET;
        for (u32 j = 0; j < i; j++) {                                       /* one entry per body and firmware */
            const u8 *e = index + off_t + j * ALB_T_SIZE;
            if (equal(t + ALB_T_MODEL, e + ALB_T_MODEL, 16) && equal(t + ALB_T_FIRMWARE, e + ALB_T_FIRMWARE, 32)) return ALB_E_TARGET;
        }
        if (text_is(t + ALB_T_MODEL, 16, pol->model) && text_is(t + ALB_T_FIRMWARE, 32, pol->firmware)) target = t;
    }

    /* 4. this camera */
    if (!target) return ALB_E_NO_TARGET;
    if (rd32(target + ALB_T_CORE_API_MIN) < 1 || rd32(target + ALB_T_CORE_API_MIN) > pol->core_api) return ALB_E_CORE_API;
    if (view) {
        view->flags = flags;
        view->sequence = rd64(file + ALB_H_SEQUENCE);
        view->bundle_id = file + ALB_H_BUNDLE_ID;
        view->index = index;
        view->modules = index + off_m;
        view->first_module = rd32(target + ALB_T_FIRST_MODULE);
        view->n_modules = rd32(target + ALB_T_N_MODULES);
        view->ws = index + off_w;
        view->names = index + off_n;
        view->n_names = n_names;
    }
    if (flags & ALB_FLAG_DISABLED) return ALB_E_DISABLED;
    if ((flags & ALB_FLAG_TRY) && !pol->try_ok) return ALB_E_TRY;

    /* 5. every module's section is the one the index was signed for: also those of other bodies, so that a file with any damage
     * anywhere is no file; then the records of this camera's modules */
    for (u32 i = 0; i < n_modules; i++) {
        const u8 *m = index + off_m + i * ALB_M_SIZE;
        sha256(file + rd64(m + ALB_M_OFF), rd64(m + ALB_M_BYTES), got);
        if (!equal(got, m + ALB_M_SHA, 32)) return ALB_E_SECTION_HASH;
    }
    for (u32 i = 0; i < rd32(target + ALB_T_N_MODULES); i++) {
        const u8 *m = index + off_m + (u64)(rd32(target + ALB_T_FIRST_MODULE) + i) * ALB_M_SIZE;
        int e = check_section(file, index, m, n_names, index + off_w, pol, off_n);
        if (e) return e;
    }
    /* 6. choices: of the modules of one choice at most one can be applied. Their first records are WHEN records at the same place,
     * of the same length, and no two hold the same bytes. (The records' shape was checked above.) */
    for (u32 i = 0; i < rd32(target + ALB_T_N_MODULES); i++) {
        const u8 *a = file + rd64(index + off_m + (u64)(rd32(target + ALB_T_FIRST_MODULE) + i) * ALB_M_SIZE + ALB_M_OFF) + ALB_S_HEAD;
        if (rd16(a + ALB_O_OP) != ALB_OP_WHEN || !rd32(a + ALB_O_AUX)) continue;
        for (u32 j = 0; j < i; j++) {
            const u8 *b = file + rd64(index + off_m + (u64)(rd32(target + ALB_T_FIRST_MODULE) + j) * ALB_M_SIZE + ALB_M_OFF) + ALB_S_HEAD;
            if (rd16(b + ALB_O_OP) != ALB_OP_WHEN || rd32(b + ALB_O_AUX) != rd32(a + ALB_O_AUX)) continue;
            if (rd32(a + ALB_O_REF) != rd32(b + ALB_O_REF) || rd64(a + ALB_O_ADDR) != rd64(b + ALB_O_ADDR) || rd32(a + ALB_O_LEN) != rd32(b + ALB_O_LEN)
                || equal(a + ALB_O_HEAD, b + ALB_O_HEAD, rd32(a + ALB_O_LEN))) return ALB_E_CHOICE;
        }
    }
    return ALB_OK;
}

const char *alb_reason(int e)
{
    static const char *const text_of[ALB_E_COUNT] = {
        "sound, and for this camera",
        "shorter than a bundle can be", "not a bundle file (magic)", "a format version this core does not know", "a header field is not what the format fixes",
        "the size is over the limit, not whole blocks, or not the size the header gives", "bytes that must be zero are not",
        "signed by another key than this camera's", "the signature does not verify",
        "the index is not the one the header was signed for", "the index tables are not laid out the one permitted way", "a count is over the format's limit",
        "a name holds a character that is not permitted, or is not ended", "an entry for a body is wrong or is there twice", "a module record is wrong",
        "a write-set record is wrong", "a module section is not where the format puts it",
        "nothing in it is for this camera body and firmware", "it needs a newer core than the one installed", "switched off by its own flag",
        "a module section is not the one the index was signed for", "a module section's head is wrong", "an operation record is wrong",
        "an operation names a space or a file it may not", "a write lies outside its module's write-set", "it asks to write where this core permits nothing",
        "two modules of one choice could both be applied",
        "a try-out bundle: only the RAM-only loader applies one, once, over USB",
    };
    return e >= 0 && e < ALB_E_COUNT ? text_of[e] : "unknown";
}
