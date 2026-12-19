# Third-party battery % & caution suppression (`third-party-battery`)

Displays live battery percentage and suppresses repeated non-InfoLITHIUM cautions on third-party NP-FZ100 batteries across **15/16** unpacked firmwares.

## How it works

The recipe supports four strictly validated `appFw.so` layout profiles (every profile pins exact `ldrb` immediates, destination registers, `check_flag` callee checks, and context guards):

| Variant | Sites | Bodies | Behavior |
|---|---|---|---|
| `fm_20` (default) | 12 pct + 8 ctn (20) | `ILCE-1M2/4.00`, `ILCE-7CM2/2.01`, `ILCE-7CR/2.01`, `ILCE-7M4/6.02`, `ILCE-7RM5/4.00`, `ILCE-7SM3/5.01`, `ILME-FX2/1.01`, `ZV-E1/2.02`, `ZV-E10M2/1.02` | Clears NG flag reads (`#0x1a0`, `#0x48`, `#0xb0`) and `cmp wN, #4` caution reads to `0` (`mov wD, #0`) |
| `fm_20_48` | 12 pct + 8 ctn (20) | `ILCE-1/4.00`, `ILCE-9M3/4.00` | Same 12+8 layout using `#0x48`/`#0xb0` (no `#0x1a0` field); clears all 20 reads to `0` |
| `a6700_14` | 10 pct + 4 ctn (14) | `ILCE-6700/2.00` | Clears 10 translator reads (`#0x24`/`#0x50`) to `0` and forces 4 accepted-caution reads to `1` (`mov wD, #1`) |
| `fx3_6` | 2 pct + 4 ctn (6) | `ILME-FX3/7.02`, `ILME-FX3A/2.02`, `ILME-FX30/6.01` | Clears 2 translator reads (`#0x24`; no `total_amount` translator) to `0` and forces 4 accepted-caution reads to `1` (`mov wD, #1`) |

## Genuinely omitted / N/A (1/16)

- **`ILME-FX6/6.02`:** lacks `translator_battery_using`, `translator_battery_sub`, and `translator_battery_total_amount` (BP-U cinema battery platform).

## Hardware & emulation status

- **OFFLINE-EMULATED ONLY — not yet tested on physical hardware** via this `alpk` card/RAM bundle.
- Tested in Unicorn across all 15 covered firmwares: every percentage-display read clears `1 -> 0` and every caution read matches its profile (`1 -> 0` on `fm_20` / `fm_20_48`, `0 -> 1` on `a6700_14` / `fx3_6`).

## Attribution

Based on community research (`battpct_c2_v1` / PR #55 by Maximapple) adapted into cross-body self-verifying `appFw.so` recipes by Arcane Lantern and Maximapple (`NOTICE` §7).
