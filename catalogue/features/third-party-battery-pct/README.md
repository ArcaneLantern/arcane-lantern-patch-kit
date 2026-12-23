# Third-party battery percentage display (`third-party-battery-pct`)

Copyright (C) 2026 Arcane Lantern — https://github.com/ArcaneLantern. GPL-3.0-only, see [LICENSE](../../../LICENSE) and [NOTICE](../../../NOTICE).

Displays live battery percentage on third-party NP-FZ100 batteries that report charge telemetry across **15/16** unpacked firmwares.

**Scope:** percentage display only. This feature does **not** disable, bypass, or silence any non-InfoLITHIUM battery caution popups, authentication setters, charging protection, temperature protection, or low-voltage shutdown protection. The contribution's first form also silenced battery cautions; that part was left out before it came into the catalogue. Every changed place was looked at on all 15 bodies: each is a flag read inside the three functions that prepare the percentage for the screen, none is in the caution or charging code.

**How to use it:** Insert a third-party NP-FZ100 battery that reports charge over its contacts: the camera displays the reported battery percentage instead of hiding it. Battery caution popups are left stock and are not disabled.

## How it works

Each profile patches only the local NG-flag `ldrb` reads inside `translator_battery_using`, `translator_battery_sub`, and (where present) `translator_battery_total_amount` to `mov wD, #0`, letting genuinely reported charge values display without altering authentication state:

| Variant | Sites | Bodies |
|---|---|---|
| `pct_12` (default) | 12 (`#0x1a0`, `#0x48`, `#0xb0`) | `ILCE-1M2/4.00`, `ILCE-7CM2/2.01`, `ILCE-7CR/2.01`, `ILCE-7M4/6.02`, `ILCE-7RM5/4.00`, `ILCE-7SM3/5.01`, `ILME-FX2/1.01`, `ZV-E1/2.02`, `ZV-E10M2/1.02` |
| `pct_12_48` | 12 (`#0x48`, `#0xb0`) | `ILCE-1/4.00`, `ILCE-9M3/4.00` |
| `pct_10` | 10 (`#0x24`, `#0x50`) | `ILCE-6700/2.00` |
| `pct_2` | 2 (`#0x24`; no `total_amount` translator) | `ILME-FX3/7.02`, `ILME-FX3A/2.02`, `ILME-FX30/6.01` |

A battery that cannot report percentage over its contacts does not gain fabricated telemetry.

## Omitted / N/A (1/16)

- **`ILME-FX6/6.02`:** lacks `translator_battery_using`, `translator_battery_sub`, and `translator_battery_total_amount` (BP-U cinema battery platform).

## Status

- **Not yet run on a camera.**
- Every place, guard and round trip is checked against the unpacked firmware of each body (`catalogue.py check --firmware-root`), and
  the card with every feature of a body on it passes the loader's own interpreter (`loader/tests/test_records.py`).
- The whole emulation of the start-up loader has a record per body in `catalogue/cameras/<MODEL>/<FW>/runs/`; a body without one is `test`.

## Attribution

- Battery-percentage display patch mechanism: **Erlla**, [`Erlla/sony-a7m4-custom-firmware`](https://github.com/Erlla/sony-a7m4-custom-firmware) (`methods/04-third-party-battery`, `GPL-3.0`).
- Cross-body `appFw.so` recipe and 15-body ports: **Maximapple** (`GPL-3.0-only`). Companion open kit PRs: `ArcaneLantern/zve1-open-gate-test#55`, `ArcaneLantern/a7iv-open-gate-test#27`, `ArcaneLantern/a7siii-open-gate-test#23`, `ArcaneLantern/fx30-open-gate-test#43`.
