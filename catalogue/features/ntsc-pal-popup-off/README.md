# Suppress NTSC/PAL boot popup (`ntsc-pal-popup-off`)

Copyright (C) 2026 Arcane Lantern — https://github.com/ArcaneLantern. GPL-3.0-only, see [LICENSE](../../../LICENSE) and [NOTICE](../../../NOTICE).

Replaces the two `cbz` guards in `appFw.so` `rep_boot_controller::init` with unconditional `b` jumps to the same targets, skipping the **Running in NTSC** and **Running in PAL** modal popup blocks across 15 BIONZ XR bodies.

**How to use it:** Applies on warm standby/resume cycles: when the camera resumes in the non-native video system, the Running in NTSC or Running in PAL modal popup is skipped instead of waiting for confirmation. A full cold boot (battery pulled or fresh power-on before session RAM patches run) still shows the stock popup.

## How it works

In `appFw.so`, `rep_boot_controller::init` checks the NTSC and PAL boot-popup condition immediately after a `bl; ldr w{20|21}, [x0]; mov x0, x19; bl` sequence and branches over each popup block with `cbz w{20|21}, #imm19`:

- The recipe guards the ELF header (`0x0..0x10`), the 16 bytes immediately before each branch (`bl; ldr; mov; bl`), and the 16 bytes immediately after each branch (either the stack-reloaded `ldr w0, [x29, #imm]; cbz; cmp #1; b.eq` sequence or the register-cached `cbz wR; cmp wR, #1; b.eq; adrp x20` sequence seen on `ILCE-6700`, `ZV-E1`, and `ZV-E10M2`).
- Each `cbz w{20|21}, #imm19` is rewritten to an unconditional `b #imm26` with the exact same signed branch displacement.

`ILME-FX6 6.02` is skipped because its cinema-line `appFw.so` does not contain these NTSC/PAL boot modal caution blocks.

## Status

- **OFFLINE-EMULATED ONLY — not yet tested on physical hardware.**
- Every place, guard, branch displacement, and round trip is checked against the unpacked `appFw.so` of all 15 bodies (`catalogue.py check --firmware-root`) with 0 byte overlaps against every existing feature on `next-0.3.2`.
- Applies to warm standby/resume cycles only (cold boot runs before a session-scoped RAM patch is applied).

## Attribution

By **Maximapple** (`GPL-3.0-only`), from reading each firmware's `appFw.so`.
