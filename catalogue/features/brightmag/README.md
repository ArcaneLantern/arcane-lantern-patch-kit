# Focus Magnifier during Bright Monitoring (`brightmag`)

Copyright (C) 2026 Arcane Lantern — https://github.com/ArcaneLantern. GPL-3.0-only, see [LICENSE](../../../LICENSE) and [NOTICE](../../../NOTICE).

Lets the Focus Magnifier open while Bright Monitoring is on, on 11 bodies: `ILCE-1/4.00`, `ILCE-1M2/4.00`, `ILCE-7CM2/2.01`,
`ILCE-7CR/2.01`, `ILCE-7M4/6.02`, `ILCE-7RM5/4.00`, `ILCE-7SM3/5.01`, `ILCE-9M3/4.00`, `ILME-FX2/1.01`, `ZV-E1/2.02`, `ZV-E10M2/1.02`.

**How to use it:** Turn on Bright Monitoring, then activate Focus Magnifier: it now opens instead of being blocked while Bright Monitoring is active.

## How it works

`feature_manager::exclusive_focus_mag_during_bright_monitoring` returns a `uint32_t` flag from a per-model lookup table in `.rodata` indexed by `feature_index`. Clearing that slot (`1 -> 0`) lets the Focus Magnifier entry handler fall through instead of skipping when Bright Monitoring is active:

| Camera | `PRODUCT_MODEL_*` | `feature_index` | Table | Site |
|---|---|---|---|---|
| `ILCE-1/4.00` | `TK_UUD` | `4` | `0x308f0f0` | `0x308f100` |
| `ILCE-1M2/4.00` | `HC` | `3` | `0x33b0d40` | `0x33b0d4c` |
| `ILCE-7CM2/2.01` | `PP` | `16` | `0x370fbe0` | `0x370fc20` |
| `ILCE-7CR/2.01` | `SP` | `15` | `0x37100d0` | `0x371010c` |
| `ILCE-7M4/6.02` | `LS` | `26` | `0x37bb378` | `0x37bb3e0` |
| `ILCE-7RM5/4.00` | `GL` | `23` | `0x3727398` | `0x37273f4` |
| `ILCE-7SM3/5.01` | `OT_UUD` | `6` | `0x3720ac8` | `0x3720ae0` |
| `ILCE-9M3/4.00` | `OS` | `12` | `0x348dcd8` | `0x348dd08` |
| `ILME-FX2/1.01` | `DOC` | `0` | `0x3a5f280` | `0x3a5f280` |
| `ZV-E1/2.02` | `SA` | `19` | `0x35743b8` | `0x3574404` |
| `ZV-E10M2/1.02` | `NE` | `3` | `0x3290a80` | `0x3290a8c` |

`PRODUCT_MODEL_*` indices were calibrated against the 5 known `big6.json` ground truths (`ILCE-7M4`, `ILCE-7RM5`, `ILCE-7CM2`, `ILCE-7CR`, `ILCE-7SM3`: 5/5 match), `big6`'s `fx2_column` (`DOC` on `ILME-FX2`), `feature_manager` capability tables, and per-firmware switch tables (`update_product_model`).

## The FX3, FX3A and FX30 wait

The contribution also covers `ILME-FX3/7.02`, `ILME-FX3A/2.02` and `ILME-FX30/6.01`, where `appFw.so` has no such table: it skips a branch
after `is_focus_magnification_active` instead (`code_branch` mode; the recipe still has it). That branch is in
`set_monitor_brightness_seq`, the handler of the key that turns Bright Monitoring **on** while the magnifier is open. That is the other
direction from the text above, so on these three bodies the feature would not do what it says. Their camera files are not in the
catalogue until that is settled with the author.

## Bodies that need or allow nothing

- **`ILCE-6700/2.00`:** stock `appFw.so` already sets `PRODUCT_MODEL_DZ` (`raw_enum=6 -> feature_index=4`) to `0` at `0x363b920 + 16 = 0x363b930` — no patch needed.
- **`ILME-FX6/6.02`:** lacks both `feature_manager::exclusive_focus_mag_during_bright_monitoring` and the `is_focus_magnification_active` `b.ne +0x18` handler branch.

## Status

- **Not yet run on a camera.**
- Every place, guard and round trip is checked against the unpacked firmware of each body (`catalogue.py check --firmware-root`), and
  the card with every feature of a body on it passes the loader's own interpreter (`loader/tests/test_records.py`).
- The whole emulation of the start-up loader has a record per body in `catalogue/cameras/<MODEL>/<FW>/runs/`; a body without one is `test`.

## Attribution

By **Maximapple** (`GPL-3.0-only`). Companion open kit PRs:
- `ArcaneLantern/zve1-open-gate-test#52`
- `ArcaneLantern/fx3-open-gate-test#33`
- `ArcaneLantern/fx30-open-gate-test#44`
- `ArcaneLantern/a7iv-open-gate-test#28`
- `ArcaneLantern/a7siii-open-gate-test#22`
