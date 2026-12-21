# Third-party battery percentage display (`third-party-battery-pct`)

Displays live battery percentage on third-party NP-FZ100 batteries that report charge telemetry across **15/16** unpacked firmwares.

**Scope:** percentage display only. This feature does **not** disable, bypass, or silence any non-InfoLITHIUM battery caution popups, authentication setters, charging protection, temperature protection, or low-voltage shutdown protection. Caution-suppression reads from the earlier bundled PR (#8) were split out and intentionally excluded here.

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

- **Not yet run on a real camera.**
- Verified against all 15 unpacked firmwares via `catalogue/tools/catalogue.py check --firmware-root`.
- Tested through the loader's own C interpreter (`loader/tests/test_records.py`) across all 4 variants (see the PR description for exact results).
- No `runs/*.json` records are included; emulation status stays unset until `loader/emu/` runs.

## Attribution

- Battery-percentage display patch mechanism: **Erlla**, [`Erlla/sony-a7m4-custom-firmware`](https://github.com/Erlla/sony-a7m4-custom-firmware) (`methods/04-third-party-battery`, `GPL-3.0`).
- Cross-body `appFw.so` recipe and 15-body ports: **Maximapple** (`GPL-3.0-only`). Companion open kit PRs: `ArcaneLantern/zve1-open-gate-test#55`, `ArcaneLantern/a7iv-open-gate-test#27`, `ArcaneLantern/a7siii-open-gate-test#23`, `ArcaneLantern/fx30-open-gate-test#43`.
