# Focus Magnifier during Bright Monitoring (`brightmag`)

Unlocks Focus Magnifier while Bright Monitoring is active on `ILCE-7CM2/2.01`, `ILCE-7CR/2.01`, `ILCE-7M4/6.02`, `ILCE-7RM5/4.00`, and `ILCE-7SM3/5.01`.

## How it works

`feature_manager::exclusive_focus_mag_during_bright_monitoring` returns a `uint32_t` flag from a per-model lookup table in `.rodata` indexed by the camera's `feature_index`. When `1` (stock on `ILCE-7CM2`, `ILCE-7CR`, `ILCE-7M4`, `ILCE-7RM5`, and `ILCE-7SM3`), the Focus Magnifier entry handler refuses to open whenever `is_bright_monitoring` is active. Clearing that table slot (`1 -> 0`) lets Focus Magnifier open during Bright Monitoring without patching any `.text` instruction.

Bodies where Sony already sets the table slot to `0` (`ILME-FX2/1.01`, `ZV-E1/2.02`), where the feature does not exist (`ILCE-6700/2.00`, `ILME-FX30/6.01`, `ILME-FX3/7.02`, `ILME-FX3A/2.02`, `ILME-FX6/6.02`), or where `feature_index` is not yet confirmed (`ZV-E10M2/1.02`, `ILCE-1/4.00`, `ILCE-1M2/4.00`, `ILCE-9M3/4.00`) are omitted.

## Hardware & emulation status

- **OFFLINE-EMULATED ONLY — not yet tested on physical hardware** via this `alpk` card/RAM bundle.
- Tested in Unicorn on `ILCE-7CM2/2.01`, `ILCE-7CR/2.01`, `ILCE-7M4/6.02`, `ILCE-7RM5/4.00`, and `ILCE-7SM3/5.01`: `feature_manager::exclusive_focus_mag_during_bright_monitoring` changes from `1` to `0` and the caller `cbnz` falls straight through to the Focus Magnifier open branch.

## Attribution

Based on community research (`brightmag` / PR #52) adapted into self-verifying `.rodata` `appFw.so` recipes by Arcane Lantern and Maximapple (`NOTICE` §7).
