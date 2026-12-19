# Suppress XAVC HS 10-bit playback caution (`hs10bit-caution-off`)

Suppresses the *"A corresponding environment is required for playback of movies recorded in XAVC HS 4:2:2 10bit."* caution popup across **15/16** unpacked firmwares.

## How it works

Each firmware assigns a specific caution ID for the XAVC HS 10-bit playback notice and a corresponding `CAUTION_ID_NO_CAUTION_DISPLAY` ID:

| Camera | HS 10-bit ID | No-caution ID | Sites patched |
|---|---|---|---|
| `ILCE-1/4.00` | `0x426` | `0x487` | 2 branches + 11 getters + 18 option rows (31 total) |
| `ILCE-1M2/4.00` | `0x439` | `0x49c` | 2 branches + 11 getters + 18 option rows (31 total) |
| `ILCE-6700/2.00` | `0x3e1` | `0x42b` | 2 branches + 9 getters + 44 option-row ctors + 13 option rows (68 total) |
| `ILCE-7CM2/2.01` | `0x44a` | `0x4b7` | 2 branches + 12 getters + 17 option rows (31 total) |
| `ILCE-7CR/2.01` | `0x44a` | `0x4b7` | 2 branches + 12 getters + 17 option rows (31 total) |
| `ILCE-7M4/6.02` | `0x45c` | `0x4cf` | 2 branches + 11 getters + 18 option rows (31 total) |
| `ILCE-7RM5/4.00` | `0x45c` | `0x4cf` | 2 branches + 11 getters + 18 option rows (31 total) |
| `ILCE-7SM3/5.01` | `0x45c` | `0x4cf` | 2 branches + 11 getters + 18 option rows (31 total) |
| `ILCE-9M3/4.00` | `0x427` | `0x48b` | 2 branches + 11 getters + 18 option rows (31 total) |
| `ILME-FX2/1.01` | `0x44e` | `0x4bb` | 2 branches + 11 getters + 17 option rows (30 total) |
| `ILME-FX3/7.02` | `0x3bd` | `0x407` | 2 branches + 8 getters + 45 option-row ctors + 10 option rows (65 total) |
| `ILME-FX3A/2.02` | `0x3bd` | `0x407` | 2 branches + 8 getters + 45 option-row ctors + 10 option rows (65 total) |
| `ILME-FX30/6.01` | `0x3bd` | `0x407` | 2 branches + 8 getters + 45 option-row ctors + 10 option rows (65 total) |
| `ZV-E1/2.02` | `0x42a` | `0x48b` | 1 branch + 11 getters + 13 option rows (25 total) |
| `ZV-E10M2/1.02` | `0x415` | `0x46d` | 1 branch + 12 getters + 13 option rows (26 total) |

1. **Rec Setting / File Format selection branches**: replaces `tbnz` / `b.ne` guards before pushing the HS 10-bit caution ID with an unconditional `b` over the push block.
2. **Menu / Fn / S&Q / Timelapse caution getters (and option-row constructors on A6700/FX3/FX3A/FX30)**: rewrites `mov wD, #<hs_id>` to `mov wD, #<no_caution_id>`.
3. **Menu option-row `caution_id` fields**: rewrites the `uint32_t` field in `.data.rel.ro` from `<hs_id>` to `<no_caution_id>`.

## Genuinely omitted / N/A (1/16)

- **`ILME-FX6/6.02`:** `appFw.so` contains no XAVC HS / HS 4:2:2 / *"corresponding environment"* playback caution strings.

## Hardware & emulation status

- **OFFLINE-EMULATED ONLY — not yet tested on physical hardware** via this `alpk` card/RAM bundle.
- Verified in Unicorn across all 15 firmwares: selection branches jump over the caution push when patched, and caution getters/constructors return `<no_caution_id>` instead of `<hs_id>`.

## Attribution

Based on community `suppress_popups` / `hs10bit` research (`hs10bit_a7cii_v1` / Erlla Method 13) adapted across all 15 matching bodies by Arcane Lantern and Maximapple (`NOTICE` §7).
