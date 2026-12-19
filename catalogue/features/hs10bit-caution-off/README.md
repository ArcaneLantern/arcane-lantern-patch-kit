# Suppress XAVC HS 10-bit playback caution (`hs10bit-caution-off`)

Suppresses the *"A corresponding environment is required for playback of movies recorded in XAVC HS 4:2:2 10bit."* caution popup across 11 bodies (`ILCE-1/4.00`, `ILCE-1M2/4.00`, `ILCE-7CM2/2.01`, `ILCE-7CR/2.01`, `ILCE-7M4/6.02`, `ILCE-7RM5/4.00`, `ILCE-7SM3/5.01`, `ILCE-9M3/4.00`, `ILME-FX2/1.01`, `ZV-E1/2.02`, `ZV-E10M2/1.02`).

## How it works

Each firmware assigns a specific caution ID for the XAVC HS 10-bit playback notice and a corresponding `CAUTION_ID_NO_CAUTION_DISPLAY` ID:

| Camera | HS 10-bit ID | No-caution ID | Sites patched |
|---|---|---|---|
| `ILME-FX2/1.01` | `0x44e` | `0x4bb` | 2 branches + 11 getters + 17 option rows (30 total) |
| `ILCE-7CM2/2.01` | `0x44a` | `0x4b7` | 2 branches + 12 getters + 17 option rows (31 total) |
| `ILCE-7M4/6.02` | `0x45c` | `0x4cf` | 2 branches + 11 getters + 18 option rows (31 total) |
| `ILCE-7SM3/5.01` | `0x45c` | `0x4cf` | 2 branches + 11 getters + 18 option rows (31 total) |
| `ZV-E1/2.02` | `0x42a` | `0x48b` | 1 branch + 11 getters + 13 option rows (25 total) |
| `ILCE-7RM5/4.00` | `0x45c` | `0x4cf` | 2 branches + 11 getters + 18 option rows (31 total) |
| `ILCE-1/4.00` | `0x426` | `0x487` | 2 branches + 11 getters + 18 option rows (31 total) |
| `ILCE-1M2/4.00` | `0x439` | `0x49c` | 2 branches + 11 getters + 18 option rows (31 total) |
| `ILCE-7CR/2.01` | `0x44a` | `0x4b7` | 2 branches + 12 getters + 17 option rows (31 total) |
| `ILCE-9M3/4.00` | `0x427` | `0x48b` | 2 branches + 11 getters + 18 option rows (31 total) |
| `ZV-E10M2/1.02` | `0x415` | `0x46d` | 1 branch + 12 getters + 13 option rows (26 total) |

1. **Rec Setting / File Format selection branches**: replaces `tbnz` / `b.ne` guards before pushing the HS 10-bit caution ID with an unconditional `b` over the push block.
2. **Menu / Fn / S&Q / Timelapse caution getters**: rewrites `mov wD, #<hs_id>` to `mov wD, #<no_caution_id>`.
3. **Menu option-row `caution_id` fields**: rewrites the `uint32_t` field in `.data.rel.ro` / `.rodata` from `<hs_id>` to `<no_caution_id>`.

## Hardware & emulation status

- **OFFLINE-EMULATED ONLY — not yet tested on physical hardware** via this `alpk` card/RAM bundle.
- Verified in Unicorn across all 11 firmwares: selection branches jump over the caution push when patched, and the caution getters return `<no_caution_id>` instead of `<hs_id>`.

## Attribution

Based on community `suppress_popups` / `hs10bit` research (`hs10bit_a7cii_v1` / Erlla Method 13) adapted across all 11 matching bodies by Arcane Lantern and Maximapple (`NOTICE` §7).
