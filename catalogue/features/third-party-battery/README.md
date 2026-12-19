# Third-party battery % & caution suppression (`third-party-battery`)

Displays live battery percentage and suppresses repeated non-InfoLITHIUM cautions (`auth_state == 4`) on third-party NP-FZ100 batteries across the nine matching bodies (`ILME-FX2/1.01`, `ILCE-7CM2/2.01`, `ILCE-7CR/2.01`, `ILCE-7M4/6.02`, `ILCE-7SM3/5.01`, `ZV-E1/2.02`, `ILCE-7RM5/4.00`, `ILCE-1M2/4.00`, `ZV-E10M2/1.02`).

## How it works

Patches 20 `appFw.so` `ldrb wD, [...]` instructions to `mov wD, #0`:

- **12 percentage-display sites** inside `translator_battery_using`, `translator_battery_sub`, and `translator_battery_total_amount`: forces the third-party battery NG flag checks (`[xN, #0x1a0]`, `[xN, #0x48]`, `[xN, #0xb0]`) to `0` so live percentage text is shown.
- **8 non-InfoLITHIUM caution sites** (`CTN-boot`, `CTN-icon`, `CTN-dlg-1/2`, `CTN-popup-1..4`): each gated under `cmp wN, #4` (`auth_state == 4`) immediately after `bl <check_flag>`, clearing the non-InfoLITHIUM caution byte read to `0` while keeping low-battery warnings intact.

`ILCE-1/4.00`, `ILCE-6700/2.00`, `ILCE-9M3/4.00`, `ILME-FX30/6.01`, `ILME-FX3/7.02`, `ILME-FX3A/2.02`, and `ILME-FX6/6.02` use a different battery translator layout without the `#0x1a0` field (or lack the translator functions) and are not included in this recipe.

## Hardware & emulation status

- **OFFLINE-EMULATED ONLY — not yet tested on physical hardware** via this `alpk` card/RAM bundle.
- Tested in Unicorn across all 9 covered firmwares (`ILME-FX2/1.01`, `ILCE-7CM2/2.01`, `ILCE-7CR/2.01`, `ILCE-7M4/6.02`, `ILCE-7SM3/5.01`, `ZV-E1/2.02`, `ILCE-7RM5/4.00`, `ILCE-1M2/4.00`, `ZV-E10M2/1.02`): `PCT-using-1` clears the NG register `1 -> 0` and `CTN-boot` clears the non-InfoLITHIUM caution read `1 -> 0`.

## Attribution

Based on community research (`battpct_c2_v1` / PR #55 by Maximapple) adapted into cross-body self-verifying `appFw.so` recipes by Arcane Lantern and Maximapple (`NOTICE` §7).
