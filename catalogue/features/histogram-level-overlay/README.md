# Electronic level on Histogram DISP screen (`histogram-level-overlay`)

Copyright (C) 2026 Arcane Lantern — https://github.com/ArcaneLantern. GPL-3.0-only, see [LICENSE](../../../LICENSE) and [NOTICE](../../../NOTICE).

Enables Sony's native dual-axis electronic level on both EVF (`No419_Digitallevel`) and LCD (`No242_Digitallevel`) Histogram DISP screens (and Waveform V2 where present) via **2 `.rodata` visibility-byte flips** (`0x00 -> 0x01`) in `appFw.so` — zero code caves, zero hooks, and zero UXC edits.

**Based on:** Erlla / Hearts-Ace Method 20 (`sony-a7m4-custom-firmware` commit `54794f1`, GPL-3.0-only), distilled from menu-gated branch hooks into direct 2-byte RAM-only visibility-table flips across 12 non-FX BIONZ XR bodies.

**How to use it:** Cycle DISP on the EVF or rear LCD to the Histogram screen: Sony's dual-axis electronic level is now shown on that screen (and Waveform V2 where present).

## How it works

Each covered `appFw.so` stores two `.rodata` DISP visibility tables (4-col/4-col on the 6 compact/stacked bodies, 5-col/8-col on the 6 full-frame 5/8-col bodies):

- The Histogram row is `00 00 01 00` (4-col), `00 00 01 00 01` (5-col), or `00 00 01 00 01 01 01 01` (8-col), bracketed immediately above and below by all-`01` rows.
- The recipe guards the ELF header (`0x0..0x10`) and every remaining byte of each row around column index 3 (non-overlapping with the writes), then flips the two visibility bytes at `row + 3` from `0x00` to `0x01`.

Cinema Line bodies (`ILME-FX3 7.02`, `ILME-FX3A 2.02`, `ILME-FX30 6.01`, `ILME-FX6 6.02`) are not covered because their `appFw.so` builds lack these DISP visibility tables and dispatchers.

## Status

- **OFFLINE-EMULATED ONLY — not yet tested on physical hardware.**
- Covered bodies (12): `ILCE-1 4.00`, `ILCE-1M2 4.00`, `ILCE-6700 2.00`, `ILCE-7CM2 2.01`, `ILCE-7CR 2.01`, `ILCE-7M4 6.02`, `ILCE-7RM5 4.00`, `ILCE-7SM3 5.01`, `ILCE-9M3 4.00`, `ILME-FX2 1.01`, `ZV-E1 2.02`, `ZV-E10M2 1.02`.
