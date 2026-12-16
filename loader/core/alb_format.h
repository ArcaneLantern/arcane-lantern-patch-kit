// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
/*
 * alb_format.h: the bundle file ALANTERN.BIN, format "ALB1" (ArcaneLantern Boot, session AL1, 2026-12-05). Draft 1.
 * The one description of the layout for the camera-side check (alb.c); tools/alb.py holds the same numbers and tests/test_alb.py
 * proves the two agree. Everything is little-endian and read byte by byte: no structure is laid over the file.
 *
 * A file is made of 4096-byte blocks:
 *     block 0            the header (ALB_H_*); bytes after ALB_H_USED are zero
 *     index              at 4096: counts, then four tables in a fixed order with nothing between them; zero up to the block's end
 *     signature          Ed25519, by the owner's key, of the format tag followed by the 4096 header bytes; 64 bytes, zero up to
 *                        the block's end
 *     module sections    each at a block boundary, in the order of the module table; zero between them
 * The header holds the SHA-256 of the index, and the index the SHA-256 of every module section, so the one signature covers all of it.
 * There is one way to write a given bundle: every size, offset and padding byte is fixed by the content. Anything else is "no file".
 */
#ifndef ALB_FORMAT_H
#define ALB_FORMAT_H

#define ALB_BLOCK 4096u
#define ALB_MAJOR 1u
#define ALB_MINOR 0u

/* The format tag: 32 bytes that go into everything a key signs or is named by in this format (domain separation). The signature of a
 * bundle is made over the tag followed by the header, and a key's id is taken from the tag followed by the key. A reader or a tool
 * with another tag, or none, agrees with no bundle and no tool of this format.
 * ALB_FORMAT_TAG_IS_DRAFT 0: the value below is the format's tag, set once on 2026-12-13. It does not change: a format whose tag
 * changes agrees with nothing made before. (1 marked the stand-in used until then; bundles made with that one no longer verify.) */
#define ALB_TAG_BYTES 32
#define ALB_FORMAT_TAG_IS_DRAFT 0
#define ALB_FORMAT_TAG { 0x32, 0xd5, 0xe7, 0x74, 0xa2, 0xd8, 0xcf, 0x09, 0x3c, 0x64, 0xcc, 0x8c, 0xba, 0xc7, 0x7c, 0x75, 0x4e, 0x9f, 0x4f, 0x3a, 0x4d, 0x19, 0x75, 0x26, 0x4f, 0x19, 0x34, 0xa4, 0x16, 0x55, 0xb0, 0xb1 }

/* limits: part of the format */
#define ALB_MAX_FILE (16u * 1024 * 1024)
#define ALB_MAX_INDEX (256u * 1024)
#define ALB_MAX_TARGETS 16u
#define ALB_MAX_MODULES 64u
#define ALB_MAX_WS 1024u
#define ALB_MAX_NAMES 64u
#define ALB_MAX_OPS 65536u
#define ALB_MAX_SITE 4096u               /* bytes of one GUARD or WRITE */
#define ALB_MAX_WAIT_MS 1000u
#define ALB_MAX_STEPS 4u                 /* pointer steps of one RESOLVE */
#define ALB_REGS 8u

/* header, block 0 */
#define ALB_H_MAGIC 0                    /* 8: 89 41 4C 42 0D 0A 1A 0A */
#define ALB_H_MAJOR 8                    /* u16 */
#define ALB_H_MINOR 10                   /* u16 */
#define ALB_H_HDR_BYTES 12               /* u32 = 4096 */
#define ALB_H_FILE_BYTES 16              /* u64 */
#define ALB_H_BUNDLE_ID 24               /* 16 */
#define ALB_H_SEQUENCE 40                /* u64 */
#define ALB_H_MADE_UTC 48                /* u64, seconds */
#define ALB_H_INDEX_OFF 56               /* u32 = 4096 */
#define ALB_H_INDEX_BYTES 60             /* u32 */
#define ALB_H_SIG_OFF 64                 /* u32 */
#define ALB_H_SIG_BYTES 68               /* u32 = 64 */
#define ALB_H_FLAGS 72                   /* u32 */
#define ALB_H_RESERVED 76                /* u32 = 0 */
#define ALB_H_INDEX_SHA 80               /* 32 */
#define ALB_H_KEY_ID 112                 /* 8: the first 8 bytes of the SHA-256 of the format tag followed by the signing public key */
#define ALB_H_USED 120
#define ALB_FLAG_DISABLED 1u             /* the on/off switch: a sound bundle that asks for nothing to be applied */
#define ALB_FLAG_TRY 2u                  /* core API 3 (version 1.2, 2026-12-08): a TRY-OUT bundle, made to be applied once by the RAM-only
                                          * gate. An installed gate answers ALB_E_TRY; a core of API 2 or less does not know the flag
                                          * (ALB_E_HEADER). So a try never reaches the installed loader's power-on start. */

/* index: counts and table offsets (u32 each), then the tables */
#define ALB_I_N_TARGETS 0
#define ALB_I_N_MODULES 4
#define ALB_I_N_WS 8
#define ALB_I_N_NAMES 12
#define ALB_I_OFF_TARGETS 16
#define ALB_I_OFF_MODULES 20
#define ALB_I_OFF_WS 24
#define ALB_I_OFF_NAMES 28
#define ALB_I_HEAD 32

#define ALB_T_SIZE 96                    /* target record: one camera body and firmware */
#define ALB_T_MODEL 0                    /* 16, text */
#define ALB_T_FIRMWARE 16                /* 32, text: the camera's /version.txt */
#define ALB_T_CORE_API_MIN 48            /* u32 */
#define ALB_T_FIRST_MODULE 52            /* u32 */
#define ALB_T_N_MODULES 56               /* u32 */
#define ALB_T_USED 60

#define ALB_M_SIZE 160                   /* module record */
#define ALB_M_NAME 0                     /* 24, text */
#define ALB_M_VERSION 24                 /* u32 */
#define ALB_M_CLASS 28                   /* u8 */
#define ALB_M_KIND 29                    /* u8 */
#define ALB_M_WHEN 30                    /* u16 */
#define ALB_M_SPACES 32                  /* u32: bit (space) for every space the module's records name */
#define ALB_M_N_OPS 36                   /* u32 */
#define ALB_M_OFF 40                     /* u64 */
#define ALB_M_BYTES 48                   /* u64 */
#define ALB_M_SHA 56                     /* 32 */
#define ALB_M_FIRST_WS 88                /* u32 */
#define ALB_M_N_WS 92                    /* u32 */
#define ALB_M_USED 96

#define ALB_CLASS_DATA 0                 /* may write only memory that is not executable */
#define ALB_CLASS_CODE 1
#define ALB_KIND_PATCHSET 0
#define ALB_KIND_VCD_CODE 1
#define ALB_KIND_APP_CODE 2
#define ALB_KIND_DATA 3
#define ALB_WHEN_SESSION 1u              /* at the start of a battery session */
#define ALB_WHEN_WAKE 2u                 /* again after every power-switch resume */

#define ALB_W_SIZE 24                    /* write-set record: where a module may write */
#define ALB_W_SPACE 0                    /* u32 */
#define ALB_W_NAME 4                     /* u32: name-table entry for space APP, else ALB_NONE */
#define ALB_W_BASE 8                     /* u64 */
#define ALB_W_LEN 16                     /* u64 */

#define ALB_N_SIZE 32                    /* name record: a file mapped in the camera application, text */
#define ALB_NONE 0xffffffffu

/* spaces */
#define ALB_SPACE_APP 1                  /* the camera application's memory: mapped file + file offset */
#define ALB_SPACE_AVCAM 2                /* the av-cam image: offset */
#define ALB_SPACE_VCD 3                  /* the codec's program area and registers: offset */
#define ALB_SPACE_CP 4                   /* coprocessor memory: address */
#define ALB_SPACE_MAX 4

/* module section */
#define ALB_S_MAGIC 0                    /* 4: "ALM1" */
#define ALB_S_N_OPS 4                    /* u32 */
#define ALB_S_OPS_BYTES 8                /* u32 */
#define ALB_S_BLOB_OFF 12                /* u32 = 64 + ops bytes */
#define ALB_S_BLOB_BYTES 16              /* u32 */
#define ALB_S_USED 20
#define ALB_S_HEAD 64

/* operation record: a 32-byte head, then its bytes, zero-padded to a multiple of 8 */
#define ALB_O_OP 0                       /* u16 */
#define ALB_O_SPACE 2                    /* u16 */
#define ALB_O_FLAGS 4                    /* u32 */
#define ALB_O_ADDR 8                     /* u64 */
#define ALB_O_LEN 16                     /* u32 */
#define ALB_O_REF 20                     /* u32: name-table entry for space APP, else ALB_NONE */
#define ALB_O_AUX 24                     /* u32 */
#define ALB_O_RESERVED 28                /* u32 = 0 */
#define ALB_O_HEAD 32

#define ALB_OP_GUARD 1                   /* bytes[len] must be at the address, or the module is not applied */
#define ALB_OP_RESOLVE 2                 /* register aux := addr; len times: register := u32 at register, plus the next u32 of the record */
#define ALB_OP_WRITE 3                   /* old[len], new[len] */
#define ALB_OP_LOAD 4                    /* len bytes of the blob area, from offset aux, to the address */
#define ALB_OP_WAIT 5                    /* aux milliseconds */
#define ALB_OP_PTR 6                     /* space APP: an 8-byte pointer at the address. Its bytes: the old value and the new value, each as
                                          * { u32 name, u32 0, u64 offset }: where that name-table entry is in memory, plus the offset; with
                                          * name ALB_NONE the value is the offset itself. So a pointer into a mapped file or into a block the
                                          * loader has just placed is written without the bundle knowing where either is. */
#define ALB_OP_TREE 7                    /* space APP: a value in a map that the camera's start-up code built (a red-black tree: the root at
                                          * +0x10 of the container at the address; in a node the key at +0x20, the value at +0x24, the
                                          * children at +0x10 and +0x18). Its bytes: u32 key, u32 old value, u32 new value. */
#define ALB_OP_WHEN 8                    /* space APP, core API 2 (2026-12-06): bytes[len] (1 to ALB_MAX_WHEN) at the address, or the module
                                          * is SKIPPED: nothing of it is looked at or written, and the modules after it go on. A module's
                                          * WHEN records come before all its other records. aux is the module's choice: 0 none, or 1 to
                                          * ALB_MAX_CHOICE; the modules of one body with the same choice have first WHEN records at the same
                                          * place and of the same length with different bytes, so at most one of them can be applied (the
                                          * check proves it). The use: one bundle for a camera set to NTSC or to PAL. */
#define ALB_OP_CHECK 9                   /* space CP, core API 4 (version 1.3, 2026-12-10): a check COMPILED INTO THE LOADER, named by aux (ALB_CHECK_*),
                                          * given data only: its bytes (len, a multiple of 4, up to ALB_MAX_CHECK). Writes nothing. If it does not
                                          * hold, the module is not applied (as a guard that does not hold); addr 0, ref ALB_NONE. */
#define ALB_CHECK_DMM_UNITS_FREE 1u      /* the kit's level-13 precheck (readcheck.c): no unit object of a listed key belongs to a division of the
                                          * memory manager still in force (the camera has not been in movie mode since the cold boot). Bytes:
                                          * u32 pointer to the workspace, u32 pointer to the unit objects, u32 the objects' offset in the workspace,
                                          * u32 objects, u32 bytes of one object (0x50), u32 keys, then the keys (u32 each, 1 to 16) */
#define ALB_MAX_CHECK 256u
#define ALB_MAX_WHEN 64u
#define ALB_MAX_CHOICE 255u
#define ALB_OPF_REL 1u                  /* GUARD, WRITE: the address is an offset from register aux (set by an earlier RESOLVE) */
#define ALB_OPF_CHECK 2u                 /* PTR: nothing is written; the pointer must hold the new value already (a module that needs
                                          * what an earlier module placed) */
#define ALB_TREE_ROOT 0x18u              /* bytes of a map's container that a TREE record reads: they must be in the write-set */

/* why a file is "no file". 0 is the only good answer. ALB_E_CHOICE (added 2026-12-06 with ALB_OP_WHEN): two modules of one choice
 * could both be applied. ALB_E_TRY (added 2026-12-08, core API 3): a try-out bundle and a core that does not apply one (the
 * installed loader). No comment inside the list: tests/test_alb.py reads the names from it. */
enum {
    ALB_OK = 0,
    ALB_E_SHORT, ALB_E_MAGIC, ALB_E_VERSION, ALB_E_HEADER, ALB_E_SIZE, ALB_E_PADDING, ALB_E_KEY, ALB_E_SIGNATURE,
    ALB_E_INDEX_HASH, ALB_E_INDEX_LAYOUT, ALB_E_LIMIT, ALB_E_TEXT, ALB_E_TARGET, ALB_E_MODULE, ALB_E_WRITESET, ALB_E_SECTION_PLACE,
    ALB_E_NO_TARGET, ALB_E_CORE_API, ALB_E_DISABLED,
    ALB_E_SECTION_HASH, ALB_E_SECTION, ALB_E_OP, ALB_E_OP_SPACE, ALB_E_OP_OUTSIDE, ALB_E_POLICY,
    ALB_E_CHOICE, ALB_E_TRY,
    ALB_E_COUNT
};

#endif
